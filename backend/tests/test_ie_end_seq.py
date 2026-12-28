"""IE-6: the End Phase of a game with the sequence on, the non-player powers and stability
(castle/games/ie/end_steps.py, nonplayer.py, stability.py, end_db.py; docs
CASTLE_IE_REGLAS_DISENO.md, IE-6). Step by step on hand-made boards (the printed set-up
with the pieces each case needs), then through the API: the End Phase runs with the last
Militarism, its choices wait for whom they name (the top bar), the turn does not advance
before they are answered, the moderator answers for anyone, a turn advance answers what is
left by default; a game without the sequence keeps the old steps."""
import copy
import json
import os

import pytest
from sqlalchemy.orm.attributes import flag_modified

from app.castle import ie_tracks as T
from app.castle import models as cm
from app.castle.games.ie import end_phase as EP
from app.castle.games.ie import end_steps as ES
from app.castle.games.ie import nonplayer as NP
from app.castle.games.ie import stability as STAB
from app.castle.games.ie import sequence as S
from app.castle.games.ie.control import Control

BOARD = json.load(open(os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "castle", "static", "data",
                                    "ie-board.json")))
INITIAL = BOARD["initialMarkers"]
POWERS = list(S.ORDER)
SEAT = {f: f"p{i + 1}" for i, f in enumerate(POWERS)}
_P = {}


@pytest.fixture(autouse=True)
def _players(player_api):
    _P["f"] = player_api


def _ms(*extra, drop=()):
    return [copy.deepcopy(m) for m in INITIAL if m.get("type") not in drop] + [dict(m) for m in extra]


def _one(ms, t):
    return [m for m in ms if m.get("type") == t]


class Dice:
    """The dice of a test: given in order, every roll noted."""

    def __init__(self, *values):
        self.values, self.rolls = list(values), []

    def __call__(self, n, why):
        self.rolls.append((n, why))
        return self.values.pop(0) if self.values else 1


def _run(ms, gv=None, dice=None, militarism=None, turn=1):
    counts = {p: T.key_counts(ms, p) for p in EP.IE_PLAYERS}
    return ES.run(ms, T.board(), counts, militarism or {}, {}, turn, dict(gv or {}, ie_markers=ms), dice or Dice())


def _step(rep, kind):
    return [s for s in rep["steps"] if s["kind"] == kind]


def _choice(rep, kind):
    return [c for c in rep["choices"] if c["kind"] == kind]


# ── 20.3: the non-player builds (M-3, E-11, L-8, L-9) ────────────────────────

def test_each_independent_minor_of_the_build_box_gains_one_step():
    ms = _ms()
    rep = NP.minor_builds(ms)
    did = {x["minor"]: x["did"] for x in rep}
    # the printed set-up: reduced armies flip, Tuscany's comes from the box into Tuscany (20.3 ex. 2)
    assert did["hanover"] == "flipped" and did["saxony"] == "flipped" and did["two_sicilies"] == "flipped"
    assert did["tuscany"] == "placed" and _one(ms, "m_tuscany_army")[0]["space"] == "tuscany"
    assert _one(ms, "m_tuscany_army")[0]["face"] == 1                    # reduced
    assert did["belgium"] == "full"                                       # never a second army
    # Serbia, Bosnia and Bulgaria are not independent yet: their armies stay in the box
    assert "serbia" not in did and _one(ms, "m_serbia_army_1")[0]["space"] == "build_box"
    # the Papal States are not in the box (20.3 ex. 1); Japan only once in the game (3.4.6)
    assert "papal_states" not in did and "japan" not in did
    NP.minor_builds(ms)
    assert "face" not in _one(ms, "m_tuscany_army")[0]
    assert len([m for m in ms if m["type"].startswith("m_tuscany_army") and m["space"] == "tuscany"]) == 1


def test_japan_builds_once_in_the_game():
    ms = _ms({"kind": "piece", "type": "m_japan_army_1", "space": "japan", "face": 1})
    rep = NP.minor_builds(ms)
    assert {"minor": "japan", "did": "flipped", "unit": "m_japan_army_1", "space": "japan"} in rep


def test_poland_two_steps_up_to_its_polish_spaces_plus_one():
    ms = _ms({"kind": "piece", "type": "imp", "space": "poland"})
    ctl = Control(ms)
    assert ctl.owner("poland") == "poland" and NP.poland_limit(ctl) == 2      # one Polish space + 1 (22.5)
    rep = [x for x in NP.minor_builds(ms) if x["minor"] == "poland"]
    assert [x["did"] for x in rep] == ["placed", "flipped"]                  # a reduced army, then full
    rep = [x for x in NP.minor_builds(ms) if x["minor"] == "poland"]
    assert [x["did"] for x in rep] == ["placed", "flipped"]
    rep = [x for x in NP.minor_builds(ms) if x["minor"] == "poland"]
    assert [x["did"] for x in rep] == ["full", "full"]                       # the limit: 2 armies
    assert sorted(m["type"] for m in ms if m["type"].startswith("m_poland_army")) == ["m_poland_army_1",
                                                                                     "m_poland_army_2"]


def _italy(*extra):
    ms = _ms(*extra)
    for m in ms:
        if m["type"] == "italy_unified":
            m["face"] = 1
    return ms


def test_a_unified_italy_rebuilds_at_full_strength_and_redeploys():
    ms = _italy({"kind": "piece", "type": "m_italy_army_1", "space": "build_box"},
                {"kind": "piece", "type": "m_italy_army_2", "space": "tuscany", "face": 1},
                {"kind": "piece", "type": "m_italy_army_3", "space": "build_box"},
                {"kind": "piece", "type": "m_italy_army_4", "space": "build_box"},
                {"kind": "piece", "type": "m_italy_sq", "space": "build_box"})
    dice = Dice()
    rep = NP.italy(ms, dice)
    assert rep["rebuilt"] == ["m_italy_army_1", "m_italy_army_3", "m_italy_army_4", "m_italy_sq"]
    assert rep["flipped"] == ["m_italy_army_2"]
    # one army in Rome, the other two next to player-controlled spaces, one in each (22.4)
    assert rep["armies"] == {"m_italy_army_1": "rome", "m_italy_army_2": "piedmont", "m_italy_army_3": "tuscany"}
    assert rep["naval"] == {"m_italy_sq": "naples"} and rep["reserves"] == ["m_italy_army_4"]
    assert _one(ms, "m_italy_army_4")[0]["space"] == "reserve.italy"
    assert not any(m.get("face") for m in ms if m["type"].startswith("m_italy_"))
    assert dice.rolls == []
    assert NP.italy(_ms(), dice) is None                                   # not unified: nothing


def test_italy_with_more_than_two_spaces_rolls_or_asks_the_moderator(monkeypatch):
    monkeypatch.setattr(NP, "redeploy_candidates", lambda ctl: ["naples", "piedmont", "tuscany"])
    units = ({"kind": "piece", "type": "m_italy_army_1", "space": "rome"},
             {"kind": "piece", "type": "m_italy_army_2", "space": "rome"},
             {"kind": "piece", "type": "m_italy_army_3", "space": "rome"})
    ms = _italy(*units)
    dice = Dice(3, 1)
    rep = NP.italy(ms, dice)
    assert [n for n, _w in dice.rolls] == [3, 2] and all(w.startswith("IE 22.4") for _n, w in dice.rolls)
    assert rep["armies"] == {"m_italy_army_1": "rome", "m_italy_army_2": "tuscany", "m_italy_army_3": "naples"}
    # IE-R33's switch: the moderator places them (a choice of the End Phase)
    ms = _italy(*units)
    rep = NP.italy(ms, Dice(), gv={"ie_rules": {"end": {"italy_redeploy": "moderator"}}})
    assert rep["choose"] == {"options": ["naples", "piedmont", "tuscany"], "pick": 2,
                             "units": ["m_italy_army_2", "m_italy_army_3"]}
    out = ES.answer(ms, {"kind": "italy_redeploy", "rule": "22.4", "data": {"units": rep["choose"]["units"]}},
                    ["piedmont", "naples"])
    assert _one(ms, "m_italy_army_2")[0]["space"] == "piedmont" and _one(ms, "m_italy_army_3")[0]["space"] == "naples"
    assert "Italian redeployment" in out["text"]


# ── 20.4: naval units to port (M-4) ──────────────────────────────────────────

def test_naval_units_go_to_the_nearest_friendly_port():
    ms = _ms({"kind": "piece", "type": "france_sq", "space": "west_med"},
             {"kind": "piece", "type": "france_army_5", "space": "west_med"},          # a land unit at sea too
             {"kind": "piece", "type": "germany_sq", "space": "baltic"},
             {"kind": "piece", "type": "m_denmark_sq", "space": "baltic"},
             {"kind": "piece", "type": "m_italy_sq", "space": "west_med"})
    dice = Dice(2)
    rep = _run(ms, dice=dice)
    fr = [m for m in ms if m["type"] in ("france_sq", "france_army_5") and m["space"] == "provence"]
    assert len(fr) == 3                                       # one port: there (the set-up's and both new)
    # Germany: Pomerania and Prussia, both on the Baltic: its choice
    c = _choice(rep, "port")
    assert [(x["who"], [o["id"] for o in x["options"]]) for x in c] == [("germany", ["pomerania", "prussia"])]
    assert [m["space"] for m in ms if m["type"] == "germany_sq"] == ["baltic"]          # until it chooses
    # Denmark, a minor: a die (P2)
    assert dice.rolls and dice.rolls[0][0] == 2 and dice.rolls[0][1].startswith("IE 20.4 Denmark")
    assert sorted(m["space"] for m in ms if m["type"] == "m_denmark_sq") == ["denmark", "schleswig"]
    # Italy, not unified, controls no port: eliminated, to the build box (22.4)
    assert _one(ms, "m_italy_sq")[0]["space"] == "build_box"
    line = _step(rep, "port")[0]["text"]
    assert "France 2 from Western Mediterranean to Provence" in line and "eliminated" in line
    out = ES.answer(ms, c[0], ["prussia"])
    assert [m["space"] for m in ms if m["type"] == "germany_sq"] == ["prussia"] and "Prussia" in out["text"]


def test_units_already_in_a_friendly_port_stay():
    ms = _ms()
    before = copy.deepcopy(ms)
    rep = _run(ms)
    assert not _step(rep, "port") and not _choice(rep, "port")
    assert [m for m in ms if m["type"].endswith("_sq")] == [m for m in before if m["type"].endswith("_sq")]


# ── 20.5: armies over the manpower (M-5) ─────────────────────────────────────

def test_armies_over_the_manpower_wait_for_their_owner():
    ms = _ms({"kind": "piece", "type": "france_army_5", "space": "brittany", "face": 1})
    rep = _run(ms)
    c = _choice(rep, "excess")
    assert len(c) == 1 and c[0]["who"] == "france" and c[0]["pick"] == 1
    assert c[0]["default"] == ["france_army_5@brittany"]                  # the reduced one first
    assert len([m for m in ms if m["type"].startswith("france_army")]) == 5   # nothing removed by the server
    assert ES.problems(c[0], ["france_army_1@paris", "france_army_5@brittany"]) == "Choose one of the options"
    assert ES.problems(c[0], ["france_army_9@paris"]) == "france_army_9@paris is not one of the options"
    assert ES.problems(c[0], ["france_army_1@paris"]) is None
    ES.answer(ms, c[0], ["france_army_1@paris"])
    assert not _one(ms, "france_army_1") and len([m for m in ms if m["type"].startswith("france_army")]) == 4


# ── 20.8: independence (L-1, N-2, R-2) ───────────────────────────────────────

def test_independence_displaces_the_units_and_costs_the_loser_stability():
    ms = _ms({"kind": "piece", "type": "woi", "space": "greece", "face": 1},
             {"kind": "piece", "type": "woi", "space": "serbia", "face": 1},
             {"kind": "piece", "type": "ottoman_army_4", "space": "serbia"})
    was = STAB.value(ms, "ottoman")
    rep = _run(ms)
    ind = _step(rep, "independence")
    assert [s["space"] for s in ind] == ["greece", "serbia"]
    assert STAB.value(ms, "ottoman") == was - 1                            # Serbia was Ottoman; Greece a minor's
    assert f"Ottoman Empire stability {was} → {was - 1}" in ind[1]["text"]
    # the Ottoman army leaves Serbia for the closest Ottoman space with a LoC (5.7): several
    # at the same distance, the Ottoman player's choice
    c = _choice(rep, "displace")
    assert len(c) == 1 and c[0]["who"] == "ottoman" and len(c[0]["options"]) > 1
    assert "Ottoman Empire chooses where its units go" in ind[1]["text"]
    assert _one(ms, "ottoman_army_4")[0]["space"] == "serbia"                   # until it chooses
    to = c[0]["options"][-1]["id"]
    ES.answer(ms, c[0], [to])
    army = _one(ms, "ottoman_army_4")[0]
    assert army["space"] == to and Control(ms).controller(to) == "ottoman"


def test_several_flags_are_the_choice_of_the_player_who_loses_the_space():
    ms = _ms({"kind": "piece", "type": "woi", "space": "bosnia", "face": 1},
             {"kind": "piece", "type": "ottoman_army_4", "space": "bosnia"})
    rep = _run(ms, gv={"ie_auto": ["end", "hand"]})
    c = _choice(rep, "flags")
    assert c and c[0]["who"] == "ottoman" and [o["id"] for o in c[0]["options"]] == ["bosnia", "serbia"]
    assert _one(ms, "ottoman_army_4")[0]["space"] != "bosnia"               # displaced all the same
    ES.answer(ms, c[0], ["serbia"])
    assert Control(ms).owner("bosnia") == "serbia"
    # the switch: the first flag printed, no question
    ms = _ms({"kind": "piece", "type": "woi", "space": "bosnia", "face": 1})
    rep = _run(ms, gv={"ie_rules": {"end": {"several_flags": "first"}}})
    assert not _choice(rep, "flags") and Control(ms).owner("bosnia") == "bosnia"
    # or the moderator's: its reading, and a game without "hand" in ie_auto
    for gv in ({"ie_auto": ["end", "hand"], "ie_rules": {"end": {"several_flags": "moderator"}}}, {"ie_auto": ["end"]}):
        ms = _ms({"kind": "piece", "type": "woi", "space": "bosnia", "face": 1})
        assert _choice(_run(ms, gv=gv), "flags")[0]["who"] == "moderator"


def test_india_independent_loses_the_fort_and_all_indian_armies_but_one():
    ms = _ms({"kind": "piece", "type": "woi", "space": "india", "face": 1},
             {"kind": "piece", "type": "uk_india_fort", "space": "india"},
             {"kind": "piece", "type": "uk_indian_2", "space": "bengal"},
             {"kind": "piece", "type": "uk_indian_3", "space": "bengal"})
    rep = _run(ms)
    assert not _one(ms, "uk_india_fort") and rep["flags"] == {"india_independent": True}
    c = _choice(rep, "india_keep")
    assert c and c[0]["who"] == "uk" and len(c[0]["options"]) == 3
    # the Indian army in India was displaced (5.7), to Bengal, the closest UK space
    assert _one(ms, "uk_indian_1")[0]["space"] == "bengal"
    ES.answer(ms, c[0], ["uk_indian_3@bengal"])
    assert [m["type"] for m in ms if m["type"].startswith("uk_indian")] == ["uk_indian_3"]


# ── 33.2: the Indian armies (M-12) ───────────────────────────────────────────

def test_indian_armies_displace_to_bengal_or_india_at_the_end_of_the_turn():
    ms = _ms({"kind": "piece", "type": "uk_indian_2", "space": "egypt"},
             {"kind": "piece", "type": "uk_indian_3", "space": "afghanistan"})
    rep = _run(ms)
    assert _one(ms, "uk_indian_3")[0]["space"] == "india"                    # the closer (one connection)
    assert "UK 3rd Indian Army from Afghanistan to India" in _step(rep, "india")[0]["text"]
    c = _choice(rep, "india_return")
    assert c and c[0]["who"] == "uk" and [o["id"] for o in c[0]["options"]] == ["bengal", "india"]
    ES.answer(ms, c[0], ["india"])
    assert _one(ms, "uk_indian_2")[0]["space"] == "india"


# ── stability (N-1, N-3, N-4) ────────────────────────────────────────────────

def test_stability_stays_on_its_track():
    ms = _ms()
    s = STAB.value(ms, "france")
    assert STAB.change(ms, "france", 10)["to"] == STAB.TOP
    assert STAB.change(ms, "france", -10) == {"power": "france", "from": 6, "to": 0, "lost": 6}
    assert STAB.value(ms, "france") == 0 and s is not None


def test_france_at_stability_1_becomes_the_third_republic_but_not_in_the_great_war():
    ms = _ms()
    ch = STAB.change(ms, "france", -(STAB.value(ms, "france") - 1))
    assert STAB.after_change(ms, ch, great_war=True)["third_republic"] is None
    assert STAB.government(ms) == 0
    assert STAB.after_change(ms, ch)["third_republic"]["stability"] == 1
    assert STAB.government(ms) == 1
    assert STAB.third_republic(ms) is None                                  # once


def test_unstable_situation_counts_the_nationalities_with_rights():
    ms = _ms()
    assert STAB.unstable_roll(ms, 5) == {"die": 5, "drm": 0, "total": 5, "ok": False}
    ms += [{"kind": "piece", "type": "austria_citizenship", "space": "pd.austria.citizenship.polish"},
           {"kind": "piece", "type": "austria_citizenship", "space": "pd.austria.citizenship.czech", "face": 1}]
    assert STAB.unstable_roll(ms, 4)["ok"] and STAB.unstable_roll(ms, 3)["total"] == 5
    ch = STAB.change(ms, "austria", -1)
    assert STAB.after_change(ms, ch)["unstable"] and not STAB.after_change(ms, ch, great_war=True)["unstable"]
    out = ES.answer(ms, {"kind": "unstable", "rule": "33.4", "data": {}}, ["marker"])
    assert {"kind": "piece", "type": "card_minus1", "space": "pd.austria.events"} in ms and "-1 card" in out["text"]


def test_metternich_offers_the_minors_without_an_opponents_diplomacy_marker():
    ms = _ms()
    ids = [o["id"] for o in ES.metternich_options(ms)]
    # the set-up: Belgium (UK), Sardinia (France) and Romania (Russia) hold one
    assert "belgium" not in ids and "sardinia" not in ids and "romania" not in ids
    assert "bavaria" in ids and "two_sicilies" in ids
    ES.answer(ms, {"kind": "metternich", "rule": "33.4", "data": {}}, ["bavaria", "two_sicilies"])
    assert {(m["space"], m.get("face")) for m in ms if m["type"] == "austria_dipl"} == {("bavaria", 1), ("naples", 1)}


def test_a_game_without_the_sequence_keeps_the_old_steps():
    ms = _ms({"kind": "piece", "type": "france_sq", "space": "west_med"})
    counts = {p: T.key_counts(ms, p) for p in EP.IE_PLAYERS}
    rep = EP.run(ms, T.board(), counts, {}, {}, 1)
    assert "seq" not in rep and "steps" not in rep
    assert [m["space"] for m in ms if m["type"] == "france_sq"].count("west_med") == 1     # by hand, as before


# ── through the API ──────────────────────────────────────────────────────────

def _finish_diplomacy(admin_api, gid):
    for _ in range(20):
        d = admin_api("GET", f"/games/{gid}/diplomacy").json()
        if d.get("status") != "active":
            return
        _P["f"](SEAT[d["current_proposer_faction"]])("POST", f"/games/{gid}/diplomacy/end-round")


def _gv(db, gid):
    db.expire_all()
    return db.get(cm.CastleGame, gid).game_variables


def _set(db, gid, **kw):
    db.expire_all()
    g = db.get(cm.CastleGame, gid)
    gv = dict(g.game_variables)
    gv.update(copy.deepcopy(kw))
    g.game_variables = gv
    flag_modified(g, "game_variables")
    db.commit()


def _all_pass(db, gid):
    db.expire_all()
    for p in db.query(cm.CastleGamePlayer).filter_by(game_id=gid, status="confirmed"):
        if p.faction != "moderator":
            p.passed_current_turn = True
    db.commit()


def _seq(admin_api, gid):
    return admin_api("GET", f"/games/{gid}/ie/seq").json()


def _act(api, gid, f, kind, ok=True, **args):
    return api("POST", f"/games/{gid}/ie/action", params={"faction": f}, json={"kind": kind, "args": args}, ok=ok)


def _journal(db, gid, kind):
    db.expire_all()
    return [r.action_data for r in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type=kind).order_by(cm.CastleActionLog.id)]


def _game(new_game, admin_api, db, *extra):
    gid = new_game("ie")["id"]
    _finish_diplomacy(admin_api, gid)
    # Metternich's Legacy (33.4, B-7): Austria's choice at the end of turn 1's Diplomacy
    c = [p for p in _seq(admin_api, gid)["seq"]["pending"] if p.get("what") == "choice"]
    assert [x["kind"] for x in c] == ["metternich"] and c[0]["who"] == "austria" and c[0]["pick"] == 2
    _act(_P["f"](SEAT["austria"]), gid, "austria", "end_choice", id=c[0]["id"], picks=["bavaria", "saxony"])
    assert {(m["space"], m.get("face")) for m in _gv(db, gid)["ie_markers"] if m["type"] == "austria_dipl"} == \
        {("bavaria", 1), ("saxony", 1)}
    # without "hand" (28 Dec 2026): Militarism's army step is not asked (tests/test_ie_byhand_b.py does)
    _set(db, gid, ie_markers=_ms(*extra), ie_auto=[x for x in _gv(db, gid)["ie_auto"] if x != "hand"])
    _all_pass(db, gid)
    return gid


def _militarism(gid, powers=POWERS):
    for f in powers:
        _P["f"](SEAT[f])("POST", f"/games/{gid}/ie/militarism", json={"kind": "army"}, params={"faction": f})


def test_the_end_phase_runs_with_the_last_militarism_and_waits_for_the_choices(new_game, admin_api, db):
    gid = _game(new_game, admin_api, db,
                {"kind": "piece", "type": "germany_sq", "space": "baltic"},
                {"kind": "piece", "type": "france_army_5", "space": "brittany"},
                {"kind": "piece", "type": "france_sq", "space": "west_med"})
    _militarism(gid, POWERS[:-1])
    assert _gv(db, gid).get("ie_end_steps_turn") is None                   # one power still to choose
    _militarism(gid, POWERS[-1:])
    gv = _gv(db, gid)
    assert gv["ie_end_steps_turn"] == 1
    assert [m["space"] for m in gv["ie_markers"] if m["type"] == "france_sq"].count("provence") == 2
    rows = _journal(db, gid, "ie_end_phase_steps")
    assert len(rows) == 1 and rows[0]["reason"] == "militarism" and rows[0]["seq"] is True
    assert "_seq" not in rows[0] and "steps" not in rows[0]
    assert any("Provence" in r["text"] for r in _journal(db, gid, "ie_end_port"))
    assert _journal(db, gid, "ie_end_build") and _journal(db, gid, "ie_end_excess")
    # the top bar waits for Germany (a port) and France (an army too many)
    s = _seq(admin_api, gid)
    assert s["waiting"]["who"] == ["germany", "france"] and "choices" in s["waiting"]["what"]
    # the turn does not advance before
    from app.castle import deck_engine as de
    db.expire_all()
    with pytest.raises(ValueError, match="waiting for: Germany, France"):
        de.advance_turn_manually(db, db.get(cm.CastleGame, gid), 1, "test")
    db.rollback()
    ge, fr = _P["f"](SEAT["germany"]), _P["f"](SEAT["france"])
    m = ge("GET", f"/games/{gid}/ie/impulse/menu", params={"faction": "germany"}).json()
    o = [o for o in m["options"] if o["kind"] == "end_choice"]
    assert len(o) == 1 and o[0]["ok"] and o[0]["choice"]["kind"] == "port"
    cid = o[0]["args"]["id"]
    # P1: a wrong pick, or someone else's answer, is refused (never guessed)
    bad = _act(ge, gid, "germany", "end_choice", ok=False, id=cid, picks=["berlin"])
    assert bad.status_code == 400 and "not one of the options" in bad.json()["detail"]
    fc = next(p for p in _seq(admin_api, gid)["seq"]["pending"] if p.get("who") == "france")
    other = _act(ge, gid, "germany", "end_choice", ok=False, id=fc["id"], picks=fc["default"])
    assert other.status_code == 400 and "France's" in other.json()["detail"]
    _act(ge, gid, "germany", "end_choice", id=cid, picks=["prussia"])
    assert [m["space"] for m in _gv(db, gid)["ie_markers"] if m["type"] == "germany_sq"] == ["prussia"]
    # the moderator answers for France (P9)
    _act(admin_api, gid, "france", "end_choice", id=fc["id"], picks=["france_army_5@brittany"])
    assert not [m for m in _gv(db, gid)["ie_markers"] if m["type"] == "france_army_5"]
    lines = _journal(db, gid, "ie_end_choice")
    assert [x["kind"] for x in lines] == ["metternich", "port", "excess"] and not any(x["default"] for x in lines)
    assert not [p for p in _seq(admin_api, gid)["seq"]["pending"] if p.get("what") == "choice"]
    db.expire_all()
    de.advance_turn_manually(db, db.get(cm.CastleGame, gid), 1, "test")
    db.commit()
    assert db.get(cm.CastleGame, gid).current_turn == 2


def test_the_turn_advance_answers_what_is_left_by_default(new_game, admin_api, db):
    from app.castle import deck_engine as de
    gid = _game(new_game, admin_api, db, {"kind": "piece", "type": "germany_sq", "space": "baltic"})
    game = db.get(cm.CastleGame, gid)
    de._ie_reset_turn_tracks(db, game, 1, None, "system")        # the End Phase not run: run, then defaults
    db.commit()
    lines = _journal(db, gid, "ie_end_choice")
    assert [x["kind"] for x in lines][-1] == "port" and lines[-1]["default"] is True
    assert "[by default at the turn advance]" in lines[-1]["text"]
    assert [m["space"] for m in _gv(db, gid)["ie_markers"] if m["type"] == "germany_sq"] == ["pomerania"]
    assert not [p for p in _gv(db, gid)["ie_seq"]["pending"] if p.get("what") == "choice"]


def test_a_game_without_the_sequence_runs_the_old_steps_by_the_button(new_game, admin_api, db):
    gid = _game(new_game, admin_api, db, {"kind": "piece", "type": "germany_sq", "space": "baltic"})
    admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"on": False})
    _militarism(gid)
    assert _gv(db, gid).get("ie_end_steps_turn") is None                   # no run with the last choice
    rep = admin_api("POST", f"/games/{gid}/ie/end-phase-steps").json()
    assert "seq" not in rep
    assert [m["space"] for m in _gv(db, gid)["ie_markers"] if m["type"] == "germany_sq"] == ["baltic"]
    assert not _journal(db, gid, "ie_end_port") and not _journal(db, gid, "ie_end_build")


def test_unstable_situation_after_expand_citizenship(new_game, admin_api, db, monkeypatch):
    from app.castle.games.ie import end_db as END

    class Rng:
        def die(self, sides=6, why=""):
            assert why.startswith("IE 33.4")
            return 1

    gid = _game(new_game, admin_api, db)
    monkeypatch.setattr(END, "_rng", lambda db_, g: Rng())
    game = db.get(cm.CastleGame, gid)
    END.unstable(db, game, None, "test", "Expand Citizenship")
    db.commit()
    line = _journal(db, gid, "ie_end_stability")[-1]
    assert line["total"] == 1 and not line["ok"] and "discards a random card or takes" in line["text"]
    c = [p for p in _seq(admin_api, gid)["seq"]["pending"] if p.get("kind") == "unstable"]
    assert c and c[0]["who"] == "austria"
    au = _P["f"](SEAT["austria"])
    hand = lambda: [x for x in au("GET", f"/games/{gid}/hand", params={"faction": "austria"}).json()
                    if x.get("state") == "in_hand"]
    n = len(hand())
    _act(au, gid, "austria", "end_choice", id=c[0]["id"], picks=["discard"])
    assert len(hand()) == n - 1 and _journal(db, gid, "random_discard")


def test_the_zouaves_come_back_at_the_start_of_a_prep_phase(new_game, admin_api, db):
    from app.castle.games.ie import sequence_db as DB
    gid = _game(new_game, admin_api, db)
    _set(db, gid, ie_markers=_ms(drop=("france_zouave",)))
    game = db.get(cm.CastleGame, gid)
    game.current_turn = 2
    DB.sync(db, game)
    db.commit()
    zs = [m for m in _gv(db, gid)["ie_markers"] if m["type"] == "france_zouave"]
    assert zs == [{"kind": "piece", "type": "france_zouave", "space": "algeria"}]
    assert _journal(db, gid, "ie_prep_zouaves")


def test_a_game_that_had_the_sequence_before_goes_on_as_before(new_game, admin_api, db):
    """A game being played with the sequence before IE-4/IE-6 (staging, 22 Dec 2026): no
    "ie_auto" in it. The last Militarism runs nothing by itself, the ships stay where they
    are, no choice holds the turn; the menu still offers to declare a move, and a build
    places no pacification marker. The moderator switches them on (rules {"auto": [...]})."""
    gid = _game(new_game, admin_api, db, {"kind": "piece", "type": "germany_sq", "space": "baltic"})
    g = _gv(db, gid)
    assert g["ie_auto"][:4] == ["end", "move", "war", "gw"]                       # a new game has them
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    gv = dict(game.game_variables); gv.pop("ie_auto"); game.game_variables = gv
    flag_modified(game, "game_variables"); db.commit()
    _militarism(gid)
    assert _gv(db, gid).get("ie_end_steps_turn") is None                   # no run with the last choice
    assert [m["space"] for m in _gv(db, gid)["ie_markers"] if m["type"] == "germany_sq"] == ["baltic"]
    assert not _journal(db, gid, "ie_end_port") and not _journal(db, gid, "ie_end_build")
    from app.castle.games.ie import move as MOVE
    assert not MOVE.declared(_gv(db, gid), "redeploy")
    # the moderator switches IE-6 on: from now on it runs, as in a new game
    r = admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"on": None, "rules": {"auto": ["end"]}}).json()
    assert r["auto"] == ["end"]
    assert admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"on": None, "rules": {"auto": ["peace"]}},
                     ok=False).status_code == 400
    from app.castle.games.ie import end_db as END
    db.expire_all()
    assert END.live(db.get(cm.CastleGame, gid))

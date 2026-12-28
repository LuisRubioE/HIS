"""IE: the End Phase steps the server does (castle/games/ie/end_phase.py,
deck_engine.ie_end_phase_steps; the rulebook 20.1, 20.2, 20.5, 20.7, 20.8, 20.10,
33.1, 33.2.3, 33.4; the manpower tables of the player displays; the IE test
table's answers and the owner's rulings, 30 November 2026)."""
import copy
import json
import os

import pytest

from app.castle import ie_tracks as T
from app.castle import models as cm
from app.castle.games.ie import end_phase as E
from tests.conftest import FACTIONS

BOARD = json.load(open(os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "castle", "static", "data",
                                    "ie-board.json")))
INITIAL = BOARD["initialMarkers"]


def _ms(*extra, drop=()):
    ms = [copy.deepcopy(m) for m in INITIAL if m.get("type") not in drop]
    return ms + [dict(m) for m in extra]


def _run(ms, militarism=None, bonus=None, turn=1):
    counts = {p: T.key_counts(ms, p) for p in E.IE_PLAYERS}
    bonus = {} if bonus is None else bonus
    rep = E.run(ms, T.board(), counts, militarism or {}, bonus, turn)
    return rep, bonus


def _mp(ms, t):
    return E._at(E._one(ms, t))


# ── 20.5: the tables ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("power,keys,mp", [
    ("germany", 2, 1), ("germany", 3, 2), ("germany", 8, 3), ("germany", 12, 5), ("germany", 14, 5),
    ("russia", 2, 2), ("russia", 6, 3), ("russia", 7, 4), ("russia", 15, 6),
    ("uk", 2, 1), ("uk", 4, 2), ("uk", 5, 3),
    ("ottoman", 2, 1), ("ottoman", 6, 2), ("ottoman", 9, 3), ("ottoman", 13, 4),
])
def test_the_tables_of_the_player_displays(power, keys, mp):
    assert E.from_table(E.TABLES[power], keys) == mp


@pytest.mark.parametrize("keys,mp", [(3, 0), (4, 1), (7, 1), (8, 2), (12, 3), (16, 3), (17, 4)])
def test_the_uk_colonial_manpower(keys, mp):
    assert E.from_table(E.UK_COLONIAL, keys) == mp


def test_the_printed_setup_is_what_the_tables_give():
    ms = _ms()
    before = {m["type"]: m["space"] for m in ms if "manpower" in m["type"]}
    rep, _ = _run(ms)
    assert {m["type"]: m["space"] for m in ms if "manpower" in m["type"]} == before
    assert rep["over"] == []                                          # nobody over the limit either


def test_france_colonial_bonus_and_the_tsrr():
    ms = _ms()
    counts = {p: T.key_counts(ms, p) for p in E.IE_PLAYERS}
    counts["france"] = {"t": 9, "c": 6}
    counts["russia"] = {"t": 13, "c": 0}
    new = E.manpower(ms + [{"type": "russia_tsrr", "space": "pd.russia.events", "face": 1}], T.board(), counts, {})
    assert new["france_manpower"]["value"] == 5                        # 4 + 1
    assert new["russia_manpower"]["value"] == 6                        # 13 + 2 = 15 keys


def test_armies_over_the_new_limit_are_listed():
    ms = _ms({"kind": "piece", "type": "france_army_5", "space": "brittany"})
    rep, _ = _run(ms)
    assert rep["over"] == [{"power": "france", "type": "france_manpower", "armies": 5, "limit": 4}]
    assert len([m for m in ms if m["type"].startswith("france_army")]) == 5     # the player removes one


# ── 20.5: the two bonuses, for good ──────────────────────────────────────────

def test_imperial_germany_once_unified_and_for_the_rest_of_the_game():
    unif = [s["id"] for s in BOARD["spaces"] if s.get("unif") == "germany"]
    ms = _ms(*[{"kind": "piece", "type": "germany_dipl", "space": s} for s in unif])   # diplomacy counts
    assert E.germany_unified(ms, T.board())
    rep, bonus = _run(ms, turn=3)
    assert bonus == {"germany": 3}
    g = next(x for x in rep["manpower"] if x["type"] == "germany_manpower")
    assert g["to"] == 3 and "Imperial Germany" in g["why"]            # 5 keys: 2, + 1
    rep, bonus = _run(_ms(), bonus=bonus, turn=4)                      # not unified any more: it stays
    assert next(x for x in rep["manpower"] if x["type"] == "germany_manpower")["to"] == 3


def test_a_new_way_forward_needs_full_citizenship_and_a_space():
    cit = lambda nat, face=1: {"kind": "piece", "type": "austria_citizenship", "space": f"pd.austria.citizenship.{nat}", "face": face}
    # Lombardy (an Italian unification space), Bohemia, Hungary: Austrian; Croatia too
    four = [cit("italian"), cit("czech"), cit("hungarian"), cit("croat")]
    assert E.austrian_citizenships(_ms(*four), T.board()) == ["italian", "czech", "croat", "hungarian"]
    _, bonus = _run(_ms(*four))
    assert bonus == {"austria": 1}
    rights = four[:3] + [cit("croat", 0)]                              # rights are not citizenship
    _, bonus = _run(_ms(*rights))
    assert bonus == {}
    no_space = four[:3] + [cit("serbian")]                             # Serbia is not Austrian
    _, bonus = _run(_ms(*no_space))
    assert bonus == {}


# ── 20.1, 20.2 ───────────────────────────────────────────────────────────────

def test_forts_degrade_and_militarism_keeps_one():
    ms = _ms({"kind": "piece", "type": "fort", "space": "vienna", "face": 1},
             {"kind": "piece", "type": "fort", "space": "berlin", "face": 2},
             {"kind": "piece", "type": "fort", "space": "prussia", "face": 2},
             {"kind": "piece", "type": "uk_india_fort", "space": "india", "face": 1})
    rep, _ = _run(ms, militarism={"austria": {"kind": "fort", "space": "vienna"},
                                  "germany": {"kind": "fort", "space": "berlin"}})
    forts = {m["space"]: m.get("face", 0) + 1 for m in ms if m["type"] == "fort"}
    assert forts == {"vienna": 2, "berlin": 2, "prussia": 2}            # the level 1 forts of the setup are gone
    assert any(m["type"] == "uk_india_fort" and m["face"] == 1 for m in ms)
    assert {"space": "vienna", "from": 2, "to": 2, "maintained": True} in rep["forts"]


def test_militarism_choices_are_checked():
    ms = _ms({"kind": "piece", "type": "fort", "space": "berlin", "face": 2})
    assert "level 3" in E.militarism_problem(ms, "germany", {"kind": "fort", "space": "berlin"})
    assert "not yours" in E.militarism_problem(ms, "germany", {"kind": "fort", "space": "champagne"})
    assert "no fort" in E.militarism_problem(ms, "germany", {"kind": "fort", "space": "prussia"})
    assert E.militarism_problem(ms, "france", {"kind": "fort", "space": "champagne"}) is None
    assert E.militarism_problem(ms, "france", {"kind": "army"}) is None
    assert [f["space"] for f in E.own_forts(ms, "russia")] == ["st_petersburg", "sevastopol"]


# ── 20.7, 20.8, 20.10 ────────────────────────────────────────────────────────

def test_truces_wois_and_world_tension():
    ms = _ms({"kind": "piece", "type": "france_truce", "space": "pd.germany.events", "face": 0},
             {"kind": "piece", "type": "germany_truce", "space": "pd.france.events", "face": 1},
             {"kind": "piece", "type": "woi", "space": "serbia", "face": 0},
             {"kind": "piece", "type": "woi", "space": "greece", "face": 1},
             {"kind": "piece", "type": "woi", "space": "bohemia", "face": 1},
             drop=("wtt",))
    ms.append({"kind": "piece", "type": "wtt", "space": "wtt.3"})
    rep, _ = _run(ms)
    assert [m for m in ms if m["type"].endswith("_truce")] == [
        {"kind": "piece", "type": "germany_truce", "space": "pd.france.events", "face": 0}]
    assert [(m["space"], m["face"]) for m in ms if m["type"] == "woi"] == [("serbia", 1)]
    assert rep["wois"]["independent"] == [{"space": "greece", "loser": None, "marked": "own"},    # a minor's own space
                                          {"space": "bohemia", "loser": "austria", "marked": "imp"}]
    assert [m["space"] for m in ms if m["type"] == "imp"].count("bohemia") == 1    # 4.7.1: now Czech
    assert E._one(ms, "wtt")["space"] == "wtt.2"
    ms = _ms()
    _run(ms)
    assert E._one(ms, "wtt")["space"] == "wtt.0"                       # never below 0


# ── the button, the choice and the turn advance ──────────────────────────────

def _setup(new_game, admin_api, extra=()):
    g = new_game("ie")
    gid = g["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {
        "ie_board": True, "ie_markers": copy.deepcopy(INITIAL) + list(extra)}})
    return gid


def _all_pass(db, gid):
    for p in db.query(cm.CastleGamePlayer).filter_by(game_id=gid, status="confirmed"):
        if p.faction != "moderator":
            p.passed_current_turn = True
    db.commit()


def test_the_button_with_a_militarism_choice(new_game, admin_api, player_api, db):
    gid = _setup(new_game, admin_api)
    # a game without the sequence (with it, the last choice runs the End Phase: test_ie_end_seq.py)
    admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"on": False})
    france = player_api(f"p{FACTIONS['ie'].index('france') + 1}")
    # Georgios, 13 Dec 2026: chosen once every power has passed (a later attack could spoil it)
    soon = france("POST", f"/games/{gid}/ie/militarism", json={"kind": "army"}, params={"faction": "france"}, ok=False)
    assert soon.status_code == 400 and "every power has passed" in soon.json()["detail"]
    early = france("POST", f"/games/{gid}/ie/end-phase-steps", ok=False)
    assert early.status_code == 400 and "every power has passed" in early.json()["detail"]
    _all_pass(db, gid)
    bad = france("POST", f"/games/{gid}/ie/militarism", json={"kind": "fort", "space": "lombardy"},
                 params={"faction": "france"}, ok=False)
    assert bad.status_code == 400 and "not yours" in bad.json()["detail"]
    r = france("POST", f"/games/{gid}/ie/militarism", json={"kind": "fort", "space": "champagne"},
               params={"faction": "france"}).json()
    assert r["militarism"]["space"] == "champagne"
    # 13 Dec 2026: not before every power has chosen (the forts would degrade without their choice)
    early = france("POST", f"/games/{gid}/ie/end-phase-steps", ok=False)
    assert early.status_code == 400 and "still to choose" in early.json()["detail"] and "France" not in early.json()["detail"]
    for f in FACTIONS["ie"]:
        if f != "france":
            player_api(f"p{FACTIONS['ie'].index(f) + 1}")("POST", f"/games/{gid}/ie/militarism", json={"kind": "army"}, params={"faction": f})
    rep = france("POST", f"/games/{gid}/ie/end-phase-steps").json()
    ms = admin_api("GET", f"/games/{gid}").json()["game_variables"]["ie_markers"]
    assert [m["space"] for m in ms if m["type"] == "fort"] == ["champagne"]
    assert rep["militarism"]["france"] == {"kind": "fort", "space": "champagne"}
    again = france("POST", f"/games/{gid}/ie/end-phase-steps", ok=False)
    assert again.status_code == 400 and "already" in again.json()["detail"]
    late = france("POST", f"/games/{gid}/ie/militarism", json={"kind": "army"}, params={"faction": "france"}, ok=False)
    assert late.status_code == 400


def test_the_turn_advance_runs_them_if_nobody_did(new_game, admin_api, db):
    from app.castle import deck_engine as de
    gid = _setup(new_game, admin_api)
    game = db.query(cm.CastleGame).get(gid)
    de._ie_reset_turn_tracks(db, game, game.current_turn or 1, None, "system")
    db.commit()
    rows = [r.action_data for r in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="ie_end_phase_steps").order_by(cm.CastleActionLog.id)]
    assert len(rows) == 1 and rows[0]["reason"] == "turn_advance"
    db.refresh(game)
    assert not [m for m in game.game_variables["ie_markers"] if m.get("type") == "fort"]


def test_not_in_the_great_war(new_game, admin_api, player_api):
    gid = _setup(new_game, admin_api)
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"great_war": True}})
    r = admin_api("POST", f"/games/{gid}/ie/end-phase-steps", ok=False)
    assert r.status_code == 400 and "Great War" in r.json()["detail"]


def test_the_militarism_comes_after_every_pass_and_before_the_turn_ends(new_game, admin_api, player_api, db):
    """Staging, 13 Dec 2026: the turn advance ran the End Phase (the forts degraded) before
    anybody had chosen; and, Georgios, a choice made before passing may be spoilt by a
    later attack. Now: pass freely; once every power has passed each chooses; the turn
    does not end before."""
    gid = _setup(new_game, admin_api)
    pl = db.query(cm.CastleGamePlayer).filter_by(game_id=gid, faction="germany").one()
    for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, held_by_player_id=pl.id, state="in_hand"):
        i.state, i.held_by_player_id = "discarded", None          # nothing left to play first
    db.add(cm.CastleDiplomacyPhase(game_id=gid, turn_number=1, status="completed", current_proposer_index=0))
    db.commit()
    who = player_api(f"p{FACTIONS['ie'].index('germany') + 1}")
    assert who("POST", f"/games/{gid}/end-turn", params={"faction": "germany"}).status_code == 200
    _all_pass(db, gid)
    from app.castle import deck_engine as de
    db.expire_all()
    with pytest.raises(ValueError, match="still to choose: .*Germany"):
        de.advance_turn_manually(db, db.query(cm.CastleGame).get(gid), 1, "test")
    for f in FACTIONS["ie"]:
        player_api(f"p{FACTIONS['ie'].index(f) + 1}")("POST", f"/games/{gid}/ie/militarism", json={"kind": "army"}, params={"faction": f})
    db.expire_all()
    assert not de._ie_militarism_missing(db, db.query(cm.CastleGame).get(gid))


def test_the_end_phase_alliance_resolution_waits_for_every_pass(new_game, admin_api, db):
    from app.castle import deck_engine as de
    gid = _setup(new_game, admin_api)
    game = db.query(cm.CastleGame).get(gid)
    with pytest.raises(ValueError, match="every power has passed"):
        de.ie_alliance_resolution(db, game, None, "test", reason="end_phase")
    de.ie_alliance_resolution(db, game, None, "test", reason="shifting_alliances")     # an event: any time

"""IE-5 and IE-7, what the war and the Great War still left to the table (games/ie/war_left.py,
gw_left.py, the Balkan crisis in gw.py; docs/CASTLE_IE_REGLAS_DISENO.md, IE-5 and IE-7, "Avance"
of 22 December): the initiative with three or more powers (14.3), K-3 in battle (5.6.2: -1, no
support), 19.11 after an amphibious assault, the trenches in battle
(28.1, 28.1.3), the National Will's ECs and bonus reserves (25.6, 25.6.1), Join Your Country's
Army (33.2), the GW combat cards (26.1) and a GW card's play (27.1, 27.4). The rulebook's
examples as acceptance tests (design 9.5): the Amphibious Assault Example, the Trench Battle
Example (Verdun), France's manpower in 20.5 and the Balkan example of 23.3.3, replayed with their
dice. What the server does by itself needs "war" (or "gw") in ie_auto; without it, and without the
sequence, nothing changes."""
import copy

import pytest
from sqlalchemy.orm.attributes import flag_modified

from app.castle import ie_tracks as T
from app.castle import models as cm
from app.castle.games.ie import end_phase as EP
from app.castle.games.ie import end_steps as ES
from app.castle.games.ie import gw as G
from app.castle.games.ie import gw_left as GL
from app.castle.games.ie import sequence as S
from app.castle.games.ie import war as W
from app.castle.games.ie import war_left as WL
from app.castle.games.ie import war_moves as WM

from .test_ie_war import Dice, _declared, _eng, _ms, _set as _wset
from .test_ie_war_moves import (POWERS, _act, _at, _edit, _gv, _journal, _markers, _pl, _set,  # noqa: F401
                                _war, _war_game, _players)
from . import test_ie_gw as GWT

NON_AUTO = ["end", "move"]           # a game that had the sequence before IE-5: no "war" in ie_auto


@pytest.fixture(autouse=True)
def _gw_players(player_api):
    GWT._PLAYER["f"] = player_api


_CHANGED: list = []          # the catalogue rows _gw_card changed: the catalogue is the session's


@pytest.fixture(autouse=True)
def _catalogue_back(db):
    yield
    for card, was in _CHANGED:
        if was is None:
            db.delete(card)
        else:
            for k, v in was.items():
                setattr(card, k, v)
    _CHANGED.clear()
    db.commit()


def _sq(db, gid, *spaces):
    return sorted(s for s in _at(db, gid, "france_sq") if s in spaces)


def _rig(monkeypatch, dice):
    """deck_engine's land battle dice, in order (the naval battles keep the game's own)."""
    from app.castle import deck_engine as de
    seq = iter(dice)

    class R:
        def die(self, sides=6, *, why=""):
            assert why.startswith("IE")
            return next(seq)
    monkeypatch.setattr(de, "rng_for", lambda db, game: R())


def _battle(api, gid):
    return api("GET", f"/games/{gid}/ie/land-battle").json()["battle"]


def _declare(api, gid, f, ok=True, **decl):
    return api("POST", f"/games/{gid}/ie/land-battle/declare", params={"faction": f},
               json=dict({"support": {}, "extra": 0}, **decl), ok=ok)


def _answer(api, gid, f, ok=True, **ans):
    return api("POST", f"/games/{gid}/ie/land-battle/answer", params={"faction": f}, json=ans, ok=ok)


def _mods(b, side):
    return {lbl: v for lbl, v in b["modifiers"][side]}


# ── 1. the initiative with three or more powers (14.3, H-15, IE-R23) ─────────

def test_the_initiative_of_four_powers_and_italy_ranks_cp_then_germany_then_industry_then_dice():
    gv, _l, _s = _declared(_ms())
    # Germany 3, the UK, France and Russia 3 with the same industry, Austria 2; Italy on Germany's side
    eng = _eng(gv, Dice(4, 4, 2, 3, 5, 1))        # France, the UK, Russia; twice
    w = eng.w
    w["sides"] = {"attacker": ["germany", "italy"], "defender": ["france", "uk", "russia", "austria"]}
    w["primary"] = {"attacker": "germany", "defender": "france"}
    for p, cp in (("uk", 3), ("france", 3), ("russia", 3), ("austria", 2)):
        w["cards"][p] = {"nid": f"x-{p}", "cp": cp}
    for p in ("uk", "france", "russia"):
        _wset(eng.ms, f"{p}_industry", f"pd.{p}.industry.3")
    eng._maneuver()
    # Germany first on the CP tie (Bewegungskrieg); the three-way tie rolled off, rerolled while two
    # dice match (4, 4, 2 then 3, 5, 1); Austria with fewer CP; Italy always last
    assert w["initiative"] == ["germany", "uk", "france", "russia", "austria", "italy"]
    assert len(eng.die.rolls) == 6 and all(why.startswith("IE 14.3") for _n, why in eng.die.rolls)
    assert w["budget"]["italy"] == 2 and w["budget"]["uk"] == 3 + 3 and w["turn_of"] == "germany"
    assert w["italy_by"] == "germany"


def test_the_war_impulses_go_round_the_initiative_skipping_who_has_nothing_left():
    war = {"initiative": ["germany", "uk", "france", "russia", "italy"], "turn_of": "germany", "passed": [],
           "budget": {"germany": 3, "uk": 0, "france": 2, "russia": 1, "italy": 2},
           "sides": {"attacker": ["germany", "italy"], "defender": ["uk", "france", "russia"]},
           "attacker": "germany", "defender": "france", "knocked_out": ["russia"]}
    WM.advance(war)
    assert war["turn_of"] == "france"                   # the UK has no budget; then France
    WM.advance(war)
    assert war["turn_of"] == "italy"                    # Russia is out of the war (15.6)
    assert WM.actor_of(war, "italy") == "germany"       # Italy's impulse is its primary's (IE-R2 open)
    WM.advance(war)
    assert war["turn_of"] == "germany"
    war["passed"] = ["germany", "france", "italy"]
    WM.advance(war)
    assert war["turn_of"] is None and WM.all_passed(war)


# ── 2. K-3 in battle (5.6.2): -1, no support ─────────────────────────────────

def _k3_game(new_game, admin_api, db, auto=None):
    """Germany at war with France: a German army in Westphalia and another alone in Burgundy, neither
    with a LoC on this board (loc.broken)."""
    gid = _war_game(new_game, admin_api, db, auto=auto)
    _edit(db, gid, add=[{"type": "germany_army_3", "space": "burgundy"}, {"type": "germany_army_4", "space": "westphalia"}])
    from app.castle.games.ie import loc as LOC
    assert {s["space"] for s in LOC.broken(_gv(db, gid), "germany")} >= {"burgundy", "westphalia"}
    assert not LOC.broken(_gv(db, gid), "france")
    return gid


def test_k3_a_stack_with_no_loc_fights_at_minus_one_and_gives_no_support(new_game, admin_api, db):
    gid = _k3_game(new_game, admin_api, db)
    ge = _pl("germany")
    _act(ge, gid, "germany", "war_battle", **{"from": "westphalia", "to": "alsace_lorraine"})
    b = _battle(admin_api, gid)
    assert _mods(b, "att")[WL.K3_LABEL] == -1 and WL.K3_LABEL not in _mods(b, "def")
    assert "burgundy" not in [o["space"] for o in b["support"]["att"]]
    r = _declare(ge, gid, "germany", ok=False, support={"burgundy": ["germany_army_3"]})
    assert r.status_code == 400 and "burgundy" in r.json()["detail"].lower()
    ge("POST", f"/games/{gid}/ie/land-battle/cancel", params={"faction": "germany"})
    # France attacks Westphalia: the defender has no LoC, France has
    _act(admin_api, gid, "france", "war_battle", **{"from": "alsace_lorraine", "to": "westphalia"})
    b = _battle(admin_api, gid)
    assert _mods(b, "def")[WL.K3_LABEL] == -1 and WL.K3_LABEL not in _mods(b, "att")


def test_without_war_in_ie_auto_k3_in_battle_is_the_tables_as_before(new_game, admin_api, db):
    gid = _k3_game(new_game, admin_api, db, auto=NON_AUTO)
    ge = _pl("germany")
    _act(ge, gid, "germany", "war_battle", **{"from": "westphalia", "to": "alsace_lorraine"})
    b = _battle(admin_api, gid)
    assert "burgundy" in [o["space"] for o in b["support"]["att"]]
    assert WL.K3_LABEL not in _mods(b, "att")


def test_the_battle_view_is_untouched_without_the_sequence_or_without_a_war_in_its_maneuver():
    mods = {"att": [("Firepower", 2)], "def": [("Firepower", 2)]}
    sup = {"att": [{"space": "x", "armies": [{"type": "a", "power": "germany", "fp": 2}], "max": 1, "why_half": []}],
           "def": []}
    af = [{"type": "germany_army_3", "_power": "germany", "_group": "army"}]
    gv = {"ie_markers": [], S.AUTO_KEY: list(S.AUTO)}                      # no ie_seq
    assert WL.battle_view(gv, {"att": "a", "dfn": "b"}, mods, sup, af, []) == (mods, sup)
    gv = {"ie_markers": [], "ie_seq": S.fresh(1, "action"), S.AUTO_KEY: list(S.AUTO)}   # no war
    assert WL.battle_view(gv, {"att": "a", "dfn": "b"}, mods, sup, af, []) == (mods, sup)
    gv["ie_seq"]["war"] = {"stage": "maneuver"}
    gv[S.AUTO_KEY] = NON_AUTO
    assert WL.battle_view(gv, {"att": "a", "dfn": "b"}, mods, sup, af, []) == (mods, sup)


# ── 3. the Amphibious Assault Example (19.10, 19.10.1, 33.2, 19.11) ──────────

def _brittany(new_game, admin_api, db, auto=None):
    """The UK at war with France, the UK's impulse: the British 1st Army and four UK naval units in
    the North Atlantic; in Brittany a French army and two French squadrons."""
    gid = _war_game(new_game, admin_api, db, attacker="uk", defender="france", initiative=["uk", "france"],
                    rules={"war": "enforce"}, auto=auto)
    _edit(db, gid, add=[{"type": "uk_army_1", "space": "north_atlantic"}] + [{"type": "uk_sq", "space": "north_atlantic"}] * 4
          + [{"type": "france_army_4", "space": "brittany"}, {"type": "france_sq", "space": "brittany"}],
          drop=lambda m: m["type"] in ("uk_army_1", "france_army_4"))
    return gid


def test_the_amphibious_assault_example(new_game, admin_api, db, monkeypatch):
    """19.10: the UK takes a land battle action, an amphibious assault on Brittany from the North
    Atlantic (it began its impulse there; four UK naval units against two). Even: UK 2 FP, +1
    Professional Army (a national characteristic: typed in here unless the battle shows it), -1
    amphibious; France 2 FP. UK 4, FR 2: one loss each; France retreats to
    Paris, the British 1st Army advances into Brittany; the French squadrons displace into the
    North Atlantic and a naval battle is fought (19.11)."""
    gid = _brittany(new_game, admin_api, db)
    assert _sq(db, gid, "brittany", "north_atlantic") == ["brittany", "brittany"]
    _rig(monkeypatch, [4, 2])
    uk, fr = _pl("uk"), _pl("france")
    res = _act(uk, gid, "uk", "war_battle", **{"from": "north_atlantic", "to": "brittany"}).json()
    assert not res.get("warnings")                           # 4 against 2: twice the defender's ships
    b = _battle(admin_api, gid)
    assert b["amphibious"] and {u["type"] for u in b["att_force"]} == {"uk_army_1"}
    pro = {k: v for k, v in _mods(b, "att").items() if "Professional Army" in k}
    assert {k: v for k, v in _mods(b, "att").items() if k not in pro} == {"Firepower": 2,
                                                                         "Amphibious assault (19.10)": -1}
    assert _mods(b, "def") == {"Firepower": 2}
    # 19.10.1: the attacker's space is the box: support only from spaces next to Brittany, one army each
    assert all(o["max"] == 1 for o in b["support"]["att"] + b["support"]["def"])
    _declare(uk, gid, "uk", extra=0 if pro else 1, notes="" if pro else "Professional Army (33.2)")
    _declare(fr, gid, "france")
    last = _gv(db, gid)["ie_last_battle"]
    assert last["totals"] == {"att": 2, "def": 2} and last["bdrm"] == 0 and last["diff"] == 2
    assert (last["result"]["att"], last["result"]["def"], last["result"]["victor"]) == (1, 1, "att")
    for _ in range(6):
        b = _battle(admin_api, gid)
        if not b:
            break
        if b["step"] == "retreat":
            key = b["choices"]["units"][0]["key"]
            assert "paris" in b["choices"]["options"]
            _answer(fr, gid, "france", dest={key: "paris"})
        else:
            _answer(admin_api, gid, b.get("answering") or "uk")
    assert not _gv(db, gid).get("ie_battle")
    army = lambda t: next(m for m in _markers(db, gid) if m["type"] == t)  # noqa: E731
    assert (army("france_army_4")["space"], army("france_army_4").get("face")) == ("paris", 1)
    assert (army("uk_army_1")["space"], army("uk_army_1").get("face")) == ("brittany", 1)
    # 19.11: the French squadrons displace into the box the assault came from, and attack there
    assert _sq(db, gid, "brittany", "north_atlantic") == ["north_atlantic", "north_atlantic"]
    nb = _gv(db, gid).get("ie_naval") or {}
    assert (nb.get("attacker"), nb.get("space"), nb.get("against")) == ("france", "north_atlantic", ["uk"])
    line = _journal(db, gid, "ie_war_battle")[-1].action_data
    assert "19.11" in line["text"]


def test_an_amphibious_assault_short_of_ships_or_without_war_in_ie_auto(new_game, admin_api, db, monkeypatch):
    gid = _brittany(new_game, admin_api, db, auto=NON_AUTO)
    _edit(db, gid, drop=lambda m: m["type"] == "uk_sq" and m["space"] == "north_atlantic")
    _edit(db, gid, add=[{"type": "uk_sq", "space": "north_atlantic"}] * 3)
    uk = _pl("uk")
    r = _act(uk, gid, "uk", "war_battle", ok=False, **{"from": "north_atlantic", "to": "brittany"})
    assert r.status_code == 400 and "twice" in r.json()["detail"]             # 3 against 2, "enforce"
    _act(admin_api, gid, "uk", "war_battle", **{"from": "north_atlantic", "to": "brittany"})   # the moderator
    assert _battle(admin_api, gid)["amphibious"]
    # the battle won without "war" in ie_auto: the ships wait for the table (war["j9"], the journal)
    st = copy.deepcopy(_gv(db, gid)["ie_seq"])
    _set(db, gid, ie_battle=None)
    game = db.get(cm.CastleGame, gid)
    ms = [dict(m, space="brittany") if m["type"] == "uk_army_1" else m for m in _markers(db, gid)
          if m["type"] != "france_army_4"]
    _set(db, gid, ie_markers=ms, ie_seq=st)
    game = db.get(cm.CastleGame, gid)
    WM.after_land_battle(db, game, {"att": "north_atlantic", "dfn": "brittany", "amphibious": True,
                                    "result": {"victor": "att", "decisive": False}}, None, "test")
    db.commit()
    assert _sq(db, gid, "brittany", "north_atlantic") == ["brittany", "brittany"]
    assert _war(db, gid)["j9"][-1] == {"port": "brittany", "box": "north_atlantic", "actors": ["france"]}
    assert "the table moves them" in _journal(db, gid, "ie_war_battle")[-1].action_data["text"]


# ── 4. the Trench Battle Example (Verdun, 28.1) ──────────────────────────────

def _verdun(new_game, admin_api, db):
    """GW turn 2 on the Western Front, Germany's GW impulse; Machine Guns and Hydraulic Recoil."""
    gid = GWT._to_maneuver(new_game, admin_api, db)
    st = copy.deepcopy(_gv(db, gid)["ie_seq"])
    st["gw"]["war_turn"] = 2
    st["war"]["turn_of"] = "germany"
    st["war"]["impulse"] = None
    st["war"]["budget"]["germany"] = 5
    st["war"]["war_turn"] = 2
    west = ("belgium", "picardy", "alsace_lorraine", "champagne", "burgundy", "paris")
    units = [{"type": "germany_army_1", "space": "belgium"}, {"type": "germany_army_2", "space": "belgium"},
             {"type": "germany_army_3", "space": "belgium", "face": 1},
             {"type": "germany_army_4", "space": "picardy"}, {"type": "germany_army_5", "space": "picardy"},
             {"type": "uk_army_2", "space": "picardy"}, {"type": "uk_army_3", "space": "picardy"},
             {"type": "germany_army_6", "space": "alsace_lorraine"},
             {"type": "france_army_3", "space": "champagne"}, {"type": "france_army_5", "space": "champagne", "face": 1},
             {"type": "france_army_6", "space": "burgundy"}, {"type": "france_army_1", "space": "paris"},
             {"type": "trench_battle", "space": "picardy"},
             {"type": "germany_occupied", "space": "belgium"}, {"type": "germany_occupied", "space": "alsace_lorraine"},
             {"type": "germany_occupied", "space": "picardy"}]
    ms = [m for m in _markers(db, gid) if not (m.get("space") in west and
                                               (m["type"].endswith(("_army_1", "_army_2", "_army_3", "_ec", "_army"))
                                                or "_army_" in m["type"]))
          and m["type"] not in {u["type"] for u in units if u["type"] != "germany_occupied"}]
    ms += [dict(u, kind="piece") for u in units]
    _set(db, gid, ie_seq=st, ie_markers=ms, war_turn=2, ie_machine_guns=True, ie_hydraulic_recoil=True)
    return gid


def test_the_trench_battle_example_verdun(new_game, admin_api, db, monkeypatch):
    """28.1: Germany attacks Champagne (trenches) from Belgium, with a full-strength army. GE 5 FP
    plus 4 support (Picardy's two armies halved, they are in a trench battle; Alsace-Lorraine's at
    full): 9. FR 3 FP and its fort: 4, plus Burgundy 2 and Paris 2: 8 (the UK in Picardy cannot also
    support: two spaces). +1 BDRM, Technological Terror +2 (typed in: its event is the table's).
    GE 5 (+3) 8, FR 2 (3 by Machine Guns): +5, decisive. Hydraulic Recoil's single asterisk: GE adds
    a loss to both. FR 2 + 1 = 3 losses; GE 0 + 1 (the trench) + 1 = 2."""
    gid = _verdun(new_game, admin_api, db)
    _rig(monkeypatch, [5, 2])
    ge, fr = _pl("germany"), _pl("france")
    _act(ge, gid, "germany", "war_battle", **{"from": "belgium", "to": "champagne"})
    b = _battle(admin_api, gid)
    assert _mods(b, "att") == {"Firepower": 5}, b["modifiers"]
    assert _mods(b, "def") == {"Firepower": 3, "Fort (level 1)": 1}
    pic = next(o for o in b["support"]["att"] if o["space"] == "picardy")
    assert WL.TRENCH_HALF in pic["why_half"] and pic["max"] >= 2
    _declare(ge, gid, "germany", support={"picardy": ["germany_army_4", "germany_army_5"],
                                          "alsace_lorraine": ["germany_army_6"]}, extra=2,
             notes="Technological Terror (GW #4)")
    r = _declare(fr, gid, "france", ok=False, support={"burgundy": ["france_army_6"], "paris": ["france_army_1"],
                                                       "picardy": ["uk_army_2"]})
    assert r.status_code == 400 and "two spaces" in r.json()["detail"]
    _declare(fr, gid, "france", support={"burgundy": ["france_army_6"], "paris": ["france_army_1"]})
    last = _gv(db, gid)["ie_last_battle"]
    sup = {d["space"]: d["fp"] for d in last["decl"]["att"]["support"]}
    assert sup == {"picardy": 2, "alsace_lorraine": 2}
    assert last["totals"] == {"att": 5 + 4 + 2, "def": 8}
    assert (last["att_roll"], last["def_roll"], last["diff"]) == (5, 3, 5)
    assert last["result"]["decisive"] and last["result"]["victor_may_add"] and "28.1" in last["trench"]
    b = _battle(admin_api, gid)
    assert b["step"] == "recoil" and b["losses"] == {"att": 0 + 1, "def": 2}
    _answer(ge, gid, "germany", add=True)
    b = _battle(admin_api, gid)
    assert b["losses"] == {"att": 2, "def": 3}


def test_the_trench_extra_loss_only_in_the_great_war_with_gw_in_ie_auto():
    st = {"att": "belgium", "dfn": "champagne", "losses": {"att": 0, "def": 2}}
    gv = {"great_war": True, "war_turn": 2, "ie_markers": [], S.AUTO_KEY: list(S.AUTO),
          "ie_seq": dict(S.fresh(1, "action"), war={"kind": "gw", "stage": "maneuver"})}
    assert WL.after_roll(gv, st, {})[0]["losses"]["att"] == 1
    assert WL.after_roll(dict(gv, **{S.AUTO_KEY: ["war"]}), st, {})[0] is st
    assert WL.after_roll(dict(gv, war_turn=0), st, {})[0] is st              # trenches from GW turn 1
    assert WL.after_roll(dict(gv, ie_seq=dict(gv["ie_seq"], war={"stage": "maneuver"})), st, {})[0] is st


# ── 5. France's manpower in 20.5 ─────────────────────────────────────────────

def test_the_manpower_example_of_20_5():
    """At the start of the End Phase France has 4 standing armies and 4 manpower; it lost a
    territorial key in the turn: 8 keys give 3 manpower; France sets it and eliminates one standing
    army of its choice. (The printed set-up is the example's France: 4 armies, 4 manpower, 9 keys.)"""
    ms = [copy.deepcopy(m) for m in T.board()["initialMarkers"]] if "initialMarkers" in T.board() else None
    if ms is None:
        from .test_ie_end_seq import INITIAL
        ms = copy.deepcopy(INITIAL)
    assert T.key_counts(ms, "france")["t"] == 9
    assert len(EP.standing_armies(ms, T.board(), "france")["france_manpower"]) == 4
    ms.append({"kind": "piece", "type": "germany_infl", "space": "burgundy", "face": 1})   # a key lost
    assert T.key_counts(ms, "france")["t"] == 8
    counts = {p: T.key_counts(ms, p) for p in EP.IE_PLAYERS}
    rep = ES.run(ms, T.board(), counts, {}, {}, 1, {"ie_markers": ms}, Dice())
    assert next(m for m in ms if m["type"] == "france_manpower")["space"] == "pd.france.manpower.3"
    [c] = [c for c in rep["choices"] if c["kind"] == "excess" and c["who"] == "france"]
    assert c["pick"] == 1 and len(c["options"]) == 4
    ES.answer(ms, c, [c["options"][1]["id"]])
    assert len(EP.standing_armies(ms, T.board(), "france")["france_manpower"]) == 3


# ── 6. the Balkan example of 23.3.3 (and 23.3.2) ─────────────────────────────

def _balkans(*independent, allies=()):
    ms = [copy.deepcopy(m) for m in GWT.INITIAL]
    for st in independent:
        ms.append({"kind": "piece", "type": "imp", "space": st})
    for st, p in allies:
        ms.append({"kind": "piece", "type": f"{p}_dipl", "space": st, "face": 1})
    return GWT._alliances(ms)


def test_the_balkan_example_of_23_3_3():
    """The Balkan Wars card takes World Tension to 5. The threatened state: Serbia is rolled but is
    not independent, so another die: Bulgaria. Step 1: Balkan Table (roll twice): Bosnia and Greece
    threaten Bulgaria. Step 2: "Ally (Austria if no ally)": Bulgaria is Russia's ally, Russia the
    respondent. Bulgaria joins Russia's alliance; Greece (Russia's ally) and Bosnia (Austria's) join
    the alliance opposing Russia; a player of that alliance places an ally marker in Greece; Bosnia's,
    Austria's, is not replaced."""
    ms = _balkans("bulgaria", "bosnia", allies=(("bulgaria", "russia"), ("greece", "russia"), ("bosnia", "austria")))
    from app.castle.games.ie.relations import relations
    allies = relations({"ie_markers": ms}).allies
    assert allies.get("bulgaria") == "russia" and allies.get("bosnia") == "austria"
    assert not G.independent(ms, "serbia") and G.independent(ms, "bulgaria")
    dice = Dice(3, 4, 1, 2, 6, 4)       # Serbia, Bulgaria; step 1: 1; Bosnia, Greece; step 2: 4
    r = G.roll_crisis("powder_keg", dice, ms, allies)
    assert [why for _n, why in dice.rolls][:2] == ["IE 23.2 Balkan States table: the threatened state"] * 2
    assert r["threatened"] == "bulgaria" and r["threatened_rolls"] == [3, 4]
    assert r["minors"] == ["bulgaria", "bosnia", "greece"]
    assert r["appeals_to"] == "russia" and r["gw"]
    bk = r["balkan"]
    assert bk["respondent"] == "russia"
    assert bk["join"] == {"bulgaria": "te", "bosnia": "ta", "greece": "ta"}
    assert bk["markers"] == ["greece"]
    assert "Bulgaria is threatened" in r["text"] and "ally marker in Greece" in r["text"]


def test_without_gw_in_ie_auto_the_balkan_crisis_rolls_as_before():
    ms = _balkans("bulgaria", "bosnia", allies=(("bulgaria", "russia"), ("greece", "russia"), ("bosnia", "austria")))
    allies = {"bulgaria": "russia", "greece": "russia", "bosnia": "austria"}
    dice = Dice(1, 2, 6, 4)              # step 1: 1; Bosnia, Greece; step 2: 4 (no threatened state rolled)
    r = G.roll_crisis("powder_keg", dice, ms, allies, balkan=False)
    assert not any("threatened" in why for _n, why in dice.rolls)
    assert "threatened" not in r and "balkan" not in r and r["minors"] == ["bosnia", "greece"]
    assert r["appeals_to"] == "austria"                        # the first minor with an ally, as before


def test_the_bosnian_crisis_balkan_states_join_the_alliance_opposing_austria():
    ms = _balkans("serbia", allies=(("serbia", "russia"),))
    r = G.roll_crisis("bosnian_crisis", Dice(1, 3, 6), ms, {"serbia": "russia"})
    assert r["minors"] == ["serbia", "greece"] and r["balkan"]["join"] == {"serbia": "te", "greece": "te"}
    assert r["balkan"]["markers"] == ["greece"]


# ── 7. the Great War: National Will (25.6), JYCA (33.2) ─────────────────────

def _vp(ms, p, n):
    m = next(m for m in ms if m["type"] == f"{p}_vp")
    m["space"] = f"vp.{n}" if not m["space"].startswith("vp.") else m["space"].rsplit(".", 1)[0] + f".{n}"


def _gw_setup(new_game, db, auto=None):
    gid = GWT._setup(new_game, db, auto=auto)
    g = GWT._game(db, gid)
    gv = dict(g.game_variables)
    ms = copy.deepcopy(gv["ie_markers"])
    from app.castle.games.ie.victory import track
    for p, n in (("germany", 9), ("uk", 9), ("france", 3)):
        m = next((m for m in ms if m["type"] == f"{p}_vp"), None)
        if m is None:
            continue
        cells = [c for c in T.board()["cell_ids"] if c.endswith(f".{n}") and c.startswith(("vp.", "vpt."))]
        if cells:
            m["space"] = cells[0]
    gv["ie_markers"] = ms
    g.game_variables = gv
    flag_modified(g, "game_variables")
    db.commit()
    return gid, {p: track(ms, f"{p}_vp") for p in ("germany", "uk", "france")}


def _top(ms, p, track):
    m = next(m for m in ms if m["type"] == f"{p}_{track}")
    m["space"] = m["space"].rsplit(".", 1)[0] + f".{G.track_top(p, track)}"


def test_national_will_ecs_and_bonus_reserves_and_join_your_countrys_army(new_game, admin_api, db):
    gid, vp = _gw_setup(new_game, db)
    if not vp.get("germany") or vp["germany"] < 3 or not vp.get("uk") or vp["uk"] < 3:
        pytest.skip(f"no VP track cell for the National Will here: {vp}")
    g = GWT._game(db, gid)
    gv = dict(g.game_variables)
    ms = copy.deepcopy(gv["ie_markers"])
    _top(ms, "germany", "stability")
    _top(ms, "uk", "stability")
    gv["ie_markers"] = ms
    g.game_variables = gv
    flag_modified(g, "game_variables")
    db.commit()
    GWT._detonate(gid)
    ms = _markers(db, gid)
    # 25.6: Germany's EC in its reserve box, attached to a reserve army
    assert any(m["type"] == "germany_ec" and m["space"] == "pd.germany.reserve" and m.get("ie_will") for m in ms)
    ch = {c["kind"] + ":" + c["who"]: c for c in GWT._choices(db, gid)}
    assert "gw_ukec:uk" in ch and "gw_will:germany" in ch and "gw_will:uk" in ch
    assert not any(n["id"].startswith("ec_") or n["id"] == "uk_will" for n in GWT._gw(db, gid)["notes"])
    # Germany boosts stability (at its top): a bonus reserve army in the box, over the limit
    w = ch["gw_will:germany"]
    picks = ["stability"] + [t for t in w["default"] if t != "stability"][:w["pick"] - 1]
    before = len([m for m in ms if m["space"] == "pd.germany.reserve"])
    _act(_pl("germany"), gid, "germany", "end_choice", id=w["id"], picks=picks)
    ms = _markers(db, gid)
    assert len([m for m in ms if m["space"] == "pd.germany.reserve"]) == before + 1
    assert "bonus reserve army" in GWT._journal(db, gid, "ie_gw_choice")[-1]["text"]
    # the UK (25.6.1): its EC on one of its armies; its "reserve army" in its Events box under JYCA
    e = ch["gw_ukec:uk"]
    _act(_pl("uk"), gid, "uk", "end_choice", id=e["id"], picks=[e["options"][0]["id"]])
    assert any(m["type"] == "uk_ec" and m["space"] == e["options"][0]["id"] for m in _markers(db, gid))
    w = ch["gw_will:uk"]
    picks = ["stability"] + [t for t in w["default"] if t != "stability"][:w["pick"] - 1]
    _act(_pl("uk"), gid, "uk", "end_choice", id=w["id"], picks=picks)
    ms = _markers(db, gid)
    jy = [m for m in ms if m["space"] == GL.UK_EVENTS and m.get("ie_jyca")]
    assert len(jy) == 1 and any(m["type"] == GL.JYCA and m["space"] == GL.UK_EVENTS for m in ms)
    army = jy[0]["type"]
    # on to GW turn 1's Planning Step: Join Your Country's Army, to London (33.2)
    for _ in range(300):
        st = _gv(db, gid)["ie_seq"]
        gw = st["gw"]
        if gw["war_turn"] == 1 and gw["stage"] == "maneuver":
            break
        if GWT._choices(db, gid):
            GWT._answer_all(admin_api, gid, db)
            continue
        w = st.get("war") or {}
        t = w.get("turn_of")
        if gw["stage"] != "maneuver" or t is None:
            _act(admin_api, gid, "germany", "gw_step")
            continue
        actor = t if t in GWT.SEAT else ("germany" if G.side_of(gw["sides"], t) == "ta" else "uk")
        # the moderator: a player dealt Exhaustion does not pass (27.1)
        _act(admin_api, gid, actor, "war_pass", **({} if t in GWT.SEAT else {"for": t}))
    ms = _markers(db, gid)
    assert next(m for m in ms if m["type"] == army)["space"] == "london"
    assert next(m for m in ms if m["type"] == GL.JYCA)["space"] == "london"
    assert any("Join Your Country's Army (33.2)" in x["text"] for x in GWT._journal(db, gid, "ie_gw_step"))


def test_without_gw_in_ie_auto_the_national_will_and_jyca_stay_the_tables(new_game, admin_api, db):
    gid, vp = _gw_setup(new_game, db, auto=["end", "move", "war"])
    if not vp.get("germany") or vp["germany"] < 3:
        pytest.skip(f"no VP track cell for the National Will here: {vp}")
    GWT._detonate(gid)
    before = copy.deepcopy(_markers(db, gid))
    _act(admin_api, gid, "germany", "gw_start")
    for _ in range(12):
        gw = GWT._gw(db, gid)
        if any(n["id"] == "ec_germany" for n in gw.get("notes") or []):
            break
        if GWT._choices(db, gid):
            break
        _act(admin_api, gid, "germany", "gw_step")
    gw = GWT._gw(db, gid)
    assert any(n["id"] == "ec_germany" for n in gw["notes"]) and any(n["id"] == "uk_will" for n in gw["notes"])
    assert not any(m["type"] == "germany_ec" and m.get("ie_will") for m in _markers(db, gid))
    assert not [c for c in GWT._choices(db, gid) if c["kind"] == "gw_ukec"]
    assert len([m for m in _markers(db, gid) if m["space"] == "pd.germany.reserve"]) == \
        len([m for m in before if m["space"] == "pd.germany.reserve"])


# ── 8. the GW combat cards (26.1) and a GW card's play (27.1, 27.4) ──────────

def _gw_card(db, gid, power, nid, name):
    """The GW card nid in power's hand, as the real catalogue has it (tests/data_ie_catalog.json; the
    test database's synthetic catalogue reuses its numbers)."""
    card = db.query(cm.CastleCard).filter_by(game_type_code="ie", card_natural_id=nid).first()
    if card is None:
        card = cm.CastleCard(game_type_code="ie", card_natural_id=nid, name=name)
        db.add(card)
        _CHANGED.append((card, None))
    elif not any(c is card for c, _w in _CHANGED):
        _CHANGED.append((card, {k: getattr(card, k) for k in ("name", "deck_type", "ops_value", "card_type",
                                                              "home_card_faction")}))
    card.name, card.deck_type, card.ops_value = name, "gw", 1
    card.card_type = "combat" if nid in GL.combat_cards() else "event"
    card.home_card_faction = None
    db.flush()
    g = GWT._game(db, gid)
    pl = next(p for p in g.players if p.faction == power)
    for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, card_id=card.id).all():
        db.delete(i)
    inst = cm.CastleGameCardInstance(game_id=gid, card_id=card.id, deck_type="gw", state="in_hand",
                                     held_by_player_id=pl.id)
    db.add(inst)
    db.commit()
    return inst.id


def _play(api, gid, f, iid, how="event", ok=True):
    return api("POST", f"/games/{gid}/cards/{iid}/play", params={"faction": f}, json={"play_type": how}, ok=ok)


def test_a_gw_combat_card_goes_face_down_in_front_of_the_enemy_then_face_up_and_may_be_given(new_game, admin_api, db):
    gid = GWT._to_maneuver(new_game, admin_api, db)
    iid = _gw_card(db, gid, "germany", "IE-303", "Technological Terror")
    war = _gv(db, gid)["ie_seq"]["war"]
    ge = _pl("germany")
    _play(ge, gid, "germany", iid)
    line = GWT._journal(db, gid, "ie_gw_combat")[-1]
    assert "26.1" in line["text"] and "GW panel" in line["text"]
    p = GWT._panel(ge, gid, "germany")
    o = next(o for o in p["options"] if o["kind"] == "gw_combat" and o["args"]["to"] == "france")
    assert o["ok"]
    assert not [x for x in GWT._panel(_pl("uk"), gid, "uk")["options"] if x["kind"] == "gw_combat"]
    r = _act(_pl("uk"), gid, "uk", "gw_combat", ok=False, card="IE-303", to="germany")
    assert r.status_code == 400 and "played the combat card" in r.json()["detail"]
    _act(ge, gid, "germany", "gw_combat", card="IE-303", to="france")              # P1: the panel's option
    inst = db.get(cm.CastleGameCardInstance, iid)
    db.refresh(inst)
    fr = next(x for x in GWT._game(db, gid).players if x.faction == "france")
    assert inst.state == "in_play" and inst.held_by_player_id == fr.id
    pub = GWT._panel(_pl("russia"), gid, "russia")["combat"]                    # public (26.1)
    assert pub == [{"nid": "IE-303", "name": "Technological Terror", "holder": "france", "face_up": False}]
    # the next Planning Step turns it face up into France's hand; France may give it to an ally
    game = GWT._game(db, gid)
    gw = copy.deepcopy(GWT._gw(db, gid))
    new, lines = [], []
    assert GL.flip(db, game, gw, new, lines)
    db.commit()
    inst = db.get(cm.CastleGameCardInstance, iid)
    db.refresh(inst)
    assert inst.state == "in_hand" and inst.held_by_player_id == fr.id and gw["combat"]["IE-303"]["face_up"]
    assert GL.deal_ignores(gw) == {iid}                         # never counted as the GW card held (26.1)
    [give] = new
    assert give["kind"] == "gw_combat_give" and give["who"] == "france"
    assert {x["id"] for x in give["options"]} == {"keep", "uk", "russia"}
    text = GL.answer(db, game, gw, give, ["uk"])
    assert "gives" in text and gw["combat"]["IE-303"]["holder"] == "uk"
    assert war["kind"] == "gw"


def test_a_gw_cards_play_out_of_turn_by_a_neutral_or_for_cp_when_face_up_warns(new_game, admin_api, db):
    gid = GWT._to_maneuver(new_game, admin_api, db)
    war = _gv(db, gid)["ie_seq"]["war"]
    gw = GWT._gw(db, gid)
    neutral = (gw.get("neutral") or [None])[0]
    other = next(p for p in GWT.TA + GWT.TE if WM.actor_of(war, war["turn_of"]) != p)
    iid = _gw_card(db, gid, other, "IE-301", "Minor Power Entry")
    _play(_pl(other), gid, other, iid)
    warns = " ".join(str(x.action_data) for x in _journal(db, gid, "ie_seq_warning"))
    assert "27.1" in warns
    if neutral:
        iid = _gw_card(db, gid, neutral, "IE-302", "Major Power Entry")
        _play(_pl(neutral), gid, neutral, iid, how="ops")
        warns = " ".join(str(x.action_data) for x in _journal(db, gid, "ie_seq_warning"))
        assert "27.4" in warns and "only for its event" in warns
    # "enforce": refused for a player, never the moderator
    GWT._set(db, gid, ie_rules=dict(_gv(db, gid).get("ie_rules") or {}, gw="enforce"))
    iid = _gw_card(db, gid, other, "IE-301", "Minor Power Entry")
    r = _play(_pl(other), gid, other, iid, ok=False)
    assert r.status_code == 400 and "27.1" in r.text
    _play(admin_api, gid, other, iid)


def test_a_game_without_the_sequence_plays_gw_cards_as_before(new_game, admin_api, db):
    gid = GWT._setup(new_game, db, seq=False)
    GWT._detonate(gid)
    iid = _gw_card(db, gid, "germany", "IE-301", "Minor Power Entry")
    _play(_pl("germany"), gid, "germany", iid)
    assert not GWT._journal(db, gid, "ie_gw_combat") and not _journal(db, gid, "ie_seq_warning")

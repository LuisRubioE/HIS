"""IE: land battles (castle/games/ie/battle.py, deck_engine.ie_land_battle_*; the
rulebook 18.0 and its Land Battle Example, the Austro-Prussian War, replayed on
the real map with its dice)."""
import copy
import json
import os

import pytest

from app.castle import ie_tracks as T
from app.castle import models as cm
from app.castle.games.ie import battle as B
from tests.conftest import FACTIONS
from tests.seeding import IE_WARN

IE_RULES = IE_WARN      # the battles themselves, started at peace: 12.16 only warns (test_ie_war_findings.py refuses)

BOARD = json.load(open(os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "castle", "static", "data",
                                    "ie-board.json")))
INITIAL = BOARD["initialMarkers"]
ARMY = lambda t, sp, face=0: {"kind": "piece", "type": t, "space": sp, "face": face}


def _ms(*units, extra=()):
    """The printed setup without its armies, with these units."""
    groups = BOARD["pieces"]
    ms = [copy.deepcopy(m) for m in INITIAL if (groups.get(m["type"]) or {}).get("group") not in ("army", "ec", "ef")]
    return ms + [dict(u) for u in units] + [dict(x) for x in extra]


# The Austro-Prussian War (18.0, Image 1): GE in Berlin (two armies and one just
# deployed from reserve), GE in Silesia; the Saxons, allied to AU like Hanover and
# Bavaria; two AU armies in Bohemia. New Rifles: +1 to GE.
AUSTRO_PRUSSIAN = [ARMY("germany_army_1", "berlin"), ARMY("germany_army_3", "berlin"), ARMY("germany_army_7", "berlin"),
                   ARMY("germany_army_2", "silesia"), ARMY("m_saxony_army", "saxony"), ARMY("m_hanover_army", "hanover"),
                   ARMY("m_bavaria_army", "bavaria"), ARMY("austria_army_2", "bohemia"), ARMY("austria_army_3", "bohemia")]
AU_ALLIES = [{"kind": "piece", "type": "austria_dipl", "space": s, "face": 1} for s in ("saxony", "hanover", "bavaria")]


# ── the pure rules ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("diff,att,dfn,victor,decisive", [
    (6, 0, 2, "att", True), (3, 1, 2, "att", False), (2, 1, 1, "att", False), (0, 1, 1, "att", False),
    (-1, 1, 1, "def", False), (-3, 2, 1, "def", False), (-4, 2, 0, "def", True)])
def test_the_crt(diff, att, dfn, victor, decisive):
    r = B.crt(diff)
    assert (r["att"], r["def"], r["victor"], r["decisive"]) == (att, dfn, victor, decisive)


def test_hydraulic_recoil_and_machine_guns():
    assert B.with_recoil(B.crt(0), True)["att"] == 2 and B.with_recoil(B.crt(0), True)["def"] == 2   # **
    assert B.with_recoil(B.crt(3), True)["victor_may_add"] and B.with_recoil(B.crt(3), False)["att"] == 1
    r = B.roll(1, 2, 5, 5, True, False, False)                       # both 3
    assert (r["att_roll"], r["def_roll"], r["diff"]) == (3, 3, 0)
    assert B.roll(1, 2, 5, 5, True, False, True)["def_roll"] == 2        # rebels: no Machine Guns


def test_the_example_strengths_and_support():
    board = T.board()
    ms = _ms(*AUSTRO_PRUSSIAN, extra=AU_ALLIES)
    af = [u for u in B.force(board, ms, "berlin") if u["type"] != "germany_army_7"]
    df = B.force(board, ms, "saxony")
    mods = B.modifiers(board, ms, "berlin", "saxony", af, df)
    assert mods == {"att": [("Firepower", 4)], "def": [("Firepower", 2)]}
    att_opts = B.support_options(board, ms, "berlin", "saxony", "att", "germany", {"saxony"})
    sil = next(o for o in att_opts if o["space"] == "silesia")
    assert sil["both"] and sil["max"] == 1 and not sil["why_half"]                # one army there: all of it
    fp, _ = B.check_support(att_opts, {"silesia": ["germany_army_2"]}, "germany")
    assert fp == 2
    def_opts = B.support_options(board, ms, "berlin", "saxony", "def", "saxony", {"germany"})
    assert {o["space"] for o in def_opts} >= {"hanover", "bavaria", "bohemia"}
    boh = next(o for o in def_opts if o["space"] == "bohemia")
    assert boh["max"] == 1                                                     # adjacent to the defender only
    with pytest.raises(ValueError, match="Only 1 army"):
        B.check_support(def_opts, {"bohemia": ["austria_army_2", "austria_army_3"]}, "saxony")
    fp, det = B.check_support(def_opts, {"bohemia": ["austria_army_2"], "hanover": ["m_hanover_army"]}, "saxony")
    assert fp == 2 and all(d["half"] for d in det)                             # not Saxon: halved
    with pytest.raises(ValueError, match="two spaces"):
        B.check_support(def_opts, {"bohemia": ["austria_army_2"], "hanover": ["m_hanover_army"],
                                   "bavaria": ["m_bavaria_army"]}, "saxony")


def test_modifiers_from_the_map():
    board = T.board()
    # reduced armies only; a fort; a difficult connection; low stability
    ms = _ms(ARMY("france_army_1", "provence", 1), ARMY("m_piedmont_army_1", "piedmont", 1),
             extra=[{"kind": "piece", "type": "fort", "space": "piedmont", "face": 1}])
    for m in ms:
        if m["type"] == "france_stability":
            m["space"] = "pd.france.stability.1"
    k = B.edge(board, "provence", "piedmont")
    af, df = B.force(board, ms, "provence"), B.force(board, ms, "piedmont")
    mods = dict((l.split(" (")[0], v) for l, v in B.modifiers(board, ms, "provence", "piedmont", af, df)["att"])
    assert mods["Firepower"] == 1 and mods["Low stability"] == -1 and mods["Only reduced armies"] == -1
    assert ("Attacking along a" in " ".join(B.modifiers(board, ms, "provence", "piedmont", af, df)["att"][i][0]
                                            for i in range(len(mods)))) == (k != "clear")
    dmods = B.modifiers(board, ms, "provence", "piedmont", af, df)["def"]
    assert ("Fort (level 2)", 2) in dmods and not any("reduced" in l for l, _ in dmods)   # in a fort: no -1


def test_efs_fight_rebels_not_armies():
    board = T.board()
    ms = _ms(ARMY("france_army_1", "algeria"), {"kind": "piece", "type": "france_ef", "space": "algeria"})
    f = B.force(board, ms, "algeria")
    assert B.firepower(f, [{"_group": "army", "_rebel": False}]) == 2           # the EF: 0 against an army
    assert B.firepower(f, [{"_group": "army", "_rebel": True}]) == 4


# ── the database: the example, step by step ──────────────────────────────────

def _setup(new_game, admin_api, ms, **gv):
    g = new_game("ie")
    gid = g["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": dict({"ie_board": True, "ie_markers": ms}, **gv)})
    return gid


def _rig(monkeypatch, dice):
    from app.castle import deck_engine as de
    seq = iter(dice)

    class R:
        def die(self, sides=6, *, why=""):
            return next(seq)
    monkeypatch.setattr(de, "rng_for", lambda db, game: R())


def test_the_austro_prussian_war(new_game, admin_api, player_api, db, monkeypatch):
    gid = _setup(new_game, admin_api, _ms(*AUSTRO_PRUSSIAN, extra=AU_ALLIES))
    _rig(monkeypatch, [5, 2])                                                  # GE 5, AU 2
    ge = player_api(f"p{FACTIONS['ie'].index('germany') + 1}")
    au = player_api(f"p{FACTIONS['ie'].index('austria') + 1}")
    v = ge("POST", f"/games/{gid}/ie/land-battle", json={"att": "berlin", "dfn": "saxony"},
           params={"faction": "germany"}).json()
    assert v["main_defender"] == "saxony" and v["step"] == "att"
    early = au("POST", f"/games/{gid}/ie/land-battle/declare", json={}, params={"faction": "austria"}, ok=False)
    assert early.status_code == 400 and "attacker" in early.json()["detail"]
    v = ge("POST", f"/games/{gid}/ie/land-battle/declare", params={"faction": "germany"}, json={
        "support": {"silesia": ["germany_army_2"]}, "extra": 1, "notes": "New Rifles", "hold": ["germany_army_7"]}).json()
    assert v["step"] == "def" and dict(v["modifiers"]["att"])["Firepower"] == 4
    v = au("POST", f"/games/{gid}/ie/land-battle/declare", params={"faction": "austria"}, json={
        "support": {"bohemia": ["austria_army_2"], "hanover": ["m_hanover_army"]}}).json()["battle"]
    gv = admin_api("GET", f"/games/{gid}").json()["game_variables"]
    r = gv["ie_last_battle"]
    assert r["totals"] == {"att": 7, "def": 4} and r["bdrm"] == 3
    assert r["diff"] == 6 and r["result"]["decisive"] and (r["result"]["att"], r["result"]["def"]) == (0, 2)
    # the attacker takes no loss; AU, for the Saxons, takes two: the first on the main force
    assert v["step"] == "loss_def" and v["answering"] == "austria" and v["choices"]["n"] == 2
    bad = au("POST", f"/games/{gid}/ie/land-battle/answer", params={"faction": "austria"}, ok=False,
             json={"plan": {"bohemia|austria_army_2|0": 2}, "first": "bohemia|austria_army_2|0"})
    assert bad.status_code == 400 and "main force" in bad.json()["detail"]
    v = au("POST", f"/games/{gid}/ie/land-battle/answer", params={"faction": "austria"}, json={
        "plan": {"saxony|m_saxony_army|0": 1, "bohemia|austria_army_2|0": 1}, "first": "saxony|m_saxony_army|0"}).json()["battle"]
    assert v["step"] == "retreat" and "bohemia" in v["choices"]["options"] and "berlin" not in v["choices"]["options"]
    v = au("POST", f"/games/{gid}/ie/land-battle/answer", params={"faction": "austria"},
           json={"dest": {"saxony|m_saxony_army|0": "bohemia"}}).json()["battle"]
    assert v["step"] == "advance"
    done = ge("POST", f"/games/{gid}/ie/land-battle/answer", params={"faction": "germany"},
              json={"keys": ["berlin|germany_army_1|0", "berlin|germany_army_3|0"]}).json()
    assert "done" in done
    ms = admin_api("GET", f"/games/{gid}").json()["game_variables"]["ie_markers"]
    at = {m["type"]: (m["space"], m.get("face") or 0) for m in ms if m["type"] in (
        "m_saxony_army", "austria_army_2", "germany_army_1", "germany_army_3", "germany_army_7")}
    assert at == {"m_saxony_army": ("bohemia", 1), "austria_army_2": ("bohemia", 1), "germany_army_1": ("saxony", 0),
                  "germany_army_3": ("saxony", 0), "germany_army_7": ("berlin", 0)}     # as in Image 2 of the example
    assert "ie_battle" not in admin_api("GET", f"/games/{gid}").json()["game_variables"]


def test_wrong_battles_are_refused(new_game, admin_api, player_api):
    gid = _setup(new_game, admin_api, _ms(*AUSTRO_PRUSSIAN, extra=AU_ALLIES))
    ge = player_api(f"p{FACTIONS['ie'].index('germany') + 1}")
    bad = lambda att, dfn: ge("POST", f"/games/{gid}/ie/land-battle", json={"att": att, "dfn": dfn},
                               params={"faction": "germany"}, ok=False).json()["detail"]
    assert "unit of yours" in bad("bohemia", "saxony")
    assert "adjacent" in bad("berlin", "bohemia")
    assert "own units" in bad("berlin", "silesia")
    ge("POST", f"/games/{gid}/ie/land-battle", json={"att": "berlin", "dfn": "saxony"}, params={"faction": "germany"})
    assert "already" in bad("silesia", "saxony")
    ge("POST", f"/games/{gid}/ie/land-battle/cancel", params={"faction": "germany"})
    ge("POST", f"/games/{gid}/ie/land-battle", json={"att": "silesia", "dfn": "saxony"}, params={"faction": "germany"})


def test_an_independent_minor_defends_by_itself(new_game, admin_api, player_api, monkeypatch):
    gid = _setup(new_game, admin_api, _ms(ARMY("germany_army_1", "berlin"), ARMY("m_saxony_army", "saxony", 1)),
                 ie_machine_guns=True)
    _rig(monkeypatch, [1, 6])
    ge = player_api(f"p{FACTIONS['ie'].index('germany') + 1}")
    ge("POST", f"/games/{gid}/ie/land-battle", json={"att": "berlin", "dfn": "saxony"}, params={"faction": "germany"})
    ge("POST", f"/games/{gid}/ie/land-battle/declare", json={}, params={"faction": "germany"})
    r = admin_api("GET", f"/games/{gid}").json()["game_variables"]["ie_last_battle"]
    assert r["decl"]["def"]["auto"] and r["att_roll"] == 3                     # Machine Guns: 1 is 3
    assert r["totals"] == {"att": 2, "def": 0}                                 # reduced, alone: 1 - 1


# ── the losses (18.6) ────────────────────────────────────────────────────────

def _units(ms, main, support=()):
    return B.side_units(T.board(), ms, main, list(support), None)


def test_a_force_of_armies_and_efs_loses_on_the_armies_and_an_ef_with_each():
    board = T.board()
    ms = _ms(ARMY("france_army_1", "algeria"), {"kind": "piece", "type": "france_ef", "space": "algeria"},
             {"kind": "piece", "type": "france_ef", "space": "algeria"})
    us = _units(ms, "algeria")
    with pytest.raises(ValueError, match="takes its losses on the armies"):
        B.apply_losses(board, ms, us, {"algeria|france_ef|0": 1}, "algeria|france_ef|0", 1, False)
    new, rep = B.apply_losses(board, ms, us, {"algeria|france_army_1|0": 1}, "algeria|france_army_1|0", 1, False)
    assert rep["reduced"] == ["algeria|france_army_1|0"] and rep["also"] == ["algeria|france_ef|0"]
    assert len([m for m in new if m["type"] == "france_ef"]) == 1


def test_an_eliminated_army_takes_its_ec_and_efs_alone_cannot_eliminate_armies():
    board = T.board()
    ms = _ms(ARMY("germany_army_1", "berlin", 1), {"kind": "piece", "type": "germany_ec", "space": "berlin"})
    us = _units(ms, "berlin")
    with pytest.raises(ValueError, match="EFs alone"):
        B.apply_losses(board, ms, us, {"berlin|germany_army_1|0": 1}, "berlin|germany_army_1|0", 1, True)
    new, rep = B.apply_losses(board, ms, us, {"berlin|germany_army_1|0": 1}, "berlin|germany_army_1|0", 1, False)
    assert rep["eliminated"] == ["berlin|germany_army_1|0"] and rep["also"] == ["berlin|germany_ec|0"]
    assert not [m for m in new if m["space"] == "berlin" and m["type"] in ("germany_army_1", "germany_ec")]


def test_non_player_armies_go_last_and_no_loss_is_left_unchosen():
    board = T.board()
    ms = _ms(ARMY("austria_army_1", "bohemia"), ARMY("m_saxony_army", "bohemia", 1))
    us = _units(ms, "bohemia")
    with pytest.raises(ValueError, match="non-player army"):
        B.apply_losses(board, ms, us, {"bohemia|m_saxony_army|0": 1}, "bohemia|m_saxony_army|0", 1, False)
    with pytest.raises(ValueError, match="can still take more"):
        B.apply_losses(board, ms, us, {"bohemia|austria_army_1|0": 1}, "bohemia|austria_army_1|0", 2, False)
    new, rep = B.apply_losses(board, ms, us, {"bohemia|austria_army_1|0": 1, "bohemia|m_saxony_army|0": 1},
                              "bohemia|austria_army_1|0", 2, False)
    assert rep["reduced"] == ["bohemia|austria_army_1|0"] and rep["eliminated"] == ["bohemia|m_saxony_army|0"]
    plan, first = B.auto_plan(us, 3, False, board, ms)
    assert sum(plan.values()) == 3 and first == "bohemia|austria_army_1|0"


def test_more_losses_than_steps_eliminate_all():
    board = T.board()
    ms = _ms(ARMY("france_army_1", "paris", 1))
    us = _units(ms, "paris")
    new, rep = B.apply_losses(board, ms, us, {"paris|france_army_1|0": 1}, "paris|france_army_1|0", 2, False)
    assert rep["taken"] == 1 and rep["short"] == 1


# ── retreat and advance (18.7) ───────────────────────────────────────────────

def test_a_defender_with_nowhere_to_go_is_eliminated_and_loses_its_fort(new_game, admin_api, player_api, monkeypatch):
    # Saxony alone and independent: every neighbour is someone else's
    gid = _setup(new_game, admin_api, _ms(ARMY("germany_army_1", "berlin"), ARMY("germany_army_2", "berlin"),
                                          ARMY("m_saxony_army", "saxony"),
                                          extra=[{"kind": "piece", "type": "fort", "space": "saxony"}]))
    _rig(monkeypatch, [6, 1])
    ge = player_api(f"p{FACTIONS['ie'].index('germany') + 1}")
    ge("POST", f"/games/{gid}/ie/land-battle", json={"att": "berlin", "dfn": "saxony"}, params={"faction": "germany"})
    v = ge("POST", f"/games/{gid}/ie/land-battle/declare", json={}, params={"faction": "germany"}).json()
    # 4 + 6 against 1 + 1 + 1: decisive; the Saxons (no player) lose two steps, cannot retreat
    v = v.get("battle") or {}
    assert v.get("step") == "advance"
    ge("POST", f"/games/{gid}/ie/land-battle/answer", params={"faction": "germany"}, json={"keys": ["berlin|germany_army_1|0"]})
    ms = admin_api("GET", f"/games/{gid}").json()["game_variables"]["ie_markers"]
    assert not [m for m in ms if m["space"] == "saxony" and m["type"] in ("m_saxony_army", "fort")]
    assert [m["type"] for m in ms if m["space"] == "saxony" and m["type"].startswith("germany_army")] == ["germany_army_1"]


def test_hydraulic_recoil_lets_the_victor_add_a_loss_to_both(new_game, admin_api, player_api, monkeypatch):
    gid = _setup(new_game, admin_api, _ms(*AUSTRO_PRUSSIAN, extra=AU_ALLIES), ie_hydraulic_recoil=True)
    _rig(monkeypatch, [5, 3])                                                  # 5 + 3 against 3: +5, decisive, *
    ge = player_api(f"p{FACTIONS['ie'].index('germany') + 1}")
    au = player_api(f"p{FACTIONS['ie'].index('austria') + 1}")
    ge("POST", f"/games/{gid}/ie/land-battle", json={"att": "berlin", "dfn": "saxony"}, params={"faction": "germany"})
    ge("POST", f"/games/{gid}/ie/land-battle/declare", params={"faction": "germany"},
       json={"support": {"silesia": ["germany_army_2"]}, "extra": 1, "hold": ["germany_army_7"]})
    v = au("POST", f"/games/{gid}/ie/land-battle/declare", params={"faction": "austria"},
           json={"support": {"bohemia": ["austria_army_2"]}}).json()["battle"]
    assert v["step"] == "recoil" and v["answering"] == "germany"
    v = ge("POST", f"/games/{gid}/ie/land-battle/answer", params={"faction": "germany"}, json={"add": True}).json()["battle"]
    assert v["step"] == "loss_att" and v["losses"] == {"att": 1, "def": 3}

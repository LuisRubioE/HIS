"""IE: naval battles (castle/games/ie/naval.py and naval_db.py; the rulebook 19.0 and
its Naval Battle Example in the Baltic, replayed on the real map with its dice)."""
import copy
import json
import os

import pytest

from app.castle import ie_tracks as T
from app.castle.games.ie import naval as N
from tests.conftest import FACTIONS
from tests.seeding import IE_WARN

IE_RULES = IE_WARN      # the battles themselves, started at peace: that only warns (test_ie_war_findings.py refuses)

BOARD = json.load(open(os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "castle", "static", "data",
                                    "ie-board.json")))
P = lambda t, sp, face=0: {"kind": "piece", "type": t, "space": sp, "face": face}


def _ms(*extra):
    g = BOARD["pieces"]
    ms = [copy.deepcopy(m) for m in BOARD["initialMarkers"] if (g.get(m["type"]) or {}).get("group") not in ("naval",)]
    return ms + [dict(x) for x in extra]


# The Baltic (19.0 example): RU at war with GE, Denmark allied to RU.
BALTIC = [P("germany_sq", "baltic"), P("germany_sq", "baltic"), P("germany_sq", "prussia"),
          P("russia_dn", "baltic"), P("russia_sq", "baltic"), P("russia_sq", "baltic"), P("m_denmark_sq", "baltic"),
          P("russia_army_1", "baltic"), {"kind": "piece", "type": "russia_dipl", "space": "denmark", "face": 1}]


def test_firepower_and_the_dreadnoughts():
    b = T.board()
    ms = _ms(*BALTIC)
    ru = N.units(b, ms, "baltic", {"russia", "denmark"})
    ge = N.units(b, ms, "baltic", {"germany"})
    assert N.firepower(ru, ge) == 9 and N.firepower(ge, ru) == 2               # GE's squadrons halved
    mods = N.modifiers(b, ms, "baltic", "st_petersburg", ru, ge, {"russia", "denmark"}, {"germany"}, True)
    assert sum(v for _, v in mods["att"]) == 10 and sum(v for _, v in mods["def"]) == 1    # as in the example


def test_dreadnoughts_take_the_majority_and_ships_carry_the_army():
    b = T.board()
    ms = _ms(*BALTIC)
    ru = N.units(b, ms, "baltic", {"russia", "denmark"})
    dn = next(u["key"] for u in ru if u["dn"])
    sq = [u["key"] for u in ru if u["type"] == "russia_sq"]
    with pytest.raises(ValueError, match="dreadnoughts"):
        N.apply_losses(ms, ru, {sq[0]: 2, dn: 1}, 3)
    new, rep = N.apply_losses(ms, ru, {dn: 2, sq[0]: 1}, 3)
    assert rep["eliminated"] == [dn] and rep["reduced"] == [dn, sq[0]]          # reduced, then eliminated
    with pytest.raises(ValueError, match="non-player"):
        N.apply_losses(ms, ru, {dn: 2, sq[0]: 1, "baltic|m_denmark_sq|0": 2}, 5)
    every = {u["key"]: 2 for u in N.ships(ru)}
    new, rep = N.apply_losses(ms, ru, every, 8)
    assert "baltic|russia_army_1|0" in rep["also"]                               # 19.61: no ship left


def _setup(new_game, admin_api, ms):
    g = new_game("ie")
    gid = g["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"ie_board": True, "ie_markers": ms}})
    return gid


def _rig(monkeypatch, dice):
    from app.castle import deck_engine as de
    seq = iter(dice)

    class R:
        def die(self, sides=6, *, why=""):
            return next(seq)
    monkeypatch.setattr(de, "rng_for", lambda db, game: R())


def test_the_baltic(new_game, admin_api, player_api, monkeypatch):
    gid = _setup(new_game, admin_api, _ms(*BALTIC))
    # interception 2 (+1: GE ships already in the Baltic), avoid 5 (-1: RU has two more ports); RU 3, GE 4
    _rig(monkeypatch, [2, 5, 3, 4])
    ru = player_api(f"p{FACTIONS['ie'].index('russia') + 1}")
    ge = player_api(f"p{FACTIONS['ie'].index('germany') + 1}")
    v = ru("POST", f"/games/{gid}/ie/naval-battle", json={"space": "baltic", "against": ["germany"],
                                                           "came_from": "st_petersburg"}, params={"faction": "russia"}).json()["naval"]
    assert v["step"] == "intercept" and v["waiting"] == "germany" and v["choices"]["ports"] == ["prussia"]
    v = ge("POST", f"/games/{gid}/ie/naval-battle/answer", json={"ports": ["prussia"]}, params={"faction": "germany"}).json()["naval"]
    assert v["step"] == "avoid" and "prussia" in v["choices"]["destinations"]
    assert dict(v["choices"]["drm"]) == {"the attacker has two more ports": -1}
    v = ge("POST", f"/games/{gid}/ie/naval-battle/answer", json={"to": "prussia"}, params={"faction": "germany"}).json()["naval"]
    assert v["step"] == "decl_att" and v["failed_avoid"]
    v = ru("POST", f"/games/{gid}/ie/naval-battle/answer", json={}, params={"faction": "russia"}).json()["naval"]
    v = ge("POST", f"/games/{gid}/ie/naval-battle/answer", json={}, params={"faction": "germany"}).json()["naval"]
    last = admin_api("GET", f"/games/{gid}").json()["game_variables"]["ie_last_naval"]
    assert last["totals"] == {"att": 10, "def": 1} and last["bdrm"] == 9 and last["diff"] == 8
    assert last["result"]["decisive"] and (last["result"]["att"], last["result"]["def"]) == (0, 4)   # doubled
    assert v["step"] == "loss_def" and v["choices"]["n"] == 4
    keys = [u["key"] for u in v["choices"]["units"]]
    done = ge("POST", f"/games/{gid}/ie/naval-battle/answer", json={"plan": {k: 2 for k in keys}},
              params={"faction": "germany"}).json()
    assert "done" in done
    ms = admin_api("GET", f"/games/{gid}").json()["game_variables"]["ie_markers"]
    assert not [m for m in ms if m["type"] == "germany_sq" and m["space"] == "baltic"]     # both squadrons lost
    assert len([m for m in ms if m["space"] == "baltic" and m["type"].startswith("russia")]) == 4
    assert "ie_naval" not in admin_api("GET", f"/games/{gid}").json()["game_variables"]


def test_a_successful_avoid_ends_it_and_an_attacker_that_loses_goes_back(new_game, admin_api, player_api, monkeypatch):
    gid = _setup(new_game, admin_api, _ms(*BALTIC))
    _rig(monkeypatch, [6])                                                        # no interception; avoid 6 - 1
    ru = player_api(f"p{FACTIONS['ie'].index('russia') + 1}")
    ge = player_api(f"p{FACTIONS['ie'].index('germany') + 1}")
    ru("POST", f"/games/{gid}/ie/naval-battle", json={"space": "baltic", "against": ["germany"], "came_from": "st_petersburg"},
       params={"faction": "russia"})
    ge("POST", f"/games/{gid}/ie/naval-battle/answer", json={"ports": []}, params={"faction": "germany"})
    r = ge("POST", f"/games/{gid}/ie/naval-battle/answer", json={"to": "prussia"}, params={"faction": "germany"}).json()
    assert "no enemy ships" in r["why"]
    ms = admin_api("GET", f"/games/{gid}").json()["game_variables"]["ie_markers"]
    assert len([m for m in ms if m["type"] == "germany_sq" and m["space"] == "prussia"]) == 3


def test_a_battle_in_a_port_mines_the_fort_and_the_victors_go_back(new_game, admin_api, player_api, monkeypatch):
    """The UK attacks the French squadron in Brittany from the North Atlantic: mines (one
    die on turn 1), the fort fights; the French lose, cannot retreat (their only box is
    where the UK came from), the fort falls and the British go back to their box (19.9)."""
    ms = _ms(P("france_sq", "brittany"), P("uk_dn", "brittany"), P("uk_sq", "brittany"),
             {"kind": "piece", "type": "fort", "space": "brittany"})
    gid = _setup(new_game, admin_api, ms)
    _rig(monkeypatch, [2, 6, 1])                                                  # mines 2: no hit; UK 6, FR 1
    uk = player_api(f"p{FACTIONS['ie'].index('uk') + 1}")
    fr = player_api(f"p{FACTIONS['ie'].index('france') + 1}")
    v = uk("POST", f"/games/{gid}/ie/naval-battle", json={"space": "brittany", "came_from": "north_atlantic"},
           params={"faction": "uk"}).json()["naval"]
    assert v["against"] == ["france"] and v["step"] == "decl_att"                 # in a port: no interception, no avoid here
    uk("POST", f"/games/{gid}/ie/naval-battle/answer", json={}, params={"faction": "uk"})
    v = fr("POST", f"/games/{gid}/ie/naval-battle/answer", json={}, params={"faction": "france"}).json()
    last = admin_api("GET", f"/games/{gid}").json()["game_variables"]["ie_last_naval"]
    assert dict(last["modifiers"]["def"])["Fort (level 1)"] == 1 and dict(last["modifiers"]["def"])["Firepower"] == 1
    if "naval" in v:                                                              # France takes its losses
        keys = {u["key"]: 2 for u in v["naval"]["choices"]["units"]}               # decisive: every step
        fr("POST", f"/games/{gid}/ie/naval-battle/answer", json={"plan": keys}, params={"faction": "france"})
    ms = admin_api("GET", f"/games/{gid}").json()["game_variables"]["ie_markers"]
    assert not [m for m in ms if m["space"] == "brittany" and m["type"] in ("france_sq", "fort")]
    assert {m["type"] for m in ms if m["space"] == "north_atlantic"} >= {"uk_dn", "uk_sq"}

"""TM's action menu (castle/games/tm/actions.py; 11.1, 12, 17): each action with
its legal choices, carried out by the server, its CP spent, refused past the
impulse's budget."""
import copy

import pytest

from app.castle.games.tm import actions as A
from app.castle.games.tm import engagement as E
from app.castle.games.tm import impulses as IMP
from tests.test_rules_tm_engagement import D, _board


def _gv(**where):
    gv = _board(**where)
    gv["tm_vp"] = {"store": {}, "flags": {}, "forts": {"spain": 2, "france": 2, "portugal": 2, "muslim": 2}}
    gv["tm_impulse"] = {"turn": 3, "n": 1, "current": "portugal",
                        "log": [{"n": 1, "player": "spain", "kind": "ops", "card": "x", "cp": 5, "out_of_order": False}], "passes": 0}
    return gv


def _row(menu, key):
    return next(r for r in menu["actions"] if r["key"] == key)


def test_the_menu_lists_every_action_with_its_cost_and_budget():
    m = A.menu(_gv(), 3, "spain")
    assert m["budget"] == {"total": 5, "used": 0, "left": 5}
    keys = {r["key"] for r in m["actions"]}
    assert {"regular", "militia", "cavalry", "squadron", "control", "unrest", "move_clear", "assault"} <= keys
    assert _row(m, "regular")["cost"] == 2 and _row(m, "regular")["choices"]
    assert _row(m, "corsair")["why_not"] and _row(m, "consolidate")["why_not"]          # not for Spain
    assert _row(m, "move_clear")["how"]
    assert A.menu(_gv(), 3, "france")["budget"] is None                                  # not France's impulse


def test_recruiting_in_a_home_space_free_of_unrest():
    gv = _gv()
    m = A.menu(gv, 3, "spain")
    sid = _row(m, "regular")["choices"][0]["value"]
    gv["tm_markers"].append({"kind": "status", "type": "unrest", "space": sid})
    assert sid not in [o["value"] for o in A.choices(gv, 3, "spain", "regular")]
    gv2, rep = A.execute(_gv(), 3, "spain", "regular", sid)
    assert sum(1 for m in gv2["tm_markers"] if m.get("space") == sid and m.get("kind") == "unit") > \
        sum(1 for m in _gv()["tm_markers"] if m.get("space") == sid and m.get("kind") == "unit")
    with pytest.raises(A.Refused):
        A.execute(gv, 3, "spain", "regular", sid)


def test_control_and_unrest_need_presence():
    gv = _gv()
    target = next(s for s, sp in sorted(D["spaces"].items()) if sp.get("type") == "simple"
                  and E.board(gv, 3).player_of(E.board(gv, 3).controller(s)) not in ("spain", None)
                  and any(E.board(gv, 3).player_of(E.board(gv, 3).controller(n)) == "spain" for n in E.neighbours(s, passes=False)))
    assert target not in [o["value"] for o in A.choices(gv, 3, "spain", "control")]      # nobody there or next to it
    gv["tm_markers"].append({"kind": "status", "type": "unrest", "space": "toledo"})
    gv["tm_markers"].append({"kind": "unit", "space": "toledo", "ctype": "castile.inf.1", "v": 1, "face": "R"})
    assert "toledo" in [o["value"] for o in A.choices(gv, 3, "spain", "unrest")]
    gv2, _r = A.execute(gv, 3, "spain", "unrest", "toledo")
    assert not any(m.get("type") == "unrest" and m.get("space") == "toledo" for m in gv2["tm_markers"])


def test_fortresses_use_a_marker_of_the_player_card():
    gv = _gv()
    ch = A.choices(gv, 3, "spain", "fortress_main")
    assert ch
    gv2, _r = A.execute(gv, 3, "spain", "fortress_main", ch[0]["value"])
    assert gv2["tm_vp"]["forts"]["spain"] == 1
    gv2["tm_vp"]["forts"]["spain"] = 0
    assert A.choices(gv2, 3, "spain", "fortress_main") == []


def test_naos_before_turn_3_only_portugal():
    gv = _gv()
    assert _row(A.menu(gv, 2, "spain"), "nao")["why_not"]


def test_the_cost_after_a_resource_extends_the_impulse():
    st = {"turn": 3, "n": 1, "current": "portugal", "passes": 0,
          "log": [{"n": 1, "player": "spain", "kind": "ops", "card": "x", "cp": 2, "extensions": [{"card": "r", "cp": 2}],
                   "spent": [{"action": "regular", "cp": 2}]}]}
    assert IMP.cost_now(st, 3, "spain", "regular") == 3 and IMP.cost_now(st, 3, "spain", "militia") == 1
    assert IMP.budget(st, 3, "spain") == {"total": 4, "used": 2, "left": 2}


def test_the_route_spends_and_refuses_past_the_budget(new_game, admin_api, db):
    from app.castle import models as cm
    g = new_game("tm")
    gid = g["id"]
    gv = _gv()
    gv["tm_markers"] = copy.deepcopy(D["initial"])
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": gv["tm_markers"], "tm_board": True,
                                                                           "tm_impulse": dict(gv["tm_impulse"], turn=1)}})
    game = db.query(cm.CastleGame).get(gid)
    from app.castle import deck_engine as de
    if not de._tm_in_action_phase(db, game):
        pytest.skip("the test game is not in the Action Phase")
    m = admin_api("GET", f"/games/{gid}/tm/actions", params={"faction": "spain"}).json()
    sid = _row(m, "regular")["choices"][0]["value"]
    for left in (3, 1):
        m = admin_api("POST", f"/games/{gid}/tm/actions", params={"faction": "spain"}, json={"action": "regular", "choice": sid}).json()
        assert m["budget"]["left"] == left
    r = admin_api("POST", f"/games/{gid}/tm/actions", params={"faction": "spain"}, json={"action": "regular", "choice": sid}, ok=False)
    assert r.status_code == 400 and "1 left" in r.text


def test_nasrid_cavalry_shows_its_lower_cost():
    gv = _gv()
    gv["tm_impulse"]["log"][0]["player"] = "muslim"
    row = _row(A.menu(gv, 3, "muslim"), "cavalry")
    if not any("2 CP" in o["label"] for o in row["choices"]):
        pytest.skip("no Nasrid home space free in this board")
    assert row["cost_min"] == 2 and row["cost"] == 3
    nasrid = next(o["value"] for o in row["choices"] if "2 CP" in o["label"])
    assert A.cost_for(gv, 3, "muslim", "cavalry", nasrid) == 2


def test_a_naval_transport_costs_two_at_least():
    """16.3: 1 CP to put to sea and 1 for each further Sea Zone or port, so 2 at least."""
    m = A.menu(_gv(), 3, "spain")
    row = _row(m, "naval_transport")
    assert row["cost"] == 2 and row["at_least"]
    st = _gv()["tm_impulse"]
    _st, entry, warns = IMP.spend(st, 3, "spain", "naval_transport")
    assert entry["cp"] == 2 and not warns
    _st, _e, warns = IMP.spend(st, 3, "spain", "naval_transport", cp=1)
    assert any("2 at least" in w for w in warns)


def test_declaring_war_is_not_an_action_of_the_impulse():
    """9.4: wars are declared in the Diplomacy Phase (paid with cards) or by events, not with an impulse's CP."""
    assert "war" not in IMP.ACTIONS
    assert "war" not in {r["key"] for r in A.menu(_gv(), 3, "spain")["actions"]}
    with pytest.raises(ValueError):
        IMP.spend(_gv()["tm_impulse"], 3, "spain", "war", cp=2)

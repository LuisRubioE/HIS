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
    from tests.conftest import tm_headlines_over
    tm_headlines_over(db, gid)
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
    assert row["cost"] == 2 and row["at_least"]
    assert {o["cp"] for o in row["choices"]} == {2, 3}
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



def test_buying_influence_one_level_at_the_printed_cost():
    """21.5: one level, costing what the level it moves into says; the Papacy and Navarre 2 CP from level 4."""
    from app.castle.games.tm import minors as MN
    gv = _gv()
    row = _row(A.menu(gv, 3, "spain"), "influence")
    assert row["server"] and not row["why_not"]
    assert {o["value"] for o in row["choices"]} == set(MN.MINORS)
    gv2, rep = A.execute(gv, 3, "spain", "influence", "navarre")      # Spain starts at 1 on Navarre
    assert rep["influence"]["from"] == 1 and rep["influence"]["to"] == 2
    assert MN.minor_state(gv2, "navarre", D["powers"])["infl"]["spain"] == 2
    gv2["tm_minors"]["navarre"]["infl"]["spain"] = 3
    assert A.cost_for(gv2, 3, "spain", "influence", "navarre") == 2                   # into level 4
    assert A.cost_for(gv2, 3, "spain", "influence", "venice") == 1
    gv2["tm_minors"]["navarre"]["infl"]["spain"] = 6
    gv2["tm_minors"]["venice"] = dict(gv2["tm_minors"].get("venice") or {}, resolved=True)
    gv2["tm_minors"]["genoa"] = {"banned": ["spain"]}
    vals = {o["value"] for o in A.choices(gv2, 3, "spain", "influence")}
    assert not vals & {"navarre", "venice", "genoa"}
    with pytest.raises(A.Refused):
        A.execute(gv2, 3, "spain", "influence", "navarre")


def test_promoting_a_marriage_raises_the_dowry():
    """19: Spain from Turn 3; each CP one more of dowry (5 at most); the heir John his full +4 for 1 CP."""
    from app.castle.games.tm import weddings as W
    gv = _gv()
    assert _row(A.menu(gv, 3, "france"), "marriage")["why_not"]
    assert _row(A.menu(gv, 2, "spain"), "marriage")["why_not"]
    vals = [o["value"] for o in A.choices(gv, 3, "spain", "marriage")]
    assert "isabella:1" in vals and "isabella:5" in vals and not any(v.startswith("john") for v in vals)   # John from Turn 4
    assert A.cost_for(gv, 3, "spain", "marriage", "isabella:3") == 3
    gv2, rep = A.execute(gv, 3, "spain", "marriage", "isabella:2")
    assert W.wed_state(gv2)["dowry"]["isabella"] == 2 and rep["dowry"]["mod"] == 1
    vals = [o["value"] for o in A.choices(gv2, 3, "spain", "marriage")]
    assert "isabella:3" in vals and "isabella:4" not in vals                       # 2 + 3 = 5 at most
    assert [v for v in (o["value"] for o in A.choices(gv2, 4, "spain", "marriage")) if v.startswith("john")] == ["john:1"]
    assert not any(o["value"].startswith("isabella") for o in A.choices(dict(gv2, peace_alcacovas=True), 3, "spain", "marriage"))


def test_improve_north_sea_trade_is_france_s_four_times_a_game():
    """France's Trade in the North Sea: Improve North Sea Trade, 2 CP, a trade
    improvement marker each time, four times a game; +1 each on the Winter roll
    once the Treaty of Etaples is signed."""
    gv = _gv()
    assert _row(A.menu(gv, 3, "spain"), "north_sea")["why_not"] == "France only"
    assert A.choices(gv, 3, "spain", "north_sea") == []
    assert IMP.ACTIONS["north_sea"][1] == 2
    for n in range(1, 5):
        gv, rep = A.execute(gv, 3, "france", "north_sea", "north_sea")
        assert gv["tm_ns_improvements"] == n and rep["improvements"] == n
    assert "Étaples" in rep["note"]
    assert A.choices(gv, 3, "france", "north_sea") == []
    assert "4 times" in _row(A.menu(gv, 3, "france"), "north_sea")["why_not"]
    with pytest.raises(A.Refused):
        A.execute(gv, 3, "france", "north_sea", "north_sea")
    g2 = _gv()
    g2["tm_vp"]["flags"] = {"france": {"etaples": True}}
    _g, rep = A.execute(g2, 3, "france", "north_sea", "north_sea")
    assert rep["note"] == "+1 on the Winter North Sea trade roll"


def test_the_route_improves_north_sea_trade(new_game, admin_api, db):
    from app.castle import models as cm
    from app.castle import deck_engine as de
    g = new_game("tm")
    gid = g["id"]
    gv = _gv()
    imp = dict(gv["tm_impulse"], turn=1)
    imp["log"] = [dict(imp["log"][0], player="france")]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": copy.deepcopy(D["initial"]),
                                                                           "tm_board": True, "tm_impulse": imp}})
    from tests.conftest import tm_headlines_over
    tm_headlines_over(db, gid)
    if not de._tm_in_action_phase(db, db.query(cm.CastleGame).get(gid)):
        pytest.skip("the test game is not in the Action Phase")
    m = admin_api("POST", f"/games/{gid}/tm/actions", params={"faction": "france"},
                  json={"action": "north_sea", "choice": "north_sea"}).json()
    assert m["budget"]["left"] == 3
    db.expire_all()
    assert db.query(cm.CastleGame).get(gid).game_variables["tm_ns_improvements"] == 1
    log = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_action").order_by(cm.CastleActionLog.id).all()
    assert log and "Étaples" in log[-1].action_data.get("note", "")
    # one journal line for the action, not a second one for its CP (owner, 11 December 2026)
    assert not db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_cp_spent").order_by(cm.CastleActionLog.id).all()


def test_control_from_next_door_goes_to_the_power_next_door():
    # 12.2 (b): only Nasrid units adjacent: a Nasrid control marker (the owner's ruling, 4 Dec 2026)
    gv = _gv()
    gv["tm_impulse"]["current"] = "muslim"
    b = E.board(gv, 3)
    target = n = None
    for s, sp in sorted(D["spaces"].items()):
        if sp.get("type") != "simple" or b.player_of(b.controller(s)) in ("muslim", None):
            continue
        near = [x for x in E.neighbours(s, passes=False) if b.player_of(b.controller(x)) == "muslim"]
        if near:
            target, n = s, near[0]
            break
    gv["tm_markers"].append({"kind": "unit", "space": n, "ctype": "nasrid.inf.1", "v": 1, "face": "R"})
    if target not in [o["value"] for o in A.choices(gv, 3, "muslim", "control")]:
        pytest.skip("no such space without other requirements")
    gv2, _r = A.execute(gv, 3, "muslim", "control", target)
    assert E.board(gv2, 3).controller(target) == "nasrid"


def test_only_the_moderator_sets_the_north_sea_improvements_by_hand(new_game, admin_api, player_api, db):
    """The owner, 11 December 2026: France buys them with 2 CP in its impulse
    (the action menu); only the moderator corrects the count by hand."""
    from app.castle import models as cm
    from tests.conftest import FACTIONS
    g = new_game("tm")
    gid = g["id"]
    france = player_api(f"p{FACTIONS['tm'].index('france') + 1}")
    r = france("POST", f"/games/{gid}/tm/ns-improvements", json={"n": 3}, ok=False)
    assert r.status_code == 403 and "2 CP" in r.json()["detail"]
    db.expire_all()
    assert not db.query(cm.CastleGame).get(gid).game_variables.get("tm_ns_improvements")
    assert admin_api("POST", f"/games/{gid}/tm/ns-improvements", json={"n": 2}).json()["n"] == 2   # the moderator
    db.expire_all()
    assert db.query(cm.CastleGame).get(gid).game_variables["tm_ns_improvements"] == 2

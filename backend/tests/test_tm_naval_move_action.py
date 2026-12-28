"""TM 16.1: one Naval Move action (1 CP) moves every naval unit and Nao of one
major power, wherever they are, each to an adjacent place. The server charged
1 CP for each stack moved (the audit, 7 December 2026)."""
import copy

from app.castle import models as cm
from app.castle.games.tm import impulses as I
from app.castle.games.tm import movecheck as MC
from tests.conftest import FACTIONS
from tests.test_rules_tm_engagement import D


def _impulse(player="spain", cp=3):
    st, _ = I.note(None, 2, player, "ops", set(), card="A", cp=cp)
    return st


def _spent(st):
    return I.impulse_of(st, 2)["spent"]


def test_the_navy_moves_on_one_action():
    st = _impulse()
    st, e, w = I.spend(st, 2, "spain", "naval_move", fleet="spain", start="cadiz", arrive="gulf_of_cadiz")
    assert e["cp"] == 1 and not w
    st, e, w = I.spend(st, 2, "spain", "naval_move", fleet="spain", start="barcelona", arrive="gulf_of_lion")
    assert e["cp"] == 0 and e["joins"] and not w                         # another stack: the same action
    assert [x["cp"] for x in _spent(st)] == [1]
    assert _spent(st)[0]["arrived"] == ["gulf_of_cadiz", "gulf_of_lion"] and _spent(st)[0]["moves"] == 2


def test_a_ship_that_already_moved_needs_another_action():
    st = _impulse()
    st, _e, _w = I.spend(st, 2, "spain", "naval_move", fleet="spain", start="cadiz", arrive="gulf_of_cadiz")
    st, e, _w = I.spend(st, 2, "spain", "naval_move", fleet="spain", start="gulf_of_cadiz", arrive="alboran_sea")
    assert e["cp"] == 1 and not e.get("joins")                             # one space a Naval Move (16.1)
    assert [x["cp"] for x in _spent(st)] == [1, 1]


def test_another_action_in_between_closes_it():
    st = _impulse(cp=4)
    st, _e, _w = I.spend(st, 2, "spain", "naval_move", fleet="spain", start="cadiz", arrive="gulf_of_cadiz")
    st, _e, _w = I.spend(st, 2, "spain", "move_clear")
    st, e, _w = I.spend(st, 2, "spain", "naval_move", fleet="spain", start="barcelona", arrive="gulf_of_lion")
    assert e["cp"] == 1


def test_the_muslim_and_france_name_the_power_that_moves():
    assert I.fleet_of("muslim", ["nasrid"], 3) == "nasrid"
    assert I.fleet_of("muslim", ["north_africa"], 3) == "north_africa"
    assert I.fleet_of("muslim", ["genoa"], 3) is None                       # an ally: with whichever navy moves
    assert I.fleet_of("france", ["catalonia"], 1) == "france"               # Turn 1: one force
    assert I.fleet_of("france", ["catalonia"], 2) == "catalonia"
    assert I.fleet_of("spain", ["aragon"], 2) == "spain"                    # one Spanish navy (5.4)
    st = _impulse("muslim")
    st, _e, _w = I.spend(st, 2, "muslim", "naval_move", fleet="north_africa", start="algiers", arrive="x")
    st, e, _w = I.spend(st, 2, "muslim", "naval_move", fleet="nasrid", start="malaga", arrive="y")
    assert e["cp"] == 1                                                     # the other power: another action
    st, e, _w = I.spend(st, 2, "muslim", "naval_move", fleet=None, start="genoa", arrive="z")
    assert e["cp"] == 0                                                     # an ally joins the action


def test_the_player_card_action_opens_it_and_the_moves_join():
    st = _impulse()
    st, e, _w = I.spend(st, 2, "spain", "naval_move", cp=1, fleet="spain")  # the Player Card's button
    st, e, _w = I.spend(st, 2, "spain", "naval_move", fleet="spain", start="cadiz", arrive="gulf_of_cadiz")
    assert e["cp"] == 0 and [x["cp"] for x in _spent(st)] == [1]


def test_a_free_naval_move_from_an_event():
    st = _impulse()
    st = I.grant(st, 2, "spain", "TM-003", naval_move=1)
    st, e, _w = I.spend(st, 2, "spain", "naval_move", cp=1, fleet="spain", start="cadiz", arrive="gulf_of_cadiz")
    assert e["cp"] == 0 and e["free"]
    st, e, _w = I.spend(st, 2, "spain", "naval_move", fleet="spain", start="barcelona", arrive="gulf_of_lion")
    assert e["cp"] == 0                                                     # the free action covers the navy


# ── the route ────────────────────────────────────────────────────────────────

def _two_ports():
    """Two Spanish ports, each with its own adjacent Sea Zone."""
    ports = [s for s, sp in sorted(D["spaces"].items()) if sp.get("ports") and sp.get("home") in ("castile", "aragon")]
    a = ports[0]
    b = next(p for p in ports[1:] if not set(MC.ports_of(p)) & set(MC.ports_of(a)))
    return (a, MC.ports_of(a)[0]), (b, MC.ports_of(b)[0])


def test_moving_two_stacks_costs_one_cp(new_game, admin_api, player_api, db):
    from app.castle import deck_engine as de
    (pa, sa), (pb, sb) = _two_ports()
    gv = {"tm_board": True, "tm_markers": copy.deepcopy(D["initial"])}
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") == "unit" and "ns" in str(m.get("ctype")))]
    gv["tm_markers"] += [{"kind": "unit", "space": pa, "ctype": "spain.ns", "v": 1, "face": "S"},
                         {"kind": "unit", "space": pb, "ctype": "spain.ns", "v": 1, "face": "S"}]
    gid = new_game("tm")["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": gv})
    from tests.conftest import tm_headlines_over
    tm_headlines_over(db, gid)
    game = db.query(cm.CastleGame).get(gid)
    spain_p = next(p for p in game.players if p.faction == "spain")
    de.tm_impulse_note(db, game, spain_p, "ops", None, "t", cp=2)
    db.commit()
    st = game.game_variables["tm_impulse"]
    if (I.impulse_of(st, game.current_turn or 1) or {}).get("player") != "spain":
        import pytest
        pytest.skip("not Spain's impulse in this set-up")
    spain = player_api(f"p{FACTIONS['tm'].index('spain') + 1}")
    picks = [{"cls": "spain|ns|S", "n": 1}]
    for frm, to in ((pa, sa), (pb, sb)):
        r = spain("POST", f"/games/{gid}/tm/move", json={"from": frm, "to": to, "picks": picks},
                  params={"faction": "spain"}).json()
        assert r.get("text") or r.get("engagement"), r
    rows = [x.action_data for x in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_cp_spent").order_by(cm.CastleActionLog.id)
            if x.action_data.get("action") == "naval_move"]
    assert [x["cp"] for x in rows] == [1, 0] and rows[1]["joins"]



def test_on_turn_1_the_menu_offers_france_and_catalonia_as_one_navy():
    """16.1 "Exception: On Turn 1 the Catalan and French navies are considered to be a
    single force": the menu asked France to pick one of them (the moderator, 17 Dec 2026)."""
    from app.castle.games.tm import actions as A
    gv = {"tm_markers": [{"kind": "unit", "id": "u1", "ctype": A.NAVAL_CTYPE["france"], "space": "marseille", "v": 1},
                         {"kind": "unit", "id": "u2", "ctype": A.NAVAL_CTYPE["catalonia"], "space": "barcelona", "v": 1}]}
    one = A.naval_move_powers(gv, "france", 1)
    two = A.naval_move_powers(gv, "france", 2)
    assert [o["value"] for o in one] == ["france"] and "Catalonia" in one[0]["label"]
    assert [o["value"] for o in two] == ["france", "catalonia"]
    st, _ = I.note(None, 1, "france", "ops", set(), card="A", cp=3)
    st, _e, _w = I.spend(st, 1, "france", "naval_move", cp=1, fleet=I.fleet_of("france", ["france"], 1))
    st, e, _w = I.spend(st, 1, "france", "naval_move", fleet=I.fleet_of("france", ["catalonia"], 1),
                        start="barcelona", arrive="gulf_of_lion")
    assert e["cp"] == 0                                                     # the Catalan ships join it


def test_the_map_offers_a_free_naval_move_in_an_impulse_with_no_cp(new_game, admin_api, player_api, db):
    """Overseas Kingdom's first option gives no CP and 2 free naval moves: the map lit the
    Sea Zones as "needs 1 CP, 0 left" and the Portuguese player could not move (22 Dec 2026)."""
    import json
    (pa, sa), _ = _two_ports()
    port = next(s for s, sp in sorted(D["spaces"].items()) if sp.get("ports") and sp.get("home") == "portugal")
    gv = {"tm_board": True, "tm_markers": copy.deepcopy(D["initial"])}
    gv["tm_markers"] += [{"kind": "unit", "space": port, "ctype": "portugal.ns", "v": 1, "face": "S"}]
    gid = new_game("tm")["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": gv})
    from tests.conftest import tm_headlines_over
    tm_headlines_over(db, gid)
    game = db.query(cm.CastleGame).get(gid)
    turn = game.current_turn or 1
    gv = dict(game.game_variables)
    st, _ = I.note(gv.get("tm_impulse"), turn, "portugal", "event", set(), card="TM-003", cp=0)
    gv["tm_impulse"] = I.grant(st, turn, "portugal", "Overseas Kingdom", naval_move=2)
    from app.castle import deck_engine as de
    de._tm_save_gv(db, game, gv)
    db.commit()
    portugal = player_api(f"p{FACTIONS['tm'].index('portugal') + 1}")
    picks = [{"cls": "portugal|ns|S", "n": 1}]
    t = portugal("GET", f"/games/{gid}/tm/move-targets",
                 params={"from": port, "picks": json.dumps(picks), "faction": "portugal"}).json()["targets"]
    zones = [x for x in t if x["to"] in MC.ports_of(port)]
    assert zones and all(x["cost"] == 0 and not x["why"] for x in zones), zones
    zone = zones[0]["to"]
    r = portugal("POST", f"/games/{gid}/tm/move", json={"from": port, "to": zone, "picks": picks},
                 params={"faction": "portugal"}).json()
    assert r.get("text") or r.get("engagement"), r
    left = I.grants_of(db.query(cm.CastleGame).get(gid).game_variables["tm_impulse"], turn, "portugal")
    assert left["naval_move"] == 1


def test_a_player_moves_a_nao_from_the_built_naos_box_to_ocean_zone_1(new_game, admin_api, player_api, db):
    """16.1: the Built Naos box is adjacent to Ocean Zone 1; the page offered no destination
    for a new Portuguese Nao (22 Dec 2026). The server takes the move."""
    from app.castle.games.tm import moves as mv
    nid = next(n["id"] for n in mv.raw().get("naos", []) if n.get("power") == "portugal")
    gv = {"tm_board": True, "tm_markers": [m for m in copy.deepcopy(D["initial"]) if not (m.get("kind") == "nao" and m.get("id") == nid)]}
    gv["tm_markers"].append({"kind": "nao", "id": nid, "space": "built_naos"})
    gid = new_game("tm")["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": gv})
    from tests.conftest import tm_headlines_over
    tm_headlines_over(db, gid)
    game = db.query(cm.CastleGame).get(gid)
    turn = game.current_turn or 1
    gv = dict(game.game_variables)
    st, _ = I.note(gv.get("tm_impulse"), turn, "portugal", "event", set(), card="TM-003", cp=0)
    gv["tm_impulse"] = I.grant(st, turn, "portugal", "Overseas Kingdom", naval_move=2)
    from app.castle import deck_engine as de
    de._tm_save_gv(db, game, gv)
    db.commit()
    portugal = player_api(f"p{FACTIONS['tm'].index('portugal') + 1}")
    r = portugal("POST", f"/games/{gid}/tm/move", params={"faction": "portugal"},
                 json={"from": "built_naos", "to": "ocean_1", "picks": [{"item": {"kind": "nao", "id": nid}}]}, ok=False)
    assert r.status_code == 200, r.text


def test_overseas_kingdom_two_naval_moves_each_moves_the_whole_navy():
    """Overseas Kingdom: 2 free Naval Moves, each moving every ship one space (16.1). The menu's
    "Do" opened the first; every stack joins it; a ship that moved again opens the second, free."""
    st, _ = I.note(None, 2, "portugal", "event", set(), card="TM-003", cp=0)
    st = I.grant(st, 2, "portugal", "Overseas Kingdom", naval_move=2)
    st, e, _w = I.spend(st, 2, "portugal", "naval_move", cp=0, fleet="portugal")              # the menu's Do
    st, e, _w = I.spend(st, 2, "portugal", "naval_move", cp=1, fleet="portugal", start="lisbon", arrive="portuguese")
    assert e["cp"] == 0 and e["joins"]
    st, e, _w = I.spend(st, 2, "portugal", "naval_move", cp=1, fleet="portugal", start="porto", arrive="portuguese")
    assert e["cp"] == 0 and e["joins"]
    assert I.cp_now(st, 2, "portugal", "naval_move", 1, fleet="portugal", start="portuguese") == 0
    st, e, w = I.spend(st, 2, "portugal", "naval_move", cp=1, fleet="portugal", start="portuguese", arrive="gulf_of_cadiz")
    assert e["cp"] == 0 and e.get("free") and not w                                          # the second, free
    assert I.grants_of(st, 2, "portugal")["naval_move"] == 0
    assert I.cp_now(st, 2, "portugal", "naval_move", 1, fleet="portugal", start="gulf_of_cadiz") == 1   # a third costs CP

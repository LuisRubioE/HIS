"""The off-map boxes whose counters only the server or the moderator moves (the
audits of 14 and 16 Dec 2026: the Garrison against England moved to Braga, the
units not yet available to Perpignan, by a player's move)."""
import copy

from tests.test_rules_tm_engagement import D


def _game(new_game, admin_api):
    g = new_game("tm")
    gid = g["id"]
    ms = copy.deepcopy(D["initial"]) + [{"kind": "unit", "space": "england_garrison", "ctype": "france.inf.1", "v": 1, "face": "R"},
                                        {"kind": "unit", "space": "set_aside", "ctype": "north_africa.inf.1", "v": 1, "face": "R"}]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_board": True, "tm_markers": ms}})
    return gid


def test_a_player_may_not_move_counters_out_of_the_servers_boxes(new_game, admin_api, player_api):
    gid = _game(new_game, admin_api)
    p4 = player_api("p4")          # France
    r = p4("POST", f"/games/{gid}/tm/move", params={"faction": "france"}, ok=False,
           json={"from": "england_garrison", "to": "paris", "picks": [{"cls": "france|inf|R", "n": 1}]})
    assert r.status_code == 400 and "not by a player" in r.text, r.text
    p1 = player_api("p1")          # the Muslim
    r = p1("POST", f"/games/{gid}/tm/move", params={"faction": "muslim"}, ok=False,
           json={"from": "set_aside", "to": "marrakech", "picks": [{"cls": "north_africa|inf|R", "n": 1}]})
    assert r.status_code == 400 and "not by a player" in r.text, r.text
    r = p1("POST", f"/games/{gid}/tm/move", params={"faction": "muslim"}, ok=False,
           json={"from": "agadir", "to": "dungeon.spain", "picks": [{"cls": "north_africa|inf|R", "n": 1}]})
    assert r.status_code == 400, r.text


def test_the_moderator_still_may(new_game, admin_api):
    gid = _game(new_game, admin_api)
    r = admin_api("POST", f"/games/{gid}/tm/move", params={"faction": "france"}, ok=False,
                  json={"from": "england_garrison", "to": "paris", "picks": [{"cls": "france|inf|R", "n": 1}]})
    assert r.status_code < 300, r.text


def test_only_naos_move_on_the_exploration_map(new_game, admin_api, player_api):
    """16.1: "Only Naos can move between Ocean Zones"; squadrons reach an Ocean Zone
    only as escorts. The audit of 16 Dec 2026 sailed a Portuguese squadron from Ocean
    Zone 3 to Meknes, and another from Ocean Zone 2 to Orleans."""
    g = new_game("tm")
    gid = g["id"]
    ms = copy.deepcopy(D["initial"]) + [{"kind": "unit", "space": "ocean_3", "ctype": "portugal.ns", "v": 1, "face": "S"}]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_board": True, "tm_markers": ms}})
    p2 = player_api("p2")          # Portugal
    r = p2("POST", f"/games/{gid}/tm/move", params={"faction": "portugal"}, ok=False,
           json={"from": "ocean_3", "to": "meknes", "picks": [{"cls": "portugal|ns|S", "n": 1}]})
    assert r.status_code == 400 and "Only Naos" in r.text, r.text
    r = p2("POST", f"/games/{gid}/tm/move", params={"faction": "portugal"}, ok=False,
           json={"from": "ocean_3", "to": "ocean_2", "picks": [{"cls": "portugal|ns|S", "n": 1}]})
    assert r.status_code == 400 and "Only Naos" in r.text, r.text


def test_no_move_outside_the_action_phase(new_game, admin_api, player_api):
    """The audit of 16 Dec 2026: while the Headlines were being chosen a player's moves
    went through, for no CP (_tm_require_cp checks only the Action Phase). Now a
    player's move waits for the Action Phase; the moderator's does not."""
    from app.castle.games.tm import engagement as E
    g = new_game("tm")
    gid = g["id"]
    ms = copy.deepcopy(D["initial"])
    frm = next(m["space"] for m in ms if m.get("kind") == "unit" and m.get("ctype", "").startswith("castile.inf")
               and m["space"] in D["spaces"])
    cls = next(f"castile|inf|{m.get('face', 'R')}" for m in ms if m.get("space") == frm and m.get("ctype", "").startswith("castile.inf"))
    to = sorted(E.neighbours(frm))[0]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_board": True, "tm_markers": ms,
                                                                            "tm_spring": {"turn": 1, "stage": "naval"}}})
    p3 = player_api("p3")          # Spain
    body = {"from": frm, "to": to, "picks": [{"cls": cls, "n": 1}]}
    r = p3("POST", f"/games/{gid}/tm/move", params={"faction": "spain"}, ok=False, json=body)
    assert r.status_code == 400 and "Action Phase" in r.text, r.text
    r = admin_api("POST", f"/games/{gid}/tm/move", params={"faction": "spain"}, ok=False, json=body)
    assert r.status_code < 300, r.text

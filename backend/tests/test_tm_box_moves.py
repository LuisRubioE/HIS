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

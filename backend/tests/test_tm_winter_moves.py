"""18.5 by hand: in the Winter a player's land units move only to go home (the
audit of 14 Dec 2026 moved units from Agadir to Zaragoza, and out of the
set-aside box, once the Winter had begun)."""
import copy

from tests.test_rules_tm_engagement import D


def test_winter_land_moves_go_home_only(new_game, admin_api, player_api):
    g = new_game("tm")
    gid = g["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {
        "tm_board": True, "tm_markers": copy.deepcopy(D["initial"]), "tm_winter_started_turn": 1}})
    p1 = player_api("p1")          # the Muslim player
    pick = [{"cls": "north_africa|inf|R", "n": 1}]
    r = p1("POST", f"/games/{gid}/tm/move", params={"faction": "muslim"}, ok=False,
           json={"from": "agadir", "to": "zaragoza", "picks": pick})
    assert r.status_code == 400 and "18.5" in r.text and "Anfa" in r.text, r.text
    r = p1("POST", f"/games/{gid}/tm/move", params={"faction": "muslim"}, ok=False,
           json={"from": "set_aside", "to": "marrakech", "picks": pick})
    assert r.status_code == 400 and "not by a player" in r.text, r.text      # the box is the server's (test_tm_box_moves)
    # to the nearest fortified space its power holds, or a home key: allowed
    r = p1("POST", f"/games/{gid}/tm/move", params={"faction": "muslim"}, ok=False,
           json={"from": "agadir", "to": "anfa", "picks": pick})
    assert r.status_code < 300, r.text
    # the moderator may move anything
    r = admin_api("POST", f"/games/{gid}/tm/move", params={"faction": "muslim"}, ok=False,
                  json={"from": "agadir", "to": "zaragoza", "picks": [{"cls": "north_africa|cav|", "n": 1}]})
    assert r.status_code < 300, r.text

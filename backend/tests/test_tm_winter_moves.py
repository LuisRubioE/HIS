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


def test_land_units_home_is_confirmed_only_once_nothing_is_left_abroad(new_game, admin_api, player_api):
    """18.5 by hand: the audit of 16 Dec 2026 confirmed "Land units back home" with
    Portuguese units still in Seville; the server now refuses it until they have gone."""
    g = new_game("tm")
    gid = g["id"]
    ms = copy.deepcopy(D["initial"])
    m = next(x for x in ms if x.get("space") == "agadir" and "north_africa" in str(x.get("ctype", "")))
    m["space"] = "zaragoza"
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {
        "tm_board": True, "tm_markers": ms, "tm_winter_started_turn": 1}})
    p1 = player_api("p1")          # the Muslim player
    r = p1("POST", f"/games/{gid}/tm/resources/roll", params={"faction": "muslim"}, ok=False,
           json={"key": "home:muslim"})
    assert r.status_code == 400 and "18.5" in r.text and "Zaragoza" in r.text, r.text
    # the moderator may confirm it all the same
    r = admin_api("POST", f"/games/{gid}/tm/resources/roll", ok=False, json={"key": "home:muslim"})
    assert r.status_code != 400 or "go home first" not in r.text, r.text


def test_winter_naval_moves_by_hand_go_to_the_nearest_controlled_port(new_game, admin_api, player_api):
    """18.7 by hand: the audit of 16 Dec 2026 sailed a Spanish squadron from Corunna to
    Metz once the Winter had begun (the move checks of 16.1 rest in the Winter)."""
    g = new_game("tm")
    gid = g["id"]
    ms = copy.deepcopy(D["initial"]) + [{"kind": "unit", "space": "cantabrian", "ctype": "spain.ns", "v": 1, "face": "S"}]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {
        "tm_board": True, "tm_markers": ms, "tm_winter_started_turn": 1}})
    p3 = player_api("p3")          # Spain
    sq = [{"cls": "spain|ns|S", "n": 1}]
    for frm, to in (("corunna", "metz"), ("cantabrian", "metz"), ("corunna", "cantabrian")):
        r = p3("POST", f"/games/{gid}/tm/move", params={"faction": "spain"}, ok=False, json={"from": frm, "to": to, "picks": sq})
        assert r.status_code == 400 and "18.7" in r.text, (frm, to, r.text)
    from app.castle.games.tm import winter_fleet as WF
    near = next(x for x in WF._fleets({"tm_board": True, "tm_markers": ms}, 1, "spain") if x["space"] == "cantabrian")["options"]
    r = p3("POST", f"/games/{gid}/tm/move", params={"faction": "spain"}, ok=False, json={"from": "cantabrian", "to": near[0], "picks": sq})
    assert r.status_code < 300, r.text
    r = admin_api("POST", f"/games/{gid}/tm/move", params={"faction": "spain"}, ok=False,
                  json={"from": "corunna", "to": "cantabrian", "picks": sq})
    assert r.status_code < 300, r.text                                  # the moderator may

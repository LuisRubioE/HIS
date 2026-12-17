"""Step 3 of closing free edit (Tanto Monta only): the players' seats no longer edit the
map, the VP markers, the minor powers or the weddings by hand, nor move another
player's pieces, nor reassign a settlement; the game's actions do it. The moderator's
seat keeps every correction. A page re-sending what the server already holds passes."""
import copy

from app.castle.games.tm import engagement as E
from tests.conftest import FACTIONS
from tests.test_rules_tm_engagement import D


def _seat(player_api, faction):
    return player_api(f"p{FACTIONS['tm'].index(faction) + 1}")


def _game(new_game, admin_api):
    gv = {"tm_board": True, "tm_markers": copy.deepcopy(D["initial"]), "tm_rules": {"engagement": True}}
    g = new_game("tm")
    admin_api("PATCH", f"/games/{g['id']}/variables", json={"game_variables": gv})
    return g["id"], gv


def test_a_player_cannot_edit_the_map_or_the_vp_by_hand(new_game, admin_api, player_api):
    gid, gv = _game(new_game, admin_api)
    spain = _seat(player_api, "spain")
    ms = copy.deepcopy(gv["tm_markers"])
    edited = ms + [{"kind": "status", "space": "seville", "type": "unrest"}]
    r = spain("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": edited}, "base": {"tm_markers": ms}},
              params={"faction": "spain"}, ok=False)
    assert r.status_code == 403 and "moderator" in r.json()["detail"]
    for key, val in (("tm_vp", {"corsairs": 3}), ("tm_minors", {"navarre": {"control": "france"}}),
                     ("tm_weddings", {"dowry": {"isabella": 2}})):
        r = spain("PATCH", f"/games/{gid}/variables", json={"game_variables": {key: val}}, params={"faction": "spain"}, ok=False)
        assert r.status_code == 403, key
    # re-sending what the server holds is no edit
    stored = admin_api("GET", f"/games/{gid}").json()["game_variables"]["tm_markers"]
    spain("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": stored}, "base": {"tm_markers": stored}},
          params={"faction": "spain"})
    # the Papacy's ally too (owner, 11 December 2026: the server sets it in play)
    r = spain("PATCH", f"/games/{gid}/variables", json={"game_variables": {"papacy_ally": "spain"}}, params={"faction": "spain"}, ok=False)
    assert r.status_code == 403 and "moderator" in r.json()["detail"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"papacy_ally": "spain"}})   # the moderator corrects it
    assert admin_api("GET", f"/games/{gid}").json()["game_variables"]["papacy_ally"] == "spain"
    # nor any other value of the game: whose impulse it is, the VP record, a surrender's flag
    # (audit, 14 Dec 2026: a player's PATCH took the impulse and wrote his own score)
    for key, val in (("tm_impulse", {"turn": 1, "current": "spain"}), ("tm_vp_record", {"1": {"spain": 99}}),
                     ("otranto_seized", True), ("table_note", "x")):
        r = spain("PATCH", f"/games/{gid}/variables", json={"game_variables": {key: val}}, params={"faction": "spain"}, ok=False)
        assert r.status_code == 403 and "moderator" in r.json()["detail"], key
    got = admin_api("GET", f"/games/{gid}").json()["game_variables"]
    assert got["tm_markers"] == stored and "tm_vp_record" not in got and "otranto_seized" not in got
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"table_note": "x"}})   # the moderator may
    assert admin_api("GET", f"/games/{gid}").json()["game_variables"]["table_note"] == "x"


def test_the_moderator_still_corrects_everything(new_game, admin_api):
    gid, gv = _game(new_game, admin_api)
    ms = copy.deepcopy(gv["tm_markers"])
    edited = ms + [{"kind": "status", "space": "seville", "type": "unrest"}]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": edited}, "base": {"tm_markers": ms}},
              params={"faction": "moderator"})
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_weddings": {"dowry": {"isabella": 2}}}},
              params={"faction": "spain"})                 # acting for a player, still his seat
    got = admin_api("GET", f"/games/{gid}").json()["game_variables"]
    assert any(m.get("type") == "unrest" and m.get("space") == "seville" for m in got["tm_markers"])
    assert got["tm_weddings"]["dowry"]["isabella"] == 2


def test_a_player_moves_only_his_own_pieces(new_game, admin_api, player_api):
    gid, gv = _game(new_game, admin_api)
    frm, to = "trujillo", "seville"
    picks = E.picks_of(gv, frm, ["portugal"])
    spain = _seat(player_api, "spain")
    r = spain("POST", f"/games/{gid}/tm/move", json={"from": frm, "to": to, "picks": picks},
              params={"faction": "spain"}, ok=False)
    assert r.status_code == 403 and "own pieces" in r.json()["detail"]
    r = admin_api("POST", f"/games/{gid}/tm/move", json={"from": frm, "to": to, "picks": picks},
                  params={"faction": "portugal"}).json()
    assert r.get("engagement")                              # the moderator moved them (for Portugal)


def test_a_player_cannot_reassign_a_settlement(new_game, admin_api, player_api):
    gid, _gv = _game(new_game, admin_api)
    colonies = admin_api("GET", f"/games/{gid}").json()["game_variables"].get("colonies") or {}
    name = next(iter(colonies), "madeira")
    spain = _seat(player_api, "spain")
    r = spain("POST", f"/games/{gid}/tm/colonies/{name}/owner", json={"owner": "spain"}, params={"faction": "spain"}, ok=False)
    assert r.status_code == 403


def test_the_player_card_refusals_hold_on_the_action_itself(new_game, admin_api, player_api, db):
    """What the menu marks as not possible (a Nao before Turn 3 but Portugal's, 17.4; a corsair
    but the Muslim's) is refused by the action too (audit, 14 Dec 2026: the POST built it)."""
    from app.castle.games.tm import impulses as IMP
    gid, gv = _game(new_game, admin_api)
    from tests.conftest import tm_headlines_over
    tm_headlines_over(db, gid)
    for f in ("spain", "portugal"):
        st = {"turn": 1, "n": 1, "current": f, "log": [{"n": 1, "player": f, "kind": "ops", "card": "x", "cp": 5, "spent": []}]}
        admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_impulse": st}})
        assert IMP.budget(st, 1, f)["left"] == 5
        seat = _seat(player_api, f)
        menu = seat("GET", f"/games/{gid}/tm/actions", params={"faction": f}).json()
        nao = next(a for a in menu["actions"] if a["key"] == "nao")
        r = seat("POST", f"/games/{gid}/tm/actions", json={"action": "nao", "choice": "built_naos"},
                 params={"faction": f}, ok=False)
        if f == "spain":
            assert nao["why_not"] and r.status_code == 400 and "17.4" in r.json()["detail"]
        else:
            assert not nao["why_not"] and r.status_code < 300, r.text
    r = _seat(player_api, "spain")("POST", f"/games/{gid}/tm/actions", json={"action": "corsair", "choice": "algiers"},
                                   params={"faction": "spain"}, ok=False)
    assert r.status_code == 400

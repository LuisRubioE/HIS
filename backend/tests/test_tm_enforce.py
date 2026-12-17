"""TM, G3 "exige" (phase 1, 7 December 2026): for a player, the server refuses a
move the rules leave no doubt about (movecheck.Hard), an action outside its own
impulse (unless it just played a response card) and CP beyond what the impulse
has. Never for the moderator; a game may switch it off (tm_rules.enforce)."""
from app.castle import deck_engine as de
from app.castle import models as cm
from app.castle.games.tm import engagement as E
from app.castle.games.tm import impulses as I
from tests.conftest import FACTIONS, tm_headlines_over
from tests.test_rules_tm_engagement import D
from tests.test_rules_tm_movecheck import INF, _road, _unit


def _game(new_game, admin_api, db, *, impulse=None, cp=1):
    """A TM game in the Action Phase with a Castilian infantry in a; Spain's impulse with cp CP."""
    a, x = _road()
    gid = new_game("tm")["id"]
    ms = admin_api("GET", f"/games/{gid}").json()["game_variables"]["tm_markers"]
    ms = [m for m in ms if not (m.get("space") == a and m.get("kind") in ("unit", "leader"))] + [_unit(a)]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": ms}})
    tm_headlines_over(db, gid)
    game = db.query(cm.CastleGame).get(gid)
    if impulse:
        pl = next(p for p in game.players if p.faction == impulse)
        de.tm_impulse_note(db, game, pl, "ops", None, "t", cp=cp)
        db.commit()
    return gid, a, x


def _far(admin_api, gid, a):
    ms = admin_api("GET", f"/games/{gid}").json()["game_variables"]["tm_markers"]
    return next(s for s, sp in D["spaces"].items() if s not in E.neighbours(a) and s != a and not sp.get("ports")
                and E.board({"tm_markers": ms}, 1).controller(s) == "castile")


def _api(player_api, f):
    return player_api(f"p{FACTIONS['tm'].index(f) + 1}")


def test_a_move_the_map_forbids_is_refused_for_a_player_not_the_moderator(new_game, admin_api, player_api, db):
    gid, a, _x = _game(new_game, admin_api, db, impulse="spain")
    far = _far(admin_api, gid, a)
    r = _api(player_api, "spain")("POST", f"/games/{gid}/tm/move", json={"from": a, "to": far, "picks": INF},
                                  params={"faction": "spain"}, ok=False)
    assert r.status_code == 400 and "not adjacent" in r.json()["detail"]
    ok = admin_api("POST", f"/games/{gid}/tm/move", json={"from": a, "to": far, "picks": INF})   # the moderator, by hand
    assert ok.status_code == 200


def test_only_in_your_own_impulse_and_with_the_cp_it_has(new_game, admin_api, player_api, db):
    gid, a, x = _game(new_game, admin_api, db)                                    # nobody's impulse yet
    spain = _api(player_api, "spain")
    r = spain("POST", f"/games/{gid}/tm/move", json={"from": a, "to": x, "picks": INF}, params={"faction": "spain"}, ok=False)
    assert r.status_code == 400 and "impulse" in r.json()["detail"]
    game = db.query(cm.CastleGame).get(gid)
    de.tm_impulse_note(db, game, next(p for p in game.players if p.faction == "spain"), "ops", None, "t", cp=1)
    db.commit()
    spain("POST", f"/games/{gid}/tm/move", json={"from": a, "to": x, "picks": INF}, params={"faction": "spain"})
    back = spain("POST", f"/games/{gid}/tm/move", json={"from": x, "to": a, "picks": INF}, params={"faction": "spain"}, ok=False)
    assert back.status_code == 400 and "has 0 left" in back.json()["detail"]


def test_the_switch_puts_it_back_to_warnings_and_only_the_moderator_flips_it(new_game, admin_api, player_api, db):
    gid, a, _x = _game(new_game, admin_api, db, impulse="spain")
    spain = _api(player_api, "spain")
    no = spain("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_rules": {"enforce": False}}}, ok=False)
    assert no.status_code == 403
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_rules": {"enforce": False}}})
    far = _far(admin_api, gid, a)
    r = spain("POST", f"/games/{gid}/tm/move", json={"from": a, "to": far, "picks": INF}, params={"faction": "spain"}).json()
    assert r["warnings"] and "not adjacent" in r["warnings"][0]                  # noted, not refused


def test_a_response_card_lets_its_player_act_out_of_turn():
    st, _ = I.note(None, 2, "muslim", "ops", set(), card="A", cp=2)
    assert "impulse" in I.may_spend(st, 2, "spain", "move_clear", 1)
    st, _ = I.note(st, 2, "spain", "event", set(), card="R", out_of_turn=True)    # Spain answers with a response
    assert I.may_spend(st, 2, "spain", "move_clear", 1) is None
    assert I.may_spend(st, 2, "muslim", "regular", None) is None                  # 2 CP of 2
    assert "costs 3" in I.may_spend(st, 2, "muslim", "cavalry", None)


def test_a_naval_move_that_joins_the_action_needs_no_cp_left():
    st, _ = I.note(None, 2, "spain", "ops", set(), card="A", cp=1)
    st, _e, _w = I.spend(st, 2, "spain", "naval_move", fleet="spain", start="cadiz", arrive="gulf_of_cadiz")
    assert I.may_spend(st, 2, "spain", "naval_move", 1, fleet="spain", start="barcelona") is None     # 16.1
    assert "has 0 left" in I.may_spend(st, 2, "spain", "naval_move", 1, fleet="spain", start="gulf_of_cadiz")

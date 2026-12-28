"""21.7: a Christian power not allied with the Papacy declares war on it in the
Action Phase by paying one random card from its hand (POST /tm/papacy-war)."""
import copy

import pytest

from app.castle import deck_engine as de
from app.castle import models as cm
from app.castle.games.tm import diplomacy as DIP


def _setup(new_game, admin_api, db, current="spain"):
    g = new_game("tm")
    gid = g["id"]
    imp = {"turn": 1, "n": 1, "current": current, "passes": 0, "log": []}
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {
        "tm_markers": copy.deepcopy(de._tm_board_def()["initial"]), "tm_board": True, "tm_impulse": imp}})
    game = db.get(cm.CastleGame, gid)
    from tests.conftest import tm_headlines_over
    tm_headlines_over(db, gid)
    if not de._tm_in_action_phase(db, game):
        pytest.skip("the test game is not in the Action Phase")
    return gid


def _hand(db, gid, faction):
    db.expire_all()
    pl = next(p for p in db.get(cm.CastleGame, gid).players if p.faction == faction)
    return [i for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, state="in_hand", held_by_player_id=pl.id)]


def test_the_problems():
    gv = {"tm_markers": [], "tm_board": True}
    assert "Christian" in DIP.papacy_dow_problem(gv, "muslim")
    assert DIP.papacy_dow_problem(gv, "france") is None
    assert "allied" in DIP.papacy_dow_problem(dict(gv, papacy_ally="france"), "france")
    gv2 = DIP.papacy_dow(gv, "spain")
    assert DIP.relation(gv2, "spain", "papacy") == "war"
    assert "already" in DIP.papacy_dow_problem(gv2, "spain")


def test_spain_declares_war_on_the_papacy_paying_a_random_card(new_game, admin_api, db):
    gid = _setup(new_game, admin_api, db)
    before = _hand(db, gid, "spain")
    if not before:
        pytest.skip("Spain holds no card in the test game")
    r = admin_api("POST", f"/games/{gid}/tm/papacy-war", params={"faction": "spain"})
    assert len(_hand(db, gid, "spain")) == len(before) - 1
    gv = db.get(cm.CastleGame, gid).game_variables
    assert DIP.relation(gv, "spain", "papacy") == "war"
    log = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_papacy_war").order_by(cm.CastleActionLog.id).all()
    assert log and log[-1].action_data["card_name"] == r.json()["card_name"]
    r = admin_api("POST", f"/games/{gid}/tm/papacy-war", params={"faction": "spain"}, ok=False)
    assert r.status_code == 400 and "already" in r.text


def test_not_on_another_players_impulse_nor_by_the_papacys_ally(new_game, admin_api, db):
    gid = _setup(new_game, admin_api, db, current="france")
    r = admin_api("POST", f"/games/{gid}/tm/papacy-war", params={"faction": "spain"}, ok=False)
    assert r.status_code == 400 and "impulse" in r.text
    if (db.get(cm.CastleGame, gid).game_variables or {}).get("papacy_ally") == "france":
        r = admin_api("POST", f"/games/{gid}/tm/papacy-war", params={"faction": "france"}, ok=False)
        assert r.status_code == 400 and "allied" in r.text

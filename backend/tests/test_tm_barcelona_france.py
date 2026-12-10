"""21.7 Treaty of Barcelona signed by France without the card (POST /tm/barcelona):
(a) Roussillon to Aragon, home spaces given back, peace; (c) cards to Spain in
France's Spring Deployment, the war left as it is. The card leaves the game."""
import copy

import pytest

from app.castle import deck_engine as de
from app.castle import models as cm
from app.castle.games.tm import diplomacy as DIP


def _game(new_game, admin_api, db, turn=2, **extra):
    g = new_game("tm")
    gid = g["id"]
    ms = copy.deepcopy(de._tm_board_def()["initial"])
    for s in ("perpignan", "ceret"):
        de._tm_set_control(ms, de._tm_board_def(), s, "france")
    gv = {"tm_markers": ms, "tm_board": True}
    DIP._set_relation(gv, "spain", "france", "war")
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": dict(gv, **extra)})
    game = db.get(cm.CastleGame, gid)
    game.current_turn = turn
    db.commit()
    if db.query(cm.CastleHeadlinesPhase).filter_by(game_id=gid, turn_number=turn).first():
        pytest.skip("the test game is past the Diplomacy Phase")
    return gid


def _card_state(db, gid, nid):
    db.expire_all()
    return next((i.state for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=gid) if i.card.card_natural_id == nid), None)


def _hand(db, gid, faction):
    db.expire_all()
    pl = next(p for p in db.get(cm.CastleGame, gid).players if p.faction == faction)
    return db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, state="in_hand", held_by_player_id=pl.id).all()


def test_way_a_cedes_roussillon_and_makes_peace(new_game, admin_api, db):
    gid = _game(new_game, admin_api, db)
    r = admin_api("POST", f"/games/{gid}/tm/barcelona", params={"faction": "france"}, json={"mode": "a"}).json()
    assert r["peace"] and sorted(r["roussillon"]) == ["Ceret", "Perpignan"]
    db.expire_all()
    g = db.get(cm.CastleGame, gid)
    gv = g.game_variables
    assert gv["treaty_barcelona"] is True
    b = de._TmBoard(g, 2)
    assert b.player_of(b.controller("perpignan")) == "spain" and b.player_of(b.controller("ceret")) == "spain"
    assert DIP.relation(gv, "spain", "france") != "war"
    assert _card_state(db, gid, "TM-118") in ("removed", None)          # None: not in the game yet (a later deck)
    r = admin_api("POST", f"/games/{gid}/tm/barcelona", params={"faction": "france"}, json={"mode": "a"}, ok=False)
    assert r.status_code == 400 and "already" in r.text


def test_not_on_turn_1_nor_by_spain(new_game, admin_api, db):
    gid = _game(new_game, admin_api, db, turn=1)
    r = admin_api("POST", f"/games/{gid}/tm/barcelona", params={"faction": "france"}, json={"mode": "a"}, ok=False)
    assert r.status_code == 400 and "Turn 1" in r.text
    r = admin_api("POST", f"/games/{gid}/tm/barcelona", params={"faction": "spain"}, json={"mode": "a"}, ok=False)
    assert r.status_code == 400


def test_way_c_two_cards_to_spain_in_frances_spring(new_game, admin_api, db):
    spring = {"turn": 2, "stage": "troops", "idx": 0, "order": ["france"], "done": {}}
    gid = _game(new_game, admin_api, db, tm_spring=spring)
    mine = [i for i in _hand(db, gid, "france") if i.deck_type == "main" and not de._is_home(i.card)
            and i.card.card_natural_id != "TM-118"]
    if len(mine) < 2:
        pytest.skip("France holds fewer than two cards in the test game")
    ids = [mine[0].id, mine[1].id]
    r = admin_api("POST", f"/games/{gid}/tm/barcelona", params={"faction": "france"}, json={"mode": "c", "cards": ids[:1]}, ok=False)
    assert r.status_code == 400 and "two cards" in r.text
    r = admin_api("POST", f"/games/{gid}/tm/barcelona", params={"faction": "france"}, json={"mode": "c", "cards": ids}).json()
    assert len(r["given"]) == 2
    spain = {i.id for i in _hand(db, gid, "spain")}
    assert set(ids) <= spain
    gv = db.get(cm.CastleGame, gid).game_variables
    assert gv["treaty_barcelona"] is True and DIP.relation(gv, "spain", "france") == "war"
    assert de._TmBoard(db.get(cm.CastleGame, gid), 2).controller("perpignan") == "france"


def test_way_c_only_in_frances_spring(new_game, admin_api, db):
    gid = _game(new_game, admin_api, db)
    r = admin_api("POST", f"/games/{gid}/tm/barcelona", params={"faction": "france"}, json={"mode": "c", "cards": [1, 2]}, ok=False)
    assert r.status_code == 400 and "Spring" in r.text

"""TM: a card played for CP goes back to the hand while nothing else has happened
(the owner's request, 21 Dec 2026: "until you do something that could open a
response window, you should be able to change the card"; games/tm/undo.py)."""
from app.castle import models as cm
from app.castle.games.tm import undo as U
from tests.test_tm_impulse_flow import _api, _game, _hand


def _play_ops(player_api, gid, f, card):
    return _api(player_api, f)("POST", f"/games/{gid}/cards/{card.id}/play", params={"faction": f},
                               json={"play_type": "ops"})


def _game2(new_game, db):
    """The flow tests' game, with a second card for the Muslim: a player whose hand
    empties passes at once, and a play that passed someone is never taken back."""
    from app.castle import deck_engine as de
    game, ps = _game(new_game, db)
    spare = next(i for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=game.id, deck_type="main",
                                                                          state="discarded")
                 if not de._is_home(i.card) and not de._is_mandatory(i.card))
    spare.state, spare.held_by_player_id = "in_hand", ps["muslim"].id
    db.commit()
    return game, ps


def _menu(player_api, gid, f):
    return _api(player_api, f)("GET", f"/games/{gid}/tm/actions", params={"faction": f}).json()


def test_a_card_played_for_cp_goes_back_to_the_hand(new_game, player_api, db):
    game, ps = _game2(new_game, db)
    gid = game.id
    card = _hand(db, game, ps["muslim"])[0]
    imp_before = dict(db.get(cm.CastleGame, gid).game_variables or {}).get("tm_impulse")
    _play_ops(player_api, gid, "muslim", card)
    m = _menu(player_api, gid, "muslim")
    assert m["undo"] and m["undo"]["card"]["instance_id"] == card.id
    assert _menu(player_api, gid, "portugal")["undo"] is None                 # only its player
    m = _api(player_api, "muslim")("POST", f"/games/{gid}/tm/actions/undo", params={"faction": "muslim"}).json()
    assert m["undo"] is None
    db.expire_all()
    inst = db.get(cm.CastleGameCardInstance, card.id)
    assert inst.state == "in_hand" and inst.held_by_player_id == ps["muslim"].id
    gv = db.get(cm.CastleGame, gid).game_variables
    assert gv.get("tm_impulse") == imp_before and U.KEY not in gv
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_card_taken_back").count() == 1
    # and another card may be played in its place
    _play_ops(player_api, gid, "muslim", inst)


def test_no_take_back_once_a_cp_is_spent(new_game, player_api, db):
    from app.castle import deck_engine as de
    game, ps = _game2(new_game, db)
    gid = game.id
    card = _hand(db, game, ps["muslim"])[0]
    _play_ops(player_api, gid, "muslim", card)
    assert _menu(player_api, gid, "muslim")["undo"]["card"]
    g = db.get(cm.CastleGame, gid)
    de.tm_spend_cp(db, g, "muslim", "unrest", None, "t", cp=1, note="by hand")   # any CP spent
    db.commit()
    assert _menu(player_api, gid, "muslim")["undo"] is None
    r = _api(player_api, "muslim")("POST", f"/games/{gid}/tm/actions/undo", params={"faction": "muslim"}, ok=False)
    assert r.status_code == 400


def test_no_take_back_once_anything_else_happened(new_game, player_api, admin_api, db):
    game, ps = _game2(new_game, db)
    gid = game.id
    card = _hand(db, game, ps["muslim"])[0]
    _play_ops(player_api, gid, "muslim", card)
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_note": "something else"}})
    assert _menu(player_api, gid, "muslim")["undo"] is None
    r = _api(player_api, "muslim")("POST", f"/games/{gid}/tm/actions/undo", params={"faction": "muslim"}, ok=False)
    assert r.status_code == 400
    db.expire_all()
    assert db.get(cm.CastleGameCardInstance, card.id).state != "in_hand"


def test_a_journal_line_since_the_play_forbids_it_but_chat_does_not(new_game, player_api, db):
    game, ps = _game2(new_game, db)
    gid = game.id
    card = _hand(db, game, ps["muslim"])[0]
    _play_ops(player_api, gid, "muslim", card)
    _api(player_api, "spain")("POST", f"/games/{gid}/message", json={"message": "nice card", "faction": "spain"})
    assert _menu(player_api, gid, "muslim")["undo"]                          # table talk changes nothing
    from app.castle import deck_engine as de
    g = db.get(cm.CastleGame, gid)
    de._log(db, gid, g.current_turn or 1, None, "t", "tm_probe_event", {})
    db.commit()
    r = _api(player_api, "muslim")("POST", f"/games/{gid}/tm/actions/undo", params={"faction": "muslim"}, ok=False)
    assert r.status_code == 400 and "taken back" in r.text


def test_unit_only_a_plain_play_qualifies():
    before = {"tm_impulse": {"n": 0}}
    after = {"tm_impulse": {"n": 1}}
    card = {"id": 1, "name": "C"}
    assert U.card_takeback(before, after, player="spain", turn=1, card=card, cp=0, new_logs=["play_ops"])
    assert U.card_takeback(before, after, player="spain", turn=1, card=card, cp=0,
                           new_logs=["play_ops", "tm_dice"]) is None           # something rolled
    assert U.card_takeback(before, dict(after, tm_gate={"x": 1}), player="spain", turn=1, card=card, cp=0,
                           new_logs=["play_ops"]) is None                      # a window or pause opened

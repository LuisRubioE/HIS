"""IE: a player whose hand holds only National Goals has no card left to play,
so the server passes him (2 December 2026: IE players were never auto-passed,
the National Goals counted as cards in hand)."""
from app.castle import deck_engine as de
from app.castle import models as cm


def _hand(db, gid, pl):
    return db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, state="in_hand", held_by_player_id=pl.id).all()


def test_national_goals_do_not_keep_a_player_in(new_game, db):
    g = new_game("ie")
    gid = g["id"]
    game = db.query(cm.CastleGame).get(gid)
    pl = next(p for p in game.players if p.faction != "moderator" and p.status == "confirmed")
    pl.passed_current_turn = False
    for inst in _hand(db, gid, pl):
        inst.state, inst.held_by_player_id = "discarded", None
    ng = cm.CastleCard(game_type_code="ie", card_natural_id="IE-NGX1", name="A National Goal", deck_type="ng")
    main = cm.CastleCard(game_type_code="ie", card_natural_id="IE-MX1", name="An action card", deck_type="main", ops_value=2)
    db.add_all([ng, main])
    db.flush()
    db.add(cm.CastleGameCardInstance(game_id=gid, card_id=ng.id, deck_type="ng", state="in_hand", held_by_player_id=pl.id))
    keep = cm.CastleGameCardInstance(game_id=gid, card_id=main.id, deck_type="main", state="in_hand", held_by_player_id=pl.id)
    db.add(keep)
    db.flush()
    de._auto_pass_if_hand_empty(db, game, pl, game.current_turn or 1, 1, "t")
    assert not pl.passed_current_turn                                           # an action card is still there
    keep.state, keep.held_by_player_id = "discarded", None
    db.flush()
    de._auto_pass_if_hand_empty(db, game, pl, game.current_turn or 1, 1, "t")
    assert pl.passed_current_turn                                               # only the National Goal: passed
    db.rollback()

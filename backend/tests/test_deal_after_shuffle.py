"""The deck is shuffled, with the discards and the turn's new cards, before the New Turn's deal
(IE 10.1: "each turn the discard pile is always reshuffled into the draw deck before new cards
are dealt"; VQ and PIP the same; TM's own test is in test_tm_audit_cards.py)."""
import pytest

from app.castle import deck_engine as de
from app.castle import models as cm

CI = cm.CastleGameCardInstance


@pytest.mark.parametrize("code", ("vq", "ie", "pip"))
def test_no_card_is_dealt_from_an_unshuffled_deck(new_game, admin_api, db, monkeypatch, code):
    gid = new_game(code)["id"]
    admin_api("POST", f"/games/{gid}/start", json={}, ok=False)
    game = db.query(cm.CastleGame).filter_by(id=gid).first()
    for inst in db.query(CI).filter_by(game_id=gid, state="in_deck", deck_type="main").limit(6):
        inst.state, inst.draw_order = "discarded", None
    db.flush()
    seen, deal = [], de._auto_draw_for_players

    def spy(db_, game_, *a, **k):
        db_.flush()
        seen.extend(i.draw_order for i in db_.query(CI).filter_by(game_id=game_.id, state="in_deck", deck_type="main"))
        return deal(db_, game_, *a, **k)
    monkeypatch.setattr(de, "_auto_draw_for_players", spy)
    de._advance_turn(db, game, None, "t", game.current_turn or 1)
    assert seen and None not in seen and len(set(seen)) == len(seen)
    db.rollback()

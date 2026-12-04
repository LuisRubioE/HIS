"""TM cards completed in batch D: the impulse flow (castle/games/tm/events.py and
deck_engine.play_card)."""
import copy

import pytest

from app.castle import deck_engine as de
from tests.test_rules_tm_events import D


def test_a_retrieved_card_is_not_played_as_an_event_twice_in_a_turn(new_game, admin_api, db):
    from app.castle import models as cm
    g = new_game("tm")
    gid = g["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": copy.deepcopy(D["initial"]), "tm_board": True}})
    card = cm.CastleCard(game_type_code="tm", card_natural_id="TM-105", name="Marine technology", deck_type="main",
                         card_type="event", ops_value=3, after_event_action="discard")
    db.add(card)
    db.flush()
    game = db.get(cm.CastleGame, gid)
    pl = next(p for p in game.players if p.faction == "france")
    inst = cm.CastleGameCardInstance(game_id=gid, card_id=card.id, deck_type="main", state="in_hand", held_by_player_id=pl.id)
    db.add(inst)
    db.flush()
    de.play_card(db, game, pl, inst, "event", 1, "t")
    db.commit()
    admin_api("POST", f"/games/{gid}/tm/event", json={"answers": {"player": "spain"}})
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    inst = db.get(cm.CastleGameCardInstance, inst.id)
    sp = next(p for p in game.players if p.faction == "spain")
    inst.state, inst.held_by_player_id = "in_hand", sp.id               # taken back by Tanto Monta
    db.flush()
    with pytest.raises(ValueError, match="already played as an event this turn"):
        de.play_card(db, game, sp, inst, "event", 1, "t")
    de.play_card(db, game, sp, inst, "ops", 1, "t")                     # for its CP: fine
    db.rollback()

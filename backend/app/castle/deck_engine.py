"""
CASTLE deck engine — all card state transitions happen here.
Pure SQLAlchemy, no FastAPI dependencies.
Every mutation appends an immutable log entry and flushes (does NOT commit).
Callers are responsible for db.commit().
"""
import random
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from . import models


# ── Internal helpers ──────────────────────────────────────────────────────────

def _log(
    db: Session,
    game_id: int,
    turn: int,
    user_id: Optional[int],
    user_name: str,
    action_type: str,
    data: dict,
    card_instance_id: Optional[int] = None,
) -> models.CastleActionLog:
    last = (
        db.query(models.CastleActionLog)
        .filter(models.CastleActionLog.game_id == game_id)
        .order_by(models.CastleActionLog.sequence_number.desc())
        .first()
    )
    seq = (last.sequence_number + 1) if last else 1
    entry = models.CastleActionLog(
        game_id=game_id,
        turn_number=turn,
        user_id=user_id,
        user_name=user_name,
        action_type=action_type,
        action_data=data or {},
        sequence_number=seq,
        card_instance_id=card_instance_id,
    )
    db.add(entry)
    db.flush()
    return entry


def _get_state(db: Session, game_id: int) -> models.CastleGameState:
    return db.query(models.CastleGameState).filter(
        models.CastleGameState.game_id == game_id
    ).first()


def _current_turn(db: Session, game_id: int) -> int:
    state = _get_state(db, game_id)
    return state.current_turn if state else 1


def _resolve_home_card_player(
    db: Session, game: models.CastleGame, card: models.CastleCard
) -> Optional[models.CastleGamePlayer]:
    """Return which confirmed player receives this home card this turn."""
    if card.home_card_faction:
        return db.query(models.CastleGamePlayer).filter(
            models.CastleGamePlayer.game_id == game.id,
            models.CastleGamePlayer.faction == card.home_card_faction,
            models.CastleGamePlayer.status == "confirmed",
        ).first()

    if card.home_card_condition == "papal_ally":
        state = _get_state(db, game.id)
        if state and state.papal_ally_player_id:
            return db.query(models.CastleGamePlayer).filter(
                models.CastleGamePlayer.id == state.papal_ally_player_id
            ).first()

    return None


def _deal_home_cards(
    db: Session, game: models.CastleGame, turn: int,
    user_id: Optional[int], user_name: str,
) -> None:
    """Create in_hand instances for all home cards applicable to this turn."""
    home_cards = db.query(models.CastleCard).filter(
        models.CastleCard.game_type_code == game.game_type_code,
        models.CastleCard.is_home_card == True,
        models.CastleCard.available_from_turn <= turn,
    ).all()

    for card in home_cards:
        player = _resolve_home_card_player(db, game, card)
        if player is None:
            continue
        inst = models.CastleGameCardInstance(
            game_id=game.id,
            card_id=card.id,
            deck_type=card.deck_type,
            state="in_hand",
            held_by_player_id=player.id,
            turn_entered=turn,
        )
        db.add(inst)
        db.flush()
        _log(db, game.id, turn, user_id, user_name, "home_card_dealt", {
            "card_name": card.name,
            "card_natural_id": card.card_natural_id,
            "faction": player.faction,
        }, card_instance_id=inst.id)


def _add_new_turn_cards(
    db: Session, game: models.CastleGame, turn: int,
    user_id: Optional[int], user_name: str,
) -> None:
    """Add cards that automatically enter the deck at this turn number."""
    new_cards = db.query(models.CastleCard).filter(
        models.CastleCard.game_type_code == game.game_type_code,
        models.CastleCard.available_from_turn == turn,
        models.CastleCard.is_home_card == False,
        models.CastleCard.available_condition == None,
    ).all()

    for card in new_cards:
        inst = models.CastleGameCardInstance(
            game_id=game.id,
            card_id=card.id,
            deck_type=card.deck_type,
            state="in_deck",
            turn_entered=turn,
        )
        db.add(inst)
        db.flush()
        _log(db, game.id, turn, user_id, user_name, "card_entered_deck", {
            "card_name": card.name,
            "card_natural_id": card.card_natural_id,
            "deck_type": card.deck_type,
        }, card_instance_id=inst.id)


# ── Public API ────────────────────────────────────────────────────────────────

def start_game(
    db: Session,
    game: models.CastleGame,
    user_id: int,
    user_name: str,
) -> None:
    """
    Transition game from setup → active.
    Initialises the deck with all turn-1 cards and deals home cards.
    """
    if game.status != "setup":
        raise ValueError("Game is not in setup status")

    confirmed = [p for p in game.players if p.status == "confirmed"]
    if len(confirmed) < 2:
        raise ValueError("At least 2 confirmed players required to start")

    turn = 1

    # Load all non-home, non-conditional cards available from turn 1
    initial_cards = db.query(models.CastleCard).filter(
        models.CastleCard.game_type_code == game.game_type_code,
        models.CastleCard.available_from_turn <= turn,
        models.CastleCard.is_home_card == False,
        models.CastleCard.available_condition == None,
    ).all()

    for card in initial_cards:
        db.add(models.CastleGameCardInstance(
            game_id=game.id,
            card_id=card.id,
            deck_type=card.deck_type,
            state="in_deck",
            turn_entered=turn,
        ))
    db.flush()

    _deal_home_cards(db, game, turn, user_id, user_name)

    game.status = "active"
    state = _get_state(db, game.id)
    if state:
        state.current_turn = turn

    _log(db, game.id, turn, user_id, user_name, "game_started", {
        "player_count": len(confirmed),
        "initial_deck_size": len(initial_cards),
    })


def draw_card(
    db: Session,
    game: models.CastleGame,
    player: models.CastleGamePlayer,
    user_id: int,
    user_name: str,
    deck_type: str = "main",
) -> models.CastleGameCardInstance:
    """Draw a random card from the specified deck into the player's hand."""
    if game.status != "active":
        raise ValueError("Game is not active")

    turn = _current_turn(db, game.id)

    available = db.query(models.CastleGameCardInstance).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleGameCardInstance.deck_type == deck_type,
        models.CastleGameCardInstance.state == "in_deck",
    ).all()

    if not available:
        raise ValueError(f"No cards remaining in the {deck_type} deck")

    inst = random.choice(available)
    inst.state = "in_hand"
    inst.held_by_player_id = player.id
    inst.drawn_at = datetime.now(timezone.utc)
    db.flush()

    _log(db, game.id, turn, user_id, user_name, "draw_card", {
        "card_name": inst.card.name,
        "card_natural_id": inst.card.card_natural_id,
        "deck_type": deck_type,
        "faction": player.faction,
    }, card_instance_id=inst.id)

    return inst


def play_card(
    db: Session,
    game: models.CastleGame,
    player: models.CastleGamePlayer,
    card_instance: models.CastleGameCardInstance,
    play_type: str,
    user_id: int,
    user_name: str,
    notes: str = "",
) -> models.CastleGameCardInstance:
    """
    Play a card as 'event' or 'ops'.
    - event: card goes to after_event_action state (discard or remove)
    - ops:   card always goes to discard; blocked if mandatory_event=True
    """
    if game.status != "active":
        raise ValueError("Game is not active")
    if card_instance.state != "in_hand":
        raise ValueError("Card is not in hand")
    if card_instance.held_by_player_id != player.id:
        raise ValueError("Card does not belong to this player")
    if play_type not in ("event", "ops"):
        raise ValueError("play_type must be 'event' or 'ops'")

    card = card_instance.card

    if play_type == "ops" and card.mandatory_event:
        raise ValueError(f"'{card.name}' must be played as event, not as ops")

    turn = _current_turn(db, game.id)

    new_state = card.after_event_action if play_type == "event" else "discarded"
    ops_used = card.ops_value if play_type == "ops" else None

    card_instance.state = new_state
    card_instance.held_by_player_id = None
    card_instance.played_at = datetime.now(timezone.utc)
    db.flush()

    _log(db, game.id, turn, user_id, user_name, f"play_{play_type}", {
        "card_name": card.name,
        "card_natural_id": card.card_natural_id,
        "faction": player.faction,
        "ops_used": ops_used,
        "final_state": new_state,
        "notes": notes,
    }, card_instance_id=card_instance.id)

    return card_instance


def validate_end_turn(
    db: Session,
    game: models.CastleGame,
    player: models.CastleGamePlayer,
) -> list[str]:
    """
    Return list of blocking card names.
    Empty list means the player can end their turn.
    Blocks on: home cards or mandatory cards still in hand.
    """
    blocking = (
        db.query(models.CastleGameCardInstance)
        .join(models.CastleCard, models.CastleGameCardInstance.card_id == models.CastleCard.id)
        .filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.state == "in_hand",
            models.CastleGameCardInstance.held_by_player_id == player.id,
            (models.CastleCard.is_home_card == True) | (models.CastleCard.mandatory_event == True),
        ).all()
    )
    return [inst.card.name for inst in blocking]


def end_turn(
    db: Session,
    game: models.CastleGame,
    player: models.CastleGamePlayer,
    user_id: int,
    user_name: str,
) -> None:
    """
    Mark a player as having ended their turn.
    If all confirmed players have passed, automatically advance to the next turn.
    """
    if game.status != "active":
        raise ValueError("Game is not active")
    if player.passed_current_turn:
        raise ValueError("You have already ended your turn for this round")

    blocking = validate_end_turn(db, game, player)
    if blocking:
        raise ValueError(
            f"Must play before ending turn: {', '.join(blocking)}"
        )

    turn = _current_turn(db, game.id)
    player.passed_current_turn = True
    db.flush()

    _log(db, game.id, turn, user_id, user_name, "player_passed", {
        "faction": player.faction,
    })

    # Auto-advance if everyone has passed
    confirmed = [p for p in game.players if p.status == "confirmed"]
    if all(p.passed_current_turn for p in confirmed):
        _advance_turn(db, game, user_id, user_name, turn)


def _advance_turn(
    db: Session,
    game: models.CastleGame,
    user_id: int,
    user_name: str,
    old_turn: int,
) -> None:
    """Advance the game to the next turn: reset passes, add new cards, deal homes."""
    state = _get_state(db, game.id)
    new_turn = old_turn + 1

    if game.max_turns and new_turn > game.max_turns:
        game.status = "completed"
        game.completed_at = datetime.now(timezone.utc)
        _log(db, game.id, old_turn, user_id, user_name, "game_completed", {
            "reason": "max_turns_reached",
            "turns_played": old_turn,
        })
        return

    state.current_turn = new_turn
    game.current_turn = new_turn

    for p in game.players:
        if p.status == "confirmed":
            p.passed_current_turn = False
    db.flush()

    _log(db, game.id, new_turn, user_id, user_name, "turn_started", {
        "turn": new_turn,
    })

    _add_new_turn_cards(db, game, new_turn, user_id, user_name)
    _deal_home_cards(db, game, new_turn, user_id, user_name)

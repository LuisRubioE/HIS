"""
CASTLE gameplay endpoints — start game, draw, play, end turn.
"""
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from ...database import get_db
from ... import models as his_models
from ..auth import get_castle_user
from .. import models as castle_models, deck_engine
from ..schemas import (
    CastleCardInstanceOut,
    CastleDeckStateOut,
    CastleDrawRequest,
    CastleGameOut,
    CastlePlayCardRequest,
)

router = APIRouter(prefix="/api/castle", tags=["castle-gameplay"])


# ── Helpers ───────────────────────────────────────────────────────────────────

def _game_or_404(db: Session, game_id: int) -> castle_models.CastleGame:
    game = db.query(castle_models.CastleGame).filter(
        castle_models.CastleGame.id == game_id
    ).first()
    if not game:
        raise HTTPException(404, "Game not found")
    return game


def _confirmed_player_or_403(
    db: Session, game_id: int, user_id: int
) -> castle_models.CastleGamePlayer:
    player = db.query(castle_models.CastleGamePlayer).filter(
        castle_models.CastleGamePlayer.game_id == game_id,
        castle_models.CastleGamePlayer.user_id == user_id,
        castle_models.CastleGamePlayer.status == "confirmed",
    ).first()
    if not player:
        raise HTTPException(403, "You are not a confirmed player in this game")
    return player


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.post("/games/{game_id}/start", response_model=CastleGameOut)
def start_game(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _game_or_404(db, game_id)
    if (
        game.created_by_id != current_user.id
        and current_user.role != his_models.UserRole.admin
    ):
        raise HTTPException(403, "Only the game creator or an admin can start the game")

    try:
        deck_engine.start_game(db, game, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))

    db.commit()
    db.refresh(game)
    return game


@router.get("/games/{game_id}/hand", response_model=List[CastleCardInstanceOut])
def get_hand(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Return the cards currently in the requesting player's hand."""
    _game_or_404(db, game_id)
    player = _confirmed_player_or_403(db, game_id, current_user.id)
    return (
        db.query(castle_models.CastleGameCardInstance)
        .options(joinedload(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.game_id == game_id,
            castle_models.CastleGameCardInstance.state == "in_hand",
            castle_models.CastleGameCardInstance.held_by_player_id == player.id,
        )
        .all()
    )


@router.get("/games/{game_id}/deck-state", response_model=List[CastleDeckStateOut])
def get_deck_state(
    game_id: int,
    db: Session = Depends(get_db),
    _: his_models.User = Depends(get_castle_user),
):
    """Return card counts per deck type and state (visible to all players)."""
    _game_or_404(db, game_id)

    rows = (
        db.query(
            castle_models.CastleGameCardInstance.deck_type,
            castle_models.CastleGameCardInstance.state,
            func.count().label("cnt"),
        )
        .filter(castle_models.CastleGameCardInstance.game_id == game_id)
        .group_by(
            castle_models.CastleGameCardInstance.deck_type,
            castle_models.CastleGameCardInstance.state,
        )
        .all()
    )

    summary: dict[str, dict] = {}
    for deck_type, state, cnt in rows:
        if deck_type not in summary:
            summary[deck_type] = {
                "deck_type": deck_type,
                "in_deck": 0, "in_hand": 0,
                "discarded": 0, "removed": 0, "in_play": 0,
            }
        if state in summary[deck_type]:
            summary[deck_type][state] = cnt

    return list(summary.values())


@router.post("/games/{game_id}/draw", response_model=CastleCardInstanceOut, status_code=201)
def draw_card(
    game_id: int,
    data: CastleDrawRequest,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game   = _game_or_404(db, game_id)
    player = _confirmed_player_or_403(db, game_id, current_user.id)

    try:
        inst = deck_engine.draw_card(
            db, game, player,
            current_user.id, current_user.display_name,
            data.deck_type,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))

    db.commit()
    db.refresh(inst)
    return inst


@router.post(
    "/games/{game_id}/cards/{instance_id}/play",
    response_model=CastleCardInstanceOut,
)
def play_card(
    game_id: int,
    instance_id: int,
    data: CastlePlayCardRequest,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game   = _game_or_404(db, game_id)
    player = _confirmed_player_or_403(db, game_id, current_user.id)

    inst = (
        db.query(castle_models.CastleGameCardInstance)
        .options(joinedload(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.id == instance_id,
            castle_models.CastleGameCardInstance.game_id == game_id,
        )
        .first()
    )
    if not inst:
        raise HTTPException(404, "Card instance not found in this game")

    try:
        deck_engine.play_card(
            db, game, player, inst,
            data.play_type,
            current_user.id, current_user.display_name,
            data.notes or "",
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))

    db.commit()
    db.refresh(inst)
    return inst


@router.post("/games/{game_id}/end-turn")
def end_turn(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game   = _game_or_404(db, game_id)
    player = _confirmed_player_or_403(db, game_id, current_user.id)

    try:
        deck_engine.end_turn(
            db, game, player,
            current_user.id, current_user.display_name,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))

    db.commit()
    db.refresh(game)
    return {
        "message": "Turn ended",
        "passed": player.passed_current_turn,
        "game_status": game.status,
        "current_turn": game.current_turn,
    }

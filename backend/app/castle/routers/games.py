from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ...database import get_db
from ... import models as his_models
from ..auth import get_castle_user
from .. import models as castle_models
from ..schemas import (
    CastleMeOut,
    CastleGameCreate,
    CastleGameOut,
    CastleActionCreate,
    CastleActionLogOut,
)

router = APIRouter(prefix="/api/castle", tags=["castle"])


@router.get("/me", response_model=CastleMeOut)
def castle_me(current_user: his_models.User = Depends(get_castle_user)):
    return {
        "id": current_user.id,
        "email": current_user.email,
        "display_name": current_user.display_name,
        "role": current_user.role,
    }


@router.post("/games", response_model=CastleGameOut, status_code=201)
def create_game(
    data: CastleGameCreate,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = castle_models.CastleGame(
        game_type_code=data.game_type_code,
        name=data.name,
        status="setup",
        created_by_id=current_user.id,
        max_turns=data.max_turns,
    )
    db.add(game)
    db.flush()

    seat = 0
    factions = data.factions or {}

    # Creator → auto-confirmed
    creator_player = castle_models.CastleGamePlayer(
        game_id=game.id,
        user_id=current_user.id,
        faction=factions.get(current_user.id),
        seat_order=seat,
        status="confirmed",
        joined_at=datetime.now(timezone.utc),
    )
    db.add(creator_player)
    seat += 1

    # Invited players
    for user_id in data.player_ids:
        if user_id == current_user.id:
            continue
        db.add(castle_models.CastleGamePlayer(
            game_id=game.id,
            user_id=user_id,
            faction=factions.get(user_id),
            seat_order=seat,
            status="invited",
        ))
        seat += 1

    # Initial game state
    db.add(castle_models.CastleGameState(
        game_id=game.id,
        current_turn=1,
    ))

    _append_log(db, game.id, current_user, "game_created", {
        "game_name": data.name,
        "game_type": data.game_type_code,
    })

    db.commit()
    db.refresh(game)
    return game


@router.get("/games", response_model=list[CastleGameOut])
def list_games(
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    return (
        db.query(castle_models.CastleGame)
        .join(
            castle_models.CastleGamePlayer,
            castle_models.CastleGamePlayer.game_id == castle_models.CastleGame.id,
        )
        .filter(castle_models.CastleGamePlayer.user_id == current_user.id)
        .order_by(castle_models.CastleGame.created_at.desc())
        .all()
    )


@router.get("/games/{game_id}", response_model=CastleGameOut)
def get_game(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    return game


@router.get("/games/{game_id}/log", response_model=list[CastleActionLogOut])
def get_game_log(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    _get_game_or_404(db, game_id)
    return (
        db.query(castle_models.CastleActionLog)
        .filter(castle_models.CastleActionLog.game_id == game_id)
        .order_by(castle_models.CastleActionLog.sequence_number)
        .all()
    )


@router.post("/games/{game_id}/actions", response_model=CastleActionLogOut, status_code=201)
def log_action(
    game_id: int,
    data: CastleActionCreate,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    if game.status not in ("setup", "active"):
        raise HTTPException(status_code=400, detail="Game is not active")

    entry = _append_log(
        db, game_id, current_user,
        data.action_type, data.action_data,
        card_instance_id=data.card_instance_id,
    )
    db.commit()
    db.refresh(entry)
    return entry


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_game_or_404(db: Session, game_id: int) -> castle_models.CastleGame:
    game = db.query(castle_models.CastleGame).filter(
        castle_models.CastleGame.id == game_id
    ).first()
    if not game:
        raise HTTPException(status_code=404, detail="Game not found")
    return game


def _append_log(
    db: Session,
    game_id: int,
    user: his_models.User,
    action_type: str,
    action_data: dict,
    card_instance_id: int | None = None,
) -> castle_models.CastleActionLog:
    """Insert one immutable log entry and flush (does not commit)."""
    last = (
        db.query(castle_models.CastleActionLog)
        .filter(castle_models.CastleActionLog.game_id == game_id)
        .order_by(castle_models.CastleActionLog.sequence_number.desc())
        .first()
    )
    seq = (last.sequence_number + 1) if last else 1

    state = (
        db.query(castle_models.CastleGameState)
        .filter(castle_models.CastleGameState.game_id == game_id)
        .first()
    )
    turn = state.current_turn if state else 1

    entry = castle_models.CastleActionLog(
        game_id=game_id,
        turn_number=turn,
        user_id=user.id,
        user_name=user.display_name,
        action_type=action_type,
        action_data=action_data or {},
        sequence_number=seq,
        card_instance_id=card_instance_id,
    )
    db.add(entry)
    db.flush()
    return entry

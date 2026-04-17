from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List

from ..database import get_db
from .. import models, schemas, auth as auth_utils
from ..models import GAME_PLAYER_COUNT
from ..audit import log_action

router = APIRouter(prefix="/api/karma", tags=["karma"])


@router.get("/pending", response_model=List[schemas.KarmaPendingGame])
def get_pending(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    my_gps = (
        db.query(models.GamePlayer)
        .join(models.Game, models.Game.id == models.GamePlayer.game_id)
        .filter(
            models.GamePlayer.user_id == current_user.id,
            models.Game.status        == models.GameStatus.completed,
            models.Game.pre_migration == False,  # noqa: E712 — skip imported historical games
        )
        .all()
    )

    pending = []
    for gp in my_gps:
        existing = db.query(models.KarmaVote).filter(
            models.KarmaVote.game_id == gp.game_id,
            models.KarmaVote.voter_id == current_user.id,
        ).first()
        if existing:
            continue

        game = db.query(models.Game).filter(models.Game.id == gp.game_id).first()
        all_gps = db.query(models.GamePlayer).filter(
            models.GamePlayer.game_id == gp.game_id,
            models.GamePlayer.user_id != current_user.id,
        ).all()

        players = []
        for other_gp in all_gps:
            user = db.query(models.User).filter(models.User.id == other_gp.user_id).first()
            if user:
                players.append(schemas.KarmaPendingPlayer(id=user.id, name=user.display_name))

        pending.append(schemas.KarmaPendingGame(
            game_id=game.id,
            completed_at=game.completed_at,
            players=players,
        ))

    return pending


@router.post("/{game_id}")
def submit_karma(
    game_id: int,
    body: schemas.KarmaFormSubmit,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    game = db.query(models.Game).filter(models.Game.id == game_id).first()
    if not game:
        raise HTTPException(status_code=404, detail="Game not found")
    if game.status != models.GameStatus.completed:
        raise HTTPException(status_code=400, detail="Game is not completed")

    my_gp = db.query(models.GamePlayer).filter(
        models.GamePlayer.game_id == game_id,
        models.GamePlayer.user_id == current_user.id,
    ).first()
    if not my_gp:
        raise HTTPException(status_code=403, detail="You were not a player in this game")

    existing = db.query(models.KarmaVote).filter(
        models.KarmaVote.game_id == game_id,
        models.KarmaVote.voter_id == current_user.id,
    ).first()
    if existing:
        raise HTTPException(status_code=400, detail="You have already submitted karma votes for this game")

    all_gps = db.query(models.GamePlayer).filter(models.GamePlayer.game_id == game_id).all()
    expected_targets = {gp.user_id for gp in all_gps if gp.user_id != current_user.id}
    submitted_targets = {v.target_id for v in body.votes}
    if expected_targets != submitted_targets:
        n_others = len(expected_targets)
        raise HTTPException(
            status_code=400,
            detail=f"Votes must cover exactly the other {n_others} players in this game",
        )

    for vote in body.votes:
        kv = models.KarmaVote(
            game_id=game_id,
            voter_id=current_user.id,
            target_id=vote.target_id,
            would_play_again=vote.would_play_again,
        )
        db.add(kv)

    db.flush()

    # Recompute karma_score for each target (includes pre-migration karma counts)
    for target_id in expected_targets:
        target_user = db.query(models.User).filter(models.User.id == target_id).first()
        if not target_user:
            continue
        all_votes = db.query(models.KarmaVote).filter(
            models.KarmaVote.target_id == target_id,
        ).all()
        yes_count   = sum(1 for v in all_votes if v.would_play_again) + (target_user.karma_yes_before or 0)
        total_count = len(all_votes) + (target_user.karma_yes_before or 0) + (target_user.karma_no_before or 0)
        if total_count > 0:
            target_user.karma_score = round(yes_count / total_count * 100, 1)

    log_action(db, current_user, f"Submitted karma votes for game #{game_id}", "game", game_id)
    db.commit()
    return {"message": "Karma votes submitted successfully"}

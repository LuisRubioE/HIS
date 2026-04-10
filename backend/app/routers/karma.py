from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List

from ..database import get_db
from .. import models, schemas, auth as auth_utils

router = APIRouter(prefix="/api/karma", tags=["karma"])


@router.get("/pending", response_model=List[schemas.KarmaPendingGame])
def get_pending(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    """Return completed games the current user played where they haven't yet submitted karma votes."""
    # Find all game_players rows for the current user in completed games
    my_gps = (
        db.query(models.GamePlayer)
        .join(models.Game, models.Game.id == models.GamePlayer.game_id)
        .filter(
            models.GamePlayer.user_id == current_user.id,
            models.Game.status == models.GameStatus.completed,
        )
        .all()
    )

    pending = []
    for gp in my_gps:
        # Check if user already submitted votes for this game
        existing = db.query(models.KarmaVote).filter(
            models.KarmaVote.game_id == gp.game_id,
            models.KarmaVote.voter_id == current_user.id,
        ).first()
        if existing:
            continue  # Already voted for this game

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
    """Submit karma votes for the 5 other players in a completed game."""
    game = db.query(models.Game).filter(models.Game.id == game_id).first()
    if not game:
        raise HTTPException(status_code=404, detail="Game not found")
    if game.status != models.GameStatus.completed:
        raise HTTPException(status_code=400, detail="Game is not completed")

    # Verify the current user was in this game
    my_gp = db.query(models.GamePlayer).filter(
        models.GamePlayer.game_id == game_id,
        models.GamePlayer.user_id == current_user.id,
    ).first()
    if not my_gp:
        raise HTTPException(status_code=403, detail="You were not a player in this game")

    # Check not already voted
    existing = db.query(models.KarmaVote).filter(
        models.KarmaVote.game_id == game_id,
        models.KarmaVote.voter_id == current_user.id,
    ).first()
    if existing:
        raise HTTPException(status_code=400, detail="You have already submitted karma votes for this game")

    # Validate targets — must be exactly the other 5 players
    all_gps = db.query(models.GamePlayer).filter(models.GamePlayer.game_id == game_id).all()
    expected_targets = {gp.user_id for gp in all_gps if gp.user_id != current_user.id}
    submitted_targets = {v.target_id for v in body.votes}
    if expected_targets != submitted_targets:
        raise HTTPException(
            status_code=400,
            detail="Votes must cover exactly the other 5 players in this game",
        )

    # Save votes
    for vote in body.votes:
        kv = models.KarmaVote(
            game_id=game_id,
            voter_id=current_user.id,
            target_id=vote.target_id,
            would_play_again=vote.would_play_again,
        )
        db.add(kv)

    db.flush()

    # Recompute karma_score for each target
    for target_id in expected_targets:
        all_votes = db.query(models.KarmaVote).filter(
            models.KarmaVote.target_id == target_id,
        ).all()
        if all_votes:
            yes_count = sum(1 for v in all_votes if v.would_play_again)
            score = round(yes_count / len(all_votes) * 100, 1)
            target_user = db.query(models.User).filter(models.User.id == target_id).first()
            if target_user:
                target_user.karma_score = score

    db.commit()
    return {"message": "Karma votes submitted successfully"}

import os

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import case, func as sa_func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from typing import List

from ..database import get_db
from .. import models, schemas, auth as auth_utils
from ..audit import log_action
from .games import _player_intervals, _intervals_from, _coexist

router = APIRouter(prefix="/api/karma", tags=["karma"])

_IS_PRODUCTION = os.getenv("ENVIRONMENT", "development").lower() == "production"


@router.get("/debug")
def debug_karma(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    """Admin-only: explain why each completed game is or isn't in pending karma."""
    if _IS_PRODUCTION:
        raise HTTPException(status_code=404, detail="Not found")
    if current_user.role not in ("admin", "moderator"):
        raise HTTPException(status_code=403, detail="Admin only")

    my_gps = (
        db.query(models.GamePlayer)
        .join(models.Game, models.Game.id == models.GamePlayer.game_id)
        .filter(models.GamePlayer.user_id == current_user.id)
        .all()
    )

    result = []
    for gp in my_gps:
        game = db.query(models.Game).filter(models.Game.id == gp.game_id).first()
        if not game:
            continue
        voted = db.query(models.KarmaVote).filter(
            models.KarmaVote.game_id  == gp.game_id,
            models.KarmaVote.voter_id == current_user.id,
        ).first()
        intervals = _player_intervals(gp.game_id, db)
        my_interval = intervals.get(current_user.id)
        result.append({
            "game_id":        game.id,
            "status":         game.status.value if game.status else None,
            "pre_migration":  game.pre_migration,
            "karma_eligible": game.karma_eligible,
            "already_voted":  voted is not None,
            "has_interval":   my_interval is not None,
            "in_pending":     (
                game.status == models.GameStatus.completed
                and game.karma_eligible == True  # noqa: E712
                and voted is None
                and my_interval is not None
            ),
        })

    result.sort(key=lambda r: r["game_id"], reverse=True)
    return result


@router.get("/pending", response_model=List[schemas.KarmaPendingGame])
def get_pending(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    # Only finishers (current game_players) can vote. This used to run ~9
    # queries per completed game of the caller (a KarmaVote probe, a Game
    # fetch, _player_intervals' two queries and one User per co-player) —
    # ~1000+ round-trips for a veteran, on an endpoint the nav badge polls.
    # Batched: five fixed queries, same per-game interval/coexistence logic.
    my_game_ids = [
        gid for (gid,) in (
            db.query(models.GamePlayer.game_id)
            .join(models.Game, models.Game.id == models.GamePlayer.game_id)
            .filter(
                models.GamePlayer.user_id  == current_user.id,
                models.Game.status         == models.GameStatus.completed,
                models.Game.karma_eligible == True,  # noqa: E712
            )
            .all()
        )
    ]
    if not my_game_ids:
        return []

    voted_ids = {
        gid for (gid,) in db.query(models.KarmaVote.game_id).filter(
            models.KarmaVote.voter_id == current_user.id,
            models.KarmaVote.game_id.in_(my_game_ids),
        ).all()
    }
    todo_ids = [gid for gid in my_game_ids if gid not in voted_ids]
    if not todo_ids:
        return []

    games_by_id = {
        g.id: g for g in db.query(models.Game).filter(models.Game.id.in_(todo_ids)).all()
    }
    uids_by_game: dict = {}
    for gid, uid in db.query(models.GamePlayer.game_id, models.GamePlayer.user_id).filter(
        models.GamePlayer.game_id.in_(todo_ids)
    ).all():
        uids_by_game.setdefault(gid, []).append(uid)
    subs_by_game: dict = {}
    for s in (
        db.query(models.GameSubstitution)
        .filter(models.GameSubstitution.game_id.in_(todo_ids))
        .order_by(models.GameSubstitution.game_id, models.GameSubstitution.seq)
        .all()
    ):
        subs_by_game.setdefault(s.game_id, []).append(s)

    prelim = []
    needed_uids: set = set()
    for gid in todo_ids:
        game = games_by_id.get(gid)
        if game is None:
            continue
        intervals = _intervals_from(uids_by_game.get(gid, []), subs_by_game.get(gid, []))
        my_interval = intervals.get(current_user.id)
        if my_interval is None:
            continue
        co_uids = [
            uid for uid, interval in intervals.items()
            if uid != current_user.id and _coexist(my_interval, interval)
        ]
        needed_uids.update(co_uids)
        prelim.append((game, co_uids))

    users_by_id = {
        u.id: u for u in db.query(models.User).filter(models.User.id.in_(needed_uids)).all()
    } if needed_uids else {}

    pending = []
    for game, co_uids in prelim:
        players = [
            schemas.KarmaPendingPlayer(id=u.id, name=u.display_name)
            for u in (users_by_id.get(uid) for uid in co_uids)
            if u
        ]
        pending.append(schemas.KarmaPendingGame(
            game_id=game.id,
            external_id=game.external_id,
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

    # Must be a finisher (still in game_players at completion)
    my_gp = db.query(models.GamePlayer).filter(
        models.GamePlayer.game_id == game_id,
        models.GamePlayer.user_id == current_user.id,
    ).first()
    if not my_gp:
        raise HTTPException(status_code=403, detail="You were not a finisher in this game")

    existing = db.query(models.KarmaVote).filter(
        models.KarmaVote.game_id  == game_id,
        models.KarmaVote.voter_id == current_user.id,
    ).first()
    if existing:
        raise HTTPException(status_code=400, detail="You have already submitted karma votes for this game")

    intervals = _player_intervals(game_id, db)
    my_interval = intervals.get(current_user.id)
    if my_interval is None:
        raise HTTPException(status_code=403, detail="You were not a player in this game")

    expected_targets = {
        uid for uid, interval in intervals.items()
        if uid != current_user.id and _coexist(my_interval, interval)
    }
    submitted_targets = {v.target_id for v in body.votes}
    if expected_targets != submitted_targets:
        raise HTTPException(
            status_code=400,
            detail=f"Votes must cover exactly the {len(expected_targets)} players you co-existed with in this game",
        )

    for vote in body.votes:
        db.add(models.KarmaVote(
            game_id=game_id,
            voter_id=current_user.id,
            target_id=vote.target_id,
            would_play_again=vote.would_play_again,
        ))

    try:
        db.flush()
    except IntegrityError:
        # Concurrent double-submit: the (game_id, voter_id, target_id) unique
        # constraint rejected the duplicate. Treat as already-voted.
        db.rollback()
        raise HTTPException(status_code=400, detail="You have already submitted karma votes for this game")

    for target_id in expected_targets:
        target_user = db.query(models.User).filter(models.User.id == target_id).first()
        if not target_user:
            continue
        # Aggregate in SQL — vote history grows forever, so never materialize
        # every KarmaVote row just to count yes/total.
        vote_total, vote_yes = (
            db.query(
                sa_func.count(models.KarmaVote.id),
                sa_func.coalesce(
                    sa_func.sum(case((models.KarmaVote.would_play_again.is_(True), 1), else_=0)), 0
                ),
            )
            .filter(models.KarmaVote.target_id == target_id)
            .one()
        )
        yes_count   = vote_yes + (target_user.karma_yes_before or 0)
        total_count = vote_total + (target_user.karma_yes_before or 0) + (target_user.karma_no_before or 0)
        if total_count > 0:
            target_user.karma_score = round(yes_count / total_count * 100, 1)

    log_action(db, current_user, f"Submitted karma votes for game #{game_id}", "game", game_id)
    db.commit()
    return {"message": "Karma votes submitted successfully"}

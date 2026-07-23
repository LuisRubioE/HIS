import re
import time
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session, selectinload, joinedload
from sqlalchemy import desc
from typing import Any, List

from ..database import get_db
from .. import models
from ..models import GAME_ELO_ATTR


router = APIRouter(prefix="/api/activity", tags=["activity"])


# Action-string patterns emitted by log_action() in the game routers.
# We only surface the "interesting to the community" ones.
_CREATED_GAME_RE   = re.compile(r"^Created game\s")
_LOBBY_STARTED_RE  = re.compile(r"^Lobby table .* started —")
_REPORTED_RE       = re.compile(r"^Reported result for game\s")


_ELO_COL = {
    "his": models.User.elo_rating,
    "vq":  models.User.elo_rating_vq,
    "tm":  models.User.elo_rating_tm,
}
_PLAYED_COL = {
    "his": models.User.games_played,
    "vq":  models.User.games_played_vq,
    "tm":  models.User.games_played_tm,
}


# In-memory response cache. Single-worker Uvicorn deployment, so a plain dict
# is fine — no cross-process invalidation needed. TTL keeps it fresh enough
# for the home page without hammering the DB on every anonymous hit.
_CACHE: dict[int, tuple[float, list[dict[str, Any]]]] = {}
_CACHE_TTL_SEC = 60.0


def _rating_and_rank(db: Session, user: "models.User", game_type: str) -> tuple[int | None, int | None]:
    """Current rating for game_type + live rank (active + games_played>0 pool)."""
    if user is None:
        return None, None
    attr = GAME_ELO_ATTR.get(game_type, "elo_rating")
    rating = getattr(user, attr, None)
    if rating is None:
        return None, None
    played_col = _PLAYED_COL.get(game_type, models.User.games_played)
    elo_col    = _ELO_COL.get(game_type, models.User.elo_rating)
    ahead = (
        db.query(models.User)
        .filter(models.User.is_active.is_(True), played_col > 0, elo_col > rating)
        .count()
    )
    return int(round(rating)), ahead + 1


def _build_recent(db: Session, limit: int) -> list[dict[str, Any]]:
    per_source = max(limit * 4, 20)
    items: list[dict[str, Any]] = []

    # ─── Game events from the audit log ──────────────────────────────────
    # We only need the newest `limit` unique games per event type, so scan
    # audit rows lazily and stop early once we hit that budget.
    seen_game_started: dict[int, dict[str, Any]] = {}
    seen_game_reported: dict[int, dict[str, Any]] = {}

    game_events = (
        db.query(models.AuditLog)
        .filter(models.AuditLog.entity_type == "game")
        .order_by(desc(models.AuditLog.created_at))
        .limit(per_source * 3)
        .all()
    )
    for ev in game_events:
        if len(seen_game_started) >= limit and len(seen_game_reported) >= limit:
            break
        gid = ev.entity_id
        if gid is None:
            continue
        started = _CREATED_GAME_RE.match(ev.action or "") or _LOBBY_STARTED_RE.match(ev.action or "")
        reported = _REPORTED_RE.match(ev.action or "")
        if not started and not reported:
            continue
        at_iso = ev.created_at.isoformat() if ev.created_at else None
        if started and gid not in seen_game_started and len(seen_game_started) < limit:
            seen_game_started[gid] = {"at": at_iso, "type": "game_started"}
        elif reported and gid not in seen_game_reported and len(seen_game_reported) < limit:
            seen_game_reported[gid] = {"at": at_iso, "type": "game_completed"}

    # Batch-fetch every game we referenced above (plus the winner's user)
    # in a single query — avoids the N+1 that used to happen per event.
    needed_ids = list(seen_game_started.keys() | seen_game_reported.keys())
    games_by_id: dict[int, models.Game] = {}
    if needed_ids:
        rows = (
            db.query(models.Game)
            .options(selectinload(models.Game.players).joinedload(models.GamePlayer.user))
            .filter(models.Game.id.in_(needed_ids))
            .all()
        )
        games_by_id = {g.id: g for g in rows}

    for gid, meta in seen_game_started.items():
        g = games_by_id.get(gid)
        if not g:
            continue
        items.append({
            **meta,
            "entity_type": "game",
            "entity_id": gid,
            "game_type": g.game_type,
            "label": g.external_id or f"#{gid}",
        })

    for gid, meta in seen_game_reported.items():
        g = games_by_id.get(gid)
        if not g:
            continue
        winner_name = winner_country = None
        winner_rating = winner_rank = None
        for p in g.players:
            if p.final_position == 1:
                if p.user:
                    winner_name = p.user.display_name
                    winner_country = p.user.country
                    winner_rating, winner_rank = _rating_and_rank(db, p.user, g.game_type)
                break
        items.append({
            **meta,
            "entity_type": "game",
            "entity_id": gid,
            "game_type": g.game_type,
            "label": g.external_id or f"#{gid}",
            "winning_faction": g.winning_faction,
            "winner_name": winner_name,
            "winner_country": winner_country,
            "winner_rating": winner_rating,
            "winner_rank": winner_rank,
        })

    # ─── Tournament events from the tournaments table ────────────────────
    started_tourns = (
        db.query(models.Tournament)
        .filter(models.Tournament.started_at.isnot(None))
        .order_by(desc(models.Tournament.started_at))
        .limit(limit)
        .all()
    )
    ended_tourns = (
        db.query(models.Tournament)
        .filter(
            models.Tournament.status == models.TournamentStatus.completed,
            models.Tournament.ended_at.isnot(None),
        )
        .order_by(desc(models.Tournament.ended_at))
        .limit(limit)
        .all()
    )
    for t in started_tourns:
        items.append({
            "type": "tournament_started",
            "at": t.started_at.isoformat() if t.started_at else None,
            "entity_type": "tournament",
            "entity_id": t.id,
            "game_type": t.game_type,
            "label": t.name,
            "code": t.code,
        })
    for t in ended_tourns:
        items.append({
            "type": "tournament_ended",
            "at": t.ended_at.isoformat() if t.ended_at else None,
            "entity_type": "tournament",
            "entity_id": t.id,
            "game_type": t.game_type,
            "label": t.name,
            "code": t.code,
        })

    # ─── Achievement awards ─────────────────────────────────────────────
    # Sorted by the date the achievement was ACTUALLY earned, not by when the
    # award row was added to the DB. Awards with no awarded_date are skipped
    # — retroactive imports without a real earned date shouldn't spam "recent".
    recent_awards = (
        db.query(models.UserAchievement)
        .options(joinedload(models.UserAchievement.achievement))
        .filter(models.UserAchievement.awarded_date.isnot(None))
        .order_by(desc(models.UserAchievement.awarded_date))
        .limit(limit)
        .all()
    )
    award_users: dict[int, models.User] = {}
    if recent_awards:
        uids = {aw.user_id for aw in recent_awards}
        for u in db.query(models.User).filter(models.User.id.in_(uids)).all():
            award_users[u.id] = u
    for aw in recent_awards:
        u = award_users.get(aw.user_id)
        a = aw.achievement
        if not u or not a:
            continue
        items.append({
            "type": "achievement_earned",
            # Anchor to midnight UTC of the awarded day — mixes cleanly with
            # the datetime-typed `at` from the other sources.
            "at": f"{aw.awarded_date.isoformat()}T00:00:00+00:00",
            "entity_type": "achievement",
            "entity_id": a.id,
            "game_type": a.game_type,
            "label": a.name,
            "code": a.code,
            "user_id": u.id,
            "user_name": u.display_name,
            "user_country": u.country,
            "game_id": aw.game_id,
        })

    # ─── Fallback: no audit-log game entries at all (fresh DB). Pull the
    # newest games directly, eager-loading winners so we stay a single query.
    if not any(i["entity_type"] == "game" for i in items):
        recent_games = (
            db.query(models.Game)
            .options(selectinload(models.Game.players).joinedload(models.GamePlayer.user))
            .filter(models.Game.created_at.isnot(None))
            .order_by(desc(models.Game.created_at))
            .limit(limit * 2)
            .all()
        )
        for g in recent_games:
            if g.status == models.GameStatus.completed and g.completed_at:
                winner_name = winner_country = None
                winner_rating = winner_rank = None
                for p in g.players:
                    if p.final_position == 1:
                        if p.user:
                            winner_name = p.user.display_name
                            winner_country = p.user.country
                            winner_rating, winner_rank = _rating_and_rank(db, p.user, g.game_type)
                        break
                items.append({
                    "type": "game_completed",
                    "at": g.completed_at.isoformat(),
                    "entity_type": "game",
                    "entity_id": g.id,
                    "game_type": g.game_type,
                    "label": g.external_id or f"#{g.id}",
                    "winning_faction": g.winning_faction,
                    "winner_name": winner_name,
                    "winner_country": winner_country,
                    "winner_rating": winner_rating,
                    "winner_rank": winner_rank,
                })
            else:
                items.append({
                    "type": "game_started",
                    "at": g.created_at.isoformat(),
                    "entity_type": "game",
                    "entity_id": g.id,
                    "game_type": g.game_type,
                    "label": g.external_id or f"#{g.id}",
                })

    items = [i for i in items if i.get("at")]
    items.sort(key=lambda x: x["at"], reverse=True)
    return items[:limit]


@router.get("/recent")
def recent_activity(
    limit: int = Query(3, ge=1, le=20),
    db: Session = Depends(get_db),
) -> List[dict[str, Any]]:
    """Public: latest N activities across games and tournaments, newest first.

    Cached in-process for 60s so anonymous home-page hits don't repeatedly
    scan the audit log / rank-count for the same output.
    """
    now = time.monotonic()
    cached = _CACHE.get(limit)
    if cached and now - cached[0] < _CACHE_TTL_SEC:
        return cached[1]
    out = _build_recent(db, limit)
    _CACHE[limit] = (now, out)
    return out

import re
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import desc
from typing import Any, List

from ..database import get_db
from .. import models
from ..models import GAME_ELO_ATTR


def _rating_and_rank(db: Session, user: "models.User", game_type: str) -> tuple[float | None, int | None]:
    """Return the user's current rating for game_type and their live rank.
    Rank counts active users with >0 games played in that game type who
    outrate the target — same convention as the ranking endpoint."""
    if user is None:
        return None, None
    attr = GAME_ELO_ATTR.get(game_type, "elo_rating")
    rating = getattr(user, attr, None)
    if rating is None:
        return None, None
    played_col = {
        "his": models.User.games_played,
        "vq":  models.User.games_played_vq,
        "tm":  models.User.games_played_tm,
    }.get(game_type, models.User.games_played)
    elo_col = {
        "his": models.User.elo_rating,
        "vq":  models.User.elo_rating_vq,
        "tm":  models.User.elo_rating_tm,
    }.get(game_type, models.User.elo_rating)
    ahead = (
        db.query(models.User)
        .filter(models.User.is_active.is_(True), played_col > 0, elo_col > rating)
        .count()
    )
    return int(round(rating)), ahead + 1

router = APIRouter(prefix="/api/activity", tags=["activity"])


# Action-string patterns emitted by log_action() in the game routers.
# We only surface the "interesting to the community" ones.
_CREATED_GAME_RE   = re.compile(r"^Created game\s")
_LOBBY_STARTED_RE  = re.compile(r"^Lobby table .* started —")
_REPORTED_RE       = re.compile(r"^Reported result for game\s")


@router.get("/recent")
def recent_activity(
    limit: int = Query(3, ge=1, le=20),
    db: Session = Depends(get_db),
) -> List[dict[str, Any]]:
    """Public: latest N activities across games and tournaments, newest first.

    Sources:
      - AuditLog (entity_type="game") for game_started / game_completed
        events. The log has friendly action strings and always survives even
        if the game itself is later edited or deleted.
      - Tournament table for tournament_started / tournament_ended events
        (tournaments aren't audit-logged).

    The endpoint is intentionally retroactive — it takes the newest N no matter
    how old they are, so the home page always has something to show.
    """
    per_source = max(limit * 4, 20)

    items: list[dict[str, Any]] = []

    # ─── Game events from the audit log ────────────────────────────────
    game_events = (
        db.query(models.AuditLog)
        .filter(models.AuditLog.entity_type == "game")
        .order_by(desc(models.AuditLog.created_at))
        .limit(per_source * 3)   # some are edits/reopens/deletes we filter out
        .all()
    )

    seen_game_started: set[int] = set()
    seen_game_reported: set[int] = set()

    for ev in game_events:
        gid = ev.entity_id
        if gid is None:
            continue
        started = _CREATED_GAME_RE.match(ev.action or "") or _LOBBY_STARTED_RE.match(ev.action or "")
        reported = _REPORTED_RE.match(ev.action or "")
        if not started and not reported:
            continue

        # Dedupe by game — an "edited result" would also match _REPORTED_RE
        # if we were less strict; keep the newest matching row per game.
        if started and gid in seen_game_started:
            continue
        if reported and gid in seen_game_reported:
            continue

        game = db.query(models.Game).filter(models.Game.id == gid).first()
        if not game:
            continue   # game was deleted after the log entry

        base = {
            "at": ev.created_at.isoformat() if ev.created_at else None,
            "entity_type": "game",
            "entity_id": gid,
            "game_type": game.game_type,
            "label": game.external_id or f"#{gid}",
        }
        if started:
            seen_game_started.add(gid)
            items.append({**base, "type": "game_started"})
        else:
            seen_game_reported.add(gid)
            winner_name = None
            winner_country = None
            winner_rating = None
            winner_rank = None
            for p in game.players:
                if p.final_position == 1:
                    if p.user:
                        winner_name = p.user.display_name
                        winner_country = p.user.country
                        winner_rating, winner_rank = _rating_and_rank(db, p.user, game.game_type)
                    break
            items.append({
                **base,
                "type": "game_completed",
                "winning_faction": game.winning_faction,
                "winner_name": winner_name,
                "winner_country": winner_country,
                "winner_rating": winner_rating,
                "winner_rank": winner_rank,
            })

    # ─── Tournament events from the tournaments table ──────────────────
    started_tourns = (
        db.query(models.Tournament)
        .filter(models.Tournament.started_at.isnot(None))
        .order_by(desc(models.Tournament.started_at))
        .limit(per_source)
        .all()
    )
    ended_tourns = (
        db.query(models.Tournament)
        .filter(
            models.Tournament.status == models.TournamentStatus.completed,
            models.Tournament.ended_at.isnot(None),
        )
        .order_by(desc(models.Tournament.ended_at))
        .limit(per_source)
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

    # ─── Fallback: if the audit log turned up nothing, fall back to the
    # games table directly — old games imported before audit logging still
    # deserve a spot on the home page.
    if not any(i["entity_type"] == "game" for i in items):
        recent_games = (
            db.query(models.Game)
            .filter(models.Game.created_at.isnot(None))
            .order_by(desc(models.Game.created_at))
            .limit(per_source)
            .all()
        )
        for g in recent_games:
            # Prefer the completed_at moment when there is one
            if g.status == models.GameStatus.completed and g.completed_at:
                winner_name = None
                winner_country = None
                winner_rating = None
                winner_rank = None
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

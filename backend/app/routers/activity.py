from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import desc
from typing import Any, List

from ..database import get_db
from .. import models

router = APIRouter(prefix="/api/activity", tags=["activity"])


@router.get("/recent")
def recent_activity(
    limit: int = Query(3, ge=1, le=20),
    db: Session = Depends(get_db),
) -> List[dict[str, Any]]:
    """Public: latest N activities across games and tournaments, newest first.

    Types produced:
      - game_started      (Game.created_at)
      - game_completed    (Game.completed_at) — winner + faction
      - tournament_started (Tournament.started_at)
      - tournament_ended   (Tournament.ended_at)
    """
    # Pull ~limit of each source, then merge and slice. That gives us plenty of
    # headroom without loading the whole table.
    per_source = max(limit, 10)

    started_games = (
        db.query(models.Game)
        .filter(models.Game.created_at.isnot(None))
        .order_by(desc(models.Game.created_at))
        .limit(per_source)
        .all()
    )
    completed_games = (
        db.query(models.Game)
        .filter(
            models.Game.status == models.GameStatus.completed,
            models.Game.completed_at.isnot(None),
        )
        .order_by(desc(models.Game.completed_at))
        .limit(per_source)
        .all()
    )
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

    items: list[dict[str, Any]] = []

    for g in started_games:
        items.append({
            "type": "game_started",
            "at": g.created_at.isoformat() if g.created_at else None,
            "entity_type": "game",
            "entity_id": g.id,
            "game_type": g.game_type,
            "label": g.external_id or f"#{g.id}",
        })

    for g in completed_games:
        winner_name = None
        for p in g.players:
            if p.final_position == 1:
                winner_name = p.name
                break
        items.append({
            "type": "game_completed",
            "at": g.completed_at.isoformat() if g.completed_at else None,
            "entity_type": "game",
            "entity_id": g.id,
            "game_type": g.game_type,
            "label": g.external_id or f"#{g.id}",
            "winning_faction": g.winning_faction,
            "winner_name": winner_name,
        })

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

    items = [i for i in items if i["at"]]
    items.sort(key=lambda x: x["at"], reverse=True)
    return items[:limit]

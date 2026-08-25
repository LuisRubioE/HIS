from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import Any

from ..database import get_db
from .. import models
from ..models import GAME_FACTIONS, GAME_ELO_ATTR

router = APIRouter(prefix="/api/stats", tags=["stats"])

_VALID_GAME_TYPES = {"his", "vq", "tm"}


@router.get("/{game_type}")
def get_stats(
    game_type: str,
    skilled: bool = Query(False, description="Only count games where every player's current rating exceeds min_rating"),
    min_rating: float = Query(5000.0),
    db: Session = Depends(get_db),
) -> Any:
    if game_type not in _VALID_GAME_TYPES:
        raise HTTPException(status_code=400, detail="Invalid game type")

    # Only three columns feed the aggregation, so fetch tuples instead of
    # materializing every completed Game (notes text included) as ORM objects.
    _completed_filter = (
        models.Game.status == models.GameStatus.completed,
        models.Game.game_type == game_type,
        models.Game.winning_faction.isnot(None),
    )
    games = db.query(
        models.Game.id,
        models.Game.winning_faction,
        models.Game.victory_type,
        models.Game.turn_ended,
    ).filter(*_completed_filter).all()

    if skilled:
        # "Skilled table" = every player's CURRENT rating (not their rating at
        # the time the game was played) is above the threshold. One tuple
        # query fetches every (game_id, rating) pair instead of eager-loading
        # the full players+users object graph.
        elo_attr = GAME_ELO_ATTR.get(game_type, "elo_rating")
        elo_col = getattr(models.User, elo_attr)
        ratings_by_game: dict[int, list] = {}
        for gid, rating in (
            db.query(models.GamePlayer.game_id, elo_col)
            .join(models.User, models.GamePlayer.user_id == models.User.id)
            .join(models.Game, models.GamePlayer.game_id == models.Game.id)
            .filter(*_completed_filter)
            .all()
        ):
            ratings_by_game.setdefault(gid, []).append(rating)
        games = [
            g for g in games
            if ratings_by_game.get(g.id) and all(
                (r if r is not None else 5000.0) > min_rating
                for r in ratings_by_game[g.id]
            )
        ]

    total = len(games)
    if total == 0:
        return {
            "game_type": game_type,
            "total_games": 0,
            "faction_stats": [],
            "victory_type_stats": [],
            "turn_stats": [],
            "faction_by_victory": {},
            "faction_by_turn": {},
        }

    factions = GAME_FACTIONS.get(game_type, [])

    # ── Faction win counts ────────────────────────────────────────────────────
    faction_wins: dict[str, int] = {f: 0 for f in factions}
    victory_type_counts: dict[str, int] = {}
    turn_counts: dict[int, int] = {}
    faction_by_victory: dict[str, dict[str, int]] = {f: {} for f in factions}
    faction_by_turn: dict[str, dict[int, int]] = {f: {} for f in factions}

    for g in games:
        wf = g.winning_faction
        if wf in faction_wins:
            faction_wins[wf] = faction_wins.get(wf, 0) + 1

        vt = g.victory_type or "unknown"
        victory_type_counts[vt] = victory_type_counts.get(vt, 0) + 1

        te = g.turn_ended
        if te:
            turn_counts[te] = turn_counts.get(te, 0) + 1

        if wf in faction_by_victory:
            faction_by_victory[wf][vt] = faction_by_victory[wf].get(vt, 0) + 1

        if wf in faction_by_turn and te:
            faction_by_turn[wf][te] = faction_by_turn[wf].get(te, 0) + 1

    faction_stats = [
        {
            "faction": f,
            "wins": faction_wins.get(f, 0),
            "total": total,
            "win_pct": round(faction_wins.get(f, 0) / total * 100, 1),
        }
        for f in factions
    ]

    victory_type_stats = sorted(
        [
            {"type": vt, "count": cnt, "pct": round(cnt / total * 100, 1)}
            for vt, cnt in victory_type_counts.items()
        ],
        key=lambda x: -x["count"],
    )

    turn_stats = sorted(
        [
            {"turn": t, "count": cnt, "pct": round(cnt / total * 100, 1)}
            for t, cnt in turn_counts.items()
        ],
        key=lambda x: x["turn"],
    )

    # Average turn per faction
    faction_avg_turn: dict[str, float | None] = {}
    for f in factions:
        turns = list(faction_by_turn[f].keys())
        counts = list(faction_by_turn[f].values())
        if turns:
            weighted = sum(t * c for t, c in zip(turns, counts))
            total_wins = sum(counts)
            faction_avg_turn[f] = round(weighted / total_wins, 1) if total_wins else None
        else:
            faction_avg_turn[f] = None

    faction_by_turn_out = {
        f: {
            "avg_turn": faction_avg_turn[f],
            "distribution": {str(t): c for t, c in sorted(faction_by_turn[f].items())},
        }
        for f in factions
    }
    faction_by_victory_out = {
        f: {vt: c for vt, c in faction_by_victory[f].items()}
        for f in factions
    }

    return {
        "game_type": game_type,
        "total_games": total,
        "faction_stats": faction_stats,
        "victory_type_stats": victory_type_stats,
        "turn_stats": turn_stats,
        "faction_by_victory": faction_by_victory_out,
        "faction_by_turn": faction_by_turn_out,
        "faction_avg_turn": faction_avg_turn,
    }

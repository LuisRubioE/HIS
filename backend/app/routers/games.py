from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from datetime import datetime, timezone
from typing import List

from ..database import get_db
from .. import models, schemas, auth as auth_utils

router = APIRouter(prefix="/api/games", tags=["games"])


def _elo_update(rating_a: float, rating_b: float, score_a: float, k: float = 32) -> tuple[float, float]:
    expected_a = 1 / (1 + 10 ** ((rating_b - rating_a) / 400))
    new_a = rating_a + k * (score_a - expected_a)
    new_b = rating_b + k * ((1 - score_a) - (1 - expected_a))
    return round(new_a, 2), round(new_b, 2)


def _compute_elo_multiplay(players: List[models.GamePlayer], winner_user_id: int):
    ratings = {gp.user_id: gp.elo_before for gp in players}
    avg_others = {
        uid: sum(r for oid, r in ratings.items() if oid != uid) / (len(ratings) - 1)
        for uid, r in ratings.items()
    }
    new_ratings = {}
    for gp in players:
        score = 1.0 if gp.user_id == winner_user_id else 0.0
        new_r, _ = _elo_update(ratings[gp.user_id], avg_others[gp.user_id], score)
        new_ratings[gp.user_id] = new_r
    return new_ratings


def _game_out(game: models.Game, db: Session) -> schemas.GameOut:
    game_players = db.query(models.GamePlayer).filter(models.GamePlayer.game_id == game.id).all()
    # Sort by final_position (completed games) or faction order (in-progress)
    game_players_sorted = sorted(game_players, key=lambda gp: (gp.final_position or 99, gp.id))
    players_out = []
    for gp in game_players_sorted:
        user = db.query(models.User).filter(models.User.id == gp.user_id).first()
        players_out.append(schemas.GamePlayerOut(
            user_id=gp.user_id,
            name=user.display_name if user else "?",
            faction=gp.faction,
            final_position=gp.final_position,
            victory_points=gp.victory_points,
            elo_before=gp.elo_before,
            elo_after=gp.elo_after,
        ))

    tournament_name = None
    if game.tournament_id:
        t = db.query(models.Tournament).filter(models.Tournament.id == game.tournament_id).first()
        tournament_name = t.name if t else None

    return schemas.GameOut(
        id=game.id,
        created_by_id=game.created_by_id,
        status=game.status,
        winning_faction=game.winning_faction,
        turn_ended=game.turn_ended,
        victory_type=game.victory_type,
        notes=game.notes,
        tournament_id=game.tournament_id,
        tournament_name=tournament_name,
        created_at=game.created_at,
        completed_at=game.completed_at,
        players=players_out,
    )


@router.post("/", response_model=schemas.GameOut, status_code=201)
def create_game(
    data: schemas.GameCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    for p in data.players:
        if not db.query(models.User).filter(models.User.id == p.user_id, models.User.is_active == True).first():
            raise HTTPException(status_code=404, detail=f"Player {p.user_id} not found")

    if data.tournament_id:
        t = db.query(models.Tournament).filter(models.Tournament.id == data.tournament_id).first()
        if not t:
            raise HTTPException(status_code=404, detail="Tournament not found")
        if t.status != models.TournamentStatus.in_progress:
            raise HTTPException(status_code=400, detail="Tournament is not currently active")

    game = models.Game(
        created_by_id=current_user.id,
        status=models.GameStatus.in_progress,
        tournament_id=data.tournament_id,
        notes=data.notes,
    )
    db.add(game)
    db.flush()

    for p in data.players:
        user = db.query(models.User).filter(models.User.id == p.user_id).first()
        gp = models.GamePlayer(
            game_id=game.id,
            user_id=p.user_id,
            faction=p.faction,
            elo_before=user.elo_rating,
        )
        db.add(gp)

    db.commit()
    db.refresh(game)
    return _game_out(game, db)


@router.post("/{game_id}/result", response_model=schemas.GameOut)
def report_result(
    game_id: int,
    result: schemas.GameResult,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    game = db.query(models.Game).filter(models.Game.id == game_id).first()
    if not game:
        raise HTTPException(status_code=404, detail="Game not found")
    if game.status != models.GameStatus.in_progress:
        raise HTTPException(status_code=400, detail="Game is not in progress")

    game_players = db.query(models.GamePlayer).filter(models.GamePlayer.game_id == game_id).all()

    # Validate all 6 game players are covered by the result
    gp_ids = {gp.user_id for gp in game_players}
    res_ids = {r.user_id for r in result.player_results}
    if gp_ids != res_ids:
        raise HTTPException(status_code=400, detail="Result must include all 6 players of this game")

    result_map = {r.user_id: r for r in result.player_results}

    # Winner = position 1
    winner_result = next(r for r in result.player_results if r.final_position == 1)
    winner_gp = next(gp for gp in game_players if gp.user_id == winner_result.user_id)

    # Apply per-player results
    for gp in game_players:
        r = result_map[gp.user_id]
        gp.final_position = r.final_position
        gp.victory_points = r.victory_points

    # ELO update (winner vs average of opponents)
    new_ratings = _compute_elo_multiplay(game_players, winner_result.user_id)
    for gp in game_players:
        gp.elo_after = new_ratings[gp.user_id]
        user = db.query(models.User).filter(models.User.id == gp.user_id).first()
        user.elo_rating = new_ratings[gp.user_id]
        user.games_played += 1
        if gp.user_id == winner_result.user_id:
            user.games_won += 1

    game.status = models.GameStatus.completed
    game.winning_faction = winner_gp.faction
    game.turn_ended = result.turn_ended
    game.victory_type = result.victory_type.value
    game.completed_at = datetime.now(timezone.utc)
    if result.notes:
        game.notes = result.notes

    db.commit()
    db.refresh(game)
    return _game_out(game, db)


@router.get("/", response_model=List[schemas.GameOut])
def list_games(
    skip: int = 0,
    limit: int = 20,
    db: Session = Depends(get_db),
):
    games = db.query(models.Game).order_by(models.Game.created_at.desc()).offset(skip).limit(limit).all()
    return [_game_out(g, db) for g in games]


@router.get("/{game_id}", response_model=schemas.GameOut)
def get_game(game_id: int, db: Session = Depends(get_db)):
    game = db.query(models.Game).filter(models.Game.id == game_id).first()
    if not game:
        raise HTTPException(status_code=404, detail="Game not found")
    return _game_out(game, db)

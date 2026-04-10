from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from datetime import datetime, timezone
from typing import List
import math

from ..database import get_db
from .. import models, schemas, auth as auth_utils

router = APIRouter(prefix="/api/games", tags=["games"])

# Rating change constants by final position (zero-sum: 400+0-65-100-115-120 = 0)
_K = {1: 400, 2: 0, 3: -65, 4: -100, 5: -115, 6: -120}


def _recalculate_all_ratings(db: Session) -> None:
    """Recompute every player's rating from scratch using the full game history."""
    completed_games = (
        db.query(models.Game)
        .filter(models.Game.status == models.GameStatus.completed)
        .all()
    )
    total = len(completed_games)
    if total == 0:
        return

    # Faction win counts across ALL completed games
    faction_wins: dict[str, int] = {f.value: 0 for f in models.Faction}
    for g in completed_games:
        if g.winning_faction:
            faction_wins[g.winning_faction.value] += 1

    # Load all users; reset ratings to 5000 in memory
    all_users = db.query(models.User).all()
    user_obj: dict[int, models.User] = {u.id: u for u in all_users}
    ratings: dict[int, float] = {u.id: 5000.0 for u in all_users}
    for u in all_users:
        u.elo_rating = 5000.0

    # Process games oldest-first (by reported_at, fallback to completed_at)
    _epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    ordered = sorted(completed_games, key=lambda g: g.reported_at or g.completed_at or _epoch)

    for game in ordered:
        if not game.winning_faction:
            continue
        gps = db.query(models.GamePlayer).filter(models.GamePlayer.game_id == game.id).all()
        if len(gps) != 6:
            continue

        # R = 1 / sqrt(win_pct × 6); win_pct > 0 because faction won at least this game
        win_pct = faction_wins.get(game.winning_faction.value, 0) / total
        R = 1.0 / math.sqrt(win_pct * 6)

        before = {gp.user_id: ratings.get(gp.user_id, 5000.0) for gp in gps}
        avg = sum(before.values()) / 6

        for gp in gps:
            gp.elo_before = before[gp.user_id]
            k = _K.get(gp.final_position, 0)
            delta = k * R + (avg - before[gp.user_id]) / 12
            gp.elo_after = round(before[gp.user_id] + delta, 4)
            ratings[gp.user_id] = gp.elo_after
            u = user_obj.get(gp.user_id)
            if u:
                u.elo_rating = gp.elo_after


def _user_name(user_id: int | None, db: Session) -> str | None:
    if not user_id:
        return None
    u = db.query(models.User).filter(models.User.id == user_id).first()
    return u.display_name if u else "?"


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
        reported_by_id=game.reported_by_id,
        reported_by_name=_user_name(game.reported_by_id, db),
        reported_at=game.reported_at,
        edited_by_id=game.edited_by_id,
        edited_by_name=_user_name(game.edited_by_id, db),
        edited_at=game.edited_at,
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

    # Only a player in this game or an admin may report the result
    gp_ids = {gp.user_id for gp in game_players}
    if current_user.id not in gp_ids and current_user.role != models.UserRole.admin:
        raise HTTPException(status_code=403, detail="Only a player in this game or an admin can report the result")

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

    # Update games_played / games_won (independent of rating formula)
    for gp in game_players:
        user = db.query(models.User).filter(models.User.id == gp.user_id).first()
        user.games_played += 1
        if gp.user_id == winner_result.user_id:
            user.games_won += 1

    now = datetime.now(timezone.utc)
    game.status = models.GameStatus.completed
    game.winning_faction = winner_gp.faction
    game.turn_ended = result.turn_ended
    game.victory_type = result.victory_type.value
    game.completed_at = now
    game.reported_by_id = current_user.id
    game.reported_at = now
    if result.notes:
        game.notes = result.notes

    db.flush()
    _recalculate_all_ratings(db)
    db.commit()
    db.refresh(game)
    return _game_out(game, db)


@router.put("/{game_id}/result", response_model=schemas.GameOut)
def edit_result(
    game_id: int,
    result: schemas.GameResult,
    db: Session = Depends(get_db),
    admin: models.User = Depends(auth_utils.require_admin),
):
    game = db.query(models.Game).filter(models.Game.id == game_id).first()
    if not game:
        raise HTTPException(status_code=404, detail="Game not found")
    if game.status != models.GameStatus.completed:
        raise HTTPException(status_code=400, detail="Game is not completed")

    game_players = db.query(models.GamePlayer).filter(models.GamePlayer.game_id == game_id).all()

    gp_ids = {gp.user_id for gp in game_players}
    res_ids = {r.user_id for r in result.player_results}
    if gp_ids != res_ids:
        raise HTTPException(status_code=400, detail="Result must include all 6 players of this game")

    result_map = {r.user_id: r for r in result.player_results}
    new_winner_uid = next(r.user_id for r in result.player_results if r.final_position == 1)

    old_winner_gp = next((gp for gp in game_players if gp.final_position == 1), None)
    old_winner_uid = old_winner_gp.user_id if old_winner_gp else None

    # Apply new positions / VPs
    for gp in game_players:
        r = result_map[gp.user_id]
        gp.final_position = r.final_position
        gp.victory_points = r.victory_points

    # Adjust games_won only if the winner changed
    if old_winner_uid != new_winner_uid:
        if old_winner_uid:
            old_w = db.query(models.User).filter(models.User.id == old_winner_uid).first()
            old_w.games_won = max(0, old_w.games_won - 1)
        new_w = db.query(models.User).filter(models.User.id == new_winner_uid).first()
        new_w.games_won += 1

    new_winner_gp = next(gp for gp in game_players if gp.user_id == new_winner_uid)
    game.winning_faction = new_winner_gp.faction
    game.turn_ended = result.turn_ended
    game.victory_type = result.victory_type.value
    if result.notes is not None:
        game.notes = result.notes
    game.edited_by_id = admin.id
    game.edited_at = datetime.now(timezone.utc)

    db.flush()
    _recalculate_all_ratings(db)
    db.commit()
    db.refresh(game)
    return _game_out(game, db)


@router.post("/recalculate-ratings")
def recalculate_ratings(
    db: Session = Depends(get_db),
    _: models.User = Depends(auth_utils.require_admin),
):
    _recalculate_all_ratings(db)
    db.commit()
    return {"message": "Ratings recalculated successfully"}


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

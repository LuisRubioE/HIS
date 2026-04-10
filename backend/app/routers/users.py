from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List

from ..database import get_db
from .. import models, schemas, auth as auth_utils

router = APIRouter(prefix="/api/users", tags=["users"])


@router.get("/", response_model=List[schemas.UserSummary])
def list_users(db: Session = Depends(get_db), _: models.User = Depends(auth_utils.get_current_user)):
    return db.query(models.User).filter(models.User.is_active == True).order_by(models.User.elo_rating.desc()).all()


@router.get("/ranking", response_model=List[schemas.UserSummary])
def ranking(db: Session = Depends(get_db)):
    return (
        db.query(models.User)
        .filter(models.User.is_active == True)
        .order_by(models.User.elo_rating.desc())
        .all()
    )


@router.post("/", response_model=schemas.UserPublic, status_code=201)
def create_user(
    data: schemas.UserCreate,
    db: Session = Depends(get_db),
    _: models.User = Depends(auth_utils.require_admin),
):
    if db.query(models.User).filter(models.User.email == data.email.lower()).first():
        raise HTTPException(status_code=400, detail="Email is already registered")

    user = models.User(
        first_name=data.first_name.strip(),
        last_name=data.last_name.strip(),
        email=data.email.lower(),
        phone=data.phone,
        country=data.country,
        hashed_password=auth_utils.hash_password(data.password),
        role=data.role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.get("/{user_id}", response_model=schemas.UserPublic)
def get_user(user_id: int, db: Session = Depends(get_db), _: models.User = Depends(auth_utils.get_current_user)):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.put("/{user_id}", response_model=schemas.UserPublic)
def update_user(
    user_id: int,
    data: schemas.UserUpdate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(auth_utils.require_admin),
):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    if data.email and data.email.lower() != user.email:
        if db.query(models.User).filter(models.User.email == data.email.lower()).first():
            raise HTTPException(status_code=400, detail="Email is already in use")
        user.email = data.email.lower()

    if data.first_name is not None:
        user.first_name = data.first_name.strip()
    if data.last_name is not None:
        user.last_name = data.last_name.strip()
    if data.phone is not None:
        user.phone = data.phone
    if data.country is not None:
        user.country = data.country
    if data.role is not None:
        if user.id == admin.id and data.role != models.UserRole.admin:
            raise HTTPException(status_code=400, detail="You cannot remove your own admin role")
        user.role = data.role
    if data.is_active is not None:
        if user.id == admin.id and not data.is_active:
            raise HTTPException(status_code=400, detail="You cannot deactivate your own account")
        user.is_active = data.is_active
    if data.password:
        user.hashed_password = auth_utils.hash_password(data.password)

    db.commit()
    db.refresh(user)
    return user


@router.get("/{user_id}/profile", response_model=schemas.PlayerProfile)
def player_profile(
    user_id: int,
    db: Session = Depends(get_db),
):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    game_players = (
        db.query(models.GamePlayer)
        .join(models.Game)
        .filter(
            models.GamePlayer.user_id == user_id,
            models.Game.status == models.GameStatus.completed,
        )
        .order_by(models.Game.completed_at.desc())
        .limit(20)
        .all()
    )

    wins_by_faction = {f.value: 0 for f in models.Faction}
    recent_games = []
    vp_values = []

    for gp in game_players:
        game = gp.game
        won = game.winning_faction == gp.faction
        if won:
            wins_by_faction[gp.faction.value] += 1
        if gp.victory_points is not None:
            vp_values.append(gp.victory_points)

        tournament_name = None
        if game.tournament_id:
            t = db.query(models.Tournament).filter(models.Tournament.id == game.tournament_id).first()
            tournament_name = t.name if t else None

        recent_games.append(schemas.PlayerGameEntry(
            game_id=game.id,
            faction=gp.faction,
            final_position=gp.final_position,
            victory_points=gp.victory_points,
            elo_before=gp.elo_before,
            elo_after=gp.elo_after,
            won=won,
            played_at=game.completed_at or game.created_at,
            tournament_name=tournament_name,
        ))

    avg_vp = round(sum(vp_values) / len(vp_values), 1) if vp_values else None

    return schemas.PlayerProfile(
        user=schemas.UserPublic.model_validate(user),
        recent_games=recent_games,
        wins_by_faction=wins_by_faction,
        avg_victory_points=avg_vp,
    )

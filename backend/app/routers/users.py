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
        .filter(models.User.is_active == True, models.User.games_played > 0)
        .order_by(models.User.elo_rating.desc())
        .all()
    )


@router.get("/{user_id}", response_model=schemas.UserPublic)
def get_user(user_id: int, db: Session = Depends(get_db), _: models.User = Depends(auth_utils.get_current_user)):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    return user


@router.patch("/{user_id}/role")
def change_role(
    user_id: int,
    role: models.UserRole,
    db: Session = Depends(get_db),
    admin: models.User = Depends(auth_utils.require_admin),
):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    if user.id == admin.id:
        raise HTTPException(status_code=400, detail="No puedes cambiar tu propio rol")
    user.role = role
    db.commit()
    return {"ok": True, "username": user.username, "role": role}


@router.patch("/{user_id}/deactivate")
def deactivate_user(
    user_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(auth_utils.require_admin),
):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    if user.id == admin.id:
        raise HTTPException(status_code=400, detail="No puedes desactivar tu propia cuenta")
    user.is_active = False
    db.commit()
    return {"ok": True}

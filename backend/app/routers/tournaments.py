from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from datetime import datetime, timezone
from typing import List

from ..database import get_db
from .. import models, schemas, auth as auth_utils

router = APIRouter(prefix="/api/tournaments", tags=["tournaments"])


@router.post("/", response_model=schemas.TournamentOut, status_code=201)
def create_tournament(
    data: schemas.TournamentCreate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(auth_utils.require_admin),
):
    t = models.Tournament(
        name=data.name,
        description=data.description,
        created_by_id=admin.id,
    )
    db.add(t)
    db.commit()
    db.refresh(t)
    return t


@router.get("/", response_model=List[schemas.TournamentOut])
def list_tournaments(db: Session = Depends(get_db), _: models.User = Depends(auth_utils.get_current_user)):
    return db.query(models.Tournament).order_by(models.Tournament.created_at.desc()).all()


@router.get("/{tournament_id}", response_model=schemas.TournamentOut)
def get_tournament(tournament_id: int, db: Session = Depends(get_db), _: models.User = Depends(auth_utils.get_current_user)):
    t = db.query(models.Tournament).filter(models.Tournament.id == tournament_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Tournament not found")
    return t


@router.patch("/{tournament_id}/start", response_model=schemas.TournamentOut)
def start_tournament(
    tournament_id: int,
    db: Session = Depends(get_db),
    _: models.User = Depends(auth_utils.require_admin),
):
    t = db.query(models.Tournament).filter(models.Tournament.id == tournament_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Tournament not found")
    if t.status != models.TournamentStatus.upcoming:
        raise HTTPException(status_code=400, detail="Tournament has already started or finished")
    t.status = models.TournamentStatus.in_progress
    t.started_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(t)
    return t


@router.patch("/{tournament_id}/end", response_model=schemas.TournamentOut)
def end_tournament(
    tournament_id: int,
    db: Session = Depends(get_db),
    _: models.User = Depends(auth_utils.require_admin),
):
    t = db.query(models.Tournament).filter(models.Tournament.id == tournament_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Tournament not found")
    if t.status != models.TournamentStatus.in_progress:
        raise HTTPException(status_code=400, detail="Tournament is not in progress")
    t.status = models.TournamentStatus.completed
    t.ended_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(t)
    return t

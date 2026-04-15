from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from datetime import datetime, timezone
from typing import List

from ..database import get_db
from .. import models, schemas, auth as auth_utils

router = APIRouter(prefix="/api/tournaments", tags=["tournaments"])

series_router = APIRouter(prefix="/api/tournament-series", tags=["tournament-series"])


def _tournament_out(t: models.Tournament) -> schemas.TournamentOut:
    return schemas.TournamentOut(
        id=t.id,
        name=t.name,
        code=t.code,
        season=t.season,
        series_id=t.series_id,
        series_code=t.series.code if t.series else None,
        description=t.description,
        game_type=t.game_type or "his",
        created_by_id=t.created_by_id,
        status=t.status,
        created_at=t.created_at,
        started_at=t.started_at,
        ended_at=t.ended_at,
    )


# ---- Tournament Series ----

@series_router.post("/", response_model=schemas.TournamentSeriesOut, status_code=201)
def create_series(
    data: schemas.TournamentSeriesCreate,
    db: Session = Depends(get_db),
    _: models.User = Depends(auth_utils.require_admin),
):
    code = data.code.strip().upper()
    if db.query(models.TournamentSeries).filter(models.TournamentSeries.code == code).first():
        raise HTTPException(status_code=409, detail=f"Series code '{code}' already exists")
    s = models.TournamentSeries(
        name=data.name.strip(),
        code=code,
        game_type=data.game_type,
        description=data.description,
    )
    db.add(s)
    db.commit()
    db.refresh(s)
    return s


@series_router.get("/", response_model=List[schemas.TournamentSeriesOut])
def list_series(db: Session = Depends(get_db)):
    return db.query(models.TournamentSeries).order_by(models.TournamentSeries.code).all()


# ---- Seasons (Tournament) ----

@router.post("/", response_model=schemas.TournamentOut, status_code=201)
def create_tournament(
    data: schemas.TournamentCreate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(auth_utils.require_admin),
):
    t = models.Tournament(
        name=data.name,
        description=data.description,
        game_type=data.game_type.value,
        created_by_id=admin.id,
    )
    db.add(t)
    db.commit()
    db.refresh(t)
    return _tournament_out(t)


@router.get("/", response_model=List[schemas.TournamentOut])
def list_tournaments(db: Session = Depends(get_db)):
    ts = db.query(models.Tournament).order_by(models.Tournament.created_at.desc()).all()
    return [_tournament_out(t) for t in ts]


@router.get("/{tournament_id}", response_model=schemas.TournamentOut)
def get_tournament(tournament_id: int, db: Session = Depends(get_db)):
    t = db.query(models.Tournament).filter(models.Tournament.id == tournament_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Tournament not found")
    return _tournament_out(t)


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
    return _tournament_out(t)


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
    return _tournament_out(t)

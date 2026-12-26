"""What a player keeps for a game, and who is at the table (castle/prefs.py, castle/live.py).

GET  /games/{id}/my-table     my notifications, reminders, "away until" and private notes
PUT  /games/{id}/my-table     change some of them ("all": the same, but the notes, in all my games)
GET  /games/{id}/presence     who has the page in view, and who said they are away
POST /games/{id}/presence     this page came into view, or went out of it
POST /games/{id}/remind       the moderator reminds the player the table waits for

None of it is the game's state: no lock, no command, no line in the journal.
"""
from datetime import date
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ... import models as his_models
from ...database import get_db
from .. import live, models as m, prefs, reminders
from ..auth import get_castle_user

router = APIRouter(prefix="/api/castle", tags=["castle"])


def _game(db: Session, game_id: int) -> m.CastleGame:
    g = db.get(m.CastleGame, game_id)
    if g is None or g.deleted_at is not None:
        raise HTTPException(404, "Game not found")
    return g


def _seated(game, user) -> set:
    mine = {p.faction for p in game.players if p.user_id == user.id and p.faction}
    if not mine:
        raise HTTPException(403, "Only for the members of this table")
    return mine


class MyTableIn(BaseModel):
    notify: Optional[Literal["all", "mine", "off"]] = None
    remind_hours: Optional[int] = None
    email: Optional[bool] = None
    away_until: Optional[date] = None
    note: Optional[str] = Field(None, max_length=prefs.NOTE_MAX)
    all: bool = False


@router.get("/games/{game_id}/my-table")
def my_table(game_id: int, db: Session = Depends(get_db), user: his_models.User = Depends(get_castle_user)):
    _seated(_game(db, game_id), user)
    return prefs.view(prefs.row(db, game_id, user.id))


@router.put("/games/{game_id}/my-table")
def set_my_table(game_id: int, data: MyTableIn, db: Session = Depends(get_db),
                 user: his_models.User = Depends(get_castle_user)):
    _seated(_game(db, game_id), user)
    given = data.model_fields_set - {"all"}
    if "remind_hours" in given and data.remind_hours not in prefs.REMIND_CHOICES:
        raise HTTPException(422, "remind_hours must be one of " + ", ".join(map(str, prefs.REMIND_CHOICES)))
    ids = {game_id}
    if data.all:
        ids |= {i for (i,) in db.query(m.CastleGame.id).join(m.CastleGamePlayer, m.CastleGamePlayer.game_id == m.CastleGame.id)
                .filter(m.CastleGamePlayer.user_id == user.id, m.CastleGame.deleted_at.is_(None), m.CastleGame.status == "active")}
    live.quiet(db)                 # nothing of the game changed; "away" goes by the presence message
    for gid in sorted(ids):
        r = prefs.ensure(db, gid, user.id)
        for k in ("notify", "remind_hours", "email"):
            if k in given and getattr(data, k) is not None:
                setattr(r, k, getattr(data, k))
        if "away_until" in given:
            r.away_until = data.away_until
        if "note" in given and gid == game_id:
            r.note = (data.note or "").strip("\n") or None
    db.commit()
    if "away_until" in given:
        for gid in ids:
            live.publish_presence(gid)
    return prefs.view(prefs.row(db, game_id, user.id))


@router.get("/games/{game_id}/presence")
def presence(game_id: int, db: Session = Depends(get_db), user: his_models.User = Depends(get_castle_user)):
    """By user id (the players' own are in the game already)."""
    game = _game(db, game_id)
    at_table = {p.user_id for p in game.players if p.faction}
    return {"here": sorted(live.here(game_id) & at_table), "away": {str(k): v for k, v in prefs.away_of(db, game).items()}}


class PresenceIn(BaseModel):
    page: str = Field(..., max_length=40)
    visible: bool


@router.post("/games/{game_id}/presence", status_code=204)
def set_presence(game_id: int, data: PresenceIn, user: his_models.User = Depends(get_castle_user)):
    live.set_visible(game_id, user.id, data.page, data.visible)


class RemindIn(BaseModel):
    faction: str = Field(..., max_length=30)


_WHY_NOT = {"not_waiting": (409, "The table is not waiting for that player now"),
            "nobody": (409, "Nobody plays that power"),
            "too_soon": (429, "That player was reminded less than an hour ago")}


@router.post("/games/{game_id}/remind")
def remind(game_id: int, data: RemindIn, db: Session = Depends(get_db),
           user: his_models.User = Depends(get_castle_user)):
    game = _game(db, game_id)
    if "moderator" not in {p.faction for p in game.players if p.user_id == user.id}:
        raise HTTPException(403, "Only the moderator of this game")
    live.quiet(db)
    out = reminders.by_hand(db, game, data.faction)
    if out != "sent":
        raise HTTPException(*_WHY_NOT[out])
    db.commit()
    return {"sent": True}

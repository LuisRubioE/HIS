"""What each player keeps for each of their games (castle_player_prefs, 26 Dec 2026): which
notifications, the reminders, "away until", and their private notes.

Nobody but the player reads a row, except "away until", which is there to be told to the
table. Not game state: no fingerprint, no undo, no journal, no replay; a row exists only
once the player has chosen something.
"""
from datetime import date, datetime, timezone
from typing import Dict, Optional

from sqlalchemy.orm import Session

from . import models as m

REMIND_DEFAULT = 24                     # hours the table waits for you before you are reminded
REMIND_CHOICES = (0, 6, 12, 24, 48, 72)     # 0: never
NOTE_MAX = 10000


def row(db: Session, game_id: int, user_id: int) -> Optional["m.CastlePlayerPrefs"]:
    return db.query(m.CastlePlayerPrefs).filter_by(game_id=game_id, user_id=user_id).first()


def ensure(db: Session, game_id: int, user_id: int) -> "m.CastlePlayerPrefs":
    r = row(db, game_id, user_id)
    if r is None:
        r = m.CastlePlayerPrefs(game_id=game_id, user_id=user_id)
        db.add(r)
        db.flush()
    return r


def notify_level(db: Session, game_id: int, user_id: int) -> str:
    r = row(db, game_id, user_id)
    return (r.notify if r else None) or "all"


def view(r) -> dict:
    return {"notify": (r.notify if r else None) or "all",
            "remind_hours": REMIND_DEFAULT if r is None or r.remind_hours is None else r.remind_hours,
            "email": bool(r and r.email),
            "away_until": away(r).isoformat() if away(r) else None,
            "note": (r.note if r else None) or ""}


def away(r, today: Optional[date] = None) -> Optional[date]:
    """The day this player comes back, while it has not come (that day itself they are back)."""
    if r is None or r.away_until is None:
        return None
    return r.away_until if r.away_until > (today or datetime.now(timezone.utc).date()) else None


def away_of(db: Session, game) -> Dict[int, str]:
    """{user id: the day they come back} of the members of a table who said they are away."""
    rows = db.query(m.CastlePlayerPrefs).filter(m.CastlePlayerPrefs.game_id == game.id,
                                                m.CastlePlayerPrefs.away_until.isnot(None)).all()
    at_table = {p.user_id for p in game.players if p.faction}
    return {r.user_id: away(r).isoformat() for r in rows if r.user_id in at_table and away(r)}

"""Per-game write serialisation for CASTLE.

``game_variables`` is one JSON column. Every writer does read → modify →
write of the WHOLE column, so two requests touching the same game at the same
time (two board saves, or a board save and an engine action) can each read the
same old value and the second commit silently erases the first one's change —
even when they touched different keys.

``lock_game_for_write`` is attached to every CASTLE router. For any
state-changing request on a game it takes a row lock on that game
(``SELECT … FOR UPDATE``) in the request's own session, before the endpoint
runs. Concurrent writers to the same game then queue up behind each other;
each one reads the state its predecessor committed. Reads (GET) never lock,
and different games never contend.

Postgres only: SQLite (local dev and the browser tests) has no row locks, so there
two writes at the same moment can still lose one (measured on 29 Dec 2026: always
on SQLite, never on Postgres). A test must not write while a page is writing.
"""
from fastapi import Depends, Request
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..database import get_db

_READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def lock_game_for_write(request: Request, db: Session = Depends(get_db)) -> None:
    if request.method in _READ_METHODS:
        return
    raw = request.path_params.get("game_id")
    if raw is None:
        return
    try:
        game_id = int(raw)
    except (TypeError, ValueError):
        return
    # Same session the endpoint receives (FastAPI caches get_db per request),
    # so the lock lives exactly until the endpoint commits or the session
    # closes.
    lock_game(db, game_id)


def lock_game(db: Session, game_id: int) -> None:
    """Row-lock one game until the session's transaction ends (Postgres only)."""
    if db.get_bind().dialect.name != "postgresql":
        return
    db.execute(text("SELECT id FROM castle_games WHERE id = :gid FOR UPDATE"),
               {"gid": game_id})

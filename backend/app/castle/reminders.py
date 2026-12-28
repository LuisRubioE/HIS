"""Asynchronous games: a word to the player a table has been waiting for (26 Dec 2026).

A turn of a slow game was lost for days because one notification was missed. While a wait
(castle/waits.py) stays open, its player is reminded after the hours they chose
(castle/prefs.py, 24 by default), once more after three times as long and a last time after
seven times; never more, never while they have the page in view, and not while they are
"away until" a day. Whoever takes over a seat is waited for from that day on (audit 4, COMPAT-1).
By push, and by email to who asked for it. Only games CASTLE can say
whom they wait for (TM, IE). The moderator may send one by hand (routers/table.py).

A loop of the server looks every ten minutes (main.py lifespan); CASTLE_REMINDERS=off stops it.
"""
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from . import live, models as m, prefs, push_queue
from .waits import PRIVATE, WAITING, _utc

logger = logging.getLogger(__name__)

EVERY_SECONDS = 600
STEPS = (1, 3, 7)                 # times the hours chosen
STALE = timedelta(days=30)        # a table left for good is left in peace
BY_HAND_EVERY = timedelta(hours=1)


def enabled() -> bool:
    return (os.getenv("CASTLE_REMINDERS") or "on").strip().lower() not in ("off", "0", "false", "no")


def _seated(db: Session, game_ids) -> Dict[tuple, datetime]:
    """{(game id, faction): when its present player took over the seat}."""
    out: Dict[tuple, datetime] = {}
    if game_ids:
        for e in (db.query(m.CastleActionLog)
                  .filter(m.CastleActionLog.game_id.in_(game_ids), m.CastleActionLog.action_type == "player_replaced")
                  .order_by(m.CastleActionLog.sequence_number)):
            d = e.action_data or {}
            if d.get("old_user_id") != d.get("new_user_id") and e.created_at is not None:
                out[(e.game_id, d.get("faction"))] = _utc(e.created_at)
    return out


def _of_player(wait, seated: Dict[tuple, datetime]) -> Tuple[datetime, int]:
    """Since when this wait is its present player's, and how many reminders they got. The wait itself
    goes on: the moderator's clocks count by power."""
    since, at = _utc(wait.started_at), seated.get((wait.game_id, wait.faction))
    if at is None or at <= since:
        return since, wait.reminders or 0
    return at, (wait.reminders or 0) if wait.reminded_at is not None and _utc(wait.reminded_at) >= at else 0


def _tell(db: Session, game, seat, r, wait, email: bool) -> None:
    phase, what = (wait.phase or "").removeprefix(PRIVATE), wait.what or ""
    push_queue.your_move(db, game, seat.user_id, phase, what, reminder=True)
    if email and seat.user is not None and seat.user.email:
        from ..email_utils import send_your_move_email
        from . import push_dispatcher as pd
        send_your_move_email(seat.user.email, seat.user.display_name, game.name,
                             pd.asked(seat.user.lang_pref, game, phase, what),
                             f"/castle/games/{game.id}", seat.user.lang_pref)


def run_once(db: Session, now: Optional[datetime] = None) -> int:
    """Sends what is due. Returns how many players were reminded."""
    now = now or datetime.now(timezone.utc)
    rows = (db.query(m.CastleWait, m.CastleGame).join(m.CastleGame, m.CastleGame.id == m.CastleWait.game_id)
            .filter(m.CastleWait.ended_at.is_(None), m.CastleGame.status == "active", m.CastleGame.deleted_at.is_(None),
                    m.CastleGame.game_type_code.in_(list(WAITING)),
                    m.CastleWait.started_at <= now - timedelta(hours=min(h for h in prefs.REMIND_CHOICES if h)))
            .order_by(m.CastleWait.started_at).all())
    told, sent = set(), 0
    seated = _seated(db, {w.game_id for w, _ in rows})
    for wait, game in rows:
        if (game.game_variables or {}).get("castle_end_pending"):
            continue
        seat = next((p for p in game.players if p.faction == wait.faction and p.user_id), None)
        if seat is None or (game.id, seat.user_id) in told:
            continue
        r = prefs.row(db, game.id, seat.user_id)
        pv = prefs.view(r)
        since, done = _of_player(wait, seated)
        if since < now - STALE or not pv["remind_hours"] or done >= len(STEPS) or prefs.away(r, now.date()) or live.watching(game.id, seat.user_id):
            continue
        age = now - since
        due = sum(1 for k in STEPS if age >= timedelta(hours=pv["remind_hours"] * k))
        if due <= done:
            continue
        told.add((game.id, seat.user_id))
        try:
            wait.reminders, wait.reminded_at = due, now        # several steps gone by at once: one word
            db.flush()
            _tell(db, game, seat, r, wait, pv["email"])
            live.quiet(db)
            db.commit()                                        # each on its own: one failure stops nobody else's
            sent += 1
        except Exception:      # noqa: BLE001
            logger.exception("CASTLE reminder: game %s, %s", game.id, wait.faction)
            db.rollback()
    return sent


def by_hand(db: Session, game, faction: str, now: Optional[datetime] = None) -> str:
    """The moderator's reminder: "sent", or why not ("too_soon", "not_waiting", "nobody")."""
    now = now or datetime.now(timezone.utc)
    waits: List = (db.query(m.CastleWait).filter(m.CastleWait.game_id == game.id, m.CastleWait.faction == faction,
                                                 m.CastleWait.ended_at.is_(None)).order_by(m.CastleWait.started_at).all())
    waits = [w for w in waits if not (w.phase or "").startswith(PRIVATE)]     # a private window is nobody else's business
    if not waits:
        return "not_waiting"
    seat = next((p for p in game.players if p.faction == faction and p.user_id), None)
    if seat is None:
        return "nobody"
    w = waits[0]
    if w.reminded_at is not None and now - _utc(w.reminded_at) < BY_HAND_EVERY:
        return "too_soon"
    w.reminders = _of_player(w, _seated(db, {game.id}))[1]        # those of the one before are not theirs
    w.reminded_at = now
    db.flush()
    r = prefs.row(db, game.id, seat.user_id)
    _tell(db, game, seat, r, w, prefs.view(r)["email"])
    return "sent"


def tick() -> None:
    from ..database import SessionLocal
    db = SessionLocal()
    try:
        n = run_once(db)
        if n:
            logger.info("CASTLE reminders: %s sent", n)
    except Exception:      # noqa: BLE001
        logger.exception("CASTLE reminders failed")
        db.rollback()
    finally:
        db.close()


async def loop() -> None:
    """Every EVERY_SECONDS, for as long as the server lives."""
    import asyncio
    from starlette.concurrency import run_in_threadpool
    while True:
        await asyncio.sleep(EVERY_SECONDS)
        if enabled():
            await run_in_threadpool(tick)

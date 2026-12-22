"""What went wrong where nobody would see it.

The PIP map of November 2026 was lost because one browser failed to load the
board file and nothing said so; many saves the page makes in the background
swallow their errors. Browsers now report script errors and failed saves here,
and the server records the guards it trips (an out-of-date tab refused, a save
that would have emptied a map). The admin reads them on the Admin screen; the
moderator of a game, the game's own (its 'Problems' button).

The same problem from the same person in the same game, within 10 minutes, is
one row with a count, so a loop cannot flood the table; a user also has a
budget of reports per 10 minutes.
"""
import logging
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session

from . import models as m

logger = logging.getLogger(__name__)

KINDS = {"js_error", "write_failed", "stale_client", "map_guard", "load_failed",
         "rule_warning",
         "slow_decision"}      # a decision that took long, click to page ready (castle-api.js; 22 Dec 2026)       # a move or an assault outside the rules (G3 "avisa"; server side only)
WINDOW = timedelta(minutes=10)
BUDGET = 60                     # reports per user per 10 minutes
_MAX_MSG = 500
_MAX_DETAIL = 4000
_recent: dict = defaultdict(deque)


def _over_budget(key) -> bool:
    now = time.monotonic()
    q = _recent[key]
    while q and now - q[0] > WINDOW.total_seconds():
        q.popleft()
    if len(q) >= BUDGET:
        return True
    q.append(now)
    return False


def _trim_detail(detail) -> Optional[dict]:
    if not isinstance(detail, dict):
        return None
    out, size = {}, 0
    for k, v in list(detail.items())[:20]:
        v = v if isinstance(v, (int, float, bool)) or v is None else str(v)[:1500]
        size += len(str(v))
        if size > _MAX_DETAIL:
            break
        out[str(k)[:40]] = v
    return out


def record(db: Session, kind: str, message: str, user_id: Optional[int] = None,
           game_id: Optional[int] = None, version: Optional[str] = None,
           detail: Optional[dict] = None) -> Optional[m.CastleClientEvent]:
    """Store one event (or count it on the same one, within 10 minutes)."""
    if kind not in KINDS:
        kind = "js_error"
    message = (message or "").strip()[:_MAX_MSG] or "(no message)"
    if _over_budget(user_id or "anon"):
        return None
    since = datetime.now(timezone.utc) - WINDOW
    ev = (db.query(m.CastleClientEvent)
          .filter(m.CastleClientEvent.kind == kind, m.CastleClientEvent.message == message,
                  m.CastleClientEvent.user_id.is_(None) if user_id is None else m.CastleClientEvent.user_id == user_id,
                  m.CastleClientEvent.game_id.is_(None) if game_id is None else m.CastleClientEvent.game_id == game_id,
                  m.CastleClientEvent.last_at >= since)
          .order_by(m.CastleClientEvent.id.desc()).first())
    now = datetime.now(timezone.utc)
    if ev is not None:
        ev.count = (ev.count or 1) + 1
        ev.last_at = now
    else:
        ev = m.CastleClientEvent(kind=kind, message=message, user_id=user_id, game_id=game_id,
                                 client_version=(version or None) and str(version)[:20],
                                 detail=_trim_detail(detail), count=1, first_at=now, last_at=now)
        db.add(ev)
    db.flush()
    return ev


def record_apart(kind: str, message: str, **kw) -> None:
    """Record from a place whose own transaction is about to be rolled back (a
    refused request) or that has none (a middleware): its own session, and
    never an error of its own."""
    try:
        from ..database import SessionLocal
        db = SessionLocal()
        try:
            record(db, kind, message, **kw)
            db.commit()
        finally:
            db.close()
    except Exception:          # noqa: BLE001 - reporting must never break anything
        logger.exception("could not record a CASTLE client event (%s)", kind)

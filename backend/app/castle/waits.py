"""The moderator's clocks: how long the table waits for each faction (the owner,
21 Dec 2026). Only the game's moderator sees them.

After every recorded command the recorder asks the game whom the table waits
for now (TM: deck_engine.tm_waiting, the bar at the top of the page) and keeps
one row per faction and stretch of waiting (castle_waits): it opens when the
faction starts being waited for and closes when it no longer is. When several
are waited for at once (the Headline cards, the negotiation) each one's clock
runs. The moderator, when waited for, has a row too; a moment whose waiting is
private (a response window) or belongs to nobody has none.

Not game state: no fingerprint, no undo (the time spent was spent), no replay.
Never blocks the game: any failure here is logged and forgotten.
"""
import logging
from datetime import datetime, timezone
from typing import Callable, Dict, Optional

from sqlalchemy.orm import Session

from . import models as m

logger = logging.getLogger(__name__)


def _tm(db: Session, game) -> Optional[dict]:
    from .deck_engine import tm_waiting
    return tm_waiting(db, game)


def _ie(db: Session, game) -> Optional[dict]:
    """IE (phase IE-1): only a game with the sequence on has someone to wait for;
    before it the players play in parallel (games/ie/sequence_db.py)."""
    from .games.ie.sequence_db import waiting
    return waiting(db, game)


WAITING: Dict[str, Callable] = {"tm": _tm, "ie": _ie}


def waiting_now(db: Session, game) -> Optional[dict]:
    """{"phase", "who", "what"} as the game says, computed inside a savepoint that is
    rolled back: reading it may create a phase lazily, and that must not ride
    along after the command was recorded."""
    fn = WAITING.get(game.game_type_code)
    if fn is None or game.status != "active":
        return None
    sp = db.begin_nested()
    try:
        w = fn(db, game)
        return dict(w) if w else None
    finally:
        sp.rollback()


def update(db: Session, game_id: int, now: Optional[datetime] = None) -> None:
    game = db.get(m.CastleGame, game_id)
    if game is None or game.game_type_code not in WAITING:
        return
    now = now or datetime.now(timezone.utc)
    w = waiting_now(db, game) if game.status == "active" else None
    game = db.get(m.CastleGame, game_id)            # the savepoint's rollback expired it
    who = {f for f in ((w or {}).get("who") or []) if isinstance(f, str) and f}
    open_rows = db.query(m.CastleWait).filter(m.CastleWait.game_id == game_id, m.CastleWait.ended_at.is_(None)).all()
    have = {r.faction for r in open_rows}
    for r in open_rows:
        if r.faction not in who:
            r.ended_at = now
    for f in sorted(who - have):
        db.add(m.CastleWait(game_id=game_id, faction=f[:30], phase=((w or {}).get("phase") or "")[:40] or None,
                            what=((w or {}).get("what") or "")[:200] or None, turn=game.current_turn,
                            started_at=now))
    db.flush()


def _secs(a: datetime, b: datetime) -> float:
    if a.tzinfo is None:
        a = a.replace(tzinfo=timezone.utc)
    if b.tzinfo is None:
        b = b.replace(tzinfo=timezone.utc)
    return max((b - a).total_seconds(), 0.0)


def clocks(db: Session, game, now: Optional[datetime] = None) -> dict:
    """What the moderator's panel shows: each faction's total, the last stretch that
    ended for a player, and whom the table waits for right now, since when."""
    now = now or datetime.now(timezone.utc)
    rows = (db.query(m.CastleWait).filter(m.CastleWait.game_id == game.id)
            .order_by(m.CastleWait.started_at).all())
    per: Dict[str, dict] = {}
    for r in rows:
        d = _secs(r.started_at, r.ended_at or now)
        p = per.setdefault(r.faction, {"faction": r.faction, "total": 0.0, "count": 0, "longest": 0.0})
        p["total"] += d
        p["count"] += 1
        p["longest"] = max(p["longest"], d)
    closed = [r for r in rows if r.ended_at is not None and r.faction != "moderator"]
    last = max(closed, key=lambda r: r.ended_at, default=None)
    current = [{"faction": r.faction, "phase": r.phase, "what": r.what, "since": r.started_at.isoformat(),
                "seconds": _secs(r.started_at, now)} for r in rows if r.ended_at is None]
    order = [p.faction for p in game.players if p.faction and p.faction != "moderator"]
    totals = sorted(per.values(), key=lambda p: (order.index(p["faction"]) if p["faction"] in order else 99))
    extra = {}
    if game.game_type_code == "ie":
        # B-8: this turn's negotiation time, shown to the moderator (never cut): games/ie/negotiation.py
        from .games.ie import negotiation as _ieneg
        gate = _ieneg.enabled(game.game_variables or {})
        extra["negotiation"] = _ieneg.elapsed(rows, game.current_turn, now, gate,
                                              _ieneg.over_at(db, game) if gate else None)
    return {
        **extra,
        "now": now.isoformat(),
        "totals": [dict(p, total=round(p["total"]), longest=round(p["longest"])) for p in totals],
        "last": ({"faction": last.faction, "phase": last.phase, "what": last.what,
                  "seconds": round(_secs(last.started_at, last.ended_at)), "ended": last.ended_at.isoformat()}
                 if last else None),
        "current": [dict(c, seconds=round(c["seconds"])) for c in current],
    }

"""The notifications of a game: grouped, after the commit, out of the players' way.

Until 26 Dec 2026 every line of the journal sent a push of its own to every other
player, one after another, inside the command and with the game locked: a move with a
battle in it was twenty notifications, "Your move" was lost among them, and who made the
move waited for the push services of the rest. Now:

  - the command only notes what there is to tell, and to whom (line, your_move);
  - once it is committed, and only then, a thread of its own sends it. A line that an
    undo or a rollback took away in the meantime is not told;
  - each player has at most ONE notification per game on the screen (the payload's tag):
    the newest replaces the one before. What is theirs to do goes at once and rings;
    what the others did waits until the table goes quiet, comes together, and is silent;
  - nobody is told of what they are looking at: a player with the game's page open and
    in view (castle/live.py, presence) gets nothing;
  - each player chooses, per game (castle_player_prefs.notify): everything; only what is
    theirs ("mine": your move, messages, deals offered to you); or nothing.

CASTLE_PUSH=inline sends at the commit itself, in the same thread, without waiting (the tests).
Lives in memory: a restart of the server loses at most what was waiting for a quiet table.
"""
import logging
import os
import threading
import time
from typing import Dict, List, Optional, Tuple

from sqlalchemy import event
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

KEY = "castle_push"
ALL, MINE, OFF = "all", "mine", "off"
LEVELS = (ALL, MINE, OFF)

NOW_AFTER = 1.5            # what is theirs: the rest of the same burst comes with it
QUIET_AFTER = 45.0         # the others' doings: once nothing has happened for this long...
QUIET_MAX = 240.0          # ...or at the latest this long after the first
QUIET_AFTER_PLAIN = 8.0    # a game CASTLE cannot say whom it waits for (VQ, PIP, CoS): the lines are all there is
SHOWN = 3                  # lines in one notification
_TO_YOU = {"diplomacy_proposal_sent": "to_faction", "diplomacy_proposal_accepted": "from_faction",
           "diplomacy_proposal_declined": "from_faction"}


def inline() -> bool:
    return (os.getenv("CASTLE_PUSH") or "").strip().lower() == "inline"


# ── What a command has to tell (inside its transaction: nothing is sent) ─────────────────

def line(db: Session, game, entry, actor_user_id: Optional[int]) -> None:
    """A line of the journal, for every other member of the table."""
    seats: Dict[int, set] = {}
    for p in game.players:
        if p.user_id and p.user_id != actor_user_id and p.faction:
            seats.setdefault(p.user_id, set()).add(p.faction)
    if not seats:
        return
    from .waits import WAITING
    data = entry.action_data or {}
    to = data.get(_TO_YOU.get(entry.action_type) or "")
    todo = db.info.setdefault(KEY, [])
    for uid, factions in seats.items():
        loud = entry.action_type == "message" or (to is not None and to in factions)
        todo.append((game.id, uid, {"line": entry.id, "loud": loud, "plain": game.game_type_code not in WAITING}))


def your_move(db: Session, game, user_id: int, phase: str, what: str, reminder: bool = False) -> None:
    db.info.setdefault(KEY, []).append((game.id, user_id, {"move": (phase, what), "loud": True, "reminder": reminder}))


def _after_commit(session: Session) -> None:
    if session.in_nested_transaction():      # a savepoint: the command is not committed yet
        return
    todo = session.info.pop(KEY, None)
    if not todo:
        return
    try:
        _take(todo)
    except Exception:      # noqa: BLE001 - never let a notification break a request
        logger.exception("CASTLE push: not queued")


def _after_rollback(session: Session) -> None:
    session.info.pop(KEY, None)


_installed = False


def install() -> None:
    """Listen on every Session (idempotent)."""
    global _installed
    if _installed:
        return
    event.listen(Session, "after_commit", _after_commit)
    event.listen(Session, "after_soft_rollback", lambda s, prev: _after_rollback(s) if not s.in_transaction() else None)
    _installed = True


# ── The waiting room: one parcel per (game, member) ──────────────────────────────────────

class _Parcel:
    __slots__ = ("lines", "loud_lines", "move", "reminder", "first", "last", "urgent", "plain")

    def __init__(self, now: float):
        self.lines: List[int] = []
        self.loud_lines: set = set()
        self.move: Optional[Tuple[str, str]] = None
        self.reminder = False
        self.first = self.last = now
        self.urgent: Optional[float] = None
        self.plain = False

    def add(self, item: dict, now: float) -> None:
        self.last = now
        if "line" in item:
            self.lines.append(item["line"])
            self.plain = item["plain"]
            if item["loud"]:
                self.loud_lines.add(item["line"])
        else:
            self.move, self.reminder = item["move"], item["reminder"]
        if item["loud"] and self.urgent is None:
            self.urgent = now

    def due(self) -> float:
        if self.urgent is not None:
            return self.urgent + NOW_AFTER
        return min(self.last + (QUIET_AFTER_PLAIN if self.plain else QUIET_AFTER), self.first + QUIET_MAX)


_cv = threading.Condition()
_room: Dict[Tuple[int, int], _Parcel] = {}
_thread: Optional[threading.Thread] = None


def _take(todo: list) -> None:
    global _thread
    now = time.monotonic()
    if inline():
        room: Dict[Tuple[int, int], _Parcel] = {}
        for gid, uid, item in todo:
            room.setdefault((gid, uid), _Parcel(now)).add(item, now)
        for (gid, uid), p in room.items():
            _deliver_safely(gid, uid, p)
        return
    with _cv:
        for gid, uid, item in todo:
            _room.setdefault((gid, uid), _Parcel(now)).add(item, now)
        if _thread is None or not _thread.is_alive():
            _thread = threading.Thread(target=_run, name="castle-push", daemon=True)
            _thread.start()
        _cv.notify()


def _ready(now: float) -> list:
    keys = [k for k, p in _room.items() if p.due() <= now]
    return [(k, _room.pop(k)) for k in keys]


def _run() -> None:
    while True:
        with _cv:
            out = _ready(time.monotonic())
            if not out:
                nxt = min((p.due() for p in _room.values()), default=None)
                _cv.wait(None if nxt is None else max(nxt - time.monotonic(), 0.05))
                continue
        for (gid, uid), p in out:
            _deliver_safely(gid, uid, p)


# ── Sending, with a session of its own ───────────────────────────────────────────────────

def _deliver_safely(gid: int, uid: int, parcel: _Parcel) -> None:
    from ..database import SessionLocal
    db = SessionLocal()
    try:
        deliver(db, gid, uid, parcel)
    except Exception:      # noqa: BLE001 - the game goes on without its notification
        logger.exception("CASTLE push: game %s, user %s", gid, uid)
        db.rollback()
    finally:
        db.close()


def open_wait(db: Session, game, factions: set) -> Optional[Tuple[str, str]]:
    """(phase, what) the table asks of these seats now, if anything (their private windows too)."""
    from . import models as m
    from .waits import PRIVATE
    if (game.game_variables or {}).get("castle_end_pending"):
        return None
    r = (db.query(m.CastleWait).filter(m.CastleWait.game_id == game.id, m.CastleWait.ended_at.is_(None),
                                       m.CastleWait.faction.in_(list(factions)))
         .order_by(m.CastleWait.started_at).first()) if factions else None
    return ((r.phase or "").removeprefix(PRIVATE), r.what or "") if r else None


def deliver(db: Session, gid: int, uid: int, parcel: _Parcel) -> int:
    from . import live, models as m, prefs, push_dispatcher as pd, push_lines
    from ..push_utils import send_push_to_user
    game = db.get(m.CastleGame, gid)
    if game is None or game.deleted_at is not None or live.watching(gid, uid):
        return 0
    level = prefs.notify_level(db, gid, uid)
    if level == OFF:
        return 0
    factions = {p.faction for p in game.players if p.user_id == uid and p.faction}
    if not factions:
        return 0                             # no longer at this table
    waits_for_me = open_wait(db, game, factions)
    from .waits import WAITING
    move = parcel.move
    if move and game.game_type_code in WAITING and waits_for_me is None:
        move = None                          # answered in the meantime
    entries = (db.query(m.CastleActionLog).filter(m.CastleActionLog.game_id == gid, m.CastleActionLog.id.in_(parcel.lines))
               .order_by(m.CastleActionLog.sequence_number).all()) if parcel.lines else []
    if level == MINE and not move:
        entries = [e for e in entries if e.id in parcel.loud_lines]
    entries = [e for e in entries if push_lines.line(game.game_type_code, e.action_type, e.action_data) is not None]
    loud = bool(move) or any(e.id in parcel.loud_lines for e in entries)
    if not move and not entries:
        return 0
    # what the others did replaces the notification that said it was your move: it goes on saying so
    head = move or waits_for_me
    if move and not parcel.reminder and waits_for_me:
        head = waits_for_me                  # what is asked now, if it changed on the way
    # where a battle was fought is in the line that opened it, often a command or two earlier
    places = {}
    if any(e.action_type in ("tm_battle_result", "tm_naval_result") for e in entries):
        for (d,) in db.query(m.CastleActionLog.action_data).filter(
                m.CastleActionLog.game_id == gid, m.CastleActionLog.action_type.in_(("tm_battle_start", "tm_naval_start")),
                m.CastleActionLog.sequence_number >= entries[0].sequence_number - 80):
            places[(d or {}).get("id")] = (d or {}).get("place")
    title, body = pd.compose(None, game, entries, head, parcel.reminder, places)
    return send_push_to_user(db, uid, title=title, body=body, url=f"/castle/games/{gid}",
                             localize=lambda lang: pd.compose(lang, game, entries, head, parcel.reminder, places),
                             extra={"tag": f"castle-{gid}", "silent": not loud, "renotify": loud})

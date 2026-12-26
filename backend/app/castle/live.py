"""The live channel: a game's open pages are told, at once, that the game changed.

Server-Sent Events, one stream per open game page (`GET /games/{id}/live`).
The message says only "game N changed"; the page then asks for the new state
through the normal API (it compares the sync token and reloads quietly, as the
30-second poll always did). So the channel carries nothing a viewer could not
already see, and a lost message costs only a delay: the poll stays as the net.

When to tell: after every database commit that wrote a CASTLE row carrying a
game (a SQLAlchemy session listener, so no route can forget it). A rollback
tells no one.

One uvicorn process serves the site (Procfile), so the subscribers live in
memory, as on the owner's Twilight Struggle site. Routes run in worker
threads; the streams run on the event loop, so a commit reaches them through
`loop.call_soon_threadsafe`. With several processes this would need a shared
bus (Postgres LISTEN/NOTIFY); `CASTLE_LIVE=off` switches the channel off.

Who may open it: EventSource cannot send headers, and some players sign in by
Bearer token rather than cookie. So the page first asks for a ticket by the
normal authenticated route (`POST /games/{id}/live-ticket`): a signed token
for this user and this game, valid two minutes, with no `sub` claim, so it can
never serve as a session token.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
from typing import Optional

from sqlalchemy import event
from sqlalchemy.orm import Session

log = logging.getLogger(__name__)

PING_SECONDS = 15          # the page counts the channel dead after ~35 s of silence
TICKET_SECONDS = 120
PING = "event: ping\ndata: {}\n\n"

_lock = threading.Lock()
# game_id -> set of (loop, queue)
_subs: dict[int, set[tuple[asyncio.AbstractEventLoop, asyncio.Queue]]] = {}
# Who has the page in view (26 Dec 2026): game_id -> {stream: [user id, the page's own id, in view]}.
# The table sees who is at it, and nobody is sent a notification of what they are looking at.
_pages: dict[int, dict[tuple, list]] = {}


def enabled() -> bool:
    return (os.getenv("CASTLE_LIVE") or "on").strip().lower() not in ("off", "0", "false", "no")


# ── Subscribers ──────────────────────────────────────────────────────────────

def subscribe(game_id: int, user_id: Optional[int] = None, page: str = "",
              visible: bool = False) -> tuple[asyncio.AbstractEventLoop, asyncio.Queue]:
    """Register a stream for `game_id`; call from the event loop."""
    entry = (asyncio.get_running_loop(), asyncio.Queue(maxsize=100))
    with _lock:
        _subs.setdefault(game_id, set()).add(entry)
        if user_id is not None:
            _pages.setdefault(game_id, {})[entry] = [user_id, page, visible]
    if visible:
        publish_presence(game_id)
    return entry


def unsubscribe(game_id: int, entry) -> None:
    with _lock:
        s = _subs.get(game_id)
        if s is not None:
            s.discard(entry)
            if not s:
                _subs.pop(game_id, None)
        pages = _pages.get(game_id)
        gone = pages.pop(entry, None) if pages is not None else None
        if pages is not None and not pages:
            _pages.pop(game_id, None)
    if gone and gone[2]:
        publish_presence(game_id)


def here(game_id: int) -> set[int]:
    """The members with this game's page open and in view."""
    with _lock:
        return {uid for uid, _page, visible in _pages.get(game_id, {}).values() if visible}


def watching(game_id: int, user_id: int) -> bool:
    return user_id in here(game_id)


def set_visible(game_id: int, user_id: int, page: str, visible: bool) -> None:
    """That page of that member came into view, or went out of it."""
    before = here(game_id)
    with _lock:
        for p in _pages.get(game_id, {}).values():
            if p[0] == user_id and p[1] == page:
                p[2] = visible
    if here(game_id) != before:
        publish_presence(game_id)


def subscriber_count(game_id: Optional[int] = None) -> int:
    with _lock:
        if game_id is not None:
            return len(_subs.get(game_id, ()))
        return sum(len(s) for s in _subs.values())


def _offer(q: asyncio.Queue, msg: str) -> None:
    # A page that stopped reading has a full queue: it misses this message and
    # the poll catches it up. Never block the loop for it.
    try:
        q.put_nowait(msg)
    except asyncio.QueueFull:
        pass


def publish(game_id: int) -> None:
    """Tell every open page of `game_id` that it changed. Safe from any thread."""
    _send(game_id, "data: " + json.dumps({"type": "game", "id": game_id}) + "\n\n")


def publish_presence(game_id: int) -> None:
    """Who is at the table, or away, changed: the pages ask GET .../presence."""
    _send(game_id, "\n".join(("event:presence", "data:{}", "", "")))


def _send(game_id: int, msg: str) -> None:
    if not enabled():
        return
    with _lock:
        targets = list(_subs.get(game_id, ()))
    for loop, q in targets:
        try:
            loop.call_soon_threadsafe(_offer, q, msg)
        except RuntimeError:
            # The loop is gone (shutdown, or a test's loop): forget the stream.
            unsubscribe(game_id, (loop, q))


async def stream(game_id: int, is_disconnected, user_id: Optional[int] = None, page: str = "", visible: bool = False):
    """The body of one live response: a retry hint, a ping at once and every
    PING_SECONDS, and a data line whenever the game changes."""
    entry = subscribe(game_id, user_id, page, visible)
    _, q = entry
    try:
        yield "retry: 5000\n\n"
        yield PING
        while True:
            try:
                msg = await asyncio.wait_for(q.get(), timeout=PING_SECONDS)
            except asyncio.TimeoutError:
                msg = PING
            if await is_disconnected():
                break
            yield msg
    finally:
        unsubscribe(game_id, entry)


# ── Tickets ──────────────────────────────────────────────────────────────────

def make_ticket(user_id: int, game_id: int) -> str:
    from ..auth import create_access_token
    return create_access_token({"live": int(game_id), "uid": int(user_id)}, TICKET_SECONDS)


def check_ticket(ticket: str, game_id: int) -> Optional[int]:
    """The user id the ticket was issued to, if it is valid for this game."""
    from ..auth import decode_access_token
    try:
        payload = decode_access_token(ticket or "")
    except ValueError:
        return None
    if "sub" in payload or payload.get("live") != int(game_id):
        return None
    uid = payload.get("uid")
    return int(uid) if isinstance(uid, int) else None


# ── Which games a commit touched ─────────────────────────────────────────────

_KEY = "castle_live_games"
_QUIET = "castle_live_quiet"


def _game_of(obj) -> Optional[int]:
    mod = type(obj).__module__ or ""
    if not mod.startswith("app.castle"):
        return None
    if type(obj).__name__ == "CastleGame":
        return getattr(obj, "id", None)
    gid = getattr(obj, "game_id", None)
    return gid if isinstance(gid, int) else None


def _collect(session: Session, flush_context=None) -> None:
    games = session.info.setdefault(_KEY, set())
    for bucket in (session.new, session.dirty, session.deleted):
        for obj in bucket:
            gid = _game_of(obj)
            if gid is not None:
                games.add(gid)


def _after_flush(session: Session, flush_context) -> None:
    # session.new is still populated in after_flush and new rows have their ids.
    _collect(session)


def quiet(session: Session) -> None:
    """This request saves something private to one player (his card windows, his battle orders, a
    pass decided ahead): nothing the others see changes, so no page is told. The session is the
    request's own, so the mark ends with it."""
    session.info[_QUIET] = True


def _after_commit(session: Session) -> None:
    # SQLAlchemy tells it of every savepoint released too: the pages asked before the command
    # was committed, saw nothing new, and looked again two minutes later (found 26 Dec 2026)
    if session.in_nested_transaction():
        return
    games = session.info.pop(_KEY, None)
    if session.info.get(_QUIET) or not games:
        return
    for gid in games:
        try:
            publish(gid)
        except Exception:  # never let a notification break a request
            log.exception("castle live: publish failed for game %s", gid)


def _after_rollback(session: Session) -> None:
    session.info.pop(_KEY, None)


_installed = False


def install() -> None:
    """Listen on every Session (idempotent)."""
    global _installed
    if _installed:
        return
    event.listen(Session, "before_flush", lambda s, ctx, inst: _collect(s))
    event.listen(Session, "after_flush", _after_flush)
    event.listen(Session, "after_commit", _after_commit)
    event.listen(Session, "after_soft_rollback", lambda s, prev: _after_rollback(s) if not s.in_transaction() else None)
    _installed = True

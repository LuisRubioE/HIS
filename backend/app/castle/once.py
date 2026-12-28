"""A write that arrives twice is done once (audit 4, PAGEC-A1).

A browser sends a request again on its own, a POST too, when the connection it reused is cut
before the answer (RFC 9110, 9.2.2 leaves it to the client): the server had done the action
and did it again, with one click. The page puts an id on every write (X-Castle-Request-Id,
castle-api.js), so the second copy can be told from a second click.

  - ``begin`` (commands.command_context, under the game's row lock) looks for the request among
    those already done: same person, same id, same address and same body. The first copy keeps
    the lock until it commits, so a second one that arrives at the same moment waits for it.
  - the mark is written in the first commit of the request itself: the action and its mark are
    saved together or not at all. A request that changed nothing leaves no mark and may run again.
  - ``KeepAnswer`` (ASGI middleware, the innermost) keeps the answer before sending it.
  - the second copy raises ``AlreadyDone``: it gets that answer, waiting for it if the first is
    still writing it. Every game shares this; without the header nothing changes.

Not game state: no fingerprint, no undo, no replay. The rows live KEEP, per game.
"""
import asyncio
import hashlib
import logging
import time
import zlib
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import event
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse, Response

from ..database import SessionLocal
from . import models as m

logger = logging.getLogger(__name__)

HEADER = "x-castle-request-id"
KEEP = timedelta(days=1)
WAIT_SECONDS = 15.0             # for the answer of a first copy still at work
_WRITES = {"POST", "PUT", "PATCH", "DELETE"}
_SCOPE = _INFO = "castle_once"
GONE = "This was already done. The page shows the game as it is now."


class AlreadyDone(Exception):
    """This request was done before: castle_request_answers.id."""

    def __init__(self, row_id: int):
        super().__init__(row_id)
        self.row_id = row_id


def _key(request, user_id: int, request_id: str, body: bytes) -> str:
    what = f"{user_id} {request.method} {request.url.path}?{request.url.query} {request_id} "
    return hashlib.sha256(what.encode("utf-8") + hashlib.sha256(body or b"").digest()).hexdigest()


def begin(db: Session, request, game_id: int, user, body: bytes) -> None:
    """Under the game's lock, before anything is done. AlreadyDone if this very request was."""
    holder = request.scope.get(_SCOPE)      # only with the middleware that keeps the answer
    request_id = request.headers.get(HEADER)
    if holder is None or not request_id or user is None:
        return
    key = _key(request, user.id, request_id, body)
    row = db.query(m.CastleRequestAnswer.id).filter_by(game_id=game_id, request_key=key).first()
    if row is not None:
        db.rollback()                       # the lock: the first copy may still need it
        raise AlreadyDone(row.id)
    holder.update(game_id=game_id, key=key, row=None, saved=False)
    db.info[_INFO] = holder


def _in(session: Session, holder: dict) -> bool:
    return holder.get("row") is not None and holder["row"] in session


@event.listens_for(Session, "before_commit")
def _mark(session: Session) -> None:
    holder = session.info.get(_INFO)
    if holder is None or holder.get("saved") or session.in_nested_transaction():
        return
    if _in(session, holder):                # already in this commit
        return
    now = datetime.now(timezone.utc)
    session.query(m.CastleRequestAnswer).filter(
        m.CastleRequestAnswer.game_id == holder["game_id"],
        m.CastleRequestAnswer.created_at < now - KEEP).delete(synchronize_session=False)
    holder["row"] = m.CastleRequestAnswer(game_id=holder["game_id"], request_key=holder["key"], created_at=now)
    session.add(holder["row"])


@event.listens_for(Session, "after_commit")
def _marked(session: Session) -> None:
    holder = session.info.get(_INFO)
    if holder is not None and not session.in_nested_transaction() and _in(session, holder):
        holder["saved"] = True


def _keep(holder: dict, status: int, ctype: str, body: bytes) -> None:
    db = SessionLocal()
    try:
        db.query(m.CastleRequestAnswer).filter_by(game_id=holder["game_id"], request_key=holder["key"]).update(
            {"status": status, "content_type": ctype[:100], "body": zlib.compress(body)}, synchronize_session=False)
        db.commit()
    except Exception:          # noqa: BLE001 - the action is done; only a second copy would miss its answer
        logger.exception("CASTLE answer not kept (game %s)", holder.get("game_id"))
    finally:
        db.close()


class KeepAnswer:
    """Innermost ASGI middleware: the answer of a write that did something is kept before it is sent."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (scope.get("type") != "http" or scope.get("method") not in _WRITES
                or not scope.get("path", "").startswith("/api/castle/games/")
                or not any(k.lower() == HEADER.encode() for k, _ in scope.get("headers") or [])):
            await self.app(scope, receive, send)
            return
        holder = scope[_SCOPE] = {}
        start: Optional[dict] = None
        chunks = []

        async def hold(msg):
            nonlocal start
            if msg["type"] == "http.response.start":
                start = msg
            elif msg["type"] == "http.response.body":
                chunks.append(msg.get("body", b""))
                if msg.get("more_body"):
                    return
                body = b"".join(chunks)
                if holder.get("saved"):
                    ctype = next((v.decode("latin-1") for k, v in start.get("headers") or []
                                  if k.lower() == b"content-type"), "")
                    await run_in_threadpool(_keep, holder, start["status"], ctype, body)
                await send(start)
                await send({"type": "http.response.body", "body": body})
            else:
                await send(msg)
        try:
            await self.app(scope, receive, hold)
        except Exception:
            if holder.get("saved"):         # it saved something and then broke: not again
                await run_in_threadpool(_keep, holder, 500, "application/json", b'{"detail":"Internal Server Error"}')
            raise


def _answer(row_id: int) -> Optional[Response]:
    db = SessionLocal()
    try:
        row = db.get(m.CastleRequestAnswer, row_id)
        if row is None or row.status is None:
            return None
        return Response(zlib.decompress(row.body), status_code=row.status, media_type=row.content_type or None)
    finally:
        db.close()


async def answer_again(request, exc: AlreadyDone) -> Response:
    """The answer of the first copy, once it is there. Without it (the server stopped between the action
    and its answer) the page is told so, and reads the game again (castle-api.js)."""
    end = time.monotonic() + WAIT_SECONDS
    while True:
        r = await run_in_threadpool(_answer, exc.row_id)
        if r is not None:
            return r
        if time.monotonic() >= end:
            return JSONResponse({"detail": GONE, "code": "already_done"}, status_code=409)
        await asyncio.sleep(0.2)


def install(app) -> None:
    app.add_exception_handler(AlreadyDone, answer_again)
    app.add_middleware(KeepAnswer)

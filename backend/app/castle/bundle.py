"""One trip instead of twenty (the owner, 22 Dec 2026: "it takes long").

After each decision the game page read the game again: some twenty GETs, in two waves,
each one a round trip to the server (0.2 to 0.7 s from Europe). The Twilight Struggle
site answers a decision with the new view itself. Here the page tells the server which
reads it makes when it draws a game (it learns them from its last drawing), and the
server makes them inside, with the same credentials, and sends them back together:

  - after a write: the page sends the list in the X-Castle-Bundle header; the answer is
    {"__castle_result": <the write's own answer>, "__castle_bundle": {path: answer}} and
    the header X-Castle-Bundled (BundleAfterWrite, an ASGI middleware);
  - for a reload that is not the page's own write (another player moved, the first visit):
    GET /api/castle/games/{id}/bundle?p=...&p=...

Each read goes through the whole application as if the browser had asked it (its
authentication, its checks, its per-viewer scrubbing): nothing is seen that the page
could not read by itself. Only GETs of the same game, at most MAX_PATHS of them; an
answer that is not a 200 with JSON is left out, and the page then asks for it as before.
Every API answer also carries Server-Timing (the server's own time), so the page can
tell the server's share of a slow decision from the network's (castle-api.js).
"""
import asyncio
import json
import logging
import re
import time
from typing import Dict, List, Optional
from urllib.parse import unquote

import httpx
from fastapi import APIRouter, HTTPException, Query, Request

logger = logging.getLogger(__name__)

MAX_PATHS = 40
CONCURRENCY = 6
HEADER_ASK = "x-castle-bundle"
HEADER_DONE = "X-Castle-Bundled"
HEADER_SUB = "x-castle-bundle-sub"         # a read made for a bundle: never bundles again
_WRITES = {"POST", "PUT", "PATCH", "DELETE"}
_SKIP = re.compile(r"/(live|live-ticket|bundle)(\?|$)")
_SAFE = re.compile(r"^[A-Za-z0-9_\-/.?=&%,:+]*$")

router = APIRouter(prefix="/api/castle", tags=["castle-bundle"])


def allowed(path: str, game_id: int) -> bool:
    """A read of this game the page may ask for: /games/{id} or under it, a plain path."""
    if not isinstance(path, str) or len(path) > 400 or ".." in path or "//" in path or "#" in path:
        return False
    if not _SAFE.match(path) or _SKIP.search(path):
        return False
    base = f"/games/{game_id}"
    return path == base or path.startswith(base + "/") or path.startswith(base + "?")


def parse_header(value: str) -> List[str]:
    """The paths of the X-Castle-Bundle header: each encodeURIComponent'd, joined by commas."""
    out = []
    for part in (value or "").split(","):
        part = part.strip()
        if part:
            out.append(unquote(part))
    return out[:MAX_PATHS]


def _forward_headers(headers) -> Dict[str, str]:
    out = {HEADER_SUB: "1", "accept-encoding": "identity"}
    for k in ("cookie", "authorization", "x-castle-client", "user-agent"):
        v = headers.get(k)
        if v:
            out[k] = v
    return out


async def run(app, headers, game_id: int, paths: List[str]) -> Dict[str, object]:
    """Make the reads inside the application; {path: JSON answer} for the 200s."""
    want = []
    for p in paths:
        if allowed(p, game_id) and p not in want:
            want.append(p)
    if not want:
        return {}
    out: Dict[str, object] = {}
    sem = asyncio.Semaphore(CONCURRENCY)
    transport = httpx.ASGITransport(app=app)
    fwd = _forward_headers(headers)
    async with httpx.AsyncClient(transport=transport, base_url="http://castle.internal", headers=fwd,
                                 timeout=20.0) as client:
        async def one(p):
            async with sem:
                try:
                    r = await client.get("/api/castle" + p)
                except Exception:          # noqa: BLE001 - one read failing leaves it to the page
                    logger.exception("CASTLE bundle read failed: %s", p)
                    return
                if r.status_code != 200 or "json" not in r.headers.get("content-type", ""):
                    return
                try:
                    out[p] = r.json()
                except ValueError:
                    return
        await asyncio.gather(*(one(p) for p in want))
    return out


@router.get("/games/{game_id}/bundle")
async def bundle(game_id: int, request: Request, p: List[str] = Query(default=[])):
    """The reads the page makes to draw this game, in one answer (see the module)."""
    if request.headers.get(HEADER_SUB):
        raise HTTPException(400, "A bundle inside a bundle")
    paths = p[:MAX_PATHS]
    if not paths:
        return {"__castle_bundle": {}}
    t = time.perf_counter()
    got = await run(request.scope["app"], request.headers, game_id, paths)
    return {"__castle_bundle": got, "ms": round((time.perf_counter() - t) * 1000)}


_GAME = re.compile(r"^/api/castle/games/(\d+)/")


class BundleAfterWrite:
    """After a write to a game that asked for it, its answer and the reads in one body;
    and on every API answer, Server-Timing with the server's time (ASGI middleware)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or not scope.get("path", "").startswith("/api/castle/"):
            await self.app(scope, receive, send)
            return
        t0 = time.perf_counter()
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers") or []}
        m = _GAME.match(scope["path"])
        ask = headers.get(HEADER_ASK)
        if not (ask and m and scope.get("method") in _WRITES and not headers.get(HEADER_SUB)):
            async def timed(msg):
                if msg["type"] == "http.response.start":
                    msg = dict(msg, headers=list(msg.get("headers") or []) + [
                        (b"server-timing", f"app;dur={(time.perf_counter() - t0) * 1000:.0f}".encode())])
                await send(msg)
            await self.app(scope, receive, timed)
            return
        # hold the write's answer, add the reads to it
        start: Optional[dict] = None
        chunks: List[bytes] = []

        async def keep(msg):
            nonlocal start
            if msg["type"] == "http.response.start":
                start = msg
            elif msg["type"] == "http.response.body":
                chunks.append(msg.get("body", b""))
            else:
                await send(msg)
        await self.app(scope, receive, keep)
        if start is None:
            return
        body = b"".join(chunks)
        status = start.get("status", 500)
        hdrs = list(start.get("headers") or [])
        ctype = next((v.decode("latin-1") for k, v in hdrs if k.lower() == b"content-type"), "")
        app_ms = (time.perf_counter() - t0) * 1000
        result = None
        ok = 200 <= status < 300 and (status == 204 or not body or "json" in ctype)
        if ok and body:
            try:
                result = json.loads(body)
            except ValueError:
                ok = False
        if ok:
            try:
                got = await run(scope["app"], headers, int(m.group(1)), parse_header(ask))
            except Exception:              # noqa: BLE001 - the write is done; the page reads as before
                logger.exception("CASTLE bundle after write failed")
                ok = False
        if not ok:
            hdrs.append((b"server-timing", f"app;dur={app_ms:.0f}".encode()))
            await send(dict(start, headers=hdrs))
            await send({"type": "http.response.body", "body": body})
            return
        new = json.dumps({"__castle_result": result, "__castle_bundle": got}, default=str).encode()
        total_ms = (time.perf_counter() - t0) * 1000
        drop = {b"content-length", b"content-type", b"content-encoding"}
        hdrs = [(k, v) for k, v in hdrs if k.lower() not in drop]
        hdrs += [(b"content-type", b"application/json"), (b"content-length", str(len(new)).encode()),
                 (HEADER_DONE.lower().encode(), b"1"),
                 (b"server-timing", f"app;dur={app_ms:.0f}, bundle;dur={total_ms - app_ms:.0f}".encode())]
        await send(dict(start, status=200 if status == 204 else status, headers=hdrs))
        await send({"type": "http.response.body", "body": new})

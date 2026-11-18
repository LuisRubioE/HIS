"""Old browser tabs must not write to a game.

CASTLE is a single-page app: a tab left open keeps the code it was loaded with
for as long as it stays open, days if need be, while the data it shows keeps
refreshing. Where the browser works something out from the board (TM and PIP
VP, hand sizes, the PIP map itself) an old tab works it out the old way and
saves it, and two tabs on different versions overwrite each other for ever
(TM, November 2026: France's VP 17 <-> 18, one tab counting Roussillon the
pre-6-November way).

The version is the ``?v=`` the page loads castle-app.js with (every front-end
change bumps it). The server reads it from index.html and sends it with every
CASTLE API answer (``X-Castle-Version``); the page sends its own
(``X-Castle-Client``). A write from a browser without the current version is
refused (409, ``stale_client``) and the page offers to reload. Only browsers
are held to this (they send ``Sec-Fetch-Site`` by themselves): scripts, bots
and tests calling the API are not pages that can be out of date.
"""
import os
import re
from typing import Optional

from starlette.requests import Request
from starlette.responses import JSONResponse

HEADER_SERVER = "X-Castle-Version"
HEADER_CLIENT = "X-Castle-Client"
_WRITES = {"POST", "PUT", "PATCH", "DELETE"}
_RX = re.compile(r"castle-app\.js\?v=([\w.-]+)")
STALE_MESSAGE = "A new version of CASTLE is available. Reload the page to keep playing."

_cache = {"path": None, "mtime": None, "version": None}


def current_version(index_html: str) -> Optional[str]:
    """The castle-app.js version index.html loads (re-read when the file changes)."""
    try:
        mtime = os.stat(index_html).st_mtime
    except OSError:
        return None
    if _cache["path"] != index_html or _cache["mtime"] != mtime:
        try:
            with open(index_html, encoding="utf-8") as f:
                m = _RX.search(f.read())
        except OSError:
            return None
        _cache.update(path=index_html, mtime=mtime, version=m.group(1) if m else None)
    return _cache["version"]


def is_stale_browser_write(request: Request, version: Optional[str]) -> bool:
    if not version or request.method not in _WRITES:
        return False
    if not request.url.path.startswith("/api/castle/"):
        return False
    if request.url.path == "/api/castle/client-events":
        return False          # an old tab may still say what went wrong
    if "sec-fetch-site" not in request.headers:      # not a browser page: a script, a bot, a test
        return False
    return request.headers.get(HEADER_CLIENT) != version


def install(app, index_html: str) -> None:
    @app.middleware("http")
    async def castle_client_version(request: Request, call_next):
        if not request.url.path.startswith("/api/castle/"):
            return await call_next(request)
        version = current_version(index_html)
        if is_stale_browser_write(request, version):
            from .client_events import record_apart
            gm = re.search(r"/games/(\d+)", request.url.path)
            route = re.sub(r"/\d+", "/N", request.url.path)
            record_apart("stale_client", f"{request.method} {route}",
                         game_id=int(gm.group(1)) if gm else None,
                         version=request.headers.get(HEADER_CLIENT) or "(none)",
                         detail={"current": version, "user_agent": request.headers.get("user-agent", "")[:300]})
            return JSONResponse({"detail": STALE_MESSAGE, "code": "stale_client"}, status_code=409,
                                headers={HEADER_SERVER: version})
        response = await call_next(request)
        if version:
            response.headers[HEADER_SERVER] = version
        return response

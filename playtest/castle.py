"""Thin HTTP client for the CASTLE API, one instance per seat (its own Bearer token).

Errors are returned as data ({"error": status, "detail": ...}) instead of being
raised, so an agent sees exactly what the server said: those messages are part
of what the playtest is meant to surface.
"""
from __future__ import annotations

import json
import time
from typing import Any

import httpx

from .transcript import Transcript


class CastleError(RuntimeError):
    pass


class Castle:
    def __init__(self, base_url: str, seat: str, transcript: Transcript):
        self.base_url = base_url
        self.seat = seat
        self.token: str | None = None
        self.user_id: int | None = None
        self.game_id: int | None = None
        self.tx = transcript
        self.http = httpx.Client(timeout=60.0, follow_redirects=True)

    # ── auth ────────────────────────────────────────────────────────────────
    def login(self, email: str, password: str) -> None:
        for attempt in range(10):
            try:
                r = self.http.post(f"{self.base_url}/api/auth/login", json={"email": email, "password": password})
            except httpx.HTTPError as exc:    # network blip
                self.tx.info(f"{self.seat}: login: {exc.__class__.__name__}, retrying")
                time.sleep(10 * (attempt + 1))
                continue
            if r.status_code == 429:          # login is limited to 10/minute per IP
                time.sleep(15 * (attempt + 1))
                continue
            if r.status_code in (502, 503, 504):   # the site is restarting or waking up (e.g. a deploy)
                self.tx.info(f"{self.seat}: login: CASTLE answered {r.status_code} (restarting?), retrying")
                time.sleep(10 * (attempt + 1))
                continue
            if r.status_code != 200:
                raise CastleError(f"Login failed for {email}: {r.status_code} {r.text[:300]}")
            self.token = r.json()["access_token"]
            me = self.get("/me")
            if isinstance(me, dict) and "error" not in me:
                self.user_id = me.get("id") or me.get("user_id")
            return
        raise CastleError(f"Login for {email} kept failing (rate limit or CASTLE not responding)")

    # ── raw requests ────────────────────────────────────────────────────────
    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    def request(self, method: str, path: str, body: Any = None, params: dict | None = None,
                api_root: str = "/api/castle", log: bool = True) -> Any:
        url = f"{self.base_url}{api_root}{path}"
        last_exc: Exception | None = None
        # A read can always be repeated. A write is repeated only when it surely
        # never reached CASTLE (no connection, or 503 while it restarts): after a
        # gateway timeout (502/504) or a read timeout it may already have been
        # applied, e.g. a slow /advance-turn, and repeating it would act twice.
        safe = method == "GET"
        for attempt in range(6):   # up to ~2.5 minutes: rides out a CASTLE restart (a deploy)
            try:
                r = self.http.request(method, url, json=body, params=params, headers=self._headers())
            except httpx.HTTPError as exc:
                last_exc = exc
                if safe or isinstance(exc, httpx.ConnectError):
                    time.sleep(5 * (attempt + 1))
                    continue
                return {"error": "timeout", "detail": f"{exc.__class__.__name__}: the request may have been "
                        "applied; read the state before trying again"}
            if (r.status_code == 503 or (safe and r.status_code in (502, 504))) and attempt < 5:
                time.sleep(5 * (attempt + 1))
                continue
            if r.status_code in (502, 504) and not safe:
                result = {"error": r.status_code, "detail": "CASTLE did not answer in time: the request may have been "
                          "applied; read the state before trying again"}
                if log:
                    self.tx.api(self.seat, method, path, params, body, result)
                return result
            if r.status_code == 204:
                result: Any = {"ok": True}
            else:
                try:
                    result = r.json()
                except ValueError:
                    result = {"raw": r.text[:2000]}
            if r.status_code >= 400:
                detail = result.get("detail") if isinstance(result, dict) else result
                result = {"error": r.status_code, "detail": detail}
            if log and method != "GET":
                self.tx.api(self.seat, method, path, params, body, result)
            if r.status_code >= 500:
                self.tx.server_error(self.seat, method, path, params, body, result)
            return result
        return {"error": "network", "detail": str(last_exc)}

    def get(self, path: str, params: dict | None = None, **kw) -> Any:
        return self.request("GET", path, params=params, **kw)

    def post(self, path: str, body: Any = None, params: dict | None = None, **kw) -> Any:
        return self.request("POST", path, body=body, params=params, **kw)

    def patch(self, path: str, body: Any = None, params: dict | None = None, **kw) -> Any:
        return self.request("PATCH", path, body=body, params=params, **kw)

    def put(self, path: str, body: Any = None, params: dict | None = None, **kw) -> Any:
        return self.request("PUT", path, body=body, params=params, **kw)

    # ── game helpers ────────────────────────────────────────────────────────
    def g(self, sub: str = "") -> str:
        return f"/games/{self.game_id}{sub}"

    def game(self) -> dict:
        return self.get(self.g())

    def message(self, text: str, faction: str | None = None) -> Any:
        return self.post(self.g("/message"), {"message": text, "faction": faction or self.seat})


def short_json(obj: Any, limit: int = 6000) -> str:
    s = json.dumps(obj, ensure_ascii=False, default=str)
    return s if len(s) <= limit else s[:limit] + f"... [truncated, {len(s)} chars]"

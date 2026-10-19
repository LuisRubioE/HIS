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
        for attempt in range(6):
            r = self.http.post(f"{self.base_url}/api/auth/login", json={"email": email, "password": password})
            if r.status_code == 429:          # login is limited to 10/minute per IP
                time.sleep(15 * (attempt + 1))
                continue
            if r.status_code != 200:
                raise CastleError(f"Login failed for {email}: {r.status_code} {r.text[:300]}")
            self.token = r.json()["access_token"]
            me = self.get("/me")
            if isinstance(me, dict) and "error" not in me:
                self.user_id = me.get("id") or me.get("user_id")
            return
        raise CastleError(f"Login for {email} kept hitting the rate limit")

    # ── raw requests ────────────────────────────────────────────────────────
    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    def request(self, method: str, path: str, body: Any = None, params: dict | None = None,
                api_root: str = "/api/castle", log: bool = True) -> Any:
        url = f"{self.base_url}{api_root}{path}"
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                r = self.http.request(method, url, json=body, params=params, headers=self._headers())
            except httpx.HTTPError as exc:      # network blip: retry
                last_exc = exc
                time.sleep(2 * (attempt + 1))
                continue
            if r.status_code in (502, 503, 504) and attempt < 2:
                time.sleep(3 * (attempt + 1))
                continue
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

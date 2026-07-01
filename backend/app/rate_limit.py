"""
Shared rate-limiter instance (slowapi).

Imported by main.py (to wire the limiter + error handler onto the app) and by
individual routers (to decorate sensitive endpoints with @limiter.limit(...)).

The key function prefers the client IP from X-Forwarded-For (Railway/edge proxy
sets this) and falls back to the socket peer address for local/dev runs.
"""
from slowapi import Limiter
from slowapi.util import get_remote_address
from starlette.requests import Request


def _client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for")
    if xff:
        # First hop is the real client when the edge proxy appends addresses.
        return xff.split(",")[0].strip()
    return get_remote_address(request)


limiter = Limiter(key_func=_client_ip)

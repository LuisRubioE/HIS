"""
Authentication utilities – JWT via stdlib hmac/hashlib, passwords via passlib pbkdf2_sha256.
"""
import base64
import hashlib
import hmac
import json
import os
import time
from typing import Optional

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from .database import get_db
from . import models

# The JWT signing key. There must be NO usable insecure default in production:
# the built-in fallback below is public (it ships in the repo), so anyone could
# forge admin tokens if it were ever used to sign real sessions.
_INSECURE_SECRET_DEFAULT = "HIS-secret-key-change-in-production-please"
SECRET_KEY = os.getenv("SECRET_KEY") or ""
if not SECRET_KEY or SECRET_KEY == _INSECURE_SECRET_DEFAULT:
    if os.getenv("ENVIRONMENT", "development").lower() == "production":
        raise RuntimeError(
            "SECRET_KEY must be set to a strong, unique value in production. "
            "The built-in default is insecure and publicly known."
        )
    # Development only — allow local runs without configuring the env var.
    SECRET_KEY = SECRET_KEY or _INSECURE_SECRET_DEFAULT

ACCESS_TOKEN_EXPIRE_SECONDS = int(os.getenv("ACCESS_TOKEN_EXPIRE_SECONDS", str(60 * 60 * 24 * 7)))  # 7 days

_COOKIE_NAME = "his_session"

pwd_context = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")
# auto_error=False so we can accept the SSO cookie as a fallback when no
# Authorization header is present (the frontend authenticates via the cookie).
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


# ---- Password ----

def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


# ---- JWT (HS256 via stdlib) ----

def _b64_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _b64_decode(s: str) -> bytes:
    padding = 4 - len(s) % 4
    if padding != 4:
        s += "=" * padding
    return base64.urlsafe_b64decode(s)


def create_access_token(data: dict, expires_in: Optional[int] = None) -> str:
    expires_in = expires_in or ACCESS_TOKEN_EXPIRE_SECONDS
    payload = {**data, "exp": int(time.time()) + expires_in, "iat": int(time.time())}
    header = _b64_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    body = _b64_encode(json.dumps(payload, separators=(",", ":")).encode())
    signing_input = f"{header}.{body}"
    sig = _b64_encode(
        hmac.new(SECRET_KEY.encode(), signing_input.encode(), hashlib.sha256).digest()
    )
    return f"{signing_input}.{sig}"


def decode_access_token(token: str) -> dict:
    try:
        parts = token.split(".")
        if len(parts) != 3:
            raise ValueError("Invalid token structure")
        header_b64, body_b64, sig_b64 = parts
        # Pin the algorithm: we only ever issue HS256. Reject anything else so a
        # future change can't be tricked into alg-confusion / "alg:none".
        header = json.loads(_b64_decode(header_b64))
        if header.get("alg") != "HS256":
            raise ValueError("Unexpected token algorithm")
        signing_input = f"{header_b64}.{body_b64}"
        expected_sig = _b64_encode(
            hmac.new(SECRET_KEY.encode(), signing_input.encode(), hashlib.sha256).digest()
        )
        if not hmac.compare_digest(sig_b64, expected_sig):
            raise ValueError("Invalid signature")
        payload = json.loads(_b64_decode(body_b64))
        if payload.get("exp", 0) < time.time():
            raise ValueError("Token expired")
        return payload
    except Exception as exc:
        raise ValueError(f"Token invalid: {exc}") from exc


# ---- User helpers ----

def get_user_by_email(db: Session, email: str) -> Optional[models.User]:
    return db.query(models.User).filter(models.User.email == email.lower()).first()


def authenticate_user(db: Session, email: str, password: str) -> Optional[models.User]:
    user = get_user_by_email(db, email)
    if not user or not verify_password(password, user.hashed_password):
        return None
    return user


# ---- FastAPI dependencies ----

def _resolve_token(request: Request, bearer_token: Optional[str]) -> Optional[str]:
    """Prefer the SSO cookie (HttpOnly, not JS-readable), fall back to Bearer."""
    return request.cookies.get(_COOKIE_NAME) or bearer_token


# ---- Last seen ----
# Every authenticated request marks users.last_seen_at, at most once a minute
# per member: this process remembers when it last wrote, so most requests do
# not touch the database. It is written on its own connection, so it never
# commits or rolls back anything of the request's own session.
SEEN_EVERY_S = 60
ONLINE_WINDOW_S = 5 * 60
_seen_written: dict = {}


def touch_last_seen(user_id: int) -> None:
    import time
    from datetime import datetime, timezone
    from sqlalchemy import update
    from .database import engine
    now = time.time()
    last = _seen_written.get(user_id)
    if last is not None and 0 <= now - last < SEEN_EVERY_S:
        return
    _seen_written[user_id] = now
    if len(_seen_written) > 5000:   # members who have not come back need not be remembered
        for uid, at in list(_seen_written.items()):
            if now - at >= SEEN_EVERY_S:
                del _seen_written[uid]
    try:
        with engine.begin() as conn:
            conn.execute(update(models.User.__table__)
                         .where(models.User.__table__.c.id == user_id)
                         .values(last_seen_at=datetime.now(timezone.utc)))
    except Exception:
        _seen_written.pop(user_id, None)   # never fail a request over it; try again next time


def get_current_user(
    request: Request,
    token: Optional[str] = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> models.User:
    credentials_exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated or invalid token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    tok = _resolve_token(request, token)
    if not tok:
        raise credentials_exc
    try:
        payload = decode_access_token(tok)
        email: str = payload.get("sub")
        if not email:
            raise credentials_exc
    except ValueError:
        raise credentials_exc

    user = get_user_by_email(db, email)
    if user is None or not user.is_active:
        raise credentials_exc
    # Revocation check: reject tokens issued under an older token_version.
    if int(payload.get("tv", 0)) != int(user.token_version or 0):
        raise credentials_exc
    touch_last_seen(user.id)
    return user


def get_optional_user(
    request: Request,
    token: Optional[str] = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> Optional[models.User]:
    """Like get_current_user but returns None instead of raising when there is
    no valid session. Used by public endpoints that reveal extra fields
    (e.g. contact details) only to authenticated viewers."""
    tok = _resolve_token(request, token)
    if not tok:
        return None
    try:
        payload = decode_access_token(tok)
        email: str = payload.get("sub")
        if not email:
            return None
    except ValueError:
        return None
    user = get_user_by_email(db, email)
    if user is None or not user.is_active:
        return None
    if int(payload.get("tv", 0)) != int(user.token_version or 0):
        return None
    touch_last_seen(user.id)
    return user


def require_admin(current_user: models.User = Depends(get_current_user)) -> models.User:
    if current_user.role != models.UserRole.admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin permissions required",
        )
    return current_user


def require_moderator_or_admin(current_user: models.User = Depends(get_current_user)) -> models.User:
    if current_user.role not in (models.UserRole.admin, models.UserRole.moderator):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Moderator or admin permissions required",
        )
    return current_user

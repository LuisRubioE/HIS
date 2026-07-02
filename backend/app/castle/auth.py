"""
CASTLE authentication dependency.

Accepts credentials in priority order:
  1. HttpOnly cookie 'his_session'  (set by HIS login → SSO)
  2. Authorization: Bearer <token>  (direct API / HIS frontend fallback)

Both carry the same JWT issued by the HIS auth system, so no separate
secret or user table is needed.
"""
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models
from ..auth import decode_access_token, get_user_by_email

COOKIE_NAME = "his_session"

# auto_error=False so we can fall back to the cookie without FastAPI raising 401 first
_bearer = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


def get_castle_user(
    request: Request,
    bearer_token: str | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> models.User:
    """Resolve the current user from cookie (SSO) or Bearer token."""
    token = request.cookies.get(COOKIE_NAME) or bearer_token

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    invalid_exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired session",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_access_token(token)
        email: str = payload.get("sub", "")
        if not email:
            raise ValueError("missing sub claim")
    except ValueError:
        raise invalid_exc

    user = get_user_by_email(db, email)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive",
        )
    # Revocation check: reject tokens issued under an older token_version.
    if int(payload.get("tv", 0)) != int(user.token_version or 0):
        raise invalid_exc
    return user

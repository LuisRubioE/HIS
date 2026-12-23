import secrets
import logging
import os
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models, schemas, skill, auth as auth_utils
from ..email_utils import send_password_reset_email, smtp_config_summary
from ..rate_limit import limiter
from ..audit import log_action

_COOKIE_NAME = "his_session"
_ENV = os.getenv("ENVIRONMENT", "development").lower()
# Secure by default: only plain local development gets a non-Secure cookie
# (browsers reject Secure cookies over http://localhost). Any other environment
# (production, staging, …) forces the Secure flag so the session token is never
# transmitted over plaintext.
_COOKIE_SECURE = _ENV != "development"
_COOKIE_DOMAIN = ".hereistand.app" if _ENV == "production" else None

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["auth"])

RESET_TOKEN_EXPIRE_HOURS = 1


def _issue_session(response: Response, user: models.User) -> str:
    """Create a JWT for the user and set it as the SSO session cookie.

    The token carries the user's current token_version so it can be revoked by
    bumping that value. Returns the raw token.
    """
    token = auth_utils.create_access_token({"sub": user.email, "tv": user.token_version or 0})
    # SSO cookie: shared across hereistand.app and any subdomain.
    # HttpOnly prevents JS access; Secure enforces HTTPS outside local dev.
    response.set_cookie(
        key=_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=_COOKIE_SECURE,
        samesite="lax",
        domain=_COOKIE_DOMAIN,
        max_age=auth_utils.ACCESS_TOKEN_EXPIRE_SECONDS,
    )
    return token


@router.post("/login", response_model=schemas.Token)
@limiter.limit("10/minute")
def login(request: Request, response: Response, data: schemas.UserLogin, db: Session = Depends(get_db)):
    user = auth_utils.authenticate_user(db, data.email, data.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is disabled")

    user.last_login_at = datetime.now(timezone.utc)
    db.commit()

    token = _issue_session(response, user)
    return {"access_token": token, "token_type": "bearer"}


@router.post("/logout", status_code=204)
def logout(response: Response):
    response.delete_cookie(
        key=_COOKIE_NAME,
        httponly=True,
        secure=_COOKIE_SECURE,
        samesite="lax",
        domain=_COOKIE_DOMAIN,
    )


@router.get("/me", response_model=schemas.UserPublic)
def me(
    current_user: models.User = Depends(auth_utils.get_current_user),
    db: Session = Depends(get_db),
):
    current_user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    out = schemas.UserPublic.model_validate(current_user)
    out.skills = skill.by_user_all(db, [current_user.id]).get(current_user.id, {})
    out.skill_ranks = skill.ranks_for(db, current_user.id)
    return out


@router.post("/forgot-password")
@limiter.limit("5/hour")
def forgot_password(request: Request, data: schemas.ForgotPassword, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.email == data.email.lower()).first()

    # Always return the same message to avoid email enumeration
    ok_msg = {"message": "If an account with that email exists, a reset link has been sent."}

    if not user or not user.is_active:
        return ok_msg

    token = secrets.token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + timedelta(hours=RESET_TOKEN_EXPIRE_HOURS)

    reset_token = models.PasswordResetToken(
        user_id=user.id,
        token=token,
        expires_at=expires_at,
    )
    db.add(reset_token)
    sent = True
    try:
        send_password_reset_email(user.email, token, user.display_name, user.lang_pref)
    except Exception as e:
        sent = False
        logger.error("Unexpected error sending password reset email to %s: %s", user.email, e)
    log_action(db, user, "Asked for a password reset link", "user", user.id,
               event="password_reset_requested", details={"sent": sent, "by": "self"})
    db.commit()
    return ok_msg


@router.post("/reset-password")
@limiter.limit("10/hour")
def reset_password(request: Request, data: schemas.ResetPassword, db: Session = Depends(get_db)):
    token_obj = db.query(models.PasswordResetToken).filter(
        models.PasswordResetToken.token == data.token,
    ).first()

    if not token_obj:
        raise HTTPException(status_code=400, detail="Invalid reset link. Please request a new one.")

    if token_obj.used:
        raise HTTPException(status_code=400, detail="This reset link has already been used. Please request a new one.")

    # Compare timezone-aware datetimes
    expires = token_obj.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires < datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="Reset link has expired. Please request a new one.")

    user = db.query(models.User).filter(models.User.id == token_obj.user_id).first()
    user.hashed_password = auth_utils.hash_password(data.new_password)
    # Invalidate every outstanding session — a reset often follows a compromise.
    user.token_version = (user.token_version or 0) + 1
    token_obj.used = True
    log_action(db, user, "Set a new password from an emailed link", "user", user.id,
               event="password_set", details={"via": "reset", "by": "self"})
    db.commit()

    return {"message": "Password reset successfully. You can now sign in."}


@router.get("/debug-reset-tokens", include_in_schema=False)
def debug_reset_tokens(
    email: str,
    db: Session = Depends(get_db),
    _: models.User = Depends(auth_utils.require_admin),
):
    """Admin-only: inspect recent reset tokens for a given email."""
    if _ENV == "production":
        raise HTTPException(status_code=404, detail="Not found")
    user = db.query(models.User).filter(models.User.email == email.lower()).first()
    if not user:
        return {"error": "user not found", "email_queried": email.lower()}
    tokens = (
        db.query(models.PasswordResetToken)
        .filter(models.PasswordResetToken.user_id == user.id)
        .order_by(models.PasswordResetToken.created_at.desc())
        .limit(5)
        .all()
    )
    now = datetime.now(timezone.utc)
    return {
        "user_id": user.id,
        "email_in_db": user.email,
        "tokens": [
            {
                "id": t.id,
                "prefix": t.token[:8],
                "used": t.used,
                "expires_at": t.expires_at.isoformat(),
                "expired": (t.expires_at.replace(tzinfo=timezone.utc) if t.expires_at.tzinfo is None else t.expires_at) < now,
                "created_at": t.created_at.isoformat() if t.created_at else None,
            }
            for t in tokens
        ],
    }


@router.get("/smtp-check", include_in_schema=False)
def smtp_check(_: models.User = Depends(auth_utils.require_admin)):
    """Admin-only: returns current SMTP config (no password) for diagnostics."""
    if _ENV == "production":
        raise HTTPException(status_code=404, detail="Not found")
    return smtp_config_summary()


@router.put("/me/password")
def change_password(
    data: schemas.ChangePassword,
    response: Response,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    if not auth_utils.verify_password(data.current_password, current_user.hashed_password):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    current_user.hashed_password = auth_utils.hash_password(data.new_password)
    # Revoke all other sessions, then re-issue this one so the caller stays in.
    current_user.token_version = (current_user.token_version or 0) + 1
    log_action(db, current_user, "Changed own password", "user", current_user.id,
               event="password_set", details={"via": "profile", "by": "self"})
    db.commit()
    db.refresh(current_user)
    _issue_session(response, current_user)
    return {"message": "Password updated successfully"}


@router.post("/logout-all", status_code=204)
def logout_all_devices(
    response: Response,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    """Revoke every active session for the current user (all devices)."""
    current_user.token_version = (current_user.token_version or 0) + 1
    db.commit()
    response.delete_cookie(
        key=_COOKIE_NAME,
        httponly=True,
        secure=_COOKIE_SECURE,
        samesite="lax",
        domain=_COOKIE_DOMAIN,
    )

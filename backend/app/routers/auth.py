import secrets
import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models, schemas, auth as auth_utils
from ..email_utils import send_password_reset_email, smtp_config_summary

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["auth"])

RESET_TOKEN_EXPIRE_HOURS = 1


@router.post("/login", response_model=schemas.Token)
def login(data: schemas.UserLogin, db: Session = Depends(get_db)):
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

    token = auth_utils.create_access_token({"sub": user.email})
    return {"access_token": token, "token_type": "bearer"}


@router.get("/me", response_model=schemas.UserPublic)
def me(
    current_user: models.User = Depends(auth_utils.get_current_user),
    db: Session = Depends(get_db),
):
    current_user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    return current_user


@router.post("/forgot-password")
def forgot_password(data: schemas.ForgotPassword, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.email == data.email.lower()).first()

    # Always return the same message to avoid email enumeration
    ok_msg = {"message": "If an account with that email exists, a reset link has been sent."}

    if not user or not user.is_active:
        logger.warning("forgot_password: user not found or inactive for email=%s", data.email.lower())
        return ok_msg

    token = secrets.token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + timedelta(hours=RESET_TOKEN_EXPIRE_HOURS)

    reset_token = models.PasswordResetToken(
        user_id=user.id,
        token=token,
        expires_at=expires_at,
    )
    db.add(reset_token)
    db.commit()
    logger.warning("[RESET] token created user_id=%s prefix=%s", user.id, token[:8])

    try:
        import os as _os
        _app_url = _os.getenv("APP_URL", "http://localhost:8000").rstrip("/")
        logger.warning("[RESET] link url=%s/?reset_token=%s...", _app_url, token[:8])
        send_password_reset_email(user.email, token, user.display_name)
        logger.warning("[RESET] email sent to %s", user.email)
    except Exception as e:
        logger.error("Unexpected error sending password reset email to %s: %s", user.email, e)
    return ok_msg


@router.post("/reset-password")
def reset_password(data: schemas.ResetPassword, db: Session = Depends(get_db)):
    token_prefix = data.token[:8] if data.token else "(empty)"
    token_len = len(data.token or "")
    logger.warning("[RESET] attempt prefix=%s len=%s", token_prefix, token_len)

    token_obj = db.query(models.PasswordResetToken).filter(
        models.PasswordResetToken.token == data.token,
    ).first()

    if not token_obj:
        # Log all tokens for this prefix to compare
        all_tokens = db.query(models.PasswordResetToken).order_by(
            models.PasswordResetToken.id.desc()
        ).limit(3).all()
        logger.warning("[RESET] NOT FOUND prefix=%s — recent tokens: %s",
            token_prefix,
            [(t.token[:8], t.used, str(t.expires_at)[:19]) for t in all_tokens])
        raise HTTPException(status_code=400, detail="Invalid reset link. Please request a new one.")

    logger.warning("[RESET] found user_id=%s used=%s expires=%s", token_obj.user_id, token_obj.used, token_obj.expires_at)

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
    token_obj.used = True
    db.commit()

    return {"message": "Password reset successfully. You can now sign in."}


@router.get("/debug-reset-tokens", include_in_schema=False)
def debug_reset_tokens(
    email: str,
    db: Session = Depends(get_db),
    _: models.User = Depends(auth_utils.require_admin),
):
    """Admin-only: inspect recent reset tokens for a given email."""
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
    return smtp_config_summary()


@router.put("/me/password")
def change_password(
    data: schemas.ChangePassword,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    if not auth_utils.verify_password(data.current_password, current_user.hashed_password):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    current_user.hashed_password = auth_utils.hash_password(data.new_password)
    db.commit()
    return {"message": "Password updated successfully"}

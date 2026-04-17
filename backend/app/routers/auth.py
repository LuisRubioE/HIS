import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models, schemas, auth as auth_utils
from ..email_utils import send_password_reset_email, smtp_config_summary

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
        return ok_msg

    # Invalidate previous unused tokens
    db.query(models.PasswordResetToken).filter(
        models.PasswordResetToken.user_id == user.id,
        models.PasswordResetToken.used == False,
    ).update({"used": True})

    token = secrets.token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + timedelta(hours=RESET_TOKEN_EXPIRE_HOURS)

    reset_token = models.PasswordResetToken(
        user_id=user.id,
        token=token,
        expires_at=expires_at,
    )
    db.add(reset_token)
    db.commit()

    send_password_reset_email(user.email, token, user.display_name)
    return ok_msg


@router.post("/reset-password")
def reset_password(data: schemas.ResetPassword, db: Session = Depends(get_db)):
    token_obj = db.query(models.PasswordResetToken).filter(
        models.PasswordResetToken.token == data.token,
        models.PasswordResetToken.used == False,
    ).first()

    if not token_obj:
        raise HTTPException(status_code=400, detail="Invalid or expired reset link")

    # Compare timezone-aware datetimes
    expires = token_obj.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires < datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="Reset link has expired")

    user = db.query(models.User).filter(models.User.id == token_obj.user_id).first()
    user.hashed_password = auth_utils.hash_password(data.new_password)
    token_obj.used = True
    db.commit()

    return {"message": "Password reset successfully. You can now sign in."}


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

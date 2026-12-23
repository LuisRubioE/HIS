"""
Registration request router.

Public:
  POST /api/registrations/       — submit a new registration request

Admin:
  GET  /api/admin/registrations/ — list registrations (filter by status)
  POST /api/admin/registrations/{id}/review — approve or reject
"""

import secrets
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models, schemas, auth as auth_utils
from ..email_utils import send_welcome_email
from ..audit import log_action
from ..rate_limit import limiter

logger = logging.getLogger(__name__)

router = APIRouter(tags=["registrations"])

# Password reset token validity when approving a registration (generous window)
_WELCOME_TOKEN_EXPIRE_DAYS = 7


# ---------------------------------------------------------------------------
# Public endpoint
# ---------------------------------------------------------------------------

@router.post("/api/registrations/", status_code=status.HTTP_201_CREATED)
@limiter.limit("5/hour")
def submit_registration(
    request: Request,
    data: schemas.RegistrationRequest,
    db: Session = Depends(get_db),
):
    """Submit a new registration request (public, no auth required)."""
    email_lower = data.email.lower()

    # 1. Email already registered → suggest forgot-password
    existing_email = db.query(models.User).filter(
        models.User.email == email_lower,
    ).first()
    if existing_email:
        raise HTTPException(
            status_code=409,
            detail="This email is already registered. Use Forgot Password if you haven't set a password yet.",
        )

    # 2. Pending request with same email
    existing_pending = db.query(models.PendingRegistration).filter(
        models.PendingRegistration.email == email_lower,
        models.PendingRegistration.status == "pending",
    ).first()
    if existing_pending:
        raise HTTPException(
            status_code=409,
            detail="A registration request for this email is already pending review.",
        )

    # 3. Name already taken → player may have forgotten their email
    existing_name = db.query(models.User).filter(
        models.User.first_name.ilike(data.first_name.strip()),
        models.User.last_name.ilike(data.last_name.strip()),
    ).first()
    if existing_name:
        raise HTTPException(
            status_code=409,
            detail=(
                "A user with this name is already registered. "
                "If this is you, use Forgot Password to recover access. "
                "If you don't remember the email linked to your account, "
                "please contact an administrator through the WhatsApp group."
            ),
        )

    # Get client IP
    ip = request.headers.get("X-Forwarded-For", request.client.host if request.client else None)
    if ip:
        ip = ip.split(",")[0].strip()

    reg = models.PendingRegistration(
        first_name=data.first_name.strip(),
        last_name=data.last_name.strip(),
        email=email_lower,
        phone=data.phone.strip(),
        city_id=data.city_id,
        country=data.country.upper() if data.country else None,
        birth_date=data.birth_date,
        bio=data.bio,
        ip_address=ip,
        lang_pref=data.lang_pref,
    )
    db.add(reg)
    db.flush()  # get reg.id before commit

    # Notify all admins
    admins = db.query(models.User).filter(
        models.User.role == models.UserRole.admin,
        models.User.is_active.is_(True),
    ).all()
    for admin in admins:
        db.add(models.Notification(
            user_id=admin.id,
            type="new_registration",
            message=f"New registration request from {reg.first_name} {reg.last_name}",
            entity_type="pending_registration",
            entity_id=reg.id,
        ))
    log_action(db, None, f"Asked to join the federation ({reg.email})", "pending_registration", reg.id,
               actor_name=f"{reg.first_name} {reg.last_name}".strip(), event="registration_requested",
               details={"by": "self", "registration": {
                   "first_name": reg.first_name, "last_name": reg.last_name, "email": reg.email, "phone": reg.phone,
                   "country": reg.country, "city": reg.city_obj.name if reg.city_obj else None,
                   "birth_date": reg.birth_date.isoformat() if reg.birth_date else None, "bio": reg.bio, "ip": ip}})

    db.commit()
    logger.info("New registration request #%d from %s", reg.id, email_lower)
    return {"message": "Registration submitted. You will receive an email once approved."}


# ---------------------------------------------------------------------------
# Admin endpoints
# ---------------------------------------------------------------------------

@router.get("/api/admin/registrations/", response_model=list[schemas.RegistrationOut])
def list_registrations(
    status_filter: Optional[str] = "pending",
    db: Session = Depends(get_db),
    _: models.User = Depends(auth_utils.require_admin),
):
    """List registration requests, filtered by status."""
    q = db.query(models.PendingRegistration)
    if status_filter and status_filter != "all":
        q = q.filter(models.PendingRegistration.status == status_filter)
    regs = q.order_by(models.PendingRegistration.created_at.desc()).all()
    return regs


@router.post("/api/admin/registrations/{reg_id}/review", response_model=schemas.RegistrationOut)
def review_registration(
    reg_id: int,
    data: schemas.RegistrationReview,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.require_admin),
):
    """Approve or reject a registration request."""
    reg = db.query(models.PendingRegistration).filter(
        models.PendingRegistration.id == reg_id,
    ).first()
    if not reg:
        raise HTTPException(status_code=404, detail="Registration not found.")
    if reg.status != "pending":
        raise HTTPException(status_code=409, detail=f"Registration is already {reg.status}.")

    now = datetime.now(timezone.utc)

    if data.action == "approve":
        import os

        # Apply admin overrides (if provided) over the submitted data
        first_name = (data.first_name or "").strip() or reg.first_name
        last_name  = (data.last_name  or "").strip() or reg.last_name
        email      = (data.email      or "").strip().lower() or reg.email
        phone      = (data.phone      or "").strip() or reg.phone
        country    = (data.country    or "").strip().upper() or reg.country
        bio        = data.bio if data.bio is not None else reg.bio

        # Double-check no user with this email was created in the meantime
        if db.query(models.User).filter(models.User.email == email).first():
            raise HTTPException(
                status_code=409,
                detail="A user with this email was already created.",
            )

        # Create a temporary random password (user will set their own via reset link)
        temp_password = secrets.token_urlsafe(12)
        hashed_pw = auth_utils.hash_password(temp_password)

        new_user = models.User(
            first_name=first_name,
            last_name=last_name,
            email=email,
            hashed_password=hashed_pw,
            phone=phone,
            country=country or None,
            birth_date=reg.birth_date,
            bio=bio,
            city_id=reg.city_id,
            lang_pref=reg.lang_pref,
            is_active=True,
            role=models.UserRole.player,
        )
        db.add(new_user)
        db.flush()  # get new_user.id

        # Timezone from city if available
        if reg.city_id and reg.city_obj:
            new_user.timezone      = reg.city_obj.tz
            new_user.timezone_iana = reg.city_obj.tz_iana

        # Create password-set token (7 days)
        token_str = secrets.token_urlsafe(32)
        expires_at = now + timedelta(days=_WELCOME_TOKEN_EXPIRE_DAYS)
        reset_token = models.PasswordResetToken(
            user_id=new_user.id,
            token=token_str,
            expires_at=expires_at,
        )
        db.add(reset_token)

        # Mark registration approved
        reg.status         = "approved"
        reg.reviewed_by_id = current_user.id
        reg.reviewed_at    = now
        if data.admin_notes:
            reg.admin_notes = data.admin_notes

        log_action(db, current_user,
                   f"Approved registration from {first_name} {last_name} ({email}); new user #{new_user.id} created",
                   "user", new_user.id, event="approved", details={"registration_id": reg.id, "email": email})
        db.commit()

        # Send welcome email (use the final email/name after overrides)
        app_url = os.getenv("APP_URL", "http://localhost:8000").rstrip("/")
        set_password_url = f"{app_url}/?reset_token={token_str}"
        sent = True
        try:
            send_welcome_email(email, f"{first_name} {last_name}", set_password_url, reg.lang_pref)
        except Exception as e:
            sent = False
            logger.error("Failed to send welcome email to %s: %s", email, e)
        log_action(db, None, f"Welcome email to {email}" + ("" if sent else " could not be sent"), "user", new_user.id,
                   event="welcome_sent", details={"sent": sent})
        db.commit()

        logger.info(
            "Registration #%d approved by admin #%d; new user #%d created",
            reg_id, current_user.id, new_user.id,
        )

    else:  # reject
        reg.status         = "rejected"
        reg.admin_notes    = data.admin_notes
        reg.reviewed_by_id = current_user.id
        reg.reviewed_at    = now
        log_action(db, current_user,
                   f"Rejected registration from {reg.first_name} {reg.last_name} ({reg.email})",
                   "pending_registration", reg.id, event="rejected",
                   details={"reason": (data.admin_notes or "").strip() or None,
                            "name": f"{reg.first_name} {reg.last_name}".strip(), "email": reg.email})
        db.commit()
        logger.info("Registration #%d rejected by admin #%d", reg_id, current_user.id)

    db.refresh(reg)
    return reg

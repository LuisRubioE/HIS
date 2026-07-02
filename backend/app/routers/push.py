"""Web Push subscription management + diagnostic endpoints."""
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models, auth as auth_utils, push_utils
from ..rate_limit import limiter

router = APIRouter(prefix="/api/push", tags=["push"])


class PushKeys(BaseModel):
    p256dh: str
    auth: str


class PushSubscribeIn(BaseModel):
    endpoint: str
    keys: PushKeys


class PushUnsubscribeIn(BaseModel):
    endpoint: str


class PushSubscriptionOut(BaseModel):
    id: int
    endpoint: str
    user_agent: Optional[str]
    created_at: datetime
    last_used_at: Optional[datetime]

    class Config:
        from_attributes = True


@router.get("/vapid-public-key")
def get_vapid_public_key():
    import os
    pub  = os.getenv("VAPID_PUBLIC_KEY")
    priv = os.getenv("VAPID_PRIVATE_KEY")
    subj = os.getenv("VAPID_SUBJECT")
    missing = [n for n, v in [("VAPID_PUBLIC_KEY", pub),
                              ("VAPID_PRIVATE_KEY", priv),
                              ("VAPID_SUBJECT", subj)] if not v]
    if missing:
        raise HTTPException(503, f"Missing env var(s): {', '.join(missing)}")
    return {"public_key": pub}


@router.post("/subscribe", response_model=PushSubscriptionOut)
def subscribe(
    data: PushSubscribeIn,
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    if not push_utils.is_configured():
        raise HTTPException(503, "Push is not configured on this server")

    ua = (request.headers.get("user-agent") or "")[:200]

    existing = db.query(models.PushSubscription).filter(
        models.PushSubscription.endpoint == data.endpoint,
    ).first()

    if existing and existing.user_id == current_user.id:
        # Same user re-subscribing on the same device — just refresh the keys.
        existing.p256dh_key = data.keys.p256dh
        existing.auth_key   = data.keys.auth
        existing.user_agent = ua
        db.commit()
        db.refresh(existing)
        return existing

    if existing:
        # Endpoint currently registered to a DIFFERENT user. Do not silently
        # re-assign it (that would let anyone who learns another user's push
        # endpoint hijack their notifications). Retire the old row and create a
        # fresh subscription owned by the caller — this device is now theirs.
        db.delete(existing)
        db.flush()

    sub = models.PushSubscription(
        user_id    = current_user.id,
        endpoint   = data.endpoint,
        p256dh_key = data.keys.p256dh,
        auth_key   = data.keys.auth,
        user_agent = ua,
    )
    db.add(sub)
    db.commit()
    db.refresh(sub)
    return sub


@router.delete("/subscribe")
def unsubscribe(
    data: PushUnsubscribeIn,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    deleted = db.query(models.PushSubscription).filter(
        models.PushSubscription.endpoint == data.endpoint,
        models.PushSubscription.user_id  == current_user.id,
    ).delete(synchronize_session=False)
    db.commit()
    return {"deleted": deleted}


@router.get("/subscriptions", response_model=List[PushSubscriptionOut])
def list_my_subscriptions(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    return db.query(models.PushSubscription).filter(
        models.PushSubscription.user_id == current_user.id,
    ).order_by(models.PushSubscription.created_at.desc()).all()


@router.post("/test")
@limiter.limit("10/hour")
def send_test_push(
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    delivered = push_utils.send_push_to_user(
        db, current_user.id,
        title="Here I Stand — test",
        body="If you can read this, push notifications are working on this device.",
        url="/",
    )
    return {"delivered": delivered}

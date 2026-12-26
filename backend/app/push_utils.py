"""
Web Push utilities for Here I Stand.

Reads VAPID keys from env vars: VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY, VAPID_SUBJECT.

Send a push to a user:
    push_utils.send_push_to_user(db, user_id, title, body, url="/castle/games/42")

The Push Service (FCM / Mozilla autopush / etc.) is contacted over HTTPS, which
Railway allows. Dead subscriptions (HTTP 404/410) are auto-purged from the DB.
"""
import os
import json
import logging
import re
from datetime import datetime, timezone
from typing import Callable, Optional

from sqlalchemy.orm import Session
from pywebpush import webpush, WebPushException

from . import i18n, models

logger = logging.getLogger(__name__)


def _vapid_claims() -> dict:
    return {"sub": os.getenv("VAPID_SUBJECT", "mailto:admin@example.com")}


def _vapid_private_key() -> Optional[str]:
    return os.getenv("VAPID_PRIVATE_KEY")


def vapid_public_key() -> Optional[str]:
    return os.getenv("VAPID_PUBLIC_KEY")


def is_configured() -> bool:
    return bool(vapid_public_key() and _vapid_private_key())


# How long the push service keeps what a phone that is off or asleep has not taken yet. The library's
# own default is 0, "deliver now or forget it": a player whose phone slept never heard of their turn.
TTL_SECONDS = 3 * 86400


def _headers(payload: dict) -> dict:
    """A silent one may wait for the phone to wake; of those with the same tag not delivered
    yet, only the last is kept (RFC 8030, 5.3 and 5.4)."""
    h = {"Urgency": "low" if payload.get("silent") else "high"}
    if payload.get("tag"):
        h["Topic"] = re.sub(r"[^A-Za-z0-9_-]", "", str(payload["tag"]))[:32]
    return h


def _send_one(sub: models.PushSubscription, payload: dict) -> tuple[bool, Optional[int]]:
    """Returns (success, http_status_code or None)."""
    try:
        webpush(
            subscription_info={
                "endpoint": sub.endpoint,
                "keys": {"p256dh": sub.p256dh_key, "auth": sub.auth_key},
            },
            data=json.dumps(payload),
            vapid_private_key=_vapid_private_key(),
            vapid_claims=_vapid_claims(),
            timeout=10,
            ttl=TTL_SECONDS,
            headers=_headers(payload),
        )
        return True, None
    except WebPushException as e:
        status = getattr(e.response, "status_code", None) if e.response is not None else None
        return False, status
    except Exception as e:
        logger.warning("Unexpected push error to endpoint=%s: %s", sub.endpoint[:60], e)
        return False, None


def _in_their_language(db: Session, user_id: int, title: str, body: str, localize) -> tuple[str, str]:
    """The title and body for a member who chose another language; the English if anything fails."""
    try:
        lang = db.query(models.User.lang_pref).filter(models.User.id == user_id).scalar()
        if not lang or lang == "en":
            return title, body
        return localize(lang) if localize else (i18n.text(lang, title), i18n.text(lang, body))
    except Exception as e:
        logger.warning("Push to user_id=%s goes in English: %s", user_id, e)
        return title, body


def send_push_to_user(
    db: Session,
    user_id: int,
    title: str,
    body: str,
    url: Optional[str] = None,
    commit: bool = True,
    localize: Optional[Callable[[str], tuple[str, str]]] = None,
    extra: Optional[dict] = None,
) -> int:
    """Send a push to every active subscription of a user.
    Auto-purges subscriptions that return 404/410. Returns the count delivered.

    commit=False: the housekeeping rides on the caller's transaction. Never call it
    inside a game command: CASTLE notes what to tell and sends it after the commit,
    with a session of its own (castle/push_queue.py).

    extra: more of the payload for the service worker (static/sw.js): tag (the
    notification it replaces), silent, renotify.

    title and body are English; a member who chose another language gets
    localize(lang) → (title, body), by default the hub's dictionary (i18n.py).
    """
    if not is_configured():
        logger.warning("Push not configured (VAPID env vars missing). Skipping.")
        return 0

    subs = db.query(models.PushSubscription).filter(
        models.PushSubscription.user_id == user_id
    ).all()
    if not subs:
        return 0

    title, body = _in_their_language(db, user_id, title, body, localize)
    payload = {"title": title, "body": body}
    if url:
        payload["url"] = url
    if extra:
        payload.update(extra)

    delivered = 0
    to_delete: list[int] = []
    for sub in subs:
        ok, status = _send_one(sub, payload)
        if ok:
            delivered += 1
            sub.last_used_at = datetime.now(timezone.utc)
        elif status in (404, 410):
            to_delete.append(sub.id)
            logger.info("Pruning dead push subscription id=%s (HTTP %s)", sub.id, status)

    if to_delete:
        db.query(models.PushSubscription).filter(
            models.PushSubscription.id.in_(to_delete)
        ).delete(synchronize_session=False)

    if not commit:
        return delivered
    try:
        db.commit()
    except Exception as e:
        logger.warning("Could not commit push housekeeping: %s", e)
        db.rollback()

    return delivered

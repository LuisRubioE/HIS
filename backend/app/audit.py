from sqlalchemy.orm import Session
from typing import Any, Optional
from . import models


def log_action(
    db: Session,
    user: Optional[models.User],
    action: str,
    entity_type: Optional[str] = None,
    entity_id: Optional[int] = None,
    actor_name: Optional[str] = None,
    event: Optional[str] = None,
    details: Optional[dict] = None,
) -> None:
    """Append an audit entry to the session (caller must commit).

    `action` is the sentence; `event` the entry's type when it has one
    (registration_requested, approved, rejected, user_created, role_changed,
    flag_changed, profile_edited, suspended, reactivated, deleted,
    password_reset_requested, password_set, welcome_sent) and `details` what
    else it says, e.g. {"field": "role", "from": "player", "to": "moderator"}.
    `actor_name` names who did it when that is not a member (an applicant)."""
    db.add(models.AuditLog(
        user_id=user.id if user else None,
        user_name=user.display_name if user else actor_name,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        event=event,
        details=details,
    ))


def _plain(v: Any):
    if v is None or v == "":
        return None
    if hasattr(v, "value"):          # enums
        return v.value
    if hasattr(v, "isoformat"):      # dates
        return v.isoformat()
    return v


# A field's event: the flag and the role have their own, the rest is a profile edit.
_FIELD_EVENT = {"country": "flag_changed", "role": "role_changed"}
FIELD_LABEL = {"first_name": "first name", "last_name": "last name", "email": "email", "phone": "phone",
               "country": "flag", "role": "role", "birth_date": "date of birth", "bio": "bio", "city": "city"}


def log_field_changes(db: Session, actor: Optional[models.User], account: models.User,
                      before: dict, after: dict, own: bool = False) -> list:
    """One entry per field that changed, with its value before and after
    (the bio is not copied: only that it changed). Returns the fields."""
    changed = []
    for field, old in before.items():
        new = after.get(field)
        if _plain(old) == _plain(new):
            continue
        changed.append(field)
        label = FIELD_LABEL.get(field, field)
        quiet = field == "bio"
        d = {"field": field, "from": None if quiet else _plain(old), "to": None if quiet else _plain(new)}
        if own:
            d["by"] = "self"
        who = "own" if own else f"{account.display_name}'s"
        text = (f"Changed {who} {label}" if quiet
                else f"Changed {who} {label}: {_plain(old) or '(empty)'} → {_plain(new) or '(empty)'}")
        log_action(db, actor, text, "user", account.id, event=_FIELD_EVENT.get(field, "profile_edited"), details=d)
    return changed

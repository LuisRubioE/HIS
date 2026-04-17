from sqlalchemy.orm import Session
from typing import Optional
from . import models


def log_action(
    db: Session,
    user: Optional[models.User],
    action: str,
    entity_type: Optional[str] = None,
    entity_id: Optional[int] = None,
) -> None:
    """Append an audit entry to the session (caller must commit)."""
    db.add(models.AuditLog(
        user_id=user.id if user else None,
        user_name=user.display_name if user else None,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
    ))

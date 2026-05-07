from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import desc
from typing import List

from ..database import get_db
from .. import models, schemas, auth as auth_utils

router = APIRouter(prefix="/api/admin/log", tags=["admin-log"])


@router.get("/", response_model=List[schemas.AuditLogEntry])
def list_audit_log(
    limit: int = Query(500, le=1000),
    offset: int = 0,
    db: Session = Depends(get_db),
    _admin: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    return (
        db.query(models.AuditLog)
        .order_by(desc(models.AuditLog.created_at))
        .offset(offset)
        .limit(limit)
        .all()
    )

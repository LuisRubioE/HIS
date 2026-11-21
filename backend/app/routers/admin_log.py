from datetime import date, datetime, time, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, func, or_
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models, schemas, auth as auth_utils

router = APIRouter(prefix="/api/admin/log", tags=["admin-log"])

# What an entry is about (audit_logs.entity_type). "other" is an entry with none.
KINDS = ("game", "tournament", "user", "pending_registration", "lobby_table", "achievement", "import", "other")


def _filtered(db: Session, kind: Optional[str], actor: Optional[int], q: Optional[str],
              since: Optional[date], until: Optional[date], entity_id: Optional[int]):
    A = models.AuditLog
    query = db.query(A)
    if kind == "other":
        query = query.filter(A.entity_type.is_(None))
    elif kind:
        query = query.filter(A.entity_type == kind)
    if entity_id is not None:
        query = query.filter(A.entity_id == entity_id)
    if actor is not None:
        query = query.filter(A.user_id == actor) if actor > 0 else query.filter(A.user_id.is_(None))
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.filter(or_(A.action.ilike(like), A.user_name.ilike(like)))
    if since:
        query = query.filter(A.created_at >= datetime.combine(since, time.min, tzinfo=timezone.utc))
    if until:
        query = query.filter(A.created_at < datetime.combine(until + timedelta(days=1), time.min, tzinfo=timezone.utc))
    return query


@router.get("/")
def list_audit_log(
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    kind: Optional[str] = None,
    actor: Optional[int] = Query(None, description="user id; 0 = done by the system"),
    q: Optional[str] = None,
    since: Optional[date] = None,
    until: Optional[date] = None,
    entity_id: Optional[int] = None,
    db: Session = Depends(get_db),
    _admin: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    """The log, newest first, filtered by what it is about, who did it, words
    in it and dates; `total` counts every entry the filters match."""
    query = _filtered(db, kind, actor, q, since, until, entity_id)
    total = query.count()
    rows = query.order_by(desc(models.AuditLog.created_at), desc(models.AuditLog.id)).offset(offset).limit(limit).all()
    return {"total": total, "entries": [schemas.AuditLogEntry.model_validate(r) for r in rows]}


@router.get("/facets")
def log_facets(db: Session = Depends(get_db), _admin: models.User = Depends(auth_utils.require_moderator_or_admin)):
    """What the filters offer: who appears in the log and how many entries of each kind."""
    A = models.AuditLog
    actors = (db.query(A.user_id, func.max(A.user_name), func.count(A.id))
              .group_by(A.user_id).order_by(func.count(A.id).desc()).all())
    kinds = dict(db.query(func.coalesce(A.entity_type, "other"), func.count(A.id))
                 .group_by(func.coalesce(A.entity_type, "other")).all())
    return {
        "actors": [{"id": uid or 0, "name": name or "System", "count": n} for uid, name, n in actors],
        "kinds": {k: kinds.get(k, 0) for k in KINDS} | {k: v for k, v in kinds.items() if k not in KINDS},
        "total": sum(kinds.values()),
    }

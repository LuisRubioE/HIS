"""The activity log of the admin area (/log), modelled on the User log of
/play: each entry with its type, the account or thing it concerns, who did it
and what else it says; filtered by type, by account, by who did it and by
dates; newest first, 50 at a time."""
from datetime import date, datetime, time, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, func, or_
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models, auth as auth_utils

router = APIRouter(prefix="/api/admin/log", tags=["admin-log"])

# The typed entries (audit_logs.event) ...
EVENTS = ("registration_requested", "approved", "rejected", "welcome_sent", "user_created", "suspended",
          "reactivated", "deleted", "password_set", "password_reset_requested", "role_changed",
          "flag_changed", "profile_edited")
# ... and the rest, by what they are about (audit_logs.entity_type).
KINDS = ("game", "tournament", "lobby_table", "achievement", "import", "user", "pending_registration")


def _day_start(d: date) -> datetime:
    return datetime.combine(d, time.min, tzinfo=timezone.utc)


def _users_matching(db: Session, text: str) -> list:
    """Accounts a search names: by number (#12 or 12), or words in the name or email."""
    s = text.strip().lstrip("#")
    if s.isdigit():
        return [int(s)]
    like = f"%{s}%"
    full = func.concat(models.User.first_name, " ", models.User.last_name)
    return [i for (i,) in db.query(models.User.id).filter(or_(full.ilike(like), models.User.email.ilike(like))).all()]


def _filtered(db: Session, type_: Optional[str], user: Optional[str], actor: Optional[str],
              since: Optional[date], until: Optional[date]):
    A = models.AuditLog
    q = db.query(A)
    if type_ in EVENTS:
        q = q.filter(A.event == type_)
    elif type_ in KINDS:
        q = q.filter(A.entity_type == type_)
    elif type_ == "other":
        q = q.filter(A.entity_type.is_(None), A.event.is_(None))
    if user and user.strip():
        ids = _users_matching(db, user)
        s = user.strip().lstrip("#")
        regs = [] if s.isdigit() else [i for (i,) in db.query(models.PendingRegistration.id).filter(or_(
            func.concat(models.PendingRegistration.first_name, " ", models.PendingRegistration.last_name).ilike(f"%{s}%"),
            models.PendingRegistration.email.ilike(f"%{s}%"))).all()]
        q = q.filter(or_(
            (A.entity_type == "user") & A.entity_id.in_(ids or [-1]),
            (A.entity_type == "pending_registration") & A.entity_id.in_(regs or [-1]),
        ))
    if actor and actor.strip():
        a = actor.strip()
        if a.lower() in ("system", "0"):
            q = q.filter(A.user_id.is_(None))
        else:
            ids = _users_matching(db, a)
            q = q.filter(or_(A.user_id.in_(ids or [-1]), A.user_name.ilike(f"%{a}%")))
    if since:
        q = q.filter(A.created_at >= _day_start(since))
    if until:
        q = q.filter(A.created_at < _day_start(until + timedelta(days=1)))
    return q


def _subjects(db: Session, rows) -> dict:
    """What each entry concerns, with a name and an address: {(type, id): {...}}."""
    want: dict = {}
    for r in rows:
        if r.entity_type and r.entity_id:
            want.setdefault(r.entity_type, set()).add(r.entity_id)
    out = {}
    if want.get("user"):
        for u in db.query(models.User).filter(models.User.id.in_(want["user"])).all():
            out[("user", u.id)] = {"name": u.display_name, "country": u.country, "link": f"/players/{u.id}"}
    if want.get("pending_registration"):
        for g in db.query(models.PendingRegistration).filter(models.PendingRegistration.id.in_(want["pending_registration"])).all():
            out[("pending_registration", g.id)] = {"name": f"{g.first_name} {g.last_name}".strip(), "country": g.country,
                                                    "link": "/registrations", "status": g.status}
    if want.get("tournament"):
        for t in db.query(models.Tournament).filter(models.Tournament.id.in_(want["tournament"])).all():
            out[("tournament", t.id)] = {"name": t.name, "link": f"/tournaments/{t.id}"}
    if want.get("game"):
        for g in db.query(models.Game).filter(models.Game.id.in_(want["game"])).all():
            label = f"{(g.game_type or 'his').upper()} " + (g.external_id or f"#{g.id}")
            out[("game", g.id)] = {"name": label, "link": f"/games/{g.id}"}
    if want.get("achievement"):
        for a in db.query(models.Achievement).filter(models.Achievement.id.in_(want["achievement"])).all():
            out[("achievement", a.id)] = {"name": a.name, "link": f"/achievements/{a.id}"}
    if want.get("lobby_table"):
        for t in db.query(models.LobbyTable).filter(models.LobbyTable.id.in_(want["lobby_table"])).all():
            out[("lobby_table", t.id)] = {"name": f"Table {t.code}", "link": "/lobby"}
    return out


def _iso(dt):
    if dt is None:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).isoformat()


@router.get("/")
def list_log(
    type: Optional[str] = None,
    user: Optional[str] = Query(None, description="the account it concerns: name, email or number"),
    actor: Optional[str] = Query(None, description="who did it: name, email, number, or 'system'"),
    since: Optional[date] = Query(None, alias="from"),
    until: Optional[date] = Query(None, alias="to"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    _admin: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    q = _filtered(db, type, user, actor, since, until)
    total = q.count()
    rows = q.order_by(desc(models.AuditLog.created_at), desc(models.AuditLog.id)).offset(offset).limit(limit).all()
    subjects = _subjects(db, rows)
    actor_ids = {r.user_id for r in rows if r.user_id}
    actors = {u.id: u for u in db.query(models.User).filter(models.User.id.in_(actor_ids)).all()} if actor_ids else {}
    entries = []
    for r in rows:
        details = r.details or {}
        subj = None
        if r.entity_type:
            subj = {"type": r.entity_type, "id": r.entity_id, **subjects.get((r.entity_type, r.entity_id), {})}
            if "name" not in subj and details.get("name"):      # an account since deleted
                subj["name"] = details["name"]
        a = actors.get(r.user_id)
        entries.append({
            "id": r.id, "at": _iso(r.created_at),
            "type": r.event or r.entity_type or "other", "event": r.event, "kind": r.entity_type,
            "action": r.action, "subject": subj, "details": details,
            "actor": ({"id": a.id, "name": a.display_name, "country": a.country} if a
                      else {"id": r.user_id, "name": r.user_name or f"#{r.user_id}", "country": None} if r.user_id else None),
            "actor_name": None if r.user_id else r.user_name,
        })
    return {"total": total, "entries": entries, "has_more": offset + len(rows) < total}

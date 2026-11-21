"""The administrator's dashboard (/admin): who is online, who was seen lately,
what waits for a decision, the health of the ratings and the members' table.

"Online now" is seen in the last 5 minutes (users.last_seen_at, written by
every authenticated request at most once a minute, app/auth.py)."""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models, auth as auth_utils
from ..castle import models as castle_models

router = APIRouter(prefix="/api/admin/dashboard", tags=["admin-dashboard"])


def _iso(dt):
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def _online(seen, now) -> bool:
    if seen is None:
        return False
    if seen.tzinfo is None:
        seen = seen.replace(tzinfo=timezone.utc)
    return (now - seen).total_seconds() <= auth_utils.ONLINE_WINDOW_S


def _person(u, now):
    return {"id": u.id, "name": u.display_name, "country": u.country, "role": getattr(u.role, "value", u.role),
            "last_seen_at": _iso(u.last_seen_at), "online": _online(u.last_seen_at, now)}


@router.get("/overview")
def overview(db: Session = Depends(get_db), _admin: models.User = Depends(auth_utils.require_admin)):
    now = datetime.now(timezone.utc)
    users = db.query(models.User).all()
    active = [u for u in users if u.is_active]
    seen = sorted((u for u in active if u.last_seen_at), key=lambda u: _iso(u.last_seen_at), reverse=True)
    online = [u for u in seen if _online(u.last_seen_at, now)]
    month_ago = now - timedelta(days=30)

    def avg(attr):
        return round(sum(getattr(u, attr) for u in users) / len(users), 2) if users else None

    pending = (db.query(models.PendingRegistration)
               .filter(models.PendingRegistration.status == "pending")
               .order_by(models.PendingRegistration.created_at).all())

    games_running = db.query(func.count(models.Game.id)).filter(
        models.Game.status.in_([models.GameStatus.pending, models.GameStatus.in_progress])).scalar() or 0
    games_month = db.query(func.count(models.Game.id)).filter(
        models.Game.status == models.GameStatus.completed, models.Game.completed_at >= month_ago).scalar() or 0

    cg = castle_models.CastleGame
    castle_active = db.query(cg).filter(cg.status == "active", cg.deleted_at.is_(None)).all()
    last = {}
    if castle_active:
        rows = (db.query(castle_models.CastleActionLog.game_id, func.max(castle_models.CastleActionLog.created_at))
                .filter(castle_models.CastleActionLog.game_id.in_([g.id for g in castle_active]))
                .group_by(castle_models.CastleActionLog.game_id).all())
        last = {gid: at for gid, at in rows}
    week_ago = now - timedelta(days=7)

    def recent_move(g):
        at = last.get(g.id)
        if at is None:
            return False
        if at.tzinfo is None:
            at = at.replace(tzinfo=timezone.utc)
        return at >= week_ago

    return {
        "online_window_minutes": auth_utils.ONLINE_WINDOW_S // 60,
        "online": [_person(u, now) for u in online],
        "recent": [_person(u, now) for u in seen[:10]],
        "members": {
            "active": len(active), "inactive": len(users) - len(active), "total": len(users),
            "new_30d": sum(1 for u in users if u.created_at and _iso(u.created_at) >= _iso(month_ago)),
            "seen_30d": sum(1 for u in seen if _iso(u.last_seen_at) >= _iso(month_ago)),
        },
        "pending": [{"id": r.id, "name": f"{r.first_name} {r.last_name}".strip(), "country": r.country,
                     "city": r.city, "created_at": _iso(r.created_at)} for r in pending],
        "ratings": {"his": avg("elo_rating"), "vq": avg("elo_rating_vq"), "tm": avg("elo_rating_tm"), "users": len(users)},
        "games": {"running": games_running, "completed_30d": games_month},
        "castle": {"active": len(castle_active), "moved_7d": sum(1 for g in castle_active if recent_move(g))},
    }


@router.get("/users")
def users_table(db: Session = Depends(get_db), _admin: models.User = Depends(auth_utils.require_admin)):
    """Every account, with what the table shows, sorts and searches on."""
    now = datetime.now(timezone.utc)
    tourn = dict(db.query(models.TournamentPlayer.user_id, func.count(models.TournamentPlayer.id))
                 .group_by(models.TournamentPlayer.user_id).all())
    out = []
    for u in db.query(models.User).all():
        out.append({
            "id": u.id, "name": u.display_name, "first_name": u.first_name, "last_name": u.last_name,
            "email": u.email, "phone": u.phone, "country": u.country, "city": u.city,
            "role": getattr(u.role, "value", u.role), "is_active": u.is_active,
            "games": {"his": u.games_played, "vq": u.games_played_vq, "tm": u.games_played_tm},
            "games_total": u.games_played + u.games_played_vq + u.games_played_tm,
            "tournaments": tourn.get(u.id, 0),
            "last_seen_at": _iso(u.last_seen_at), "last_login_at": _iso(u.last_login_at),
            "online": _online(u.last_seen_at, now), "created_at": _iso(u.created_at),
        })
    return out

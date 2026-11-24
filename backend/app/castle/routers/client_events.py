"""Problems that would otherwise go unseen (castle/client_events.py).

POST /api/castle/client-events            a page reports a script error or a failed save
GET  /api/castle/admin/client-events      the admin reads them (all games, or one);
                                          a game's moderator reads that game's
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ...database import get_db
from ... import models as his_models
from ..auth import get_castle_user
from .. import models as castle_models
from ..client_events import KINDS, record
from ..client_version import HEADER_CLIENT

router = APIRouter(prefix="/api/castle", tags=["castle"])


class ClientEventIn(BaseModel):
    kind: str
    message: str
    game_id: Optional[int] = None
    detail: Optional[Dict[str, Any]] = None


@router.post("/client-events", status_code=201)
def report_client_event(
    data: ClientEventIn,
    request: Request,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    kind = data.kind if data.kind in KINDS - {"stale_client", "map_guard", "rule_warning"} else "js_error"
    detail = dict(data.detail or {})
    detail.setdefault("user_agent", request.headers.get("user-agent", "")[:300])
    ev = record(db, kind, data.message, user_id=current_user.id, game_id=data.game_id,
                version=request.headers.get(HEADER_CLIENT), detail=detail)
    db.commit()
    return {"ok": True, "id": ev.id if ev else None}


@router.get("/admin/client-events")
def list_client_events(
    game_id: Optional[int] = Query(None),
    kind: Optional[str] = Query(None),
    limit: int = Query(200, ge=1, le=1000),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
) -> List[dict]:
    is_admin = current_user.role == his_models.UserRole.admin
    if not is_admin:
        mod = game_id is not None and db.query(castle_models.CastleGamePlayer).filter(
            castle_models.CastleGamePlayer.game_id == game_id,
            castle_models.CastleGamePlayer.user_id == current_user.id,
            castle_models.CastleGamePlayer.faction == "moderator").first()
        if not mod:
            raise HTTPException(403, "Only the admin, or a game's moderator for that game")
    q = db.query(castle_models.CastleClientEvent)
    if game_id is not None:
        q = q.filter(castle_models.CastleClientEvent.game_id == game_id)
    if kind:
        q = q.filter(castle_models.CastleClientEvent.kind == kind)
    rows = q.order_by(castle_models.CastleClientEvent.last_at.desc(), castle_models.CastleClientEvent.id.desc()).limit(limit).all()
    users = {u.id: u for u in db.query(his_models.User).filter(
        his_models.User.id.in_({r.user_id for r in rows if r.user_id}))} if rows else {}
    seats = {}
    gids = {r.game_id for r in rows if r.game_id}
    if gids:
        for p in db.query(castle_models.CastleGamePlayer).filter(castle_models.CastleGamePlayer.game_id.in_(gids)):
            seats.setdefault((p.game_id, p.user_id), []).append(p.faction)
    games = {g.id: g for g in db.query(castle_models.CastleGame).filter(castle_models.CastleGame.id.in_(gids))} if gids else {}
    out = []
    for r in rows:
        u = users.get(r.user_id)
        g = games.get(r.game_id)
        out.append({
            "id": r.id, "kind": r.kind, "message": r.message, "count": r.count,
            "first_at": r.first_at.isoformat() if r.first_at else None,
            "last_at": r.last_at.isoformat() if r.last_at else None,
            "game_id": r.game_id, "game_name": g.name if g else None, "game_type": g.game_type_code if g else None,
            "user": (u.display_name if u else None), "factions": seats.get((r.game_id, r.user_id), []),
            "client_version": r.client_version, "detail": r.detail or {},
        })
    return out

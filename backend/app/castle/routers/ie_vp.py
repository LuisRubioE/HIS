"""Imperial Elegy, phase IE-8: victory points (castle/games/ie/victory.py, victory_db.py;
docs/CASTLE_IE_REGLAS_DISENO.md, section 7, IE-8).

  GET  /games/{id}/ie/vp          each power's VP worked out from the map and its National
                                  Goals, against the VP track (a player sees only the NGs he
                                  may see; the moderator, all)
  POST /games/{id}/ie/vp/apply    the moderator: the VP markers to the computed VP

Games without the sequence of play (ie_seq): {"on": false}, and the POST is refused.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ...database import get_db
from ... import models as his_models
from ..auth import get_castle_user
from .. import acting, models as castle_models
from ..games.ie import victory_db as IEV

router = APIRouter(prefix="/api/castle", tags=["castle-ie-vp"])


def _ie_game(db: Session, game_id: int) -> castle_models.CastleGame:
    game = db.query(castle_models.CastleGame).filter(castle_models.CastleGame.id == game_id).first()
    if not game:
        raise HTTPException(404, "Game not found")
    if game.game_type_code != "ie":
        raise HTTPException(400, "Imperial Elegy only")
    return game


@router.get("/games/{game_id}/ie/vp")
def ie_vp(game_id: int, db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user)):
    """The VP breakdown. The viewer's own powers' NGs and the revealed ones are counted;
    another power's secret NG is only counted as hidden (P13)."""
    game = _ie_game(db, game_id)
    mod = acting.is_moderator(game, current_user.id)
    see = None if mod else {p.faction for p in game.players if p.user_id == current_user.id and p.status == "confirmed"}
    out = IEV.report(db, game, see)
    if out.get("on"):
        out["can_apply"] = mod and game.status == "active"
    return out


@router.post("/games/{game_id}/ie/vp/apply")
def ie_vp_apply(game_id: int, db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user)):
    game = _ie_game(db, game_id)
    if not acting.is_moderator(game, current_user.id):
        raise HTTPException(403, "Only the game's moderator moves the VP track to the computed VP")
    if game.status != "active":
        raise HTTPException(400, "Game is not active")
    try:
        out = IEV.apply(db, game, current_user.id, current_user.display_name)
    except ValueError as e:
        raise HTTPException(400, str(e))
    db.commit()
    return out

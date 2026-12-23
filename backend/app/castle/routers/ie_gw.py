"""Imperial Elegy, phase IE-7: the Great War panel's reading (castle/games/ie/gw.py, gw_db.py;
docs/CASTLE_IE_REGLAS_DISENO.md, IE-7). The actions are actions of the impulse (POST /ie/action,
kinds gw_crisis, gw_start, gw_step, gw_action, gw_trench, gw_surrender, gw_bonus, gw_impulse;
the Maneuver Step's war actions are IE-5b's; the choices, end_choice).

  GET /games/{id}/ie/gw/panel   ?faction=: before the Great War, the crisis roll when World Tension
                                stands at 5; during it, the stage, the sides, the order, the budgets,
                                the trenches, what the table does by hand, and this viewer's options,
                                each with the POST's verdict (P1). Its own GW card only (P13)
"""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ...database import get_db
from ... import models as his_models
from ..auth import get_castle_user
from .. import acting
from ..games.ie import actions as IEA
from ..games.ie import gw_db as GWDB
from .ie_sequence import _ie_game, _player

router = APIRouter(prefix="/api/castle", tags=["castle-ie-gw"])


@router.get("/games/{game_id}/ie/gw/panel")
def ie_gw_panel(game_id: int, faction: Optional[str] = Query(None), db: Session = Depends(get_db),
                current_user: his_models.User = Depends(get_castle_user)):
    game = _ie_game(db, game_id, current_user)
    if not GWDB.seq_game(game) or game.status != "active" or not GWDB.map_on(game.game_variables or {}):
        return {"on": False}
    try:
        player = _player(db, game, current_user, faction)
    except HTTPException:
        return {"on": False}
    c = IEA.Ctx(db, game, player, current_user.id, current_user.display_name,
                acting.is_moderator(game, current_user.id))
    return GWDB.view(c)

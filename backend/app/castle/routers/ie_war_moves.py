"""Imperial Elegy, phase IE-5b: the map's side of the war's maneuver (castle/games/ie/war_moves.py;
docs/CASTLE_IE_REGLAS_DISENO.md, IE-5). The war actions themselves are actions of the impulse
(POST /ie/action, kinds war_march, war_rail, war_deploy, war_naval, war_battle, war_jno,
war_pass, war_done, war_end); these routes only read, for the map.

  GET /games/{id}/ie/war           the war as anyone may read it, and (for the acting power) its
                                   options: pass, end the action under way, end the war (P1)
  GET /games/{id}/ie/war/place     ?place=&for=: the power's units there, its war turn and budget,
                                   the battles from here and the reserves to deploy, each judged
  GET /games/{id}/ie/war/targets   ?kind=&from=&picks=[...]&to=&for=: where the chosen units may go
                                   (or what they may attack), each with the POST's verdict (P1)
"""
import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ...database import get_db
from ... import models as his_models
from ..auth import get_castle_user
from .. import acting
from ..games.ie import actions as IEA
from ..games.ie import sequence_db as IESEQ
from ..games.ie import war_moves as WAR
from ..games.ie import gw_db as GWDB
from .ie_sequence import _ie_game, _player

router = APIRouter(prefix="/api/castle", tags=["castle-ie-war-moves"])


def _ctx(db, game, user, faction):
    player = _player(db, game, user, faction)
    return IEA.Ctx(db, game, player, user.id, user.display_name, acting.is_moderator(game, user.id))


@router.get("/games/{game_id}/ie/war")
def ie_war(game_id: int, faction: Optional[str] = Query(None), db: Session = Depends(get_db),
           current_user: his_models.User = Depends(get_castle_user)):
    game = _ie_game(db, game_id, current_user)
    if not IESEQ.on(game) and not GWDB.maneuver_on(game):        # IE-7: the GW's Maneuver Step
        return {"on": False}
    gv = game.game_variables or {}
    out = {"on": True, "war": WAR.public(gv), "auto": WAR.SEQ.auto(gv, "war")}
    if faction or any(p.user_id == current_user.id and p.status == "confirmed" for p in game.players):
        try:
            c = _ctx(db, game, current_user, faction)
        except HTTPException:
            return out
        out["power"] = c.power
        out["options"] = WAR.menu_options(c, IEA._option)
    return out


@router.get("/games/{game_id}/ie/war/place")
def ie_war_place(game_id: int, place: str = Query(..., min_length=1, max_length=80),
                 for_: Optional[str] = Query(None, alias="for", max_length=20),
                 faction: Optional[str] = Query(None), db: Session = Depends(get_db),
                 current_user: his_models.User = Depends(get_castle_user)):
    game = _ie_game(db, game_id, current_user)
    if not IESEQ.on(game) and not GWDB.maneuver_on(game):        # IE-7: the GW's Maneuver Step
        return {"on": False}
    return WAR.place_info(_ctx(db, game, current_user, faction), place, for_)


@router.get("/games/{game_id}/ie/war/targets")
def ie_war_targets(game_id: int, kind: str = Query(..., max_length=20), from_: str = Query(..., alias="from", max_length=80),
                   picks: str = Query("[]", max_length=4000), to: Optional[str] = Query(None, max_length=80),
                   for_: Optional[str] = Query(None, alias="for", max_length=20),
                   faction: Optional[str] = Query(None), db: Session = Depends(get_db),
                   current_user: his_models.User = Depends(get_castle_user)):
    """Read only: the action is judged again when it is sent."""
    game = _ie_game(db, game_id, current_user)
    if not IESEQ.on(game) and not GWDB.maneuver_on(game):        # IE-7: the GW's Maneuver Step
        return {"on": False, "targets": []}
    try:
        pk = json.loads(picks)
    except ValueError:
        raise HTTPException(422, "picks: a JSON list of the counters chosen")
    return WAR.targets(_ctx(db, game, current_user, faction), kind, from_, pk, to, for_)

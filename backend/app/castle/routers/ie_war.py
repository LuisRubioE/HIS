"""Imperial Elegy, phase IE-5a and IE-5c: the war panel's readings (castle/games/ie/war.py,
war_db.py; docs/CASTLE_IE_REGLAS_DISENO.md, IE-5). The war's actions themselves are actions
of the impulse (POST /ie/action, kinds war_declare and war_step; its choices, end_choice).
GET /ie/war itself (and /ie/war/place, /ie/war/targets) is IE-5b's maneuver (ie_war_moves.py).

  GET  /games/{id}/ie/war/panel     ?faction=: the war, what this power must choose (with the
                                    cards of its own hand it may play: private, P13), whom it
                                    may declare war on, the moderator's buttons, each with the
                                    POST's verdict (P1)
  GET  /games/{id}/ie/war/declare-targets ?defender=&aim=&beneficiary=: the candidate target spaces,
                                    each judged as a declaration naming it
"""
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ...database import get_db
from ... import models as his_models
from ..auth import get_castle_user
from .. import acting
from ..games.ie import actions as IEA
from ..games.ie import sequence_db as IESEQ
from ..games.ie import war_db as WDB
from .ie_sequence import _ie_game, _player

router = APIRouter(prefix="/api/castle", tags=["castle-ie-war"])


def _ctx(db, game, user, faction):
    player = _player(db, game, user, faction)
    return IEA.Ctx(db, game, player, user.id, user.display_name, acting.is_moderator(game, user.id))


@router.get("/games/{game_id}/ie/war/panel")
def ie_war_panel(game_id: int, faction: Optional[str] = Query(None), db: Session = Depends(get_db),
           current_user: his_models.User = Depends(get_castle_user)):
    game = _ie_game(db, game_id, current_user)
    if not IESEQ.on(game):
        return {"on": False}
    return WDB.view(_ctx(db, game, current_user, faction))


@router.get("/games/{game_id}/ie/war/declare-targets")
def ie_war_declare_targets(game_id: int, defender: str = Query(..., max_length=40), aim: str = Query(..., max_length=40),
                   beneficiary: Optional[str] = Query(None, max_length=40), faction: Optional[str] = Query(None),
                   db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user)):
    game = _ie_game(db, game_id, current_user)
    if not IESEQ.on(game):
        return {"on": False}
    return WDB.targets(_ctx(db, game, current_user, faction), defender, aim, beneficiary)

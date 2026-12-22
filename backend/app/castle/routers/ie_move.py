"""Imperial Elegy, phase IE-4: the map's side of movement and pacification
(castle/games/ie/move.py, passage.py; docs/CASTLE_IE_REGLAS_DISENO.md, IE-4). The moves
themselves are actions of the impulse (POST /ie/action, kinds redeploy, naval_move and
pacify); these routes only read for the map, and carry the passage requests.

  GET  /games/{id}/ie/move/place     ?place=: the power's units there, the action under way,
                                     the pacification of the space (its verdict)
  GET  /games/{id}/ie/move/targets   ?kind=redeploy|naval_move&from=&picks=[...]&to=: where
                                     the chosen units may go, each with the POST's verdict (P1)
  GET  /games/{id}/ie/passage        the passage requests of the turn and the denials in force
  POST /games/{id}/ie/passage        {action: ask | answer | withdraw | deny | lift, passage,
                                     id, yes, to}: 3.4.1, 3.4.2, 3.4.3
"""
import copy
import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from ...database import get_db
from ... import models as his_models
from ..auth import get_castle_user
from .. import acting
from ..games.ie import actions as IEA
from ..games.ie import move as MOVE
from ..games.ie import passage as PASS
from ..games.ie import sequence_db as IESEQ
from .ie_sequence import _ie_game, _player

router = APIRouter(prefix="/api/castle", tags=["castle-ie-move"])


def _ctx(db, game, user, faction):
    player = _player(db, game, user, faction)
    return IEA.Ctx(db, game, player, user.id, user.display_name, acting.is_moderator(game, user.id))


@router.get("/games/{game_id}/ie/move/place")
def ie_move_place(game_id: int, place: str = Query(..., min_length=1, max_length=80),
                  faction: Optional[str] = Query(None), db: Session = Depends(get_db),
                  current_user: his_models.User = Depends(get_castle_user)):
    game = _ie_game(db, game_id, current_user)
    if not IESEQ.on(game):
        return {"on": False}
    return MOVE.place_info(_ctx(db, game, current_user, faction), place)


@router.get("/games/{game_id}/ie/move/targets")
def ie_move_targets(game_id: int, kind: str = Query(..., max_length=20), from_: str = Query(..., alias="from", max_length=80),
                    picks: str = Query(..., max_length=4000), to: Optional[str] = Query(None, max_length=80),
                    faction: Optional[str] = Query(None), db: Session = Depends(get_db),
                    current_user: his_models.User = Depends(get_castle_user)):
    """Read only: the move is judged again when it is sent."""
    game = _ie_game(db, game_id, current_user)
    if not IESEQ.on(game):
        return {"on": False, "targets": []}
    try:
        pk = json.loads(picks)
    except ValueError:
        raise HTTPException(422, "picks: a JSON list of the counters chosen")
    return MOVE.targets(_ctx(db, game, current_user, faction), kind, from_, pk, to)


@router.get("/games/{game_id}/ie/passage")
def ie_passage_view(game_id: int, db: Session = Depends(get_db),
                    current_user: his_models.User = Depends(get_castle_user)):
    game = _ie_game(db, game_id, current_user)
    gv = game.game_variables or {}
    if not (IESEQ.on(game) and MOVE.map_on(gv)):
        return {"on": False}
    return dict(PASS.public(gv, _rel(gv), game.current_turn or 1), on=True)


def _rel(gv):
    from ..games.ie.relations import relations
    return relations(gv)


class IePassageIn(BaseModel):
    action: str = "ask"               # ask | answer | withdraw | deny | lift
    passage: Optional[str] = None     # dardanelles | suez | denmark
    id: Optional[int] = None
    yes: bool = False
    to: Optional[str] = None


@router.post("/games/{game_id}/ie/passage")
def ie_passage(game_id: int, body: IePassageIn, faction: Optional[str] = Query(None), db: Session = Depends(get_db),
               current_user: his_models.User = Depends(get_castle_user)):
    """A power asks Istanbul's controller for the Dardanelles (3.4.1), who answers; the Suez
    owner (3.4.3) or Denmark's controller (3.4.2) denies a power passage, or lifts it. One
    journal line each."""
    game = _ie_game(db, game_id, current_user)
    if game.status != "active":
        raise HTTPException(400, "Game is not active")
    gv = copy.deepcopy(dict(game.game_variables or {}))
    if not (IESEQ.on(game) and MOVE.map_on(gv)):
        raise HTTPException(400, "Passages are asked for in a game with the sequence of play and the map")
    player = _player(db, game, current_user, faction)
    me = player.faction
    turn = game.current_turn or 1
    rel = _rel(gv)
    try:
        if body.action == "ask":
            r = PASS.ask(gv, rel, turn, me, body.passage or "")
            what, data = "ie_passage", {"faction": me, "act": "ask", "passage": r["passage"], "holder": r["holder"]}
        elif body.action == "answer":
            r = PASS.answer(gv, rel, turn, int(body.id or 0), me, body.yes)
            what, data = "ie_passage", {"faction": me, "act": "answer", "passage": r["passage"], "asker": r["asker"],
                                        "yes": bool(body.yes)}
        elif body.action == "withdraw":
            PASS.withdraw(gv, turn, int(body.id or 0), me)
            r, what, data = None, "ie_passage", {"faction": me, "act": "withdraw", "passage": "dardanelles"}
        elif body.action in ("deny", "lift"):
            r = PASS.deny(gv, rel, turn, me, body.passage or "", body.to or "", on=body.action == "deny")
            what, data = "ie_passage", {"faction": me, "act": body.action, "passage": r["passage"], "to": r["to"]}
        else:
            raise HTTPException(400, "ask, answer, withdraw, deny or lift")
    except PASS.Refused as e:
        raise HTTPException(400, str(e))
    game.game_variables = gv
    flag_modified(game, "game_variables")
    IESEQ.log(db, game, current_user.id, current_user.display_name, what,
              dict(data, name=PASS.PASSAGES[data["passage"]]["name"]))
    db.commit()
    return {"ok": True, "request": r}

"""Imperial Elegy, phase IE-1: the sequence of play, the impulse menu and its
actions (castle/games/ie/sequence.py, sequence_db.py, actions.py;
docs/CASTLE_IE_REGLAS_DISENO.md, sections 5 and 7).

  GET  /games/{id}/ie/seq             the sequence as anyone may read it, and whom the table waits for
  GET  /games/{id}/ie/impulse/menu    the acting power's menu (private: it lists the hand)
  POST /games/{id}/ie/action          {kind, args}: one action of the menu
  GET  /games/{id}/ie/place/menu      ?place=: the actions of one place of the boards (IE-2b, the map's panel)
  GET  /games/{id}/ie/place-options   ?place=: what the acting power may do there (IE-2a: the builds)
  GET  /games/{id}/ie/place/actions   ?place=: the map's place panel in one answer: moves, builds and
                                     influence of that place (games/ie/place_panel.py)
  POST /games/{id}/ie/seq/switch      the moderator: the sequence on or off, the rule groups' modes
  GET  /games/{id}/ie/loc?power=     IE-3, read only: the flashpoints, and a power's LoC (games/ie/loc.py)
"""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ...database import get_db
from ... import models as his_models
from ..auth import get_castle_user
from .. import acting, models as castle_models
from ..games.ie import actions as IEA
from ..games.ie import events as EV
from ..games.ie import responses as RESP
from ..games.ie import sequence as SEQ
from ..games.ie import sequence_db as IESEQ

router = APIRouter(prefix="/api/castle", tags=["castle-ie-sequence"])


def _ie_game(db: Session, game_id: int, user) -> castle_models.CastleGame:
    game = db.query(castle_models.CastleGame).filter(castle_models.CastleGame.id == game_id).first()
    if not game:
        raise HTTPException(404, "Game not found")
    if game.game_type_code != "ie":
        raise HTTPException(400, "Imperial Elegy only")
    return game


def _player(db: Session, game, user, faction: Optional[str]):
    from .gameplay import _get_player
    return _get_player(db, game.id, user.id, faction)


def _waiting(db: Session, game, user) -> Optional[dict]:
    """Whom the table waits for. A window of response cards (responses.py) names nobody to the table: each
    player learns it of itself, and the moderator of everybody."""
    from .. import waits
    w = IESEQ.waiting(db, game)
    asked = waits.private_now(game)
    if not asked:
        return w
    if acting.is_moderator(game, user.id):
        return dict(w or {}, who=[x["faction"] for x in asked], what=asked[0]["what"])
    mine = {p.faction for p in game.players if p.user_id == user.id}
    own = [x for x in asked if x["faction"] in mine]
    return dict(w or {}, who=[x["faction"] for x in own], what=own[0]["what"]) if own else w


@router.get("/games/{game_id}/ie/seq")
def ie_seq(game_id: int, db: Session = Depends(get_db),
           current_user: his_models.User = Depends(get_castle_user)):
    """The sequence (no hand in it, P13) and whom the table waits for; {"on": false} in a
    game that plays without it."""
    game = _ie_game(db, game_id, current_user)
    gv = game.game_variables or {}
    st = SEQ.state(gv)
    if st is None:
        return {"on": False, "rules": SEQ.rules(gv)}
    # A reading only (sync_probe computes the state the next write would find, and writes
    # nothing): no savepoint, which on SQLite would hold a lock for the whole request.
    view = IESEQ.sync_probe(db, game, st)
    return {"on": True, "great_war": bool(gv.get("great_war")), "seq": SEQ.public_view(view),
            "rules": SEQ.rules(gv), "auto": list(gv.get(SEQ.AUTO_KEY) or []), "waiting": _waiting(db, game, current_user),
            "event": EV.public(game),
            # 8.6: a tied power chooses where it shifts (public: its rolls are in the journal)
            "tie": (gv.get("ie_alliance_res") or {}).get("pending"),
            "readings": {g: list(v) for g, v in SEQ.READINGS.items()},
            "home_pending": IESEQ.home_pending(db, game), "cp_left": SEQ.cp_left(view),
            "actions": {k: v[0] for k, v in SEQ.ACTIONS.items()}}


@router.get("/games/{game_id}/ie/impulse/menu")
def ie_impulse_menu(game_id: int, faction: Optional[str] = Query(None), db: Session = Depends(get_db),
                    current_user: his_models.User = Depends(get_castle_user)):
    """What the acting power may do now, each option with why not (P1)."""
    game = _ie_game(db, game_id, current_user)
    if not IESEQ.on(game) and not RESP.on(game):
        return {"on": False}
    player = _player(db, game, current_user, faction)
    c = IEA.Ctx(db, game, player, current_user.id, current_user.display_name,
                acting.is_moderator(game, current_user.id))
    out = IEA.menu(c) if IESEQ.on(game) else {"on": False}
    out["responses"] = RESP.for_menu(db, game, c.power, c.moderator)
    # the cards of the hand an event under way asks for, and whether one is under way (events.py; the Great War's too)
    out["event_cards"] = EV.my_cards(db, game, c.power, c.moderator)
    out["event"] = EV.public(game)
    return out                       # every why_not only reads (no savepoint: see ie_seq)


@router.get("/games/{game_id}/ie/place/menu")
def ie_place_menu(game_id: int, place: str = Query(..., min_length=1, max_length=80), faction: Optional[str] = Query(None),
                  db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user)):
    """The actions of one place of the boards for the map's panel (IE-2b): each with its
    cost and why not, judged as the menu and the POST judge it (P1)."""
    game = _ie_game(db, game_id, current_user)
    if not IESEQ.on(game):
        return {"on": False}
    player = _player(db, game, current_user, faction)
    c = IEA.Ctx(db, game, player, current_user.id, current_user.display_name,
                acting.is_moderator(game, current_user.id))
    return IEA.place_menu(c, place)


@router.get("/games/{game_id}/ie/place-options")
def ie_place_options(game_id: int, place: str = Query(..., min_length=1, max_length=80),
                     faction: Optional[str] = Query(None), db: Session = Depends(get_db),
                     current_user: his_models.User = Depends(get_castle_user)):
    """The map's place panel: each action the acting power could take at this place,
    with its cost and why not (P1: the same verdict as POST /ie/action)."""
    game = _ie_game(db, game_id, current_user)
    if not IESEQ.on(game):
        return {"on": False, "options": []}
    player = _player(db, game, current_user, faction)
    c = IEA.Ctx(db, game, player, current_user.id, current_user.display_name,
                acting.is_moderator(game, current_user.id))
    return IEA.place_options(c, place)


@router.get("/games/{game_id}/ie/place/actions")
def ie_place_actions(game_id: int, place: str = Query(..., min_length=1, max_length=80),
                     faction: Optional[str] = Query(None), db: Session = Depends(get_db),
                     current_user: his_models.User = Depends(get_castle_user)):
    """The map's place panel in one request: /ie/move/place, /ie/place-options and
    /ie/place/menu together, each part as its own route gives it (read only)."""
    from ..games.ie import place_panel as PANEL
    game = _ie_game(db, game_id, current_user)
    if not IESEQ.on(game):
        return {"on": False}
    player = _player(db, game, current_user, faction)
    c = IEA.Ctx(db, game, player, current_user.id, current_user.display_name,
                acting.is_moderator(game, current_user.id))
    return PANEL.panel(c, place)


class IeActionIn(BaseModel):
    kind: str = Field(..., min_length=1, max_length=40)
    args: dict = Field(default_factory=dict)


@router.post("/games/{game_id}/ie/action")
def ie_action(game_id: int, body: IeActionIn, faction: Optional[str] = Query(None), db: Session = Depends(get_db),
              current_user: his_models.User = Depends(get_castle_user)):
    game = _ie_game(db, game_id, current_user)
    player = _player(db, game, current_user, faction)
    c = IEA.Ctx(db, game, player, current_user.id, current_user.display_name,
                acting.is_moderator(game, current_user.id))
    try:
        out = IEA.act(c, body.kind, body.args)
    except IEA.Refused as e:
        raise HTTPException(400, str(e))
    db.commit()
    return out


class IeSwitchIn(BaseModel):
    on: Optional[bool] = None            # None: only the rules change
    rules: Optional[dict] = None         # {"order": "off|warn|enforce", "cp": ..., "saved_card": "extra|counts"}


@router.post("/games/{game_id}/ie/seq/switch")
def ie_seq_switch(game_id: int, body: IeSwitchIn, db: Session = Depends(get_db),
                  current_user: his_models.User = Depends(get_castle_user)):
    """The moderator switches the sequence on (at the start of an Action Phase, design
    6.2) or off, and sets the rule groups' modes. It goes in the journal."""
    game = _ie_game(db, game_id, current_user)
    if not acting.is_moderator(game, current_user.id):
        raise HTTPException(403, "Only the game's moderator switches the sequence")
    if game.status != "active":
        raise HTTPException(400, "Game is not active")
    try:
        out = IESEQ.switch(db, game, body.on, current_user.id, current_user.display_name, body.rules)
    except ValueError as e:
        raise HTTPException(400, str(e))
    db.commit()
    return out


@router.get("/games/{game_id}/ie/loc")
def ie_loc(game_id: int, power: Optional[str] = Query(None, max_length=40), db: Session = Depends(get_db),
           current_user: his_models.User = Depends(get_castle_user)):
    """IE-3, read only (games/ie/loc.py, control.py): the flashpoints as the map stands
    and, for a power, its supply sources, the spaces and boxes its LoC reaches, its armies
    with a broken LoC and, at peace, where they displace (D-15), and the uncontrolled
    spaces its LoC reaches for influence (F-2). Public: all of it is on the map."""
    from ..games.ie import control as IEC
    from ..games.ie import loc as IELOC
    game = _ie_game(db, game_id, current_user)
    gv = game.game_variables or {}
    if not (gv.get("ie_board") and isinstance(gv.get("ie_markers"), list)):
        return {"on": False}
    rel = IELOC.relations(gv)
    out = {"on": True, "state": rel.state, "unsided_war": rel.unsided,
           "flashpoints": IEC.flashpoints(rel.ctl.markers), "flashpoint_moves": IEC.flashpoint_moves(rel.ctl.markers)}
    if power:
        if power not in (rel.board.raw.get("powers") or {}) or power == "rebels":
            raise HTTPException(400, f"Unknown power {power}")
        lp = IELOC.Loc(rel, power)
        out.update({"power": power, "at_peace": lp.peace, "readings": lp.r, "sources": sorted(lp.sources),
                    "spaces": sorted(n for n in lp.network if n in rel.board.spaces),
                    "boxes": sorted(n for n in lp.network if n in rel.board.seas),
                    "broken": IELOC.broken(rel, power),
                    "displace": IELOC.peace_displacements(rel, [power]),
                    "influence": IELOC.influence_spaces(rel, power)})
    return out

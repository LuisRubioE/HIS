"""Diplomacy phase routes for CASTLE.

Lifecycle:
- A phase is auto-created (lazy) when any /diplomacy GET happens on an active
  game that doesn't yet have a phase for the current turn. It's also created
  explicitly on turn advance (so the journal entry "diplomacy_phase_started"
  appears right after "turn_started").
- Within a phase, factions act in impulse order: ottoman → spain → england →
  france → hre → protestant.
- The current proposer must first respond to all pending proposals targeted at
  their faction(s), then may submit any number of new proposals to factions
  later in the order, then ends their round via "end-round".
- When the last (protestant) round ends, the phase is marked completed.
- Moderator may edit any proposal at any time, and may add new proposals that
  are immediately bound as accepted (for correcting errors).
"""
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ...database import get_db
from ... import models as his_models
from ..auth import get_castle_user
from .. import models as castle_models

router = APIRouter(prefix="/api/castle/games/{game_id}/diplomacy", tags=["castle-diplomacy"])

from ..games.common import diplomacy as rules
from ..games.common import diplomacy_db as store
from ..games.common.phase import RuleError, http
from ..games.tm import deals as TD
from ..games.ie import deals as IED

# The rules (castle/games/common/diplomacy.py) hold the impulse orders and each
# game's variant; these names stay for the code that imports them.
_FACTION_ORDERS = rules.ORDERS
FACTION_ORDER = rules.ORDERS["vq"]


def _faction_order(game: castle_models.CastleGame) -> list[str]:
    return rules.order(game.game_type_code)


# ── Pydantic schemas ─────────────────────────────────────────────────────────

class DiplomacyProposalOut(BaseModel):
    id: int
    from_faction: str
    to_faction: str
    text: str
    status: str
    mod_added: bool
    mod_edited: bool
    created_at: datetime
    responded_at: Optional[datetime]

    class Config:
        from_attributes = True


class DiplomacyPhaseOut(BaseModel):
    id: int
    turn_number: int
    status: str
    current_proposer_index: int
    current_proposer_faction: Optional[str]
    proposals: List[DiplomacyProposalOut]
    factions_order: List[str]

    class Config:
        from_attributes = True


class ProposeIn(BaseModel):
    from_faction: str = Field(..., min_length=1, max_length=20)
    to_faction:   str = Field(..., min_length=1, max_length=20)
    text:         str = Field("", max_length=1000)
    # TM 9.1: the binding agreements (games/tm/deals.py), carried out when confirmed
    terms:        Optional[List[dict]] = None


class RespondIn(BaseModel):
    accept: bool


class ModAddIn(BaseModel):
    from_faction: str = Field(..., min_length=1, max_length=20)
    to_faction:   str = Field(..., min_length=1, max_length=20)
    text:         str = Field("", max_length=1000)
    # TM 9.1: what changes hands, carried out at once (a deal announced only in words: a table, 2 Jan 2027)
    terms:        Optional[List[dict]] = None


class ModEditIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=1000)


# ── Helpers ──────────────────────────────────────────────────────────────────

def _get_game(db: Session, game_id: int) -> castle_models.CastleGame:
    g = db.query(castle_models.CastleGame).filter(castle_models.CastleGame.id == game_id).first()
    if not g:
        raise HTTPException(404, "Game not found")
    return g


def _user_factions(game: castle_models.CastleGame, user: his_models.User) -> set[str]:
    return {p.faction for p in game.players if p.user_id == user.id and p.faction}


def _is_moderator(game: castle_models.CastleGame, user: his_models.User) -> bool:
    """Only the game's actual moderator may perform moderator diplomacy actions.
    An application admin is NOT automatically a moderator — an admin merely
    observing a game they don't moderate must not be able to inject or edit
    diplomacy proposals."""
    return any(p.user_id == user.id and p.faction == "moderator" for p in game.players)


def _append_log_diplomacy(db: Session, game: castle_models.CastleGame, user: his_models.User,
                          action_type: str, action_data: dict) -> None:
    """A journal line + its push (castle/games/common/diplomacy_db.log)."""
    store.log(db, game, user, action_type, action_data)


def _get_or_create_phase(
    db: Session, game: castle_models.CastleGame, user: his_models.User,
) -> castle_models.CastleDiplomacyPhase:
    """Return the diplomacy phase for the game's current turn, creating it if missing."""
    if game.status not in ("setup", "active"):
        # Allow read for completed games (return last phase if any)
        last_phase = (
            db.query(castle_models.CastleDiplomacyPhase)
            .filter(castle_models.CastleDiplomacyPhase.game_id == game.id)
            .order_by(castle_models.CastleDiplomacyPhase.turn_number.desc())
            .first()
        )
        if last_phase:
            return last_phase

    turn = game.current_turn or 1
    phase = (
        db.query(castle_models.CastleDiplomacyPhase)
        .filter(
            castle_models.CastleDiplomacyPhase.game_id == game.id,
            castle_models.CastleDiplomacyPhase.turn_number == turn,
        )
        .first()
    )
    if phase:
        return phase

    # Castles of Sand has no Diplomacy phase: its relations move during play.
    if rules.variant(game.game_type_code).no_phase:
        return None

    # TM skips diplomacy entirely on Turn 1. PIP Turn 1 has only the scripted
    # limited diplomacy (tracked in pip_turn1) — no general proposer phase.
    if turn == 1 and rules.variant(game.game_type_code).skipped_on_turn_1:
        return None

    phase = castle_models.CastleDiplomacyPhase(
        game_id=game.id, turn_number=turn, status="active", current_proposer_index=0,
    )
    db.add(phase)
    db.flush()
    _append_log_diplomacy(db, game, user, "diplomacy_phase_started", {"turn": turn})
    db.commit()
    db.refresh(phase)
    return phase


def _skipped_phase_out(game: castle_models.CastleGame) -> DiplomacyPhaseOut:
    """Synthetic 'phase' response for turns/games where diplomacy doesn't apply
    (e.g. TM Turn 1). The frontend reads status == 'skipped' to render an empty
    panel without trying to interact with the phase."""
    return DiplomacyPhaseOut(
        id=0,
        turn_number=game.current_turn or 1,
        status="skipped",
        current_proposer_index=0,
        current_proposer_faction=None,
        proposals=[],
        factions_order=_faction_order(game),
    )


def _current_proposer(phase: castle_models.CastleDiplomacyPhase, order: list[str]) -> Optional[str]:
    if phase.status != "active":
        return None
    idx = phase.current_proposer_index
    return order[idx] if 0 <= idx < len(order) else None


def _phase_out(
    phase: castle_models.CastleDiplomacyPhase, game: castle_models.CastleGame
) -> DiplomacyPhaseOut:
    order = _faction_order(game)
    return DiplomacyPhaseOut(
        id=phase.id,
        turn_number=phase.turn_number,
        status=phase.status,
        current_proposer_index=phase.current_proposer_index,
        current_proposer_faction=_current_proposer(phase, order),
        proposals=[DiplomacyProposalOut.model_validate(p) for p in phase.proposals],
        factions_order=order,
    )


# ── Endpoints ────────────────────────────────────────────────────────────────

@router.get("", response_model=DiplomacyPhaseOut)
def get_diplomacy(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game(db, game_id)
    phase = _get_or_create_phase(db, game, current_user)
    if phase is None:
        return _skipped_phase_out(game)
    return _phase_out(phase, game)


def _active_phase(db: Session, game_id: int, user: his_models.User):
    game = _get_game(db, game_id)
    phase = _get_or_create_phase(db, game, user)
    if phase is None:
        raise HTTPException(400, "Diplomacy is skipped this turn")
    return game, phase


def _neg(game):
    """The Ready gate's rules and the powers that negotiate: TM's (games/tm/negotiation.py),
    or IE's with the sequence of play (games/ie/negotiation.py, design section 11); None
    for the other games."""
    if game.game_type_code == "tm":
        from ..games.tm import negotiation as N
        return N, _faction_order(game)
    if game.game_type_code == "ie":
        from ..games.ie import negotiation as N
        if N.available(game.game_variables or {}):
            return N, N.order(game)
    return None


def _neg_log(game, kind: str) -> str:
    return ("ie_" if game.game_type_code == "ie" else "tm_") + kind


def _hold_for_negotiation(db: Session, game, phase, user) -> None:
    """TM, and IE with the sequence: no announcement while the players negotiate;
    the moderator is never held."""
    if game.game_type_code == "tm" and not _is_moderator(game, user):
        from ..games.tm.events import surrender_hold
        why = surrender_hold(game.game_variables or {})
        if why:
            raise HTTPException(409, why)
    ng = _neg(game)
    if ng is None or _is_moderator(game, user):
        return
    N, order = ng
    why = N.refusal(game.game_variables or {}, phase.turn_number, order)
    if why:
        raise HTTPException(409, why)


def _run(db: Session, game, phase, user, fn, *args, after=None):
    """Load the phase, apply the rules, save the state and the journal lines
    (and then what `after` does with the state, in the same transaction)."""
    _hold_for_negotiation(db, game, phase, user)
    state = store.load(game, phase)
    try:
        events = fn(state, store.actor(game, user, db), *args)
    except RuleError as e:
        raise http(e)
    store.save(db, game, phase, state, events, user)
    if after is not None:
        after(state)
    if game.game_type_code == "ie" and state.status == "completed":
        _ie_settle(db, game, user, state)
        from ..games.ie import sequence_db as _ie_seq      # IE-1: the Action Phase begins
        _ie_seq.sync(db, game, user.id, user.display_name)
    db.commit()
    db.refresh(phase)
    return _phase_out(phase, game)


class ReadyIn(BaseModel):
    faction: str = Field(..., min_length=1, max_length=20)
    ready: bool = True


def _negotiation_out(game, turn: int) -> dict:
    ng = _neg(game)
    if ng is None:
        return {"enabled": False, "available": False, "turn": turn, "ready": [], "over": True, "needed": 0,
                "order": _faction_order(game)}
    N, order = ng
    gv = game.game_variables or {}
    st = N.state(gv, turn)
    return {"enabled": N.enabled(gv), "available": True, "turn": turn, "ready": st["ready"],
            "over": st["over"] or not N.enabled(gv), "needed": N.needed(order), "order": order}


@router.get("/negotiation")
def negotiation_get(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """TM, and IE with the sequence: who has said Ready in the negotiation."""
    game = _get_game(db, game_id)
    return _negotiation_out(game, game.current_turn or 1)


def _save_gv(db: Session, game, gv: dict) -> None:
    from sqlalchemy.orm.attributes import flag_modified
    game.game_variables = gv
    flag_modified(game, "game_variables")
    db.flush()


@router.post("/ready")
def negotiation_ready(
    game_id: int,
    data: ReadyIn,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """A player has finished negotiating (or takes it back). Once every player but one
    is Ready, the announcements begin."""
    game, phase = _active_phase(db, game_id, current_user)
    ng = _neg(game)
    if ng is None or phase.status != "active":
        raise HTTPException(400, "There is no negotiation going on")
    N, order = ng
    faction = data.faction.strip().lower()
    if faction not in store.actor(game, current_user, db).factions and not _is_moderator(game, current_user):
        raise HTTPException(403, f"You do not play {faction}")
    gv = game.game_variables or {}
    if not N.enabled(gv):
        raise HTTPException(400, "This game does not hold the announcements for the negotiation")
    try:
        gv2, ended = N.set_ready(gv, phase.turn_number, order, faction, data.ready)
    except ValueError as e:
        raise HTTPException(409, str(e))
    _save_gv(db, game, gv2)
    _append_log_diplomacy(db, game, current_user, _neg_log(game, "negotiation_ready"),
                          {"faction": faction, "ready": data.ready})
    if ended:
        _append_log_diplomacy(db, game, current_user, _neg_log(game, "negotiation_over"), {"turn": phase.turn_number})
    db.commit()
    return _negotiation_out(game, phase.turn_number)


class GateIn(BaseModel):
    on: Optional[bool] = None          # the game's setting
    end: bool = False                  # end this turn's negotiation now


@router.post("/negotiation")
def negotiation_moderate(
    game_id: int,
    data: GateIn,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """The moderator switches the Ready gate on or off for the game, or ends this turn's
    negotiation at once."""
    game = _get_game(db, game_id)
    ng = _neg(game)
    if ng is None:
        raise HTTPException(400, "TM, and IE with the sequence of play, only")
    N = ng[0]
    if not _is_moderator(game, current_user):
        raise HTTPException(403, "Only the moderator can do this")
    turn = game.current_turn or 1
    gv = dict(game.game_variables or {})
    was = bool(gv.get(N.SETTING))
    if data.on is not None:
        gv[N.SETTING] = bool(data.on)
    if data.end:
        gv = N.end(gv, turn)
    _save_gv(db, game, gv)
    if data.end:
        _append_log_diplomacy(db, game, current_user, _neg_log(game, "negotiation_over"), {"turn": turn, "by_moderator": True})
    elif data.on is not None and game.game_type_code == "ie":
        _append_log_diplomacy(db, game, current_user, "ie_negotiation_gate", {"on": bool(data.on)})
    if game.game_type_code == "tm" and data.on is not None and bool(data.on) != was:
        _append_log_diplomacy(db, game, current_user, "tm_negotiation_gate", {"on": bool(data.on)})
    db.commit()
    return _negotiation_out(game, turn)


@router.post("/propose", response_model=DiplomacyPhaseOut)
def propose(
    game_id: int,
    data: ProposeIn,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game, phase = _active_phase(db, game_id, current_user)
    text, after = data.text.strip(), None
    if game.game_type_code == "ie" and data.terms:
        # 11.1: the binding announcement is a card draw, given and/or received (a plain text stays a note)
        frm, to = data.from_faction.strip().lower(), data.to_faction.strip().lower()
        terms = _ie_check(db, game, frm, to, data.terms)
        text, after = _ie_bind(db, game, text, terms)
        return _run(db, game, phase, current_user, rules.propose, data.from_faction, data.to_faction, text, after=after)
    if data.terms:
        if game.game_type_code != "tm":
            raise HTTPException(400, "Binding terms are for Tanto Monta only")
        frm, to = data.from_faction.strip().lower(), data.to_faction.strip().lower()
        terms = _tm_check(db, game, frm, to, data.terms)
        text = _with_terms(game, text, terms)

        def after(state):
            pid = state.proposals[-1].id
            game.game_variables = TD.store(game.game_variables, game.current_turn or 1, pid, terms)
            from sqlalchemy.orm.attributes import flag_modified
            flag_modified(game, "game_variables")
            db.flush()
            if frm == to:                      # announced with oneself: accepted at once, so carried out now
                _carry_out(db, game, current_user, pid, frm, to, terms)
    if not text:
        raise HTTPException(400, "Write the proposal text first")
    return _run(db, game, phase, current_user, rules.propose, data.from_faction, data.to_faction, text, after=after)


def _ie_check(db, game, frm: str, to: str, terms: list, why: str = "") -> list:
    from ..games.ie.deals_db import DealPort
    try:
        terms = IED.clean(frm, to, terms)
        IED.check(DealPort(db, game).eligible, terms, why)
    except IED.Refused as e:
        raise HTTPException(400, str(e))
    return terms


def _ie_bind(db, game, text: str, terms: list) -> tuple:
    """The words of a card draw, and what to do once its line is there: keep it for the end of the phase."""
    bind = "; ".join(IED.describe(t) for t in terms) + " (11.1)"
    text = (bind + " | " + text) if text else bind
    if len(text) > 1000:
        raise HTTPException(400, "The announcement is too long")
    return text, lambda state: _save_gv(db, game, IED.store(
        game.game_variables, game.current_turn or 1, state.proposals[-1].id, terms))


def _ie_settle(db, game, user, state) -> None:
    """11.1: "it is done at the end of the diplomacy phase". As the phase
    closes, every confirmed card draw is made, in the order announced."""
    from sqlalchemy.orm.attributes import flag_modified
    from ..games.ie.deals_db import DealPort
    turn = game.current_turn or 1
    rows = {p.id: p for p in state.proposals if p.status == "accepted" and p.id is not None}
    draws = IED.due(game.game_variables or {}, turn, list(rows))
    if not draws:
        return
    port = DealPort(db, game)
    for pid, terms in draws:
        rep = IED.apply(port, terms)
        store.log(db, game, user, "ie_cards_drawn",
                  dict(rep, proposal_id=pid, from_faction=rows[pid].from_faction, to_faction=rows[pid].to_faction))
    game.game_variables = IED.settled(game.game_variables, turn)
    flag_modified(game, "game_variables")
    db.flush()


def _carry_out(db, game, user, pid, frm: str, to: str, terms: list) -> None:
    from ..games.tm.deals_db import DealPort
    port = DealPort(db, game, user.id, user.display_name)
    try:
        rep = TD.apply(port, frm, to, terms)
    except TD.Refused as e:
        raise HTTPException(400, str(e))
    store.log(db, game, user, "tm_deal_carried_out", dict(rep, proposal_id=pid, from_faction=frm, to_faction=to))


def _with_terms(game, text: str, terms: list) -> str:
    gv = game.game_variables or {}
    bind = "Binding: " + "; ".join(TD.describe(gv, t) for t in terms) + "."
    text = (text + " | " + bind) if text else bind
    if len(text) > 1000:
        raise HTTPException(400, "The proposal is too long")
    return text


def _tm_check(db, game, frm: str, to: str, terms: list, why: str = "") -> list:
    from ..games.tm.deals_db import DealPort
    try:
        return TD.check(game.game_variables or {}, game.current_turn or 1, frm, to, terms,
                        DealPort(db, game, None, "").can_give)
    except TD.Refused as e:
        raise HTTPException(400, why + str(e))


@router.get("/tm-deal-options")
def tm_deal_options(
    game_id: int, to: str, frm: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """What the page offers for a TM deal from the current proposer to `to` (the moderator adds
    one between any two players, at any time: `frm`)."""
    game, phase = _active_phase(db, game_id, current_user)
    if game.game_type_code != "tm":
        raise HTTPException(400, "Tanto Monta only")
    order = _faction_order(game)
    if frm is not None:
        if not _is_moderator(game, current_user):
            raise HTTPException(403, "Only the moderator can add proposals")
        if frm not in order or to not in order or frm == to:
            raise HTTPException(400, "A deal between two players")
        return TD.options(game.game_variables or {}, game.current_turn or 1, frm, to)
    frm = _current_proposer(phase, order)
    if frm is None or (frm not in _user_factions(game, current_user) and not _is_moderator(game, current_user)):
        raise HTTPException(403, "Not your round")
    return TD.options(game.game_variables or {}, game.current_turn or 1, frm, to)


@router.post("/proposals/{proposal_id}/respond", response_model=DiplomacyPhaseOut)
def respond(
    game_id: int, proposal_id: int,
    data: RespondIn,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game, phase = _active_phase(db, game_id, current_user)
    after = None
    if game.game_type_code == "ie" and data.accept:
        row = next((p for p in phase.proposals if p.id == proposal_id), None)
        terms = IED.terms_of(game.game_variables or {}, game.current_turn or 1, proposal_id)
        if terms and row is not None and row.status == "pending":
            # 11.1: confirmed, the draw is binding; it is made when the phase ends (_ie_settle)
            _ie_check(db, game, row.from_faction, row.to_faction, terms,
                      "This card draw can no longer take place, so it can only be declined: ")
        return _run(db, game, phase, current_user, rules.respond, proposal_id, data.accept, after=after)
    terms = TD.terms_of(game.game_variables or {}, game.current_turn or 1, proposal_id) \
        if game.game_type_code == "tm" and data.accept else []
    row = next((p for p in phase.proposals if p.id == proposal_id), None)
    if terms and row is not None and row.status == "pending":
        # 9.1: every agreement must still be possible when it is confirmed
        _tm_check(db, game, row.from_faction, row.to_faction, terms,
                  "This deal can no longer be carried out, so it can only be declined: ")

        def after(state):
            _carry_out(db, game, current_user, proposal_id, row.from_faction, row.to_faction, terms)
    return _run(db, game, phase, current_user, rules.respond, proposal_id, data.accept, after=after)


@router.post("/end-round", response_model=DiplomacyPhaseOut)
def end_round(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game, phase = _active_phase(db, game_id, current_user)
    return _run(db, game, phase, current_user, rules.end_round)


@router.patch("/proposals/{proposal_id}", response_model=DiplomacyPhaseOut)
def mod_edit_proposal(
    game_id: int, proposal_id: int,
    data: ModEditIn,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game(db, game_id)
    if not _is_moderator(game, current_user):
        raise HTTPException(403, "Only the moderator can edit proposals")
    row = (
        db.query(castle_models.CastleDiplomacyProposal)
        .join(castle_models.CastleDiplomacyPhase)
        .filter(
            castle_models.CastleDiplomacyProposal.id == proposal_id,
            castle_models.CastleDiplomacyPhase.game_id == game.id,
        ).first()
    )
    if not row:
        raise HTTPException(404, "Proposal not found")
    phase = row.phase
    return _run(db, game, phase, current_user,
                lambda st, who, text: rules.mod_edit(st.proposal(proposal_id), who, text), data.text)


@router.post("/mod-add", response_model=DiplomacyPhaseOut)
def mod_add_proposal(
    game_id: int,
    data: ModAddIn,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game(db, game_id)
    if not _is_moderator(game, current_user):
        raise HTTPException(403, "Only the moderator can add proposals")
    phase = _get_or_create_phase(db, game, current_user)
    if phase is None:
        raise HTTPException(400, "Diplomacy is skipped this turn")
    text, after = data.text.strip(), None
    frm, to = data.from_faction.strip().lower(), data.to_faction.strip().lower()
    if data.terms and game.game_type_code == "ie":
        if phase.status != "active":
            raise HTTPException(400, "The Diplomacy phase is over: its card draws are already made")
        text, after = _ie_bind(db, game, text, _ie_check(db, game, frm, to, data.terms))
    elif data.terms:
        if game.game_type_code != "tm":
            raise HTTPException(400, "Binding terms are for Tanto Monta only")
        terms = _tm_check(db, game, frm, to, data.terms)
        text = _with_terms(game, text, terms)

        def after(state):
            pid = state.proposals[-1].id
            _save_gv(db, game, TD.store(game.game_variables, game.current_turn or 1, pid, terms))
            _carry_out(db, game, current_user, pid, frm, to, terms)
    if not text:
        raise HTTPException(400, "Write the agreement text")
    return _run(db, game, phase, current_user, rules.mod_add, data.from_faction, data.to_faction, text, after=after)

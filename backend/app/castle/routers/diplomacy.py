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
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload

from ...database import get_db
from ... import models as his_models
from ..auth import get_castle_user
from .. import models as castle_models

router = APIRouter(prefix="/api/castle/games/{game_id}/diplomacy", tags=["castle-diplomacy"])

_FACTION_ORDERS = {
    "vq": ["ottoman", "spain", "england", "france", "hre", "protestant"],
    "tm": ["muslim", "portugal", "spain", "france"],
    "ie": ["germany", "uk", "france", "austria", "russia", "ottoman"],
    # PIP impulse order (alpha — TODO: confirm exact order with designer).
    "pip": ["seljuk", "byzantium", "hre", "normandy", "papacy"],
}

# Legacy default (VQ) kept for any external import.
FACTION_ORDER = _FACTION_ORDERS["vq"]


def _faction_order(game: castle_models.CastleGame) -> list[str]:
    return _FACTION_ORDERS.get(game.game_type_code, FACTION_ORDER)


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
    text:         str = Field(..., min_length=1, max_length=1000)


class RespondIn(BaseModel):
    accept: bool


class ModAddIn(BaseModel):
    from_faction: str = Field(..., min_length=1, max_length=20)
    to_faction:   str = Field(..., min_length=1, max_length=20)
    text:         str = Field(..., min_length=1, max_length=1000)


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


def _append_log_diplomacy(
    db: Session,
    game: castle_models.CastleGame,
    user: his_models.User,
    action_type: str,
    action_data: dict,
) -> None:
    """Insert a CastleActionLog entry + fire push dispatcher."""
    # Find the next sequence_number for this game
    last = (
        db.query(castle_models.CastleActionLog)
        .filter(castle_models.CastleActionLog.game_id == game.id)
        .order_by(castle_models.CastleActionLog.sequence_number.desc())
        .first()
    )
    seq = (last.sequence_number + 1) if last else 1

    entry = castle_models.CastleActionLog(
        game_id=game.id,
        turn_number=game.current_turn or 1,
        user_id=user.id,
        user_name=user.display_name,
        action_type=action_type,
        action_data=action_data or {},
        sequence_number=seq,
    )
    db.add(entry)
    db.flush()

    try:
        from .. import push_dispatcher
        push_dispatcher.dispatch_castle_push(db, game, entry, user.id)
    except Exception as e:
        import logging
        logging.getLogger(__name__).exception(
            "Diplomacy push dispatch failed for action_type=%s: %s", action_type, e,
        )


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

    # TM skips diplomacy entirely on Turn 1. PIP Turn 1 has only the scripted
    # limited diplomacy (tracked in pip_turn1) — no general proposer phase.
    if turn == 1 and game.game_type_code in ("tm", "pip"):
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


def _current_proposer(
    phase: castle_models.CastleDiplomacyPhase, order: list[str]
) -> Optional[str]:
    if phase.status != "active":
        return None
    idx = phase.current_proposer_index
    if 0 <= idx < len(order):
        return order[idx]
    return None


def _faction_index(f: str, order: list[str]) -> int:
    try:
        return order.index(f)
    except ValueError:
        return -1


def _auto_complete_if_done(
    db: Session,
    game: castle_models.CastleGame,
    phase: castle_models.CastleDiplomacyPhase,
    user: his_models.User,
) -> None:
    """Auto-complete the phase if the current proposer is the LAST faction in
    impulse order and has no pending proposals targeted at them.

    The last faction can never propose anything new (no later targets), so once
    they've answered all incoming proposals — or if they had none — the phase
    is over. No manual end-round button needed for them.

    Skipped for TM: the last faction there can still announce self-deals,
    so they must close the phase explicitly with end-round.
    """
    if phase.status != "active":
        return
    if game.game_type_code == "tm":
        return
    order = _faction_order(game)
    if phase.current_proposer_index != len(order) - 1:
        return
    last_fac = order[-1]
    pending = [p for p in phase.proposals
               if p.to_faction == last_fac and p.status == "pending"]
    if pending:
        return
    phase.status = "completed"
    phase.completed_at = datetime.now(timezone.utc)
    _append_log_diplomacy(db, game, user, "diplomacy_phase_completed", {
        "turn": phase.turn_number,
    })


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


@router.post("/propose", response_model=DiplomacyPhaseOut)
def propose(
    game_id: int,
    data: ProposeIn,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game(db, game_id)
    phase = _get_or_create_phase(db, game, current_user)
    if phase is None:
        raise HTTPException(400, "Diplomacy is skipped this turn")
    if phase.status != "active":
        raise HTTPException(400, "Diplomacy phase is not active")

    order = _faction_order(game)
    from_f = data.from_faction.strip().lower()
    to_f   = data.to_faction.strip().lower()

    if from_f not in order:
        raise HTTPException(400, f"Invalid from_faction: {from_f}")
    if to_f not in order:
        raise HTTPException(400, f"Invalid to_faction: {to_f}")
    # TM allows announcing a "deal with yourself" (auto-accepted, no
    # response needed). Every other game still forbids self-proposals.
    is_self_announce = (from_f == to_f)
    if is_self_announce and game.game_type_code != "tm":
        raise HTTPException(400, "Cannot propose to yourself")

    current = _current_proposer(phase, order)
    if from_f != current:
        raise HTTPException(400, f"It is currently {current}'s round, not {from_f}'s")

    # The user must control from_faction
    if from_f not in _user_factions(game, current_user):
        raise HTTPException(403, f"You do not control {from_f}")

    # Order rule: target must be strictly after proposer (except for self-
    # announce in TM, which is allowed and auto-accepted).
    if not is_self_announce and _faction_index(to_f, order) <= _faction_index(from_f, order):
        raise HTTPException(400, f"Cannot propose to {to_f}: must be a faction later in the order")

    # All incoming proposals to from_faction must be answered before proposing
    pending_for_me = [p for p in phase.proposals
                      if p.to_faction == from_f and p.status == "pending"]
    if pending_for_me:
        raise HTTPException(400, "You must respond to all pending proposals targeted at you before proposing")

    proposal = castle_models.CastleDiplomacyProposal(
        phase_id=phase.id,
        from_faction=from_f,
        to_faction=to_f,
        text=data.text.strip(),
        status="accepted" if is_self_announce else "pending",
        responded_at=datetime.now(timezone.utc) if is_self_announce else None,
    )
    db.add(proposal)
    db.flush()
    _append_log_diplomacy(
        db, game, current_user,
        "diplomacy_self_announce" if is_self_announce else "diplomacy_proposal_sent",
        {
            "from_faction": from_f, "to_faction": to_f, "text": data.text.strip(),
            "proposal_id": proposal.id,
        },
    )
    db.commit()
    db.refresh(phase)
    return _phase_out(phase, game)


@router.post("/proposals/{proposal_id}/respond", response_model=DiplomacyPhaseOut)
def respond(
    game_id: int, proposal_id: int,
    data: RespondIn,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game(db, game_id)
    phase = _get_or_create_phase(db, game, current_user)
    if phase is None:
        raise HTTPException(400, "Diplomacy is skipped this turn")
    if phase.status != "active":
        raise HTTPException(400, "Diplomacy phase is not active")

    order = _faction_order(game)
    proposal = next((p for p in phase.proposals if p.id == proposal_id), None)
    if not proposal:
        raise HTTPException(404, "Proposal not found in this phase")
    if proposal.status != "pending":
        raise HTTPException(400, f"Proposal is already {proposal.status}")

    if proposal.to_faction not in _user_factions(game, current_user):
        raise HTTPException(403, f"You do not control {proposal.to_faction}")

    # The target can only respond once their diplomatic round has begun.
    current = _current_proposer(phase, order)
    if proposal.to_faction != current:
        raise HTTPException(400, f"You can only respond to proposals when it is {proposal.to_faction}'s diplomatic round (currently {current})")

    proposal.status = "accepted" if data.accept else "declined"
    proposal.responded_at = datetime.now(timezone.utc)
    db.flush()

    _append_log_diplomacy(
        db, game, current_user,
        "diplomacy_proposal_accepted" if data.accept else "diplomacy_proposal_declined",
        {
            "from_faction": proposal.from_faction,
            "to_faction": proposal.to_faction,
            "text": proposal.text,
            "proposal_id": proposal.id,
        },
    )
    _auto_complete_if_done(db, game, phase, current_user)
    db.commit()
    db.refresh(phase)
    return _phase_out(phase, game)


@router.post("/end-round", response_model=DiplomacyPhaseOut)
def end_round(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game(db, game_id)
    phase = _get_or_create_phase(db, game, current_user)
    if phase is None:
        raise HTTPException(400, "Diplomacy is skipped this turn")
    if phase.status != "active":
        raise HTTPException(400, "Diplomacy phase is not active")

    order = _faction_order(game)
    current = _current_proposer(phase, order)
    if current is None:
        raise HTTPException(400, "No current proposer")

    if current not in _user_factions(game, current_user):
        raise HTTPException(403, f"Only the current proposer ({current}) can end the round")

    # Must have answered all incoming
    pending_for_me = [p for p in phase.proposals
                      if p.to_faction == current and p.status == "pending"]
    if pending_for_me:
        raise HTTPException(400, "You must respond to all incoming proposals before ending the round")

    # The last faction in impulse order normally cannot manually end their
    # round — the phase auto-completes when they've responded to all
    # pending. In TM they can announce self-deals during their own round,
    # so they need a manual "done" button to close the phase explicitly.
    is_last = phase.current_proposer_index >= len(order) - 1
    if is_last and game.game_type_code != "tm":
        raise HTTPException(
            400,
            "The last faction does not end its own round — the phase ends automatically when all incoming proposals are answered.",
        )

    _append_log_diplomacy(db, game, current_user, "diplomacy_round_ended", {
        "faction": current, "turn": phase.turn_number,
    })

    if is_last:
        # TM last faction explicitly closing the phase.
        phase.status = "completed"
        phase.completed_at = datetime.now(timezone.utc)
        _append_log_diplomacy(db, game, current_user, "diplomacy_phase_completed", {
            "turn": phase.turn_number,
        })
    else:
        # Advance to the next proposer.
        phase.current_proposer_index += 1
        # If we've just landed on the last faction in the order and they have
        # no pending proposals targeted at them, auto-complete immediately —
        # there's nothing for them to do (only applies outside TM).
        if game.game_type_code != "tm":
            _auto_complete_if_done(db, game, phase, current_user)

    db.commit()
    db.refresh(phase)
    return _phase_out(phase, game)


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

    proposal = (
        db.query(castle_models.CastleDiplomacyProposal)
        .join(castle_models.CastleDiplomacyPhase)
        .filter(
            castle_models.CastleDiplomacyProposal.id == proposal_id,
            castle_models.CastleDiplomacyPhase.game_id == game.id,
        ).first()
    )
    if not proposal:
        raise HTTPException(404, "Proposal not found")

    old_text = proposal.text
    new_text = data.text.strip()
    if old_text == new_text:
        # No-op
        return _phase_out(proposal.phase, game)

    proposal.text = new_text
    proposal.mod_edited = True
    db.flush()
    _append_log_diplomacy(db, game, current_user, "diplomacy_proposal_edited_by_mod", {
        "from_faction": proposal.from_faction,
        "to_faction": proposal.to_faction,
        "old_text": old_text,
        "new_text": new_text,
        "proposal_id": proposal.id,
    })
    db.commit()
    db.refresh(proposal.phase)
    return _phase_out(proposal.phase, game)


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
    order = _faction_order(game)
    from_f = data.from_faction.strip().lower()
    to_f   = data.to_faction.strip().lower()
    if from_f not in order or to_f not in order or from_f == to_f:
        raise HTTPException(400, "Invalid faction pair")

    proposal = castle_models.CastleDiplomacyProposal(
        phase_id=phase.id,
        from_faction=from_f,
        to_faction=to_f,
        text=data.text.strip(),
        status="accepted",
        mod_added=True,
        responded_at=datetime.now(timezone.utc),
    )
    db.add(proposal)
    db.flush()
    _append_log_diplomacy(db, game, current_user, "diplomacy_proposal_added_by_mod", {
        "from_faction": from_f,
        "to_faction": to_f,
        "text": data.text.strip(),
        "proposal_id": proposal.id,
    })
    db.commit()
    db.refresh(phase)
    return _phase_out(phase, game)

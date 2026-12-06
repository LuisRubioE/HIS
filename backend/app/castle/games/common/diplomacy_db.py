"""The Diplomacy rules' adapter: the database and the journal
(castle/games/common/diplomacy.py has the rules).

load(phase) gives the state in memory; save(...) writes it back: the phase's
status and proposer, each proposal (new ones get their id, answered ones their
time), then the journal lines, in order, the same as they always were.
"""
from datetime import datetime, timezone
from typing import Optional, Dict, List

from sqlalchemy.orm import Session

from ... import models as cm
from .diplomacy import DiplomacyState, Proposal
from .phase import Actor, Event


def actor(game: cm.CastleGame, user, db: Optional[Session] = None) -> Actor:
    """The user's seats; and the faction the moderator acts for in this
    request, if any (castle/acting.py)."""
    seats = [p for p in game.players if p.user_id == user.id and p.faction]
    factions = {p.faction for p in seats}
    if db is not None:
        from ... import acting
        f = acting.acting_for(db)
        if f and acting.is_moderator(game, user.id):
            factions.add(f)
    return Actor(factions=frozenset(factions),
                 moderator=any(p.faction == "moderator" for p in seats))


def load(game: cm.CastleGame, phase: cm.CastleDiplomacyPhase) -> DiplomacyState:
    return DiplomacyState(
        game_type=game.game_type_code, turn=phase.turn_number, status=phase.status,
        index=phase.current_proposer_index,
        proposals=[Proposal(p.id, p.from_faction, p.to_faction, p.text, p.status,
                            bool(p.mod_added), bool(p.mod_edited)) for p in phase.proposals])


def log(db: Session, game: cm.CastleGame, user, action_type: str, action_data: dict) -> None:
    """A journal line, and its push notification (never blocking)."""
    last = (db.query(cm.CastleActionLog).filter(cm.CastleActionLog.game_id == game.id)
            .order_by(cm.CastleActionLog.sequence_number.desc()).first())
    entry = cm.CastleActionLog(
        game_id=game.id, turn_number=game.current_turn or 1, user_id=user.id,
        user_name=user.display_name, action_type=action_type, action_data=action_data or {},
        sequence_number=(last.sequence_number + 1) if last else 1)
    db.add(entry)
    db.flush()
    try:
        from ... import push_dispatcher
        push_dispatcher.dispatch_castle_push(db, game, entry, user.id)
    except Exception as e:          # noqa: BLE001
        import logging
        logging.getLogger(__name__).exception(
            "Diplomacy push dispatch failed for action_type=%s: %s", action_type, e)


def save(db: Session, game: cm.CastleGame, phase: cm.CastleDiplomacyPhase, s: DiplomacyState,
         events: List[Event], user) -> None:
    now = datetime.now(timezone.utc)
    if s.status == "completed" and phase.status != "completed":
        phase.completed_at = now
    phase.status, phase.current_proposer_index = s.status, s.index
    rows: Dict[int, cm.CastleDiplomacyProposal] = {p.id: p for p in phase.proposals}
    new_ids: List[int] = []
    for p in s.proposals:
        if p.id is None:
            row = cm.CastleDiplomacyProposal(
                phase_id=phase.id, from_faction=p.from_faction, to_faction=p.to_faction, text=p.text,
                status=p.status, mod_added=p.mod_added, responded_at=now if p.status != "pending" else None)
            db.add(row)
            db.flush()
            p.id = row.id
            new_ids.append(row.id)
            continue
        row = rows.get(p.id)
        if row is None:
            continue
        if row.status == "pending" and p.status != "pending":
            row.responded_at = now
        row.status, row.text, row.mod_edited = p.status, p.text, p.mod_edited
    db.flush()
    for e in events:
        if "proposal_id" in e.data and e.data["proposal_id"] is None and new_ids:
            e.data["proposal_id"] = new_ids[0]
        log(db, game, user, e.action_type, e.data)

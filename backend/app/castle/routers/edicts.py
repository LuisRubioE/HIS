"""Edict phase routes for CASTLE (PIP games only).

The PIP Edict phase is a simpler cousin of TM's Headlines:
- Each of the five majors secretly commits ONE card as their edict (any card,
  even one that isn't playable — that one is simply discarded).
- When every major has committed, the phase reveals and resolves in a fixed
  order:
    1. The two cancel cards, if played as edicts: Holy Prayer (PIP-010) first,
       then Witchcraft (PIP-024). Their CP is ignored. Each MUST cancel one
       still-unresolved edict; Witchcraft may instead undo the cancellation
       Holy Prayer just made. If one cancels the other, no further cancel is
       needed.
    2. The remaining edicts, highest CP first; ties are broken by reversed
       impulse order (so the Papacy always wins a tie).
- There is no VP prize, no support card and no minor-power pick.
"""
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload

from ...database import get_db
from ... import models as his_models
from ..auth import get_castle_user
from .. import models as castle_models, deck_engine

router = APIRouter(prefix="/api/castle/games/{game_id}/pip/edicts", tags=["castle-edicts"])


# ── Constants ────────────────────────────────────────────────────────────────

# Normal turn/impulse order; ties in CP are broken by the REVERSE of this, so
# the Papacy (last here) resolves first on a tie.
PIP_IMPULSE_ORDER = ["seljuk", "byzantium", "hre", "normandy", "papacy"]

# The two cancel cards, in the order they must resolve.
CANCEL_CARD_ORDER = ["PIP-010", "PIP-024"]   # Holy Prayer, then Witchcraft
HOLY_PRAYER = "PIP-010"
WITCHCRAFT = "PIP-024"


# ── Schemas ──────────────────────────────────────────────────────────────────

class EdictSubmissionOut(BaseModel):
    id: int
    player_id: int
    faction: Optional[str] = None
    has_submitted: bool
    card_instance_id: Optional[int] = None
    card_name: Optional[str] = None
    card_natural_id: Optional[str] = None
    card_description: Optional[str] = None
    card_ops_value: Optional[int] = None
    # PIP alignment of the submitted card (e.g. "papacy" for Public Penance).
    # Only filled in when the card itself is visible to the viewer.
    aligned_faction: Optional[str] = None
    cp: Optional[int] = None
    order_index: Optional[int] = None
    is_cancel: bool = False
    cancelled: bool = False
    played: bool = False

    class Config:
        from_attributes = True


class EdictPhaseOut(BaseModel):
    id: int
    turn_number: int
    status: str                       # pending | revealed | completed | skipped
    current_index: int
    current_player_id: Optional[int] = None
    current_faction: Optional[str] = None
    current_kind: Optional[str] = None   # 'cancel' | 'edict' | None
    extra_state: dict
    submissions: List[EdictSubmissionOut]

    class Config:
        from_attributes = True


# ── Helpers ──────────────────────────────────────────────────────────────────

def _get_game(db: Session, game_id: int) -> castle_models.CastleGame:
    g = db.query(castle_models.CastleGame).filter(castle_models.CastleGame.id == game_id).first()
    if not g:
        raise HTTPException(404, "Game not found")
    return g


def _is_moderator(game: castle_models.CastleGame, user: his_models.User) -> bool:
    if user.role == his_models.UserRole.admin:
        return True
    return any(p.user_id == user.id and p.faction == "moderator" for p in game.players)


def _player_for_user(game, user, faction=None):
    matches = [p for p in game.players
               if p.user_id == user.id and p.faction and p.faction != "moderator"]
    if faction:
        return next((p for p in matches if p.faction == faction), None)
    return matches[0] if matches else None


def _edict_cp(card: castle_models.CastleCard) -> int:
    if card.ops_value_headline is not None:
        return card.ops_value_headline
    return card.ops_value or 0


def _reverse_impulse_index(faction: Optional[str]) -> int:
    """Lower = resolves earlier on a tie (Papacy first)."""
    try:
        return len(PIP_IMPULSE_ORDER) - 1 - PIP_IMPULSE_ORDER.index(faction or "")
    except ValueError:
        return 99


def _expected_players(game) -> list:
    return [p for p in game.players if p.faction and p.faction != "moderator"]


def _diplomacy_completed(db, game, turn) -> bool:
    ph = (
        db.query(castle_models.CastleDiplomacyPhase)
        .filter(
            castle_models.CastleDiplomacyPhase.game_id == game.id,
            castle_models.CastleDiplomacyPhase.turn_number == turn,
        )
        .first()
    )
    return bool(ph and ph.status == "completed")


def _get_phase(db, game) -> Optional[castle_models.CastleEdictPhase]:
    turn = game.current_turn or 1
    return (
        db.query(castle_models.CastleEdictPhase)
        .filter(
            castle_models.CastleEdictPhase.game_id == game.id,
            castle_models.CastleEdictPhase.turn_number == turn,
        )
        .first()
    )


def _get_or_create_phase(db, game, force=False) -> Optional[castle_models.CastleEdictPhase]:
    if game.game_type_code != "pip":
        return None
    phase = _get_phase(db, game)
    if phase:
        return phase
    if game.status not in ("setup", "active"):
        return None
    turn = game.current_turn or 1
    # Opens once the turn's diplomacy phase has completed — or, on Turn 1, once
    # the scripted opening (Civitate → limited diplomacy → Macedonian → limited
    # diplomacy) has finished — or on an explicit force ("Start now").
    opening = (game.game_variables or {}).get("pip_turn1") or {}
    turn1_ready = turn == 1 and opening.get("step") == "done"
    if not force and not turn1_ready and not _diplomacy_completed(db, game, turn):
        return None
    phase = castle_models.CastleEdictPhase(
        game_id=game.id, turn_number=turn, status="pending", current_index=0, extra_state={},
    )
    db.add(phase)
    db.flush()
    deck_engine._log(db, game.id, turn, None, "system", "edict_phase_started", {"turn": turn})
    db.commit()
    db.refresh(phase)
    return phase


def _current_sub(phase) -> Optional[castle_models.CastleEdictSubmission]:
    return next((s for s in phase.submissions if s.order_index == phase.current_index), None)


def _discard_instance(inst) -> None:
    inst.state = "discarded"
    if not deck_engine._is_home(inst.card):
        inst.held_by_player_id = None
    inst.played_at = datetime.now(timezone.utc)


def _phase_out(phase, game, viewer_user_id, viewer_is_mod) -> EdictPhaseOut:
    if phase is None:
        return EdictPhaseOut(
            id=0, turn_number=game.current_turn or 1, status="skipped",
            current_index=0, extra_state={}, submissions=[],
        )
    revealed = phase.status in ("revealed", "completed")
    subs_out: List[EdictSubmissionOut] = []
    for p in game.players:
        if not p.faction or p.faction == "moderator":
            continue
        sub = next((s for s in phase.submissions if s.player_id == p.id), None)
        if sub is None:
            subs_out.append(EdictSubmissionOut(
                id=0, player_id=p.id, faction=p.faction, has_submitted=False))
            continue
        show = revealed or viewer_is_mod or (sub.player.user_id == viewer_user_id)
        card = sub.card.card if sub.card else None
        subs_out.append(EdictSubmissionOut(
            id=sub.id, player_id=p.id, faction=p.faction, has_submitted=True,
            card_instance_id=sub.card_instance_id if show else None,
            card_name=card.name if (show and card) else None,
            card_natural_id=card.card_natural_id if (show and card) else None,
            card_description=card.description if (show and card) else None,
            card_ops_value=card.ops_value if (show and card) else None,
            aligned_faction=(
                deck_engine._pip_card_aligned_faction(game, card)
                if (show and card) else None
            ),
            cp=sub.cp if revealed else None,
            order_index=sub.order_index if revealed else None,
            is_cancel=sub.is_cancel if revealed else False,
            cancelled=sub.cancelled if revealed else False,
            played=sub.played,
        ))
    cur = _current_sub(phase) if phase.status == "revealed" else None
    return EdictPhaseOut(
        id=phase.id, turn_number=phase.turn_number, status=phase.status,
        current_index=phase.current_index,
        current_player_id=cur.player_id if cur else None,
        current_faction=cur.player.faction if cur else None,
        current_kind=("cancel" if cur and cur.is_cancel else "edict") if cur else None,
        extra_state=phase.extra_state or {},
        submissions=subs_out,
    )


def _do_reveal(db, game, phase) -> None:
    subs = list(phase.submissions)
    for s in subs:
        card = s.card.card
        s.cp = _edict_cp(card)
        s.is_cancel = card.card_natural_id in CANCEL_CARD_ORDER

    cancels = [s for s in subs if s.is_cancel]
    cancels.sort(key=lambda s: CANCEL_CARD_ORDER.index(s.card.card.card_natural_id))
    normals = [s for s in subs if not s.is_cancel]
    # CP desc, then reversed impulse (Papacy first).
    normals.sort(key=lambda s: (-(s.cp or 0), _reverse_impulse_index(s.player.faction)))

    for idx, s in enumerate(cancels + normals):
        s.order_index = idx

    phase.status = "revealed"
    phase.current_index = 0
    phase.revealed_at = datetime.now(timezone.utc)
    db.flush()

    order_payload = [{
        "order": s.order_index,
        "faction": s.player.faction,
        "card_name": s.card.card.name,
        "card_natural_id": s.card.card.card_natural_id,
        "cp": s.cp,
        "is_cancel": s.is_cancel,
    } for s in sorted(subs, key=lambda x: x.order_index)]
    deck_engine._log(db, game.id, phase.turn_number, None, "system",
                     "edict_revealed", {"order": order_payload})
    _auto_skip(db, game, phase)


def _auto_skip(db, game, phase) -> None:
    """Advance past any already-resolved / cancelled submissions, disposing of
    cancelled edicts. Completes the phase when nothing is left to resolve."""
    while True:
        cur = _current_sub(phase)
        if cur is None:
            _complete(db, game, phase)
            return
        if cur.played:
            phase.current_index += 1
            db.flush()
            continue
        if cur.cancelled:
            # A cancelled edict is discarded with no effect and skipped.
            if cur.card and cur.card.state in ("edict_committed", "in_hand"):
                _discard_instance(cur.card)
            cur.played = True
            db.flush()
            deck_engine._log(db, game.id, phase.turn_number, None, "system",
                             "edict_cancelled_skipped",
                             {"faction": cur.player.faction,
                              "card_name": cur.card.card.name})
            phase.current_index += 1
            db.flush()
            continue
        return  # a live submission awaits its owner's action


def _complete(db, game, phase) -> None:
    phase.status = "completed"
    phase.completed_at = datetime.now(timezone.utc)
    db.flush()
    deck_engine._log(db, game.id, phase.turn_number, None, "system",
                     "edict_phase_completed", {"turn": phase.turn_number})


# ── Endpoints ────────────────────────────────────────────────────────────────

@router.get("", response_model=EdictPhaseOut)
def get_edicts(game_id: int, db: Session = Depends(get_db),
               current_user: his_models.User = Depends(get_castle_user)):
    game = _get_game(db, game_id)
    phase = _get_or_create_phase(db, game)
    if phase is not None and phase.status == "pending":
        expected = len(_expected_players(game))
        if expected > 0 and len(phase.submissions) >= expected:
            _do_reveal(db, game, phase)
            db.commit()
            db.refresh(phase)
    return _phase_out(phase, game, current_user.id, _is_moderator(game, current_user))


@router.post("/start", response_model=EdictPhaseOut)
def start_edicts(game_id: int, db: Session = Depends(get_db),
                 current_user: his_models.User = Depends(get_castle_user)):
    """Force-open the Edict phase for the current turn (any player/mod). Used
    until the turn-1 / phase sequencing is fully wired."""
    game = _get_game(db, game_id)
    if game.game_type_code != "pip":
        raise HTTPException(400, "Not a PIP game")
    if not (_player_for_user(game, current_user) or _is_moderator(game, current_user)):
        raise HTTPException(403, "Only players or the moderator can start the Edict phase")
    phase = _get_or_create_phase(db, game, force=True)
    if phase is None:
        raise HTTPException(400, "Edict phase cannot start now")
    return _phase_out(phase, game, current_user.id, _is_moderator(game, current_user))


@router.post("/submit", response_model=EdictPhaseOut)
def submit(game_id: int, card_instance_id: int = Body(..., embed=True, gt=0),
           faction: Optional[str] = Query(None),
           db: Session = Depends(get_db),
           current_user: his_models.User = Depends(get_castle_user)):
    game = _get_game(db, game_id)
    phase = _get_or_create_phase(db, game)
    if phase is None:
        raise HTTPException(400, "Edict phase is not open for this game/turn")
    if phase.status != "pending":
        raise HTTPException(400, "Edict phase is not accepting submissions")
    player = _player_for_user(game, current_user, faction)
    if player is None:
        my = [p.faction for p in game.players
              if p.user_id == current_user.id and p.faction and p.faction != "moderator"]
        if len(my) > 1 and not faction:
            raise HTTPException(400, "You control multiple factions — specify which one with ?faction=")
        raise HTTPException(403, "Only confirmed non-moderator players can submit")

    inst = (db.query(castle_models.CastleGameCardInstance)
            .options(joinedload(castle_models.CastleGameCardInstance.card))
            .filter(castle_models.CastleGameCardInstance.id == card_instance_id,
                    castle_models.CastleGameCardInstance.game_id == game.id)
            .first())
    if not inst:
        raise HTTPException(404, "Card not found")

    existing = next((s for s in phase.submissions if s.player_id == player.id), None)
    # Release a previously-committed card back to hand so a re-pick validates.
    if existing is not None and existing.card and existing.card.state == "edict_committed":
        existing.card.state = "in_hand"
        db.flush()

    if inst.state != "in_hand" or inst.held_by_player_id != player.id:
        raise HTTPException(400, "The edict card must be in your hand")
    if inst.deck_type != "main":
        raise HTTPException(400, "The edict must come from the main deck")

    if existing is not None:
        existing.card_instance_id = inst.id
    else:
        phase.submissions.append(castle_models.CastleEdictSubmission(
            player_id=player.id, card_instance_id=inst.id))
    inst.state = "edict_committed"
    db.flush()
    deck_engine._log(db, game.id, phase.turn_number, current_user.id,
                     current_user.display_name, "edict_submission",
                     {"faction": player.faction, "updated": existing is not None})

    if len(phase.submissions) >= len(_expected_players(game)):
        _do_reveal(db, game, phase)
    db.commit()
    db.refresh(phase)
    return _phase_out(phase, game, current_user.id, _is_moderator(game, current_user))


def _require_current(db, game, phase, current_user, kind):
    if phase is None or phase.status != "revealed":
        raise HTTPException(400, "Edict phase is not in the resolve stage")
    cur = _current_sub(phase)
    if cur is None:
        raise HTTPException(400, "Nothing to resolve")
    if kind == "cancel" and not cur.is_cancel:
        raise HTTPException(400, "The current edict is not a cancel card")
    if kind == "edict" and cur.is_cancel:
        raise HTTPException(400, "The current step is a cancel card")
    if cur.player.user_id != current_user.id:
        raise HTTPException(403, "Only the current edict's player can act")
    return cur


@router.post("/cancel", response_model=EdictPhaseOut)
def cancel_edict(game_id: int,
                 target_submission_id: Optional[int] = Body(None, embed=True),
                 restore: bool = Body(False, embed=True),
                 db: Session = Depends(get_db),
                 current_user: his_models.User = Depends(get_castle_user)):
    """The current cancel card cancels one still-unresolved edict. Witchcraft
    may instead pass restore=True to undo the cancellation Holy Prayer made."""
    game = _get_game(db, game_id)
    phase = _get_or_create_phase(db, game)
    cur = _require_current(db, game, phase, current_user, "cancel")
    nat = cur.card.card.card_natural_id
    es = dict(phase.extra_state or {})

    if restore:
        if nat != WITCHCRAFT:
            raise HTTPException(400, "Only Witchcraft can undo a cancellation")
        tgt_id = es.get("holy_prayer_target")
        tgt = next((s for s in phase.submissions if s.id == tgt_id), None)
        if tgt is None or not tgt.cancelled:
            raise HTTPException(400, "There is no Holy Prayer cancellation to undo")
        tgt.cancelled = False
        es["witchcraft_restored"] = tgt.id
    else:
        tgt = next((s for s in phase.submissions if s.id == target_submission_id), None)
        if tgt is None or tgt.id == cur.id:
            raise HTTPException(400, "Choose another edict to cancel")
        # A cancel card may cancel ANY other still-unresolved edict — including
        # the other cancel card (Holy Prayer ↔ Witchcraft cancel each other).
        if tgt.cancelled or tgt.played:
            raise HTTPException(400, "That edict is no longer available to cancel")
        tgt.cancelled = True
        if nat == HOLY_PRAYER:
            es["holy_prayer_target"] = tgt.id

    # The cancel card is spent — no other effect.
    if cur.card and cur.card.state in ("edict_committed", "in_hand"):
        _discard_instance(cur.card)
    cur.played = True
    phase.extra_state = es
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(phase, "extra_state")
    db.flush()
    deck_engine._log(db, game.id, phase.turn_number, current_user.id,
                     current_user.display_name, "edict_cancel",
                     {"faction": cur.player.faction,
                      "card_name": cur.card.card.name,
                      "restore": restore,
                      "target_faction": tgt.player.faction})
    phase.current_index += 1
    db.flush()
    _auto_skip(db, game, phase)
    db.commit()
    db.refresh(phase)
    return _phase_out(phase, game, current_user.id, _is_moderator(game, current_user))


@router.post("/play-current", response_model=EdictPhaseOut)
def play_current(game_id: int, notes: str = Body("", embed=True),
                 pip_disposition: Optional[str] = Body(None, embed=True),
                 pip_target: Optional[str] = Body(None, embed=True),
                 db: Session = Depends(get_db),
                 current_user: his_models.User = Depends(get_castle_user)):
    """Play the current edict as its event. Special cards that need a target
    (e.g. PIP-152) or an on-table disposition pass pip_target / pip_disposition,
    computed client-side from the full board state — same as a normal hand play."""
    game = _get_game(db, game_id)
    phase = _get_or_create_phase(db, game)
    cur = _require_current(db, game, phase, current_user, "edict")
    cur.card.state = "in_hand"
    db.flush()
    try:
        deck_engine.play_card(db, game, cur.player, cur.card, "event",
                              current_user.id, current_user.display_name, notes or "",
                              pip_disposition=pip_disposition, pip_target=pip_target)
    except ValueError as exc:
        cur.card.state = "edict_committed"
        db.flush()
        raise HTTPException(400, str(exc))
    cur.played = True
    db.flush()
    phase.current_index += 1
    db.flush()
    _auto_skip(db, game, phase)
    db.commit()
    db.refresh(phase)
    return _phase_out(phase, game, current_user.id, _is_moderator(game, current_user))


@router.post("/discard-current", response_model=EdictPhaseOut)
def discard_current(game_id: int, notes: str = Body("", embed=True),
                    db: Session = Depends(get_db),
                    current_user: his_models.User = Depends(get_castle_user)):
    """Discard the current edict without playing it (a card that isn't playable
    as an edict is simply discarded)."""
    game = _get_game(db, game_id)
    phase = _get_or_create_phase(db, game)
    cur = _require_current(db, game, phase, current_user, "edict")
    _discard_instance(cur.card)
    cur.played = True
    db.flush()
    deck_engine._log(db, game.id, phase.turn_number, current_user.id,
                     current_user.display_name, "edict_discarded",
                     {"faction": cur.player.faction, "card_name": cur.card.card.name})
    phase.current_index += 1
    db.flush()
    _auto_skip(db, game, phase)
    db.commit()
    db.refresh(phase)
    return _phase_out(phase, game, current_user.id, _is_moderator(game, current_user))

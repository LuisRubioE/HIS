"""Headlines phase routes for CASTLE (TM games only).

Lifecycle:
- A phase is lazily created when any /tm/headlines GET happens on a TM
  game that has no active phase for the current turn. For Turn 1 it
  starts immediately (no preceding diplomacy); for Turn 2-7 it starts
  once the diplomacy phase for that turn has status='completed'.
- Each non-moderator player secretly picks 2 cards from hand: 1 headline
  + 1 support, submitted via /submit. Submissions cannot be edited.
- When the 4th submission lands the system auto-reveals: support cards
  are evaluated by CP (ops_value_headline override, then ops_value),
  tie-broken by lower current_vp, then by impulse order. Ranks 1..4 are
  assigned. All four supports go to discard. The rank-4 headline is also
  discarded immediately — that player loses their event but later picks
  a minor power.
- After reveal the phase resolves rank-by-rank: the rank N player plays
  their headline (event for non-mandatory, event+CP for mandatory). For
  rank #2 the system rolls a d6 right when its turn starts. Once rank #3
  finishes, the rank #4 player is asked to pick a minor power; that ends
  the phase.
"""
import logging
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload

from ...database import get_db, engine as _engine
from ... import models as his_models
from ..auth import get_castle_user
from .. import models as castle_models, deck_engine

router = APIRouter(prefix="/api/castle/games/{game_id}/tm/headlines", tags=["castle-headlines"])


# ── Constants ────────────────────────────────────────────────────────────────

# The rules' decisions live in castle/games/tm/headlines.py; these routes
# load the rows, play the cards through the engine and write the journal.
from ..games.tm import headlines as rules

logger = logging.getLogger(__name__)

# Impulse order used for tie-breaking the rank assignment.
TM_IMPULSE_ORDER = rules.IMPULSE_ORDER

# Card-type filters per slot. Resources / treasure are never eligible —
# Headlines is a main-deck affair.
HEADLINE_ALLOWED_TYPES = rules.HEADLINE_ALLOWED_TYPES
SUPPORT_ALLOWED_TYPES  = rules.SUPPORT_ALLOWED_TYPES

MINOR_POWERS = rules.MINOR_POWERS


# ── Schemas ──────────────────────────────────────────────────────────────────

class HeadlineSubmissionOut(BaseModel):
    id: int
    player_id: int
    faction: Optional[str] = None
    has_submitted: bool
    headline_card_instance_id: Optional[int] = None
    support_card_instance_id: Optional[int] = None
    headline_card_name: Optional[str] = None
    support_card_name: Optional[str] = None
    headline_card_natural_id: Optional[str] = None
    support_card_natural_id: Optional[str] = None
    headline_card_description: Optional[str] = None
    headline_card_type: Optional[str] = None
    headline_card_ops_value: Optional[int] = None
    support_cp: Optional[int] = None
    rank: Optional[int] = None
    headline_played: bool = False
    headline_missing: bool = False      # the moderator moved the card: this rank can only be passed on

    class Config:
        from_attributes = True


class HeadlinesPhaseOut(BaseModel):
    id: int
    turn_number: int
    status: str  # pending | revealed | completed | skipped
    current_rank: int
    current_rank_player_id: Optional[int] = None
    current_rank_faction: Optional[str] = None
    extra_state: dict
    submissions: List[HeadlineSubmissionOut]
    minor_powers: List[str]

    class Config:
        from_attributes = True


class SubmitIn(BaseModel):
    headline_card_instance_id: int = Field(..., gt=0, lt=2 ** 31)
    support_card_instance_id: int  = Field(..., gt=0, lt=2 ** 31)


class PlayHeadlineIn(BaseModel):
    notes: str = ""


class PickMinorPowerIn(BaseModel):
    minor_power: str = Field("", max_length=30)
    player: Optional[str] = None          # whose influence marker moves (any player's, 10)
    delta: int = 1                        # +1 up, -1 down
    skip: bool = False                    # "you may": no move at all


class AdminTradeoffIn(BaseModel):
    accept: bool


# ── Helpers ──────────────────────────────────────────────────────────────────

def _get_game(db: Session, game_id: int) -> castle_models.CastleGame:
    g = db.query(castle_models.CastleGame).filter(castle_models.CastleGame.id == game_id).first()
    if not g:
        raise HTTPException(404, "Game not found")
    return g


def _user_factions(game: castle_models.CastleGame, user: his_models.User) -> set:
    return {p.faction for p in game.players if p.user_id == user.id and p.faction}


def _tm_held(db: Session, game: castle_models.CastleGame, user: his_models.User) -> None:
    """TM: a question, or the naval battle of a war that has just begun (9.4), goes first."""
    if game.game_type_code == "tm":
        from .gameplay import _tm_held_guard
        _tm_held_guard(db, game, user)


def _is_moderator(game: castle_models.CastleGame, user: his_models.User) -> bool:
    # the moderator's seat only: a site admin has no moderator powers in a game (he may be playing it)
    return any(p.user_id == user.id and p.faction == "moderator" for p in game.players)


def _diplomacy_phase_for_turn(
    db: Session, game: castle_models.CastleGame, turn: int,
) -> Optional[castle_models.CastleDiplomacyPhase]:
    return (
        db.query(castle_models.CastleDiplomacyPhase)
        .filter(
            castle_models.CastleDiplomacyPhase.game_id == game.id,
            castle_models.CastleDiplomacyPhase.turn_number == turn,
        )
        .first()
    )


def _diplomacy_ready_to_yield_to_headlines(
    db: Session, game: castle_models.CastleGame, turn: int,
) -> bool:
    """True iff Headlines is allowed to open for the given turn."""
    from .. import tm_espionage
    if turn == 1:
        # TM Turn 1 has no diplomacy; Espionage may still be played first
        return tm_espionage.ready(db, game)
    phase = _diplomacy_phase_for_turn(db, game, turn)
    if not (phase and phase.status == "completed"):
        return False
    # then the Ransom and War Segments (9.3, 9.4), and Espionage just before
    from .. import tm_diplomacy
    return tm_diplomacy.done(db, game) and tm_espionage.ready(db, game)


def _get_or_create_phase(
    db: Session, game: castle_models.CastleGame,
) -> Optional[castle_models.CastleHeadlinesPhase]:
    """Return the Headlines phase for the current turn, creating it when
    it's time. Returns None for games where Headlines doesn't apply
    (non-TM) or where Headlines isn't allowed to open yet (diplomacy
    still in progress)."""
    if game.game_type_code != "tm":
        return None
    if game.status not in ("setup", "active"):
        return (
            db.query(castle_models.CastleHeadlinesPhase)
            .filter(castle_models.CastleHeadlinesPhase.game_id == game.id)
            .order_by(castle_models.CastleHeadlinesPhase.turn_number.desc())
            .first()
        )

    turn = game.current_turn or 1
    phase = (
        db.query(castle_models.CastleHeadlinesPhase)
        .filter(
            castle_models.CastleHeadlinesPhase.game_id == game.id,
            castle_models.CastleHeadlinesPhase.turn_number == turn,
        )
        .first()
    )
    if phase:
        return phase

    if not _diplomacy_ready_to_yield_to_headlines(db, game, turn):
        return None

    from ..commands import reread_for_write
    if reread_for_write(db):              # several pages read at once: one of them creates it
        return _get_or_create_phase(db, game)
    phase = castle_models.CastleHeadlinesPhase(
        game_id=game.id, turn_number=turn,
        status="pending", current_rank=0, extra_state={},
    )
    db.add(phase)
    db.flush()
    deck_engine._log(
        db, game.id, turn, None, "system",
        "headlines_phase_started", {"turn": turn},
    )
    db.commit()
    db.refresh(phase)
    return phase


def _support_cp(card: castle_models.CastleCard) -> int:
    return rules.support_cp(card.ops_value_headline, card.ops_value)


def _player_for_user(
    game: castle_models.CastleGame, user: his_models.User, faction: Optional[str] = None,
) -> Optional[castle_models.CastleGamePlayer]:
    matches = [p for p in game.players
               if p.user_id == user.id and p.faction and p.faction != "moderator"]
    if faction and not any(p.faction == faction for p in matches):
        from .. import acting                    # the moderator acting for that player
        s = acting.seat_of(game, user.id, faction)
        return s if s is not None and s.faction != "moderator" else None
    if faction:
        for p in matches:
            if p.faction == faction:
                return p
        return None
    return matches[0] if matches else None


def _impulse_index(faction: Optional[str]) -> int:
    return rules.impulse_index(faction)


def _phase_out(
    phase: Optional[castle_models.CastleHeadlinesPhase],
    game: castle_models.CastleGame,
    viewer_user_id: int,
    viewer_is_mod: bool,
) -> HeadlinesPhaseOut:
    """Serialise the phase. While status='pending', other players' picks
    are hidden — only the viewer's own submission shows its cards. The
    moderator (or an admin) can see everything at all times."""
    if phase is None:
        # Synthetic 'skipped' shape so the frontend can show a placeholder.
        return HeadlinesPhaseOut(
            id=0,
            turn_number=game.current_turn or 1,
            status="skipped",
            current_rank=0,
            current_rank_player_id=None,
            current_rank_faction=None,
            extra_state={},
            submissions=[],
            minor_powers=MINOR_POWERS,
        )

    subs_out: List[HeadlineSubmissionOut] = []
    revealed = phase.status in ("revealed", "completed")
    for p in game.players:
        if not p.faction or p.faction == "moderator":
            continue
        sub = next((s for s in phase.submissions if s.player_id == p.id), None)
        if sub is None:
            subs_out.append(HeadlineSubmissionOut(
                id=0, player_id=p.id, faction=p.faction, has_submitted=False,
            ))
            continue

        show_cards = revealed or viewer_is_mod or (sub.player.user_id == viewer_user_id)
        headline_inst = sub.headline_card
        support_inst  = sub.support_card
        subs_out.append(HeadlineSubmissionOut(
            id=sub.id,
            player_id=p.id,
            faction=p.faction,
            has_submitted=True,
            headline_card_instance_id=headline_inst.id if (show_cards and headline_inst) else None,
            support_card_instance_id=support_inst.id if (show_cards and support_inst) else None,
            headline_card_name=headline_inst.card.name if (show_cards and headline_inst) else None,
            support_card_name=support_inst.card.name if (show_cards and support_inst) else None,
            headline_card_natural_id=headline_inst.card.card_natural_id if (show_cards and headline_inst) else None,
            support_card_natural_id=support_inst.card.card_natural_id if (show_cards and support_inst) else None,
            headline_card_description=headline_inst.card.description if (show_cards and headline_inst) else None,
            headline_card_type=headline_inst.card.card_type if (show_cards and headline_inst) else None,
            headline_card_ops_value=headline_inst.card.ops_value if (show_cards and headline_inst) else None,
            support_cp=sub.support_cp if revealed else None,
            rank=sub.rank if revealed else None,
            headline_played=sub.headline_played,
            headline_missing=deck_engine.tm_headline_missing(phase, sub),
        ))

    current_player_id = None
    current_faction = None
    if phase.status == "revealed" and 1 <= phase.current_rank <= 4:
        cur_sub = next((s for s in phase.submissions if s.rank == phase.current_rank), None)
        if cur_sub:
            current_player_id = cur_sub.player_id
            current_faction = cur_sub.player.faction

    return HeadlinesPhaseOut(
        id=phase.id,
        turn_number=phase.turn_number,
        status=phase.status,
        current_rank=phase.current_rank,
        current_rank_player_id=current_player_id,
        current_rank_faction=current_faction,
        extra_state=phase.extra_state or {},
        submissions=subs_out,
        minor_powers=MINOR_POWERS,
    )


def _do_reveal(
    db: Session,
    game: castle_models.CastleGame,
    phase: castle_models.CastleHeadlinesPhase,
) -> None:
    """Compute CP, assign ranks, discard supports + rank-4 headline, log
    the reveal, and arm rank #1 (and roll the d6 for #2 if rank #1 has
    nothing to do — but we wait until rank #1 finishes before rolling)."""
    submissions = list(phase.submissions)
    # Compute CP for every support.
    for s in submissions:
        s.support_cp = _support_cp(s.support_card.card)

    # CP desc, VP asc, impulse order asc
    ordered = rules.rank_order((s, s.support_cp, s.player.current_vp, s.player.faction) for s in submissions)
    for idx, s in enumerate(ordered, start=1):
        s.rank = idx
    db.flush()

    # Move all supports → discarded. held_by_player_id is preserved for HCs
    # by the engine's general rule (so they return to their owner next turn).
    for s in submissions:
        support_inst = s.support_card
        support_inst.state = "discarded"
        if not deck_engine._is_home(support_inst.card):
            support_inst.held_by_player_id = None
        support_inst.played_at = datetime.now(timezone.utc)
    db.flush()

    # TM: support HCs count toward the 2-HC-per-turn limit.
    if game.game_type_code == "tm":
        for s in submissions:
            if deck_engine._is_home(s.support_card.card):
                deck_engine._tm_note_hc_play(
                    db, game, s.player.faction, phase.turn_number,
                    None, "system", s.support_card.card,
                )

    # Rank-4 headline → discarded immediately (no event resolution).
    rank4 = next((s for s in submissions if s.rank == 4), None)
    if rank4:
        h = rank4.headline_card
        h.state = "discarded"
        if not deck_engine._is_home(h.card):
            h.held_by_player_id = None
        h.played_at = datetime.now(timezone.utc)
        # The headline is considered "played" (in the sense that it has been
        # consumed by the phase) so we don't need to wait on it.
        rank4.headline_played = True
        db.flush()
        # TM: rank-4 HC headline also counts toward the 2-HC-per-turn limit.
        # (Ranks 1–3 go through play_card, which handles the counter itself.)
        if game.game_type_code == "tm" and deck_engine._is_home(h.card):
            deck_engine._tm_note_hc_play(
                db, game, rank4.player.faction, phase.turn_number,
                None, "system", h.card,
            )

    phase.status = "revealed"
    phase.current_rank = 1
    phase.revealed_at = datetime.now(timezone.utc)
    db.flush()

    # Reveal log: include the ordered ranking with everyone's two cards.
    reveal_payload = []
    for s in sorted(submissions, key=lambda x: x.rank):
        reveal_payload.append({
            "rank": s.rank,
            "faction": s.player.faction,
            "support_card_name": s.support_card.card.name,
            "support_card_natural_id": s.support_card.card.card_natural_id,
            "support_cp": s.support_cp,
            "headline_card_name": s.headline_card.card.name,
            "headline_card_natural_id": s.headline_card.card.card_natural_id,
        })
    deck_engine._log(
        db, game.id, phase.turn_number, None, "system",
        "headlines_revealed", {"order": reveal_payload},
    )

    # Rank-1 message: eligible for +1 VP (player must record manually).
    rank1 = next((s for s in submissions if s.rank == 1), None)
    if rank1:
        _headline_vp(db, game, rank1.player.faction, f"Headline Event, 1st place (Turn {phase.turn_number})")
        deck_engine._log(
            db, game.id, phase.turn_number, None, "system",
            "headlines_rank1_bonus", {
                "faction": rank1.player.faction,
                "message": rules.RANK1_MESSAGE,
            },
        )


def _roll_d6_for_rank2(
    db: Session,
    game: castle_models.CastleGame,
    phase: castle_models.CastleHeadlinesPhase,
) -> None:
    """Called once when current_rank transitions to 2."""
    rank2 = next((s for s in phase.submissions if s.rank == 2), None)
    if rank2 is None:
        return
    es = dict(phase.extra_state or {})
    if "rank2_d6" in es:
        return  # already rolled
    from ..rng import rng_for
    roll = rng_for(db, game).die(why="TM Headlines rank 2")
    eff = deck_engine._effective_ruler(game, rank2.player.faction)
    outcome, message = rules.rank2_outcome(roll, eff["admin"] if eff else None)
    es["rank2_d6"] = roll
    es["rank2_outcome"] = outcome
    phase.extra_state = es
    db.flush()
    if outcome == "vp":
        _headline_vp(db, game, rank2.player.faction, f"Headline Event, 2nd place, roll {roll} (Turn {phase.turn_number})")
    deck_engine._log(
        db, game.id, phase.turn_number, None, "system",
        "headlines_rank2_dice", {
            "faction": rank2.player.faction,
            "result": roll,
            "outcome": outcome,
            "message": message,
        },
    )


def _advance_rank(
    db: Session,
    game: castle_models.CastleGame,
    phase: castle_models.CastleHeadlinesPhase,
    from_player: castle_models.CastleGamePlayer,
) -> None:
    """Advance past `from_player`'s rank — but only if their rank is
    still the phase's current rank. This makes the advance an idempotent
    operation keyed to who just acted, instead of a blind '+1' that a
    double-click could fire twice.

    Concrete failure this closes: two overlapping /play-current requests
    from the rank-1 player each ran phase.current_rank += 1 (once from
    rank 1 and once from rank 2), leaving the rank-2 submission
    stranded. With this guard, the second call sees that from_player's
    rank is 1 but the current rank is already 2 → no-op, and a
    headlines_advance_stale entry lands in the journal."""
    player_sub = next(
        (s for s in phase.submissions if s.player_id == from_player.id),
        None,
    )
    step, nxt = rules.after_turn(phase.current_rank, player_sub.rank if player_sub else None)
    if step == "none":
        return
    if step == "stale":
        deck_engine._log(
            db, game.id, phase.turn_number, None, "system",
            "headlines_advance_stale", {
                "faction": from_player.faction,
                "player_rank": player_sub.rank,
                "current_rank": phase.current_rank,
                "message": "advance attempted from a stale rank — refused",
            },
        )
        db.flush()
        return
    phase.current_rank = nxt
    db.flush()
    if step == "roll_rank2":
        _roll_d6_for_rank2(db, game, phase)
    elif step == "prompt_rank4":
        # Rank 4: the player needs to pick a minor power.
        rank4 = next((s for s in phase.submissions if s.rank == 4), None)
        if rank4:
            deck_engine._log(
                db, game.id, phase.turn_number, None, "system",
                "headlines_rank4_prompt", {
                    "faction": rank4.player.faction,
                    "message": rules.RANK4_MESSAGE,
                },
            )
    elif step == "complete":
        _complete_phase(db, game, phase)


def _complete_phase(
    db: Session,
    game: castle_models.CastleGame,
    phase: castle_models.CastleHeadlinesPhase,
) -> None:
    phase.status = "completed"
    phase.completed_at = datetime.now(timezone.utc)
    db.flush()
    deck_engine._log(
        db, game.id, phase.turn_number, None, "system",
        "headlines_phase_completed", {"turn": phase.turn_number},
    )
    # 10: the Naval Escort and Troop Deployment Segments come next
    from .. import tm_spring
    tm_spring.start(db, game)


# ── Endpoints ────────────────────────────────────────────────────────────────

@router.get("", response_model=HeadlinesPhaseOut)
def get_headlines(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game(db, game_id)
    phase = _get_or_create_phase(db, game)
    # Self-heal: if all expected submissions are already in but the reveal
    # never fired (e.g. older games created before the auto-reveal fix),
    # trigger it now so the phase doesn't stay stuck on 'pending'.
    if phase is not None and phase.status == "pending":
        expected = len([p for p in game.players
                        if p.faction and p.faction != "moderator"])
        if expected > 0 and len(phase.submissions) >= expected:
            _do_reveal(db, game, phase)
            db.commit()
            db.refresh(phase)
    return _phase_out(phase, game, current_user.id, _is_moderator(game, current_user))


@router.post("/skip", response_model=HeadlinesPhaseOut)
def skip_headlines(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """The moderator's correction: this turn's Headline Phase is skipped before the
    cards are revealed (the cards chosen go back to their hands) and the Spring
    Phase follows. Until the Headlines are over no impulse card is played
    (deck_engine._tm_in_action_phase), so this is the way past them by hand."""
    game = _get_game(db, game_id)
    if game.game_type_code != "tm" or game.status != "active":
        raise HTTPException(400, "Only an active Tanto Monta game has a Headline Phase")
    if not _is_moderator(game, current_user):
        raise HTTPException(403, "Only the moderator skips the Headlines")
    turn = game.current_turn or 1
    phase = (db.query(castle_models.CastleHeadlinesPhase)
             .filter_by(game_id=game.id, turn_number=turn).first())
    if phase is None:
        phase = castle_models.CastleHeadlinesPhase(game_id=game.id, turn_number=turn, status="pending",
                                                   current_rank=0, extra_state={})
        db.add(phase)
        db.flush()
    if phase.status != "pending":
        raise HTTPException(400, "The Headlines are already revealed or over this turn")
    for sub in list(phase.submissions):
        deck_engine.tm_headline_take_back(db, phase, sub)
    phase.status = "skipped"
    phase.completed_at = datetime.now(timezone.utc)
    db.flush()
    deck_engine._log(db, game.id, turn, current_user.id, current_user.display_name, "headlines_phase_skipped", {"turn": turn})
    from .. import tm_spring
    tm_spring.start(db, game)
    db.commit()
    db.refresh(phase)
    return _phase_out(phase, game, current_user.id, True)


@router.post("/submit", response_model=HeadlinesPhaseOut)
def submit(
    game_id: int,
    data: SubmitIn,
    faction: Optional[str] = Query(None, description="Active faction submitting (required when the user controls more than one)"),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game(db, game_id)
    phase = _get_or_create_phase(db, game)
    if phase is None:
        raise HTTPException(400, "Headlines is not active for this game/turn")
    if phase.status != "pending":
        raise HTTPException(400, "Headlines phase is not accepting submissions")

    player = _player_for_user(game, current_user, faction)
    if player is None:
        # Disambiguate the error so the frontend knows what's missing.
        my_factions = [p.faction for p in game.players
                       if p.user_id == current_user.id and p.faction and p.faction != "moderator"]
        if len(my_factions) > 1 and not faction:
            raise HTTPException(400, "You control multiple factions — specify which one with ?faction=")
        raise HTTPException(403, "Only confirmed non-moderator players can submit")
    if game.game_type_code == "tm" and not any(p.user_id == current_user.id and p.faction == "moderator" for p in game.players):
        from ..games.tm.events import surrender_hold
        why = surrender_hold(game.game_variables or {})
        if why:
            raise HTTPException(409, why)
    _tm_held(db, game, current_user)

    # a choice whose card was moved before this was looked at (games saved by the version before)
    deck_engine.tm_headline_choices_checked(db, game, phase, current_user.id, current_user.display_name)

    # Players can change their pick until everyone has submitted. If this
    # player already has a submission, release the old cards back to their
    # hand and replace the row in place.
    existing = next((s for s in phase.submissions if s.player_id == player.id), None)

    if data.headline_card_instance_id == data.support_card_instance_id:
        raise HTTPException(400, "Headline and Support must be different cards")

    insts = {
        ci.id: ci
        for ci in db.query(castle_models.CastleGameCardInstance).options(
            joinedload(castle_models.CastleGameCardInstance.card)
        ).filter(
            castle_models.CastleGameCardInstance.id.in_([
                data.headline_card_instance_id,
                data.support_card_instance_id,
            ]),
            castle_models.CastleGameCardInstance.game_id == game.id,
        ).all()
    }
    headline_inst = insts.get(data.headline_card_instance_id)
    support_inst  = insts.get(data.support_card_instance_id)
    if not headline_inst or not support_inst:
        raise HTTPException(404, "One of the chosen cards was not found")

    # If replacing an existing submission, release its old cards first so
    # that picking the same card as before also passes the in_hand check.
    if existing is not None:
        for prev_inst in (existing.headline_card, existing.support_card):
            if prev_inst and prev_inst.state == "headlines_committed":
                prev_inst.state = "in_hand"
        db.flush()

    from .. import tm_espionage
    blocked = tm_espionage.submission_problem(db, game, player.faction)
    if blocked:
        raise HTTPException(400, blocked)
    forced = tm_espionage.forced_instance(game)
    for inst, slot in [(headline_inst, "Headline"), (support_inst, "Support")]:
        why = rules.submission_problem(
            slot, in_my_hand=inst.state == "in_hand" and inst.held_by_player_id == player.id,
            deck_type=inst.deck_type, card_type=inst.card.card_type, forced_espionage=forced == inst.id)
        if why:
            raise HTTPException(400, why)

    if existing is not None:
        existing.headline_card_instance_id = headline_inst.id
        existing.support_card_instance_id = support_inst.id
        sub = existing
    else:
        sub = castle_models.CastleHeadlinesSubmission(
            player_id=player.id,
            headline_card_instance_id=headline_inst.id,
            support_card_instance_id=support_inst.id,
        )
        # Append via the relationship so phase.submissions is updated in-memory
        # immediately — otherwise the auto-reveal threshold check below misses
        # the new row until the next refresh.
        phase.submissions.append(sub)

    # Lock both cards out of the player's hand until the phase resolves. The
    # state mirrors how the Polish Royal Election treats committed cards.
    for inst in (headline_inst, support_inst):
        inst.state = "headlines_committed"
    db.flush()
    deck_engine._log(
        db, game.id, phase.turn_number,
        current_user.id, current_user.display_name,
        "headlines_submission", {
            "faction": player.faction,
            "updated": existing is not None,
            # Public log: don't leak the card names until reveal.
        },
    )

    # 4 expected submissions (one per non-moderator faction).
    expected = rules.expected_submissions(p.faction for p in game.players)
    if len(phase.submissions) >= expected:
        _do_reveal(db, game, phase)
        phase.extra_state = dict(phase.extra_state or {}, auto=True)      # each is executed when its rank comes (run)

    db.commit()
    db.refresh(phase)
    return _phase_out(phase, game, current_user.id, _is_moderator(game, current_user))


@router.post("/play-current", response_model=HeadlinesPhaseOut)
def play_current_headline(
    game_id: int,
    data: PlayHeadlineIn,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """The current-rank player plays their headline. Rank 4's headline
    was already discarded at reveal so this endpoint never applies to
    rank 4; that player calls /pick-minor-power instead."""
    game = _get_game(db, game_id)
    phase = _get_or_create_phase(db, game)
    if phase is not None and (phase.extra_state or {}).get("auto") and any(
            s.headline_played and s.rank != 4 and s.player.user_id == current_user.id for s in phase.submissions) \
            and not any(s.rank == phase.current_rank and not s.headline_played and s.player.user_id == current_user.id for s in phase.submissions):
        return _phase_out(phase, game, current_user.id, _is_moderator(game, current_user))      # a page of before: it is done
    if phase is None or phase.status != "revealed":
        raise HTTPException(400, "Headlines phase is not in the resolve stage")
    if phase.current_rank not in (1, 2, 3):
        raise HTTPException(400, "Current rank does not play a headline")

    # Serialize concurrent /play-current requests for the same phase — without
    # this, a double-click can produce two overlapping runs that BOTH pass the
    # `not headline_played` guard, log play_event twice, and each bump
    # current_rank once, skipping the next rank entirely (reproduced in
    # production on Turn-2 Sea Dog: rank 1 → 3, Muslim's headline stranded).
    # FOR UPDATE on the phase row makes the second request block until the
    # first commits; when it unblocks, the reloaded state fails the checks
    # below. SQLite is skipped (writes are already serialised).
    if _engine.dialect.name == "postgresql":
        db.query(castle_models.CastleHeadlinesPhase).filter(
            castle_models.CastleHeadlinesPhase.id == phase.id,
        ).with_for_update().one()
        db.refresh(phase)

    if phase.status != "revealed" or phase.current_rank not in (1, 2, 3):
        raise HTTPException(400, "Headlines phase moved on — refresh and try again")

    sub = next((s for s in phase.submissions if s.rank == phase.current_rank), None)
    if sub is None:
        raise HTTPException(400, "No submission for the current rank")
    if sub.player.user_id != current_user.id and not _is_moderator(game, current_user):
        raise HTTPException(403, "Only the current-rank player can play their headline")
    if sub.headline_played:
        raise HTTPException(400, "Headline already played")
    if (phase.extra_state or {}).get("waiting"):
        raise HTTPException(400, "The previous headline's impulse is not over yet")
    _tm_held(db, game, current_user)
    if _tradeoff_pending(game, phase) and not _is_moderator(game, current_user):
        raise HTTPException(400, "Decide first whether to give Admin points for the VP: only then is your event executed (10)")

    if deck_engine.tm_headline_missing(phase, sub):
        # the moderator moved the card after the reveal: nothing to execute, and the next rank goes on
        sub.headline_played = True
        db.flush()
        deck_engine._log(db, game.id, phase.turn_number, current_user.id, current_user.display_name,
                         "headlines_rank_passed_on", {"faction": sub.player.faction, "rank": sub.rank})
        _advance_rank(db, game, phase, from_player=sub.player)
    else:
        try:
            _execute(db, game, phase, sub, current_user.id, current_user.display_name, data.notes or "")
        except ValueError as exc:
            raise HTTPException(400, str(exc))
    db.commit()
    db.refresh(phase)
    return _phase_out(phase, game, current_user.id, _is_moderator(game, current_user))


def _execute(db: Session, game: castle_models.CastleGame, phase: castle_models.CastleHeadlinesPhase,
             sub: castle_models.CastleHeadlinesSubmission, user_id, user_name: str, notes: str = "") -> None:
    """The Headline of the current rank is executed (10). ValueError: it cannot be, and it is as it was."""
    # Play via the engine. Mandatory cards become event+CP automatically.
    # Move the card back to in_hand first so play_card can process it.
    sub.headline_card.state = "in_hand"
    db.flush()
    try:
        deck_engine.play_card(db, game, sub.player, sub.headline_card, "event", user_id, user_name, notes, from_headlines=True)
    except ValueError:
        # Restore committed state on failure so the player can retry.
        sub.headline_card.state = "headlines_committed"
        db.flush()
        raise

    sub.headline_played = True
    db.flush()

    # 10: the executed headline is an impulse: with CP to spend (or its event still asking),
    # the next rank waits until the player ends it (/end-impulse)
    if _headline_busy(game, sub.player.faction):
        es = dict(phase.extra_state or {})
        es["waiting"] = sub.player.faction
        phase.extra_state = es
        db.flush()
    else:
        deck_engine.tm_headline_close(db, game)
        _advance_rank(db, game, phase, from_player=sub.player)


def run(db: Session, game: castle_models.CastleGame) -> int:
    """After every write (castle/derived.py): the Headline whose rank has come is executed by itself. "Then
    execute your selected event" (10): there was nothing to choose in the button that did it (the owner, 29 Dec
    2026). What is a choice still waits: the second place's Admin points, the fourth's influence marker, a
    question open, a card the moderator has moved. Only in the turns revealed since then ("auto"), and not with
    the rules switched off, where the events are done by hand. How many were executed."""
    from ..games.tm import open_questions as _oq
    if game.game_type_code != "tm" or game.status != "active":
        return 0
    if ((game.game_variables or {}).get("tm_rules") or {}).get("enforce", True) is False:
        return 0
    turn, n = game.current_turn or 1, 0
    phase = db.query(castle_models.CastleHeadlinesPhase).filter_by(game_id=game.id, turn_number=turn).first()
    if phase is None or phase.status != "revealed":
        return 0
    if (phase.extra_state or {}).get("waiting"):      # "this event can never be extended" (10): with nothing left
        sp = db.begin_nested()                        # to spend there is nothing to end by hand (30 Dec 2026)
        try:
            n += resume(db, game)
        except Exception:  # noqa: BLE001 - never blocks the game: the button is there
            sp.rollback()
            logger.exception("CASTLE: the impulse of a Headline not closed by itself (game %s)", game.id)
            return 0
        sp.commit()
    if not (phase.extra_state or {}).get("auto"):
        return n
    while phase.status == "revealed" and phase.current_rank in (1, 2, 3):
        sub = next((s for s in phase.submissions if s.rank == phase.current_rank), None)
        if sub is None or sub.headline_played or (phase.extra_state or {}).get("waiting") or _tradeoff_pending(game, phase) \
                or deck_engine.tm_headline_missing(phase, sub) or (game.game_variables or {}).get("tm_event_queue") \
                or _oq.held(game.game_variables or {}, turn):
            break
        sp = db.begin_nested()
        try:
            _execute(db, game, phase, sub, sub.player.user_id, sub.player.user.display_name if sub.player.user else "system")
        except Exception:  # noqa: BLE001 - never blocks the game: its button is there
            sp.rollback()
            logger.exception("CASTLE: the Headline of rank %s not executed by itself (game %s)", phase.current_rank, game.id)
            break
        sp.commit()
        n += 1
    return n


def _tradeoff_pending(game: castle_models.CastleGame, phase: castle_models.CastleHeadlinesPhase) -> bool:
    """The rank-2 player still has to say whether he gives Admin points to reach the 5 (10), and can."""
    es = phase.extra_state or {}
    if phase.current_rank != 2 or es.get("rank2_outcome") != "admin_tradeoff" or es.get("rank2_admin_tradeoff"):
        return False
    rank2 = next((s for s in phase.submissions if s.rank == 2), None)
    cost = rules.tradeoff_cost(int(es.get("rank2_d6") or 0))
    eff = deck_engine._effective_ruler(game, rank2.player.faction) if rank2 else None
    return bool(cost and eff and eff["admin"] >= cost)


def _headline_busy(game: castle_models.CastleGame, faction: str, cp_left_counts: bool = True) -> bool:
    """Whether the executed headline still holds the segment: its event waits for an
    answer, a battle it started is open, or (unless told otherwise) it has CP left, or
    ships that may still join the Naval Move just taken for nothing (16.1)."""
    gv = game.game_variables or {}
    from ..games.tm import open_questions as _oq
    if _oq.held(gv, game.current_turn or 1) or gv.get("tm_event_queue"):
        return True
    from ..games.tm import impulses as _imp, naval as _naval
    st, turn = gv.get("tm_impulse"), game.current_turn or 1
    left = lambda who: bool(_imp.cp_left(st, turn, who) or _imp.free_moves(st, turn, who)
                            or _imp.headline_new_card(st, turn, who)       # TM-005: play the card retrieved, or hold it
                            or _naval.may_join(gv, turn, who))
    other = deck_engine._tm_granted_player(game)
    if other and left(other):                # the CP the event gave another player (TM-033, TM-079): he ends them
        return True
    if not cp_left_counts or deck_engine._tm_headline_player(game) != faction:
        return False
    return left(faction)


def resume(db: Session, game: castle_models.CastleGame, force: bool = False) -> bool:
    """A headline waiting on its impulse (10): once its event is resolved and its CP spent
    (or, forced, when its player ends it), the impulse closes and the next rank plays.
    Returns whether it moved on. Called after event answers and actions, and after every write
    by run(): the last CP may go on a move, whose battle or siege ends in other writes."""
    if game.game_type_code != "tm":
        return False
    phase = (db.query(castle_models.CastleHeadlinesPhase)
             .filter_by(game_id=game.id, turn_number=game.current_turn or 1).first())
    es = dict((phase.extra_state or {}) if phase else {})
    faction = es.get("waiting")
    if not phase or phase.status != "revealed" or not faction:
        return False
    deck_engine.tm_granted_spent(db, game)
    force = force or bool(es.get("ended"))
    if _headline_busy(game, faction, cp_left_counts=not force):
        return False
    # Italian Renaissance (TM-080): France's choice, once the new impulse of the segment is over
    from ..games.tm.events import headline_renaissance_due
    from ..games.tm.events_db import EventPort
    if headline_renaissance_due(EventPort(db, game, None, "system")):
        es["ended"] = True                    # what was left unspent is given up: not asked for again after the answer
        phase.extra_state = es
        db.flush()
        return False
    es.pop("waiting", None)
    es.pop("ended", None)
    phase.extra_state = es
    db.flush()
    deck_engine.tm_headline_close(db, game)
    deck_engine._log(db, game.id, phase.turn_number, None, "system", "headlines_impulse_over", {"faction": faction})
    player = next((p for p in game.players if p.faction == faction), None)
    if player is not None:
        _advance_rank(db, game, phase, from_player=player)
    return True


@router.post("/end-impulse", response_model=HeadlinesPhaseOut)
def end_headline_impulse(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """10: the player (or the moderator) ends the impulse of an executed headline; the next rank plays."""
    game = _get_game(db, game_id)
    phase = _get_or_create_phase(db, game)
    faction = ((phase.extra_state or {}) if phase else {}).get("waiting")
    if not faction:
        raise HTTPException(400, "No headline impulse is open")
    if faction not in _user_factions(game, current_user) and not _is_moderator(game, current_user):
        raise HTTPException(403, "Only its player (or the moderator) ends it")
    if _headline_busy(game, faction, cp_left_counts=False):
        raise HTTPException(400, "Its event or a battle is not over yet" if not deck_engine._tm_granted_player(game) else
                            "The Muslim player is still spending the CP this event gives")
    resume(db, game, force=True)
    db.commit()
    db.refresh(phase)
    return _phase_out(phase, game, current_user.id, _is_moderator(game, current_user))


@router.post("/pick-minor-power", response_model=HeadlinesPhaseOut)
def pick_minor_power(
    game_id: int,
    data: PickMinorPowerIn,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Rank 4 (10): the event is not executed; the player may move any player's
    influence marker on a Minor Power one space up or down (or let it be)."""
    game = _get_game(db, game_id)
    phase = _get_or_create_phase(db, game)
    if phase is None or phase.status != "revealed":
        raise HTTPException(400, "Headlines phase is not in the resolve stage")
    if phase.current_rank != 4:
        raise HTTPException(400, "Minor power can only be picked at rank 4")

    # Same serialization guard as /play-current — a double-click on the
    # minor-power pick would otherwise fire _advance_rank twice.
    if _engine.dialect.name == "postgresql":
        db.query(castle_models.CastleHeadlinesPhase).filter(
            castle_models.CastleHeadlinesPhase.id == phase.id,
        ).with_for_update().one()
        db.refresh(phase)
    if phase.status != "revealed" or phase.current_rank != 4:
        raise HTTPException(400, "Headlines phase moved on — refresh and try again")

    sub = next((s for s in phase.submissions if s.rank == 4), None)
    if sub is None:
        raise HTTPException(400, "No rank 4 submission")
    if sub.player.user_id != current_user.id and not _is_moderator(game, current_user):
        raise HTTPException(403, "Only the rank 4 player can pick the minor power")
    _tm_held(db, game, current_user)

    es = dict(phase.extra_state or {})
    if data.skip:
        es["minor_power_choice"] = "none"
        phase.extra_state = es
        db.flush()
        deck_engine._log(db, game.id, phase.turn_number, current_user.id, current_user.display_name,
                         "headlines_minor_power_picked", {"faction": sub.player.faction, "skipped": True})
    else:
        from ..games.tm import minors as MN
        minor = rules.minor_power(data.minor_power)
        if minor is None:
            raise HTTPException(400, f"minor_power must be one of {MINOR_POWERS}")
        whose = data.player or sub.player.faction
        if whose not in MN.PLAYERS:
            raise HTTPException(400, "Whose influence marker: muslim, portugal, spain or france")
        gv = dict(game.game_variables or {})
        why = MN.marker_problem(gv, minor, whose, deck_engine._tm_board_def()["powers"])
        if why:
            raise HTTPException(400, why)
        st = MN.minor_state(gv, minor, deck_engine._tm_board_def()["powers"])
        before = st["infl"][whose]
        after = rules.influence_move(before, data.delta)
        if after is None:
            raise HTTPException(400, f"That marker is at {before}: it cannot move {'up' if data.delta > 0 else 'down'}")
        raw = dict(gv.get("tm_minors") or {})
        mm = dict(raw.get(minor) or {})
        infl = dict(mm.get("infl") or {})
        infl[whose] = after
        mm["infl"] = infl
        raw[minor] = mm
        gv["tm_minors"] = raw
        deck_engine._tm_save_gv(db, game, gv)
        es["minor_power_choice"] = minor
        es["minor_power_move"] = {"minor": minor, "player": whose, "from": before, "to": after}
        phase.extra_state = es
        from sqlalchemy.orm.attributes import flag_modified
        flag_modified(phase, "extra_state")
        db.flush()
        deck_engine._log(
            db, game.id, phase.turn_number,
            current_user.id, current_user.display_name,
            "headlines_minor_power_picked", {
                "faction": sub.player.faction,
                "minor_power": minor, "player": whose, "from": before, "to": after,
            },
        )

    _advance_rank(db, game, phase, from_player=sub.player)

    db.commit()
    db.refresh(phase)
    return _phase_out(phase, game, current_user.id, _is_moderator(game, current_user))


# ── Headlines admin tradeoff (rank-2 d6 3-or-4) ──────────────────────────────

# What sits on each power card when a game has no tm_vp yet (tm-map.js VP_START).
_TM_VP_START_STORE = {"muslim": [{"type": "vp_granada", "label": "Granada", "vp": 1},
                                 {"type": "vp_anfa_m", "label": "Anfa (Muslim)", "vp": 1}],
                      "portugal": [], "spain": [], "france": []}


def _with_headline_vp(raw, faction: str, n: int, roll: int, label: Optional[str] = None) -> dict:
    """tm_vp with n Headline VP markers (1 VP each, as the counter) added to
    this player's card."""
    import copy
    tv = copy.deepcopy(raw) if isinstance(raw, dict) else {"store": copy.deepcopy(_TM_VP_START_STORE)}
    store = tv["store"] if isinstance(tv.get("store"), dict) else {}
    tv["store"] = store
    store[faction] = list(store.get(faction) or []) + [
        {"type": "vp_headline", "label": label or f"Headline: admin for VP (roll {roll})", "vp": 1} for _ in range(n)]
    return tv


def _headline_vp(db, game, faction: str, label: str) -> None:
    """One Headline VP marker on the player's card (10)."""
    gv = dict(game.game_variables or {})
    gv["tm_vp"] = _with_headline_vp(gv.get("tm_vp"), faction, 1, 0, label=label)
    deck_engine._tm_save_gv(db, game, gv)


@router.post("/admin-tradeoff", response_model=HeadlinesPhaseOut)
def headlines_admin_tradeoff(
    game_id: int,
    data: AdminTradeoffIn,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Rank-2 player decides whether to spend admin for VP after rolling 3 or 4.
       Roll 4 → −1 admin (this turn), +1 VP.
       Roll 3 → −2 admin (this turn), +2 VP.
       Eligible only when the current effective admin can cover the loss."""
    game = _get_game(db, game_id)
    if game.game_type_code != "tm":
        raise HTTPException(400, "Admin tradeoff is TM-only")
    phase = _get_or_create_phase(db, game)
    if phase is None or phase.status != "revealed":
        raise HTTPException(400, "Headlines phase is not in the resolve stage")
    es = dict(phase.extra_state or {})
    if es.get("rank2_outcome") != "admin_tradeoff":
        raise HTTPException(400, "No admin tradeoff is available this turn")
    if es.get("rank2_admin_tradeoff"):
        raise HTTPException(400, "Already decided")

    rank2 = next((s for s in phase.submissions if s.rank == 2), None)
    if rank2 is None:
        raise HTTPException(400, "No rank-2 submission")
    if rank2.player.user_id != current_user.id and not _is_moderator(game, current_user):
        raise HTTPException(403, "Only the rank-2 player can decide on the tradeoff")
    if rank2.headline_played and not _is_moderator(game, current_user):
        raise HTTPException(400, "Your headline has been executed: the Admin points were to be given before it (10)")
    _tm_held(db, game, current_user)

    if data.accept:
        roll = int(es.get("rank2_d6") or 0)
        cost = rules.tradeoff_cost(roll)
        if cost is None:
            raise HTTPException(400, "Roll does not qualify for a tradeoff")
        eff = deck_engine._effective_ruler(game, rank2.player.faction)
        if not eff or eff["admin"] < cost:
            raise HTTPException(400, "Your current admin is too low for this tradeoff")

        gv = dict(game.game_variables or {})
        rm = dict(gv.get("ruler_modifiers") or {})
        fm = dict(rm.get(rank2.player.faction) or {})
        fm["headline_admin_loss"] = (fm.get("headline_admin_loss") or 0) + cost
        rm[rank2.player.faction] = fm
        gv["ruler_modifiers"] = rm
        # The VP go on the player's card as Headline VP markers: TM VP are
        # worked out from the map and those markers (castle/tm_vp.py), so a VP
        # added to the total alone was taken away again at once.
        gv["tm_vp"] = _with_headline_vp(gv.get("tm_vp"), rank2.player.faction, 1, roll,
                                        label=f"Headline Event, 2nd place: roll {roll} + {cost} admin (Turn {phase.turn_number})")
        from sqlalchemy.orm.attributes import flag_modified
        deck_engine._tm_save_gv(db, game, gv)

        es["rank2_admin_tradeoff"] = "accepted"
        es["rank2_admin_tradeoff_cost"] = cost
        phase.extra_state = es
        flag_modified(phase, "extra_state")
        db.flush()
        deck_engine._log(
            db, game.id, phase.turn_number,
            current_user.id, current_user.display_name,
            "headlines_admin_tradeoff",
            {
                "faction": rank2.player.faction,
                "accepted": True,
                "admin_loss": cost,
                "vp_gain": 1,
                "roll": roll,
            },
        )
    else:
        es["rank2_admin_tradeoff"] = "declined"
        phase.extra_state = es
        from sqlalchemy.orm.attributes import flag_modified
        flag_modified(phase, "extra_state")
        db.flush()
        deck_engine._log(
            db, game.id, phase.turn_number,
            current_user.id, current_user.display_name,
            "headlines_admin_tradeoff",
            {
                "faction": rank2.player.faction,
                "accepted": False,
                "roll": int(es.get("rank2_d6") or 0),
            },
        )

    db.commit()
    db.refresh(phase)
    return _phase_out(phase, game, current_user.id, _is_moderator(game, current_user))

"""
CASTLE gameplay endpoints — draw, play, end turn, hand, deck-state.
"""
import copy
from typing import Dict, List, Optional, Union

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from ...database import get_db
from ... import models as his_models
from ..auth import get_castle_user
from .. import models as castle_models, deck_engine, acting, live
from ..rng import rng_for
from ..undo_steps import alone_since
from ..games.tm.payload import Choices, Counts, Losses, PanelAnswer, Picks, Plans, check_picks
from ..schemas import (
    CastleCardInstanceOut,
    CastleDeckStateOut,
    CastleDrawRequest,
    CastleGameOut,
    CastlePlayCardRequest,
    tm_event_for,
)

router = APIRouter(prefix="/api/castle", tags=["castle-gameplay"])


# ── Helpers ───────────────────────────────────────────────────────────────────

def _game_or_404(db: Session, game_id: int) -> castle_models.CastleGame:
    game = db.query(castle_models.CastleGame).filter(
        castle_models.CastleGame.id == game_id
    ).first()
    if not game:
        raise HTTPException(404, "Game not found")
    return game


def _get_player(
    db: Session, game_id: int, user_id: int, faction: Optional[str] = None,
    *, allow_during_pause: bool = False,
) -> castle_models.CastleGamePlayer:
    """Return a confirmed player for this user. The moderator seat is not a
    player; but its holder, naming a faction, acts for that faction (the
    journal says so: castle/acting.py). A site admin is no exception.

    Pass ``allow_during_pause=True`` from read-only endpoints (e.g. /hand) so
    they still work while the engine is waiting on a Grand-Vizier or
    Witchcraft response — those pauses only block gameplay actions, not
    reading state that the responder needs to make their decision."""
    qs = db.query(castle_models.CastleGamePlayer).filter(
        castle_models.CastleGamePlayer.game_id == game_id,
        castle_models.CastleGamePlayer.user_id == user_id,
        castle_models.CastleGamePlayer.status == "confirmed",
        castle_models.CastleGamePlayer.faction != "moderator",
    )
    if faction:
        qs = qs.filter(castle_models.CastleGamePlayer.faction == faction)
    players = qs.all()
    if not players and faction:
        g = db.query(castle_models.CastleGame).filter(castle_models.CastleGame.id == game_id).first()
        seat = acting.seat_for(db, g, user_id, faction) if g else None
        if seat is not None:
            players = [seat]
    if not players:
        raise HTTPException(403, "You are not a confirmed player in this game")
    if len(players) > 1 and not faction:
        raise HTTPException(400, "You play multiple factions — specify ?faction=<name>")
    p = players[0]
    if allow_during_pause:
        return p
    game = db.query(castle_models.CastleGame).filter(
        castle_models.CastleGame.id == game_id
    ).first()
    if game and (game.game_variables or {}).get("pending_grand_vizier"):
        # Everyone is blocked from gameplay actions while the Ottoman decides
        # whether to use Grand Vizier — the only allowed action is the
        # response endpoint itself, which doesn't go through _get_player.
        raise HTTPException(
            400,
            "Game is waiting for the Ottoman's Grand Vizier response — no actions allowed until resolved",
        )
    if game and (game.game_variables or {}).get("pending_witchcraft"):
        # Same pattern for TM-062 Witchcraft — everyone is blocked while
        # non-triggering players decide whether to cancel the event.
        raise HTTPException(
            400,
            "Paused for a possible response card: no actions until it is resolved",
        )
    if game and (game.game_variables or {}).get("pending_conditional_succession"):
        # TM conditional succession (e.g. TM-025 Boabdil): the affected
        # faction owes a yes/no on whether the card's stated conditions are
        # met before the ruler change fires.
        raise HTTPException(
            400,
            "Game is waiting for a conditional succession answer — no actions allowed until resolved",
        )
    return p


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.post("/games/{game_id}/start", response_model=CastleGameOut)
def start_game(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Re-initialize deck (fallback if game was created before cards were imported)."""
    game = _game_or_404(db, game_id)
    if (game.created_by_id != current_user.id
            and current_user.role != his_models.UserRole.admin):
        raise HTTPException(403, "Only the game creator or an admin can start the game")
    try:
        deck_engine.start_game(db, game, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    db.refresh(game)
    return game


@router.get("/games/{game_id}/hand", response_model=List[CastleCardInstanceOut])
def get_hand(
    game_id: int,
    faction: Optional[str] = Query(None),
    include_committed: bool = Query(False, description="Include cards locked in a Headlines or Polish Election submission (only visible to the owner)"),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Return cards in this player's hand. Moderators can view any faction with ?faction=."""
    game = _game_or_404(db, game_id)

    moderator = db.query(castle_models.CastleGamePlayer).filter(
        castle_models.CastleGamePlayer.game_id == game_id,
        castle_models.CastleGamePlayer.user_id == current_user.id,
        castle_models.CastleGamePlayer.faction == "moderator",
    ).first()

    if moderator and faction:
        player = db.query(castle_models.CastleGamePlayer).filter(
            castle_models.CastleGamePlayer.game_id == game_id,
            castle_models.CastleGamePlayer.faction == faction,
        ).first()
        if not player:
            raise HTTPException(404, f"Faction '{faction}' not found")
    else:
        player = _get_player(
            db, game_id, current_user.id, faction, allow_during_pause=True,
        )

    states = (
        ("in_hand", "headlines_committed", "election_committed",
         "edict_committed", "macedonian_committed", "chivalry_committed")
        if include_committed
        else ("in_hand",)
    )
    insts = (
        db.query(castle_models.CastleGameCardInstance)
        .options(joinedload(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.game_id == game_id,
            castle_models.CastleGameCardInstance.state.in_(states),
            castle_models.CastleGameCardInstance.held_by_player_id == player.id,
        )
        .all()
    )
    # TM: a player's buttons offer only what he may do now (the owner's request of 21 Dec 2026). The moderator
    # in a player's view sees what that player sees (28 Dec 2026); the page gives him every button if he asks
    if game.game_type_code == "tm" and ((game.game_variables or {}).get("tm_rules") or {}).get("enforce", True) is not False:
        opts = deck_engine.tm_hand_options(db, game, player, [i for i in insts if i.state == "in_hand"])
        for i in insts:
            if i.id in opts:
                i.tm_play = opts[i.id]
    # IE: the same, where the order of play is enforced (sequence_db.hand_options)
    if game.game_type_code == "ie":
        from ..games.ie import sequence_db as ie_seq
        opts = ie_seq.hand_options(db, game, player, insts, player.user_id)
        for i in insts:
            if i.id in opts:
                i.ie_play = opts[i.id]
    return insts


@router.get("/games/{game_id}/deck-state", response_model=List[CastleDeckStateOut])
def get_deck_state(
    game_id: int,
    db: Session = Depends(get_db),
    _: his_models.User = Depends(get_castle_user),
):
    _game_or_404(db, game_id)

    rows = (
        db.query(
            castle_models.CastleGameCardInstance.deck_type,
            castle_models.CastleGameCardInstance.state,
            func.count().label("cnt"),
        )
        .filter(castle_models.CastleGameCardInstance.game_id == game_id)
        .group_by(
            castle_models.CastleGameCardInstance.deck_type,
            castle_models.CastleGameCardInstance.state,
        )
        .all()
    )

    summary: dict = {}
    for deck_type, state, cnt in rows:
        if deck_type not in summary:
            summary[deck_type] = {
                "deck_type": deck_type,
                "in_deck": 0, "in_hand": 0,
                "discarded": 0, "removed": 0, "in_play": 0, "on_board": 0, "on_board_pt": 0, "stored_loot": 0, "hc_discarded": 0,
            }
        if state in summary[deck_type]:
            summary[deck_type][state] = cnt

    return list(summary.values())


@router.post("/games/{game_id}/draw", response_model=CastleCardInstanceOut, status_code=201)
def draw_card(
    game_id: int,
    data: CastleDrawRequest,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game   = _game_or_404(db, game_id)
    from .. import acting as _acting
    _acting.manual_only_moderator(game, current_user.id, "draw cards")
    if data.deck_type == "gw" and deck_engine._ie_gw_on(game) and not _ie_is_mod(db, game, current_user):
        raise HTTPException(400, "The Great War's cards are dealt in the Planning Step, one a player (26.0: a hand of 1)")
    player = _get_player(db, game_id, current_user.id, faction)

    try:
        inst = deck_engine.draw_card(
            db, game, player,
            current_user.id, current_user.display_name,
            data.deck_type,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))

    db.commit()
    db.refresh(inst)
    return inst


def _last_log_seq(db: Session, game_id: int) -> int:
    return (db.query(func.max(castle_models.CastleActionLog.sequence_number))
            .filter(castle_models.CastleActionLog.game_id == game_id).scalar()) or 0


@router.post(
    "/games/{game_id}/cards/{instance_id}/play",
    response_model=CastleCardInstanceOut,
)
def play_card(
    game_id: int,
    instance_id: int,
    data: CastlePlayCardRequest,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game   = _game_or_404(db, game_id)
    player = _get_player(db, game_id, current_user.id, faction)

    inst = (
        db.query(castle_models.CastleGameCardInstance)
        .options(joinedload(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.id == instance_id,
            castle_models.CastleGameCardInstance.game_id == game_id,
        )
        .first()
    )
    if not inst:
        raise HTTPException(404, "Card instance not found in this game")

    # TM Spring Phase (10): the Action Phase waits for the deployments.
    from .. import tm_spring as _tms
    if game.game_type_code == "tm" and _tms.active(game):
        raise HTTPException(400, "The Spring deployments are not over yet: the Action Phase has not started")

    # TM 11.0 enforced: a card only in the Action Phase and in its player's own impulse
    if game.game_type_code == "tm" and inst.state == "in_hand" and _tm_enforced(game, current_user):
        from ..games.tm import engagement as tm_eng
        why = tm_eng.STOLEN_TEXT if inst.id in tm_eng.stolen(game.game_variables, game.current_turn or 1) \
            else deck_engine.tm_play_problem(db, game, player, inst.card, inst.deck_type, data.play_type)
        if not why and data.play_type == "event":
            why = deck_engine.tm_as_problem(db, game, player, inst.card, data.tm_as)
        if why:
            raise HTTPException(400, why)
    # how a Response card is played is a choice only before one's own impulse (deck_engine.tm_as_choice)
    tm_as = data.tm_as if (game.game_type_code == "tm" and data.play_type == "event" and inst.card and data.tm_as in ("impulse", "response")
                           and deck_engine.tm_as_choice(db, game, player, inst.card.card_natural_id)) else None

    # TM response cards: a holder may have asked to pause for this event.
    if (inst.state == "in_hand" and inst.held_by_player_id == player.id
            and deck_engine.tm_hold_play_for_response(
                db, game, player, inst, data.play_type, data.notes or "",
                data.pip_target, current_user.id, current_user.display_name, tm_as=tm_as)):
        db.commit()
        db.refresh(inst)
        return inst

    # TM: a card played for CP may be taken back while nothing else happens (games/tm/undo.py)
    takeback = None
    if (game.game_type_code == "tm" and data.play_type == "ops" and inst.state == "in_hand"
            and inst.held_by_player_id == player.id and inst.card
            and (inst.card.deck_type or "main") not in ("naval", "caravan")
            and not deck_engine._is_home(inst.card)
            and inst.card.card_natural_id not in ("TM-058", "TM-060")
            and deck_engine._tm_in_action_phase(db, game)):
        takeback = {"gv": copy.deepcopy(dict(game.game_variables or {})), "seq": _last_log_seq(db, game.id),
                    "was_played": inst.played_at is not None}
    try:
        deck_engine.play_card(
            db, game, player, inst,
            data.play_type,
            current_user.id, current_user.display_name,
            data.notes or "",
            pip_disposition=data.pip_disposition,
            pip_target=data.pip_target,
            tm_as=tm_as,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if game.game_type_code == "tm" and inst.card and inst.card.card_natural_id in ("TM-058", "TM-060"):
        deck_engine.tm_gate_after_card(db, game)      # the moment before the impulse is over
    if game.game_type_code == "tm":
        from .headlines import resume as _hl_resume
        _hl_resume(db, game)             # the card Tanto Monta gave back, played in the Headlines (10): the segment goes on
    if takeback is not None:
        from ..games.tm import undo as tm_undo
        new = (db.query(castle_models.CastleActionLog)
               .filter(castle_models.CastleActionLog.game_id == game.id,
                       castle_models.CastleActionLog.sequence_number > takeback["seq"])
               .order_by(castle_models.CastleActionLog.sequence_number).all())
        out = tm_undo.card_takeback(
            takeback["gv"], dict(game.game_variables or {}), player=player.faction,
            turn=game.current_turn or 1, cp=0, new_logs=[e.action_type for e in new],
            card={"id": inst.id, "name": inst.card.name, "holder": player.id, "state_after": inst.state,
                  # whether it had ever been played (Sagres and the like ask); not the time itself, nor
                  # the journal line's number, which would make the game variables differ from one
                  # replay to the next
                  "was_played": takeback["was_played"]})
        if out is not None:
            deck_engine._tm_save_gv(db, game, out)

    db.commit()
    db.refresh(inst)
    return inst


@router.post("/games/{game_id}/end-turn")
def end_turn(
    game_id: int,
    faction: Optional[str] = Query(None),
    once: bool = Query(False, description="TM: pass for this impulse only (11.0), not for the rest of the Action Phase"),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game   = _game_or_404(db, game_id)
    player = _get_player(db, game_id, current_user.id, faction)

    # Block pass while the diplomacy phase for the current turn is still active.
    active_diplo = (
        db.query(castle_models.CastleDiplomacyPhase)
        .filter(
            castle_models.CastleDiplomacyPhase.game_id == game.id,
            castle_models.CastleDiplomacyPhase.turn_number == game.current_turn,
            castle_models.CastleDiplomacyPhase.status == "active",
        )
        .first()
    )
    # PIP Turn 1 has no general diplomacy phase — only the scripted limited
    # diplomacy (tracked in pip_turn1) — so a lingering active phase there must
    # not block the pass.
    _pip_t1 = game.game_type_code == "pip" and (game.current_turn or 1) == 1
    if active_diplo and not _pip_t1:
        raise HTTPException(
            400,
            "The diplomacy phase is still in progress — you cannot pass until it has finished.",
        )

    # Block pass while a TM Headlines phase is active for the current turn.
    active_hl = (
        db.query(castle_models.CastleHeadlinesPhase)
        .filter(
            castle_models.CastleHeadlinesPhase.game_id == game.id,
            castle_models.CastleHeadlinesPhase.turn_number == game.current_turn,
            castle_models.CastleHeadlinesPhase.status.in_(("pending", "revealed")),
        )
        .first()
    )
    if active_hl:
        raise HTTPException(
            400,
            "The Headlines phase is still in progress — you cannot pass until it has finished.",
        )
    from .. import tm_spring as _tms
    if game.game_type_code == "tm" and _tms.active(game):
        raise HTTPException(400, "The Spring deployments are not over yet: you cannot pass until they are.")

    planned = None
    log_lines = lambda: db.query(func.count(castle_models.CastleActionLog.id)).filter_by(game_id=game_id).scalar()
    before = log_lines()
    try:
        if game.game_type_code == "tm" and _tm_enforced(game, current_user):
            # 11.0 in order: a pass out of the player's impulse is kept, unannounced, and made when it comes
            r = deck_engine.tm_pass(db, game, player, once, current_user.id, current_user.display_name)
            planned = r.get("plan") if r.get("result") == "planned" else None
        else:
            deck_engine.end_turn(db, game, player, current_user.id, current_user.display_name, once=once)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if planned and log_lines() == before:
        live.quiet(db)                       # a pass decided ahead, unannounced
    db.commit()
    db.refresh(game)
    return {
        "message": "Planned: you pass when your impulse comes" if planned else "Passed",
        "planned": planned,
        "passed": player.passed_current_turn,
        "game_status": game.status,
        "current_turn": game.current_turn,
    }


def _tm_moment_guard(db, game, user, faction: Optional[str] = None) -> None:
    """The player whose impulse it is waits while a moment after his last action is open
    (deck_engine.tm_open_action_moment); the others may act (they play their cards), and the
    moderator acts freely."""
    g = deck_engine.tm_gate(game.game_variables or {}, game.current_turn or 1)
    if not g or g.get("kind") != "action" or acting.is_moderator(game, user.id):
        return
    owned = [p.faction for p in game.players if p.user_id == user.id and p.status == "confirmed"]
    f = (faction or "").strip().lower() or (owned[0] if len(owned) == 1 else (g["next"] if g["next"] in owned else None))
    if f == g["next"]:
        raise HTTPException(409, deck_engine.tm_moment_problem(game.game_variables or {}, game.current_turn or 1))


def _tm_busy(game, user, skip=()) -> Optional[str]:
    """11.1: "CPs are spent on one action at a time. That action is then executed to completion before
    any remaining CP are spent": why no other action may be taken while something is asked (an event's
    form, a move or battle being resolved, a retreat, the losses to the Plague, a card that waits for
    Witchcraft: games/tm/open_questions.py), or None. Never for the moderator. The answer itself, the
    combat cards, the cards of any moment and a dismount (5.3: "at any time") do not ask it."""
    from ..games.tm import open_questions as tm_oq
    return tm_oq.problem(game.game_variables or {}, game.current_turn or 1, skip) if _tm_enforced(game, user) else None


def _tm_first_answer(game, user, key: str) -> None:
    """The answer to an open question waits for the one that goes before it (open_questions.before);
    the moderator's too for a card that waits for Witchcraft, and in a Naval Move for its Plague losses."""
    from ..games.tm import open_questions as tm_oq
    q = tm_oq.before(game.game_variables or {}, game.current_turn or 1, key)
    if q and (_tm_enforced(game, user) or q["key"] == tm_oq.CARD or key == tm_oq.ENGAGEMENT and q["key"] == tm_oq.PLAGUE):
        raise HTTPException(400 if q["key"] == tm_oq.CARD else 409, q["text"])


def _tm_busy_guard(game, user) -> None:
    why = _tm_busy(game, user)
    if why:
        raise HTTPException(409, why)


def _tm_open_sea_battles(db, game) -> None:
    """The naval battle of a new war (9.4) that a game saved before 28 Dec 2026 left unopened: opened now, as
    after any write (castle/derived.py), so that nobody waits for a battle he cannot see."""
    from ..games.tm import naval as tm_nv, open_questions as tm_oq
    gv, turn = game.game_variables or {}, game.current_turn or 1
    if tm_nv.outbreak_waits(gv, turn) and not tm_oq.problem(gv, turn):
        from ..games.tm.engagement_db import DbPort as _EP
        tm_nv.outbreaks(_EP(db, game, None, "system"))
        db.commit()


def _tm_held_guard(db, game, user) -> None:
    """The next declaration, headline or deployment waits for whatever is asked, and for the naval battle
    of a war that has just begun (9.4: "an immediate naval battle"; open_questions.held). Never for the
    moderator."""
    from ..games.tm import open_questions as tm_oq
    if not _tm_enforced(game, user):
        return
    _tm_open_sea_battles(db, game)
    why = tm_oq.held(game.game_variables or {}, game.current_turn or 1)
    if why:
        raise HTTPException(409, why)


def _tm_rains_wanted(db, game, gv: dict, frm: str, to: str, picks: list, mover: Optional[str] = None) -> bool:
    """A land move or naval transport with no enemy to answer it still opens the
    Torrential Rains window when another player wants to be asked there (the owner's
    requests of 14 Dec 2026: before a naval transport too, and any land move, 13.1
    step 4; each player narrows it with his conditions: into my spaces, to a city...)."""
    from ..games.tm import windows as W, engagement as tm_eng
    from ..games.tm.engagement_db import DbPort as _EP
    mover = mover or tm_eng.mover_player(gv, picks)
    st = {"step": "rains", "mover": mover, "to": to, "picks": picks, "turn": game.current_turn or 1}
    port = _EP(db, game, None, None)
    return any(W.wants(gv, st, p.faction, port.holds) for p in game.players
               if p.status == "confirmed" and p.faction in W.PLAYERS and p.faction != mover)


class _TmGateIn(BaseModel):
    action: str = "pass"              # pass (let the impulse begin) | close (the moderator, for everyone)


@router.post("/games/{game_id}/tm/impulse-gate")
def tm_impulse_gate(game_id: int, body: _TmGateIn, faction: Optional[str] = Query(None),
                    db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user)):
    """The moment before an impulse begins (deck_engine.tm_open_gate): a player asked
    lets it begin; the moderator may end it for everyone."""
    game = _tm_participant(db, game_id, current_user)
    mod = acting.is_moderator(game, current_user.id)
    if body.action == "close":
        if not mod:
            raise HTTPException(403, "Only the moderator ends the moment for everyone")
        done = deck_engine.tm_gate_answer(db, game, None, moderator=True)
    elif body.action != "pass":
        raise HTTPException(400, "Answer the moment with pass (or, the moderator, close)")
    else:
        player = _get_player(db, game_id, current_user.id, faction)
        done = deck_engine.tm_gate_answer(db, game, player.faction)
        if not done:
            live.quiet(db)                   # others are still asked: nobody else sees anything
    db.commit()
    return {"ok": True, "begins": done}


@router.delete("/games/{game_id}/tm/pass-plan")
def tm_pass_plan_cancel(
    game_id: int,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Take back a pass decided ahead (deck_engine.tm_pass), before the impulse comes."""
    game   = _game_or_404(db, game_id)
    player = _get_player(db, game_id, current_user.id, faction)
    gone = deck_engine.tm_cancel_pass_plan(db, game, player.faction)
    live.quiet(db)
    db.commit()
    return {"ok": True, "cancelled": gone}


class _TmPlanIn(BaseModel):
    what: str                         # war | naval | troops | winter
    none: bool = False
    decls: list = []
    pay_ids: list = []
    frm: Optional[str] = None
    to: Optional[str] = None
    plans: Plans = []
    picks: dict = {}


@router.post("/games/{game_id}/tm/plan")
def tm_plan_decide(game_id: int, data: _TmPlanIn, faction: Optional[str] = Query(None),
                   db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user)):
    """A decision taken ahead of the player's turn (castle/tm_plans.py): his wars or none,
    his Spring, his new units of the Winter. Private until CASTLE carries it out."""
    from .. import tm_plans
    game, f, _t = _tm_dipl_actor(db, game_id, faction, current_user, held=False)      # it waits for its turn, and for that
    if data.what == "winter" and _tm_enforced(game, current_user):
        _tm_no_unit_missing(game, f, data.picks)
    try:
        out = tm_plans.decide(db, game, f, data.what, data.model_dump(), current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if out["result"] != "done":
        live.quiet(db)                # nothing the others may see
    db.commit()
    return dict(out, plans=tm_plans.of(game, f))


@router.delete("/games/{game_id}/tm/plan")
def tm_plan_cancel(game_id: int, what: str = Query(...), faction: Optional[str] = Query(None),
                   db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user)):
    """Take it back, before its moment comes."""
    from .. import tm_plans
    game = _game_or_404(db, game_id)
    player = _get_player(db, game_id, current_user.id, faction)
    gone = tm_plans.cancel(db, game, player.faction, what)
    live.quiet(db)
    db.commit()
    return {"ok": True, "cancelled": gone, "plans": tm_plans.of(game, player.faction)}


@router.post("/games/{game_id}/unpass")
def unpass_turn(
    game_id: int,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game   = _game_or_404(db, game_id)
    player = _get_player(db, game_id, current_user.id, faction)
    try:
        deck_engine.unpass_turn(db, game, player, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    db.refresh(game)
    return {"message": "Un-passed", "passed": player.passed_current_turn}


@router.post("/games/{game_id}/advance-turn")
def advance_turn(
    game_id: int,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Advance the turn — only when all players have passed."""
    game = _game_or_404(db, game_id)
    # Only a participant (a seat, the moderator's included) may advance the turn of this game.
    if not any(
        p.user_id == current_user.id for p in game.players
    ):
        raise HTTPException(403, "You are not a player in this game")
    # VQ turn 1: HRE must have set preference before turn can advance
    if (game.game_type_code == "vq"
            and game.current_turn == 1):
        gv = game.game_variables or {}
        hre_player = next((p for p in game.players if p.faction == "hre"), None)
        if hre_player and not gv.get("hre_preference"):
            raise HTTPException(400, "HRE must set religious preference before the turn can advance")
    # Block advance while the diplomacy phase for the current turn is still active.
    active_diplo = (
        db.query(castle_models.CastleDiplomacyPhase)
        .filter(
            castle_models.CastleDiplomacyPhase.game_id == game.id,
            castle_models.CastleDiplomacyPhase.turn_number == game.current_turn,
            castle_models.CastleDiplomacyPhase.status == "active",
        )
        .first()
    )
    if active_diplo and not (game.game_type_code == "pip" and (game.current_turn or 1) == 1):
        raise HTTPException(
            400,
            "The diplomacy phase is still in progress — finish it before advancing the turn.",
        )

    # Block advance while a TM Headlines phase for this turn is active.
    active_hl = (
        db.query(castle_models.CastleHeadlinesPhase)
        .filter(
            castle_models.CastleHeadlinesPhase.game_id == game.id,
            castle_models.CastleHeadlinesPhase.turn_number == game.current_turn,
            castle_models.CastleHeadlinesPhase.status.in_(("pending", "revealed")),
        )
        .first()
    )
    if active_hl:
        raise HTTPException(
            400,
            "The Headlines phase is still in progress — finish it before advancing the turn.",
        )

    # TM: block advance if forced events haven't been applied yet.
    if game.game_type_code == "tm":
        turn = game.current_turn or 1
        gv = game.game_variables or {}
        has_forced = bool(deck_engine.TM_FORCED_CARDS_BY_TURN.get(turn))
        forced_done = gv.get("forced_events_applied_turn") == turn
        if has_forced and not forced_done:
            raise HTTPException(
                400,
                "Forced events must be applied before advancing the turn. "
                "Use the 'Apply Forced Events' button first.",
            )
        waiting = deck_engine.tm_replacements_pending(game)
        if waiting:
            raise HTTPException(
                400,
                "Winter replacements (18.6): waiting for " + ", ".join(w.capitalize() for w in waiting)
                + " to choose where their new units go (end-of-turn panel).",
            )
        owed = deck_engine.tm_resources_pending(game)
        if owed:
            raise HTTPException(
                400,
                "Winter rolls (18.3, 18.5, 18.8): still to do: " + "; ".join(f"{p.capitalize()}, {lbl}" for p, lbl in owed)
                + " (end-of-turn panel).",
            )
        if deck_engine.tm_nasrid_choice_pending(game):
            raise HTTPException(
                400,
                "Spain holds Granada and one other Nasrid key: Spain must decide whether the "
                "Nasrid Kingdom surrenders (22.1) before the turn can advance.",
            )

    # IE: on National Goals turns (1, 3, 5) every player must have chosen their
    # National Goal before the turn can advance (no effect during the war).
    if game.game_type_code == "ie" and not (game.game_variables or {}).get("great_war"):
        turn = game.current_turn or 1
        if turn in deck_engine.IE_NG_DRAW_TURNS:
            pending = deck_engine.ie_ng_players_pending(db, game, turn)
            if pending:
                raise HTTPException(
                    400,
                    "All players must choose their National Goal before the turn can "
                    "advance. Waiting on: " + ", ".join(pending),
                )

    try:
        res = deck_engine.advance_turn_manually(db, game, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    db.refresh(game)
    return {
        "message": (res or {}).get("why") or "Turn advanced",
        "game_status": game.status,
        "current_turn": game.current_turn,
    }


# ── Imperial Elegy: Great War & National Goals ─────────────────────────────────

class IeNgSelectRequest(BaseModel):
    keep_instance_id: int
    return_from_hand_instance_id: Optional[int] = None


class IeNgRevealRequest(BaseModel):
    instance_id: int


class IeIndustrializationRequest(BaseModel):
    delta: int


class IeChainAddRequest(BaseModel):
    cp: int


@router.post("/games/{game_id}/ie/chain/add")
def ie_chain_add(
    game_id: int,
    data: IeChainAddRequest,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Chain a card: add its CP to the acting power's chain (max 2 cards)."""
    game = _game_or_404(db, game_id)
    acting.ie_manual_only_moderator(game, current_user.id, "change a CP Chain")
    player = _get_player(db, game_id, current_user.id, faction)
    try:
        result = deck_engine.ie_chain_add(
            db, game, player, data.cp, current_user.id, current_user.display_name,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return result


@router.post("/games/{game_id}/ie/chain/clear")
def ie_chain_clear(
    game_id: int,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Spend/clear the acting power's chain (used together with a final card)."""
    game = _game_or_404(db, game_id)
    acting.ie_manual_only_moderator(game, current_user.id, "change a CP Chain")
    player = _get_player(db, game_id, current_user.id, faction)
    try:
        result = deck_engine.ie_chain_clear(
            db, game, player, current_user.id, current_user.display_name, reason="spent",
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return result


@router.post("/games/{game_id}/ie/industrialization")
def ie_industrialization(
    game_id: int,
    data: IeIndustrializationRequest,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Adjust the acting power's Industrialization track by delta CP."""
    game = _game_or_404(db, game_id)
    acting.ie_manual_only_moderator(game, current_user.id, "change the Industrialization CP")
    player = _get_player(db, game_id, current_user.id, faction)
    try:
        total = deck_engine.ie_add_industrialization(
            db, game, player, data.delta, current_user.id, current_user.display_name,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return {"industrialization": total}


@router.post("/games/{game_id}/ie/industrialize")
def ie_industrialize(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Run the End Phase's Industrialization step (20.6) for every power, once a turn.
    Any player of the game or the moderator may press it."""
    game = _game_or_404(db, game_id)
    if not any(
            p.user_id == current_user.id and p.status == "confirmed" for p in game.players):
        raise HTTPException(403, "You are not in this game")
    acting.ie_manual_only_moderator(game, current_user.id, "run the Industrialization step")
    try:
        result = deck_engine.ie_industrialize(db, game, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return result


@router.post("/games/{game_id}/ie/end-phase-steps")
def ie_end_phase_steps(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Run the End Phase steps 20.2, 20.5, 20.7, 20.8 and 20.10 for everyone, once a
    turn, with each power's Militarism choice (20.1). Any player or the moderator."""
    game = _game_or_404(db, game_id)
    if not any(
            p.user_id == current_user.id and p.status == "confirmed" for p in game.players):
        raise HTTPException(403, "You are not in this game")
    acting.ie_manual_only_moderator(game, current_user.id, "run the End Phase steps")
    try:
        result = deck_engine.ie_end_phase_steps(db, game, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return result


def _ie_is_mod(db, game, user) -> bool:
    return any(
        p.user_id == user.id and p.faction == "moderator" and p.status == "confirmed" for p in game.players)


def _ie_player_or_mod(db, game_id, game, user, faction):
    try:
        return _get_player(db, game_id, user.id, faction)
    except HTTPException:
        if not _ie_is_mod(db, game, user):
            raise
        return None


class IeLandBattleStart(BaseModel):
    att: str
    dfn: str


@router.post("/games/{game_id}/ie/land-battle")
def ie_land_battle_start(
    game_id: int, data: IeLandBattleStart, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user),
):
    """A land battle action (15.2.6, 18.0): the acting power attacks dfn from att."""
    from ..games.ie import war_loose as _wl
    game = _game_or_404(db, game_id)
    player = _get_player(db, game_id, current_user.id, faction)
    try:
        # IE-5: a belligerent's battle in its war's maneuver is the war's battle action (or refused)
        r = _wl.free_land_battle(db, game, player, data.att, data.dfn, current_user.id, current_user.display_name)
        if not r:
            _wl.peace_battle(db, game, player, data.dfn, current_user.id, current_user.display_name)    # 12.16
            r = deck_engine.ie_land_battle_start(db, game, player, data.att, data.dfn, current_user.id,
                                                 current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return r


class IeLandBattleDeclare(BaseModel):
    support: dict = {}                 # {space: [army types]}
    elite: Optional[str] = None
    extra: int = 0
    notes: str = ""
    main: Optional[str] = None         # the defender: the main defender, among the players there
    hold: list = []                    # the attacker: armies in the attacking space that do not attack


@router.post("/games/{game_id}/ie/land-battle/declare")
def ie_land_battle_declare(
    game_id: int, data: IeLandBattleDeclare, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user),
):
    """A side's declaration (18.1, step 2); after the defender's the dice are rolled."""
    game = _game_or_404(db, game_id)
    if data.extra:                     # the server knows them all: cards, Jihad, broken LoCs, landings, manpower
        acting.ie_manual_only_moderator(game, current_user.id, "add a modifier to a battle")
    player = _ie_player_or_mod(db, game_id, game, current_user, faction)
    try:
        r = deck_engine.ie_land_battle_declare(db, game, player, data.model_dump(), current_user.id,
                                               current_user.display_name, is_admin=_ie_is_mod(db, game, current_user))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return r


class IeLandBattleAnswer(BaseModel):
    add: Optional[bool] = None         # recoil: the victor inflicts +1 loss on both sides
    plan: Optional[dict] = None        # losses: {unit key: steps}
    first: Optional[str] = None        # losses: the unit of the main force that takes the first
    dest: Optional[dict] = None        # retreat: {unit key: space}
    fort: Optional[bool] = None        # retreat: remove the fort and stay (the Great War before GW turn 1, 28.2)
    keys: Optional[list] = None        # advance: the units that advance


@router.post("/games/{game_id}/ie/land-battle/answer")
def ie_land_battle_answer(
    game_id: int, data: IeLandBattleAnswer, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user),
):
    """The battle's steps after the dice (18.4 to 18.7): recoil, losses, retreat, advance."""
    game = _game_or_404(db, game_id)
    player = _ie_player_or_mod(db, game_id, game, current_user, faction)
    try:
        r = deck_engine.ie_land_battle_answer(db, game, player, data.model_dump(exclude_none=True), current_user.id,
                                              current_user.display_name, is_admin=_ie_is_mod(db, game, current_user))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return r


@router.get("/games/{game_id}/ie/land-battle")
def ie_land_battle_view(game_id: int, db: Session = Depends(get_db),
                        current_user: his_models.User = Depends(get_castle_user)):
    """The land battle being resolved, with each side's options from the map."""
    game = _game_or_404(db, game_id)
    st = (game.game_variables or {}).get("ie_battle")
    return {"battle": deck_engine._ie_battle_view(game, st) if st else None,
            "last": (game.game_variables or {}).get("ie_last_battle")}


@router.post("/games/{game_id}/ie/land-battle/cancel")
def ie_land_battle_cancel(
    game_id: int, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user),
):
    game = _game_or_404(db, game_id)
    player = _ie_player_or_mod(db, game_id, game, current_user, faction)
    try:
        deck_engine.ie_land_battle_cancel(db, game, player, current_user.id, current_user.display_name,
                                          is_admin=_ie_is_mod(db, game, current_user))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return {"ok": True}


class IeCombatTech(BaseModel):
    machine_guns: Optional[bool] = None
    hydraulic_recoil: Optional[bool] = None


@router.post("/games/{game_id}/ie/combat-tech")
def ie_combat_tech(
    game_id: int, data: IeCombatTech,
    db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user),
):
    """18.5: Machine Guns and Hydraulic Recoil in effect. Any player or the moderator."""
    game = _game_or_404(db, game_id)
    acting.ie_manual_only_moderator(game, current_user.id, "change the combat technology")
    if not _ie_is_mod(db, game, current_user) and not any(
            p.user_id == current_user.id and p.status == "confirmed" for p in game.players):
        raise HTTPException(403, "You are not in this game")
    r = deck_engine.ie_set_combat_tech(db, game, data.machine_guns, data.hydraulic_recoil,
                                       current_user.id, current_user.display_name)
    db.commit()
    return r


class IeEffectIn(BaseModel):
    key: str
    on: bool
    power: Optional[str] = None        # the player it is for (Extreme Militarism, Second Industrial Revolution...)


@router.get("/games/{game_id}/ie/effects")
def ie_effects_view(game_id: int, db: Session = Depends(get_db),
                    current_user: his_models.User = Depends(get_castle_user)):
    """The events whose effect lasts, and which are in force now (castle/games/ie/effects.py)."""
    from ..games.ie import effects as _eff
    game = _game_or_404(db, game_id)
    if game.game_type_code != "ie":
        raise HTTPException(400, "Lasting events are an Imperial Elegy feature")
    turn = deck_engine._current_turn(db, game.id)
    return {"effects": _eff.view(game.game_variables or {}, turn), "in_force": _eff.in_force(game.game_variables or {}, turn)}


@router.post("/games/{game_id}/ie/effects")
def ie_effects_set(game_id: int, data: IeEffectIn, db: Session = Depends(get_db),
                   current_user: his_models.User = Depends(get_castle_user)):
    """Turn a lasting event's effect on or off by hand (the card's event does it by
    itself). Any player or the moderator; the journal records who."""
    game = _game_or_404(db, game_id)
    acting.ie_manual_only_moderator(game, current_user.id, "change a lasting effect")
    if game.game_type_code != "ie":
        raise HTTPException(400, "Lasting events are an Imperial Elegy feature")
    if not _ie_is_mod(db, game, current_user) and not any(
            p.user_id == current_user.id and p.status == "confirmed" for p in game.players):
        raise HTTPException(403, "You are not in this game")
    try:
        r = deck_engine.ie_set_effect(db, game, data.key, data.on, data.power,
                                      current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return {"effects": r}


class IeNavalStart(BaseModel):
    space: str
    against: list = []                 # the enemy players (default: whoever has ships there)
    came_from: Optional[str] = None    # the naval box (or port) the attackers came from


@router.post("/games/{game_id}/ie/naval-battle")
def ie_naval_start(game_id: int, data: IeNavalStart, faction: Optional[str] = Query(None),
                   db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user)):
    """A naval battle (19.0) where the acting power's ships moved in."""
    from ..games.ie import naval_db as _nd
    game = _game_or_404(db, game_id)
    player = _get_player(db, game_id, current_user.id, faction)
    from ..games.ie import war_loose as _wl
    try:
        # IE-5: a belligerent's naval battle in its war's maneuver comes from a naval move (or is refused)
        _wl.free_naval_battle(db, game, player, data.space, data.against, current_user.id, current_user.display_name)
        _wl.peace_battle(db, game, player, data.space, current_user.id, current_user.display_name, naval=True)
        r = _nd.start(db, game, player, data.space, data.against, data.came_from, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return r


class IeNavalAnswer(BaseModel):
    ports: Optional[list] = None       # intercept: from which ports
    to: Optional[str] = None           # avoid / retreat: where
    retreat: Optional[bool] = None     # mines: take two hits and retreat
    plan: Optional[dict] = None        # losses: {unit key: steps}
    extra: Optional[int] = None        # declarations
    notes: Optional[str] = None
    add: Optional[bool] = None         # Hydraulic Recoil


@router.post("/games/{game_id}/ie/naval-battle/answer")
def ie_naval_answer(game_id: int, data: IeNavalAnswer, faction: Optional[str] = Query(None),
                    db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user)):
    from ..games.ie import naval_db as _nd
    game = _game_or_404(db, game_id)
    if data.extra:
        acting.ie_manual_only_moderator(game, current_user.id, "add a modifier to a battle")
    player = _ie_player_or_mod(db, game_id, game, current_user, faction)
    try:
        r = _nd.answer(db, game, player, data.model_dump(exclude_none=True), current_user.id, current_user.display_name,
                       is_admin=_ie_is_mod(db, game, current_user))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return r


@router.get("/games/{game_id}/ie/naval-battle")
def ie_naval_view(game_id: int, db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user)):
    from ..games.ie import naval_db as _nd
    game = _game_or_404(db, game_id)
    st = (game.game_variables or {}).get("ie_naval")
    return {"naval": _nd.view(game, st) if st else None, "last": (game.game_variables or {}).get("ie_last_naval")}


@router.post("/games/{game_id}/ie/naval-battle/cancel")
def ie_naval_cancel(game_id: int, faction: Optional[str] = Query(None),
                    db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user)):
    from ..games.ie import naval_db as _nd
    game = _game_or_404(db, game_id)
    player = _ie_player_or_mod(db, game_id, game, current_user, faction)
    try:
        _nd.cancel(db, game, player, current_user.id, current_user.display_name, is_admin=_ie_is_mod(db, game, current_user))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return {"ok": True}


class IeAllianceResolutionRequest(BaseModel):
    reason: str = "end_phase"          # end_phase, shifting_alliances, alliance_system


@router.post("/games/{game_id}/ie/alliance-resolution")
def ie_alliance_resolution(
    game_id: int,
    data: IeAllianceResolutionRequest,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Start the Alliance Resolution Step (8.6): the End Phase's (20.9) or an event's.
    Any player of the game or the moderator."""
    game = _game_or_404(db, game_id)
    if not any(
            p.user_id == current_user.id and p.status == "confirmed" for p in game.players):
        raise HTTPException(403, "You are not in this game")
    acting.ie_manual_only_moderator(game, current_user.id, "begin the Alliance Resolution")
    try:
        result = deck_engine.ie_alliance_resolution(db, game, current_user.id, current_user.display_name,
                                                    reason=data.reason)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return result


class IeAllianceChoiceRequest(BaseModel):
    kind: str                          # te, ta or neutral


@router.post("/games/{game_id}/ie/alliance-choice")
def ie_alliance_choice(
    game_id: int,
    data: IeAllianceChoiceRequest,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """The tied power's player chooses where it shifts (8.6); the moderator may too."""
    game = _game_or_404(db, game_id)
    is_mod = any(
        p.user_id == current_user.id and p.faction == "moderator" and p.status == "confirmed" for p in game.players)
    player = None
    try:
        player = _get_player(db, game_id, current_user.id, faction)
    except HTTPException:
        if not is_mod:
            raise
    try:
        result = deck_engine.ie_alliance_choose(db, game, player, data.kind, current_user.id,
                                                current_user.display_name, is_admin=is_mod)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return result


class IeMilitarismRequest(BaseModel):
    kind: Optional[str] = None          # "army", "fort" or None to take it back
    space: Optional[str] = None


@router.post("/games/{game_id}/ie/militarism")
def ie_militarism(
    game_id: int,
    data: IeMilitarismRequest,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """The acting power's Militarism choice for this turn's end phase (20.1)."""
    game = _game_or_404(db, game_id)
    player = _get_player(db, game_id, current_user.id, faction)
    try:
        choice = deck_engine.ie_set_militarism(
            db, game, player, {"kind": data.kind, "space": data.space} if data.kind else None,
            current_user.id, current_user.display_name,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return {"militarism": choice}


class IeAutoIndustrializationRequest(BaseModel):
    on: bool


@router.post("/games/{game_id}/ie/auto-industrialization")
def ie_auto_industrialization(
    game_id: int,
    data: IeAutoIndustrializationRequest,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Put the acting power's auto industrialization chit on or take it off (12.13, 20.6)."""
    game = _game_or_404(db, game_id)
    acting.ie_manual_only_moderator(game, current_user.id, "change the auto industrialization chit")
    player = _get_player(db, game_id, current_user.id, faction)
    try:
        on = deck_engine.ie_set_auto_industrialization(
            db, game, player, data.on, current_user.id, current_user.display_name,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return {"auto_industrialization": on}


@router.post("/games/{game_id}/ie/detonate-war")
def ie_detonate_war(
    game_id: int,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Irreversibly start the Great War. Any player at the table may trigger it; with everything
    automatic a crisis does (23.0), and only the moderator by hand."""
    game = _game_or_404(db, game_id)
    acting.ie_manual_only_moderator(game, current_user.id, "begin the Great War")
    _ie_player_or_mod(db, game_id, game, current_user, faction)      # a confirmed player, or the moderator
    try:
        result = deck_engine.ie_detonate_great_war(
            db, game, current_user.id, current_user.display_name
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return {"message": "The Great War has begun", **result}


def _ie_ng_view_player(
    db: Session, game_id: int, current_user: his_models.User, faction: Optional[str]
) -> castle_models.CastleGamePlayer:
    """Resolve which player's National Goals are being viewed. Moderators may
    view any faction via ?faction=; everyone else sees only their own."""
    moderator = db.query(castle_models.CastleGamePlayer).filter(
        castle_models.CastleGamePlayer.game_id == game_id,
        castle_models.CastleGamePlayer.user_id == current_user.id,
        castle_models.CastleGamePlayer.faction == "moderator",
    ).first()
    if moderator and faction:
        player = db.query(castle_models.CastleGamePlayer).filter(
            castle_models.CastleGamePlayer.game_id == game_id,
            castle_models.CastleGamePlayer.faction == faction,
        ).first()
        if not player:
            raise HTTPException(404, f"Faction '{faction}' not found")
        return player
    return _get_player(db, game_id, current_user.id, faction)


@router.get("/games/{game_id}/ie/ng/hand", response_model=List[CastleCardInstanceOut])
def ie_ng_hand(
    game_id: int,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Return this player's National Goals (kept hand + any pending selection)."""
    _game_or_404(db, game_id)
    player = _ie_ng_view_player(db, game_id, current_user, faction)
    return (
        db.query(castle_models.CastleGameCardInstance)
        .options(joinedload(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.game_id == game_id,
            castle_models.CastleGameCardInstance.deck_type == "ng",
            castle_models.CastleGameCardInstance.held_by_player_id == player.id,
            castle_models.CastleGameCardInstance.state.in_(("in_hand", "ng_selecting")),
        )
        .order_by(castle_models.CastleGameCardInstance.id.asc())
        .all()
    )


@router.post("/games/{game_id}/ie/ng/draw", response_model=List[CastleCardInstanceOut], status_code=201)
def ie_ng_draw(
    game_id: int,
    new_admin: bool = Query(False),
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _game_or_404(db, game_id)
    player = _get_player(db, game_id, current_user.id, faction)
    try:
        cards = deck_engine.ie_ng_draw(
            db, game, player, current_user.id, current_user.display_name,
            new_admin=new_admin,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    for c in cards:
        db.refresh(c)
    return cards


@router.post("/games/{game_id}/ie/ng/select", response_model=CastleCardInstanceOut)
def ie_ng_select(
    game_id: int,
    data: IeNgSelectRequest,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _game_or_404(db, game_id)
    player = _get_player(db, game_id, current_user.id, faction)
    try:
        inst = deck_engine.ie_ng_select(
            db, game, player, data.keep_instance_id,
            current_user.id, current_user.display_name,
            return_from_hand_instance_id=data.return_from_hand_instance_id,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    db.refresh(inst)
    return inst


@router.post("/games/{game_id}/ie/ng/reveal", response_model=CastleCardInstanceOut)
def ie_ng_reveal(
    game_id: int,
    data: IeNgRevealRequest,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _game_or_404(db, game_id)
    player = _get_player(db, game_id, current_user.id, faction)
    try:
        inst = deck_engine.ie_ng_reveal(
            db, game, player, data.instance_id,
            current_user.id, current_user.display_name,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    db.refresh(inst)
    return inst


@router.post("/games/{game_id}/ie/ng/take-unification", response_model=CastleCardInstanceOut, status_code=201)
def ie_ng_take_unification(
    game_id: int,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Turn 1 — Germany takes the Unification (IE-208) instead of drawing 3."""
    game = _game_or_404(db, game_id)
    player = _get_player(db, game_id, current_user.id, faction)
    try:
        inst = deck_engine.ie_ng_take_unification(
            db, game, player, current_user.id, current_user.display_name,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    db.refresh(inst)
    return inst


@router.post("/games/{game_id}/tm/draw-cp-resource")
def tm_draw_cp_resource(
    game_id: int,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Draw naval resources until one with CP > 0 is found. Cards with
    0 CP are revealed publicly in the log and returned to the bottom of
    the deck. The qualifying card goes to the player's hand. Reshuffles
    the naval deck afterwards."""
    game = _game_or_404(db, game_id)
    from .. import acting as _acting
    _acting.tm_manual_only_moderator(game, current_user.id, "draw a resource")
    if game.game_type_code != "tm":
        raise HTTPException(400, "This action is only available in TM games")
    player = _get_player(db, game_id, current_user.id, faction)
    turn = game.current_turn or 1
    drawn_card, skipped = deck_engine.tm_draw_cp_resource(
        db, game, player, turn, current_user.id, current_user.display_name)
    db.commit()
    return {
        "ok": drawn_card is not None,
        "card_name": drawn_card.card.name if drawn_card else None,
        "skipped": [f"{n} (0 CP)" for n in skipped],
    }


@router.post("/games/{game_id}/tm/draw-naval-to-loot")
def tm_draw_naval_to_loot(
    game_id: int,
    faction: Optional[str] = Query(None),
    container: Optional[int] = Query(None, description="Which nao (loot container) to stash the resource in — required when the faction has more than one nao"),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """TM only. Draw a random naval resource from the deck and put it in
    the player's stored loot (one of their naos). Card identity stays
    hidden from other players (standard loot visibility)."""
    game = _game_or_404(db, game_id)
    from .. import acting as _acting
    _acting.tm_manual_only_moderator(game, current_user.id, "draw a resource")
    if game.game_type_code != "tm":
        raise HTTPException(400, "This action is only available in TM games")
    player = _get_player(db, game_id, current_user.id, faction)
    turn = game.current_turn or 1

    try:
        container_val = deck_engine._validate_loot_container(
            game, player.faction, container,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))

    from datetime import datetime as _dt, timezone as _tz

    candidates = (
        db.query(castle_models.CastleGameCardInstance)
        .options(joinedload(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.game_id == game.id,
            castle_models.CastleGameCardInstance.deck_type == "naval",
            castle_models.CastleGameCardInstance.state == "in_deck",
        ).all()
    )
    if not candidates:
        return {"ok": False, "reason": "no_naval_in_deck"}

    inst = rng_for(db, game).choice(candidates, key=lambda i: i.id, why="TM naval resource to loot")
    inst.state = "stored_loot"
    inst.held_by_player_id = player.id
    inst.loot_container = container_val
    inst.drawn_at = _dt.now(_tz.utc)
    db.flush()

    deck_engine._log(
        db, game.id, turn, current_user.id, current_user.display_name,
        "draw_naval_to_loot", {
            "faction": player.faction,
            "container": container_val,
        }, card_instance_id=inst.id,
    )
    # Intentionally no reshuffle here: unlike Draw-a-CP-resource, this action
    # only removes a single random card from the deck without revealing any of
    # the others, so the remaining deck order is still just as random as it
    # was before the pull.
    db.commit()
    return {"ok": True, "card_name": inst.card.name, "container": container_val}


class _ToggleIn(BaseModel):
    value: bool


_TM_TOGGLE_DEFS = {
    # muley_hacen_zahara is no longer a player toggle: the card flips it, and
    # a war between Spain and the Nasrids on the map before it (tm_watch_treaties)
    "muley_hacen_zahara": {
        "card": "TM-022",
        "player_can_deactivate": False,
    },
    "peace_alcacovas": {
        "card": "TM-106",
        "player_can_deactivate": False,
        "deactivate_locks": True,
    },
    "treaty_barcelona": {
        "card": "TM-118",
        "player_can_deactivate": False,
    },
    # The surrenders of the Nasrids, the Beltranejos and Catalonia are no longer
    # toggles: the server checks and applies them (deck_engine._tm_*_surrender).
    # gibraltar_controlled_by_nasrids: read from the map now (tm_watch_treaties)
}


def _tm_plays(game, user, faction_name: str) -> bool:
    """The user plays that faction here, or moderates the game (a site admin is neither, unless seated)."""
    return any(p.user_id == user.id and p.faction in (faction_name, "moderator") for p in game.players)


@router.post("/games/{game_id}/tm/nasrid-surrender-choice")
def tm_nasrid_surrender_choice(
    game_id: int, data: _ToggleIn,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """22.1: Spain holds Granada and one other Nasrid key, so whether the Nasrid
    Kingdom surrenders in this turn's Victory Phase is Spain's choice. The turn
    cannot advance until Spain answers; Spain may change its mind until then."""
    game = _game_or_404(db, game_id)
    if game.game_type_code != "tm":
        raise HTTPException(400, "TM only")
    if not _tm_plays(game, current_user, "spain"):
        raise HTTPException(403, "Only the Spanish player (or the moderator) can decide it")
    gv = dict(game.game_variables or {})
    if gv.get("nasrids_surrender"):
        raise HTTPException(400, "The Nasrid Kingdom has already surrendered")
    if gv.get(deck_engine.TM_NASRID_DECLARED) is not None:
        raise HTTPException(400, "The surrender is under way: the Muslim player answers its form first (22.1)")
    turn = game.current_turn or 1
    if not deck_engine.tm_nasrid_optional(deck_engine._TmBoard(game, turn)):
        raise HTTPException(400, "Spain does not hold Granada and one other Nasrid key")
    gv["tm_nasrid_choice"] = {"turn": turn, "compel": bool(data.value)}
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    deck_engine._log(db, game.id, turn, current_user.id, current_user.display_name,
                     "tm_nasrid_surrender_choice", {"turn": turn, "compel": bool(data.value)})
    db.commit()
    return {"ok": True, "compel": bool(data.value)}


@router.post("/games/{game_id}/tm/victory/revert")
def tm_victory_revert(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """The moderator undoes a declared victory that came from a mistake (a wrong
    control marker, a VP miscount): the game goes on, and that victory is not
    declared again for the same turn. Before the end is confirmed only: then it is final."""
    game = _game_or_404(db, game_id)
    if game.game_type_code != "tm":
        raise HTTPException(400, "TM only")
    is_mod = any(p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    if not is_mod:
        raise HTTPException(403, "Only the moderator can revert a victory")
    if game.status == "completed":
        raise HTTPException(409, deck_engine.TM_END_FINAL)
    try:
        v = deck_engine.tm_revert_victory(db, game, current_user.id, current_user.display_name)
    except ValueError as e:
        raise HTTPException(400, str(e))
    db.commit()
    return {"ok": True, "reverted": v}


@router.get("/games/{game_id}/tm/replacements")
def tm_replacements_get(
    game_id: int,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """18.6: every player's options, who has answered, and whether they are placed."""
    game = _game_or_404(db, game_id)
    if game.game_type_code != "tm":
        raise HTTPException(400, "TM only")
    gv = game.game_variables or {}
    rep = gv.get("tm_replacements") or {}
    turn = game.current_turn or 1
    mine = rep if rep.get("turn") == turn else {}
    opts = deck_engine.tm_replacement_options(game)
    d = deck_engine._tm_board_def()
    names = {sid: (d["spaces"].get(sid) or {}).get("name", sid)
             for powers in opts.values() for o in powers.values() for sid in o["spaces"]}
    pnames = {pw: (d["powers"].get(pw) or {}).get("name", pw) for powers in opts.values() for pw in powers}
    return {"turn": turn, "options": opts, "names": names, "power_names": pnames,
            "answered": sorted((mine.get("picks") or {}).keys()), "done": bool(mine.get("done")),
            "pending": deck_engine.tm_replacements_pending(game),
            **({"my_plan": _tm_plan_of(game, faction, "winter")} if faction and _tm_plays(game, current_user, faction) else {})}


def _tm_plan_of(game, faction: str, what: str) -> Optional[dict]:
    from .. import tm_plans
    return tm_plans.of(game, faction).get(what)


class _ReplIn(BaseModel):
    faction: str
    picks: dict


def _tm_no_unit_missing(game, faction: str, picks: dict) -> None:
    """18.6: "each major power ... adds one regular": a player places every one of them; only the
    moderator says that one was already placed by hand."""
    names = deck_engine._tm_board_def()["powers"]
    left = [(names.get(pw) or {}).get("name", pw) for pw in deck_engine.tm_replacement_options(game).get(faction, {})
            if ((picks or {}).get(pw) or {}).get("space") in (None, "", "none")]
    if left:
        raise HTTPException(400, f"Say where the new unit of {', '.join(left)} goes (18.6)")


@router.post("/games/{game_id}/tm/replacements")
def tm_replacements_post(
    game_id: int, data: _ReplIn,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """One player's winter replacement choice (the moderator may answer for anyone)."""
    game = _game_or_404(db, game_id)
    if game.game_type_code != "tm":
        raise HTTPException(400, "TM only")
    if not _tm_plays(game, current_user, data.faction):
        raise HTTPException(403, "You can only answer for your own power")
    soon = deck_engine.tm_replacements_too_soon(game, data.faction) if _tm_enforced(game, current_user) else None
    if soon:
        raise HTTPException(400, soon)
    if _tm_enforced(game, current_user):
        _tm_no_unit_missing(game, data.faction, data.picks)
    try:
        rep = deck_engine.tm_replacements_submit(db, game, data.faction, data.picks,
                                                 current_user.id, current_user.display_name)
    except ValueError as e:
        raise HTTPException(400, str(e))
    db.commit()
    return {"ok": True, "done": bool(rep.get("done"))}


class _ResIn(BaseModel):
    key: str
    opts: dict = {}
    assign: dict = {}


def _tm_res_item(game, key):
    it = next((i for i in deck_engine.tm_resources_items(game) if i["key"] == key), None)
    if not it:
        raise HTTPException(400, "Nothing to roll there")
    return it


def _tm_res_may(game, user, it) -> bool:
    """Only the player who has to act now (or the moderator)."""
    return _tm_plays(game, user, it.get("actor") or it["player"])


class _TmResponseCfgIn(BaseModel):
    mode: str
    targets: Choices = {}


@router.get("/games/{game_id}/tm/response-config")
def tm_response_config_get(
    game_id: int,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """The caller's own response cards (now only TM-062 Witchcraft): whether it
    holds one, how it is set, and whether a pause is waiting on it. Private:
    no other player can read it."""
    game = _game_or_404(db, game_id)
    if game.game_type_code != "tm":
        raise HTTPException(400, "TM only")
    player = _get_player(db, game_id, current_user.id, faction, allow_during_pause=True)
    out = deck_engine.tm_response_config(db, game, player)
    db.commit()
    return out


@router.post("/games/{game_id}/tm/response-config")
def tm_response_config_post(
    game_id: int,
    data: _TmResponseCfgIn,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Set the caller's response card: 'none' (never pause) or 'pause' with
    {card id: 'any' | faction}. Silent: nothing goes to the journal."""
    game = _game_or_404(db, game_id)
    if game.game_type_code != "tm":
        raise HTTPException(400, "TM only")
    player = _get_player(db, game_id, current_user.id, faction, allow_during_pause=True)
    try:
        out = deck_engine.tm_response_config_set(db, game, player, data.mode, data.targets)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    live.quiet(db)
    db.commit()
    return out


@router.get("/games/{game_id}/tm/resources")
def tm_resources_get(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """18.8: this winter's resource rolls, what the map gives each, and which are done."""
    game = _game_or_404(db, game_id)
    if game.game_type_code != "tm":
        raise HTTPException(400, "TM only")
    if deck_engine.tm_winter_start(db, game, current_user.id, current_user.display_name) or deck_engine.tm_winter_resume(db, game):
        db.commit()          # everyone had passed by another way: start the Winter now; or its dice were still owed (18.5)
    before = (game.game_variables or {}).get("tm_impulse")
    if deck_engine.tm_winter_cp(db, game, "muslim") and (game.game_variables or {}).get("tm_impulse") != before:
        db.commit()          # a game already at the Algiers Regency's step gets its 6 CP (18.1)
    d = deck_engine._tm_board_def()
    items = deck_engine.tm_resources_items(game)
    for it in items:   # a Warehouse is private: others see only how many
        if it["kind"] == "discard" and not _tm_plays(game, current_user, it["player"]):
            it["cards"] = [{"hidden": True} for _ in it.get("cards") or []]
    from ..games.tm import winter_fleet as _wf
    for it in items:   # 18.7: what each Nao, escort, squadron and naval leader may do
        if it["kind"] == "fleet" and not it.get("done"):
            it["fleet"] = _wf.options(game.game_variables or {}, game.current_turn or 1, it["player"],
                                      deck_engine.tm_fleet_flags(db, game, it["player"]))
    from ..games.tm import winter_home as _wh
    for it in items:   # 18.5: where each land stack and army leader may go
        if it["kind"] == "home" and not it.get("done"):
            it["home"] = _wh.options(game.game_variables or {}, game.current_turn or 1, it["player"])
    names = {sid: sp.get("name", sid) for sid, sp in d["spaces"].items()}
    names.update({c: (d["settlements"].get(c) or d["spaces"].get(c) or {}).get("name") or c.replace("_", " ").title()
                  for c in deck_engine.TM_COLONIES})
    turn = game.current_turn or 1
    pilot = (game.game_variables or {}).get("tm_pilot") or {}
    gv = game.game_variables or {}
    st = gv.get("tm_resources") or {}
    st = st if st.get("turn") == turn else {}
    return {"turn": turn, "items": items, "names": names,
            "pilot": pilot if pilot.get("turn") == turn else None,
            "started": gv.get("tm_winter_started_turn") == turn, "auto_res": bool(st.get("auto_res")),
            "algiers": bool(st.get("algiers")), "ns_improvements": int(gv.get("tm_ns_improvements") or 0)}


class _ImprIn(BaseModel):
    n: int


@router.post("/games/{game_id}/tm/ns-improvements")
def tm_ns_improvements(
    game_id: int, data: _ImprIn,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """France's North Sea trade improvement markers (0-4), read by the Winter trade roll.
    A correction by hand, the moderator's only: France buys them with 2 CP in an
    impulse, in the action menu (owner, 11 December 2026)."""
    game = _game_or_404(db, game_id)
    if game.game_type_code != "tm":
        raise HTTPException(400, "TM only")
    if not _tm_plays(game, current_user, "moderator"):
        raise HTTPException(403, "Only the moderator corrects the North Sea trade improvements; France buys them with 2 CP in its impulse (action menu)")
    gv = dict(game.game_variables or {})
    gv["tm_ns_improvements"] = max(0, min(4, int(data.n)))
    deck_engine._tm_save_gv(db, game, gv)
    deck_engine._log(db, game.id, game.current_turn or 1, current_user.id, current_user.display_name,
                     "tm_ns_improvements", {"n": gv["tm_ns_improvements"]})
    db.commit()
    return {"ok": True, "n": gv["tm_ns_improvements"]}


class _PilotIn(BaseModel):
    for_player: str


@router.post("/games/{game_id}/tm/pilot")
def tm_pilot_set(
    game_id: int, data: _PilotIn,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """TM-075 Experienced Pilot: the player who played it (or the moderator)
    corrects on whose behalf it was played this turn."""
    game = _game_or_404(db, game_id)
    if game.game_type_code != "tm":
        raise HTTPException(400, "TM only")
    turn = game.current_turn or 1
    pilot = (game.game_variables or {}).get("tm_pilot") or {}
    if pilot.get("turn") != turn:
        raise HTTPException(400, "Experienced Pilot has not been played this turn")
    if not _tm_plays(game, current_user, pilot.get("by")):
        raise HTTPException(403, "Only the player who played it")
    if data.for_player not in ("muslim", "portugal", "spain", "france"):
        raise HTTPException(400, "Unknown player")
    deck_engine.tm_set_pilot(db, game, turn, pilot.get("by"), data.for_player, current_user.id, current_user.display_name)
    db.commit()
    return {"ok": True}


@router.post("/games/{game_id}/tm/resources/roll")
def tm_resources_roll(
    game_id: int, data: _ResIn,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _game_or_404(db, game_id)
    if game.game_type_code != "tm":
        raise HTTPException(400, "TM only")
    it = _tm_res_item(game, data.key)
    if not _tm_res_may(game, current_user, it):
        raise HTTPException(403, "That roll is not yours")
    _tm_open_sea_battles(db, game)
    opts = dict(data.opts or {})
    if "improvements" in opts and not _tm_plays(game, current_user, "moderator"):
        # France's trade improvements are bought with 2 CP in an impulse (the action
        # menu); only the moderator corrects the count by hand (owner, 11 December 2026)
        opts.pop("improvements")
    if it.get("kind") == "home" and "plan" not in opts and _tm_enforced(game, current_user):
        # 18.5 confirmed by hand only once nothing is left where it may not winter (the audit
        # of 16 Dec 2026: Portuguese units stayed in Seville and Valladolid after their sieges
        # ended, and the Castilian replacement joined them there)
        from ..games.tm import moves as tm_moves, winter_home as tm_wh
        # a strategic space keeps one of the player's land units in all, a fortified one four (18.5, 1)
        sts = tm_wh.stacks(game.game_variables or {}, game.current_turn or 1, it["player"])
        left = [(x["space"], x["n"] - keep) for x, keep in
                zip(sts, tm_wh.keeps(game.game_variables or {}, it["player"], sts)) if x["n"] > keep]
        if left:
            raise HTTPException(400, "18.5: these units must go home first: " + ", ".join(
                f"{n} in {tm_moves.place_name(sid)}" for sid, n in left)
                + " (send them with the panel, or move them by hand)")
    if it.get("kind") == "fleet" and "plan" not in opts and _tm_enforced(game, current_user):
        # 18.7 the same: squadrons at sea or in a port that is not theirs to winter in go to the nearest one
        from ..games.tm import winter_fleet as tm_wf
        left = tm_wf.options(game.game_variables or {}, game.current_turn or 1, it["player"])["fleets"]
        if left:
            raise HTTPException(400, "18.7: these squadrons must return to port first: " + ", ".join(
                f"{f['n']} in {f['space_name']}" for f in left) + " (send them with the panel, or move them by hand)")
    try:
        res = deck_engine.tm_resources_roll(db, game, data.key, opts, current_user.id, current_user.display_name)
    except ValueError as e:
        raise HTTPException(400, str(e))
    db.commit()
    return res


@router.post("/games/{game_id}/tm/resources/assign")
def tm_resources_assign(
    game_id: int, data: _ResIn,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _game_or_404(db, game_id)
    if game.game_type_code != "tm":
        raise HTTPException(400, "TM only")
    it = _tm_res_item(game, data.key)
    if not _tm_res_may(game, current_user, it):
        raise HTTPException(403, "That choice is not yours")
    try:
        res = deck_engine.tm_resources_assign(db, game, data.key, data.assign, current_user.id, current_user.display_name)
    except ValueError as e:
        raise HTTPException(400, str(e))
    db.commit()
    return res


@router.post("/games/{game_id}/tm/resources/by-hand")
def tm_resources_by_hand(
    game_id: int, data: _ResIn,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """A roll already made at the table (or one that does not apply): mark it done. The moderator's
    only, where the rules are enforced (the owner, 26 Dec 2026: CASTLE rolls, the players choose)."""
    game = _game_or_404(db, game_id)
    if game.game_type_code != "tm":
        raise HTTPException(400, "TM only")
    it = _tm_res_item(game, data.key)
    if not _tm_res_may(game, current_user, it):
        raise HTTPException(403, "That roll is not yours")
    if _tm_enforced(game, current_user):
        raise HTTPException(403, "Only the moderator marks a step of the Winter as done by hand")
    acting.tm_still_played(game, current_user.id)
    try:
        deck_engine.tm_resources_by_hand(db, game, data.key, current_user.id, current_user.display_name)
    except ValueError as e:
        raise HTTPException(400, str(e))
    db.commit()
    return {"ok": True}


class _TmMinorIn(BaseModel):
    minor: str
    mode: str = "all"             # all | event | pope | curia
    resolver: Optional[str] = None
    pope: Optional[str] = None
    adj: dict = {}


@router.post("/games/{game_id}/tm/minors/resolve")
def tm_resolve_minor(
    game_id: int, data: _TmMinorIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Resolve a TM minor power's diplomatic status (21.6, 21.7) on the server:
    the dice, the winner, its alliance (or the Papacy's ally and a new Pope),
    and its spaces on the map (castle/games/tm/minors.py)."""
    from ..games.tm import minors as tm_minors
    game = _game_or_404(db, game_id)
    if game.game_type_code != "tm":
        raise HTTPException(400, "TM only")
    if not any(p.user_id == current_user.id for p in game.players):
        raise HTTPException(403, "You are not in this game")
    # 21.2: an event, a new Pope or a declaration of war calls for it, and those roll it themselves
    acting.tm_manual_only_moderator(game, current_user.id, "resolve a minor power's status")
    gv = game.game_variables or {}
    adj = {k: v for k, v in (data.adj or {}).items() if v}
    why = tm_minors.problem(gv, data.minor, data.mode, data.resolver, data.pope, adj,
                            deck_engine._tm_board_def()["powers"])
    if why:
        raise HTTPException(400, why)
    rng = rng_for(db, game)
    name = (deck_engine._tm_board_def()["powers"].get(data.minor) or {}).get("name", data.minor)
    roll = lambda n: rng.dice(n, why=f"TM 21.6 diplomatic status of {name}")
    new_gv, res = tm_minors.apply(gv, data.minor, data.mode, data.resolver, data.pope, adj, roll,
                                  game.current_turn or 1)
    end = res.pop("borgia_end", None)
    deck_engine._tm_save_gv(db, game, new_gv)
    deck_engine._log(db, game.id, game.current_turn or 1, current_user.id, current_user.display_name,
                     "tm_minor_resolved", res)
    if end:                               # 21.7: the Muslim lost the Papacy he held through Borgia
        deck_engine._log(db, game.id, game.current_turn or 1, current_user.id, current_user.display_name,
                         "tm_borgia_papacy_end", end)
    db.commit()
    return res


def _acts_for(db: Session, game, user, faction: str) -> bool:
    """The user holds `faction`'s seat, or the moderator's (acting for it)."""
    return acting.seat_for(db, game, user.id, faction) is not None


def _plays_or_acts(db: Session, game, user, faction: str) -> bool:
    """The user holds `faction`'s seat, or is the moderator acting for it in
    this request (?faction=, castle/acting.py): then the player's own rules
    and dice apply. The moderator moving pieces as himself is by hand (G4)."""
    if any(p.user_id == user.id and p.faction == faction and p.status == "confirmed" for p in game.players):
        return True
    return acting.acting_for(db) == faction and acting.is_moderator(game, user.id)


def _tm_participant(db: Session, game_id: int, current_user):
    game = _game_or_404(db, game_id)
    if game.game_type_code != "tm":
        raise HTTPException(400, "TM only")
    if not any(p.user_id == current_user.id for p in game.players):
        raise HTTPException(403, "You are not in this game")
    return game


class _TmMoveIn(BaseModel):
    model_config = {"populate_by_name": True}
    from_: str = Field(..., alias="from")
    to: str
    picks: Picks


def _tm_own_pieces(game, user, gv: dict, picks: list) -> None:
    """Step 3: a player moves only his own pieces (his powers', his allied minors', his
    Naos); the moderator moves anybody's (a correction)."""
    from .. import acting
    if acting.is_moderator(game, user.id) or not picks:
        return
    from ..games.tm import engagement as tm_eng
    from ..games.tm import ocean_piracy as tm_op
    owned = {p.faction for p in game.players if p.user_id == user.id and p.status == "confirmed"}
    whose = set()
    for p in picks:
        it = (p.get("item") or {}) if isinstance(p, dict) else {}
        whose.add(tm_op.nao_player(it.get("id"), gv) if it.get("kind") == "nao" else tm_eng.mover_player(gv, [p]))
    if not whose <= owned:
        raise HTTPException(403, "You move only your own pieces; the moderator corrects the others")


def _tm_move_action(chk: Optional[dict], picks: list) -> Optional[str]:
    """Which action of the Player Card a checked move is (11.1, 16.1, 16.3)."""
    from ..games.tm import moves as tm_moves
    if not chk or not chk.get("cost"):
        return None
    if chk.get("action"):
        return chk["action"]
    if picks and tm_moves.pick_cat(picks[0]) == "naval":
        return "naval_move"
    if any("naval transport" in n for n in chk.get("notes") or []):
        return "naval_transport"
    return "move_pass" if chk["cost"] == 2 else "move_clear"


def _tm_map_cp(game, player: Optional[str], action: str, cp: Optional[int] = None) -> Optional[int]:
    """What an action done on the map costs now: cp (else its base), and 1 more when it repeats
    with a resource's CP one the impulse's card paid for (11.0, as in the action menu)."""
    from ..games.tm import impulses as tm_imp
    return tm_imp.cost_now((game.game_variables or {}).get("tm_impulse"), game.current_turn or 1, player, action, base=cp) or cp


def _tm_enforced(game, user) -> bool:
    """G3 "exige" for TM: a player's breach is refused, not only noted. Never for the
    moderator (who may do anything, as himself or acting for a power); a game may turn
    it off (game_variables.tm_rules.enforce = false, the moderator's switch)."""
    if game.game_type_code != "tm" or acting.is_moderator(game, user.id):
        return False
    return ((game.game_variables or {}).get("tm_rules") or {}).get("enforce", True) is not False


def _tm_require_cp(db, game, user, player: Optional[str], action: str, cp: Optional[int] = None,
                   fleet: Optional[str] = None, start: Optional[str] = None, units: Optional[list] = None) -> None:
    """11.0, 11.1 enforced: an action only in the player's own impulse (or right after a
    response card it played) and only with the CP the impulse has left; with a Home
    card's CP, a move, assault or foreign war needs a land unit of its power (units:
    the powers of the land units taking part)."""
    if not player or not _tm_enforced(game, user) or not deck_engine.tm_cp_open_for(db, game, player):
        return
    from ..games.tm import impulses as tm_imp
    st, turn = (game.game_variables or {}).get("tm_impulse"), game.current_turn or 1
    try:
        why = tm_imp.may_spend(st, turn, player, action, cp, fleet=fleet, start=start)
    except ValueError as e:
        why = str(e)
    if not why and units is not None:
        why = _tm_units_refusal(game, player, action, cp, units)
        why = why and why[0].upper() + why[1:]
    if not why:
        need = tm_imp.cp_now(st, turn, player, action, cp, fleet=fleet, start=start)
        why = tm_imp.guanche_refusal(st, turn, player, action, need, units)
    if why:
        raise HTTPException(400, why)


def _tm_impulse_only(db, game, user, player: Optional[str]) -> None:
    """15.1, 20.9: an assault and a Foreign War cost 1 CP: with no impulse to spend it in, there is none."""
    if _tm_enforced(game, user) and not deck_engine.tm_cp_open_for(db, game, player):
        raise HTTPException(400, "Actions are taken in the Action Phase (or in your own Headline Event, 10)")


def _tm_units_refusal(game, player: str, action: str, cp: Optional[int], units: list) -> Optional[str]:
    """Why the CP of this impulse's card may not pay for an action of these units (11.0, 20.1, 20.4), or None."""
    from ..games.tm import impulses as tm_imp
    from ..games.tm.engagement import home_card_powers
    gv, turn = game.game_variables or {}, game.current_turn or 1
    return tm_imp.home_refusal(gv.get("tm_impulse"), turn, player, action, home_card_powers(game.game_variables, units)
                               if action in tm_imp.HOME_WITH_UNIT else units) \
        or tm_imp.beltranejos_refusal(gv, turn, player, action, units, cp or tm_imp.ACTIONS[action][1]) \
        or ("morisco" in units and tm_imp.morisco_refusal(gv, turn, cp or tm_imp.ACTIONS[action][1])) or None


def _tm_require_piracy(db, game, user, player: str, cp: Optional[int] = None) -> None:
    """Piracy is an action (16.4, 16.5): the CP of the player's impulse, and never outside one but
    in the Winter's Algiers Regency step (18.1), whose 6 CP the player counts."""
    if _tm_enforced(game, user) and not deck_engine.tm_cp_open_for(db, game, player) \
            and not deck_engine.tm_piracy_unmarked(game, player):
        raise HTTPException(400, "Piracy is an action of your own impulse (16.4)")
    _tm_require_cp(db, game, user, player, "piracy", cp)


def _tm_enforce_move(db, game, user, gv: dict, chk: Optional[dict], data) -> None:
    """A player's move, the rules enforced: what the rules leave no doubt about is
    refused (movecheck.Hard), and the move's CP must be in its impulse."""
    if not chk or not _tm_enforced(game, user):
        return
    if chk.get("hard"):
        raise HTTPException(400, "; ".join(chk["hard"]))
    from ..games.tm import engagement as tm_eng, naval as tm_naval
    what = _tm_move_action(chk, data.picks)
    if what:
        player = tm_eng.mover_player(gv, data.picks)
        naval = {"fleet": tm_naval.navy(gv, game.current_turn or 1, player, tm_eng.mover_powers(data.picks)),
                 "start": data.from_} if what == "naval_move" else {}
        _tm_require_cp(db, game, user, player, what, chk["cost"], **naval,
                       **({} if what == "naval_move" else {"units": tm_eng.land_unit_powers(data.picks)}))


# Off-map boxes whose counters only the server (an event, the Winter, a ransom) or the
# moderator moves: the units not yet available, the Garrison against England (it
# leaves with the Treaty of Etaples), the captives, the Turn Track, the Djerba corsair's
# box, the Overseas Voyages... So any place that is not one of those a move of 13.1 or 16.1
# joins: a box of the map stood between any two spaces, for no CP (the audit of 26 Dec 2026)


def _tm_players_place(pid) -> bool:
    """A place a player's own move may leave or enter: a space, a Sea Zone, an Ocean Zone, the
    Built Naos box, a settlement or a Foreign War card (its own limits: card_move_problem)."""
    from ..games.tm import exploration as tm_exp, foreign_war as tm_fw, movecheck as tm_check, moves as tm_moves
    from ..games.tm import ov_war as tm_ov
    if not isinstance(pid, str):
        return False
    return bool(tm_check.kind(pid) or tm_exp.is_ocean(pid) or pid == tm_exp.BUILT or tm_moves._colony_at(pid)
                or tm_fw.is_war(pid) or pid == tm_ov.BOX)


def _tm_enforce_box_move(db, game, user, data) -> None:
    """The audits of 14 and 16 Dec 2026: a player moved the Garrison against England,
    or the units not yet available, straight onto the map (Braga, Perpignan...)."""
    if not _tm_enforced(game, user):
        return
    from ..games.tm import engagement as tm_eng, moves as tm_moves
    for place in (data.from_, data.to):
        if not _tm_players_place(place):
            raise HTTPException(400, f"{tm_moves.place_name(place)}: its counters are moved by the server "
                                     f"or by the moderator, not by a player's move")
    from ..games.tm import foreign_war as tm_fw
    why = tm_fw.card_move_problem(game.game_variables or {}, data.from_, data.to, [p for p in data.picks if isinstance(p, dict)],
                                 game.current_turn or 1)
    if why:
        raise HTTPException(400, why)
    # 16.1: "Only Naos can move between Ocean Zones", and Ocean Zone 1 is adjacent to the
    # Built Naos box; squadrons reach an Ocean Zone only as escorts (the Send Naval Escort
    # action, the Spring's Naval Escort Segment), never by a move (the audit of 16 Dec 2026
    # sailed a squadron from Ocean Zone 3 to Meknes, and from Ocean Zone 2 to Orleans)
    expl = lambda pid: str(pid).startswith("ocean_") or pid == "built_naos"
    naos = [p for p in data.picks if isinstance(p, dict) and (p.get("item") or {}).get("kind") == "nao"]
    if (expl(data.from_) or expl(data.to)) and len(naos) < len(data.picks):
        raise HTTPException(400, "Only Naos move on the Exploration Map (16.1); squadrons go to an Ocean Zone and "
                                 "back as escorts (the Send Naval Escort action, the Spring's Naval Escort Segment)")
    if naos and not all(expl(x) or tm_moves._colony_at(x) for x in (data.from_, data.to)):
        raise HTTPException(400, "Naos move between the Built Naos box, the Ocean Zones and the settlements (16.1)")
    if naos and (game.game_variables or {}).get("tm_winter_started_turn") == (game.current_turn or 1) \
            and not deck_engine.tm_winter_cp(db, game, tm_eng.mover_player(game.game_variables or {}, naos)):
        raise HTTPException(400, "In the Winter your Naos return home, or stay, in the Winter panel (18.7)")


_TM_NOT_THE_PHASE = ("Moves are made in the Action Phase, or in the impulse of your own Headline "
                     "Event (10); the Spring deployment and the Naval Escort have their own panels")


def _tm_not_the_phase(db, game, player: Optional[str]) -> str:
    """Why this player moves nothing now. In the Headlines, what comes first (a table, 29 Dec 2026: Spain tried
    to make on the map the move of The Crown of Aragon, whose event was not executed yet)."""
    hp = db.query(castle_models.CastleHeadlinesPhase).filter_by(game_id=game.id, turn_number=game.current_turn or 1).first()
    if hp is not None and hp.status == "pending":
        return "The Headlines are not revealed yet: a move that the event of yours gives is asked once it is played, in Now (10)"
    if hp is None or hp.status != "revealed":
        return _TM_NOT_THE_PHASE
    mine = next((s for s in hp.submissions if s.player.faction == player), None)
    if mine is None or mine.headline_played or not 1 <= (mine.rank or 0) <= 3 or mine.rank < (hp.current_rank or 0):
        return _TM_NOT_THE_PHASE
    if mine.rank == hp.current_rank and not (hp.extra_state or {}).get("waiting"):
        return "Play your Headline first, with its button in Now: a move that its event gives is then asked there, step by step (10)"
    return "Your Headline Event is not executed yet: it waits for those before it; a move that it gives is asked then, in Now (10)"


def _tm_nao_gate(db, game, user, player: str, nids: list, frm: str, to: Optional[str] = None) -> dict:
    """16.1, 16.6: the one check of every way of using a Nao's move: to another Ocean Zone, a settlement or
    the Built Naos box, founding a settlement and the Cartography roll. A player held to the rules moves his
    own Naos from where they are, in the Action Phase, to an adjacent place, on a Naval Move of his impulse
    (1 CP, or the one just taken, each Nao once). Returns the CP, navy and marks tm_spend_cp takes."""
    from ..games.tm import exploration as tm_exp
    from ..games.tm import moves as tm_moves
    gv, turn = game.game_variables or {}, game.current_turn or 1
    if _tm_enforced(game, user):
        at = {m.get("id"): m.get("space") for m in gv.get("tm_markers") or [] if isinstance(m, dict) and m.get("kind") == "nao"}
        if any(at.get(n) != frm or tm_exp.controller(gv, n) != player for n in nids):
            raise HTTPException(400, f"No such Nao of yours in {tm_moves.place_name(frm)}")
        if not deck_engine.tm_cp_open_for(db, game, player):
            raise HTTPException(400, _tm_not_the_phase(db, game, player))
        why = (tm_exp.adjacent_problem(frm, to, turn) or _tm_nao_limit(db, game, player, frm, to, nids)) if to else None
        if why:
            raise HTTPException(400, why)
    naval = _tm_nao_fare(game, player, nids, frm, to)
    _tm_require_cp(db, game, user, player, "naval_move", **naval)
    return naval


def _tm_nao_fare(game, player: str, nids: list, frm: str, to: Optional[str]) -> dict:
    """The CP, navy and marks a Naval Move of these Naos takes (impulses.spend)."""
    from ..games.tm import exploration as tm_exp
    from ..games.tm import impulses as tm_imp
    power = (tm_exp.nao(nids[0]) or {}).get("power") if nids else None
    # frm: an impulse under way when the Naos began to leave only their own marks may hold places
    return {"fleet": tm_imp.fleet_of(player, [power] if power else [], game.current_turn or 1), "cp": _tm_map_cp(game, player, "naval_move"),
            "start": [frm] + ([f"{frm}>{to}"] if to else []) + [m for n in nids for m in tm_imp.nao_marks(n, frm)]}


def _tm_nao_withdraw(db, game, user, gv: dict, data) -> dict:
    """17.4: a player with two Naos on the Exploration Map removes one, in his impulse and with the CP for it,
    to sail a third from the Built Naos box: "When a Nao is removed from the map for any reason, place it on the
    next turn of the Turn Track", its cargo lost with it."""
    from ..games.tm import exploration as tm_exp, moves as tm_moves, ocean_piracy as tm_op
    from ..games.tm.engagement_db import DbPort as _EP
    nid = data.picks[0]["item"].get("id")
    player = tm_exp.controller(gv, nid)
    if (tm_op.nao_marker(gv, nid) or {}).get("space") != data.from_:
        raise HTTPException(400, f"No such Nao of yours in {tm_moves.place_name(data.from_)}")
    if not deck_engine.tm_cp_open_for(db, game, player):
        raise HTTPException(400, _tm_not_the_phase(db, game, player))
    why = tm_exp.withdraw_problem(gv, player, nid)
    if why:
        raise HTTPException(400, why)
    _tm_require_cp(db, game, user, player, "naval_move",
                   **_tm_nao_fare(game, player, tm_exp.built_naos(gv, player)[:1], tm_exp.BUILT, "ocean_1"))
    try:
        new, res = tm_moves.apply(gv, data.from_, data.to, data.picks, game.current_turn or 1)
    except tm_moves.MoveError as e:
        raise HTTPException(400, str(e))
    m = tm_op.nao_marker(new, nid)
    m.pop("damaged", None)
    m.pop("boarded", None)
    deck_engine._tm_save_gv(db, game, new)
    lost = tm_op.lose_loot(_EP(db, game, user.id, user.display_name), gv)
    res["notes"] = ["removed to sail another Nao (17.4)"] + (["its cargo is lost"] if lost else [])
    deck_engine._log(db, game.id, game.current_turn or 1, user.id, user.display_name, "tm_move", res)
    db.commit()
    return res


def _tm_nao_limit(db, game, player: str, frm: str, to: str, nids: list) -> Optional[str]:
    """16.1: why these Naos may not go to that Ocean Zone now (exploration.limit_problem), or None."""
    from ..games.tm import exploration as tm_exp
    gv = game.game_variables or {}
    return tm_exp.limit_problem(gv, game.current_turn or 1, player, frm, to, nids,
                                deck_engine.tm_event_happened(db, game, "TM-028"), bool(gv.get("tm_sagres_played")))


def _tm_enforce_move_phase(db, game, user, gv: dict, data) -> None:
    """A player's move is made in the Action Phase (or the impulse of his own Headline
    Event, 10) and, by hand, in the Winter (18.5, _tm_enforce_winter_move); the Spring's
    deployment and Naval Escort have their own panels. The audit of 16 Dec 2026 moved
    units, for no CP, while the Headlines were still being chosen."""
    if not _tm_enforced(game, user) or gv.get("tm_winter_started_turn") == (game.current_turn or 1):
        return
    from ..games.tm import engagement as tm_eng
    player = tm_eng.mover_player(gv, data.picks or [])
    if player and not deck_engine.tm_cp_open_for(db, game, player):
        raise HTTPException(400, _tm_not_the_phase(db, game, player))


def _tm_all_at_sea(picks) -> bool:
    """Only squadrons, corsairs, naval leaders and Naos: what a Naval Move moves (16.1)."""
    from ..games.tm import moves as tm_moves
    return bool(picks) and all((p.get("item") or {}).get("kind") == "nao" or tm_moves.pick_cat(p) == "naval" for p in picks)


def _tm_enforce_winter_move(db, game, user, gv: dict, data) -> None:
    """18.5 by hand: once the Winter has begun a player's land units move only to go
    home, to the places the rule leaves them (games/tm/winter_home.py: a home key of
    their power, or the nearest fortified space it holds). The audit of 14 Dec 2026
    moved units from Agadir to Zaragoza, or out of the set-aside box, in the Winter.
    Naval units by hand go to the nearest port their power controls (18.7; the audit of
    16 Dec 2026 sailed a squadron from Corunna to Metz in the Winter). The moderator is
    not checked here."""
    turn = game.current_turn or 1
    if gv.get("tm_winter_started_turn") != turn or not _tm_enforced(game, user):
        return
    from ..games.tm import engagement as tm_eng, moves as tm_moves, winter_home as tm_wh
    picks = data.picks or []
    if _tm_all_at_sea(picks) and deck_engine.tm_winter_cp(db, game, tm_eng.mover_player(gv, picks)):
        return                                  # 18.1, the Algiers Regency: naval moves with its 6 CP (checked as such)
    lids = [p["item"]["id"] for p in picks if (p.get("item") or {}).get("kind") == "leader"]
    units = any(p.get("cls") for p in picks)
    if any(tm_moves.pick_cat(p) == "naval" and (p.get("item") or {}).get("kind") != "nao" for p in picks):
        from ..games.tm import naval as tm_naval, winter_fleet as tm_wf
        player = tm_eng.mover_player(gv, picks)
        st = (gv.get("tm_resources") or {}) if isinstance(gv.get("tm_resources"), dict) else {}
        if player and st.get("turn") == turn and (st.get("done") or {}).get(f"fleet:{player}"):
            raise HTTPException(400, "Your naval units are already in port for this Winter (18.7): ask the moderator for a correction")
        fleets = tm_wf._fleets(gv, turn, player) if player else []
        here = [x for x in fleets if x["space"] == data.from_]
        ok = {d for x in here for d in x["options"]}
        if not units:                           # a leader alone: only once no ship is left for him to go with (18.7, 8.1)
            alone = {x["id"] for x in tm_wf._leaders(gv, turn, player, fleets) if x["alone"]} if player else set()
            alone |= {l for l in lids if not here}
            ok = {d for m in tm_eng._ms(gv) if m.get("id") in lids and tm_naval.leader_power(m)
                  for d in tm_wf._home_ports(gv, turn, tm_naval.leader_power(m))} if set(lids) <= alone else set()
            if data.to not in ok:
                raise HTTPException(400, "In the Winter a naval leader goes with his ships, or, with none left there, to a home port of his power (18.7)")
        left = tm_naval.left_alone(gv, turn, data.from_, tm_naval.by_power(picks), lids)
        if left:
            raise HTTPException(400, tm_naval.alone_text(left[0]))
        if data.to not in ok:
            names = ", ".join(sorted(tm_moves.place_name(d) for d in ok)) or "none: they are eliminated (the panel does it)"
            raise HTTPException(400, f"In the Winter naval units go to the nearest port their power controls (18.7): {names}")
    if not any(tm_moves.pick_cat(p) != "naval" for p in picks) or not units and not lids:
        return
    player = tm_eng.mover_player(gv, picks)
    if not player:
        return
    from ..deck_engine import _tm_winter_event_open, tm_resources_items
    ev = _tm_winter_event_open(gv)
    if ev:
        raise HTTPException(400, ev)
    first = next((it for it in tm_resources_items(game) if it.get("player") == player
                  and it.get("kind") in ("plague", "disband") and not it.get("done")), None)
    if first:                                   # 18.5: Plague and militia before the units go home
        raise HTTPException(400, f"First: {first['label']}")
    st = (gv.get("tm_resources") or {}) if isinstance(gv.get("tm_resources"), dict) else {}
    if st.get("turn") == turn and (st.get("done") or {}).get(f"home:{player}"):
        raise HTTPException(400, "Your land units are already home for this Winter (18.5): ask the moderator for a correction")
    here = [x for x in tm_wh.stacks(gv, turn, player) if x["space"] == data.from_]
    if not units:                               # 18.5, 3: with units leaving the space, or to a controlled home key
        homes = [set(x["home"]) for x in tm_wh._leaders(gv, turn, player, []) if x["id"] in lids]
        ok = {d for x in here for d in x["nearest"] or []} | (set.intersection(*homes) if homes else set())
        if data.to not in ok:
            raise HTTPException(400, "In the Winter an army leader goes with land units that leave his space, or to a home key his power controls (18.5)")
        return
    if not here:
        raise HTTPException(400, f"In the Winter land units move only to go home (18.5): those in "
                                 f"{tm_moves.place_name(data.from_)} stay where they are")
    ok = {d for x in here for d in (x["nearest"] or []) + (x["home"] or [])}
    if data.to not in ok:
        names = ", ".join(sorted(tm_moves.place_name(d) for d in ok)) or "nowhere"
        raise HTTPException(400, f"In the Winter units from {tm_moves.place_name(data.from_)} go to a home key of their "
                                 f"power or the nearest fortified space it holds (18.5): {names}")


def _tm_charge_move(db, game, user, gv: dict, chk: Optional[dict], data) -> Optional[dict]:
    """PR 9b: the move's CP, from the impulse of its player; also when the move opens an
    interception, a battle or a naval combat (the audit: those moves cost nothing)."""
    from ..games.tm import engagement as tm_eng, moves as tm_moves
    from ..games.tm import naval as tm_naval
    what = _tm_move_action(chk, data.picks)
    player = tm_eng.mover_player(gv, data.picks)
    if what and player:
        naval = {}
        if what == "naval_move":           # 16.1: the whole navy moves on one Naval Move action
            naval = {"fleet": tm_naval.navy(gv, game.current_turn or 1, player, tm_eng.mover_powers(data.picks)),
                     "start": data.from_, "arrive": data.to}
        return deck_engine.tm_spend_cp(db, game, player, what, user.id, user.display_name, cp=chk["cost"], auto=True,
                                       morisco="morisco" in tm_eng.mover_powers(data.picks),
                                       resistance="beltranejos" in tm_eng.land_unit_powers(data.picks),
                                       guanche="guanche" in tm_eng.land_unit_powers(data.picks),
                                       note=f"{tm_moves.place_name(data.from_)} → {tm_moves.place_name(data.to)}", **naval)
    return None


def _tm_move_check(db, game, user, gv: dict, frm: str, to: str, picks: list) -> Optional[dict]:
    """PR 5 (castle/games/tm/movecheck.py): what a player's move on the main map
    breaks, in the Action Phase. None (nothing checked) for the moderator moving
    another player's pieces (by hand, G4) and outside the Action Phase."""
    from ..games.tm import engagement as tm_eng
    from ..games.tm import movecheck as tm_check
    from ..games.tm.engagement_db import impulses_of
    turn = game.current_turn or 1
    powers = tm_eng.mover_powers(picks or [])
    player = tm_eng.mover_player(gv, picks or [])
    if not player or not (tm_check.action_phase(gv, turn) or deck_engine.tm_winter_cp(db, game, player)):
        return None
    if not _plays_or_acts(db, game, user, player):
        return None
    try:
        chk = tm_check.check(gv, turn, frm, to, picks, impulse=impulses_of(db, game, player))
        if chk and chk.get("cost"):
            what = _tm_move_action(chk, picks)
            chk.update(action=what, cost=_tm_map_cp(game, player, what, chk["cost"]))
        return chk
    except Exception:            # noqa: BLE001 - a check must never stop a move
        import logging
        logging.getLogger(__name__).exception("TM move check failed")
        return None


def _tm_record_warnings(db, game, user, warnings: list, what: str, frm: str, to: str) -> None:
    """Each warning also in the game's Problems list (castle/client_events.py),
    where the moderator and the admin can count them (G3)."""
    if not warnings:
        return
    from .. import client_events
    from ..games.tm import moves as tm_moves
    for w in warnings:
        client_events.record(db, "rule_warning", f"{what}: {w}", user_id=user.id, game_id=game.id,
                             detail={"from": tm_moves.place_name(frm), "to": tm_moves.place_name(to),
                                     "turn": game.current_turn or 1})


def _tm_no_move_now(db, game, user, gv: dict, player: Optional[str], picks: list) -> Optional[str]:
    """Why a player held to the rules may not move these pieces now, wherever they go, or None: the
    refusals of tm_move that do not look at the destination (audit 4, CORG-7 and CORG-8)."""
    from ..games.tm import naval as tm_naval, open_questions as tm_oq
    turn = game.current_turn or 1
    if not player or not _tm_enforced(game, user) or tm_naval.gathering(gv, picks) \
            or (gv.get("tm_winter_started_turn") == turn and not deck_engine.tm_winter_cp(db, game, player)):
        return None                                     # the Winter's moves by hand have their own (18.5, 18.7)
    if (deck_engine.tm_gate(gv, turn) or {}).get("next") == player and deck_engine.tm_moment_problem(gv, turn):
        return deck_engine.tm_moment_problem(gv, turn)
    q = tm_oq.first(gv, turn)
    if q and q["key"] == tm_oq.EVENT and player in q["who"]:
        return f"{q['text']}: answer it in Now; a move that it gives is chosen there, or on the map step by step"
    return tm_oq.problem(gv, turn) or (None if deck_engine.tm_cp_open_for(db, game, player) else _tm_not_the_phase(db, game, player))


def _tm_targets_said(db, game, user, player: str, picks: list, out: list, fare) -> dict:
    """The answer of move-targets: outside a player's own impulse each place that costs CP says why he has
    none to spend (11.0), and "why" says it for all of them. fare: what a Naval Move there takes."""
    from ..games.tm import engagement as tm_eng, impulses as tm_imp
    st, turn = (game.game_variables or {}).get("tm_impulse"), game.current_turn or 1
    imp = tm_imp.impulse_of(st, turn) or {}
    if _tm_enforced(game, user) and (imp.get("player") != player or imp.get("done")):
        for t in out:
            if t.get("cost") and not t.get("why"):
                action = _tm_move_action({"cost": t["cost"], "action": "naval_transport" if t.get("transport") else None}, picks)
                try:
                    _tm_require_cp(db, game, user, player, action,
                                   **(fare(t) if action == "naval_move" else {"cp": t["cost"], "units": tm_eng.land_unit_powers(picks)}))
                except HTTPException as e:
                    t["why"] = e.detail
                    t["none"] = True
        if out and all(t.pop("none", False) for t in out):
            return {"targets": [], "why": out[0]["why"]}
        for t in out:
            t.pop("none", None)
    return {"targets": out}


@router.get("/games/{game_id}/tm/move-targets")
def tm_move_targets(
    game_id: int, from_: str = Query(..., alias="from"), picks: str = Query(...),
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Where the chosen pieces may go from one place, for the map to light up
    (games/tm/movecheck.targets): read only, the move itself is checked again."""
    import json as _json
    from ..games.tm import engagement as tm_eng
    from ..games.tm import movecheck as tm_check
    from ..games.tm.engagement_db import impulses_of
    game = _tm_participant(db, game_id, current_user)
    gv = game.game_variables or {}
    try:
        pk = _json.loads(picks)
        check_picks(pk)
    except Exception:  # noqa: BLE001
        raise HTTPException(422, "picks: a JSON list of the pieces chosen")
    _tm_own_pieces(game, current_user, gv, pk)
    player = tm_eng.mover_player(gv, pk)
    turn = game.current_turn or 1
    naos = [p["item"]["id"] for p in pk if (p.get("item") or {}).get("kind") == "nao"]
    if naos and len(naos) == len(pk):                      # 16.1: the Exploration Map
        from ..games.tm import exploration as tm_exp, impulses as tm_im, moves as tm_mv
        who = tm_exp.controller(gv, naos[0])
        why = _tm_no_move_now(db, game, current_user, gv, who, pk)
        if why:
            return {"targets": [], "why": why}
        if not who or not deck_engine.tm_cp_open_for(db, game, who):
            return {"targets": []}
        out = []
        for z in tm_exp.reaches(from_):
            fare = _tm_nao_fare(game, who, naos, from_, z)
            try:
                fare["cp"] = tm_im.cp_now(gv.get("tm_impulse"), turn, who, "naval_move", **fare)
            except ValueError:
                pass
            out.append({"to": z, "cost": fare["cp"], "why": tm_mv.problem(gv, from_, z, pk, turn)
                        or _tm_nao_limit(db, game, who, from_, z, naos)})
        return _tm_targets_said(db, game, current_user, who, pk, out, lambda t: _tm_nao_fare(game, who, naos, from_, t["to"]))
    why = _tm_no_move_now(db, game, current_user, gv, player, pk)
    if why:
        return {"targets": [], "why": why}
    if not player or not (tm_check.action_phase(gv, turn) or (
            deck_engine.tm_winter_cp(db, game, player) and tm_eng.mover_powers(pk) and _tm_all_at_sea(pk))):
        return {"targets": []}
    gv = game.game_variables or {}
    out = tm_check.targets(gv, turn, from_, pk, impulse=impulses_of(db, game, player))
    from ..games.tm import impulses as tm_imp, moves as tm_moves, naval as tm_naval
    st = gv.get("tm_impulse")
    from ..games.tm import odds as tm_odds
    for t in out:                 # the odds of the fight it would start (the owner, 26 Dec 2026)
        if (t.get("fight") or {}).get("kind") in ("battle", "naval"):
            t["fight"]["odds"] = tm_odds.move(gv, turn, from_, t["to"], pk)
    for t in out:                 # 11.0: with a resource's CP, 1 more for an action its card paid for
        if t.get("cost"):
            t["cost"] = _tm_map_cp(game, player, _tm_move_action(
                {"cost": t["cost"], "action": "naval_transport" if t.get("transport") else None}, pk), t["cost"])
    if not _tm_all_at_sea(pk) and _tm_enforced(game, current_user) and deck_engine.tm_cp_open_for(db, game, player):
        for t in out:             # 11.0: what this card's CP cannot pay for is not lit up (audit 3, PAGEA-10)
            if not t.get("why") and t.get("cost"):
                action = _tm_move_action({"cost": t["cost"], "action": "naval_transport" if t.get("transport") else None}, pk)
                t["why"] = _tm_units_refusal(game, player, action, t["cost"], tm_eng.land_unit_powers(pk))
        out = [t for t in out if not (t.get("why") and t.get("transport"))]
    if pk and tm_moves.pick_cat(pk[0]) == "naval" and (tm_imp.impulse_of(st, turn) or {}).get("player") == player:
        # what the move really costs now: nothing with a free naval move of an event (Overseas
        # Kingdom) or for a ship joining the Naval Move just taken; the map compared the base
        # 1 CP with the CP left and refused it (a Portuguese player, 22 Dec 2026)
        fleet = tm_naval.navy(gv, turn, player, tm_eng.mover_powers(pk))
        waits = tm_naval.gathering(gv, pk)           # another stack of the Naval Move that waits for them
        for t in out:
            if t.get("cost") and waits:
                t["cost"] = 0
            elif t.get("cost"):
                try:
                    t["cost"] = tm_imp.cp_now(st, turn, player, "naval_move", t["cost"], fleet=fleet, start=from_)
                except ValueError:
                    pass
    return _tm_targets_said(db, game, current_user, player, pk, out, lambda t: {
        "cp": t["cost"], "fleet": tm_naval.navy(gv, turn, player, tm_eng.mover_powers(pk)), "start": from_})


@router.post("/games/{game_id}/tm/move")
def tm_move(
    game_id: int, data: _TmMoveIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Move pieces on the TM map (castle/games/tm/moves.py): what the page's
    finishMove did, on the server. Refused with the page's own reasons."""
    return _tm_move_impl(game_id, data, db, current_user)


def _tm_move_impl(game_id: int, data: _TmMoveIn, db: Session, current_user, plague_done: bool = False):
    from ..games.tm import moves as tm_moves
    from ..games.tm import engagement as _te
    game = _tm_participant(db, game_id, current_user)
    gv = game.game_variables or {}
    _tm_moment_guard(db, game, current_user, _te.mover_player(gv, data.picks or []) if data.picks else None)
    if not (gv.get("tm_board") and isinstance(gv.get("tm_markers"), list)):
        raise HTTPException(400, "The map is not in use in this game")
    from ..games.tm import engagement as tm_eng
    from ..games.tm.engagement_db import DbPort as _EngPort
    from ..games.tm import impulses as tm_imp, naval as tm_naval
    if tm_naval.gathering(gv, data.picks):
        return _tm_naval_stack(db, game, current_user, gv, data, plague_done)
    from ..games.tm import open_questions as tm_oq
    turn = game.current_turn or 1
    if not _tm_enforced(game, current_user):          # the moderator too waits for a sequence or a move under way
        skip = [k for k, _fn in tm_oq.ORDER if k not in (tm_oq.ENGAGEMENT, tm_oq.PLAGUE)]
    elif gv.get("tm_winter_started_turn") == turn and not deck_engine._tm_algiers_open(gv):
        skip = (tm_oq.EVENT,)                         # 18: its own order (_tm_enforce_winter_move)
    else:
        skip = ()
    q = tm_oq.first(gv, turn, skip)
    if q:
        raise HTTPException(409, q["text"])
    _tm_own_pieces(game, current_user, gv, data.picks)
    if _tm_enforced(game, current_user) and data.to == "turn_track" and len(data.picks) == 1 \
            and (data.picks[0].get("item") or {}).get("kind") == "nao":
        return _tm_nao_withdraw(db, game, current_user, gv, data)
    chk = _tm_move_check(db, game, current_user, gv, data.from_, data.to, data.picks)
    if not plague_done:
        _tm_enforce_box_move(db, game, current_user, data)
        _tm_enforce_move_phase(db, game, current_user, gv, data)
        _tm_enforce_move(db, game, current_user, gv, chk, data)
        _tm_enforce_winter_move(db, game, current_user, gv, data)
    from ..games.tm import plague as tm_plague
    if not plague_done and chk is not None and tm_plague.here(gv, data.from_) \
            and (tm_plague.units_of(data.picks) or tm_plague.leaders_of(data.picks)):
        why = tm_moves.problem(gv, data.from_, data.to, data.picks, game.current_turn or 1)
        if why:                           # refused before the dice, not after them
            raise HTTPException(400, why)
        left, waits = _tm_plague_leave(db, game, current_user, gv, data)
        if waits:
            db.commit()
            return waits
        return _tm_plague_move_on(db, game, current_user, gv, chk, data, left)
    voyage = _tm_nao_voyage(db, game, current_user, gv, data)
    if voyage is not None:
        if voyage.get("engagement"):                      # Torrential Rains? before any roll (16.1 step 3)
            db.commit()
            from ..games.tm.windows import public as _public
            return {"engagement": _public(voyage["engagement"]), "text": None}
        if not voyage["picks"]:
            _tm_nao_cargo(db, game, current_user, voyage)
            deck_engine.tm_open_action_moment(db, game)
            db.commit()
            return {"text": None, "voyage": voyage["report"]}
        data = data.model_copy(update={"picks": voyage["picks"]})
        gv = game.game_variables or {}
    answered = tm_naval.needs_sequence(gv, game.current_turn or 1, data.from_, data.to, data.picks)
    if answered \
            or (chk is not None and tm_naval.may_sequence(gv, game.current_turn or 1, data.from_, data.to, data.picks)
                and _tm_rains_wanted(db, game, gv, data.from_, data.to, data.picks)):
        # 16.1: a naval move the enemy may answer (interception, avoid battle, naval combat)
        if tm_moves.problem(gv, data.from_, data.to, data.picks, game.current_turn or 1):
            chk = None
        try:
            st = tm_naval.start(_EngPort(db, game, current_user.id, current_user.display_name), data.from_, data.to, data.picks,
                                by=current_user.display_name, warnings=(chk or {}).get("warnings") if chk else None,
                                gather=answered and chk is not None)
        except tm_eng.Refused as e:
            raise HTTPException(400, str(e))
        _tm_charge_move(db, game, current_user, gv, chk, data)       # the move's CP, battle or not (11.1)
        if answered and chk is not None and st.get("step") != "n_gather":
            # 16.1: its interceptions and combats are under way: no more ships join this Naval Move
            now = game.game_variables or {}
            deck_engine._tm_save_gv(db, game, dict(now, tm_impulse=tm_imp.close_naval_move(
                now.get("tm_impulse"), game.current_turn or 1, tm_eng.mover_player(gv, data.picks))))
        _tm_record_warnings(db, game, current_user, (chk or {}).get("warnings") or [], "Move", data.from_, data.to)
        deck_engine.tm_open_action_moment(db, game)      # a moment for the any-moment cards (14 Dec 2026)
        db.commit()
        from ..games.tm.windows import public as _public
        return {"engagement": _public(st), "text": None}
    transport = _tm_move_action(chk, data.picks) == "naval_transport"
    # 13.1 step 4: Torrential Rains may answer any Move action, into the enemy or not (the
    # owner's ruling of 14 Dec 2026); each player says when it pauses for him (windows.py)
    sp_def = deck_engine._tm_board_def()["spaces"]
    land_move = chk is not None and data.from_ in sp_def and data.to in sp_def \
        and any(tm_moves.pick_cat(p) == "land" for p in data.picks)
    if tm_eng.needs_sequence(gv, game.current_turn or 1, data.from_, data.to, data.picks, transport=transport) \
            or ((transport or land_move) and tm_eng.enabled(gv) and _tm_rains_wanted(db, game, gv, data.from_, data.to, data.picks)):
        # 13.1: the enemy may answer this move (interception, avoid battle...); 16.3 step 3: a naval
        # transport into the enemy lands as a move
        if tm_moves.problem(gv, data.from_, data.to, data.picks, game.current_turn or 1):
            chk = None                   # refused below, warned of nothing
        try:
            st = tm_eng.start(_EngPort(db, game, current_user.id, current_user.display_name), data.from_, data.to, data.picks,
                              by=current_user.display_name, warnings=(chk or {}).get("warnings") if chk else None,
                              cost=(chk or {}).get("cost"), transport=transport)
        except tm_eng.Refused as e:
            raise HTTPException(400, str(e))
        _tm_charge_move(db, game, current_user, gv, chk, data)       # the move's CP, battle or not (11.1)
        _tm_record_warnings(db, game, current_user, (chk or {}).get("warnings") or [], "Move", data.from_, data.to)
        deck_engine.tm_open_action_moment(db, game)      # a moment for the any-moment cards (14 Dec 2026)
        db.commit()
        from ..games.tm.windows import public as _public
        return {"engagement": _public(st), "text": None}
    try:
        new_gv, res = tm_moves.apply(gv, data.from_, data.to, data.picks, game.current_turn or 1)
    except tm_moves.MoveError as e:
        raise HTTPException(400, str(e))
    if not res["text"]:
        return res                       # nothing moved
    from ..games.tm import sieges as tm_sieges
    from ..games.tm.engagement_db import impulses_of
    turn = game.current_turn or 1
    powers = tm_eng.mover_powers(data.picks)
    player = tm_eng.mover_player(gv, data.picks)
    held = tm_sieges.sieges(gv).get(data.from_)
    if chk is None and held and any(q in tm_sieges.inside_powers(gv, data.from_, held["powers"]) for q in powers) \
            and any(tm_moves.pick_cat(p) == "land" for p in data.picks):
        res["warning"] = "units under siege may not move until the siege is broken (15)"
    if chk:
        if chk["warnings"]:
            res["warnings"] = chk["warnings"]
        if chk["notes"]:
            res["notes"] = chk["notes"]
        if chk["cost"]:
            res["cost"] = chk["cost"]
    land = [p for p in data.picks if tm_moves.pick_cat(p) == "land"]
    if land and player and not tm_sieges.siege_of(new_gv, data.to, player) and tm_sieges.besiegeable(new_gv, turn, data.to, tm_eng.war_powers(land)) \
            and not tm_eng.defenders_in(new_gv, data.to, tm_eng.war_powers(land)) and any(p.get("cls") for p in land):
        # an empty fortified space of the enemy: under siege from now (15.1)
        new_gv = tm_sieges.record(new_gv, data.to, player, powers, None, [], turn, impulses_of(db, game, player))
        res["siege"] = True
    new_gv = tm_eng.note_wet(new_gv, turn, data.to, data.picks, player)      # TM-059: one space in the rains
    if tm_eng.guanches(powers):
        new_gv = tm_eng.guanche_clear(new_gv, data.to)       # 21.8: the control marker of an empty space goes
    deck_engine._tm_save_gv(db, game, new_gv)
    spent = _tm_charge_move(db, game, current_user, gv, chk, data)
    if spent and spent.get("joins"):
        res["cost"] = 0
        res["notes"] = list(res.get("notes") or []) + ["part of the Naval Move action already taken (16.1)"]
    deck_engine._log(db, game.id, turn, current_user.id, current_user.display_name, "tm_move", res)
    _tm_record_warnings(db, game, current_user, (res.get("warnings") or []) + ([res["warning"]] if res.get("warning") else []),
                        "Move", data.from_, data.to)
    if voyage is not None:
        _tm_nao_cargo(db, game, current_user, voyage)
    if res.get("siege"):
        deck_engine._log(db, game.id, turn, current_user.id, current_user.display_name, "tm_siege_start",
                         {"place": tm_moves.place_name(data.to), "besieger": player, "inside": 0})
    deck_engine.tm_open_action_moment(db, game)      # a moment for the any-moment cards (14 Dec 2026)
    db.commit()
    return res


def _tm_plague_leave(db, game, user, gv: dict, data) -> tuple:
    """13.1: a die for each unit that leaves a Plague space (1-3 eliminated, the player chooses which)
    and each leader (1-2: Turn Track). (the picks that still move, the answer when the move waits)."""
    from ..games.tm import engagement as tm_eng, moves as tm_moves, plague as tm_plague
    rng = deck_engine.rng_for(db, game)
    r = tm_plague.roll(data.picks, lambda why: rng.die(why=why))
    turn = game.current_turn or 1
    mover = tm_eng.mover_player(gv, data.picks)
    deck_engine._log(db, game.id, turn, user.id, user.display_name, "tm_plague_leave",
                     dict(r, place=tm_moves.place_name(data.from_), player=mover))
    losses = tm_plague.auto_losses(data.picks, r["hits"])
    if losses is None:
        pend = {"from": data.from_, "to": data.to, "picks": data.picks, "hits": r["hits"],
                "leaders_out": r["leaders_out"], "player": mover, "turn": turn, **tm_eng.dear_losses(gv, data.from_, data.picks, r["hits"])}
        deck_engine._tm_save_gv(db, game, dict(gv, tm_plague=pend))
        return None, {"plague": pend, "text": None}
    gv2, left, extra = tm_plague.apply(gv, data.from_, data.picks, losses, r["leaders_out"])
    deck_engine._tm_save_gv(db, game, gv2)
    if losses or r["leaders_out"]:
        deck_engine._log(db, game.id, turn, user.id, user.display_name, "tm_plague_losses",
                         {"place": tm_moves.place_name(data.from_), "player": mover,
                          "lost": tm_eng.describe(gv, data.from_, losses) if losses else None,
                          "leaders": r["leaders_out"], "auto": True, "extra": tm_eng.short_note(extra)})
    return left if tm_plague.units_of(left) or tm_plague.leaders_of(left) else [], None


def _tm_plague_move_on(db, game, user, gv: dict, chk: Optional[dict], whole, left: list) -> dict:
    """The dice and the losses of a move out of a Plague space are done (13.1): the others go on. If they no
    longer can (the counters, 5.3; a leader alone; the map has changed) the losses stand and they stay where
    they are: an answer refused whole would leave the question open for ever, or throw the same dice again.
    gv, chk, whole: before the losses, the move as it was made: its CP were spent (13.1 step 3)."""
    from ..games.tm import engagement as tm_eng, moves as tm_moves, naval as tm_naval, plague as tm_plague
    stack = tm_naval.gathering(gv, whole.picks)       # one more of a Naval Move already paid (16.1)
    if not tm_plague.units_of(left) and (stack or not tm_plague.leaders_of(left)):
        _tm_charge_move(db, game, user, gv, chk, whole)
        deck_engine.tm_open_action_moment(db, game)
        db.commit()
        return {"text": "nobody left to move: lost to the Plague"}
    left = tm_eng.movable(game.game_variables or {}, whole.from_, whole.to, left)
    sp = db.begin_nested()
    try:
        if not left:
            raise HTTPException(400, "The counters left cannot show a part of that stack on its own (5.3)")
        return _tm_move_impl(game.id, whole.model_copy(update={"picks": left}), db, user, plague_done=True)
    except HTTPException as e:
        if e.status_code != 400:
            raise
        sp.rollback()
        if chk is not None and not chk.get("hard"):
            _tm_charge_move(db, game, user, gv, chk, whole)
        deck_engine._log(db, game.id, game.current_turn or 1, user.id, user.display_name, "tm_plague_move_void",
                         {"player": tm_eng.mover_player(gv, whole.picks), "from": tm_moves.place_name(whole.from_), "to": tm_moves.place_name(whole.to),
                          "why": str(e.detail)})
        db.commit()
        return {"text": None, "why": str(e.detail)}


def _tm_naval_stack(db, game, user, gv: dict, data, plague_done: bool = False) -> dict:
    """Another stack of the Naval Move that waits for them (16.1 step 2: "all moves are considered
    simultaneous"): kept with the others at no further CP; it sails when the player has it resolved."""
    from ..games.tm import engagement as tm_eng, naval as tm_naval, plague as tm_plague
    from ..games.tm.engagement_db import DbPort as _EngPort
    from ..games.tm.windows import public as _public
    from ..games.tm import open_questions as tm_oq
    q = tm_oq.first(gv, game.current_turn or 1, skip=(tm_oq.ENGAGEMENT,) if _tm_enforced(game, user) else
                    [k for k, _fn in tm_oq.ORDER if k != tm_oq.PLAGUE])
    if q:
        raise HTTPException(409, q["text"])
    _tm_own_pieces(game, user, gv, data.picks)
    _tm_enforce_box_move(db, game, user, data)
    picks = data.picks
    try:
        chk = _tm_move_check(db, game, user, tm_naval.unmoved(gv, tm_eng.state(gv)), data.from_, data.to, data.picks)
        if chk and chk.get("hard") and _tm_enforced(game, user):
            raise HTTPException(400, "; ".join(chk["hard"]))
        port = _EngPort(db, game, user.id, user.display_name)
        if not plague_done and chk is not None and tm_plague.here(gv, data.from_):
            tm_naval.check_stack(port, data.from_, data.to, picks)
            picks, waits = _tm_plague_leave(db, game, user, gv, data)
            if waits or not tm_plague.units_of(picks):          # its naval leader does not sail alone (16.1)
                db.commit()
                return waits or {"engagement": _public(tm_eng.state(game.game_variables or {})),
                                 "text": "nobody left to move: lost to the Plague"}
            picks = tm_eng.movable(game.game_variables or {}, data.from_, data.to, picks) or picks
        st = tm_naval.add_stack(port, data.from_, data.to, picks, warnings=(chk or {}).get("warnings"))
    except tm_eng.Refused as e:
        raise HTTPException(400, str(e))
    _tm_record_warnings(db, game, user, (chk or {}).get("warnings") or [], "Move", data.from_, data.to)
    db.commit()
    return {"engagement": _public(st), "text": None}


class _TmEngageIn(BaseModel):
    action: str
    data: PanelAnswer = {}
    q: Optional[str] = None           # which question it answers (windows.question); none: whatever is asked


def _tm_held_card(game) -> None:
    """A card played waits for a possible Witchcraft: nothing else goes on meanwhile."""
    if (game.game_variables or {}).get("pending_witchcraft"):
        raise HTTPException(400, "Paused for a possible response card: no actions until it is resolved")


@router.post("/games/{game_id}/tm/engagement")
def tm_engagement(
    game_id: int, body: _TmEngageIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Answer the move into the enemy being resolved (castle/games/tm/engagement.py):
    pass or play a card in a window, intercept, avoid battle, withdraw...
    The moderator may answer for the player named in ``faction`` and may close it."""
    from ..games.tm import engagement as tm_eng
    from ..games.tm.engagement_db import Paused
    from ..games.tm.windows import public as _public, question
    game = _tm_participant(db, game_id, current_user)
    mod = any(
        p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    owned = [p.faction for p in game.players if p.user_id == current_user.id and p.status == "confirmed"]
    player = (faction or "").strip().lower() or None
    if body.action not in ("close", "resume"):         # resume: a sequence stopped on a garrison nobody plays
        st = tm_eng.state(game.game_variables or {}) or {}
        from ..games.tm.open_questions import ENGAGEMENT
        _tm_first_answer(game, current_user, ENGAGEMENT)
        if body.q and body.q != question(st):
            # sent twice, or late: the sequence asks something else by now
            raise HTTPException(409, "That question has been answered already: look at what is asked now")
        if not player:
            mine = [f for f in (st.get("waiting") or []) if f in owned]
            player = mine[0] if mine else None
        if not player or (player not in owned and not mod):
            raise HTTPException(403, "You do not answer for that power")
    try:
        st = deck_engine.tm_play_window_card(db, game, {"call": "engagement", "player": player, "action": body.action,
                                                        "data": body.data or {}, "mod": mod},
                                             current_user.id, current_user.display_name)
    except Paused:                                      # the card played waits for a possible Witchcraft
        db.commit()
        return {"engagement": _public(tm_eng.state(game.game_variables or {})), "paused": True}
    except tm_eng.Refused as e:
        raise HTTPException(400, str(e))
    if body.action == "on" and st.get("step") == "done" and (body.data or {}).get("to"):
        # 13.4: "continue movement into an adjacent space": the move, with its CP, checks and answers;
        # refused, nothing is kept and the formation still has to choose
        onward = _TmMoveIn(**{"from": st["to"], "to": body.data["to"], "picks": st["picks"]})
        try:
            return _tm_move_impl(game_id, onward, db, current_user)
        except HTTPException:
            db.rollback()
            raise
    deck_engine.tm_open_action_moment(db, game)      # a moment for the any-moment cards (14 Dec 2026)
    deck_engine.tm_run_pass_plans(db, game)          # a pass decided ahead waited for this answer
    db.commit()
    return {"engagement": _public(st)}


@router.get("/games/{game_id}/tm/engagement/mine")
def tm_engagement_mine(
    game_id: int, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Is this player asked in the card window now open? (Private: the public
    state does not say who a window waits for.) The moderator sees who is."""
    from ..games.tm import engagement as tm_eng
    from ..games.tm import windows as W
    game = _tm_participant(db, game_id, current_user)
    st = tm_eng.state(game.game_variables or {}) or {}
    mod = any(
        p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    owned = [p.faction for p in game.players if p.user_id == current_user.id and p.status == "confirmed"]
    f = (faction or "").strip().lower() or None
    if f and f not in owned and not mod:
        raise HTTPException(403, "Not your power")
    waiting = st.get("waiting") or []
    eligible = (st.get("pending") or {}).get("eligible") or []
    may = bool(f and W.is_window(st) and f not in waiting and f in eligible)
    held: List[str] = []
    if f and W.is_window(st) and (may or f in waiting):
        # only the cards of this window he holds and that are in play this turn (22 Dec 2026: the
        # panel offered every card of the window, Mercenary Militias on Turn 1 included)
        from ..games.tm.engagement_db import DbPort as _EngPort
        port = _EngPort(db, game, current_user.id, current_user.display_name)
        turn = game.current_turn or 1
        held = [c for c in W.may_answer(st, f) if turn >= W.ENTERS.get(c, 1) and port.holds(f, c)]
        may = may and bool(held)
    out = {"window": W.is_window(st), "asked": bool(f and f in waiting),
           # not asked, but may still play a card he holds into the open window (14 Dec 2026)
           "may_play": may, "cards": held}
    if mod:
        out["waiting"] = waiting
    # what a card of the window may be played on, for its form (public: it is on the map)
    who = f if f and (may or f in waiting) else (waiting[0] if mod and waiting else None)
    if who and st.get("step") == "n_board":
        from ..games.tm.naval import board_options
        out["board"] = board_options(game.game_variables or {}, st, who)
    if who and st.get("step") in ("b_resp", "a_resp"):
        from ..games.tm.events import nobles_options
        out["nobles"] = nobles_options(game.game_variables or {}, st["to"] if st.get("foreign_war") else None)
        if st["step"] == "b_resp":
            from ..games.tm.battle import switch_dear
            out["switch_dear"] = switch_dear(game.game_variables or {}, st, who)
    return out


@router.get("/games/{game_id}/tm/odds")
def tm_fight_odds(
    game_id: int, space: Optional[str] = Query(None), picks: Optional[str] = Query(None),
    dismount: Optional[str] = Query(None), card: Optional[str] = Query(None), faction: Optional[str] = Query(None),
    from_: Optional[str] = Query(None, alias="from"), to: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """The odds of a fight, exact and from what is on the map only, with every way it can end up
    (games/tm/odds.py): nothing is rolled, written or logged. Without space, those of the fight being
    resolved, for whoever may open the game; with space and picks, those of the player's own assault before
    it begins; with from, to and picks, those of the fight a move of theirs would start; with the space of a
    foreign war alone, those of its next battle (20.9)."""
    import json as _json
    from ..games.tm import assault as tm_assault_rules
    from ..games.tm import engagement as tm_eng
    from ..games.tm import foreign_war as tm_fw
    from ..games.tm import odds as tm_odds
    if space is None and to is None:
        game = _game_or_404(db, game_id)
        if game.game_type_code != "tm":
            raise HTTPException(400, "TM only")
        return {"odds": tm_odds.now(game.game_variables or {})}
    game = _tm_participant(db, game_id, current_user)
    gv = game.game_variables or {}
    try:
        pk, dis = _json.loads(picks or "[]"), _json.loads(dismount or "{}")
        check_picks(pk)
        dis = {str(k): int(v or 0) for k, v in dis.items()}
    except Exception:  # noqa: BLE001
        raise HTTPException(422, "picks: a JSON list of the pieces chosen")
    if to is not None:
        _tm_own_pieces(game, current_user, gv, pk)
        return {"odds": tm_odds.move(gv, game.current_turn or 1, from_ or "", to, pk, ends=True) if pk else []}
    if space in tm_fw.WARS and not pk:
        return {"odds": tm_odds.foreign_war(gv, game.current_turn or 1, space, tm_eng.player_of(tm_fw.WARS[space]["power"]))}
    card = card if card in tm_assault_rules.IMMEDIATE else None
    if card and pk:                              # the formation its besieger chooses
        pass
    elif card:                                   # with none chosen, every besieging unit there, as many as one formation has
        from ..games.tm import sieges as tm_sieges
        siege = tm_sieges.siege_of(gv, space, (faction or "").strip().lower()) or tm_sieges.sieges(gv).get(space)
        pk = tm_eng.picks_of(gv, space, siege["powers"]) if siege else []
    else:
        _tm_own_pieces(game, current_user, gv, pk)
    from ..games.tm import spring as tm_sp
    units, leaders = tm_eng.picked(gv, space, pk)
    amounts = {p["cls"]: int(p.get("n") or 0) for p in pk if p.get("cls")}
    size = {"limit": tm_sp.formation_limit(leaders, units, gv)[0], "fit": tm_sp.within_limit(gv, amounts, leaders)}      # 5.1
    if card and not picks:
        pk = [dict(p, n=size["fit"].get(p["cls"], 0)) if p.get("cls") else p for p in pk]
        pk = [p for p in pk if p.get("item") or p["n"]]
    try:
        return {"odds": tm_odds.assault_plan(gv, game.current_turn or 1, space, pk, dis, card), "size": size}
    except (tm_eng.Refused, ValueError):
        return {"odds": [], "size": size}                      # what the assault itself will refuse, and say why


class _TmHolyWarIn(BaseModel):
    own: str
    theirs: str


@router.get("/games/{game_id}/tm/holy-war")
def tm_holy_war_get(game_id: int, db: Session = Depends(get_db),
                    current_user: his_models.User = Depends(get_castle_user)):
    """TM-079 Holy War: the trade the Muslim may make now (games/tm/holy_war.py), or none."""
    from ..games.tm import holy_war as HW
    game = _tm_participant(db, game_id, current_user)
    return {"offer": HW.offer(game.game_variables or {}, game.current_turn or 1)}


@router.post("/games/{game_id}/tm/holy-war")
def tm_holy_war_post(game_id: int, body: _TmHolyWarIn, db: Session = Depends(get_db),
                     current_user: his_models.User = Depends(get_castle_user)):
    """TM-079 Holy War: one Muslim unit for one opposing unit of the same type, in the
    impulse's field battle or assault, before or after the combat. The Muslim player
    (or the moderator)."""
    from ..games.tm import holy_war as HW
    from ..games.tm import engagement as tm_eng
    game = _tm_participant(db, game_id, current_user)
    mod = any(
        p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    if not mod and not any(p.user_id == current_user.id and p.faction == "muslim" and p.status == "confirmed" for p in game.players):
        raise HTTPException(403, "The Muslim player makes the Holy War trade")
    from ..games.tm.open_questions import ENGAGEMENT
    _tm_first_answer(game, current_user, ENGAGEMENT)
    gv = copy.deepcopy(dict(game.game_variables or {}))
    turn = game.current_turn or 1
    try:
        rep = HW.trade(gv, turn, body.own, body.theirs)
    except tm_eng.Refused as e:
        raise HTTPException(400, str(e))
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    deck_engine._log(db, game.id, turn, current_user.id, current_user.display_name, "tm_holy_war_trade", rep)
    if tm_eng.state(gv) and not gv["tm_engagement"].get("waiting"):        # it was the question asked: the combat goes on
        from ..games.tm.engagement_db import DbPort as _EngPort
        tm_eng._advance(_EngPort(db, game, current_user.id, current_user.display_name))
        deck_engine.tm_open_action_moment(db, game)
    db.commit()
    return {"ok": True, **rep}


class _TmWindowCfgIn(BaseModel):
    settings: dict = {}
    conditions: Optional[dict] = None     # {group: [rule, ...]} (windows.clean_rule); None leaves them as they are
    combat: Optional[dict] = None         # {mode, when}: Combat cards management; None leaves it as it is


def _tm_window_cfg_out(db, game, gv: dict, faction: str, user) -> dict:
    from ..games.tm import windows as W
    from ..games.tm.engagement_db import DbPort as _EngPort
    names = {i.card.card_natural_id: i.card.name for i in _EngPort(db, game, None, None)._hand(faction) if i.card is not None}
    alerts = [dict(a, names=[names.get(c, c) for c in a["cards"]]) for a in W.alerts(gv, faction, list(names))]
    # the immediate-assault cards held (assault.IMMEDIATE and Treachery!): the page shows the
    # "Card: immediate assault" button only to their holder
    now = not _tm_enforced(game, user) or deck_engine.tm_response_phase_problem(db, game) is None        # 6.1
    held = [c for c in ("TM-052", "TM-055", "TM-095") if c in names and (now or c == "TM-095")]
    turn = game.current_turn or 1
    from_turn = {nid: (t or 1) for nid, t in db.query(castle_models.CastleCard.card_natural_id,
                                                      castle_models.CastleCard.available_from_turn)
                 .filter(castle_models.CastleCard.game_type_code == "tm")}
    g = deck_engine.tm_gate(gv, turn)
    gate = None
    if g and faction in (g.get("waiting") or []):
        playable = deck_engine.tm_gate_playable(db, game, gv, g["next"])
        steps = W.ANY_MOMENT_STEPS if g.get("kind") == "action" else W.GATE_STEPS
        cards = [c for step in steps for c in W.WINDOWS[step][1]]
        fit = [c for c in dict.fromkeys(cards) if c in names and playable(faction, c)]
        gate = {"next": g["next"], "kind": g.get("kind") or "impulse", "cards": [{"nid": c, "name": names[c]} for c in fit]}
    cmode, cwhen = W.combat_entry(gv, faction)
    cnames = {i.card_natural_id: i.name for i in db.query(castle_models.CastleCard)
              .filter(castle_models.CastleCard.game_type_code == "tm", castle_models.CastleCard.card_natural_id.in_(W.COMBAT))}
    combat = {"mode": cmode, "when": cwhen, "label": W.COMBAT_LABEL, "parts": list(W.COMBAT_PARTS),
              "cards": [{"nid": c, "name": cnames.get(c, c)} for c in W.COMBAT
                        if not (c == "TM-045" and faction == "muslim")],
              "held": [c for c in W.COMBAT if c in names]}
    return {"settings": W.config(gv, faction), "conditions": W.conditions(gv, faction), "combat": combat,
            "alerts": alerts, "assault_cards": held,
            "pass_plan": (gv.get("tm_pass_plan") or {}).get(faction),    # a pass decided ahead (deck_engine.tm_pass)
            "turn": turn, "group_from_turn": W.group_from_turn(from_turn), "group_labels": W.labels(turn, from_turn),
            "from_hand": W.from_hand(faction, turn, from_turn), "gate": gate}


@router.get("/games/{game_id}/tm/window-config")
def tm_window_config_get(
    game_id: int, faction: str = Query(...),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """A player's private card-window settings (games/tm/windows.py), and the
    response cards they hold whose window is set to never (alerts)."""
    from ..games.tm import windows as W
    game = _tm_participant(db, game_id, current_user)
    if not _acts_for(db, game, current_user, faction):
        raise HTTPException(403, "Not your power")
    return {**_tm_window_cfg_out(db, game, game.game_variables or {}, faction, current_user),
            "groups": W.groups_for(faction), "always": W.ALWAYS, "modes": list(W.MODES), "players": list(W.PLAYERS),
            "cond_parts": {g: list(p) for g, p in W.COND_PARTS.items()},
            "gate_groups": sorted({W.WINDOWS[s][0] for s in W.GATE_STEPS})}


@router.post("/games/{game_id}/tm/window-config")
def tm_window_config_set(
    game_id: int, body: _TmWindowCfgIn, faction: str = Query(...),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    from ..games.tm import windows as W
    game = _tm_participant(db, game_id, current_user)
    if not _acts_for(db, game, current_user, faction):
        raise HTTPException(403, "Not your power")
    gv = dict(game.game_variables or {})
    modes, rules = W.config(gv, faction), W.conditions(gv, faction)
    modes.update({g: m for g, m in (body.settings or {}).items() if g in W.GROUPS and m in W.MODES})
    if body.conditions is not None:
        rules.update({g: W.clean_rules(r) for g, r in body.conditions.items() if g in W.GROUPS})
    cmode, cwhen = W.combat_entry(gv, faction)
    if body.combat is not None:
        if body.combat.get("mode") in W.MODES:
            cmode = body.combat["mode"]
        if "when" in body.combat:
            cwhen = W.clean_rules(body.combat.get("when"))
    allcfg = dict(gv.get(W.PRIVATE_KEY) or {})
    allcfg[faction] = {g: W.stored(modes[g], rules[g]) for g in W.GROUPS}
    allcfg[faction][W.COMBAT_GROUP] = W.stored(cmode, cwhen)
    gv[W.PRIVATE_KEY] = allcfg
    deck_engine._tm_save_gv(db, game, gv)
    live.quiet(db)
    db.commit()
    return _tm_window_cfg_out(db, game, gv, faction, current_user)


class _TmOrdersIn(BaseModel):
    orders: dict = {}     # orders.clean: {intercept|avoid|withdraw|charge: {v, scope}, combat: {card}|{skip}}


def _tm_orders_out(db, game, gv: dict, faction: str) -> dict:
    from ..games.tm import orders as OR, windows as W
    from ..games.tm.engagement_db import DbPort as _EngPort
    held = [i.card for i in _EngPort(db, game, None, None)._hand(faction) if i.card is not None]
    combat = [{"nid": c.card_natural_id, "name": c.name} for c in held
              if c.card_natural_id in W.COMBAT and not (c.card_natural_id == "TM-045" and faction == "muslim")]
    return {**OR.describe(gv, faction), "combat_held": combat}


@router.get("/games/{game_id}/tm/battle-orders")
def tm_battle_orders_get(
    game_id: int, faction: str = Query(...),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """A player's battle orders (games/tm/orders.py): decisions given ahead, in private."""
    game = _tm_participant(db, game_id, current_user)
    if not _acts_for(db, game, current_user, faction):
        raise HTTPException(403, "Not your power")
    return _tm_orders_out(db, game, game.game_variables or {}, faction)


@router.post("/games/{game_id}/tm/battle-orders")
def tm_battle_orders_set(
    game_id: int, body: _TmOrdersIn, faction: str = Query(...),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Replace the player's battle orders. A Combat card ordered must be in the hand."""
    from ..games.tm import orders as OR
    from ..games.tm.engagement_db import DbPort as _EngPort
    game = _tm_participant(db, game_id, current_user)
    if not _acts_for(db, game, current_user, faction) or faction not in OR.PLAYERS:
        raise HTTPException(403, "Not your power")
    o = OR.clean(body.orders)
    nid = (o.get("combat") or {}).get("card")
    if nid and not _EngPort(db, game, None, None).holds(faction, nid):
        raise HTTPException(400, "That Combat card is not in your hand")
    if nid == "TM-045" and faction == "muslim":
        raise HTTPException(400, "Heavy Cavalry is not playable by the Muslim player")
    gv = OR.save(dict(game.game_variables or {}), faction, o)
    deck_engine._tm_save_gv(db, game, gv)
    live.quiet(db)
    db.commit()
    return _tm_orders_out(db, game, gv, faction)


def _tm_rolls(cmd) -> List[dict]:
    """The dice of one command, grouped by what they were rolled for: only dice (d6),
    only the rules' own rolls ("TM ..."), which the journal shows anyway. The shuffles
    and random picks of the stream stay private while the game is played."""
    groups: List[dict] = []
    for d in cmd.rng_draws or []:
        if not isinstance(d, (list, tuple)) or len(d) < 3:
            continue
        why, kind, v = str(d[0] or ""), str(d[1] or ""), d[2]
        if kind != "d6" or not why.startswith("TM") or not isinstance(v, int):
            continue
        if groups and groups[-1]["why"] == why:
            groups[-1]["dice"].append(v)
        else:
            groups.append({"why": why, "dice": [v]})
    return groups


# The dice tray of the other games (22 Dec 2026, IE first): the rules' own dice, whose "why"
# starts with the game's prefix ("IE 18.4 land battle ..."), and the free dice roller's
# (routers/games.py roll_dice: its "why" is the comment typed with it, which the journal
# shows anyway). Any number of sides; "sides" is given when not 6.
_ROLL_PREFIX = {"ie": "IE"}
_FREE_ROLL_VERB = "games.roll_dice"


def _game_rolls(cmd, code: str) -> List[dict]:
    if code == "tm":
        return _tm_rolls(cmd)
    prefix = _ROLL_PREFIX.get(code)
    free = (cmd.verb or "") == _FREE_ROLL_VERB
    groups: List[dict] = []
    for d in cmd.rng_draws or []:
        if not isinstance(d, (list, tuple)) or len(d) < 3:
            continue
        why, kind, v = str(d[0] or ""), str(d[1] or ""), d[2]
        if not kind.startswith("d") or not kind[1:].isdigit() or not isinstance(v, int):
            continue
        if not (free or (prefix and why.startswith(prefix))):
            continue
        sides = int(kind[1:])
        g = {"why": why or "Dice roll", "dice": [v]}
        if sides != 6:
            g["sides"] = sides
        if groups and groups[-1]["why"] == g["why"] and groups[-1].get("sides") == g.get("sides"):
            groups[-1]["dice"].append(v)
        else:
            groups.append(g)
    return groups


def _last_rolls(db: Session, game, n: int) -> dict:
    """The latest rolls of a game, newest first: the command that made each, who, when,
    its journal lines and its dice grouped by what they were for."""
    cmds = (db.query(castle_models.CastleCommand)
            .filter(castle_models.CastleCommand.game_id == game.id, castle_models.CastleCommand.rng_draws.isnot(None))
            .order_by(castle_models.CastleCommand.seq.desc()).limit(200).all())
    out = []
    names: Dict[int, str] = {}
    for c in cmds:
        groups = _game_rolls(c, game.game_type_code)
        if not groups:
            continue
        if c.actor_user_id and c.actor_user_id not in names:
            u = db.get(his_models.User, c.actor_user_id)
            names[c.actor_user_id] = (getattr(u, "display_name", None) or getattr(u, "username", None) or "") if u else ""
        out.append({"seq": c.seq, "at": c.created_at.isoformat() if c.created_at else None,
                    "by": names.get(c.actor_user_id or 0, ""), "log_from": c.log_seq_from, "log_to": c.log_seq_to,
                    "groups": groups})
        if len(out) >= n:
            break
    return {"rolls": out}


def _place_name(pid: str) -> str:
    from ..games.tm.moves import place_name
    return place_name(pid)


@router.get("/games/{game_id}/tm/last-roll")
def tm_last_roll(
    game_id: int, n: int = Query(5, ge=1, le=20),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """The latest rolls of the game, for the dice tray (the owner, 22 Dec 2026: "the dice are
    lost in the journal")."""
    game = _game_or_404(db, game_id)       # an observer too: the journal shows every roll to whoever may open the game
    if game.game_type_code != "tm":
        raise HTTPException(400, "TM only")
    return _last_rolls(db, game, n)


@router.get("/games/{game_id}/last-roll")
def last_roll(
    game_id: int, n: int = Query(5, ge=1, le=20),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """The dice tray of any game with one (TM, IE): the same answer as /tm/last-roll, with
    each game's own rolls (_game_rolls)."""
    game = _game_or_404(db, game_id)
    if game.game_type_code not in ("tm", *_ROLL_PREFIX):
        raise HTTPException(400, "This game has no dice tray")
    if not any(p.user_id == current_user.id for p in game.players):
        raise HTTPException(403, "You are not in this game")
    return _last_rolls(db, game, n)


class _TmAssaultIn(BaseModel):
    space: str
    picks: Picks = []
    card: Optional[str] = None       # TM-052 (second option) or TM-055: an immediate assault
    dismount: Counts = {}            # {power: n}: cavalry of the formation dismounted first (15.1 step 3)
    tm_as: Optional[str] = None      # the card before one's own impulse: 'impulse' | 'response' (deck_engine.tm_as_problem)


@router.post("/games/{game_id}/tm/assault")
def tm_assault(
    game_id: int, body: _TmAssaultIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Assault a besieged fortified space (15.1; castle/games/tm/assault.py).
    The requirements are checked one by one; most only warn for now."""
    from ..games.tm import assault as tm_assault_rules
    from ..games.tm import engagement as tm_eng
    from ..games.tm.engagement_db import DbPort as _EngPort, Paused
    from ..games.tm.windows import public as _public
    game = _tm_participant(db, game_id, current_user)
    if not body.card:                     # an immediate assault is one of the cards the moment is for
        _tm_moment_guard(db, game, current_user, faction)
    _tm_busy_guard(game, current_user)
    mod = any(
        p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    owned = [p.faction for p in game.players if p.user_id == current_user.id and p.status == "confirmed"]
    tm_as = None
    if body.card:
        # an immediate assault: whoever holds the card plays it for the besieger
        player = (faction or "").strip().lower() or (owned[0] if len(owned) == 1 else None)
        if not player or (player not in owned and not mod):
            raise HTTPException(403, "Say for which power you play the card")
        if body.card == "TM-095" and _tm_enforced(game, current_user):
            # an event, not a response card: in its player's own impulse and as its card, as from the hand (6.1, 11)
            by_pl = next((p for p in game.players if p.faction == player and p.status == "confirmed"), None)
            card = db.query(castle_models.CastleCard).filter_by(game_type_code="tm", card_natural_id="TM-095").first()
            why = by_pl and card and deck_engine.tm_play_problem(db, game, by_pl, card, card.deck_type, "event")
            if why:
                raise HTTPException(400, why)
        else:
            by_pl = next((p for p in game.players if p.faction == player and p.status == "confirmed"), None)
            card = db.query(castle_models.CastleCard).filter_by(game_type_code="tm", card_natural_id=body.card).first()
            why = _tm_enforced(game, current_user) and (
                deck_engine.tm_response_phase_problem(db, game)       # TM-052, TM-055: Response cards (6.1)
                or by_pl and card and deck_engine.tm_as_problem(db, game, by_pl, card, body.tm_as))
            if why:
                raise HTTPException(400, why)
            if body.tm_as in ("impulse", "response") and by_pl and deck_engine.tm_as_choice(db, game, by_pl, body.card):
                tm_as = body.tm_as
    else:
        powers = tm_eng.mover_powers(body.picks)
        player = tm_eng.mover_player(game.game_variables or {}, body.picks)
        if not player or not (mod or player in owned):
            raise HTTPException(403, "You do not assault for that power")
    if tm_eng.state(game.game_variables or {}):
        raise HTTPException(409, "A move or an assault is being resolved; finish it first")
    _tm_held_card(game)
    if not body.card:
        _tm_impulse_only(db, game, current_user, player)
        _tm_require_cp(db, game, current_user, player, "assault", _tm_map_cp(game, player, "assault"), units=tm_eng.land_unit_powers(body.picks))
    picks = list(body.picks)
    if body.dismount and not body.card:
        # 15.1 step 3: the attacker may dismount cavalry of the formation, irreversibly, before the dice
        from ..games.tm import dismount as tm_dis
        gv = game.game_variables or {}
        done = []
        try:
            for pw, n in sorted(body.dismount.items()):
                n = int(n or 0)
                if not n:
                    continue
                in_picks = sum(p.get("n", 0) for p in picks if p.get("cls") == f"{pw}|cav|")
                if n > in_picks:
                    raise tm_eng.Refused(f"Only {in_picks} cavalry of that power assault")
                gv, res = tm_dis.dismount(gv, body.space, pw, n)
                picks = tm_dis.convert_picks(picks, pw, n)
                done.append(res)
        except (tm_eng.Refused, ValueError) as e:
            raise HTTPException(400, str(e))
        if done:
            deck_engine._tm_save_gv(db, game, gv)
            for res in done:
                deck_engine._log(db, game.id, game.current_turn or 1, current_user.id, current_user.display_name,
                                 "tm_dismount", dict(res, why="assault"))
    try:
        if body.card:
            st = deck_engine.tm_play_window_card(db, game, {
                "call": "assault", "space": body.space, "picks": picks, "player": player, "card": body.card,
                "enforce": _tm_enforced(game, current_user), **({"tm_as": tm_as} if tm_as else {})}, current_user.id, current_user.display_name)
        else:
            st = tm_assault_rules.start(_EngPort(db, game, current_user.id, current_user.display_name), body.space, picks,
                                        player, enforce=_tm_enforced(game, current_user))
    except Paused:                                      # the card played waits for a possible Witchcraft
        db.commit()
        return {"engagement": None, "paused": True}
    except tm_eng.Refused as e:
        raise HTTPException(400, str(e))
    _tm_record_warnings(db, game, current_user, st.get("warnings") or (tm_eng.state(game.game_variables or {}) or {}).get("warnings") or [],
                        "Assault", body.space, body.space)
    if not body.card:
        deck_engine.tm_spend_cp(db, game, player, "assault", current_user.id, current_user.display_name, auto=True,
                                cp=_tm_map_cp(game, player, "assault"),
                                morisco="morisco" in tm_eng.mover_powers(picks),
                                resistance="beltranejos" in tm_eng.land_unit_powers(picks),
                                guanche="guanche" in tm_eng.land_unit_powers(picks), note=body.space)
    deck_engine.tm_open_action_moment(db, game)      # a moment for the any-moment cards (14 Dec 2026)
    db.commit()
    return {"engagement": _public(st)}


class _TmPiracyIn(BaseModel):
    zone: str
    target: str
    event: bool = False          # by hand (the moderator): no piracy marker and no CP
    power: Optional[str] = None  # the navy that pirates (16.4), when the player has ships of two there


@router.post("/games/{game_id}/tm/piracy")
def tm_piracy(
    game_id: int, body: _TmPiracyIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Initiate Piracy on the main map (16.4; castle/games/tm/piracy.py)."""
    from ..games.tm import engagement as tm_eng
    from ..games.tm import impulses as tm_imp
    from ..games.tm import piracy as tm_piracy_rules
    from ..games.tm.engagement_db import DbPort as _EngPort
    from ..games.tm.windows import public as _public
    game = _tm_participant(db, game_id, current_user)
    _tm_moment_guard(db, game, current_user, faction)
    _tm_busy_guard(game, current_user)
    mod = any(
        p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    owned = [p.faction for p in game.players if p.user_id == current_user.id and p.status == "confirmed"]
    player = (faction or "").strip().lower() or (owned[0] if len(owned) == 1 else None)
    if not player or (player not in owned and not mod) or player not in tm_piracy_rules.MARKER:
        raise HTTPException(403, "Say for which player the piracy is")
    # Barbary Pirates of Tlemcen and Algiers Regency: no marker, a zone once, and their CP
    # are spent. Said by hand (event: neither marker nor CP) only where the rules do not refuse:
    # the moderator, or a game with them off
    by_hand = bool(body.event) and not _tm_enforced(game, current_user)
    no_markers = tm_piracy_rules.BY_HAND if by_hand else deck_engine.tm_piracy_unmarked(game, player)
    morisco = tm_piracy_rules.nasrid_alone(game.game_variables or {}, body.zone, player)
    if not by_hand:
        why = morisco and _tm_enforced(game, current_user) and tm_imp.morisco_refusal(
            game.game_variables or {}, game.current_turn or 1, tm_imp.ACTIONS["piracy"][1])
        if why:
            raise HTTPException(400, why[0].upper() + why[1:])
        _tm_require_piracy(db, game, current_user, player, _tm_map_cp(game, player, "piracy"))
    try:
        st = tm_piracy_rules.start(_EngPort(db, game, current_user.id, current_user.display_name), body.zone,
                                   body.target, player, event=no_markers, power=body.power)
    except tm_eng.Refused as e:
        raise HTTPException(400, str(e))
    _tm_record_warnings(db, game, current_user, st.get("warnings") or (tm_eng.state(game.game_variables or {}) or {}).get("warnings") or [],
                        "Piracy", body.zone, body.zone)
    if not by_hand:
        deck_engine.tm_spend_cp(db, game, player, "piracy", current_user.id, current_user.display_name, auto=True,
                                cp=_tm_map_cp(game, player, "piracy"), morisco=morisco, note=_place_name(body.zone))
    deck_engine.tm_open_action_moment(db, game)      # a moment for the any-moment cards (14 Dec 2026)
    db.commit()
    return {"engagement": _public(st)}


class _TmFoundIn(BaseModel):
    nao: str
    colony: str


@router.post("/games/{game_id}/tm/found-settlement")
def tm_found_settlement(
    game_id: int, body: _TmFoundIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """A Nao founds a settlement on the Exploration Map (16.6; castle/games/tm/founding.py):
    the Nao to the Turn Track, the settlement the player's, a naval resource on it."""
    import copy as _copy
    from ..games.tm import engagement as tm_eng
    from ..games.tm import founding as tm_found
    from ..games.tm import moves as tm_mv
    game = _tm_participant(db, game_id, current_user)
    _tm_moment_guard(db, game, current_user, faction)
    _tm_busy_guard(game, current_user)
    mod = any(
        p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    owned = [p.faction for p in game.players if p.user_id == current_user.id and p.status == "confirmed"]
    player = (faction or "").strip().lower() or (owned[0] if len(owned) == 1 else None)
    if not player or (player not in owned and not mod):
        raise HTTPException(403, "Say for which player the settlement is")
    turn = game.current_turn or 1
    from ..games.tm import ocean_piracy as tm_op
    from ..games.tm.engagement_db import DbPort as _EngPort
    where = (tm_op.nao_marker(game.game_variables or {}, body.nao) or {}).get("space") or ""
    naval = _tm_nao_gate(db, game, current_user, player, [body.nao], where)       # 16.6: "as its move" in a Naval Move
    gv = _copy.deepcopy(game.game_variables or {})
    try:
        rep = tm_found.found(gv, turn, player, body.nao, body.colony, enforce=_tm_enforced(game, current_user))
    except tm_eng.Refused as e:
        raise HTTPException(400, str(e))
    before = game.game_variables or {}
    deck_engine._tm_save_gv(db, game, gv)
    lost = tm_op.lose_loot(_EngPort(db, game, current_user.id, current_user.display_name), before)
    try:
        deck_engine.tm_set_colony_owner(db, game, body.colony, player, current_user.id, current_user.display_name,
                                        acting_faction=player)
    except ValueError as e:
        db.rollback()
        raise HTTPException(400, str(e))
    _tm_record_warnings(db, game, current_user, rep["warnings"], "Found a settlement", rep["zone"], body.colony)
    vp = rep.get("vp") or {}
    deck_engine._log(db, game.id, turn, current_user.id, current_user.display_name, "tm_settlement_founded", {
        "faction": player, "colony": body.colony, "colony_name": tm_found.name(body.colony), "zone": rep["zone"],
        "zone_name": tm_mv.place_name(rep["zone"]), "nao": body.nao,
        "nao_name": tm_mv.item_name({"kind": "nao", "id": body.nao}),
        "warnings": rep["warnings"], **({"loot_lost": lost} if lost else {}),
        **({"vp": vp["vp"], "vp_to": vp["player"]} if vp else {})})
    deck_engine.tm_spend_cp(db, game, player, "naval_move", current_user.id, current_user.display_name, auto=True,
                            note=f"Settlement: {tm_found.name(body.colony)}", arrive=[f"nao:{body.nao}"], **naval)
    deck_engine.tm_open_action_moment(db, game)      # a moment for the any-moment cards (14 Dec 2026)
    db.commit()
    return {"ok": True, "warnings": rep["warnings"], "vp": rep.get("vp")}


@router.get("/games/{game_id}/tm/found-settlement")
def tm_found_options(game_id: int, colony: str = Query(...), faction: Optional[str] = Query(None),
                     db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user)):
    """The player's Naos in the zone of that settlement space, and why each may not found it (16.6), for its panel."""
    from ..games.tm import founding as tm_found
    game = _tm_participant(db, game_id, current_user)
    player = _tm_actor(game, current_user, faction)
    return {"naos": tm_found.naos_for(game.game_variables or {}, game.current_turn or 1, player, colony)}


class _TmKemalBackIn(BaseModel):
    back: bool = True


@router.post("/games/{game_id}/tm/kemal-back")
def tm_kemal_back(
    game_id: int, body: _TmKemalBackIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """North African Aid (TM-113): the Muslim player asks for Kemal Reis back from the
    Nasrids at the next Card Draw Phase, or changes their mind (castle/games/tm/kemal.py)."""
    import copy as _copy
    from ..games.tm import engagement as tm_eng
    from ..games.tm import kemal as tm_kemal
    game = _tm_participant(db, game_id, current_user)
    mod = any(
        p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    owned = [p.faction for p in game.players if p.user_id == current_user.id and p.status == "confirmed"]
    if "muslim" not in owned and not mod:
        raise HTTPException(403, "Only the Muslim player decides where Kemal Reis goes")
    gv = _copy.deepcopy(game.game_variables or {})
    try:
        tm_kemal.set_back(gv, body.back)
    except tm_eng.Refused as e:
        raise HTTPException(400, str(e))
    deck_engine._tm_save_gv(db, game, gv)
    deck_engine._log(db, game.id, game.current_turn or 1, current_user.id, current_user.display_name, "tm_kemal_back",
                     {"faction": "muslim", "back": body.back})
    db.commit()
    return {"ok": True, "back": body.back}


class _TmNaoPiracyIn(BaseModel):
    nao: str
    target: str
    event: bool = False


@router.post("/games/{game_id}/tm/nao-piracy")
def tm_nao_piracy(
    game_id: int, body: _TmNaoPiracyIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Piracy on the Exploration Map by a Nao (16.5; castle/games/tm/ocean_piracy.py)."""
    from ..games.tm import engagement as tm_eng
    from ..games.tm import ocean_piracy as tm_op
    from ..games.tm.engagement_db import DbPort as _EngPort
    from ..games.tm.windows import public as _public
    game = _tm_participant(db, game_id, current_user)
    _tm_moment_guard(db, game, current_user, faction)
    _tm_busy_guard(game, current_user)
    mod = any(
        p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    owned = [p.faction for p in game.players if p.user_id == current_user.id and p.status == "confirmed"]
    player = (faction or "").strip().lower() or (owned[0] if len(owned) == 1 else None)
    if not player or (player not in owned and not mod):
        raise HTTPException(403, "Say for which player the piracy is")
    by_hand = bool(body.event) and not _tm_enforced(game, current_user)      # as in tm_piracy
    if not by_hand:
        cp = _tm_map_cp(game, player, "piracy", tm_op.piracy_cp(game.game_variables or {}, player, body.target))
        _tm_require_piracy(db, game, current_user, player, cp)
    try:
        st = tm_op.start(_EngPort(db, game, current_user.id, current_user.display_name), body.nao, body.target, player,
                         event=tm_op.P.BY_HAND if by_hand else deck_engine.tm_piracy_unmarked(game, player))
    except tm_eng.Refused as e:
        raise HTTPException(400, str(e))
    _tm_record_warnings(db, game, current_user, st.get("warnings") or [], "Piracy", st.get("to") or "", st.get("to") or "")
    if not by_hand:
        deck_engine.tm_spend_cp(db, game, player, "piracy", current_user.id, current_user.display_name, auto=True,
                                cp=cp, note=_place_name(st.get("to") or ""))
    deck_engine.tm_open_action_moment(db, game)      # a moment for the any-moment cards (14 Dec 2026)
    db.commit()
    return {"engagement": _public(st)}


def _tm_imp_grants(gv, turn, player) -> dict:
    from ..games.tm import impulses as _imp
    return _imp.grants_of((gv or {}).get("tm_impulse"), turn, player)


class _TmSiegeRetreatIn(BaseModel):
    space: str
    to: str
    player: Optional[str] = None      # whose siege, when two allies' of one space broke (15)


@router.post("/games/{game_id}/tm/siege-retreat")
def tm_siege_retreat(
    game_id: int, body: _TmSiegeRetreatIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """A broken siege (15.3): its besieger chooses where the stack retreats."""
    from ..games.tm import engagement as tm_eng
    from ..games.tm import sieges as tm_sieges
    game = _tm_participant(db, game_id, current_user)
    gv = game.game_variables or {}
    pends = [p for p in (gv.get("tm_siege_retreats") or []) if p.get("space") == body.space]
    seats = {p.faction for p in game.players if p.user_id == current_user.id and p.status == "confirmed"}
    pends = [p for p in pends if p["player"] == body.player] or pends
    pend = next((p for p in pends if p["player"] in seats), pends[0] if pends else None)     # 15: two allied besiegers
    if not pend:
        raise HTTPException(400, "No broken siege to leave there")
    mod = any(
        p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    owns = any(p.user_id == current_user.id and p.faction == pend["player"] and p.status == "confirmed" for p in game.players)
    if not (owns or mod):
        raise HTTPException(403, "Not your siege")
    from ..games.tm.open_questions import SIEGE_RETREAT
    _tm_first_answer(game, current_user, SIEGE_RETREAT)
    try:
        new_gv, res = tm_sieges.retreat(gv, game.current_turn or 1, body.space, pend["player"], body.to)
    except tm_eng.Refused as e:
        raise HTTPException(400, str(e))
    deck_engine._tm_save_gv(db, game, new_gv)
    deck_engine._log(db, game.id, game.current_turn or 1, current_user.id, current_user.display_name, "tm_siege_retreat", res)
    deck_engine.tm_open_action_moment(db, game)      # a moment for the any-moment cards (14 Dec 2026)
    deck_engine.tm_run_pass_plans(db, game)          # a pass decided ahead waited for this answer
    db.commit()
    return res


class _TmPortRetreatIn(BaseModel):
    space: str
    to: str
    power: Optional[str] = None


@router.post("/games/{game_id}/tm/port-retreat")
def tm_port_retreat(
    game_id: int, body: _TmPortRetreatIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """12.2: a port taken with the Control action: the owner of the naval units there
    chooses the Sea Zone they retreat to (the moderator's ruling of 17 Dec 2026)."""
    from ..games.tm import engagement as tm_eng
    from ..games.tm import naval as tm_nv
    game = _tm_participant(db, game_id, current_user)
    gv = game.game_variables or {}
    pend = next((p for p in (gv.get(tm_nv.PORT_RETREATS) or []) if p.get("space") == body.space
                 and (not body.power or p.get("power") == body.power)), None)
    if not pend:
        raise HTTPException(400, "No naval units wait to leave that port")
    mod = any(p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    owns = any(p.user_id == current_user.id and p.faction == pend["player"] and p.status == "confirmed" for p in game.players)
    if not (owns or mod):
        raise HTTPException(403, "Not your naval units")
    from ..games.tm.open_questions import PORT_RETREAT
    _tm_first_answer(game, current_user, PORT_RETREAT)
    try:
        new_gv, res = tm_nv.port_retreat(gv, game.current_turn or 1, body.space, pend["power"], pend["player"], body.to)
    except tm_eng.Refused as e:
        raise HTTPException(400, str(e))
    deck_engine._tm_save_gv(db, game, new_gv)
    deck_engine._log(db, game.id, game.current_turn or 1, current_user.id, current_user.display_name, "tm_port_retreat", res)
    deck_engine.tm_open_action_moment(db, game)      # a moment for the any-moment cards (14 Dec 2026)
    deck_engine.tm_run_pass_plans(db, game)
    db.commit()
    return res


def _tm_nao_cargo(db, game, user, voyage: dict) -> None:
    """5.2: a Nao this voyage damaged with two resources aboard: its player keeps one (ocean_piracy.cargo_check)."""
    from ..games.tm import ocean_piracy as tm_op
    from ..games.tm.engagement_db import DbPort as _EngPort
    if any(x.get("result") == "damaged" for x in [*(voyage["report"].get("navigation") or []), voyage["report"].get("terra") or {}]):
        tm_op.cargo_check(_EngPort(db, game, user.id, user.display_name), voyage["report"]["player"])


def tm_nao_sail(db, game, st: dict, uid, uname: str) -> None:
    """The move of Naos that waited for Torrential Rains (naval.ask_nao), its window over: they sail, or,
    prohibited, only its CP are spent and 2 more lost (TM-059). Closed by the moderator: they stay."""
    from types import SimpleNamespace
    from ..games.tm import engagement as tm_eng, moves as tm_moves
    from ..games.tm.engagement_db import DbPort as _EngPort
    user, turn = SimpleNamespace(id=uid, display_name=uname), game.current_turn or 1
    if st.get("sail") == "rains":
        deck_engine.tm_spend_cp(db, game, st["mover"], "naval_move", uid, uname, auto=True, **st["naval"],
                                arrive=[f"nao:{p['item']['id']}" for p in st["picks"]],
                                note=f"{tm_moves.place_name(st['from'])} → {tm_moves.place_name(st['to'])}")
        tm_eng.rained(_EngPort(db, game, uid, uname), st)
    if st.get("sail") != "go":
        return
    gv = game.game_variables or {}
    data = _TmMoveIn(**{"from": st["from"], "to": st["to"], "picks": st["picks"]})
    if tm_moves.problem(gv, data.from_, data.to, data.picks, turn):
        deck_engine._log(db, game.id, turn, uid, uname, "tm_engage_end", {"id": st["id"], "result": "the Naos cannot sail now: they stay"})
        return                                        # the map corrected by hand meanwhile
    voyage = _tm_nao_voyage(db, game, user, gv, data, asked=st)
    if voyage["picks"]:
        new_gv, res = tm_moves.apply(game.game_variables or {}, data.from_, data.to, voyage["picks"], turn)
        deck_engine._tm_save_gv(db, game, new_gv)
        deck_engine._log(db, game.id, turn, uid, uname, "tm_move", res)
    _tm_nao_cargo(db, game, user, voyage)


def _tm_nao_voyage(db, game, user, gv: dict, data, asked: Optional[dict] = None) -> Optional[dict]:
    """16.1, 16.6 (castle/games/tm/exploration.py): a player's Naos moving in the Action Phase. Into an
    Ocean Zone: Navigation Checks, Terra Incognita, the limits (warned). To a settlement or the Built
    Naos box: no roll, and a Nao entering the box with loot is home with it (16.1 step 2).
    asked: the sequence in which nobody played Torrential Rains against it (tm_nao_sail)."""
    from ..games.tm import engagement as tm_eng
    from ..games.tm import exploration as tm_exp
    from ..games.tm import movecheck as tm_check
    from ..games.tm import moves as tm_moves
    from ..games.tm import ocean_piracy as tm_op
    from ..games.tm.engagement_db import DbPort as _EngPort
    turn = game.current_turn or 1
    picks = data.picks or []
    if not picks or any((p.get("item") or {}).get("kind") != "nao" for p in picks):
        return None
    if not all(tm_exp.is_ocean(x) or x == tm_exp.BUILT or tm_exp.settlement_zone(x) for x in (data.from_, data.to)):
        return None
    if asked is None and not tm_check.action_phase(gv, turn) and not _tm_enforced(game, user):
        return None                                   # by hand; a player held to the rules: _tm_nao_gate says why not
    player = tm_exp.controller(gv, picks[0]["item"]["id"])          # a boarded Nao sails for its captor (TM-049)
    if not player or (asked is None and not _plays_or_acts(db, game, user, player)):
        return None                                   # the moderator by hand (G4)
    why = tm_moves.problem(gv, data.from_, data.to, picks, turn)
    if why:
        raise HTTPException(400, why)
    ids = [p["item"]["id"] for p in picks]
    naval = asked["naval"] if asked else _tm_nao_gate(db, game, user, player, ids, data.from_, data.to)
    port = _EngPort(db, game, user.id, user.display_name)
    if asked is None and tm_eng.enabled(gv) and _tm_rains_wanted(db, game, gv, data.from_, data.to, picks, mover=player):
        from ..games.tm import naval as tm_naval
        return {"picks": picks, "engagement": tm_naval.ask_nao(port, data.from_, data.to, picks, player, naval)}
    used = [f"nao:{n}" for n in ids]                      # 16.1: each has used its move of this Naval Move
    route = f"{tm_moves.place_name(data.from_)} → {tm_moves.place_name(data.to)}"
    if not tm_exp.is_ocean(data.to):
        deck_engine.tm_spend_cp(db, game, player, "naval_move", user.id, user.display_name, auto=True,
                                note=route, arrive=used, **naval)
        home = [n for n in ids if data.to == tm_exp.BUILT and tm_op.cargo(port, port.gv(), n, player)]
        for n in home:
            deck_engine._log(db, game.id, turn, user.id, user.display_name, "tm_ocean_piracy_home",
                             {"player": player, "resources": tm_op.bring_home(port, n, player)})
        return {"picks": [p for p in picks if p["item"]["id"] not in home],
                "report": {"from": data.from_, "to": data.to, "player": player, "home": home}}
    b = deck_engine._TmBoard(game, turn)
    flags = {"tech": bool((((gv.get("tm_vp") or {}).get("flags") or {}).get(player) or {}).get("tech")),
             "overseas": deck_engine.tm_event_happened(db, game, "TM-028"),
             "sagres": bool(gv.get("tm_sagres_played")),      # its event, not the card spent for CP or discarded
             "pilot": deck_engine._tm_pilot_for(gv, turn) == player,
             "muslim_bonus": b.benefits("muslim", "ceuta") or bool(gv.get("gibraltar_before_zahara")),
             "canaries5": tm_exp.islands_of(gv, turn, player) >= 5,
             "mapping": int(_tm_imp_grants(gv, turn, player).get("mapping") or 0)}   # Sea Dog: +1 this impulse
    rng = deck_engine.rng_for(db, game)
    roll2 = lambda why: [rng.die(why=why), rng.die(why=why)]
    gv2, left, rep = tm_exp.voyage(gv, turn, player, data.from_, data.to, picks, roll2, flags)
    deck_engine._tm_save_gv(db, game, gv2)
    lost = tm_op.lose_loot(port, gv)
    if lost:
        rep["loot_lost"] = lost
    deck_engine._log(db, game.id, turn, user.id, user.display_name, "tm_nao_voyage", rep)
    deck_engine.tm_spend_cp(db, game, player, "naval_move", user.id, user.display_name, auto=True,   # 16.1
                            note=f"Nao: {route}", **naval,
                            # 16.6: when they did not get through, the others wait for a new Naval Move
                            arrive=used + ([] if left else [f"{data.from_}>{data.to}"]))
    if rep.get("cartography"):
        deck_engine._log(db, game.id, turn, user.id, user.display_name, "tm_cartography", dict(rep["cartography"], how="terra_incognita"))
    _tm_record_warnings(db, game, user, rep["warnings"], "Nao", data.from_, data.to)
    return {"picks": left, "report": rep}


class _TmPlagueIn(BaseModel):
    losses: Picks = []                # [{cls, n}]: the units lost to the Plague


@router.post("/games/{game_id}/tm/plague")
def tm_plague_losses(game_id: int, body: _TmPlagueIn, faction: Optional[str] = Query(None),
                     db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user)):
    """13.1: the moving player chooses the units lost to the Plague; then the move goes on."""
    from ..games.tm import engagement as tm_eng
    from ..games.tm import moves as tm_moves
    from ..games.tm import plague as tm_plague
    game = _tm_participant(db, game_id, current_user)
    gv = game.game_variables or {}
    pend = gv.get("tm_plague")
    if not pend:
        raise HTTPException(400, "No move is waiting for Plague losses")
    mod = any(
        p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    if not mod and not any(p.user_id == current_user.id and p.faction == pend["player"] and p.status == "confirmed"
                           for p in game.players):
        raise HTTPException(403, "Not your move")
    from ..games.tm.open_questions import PLAGUE
    _tm_first_answer(game, current_user, PLAGUE)
    pend = tm_plague.refit(gv, pend)
    if pend is None:                      # none of those units is there any more: the move is void
        deck_engine._tm_save_gv(db, game, {k: v for k, v in gv.items() if k != "tm_plague"})
        db.commit()
        return {"text": "nobody left to move"}
    try:
        tm_plague.check_losses(pend["picks"], body.losses, pend["hits"])
    except tm_eng.Refused as e:
        raise HTTPException(400, str(e))
    whole = _TmMoveIn(**{"from": pend["from"], "to": pend["to"], "picks": pend["picks"]})
    from ..games.tm import naval as tm_naval
    stack = tm_naval.gathering(gv, pend["picks"])         # one more of a Naval Move already paid (16.1)
    chk = None if stack else _tm_move_check(db, game, current_user, gv, pend["from"], pend["to"], pend["picks"])
    gv2, left, extra = tm_plague.apply(gv, pend["from"], pend["picks"], body.losses, pend.get("leaders_out") or [])
    gv2 = dict(gv2)
    gv2.pop("tm_plague", None)
    deck_engine._tm_save_gv(db, game, gv2)
    deck_engine._log(db, game.id, game.current_turn or 1, current_user.id, current_user.display_name, "tm_plague_losses",
                     {"place": tm_moves.place_name(pend["from"]), "player": pend["player"],
                      "lost": tm_eng.describe(gv, pend["from"], body.losses), "leaders": pend.get("leaders_out") or [],
                      "auto": False, "extra": tm_eng.short_note(extra)})
    return _tm_plague_move_on(db, game, current_user, gv, chk, whole, left)


class _TmCpIn(BaseModel):
    action: str
    cp: Optional[int] = None
    note: str = ""


@router.post("/games/{game_id}/tm/cp")
def tm_cp(game_id: int, body: _TmCpIn, faction: Optional[str] = Query(None),
          db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user)):
    """PR 9b: the acting player notes CP spent on an action the server does not do itself
    (recruit, build, influence, control...). Warn mode: never refused for the budget."""
    game = _tm_participant(db, game_id, current_user)
    _tm_moment_guard(db, game, current_user, faction)
    _tm_busy_guard(game, current_user)
    player = _get_player(db, game_id, current_user.id, faction)
    _tm_require_cp(db, game, current_user, player.faction, body.action, body.cp)
    try:
        entry = deck_engine.tm_spend_cp(db, game, player.faction, body.action, current_user.id, current_user.display_name,
                                        cp=body.cp, note=body.note)
    except ValueError as e:
        raise HTTPException(400, str(e))
    deck_engine.tm_open_action_moment(db, game)      # a moment for the any-moment cards (14 Dec 2026)
    db.commit()
    return {"spent": entry, "impulse": (game.game_variables or {}).get("tm_impulse")}


class _TmEventCpIn(BaseModel):
    cp: int


@router.post("/games/{game_id}/tm/impulse/done")
def tm_impulse_done(
    game_id: int,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """The player ends his impulse (11.0): the journal, and the push, says who is up next."""
    game = _game_or_404(db, game_id)
    player = _get_player(db, game_id, current_user.id, faction)
    try:
        st = deck_engine.tm_end_impulse(db, game, player, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    from .headlines import resume as _hl_resume
    _hl_resume(db, game)                  # 10: CP another player's headline gave are over, the segment goes on
    db.commit()
    return {"impulse": st, "next": st.get("current")}


class _TmGiveUpIn(BaseModel):
    cp: int                            # the CP the player saw he loses


@router.post("/games/{game_id}/tm/impulse/give-up")
def tm_impulse_give_up(
    game_id: int, body: _TmGiveUpIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """11.0: the CP the player's card has left are given up, for good, so that he may extend the impulse (a
    resource, a treaty of France, Spain's two ways). The impulse goes on."""
    from ..games.tm import impulses as tm_imp
    game = _tm_participant(db, game_id, current_user)
    _tm_moment_guard(db, game, current_user, faction)
    _tm_busy_guard(game, current_user)
    player = _tm_actor(game, current_user, faction)
    if game.status != "active" or not deck_engine._tm_in_action_phase(db, game):
        raise HTTPException(400, "Impulses are extended in the Action Phase (11.0)")
    gv, turn = dict(game.game_variables or {}), game.current_turn or 1
    n = tm_imp.to_give_up(gv.get("tm_impulse"), turn, player)
    if n and n != body.cp:
        raise HTTPException(409, f"Your card has {n} CP left, not {body.cp}: look again before giving them up")
    try:
        gv["tm_impulse"], n = tm_imp.give_up(gv.get("tm_impulse"), turn, player)
    except ValueError as e:
        raise HTTPException(400, str(e))
    deck_engine._tm_save_gv(db, game, gv)
    deck_engine._log(db, game.id, turn, current_user.id, current_user.display_name, "tm_cp_given_up", {"faction": player, "cp": n})
    db.commit()
    return {"given_up": n}


@router.get("/games/{game_id}/tm/waiting")
def tm_waiting(
    game_id: int,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Whom the table waits for, and for what (the top of the page); with faction, that
    power's own pass decided ahead (private: only for who acts for it)."""
    game = _game_or_404(db, game_id)
    out = dict(deck_engine.tm_waiting(db, game) or {})
    hidden, mine = out.pop("_hidden_who", None), out.pop("_hidden_what", None)
    if hidden is not None:
        # a card window: who it waits for is private (windows.py); the moderator sees them all,
        # a player only himself (the leak of 22 Dec 2026: the bar named who held a response card)
        if any(p.user_id == current_user.id and p.faction == "moderator" for p in game.players):
            out["who"] = hidden
        elif faction and faction in hidden and _acts_for(db, game, current_user, faction):
            out["who"], out["what"] = [faction], mine
    if faction and _acts_for(db, game, current_user, faction):
        from .. import waits
        if faction not in (out.get("who") or []):
            # what is asked of this player alone (a moment for response cards, a passage): only they are told
            own = next((p for p in waits.private_now(game) if p["faction"] == faction), None)
            if own:
                out["mine"] = {"phase": own["phase"], "what": own["what"]}
        me = next((p for p in game.players if p.faction == faction and p.status == "confirmed"), None)
        owed = me and deck_engine.tm_owed_card_problem(db, game, me)
        if owed:
            out["must_play"] = owed               # why he may not pass, before he tries
        why = me and game.game_type_code == "tm" and game.status == "active" and not me.passed_current_turn \
            and faction != "moderator" and deck_engine.tm_no_pass(db, game, me)
        if why:
            out["no_pass"] = why                  # 11.0, of his own hand: his alone (audit 4, CORG-1)
        out["my_pass_plan"] = ((game.game_variables or {}).get("tm_pass_plan") or {}).get(faction)
        from .. import tm_plans
        out["my_plans"] = tm_plans.of(game, faction)
        out["may_plan"] = tm_plans.offered(db, game, faction)
        out["winter_ahead"] = tm_plans.winter_open(db, game, faction)
    return out


@router.post("/games/{game_id}/tm/event-cp")
def tm_event_cp(game_id: int, body: _TmEventCpIn, faction: Optional[str] = Query(None),
                db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user)):
    """The CP the event just played gave (6.1), for the impulse's budget: CASTLE gives those of the
    card by itself, so by hand it is the moderator's correction (or a game with the rules off)."""
    game = _tm_participant(db, game_id, current_user)
    if _tm_enforced(game, current_user):
        raise HTTPException(403, "CASTLE gives the CP of an event by itself: only the moderator corrects them")
    player = _get_player(db, game_id, current_user.id, faction)
    try:
        deck_engine.tm_set_event_cp(db, game, player, body.cp, current_user.id, current_user.display_name)
    except ValueError as e:
        raise HTTPException(400, str(e))
    db.commit()
    return {"impulse": (game.game_variables or {}).get("tm_impulse")}


class _TmDismountIn(BaseModel):
    space: str
    power: str
    n: int = 1


@router.post("/games/{game_id}/tm/dismount")
def tm_dismount(
    game_id: int, body: _TmDismountIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Dismount cavalry (5.3): n cavalry of a power of the player become regulars,
    irreversibly, at any time (for the defender of an assault, before its dice)."""
    from ..games.tm import dismount as tm_dis
    from ..games.tm import engagement as tm_eng
    game = _tm_participant(db, game_id, current_user)
    mod = any(
        p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    owner = tm_eng.player_of(body.power)
    if not mod and not any(p.user_id == current_user.id and p.faction == owner and p.status == "confirmed" for p in game.players):
        raise HTTPException(403, "Those are not your units")
    if game.status != "active" and not mod:          # a finished game does not change
        raise HTTPException(400, "Game is not active")
    try:
        new_gv, res = tm_dis.dismount(game.game_variables or {}, body.space, body.power, body.n)
        new_gv = tm_dis.refit(new_gv, body.space, body.power)      # what is being asked names the units of now
    except tm_eng.Refused as e:
        raise HTTPException(400, str(e))
    deck_engine._tm_save_gv(db, game, new_gv)
    deck_engine._log(db, game.id, game.current_turn or 1, current_user.id, current_user.display_name, "tm_dismount", res)
    db.commit()
    return res


class _TmSiegeBeginIn(BaseModel):
    space: str


@router.post("/games/{game_id}/tm/siege-begin")
def tm_siege_begin(
    game_id: int, body: _TmSiegeBeginIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """A siege standing on the map but never recorded (a stack that entered before its
    powers were at war, or placed by hand): its player begins it (sieges.begin)."""
    from ..games.tm import engagement as tm_eng
    from ..games.tm import sieges as tm_sieges
    game = _game_or_404(db, game_id)
    _tm_moment_guard(db, game, current_user, faction)
    _tm_busy_guard(game, current_user)
    player = _get_player(db, game_id, current_user.id, faction)
    gv = game.game_variables or {}
    try:
        new_gv, res = tm_sieges.begin(gv, game.current_turn or 1, body.space, player.faction)
    except tm_eng.Refused as e:
        raise HTTPException(400, str(e))
    deck_engine._tm_save_gv(db, game, new_gv)
    deck_engine._log(db, game.id, game.current_turn or 1, current_user.id, current_user.display_name, "tm_siege_start", res)
    deck_engine.tm_open_action_moment(db, game)      # a moment for the any-moment cards (14 Dec 2026)
    db.commit()
    return res


class _TmActionIn(BaseModel):
    action: str
    choice: str
    power: Optional[str] = None       # Control: which of the player's powers gains it, if more than one may (12.2)


def _tm_actor(game, current_user, faction):
    mod = any(
        p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    owned = [p.faction for p in game.players if p.user_id == current_user.id and p.status == "confirmed"
             and p.faction in ("muslim", "portugal", "spain", "france")]
    player = (faction or "").strip().lower() or (owned[0] if len(owned) == 1 else None)
    if not player or (player not in owned and not mod):
        raise HTTPException(403, "Say for which power you act")
    return player


@router.post("/games/{game_id}/tm/papacy-war")
def tm_papacy_war(
    game_id: int, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """21.7: a Christian power not allied with the Papacy declares war on it in
    the Action Phase, on its impulse, by paying one random card from its hand. No
    Diplomatic Status check for the Papacy follows."""
    from ..games.tm import diplomacy as tm_dip
    from ..games.tm import impulses as tm_imp
    game = _tm_participant(db, game_id, current_user)
    player = _tm_actor(game, current_user, faction)
    if game.status != "active":
        raise HTTPException(400, "Game is not active")
    if not deck_engine._tm_in_action_phase(db, game):
        raise HTTPException(400, "War on the Papacy is declared in the Action Phase (21.7)")
    gv = game.game_variables or {}
    st = gv.get("tm_impulse") or {}
    turn = game.current_turn or 1
    # only in his own impulse, before or during it (the owner's ruling of 27 Dec 2026); the moderator, as before
    if not tm_imp.in_own_impulse(st, turn, player) and not (
            acting.is_moderator(game, current_user.id)
            and (tm_imp.budget(st, turn, player) is not None or st.get("turn") == turn and st.get("current") == player)):
        raise HTTPException(400, "It is not your impulse: you declare war on the Papacy before or during your own (21.7)")
    _tm_moment_guard(db, game, current_user, player)
    _tm_busy_guard(game, current_user)
    why = tm_dip.papacy_dow_problem(gv, player)
    if why:
        raise HTTPException(400, why)
    pl = next((p for p in game.players if p.faction == player), None)
    if pl is None:
        raise HTTPException(400, "Nobody plays that power")
    try:
        inst = deck_engine.random_discard_from_hand(db, game, pl, "main", current_user.id, current_user.display_name)
    except ValueError:
        raise HTTPException(400, "You have no card in hand to pay with (21.7: one random card)")
    deck_engine._tm_save_gv(db, game, tm_dip.papacy_dow(game.game_variables or {}, player))
    res = {"faction": player, "card_name": inst.card.name}
    deck_engine._log(db, game.id, game.current_turn or 1, current_user.id, current_user.display_name,
                     "tm_papacy_war", res, card_instance_id=inst.id)
    db.commit()
    return res


def _tm_treaty_window(db, game, user, what: str) -> None:
    """20.7: France signs a treaty by extending its own impulse in the Action
    Phase, or announcing it in the Diplomacy Phase (before the Headlines)."""
    from ..games.tm import impulses as tm_imp
    gv = game.game_variables or {}
    turn = game.current_turn or 1
    st = gv.get("tm_impulse") or {}
    _tm_moment_guard(db, game, user, "france")       # it extends the impulse: the response cards first
    _tm_busy_guard(game, user)
    if gv.get("tm_winter_started_turn") == turn:
        raise HTTPException(400, f"{what} is signed in the Diplomacy Phase or on France's impulse (20.7)")
    if st.get("turn") == turn:                       # the Action Phase has begun: extending France's own impulse
        why, imp = tm_imp.treaty_problem(st, turn), tm_imp.impulse_of(st, turn) or {}
        # the moderator: in France's impulse with CP left, or at its turn, too
        free = not _tm_enforced(game, user) and imp.get("kind") != "headline" and (
            imp.get("player") == "france" and not imp.get("done") or st.get("current") == "france" and not tm_imp.open_impulse(st, turn))
        if why and not free:
            raise HTTPException(400, why)
    elif db.query(castle_models.CastleHeadlinesPhase).filter_by(game_id=game.id, turn_number=turn).first() is not None:
        raise HTTPException(400, f"{what} is signed in the Diplomacy Phase or on France's impulse (20.7)")


def _tm_treaty_signed(db, game, name: str) -> None:
    """The treaty was France's extension of its impulse (11.0): no resource extends it too."""
    from ..games.tm import impulses as tm_imp
    gv = dict(game.game_variables or {})
    if gv.get("tm_impulse"):
        gv["tm_impulse"] = tm_imp.note_treaty(gv["tm_impulse"], game.current_turn or 1, name)
        deck_engine._tm_save_gv(db, game, gv)


def _barcelona_gifts(db, game, fr) -> tuple:
    """20.7 (c): what France could give Spain now, (cards of its hand, resources); never the Home cards (6.1)."""
    held = [i for i in db.query(castle_models.CastleGameCardInstance).filter(
        castle_models.CastleGameCardInstance.game_id == game.id,
        castle_models.CastleGameCardInstance.state == "in_hand",
        castle_models.CastleGameCardInstance.held_by_player_id == fr.id,
        castle_models.CastleGameCardInstance.deck_type.in_(("main", "naval", "caravan"))).all()
        if not deck_engine._is_home(i.card)]
    return [i for i in held if i.deck_type == "main"], [i for i in held if i.deck_type != "main"]


class _BarcelonaIn(BaseModel):
    mode: str = "a"                     # a: cede Roussillon, give back the home spaces, peace | c: cards to Spain in the Spring
    cards: List[int] = []               # c: the cards France chooses (two, or one with a random resource)
    resource: bool = False              # c: one random resource and one chosen card


@router.post("/games/{game_id}/tm/barcelona")
def tm_barcelona(
    game_id: int, data: _BarcelonaIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """20.7 Treaty of Barcelona signed by France without the card. (a) extending
    its impulse or in the Diplomacy Phase: Roussillon to Aragon, the home spaces
    given back with their VP, peace with Spain. (c) in France's Spring Deployment:
    two chosen cards, or a random resource and a chosen card, to Spain; the war
    state stays as it is. Either way the Treaty of Barcelona card leaves the game."""
    from ..games.tm import events as tm_ev
    from ..games.tm import spring as tm_spring
    game = _tm_participant(db, game_id, current_user)
    player = _tm_actor(game, current_user, faction)
    if player != "france":
        raise HTTPException(400, "France signs the Treaty of Barcelona this way")
    if game.status != "active":
        raise HTTPException(400, "Game is not active")
    gv = game.game_variables or {}
    turn = game.current_turn or 1
    why = tm_ev.barcelona_problem(gv, turn)
    if why:
        raise HTTPException(400, why[0].upper() + why[1:])
    fr = next((p for p in game.players if p.faction == "france"), None)
    sp = next((p for p in game.players if p.faction == "spain"), None)
    rep = {"mode": data.mode, "turn": turn}
    if data.mode == "a":
        _tm_treaty_window(db, game, current_user, "The Treaty of Barcelona")
        new_gv = tm_ev.barcelona_apply(dict(gv), turn, rep, by_event=False)
        deck_engine._tm_save_gv(db, game, new_gv)
        for ev in rep.pop("sieges", []):
            deck_engine._log(db, game.id, turn, current_user.id, current_user.display_name, "tm_siege_end", ev)
        _tm_treaty_signed(db, game, "Barcelona")
    elif data.mode == "c":
        st = tm_spring.state(game)
        if not st or st.get("stage") not in ("naval", "troops") or tm_spring._current(st) != "france":
            raise HTTPException(400, "Way (c) is only during France's Spring Deployment (21.7)")
        if fr is None or sp is None:
            raise HTTPException(400, "Nobody plays France or Spain")
        want = 1 if data.resource else 2
        ids = list(dict.fromkeys(data.cards or []))
        if len(ids) != want:
            raise HTTPException(400, "Give Spain two cards you choose, or a random resource and one card you choose (21.7)")
        insts = [db.get(castle_models.CastleGameCardInstance, i) for i in ids]
        if any(i is None or i.game_id != game.id or i.held_by_player_id != fr.id or i.state != "in_hand" or i.deck_type != "main"
               for i in insts):
            raise HTTPException(400, "Choose cards from France's hand")
        given = []
        try:
            if data.resource:
                res = _barcelona_gifts(db, game, fr)[1]
                if not res:
                    raise ValueError("France has no resource: give two cards instead")
                pick = rng_for(db, game).choice(res, key=lambda i: i.id, why="Treaty of Barcelona: a random resource")
                deck_engine.give_card(db, game, fr, sp, pick, current_user.id, current_user.display_name,
                                      notes="Treaty of Barcelona", random=True)
                given.append(pick.card.name)
            for i in insts:
                deck_engine.give_card(db, game, fr, sp, i, current_user.id, current_user.display_name,
                                      notes="Treaty of Barcelona")
                given.append(i.card.name)
        except ValueError as e:
            raise HTTPException(400, str(e))
        rep["given"] = given
    else:
        raise HTTPException(400, "mode is a or c")
    deck_engine.tm_activate_toggle(db, game, "treaty_barcelona", "TM-118", current_user.id, current_user.display_name,
                                   actor_faction="france")
    deck_engine._tm_save_gv(db, game, dict(game.game_variables or {}))
    deck_engine._log(db, game.id, turn, current_user.id, current_user.display_name, "tm_barcelona", rep)
    db.commit()
    return rep


class _SenlisIn(BaseModel):
    pay: Optional[str] = None          # "resource" (a random one) | "card" (card_id) once Maximilian was played
    card_id: Optional[int] = None


@router.post("/games/{game_id}/tm/senlis")
def tm_senlis(
    game_id: int, data: _SenlisIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """20.7 Treaty of Senlis: France signs it alone, extending its impulse in the
    Action Phase or announcing it in the Diplomacy Phase (before the Headlines);
    Turn 3 or later, no Foreign War against Burgundy or Brittany; after the
    Maximilian event it costs a random resource or a card France chooses."""
    from ..games.tm import treaties as TR
    game = _tm_participant(db, game_id, current_user)
    player = _tm_actor(game, current_user, faction)
    if player != "france":
        raise HTTPException(400, "Only France signs the Treaty of Senlis")
    if game.status != "active":
        raise HTTPException(400, "Game is not active")
    gv = game.game_variables or {}
    turn = game.current_turn or 1
    why = TR.senlis_problem(gv, turn)
    if why:
        raise HTTPException(400, why)
    _tm_treaty_window(db, game, current_user, "The Treaty of Senlis")
    pl = next((p for p in game.players if p.faction == "france"), None)
    if pl is None:
        raise HTTPException(400, "Nobody plays France")
    paid = None
    if TR.senlis_cost(gv):
        try:
            if data.pay == "resource":
                inst = deck_engine.random_discard_from_hand(db, game, pl, "resources", current_user.id, current_user.display_name)
            elif data.pay == "card" and data.card_id:
                inst = db.get(castle_models.CastleGameCardInstance, data.card_id)
                if inst is None or inst.game_id != game.id or inst.deck_type != "main":
                    raise ValueError("Choose a card from France's hand")
                deck_engine.discard_from_hand(db, game, pl, inst, current_user.id, current_user.display_name,
                                              notes="Treaty of Senlis")
            else:
                raise ValueError("Maximilian was played: pay a random resource or a card you choose (21.7)")
        except ValueError as e:
            msg = str(e)
            if "No eligible" in msg:
                msg = "France has no resource to pay with (20.7): choose a card instead, or it cannot be signed"
            raise HTTPException(400, msg)
        paid = {"how": data.pay, "card_name": inst.card.name}
    new_gv, rep = TR.senlis_sign(game.game_variables or {}, turn)
    deck_engine._tm_save_gv(db, game, new_gv)
    _tm_treaty_signed(db, game, "Senlis")
    rep.update(paid=paid, removed=[deck_engine._tm_board_def()["spaces"].get(x, {}).get("name", x) for x in rep["removed"]])
    deck_engine._log(db, game.id, turn, current_user.id, current_user.display_name, "tm_senlis", rep)
    db.commit()
    return rep


class _SpainExtendIn(BaseModel):
    kind: str                           # canary_leader | mesta
    leader: Optional[str] = None
    to: Optional[str] = None


@router.get("/games/{game_id}/tm/spain-extend")
def tm_spain_extend_options(
    game_id: int, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """11.0: how Spain may extend this impulse without a resource (games/tm/extensions.py)."""
    from ..games.tm import extensions as tm_ext
    game = _tm_participant(db, game_id, current_user)
    player = _tm_actor(game, current_user, faction)
    gv = game.game_variables or {}
    out = tm_ext.options(gv, game.current_turn or 1, player)
    nm = lambda sid: (deck_engine._tm_board_def()["spaces"].get(sid) or {}).get("name", sid)
    ld = deck_engine._tm_board_def()["leaders"]
    out["canary"] = [dict(x, leader_name=(ld.get(x["leader"]) or {}).get("name", x["leader"]), from_name=nm(x["from"]),
                          to_names={t: nm(t) for t in x["to"]}) for x in out["canary"]]
    return out


@router.post("/games/{game_id}/tm/spain-extend")
def tm_spain_extend(
    game_id: int, data: _SpainExtendIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """11.0, 16.3, 20.9: Spain extends its impulse by moving a Castilian leader to a
    Canary port at no cost, or by the extra Mesta roll; either ends the impulse."""
    game = _tm_participant(db, game_id, current_user)
    player = _tm_actor(game, current_user, faction)
    if game.status != "active":
        raise HTTPException(400, "Game is not active")
    pl = next((p for p in game.players if p.faction == player), None)
    if pl is None or player != "spain":
        raise HTTPException(400, "Only Spain extends its impulse this way (11.0)")
    try:
        rep = deck_engine.tm_spain_extend(db, game, pl, data.kind, current_user.id, current_user.display_name,
                                          leader=data.leader, to=data.to)
    except ValueError as e:
        db.rollback()
        raise HTTPException(400, str(e))
    db.commit()
    return rep


@router.get("/games/{game_id}/tm/actions")
def tm_actions_menu(
    game_id: int, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """The actions of this player's impulse (castle/games/tm/actions.py): costs, what may be done, the choices."""
    game = _tm_participant(db, game_id, current_user)
    player = _tm_actor(game, current_user, faction)
    return _tm_menu(db, game, player, current_user)


def _tm_menu(db: Session, game, player: str, user=None) -> dict:
    """The action menu, with the last action this player may still undo (games/tm/undo.py)."""
    from ..games.tm import actions as tm_actions
    from ..games.tm import undo as tm_undo
    gv, turn = game.game_variables or {}, game.current_turn or 1
    out = tm_actions.menu(gv, turn, player)
    out["undo"] = tm_undo.offer(gv, turn, player)
    if (out["undo"] or {}).get("card") and not alone_since(db, game.id, out["undo"]["card"]["instance_id"]):
        out["undo"] = None               # tm_actions_undo would refuse it
    busy = _tm_busy(game, user) if user is not None else None
    if busy:                                          # 11.1; the other stacks of a Naval Move still sail (16.1)
        gather = (gv.get("tm_engagement") or {}).get("step") == "n_gather"
        for row in out.get("actions") or []:
            if not (gather and row.get("key") == "naval_move"):
                row["why_not"] = busy
    gate = deck_engine.tm_gate(gv, turn) or {}         # what _tm_moment_guard would refuse (audit 4, CORG-6)
    if gate.get("next") == player and gate.get("kind") == "action" and user is not None and not acting.is_moderator(game, user.id):
        for row in out.get("actions") or []:
            row["why_not"] = row.get("why_not") or deck_engine.tm_moment_problem(gv, turn)
    return out


class _CosKeepIn(BaseModel):
    keep: int


@router.post("/games/{game_id}/cos/keep-offer")
def cos_keep_offer(
    game_id: int, body: _CosKeepIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Castles of Sand, 1110 set-up: keep one of the set's two cards; the other
    goes back face down to its deck (Scenario Guide 2019, 8.3)."""
    from ..games.cos import decks as COSD
    game = _game_or_404(db, game_id)
    if game.game_type_code != "cos":
        raise HTTPException(400, "Only in Castles of Sand")
    player = _get_player(db, game_id, current_user.id, faction)
    try:
        res = COSD.keep_offer(db, game, player.faction, body.keep)
    except ValueError as e:
        raise HTTPException(400, str(e))
    kept = db.get(castle_models.CastleGameCardInstance, body.keep)
    # Daniel Hartsig, 18 Dec 2026: the card kept is secret from the others; the
    # journal says only that the choice is made
    deck_engine._log(db, game.id, game.current_turn or 1, current_user.id, current_user.display_name,
                     "cos_offer_kept", {"faction": player.faction})
    if res["dealt"] is not None:
        deck_engine._log(db, game.id, game.current_turn or 1, current_user.id, current_user.display_name,
                         "cos_deal_1110", res["dealt"])
    db.commit()
    return {"kept": kept.card.name if kept else None, "returned": res["returned"], "dealt": res["dealt"] is not None}


class _CosBoardIn(BaseModel):
    ops: List[dict]


@router.post("/games/{game_id}/cos/board")
def cos_board_ops(
    game_id: int, body: _CosBoardIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Castles of Sand: place, move, flip or take off pieces on the boards.

    The operations are applied by the server, one by one, to the board as it is
    now (games/cos/board.py), so two players moving pieces at the same time do
    not undo each other. An operation on a piece that is gone is refused alone."""
    import copy as _copy
    from ..games.cos import board as COSB
    from .games import _assert_participant
    game = db.query(castle_models.CastleGame).filter(
        castle_models.CastleGame.id == game_id).with_for_update().first()
    if not game:
        raise HTTPException(404, "Game not found")
    if game.game_type_code != "cos":
        raise HTTPException(400, "Only in Castles of Sand")
    _assert_participant(game, current_user)
    gv = _copy.deepcopy(game.game_variables or {})
    try:
        st, lines, refused = COSB.apply_ops(gv, body.ops)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if st != COSB.state(gv):
        gv[COSB.KEY] = st
        game.game_variables = gv
        if lines:
            deck_engine._log(db, game.id, game.current_turn or 1, current_user.id, current_user.display_name,
                             "cos_board", {"faction": faction, "lines": lines[:12], "more": max(0, len(lines) - 12)})
        db.commit()
    return {"board": st, "refused": refused}


class _CosRelIn(BaseModel):
    ops: List[dict]


def _cos_locked(db: Session, game_id: int, current_user) -> castle_models.CastleGame:
    """The CoS game row, locked for the change, and the caller a participant."""
    from .games import _assert_participant
    game = db.query(castle_models.CastleGame).filter(
        castle_models.CastleGame.id == game_id).with_for_update().first()
    if not game:
        raise HTTPException(404, "Game not found")
    if game.game_type_code != "cos":
        raise HTTPException(400, "Only in Castles of Sand")
    _assert_participant(game, current_user)
    return game


@router.post("/games/{game_id}/cos/relations")
def cos_relations_ops(
    game_id: int, body: _CosRelIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Castles of Sand: change the Relationship Board (set a relation, add or
    take off a check marker, truces, alliances and vassals). Rivalries and the
    caps from religions follow by themselves (games/cos/relations.py)."""
    import copy as _copy
    from ..games.cos import relations as COSR
    game = _cos_locked(db, game_id, current_user)
    gv = _copy.deepcopy(game.game_variables or {})
    try:
        st, lines, refused = COSR.apply_ops(gv, body.ops)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if st != COSR.state(gv):
        gv[COSR.KEY] = st
        game.game_variables = gv
        deck_engine._log(db, game.id, game.current_turn or 1, current_user.id, current_user.display_name,
                         "cos_relations", {"faction": faction, "lines": lines[:20], "more": max(0, len(lines) - 20)})
        db.commit()
    return {"relations": st, "refused": refused}


def _cos_rel_done(game, cos: dict) -> bool:
    """Whether this interim's checks are rolled. Games before 24 Dec 2026 rolled
    them once a year and noted only the year (rel_year_end)."""
    turn, t = game.current_turn or 1, int(cos.get("turn_in_year") or 1)
    return cos.get("rel_resolved") == [turn, t] or (t == 6 and cos.get("rel_year_end") == turn)


@router.post("/games/{game_id}/cos/relations/resolve")
@router.post("/games/{game_id}/cos/relations/year-end", include_in_schema=False)      # pages loaded before 24 Dec 2026
def cos_relations_resolve(
    game_id: int, faction: Optional[str] = Query(None), again: bool = Query(False),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Castles of Sand, Resolve Relations: in every interim, after the
    Bureaucratic Upkeep, every check marker is rolled (2d6) by the server, once."""
    import copy as _copy
    from ..games.cos import relations as COSR
    game = _cos_locked(db, game_id, current_user)
    gv = _copy.deepcopy(game.game_variables or {})
    cos = gv.setdefault("cos", {})
    turn, t = game.current_turn or 1, int(cos.get("turn_in_year") or 1)
    if not again:
        if cos.get("stage") != "interim":
            raise HTTPException(409, "Relations are resolved in the interim, after the Bureaucratic Upkeep")
        if _cos_rel_done(game, cos):
            raise HTTPException(409, "The relations of this interim are already resolved")
    rng = rng_for(db, game)
    st, lines, rolls = COSR.resolve(gv, lambda why: rng.dice(2, 6, why=why))
    gv[COSR.KEY] = st
    cos["rel_resolved"] = [turn, t]
    game.game_variables = gv
    deck_engine._log(db, game.id, turn, current_user.id, current_user.display_name,
                     "cos_relations_resolved", {"faction": faction, "turn": t, "lines": lines, "rolls": rolls})
    db.commit()
    return {"relations": st, "lines": lines, "rolls": rolls}


@router.get("/games/{game_id}/cos/relations/board")
def cos_relations_board(
    game_id: int, db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """The whole Relationship Board with what the server works out for each
    row: the cap on every cell and the Political VP count of positive relations."""
    from ..games.cos import relations as COSR
    game = _game_or_404(db, game_id)
    if game.game_type_code != "cos":
        raise HTTPException(400, "Only in Castles of Sand")
    st = COSR.state(game.game_variables or {})
    cos = (game.game_variables or {}).get("cos") or {}
    caps = {a: {b: COSR.limit(st, a, b)[0] for b in COSR.EVERYONE if b != a} for a in COSR.POWERS}
    return {"rows": COSR.POWERS, "majors": COSR.MAJORS, "cols": COSR.EVERYONE,
            "groups": {"major": COSR.MAJORS, "minor": COSR.MINORS, "intervening": COSR.INTERVENING, "religion": COSR.RELIGIONS},
            "labels": COSR.LABELS, "state": st, "caps": caps,
            "summary": {a: COSR.summary(st, a) for a in COSR.POWERS},
            "interim": cos.get("stage") == "interim", "resolved": _cos_rel_done(game, cos)}


@router.get("/games/{game_id}/cos/relations/effects")
def cos_relations_effects(
    game_id: int, a: str = Query(...), b: str = Query(...),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """What a's relation with b means now (friend or foe, aggression, truce,
    trade, alliance, reactions, limits)."""
    from ..games.cos import relations as COSR
    game = _game_or_404(db, game_id)
    if game.game_type_code != "cos":
        raise HTTPException(400, "Only in Castles of Sand")
    if a not in COSR.EVERYONE or b not in COSR.EVERYONE:
        raise HTTPException(400, "Unknown power")
    return COSR.effects(COSR.state(game.game_variables or {}), a, b)


class _CosTreasuryIn(BaseModel):
    power: str
    value: int = Field(..., ge=0, le=99999)


@router.post("/games/{game_id}/cos/treasury")
def cos_treasury(
    game_id: int, body: _CosTreasuryIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Castles of Sand: set a power's treasury (econ), shown on its faction board."""
    import copy as _copy
    from ..games.cos import setup as COS
    from .games import _assert_participant
    game = db.query(castle_models.CastleGame).filter(
        castle_models.CastleGame.id == game_id).with_for_update().first()
    if not game:
        raise HTTPException(404, "Game not found")
    if game.game_type_code != "cos":
        raise HTTPException(400, "Only in Castles of Sand")
    _assert_participant(game, current_user)
    if body.power not in COS.ORDER:
        raise HTTPException(400, f"No power {body.power!r}")
    gv = _copy.deepcopy(game.game_variables or {})
    cos = gv.setdefault("cos", {})
    tr = cos.setdefault("treasury", {})
    before = tr.get(body.power)
    if before != body.value:
        tr[body.power] = body.value
        game.game_variables = gv
        deck_engine._log(db, game.id, game.current_turn or 1, current_user.id, current_user.display_name,
                         "cos_treasury", {"faction": faction, "power": body.power, "before": before, "after": body.value})
        db.commit()
    return {"treasury": tr}


class _CosYearIn(BaseModel):
    action: str        # bid | pick | main | reveal | neutralize | let | go_on | act | next | pass | end_interim | refresh | cp | ruling | option | end_pass_time | step | offboard | setup | token
    n: Optional[int] = None                      # bid: CP; cp: the change (+/-)
    ruling: Optional[int] = None                 # bid: CP for the Ruling Player (optional rule)
    swap_with: Optional[str] = None              # pick
    to: Optional[int] = None                     # pick: a position (Initiative option 1)
    key: Optional[str] = None                    # option; neutralize: cp | gift
    value: Union[bool, str, None] = None         # option
    card: Optional[int] = None                   # main: the card instance put face down; neutralize, let: the card
    council: Optional[str] = None                # act, refresh
    on: Optional[str] = None                     # act: the minor power the council token goes on
    why: Optional[str] = Field(None, max_length=200)   # cp


def _cos_seat(game, user_id: int, faction: Optional[str]):
    """The caller's seat as a major power; or, for the moderator naming it in
    ?faction=, that power's (he acts for its player: castle/acting.py)."""
    seats = [p for p in game.players if p.user_id == user_id and p.status == "confirmed" and p.faction != "moderator"]
    if faction:
        seats = [p for p in seats if p.faction == faction]
        if not seats:
            s = acting.seat_of(game, user_id, faction)
            seats = [s] if s is not None else []
    if not seats:
        raise HTTPException(403, "You do not play this power")
    if len(seats) > 1:
        raise HTTPException(400, "You play several powers: say which (?faction=)")
    return seats[0]


def _cos_card_view(inst) -> Optional[dict]:
    if not inst:
        return None
    return {"id": inst.id, "name": inst.card.name, "cp": inst.card.ops_value, "description": inst.card.description}


@router.post("/games/{game_id}/cos/year")
def cos_year(
    game_id: int, body: _CosYearIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Castles of Sand: the year (games/cos/year.py). The bids and the face-down
    Main Events stay secret until they are revealed; the rest is public."""
    import copy as _copy
    from ..games.cos import setup as COS, year as YEAR, decks as COSD
    game = _cos_locked(db, game_id, current_user)
    gv = _copy.deepcopy(game.game_variables or {})
    seated = [p.faction for p in game.players if p.faction in COS.ORDER and p.status == "confirmed"]
    act = body.action
    me = None if act in ("end_interim", "end_pass_time", "option", "step", "offboard", "setup", "token", "go_on") \
        else _cos_seat(game, current_user.id, faction)
    f = me.faction if me else faction
    turn = game.current_turn or 1
    log = lambda t, d: deck_engine._log(db, game.id, turn, current_user.id, current_user.display_name, t, d)
    card = None
    try:
        if act == "bid":
            lines, bids = YEAR.bid(gv, f, body.n if body.n is not None else -1, seated, body.ruling,
                                   lambda c, s: rng_for(db, game).dice(c, s, why="CoS pass time"))
            log("cos_bid", {"faction": f})
            if bids is not None:
                c = gv["cos"]
                log("cos_bids_revealed", {"bids": bids, "queue": (c.get("picks") or {}).get("queue"), "lines": lines[1:],
                                          "ruling_bids": c.get("ruling_bids"), "pass_time": c.get("pass_time")})
        elif act == "pick":
            lines = YEAR.pick(gv, f, body.swap_with, seated, body.to)
            log("cos_order_pick", {"faction": f, "swap_with": body.swap_with, "to": body.to, "lines": lines,
                                   "order": gv["cos"]["order"] if gv["cos"]["stage"] != "order" else None})
        elif act == "main":
            inst = db.get(castle_models.CastleGameCardInstance, body.card or 0)
            if not inst or inst.game_id != game.id or inst.state != "in_hand" or inst.held_by_player_id != me.id \
                    or inst.deck_type != "main":
                raise ValueError("Choose a Main Event card in your hand")
            from ..games.cos import vp as COSV
            printed = int(inst.card.ops_value or 0)
            cp = COSV.main_cp(f, printed)              # Feudal Economy halves, Bureaucratic Administration doubles
            lines = YEAR.choose_main(gv, f, inst.id, cp, seated)
            log("cos_main_chosen", {"faction": f, "cp": cp, "printed": printed,
                                    "rule": COSV.MAIN_CP_RULE.get(f) if cp != printed else None, "lines": lines})
        elif act == "reveal" and (gv.get("cos") or {}).get("dominant") not in seated:
            proxy = YEAR.reveal_proxy(gv, seated)
            inst = COSD.flip_top(db, game, "main")
            card = _cos_card_view(inst)
            name = COS.LABELS.get(proxy, proxy)
            lines = [f"{name} is a proxy: " + (f"the top Main Event card is {inst.card.name}" if inst
                                               else "the Main Event deck is empty")]
            log("cos_main_revealed", {"faction": proxy, "card": card, "proxy": True, "by": f,
                                      "unique": bool(inst and inst.state == "removed"),
                                      "stays": bool(inst and inst.state == "in_play")})
            lines += _cos_revealed(gv, inst, seated, log)
        elif act == "reveal":
            iid = YEAR.reveal(gv, f)
            inst = db.get(castle_models.CastleGameCardInstance, iid) if iid else None
            if inst and inst.state == "in_hand" and inst.held_by_player_id == me.id:
                inst.state = COSD.played_to(inst.card)
                inst.held_by_player_id = None
                card = _cos_card_view(inst)
                lines = [f"{COS.LABELS.get(f, f)} reveals {inst.card.name}"]
            else:
                inst = None
                lines = [f"{COS.LABELS.get(f, f)} has no face-down Main Event to reveal"]
            log("cos_main_revealed", {"faction": f, "card": card, "unique": bool(card and inst.state == "removed"),
                                      "stays": bool(card and inst.state == "in_play")})
            lines += _cos_revealed(gv, inst, seated, log)
        elif act == "act":
            lines, cost = YEAR.act(gv, f, body.council, body.on)
            log("cos_council", {"faction": f, "council": body.council, "cost": cost, "on": body.on, "lines": lines})
        elif act == "pass":
            lines = YEAR.pass_(gv, f, seated)
            log("cos_pass", {"faction": f, "lines": lines})
            lines += _cos_proxies(gv, seated, log)
        elif act == "next":
            lines = YEAR.next_(gv, f)
            log("cos_pass", {"faction": f, "lines": lines})
            lines += _cos_proxies(gv, seated, log)
        elif act == "neutralize":
            lines, iid = YEAR.neutralize(gv, f, body.key or "", body.card, seated)
            inst = db.get(castle_models.CastleGameCardInstance, iid) if iid else None
            if inst is not None and inst.game_id == game.id and inst.state in ("in_play", "removed"):
                inst.state, inst.held_by_player_id = "discarded", None      # a unique one too: its event was not resolved
                from ..games.cos import timers as COST
                COST.set_timer(gv, inst.id, inst.card.name, None)
            log("cos_neutralize", {"faction": f, "how": body.key, "lines": lines})
            lines += _cos_proxies(gv, seated, log)
        elif act == "let":
            lines = YEAR.let_it_be(gv, f, body.card)
            log("cos_neutralize", {"faction": f, "how": None, "lines": lines})
            lines += _cos_proxies(gv, seated, log)
        elif act == "go_on":
            if not acting.is_moderator(game, current_user.id):
                raise HTTPException(403, "Only the moderator goes on without an answer")
            lines = YEAR.close_question(gv)
            log("cos_neutralize", {"how": None, "lines": lines})
            lines += _cos_proxies(gv, seated, log)
        elif act == "ruling":
            lines = YEAR.pass_ruling(gv, f, seated)
            log("cos_ruling", {"faction": f, "to": gv["cos"].get("ruling"), "lines": lines})
        elif act == "token":
            if not acting.is_moderator(game, current_user.id):
                raise HTTPException(403, "Only the moderator moves a token by hand")
            lines = YEAR.set_token(gv, body.key or "", str(body.value or ""), seated)
            log("cos_ruling", {"by_hand": True, "lines": lines})
            lines += _cos_proxies(gv, seated, log)
        elif act == "option":
            lines = YEAR.set_option(gv, body.key or "", body.value)
            log("cos_option", {"faction": faction, "key": body.key, "value": body.value, "lines": lines})
        elif act == "step":
            lines, on = YEAR.toggle_step(gv, body.n if body.n is not None else -1)
            log("cos_interim_step", {"faction": faction, "step": body.n, "done": on, "lines": lines})
        elif act == "setup":
            from ..games.cos import board as COSB
            lines, on = COSB.toggle_setup(gv, body.n if body.n is not None else -1)
            log("cos_setup_item", {"faction": faction, "item": body.n, "done": on, "lines": lines})
        elif act == "offboard":
            lines, res = YEAR.offboard(gv, lambda c, s: rng_for(db, game).dice(c, s, why="CoS off-board support"))
            log("cos_offboard", {"results": res, "lines": lines})
        elif act == "end_pass_time":
            from ..games.cos import relations as COSR
            long_pass = (gv.get("cos", {}).get("pass_time") or {}).get("kind") == "long"
            lines = YEAR.end_pass_time(gv)
            # short: "Advance all timers 6 times"; long: "Remove all alliances and timers"
            lines += COSR.long_peace(gv) if long_pass else COSR.advance_timers(gv, 6)
            from ..games.cos import timers as COST
            lines += COST.remove_all(gv) if long_pass else COST.tick(gv, _cos_in_play(db, game), 6)
            # "I will add a victory check in the Pass Time section" (Daniel Hartsig, 4 Dec 2026):
            # the peace ends with the full check, as a Year End does
            win = _cos_victory(gv, year_end=True)
            if win and not gv["cos"].get("winner"):
                gv["cos"]["winner"] = {**win, "year": turn, "turn": "pass_time"}
                lines.append("Victory: " + (COS.LABELS.get(win["power"], "?") + ", " if win.get("power") else "") + win["how"])
            log("cos_peace_end", {"lines": lines})
            if gv["cos"].get("winner", {}).get("turn") == "pass_time":
                log("cos_victory", gv["cos"]["winner"])
        elif act == "end_interim":
            from ..games.cos import relations as COSR
            t = gv.get("cos", {}).get("turn_in_year")
            if int(t or 1) == 6 and gv["cos"].get("rel_year_end") != turn:      # else: rolled with the year's, as until 24 Dec 2026
                lines = COSR.year_end_checks(gv)
            else:
                lines = []
            lines = YEAR.end_interim(gv, seated) + lines
            # Progress Timers, every interim: the truce timers tick down (Daniel Hartsig, 4 Dec 2026)
            lines += COSR.advance_timers(gv)
            from ..games.cos import timers as COST
            lines += COST.tick(gv, _cos_in_play(db, game))       # the cards' timers (Daniel Hartsig, 18 Dec 2026)
            log("cos_interim_end", {"turn": t, "lines": lines})
            # A WIN box wins at once; more than 20 VP and the most, only at the
            # year's end (turn 6, Year End, step 5, after the relations)
            win = _cos_victory(gv, year_end=int(t or 1) >= 6)
            if win and not gv["cos"].get("winner"):
                gv["cos"]["winner"] = {**win, "year": turn, "turn": t}
                lines.append("Victory: " + (COS.LABELS.get(win["power"], "?") + ", " if win.get("power") else "") + win["how"])
                log("cos_victory", gv["cos"]["winner"])
        elif act == "refresh":
            stage = gv.get("cos", {}).get("stage")
            lines = YEAR.refresh_council(gv, f, body.council)
            log("cos_council_refresh", {"faction": f, "council": body.council,
                                        "cost": YEAR.UPKEEP_REFRESH if stage == "interim" else YEAR.REFRESH_COST})
        elif act == "cp":
            d = body.n
            if not isinstance(d, int) or d == 0 or abs(d) > 999:
                raise ValueError("Change the CP by a whole number")
            cos = gv.setdefault("cos", {})
            before = int(cos.setdefault("cp", {}).get(f, 0))
            if before + d < 0:
                raise ValueError(f"{COS.LABELS.get(f, f)} has {before} CP")
            cos["cp"][f] = before + d
            lines = [f"{COS.LABELS.get(f, f)}: {before} → {before + d} CP"]
            log("cos_cp", {"faction": f, "before": before, "after": before + d, "why": (body.why or "").strip() or None})
            lines += _cos_proxies(gv, seated, log)            # who no longer has 20 CP is not waited for
        else:
            raise ValueError(f"Unknown action {act!r}")
    except ValueError as e:
        raise HTTPException(400, str(e))
    game.game_variables = gv
    db.commit()
    return {"cos": YEAR.public_copy(gv), "lines": lines, "card": card,
            "mine": _cos_mine(db, gv, f) if f else None}


def _cos_revealed(gv: dict, inst, seated, log) -> list:
    """The turn's Main Event is face up: its timer if it stays on the table, the question of
    whether anyone neutralizes it, and then the proxies."""
    from ..games.cos import year as YEAR, decks as COSD, timers as COST
    lines = []
    if inst is not None:
        lines += COST.start(gv, inst) + YEAR.main_revealed(gv, COSD.brief(inst), seated)
    return lines + _cos_proxies(gv, seated, log)


def _cos_proxies(gv: dict, seated, log) -> list:
    """Proxies that come up as the active player pass at once."""
    from ..games.cos import year as YEAR
    lines = YEAR.proxies(gv, seated)
    if lines:
        log("cos_pass", {"proxy": True, "lines": lines})
    return lines


def _cos_scores(gv: dict) -> dict:
    from ..games.cos import vp as COSV, relations as COSR
    st = COSR.state(gv)
    return COSV.compute(gv, {p: COSR.summary(st, p)["positive"] for p in COSV.TRACKS})


def _cos_civil_war_line(name: str, short: int) -> str:
    return (f"{name} cannot pay {short} econ: the treasury stops at 0 and {name} suffers CIVIL WAR "
            "(Guidebook, Civil War: resolve it on the board)")


def _cos_victory(gv: dict, year_end: bool = True):
    from ..games.cos import vp as COSV
    return COSV.victory(_cos_scores(gv), year_end=year_end)


class _CosVpIn(BaseModel):
    power: str
    field: str                                    # titles | routes | majority | mission | policy
    value: Union[int, str, None] = None


@router.get("/games/{game_id}/cos/vp")
def cos_vp(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Castles of Sand: each power's VP on its own tracks (games/cos/vp.py), the
    political count taken from the Relationship Board, and who would win now."""
    from ..games.cos import vp as COSV
    game = _game_or_404(db, game_id)
    if game.game_type_code != "cos":
        raise HTTPException(400, "Only in Castles of Sand")
    gv = game.game_variables or {}
    scores = _cos_scores(gv)
    return {"scores": scores, "tracks": COSV.TRACKS, "religion": COSV.RELIGION,
            "policies": {p: [{"name": n, "text": t} for n, t in v] for p, v in COSV.POLICIES.items()},
            "main_cp": COSV.MAIN_CP_RULE, "leader": COSV.victory(scores), "winner": (gv.get("cos") or {}).get("winner")}


@router.post("/games/{game_id}/cos/vp")
def cos_vp_set(
    game_id: int, body: _CosVpIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Change one count on a power's VP tracks (titles, route bonuses, majority
    locations, mission VP) or its policy. Political VP is counted, not set."""
    import copy as _copy
    from ..games.cos import vp as COSV
    game = _cos_locked(db, game_id, current_user)
    gv = _copy.deepcopy(game.game_variables or {})
    try:
        before, after = COSV.set_input(gv, body.power, body.field, body.value)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if before != after:
        game.game_variables = gv
        deck_engine._log(db, game.id, game.current_turn or 1, current_user.id, current_user.display_name,
                         "cos_vp", {"faction": faction, "power": body.power, "field": body.field,
                                    "label": COSV.INPUT_LABEL.get(body.field, "Policy"), "before": before, "after": after,
                                    "total": _cos_scores(gv)[body.power]["total"]})
        db.commit()
    return _cos_scores(gv)[body.power]


def _cos_mine(db, gv, f) -> dict:
    from ..games.cos import year as YEAR
    m = YEAR.mine(gv, f)
    main = m.get("main")
    inst = db.get(castle_models.CastleGameCardInstance, main["id"]) if main else None
    return {"bid": m.get("bid"), "ruling_bid": m.get("ruling_bid"), "main": _cos_card_view(inst)}


@router.get("/games/{game_id}/cos/year/mine")
def cos_year_mine(
    game_id: int, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """What only this power sees of the year: its bid (until the bids are
    revealed) and its face-down Main Event."""
    game = _game_or_404(db, game_id)
    if game.game_type_code != "cos":
        raise HTTPException(400, "Only in Castles of Sand")
    me = _cos_seat(game, current_user.id, faction)
    return _cos_mine(db, game.game_variables or {}, me.faction)


class _CosDiceIn(BaseModel):
    kind: str
    n: int = 1
    why: Optional[str] = Field(None, max_length=200)


@router.post("/games/{game_id}/cos/dice")
def cos_dice(
    game_id: int, body: _CosDiceIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Castles of Sand: roll the game's own dice (games/cos/battle.py), by the server."""
    from ..games.cos import battle as COSBT
    game = _cos_locked(db, game_id, current_user)
    rng = rng_for(db, game)
    why = (body.why or "").strip() or None
    try:
        r = COSBT.roll(body.kind, body.n, lambda c, s: rng.dice(c, s, why=f"CoS {body.kind}: {why or ''}"))
    except ValueError as e:
        raise HTTPException(400, str(e))
    r["text"] = COSBT.describe(r)
    deck_engine._log(db, game.id, game.current_turn or 1, current_user.id, current_user.display_name,
                     "cos_dice", {"faction": faction, "kind": body.kind, "label": COSBT.KIND_LABEL[body.kind],
                                  "n": body.n, "text": r["text"], "why": why})
    db.commit()
    return r


def _cos_in_play(db, game) -> List[int]:
    return [i.id for i in db.query(castle_models.CastleGameCardInstance)
            .filter_by(game_id=game.id, state="in_play").all()]


class _CosNoblesIn(BaseModel):
    ops: List[dict]


@router.post("/games/{game_id}/cos/nobles")
def cos_nobles(
    game_id: int, body: _CosNoblesIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Castles of Sand: the Noble boards. With the real cards (games/cos/noble_cards.py): a
    noble into a slot, a card onto a noble and off it, a noble disbanded or moved, the open
    hands of the powers without a player. By hand (games/cos/nobles.py): a noble, an
    adjustment, a note. Any participant, everything in the journal; a card of a hand only
    by its player (or the moderator for him)."""
    import copy as _copy
    from ..games.cos import nobles as COSN, noble_cards as COSNC
    game = _cos_locked(db, game_id, current_user)
    if not body.ops or len(body.ops) > 50:
        raise HTTPException(400, "Send 1 to 50 operations")
    gv = _copy.deepcopy(game.game_variables or {})
    me = None
    if faction and faction != "moderator":
        try:
            me = _cos_seat(game, current_user.id, faction).faction
        except HTTPException:
            me = None
    lines, refused = [], []
    COSNC.deal_npp_hands(db, game, gv)
    for op in body.ops:
        if isinstance(op, dict) and op.get("op") in COSNC.OPS:
            step = _copy.deepcopy(gv)                  # a refused operation leaves nothing half done
            try:
                with db.begin_nested():
                    done = COSNC.apply(db, game, step, op, me)
                gv, lines = step, lines + done
            except ValueError as e:
                refused.append(str(e))
            continue
        try:
            st, done, no = COSN.apply_ops(gv, [op])
        except ValueError as e:
            raise HTTPException(400, str(e))
        gv[COSN.KEY], lines, refused = st, lines + done, refused + no
    if lines:
        game.game_variables = gv
        deck_engine._log(db, game.id, game.current_turn or 1, current_user.id, current_user.display_name,
                         "cos_nobles", {"faction": faction, "lines": lines[:20], "more": max(0, len(lines) - 20)})
    db.commit()
    now = game.game_variables or {}
    return {"nobles": now.get(COSN.KEY) or {}, "lines": lines, "refused": refused,
            "npp_hands": (now.get("cos") or {}).get("npp_hands") or {}, "board": now.get("cos_board")}


class _CosTimerIn(BaseModel):
    instance_id: int
    left: Optional[int] = None                    # None: take the timer off


@router.post("/games/{game_id}/cos/timer")
def cos_timer(
    game_id: int, body: _CosTimerIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Castles of Sand: start, change or take off the timer of a card in Ongoing
    Events (games/cos/timers.py); it ticks in every interim."""
    import copy as _copy
    from ..games.cos import timers as COST
    game = _cos_locked(db, game_id, current_user)
    inst = db.get(castle_models.CastleGameCardInstance, body.instance_id)
    if inst is None or inst.game_id != game.id or inst.state != "in_play":
        raise HTTPException(400, "Only a card in play has a timer")
    gv = _copy.deepcopy(game.game_variables or {})
    try:
        lines = COST.set_timer(gv, inst.id, inst.card.name, body.left)
    except ValueError as e:
        raise HTTPException(400, str(e))
    game.game_variables = gv
    if lines:
        deck_engine._log(db, game.id, game.current_turn or 1, current_user.id, current_user.display_name,
                         "cos_timer", {"faction": faction, "lines": lines})
    db.commit()
    return {"timers": gv.get(COST.KEY) or {}, "lines": lines}


class _CosBattleIn(BaseModel):
    action: str                                   # open | pair | pick | boxes | roll | next | end
    where: Optional[str] = None
    attackers: Optional[List[str]] = None
    defenders: Optional[List[str]] = None
    fortified: bool = False
    tactic: Optional[str] = None
    units: Optional[int] = None
    noble: Optional[str] = Field(None, max_length=80)
    note: Optional[str] = Field(None, max_length=200)
    result: Optional[str] = Field(None, max_length=200)
    detail: Optional[List[dict]] = None           # pick: the committed units, one row per kind
    adv: int = 0                                  # pick: advantage dice (noble, fortification, port)
    gift: int = 0                                 # pick: dice granted to the opponent (a negative noble)
    shields: str = "shatters"                     # pick: what the shields cancel first
    foraging: bool = False                        # pick: the stack has a Foraging token
    pairs: Optional[List[dict]] = None            # pair: [{attackers: [...], defenders: [...]}] (Pair Off)
    power: Optional[str] = None                   # pick, boxes: the stack's power (one you play or manage)
    managers: Optional[Dict[str, str]] = None     # open: {power with no player: the player's power managing it}
    boxes: Optional[Dict[str, int]] = None        # boxes: {reserve, routed, pursuing}


@router.post("/games/{game_id}/cos/battle")
def cos_battle(
    game_id: int, body: _CosBattleIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Castles of Sand: a battle's engagements, each side's tactic picked in
    secret and revealed together (games/cos/battle.py)."""
    import copy as _copy
    from ..games.cos import setup as COS, battle as COSBT
    game = _cos_locked(db, game_id, current_user)
    gv = _copy.deepcopy(game.game_variables or {})
    seated = [p.faction for p in game.players if p.faction in COS.ORDER and p.status == "confirmed"]
    log = lambda t, d: deck_engine._log(db, game.id, game.current_turn or 1, current_user.id,
                                        current_user.display_name, t, d)
    rec = None
    try:
        if body.action == "open":
            lines = COSBT.open_battle(gv, body.where, body.attackers or [], body.defenders or [], body.fortified,
                                      managers=body.managers, seated=seated, opener=faction)
            b = gv["cos_battle"]
            log("cos_battle_open", {"faction": faction, "where": b["where"], "attackers": b["attackers"],
                                    "defenders": b["defenders"], "fortified": b["fortified"],
                                    "managers": b.get("managers") or {}})
        elif body.action == "pair":
            me = _cos_seat(game, current_user.id, faction)
            bt = gv.get("cos_battle") or {}
            att = me.faction if me.faction in (bt.get("attackers") or []) else next(
                (f for f in bt.get("attackers") or [] if COSBT.manager_of(bt, f) == me.faction), me.faction)
            lines = COSBT.set_pairs(gv, att, body.pairs)
            log("cos_battle_pairs", {"faction": me.faction, "where": gv["cos_battle"]["where"],
                                     "engagement": gv["cos_battle"]["engagement"], "pairs": gv["cos_battle"]["pairs"]})
        elif body.action == "pick":
            me = _cos_seat(game, current_user.id, faction)
            stack = _cos_stack_power(gv, me.faction, body.power)
            lines, rec = COSBT.pick(gv, stack, body.tactic, body.units if body.units is not None else 0,
                                    body.noble, body.note, seated, body.detail, body.adv, body.gift, body.shields,
                                    body.foraging)
            log("cos_tactic_in", {"faction": stack, "engagement": gv["cos_battle"]["engagement"]})
            if rec:
                log("cos_tactics_revealed", {"where": gv["cos_battle"]["where"], **rec})
        elif body.action == "boxes":
            me = _cos_seat(game, current_user.id, faction)
            stack = _cos_stack_power(gv, me.faction, body.power)
            lines = COSBT.set_boxes(gv, stack, body.boxes or {}, body.note or "")
            log("cos_battle_boxes", {"faction": stack, "where": gv["cos_battle"]["where"],
                                     **gv["cos_battle"]["boxes"][stack]})
        elif body.action == "roll":
            rng = rng_for(db, game)
            lines, res = COSBT.resolve(gv, lambda c, s: rng.dice(c, s, why="CoS engagement"))
            rec = gv["cos_battle"]["revealed"]
            log("cos_engagement_rolled", {"where": gv["cos_battle"]["where"], "engagement": gv["cos_battle"]["engagement"],
                                          "lines": lines, "result": res})
        elif body.action == "next":
            lines = COSBT.next_engagement(gv)
            log("cos_battle_next", {"where": gv["cos_battle"]["where"], "engagement": gv["cos_battle"]["engagement"]})
        elif body.action == "end":
            lines = COSBT.end_battle(gv, body.result)
            log("cos_battle_end", {"where": gv["cos_battle"]["where"], "result": gv["cos_battle"].get("result")})
        else:
            raise ValueError(f"Unknown action {body.action!r}")
    except ValueError as e:
        raise HTTPException(400, str(e))
    game.game_variables = gv
    db.commit()
    return {"battle": gv.get("cos_battle"), "lines": lines, "revealed": rec}


def _cos_stack_power(gv: dict, mine: str, power: Optional[str]) -> str:
    """The stack a player acts for in a battle: their own power, or one they manage."""
    from ..games.cos import battle as COSBT
    if not power or power == mine:
        return mine
    b = gv.get("cos_battle") or {}
    if COSBT.manager_of(b, power) != mine:
        raise HTTPException(403, f"{COSBT._label(mine)} does not manage {COSBT._label(power)} in this battle")
    return power


@router.get("/games/{game_id}/cos/battle/mine")
def cos_battle_mine(
    game_id: int, faction: Optional[str] = Query(None), power: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """This power's tactic for the engagement, until it is revealed."""
    from ..games.cos import battle as COSBT
    game = _game_or_404(db, game_id)
    if game.game_type_code != "cos":
        raise HTTPException(400, "Only in Castles of Sand")
    me = _cos_seat(game, current_user.id, faction)
    stack = _cos_stack_power(game.game_variables or {}, me.faction, power)
    return {"pick": COSBT.my_pick(game.game_variables or {}, stack),
            "tactics": COSBT.TACTICS, "text": COSBT.TACTIC_TEXT}


class _CosMoveIn(BaseModel):
    action: str                                   # roll | step | end | medium | split | merge
    move: Optional[int] = None
    stack: Optional[str] = Field(None, max_length=80)
    kind: Optional[str] = None
    force_march: bool = False
    foraging: bool = False
    mp: Optional[int] = None
    note: Optional[str] = Field(None, max_length=120)
    into: Optional[int] = None


@router.post("/games/{game_id}/cos/move")
def cos_move(
    game_id: int, body: _CosMoveIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Castles of Sand: a stack's hidden speed roll, kept by the next player in
    turn order until the stack has spent its movement (games/cos/move.py)."""
    import copy as _copy
    from ..games.cos import setup as COS, move as COSM
    game = _cos_locked(db, game_id, current_user)
    me = _cos_seat(game, current_user.id, faction)
    gv = _copy.deepcopy(game.game_variables or {})
    # the keeper is another player's seat: not the mover's own other powers
    keepers = [p.faction for p in game.players
               if p.faction in COS.ORDER and p.status == "confirmed" and p.user_id != current_user.id]
    rng = rng_for(db, game)
    log = lambda t, d: deck_engine._log(db, game.id, game.current_turn or 1, current_user.id,
                                        current_user.display_name, t, d)
    m = None
    taken = None
    try:
        if body.action == "roll":
            lines, m = COSM.roll(gv, me.faction, body.stack, body.kind or "", body.force_march, body.foraging,
                                 lambda c, s: rng.dice(c, s, why=f"CoS speed {me.faction} {body.stack or ''}"),
                                 keepers)
            log("cos_move_roll", {"faction": me.faction, "move": m["id"], "stack": m["stack"], "kind": m["kind"],
                                  "dice": m["dice"], "keeper": m["keeper"], "lines": lines})
        elif body.action == "step":
            lines, taken = COSM.step(gv, me.faction, body.move or 0, body.mp if body.mp is not None else 0, body.note)
            log("cos_move_step", {"faction": me.faction, "move": body.move, "mp": body.mp, "taken": taken,
                                  "lines": lines})
        elif body.action == "end":
            lines = COSM.end(gv, me.faction, body.move or 0)
            log("cos_move_end", {"faction": me.faction, "move": body.move, "lines": lines})
        elif body.action == "medium":
            lines = COSM.switch_medium(gv, me.faction, body.move or 0)
            log("cos_move_step", {"faction": me.faction, "move": body.move, "lines": lines})
        elif body.action == "split":
            lines, m = COSM.split(gv, me.faction, body.move or 0, body.stack)
            log("cos_move_split", {"faction": me.faction, "move": m["id"], "from": body.move, "lines": lines})
        elif body.action == "merge":
            lines = COSM.merge(gv, me.faction, body.move or 0, body.into or 0)
            log("cos_move_merge", {"faction": me.faction, "move": body.move, "into": body.into, "lines": lines})
        else:
            raise ValueError(f"Unknown action {body.action!r}")
    except ValueError as e:
        raise HTTPException(400, str(e))
    game.game_variables = gv
    db.commit()
    return {"moves": gv.get("cos_move"), "lines": lines, "move": m, "taken": taken}


@router.get("/games/{game_id}/cos/move/mine")
def cos_move_mine(
    game_id: int, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """The speeds this power keeps for the other players' moving stacks."""
    from ..games.cos import move as COSM
    game = _game_or_404(db, game_id)
    if game.game_type_code != "cos":
        raise HTTPException(400, "Only in Castles of Sand")
    me = _cos_seat(game, current_user.id, faction)
    return {"keeping": COSM.mine(game.game_variables or {}, me.faction),
            "kinds": {k: {"dice": v[0], "medium": v[1], "label": v[2]} for k, v in COSM.KINDS.items()}}


class _CosControlIn(BaseModel):
    action: str                                   # set | trade | harvest | construction
    location: Optional[str] = Field(None, max_length=60)
    what: Optional[str] = None                    # owner | religion | culture
    value: Optional[str] = Field(None, max_length=40)
    besieged: List[str] = Field(default_factory=list, max_length=100)
    developed: List[str] = Field(default_factory=list, max_length=100)
    repairs: List[str] = Field(default_factory=list, max_length=100)   # construction: breach repairs


def _cos_construction_key(gv: dict, year) -> list:
    """The interim the Construction step belongs to: [year, turn in the year]."""
    return [year, (gv.get("cos") or {}).get("turn_in_year")]


def _cos_control_view(gv: dict, year=None) -> dict:
    from ..games.cos import control as COSC, construction as COSK
    ctl = COSC.control(gv)
    cos = gv.get("cos") or {}
    return {**COSC.summary(gv),
            "trade": {p: COSC.local_trade(gv, p, ctl=ctl) for p in COSC.MAJORS},
            "harvest": COSC.harvest(gv, ctl=ctl),
            "trade_done": list(cos.get("trade_done") or []), "harvest_done": bool(cos.get("harvest_done")),
            "construction": COSK.preview(gv), "construction_done": _cos_construction_key(gv, year) == cos.get("construction_done"),
            "stage": cos.get("stage"),
            "names": {l["id"]: l["name"] for l in COSC.locations()},
            "area_names": {a: COSC.area_name(a) for a in COSC.areas()}}


@router.get("/games/{game_id}/cos/control")
def cos_control(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Castles of Sand: who controls each location and area, read from the
    markers on the map and the printed control blocks, with each power's
    Local Trade and the Harvest as the map stands (games/cos/control.py)."""
    game = _game_or_404(db, game_id)
    if game.game_type_code != "cos":
        raise HTTPException(400, "Only in Castles of Sand")
    return _cos_control_view(game.game_variables or {}, game.current_turn)


@router.post("/games/{game_id}/cos/control")
def cos_control_do(
    game_id: int, body: _CosControlIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Change a location's owner, religion or culture (the marker goes on its
    control block); collect a power's Local Trade; resolve the Harvest."""
    import copy as _copy
    from ..games.cos import board as COSB, control as COSC
    game = _cos_locked(db, game_id, current_user)
    gv = _copy.deepcopy(game.game_variables or {})
    cos = gv.setdefault("cos", {})
    tr = cos.setdefault("treasury", {})
    log = lambda t, d: deck_engine._log(db, game.id, game.current_turn or 1, current_user.id,
                                        current_user.display_name, t, d)
    try:
        if body.action == "set":
            ops, line = COSC.set_ops(gv, body.location or "", body.what or "", body.value)
            st, _lines, refused = COSB.apply_ops(gv, ops)
            if refused:
                raise ValueError("; ".join(refused))
            gv[COSB.KEY] = st
            log("cos_control", {"faction": faction, "location": body.location, "what": body.what,
                                "value": body.value, "lines": [line]})
        elif body.action == "trade":
            me = _cos_seat(game, current_user.id, faction)
            done = list(cos.get("trade_done") or [])
            if me.faction in done:
                raise ValueError("Local Trade has been collected this year")
            t = COSC.local_trade(gv, me.faction, body.besieged, body.developed)
            before = int(tr.get(me.faction) or 0)
            # Local Trade may be below 0; a treasury cannot: it stops at 0 and the
            # power suffers CIVIL WAR (Daniel Hartsig, 4 Dec 2026; Guidebook, Treasury)
            short = max(0, -(before + t["total"]))
            tr[me.faction] = max(0, before + t["total"])
            cos["trade_done"] = done + [me.faction]
            parts = [f"{r['name']} {'besieged' if r['besieged'] else r['net']}" for r in t["rows"]]
            lines = [f"{COSC.owner_name(me.faction)} collects Local Trade: {t['total']} econ "
                     f"({before} → {tr[me.faction]})" + (f": {', '.join(parts)}" if parts else "")]
            if short:
                lines.append(_cos_civil_war_line(COSC.owner_name(me.faction), short))
            log("cos_trade", {"faction": me.faction, "total": t["total"], "before": before,
                              "after": tr[me.faction], "civil_war": bool(short), "lines": lines})
        elif body.action == "harvest":
            if cos.get("harvest_done"):
                raise ValueError("The Harvest has been resolved this year")
            h = COSC.harvest(gv, body.besieged)
            parts = []
            for p, n in h["income"].items():
                if n:
                    before = int(tr.get(p) or 0)
                    tr[p] = before + n
                    parts.append(f"{COSC.owner_name(p)} +{n} ({before} → {tr[p]})")
            off = [t["id"] for t in h["tokens"]] + h["depletion"]
            if off:
                st, _l, _r = COSB.apply_ops(gv, [{"op": "remove", "id": i} for i in off])
                gv[COSB.KEY] = st
            cos["harvest_done"] = True
            notes = [f"{r['name']}: {n}" for r in h["areas"] for n in r["notes"]]
            log("cos_harvest", {"faction": faction, "income": h["income"], "lines": [
                "Harvest: " + ("; ".join(parts) if parts else "no econ"),
                f"Removed {len(h['tokens'])} harvest token(s) and {len(h['depletion'])} depletion"] + notes})
        elif body.action == "construction":
            from ..games.cos import construction as COSK
            if cos.get("stage") != "interim":
                raise ValueError("Construction is a step of the interim")
            key = _cos_construction_key(gv, game.current_turn)
            if cos.get("construction_done") == key:
                raise ValueError("Construction has been done in this interim")
            r = COSK.run(gv, body.besieged, body.repairs)
            cos["construction_done"] = key
            log("cos_construction", {"faction": faction, "rows": r["rows"], "lines": r["lines"]})
        else:
            raise ValueError(f"Unknown action {body.action!r}")
    except ValueError as e:
        raise HTTPException(400, str(e))
    game.game_variables = gv
    db.commit()
    return _cos_control_view(gv, game.current_turn)


class _CosUpkeepIn(BaseModel):
    action: str                                   # attrition | wages | foreign
    stack: Optional[str] = Field(None, max_length=80)          # attrition: which stack
    units: Optional[int] = None                                 # attrition
    hostile: List[str] = Field(default_factory=list, max_length=3)   # attrition: upkeep.HOSTILE
    counts: Optional[Dict[str, int]] = None                     # wages: army, siege, naval, depots, embassies
    unpaid: Optional[Dict[str, int]] = None                     # wages
    baggage: int = 0                                            # wages: econ not from the treasury
    imports: int = 0                                            # foreign
    exports: int = 0
    pilgrims: int = 0
    bonus: int = 0


@router.post("/games/{game_id}/cos/upkeep")
def cos_upkeep(
    game_id: int, body: _CosUpkeepIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Castles of Sand: a stack's attrition rolled, a power's wages and its
    Foreign Trade worked out and charged or credited to the treasury, each in
    the journal (games/cos/upkeep.py). Wages and Foreign Trade once a year."""
    import copy as _copy
    from ..games.cos import control as COSC, upkeep as COSU
    game = _cos_locked(db, game_id, current_user)
    gv = _copy.deepcopy(game.game_variables or {})
    cos = gv.setdefault("cos", {})
    turn = game.current_turn or 1
    log = lambda t, d: deck_engine._log(db, game.id, turn, current_user.id, current_user.display_name, t, d)
    out: dict = {}
    try:
        if body.action == "attrition":
            stack = (body.stack or "").strip() or "a stack"
            rng = rng_for(db, game)
            a = COSU.attrition(body.units, body.hostile,
                               lambda c, s: rng.dice(c, s, why=f"CoS attrition: {stack}"))
            line = COSU.attrition_text(stack, a)
            log("cos_attrition", {"faction": faction, "stack": stack, **a, "lines": [line]})
            db.commit()
            return {"attrition": a, "text": line}
        me = _cos_seat(game, current_user.id, faction)
        if me.faction not in COSC.MAJORS:
            raise ValueError("Only a major power has a treasury")
        if body.action not in ("wages", "foreign"):
            raise ValueError(f"Unknown action {body.action!r}")
        done = cos.setdefault("upkeep", {}).setdefault(body.action, {})
        if done.get(me.faction) == turn:
            raise ValueError(("Wages have" if body.action == "wages" else "Foreign Trade has") + " been done this year")
        tr = cos.setdefault("treasury", {})
        before = int(tr.get(me.faction) or 0)
        name = COSC.owner_name(me.faction)
        if body.action == "wages":
            w = COSU.wages(body.counts or {}, body.unpaid, body.baggage, before, power=me.faction)
            tr[me.faction] = before - w["charge"]
            lines = COSU.wages_lines(name, w, before, tr[me.faction])
            log("cos_wages", {"faction": me.faction, **w, "before": before, "after": tr[me.faction], "lines": lines})
            out = {"wages": w}
        else:
            t = COSU.foreign_trade(body.imports, body.exports, body.pilgrims, body.bonus)
            tr[me.faction] = before + t["total"]
            line = COSU.foreign_line(name, t, before, tr[me.faction])
            log("cos_foreign_trade", {"faction": me.faction, **t, "before": before, "after": tr[me.faction],
                                      "lines": [line]})
            out = {"foreign": t}
        done[me.faction] = turn
    except ValueError as e:
        raise HTTPException(400, str(e))
    game.game_variables = gv
    db.commit()
    return {**out, "treasury": tr, "upkeep": cos["upkeep"]}


@router.post("/games/{game_id}/tm/actions")
def tm_actions_do(
    game_id: int, body: _TmActionIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Carry out one action of the impulse and spend its CP; refused if the impulse has not the CP left."""
    from ..games.tm import actions as tm_actions
    from ..games.tm import impulses as tm_imp
    game = _tm_participant(db, game_id, current_user)
    _tm_moment_guard(db, game, current_user, faction)
    _tm_busy_guard(game, current_user)
    player = _tm_actor(game, current_user, faction)
    if not deck_engine.tm_cp_open_for(db, game, player):
        raise HTTPException(400, "Actions are taken in the Action Phase (or in your own Headline Event, 10)")
    gv = game.game_variables or {}
    turn = game.current_turn or 1
    from ..games.tm import open_questions as tm_oq
    q = next((x for x in tm_oq.open_questions(gv, turn) if x["key"] in (tm_oq.ENGAGEMENT, tm_oq.PLAGUE)), None)
    if q:                                 # 11.1: the action begun is "executed to completion" first
        raise HTTPException(409, q["text"])
    bud = tm_imp.budget(gv.get("tm_impulse"), turn, player)
    if bud is None:
        raise HTTPException(400, "It is not your impulse")
    if body.action not in tm_actions.SERVER:
        raise HTTPException(400, "That action is done on the map, or noted with its cost")
    cost = tm_actions.cost_for(gv, turn, player, body.action, body.choice)
    if cost is None or cost > bud["left"]:
        raise HTTPException(400, f"It costs {cost} CP and your impulse has {bud['left']} left")
    # only in one's own impulse, still open (the audit, 14 Dec 2026: after "End my impulse"
    # the CP left were still spent, until the next player played a card)
    _tm_require_cp(db, game, current_user, player, body.action, cost,
                   **({"fleet": tm_imp.fleet_of(player, [body.choice], turn)} if body.action == "naval_move" else {}))
    # what the Player Card refuses (a Nao before Turn 3 but Portugal's, a corsair but the
    # Muslim's, the naval-only CP of an event...) is refused here too, not only in the menu
    # (audit, 14 Dec 2026)
    row = next((a for a in _tm_menu(db, game, player, current_user).get("actions") or [] if a.get("key") == body.action), None)
    if row and row.get("why_not"):
        raise HTTPException(400, f"{row.get('label') or body.action}: {row['why_not']}")
    from ..games.tm import undo as tm_undo
    before = copy.deepcopy(gv)
    drew = []                             # a draw at random may not be undone (the owner, 11 Dec 2026)
    try:
        rng = deck_engine.rng_for(db, game)
        new_gv, rep = tm_actions.execute(gv, turn, player, body.action, body.choice, power=body.power,
                                         pick=lambda xs: drew.append(1) or rng.choice(sorted(xs), why="TM 17.4 a Nao drawn from the force pool"),
                                         die=lambda why: drew.append(1) or rng.die(why=why))
    except tm_actions.Refused as e:
        raise HTTPException(400, str(e))
    deck_engine._tm_save_gv(db, game, new_gv)
    deck_engine.tm_spend_cp(db, game, player, body.action, current_user.id, current_user.display_name, cp=cost,
                            note=rep.get("where") or "", auto=True, log=False,   # the tm_action line below says it
                            what=tm_actions.control_kind(gv, body.action, body.choice),
                            morisco=bool(rep.pop("morisco", False)), resistance=bool(rep.pop("resistance", False)),
                            **({"fleet": tm_imp.fleet_of(player, [body.choice], turn)} if body.action == "naval_move" else {}))
    plague = rep.pop("plague", None)
    deck_engine._log(db, game.id, turn, current_user.id, current_user.display_name, "tm_action", dict(rep, faction=player, cp=cost))
    if plague:                            # 13.1: the squadron left a Plague port
        from ..games.tm import moves as tm_moves
        deck_engine._log(db, game.id, turn, current_user.id, current_user.display_name, "tm_plague_leave",
                         dict(plague, place=tm_moves.place_name(body.choice.split("|")[0]), player=player))
    from .headlines import resume as _hl_resume
    moved_on = _hl_resume(db, game)       # 10: a headline impulse with all its CP spent ends
    after = game.game_variables or {}
    from sqlalchemy.orm.attributes import flag_modified
    game.game_variables = (tm_undo.clear(after) if drew or moved_on else
                           tm_undo.record(before, after, player=player, turn=turn, label=rep.get("label") or body.action,
                                          where=rep.get("where") or "", cp=cost))
    flag_modified(game, "game_variables")
    deck_engine.tm_open_action_moment(db, game)      # a moment for the any-moment cards (14 Dec 2026)
    db.commit()
    return _tm_menu(db, game, player, current_user)


@router.post("/games/{game_id}/tm/actions/undo")
def tm_actions_undo(
    game_id: int, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Undo this player's last action from the menu, while nothing has happened
    since and it rolled or drew nothing (games/tm/undo.py). Moves are never undone."""
    from ..games.tm import undo as tm_undo
    game = _tm_participant(db, game_id, current_user)
    player = _tm_actor(game, current_user, faction)
    turn = game.current_turn or 1
    try:
        back, what = tm_undo.undo(game.game_variables or {}, turn, player)
    except tm_undo.Refused as e:
        raise HTTPException(400, str(e))
    card = what.pop("card", None)
    if card:
        # A card played for CP goes back to the hand, while the game shows nothing
        # since its play but table talk.
        inst = db.get(castle_models.CastleGameCardInstance, card["id"])
        if (inst is None or inst.game_id != game.id or inst.state != card["state_after"]
                or not alone_since(db, game.id, card["id"])):
            raise HTTPException(400, "Something has happened in the game since that card: it can no longer be taken back")
        inst.state = "in_hand"
        inst.held_by_player_id = card["holder"]
        if not card.get("was_played"):
            inst.played_at = None
        deck_engine._tm_save_gv(db, game, back)
        deck_engine._log(db, game.id, turn, current_user.id, current_user.display_name, "tm_card_taken_back",
                         {"faction": player, "card_name": card["name"]}, card_instance_id=inst.id)
        db.commit()
        return _tm_menu(db, game, player, current_user)
    deck_engine._tm_save_gv(db, game, back)
    deck_engine._log(db, game.id, turn, current_user.id, current_user.display_name, "tm_action_undone",
                     dict(what, faction=player))
    db.commit()
    return _tm_menu(db, game, player, current_user)


class _TmPassageIn(BaseModel):
    action: str = "ask"               # ask | answer | withdraw
    passage: Optional[str] = None     # gibraltar | messina | jerez (games/tm/passage.py)
    id: Optional[int] = None
    yes: bool = False


@router.post("/games/{game_id}/tm/passage")
def tm_passage(game_id: int, body: _TmPassageIn, faction: Optional[str] = Query(None),
               db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user)):
    """Passage through a strait or the Guadalquivir asked of the players who may grant
    it, and their yes or no (2.4, 16.8; games/tm/passage.py)."""
    from ..games.tm import passage as PS
    game = _tm_participant(db, game_id, current_user)
    player = _get_player(db, game_id, current_user.id, faction)
    turn = game.current_turn or 1
    gv = copy.deepcopy(dict(game.game_variables or {}))
    try:
        if body.action == "ask":
            r = PS.ask(gv, turn, player.faction, body.passage or "")
            what, data = "tm_passage_asked", {"asker": r["asker"], "passage": r["passage"], "holders": r["holders"]}
        elif body.action == "answer":
            r = PS.answer(gv, turn, int(body.id or 0), player.faction, body.yes)
            what, data = "tm_passage_answered", {"by": player.faction, "asker": r["asker"], "passage": r["passage"],
                                                 "yes": bool(body.yes), "status": r["status"]}
        elif body.action == "withdraw":
            PS.withdraw(gv, turn, int(body.id or 0), player.faction)
            r, what, data = None, None, None
        else:
            raise HTTPException(400, "ask, answer or withdraw")
    except PS.Refused as e:
        raise HTTPException(400, str(e))
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    if what:
        deck_engine._log(db, game.id, turn, current_user.id, current_user.display_name, what,
                         dict(data, name=PS.PASSAGES[data["passage"]]["name"]))
    db.commit()
    return {"ok": True, "request": r}


class _TmEventIn(BaseModel):
    action: str = "answer"            # answer | skip (resolve it by hand)
    answers: Choices = {}


# ── The moderator's way out of a stuck pending state ─────────────────────────
# What a game waits on, by key, with what it means. The engagement has its own
# "close" (/tm/engagement) and a card event its "do it by hand" (/tm/event).
_PENDING = {
    "tm_plague": "A move out of a Plague space waits for its losses (13.1)",
    "tm_siege_retreats": "Broken sieges wait for their besieger's retreat (15.3)",
    "tm_port_retreats": "Naval units in a port taken from their power wait for its Sea Zone (12.2)",
    "tm_event_queue": "Card events wait in line behind the current one",
    "tm_nasrid_evacuation": "The Nasrid evacuation (22.1) waits",
    "pending_witchcraft": "Witchcraft (TM-062) waits for the other players' answers",
    "pending_grand_vizier": "Grand Vizier waits for the Ottoman's answer",
    "pending_conditional_succession": "A conditional succession waits for its answer",
}


def _pending_rows(gv: dict) -> list:
    rows = []
    for k, label in _PENDING.items():
        v = gv.get(k)
        if not v:
            continue
        n = len(v) if isinstance(v, list) else 1
        rows.append({"key": k, "label": label, "items": n})
    return rows


@router.get("/games/{game_id}/mod/pending")
def mod_pending(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """What the game waits on that the moderator may clear (his eyes only)."""
    game = _game_or_404(db, game_id)
    if not acting.is_moderator(game, current_user.id):
        raise HTTPException(403, "The moderator only")
    return {"pending": _pending_rows(game.game_variables or {})}


class _ClearPendingIn(BaseModel):
    key: str
    reason: Optional[str] = None


@router.post("/games/{game_id}/mod/clear-pending")
def mod_clear_pending(
    game_id: int, body: _ClearPendingIn,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """The moderator clears a stuck pending state (nothing else is undone: the
    map, the cards and the dice stay as they are). A snapshot of the game as it
    was is kept first, and the journal says what was cleared and why."""
    from .. import commands
    game = _game_or_404(db, game_id)
    if not acting.is_moderator(game, current_user.id):
        raise HTTPException(403, "The moderator only")
    if body.key not in _PENDING:
        raise HTTPException(400, f"Not a pending state the moderator may clear: {body.key}")
    gv = dict(game.game_variables or {})
    if not gv.get(body.key):
        raise HTTPException(409, "Nothing is waiting there")
    snap = commands.take_snapshot(db, game, "mod_clear")   # taken before the clear (reason: 12 chars)
    was = gv.pop(body.key)
    if game.game_type_code == "tm":
        if body.key == "tm_event_queue":
            from ..games.tm.events import surrender_by_hand
            surrender_by_hand(gv, was if isinstance(was, list) else [])
        deck_engine._tm_save_gv(db, game, gv)          # and its VP worked out again
    else:
        from sqlalchemy.orm.attributes import flag_modified
        game.game_variables = gv
        flag_modified(game, "game_variables")
        db.flush()
    deck_engine._log(db, game.id, game.current_turn or 1, current_user.id, current_user.display_name,
                     "mod_cleared_pending", {"key": body.key, "label": _PENDING[body.key],
                                             "items": len(was) if isinstance(was, list) else 1,
                                             "reason": (body.reason or "").strip()[:300] or None,
                                             "snapshot_id": snap.id})
    db.commit()
    return {"cleared": body.key, "snapshot_id": snap.id, "pending": _pending_rows(gv)}


@router.post("/games/{game_id}/tm/event")
def tm_event_answer(
    game_id: int, body: _TmEventIn,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Answer the card event waiting for its player's choices (castle/games/tm/events.py),
    or leave it to be done by hand. The moderator may answer for the player."""
    from ..games.tm import events as tm_events
    from ..games.tm.events_db import EventPort
    game = _tm_participant(db, game_id, current_user)
    mod = any(
        p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    owned = [p.faction for p in game.players if p.user_id == current_user.id and p.status == "confirmed"]
    pend = tm_events.pending(game.game_variables or {})
    if not pend:
        raise HTTPException(409, "No event is waiting")
    if tm_events.asks(pend) not in owned and not mod:
        raise HTTPException(403, "Its player answers this event")
    if body.action == "skip" and not mod:
        # the audit: a player who skips keeps the event's benefit and avoids its cost
        raise HTTPException(403, "Only the moderator resolves an event by hand")
    from ..games.tm.engagement_db import Paused
    by = tm_events.asks(pend)
    try:
        if body.action == "skip":
            nxt = tm_events.skip(EventPort(db, game, current_user.id, current_user.display_name), by, moderator=True)
        else:
            from ..games.tm.open_questions import EVENT
            _tm_first_answer(game, current_user, EVENT)
            # a card played in this answer waits for a possible Witchcraft (TM-062); cancelled, the answer is "no"
            no = {f["key"]: "no" for f in (pend.get("form") or {}).get("fields") or []
                  if any(o.get("value") == "no" for o in f.get("options") or [])}
            nxt = deck_engine.tm_play_window_card(db, game, {"call": "event", "by": by, "answers": body.answers, "decline": no},
                                                  current_user.id, current_user.display_name)
    except Paused:
        db.commit()
        return {"event": tm_event_for(tm_events.pending(game.game_variables or {}), owned), "paused": True}
    except tm_events.Refused as e:
        raise HTTPException(400, str(e))
    from .headlines import resume as _hl_resume
    _hl_resume(db, game)                  # 10: a headline whose event is now over, with no CP left, moves on
    deck_engine.tm_open_action_moment(db, game)      # a moment for the any-moment cards (14 Dec 2026)
    deck_engine.tm_run_pass_plans(db, game)
    db.commit()
    return {"event": tm_event_for(nxt, owned)}          # the next one may be another player's


class _TmForeignWarIn(BaseModel):
    box: str                          # war_burgundy | war_brittany | tribal_insurrection | ottoman_venetian_war
    home: Optional[str] = None        # where the units go if the war is won (Portugal: a home key)
    two_cp: bool = False              # Ottoman-Venetian War: a Christian spends 2 CP for the Great Captain's 2 dice


def _tm_fw_once(game, user, player: Optional[str], box: str) -> None:
    """20.9: a war not won is fought again "in a future impulse", never twice in one."""
    from ..games.tm import impulses as tm_imp
    from ..games.tm import ov_war as tm_ov
    gv, turn = game.game_variables or {}, game.current_turn or 1
    if player and _tm_enforced(game, user) and (tm_imp.foreign_war_fought(gv.get("tm_impulse"), turn, player, box)
                                                or box == "ottoman_venetian_war" and tm_ov.fought_now(gv, turn)):
        raise HTTPException(400, "You have already fought that war in this impulse: again only in a future one (20.9)")


@router.post("/games/{game_id}/tm/foreign-war")
def tm_foreign_war(
    game_id: int, body: _TmForeignWarIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Fight Foreign War (20.9; castle/games/tm/foreign_war.py): 1 CP, a field battle on the card."""
    from ..games.tm import engagement as tm_eng
    from ..games.tm import foreign_war as tm_fw
    from ..games.tm.engagement_db import DbPort as _EngPort
    from ..games.tm.windows import public as _public
    game = _tm_participant(db, game_id, current_user)
    _tm_moment_guard(db, game, current_user, faction)
    _tm_busy_guard(game, current_user)
    if body.box == "ottoman_venetian_war":
        return _tm_ov_war_fight(db, game, current_user, body, faction)
    mod = any(
        p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    owned = [p.faction for p in game.players if p.user_id == current_user.id and p.status == "confirmed"]
    w = tm_fw.WARS.get(body.box)
    player = tm_eng.player_of(w["power"]) if w else None
    if w and not (mod or player in owned):
        raise HTTPException(403, "You do not fight that war")
    _tm_impulse_only(db, game, current_user, player)
    _tm_fw_once(game, current_user, player, body.box)
    cp = _tm_map_cp(game, player, "foreign_war")
    _tm_require_cp(db, game, current_user, player, "foreign_war", cp,
                   units=tm_eng.land_unit_powers_at(game.game_variables or {}, body.box))
    try:
        st = tm_fw.start(_EngPort(db, game, current_user.id, current_user.display_name), body.box,
                         player or (owned[0] if owned else ""), home=body.home)
    except tm_eng.Refused as e:
        raise HTTPException(400, str(e))
    deck_engine.tm_spend_cp(db, game, player, "foreign_war", current_user.id, current_user.display_name, auto=True,
                            cp=cp, note=body.box)
    deck_engine.tm_open_action_moment(db, game)      # a moment for the any-moment cards (14 Dec 2026)
    db.commit()
    return {"engagement": _public(st)}


class _TmFwDeployIn(BaseModel):
    box: str                          # war_burgundy | war_brittany | tribal_insurrection


@router.post("/games/{game_id}/tm/foreign-war/deploy")
def tm_foreign_war_deploy(
    game_id: int, body: _TmFwDeployIn,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """20.9: a war begun without its power's units sent onto the card (before CASTLE asked
    for them, 17 Dec 2026): the card's form, now, for its power (or the moderator)."""
    from ..games.tm import engagement as tm_eng
    from ..games.tm import events as tm_events
    from ..games.tm import foreign_war as tm_fw
    from ..games.tm.events_db import EventPort
    game = _tm_participant(db, game_id, current_user)
    w = tm_fw.WARS.get(body.box)
    if not w:
        raise HTTPException(400, "Not a Foreign War card")
    player = tm_eng.player_of(w["power"])
    mod = any(p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    if not (mod or _acts_for(db, game, current_user, player)):
        raise HTTPException(403, "You do not fight that war")
    _tm_busy_guard(game, current_user)
    port = EventPort(db, game, current_user.id, current_user.display_name)
    try:
        ev = tm_events.fw_deploy_late(port, body.box, player)
    except tm_events.Refused as e:
        raise HTTPException(400, str(e))
    db.commit()
    return {"event": tm_event_for(ev, ["moderator"] if mod else [player])}


def _tm_ov_war_fight(db, game, current_user, body, faction):
    """The Ottoman-Venetian War (20.9; castle/games/tm/ov_war.py): a round for 1 CP (a Christian
    may spend 2 for the Great Captain's 2 dice); the losses or the way home asked as the card's form."""
    from ..games.tm import engagement as tm_eng
    from ..games.tm import events as tm_events
    from ..games.tm import ov_war as tm_ov
    from ..games.tm.events_db import EventPort
    player = _tm_actor(game, current_user, faction)
    port = EventPort(db, game, current_user.id, current_user.display_name)
    if tm_events.pending(port.gv()):
        raise HTTPException(400, "An event is waiting for an answer; finish it first")
    _tm_impulse_only(db, game, current_user, player)
    _tm_fw_once(game, current_user, player, "ottoman_venetian_war")
    two = bool(body.two_cp) and player != "muslim"
    cp = _tm_map_cp(game, player, "foreign_war", 2 if two else 1)
    _tm_require_cp(db, game, current_user, player, "foreign_war", cp,
                   units=tm_eng.land_unit_powers_at(port.gv(), "ottoman_venetian_war"))
    try:
        form = tm_ov.fight(port, player, cp=2 if two else 1)
        if form:
            tm_events.ask_later(port, "TM-129", "Ottoman-Venetian War", player, form)
    except (tm_eng.Refused, tm_events.Refused) as e:
        raise HTTPException(400, str(e))
    deck_engine.tm_spend_cp(db, game, player, "foreign_war", current_user.id, current_user.display_name, auto=True,
                            cp=cp, note="ottoman_venetian_war")
    deck_engine.tm_open_action_moment(db, game)      # a moment for the any-moment cards (14 Dec 2026)
    db.commit()
    return {"ov_war": (game.game_variables or {}).get("tm_ov_war"), "event": tm_event_for(tm_events.pending(game.game_variables or {}), [player])}


class _TmWeddingIn(BaseModel):
    action: str                   # wedding | alcacovas | death | isolated
    bride: Optional[str] = None


@router.post("/games/{game_id}/tm/weddings")
def tm_weddings(
    game_id: int, data: _TmWeddingIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """TM royal weddings (19): a wedding roll, the Peace of Alcaçovas
    marriage, the Death Table and France isolated, on the server
    (castle/games/tm/weddings.py)."""
    from ..games.tm import weddings as tm_wed
    game = _tm_participant(db, game_id, current_user)
    if not _acts_for(db, game, current_user, "spain"):
        raise HTTPException(403, "The Spanish player (or the moderator) resolves the Royal Weddings (19)")
    _tm_busy_guard(game, current_user)
    turn = game.current_turn or 1
    gv = game.game_variables or {}
    why = tm_wed.problem(gv, data.action, data.bride, turn)
    if why:
        raise HTTPException(400, why)
    if data.action == "death" and not acting.is_moderator(game, current_user.id):
        raise HTTPException(409, "CASTLE rolls the Death Table as the Marriage Resolution Phase ends, after the weddings (19.3)")
    rng = rng_for(db, game)
    w = tm_wed.wed_state(gv)
    if data.action == "wedding":
        x = tm_wed.suitor_of(w, data.bride, turn)
        cp = w["dowry"].get(data.bride, 0)
        why_roll = (f"TM 19 royal wedding: {tm_wed.royal_name(data.bride)} and {tm_wed.royal_name(x)} "
                    f"(dowry {cp} CP, +{tm_wed.dowry_mod(data.bride, cp)})")
    else:
        why_roll = f"TM 19 Death Table, Turn {turn}: " + ", ".join(tm_wed.royal_name(k) for k in tm_wed.at_risk(w, turn))
    new_gv, res = tm_wed.apply(gv, data.action, data.bride, turn, lambda n: rng.dice(n, why=why_roll))
    deck_engine._tm_save_gv(db, game, new_gv)
    deck_engine._log(db, game.id, turn, current_user.id, current_user.display_name, "tm_wedding", res)
    db.commit()
    return res


class _TmCartIn(BaseModel):
    zone: str
    player: str
    nao: Optional[str] = None         # the Nao that rolls (default: the player's best crew in the zone)
    award: bool = False               # the moderator's correction: the marker without a roll


@router.post("/games/{game_id}/tm/cartography")
def tm_cartography(
    game_id: int, data: _TmCartIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """TM Cartography (16.6): a Nao of a player who explored the Ocean Zone uses its
    naval movement to roll on the Cartography table (castle/games/tm/exploration.py),
    1 CP of a Naval Move in the Action Phase. The moderator may instead award the
    marker without a roll (award), as a correction."""
    from ..games.tm import exploration as tm_exp
    from ..games.tm import weddings as tm_wed
    game = _tm_participant(db, game_id, current_user)
    if not _acts_for(db, game, current_user, data.player):
        raise HTTPException(403, "Only that player (or the moderator) rolls for its Cartography")
    mod = any(p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    gv = game.game_variables or {}
    turn = game.current_turn or 1
    if data.award:
        if not mod:
            raise HTTPException(403, "Only the moderator awards a Cartography marker without the roll")
        why = tm_wed.cartography_problem(gv, data.zone, data.player)
        if why:
            raise HTTPException(400, why)
        new_gv, res = tm_wed.cartography(gv, data.zone, data.player)
        deck_engine._tm_save_gv(db, game, new_gv)
        deck_engine._log(db, game.id, turn, current_user.id, current_user.display_name,
                         "tm_cartography", dict(res, how="moderator"))
        db.commit()
        return res
    _tm_moment_guard(db, game, current_user, faction or data.player)
    _tm_busy_guard(game, current_user)
    from ..games.tm import movecheck as tm_check
    if not tm_check.action_phase(gv, turn):
        raise HTTPException(400, "The Cartography roll is a Nao's naval move, in the Action Phase (16.6)")
    b = deck_engine._TmBoard(game, turn)
    p = data.player
    from ..games.tm import impulses as tm_imp
    from ..games.tm import ocean_piracy as tm_op
    from ..games.tm.engagement_db import DbPort as _EngPort
    naos = tm_exp.cartography_naos(gv, p, data.zone)
    # by default one that has not used its move in this Naval Move, the best crew first
    nid = data.nao or next((n for n in naos if not tm_imp.nao_used(gv.get("tm_impulse"), turn, p, n)), naos[0] if naos else None)
    naval = _tm_nao_gate(db, game, current_user, p, [nid], data.zone) if nid else {}
    flags = {"tech": bool((((gv.get("tm_vp") or {}).get("flags") or {}).get(p) or {}).get("tech")),
             "pilot": deck_engine._tm_pilot_for(gv, turn) == p,
             "muslim_bonus": b.benefits("muslim", "ceuta") or bool(gv.get("gibraltar_before_zahara")),
             "mapping": int(_tm_imp_grants(gv, turn, p).get("mapping") or 0)}
    rng = deck_engine.rng_for(db, game)
    try:
        new_gv, rep = tm_exp.cartography_roll(gv, p, data.zone, nid,
                                              lambda why: [rng.die(why=why), rng.die(why=why)], flags)
    except ValueError as e:
        raise HTTPException(400, str(e))
    deck_engine._tm_save_gv(db, game, new_gv)
    lost = tm_op.lose_loot(_EngPort(db, game, current_user.id, current_user.display_name), gv)
    if lost:
        rep["loot_lost"] = lost
    deck_engine._log(db, game.id, turn, current_user.id, current_user.display_name, "tm_cartography_roll", rep)
    if rep.get("cartography"):
        deck_engine._log(db, game.id, turn, current_user.id, current_user.display_name, "tm_cartography",
                         dict(rep["cartography"], how="cartography_table"))
    deck_engine.tm_spend_cp(db, game, p, "naval_move", current_user.id, current_user.display_name,
                            auto=True, note=f"Cartography roll in {rep['zone_name']}",   # 16.1, 16.6
                            arrive=tm_imp.nao_marks(rep["nao"], data.zone), **naval)     # its movement is used (16.6)
    deck_engine.tm_open_action_moment(db, game)      # a moment for the any-moment cards (14 Dec 2026)
    db.commit()
    return rep


class _PipMinorIn(BaseModel):
    minor: str
    resolver: Optional[str] = None
    adj: dict = {}


@router.post("/games/{game_id}/pip/minors/resolve")
def pip_resolve_minor(
    game_id: int, data: _PipMinorIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Resolve a PIP minor power's diplomatic status on the server: the dice,
    the winner, its control and religion, and its home card
    (castle/games/pip/minors.py)."""
    from ..games.pip import minors as pip_minors
    game = _game_or_404(db, game_id)
    if game.game_type_code != "pip":
        raise HTTPException(400, "PIP only")
    if not any(p.user_id == current_user.id for p in game.players):
        raise HTTPException(403, "You are not in this game")
    gv = game.game_variables or {}
    adj = {k: v for k, v in (data.adj or {}).items() if v}
    why = pip_minors.problem(gv, data.minor, data.resolver or None, adj)
    if why:
        raise HTTPException(400, why)
    rng = rng_for(db, game)
    name = pip_minors.MINORS[data.minor]["name"]
    new_gv, res = pip_minors.apply(gv, data.minor, data.resolver or None, adj,
                                   lambda n: rng.dice(n, why=f"PIP diplomatic status of {name}"))
    game.game_variables = new_gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    deck_engine._log(db, game.id, deck_engine._current_turn(db, game.id), current_user.id, current_user.display_name,
                     "pip_minor_resolved", res)
    # the minor's home card goes to its new controller (or out of a hand)
    deck_engine.pip_sync_minor_home_card(db, game, data.minor, current_user.id, current_user.display_name)
    db.commit()
    return res


class _IePrepIn(BaseModel):
    kind: str = "stab"            # stab | india


@router.post("/games/{game_id}/ie/prep-discard")
def ie_prep_discard(
    game_id: int, data: _IePrepIn, faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """IE Prep Phase (10.4): discard a random card for +1 stability (or, for
    the UK, to flip India to stable), in one go (castle/games/ie/prep.py)."""
    from ..games.ie import prep as ie_prep
    game = _game_or_404(db, game_id)
    if game.game_type_code != "ie":
        raise HTTPException(400, "IE only")
    if game.status != "active":
        raise HTTPException(400, "Game is not active")
    player = _get_player(db, game_id, current_user.id, faction)
    turn = deck_engine._current_turn(db, game.id)
    gv = game.game_variables or {}
    why = ie_prep.problem(gv, player.faction, data.kind, turn)
    if why:
        raise HTTPException(400, why)
    from ..games.ie import sequence_db as _ie_seq
    why, warnings = _ie_seq.prep_verdict(db, game, current_user.id)      # 10.4: its phase
    if why:
        raise HTTPException(400, why)
    _ie_seq.warn(db, game, current_user.id, current_user.display_name, player.faction, warnings)
    try:
        inst = deck_engine.random_discard_from_hand(db, game, player, "main", current_user.id,
                                                    current_user.display_name, exclude_mandatory=True)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    new_gv, res = ie_prep.apply(gv, player.faction, data.kind, turn)
    game.game_variables = new_gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    from ..ie_tracks import board as _ie_board
    res.update(card_name=inst.card.name, power_name=(_ie_board()["powers"].get(player.faction) or {}).get("name") or player.faction)
    deck_engine._log(db, game.id, turn, current_user.id, current_user.display_name, "ie_prep_discard", res,
                     card_instance_id=inst.id)
    db.commit()
    return res


class _CombatIn(BaseModel):
    kind: str                     # field | assault | intercept | avoid
    space: Optional[str] = None
    attacker: dict
    defender: dict = {}
    strategic: bool = False
    mod: int = 0


@router.post("/games/{game_id}/tm/combat")
def tm_combat(
    game_id: int, data: _CombatIn,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Roll a TM battle, assault, interception or avoid-battle attempt on the
    server (13.2, 13.3, 14, 15.1) and post it to the journal."""
    game = _game_or_404(db, game_id)
    if game.game_type_code != "tm":
        raise HTTPException(400, "TM only")
    if not any(p.user_id == current_user.id for p in game.players):
        raise HTTPException(403, "You are not in this game")
    if not any(p.user_id == current_user.id and p.faction == "moderator" for p in game.players):
        # 13 Dec 2026: the free combat form is gone; battles, sieges and assaults are the server's
        raise HTTPException(403, "Battles and assaults are resolved by the server: move into the enemy, or assault from the action menu")
    try:
        res = deck_engine.tm_combat_roll(data.kind, data.attacker, data.defender, data.strategic, data.mod,
                                         rng=rng_for(db, game))
    except ValueError as e:
        raise HTTPException(400, str(e))
    d = deck_engine._tm_board_def()
    res["space"] = (d["spaces"].get(data.space or "") or {}).get("name", data.space)
    deck_engine._log(db, game.id, game.current_turn or 1, current_user.id, current_user.display_name, "tm_combat", res)
    deck_engine.tm_open_action_moment(db, game)      # a moment for the any-moment cards (14 Dec 2026)
    db.commit()
    return res


class _EvacIn(BaseModel):
    key: str


@router.post("/games/{game_id}/tm/nasrid-evacuation")
def tm_nasrid_evacuation(
    game_id: int, data: _EvacIn,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """After the Nasrid surrender the Muslim player has moved up to four Nasrid
    land units to a North African home key: the rest leave the game."""
    game = _game_or_404(db, game_id)
    if game.game_type_code != "tm":
        raise HTTPException(400, "TM only")
    if not _tm_plays(game, current_user, "muslim"):
        raise HTTPException(403, "Only the Muslim player (or the moderator) can confirm it")
    try:
        out = deck_engine.tm_nasrid_evacuation_done(db, game, data.key, current_user.id, current_user.display_name)
    except ValueError as e:
        raise HTTPException(400, str(e))
    db.commit()
    return {"ok": True, **out}


@router.post("/games/{game_id}/tm/toggle/{toggle_name}")
def tm_toggle(
    game_id: int, toggle_name: str,
    data: _ToggleIn,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _game_or_404(db, game_id)
    if game.game_type_code != "tm":
        raise HTTPException(400, "Toggles are TM-only")
    defn = _TM_TOGGLE_DEFS.get(toggle_name)
    if not defn:
        raise HTTPException(404, "Unknown toggle")
    if not any(p.user_id == current_user.id for p in game.players):
        raise HTTPException(403, "You are not in this game")

    gv = dict(game.game_variables or {})
    current_val = gv.get(toggle_name, False)
    is_mod = any(
        p.user_id == current_user.id and p.faction == "moderator"
        for p in game.players
    )
    # The server applies these by itself (the card, the map, /tm/barcelona). The Peace
    # of Alcaçovas signed by agreement is now the peace term between Portugal and Spain
    # in a deal of the Diplomacy Phase, from Turn 3 (games/tm/deals.py, 20.4); the
    # toggle stays a moderator's correction. The moderator may do anything.
    if not is_mod:
        if toggle_name == "peace_alcacovas":
            raise HTTPException(403, "Portugal and Spain sign the Peace of Alcaçovas by agreement with a deal "
                                     "in the Diplomacy Phase, from Turn 3: the term \"Peace between Portugal and Spain\" (20.4)")
        raise HTTPException(403, "Only the moderator changes this by hand: the server applies it by itself")

    if data.value:
        # ACTIVATE
        if current_val:
            return {"ok": True, "toggle": toggle_name, "value": True}
        if gv.get(f"{toggle_name}_locked") and not is_mod:
            raise HTTPException(400, "This toggle has been permanently deactivated and cannot be re-activated")

        if "card" in defn:
            # Single-card toggle (Muley Hacen, Alcaçovas, Barcelona)
            deck_engine.tm_activate_toggle(
                db, game, toggle_name, defn["card"],
                current_user.id, current_user.display_name,
                actor_faction=faction,
            )
        elif "cards_to_remove" in defn:
            # Multi-card toggle (surrenders): remove each listed card.
            for natural_id, compensate in defn["cards_to_remove"]:
                deck_engine.tm_force_card_to_removed(
                    db, game, natural_id,
                    current_user.id, current_user.display_name,
                    reason=toggle_name,
                    compensate=compensate,
                )
            gv = dict(game.game_variables or {})
            gv[toggle_name] = True
            game.game_variables = gv
            from sqlalchemy.orm.attributes import flag_modified
            flag_modified(game, "game_variables")
            db.flush()
            turn = game.current_turn or 1
            deck_engine._log(db, game.id, turn, current_user.id, current_user.display_name,
                             "toggle_activated", {
                                 "toggle": toggle_name,
                                 "faction": faction,
                             })
            # Nasrids surrender also promotes Muslim's ruler to Sultans of Fez.
            if toggle_name == "nasrids_surrender":
                deck_engine._apply_ruler_succession(
                    db, game, turn,
                    current_user.id, current_user.display_name,
                    faction="muslim",
                    new_ruler="sultans_of_fez",
                    reason="nasrids_surrender",
                )
        else:
            # Pure tracking toggle — no side effects, just flip the variable.
            gv = dict(game.game_variables or {})
            gv[toggle_name] = True
            game.game_variables = gv
            from sqlalchemy.orm.attributes import flag_modified
            flag_modified(game, "game_variables")
            db.flush()
            turn = game.current_turn or 1
            deck_engine._log(db, game.id, turn, current_user.id, current_user.display_name,
                             "toggle_activated", {
                                 "toggle": toggle_name,
                                 "faction": faction,
                             })
    else:
        # DEACTIVATE
        if not current_val:
            return {"ok": True, "toggle": toggle_name, "value": False}
        if not is_mod and not defn.get("player_can_deactivate"):
            raise HTTPException(403, "Only the moderator can deactivate this toggle")
        gv[toggle_name] = False
        if defn.get("deactivate_locks"):
            gv[f"{toggle_name}_locked"] = True
        game.game_variables = gv
        from sqlalchemy.orm.attributes import flag_modified
        flag_modified(game, "game_variables")
        db.flush()
        turn = game.current_turn or 1
        deck_engine._log(db, game.id, turn, current_user.id, current_user.display_name,
                         "toggle_deactivated", {"toggle": toggle_name, "faction": faction})

        # Peace of Alcaçovas deactivation: TM-031 Treaty of Tordesillas
        # must be removed from the game. If a player holds it, compensate.
        if toggle_name == "peace_alcacovas":
            deck_engine.tm_force_card_to_removed(
                db, game, "TM-031",
                current_user.id, current_user.display_name,
                reason="peace_alcacovas_broken",
            )

    db.commit()
    db.refresh(game)
    return {"ok": True, "toggle": toggle_name, "value": data.value}


@router.post("/games/{game_id}/tm/apply-forced-events")
def tm_apply_forced_events(
    game_id: int,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Apply TM forced events for the current turn (separate step before
    End Turn). Moves each unresolved forced card to removed. If Boabdil
    needs prompting, returns {requires:'boabdil_check'}. Sets
    forced_events_applied_turn so the frontend knows to show Winter
    Instructions next."""
    game = _game_or_404(db, game_id)
    if game.game_type_code != "tm":
        raise HTTPException(400, "Forced events only apply to TM games")
    if not any(p.user_id == current_user.id for p in game.players):
        raise HTTPException(403, "You are not in this game")

    acting.tm_still_played(game, current_user.id)

    turn = game.current_turn or 1
    gv = dict(game.game_variables or {})
    if gv.get("tm_winter_started_turn") != turn and not acting.is_moderator(game, current_user.id):
        raise HTTPException(400, "The required events come in the Winter, once every player has passed (18, 18.1)")

    # Process all forced cards for this turn (skip already-removed), Boabdil among them
    # in Turns 5 to 7 if his conditions hold (the server reads them from the map).
    algiers = deck_engine._tm_process_forced_cards(db, game, turn, current_user.id, current_user.display_name)

    # Mark forced events as applied for this turn.
    gv = dict(game.game_variables or {})
    if algiers:
        gv["tm_algiers_due"] = turn       # its 6 CP are still a step of the Winter (18.1), when it starts
    gv["forced_events_applied_turn"] = turn
    game.game_variables = gv
    db.flush()
    db.commit()
    db.refresh(game)
    return {
        "ok": True,
        "forced_events_applied": True,
        "current_turn": turn,
    }


class _BoabdilDecisionIn(BaseModel):
    decision: str  # 'yes' | 'no'


@router.post("/games/{game_id}/tm/boabdil")
def tm_boabdil_decision(
    game_id: int,
    data: _BoabdilDecisionIn,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """The moderator records Boabdil's check for the current turn by hand. The server reads his
    conditions from the map every Winter (deck_engine.tm_boabdil_winter): no player answers it."""
    game = _game_or_404(db, game_id)
    if game.game_type_code != "tm":
        raise HTTPException(400, "Boabdil check only applies to TM games")
    if not any(p.user_id == current_user.id for p in game.players):
        raise HTTPException(403, "You are not in this game")
    acting.tm_manual_only_moderator(game, current_user.id, "decide Boabdil's succession")
    if game.current_turn not in deck_engine.TM_BOABDIL_TURNS:
        raise HTTPException(400, "Boabdil check only applies in turns 5–7")
    decision = (data.decision or "").strip().lower()
    if decision not in ("yes", "no"):
        raise HTTPException(400, "decision must be 'yes' or 'no'")

    # Refuse to overwrite a decision already recorded for this turn.
    gv = dict(game.game_variables or {})
    if gv.get("boabdil_last_decided_turn") == game.current_turn:
        raise HTTPException(400, "Boabdil decision already recorded for this turn")

    if decision == "yes":
        deck_engine.tm_force_card_to_removed(
            db, game, deck_engine.TM_BOABDIL_CARD,
            current_user.id, current_user.display_name,
            reason="boabdil_triggered",
        )
        # Boabdil's conditional event firing also crowns him as Muslim ruler.
        deck_engine._apply_ruler_succession(
            db, game, game.current_turn,
            current_user.id, current_user.display_name,
            faction="muslim",
            new_ruler="boabdil",
            reason="boabdil_triggered",
            source_card=deck_engine.TM_BOABDIL_CARD,
        )
        gv = dict(game.game_variables or {})             # the succession is in it
        gv["boabdil_last_decided_turn"] = game.current_turn
        gv["boabdil_last_decision"] = "yes"
    else:
        # Log a no-op so the journal records the player saying no.
        deck_engine._log(
            db, game.id, game.current_turn,
            current_user.id, current_user.display_name,
            "boabdil_skipped", {
                "card_natural_id": deck_engine.TM_BOABDIL_CARD,
                "turn": game.current_turn,
            },
        )
        gv["boabdil_last_decided_turn"] = game.current_turn
        gv["boabdil_last_decision"] = "no"
    game.game_variables = gv
    db.commit()
    db.refresh(game)
    return {"ok": True, "decision": decision, "current_turn": game.current_turn}


class _ConditionalSuccessionIn(BaseModel):
    decision: str  # 'yes' | 'no'


@router.post("/games/{game_id}/tm/conditional-succession")
def tm_conditional_succession(
    game_id: int,
    data: _ConditionalSuccessionIn,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Resolve a pending conditional succession triggered by playing a card
    (currently only TM-025 Boabdil) whose ruler change depends on board
    state. The affected faction answers yes/no; 'yes' promotes the ruler,
    'no' logs a skip. Same shape as the Winter Boabdil endpoint but scoped
    to the play-time check."""
    game = _game_or_404(db, game_id)
    if game.game_type_code != "tm":
        raise HTTPException(400, "Conditional succession only applies to TM games")
    gv = dict(game.game_variables or {})
    pending = gv.get("pending_conditional_succession")
    if not pending:
        raise HTTPException(400, "No conditional succession is pending")
    decision = (data.decision or "").strip().lower()
    if decision not in ("yes", "no"):
        raise HTTPException(400, "decision must be 'yes' or 'no'")

    affected_faction = pending.get("faction")
    # Only the affected faction (or moderator) may answer. The mod override
    # falls through when faction == "moderator" — no need to check it here;
    # the ownership check below allows any confirmed seat the user holds.
    fnorm = (faction or "").strip().lower()
    caller_seats = {
        p.faction for p in game.players
        if p.user_id == current_user.id and p.status == "confirmed"
    }
    is_mod = "moderator" in caller_seats
    if not is_mod and affected_faction not in caller_seats:
        raise HTTPException(
            403,
            f"Only the {affected_faction} player (or the moderator) can answer this check",
        )
    if fnorm and fnorm not in ("moderator", affected_faction):
        raise HTTPException(
            403,
            f"Answer must come from {affected_faction} (or the moderator)",
        )

    turn = game.current_turn or 1
    if decision == "yes":
        deck_engine._apply_ruler_succession(
            db, game, turn, current_user.id, current_user.display_name,
            faction=pending["faction"],
            new_ruler=pending["new_ruler"],
            reason="conditional_succession",
            source_card=pending.get("card_natural_id"),
        )
    else:
        deck_engine._log(
            db, game.id, turn, current_user.id, current_user.display_name,
            "conditional_succession_declined", {
                "faction": pending["faction"],
                "new_ruler_would_have_been": pending["new_ruler"],
                "card_natural_id": pending.get("card_natural_id"),
            },
            card_instance_id=pending.get("card_instance_id"),
        )
    gv = dict(game.game_variables or {})
    gv.pop("pending_conditional_succession", None)
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.commit()
    db.refresh(game)
    return {"ok": True, "decision": decision}


# ── TM Diplomacy Phase: Ransom and War Segments (9.3, 9.4) ─────────────────

class _TmDiplIn(BaseModel):
    leader: Optional[str] = None
    action: Optional[str] = None
    pay: Optional[str] = None
    card_id: Optional[int] = None
    key: Optional[str] = None
    spaces: list = []
    decls: list = []
    pay_ids: list = []
    yes: bool = False
    espionage: Optional[dict] = None


def _tm_dipl_actor(db, game_id, faction, user, held=True):
    """held: not while a question, or the naval battle of a war that has just begun, is open."""
    from .. import tm_diplomacy
    game = _game_or_404(db, game_id)
    if game.game_type_code != "tm":
        raise HTTPException(400, "TM only")
    f = (faction or "").strip().lower()
    if f not in tm_diplomacy.ORDER or not _tm_plays(game, user, f):
        raise HTTPException(403, "You do not play that power")
    from ..games.tm.events import surrender_hold
    why = surrender_hold(game.game_variables or {})
    if why and not acting.is_moderator(game, user.id):
        raise HTTPException(409, why)
    if held:
        _tm_held_guard(db, game, user)
    return game, f, tm_diplomacy


@router.get("/games/{game_id}/tm/diplomacy")
def tm_diplomacy_get(
    game_id: int,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """This turn's Ransom and War Segments, as the caller sees them."""
    from .. import tm_diplomacy
    game = _game_or_404(db, game_id)
    if game.game_type_code != "tm":
        raise HTTPException(400, "TM only")
    f = (faction or "").strip().lower()
    me = f if f in tm_diplomacy.ORDER and _tm_plays(game, current_user, f) else None
    out = tm_diplomacy.view(db, game, me) or {"stage": None}
    if me:
        from .. import tm_plans
        out["my_plans"] = tm_plans.of(game, me)
    db.commit()
    return out


def _tm_dipl_post(game_id, faction, db, user, fn):
    game, f, tmd = _tm_dipl_actor(db, game_id, faction, user)
    try:
        fn(game, f, tmd)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return tmd.view(db, game, f) or {"stage": None}


@router.post("/games/{game_id}/tm/diplomacy/ransom")
def tm_diplomacy_ransom(game_id: int, data: _TmDiplIn, faction: Optional[str] = Query(None),
                        db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user)):
    """9.3: pay a ransom (resource or card), keep him captive, or (captor) release him."""
    return _tm_dipl_post(game_id, faction, db, current_user, lambda g, f, t: t.ransom(
        db, g, f, data.leader, data.action, data.pay, data.card_id, data.key, current_user.id, current_user.display_name))


@router.post("/games/{game_id}/tm/diplomacy/benefit")
def tm_diplomacy_benefit(game_id: int, data: _TmDiplIn, faction: Optional[str] = Query(None),
                         db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user)):
    """9.3: the captor's roll for a leader still captive, and what he takes on 5+."""
    return _tm_dipl_post(game_id, faction, db, current_user, lambda g, f, t: t.benefit(
        db, g, f, data.leader, data.action, data.spaces, current_user.id, current_user.display_name))


@router.post("/games/{game_id}/tm/diplomacy/declare")
def tm_diplomacy_declare(game_id: int, data: _TmDiplIn, faction: Optional[str] = Query(None),
                         db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user)):
    """9.4: the current player's declarations of war ([] for none) and the cards that pay them."""
    return _tm_dipl_post(game_id, faction, db, current_user, lambda g, f, t: t.declare(
        db, g, f, data.decls, data.pay_ids, current_user.id, current_user.display_name, data.espionage))


@router.post("/games/{game_id}/tm/diplomacy/muslim-join")
def tm_diplomacy_muslim_join(game_id: int, data: _TmDiplIn, faction: Optional[str] = Query(None),
                             db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user)):
    """9.4 1a: the Muslim brings his other power into a war declared on one of them."""
    return _tm_dipl_post(game_id, faction, db, current_user, lambda g, f, t: t.muslim_join(
        db, g, f, data.yes, current_user.id, current_user.display_name))


@router.post("/games/{game_id}/tm/diplomacy/intervene")
def tm_diplomacy_intervene(game_id: int, data: _TmDiplIn, faction: Optional[str] = Query(None),
                           db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user)):
    """9.4 step 4: the winner of the minor's resolution intervenes or leaves it isolated."""
    return _tm_dipl_post(game_id, faction, db, current_user, lambda g, f, t: t.intervene(
        db, g, f, data.yes, current_user.id, current_user.display_name))


@router.post("/games/{game_id}/tm/diplomacy/skip")
def tm_diplomacy_skip(game_id: int, db: Session = Depends(get_db),
                      current_user: his_models.User = Depends(get_castle_user)):
    """Moderator: close the Ransom and War Segments (done by hand)."""
    from .. import tm_diplomacy
    game = _game_or_404(db, game_id)
    if not any(p.user_id == current_user.id and p.faction == "moderator" for p in game.players):
        raise HTTPException(403, "Moderator only")
    tm_diplomacy.skip(db, game, current_user.id, current_user.display_name)
    db.commit()
    return {"ok": True}


# ── TM Spring Phase: Naval Escort and Troop Deployment (10) ────────────────

class _TmSpringIn(BaseModel):
    frm: Optional[str] = None
    to: Optional[str] = None
    power: Optional[str] = None
    origin: Optional[str] = None
    units: dict = {}
    leaders: list = []
    dest: Optional[str] = None
    by_hand: bool = False
    war_prep: bool = False
    wp_key: Optional[str] = None
    plans: Plans = []
    losses: Losses = {}               # {power: [{cls, n}]}: the units lost to the Plague (13.1)


@router.get("/games/{game_id}/tm/spring")
def tm_spring_get(game_id: int, faction: Optional[str] = Query(None),
                  db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user)):
    from .. import tm_spring
    game = _game_or_404(db, game_id)
    if game.game_type_code != "tm":
        raise HTTPException(400, "TM only")
    f = (faction or "").strip().lower()
    me = f if f in tm_spring.ORDER and _tm_plays(game, current_user, f) else None
    out = tm_spring.view(db, game, me) or {"stage": None}
    if me == "france" and out.get("current") == me:           # 21.7 (c): which of its two ways France can pay
        cards, res = _barcelona_gifts(db, game, next(p for p in game.players if p.faction == me))
        out["barcelona"] = {"two": len(cards) > 1, "resource": bool(cards and res)}
    if me:
        from .. import tm_plans
        out["my_plans"] = tm_plans.of(game, me)
    return out


@router.post("/games/{game_id}/tm/spring/naval")
def tm_spring_naval(game_id: int, data: _TmSpringIn, faction: Optional[str] = Query(None),
                    db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user)):
    """10, Naval Escort: one squadron home port -> explored Ocean Zone or back (frm empty: none)."""
    from .. import tm_spring
    game, f, _t = _tm_dipl_actor(db, game_id, faction, current_user)
    try:
        tm_spring.naval_move(db, game, f, data.frm, data.to, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return tm_spring.view(db, game, f) or {"stage": None}


@router.post("/games/{game_id}/tm/spring/deploy")
def tm_spring_deploy(game_id: int, data: _TmSpringIn, faction: Optional[str] = Query(None),
                     db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user)):
    """10, Troop Deployment: all of the player's deployments at once ({plans:
    [{power, origin, units, leaders, dest} | {power, skip}]}), or War
    Preparations first ({war_prep, power, wp_key}), or what the Plague took of
    those that left it ({losses})."""
    from .. import tm_spring
    game, f, _t = _tm_dipl_actor(db, game_id, faction, current_user)
    try:
        if data.war_prep:
            tm_spring.play_war_preparations(db, game, f, data.power, data.wp_key,
                                            current_user.id, current_user.display_name)
        elif data.losses:
            tm_spring.plague_losses(db, game, f, data.losses, current_user.id, current_user.display_name)
        else:
            tm_spring.deploy_all(db, game, f, data.plans, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return tm_spring.view(db, game, f) or {"stage": None}


@router.post("/games/{game_id}/tm/spring/skip")
def tm_spring_skip(game_id: int, db: Session = Depends(get_db),
                   current_user: his_models.User = Depends(get_castle_user)):
    """Moderator: close the Spring deployments (done by hand)."""
    from .. import tm_spring
    game = _game_or_404(db, game_id)
    if not any(p.user_id == current_user.id and p.faction == "moderator" for p in game.players):
        raise HTTPException(403, "Moderator only")
    tm_spring.skip_all(db, game, current_user.id, current_user.display_name)
    db.commit()
    return {"ok": True}


# ── TM-074 Espionage, in the Headline Phase before the reveal ────────────────

class _TmEspIn(BaseModel):
    target: Optional[str] = None
    card_id: Optional[int] = None


@router.get("/games/{game_id}/tm/espionage")
def tm_espionage_get(game_id: int, faction: Optional[str] = Query(None),
                     db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user)):
    """What the caller may do with Espionage now (only its holder is told he may play it)."""
    from .. import tm_espionage
    game = _game_or_404(db, game_id)
    if game.game_type_code != "tm":
        raise HTTPException(400, "TM only")
    f = (faction or "").strip().lower()
    me = f if f in tm_espionage.ORDER and _tm_plays(game, current_user, f) else None
    return tm_espionage.view(db, game, me)


@router.post("/games/{game_id}/tm/espionage/play")
def tm_espionage_play(game_id: int, data: _TmEspIn, faction: Optional[str] = Query(None),
                      db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user)):
    """The holder plays Espionage on an opponent, before the Headlines are revealed."""
    from .. import tm_espionage
    game, f, _t = _tm_dipl_actor(db, game_id, faction, current_user)
    try:
        tm_espionage.play(db, game, f, data.target, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return tm_espionage.view(db, game, f)


@router.post("/games/{game_id}/tm/espionage/pick")
def tm_espionage_pick(game_id: int, data: _TmEspIn, faction: Optional[str] = Query(None),
                      db: Session = Depends(get_db), current_user: his_models.User = Depends(get_castle_user)):
    from .. import tm_espionage
    game, f, _t = _tm_dipl_actor(db, game_id, faction, current_user)
    try:
        tm_espionage.pick(db, game, f, data.card_id, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return tm_espionage.view(db, game, f)



"""
CASTLE game management — create, list, get, log, and all game-level actions.
"""
from ..rng import rng_for
import logging
from datetime import datetime, timezone, timedelta
from typing import List, Literal, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session, joinedload, selectinload

from ...database import get_db
from ... import models as his_models
from ..auth import get_castle_user
from .. import models as castle_models, deck_engine, commands
from ..schemas import (
    CastleMeOut,
    CastleUserOut,
    CastleGameCreate,
    CastleGameOut,
    CastleActionCreate,
    CastleActionLogOut,
    CastleCardInstanceOut,
    CastlePlayerReplace,
    CastleVariablesUpdate,
    CastleDiceRequest,
    CastleDiceResult,
    CastleMessageRequest,
    CastleGiveCardRequest,
    CastleActiveEventResolve,
    CastleRandomDiscardRequest,
    CastleShowCardRequest,
    CastleShowHandPublicRequest,
    CastleHREPreferenceRequest,
    CastleShownCardOut,
    NostradamusStartRequest,
    NostradamusPickRequest,
    PolishElectionStartRequest,
    PolishElectionSubmitRequest,
    Tm090RulerFallsIllRequest,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/castle", tags=["castle"])


# ── Auth / users ──────────────────────────────────────────────────────────────

@router.get("/me", response_model=CastleMeOut)
def castle_me(current_user: his_models.User = Depends(get_castle_user)):
    return {
        "id": current_user.id,
        "email": current_user.email,
        "display_name": current_user.display_name,
        "role": current_user.role,
        "theme_pref": current_user.theme_pref or "auto",
        "lang_pref": current_user.lang_pref,
    }


class ThemeIn(BaseModel):
    theme_pref: str


@router.put("/me/theme")
def castle_set_theme(
    data: ThemeIn,
    current_user: his_models.User = Depends(get_castle_user),
    db: Session = Depends(get_db),
):
    """Save the player's colour scheme (auto / light / dark), shared with the hub."""
    if data.theme_pref not in ("auto", "light", "dark"):
        raise HTTPException(status_code=422, detail="theme_pref must be auto, light or dark")
    current_user.theme_pref = data.theme_pref
    db.commit()
    return {"theme_pref": current_user.theme_pref}


class LangIn(BaseModel):
    lang_pref: Literal["en", "es", "zh"]


@router.put("/me/lang")
def castle_set_lang(
    data: LangIn,
    current_user: his_models.User = Depends(get_castle_user),
    db: Session = Depends(get_db),
):
    """Save the player's language, shared with the hub (pages, notifications, emails)."""
    current_user.lang_pref = data.lang_pref
    db.commit()
    return {"lang_pref": current_user.lang_pref}


@router.get("/users", response_model=List[CastleUserOut])
def search_users(
    q: str = Query("", description="Search by display name"),
    db: Session = Depends(get_db),
    _: his_models.User = Depends(get_castle_user),
):
    """Search HIS users by display name for player assignment."""
    query = db.query(his_models.User)
    if q.strip():
        pat = f"%{q.strip()}%"
        full_name = func.concat(his_models.User.first_name, ' ', his_models.User.last_name)
        query = query.filter(
            or_(
                his_models.User.first_name.ilike(pat),
                his_models.User.last_name.ilike(pat),
                full_name.ilike(pat),
            )
        )
    return query.order_by(his_models.User.first_name, his_models.User.last_name).limit(50).all()


# ── Games ─────────────────────────────────────────────────────────────────────

@router.post("/games", response_model=CastleGameOut, status_code=201)
def create_game(
    data: CastleGameCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Create a game and immediately start it (deck initialized, home cards dealt)."""
    from ..game_types import spec_for
    if spec_for(data.game_type_code).retired:
        raise HTTPException(400, f"{spec_for(data.game_type_code).name} is no longer played in CASTLE")
    from ..games.cos import setup as COS
    _MAX_TURNS_BY_GAME = {"vq": 7, "tm": 7, "ie": 7, "pip": 6, "cos": COS.MAX_YEARS}
    forced_max_turns = _MAX_TURNS_BY_GAME.get(data.game_type_code, data.max_turns)

    # Reject duplicate names within the same game type. Two people who both
    # picked the same table name should hit an error instead of ending up
    # with two separate games; more importantly, a user double-clicking
    # "Create Game" no longer produces 2–3 identical rows.
    trimmed_name = (data.name or "").strip()
    if not trimmed_name:
        raise HTTPException(400, "Game name is required")
    dup = (
        db.query(castle_models.CastleGame)
        .filter(
            castle_models.CastleGame.game_type_code == data.game_type_code,
            func.lower(castle_models.CastleGame.name) == trimmed_name.lower(),
            castle_models.CastleGame.deleted_at.is_(None),
        )
        .first()
    )
    if dup is not None:
        raise HTTPException(
            409,
            f"There is already a {data.game_type_code.upper()} game called "
            f"'{dup.name}'. Pick a different name.",
        )

    # Moderator integrity: the moderator can't also be one of the regular
    # players (they could cheat). Exception: a true solo game where the same
    # user is every regular player is allowed.
    mod_assignment = next((a for a in data.players if a.faction == "moderator"), None)
    if mod_assignment is not None:
        non_mod_user_ids = {a.user_id for a in data.players if a.faction != "moderator"}
        if mod_assignment.user_id in non_mod_user_ids and len(non_mod_user_ids) > 1:
            raise HTTPException(
                400,
                "The moderator can't also be one of the players. The only exception is a solo game where every player is the same user.",
            )

    game = castle_models.CastleGame(
        game_type_code=data.game_type_code,
        name=data.name,
        status="setup",
        created_by_id=current_user.id,
        max_turns=forced_max_turns,
        game_variables={},
    )
    db.add(game)
    db.flush()
    # Phase 0: the creation (setup, first shuffles) is the game's first command.
    commands.begin_setup_command(db, game, request)

    # Default hand sizes per game type — applied at player creation so the value
    # is always correct even if start_game fails or is called later.
    _DEFAULT_HAND_SIZES = {
        "vq": {"ottoman": 4, "spain": 6, "england": 4, "france": 4, "hre": 4, "protestant": 4},
        "tm": {"muslim": 4, "portugal": 5, "spain": 6, "france": 4},
        "ie": {"germany": 3, "uk": 3, "france": 3, "austria": 3, "russia": 3, "ottoman": 4},
        # PIP turn-1 hand = cards from keys + ruler bonus cards:
        #   seljuk    0 keys (1) + Tughril    (+4) = 5
        #   byzantium 6 keys (4) + Theodora   (+0) = 4
        #   hre      11 keys (6) + Agnes      (+0) = 6
        #   normandy  1 key  (2) + William II (+3) = 5
        #   papacy    2 keys (2) + Leo IX     (+0) = 2
        "pip": {"seljuk": 5, "byzantium": 5, "hre": 6, "normandy": 5, "papacy": 2},
        # CoS: the New Year draw, 3 Main Event + 3 Response cards
        "cos": {p: COS.HAND_SIZE for p in COS.ORDER},
    }
    game_hand_sizes = _DEFAULT_HAND_SIZES.get(data.game_type_code, {})

    # PIP scenario-start victory points (from keys; Normandy also +1 per fortress,
    # 1 at start). Byzantium = 14 from its 7 keys (incl. Ani).
    _PIP_START_VP = {"byzantium": 14, "hre": 8, "papacy": 3, "normandy": 3, "seljuk": 0}

    # Add all player assignments.
    for seat, assignment in enumerate(data.players):
        hand_size = game_hand_sizes.get(assignment.faction, assignment.cards_next_turn)
        start_vp = _PIP_START_VP.get(assignment.faction, 0) if data.game_type_code == "pip" else 0
        player = castle_models.CastleGamePlayer(
            game_id=game.id,
            user_id=assignment.user_id,
            faction=assignment.faction,
            seat_order=seat,
            status="confirmed",
            joined_at=datetime.now(timezone.utc),
            cards_next_turn=hand_size,
            current_vp=start_vp,
        )
        db.add(player)

    # NOTE: we deliberately do NOT add the creator as a player when they didn't
    # assign themselves a faction. A creator who is neither a player nor the
    # moderator is just an organiser/observer — adding a faction-less player row
    # made the game show up in their "My Games" with role "?" and sent the game
    # screen into an infinite "Loading…" loop (no faction to select). Creator
    # permissions are enforced via game.created_by_id, so no player row is
    # needed; they can open the game as an observer from "All Games".

    # Every game starts on Turn 1. PIP's Turn 1 has a pre-deal opening (Battle of
    # Civitate) handled by the game_variables.pip_turn1 state machine.
    db.add(castle_models.CastleGameState(game_id=game.id, current_turn=1))
    db.flush()

    try:
        deck_engine.start_game(db, game, current_user.id, current_user.display_name)
    except ValueError:
        # No cards imported yet — still create game but skip deck init
        game.status = "active"
        _append_log(db, game.id, current_user, "game_created", {
            "game_name": data.name,
            "game_type": data.game_type_code,
            "note": "no cards imported yet",
        })

    db.commit()
    db.refresh(game)
    return game


def _attach_last_activity(db: Session, games: list) -> list:
    """Attach last_activity_at to each game instance from the action log."""
    if not games:
        return games
    game_ids = [g.id for g in games]
    rows = (
        db.query(
            castle_models.CastleActionLog.game_id,
            func.max(castle_models.CastleActionLog.created_at).label("last_at"),
        )
        .filter(castle_models.CastleActionLog.game_id.in_(game_ids))
        .group_by(castle_models.CastleActionLog.game_id)
        .all()
    )
    last_map = {r.game_id: r.last_at for r in rows}
    for g in games:
        g.last_activity_at = last_map.get(g.id)
    return games


def _attach_waits(db: Session, games: list, user_id: int) -> list:
    """Whom each table waits for (castle/waits.py); a failure leaves the list without it."""
    from .. import waits
    try:
        of = waits.of_games(db, games, user_id)
    except Exception:   # noqa: BLE001
        logger.exception("CASTLE games list: whom the tables wait for")
        of = {}
    for g in games:
        w = of.get(g.id) or {}
        g.my_wait, g.waiting_for = w.get("my_wait"), w.get("waiting_for")
    return games


@router.get("/games/waiting")
def games_waiting(
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """The tables that wait for the reader, the longest wait first."""
    from .. import waits
    return waits.open_for(db, current_user.id)


@router.get("/games", response_model=List[CastleGameOut])
def list_games(
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    games = (
        db.query(castle_models.CastleGame)
        .join(
            castle_models.CastleGamePlayer,
            castle_models.CastleGamePlayer.game_id == castle_models.CastleGame.id,
        )
        .filter(
            castle_models.CastleGamePlayer.user_id == current_user.id,
            castle_models.CastleGame.deleted_at.is_(None),
        )
        # Eager-load players and their users so serialization doesn't fire a
        # separate query per game (and per player) — avoids N+1 on the list.
        .options(
            selectinload(castle_models.CastleGame.players)
            .joinedload(castle_models.CastleGamePlayer.user)
        )
        .order_by(castle_models.CastleGame.created_at.desc())
        .all()
    )
    return _attach_waits(db, _attach_last_activity(db, games), current_user.id)


@router.get("/games/all", response_model=List[CastleGameOut])
def list_all_games(
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Return all games — used for the observer / all-games view."""
    games = (
        db.query(castle_models.CastleGame)
        .filter(castle_models.CastleGame.deleted_at.is_(None))
        # Eager-load players + users to avoid an N+1 across every game.
        .options(
            selectinload(castle_models.CastleGame.players)
            .joinedload(castle_models.CastleGamePlayer.user)
        )
        .order_by(castle_models.CastleGame.created_at.desc())
        .all()
    )
    return _attach_last_activity(db, games)


def _heal_orphan_committed_cards(
    db: Session, game: castle_models.CastleGame
) -> int:
    """Return cards stuck in the 'headlines_committed' or 'election_committed'
    states back to 'in_hand' when no active Headlines/Election phase claims
    them.

    Symptom this repairs: after a Headlines or Election phase resolves,
    a card can end up left in a *_committed state (e.g. a partial rollback,
    an interrupted resolve, an old bug). That card would still count in
    per-player hand totals (which include the committed states so the
    submission can't be inferred) but would NOT appear in the owner's
    own hand view — so the summary reads N and the player only sees N-1
    cards.

    Only runs when the game is unambiguously outside those phases:
      - No CastleHeadlinesPhase for the current turn, or the phase's
        status is 'completed' or 'skipped'.
      - game_variables has no 'polish_election' key.

    Returns the number of cards healed. Logged as 'auto_heal_orphan_card'
    so the moderator can audit what moved."""
    headlines_active = False
    turn = game.current_turn or 1
    hp = (
        db.query(castle_models.CastleHeadlinesPhase)
        .filter(
            castle_models.CastleHeadlinesPhase.game_id == game.id,
            castle_models.CastleHeadlinesPhase.turn_number == turn,
        )
        .first()
    )
    if hp is not None and hp.status in ("pending", "revealed"):
        headlines_active = True
    election_active = "polish_election" in (game.game_variables or {})

    orphan_states = []
    if not headlines_active:
        orphan_states.append("headlines_committed")
    if not election_active:
        orphan_states.append("election_committed")
    if not orphan_states:
        return 0

    orphans = (
        db.query(castle_models.CastleGameCardInstance)
        .options(joinedload(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.game_id == game.id,
            castle_models.CastleGameCardInstance.state.in_(orphan_states),
        )
        .all()
    )
    if not orphans:
        return 0

    from .. import deck_engine
    # A repair made while reading: recorded as a system command (with the
    # game's lock), so the command log still accounts for every change.
    commands.begin_system_command(db, game, "system.heal_orphan_cards",
                                  {"instances": sorted(i.id for i in orphans)})
    faction_by_pid = {p.id: p.faction for p in game.players}
    for inst in orphans:
        inst.state = "in_hand"
    db.flush()
    for inst in orphans:
        deck_engine._log(
            db, game.id, turn, None, "system",
            "auto_heal_orphan_card", {
                "faction": faction_by_pid.get(inst.held_by_player_id),
                "card_natural_id": inst.card.card_natural_id if inst.card else None,
                "card_name": inst.card.name if inst.card else None,
            },
            card_instance_id=inst.id,
        )
    db.commit()
    return len(orphans)


@router.get("/games/{game_id}", response_model=CastleGameOut)
def get_game(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)

    # Self-heal orphan committed cards before counting — see helper for
    # the full failure mode this repairs.
    _heal_orphan_committed_cards(db, game)

    # Populate hand counts per player. During a Headlines submission phase
    # we also count cards in the "headlines_committed" and
    # "election_committed" states so that other players can't deduce how
    # many (or what type of) cards a player has committed by watching
    # their hand totals drop. Removing an election-committed card from
    # the visible count leaks whether the first submitter played a HC,
    # a treasure, a regular card, or passed.
    instances = (
        db.query(castle_models.CastleGameCardInstance)
        .options(joinedload(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.game_id == game_id,
            # Secret-commit states still count toward the visible hand so an
            # opponent can't tell what (HC vs regular) was committed — e.g. a
            # PIP edict submission must not reveal whether a Home Card was used.
            castle_models.CastleGameCardInstance.state.in_(
                ("in_hand", "headlines_committed", "election_committed",
                 "edict_committed", "macedonian_committed", "chivalry_committed")
            ),
        ).all()
    )
    # [hc, regular, treasures, naval, caravan]
    count_map = {p.id: [0, 0, 0, 0, 0] for p in game.players}
    for inst in instances:
        pid = inst.held_by_player_id
        if pid not in count_map:
            continue
        # National Goals are private — never expose their count to opponents.
        if inst.deck_type == "ng":
            continue
        if inst.deck_type == "treasures":
            count_map[pid][2] += 1
        elif inst.deck_type == "naval":
            count_map[pid][3] += 1
        elif inst.deck_type == "caravan":
            count_map[pid][4] += 1
        elif inst.card.card_type == "home" or inst.card.is_home_card:
            count_map[pid][0] += 1
        else:
            count_map[pid][1] += 1
    for p in game.players:
        c = count_map.get(p.id, [0, 0, 0, 0, 0])
        p.hand_hc = c[0]
        p.hand_regular = c[1]
        p.hand_treasures = c[2]
        p.hand_naval = c[3]
        p.hand_caravan = c[4]

    # Same-snapshot fingerprint for the client's auto-refresh (computed
    # before the per-viewer scrub below, so it matches /sync-token).
    game.sync_token = _compute_sync_token(db, game)

    game.viewer_factions = sorted(p.faction for p in game.players if p.user_id == current_user.id and p.faction
                                  and p.status == "confirmed")

    # Filter HRE preference: only visible to HRE player and moderator
    gv = dict(game.game_variables or {})
    if "hre_preference" in gv:
        my_factions = {p.faction for p in game.players if p.user_id == current_user.id}
        if "hre" not in my_factions and "moderator" not in my_factions:
            gv.pop("hre_preference", None)
            game.game_variables = gv

    return game


def _seat_of(db: Session, game_id: int, faction: Optional[str]):
    """The player who holds a faction's seat now: a confirmed seat, the latest
    if there were ever two. A card given or shown 'to France' goes to whoever
    plays France, never to a seat that is no longer in play."""
    if not faction:
        return None
    q = db.query(castle_models.CastleGamePlayer).filter(
        castle_models.CastleGamePlayer.game_id == game_id,
        castle_models.CastleGamePlayer.faction == faction)
    return (q.filter(castle_models.CastleGamePlayer.status == "confirmed")
            .order_by(castle_models.CastleGamePlayer.id.desc()).first()
            or q.order_by(castle_models.CastleGamePlayer.id.desc()).first())


def _log_copy(entry, data: dict):
    return castle_models.CastleActionLog(
        id=entry.id, game_id=entry.game_id, turn_number=entry.turn_number,
        user_id=entry.user_id, user_name=entry.user_name,
        action_type=entry.action_type, card_instance_id=entry.card_instance_id,
        action_data=data, sequence_number=entry.sequence_number,
        created_at=entry.created_at,
    )


# Where a card lies face up. A card the moderator moves from a hidden place to another (a hand, the deck, the
# loot) is named to nobody else (17: "never named in the journal"; audit 4, MOD-1); TM
_FACE_UP = frozenset({"discarded", "hc_discarded", "removed", "in_play", "on_board", "on_board_pt"})


def _seen_by_all(moved: dict) -> bool:
    return moved.get("from_state") in _FACE_UP or moved.get("to_state") in _FACE_UP


@router.get("/games/{game_id}/log", response_model=List[CastleActionLogOut])
def get_game_log(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    entries = (
        db.query(castle_models.CastleActionLog)
        .filter(castle_models.CastleActionLog.game_id == game_id)
        .order_by(castle_models.CastleActionLog.sequence_number)
        .all()
    )
    # Determine the requesting user's factions (can have multiple)
    my_factions = {p.faction for p in game.players if p.user_id == current_user.id and p.faction}
    is_mod = "moderator" in my_factions
    # Card names only those who held the card may read: who drew it, who gave and who got it, and the
    # owner of a settlement whose resource lies face down (TM 16.6). The page writes "a card" for all.
    _SECRET_TYPES = {"draw_card": ("faction",), "give_card": ("from_faction", "to_faction"),
                     "colony_refill": ("faction",)}
    tm = game.game_type_code == "tm"
    if tm:                               # a card given back to a hand, and one the moderator moves out of sight (below)
        _SECRET_TYPES.update(auto_heal_orphan_card=("faction",), admin_move_card=("from_faction", "to_faction"))
    result = []
    from ..rng import SEAL_LOG_TYPES, seal_public
    hide_seal = current_user.role != his_models.UserRole.admin and not seal_public()   # rollout gate: commitments only, never seeds
    for entry in entries:
        if hide_seal and entry.action_type in SEAL_LOG_TYPES:
            continue
        if tm and entry.action_type == "tm_pass_plan_failed" and (entry.action_data or {}).get("faction") not in my_factions:
            continue                     # a pass decided ahead is only its player's (tm_plans; lines written before 27 Dec 2026)
        # The journal is one public record, the same for everyone: who saw a
        # shown hand or card is not in it (see /shown-cards for that).
        if entry.action_type == "show_cards":
            d = entry.action_data or {}
            if "to_user_id" in d or "to_faction" in d:
                entry = _log_copy(entry, {k: v for k, v in d.items() if k not in ("to_user_id", "to_faction")})
        if entry.action_type in _SECRET_TYPES and not is_mod and not (
                entry.action_type == "admin_move_card" and _seen_by_all(entry.action_data or {})):
            data = dict(entry.action_data or {})
            may = {data.get(k) for k in _SECRET_TYPES[entry.action_type]}
            if entry.action_type == "colony_refill" and data.get("owner_faction"):
                may = {data["owner_faction"]}                # whoever pressed the button is not its owner
            if not my_factions & may:
                data.pop("card_name", None)
                data.pop("card_natural_id", None)
                entry = _log_copy(entry, data)
        if tm and entry.action_type == "tm_barcelona" and not is_mod and not my_factions & {"france", "spain"}:
            # 20.7: the cards given to Spain are named only to who gave and who got them
            data = dict(entry.action_data or {})
            if data.get("given"):
                data["given_n"] = len(data.pop("given"))
                entry = _log_copy(entry, data)
        if tm and entry.action_type == "tm_ransom_paid" and not is_mod:
            # the owner's ruling of 26 Dec 2026: the card paid is named to who paid and who got it
            data = dict(entry.action_data or {})
            if data.get("card") and not my_factions & {data.get("faction"), data.get("captor")}:
                data.pop("card")
                entry = _log_copy(entry, data)
        if tm and not is_mod and entry.card_instance_id is not None \
                and not any((entry.action_data or {}).get(k) for k in ("card_name", "card_natural_id")):
            # 6.3: the number of a card the line does not name tells which it is, once another line
            # names that number (schemas._scrub_tm_ids)
            entry = _log_copy(entry, dict(entry.action_data or {}))
            entry.card_instance_id = None
        result.append(entry)
    return result


@router.post("/games/{game_id}/actions", response_model=CastleActionLogOut, status_code=201)
def log_action(
    game_id: int,
    data: CastleActionCreate,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    _assert_participant(game, current_user)
    if game.status not in ("setup", "active"):
        raise HTTPException(400, "Game is not active")
    # the engine reads the journal (which cards were played as events this turn, 6.2) and
    # everybody trusts it: a player does not write its lines (audit, 26 Dec 2026)
    from .. import acting as _acting
    _acting.tm_manual_only_moderator(game, current_user.id, "write a line of the game's journal")
    entry = _append_log(db, game_id, current_user, data.action_type, data.action_data,
                        card_instance_id=data.card_instance_id)
    db.commit()
    db.refresh(entry)
    return entry


# ── Player management ─────────────────────────────────────────────────────────

@router.patch("/games/{game_id}/players/{faction}", response_model=CastleGameOut)
def replace_player(
    game_id: int,
    faction: str,
    data: CastlePlayerReplace,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Replace the player in a faction slot. Allowed by creator, moderator, admin, or self."""
    game = _get_game_or_404(db, game_id)
    player = db.query(castle_models.CastleGamePlayer).filter(
        castle_models.CastleGamePlayer.game_id == game_id,
        castle_models.CastleGamePlayer.faction == faction,
    ).first()
    if not player:
        raise HTTPException(404, f"No player in faction '{faction}'")

    # Permission check
    is_creator = game.created_by_id == current_user.id
    is_admin   = _admin_outside(game, current_user)
    is_moderator_player = db.query(castle_models.CastleGamePlayer).filter(
        castle_models.CastleGamePlayer.game_id == game_id,
        castle_models.CastleGamePlayer.faction == "moderator",
        castle_models.CastleGamePlayer.user_id == current_user.id,
    ).first() is not None
    if not (is_creator or is_admin or is_moderator_player):
        raise HTTPException(403, "Not authorized to change this player slot")

    # Verify new user exists
    new_user = db.query(his_models.User).filter(his_models.User.id == data.new_user_id).first()
    if not new_user:
        raise HTTPException(404, "User not found")

    # Moderator integrity: after the swap, the moderator can't also be one of
    # the regular players, unless every regular player is the same user (solo).
    mod_user_id = next(
        (p.user_id for p in game.players if p.faction == "moderator" and p.id != player.id),
        None,
    )
    # If we're swapping the moderator slot itself, the new user_id is the
    # incoming mod_user_id.
    if player.faction == "moderator":
        mod_user_id = data.new_user_id
    non_mod_user_ids = {
        (data.new_user_id if p.id == player.id else p.user_id)
        for p in game.players
        if (p.faction != "moderator" if p.id != player.id else faction != "moderator")
    }
    if mod_user_id is not None and mod_user_id in non_mod_user_ids and len(non_mod_user_ids) > 1:
        raise HTTPException(
            400,
            "The moderator can't also be one of the players. The only exception is a solo game where every player is the same user.",
        )

    old_name, old_id = player.user.display_name if player.user else str(player.user_id), player.user_id
    player.user_id = data.new_user_id
    # what the one who leaves had decided in private (a planned pass, plans, window orders) goes with them
    from ..game_types import spec_for
    keys = spec_for(game.game_type_code).undo_keep_keys
    if old_id != data.new_user_id and any(faction in ((game.game_variables or {}).get(k) or {}) for k in keys):
        gv = dict(game.game_variables)
        for k in keys & set(gv):
            gv[k] = {f: v for f, v in (gv[k] or {}).items() if f != faction}
        game.game_variables = gv
    db.flush()

    _append_log(db, game_id, current_user, "player_replaced", {
        "faction": faction,
        "old_user_id": old_id,
        "old_user_name": old_name,
        "new_user_id": data.new_user_id,
        "new_user_name": new_user.display_name,
    })
    db.commit()
    db.refresh(game)
    return game


# ── Ruler death / undo ────────────────────────────────────────────────────────

@router.post("/games/{game_id}/rulers/{faction}/rip", response_model=CastleGameOut)
def kill_ruler(
    game_id: int,
    faction: str,
    successor: Optional[str] = Body(None, embed=True),
    renounce: bool = Body(False, embed=True),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Mark the current ruler of `faction` as dead. Any confirmed player or
    moderator can press it — the UI shows a non-reversible confirmation. PIP
    passes the chosen `successor` (or 'regency' when none is available).
    `renounce=True` (Benedict X only) steps the Pope down without retiring him,
    so he stays available for a future Conclave."""
    game = _get_game_or_404(db, game_id)
    is_player_or_mod = any(
        p.user_id == current_user.id and p.status == "confirmed"
        for p in game.players
    )
    if not is_player_or_mod:
        raise HTTPException(403, "Only players or the moderator can mark a ruler as dead")
    try:
        deck_engine.kill_ruler(db, game, faction, current_user.id, current_user.display_name, successor=successor, renounce=renounce)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    db.refresh(game)
    return game


@router.post("/games/{game_id}/rulers/{faction}/revive", response_model=CastleGameOut)
def revive_ruler(
    game_id: int,
    faction: str,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Undo the most recent death for `faction`. The moderator
    only, for accidental clicks."""
    game = _get_game_or_404(db, game_id)
    acting_as_mod = any(
        p.user_id == current_user.id and p.faction == "moderator" and p.status == "confirmed"
        for p in game.players
    )
    if not acting_as_mod:
        raise HTTPException(403, "Only the moderator can undo a death")
    try:
        deck_engine.revive_ruler(db, game, faction, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    db.refresh(game)
    return game


def _orphan_steward_user_id(game: castle_models.CastleGame) -> Optional[int]:
    """The player who may appoint a moderator for an orphaned table, or None.

    A table is orphaned when it has no moderator AND its creator holds no seat
    (a faction-less legacy organiser row is not a seat). Nobody inside the game
    could then appoint a moderator, so the first seated player in impulse order
    is allowed to. KEEP IN SYNC with _orphanStewardUserId in castle-app.js.
    """
    if any(p.faction == "moderator" for p in game.players):
        return None
    seated = [p for p in game.players if p.faction and p.faction != "moderator"]
    if not seated or any(p.user_id == game.created_by_id for p in seated):
        return None
    from .diplomacy import _faction_order
    order = _faction_order(game)
    by_faction = {p.faction: p for p in seated}
    for faction in order:
        if faction in by_faction:
            return by_faction[faction].user_id
    # Factions outside the known order: fall back to seat order.
    return min(seated, key=lambda p: (p.seat_order is None, p.seat_order or 0)).user_id


@router.post("/games/{game_id}/moderator", response_model=CastleGameOut)
def add_moderator(
    game_id: int,
    data: CastlePlayerReplace,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Add a moderator slot to an existing game. Creator or admin — or, on an
    orphaned table (no moderator, creator not seated), the first player in
    impulse order. Only allowed if the game does not yet have a moderator."""
    game = _get_game_or_404(db, game_id)
    is_creator = game.created_by_id == current_user.id
    is_admin   = current_user.role == his_models.UserRole.admin
    is_steward = _orphan_steward_user_id(game) == current_user.id
    if not (is_creator or is_admin or is_steward):
        raise HTTPException(
            403,
            "Only the game creator, an admin or — on a table without moderator "
            "whose creator isn't playing — the first player in impulse order "
            "can add a moderator",
        )

    existing_mod = db.query(castle_models.CastleGamePlayer).filter(
        castle_models.CastleGamePlayer.game_id == game_id,
        castle_models.CastleGamePlayer.faction == "moderator",
    ).first()
    if existing_mod:
        raise HTTPException(400, "This game already has a moderator")

    new_user = db.query(his_models.User).filter(his_models.User.id == data.new_user_id).first()
    if not new_user:
        raise HTTPException(404, "User not found")

    # Same moderator-integrity rule as create_game: the chosen moderator can't
    # also be one of the regular players, unless the game is a solo (every
    # regular player is the same user).
    non_mod_user_ids = {p.user_id for p in game.players if p.faction != "moderator"}
    if data.new_user_id in non_mod_user_ids and len(non_mod_user_ids) > 1:
        raise HTTPException(
            400,
            "The moderator can't also be one of the players. The only exception is a solo game where every player is the same user.",
        )
    # A player appointing a moderator for an orphaned table may not appoint
    # themselves nor any other player of the game — no solo exception here.
    if is_steward and not (is_creator or is_admin):
        if data.new_user_id == current_user.id or data.new_user_id in non_mod_user_ids:
            raise HTTPException(
                400,
                "The moderator must be someone outside this game — not you and "
                "not any of its players.",
            )

    seat = max((p.seat_order or 0) for p in game.players) + 1 if game.players else 0
    db.add(castle_models.CastleGamePlayer(
        game_id=game_id,
        user_id=data.new_user_id,
        faction="moderator",
        seat_order=seat,
        status="confirmed",
        joined_at=datetime.now(timezone.utc),
    ))
    db.flush()

    _append_log(db, game_id, current_user, "moderator_added", {
        "faction": "moderator",
        "new_user_id": data.new_user_id,
        "new_user_name": new_user.display_name,
    })
    db.commit()
    db.refresh(game)
    return game


# ── Game variables (VP, hand sizes, custom variables) ─────────────────────────

def _compute_sync_token(db: Session, game: castle_models.CastleGame) -> str:
    """A cheap fingerprint of everything a client renders, for auto-refresh.

    Clients compare it and reload only when it changes. Board saves are silent
    in the journal (no log row), so the token hashes the board state and the
    player rows too, not just the last log sequence number. Compute it on the
    true state, before any per-viewer scrubbing."""
    import hashlib
    import json as _json
    from sqlalchemy import func as _func
    max_seq = (
        db.query(_func.max(castle_models.CastleActionLog.sequence_number))
        .filter(castle_models.CastleActionLog.game_id == game.id)
        .scalar()
    ) or 0
    players = sorted(
        (p.faction or "", p.user_id, p.current_vp, p.cards_next_turn,
         bool(p.passed_current_turn), p.status)
        for p in game.players
    )
    gv = {k: v for k, v in (game.game_variables or {}).items() if k not in ("tm_resp_cfg", "tm_esp_private", "ie_event", "ie_resp")}
    if game.game_type_code == "tm":
        # what a player saves in private (the card windows, a pass decided ahead, the battle orders,
        # who a moment waits for) shows nowhere else either; that a moment is open, everybody sees
        from .. import deck_engine
        for k in ("tm_window_cfg", "tm_pass_plan", "tm_plans", "tm_battle_orders", deck_engine.GATE):
            gv.pop(k, None)
        gv["tm_moment"] = bool(deck_engine.tm_gate(game.game_variables or {}, game.current_turn or 1))
    blob = _json.dumps(
        [game.current_turn, game.status, max_seq, gv, players],
        sort_keys=True, separators=(",", ":"), default=str,
    )
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()


@router.post("/games/{game_id}/live-ticket")
def game_live_ticket(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """A two-minute ticket to open the live channel of this game (castle/live.py):
    EventSource cannot send the Bearer header, so the page asks for this first."""
    from .. import live
    _get_game_or_404(db, game_id)
    return {"ticket": live.make_ticket(current_user.id, game_id), "enabled": live.enabled()}


@router.get("/games/{game_id}/live")
async def game_live(game_id: int, request: Request, ticket: str = Query(""), page: str = Query("", max_length=40),
                    visible: bool = Query(False)):
    """Server-Sent Events: a ping every 15 s and a line whenever the game changes.
    No database session is held while the stream is open."""
    from fastapi.responses import StreamingResponse
    from starlette.concurrency import run_in_threadpool
    from .. import live
    from ...database import SessionLocal
    if not live.enabled():
        raise HTTPException(404, "The live channel is off")
    uid = live.check_ticket(ticket, game_id)
    if uid is None:
        raise HTTPException(401, "Invalid or expired live ticket")

    def _exists() -> bool:
        db = SessionLocal()
        try:
            return db.query(castle_models.CastleGame.id).filter(
                castle_models.CastleGame.id == game_id,
                castle_models.CastleGame.deleted_at.is_(None)).first() is not None
        finally:
            db.close()
    if not await run_in_threadpool(_exists):
        raise HTTPException(404, "Game not found")
    return StreamingResponse(
        live.stream(game_id, request.is_disconnected, uid, page, visible),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no",
                 "Connection": "keep-alive"},
    )


@router.get("/games/{game_id}/sync-token")
def game_sync_token(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Poll target for auto-refresh: same token GET /games/{id} carries."""
    game = _get_game_or_404(db, game_id)
    return {"token": _compute_sync_token(db, game)}


# A board save never empties a map at one stroke. On 13 November 2026 a PIP
# map in production was replaced by two leaders: one player's browser had
# failed to load the board file, so its copy of the map was still empty, and it
# saved that copy (with no base, so nothing could merge it). The browser now
# refuses to do that; this is the server's half of the guard, for every client.
_MAP_KEYS = ("pip_markers", "tm_markers", "ie_markers")
_MAP_GUARD_MIN = 20          # maps smaller than this are left alone


def _refuse_map_wipe(old_vars: dict, new_vars: dict, sent: dict, game_id: Optional[int] = None,
                     user_id: Optional[int] = None) -> None:
    for k in _MAP_KEYS:
        if k not in sent:
            continue
        before, after = old_vars.get(k), new_vars.get(k)
        if not isinstance(before, list) or len(before) < _MAP_GUARD_MIN:
            continue
        n_after = len(after) if isinstance(after, list) else 0
        if n_after < len(before) // 2:
            logger.warning("refused a save of %s: %d counters -> %d", k, len(before), n_after)
            from ..client_events import record_apart
            record_apart("map_guard", f"refused a save of {k}: {len(before)} counters -> {n_after}",
                         user_id=user_id, game_id=game_id,
                         detail={"key": k, "before": len(before), "after": n_after})
            raise HTTPException(409, f"Refused: this save would take {len(before) - n_after} of the "
                                     f"{len(before)} counters off the map at once. Reload the page.")


TM_LOCKED_VARS = ("tm_markers", "tm_vp", "tm_minors", "tm_weddings", "tm_rules")


def _tm_free_edit(game, user_id: int) -> bool:
    """Who may still edit the TM map by hand: the moderator's seat only."""
    return any(p.user_id == user_id and p.faction == "moderator" for p in game.players)


@router.patch("/games/{game_id}/variables", response_model=CastleGameOut)
def update_variables(
    game_id: int,
    data: CastleVariablesUpdate,
    faction: Optional[str] = Query(None, description="Active faction of the caller (for log attribution)"),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    _assert_participant(game, current_user)
    turn = game.current_turn
    changes = {}
    if faction:
        changes["faction"] = faction

    # Update game_variables (e.g. catholic_league)
    if data.game_variables is not None:
        old_vars = dict(game.game_variables or {})
        # private server-side state: never written by clients
        data.game_variables.pop("tm_resp_cfg", None)
        data.game_variables.pop("tm_esp_private", None)
        # IE-1: the sequence and its rules change only by the game's actions and the
        # moderator's switch (POST /ie/seq/switch), never by a page's save
        data.game_variables.pop("ie_seq", None)
        data.game_variables.pop("ie_rules", None)
        for k in ("ie_event", "ie_lasting", "ie_alliance_stuck", "ie_resp"):
            data.game_variables.pop(k, None)
        # Castles of Sand: the boards change only by operations (POST /cos/board)
        data.game_variables.pop("cos_board", None)
        data.game_variables.pop("cos_rel", None)
        if game.game_type_code == "cos":
            # the calendar, the bids, the CP and the face-down Main Events
            # change only through the year's actions (POST /cos/year)
            data.game_variables.pop("cos", None)
            data.game_variables.pop("cos_secret", None)
            data.game_variables.pop("cos_battle", None)
            data.game_variables.pop("cos_move", None)

        # PIP board state has one fixed shape per key; refuse writes that don't
        # match instead of storing data the server would ignore or crash on.
        if game.game_type_code == "pip":
            from ..pip_schema import validate as _pip_validate
            shape_errors = _pip_validate(data.game_variables)
            if shape_errors:
                raise HTTPException(400, "; ".join(shape_errors[:6]))

        # philippines_conquered: only the user actively acting AS the moderator
        # can flip it. Being admin or game creator does NOT grant access while
        # acting as a regular faction. (Engine still auto-sets it to True when
        # VQ-049 is played as event.)
        if "philippines_conquered" in data.game_variables:
            acting_as_mod = (
                (faction or "").strip().lower() == "moderator"
                and any(p.user_id == current_user.id and p.faction == "moderator"
                        for p in game.players)
            )
            if not acting_as_mod:
                raise HTTPException(403, "Only the moderator can change Philippines status")

        # TM (step 3 of closing free edit): the map, the VP markers, the minor powers and the
        # weddings change only through the game's actions; by hand, only the moderator's seat
        # corrects them (a site admin is not a moderator: he may be playing). Unchanged
        # values (a page re-sending what it holds) pass.
        if game.game_type_code == "tm" and not _tm_free_edit(game, current_user.id):
            stored = game.game_variables or {}
            base = data.base or {}
            locked = [k for k in TM_LOCKED_VARS if k in data.game_variables and data.game_variables[k] != stored.get(k)
                      and not (k in base and data.game_variables[k] == base[k])]
            if locked:
                raise HTTPException(403, "In Tanto Monta the map, the VP, the minor powers and the weddings change "
                                         "through the game's actions; ask the moderator for a correction")
            # Every other value of the game too (the impulse, the sieges, a battle under way, the
            # VP record, the flags of the surrenders...): a player's PATCH could rewrite whose
            # impulse it is or the score (audit, 14 Dec 2026). Unchanged values still pass.
            other = sorted(k for k in data.game_variables if k not in TM_LOCKED_VARS and k != "papacy_ally"
                           and data.game_variables[k] != stored.get(k)
                           and not (k in base and data.game_variables[k] == base[k]))
            if other:
                raise HTTPException(403, "In Tanto Monta the game's state changes through the game's actions; "
                                         f"ask the moderator for a correction ({', '.join(other[:4])})")
            for k in TM_LOCKED_VARS:
                data.game_variables.pop(k, None)

        # TM: the server sets the Papacy's ally in play (minors 21.6, Rome, events, deals) and it
        # decides who takes the Papal Bull: only the moderator corrects it by hand (owner, 11 December 2026)
        if ("papacy_ally" in data.game_variables and game.game_type_code == "tm" and not _tm_free_edit(game, current_user.id)
                and data.game_variables["papacy_ally"] != (game.game_variables or {}).get("papacy_ally")):
            raise HTTPException(403, "In Tanto Monta the Papacy's ally changes through the game's actions; "
                                     "ask the moderator for a correction")
        if "papacy_ally" in data.game_variables:
            allowed = {"muslim", "portugal", "spain", "france", "none"}
            if data.game_variables["papacy_ally"] not in allowed:
                raise HTTPException(400, "papacy_ally must be one of: muslim, portugal, spain, france, none")

        # Three-way merge for every key the client sent a base for: apply only
        # what THIS client changed onto the current server value. Without a
        # base (old clients, server-computed keys) the key is overwritten.
        # On a genuine conflict the value already stored wins (first change
        # stands) and the rejected change is reported back to this client.
        from ..merge3 import merge_variable, MISSING
        if game.game_type_code == "tm":
            # a settlement's resource as the page reads it (True: there is one, _scrub_tm_ids)
            for d in (data.game_variables, data.base or {}):
                for n, c in (d.get("colonies") or {}).items() if isinstance(d.get("colonies"), dict) else ():
                    if isinstance(c, dict) and c.get("resource_id") is True:
                        c["resource_id"] = ((old_vars.get("colonies") or {}).get(n) or {}).get("resource_id")
        incoming = dict(data.game_variables)
        merged_keys = []
        merge_conflicts: list = []
        for k, mine in list(incoming.items()):
            if data.base is not None and k in data.base:
                merged = merge_variable(k, data.base[k], mine, old_vars.get(k, MISSING),
                                        merge_conflicts)
                if merged is MISSING:
                    incoming.pop(k)
                    old_vars.pop(k, None)
                else:
                    incoming[k] = merged
                    if merged != mine:
                        merged_keys.append(k)
        if merged_keys:
            changes["merged_keys"] = merged_keys
        if merge_conflicts:
            changes["merge_conflicts"] = merge_conflicts
        game.merge_conflicts = merge_conflicts or None

        new_vars = {**old_vars, **incoming}

        # Same leak defense as post_message: a stale pre-fix client can push
        # pip_* board state onto a non-PIP game. Never let pip_* keys land in a
        # TM/VQ/IE game's variables, no matter what the client sends.
        if game.game_type_code != "pip":
            new_vars = {k: v for k, v in new_vars.items()
                        if not (isinstance(k, str) and k.startswith("pip_"))}

        # If catholic_league just turned True, schedule cards for next turn
        if (data.game_variables.get("catholic_league") is True
                and not old_vars.get("catholic_league")):
            # Cards enter deck at next turn advance — just record the toggle
            changes["catholic_league_activated"] = True

        _refuse_map_wipe(old_vars, new_vars, data.game_variables, game_id=game.id, user_id=current_user.id)
        if game.game_type_code == "ie" and "ie_markers" in data.game_variables:
            # 5.7: a player's hand edit of the markers the influence actions place (games/ie/free_edit.py)
            from ..games.ie import free_edit as _ie_free_edit
            _ie_free_edit.judge(db, game, old_vars, new_vars, current_user.id, current_user.display_name, faction)
        game.game_variables = new_vars
        if game.game_type_code == "ie" and "ie_markers" in data.game_variables:
            from ..games.ie import responses as _ie_resp        # a stability moved by hand is no loss a card answers
            _ie_resp.resync(db, game)
            from ..games.ie import gw_db as _ie_gwdb           # a pre-war ally whose marker is taken off (25.2.1)
            _ie_gwdb.resync(db, game)
        if game.game_type_code == "tm" and "tm_markers" in data.game_variables:
            # 22.1: a power that lost (or regained) all its home keys, a surrender pending
            deck_engine.tm_watch_power_status(db, game, current_user.id, current_user.display_name)
            # Gibraltar, Muley Hacén's war, the Peace of Alcaçovas (read from the map)
            deck_engine.tm_watch_treaties(db, game, current_user.id, current_user.display_name)
            # 22.2: an automatic military victory ends the game at once
            deck_engine.tm_watch_autowin(db, game, current_user.id, current_user.display_name)
        changes["game_variables"] = data.game_variables
        # Store previous values so the log can show "X → Y"
        changes["old_game_variables"] = {k: old_vars.get(k) for k in data.game_variables}

    # Update VP per faction — only log factions that actually changed. TM's and
    # PIP's VP are the server's (castle/derived.py): what a browser sends for
    # them is ignored.
    if data.vp is not None and game.game_type_code not in ("tm", "pip"):
        old_vp = {}
        new_vp = {}
        for faction, vp_val in data.vp.items():
            player = db.query(castle_models.CastleGamePlayer).filter(
                castle_models.CastleGamePlayer.game_id == game_id,
                castle_models.CastleGamePlayer.faction == faction,
            ).first()
            if player:
                old_value = player.current_vp
                new_value = vp_val if data.vp_absolute else (player.current_vp + vp_val)
                if old_value != new_value:
                    old_vp[faction] = old_value
                    new_vp[faction] = new_value
                    player.current_vp = new_value
        if new_vp:
            changes["vp"] = new_vp
            changes["old_vp"] = old_vp

    # TM: the VP follow whatever this save changed (the map, the VP markers).
    if game.game_type_code == "tm":
        from ..tm_vp import refresh as _tm_vp_refresh
        _tm_vp_refresh(db, game, current_user.id, current_user.display_name)

    # Update hand sizes — only log factions that actually changed.
    # PIP computes hand sizes server-side (keys + ruler + card markers) at deal
    # time, so a client-supplied count is ignored (can't be inflated). TM's,
    # and IE's while its map is in use, are worked out by the server after
    # every write (castle/hand_sizes.py): a browser's are ignored too.
    from ..hand_sizes import server_owned as _hands_server_owned
    if data.hand_sizes is not None and game.game_type_code != "pip" and not _hands_server_owned(game):
        # During the Great War hand sizes are frozen at 0 and cannot be edited.
        if game.game_type_code == "ie" and (game.game_variables or {}).get("great_war"):
            raise HTTPException(400, "Hand sizes are frozen during the Great War")
        old_hand_sizes = {}
        new_hand_sizes = {}
        for faction, size in data.hand_sizes.items():
            player = db.query(castle_models.CastleGamePlayer).filter(
                castle_models.CastleGamePlayer.game_id == game_id,
                castle_models.CastleGamePlayer.faction == faction,
            ).first()
            if player and player.cards_next_turn != size:
                old_hand_sizes[faction] = player.cards_next_turn
                new_hand_sizes[faction] = size
                player.cards_next_turn = size
        if new_hand_sizes:
            changes["hand_sizes"] = new_hand_sizes
            changes["old_hand_sizes"] = old_hand_sizes

    if game.game_type_code == "tm" and data.game_variables is not None:      # the moderator's switches are said in the journal, as IE's (audit 4, MOD-2)
        was, now = ((v or {}).get("tm_rules") or {} for v in (old_vars, game.game_variables))
        for rule in ("enforce", "engagement"):
            if (was.get(rule) is not False) != (now.get(rule) is not False):
                _append_log(db, game_id, current_user, "tm_rules_switch", {"rule": rule, "on": now.get(rule) is not False})
    db.flush()
    # PIP board state (map, trade, stems, reforms, abbeys, conquest, VP store)
    # changes constantly and posts its own journal messages, so it is not
    # log-worthy here. PIP victory points are auto-derived, so those pushes are
    # silent too; the manual VP editor (other games) still logs.
    _SILENT_VARS = {
        "pip_markers", "pip_trade", "pip_stems", "pip_reforms",
        "pip_abbeys", "pip_norman", "pip_vp_store", "pip_excom",
        "pip_card_markers", "pip_minors", "pip_religion", "pip_diplomacy",
        "pip_leaders_entered", "pip_dungeons", "pip_flags", "pip_table_meta",
        "pip_pope_seated",
        # Per-turn ruler modifiers (Ruler Falls Ill, headline admin loss, …) carry
        # their own descriptive journal messages, so the raw blob push is noise.
        "ruler_modifiers",
    }
    # The TM and IE boards (tm_markers, ie_markers and the other tm_* board
    # state) post their own journal lines for every move, like PIP, so their
    # raw saves stay silent too.
    gv_keys = {k for k in (data.game_variables or {}).keys()
               if not (isinstance(k, str) and k.startswith(("tm_", "ie_")) and k not in ("tm_board", "ie_board"))}
    gv_loggable = bool(gv_keys - _SILENT_VARS)
    # Only log VP / hand-size lines that ACTUALLY changed (and were applied).
    # PIP hand sizes are computed server-side and ignored on write, so a client's
    # hand_sizes push must never produce an empty "variables updated" entry.
    vp_loggable = "vp" in changes
    hand_loggable = "hand_sizes" in changes
    if gv_loggable or vp_loggable or hand_loggable:
        _append_log(db, game_id, current_user, "variables_updated", changes)
    db.commit()
    db.refresh(game)
    return game


@router.post("/games/{game_id}/pip/deal-minor-home", response_model=CastleGameOut)
def pip_deal_minor_home(
    game_id: int,
    minor_key: str = Body(..., embed=True),
    faction: Optional[str] = Query(None, description="Active faction of the caller (for log attribution)"),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Sync a PIP minor's home card to its current controller (read live from
    game_variables.pip_minors). Call after a control change so the new
    controller receives the natal card mid-turn (unless it was already played
    this turn, in which case it waits for the end-turn re-deal)."""
    game = _get_game_or_404(db, game_id)
    _assert_participant(game, current_user)
    if game.game_type_code != "pip":
        raise HTTPException(400, "Not a PIP game")
    deck_engine.pip_sync_minor_home_card(
        db, game, minor_key, current_user.id, current_user.display_name
    )
    db.commit()
    db.refresh(game)
    return game


@router.post("/games/{game_id}/pip/deal-home", response_model=CastleGameOut)
def pip_deal_home(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Re-run home-card dealing for the current turn. Idempotent and
    self-healing: only creates missing home-card instances (leaving cards
    already in hand / in play untouched), so it repairs a game where a home
    card was skipped (e.g. Byzantium's 'ere'-tagged HC) without a restart."""
    game = _get_game_or_404(db, game_id)
    _assert_participant(game, current_user)
    if game.game_type_code != "pip":
        raise HTTPException(400, "Not a PIP game")
    deck_engine._deal_home_cards(
        db, game, game.current_turn or 1, current_user.id, current_user.display_name
    )
    db.commit()
    db.refresh(game)
    return game


@router.post("/games/{game_id}/pip/turn1/civitate", response_model=CastleGameOut)
def pip_resolve_civitate(
    game_id: int,
    outcome: str = Body(..., embed=True),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Resolve the Turn 1 Battle of Civitate. Any confirmed player (or the
    moderator) may set the outcome — A (Pope captured), B (Pope killed) or
    C (Pope safe). Applies the effects and performs the Turn 1 deal."""
    game = _get_game_or_404(db, game_id)
    _assert_participant(game, current_user)
    if game.game_type_code != "pip":
        raise HTTPException(400, "Not a PIP game")
    try:
        deck_engine._pip_resolve_civitate(
            db, game, outcome, current_user.id, current_user.display_name
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    db.refresh(game)
    return game



def _is_mod(game, user) -> bool:
    """True if the user holds this game's moderator seat. A site admin has no
    moderator powers in a game: he may be playing it."""
    return any(p.user_id == user.id and p.faction == "moderator" for p in game.players)


def _admin_outside(game, user) -> bool:
    """A site admin with no seat at all in this game: organisational and
    debugging tools only, never moderator powers."""
    return (user.role == his_models.UserRole.admin
            and not any(p.user_id == user.id for p in game.players))

def _pip_user_controls(game, user, faction: str) -> bool:
    if any(p.user_id == user.id and p.faction == faction and p.status == "confirmed"
           for p in game.players):
        return True
    return any(p.user_id == user.id and p.faction == "moderator" for p in game.players)


@router.post("/games/{game_id}/pip/turn1/announce", response_model=CastleGameOut)
def pip_t1_announce(
    game_id: int,
    faction: str = Body(..., embed=True),
    text: str = Body(..., embed=True),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    _assert_participant(game, current_user)
    if not _pip_user_controls(game, current_user, faction):
        raise HTTPException(403, f"You do not control {faction}")
    try:
        deck_engine._pip_t1_diplo_announce(db, game, faction, text, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit(); db.refresh(game); return game


@router.post("/games/{game_id}/pip/turn1/respond", response_model=CastleGameOut)
def pip_t1_respond(
    game_id: int,
    item_id: int = Body(..., embed=True),
    accept: bool = Body(..., embed=True),
    faction: str = Body(..., embed=True),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    _assert_participant(game, current_user)
    if not _pip_user_controls(game, current_user, faction):
        raise HTTPException(403, f"You do not control {faction}")
    try:
        deck_engine._pip_t1_diplo_respond(db, game, item_id, accept, current_user.id, current_user.display_name,
                                          faction=faction)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit(); db.refresh(game); return game


@router.post("/games/{game_id}/pip/turn1/close-diplo", response_model=CastleGameOut)
def pip_t1_close_diplo(
    game_id: int,
    faction: str = Body(..., embed=True),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    _assert_participant(game, current_user)
    if not _pip_user_controls(game, current_user, faction):
        raise HTTPException(403, f"You do not control {faction}")
    try:
        deck_engine._pip_t1_diplo_close(db, game, faction, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit(); db.refresh(game); return game


@router.post("/games/{game_id}/pip/turn1/macedonian/commit", response_model=CastleGameOut)
def pip_t1_macedonian_commit(
    game_id: int,
    faction: str = Body(..., embed=True),
    card_instance_id: int = Body(..., embed=True),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    _assert_participant(game, current_user)
    if not _pip_user_controls(game, current_user, faction):
        raise HTTPException(403, f"You do not control {faction}")
    try:
        deck_engine._pip_t1_macedonian_commit(db, game, faction, card_instance_id, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit(); db.refresh(game); return game


@router.post("/games/{game_id}/pip/turn1/macedonian/tiebreak", response_model=CastleGameOut)
def pip_t1_macedonian_tiebreak(
    game_id: int,
    winner: str = Body(..., embed=True),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    _assert_participant(game, current_user)
    if not _pip_user_controls(game, current_user, "byzantium"):
        raise HTTPException(403, "Only Byzantium breaks the tie")
    try:
        deck_engine._pip_t1_macedonian_tiebreak(db, game, winner, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit(); db.refresh(game); return game


@router.get("/games/{game_id}/pip/turn1/gift-options")
def pip_t1_gift_options(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    _assert_participant(game, current_user)
    opts = deck_engine._pip_macedonian_gift_options(db, game)
    return [{"instance_id": o.id, "name": o.card.name,
             "natural_id": o.card.card_natural_id, "cp": o.card.ops_value} for o in opts]


@router.post("/games/{game_id}/pip/turn1/macedonian/gift", response_model=CastleGameOut)
def pip_t1_macedonian_gift(
    game_id: int,
    card_instance_id: int = Body(..., embed=True),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    _assert_participant(game, current_user)
    if not _pip_user_controls(game, current_user, "byzantium"):
        raise HTTPException(403, "Only Byzantium gives the card")
    try:
        deck_engine._pip_t1_macedonian_gift(db, game, card_instance_id, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit(); db.refresh(game); return game


@router.post("/games/{game_id}/pip/conclave/choose", response_model=CastleGameOut)
def pip_conclave_choose(
    game_id: int,
    pope_key: str = Body(..., embed=True),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    _assert_participant(game, current_user)
    con = (game.game_variables or {}).get("pip_conclave") or {}
    chooser = con.get("chooser")
    if chooser and not _pip_user_controls(game, current_user, chooser):
        raise HTTPException(403, f"Only {chooser} chooses the next Pope")
    try:
        deck_engine._pip_conclave_choose(db, game, pope_key, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit(); db.refresh(game); return game


@router.post("/games/{game_id}/pip/conclave/set-dice", response_model=CastleGameOut)
def pip_conclave_set_dice(
    game_id: int,
    dice: dict = Body(..., embed=True),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    _assert_participant(game, current_user)
    try:
        deck_engine._pip_conclave_set_dice(db, game, dice, current_user.id, current_user.display_name)
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, str(exc))
    db.commit(); db.refresh(game); return game


@router.post("/games/{game_id}/pip/conclave/roll", response_model=CastleGameOut)
def pip_conclave_roll(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    _assert_participant(game, current_user)
    try:
        deck_engine._pip_conclave_roll(db, game, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit(); db.refresh(game); return game


@router.post("/games/{game_id}/pip/romanos/pick", response_model=CastleGameOut)
def pip_romanos_pick(
    game_id: int,
    faction: str = Body(..., embed=True),
    city: str = Body(..., embed=True),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Romanos IV's accession: the Seljuk, the HRE or the Normans choose one
    Byzantine key to put in unrest. The power's player, or the moderator for
    it (castle/acting.py); never a site admin as such."""
    game = _get_game_or_404(db, game_id)
    if game.game_type_code != "pip":
        raise HTTPException(400, "Romanos' unrest is a PIP-only step")
    from .. import acting
    if acting.seat_for(db, game, current_user.id, faction) is None:
        raise HTTPException(403, f"Only {faction}'s player (or the moderator) can choose its key")
    try:
        deck_engine._pip_romanos_pick(
            db, game, faction, city, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit(); db.refresh(game); return game


@router.post("/games/{game_id}/pip/conclave/assign", response_model=CastleGameOut)
def pip_conclave_assign(
    game_id: int,
    power: str = Body(..., embed=True),
    allocation: dict = Body(..., embed=True),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Reformed Conclave: a power assigns its rolled votes ({candidate: votes},
    all of them, split as it wishes). Secret until every voter has assigned."""
    game = _get_game_or_404(db, game_id)
    _assert_participant(game, current_user)
    if not _pip_user_controls(game, current_user, power):
        raise HTTPException(403, f"You do not control {power}")
    try:
        deck_engine._pip_conclave_assign(db, game, power, allocation, current_user.id, current_user.display_name)
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, str(exc))
    db.commit(); db.refresh(game); return game


@router.post("/games/{game_id}/pip/conclave/declare", response_model=CastleGameOut)
def pip_conclave_declare(
    game_id: int,
    power: str = Body(..., embed=True),
    count: int = Body(..., embed=True),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    _assert_participant(game, current_user)
    if not _pip_user_controls(game, current_user, power):
        raise HTTPException(403, f"You do not control {power}")
    try:
        deck_engine._pip_conclave_declare(db, game, power, count, current_user.id, current_user.display_name)
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, str(exc))
    db.commit(); db.refresh(game); return game


@router.post("/games/{game_id}/pip/conclave/reroll", response_model=CastleGameOut)
def pip_conclave_reroll(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    _assert_participant(game, current_user)
    try:
        deck_engine._pip_conclave_reroll(db, game, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit(); db.refresh(game); return game


@router.post("/games/{game_id}/pip/pope-conclave", response_model=CastleGameOut)
def pip_open_pope_conclave(
    game_id: int,
    renounce: bool = Body(False, embed=True),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Open a Papal Conclave for a Pope who dies (or renounces) mid-turn, so the
    election runs its proper procedure instead of the presser hand-picking a
    successor."""
    game = _get_game_or_404(db, game_id)
    _assert_participant(game, current_user)
    try:
        deck_engine.pip_open_pope_conclave(db, game, current_user.id, current_user.display_name, renounce)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit(); db.refresh(game); return game


# ── PIP-104 Chivalry Tournament ──────────────────────────────────────────────

@router.post("/games/{game_id}/pip/chivalry/start", response_model=CastleGameOut)
def pip_chivalry_start(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    _assert_participant(game, current_user)
    try:
        deck_engine._pip_chivalry_start(db, game, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit(); db.refresh(game); return game


@router.post("/games/{game_id}/pip/chivalry/submit", response_model=CastleGameOut)
def pip_chivalry_submit(
    game_id: int,
    faction: str = Body(..., embed=True),
    choice: str = Body(..., embed=True),                     # "card" | "decline"
    card_instance_id: Optional[int] = Body(None, embed=True),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    _assert_participant(game, current_user)
    # Only the faction's owner may enter it in the tournament — never the moderator.
    if not _pip_user_controls(game, current_user, faction):
        raise HTTPException(403, f"You do not control {faction}")
    try:
        deck_engine._pip_chivalry_submit(
            db, game, faction, choice, card_instance_id,
            current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit(); db.refresh(game); return game


# ── Dice roller ───────────────────────────────────────────────────────────────

@router.post("/games/{game_id}/dice", response_model=CastleDiceResult)
def roll_dice(
    game_id: int,
    data: CastleDiceRequest,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    _assert_participant(game, current_user)
    # TM: the server rolls every die of the rules (verifiable, in the journal); the free
    # roller is only the moderator's way out by hand (12 and 14 Dec 2026)
    if game.game_type_code == "tm" and not any(p.user_id == current_user.id and p.faction == "moderator" for p in game.players):
        raise HTTPException(403, "In Tanto Monta the server rolls the dice of the rules; the free dice roller is only the moderator's")
    sides = max(2, min(20, data.sides))
    count = max(1, min(20, data.count))

    # Resolve caller's faction for the log. If the caller specified one (they
    # may control multiple), prefer it after validating ownership; otherwise
    # fall back to the first confirmed player they own.
    owned_factions = [
        p.faction for p in game.players
        if p.user_id == current_user.id and p.status == "confirmed"
    ]
    requested = (data.faction or "").strip().lower() or None
    if requested and requested in owned_factions:
        caller_faction = requested
    else:
        caller_faction = owned_factions[0] if owned_factions else None

    results = rng_for(db, game).dice(count, sides, why=(data.comment or "dice roll")[:80])
    total = sum(results)

    entry = _append_log(db, game_id, current_user, "dice_roll", {
        "sides": sides,
        "count": count,
        "results": results,
        "total": total,
        "comment": data.comment,
        "faction": caller_faction,
    })
    db.commit()
    db.refresh(entry)
    return {
        "sides": sides,
        "count": count,
        "results": results,
        "total": total,
        "comment": data.comment,
        "log": entry,
    }


# ── Free-form message ─────────────────────────────────────────────────────────

@router.post("/games/{game_id}/message", response_model=CastleActionLogOut, status_code=201)
def post_message(
    game_id: int,
    data: CastleMessageRequest,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    _assert_participant(game, current_user)
    # Authoritative guard against the PIP-sync leak: a stale client still running
    # the pre-fix JS can fire the PIP leader/ruler helpers against a non-PIP game
    # and post their messages here. Drop those at the source so no client version
    # can pollute a TM/VQ/IE journal. (Real PIP games are unaffected.)
    if game.game_type_code != "pip" and _is_pip_leak_text(data.message or ""):
        raise HTTPException(400, "Rejected: PIP-only message in a non-PIP game")
    if data.faction:
        from .. import acting
        acting.seat_for(db, game, current_user.id, data.faction)   # the moderator speaking for a player
    entry = _append_log(db, game_id, current_user, "message", {
        "text": data.message,
        "faction": data.faction,
    })
    db.commit()
    db.refresh(entry)
    return entry


# ── Admin: clean up the PIP-sync-leak junk in non-PIP games ──────────────────
# A prior bug ran the PIP leader/ruler/pope sync helpers against non-PIP games
# (they only checked _pipMarkers, not game_type), posting PIP messages and
# writing pip_* game_variables into TM/VQ/IE games. These phrases are emitted
# only by those helpers and a human would never type them, so they're safe to
# match — but only ever inside a NON-PIP game.
_PIP_LEAK_MARKERS = (
    "takes the field for",
    "ruler token on the map updated to",
    "is under a Regency",
    "is seated as Pope at",
    "leaves play (Turn",
)


def _is_pip_leak_text(text: str) -> bool:
    t = text or ""
    if any(m in t for m in _PIP_LEAK_MARKERS):
        return True
    # Leader rotation entries: "<name> enters play at <city> (Turn N)."
    return "enters play at" in t and "(Turn" in t


@router.post("/admin/pip-leak-cleanup")
def admin_pip_leak_cleanup(
    apply: bool = Query(False, description="False = dry run (report only); True = actually delete/clean"),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Remove the PIP-sync-leak junk (spurious journal messages + pip_* vars)
    from non-PIP games. Admin only. Dry run by default — pass ?apply=true to
    perform the deletion."""
    if current_user.role != his_models.UserRole.admin:
        raise HTTPException(403, "Admin only")

    non_pip = (
        db.query(castle_models.CastleGame)
        .filter(castle_models.CastleGame.game_type_code != "pip")
        .all()
    )
    from sqlalchemy.orm.attributes import flag_modified

    games_touched = 0
    msgs_matched = 0
    vars_cleaned = 0
    sample = []
    for game in non_pip:
        # 1) Spurious 'message' journal entries.
        msgs = (
            db.query(castle_models.CastleActionLog)
            .filter(
                castle_models.CastleActionLog.game_id == game.id,
                castle_models.CastleActionLog.action_type == "message",
            )
            .all()
        )
        hit = [m for m in msgs if _is_pip_leak_text((m.action_data or {}).get("text", ""))]
        # 2) Junk pip_* game_variables.
        gv = dict(game.game_variables or {})
        junk_keys = [k for k in gv if isinstance(k, str) and k.startswith("pip_")]

        if not hit and not junk_keys:
            continue
        games_touched += 1
        msgs_matched += len(hit)
        vars_cleaned += len(junk_keys)
        if len(sample) < 15:
            for m in hit[:3]:
                sample.append({"game_id": game.id, "game": game.game_type_code,
                               "text": (m.action_data or {}).get("text", "")})

        if apply:
            for m in hit:
                db.delete(m)
            if junk_keys:
                for k in junk_keys:
                    gv.pop(k, None)
                game.game_variables = gv
                flag_modified(game, "game_variables")

    if apply:
        db.commit()

    return {
        "applied": apply,
        "games_touched": games_touched,
        "messages_matched": msgs_matched,
        "junk_vars_removed": vars_cleaned,
        "sample": sample,
    }


# ── Card pile views ───────────────────────────────────────────────────────────

@router.get("/games/{game_id}/discard", response_model=List[CastleCardInstanceOut])
def get_discard_pile(
    game_id: int,
    deck_type: Optional[str] = Query(None, description="Filter by deck_type (e.g. 'main', 'treasures')"),
    faction: Optional[str] = Query(None, description="Active faction — used to scope secret card visibility"),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    is_moderator = any(
        p.user_id == current_user.id and p.faction == "moderator"
        for p in game.players
    )
    # Only include the active faction's player ID for secret-card visibility.
    # This prevents a user playing multiple factions from seeing another faction's secrets.
    if faction:
        my_player_ids = [
            p.id for p in game.players
            if p.user_id == current_user.id and p.faction == faction
        ]
    else:
        my_player_ids = [p.id for p in game.players if p.user_id == current_user.id]

    q = (
        db.query(castle_models.CastleGameCardInstance)
        .join(castle_models.CastleCard, castle_models.CastleGameCardInstance.card_id == castle_models.CastleCard.id)
        .options(joinedload(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.game_id == game_id,
            castle_models.CastleGameCardInstance.state == "discarded",
        )
    )
    # VQ: HCs go to a separate HC discard pile, so exclude them here.
    # TM (and other non-VQ games): HCs share the regular discard pile.
    if game.game_type_code == "vq":
        q = q.filter(
            castle_models.CastleCard.is_home_card == False,
            castle_models.CastleCard.card_type != "home",
        )
    if deck_type:
        q = q.filter(castle_models.CastleGameCardInstance.deck_type == deck_type)
    return q.order_by(castle_models.CastleGameCardInstance.played_at.desc()).all()


@router.get("/games/{game_id}/hc-discard", response_model=List[CastleCardInstanceOut])
def get_hc_discard_pile(
    game_id: int,
    faction: Optional[str] = Query(None, description="Active faction — scopes visibility to own HCs"),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """HC discard pile: moderator sees all, players see only their own."""
    game = _get_game_or_404(db, game_id)
    # If caller requests a specific non-moderator faction, treat as that player
    # even if they also hold a moderator record (prevents cross-faction visibility).
    if faction and faction != "moderator":
        is_moderator = False
    else:
        is_moderator = any(
            p.user_id == current_user.id and p.faction == "moderator"
            for p in game.players
        )
    q = (
        db.query(castle_models.CastleGameCardInstance)
        .options(joinedload(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.game_id == game_id,
            castle_models.CastleGameCardInstance.state == "hc_discarded",
        )
    )
    if not is_moderator:
        if faction:
            my_player_ids = [
                p.id for p in game.players
                if p.user_id == current_user.id and p.faction == faction
            ]
        else:
            my_player_ids = [p.id for p in game.players if p.user_id == current_user.id]
        if my_player_ids:
            q = q.filter(castle_models.CastleGameCardInstance.held_by_player_id.in_(my_player_ids))
        else:
            return []
    return q.order_by(castle_models.CastleGameCardInstance.played_at.desc()).all()


@router.get("/games/{game_id}/home-cards")
def get_home_cards_status(
    game_id: int,
    db: Session = Depends(get_db),
    _: his_models.User = Depends(get_castle_user),
):
    """Every home card's whereabouts, for all to see: each power's home cards
    are fixed and every card played is revealed, so which are still in hand
    and which were played this turn is public at the table."""
    from sqlalchemy.orm import joinedload
    game = _get_game_or_404(db, game_id)
    faction_of = {p.id: p.faction for p in game.players}
    insts = (
        db.query(castle_models.CastleGameCardInstance)
        .options(joinedload(castle_models.CastleGameCardInstance.card))
        .filter(castle_models.CastleGameCardInstance.game_id == game_id)
        .all()
    )
    # A Home card submitted as this turn's Headline (or its support) is secret until all are
    # revealed: until then it reads as in hand, like the counts of the hand (get_game)
    secret = ()
    if game.game_type_code == "tm":
        from .. import deck_engine
        if deck_engine._tm_before_headlines_revealed(db, game):
            secret = ("headlines_committed",)
    out = []
    for i in insts:
        c = i.card
        if not (c.is_home_card or c.card_type == "home") or i.deck_type == "ng":
            continue
        out.append({
            "card_natural_id": c.card_natural_id,
            "name": c.name,
            "home_card_faction": c.home_card_faction,
            "state": "in_hand" if i.state in secret else i.state,
            "holder": faction_of.get(i.held_by_player_id),
            "played_at": i.played_at,
        })
    out.sort(key=lambda x: x["card_natural_id"] or "")
    return out


@router.get("/games/{game_id}/removed", response_model=List[CastleCardInstanceOut])
def get_removed_pile(
    game_id: int,
    db: Session = Depends(get_db),
    _: his_models.User = Depends(get_castle_user),
):
    from sqlalchemy.orm import joinedload
    _get_game_or_404(db, game_id)
    return (
        db.query(castle_models.CastleGameCardInstance)
        .options(joinedload(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.game_id == game_id,
            castle_models.CastleGameCardInstance.state == "removed",
        )
        .order_by(castle_models.CastleGameCardInstance.played_at.desc())
        .all()
    )


@router.get("/games/{game_id}/active-events", response_model=List[CastleCardInstanceOut])
def get_active_events(
    game_id: int,
    db: Session = Depends(get_db),
    _: his_models.User = Depends(get_castle_user),
):
    from sqlalchemy.orm import joinedload
    game = _get_game_or_404(db, game_id)
    instances = (
        db.query(castle_models.CastleGameCardInstance)
        .options(joinedload(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.game_id == game_id,
            castle_models.CastleGameCardInstance.state == "in_play",
        )
        .all()
    )
    # Attach valid resolve actions so the frontend knows whether to show
    # discard, remove, or both (e.g. TM-016/TM-017 two-phase cards force the
    # button on each resolution).
    for inst in instances:
        inst.valid_resolve_actions = deck_engine.valid_resolve_actions(db, inst)
    return instances


@router.post(
    "/games/{game_id}/active-events/{instance_id}/resolve",
    response_model=CastleCardInstanceOut,
)
def resolve_active_event(
    game_id: int,
    instance_id: int,
    data: CastleActiveEventResolve,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    from sqlalchemy.orm import joinedload
    game = _get_game_or_404(db, game_id)
    _assert_participant(game, current_user)
    inst = (
        db.query(castle_models.CastleGameCardInstance)
        .options(joinedload(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.id == instance_id,
            castle_models.CastleGameCardInstance.game_id == game_id,
        ).first()
    )
    if not inst:
        raise HTTPException(404, "Card instance not found")
    if game.game_type_code == "tm" and not any(p.user_id == current_user.id and p.faction == "moderator"
                                               for p in game.players):
        # TM: a card on the table leaves it by itself when its event is over (a foreign war
        # won goes to its pile, 20.9); only the moderator corrects it (17 Dec 2026)
        raise HTTPException(403, "A card on the table leaves it by itself when its event is over; "
                                 "only the moderator moves it by hand")
    try:
        deck_engine.resolve_active_event(
            db, game, inst, data.action, current_user.id, current_user.display_name,
            data.notes or ""
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    db.refresh(inst)
    return inst


# ── Give card ─────────────────────────────────────────────────────────────────

@router.post("/games/{game_id}/cards/give", response_model=CastleCardInstanceOut)
def give_card(
    game_id: int,
    data: CastleGiveCardRequest,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    from sqlalchemy.orm import joinedload
    game = _get_game_or_404(db, game_id)
    from .. import acting as _acting
    _acting.tm_manual_only_moderator(game, current_user.id, "give cards")

    # Resolve the requesting player — use from_faction if provided
    if data.from_faction:
        from_player = db.query(castle_models.CastleGamePlayer).filter(
            castle_models.CastleGamePlayer.game_id == game_id,
            castle_models.CastleGamePlayer.faction == data.from_faction,
            castle_models.CastleGamePlayer.status == "confirmed",
        ).first()
        if not from_player:
            raise HTTPException(404, f"Faction '{data.from_faction}' not found in game")
        is_mod_or_owner = _is_mod(game, current_user)
        if from_player.user_id != current_user.id and not is_mod_or_owner:
            raise HTTPException(403, "You cannot give cards on behalf of another player")
    else:
        my_players = db.query(castle_models.CastleGamePlayer).filter(
            castle_models.CastleGamePlayer.game_id == game_id,
            castle_models.CastleGamePlayer.user_id == current_user.id,
            castle_models.CastleGamePlayer.status == "confirmed",
        ).all()
        if not my_players:
            raise HTTPException(403, "You are not a player in this game")
        if len(my_players) > 1:
            raise HTTPException(400, "You play multiple factions — specify from_faction")
        from_player = my_players[0]

    # Resolve recipient
    to_player = _seat_of(db, game_id, data.to_faction)
    if not to_player:
        raise HTTPException(404, f"Faction '{data.to_faction}' not found in game")

    if data.random:
        # Pick random non-home card from hand
        q = (
            db.query(castle_models.CastleGameCardInstance)
            .options(joinedload(castle_models.CastleGameCardInstance.card))
            .filter(
                castle_models.CastleGameCardInstance.game_id == game_id,
                castle_models.CastleGameCardInstance.state == "in_hand",
                castle_models.CastleGameCardInstance.held_by_player_id == from_player.id,
            )
        )
        if data.deck_type == "resources":
            # TM pseudo-deck: union of naval + caravan. Used by 'Give random
            # resource to…' so a player can pay a diplomacy debt without
            # exposing which flavour they had to give up.
            q = q.filter(castle_models.CastleGameCardInstance.deck_type.in_(("naval", "caravan")))
        elif data.deck_type:
            q = q.filter(castle_models.CastleGameCardInstance.deck_type == data.deck_type)
        else:
            # "Give random card" (no deck filter) means play cards only,
            # so exclude every resource-style deck from the random pool.
            # Each of these has its own dedicated button:
            #   - treasures     → 'Give random treasure to…' (VQ)
            #   - naval/caravan → 'Give random resource to…' (TM)
            # A Spain player (or anyone holding captured loot) carries
            # treasures in state='in_hand'; every TM player carries
            # naval and/or caravan resources in state='in_hand'. Without
            # this filter the random pool would leak them.
            # National Goals are private and defensively excluded too.
            q = q.filter(
                ~castle_models.CastleGameCardInstance.deck_type.in_(
                    ("treasures", "naval", "caravan", "ng")
                )
            )
        hand = q.all()
        eligible = [i for i in hand if not deck_engine._is_home(i.card)]
        if not eligible:
            raise HTTPException(400, "No eligible cards to give")
        inst = rng_for(db, game).choice(eligible, key=lambda i: i.id, why="give a random card")
    else:
        if not data.card_instance_id:
            raise HTTPException(400, "card_instance_id required when random=False")
        inst = (
            db.query(castle_models.CastleGameCardInstance)
            .options(joinedload(castle_models.CastleGameCardInstance.card))
            .filter(
                castle_models.CastleGameCardInstance.id == data.card_instance_id,
                castle_models.CastleGameCardInstance.game_id == game_id,
            ).first()
        )
        if not inst:
            raise HTTPException(404, "Card instance not found")

    try:
        deck_engine.give_card(
            db, game, from_player, to_player, inst,
            current_user.id, current_user.display_name,
            notes=data.notes,
            random=data.random,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))

    db.commit()
    db.refresh(inst)
    return inst


# ── Discard from hand ─────────────────────────────────────────────────────────

@router.post("/games/{game_id}/cards/{instance_id}/discard-hand", response_model=CastleCardInstanceOut)
def discard_from_hand(
    game_id: int,
    instance_id: int,
    notes: str = Query(default=""),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    from sqlalchemy.orm import joinedload
    game = _get_game_or_404(db, game_id)
    if game.game_type_code == "tm":
        from .. import acting as _acting
        _acting.tm_still_played(game, current_user.id)
        # only a rule or a card makes a player discard, and CASTLE asks for it then (the owner, 26 Dec 2026)
        _acting.tm_manual_only_moderator(game, current_user.id, "discard a card")

    my_players = db.query(castle_models.CastleGamePlayer).filter(
        castle_models.CastleGamePlayer.game_id == game_id,
        castle_models.CastleGamePlayer.user_id == current_user.id,
        castle_models.CastleGamePlayer.status == "confirmed",
    ).all()
    if not my_players:
        raise HTTPException(403, "You are not a player in this game")

    inst = (
        db.query(castle_models.CastleGameCardInstance)
        .options(joinedload(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.id == instance_id,
            castle_models.CastleGameCardInstance.game_id == game_id,
        ).first()
    )
    if not inst:
        raise HTTPException(404, "Card instance not found")

    # Find which of this user's players holds the card
    # (the moderator, any player's: he corrects a hand by hand, 28 Dec 2026)
    from ..acting import is_moderator as _is_mod
    holders = game.players if _is_mod(game, current_user.id) else my_players
    player = next((p for p in holders if p.id == inst.held_by_player_id), None)
    if not player or inst.state != "in_hand" and player not in my_players:
        raise HTTPException(403, "Card does not belong to you")

    try:
        deck_engine.discard_from_hand(db, game, player, inst, current_user.id, current_user.display_name, notes)
    except ValueError as exc:
        raise HTTPException(400, str(exc))

    db.commit()
    db.refresh(inst)
    return inst


# ── Retrieve from discard ────────────────────────────────────────────────────

@router.post("/games/{game_id}/cards/{instance_id}/retrieve", response_model=CastleCardInstanceOut)
def retrieve_from_discard(
    game_id: int,
    instance_id: int,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    from sqlalchemy.orm import joinedload as _jl
    game = _get_game_or_404(db, game_id)
    from .. import acting as _acting
    _acting.tm_manual_only_moderator(game, current_user.id, "take a card out of the discard")

    q = db.query(castle_models.CastleGamePlayer).filter(
        castle_models.CastleGamePlayer.game_id == game_id,
        castle_models.CastleGamePlayer.user_id == current_user.id,
        castle_models.CastleGamePlayer.status == "confirmed",
        castle_models.CastleGamePlayer.faction != "moderator",
    )
    if faction:
        q = q.filter(castle_models.CastleGamePlayer.faction == faction)
    player = q.first()
    if not player:
        raise HTTPException(403, "Only non-moderator players can retrieve from discard")

    inst = (
        db.query(castle_models.CastleGameCardInstance)
        .options(_jl(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.id == instance_id,
            castle_models.CastleGameCardInstance.game_id == game_id,
        ).first()
    )
    if not inst:
        raise HTTPException(404, "Card instance not found")

    try:
        deck_engine.retrieve_from_discard(db, game, player, inst, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))

    db.commit()
    db.refresh(inst)
    return inst


@router.post("/games/{game_id}/cards/{instance_id}/return-to-deck")
def return_card_to_deck(
    game_id: int,
    instance_id: int,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Non-moderator player returns a discarded card back to the deck."""
    from sqlalchemy.orm import joinedload as _jl
    from ..routers.gameplay import _get_player
    game = _get_game_or_404(db, game_id)
    from .. import acting as _acting
    _acting.tm_manual_only_moderator(game, current_user.id, "return a card to the deck")
    _get_player(db, game_id, current_user.id, faction)  # validates player exists

    inst = (
        db.query(castle_models.CastleGameCardInstance)
        .options(_jl(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.id == instance_id,
            castle_models.CastleGameCardInstance.game_id == game_id,
        ).first()
    )
    if not inst:
        raise HTTPException(404, "Card instance not found")
    if inst.state not in ("discarded", "removed"):
        raise HTTPException(400, "Card is not in the discard or removed pile")

    turn = db.query(castle_models.CastleGameState).filter(
        castle_models.CastleGameState.game_id == game_id
    ).with_for_update().first()
    current_turn = turn.current_turn if turn else game.current_turn

    inst.state = "in_deck"
    inst.held_by_player_id = None
    inst.draw_order = None
    from ..deck_engine import _log as _dlog
    _dlog(db, game_id, current_turn, current_user.id, current_user.display_name, "card_returned_to_deck", {
        "card_name": inst.card.name,
        "deck_type": inst.deck_type,
        "faction": faction,
    })
    db.commit()
    return {"ok": True}


# ── Delete game ──────────────────────────────────────────────────────────────

class RenameGameRequest(BaseModel):
    name: str


@router.patch("/games/{game_id}/rename", response_model=CastleGameOut)
def rename_game(
    game_id: int,
    data: RenameGameRequest,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    is_admin   = current_user.role == his_models.UserRole.admin
    is_creator = game.created_by_id == current_user.id
    is_mod     = any(p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    if not (is_admin or is_creator or is_mod):
        raise HTTPException(403, "Not authorized to rename this game")
    name = data.name.strip()
    if not name:
        raise HTTPException(400, "Name cannot be empty")
    old_name = game.name
    game.name = name
    if old_name != name:
        _append_log(db, game_id, current_user, "game_renamed", {
            "old_name": old_name,
            "new_name": name,
        })
    db.commit()
    db.refresh(game)
    return game


@router.delete("/games/{game_id}", status_code=204)
def delete_game(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    is_admin     = current_user.role == his_models.UserRole.admin
    is_creator   = game.created_by_id == current_user.id
    is_moderator = any(
        p.user_id == current_user.id and p.faction == "moderator"
        for p in game.players
    )
    if not (is_admin or is_creator or is_moderator):
        raise HTTPException(403, "Not authorized to delete this game")

    # Soft-delete: keep all rows intact so an admin can restore within the
    # retention window. _get_game_or_404 and the list endpoints filter on
    # deleted_at IS NULL so users won't see this game anymore.
    if game.deleted_at is None:
        game.deleted_at = datetime.now(timezone.utc)
        db.commit()


# ── Admin: deleted-games trash bin ────────────────────────────────────────────

@router.get("/admin/deleted-games", response_model=List[CastleGameOut])
def list_deleted_games(
    days: int = Query(30, ge=1, le=365),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    if current_user.role != his_models.UserRole.admin:
        raise HTTPException(403, "Admin only")
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    games = (
        db.query(castle_models.CastleGame)
        .filter(
            castle_models.CastleGame.deleted_at.is_not(None),
            castle_models.CastleGame.deleted_at >= cutoff,
        )
        .order_by(castle_models.CastleGame.deleted_at.desc())
        .all()
    )
    return _attach_last_activity(db, games)


@router.post("/admin/deleted-games/{game_id}/restore", response_model=CastleGameOut)
def restore_deleted_game(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    if current_user.role != his_models.UserRole.admin:
        raise HTTPException(403, "Admin only")
    game = _get_game_or_404(db, game_id, include_deleted=True)
    if game.deleted_at is None:
        raise HTTPException(400, "Game is not deleted")
    game.deleted_at = None
    _append_log(db, game_id, current_user, "game_restored", {})
    db.commit()
    db.refresh(game)
    return game


# ── Random discard from own hand ──────────────────────────────────────────────

@router.post("/games/{game_id}/cards/random-discard", response_model=CastleCardInstanceOut)
def random_discard(
    game_id: int,
    data: CastleRandomDiscardRequest,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    from ..routers.gameplay import _get_player
    game   = _get_game_or_404(db, game_id)
    from .. import acting as _acting
    _acting.tm_manual_only_moderator(game, current_user.id, "discard at random")
    player = _get_player(db, game_id, current_user.id, faction)
    try:
        inst = deck_engine.random_discard_from_hand(
            db, game, player, data.deck_type,
            current_user.id, current_user.display_name,
            exclude_mandatory=data.exclude_mandatory,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    db.refresh(inst)
    return inst


# ── Secret HC discard ─────────────────────────────────────────────────────────

@router.post("/games/{game_id}/cards/{instance_id}/secret-discard", response_model=CastleCardInstanceOut)
def secret_discard_hc(
    game_id: int,
    instance_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    from .. import acting as _acting
    _acting.tm_manual_only_moderator(game, current_user.id, "discard a card")
    my_players = db.query(castle_models.CastleGamePlayer).filter(
        castle_models.CastleGamePlayer.game_id == game_id,
        castle_models.CastleGamePlayer.user_id == current_user.id,
        castle_models.CastleGamePlayer.status == "confirmed",
    ).all()
    if not my_players:
        raise HTTPException(403, "You are not a player in this game")

    inst = (
        db.query(castle_models.CastleGameCardInstance)
        .options(joinedload(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.id == instance_id,
            castle_models.CastleGameCardInstance.game_id == game_id,
        ).first()
    )
    if not inst:
        raise HTTPException(404, "Card not found")

    player = next((p for p in my_players if p.id == inst.held_by_player_id), None)
    if not player:
        raise HTTPException(403, "Card does not belong to you")

    try:
        deck_engine.secret_discard_hc(db, game, player, inst, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    db.refresh(inst)
    return inst


# ── Show card / hand to player ────────────────────────────────────────────────

@router.post("/games/{game_id}/cards/{instance_id}/show", status_code=201)
def show_card(
    game_id: int,
    instance_id: int,
    data: CastleShowCardRequest,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    from ..routers.gameplay import _get_player
    game      = _get_game_or_404(db, game_id)
    player    = _get_player(db, game_id, current_user.id, faction)

    inst = (
        db.query(castle_models.CastleGameCardInstance)
        .options(joinedload(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.id == instance_id,
            castle_models.CastleGameCardInstance.game_id == game_id,
            castle_models.CastleGameCardInstance.state == "in_hand",
            castle_models.CastleGameCardInstance.held_by_player_id == player.id,
        ).first()
    )
    if not inst:
        raise HTTPException(404, "Card not in your hand")

    to_player = _seat_of(db, game_id, data.to_faction)
    if not to_player:
        raise HTTPException(404, f"Faction '{data.to_faction}' not found")

    deck_engine.show_cards_to_player(
        db, game, player, to_player.user_id, [inst], "card",
        current_user.id, current_user.display_name,
        to_faction=data.to_faction,
        notes=data.notes,
    )
    db.commit()
    return {"ok": True, "shown_to": data.to_faction}


@router.post("/games/{game_id}/show-hand", status_code=201)
def show_hand(
    game_id: int,
    data: CastleShowCardRequest,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    from ..routers.gameplay import _get_player
    game   = _get_game_or_404(db, game_id)
    player = _get_player(db, game_id, current_user.id, faction)

    # Include cards locked into a secret submission (edict / Macedonian discard /
    # headline / election) so "show hand" reveals everything you actually hold.
    hand = (
        db.query(castle_models.CastleGameCardInstance)
        .options(joinedload(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.game_id == game_id,
            castle_models.CastleGameCardInstance.state.in_(
                ("in_hand", "headlines_committed", "election_committed",
                 "edict_committed", "macedonian_committed", "chivalry_committed")),
            castle_models.CastleGameCardInstance.held_by_player_id == player.id,
        ).all()
    )
    if not hand:
        raise HTTPException(400, "Hand is empty")

    to_player = _seat_of(db, game_id, data.to_faction)
    if not to_player:
        raise HTTPException(404, f"Faction '{data.to_faction}' not found")

    deck_engine.show_cards_to_player(
        db, game, player, to_player.user_id, hand, "hand",
        current_user.id, current_user.display_name,
        to_faction=data.to_faction,
        notes=data.notes,
    )
    db.commit()
    return {"ok": True, "shown_to": data.to_faction, "count": len(hand)}


@router.post("/games/{game_id}/show-hand-public", status_code=201)
def show_hand_public(
    game_id: int,
    data: CastleShowHandPublicRequest,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Reveal the whole hand to the WHOLE table at once (PIP).

    Same effect as showing the hand to each player one by one, plus a journal
    entry listing every revealed card (code, name and CP).
    """
    from ..routers.gameplay import _get_player
    game   = _get_game_or_404(db, game_id)
    if game.game_type_code != "pip":
        raise HTTPException(400, "Showing a hand publicly is a PIP action")
    player = _get_player(db, game_id, current_user.id, faction)

    # Same set as the private show-hand: cards locked into a secret submission
    # are part of the hand you actually hold, so they are revealed too.
    hand = (
        db.query(castle_models.CastleGameCardInstance)
        .options(joinedload(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.game_id == game_id,
            castle_models.CastleGameCardInstance.state.in_(
                ("in_hand", "headlines_committed", "election_committed",
                 "edict_committed", "macedonian_committed", "chivalry_committed")),
            castle_models.CastleGameCardInstance.held_by_player_id == player.id,
        ).all()
    )
    if not hand:
        raise HTTPException(400, "Hand is empty")

    targets = deck_engine.show_hand_publicly(
        db, game, player, hand,
        current_user.id, current_user.display_name,
        notes=data.notes,
    )
    db.commit()
    return {
        "ok": True,
        "count": len(hand),
        "shown_to": [p.faction for p in targets],
    }


@router.get("/games/{game_id}/shown-cards")
def get_shown_cards(
    game_id: int,
    faction: Optional[str] = Query(None, description="The player's faction: what that player showed, and to whom"),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Who saw which shown hand or card. A player gets what they showed; the
    moderator gets every show. The journal only says that something was shown."""
    game = _get_game_or_404(db, game_id)
    seats = [p for p in game.players if p.user_id == current_user.id and p.faction]
    plays_here = any(p.faction != "moderator" for p in seats)
    is_mod = any(p.faction == "moderator" for p in seats)
    q = db.query(castle_models.CastleShownCard).options(
        joinedload(castle_models.CastleShownCard.from_player),
        joinedload(castle_models.CastleShownCard.card_instance)
        .joinedload(castle_models.CastleGameCardInstance.card),
    ).filter(castle_models.CastleShownCard.game_id == game_id)
    if faction and faction != "moderator":
        from ..routers.gameplay import _get_player
        player = _get_player(db, game_id, current_user.id, faction, allow_during_pause=True)
        q = q.filter(castle_models.CastleShownCard.from_player_id == player.id)
    elif not is_mod:
        raise HTTPException(403, "Only the moderator sees every shown hand and card")
    seat_of_user = {p.user_id: p.faction for p in game.players if p.faction and p.faction != "moderator"}
    groups: dict = {}
    for r in q.order_by(castle_models.CastleShownCard.id).all():
        at = r.created_at.replace(microsecond=0) if r.created_at else None
        to_faction = r.to_faction or seat_of_user.get(r.to_user_id)
        key = (r.from_player_id, r.to_user_id, to_faction, r.show_type, r.turn_number, at)
        g = groups.setdefault(key, {
            "turn": r.turn_number, "at": at.isoformat() if at else None, "show_type": r.show_type,
            "from_faction": r.from_player.faction if r.from_player else None,
            "to_faction": to_faction, "cards": []})
        c = r.card_instance.card if r.card_instance else None
        if c:
            g["cards"].append({"name": c.name, "card_natural_id": c.card_natural_id})
    return sorted(groups.values(), key=lambda g: (g["turn"] or 0, g["at"] or ""), reverse=True)


@router.get("/games/{game_id}/shown-to-me", response_model=List[CastleShownCardOut])
def get_shown_to_me(
    game_id: int,
    faction: Optional[str] = Query(None, description="Active faction — scopes visibility to cards shown to this faction"),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    # A card shown "to France" is read by whoever plays France now, not by who played it then (audit 4, COMPAT-2)
    holder = {p.faction: p.user_id for p in sorted(game.players, key=lambda p: (p.status == "confirmed", p.id))}     # as _seat_of
    mine = [f for f, uid in holder.items() if f and uid == current_user.id]
    q = (
        db.query(castle_models.CastleShownCard)
        .options(
            joinedload(castle_models.CastleShownCard.from_player),
            joinedload(castle_models.CastleShownCard.card_instance)
            .joinedload(castle_models.CastleGameCardInstance.card),
        )
        .filter(
            castle_models.CastleShownCard.game_id == game_id,
            or_(castle_models.CastleShownCard.to_faction.in_(mine),
                and_(castle_models.CastleShownCard.to_faction.is_(None),
                     castle_models.CastleShownCard.to_user_id == current_user.id)),
            castle_models.CastleShownCard.turn_number == game.current_turn,
        )
    )
    # When a faction is specified, only return cards shown to that specific faction.
    # This prevents multi-faction users from seeing cards shown to a different faction.
    if faction:
        q = q.filter(castle_models.CastleShownCard.to_faction == faction)
    records = (
        q
        .order_by(castle_models.CastleShownCard.created_at.desc())
        .all()
    )
    result = []
    for r in records:
        result.append({
            "id": r.id,
            "card_instance_id": r.card_instance_id,
            "card": r.card_instance.card,
            "from_faction": r.from_player.faction if r.from_player else None,
            "from_display_name": r.from_player.user_display_name if r.from_player else None,
            "show_type": r.show_type,
            "turn_number": r.turn_number,
            "created_at": r.created_at,
        })
    return result


# ── HRE religious preference ──────────────────────────────────────────────────


@router.post("/games/{game_id}/hre-preference", status_code=201)
def set_hre_preference(
    game_id: int,
    data: CastleHREPreferenceRequest,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    if game.game_type_code != "vq":
        raise HTTPException(400, "HRE preference only applies to VQ games")
    if game.current_turn != 1:
        raise HTTPException(400, "HRE preference can only be set in turn 1")

    hre_player = db.query(castle_models.CastleGamePlayer).filter(
        castle_models.CastleGamePlayer.game_id == game_id,
        castle_models.CastleGamePlayer.faction == "hre",
        castle_models.CastleGamePlayer.user_id == current_user.id,
    ).first()
    if not hre_player:
        raise HTTPException(403, "Only the HRE player can set this preference")

    valid = {"catholic", "neutral", "protestant"}
    if data.preference not in valid:
        raise HTTPException(400, f"preference must be one of: {', '.join(valid)}")

    gv = dict(game.game_variables or {})
    if gv.get("hre_preference"):
        raise HTTPException(400, "HRE preference already set and cannot be changed")

    gv["hre_preference"] = data.preference
    gv["hre_preference_revealed"] = False
    game.game_variables = gv
    _append_log(db, game_id, current_user, "hre_preference_set", {})
    db.commit()
    return {"ok": True}


@router.post("/games/{game_id}/hre-preference/reveal", status_code=201)
def reveal_hre_preference(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    hre_player = db.query(castle_models.CastleGamePlayer).filter(
        castle_models.CastleGamePlayer.game_id == game_id,
        castle_models.CastleGamePlayer.faction == "hre",
        castle_models.CastleGamePlayer.user_id == current_user.id,
    ).first()
    if not hre_player:
        raise HTTPException(403, "Only the HRE player can reveal this")

    gv = dict(game.game_variables or {})
    pref = gv.get("hre_preference")
    if not pref:
        raise HTTPException(400, "HRE preference not set yet")
    if gv.get("hre_preference_revealed"):
        raise HTTPException(400, "Already revealed")

    gv["hre_preference_revealed"] = True
    game.game_variables = gv
    _append_log(db, game_id, current_user, "hre_preference_revealed", {"preference": pref})
    db.commit()
    return {"ok": True, "preference": pref}


@router.get("/games/{game_id}/deck-cards", response_model=List[CastleCardInstanceOut])
def get_deck_cards(
    game_id: int,
    deck_type: str = Query("main"),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Show deck composition to the game's moderator only. Viewing the deck
    contents is a moderator power — a player (even one who created the game or
    is a site admin) must not be able to peek at the deck order."""
    game = _get_game_or_404(db, game_id)
    is_moderator = any(p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    if not is_moderator:
        raise HTTPException(403, "Only the moderator can view the deck")
    return (
        db.query(castle_models.CastleGameCardInstance)
        .options(joinedload(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.game_id == game_id,
            castle_models.CastleGameCardInstance.state == "in_deck",
            castle_models.CastleGameCardInstance.deck_type == deck_type,
        )
        .order_by(castle_models.CastleGameCardInstance.draw_order.asc().nullslast(),
                  castle_models.CastleGameCardInstance.id)
        .all()
    )


# ── Spain board treasures ─────────────────────────────────────────────────────

@router.get("/games/{game_id}/board-treasures", response_model=List[CastleCardInstanceOut])
def get_board_treasures(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    is_moderator = any(p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    is_spain = any(p.user_id == current_user.id and p.faction == "spain" for p in game.players)
    if not (is_moderator or is_spain):
        raise HTTPException(403, "Only Spain and moderator can view board treasures")
    spain_player = db.query(castle_models.CastleGamePlayer).filter(
        castle_models.CastleGamePlayer.game_id == game_id,
        castle_models.CastleGamePlayer.faction == "spain",
    ).first()
    if not spain_player:
        return []
    return (
        db.query(castle_models.CastleGameCardInstance)
        .options(joinedload(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.game_id == game_id,
            castle_models.CastleGameCardInstance.state == "on_board",
            castle_models.CastleGameCardInstance.held_by_player_id == spain_player.id,
        )
        .all()
    )


@router.post("/games/{game_id}/cards/{instance_id}/take-to-hand", response_model=CastleCardInstanceOut)
def take_board_treasure_to_hand(
    game_id: int,
    instance_id: int,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    from ..routers.gameplay import _get_player
    game = _get_game_or_404(db, game_id)
    from .. import acting as _acting
    _acting.tm_manual_only_moderator(game, current_user.id, "take a card to the hand")
    player = _get_player(db, game_id, current_user.id, faction)
    inst = (
        db.query(castle_models.CastleGameCardInstance)
        .options(joinedload(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.id == instance_id,
            castle_models.CastleGameCardInstance.game_id == game_id,
        ).first()
    )
    if not inst:
        raise HTTPException(404, "Card not found")
    try:
        deck_engine.take_board_treasure_to_hand(db, game, player, inst, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    db.refresh(inst)
    return inst


@router.post("/games/{game_id}/board/add-treasure", response_model=CastleCardInstanceOut)
def add_treasure_to_board(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    is_moderator = any(p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    is_spain     = any(p.user_id == current_user.id and p.faction == "spain"     for p in game.players)
    if not (is_moderator or is_spain):
        raise HTTPException(403, "Only Spain or the moderator can add treasures to the board")
    spain_player = db.query(castle_models.CastleGamePlayer).filter(
        castle_models.CastleGamePlayer.game_id == game_id,
        castle_models.CastleGamePlayer.faction == "spain",
    ).first()
    if not spain_player:
        raise HTTPException(404, "Spain is not in this game")
    actor_faction = "spain" if is_spain else "moderator"
    try:
        inst = deck_engine.add_treasure_to_board(
            db, game, spain_player, current_user.id, current_user.display_name,
            actor_faction=actor_faction,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    db.refresh(inst)
    return inst


# ── Moderator card management ─────────────────────────────────────────────────

class MoveCardRequest(BaseModel):
    instance_id: int
    target_state: str        # in_deck | in_hand | discarded | removed | in_play | on_board | on_board_pt | stored_loot
    target_faction: Optional[str] = None  # required when target_state = in_hand or stored_loot
    container: Optional[int] = None       # used when target_state = stored_loot
    deck_position: Optional[str] = None   # in_deck: "top" (drawn next) | "bottom"; none = after every ordered card


@router.post("/games/{game_id}/admin/move-card", response_model=CastleCardInstanceOut)
def admin_move_card(
    game_id: int,
    data: MoveCardRequest,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    from sqlalchemy.orm import joinedload as _jl
    game = _get_game_or_404(db, game_id)
    is_mod = any(p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    if not is_mod:
        raise HTTPException(403, "Only the moderator can move cards")

    inst = (
        db.query(castle_models.CastleGameCardInstance)
        .options(_jl(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.id == data.instance_id,
            castle_models.CastleGameCardInstance.game_id == game_id,
        ).first()
    )
    if not inst:
        raise HTTPException(404, "Card instance not found")

    target_player = None
    if data.target_state in ("in_hand", "stored_loot"):
        if not data.target_faction:
            raise HTTPException(400, f"target_faction required when moving to {data.target_state}")
        target_player = _seat_of(db, game_id, data.target_faction)
        if not target_player:
            raise HTTPException(404, f"Faction '{data.target_faction}' not found")

    try:
        deck_engine.move_card_admin(
            db, game, inst, data.target_state, target_player,
            current_user.id, current_user.display_name,
            container=data.container, deck_position=data.deck_position,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    db.refresh(inst)
    return inst


@router.get("/games/{game_id}/dice-audit")
def dice_audit(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Everything a player needs to check the dice of a finished game on their
    own (docs/CASTLE_FASE0_DISENO.md, 4.3): for each series of dice whose seed
    has been revealed, the seed and every recorded draw with its position. A
    series still in play shows only its seal: its draws stay private."""
    game = _get_game_or_404(db, game_id)
    from ..rng import seal_public
    is_admin = current_user.role == his_models.UserRole.admin
    if not seal_public() and not is_admin:
        raise HTTPException(404, "Not found")      # not shown to players yet
    if not any(p.user_id == current_user.id for p in game.players) and not is_admin:
        raise HTTPException(403, "You are not in this game")
    rows = (db.query(castle_models.CastleGameRng)
            .filter(castle_models.CastleGameRng.game_id == game_id)
            .order_by(castle_models.CastleGameRng.epoch).all())
    revealed = [r.epoch for r in rows if r.revealed_at is not None]
    cmds = []
    if revealed:
        cmds = (db.query(castle_models.CastleCommand)
                .filter(castle_models.CastleCommand.game_id == game_id,
                        castle_models.CastleCommand.rng_epoch.in_(revealed))
                .order_by(castle_models.CastleCommand.seq).all())
    return {
        "game_id": game_id,
        "epochs": [{"epoch": r.epoch, "commitment": r.commitment,
                    "revealed": r.revealed_at is not None,
                    "seed": bytes(r.seed).hex() if r.revealed_at is not None else None,
                    "counter": int(r.counter) if r.revealed_at is not None else None}
                   for r in rows],
        "commands": [{"seq": c.seq, "verb": c.verb, "epoch": c.rng_epoch,
                      "from": int(c.rng_from), "to": int(c.rng_to), "draws": c.rng_draws or []}
                     for c in cmds if c.rng_from is not None and c.rng_to is not None
                     and c.rng_to != c.rng_from],
    }


@router.get("/games/{game_id}/admin/history")
def admin_history(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """The game's whole recorded history as one file, to replay it or to make
    a test case of it (python -m app.castle.replay export --from FILE).
    Site admins who play no faction in this game only (moderating it is
    fine): it holds every hidden card and choice and the dice seeds."""
    game = _get_game_or_404(db, game_id)
    plays = any(p.user_id == current_user.id and p.faction and p.faction != "moderator" for p in game.players)
    if current_user.role != his_models.UserRole.admin or plays:
        raise HTTPException(403, "Only a site admin who plays no faction in this game")
    from fastapi.responses import Response
    from ..replay import ReplayError, dumps_case, read_case
    try:
        case = read_case(db.connection(), game_id)
    except ReplayError as e:
        raise HTTPException(409, str(e))
    return Response(dumps_case(case), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="castle-game-{game_id}-history.json"'})


class _UndoIn(BaseModel):
    to_seq: int
    # The newest decision the moderator's dialog showed: refused if the game has moved on
    # since (a stale dialog would undo more than it said). Optional for scripts.
    expect_last: Optional[int] = None


def _undo_moderator(db: Session, game_id: int, user) -> castle_models.CastleGame:
    """The moderator of this game, and no one else: not a site admin who does not moderate it."""
    game = _get_game_or_404(db, game_id)
    if not any(p.user_id == user.id and p.faction == "moderator" for p in game.players):
        raise HTTPException(403, "Only the moderator of this game can undo its decisions")
    from .. import undo_steps
    if not undo_steps.enabled():
        raise HTTPException(400, "The undo is switched off on this server")
    return game


@router.get("/games/{game_id}/moderator/undo")
def moderator_undoable(
    game_id: int,
    limit: int = Query(60, ge=1, le=300),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """The latest decisions, newest first, and whether the moderator may undo back to
    each (docs/CASTLE_DESHACER_DISENO.md)."""
    game = _undo_moderator(db, game_id, current_user)
    from .. import undo_steps
    return {"status": game.status, "decisions": undo_steps.undoable(db, game, limit)}


@router.post("/games/{game_id}/moderator/undo")
def moderator_undo(
    game_id: int,
    body: _UndoIn,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Undo decisions to_seq to the last one, both included: the game goes back to the
    state before to_seq, the dice used stay used, the players' own settings stay.
    Checked step by step and once written; refused with nothing changed if any
    step does not match its record (docs/CASTLE_DESHACER_DISENO.md, 4)."""
    game = _undo_moderator(db, game_id, current_user)
    from .. import undo_steps
    if body.expect_last is not None:
        last = db.query(func.max(castle_models.CastleCommand.seq)).filter(
            castle_models.CastleCommand.game_id == game.id).scalar()
        if last != body.expect_last:
            raise HTTPException(409, "The game has moved on since this list was shown: "
                                     "open the undo again to see the decisions as they are now")
    try:
        out = undo_steps.undo(db, game, body.to_seq, current_user.id, current_user.display_name)
    except undo_steps.Refused as e:
        db.rollback()
        raise HTTPException(409, str(e))
    db.commit()
    return out


@router.get("/games/{game_id}/moderator/clocks")
def moderator_clocks(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """How long the table has waited for each faction, the last stretch that ended
    and whom it waits for now (castle/waits.py). The game's moderator only."""
    game = _get_game_or_404(db, game_id)
    if not any(p.user_id == current_user.id and p.faction == "moderator" for p in game.players):
        raise HTTPException(403, "Only the moderator of this game sees its clocks")
    from .. import waits
    return waits.clocks(db, game)


@router.post("/games/{game_id}/moderator/confirm-end")
def moderator_confirm_end(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """The game has ended and waits for its moderator (docs/CASTLE_DESHACER_DISENO.md, 6):
    confirmed, it ends as it would have, its seed published and what the end
    reveals revealed. Final: nothing is undone after this."""
    game = _get_game_or_404(db, game_id)
    if not any(p.user_id == current_user.id and p.faction == "moderator" for p in game.players):
        raise HTTPException(403, "Only the moderator of this game can confirm its end")
    from .. import game_end
    try:
        game_end.confirm(db, game, current_user.id, current_user.display_name)
    except ValueError as e:
        raise HTTPException(409, str(e))
    db.commit()
    return {"status": game.status}


@router.post("/games/{game_id}/admin/snapshot")
def admin_snapshot(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Keep a full copy of the game's state as it is now (docs/CASTLE_FASE0_DISENO.md,
    5.5). The copy stays on the server: it holds every hidden card and choice,
    so only its fingerprint is returned."""
    game = _get_game_or_404(db, game_id)
    is_mod = any(p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    if not is_mod:
        raise HTTPException(403, "Only the moderator can take a snapshot")
    snap = commands.take_snapshot(db, game, "manual")
    db.commit()
    return {"id": snap.id, "command_seq": snap.command_seq, "state_hash": snap.state_hash}


@router.post("/games/{game_id}/admin/repair-setup")
def admin_repair_setup(
    game_id: int,
    apply: bool = Query(False),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Check that the game got its whole set-up and, with apply=true, complete
    what is missing (castle/setup_repair.py). Without apply it only reports."""
    game = _get_game_or_404(db, game_id)
    is_mod = any(p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    if not is_mod:
        raise HTTPException(403, "Only the moderator can repair the set-up")
    from ..setup_repair import repair_setup
    out = repair_setup(db, game, current_user.id, current_user.display_name, apply=apply)
    if apply:
        db.commit()
    else:
        db.rollback()
    return out


@router.post("/games/{game_id}/admin/reshuffle")
def admin_reshuffle(
    game_id: int,
    deck_type: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    is_mod = any(p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    if not is_mod:
        raise HTTPException(403, "Only the moderator can reshuffle the deck")
    deck_engine.reshuffle_deck(db, game, current_user.id, current_user.display_name, deck_type=deck_type)
    db.commit()
    return {"ok": True}


# ── Portuguese board treasures ───────────────────────────────────────────────

@router.get("/games/{game_id}/board-treasures/pt", response_model=List[CastleCardInstanceOut])
def get_portuguese_board_treasures(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Return Portuguese board cards. Only moderator/admin can call this."""
    game = _get_game_or_404(db, game_id)
    is_moderator = any(p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    if not is_moderator:
        raise HTTPException(403, "Only moderator can view Portuguese board card details")
    return (
        db.query(castle_models.CastleGameCardInstance)
        .options(joinedload(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.game_id == game_id,
            castle_models.CastleGameCardInstance.state == "on_board_pt",
        )
        .all()
    )


@router.post("/games/{game_id}/board-portuguese/steal", response_model=CastleCardInstanceOut)
def steal_from_portuguese_board(
    game_id: int,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    from ..routers.gameplay import _get_player
    game = _get_game_or_404(db, game_id)
    player = _get_player(db, game_id, current_user.id, faction)
    try:
        inst = deck_engine.steal_from_portuguese_board(db, game, player, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    db.refresh(inst)
    return inst


@router.post("/games/{game_id}/board-portuguese/discard")
def discard_from_portuguese_board(
    game_id: int,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    from ..routers.gameplay import _get_player
    game = _get_game_or_404(db, game_id)
    is_mod = any(p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    fnorm = (faction or "").strip().lower()
    if fnorm == "moderator":
        if not is_mod:
            raise HTTPException(403, "Not a moderator in this game")
        player = None
    elif fnorm:
        player = _get_player(db, game_id, current_user.id, fnorm)
    else:
        try:
            player = _get_player(db, game_id, current_user.id, None)
        except HTTPException:
            if is_mod:
                player = None
            else:
                raise
    try:
        deck_engine.discard_all_from_portuguese_board(db, game, player, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return {"ok": True}


@router.post("/games/{game_id}/board-portuguese/fill")
def fill_portuguese_board(
    game_id: int,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Refill the Portuguese board up to 3 treasures. Moderator/admin only."""
    game = _get_game_or_404(db, game_id)
    is_mod   = any(p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    if not is_mod:
        raise HTTPException(403, "Only the moderator can refill the Portuguese board")
    turn = deck_engine._current_turn(db, game.id)
    added = deck_engine._refill_pt_board(
        db, game, turn, current_user.id, current_user.display_name,
        target=3,
        actor_faction="moderator",
        log_action="pt_board_refill",
    )
    db.commit()
    return {"ok": True, "added": len(added)}


# ── Stored loot ──────────────────────────────────────────────────────────────

@router.get("/games/{game_id}/stored-loot-counts")
def get_stored_loot_counts(
    game_id: int,
    db: Session = Depends(get_db),
    _: his_models.User = Depends(get_castle_user),
):
    """Return per-faction stored loot counts. Visible to all authenticated users."""
    _get_game_or_404(db, game_id)
    rows = (
        db.query(castle_models.CastleGamePlayer.faction, func.count(castle_models.CastleGameCardInstance.id))
        .join(
            castle_models.CastleGameCardInstance,
            castle_models.CastleGameCardInstance.held_by_player_id == castle_models.CastleGamePlayer.id,
        )
        .filter(
            castle_models.CastleGamePlayer.game_id == game_id,
            castle_models.CastleGameCardInstance.state == "stored_loot",
        )
        .group_by(castle_models.CastleGamePlayer.faction)
        .all()
    )
    return {faction: count for faction, count in rows}


@router.get("/games/{game_id}/stored-loot", response_model=List[CastleCardInstanceOut])
def get_stored_loot(
    game_id: int,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Return stored loot cards. Own faction and moderator only."""
    game = _get_game_or_404(db, game_id)
    is_moderator = any(p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    if is_moderator:
        # The moderator can see any faction
        player = db.query(castle_models.CastleGamePlayer).filter(
            castle_models.CastleGamePlayer.game_id == game_id,
            castle_models.CastleGamePlayer.faction == faction,
        ).first() if faction else None
        q = db.query(castle_models.CastleGameCardInstance).options(
            joinedload(castle_models.CastleGameCardInstance.card)
        ).filter(
            castle_models.CastleGameCardInstance.game_id == game_id,
            castle_models.CastleGameCardInstance.state == "stored_loot",
        )
        if player:
            q = q.filter(castle_models.CastleGameCardInstance.held_by_player_id == player.id)
        return q.all()
    else:
        # Regular player: own loot only — require faction when caller plays multiple roles
        owned = [
            p for p in game.players
            if p.user_id == current_user.id and p.faction not in (None, "moderator")
        ]
        if faction:
            my_player = next((p for p in owned if p.faction == faction), None)
        elif len(owned) > 1:
            raise HTTPException(400, "You play multiple factions — specify ?faction=<name>")
        else:
            my_player = owned[0] if owned else None
        if not my_player:
            raise HTTPException(403, "You are not a non-moderator player in this game")
        return (
            db.query(castle_models.CastleGameCardInstance)
            .options(joinedload(castle_models.CastleGameCardInstance.card))
            .filter(
                castle_models.CastleGameCardInstance.game_id == game_id,
                castle_models.CastleGameCardInstance.state == "stored_loot",
                castle_models.CastleGameCardInstance.held_by_player_id == my_player.id,
            )
            .all()
        )


@router.post("/games/{game_id}/board-portuguese/steal-to-loot", response_model=CastleCardInstanceOut)
def steal_from_portuguese_board_to_loot(
    game_id: int,
    faction: Optional[str] = Query(None),
    container: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    from ..routers.gameplay import _get_player
    game = _get_game_or_404(db, game_id)
    from .. import acting as _acting
    _acting.tm_manual_only_moderator(game, current_user.id, "move cards to the loot")
    player = _get_player(db, game_id, current_user.id, faction)
    try:
        inst = deck_engine.steal_from_portuguese_board_to_loot(
            db, game, player, current_user.id, current_user.display_name,
            container=container,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    db.refresh(inst)
    return inst


@router.post("/games/{game_id}/stored-loot/{instance_id}/take-to-hand", response_model=CastleCardInstanceOut)
def take_loot_to_hand(
    game_id: int,
    instance_id: int,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    from sqlalchemy.orm import joinedload as _jl
    game = _get_game_or_404(db, game_id)
    from .. import acting as _acting
    _acting.tm_manual_only_moderator(game, current_user.id, "take loot to the hand")
    owned = [
        p for p in game.players
        if p.user_id == current_user.id and p.faction not in (None, "moderator")
    ]
    requested = (faction or "").strip().lower() or None
    if requested:
        my_player = next((p for p in owned if p.faction == requested), None)
    else:
        my_player = owned[0] if owned else None
    if not my_player:
        raise HTTPException(403, "Only non-moderator players can use stored loot")
    inst = (
        db.query(castle_models.CastleGameCardInstance)
        .options(_jl(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.id == instance_id,
            castle_models.CastleGameCardInstance.game_id == game_id,
        ).first()
    )
    if not inst:
        raise HTTPException(404, "Card not found")
    try:
        deck_engine.take_from_loot_to_hand(db, game, my_player, inst, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    db.refresh(inst)
    return inst


class _MoveLootToFactionIn(BaseModel):
    to_faction: str
    to_container: int


@router.post("/games/{game_id}/stored-loot/{instance_id}/move-to-faction", response_model=CastleCardInstanceOut)
def move_loot_to_faction(
    game_id: int,
    instance_id: int,
    data: _MoveLootToFactionIn,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Move a stored_loot card from the caller's nao to another player's
    nao. Used by TM cards that let a player steal a nao (loot included).
    Moderator override: pass ?faction=<owner> to move on behalf of the
    current holder."""
    from sqlalchemy.orm import joinedload as _jl
    game = _get_game_or_404(db, game_id)
    from .. import acting as _acting
    _acting.tm_manual_only_moderator(game, current_user.id, "move loot")
    is_mod = any(
        p.user_id == current_user.id and p.faction == "moderator"
        for p in game.players
    )
    if is_mod:
        my_player = None
    else:
        owned = [
            p for p in game.players
            if p.user_id == current_user.id and p.faction not in (None, "moderator")
        ]
        requested = (faction or "").strip().lower() or None
        if requested:
            my_player = next((p for p in owned if p.faction == requested), None)
        else:
            my_player = owned[0] if owned else None
        if not my_player:
            raise HTTPException(403, "Only non-moderator players can move loot")
    inst = (
        db.query(castle_models.CastleGameCardInstance)
        .options(_jl(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.id == instance_id,
            castle_models.CastleGameCardInstance.game_id == game_id,
        ).first()
    )
    if not inst:
        raise HTTPException(404, "Card not found")
    try:
        deck_engine.move_loot_to_faction(
            db, game, my_player, inst,
            to_faction=data.to_faction,
            to_container=data.to_container,
            user_id=current_user.id, user_name=current_user.display_name,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    db.refresh(inst)
    return inst


@router.post("/games/{game_id}/stored-loot/{instance_id}/discard")
def discard_from_loot(
    game_id: int,
    instance_id: int,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    from sqlalchemy.orm import joinedload as _jl
    game = _get_game_or_404(db, game_id)
    from .. import acting as _acting
    _acting.tm_manual_only_moderator(game, current_user.id, "discard loot")
    is_mod = any(p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    if is_mod and not faction:
        my_player = None
    else:
        owned = [
            p for p in game.players
            if p.user_id == current_user.id and p.faction not in (None, "moderator")
        ]
        requested = (faction or "").strip().lower() or None
        if requested:
            my_player = next((p for p in owned if p.faction == requested), None)
        else:
            my_player = owned[0] if owned else None
        if not my_player:
            raise HTTPException(403, "Only non-moderator players can use stored loot")
    inst = (
        db.query(castle_models.CastleGameCardInstance)
        .options(_jl(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.id == instance_id,
            castle_models.CastleGameCardInstance.game_id == game_id,
        ).first()
    )
    if not inst:
        raise HTTPException(404, "Card not found")
    try:
        deck_engine.discard_from_loot(db, game, my_player, inst, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return {"ok": True}


# ── VQ Sea Captain loot-container names ──────────────────────────────────────

@router.get("/games/{game_id}/vq/loot-captains")
def vq_loot_captains_catalog(
    game_id: int,
    db: Session = Depends(get_db),
    _: his_models.User = Depends(get_castle_user),
):
    """Per-faction catalog of available Sea Captains, plus the current
    container slot count and each player's chosen names."""
    game = _get_game_or_404(db, game_id)
    if game.game_type_code != "vq":
        raise HTTPException(400, "Sea Captain loot names are VQ-only")
    current_turn = game.current_turn or 1
    out = {"current_turn": current_turn, "factions": {}}
    for p in game.players:
        if not p.faction or p.faction == "moderator":
            continue
        n = deck_engine._max_loot_containers(game, p.faction)
        if n == 0:
            continue
        out["factions"][p.faction] = {
            "slots": n,
            "all":              deck_engine._vq_captain_catalog(p.faction),
            "available_now":    deck_engine._vq_available_captains(p.faction, current_turn),
            "current":          deck_engine._get_loot_container_names(game, p),
        }
    return out


class LootContainerNamesRequest(BaseModel):
    names: List[str]


@router.put("/games/{game_id}/vq/loot-captains")
def set_vq_loot_captains(
    game_id: int,
    data: LootContainerNamesRequest,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    if game.game_type_code != "vq":
        raise HTTPException(400, "Sea Captain loot names are VQ-only")
    owned = [
        p for p in game.players
        if p.user_id == current_user.id and p.faction not in (None, "moderator")
    ]
    requested = (faction or "").strip().lower() or None
    if requested:
        player = next((p for p in owned if p.faction == requested), None)
    else:
        player = owned[0] if len(owned) == 1 else None
    if not player:
        raise HTTPException(403, "You don't play this faction in this game")
    try:
        names = deck_engine.set_loot_container_names(db, game, player, data.names)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return {"faction": player.faction, "names": names}


class ProtectTreasureRequest(BaseModel):
    instance_id: int


@router.post("/games/{game_id}/spain-board/protect")
def protect_spain_treasure(
    game_id: int,
    data: ProtectTreasureRequest,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    spain_player = db.query(castle_models.CastleGamePlayer).filter(
        castle_models.CastleGamePlayer.game_id == game_id,
        castle_models.CastleGamePlayer.user_id == current_user.id,
        castle_models.CastleGamePlayer.faction == "spain",
    ).first()
    if not spain_player:
        raise HTTPException(403, "Only the Spain player can protect treasures")
    try:
        deck_engine.protect_spain_board_treasure(db, game, spain_player, data.instance_id, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return {"ok": True}


@router.post("/games/{game_id}/spain-board/unprotect")
def unprotect_spain_treasure(
    game_id: int,
    data: ProtectTreasureRequest,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    spain_player = db.query(castle_models.CastleGamePlayer).filter(
        castle_models.CastleGamePlayer.game_id == game_id,
        castle_models.CastleGamePlayer.user_id == current_user.id,
        castle_models.CastleGamePlayer.faction == "spain",
    ).first()
    if not spain_player:
        raise HTTPException(403, "Only the Spain player can unprotect treasures")
    try:
        deck_engine.unprotect_spain_board_treasure(db, game, spain_player, data.instance_id, current_user.id, current_user.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return {"ok": True}


class DistributeRequest(BaseModel):
    target_faction: str
    container: Optional[int] = None


@router.post("/games/{game_id}/spain-board/take-random", response_model=CastleCardInstanceOut)
def take_random_from_spain_board(
    game_id: int,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Spain takes one random unprotected board treasure into their own hand."""
    game = _get_game_or_404(db, game_id)
    spain_player = db.query(castle_models.CastleGamePlayer).filter(
        castle_models.CastleGamePlayer.game_id == game_id,
        castle_models.CastleGamePlayer.user_id == current_user.id,
        castle_models.CastleGamePlayer.faction == "spain",
    ).first()
    if not spain_player:
        raise HTTPException(403, "Only the Spain player can take from their board")
    try:
        inst = deck_engine.take_random_from_spain_board_to_hand(
            db, game, spain_player, current_user.id, current_user.display_name,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    db.refresh(inst)
    return inst


@router.post("/games/{game_id}/spain-board/distribute", response_model=CastleCardInstanceOut)
def distribute_spain_board(
    game_id: int,
    data: DistributeRequest,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    game = _get_game_or_404(db, game_id)
    spain_player = db.query(castle_models.CastleGamePlayer).filter(
        castle_models.CastleGamePlayer.game_id == game_id,
        castle_models.CastleGamePlayer.user_id == current_user.id,
        castle_models.CastleGamePlayer.faction == "spain",
    ).first()
    if not spain_player:
        raise HTTPException(403, "Only the Spain player can distribute board treasures")
    try:
        inst = deck_engine.distribute_from_spain_board_to_faction(
            db, game, spain_player, data.target_faction,
            current_user.id, current_user.display_name,
            container=data.container,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    db.refresh(inst)
    return inst


# ── Helpers ───────────────────────────────────────────────────────────────────

def _get_game_or_404(db: Session, game_id: int, *, include_deleted: bool = False) -> castle_models.CastleGame:
    q = db.query(castle_models.CastleGame).filter(
        castle_models.CastleGame.id == game_id
    )
    if not include_deleted:
        q = q.filter(castle_models.CastleGame.deleted_at.is_(None))
    game = q.first()
    if not game:
        raise HTTPException(404, "Game not found")
    return game


def _assert_participant(game: castle_models.CastleGame, user: his_models.User) -> None:
    """Raise 403 unless the user holds a seat in this game (a site admin is no
    exception: admins have no in-game powers, they may be playing).

    Read/observer endpoints stay open; this guards *state-changing* actions so a
    random logged-in user cannot mutate a game they are not part of. Any faction
    (including the moderator seat) counts as a participant.
    """
    if any(p.user_id == user.id for p in game.players):
        return
    raise HTTPException(403, "You are not a player in this game")


def _append_log(
    db: Session,
    game_id: int,
    user: his_models.User,
    action_type: str,
    action_data: dict,
    card_instance_id: Optional[int] = None,
) -> castle_models.CastleActionLog:
    last = (
        db.query(castle_models.CastleActionLog)
        .filter(castle_models.CastleActionLog.game_id == game_id)
        .order_by(castle_models.CastleActionLog.sequence_number.desc())
        .first()
    )
    seq = (last.sequence_number + 1) if last else 1

    state = (
        db.query(castle_models.CastleGameState)
        .filter(castle_models.CastleGameState.game_id == game_id)
        .first()
    )
    turn = state.current_turn if state else 1

    entry = castle_models.CastleActionLog(
        game_id=game_id,
        turn_number=turn,
        user_id=user.id,
        user_name=user.display_name,
        action_type=action_type,
        action_data=action_data or {},
        sequence_number=seq,
        card_instance_id=card_instance_id,
    )
    db.add(entry)
    db.flush()

    # Fire Web Push notifications (best-effort, never breaks gameplay)
    try:
        from .. import push_dispatcher
        game = (
            db.query(castle_models.CastleGame)
            .filter(castle_models.CastleGame.id == game_id)
            .first()
        )
        if game:
            push_dispatcher.dispatch_castle_push(db, game, entry, user.id)
    except Exception as e:
        import logging
        logging.getLogger(__name__).exception("CASTLE push dispatch failed: %s", e)

    return entry


# ── VQ-063 Nostradamus' Prophecies ───────────────────────────────────────────

def _get_player_by_faction(
    db: Session,
    game: castle_models.CastleGame,
    user: his_models.User,
    faction: Optional[str],
) -> castle_models.CastleGamePlayer:
    owned = [
        p for p in game.players
        if p.user_id == user.id and p.faction != "moderator"
    ]
    if faction:
        player = next((p for p in owned if p.faction == faction), None)
    elif len(owned) > 1:
        raise HTTPException(400, "You play multiple factions — specify ?faction=<name>")
    else:
        player = owned[0] if owned else None
    if not player:
        raise HTTPException(403, "Player not found for this faction")
    return player


@router.post("/games/{game_id}/events/nostradamus/start", response_model=List[CastleCardInstanceOut])
def nostradamus_start(
    game_id: int,
    data: NostradamusStartRequest,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Play VQ-063 as event: draw top 4 (or 8 for France) preview cards."""
    game = _get_game_or_404(db, game_id)
    player = _get_player_by_faction(db, game, current_user, faction)

    inst = (
        db.query(castle_models.CastleGameCardInstance)
        .options(joinedload(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.id == data.instance_id,
            castle_models.CastleGameCardInstance.game_id == game_id,
        ).first()
    )
    if not inst:
        raise HTTPException(404, "Card instance not found")
    if inst.card.card_natural_id != "VQ-063":
        raise HTTPException(400, "This endpoint is only for VQ-063")
    if inst.state != "in_hand":
        raise HTTPException(400, "Card is not in hand")
    if inst.held_by_player_id != player.id:
        raise HTTPException(403, "Card does not belong to this player")
    if (game.game_variables or {}).get("nostradamus_event"):
        raise HTTPException(400, "A Nostradamus event is already in progress")

    # Move Nostradamus card to removed immediately
    inst.state = "removed"
    inst.held_by_player_id = None
    inst.played_at = datetime.now(timezone.utc)
    db.flush()

    # Standard play_event log so the journal reflects "X played event:
    # Nostradamus" regardless of whether Grand Vizier pauses the draw.
    _append_log(db, game_id, current_user, "play_event", {
        "faction": player.faction,
        "card_name": inst.card.name,
        "card_natural_id": inst.card.card_natural_id,
        "card_type": inst.card.card_type,
        "card_description": inst.card.description,
        "final_state": "removed",
        "notes": "",
    }, card_instance_id=inst.id)

    # Grand Vizier intercept: if the Ottoman can cancel non-mandatory events
    # (has an HC in hand AND VQ-001 has never been publicly played) and the
    # caller is not the Ottoman themselves, pause the event and wait for the
    # Ottoman's response before drawing preview cards.
    if player.faction != "ottoman" and deck_engine._ottoman_can_intercept(db, game):
        turn = deck_engine._current_turn(db, game.id)
        deck_engine._set_pending_grand_vizier(
            db, game, turn, current_user.id, current_user.display_name,
            card_natural_id="VQ-063",
            card_instance_id=inst.id,
            player=player,
        )
        db.commit()
        return []

    preview_cards = _nostradamus_draw_preview(db, game, player, current_user)
    db.commit()
    for c in preview_cards:
        db.refresh(c)
    return preview_cards


def _nostradamus_draw_preview(db: Session, game, player, current_user) -> list:
    """Do the actual VQ-063 work: draw preview cards, set nostradamus_event,
    write the nostradamus_draw log entry. Used directly by nostradamus_start
    when no Grand Vizier intercept is needed, and by the GV resolution
    endpoint when the Ottoman declines."""
    n = 8 if player.faction == "france" else 4
    preview_cards = (
        deck_engine._lock_deck_rows(
            db.query(castle_models.CastleGameCardInstance)
            .options(joinedload(castle_models.CastleGameCardInstance.card))
            .filter(
                castle_models.CastleGameCardInstance.game_id == game.id,
                castle_models.CastleGameCardInstance.state == "in_deck",
                castle_models.CastleGameCardInstance.deck_type == "main",
            )
            .order_by(castle_models.CastleGameCardInstance.draw_order.asc().nullslast(),
                  castle_models.CastleGameCardInstance.id)
            .limit(n)
        )
        .all()
    )
    for c in preview_cards:
        c.state = "nostradamus_preview"
        c.held_by_player_id = player.id
    db.flush()

    gv = dict(game.game_variables or {})
    gv["nostradamus_event"] = {
        "faction": player.faction,
        "player_id": player.id,
        "preview_ids": [c.id for c in preview_cards],
    }
    game.game_variables = gv

    _append_log(db, game.id, current_user, "nostradamus_draw", {
        "faction": player.faction,
        "count": len(preview_cards),
    })
    return preview_cards


# ── VQ-001 Grand Vizier intercept response ───────────────────────────────────

class GrandVizierResponse(BaseModel):
    use_vizier: bool


@router.post("/games/{game_id}/events/grand-vizier-response")
def grand_vizier_response(
    game_id: int,
    data: GrandVizierResponse,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Ottoman responds to a pending Grand Vizier intercept prompt."""
    game = _get_game_or_404(db, game_id)
    pending = (game.game_variables or {}).get("pending_grand_vizier")
    if not pending:
        raise HTTPException(400, "No Grand Vizier prompt is pending")

    ottoman = deck_engine._ottoman_player(db, game)
    if not ottoman or ottoman.user_id != current_user.id:
        raise HTTPException(403, "Only the Ottoman player can respond to this prompt")

    turn = deck_engine._current_turn(db, game.id)
    pending_card_id = pending.get("card_natural_id")
    triggering_player = db.query(castle_models.CastleGamePlayer).filter(
        castle_models.CastleGamePlayer.id == pending.get("player_id"),
    ).first()

    if data.use_vizier:
        # Find VQ-001 in Ottoman's hand and discard it publicly.
        from sqlalchemy.orm import joinedload
        vq001 = (
            db.query(castle_models.CastleGameCardInstance)
            .options(joinedload(castle_models.CastleGameCardInstance.card))
            .join(castle_models.CastleCard,
                  castle_models.CastleGameCardInstance.card_id == castle_models.CastleCard.id)
            .filter(
                castle_models.CastleGameCardInstance.game_id == game_id,
                castle_models.CastleGameCardInstance.state == "in_hand",
                castle_models.CastleGameCardInstance.held_by_player_id == ottoman.id,
                castle_models.CastleCard.card_natural_id == "VQ-001",
            ).first()
        )
        if not vq001:
            raise HTTPException(400, "Grand Vizier is not in your hand")
        vq001.state = "hc_discarded"
        vq001.played_at = datetime.now(timezone.utc)
        db.flush()
        _append_log(db, game_id, current_user, "grand_vizier_used", {
            "faction": "ottoman",
            "card_natural_id": "VQ-001",
            "card_name": vq001.card.name,
            "cancelled_card": pending_card_id,
            "cancelled_faction": pending.get("player_faction"),
        }, card_instance_id=vq001.id)
        # The event side-effect does NOT fire — and the cancelled card goes to
        # the discard pile (not removed / not in_play), per the rule for
        # Grand Vizier. We already patch the "removed" case; extend to
        # "in_play" too so a "sometimes" after_event_action doesn't leave
        # the cancelled card as an unresolved active event.
        cancelled_inst_id = pending.get("card_instance_id")
        if cancelled_inst_id:
            cancelled_inst = db.query(castle_models.CastleGameCardInstance).filter(
                castle_models.CastleGameCardInstance.id == cancelled_inst_id,
                castle_models.CastleGameCardInstance.game_id == game_id,
            ).first()
            if cancelled_inst and cancelled_inst.state in ("removed", "in_play"):
                cancelled_inst.state = "discarded"
                cancelled_inst.held_by_player_id = None
                db.flush()
    else:
        # Decline → run the deferred event.
        _append_log(db, game_id, current_user, "grand_vizier_declined", {
            "faction": "ottoman",
            "cancelled_card": pending_card_id,
            "cancelled_faction": pending.get("player_faction"),
        })
        if pending_card_id == "VQ-049":
            deck_engine._trigger_vq049_philippines(
                db, game, turn, current_user.id, current_user.display_name,
            )
        elif pending_card_id == "VQ-063":
            if not triggering_player:
                raise HTTPException(500, "Triggering player vanished — cannot resume Nostradamus")
            _nostradamus_draw_preview(db, game, triggering_player, current_user)
        else:
            raise HTTPException(500, f"Unknown pending card: {pending_card_id}")

    # Clear pending
    gv = dict(game.game_variables or {})
    gv.pop("pending_grand_vizier", None)
    game.game_variables = gv
    db.commit()
    return {"ok": True, "used_vizier": data.use_vizier}


@router.get("/games/{game_id}/events/nostradamus/preview", response_model=List[CastleCardInstanceOut])
def nostradamus_get_preview(
    game_id: int,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Get active Nostradamus preview cards (for page-refresh recovery)."""
    game = _get_game_or_404(db, game_id)
    ev = (game.game_variables or {}).get("nostradamus_event")
    if not ev:
        return []

    player = db.query(castle_models.CastleGamePlayer).filter(
        castle_models.CastleGamePlayer.id == ev["player_id"],
    ).first()
    if not player:
        return []

    is_mod   = any(p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    is_owner = player.user_id == current_user.id and (faction is None or faction == player.faction)
    if not (is_mod or is_owner):
        return []

    return (
        db.query(castle_models.CastleGameCardInstance)
        .options(joinedload(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.game_id == game_id,
            castle_models.CastleGameCardInstance.state == "nostradamus_preview",
            castle_models.CastleGameCardInstance.held_by_player_id == player.id,
        ).all()
    )


@router.post("/games/{game_id}/events/nostradamus/pick", response_model=CastleCardInstanceOut)
def nostradamus_pick(
    game_id: int,
    data: NostradamusPickRequest,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Keep one preview card; shuffle the rest back into the deck."""
    game = _get_game_or_404(db, game_id)
    ev = (game.game_variables or {}).get("nostradamus_event")
    if not ev:
        raise HTTPException(400, "No Nostradamus event in progress")
    if faction and faction != ev["faction"]:
        raise HTTPException(403, "Not your Nostradamus event")

    player = db.query(castle_models.CastleGamePlayer).filter(
        castle_models.CastleGamePlayer.id == ev["player_id"],
    ).first()
    if not player or player.user_id != current_user.id:
        raise HTTPException(403, "Not authorized")

    picked = (
        db.query(castle_models.CastleGameCardInstance)
        .options(joinedload(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.id == data.card_instance_id,
            castle_models.CastleGameCardInstance.game_id == game_id,
            castle_models.CastleGameCardInstance.state == "nostradamus_preview",
            castle_models.CastleGameCardInstance.held_by_player_id == player.id,
        ).first()
    )
    if not picked:
        raise HTTPException(400, "Card is not in your Nostradamus preview")

    # Keep the picked card
    picked.state = "in_hand"
    db.flush()

    # Return the rest to the deck
    others = (
        db.query(castle_models.CastleGameCardInstance)
        .filter(
            castle_models.CastleGameCardInstance.game_id == game_id,
            castle_models.CastleGameCardInstance.state == "nostradamus_preview",
            castle_models.CastleGameCardInstance.held_by_player_id == player.id,
        ).all()
    )
    for o in others:
        o.state = "in_deck"
        o.held_by_player_id = None
    db.flush()

    # Reshuffle main deck
    deck_engine._shuffle_deck(db, game_id)

    # Clear event state
    gv = dict(game.game_variables or {})
    del gv["nostradamus_event"]
    game.game_variables = gv

    _append_log(db, game_id, current_user, "nostradamus_pick", {"faction": player.faction})
    _append_log(db, game_id, current_user, "deck_reshuffled", {"deck_type": "main", "reason": "nostradamus"})

    db.commit()
    db.refresh(picked)
    return picked


# ── VQ-086 Polish Royal Election ──────────────────────────────────────────────

_POLISH_ELIGIBLE_ORDER = ["france", "hre", "spain"]  # tiebreaker priority


def _resolve_polish_election(
    db: Session,
    game: castle_models.CastleGame,
    current_user: his_models.User,
    election: dict,
) -> dict:
    """Compute election result, award VP, move cards, clear event card."""
    eligible  = election["eligible_factions"]
    submissions = election["submissions"]

    scores: dict = {}
    rolls:  dict = {}

    for f in eligible:
        sub = submissions.get(f) or {}
        if not sub.get("pass") and sub.get("card_instance_id"):
            roll = rng_for(db, game).die(why=f"Polish election: {f}")
            rolls[f]  = roll
            scores[f] = sub["ops_value"] + roll
            # Move committed card to discard — HCs go to hc_discarded to preserve ownership
            ci = (
                db.query(castle_models.CastleGameCardInstance)
                .options(joinedload(castle_models.CastleGameCardInstance.card))
                .filter(castle_models.CastleGameCardInstance.id == sub["card_instance_id"])
                .first()
            )
            if ci:
                if ci.card.is_home_card:
                    ci.state = "hc_discarded"
                    # keep held_by_player_id so HC discard pile shows the owner
                else:
                    ci.state = "discarded"
                    ci.held_by_player_id = None
        else:
            scores[f] = 0

    # Move VQ-086 to removed
    election_inst = db.query(castle_models.CastleGameCardInstance).filter(
        castle_models.CastleGameCardInstance.id == election["instance_id"],
    ).first()
    if election_inst:
        election_inst.state = "removed"
        election_inst.held_by_player_id = None
    db.flush()

    # Determine winner
    max_score = max(scores.values(), default=0)
    ivan_wins = max_score <= 5
    winner = None
    if not ivan_wins:
        top = [f for f in eligible if scores.get(f, 0) == max_score]
        for preferred in _POLISH_ELIGIBLE_ORDER:
            if preferred in top:
                winner = preferred
                break

    # Award 2 VP
    if winner:
        wp = next((p for p in game.players if p.faction == winner), None)
        if wp:
            wp.current_vp = (wp.current_vp or 0) + 2
    db.flush()

    choices = []
    for f in eligible:
        sub = submissions.get(f) or {}
        if sub.get("pass") or not sub.get("card_instance_id"):
            choices.append({"faction": f, "pass": True, "total": 0})
        else:
            choices.append({
                "faction":    f,
                "pass":       False,
                "card_name":  sub.get("card_name", "?"),
                "ops_value":  sub.get("ops_value", 0),
                "roll":       rolls.get(f, 0),
                "total":      scores[f],
            })

    result = {"choices": choices, "winner": winner, "ivan_wins": ivan_wins, "scores": scores}

    # Log 1: one entry per faction revealing their choice
    for ch in choices:
        if ch["pass"]:
            _append_log(db, game.id, current_user, "polish_election_reveal_choice", {
                "faction": ch["faction"], "pass": True,
            })
        else:
            _append_log(db, game.id, current_user, "polish_election_reveal_choice", {
                "faction": ch["faction"], "pass": False,
                "card_name": ch["card_name"], "ops_value": ch["ops_value"],
            })

    # Log 2: one dice_roll entry per participant (matching existing dice_roll format)
    for ch in choices:
        if not ch["pass"]:
            _append_log(db, game.id, current_user, "dice_roll", {
                "faction": ch["faction"],
                "sides": 6,
                "count": 1,
                "results": [ch["roll"]],
                "total": ch["roll"],
                "comment": f"Polish Election — {ch['faction'].upper()} total: {ch['ops_value']} ops + {ch['roll']} = {ch['total']}",
            })

    # Log 3: final result
    _append_log(db, game.id, current_user, "polish_election_result", {
        "winner": winner,
        "ivan_wins": ivan_wins,
        "scores": scores,
    })

    return result


@router.post("/games/{game_id}/events/polish-election/start")
def polish_election_start(
    game_id: int,
    data: PolishElectionStartRequest,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Play VQ-086 as event — initiate the Polish Royal Election."""
    game = _get_game_or_404(db, game_id)
    if (game.game_variables or {}).get("polish_election"):
        raise HTTPException(400, "A Polish Royal Election is already in progress")

    inst = (
        db.query(castle_models.CastleGameCardInstance)
        .options(joinedload(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.id == data.instance_id,
            castle_models.CastleGameCardInstance.game_id == game_id,
        ).first()
    )
    if not inst:
        raise HTTPException(404, "Card instance not found")
    if inst.card.card_natural_id != "VQ-086":
        raise HTTPException(400, "This endpoint is only for VQ-086")
    if inst.state != "in_hand":
        raise HTTPException(400, "Card is not in hand")
    if inst.held_by_player_id is None:
        raise HTTPException(400, "Card has no holder")

    game_factions = {p.faction for p in game.players if p.faction and p.faction != "moderator"}
    eligible = [f for f in ["spain", "france", "hre"] if f in game_factions]

    # Capture starter faction before clearing held_by_player_id
    original_player_id = inst.held_by_player_id
    starter_faction = faction
    if not starter_faction and original_player_id:
        starter = db.query(castle_models.CastleGamePlayer).filter(
            castle_models.CastleGamePlayer.id == original_player_id,
        ).first()
        starter_faction = starter.faction if starter else None

    # Move card to in_play (active event, stays visible until election resolves)
    inst.state = "in_play"
    inst.held_by_player_id = None
    inst.played_at = datetime.now(timezone.utc)
    db.flush()

    gv = dict(game.game_variables or {})
    gv["polish_election"] = {
        "instance_id": data.instance_id,
        "started_by_faction": starter_faction,
        "eligible_factions": eligible,
        "submissions": {f: None for f in eligible},
    }
    game.game_variables = gv

    # First log: standard play_event entry (who played the card)
    _append_log(db, game_id, current_user, "play_event", {
        "faction": starter_faction,
        "card_name": inst.card.name,
        "card_natural_id": inst.card.card_natural_id,
        "card_type": inst.card.card_type,
        "final_state": "in_play",
        "notes": "",
    })
    # Second log: election initiated
    _append_log(db, game_id, current_user, "polish_election_started", {
        "faction": starter_faction,
        "eligible_factions": eligible,
    })
    db.commit()
    return {"eligible_factions": eligible, "status": "started"}


@router.post("/games/{game_id}/events/polish-election/submit")
def polish_election_submit(
    game_id: int,
    data: PolishElectionSubmitRequest,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Submit a faction's choice for the Polish Royal Election (secret until all submitted)."""
    game = _get_game_or_404(db, game_id)
    election = (game.game_variables or {}).get("polish_election")
    if not election:
        raise HTTPException(400, "No Polish Royal Election in progress")
    if not faction or faction not in election["eligible_factions"]:
        raise HTTPException(400, f"Faction '{faction}' is not eligible for this election")

    submissions = dict(election.get("submissions", {}))
    if submissions.get(faction) is not None:
        raise HTTPException(400, f"{faction} has already submitted")

    # Verify the caller plays this faction (or is mod/admin)
    player = db.query(castle_models.CastleGamePlayer).filter(
        castle_models.CastleGamePlayer.game_id == game_id,
        castle_models.CastleGamePlayer.user_id == current_user.id,
        castle_models.CastleGamePlayer.faction == faction,
    ).first()
    is_mod   = any(p.user_id == current_user.id and p.faction == "moderator" for p in game.players)
    if not player and not is_mod:
        raise HTTPException(403, "You do not play this faction")

    submission: dict
    if data.card_instance_id is not None:
        if not player:
            raise HTTPException(400, "Need a player record to commit a card")
        ci = (
            db.query(castle_models.CastleGameCardInstance)
            .options(joinedload(castle_models.CastleGameCardInstance.card))
            .filter(
                castle_models.CastleGameCardInstance.id == data.card_instance_id,
                castle_models.CastleGameCardInstance.game_id == game_id,
            ).first()
        )
        if not ci:
            raise HTTPException(404, "Card instance not found")
        if ci.state != "in_hand":
            raise HTTPException(400, "Card is not in hand")
        if ci.held_by_player_id != player.id:
            raise HTTPException(403, "Card does not belong to this faction")
        if ci.card.mandatory_event and not ci.card.is_home_card:
            raise HTTPException(400, "Mandatory event cards cannot be committed to the election")
        # Lock the card until election resolves
        ci.state = "election_committed"
        db.flush()
        submission = {
            "pass": False,
            "card_instance_id": data.card_instance_id,
            "ops_value": ci.card.ops_value,
            "card_name": ci.card.name,
        }
    else:
        submission = {"pass": True, "card_instance_id": None}

    # Store submission (still secret — no card names in the log)
    gv = dict(game.game_variables or {})
    el_state = dict(gv["polish_election"])
    subs = dict(el_state.get("submissions", {}))
    subs[faction] = submission
    el_state["submissions"] = subs
    gv["polish_election"] = el_state
    game.game_variables = gv
    db.flush()

    _append_log(db, game_id, current_user, "polish_election_submission", {"faction": faction})

    # Auto-resolve when all eligible factions have submitted
    result = None
    all_done = all(subs.get(f) is not None for f in el_state["eligible_factions"])
    if all_done:
        result = _resolve_polish_election(db, game, current_user, el_state)
        gv2 = dict(game.game_variables or {})
        del gv2["polish_election"]
        game.game_variables = gv2

    db.commit()
    if result:
        return {"status": "resolved", "result": result}
    submitted_so_far = [f for f, s in subs.items() if s is not None]
    return {"status": "submitted", "submitted_factions": submitted_so_far}


@router.get("/games/{game_id}/events/polish-election/status")
def polish_election_status(
    game_id: int,
    db: Session = Depends(get_db),
    _: his_models.User = Depends(get_castle_user),
):
    """Get current Polish Election state (who has submitted, not what)."""
    game = _get_game_or_404(db, game_id)
    election = (game.game_variables or {}).get("polish_election")
    if not election:
        return {"active": False}
    submitted = {f: (s is not None) for f, s in election["submissions"].items()}
    return {
        "active": True,
        "eligible_factions": election["eligible_factions"],
        "submitted": submitted,
    }


# ── TM-090 Ruler Falls Ill ────────────────────────────────────────────────────

@router.post("/games/{game_id}/events/tm-090")
def tm090_ruler_falls_ill(
    game_id: int,
    data: Tm090RulerFallsIllRequest,
    faction: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Play TM-090 as event: target ruler suffers −1 cards and admin → 0 for
    the rest of this turn. Can be cancelled by TM-062 Witchcraft (intercept
    layer is added in a later PR)."""
    game = _get_game_or_404(db, game_id)
    if game.game_type_code != "tm":
        raise HTTPException(400, "TM-090 is TM-only")
    player = _get_player_by_faction(db, game, current_user, faction)

    inst = (
        db.query(castle_models.CastleGameCardInstance)
        .options(joinedload(castle_models.CastleGameCardInstance.card))
        .filter(
            castle_models.CastleGameCardInstance.id == data.instance_id,
            castle_models.CastleGameCardInstance.game_id == game_id,
        ).first()
    )
    if not inst:
        raise HTTPException(404, "Card instance not found")
    if inst.card.card_natural_id != "TM-090":
        raise HTTPException(400, "This endpoint is only for TM-090")
    if inst.state != "in_hand":
        raise HTTPException(400, "Card is not in hand")
    if inst.held_by_player_id != player.id:
        raise HTTPException(403, "Card does not belong to this player")

    target = (data.target_faction or "").strip().lower()
    valid_targets = set(deck_engine.TM_INITIAL_RULERS.keys())
    if target not in valid_targets:
        raise HTTPException(400, f"Target must be one of {sorted(valid_targets)}")
    if target == player.faction:
        raise HTTPException(400, "Cannot target your own ruler")

    rm = (game.game_variables or {}).get("ruler_modifiers") or {}
    if any((rm.get(f) or {}).get("ruler_falls_ill") for f in rm):
        raise HTTPException(400, "TM-090 Ruler Falls Ill is already active this turn")
    from .gameplay import _tm_enforced
    if _tm_enforced(game, current_user):         # 11.0, as any other event (gameplay.play_card)
        why = deck_engine.tm_play_problem(db, game, player, inst.card, inst.deck_type, "event")
        if why:
            raise HTTPException(400, why)

    # Run the standard play-as-event flow (writes play_event log + moves card
    # to its after_event_action state).
    try:
        deck_engine.play_card(
            db, game, player, inst, "event",
            current_user.id, current_user.display_name,
            notes=data.notes or "",
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))

    turn = deck_engine._current_turn(db, game.id)
    # Witchcraft (TM-062) can cancel TM-090 in the action phase from turn 3
    # onward, but only if TM-062 is currently in someone's hand. Pause the
    # effect and wait for the non-triggering players' decision before applying
    # the debuff.
    # Response cards: pause only if a holder of TM-062 Witchcraft set it to
    # pause for this card (and this player); otherwise it resolves at once.
    paused = deck_engine.tm_open_response_window(
        db, game, turn, current_user.id, current_user.display_name,
        card_natural_id="TM-090",
        card_instance_id=inst.id,
        triggering_player=player,
        deferred={
            "kind": "tm090_ruler_falls_ill",
            "target_faction": target,
        },
    )

    db.commit()
    return {"ok": True, "target_faction": target, "pending_witchcraft": paused}


# ── TM-062 Witchcraft response ───────────────────────────────────────────────

class WitchcraftResponse(BaseModel):
    use: bool
    faction: str


@router.post("/games/{game_id}/events/witchcraft-response")
def witchcraft_response(
    game_id: int,
    data: WitchcraftResponse,
    db: Session = Depends(get_db),
    current_user: his_models.User = Depends(get_castle_user),
):
    """Non-triggering TM player decides whether to play TM-062 Witchcraft to
    cancel the current pending event. Holders see Use/Decline; non-holders
    see Confirm-only — the two look identical from outside to keep bluff
    intact."""
    game = _get_game_or_404(db, game_id)
    pending = (game.game_variables or {}).get("pending_witchcraft")
    if not pending:
        raise HTTPException(400, "No Witchcraft prompt is pending")

    fnorm = (data.faction or "").strip().lower()
    if not fnorm:
        raise HTTPException(400, "faction required")
    if fnorm == pending.get("player_faction"):
        raise HTTPException(403, "The triggering player cannot respond to Witchcraft")
    if pending.get("mode") == "config" and fnorm != pending.get("waiting"):
        raise HTTPException(403, "Nothing to answer")

    # The caller must own the responding faction, or be the moderator acting
    # for it (castle/acting.py). A site admin is no exception.
    from .. import acting
    caller_owns = acting.seat_for(db, game, current_user.id, fnorm) is not None
    if not caller_owns:
        raise HTTPException(403, "You don't control that faction")

    no_responses = list(pending.get("no_responses") or [])
    if fnorm in no_responses:
        # Idempotent — declining twice is a no-op. This lets clients close
        # a stale modal without a hard 400 error if the browser lost track
        # of who has already responded.
        return {"ok": True, "used": False, "already_declined": True}

    turn = deck_engine._current_turn(db, game.id)

    if data.use:
        # Find TM-062 in caller's hand. Move to discarded.
        from sqlalchemy.orm import joinedload
        responder = next(
            (p for p in game.players if p.faction == fnorm and p.status == "confirmed"),
            None,
        )
        tm062 = (
            db.query(castle_models.CastleGameCardInstance)
            .options(joinedload(castle_models.CastleGameCardInstance.card))
            .join(castle_models.CastleCard,
                  castle_models.CastleGameCardInstance.card_id == castle_models.CastleCard.id)
            .filter(
                castle_models.CastleGameCardInstance.game_id == game_id,
                castle_models.CastleGameCardInstance.state == "in_hand",
                castle_models.CastleGameCardInstance.held_by_player_id == responder.id if responder else None,
                castle_models.CastleCard.card_natural_id == deck_engine.TM_WITCHCRAFT_CARD,
            ).first()
        )
        if not tm062:
            raise HTTPException(400, "Witchcraft is not in your hand")
        tm062.state = "discarded"
        tm062.held_by_player_id = None
        tm062.played_at = datetime.now(timezone.utc)
        db.flush()
        # Per the rules ("both cards are discarded and the event does not
        # resolve"), the cancelled card must end in the discard pile. The
        # /events/tm-090 (and equivalents) call play_card BEFORE setting
        # pending_witchcraft, and if that card's after_event_action routes
        # it to "in_play" (active event) it would otherwise linger there
        # as a zombie. Force it to "discarded" here so cancellation always
        # matches the rules regardless of the card's default routing.
        cancelled_id = pending.get("card_instance_id")
        deferred = pending.get("deferred") or {}
        if deferred.get("kind") in ("replay_play", "window_card"):
            # the whole play was held: the card discarded, its impulse just 2 CP, no extension
            deck_engine.tm_witchcraft_cancelled_impulse(db, game, deferred, current_user.id, current_user.display_name)
            if deferred.get("call") == "event":      # a card of an event's answer: the event goes on without it
                gv = dict(game.game_variables or {})
                gv.pop("pending_witchcraft", None)
                deck_engine._tm_save_gv(db, game, gv)
                deck_engine.tm_play_window_card(db, game, dict(deferred, answers=deferred.get("decline") or {}),
                                                current_user.id, current_user.display_name, may_pause=False)
        elif cancelled_id:
            cancelled_inst = db.query(castle_models.CastleGameCardInstance).filter(
                castle_models.CastleGameCardInstance.id == cancelled_id,
                castle_models.CastleGameCardInstance.game_id == game_id,
            ).first()
            if cancelled_inst and cancelled_inst.state in ("in_play", "in_hand"):
                deck_engine.tm_card_cancelled(db, game, cancelled_inst)
            deck_engine.tm_witchcraft_cancelled_impulse(db, game, deferred, current_user.id, current_user.display_name)
        _append_log(db, game_id, current_user, "witchcraft_used", {
            "faction": fnorm,
            "card_natural_id": deck_engine.TM_WITCHCRAFT_CARD,
            "card_name": tm062.card.name,
            "cancelled_card": pending.get("card_natural_id"),
            "cancelled_faction": pending.get("player_faction"),
        }, card_instance_id=tm062.id)
        # Clear pending; deferred effect does NOT fire.
        gv = dict(game.game_variables or {})
        gv.pop("pending_witchcraft", None)
        game.game_variables = gv
        from sqlalchemy.orm.attributes import flag_modified
        flag_modified(game, "game_variables")
        if not deck_engine._tm_cards_in_hand(db, game, responder):       # 11.0: his last card
            deck_engine._tm_pass_after_window(db, game, responder, current_user.id, current_user.display_name)
        db.commit()
        return {"ok": True, "used": True}

    if pending.get("mode") == "config":
        # The only player asked lets the event resolve.
        deck_engine._fire_witchcraft_deferred(
            db, game, turn, current_user.id, current_user.display_name,
            pending.get("deferred") or {},
        )
        _append_log(db, game_id, current_user, "tm_response_none", {
            "cancelled_card": pending.get("card_natural_id"),
        })
        db.commit()
        return {"ok": True, "used": False, "all_declined": True}

    # Decline branch. Deliberately no per-faction log or push — publicly
    # naming who declined would leak whether that player holds Witchcraft
    # (or that they held it and chose not to use it). Only the final
    # 'witchcraft_declined_all' resolution is announced.
    no_responses.append(fnorm)
    pending["no_responses"] = no_responses
    gv = dict(game.game_variables or {})
    gv["pending_witchcraft"] = pending
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")

    # Did everyone respond? Fire deferred effect when the no-set covers every
    # non-triggering, non-moderator TM faction.
    eligible = {
        p.faction for p in game.players
        if p.faction in deck_engine.TM_INITIAL_RULERS
        and p.status == "confirmed"
        and p.faction != pending.get("player_faction")
    }
    if eligible.issubset(set(no_responses)):
        # Fire the deferred effect.
        deck_engine._fire_witchcraft_deferred(
            db, game, turn, current_user.id, current_user.display_name,
            pending.get("deferred") or {},
        )
        _append_log(db, game_id, current_user, "witchcraft_declined_all", {
            "cancelled_card": pending.get("card_natural_id"),
        })

    db.commit()
    return {
        "ok": True,
        "used": False,
        "all_declined": not bool((game.game_variables or {}).get("pending_witchcraft")),
    }

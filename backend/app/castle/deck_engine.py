"""
CASTLE deck engine — all card state transitions happen here.
Pure SQLAlchemy, no FastAPI dependencies.
Every mutation appends an immutable log entry and flushes (does NOT commit).
Callers are responsible for db.commit().
"""
import contextlib
from .rng import rng_for
from datetime import datetime, timezone
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from . import models
from ..database import engine as _engine


# When True, _log skips the Web Push dispatch. Bulk operations (game start,
# turn advance) emit many log entries at once; sending a synchronous webpush
# HTTP request per entry per subscribed player made creating a game take
# several seconds. Wrap those bulk phases in _suppress_push() so the whole
# deal is silent — players see the result in-app anyway.
_push_suppressed = False


@contextlib.contextmanager
def _suppress_push():
    global _push_suppressed
    prev = _push_suppressed
    _push_suppressed = True
    try:
        yield
    finally:
        _push_suppressed = prev


def _lock_deck_rows(q):
    """Add ``FOR UPDATE OF card_instance SKIP LOCKED`` to a Query that
    reclaims card instances from the deck.

    Without this lock, two concurrent Draw-a-Card requests can both run
    the ``SELECT ... WHERE state='in_deck'`` before either commits, see
    the same row, and both mark that same card as ``in_hand`` — the
    player only sees one card in hand but the log records two draws.

    SKIP LOCKED lets a second concurrent draw hop past the row the first
    request is claiming and take the next card down the deck, so N
    parallel draws yield N distinct cards. SQLite is skipped: it
    serialises writes at the DB level, so the race can't happen there,
    and SKIP LOCKED isn't supported anyway.

    The ``of=`` clause pins the lock to CastleGameCardInstance so callers
    can freely add ``joinedload(...card)`` or an INNER JOIN on
    CastleCard without Postgres erroring with 'FOR UPDATE cannot be
    applied to the nullable side of an outer join' (joinedload emits a
    LEFT OUTER JOIN)."""
    if _engine.dialect.name == "postgresql":
        return q.with_for_update(skip_locked=True, of=models.CastleGameCardInstance)
    return q

# The card mechanics common to every game (playing, discarding, passing): their
# decisions live in castle/games/common/cards.py (Phase 1, PR 9).
from .games.common import cards as _cards
from .games.tm import victory as _tm_victory_rules

# Maps after_event_action values → CastleGameCardInstance.state values
_ACTION_TO_STATE = _cards.ACTION_TO_STATE


# ── Internal helpers ──────────────────────────────────────────────────────────

def _log(
    db: Session,
    game_id: int,
    turn: int,
    user_id: Optional[int],
    user_name: str,
    action_type: str,
    data: dict,
    card_instance_id: Optional[int] = None,
) -> models.CastleActionLog:
    last = (
        db.query(models.CastleActionLog)
        .filter(models.CastleActionLog.game_id == game_id)
        .order_by(models.CastleActionLog.sequence_number.desc())
        .first()
    )
    seq = (last.sequence_number + 1) if last else 1
    entry = models.CastleActionLog(
        game_id=game_id,
        turn_number=turn,
        user_id=user_id,
        user_name=user_name,
        action_type=action_type,
        action_data=data or {},
        sequence_number=seq,
        card_instance_id=card_instance_id,
    )
    db.add(entry)
    db.flush()

    # Fire Web Push (best-effort). Skipped during bulk phases (see _suppress_push)
    # so a game start / turn advance doesn't block on dozens of HTTP requests.
    if not _push_suppressed:
        try:
            from . import push_dispatcher
            game = db.query(models.CastleGame).filter(models.CastleGame.id == game_id).first()
            if game:
                push_dispatcher.dispatch_castle_push(db, game, entry, user_id)
        except Exception as e:
            import logging
            logging.getLogger(__name__).exception("CASTLE push dispatch failed: %s", e)

    return entry


def _get_state(db: Session, game_id: int) -> models.CastleGameState:
    return db.query(models.CastleGameState).filter(
        models.CastleGameState.game_id == game_id
    ).first()


def _current_turn(db: Session, game_id: int) -> int:
    state = _get_state(db, game_id)
    return state.current_turn if state else 1


def _is_home(card: models.CastleCard) -> bool:
    return card.card_type == "home" or card.is_home_card


def _is_mandatory(card: models.CastleCard) -> bool:
    return card.card_type == "mandatory" or card.mandatory_event


def _pip_forced_dual(
    game: models.CastleGame,
    card: models.CastleCard,
    player: models.CastleGamePlayer,
) -> bool:
    """PIP aligned cards: playing ANOTHER faction's aligned card forces both
    event AND ops (no choice), like a mandatory. A faction playing its own
    aligned card may choose event or ops as normal."""
    aligned = _pip_card_aligned_faction(game, card)
    return bool(aligned) and player.faction != aligned


# PIP minor-power home cards: the card's home_card_faction is the minor's
# label; the recipient is whichever major currently CONTROLS that minor
# (game_variables.pip_minors[<minor_key>].control), or nobody if NONE.
# Maps the card's home_card_faction value → pip_minors state key.
PIP_MINOR_HOME_CARD_FACTIONS = {
    "fatimid": "fatimids",
    "hungary": "hungary",
    "poland": "poland",
    "kievan": "kievan_rus",
    "venice": "venice",
}

# PIP card CSVs use "ere" (Eastern Roman Empire) for Byzantium; the game's
# faction code is "byzantium". Normalise so home_card_faction / aligned_faction
# on the cards resolve to the right player.
PIP_FACTION_ALIASES = {"ere": "byzantium"}


def _pip_norm_faction(game, faction: Optional[str]) -> Optional[str]:
    if game is not None and getattr(game, "game_type_code", None) == "pip":
        return PIP_FACTION_ALIASES.get(faction, faction)
    return faction


_PIP_MAJOR_FACTIONS = frozenset({"seljuk", "byzantium", "hre", "normandy", "papacy"})


def _pip_card_aligned_faction(game, card: models.CastleCard) -> Optional[str]:
    """The major power a PIP card is aligned to, or None.

    The CSV has no dedicated column: home_card_faction is reused as the
    alignment field for NON-home cards (a home card's home_card_faction is its
    owner, handled elsewhere). Only the five majors count as an alignment;
    minor-power codes (used for minor home cards) never make a card aligned.
    """
    if game is None or getattr(game, "game_type_code", None) != "pip":
        return None
    if _is_home(card):
        return None
    raw = card.aligned_faction or card.home_card_faction
    norm = _pip_norm_faction(game, raw)
    return norm if norm in _PIP_MAJOR_FACTIONS else None


# Starting diplomacy overlays, seeded into pip_diplomacy at game creation so the
# backend is authoritative. Keys use the board's upper-triangle order (see the
# frontend PIP_DIPLO_REL_INIT / _pipDiploMajCellExists); everything else is
# implicitly "none". KEEP IN SYNC with the frontend map.
PIP_INITIAL_DIPLOMACY = {
    "seljuk:crusade": "war",
    "papacy:crusade": "allied",
    "seljuk:fatimids": "war",       # Fatimids ↔ Seljuks at war
    "byzantium:normandy": "war",    # Normandy ↔ Byzantium at war
    "hre:normandy": "war",          # Normandy ↔ HRE at war
    "normandy:papacy": "war",       # Normandy ↔ Papacy at war
    "byzantium:papacy": "allied",   # Papacy ↔ Byzantium allied
    "hre:papacy": "allied",         # Papacy ↔ HRE allied
    "byzantium:hre": "allied",      # Byzantium ↔ HRE allied
}


def _pip_minor_controller_faction(
    game: models.CastleGame, home_card_faction: str
) -> Optional[str]:
    """Faction controlling the PIP minor tied to this home card, or None."""
    minor_key = PIP_MINOR_HOME_CARD_FACTIONS.get(home_card_faction)
    if not minor_key:
        return None
    minors = (game.game_variables or {}).get("pip_minors") or {}
    st = minors.get(minor_key) or {}
    ctrl = st.get("control")
    return ctrl if ctrl else None


PIP_MINOR_KEY_TO_HOME_CARD = {v: k for k, v in PIP_MINOR_HOME_CARD_FACTIONS.items()}


def pip_sync_minor_home_card(
    db: Session, game: models.CastleGame, minor_key: str,
    user_id: Optional[int], user_name: str,
) -> Optional[str]:
    """Sync one PIP minor's home card to its CURRENT controller (read live from
    game_variables.pip_minors[minor_key].control). Called mid-turn after a
    control change (resolve or manual). Rules:
      • control = major F, card unheld/new     → deal to F (in_hand)
      • control = major F, card in someone else → transfer to F
      • control = major F, card played this turn (discarded/hc_discarded) → SKIP
        (the played card stays in the discard until the end-turn re-deal)
      • control = NONE, card held               → pull out of hand (hc_discarded)
    Returns a short outcome string for logging, or None if nothing changed."""
    if game.game_type_code != "pip":
        return None
    hcf = PIP_MINOR_KEY_TO_HOME_CARD.get(minor_key)
    if not hcf:
        return None
    turn = _current_turn(db, game.id)
    card = db.query(models.CastleCard).filter(
        models.CastleCard.game_type_code == "pip",
        models.CastleCard.home_card_faction == hcf,
    ).first()
    if card is None or not _is_home(card):
        return None
    inst = db.query(models.CastleGameCardInstance).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleGameCardInstance.card_id == card.id,
    ).first()

    minors = (game.game_variables or {}).get("pip_minors") or {}
    ctrl = (minors.get(minor_key) or {}).get("control") or None

    if not ctrl:
        # No controller → the home card must not stay in anyone's hand.
        if inst is not None and inst.state in ("in_hand", "in_play"):
            inst.state = "hc_discarded"
            inst.held_by_player_id = None
            db.flush()
            _log(db, game.id, turn, user_id, user_name, "home_card_returned", {
                "card_name": card.name, "card_natural_id": card.card_natural_id,
            }, card_instance_id=inst.id)
            return f"{card.name} returned (no controller)"
        return None

    player = db.query(models.CastleGamePlayer).filter(
        models.CastleGamePlayer.game_id == game.id,
        models.CastleGamePlayer.faction == ctrl,
        models.CastleGamePlayer.status == "confirmed",
    ).first()
    if player is None:
        return None

    if inst is None:
        inst = models.CastleGameCardInstance(
            game_id=game.id, card_id=card.id, deck_type=card.deck_type,
            state="in_hand", held_by_player_id=player.id, turn_entered=turn,
        )
        db.add(inst)
        db.flush()
        _log(db, game.id, turn, user_id, user_name, "home_card_dealt", {
            "card_name": card.name, "card_natural_id": card.card_natural_id,
            "faction": player.faction,
        }, card_instance_id=inst.id)
        return f"{card.name} dealt to {ctrl}"

    # Already played this turn → leave it in the discard; the end-turn re-deal
    # returns it to whoever controls the minor then.
    if inst.state in ("discarded", "hc_discarded"):
        return None

    if inst.state in ("in_hand", "in_play") and inst.held_by_player_id != player.id:
        inst.held_by_player_id = player.id
        db.flush()
        _log(db, game.id, turn, user_id, user_name, "home_card_dealt", {
            "card_name": card.name, "card_natural_id": card.card_natural_id,
            "faction": player.faction, "transferred": True,
        }, card_instance_id=inst.id)
        return f"{card.name} transferred to {ctrl}"
    return None


def _resolve_home_card_player(
    db: Session, game: models.CastleGame, card: models.CastleCard
) -> Optional[models.CastleGamePlayer]:
    """Return which confirmed player receives this home card this turn."""
    if game.game_type_code == "pip" and card.home_card_faction in PIP_MINOR_HOME_CARD_FACTIONS:
        # Minor-power home card → whoever controls the minor (or nobody).
        ctrl = _pip_minor_controller_faction(game, card.home_card_faction)
        if not ctrl:
            return None
        return db.query(models.CastleGamePlayer).filter(
            models.CastleGamePlayer.game_id == game.id,
            models.CastleGamePlayer.faction == ctrl,
            models.CastleGamePlayer.status == "confirmed",
        ).first()

    if card.home_card_faction == "papacy" and game.game_type_code == "tm":
        # TM: Papal Bull goes to whichever major power is currently allied
        # with the Papacy. If no ally, the card is not dealt this turn.
        ally = (game.game_variables or {}).get("papacy_ally")
        if (game.game_variables or {}).get("tm_papal_muslim"):
            ally = "muslim"                     # 21.7: the Muslim's Papacy through Borgia
        if not ally or ally == "none":
            return None
        return db.query(models.CastleGamePlayer).filter(
            models.CastleGamePlayer.game_id == game.id,
            models.CastleGamePlayer.faction == ally,
            models.CastleGamePlayer.status == "confirmed",
        ).first()

    if card.home_card_faction:
        return db.query(models.CastleGamePlayer).filter(
            models.CastleGamePlayer.game_id == game.id,
            models.CastleGamePlayer.faction == _pip_norm_faction(game, card.home_card_faction),
            models.CastleGamePlayer.status == "confirmed",
        ).first()

    if card.home_card_condition == "papal_ally":
        state = _get_state(db, game.id)
        if state and state.papal_ally_player_id:
            return db.query(models.CastleGamePlayer).filter(
                models.CastleGamePlayer.id == state.papal_ally_player_id
            ).first()

    return None


def _ie_wilhelm_ii(db: Session, game: models.CastleGame, turn: int, user_id: Optional[int], user_name: str) -> None:
    """IE-082 Wilhelm II, played in the turn that ends: "At the end of this turn remove the German
    home card Otto von Bismarck from the game". By itself where the End Phase is (ie_auto
    "end"); elsewhere the journal reminds the table when it is due."""
    from .games.ie import effects as _eff, sequence as _iseq
    gv = game.game_variables or {}
    if not _eff.active(gv, "wilhelm_ii", turn):
        return
    inst = (db.query(models.CastleGameCardInstance).join(models.CastleCard)
            .filter(models.CastleGameCardInstance.game_id == game.id,
                    models.CastleCard.card_natural_id == "IE-001",
                    models.CastleGameCardInstance.state != "removed").first())
    if inst is None:
        return
    auto = _iseq.auto(gv, "end")
    if auto:
        inst.state, inst.held_by_player_id = "removed", None
        db.flush()
    _log(db, game.id, turn, user_id, user_name, "ie_card_removed", {
        "card_name": inst.card.name, "card_natural_id": "IE-001", "why": "Wilhelm II (IE-082)",
        **({} if auto else {"by_hand": True})}, card_instance_id=inst.id)


def _deal_home_cards(
    db: Session, game: models.CastleGame, turn: int,
    user_id: Optional[int], user_name: str,
) -> None:
    """Deal / restore home cards at each turn start.
    - No existing instance → create new in_hand.
    - Existing in hc_discarded → move back to in_hand (HC returns each turn).
    - Existing in_hand / in_play / removed → leave untouched (no duplicate)."""
    home_cards = db.query(models.CastleCard).filter(
        models.CastleCard.game_type_code == game.game_type_code,
        models.CastleCard.available_from_turn <= turn,
    ).all()
    home_cards = [c for c in home_cards if _is_home(c)]
    if not home_cards:
        return

    existing_map = {
        inst.card_id: inst
        for inst in db.query(models.CastleGameCardInstance).filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.card_id.in_([c.id for c in home_cards]),
        ).all()
    }

    for card in home_cards:
        player = _resolve_home_card_player(db, game, card)
        if player is None:
            # PIP minor with no controller: the home card must not linger in a
            # former controller's hand. Pull any held instance out to discard.
            if (
                game.game_type_code == "pip"
                and card.home_card_faction in PIP_MINOR_HOME_CARD_FACTIONS
            ):
                inst = existing_map.get(card.id)
                if inst is not None and inst.state in ("in_hand", "in_play"):
                    inst.state = "hc_discarded"
                    inst.held_by_player_id = None
                    db.flush()
                    _log(db, game.id, turn, user_id, user_name, "home_card_returned", {
                        "card_name": card.name,
                        "card_natural_id": card.card_natural_id,
                    }, card_instance_id=inst.id)
            continue
        existing = existing_map.get(card.id)

        if existing is None:
            # First appearance — create the instance
            inst = models.CastleGameCardInstance(
                game_id=game.id,
                card_id=card.id,
                deck_type=card.deck_type,
                state="in_hand",
                held_by_player_id=player.id,
                turn_entered=turn,
            )
            db.add(inst)
            db.flush()
            _log(db, game.id, turn, user_id, user_name, "home_card_dealt", {
                "card_name": card.name,
                "card_natural_id": card.card_natural_id,
                "faction": player.faction,
            }, card_instance_id=inst.id)

        elif existing.state == "hc_discarded":
            # Played last turn — return to hand for new turn
            existing.state = "in_hand"
            existing.held_by_player_id = player.id
            existing.turn_entered = turn
            db.flush()
            _log(db, game.id, turn, user_id, user_name, "home_card_dealt", {
                "card_name": card.name,
                "card_natural_id": card.card_natural_id,
                "faction": player.faction,
            }, card_instance_id=existing.id)

        elif existing.state == "discarded" and game.game_type_code != "vq":
            # TM (and any non-VQ game): HCs land in the regular discard pile
            # when played. At turn start they return to their owner's hand.
            existing.state = "in_hand"
            existing.held_by_player_id = player.id
            existing.turn_entered = turn
            db.flush()
            _log(db, game.id, turn, user_id, user_name, "home_card_dealt", {
                "card_name": card.name,
                "card_natural_id": card.card_natural_id,
                "faction": player.faction,
            }, card_instance_id=existing.id)

        elif existing.state in ("in_hand", "in_play"):
            # If the rightful holder has changed (e.g. TM papacy ally flipped),
            # transfer the card to the new owner.
            if existing.held_by_player_id != player.id:
                existing.held_by_player_id = player.id
                db.flush()
                _log(db, game.id, turn, user_id, user_name, "home_card_dealt", {
                    "card_name": card.name,
                    "card_natural_id": card.card_natural_id,
                    "faction": player.faction,
                    "transferred": True,
                }, card_instance_id=existing.id)
        # removed → no action (some HCs are permanently removed from the game)


def _add_new_turn_cards(
    db: Session, game: models.CastleGame, turn: int,
    user_id: Optional[int], user_name: str,
    game_variables: dict,
) -> None:
    """Add cards that automatically enter the deck at this turn number.
    Also adds condition-gated cards when their condition is met."""
    all_cards = db.query(models.CastleCard).filter(
        models.CastleCard.game_type_code == game.game_type_code,
        models.CastleCard.available_from_turn == turn,
    ).all()

    # Skip any card that already has an instance in this game (e.g. Normandy's
    # Turn 0 pre-game cards) so it isn't duplicated when its turn arrives.
    already_instanced = {
        cid for (cid,) in db.query(models.CastleGameCardInstance.card_id).filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.card_id.in_([c.id for c in all_cards]),
        ).all()
    } if all_cards else set()

    for card in all_cards:
        if _is_home(card):
            continue  # home cards handled by _deal_home_cards
        if card.id in already_instanced:
            continue
        # Check available_condition (e.g. "catholic_league")
        if card.available_condition:
            if not game_variables.get(card.available_condition, False):
                continue
        # 20.7: the Treaty of Barcelona card leaves the game once the treaty is
        # signed (by France without it) or after the Death of Ferrante of Naples
        gone = (game.game_type_code == "tm" and card.card_natural_id == "TM-118"
                and (game_variables.get("treaty_barcelona") or game_variables.get("naples_dissolved")))
        inst = models.CastleGameCardInstance(
            game_id=game.id,
            card_id=card.id,
            deck_type=card.deck_type,
            state="removed" if gone else "in_deck",
            turn_entered=turn,
        )
        db.add(inst)
        db.flush()
        if gone:
            _log(db, game.id, turn, user_id, user_name, "toggle_card_removed", {
                "toggle": "treaty_barcelona", "card_natural_id": card.card_natural_id, "card_name": card.name,
                "from_state": "entering the deck"}, card_instance_id=inst.id)
            continue
        _log(db, game.id, turn, user_id, user_name, "card_entered_deck", {
            "card_name": card.name,
            "card_natural_id": card.card_natural_id,
            "deck_type": card.deck_type,
        }, card_instance_id=inst.id)


# ── TM: the Card Draw Phase (8.3, 20.2, 20.3, 20.6, 20.7, 21.7) ────────────
# The server makes the Aragonese and French rolls itself, logs them, and deals
# the extra cards they win. Control of the spaces comes from the TM map
# (game_variables.tm_markers; the 1470 setup before the map is switched on),
# the spaces' home powers from the board data the map is drawn with.
_TM_BOARD_DEF = None
_TM_SPANISH = {"castile", "aragon", "spain"}
_TM_ARAGON_KINGDOMS = [  # (kingdom, turns, required space, lowest roll)
    ("Valencia", "all", "valencia", 4), ("Catalonia", "all", "barcelona", 3),
    ("Mallorca", "odd", "mallorca", 6), ("Sardinia", "odd", "cagliari", 5),
    ("Sicily", "even", "palermo", 4), ("Roussillon", "even", "perpignan", 6),
]
_TM_NOBLES = [  # (house, name, required space)
    ("armagnac", "Armagnac", "auch"), ("orleans", "Orléans", "orleans"), ("anjou", "Anjou", "poitiers"),
    ("bourbon", "Bourbon", "lyon"), ("navarre", "Foix-Navarre", "pamplona"), ("alencon", "Alençon", None),
]
_TM_NA_KEYS = ("marrakech", "fez", "tangier", "tlemcen")   # Algiers stays independent until the Regency
_TM_PT_KEYS = ("ceuta", "coimbra", "oporto", "lisbon")


def _tm_board_def() -> dict:
    global _TM_BOARD_DEF
    if _TM_BOARD_DEF is None:
        import json, os
        path = os.path.join(os.path.dirname(__file__), "..", "..", "..", "frontend", "castle", "static", "data", "tm-board.json")
        try:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
            _TM_BOARD_DEF = {"spaces": {sp["id"]: sp for sp in d.get("spaces", [])},
                             "powers": d.get("powers", {}), "initial": d.get("initialMarkers", []),
                             "catalog": d.get("catalog", {}), "control": d.get("control", {}),
                             "leaders": {l["id"]: l for l in d.get("leaders", []) if isinstance(l, dict) and l.get("id")},
                             "settlements": {x["id"]: x for x in d.get("settlements", []) if isinstance(x, dict) and x.get("id")},
                             "edges": [(e["a"], e["b"], e.get("kind")) for e in d.get("edges", []) if isinstance(e, dict)],
                             "pieces": d.get("pieces", {}),
                             "seas": {z["id"]: z for z in d.get("seas", []) if isinstance(z, dict) and z.get("id")}}
        except Exception:
            _TM_BOARD_DEF = {"spaces": {}, "powers": {}, "initial": [], "catalog": {}, "control": {}, "leaders": {}, "settlements": {}, "edges": [],
                             "pieces": {}, "seas": {}}
    return _TM_BOARD_DEF


class _TmBoard:
    """Who holds what on the TM map, read the way the map reads it."""

    def __init__(self, game: models.CastleGame, turn: int):
        d = _tm_board_def()
        self.gv = game.game_variables or {}
        self.turn = turn
        self.spaces, self.powers = d["spaces"], d["powers"]
        on = bool(self.gv.get("tm_board")) and isinstance(self.gv.get("tm_markers"), list)
        self.on = on
        ms = [m for m in (self.gv.get("tm_markers") if on else d["initial"]) if isinstance(m, dict)]
        if not any(m.get("kind") == "piece" for m in ms):
            ms = ms + [m for m in d["initial"] if isinstance(m, dict) and m.get("kind") == "piece"]
        self.markers = ms
        self.ctrl = {}
        for m in ms:                     # the first control marker on a space counts, as on the map
            if m.get("kind") == "control" and m.get("space") not in self.ctrl:
                self.ctrl[m.get("space")] = m.get("power")
        minors = self.gv.get("tm_minors") or {}
        self.navarre_ally = ((minors.get("navarre") or {}).get("control")) if isinstance(minors, dict) else None

    def controller(self, sid):
        sp = self.spaces.get(sid)
        if sid == "algiers" and not (self.gv or {}).get("algiers_regency"):
            return "independent"                      # 20.2: nobody controls Algiers until the Algiers Regency
        p = self.ctrl.get(sid) or _tm_home_now(sp, self.gv)
        if p == "naples" and (self.gv or {}).get("naples_dissolved"):
            return "independent"                      # 21.7: after Ferrante's death the kingdom's spaces are independent
        if p in _TM_SPANISH and sp:
            hs = _tm_homes(sid, self.gv)
            return "castile" if "castile" in hs else "aragon" if "aragon" in hs else "spain"
        return p

    def homes(self, sid):
        """The powers whose home space it is now (_tm_homes); none before it enters play (20.2)."""
        return _tm_homes(sid, self.gv) if self.in_play(sid) else ()

    def home_keys(self, power, held=True):
        """The home keys of a power now, Paris among France's; held: those it controls."""
        return sorted(sid for sid in self.spaces if _tm_is_key(sid, self.gv) and power in self.homes(sid)
                      and (not held or self.controller(sid) == power))

    def player_of(self, power):
        if power in _TM_SPANISH:
            return "spain"
        return (self.powers.get(power) or {}).get("player")

    def unit_player(self, m):
        """Whose a unit on the map is, for everything it counts for: one captured (TM-049), the Djerba
        corsair (21.8) or on loan (9.2), whoever's it serves; an allied minor's, its major's (21.3)."""
        from .games.tm.engagement import power_player
        return power_player(self.gv, _tm_unit_power(m)) if m.get("kind") == "unit" else None

    def squadrons_at(self, sid, player):
        """How many of the player's naval squadrons (not corsairs) are in a place."""
        cat = _tm_board_def()["catalog"]
        return sum(int(m.get("v") or 1) for m in self.markers if m.get("space") == sid and m.get("face") != "C"
                   and (cat.get(m.get("ctype")) or {}).get("unit") == "ns" and self.unit_player(m) == player)

    def in_unrest(self, sid):
        """12.4: in Unrest for whoever holds it, a Morisco Uprising too for all but the Nasrids (20.1)."""
        from .games.tm.engagement import unrest_spaces
        return sid in unrest_spaces(dict(self.gv, tm_board=True, tm_markers=self.markers), [self.controller(sid)])

    def held_by(self, player, sid):
        return self.player_of(self.controller(sid)) == player

    def benefits(self, player, sid):
        """12.4: controlled by the player and not in Unrest. Such a space gives no benefit of its
        control: plunder, trade, caravans, the Canary Islands and Ceuta (the owner's ruling of
        26 Dec 2026)."""
        return self.held_by(player, sid) and not self.in_unrest(sid)

    def in_play(self, sid):
        sp = self.spaces.get(sid) or {}
        return not (sp.get("berber") and self.turn < 4)

    def busy(self, box):
        """A Foreign War going on: over once no independent unit is left on its card (20.9)."""
        from .games.tm.foreign_war import independents_left
        return bool(independents_left(self.gv, box))

    def french_holds(self, sid):
        c = self.controller(sid)
        return c == "france" or (sid == "pamplona" and c == "navarre" and self.navarre_ally == "france")

    def noble_level(self, house):
        if house == "navarre" and self.navarre_ally == "france":
            return 5
        if house == "navarre" and self.controller("pamplona") == "france":
            return 3                     # 20.7: Pamplona taken (a fortified space: by assault)
        import re
        for m in self.markers:
            if m.get("kind") == "piece" and m.get("type") == "noble_" + house:
                k = re.match(r"^noble\.\w+\.(\d)$", m.get("space") or "")
                return int(k.group(1)) if k else 0
        return 0

    def loyal_houses(self):
        return sum(1 for h, _, _ in _TM_NOBLES if h != "navarre" and self.noble_level(h) >= 5)


# ── TM 22.1: Surrender of the Principality of Catalonia ─────────────────────
# Checked in every Victory Determination Phase (the end of the turn) while the
# map is in use: if a major power other than Catalonia holds Barcelona, the
# Principality surrenders to the Spanish, and its effects are applied here.
_TM_CAT_PAIR_SPACES = {"perpignan", "ceret", "gerona", "palamos", "tarragona"}
_TM_SHAPE = {"key": "square", "strategic": "triangle"}
_TM_NAPLES_LATE_STRATEGIC = ("gaeta", "cerignola", "garigliano")


def tm_tui_key(gv: Optional[dict]) -> bool:
    """20.4, TM-107: Tui is a new key while the Beltranejos hold it, fortified as any key (2.1); in another
    power's hands "the space becomes a simple space"."""
    if not (gv or {}).get("tui_key"):
        return False
    from types import SimpleNamespace
    return _TmBoard(SimpleNamespace(game_variables=gv), 1).controller("tui") == "beltranejos"


def tm_space_type(gv: Optional[dict], sid: str) -> Optional[str]:
    """A space's type now: until the Death of Ferrante of Naples, the kingdom's strategic
    spaces are "considered simple unfortified (circular) spaces" (21.7)."""
    if sid in _TM_NAPLES_LATE_STRATEGIC and not (gv or {}).get("naples_dissolved"):
        return "simple"
    if sid == "tui" and tm_tui_key(gv):
        return "key"
    return (_tm_board_def()["spaces"].get(sid) or {}).get("type")


def tm_independent_home(gv: Optional[dict], sid: str) -> bool:
    """Whether a space is an independent one by itself now, whoever holds it: the kingdom of
    Naples' spaces only once Ferrante has died (21.7); before, they are a minor power's."""
    sp = _tm_board_def()["spaces"].get(sid) or {}
    if sp.get("home") == "naples":
        return bool((gv or {}).get("naples_dissolved"))
    # 2.1: Tunis, Ragusa and the Canary Islands too, whose home in the data is their own
    return bool({"independent", "tunis", "ragusa", "guanche"} & {sp.get("home"), sp.get("home2")})


def _tm_homes(sid: str, gv: Optional[dict]) -> tuple:
    """The powers whose home space sid is now (2.4: a split space serves either). From the
    Nasrid surrender on, every space printed in the Nasrid colour, the keys too, is a
    Castilian home space (22.1) and no longer a Nasrid one (what the Moriscos may still do
    there is 20.1's own); Algiers is North African only after the Algiers Regency (20.2)."""
    sp = _tm_board_def()["spaces"].get(sid) or {}
    hs = tuple(h for h in (sp.get("home"), sp.get("home2")) if h)
    if "nasrid" in hs and (gv or {}).get("nasrids_surrender"):
        hs = ("castile",)
    if sid == "algiers" and not (gv or {}).get("algiers_regency"):
        hs = tuple(h for h in hs if h != "north_africa")
    return hs


def _tm_is_key(sid: str, gv: Optional[dict] = None) -> bool:
    """A key; Paris has "the same characteristics as a French home key" (20.7), and Tui is one in this game (gv)
    after TM-107 (tm_tui_key)."""
    return sid == "paris" or (_tm_board_def()["spaces"].get(sid) or {}).get("type") == "key" or sid == "tui" and tm_tui_key(gv)


def _tm_nasrid_home(sp: dict) -> bool:
    """A Nasrid non-key home space of its own (not Zahara or Gibraltar, also
    Castilian): where 20.1's Reconquista control markers are used."""
    return sp.get("home") == "nasrid" and not sp.get("home2") and sp.get("type") != "key"


def _tm_set_reconquista_control(gv_markers: list, d: dict, sid: str, power: str) -> None:
    """20.1 Control Markers in Nasrid Home Spaces (the map's setNasridHomeControl):
    - Spain takes it from the Nasrid with no marker there: a special Spanish
      marker (the home property is lost in the Winter, 18.2, unless retaken);
      with a Nasrid marker, or one of any other power, there: a normal one;
    - the Nasrid takes it: from a special Spanish marker, or from any power but
      Spain, no marker (home again); from a normal Spanish one, a Nasrid marker
      (home property lost);
    - any other power: its own marker, as usual."""
    sp = d["spaces"].get(sid) or {}
    shape = _TM_SHAPE.get(sp.get("type")) or "hex"
    old = next((m for m in gv_markers if m.get("kind") == "control" and m.get("space") == sid), None)
    marker = "spain" if power in _TM_SPANISH else ("nasrid" if power == "morisco" else power)
    new = None
    if marker == "spain":
        if old and old.get("power") == "spain":
            new = old
        elif not old:
            new = {"kind": "control", "space": sid, "power": "spain", "shape": shape, "special": True}
        else:
            new = {"kind": "control", "space": sid, "power": "spain", "shape": shape}
    elif marker == "nasrid":
        if old and old.get("power") == "nasrid":
            new = old
        elif old and old.get("power") == "spain" and not old.get("special"):
            new = {"kind": "control", "space": sid, "power": "nasrid", "shape": shape, "lost": True}
    elif marker in d["control"]:
        new = {"kind": "control", "space": sid, "power": marker, "shape": shape}
    gv_markers[:] = [m for m in gv_markers if not (m.get("kind") == "control" and m.get("space") == sid)]
    if new is not None:
        gv_markers.append(new)


def _tm_home_now(sp: Optional[dict], gv: Optional[dict]) -> Optional[str]:
    """Whose a space is with no control marker on it: its home power; after the Catalan
    surrender (22.1) a Catalan home space is Aragon's (all five are Aragonese homes too):
    no marker says so (the owner, 14 Dec 2026)."""
    home = (sp or {}).get("home")
    if home == "catalonia" and (gv or {}).get("catalans_surrender") and (sp or {}).get("home2") == "aragon":
        return "aragon"
    return home


def tm_catalan_tidy(game: models.CastleGame) -> int:
    """After the Catalan surrender: a Spanish control marker on a Catalan home space
    without a printed shape (Lérida, Puigcerdà) says nothing the map does not, so it goes
    (the shaped key and strategic spaces keep Spain's square or triangle, like every Spanish
    home key). Run after every write (castle/derived.py). The markers taken off."""
    gv = game.game_variables or {}
    ms = gv.get("tm_markers")
    if not gv.get("catalans_surrender") or not isinstance(ms, list):
        return 0
    spaces = _tm_board_def()["spaces"]

    def idle(m):
        sp = spaces.get(m.get("space")) or {}
        return (isinstance(m, dict) and m.get("kind") == "control" and m.get("power") in _TM_SPANISH
                and _tm_home_now(sp, gv) == "aragon" and not _TM_SHAPE.get(sp.get("type")))
    keep = [m for m in ms if not idle(m)]
    if len(keep) == len(ms):
        return 0
    game.game_variables = dict(gv, tm_markers=keep)
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    return len(ms) - len(keep)


def tm_ghost_counters(gv: dict) -> list:
    """The land counters of class "spain", which has none (its land units are Castile's or
    Aragon's): the two regulars the Death of Ferrante left so in a Spanish Naples until 26 Dec 2026."""
    ms = (gv or {}).get("tm_markers")
    cat = _tm_board_def()["catalog"]
    return [m for m in (ms if isinstance(ms, list) else []) if isinstance(m, dict) and m.get("kind") == "unit"
            and str(m.get("ctype") or "").startswith("spain.") and m.get("ctype") not in cat]


def tm_real_counters(db: Session, game: models.CastleGame) -> int:
    """Those counters become what 21.7 gives, Aragonese regulars, as many as the force pool has
    (5.3); displaced (12.5) if somebody else took the space meanwhile. Run after every write
    (castle/derived.py) and at start-up (setup_repair). How many counters were put right."""
    gv = game.game_variables or {}
    ghosts = tm_ghost_counters(gv)
    if not ghosts:
        return 0
    from .games.tm import events as EV
    from .games.tm.spring import class_totals, fit_pool
    gv = dict(gv, tm_markers=[dict(m) for m in gv["tm_markers"] if m not in ghosts])
    before, turn = class_totals(gv["tm_markers"]), game.current_turn or 1
    b = EV._board(gv, turn)
    out = []
    for sid in sorted({m["space"] for m in ghosts}):
        new = [EV.unit_marker("aragon", "reg", sid) for m in ghosts if m["space"] == sid for _ in range(int(m.get("v") or 1))]
        if b.player_of(b.controller(sid)) == "spain" or any(_tm_unit_power(m) in _TM_SPANISH and m.get("space") == sid
                                                            for m in gv["tm_markers"] if m.get("kind") == "unit"):
            gv["tm_markers"] += new
            continue
        others = [m for m in gv["tm_markers"] if m.get("space") == sid]
        rest = [m for m in gv["tm_markers"] if m.get("space") != sid]
        gv["tm_markers"] = rest + new                 # they alone leave
        out += EV.displace(gv, turn, sid, ["aragon"])
        gv["tm_markers"] = gv["tm_markers"] + others
    gv["tm_markers"], _short = fit_pool(gv["tm_markers"], before)
    _tm_save_gv(db, game, gv)
    _log(db, game.id, turn, None, "CASTLE", "tm_event",
         {"nid": "TM-034", "player": "spain", "displaced": out,
          "note": "the regulars received in Naples, whose counters belonged to no power, are Aragonese now (21.7)"})
    return len(ghosts)


def _tm_set_control(gv_markers: list, d: dict, sid: str, power: str, reconquista: bool = True) -> None:
    """Hand a space to a power the way the map's setController does: the
    marker takes the space's shape; a home power needs none, except a major
    power on its own key or strategic space. A Nasrid non-key home space
    follows 20.1's Reconquista markers (reconquista=False: the Nasrid
    surrender's normal Spanish markers, 22.1)."""
    sp = d["spaces"].get(sid) or {}
    if reconquista and _tm_nasrid_home(sp):
        return _tm_set_reconquista_control(gv_markers, d, sid, power)
    gv_markers[:] = [m for m in gv_markers if not (m.get("kind") == "control" and m.get("space") == sid)]
    marker = "spain" if power in _TM_SPANISH else power
    major = bool((d["powers"].get(power) or {}).get("player"))
    home = power == sp.get("home") or (power in _TM_SPANISH and sp.get("home") in _TM_SPANISH)
    shape = _TM_SHAPE.get(sp.get("type"))
    if marker in d["control"] and (not home or (shape and major)):
        gv_markers.append({"kind": "control", "space": sid, "power": marker, "shape": shape or "hex"})


def _tm_catalan_surrender(db: Session, game: models.CastleGame, turn: int, ended: int,
                          user_id: Optional[int], user_name: str) -> bool:
    gv = dict(game.game_variables or {})
    if gv.get("catalans_surrender") or not (gv.get("tm_board") and isinstance(gv.get("tm_markers"), list)):
        return False
    b = _TmBoard(game, turn)
    holder = b.controller("barcelona")
    if holder == "catalonia" or not b.player_of(holder):
        return False
    d = _tm_board_def()
    ms = [m for m in gv["tm_markers"] if isinstance(m, dict)]

    def power_of(m):
        if m.get("kind") == "unit":
            return (d["catalog"].get(m.get("ctype")) or {}).get("power")
        if m.get("kind") == "leader":
            return "catalonia" if m.get("id") == "anjou" else (d["leaders"].get(m.get("id")) or {}).get("power")
        return None

    gone = [m for m in ms if power_of(m) == "catalonia"]
    ms = [m for m in ms if power_of(m) != "catalonia"]
    held = [sid for sid in d["spaces"] if b.controller(sid) == "catalonia"]
    cat_home = lambda sp: "catalonia" in (sp.get("home"), sp.get("home2"))
    aragon_home = lambda sp: "aragon" in (sp.get("home"), sp.get("home2"))
    pairs = [sid for sid in held if sid in _TM_CAT_PAIR_SPACES or cat_home(d["spaces"][sid])]
    threes = [sid for sid in held if sid not in pairs and aragon_home(d["spaces"][sid])]
    three_count = sum(2 if d["spaces"][sid].get("type") == "key" else 1 for sid in threes)
    vp = len(pairs) // 2 + three_count // 3
    french = lambda sid: any(m.get("kind") == "unit" and m.get("space") == sid
                             and (d["catalog"].get(m.get("ctype")) or {}).get("power") == "france" for m in ms)
    handed = {}
    for sid in held:
        sp = d["spaces"][sid]
        handed[sid] = ("france" if french(sid) else "aragon") if cat_home(sp) else (sp.get("home") or "independent")
        _tm_set_control(ms, d, sid, handed[sid])

    gv["tm_markers"] = ms
    from .games.tm.events import leave_surrendered
    displaced = leave_surrendered(gv, turn, "catalonia", handed)
    if vp:
        tv = dict(gv.get("tm_vp") or {})
        store = dict(tv.get("store") or {})
        store["france"] = list(store.get("france") or []) + [
            {"type": "vp_barcelona_vp", "label": f"Barcelona (Catalan surrender, Turn {ended})", "vp": 1} for _ in range(vp)]
        tv["store"] = store
        gv["tm_vp"] = tv
    gv["catalans_surrender"] = True
    gv["catalans_surrender_turn"] = ended
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    # The Catalan Home card (Council of the Principality, France's) leaves the game
    hc = db.query(models.CastleCard).filter(models.CastleCard.game_type_code == "tm",
                                            models.CastleCard.card_natural_id == "TM-009").first()
    if hc is not None and hc.home_card_faction == "france":
        tm_force_card_to_removed(db, game, "TM-009", user_id, user_name, reason="catalans_surrender", compensate=False)
    _log(db, game.id, turn, user_id, user_name, "tm_catalan_surrender", {
        "turn": ended, "holder": holder, "units": len(gone),
        "handed": [[d["spaces"][sid].get("name", sid), (d["powers"].get(p) or {}).get("name", p)] for sid, p in handed.items()],
        "pairs": len(pairs), "threes": three_count, "vp": vp, **({"displaced": displaced} if displaced else {}),
    })
    return True


def _tm_save_gv(db: Session, game: models.CastleGame, gv: dict) -> None:
    ms = gv.get("tm_markers")
    if isinstance(ms, list) and gv.get("nasrids_surrender"):
        # 20.1: from the Nasrid surrender on "the special Spanish control markers are no longer used"
        from .games.tm.winter import clear_nasrid_home_seals
        ms = [dict(m) if isinstance(m, dict) and m.get("special") else m for m in ms]
        if clear_nasrid_home_seals(ms):
            gv = dict(gv, tm_markers=ms)
        ms = gv["tm_markers"]
    if isinstance(ms, list):
        # 17.1: "Players may exchange different denominations of counters at any
        # time": a stack of counters beyond the force pool is re-made with the others
        from .games.tm.spring import tidy_pool
        tidy = tidy_pool(ms)
        if tidy is not ms:
            gv = dict(gv, tm_markers=tidy)
        from .games.tm import djerba as _dj           # 21.8: the Djerba corsair follows the control of Tunis
        gv = _dj.sync(gv, game.current_turn or 1)
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    # The VP follow the state: the server works them out (castle/tm_vp.py).
    from .tm_vp import refresh as _tm_vp_refresh
    _tm_vp_refresh(db, game)


def _tm_unit_power(m: dict, d: Optional[dict] = None):
    """The power a unit marker serves: its counter's, or for a squadron on loan
    (9.2, the "lent_to" mark) the receiving power's."""
    if m.get("lent_to"):
        return m["lent_to"]
    return ((d or _tm_board_def())["catalog"].get(m.get("ctype")) or {}).get("power")


def _tm_power_of_marker(d: dict, m: dict):
    if m.get("kind") == "unit":
        return _tm_unit_power(m, d)
    if m.get("kind") == "leader":
        return (d["leaders"].get(m.get("id")) or {}).get("power")
    return None


def _tm_add_vp(gv: dict, player: str, items: list) -> None:
    tv = dict(gv.get("tm_vp") or {})
    store = dict(tv.get("store") or {})
    store[player] = list(store.get(player) or []) + items
    tv["store"] = store
    gv["tm_vp"] = tv


# ── TM 22.1: the Beltranejos faction (permanent surrender) ───────────────────
# In the Victory Determination Phase when it controls no key or strategic home
# space, and at once when the Treaty of Tordesillas event occurs.
def _tm_beltranejos_beaten(b: _TmBoard) -> bool:
    homes = [sid for sid, sp in b.spaces.items() if sp.get("home") == "beltranejos" and sp.get("type") in ("key", "strategic")]
    return bool(homes) and not any(b.controller(sid) == "beltranejos" for sid in homes)


def tm_tordesillas(db: Session, game: models.CastleGame, turn: int, ended: int,
                   user_id: Optional[int], user_name: str) -> bool:
    """TM-031 Treaty of Tordesillas (20.4), playable while the Peace of Alcaçovas is
    in force: the Beltranejos surrender (22.1), the treaty marked (a war between
    Spain and Portugal costs 6 CP, piracy between them by Nao 3 CP), the war at
    sea over, Portugal 2 VP. The settlement limits it sets (Portugal not in zones 7
    and 8, Spain not in 4 to 6) are kept in the flag for the founding of settlements."""
    gv = dict(game.game_variables or {})
    if not gv.get("peace_alcacovas"):
        _log(db, game.id, turn, user_id, user_name, "tm_event",
             {"nid": "TM-031", "note": "not playable: the Peace of Alcaçovas is not in force"})
        return False
    _tm_beltranejos_surrender(db, game, turn, ended, user_id, user_name, why="tordesillas")
    gv = dict(game.game_variables or {})
    gv["treaty_tordesillas"] = True
    ms = [m for m in (gv.get("tm_markers") or []) if isinstance(m, dict)]
    sea = [m for m in ms if m.get("type") == "war_at_sea"]
    gv["tm_markers"] = [m for m in ms if m not in sea]
    tv = (gv.get("tm_vp") or {}).get("store") or {}
    if not any(isinstance(x, dict) and x.get("type") == "vp_tordesillas" for x in tv.get("portugal") or []):
        _tm_add_vp(gv, "portugal", [{"type": "vp_tordesillas", "label": "Treaty of Tordesillas (2 VP)", "vp": 2}])
    _tm_save_gv(db, game, gv)
    _log(db, game.id, turn, user_id, user_name, "tm_event",
         {"nid": "TM-031", "vp_to": "portugal", "vp": 2,
          "note": "the Treaty of Tordesillas: war between Spain and Portugal now costs 6 CP, piracy between them 3 CP"
                  + ("; the war at sea is over" if sea else "")})
    return True


def tm_alcacovas_unmet(b: _TmBoard) -> Optional[str]:
    """TM-106: playable if Castile controls 1 or more Beltranejos home keys or 2
    or more Beltranejos strategic home spaces. None when it may be played."""
    homes = [(sid, sp.get("type")) for sid, sp in b.spaces.items() if "beltranejos" in (sp.get("home"), sp.get("home2"))]
    castile = ("castile", "spain")          # a plain Spanish control marker is Castile's here
    keys = sum(1 for sid, t in homes if t == "key" and b.controller(sid) in castile)
    strat = sum(1 for sid, t in homes if t == "strategic" and b.controller(sid) in castile)
    if keys >= 1 or strat >= 2:
        return None
    return f"Castile controls {keys} Beltranejos home key{'s' if keys != 1 else ''} and {strat} strategic home space{'s' if strat != 1 else ''} (1 key or 2 strategic needed)"


def _tm_beltranejos_surrender(db: Session, game: models.CastleGame, turn: int, ended: int,
                              user_id: Optional[int], user_name: str, why: str) -> bool:
    gv = dict(game.game_variables or {})
    # 22.1: those back with Resistance of the Beltranejos (TM-107, tui_key) surrender again at the Treaty of Tordesillas
    again = why == "tordesillas" and "tui_key" in gv
    if game.game_type_code != "tm" or (gv.get("beltranejos_surrender") and not again):
        return False
    d = _tm_board_def()
    info = {"turn": ended, "why": why, "units": 0, "leaders": [], "handed": []}
    if gv.get("tm_board") and isinstance(gv.get("tm_markers"), list):
        b = _TmBoard(game, turn)
        ms = [m for m in gv["tm_markers"] if isinstance(m, dict)]
        gone = [m for m in ms if _tm_power_of_marker(d, m) == "beltranejos"]
        info["units"] = sum(1 for m in gone if m.get("kind") == "unit")
        info["leaders"] = [(d["leaders"].get(m.get("id")) or {}).get("name", m.get("id")) for m in gone if m.get("kind") == "leader"]
        ms = [m for m in ms if m not in gone]
        handed = {}
        # their control markers: the space goes to its home power (Castile for a Beltranejo home space)
        for m in [m for m in ms if m.get("kind") == "control" and m.get("power") == "beltranejos"]:
            home = (d["spaces"].get(m.get("space")) or {}).get("home")
            handed[m["space"]] = "castile" if home in (None, "beltranejos") else home
        # their home spaces with no marker are now Castilian home spaces, held by Castile
        for sid, sp in d["spaces"].items():
            if sp.get("home") == "beltranejos" and sid not in handed and b.controller(sid) == "beltranejos":
                handed[sid] = "castile"
        for sid, pw in handed.items():
            _tm_set_control(ms, d, sid, pw)
        info["handed"] = [[(d["spaces"].get(sid) or {}).get("name", sid), (d["powers"].get(pw) or {}).get("name", pw)] for sid, pw in handed.items()]
        gv["tm_markers"] = ms
        from .games.tm.events import leave_surrendered
        info["displaced"] = leave_surrendered(gv, turn, "beltranejos", handed)
    gv.pop("tui_key", None)
    gv["beltranejos_surrender"] = True
    gv["beltranejos_surrender_turn"] = ended
    _tm_save_gv(db, game, gv)
    tm_force_card_to_removed(db, game, "TM-004", user_id, user_name, reason="beltranejos_surrender",
                             compensate=False, side_effects=False)
    _log(db, game.id, turn, user_id, user_name, "tm_beltranejos_surrender", info)
    return True


# ── TM 22.1: the Nasrid Kingdom ───────────────────────────────────────────────
# Automatic when the Nasrids hold none of their home keys (Spain holds all three,
# or anyone else does: a power with no home key has surrendered). With Granada
# and one other key Spanish it is Spain's choice: at the end of the turn the
# advance waits until Spain says yes or no (tm_nasrid_choice, for that turn).
# The Muslim player then moves up to four Nasrid land units (and Boabdil) to a
# North African home key and confirms (tm_nasrid_evacuation); the rest of the
# Nasrid units leave the game then.
_TM_NASRID_KEYS = ("granada", "almeria", "malaga")
_TM_NA_HOME_KEYS = ("fez", "marrakech", "tangier", "tlemcen")
_TM_NASRID_CARDS = [("TM-084", True), ("TM-100", True), ("TM-112", True), ("TM-025", True),
                    ("TM-110", True), ("TM-026", True), ("TM-001", False)]   # TM-026 El Zagal: a Muslim ruler card


def tm_na_home_keys(b: _TmBoard) -> list:
    """The friendly North African home keys the Nasrids may go to (22.1): Algiers too, once
    the Algiers Regency has made it a Berber home space (20.2)."""
    keys = _TM_NA_HOME_KEYS + (("algiers",) if (b.gv or {}).get("algiers_regency") else ())
    return [k for k in keys if b.in_play(k) and b.player_of(b.controller(k)) == "muslim"]


def tm_nasrid_optional(b: _TmBoard) -> bool:
    """Spain holds Granada and one other Nasrid key, and the Nasrids still hold one."""
    spanish = lambda k: b.player_of(b.controller(k)) == "spain"
    return spanish("granada") and (spanish("almeria") or spanish("malaga")) \
        and any(b.controller(k) == "nasrid" for k in _TM_NASRID_KEYS)


def tm_nasrid_choice_pending(game: models.CastleGame) -> bool:
    """The turn cannot end until Spain decides (22.1, optional surrender)."""
    gv = game.game_variables or {}
    if game.game_type_code != "tm" or gv.get("nasrids_surrender") \
            or not (gv.get("tm_board") and isinstance(gv.get("tm_markers"), list)):
        return False
    turn = game.current_turn or 1
    if (gv.get("tm_nasrid_choice") or {}).get("turn") == turn:
        return False
    return tm_nasrid_optional(_TmBoard(game, turn))


def _tm_nasrid_case(b: _TmBoard, gv: dict, ended: int) -> Optional[str]:
    held = [k for k in _TM_NASRID_KEYS if b.controller(k) == "nasrid"]
    if not held:
        return "keys"
    choice = gv.get("tm_nasrid_choice") or {}
    if choice.get("turn") == ended and choice.get("compel") and tm_nasrid_optional(b):
        return "declared"
    return None


TM_NASRID_DECLARED = "tm_nasrid_declared"        # the turn of a declared surrender whose uprising is being answered


def _tm_nasrid_surrender(db: Session, game: models.CastleGame, turn: int, ended: int,
                         user_id: Optional[int], user_name: str, case: str) -> bool:
    gv = dict(game.game_variables or {})
    if game.game_type_code != "tm" or gv.get("nasrids_surrender"):
        return False
    if case == "declared" and gv.get(TM_NASRID_DECLARED) is None:
        # 22.1: with a Nasrid key still held, the evacuation and the Morisco Uprising come first, on the
        # map as the war left it; then the Alhambra and the hand-over (here again, tm_nasrid_uprising_over)
        gv[TM_NASRID_DECLARED] = ended
        b = _TmBoard(game, turn)
        gv["tm_nasrid_evacuation"] = {"turn": ended, "morisco_keys": [k for k in ("malaga", "almeria") if b.controller(k) == "nasrid"],
                                      "form": True}
        _tm_save_gv(db, game, gv)
        _log(db, game.id, turn, user_id, user_name, "tm_nasrid_surrender_declared", {"value": True})
        return True
    gv.pop(TM_NASRID_DECLARED, None)
    d = _tm_board_def()
    info, genoa = {"turn": ended, "case": case}, None
    if gv.get("tm_board") and isinstance(gv.get("tm_markers"), list):
        b = _TmBoard(game, turn)
        ms = [m for m in gv["tm_markers"] if isinstance(m, dict)]
        _tm_add_vp(gv, "spain", [{"type": "vp_reconquista", "label": f"Reconquest (Nasrid surrender, Turn {ended})", "vp": 1}])
        # the Alhambra: 1 VP per three Castilian or Aragonese home spaces "with Nasrid control markers" (22.3)
        n = sum(2 if sid in ("zahara", "gibraltar") else 1 for sid, sp in d["spaces"].items()
                if ({sp.get("home"), sp.get("home2")} & {"castile", "aragon"}) and b.controller(sid) == "nasrid")
        info["alhambra_spaces"], info["alhambra_vp"] = n, n // 3
        if n // 3:
            _tm_add_vp(gv, "muslim", [{"type": "vp_alhambra", "label": f"Alhambra (Nasrid surrender, Turn {ended})", "vp": 1} for _ in range(n // 3)])
        morisco_here = {m.get("space") for m in ms if (m.get("kind") == "piece" and m.get("type") == "moriscos_up")
                        or (m.get("kind") == "unit" and _tm_power_of_marker(d, m) == "morisco" and _tm_face(m) != "M")}
        # Spain's choice with a Nasrid key still standing: Morisco regulars go there
        # (22.1, at least one in that key), so it stays Nasrid
        if case == "declared":
            morisco_here |= {k for k in ("malaga", "almeria") if b.controller(k) == "nasrid"}
        to_spain, to_na, handed = [], [], {}
        genoa_ally = ((gv.get("tm_minors") or {}).get("genoa") or {}).get("control") == "nasrid"
        for sid, sp in d["spaces"].items():
            if b.controller(sid) != "nasrid" or genoa_ally and sp.get("home") == "genoa":
                continue                          # 21.4: Genoa, deactivated below, takes its home spaces back
            if {sp.get("home"), sp.get("home2")} & {"castile", "aragon", "nasrid"}:
                if sid not in morisco_here:
                    _tm_set_control(ms, d, sid, "castile", reconquista=False)   # 22.1: normal Spanish markers
                    to_spain.append(sp.get("name", sid))
                    handed[sid] = "castile"
            else:
                _tm_set_control(ms, d, sid, "north_africa")
                to_na.append(sp.get("name", sid))
                handed[sid] = "north_africa"
        info["to_spain"], info["to_north_africa"] = to_spain, to_na
        gone = [m for m in ms if m.get("kind") == "leader" and _tm_power_of_marker(d, m) == "nasrid" and m.get("id") != "boabdil"]
        info["leaders"] = [(d["leaders"].get(m.get("id")) or {}).get("name", m.get("id")) for m in gone]
        ms = [m for m in ms if m not in gone]
        gv["tm_markers"] = ms
        from .games.tm.events import leave_surrendered
        info["displaced"] = leave_surrendered(gv, turn, "nasrid", handed)
        # Genoa, if allied to the Nasrids: deactivated, all of 21.4 (the Muslim's influence marker
        # there leaves the table from now on: minors.out_of_table)
        if genoa_ally:
            from .games.tm.minors import deactivate as _deactivate
            genoa = _deactivate(gv, "genoa", turn)
            info["genoa"] = True
        if case != "declared":
            gv["tm_nasrid_evacuation"] = {"turn": ended, "morisco_keys": [], "form": True}   # asked after the next deal (events.surrender_due)
    gv["nasrids_surrender"] = True
    gv["nasrids_surrender_turn"] = ended
    _tm_save_gv(db, game, gv)
    for natural_id, comp in _TM_NASRID_CARDS:
        tm_force_card_to_removed(db, game, natural_id, user_id, user_name, reason="nasrids_surrender",
                                 compensate=comp, side_effects=False)
    _log(db, game.id, turn, user_id, user_name, "tm_nasrid_surrender", info)
    if genoa and (genoa.get("displaced") or genoa.get("returned")):
        _log(db, game.id, turn, user_id, user_name, "tm_event",
             {"nid": "TM-001/surrender", "name": "The Nasrid Kingdom surrenders", "player": "muslim", "deactivated": [genoa]})
    _apply_ruler_succession(db, game, turn, user_id, user_name, faction="muslim",
                            new_ruler="sultans_of_fez", reason="nasrids_surrender")
    return True


def tm_nasrid_uprising_over(db: Session, game: models.CastleGame, user_id: Optional[int], user_name: str) -> bool:
    """The rest of a declared surrender (22.1), once the Muslim has answered its forms."""
    ended = (game.game_variables or {}).get(TM_NASRID_DECLARED)
    return ended is not None and _tm_nasrid_surrender(db, game, ended, ended, user_id, user_name, "declared")


def tm_nasrid_evacuation_done(db: Session, game: models.CastleGame, key: str,
                              user_id: Optional[int], user_name: str) -> dict:
    """The Muslim player has moved up to four Nasrid regulars or cavalry to one friendly
    North African home key: every other Nasrid unit leaves the game; Boabdil goes to
    that key unless he is a captive. (With no friendly key, nobody has where to go.)"""
    gv = dict(game.game_variables or {})
    ev = gv.get("tm_nasrid_evacuation")
    if not ev:
        raise ValueError("No Nasrid evacuation is pending")
    from .games.tm import events as _tev
    if _tev.surrender_hold(gv):
        raise ValueError("Answer the form of the Nasrid surrender on the map (22.1)")
    keys = tm_na_home_keys(_TmBoard(game, game.current_turn or 1))
    if key not in (keys or _TM_NA_HOME_KEYS):
        raise ValueError("Choose a friendly North African home key (22.1)")
    d = _tm_board_def()
    ms = [m for m in (gv.get("tm_markers") or []) if isinstance(m, dict)]
    nas = lambda m: m.get("kind") == "unit" and _tm_power_of_marker(d, m) == "nasrid"
    unit = lambda m: (d["catalog"].get(m.get("ctype")) or {}).get("unit")
    may = lambda m: unit(m) == "cav" or unit(m) == "inf" and _tm_face(m) != "M"        # 22.1: regulars or cavalry
    kept = [m for m in ms if keys and nas(m) and may(m) and m.get("space") == key]
    strength = sum(int(m.get("v") or 0) for m in kept)
    if strength > 4:
        raise ValueError(f"{strength} Nasrid regulars and cavalry stand in that key: four at most may go there (22.1)")
    removed = [m for m in ms if nas(m) and m not in kept]
    ms = [m for m in ms if m not in removed]
    boab = next((m for m in ms if m.get("kind") == "leader" and m.get("id") == "boabdil"), None)
    if not keys:
        moved = False
    elif boab is None:
        ms.append({"kind": "leader", "space": key, "id": "boabdil"})
        moved = True
    elif not str(boab.get("space") or "").startswith("dungeon.") and boab.get("space") != key:
        boab["space"] = key
        moved = True
    else:
        moved = False
    gv["tm_markers"] = ms
    gv.pop("tm_nasrid_evacuation", None)
    _tm_save_gv(db, game, gv)
    turn = game.current_turn or 1
    _log(db, game.id, turn, user_id, user_name, "tm_nasrid_evacuation_done", {
        "key": (d["spaces"].get(key) or {}).get("name", key), "kept": strength,
        "removed": sum(int(m.get("v") or 0) for m in removed), "boabdil": moved,
    })
    return {"kept": strength, "removed": len(removed)}


# ── TM 22.1: who stands surrendered right now ─────────────────────────────────
# Computed from the map every time it is saved (and at the turn's end), kept in
# game_variables.tm_power_status, and every change goes to the journal once:
#   no_home_keys  a major power holding none of its home keys counts as
#                 surrendered: it may not build units until it regains one;
#   temporary     the Beltranejos hold none of their home keys (Portugal holding
#                 one counts while there is no Peace of Alcaçovas);
#   optional      Spain holds Granada and one other Nasrid key: it chooses at
#                 the end of the turn whether the Nasrids surrender;
#   pending       the surrender that the coming Victory Phase will apply
#                 (Catalonia without Barcelona, the Nasrids without their keys,
#                 the Beltranejos without key or strategic home spaces).
_TM_SURRENDER_FLAG = {"catalonia": "catalans_surrender", "nasrid": "nasrids_surrender", "beltranejos": "beltranejos_surrender"}


def tm_power_statuses(b: _TmBoard, gv: dict) -> dict:
    out: dict = {}

    def home_keys(pw):
        return b.home_keys(pw, held=False)

    for pw in ("castile", "aragon", "portugal", "north_africa"):
        keys = home_keys(pw)
        if keys and not any(b.controller(k) == pw for k in keys):
            out[pw] = ["no_home_keys"]
    if not gv.get("beltranejos_surrender"):
        from .games.tm.diplomacy import alcacovas_signed
        ok = {"beltranejos"} | (set() if alcacovas_signed(gv) else {"portugal"})
        keys = home_keys("beltranejos")
        codes = []
        if keys and not any(b.controller(k) in ok for k in keys):
            codes.append("temporary")
        if _tm_beltranejos_beaten(b):
            codes.append("pending")
        if codes:
            out["beltranejos"] = codes
    if not gv.get("catalans_surrender"):
        holder = b.controller("barcelona")
        if holder != "catalonia" and b.player_of(holder):
            out["catalonia"] = ["pending"]
    if not gv.get("nasrids_surrender") and not any(b.controller(k) == "nasrid" for k in _TM_NASRID_KEYS):
        out["nasrid"] = ["pending"]
    elif not gv.get("nasrids_surrender") and tm_nasrid_optional(b):
        out["nasrid"] = ["optional"]   # Spain chooses at the end of the turn
    return out


# ── TM treaties and Gibraltar, read from the map ────────────────────────────
# Wars are the "Allied / At war" counters turned to their war side in the
# Diplomatic Status Display (dip.<power>.<power>).
#   · Gibraltar (20.1): Boabdil's Admin Rating is 1 while the Nasrids hold it
#     (tm_gibraltar_nasrid); the Muslim player taking it before Muley Hacén
#     Seizes Zahara gets permanent benefits (gibraltar_before_zahara: the 2 VP
#     marker now, the +1 Card marker, +1 on Terra Incognita in zones 1, 2, 3, A
#     and B, a fifth settlement);
#   · Spain and the Nasrids at war before TM-022 is played: the card leaves the
#     game (muley_hacen_zahara), as the old toggle did;
#   · Peace of Alcaçovas: Portugal and Spain at war again breaks it (TM-031
#     Treaty of Tordesillas leaves the game), as the old "off" toggle did.
def _tm_at_war(ms: list, a: str, b: str) -> bool:
    return any(m.get("kind") == "piece" and m.get("type") == "allied" and m.get("face") == "back"
               and m.get("space") in (f"dip.{a}.{b}", f"dip.{b}.{a}") for m in ms)


def tm_watch_treaties(db: Session, game: models.CastleGame, user_id: Optional[int], user_name: str) -> None:
    gv = dict(game.game_variables or {})
    if game.game_type_code != "tm" or not (gv.get("tm_board") and isinstance(gv.get("tm_markers"), list)):
        return
    b = _TmBoard(game, game.current_turn or 1)
    ms = [m for m in gv["tm_markers"] if isinstance(m, dict)]
    turn = game.current_turn or 1
    changed = False
    holder = b.controller("gibraltar")
    if bool(gv.get("tm_gibraltar_nasrid")) != (holder == "nasrid"):
        gv["tm_gibraltar_nasrid"] = holder == "nasrid"
        changed = True
    if not gv.get("muley_hacen_zahara") and not gv.get("gibraltar_before_zahara") \
            and not gv.get("gibraltar_controlled_by_nasrids") and b.player_of(holder) == "muslim":
        gv["gibraltar_before_zahara"] = True
        _tm_add_vp(gv, "muslim", [{"type": "vp_gibraltar", "label": "Gibraltar before Muley Hacén Seizes Zahara", "vp": 2}])
        changed = True
        _log(db, game.id, turn, user_id, user_name, "tm_gibraltar_before_zahara", {"holder": holder})
    if not gv.get("tm_fifth_settlement") and b.player_of(b.controller("ceuta")) == "muslim":
        gv["tm_fifth_settlement"] = True             # 20.2: a counter kept even if Ceuta is lost later (founding.py)
        changed = True
    if changed:
        _tm_save_gv(db, game, gv)
    if not gv.get("muley_hacen_zahara") and _tm_at_war(ms, "spain", "nasrid"):
        _log(db, game.id, turn, user_id, user_name, "tm_war_before_zahara", {})
        tm_activate_toggle(db, game, "muley_hacen_zahara", "TM-022", user_id, user_name)
        if gv.get("tm_rome_muslim_turn") is not None:    # 9.4: Rome in Muslim hands plays the card: its event too
            from .games.tm import events as _tev
            from .games.tm.events_db import EventPort as _EvPort
            _tev.forced(_EvPort(db, game, user_id, user_name), "TM-022", "Muley Hacén Seizes Zahara")
    gv = dict(game.game_variables or {})
    if gv.get("peace_alcacovas") and _tm_at_war(ms, "portugal", "spain"):
        gv["peace_alcacovas"] = False
        gv["peace_alcacovas_locked"] = True
        _tm_save_gv(db, game, gv)
        _log(db, game.id, turn, user_id, user_name, "tm_alcacovas_broken", {})
        tm_force_card_to_removed(db, game, "TM-031", user_id, user_name, reason="peace_alcacovas_broken")


def _tm_marriage_phase(db: Session, game: models.CastleGame, turn: int,
                       user_id: Optional[int], user_name: str) -> None:
    """Phase 6, the Marriage Resolution Phase (from Turn 3, 19): every promoted marriage
    not rolled yet this turn is rolled, France isolated is checked (19.2) and the Death
    Table rolled (19.3), each once, by the server. The buttons stay for the weddings (and, for
    the moderator, the Death Table: a player may not know the deaths before the weddings)."""
    gv = game.game_variables or {}
    if game.game_type_code != "tm" or turn < 3 or gv.get("tm_marriage_phase_turn") == turn:
        return
    from .games.tm import weddings as _wed
    rng = rng_for(db, game)
    from .undo_steps import live_lines             # a wedding undone is rolled again
    rolled = {(r.action_data or {}).get("bride") for r in live_lines(db, game.id, ("tm_wedding",), turn)
              if (r.action_data or {}).get("action") == "wedding"}
    gv = dict(gv)
    # the peace marries Isabella and Afonso at once: here, one signed on Turn 2 while CASTLE did not
    steps = [("alcacovas", None)] + [("wedding", b) for b in _wed.BRIDES if b not in rolled] + [("isolated", None), ("death", None)]
    for action, bride in steps:
        if _wed.problem(gv, action, bride, turn):
            continue
        w = _wed.wed_state(gv)
        why = (f"TM 19 royal wedding: {_wed.royal_name(bride)}" if action == "wedding"
               else f"TM 19 Death Table, Turn {turn}: " + ", ".join(_wed.royal_name(k) for k in _wed.at_risk(w, turn)))
        gv, res = _wed.apply(gv, action, bride, turn, lambda n, why=why: rng.dice(n, why=why))
        _log(db, game.id, turn, user_id, user_name, "tm_wedding", dict(res, auto=True))
    gv["tm_marriage_phase_turn"] = turn
    _tm_save_gv(db, game, gv)


def tm_watch_map(db: Session, game: models.CastleGame, user_id: Optional[int] = None, user_name: str = "CASTLE") -> None:
    """After every write (castle/derived.py), not only after a map save: who holds
    Rome (21.7 games/tm/rome.py), the powers' home keys (22.1), the treaties read
    from the map, and an automatic military victory (22.2)."""
    gv = game.game_variables or {}
    if game.game_type_code != "tm" or game.status != "active" or not (gv.get("tm_board") and isinstance(gv.get("tm_markers"), list)):
        return
    from .games.tm import rome as _rome
    from .games.tm import alcacovas as _alc
    turn = game.current_turn or 1
    new, logs = _rome.watch(dict(gv), turn)
    exp = _alc.expire(new, turn)
    if exp is not None:
        new = exp
        logs = list(logs) + [("tm_war_at_sea_over", {"turn": turn})]
    if logs:
        game.game_variables = new
        from sqlalchemy.orm.attributes import flag_modified
        flag_modified(game, "game_variables")
        db.flush()
        for kind, data in logs:
            _log(db, game.id, turn, user_id, user_name, kind, data)
    tm_watch_power_status(db, game, user_id, user_name)
    tm_watch_treaties(db, game, user_id, user_name)
    tm_watch_autowin(db, game, user_id, user_name)
    if (game.game_variables or {}).get("tm_event_queue"):      # the choices of 21.2 and 9.4, and Rome's checks (21.7)
        from .games.tm import events as _tev
        from .games.tm.events_db import EventPort as _EvPort
        _tev.pump(_EvPort(db, game, user_id, user_name))


def tm_peace_signed_cleanup(db: Session, game: models.CastleGame,
                            user_id: Optional[int] = None, user_name: str = "CASTLE") -> None:
    """The Peace of Alcaçovas signed (by the card or by agreement): its immediate
    effects (games/tm/alcacovas.py), then Spain's card of war reparations."""
    gv = dict(game.game_variables or {})
    if not (gv.get("tm_board") and isinstance(gv.get("tm_markers"), list)) or gv.get("alcacovas_turn") is not None:
        return
    from .games.tm import alcacovas as _alc
    turn = game.current_turn or 1
    gv, rep = _alc.sign(gv, turn)
    ends = rep.pop("sieges", [])
    _tm_save_gv(db, game, gv)
    _log(db, game.id, turn, user_id, user_name, "tm_alcacovas_signed", rep)
    for ev in ends:
        _log(db, game.id, turn, user_id, user_name, "tm_siege_end", ev)
    from .games.tm import events as _tev
    from .games.tm.events_db import EventPort as _EvPort
    _tev.alcacovas_reparation(_EvPort(db, game, user_id, user_name))


def tm_watch_power_status(db: Session, game: models.CastleGame,
                          user_id: Optional[int], user_name: str) -> None:
    gv = dict(game.game_variables or {})
    if game.game_type_code != "tm" or not (gv.get("tm_board") and isinstance(gv.get("tm_markers"), list)):
        return
    new = tm_power_statuses(_TmBoard(game, game.current_turn or 1), gv)
    old = gv.get("tm_power_status") or {}
    if new == old:
        return
    turn = game.current_turn or 1
    for pw in sorted(set(old) | set(new)):
        before, after = set(old.get(pw) or []), set(new.get(pw) or [])
        for code in sorted(after - before):
            _log(db, game.id, turn, user_id, user_name, "tm_power_status", {"power": pw, "code": code, "on": True})
        for code in sorted(before - after):
            if gv.get(_TM_SURRENDER_FLAG.get(pw, "")):
                continue   # the surrender itself has its own journal entry
            _log(db, game.id, turn, user_id, user_name, "tm_power_status", {"power": pw, "code": code, "on": False})
    gv["tm_power_status"] = new
    _tm_save_gv(db, game, gv)


# ── TM-025 Boabdil, Emir of Granada ─────────────────────────────────────────
# "If El Zagal is the Muslim Ruler and the Loja and Malaga spaces or the Granada
# space are controlled by the Spanish player, place this card as the ruler on
# the Muslim Player Card. Recheck conditions for play each Winter from Turn 5 on
# until it is played." The map answers it: nobody is asked any more.
def tm_boabdil_check(game: models.CastleGame, turn: int) -> dict:
    b = _TmBoard(game, turn)
    held = {k: b.player_of(b.controller(k)) == "spain" for k in ("loja", "malaga", "granada")}
    ruler = _current_ruler_key(game, "muslim")
    met = ruler == "el_zagal" and ((held["loja"] and held["malaga"]) or held["granada"])
    return {"met": bool(met), "ruler": ruler, "held": held}


def tm_boabdil_winter(db: Session, game: models.CastleGame, turn: int,
                      user_id: Optional[int], user_name: str) -> bool:
    """The winter recheck (Turns 5-7): crown Boabdil if the conditions hold,
    else leave the card for next winter. Returns whether he was crowned."""
    chk = tm_boabdil_check(game, turn)
    _log(db, game.id, turn, user_id, user_name, "tm_boabdil_check", dict(chk, turn=turn, via="winter"))
    gv = dict(game.game_variables or {})
    if chk["met"]:
        tm_force_card_to_removed(db, game, TM_BOABDIL_CARD, user_id, user_name,
                                 reason="boabdil_triggered", compensate=True, side_effects=False)
        _apply_ruler_succession(db, game, turn, user_id, user_name, faction="muslim", new_ruler="boabdil",
                                reason="boabdil_triggered", source_card=TM_BOABDIL_CARD)
        gv = dict(game.game_variables or {})
    gv["boabdil_last_decided_turn"] = turn
    gv["boabdil_last_decision"] = "yes" if chk["met"] else "no"
    _tm_save_gv(db, game, gv)
    return chk["met"]


# ── TM 22.3 / 22.4: the Victory Determination Phase ─────────────────────────
# Run when the turn closes, before anything of the new turn. VP: each player's
# current_vp is what the server works out from the map and the VP markers
# (castle/tm_vp.py), including what it awards itself in this phase. The record of every turn's VP
# (tm_vp_record) breaks ties. A moderator can revert a declared victory
# (tm_victory_overruled), and it is then not declared again for that turn (the
# last turn's is worked out again when the turn is closed: 22.4 always names a winner).
_TM_PLAYERS = ("muslim", "portugal", "spain", "france")
_TM_MAIN_POWER = {"muslim": "north_africa", "portugal": "portugal", "spain": "spain", "france": "france"}
_TM_MAIN_HOME_KEYS = {"muslim": ("marrakech", "fez", "tangier", "tlemcen", "algiers"),
                      "portugal": ("ceuta", "coimbra", "oporto", "lisbon"),
                      "france": ("bordeaux", "orleans", "lyon", "marseille"), "spain": ()}
_TM_SQUARE_BOXES = {"muslim": 7, "spain": 15, "france": 8, "portugal": 7}   # the last box is Autowin


def _tm_server_vp(gv: dict) -> dict:
    """The VP the server itself awards or tracks: the markers on the cards and Nasrid Resistance."""
    store = ((gv.get("tm_vp") or {}).get("store") or {})
    out = {p: sum(int(x.get("vp") or 0) for x in (store.get(p) or []) if isinstance(x, dict)) for p in _TM_PLAYERS}
    out["spain"] -= len(gv.get("tm_nasrid_resistance") or [])
    return out


_tm_tiebreak = _tm_victory_rules.tiebreak

_tm_check_victory = _tm_victory_rules.check_victory

def tm_autowin_players(game: models.CastleGame) -> list:
    """22.2: the players who hold every key they need: all their square control
    markers on the map and, but for Spain, every home key of their main power;
    none of those keys with Unrest or Plague."""
    gv = game.game_variables or {}
    if not (gv.get("tm_board") and isinstance(gv.get("tm_markers"), list)):
        return []
    b = _TmBoard(game, game.current_turn or 1)
    blocked = {m.get("space") for m in b.markers if m.get("kind") == "status" and m.get("type") in ("unrest", "plague")}
    out = []
    for pl in _TM_PLAYERS:
        homes = _TM_MAIN_HOME_KEYS[pl]
        # 20.2: Algiers is a Berber home key once the Algiers Regency is played, whoever holds it
        req = [k for k in homes if b.in_play(k) and (k != "algiers" or gv.get("algiers_regency"))]
        if any(b.controller(k) != _TM_MAIN_POWER[pl] or k in blocked for k in req):
            continue
        beyond = sum(1 for sid, sp in b.spaces.items() if sp.get("type") == "key" and b.in_play(sid)
                     and sid not in homes and sid not in blocked and b.player_of(b.controller(sid)) == pl)
        if pl == "portugal" and tm_tui_key(gv) and "tui" not in blocked:
            beyond += 1          # 20.4, TM-107: Tui is a key with a square marker while they hold it (the owner, 27 Dec 2026)
        if beyond >= _TM_SQUARE_BOXES[pl]:
            out.append(pl)
    return out


def _tm_declare_victory(db: Session, game: models.CastleGame, turn: int, user_id: Optional[int], user_name: str,
                        victory: dict, standings: dict) -> dict:
    gv = dict(game.game_variables or {})
    victory = dict(victory, turn=turn, standings=standings)
    gv["tm_victory"] = victory
    _tm_save_gv(db, game, gv)
    _log(db, game.id, turn, user_id, user_name, "tm_victory", victory)
    return victory


_tm_overruled = _tm_victory_rules.overruled

def tm_watch_autowin(db: Session, game: models.CastleGame, user_id: Optional[int], user_name: str) -> Optional[dict]:
    """On every map save: an automatic military victory ends the game at once."""
    gv = game.game_variables or {}
    if game.game_type_code != "tm" or game.status != "active" or gv.get("tm_victory"):
        return None
    turn = game.current_turn or 1
    winners = [pl for pl in tm_autowin_players(game) if not _tm_overruled(gv, "automatic", turn, pl)]
    if not winners:
        return None
    from .tm_vp import totals as _vp_totals
    now = _vp_totals(gv, turn)               # with the capture that wins: current_vp is not refreshed yet
    vp = {p.faction: int(now.get(p.faction, p.current_vp) or 0) for p in game.players if p.faction in _TM_PLAYERS}
    if len(winners) > 1:   # two at once: the one with the most VP
        best = max(vp.get(w, 0) for w in winners)
        winners = [w for w in winners if vp.get(w, 0) == best]
    victory = _tm_declare_victory(db, game, turn, user_id, user_name, {"type": "automatic", "winners": winners}, vp)
    from . import game_end
    game_end.finish(db, game, turn, user_id, user_name, None, why="tm_automatic_victory")
    return victory


_TM_ITALY = _tm_victory_rules.ITALY


def _tm_last_benefits(db: Session, game: models.CastleGame, ended: int, user_id: Optional[int], user_name: str) -> None:
    """7, 9.3: in the last turn's Victory Phase a roll for the extra benefit of each leader still
    captive, for a resource that may give VP ("Unrest is not placed in this case"); once."""
    gv = dict(game.game_variables or {})
    if gv.get("tm_last_benefits") is not None:
        return
    from .games.tm import diplomacy as _dip
    from .games.tm.deals import no_roll as _no_roll
    from .games.tm.diplomacy_db import DbPort as _DipPort
    waived = _no_roll(gv, ended)
    caps = [c for c in _dip.captives(gv) if c["id"] not in waived]
    gv["tm_last_benefits"] = [c["id"] for c in caps]
    _tm_save_gv(db, game, gv)
    port = _DipPort(db, game)
    for c in caps:
        if port.has_player(c["captor"]):
            _dip.last_benefit(port, c, user_id, user_name)


def _tm_victory_phase(db: Session, game: models.CastleGame, ended: int,
                      user_id: Optional[int], user_name: str) -> Optional[dict]:
    gv0 = dict(game.game_variables or {})
    if gv0.get("tm_victory"):
        return None
    map_on = bool(gv0.get("tm_board")) and isinstance(gv0.get("tm_markers"), list)
    # 22.1 surrenders: Catalonia, the Beltranejos, the Nasrid Kingdom
    _tm_catalan_surrender(db, game, ended, ended, user_id, user_name)
    if map_on:
        if _tm_beltranejos_beaten(_TmBoard(game, ended)):
            _tm_beltranejos_surrender(db, game, ended, ended, user_id, user_name, why="victory_phase")
        from .games.tm import events as _tev
        if _tev.surrender_hold(game.game_variables or {}):
            return None
        tm_nasrid_uprising_over(db, game, user_id, user_name)            # its forms skipped, done by hand
        case = _tm_nasrid_case(_TmBoard(game, ended), game.game_variables or {}, ended)
        if case and _tm_nasrid_surrender(db, game, ended, ended, user_id, user_name, case) and case == "declared":
            # 22.1: a Nasrid key still held brings a Morisco Uprising "immediately", before the
            # VP are recorded and the winner looked for (22.4): the turn waits for the Muslim's form
            from .games.tm.events_db import EventPort as _EvPort
            _tev.surrender_due(_EvPort(db, game, user_id, user_name))
            if _tev.surrender_hold(game.game_variables or {}):
                return None
    gv = dict(game.game_variables or {})
    # 22.3 Nasrid Resistance: Spain −1 VP each Victory Phase from Turn 5 while they hold out
    nres = _tm_victory_rules.nasrid_resistance(gv, ended)
    if nres is not None:
        gv["tm_nasrid_resistance"] = nres
        _tm_save_gv(db, game, gv)
        _log(db, game.id, ended, user_id, user_name, "tm_nasrid_resistance", {"turn": ended})
    # 22.3 France: 1 VP each turn the Principality of Catalonia holds Barcelona
    gv = dict(game.game_variables or {})
    from .games.tm.engagement import unrest_spaces as _unrest       # 12.4: a space in unrest does not count
    if map_on and not gv.get("catalans_surrender") and _TmBoard(game, ended).controller("barcelona") == "catalonia" \
            and "barcelona" not in _unrest(gv, ["catalonia"]):
        done = _tm_victory_rules.barcelona_turns(gv, ended)
        if done is not None:
            gv["tm_barcelona_vp_turns"] = done
            _tm_add_vp(gv, "france", [{"type": "vp_barcelona_vp", "label": f"Barcelona held by Catalonia (Turn {ended})", "vp": 1}])
            _tm_save_gv(db, game, gv)
            _log(db, game.id, ended, user_id, user_name, "tm_barcelona_vp", {"turn": ended})
    # 22.3 Lord of Italy (France, each Victory Phase): of Naples, Rome, Ravenna,
    # Milan, Genoa, Venice, Florence and Otranto, 5 held give 1 VP, 6 or 7 give
    # 2, all 8 give 3 the first time and 2 afterwards
    gv = dict(game.game_variables or {})
    if map_on:
        bi = _TmBoard(game, ended)
        unrest = _unrest(gv, ["france"])
        held = [s for s in _TM_ITALY if bi.player_of(bi.controller(s)) == "france" and s not in unrest]
        done = {str(k): v for k, v in (gv.get("tm_italy_vp") or {}).items()}
        if len(held) >= 5 and str(ended) not in done:
            n = len(held)
            vp = _tm_victory_rules.lord_of_italy(n, done)
            done[str(ended)] = {"held": n, "vp": vp}
            gv["tm_italy_vp"] = done
            _tm_add_vp(gv, "france", [{"type": "vp_italy_master", "label": f"Lord of Italy, Turn {ended} ({n} of 8)", "vp": vp}])
            _tm_save_gv(db, game, gv)
            _log(db, game.id, ended, user_id, user_name, "tm_lord_of_italy", {
                "turn": ended, "held": n, "vp": vp,
                "spaces": [(_tm_board_def()["spaces"].get(s) or {}).get("name", s) for s in held]})
    if ended >= (game.max_turns or 7):
        _tm_last_benefits(db, game, ended, user_id, user_name)
    # The record: each player's VP as the turn closes, worked out from the map
    from .tm_vp import refresh as _tm_vp_refresh
    _tm_vp_refresh(db, game, user_id, user_name, turn=ended)
    gv = dict(game.game_variables or {})
    standings = {p.faction: p.current_vp for p in game.players if p.faction in _TM_PLAYERS}
    record = dict(gv.get("tm_vp_record") or {})
    record[str(ended)] = standings
    gv["tm_vp_record"] = record
    _tm_save_gv(db, game, gv)
    # 22.4: is there a winner?
    if _tm_overruled(gv, "phase", ended) and ended < (game.max_turns or 7):
        return None                      # the last turn has a winner always, with the VP as corrected (22.4)
    victory = _tm_check_victory(record, ended, game.max_turns or 7)
    if not victory:
        return None
    return _tm_declare_victory(db, game, ended, user_id, user_name, victory, standings)


TM_END_FINAL = "The end of this game is confirmed: it is final, and the game is never reopened"


def tm_revert_victory(db: Session, game: models.CastleGame, user_id: Optional[int], user_name: str) -> dict:
    """A moderator undoes a declared victory (a mistake on the map, a wrong VP
    count): the game is active again and that victory is not declared again for
    that turn (for that player, if it was automatic). Only before the end is confirmed
    (the owner, 27 Dec 2026): once the game is over, everybody has seen every hand."""
    if game.status == "completed":
        raise ValueError(TM_END_FINAL)
    gv = dict(game.game_variables or {})
    v = gv.get("tm_victory")
    if not v:
        raise ValueError("No victory has been declared")
    over = list(gv.get("tm_victory_overruled") or [])
    over.append({"type": "automatic" if v.get("type") == "automatic" else "phase", "turn": v.get("turn"),
                 "player": (v.get("winners") or [None])[0] if v.get("type") == "automatic" else None})
    gv["tm_victory_overruled"] = over
    gv.pop("tm_victory", None)
    from .game_end import PENDING
    gv.pop(PENDING, None)            # an end still waiting for the moderator goes too
    _tm_save_gv(db, game, gv)
    _log(db, game.id, game.current_turn or 1, user_id, user_name, "tm_victory_reverted", v)
    return v


# ── TM 18: the Winter Phase upkeep (run before the Victory Phase) ───────────
#   18.2 Military Orders: Spain rolls a die for each of Badis, Melilla, Oran,
#        Bejaia and Algiers it controls with a Military Order unit there; each
#        5 or 6 takes one off the Muslim corsair piracy track;
#   18.4 the Loaned markers come off the naval units;
#   18.5 plague: a die for each land or naval unit in a space with Plague (a 1
#        kills one, the owner's choice) and one for each leader there (a 1: ill,
#        on the Turn Track until two turns later); then the Plague markers go;
#   20.1 Morisco effects: a Morisco regular in a Nasrid non-key home space under
#        a Nasrid marker restores it (marker off) and brings two militia; each
#        Morisco Uprising marker rolls, 4-6 it goes (with the Nasrid marker) and
#        the space is Nasrid home again with one militia;
#   18.9 the piracy markers go; 18.10 the −1/−2 Admin markers go.
# Where the rules leave a choice to the player (which unit dies, which militia
# counter) the journal says what is due.
_TM_ORDER_SPACES = ("badis", "melilla", "oran", "bejaia", "algiers")


def _tm_winter_upkeep(db: Session, game: models.CastleGame, turn: int,
                      user_id: Optional[int], user_name: str) -> None:
    gv = dict(game.game_variables or {})
    if not (gv.get("tm_board") and isinstance(gv.get("tm_markers"), list)) or gv.get("tm_winter_done_turn") == turn:
        return   # once per turn (a reverted victory re-runs the advance)
    gv["tm_winter_done_turn"] = turn
    # the units go home: the sieges end, but on the Canary Islands map (21.8)
    from .games.tm import sieges as _tm_sieges
    stood = _tm_sieges.sieges(gv)
    gv, ended = _tm_sieges.winter(gv)
    _tm_save_gv(db, game, gv)
    if ended:
        _log(db, game.id, turn, user_id, user_name, "tm_sieges_winter", {"ended": ended})
    gv = dict(gv)
    # the decisions and the dice, in their order: castle/games/tm/winter.py (PR 10)
    from .games.tm import winter as _tmw
    info, ms = _tmw.upkeep(gv, turn, lambda n: rng_for(db, game).dice(n, why="TM 18 Winter upkeep"), sieges=stood)
    if len(info) > 1:
        gv["tm_markers"] = ms
        _tm_save_gv(db, game, gv)
        _tm_morisco_caravan(db, game, turn, info, user_id, user_name)
        _log(db, game.id, turn, user_id, user_name, "tm_winter_upkeep", info)


def _tm_morisco_caravan(db: Session, game: models.CastleGame, turn: int, info: dict,
                        user_id: Optional[int], user_name: str) -> None:
    """20.1: Moriscos on the map after the surrender, a caravan resource for the Muslim."""
    muslim = next((p for p in game.players if p.faction == "muslim"), None) if info.get("caravan") else None
    if muslim is not None:
        got, _sk = tm_draw_cp_resource(db, game, muslim, turn, user_id, user_name,
                                       reason="Moriscos in winter (20.1)", deck_type="caravan")
        info["caravan_drawn"] = got.card.name if got is not None else None


def _tm_winter_step(db: Session, game: models.CastleGame, step: str,
                    user_id: Optional[int], user_name: str) -> None:
    """18: "in this order". 'orders': 18.2, the dice of the Military Orders, once the required
    events are resolved; 'moriscos': the effects of 20.1 (18.6), once every land unit is home
    and the replacements are placed. Each once a turn; one that did not run here is done as the
    turn closes (_tm_winter_upkeep), as all were before."""
    from .games.tm import winter as _tmw
    gv = dict(game.game_variables or {})
    turn = game.current_turn or 1
    fn, mark = {"orders": (_tmw.orders_against_corsairs, _tmw.ORDERS_DONE),
                "moriscos": (_tmw.morisco_effects, _tmw.MORISCOS_DONE)}[step]
    if gv.get("tm_winter_started_turn") != turn or gv.get(mark) == turn or gv.get("tm_winter_done_turn") == turn \
            or _tm_winter_event_open(gv):
        return
    if step == "moriscos" and (tm_replacements_pending(game) or any(
            it["kind"] in ("plague", "disband", "home") and not it.get("done") for it in tm_resources_items(game))):
        return
    ms = [dict(m) for m in gv.get("tm_markers") or [] if isinstance(m, dict)]
    info = fn(gv, turn, lambda n: rng_for(db, game).dice(n, why="TM 18 Winter upkeep"), ms)
    gv["tm_markers"] = ms
    _tm_save_gv(db, game, gv)
    if info:
        _tm_morisco_caravan(db, game, turn, info, user_id, user_name)
        _log(db, game.id, turn, user_id, user_name, "tm_winter_upkeep", dict({"turn": turn}, **info))


# ── TM 18.6: Winter replacements, asked of every player at once ─────────────
# Each major power (Catalonia and the Beltranejos too) adds one regular to a
# home key it controls that is not in unrest (the North African Alliance: any
# Fez or Berber home key in play; the Nasrids may take a cavalry instead). A
# power that has surrendered but stays in play (no home key) gets a militia in
# a fortified or strategic space it controls. Every player picks for each of
# their powers, or "none" if they already placed it by hand; once all four have
# answered the units are placed together, and the turn waits for that.
_TM_PLAYER_POWERS = {"muslim": ("north_africa", "nasrid"), "portugal": ("portugal", "beltranejos"),
                     "spain": ("castile", "aragon"), "france": ("france", "catalonia")}


def _tm_winter_room(b: "_TmBoard", player: str, sid: str) -> bool:
    """Room for one more land unit in a fortified or strategic space in the Winter: four
    and one of the player's at most (18.5); a conquered key and a built fortress are fortified (2)."""
    from .games.tm.engagement import fortified
    d = _tm_board_def()
    n = sum(int(m.get("v") or 1) for m in b.markers if m.get("kind") == "unit" and m.get("space") == sid
            and (d["catalog"].get(m.get("ctype")) or {}).get("unit") != "ns" and b.unit_player(m) == player)
    return n < (4 if fortified(b.gv, sid) else 1)


def tm_replacement_options(game: models.CastleGame) -> dict:
    gv = game.game_variables or {}
    d = _tm_board_def()
    b = _TmBoard(game, game.current_turn or 1)
    unrest = {m.get("space") for m in b.markers if m.get("kind") == "status" and m.get("type") == "unrest"}
    gone = {p for p, flag in _TM_SURRENDER_FLAG.items() if gv.get(flag)}
    out = {}
    for pl, powers in _TM_PLAYER_POWERS.items():
        mine = {}
        for pw in powers:
            if pw in gone:
                continue
            # Paris has "the same characteristics as a French home key" (20.7)
            held = b.home_keys(pw)
            keys = [sid for sid in held if sid not in unrest]
            if keys:
                kinds = ["regular", "cavalry"] if pw == "nasrid" else ["regular"]
                mine[pw] = {"spaces": sorted(keys), "kinds": kinds}
            elif not held and pw not in ("catalonia", "beltranejos", "nasrid"):
                # the militia is for a power that has surrendered: no home key at all, not all in unrest (18.6)
                from .games.tm.engagement import fortified
                # "spain": its marker outside the homes of both crowns, either's to winter in (2.3; 18.5, exception c)
                held_by = (pw, "spain") if pw in _TM_SPANISH else (pw,)
                spots = [sid for sid in d["spaces"] if (tm_space_type(gv, sid) == "strategic" or fortified(gv, sid))
                         and b.in_play(sid) and b.controller(sid) in held_by and sid not in unrest
                         and _tm_winter_room(b, pl, sid)]
                if spots:
                    mine[pw] = {"spaces": sorted(spots), "kinds": ["militia"]}
        out[pl] = mine
    return out


def tm_replacements_pending(game: models.CastleGame) -> list:
    """The players who still owe their winter replacement choice this turn."""
    gv = game.game_variables or {}
    if game.game_type_code != "tm" or not (gv.get("tm_board") and isinstance(gv.get("tm_markers"), list)):
        return []
    turn = game.current_turn or 1
    if turn >= (game.max_turns or 7):
        return []
    rep = gv.get("tm_replacements") or {}
    if rep.get("turn") == turn and rep.get("done"):
        return []
    picks = rep.get("picks") if rep.get("turn") == turn else {}
    seated = {p.faction for p in game.players if p.faction in _TM_PLAYER_POWERS}
    return [pl for pl in _TM_PLAYER_POWERS if pl in seated and pl not in (picks or {})]


def tm_replacements_too_soon(game: models.CastleGame, faction: str) -> Optional[str]:
    """18: "complete the following actions in this order": why this player's replacements (18.6)
    wait, or None once the Winter is under way and their 18.5 is done."""
    turn = game.current_turn or 1
    confirmed = [p for p in game.players if p.status == "confirmed" and p.faction != "moderator"]
    if (game.game_variables or {}).get("tm_winter_started_turn") != turn and not all(p.passed_current_turn for p in confirmed):
        return "The replacements (18.6) are for the Winter, once every player has passed"
    due = next((it for it in tm_resources_items(game) if it["player"] == faction and not it.get("done")
                and it["kind"] in ("plague", "disband", "home")), None)
    return f"First: {due['label']}" if due else None


def tm_replacements_check(game: models.CastleGame, faction: str, picks: dict) -> dict:
    """One player's choice against the board as it is; ValueError if it is not valid."""
    if faction not in _TM_PLAYER_POWERS:
        raise ValueError("Unknown player")
    d = _tm_board_def()
    clean = {}
    for pw, o in tm_replacement_options(game).get(faction, {}).items():
        pick = (picks or {}).get(pw) or {}
        space, kind = pick.get("space"), pick.get("kind") or o["kinds"][0]
        if space in (None, "", "none"):
            clean[pw] = None
            continue
        if space not in o["spaces"] or kind not in o["kinds"]:
            name = lambda t, k: (d[t].get(k) or {}).get("name", k)
            raise ValueError(f"{name('powers', pw)}: its new unit cannot go to {name('spaces', space)} (18.6)")
        clean[pw] = {"space": space, "kind": kind}
    return clean


def tm_replacements_forced(game: models.CastleGame, faction: str) -> Optional[dict]:
    """The player's answer when nothing is left to choose (one place and one kind of unit for
    each of his powers, or no power that takes one): CASTLE gives it (tm_plans). None: he chooses."""
    opts = tm_replacement_options(game).get(faction, {})
    if any(len(o["spaces"]) > 1 or len(o["kinds"]) > 1 for o in opts.values()):
        return None
    return {pw: {"space": o["spaces"][0], "kind": o["kinds"][0]} for pw, o in opts.items()}


def tm_replacements_submit(db: Session, game: models.CastleGame, faction: str, picks: dict,
                           user_id: Optional[int], user_name: str) -> dict:
    """Record one player's choice; when all have answered, place the units."""
    clean = tm_replacements_check(game, faction, picks)
    turn = game.current_turn or 1
    gv = dict(game.game_variables or {})
    rep = dict(gv.get("tm_replacements") or {})
    if rep.get("turn") != turn:
        rep = {"turn": turn, "picks": {}}
    if rep.get("done"):
        raise ValueError("The replacements of this winter have already been placed")
    rep["picks"] = dict(rep.get("picks") or {}, **{faction: clean})
    gv["tm_replacements"] = rep
    _tm_save_gv(db, game, gv)
    _log(db, game.id, turn, user_id, user_name, "tm_replacement_chosen", {"faction": faction})
    if not tm_replacements_pending(game):
        _tm_place_replacements(db, game, turn, user_id, user_name)
        _tm_winter_step(db, game, "moriscos", user_id, user_name)          # 18.6, then 18.7
    return dict((game.game_variables or {}).get("tm_replacements") or {})


def _tm_add_unit(ms: list, power: str, kind: str, space: str) -> Optional[list]:
    """The markers with one more unit (militia, regular or cavalry) of the power in the space,
    change made with its other counters (17.1); None when the pool holds none of that type."""
    from .games.tm import spring as SP
    cls = f"{power}|" + ("cav|" if kind.startswith("cav") else "inf|M" if kind.startswith("mil") else "inf|R")
    have = sum(int(m.get("v") or 1) for m in ms if m.get("kind") == "unit" and m.get("space") == space and SP._cls(m) == cls)
    return SP.remake_in_pool(ms, cls, space, have + 1)


def _tm_place_replacements(db: Session, game: models.CastleGame, turn: int,
                           user_id: Optional[int], user_name: str) -> None:
    d = _tm_board_def()
    gv = dict(game.game_variables or {})
    rep = dict(gv.get("tm_replacements") or {})
    ms = [m for m in (gv.get("tm_markers") or []) if isinstance(m, dict)]
    placed, short = [], []
    for pl, powers in (rep.get("picks") or {}).items():
        for pw, pick in (powers or {}).items():
            if not pick:
                continue
            nxt = _tm_add_unit(ms, pw, pick["kind"], pick["space"])
            name = (d["spaces"].get(pick["space"]) or {}).get("name", pick["space"])
            pname = (d["powers"].get(pw) or {}).get("name", pw)
            if nxt is None:
                short.append(f"{pname} ({name})")
                continue
            ms = nxt
            placed.append({"power": pname, "kind": pick["kind"], "space": name})
    # 18.6: "The North African Alliance also receives a corsair in Algiers if he controls this space,
    # the Algiers Regency event has been played, and an unbuilt corsair is available"
    if gv.get("algiers_regency") and _TmBoard(game, turn).controller("algiers") == "north_africa":
        from .games.tm import actions as _act
        try:
            _act._build({"tm_markers": ms}, "north_africa", "ns", "algiers", face="C")
            placed.append({"power": "North Africa", "kind": "corsair", "space": "Algiers"})
        except _act.Refused:
            short.append("North Africa (Algiers)")
    gv["tm_markers"] = ms
    rep["done"] = True
    gv["tm_replacements"] = rep
    _tm_save_gv(db, game, gv)
    _log(db, game.id, turn, user_id, user_name, "tm_replacements_placed", {"turn": turn, "placed": placed, "short": short})


# ── TM 13.2, 13.3, 14, 15.1: combat, rolled on the server ───────────────────
# The players give each side's forces (prefilled from the map) and any change
# from Combat cards (extra dice, extra hits); the server rolls and applies the
# rules, and the journal shows every die. Casualties and moves stay with the
# players (the rules leave the choice of units to them).
def _tm_combat_side(x: dict) -> dict:
    g = lambda k: max(0, int(x.get(k) or 0))
    return {"reg": g("reg"), "mil": g("mil"), "cav": g("cav"), "art": g("art"), "br": g("br"),
            "charge": bool(x.get("charge")), "dice_adj": int(x.get("dice_adj") or 0),
            "hits_adj": int(x.get("hits_adj") or 0), "label": str(x.get("label") or "")[:40],
            "note": str(x.get("note") or "")[:200]}


def _tm_hits(dice: list, four_src: int, adj: int) -> int:
    fours = min(dice.count(4), (1 if four_src >= 2 else 0) + (1 if four_src >= 4 else 0))
    return max(0, sum(1 for x in dice if x >= 5) + fours + adj)


def tm_combat_roll(kind: str, att: dict, dfn: dict, strategic: bool = False, mod: int = 0, *, rng) -> dict:
    import math
    a, d = _tm_combat_side(att), _tm_combat_side(dfn)
    roll = lambda n: rng.dice(max(0, n), why=f"TM combat: {kind}")
    charge = lambda s: (1 + (s["cav"] - 1) // 2) if (s["charge"] and s["cav"] >= 1) else 0
    out = {"kind": kind, "attacker": a, "defender": d}
    if kind in ("intercept", "avoid"):
        # 2D6 + the best Battle Rating; +1 / −1 for more cavalry than the other formation; 9+ succeeds
        cav = 1 if a["cav"] > d["cav"] else -1 if a["cav"] < d["cav"] else 0
        dice = roll(2)
        total = sum(dice) + a["br"] + cav + int(mod or 0)
        out.update({"dice": dice, "cav_mod": cav, "mod": int(mod or 0), "total": total, "success": total >= 9})
        return out
    if kind == "field":
        a_n = a["reg"] + a["mil"] + a["cav"] + a["br"] + charge(a) + a["dice_adj"]
        d_n = d["reg"] + d["mil"] + d["cav"] + d["br"] + 1 + (1 if strategic else 0) + charge(d) + d["dice_adj"]
        a_src, d_src = a["reg"] + a["cav"], d["reg"] + d["cav"] + 1 + (1 if strategic else 0)
    elif kind == "assault":
        inf = a["reg"] + a["mil"]
        defended = d["reg"] + d["mil"] + d["cav"] + d["art"] > 0
        a_n = (math.ceil(inf / 2) + a["art"] if defended else inf + 2 * a["art"]) + a["br"] + a["dice_adj"]
        d_n = d["reg"] + d["mil"] + d["br"] + 1 + d["dice_adj"]
        a_src, d_src = 0, d["reg"] + 1
        out["defended"] = defended
    else:
        raise ValueError("Unknown combat")
    ad, dd = roll(a_n), roll(d_n)
    ah, dh = _tm_hits(ad, a_src, a["hits_adj"]), _tm_hits(dd, d_src, d["hits_adj"])
    out.update({"a_dice": ad, "d_dice": dd, "a_hits": ah, "d_hits": dh, "strategic": bool(strategic),
                "a_charge": charge(a), "d_charge": charge(d)})
    if kind == "field":
        out["winner"] = "attacker" if ah > dh else "defender"
    else:
        d_units = d["reg"] + d["mil"] + d["cav"] + d["art"]
        a_units = a["reg"] + a["mil"] + a["cav"] + a["art"]
        out["success"] = ah >= 1 and d_units - ah <= 0 and a_units - dh > 0
    return out


# ── TM 8.1 / 8.2: the Card Draw Phase upkeep ────────────────────────────────
# Fortress markers back to two on every Player Card, the Mesta marker by a die
# roll (from Turn 2), the army leaders of the 8.1 table, and the Tlemcen
# Berbers on Turn 4 (20.2). New leaders go to a home space their power
# controls (key, then fortified, then strategic); with none, they wait off
# the map and the journal says so.
_TM_MESTA_TABLE = {1: "arevalo", 2: "avila", 3: "atienza", 4: "talavera", 5: "calatrava", 6: "guadalajara"}
_TM_LEADER_TABLE = {   # turn: [(action, leader, new leader or None, power of the new leader)]
    3: [("remove", "john_ii", None, None), ("add", "gran_capitan", None, "castile"),
        ("replace", "muley_hacen", "boabdil", "nasrid"), ("remove", "a_carrillo", None, None)],
    4: [("replace", "isabella", "duke_alba", "castile"), ("replace", "ibn_yahya", "al_burgutali", "north_africa")],
    5: [("remove", "el_zagal", None, None), ("add", "a_abdallah", None, "north_africa")],
}


def _tm_leader_homes(b: _TmBoard, power: str) -> list:
    """The controlled home spaces of the best kind there is, key, then fortified, then strategic (8.1),
    the one with most of that power's units first: where CASTLE puts him, and his owner may change it.
    Boabdil after the surrender: a North African one, where 22.1 sent him (the owner's ruling of 26 Dec 2026)."""
    if power == "nasrid" and b.gv.get("nasrids_surrender"):
        power = "north_africa"
    d = _tm_board_def()
    rank = {"key": 0, "fortified": 1, "strategic": 2}
    kind = lambda sid: "key" if _tm_is_key(sid, b.gv) else b.spaces[sid].get("type")        # Paris: a French home key (20.7)
    units = {}
    for m in b.markers:
        if m.get("kind") == "unit" and (d["catalog"].get(m.get("ctype")) or {}).get("power") == power:
            units[m.get("space")] = units.get(m.get("space"), 0) + int(m.get("v") or 0)
    spots = [(rank[kind(sid)], -units.get(sid, 0), sid) for sid in b.spaces
             if kind(sid) in rank and power in b.homes(sid) and b.controller(sid) == power]
    return [sid for r, _n, sid in sorted(spots) if r == min(spots)[0]]


def _tm_leader_home(b: _TmBoard, power: str) -> Optional[str]:
    return next(iter(_tm_leader_homes(b, power)), None)


def _tm_ask_leaders(game: models.CastleGame, gv: dict, b: _TmBoard, asks: list) -> None:
    """8.1: a leader who enters goes to "any" home space of the best kind (a naval leader, to "any" home
    port): his owner is asked, in place (asks: [(leader, power, where he is, the spaces)])."""
    from .games.tm import placement as _pl
    for lid, power, where, homes in asks:
        me = b.player_of(power)
        if me and _tm_res_player(game, me):
            _pl.ask(gv, me, power, None, where, homes, leaders=[lid], why="enters")


def _tm_card_draw_upkeep(db: Session, game: models.CastleGame, turn: int,
                         user_id: Optional[int], user_name: str) -> None:
    from .games.tm import winter as _tmw      # the decisions (PR 10); saves and journal here
    gv = dict(game.game_variables or {})
    # 8.2: fortress markers back to two
    tv, topped = _tmw.top_up_forts(gv.get("tm_vp"), _TM_PLAYERS)
    gv["tm_vp"] = tv
    if topped:
        _log(db, game.id, turn, user_id, user_name, "tm_forts_topped", {"turn": turn, "added": topped})
    if not (gv.get("tm_board") and isinstance(gv.get("tm_markers"), list)):
        _tm_save_gv(db, game, gv)
        return
    ms = [m for m in gv["tm_markers"] if isinstance(m, dict)]
    # 8.2: the Mesta marker, by a die roll on the table (Turn 1 is preset)
    if turn >= 2:
        die = rng_for(db, game).die(why="TM 8.2 Mesta")
        ms = [m for m in ms if m.get("kind") != "mesta"]
        ms.append({"kind": "mesta", "space": _TM_MESTA_TABLE[die]})
        _log(db, game.id, turn, user_id, user_name, "tm_mesta_placed", {
            "turn": turn, "die": die, "space": _tm_board_def()["spaces"][_TM_MESTA_TABLE[die]].get("name")})
    gv["tm_markers"] = ms
    _tm_save_gv(db, game, gv)
    # 8.1: the army leaders of the table
    b = _TmBoard(game, turn)
    asks: list = []
    changes = _tmw.table_leaders(ms, turn, bool(gv.get("nasrids_surrender")), b, asks)
    # 18.5: leaders back from the Plague quarantine, two turns later (8.1)
    quarantine = list(gv.get("tm_quarantine") or [])
    keep_q, back = _tmw.quarantine_returns(ms, quarantine, turn, b, asks)
    changes += back
    # 8.1: the leaders waiting on the Turn Track (after the table: one it replaced does not come back)
    back_tt = _tmw.turn_track_leaders(ms, b, asks)
    changes += back_tt
    # TM-047 / TM-113: Kemal Reis's loan to the Nasrids ends
    from .games.tm import kemal as _tmk
    changes += _tmk.kemal_returns(ms, turn, b, asks)
    if back_tt and len(keep_q) == len(quarantine):
        gv = dict(game.game_variables or {})
        gv["tm_markers"] = ms
        _tm_save_gv(db, game, gv)
    if len(keep_q) != len(quarantine):
        gv = dict(game.game_variables or {})
        gv["tm_quarantine"] = keep_q
        gv["tm_markers"] = ms
        _tm_save_gv(db, game, gv)
    # 20.2: the Tlemcen Berbers enter on Turn 4
    berbers = False
    if turn == 4 and not gv.get("tm_berbers_entered"):
        from .games.tm import set_aside as _tmsa
        _tmsa.release(ms, "turn4")              # the Scenario Book's counters back to the pool first
        ms += [dict(m) for m in _tmw.BERBERS_TURN_4]
        gv = dict(game.game_variables or {})
        gv["tm_berbers_entered"] = True
        berbers = True
    if changes or berbers:
        gv = dict(game.game_variables or {}) if not berbers else gv
        gv["tm_markers"] = ms
        _tm_ask_leaders(game, gv, b, asks)
        _tm_save_gv(db, game, gv)
        _log(db, game.id, turn, user_id, user_name, "tm_personages", {"turn": turn, "leaders": changes, "berbers": berbers})


def _tm_card_checks(b: _TmBoard, faction: str, turn: int) -> list:
    """The checks a power makes in the Card Draw Phase: dicts with name,
    eligible, auto (no roll) and lo/hi (the winning range on one die). 12.4: a space
    in unrest may "prevent die rolls to obtain cards"."""
    out = []
    calm = lambda sid: not b.in_unrest(sid)
    if faction == "spain":
        for name, turns, sid, lo in _TM_ARAGON_KINGDOMS:
            if turns == "all" or (turns == "odd") == (turn % 2 == 1):
                out.append({"name": name, "eligible": b.controller(sid) in _TM_SPANISH and calm(sid), "lo": lo, "hi": 6})
    elif faction == "france":
        for h, name, sid in _TM_NOBLES:
            lv = b.noble_level(h)
            out.append({"name": f"House of {name}", "eligible": lv > 0 and (sid is None or b.french_holds(sid) and calm(sid)), "lo": 1, "hi": lv})
        held = b.french_holds("perpignan") and calm("perpignan")
        if b.loyal_houses() < 3:
            out.append({"name": "Perpignan", "eligible": held, "auto": True})
        else:
            out.append({"name": "Perpignan", "eligible": held, "lo": 1, "hi": 2})
    return out


def _tm_card_markers(b: _TmBoard, faction: str) -> int:
    """+1/−1 Card markers: those on the player card (tm_vp) and those the
    rules draw from the board."""
    n = 0
    vp = b.gv.get("tm_vp") or {}
    for m in ((vp.get("cards") or {}).get(faction) or []) if isinstance(vp, dict) else []:
        # the old '1470 setup' markers are not cards any more (the map drops them too)
        if isinstance(m, dict) and m.get("note") != "1470 setup":
            n += -1 if (m.get("sign") or 0) < 0 else 1
    # 12.4: a key in unrest "may subtract 1 from a Ruler's Charisma" as one lost
    lost = lambda keys, who: sum(1 for k in keys if b.in_play(k) and (not b.held_by(who, k) or b.in_unrest(k)))
    if faction == "muslim":
        if b.gv.get("gibraltar_before_zahara") or b.gv.get("gibraltar_controlled_by_nasrids") or b.benefits("muslim", "ceuta"):
            n += 1
        if lost(_TM_NA_KEYS + (("algiers",) if b.gv.get("algiers_regency") else ()), "muslim") >= 2:
            n -= 1
        # 21.7: a card for the Papacy inactive and another for Rome held: they add up (the owner's ruling
        # of 25 Dec 2026, CARDS-9). Not with Borgia's regime: he rules the Papacy and has Papal Bull
        # instead (p. 55 diagram; the owner's ruling of 26 Dec 2026). None from a space in Unrest (12.4).
        from .games.tm import borgia as _BG
        if b.gv.get("papacy_ally") not in ("spain", "france", "portugal") and not _BG.active(b.gv):
            n += 1
        if b.benefits("muslim", "rome"):
            n += 1
    elif faction == "portugal":
        if lost(_TM_PT_KEYS, "portugal") >= 2:
            n -= 1
        if b.busy("tribal_insurrection"):
            n -= 1
    elif faction == "france":
        # 20.9: a card for each of the two wars (the owner's ruling of 25 Dec 2026, CARDS-8)
        n -= sum(1 for w in ("war_burgundy", "war_brittany") if b.busy(w))
    return n


def _tm_card_draw(db: Session, game: models.CastleGame, turn: int,
                  user_id: Optional[int], user_name: str, initial: bool = False) -> dict:
    """Run TM's Card Draw Phase for ``turn`` just before the deal. With the
    map on, every hand size is computed here (Charisma, Aragon's kingdom card,
    Perpignan, Card markers); the setup's hand sizes stand on Turn 1. The
    Aragonese and French rolls are made and logged, and their cards returned
    as extras to deal. With the map off after Turn 1 nothing is known about
    the board, so the hand sizes stand and no rolls are made."""
    b = _TmBoard(game, turn)
    if not initial and not b.on:
        return {}
    players = {p.faction: p for p in game.players if p.status == "confirmed" and p.faction != "moderator"}
    if not initial:
        for fac, pl in players.items():
            eff = _effective_ruler(game, fac) or {}
            base = int(eff.get("bonus_cards") or 0)
            if fac == "spain":
                base += 1                                   # the Kingdom of Aragon's own card
            base += sum(1 for c in _tm_card_checks(b, fac, turn) if c.get("auto") and c["eligible"])
            base += _tm_card_markers(b, fac)
            pl.cards_next_turn = max(0, base)
    extra = {}
    for fac in ("spain", "france"):
        if fac not in players:
            continue
        rolls, n = [], 0
        for c in _tm_card_checks(b, fac, turn):
            if c.get("auto") or not c["eligible"]:
                continue
            die = rng_for(db, game).die(why=f"TM card draw: {fac}")
            ok = c["lo"] <= die <= c["hi"]
            n += 1 if ok else 0
            rolls.append({"name": c["name"], "die": die, "need": f"{c['lo']}" if c["lo"] == c["hi"] else f"{c['lo']}-{c['hi']}", "ok": ok})
        extra[fac] = n
        _log(db, game.id, turn, user_id, user_name, "tm_card_draw_rolls",
             {"faction": fac, "turn": turn, "rolls": rolls, "cards": n})
    db.flush()
    return extra


def _tm_minus_card(gv: dict, faction: str, note: str) -> None:
    """A −1 Card marker on a player card, off after the next deal (8.3)."""
    tvp = dict(gv.get("tm_vp") or {})
    cards = dict(tvp.get("cards") or {})
    cards[faction] = list(cards.get(faction) or []) + [{"sign": -1, "note": note}]
    tvp["cards"] = cards
    gv["tm_vp"] = tvp


def _tm_clear_card_markers(db: Session, game: models.CastleGame, turn: int,
                           user_id: Optional[int], user_name: str) -> None:
    """8.3: once the cards are dealt, the Card markers that are not permanent
    come off the player cards (the Victory Points tab)."""
    gv = dict(game.game_variables or {})
    tvp = gv.get("tm_vp")
    if not (isinstance(tvp, dict) and isinstance(tvp.get("cards"), dict)):
        return
    gone = 0
    for fac, lst in list(tvp["cards"].items()):
        if isinstance(lst, list):
            keep = [m for m in lst if isinstance(m, dict) and m.get("perm")]
            gone += len(lst) - len(keep)
            tvp["cards"][fac] = keep
    if gone:
        gv["tm_vp"] = tvp
        game.game_variables = gv
        from sqlalchemy.orm.attributes import flag_modified
        flag_modified(game, "game_variables")
        _log(db, game.id, turn, user_id, user_name, "tm_card_markers_cleared", {"removed": gone})


def _auto_draw_for_players(
    db: Session, game: models.CastleGame, turn: int,
    user_id: Optional[int], user_name: str, extra: Optional[dict] = None,
) -> dict:
    """Draw exactly cards_next_turn NEW cards from main deck for each non-moderator player.
    Cards already held from the previous turn are kept; new cards are added on top.
    ``extra`` adds cards per faction on top (TM: the Card Draw rolls).

    Returns {faction: n_drawn} for players who drew at least one card."""
    players = [
        p for p in game.players
        if p.status == "confirmed" and p.faction != "moderator"
    ]
    drawn_counts = {}
    for player in players:
        n = player.cards_next_turn + int((extra or {}).get(player.faction) or 0)
        if game.game_type_code == "ie":
            from .games.ie import sequence_db as _ie_seq      # IE-R20: does the card kept count?
            n = _ie_seq.deal_count(db, game, player, n)
        # Draw only when there are cards to draw — but STILL evaluate the auto-pass
        # below for a player dealt 0 (e.g. a PIP Papacy with hand size 0), otherwise
        # it never gets auto-passed and stalls End Turn.
        if n > 0:
            available = (
                _lock_deck_rows(
                    db.query(models.CastleGameCardInstance)
                    .filter(
                        models.CastleGameCardInstance.game_id == game.id,
                        models.CastleGameCardInstance.deck_type == "main",
                        models.CastleGameCardInstance.state == "in_deck",
                    )
                    .order_by(models.CastleGameCardInstance.draw_order.asc().nullslast(),
                  models.CastleGameCardInstance.id)
                )
                .all()
            )
            if game.game_type_code == "ie":
                from .games.ie import events as _ie_events
                available = _ie_events.useless_out(db, game, available, n, user_id, user_name)
            drawn = 0
            for inst in available[:n]:
                inst.state = "in_hand"
                inst.held_by_player_id = player.id
                inst.drawn_at = datetime.now(timezone.utc)
                db.flush()
                drawn += 1
            if drawn:
                drawn_counts[player.faction or str(player.id)] = drawn

        # Auto-pass players who end up with 0 cards in hand (IE's National Goals are not cards to play)
        total_in_hand = db.query(models.CastleGameCardInstance).filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.state == "in_hand",
            models.CastleGameCardInstance.held_by_player_id == player.id,
            models.CastleGameCardInstance.deck_type != "ng",
        ).count()
        if total_in_hand == 0 and not player.passed_current_turn and not _ie_gw_on(game):
            player.passed_current_turn = True
            db.flush()
            _log(db, game.id, turn, user_id, user_name, "player_passed", {
                "faction": player.faction, "auto": True,
            })

    if drawn_counts:
        _log(db, game.id, turn, user_id, user_name, "cards_dealt", {
            "drawn": drawn_counts,
        })
    return drawn_counts


def _ie_gw_on(game) -> bool:
    """IE's Great War with its own sequence (IE-7): nobody passes by an empty hand, and only its
    Winter Step, or the moderator, ends the turn (27.7)."""
    if game.game_type_code != "ie":
        return False
    from .games.ie import gw_db as _gw
    return _gw.on(game)


def _auto_pass_if_hand_empty(db, game, player, turn, user_id, user_name) -> None:
    """Auto-pass a player the moment they run out of cards in hand — with no card
    they can't take an impulse, so they'd only have to pass manually. Counts the
    in-hand cards of every deck type (a held treasure/resource keeps them active)
    except IE's National Goals, which sit in the hand but are never played as an
    impulse (2 December 2026: IE players with no card left were never passed)."""
    if player is None or player.faction == "moderator" or player.passed_current_turn:
        return
    # PIP Turn 1 opening (Civitate, diplomacy, Macedonian): Normandy plays its
    # pre-game cards before any hand is dealt — an empty hand is no pass there.
    if _pip_opening_active(game):
        return
    # IE's Great War: a power without cards still has its war budget (27.7); the turn's end is the Winter Step's
    if _ie_gw_on(game):
        return
    # TM-080 Italian Renaissance played as the last card: one is drawn once its 2 CP are done
    # (tm_end_impulse looks again).
    if game.game_type_code == "tm" and any(
            (e.get("grants") or {}).get("draw_after") and e.get("player") == player.faction
            for e in ((game.game_variables or {}).get("tm_impulse") or {}).get("log") or []
            if ((game.game_variables or {}).get("tm_impulse") or {}).get("turn") == turn):
        return
    in_hand = db.query(models.CastleGameCardInstance).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleGameCardInstance.state == "in_hand",
        models.CastleGameCardInstance.held_by_player_id == player.id,
        models.CastleGameCardInstance.deck_type != "ng",
    ).count()
    if in_hand == 0:
        if _tm_impulse_open_of(db, game, player.faction):
            return              # TM 11.0: his last card still gives its CP or event; he passes when the impulse ends
        player.passed_current_turn = True
        if game.game_type_code == "tm" or (game.game_type_code == "ie" and _iseq_on(game)):
            player.extra_state = dict(player.extra_state or {}, auto_passed=turn)     # _wake
        db.flush()
        _log(db, game.id, turn, user_id, user_name, "player_passed", {
            "faction": player.faction, "auto": True,
        })
        _tm_impulse_skip(db, game, player)
        if game.game_type_code == "ie":
            from .games.ie import sequence_db as _ie_seq
            _ie_seq.on_auto_pass(db, game, player, user_id, user_name)
        _tm_phase_over_if_all_passed(db, game, user_id, user_name)      # 11.0: a pass like any other
        tm_winter_start(db, game, user_id, user_name)


def _tm_impulse_open_of(db, game, faction: str) -> bool:
    """TM: the player's own impulse is still under way (tm_end_impulse looks at his hand again)."""
    if game.game_type_code != "tm" or not _tm_in_action_phase(db, game):
        return False
    from .games.tm import impulses as _imp
    return _imp.under_way((game.game_variables or {}).get("tm_impulse"), game.current_turn or 1, faction)


def _iseq_on(game) -> bool:
    from .games.ie import sequence_db as _ie_seq
    return _ie_seq.on(game)


def _wake(db, game, player, user_id, user_name, inst) -> None:
    """IE 12.0 ("there is no hard passing"), TM 11.0 ("does not have to continue to pass"): a power
    passed by CASTLE because its hand was empty, that then receives a card in the Action Phase, plays on.
    One that passed by itself stays passed until it resumes; not in TM with a Mandatory Event just
    received ("Players may never pass if ... a Mandatory Event is in their hand that has not been played")."""
    if game.game_type_code not in ("ie", "tm") or player is None or not player.passed_current_turn:
        return
    turn = _current_turn(db, game.id)
    auto = (player.extra_state or {}).get("auto_passed") == turn
    if game.game_type_code == "tm":
        if inst.deck_type in ("naval", "caravan") or not (auto or _is_mandatory(inst.card)) \
                or not _tm_in_action_phase(db, game) or (game.game_variables or {}).get("tm_winter_started_turn") == turn:
            return                                  # a resource alone begins no impulse
    else:
        if not auto:
            return
        from .games.ie import sequence_db as _ie_seq
        if not _ie_seq.on(game) or (_ie_seq.get(game) or {}).get("phase") != "action":
            return
    player.extra_state = {k: v for k, v in (player.extra_state or {}).items() if k != "auto_passed"}
    unpass_turn(db, game, player, user_id, user_name)


# ── TM-specific constants ────────────────────────────────────────────────────

# Forced cards: at the End Turn of each turn, if these cards are not yet in
# the `removed` pile they are auto-played-and-removed (no CP cost).
TM_FORCED_CARDS_BY_TURN = {
    1: ["TM-015"],
    2: ["TM-022", "TM-018", "TM-020"],       # "in the order indicated" (18.1)
    3: ["TM-027", "TM-026", "TM-030"],
    4: ["TM-032", "TM-035", "TM-034", "TM-028"],
    5: ["TM-038", "TM-025", "TM-040", "TM-033"],   # TM-025 = Boabdil, if his conditions hold; TM-033 = Algiers (interrupt)
    6: ["TM-039", "TM-025", "TM-037"],
    7: [],
}
# TM-025 Boabdil: conditionally forced in T5/T6/T7 (player decides yes/no).
TM_BOABDIL_TURNS = {5, 6, 7}
TM_BOABDIL_CARD = "TM-025"
# TM-033 Regency of Algiers: when forced (T5), interrupts End Turn so the
# muslim can play 6 CP before the turn actually advances.
TM_ALGIERS_CARD = "TM-033"
# TM-013 Emperor Maximilian: mandatory event+CP, but never enters in_play.
# Routed to discarded (T1-4) or removed (T5-7) directly.
TM_MAXIMILIAN_CARD = _cards.TM_MAXIMILIAN_CARD
# Cards that flip resolve behavior depending on how many times they've been
# resolved: first resolution → must discard; second+ → must remove.
TM_TWO_PHASE_CARDS = {"TM-016", "TM-017"}
# Mandatory FOREIGN WARS: played as active event AND CP, they stay on the table
# until a player resolves them, and they always go back to the discard pile —
# never removed from the game. The card catalogue (CSV) types TM-024 Tribal
# Insurrection as a plain mandatory, so the on-table behaviour is pinned here.
TM_MANDATORY_FOREIGN_WARS = _cards.TM_MANDATORY_FOREIGN_WARS
# Cards that start the game already active (in_play).
TM_STARTS_ACTIVE_CARDS = {"TM-016"}

# Toggle-linked cards: when played as event (or event+CP), the engine
# auto-flips the corresponding game_variable toggle.
TM_TOGGLE_CARDS = {
    "TM-022": "muley_hacen_zahara",
    "TM-106": "peace_alcacovas",
    "TM-118": "treaty_barcelona",
}
# TM-031 Treaty of Tordesillas: mandatory card whose behavior depends on
# whether Peace of Alcaçovas (peace_alcacovas toggle) is active.
TM_TORDESILLAS_CARD = "TM-031"


def _tm_card_in_state(
    db: Session, game: models.CastleGame, natural_id: str, state: str
) -> bool:
    return (
        db.query(models.CastleGameCardInstance)
        .join(models.CastleCard, models.CastleCard.id == models.CastleGameCardInstance.card_id)
        .filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleCard.card_natural_id == natural_id,
            models.CastleGameCardInstance.state == state,
        ).first() is not None
    )


# How many times each active card has been resolved (TM two-phase cards) is
# state, in game_variables.tm_resolve_counts {instance id: n}, not something
# read back from the journal (docs/CASTLE_FASE1_DISENO.md, 6). A game older
# than this has no such key: its counts are worked out once from the journal,
# the way they always were, and kept from then on.
def _tm_resolve_counts_from_log(db: Session, game_id: int) -> dict:
    from .undo_steps import live_lines
    out: dict = {}
    for iid in (e.card_instance_id for e in live_lines(db, game_id, ("resolve_active_event",))):
        if iid is not None:
            out[str(iid)] = out.get(str(iid), 0) + 1
    return out


def _tm_resolve_count(db: Session, card_instance: models.CastleGameCardInstance) -> int:
    game = db.get(models.CastleGame, card_instance.game_id)
    counts = (game.game_variables or {}).get("tm_resolve_counts") if game else None
    if not isinstance(counts, dict):
        counts = _tm_resolve_counts_from_log(db, card_instance.game_id)
    return int(counts.get(str(card_instance.id), 0))


def _tm_note_resolution(db: Session, game: models.CastleGame, card_instance) -> None:
    gv = dict(game.game_variables or {})
    counts = gv.get("tm_resolve_counts")
    counts = dict(counts) if isinstance(counts, dict) else _tm_resolve_counts_from_log(db, game.id)
    counts[str(card_instance.id)] = int(counts.get(str(card_instance.id), 0)) + 1
    gv["tm_resolve_counts"] = counts
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")


# PIP reminder cards that sit in_play until their trigger, then go to a fixed
# pile: 'remove' from the game, or 'discard' back to the pile.
PIP_TABLE_RESOLVE = {
    "PIP-148": "remove", "PIP-150": "remove", "PIP-151": "remove", "PIP-152": "remove",
    "PIP-076": "remove", "PIP-083": "remove", "PIP-087": "remove", "PIP-089": "remove",
    "PIP-092": "remove", "PIP-124": "remove",
    "PIP-037": "discard", "PIP-103": "discard", "PIP-113": "discard", "PIP-102": "discard",
    "PIP-123": "discard", "PIP-058": "discard", "PIP-059": "discard",
}


def valid_resolve_actions(
    db: Session, card_instance: models.CastleGameCardInstance
) -> Optional[list]:
    """Return the resolve actions allowed for this active (in_play) card across
    all games — TM two-phase cards, PIP reminder cards, or the card's
    after_event_action default. None if it isn't in play."""
    if card_instance.state != "in_play":
        return None
    natural_id = card_instance.card.card_natural_id
    # PIP reminder/on-table cards each resolve to a fixed pile when their trigger
    # fires. Cards not listed fall through to the default (both actions).
    if natural_id in PIP_TABLE_RESOLVE:
        return [PIP_TABLE_RESOLVE[natural_id]]
    # Mandatory foreign wars always go back to the discard pile.
    if natural_id in TM_MANDATORY_FOREIGN_WARS:
        return ["discard"]
    if natural_id in TM_TWO_PHASE_CARDS:
        # First resolution → discard only; second+ → remove only.
        count = _tm_resolve_count(db, card_instance)
        return ["discard"] if count == 0 else ["remove"]
    # No special rule — fall back to after_event_action.
    aea = card_instance.card.after_event_action
    if aea == "sometimes":
        return ["discard", "remove"]
    if aea == "active_discard":
        return ["discard"]
    if aea == "remove":
        return ["remove"]
    return ["discard"]


# ── TM colonies / caravans ───────────────────────────────────────────────────

TM_COLONIES = {
    # ocean colonies (naval resources)
    "cape_verde":       {"ocean": "ocean_1", "type": "naval"},
    "elmina":           {"ocean": "ocean_1", "type": "naval"},
    "guinea":           {"ocean": "ocean_1", "type": "naval"},
    "sao_tome":         {"ocean": "ocean_2", "type": "naval"},
    "congo":            {"ocean": "ocean_2", "type": "naval"},
    "luanda":           {"ocean": "ocean_2", "type": "naval"},
    "angola":           {"ocean": "ocean_3", "type": "naval"},
    "cape_town":        {"ocean": "ocean_3", "type": "naval"},
    "ascension":        {"ocean": "ocean_3", "type": "naval"},
    "mozambique":       {"ocean": "ocean_4", "type": "naval"},
    "madagascar":       {"ocean": "ocean_4", "type": "naval"},
    "mombasa":          {"ocean": "ocean_4", "type": "naval"},
    "goa":              {"ocean": "ocean_5", "type": "naval"},
    "hormuz":           {"ocean": "ocean_5", "type": "naval"},
    "colombo":          {"ocean": "ocean_5", "type": "naval"},
    "macao":            {"ocean": "ocean_6", "type": "naval"},
    "timor":            {"ocean": "ocean_6", "type": "naval"},
    "malacca":          {"ocean": "ocean_6", "type": "naval"},
    "cuba":             {"ocean": "ocean_7", "type": "naval"},
    "hispaniola":       {"ocean": "ocean_7", "type": "naval"},
    "panama":           {"ocean": "ocean_7", "type": "naval"},
    "porto_seguro":     {"ocean": "ocean_8", "type": "naval"},
    "salvador_bahia":   {"ocean": "ocean_8", "type": "naval"},
    "cumana":           {"ocean": "ocean_8", "type": "naval"},
    # caravans (caravan resources, Muslim-only)
    "marrakech":        {"ocean": None, "type": "caravan"},
    "fez":              {"ocean": None, "type": "caravan"},
    "tlemcen":          {"ocean": None, "type": "caravan"},
}

TM_CARAVAN_INITIAL_OWNERS = {"marrakech": "muslim", "fez": "muslim"}
TM_CARAVAN_VALID_OWNERS = {"muslim", "none"}
# Caravans whose ownership is permanently locked (never editable).
TM_CARAVAN_LOCKED = {"marrakech", "fez", "tlemcen"}


# ── TM 18.8: Resource Return and Foreign Trade ──────────────────────────────
# Each winter every player rolls once per Ocean Zone where a settlement of his
# holds a naval resource; the Muslim caravans arrive or are blocked; France
# trades in the Mediterranean and the North Sea, Spain through the Mesta, and
# whoever holds Ragusa trades there. The dice, the plunder and the moves of the
# resources happen here; the turn waits until every roll is made (a moderator
# can mark one as done by hand).
from .games.tm import resources as _tm_res_rules      # the Winter rolls' decisions (PR 10)
_TM_WINTER_RANK = _tm_res_rules.WINTER_RANK
_TM_PLUNDER_PORTS = {"tangier": 1, "asilah": 1, "sale": 1, "anfa": 2, "mazagan": 1, "safi": 1, "agadir": 1}
_TM_RET_FREE = _tm_res_rules.RET_FREE
_TM_RET_PLUNDER = _tm_res_rules.RET_PLUNDER
_TM_CARAVAN_INTERCEPTOR = _tm_res_rules.CARAVAN_INTERCEPTOR
_tm_ret_row = _tm_res_rules.ret_row


def _tm_plunderer(b: "_TmBoard") -> Optional[str]:
    pts = {}
    for sid, n in _TM_PLUNDER_PORTS.items():
        pl = b.player_of(b.controller(sid))
        if pl and not b.in_unrest(sid):               # 12.4
            pts[pl] = pts.get(pl, 0) + n
    best = [p for p, n in pts.items() if n >= 5]
    return best[0] if best else None


def _tm_res_state(gv: dict, turn: int) -> dict:
    st = gv.get("tm_resources") or {}
    return st if st.get("turn") == turn else {"turn": turn, "done": {}, "pending": {}}


def tm_set_pilot(db: Session, game: models.CastleGame, turn: int, by: str, for_: str,
                 user_id: Optional[int], user_name: str) -> None:
    if for_ not in _TM_PLAYERS:
        for_ = by
    gv = dict(game.game_variables or {})
    gv["tm_pilot"] = {"turn": turn, "by": by, "for": for_}
    _tm_save_gv(db, game, gv)
    _log(db, game.id, turn, user_id, user_name, "tm_pilot", {"by": by, "for": for_, "faction": by})


def _tm_pilot_for(gv: dict, turn: int) -> Optional[str]:
    p = gv.get("tm_pilot") or {}
    return p.get("for") if p.get("turn") == turn else None


def _tm_res_player(game: models.CastleGame, faction: str):
    return next((p for p in game.players if p.faction == faction and p.status == "confirmed"), None)


_TM_ATLANTIC_PORTS = ("tangier", "asilah", "sale", "anfa", "mazagan", "safi", "agadir")


def _tm_land_adj() -> dict:
    adj = {}
    for a, b2, _k in _tm_board_def()["edges"]:
        adj.setdefault(a, set()).add(b2)
        adj.setdefault(b2, set()).add(a)
    return adj


def _tm_caravan_dests(b: "_TmBoard", name: str) -> set:
    """Fez and Marrakesh go to a controlled Atlantic home port (Tangier to
    Agadir); the Berber caravan of Tlemcen to a controlled Berber port."""
    if name == "tlemcen":
        cands = [sid for sid, sp in b.spaces.items() if sp.get("berber") and sp.get("ports") and b.in_play(sid)]
    else:
        cands = list(_TM_ATLANTIC_PORTS)
    return {sid for sid in cands if b.benefits("muslim", sid)}


def _tm_caravan_paths(b: "_TmBoard", name: str, cap: int = 4000) -> list:
    """Every simple path of Muslim-controlled spaces, none in Unrest (12.4), from the
    caravan's key to its first destination port, shortest first."""
    adj = _tm_land_adj()
    ok = lambda sid: b.benefits("muslim", sid) and b.in_play(sid)
    dests = _tm_caravan_dests(b, name)
    if not ok(name) or not dests:
        return []
    out, stack = [], [(name, [name])]
    while stack and len(out) < cap:
        node, path = stack.pop()
        if node in dests and node != name:
            out.append(path)
            continue
        for nb in sorted(adj.get(node, ())):
            if nb not in path and ok(nb):
                stack.append((nb, path + [nb]))
    if name in dests:
        out.append([name])
    return sorted(out, key=len)


def _tm_caravan_options(b: "_TmBoard", cv: list) -> list:
    """The ways to send the caravans with the most of them arriving. More than
    one means two caravans compete for a space (a port): the Muslim player
    chooses which arrives."""
    from itertools import combinations
    for size in range(len(cv), 0, -1):
        out = []
        for sub in combinations(cv, size):
            plan = _tm_caravan_plan(b, list(sub), set())
            if all(plan.get(n) for n in sub):
                out.append({n: plan.get(n) if n in sub else None for n in cv})
        if out:
            return out
    return [{n: None for n in cv}]


def _tm_caravan_plan(b: "_TmBoard", order: list, reserved: set) -> dict:
    """18.8: the caravan paths may not share any space. Route as many caravans
    as possible, preferring the earlier ones in `order`; {name: path or None}."""
    paths = {n: [p for p in _tm_caravan_paths(b, n) if not reserved.intersection(p)] for n in order}
    best = {"key": (-1,), "plan": {n: None for n in order}}

    def go(i, used, plan):
        if i == len(order):
            key = (sum(1 for n in order if plan[n]),) + tuple(1 if plan[n] else 0 for n in order)
            if key > best["key"]:
                best["key"], best["plan"] = key, dict(plan)
            return
        n = order[i]
        for p in paths[n][:200]:
            if not used.intersection(p):
                plan[n] = p
                go(i + 1, used | set(p), plan)
                if best["key"][0] == len(order):
                    return
        plan[n] = None
        go(i + 1, used, plan)

    go(0, set(), {n: None for n in order})
    return best["plan"]


def _tm_mesta_ports(b: "_TmBoard") -> dict:
    """18.8: the Cantabrian ports under Spanish control to which Spain traces
    an LoC (12.1) from the Mesta marker, not through another Cantabrian port.
    The spaces on the way must be Spanish or an ally's (2.2, "friendly"), free of enemy units and of unrest
    and plague; the port at the end only Spanish and not in unrest, which gives its holder nothing (12.4)."""
    m = next((x for x in b.markers if x.get("kind") == "mesta"), None)
    if not m:
        return {"from": None, "ports": [], "paths": {}}
    from .games.tm.engagement import enemy, major_of
    start = m.get("space")
    d = _tm_board_def()
    ms = b.markers
    cant = {sid for sid, sp in b.spaces.items() if "cantabrian" in (sp.get("ports") or [])}
    bad = {x.get("space") for x in ms if x.get("kind") == "status" and x.get("type") in ("unrest", "plague")}

    def enemy_in(sid):
        for x in ms:
            if x.get("space") != sid or x.get("kind") not in ("unit", "leader"):
                continue
            pw = major_of(b.gv, _tm_power_of_marker(d, x))         # an active minor's units are its ally's (21.3)
            pl = b.player_of(pw)
            if pl == "spain":
                continue
            if enemy(b.gv, "castile", pw, sid) or _tm_at_war(ms, "spain", pw) or (pw == "nasrid" and b.gv.get("muley_hacen_zahara")):
                return True      # the locked wars of the Beltranejos and Catalonia too (9.4), Portugal or France at peace
        return False

    spanish = lambda sid: b.player_of(b.controller(sid)) == "spain"
    from .games.tm.engagement import friendly, holder
    ours = lambda sid: spanish(sid) or friendly(b.gv, "castile", holder(b.gv, b.controller(sid)))
    passable = lambda sid: ours(sid) and sid not in bad and not enemy_in(sid)
    adj = _tm_land_adj()
    if not passable(start):
        return {"from": start, "ports": [], "paths": {}, "blocked_start": True}
    prev, queue, found = {start: None}, [start], {}
    while queue:
        node = queue.pop(0)
        for nb in sorted(adj.get(node, ())):
            if nb in prev:
                continue
            if nb in cant:
                if b.benefits("spain", nb) and nb not in found:
                    prev[nb] = node
                    path, c = [], nb
                    while c:
                        path.append(c)
                        c = prev[c]
                    found[nb] = path[::-1]
                continue
            if passable(nb):
                prev[nb] = node
                queue.append(nb)
    return {"from": start, "ports": sorted(found), "paths": found}


def _tm_hand_resources(db: Session, game: models.CastleGame) -> dict:
    """The naval and caravan resources in each player's Warehouse (hand)."""
    from sqlalchemy.orm import joinedload as _jl
    pid = {p.id: p.faction for p in game.players if p.faction in _TM_PLAYERS}
    rows = db.query(models.CastleGameCardInstance).options(_jl(models.CastleGameCardInstance.card)).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleGameCardInstance.state == "in_hand",
        models.CastleGameCardInstance.deck_type.in_(("naval", "caravan")),
        models.CastleGameCardInstance.held_by_player_id.in_(list(pid) or [-1])).all()
    out = {}
    for r in rows:
        out.setdefault(pid[r.held_by_player_id], []).append(r)
    return out


def _tm_res_snapshot(db: Session, game: models.CastleGame, st: dict) -> None:
    """18.3 comes before 18.8: the first time a resource moves this winter,
    note which resources each player already held, so that 'discard unused
    resources' never takes the ones that have just arrived."""
    if "pre" not in st:
        st["pre"] = {f: [r.id for r in rs] for f, rs in _tm_hand_resources(db, game).items()}


# 18.5 Disbanding Militia: one die per militia that is not in the Canaries, on
# a Foreign War card, in a formation with a leader or in a home key; each 1
# disbands one, the owner choosing which.
def _tm_face(m: dict) -> str:
    """A land counter's face: its own, else the catalog's (the Morisco militia have only
    one kind of face), else regular."""
    c = _tm_board_def()["catalog"].get(m.get("ctype")) or {}
    return m.get("face") or c.get("default_face") or ("S" if c.get("unit") == "ns" else "R")


def _tm_winter_power(power: Optional[str], gv: Optional[dict]) -> Optional[str]:
    """Whose units these are for where they stand and winter: the Ottoman regulars are North
    Africa's (20.2), and after the surrender so are the Nasrid ones left ("treated as if they
    were North African units for all purposes until eliminated", 22.1)."""
    if power == "ottoman" or (power == "nasrid" and (gv or {}).get("nasrids_surrender")):
        return "north_africa"
    return power


def _tm_militia_shield(gv: Optional[dict], leaders: list, have: dict) -> int:
    """How many of these militia ({power: n}) may be "in a formation with a leader" (18.5): each army
    leader takes the units he may command up to his Command Rating (5.1), militia first (the owner's
    ruling of 25 Dec 2026, WINTER-14). The most they can shield together: for every group of
    powers, the ones outside it and what the leaders of the group can take."""
    from itertools import combinations
    from .games.tm.spring import commands
    d = _tm_board_def()["leaders"]
    ls = [(int(d[l].get("command") or 0), {q for q in have if commands(gv, l, q)}) for l in leaders if l in d and not d[l].get("naval")]
    qs = sorted(have)
    return min(sum(n for q, n in have.items() if q not in t) + sum(c for c, mine in ls if mine & set(t))
               for k in range(len(qs) + 1) for t in combinations(qs, k))


def _tm_militia_there(b: "_TmBoard", pl: str) -> dict:
    """18.5: {space: ({power: militia}, leaders)} of the player's militia that may disband there. The
    Moriscos' too, for the Muslim player (the owner's ruling of 25 Dec 2026): their home keys are the Nasrids'."""
    d = _tm_board_def()
    led, have = {}, {}
    for m in b.markers:
        ld = d["leaders"].get(m.get("id")) or {} if m.get("kind") == "leader" else {}
        if ld and not ld.get("naval"):
            led.setdefault(m.get("space"), []).append(m.get("id"))
    for m in b.markers:
        cat = d["catalog"].get(m.get("ctype")) or {}
        if m.get("kind") != "unit" or _tm_face(m) != "M" or cat.get("unit") != "inf":
            continue
        pw = cat.get("power")
        if _tm_militia_player(b, pw) != pl:
            continue
        sid = m.get("space")
        sp = d["spaces"].get(sid)
        if not sp or sp.get("zone") == "Canarias":
            continue
        hs = b.homes(sid)
        home = "nasrid" if pw == "morisco" else _tm_winter_power(pw, b.gv)
        if _tm_is_key(sid, b.gv) and (home in hs or (home in _TM_SPANISH and any(h in _TM_SPANISH for h in hs))):
            continue
        row = have.setdefault(sid, {})
        row[pw] = row.get(pw, 0) + int(m.get("v") or 1)
    return {sid: (row, led.get(sid) or []) for sid, row in have.items()}


def _tm_militia_eligible(b: "_TmBoard", pl: str) -> dict:
    """18.5: {space: militia of the player's that roll for disbanding}."""
    out = {sid: sum(row.values()) - _tm_militia_shield(b.gv, led, row) for sid, (row, led) in _tm_militia_there(b, pl).items()}
    return {sid: n for sid, n in out.items() if n > 0}


def _tm_militia_spares(b: "_TmBoard", row: dict, led: list, gone: dict) -> bool:
    """Whether these militia ({power: n}) of a space may be the ones that disband: the others still fill
    the leaders' formations there."""
    rest = {q: n - gone.get(q, 0) for q, n in row.items()}
    return min(rest.values()) >= 0 and _tm_militia_shield(b.gv, led, rest) == _tm_militia_shield(b.gv, led, row)


def _tm_militia_choices(b: "_TmBoard", pl: str) -> list:
    """18.5, "your choice as to which": [{key, space, power, n}], each space where militia may disband
    and, when more than one power of the player's has some there, each power (key 'space|power')."""
    from .games.tm.moves import power_name
    out, elig = [], _tm_militia_eligible(b, pl)
    for sid, (row, led) in _tm_militia_there(b, pl).items():
        if sid not in elig:
            continue
        per = {q: max(k for k in range(n + 1) if _tm_militia_spares(b, row, led, {q: k})) for q, n in sorted(row.items())}
        per = {q: k for q, k in per.items() if k}
        out += [{"key": f"{sid}|{q}" if len(per) > 1 else sid, "space": sid, "power": q, "power_name": power_name(q),
                 "n": min(k, elig[sid])} for q, k in per.items()]
    return out


def _tm_militia_player(b: "_TmBoard", power: Optional[str]) -> Optional[str]:
    return "muslim" if power == "morisco" else b.player_of(power)       # 20.1


def _tm_plague_exposure(b: "_TmBoard", pl: str) -> dict:
    """18.5: the player's units (land and naval) and leaders in each space
    with a Plague marker, the units by class. His allied minors' units are his (21.3), and the Moriscos'."""
    from .games.tm.engagement import power_player
    from .games.tm.moves import cls_label
    from .games.tm.spring import _cls
    d = _tm_board_def()
    out = {}
    for sid in sorted({m.get("space") for m in b.markers if m.get("kind") == "status" and m.get("type") == "plague"}):
        classes, leaders = {}, []
        for m in b.markers:
            if m.get("space") != sid:
                continue
            if m.get("kind") == "unit":
                if b.unit_player(m) == pl:
                    classes[_cls(m)] = classes.get(_cls(m), 0) + int(m.get("v") or 1)
            elif m.get("kind") == "leader":
                if power_player(b.gv, (d["leaders"].get(m.get("id")) or {}).get("power")) == pl:
                    leaders.append(m.get("id"))
        if classes or leaders:
            out[sid] = {"units": sum(classes.values()), "leaders": leaders, "classes": classes,
                        "class_names": {c: cls_label(c) for c in classes}}
    return out


def tm_plague_over(db: Session, game: models.CastleGame) -> bool:
    """After every write (castle/derived.py): "Now remove the Plague markers from the board" (18.5),
    once every player's Plague dice are rolled and their losses taken, before the steps that read them."""
    gv, turn = game.game_variables or {}, game.current_turn or 1
    plague = lambda m: isinstance(m, dict) and m.get("kind") == "status" and m.get("type") == "plague"
    if gv.get("tm_winter_started_turn") != turn or gv.get("tm_plague_over") == turn or _tm_winter_event_open(gv) \
            or not any(plague(m) for m in gv.get("tm_markers") or []) \
            or any(it["kind"] == "plague" and not it.get("done") for it in tm_resources_items(game)):
        return False
    _tm_save_gv(db, game, dict(gv, tm_plague_over=turn, tm_markers=[m for m in gv["tm_markers"] if not plague(m)]))
    _log(db, game.id, turn, None, "system", "tm_winter_upkeep", {"turn": turn, "plague_removed": True})
    return True


def _tm_remove_militia(ms: list, pl: str, sid: str, n: int, b: "_TmBoard", power: Optional[str] = None,
                       extra: Optional[list] = None) -> int:
    """Take n militia of the player's (of one power, if given) off a space, the
    stacks re-made within the force pool (5.3, engagement.remove_units: change made
    with the other stacks; if the counters left still cannot show the rest, more
    are lost there: extra, the journal's lines of those). Before 16 Dec 2026 the rest
    was made of 1-value counters the pool might not have (found by the audit).
    Returns the points asked that were taken."""
    from .games.tm import engagement as _eng
    d = _tm_board_def()
    have: dict = {}
    for m in ms:
        c = d["catalog"].get(m.get("ctype")) or {}
        if m.get("kind") == "unit" and m.get("space") == sid and _tm_face(m) == "M" and c.get("unit") == "inf" \
                and _tm_militia_player(b, c.get("power")) == pl and power in (None, c.get("power")):
            k = f"{c.get('power')}|inf|M"
            have[k] = have.get(k, 0) + int(m.get("v") or 1)
    picks, done = [], 0
    led = [m.get("id") for m in ms if m.get("kind") == "leader" and m.get("space") == sid]
    shielded = lambda cls: any(_tm_militia_shield(b.gv, [l], {cls.split("|")[0]: 1}) for l in led)
    for cls, t in sorted(have.items(), key=lambda x: (shielded(x[0]), x[1], x[0])):      # first those no leader there commands
        take = min(t, n - done)
        if take > 0:
            picks.append({"cls": cls, "n": take})
            done += take
    if picks:
        g2, more = _eng.remove_units({"tm_markers": ms}, sid, picks)
        ms[:] = g2["tm_markers"]
        if extra is not None:
            extra += _eng.extra_lines(sid, more)
    return done


def _tm_militia_dear(b: "_TmBoard", pl: str, choices: list, lost: int) -> dict:
    """{key of a choice of _tm_militia_choices: {how many: the units lost beyond them there}}: where taking
    militia costs more than the dice say, because the counters cannot show the rest (5.3)."""
    out = {}
    for c in choices:
        q = c["key"].partition("|")[2] or None
        for k in range(1, min(lost, c["n"]) + 1):
            ms, before = list(b.markers), sum(int(m.get("v") or 1) for m in b.markers if m.get("space") == c["space"] and m.get("kind") == "unit")
            took = _tm_remove_militia(ms, pl, c["space"], k, b, power=q)
            more = before - took - sum(int(m.get("v") or 1) for m in ms if m.get("space") == c["space"] and m.get("kind") == "unit")
            if more > 0:
                out.setdefault(c["key"], {})[str(k)] = more
    return out


def tm_resources_items(game: models.CastleGame) -> list:
    """The rolls of this winter (18.8), with what CASTLE reads from the map for each."""
    gv = game.game_variables or {}
    turn = game.current_turn or 1
    if game.game_type_code != "tm" or not (gv.get("tm_board") and isinstance(gv.get("tm_markers"), list)):
        return []
    st = _tm_res_state(gv, turn)
    d = _tm_board_def()
    b = _TmBoard(game, turn)
    seated = {p.faction for p in game.players if p.faction in _TM_PLAYERS and p.status == "confirmed"}
    colonies = gv.get("colonies") or {}
    flags = ((gv.get("tm_vp") or {}).get("flags") or {})
    store = ((gv.get("tm_vp") or {}).get("store") or {})
    has_vp = lambda p, t: any(isinstance(x, dict) and x.get("type") == t for x in (store.get(p) or []))
    plunderer = _tm_plunderer(b)
    canaries = [sid for sid, sp in d["spaces"].items() if sp.get("zone") == "Canarias"]
    spain_canaries = bool(canaries) and all(b.benefits("spain", s) for s in canaries)
    forts = {m.get("space") for m in b.markers if m.get("kind") == "status" and m.get("type") == "fortress"}
    items = []
    # 18.1 Algiers Regency (TM-033): the Muslim player's 6 CP of naval moves and piracy
    if st.get("algiers") and "muslim" in seated:
        items.append({"key": "algiers:muslim", "kind": "algiers", "player": "muslim",
                      "label": "Algiers Regency: 6 CP of naval moves and piracy (18.1)",
                      "done": st["done"].get("algiers:muslim")})
    # 18.3 Discard unused resources: done by CASTLE when the Winter starts
    for pl in _TM_PLAYERS:
        key = f"discard:{pl}"
        if key in st["done"]:
            items.append({"key": key, "kind": "discard", "player": pl, "label": "Discard unused resources (18.3)",
                          "done": st["done"][key]})
    # 18.5 Plague, first of all
    for pl in _TM_PLAYERS:
        if pl not in seated:
            continue
        key = f"plague:{pl}"
        exp = _tm_plague_exposure(b, pl)
        if (not exp or f"home:{pl}" in st["done"]) and key not in st["done"] and key not in st["pending"]:
            continue                                  # nothing to roll, or units that came home since (after 18.5)
        items.append({"key": key, "kind": "plague", "player": pl, "label": "Plague (18.5)", "exposure": exp,
                      "done": st["done"].get(key), "pending": st["pending"].get(key)})
    # 18.5 Disbanding militia
    for pl in _TM_PLAYERS:
        if pl not in seated:
            continue
        key = f"disband:{pl}"
        elig = _tm_militia_eligible(b, pl)
        if (not elig or f"home:{pl}" in st["done"]) and key not in st["done"] and key not in st["pending"]:
            continue
        pend = st["pending"].get(key)
        if pend and int(pend.get("lost") or 0) > sum(elig.values()):
            # a safety net: the audit of 16 Dec 2026 rolled militia that an 18.1 event (Etaples) then
            # made ineligible; the order is kept now (tm_winter_resume), but a moderator's correction
            # between the roll and the choice must not leave a choice no answer can meet
            pend = dict(pend, lost=sum(elig.values()), rolled_lost=pend.get("lost"))
        items.append({"key": key, "kind": "disband", "player": pl, "label": "Disbanding militia (18.5)",
                      "eligible": elig, "count": sum(elig.values()), "choices": _tm_militia_choices(b, pl),
                      "done": st["done"].get(key), "pending": pend})
    # Naval resources, by player and Ocean Zone
    zones = {}
    for name, col in colonies.items():
        if not isinstance(col, dict) or col.get("type") != "naval" or col.get("owner") not in seated:
            continue
        zones.setdefault((col["owner"], col.get("ocean")), []).append(name)
    keys_seen = set()
    for (pl, oc), names in sorted(zones.items(), key=lambda kv: (kv[0][0], str(kv[0][1]))):
        key = f"naval:{pl}:{oc}"
        with_res = sorted(n for n in names if colonies[n].get("resource_id"))
        if not with_res and key not in st["done"] and key not in st["pending"]:
            continue
        keys_seen.add(key)
        zn = int(str(oc).split("_")[-1]) if str(oc).split("_")[-1].isdigit() else 0
        mods = []
        if b.squadrons_at(oc, pl):
            mods.append(["Naval escort in the zone", 2])
        if (flags.get(pl) or {}).get("tech"):
            mods.append(["Maritime Technology", 1])
        if zn == 5 and pl == "portugal" and has_vp("portugal", "vp_voyages_p"):
            mods.append(["Vasco da Gama in India", 1])
        if zn == 7 and pl == "spain" and has_vp("spain", "vp_voyages_s"):
            mods.append(["Columbus discovered the New World", 1])
        subject, why = False, None
        if plunderer and plunderer != pl and 1 <= zn <= 6:
            if pl == "spain" and spain_canaries:
                why = "Spain holds all the Canary Islands"
            elif _tm_pilot_for(gv, turn) == pl:
                why = "Experienced Pilot played on its behalf this turn"
            else:
                subject = True
        items.append({
            "key": key, "kind": "naval", "player": pl, "zone": oc, "zone_n": zn,
            "label": f"Ocean Zone {zn}" if zn else str(oc),
            "colonies": with_res, "mods": mods, "subject": subject, "plunderer": plunderer if subject else None,
            "exempt": why, "fortress": any(n in forts for n in names),
            "done": st["done"].get(key), "pending": st["pending"].get(key)})
    for key in list(st["done"]) + list(st["pending"]):
        if key.startswith("naval:") and key not in keys_seen:
            _, pl, oc = key.split(":", 2)
            items.append({"key": key, "kind": "naval", "player": pl, "zone": oc, "label": oc, "colonies": [], "mods": [],
                          "done": st["done"].get(key), "pending": st["pending"].get(key)})
    # Caravans: sent together, each on a path of its own traced on the map
    if "muslim" in seated:
        cname = lambda n: (d["spaces"].get(n) or {}).get("name", n)
        sent = st["done"].get("caravans:send")
        cv = [n for n in ("marrakech", "fez", "tlemcen")
              if (colonies.get(n) or {}).get("owner") == "muslim" and (colonies.get(n) or {}).get("resource_id")]
        if sent:
            items.append({"key": "caravans:send", "kind": "caravan_send", "player": "muslim", "label": "Caravans",
                          "done": sent})
            for name, path in (sent.get("plan") or {}).items():
                if path:
                    continue
                key = f"caravan:{name}"
                dn, pend = st["done"].get(key), st["pending"].get(key)
                items.append({"key": key, "kind": "caravan", "player": "muslim", "caravan": name,
                              "label": f"Caravan of {cname(name)}", "interceptor": _TM_CARAVAN_INTERCEPTOR[name],
                              "key_held": b.player_of(b.controller(name)) == "muslim",
                              "actor": None if dn else ("muslim" if pend else _TM_CARAVAN_INTERCEPTOR[name]),
                              "done": dn, "pending": pend})
        elif cv:
            items.append({"key": "caravans:send", "kind": "caravan_send", "player": "muslim", "label": "Caravans",
                          "caravans": cv, "options": _tm_caravan_options(b, cv),
                          "key_held": {n: b.player_of(b.controller(n)) == "muslim" for n in cv},
                          "interceptors": {n: _TM_CARAVAN_INTERCEPTOR[n] for n in cv}, "done": None})
    # Trade
    if "france" in seated:
        med = [[f"{(d['spaces'].get(s) or {}).get('name', s)} held", n] for s, n in (("genoa", 1), ("florence", 1), ("venice", 2))
               if b.benefits("france", s)]
        items.append({"key": "trade:france_med", "kind": "trade", "player": "france", "label": "French Mediterranean trade",
                      "mods": med, "done": st["done"].get("trade:france_med")})
        items.append({"key": "trade:france_ns", "kind": "trade", "player": "france", "label": "French North Sea trade",
                      "mods": [], "etaples": bool((flags.get("france") or {}).get("etaples")),
                      "improvements": int(gv.get("tm_ns_improvements") or 0), "done": st["done"].get("trade:france_ns")})
    if "spain" in seated and any(m.get("kind") == "mesta" for m in b.markers):
        loc = _tm_mesta_ports(b)
        nm = lambda sid: (d["spaces"].get(sid) or {}).get("name", sid)
        items.append({"key": "trade:mesta", "kind": "trade", "player": "spain", "label": "Mesta trade",
                      "mods": [[f"LoC to {nm(p)}", 1] for p in loc["ports"]],
                      "mesta_from": loc["from"], "mesta_paths": loc["paths"], "mesta_blocked": bool(loc.get("blocked_start")),
                      "brittany": b.busy("war_brittany"),
                      "done": st["done"].get("trade:mesta")})
    rp = b.player_of(b.controller("ragusa"))
    if rp in seated and not b.in_unrest("ragusa"):    # 12.4
        ns = b.squadrons_at("ragusa", rp)
        items.append({"key": "trade:ragusa", "kind": "trade", "player": rp, "label": "Trade with Ragusa",
                      "mods": [["Squadrons at Ragusa", min(2, ns)]] if ns else [], "done": st["done"].get("trade:ragusa")})
    # The steps done on the map, which each player confirms so that everyone
    # sees where the winter stands: land units home (18.5), Naos and squadrons (18.7).
    for pl in _TM_PLAYERS:
        if pl not in seated:
            continue
        for kind, label in (("home", "Land units back home (18.5)"), ("fleet", "Naos and naval squadrons (18.7)")):
            key = f"{kind}:{pl}"
            items.append({"key": key, "kind": kind, "player": pl, "label": label, "done": st["done"].get(key)})
    for it in items:   # who has to act now (the roll, or placing the results)
        if "actor" not in it:
            it["actor"] = None if it.get("done") else it["player"]
        # 18.5: the Plague and militia dice are CASTLE's, never a player's to roll (the owner, 26 Dec 2026):
        # they wait only for the required events (18.1); a player is asked which units go, if there is a choice
        if it["kind"] in ("plague", "disband") and not it.get("done") and not it.get("pending"):
            it["actor"] = None
            it["auto_wait"] = True
        # 18.8 is rolled by CASTLE once every player has placed Naos and squadrons; until then nobody acts.
        if not st.get("auto_res") and it["kind"] in ("naval", "trade", "caravan_send", "caravan") \
                and not it.get("done") and not it.get("pending"):
            it["actor"] = None
            it["auto_wait"] = True
    return items


def tm_resources_pending(game: models.CastleGame) -> list:
    """The rolls still owed this winter, as (player, label)."""
    return [(it["player"], it["label"]) for it in tm_resources_items(game) if not it.get("done")]


def _tm_res_save(db: Session, game: models.CastleGame, st: dict) -> None:
    gv = dict(game.game_variables or {})
    gv["tm_resources"] = st
    _tm_save_gv(db, game, gv)


def _tm_res_move(db, game, colony, outcome, owner, uid, uname, to=None):
    """Move one resource off a settlement or caravan box: arrives (owner's
    Warehouse), plundered (the plunderer's), eliminated (to be dealt again)."""
    if outcome == "remains":
        _log(db, game.id, game.current_turn or 1, uid, uname, "tm_res_move",
             {"colony": colony, "outcome": "remains", "faction": owner})
        return
    target = _tm_res_player(game, to or owner) if outcome in ("arrives", "plundered") else None
    inst = _tm_colony_take_resource(db, game, colony, "in_hand" if target else "discarded", target, uid, uname,
                                    action_type="tm_res_move",
                                    extra_data={"outcome": outcome, "faction": owner, "to": (to or owner) if target else None},
                                    acting_faction=owner)
    if target is not None:
        _tm_reveal_resource(db, game, inst, to or owner, uid, uname)


def tm_event_happened(db: Session, game: models.CastleGame, natural_id: str) -> bool:
    """Whether the event of a card that leaves the game with it has happened, however (an impulse, a
    Headline, 18.1). A card only discarded (the fourth Headline, 10; from a hand) has not."""
    return _tm_card_in_state(db, game, natural_id, "removed")


def tm_fleet_flags(db: Session, game: models.CastleGame, player: str) -> dict:
    gv = game.game_variables or {}
    # 18.7: "on the turn that the Overseas Voyages event is played", its Winter included (18.1)
    from .undo_steps import live_lines
    forced = any((e.action_data or {}).get("card_natural_id") == "TM-028"
                 for e in live_lines(db, game.id, ("forced_card_played",), game.current_turn or 1))
    return {"tech": bool((((gv.get("tm_vp") or {}).get("flags") or {}).get(player) or {}).get("tech")),
            "overseas_turn": forced or _tm_event_played_this_turn(db, game, "TM-028"),
            "pilot": _tm_pilot_for(gv, game.current_turn or 1) == player}          # TM-075: no Navigation Check


def tm_winter_fleet(db: Session, game: models.CastleGame, player: str, plan: dict,
                    uid: Optional[int], uname: str) -> dict:
    """18.7 for one player: Naos, escorts, squadrons and naval leaders (ValueError if the plan is incomplete)."""
    from .games.tm import ocean_piracy as _op
    from .games.tm import winter_fleet as _wf
    from .games.tm.engagement_db import DbPort
    try:
        rep = _wf.apply(DbPort(db, game, uid, uname), player, plan, tm_fleet_flags(db, game, player))
    except _wf.Refused as e:
        raise ValueError(str(e))
    if rep["naos"] or rep["escorts"] or rep["fleets"] or rep["leaders"]:
        _log(db, game.id, game.current_turn or 1, uid, uname, "tm_winter_fleet", {"faction": player, **rep})
    _op.cargo_check(DbPort(db, game, uid, uname), player)      # 5.2: one that stays at sea damaged keeps one resource
    return rep


def tm_winter_home(db: Session, game: models.CastleGame, player: str, plan: dict,
                   uid: Optional[int], uname: str) -> dict:
    """18.5 for one player: land units and army leaders home (ValueError if the plan breaks a rule)."""
    from .games.tm import winter_home as _wh
    from .games.tm.engagement_db import DbPort
    try:
        rep = _wh.apply(DbPort(db, game, uid, uname), player, plan)
    except _wh.Refused as e:
        raise ValueError(str(e))
    if rep["moves"] or rep["eliminated"] or rep["leaders"] or rep.get("besiegers"):
        _log(db, game.id, game.current_turn or 1, uid, uname, "tm_winter_home", {"faction": player, **rep})
    return rep


def tm_resources_roll(db: Session, game: models.CastleGame, key: str, opts: dict,
                      uid: Optional[int], uname: str, auto: bool = False) -> dict:
    turn = game.current_turn or 1
    item = next((it for it in tm_resources_items(game) if it["key"] == key), None)
    if not item:
        raise ValueError("Nothing to roll there")
    if item.get("done") or item.get("pending"):
        raise ValueError("Already rolled this winter")
    ev = _tm_winter_event_open(game.game_variables or {})
    if ev and item["kind"] in ("plague", "disband", "home", "fleet"):
        raise ValueError(ev)
    # Rule 18 order, for each player: forced events, discard, Plague, militia,
    # units home, Naos and squadrons, resources, reveal.
    if not auto:
        if item.get("auto_wait") and item["kind"] not in ("plague", "disband"):
            raise ValueError("CASTLE rolls this by itself once every player has placed Naos and squadrons (18.7)")
        first = _tm_res_rules.first_due(tm_resources_items(game), item)
        if first:
            raise ValueError(f"First: {first['label']}")
    opts = opts or {}
    gv = game.game_variables or {}
    st = _tm_res_state(gv, turn)
    st = dict(st, turn=turn, done=dict(st.get("done") or {}), pending=dict(st.get("pending") or {}))
    roll2 = lambda: rng_for(db, game).dice(2, why=f"TM 18.8 {key}")
    res = {"key": key, "label": item["label"], "player": item["player"]}
    if item["kind"] == "home" and "plan" in opts:      # 18.5 on the server (games/tm/winter_home.py);
        res["home"] = tm_winter_home(db, game, item["player"], opts.get("plan") or {}, uid, uname)   # no plan: by hand
    if item["kind"] == "fleet" and "plan" in opts:     # 18.7 on the server (games/tm/winter_fleet.py);
        res["fleet"] = tm_winter_fleet(db, game, item["player"], opts.get("plan") or {}, uid, uname)   # no plan: placed by hand
    if item["kind"] == "algiers":
        _tm_algiers_close(db, game)
    if item["kind"] in ("home", "fleet", "algiers"):
        res["confirmed"] = True
        st["done"][key] = res
        _tm_res_save(db, game, st)
        _log(db, game.id, turn, uid, uname, "tm_winter_step_done", {"faction": item["player"], "label": item["label"]})
        if item["kind"] == "home":
            _tm_winter_step(db, game, "moriscos", uid, uname)      # the last turn has no replacements to wait for
        if item["kind"] == "fleet":
            _tm_auto_resources(db, game, uid, uname)
        return res
    if item["kind"] == "plague":
        pl = item["player"]
        dd = _tm_board_def()
        from .games.tm import engagement as _eng
        g2 = dict(game.game_variables or {})
        ms = [m for m in (g2.get("tm_markers") or []) if isinstance(m, dict)]
        spaces, manual, dear = {}, {}, {}
        quarantine = list(g2.get("tm_quarantine") or [])
        for sid, e in item["exposure"].items():
            dice = rng_for(db, game).dice(e["units"], why=f"TM 18.5 plague: {sid}")
            lost = dice.count(1)
            row = {"dice": dice, "lost": lost, "ill": []}
            if lost and (len(e["classes"]) == 1 or lost >= e["units"]):       # nothing to choose
                g3, more = _eng.remove_units({"tm_markers": ms}, sid, [{"cls": c, "n": min(n, lost)} for c, n in e["classes"].items()])
                ms = g3["tm_markers"]
                row["removed"] = lost
                if more:
                    row["extra"] = _eng.short_note(more)
            elif lost:
                manual[sid] = lost
                dear[sid] = _eng.dear_losses({"tm_markers": ms}, sid, [{"cls": c, "n": n} for c, n in e["classes"].items()], lost).get("dear")
            for lid in e["leaders"]:
                x = rng_for(db, game).die(why=f"TM 18.5 plague, leader {lid}")
                row.setdefault("leader_dice", {})[lid] = x
                if x == 1:
                    mk = next((m for m in ms if m.get("kind") == "leader" and m.get("id") == lid), None)
                    if mk is not None:
                        ms.remove(mk)
                    quarantine.append({"id": lid, "back": turn + 2,
                                       "power": (dd["leaders"].get(lid) or {}).get("power")})
                    row["ill"].append((dd["leaders"].get(lid) or {}).get("name", lid))
            spaces[sid] = row
        g2["tm_markers"] = ms
        g2["tm_quarantine"] = quarantine
        _tm_save_gv(db, game, g2)
        names = {k: (dd["spaces"].get(k) or {}).get("name", k) for k in spaces}
        res.update({"spaces": spaces, "names": names, "manual": manual, "back": turn + 2})
        if manual:
            st["pending"][key] = dict(res, left=[], colonies=[], dear={k: v for k, v in dear.items() if v})
        else:
            st["done"][key] = res
        _tm_res_save(db, game, st)
        _log(db, game.id, turn, uid, uname, "tm_plague_roll", dict(res, faction=pl))
        return res
    if item["kind"] == "disband":
        elig = item["eligible"]
        dice = rng_for(db, game).dice(item["count"], why=f"TM 18.5 militia: {key}")
        lost = sum(1 for x in dice if x == 1)
        res.update({"dice": dice, "lost": lost, "eligible": elig})
        if lost and len(item["choices"]) > 1 and lost < item["count"]:
            st["pending"][key] = dict(res, left=[], colonies=[],
                                      dear=_tm_militia_dear(_TmBoard(game, turn), item["player"], item["choices"], lost))
            _tm_res_save(db, game, st)
            _log(db, game.id, turn, uid, uname, "tm_militia_disband", dict(res, faction=item["player"], choose=True))
            return st["pending"][key]
        removed, extra = {}, []
        if lost:
            g2 = dict(game.game_variables or {})
            ms = [m for m in (g2.get("tm_markers") or []) if isinstance(m, dict)]
            b = _TmBoard(game, turn)
            left = lost
            for sid, n in elig.items():
                k = _tm_remove_militia(ms, item["player"], sid, min(n, left), b, extra=extra)
                if k:
                    removed[sid] = k
                left -= k
            g2["tm_markers"] = ms
            _tm_save_gv(db, game, g2)
        res["removed"] = removed
        if extra:
            res["extra"] = extra
        st["done"][key] = res
        _tm_res_save(db, game, st)
        _log(db, game.id, turn, uid, uname, "tm_militia_disband", dict(res, faction=item["player"],
             names={k: (_tm_board_def()["spaces"].get(k) or {}).get("name", k) for k in removed}))
        return res
    if item["kind"] == "discard":
        keep = {int(x) for x in (opts.get("keep") or []) if str(x).isdigit()}
        ids = [c["id"] for c in item["cards"] if c["id"] not in keep]
        for inst in db.query(models.CastleGameCardInstance).filter(models.CastleGameCardInstance.id.in_(ids or [-1])).all():
            inst.state = "discarded"
            inst.held_by_player_id = None
            inst.played_at = datetime.now(timezone.utc)
        db.flush()
        res.update({"discarded": len(ids), "kept": len(item["cards"]) - len(ids)})
        st["done"][key] = res
        _tm_res_save(db, game, st)
        _log(db, game.id, turn, uid, uname, "tm_resources_discarded", dict(res, faction=item["player"]))
        return res
    _tm_res_snapshot(db, game, st)
    if item["kind"] == "naval":
        dice = roll2()
        mods = list(item["mods"])
        subject = item["subject"]
        total = sum(dice) + sum(n for _, n in mods)
        cols = list(item["colonies"])
        results = _tm_res_rules.naval_results(total, subject, len(cols))
        res.update({"dice": dice, "mods": mods, "total": total, "subject": subject,
                    "plunderer": item["plunderer"] if subject else None, "results": results})
        rest = list(results)
        if "plundered" in rest:   # 18.8: the random plunder comes first
            rest.remove("plundered")
            c = rng_for(db, game).choice(cols, why="TM 18.8 plunder")
            cols.remove(c)
            _tm_res_move(db, game, c, "plundered", item["player"], uid, uname, to=item["plunderer"])
            res["plundered_from"] = c
        if item["fortress"] and len(set(rest)) > 1:
            st["pending"][key] = dict(res, left=rest, colonies=cols)
            _tm_res_save(db, game, st)
            _log(db, game.id, turn, uid, uname, "tm_resource_roll", dict(res, choose=True))
            return st["pending"][key]
        cols = rng_for(db, game).shuffled(cols, why="TM 18.8 resource return")
        for c, out in zip(cols, rest):
            _tm_res_move(db, game, c, out, item["player"], uid, uname)
        res["applied"] = dict(zip(cols, rest))
    elif item["kind"] == "caravan_send":
        options = item["options"]
        pick = opts.get("choice")
        if len(options) > 1 and pick is None:
            raise ValueError("Two caravans need the same space: choose which ones arrive")
        pick = int(pick or 0)
        if not 0 <= pick < len(options):
            raise ValueError("Not one of the options")
        plan = options[pick]
        for name, path in plan.items():
            if path:
                _tm_res_move(db, game, name, "arrives", "muslim", uid, uname)
        res.update({"plan": plan, "chosen": len(options) > 1,
                    "arrived": [n for n, p in plan.items() if p], "blocked": [n for n, p in plan.items() if not p]})
        st["done"][key] = res
        _tm_res_save(db, game, st)
        _log(db, game.id, turn, uid, uname, "tm_resource_roll", res)
        for it in tm_resources_items(game):     # Portugal or Spain roll for a blocked caravan: CASTLE does it
            if it["kind"] == "caravan" and not it.get("done") and not it.get("pending"):
                tm_resources_roll(db, game, it["key"], {}, uid, uname, auto=True)
        return res
    elif item["kind"] == "caravan":
        name = item["caravan"]
        dice = roll2()
        total = sum(dice)
        out = _tm_res_rules.caravan_outcome(total)
        res.update({"blocked": True, "dice": dice, "total": total, "interceptor": item["interceptor"], "results": [out]})
        if out == "choice":
            st["pending"][key] = dict(res, left=["eliminated", "remains"], colonies=[name])
            _tm_res_save(db, game, st)
            _log(db, game.id, turn, uid, uname, "tm_resource_roll", dict(res, choose=True))
            return st["pending"][key]
        _tm_res_move(db, game, name, out, "muslim", uid, uname, to=item["interceptor"])
        res["applied"] = {name: out}
    else:
        k = key.split(":", 1)[1]
        mods = list(item["mods"])
        if k == "france_ns":
            n = max(0, min(4, int(opts.get("improvements") if opts.get("improvements") is not None else item["improvements"])))
            g2 = dict(game.game_variables or {})
            g2["tm_ns_improvements"] = n
            _tm_save_gv(db, game, g2)
            if n and item["etaples"]:
                mods.append(["Trade improvements", n])
            elif n:
                res["note"] = "the improvements count only after the Treaty of Etaples"
        if k == "mesta":
            res["mesta_paths"] = item.get("mesta_paths")
        times = 2 if k == "mesta" and (opts.get("brittany") if opts.get("brittany") is not None else item["brittany"]) else 1
        rolls, won = [], 0
        for _ in range(times):
            dice = rng_for(db, game).dice(1, why="TM 18.8 Ragusa") if k == "ragusa" else roll2()
            total = sum(dice) + sum(n for _, n in mods)
            got = _tm_res_rules.trade_gain(k, total)
            rolls.append({"dice": dice, "total": total, "got": got})
            won += got
        pl = _tm_res_player(game, item["player"])
        drew = 0
        for _ in range(won):
            try:
                got = draw_card(db, game, pl, uid, uname, deck_type="naval")
                drew += 1
                _tm_reveal_resource(db, game, got, item["player"], uid, uname)
            except ValueError:
                break
        res.update({"mods": mods, "rolls": rolls, "won": won, "drew": drew})
    st["done"][key] = res
    _tm_res_save(db, game, st)
    _log(db, game.id, turn, uid, uname, "tm_resource_roll", res)
    return res


def tm_resources_assign(db: Session, game: models.CastleGame, key: str, assign: dict,
                        uid: Optional[int], uname: str) -> dict:
    """The owner with a fortress in the zone places the results (18.8); the
    Muslim player chooses for a blocked caravan on 9 or more; the units lost to the
    Plague, {space: {class: n}} (18.5), and the militia that disband."""
    turn = game.current_turn or 1
    gv = game.game_variables or {}
    st = _tm_res_state(gv, turn)
    st = dict(st, turn=turn, done=dict(st.get("done") or {}), pending=dict(st.get("pending") or {}))
    p = st["pending"].get(key)
    if not p:
        raise ValueError("No choice is waiting there")
    left, cols = list(p["left"]), list(p["colonies"])
    if key.startswith("plague:"):
        res = {k: v for k, v in p.items() if k not in ("left", "colonies", "dear")}
        res["confirmed"] = True
        res["spaces"] = _tm_plague_losses(db, game, key.split(":", 1)[1], res, assign or {})
        st["pending"].pop(key, None)
        st["done"][key] = res
        _tm_res_save(db, game, st)
        _log(db, game.id, turn, uid, uname, "tm_plague_removed", {"faction": key.split(":", 1)[1],
             "manual": {res["names"].get(k, k): " ".join(str(x) for x in (res["spaces"].get(k, {}).get("what") or n,
                                                                         res["spaces"].get(k, {}).get("extra")) if x)
                        for k, n in (res.get("manual") or {}).items()}})
        _tm_auto_disband(db, game, key.split(":", 1)[1], uid, uname)
        return res
    if key.startswith("disband:"):
        pl = key.split(":", 1)[1]
        b = _TmBoard(game, turn)
        elig = _tm_militia_eligible(b, pl)
        need = min(int(p["lost"]), sum(elig.values()))     # a moderator's correction since the roll (see above)
        want = {k: int(v or 0) for k, v in (assign or {}).items() if int(v or 0) > 0}       # space, or space|power
        there, per, by = _tm_militia_there(b, pl), {}, {}
        for k, v in want.items():
            sid, _x, q = k.partition("|")
            per[sid] = per.get(sid, 0) + v
            if q:
                by.setdefault(sid, {})[q] = v
        if sum(want.values()) != need or any(sid not in elig or v > elig[sid] for sid, v in per.items()) \
                or any(set(gone) - set(there[sid][0]) or not _tm_militia_spares(b, *there[sid], gone) for sid, gone in by.items()):
            raise ValueError(f"Choose {need} militia among the ones that could disband")
        g2 = dict(game.game_variables or {})
        ms = [m for m in (g2.get("tm_markers") or []) if isinstance(m, dict)]
        removed, extra = {}, []
        for k, n in want.items():
            sid, _x, q = k.partition("|")
            removed[sid] = removed.get(sid, 0) + _tm_remove_militia(ms, pl, sid, n, b, power=q or None, extra=extra)
        g2["tm_markers"] = ms
        _tm_save_gv(db, game, g2)
        res = {k: v for k, v in p.items() if k not in ("left", "colonies", "dear")}
        res.update(removed=removed, chosen=True, **({"extra": extra} if extra else {}))
        st = dict(_tm_res_state(game.game_variables or {}, turn), turn=turn)
        st["done"] = dict(st.get("done") or {}, **{key: res})
        st["pending"] = {k: v for k, v in (st.get("pending") or {}).items() if k != key}
        _tm_res_save(db, game, st)
        _log(db, game.id, turn, uid, uname, "tm_militia_disband", dict(res, faction=pl,
             names={k: (_tm_board_def()["spaces"].get(k) or {}).get("name", k) for k in removed}))
        return res
    if key.startswith("caravan:"):
        ch = (assign or {}).get(cols[0])
        if ch not in left:
            raise ValueError("Choose eliminated or remains")
        _tm_res_move(db, game, cols[0], ch, "muslim", uid, uname)
        applied = {cols[0]: ch}
    else:
        want = [(assign or {}).get(c) for c in cols]
        if sorted(want) != sorted(left):
            raise ValueError("Give each resource one of the results: " + ", ".join(left))
        for c, out in zip(cols, want):
            _tm_res_move(db, game, c, out, p["player"], uid, uname)
        applied = dict(zip(cols, want))
    res = {k: v for k, v in p.items() if k not in ("left", "colonies")}
    res["applied"] = applied
    res["chosen"] = True
    st["pending"].pop(key, None)
    st["done"][key] = res
    _tm_res_save(db, game, st)
    _log(db, game.id, turn, uid, uname, "tm_resource_assigned", res)
    return res


def _tm_plague_losses(db: Session, game: models.CastleGame, pl: str, res: dict, assign: dict) -> dict:
    """18.5: "For each roll of “1”, eliminate one unit of your choice from that space": the classes
    chosen in each space off the map. Returns res["spaces"] with what was lost."""
    from .games.tm import engagement as _eng
    exp = _tm_plague_exposure(_TmBoard(game, game.current_turn or 1), pl)
    gv = dict(game.game_variables or {})
    spaces = {k: dict(v) for k, v in res["spaces"].items()}
    for sid, lost in (res.get("manual") or {}).items():
        have = (exp.get(sid) or {}).get("classes") or {}
        need = min(int(lost), sum(have.values()))          # a moderator's correction since the roll
        want = {c: int(n or 0) for c, n in (assign.get(sid) or {}).items() if int(n or 0) != 0}
        if sum(want.values()) != need or any(n < 0 or n > have.get(c, 0) for c, n in want.items()):
            raise ValueError(f"The Plague in {res['names'].get(sid, sid)}: choose the {need} unit{'s' if need != 1 else ''} lost")
        picks = [{"cls": c, "n": n} for c, n in want.items()]
        if picks:
            spaces[sid]["what"] = _eng.describe(gv, sid, picks)
            gv, more = _eng.remove_units(gv, sid, picks)
            if more:
                spaces[sid]["extra"] = _eng.short_note(more)
        spaces[sid]["removed"] = need
    _tm_save_gv(db, game, gv)
    return spaces


def tm_resources_by_hand(db: Session, game: models.CastleGame, key: str, uid: Optional[int], uname: str) -> None:
    turn = game.current_turn or 1
    item = next((it for it in tm_resources_items(game) if it["key"] == key), None)
    if not item:
        raise ValueError("Nothing to roll there")
    if item["kind"] == "algiers":
        _tm_algiers_close(db, game)
    gv = game.game_variables or {}
    st = _tm_res_state(gv, turn)
    st = dict(st, turn=turn, done=dict(st.get("done") or {}), pending=dict(st.get("pending") or {}))
    st["pending"].pop(key, None)
    st["done"][key] = {"key": key, "label": item["label"], "player": item["player"], "by_hand": True}
    _tm_res_save(db, game, st)
    _log(db, game.id, turn, uid, uname, "tm_resource_by_hand", {"label": item["label"], "player": item["player"]})
    if item["kind"] == "plague":
        _tm_auto_disband(db, game, item["player"], uid, uname)
    if item["kind"] == "fleet":
        _tm_auto_resources(db, game, uid, uname)



# ── TM Winter, run by CASTLE ────────────────────────────────────────────────
# The moment the last player passes, CASTLE resolves what needs no choice, in
# the order of rule 18: the forced events (18.1), unused resources discarded
# (18.3), the Plague dice (18.5) and the militia dice (18.5). The players then
# only make the choices and the map moves; once all have placed their Naos and
# squadrons (18.7) CASTLE rolls the resource return and the trade (18.8) and
# reveals what arrives.
_TM_RES_UNITS = {"muslim": "north_africa", "portugal": "portugal", "spain": "castile", "france": "france"}


def tm_winter_start(db: Session, game: models.CastleGame, uid: Optional[int], uname: str) -> bool:
    """Safe to call after any pass: does nothing unless every player has passed
    and the Winter has not started yet. A failure is logged and rolled back, so
    that it never prevents a player from passing."""
    if game.game_type_code != "tm":
        return False
    try:
        with db.begin_nested():
            return _tm_winter_start(db, game, uid, uname)
    except Exception as exc:   # noqa: BLE001
        db.expire(game)
        _log(db, game.id, game.current_turn or 1, uid, uname, "tm_winter_start_failed", {"error": str(exc)[:300]})
        return False


def _tm_winter_start(db: Session, game: models.CastleGame, uid: Optional[int], uname: str) -> bool:
    gv = dict(game.game_variables or {})
    if game.game_type_code != "tm" or not (gv.get("tm_board") and isinstance(gv.get("tm_markers"), list)):
        return False
    turn = game.current_turn or 1
    if gv.get("tm_winter_started_turn") == turn:
        return False
    confirmed = [p for p in game.players if p.status == "confirmed" and p.faction != "moderator"]
    if not confirmed or not all(p.passed_current_turn for p in confirmed):
        return False
    if tm_question_open(gv, turn):                   # 11.1: the last card's event or battle first (tm_phase_settle)
        return False
    from .commands import reread_for_write
    if reread_for_write(db):                         # from a page that only looks: the state may be older than the last command
        return _tm_winter_start(db, game, uid, uname)
    gv["tm_winter_started_turn"] = turn
    _tm_save_gv(db, game, gv)
    _log(db, game.id, turn, uid, uname, "tm_winter_started", {"turn": turn})
    # 18.1 the forced events (TM-025 Boabdil's conditions are read from the map)
    algiers = gv.get("tm_algiers_due") == turn          # applied before the Winter, by the moderator
    if gv.get("forced_events_applied_turn") != turn:
        algiers = _tm_process_forced_cards(db, game, turn, uid, uname)
        gv = dict(game.game_variables or {})
        gv["forced_events_applied_turn"] = turn
        _tm_save_gv(db, game, gv)
    st = _tm_res_state(game.game_variables or {}, turn)
    st = dict(st, turn=turn, done=dict(st.get("done") or {}), pending=dict(st.get("pending") or {}), started=True)
    if algiers and any(p.faction == "muslim" for p in confirmed):
        st["algiers"] = True
    # 18.3 every resource still in a hand was not spent in the Action Phase
    for f, cards in _tm_hand_resources(db, game).items():
        for inst in cards:
            inst.state = "discarded"
            inst.held_by_player_id = None
            inst.played_at = datetime.now(timezone.utc)
        db.flush()
        st["done"][f"discard:{f}"] = {"key": f"discard:{f}", "label": "Discard unused resources (18.3)",
                                     "player": f, "discarded": len(cards), "kept": 0, "auto": True}
        _log(db, game.id, turn, uid, uname, "tm_resources_discarded", {"faction": f, "discarded": len(cards), "auto": True})
    _tm_res_save(db, game, st)
    # 18.4 the Loaned markers off now, so that 18.7 sends the squadrons to their owners' ports
    # ("not to a port controlled by the power to which they have been on loan"); the audit of
    # 17 Dec 2026 found them left in the borrower's port, the loans ended only at the Winter's close
    from .games.tm import deals as _TD
    gv4 = dict(game.game_variables or {})
    ms4 = [dict(m) for m in gv4.get("tm_markers") or [] if isinstance(m, dict)]
    back = _TD.end_loans(ms4)
    if back:
        gv4["tm_markers"] = ms4
        _tm_save_gv(db, game, gv4)
        _log(db, game.id, turn, uid, uname, "tm_loans_ended", {"turn": turn, "squadrons": back})
    # 18.5 the Plague dice, then the militia dice (after a Plague choice, when it is made);
    # not while a required event of 18.1 waits for a player's answer (tm_winter_resume)
    if _tm_winter_event_open(game.game_variables or {}):
        st = dict(_tm_res_state(game.game_variables or {}, turn), turn=turn, await_events=True)
        _tm_res_save(db, game, st)
        tm_winter_cp(db, game, "muslim")                # 18.1: the 6 CP of the Algiers Regency, if it came now
        return True
    _tm_winter_dice(db, game, uid, uname)
    return True


def _tm_winter_event_open(gv: dict) -> Optional[str]:
    """18: "in this order", 18.1 first: why the steps after it wait, if they do: a required event still
    to answer, the naval battle of a war it began (9.4: "an immediate naval battle"), or the 6 CP of
    the Algiers Regency with whatever they left open. Not the question of a damaged Nao (18.7), which
    comes after those steps."""
    from .games.tm import events as _tm_events, naval as _nv, open_questions as _oq
    ask = [x for x in [_tm_events.pending(gv)] + list(gv.get("tm_event_queue") or [])
           if isinstance(x, dict) and x.get("nid") != _tm_events.CARGO_NID]
    if ask:
        return f"First: the Winter's required event {ask[0].get('name') or ask[0].get('nid')} (18.1)"
    turn = gv.get("tm_winter_started_turn")
    q = _oq.first(gv, turn, skip=(_oq.EVENT,))
    if q:
        return q["text"]
    if _nv.outbreak_waits(gv, turn or 1):
        return _oq.SEA_BATTLE_TEXT
    return "First: the Winter's required event Algiers Regency (18.1)" if _tm_algiers_open(gv) else None


def _tm_winter_dice(db: Session, game: models.CastleGame, uid: Optional[int], uname: str) -> None:
    _tm_winter_step(db, game, "orders", uid, uname)                 # 18.2, right after 18.1
    for it in tm_resources_items(game):
        if it["kind"] == "plague" and not it.get("done") and not it.get("pending"):
            tm_resources_roll(db, game, it["key"], {}, uid, uname, auto=True)
    for f in _TM_PLAYERS:
        _tm_auto_disband(db, game, f, uid, uname)


def tm_winter_resume(db: Session, game: models.CastleGame) -> bool:
    """After every write (castle/derived.py): once the Winter's required events (18.1) are
    answered, the Plague and militia dice it held back. The audit of 16 Dec 2026 rolled the
    French militia before the Treaty of Etaples was answered; the event then put Casanove
    in Bayonne, and two militia rolled for could no longer disband."""
    if game.game_type_code != "tm":
        return False
    gv = game.game_variables or {}
    turn = game.current_turn or 1
    st = _tm_res_state(gv, turn)
    if gv.get("tm_winter_started_turn") != turn or _tm_winter_event_open(gv):
        return False
    if not st.get("await_events"):
        # dice still owed for any other reason (a correction on the map, a game from before 26 Dec 2026,
        # when a player had to press a button for them): CASTLE rolls them now
        owed = st.get("started") and any(it["kind"] in ("plague", "disband") and it.get("auto_wait") for it in tm_resources_items(game))
        if owed:
            _tm_winter_dice(db, game, None, "system")
        return bool(owed)
    st = dict(st, turn=turn)
    st.pop("await_events", None)
    _tm_res_save(db, game, st)
    _tm_winter_dice(db, game, None, "system")
    return True


def _tm_auto_disband(db: Session, game: models.CastleGame, faction: str, uid: Optional[int], uname: str) -> None:
    if _tm_winter_event_open(game.game_variables or {}):
        return            # 18.1's required events first (tm_winter_resume rolls them after)
    items = {it["key"]: it for it in tm_resources_items(game)}
    pl = items.get(f"plague:{faction}")
    if pl and not pl.get("done"):
        return            # the Plague losses first (18.5)
    it = items.get(f"disband:{faction}")
    if it and not it.get("done") and not it.get("pending"):
        tm_resources_roll(db, game, it["key"], {}, uid, uname, auto=True)


def _tm_auto_resources(db: Session, game: models.CastleGame, uid: Optional[int], uname: str) -> None:
    """18.8 once every player has placed Naos and squadrons (18.7)."""
    turn = game.current_turn or 1
    st = _tm_res_state(game.game_variables or {}, turn)
    if st.get("auto_res"):
        return
    items = tm_resources_items(game)
    if any(it["kind"] == "fleet" and not it.get("done") for it in items):
        return
    st = dict(st, turn=turn, done=dict(st.get("done") or {}), pending=dict(st.get("pending") or {}), auto_res=True)
    _tm_res_save(db, game, st)
    _log(db, game.id, turn, uid, uname, "tm_resources_auto", {"turn": turn})
    for it in tm_resources_items(game):
        if it.get("done") or it.get("pending"):
            continue
        if it["kind"] in ("naval", "trade") or (it["kind"] == "caravan_send" and len(it.get("options") or []) <= 1):
            tm_resources_roll(db, game, it["key"], {}, uid, uname, auto=True)


def _tm_resource_arrives(db: Session, game: models.CastleGame, inst, faction: str,
                         uid: Optional[int], uname: str) -> None:
    """6.3: a resource that reaches a Warehouse outside the Winter (an event, a Sack...) is
    revealed as in 18.8, and a card draw is made at once."""
    turn = game.current_turn or 1
    _tm_reveal_resource(db, game, inst, faction, uid, uname,
                        now=(game.game_variables or {}).get("tm_winter_started_turn") != turn)


def _tm_reveal_resource(db: Session, game: models.CastleGame, inst, faction: str,
                        uid: Optional[int], uname: str, now: bool = False) -> None:
    """Reveal a resource as it reaches a Warehouse in Winter (18.8): VP onto the
    player's card, a card draw as a +1 Card marker for next turn, units to a
    controlled home space (key, fortified, strategic, then unfortified); CP stay
    in the hand for next turn."""
    import re as _re
    if inst is None or faction not in _TM_PLAYERS:
        return
    name = (inst.card.name or "").strip()
    turn = game.current_turn or 1
    info = {"faction": faction, "card": name}
    m = _re.match(r"^\+(\d+)\s*VP", name)
    if m:
        n = int(m.group(1))
        gv = dict(game.game_variables or {})
        _tm_add_vp(gv, faction, [{"type": None, "label": f"Resource: {name}", "vp": n}])
        _tm_save_gv(db, game, gv)
        inst.state, inst.held_by_player_id = "removed", None
        info["effect"] = f"+{n} VP"
    elif name.lower().startswith("draw card") and now:
        # outside the Winter the card is drawn at once (6.3)
        inst.state, inst.held_by_player_id = "discarded", None
        pl = _tm_res_player(game, faction)
        try:
            drawn = draw_card(db, game, pl, uid, uname, "main") if pl else None
            info["effect"] = "a card drawn" if drawn else "no card left to draw"
        except ValueError:
            info["effect"] = "no card left to draw"
    elif name.lower().startswith("draw card"):
        gv = dict(game.game_variables or {})
        tv = dict(gv.get("tm_vp") or {})
        cards = dict(tv.get("cards") or {})
        cards[faction] = list(cards.get(faction) or []) + [{"sign": 1, "note": "Resource: draw a card", "perm": False}]
        tv["cards"] = cards
        gv["tm_vp"] = tv
        _tm_save_gv(db, game, gv)
        inst.state, inst.held_by_player_id = "discarded", None
        info["effect"] = "+1 Card marker"
    else:
        m = _re.match(r"^(\d+)\s+(Regular|Militias?|Cavalry)", name, _re.I)
        if not m:
            return          # CP: stays in the hand
        n, kind = int(m.group(1)), m.group(2).lower()
        pw = _TM_RES_UNITS[faction]
        d = _tm_board_def()
        b = _TmBoard(game, turn)
        rank = {"key": 0, "fortified": 1, "strategic": 2, "simple": 3}
        units = {}
        for mk in b.markers:
            if mk.get("kind") == "unit" and (d["catalog"].get(mk.get("ctype")) or {}).get("power") == pw:
                units[mk.get("space")] = units.get(mk.get("space"), 0) + int(mk.get("v") or 1)
        kind_of = lambda sid, sp: "key" if _tm_is_key(sid) else sp.get("type")       # Paris: a French home key (20.7)
        spots = sorted((rank.get(kind_of(sid, sp), 4), -units.get(sid, 0), sid) for sid, sp in b.spaces.items()
                       if pw in b.homes(sid) and b.controller(sid) == pw)
        # never under siege, in Unrest or beside enemy units without asking
        from .games.tm.actions import _enemy_in
        g0 = game.game_variables or {}
        bad = set(g0.get("tm_sieges") or {}) | {mk.get("space") for mk in b.markers
                                                if mk.get("kind") == "status" and mk.get("type") in ("unrest", "plague")}
        if pw != "nasrid":
            bad |= {mk.get("space") for mk in b.markers if mk.get("kind") == "piece" and mk.get("type") == "moriscos_up"}
        held = bool(spots)
        spots = [x for x in spots if x[2] not in bad and not _enemy_in(g0, x[2], faction, pw)]
        inst.state, inst.held_by_player_id = "discarded", None
        if not spots:
            info["effect"] = ("not placed: every controlled home space is under siege, in Unrest or with Plague (the moderator places them)"
                              if held else "lost: no controlled home space")
        else:
            where = spots[0][2]
            gv = dict(game.game_variables or {})
            ms = [x for x in (gv.get("tm_markers") or []) if isinstance(x, dict)]
            placed = 0
            for _ in range(n):
                nxt = _tm_add_unit(ms, pw, kind, where)
                if nxt is None:
                    break
                ms = nxt
                placed += 1
            gv["tm_markers"] = ms
            if placed:            # the owner chooses among the spaces of the best kind (his ruling of 25 Dec 2026)
                from .games.tm import placement as _pl
                cls = f"{pw}|" + ("cav|" if kind.startswith("cav") else "inf|M" if kind.startswith("mil") else "inf|R")
                _pl.ask(gv, faction, pw, None, where, [x[2] for x in spots if x[0] == spots[0][0]], {cls: placed}, why="resource")
            _tm_save_gv(db, game, gv)
            info["space"] = (d["spaces"].get(where) or {}).get("name", where)
            info["effect"] = f"{placed} {kind} placed" + ("" if placed == n else f" ({n - placed} lost: none left in the pool)")
    db.flush()
    _log(db, game.id, turn, uid, uname, "tm_resource_revealed", info)


# ── TM HC play limit ────────────────────────────────────────────────────────
# Each faction may only play 2 Home Cards per turn; the moment they play the
# 2nd, any remaining regular HC in their hand is auto-discarded. Bula Papal
# (papacy HC) is exempt — it neither counts toward the limit nor gets
# auto-discarded. Exceptions to the 2-HC cap:
#   - Spain: always plays all 3 HCs.
#   - France: after Catalans surrender, France only holds 2 HCs anyway.
#   - Portugal: after Beltranejos surrender, Portugal only holds 2 HCs.
#   - Portugal: once the Peace of Alcaçovas is signed (20.4, "from this point on"), may play all 3.
def _tm_hc_limit_applies(gv: dict, faction: str) -> bool:
    """Return True if this TM faction is capped at 2 HCs per turn."""
    if faction == "spain":
        return False
    if faction == "france" and gv.get("catalans_surrender"):
        return False
    if faction == "portugal":
        from .games.tm.diplomacy import alcacovas_signed
        if gv.get("beltranejos_surrender") or alcacovas_signed(gv):
            return False
    return True


def _tm_note_hc_play(
    db: Session, game: models.CastleGame, faction: Optional[str],
    turn: int, user_id: Optional[int], user_name: str,
    card: models.CastleCard,
) -> None:
    """Called every time a TM HC is 'played' (ops, event, headline, support).
    Bumps the per-turn counter and, when it reaches 2, auto-discards any
    remaining non-Bula HC in the faction's hand — subject to the exceptions
    in _tm_hc_limit_applies. Bula Papal plays do not count and never trigger
    an auto-discard."""
    if game.game_type_code != "tm" or not faction:
        return
    if card.home_card_faction == "papacy":
        return  # Bula Papal is exempt from the counter
    gv = dict(game.game_variables or {})
    played = dict(gv.get("tm_hc_played_this_turn") or {})
    count = int(played.get(faction, 0)) + 1
    played[faction] = count
    gv["tm_hc_played_this_turn"] = played
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()

    if count < 2 or not _tm_hc_limit_applies(gv, faction):
        return

    player = db.query(models.CastleGamePlayer).filter(
        models.CastleGamePlayer.game_id == game.id,
        models.CastleGamePlayer.faction == faction,
        models.CastleGamePlayer.status == "confirmed",
    ).first()
    if not player:
        return
    remaining = (
        db.query(models.CastleGameCardInstance)
        .filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.state == "in_hand",
            models.CastleGameCardInstance.held_by_player_id == player.id,
        )
        .all()
    )
    for inst in remaining:
        c = inst.card
        if not _is_home(c) or c.home_card_faction == "papacy":
            continue
        inst.state = "discarded"
        inst.played_at = datetime.now(timezone.utc)
        db.flush()
        _log(db, game.id, turn, user_id, user_name, "tm_hc_auto_discarded", {
            "faction": faction,
            "card_name": c.name,
            "card_natural_id": c.card_natural_id,
        }, card_instance_id=inst.id)

TM_OCEAN_NAMES = {
    "ocean_1": "Ocean 1 — W. Africa",
    "ocean_2": "Ocean 2 — C. Africa",
    "ocean_3": "Ocean 3 — S. Africa",
    "ocean_4": "Ocean 4 — E. Africa",
    "ocean_5": "Ocean 5 — India",
    "ocean_6": "Ocean 6 — Far East",
    "ocean_7": "Ocean 7 — Caribbean",
    "ocean_8": "Ocean 8 — Brazil",
}


def _tm_init_colonies(game: models.CastleGame) -> None:
    """Seed game_variables.colonies with empty colony state. Called once at
    start_game. Does NOT draw resources — the auto-refill handles that."""
    gv = dict(game.game_variables or {})
    colonies = {}
    for name, meta in TM_COLONIES.items():
        owner = TM_CARAVAN_INITIAL_OWNERS.get(name, "none")
        colonies[name] = {
            "type": meta["type"],
            "ocean": meta["ocean"],
            "owner": owner,
            "resource_id": None,
        }
    gv["colonies"] = colonies
    game.game_variables = gv


def _tm_refill_colonies(
    db: Session, game: models.CastleGame, turn: int,
    user_id: Optional[int], user_name: str,
) -> None:
    """Auto-refill every colony that has an owner but no resource. Draws from
    the naval deck for ocean colonies, caravan deck for caravan slots."""
    if game.game_type_code != "tm":
        return
    gv = dict(game.game_variables or {})
    colonies = gv.get("colonies", {})
    changed = False
    # By name, not in the order the keys happen to be in: that order is not
    # part of the game (a board save may rewrite it, a snapshot sorts it), and
    # each colony takes the next card of the deck in turn.
    for colony_name, col in sorted(colonies.items()):
        if col.get("owner", "none") == "none":
            continue
        if col.get("resource_id") is not None:
            # Already has a resource — check it still exists
            inst = db.query(models.CastleGameCardInstance).filter(
                models.CastleGameCardInstance.id == col["resource_id"],
                models.CastleGameCardInstance.state == "on_colony",
            ).first()
            if inst:
                continue
            # Card was moved away; clear stale reference
            col["resource_id"] = None
        deck_type = col.get("type", "naval")
        drawn = (
            _lock_deck_rows(
                db.query(models.CastleGameCardInstance)
                .filter(
                    models.CastleGameCardInstance.game_id == game.id,
                    models.CastleGameCardInstance.deck_type == deck_type,
                    models.CastleGameCardInstance.state == "in_deck",
                )
                .order_by(models.CastleGameCardInstance.draw_order.asc().nullslast(),
                  models.CastleGameCardInstance.id)
            )
            .first()
        )
        if not drawn:
            continue
        # Resolve owner to player
        owner_player = db.query(models.CastleGamePlayer).filter(
            models.CastleGamePlayer.game_id == game.id,
            models.CastleGamePlayer.faction == col["owner"],
            models.CastleGamePlayer.status == "confirmed",
        ).first()
        drawn.state = "on_colony"
        drawn.held_by_player_id = owner_player.id if owner_player else None
        drawn.drawn_at = datetime.now(timezone.utc)
        db.flush()
        col["resource_id"] = drawn.id
        changed = True
        _log(db, game.id, turn, user_id, user_name, "colony_refill", {
            "colony": colony_name,
            "faction": col["owner"],
            "card_name": drawn.card.name,
            "auto": True,
        }, card_instance_id=drawn.id)
    if changed:
        gv["colonies"] = colonies
        game.game_variables = gv
        from sqlalchemy.orm.attributes import flag_modified
        flag_modified(game, "game_variables")
        db.flush()


def tm_draw_cp_resource(
    db: Session, game: models.CastleGame, player: models.CastleGamePlayer,
    turn: int, user_id: Optional[int], user_name: str,
    reason: Optional[str] = None, reshuffle: bool = True, deck_type: str = "naval",
):
    """Draw naval resources (or caravan ones: Morisco Uprising) until one that awards CP
    comes up (8.4, 18.8). The others are shown in the log and go back to the reserve (the
    bottom of the pool, reshuffled afterwards). The CP one goes to the
    player's Warehouse. Returns (instance or None, skipped names)."""
    from sqlalchemy import func
    pool = lambda: db.query(models.CastleGameCardInstance).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleGameCardInstance.deck_type == deck_type,
        models.CastleGameCardInstance.state == "in_deck",
    )
    skipped = []
    drawn = None
    has_cp = pool().join(models.CastleCard).filter(models.CastleCard.ops_value > 0).count() > 0
    for _ in range(pool().count() if has_cp else 0):
        inst = _lock_deck_rows(
            pool().order_by(models.CastleGameCardInstance.draw_order.asc().nullslast(),
                  models.CastleGameCardInstance.id)
        ).first()
        if not inst:
            break
        if (inst.card.ops_value or 0) > 0:
            inst.state = "in_hand"
            inst.held_by_player_id = player.id
            inst.drawn_at = datetime.now(timezone.utc)
            db.flush()
            drawn = inst
            break
        skipped.append(inst.card.name)
        _log(db, game.id, turn, user_id, user_name, "draw_cp_resource_skip", {
            "faction": player.faction, "card_name": inst.card.name,
            "card_natural_id": inst.card.card_natural_id,
        }, card_instance_id=inst.id)
        bottom = pool().with_entities(func.max(models.CastleGameCardInstance.draw_order)).scalar() or 0
        inst.draw_order = bottom + 1
        db.flush()
    data = {"faction": player.faction, "skipped": [f"{n} (0 CP)" for n in skipped]}
    if reason:
        data["reason"] = reason
    if drawn:
        _log(db, game.id, turn, user_id, user_name, "draw_cp_resource", data, card_instance_id=drawn.id)
        if reshuffle:
            reshuffle_deck(db, game, user_id, user_name, deck_type=deck_type)
    else:
        _log(db, game.id, turn, user_id, user_name, "draw_cp_resource_failed", data)
    return drawn, skipped


def _tm_dungeon_cp_resources(
    db: Session, game: models.CastleGame, turn: int,
    user_id: Optional[int], user_name: str,
) -> dict:
    """8.4, last paragraph: for each leader still in a player's dungeon,
    that player draws a CP resource. Once per turn."""
    gv = dict(game.game_variables or {})
    if game.game_type_code != "tm" or gv.get("tm_dungeon_cp_turn") == turn:
        return {}
    ms = gv.get("tm_markers") if isinstance(gv.get("tm_markers"), list) else []
    d = _tm_board_def()
    out = {}
    for f in _TM_PLAYERS:
        captives = [m for m in ms if isinstance(m, dict) and m.get("kind") == "leader"
                    and m.get("space") == f"dungeon.{f}"]
        if not captives:
            continue
        pl = _tm_res_player(game, f)
        if not pl:
            continue
        got = []
        for m in captives:
            lname = (d["leaders"].get(m.get("id")) or {}).get("name", m.get("id"))
            inst, _sk = tm_draw_cp_resource(db, game, pl, turn, user_id, user_name,
                                            reason=f"{lname} in the dungeon (8.4)", reshuffle=False)
            if inst:
                got.append(inst.card.name)
        out[f] = got
    if out:
        reshuffle_deck(db, game, user_id, user_name, deck_type="naval")
    gv = dict(game.game_variables or {})
    gv["tm_dungeon_cp_turn"] = turn
    _tm_save_gv(db, game, gv)
    return out


def _resolve_actor_faction(
    db: Session, game: models.CastleGame,
    user_id: Optional[int],
    prefer_faction: Optional[str] = None,
) -> Optional[str]:
    """Return the faction to attribute an action to for log/push output.

    Priority:
      1. The explicit `prefer_faction` (e.g. the ?faction=… the frontend
         sends when the acting user controls multiple roles) — that's
         the seat the user is currently playing.
      2. The user's moderator seat, when they have one — otherwise a
         mod's action gets misattributed to whichever regular faction
         they also happen to hold.
      3. Any confirmed non-moderator seat they hold as a final fallback
         (single-role case where the frontend doesn't bother passing
         ?faction=).
    """
    if prefer_faction:
        return prefer_faction
    if not user_id:
        return None
    seats = db.query(models.CastleGamePlayer).filter(
        models.CastleGamePlayer.game_id == game.id,
        models.CastleGamePlayer.user_id == user_id,
        models.CastleGamePlayer.status == "confirmed",
    ).all()
    if not seats:
        return None
    mod_seat = next((p for p in seats if p.faction == "moderator"), None)
    if mod_seat:
        return "moderator"
    return seats[0].faction


def tm_set_colony_owner(
    db: Session, game: models.CastleGame,
    colony_name: str, new_owner: str,
    user_id: int, user_name: str,
    acting_faction: Optional[str] = None,
    refill: bool = True,
) -> dict:
    """Set colony owner. If the colony is empty, auto-refill (refill False: a settlement taken by a
    card gets its next resource in the Card Draw Phase, 8; the owner's ruling of 26 Dec 2026)."""
    gv = dict(game.game_variables or {})
    colonies = dict(gv.get("colonies", {}))
    col = colonies.get(colony_name)
    if not col:
        raise ValueError(f"Unknown colony: {colony_name}")
    meta = TM_COLONIES.get(colony_name, {})
    if colony_name in TM_CARAVAN_LOCKED:
        raise ValueError(f"{colony_name} ownership is fixed and cannot be changed manually")
    if meta.get("type") == "caravan" and new_owner not in TM_CARAVAN_VALID_OWNERS:
        raise ValueError("Caravans can only belong to Muslim or none")
    old_owner = col.get("owner", "none")
    col["owner"] = new_owner
    colonies[colony_name] = col
    gv["colonies"] = colonies
    # A settlement left without an owner loses its fortress too.
    fort_removed = False
    if new_owner == "none" and isinstance(gv.get("tm_markers"), list):
        kept = [m for m in gv["tm_markers"] if not (isinstance(m, dict) and m.get("kind") == "status"
                and m.get("type") == "fortress" and m.get("space") == colony_name)]
        fort_removed = len(kept) != len(gv["tm_markers"])
        gv["tm_markers"] = kept
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    turn = _current_turn(db, game.id)
    actor_faction = _resolve_actor_faction(db, game, user_id, prefer_faction=acting_faction)
    _log(db, game.id, turn, user_id, user_name, "colony_owner_changed", {
        "colony": colony_name,
        "old_owner": old_owner,
        "new_owner": new_owner,
        "actor_faction": actor_faction,
        **({"fortress_removed": True} if fort_removed else {}),
    })
    # Removing a settlement takes its uncollected resource with it: the card goes
    # back on top of its deck, where it was drawn from, so undoing a mistaken
    # settlement leaves the decks as they were.
    if new_owner == "none" and old_owner != "none" and col.get("resource_id") is not None:
        on_colony = db.query(models.CastleGameCardInstance).filter(
            models.CastleGameCardInstance.id == col["resource_id"],
            models.CastleGameCardInstance.state == "on_colony",
        ).first()
        if on_colony is None:
            col["resource_id"] = None          # stale reference: nothing to return
        else:
            from sqlalchemy import func as sa_func
            top = db.query(sa_func.min(models.CastleGameCardInstance.draw_order)).filter(
                models.CastleGameCardInstance.game_id == game.id,
                models.CastleGameCardInstance.deck_type == on_colony.deck_type,
                models.CastleGameCardInstance.state == "in_deck",
            ).scalar()
            inst = _tm_colony_take_resource(
                db, game, colony_name, "in_deck", None, user_id, user_name,
                action_type="colony_resource_returned",
                extra_data={"reason": "settlement removed"},
                acting_faction=acting_faction,
            )
            inst.draw_order = (top - 1) if top is not None else 0
            inst.drawn_at = None
            db.flush()
    # If new owner set and colony is empty, auto-refill
    if refill and new_owner != "none" and col.get("resource_id") is None:
        _tm_refill_single_colony(
            db, game, colony_name, col, turn, user_id, user_name,
            acting_faction=acting_faction,
        )
    return col


def _tm_refill_single_colony(
    db: Session, game: models.CastleGame,
    colony_name: str, col: dict, turn: int,
    user_id: Optional[int], user_name: str,
    acting_faction: Optional[str] = None,
) -> Optional[models.CastleGameCardInstance]:
    """Refill a single colony. Updates game_variables in-place and flushes.

    `acting_faction` overrides the log's 'faction' attribution — used when
    the mod triggers the refill so the journal reads '[MOD] refilled …'
    instead of misattributing to the colony owner."""
    deck_type = col.get("type", "naval")
    drawn = (
        _lock_deck_rows(
            db.query(models.CastleGameCardInstance)
            .filter(
                models.CastleGameCardInstance.game_id == game.id,
                models.CastleGameCardInstance.deck_type == deck_type,
                models.CastleGameCardInstance.state == "in_deck",
            )
            .order_by(models.CastleGameCardInstance.draw_order.asc().nullslast(),
                  models.CastleGameCardInstance.id)
        )
        .first()
    )
    if not drawn:
        return None
    owner_player = db.query(models.CastleGamePlayer).filter(
        models.CastleGamePlayer.game_id == game.id,
        models.CastleGamePlayer.faction == col["owner"],
        models.CastleGamePlayer.status == "confirmed",
    ).first()
    drawn.state = "on_colony"
    drawn.held_by_player_id = owner_player.id if owner_player else None
    drawn.drawn_at = datetime.now(timezone.utc)
    db.flush()
    gv = dict(game.game_variables or {})
    colonies = dict(gv.get("colonies", {}))
    colonies[colony_name] = {**col, "resource_id": drawn.id}
    gv["colonies"] = colonies
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    actor = _resolve_actor_faction(db, game, user_id, prefer_faction=acting_faction)
    _log(db, game.id, turn, user_id, user_name, "colony_refill", {
        "colony": colony_name,
        "faction": actor or col["owner"],
        "owner_faction": col["owner"],
        "card_name": drawn.card.name,
        "auto": False,
    }, card_instance_id=drawn.id)
    return drawn


def _tm_colony_take_resource(
    db: Session, game: models.CastleGame,
    colony_name: str, target_state: str,
    target_player: Optional[models.CastleGamePlayer],
    user_id: int, user_name: str,
    action_type: str = "colony_take_to_hand",
    extra_data: Optional[dict] = None,
    container: Optional[int] = None,
    acting_faction: Optional[str] = None,
    secret: Optional[bool] = None,
) -> models.CastleGameCardInstance:
    """Generic: move the resource off a colony to a target state/player.
    secret: the journal does not name the resource. By default, when it goes
    where it stays hidden from the other players (a hand or a Nao's loot); a
    discarded resource is set aside face up (6.3), so it may be named. The
    journal reaches every player's browser even where the page does not show
    the name (until 29 November 2026 it named them all).

    `acting_faction` overrides the log's 'faction' attribution — used when
    the mod triggers the action on behalf of a colony (so the log reads
    '[MOD] sent…' instead of misattributing to the colony's owner or to
    another seat the user happens to hold)."""
    gv = dict(game.game_variables or {})
    colonies = dict(gv.get("colonies", {}))
    col = colonies.get(colony_name)
    if not col:
        raise ValueError(f"Unknown colony: {colony_name}")
    rid = col.get("resource_id")
    if not rid:
        raise ValueError("Colony has no resource")
    from sqlalchemy.orm import joinedload as _jl
    inst = db.query(models.CastleGameCardInstance).options(
        _jl(models.CastleGameCardInstance.card)
    ).filter(
        models.CastleGameCardInstance.id == rid,
        models.CastleGameCardInstance.game_id == game.id,
    ).first()
    if not inst:
        raise ValueError("Resource card not found")
    if secret is None:
        secret = target_state in ("stored_loot", "in_hand")
    loot_container_value: Optional[int] = None
    if target_state == "stored_loot":
        if not target_player:
            raise ValueError("target_player required for stored_loot")
        loot_container_value = _validate_loot_container(
            game, target_player.faction, container
        )
    inst.state = target_state
    inst.held_by_player_id = target_player.id if target_player else None
    inst.loot_container = loot_container_value
    if target_state in ("in_hand", "stored_loot"):
        inst.drawn_at = datetime.now(timezone.utc)
    if target_state == "discarded":
        inst.played_at = datetime.now(timezone.utc)
    db.flush()
    col["resource_id"] = None
    colonies[colony_name] = col
    gv["colonies"] = colonies
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    turn = _current_turn(db, game.id)
    actor = _resolve_actor_faction(db, game, user_id, prefer_faction=acting_faction)
    # `faction` is the log's primary actor tag ('[FACTION] sent …'). Prefer
    # the resolved actor so moderator-triggered actions read '[MOD] …'
    # instead of leaking the seat the user might also hold.
    data = {
        "colony": colony_name,
        "faction": actor or col.get("owner", "none"),
        "owner_faction": col.get("owner", "none"),
        **({} if secret else {"card_name": inst.card.name}),
        "target_state": target_state,
        "target_faction": target_player.faction if target_player else None,
        **(extra_data or {}),
    }
    if loot_container_value is not None:
        data["container"] = loot_container_value
    _log(db, game.id, turn, user_id, user_name, action_type, data,
         card_instance_id=inst.id)
    return inst


def _tm_ocean_random_action(
    db: Session, game: models.CastleGame,
    ocean: str, faction: str,
    target_state: str,
    target_player: Optional[models.CastleGamePlayer],
    user_id: int, user_name: str,
    action_type: str,
    container: Optional[int] = None,
) -> models.CastleGameCardInstance:
    """Pick a random resource from the faction's colonies in the given ocean
    and move it to the target state/player."""
    gv = dict(game.game_variables or {})
    colonies = gv.get("colonies", {})
    eligible = [
        name for name, col in sorted(colonies.items())     # by name: the keys' order is not part of the game
        if col.get("ocean") == ocean
        and col.get("owner") == faction
        and col.get("resource_id") is not None
    ]
    if not eligible:
        raise ValueError(f"No resources in {ocean} for {faction}")
    chosen_name = rng_for(db, game).choice(eligible, why=f"TM ocean {ocean}")
    return _tm_colony_take_resource(
        db, game, chosen_name, target_state, target_player,
        user_id, user_name, action_type,
        extra_data={"ocean": ocean, "random": True},
        container=container,
    )


_INITIAL_VP_BY_GAME = {
    "vq": {
        "ottoman": 11, "spain": 17, "england": 6,
        "france": 9, "hre": 8, "protestant": 1,
    },
    "tm": {
        "muslim": 15, "portugal": 15, "spain": 13, "france": 17,
    },
    # Imperial Elegy: everyone starts at 0 VP.
    "ie": {
        "germany": 0, "uk": 0, "france": 0, "austria": 0, "russia": 0, "ottoman": 0,
    },
    # Primus Inter Pares (1053-1099) — alpha. Scenario-start VP from keys
    # (Normandy +1 for its starting fortress); Byzantium 14 from its 7 keys.
    "pip": {
        "seljuk": 0, "byzantium": 14, "hre": 8, "normandy": 3, "papacy": 3,
    },
}

_HAND_SIZES_BY_GAME = {
    "vq": {"ottoman": 4, "spain": 6, "england": 4, "france": 4, "hre": 4, "protestant": 4},
    "tm": {"muslim": 4, "portugal": 5, "spain": 6, "france": 4},
    # IE: what the set-up's map gives (10.2; the UK's fourth is India Stable, 33.2.2)
    "ie": {"germany": 3, "uk": 4, "france": 3, "austria": 3, "russia": 3, "ottoman": 4},
    # PIP turn-1 hand = cards from keys + ruler bonus cards, from the starting
    # board (initialMarkers in pip-board.json):
    #   seljuk 0 keys(1)+Tughril(+4)=5 · byzantium 7 keys(5)+Theodora(0)=5
    #   hre 10 keys(5)+Agnes(0)=5 · normandy 1 key(2)+William II(+3)=5
    #   papacy 2 keys(2)+Leo IX(0)=2. Dealt when turn 0 ends (not at turn 0).
    # The HRE's ten keys are Prague, Regensburg, Magdeburg, Mainz, Strasbourg,
    # Cologne, Aachen, Lyon, Milan and Florence. The deal itself recomputes from
    # the live markers when they are on the server (see _pip_resolve_civitate).
    "pip": {"seljuk": 5, "byzantium": 5, "hre": 5, "normandy": 5, "papacy": 2},
}

# Back-compat aliases (other modules may still import these names)
_VQ_INITIAL_VP = _INITIAL_VP_BY_GAME["vq"]
_VQ_HAND_SIZES = _HAND_SIZES_BY_GAME["vq"]


def _vq_initial_setup(
    db: Session, game: models.CastleGame, turn: int,
    user_id: Optional[int], user_name: str,
) -> None:
    """Set VQ initial VP, protestant_spaces, deal starting hands."""
    players = {
        p.faction: p for p in game.players
        if p.status == "confirmed" and p.faction != "moderator"
    }

    # Set initial VP
    for faction, vp in _VQ_INITIAL_VP.items():
        if faction in players:
            players[faction].current_vp = vp

    # Enforce correct hand sizes for all subsequent turns
    for faction, size in _VQ_HAND_SIZES.items():
        if faction in players:
            players[faction].cards_next_turn = size

    # Set protestant_spaces game variable
    gv = dict(game.game_variables or {})
    gv.setdefault("protestant_spaces", 18)
    game.game_variables = gv
    db.flush()

    # Deal initial main-deck hands (cards_next_turn each)
    _auto_draw_for_players(db, game, turn, user_id, user_name)

    # Portuguese board gets 3 initial treasures (visible count only; mod sees cards)
    _deal_portuguese_board_treasures(db, game, turn, user_id, user_name, count=3)

    # Spain gets 4 initial board treasures + 1 treasure to hand
    spain = players.get("spain")
    if spain:
        _deal_board_treasures(db, game, spain, turn, user_id, user_name, count=4)
        # Deal 1 treasure directly to Spain's hand
        hand_treasure = (
            _lock_deck_rows(
                db.query(models.CastleGameCardInstance)
                .filter(
                    models.CastleGameCardInstance.game_id == game.id,
                    models.CastleGameCardInstance.deck_type == "treasures",
                    models.CastleGameCardInstance.state == "in_deck",
                )
                .order_by(models.CastleGameCardInstance.draw_order.asc().nullslast(),
                  models.CastleGameCardInstance.id)
            )
            .first()
        )
        if hand_treasure:
            hand_treasure.state = "in_hand"
            hand_treasure.held_by_player_id = spain.id
            hand_treasure.drawn_at = datetime.now(timezone.utc)
            db.flush()
            _log(db, game.id, turn, user_id, user_name, "board_to_hand", {
                "faction": "spain",
                "card_name": hand_treasure.card.name,
                "card_id": hand_treasure.card_id,
            })


def _tm_initial_setup(
    db: Session, game: models.CastleGame, turn: int,
    user_id: Optional[int], user_name: str,
) -> None:
    """Set TM initial VP, papacy ally, hand sizes; deal starting hands and
    one random 2-CP naval resource to each player."""
    players = {
        p.faction: p for p in game.players
        if p.status == "confirmed" and p.faction != "moderator"
    }

    for faction, vp in _INITIAL_VP_BY_GAME["tm"].items():
        if faction in players:
            players[faction].current_vp = vp

    for faction, size in _HAND_SIZES_BY_GAME["tm"].items():
        if faction in players:
            players[faction].cards_next_turn = size

    gv = dict(game.game_variables or {})
    gv.setdefault("papacy_ally", "france")
    # the players say when they have finished negotiating (games/tm/negotiation.py)
    gv.setdefault("tm_negotiation_gate", True)
    # Every new game plays on the map: switched on from the start with the
    # 1470 deployment (counters, control markers and board pieces).
    if not gv.get("tm_board"):
        import copy
        initial = _tm_board_def()["initial"]
        if initial:
            gv["tm_board"] = True
            gv["tm_markers"] = copy.deepcopy(initial)
    game.game_variables = gv
    db.flush()

    # Cards that begin the game already active (before drawing hands so the
    # deck size is correct and they can't be drawn by mistake).
    _tm_place_starts_active_cards(db, game, turn, user_id, user_name)

    # Deal initial main-deck hands (cards_next_turn each), plus the cards the
    # Aragonese kingdoms and the French noble houses grant (rolled here).
    extra = _tm_card_draw(db, game, turn, user_id, user_name, initial=True)
    _auto_draw_for_players(db, game, turn, user_id, user_name, extra=extra)

    # Deal one random 2-CP starting resource to each player. Muslim gets a
    # caravan; everyone else gets a naval.
    _tm_deal_initial_resources(db, game, turn, user_id, user_name)

    # Seed colonies/caravans and auto-refill those that start with an owner.
    _tm_init_colonies(game)
    db.flush()
    _tm_refill_colonies(db, game, turn, user_id, user_name)


def _pip_initial_setup(
    db: Session, game: models.CastleGame, turn: int,
    user_id: Optional[int], user_name: str,
) -> None:
    """Primus Inter Pares (alpha) — minimal skeleton setup, mirroring the other
    games: set initial VP and per-faction hand sizes, then deal the starting
    main-deck hands. No treasures, colonies, loot or secret objectives.

    NOTE: PIP has special turn-0/turn-1 mechanics (Norman pre-game, Battle of
    Civitate, end of the Macedonian dynasty, limited diplomacy) that are NOT
    implemented yet — this skeleton deals standard hands like the other games;
    those flows will override it in a later phase."""
    players = {
        p.faction: p for p in game.players
        if p.status == "confirmed" and p.faction != "moderator"
    }

    for faction, vp in _INITIAL_VP_BY_GAME["pip"].items():
        if faction in players:
            players[faction].current_vp = vp

    for faction, size in _HAND_SIZES_BY_GAME["pip"].items():
        if faction in players:
            players[faction].cards_next_turn = size
    db.flush()

    # Norman pre-game: Normandy opens the Turn 1 Battle of Civitate holding two
    # specific cards. Every other faction starts empty; the rest of each hand
    # (and all home cards) is dealt once the Civitate outcome is chosen.
    _pip_deal_norman_pregame(db, game, turn, user_id, user_name)

    # Arm the Turn 1 opening state machine (Battle of Civitate first).
    gv = dict(game.game_variables or {})
    gv["pip_turn1"] = {"step": "civitate", "outcome": None}
    # Stems, archbishops and Patriarchs start stored, so the server (Conclave
    # dice) and any client read the same state before anyone opens that panel.
    gv.setdefault("pip_stems", _pip_initial_stems())
    # Seed the starting diplomacy relationships into the backend so pip_diplomacy
    # is authoritative from the first render. The frontend keeps the same map as a
    # fallback for older games, but game logic (e.g. dissolving Byzantium's
    # alliances) must read/write persisted state — not a frontend-only default.
    gv["pip_diplomacy"] = dict(PIP_INITIAL_DIPLOMACY)
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()

    # The Norman army (Robert Guiscard + 2 mercenaries) starts on the field at
    # Civitate for the Turn-1 battle (their starting position in the board data).
    # Logged ONCE here by the backend as a system action — not by the frontend on
    # render (which mis-tagged it with the viewer's faction and could duplicate).
    _log(db, game.id, turn, None, "system", "pip_civitate_setup", {})


def _pip_opening_active(game: models.CastleGame) -> bool:
    """True while the PIP Turn 1 opening (Battle of Civitate → deal → …) is still
    running. During it the admin/pass caps are relaxed and the deck deal is
    deferred."""
    if game.game_type_code != "pip":
        return False
    st = (game.game_variables or {}).get("pip_turn1") or {}
    return bool(st) and st.get("step") not in (None, "done")


def _pip_resolve_civitate(
    db: Session, game: models.CastleGame, outcome: str,
    user_id: Optional[int], user_name: str,
) -> None:
    """Resolve the Battle of Civitate outcome, then perform the Turn 1 deal.
    outcome: 'A' (Pope captured), 'B' (Pope killed), 'C' (Pope safe)."""
    if game.game_type_code != "pip":
        raise ValueError("Not a PIP game")
    gv = dict(game.game_variables or {})
    st = dict(gv.get("pip_turn1") or {})
    if st.get("step") != "civitate":
        raise ValueError("The Battle of Civitate is not the current step")
    if outcome not in ("A", "B", "C"):
        raise ValueError("outcome must be A, B or C")

    turn = _current_turn(db, game.id)

    # Outcome B — the Pope is killed: Normandy scores the kill and the Papacy
    # advances to Nicholas II (Leo IX dies → auto-succession).
    if outcome == "B":
        rulers = dict(gv.get("rulers") or {})
        current_pope = rulers.get("papacy") or PIP_INITIAL_RULERS.get("papacy")
        if current_pope == "leo_ix":
            kill_ruler(db, game, "papacy", user_id, user_name, successor="nicholas_ii")
            gv = dict(game.game_variables or {})  # kill_ruler mutated game_variables
            st = dict(gv.get("pip_turn1") or {})
        store = dict(gv.get("pip_vp_store") or {})
        norm = list(store.get("normandy") or [])
        norm.append({"label": "Killing a leader (Civitate)", "vp": 1})
        store["normandy"] = norm
        gv["pip_vp_store"] = store

    # Outcomes A and B — legates trigger the Schism: Byzantium turns Orthodox.
    if outcome in ("A", "B"):
        rel = dict(gv.get("pip_religion") or {})
        rel["schism"] = True
        minors = dict(rel.get("minors") or {})
        pip_minors = (gv.get("pip_minors") or {})
        for mkey, mstate in pip_minors.items():
            if mkey == "fatimids":
                continue
            if (mstate or {}).get("control") == "byzantium":
                minors[mkey] = "orthodox"
        rel["minors"] = minors
        gv["pip_religion"] = rel

    st["outcome"] = outcome
    # After Civitate + the deal comes the first limited diplomacy: the Papacy
    # negotiates with Normandy (outcome A/B) or with Byzantium (outcome C). The
    # named other party announces; the Papacy only accepts/rejects.
    announcer = "normandy" if outcome in ("A", "B") else "byzantium"
    st["step"] = "ltd_diplo_1"
    st["diplo1"] = {"announcer": announcer, "recipient": "papacy",
                    "items": [], "next_id": 1}
    gv["pip_turn1"] = st
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()

    _log(db, game.id, turn, user_id, user_name, "pip_civitate_resolved", {
        "outcome": outcome,
        "schism": outcome in ("A", "B"),
        "pope_killed": outcome == "B",
    })

    # The deal: hands + home cards for Turn 1 (Normandy keeps its two pre-game
    # cards on top). Reuses the same helpers as the normal turn advance. Hand
    # sizes come from the same formula as every later turn (keys + ruler +
    # card markers) once the board's markers are on the server, so the deal
    # always matches the "Cards next turn" forecast; before that, the turn-1
    # table above (worked out from the starting board) stands.
    if (game.game_variables or {}).get("pip_markers"):
        _pip_recompute_hand_sizes(db, game)
    _deal_home_cards(db, game, turn, user_id, user_name)
    _auto_draw_for_players(db, game, turn, user_id, user_name)
    db.flush()


# ── PIP Turn 1 opening: limited diplomacy + Macedonian Dynasty ───────────────

# Clash of Emperors: the discarding power that wins crowns its candidate.
PIP_CLASH_EMPERORS = {
    "normandy": {"ruler": "michael_vi",    "name": "Michael VI Bringas"},
    "hre":      {"ruler": "isaac_i",       "name": "Isaac I Komnenos"},
    "seljuk":   {"ruler": "constantine_x", "name": "Constantine X Doukas"},
}
PIP_CLASH_DISCARDERS = ["seljuk", "hre", "normandy"]
PIP_COURT_INTRIGUES = "PIP-103"


def _pip_card_cp(card: models.CastleCard) -> int:
    if card.ops_value_headline is not None:
        return card.ops_value_headline
    return card.ops_value or 0


def _pip_t1_save(game: models.CastleGame, st: dict) -> None:
    gv = dict(game.game_variables or {})
    gv["pip_turn1"] = st
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")


def _pip_t1_require(game: models.CastleGame, step: str) -> dict:
    if game.game_type_code != "pip":
        raise ValueError("Not a PIP game")
    st = dict((game.game_variables or {}).get("pip_turn1") or {})
    if st.get("step") != step:
        raise ValueError(f"The Turn 1 opening is not at the '{step}' step")
    return st


def _pip_player(game: models.CastleGame, faction: str):
    return next((p for p in game.players
                 if p.faction == faction and p.status == "confirmed"), None)


# ---- Limited diplomacy (announce → accept/reject) ---------------------------

def _pip_t1_diplo_key(step: str) -> str:
    return "diplo1" if step == "ltd_diplo_1" else "diplo2"


# The rules are in castle/games/pip/turn1_diplomacy.py (pure); these keep the
# names the routes call, and turn a refusal into the ValueError they expect.
def _pip_t1_diplo_run(db, game, user_id, user_name, rule, *args) -> None:
    from .games.common.phase import RuleError
    from .games.pip.turn1_diplomacy_db import run
    try:
        run(db, game, user_id, user_name, rule, *args)
    except RuleError as e:
        raise ValueError(e.message)


def _pip_t1_diplo_announce(db, game, faction, text, user_id, user_name) -> None:
    from .games.pip import turn1_diplomacy as rules
    _pip_t1_diplo_run(db, game, user_id, user_name, rules.announce, faction, text)


def _pip_t1_diplo_respond(db, game, item_id, accept, user_id, user_name, faction=None) -> None:
    from .games.pip import turn1_diplomacy as rules
    _pip_t1_diplo_run(db, game, user_id, user_name, rules.respond, faction, item_id, accept)


def _pip_t1_diplo_close(db, game, faction, user_id, user_name) -> None:
    from .games.pip import turn1_diplomacy as rules
    _pip_t1_diplo_run(db, game, user_id, user_name, rules.close, faction)


# ---- Macedonian Dynasty (Clash of Emperors) ---------------------------------

def _pip_t1_macedonian_commit(db, game, faction, card_instance_id, user_id, user_name) -> None:
    st = _pip_t1_require(game, "macedonian")
    mac = dict(st.get("macedonian") or {})
    if mac.get("phase") != "discard":
        raise ValueError("The discard step is over")
    if faction not in PIP_CLASH_DISCARDERS:
        raise ValueError("Only the Seljuks, HRE and Normandy discard here")
    player = _pip_player(game, faction)
    if player is None:
        raise ValueError("Faction not in this game")
    inst = db.query(models.CastleGameCardInstance).filter(
        models.CastleGameCardInstance.id == card_instance_id,
        models.CastleGameCardInstance.game_id == game.id,
    ).first()
    if inst is None:
        raise ValueError("Card not found")
    # Release any previous commit for this faction back to hand.
    prev = db.query(models.CastleGameCardInstance).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleGameCardInstance.state == "macedonian_committed",
        models.CastleGameCardInstance.held_by_player_id == player.id,
    ).all()
    for pv in prev:
        pv.state = "in_hand"
    db.flush()
    if inst.state != "in_hand" or inst.held_by_player_id != player.id:
        raise ValueError("The card must be in your hand")
    if _is_home(inst.card):
        raise ValueError("You cannot discard a Home Card here")
    if inst.deck_type != "main":
        raise ValueError("Must be a main-deck card")
    inst.state = "macedonian_committed"
    committed = dict(mac.get("committed") or {})
    committed[faction] = True
    mac["committed"] = committed
    st["macedonian"] = mac
    _pip_t1_save(game, st)
    db.flush()
    _log(db, game.id, _current_turn(db, game.id), user_id, user_name,
         "pip_macedonian_commit", {"faction": faction})
    # Auto-roll once every present discarder has committed.
    present = [f for f in PIP_CLASH_DISCARDERS if _pip_player(game, f)]
    if all(committed.get(f) for f in present):
        _pip_t1_macedonian_roll(db, game, user_id, user_name)


def _pip_t1_macedonian_roll(db, game, user_id, user_name) -> None:
    st = dict((game.game_variables or {}).get("pip_turn1") or {})
    mac = dict(st.get("macedonian") or {})
    present = [f for f in PIP_CLASH_DISCARDERS if _pip_player(game, f)]
    rolls, cps, totals, discards = {}, {}, {}, {}
    for f in present:
        player = _pip_player(game, f)
        inst = db.query(models.CastleGameCardInstance).filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.state == "macedonian_committed",
            models.CastleGameCardInstance.held_by_player_id == player.id,
        ).first()
        cp = _pip_card_cp(inst.card) if inst else 0
        # Everyone discarded simultaneously; now it's public — reveal each card so
        # the journal shows it, and (on a tie) Byzantium can see which card it
        # would receive (the winner's discard goes to Byzantium's hand).
        if inst is not None and inst.card is not None:
            discards[f] = {"card_name": inst.card.name,
                           "card_natural_id": inst.card.card_natural_id, "cp": cp}
        die = rng_for(db, game).die(why=f"PIP Macedonian Dynasty: {f}")
        rolls[f] = die
        cps[f] = cp
        totals[f] = die + 2 * cp
    mac["rolls"], mac["cps"], mac["totals"], mac["discards"] = rolls, cps, totals, discards
    top = max(totals.values()) if totals else 0
    leaders = [f for f in present if totals.get(f) == top]
    _log(db, game.id, _current_turn(db, game.id), None, "system",
         "pip_macedonian_rolled",
         {"rolls": rolls, "cps": cps, "totals": totals, "discards": discards})
    if len(leaders) == 1:
        mac["winner"] = leaders[0]
        mac["phase"] = "gift"
        st["macedonian"] = mac
        _pip_t1_save(game, st)
        db.flush()
        _pip_macedonian_apply_winner(db, game, leaders[0], user_id, user_name)
    else:
        mac["tie"] = leaders
        mac["phase"] = "tiebreak"
        st["macedonian"] = mac
        _pip_t1_save(game, st)
        db.flush()
        _log(db, game.id, _current_turn(db, game.id), None, "system",
             "pip_macedonian_tie", {"tie": leaders})


def _pip_t1_macedonian_tiebreak(db, game, winner, user_id, user_name) -> None:
    st = _pip_t1_require(game, "macedonian")
    mac = dict(st.get("macedonian") or {})
    if mac.get("phase") != "tiebreak":
        raise ValueError("No tie to break")
    if winner not in (mac.get("tie") or []):
        raise ValueError("The winner must be one of the tied powers")
    mac["winner"] = winner
    mac["phase"] = "gift"
    st["macedonian"] = mac
    _pip_t1_save(game, st)
    db.flush()
    _log(db, game.id, _current_turn(db, game.id), user_id, user_name,
         "pip_macedonian_tiebreak", {"winner": winner})
    _pip_macedonian_apply_winner(db, game, winner, user_id, user_name)


def _pip_macedonian_apply_winner(db, game, winner, user_id, user_name) -> None:
    """Crown the winning emperor and apply the automatic effects."""
    turn = _current_turn(db, game.id)
    gv = dict(game.game_variables or {})
    byz = _pip_player(game, "byzantium")
    win_p = _pip_player(game, winner)
    emperor = PIP_CLASH_EMPERORS[winner]

    # If Leo IX is somehow still Pope, he dies now → Nicholas II.
    rulers = dict(gv.get("rulers") or {})
    if (rulers.get("papacy") or PIP_INITIAL_RULERS.get("papacy")) == "leo_ix":
        kill_ruler(db, game, "papacy", user_id, user_name, successor="nicholas_ii")
        gv = dict(game.game_variables or {})
        rulers = dict(gv.get("rulers") or {})

    # Crown the emperor (replaces Empress Theodora).
    rulers["byzantium"] = emperor["ruler"]
    gv["rulers"] = rulers

    # Diplomacy board: clear Byzantium's two alliances; apply the emperor's wars.
    # NOTE: byzantium:papacy and byzantium:hre START allied as a *frontend*
    # default (PIP_DIPLO_REL_INIT) that isn't persisted, so a missing key still
    # renders "allied". We must overwrite to "none" explicitly (treating missing
    # as allied) or the board keeps showing the alliance after it dissolves.
    diplo = dict(gv.get("pip_diplomacy") or {})
    effects = []
    dissolved = []
    for k, other in (("byzantium:papacy", "Papacy"), ("byzantium:hre", "HRE")):
        if diplo.get(k, "allied") == "allied":
            diplo[k] = "none"
            dissolved.append(other)
    if dissolved:
        effects.append("Byzantium's alliance with " + " and ".join(dissolved) + " dissolves")
    if winner == "normandy":
        diplo["seljuk:byzantium"] = "war"          # Byz DoW Seljuks
        effects.append("Byzantium declares war on the Seljuks")
    elif winner == "hre":
        diplo["byzantium:hungary"] = "war"         # Byz DoW Hungary
        diplo["byzantium:normandy"] = "none"       # ends war with Normandy
        effects.append("Byzantium declares war on Hungary")
        effects.append("Byzantium's war with Normandy ends")
    gv["pip_diplomacy"] = diplo
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()

    # Isaac I only: Byzantium draws 1 extra card and commits its Patriarch.
    if winner == "hre" and byz is not None:
        try:
            draw_card(db, game, byz, user_id, user_name, "main")
            effects.append("Isaac I Komnenos: Byzantium draws 1 extra card")
        except ValueError:
            pass
        effects.append("Isaac I Komnenos: Byzantium commits the Patriarch of Constantinople")
        gv = dict(game.game_variables or {})
        stems = dict(gv.get("pip_stems") or {})
        patr = dict(stems.get("patr") or {})
        con = dict(patr.get("constantinople") or {})
        con["committed"] = True
        patr["constantinople"] = con
        stems["patr"] = patr
        gv["pip_stems"] = stems
        game.game_variables = gv
        flag_modified(game, "game_variables")
        db.flush()

    # Court Intrigues (PIP-103) enters play. Normandy / HRE → played against
    # Byzantium (on the table); Seljuk → into the Seljuk's hand.
    ci = db.query(models.CastleCard).filter(
        models.CastleCard.game_type_code == "pip",
        models.CastleCard.card_natural_id == PIP_COURT_INTRIGUES,
    ).first()
    if ci is not None:
        existing = db.query(models.CastleGameCardInstance).filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.card_id == ci.id,
        ).first()
        inst = existing or models.CastleGameCardInstance(
            game_id=game.id, card_id=ci.id, deck_type=ci.deck_type, turn_entered=turn)
        if winner == "seljuk":
            inst.state = "in_hand"
            inst.held_by_player_id = _pip_player(game, "seljuk").id if _pip_player(game, "seljuk") else None
        else:
            inst.state = "in_play"
            inst.held_by_player_id = byz.id if byz else None
        if existing is None:
            db.add(inst)
        db.flush()
        # On-table Court Intrigues targets Byzantium — record it in pip_table_meta
        # so the Active Events bar shows the "▶ BYZANTIUM" target badge.
        if winner != "seljuk":
            gv2 = dict(game.game_variables or {})
            meta = dict(gv2.get("pip_table_meta") or {})
            meta[str(inst.id)] = {
                "target": "byzantium",
                "card_natural_id": PIP_COURT_INTRIGUES,
                "owner": winner,
            }
            gv2["pip_table_meta"] = meta
            game.game_variables = gv2
            flag_modified(game, "game_variables")
            db.flush()
        _log(db, game.id, turn, None, "system", "pip_court_intrigues", {"winner": winner})

    # The winner's discarded card goes to Byzantium's hand; the other two are
    # discarded (no discarded event fires).
    for f in PIP_CLASH_DISCARDERS:
        p = _pip_player(game, f)
        if p is None:
            continue
        inst = db.query(models.CastleGameCardInstance).filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.state == "macedonian_committed",
            models.CastleGameCardInstance.held_by_player_id == p.id,
        ).first()
        if inst is None:
            continue
        if f == winner and byz is not None:
            inst.state = "in_hand"
            inst.held_by_player_id = byz.id
        else:
            inst.state = "discarded"
            inst.held_by_player_id = None
            inst.played_at = datetime.now(timezone.utc)
    db.flush()

    _log(db, game.id, turn, user_id, user_name, "pip_macedonian_winner",
         {"winner": winner, "emperor": emperor["name"], "effects": effects})
    # Byzantium must now gift its highest-CP card to the winner (macedonian.phase
    # is already 'gift'). The gift endpoint completes the step.


def _pip_macedonian_gift_options(db, game):
    """The tied-highest-CP main-deck non-Home cards in Byzantium's hand."""
    byz = _pip_player(game, "byzantium")
    if byz is None:
        return []
    hand = db.query(models.CastleGameCardInstance).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleGameCardInstance.state == "in_hand",
        models.CastleGameCardInstance.held_by_player_id == byz.id,
        models.CastleGameCardInstance.deck_type == "main",
    ).all()
    hand = [h for h in hand if not _is_home(h.card)]
    if not hand:
        return []
    top = max(_pip_card_cp(h.card) for h in hand)
    return [h for h in hand if _pip_card_cp(h.card) == top]


def _pip_t1_macedonian_gift(db, game, card_instance_id, user_id, user_name) -> None:
    st = _pip_t1_require(game, "macedonian")
    mac = dict(st.get("macedonian") or {})
    if mac.get("phase") != "gift":
        raise ValueError("Not at the gift step")
    winner = mac.get("winner")
    win_p = _pip_player(game, winner)
    options = _pip_macedonian_gift_options(db, game)
    valid_ids = {o.id for o in options}
    if card_instance_id not in valid_ids:
        raise ValueError("You must give one of your highest-CP cards")
    inst = next(o for o in options if o.id == card_instance_id)
    if win_p is not None:
        inst.held_by_player_id = win_p.id
        inst.state = "in_hand"
    db.flush()
    # The gifted card is SECRET — log that a gift happened, never which card.
    _log(db, game.id, _current_turn(db, game.id), user_id, user_name,
         "pip_macedonian_gift", {"winner": winner})
    # Move on to the second limited diplomacy: Byzantium announces to the winner.
    st["step"] = "ltd_diplo_2"
    st["diplo2"] = {"announcer": "byzantium", "recipient": winner,
                    "items": [], "next_id": 1}
    st["macedonian"] = mac
    _pip_t1_save(game, st)
    db.flush()


# ── PIP-104 Chivalry Tournament ──────────────────────────────────────────────
# Each major power may discard 1 card and roll a die; die + card CP = total; the
# highest total wins 1 VP (ties → all tied powers win). Only the faction owners
# take part (never the moderator). It resolves once every present major has
# either committed a card or declined. Committed cards go to a secret
# 'chivalry_committed' state (only the owner can see them) until the reveal.
_PIP_CHIVALRY_POWERS = ["seljuk", "byzantium", "hre", "normandy", "papacy"]


def _pip_chivalry_present(game):
    return [f for f in _PIP_CHIVALRY_POWERS if _pip_player(game, f)]


def _pip_chivalry_save(game, con):
    gv = dict(game.game_variables or {})
    if con is None:
        gv.pop("pip_chivalry", None)
    else:
        gv["pip_chivalry"] = con
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")


def _pip_chivalry_start(db, game, user_id, user_name):
    if game.game_type_code != "pip":
        raise ValueError("Not a PIP game")
    turn = _current_turn(db, game.id)
    _pip_chivalry_save(game, {"active": True, "turn": turn, "submissions": {}})
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "pip_chivalry_started", {})


def _pip_chivalry_submit(db, game, faction, choice, card_instance_id, user_id, user_name):
    con = dict((game.game_variables or {}).get("pip_chivalry") or {})
    if not con.get("active"):
        raise ValueError("No Chivalry Tournament is running")
    if faction not in _pip_chivalry_present(game):
        raise ValueError("Only a major power may enter the tournament")
    player = _pip_player(game, faction)
    subs = dict(con.get("submissions") or {})
    # Release any previous committed card for this faction back to hand (re-pick).
    for pv in db.query(models.CastleGameCardInstance).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleGameCardInstance.state == "chivalry_committed",
        models.CastleGameCardInstance.held_by_player_id == player.id,
    ).all():
        pv.state = "in_hand"
    db.flush()
    if choice == "card":
        inst = db.query(models.CastleGameCardInstance).filter(
            models.CastleGameCardInstance.id == card_instance_id,
            models.CastleGameCardInstance.game_id == game.id,
        ).first()
        if inst is None or inst.state != "in_hand" or inst.held_by_player_id != player.id:
            raise ValueError("The card must be in your hand")
        inst.state = "chivalry_committed"
        subs[faction] = {"choice": "card"}
    else:
        subs[faction] = {"choice": "decline"}
    con["submissions"] = subs
    _pip_chivalry_save(game, con)
    db.flush()
    _log(db, game.id, con.get("turn"), user_id, user_name, "pip_chivalry_submit",
         {"faction": faction, "declined": choice != "card"})
    present = _pip_chivalry_present(game)
    if all(subs.get(f) for f in present):
        _pip_chivalry_resolve(db, game, user_id, user_name)


def _pip_chivalry_resolve(db, game, user_id, user_name):
    con = dict((game.game_variables or {}).get("pip_chivalry") or {})
    subs = dict(con.get("submissions") or {})
    turn = con.get("turn")
    results = {}
    for faction in _pip_chivalry_present(game):
        if (subs.get(faction) or {}).get("choice") != "card":
            continue
        player = _pip_player(game, faction)
        inst = db.query(models.CastleGameCardInstance).filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.state == "chivalry_committed",
            models.CastleGameCardInstance.held_by_player_id == player.id,
        ).first()
        cp = _pip_card_cp(inst.card) if inst and inst.card else 0
        die = rng_for(db, game).die(why=f"PIP Chivalry: {faction}")
        results[faction] = {"die": die, "cp": cp, "total": die + cp,
                            "card_name": inst.card.name if inst and inst.card else None}
        if inst is not None:
            inst.state = "discarded"
            inst.held_by_player_id = None
            inst.played_at = datetime.now(timezone.utc)
    winners = []
    if results:
        top = max(r["total"] for r in results.values())
        winners = [f for f, r in results.items() if r["total"] == top]
    gv = dict(game.game_variables or {})
    if winners:
        store = dict(gv.get("pip_vp_store") or {})
        for f in winners:
            arr = list(store.get(f) or [])
            arr.append({"label": "Chivalry Tournament", "vp": 1})
            store[f] = arr
        gv["pip_vp_store"] = store
    gv.pop("pip_chivalry", None)
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "pip_chivalry_resolved",
         {"results": results, "winners": winners})


# ── PIP Winter: ruler mortality, succession & the Papal Conclave ─────────────

# Natural (Winter) mortality. Each entry: list of (winter_turn, max_die); a
# max_die of 6 means automatic death that Winter. Only the CURRENT ruler of a
# faction is ever rolled ("a ruler can't die before he even rules"). Battle /
# event deaths are separate (the RIP button). No rolls in Turn 6's Winter — the
# game ends there.
PIP_RULER_MORTALITY = {
    "nicholas_ii": [(1, 6)],
    "benedict_x": [(1, 6), (2, 6)],
    "stephan_x": [(2, 5), (3, 6)],
    "honorius_ii": [(2, 5), (3, 6)],
    "alexander_ii": [(2, 4), (3, 6)],
    "gregory_vii": [(2, 1), (3, 2), (4, 6)],
    "matthew_i": [(3, 6), (4, 6), (5, 6)],
    "victor_iii": [(5, 6)],
    "clement_iii": [(4, 1), (5, 5)],
    "urban_ii": [(5, 2)],
    "theophilus_i": [(5, 2)],
    "john_xx": [(5, 1)],
    "gregory_viii": [(5, 1)],
    "empress_agnes": [(1, 6)],
    "michael_vi": [(1, 5), (2, 6)],
    "isaac_i": [(1, 4), (2, 6)],
    "constantine_x": [(1, 3), (2, 6)],
    "romanos_iv": [(2, 5), (3, 6)],
    "michael_vii": [(3, 5), (4, 6)],
    "tughril": [(1, 4), (2, 6)],
    "alp_arslan": [(2, 2), (3, 6)],
    "malik_shah": [(4, 1), (5, 5)],
    # William II of Normandy: dies on 1-3 in Turn 4's Winter, surely in Turn 5's
    # (PIP Draft, Power Leaders: "T4W 3/6, T5W 6/6, maximum death Turn 5").
    "william_ii": [(4, 3), (5, 6)],
}
# Deterministic natural successors (non-Papacy). Papacy deaths open a Conclave.
PIP_NATURAL_SUCCESSOR = {
    "empress_agnes": "henry_iv",
    "michael_vi": "romanos_iv", "isaac_i": "romanos_iv", "constantine_x": "romanos_iv",
    "romanos_iv": "michael_vii", "michael_vii": "alexios_i",
    "tughril": "alp_arslan", "alp_arslan": "malik_shah", "malik_shah": "kilij_arslan_i",
    "william_ii": "robert_ii",
}
# Popes and the turn window in which each may be elected.
PIP_POPE_AVAIL = {
    "nicholas_ii": (1, 1), "benedict_x": (1, 2), "stephan_x": (1, 3),
    "honorius_ii": (1, 3), "alexander_ii": (1, 3), "gregory_vii": (1, 4),
    "matthew_i": (3, 5), "victor_iii": (4, 5), "clement_iii": (4, 6),
    "urban_ii": (5, 6), "theophilus_i": (5, 6), "john_xx": (5, 6),
    "gregory_viii": (5, 6), "sylvester_iv": (6, 6), "paschal_ii": (6, 6),
}


def _pip_ruler_mortality_roll(ruler_key: str, winter_turn: int, rng):
    """castle/games/pip/winter.py (PR 10)."""
    from .games.pip import winter as _pipw
    return _pipw.mortality_roll(ruler_key, winter_turn, rng)

def _pip_conclave_reformed(game) -> bool:
    """True once the Papal Conclaves reform (a Gregorian line at 4) is done."""
    reforms = (game.game_variables or {}).get("pip_reforms") or {}
    return int(reforms.get("conclaves", 0) or 0) >= 4


def _pip_pope_candidates(game, new_turn: int) -> list:
    retired = set((game.game_variables or {}).get("pip_retired_rulers") or [])
    schism = bool(((game.game_variables or {}).get("pip_religion") or {}).get("schism"))
    out = []
    for key, (lo, hi) in PIP_POPE_AVAIL.items():
        if key in retired:
            continue
        if not (lo <= new_turn <= hi):
            continue
        if key == "theophilus_i" and schism:
            continue   # Theophilus only if no Schism
        out.append(key)
    return out


def _pip_seat_pope(db, game, new_pope, dead_pope, new_turn, user_id, user_name, reason, retire_dead=True):
    """Retire the dead Pope, seat the new one, close any conclave state.

    `retire_dead=False` (a Benedict X renounce) leaves the outgoing Pope in the
    available pool instead of retiring him."""
    gv = dict(game.game_variables or {})
    rulers = dict(gv.get("rulers") or {})
    if retire_dead:
        retired = list(gv.get("pip_retired_rulers") or [])
        if dead_pope and dead_pope not in retired:
            retired.append(dead_pope)
        gv["pip_retired_rulers"] = retired
    past = list(gv.get("pip_past_popes") or [])
    if new_pope and new_pope not in past:
        past.append(new_pope)
    gv["pip_past_popes"] = past
    rulers["papacy"] = new_pope
    gv["rulers"] = rulers
    gv.pop("pip_conclave", None)
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    _log(db, game.id, new_turn, user_id, user_name, "pip_new_pope",
         {"pope": new_pope, "dead": dead_pope, "reason": reason})
    # If the Winter card deal was held back until this election resolved, deal
    # now — with hand sizes recomputed for the new Pope + successions.
    _pip_deal_deferred_hands(db, game, user_id, user_name)


def _pip_open_conclave(db, game, dead_pope, winter_turn, user_id, user_name, retire=True) -> None:
    """A Pope has died (in Winter, or mid-turn). Seat the auto-successors
    directly, otherwise arm the Conclave state for interactive resolution.

    `retire`: whether the outgoing Pope is retired for good. False only for a
    Benedict X renounce, where he steps down but stays available for a future
    Conclave (he is still excluded from THIS ballot)."""
    new_turn = winter_turn + 1
    # Leo IX always hands straight to Nicholas II (no Conclave).
    if dead_pope == "leo_ix":
        _pip_seat_pope(db, game, "nicholas_ii", dead_pope, new_turn, user_id, user_name, "auto-nicholas")
        return
    # The Pope who just died is never his own successor — exclude him from the
    # ballot (he isn't retired yet at this point, so filter him explicitly).
    candidates = [c for c in _pip_pope_candidates(game, new_turn) if c != dead_pope]
    # Gregory VII by acclamation in Turn 4 if he has never been Pope.
    past = set((game.game_variables or {}).get("pip_past_popes") or [])
    if new_turn == 4 and "gregory_vii" in candidates and "gregory_vii" not in past:
        _pip_seat_pope(db, game, "gregory_vii", dead_pope, new_turn, user_id, user_name, "acclamation")
        return
    if not candidates:
        # No candidate available — the Papacy runs a Regency until one enters.
        _pip_seat_pope(db, game, "regency", dead_pope, new_turn, user_id, user_name, "no-candidate")
        return

    reformed = _pip_conclave_reformed(game)
    gv = dict(game.game_variables or {})
    # Retire the dead Pope now (the office is vacant until the Conclave resolves)
    # — unless he merely renounced, in which case he stays available for later.
    if retire:
        retired = list(gv.get("pip_retired_rulers") or [])
        if dead_pope and dead_pope not in retired:
            retired.append(dead_pope)
        gv["pip_retired_rulers"] = retired
    con = {"active": True, "dead_pope": dead_pope, "new_turn": new_turn,
           "candidates": candidates, "reformed": reformed, "retire_dead": retire}
    if not reformed:
        pope_die = rng_for(db, game).die(why="PIP conclave: Pope")
        hre_die = rng_for(db, game).die(why="PIP conclave: HRE")
        con["mode"] = "simple"
        con["pope_die"] = pope_die
        con["hre_die"] = hre_die
        con["chooser"] = "papacy" if pope_die >= hre_die else "hre"  # Pope wins ties
    else:
        con["mode"] = "complex"
        con["dice"] = _pip_conclave_suggest_dice(game, candidates)
        con["round"] = 0
        con["sub"] = "setup"          # setup (Simoniac discards) → assign (after a roll) → reroll
        con["discards"] = {}          # power → cards discarded for +dice (Simoniac)
        con["declared"] = {}          # power → has locked in its discard count
        con["simoniac"] = bool(((game.game_variables or {}).get("pip_flags") or {}).get("simoniac"))
        con["votes"] = {}             # power → votes rolled this round
        con["assign"] = {}            # power → {candidate: votes}, secret until all have assigned
    gv["pip_conclave"] = con
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    _cl = {"dead": dead_pope, "mode": con["mode"], "candidates": candidates}
    if con["mode"] == "simple":
        _cl["pope_die"] = con["pope_die"]
        _cl["hre_die"] = con["hre_die"]
        _cl["chooser"] = con["chooser"]
    _log(db, game.id, new_turn, user_id, user_name, "pip_conclave_opened", _cl)


# The ten archbishops of the PIP aid (stems, fixed kingdoms, Papal States).
_PIP_ARCHBISHOPS = ("cologne", "trier", "mainz", "salzburg", "magdeburg", "hamburg",
                    "besancon", "milan", "aquileia", "ravenna")
# Stem loyalty at the start (0 = fully Imperial … 4 = fully Papal).
_PIP_STEMS_INIT = {"lotharingia": 0, "franconia": 2, "bavaria": 0, "saxony": 4, "swabia": 4}
_PIP_PATRIARCH_SEES = ("constantinople", "antioch", "alexandria", "jerusalem")


def _pip_initial_stems() -> dict:
    """pip_stems as the Loyalty · Archbishops · Patriarchs panel starts it
    (castle-app.js _pipStemsFromServer defaults)."""
    return {
        "pos": dict(_PIP_STEMS_INIT),
        "arch": {a: {"papal": False, "committed": False} for a in _PIP_ARCHBISHOPS},
        "patr": {k: {"committed": False} for k in _PIP_PATRIARCH_SEES},
        "rome": {"committed": False},
        "caliph": {"active": False, "committed": False},
    }


def _pip_city_control(game, city: str):
    for m in (game.game_variables or {}).get("pip_markers") or []:
        if isinstance(m, dict) and m.get("kind") == "control" and m.get("city") == city:
            return m.get("power")
    return None


def _pip_is_catholic(game, power: str) -> bool:
    if power == "byzantium":
        gv = game.game_variables or {}
        flags = gv.get("pip_flags") or {}
        rel = gv.get("pip_religion") or {}
        return not (rel.get("schism") or flags.get("schism") or flags.get("byzantium_orthodox"))
    return power in ("hre", "normandy", "papacy")


def _pip_conclave_suggest_dice(game, candidates) -> dict:
    """Reformed-Conclave dice from the live state, per the PIP aid (Papal
    Conclave): reforms, archbishops, Patriarchs, Rome, Salerno, Bari,
    Canterbury with Lanfranc, Mosaic. Only Catholic powers earn dice from
    control; Mosaic (and Simoniac discards, added at the roll) count for anyone.
    Mirrors castle-app.js _pipConclaveDice."""
    import math
    gv = game.game_variables or {}
    dice = {"seljuk": 0, "byzantium": 0, "hre": 0, "normandy": 0, "papacy": 0}

    def add(power, n):
        if power in dice and _pip_is_catholic(game, power):
            dice[power] += n

    reforms = gv.get("pip_reforms") or {}
    dice["papacy"] = max(1, sum(1 for v in reforms.values() if isinstance(v, int) and v >= 4))
    stems = gv.get("pip_stems") or _pip_initial_stems()
    arch = stems.get("arch") or {}
    antipope = {m.get("fromArch") for m in gv.get("pip_markers") or []
                if isinstance(m, dict) and m.get("kind") == "antipope"}
    papal = [a for a in _PIP_ARCHBISHOPS if (arch.get(a) or {}).get("papal")]
    imperial = [a for a in _PIP_ARCHBISHOPS if a not in papal and a not in antipope]
    dice["papacy"] += math.ceil(len(papal) / 2)
    dice["hre"] += math.ceil(len(imperial) / 2)
    for see in _PIP_PATRIARCH_SEES:
        add(_pip_city_control(game, see), 3)
    add(_pip_city_control(game, "rome"), 3)
    add(_pip_city_control(game, "salerno"), 1)
    add(_pip_city_control(game, "bari"), 1)
    flags = gv.get("pip_flags") or {}
    if _pip_city_control(game, "canterbury") == "normandy" and (flags.get("lanfranc") or gv.get("pip_lanfranc")):
        add("normandy", 1)
    mosaic = ((gv.get("pip_trade") or {}).get("silk") or {}).get("mosaic")
    if mosaic in dice:
        dice[mosaic] += 1
    return dice


# ── PIP hand size (computed authoritatively server-side) ────────────────────
# Cards next turn = (cards from key count, per the power's table) + ruler bonus
# + net card markers. Keys are control markers on a key-shape city. The client
# only DISPLAYS this; the server owns it so the count can't be inflated.
# Every city drawn as a KEY (shape "key") on the board. KEEP IN SYNC with
# frontend/castle/static/data/pip-board.json — the client counts keys for VP
# from the board, the server counts them for hand size from this set, and the
# two must agree. (Regensburg is the Bavarian key; Straubing is a plain space.)
_PIP_KEY_CITIES = frozenset({
    "fustat", "jerusalem", "damascus", "aleppo", "antioch", "ani", "trebizond",
    "iconium", "nicaea", "constantinople", "kyiv", "krakow", "esztergom",
    "szekesfehervar", "salonika", "venice", "milan", "bologna", "florence",
    "rome", "salerno", "palermo", "mahdia", "prague", "regensburg", "magdeburg",
    "mainz", "strasbourg", "cologne", "aachen", "lyon", "rouen", "london",
    "winchester",
})
_PIP_HAND_AUTOWIN = {"seljuk": 12, "byzantium": 11, "hre": 17, "normandy": 10, "papacy": 8}
_PIP_KEYS_CARDS = {   # cards granted at each key count (index) per power
    "seljuk":    [1, 2, 2, 3, 3, 3, 4, 4, 4, 5, 5, 5],
    "byzantium": [1, 1, 2, 3, 3, 4, 4, 5, 5, 5, 6],
    "hre":       [1, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8],
    "normandy":  [1, 2, 2, 3, 3, 4, 4, 5, 5, 6],
    "papacy":    [1, 1, 2, 2, 3, 3, 4, 4],
}
_PIP_RULER_BONUS_CARDS = {
    "leo_ix": 0, "nicholas_ii": 0, "benedict_x": 0, "stephan_x": 1, "honorius_ii": 0,
    "alexander_ii": 1, "gregory_vii": 3, "matthew_i": 1, "victor_iii": 1, "clement_iii": 2,
    "urban_ii": 2, "theophilus_i": 2, "john_xx": 1, "gregory_viii": 1, "sylvester_iv": 1,
    "paschal_ii": 1, "empress_agnes": 0, "henry_iv": 0, "william_ii": 3, "robert_ii": 2,
    "theodora": 0, "michael_vi": 0, "isaac_i": 1, "constantine_x": 0, "romanos_iv": 0,
    "michael_vii": 0, "alexios_i": 2, "tughril": 4, "alp_arslan": 3, "malik_shah": 2,
    "kilij_arslan_i": 1, "regency": 0,
}


def _pip_key_counts(game) -> dict:
    markers = (game.game_variables or {}).get("pip_markers") or []
    # A key in unrest or plague counts for neither VP nor hand size.
    unrest = {m.get("city") for m in markers
              if isinstance(m, dict) and m.get("kind") in ("unrest", "plague")}
    counts = {p: 0 for p in _PIP_MAJOR_FACTIONS}
    for m in markers:
        if (isinstance(m, dict) and m.get("kind") == "control"
                and m.get("city") in _PIP_KEY_CITIES and m.get("city") not in unrest
                and m.get("power") in counts):
            counts[m["power"]] += 1
    return counts


def _pip_keys_cards(power: str, k: int) -> int:
    tbl = _PIP_KEYS_CARDS.get(power)
    if not tbl or k < 0:
        return 0
    lim = _PIP_HAND_AUTOWIN.get(power, len(tbl))
    return tbl[-1] if k >= lim else tbl[k]


def _pip_card_marker_list(v) -> list:
    """A power's card markers as a list of {sign, note}. Migrates the old numeric
    format (e.g. -2 = two −1 markers), as the frontend's _pipParseCardMarkers does."""
    if isinstance(v, list):
        return [m for m in v if isinstance(m, dict)]
    try:
        n = int(v or 0)
    except (TypeError, ValueError):
        return []
    return [{"sign": -1 if n < 0 else 1, "note": ""} for _ in range(abs(n))]


def _pip_apply_ruler_falls_ill(game, target: str) -> None:
    """PIP-037 Ruler Falls Ill played as an event: the target's ruler has admin 0
    for the rest of the turn and takes a −1 card marker (dropped after the next
    deal by _pip_clear_ruler_falls_ill). Done here, not in the client, so every
    way of playing the card (hand, edict, API) gets the same effect."""
    gv = dict(game.game_variables or {})
    cards = dict(gv.get("pip_card_markers") or {})
    cards[target] = _pip_card_marker_list(cards.get(target)) + [{"sign": -1, "note": "Ruler Falls Ill"}]
    gv["pip_card_markers"] = cards
    rm = dict(gv.get("ruler_modifiers") or {})
    rm[target] = {**(rm.get(target) or {}), "pip_admin_zero": True}
    gv["ruler_modifiers"] = rm
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")


_PIP_COURT_INTRIGUES_NOTE = "Court Intrigues"


def _pip_court_intrigues_target(db, game) -> Optional[str]:
    """The power Court Intrigues (PIP-103) sits in front of, or None if it is not
    on the table. Games where it entered play before targets were recorded fall
    back to Byzantium, as the client does."""
    inst = (
        db.query(models.CastleGameCardInstance)
        .join(models.CastleCard)
        .filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.state == "in_play",
            models.CastleCard.card_natural_id == "PIP-103",
        )
        .first()
    )
    if inst is None:
        return None
    meta = ((game.game_variables or {}).get("pip_table_meta") or {}).get(str(inst.id)) or {}
    return meta.get("target") or "byzantium"


def _pip_has_card_worth(db, game, player, cp: int) -> bool:
    """Whether the player holds a regular card (one that counts against the admin
    limit) worth at least `cp` CP."""
    from sqlalchemy.orm import joinedload
    rows = (
        db.query(models.CastleGameCardInstance)
        .options(joinedload(models.CastleGameCardInstance.card))
        .filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.state == "in_hand",
            models.CastleGameCardInstance.held_by_player_id == player.id,
        ).all()
    )
    return any(
        inst.deck_type not in _NON_REGULAR_DECK_TYPES
        and not _is_home(inst.card) and not _is_mandatory(inst.card)
        and (inst.card.ops_value or 0) >= cp
        for inst in rows
    )


def _pip_set_court_intrigues_markers(game, power: str, n: int) -> None:
    """Replace the power's Court Intrigues −1 card markers with n of them. They
    reduce the next deal and are dropped after it with the Ruler Falls Ill ones."""
    gv = dict(game.game_variables or {})
    cards = dict(gv.get("pip_card_markers") or {})
    arr = _pip_card_marker_list(cards.get(power))
    kept = [m for m in arr if m.get("note") != _PIP_COURT_INTRIGUES_NOTE]
    if len(kept) == len(arr) and n == 0:
        return
    cards[power] = kept + [{"sign": -1, "note": _PIP_COURT_INTRIGUES_NOTE} for _ in range(n)]
    gv["pip_card_markers"] = cards
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")


def _pip_hand_size(game, power: str) -> int:
    rulers = (game.game_variables or {}).get("rulers") or {}
    rk = rulers.get(power) or PIP_INITIAL_RULERS.get(power)
    ruler_bonus = _PIP_RULER_BONUS_CARDS.get(rk, 0)
    cards = _pip_card_marker_list(((game.game_variables or {}).get("pip_card_markers") or {}).get(power))
    net = sum(-1 if m.get("sign", 1) < 0 else 1 for m in cards)
    keys = _pip_key_counts(game).get(power, 0)
    return max(0, _pip_keys_cards(power, keys) + ruler_bonus + net)


def _pip_recompute_hand_sizes(db, game) -> None:
    """Set cards_next_turn for every major from the authoritative formula."""
    if game.game_type_code != "pip":
        return
    for p in game.players:
        if p.status == "confirmed" and p.faction in _PIP_MAJOR_FACTIONS:
            p.cards_next_turn = _pip_hand_size(game, p.faction)
    db.flush()


def _pip_return_falls_ill_to_deck(db, game, turn, user_id, user_name) -> bool:
    """PIP-037 Ruler Falls Ill leaves play at the turn change and goes BACK into
    the deck (not discarded), so it can be drawn again. Also clears its on-table
    meta. Called just BEFORE the Winter deal; the caller reshuffles if this
    returns True so the card has a chance to come out this deal. Returns True if
    a card was returned."""
    if game.game_type_code != "pip":
        return False
    stuck = (
        db.query(models.CastleGameCardInstance)
        .join(models.CastleCard)
        .filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.state == "in_play",
            models.CastleCard.card_natural_id == "PIP-037",
        )
        .all()
    )
    if not stuck:
        return False
    for inst in stuck:
        inst.state = "in_deck"
        inst.held_by_player_id = None
        inst.draw_order = None
    gv = dict(game.game_variables or {})
    meta = gv.get("pip_table_meta") or {}
    new_meta = {k: v for k, v in meta.items()
                if (v or {}).get("card_natural_id") != "PIP-037"}
    if len(new_meta) != len(meta):
        gv["pip_table_meta"] = new_meta
        game.game_variables = gv
        from sqlalchemy.orm.attributes import flag_modified
        flag_modified(game, "game_variables")
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "pip_ruler_falls_ill_recycled", {})
    return True


def _pip_clear_ruler_falls_ill(db, game, turn, user_id, user_name) -> None:
    """Drop the −1 "Ruler Falls Ill" and "Court Intrigues" card markers. Called AFTER the Winter deal,
    so the −1 has already reduced that deal. (The card itself is returned to the
    deck before the deal by _pip_return_falls_ill_to_deck; the admin→0 modifier
    is wiped with ruler_modifiers at the turn change.)"""
    if game.game_type_code != "pip":
        return
    gv = dict(game.game_variables or {})
    cards = gv.get("pip_card_markers") or {}
    new_cards, cards_changed = {}, False
    for power, raw in cards.items():
        arr = _pip_card_marker_list(raw)
        kept = [m for m in arr if m.get("note") not in ("Ruler Falls Ill", _PIP_COURT_INTRIGUES_NOTE)]
        if len(kept) != len(arr) or not isinstance(raw, list):
            cards_changed = True
        new_cards[power] = kept
    if cards_changed:
        gv["pip_card_markers"] = new_cards
        game.game_variables = gv
        from sqlalchemy.orm.attributes import flag_modified
        flag_modified(game, "game_variables")
        db.flush()
        _log(db, game.id, turn, user_id, user_name, "pip_ruler_falls_ill_cleared", {})


# The five "sister" active-event cards sit on the table as reminders once played,
# then leave play (→ removed) at the end of the turn.
_PIP_SISTER_ACTIVE_CARDS = ("PIP-076", "PIP-083", "PIP-087", "PIP-089", "PIP-092")


def _pip_end_turn_active_cleanup(db, game, turn, user_id, user_name) -> None:
    """Turn-change housekeeping for PIP on-table cards: discard the PIP-037
    Ruler-Falls-Ill reminder (and its marker), and remove the five sister
    active-event cards that expire at end of turn."""
    if game.game_type_code != "pip":
        return
    _pip_clear_ruler_falls_ill(db, game, turn, user_id, user_name)

    sisters = (
        db.query(models.CastleGameCardInstance)
        .join(models.CastleCard)
        .filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.state == "in_play",
            models.CastleCard.card_natural_id.in_(_PIP_SISTER_ACTIVE_CARDS),
        )
        .all()
    )
    if not sisters:
        return
    ids = {str(i.id) for i in sisters}
    names = [i.card.card_natural_id for i in sisters]
    for inst in sisters:
        inst.state = "removed"
        inst.held_by_player_id = None
    gv = dict(game.game_variables or {})
    meta = gv.get("pip_table_meta") or {}
    new_meta = {k: v for k, v in meta.items() if k not in ids}
    if len(new_meta) != len(meta):
        gv["pip_table_meta"] = new_meta
        game.game_variables = gv
        from sqlalchemy.orm.attributes import flag_modified
        flag_modified(game, "game_variables")
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "pip_active_cards_removed", {"cards": names})


def _pip_deal_blocking_pauses(game) -> list:
    """The Winter pauses that must resolve before the cards are dealt: the
    Papal Conclave (the new Pope changes hand sizes) and Romanos IV's unrest
    (unrest in a key drops it from the Byzantine card count)."""
    gv = game.game_variables or {}
    out = []
    if (gv.get("pip_conclave") or {}).get("active"):
        out.append("pope_election")
    if (gv.get("pip_romanos") or {}).get("active"):
        out.append("romanos")
    return out


def _pip_deal_deferred_hands(db, game, user_id, user_name) -> bool:
    """If a Winter deal was deferred until the Winter pauses resolved (Pope
    election, Romanos' unrest), recompute the (now-correct) hand sizes and deal
    home cards + hands. Does nothing while any pause is still open — the LAST
    pause to resolve is the one that deals. Returns True if a deal was done."""
    gv = dict(game.game_variables or {})
    pending = gv.get("pip_deal_pending")
    if not pending:
        return False
    if _pip_deal_blocking_pauses(game):
        return False
    turn = int(pending.get("turn") or game.current_turn or 1)
    gv.pop("pip_deal_pending", None)
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    _pip_recompute_hand_sizes(db, game)
    # Ruler Falls Ill returns to the deck + reshuffle before this (deferred) deal.
    if _pip_return_falls_ill_to_deck(db, game, turn, user_id, user_name):
        _shuffle_deck(db, game.id)
    _deal_home_cards(db, game, turn, user_id, user_name)
    drawn_counts = _auto_draw_for_players(db, game, turn, user_id, user_name)
    _log(db, game.id, turn, user_id, user_name, "pip_winter_hands_dealt",
         {"after": pending.get("after") or ["pope_election"]})
    # The end-of-turn recap was skipped during the deferral — log it now with the
    # real counts, so the journal still shows what each power was dealt.
    _log_cards_recap(db, game, turn, user_id, user_name, drawn_counts)
    # Expire on-table cards now that the (deferred) deal has used their markers.
    _pip_end_turn_active_cleanup(db, game, turn, user_id, user_name)
    return True


def _pip_winter_mortality(db, game, old_turn, user_id, user_name) -> None:
    """Winter step 16: roll natural mortality for each faction's current ruler,
    resolve deterministic successions, and open a Conclave on a Pope's death.
    No rolls in Turn 6's Winter (the game is over)."""
    if game.game_type_code != "pip" or old_turn >= 6:
        return
    gv = dict(game.game_variables or {})
    rulers = dict(gv.get("rulers") or {})
    for faction in ("seljuk", "byzantium", "hre", "normandy", "papacy"):
        cur = rulers.get(faction) or PIP_INITIAL_RULERS.get(faction)
        if not cur:
            continue
        has_check, died, die, thr = _pip_ruler_mortality_roll(cur, old_turn, rng_for(db, game))
        if not has_check:
            continue
        # Publish the mortality roll (survived or died) so it's in the journal.
        _log(db, game.id, old_turn, user_id, user_name, "pip_mortality_roll",
             {"faction": faction, "ruler": cur, "die": die, "threshold": thr,
              "died": died, "auto": die is None})
        if not died:
            continue
        from .games.pip import winter as _pipw
        succ = _pipw.successor(faction, cur)
        if succ == "conclave":
            _log(db, game.id, old_turn, user_id, user_name, "pip_ruler_died_natural",
                 {"faction": faction, "ruler": cur, "successor": "conclave"})
            _pip_open_conclave(db, game, cur, old_turn, user_id, user_name)
        else:
            kill_ruler(db, game, faction, user_id, user_name, successor=succ)
            _log(db, game.id, old_turn, user_id, user_name, "pip_ruler_died_natural",
                 {"faction": faction, "ruler": cur, "successor": succ})
        gv = dict(game.game_variables or {})
        rulers = dict(gv.get("rulers") or {})


def _pip_conclave_require(game) -> dict:
    con = dict((game.game_variables or {}).get("pip_conclave") or {})
    if not con.get("active"):
        raise ValueError("No Conclave is in progress")
    return con


def _pip_conclave_choose(db, game, pope_key, user_id, user_name) -> None:
    """Simple Conclave: the die-winner picks the next Pope."""
    con = _pip_conclave_require(game)
    if con.get("mode") != "simple":
        raise ValueError("This Conclave is not in the simple mode")
    if pope_key not in (con.get("candidates") or []):
        raise ValueError("Not an available candidate")
    _pip_seat_pope(db, game, pope_key, con.get("dead_pope"), con.get("new_turn"),
                   user_id, user_name, "conclave-simple",
                   retire_dead=con.get("retire_dead", True))


def _pip_conclave_set_dice(db, game, dice, user_id, user_name) -> None:
    con = _pip_conclave_require(game)
    if con.get("mode") != "complex":
        raise ValueError("Not a reformed Conclave")
    cur = dict(con.get("dice") or {})
    for p in ("seljuk", "byzantium", "hre", "normandy", "papacy"):
        if p in dice:
            cur[p] = max(0, int(dice[p]))
    con["dice"] = cur
    _pip_conclave_save(game, con)
    db.flush()


def _pip_conclave_save(game, con) -> None:
    gv = dict(game.game_variables or {})
    gv["pip_conclave"] = con
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")


def _pip_conclave_require_complex(game):
    con = _pip_conclave_require(game)
    if con.get("mode") != "complex":
        raise ValueError("Not a reformed Conclave")
    return con


def _pip_conclave_assign(db, game, power, allocation, user_id, user_name) -> None:
    """Reformed Conclave, after the roll: a power assigns its votes freely among
    the candidates (it may split them), in secret. When every power that has
    votes has assigned, all are revealed together (PIP aid, Voting)."""
    con = _pip_conclave_require_complex(game)
    if con.get("sub") != "assign":
        raise ValueError("Votes are assigned after the roll: roll the Conclave first")
    have = int((con.get("votes") or {}).get(power, 0))
    if have <= 0:
        raise ValueError(f"{power} has no votes this round")
    if power in (con.get("assign") or {}):
        raise ValueError(f"{power} has already assigned its votes")
    cands = set(con.get("candidates") or [])
    clean = {}
    for cand, n in (allocation or {}).items():
        n = int(n)
        if cand not in cands:
            raise ValueError(f"Not an available candidate: {cand}")
        if n < 0:
            raise ValueError("Votes cannot be negative")
        if n:
            clean[cand] = n
    if sum(clean.values()) != have:
        raise ValueError(f"{power} has {have} vote(s) and must assign all of them (assigned {sum(clean.values())})")
    assign = dict(con.get("assign") or {})
    assign[power] = clean
    con["assign"] = assign
    _pip_conclave_save(game, con)
    db.flush()
    _log(db, game.id, con.get("new_turn"), user_id, user_name, "pip_conclave_assigned", {"power": power})
    voters = [p for p, v in (con.get("votes") or {}).items() if int(v or 0) > 0]
    if all(p in assign for p in voters):
        _pip_conclave_reveal(db, game, con, user_id, user_name)


def _pip_conclave_reveal(db, game, con, user_id, user_name) -> None:
    """Reveal every power's assignment; a candidate with more than half of all
    votes cast is elected, otherwise white smoke fails and the dice are rolled
    again from scratch."""
    assign = con.get("assign") or {}
    tally = {}
    for alloc in assign.values():
        for cand, n in alloc.items():
            tally[cand] = tally.get(cand, 0) + int(n)
    total = sum(tally.values())
    winner = next((c for c, n in tally.items() if n * 2 > total), None)
    con["tally"] = tally
    _log(db, game.id, con.get("new_turn"), user_id, user_name, "pip_conclave_reveal",
         {"round": con.get("round"), "assign": assign, "tally": tally, "winner": winner})
    if winner:
        gv = dict(game.game_variables or {})
        flags = dict(gv.get("pip_flags") or {})
        if flags.get("simoniac"):          # the Simoniac Conclave is a one-shot
            flags["simoniac"] = False
            gv["pip_flags"] = flags
            game.game_variables = gv
            from sqlalchemy.orm.attributes import flag_modified
            flag_modified(game, "game_variables")
            db.flush()
        _pip_seat_pope(db, game, winner, con.get("dead_pope"), con.get("new_turn"),
                       user_id, user_name, "conclave-vote",
                       retire_dead=con.get("retire_dead", True))
        return
    con["sub"] = "reroll"
    con["assign"] = {}
    _pip_conclave_save(game, con)
    db.flush()


def _pip_conclave_declare(db, game, power, count, user_id, user_name) -> None:
    """Simoniac Conclave: a power secretly locks in how many cards it discards
    for extra dice. Only the fact that it declared is public until the roll."""
    con = _pip_conclave_require_complex(game)
    if not con.get("simoniac"):
        raise ValueError("The Simoniac Conclave is not active")
    if con.get("sub") != "setup":
        raise ValueError("Discards are locked")
    d = dict(con.get("discards") or {})
    dec = dict(con.get("declared") or {})
    d[power] = max(0, int(count))
    dec[power] = True
    con["discards"] = d
    con["declared"] = dec
    _pip_conclave_save(game, con)
    db.flush()
    _log(db, game.id, con.get("new_turn"), user_id, user_name,
         "pip_conclave_declare", {"power": power})


def _pip_conclave_roll(db, game, user_id, user_name) -> None:
    """Roll every power's dice (base + Simoniac discards); each 5-6 is a vote.
    The votes are then assigned in secret (see _pip_conclave_assign). After a
    failed vote the same dice are rolled again from scratch."""
    con = _pip_conclave_require_complex(game)
    if con.get("sub") not in ("setup", "reroll"):
        raise ValueError("The votes of this round are still being assigned")
    if con.get("simoniac") and con.get("sub") == "setup":
        undeclared = [p for p in _PIP_MAJOR_FACTIONS if not (con.get("declared") or {}).get(p)]
        if undeclared:
            raise ValueError(f"Simoniac Conclave: waiting for {', '.join(undeclared)} to lock in their discards")
    base = con.get("dice") or {}
    disc = (con.get("discards") or {}) if con.get("simoniac") else {}
    votes, rolls = {}, {}
    for p in sorted(_PIP_MAJOR_FACTIONS):
        n = int(base.get(p, 0)) + int(disc.get(p, 0))
        faces = rng_for(db, game).dice(n, why=f"PIP conclave votes: {p}")
        rolls[p] = faces
        votes[p] = sum(1 for d in faces if d >= 5)
    con["votes"] = votes
    con["assign"] = {}
    con["tally"] = {}
    con["round"] = int(con.get("round", 0)) + 1
    _log(db, game.id, con.get("new_turn"), user_id, user_name, "pip_conclave_roll",
         {"round": con["round"], "votes": votes, "rolls": rolls, "discards": disc})
    if sum(votes.values()) == 0:
        con["sub"] = "reroll"             # nobody rolled a 5-6: roll again
    else:
        con["sub"] = "assign"
    _pip_conclave_save(game, con)
    db.flush()


def _pip_conclave_reroll(db, game, user_id, user_name) -> None:
    """Moderator reset of the current round: drop rolled votes and assignments
    so the dice can be rolled again (the dice themselves stay)."""
    con = _pip_conclave_require_complex(game)
    con["sub"] = "reroll" if con.get("round") else "setup"
    con["votes"] = {}
    con["assign"] = {}
    con["tally"] = {}
    _pip_conclave_save(game, con)
    db.flush()
    _log(db, game.id, con.get("new_turn"), user_id, user_name,
         "pip_conclave_reroll", {"round": con.get("round")})


def pip_open_pope_conclave(db, game, user_id, user_name, renounce=False) -> None:
    """A Pope dies (or Benedict X renounces) mid-turn: open the election for the
    CURRENT turn instead of letting whoever pressed RIP hand-pick a successor.
    Depending on state this seats an automatic successor (Leo IX → Nicholas II,
    Gregory VII by Turn-4 acclamation, or a Regency when no candidate is free),
    runs the simple Papacy-vs-HRE chooser roll, or arms the reformed Conclave."""
    if game.game_type_code != "pip":
        raise ValueError("Papal Conclaves are a PIP-only concept")
    if ((game.game_variables or {}).get("pip_conclave") or {}).get("active"):
        raise ValueError("A Papal Conclave is already in progress")
    rulers = dict((game.game_variables or {}).get("rulers") or {})
    cur = rulers.get("papacy") or PIP_INITIAL_RULERS.get("papacy")
    if not cur:
        raise ValueError("No sitting Pope to replace")
    turn = _current_turn(db, game.id)
    # winter_turn + 1 == the turn the new Pope takes office; mid-turn that is the
    # current turn, so pass turn - 1.
    _pip_open_conclave(db, game, cur, turn - 1, user_id, user_name, retire=not renounce)


# Normandy's two opening cards, dealt straight into its hand on Turn 0.
_PIP_NORMAN_PREGAME_CARDS = ("PIP-013", "PIP-018")


def _pip_deal_norman_pregame(
    db: Session, game: models.CastleGame, turn: int,
    user_id: Optional[int], user_name: str,
) -> None:
    """Put Normandy's two opening cards (Favorable Terrain, Leadership) into its
    hand. Creating the instances here means _add_new_turn_cards will skip them
    when their available_from_turn arrives (it skips cards already instanced)."""
    normandy = next(
        (p for p in game.players
         if p.faction == "normandy" and p.status == "confirmed"),
        None,
    )
    if normandy is None:
        return
    for nat_id in _PIP_NORMAN_PREGAME_CARDS:
        card = db.query(models.CastleCard).filter(
            models.CastleCard.game_type_code == "pip",
            models.CastleCard.card_natural_id == nat_id,
        ).first()
        if card is None:
            continue  # not imported yet — skip gracefully
        already = db.query(models.CastleGameCardInstance).filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.card_id == card.id,
        ).first()
        if already is not None:
            continue
        inst = models.CastleGameCardInstance(
            game_id=game.id,
            card_id=card.id,
            deck_type=card.deck_type,
            state="in_hand",
            held_by_player_id=normandy.id,
            turn_entered=turn,
        )
        db.add(inst)
        db.flush()
        _log(db, game.id, turn, user_id, user_name, "pip_norman_pregame_card", {
            "card_name": card.name,
            "card_natural_id": card.card_natural_id,
            "faction": "normandy",
        }, card_instance_id=inst.id)


_IE_INITIAL = None


def _ie_clear_card_markers(db: Session, game: models.CastleGame, turn: int,
                           user_id: Optional[int], user_name: str) -> None:
    """IE 10.3: every plus/minus card marker on a player display goes once the
    turn's cards are dealt (those waiting on the Turn Track stay)."""
    gv = dict(game.game_variables or {})
    markers = gv.get("ie_markers")
    if not isinstance(markers, list):
        return
    from .games.ie import winter as _iew      # the decision (PR 10)
    keep, removed = _iew.card_markers_after_deal(markers)
    if not removed:
        return
    gv["ie_markers"] = keep
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "message", {
        "text": f"🃏 {len(markers) - len(gv['ie_markers'])} card marker(s) removed from the player displays after the deal (10.3).",
        "faction": "moderator",
    })


def _ie_board_initial() -> list:
    """The Campaign set-up of the IE map (frontend/castle/static/data/ie-board.json)."""
    global _IE_INITIAL
    if _IE_INITIAL is None:
        import json, os
        path = os.path.join(os.path.dirname(__file__), "..", "..", "..", "frontend", "castle", "static", "data", "ie-board.json")
        try:
            with open(path, encoding="utf-8") as f:
                _IE_INITIAL = json.load(f).get("initialMarkers", [])
        except Exception:
            _IE_INITIAL = []
    return _IE_INITIAL


def _ie_initial_setup(
    db: Session, game: models.CastleGame, turn: int,
    user_id: Optional[int], user_name: str,
) -> None:
    """Set IE initial VP (all 0) and per-faction hand sizes, then deal the
    starting main-deck hands. IE has no treasures, colonies, loot or special
    boards; National Goals and the Great War deck are handled separately."""
    players = {
        p.faction: p for p in game.players
        if p.status == "confirmed" and p.faction != "moderator"
    }

    for faction, vp in _INITIAL_VP_BY_GAME["ie"].items():
        if faction in players:
            players[faction].current_vp = vp

    for faction, size in _HAND_SIZES_BY_GAME["ie"].items():
        if faction in players:
            players[faction].cards_next_turn = size

    # Every new game plays on the map: switched on from the start with the
    # 1850 Campaign set-up (Playbook, Scenario 1).
    gv = dict(game.game_variables or {})
    if not gv.get("ie_board"):
        import copy
        initial = _ie_board_initial()
        if initial:
            gv["ie_board"] = True
            gv["ie_markers"] = copy.deepcopy(initial)
            game.game_variables = gv
    # IE-1: a new game plays with the sequence of play, its rules in "enforce" from 23 Dec 2026
    # (games/ie/sequence.py; the games created before keep playing without it)
    from .games.ie import sequence_db as _ie_seq
    game.game_variables = _ie_seq.new_game(game.game_variables or {}, turn)
    db.flush()

    # Seed each faction's private National Goals deck (8 cards per power, 9 for Austria: rule 2.4).
    _ie_seed_ng_decks(db, game, turn, user_id, user_name)

    # Deal initial main-deck hands (cards_next_turn each).
    _auto_draw_for_players(db, game, turn, user_id, user_name)


# ── Imperial Elegy: National Goals & the Great War ─────────────────────────────
IE_NG_DRAW_TURNS = (1, 3, 5)
IE_NEW_ADMIN_CARD = "IE-022"
IE_DUAL_MONARCHY_CARD = "IE-047"
IE_UNIFICATION_CARD = "IE-208"  # German National Goal: Unification
IE_WAR_MAX_TURN = 5
IE_ADMIN_LIMIT_DEFAULT = 1
IE_ADMIN_LIMIT = {"uk": 2}  # the UK may pass holding 2 cards; everyone else 1
IE_CHAIN_MAX = 2  # up to 2 cards may be chained (spent together with a final card)


def _ie_all_players_passed(game: models.CastleGame) -> bool:
    """True when every confirmed non-moderator player has passed this round."""
    confirmed = [
        p for p in game.players
        if p.status == "confirmed" and p.faction != "moderator"
    ]
    return bool(confirmed) and all(p.passed_current_turn for p in confirmed)


def _ie_shuffle_ng(
    db: Session, game: models.CastleGame,
    player: Optional[models.CastleGamePlayer] = None,
) -> None:
    """Assign a random draw_order to the in_deck National Goals cards. When
    ``player`` is given, only that faction's mini-deck is reshuffled."""
    q = db.query(models.CastleGameCardInstance).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleGameCardInstance.deck_type == "ng",
        models.CastleGameCardInstance.state == "in_deck",
    )
    if player is not None:
        q = q.filter(models.CastleGameCardInstance.held_by_player_id == player.id)
    cards = q.all()
    cards = sorted(cards, key=lambda i: i.id)
    positions = list(range(1, len(cards) + 1))
    positions = rng_for(db, game).shuffled(positions, why="IE National Goals shuffle")
    for inst, pos in zip(cards, positions):
        inst.draw_order = pos
    db.flush()


def _ie_seed_ng_decks(
    db: Session, game: models.CastleGame, turn: int,
    user_id: Optional[int], user_name: str,
) -> int:
    """Instantiate every National Goal card as a private, face-down per-faction
    card (state=in_deck, held_by_player_id=owner, secret=True). The owning
    faction is read from the card's home_card_faction (used here as card_faction)."""
    players_by_faction = {
        p.faction: p for p in game.players
        if p.status == "confirmed" and p.faction != "moderator"
    }
    ng_cards = db.query(models.CastleCard).filter(
        models.CastleCard.game_type_code == game.game_type_code,
        models.CastleCard.deck_type == "ng",
    ).all()
    seeded = 0
    from .games.ie import cards as _ie_cards
    for card in ng_cards:
        owner = players_by_faction.get(card.home_card_faction)
        if owner is None:
            continue  # faction not in this game
        if (_ie_cards.get(card.card_natural_id) or _ie_cards.NONE).req == "scenario_1870_or_1880":
            continue  # 2.4: IE-231 is Austria's ninth, not used in the 1850 Campaign (the only one CASTLE sets up)
        db.add(models.CastleGameCardInstance(
            game_id=game.id,
            card_id=card.id,
            deck_type="ng",
            state="in_deck",
            held_by_player_id=owner.id,
            secret=True,
            turn_entered=turn,
        ))
        seeded += 1
    db.flush()
    if seeded:
        _ie_shuffle_ng(db, game)
        _log(db, game.id, turn, user_id, user_name, "ng_decks_seeded", {"cards": seeded})
    return seeded


def ie_ng_players_pending(db: Session, game: models.CastleGame, turn: int) -> list[str]:
    """Return the factions that still owe a National Goals selection this turn."""
    pending = []
    for p in game.players:
        if p.status != "confirmed" or p.faction == "moderator":
            continue
        done = turn in ((p.extra_state or {}).get("ng_selected_turns") or [])
        if not done:
            pending.append(p.faction)
    return pending


def ie_ng_draw(
    db: Session, game: models.CastleGame, player: models.CastleGamePlayer,
    user_id: int, user_name: str, *, new_admin: bool = False,
) -> list[models.CastleGameCardInstance]:
    """Draw 3 National Goals from the player's own deck into a pending
    selection (state=ng_selecting). The player then keeps 1 via ie_ng_select."""
    if game.game_type_code != "ie":
        raise ValueError("National Goals are only available in Imperial Elegy")
    if game.status != "active":
        raise ValueError("Game is not active")
    if (game.game_variables or {}).get("great_war"):
        raise ValueError("National Goals cannot be drawn during the Great War")

    turn = _current_turn(db, game.id)
    extra = dict(player.extra_state or {})

    if new_admin:
        if not extra.get("pending_new_admin"):
            raise ValueError("No New Administration redraw is pending")
    else:
        if turn not in IE_NG_DRAW_TURNS:
            raise ValueError("National Goals are only drawn at the end of turns 1, 3 and 5")
        if not _ie_all_players_passed(game):
            raise ValueError("National Goals are drawn after everyone has passed")
        if turn in (extra.get("ng_selected_turns") or []):
            raise ValueError("You have already chosen your National Goal this turn")

    pending = db.query(models.CastleGameCardInstance).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleGameCardInstance.deck_type == "ng",
        models.CastleGameCardInstance.state == "ng_selecting",
        models.CastleGameCardInstance.held_by_player_id == player.id,
    ).count()
    if pending:
        raise ValueError("You already have National Goals drawn — choose one first")

    available = (
        _lock_deck_rows(
            db.query(models.CastleGameCardInstance)
            .filter(
                models.CastleGameCardInstance.game_id == game.id,
                models.CastleGameCardInstance.deck_type == "ng",
                models.CastleGameCardInstance.state == "in_deck",
                models.CastleGameCardInstance.held_by_player_id == player.id,
            )
            .order_by(models.CastleGameCardInstance.draw_order.asc().nullslast(),
                  models.CastleGameCardInstance.id)
        )
        .all()
    )
    if len(available) < 3:
        raise ValueError("Not enough National Goals left in your deck")

    drawn = available[:3]
    for inst in drawn:
        inst.state = "ng_selecting"
        inst.drawn_at = datetime.now(timezone.utc)
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "ng_drawn", {
        "faction": player.faction, "count": 3, "new_admin": new_admin,
    })
    return drawn


def ie_ng_select(
    db: Session, game: models.CastleGame, player: models.CastleGamePlayer,
    keep_instance_id: int, user_id: int, user_name: str, *,
    return_from_hand_instance_id: Optional[int] = None,
) -> models.CastleGameCardInstance:
    """Keep one drawn National Goal (secret, in hand) and return the rest to the
    deck. For a New Administration redraw, an extra card is returned from hand."""
    turn = _current_turn(db, game.id)
    pending = db.query(models.CastleGameCardInstance).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleGameCardInstance.deck_type == "ng",
        models.CastleGameCardInstance.state == "ng_selecting",
        models.CastleGameCardInstance.held_by_player_id == player.id,
    ).all()
    if not pending:
        raise ValueError("You have no National Goals to choose from")
    keep = next((p for p in pending if p.id == keep_instance_id), None)
    if keep is None:
        raise ValueError("The chosen card is not among your drawn National Goals")
    from .games.ie import goals as _ie_goals
    asked = _ie_goals.asked(game, player.faction)
    if asked:                                       # 25.5: the Great War's outbreak asked for it
        from .games.ie import events as _iev
        _iev.answer(db, game, asked, ["card"], keep.id, user_id, user_name)
        _iev.nudge(db, game, user_id, user_name)
        return keep

    extra = dict(player.extra_state or {})
    new_admin = _ie_ng_draw_is_new_admin(db, game, player, extra)
    # New Administration: "Draw three NG cards. Secretly select one and return the other two to
    # your NG deck. Then if you have 4 NG cards return one to the deck." A card from the hand
    # goes back only when keeping this one makes four (2.4: three National Goals are scored).
    held = db.query(models.CastleGameCardInstance).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleGameCardInstance.deck_type == "ng",
        models.CastleGameCardInstance.state == "in_hand",
        models.CastleGameCardInstance.held_by_player_id == player.id,
    ).count()
    must_return = (new_admin or _ie_goals.on(game)) and held + 1 >= 4
    if must_return and not new_admin and return_from_hand_instance_id is None:
        raise ValueError("You would hold 4 National Goals (20.11), so return one from your hand")
    if must_return and return_from_hand_instance_id is None:
        raise ValueError("New Administration: you would hold 4 National Goals, so return one from your hand")
    if new_admin and not must_return and return_from_hand_instance_id is not None:
        raise ValueError(f"New Administration: you hold {held} National Goal{'s' if held != 1 else ''}; "
                         "a card goes back only when you would hold 4")

    # Keep the chosen card (face-down in hand).
    keep.state = "in_hand"
    keep.held_by_player_id = player.id
    keep.secret = True
    keep.turn_entered = turn

    # Return the other drawn cards to the deck (ownership preserved).
    for inst in pending:
        if inst.id != keep.id:
            inst.state = "in_deck"
            inst.draw_order = None
            inst.drawn_at = None

    db.flush()                                      # the card just kept may be the one that goes back
    if must_return:
        ret = db.query(models.CastleGameCardInstance).filter(
            models.CastleGameCardInstance.id == return_from_hand_instance_id,
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.deck_type == "ng",
            models.CastleGameCardInstance.state == "in_hand",
            models.CastleGameCardInstance.held_by_player_id == player.id,
        ).first()
        if not ret:
            raise ValueError("The card to return was not found in your National Goals hand")
        ret.state = "in_deck"
        ret.draw_order = None
        ret.secret = True
    if new_admin:
        extra.pop("pending_new_admin", None)
    else:
        done = list(extra.get("ng_selected_turns") or [])
        if turn not in done:
            done.append(turn)
        extra["ng_selected_turns"] = done

    player.extra_state = extra
    db.flush()
    _ie_shuffle_ng(db, game, player)
    _log(db, game.id, turn, user_id, user_name, "ng_selected", {
        "faction": player.faction, "new_admin": new_admin, "returned": bool(must_return),
    })
    from .games.ie import events as _iev
    _iev.nudge(db, game, user_id, user_name)            # New Administration waited for this choice
    return keep


def _ie_ng_draw_is_new_admin(db: Session, game: models.CastleGame, player: models.CastleGamePlayer,
                             extra: dict) -> bool:
    """Whether the three National Goals waiting are New Administration's redraw (IE-022) or the
    turn's own draw (turns 1, 3, 5). The journal line of the draw says it (``ng_drawn``,
    ``new_admin``), and a draw is refused while three are waiting, so the player's last one is it.
    IE-022 (22 Dec 2026): this used to be read from pending_new_admin alone, so the turn's own draw
    made while the redraw was still pending was taken for the redraw: it did not count for the
    turn and, on Turn 1, with no National Goal in hand to give back, could not be chosen."""
    rows = (db.query(models.CastleActionLog.action_data)
            .filter(models.CastleActionLog.game_id == game.id, models.CastleActionLog.action_type == "ng_drawn")
            .order_by(models.CastleActionLog.sequence_number.desc()).all())
    for (d,) in rows:
        if (d or {}).get("faction") == player.faction:
            return bool(d.get("new_admin"))
    return bool(extra.get("pending_new_admin"))


def ie_ng_reveal(
    db: Session, game: models.CastleGame, player: models.CastleGamePlayer,
    instance_id: int, user_id: int, user_name: str,
) -> models.CastleGameCardInstance:
    """Reveal one National Goal from the player's hand — it stays in hand but
    is recorded (face-up) in the log."""
    inst = db.query(models.CastleGameCardInstance).filter(
        models.CastleGameCardInstance.id == instance_id,
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleGameCardInstance.deck_type == "ng",
        models.CastleGameCardInstance.state == "in_hand",
        models.CastleGameCardInstance.held_by_player_id == player.id,
    ).first()
    if not inst:
        raise ValueError("National Goal not found in your hand")
    if not inst.secret:
        raise ValueError("That National Goal has already been revealed")
    inst.secret = False
    db.flush()
    turn = _current_turn(db, game.id)
    _log(db, game.id, turn, user_id, user_name, "ng_revealed", {
        "faction": player.faction,
        "card_name": inst.card.name,
        "card_natural_id": inst.card.card_natural_id,
        "vp": inst.card.ops_value or None,      # a National Goal's VP live in ops_value
    }, card_instance_id=inst.id)
    return inst


def ie_ng_take_unification(
    db: Session, game: models.CastleGame, player: models.CastleGamePlayer,
    user_id: int, user_name: str,
) -> models.CastleGameCardInstance:
    """Turn 1 only — Germany may search their National Goals deck for the
    Unification (IE-208), keep it (revealed) and draw nothing else this turn."""
    if game.game_type_code != "ie":
        raise ValueError("National Goals are only available in Imperial Elegy")
    if game.status != "active":
        raise ValueError("Game is not active")
    if (game.game_variables or {}).get("great_war"):
        raise ValueError("National Goals cannot be drawn during the Great War")
    if player.faction != "germany":
        raise ValueError("Only Germany may take the Unification")
    turn = _current_turn(db, game.id)
    if turn != 1:
        raise ValueError("The Unification can only be taken as the Turn 1 National Goal")
    if not _ie_all_players_passed(game):
        raise ValueError("National Goals are drawn after everyone has passed")
    extra = dict(player.extra_state or {})
    if turn in (extra.get("ng_selected_turns") or []):
        raise ValueError("You have already chosen your National Goal this turn")

    # Don't allow if a random draw is already pending — resolve that first.
    pending = db.query(models.CastleGameCardInstance).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleGameCardInstance.deck_type == "ng",
        models.CastleGameCardInstance.state == "ng_selecting",
        models.CastleGameCardInstance.held_by_player_id == player.id,
    ).count()
    if pending:
        raise ValueError("You already have National Goals drawn — choose one first")

    inst = (
        _lock_deck_rows(
            db.query(models.CastleGameCardInstance)
            .join(models.CastleCard, models.CastleCard.id == models.CastleGameCardInstance.card_id)
            .filter(
                models.CastleGameCardInstance.game_id == game.id,
                models.CastleGameCardInstance.deck_type == "ng",
                models.CastleGameCardInstance.state == "in_deck",
                models.CastleGameCardInstance.held_by_player_id == player.id,
                models.CastleCard.card_natural_id == IE_UNIFICATION_CARD,
            )
        ).first()
    )
    if not inst:
        raise ValueError("The Unification is not in your National Goals deck")

    # Keep it face-up (publicly revealed) in hand; no random draw this turn.
    inst.state = "in_hand"
    inst.held_by_player_id = player.id
    inst.secret = False
    inst.turn_entered = turn
    done = list(extra.get("ng_selected_turns") or [])
    if turn not in done:
        done.append(turn)
    extra["ng_selected_turns"] = done
    player.extra_state = extra
    db.flush()
    _ie_shuffle_ng(db, game, player)
    _log(db, game.id, turn, user_id, user_name, "ng_unification_taken", {
        "faction": player.faction,
        "card_name": inst.card.name,
        "card_natural_id": inst.card.card_natural_id,
        "vp": inst.card.ops_value or None,      # a National Goal's VP live in ops_value
    }, card_instance_id=inst.id)
    return inst


def ie_add_industrialization(
    db: Session, game: models.CastleGame, player: models.CastleGamePlayer,
    delta: int, user_id: int, user_name: str,
) -> int:
    """Adjust a power's Industrialization track by ``delta`` CP (a player plays
    a card for CP and adds its value here). The running total never goes below 0."""
    if game.game_type_code != "ie":
        raise ValueError("Industrialization is only available in Imperial Elegy")
    extra = dict(player.extra_state or {})
    current = int(extra.get("industrialization", 0))
    new_total = max(0, current + int(delta))
    extra["industrialization"] = new_total
    player.extra_state = extra
    db.flush()
    turn = _current_turn(db, game.id)
    _log(db, game.id, turn, user_id, user_name, "ie_industrialization", {
        "faction": player.faction, "delta": int(delta), "total": new_total,
    })
    return new_total


def ie_set_auto_industrialization(
    db: Session, game: models.CastleGame, player: models.CastleGamePlayer,
    on: bool, user_id: int, user_name: str,
) -> bool:
    """The auto industrialization chit (12.13, 20.6): a power that failed its
    Industrialization roll flips its chit to the auto side; in the next end
    phase it industrializes with a card of any CP value played into
    industrialization, and then discards the chit. The players set it (the roll
    is theirs); it stays from turn to turn until taken off."""
    if game.game_type_code != "ie":
        raise ValueError("Industrialization is only available in Imperial Elegy")
    extra = dict(player.extra_state or {})
    if bool(extra.get("auto_industrialization")) == bool(on):
        return bool(on)
    extra["auto_industrialization"] = bool(on)
    player.extra_state = extra
    db.flush()
    _log(db, game.id, _current_turn(db, game.id), user_id, user_name, "ie_auto_industrialization", {
        "faction": player.faction, "on": bool(on),
    })
    return bool(on)


def ie_industrialize(
    db: Session, game: models.CastleGame, user_id: Optional[int], user_name: str,
    reason: str = "button", turn: Optional[int] = None,
) -> dict:
    """The End Phase's Industrialization step (20.6; castle/games/ie/industrialize.py):
    every power with CP in industrialization this turn industrializes (its auto chit)
    or rolls; the industry marker goes up on a success, the auto chit is taken or
    discarded, and the turn's Industrialization CP go back to zero. Once per turn."""
    if game.game_type_code != "ie":
        raise ValueError("Industrialization is only available in Imperial Elegy")
    from .games.ie import industrialize as _ind
    from .games.ie import effects as _eff
    from . import ie_tracks as _iet
    turn = turn if turn is not None else _current_turn(db, game.id)
    gv = dict(game.game_variables or {})
    if gv.get("ie_industrialized_turn") == turn:
        raise ValueError("Industrialization has already been resolved this turn")
    players = {p.faction: p for p in game.players if p.status == "confirmed" and p.faction in _ind.IE_PLAYERS}
    invested = {f: int((p.extra_state or {}).get("industrialization", 0)) for f, p in players.items()}
    invested = {f: cp for f, cp in invested.items() if cp > 0}
    ms = gv.get("ie_markers") if (gv.get("ie_board") and isinstance(gv.get("ie_markers"), list)) else None
    markers = [dict(m) for m in ms if isinstance(m, dict)] if ms is not None else None
    pp = {p: min(_iet.PP_TOP, _iet.power_projection(markers, p)["value"]) for p in _ind.IE_PLAYERS} if markers else {}
    dom = _ind.dominating(pp)
    rng = rng_for(db, game)
    out = []
    for f in _ind.order(invested):
        pl = players[f]
        extra = dict(pl.extra_state or {})
        # IE-021, IE-027: the card's own industrialization is automatic
        by_card = extra.pop("industrialization_card", None)
        auto = bool(extra.get("auto_industrialization")) or bool(by_card)
        bonus = (1 if f in dom else 0) + _eff.industrialization_bonus(gv, turn, f)
        die = None if auto else rng.die(why=f"IE 20.6 Industrialization: {f}")
        r = _ind.roll_one(f, invested[f], auto, bonus, die)
        if by_card:
            r["card"] = by_card
        moved = None
        if r["success"]:
            extra["auto_industrialization"] = False
            if markers is not None:
                m = next((x for x in markers if x.get("type") == f"{f}_industry"), None)
                cells = _iet._numbered(f"pd.{f}.industry.")
                if m and cells:
                    was = _iet._track_at(markers, f"{f}_industry")
                    top = int(cells[-1].rsplit(".", 1)[1])
                    new = min(top, (was or 0) + 1)
                    m["space"] = f"pd.{f}.industry.{new}"
                    moved = {"from": was, "to": new, "top": top}
        else:
            extra["auto_industrialization"] = True
        extra["industrialization"] = 0
        pl.extra_state = extra
        out.append(dict(r, faction=f, cp=invested[f], bonus=bonus, industry=moved))
        _log(db, game.id, turn, user_id, user_name, "ie_industrialization_roll",
             dict(r, faction=f, cp=invested[f], bonus=bonus, industry=moved, reason=reason))
    gv["ie_industrialized_turn"] = turn
    if markers is not None:
        gv["ie_markers"] = markers
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "ie_industrialization_step",
         {"powers": len(out), "dominating": sorted(dom), "reason": reason})
    return {"results": out, "dominating": sorted(dom)}


def ie_set_militarism(
    db: Session, game: models.CastleGame, player: models.CastleGamePlayer,
    choice: Optional[dict], user_id: int, user_name: str,
) -> Optional[dict]:
    """20.1 Militarism: the power's choice for this turn's end phase, an army step
    (placed by hand) or a fort of theirs to maintain; None takes it back."""
    if game.game_type_code != "ie":
        raise ValueError("Militarism is only available in Imperial Elegy")
    from .games.ie import end_phase as _ep
    turn = _current_turn(db, game.id)
    gv = game.game_variables or {}
    if gv.get("ie_end_steps_turn") == turn:
        raise ValueError("This turn's End Phase steps have already been run")
    kind = (choice or {}).get("kind") or None
    if kind and not _ie_all_players_passed(game):
        # Georgios, 13 Dec 2026: chosen early, a later attack may make the choice invalid;
        # every power chooses once all have passed, before the turn ends
        raise ValueError("Militarism (20.1) is chosen once every power has passed, before the turn ends")
    choice = {"kind": kind, "space": (choice or {}).get("space") if kind == "fort" else None, "turn": turn} if kind else None
    if choice:
        markers = gv.get("ie_markers") if isinstance(gv.get("ie_markers"), list) else []
        bad = _ep.militarism_problem(markers, player.faction, choice)
        if bad:
            raise ValueError(bad)
    extra = dict(player.extra_state or {})
    extra["militarism"] = choice
    player.extra_state = extra
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "ie_militarism", {
        "faction": player.faction, "kind": kind, "space": (choice or {}).get("space"),
    })
    from .games.ie import sequence_db as _ie_seq
    gv = game.game_variables or {}
    from .games.ie import end_db as _ie_end_live
    if kind and _ie_end_live.live(game) and gv.get("ie_board") and isinstance(gv.get("ie_markers"), list) \
            and not gv.get("great_war") and not _ie_militarism_missing(db, game):
        # IE-6: with the sequence on, the last choice runs the End Phase at once (P2), so that
        # what the players must choose in it is asked before the turn advance
        ie_end_phase_steps(db, game, user_id, user_name, reason="militarism", turn=turn)
    return choice


def _ie_militarism_missing(db: Session, game: models.CastleGame) -> List[str]:
    """The powers that have not chosen their Militarism (20.1) for this turn's End
    Phase, while it is still to run (the map in use, before the Great War)."""
    gv = game.game_variables or {}
    if game.game_type_code != "ie" or gv.get("great_war") or not (gv.get("ie_board") and isinstance(gv.get("ie_markers"), list)):
        return []
    turn = _current_turn(db, game.id)
    if gv.get("ie_end_steps_turn") == turn:
        return []
    from .games.ie import end_phase as _ep
    return [p.faction for p in game.players
            if p.status == "confirmed" and p.faction in _ep.IE_PLAYERS
            and ((p.extra_state or {}).get("militarism") or {}).get("turn") != turn]


def ie_end_phase_steps(
    db: Session, game: models.CastleGame, user_id: Optional[int], user_name: str,
    reason: str = "button", turn: Optional[int] = None,
) -> dict:
    """The End Phase steps the server does (20.2, 20.5, 20.7, 20.8, 20.10;
    castle/games/ie/end_phase.py), with each power's Militarism choice (20.1).
    Once a turn, before the Great War, on the map."""
    if game.game_type_code != "ie":
        raise ValueError("The End Phase steps are only available in Imperial Elegy")
    from .games.ie import end_phase as _ep
    from . import ie_tracks as _iet
    turn = turn if turn is not None else _current_turn(db, game.id)
    gv = dict(game.game_variables or {})
    if gv.get("great_war"):
        raise ValueError("During the Great War the End Phase follows its own sequence")
    if gv.get("ie_end_steps_turn") == turn:
        raise ValueError("This turn's End Phase steps have already been run")
    if not (gv.get("ie_board") and isinstance(gv.get("ie_markers"), list)):
        raise ValueError("The End Phase steps need the map in use")
    if reason == "button":
        if not _ie_all_players_passed(game):
            raise ValueError("The End Phase steps run once every power has passed")
        missing = _ie_militarism_missing(db, game)
        if missing:
            raise ValueError("Every power chooses its Militarism (20.1) first; still to choose: "
                             + ", ".join(m.replace("_", " ").title() if m != "uk" else "UK" for m in missing))
    import copy
    markers = [copy.deepcopy(m) for m in gv["ie_markers"] if isinstance(m, dict)]
    board = _iet.board()
    counts = {p: _iet.key_counts(markers, p) for p in _ep.IE_PLAYERS}
    militarism = {}
    for p in game.players:
        c = (p.extra_state or {}).get("militarism")
        if p.status == "confirmed" and p.faction in _ep.IE_PLAYERS and c and c.get("turn") == turn:
            militarism[p.faction] = {"kind": c.get("kind"), "space": c.get("space")}
    bonus = dict(gv.get("ie_manpower_bonus") or {})
    from .games.ie import effects as _eff
    from .games.ie import sequence_db as _ie_seq
    from .games.ie import end_db as _ie_end_live
    if _ie_end_live.live(game):
        # IE-6: with the sequence on (and its "end", SEQ.AUTO), the whole End Phase (games/ie/end_steps.py, end_db.py)
        from .games.ie import end_db as _ie_end
        rep = _ie_end.compute(db, game, markers, board, counts, militarism, bonus, turn, extra=_eff.manpower_bonus(gv))
    else:
        rep = _ep.run(markers, board, counts, militarism, bonus, turn, extra=_eff.manpower_bonus(gv))
    seq_part = rep.pop("_seq", None)
    gv["ie_markers"] = markers
    gv["ie_manpower_bonus"] = bonus
    gv["ie_end_steps_turn"] = turn
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "ie_end_phase_steps", dict(rep, reason=reason))
    if seq_part is not None:
        _ie_end.after(db, game, seq_part, user_id, user_name, turn)
    return rep


IE_ALLIANCE_REASONS = {"end_phase": "End Phase (20.9)", "shifting_alliances": "Shifting Alliances",
                       "alliance_system": "Alliance System"}


def _ie_alliance_run(db: Session, game: models.CastleGame, user_id: Optional[int], user_name: str,
                     choice: Optional[str] = None, auto: bool = False) -> dict:
    """Go on with the Alliance Resolution in progress (gv.ie_alliance_res) until a
    player must choose a tie or every power is resolved. auto: ties by a die."""
    from .games.ie import alliances as _al
    from .games.ie import national as _ie_nat
    held = _ie_nat.alliance_hold(db, game, user_id, user_name, auto=auto)    # 33.3: France's free CP first
    if held is not None:
        return {"pending": None, "hold": held}
    import copy
    gv = dict(game.game_variables or {})
    st = copy.deepcopy(gv.get("ie_alliance_res"))
    if not st:
        raise ValueError("No Alliance Resolution is in progress")
    markers = [copy.deepcopy(m) for m in gv["ie_markers"] if isinstance(m, dict)]
    rng = rng_for(db, game)
    turn = st["turn"]
    while st["queue"]:
        p = st["queue"][0]
        pend = st.get("pending") or {}
        rolls = pend.get("rolls") if pend.get("power") == p else None
        pick = choice if pend.get("power") == p else None
        if rolls and auto and pick is None:
            pick = rng.choice(pend["ask"], why=f"IE 8.6 Alliance Resolution: {_al.label(p)}'s tie settled at the turn advance")
        out = _al.resolve(markers, p, lambda why: rng.die(why=why), choice=pick, rolls=rolls, stuck=gv.get("ie_alliance_stuck"))
        if out.get("ask"):
            if auto:
                pick = rng.choice(out["ask"], why=f"IE 8.6 Alliance Resolution: {_al.label(p)}'s tie settled at the turn advance")
                out = _al.resolve(markers, p, lambda why: rng.die(why=why), choice=pick, rolls=out["rolls"],
                                  stuck=gv.get("ie_alliance_stuck"))
                out["by_die"] = True
            else:
                st["pending"] = {"power": p, "ask": out["ask"], "rolls": out["rolls"]}
                gv["ie_alliance_res"] = st
                gv["ie_markers"] = markers
                game.game_variables = gv
                from sqlalchemy.orm.attributes import flag_modified
                flag_modified(game, "game_variables")
                db.flush()
                _log(db, game.id, turn, user_id, user_name, "ie_alliance_tie",
                     {"power": p, "ask": out["ask"], "rolls": out["rolls"], "influence": out["influence"]})
                return {"pending": st["pending"]}
        elif rolls and auto and choice is None:
            out["by_die"] = True
        _al.apply(markers, p, out)
        st["queue"].pop(0)
        st["pending"] = None
        st["done"].append(p)
        _log(db, game.id, turn, user_id, user_name, "ie_alliance_resolved", dict(out, reason=st["reason"]))
        choice = None
    gv.pop("ie_alliance_res", None)
    gv.pop("ie_alliance_stuck", None)
    if st["reason"] == "end_phase":
        gv["ie_alliance_end_turn"] = turn
    gv["ie_markers"] = markers
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    wtt = next((m for m in markers if m.get("type") == "wtt"), None)
    _log(db, game.id, turn, user_id, user_name, "ie_alliance_resolution_done",
         {"reason": st["reason"], "powers": st["done"], "crisis": (wtt or {}).get("space") == "wtt.5"})
    from .games.ie import events as _iev
    _iev.nudge(db, game, user_id, user_name)            # Shifting Alliances, The Alliance System go on
    return {"pending": None, "done": st["done"]}


def ie_alliance_resolution(
    db: Session, game: models.CastleGame, user_id: Optional[int], user_name: str,
    reason: str = "end_phase", auto: bool = False, turn: Optional[int] = None,
) -> dict:
    """Start the Alliance Resolution Step (8.6; castle/games/ie/alliances.py): in the
    End Phase (20.9, once a turn) or for the Shifting Alliances or Alliance System
    events. It stops where a player must choose a tie (ie_alliance_choose)."""
    if game.game_type_code != "ie":
        raise ValueError("The Alliance Resolution is only available in Imperial Elegy")
    if reason not in IE_ALLIANCE_REASONS:
        raise ValueError("Unknown reason for an Alliance Resolution")
    from .games.ie import alliances as _al
    turn = turn if turn is not None else _current_turn(db, game.id)
    gv = dict(game.game_variables or {})
    if gv.get("great_war"):
        raise ValueError("There is no Alliance Resolution during the Great War")
    if not (gv.get("ie_board") and isinstance(gv.get("ie_markers"), list)):
        raise ValueError("The Alliance Resolution needs the map in use")
    if gv.get("ie_alliance_res"):
        raise ValueError("An Alliance Resolution is already in progress")
    if reason == "end_phase" and gv.get("ie_alliance_end_turn") == turn:
        raise ValueError("This turn's End Phase Alliance Resolution has already been done")
    if reason == "end_phase" and not auto and not _ie_all_players_passed(game):
        # the End Phase comes after every power has passed: the MPIT may still change till then
        raise ValueError("The End Phase Alliance Resolution (20.9) comes once every power has passed")
    markers = [m for m in gv["ie_markers"] if isinstance(m, dict)]
    queue = _al.order(markers)
    gv["ie_alliance_res"] = {"reason": reason, "turn": turn, "queue": queue, "done": [], "pending": None}
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "ie_alliance_resolution_start", {
        "reason": reason, "order": [{"power": p, "influence": _al.influence(markers, p)} for p in queue],
        "auto": auto})
    from .games.ie import national as _ie_nat
    _ie_nat.third_republic_offer(db, game, user_id, user_name, auto=auto)    # 33.3: before the resolution
    return _ie_alliance_run(db, game, user_id, user_name, auto=auto)


def ie_alliance_choose(
    db: Session, game: models.CastleGame, player: Optional[models.CastleGamePlayer], kind: str,
    user_id: int, user_name: str, is_admin: bool = False,
) -> dict:
    """The tied power's player (or the moderator) chooses where it shifts (8.6)."""
    st = (game.game_variables or {}).get("ie_alliance_res") or {}
    pend = st.get("pending")
    if not pend:
        raise ValueError("No Alliance Resolution is waiting for a choice")
    if not is_admin and (not player or player.faction != pend["power"]):
        raise ValueError("Only the tied power's player chooses")
    if kind not in pend["ask"]:
        raise ValueError("Choose one of the tied results")
    return _ie_alliance_run(db, game, user_id, user_name, choice=kind)


def _ie_battle_side_player(game: models.CastleGame, markers: list, power: Optional[str]) -> Optional[str]:
    """Who answers for a side: its player, or the player allied to a minor power;
    None for an independent minor power or rebels (answered by the server)."""
    from .hand_sizes import IE_PLAYERS as _P
    from . import ie_tracks as _iet
    if power in _P:
        return power
    for p in _P:
        if power and power in _iet.allied_minors(markers, p):
            return p
    return None


def _ie_battle_view(game: models.CastleGame, st: dict) -> dict:
    """The battle's state, with each side's options worked out from the map now."""
    from .games.ie import battle as _b
    from . import ie_tracks as _iet
    board = _iet.board()
    markers = [m for m in (game.game_variables or {}).get("ie_markers") or [] if isinstance(m, dict)]
    att, dfn = st["att"], st["dfn"]
    hold = set(st.get("hold") or [])               # armies deployed this impulse do not attack (15.2.3)
    af = [u for u in _ie_force(board, markers, st, "att") if u["type"] not in hold]
    df = _ie_force(board, markers, st, "def")
    mods = _b.modifiers(board, markers, att, dfn, af, df)
    if st.get("inside") and not st.get("own_fort") and _b.fort_level(markers, dfn):     # 28.2: within a trench battle
        lvl = _b.fort_level(markers, dfn)
        mods["def"] = [x for x in mods["def"] if x[0] != "Only reduced armies"] + [(f"Fort (level {lvl})", lvl)]
    if st.get("own_fort"):                         # a trench battle: the attacker's own fort (28.1.1)
        mods["def"] = [x for x in mods["def"] if not str(x[0]).startswith("Fort (level")]
    apow = {u["_power"] for u in af}
    dpow = {u["_power"] for u in df}
    from .games.ie import effects as _eff            # Prussian Military Tradition, Dreyfus Affair
    for side, lst in _eff.battle_modifiers(game.game_variables or {}, st.get("turn"), st["attacker"], apow, dpow).items():
        mods[side] = list(mods[side]) + lst
    from .games.ie import responses as _resp         # the combat cards played, New Rifles, New Artillery
    for side, lst in _resp.land_modifiers(game.game_variables or {}, st, af, df).items():
        mods[side] = list(mods[side]) + lst
    from .games.ie import national as _nat           # 33.2: the British 1st Army
    mods["att"], mods["def"] = (list(mods[s]) + _nat.professional_army(game.game_variables or {}, f)
                                for s, f in (("att", af), ("def", df)))
    # IE-5b (games/ie/war_moves.py): an amphibious assault (19.10), Istanbul's fort in the Dardanelles (3.4.1)
    if st.get("amphibious"):
        mods["att"] = list(mods["att"]) + [("Amphibious assault (19.10)", -1)]
    if st.get("fort_from") and not _b.fort_level(markers, dfn) and _b.fort_level(markers, st["fort_from"]):
        mods["def"] = list(mods["def"]) + [(f"Fort in {st['fort_from']} (3.4.1)", _b.fort_level(markers, st["fort_from"]))]
    main_def = st.get("main_defender") or _b.main_defender(board, df)[0]
    after = st.get("step") not in ("att", "def")
    support = {"att": _b.support_options(board, markers, att, dfn, "att", st["attacker"], dpow - apow),
               "def": _b.support_options(board, markers, att, dfn, "def", main_def, apow - dpow)}
    from .games.ie import war_left as _wl            # K-3, Professional Army, trench support (nothing without ie_seq)
    support = _wl.own_side(game.game_variables or {}, st, main_def, support)          # 18.3, 4.9.4: friendly armies only
    mods, support = _wl.battle_view(game.game_variables or {}, st, mods, support, af, df)
    return dict(st, modifiers=mods, main_defender=main_def,
                def_player=_ie_battle_side_player(game, markers, main_def),
                answering=_ie_battle_who(game, markers, st) if after else None,
                choices=_ie_battle_choices(markers, st, game.game_variables or {}) if after else {},
                att_force=[{"type": u["type"], "face": u.get("face") or 0} for u in af],
                def_force=[{"type": u["type"], "face": u.get("face") or 0} for u in df],
                fort=_b.fort_level(markers, dfn) if (att != dfn or st.get("inside")) and not st.get("own_fort") else 0,
                support=support,
                elites={"att": _b.elites(board, af), "def": _b.elites(board, df)})


def ie_land_battle_start(
    db: Session, game: models.CastleGame, player: models.CastleGamePlayer, att: str, dfn: str,
    user_id: int, user_name: str, war: Optional[dict] = None,
) -> dict:
    """Start a land battle action (15.2.6, 18.1): the attacking space, the defending one.
    The attacker then declares support, elite and other modifiers (ie_land_battle_declare).
    war: the flags of a war's battle action (games/ie/war_moves.py, IE-5b): amphibious (att
    is the naval box, 19.10), enemy_only (the rebels there apart, 21.4), fort_from (Istanbul's
    fort in the Dardanelles, 3.4.1)."""
    if game.game_type_code != "ie":
        raise ValueError("Land battles are only available in Imperial Elegy")
    from .games.ie import battle as _b
    from . import ie_tracks as _iet
    gv = dict(game.game_variables or {})
    if not (gv.get("ie_board") and isinstance(gv.get("ie_markers"), list)):
        raise ValueError("Land battles need the map in use")
    if gv.get("ie_battle"):
        raise ValueError("A land battle is already being resolved")
    board = _iet.board()
    markers = [m for m in gv["ie_markers"] if isinstance(m, dict)]
    me = player.faction
    war = {k: v for k, v in (war or {}).items() if k in ("amphibious", "enemy_only", "fort_from", "inside") and v}
    if (att not in board["by_id"] and not war.get("amphibious")) or dfn not in board["by_id"]:
        raise ValueError("Choose two land spaces")
    mine = {me} | _iet.allied_minors(markers, me)
    from .games.ie import war_left as _wl         # the Great War: both sides in one space (28.1.1)
    war.update(_wl.mixed(gv, me, att, dfn, bool(war.get("inside"))))
    base = {"att": att, "dfn": dfn, **war}
    af = _ie_force(board, markers, base, "att")
    if not any(u["_power"] in mine for u in af):
        raise ValueError("The attacking space must contain a unit of yours (15.2.6)")
    if war.get("inside"):                          # 28.1.2: a trench battle's own attack (games/ie/gw_trench.py)
        if not _ie_force(board, markers, base, "def") and not _b.fort_level(markers, dfn):
            raise ValueError("There are no units or fort to attack there")
    elif att == dfn:
        if not _b.force(board, markers, dfn, rebels=True):
            raise ValueError("A battle within one space is only against rebels there (15.2.6)")
    else:
        if _b.edge(board, att, dfn) is None and not war.get("amphibious"):
            raise ValueError("The defending space must be adjacent to the attacking one (15.2.6)")
        df = _ie_force(board, markers, base, "def")
        if not df and not _b.fort_level(markers, dfn) and not war.get("fort_from"):
            raise ValueError("There are no units or fort to attack there")
        if df and all(u["_power"] in mine for u in df):
            raise ValueError("Those are your own units")
    turn = _current_turn(db, game.id)
    df = _ie_force(board, markers, base, "def")
    main_def, choices = _b.main_defender(board, df)
    if not main_def and (att != dfn or war.get("inside")):
        main_def = _ie_control_of_space(markers, dfn)
    st = {"att": att, "dfn": dfn, "attacker": me, "main_defender": main_def, "def_choices": choices,
          "step": "att", "turn": turn, "decl": {}, **war}
    gv["ie_battle"] = st
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "ie_land_battle_start",
         {"attacker": me, "att": att, "dfn": dfn, "defender": main_def})
    return _ie_battle_view(game, st)


def _ie_def_rebels(st: dict) -> Optional[bool]:
    """The defending force: the rebels only within one space; with a war's enemy_only (21.4,
    IE-5b), none of them; else all the units there."""
    if st.get("inside"):
        return False
    if st["att"] == st["dfn"]:
        return True
    return False if st.get("enemy_only") else None


def _ie_force(board: dict, markers: list, st: dict, side: str) -> list:
    """A battle's main force on the map now. not_att, not_def: the powers of the other side in
    the same space (a trench battle's, 28.1.1; war_left.mixed), which are no part of it."""
    from .games.ie import battle as _b
    if side == "att":
        f = _b.force(board, markers, st["att"], rebels=False if st["att"] == st["dfn"] else None)
    else:
        f = _b.force(board, markers, st["dfn"], rebels=_ie_def_rebels(st))
    out = set(st.get("not_att" if side == "att" else "not_def") or [])
    return [u for u in f if u["_power"] not in out] if out else f


def _ie_control_of_space(markers: list, sid: str) -> Optional[str]:
    from .hand_sizes import _ie_control_of
    return _ie_control_of(markers, sid)


def ie_land_battle_declare(
    db: Session, game: models.CastleGame, player: Optional[models.CastleGamePlayer], decl: dict,
    user_id: int, user_name: str, is_admin: bool = False,
) -> dict:
    """A side's declaration (18.1 step 2: support, elite, cards and other modifiers),
    the attacker first. After the defender's, the dice are rolled and the CRT read."""
    from .games.ie import battle as _b
    from . import ie_tracks as _iet
    gv = dict(game.game_variables or {})
    st = dict(gv.get("ie_battle") or {})
    if not st:
        raise ValueError("No land battle is being resolved")
    markers = [m for m in gv["ie_markers"] if isinstance(m, dict)]
    side = st["step"]
    if side not in ("att", "def"):
        raise ValueError("The declarations are over: the dice have been rolled")
    if side == "def" and decl.get("main") and decl["main"] in (st.get("def_choices") or []):
        st["main_defender"] = decl["main"]
    if side == "att":
        st["hold"] = [t for t in (decl.get("hold") or []) if isinstance(t, str)]
    view = _ie_battle_view(game, st)
    who = st["attacker"] if side == "att" else _ie_battle_side_player(game, markers, st["main_defender"])
    if not is_admin and (not player or (player.faction != who and not (side == "def" and player.faction in (st.get("def_choices") or [])))):
        raise ValueError("It is the " + ("attacker's" if side == "att" else "defender's") + " declaration")
    main_power = st["attacker"] if side == "att" else st["main_defender"]
    sup, detail = _b.check_support(view["support"][side], decl.get("support") or {}, main_power)
    from .games.ie import war_left as _wl            # "warn": another side's army in support is noted (18.3, 4.9.4)
    _wl.support_warnings(db, game, view["support"][side], detail, main_power, user_id, user_name)
    elite = decl.get("elite") or None
    if elite and elite not in {e["type"] for e in view["elites"][side]}:
        raise ValueError("Only an EC, an elite colonial EF or the Zouaves in the main force can be committed (18.2.1)")
    extra = int(decl.get("extra") or 0)
    if abs(extra) > 6:
        raise ValueError("Other modifiers: between -6 and +6")
    st["decl"] = dict(st.get("decl") or {})
    st["decl"][side] = {"support": detail, "support_fp": sup, "elite": elite, "extra": extra,
                        "notes": str(decl.get("notes") or "")[:200]}
    turn = st["turn"]
    _log(db, game.id, turn, user_id, user_name, "ie_land_battle_declared", dict(st["decl"][side], side=side,
         power=main_power))
    if side == "att":
        st["step"] = "def"
        if _ie_battle_side_player(game, markers, st["main_defender"]) is None:
            st["decl"]["def"] = {"support": [], "support_fp": 0, "elite": None, "extra": 0, "notes": "", "auto": True}
            return _ie_battle_declared(db, game, gv, st, view, user_id, user_name)
        gv["ie_battle"] = st
        game.game_variables = gv
        from sqlalchemy.orm.attributes import flag_modified
        flag_modified(game, "game_variables")
        db.flush()
        return _ie_battle_view(game, st)
    return _ie_battle_declared(db, game, gv, st, view, user_id, user_name)


def _ie_battle_save(db, game, gv, st) -> None:
    from sqlalchemy.orm.attributes import flag_modified
    gv["ie_battle"] = st
    game.game_variables = gv
    flag_modified(game, "game_variables")
    db.flush()


def _ie_battle_declared(db, game, gv, st, view, user_id, user_name) -> dict:
    """Both sides have declared: their combat cards (18.1), where CASTLE asks for them, then the dice."""
    from .games.ie import responses as _resp
    if not _resp.on(game):
        return _ie_battle_roll(db, game, gv, st, view, user_id, user_name)
    st["step"] = "cards"
    _ie_battle_save(db, game, gv, st)
    return ie_battle_cards(db, game, "att", user_id, user_name)


def ie_battle_cards(db, game, at: str, user_id, user_name) -> dict:
    """The moments for cards in a land battle (responses.py), each after the one before is answered: the
    attacker's combat cards ("att"), the defender's ("def"), the dice ("roll"), Capable Commander
    ("reroll", the Great War), They Shall Not Pass ("retreat", the Great War)."""
    from .games.ie import jihad as _jihad
    from .games.ie import responses as _resp
    if not (game.game_variables or {}).get("ie_battle"):
        return {}
    def asked(what, data, then):
        return _resp.offer(db, game, what, dict(data, space=st["dfn"]), user_id, user_name,
                           then={"do": "battle", "step": then})
    while True:
        gv = dict(game.game_variables or {})
        st = dict(gv["ie_battle"])
        if at in ("att", "def"):
            who = st["attacker"] if at == "att" else _ie_battle_side_player(game, gv["ie_markers"], st["main_defender"])
            then = "def" if at == "att" else "roll"
            only = _jihad.asked(game, at, who)
            if only and asked("battle", {"side": at, "only": only, "lead": who}, then):
                return _ie_battle_view(game, st)
            at = then
        elif at == "roll":
            return _ie_battle_roll(db, game, gv, st, _ie_battle_view(game, st), user_id, user_name)
        elif at == "reroll":
            r = dict((st.get("roll") or {}).get("dice") or {})
            if st.get("reroll") in r:
                r[st.pop("reroll")] = None
                return _ie_battle_roll(db, game, gv, st, _ie_battle_view(game, st), user_id, user_name, dice=r)
            return _ie_battle_next(db, game, gv, st, user_id, user_name)
        else:
            if st.get("stand"):                    # IE-306: "The losing units do not retreat and remain in the space"
                from .games.ie import war_left as _wl
                st = _wl.stand(gv, st)
            return _ie_battle_next(db, game, gv, st, user_id, user_name)


def _ie_battle_roll(db, game, gv, st, view, user_id, user_name, dice=None) -> dict:
    """dice: Capable Commander's: the die that stays, and None for the one rolled again."""
    from .games.ie import battle as _b
    from .games.ie import responses as _resp
    if st.get("no_trench"):                        # the trenches cancelled (IE-303, IE-304): their support is whole again
        st["decl"] = _resp.whole_support(st, view)
    total = {}
    for side in ("att", "def"):
        d = st["decl"][side]
        total[side] = sum(v for _, v in view["modifiers"][side]) + d["support_fp"] + (1 if d["elite"] else 0) + d["extra"]
    rng = rng_for(db, game)
    if st.get("flanked"):
        ad = dd = 0                                # Flank Attack took the last step in the space: no dice
    else:
        ad = (dice or {}).get("att") or rng.die(why=f"IE 18.4 land battle {st['att']} → {st['dfn']}: attacker")
        dd = (dice or {}).get("def") or rng.die(why=f"IE 18.4 land battle {st['att']} → {st['dfn']}: defender")
    from . import ie_tracks as _iet
    board, markers = _iet.board(), [m for m in gv["ie_markers"] if isinstance(m, dict)]
    df = _ie_force(board, markers, st, "def")
    def_rebel = bool(df) and all(u["_rebel"] for u in df)       # the attacker is a player's force
    r = _b.roll(ad, dd, total["att"], total["def"], bool(gv.get("ie_machine_guns")), False, def_rebel)
    res = _b.with_recoil(_b.crt(r["diff"]), bool(gv.get("ie_hydraulic_recoil")))
    if st.get("flanked"):
        res = {"att": 0, "def": 0, "victor": "att", "decisive": True, "mark": "", "both_plus_one": False, "victor_may_add": False}
    out = dict(r, result=res, totals=total, modifiers=view["modifiers"], decl=st["decl"], att=st["att"], dfn=st["dfn"],
               attacker=st["attacker"], defender=st["main_defender"], machine_guns=bool(gv.get("ie_machine_guns")),
               hydraulic_recoil=bool(gv.get("ie_hydraulic_recoil")))
    af = [u for u in _ie_force(board, markers, st, "att") if u["type"] not in set(st.get("hold") or [])]
    ef_only = lambda f: bool(f) and not any(u["_group"] == "army" for u in f)
    st = dict(st, result=res, losses={"att": res["att"], "def": res["def"]},
              ef_only={"att": ef_only(af), "def": ef_only(df)},
              non_rebel_army={"att": _b.has_non_rebel_army(af), "def": _b.has_non_rebel_army(df)},
              att_powers=sorted({u["_power"] for u in af if u["_power"]}),
              def_powers=sorted({u["_power"] for u in df if u["_power"]}),
              step="recoil" if res.get("victor_may_add") else "loss_att")
    if gv.get("great_war"):                          # 30.0: a decisive defeat of two armies or more, support included
        st["strength"] = {s: sum(u["_group"] == "army" for u in f)
                          + sum(len(x.get("armies") or []) for x in (st["decl"].get(s) or {}).get("support") or [])
                          for s, f in (("att", af), ("def", df))}
    from .games.ie import war_left as _wl            # 28.1: the trench's extra loss (the Great War, "gw" in ie_auto)
    st, out = _wl.after_roll(gv, st, out)
    gv["ie_last_battle"] = out
    if st.get("flanked"):
        out["flanked"] = True
    _log(db, game.id, st["turn"], user_id, user_name, "ie_land_battle", out)
    if gv.get("great_war") and _resp.on(game):       # Capable Commander: "Force a player to reroll their battle die"
        st["roll"] = {"dice": {"att": ad, "def": dd}}
        _ie_battle_save(db, game, gv, st)
        if _resp.offer(db, game, "reroll", {"space": st["dfn"]}, user_id, user_name, then={"do": "battle", "step": "reroll"}):
            return {"battle": _ie_battle_view(game, st)}
        gv = dict(game.game_variables or {})
    return _ie_battle_next(db, game, gv, st, user_id, user_name)


IE_BATTLE_STEPS = ("recoil", "loss_att", "loss_def", "retreat", "advance", "done")


def _ie_battle_who(game, markers, st) -> Optional[str]:
    """Who answers the battle's current step (None: the server, for a side with no player)."""
    step = st["step"]
    if step == "cards":
        return None                                # whom the combat cards wait for is private (responses.py)
    if step == "recoil":
        side = st["result"]["victor"]
    elif step in ("loss_att", "advance"):
        side = "att"
    else:
        side = "def"
    return st["attacker"] if side == "att" else _ie_battle_side_player(game, markers, st["main_defender"])


def _ie_battle_units(board, markers, st, side):
    from .games.ie import battle as _b
    out = set(st.get("not_att" if side == "att" else "not_def") or [])
    if side == "att":
        us = _b.side_units(board, markers, st["att"], (st["decl"].get("att") or {}).get("support"),
                           False if st["att"] == st["dfn"] else None, set(st.get("hold") or []))
    else:
        us = _b.side_units(board, markers, st["dfn"], (st["decl"].get("def") or {}).get("support"),
                           _ie_def_rebels(st))
    return [u for u in us if not (u["main"] and u["power"] in out)] if out else us


def _ie_battle_step(db, game, gv, st, answer, user_id, user_name) -> dict:
    """Resolve the current step with this answer (None: the server's own choice)."""
    from .games.ie import battle as _b
    from . import ie_tracks as _iet
    board = _iet.board()
    markers = [m for m in gv["ie_markers"] if isinstance(m, dict)]
    step, turn = st["step"], st["turn"]
    answer = answer or {}
    if step == "recoil":
        add = bool(answer.get("add")) if answer else False
        if add:
            st["losses"] = {"att": st["losses"]["att"] + 1, "def": st["losses"]["def"] + 1}
        _log(db, game.id, turn, user_id, user_name, "ie_battle_recoil", {"add": add})
        st["step"] = "loss_att"
        return st
    if step in ("loss_att", "loss_def"):
        side = step[-3:]
        n = st["losses"][side]
        if n:
            units = _ie_battle_units(board, markers, st, side)
            enemy_ef = st["ef_only"]["def" if side == "att" else "att"]
            if answer.get("plan") is not None:
                plan, first = {k: int(v) for k, v in (answer.get("plan") or {}).items() if int(v or 0) > 0}, answer.get("first")
            else:
                plan, first = _b.auto_plan(units, n, enemy_ef, board, markers)
            markers, rep = _b.apply_losses(board, markers, units, plan, first, n, enemy_ef)
            gv["ie_markers"] = markers
            _log(db, game.id, turn, user_id, user_name, "ie_battle_losses", dict(rep, side=side, n=n, auto=answer.get("plan") is None))
        st["step"] = "loss_def" if side == "att" else ("retreat" if st["result"]["victor"] == "att" else "done")
        if st["step"] == "retreat":
            from .games.ie import war_left as _wl    # 28.1.1: a trench battle won, the defender may stay in the space
            st = _wl.trench_won(gv, st)
        return st
    if step == "retreat":
        units = [u for u in _b.keyed(board, markers, st["dfn"]) if (st["att"] != st["dfn"] or st.get("inside") or u["rebel"])
                 and _b.power_of(board, markers[u["i"]]) in set(st["def_powers"]) | {None}]
        if answer.get("fort") and _ie_fort_cancels(gv, markers, st, units):
            from .games.ie import gw_trench as _gt      # 28.2: the fort goes, the defender stays
            gv["ie_markers"] = _gt.cancel(markers, st["dfn"])
            _log(db, game.id, turn, user_id, user_name, "ie_battle_retreat", {"moved": {}, "eliminated": 0, "fort": True,
                 "cancelled": True, "dfn": st["dfn"], "auto": False})
            return dict(st, step="done", cancelled=True)
        if st["att"] == st["dfn"] and not st.get("inside"):
            opts = []
        else:
            opts = _ie_retreat_options(gv, board, markers, st)
        dest = answer.get("dest") or ({u["key"]: opts[0] for u in units} if opts else {})
        markers, rep = _b.apply_retreat(board, markers, st["dfn"], units, dest, opts,
                                        keep_fort=bool(st.get("keep_fort")))
        gv["ie_markers"] = markers
        _log(db, game.id, turn, user_id, user_name, "ie_battle_retreat", dict(rep, dfn=st["dfn"], auto=not answer.get("dest")))
        st["step"] = "advance" if st["att"] != st["dfn"] else "done"
        return st
    if step == "advance":
        units = [dict(u, main=True) for u in _b.keyed(board, markers, st["att"])
                 if u["type"] not in set(st.get("hold") or []) and _b.power_of(board, markers[u["i"]]) in set(st["att_powers"])]
        if not units and not answer.get("keys"):
            # nothing of the main force is left to advance (all its units were lost): the battle ends
            _log(db, game.id, turn, user_id, user_name, "ie_battle_advance", {"advanced": [], "att": st["att"],
                 "dfn": st["dfn"], "decisive": bool(st["result"].get("decisive")), "none_left": True})
            st["step"] = "done"
            return st
        # an army by default; an EC when no army of the main force is left (18.7.1)
        keys = answer.get("keys") or ([u["key"] for u in units if u["group"] == "army"][:1] or [u["key"] for u in units][:1])
        markers, rep = _b.apply_advance(board, markers, st["att"], st["dfn"], units, keys)
        gv["ie_markers"] = markers
        _log(db, game.id, turn, user_id, user_name, "ie_battle_advance", dict(rep, att=st["att"], dfn=st["dfn"],
             decisive=bool(st["result"].get("decisive"))))
        st["step"] = "done"
        return st
    raise ValueError("Nothing to answer in this battle")


def _ie_battle_next(db, game, gv, st, user_id, user_name) -> dict:
    """Run the steps nobody has to answer; stop at a player's, or finish."""
    from . import ie_tracks as _iet
    for _ in range(10):
        if st["step"] == "done":
            break
        if st["step"] == "retreat" and gv.get("great_war") and not st.get("stand_asked"):
            from .games.ie import responses as _resp     # They Shall Not Pass (IE-306)
            if _resp.on(game):
                st = dict(st, stand_asked=True)
                _ie_battle_save(db, game, gv, st)
                if (st["att"] != st["dfn"] or st.get("inside")) and _resp.offer(db, game, "retreat", {"space": st["dfn"]}, user_id, user_name,
                                                          then={"do": "battle", "step": "retreat"}):
                    return {"battle": _ie_battle_view(game, st)}
                gv = dict(game.game_variables or {})
        markers = [m for m in gv["ie_markers"] if isinstance(m, dict)]
        if _ie_battle_who(game, markers, st) is not None:
            if _ie_battle_trivial(markers, st, gv):
                pass                                   # nothing to choose: the server does it
            else:
                gv["ie_battle"] = st
                game.game_variables = gv
                from sqlalchemy.orm.attributes import flag_modified
                flag_modified(game, "game_variables")
                db.flush()
                return {"battle": _ie_battle_view(game, st)}
        st = _ie_battle_step(db, game, gv, st, None, user_id, user_name)
    _ie_battle_finish(db, game, gv, st, user_id, user_name)
    return {"done": gv.get("ie_last_battle")}


def _ie_retreat_options(gv, board, markers, st) -> list:
    """18.7: the spaces the defender may retreat to; in a war, those of its whole side (4.9.4)."""
    from .games.ie import battle as _b
    from .games.ie import war_left as _wl
    side = _wl.lineup(gv, st.get("main_defender"))
    return _b.retreat_options(board, markers, st["dfn"], set(st["def_powers"]), set(st["att_powers"]),
                              *(side or (None, None)))


def _ie_fort_cancels(gv, markers, st, units) -> bool:
    """28.2: the fort may be removed to cancel the retreat (the Great War, before GW turn 1)."""
    from .games.ie import gw_trench as _gt
    return _gt.may_cancel(gv or {}, st, markers, units)


def _ie_battle_choices(markers, st, gv=None) -> dict:
    """What the current step offers its player (also for the page)."""
    from .games.ie import battle as _b
    from . import ie_tracks as _iet
    board = _iet.board()
    step = st["step"]
    if step in ("loss_att", "loss_def"):
        side = step[-3:]
        units = _ie_battle_units(board, markers, st, side)
        enemy_ef = st["ef_only"]["def" if side == "att" else "att"]
        plan, first = _b.auto_plan(units, st["losses"][side], enemy_ef, board, markers)
        return {"n": st["losses"][side], "units": [{k: u[k] for k in ("key", "type", "space", "group", "face", "main", "minor")}
                                                  for u in units], "suggest": plan, "first": first}
    if step == "retreat":
        units = [u for u in _b.keyed(board, markers, st["dfn"]) if (st["att"] != st["dfn"] or st.get("inside") or u["rebel"])
                 and _b.power_of(board, markers[u["i"]]) in set(st["def_powers"]) | {None}]
        opts = [] if st["att"] == st["dfn"] and not st.get("inside") else _ie_retreat_options(gv, board, markers, st)
        more = {"fort": True} if _ie_fort_cancels(gv, markers, st, units) else {}
        return {**more, "units": [{k: u[k] for k in ("key", "type", "group", "face", "rebel")} for u in units], "options": opts}
    if step == "advance":
        units = [u for u in _b.keyed(board, markers, st["att"])
                 if u["type"] not in set(st.get("hold") or []) and _b.power_of(board, markers[u["i"]]) in set(st["att_powers"])]
        return {"units": [{k: u[k] for k in ("key", "type", "group", "face")} for u in units]}
    return {}


def _ie_battle_trivial(markers, st, gv=None) -> bool:
    step = st["step"]
    if step in ("loss_att", "loss_def"):
        # no loss, or no unit that may take one (a fort alone with support: 18.6, the main force takes the first)
        return not st["losses"][step[-3:]] or not _ie_battle_choices(markers, st)["suggest"]
    if step == "retreat":
        c = _ie_battle_choices(markers, st, gv)
        # within one space (rebels), nobody left, nowhere to go (all eliminated) or one place for all
        return (st["att"] == st["dfn"] and not st.get("inside")) or not c["units"] or \
            (len(c["options"]) <= 1 and not c.get("fort"))
    if step == "advance":
        return len(_ie_battle_choices(markers, st)["units"]) <= 1
    return False


def _ie_battle_finish(db, game, gv, st, user_id, user_name) -> None:
    """18.6.2: with Machine Guns or Hydraulic Recoil in effect, an EC whose bonus was
    used against a non-rebel army is eliminated. Then the battle is over."""
    from .games.ie import battle as _b
    from . import ie_tracks as _iet
    board = _iet.board()
    markers = [m for m in gv["ie_markers"] if isinstance(m, dict)]
    lost_ec = []
    if gv.get("ie_machine_guns") or gv.get("ie_hydraulic_recoil"):
        for side, other in (("att", "def"), ("def", "att")):
            e = (st["decl"].get(side) or {}).get("elite")
            if e and (board["pieces"].get(e) or {}).get("group") == "ec" and st["non_rebel_army"][other]:
                where = st["dfn"] if side == "def" or st["result"]["victor"] == "att" else st["att"]
                idx = next((i for i, m in enumerate(markers) if m.get("type") == e and m.get("space") in (where, st["att"], st["dfn"])), None)
                if idx is not None:
                    lost_ec.append({"type": e, "space": markers[idx]["space"]})
                    markers = [m for i, m in enumerate(markers) if i != idx]
    gv["ie_markers"] = markers
    gv.pop("ie_battle", None)
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    _log(db, game.id, st["turn"], user_id, user_name, "ie_land_battle_done", {
        "att": st["att"], "dfn": st["dfn"], "victor": st["result"]["victor"], "decisive": bool(st["result"].get("decisive")),
        "ec_lost": lost_ec})
    for p in st.get("card_draws") or []:           # "Draw an additional card at the end of this battle"
        from .games.ie import responses as _resp
        _resp.draw(db, game, p, user_id, user_name)
    from .games.ie import war_moves as _wm         # IE-5b: a war's battle action ends (nothing without one)
    _wm.after_land_battle(db, game, st, user_id, user_name)


def ie_land_battle_answer(
    db: Session, game: models.CastleGame, player: Optional[models.CastleGamePlayer], answer: dict,
    user_id: int, user_name: str, is_admin: bool = False,
) -> dict:
    """A player's answer to the battle's step after the dice: Hydraulic Recoil's extra
    loss (the victor), losses (each side), retreat (the defender), advance (the attacker)."""
    gv = dict(game.game_variables or {})
    st = dict(gv.get("ie_battle") or {})
    if not st or st.get("step") not in IE_BATTLE_STEPS[:-1]:
        raise ValueError("No battle is waiting for that")
    markers = [m for m in gv["ie_markers"] if isinstance(m, dict)]
    who = _ie_battle_who(game, markers, st)
    if not is_admin and (not player or player.faction != who):
        raise ValueError(f"It is {who or 'the server'}'s to answer")
    st = _ie_battle_step(db, game, gv, st, answer or {}, user_id, user_name)
    return _ie_battle_next(db, game, gv, st, user_id, user_name)


def ie_land_battle_cancel(db: Session, game: models.CastleGame, player: Optional[models.CastleGamePlayer],
                          user_id: int, user_name: str, is_admin: bool = False) -> None:
    """The attacker (or the moderator) calls the battle off before the dice."""
    gv = dict(game.game_variables or {})
    st = gv.get("ie_battle")
    if not st:
        raise ValueError("No land battle is being resolved")
    if not is_admin and (not player or player.faction != st["attacker"]):
        raise ValueError("Only the attacker can call the battle off")
    if st.get("step") == "cards" and is_admin:
        from .games.ie import responses as _resp
        _resp.drop(db, game, "battle")
        gv = dict(game.game_variables or {})
    elif st.get("step") not in ("att", "def"):
        raise ValueError("Both sides have declared: the battle goes on")
    gv.pop("ie_battle", None)
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    _log(db, game.id, st["turn"], user_id, user_name, "ie_land_battle_cancelled", {"att": st["att"], "dfn": st["dfn"]})
    from .games.ie import war_moves as _wm         # IE-5b: a war's battle action called off is not spent
    _wm.after_land_battle(db, game, st, user_id, user_name, cancelled=True)


def ie_event_unlocks(db: Session, game: models.CastleGame, player: models.CastleGamePlayer, card: models.CastleCard,
                     turn: int, user_id: Optional[int], user_name: str) -> None:
    """New Administration (IE-022), played or discarded (9.1.4): a National Goals redraw for the player."""
    if card.card_natural_id != IE_NEW_ADMIN_CARD:
        return
    extra = dict(player.extra_state or {})
    extra["pending_new_admin"] = True
    player.extra_state = extra
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "ie_new_admin_unlocked", {
        "faction": player.faction, "card_natural_id": card.card_natural_id, "card_name": card.name})


def ie_effect_from_card(db: Session, game: models.CastleGame, card: models.CastleCard, faction: Optional[str],
                        turn: int, user_id: Optional[int], user_name: str) -> None:
    """An event whose effect lasts (castle/games/ie/effects.py), played as the
    event: its switch goes on from this turn, for the player who played it."""
    from .games.ie import effects as _eff
    e = _eff.BY_CARD.get(card.card_natural_id)
    if not e:
        return
    gv = dict(game.game_variables or {})
    _eff.set_effect(gv, e["key"], True, turn, faction)
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "toggle_auto_activated", {
        "toggle": e["key"], "card_natural_id": card.card_natural_id, "card_name": card.name, "by": faction})


def ie_set_effect(db: Session, game: models.CastleGame, key: str, on: bool, power: Optional[str],
                  user_id: int, user_name: str) -> list:
    """A lasting event's switch turned on or off by hand (castle/games/ie/effects.py)."""
    from .games.ie import effects as _eff
    if key not in _eff.BY_KEY:
        raise ValueError("Unknown effect")
    turn = _current_turn(db, game.id)
    gv = dict(game.game_variables or {})
    if _eff.active(gv, key, turn) != bool(on) or (on and power and _eff.by(gv, key) != power):
        _eff.set_effect(gv, key, bool(on), turn, power)
        game.game_variables = gv
        from sqlalchemy.orm.attributes import flag_modified
        flag_modified(game, "game_variables")
        db.flush()
        _log(db, game.id, turn, user_id, user_name, "ie_effect", {
            "toggle": key, "card_natural_id": _eff.BY_KEY[key]["card"], "on": bool(on), "by": power})
    return _eff.view(gv, turn)


def ie_set_combat_tech(db: Session, game: models.CastleGame, machine_guns: Optional[bool],
                       hydraulic_recoil: Optional[bool], user_id: int, user_name: str) -> dict:
    """18.5: Machine Guns and Hydraulic Recoil in effect (once their events are played)."""
    gv = dict(game.game_variables or {})
    ch = {}
    from .games.ie import effects as _eff
    for key, k, v in (("machine_guns", "ie_machine_guns", machine_guns),
                      ("hydraulic_recoil", "ie_hydraulic_recoil", hydraulic_recoil)):
        if v is not None and bool(gv.get(k)) != bool(v):
            _eff.set_effect(gv, key, bool(v), _current_turn(db, game.id))
            ch[k] = bool(v)
    if ch:
        game.game_variables = gv
        from sqlalchemy.orm.attributes import flag_modified
        flag_modified(game, "game_variables")
        db.flush()
        _log(db, game.id, _current_turn(db, game.id), user_id, user_name, "ie_combat_tech", ch)
    return {"machine_guns": bool(gv.get("ie_machine_guns")), "hydraulic_recoil": bool(gv.get("ie_hydraulic_recoil"))}


def ie_chain_add(
    db: Session, game: models.CastleGame, player: models.CastleGamePlayer,
    cp: int, user_id: int, user_name: str,
) -> dict:
    """Chain a card: add its CP to the player's chain (max IE_CHAIN_MAX cards).
    The chained CP can later be spent together with a final card, in one action."""
    if game.game_type_code != "ie":
        raise ValueError("Chaining is only available in Imperial Elegy")
    if int(cp) <= 0:
        raise ValueError("Chained CP must be a positive number")
    extra = dict(player.extra_state or {})
    count = int(extra.get("chain_count", 0))
    if count >= IE_CHAIN_MAX:
        raise ValueError(f"You already have {IE_CHAIN_MAX} cards chained — spend or clear them first")
    total = int(extra.get("chain_cp", 0)) + int(cp)
    extra["chain_cp"] = total
    extra["chain_count"] = count + 1
    player.extra_state = extra
    db.flush()
    turn = _current_turn(db, game.id)
    _log(db, game.id, turn, user_id, user_name, "ie_chain_added", {
        "faction": player.faction, "cp": int(cp),
        "chain_cp": total, "chain_count": count + 1,
    })
    return {"chain_cp": total, "chain_count": count + 1}


def ie_chain_clear(
    db: Session, game: models.CastleGame, player: models.CastleGamePlayer,
    user_id: int, user_name: str, *, reason: str = "spent",
) -> dict:
    """Clear a player's chain — either spent with a final card play (reason
    'spent') or discarded unused at end of turn (reason 'end_of_turn')."""
    extra = dict(player.extra_state or {})
    freed = int(extra.get("chain_cp", 0))
    cards = int(extra.get("chain_count", 0))
    if freed == 0 and cards == 0:
        return {"chain_cp": 0, "chain_count": 0}
    extra["chain_cp"] = 0
    extra["chain_count"] = 0
    player.extra_state = extra
    db.flush()
    turn = _current_turn(db, game.id)
    _log(db, game.id, turn, user_id, user_name, "ie_chain_cleared", {
        "faction": player.faction, "reason": reason,
        "freed_cp": freed, "cards": cards,
    })
    return {"chain_cp": 0, "chain_count": 0}


def _ie_clear_all_chains(
    db: Session, game: models.CastleGame, turn: int,
    user_id: Optional[int], user_name: str,
) -> None:
    """End of turn: any chained CP not spent during the action phase is lost."""
    for p in game.players:
        if p.status != "confirmed" or p.faction == "moderator":
            continue
        from .games.ie import winter as _iew      # the decisions (PR 10)
        reset = _iew.chain_reset(p.extra_state)
        if reset:
            extra, freed, cards = reset
            p.extra_state = extra
            _log(db, game.id, turn, user_id, user_name, "ie_chain_cleared", {
                "faction": p.faction, "reason": "end_of_turn",
                "freed_cp": freed, "cards": cards,
            })
    db.flush()


def _ie_clear_all_industrialization(
    db: Session, game: models.CastleGame, turn: int,
    user_id: Optional[int], user_name: str,
) -> None:
    """End of turn: every power's Industrialization track goes back to zero.
    The track measures CP invested during THIS turn, so it never carries over."""
    for p in game.players:
        if p.status != "confirmed" or p.faction == "moderator":
            continue
        from .games.ie import winter as _iew      # the decisions (PR 10)
        reset = _iew.industrialization_reset(p.extra_state)
        if not reset:
            continue
        extra, total = reset
        p.extra_state = extra
        _log(db, game.id, turn, user_id, user_name, "ie_industrialization_reset", {
            "faction": p.faction, "previous_total": total, "reason": "end_of_turn",
        })
    db.flush()


def _ie_place_turn_markers(
    db: Session, game: models.CastleGame,
    user_id: Optional[int], user_name: str,
) -> None:
    """The Turn marker on the map follows the game's turn (turn.1 to turn.7),
    and once the Great War has begun its own marker follows the war turn
    (gwturn.0 to gwturn.5). Only markers already on the map are moved."""
    if game.game_type_code != "ie":
        return
    gv = dict(game.game_variables or {})
    markers = gv.get("ie_markers")
    if not (gv.get("ie_board") and isinstance(markers, list)):
        return
    want = {"turn": f"turn.{max(1, min(7, int(game.current_turn or 1)))}"}
    if gv.get("great_war"):
        want["gw_turn"] = f"gwturn.{max(0, min(IE_WAR_MAX_TURN, int(gv.get('war_turn') or 0)))}"
    moved, out = {}, []
    for m in markers:
        if isinstance(m, dict) and m.get("type") in want and m.get("space") != want[m["type"]]:
            moved[m["type"]] = {"from": m.get("space"), "to": want[m["type"]]}
            m = dict(m, space=want[m["type"]])
        out.append(m)
    if not moved:
        return
    gv["ie_markers"] = out
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    _log(db, game.id, game.current_turn, user_id, user_name, "ie_turn_marker", {"moved": moved})


def _ie_reset_turn_tracks(
    db: Session, game: models.CastleGame, turn: int,
    user_id: Optional[int], user_name: str,
) -> None:
    """Both per-turn IE tracks (chained cards and Industrialization) reset to
    zero when the turn advances. Called on every advance path — the normal
    turn, the Great War turn track, and the final turn that ends the game."""
    _ie_clear_all_chains(db, game, turn, user_id, user_name)
    # 20.2, 20.5, 20.7, 20.8, 20.10 not run by their button this turn: run them now
    gv = game.game_variables or {}
    if gv.get("ie_end_steps_turn") != turn and not gv.get("great_war") and gv.get("ie_board") \
            and isinstance(gv.get("ie_markers"), list):
        try:
            ie_end_phase_steps(db, game, user_id, user_name, reason="turn_advance", turn=turn)
        except ValueError:
            pass
    # IE-6: a choice still open when the turn moves on takes its default, said so (P3)
    from .games.ie import end_db as _ie_end
    _ie_end.defaults(db, game, user_id, user_name)
    # 20.9 not done this turn (or left waiting for a tie): done now, ties by a die,
    # since nobody can be asked once the turn has moved on
    gv = game.game_variables or {}
    if not gv.get("great_war") and gv.get("ie_board") and isinstance(gv.get("ie_markers"), list):
        try:
            if gv.get("ie_alliance_res"):
                _ie_alliance_run(db, game, user_id, user_name, auto=True)
            gv = game.game_variables or {}
            if gv.get("ie_alliance_end_turn") != turn:
                ie_alliance_resolution(db, game, user_id, user_name, reason="end_phase", auto=True, turn=turn)
        except ValueError:
            pass
    # 20.6 not run by its button this turn, and CP were put into it: run it now,
    # so that no roll is lost (the industry then counts from the next turn's deal)
    gv = game.game_variables or {}
    if gv.get("ie_industrialized_turn") != turn and any(
            int((p.extra_state or {}).get("industrialization", 0)) > 0 for p in game.players if p.status == "confirmed"):
        try:
            ie_industrialize(db, game, user_id, user_name, reason="turn_advance", turn=turn)
        except ValueError:
            pass
    _ie_clear_all_industrialization(db, game, turn, user_id, user_name)


def _ie_reveal_all_ng(
    db: Session, game: models.CastleGame, turn: int,
    user_id: Optional[int], user_name: str,
) -> int:
    """Reveal every National Goal still held in hand (used when the Great War
    starts). Each newly-revealed card is logged publicly."""
    held = (
        db.query(models.CastleGameCardInstance)
        .filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.deck_type == "ng",
            models.CastleGameCardInstance.state == "in_hand",
        ).all()
    )
    revealed = 0
    for inst in held:
        if not inst.secret:
            continue
        inst.secret = False
        faction = inst.held_by_player.faction if inst.held_by_player else None
        revealed += 1
        _log(db, game.id, turn, user_id, user_name, "ng_revealed", {
            "faction": faction,
            "card_name": inst.card.name,
            "card_natural_id": inst.card.card_natural_id,
            "vp": inst.card.ops_value or None,
            "reason": "great_war",
        }, card_instance_id=inst.id)
    if revealed:
        db.flush()
    return revealed


def _ie_discard_all_normal_cards(
    db: Session, game: models.CastleGame, turn: int,
    user_id: Optional[int], user_name: str,
) -> int:
    """Great War start: every player publicly discards their normal (main-deck)
    cards — including Home Cards, which can no longer be used. Each player's
    discard is logged with the full list so everyone sees what was discarded."""
    total = 0
    for p in game.players:
        if p.status != "confirmed" or p.faction == "moderator":
            continue
        cards = db.query(models.CastleGameCardInstance).filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.held_by_player_id == p.id,
            models.CastleGameCardInstance.state == "in_hand",
            models.CastleGameCardInstance.deck_type == "main",
        ).all()
        listed = []
        for inst in cards:
            inst.state = "discarded"
            inst.held_by_player_id = None
            inst.secret = False
            listed.append({
                "card_name": inst.card.name,
                "card_natural_id": inst.card.card_natural_id,
                "is_home": _is_home(inst.card),
            })
        if listed:
            db.flush()
            total += len(listed)
            _log(db, game.id, turn, user_id, user_name, "great_war_discard", {
                "faction": p.faction, "count": len(listed), "cards": listed,
            })
    return total


def ie_detonate_great_war(
    db: Session, game: models.CastleGame, user_id: int, user_name: str,
) -> dict:
    """Irreversibly start the Great War: seed the GW deck, freeze hand deals,
    close any active diplomacy, and switch the game into war mode (turn 0)."""
    if game.game_type_code != "ie":
        raise ValueError("The Great War is only available in Imperial Elegy")
    if game.status != "active":
        raise ValueError("Game is not active")
    gv = dict(game.game_variables or {})
    if gv.get("great_war"):
        raise ValueError("The Great War has already started")

    turn = _current_turn(db, game.id)

    # Close any active diplomacy phase — there is no diplomacy during the war.
    for ph in db.query(models.CastleDiplomacyPhase).filter(
        models.CastleDiplomacyPhase.game_id == game.id,
        models.CastleDiplomacyPhase.status == "active",
    ).all():
        ph.status = "completed"

    # Seed the shared Great War deck.
    gw_cards = db.query(models.CastleCard).filter(
        models.CastleCard.game_type_code == game.game_type_code,
        models.CastleCard.deck_type == "gw",
    ).all()
    seeded = 0
    for card in gw_cards:
        if _is_home(card):
            continue
        db.add(models.CastleGameCardInstance(
            game_id=game.id,
            card_id=card.id,
            deck_type="gw",
            state="in_deck",
            turn_entered=turn,
        ))
        seeded += 1
    db.flush()
    _shuffle_deck(db, game.id)

    # Every player publicly discards their normal (main-deck) cards, including
    # Home Cards, which can no longer be used once the Great War begins.
    discarded = _ie_discard_all_normal_cards(db, game, turn, user_id, user_name)

    # All National Goals become public the moment the Great War begins.
    # (25.5, goals.py: where the Great War runs itself, its own step reveals and scores them)
    from .games.ie import goals as _ie_goals
    goals_wait = _ie_goals.defer(db, game)
    if goals_wait:
        gv = dict(game.game_variables or {})
    revealed = 0 if goals_wait else _ie_reveal_all_ng(db, game, turn, user_id, user_name)

    # Hands are frozen at 0 from now on (cards are drawn manually from GW).
    for p in game.players:
        if p.status == "confirmed":
            if p.faction != "moderator":
                p.cards_next_turn = 0
            p.passed_current_turn = False

    gv["great_war"] = True
    gv["war_turn"] = 0
    game.game_variables = gv
    state = _get_state(db, game.id)
    if state:
        state.active_phase = "great_war"
    db.flush()
    _ie_place_turn_markers(db, game, user_id, user_name)
    _log(db, game.id, turn, user_id, user_name, "great_war_detonated", {
        "by_turn": turn, "gw_deck_size": seeded,
        "ng_revealed": revealed, "cards_discarded": discarded,
    })
    # IE-8: the NGs (revealed above) score at the outbreak (25.5); games with ie_seq only
    from .games.ie import victory_db as _iev
    if not goals_wait:
        _iev.score(db, game, turn, "gw_outbreak", user_id, user_name)
    # IE-7: the Great War's own sequence starts by itself where the game has "gw" in ie_auto
    from .games.ie import gw_db as _iegw
    _iegw.on_outbreak(db, game, user_id, user_name)
    return {
        "war_turn": 0, "gw_deck_size": seeded,
        "ng_revealed": revealed, "cards_discarded": discarded,
    }


def _advance_war_turn(
    db: Session, game: models.CastleGame, user_id: int, user_name: str,
) -> dict:
    """Advance one Great War turn (0→5). No diplomacy, no automatic deals —
    players draw from the GW deck manually. The game ends after war turn 5."""
    # Unused chained CP is lost at the end of the action phase, and the
    # Industrialization track goes back to zero.
    _ie_reset_turn_tracks(db, game, game.current_turn, user_id, user_name)

    gv = dict(game.game_variables or {})
    war_turn = int(gv.get("war_turn", 0))
    from .games.ie import winter as _iew      # the decision (PR 10)
    new_war = _iew.next_war_turn(war_turn, IE_WAR_MAX_TURN)

    if new_war is None:
        from . import game_end
        from .games.ie import gw_db as _iegw          # IE-7 (O-6): the winner as the rules read it
        _iegw.before_end(db, game, user_id, user_name)
        done = game_end.finish(db, game, game.current_turn, user_id, user_name, {
            "reason": "great_war_ended", "war_turns_played": war_turn,
        }, why="great_war_ended")
        return {"halted": False, "completed": done, "end_pending": not done, "current_turn": game.current_turn}

    gv["war_turn"] = new_war
    game.game_variables = gv
    for p in game.players:
        if p.status == "confirmed":
            p.passed_current_turn = False
    db.flush()
    _ie_place_turn_markers(db, game, user_id, user_name)
    _log(db, game.id, game.current_turn, user_id, user_name, "war_turn_started", {
        "war_turn": new_war,
    })

    # Recycle GW discards back into the GW deck and reshuffle.
    recycled = db.query(models.CastleGameCardInstance).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleGameCardInstance.deck_type == "gw",
        models.CastleGameCardInstance.state == "discarded",
    ).all()
    for inst in recycled:
        inst.state = "in_deck"
        inst.held_by_player_id = None
        inst.draw_order = None
    if recycled:
        db.flush()
    _shuffle_deck(db, game.id)
    from .games.ie import gw_db as _iegw              # IE-7: the new GW turn's Planning Step
    _iegw.on_war_turn(db, game, user_id, user_name)
    return {"halted": False, "current_turn": game.current_turn, "war_turn": new_war}


def _handle_dual_monarchy(
    db: Session, game: models.CastleGame, new_turn: int,
    user_id: Optional[int], user_name: str,
) -> None:
    """IE-047 The Dual Monarchy: if it was not played as the event in turn 1,
    deal it to Austria-Hungary at the start of turn 2 (before auto-draw, so it
    does not count against the hand allotment) — analogous to Selim II in VQ."""
    if new_turn != 2 or game.game_type_code != "ie":
        return
    if (game.game_variables or {}).get("dual_monarchy_played"):
        return  # already played as event in turn 1

    card = db.query(models.CastleCard).filter(
        models.CastleCard.game_type_code == "ie",
        models.CastleCard.card_natural_id == IE_DUAL_MONARCHY_CARD,
    ).first()
    if not card:
        return
    inst = db.query(models.CastleGameCardInstance).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleGameCardInstance.card_id == card.id,
    ).first()
    if not inst or inst.state == "removed":
        return

    austria = next((p for p in game.players if p.faction == "austria"), None)
    if not austria:
        return

    inst.state = "in_hand"
    inst.held_by_player_id = austria.id
    inst.turn_entered = new_turn
    db.flush()
    _log(db, game.id, new_turn, user_id, user_name, "dual_monarchy_dealt", {
        "faction": "austria",
        "card_name": card.name,
        "card_natural_id": card.card_natural_id,
    }, card_instance_id=inst.id)



def _tm_place_starts_active_cards(
    db: Session, game: models.CastleGame, turn: int,
    user_id: Optional[int], user_name: str,
) -> None:
    """Move any TM cards flagged as starting-active from the deck to in_play."""
    for natural_id in TM_STARTS_ACTIVE_CARDS:
        inst = (
            _lock_deck_rows(
                db.query(models.CastleGameCardInstance)
                .join(models.CastleCard, models.CastleCard.id == models.CastleGameCardInstance.card_id)
                .filter(
                    models.CastleGameCardInstance.game_id == game.id,
                    models.CastleCard.card_natural_id == natural_id,
                    models.CastleGameCardInstance.state == "in_deck",
                )
            ).first()
        )
        if not inst:
            _log(db, game.id, turn, user_id, user_name, "tm_starts_active_missing", {
                "card_natural_id": natural_id,
            })
            continue
        inst.state = "in_play"
        inst.played_at = datetime.now(timezone.utc)
        db.flush()
        _log(db, game.id, turn, user_id, user_name, "tm_card_starts_active", {
            "card_natural_id": natural_id,
            "card_name": inst.card.name,
        }, card_instance_id=inst.id)


def _tm_deal_initial_resources(
    db: Session, game: models.CastleGame, turn: int,
    user_id: Optional[int], user_name: str,
) -> None:
    """Each non-moderator player receives one random 2-CP starting resource.
    Muslim draws from the caravan deck; every other power draws from naval."""
    players = [
        p for p in game.players
        if p.status == "confirmed" and p.faction != "moderator"
    ]
    for player in players:
        deck_type = "caravan" if player.faction == "muslim" else "naval"
        candidates = (
            _lock_deck_rows(
                db.query(models.CastleGameCardInstance)
                .join(models.CastleCard, models.CastleCard.id == models.CastleGameCardInstance.card_id)
                .filter(
                    models.CastleGameCardInstance.game_id == game.id,
                    models.CastleGameCardInstance.deck_type == deck_type,
                    models.CastleGameCardInstance.state == "in_deck",
                    models.CastleCard.ops_value == 2,
                )
            ).all()
        )
        if not candidates:
            _log(db, game.id, turn, user_id, user_name, "initial_resource_unavailable", {
                "faction": player.faction,
                "deck_type": deck_type,
            })
            continue
        chosen = rng_for(db, game).choice(candidates, key=lambda i: i.id, why=f"TM initial resource: {player.faction}")
        chosen.state = "in_hand"
        chosen.held_by_player_id = player.id
        chosen.drawn_at = datetime.now(timezone.utc)
        db.flush()
        _log(db, game.id, turn, user_id, user_name, "initial_resource_dealt", {
            "faction": player.faction,
            "deck_type": deck_type,
            "card_name": chosen.card.name,
            "card_natural_id": chosen.card.card_natural_id,
        }, card_instance_id=chosen.id)


def _shuffle_deck(db: Session, game_id: int) -> None:
    """Assign random draw_order positions to all in_deck cards (per deck_type)."""
    from sqlalchemy import distinct
    deck_types = [
        row[0] for row in
        db.query(distinct(models.CastleGameCardInstance.deck_type)).filter(
            models.CastleGameCardInstance.game_id == game_id,
            models.CastleGameCardInstance.state == "in_deck",
        ).all()
    ]
    game = db.get(models.CastleGame, game_id)
    for dt in sorted(deck_types):
        in_deck = db.query(models.CastleGameCardInstance).filter(
            models.CastleGameCardInstance.game_id == game_id,
            models.CastleGameCardInstance.state == "in_deck",
            models.CastleGameCardInstance.deck_type == dt,
        ).all()
        in_deck = sorted(in_deck, key=lambda i: i.id)
        positions = list(range(1, len(in_deck) + 1))
        positions = rng_for(db, game).shuffled(positions, why=f"shuffle {dt} deck")
        for inst, pos in zip(in_deck, positions):
            inst.draw_order = pos
    db.flush()


def _deal_board_treasures(
    db: Session,
    game: models.CastleGame,
    spain_player: models.CastleGamePlayer,
    turn: int,
    user_id: Optional[int],
    user_name: str,
    count: int = 4,
) -> None:
    """Place `count` random treasures on Spain's board from the treasure deck."""
    available = (
        _lock_deck_rows(
            db.query(models.CastleGameCardInstance)
            .filter(
                models.CastleGameCardInstance.game_id == game.id,
                models.CastleGameCardInstance.deck_type == "treasures",
                models.CastleGameCardInstance.state == "in_deck",
            )
            .order_by(models.CastleGameCardInstance.draw_order.asc().nullslast(),
                  models.CastleGameCardInstance.id)
        )
        .all()
    )
    dealt = 0
    for inst in available[:count]:
        inst.state = "on_board"
        inst.held_by_player_id = spain_player.id
        db.flush()
        dealt += 1
    if dealt:
        _log(db, game.id, turn, user_id, user_name, "board_treasures_dealt", {
            "faction": "spain", "count": dealt,
        })


def _deal_portuguese_board_treasures(
    db: Session,
    game: models.CastleGame,
    turn: int,
    user_id: Optional[int],
    user_name: str,
    count: int = 3,
) -> None:
    """Place `count` random treasures on the Portuguese board from the treasure deck."""
    available = (
        _lock_deck_rows(
            db.query(models.CastleGameCardInstance)
            .filter(
                models.CastleGameCardInstance.game_id == game.id,
                models.CastleGameCardInstance.deck_type == "treasures",
                models.CastleGameCardInstance.state == "in_deck",
            )
            .order_by(models.CastleGameCardInstance.draw_order.asc().nullslast(),
                  models.CastleGameCardInstance.id)
        )
        .all()
    )
    dealt = 0
    for inst in available[:count]:
        inst.state = "on_board_pt"
        inst.held_by_player_id = None
        db.flush()
        dealt += 1
    if dealt:
        _log(db, game.id, turn, user_id, user_name, "pt_board_dealt", {
            "count": dealt,
        })


def _pt_board_count(db: Session, game_id: int) -> int:
    return db.query(models.CastleGameCardInstance).filter(
        models.CastleGameCardInstance.game_id == game_id,
        models.CastleGameCardInstance.state == "on_board_pt",
    ).count()


def steal_from_portuguese_board(
    db: Session,
    game: models.CastleGame,
    player: models.CastleGamePlayer,
    user_id: int,
    user_name: str,
) -> models.CastleGameCardInstance:
    """Any non-moderator player steals 1 random treasure from the Portuguese board."""
    available = (
        db.query(models.CastleGameCardInstance)
        .filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.state == "on_board_pt",
        )
        .all()
    )
    if not available:
        raise ValueError("No treasures on the Portuguese board")
    inst = rng_for(db, game).choice(available, key=lambda i: i.id, why="steal from the Portuguese board")
    turn = _current_turn(db, game.id)
    inst.state = "in_hand"
    inst.held_by_player_id = player.id
    inst.drawn_at = datetime.now(timezone.utc)
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "pt_board_steal", {
        "faction": player.faction,
        "card_name": inst.card.name,
        "card_id": inst.card_id,
    })
    return inst


def discard_all_from_portuguese_board(
    db: Session,
    game: models.CastleGame,
    player: Optional[models.CastleGamePlayer],
    user_id: int,
    user_name: str,
) -> list:
    """Any player (or moderator) discards EVERY treasure currently on the Portuguese board."""
    from sqlalchemy.orm import joinedload
    cards = (
        db.query(models.CastleGameCardInstance)
        .options(joinedload(models.CastleGameCardInstance.card))
        .filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.state == "on_board_pt",
        )
        .all()
    )
    if not cards:
        raise ValueError("No treasures on the Portuguese board")
    names = []
    for inst in cards:
        inst.state = "discarded"
        inst.held_by_player_id = None
        inst.played_at = datetime.now(timezone.utc)
        names.append(inst.card.name)
    turn = _current_turn(db, game.id)
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "pt_board_discard_all", {
        "faction": player.faction if player else "moderator",
        "count": len(cards),
        "card_names": names,
    })
    return cards


def fill_portuguese_board(
    db: Session,
    game: models.CastleGame,
    player: Optional[models.CastleGamePlayer],
    user_id: int,
    user_name: str,
) -> models.CastleGameCardInstance:
    """Any player (or moderator) adds 1 treasure from the deck to the Portuguese board (max 3)."""
    current_count = _pt_board_count(db, game.id)
    if current_count >= 3:
        raise ValueError("Portuguese board already has 3 treasures (maximum)")
    available = (
        _lock_deck_rows(
            db.query(models.CastleGameCardInstance)
            .filter(
                models.CastleGameCardInstance.game_id == game.id,
                models.CastleGameCardInstance.deck_type == "treasures",
                models.CastleGameCardInstance.state == "in_deck",
            )
            .order_by(models.CastleGameCardInstance.draw_order.asc().nullslast(),
                  models.CastleGameCardInstance.id)
        )
        .first()
    )
    if not available:
        raise ValueError("No treasures remaining in the treasure deck")
    turn = _current_turn(db, game.id)
    available.state = "on_board_pt"
    available.held_by_player_id = None
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "pt_board_fill", {
        "faction": player.faction if player else "moderator",
        "card_name": available.card.name,
        "card_id": available.card_id,
    })
    return available


def steal_from_portuguese_board_to_loot(
    db: Session,
    game: models.CastleGame,
    player: models.CastleGamePlayer,
    user_id: int,
    user_name: str,
    container: Optional[int] = None,
) -> models.CastleGameCardInstance:
    """Player (not England/Spain) steals 1 random treasure from PT board to
    their stored loot (specific container)."""
    container = _validate_loot_container(game, player.faction, container)
    available = (
        db.query(models.CastleGameCardInstance)
        .filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.state == "on_board_pt",
        )
        .all()
    )
    if not available:
        raise ValueError("No treasures on the Portuguese board")
    inst = rng_for(db, game).choice(available, key=lambda i: i.id, why="steal from the Portuguese board")
    turn = _current_turn(db, game.id)
    inst.state = "stored_loot"
    inst.held_by_player_id = player.id
    inst.loot_container = container
    inst.drawn_at = datetime.now(timezone.utc)
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "pt_board_steal_loot", {
        "faction": player.faction,
        "card_name": inst.card.name,
        "card_id": inst.card_id,
        "container": container,
    })
    return inst


def protect_spain_board_treasure(
    db: Session,
    game: models.CastleGame,
    spain_player: models.CastleGamePlayer,
    instance_id: int,
    user_id: int,
    user_name: str,
) -> None:
    """Spain marks a board treasure as protected (max 3). Excluded from distribute randoms."""
    inst = db.query(models.CastleGameCardInstance).filter(
        models.CastleGameCardInstance.id == instance_id,
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleGameCardInstance.state == "on_board",
        models.CastleGameCardInstance.held_by_player_id == spain_player.id,
    ).first()
    if not inst:
        raise ValueError("Card not found on Spain's board")
    gv = dict(game.game_variables or {})
    protected = list(gv.get("spain_protected_treasure_ids", []))
    if instance_id in protected:
        raise ValueError("This treasure is already protected")
    if len(protected) >= 3:
        raise ValueError("Maximum of 3 treasures can be protected at once")
    protected.append(instance_id)
    gv["spain_protected_treasure_ids"] = protected
    game.game_variables = gv
    turn = _current_turn(db, game.id)
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "spain_protect_treasure", {
        "card_name": inst.card.name,
    })


def unprotect_spain_board_treasure(
    db: Session,
    game: models.CastleGame,
    spain_player: models.CastleGamePlayer,
    instance_id: int,
    user_id: int,
    user_name: str,
) -> None:
    """Spain removes protection from a specific board treasure."""
    gv = dict(game.game_variables or {})
    protected = list(gv.get("spain_protected_treasure_ids", []))
    if instance_id not in protected:
        raise ValueError("That treasure is not protected")
    protected.remove(instance_id)
    gv["spain_protected_treasure_ids"] = protected
    game.game_variables = gv
    turn = _current_turn(db, game.id)
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "spain_unprotect_treasure", {})


def distribute_from_spain_board_to_faction(
    db: Session,
    game: models.CastleGame,
    spain_player: models.CastleGamePlayer,
    target_faction: str,
    user_id: int,
    user_name: str,
    container: Optional[int] = None,
) -> models.CastleGameCardInstance:
    """Spain sends 1 random unprotected board treasure to a specific faction's stored loot."""
    target_player = next(
        (p for p in game.players if p.faction == target_faction and p.status == "confirmed"),
        None,
    )
    if not target_player:
        raise ValueError(f"Faction '{target_faction}' not found in this game")

    container = _validate_loot_container(game, target_faction, container)

    protected_ids = set((game.game_variables or {}).get("spain_protected_treasure_ids", []))
    board_cards = db.query(models.CastleGameCardInstance).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleGameCardInstance.state == "on_board",
        models.CastleGameCardInstance.held_by_player_id == spain_player.id,
    ).all()

    unprotected = [c for c in board_cards if c.id not in protected_ids]
    if not unprotected:
        raise ValueError("No unprotected treasures on Spain's board to distribute")

    card = rng_for(db, game).choice(unprotected, key=lambda i: i.id, why="Spain board distribution")
    turn = _current_turn(db, game.id)
    card.state = "stored_loot"
    card.held_by_player_id = target_player.id
    card.loot_container = container
    card.drawn_at = datetime.now(timezone.utc)
    db.flush()

    _log(db, game.id, turn, user_id, user_name, "spain_board_distribute", {
        "to_faction": target_faction,
        "card_name": card.card.name,
        "container": container,
    })
    return card


def take_random_from_spain_board_to_hand(
    db: Session,
    game: models.CastleGame,
    spain_player: models.CastleGamePlayer,
    user_id: int,
    user_name: str,
) -> models.CastleGameCardInstance:
    """Spain pulls 1 random unprotected board treasure into their own hand."""
    from sqlalchemy.orm import joinedload
    protected_ids = set((game.game_variables or {}).get("spain_protected_treasure_ids", []))
    board_cards = (
        db.query(models.CastleGameCardInstance)
        .options(joinedload(models.CastleGameCardInstance.card))
        .filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.state == "on_board",
            models.CastleGameCardInstance.held_by_player_id == spain_player.id,
        )
        .all()
    )
    unprotected = [c for c in board_cards if c.id not in protected_ids]
    if not unprotected:
        raise ValueError("No unprotected treasures on Spain's board")

    card = rng_for(db, game).choice(unprotected, key=lambda i: i.id, why="Spain board to hand")
    turn = _current_turn(db, game.id)
    card.state = "in_hand"
    # held_by stays Spain
    card.drawn_at = datetime.now(timezone.utc)
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "spain_board_to_hand_random", {
        "faction": "spain",
        "card_name": card.card.name,
    }, card_instance_id=card.id)
    return card


def take_from_loot_to_hand(
    db: Session,
    game: models.CastleGame,
    player: models.CastleGamePlayer,
    card_instance: models.CastleGameCardInstance,
    user_id: int,
    user_name: str,
) -> models.CastleGameCardInstance:
    """Player takes one of their own stored loot cards into their hand."""
    if card_instance.state != "stored_loot":
        raise ValueError("Card is not in stored loot")
    if card_instance.held_by_player_id != player.id:
        raise ValueError("This loot card does not belong to you")
    turn = _current_turn(db, game.id)
    container = card_instance.loot_container or 1
    card_instance.state = "in_hand"
    card_instance.loot_container = None
    card_instance.drawn_at = datetime.now(timezone.utc)
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "loot_to_hand", {
        "faction": player.faction,
        "card_name": card_instance.card.name,
        "card_id": card_instance.card_id,
        "container": container,
        "deck_type": card_instance.card.deck_type,
    })
    return card_instance


def move_loot_to_faction(
    db: Session,
    game: models.CastleGame,
    from_player: Optional[models.CastleGamePlayer],
    card_instance: models.CastleGameCardInstance,
    to_faction: str,
    to_container: int,
    user_id: int,
    user_name: str,
) -> models.CastleGameCardInstance:
    """Move a stored_loot card from one faction's nao to another faction's
    nao. Used by TM cards that let a player steal a nao (with its loot).
    ``from_player`` may be None when the moderator is acting.
    ``to_container`` is 1-based and must fit inside the target faction's
    number of naos (LOOT_CONTAINERS_PER_FACTION)."""
    if card_instance.state != "stored_loot":
        raise ValueError("Card is not in stored loot")
    if from_player and card_instance.held_by_player_id != from_player.id:
        raise ValueError("This loot card does not belong to you")
    to_faction = (to_faction or "").strip().lower()
    if not to_faction:
        raise ValueError("to_faction is required")
    target = next(
        (p for p in game.players
         if p.faction == to_faction and p.status == "confirmed"),
        None,
    )
    if not target:
        raise ValueError(f"No confirmed {to_faction} player at this table")
    max_ctns = LOOT_CONTAINERS_PER_FACTION.get(game.game_type_code, {}).get(
        to_faction, 0
    )
    if max_ctns <= 0:
        raise ValueError(f"{to_faction} has no loot containers")
    try:
        container = int(to_container)
    except (TypeError, ValueError):
        raise ValueError("to_container must be a positive integer")
    if container < 1 or container > max_ctns:
        raise ValueError(f"to_container must be between 1 and {max_ctns}")

    # Resolve the source faction label for logging BEFORE we clear held_by.
    if from_player is not None:
        src_faction = from_player.faction
    else:
        src_owner = db.query(models.CastleGamePlayer).filter(
            models.CastleGamePlayer.id == card_instance.held_by_player_id
        ).first()
        src_faction = src_owner.faction if src_owner else "unknown"
    src_container = card_instance.loot_container or 1

    if src_faction == to_faction and src_container == container:
        raise ValueError("Source and destination loot slots are the same")

    turn = _current_turn(db, game.id)
    card_instance.held_by_player_id = target.id
    card_instance.loot_container = container
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "loot_moved_to_faction", {
        "from_faction": src_faction,
        "from_container": src_container,
        "to_faction": to_faction,
        "to_container": container,
        "deck_type": card_instance.card.deck_type,
    })
    return card_instance


def discard_from_loot(
    db: Session,
    game: models.CastleGame,
    player: Optional[models.CastleGamePlayer],
    card_instance: models.CastleGameCardInstance,
    user_id: int,
    user_name: str,
) -> models.CastleGameCardInstance:
    """Player (or moderator) discards a stored loot card."""
    if card_instance.state != "stored_loot":
        raise ValueError("Card is not in stored loot")
    if player and card_instance.held_by_player_id != player.id:
        raise ValueError("This loot card does not belong to you")
    # Determine the owning faction for logging
    if player:
        faction_label = player.faction
    else:
        owner = db.query(models.CastleGamePlayer).filter(
            models.CastleGamePlayer.id == card_instance.held_by_player_id
        ).first()
        faction_label = owner.faction if owner else "unknown"
    turn = _current_turn(db, game.id)
    container = card_instance.loot_container or 1
    card_instance.state = "discarded"
    card_instance.held_by_player_id = None
    card_instance.loot_container = None
    card_instance.played_at = datetime.now(timezone.utc)
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "loot_discard", {
        "faction": faction_label,
        "container": container,
        "deck_type": card_instance.card.deck_type,
    })
    return card_instance


# ── Public API ────────────────────────────────────────────────────────────────

def _cos_note_event(game: models.CastleGame, player: models.CastleGamePlayer, inst) -> None:
    """An event played from the hand: its printed timer starts when it stays on the table, and the
    others may neutralize it (games/cos/year.py)."""
    import copy as _copy
    from .games.cos import setup as COS, decks as COSD, timers as COST, year as COSY
    gv = _copy.deepcopy(dict(game.game_variables or {}))
    COST.start(gv, inst)
    COSY.response_played(gv, COSD.brief(inst), player.faction,
                         [p.faction for p in game.players if p.faction in COS.ORDER and p.status == "confirmed"])
    if gv != game.game_variables:
        game.game_variables = gv


def _cos_initial_setup(db: Session, game: models.CastleGame, user_id=None, user_name: str = "") -> None:
    """Castles of Sand (beta): the calendar, the empty ledgers and the 1110
    event decks with the first New Year draw, and the markers of the 1110
    scenario the server can place on the boards (games/cos). The rest of the
    board is placed by hand, from the list the page shows."""
    import copy as _copy
    from .games.cos import setup as COS, decks as COSD, board as COSB
    gv = _copy.deepcopy(dict(game.game_variables or {}))
    for k, v in COS.initial_gv().items():
        gv.setdefault(k, v)
    from .games.cos import relations as COSR
    if COSR.KEY not in gv:
        gv[COSR.KEY] = COSR.initial_1110()
    from .games.cos import year as COSY, vp as COSV
    gv["cos"].setdefault("vp_in", _copy.deepcopy(COSV.START_1110))   # the boxes the boards mark for 1110
    if COSY.SECRET not in gv:
        COSY.start_year(gv)          # the first New Year's bids (the draw comes below)
    if COSB.KEY not in gv:
        board_rep = COSB.set_up_1110(gv)
        _log(db, game.id, 1, user_id, user_name, "cos_board_1110", board_rep)
    game.game_variables = gv
    db.flush()
    if not any(i.deck_type in COSD.EVENT_DECKS for i in COSD._insts(db, game, state="in_deck")):
        return                       # no catalogue: nothing to deal
    rep = COSD.set_up_1110(db, game)
    _log(db, game.id, 1, user_id, user_name, "cos_setup_1110", rep)
    from .games.cos import noble_cards as COSNC          # the nobles of the TTS set-up, their cards and stacks
    gv = _copy.deepcopy(dict(game.game_variables or {}))
    rep = COSNC.set_up_1110(db, game, gv)
    game.game_variables = gv
    db.flush()
    _log(db, game.id, 1, user_id, user_name, "cos_nobles_1110", rep)


def start_game(
    db: Session,
    game: models.CastleGame,
    user_id: int,
    user_name: str,
) -> None:
    """
    Initialize the deck and deal home cards. Called immediately on game creation.
    """
    if game.status != "setup":
        raise ValueError("Game is not in setup status")

    # Every game starts on Turn 1. PIP's Turn 1 has a pre-deal opening (Battle of
    # Civitate): only Normandy's two pre-game cards are in play until the outcome
    # is chosen, at which point the rest of the deal (hands + home cards) happens.
    turn = 1
    game_variables = game.game_variables or {}
    if game.game_type_code == "cos":
        from .games.cos import decks as _cos_decks
        _cos_decks.load_catalog(db)

    # All non-home cards available from turn 1 with no condition
    initial_cards = db.query(models.CastleCard).filter(
        models.CastleCard.game_type_code == game.game_type_code,
        models.CastleCard.available_from_turn <= turn,
    ).all()

    added = 0
    for card in initial_cards:
        if _is_home(card):
            continue
        # National Goals (per-faction decks) and the Great War deck are never
        # part of the shared main deck — they are seeded/managed separately.
        if card.deck_type in ("ng", "gw"):
            continue
        if card.available_condition and not game_variables.get(card.available_condition, False):
            continue
        # PIP: Normandy's two Civitate pre-game cards are dealt straight into its
        # hand (not into the deck) — they only rejoin the deck cycle at the first
        # Winter. Keep them out of the initial deck so _pip_deal_norman_pregame
        # can hand them to Normandy.
        if game.game_type_code == "pip" and card.card_natural_id in _PIP_NORMAN_PREGAME_CARDS:
            continue
        db.add(models.CastleGameCardInstance(
            game_id=game.id,
            card_id=card.id,
            deck_type=card.deck_type,
            state="in_deck",
            turn_entered=turn,
        ))
        added += 1
    db.flush()

    # Seed game-type-specific game_variables BEFORE dealing home cards so
    # that cards whose owner depends on a variable (e.g. TM Papal Bull
    # routes to the current papacy_ally) get assigned correctly on turn 1.
    if game.game_type_code == "tm":
        gv = dict(game.game_variables or {})
        gv.setdefault("papacy_ally", "france")
        game.game_variables = gv
        db.flush()

    # The opening deal emits many log entries (home cards + hands per faction).
    # Suppress the per-entry Web Push so game creation doesn't block on dozens
    # of synchronous webpush HTTP calls — the slow part of "Create Game".
    with _suppress_push():
        # PIP defers its whole opening deal (hands + home cards) until the Battle
        # of Civitate is resolved; every other game deals its home cards now.
        if game.game_type_code != "pip":
            _deal_home_cards(db, game, turn, user_id, user_name)
        _shuffle_deck(db, game.id)  # shuffle before any initial deals

        # Game-specific setup: initial VP, game variables, and hand deal
        if game.game_type_code == "vq":
            _vq_initial_setup(db, game, turn, user_id, user_name)
        elif game.game_type_code == "tm":
            _tm_initial_setup(db, game, turn, user_id, user_name)
        elif game.game_type_code == "ie":
            _ie_initial_setup(db, game, turn, user_id, user_name)
        elif game.game_type_code == "pip":
            _pip_initial_setup(db, game, turn, user_id, user_name)
        elif game.game_type_code == "cos":
            _cos_initial_setup(db, game, user_id, user_name)

        game.status = "active"
        state = _get_state(db, game.id)
        if state:
            state.current_turn = turn

        confirmed = [p for p in game.players if p.status == "confirmed"]
        _log(db, game.id, turn, user_id, user_name, "game_started", {
            "player_count": len(confirmed),
            "initial_deck_size": added,
        })


def draw_card(
    db: Session,
    game: models.CastleGame,
    player: models.CastleGamePlayer,
    user_id: int,
    user_name: str,
    deck_type: str = "main",
) -> models.CastleGameCardInstance:
    """Draw a random card from the specified deck into the player's hand."""
    if game.status != "active":
        raise ValueError("Game is not active")

    # Imperial Elegy deck gating: the main deck closes once the Great War
    # starts; the GW deck only opens then; National Goals use their own flow.
    if game.game_type_code == "ie":
        at_war = bool((game.game_variables or {}).get("great_war"))
        if deck_type == "ng":
            raise ValueError("National Goals are drawn via the National Goals action")
        if deck_type == "gw" and not at_war:
            raise ValueError("The Great War deck is not available until the Great War starts")
        if deck_type == "main" and at_war:
            raise ValueError("The main deck is closed during the Great War — draw from the Great War deck")

    turn = _current_turn(db, game.id)
    if game.game_type_code == "cos":
        from .games.cos import decks as COSD
        COSD.refill(db, game, deck_type)

    inst = (
        _lock_deck_rows(
            db.query(models.CastleGameCardInstance)
            .filter(
                models.CastleGameCardInstance.game_id == game.id,
                models.CastleGameCardInstance.deck_type == deck_type,
                models.CastleGameCardInstance.state == "in_deck",
            )
            .order_by(
                models.CastleGameCardInstance.draw_order.asc().nullslast()
            )
        )
        .first()
    )

    if not inst:
        raise ValueError(f"No cards remaining in the {deck_type} deck")
    if game.game_type_code == "ie" and deck_type == "main":
        from .games.ie import events as _ie_events
        if not _ie_events.useless_out(db, game, [inst], 1, user_id, user_name):
            return draw_card(db, game, player, user_id, user_name, deck_type)

    inst.state = "in_hand"
    inst.held_by_player_id = player.id
    inst.drawn_at = datetime.now(timezone.utc)
    db.flush()

    _log(db, game.id, turn, user_id, user_name, "draw_card", {
        "card_name": inst.card.name,
        "card_natural_id": inst.card.card_natural_id,
        "deck_type": deck_type,
        "faction": player.faction,
    }, card_instance_id=inst.id)
    _wake(db, game, player, user_id, user_name, inst)

    return inst


# The events fired this turn (PIP: an event never happens twice in a turn) are
# state, in game_variables.pip_events_this_turn {"turn": n, "ids": [...]}, not
# read back from the journal (docs/CASTLE_FASE1_DISENO.md, 6); a new turn
# makes the list stale by its turn number. A game older than this, mid-turn,
# has no such key: the turn's list is worked out once from the journal.
def _pip_events_from_log(db: Session, game_id: int, turn: int) -> list:
    rows = db.query(models.CastleActionLog.action_data).filter(
        models.CastleActionLog.game_id == game_id,
        models.CastleActionLog.turn_number == turn,
        models.CastleActionLog.action_type == "play_event",
    ).order_by(models.CastleActionLog.sequence_number).all()
    out = []
    for (data,) in rows:
        nid = (data or {}).get("card_natural_id")
        if nid and nid not in out:
            out.append(nid)
    return out


def _pip_events_this_turn(db: Session, game: models.CastleGame) -> list:
    turn = _current_turn(db, game.id)
    ev = (game.game_variables or {}).get("pip_events_this_turn")
    if isinstance(ev, dict):
        return list(ev.get("ids") or []) if ev.get("turn") == turn else []
    return _pip_events_from_log(db, game.id, turn)


def tm_played_this_turn(db: Session, game: models.CastleGame, turn: Optional[int] = None) -> List[tuple]:
    """TM 6.2: every main-deck card played this turn, from the journal: (faction, its number or its name,
    whether as an event). The cards of the windows (battles, sieges, the sea), of the Headlines, of the
    War Segment and of the Spring Deployment are journalled each in its own line. What was undone was
    not played (undo_steps.live_lines)."""
    from .undo_steps import live_lines
    turn = turn or _current_turn(db, game.id)
    out = []
    for e in live_lines(db, game.id, (
            "play_event", "play_ops", "tm_response_played", "tm_engage_card", "tm_naval_card", "tm_assault_start",
            "headlines_revealed", "tm_war_preparations", "tm_dow"), turn):
        kind, d = e.action_type, e.action_data or {}
        if kind in ("play_event", "play_ops", "tm_response_played"):
            out.append((d.get("faction"), d.get("card_natural_id"), kind != "play_ops"))
        elif kind in ("tm_engage_card", "tm_naval_card"):
            out.append((d.get("player"), d.get("card"), True))
        elif kind == "tm_assault_start" and d.get("card"):        # an immediate assault (TM-052, TM-055, TM-095)
            out.append((d.get("by"), d["card"], True))
        elif kind == "tm_war_preparations":
            out.append((d.get("faction"), "TM-097", True))
        elif kind == "tm_dow":           # 9.4 step 3: discarded "as if they had been played for CP"
            out += [(d.get("faction"), x, False) for x in d.get("paid") or []]
            if d.get("war_preparations"):
                out.append((d.get("faction"), "TM-097", True))
        elif kind == "headlines_revealed":     # the support, and the headline event (1st to 3rd also as its own line)
            for x in d.get("order") or []:
                out += [(x.get("faction"), x.get("support_card_natural_id"), False),
                        (x.get("faction"), x.get("headline_card_natural_id"), False)]
    return [x for x in out if x[1]]


def _tm_event_played_this_turn(db: Session, game: models.CastleGame, natural_id: str) -> bool:
    """TM 6.2: a card retrieved from the discard pile (Tanto Monta) is not played as an event again
    in a turn in which it already was."""
    ids = {natural_id} | {n for (n,) in db.query(models.CastleCard.name).filter_by(game_type_code="tm", card_natural_id=natural_id)}
    return any(ev and x in ids for _f, x, ev in tm_played_this_turn(db, game))


def _pip_event_fired_this_turn(db: Session, game: models.CastleGame, natural_id: str) -> bool:
    return natural_id in _pip_events_this_turn(db, game)


def _pip_note_event(db: Session, game: models.CastleGame, natural_id: str) -> None:
    ids = _pip_events_this_turn(db, game)
    if natural_id not in ids:
        ids.append(natural_id)
    gv = dict(game.game_variables or {})
    gv["pip_events_this_turn"] = {"turn": _current_turn(db, game.id), "ids": ids}
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")


def _tm_in_action_phase(db: Session, game: models.CastleGame) -> bool:
    """TM: after the Headlines and the Spring deployment, before the Winter."""
    if game.game_type_code != "tm" or game.status != "active":
        return False
    from .games.tm.movecheck import action_phase
    turn = game.current_turn or 1
    if not action_phase(game.game_variables or {}, turn):
        return False
    hp = db.query(models.CastleHeadlinesPhase).filter_by(game_id=game.id, turn_number=turn).first()
    # no Headlines yet this turn: still the Diplomacy Phase or the Headline Phase, where
    # no impulse card is played (Espionage has its own route; the moderator, 17 Dec 2026)
    return hp is not None and hp.status in ("completed", "skipped")


def _tm_before_headlines_revealed(db: Session, game: models.CastleGame) -> bool:
    """TM: this turn's Headline cards not revealed yet (the Card Draw and Diplomacy
    Phases, then the Headline Phase while the players choose)."""
    if game.game_type_code != "tm" or game.status != "active":
        return False
    hp = db.query(models.CastleHeadlinesPhase).filter_by(game_id=game.id, turn_number=game.current_turn or 1).first()
    return hp is None or hp.status == "pending"


def _tm_headline_player(game: models.CastleGame) -> Optional[str]:
    """10: the player whose executed Headline Event is being treated as an impulse (its CP
    spent through the server like an impulse's), or None."""
    if game.game_type_code != "tm" or game.status != "active":
        return None
    from .games.tm import impulses as _imp
    return _imp.headline_player((game.game_variables or {}).get("tm_impulse"), game.current_turn or 1)


def _tm_granted_player(game: models.CastleGame) -> Optional[str]:
    """Who is spending the CP an event played by another gave him (impulses.grant_cp), or None."""
    if game.game_type_code != "tm" or game.status != "active":
        return None
    from .games.tm import impulses as _imp
    return _imp.granted_player((game.game_variables or {}).get("tm_impulse"), game.current_turn or 1)


def tm_piracy_unmarked(game: models.CastleGame, faction: Optional[str]) -> bool:
    """Whether this player's piracy places no marker and ignores the once-a-zone limits now: by
    the CP of Barbary Pirates of Tlemcen or Algiers Regency (the impulse's grant), or in the
    Winter's Algiers Regency step (18.1). Their CP are spent all the same."""
    from .games.tm import impulses as _imp
    gv, turn = game.game_variables or {}, game.current_turn or 1
    if _imp.piracy_unmarked(gv.get("tm_impulse"), turn, faction):
        return True
    if faction != "muslim" or gv.get("tm_winter_started_turn") != turn:
        return False
    st = _tm_res_state(gv, turn)
    return bool(st.get("algiers")) and not (st.get("done") or {}).get("algiers:muslim")


def tm_cp_open_for(db: Session, game: models.CastleGame, faction: str) -> bool:
    """Whether this player may spend CP through the server now: in the Action Phase, or in
    the open impulse of its own Headline Event (10), with the CP another's gives him, or in the Winter's
    Algiers Regency step."""
    return _tm_in_action_phase(db, game) or (faction is not None and faction in (_tm_headline_player(game), _tm_granted_player(game))) \
        or tm_winter_cp(db, game, faction)


def _tm_algiers_open(gv: dict) -> bool:
    """The Winter's Algiers Regency step (18.1) is under way: the Muslim's 6 CP are not done with."""
    turn = gv.get("tm_winter_started_turn")
    st = _tm_res_state(gv, turn) if turn else {}
    return bool(st.get("algiers")) and "algiers:muslim" not in (st.get("done") or {})


def tm_winter_cp(db: Session, game: models.CastleGame, faction: Optional[str]) -> bool:
    """Whether this player spends CP in the Winter now: the Muslim, in its Algiers Regency step. The
    6 CP are an entry of the impulse log; a game already in that step gets it here, less the
    piracy it has done."""
    gv, turn = game.game_variables or {}, game.current_turn or 1
    if faction != "muslim" or gv.get("tm_winter_started_turn") != turn or not _tm_algiers_open(gv):
        return False
    from .games.tm import impulses as _imp
    if _imp.winter_player(gv.get("tm_impulse"), turn) is None:
        done = gv.get("tm_algiers_zones") if isinstance(gv.get("tm_algiers_zones"), dict) else {}
        zones = list(done.get("zones") or []) if done.get("turn") == turn else []
        _tm_save_gv(db, game, dict(gv, tm_impulse=_imp.open_winter(
            gv.get("tm_impulse"), turn, "muslim", "Algiers Regency", max(0, 6 - 2 * len(zones)), only=["naval_move", "piracy"],
            only_label="Algiers Regency", piracy_no_markers=True, **{"from": ["Algiers Regency"]})))
    return True


def _tm_algiers_close(db: Session, game: models.CastleGame) -> None:
    """The Algiers Regency step is over: what is left of its CP is lost (11.1)."""
    from .games.tm import impulses as _imp, open_questions as _oq
    gv = dict(game.game_variables or {})
    why = _oq.problem(gv, game.current_turn or 1)
    if why:
        raise ValueError(why)
    _tm_save_gv(db, game, dict(gv, tm_impulse=_imp.close_winter(gv.get("tm_impulse"), game.current_turn or 1)))


def tm_headline_open(db: Session, game: models.CastleGame, player: models.CastleGamePlayer, card, ops: bool = False) -> None:
    """10: the headline about to be executed opens its impulse; a Mandatory Event gives 3 CP (6.1),
    an event's own CP are set when it is resolved. ops: the card Tanto Monta retrieved, played for its CP."""
    from .games.tm import impulses as _imp
    turn = game.current_turn or 1
    gv = dict(game.game_variables or {})
    gv["tm_impulse"] = _imp.open_headline(gv.get("tm_impulse"), turn, player.faction, card.name,
                                          cp=(card.ops_value or 0) if ops else 3 if _is_mandatory(card) else 0,
                                          home=_imp.home_powers(card.card_natural_id))
    _tm_save_gv(db, game, gv)


def tm_granted_spent(db: Session, game: models.CastleGame) -> None:
    """In the Headlines, the CP an event gave another player are over once none is left (as the
    headline's own; in the Action Phase he ends them himself)."""
    from .games.tm import impulses as _imp, naval as _naval
    turn = game.current_turn or 1
    gv = dict(game.game_variables or {})
    who = _tm_granted_player(game)
    if who and _tm_headline_player(game) and not gv.get("tm_event") \
            and not _imp.cp_left(gv.get("tm_impulse"), turn, who) and not _imp.free_moves(gv.get("tm_impulse"), turn, who) \
            and not _naval.may_join(gv, turn, who):
        gv["tm_impulse"] = _imp.close(gv.get("tm_impulse"), turn, who)
        _tm_save_gv(db, game, gv)


def tm_headline_close(db: Session, game: models.CastleGame) -> Optional[str]:
    """The open headline impulse closed; who it was (or None)."""
    from .games.tm import impulses as _imp
    turn = game.current_turn or 1
    gv = dict(game.game_variables or {})
    who = _imp.headline_player(gv.get("tm_impulse"), turn)
    if who is None:
        return None
    gv["tm_impulse"] = _imp.close_headline(gv.get("tm_impulse"), turn)
    _tm_save_gv(db, game, gv)
    return who


def _tm_beltranejos_support(db: Session, game: models.CastleGame, turn: int, user_id: Optional[int], user_name: str) -> None:
    """20.4, at the end of a French impulse: 2 VP each to France and Portugal, once (games/tm/alcacovas.support)."""
    from .games.tm.alcacovas import support
    gv = dict(game.game_variables or {})
    sid = support(gv) if isinstance(gv.get("tm_markers"), list) else None
    if not sid:
        return
    gv["tm_beltranejos_support"] = {"turn": turn, "space": sid}
    for p, t, who in (("portugal", "vp_beltr_p", "Portugal"), ("france", "vp_beltr_f", "France")):
        _tm_add_vp(gv, p, [{"type": t, "label": f"Beltranejos support ({who}) (Turn {turn})", "vp": 2}])
    _tm_save_gv(db, game, gv)
    _log(db, game.id, turn, user_id, user_name, "tm_beltranejos_support",
         {"turn": turn, "space": (_tm_board_def()["spaces"].get(sid) or {}).get("name", sid)})


def tm_impulse_note(db: Session, game: models.CastleGame, player: models.CastleGamePlayer, kind: str,
                    user_id: Optional[int], user_name: str, card=None, cp: int = 0, cancelled: bool = False,
                    how: Optional[str] = None) -> None:
    """PR 9a (games/tm/impulses.py): an impulse taken in the Action Phase, or a pass;
    out of order (the moderator only: a player is refused before this), a warning in the journal and the Problems list.
    cancelled: the impulse of a card Witchcraft cancelled (TM-062: 2 CP, and no extension)."""
    if not _tm_in_action_phase(db, game) or not player or player.faction not in ("muslim", "portugal", "spain", "france"):
        return
    from .games.tm import impulses as _imp
    turn = game.current_turn or 1
    passed = {p.faction for p in game.players if p.status == "confirmed" and p.passed_current_turn}
    gv = dict(game.game_variables or {})
    st = gv.get("tm_impulse") or {}
    # a Response or Combat card that interrupts; for its CP in its player's own impulse it is a card like any other
    out_of_turn = bool(card) and not cancelled and _imp.out_of_turn_card(card.card_natural_id, card.card_type) \
        and _imp.is_response(st if st.get("turn") == turn else _imp.fresh(turn, passed - {player.faction}), turn, player.faction, kind, how)
    if ((gv.get("tm_plans") or {}).get(player.faction) or {}).get("pass") and not out_of_turn:
        from . import tm_plans
        tm_plans.cancel(db, game, player.faction, "pass")        # the notice of a pass that could not be made
        gv = dict(game.game_variables or {})
    before = (_imp.open_impulse(gv.get("tm_impulse"), turn) or {}).get("player")
    extends = card is not None and (card.deck_type or "") in ("naval", "caravan")
    if before == "france" and not extends and not out_of_turn:
        _tm_beltranejos_support(db, game, turn, user_id, user_name)      # France's impulse ends with the next one
        gv = dict(game.game_variables or {})
    if card is not None and (card.deck_type or "") in ("naval", "caravan"):
        # 11.0: a resource extends the impulse in which the player played a card
        st, warnings = _imp.extend(gv.get("tm_impulse"), turn, player.faction, card.name, cp)
    else:
        st, warnings = _imp.note(gv.get("tm_impulse"), turn, player.faction, kind, passed,
                                 card=f"{card.name} (cancelled by Witchcraft)" if cancelled else card.name if card else None,
                                 cp=cp, out_of_turn=out_of_turn, how=how,
                                 home=_imp.home_powers(card.card_natural_id) if card and not cancelled else None)
        if cancelled:
            st = _imp.no_extension(st, turn, player.faction, "Witchcraft")
    gv["tm_impulse"] = st
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    if before and before != player.faction and not _tm_impulse_open_of(db, game, before):
        # another player goes on without the last one having ended his impulse: his empty hand passes now
        _auto_pass_if_hand_empty(db, game, next((p for p in game.players if p.faction == before and p.status == "confirmed"), None),
                                 turn, user_id, user_name)
    if kind == "pass" and player.faction == "france":
        _tm_beltranejos_support(db, game, turn, user_id, user_name)
        gv = dict(game.game_variables or {})
    if warnings:
        from . import client_events
        for w in warnings:
            _log(db, game.id, turn, user_id, user_name, "tm_impulse_warning", {"faction": player.faction, "warning": w})
            client_events.record(db, "rule_warning", f"Impulse: {w}", user_id=user_id, game_id=game.id,
                                 detail={"turn": turn, "faction": player.faction})
    # TM-080 Italian Renaissance: France's choice once the new impulse it gave is over
    if gv.get("tm_renaissance") and not out_of_turn:
        from .games.tm import events as _tev
        from .games.tm.events_db import EventPort as _EvPort
        if not (card is not None and (card.deck_type or "") in ("naval", "caravan")):
            _tev.renaissance_draw(_EvPort(db, game, user_id, user_name))     # the new card played before ending the 2 CP
        _tev.renaissance_due(_EvPort(db, game, user_id, user_name))
    # 20.7 step 2: Maximilian's attack goes on at the start of each impulse of the event's player
    is_extension = card is not None and (card.deck_type or "") in ("naval", "caravan")
    if kind in ("ops", "event", "pass") and not is_extension and not out_of_turn \
            and (gv.get("tm_maximilian") or {}).get("player") == player.faction:
        from .games.tm import maximilian as _mx
        from .games.tm.engagement_db import DbPort as _DbPort
        _mx.on_impulse(_DbPort(db, game, user_id, user_name), player.faction)


def tm_spend_cp(db: Session, game: models.CastleGame, faction: str, action: str, user_id: Optional[int], user_name: str,
                cp: Optional[int] = None, note: str = "", auto: bool = False, fleet: Optional[str] = None,
                start: Optional[str] = None, arrive: Optional[str] = None, log: bool = True,
                morisco: bool = False, guanche: bool = False, resistance: bool = False, what: Optional[str] = None) -> Optional[dict]:
    """PR 9b: CP spent on an action, in the impulse of its player (games/tm/impulses.py):
    by the server for its own actions (auto), or as the player notes it. Warn mode.
    log=False when the caller writes its own fuller journal entry with the CP (the action
    menu's tm_action): one line per action, not two (owner, 11 December 2026).
    morisco: an action of the Moriscos, whose CP after the surrender are a resource's (20.1);
    resistance: one of the Beltranejos, whose CP after TM-107 are a resource's too (20.4)."""
    if not tm_cp_open_for(db, game, faction) or faction not in ("muslim", "portugal", "spain", "france"):
        if not auto:
            raise ValueError("CP are spent in the Action Phase (or in your own Headline Event)")
        return None
    from .games.tm import impulses as _imp
    turn = game.current_turn or 1
    gv = dict(game.game_variables or {})
    st, entry, warnings = _imp.spend(gv.get("tm_impulse"), turn, faction, action, cp=cp, note=note, auto=auto,
                                     fleet=fleet, start=start, arrive=arrive, guanche=guanche, what=what)
    gv["tm_impulse"] = st
    if morisco and gv.get("nasrids_surrender"):
        gv = _imp.morisco_spend(gv, turn, entry.get("cp") or 0)
    if resistance and _imp.resistance(gv):
        gv = _imp.resource_mark(gv, turn, _imp.RESISTANCE_ACTIVE, entry.get("cp") or 0)
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    if log:
        _log(db, game.id, turn, user_id, user_name, "tm_cp_spent", dict(entry, faction=faction,
             label=_imp.ACTIONS[action][0]))
    if warnings:
        from . import client_events
        for w in warnings:
            _log(db, game.id, turn, user_id, user_name, "tm_impulse_warning", {"faction": faction, "warning": w})
            client_events.record(db, "rule_warning", f"CP: {w}", user_id=user_id, game_id=game.id,
                                 detail={"turn": turn, "faction": faction})
    return entry


def tm_set_event_cp(db: Session, game: models.CastleGame, player: models.CastleGamePlayer, cp: int,
                    user_id: int, user_name: str) -> None:
    """The CP an event just played gave (6.1), for its impulse (or its Headline Event's, 10)."""
    if not tm_cp_open_for(db, game, player.faction):
        raise ValueError("Only in the Action Phase")
    from .games.tm import impulses as _imp
    turn = game.current_turn or 1
    if not 0 <= int(cp) <= 10:
        raise ValueError("Between 0 and 10 CP")
    gv = dict(game.game_variables or {})
    st, _w = _imp.set_event_cp(gv.get("tm_impulse"), turn, player.faction, int(cp))
    gv["tm_impulse"] = st
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "tm_event_cp", {"faction": player.faction, "cp": int(cp)})


def _tm_impulse_skip(db: Session, game: models.CastleGame, player: models.CastleGamePlayer) -> None:
    """A player out of the impulses (passed with an empty hand) or back in (un-pass)."""
    if not _tm_in_action_phase(db, game) or not player:
        return
    from .games.tm import impulses as _imp
    turn = game.current_turn or 1
    passed = {p.faction for p in game.players if p.status == "confirmed" and p.passed_current_turn}
    gv = dict(game.game_variables or {})
    st = dict(gv.get("tm_impulse") or {}) if (gv.get("tm_impulse") or {}).get("turn") == turn else _imp.fresh(turn, passed)
    if player.faction in passed and st.get("current") == player.faction:
        st["current"] = _imp.next_after(player.faction, passed)
    elif player.faction not in passed:
        st = _imp.unpass(st, turn, player.faction, passed)
    gv["tm_impulse"] = st
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()


def _tm_event_destination(game: models.CastleGame, player: models.CastleGamePlayer, card: models.CastleCard,
                          new_state: str) -> str:
    """TM 6.2: a card played as an event whose event cannot happen, or whose own "Remove ... if" is
    not met, goes to the discard pile, not out of the game nor on the table for good."""
    nid = card.card_natural_id
    if nid == TM_BOABDIL_CARD:                       # on the Player Card only when he is crowned
        return new_state if tm_boabdil_check(game, game.current_turn or 1)["met"] else "discarded"
    if new_state != "discarded" and tm_event_problem(game, player.faction, nid):
        return "discarded"
    from .games.tm import events as _tev
    leaves = _tev.leaves_the_game(game.game_variables or {}, game.current_turn or 1, nid)
    return new_state if leaves is None else "removed" if leaves else "discarded"


def _tm_headline_retrieved(game: models.CastleGame, player: models.CastleGamePlayer, card) -> bool:
    """The card Tanto Monta, executed as a Headline, has just retrieved, or any after Italian Renaissance,
    played in that segment (impulses.headline_new_card)."""
    if game.game_type_code != "tm":
        return False
    from .games.tm import impulses as _imp
    return _imp.headline_takes((game.game_variables or {}).get("tm_impulse"), game.current_turn or 1, player.faction,
                               card.card_natural_id, card.deck_type)


def _tm_card_problem(db: Session, game: models.CastleGame, inst: models.CastleGameCardInstance, play_type: str,
                     from_headlines: bool = False) -> Optional[str]:
    """TM: why this very card is not played this way at all, whenever it is tried, or None: asked
    before it is spent and before anybody is asked to answer it (tm_hold_play_for_response)."""
    if game.game_type_code != "tm":
        return None
    from .games.tm import events as _tev
    if inst.id in ((_tev.pending(game.game_variables or {}) or {}).get("data") or {}).get("cargo", {}).get("ids", ()):
        return "First choose which of the two resources the damaged Nao delivers (18.7)"
    if play_type != "event":
        return None
    from . import tm_espionage
    if tm_espionage.forced_instance(game) == inst.id:
        return "The Espionage you received can only be played for CP or to support your headline, never as an event"
    if inst.card.card_natural_id == "TM-097" and not from_headlines:
        return ("War Preparations is played as its event from the War Segment (to pay the wars declared) "
                "or from the Spring Deployment panel; here, play it for its CP.")
    if _tm_event_played_this_turn(db, game, inst.card.card_natural_id):
        return (f"'{inst.card.name}' was already played as an event this turn (6.2: a card taken back from the "
                f"discard pile is not played as an event twice in a turn): play it for its CP.")
    return None


def play_card(
    db: Session,
    game: models.CastleGame,
    player: models.CastleGamePlayer,
    card_instance: models.CastleGameCardInstance,
    play_type: str,
    user_id: int,
    user_name: str,
    notes: str = "",
    *,
    from_headlines: bool = False,
    pip_disposition: Optional[str] = None,
    pip_target: Optional[str] = None,
    tm_as: Optional[str] = None,
) -> models.CastleGameCardInstance:
    """
    Play a card.
    play_type: 'event' | 'ops'
    tm_as: TM, how the player in turn plays a Response card before his impulse (tm_as_problem)
    - event: goes to after_event_action state (discarded, removed, or in_play for 'sometimes')
    - ops:   always goes to discarded; blocked for mandatory cards
    """
    why = _cards.play_problem(game_active=game.status == "active", in_hand=card_instance.state == "in_hand",
                              mine=card_instance.held_by_player_id == player.id, play_type=play_type)
    if why:
        raise ValueError(why)

    # Block direct play of a card that's reserved in an active Headlines
    # submission. The /tm/headlines/play-current endpoint bypasses this
    # check via from_headlines=True.
    if not from_headlines:
        _tm_assert_not_reserved_in_headlines(db, game, card_instance)

    card = card_instance.card
    why = _tm_card_problem(db, game, card_instance, play_type, from_headlines)
    if why:
        raise ValueError(why)
    if game.game_type_code == "tm" and card_instance.deck_type in ("naval", "caravan"):
        # 6.3: VP, a card or units still in the hand (drawn before CASTLE revealed them as they
        # arrive): their effect, and no extension of the impulse. The CP ones go on below.
        _tm_resource_arrives(db, game, card_instance, player.faction, user_id, user_name)
        if card_instance.state != "in_hand":
            _auto_pass_if_hand_empty(db, game, player, game.current_turn or 1, user_id, user_name)
            return card_instance
    forced_dual = _pip_forced_dual(game, card, player)
    # PIP aid (Cards): an event never happens twice in the same turn; a card
    # whose event already fired this turn (e.g. retrieved from the discard) is
    # played for its CP only.
    if game.game_type_code == "pip" and _pip_event_fired_this_turn(db, game, card.card_natural_id):
        if play_type == "event":
            raise ValueError(f"The event of '{card.name}' already happened this turn (an event never "
                             f"happens twice in a turn): play it for its CP.")
        forced_dual = False

    ruler = False
    if game.game_type_code == "ie" and play_type == "ops":           # IE-105 with three cards or fewer in the hand
        from .games.ie import card_rules as _ie_rules
        ruler = _ie_rules.ruler_for_cp(db, game, player, card)
    why = _cards.play_type_problem(
        play_type, name=card.name, mandatory=_is_mandatory(card) and not ruler, forced_dual=forced_dual,
        aligned_faction=_pip_card_aligned_faction(game, card) if (play_type == "ops" and forced_dual) else None,
        card_type=card.card_type)
    if why:
        raise ValueError(why)

    # IE-1: the sequence's verdict (games/ie/sequence_db.py), before the card moves
    _ie_ctx = None
    if game.game_type_code == "ie":
        from .games.ie import sequence_db as _ie_seq
        _ie_ctx = _ie_seq.check_play(db, game, player, card, play_type, user_id)

    turn = _current_turn(db, game.id)
    retrieved = not from_headlines and _tm_headline_retrieved(game, player, card)      # TM-005's, within the Headline

    # where it goes: after_event_action, resources, the games' exceptions
    new_state = _cards.destination(
        game.game_type_code, play_type, card_type=card.card_type, deck_type=card.deck_type,
        after_event_action=card.after_event_action, natural_id=card.card_natural_id, home=_is_home(card),
        turn=turn, faction=player.faction, pip_disposition=pip_disposition, pip_target=pip_target)
    if game.game_type_code == "ie":
        from .games.ie import sequence_db as _ie_seq
        if _ie_seq.leaves_the_game(game, card, play_type):
            new_state = "removed"
    if game.game_type_code == "tm" and play_type == "event":
        new_state = _tm_event_destination(game, player, card, new_state)
    if game.game_type_code == "cos" and play_type == "event" and card.deck_type in ("main", "response"):
        from .games.cos import decks as _cos_decks
        new_state = _cos_decks.played_to(card)       # Active Events when its text keeps it on the table
    if game.game_type_code == "pip" and new_state == "in_play" and pip_target:
        gv = dict(game.game_variables or {})
        meta = dict(gv.get("pip_table_meta") or {})
        meta[str(card_instance.id)] = {
            "target": pip_target,
            "card_natural_id": card.card_natural_id,
            "owner": player.faction,
        }
        gv["pip_table_meta"] = meta
        game.game_variables = gv
        from sqlalchemy.orm.attributes import flag_modified
        flag_modified(game, "game_variables")
        if card.card_natural_id == "PIP-037" and play_type == "event":
            _pip_apply_ruler_falls_ill(game, pip_target)

    card_instance.state = new_state
    # Preserve held_by_player_id for HCs in any discard-like pile so we
    # know who they belong to (used by retrieve/return-to-hand logic).
    if not _cards.keeps_holder(new_state, _is_home(card)):
        card_instance.held_by_player_id = None
    card_instance.played_at = datetime.now(timezone.utc)
    if game.game_type_code == "pip" and play_type == "event":
        _pip_note_event(db, game, card.card_natural_id)   # before the journal line: a backfill must not count it twice
    if game.game_type_code == "cos" and play_type == "event" and card.deck_type in ("main", "response"):
        _cos_note_event(game, player, card_instance)
    db.flush()

    _log(db, game.id, turn, user_id, user_name, f"play_{play_type}", {
        "card_name": card.name,
        "card_natural_id": card.card_natural_id,
        "card_type": card.card_type,
        "card_description": card.description,
        "faction": player.faction,
        "ops_used": _cards.ops_used(play_type, mandatory=_is_mandatory(card), forced_dual=forced_dual,
                                    ops_value=card.ops_value),
        "final_state": new_state,
        "notes": notes,
        "aligned_faction": _pip_card_aligned_faction(game, card),
        "forced_dual": forced_dual,
    }, card_instance_id=card_instance.id)

    # TM 10: an executed headline is treated as an impulse, its CP spent through the server
    if game.game_type_code == "tm" and ((from_headlines and play_type == "event") or retrieved):
        tm_headline_open(db, game, player, card, ops=play_type == "ops")
    # TM (PR 9a): the impulse this card play takes
    if game.game_type_code == "tm" and not from_headlines and not retrieved:
        tm_impulse_note(db, game, player, play_type, user_id, user_name, card=card,
                        cp=(card.ops_value or 0) if play_type == "ops" else (3 if _is_mandatory(card) else 0), how=tm_as)

    # TM: bump the per-turn HC-play counter and auto-discard the 3rd HC
    # when the 2-HC cap is reached.
    if game.game_type_code == "tm" and _is_home(card):
        _tm_note_hc_play(db, game, player.faction, turn, user_id, user_name, card)

    # Imperial Elegy event hooks.
    if play_type == "event" and game.game_type_code == "ie":
        ie_event_unlocks(db, game, player, card, turn, user_id, user_name)
        if card.card_natural_id == IE_DUAL_MONARCHY_CARD:
            # The Dual Monarchy was played as the event — don't auto-deal it.
            gv = dict(game.game_variables or {})
            gv["dual_monarchy_played"] = True
            game.game_variables = gv
            db.flush()
        ie_effect_from_card(db, game, card, player.faction, turn, user_id, user_name)

    # TM toggle-linked cards: auto-flip the toggle when played as event.
    if play_type == "event":
        _tm_maybe_flip_toggle_for_card(
            db, game, card.card_natural_id, turn, user_id, user_name, card.name,
        )
        if game.game_type_code == "tm" and card.card_natural_id == TM_TORDESILLAS_CARD:
            tm_tordesillas(db, game, turn, turn, user_id, user_name)
        if game.game_type_code == "tm":
            from .games.tm import events as _tm_events
            if _tm_events.has_handler(card.card_natural_id):
                from .games.tm.events_db import EventPort
                _tm_events.on_play(EventPort(db, game, user_id, user_name), card.card_natural_id, card.name,
                                   player.faction, headline=from_headlines or retrieved)

    # Mandatory-card ruler succession (VQ): some mandatory events change the
    # ruler of a faction when played. Fires before VQ-049 / VQ-063 intercept
    # logic so an undecided Grand Vizier prompt can't sneak in between the
    # play and the throne change.
    if play_type == "event" and game.game_type_code == "vq":
        succession = VQ_MANDATORY_SUCCESSION.get(card.card_natural_id)
        if succession:
            new_faction, new_ruler = succession
            _apply_ruler_succession(
                db, game, turn, user_id, user_name,
                faction=new_faction,
                new_ruler=new_ruler,
                reason="mandatory_card",
                source_card=card.card_natural_id,
            )
    if play_type == "event" and game.game_type_code == "tm":
        succession = TM_MANDATORY_SUCCESSION.get(card.card_natural_id)
        if card.card_natural_id == "TM-037" and new_state == "discarded":
            succession = None                        # "Playable if Isabella has died": no ruler, the card may come back
        pope_key = TM_POPE_SUCCESSION.get(card.card_natural_id)
        is_conditional = card.card_natural_id in TM_CONDITIONAL_SUCCESSION
        # TM-062 Witchcraft can cancel non-mandatory succession events — never
        # mandatory ones (rulebook: Witchcraft cannot cancel MANDATORY events).
        # Also only in the action phase (not headlines) and from turn 3 onward.
        can_intercept = (
            (succession is not None or pope_key is not None)
            and not from_headlines
            and not _is_mandatory(card)
            and False   # response cards pause the whole play before it happens (tm_response_should_pause)
        )
        if succession and is_conditional:
            # Conditional succession (TM-025 Boabdil): the map says whether the
            # card's conditions hold; the ruler changes only if they do.
            new_faction, new_ruler = succession
            chk = tm_boabdil_check(game, turn)
            _log(db, game.id, turn, user_id, user_name, "tm_boabdil_check",
                 dict(chk, turn=turn, via="headlines" if from_headlines else "event"),
                 card_instance_id=card_instance.id)
            if chk["met"]:
                _apply_ruler_succession(
                    db, game, turn, user_id, user_name,
                    faction=new_faction, new_ruler=new_ruler,
                    reason="conditional_succession", source_card=card.card_natural_id,
                )
        elif succession and can_intercept:
            new_faction, new_ruler = succession
            tm_open_response_window(
                db, game, turn, user_id, user_name,
                card_natural_id=card.card_natural_id,
                card_instance_id=card_instance.id,
                triggering_player=player,
                deferred={
                    "kind": "ruler_succession",
                    "faction": new_faction,
                    "new_ruler": new_ruler,
                    "source_card": card.card_natural_id,
                },
            )
        elif pope_key and can_intercept:
            tm_open_response_window(
                db, game, turn, user_id, user_name,
                card_natural_id=card.card_natural_id,
                card_instance_id=card_instance.id,
                triggering_player=player,
                deferred={
                    "kind": "pope_succession",
                    "new_pope": pope_key,
                    "source_card": card.card_natural_id,
                },
            )
        elif succession:
            new_faction, new_ruler = succession
            _apply_ruler_succession(
                db, game, turn, user_id, user_name,
                faction=new_faction,
                new_ruler=new_ruler,
                reason="mandatory_card",
                source_card=card.card_natural_id,
            )
        elif pope_key:
            _apply_pope_succession(
                db, game, turn, user_id, user_name,
                new_pope=pope_key,
                source_card=card.card_natural_id,
            )

    # VQ-049 Conquest of the Philippines: when played as event, add 1 treasure
    # to Spain's board and flip philippines_conquered on, regardless of who
    # played it. The Ottoman can cancel the event by playing VQ-001 Grand
    # Vizier — if they have an HC in hand and Grand Vizier hasn't been played
    # publicly yet, pause and wait for their response (unless the Ottoman is
    # the one playing VQ-049 — they can't cancel their own event).
    # TM-075 Experienced Pilot: played as event on behalf of a player, who
    # does not suffer Plunder this winter (18.8); the resource panel reads it.
    if play_type == "event" and game.game_type_code == "tm" and (
            card.card_natural_id == "TM-075" or (card.name or "").strip().lower() == "experienced pilot"):
        tm_set_pilot(db, game, turn, player.faction, pip_target or player.faction, user_id, user_name)

    if play_type == "event" and card.card_natural_id == "VQ-049":
        if player.faction != "ottoman" and _ottoman_can_intercept(db, game):
            _set_pending_grand_vizier(
                db, game, turn, user_id, user_name,
                card_natural_id="VQ-049",
                card_instance_id=card_instance.id,
                player=player,
            )
        else:
            _trigger_vq049_philippines(db, game, turn, user_id, user_name)

    if _ie_ctx is not None:
        from .games.ie import sequence_db as _ie_seq
        _ie_seq.note_play(db, game, player, card_instance, _ie_ctx, user_id, user_name)
        if play_type == "event":
            from .games.ie import events as _ie_events            # the server resolves the event
            _ie_events.played(db, game, player, card_instance, user_id, user_name)
            if _ie_events.waiting(game):
                return card_instance            # the hand is looked at when the impulse ends

    # Playing a card can empty the hand — pass automatically then (mirrors the
    # deal-time auto-pass), so a player with no cards doesn't stall End Turn.
    # IE: not yet if the event draws a card (the end of the impulse looks again).
    if not (_ie_ctx is not None and play_type == "event" and _ie_seq.event_draws(card)):
        _auto_pass_if_hand_empty(db, game, player, turn, user_id, user_name)
    return card_instance


def discard_from_hand(
    db: Session,
    game: models.CastleGame,
    player: models.CastleGamePlayer,
    card_instance: models.CastleGameCardInstance,
    user_id: int,
    user_name: str,
    notes: str = "",
) -> models.CastleGameCardInstance:
    """Discard a card from hand without playing it."""
    why = _cards.discard_problem(in_hand=card_instance.state == "in_hand",
                                 mine=card_instance.held_by_player_id == player.id,
                                 natural_id=card_instance.card.card_natural_id)
    if why:
        raise ValueError(why)
    _tm_assert_not_reserved_in_headlines(db, game, card_instance)

    turn = _current_turn(db, game.id)
    is_hc = _is_home(card_instance.card)
    card_instance.state = _cards.discard_destination(game.game_type_code, is_hc)
    # Preserve held_by_player_id for any HC (so it can be returned to the
    # owner next turn / be exclusively retrievable by them).
    if not is_hc:
        card_instance.held_by_player_id = None
    card_instance.played_at = datetime.now(timezone.utc)
    db.flush()

    _log(db, game.id, turn, user_id, user_name, "discard_from_hand", {
        "card_name": card_instance.card.name,
        "faction": player.faction,
        "notes": notes,
    }, card_instance_id=card_instance.id)
    if game.game_type_code == "ie":
        from .games.ie import sequence_db as _ie_seq      # 9.1.4: a mandatory event discarded fires
        _ie_seq.mandatory_discarded(db, game, player, card_instance, user_id, user_name)

    _auto_pass_if_hand_empty(db, game, player, turn, user_id, user_name)
    return card_instance


def give_card(
    db: Session,
    game: models.CastleGame,
    from_player: models.CastleGamePlayer,
    to_player: models.CastleGamePlayer,
    card_instance: models.CastleGameCardInstance,
    user_id: int,
    user_name: str,
    notes: str = "",
    random: bool = False,
) -> models.CastleGameCardInstance:
    """Transfer a card from one player's hand to another."""
    if _is_home(card_instance.card):
        raise ValueError("Home cards cannot be given to another player")
    if card_instance.state != "in_hand":
        raise ValueError("Card is not in hand")
    if card_instance.held_by_player_id != from_player.id:
        raise ValueError("Card does not belong to this player")
    _tm_assert_not_reserved_in_headlines(db, game, card_instance)

    turn = _current_turn(db, game.id)
    card_instance.held_by_player_id = to_player.id
    db.flush()

    is_treasure = card_instance.card.card_type == "treasure" or card_instance.card.deck_type == "treasures"
    _log(db, game.id, turn, user_id, user_name, "give_card", {
        "card_name": card_instance.card.name,
        "from_faction": from_player.faction,
        "to_faction": to_player.faction,
        "random": random,
        "is_treasure": is_treasure,
        "deck_type": card_instance.card.deck_type,
        "notes": notes,
    }, card_instance_id=card_instance.id)

    _wake(db, game, to_player, user_id, user_name, card_instance)
    # Giving away your last card empties the giver's hand → auto-pass them.
    _auto_pass_if_hand_empty(db, game, from_player, turn, user_id, user_name)
    return card_instance


def resolve_active_event(
    db: Session,
    game: models.CastleGame,
    card_instance: models.CastleGameCardInstance,
    action: str,
    user_id: int,
    user_name: str,
    notes: str = "",
) -> models.CastleGameCardInstance:
    """Move an active (in_play) event card to discarded or removed."""
    if card_instance.state != "in_play":
        raise ValueError("Card is not an active event")
    if action not in ("discard", "remove"):
        raise ValueError("action must be 'discard' or 'remove'")

    # TM mandatory foreign wars (TM-024): always discarded, never removed.
    if (game.game_type_code == "tm"
            and card_instance.card.card_natural_id in TM_MANDATORY_FOREIGN_WARS
            and action != "discard"):
        raise ValueError(
            f"'{card_instance.card.name}' is a mandatory foreign war — it is "
            f"always discarded, never removed from the game"
        )

    # TM two-phase cards (TM-016, TM-017): the first resolution must be
    # 'discard' and any subsequent resolution must be 'remove'.
    if (game.game_type_code == "tm"
            and card_instance.card.card_natural_id in TM_TWO_PHASE_CARDS):
        previous = _tm_resolve_count(db, card_instance)
        required = "discard" if previous == 0 else "remove"
        if action != required:
            raise ValueError(
                f"'{card_instance.card.name}' must be resolved with '{required}' "
                f"this time (resolution #{previous + 1})"
            )

    turn = _current_turn(db, game.id)
    new_state = "discarded" if action == "discard" else "removed"
    is_hc = _is_home(card_instance.card)
    card_instance.state = new_state
    if not is_hc and new_state in ("discarded", "removed"):
        card_instance.held_by_player_id = None
    # PIP: drop this card's on-table target metadata now that it's resolved.
    if game.game_type_code == "pip":
        gv = dict(game.game_variables or {})
        meta = dict(gv.get("pip_table_meta") or {})
        if str(card_instance.id) in meta:
            meta.pop(str(card_instance.id), None)
            gv["pip_table_meta"] = meta
            game.game_variables = gv
            from sqlalchemy.orm.attributes import flag_modified
            flag_modified(game, "game_variables")
    if game.game_type_code == "tm":
        _tm_note_resolution(db, game, card_instance)     # before the journal line: a backfill must not count it
    db.flush()

    _log(db, game.id, turn, user_id, user_name, "resolve_active_event", {
        "card_name": card_instance.card.name,
        "card_natural_id": card_instance.card.card_natural_id,
        "final_state": new_state,
        "notes": notes,
    }, card_instance_id=card_instance.id)

    return card_instance


def random_discard_from_hand(
    db: Session,
    game: models.CastleGame,
    player: models.CastleGamePlayer,
    deck_type: str,
    user_id: int,
    user_name: str,
    exclude_mandatory: bool = False,
) -> models.CastleGameCardInstance:
    """Discard a random non-HC card of the given deck_type from the player's hand.

    When ``exclude_mandatory`` is True, mandatory cards are also left
    untouched (IE-047 The Dual Monarchy is not mandatory, so it stays eligible).

    Accepts the pseudo-deck-type ``"resources"`` (TM only) as a shorthand for
    the union of naval + caravan — used when a player owes 'a random resource'
    from a diplomacy deal without caring which flavour comes out."""
    from sqlalchemy.orm import joinedload
    if deck_type == "resources":
        deck_type_filter = models.CastleGameCardInstance.deck_type.in_(
            ("naval", "caravan")
        )
    else:
        deck_type_filter = models.CastleGameCardInstance.deck_type == deck_type
    hand = (
        db.query(models.CastleGameCardInstance)
        .options(joinedload(models.CastleGameCardInstance.card))
        .filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.state == "in_hand",
            models.CastleGameCardInstance.held_by_player_id == player.id,
            deck_type_filter,
        ).all()
    )
    def _protected(card: models.CastleCard) -> bool:
        if _is_home(card) or card.card_natural_id == "VQ-006":
            return True
        # Only genuine mandatory cards are kept. IE-047 The Dual Monarchy is
        # NOT a mandatory card, so it stays eligible for discard.
        if exclude_mandatory and _is_mandatory(card):
            return True
        return False

    eligible = [i for i in hand if not _protected(i.card)]
    # Exclude cards reserved in an active TM Headlines submission.
    if game.game_type_code == "tm":
        reserved_ids = set()
        rows = (
            db.query(models.CastleHeadlinesSubmission)
            .join(models.CastleHeadlinesPhase)
            .filter(
                models.CastleHeadlinesPhase.game_id == game.id,
                models.CastleHeadlinesPhase.status.in_(("pending", "revealed")),
            ).all()
        )
        for s in rows:
            reserved_ids.add(s.headline_card_instance_id)
            reserved_ids.add(s.support_card_instance_id)
        eligible = [i for i in eligible if i.id not in reserved_ids]
    if not eligible:
        raise ValueError(f"No eligible {deck_type} cards to discard")
    inst = rng_for(db, game).choice(eligible, key=lambda i: i.id, why="random discard")
    turn = _current_turn(db, game.id)
    inst.state = "discarded"
    inst.held_by_player_id = None
    inst.played_at = datetime.now(timezone.utc)
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "random_discard", {
        "card_name": inst.card.name,
        "deck_type": deck_type,
        "faction": player.faction,
        "exclude_mandatory": exclude_mandatory,
    }, card_instance_id=inst.id)
    if game.game_type_code == "ie":
        from .games.ie import sequence_db as _ie_seq      # 9.1.4: a mandatory event discarded fires
        _ie_seq.mandatory_discarded(db, game, player, inst, user_id, user_name)
    return inst


def secret_discard_hc(
    db: Session,
    game: models.CastleGame,
    player: models.CastleGamePlayer,
    card_instance: models.CastleGameCardInstance,
    user_id: int,
    user_name: str,
) -> models.CastleGameCardInstance:
    """Secretly discard an HC from hand. Only the player and moderator can see it."""
    _tm_assert_not_reserved_in_headlines(db, game, card_instance)
    if card_instance.state != "in_hand":
        raise ValueError("Card is not in hand")
    if card_instance.held_by_player_id != player.id:
        raise ValueError("Card does not belong to this player")
    if not _is_home(card_instance.card):
        raise ValueError("Secret discard only applies to home cards")

    turn = _current_turn(db, game.id)
    card_instance.state = "hc_discarded"
    card_instance.played_at = datetime.now(timezone.utc)
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "secret_discard_hc", {
        "faction": player.faction,
    }, card_instance_id=card_instance.id)
    return card_instance


def retrieve_from_discard(
    db: Session,
    game: models.CastleGame,
    player: models.CastleGamePlayer,
    card_instance: models.CastleGameCardInstance,
    user_id: int,
    user_name: str,
) -> models.CastleGameCardInstance:
    """Any non-moderator player retrieves a discarded / HC-discarded / removed
    card to their own hand. Removed is allowed too so a player can recover from
    an accidental remove (e.g. wrong button click) without bothering the mod."""
    if card_instance.state not in ("discarded", "hc_discarded", "removed"):
        raise ValueError("Card is not in the discard or removed pile")
    # Universal rule: a major power can never hold another power's home card.
    # Resolve the HC's rightful owner (majors by home_card_faction incl. the
    # 'ere'→byzantium alias, minor HCs by their current controller) — the
    # recorded holder is only a fallback. Refuse if it isn't this player.
    if _is_home(card_instance.card):
        owner = _resolve_home_card_player(db, game, card_instance.card)
        owner_id = owner.id if owner is not None else card_instance.held_by_player_id
        if owner_id != player.id:
            raise ValueError("Home cards can only be retrieved by their owner")
    turn = _current_turn(db, game.id)
    from_pile = card_instance.state  # capture before changing
    card_instance.state = "in_hand"
    card_instance.held_by_player_id = player.id
    card_instance.drawn_at = datetime.now(timezone.utc)
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "retrieve_from_discard", {
        "faction": player.faction,
        "card_name": card_instance.card.name,
        "card_id": card_instance.card_id,
        "deck_type": card_instance.deck_type,
        "from_pile": from_pile,
    })
    if game.game_type_code == "ie":
        from .games.ie import sequence_db as _ie_seq
        _ie_seq.note_taken_back(db, game, player, card_instance)
    _wake(db, game, player, user_id, user_name, card_instance)
    return card_instance


def show_cards_to_player(
    db: Session,
    game: models.CastleGame,
    from_player: models.CastleGamePlayer,
    to_user_id: int,
    card_instances: list,
    show_type: str,
    user_id: int,
    user_name: str,
    to_faction: Optional[str] = None,
    notes: str = "",
) -> list:
    """Create CastleShownCard records so to_user_id can privately see the cards."""
    turn = _current_turn(db, game.id)
    records = []
    for inst in card_instances:
        record = models.CastleShownCard(
            game_id=game.id,
            from_player_id=from_player.id,
            to_user_id=to_user_id,
            to_faction=to_faction,
            card_instance_id=inst.id,
            turn_number=turn,
            show_type=show_type,
        )
        db.add(record)
        records.append(record)
    db.flush()
    def _is_treas(inst):
        return inst.card.deck_type == "treasures" or inst.card.card_type == "treasure"
    all_treasure = all(_is_treas(i) for i in card_instances) if card_instances else False
    any_treasure = any(_is_treas(i) for i in card_instances) if card_instances else False
    item_type = "treasure" if all_treasure else ("mixed" if any_treasure else "card")
    _log(db, game.id, turn, user_id, user_name, "show_cards", {
        "to_user_id": to_user_id,
        "to_faction": to_faction,     # shown in the journal to the two players and the moderator only
        "show_type": show_type,
        "count": len(records),
        "from_faction": from_player.faction,
        "item_type": item_type,
        "notes": notes,
    })
    return records


def show_hand_publicly(
    db: Session,
    game: models.CastleGame,
    from_player: models.CastleGamePlayer,
    card_instances: list,
    user_id: int,
    user_name: str,
    notes: str = "",
) -> list:
    """Reveal a whole hand to the WHOLE table in one action.

    Every other seated player (the moderator included) gets the same private
    "shown to you" records a one-to-one reveal creates, AND the journal carries
    the full list — card code, name and CP — so the reveal stays auditable long
    after the turn it happened in. Returns the target players.
    """
    turn = _current_turn(db, game.id)
    targets = [
        p for p in game.players
        if p.status == "confirmed" and p.faction and p.id != from_player.id
    ]
    for p in targets:
        for inst in card_instances:
            db.add(models.CastleShownCard(
                game_id=game.id,
                from_player_id=from_player.id,
                to_user_id=p.user_id,
                to_faction=p.faction,
                card_instance_id=inst.id,
                turn_number=turn,
                show_type="hand",
            ))
    db.flush()
    listed = sorted(
        (
            {
                "card_natural_id": i.card.card_natural_id,
                "card_name": i.card.name,
                "ops_value": i.card.ops_value,
                "card_type": i.card.card_type,
            }
            for i in card_instances
        ),
        key=lambda c: c["card_natural_id"] or "",
    )
    _log(db, game.id, turn, user_id, user_name, "show_hand_public", {
        "from_faction": from_player.faction,
        "count": len(card_instances),
        "cards": listed,
        "to_factions": [p.faction for p in targets],
        "notes": notes,
    })
    return targets


def validate_end_turn(
    db: Session,
    game: models.CastleGame,
    player: models.CastleGamePlayer,
) -> list[str]:
    """Return list of blocking card names (home or mandatory cards still in hand)."""
    in_hand = (
        db.query(models.CastleGameCardInstance)
        .join(models.CastleCard, models.CastleGameCardInstance.card_id == models.CastleCard.id)
        .filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.state == "in_hand",
            models.CastleGameCardInstance.held_by_player_id == player.id,
        ).all()
    )

    def _blocks(card: models.CastleCard) -> bool:
        # CoS: the home cards are the power's court (Head, Heir, Regent and the
        # offices), held all game; "Mandatory" is only a note there.
        if game.game_type_code == "cos":
            return False
        if _is_home(card) or _is_mandatory(card):
            return True
        # IE-047 The Dual Monarchy: whoever holds it can never pass until it is
        # played — it behaves like a mandatory card without being flagged one.
        if game.game_type_code == "ie" and card.card_natural_id == IE_DUAL_MONARCHY_CARD:
            return True
        return False

    blocking = [inst.card.name for inst in in_hand if _blocks(inst.card)]

    # IE admin limit (pre-war): a player may only pass once their playable hand
    # is down to their admin limit — 1 card for everyone, 2 for the UK. Home
    # Cards and National Goals do not count.
    if game.game_type_code == "ie" and not (game.game_variables or {}).get("great_war"):
        limit = IE_ADMIN_LIMIT.get(player.faction, IE_ADMIN_LIMIT_DEFAULT)
        playable = sum(
            1 for inst in in_hand
            if inst.deck_type == "main" and not _is_home(inst.card)
        )
        if playable > limit:
            blocking.append(
                f"admin limit: play down to {limit} card{'s' if limit != 1 else ''} "
                f"(you hold {playable})"
            )

    return blocking


# ── Ruler bonuses ────────────────────────────────────────────────────────────
# Initial rulers and their bonuses. Mirror of the frontend table so the engine
# can enforce the admin-rating max-hand-size-to-pass rule. Other game types
# will get their rulers later; until then _admin_limit returns None for them
# and the check is skipped.
VQ_RULERS = {
    "elizabeth_i":      {"bonus_cards": 1, "admin": 2},
    "chwm":             {"bonus_cards": 0, "admin": 2},
    "charles_ix":       {"bonus_cards": 0, "admin": 1},
    "suleiman_i":       {"bonus_cards": 0, "admin": 2},
    "philip_ii":        {"bonus_cards": 1, "admin": 2},
    "maximilian_ii":    {"bonus_cards": 0, "admin": 1},
    "selim_ii":         {"bonus_cards": 1, "admin": 2},
    "henry_iii":        {"bonus_cards": 1, "admin": 1},
    "murad_iii":        {"bonus_cards": 0, "admin": 1},
    "rudolf_ii":        {"bonus_cards": 1, "admin": 1},
    "default_spain":    {"bonus_cards": 0, "admin": 1},
    "default_england":  {"bonus_cards": 0, "admin": 1},
    "default_france_1": {"bonus_cards": 0, "admin": 0},
    "default_france_2": {"bonus_cards": 0, "admin": 1},
    "default_hre":      {"bonus_cards": 0, "admin": 1},
}
VQ_INITIAL_RULERS = {
    "england":    "elizabeth_i",
    "protestant": "chwm",
    "france":     "charles_ix",
    "ottoman":    "suleiman_i",
    "spain":      "philip_ii",
    "hre":        "maximilian_ii",
}
TM_RULERS = {
    "muley_hacen":       {"bonus_cards": 4, "admin": 2},
    "afonso_v":          {"bonus_cards": 5, "admin": 1},
    "catholic_monarchs": {"bonus_cards": 4, "admin": 2},
    "louis_xi":          {"bonus_cards": 3, "admin": 0},
    "sultans_of_fez":    {"bonus_cards": 5, "admin": 1},
    "charles_viii":      {"bonus_cards": 2, "admin": 2},
    "joao_ii":           {"bonus_cards": 5, "admin": 2},
    "boabdil":           {"bonus_cards": 4, "admin": 0},
    "el_zagal":          {"bonus_cards": 5, "admin": 2},
    "manuel_i":          {"bonus_cards": 4, "admin": 2},
    "cardinal_cisneros": {"bonus_cards": 3, "admin": 1},
    "ferdinand_ii":      {"bonus_cards": 2, "admin": 0},
    "louis_xii":         {"bonus_cards": 2, "admin": 1},
}
# Cards that promote a new ruler when played as event (action phase, headlines,
# or forced — all paths). Card → (faction, ruler_key).
TM_MANDATORY_SUCCESSION = {
    "TM-018": ("france",   "charles_viii"),
    "TM-020": ("portugal", "joao_ii"),
    "TM-025": ("muslim",   "boabdil"),
    "TM-026": ("muslim",   "el_zagal"),
    "TM-035": ("portugal", "manuel_i"),
    "TM-037": ("spain",    "cardinal_cisneros"),
    "TM-038": ("spain",    "ferdinand_ii"),
    "TM-040": ("france",   "louis_xii"),
}
# Subset of TM_MANDATORY_SUCCESSION cards whose ruler change only applies if
# the card's stated in-game conditions are met (e.g. TM-025 Boabdil requires
# El Zagal as Muslim ruler AND Spanish control of Loja+Malaga or Granada).
# When played as event outside of Winter, the affected player is prompted
# yes/no — same pattern the Winter check already uses.
TM_CONDITIONAL_SUCCESSION = {"TM-025"}
# Cards that crown a new Pope when played as event.
TM_POPE_SUCCESSION = {
    "TM-015": "sixtus_iv",
    "TM-027": "innocent_viii",
    "TM-032": "alexander_vi",
    "TM-039": "julius_ii",
    "TM-041": "leo_x",
}
TM_INITIAL_RULERS = {
    "muslim":   "muley_hacen",
    "portugal": "afonso_v",
    "spain":    "catholic_monarchs",
    "france":   "louis_xi",
}
# Mandatory-card succession: when these cards are played as event the named
# faction gains a new ruler. Card → (faction, ruler_key).
VQ_MANDATORY_SUCCESSION = {
    "VQ-006": ("ottoman", "selim_ii"),
    "VQ-084": ("france",  "henry_iii"),
    "VQ-085": ("ottoman", "murad_iii"),
    "VQ-087": ("hre",     "rudolf_ii"),
}
# Death succession: ruler_key → new ruler_key. Only the rulers that can die
# at all appear here; that also gates the RIP button on the frontend.
VQ_DEATH_SUCCESSION = {
    "philip_ii":   "default_spain",
    "elizabeth_i": "default_england",
    "charles_ix":  "default_france_1",
    "henry_iii":   "default_france_2",
    "rudolf_ii":   "default_hre",
}
# Some deaths also remove cards from the game permanently (any state). Listed
# by natural_id so the snapshot/restore is unambiguous if the moderator undoes.
VQ_DEATH_REMOVES_CARDS = {
    "elizabeth_i": ["VQ-036"],  # Virgin Queen
}


def _apply_pope_succession(
    db: Session,
    game: models.CastleGame,
    turn: int,
    user_id: Optional[int],
    user_name: str,
    *,
    new_pope: str,
    source_card: Optional[str] = None,
) -> None:
    """Update game_variables.current_pope when a Pope-bearing card is played
    as event. Idempotent — no-op if the pope is unchanged."""
    gv = dict(game.game_variables or {})
    old_pope = gv.get("current_pope") or "paul_ii"
    if old_pope == new_pope:
        return
    gv["current_pope"] = new_pope
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "pope_succession", {
        "old_pope": old_pope,
        "new_pope": new_pope,
        "source_card": source_card,
    })


def _apply_ruler_succession(
    db: Session,
    game: models.CastleGame,
    turn: int,
    user_id: Optional[int],
    user_name: str,
    *,
    faction: str,
    new_ruler: str,
    reason: str,
    source_card: Optional[str] = None,
) -> None:
    """Update game_variables.rulers[faction] = new_ruler and write a
    ruler_succession log entry. Idempotent — no-op if the ruler is unchanged."""
    gv = dict(game.game_variables or {})
    rulers = dict(gv.get("rulers") or {})
    old_ruler = rulers.get(faction)
    if old_ruler == new_ruler:
        return
    rulers[faction] = new_ruler
    gv["rulers"] = rulers
    game.game_variables = gv
    db.flush()
    if old_ruler is None and game.game_type_code == "tm":     # not changed yet since the start
        old_ruler = TM_INITIAL_RULERS.get(faction)
    _log(db, game.id, turn, user_id, user_name, "ruler_succession", {
        "faction": faction,
        "old_ruler": old_ruler,
        "new_ruler": new_ruler,
        "reason": reason,
        "source_card": source_card,
    })
    if game.game_type_code == "tm" and new_ruler in ("ferdinand_ii", "cardinal_cisneros"):
        tm_ferdinand_sync(db, game, user_id, user_name)
    if game.game_type_code == "tm" and new_ruler in TM_LEADER_SUCCESSION:
        _tm_replace_leader(db, game, turn, user_id, user_name, *TM_LEADER_SUCCESSION[new_ruler])


# The cards that crown a new king also replace his leader counter (the card
# texts; 18.x Leaders: "add the new leader to the exact space occupied by the
# leader being replaced, unless that leader was captured"). TM-020, as printed:
# Afonso V dies and the Braganza leader takes his place (João II's counter is
# already on the map from the 1470 set-up, in Lisbon).
TM_LEADER_SUCCESSION = {
    "charles_viii": ("louis_xi", "charles_viii"),
    "joao_ii": ("alfonso_v", "braganza"),
    "manuel_i": ("joao_ii", "manuel_i"),
    "louis_xii": ("charles_viii", "louis_xii"),
}


def tm_dead_leaders(gv: dict) -> dict:
    """{the leader of a dead ruler: the reigning one's leader}, for the rulers of now."""
    out = {}
    for r in ((gv or {}).get("rulers") or {}).values():
        new = TM_LEADER_SUCCESSION[r][1] if r in TM_LEADER_SUCCESSION else None
        while r in TM_LEADER_SUCCESSION:
            r = TM_LEADER_SUCCESSION[r][0]
            out[r] = new
    return out


def _tm_replace_leader(db: Session, game: models.CastleGame, turn: int, user_id: Optional[int], user_name: str,
                       old: str, new: str) -> None:
    gv = dict(game.game_variables or {})
    ms = [dict(m) if isinstance(m, dict) else m for m in (gv.get("tm_markers") or [])]
    if any(isinstance(m, dict) and m.get("kind") == "leader" and m.get("id") == new for m in ms):
        return                                         # already there (placed by hand)
    om = next((m for m in ms if isinstance(m, dict) and m.get("kind") == "leader" and m.get("id") == old), None)
    where = om.get("space") if om else None
    if om is not None:
        ms.remove(om)
    placed = bool(where) and not str(where).startswith(("dungeon.", "turn_track"))
    why = None if placed else "captured" if where and str(where).startswith("dungeon.") else "not on the map"
    if gv.get("tm_quarantine"):                        # 18.5: the dead one does not come back from the Plague
        gv["tm_quarantine"] = [q for q in gv["tm_quarantine"] if q.get("id") != old]
    waits = False
    if not placed and gv.get("tm_board"):              # 8.1, 18.5: "treated as a newly arriving leader"
        b, power = _TmBoard(game, turn), (_tm_board_def()["leaders"].get(new) or {}).get("power")
        where = _tm_leader_home(b, power)
        placed, waits = bool(where), not where
        _tm_ask_leaders(game, gv, b, [(new, power, where, _tm_leader_homes(b, power))])
    if placed or waits:
        ms.append({"kind": "leader", "space": where if placed else "turn_track", "id": new})
    gv["tm_markers"] = ms
    _tm_save_gv(db, game, gv)
    names = {l["id"]: l.get("name", l["id"]) for l in (_tm_board_def().get("leaders") or {}).values()} \
        if isinstance(_tm_board_def().get("leaders"), dict) else {}
    _log(db, game.id, turn, user_id, user_name, "tm_leader_replaced", {
        "old": names.get(old, old), "new": names.get(new, new),
        "place": (_tm_board_def()["spaces"].get(where) or {}).get("name", where) if placed else None,
        "why": why, "waits": waits,
    })


# 20.5: Ferdinand's counter is one, two-sided: Aragon and Castile (it commands
# both, 5.1), and on its red reverse the Crown of Aragon alone. "Isabella Dies,
# Crown of Castile Split" flips it to the red side, and "Cardinal Cisneros
# Regent", which cancels Isabella's death's restrictions, back (the owner's
# ruling, 24 November 2026). So the side follows the Spanish ruler: red while
# it is Ferdinand II. The map keeps the sides as two leader ids; this puts the
# right one wherever Ferdinand is, after every write (castle/derived.py), which
# also corrects games set up with the red side. (20.5's displacements:
# games/tm/events.py, split_crowns_apart.)
TM_FERDINAND_SIDES = ("ferdinand", "ferdinand_aragon")


def tm_ferdinand_side(gv: dict) -> str:
    return "ferdinand_aragon" if ((gv or {}).get("rulers") or {}).get("spain") == "ferdinand_ii" else "ferdinand"


def tm_ferdinand_sync(db: Session, game: models.CastleGame, user_id: Optional[int] = None,
                      user_name: str = "system") -> Optional[str]:
    """Ferdinand's counter on the side the Spanish ruler calls for; the side put, or None."""
    if game.game_type_code != "tm":
        return None
    gv = dict(game.game_variables or {})
    ms = gv.get("tm_markers")
    if not isinstance(ms, list):
        return None
    st = gv.get("tm_engagement")
    if isinstance(st, dict) and st.get("step") not in (None, "done"):
        return None                                   # a sequence holds leaders by id: after it
    want = tm_ferdinand_side(gv)
    board = _tm_board_def()
    on_map = lambda sp: sp in board["spaces"] or sp in (board.get("seas") or {})
    # only on the map: a captive in a dungeon (the Diplomacy captive list holds his id)
    # or on the Turn Track keeps his side until he is back
    wrong = [m for m in ms if isinstance(m, dict) and m.get("kind") == "leader"
             and m.get("id") in TM_FERDINAND_SIDES and m.get("id") != want and on_map(m.get("space"))]
    if not wrong:
        return None
    gv["tm_markers"] = [dict(m, id=want) if any(m is w for w in wrong) else m for m in ms]
    _tm_save_gv(db, game, gv)
    _log(db, game.id, game.current_turn or 1, user_id, user_name, "tm_ferdinand_flipped",
         {"side": "red" if want == "ferdinand_aragon" else "two_colour", "space": wrong[0].get("space")})
    return want


def kill_ruler(
    db: Session,
    game: models.CastleGame,
    faction: str,
    user_id: int,
    user_name: str,
    successor: Optional[str] = None,
    renounce: bool = False,
) -> None:
    """Mark the current ruler of `faction` as dead. Looks up the death
    succession + any required card removals (e.g. Virgin Queen for
    Elizabeth I), snapshots prior state so a moderator can undo, then
    applies the change.

    VQ uses a fixed succession table. PIP succession is not deterministic
    (Conclave / Clash / Regency), so the caller passes the chosen `successor`
    ruler key (or 'regency' when none is available)."""
    if game.game_type_code not in ("vq", "pip"):
        raise ValueError("Death-based succession is only defined for VQ and PIP")
    gv = dict(game.game_variables or {})
    rulers = dict(gv.get("rulers") or {})
    initials = PIP_INITIAL_RULERS if game.game_type_code == "pip" else VQ_INITIAL_RULERS
    current = rulers.get(faction) or initials.get(faction)
    if current is None:
        raise ValueError(f"No ruler known for {faction}")

    if game.game_type_code == "pip":
        if not successor:
            raise ValueError("A successor must be chosen for PIP")
        if successor not in PIP_RULERS:
            raise ValueError(f"Unknown successor '{successor}'")
        if successor == current:
            raise ValueError("The successor must differ from the dead ruler")
        new_ruler = successor
    else:
        new_ruler = VQ_DEATH_SUCCESSION.get(current)
        if new_ruler is None:
            raise ValueError(f"{current} cannot die")

    # Snapshot any cards that the death will remove, so the mod can undo.
    snapshots = []
    for natural_id in VQ_DEATH_REMOVES_CARDS.get(current, []):
        rows = (
            db.query(models.CastleGameCardInstance)
            .join(models.CastleCard, models.CastleGameCardInstance.card_id == models.CastleCard.id)
            .filter(
                models.CastleGameCardInstance.game_id == game.id,
                models.CastleCard.card_natural_id == natural_id,
            ).all()
        )
        for inst in rows:
            snapshots.append({
                "id": inst.id,
                "natural_id": natural_id,
                "prev_state": inst.state,
                "prev_held_by": inst.held_by_player_id,
                "prev_draw_order": inst.draw_order,
            })
            inst.state = "removed"
            inst.held_by_player_id = None
            inst.draw_order = None

    # Record the undo snapshot before applying the succession itself.
    history = dict(gv.get("rulers_history") or {})
    history[faction] = {
        "prev_ruler": current,
        "removed_cards": snapshots,
    }
    gv["rulers_history"] = history
    # PIP: a ruler that RIPs is retired — never available for a future
    # Conclave/Clash again. A renounce (only Benedict X) leaves the throne but
    # stays in the pool, so it is NOT retired.
    if game.game_type_code == "pip" and not renounce:
        retired = list(gv.get("pip_retired_rulers") or [])
        if current and current not in retired:
            retired.append(current)
        gv["pip_retired_rulers"] = retired
    game.game_variables = gv
    db.flush()

    turn = _current_turn(db, game.id)
    _apply_ruler_succession(
        db, game, turn, user_id, user_name,
        faction=faction,
        new_ruler=new_ruler,
        reason="death",
    )
    # Romanos IV Diogenes: his accession puts unrest in 3 Byzantine keys, chosen
    # by the Seljuk, the HRE and the Normans — in Winter or mid-turn alike.
    if (game.game_type_code == "pip" and faction == "byzantium"
            and new_ruler == PIP_ROMANOS_RULER):
        _pip_open_romanos(db, game, user_id, user_name)


# ── PIP: Romanos IV Diogenes' accession — unrest in 3 Byzantine keys ─────────
PIP_ROMANOS_RULER = "romanos_iv"
# Each of these powers chooses ONE Byzantine-controlled key to put in unrest.
# Not secret: a key taken by one power can't be chosen by another.
PIP_ROMANOS_PICKERS = ("seljuk", "hre", "normandy")


def _pip_romanos_eligible_keys(game) -> list:
    """Keys Byzantium controls that are not already in unrest — the keys a
    picker may still choose. Sorted for a stable dropdown."""
    markers = (game.game_variables or {}).get("pip_markers") or []
    unrest = {m.get("city") for m in markers
              if isinstance(m, dict) and m.get("kind") == "unrest"}
    return sorted({
        m.get("city") for m in markers
        if isinstance(m, dict) and m.get("kind") == "control"
        and m.get("power") == "byzantium"
        and m.get("city") in _PIP_KEY_CITIES and m.get("city") not in unrest
    })


def _pip_open_romanos(db, game, user_id, user_name) -> bool:
    """Arm the Romanos pause. Only powers with a seated player choose; if no
    eligible key or no picker exists there is nothing to place. Returns True if
    the pause was opened."""
    if game.game_type_code != "pip":
        return False
    gv = dict(game.game_variables or {})
    if (gv.get("pip_romanos") or {}).get("active"):
        return False
    turn = _current_turn(db, game.id)
    seated = {p.faction for p in game.players if p.status == "confirmed" and p.faction}
    pickers = [f for f in PIP_ROMANOS_PICKERS if f in seated]
    eligible = _pip_romanos_eligible_keys(game)
    if not pickers or not eligible:
        _log(db, game.id, turn, user_id, user_name, "pip_romanos_skipped", {
            "reason": "no_pickers" if not pickers else "no_eligible_keys",
        })
        return False
    gv["pip_romanos"] = {"active": True, "pickers": pickers, "picks": {}, "turn": turn}
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "pip_romanos_opened", {
        "pickers": pickers, "eligible": eligible,
    })
    return True


def _pip_romanos_pick(db, game, faction, city, user_id, user_name) -> dict:
    """`faction` chooses the Byzantine key `city` for Romanos' unrest. The
    unrest marker lands on the map at once, so the key is gone for the others.
    When every picker has chosen (or no eligible key is left) the pause closes
    and any Winter deal it was holding is dealt. Returns the pause state."""
    gv = dict(game.game_variables or {})
    rom = dict(gv.get("pip_romanos") or {})
    if not rom.get("active"):
        raise ValueError("No Romanos unrest placement is in progress")
    if faction not in (rom.get("pickers") or []):
        raise ValueError(f"{faction} does not place one of Romanos' unrest markers")
    picks = dict(rom.get("picks") or {})
    if faction in picks:
        raise ValueError(f"{faction} has already chosen its key")
    if city not in _pip_romanos_eligible_keys(game):
        raise ValueError("That key is not available — it is not Byzantine, or is already in unrest")

    markers = list(gv.get("pip_markers") or [])
    markers.append({"city": city, "kind": "unrest"})
    gv["pip_markers"] = markers
    picks[faction] = city
    rom["picks"] = picks
    game.game_variables = gv            # eligibility below reads the new unrest

    done = (all(f in picks for f in rom["pickers"])
            or not _pip_romanos_eligible_keys(game))
    if done:
        gv.pop("pip_romanos", None)
    else:
        gv["pip_romanos"] = rom
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()

    turn = _current_turn(db, game.id)
    _log(db, game.id, turn, user_id, user_name, "pip_romanos_unrest", {
        "faction": faction, "city": city,
    })
    if done:
        _log(db, game.id, turn, user_id, user_name, "pip_romanos_completed", {
            "picks": picks,
        })
        # The Winter deal may have been waiting on this (it deals only once
        # every pause — Conclave included — is resolved).
        _pip_deal_deferred_hands(db, game, user_id, user_name)
    return {"active": not done, "picks": picks}


def revive_ruler(
    db: Session,
    game: models.CastleGame,
    faction: str,
    user_id: int,
    user_name: str,
) -> None:
    """Moderator-only: undo the most recent death for this faction. Restores
    the previous ruler key and any cards that were removed by the death."""
    if game.game_type_code not in ("vq", "pip"):
        raise ValueError("Death-based succession is only defined for VQ and PIP")
    gv = dict(game.game_variables or {})
    history = dict(gv.get("rulers_history") or {})
    entry = history.get(faction)
    if not entry:
        raise ValueError(f"No death to undo for {faction}")

    prev_ruler = entry.get("prev_ruler")
    if not prev_ruler:
        raise ValueError("Snapshot is missing prev_ruler")

    # Restore card states.
    for snap in entry.get("removed_cards") or []:
        inst = db.query(models.CastleGameCardInstance).filter(
            models.CastleGameCardInstance.id == snap["id"],
            models.CastleGameCardInstance.game_id == game.id,
        ).first()
        if not inst:
            continue
        inst.state = snap.get("prev_state") or "in_deck"
        inst.held_by_player_id = snap.get("prev_held_by")
        inst.draw_order = snap.get("prev_draw_order")

    # Restore ruler and clear the history entry.
    rulers = dict(gv.get("rulers") or {})
    old_dead = rulers.get(faction)
    rulers[faction] = prev_ruler
    gv["rulers"] = rulers
    history.pop(faction, None)
    gv["rulers_history"] = history
    # PIP: the death retired the restored ruler — un-retire it so it's the
    # current ruler again (mirrors kill_ruler's retirement).
    if game.game_type_code == "pip":
        retired = [k for k in (gv.get("pip_retired_rulers") or []) if k != prev_ruler]
        gv["pip_retired_rulers"] = retired
    # Undoing the death that crowned Romanos IV cancels his pending unrest
    # choice. Unrest already placed stays on the map (the moderator removes it
    # by hand if needed); a Winter deal it was holding is released below.
    romanos_cancelled = (
        game.game_type_code == "pip" and faction == "byzantium"
        and old_dead == PIP_ROMANOS_RULER
        and (gv.get("pip_romanos") or {}).get("active")
    )
    if romanos_cancelled:
        gv.pop("pip_romanos", None)
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()

    turn = _current_turn(db, game.id)
    _log(db, game.id, turn, user_id, user_name, "ruler_succession", {
        "faction": faction,
        "old_ruler": old_dead,
        "new_ruler": prev_ruler,
        "reason": "death_undone",
    })
    if romanos_cancelled:
        _log(db, game.id, turn, user_id, user_name, "pip_romanos_cancelled", {})
        _pip_deal_deferred_hands(db, game, user_id, user_name)


# PIP rulers — bonus_cards (card bonus), admin rating (None = n/a). The frontend
# holds the richer table (br/cr, availability, successors) for the succession
# picker; the engine only needs cards + admin here.
PIP_RULERS = {
    "leo_ix":        {"name": "Leo IX",                  "bonus_cards": 0, "admin": None},
    "nicholas_ii":   {"name": "Nicholas II",             "bonus_cards": 0, "admin": 0},
    "benedict_x":    {"name": "Benedict X",              "bonus_cards": 0, "admin": 0},
    "stephan_x":     {"name": "Stephan X",               "bonus_cards": 1, "admin": 1},
    "honorius_ii":   {"name": "Honorius II",             "bonus_cards": 0, "admin": 0},
    "alexander_ii":  {"name": "Alexander II",            "bonus_cards": 1, "admin": 1},
    "gregory_vii":   {"name": "Gregory VII",             "bonus_cards": 3, "admin": 1},
    "matthew_i":     {"name": "Matthew I",               "bonus_cards": 1, "admin": 1},
    "victor_iii":    {"name": "Victor III",              "bonus_cards": 1, "admin": 1},
    "clement_iii":   {"name": "Clement III",             "bonus_cards": 2, "admin": 0},
    "urban_ii":      {"name": "Urban II",                "bonus_cards": 2, "admin": 2},
    "theophilus_i":  {"name": "Theophilus I",            "bonus_cards": 2, "admin": 1},
    "john_xx":       {"name": "John XX",                 "bonus_cards": 1, "admin": 1},
    "gregory_viii":  {"name": "Gregory VIII",            "bonus_cards": 1, "admin": 1},
    "sylvester_iv":  {"name": "Sylvester IV",            "bonus_cards": 1, "admin": 1},
    "paschal_ii":    {"name": "Paschal II",              "bonus_cards": 1, "admin": 2},
    "empress_agnes": {"name": "Empress Agnes",           "bonus_cards": 0, "admin": 0},
    "henry_iv":      {"name": "Henry IV",                "bonus_cards": 0, "admin": 2},
    "william_ii":    {"name": "William II",              "bonus_cards": 3, "admin": 1},
    "robert_ii":     {"name": "Robert II",               "bonus_cards": 2, "admin": 1},
    "theodora":      {"name": "Theodora Porphyrogenita", "bonus_cards": 0, "admin": None},
    "michael_vi":    {"name": "Michael VI Bringas",      "bonus_cards": 0, "admin": 0},
    "isaac_i":       {"name": "Isaac I Komnenos",        "bonus_cards": 1, "admin": 1},
    "constantine_x": {"name": "Constantine X Doukas",    "bonus_cards": 0, "admin": 0},
    "romanos_iv":    {"name": "Romanos IV Diogenes",     "bonus_cards": 0, "admin": 1},
    "michael_vii":   {"name": "Michael VII Doukas",      "bonus_cards": 0, "admin": 0},
    "alexios_i":     {"name": "Alexios I Komnenos",      "bonus_cards": 2, "admin": 2},
    "tughril":       {"name": "Tughril",                 "bonus_cards": 4, "admin": 1},
    "alp_arslan":    {"name": "Alp Arslan",              "bonus_cards": 3, "admin": 2},
    "malik_shah":    {"name": "Malik Shah",              "bonus_cards": 2, "admin": 1},
    "kilij_arslan_i":{"name": "Kilij Arslan I",          "bonus_cards": 1, "admin": 0},
    # Temporary Regency (0/0) when a ruler dies with no successor available.
    "regency":       {"name": "Regency",                 "bonus_cards": 0, "admin": 0},
}
PIP_INITIAL_RULERS = {
    "hre": "empress_agnes", "byzantium": "theodora", "normandy": "william_ii",
    "seljuk": "tughril", "papacy": "leo_ix",
}
_RULER_TABLES_BY_GAME = {
    "vq": (VQ_RULERS, VQ_INITIAL_RULERS),
    "tm": (TM_RULERS, TM_INITIAL_RULERS),
    "pip": (PIP_RULERS, PIP_INITIAL_RULERS),
}


def _current_ruler_key(game: models.CastleGame, faction: str) -> Optional[str]:
    """game_variables.rulers can override the initial assignment (e.g. after a
    succession event). Returns the ruler key for this faction, or None."""
    stored = (game.game_variables or {}).get("rulers", {})
    if isinstance(stored, dict) and stored.get(faction):
        return stored.get(faction)
    tables = _RULER_TABLES_BY_GAME.get(game.game_type_code)
    if tables is None:
        return None
    _, initials = tables
    return initials.get(faction)


def _ruler_modifiers_for(game: models.CastleGame, faction: str) -> dict:
    """Return the per-turn modifier dict for a faction (or {})."""
    rm = (game.game_variables or {}).get("ruler_modifiers") or {}
    return rm.get(faction) or {}


def _effective_ruler(game: models.CastleGame, faction: str) -> Optional[dict]:
    """Resolve the ruler that is actually in effect for a faction, applying
    conditional rules (e.g. Boabdil + Gibraltar) and per-turn modifiers
    (e.g. headline VP-for-admin, TM-090 Ruler Falls Ill). Returns a dict
    with {key, bonus_cards, admin, extra, modifiers} or None."""
    key = _current_ruler_key(game, faction)
    if not key:
        return None
    tables = _RULER_TABLES_BY_GAME.get(game.game_type_code)
    if tables is None:
        return None
    rulers, _ = tables
    base = rulers.get(key)
    if base is None:
        return None
    bonus_cards = int(base.get("bonus_cards", 0))
    admin = int(base.get("admin", 0))
    extra = base.get("extra")
    modifiers: list[str] = []

    # Conditional rules
    gv = game.game_variables or {}
    if game.game_type_code == "tm" and key == "boabdil":
        if gv.get("tm_gibraltar_nasrid"):   # while the Nasrids hold Gibraltar (read from the map)
            admin = 1
            modifiers.append("Gibraltar held by Nasrids: admin → 1")

    # Per-turn modifiers (wiped at end of turn).
    mods = _ruler_modifiers_for(game, faction)
    loss = int(mods.get("headline_admin_loss") or 0)
    if loss > 0:
        new_admin = max(0, admin - loss)
        modifiers.append(f"Headline this turn: admin −{loss}")
        admin = new_admin
    if mods.get("ruler_falls_ill"):
        if not mods.get("card_marker"):      # the −1 Card is a marker on the player card (8.3)
            bonus_cards = bonus_cards - 1
        admin = 0
        modifiers.append("TM-090 Ruler Falls Ill this turn")
    # PIP-037 Ruler Falls Ill: admin → 0 this turn (the −1 hand is a card marker,
    # handled separately, so bonus_cards is untouched here).
    if mods.get("pip_admin_zero"):
        admin = 0
        modifiers.append("PIP-037 Ruler Falls Ill: admin 0 this turn")

    return {
        "key": key,
        "bonus_cards": bonus_cards,
        "admin": admin,
        "extra": extra,
        "modifiers": modifiers,
    }


def _admin_limit(game: models.CastleGame, faction: str) -> Optional[int]:
    """Maximum number of regular (non-HC, non-mandatory, non-treasure/resource)
    cards the player may keep in hand when passing. None when there is no
    ruler data for this game/faction yet — the rule is skipped in that case."""
    eff = _effective_ruler(game, faction)
    return eff["admin"] if eff else None


_NON_REGULAR_DECK_TYPES = _cards.NON_REGULAR_DECK_TYPES


def _admin_passable_count(
    db: Session,
    game: models.CastleGame,
    player: models.CastleGamePlayer,
) -> int:
    """Count cards in player's hand that count against the admin limit:
    main-deck cards that aren't home and aren't mandatory."""
    from sqlalchemy.orm import joinedload
    rows = (
        db.query(models.CastleGameCardInstance)
        .options(joinedload(models.CastleGameCardInstance.card))
        .filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.state == "in_hand",
            models.CastleGameCardInstance.held_by_player_id == player.id,
        ).all()
    )
    return sum(1 for inst in rows if _cards.counts_against_admin(
        deck_type=inst.deck_type, home=_is_home(inst.card), mandatory=_is_mandatory(inst.card)))


def end_turn(
    db: Session,
    game: models.CastleGame,
    player: models.CastleGamePlayer,
    user_id: int,
    user_name: str,
    once: bool = False,
    _planned: bool = False,
) -> None:
    """Mark a player as having passed their turn (provisional — reversible).
    TM, once: a pass for this impulse only (11.0): the player is not skipped later."""
    if game.status != "active":
        raise ValueError("Game is not active")
    if _pip_opening_active(game):
        raise ValueError("The Turn 1 opening is still in progress — resolve the Battle of Civitate first")
    if player.passed_current_turn:
        raise ValueError("You have already passed this round")

    if game.game_type_code == "cos":
        stage = ((game.game_variables or {}).get("cos") or {}).get("stage")
        if stage != "year_end":
            raise ValueError("The year is not over: CASTLE's turn ends after the sixth interim "
                             f"(the year is at {stage or 'its start'})")
    blocking = validate_end_turn(db, game, player)
    if blocking:
        raise ValueError(f"Must play before passing: {', '.join(blocking)}")

    # Admin-rating cap: the ruler's admin number is the maximum number of
    # regular cards the player may keep in hand when passing. Treasures and
    # resources don't count; HC and mandatory are excluded too (they're
    # already blocked by validate_end_turn anyway).
    # PIP is exempt during the Turn 1 opening: factions (e.g. Normandy with its
    # two pre-game cards) may carry their full opening hand regardless of admin.
    admin = None if _pip_opening_active(game) else _admin_limit(game, player.faction)
    court_excess = 0
    if game.game_type_code == "pip":
        _pip_set_court_intrigues_markers(game, player.faction, 0)
    if admin is not None:
        kept = _admin_passable_count(db, game, player)
        if kept > admin:
            # PIP-103 Court Intrigues: a power under it with no card worth 2 CP
            # or more passes anyway, keeping its cards (-1 card marker each).
            on_me = game.game_type_code == "pip" and _pip_court_intrigues_target(db, game) == player.faction
            why, court_excess = _cards.pass_over_admin(
                game.game_type_code, admin=admin, kept=kept, court_intrigues_on_me=on_me,
                holds_card_worth_2=_pip_has_card_worth(db, game, player, 2) if on_me else False)
            if why:
                raise ValueError(why)

    turn = _current_turn(db, game.id)
    _ie_warn = None
    if game.game_type_code == "ie":
        # IE-1: a pass for this impulse only (12.0: no hard pass), and the sequence's verdict
        from .games.ie import sequence_db as _ie_seq
        _ie_warn = _ie_seq.check_pass(db, game, player, user_id)
        once = bool(once) and _ie_warn is not None and db.query(models.CastleGameCardInstance).filter(
            models.CastleGameCardInstance.game_id == game.id, models.CastleGameCardInstance.state == "in_hand",
            models.CastleGameCardInstance.held_by_player_id == player.id,
            models.CastleGameCardInstance.deck_type != "ng").count() > 0
    else:
        once = bool(once) and game.game_type_code == "tm" and _tm_in_action_phase(db, game) and _tm_hand_count(db, game, player) > 0
    if not once:
        player.passed_current_turn = True
    if court_excess:
        _pip_set_court_intrigues_markers(game, player.faction, court_excess)
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "player_passed", {"faction": player.faction, **({"once": True} if once else {}),
                                                                   **({"planned": True} if _planned else {})})
    tm_impulse_note(db, game, player, "pass", user_id, user_name)
    if _ie_warn is not None:
        _ie_seq.on_pass(db, game, player, user_id, user_name, _ie_warn)
    _tm_phase_over_if_all_passed(db, game, user_id, user_name)
    tm_winter_start(db, game, user_id, user_name)
    if game.game_type_code == "tm":
        tm_open_gate(db, game)
    if game.game_type_code == "tm" and not _planned:
        tm_run_pass_plans(db, game)
    if court_excess:
        _log(db, game.id, turn, user_id, user_name, "pip_court_intrigues_pass", {
            "faction": player.faction, "excess": court_excess, "admin": admin,
        })


def _tm_maybe_flip_toggle_for_card(
    db: Session, game: models.CastleGame, card_natural_id: str,
    turn: int, user_id: int, user_name: str, card_name: Optional[str] = None,
) -> None:
    """If the given card has an associated toggle, flip it on (idempotent).
    Used by both the player-played-as-event path and the forced/removed paths
    so removing TM-022 (Muley Hacen) as a forced card also activates the
    muley_hacen_zahara toggle."""
    if game.game_type_code != "tm":
        return
    toggle_key = TM_TOGGLE_CARDS.get(card_natural_id)
    if not toggle_key:
        return
    gv = dict(game.game_variables or {})
    if gv.get(toggle_key):
        return
    if card_natural_id == "TM-106" and gv.get("tm_board") and isinstance(gv.get("tm_markers"), list):
        why = tm_alcacovas_unmet(_TmBoard(game, turn))
        if why:
            _log(db, game.id, turn, user_id, user_name, "tm_event",
                 {"nid": "TM-106", "note": f"not playable: {why}; the Peace of Alcaçovas is not signed"})
            return
    gv[toggle_key] = True
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "toggle_auto_activated", {
        "toggle": toggle_key,
        "card_natural_id": card_natural_id,
        "card_name": card_name,
    })
    if toggle_key == "peace_alcacovas":
        tm_peace_signed_cleanup(db, game, user_id, user_name)


def _tm_maybe_apply_succession_for_card(
    db: Session, game: models.CastleGame, card_natural_id: str,
    turn: int, user_id: int, user_name: str, card_name: Optional[str] = None,
    *, reason: str = "forced_card",
) -> None:
    """If the given card promotes a new ruler or Pope, apply that change.
    Used by both the play-as-event path and the forced/removed paths so a
    forced winter event (e.g. TM-018 Charles VIII as a winter T2 forced)
    still promotes the corresponding successor."""
    if game.game_type_code != "tm":
        return
    ruler_pair = TM_MANDATORY_SUCCESSION.get(card_natural_id)
    if ruler_pair is not None:
        new_faction, new_ruler = ruler_pair
        _apply_ruler_succession(
            db, game, turn, user_id, user_name,
            faction=new_faction,
            new_ruler=new_ruler,
            reason=reason,
            source_card=card_natural_id,
        )
    pope = TM_POPE_SUCCESSION.get(card_natural_id)
    if pope is not None:
        _apply_pope_succession(
            db, game, turn, user_id, user_name,
            new_pope=pope,
            source_card=card_natural_id,
        )


def _tm_events_left_on_the_table(db: Session, game: models.CastleGame, turn: int) -> list:
    """TM-019, TM-111 and an uncrowned TM-025 still on the table after their event, which belong in the
    discard pile (6.2; _tm_event_destination sends them there now)."""
    ids = ["TM-019", "TM-111"] + ([] if _current_ruler_key(game, "muslim") == "boabdil" else [TM_BOABDIL_CARD])
    return (db.query(models.CastleGameCardInstance)
            .join(models.CastleCard, models.CastleCard.id == models.CastleGameCardInstance.card_id)
            .filter(models.CastleGameCardInstance.game_id == game.id, models.CastleGameCardInstance.state == "in_play",
                    models.CastleCard.card_natural_id.in_(ids)).all())


def _tm_process_forced_cards(
    db: Session, game: models.CastleGame, old_turn: int,
    user_id: int, user_name: str,
) -> bool:
    """Force-remove every TM 'winter' card that should have been played by
    end of old_turn but isn't already in `removed`. Returns True if the
    Algiers interrupt should halt the turn advance."""
    if game.game_type_code != "tm":
        return False
    forced_list = TM_FORCED_CARDS_BY_TURN.get(old_turn, [])
    if old_turn in TM_BOABDIL_TURNS and TM_BOABDIL_CARD not in forced_list:
        forced_list = [TM_BOABDIL_CARD] + forced_list
    halted = False
    for natural_id in forced_list:
        if natural_id == TM_BOABDIL_CARD:                # only if his conditions hold (read from the map)
            if (game.game_variables or {}).get("boabdil_last_decided_turn") != old_turn \
                    and not _tm_card_in_state(db, game, TM_BOABDIL_CARD, "removed"):
                tm_boabdil_winter(db, game, old_turn, user_id, user_name)
            continue
        inst = (
            db.query(models.CastleGameCardInstance)
            .join(models.CastleCard, models.CastleCard.id == models.CastleGameCardInstance.card_id)
            .filter(
                models.CastleGameCardInstance.game_id == game.id,
                models.CastleCard.card_natural_id == natural_id,
            ).first()
        )
        if not inst or inst.state == "removed":
            continue
        from_state = inst.state
        from_faction = None
        if inst.held_by_player_id:
            holder = db.query(models.CastleGamePlayer).filter(
                models.CastleGamePlayer.id == inst.held_by_player_id
            ).first()
            from_faction = holder.faction if holder else None
        inst.state = "removed"
        inst.held_by_player_id = None
        db.flush()
        _log(db, game.id, old_turn, user_id, user_name, "forced_card_played", {
            "card_natural_id": natural_id,
            "card_name": inst.card.name,
            "from_state": from_state,
            "from_faction": from_faction,
            "algiers_interrupt": (natural_id == TM_ALGIERS_CARD),
        }, card_instance_id=inst.id)
        _tm_maybe_flip_toggle_for_card(
            db, game, natural_id, old_turn, user_id, user_name, inst.card.name,
        )
        _tm_maybe_apply_succession_for_card(
            db, game, natural_id, old_turn, user_id, user_name, inst.card.name,
            reason="forced_winter_event",
        )
        from .games.tm import events as _tm_events
        if natural_id in _tm_events.FORCED_EVENTS:       # 21.7: a new Pope, Ferrante's death, in the Winter too (no card drawn)
            from .games.tm.events_db import EventPort
            _tm_events.forced(EventPort(db, game, user_id, user_name), natural_id, inst.card.name)
        if natural_id == TM_TORDESILLAS_CARD:
            tm_tordesillas(db, game, old_turn, old_turn, user_id, user_name)
        if natural_id == TM_ALGIERS_CARD:
            halted = True
            _log(db, game.id, old_turn, user_id, user_name, "tm_algiers_interrupt", {
                "card_natural_id": natural_id,
                "message": "Muslim must play 6 CP before the turn can advance",
            })
    return halted


def _log_vp_recap(
    db: Session,
    game: models.CastleGame,
    turn: int,
    user_id: Optional[int],
    user_name: str,
) -> None:
    """Record an end-of-turn snapshot of every player's VP in the journal.

    Applies to every game type. Ties at game end are broken by the VP each
    player held in earlier turns, so this leaves a permanent record of the
    standings as each turn closes.
    """
    standings = [
        {
            "faction": p.faction,
            "player": p.user_display_name,
            "vp": p.current_vp,
        }
        for p in game.players
        if p.faction != "moderator"
    ]
    # Leaderboard order: highest VP first, faction name as a stable tiebreaker.
    standings.sort(key=lambda s: (-(s["vp"] or 0), s["faction"] or ""))
    _log(db, game.id, turn, user_id, user_name, "turn_vp_recap", {
        "turn": turn,
        "standings": standings,
    })


def _log_cards_recap(
    db: Session,
    game: models.CastleGame,
    turn: int,
    user_id: Optional[int],
    user_name: str,
    drawn_counts: dict,
) -> None:
    """Record how many regular (main-deck) cards each player was dealt as the
    new turn opened. Home cards are dealt separately and are NOT counted here.
    Players who drew nothing are still listed (0) so the recap is complete.
    """
    standings = [
        {
            "faction": p.faction,
            "player": p.user_display_name,
            "cards": drawn_counts.get(p.faction or str(p.id), 0),
        }
        for p in game.players
        if p.faction != "moderator" and p.status == "confirmed"
    ]
    # Most cards first, faction name as a stable tiebreaker.
    standings.sort(key=lambda s: (-(s["cards"] or 0), s["faction"] or ""))
    _log(db, game.id, turn, user_id, user_name, "turn_cards_recap", {
        "turn": turn,
        "standings": standings,
    })


def _tm_borgia_leaves(db: Session, game: models.CastleGame, turn: int, user_id: Optional[int], user_name: str) -> None:
    """TM-120 Cesare Borgia, Condottiere: "Leader is removed from the map at the end of the turn";
    21.7: "Borgia is removed from the map during the Card Draw Phase if any Pope other than
    Alexander VI is in power in Rome. If Alexander VI is the current Pope, Borgia remains in play"."""
    gv = dict(game.game_variables or {})
    ms = gv.get("tm_markers")
    if not isinstance(ms, list) or gv.get("current_pope") == "alexander_vi":
        return
    kept = [m for m in ms if not (isinstance(m, dict) and m.get("kind") == "leader" and m.get("id") == "borgia")]
    if len(kept) == len(ms):
        return
    gv["tm_markers"] = kept
    _tm_save_gv(db, game, gv)
    _log(db, game.id, turn, user_id, user_name, "tm_event", {"nid": "TM-120", "name": "Cesare Borgia, Condottiere",
                                                              "player": None, "note": "Borgia leaves the map at the end of the turn"})


def _clear_turn_track(db: Session, game: models.CastleGame, turn: int,
                      user_id: Optional[int], user_name: str) -> None:
    """Empty the Turn Track box of the PIP / TM board state into the pool."""
    key, where = {"pip": ("pip_markers", "city"), "tm": ("tm_markers", "space")}.get(game.game_type_code, (None, None))
    if not key:
        return
    gv = dict(game.game_variables or {})
    markers = gv.get(key)
    if not isinstance(markers, list):
        return
    # TM's leaders stay there: they re-enter in the Card Draw Phase (8.1; _tm_card_draw_upkeep)
    kept = [m for m in markers if not (isinstance(m, dict) and m.get(where) == "turn_track"
                                       and not (game.game_type_code == "tm" and m.get("kind") == "leader"))]
    if len(kept) == len(markers):
        return
    gv[key] = kept
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    _log(db, game.id, turn, user_id, user_name, "turn_track_cleared", {"removed": len(markers) - len(kept)})


def _advance_turn(
    db: Session,
    game: models.CastleGame,
    user_id: int,
    user_name: str,
    old_turn: int,
) -> dict:
    """Advance to the next turn: reset passes, add new cards, deal homes, auto-draw.

    Returns a dict with at least ``halted`` (bool). When ``halted`` is True
    the turn was NOT advanced (e.g. TM-033 Algiers interrupt fired) and
    callers should treat the End Turn request as a no-op transition.
    """
    # TM: the Victory Determination Phase of the turn that is closing (22.1,
    # 22.3, 22.4): surrenders, VP awarded then, the record and the winner.
    victory = None
    if game.game_type_code == "tm":
        _tm_winter_upkeep(db, game, old_turn, user_id, user_name)
        _tm_marriage_phase(db, game, old_turn, user_id, user_name)
        victory = _tm_victory_phase(db, game, old_turn, user_id, user_name)
        from .games.tm.events import surrender_hold as _surrender_hold
        hold = _surrender_hold(game.game_variables or {})
        if hold:                         # the Victory Phase goes on with the next End Turn
            return {"halted": True, "current_turn": old_turn, "why": hold}

    # End-of-turn VP snapshot for the turn that is closing (all game types).
    # Logged before any branch so it covers normal advance, the IE Great War
    # track, and the max-turns game-completion path alike.
    _log_vp_recap(db, game, old_turn, user_id, user_name)

    if victory:
        from . import game_end
        done = game_end.finish(db, game, old_turn, user_id, user_name, {
            "reason": "tm_victory", "turns_played": old_turn, "victory": victory,
        }, why="tm_victory")
        return {"halted": False, "completed": done, "end_pending": not done, "current_turn": old_turn, "victory": victory}

    # Imperial Elegy: once the Great War has been detonated, turns follow the
    # dedicated war track (no diplomacy, no automatic deals).
    if (game.game_variables or {}).get("great_war"):
        return _advance_war_turn(db, game, user_id, user_name)

    # IE: both per-turn tracks (chained CP and Industrialization) reset to zero
    # when the turn advances.
    if game.game_type_code == "ie":
        _ie_reset_turn_tracks(db, game, old_turn, user_id, user_name)

    state = _get_state(db, game.id)

    # TM forced cards are now applied via a dedicated frontend step
    # (POST /tm/apply-forced-events) BEFORE calling advance-turn.
    # Any cards still unresolved here are skipped — the frontend is
    # responsible for showing the "Apply Forced Events" button first.

    new_turn = old_turn + 1
    # Castles of Sand: a long Pass Time moves the year marker up 5 years
    # (Guidebook, Pass Time 12.2.3); a short one, the year itself.
    if game.game_type_code == "cos":
        from .games.cos import year as COSY
        new_turn = old_turn + COSY.years_passed(game.game_variables or {})

    if game.max_turns and new_turn > game.max_turns:
        # IE: if the game reaches the end of turn 7 without a Great War, all
        # National Goals are revealed (and scored manually) at game end: when
        # it ends, that is, once its moderator has confirmed it (castle/game_end.py).
        from . import game_end
        reveal = "ie_ng" if game.game_type_code == "ie" and not (game.game_variables or {}).get("great_war") else None
        done = game_end.finish(db, game, old_turn, user_id, user_name, {
            "reason": "max_turns_reached",
            "turns_played": old_turn,
            "ng_revealed": 0,
        }, reveal=reveal, why="max_turns_reached")
        return {"halted": False, "completed": done, "end_pending": not done, "current_turn": old_turn}

    state.current_turn = new_turn
    game.current_turn = new_turn
    _ie_place_turn_markers(db, game, user_id, user_name)

    for p in game.players:
        if p.status == "confirmed":
            p.passed_current_turn = False

    # PIP and TM boards: what waits on the Turn Track (naval units and leaders
    # eliminated last turn, naos home from a voyage) goes back to the pool —
    # off the board, ready to be built or brought back in.
    if game.game_type_code == "tm":
        from .games.tm import ocean_piracy as _op
        from .games.tm.engagement_db import DbPort as _DbPort
        _op.new_turn(_DbPort(db, game, user_id, user_name))
        from .games.tm import djerba as _dj
        gv_dj, back = _dj.new_turn(dict(game.game_variables or {}), new_turn)       # 21.8: the sunk corsair, free in Tunis
        if gv_dj != (game.game_variables or {}):
            _tm_save_gv(db, game, gv_dj)
        if back:
            _log(db, game.id, new_turn, user_id, user_name, "tm_djerba", {"turn": new_turn, "power": _dj.holder(gv_dj, new_turn)})
    _clear_turn_track(db, game, new_turn, user_id, user_name)
    if game.game_type_code == "tm":
        _tm_borgia_leaves(db, game, new_turn, user_id, user_name)

    # TM Winter (18.10): the minors resolved this turn go back to their
    # starting influence (game_variables.tm_minors, the Minor Powers tab).
    if game.game_type_code == "tm":
        gv_tm = dict(game.game_variables or {})
        tmin = gv_tm.get("tm_minors")
        from .games.tm import winter as _tmw      # the Winter's decisions (PR 10)
        if isinstance(tmin, dict):
            reset = _tmw.reset_resolved_minors(tmin)
            if reset:
                gv_tm["tm_minors"] = tmin
                game.game_variables = gv_tm
                from sqlalchemy.orm.attributes import flag_modified
                flag_modified(game, "game_variables")
                _log(db, game.id, new_turn, user_id, user_name, "tm_minors_reset", {"minors": reset})
        # (the Victory Determination Phase of the turn that ended ran before the
        # advance: _tm_victory_phase)
        tm_watch_power_status(db, game, user_id, user_name)
        gv_tm = dict(game.game_variables or {})
        # 18.2: a Nasrid home space Spain took this turn and still holds loses
        # its home property: its special Spanish control marker (the Arabic
        # seal) turns to the normal side. Spain can only take one at war.
        tmm = gv_tm.get("tm_markers")
        if isinstance(tmm, list):
            flipped = _tmw.clear_nasrid_home_seals(tmm)
            if flipped:
                gv_tm["tm_markers"] = tmm
                game.game_variables = gv_tm
                from sqlalchemy.orm.attributes import flag_modified
                flag_modified(game, "game_variables")
                _log(db, game.id, new_turn, user_id, user_name, "tm_nasrid_home_lost", {"spaces": flipped})
        # 18.9: the alliances between major powers are over (their Allied
        # markers come off the Diplomacy Chart); wars, and alliances with
        # minors, stay.
        tmm = gv_tm.get("tm_markers")
        if isinstance(tmm, list):
            kept, removed = _tmw.end_major_alliances(tmm)
            if removed:
                gv_tm["tm_markers"] = kept
                game.game_variables = gv_tm
                from sqlalchemy.orm.attributes import flag_modified
                flag_modified(game, "game_variables")
                _log(db, game.id, new_turn, user_id, user_name, "tm_major_alliances_ended", {"removed": removed})
        # 8.1 / 8.2 / 20.2: the new turn's Card Draw Phase upkeep
        _tm_card_draw_upkeep(db, game, new_turn, user_id, user_name)
        # 9.4: the Diplomacy Chart as the turn starts, to know later which
        # peace was made in this turn's negotiations
        from . import tm_diplomacy as _tmd
        gv_s = dict(game.game_variables or {})
        gv_s["tm_dip_start"] = dict(_tmd.chart_snapshot(game), turn=new_turn)
        _tm_save_gv(db, game, gv_s)

    # PIP: all committed religious leaders / archbishops reset to uncommitted
    # at the turn's end.
    if game.game_type_code == "pip":
        gv_st = dict(game.game_variables or {})
        from .games.pip import winter as _pipw      # the Winter's decisions (PR 10)

        # Winter step 2: remove every plunder marker from the map.
        markers = gv_st.get("pip_markers")
        if isinstance(markers, list):
            kept, n_off = _pipw.clear_plunder(markers)
            if n_off:
                gv_st["pip_markers"] = kept
                game.game_variables = gv_st
                from sqlalchemy.orm.attributes import flag_modified
                flag_modified(game, "game_variables")
                _log(db, game.id, new_turn, user_id, user_name, "pip_winter_plunder_cleared",
                     {"removed": n_off})

        stems = gv_st.get("pip_stems")
        if isinstance(stems, dict):
            # archbishops + patriarchs (dict-of-dicts) and Rome / Caliph
            if _pipw.uncommit_religious(stems):
                gv_st["pip_stems"] = stems
                game.game_variables = gv_st
                from sqlalchemy.orm.attributes import flag_modified
                flag_modified(game, "game_variables")

        # Minor powers resolved this turn return to their starting positions.
        for mkey in ("pip_minors",):
            minors = gv_st.get(mkey)
            if not isinstance(minors, dict):
                continue
            if _pipw.reset_resolved_minors(minors):
                gv_st[mkey] = minors
                game.game_variables = gv_st
                from sqlalchemy.orm.attributes import flag_modified
                flag_modified(game, "game_variables")

        # End of turn: alliances between two MAJORS are cancelled. Alliances
        # involving the Crusade or a minor, and all wars, persist. The stored
        # value is just the relationship overlay ('war' | 'allied'); the fixed
        # CP-cost base lives client-side.
        diplo = gv_st.get("pip_diplomacy")
        if isinstance(diplo, dict):
            if _pipw.cancel_major_alliances(diplo):
                gv_st["pip_diplomacy"] = diplo
                game.game_variables = gv_st
                from sqlalchemy.orm.attributes import flag_modified
                flag_modified(game, "game_variables")

        # Winter step 16: natural ruler mortality + succession (a Pope's death
        # opens a Conclave). old_turn is the Winter that is being resolved.
        _pip_winter_mortality(db, game, old_turn, user_id, user_name)
        # If an interactive pause is now open — a Papal election/Conclave (the
        # new Pope changes hand sizes) or Romanos IV's unrest (an unrest key
        # drops out of the Byzantine card count) — HOLD the card deal until
        # every one of them resolves.
        _pauses = _pip_deal_blocking_pauses(game)
        if _pauses:
            gv = dict(game.game_variables or {})
            gv["pip_deal_pending"] = {"turn": new_turn, "after": _pauses}
            game.game_variables = gv
            from sqlalchemy.orm.attributes import flag_modified
            flag_modified(game, "game_variables")
            db.flush()

    # Wipe per-turn ruler modifiers (headline VP-for-admin, TM-090 Ruler Falls
    # Ill, etc.) and the TM per-turn HC-play counter. Persistent ruler
    # changes (succession via card, death, etc.) live under
    # game_variables.rulers and are NOT touched here.
    gv_current = game.game_variables or {}
    if gv_current.get("ruler_modifiers") or gv_current.get("tm_hc_played_this_turn"):
        gv = dict(gv_current)
        if game.game_type_code == "tm":      # TM-090 played before its marker was placed: it goes on now, for the deal
            for fac, fm in (gv.get("ruler_modifiers") or {}).items():
                if (fm or {}).get("ruler_falls_ill") and not fm.get("card_marker"):
                    _tm_minus_card(gv, fac, "Ruler Falls Ill")
        gv.pop("ruler_modifiers", None)
        gv.pop("tm_hc_played_this_turn", None)
        game.game_variables = gv
        from sqlalchemy.orm.attributes import flag_modified
        flag_modified(game, "game_variables")
    db.flush()

    _log(db, game.id, new_turn, user_id, user_name, "turn_started", {"turn": new_turn})

    # Start a fresh diplomacy phase for the new turn.
    # TM has no diplomacy on Turn 1 (handled by start_game); from Turn 2
    # onwards the phase is created here, same as VQ. Castles of Sand has none.
    from .games.common.diplomacy import variant as _dip_variant
    if not _dip_variant(game.game_type_code).no_phase:
        db.add(models.CastleDiplomacyPhase(
            game_id=game.id, turn_number=new_turn, status="active", current_proposer_index=0,
        ))
    db.flush()
    # IE (2.1): the Prep Phase (deal, then the stability discard) comes before
    # Diplomacy, so its start is logged after the deal below.
    if game.game_type_code != "ie":
        _log(db, game.id, new_turn, user_id, user_name, "diplomacy_phase_started", {"turn": new_turn})

    # VQ-only end-of-turn board reset:
    # 1. Discard any treasures still on the Portuguese board, logging names.
    # 2. Move any treasures still on the Spanish board into Spain's hand.
    if game.game_type_code == "vq":
        _clear_pt_board_to_discard(db, game, new_turn, user_id, user_name)
        _move_spain_board_to_hand(db, game, new_turn, user_id, user_name)

    # Recycle the regular discard pile back into the deck. Exclude home
    # cards — they will be returned to their owner's hand by _deal_home_cards.
    # Castles of Sand keeps its discard piles: a deck is made again from its
    # own pile only when it runs out (games/cos/decks.refill).
    recycled = [] if game.game_type_code == "cos" else (
        db.query(models.CastleGameCardInstance)
        .join(models.CastleCard, models.CastleCard.id == models.CastleGameCardInstance.card_id)
        .filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.state == "discarded",
            models.CastleCard.card_type != "home",
            models.CastleCard.is_home_card == False,  # noqa: E712
        ).all()
    )
    if game.game_type_code == "tm":                  # 6.2: left on the table by games before 26 Dec 2026
        recycled += _tm_events_left_on_the_table(db, game, old_turn)
    if game.game_type_code == "ie":
        from .games.ie import sequence_db as _ie_seq
        _ie_wilhelm_ii(db, game, old_turn, user_id, user_name)
        out_for_good = [i for i in recycled if _ie_seq.leaves_the_deck(game, i.card)]
        for inst in out_for_good:                    # IE-079: its spaces are no longer Ottoman
            inst.state, inst.held_by_player_id = "removed", None
            _log(db, game.id, new_turn, user_id, user_name, "ie_card_removed", {
                "card_name": inst.card.name, "card_natural_id": inst.card.card_natural_id}, card_instance_id=inst.id)
        recycled = [i for i in recycled if i not in out_for_good]
    for inst in recycled:
        inst.state = "in_deck"
        inst.held_by_player_id = None
        inst.draw_order = None
    if recycled:
        db.flush()

    game_variables = game.game_variables or {}
    for t in range(old_turn + 1, new_turn + 1):      # every year passed (CoS's long Pass Time)
        _add_new_turn_cards(db, game, t, user_id, user_name, game_variables)
    # The discards and the new turn's cards are shuffled in BEFORE the deal (TM 6.2; IE 10.1: "each turn
    # the discard pile is always reshuffled into the draw deck before new cards are dealt"; VQ and PIP the
    # same). Until 25 Dec 2026 it was done after it: the new cards could not come out on their own turn.
    if game.game_type_code != "cos":     # CoS decks keep their order (the unique cards sit in the top 30)
        _shuffle_deck(db, game.id)
    # PIP: when the Pope died, the deal is deferred until the election resolves
    # (handled by _pip_deal_deferred_hands). Otherwise recompute hand sizes here
    # so a Winter succession (e.g. Tughril → Alp Arslan) deals the new size.
    _pip_deal_deferred = (game.game_type_code == "pip"
                          and (game.game_variables or {}).get("pip_deal_pending"))
    if game.game_type_code == "pip" and not _pip_deal_deferred:
        _pip_recompute_hand_sizes(db, game)
    if _pip_deal_deferred:
        drawn_counts = {}   # HCs + hands are dealt after the Pope is elected
    else:
        # Ruler Falls Ill (PIP-037) goes back into the deck and the deck is
        # reshuffled BEFORE dealing, so it can be redrawn this Winter.
        if _pip_return_falls_ill_to_deck(db, game, new_turn, user_id, user_name):
            _shuffle_deck(db, game.id)
        _deal_home_cards(db, game, new_turn, user_id, user_name)
        if game.game_type_code == "vq":
            _handle_selim_ii(db, game, new_turn, user_id, user_name)
        if game.game_type_code == "ie":
            _handle_dual_monarchy(db, game, new_turn, user_id, user_name)
        tm_extra = _tm_card_draw(db, game, new_turn, user_id, user_name) if game.game_type_code == "tm" else None
        if game.game_type_code == "cos":
            from .games.cos import decks as COSD
            rep = COSD.new_year(db, game, new_turn, since=old_turn)
            _log(db, game.id, new_turn, user_id, user_name, "cos_new_year", rep)
            drawn_counts = {f: sum(d.values()) for f, d in rep["drawn"].items()}
        else:
            drawn_counts = _auto_draw_for_players(db, game, new_turn, user_id, user_name, extra=tm_extra)
        if game.game_type_code == "tm":
            _tm_clear_card_markers(db, game, new_turn, user_id, user_name)
            if (game.game_variables or {}).get("tm_castile_split"):
                # TM-038: after the deal, Spain shows three cards to France
                from .games.tm import events as _tev
                from .games.tm.events_db import EventPort as _EvPort
                _tev.castile_split_due(_EvPort(db, game, user_id, user_name))
            if ((game.game_variables or {}).get("tm_nasrid_evacuation") or {}).get("form"):
                # 22.1: the Muslim's evacuation and the Morisco Uprising, before anyone goes on
                from .games.tm import events as _tev
                from .games.tm.events_db import EventPort as _EvPort
                _tev.surrender_due(_EvPort(db, game, user_id, user_name))
    # End-of-turn recap: how many regular cards each player was just dealt
    # (mirrors the VP recap; home cards excluded). When the deal is deferred
    # until the Pope election, skip it here — an all-zero recap is misleading;
    # the real recap is logged by _pip_deal_deferred_hands once the deal runs.
    if not _pip_deal_deferred:
        _log_cards_recap(db, game, new_turn, user_id, user_name, drawn_counts)
        # Expire on-table cards (PIP-037 reminder + the 5 sisters) now that the
        # deal has used their markers. Deferred deals do this after the election.
        _pip_end_turn_active_cleanup(db, game, new_turn, user_id, user_name)
    if game.game_type_code == "ie":
        _ie_clear_card_markers(db, game, new_turn, user_id, user_name)
        from .games.ie import events as _iev
        _iev.after_deal(db, game, user_id, user_name)       # IE-094: the Boxers' -1 markers stay
        # The Player Displays tab only exists with the map on (games started
        # before the map play without it).
        where = ", from the Player Displays tab" if (game.game_variables or {}).get("ie_board") else ""
        _log(db, game.id, new_turn, user_id, user_name, "message", {
            "text": "🃏 Prep Phase (10.0): cards dealt. Each player may now discard one random card (not a home "
                    f"card or a mandatory event) to gain 1 stability (10.4){where}; the UK "
                    "may instead flip India to its stable side. Then the Diplomacy Phase.",
            "faction": "moderator",
        })
        _log(db, game.id, new_turn, user_id, user_name, "diplomacy_phase_started", {"turn": new_turn})
        from .games.ie import sequence_db as _ie_seq      # IE-1: the sequence's new turn
        _ie_seq.sync(db, game, user_id, user_name)

    # VQ-only: refill the boards, from the deck shuffled above.
    if game.game_type_code == "vq":
        _refill_pt_board(db, game, new_turn, user_id, user_name, target=3)
        _refill_spain_board(db, game, new_turn, user_id, user_name)

    # TM T3→T4: Tlemcen automatically becomes Muslim.
    if game.game_type_code == "tm" and new_turn == 4:
        from sqlalchemy.orm.attributes import flag_modified
        gv2 = dict(game.game_variables or {})
        cols = dict(gv2.get("colonies", {}))
        tlem = dict(cols.get("tlemcen") or {})
        if tlem and tlem.get("owner") != "muslim":
            old_owner = tlem.get("owner") or "none"
            tlem["owner"] = "muslim"
            cols["tlemcen"] = tlem
            gv2["colonies"] = cols
            game.game_variables = gv2
            # SQLAlchemy doesn't track deep mutations of JSON columns —
            # without flag_modified() the reassignment above is a no-op at
            # commit time, which is why players saw the log entry but the
            # colony panel kept showing owner=NONE (bug reported on T3→T4).
            flag_modified(game, "game_variables")
            db.flush()
            _log(db, game.id, new_turn, user_id, user_name, "colony_owner_changed", {
                "colony": "tlemcen",
                "old_owner": old_owner,
                "new_owner": "muslim",
                "actor_faction": "system",
            })

    # TM: auto-refill colonies/caravans that have an owner but no resource.
    if game.game_type_code == "tm":
        _tm_refill_colonies(db, game, new_turn, user_id, user_name)
        # 8.4: a CP resource for each leader still held in a dungeon.
        _tm_dungeon_cp_resources(db, game, new_turn, user_id, user_name)
        # The new turn may bring spaces into play (the Berber spaces on turn 4).
        from .tm_vp import refresh as _tm_vp_refresh
        _tm_vp_refresh(db, game, user_id, user_name)

    return {"halted": False, "current_turn": new_turn}


def _handle_selim_ii(
    db: Session,
    game: models.CastleGame,
    new_turn: int,
    user_id: Optional[int],
    user_name: str,
) -> None:
    """VQ-006 Selim II: if not removed by end of turn 1, deal to Ottoman at start of turn 2.
    Delivered before auto-draw so it does not count against Ottoman's card allotment."""
    if new_turn != 2 or game.game_type_code != "vq":
        return

    selim_card = db.query(models.CastleCard).filter(
        models.CastleCard.game_type_code == "vq",
        models.CastleCard.card_natural_id == "VQ-006",
    ).first()
    if not selim_card:
        return

    inst = db.query(models.CastleGameCardInstance).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleGameCardInstance.card_id == selim_card.id,
    ).first()
    if not inst or inst.state == "removed":
        return  # Already played as mandatory event — nothing to do

    ottoman = next((p for p in game.players if p.faction == "ottoman"), None)
    if not ottoman:
        return

    inst.state = "in_hand"
    inst.held_by_player_id = ottoman.id
    inst.turn_entered = new_turn
    db.flush()

    _log(db, game.id, new_turn, user_id, user_name, "selim_ii_dealt", {
        "faction": "ottoman",
        "card_name": selim_card.name,
        "card_natural_id": selim_card.card_natural_id,
    })


def add_condition_cards(
    db: Session,
    game: models.CastleGame,
    condition: str,
    user_id: int,
    user_name: str,
) -> int:
    """Add condition-gated cards to the deck (e.g. when catholic_league activates).
    Returns the number of cards added."""
    turn = _current_turn(db, game.id)
    cards = db.query(models.CastleCard).filter(
        models.CastleCard.game_type_code == game.game_type_code,
        models.CastleCard.available_condition == condition,
        models.CastleCard.available_from_turn <= turn,
    ).all()

    added = 0
    for card in cards:
        if _is_home(card):
            continue
        # Check not already in deck/in play
        existing = db.query(models.CastleGameCardInstance).filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.card_id == card.id,
        ).first()
        if existing:
            continue
        inst = models.CastleGameCardInstance(
            game_id=game.id,
            card_id=card.id,
            deck_type=card.deck_type,
            state="in_deck",
            turn_entered=turn,
        )
        db.add(inst)
        db.flush()
        _log(db, game.id, turn, user_id, user_name, "card_entered_deck", {
            "card_name": card.name,
            "card_natural_id": card.card_natural_id,
            "reason": condition,
        }, card_instance_id=inst.id)
        added += 1

    return added


def take_board_treasure_to_hand(
    db: Session,
    game: models.CastleGame,
    player: models.CastleGamePlayer,
    card_instance: models.CastleGameCardInstance,
    user_id: int,
    user_name: str,
) -> models.CastleGameCardInstance:
    """Spain moves a board treasure to their in-hand collection."""
    if card_instance.state != "on_board":
        raise ValueError("Card is not on the board")
    if card_instance.held_by_player_id != player.id:
        raise ValueError("Card does not belong to this player")
    if player.faction != "spain":
        raise ValueError("Only Spain can take board treasures to hand")

    turn = _current_turn(db, game.id)
    card_instance.state = "in_hand"
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "board_to_hand", {
        "card_name": card_instance.card.name,
        "faction": player.faction,
    }, card_instance_id=card_instance.id)
    return card_instance


def add_treasure_to_board(
    db: Session,
    game: models.CastleGame,
    spain_player: models.CastleGamePlayer,
    user_id: int,
    user_name: str,
    actor_faction: Optional[str] = None,
) -> models.CastleGameCardInstance:
    """Moderator/admin adds a random treasure from the deck to Spain's board (max 5)."""
    current_count = db.query(models.CastleGameCardInstance).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleGameCardInstance.state == "on_board",
        models.CastleGameCardInstance.held_by_player_id == spain_player.id,
    ).count()
    if current_count >= 6:
        raise ValueError("Spain's board already has 6 treasures (maximum)")
    from sqlalchemy.orm import joinedload
    available = (
        _lock_deck_rows(
            db.query(models.CastleGameCardInstance)
            .options(joinedload(models.CastleGameCardInstance.card))
            .filter(
                models.CastleGameCardInstance.game_id == game.id,
                models.CastleGameCardInstance.deck_type == "treasures",
                models.CastleGameCardInstance.state == "in_deck",
            )
        ).all()
    )
    if not available:
        raise ValueError("No treasures remaining in the treasure deck")
    inst = rng_for(db, game).choice(available, key=lambda i: i.id, why="treasure to the board")
    turn = _current_turn(db, game.id)
    inst.state = "on_board"
    inst.held_by_player_id = spain_player.id
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "treasure_added_to_board", {
        "card_name": inst.card.name,
        "faction": "spain",
        "actor_faction": actor_faction,
    }, card_instance_id=inst.id)
    return inst


def _clear_pt_board_to_discard(
    db: Session,
    game: models.CastleGame,
    turn: int,
    user_id: Optional[int],
    user_name: str,
) -> list:
    """End-of-turn step 1: discard every treasure on the Portuguese board, logging names."""
    from sqlalchemy.orm import joinedload
    pt_cards = (
        db.query(models.CastleGameCardInstance)
        .options(joinedload(models.CastleGameCardInstance.card))
        .filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.state == "on_board_pt",
        ).all()
    )
    names = []
    for inst in pt_cards:
        inst.state = "discarded"
        inst.held_by_player_id = None
        inst.played_at = datetime.now(timezone.utc)
        names.append(inst.card.name)
    if pt_cards:
        db.flush()
        _log(db, game.id, turn, user_id, user_name, "pt_board_end_turn_clear", {
            "count": len(pt_cards),
            "card_names": names,
        })
    return pt_cards


def _move_spain_board_to_hand(
    db: Session,
    game: models.CastleGame,
    turn: int,
    user_id: Optional[int],
    user_name: str,
) -> list:
    """End-of-turn step 2: move every Spain board treasure into Spain's hand (no card names in log)."""
    spain_player = next((p for p in game.players if p.faction == "spain" and p.status == "confirmed"), None)
    if not spain_player:
        return []
    cards = (
        db.query(models.CastleGameCardInstance)
        .filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.state == "on_board",
            models.CastleGameCardInstance.held_by_player_id == spain_player.id,
        ).all()
    )
    for inst in cards:
        inst.state = "in_hand"
        inst.drawn_at = datetime.now(timezone.utc)
        # held_by_player_id stays spain_player.id
    if cards:
        db.flush()
        _log(db, game.id, turn, user_id, user_name, "spain_board_end_turn_to_hand", {
            "count": len(cards),
            "faction": "spain",
        })
    return cards


def _refill_pt_board(
    db: Session,
    game: models.CastleGame,
    turn: int,
    user_id: Optional[int],
    user_name: str,
    *,
    target: int = 3,
    actor_faction: Optional[str] = None,
    log_action: str = "pt_board_end_turn_refill",
) -> list:
    """Add random treasures from the treasure deck until the PT board has `target` cards."""
    current = db.query(models.CastleGameCardInstance).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleGameCardInstance.state == "on_board_pt",
    ).count()
    needed = max(0, target - current)
    if needed == 0:
        return []
    available = _lock_deck_rows(db.query(models.CastleGameCardInstance).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleGameCardInstance.deck_type == "treasures",
        models.CastleGameCardInstance.state == "in_deck",
    )).all()
    added = []
    for _ in range(needed):
        if not available:
            break
        inst = rng_for(db, game).choice(available, key=lambda i: i.id, why="refill the Portuguese board")
        available.remove(inst)
        inst.state = "on_board_pt"
        inst.held_by_player_id = None
        inst.drawn_at = datetime.now(timezone.utc)
        added.append(inst)
    if added:
        db.flush()
        _log(db, game.id, turn, user_id, user_name, log_action, {
            "count": len(added),
            "target": target,
            "from_count": current,
            "actor_faction": actor_faction,
        })
    return added


def _refill_spain_board(
    db: Session,
    game: models.CastleGame,
    turn: int,
    user_id: Optional[int],
    user_name: str,
) -> list:
    """End-of-turn: fill Spain's board to 4 (or 5 if philippines_conquered)."""
    spain_player = next((p for p in game.players if p.faction == "spain" and p.status == "confirmed"), None)
    if not spain_player:
        return []
    philippines = bool((game.game_variables or {}).get("philippines_conquered"))
    target = 5 if philippines else 4
    current = db.query(models.CastleGameCardInstance).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleGameCardInstance.state == "on_board",
        models.CastleGameCardInstance.held_by_player_id == spain_player.id,
    ).count()
    needed = max(0, target - current)
    if needed == 0:
        return []
    available = _lock_deck_rows(db.query(models.CastleGameCardInstance).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleGameCardInstance.deck_type == "treasures",
        models.CastleGameCardInstance.state == "in_deck",
    )).all()
    added = []
    for _ in range(needed):
        if not available:
            break
        inst = rng_for(db, game).choice(available, key=lambda i: i.id, why="refill Spain's board")
        available.remove(inst)
        inst.state = "on_board"
        inst.held_by_player_id = spain_player.id
        inst.drawn_at = datetime.now(timezone.utc)
        added.append(inst)
    if added:
        db.flush()
        _log(db, game.id, turn, user_id, user_name, "spain_board_end_turn_refill", {
            "count": len(added),
            "target": target,
            "philippines_conquered": philippines,
        })
    return added


def _set_pending_grand_vizier(
    db: Session,
    game: models.CastleGame,
    turn: int,
    user_id: Optional[int],
    user_name: str,
    *,
    card_natural_id: str,
    card_instance_id: int,
    player: models.CastleGamePlayer,
) -> None:
    """Pause an event waiting for the Ottoman to decide whether to cancel
    with Grand Vizier. Other game-state-changing endpoints check this and
    reject Ottoman actions until it is cleared."""
    gv = dict(game.game_variables or {})
    gv["pending_grand_vizier"] = {
        "card_natural_id": card_natural_id,
        "card_instance_id": card_instance_id,
        "player_id": player.id,
        "player_faction": player.faction,
    }
    game.game_variables = gv
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "grand_vizier_pending", {
        "faction": player.faction,
        "card_natural_id": card_natural_id,
    }, card_instance_id=card_instance_id)


def _ottoman_player(db: Session, game: models.CastleGame) -> Optional[models.CastleGamePlayer]:
    return next(
        (p for p in game.players if p.faction == "ottoman" and p.status == "confirmed"),
        None,
    )


def _ottoman_has_any_hc(db: Session, game: models.CastleGame, ottoman: models.CastleGamePlayer) -> bool:
    from sqlalchemy.orm import joinedload
    in_hand = (
        db.query(models.CastleGameCardInstance)
        .options(joinedload(models.CastleGameCardInstance.card))
        .filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.state == "in_hand",
            models.CastleGameCardInstance.held_by_player_id == ottoman.id,
        )
        .all()
    )
    return any(_is_home(inst.card) for inst in in_hand)


def _ottoman_can_intercept(db: Session, game: models.CastleGame) -> bool:
    """Grand Vizier intercept eligibility.

    Truth table for VQ-001:
      - in_hand → intercept (real choice).
      - not in hand, but the most recent action that moved it was a secret
        discard → intercept anyway with the Confirm-only modal, so other
        players can't tell that Ottoman no longer has the card.
      - not in hand and the most recent action was public (play_event,
        discard_from_hand, grand_vizier_used, admin move, etc.) AND VQ-001
        was not subsequently retrieved publicly → no intercept.
    """
    from sqlalchemy.orm import joinedload
    ottoman = _ottoman_player(db, game)
    if ottoman is None:
        return False

    vq001 = (
        db.query(models.CastleGameCardInstance)
        .options(joinedload(models.CastleGameCardInstance.card))
        .join(models.CastleCard, models.CastleGameCardInstance.card_id == models.CastleCard.id)
        .filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleCard.card_natural_id == "VQ-001",
        )
        .first()
    )
    if vq001 is None:
        return False

    if vq001.state == "in_hand" and vq001.held_by_player_id == ottoman.id:
        return True

    # VQ-001 isn't currently in the Ottoman's hand. Check whether the public
    # record shows that — if the most recent action referencing the card was
    # a SECRET discard, no one else knows it's gone, and we still need to
    # ask (with the Confirm-only modal) so other players don't infer that
    # Grand Vizier is unavailable.
    last_log = (
        db.query(models.CastleActionLog)
        .filter(models.CastleActionLog.game_id == game.id,
                models.CastleActionLog.card_instance_id == vq001.id)
        .order_by(models.CastleActionLog.created_at.desc())
        .first()
    )
    if last_log is None:
        return False  # no history but not in hand — shouldn't happen, but bail out safely
    if last_log.action_type == "secret_discard_hc":
        return _ottoman_has_any_hc(db, game, ottoman)
    return False


TM_WITCHCRAFT_CARD = "TM-062"


# ── Multi-container stored loot ──────────────────────────────────────────────
# Maximum number of independent loot boxes per faction per game type.
# 0 means the faction has no loot at all.
LOOT_CONTAINERS_PER_FACTION = {
    "vq": {
        "ottoman":    1,
        "spain":      0,
        "england":    3,
        "france":     3,
        "hre":        1,
        "protestant": 2,
    },
    "tm": {
        "muslim":   3,
        "portugal": 2,
        "spain":    2,
        "france":   2,
    },
}


def _max_loot_containers(game: models.CastleGame, faction: Optional[str]) -> int:
    """Return the maximum number of loot boxes a faction has in this game type.
    0 means the faction can't hold loot at all."""
    if not faction:
        return 0
    table = LOOT_CONTAINERS_PER_FACTION.get(game.game_type_code) or {}
    return int(table.get(faction, 0))


def _validate_loot_container(
    game: models.CastleGame, faction: Optional[str], container: Optional[int]
) -> int:
    """Coerce + validate the requested loot container index. Returns the
    integer to store. Raises ValueError if the faction has no loot or the
    requested index is out of range. Treats None as container 1 (backward
    compatibility with the single-container UI)."""
    n = _max_loot_containers(game, faction)
    if n == 0:
        raise ValueError(f"{faction} has no loot in this game type")
    if container is None:
        container = 1
    container = int(container)
    if container < 1 or container > n:
        raise ValueError(
            f"Loot container must be between 1 and {n} for {faction} "
            f"({game.game_type_code.upper()})"
        )
    return container


# ── VQ Sea Captains (loot container names) ───────────────────────────────────
# Each VQ loot container is identified by the Sea Captain in charge of it.
# The list per faction is ordered by the official sea-captain table (entry
# turn, then printing order). Captains only become selectable from their
# entry turn onward; before that they don't appear in the dropdown and
# aren't used as defaults — slots that have no captain yet stay as
# numeric placeholders.
VQ_SEA_CAPTAINS_BY_FACTION = {
    "ottoman":    [("Murat Reis", 1)],
    "england":    [("Hawkins", 1), ("Drake", 3), ("Frobisher", 4), ("Raleigh", 5), ("Cavendish", 5)],
    "france":     [("le Testu", 1), ("Villegaignon", 1), ("de Sores", 1), ("le Clerc", 1)],
    "hre":        [("Henszlein", 1)],
    "protestant": [("Laudonniere", 1), ("de Sores", 1), ("le Clerc", 1), ("van Noort", 5)],
}


def _vq_captain_catalog(faction: str) -> List[dict]:
    return [{"name": n, "turn": t} for n, t in VQ_SEA_CAPTAINS_BY_FACTION.get(faction, [])]


def _vq_available_captains(faction: str, current_turn: int) -> List[str]:
    return [n for n, t in VQ_SEA_CAPTAINS_BY_FACTION.get(faction, []) if t <= current_turn]


def _vq_default_loot_container_names(
    faction: str, n: int, current_turn: int
) -> List[Optional[str]]:
    """Pick the first N captains currently available; pad with None for any
    slot whose captain has not yet entered play."""
    avail = _vq_available_captains(faction, current_turn)
    return [(avail[i] if i < len(avail) else None) for i in range(n)]


def _normalize_loot_names(raw, n: int) -> Optional[List[Optional[str]]]:
    """Coerce a stored list into a length-N list of strings or None entries,
    or return None if the data is malformed."""
    if not isinstance(raw, list) or len(raw) != n:
        return None
    out: List[Optional[str]] = []
    for v in raw:
        if isinstance(v, str) and v.strip():
            out.append(v.strip())
        else:
            out.append(None)
    return out


def _get_loot_container_names(
    game: models.CastleGame, player: models.CastleGamePlayer
) -> List[Optional[str]]:
    """Return the captain name list for this player's loot containers, in
    container order (#1, #2, …). Each entry is either the captain name or
    None when no captain has been assigned yet. Only VQ uses captain names;
    other game types return an empty list."""
    if game.game_type_code != "vq" or not player.faction:
        return []
    n = _max_loot_containers(game, player.faction)
    if n == 0:
        return []
    current_turn = game.current_turn or 1
    stored = _normalize_loot_names((player.extra_state or {}).get("loot_container_names"), n)
    if stored is not None:
        return stored
    return _vq_default_loot_container_names(player.faction, n, current_turn)


def set_loot_container_names(
    db: Session,
    game: models.CastleGame,
    player: models.CastleGamePlayer,
    names: list,
) -> List[Optional[str]]:
    """Persist custom captain names for the player's loot containers.

    Each entry may be a captain name (must already be available at the
    current turn for that faction) or None/empty (slot stays as a numeric
    placeholder). Non-empty entries must all be distinct."""
    if game.game_type_code != "vq":
        raise ValueError("Captain-name loot containers are only used in VQ games")
    n = _max_loot_containers(game, player.faction)
    if n == 0:
        raise ValueError(f"{player.faction} has no loot in this game type")
    if not isinstance(names, list) or len(names) != n:
        raise ValueError(f"Expected exactly {n} captain entry/entries for {player.faction}")
    cleaned: List[Optional[str]] = []
    for v in names:
        if v is None or (isinstance(v, str) and not v.strip()):
            cleaned.append(None)
        else:
            cleaned.append(str(v).strip())
    current_turn = game.current_turn or 1
    avail = set(_vq_available_captains(player.faction, current_turn))
    bad = [s for s in cleaned if s is not None and s not in avail]
    if bad:
        raise ValueError(
            f"Not currently available for {player.faction} this turn: {', '.join(bad)}"
        )
    non_null = [s for s in cleaned if s is not None]
    if len(set(non_null)) != len(non_null):
        raise ValueError("A captain can only command one of your loot boxes")
    state = dict(player.extra_state or {})
    state["loot_container_names"] = cleaned
    player.extra_state = state
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(player, "extra_state")
    db.flush()
    return cleaned


def _tm062_anywhere_in_hand(db: Session, game: models.CastleGame) -> bool:
    """True if TM-062 is currently in someone's hand. NOTE: no longer the
    gate for the Witchcraft intercept — see _tm062_intercept_possible
    below for why. Kept for callers that need the strict test."""
    return db.query(models.CastleGameCardInstance).join(
        models.CastleCard,
        models.CastleGameCardInstance.card_id == models.CastleCard.id,
    ).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleGameCardInstance.state == "in_hand",
        models.CastleCard.card_natural_id == TM_WITCHCRAFT_CARD,
    ).first() is not None


def _tm062_intercept_possible(db: Session, game: models.CastleGame) -> bool:
    """Return True unless TM-062 is publicly known to be out of play.

    Using ``_tm062_anywhere_in_hand`` as the intercept gate leaked info:
    when TM-062 sat in the deck (not yet drawn) the intercept was
    skipped, so the absence of the modal and the missing
    'witchcraft_pending' journal entry told every player 'nobody has it
    → it must still be in the deck'. That defeats the bluff the card is
    designed around.

    Fix: only short-circuit when the card is in a state everyone can
    already see for themselves — the regular discard pile, the removed
    pile, or the HC-discard pile. When TM-062 is in the deck OR in
    someone's hand (both hidden states) we fire the intercept anyway;
    hands with no Witchcraft just confirm 'no' and the effect resolves,
    but no observer can tell which case it was."""
    inst = db.query(models.CastleGameCardInstance).join(
        models.CastleCard,
        models.CastleGameCardInstance.card_id == models.CastleCard.id,
    ).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleCard.card_natural_id == TM_WITCHCRAFT_CARD,
    ).first()
    if inst is None:
        # TM-062 not minted in this game yet (its available_from_turn is
        # public), so 'not yet available' is public info too.
        return False
    return inst.state not in ("discarded", "removed", "hc_discarded")


def _tm062_held_by_faction(db: Session, game: models.CastleGame, faction: str) -> bool:
    """True if the player of `faction` currently holds TM-062 in hand."""
    player = next(
        (p for p in game.players if p.faction == faction and p.status == "confirmed"),
        None,
    )
    if not player:
        return False
    return db.query(models.CastleGameCardInstance).join(
        models.CastleCard,
        models.CastleGameCardInstance.card_id == models.CastleCard.id,
    ).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleGameCardInstance.state == "in_hand",
        models.CastleGameCardInstance.held_by_player_id == player.id,
        models.CastleCard.card_natural_id == TM_WITCHCRAFT_CARD,
    ).first() is not None


def _set_pending_witchcraft(
    db: Session,
    game: models.CastleGame,
    turn: int,
    user_id: Optional[int],
    user_name: str,
    *,
    card_natural_id: str,
    card_instance_id: int,
    triggering_player: models.CastleGamePlayer,
    deferred: dict,
) -> None:
    """Pause an event waiting for non-triggering TM players to decide whether
    to play TM-062 Witchcraft. Any non-triggering player can cancel; the rest
    confirm 'no' to hide their hand. `deferred` carries the info needed to
    fire the event when nobody cancels (kind, target/ruler/pope keys)."""
    gv = dict(game.game_variables or {})
    gv["pending_witchcraft"] = {
        "card_natural_id": card_natural_id,
        "card_instance_id": card_instance_id,
        "player_id": triggering_player.id,
        "player_faction": triggering_player.faction,
        "no_responses": [],
        "deferred": deferred,
    }
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "witchcraft_pending", {
        "faction": triggering_player.faction,
        "card_natural_id": card_natural_id,
    }, card_instance_id=card_instance_id)


# ── TM response cards (for now only TM-062 Witchcraft) ──────────────────────
# A holder configures the card in private: (A) never pause, or (B) pause for
# some automated events, played by any player or by one in particular. The
# game pauses only when the holder asked for it; everyone else sees an
# anonymous "paused for a possible response card".
# Events CASTLE resolves by itself when played in the Action Phase, which a
# response card can be set to pause for (Witchcraft cancels any card played by
# another player in the Action Phase, Mandatory Events included).
TM_RESPONSE_EVENTS = (
    "TM-090",                                   # Ruler Falls Ill (own endpoint)
    "TM-075",                                   # Experienced Pilot
    "TM-015", "TM-027", "TM-032", "TM-039", "TM-041",       # new Popes
    "TM-018", "TM-020", "TM-025", "TM-026", "TM-035", "TM-037", "TM-038", "TM-040",  # new rulers
    "TM-022", "TM-106", "TM-118",               # Muley Hacén, Alcaçovas, Barcelona
    "TM-031",                                   # Treaty of Tordesillas
    # the events of games/tm/events.py (batch 1)
    "TM-014", "TM-016", "TM-017", "TM-024", "TM-070", "TM-077", "TM-085", "TM-086", "TM-088", "TM-091",
    "TM-102", "TM-105", "TM-117",
    # batch 2
    "TM-073", "TM-078", "TM-082", "TM-089", "TM-109", "TM-122", "TM-124", "TM-128",
    # batch 3
    "TM-036", "TM-081", "TM-083", "TM-099", "TM-107", "TM-108", "TM-110", "TM-112", "TM-116", "TM-123", "TM-127",
    # batch 4
    "TM-019", "TM-023", "TM-066", "TM-103", "TM-104", "TM-111", "TM-120",
    # batch 5: the Home cards
    "TM-001", "TM-002", "TM-003", "TM-004", "TM-005", "TM-007", "TM-008", "TM-009", "TM-010", "TM-011", "TM-012", "TM-130",
    # batch 6
    "TM-034", "TM-069", "TM-076", "TM-094", "TM-125",
    # batch 7
    "TM-006", "TM-021", "TM-029", "TM-087", "TM-092", "TM-096", "TM-097", "TM-100", "TM-101", "TM-113",
    # batch 8
    "TM-093", "TM-098", "TM-115", "TM-119",
    # batch 9
    "TM-028", "TM-030", "TM-067", "TM-072", "TM-084", "TM-114", "TM-121", "TM-126",
    # batch 10 (Treachery! goes through the immediate assault, with its own pause)
    "TM-058", "TM-060", "TM-095",
    # batch 11 (Algiers in the Action Phase; the Winter has its own step)
    "TM-013", "TM-033", "TM-049",
    # batch 12
    "TM-068", "TM-071", "TM-079", "TM-080", "TM-129",
    # the Response cards played in a window of a move or a battle, or as an immediate assault
    # (tm_hold_window_card); a Combat card has a cancel window of its own
    "TM-047", "TM-048", "TM-050", "TM-051", "TM-052", "TM-054", "TM-055", "TM-056", "TM-057", "TM-059",
    # Response cards played outside a battle; Espionage in the Action Phase
    "TM-053", "TM-061", "TM-074",
)
TM_RESPONSE_CP = "CP"                 # the setting for any card played for its CP (TM-062)
_TM_RESP_KEY = "tm_resp_cfg"          # private: scrubbed from every API response


def _tm062_inst(db: Session, game: models.CastleGame):
    return db.query(models.CastleGameCardInstance).join(
        models.CastleCard, models.CastleGameCardInstance.card_id == models.CastleCard.id,
    ).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleCard.card_natural_id == TM_WITCHCRAFT_CARD,
    ).first()


def tm_response_targets(db: Session, game: models.CastleGame) -> list:
    """The events a response card can be set to pause for: the automated,
    non-mandatory ones that are not in the removed pile."""
    rows = db.query(models.CastleGameCardInstance).join(
        models.CastleCard, models.CastleGameCardInstance.card_id == models.CastleCard.id,
    ).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleCard.card_natural_id.in_(TM_RESPONSE_EVENTS),
    ).all()
    out = [{"id": TM_RESPONSE_CP, "name": "any card played for its CP"}]
    for nid in TM_RESPONSE_EVENTS:
        insts = [r for r in rows if r.card.card_natural_id == nid]
        if not insts or all(r.state == "removed" for r in insts):
            continue
        out.append({"id": nid, "name": insts[0].card.name})
    return out


def _tm_resp_stamp(inst) -> str:
    return f"{inst.id}:{inst.drawn_at.isoformat() if inst.drawn_at else ''}"


def _tm_resp_cfg_of(db: Session, game: models.CastleGame, faction: str):
    """(holds, cfg) for a faction. A config is valid only for the copy of the
    card it was made for: once the card leaves that hand it is forgotten."""
    inst = _tm062_inst(db, game)
    pl = _tm_res_player(game, faction)
    holds = bool(inst and pl and inst.state == "in_hand" and inst.held_by_player_id == pl.id)
    cfg = ((game.game_variables or {}).get(_TM_RESP_KEY) or {}).get(faction)
    if not holds or not cfg or cfg.get("stamp") != _tm_resp_stamp(inst):
        cfg = None
    return holds, inst, cfg


def tm_response_config(db: Session, game: models.CastleGame, player: models.CastleGamePlayer) -> dict:
    holds, inst, cfg = _tm_resp_cfg_of(db, game, player.faction)
    gv = game.game_variables or {}
    store = gv.get(_TM_RESP_KEY) or {}
    if player.faction in store and not cfg:
        # stale: the card left this hand since it was configured
        from .commands import reread_for_write
        if reread_for_write(db):
            return tm_response_config(db, game, player)
        gv = dict(gv)
        st = dict(store)
        st.pop(player.faction, None)
        gv[_TM_RESP_KEY] = st
        _tm_save_gv(db, game, gv)
    pend = gv.get("pending_witchcraft") or {}
    return {
        "holds": holds,
        "card": {"id": TM_WITCHCRAFT_CARD, "name": inst.card.name if inst else "Witchcraft"} if holds else None,
        "configured": bool(cfg),
        "mode": (cfg or {}).get("mode", "none"),
        "targets": (cfg or {}).get("targets", {}),
        "options": tm_response_targets(db, game) if holds else [],
        "opponents": [p.faction for p in game.players
                      if p.status == "confirmed" and p.faction in _TM_PLAYERS and p.faction != player.faction],
        "pending_mine": bool(pend.get("mode") == "config" and pend.get("waiting") == player.faction),
    }


def tm_response_config_set(db: Session, game: models.CastleGame, player: models.CastleGamePlayer,
                           mode: str, targets: dict) -> dict:
    holds, inst, _cfg = _tm_resp_cfg_of(db, game, player.faction)
    if not holds:
        raise ValueError("You do not hold a response card")
    if mode not in ("none", "pause"):
        raise ValueError("mode must be 'none' or 'pause'")
    valid = {t["id"] for t in tm_response_targets(db, game)}
    others = {p.faction for p in game.players if p.status == "confirmed" and p.faction in _TM_PLAYERS} - {player.faction}
    clean = {}
    for nid, who in (targets or {}).items():
        if nid not in valid:
            raise ValueError(f"{nid} cannot be answered by a response card")
        if who != "any" and who not in others:
            raise ValueError(f"Unknown player: {who}")
        clean[nid] = who
    if mode == "pause" and not clean:
        raise ValueError("Pick at least one card to pause for")
    gv = dict(game.game_variables or {})
    st = dict(gv.get(_TM_RESP_KEY) or {})
    st[player.faction] = {"stamp": _tm_resp_stamp(inst), "mode": mode, "targets": clean if mode == "pause" else {}}
    gv[_TM_RESP_KEY] = st
    _tm_save_gv(db, game, gv)
    return tm_response_config(db, game, player)


def _tm_response_waiting(db: Session, game: models.CastleGame, card_natural_id: str, trigger_faction: str):
    for f in _TM_PLAYERS:
        if f == trigger_faction:
            continue
        holds, _inst, cfg = _tm_resp_cfg_of(db, game, f)
        if not (holds and cfg and cfg.get("mode") == "pause"):
            continue
        who = (cfg.get("targets") or {}).get(card_natural_id)
        if who == "any" or who == trigger_faction:
            return f
    return None


def tm_hold_play_for_response(
    db: Session, game: models.CastleGame, player: models.CastleGamePlayer,
    inst: models.CastleGameCardInstance, play_type: str, notes: str,
    pip_target: Optional[str], user_id: Optional[int], user_name: str, tm_as: Optional[str] = None,
) -> bool:
    """Action Phase, card played as an event that CASTLE resolves by itself:
    if a response-card holder asked to pause for it, hold the whole play and
    ask him (returns True). The card stays in hand until it is decided."""
    nid = inst.card.card_natural_id if inst.card else None
    # TM-062: "a card played by another player during the Action Phase"
    if game.game_type_code != "tm" or not _tm_in_action_phase(db, game) \
            or (inst.card and _tm_headline_retrieved(game, player, inst.card)):      # in the Headlines, as the headline itself
        return False
    if play_type == "event" and nid in TM_RESPONSE_EVENTS and nid != "TM-090":
        key = nid
    elif (play_type == "ops" and (inst.card.deck_type or "main") == "main" and (inst.deck_type or "main") == "main"
          ):
        key = TM_RESPONSE_CP          # TM-062 cancels a card played for its CP too
    else:
        return False
    if _tm_card_problem(db, game, inst, play_type) or _cards.play_type_problem(
            play_type, name=inst.card.name, mandatory=_is_mandatory(inst.card), forced_dual=False,
            aligned_faction=None, card_type=inst.card.card_type):
        return False                       # it cannot be played so: play_card says why, and nobody is asked
    waiting = _tm_response_waiting(db, game, key, player.faction)
    if not waiting:
        return False
    turn = game.current_turn or 1
    gv = dict(game.game_variables or {})
    gv["pending_witchcraft"] = {
        "mode": "config", "card_natural_id": nid, "card_name": inst.card.name, "card_instance_id": inst.id,
        "player_id": player.id, "player_faction": player.faction, "waiting": waiting,
        "deferred": {"kind": "replay_play", "instance_id": inst.id, "player_id": player.id,
                     "play_type": play_type, "notes": notes, "pip_target": pip_target, **({"tm_as": tm_as} if tm_as else {})},
    }
    _tm_save_gv(db, game, gv)
    _log(db, game.id, turn, user_id, user_name, "tm_response_pause", {
        "faction": player.faction, "card_natural_id": nid, "card_name": inst.card.name,
    }, card_instance_id=inst.id)
    return True


def _tm_cancel_waiting(db: Session, game: models.CastleGame, by: str) -> Optional[str]:
    """Who, holding Witchcraft, is asked against a Combat card played outside a battle's own window
    (Arquebusiers in the Ottoman-Venetian War, 20.9): the setting of the battles' cancel group."""
    from .games.tm import windows as _W
    from .games.tm.engagement_db import DbPort as _DbPort
    port = _DbPort(db, game, None, "CASTLE")
    gv, turn = game.game_variables or {}, game.current_turn or 1
    st = {"step": "a_cancel", "to": "ottoman_venetian_war", "picks": [], "turn": turn, "mover": by}
    return next((f for f in _TM_PLAYERS if f != by and port.holds(f, TM_WITCHCRAFT_CARD)
                 and _W.wants(gv, st, f, port.holds)), None)


def tm_hold_window_card(db: Session, game: models.CastleGame, faction: str, inst: models.CastleGameCardInstance,
                        play: dict, user_id: Optional[int], user_name: str) -> bool:
    """TM-062 cancels "a card played by another player ... of any type (including ... Response
    cards ...)": one played in a window of the panel, or an immediate assault, waits too for a
    holder who asked to pause for it. play: what to do if nobody cancels it (tm_play_window_card);
    until then the card stays in the hand and the window as it is. True when it is held."""
    nid = inst.card.card_natural_id
    if (nid not in TM_RESPONSE_EVENTS and play.get("call") != "event") or not _tm_in_action_phase(db, game):
        return False
    # Arquebusiers in the Ottoman-Venetian War: as in the battle windows, the setting of their cancel group
    waiting = _tm_response_waiting(db, game, nid, faction) if nid in TM_RESPONSE_EVENTS else _tm_cancel_waiting(db, game, faction)
    pl = _tm_res_player(game, faction)
    if not waiting or pl is None:
        return False
    gv = dict(game.game_variables or {})
    gv["pending_witchcraft"] = {
        "mode": "config", "card_natural_id": nid, "card_name": inst.card.name, "card_instance_id": inst.id,
        "player_id": pl.id, "player_faction": faction, "waiting": waiting,
        # Treachery! alone is the event of its player's impulse; the others are out of turn
        "deferred": dict(play, kind="window_card", instance_id=inst.id, player_id=pl.id,
                         play_type="event" if nid == "TM-095" or play.get("tm_as") == "impulse" else "response"),
    }
    _tm_save_gv(db, game, gv)
    _log(db, game.id, game.current_turn or 1, user_id, user_name, "tm_response_pause", {
        "faction": faction, "card_natural_id": nid, "card_name": inst.card.name}, card_instance_id=inst.id)
    return True


def tm_play_window_card(db: Session, game: models.CastleGame, play: dict, user_id: Optional[int], user_name: str,
                        may_pause: bool = True) -> dict:
    """An answer to the panel's sequence ("engagement") or an immediate assault ("assault"), with
    whatever card it plays: at once, or, may_pause, held for Witchcraft (engagement_db.Paused)."""
    pl = _tm_res_player(game, play.get("by") or play.get("player") or "")
    held = _tm_cards_in_hand(db, game, pl)
    out = _tm_play_window_card(db, game, play, user_id, user_name, may_pause)
    if held and not _tm_cards_in_hand(db, game, pl):
        _tm_pass_after_window(db, game, pl, user_id, user_name)
    return out


def _tm_cards_in_hand(db: Session, game: models.CastleGame, pl: Optional[models.CastleGamePlayer]) -> int:
    return db.query(models.CastleGameCardInstance).filter_by(game_id=game.id, state="in_hand", held_by_player_id=pl.id).count() if pl else 0


def _tm_pass_after_window(db: Session, game: models.CastleGame, pl: models.CastleGamePlayer, user_id: Optional[int], user_name: str) -> None:
    """11.0: "A power must pass if it has no cards left in its hand", the last one played in a window too.
    The Winter waits for the combat under way (_tm_winter_start)."""
    _auto_pass_if_hand_empty(db, game, pl, game.current_turn or 1, user_id, user_name)


def _tm_play_window_card(db: Session, game: models.CastleGame, play: dict, user_id: Optional[int], user_name: str,
                         may_pause: bool) -> dict:
    from .games.tm import engagement as _eng, assault as _AS
    from .games.tm.engagement_db import DbPort as _EP
    if play["call"] == "event":                   # a card played in an answer of the events' panel
        from .games.tm import events as _tev
        from .games.tm.events_db import EventPort as _EvPort
        port = _EvPort(db, game, user_id, user_name)
        port.pause_as = play if may_pause else None
        return _tev.answer(port, play["by"], play.get("answers") or {}, moderator=True)
    port = _EP(db, game, user_id, user_name)
    port.pause_as = play if may_pause else None
    if play["call"] == "engagement":
        return tm_sequence_over(db, game, _eng.answer(port, play["player"], play["action"], play.get("data") or {},
                                                      by_moderator=bool(play.get("mod"))), user_id, user_name)
    st = _AS.start(port, play["space"], play.get("picks") or [], play["player"], card=play["card"], enforce=bool(play.get("enforce")))
    if play["card"] == "TM-095" or play.get("tm_as"):
        # Treachery! is an event played in its player's impulse; a response card is one of an impulse only when
        # the player in turn played it before his own (tm_as)
        pl = _tm_res_player(game, play["player"])
        card = db.query(models.CastleCard).filter_by(game_type_code="tm", card_natural_id=play["card"]).first()
        if pl is not None and card is not None:
            tm_impulse_note(db, game, pl, "event", user_id, user_name, card=card, cp=0, how=play.get("tm_as"))
    return st


def tm_sequence_over(db: Session, game: models.CastleGame, st: dict, user_id: Optional[int], user_name: str) -> dict:
    """What a card window interrupted outside the panel's own sequences goes on, once it is over: a Nao's
    move (16.1 step 3), a round of the Ottoman-Venetian War (20.9). Returns the sequence as it stands then."""
    if (st or {}).get("step") != "done" or st.get("kind") not in ("nao_voyage", "ov_war"):
        return st
    if st["kind"] == "nao_voyage":
        from .routers.gameplay import tm_nao_sail
        tm_nao_sail(db, game, st, user_id, user_name)
    else:
        from .games.tm import events as _tev, ov_war as _OV
        from .games.tm.events_db import EventPort as _EvPort
        port = _EvPort(db, game, user_id, user_name)
        form = _OV.after_admiralty(port, st)
        if form:
            _tev.ask_later(port, "TM-129", "Ottoman-Venetian War", st["mover"], form)
    return (game.game_variables or {}).get("tm_engagement") or st


def tm_open_response_window(
    db: Session, game: models.CastleGame, turn: int,
    user_id: Optional[int], user_name: str, *,
    card_natural_id: str, card_instance_id: int,
    triggering_player: models.CastleGamePlayer, deferred: dict,
) -> bool:
    """An automated event is about to resolve. Pause only if the holder of a
    response card set it to pause for this card (and this player); otherwise
    resolve it at once. Returns True when the game is paused."""
    waiting = _tm_response_waiting(db, game, card_natural_id, triggering_player.faction)
    if not waiting:
        _fire_witchcraft_deferred(db, game, turn, user_id, user_name, deferred)
        return False
    gv = dict(game.game_variables or {})
    gv["pending_witchcraft"] = {
        "mode": "config",
        "card_natural_id": card_natural_id,
        "card_name": "Ruler Falls Ill" if card_natural_id == "TM-090" else card_natural_id,
        "card_instance_id": card_instance_id,
        "player_id": triggering_player.id,
        "player_faction": triggering_player.faction,
        "waiting": waiting,          # scrubbed from API responses
        "deferred": deferred,
    }
    _tm_save_gv(db, game, gv)
    _log(db, game.id, turn, user_id, user_name, "tm_response_pause", {
        "faction": triggering_player.faction, "card_natural_id": card_natural_id,
    }, card_instance_id=card_instance_id)
    return True


def tm_card_cancelled(db: Session, game: models.CastleGame, inst: models.CastleGameCardInstance) -> None:
    """A card cancelled before it resolved (Witchcraft, Power of the Crown):
    to the discard pile; a Home card keeps its owner there (it goes back to him)."""
    home = _is_home(inst.card)
    inst.state = "discarded"
    if not _cards.keeps_holder("discarded", home):
        inst.held_by_player_id = None
    inst.played_at = datetime.now(timezone.utc)
    db.flush()


def tm_play_response(db: Session, game: models.CastleGame, player: models.CastleGamePlayer,
                     inst: models.CastleGameCardInstance, against: str, user_id: Optional[int], user_name: str) -> None:
    """A card played as a response outside the combat windows (Power of the Crown
    against Tanto Monta's retrieval): out of turn, no impulse; a Home card counts
    among the two a turn."""
    tm_card_cancelled(db, game, inst)
    turn = _current_turn(db, game.id)
    _log(db, game.id, turn, user_id, user_name, "tm_response_played", {
        "faction": player.faction, "card_natural_id": inst.card.card_natural_id, "card_name": inst.card.name,
        "against": against}, card_instance_id=inst.id)
    if _is_home(inst.card):
        _tm_note_hc_play(db, game, player.faction, turn, user_id, user_name, inst.card)


def tm_witchcraft_cancelled_impulse(db: Session, game: models.CastleGame, deferred: dict,
                                    user_id: Optional[int], user_name: str) -> Optional[str]:
    """TM-062: "If the cancelled card was played as the event or CP for player's
    impulse, they cannot replace it with a new selection. Instead that player
    receives just 2CP of actions and is not able to extend the impulse."
    The held play's card is discarded (a Home card counts among the two a turn)
    and the impulse noted with 2 CP and no extension. Returns its player."""
    from .games.tm import impulses as _imp
    if (deferred or {}).get("kind") == "tm090_ruler_falls_ill":        # its impulse was noted before the pause
        gv = dict(game.game_variables or {})
        gv["tm_impulse"], who = _imp.cancelled(gv.get("tm_impulse"), _current_turn(db, game.id))
        _tm_save_gv(db, game, gv)
        return who
    if (deferred or {}).get("kind") not in ("replay_play", "window_card"):
        return None
    inst = db.query(models.CastleGameCardInstance).filter(
        models.CastleGameCardInstance.id == deferred.get("instance_id")).first()
    pl = db.query(models.CastleGamePlayer).filter(models.CastleGamePlayer.id == deferred.get("player_id")).first()
    if not inst or not pl:
        return None
    card = inst.card
    tm_card_cancelled(db, game, inst)
    turn = _current_turn(db, game.id)
    if _is_home(card):
        _tm_note_hc_play(db, game, pl.faction, turn, user_id, user_name, card)
    st = (game.game_variables or {}).get("tm_impulse") or {}
    st = st if st.get("turn") == turn else _imp.fresh(
        turn, {p.faction for p in game.players if p.status == "confirmed" and p.passed_current_turn})
    kind = deferred.get("play_type") or "event"
    # a Response or Combat card played for its CP, or as the event of his own impulse, was his impulse
    if not _tm_in_action_phase(db, game) or kind == "response" or (
            kind == "event" and _imp.out_of_turn_card(card.card_natural_id, card.card_type)
            and (card.card_natural_id in ("TM-058", "TM-060") or _imp.is_response(st, turn, pl.faction, kind, deferred.get("tm_as")))):
        if deferred.get("tm_as") == _imp.AS_RESPONSE and _tm_in_action_phase(db, game):
            tm_impulse_note(db, game, pl, "event", user_id, user_name, card=card, how=_imp.AS_RESPONSE)      # he still plays a card (owes_card)
        if not _tm_cards_in_hand(db, game, pl):
            _tm_pass_after_window(db, game, pl, user_id, user_name)
        return pl.faction
    tm_impulse_note(db, game, pl, "ops", user_id, user_name, card=card, cp=_imp.WITCHCRAFT_CP, cancelled=True)
    return pl.faction


def _fire_witchcraft_deferred(
    db: Session,
    game: models.CastleGame,
    turn: int,
    user_id: Optional[int],
    user_name: str,
    deferred: dict,
) -> None:
    """When every non-triggering player declines TM-062, resolve the held
    effect according to its kind."""
    kind = (deferred or {}).get("kind")
    if (game.game_variables or {}).get("pending_witchcraft"):      # answered: what follows may ask something else
        _tm_save_gv(db, game, {k: v for k, v in game.game_variables.items() if k != "pending_witchcraft"})
    if kind in ("replay_play", "window_card"):
        # what was held is done now; no longer possible (the game was corrected meanwhile), the card
        # stays in the hand and the journal says why: it must not leave the table waiting
        from .games.tm import engagement as _eng, events as _tev
        sp = db.begin_nested()
        try:
            _tm_fire_held_play(db, game, user_id, user_name, deferred)
            sp.commit()
        except (ValueError, _eng.Refused, _tev.Refused) as exc:
            sp.rollback()
            inst = db.query(models.CastleGameCardInstance).filter_by(id=deferred.get("instance_id")).first()
            _log(db, game.id, turn, user_id, user_name, "tm_held_card_void", {
                "card_name": inst.card.name if inst else deferred.get("card"), "why": str(exc)})
        return
    if kind == "ruler_succession":
        _apply_ruler_succession(
            db, game, turn, user_id, user_name,
            faction=deferred["faction"],
            new_ruler=deferred["new_ruler"],
            reason="mandatory_card",
            source_card=deferred.get("source_card"),
        )
    elif kind == "pope_succession":
        _apply_pope_succession(
            db, game, turn, user_id, user_name,
            new_pope=deferred["new_pope"],
            source_card=deferred.get("source_card"),
        )
    elif kind == "tm090_ruler_falls_ill":
        _apply_tm090_ruler_falls_ill(
            db, game, turn, user_id, user_name,
            target_faction=deferred["target_faction"],
        )


def _tm_fire_held_play(db: Session, game: models.CastleGame, user_id: Optional[int], user_name: str, deferred: dict) -> None:
    """A card held for Witchcraft that nobody cancelled, played as it was."""
    if deferred["kind"] == "replay_play":
        # The whole play was held; nobody cancelled it: play it now.
        inst = db.query(models.CastleGameCardInstance).filter(
            models.CastleGameCardInstance.id == deferred["instance_id"]).first()
        pl = db.query(models.CastleGamePlayer).filter(
            models.CastleGamePlayer.id == deferred["player_id"]).first()
        if inst and pl and inst.state == "in_hand" and inst.held_by_player_id == pl.id:
            play_card(db, game, pl, inst, deferred.get("play_type") or "event", user_id, user_name,
                      deferred.get("notes") or "", pip_target=deferred.get("pip_target"), tm_as=deferred.get("tm_as"))
            if inst.card.card_natural_id in ("TM-058", "TM-060"):
                tm_gate_after_card(db, game)      # as the route does: the moment before the impulse is over
        return
    tm_play_window_card(db, game, deferred, user_id, user_name, may_pause=False)
    tm_open_action_moment(db, game)


def _apply_tm090_ruler_falls_ill(
    db: Session,
    game: models.CastleGame,
    turn: int,
    user_id: Optional[int],
    user_name: str,
    *,
    target_faction: str,
) -> None:
    """TM-090 Ruler Falls Ill: the target's administrative rating is 0 for the
    rest of the turn (wiped by _advance_turn), and a −1 Card marker goes on its
    player card, there until the next Card Draw Phase is over (8.3)."""
    gv = dict(game.game_variables or {})
    rm = dict(gv.get("ruler_modifiers") or {})
    fm = dict(rm.get(target_faction) or {})
    fm["ruler_falls_ill"] = True
    fm["card_marker"] = True
    rm[target_faction] = fm
    gv["ruler_modifiers"] = rm
    _tm_minus_card(gv, target_faction, "Ruler Falls Ill")
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "tm090_ruler_falls_ill", {
        "target_faction": target_faction,
    })


def _trigger_vq049_philippines(
    db: Session,
    game: models.CastleGame,
    turn: int,
    user_id: Optional[int],
    user_name: str,
) -> None:
    """When VQ-049 is played as event: +1 treasure to Spain's board AND set
    philippines_conquered=True. The flag stays true until the moderator
    explicitly turns it off."""
    spain_player = next((p for p in game.players if p.faction == "spain" and p.status == "confirmed"), None)
    if spain_player:
        try:
            add_treasure_to_board(db, game, spain_player, user_id, user_name, actor_faction="philippines")
        except ValueError:
            pass  # board full or deck empty — don't block the event
    gv = dict(game.game_variables or {})
    old = {"philippines_conquered": gv.get("philippines_conquered")}
    if gv.get("philippines_conquered") is not True:
        gv["philippines_conquered"] = True
        game.game_variables = gv
        db.flush()
        _log(db, game.id, turn, user_id, user_name, "variables_updated", {
            "game_variables": {"philippines_conquered": True},
            "old_game_variables": old,
            "reason": "vq049_played",
        })


def _tm_hand_count(db: Session, game: models.CastleGame, player: models.CastleGamePlayer) -> int:
    """The cards in the player's hand (11.0: with none, a power must pass, for good)."""
    return (db.query(models.CastleGameCardInstance)
            .filter(models.CastleGameCardInstance.game_id == game.id, models.CastleGameCardInstance.state == "in_hand",
                    models.CastleGameCardInstance.held_by_player_id == player.id,
                    ~models.CastleGameCardInstance.deck_type.in_(("naval", "caravan")))
            .count())


def _tm_hand_left(db: Session, game: models.CastleGame, player: models.CastleGamePlayer) -> int:
    """Everything in the player's hand, resources too (what _auto_pass_if_hand_empty counts)."""
    return (db.query(models.CastleGameCardInstance)
            .filter(models.CastleGameCardInstance.game_id == game.id, models.CastleGameCardInstance.state == "in_hand",
                    models.CastleGameCardInstance.held_by_player_id == player.id).count())


def _tm_phase_over_if_all_passed(db: Session, game: models.CastleGame, user_id, user_name: str) -> None:
    """11.0: once every player has passed in consecutive impulses (some for this impulse
    only, some for good), the Action Phase is over: all are passed, the Winter may start."""
    if game.game_type_code != "tm" or not _tm_in_action_phase(db, game):
        return
    from .games.tm import impulses as _imp
    turn = game.current_turn or 1
    confirmed = [p for p in game.players if p.status == "confirmed" and p.faction in _imp.ORDER]
    if not confirmed or all(p.passed_current_turn for p in confirmed) or tm_question_open(game.game_variables or {}, turn):
        return
    for_good = {p.faction for p in confirmed if p.passed_current_turn}
    if not _imp.everyone_passed((game.game_variables or {}).get("tm_impulse"), turn, [p.faction for p in confirmed], for_good):
        return
    for p in confirmed:
        p.passed_current_turn = True
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "tm_action_phase_over", {"turn": turn})


def tm_phase_settle(db: Session, game: models.CastleGame) -> bool:
    """After every write (castle/derived.py): the last pass was made while something was still asked (a last
    card played as a response); that answered, the Action Phase is over and the Winter begins."""
    if not _tm_in_action_phase(db, game) or tm_question_open(game.game_variables or {}, game.current_turn or 1):
        return False
    _tm_phase_over_if_all_passed(db, game, None, "system")
    return tm_winter_start(db, game, None, "system")


def tm_question_open(gv: dict, turn: int) -> Optional[str]:
    """Why no impulse, step or turn may close now (11.1: an action begun is "executed to completion"),
    or None: the first of the open questions (games/tm/open_questions.py)."""
    from .games.tm import open_questions as _oq
    q = _oq.first(gv, turn)
    if not q:
        return None
    return "A battle, assault or piracy is still to be resolved" if q["key"] == _oq.ENGAGEMENT else q["text"]


def tm_end_impulse(db: Session, game: models.CastleGame, player: models.CastleGamePlayer,
                   user_id: Optional[int], user_name: str) -> dict:
    """The player ends his impulse (the table's request, 14 Dec 2026): the journal, and
    so the push, says who is up next. Raises ValueError."""
    v = (game.game_variables or {}).get("tm_victory") if game.game_type_code == "tm" else None
    if v or (game.game_type_code == "tm" and game.status != "active"):
        names = {"muslim": "the Muslim player", "portugal": "Portugal", "spain": "Spain", "france": "France"}
        won = " and ".join(names.get(w, w) for w in (v or {}).get("winners") or [])
        who = f": {won} won in Turn {v.get('turn')}" if won else ""
        raise ValueError(f"The game is over{who}. There are no more impulses to end.")
    granted = _tm_granted_player(game) == player.faction          # an event's CP, in the Headlines too (10)
    if game.game_type_code != "tm" or not (granted or _tm_in_action_phase(db, game)):
        raise ValueError("There is no impulse to end now: impulses run only in the Action Phase")
    from .games.tm import impulses as _imp, events as _tev
    gv = dict(game.game_variables or {})
    turn = game.current_turn or 1
    why = tm_question_open(gv, turn)
    if why:
        raise ValueError(why)
    why = tm_moment_problem(gv, turn)
    if why:
        raise ValueError(why)
    left = _imp.cp_left(gv.get("tm_impulse"), turn, player.faction)
    st = _imp.close(gv.get("tm_impulse"), turn, player.faction)
    if granted:                              # the impulse of the player who played the event goes on
        gv["tm_impulse"] = st
        _tm_save_gv(db, game, gv)
        _log(db, game.id, turn, user_id, user_name, "tm_impulse_done", {
            "faction": player.faction, "next": (_imp.impulse_of(st, turn) or {}).get("player"), "cp_left": left, "granted": True})
        return st
    if st.get("current") == player.faction and not _tm_hand_left(db, game, player) \
            and not _imp.grants_of(st, turn, player.faction).get("draw_after"):
        # only he is left and his hand is empty (TM-080 draws him a card): he passes (below), nobody is up next
        st["current"] = _imp.next_after(player.faction, {p.faction for p in game.players if p.status == "confirmed"
                                                         and p.passed_current_turn} | {player.faction})
    gv["tm_impulse"] = st
    _tm_save_gv(db, game, gv)
    _log(db, game.id, turn, user_id, user_name, "tm_impulse_done",
         {"faction": player.faction, "next": st.get("current"), "cp_left": left})
    if player.faction == "france":
        _tm_beltranejos_support(db, game, turn, user_id, user_name)
        gv = dict(game.game_variables or {})
    if gv.get("tm_renaissance"):             # TM-080: the card after its 2 CP; France's choice after the new impulse
        from .games.tm.events_db import EventPort as _EvPort
        _tev.renaissance_draw(_EvPort(db, game, user_id, user_name))
    _auto_pass_if_hand_empty(db, game, player, turn, user_id, user_name)       # put off while his impulse lasted
    if gv.get("tm_renaissance") and (_imp.impulse_of(st, turn) or {}).get("bonus"):
        _tev.renaissance_due(_EvPort(db, game, user_id, user_name), ended=True)
    tm_open_gate(db, game)
    tm_run_pass_plans(db, game)
    return (game.game_variables or {}).get("tm_impulse") or st


def tm_spain_extend(db: Session, game: models.CastleGame, player: models.CastleGamePlayer, kind: str,
                    user_id: Optional[int], user_name: str, leader: Optional[str] = None,
                    to: Optional[str] = None) -> dict:
    """11.0, 16.3, 20.9: Spain extends its impulse without a resource, by moving a
    Castilian leader to a Canary port or by the extra Mesta roll (games/tm/extensions.py),
    and the impulse ends. Raises ValueError."""
    if game.game_type_code != "tm" or not _tm_in_action_phase(db, game):
        raise ValueError("Impulses are extended in the Action Phase (11.0)")
    from .games.tm import extensions as _ext, events as _tev
    gv = dict(game.game_variables or {})
    turn = game.current_turn or 1
    if kind not in _ext.KINDS:
        raise ValueError("Move a leader to the Canaries, or the extra Mesta roll")
    why = tm_question_open(gv, turn) or _ext.problem(gv, turn, player.faction) or tm_moment_problem(gv, turn)
    if why:
        raise ValueError(why)
    if kind == "canary_leader":
        frm = next((x["from"] for x in _ext.canary_moves(gv, turn) if x["leader"] == leader), None)
        nm = lambda sid: (_tm_board_def()["spaces"].get(sid) or {}).get("name", sid)
        rolled = []

        def die(why):
            rolled.append(rng_for(db, game).die(why=why))
            return rolled[-1]
        gv = _ext.move_leader(gv, turn, leader or "", to or "", die)
        if rolled:                                  # 13.1: he left a Plague space
            out = rolled[0] <= 2
            _log(db, game.id, turn, user_id, user_name, "tm_plague_leave", {
                "unit_dice": [], "hits": 0, "leader_dice": {leader: rolled[0]}, "leaders_out": [leader] if out else [],
                "place": nm(frm), "player": player.faction})
        rep = {"faction": player.faction, "kind": kind, "leader": leader,
               "leader_name": (_tm_board_def()["leaders"].get(leader) or {}).get("name", leader),
               "from": frm, "from_name": nm(frm), "to": to, "to_name": nm(to), **({"plague": rolled[0]} if rolled else {})}
    else:
        why = _ext.mesta_problem(gv, turn)
        if why:
            raise ValueError(why)
        from .games.tm.events_db import EventPort as _EvPort
        b = _TmBoard(game, turn)
        loc = _tm_mesta_ports(b)
        mods = [[f"LoC to {(_tm_board_def()['spaces'].get(p) or {}).get('name', p)}", 1] for p in loc["ports"]]
        trade = _tev._trade_roll(_EvPort(db, game, user_id, user_name), "spain", "mesta", mods)
        gv = dict(game.game_variables or {})      # the roll drew resources: read it again
        rep = {"faction": player.faction, "kind": kind, "militia": _ext.brittany_militia(gv), "trade": trade}
    gv = _ext.mark(gv, turn, player.faction, kind, {k: v for k, v in rep.items() if k in ("leader", "to", "militia")})
    _tm_save_gv(db, game, gv)
    _log(db, game.id, turn, user_id, user_name, "tm_impulse_extended", rep)
    tm_end_impulse(db, game, player, user_id, user_name)
    return rep


# ── a pass decided ahead (the owner's request, 14 Dec 2026) ───────────────────
# A player whose impulse it is not may decide his pass ahead: for his next impulse
# only, or for the rest of the Action Phase. CASTLE keeps it unannounced (no journal
# line) in game_variables.tm_pass_plan {faction: "once" | "good"} and makes the pass,
# with its journal line, the moment his impulse comes; until then he may cancel it.
# Passing while his own impulse is under way ends that impulse and plans the pass.

def _tm_pass_turn_free(game: models.CastleGame, gv: dict, turn: int, faction: str) -> bool:
    """Is it the player's impulse, with none under way?"""
    from .games.tm import impulses as _imp
    if tm_question_open(gv, turn):
        return False
    st = gv.get("tm_impulse") or {}
    if st.get("turn") != turn:           # nothing yet this Action Phase: the order starts
        passed = {p.faction for p in game.players if p.status == "confirmed" and p.passed_current_turn}
        return _imp.next_after(None, passed) == faction
    if tm_gate(gv, turn):
        return False                     # a moment for Strategic Foresight / Holy Inquisition first
    return not _imp.open_impulse(st, turn) and st.get("current") == faction


def tm_no_pass(db: Session, game: models.CastleGame, player: models.CastleGamePlayer) -> Optional[str]:
    """Why this player may not pass, now or ahead (11.0: a Home card, the Papal Bull or a Mandatory Event in
    his hand, or more cards than his ruler's Admin Rating), or None. The refusal of tm_pass, and what its
    button says to him alone before he tries (/tm/waiting; audit 4, CORG-1)."""
    hp = db.query(models.CastleHeadlinesPhase).filter_by(game_id=game.id, turn_number=game.current_turn or 1).first()
    if hp is not None and hp.status in ("pending", "revealed"):        # a battle of its events included (end_turn's own refusal)
        return "The Headlines phase is still in progress — you cannot pass until it has finished."
    blocking = validate_end_turn(db, game, player)
    if blocking:
        return f"Must play before passing: {', '.join(blocking)}"
    return _cards.pass_over_admin("tm", admin=_admin_limit(game, player.faction), kept=_admin_passable_count(db, game, player),
                                  court_intrigues_on_me=False, holds_card_worth_2=False)[0]


def tm_pass(db: Session, game: models.CastleGame, player: models.CastleGamePlayer, once: bool,
            user_id, user_name: str) -> dict:
    """A player's pass, the rules enforced: in the Action Phase made now in his impulse,
    planned otherwise. Raises ValueError. {"result": "passed" | "planned", "plan": ...}"""
    from .games.tm import impulses as _imp
    if game.game_type_code != "tm" or not _tm_in_action_phase(db, game):
        end_turn(db, game, player, user_id, user_name, once=once)
        return {"result": "passed"}
    why = tm_forced_espionage(db, game, player, None, "pass") or tm_owed_card_problem(db, game, player)
    if why:
        raise ValueError(why)
    turn = game.current_turn or 1
    gv = dict(game.game_variables or {})
    st = gv.get("tm_impulse") or {}
    o = _imp.open_impulse(st, turn) if st.get("turn") == turn else None
    if o and o.get("player") == player.faction:
        tm_end_impulse(db, game, player, user_id, user_name)       # the impulse he played ends
        if player.passed_current_turn:
            return {"result": "passed"}                            # his hand is empty: passed with it
        gv = dict(game.game_variables or {})
    elif _tm_pass_turn_free(game, gv, turn, player.faction):
        end_turn(db, game, player, user_id, user_name, once=once)
        return {"result": "passed"}
    # not his impulse: a pass he could not make now is refused now, not when it comes
    why = tm_no_pass(db, game, player)
    if why:
        raise ValueError(why)
    plan = dict(gv.get("tm_pass_plan") or {})
    plan[player.faction] = "once" if once else "good"
    gv["tm_pass_plan"] = plan
    _tm_save_gv(db, game, gv)
    tm_run_pass_plans(db, game)
    gv = game.game_variables or {}
    return {"result": "planned" if (gv.get("tm_pass_plan") or {}).get(player.faction) else "passed",
            "plan": "once" if once else "good"}


def tm_cancel_pass_plan(db: Session, game: models.CastleGame, faction: str) -> bool:
    gv = dict(game.game_variables or {})
    plan = dict(gv.get("tm_pass_plan") or {})
    if faction not in plan:
        return False
    plan.pop(faction)
    gv["tm_pass_plan"] = plan
    _tm_save_gv(db, game, gv)
    return True


def tm_run_pass_plans(db: Session, game: models.CastleGame) -> None:
    """Make the planned passes whose impulse has come, one after the other."""
    if game.game_type_code != "tm":
        return
    turn = game.current_turn or 1
    for _ in range(8):
        gv = dict(game.game_variables or {})
        plan = dict(gv.get("tm_pass_plan") or {})
        if not plan or not _tm_in_action_phase(db, game):
            return
        st = gv.get("tm_impulse") or {}
        from .games.tm import impulses as _imp
        cur = st.get("current") if st.get("turn") == turn else _imp.next_after(
            None, {p.faction for p in game.players if p.status == "confirmed" and p.passed_current_turn})
        if not cur or cur not in plan or not _tm_pass_turn_free(game, gv, turn, cur):
            return
        how = plan.pop(cur)
        gv["tm_pass_plan"] = plan
        _tm_save_gv(db, game, gv)
        p = next((x for x in game.players if x.faction == cur and x.status == "confirmed"), None)
        if p is None:
            return
        try:
            why = tm_owed_card_problem(db, game, p)      # a card played as a response since he decided it
            if why:
                raise ValueError(why)
            end_turn(db, game, p, p.user_id, f"{cur} (planned)", once=(how == "once"), _planned=True)
            tm_open_gate(db, game)
        except ValueError as exc:                # told to its player alone: the reason may name a card of his
            from . import tm_plans
            tm_plans.drop(db, game, cur, "pass", str(exc))
            return


# ── a moment before an impulse begins (the owner's request of 14 Dec 2026) ────
# Strategic Foresight (TM-058) and Holy Inquisition (TM-060, from Turn 2, against a
# Christian player) are played just before another player's impulse begins. When an
# impulse ends, CASTLE waits for the players who want to be asked (Response cards
# management, group impulse_start: never / only holding one / always), privately, as
# the card windows do; the next player may not begin until they let it begin.
# game_variables.tm_impulse_gate {turn, n, next, waiting} (private; tm_waiting says
# only that there is a moment, not for whom).

GATE = "tm_impulse_gate"
GATE_BEFORE = "A moment before your impulse begins: other players may still play a response card. It begins as soon as they let it"


def tm_gate(gv: dict, turn: int) -> Optional[dict]:
    """The open moment before an impulse, if it is still the current one."""
    from .games.tm import impulses as _imp
    g = (gv or {}).get(GATE)
    st = (gv or {}).get("tm_impulse") or {}
    if not isinstance(g, dict) or g.get("turn") != turn or st.get("turn") != turn:
        return None
    if g.get("kind") == "action":                # after an action, inside the impulse still under way
        e = _imp.open_impulse(st, turn)
        if g.get("n") != st.get("n") or not e or e.get("player") != g.get("next"):
            return None
        return g if g.get("waiting") else None
    if g.get("n") != st.get("n") or g.get("next") != st.get("current") or _imp.open_impulse(st, turn):
        return None
    return g if g.get("waiting") else None


MOMENT_SEEN = "tm_action_moment_seen"


def tm_open_action_moment(db: Session, game: models.CastleGame) -> None:
    """The cards played "at any moment" (Mercenary Militias, an immediate assault, Boarding
    and Capture), the owner's ruling of 14 Dec 2026: with no filter set, CASTLE pauses after
    every single action of the player whose impulse it is, for whoever asked (windows.py,
    the same groups as before an impulse; held: only when the card could be played then).
    The impulse waits (tm_moment_problem) until they let it go on. One moment per action:
    the CP spent so far and the last sequence (a battle, an assault) mark it."""
    if game.game_type_code != "tm" or not _tm_in_action_phase(db, game):
        return
    from .games.tm import impulses as _imp, windows as _W, open_questions as _oq
    from .games.tm.engagement_db import DbPort as _EP
    turn = game.current_turn or 1
    gv = dict(game.game_variables or {})
    if tm_gate(gv, turn) or _oq.first(gv, turn):
        return
    st = gv.get("tm_impulse") or {}
    e = _imp.open_impulse(st, turn)
    if not e:
        return
    key = [turn, st.get("n"), len(e.get("spent") or []), (gv.get("tm_engagement") or {}).get("id")] \
        + (["granted"] if e["kind"] == "granted" else [])
    if gv.get(MOMENT_SEEN) == key or not (e.get("spent") or gv.get("tm_engagement")):
        return
    active = e["player"]
    port = _EP(db, game, None, None)
    playable = tm_gate_playable(db, game, gv, active)

    def holds(f, c):
        return port.holds(f, c) and playable(f, c)
    others = [p.faction for p in game.players if p.status == "confirmed" and p.faction in _imp.ORDER and p.faction != active]
    waiting = [f for f in others
               if any(_W.wants(gv, {"step": step, "mover": active, "to": None, "picks": [], "turn": turn}, f, holds)
                      for step in _W.ANY_MOMENT_STEPS)]
    if not waiting:
        return                                   # nobody wants it: nothing stored, the impulse goes on
    gv[MOMENT_SEEN] = key                        # this action has had its moment
    gv[GATE] = {"turn": turn, "n": st.get("n"), "next": active, "kind": "action", "waiting": waiting}
    _tm_save_gv(db, game, gv)
    _log(db, game.id, turn, None, "CASTLE", "tm_impulse_gate", {"next": active, "after_action": True})


def tm_moment_problem(gv: dict, turn: int) -> Optional[str]:
    """Why the impulse may not go on now: a moment after an action is open."""
    g = tm_gate(gv, turn)
    if g and g.get("kind") == "action":
        return ("A moment for response cards after your last action: other players may still play one. "
                "Your impulse goes on as soon as they let it")
    return None


def tm_gate_question(gv: dict, turn: int) -> Optional[dict]:
    """The moment for response cards as the page reads it beside the open questions (schemas.tm_question):
    only the player whose impulse it is ("next") waits for it, and whom it waits for is not said."""
    g = tm_gate(gv, turn)
    return {"key": "gate", "who": [], "next": g["next"], "text": tm_moment_problem(gv, turn) or GATE_BEFORE} if g else None


def tm_gate_playable(db: Session, game: models.CastleGame, gv: dict, nxt: str):
    """Whether a card of the moment before nxt's impulse could be played now by its holder:
    Holy Inquisition against a Christian power from Turn 2; Mercenary Militias from Turn 3;
    an immediate assault while a siege allows one (assault.immediate_problem: a port for
    Sabotaged Port Entrance, laid in the besieger's current impulse for Master of Siege
    Artillery); Boarding and Capture while an opponent's ship shares a zone with yours."""
    from .games.tm import sieges as _SG, assault as _AS, events as _tev, impulses as _imp
    from .games.tm.engagement_db import impulses_of
    turn = game.current_turn or 1
    christian = nxt in ("portugal", "spain", "france")
    memo: dict = {}

    def assault_ok(card: str) -> bool:
        if card not in memo:
            ok = False
            for sid, sg in [(k, x) for k, v in _SG.sieges(gv).items() for x in _SG.parties(v)]:
                imp = impulses_of(db, game, sg.get("besieger")) if sg.get("besieger") else 0
                why = _AS.immediate_problem(gv, turn, sid, card, imp, sg.get("besieger"))
                if why is None or why.get("ok"):
                    ok = True
                    break
            memo[card] = ok
        return memo[card]

    def ok(f: str, c: str) -> bool:
        if c == "TM-058":
            return not _imp.just_had_impulse(gv.get("tm_impulse"), turn, f)
        if c == "TM-060":
            return christian and turn >= 2
        if c == "TM-061":
            return turn >= 3
        if c in ("TM-052", "TM-055"):
            return assault_ok(c)
        if c == "TM-049":
            naos, sqs = _tev.boarding_targets(gv, f)
            return bool(naos or sqs)
        return True
    return ok


def tm_open_gate(db: Session, game: models.CastleGame) -> None:
    if game.game_type_code != "tm" or not _tm_in_action_phase(db, game):
        return
    from .games.tm import impulses as _imp, windows as _W
    from .games.tm.engagement_db import DbPort as _EP
    turn = game.current_turn or 1
    gv = dict(game.game_variables or {})
    st = gv.get("tm_impulse") or {}
    if st.get("turn") != turn:                   # the first impulse of the Action Phase, nothing taken yet
        st = _imp.fresh(turn, {p.faction for p in game.players if p.status == "confirmed" and p.passed_current_turn})
        gv["tm_impulse"] = st                    # saved only if somebody wants the moment (below)
    if _imp.open_impulse(st, turn) or not st.get("current"):
        return
    nxt = st["current"]
    old = gv.get(GATE) or {}
    if old.get("turn") == turn and old.get("n") == st.get("n") and old.get("next") == nxt and old.get("kind") != "action":
        return                                   # this moment has been had
    port = _EP(db, game, None, None)
    playable = tm_gate_playable(db, game, gv, nxt)

    def holds(f, c):
        return port.holds(f, c) and playable(f, c)
    others = [p.faction for p in game.players if p.status == "confirmed" and p.faction in _imp.ORDER and p.faction != nxt]
    waiting = [f for f in others
               if any(_W.wants(gv, {"step": step, "mover": nxt, "to": None, "picks": [], "turn": turn}, f, holds)
                      for step in _W.GATE_STEPS)]
    if not waiting:
        return                                   # nobody wants to be asked: the impulse begins at once
    gv[GATE] = {"turn": turn, "n": st.get("n"), "next": nxt, "waiting": waiting}
    _tm_save_gv(db, game, gv)
    _log(db, game.id, turn, None, "CASTLE", "tm_impulse_gate", {"next": nxt})


def tm_gate_answer(db: Session, game: models.CastleGame, faction: Optional[str], moderator: bool = False) -> bool:
    """A player lets the impulse begin (moderator: for everyone). True once it may."""
    turn = game.current_turn or 1
    gv = dict(game.game_variables or {})
    g = tm_gate(gv, turn)
    if not g:
        return True
    left = [] if moderator else [f for f in g["waiting"] if f != faction]
    gv[GATE] = dict(g, waiting=left)
    _tm_save_gv(db, game, gv)
    if not left:
        tm_run_pass_plans(db, game)
        return True
    return False


def tm_gate_after_card(db: Session, game: models.CastleGame) -> None:
    """Strategic Foresight or Holy Inquisition played: the moment is over; after the
    Inquisition the next player's impulse has a moment of its own."""
    gv = dict(game.game_variables or {})
    if GATE in gv:
        g = dict(gv[GATE])
        g["waiting"] = []
        gv[GATE] = g
        _tm_save_gv(db, game, gv)
    tm_open_gate(db, game)
    tm_run_pass_plans(db, game)


def tm_play_problem(db: Session, game: models.CastleGame, player: models.CastleGamePlayer,
                    card: models.CastleCard, deck_type: Optional[str], play_type: str) -> Optional[str]:
    """Why a player may not play this card now (11.0, the owner's ruling of 14 Dec 2026):
    a card for CP or as an event only in the Action Phase and in his own impulse; a
    resource only to extend it. Response and Combat cards keep their own timing. None if he may."""
    if game.game_type_code != "tm" or play_type not in ("ops", "event"):
        return None
    from .games.tm import impulses as _imp
    if _tm_before_headlines_revealed(db, game):
        # the Diplomacy Phase and the Headline Phase until the cards are revealed: no card
        # is played but Espionage, from its own panel (10.0; the moderator, 17 Dec 2026).
        # A Response or Combat card waits for the Action Phase, or for the CP an executing
        # Headline Event awards (Response Cards, 2.x of the rules)
        if card.card_natural_id == "TM-074":
            return "Espionage is played from the Headlines panel, before the cards are revealed"
        return ("Before the Headline cards are revealed only Espionage may be played; "
                "this card waits for the Action Phase (10.0, 11.0)")
    from .games.tm import open_questions as _oq
    gv = game.game_variables or {}
    if _imp.out_of_turn_card(card.card_natural_id, card.card_type):
        if play_type == "ops" and _oq.first(gv, game.current_turn or 1):
            return _oq.problem(gv, game.current_turn or 1)
        # out of his impulse a Response or Combat card is played for its event, never for CP
        # (audit, 14 Dec 2026: the play was taken, logged as a response, and its CP lost)
        if play_type == "ops" and _tm_headline_retrieved(game, player, card):
            return _tm_headline_card_problem(game, player, card, "ops")
        if play_type == "ops" and _tm_in_action_phase(db, game):
            why = _tm_moment_taken(game, player.faction)
            if why:
                return why
            for_good = {p.faction for p in game.players if p.status == "confirmed" and p.passed_current_turn}
            why = _imp.may_play((game.game_variables or {}).get("tm_impulse"), game.current_turn or 1,
                                player.faction, for_good) or \
                _imp.new_impulse_problem((game.game_variables or {}).get("tm_impulse"), game.current_turn or 1,
                                         player.faction, card.card_natural_id)
            if why:
                return "Out of your own impulse this card is played for its event, not for CP (11.0): " + why
            return tm_forced_espionage(db, game, player, card, play_type)
        # its event out of its moment did nothing and spent the card (or, TM-058, took the CP away from
        # the impulse under way): refused, as the hand's own buttons say
        if play_type == "event":
            return tm_response_problem(db, game, player, card)
        return "Cards are played in the Action Phase (11.0); a Headline is played from the Headlines panel"
    resource = (deck_type or "") in ("naval", "caravan")
    if not resource or card.ops_value:          # 6.1, 11.1: what is asked is answered first
        why = _oq.problem(gv, game.current_turn or 1)
        if why:
            return why
    if _tm_headline_retrieved(game, player, card):
        return _tm_headline_card_problem(game, player, card, play_type)
    if not _tm_in_action_phase(db, game):
        return ("Cards are played in the Action Phase (11.0); a Headline is played from the Headlines panel"
                if not resource else "A resource extends an impulse of the Action Phase (11.0)")
    if resource and not card.ops_value:
        return None            # no CP: its own effect, not an extension (6.3; play_card)
    from .games.tm.diplomacy import alcacovas_signed
    why = _tm_moment_taken(game, player.faction, resource)
    if why:
        return why
    for_good = {p.faction for p in game.players if p.status == "confirmed" and p.passed_current_turn}
    why = _imp.may_play((game.game_variables or {}).get("tm_impulse"), game.current_turn or 1,
                        player.faction, for_good, resource=resource)
    if why is None and play_type == "ops" and card.card_natural_id == "TM-004" and alcacovas_signed(game.game_variables):
        return "After the Peace of Alcaçovas this Home card is played as an event or for the Headline, never for CP (20.4)"
    if why is None and not resource:
        why = tm_forced_espionage(db, game, player, card, play_type)
    if why is None and not resource:           # TM-005: the card just retrieved, and no other
        why = _imp.new_impulse_problem((game.game_variables or {}).get("tm_impulse"), game.current_turn or 1,
                                       player.faction, card.card_natural_id)
    if why is None and play_type == "event" and not resource and not _is_mandatory(card):
        # the event's own condition (the owner's request of 21 Dec 2026): refused before the
        # card is spent, not logged "not playable" after. A Mandatory Event is played anyway.
        cond = tm_event_problem(game, player.faction, card.card_natural_id)
        if cond:
            return f"{card.name}: its event cannot happen now ({cond}). Play it for CP"
    return why


def _tm_moment_taken(game: models.CastleGame, faction: str, resource: bool = False) -> Optional[str]:
    """Why the player's impulse may not begin or go on with a card now: a combat is being resolved, or the
    others have a moment for their response cards. None if it may."""
    from .games.tm import engagement as _eng
    gv, turn = game.game_variables or {}, game.current_turn or 1
    if _eng.state(gv):
        # 11.1: an action "is then executed to completion before any remaining CP are spent"
        return _eng.busy_text(_eng.state(gv))
    g = tm_gate(gv, turn)
    if g and g.get("next") == faction and g.get("kind") == "action":
        return tm_moment_problem(gv, turn)
    if g and g.get("next") == faction and not resource:
        return GATE_BEFORE
    return None


def _tm_headline_card_problem(game: models.CastleGame, player: models.CastleGamePlayer, card: models.CastleCard,
                              play_type: str) -> Optional[str]:
    """TM-005 as a Headline: why the card just retrieved may not be played now, in the same segment, or None."""
    from .games.tm import open_questions as _oq
    from .games.tm.diplomacy import alcacovas_signed
    gv, turn = game.game_variables or {}, game.current_turn or 1
    why = _oq.problem(gv, turn)
    if why:
        return why
    if play_type == "ops":
        return ("After the Peace of Alcaçovas this Home card is played as an event or for the Headline, never for CP (20.4)"
                if card.card_natural_id == "TM-004" and alcacovas_signed(gv) else None)
    cond = tm_event_problem(game, player.faction, card.card_natural_id, headline=True)
    return f"{card.name}: its event cannot happen now ({cond}). Play it for CP" if cond else None


def tm_forced_espionage(db: Session, game: models.CastleGame, player: models.CastleGamePlayer,
                        card: Optional[models.CastleCard], play_type: str) -> Optional[str]:
    """TM-074: the Espionage received before the Headlines "must" be played "either for CP during
    their first impulse or as a card to accompany their headline event": while it is still in the
    hand, the player's first impulse of the Action Phase is that card for CP. card None: a pass."""
    f = (game.game_variables or {}).get("tm_espionage_forced") or {}
    turn = game.current_turn or 1
    if f.get("turn") != turn or f.get("faction") != player.faction or not _tm_in_action_phase(db, game):
        return None
    from .games.tm import impulses as _imp
    if _imp.count_for((game.game_variables or {}).get("tm_impulse"), turn, player.faction):
        return None                              # the first impulse is over
    inst = db.query(models.CastleGameCardInstance).filter_by(id=f.get("instance_id"), game_id=game.id, state="in_hand",
                                                             held_by_player_id=player.id).first()
    if inst is None or (card is not None and card.id == inst.card_id and play_type == "ops"):
        return None
    return "Your first impulse is the Espionage card you received: play it for its CP (TM-074)"


def tm_as_choice(db: Session, game: models.CastleGame, player: models.CastleGamePlayer, nid: Optional[str]) -> bool:
    """Whether this Response card, played for its event now, needs its player to say how (impulses.AS_CHOICE):
    it is his turn and his impulse has not begun."""
    from .games.tm import impulses as _imp
    if (nid not in TM_HAND_MOMENT_CARDS and nid not in ("TM-052", "TM-055")) or not _tm_in_action_phase(db, game):
        return False
    passed = {p.faction for p in game.players if p.status == "confirmed" and p.passed_current_turn}
    return player.faction not in passed and _imp.before_own((game.game_variables or {}).get("tm_impulse"), game.current_turn or 1,
                                                            player.faction, passed)


def tm_as_problem(db: Session, game: models.CastleGame, player: models.CastleGamePlayer, card: models.CastleCard,
                  how: Optional[str]) -> Optional[str]:
    """Why a Response card is not played this way now by the player in turn, or None."""
    from .games.tm import impulses as _imp
    if not tm_as_choice(db, game, player, card.card_natural_id):
        return None
    if how not in (_imp.AS_IMPULSE, _imp.AS_RESPONSE):
        return _imp.AS_CHOICE
    if how == _imp.AS_RESPONSE:
        return None
    return _tm_moment_taken(game, player.faction) or tm_forced_espionage(db, game, player, card, "event")


def tm_owed_card_problem(db: Session, game: models.CastleGame, player: models.CastleGamePlayer) -> Optional[str]:
    """Why the player in turn may not pass: he played a card as a response before his impulse and has another he
    can play (the owner's ruling of 27 Dec 2026). None if he may."""
    from .games.tm import impulses as _imp
    gv, turn = game.game_variables or {}, game.current_turn or 1
    owed = _imp.owes_card(gv.get("tm_impulse"), turn, player.faction)
    if not owed:
        return None
    insts = [i for i in db.query(models.CastleGameCardInstance).filter_by(game_id=game.id, state="in_hand", held_by_player_id=player.id)
             if i.deck_type not in ("naval", "caravan")]
    # with something still asked no card can be played: he answers first, and what he may play is seen then
    if not insts or not (tm_gate(gv, turn) or tm_question_open(gv, turn) or any(None in (o["ops"], o["event"]) for o in tm_hand_options(db, game, player, insts).values())):
        return None
    return f"You played {owed} as a response before your impulse: now play another card in it. You may not pass while you have one you can play (6.1, 11.0)"


def tm_response_phase_problem(db: Session, game: models.CastleGame) -> Optional[str]:
    """6.1: a Response card is an event of the Action Phase or, "in the Headline Phase in response to CPs that
    another executing event has awarded". Why none may be played now, or None."""
    from .games.tm import impulses as _imp
    if _tm_in_action_phase(db, game):
        return None
    gv, turn = game.game_variables or {}, game.current_turn or 1
    e = _imp.spending(gv.get("tm_impulse"), turn)
    if gv.get("tm_winter_started_turn") == turn or _tm_headline_player(game) is None or not (e and e.get("cp")):
        return ("Response cards are played in the Action Phase, or in the Headline Phase in response to the CP "
                "an executing event has given (6.1)")
    return None


def tm_response_problem(db: Session, game: models.CastleGame, player: models.CastleGamePlayer,
                        card: models.CastleCard) -> Optional[str]:
    """Why a Response or Combat card's event may not be played from the hand now, or None."""
    from .games.tm import impulses as _imp, engagement as _eng, open_questions as _oq
    gv = game.game_variables or {}
    turn = game.current_turn or 1
    why = _oq.problem(gv, turn, skip=(_oq.ENGAGEMENT,))      # in a battle, the cards of any moment may be played
    if why:
        return why
    nid = card.card_natural_id
    action = _tm_in_action_phase(db, game)
    g = tm_gate(gv, turn) if action else None
    if nid in TM_HAND_MOMENT_CARDS and _eng.state(gv):
        # "just before an assault or field battle": in its window, before the dice (14 step 1, 15.1 step 2)
        return _eng.busy_text(_eng.state(gv))
    own = "Cards are played in the Action Phase (11.0)"
    if action:
        for_good = {p.faction for p in game.players if p.status == "confirmed" and p.passed_current_turn}
        own = _imp.may_play(gv.get("tm_impulse"), turn, player.faction, for_good)
        if own is None and g and g.get("next") == player.faction:
            own = "a moment before your impulse: the others may still answer it"
    mode = TM_HAND_MOMENT_CARDS.get(nid)
    enters = {"TM-060": 2, "TM-061": 3}.get(nid)
    if not action:
        why = tm_response_phase_problem(db, game)
        if why:
            return why
        e = _imp.spending(gv.get("tm_impulse"), turn)
        if mode == "before":
            return "Played just before another player's impulse begins, not during a Headline Event"
    if enters and turn < enters:
        return f"{card.name} may be played from Turn {enters}"
    if mode is None:
        return "Played in its own moment: " + TM_PANEL_OF.get(
            nid, "in the battle or naval combat panel on the map, when its window opens")
    if not action:
        return None if tm_gate_playable(db, game, gv, e["player"])(player.faction, nid) else "it cannot be played in this moment"
    if g and g.get("next") != player.faction and (mode == "any" or g.get("kind") != "action"):
        if not tm_gate_playable(db, game, gv, g["next"])(player.faction, nid):
            return {"TM-058": "not immediately after one of your own impulses",
                    "TM-060": "only just before a Christian player's impulse",
                    "TM-049": "no Nao or squadron of an opponent shares a zone with one of yours"}.get(
                nid, "it cannot be played in this moment")
        return None
    if mode == "any" and _imp.under_way(gv.get("tm_impulse"), turn, player.faction):
        own = tm_moment_problem(gv, turn)
        if own:
            return own
    if mode == "any" and own is None:
        return None                                          # in his own impulse, at any time (6.1)
    if mode == "before" and own is None:
        return "Played just before another player's impulse begins, not in yours"
    return ("Out of your impulse, played only in a moment for it: "
            + ("before another player's impulse begins" if mode == "before"
               else "before an impulse begins or after another player's action")
            + " (CASTLE pauses there if you ask it to: Response cards management)")


def tm_event_problem(game: models.CastleGame, faction: Optional[str], nid: Optional[str], headline: bool = False) -> Optional[str]:
    """Why this card's event cannot happen now (its own "playable if"), or None."""
    gv = game.game_variables or {}
    turn = game.current_turn or 1
    if nid == "TM-031":
        return None if gv.get("peace_alcacovas") else "the Peace of Alcaçovas is not in force"
    if nid == "TM-106":
        if gv.get(TM_TOGGLE_CARDS.get("TM-106") or "") or not gv.get("tm_board") or not isinstance(gv.get("tm_markers"), list):
            return None
        return tm_alcacovas_unmet(_TmBoard(game, turn))
    from .games.tm import events as _tev
    try:
        return _tev.event_problem(gv, turn, nid, faction, headline=headline)
    except Exception:   # noqa: BLE001 — a board half set up must not hide the button; the resolution decides
        return None


# The response cards a player plays from his hand out of his own impulse: in the moment
# before another player's impulse ("before"), or in that one and after another player's
# action ("any"); the others are played from their own panels (the battle windows, the
# siege list, Witchcraft's pause). Nobles Return Home and Mercenary Militias are events
# "at any other time" (events.REGISTRY), so also in the player's own impulse; so is
# Boarding and Capture.
TM_HAND_MOMENT_CARDS = {"TM-058": "before", "TM-060": "before", "TM-061": "any", "TM-053": "any", "TM-049": "any"}
TM_PANEL_OF = {
    "TM-052": "an immediate assault: from the siege list on the map; after an assault roll, in the battle panel",
    "TM-055": "an immediate assault: from the siege list on the map",
    "TM-062": "against a card another player plays: from its own panel, when CASTLE pauses for it",
}


def tm_hand_options(db: Session, game: models.CastleGame, player: models.CastleGamePlayer, insts) -> Dict[int, dict]:
    """For a TM player's own hand buttons: {instance id: {"ops": why or None, "event": why
    or None}}, None meaning he may (the owner's request of 21 Dec 2026: in his own impulse
    a card for CP or as an event, the event only if it can happen; out of it only a
    response card, in a moment open for it). Read only; the server enforces the same."""
    if game.game_type_code != "tm" or game.status != "active":
        return {}
    from .games.tm import engagement as _eng, impulses as _imp, open_questions as _oq
    gv = game.game_variables or {}
    turn = game.current_turn or 1
    action = _tm_in_action_phase(db, game)
    g = tm_gate(gv, turn) if action else None
    taken = _eng.stolen(gv, turn)
    out: Dict[int, dict] = {}
    for inst in insts:
        card = inst.card
        if card is None:
            continue
        if inst.id in taken:
            out[inst.id] = {"ops": _eng.STOLEN_TEXT, "event": _eng.STOLEN_TEXT}
            continue
        nid = card.card_natural_id
        ops = tm_play_problem(db, game, player, card, inst.deck_type, "ops")
        if ops and ops == _imp.unspent_problem(_imp.impulse_of(gv.get("tm_impulse"), turn)):
            # a resource, the CP of the card not spent yet: the page offers to give up those left (11.0)
            out[inst.id] = {"ops": ops, "event": ops, "give_up": _imp.to_give_up(gv.get("tm_impulse"), turn, player.faction)}
            continue
        if not _imp.out_of_turn_card(nid, card.card_type):
            out[inst.id] = {"ops": ops or _tm_card_problem(db, game, inst, "ops"),
                            "event": tm_play_problem(db, game, player, card, inst.deck_type, "event")
                            or _tm_card_problem(db, game, inst, "event")}
            continue
        # a Response or Combat card: for CP only in his own impulse, like any card
        if _tm_headline_retrieved(game, player, card):
            out[inst.id] = {"ops": _tm_headline_card_problem(game, player, card, "ops"),
                            "event": tm_response_problem(db, game, player, card)}
            continue
        own = "Cards are played in the Action Phase (11.0)"
        if action:
            for_good = {p.faction for p in game.players if p.status == "confirmed" and p.passed_current_turn}
            own = _imp.may_play(gv.get("tm_impulse"), turn, player.faction, for_good)
            if own is None and g and g.get("next") == player.faction:
                own = "a moment before your impulse: the others may still answer it"
        ops = _oq.problem(gv, turn) or own or ops
        out[inst.id] = {"ops": ops, "event": tm_response_problem(db, game, player, card)}
        if out[inst.id]["event"] is None and tm_as_choice(db, game, player, nid):      # two buttons: as his impulse, as a response
            out[inst.id]["as"] = {"impulse": tm_as_problem(db, game, player, card, "impulse")}
    return out


def _tm_winter_waiting(game: models.CastleGame, out) -> dict:
    """The Winter: every player whose next step (rule 18's order) is open now (a required event of
    18.1 is asked before: tm_waiting); nobody named when only the end of the turn is left."""
    if _tm_algiers_open(game.game_variables or {}):              # 18: "in this order": 18.1 before anybody's step
        return out("Winter", ["muslim"], "the 6 CP of the Algiers Regency (18.1)")
    who = {it.get("actor") for it in tm_resources_items(game) if it.get("actor") and not it.get("done")}
    who |= set(tm_replacements_pending(game) or [])              # 18.6
    if tm_nasrid_choice_pending(game):                           # 22.1
        who.add("spain")
    if not who:
        return out("Winter", [], "the end of the turn")
    return out("Winter", [f for f in _TM_PLAYERS if f in who], "the Winter steps (Winter panel)")


def tm_waiting(db: Session, game: models.CastleGame) -> Optional[dict]:
    """Whom the table waits for, and for what (the top of the page; the table's request
    of 14 Dec 2026): {"phase", "who": [factions], "what"}, and in "also" others it waits for
    meanwhile, each with its own phase and what. Read only; None when nothing."""
    if game.game_type_code != "tm" or game.status != "active":
        return None
    from .games.tm import impulses as _imp
    turn = game.current_turn or 1
    gv = game.game_variables or {}
    out = lambda phase, who, what: {"phase": phase, "who": [w for w in who if w], "what": what}
    from .games.tm import open_questions as _oq
    asked = _oq.open_questions(gv, turn)
    if asked:
        q = asked[0]
        # whoever may answer now too, not after it: a retreat (15.3, 12.2) with a battle elsewhere open, two retreats
        also = [out(x["phase"], x["who"], x["what"]) for x in asked[1:] if not x["private"] and _oq.before(gv, turn, x["key"]) is None]
        if q["private"]:
            # an open card window does not say who it waits for (windows.py): naming them would tell
            # the table who holds a response card (the leak of 22 Dec 2026). The router shows each
            # player only himself, and the moderator everyone (_hidden_who).
            return dict(out(q["phase"], [], q["what"]), _hidden_who=q["who"], _hidden_what=q["mine"], **({"also": also} if also else {}))
        w = out(q["phase"], q["who"], q["what"])
        if gv.get("tm_winter_started_turn") == turn and not _tm_winter_event_open(gv):
            # a damaged Nao's question (18.7) holds the end of the turn, not the steps of the others
            steps = _tm_winter_waiting(game, out)
            if [f for f in steps["who"] if f not in q["who"]]:
                w, also = dict(steps, who=[f for f in steps["who"] if f not in q["who"]]), [w, *also]
        named, rest = set(w["who"]), []
        for x in also:
            x = dict(x, who=[f for f in x["who"] if f not in named])
            named |= set(x["who"])
            if x["who"] and x["what"] == w["what"]:
                w["who"] += x["who"]
            elif x["who"]:
                rest.append(x)
        return dict(w, also=rest) if rest else w
    if gv.get("tm_winter_started_turn") == turn:
        return _tm_winter_waiting(game, out)
    # the Negotiation Segment and its announcements (the common Diplomacy panel, 9.1)
    ph = db.query(models.CastleDiplomacyPhase).filter_by(game_id=game.id, turn_number=turn, status="active").first()
    if ph is not None:
        from .games.tm import negotiation as _neg
        from .games.common import diplomacy as _cdip
        order = _cdip.order("tm")
        if _neg.open_(gv, turn):
            st = _neg.state(gv, turn)
            return out("Diplomacy", _neg.not_ready(gv, turn, order),
                       f"the negotiation: Ready when done ({len(st['ready'])} of {_neg.needed(order)} ready)")
        idx = ph.current_proposer_index or 0
        return out("Diplomacy", [order[idx]] if 0 <= idx < len(order) else [],
                   "the announcements of deals (9.1)")
    try:
        from . import tm_diplomacy as _dip
        dv = _dip.view(db, game, None)
    except Exception:   # noqa: BLE001
        dv = None
    if dv and dv.get("stage") not in (None, "done"):
        if dv.get("stage") == "war":
            war = dv.get("war") or {}
            if war.get("step") == "intervene":           # the winner of the roll decides, not the declarer
                return out("Diplomacy", [(war.get("cur") or {}).get("winner")], "to intervene in the war on a minor power, or not (9.4)")
            if war.get("step") == "muslim_join":
                return out("Diplomacy", ["muslim"], "whether the other Muslim power joins the war (9.4)")
            return out("Diplomacy", [war.get("current")], "a declaration of war, or none (9.4)")
        caps = dv.get("captives") or []
        who = sorted({c.get("owner") for c in caps if c.get("status") == "open"})
        if not who:                              # nobody left to answer for: the captors' rolls for a benefit
            seated = {p.faction for p in game.players if p.status == "confirmed"}
            who = sorted({c.get("captor") for c in caps if c.get("status") == "kept" and c.get("captor") in seated
                          and not c.get("no_roll") and (not c.get("roll") or (
                              isinstance(c["roll"], dict) and c["roll"].get("ok") and not c["roll"].get("choice")))})
            if who:
                return out("Diplomacy", who, "the captor's roll for a benefit (9.3)")
        return out("Diplomacy", who, "the ransom of captured leaders (9.3)")
    hp = db.query(models.CastleHeadlinesPhase).filter_by(game_id=game.id, turn_number=turn).first()
    if hp and hp.status == "pending":
        esp = gv.get("tm_espionage") or {}
        if esp.get("turn") == turn and esp.get("stage") == "pick":
            return out("Headlines", [esp.get("by")], f"Espionage: the card to keep from {_imp.label(esp.get('target'))}'s hand")
        done = {sub.player.faction for sub in hp.submissions if sub.player}
        return out("Headlines", [p.faction for p in game.players if p.status == "confirmed"
                                 and p.faction in _imp.ORDER and p.faction not in done], "the Headline and Support cards")
    if hp and hp.status == "revealed":
        es = hp.extra_state or {}
        who = _tm_granted_player(game) or es.get("waiting") or es.get("current_rank_faction")
        if not who:
            sub = next((x for x in hp.submissions if x.rank == hp.current_rank), None)
            who = sub.player.faction if sub and sub.player else None
        cur = next((x for x in hp.submissions if x.rank == hp.current_rank), None)
        if cur is not None and not es.get("waiting") and tm_headline_missing(hp, cur):
            return out("Headlines", [who], "to pass on rank %s: the moderator moved its Headline card" % hp.current_rank)
        return out("Headlines", [who], "the Headline Event of rank %s" % hp.current_rank)
    try:
        from . import tm_spring as _tms
        if _tms.active(game):
            sv = _tms.view(db, game, None) or {}
            return out("Spring", [sv.get("current")], "a Spring deployment")
    except Exception:   # noqa: BLE001
        pass
    if not _tm_in_action_phase(db, game):
        return None
    st = gv.get("tm_impulse") or {}
    g = tm_gate(gv, turn)
    if g and g.get("kind") == "action":
        return dict(out("Action Phase", [], f"response cards after {_imp.label(g['next'])}'s last action"), gate=True)
    if g:                                        # whom it waits for is private (windows.public)
        return dict(out("Action Phase", [], f"response cards before {_imp.label(g['next'])}'s impulse begins"), gate=True)
    e = _imp.open_impulse(st, turn)
    if e:
        left = _imp.cp_left(st, turn, e["player"])
        return out("Action Phase", [e.get("player")],
                   f"the rest of the impulse ({left} CP left)" if left else "the end of the impulse (no CP left)")
    if st.get("turn") == turn and st.get("current"):
        return out("Action Phase", [st["current"]], "an impulse: a card, or a pass")
    if all(p.passed_current_turn for p in game.players if p.status == "confirmed" and p.faction in _imp.ORDER):
        return out("Action Phase", ["moderator"], "everybody has passed: the Winter")
    return out("Action Phase", [_imp.next_after(None, set())], "an impulse: a card, or a pass")


def unpass_turn(
    db: Session,
    game: models.CastleGame,
    player: models.CastleGamePlayer,
    user_id: int,
    user_name: str,
) -> None:
    """Let a player un-pass so they can play additional cards."""
    if game.status != "active":
        raise ValueError("Game is not active")
    if not player.passed_current_turn:
        raise ValueError("You have not passed yet")
    if game.game_type_code == "tm" and (game.game_variables or {}).get("tm_winter_started_turn") == (game.current_turn or 1):
        raise ValueError("The Winter has started: the Action Phase is over")
    turn = _current_turn(db, game.id)
    player.passed_current_turn = False
    if game.game_type_code == "pip":
        _pip_set_court_intrigues_markers(game, player.faction, 0)
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "player_unpass", {"faction": player.faction})
    _tm_impulse_skip(db, game, player)
    if game.game_type_code == "ie":
        from .games.ie import sequence_db as _ie_seq
        _ie_seq.on_unpass(db, game, player, user_id, user_name)
    if game.game_type_code == "tm":
        tm_cancel_pass_plan(db, game, player.faction)


def tm_activate_toggle(
    db: Session, game: models.CastleGame, toggle_key: str,
    card_natural_id: str, user_id: int, user_name: str,
    actor_faction: Optional[str] = None,
) -> None:
    """Activate a TM toggle: move the linked card to removed (from anywhere).
    If the card was in a player's hand, compensate them with one card from
    the main deck."""
    gv = dict(game.game_variables or {})
    if gv.get(toggle_key):
        return  # already active
    turn = _current_turn(db, game.id)

    from sqlalchemy.orm import joinedload as _jl
    inst = (
        db.query(models.CastleGameCardInstance)
        .options(_jl(models.CastleGameCardInstance.card))
        .join(models.CastleCard, models.CastleCard.id == models.CastleGameCardInstance.card_id)
        .filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleCard.card_natural_id == card_natural_id,
        ).first()
    )
    compensate_player = None
    from_state = None
    card_name = inst.card.name if inst else None
    if inst and inst.state != "removed":
        if inst.state == "in_hand" and inst.held_by_player_id:
            compensate_player = db.query(models.CastleGamePlayer).filter(
                models.CastleGamePlayer.id == inst.held_by_player_id,
            ).first()
        from_state = inst.state
        inst.state = "removed"
        inst.held_by_player_id = None
        inst.played_at = datetime.now(timezone.utc)
        db.flush()
        _log(db, game.id, turn, user_id, user_name, "toggle_card_removed", {
            "toggle": toggle_key,
            "card_natural_id": card_natural_id,
            "card_name": inst.card.name,
            "from_state": from_state,
            "from_faction": compensate_player.faction if compensate_player else None,
        }, card_instance_id=inst.id)

        if compensate_player:
            replacement = (
                _lock_deck_rows(
                    db.query(models.CastleGameCardInstance)
                    .filter(
                        models.CastleGameCardInstance.game_id == game.id,
                        models.CastleGameCardInstance.deck_type == "main",
                        models.CastleGameCardInstance.state == "in_deck",
                    )
                    .order_by(models.CastleGameCardInstance.draw_order.asc().nullslast(),
                  models.CastleGameCardInstance.id)
                )
                .first()
            )
            if replacement:
                replacement.state = "in_hand"
                replacement.held_by_player_id = compensate_player.id
                replacement.drawn_at = datetime.now(timezone.utc)
                db.flush()
                _log(db, game.id, turn, user_id, user_name, "toggle_compensation_draw", {
                    "faction": compensate_player.faction,
                    "card_name": replacement.card.name if hasattr(replacement, 'card') and replacement.card else "?",
                    "toggle": toggle_key,
                }, card_instance_id=replacement.id)
                _wake(db, game, compensate_player, user_id, user_name, replacement)
                gv = dict(game.game_variables or {})

    gv[toggle_key] = True
    game.game_variables = gv
    db.flush()
    _log(db, game.id, turn, user_id, user_name, "toggle_activated", {
        "toggle": toggle_key,
        "faction": actor_faction,
        "card_natural_id": card_natural_id,
        "card_name": card_name,
        "from_state": from_state,
        "compensated_faction": compensate_player.faction if compensate_player else None,
    })
    if toggle_key == "peace_alcacovas":
        from sqlalchemy.orm.attributes import flag_modified
        flag_modified(game, "game_variables")
        tm_peace_signed_cleanup(db, game, user_id, user_name)


def _tm_assert_not_reserved_in_headlines(
    db: Session, game: models.CastleGame, card_instance: models.CastleGameCardInstance,
) -> None:
    """Raise ValueError if the card is currently bound to a Headlines
    submission (pending or revealed phase). TM-only."""
    if game.game_type_code != "tm":
        return
    reserved = (
        db.query(models.CastleHeadlinesSubmission)
        .join(models.CastleHeadlinesPhase)
        .filter(
            models.CastleHeadlinesPhase.game_id == game.id,
            models.CastleHeadlinesPhase.status.in_(("pending", "revealed")),
            (models.CastleHeadlinesSubmission.headline_card_instance_id == card_instance.id)
            | (models.CastleHeadlinesSubmission.support_card_instance_id == card_instance.id),
        ).first()
    )
    if reserved:
        raise ValueError(
            "This card is reserved for the current Headlines phase. "
            "Resolve Headlines before manipulating it directly."
        )


def tm_headline_take_back(db: Session, phase: models.CastleHeadlinesPhase, sub: models.CastleHeadlinesSubmission) -> None:
    """A Headline and its support not revealed yet: the choice is undone, and what its player still
    holds of the two is in the hand again."""
    for inst in (sub.headline_card, sub.support_card):
        if inst is not None and inst.state == "headlines_committed" and inst.held_by_player_id == sub.player_id:
            inst.state = "in_hand"
    phase.submissions.remove(sub)             # delete-orphan: the row goes
    db.flush()


def _tm_still_theirs(sub: models.CastleHeadlinesSubmission, inst: Optional[models.CastleGameCardInstance]) -> bool:
    return (inst is not None and inst.held_by_player_id == sub.player_id
            and inst.state in ("headlines_committed", "in_hand"))


def tm_headline_missing(phase: models.CastleHeadlinesPhase, sub: models.CastleHeadlinesSubmission) -> bool:
    """Revealed, not executed yet, and its card is no longer its player's: the moderator moved it. Its
    rank can only be passed on (audit 4, MOD-4); given back, it is played."""
    return (phase.status == "revealed" and not sub.headline_played and sub.rank in (1, 2, 3)
            and not _tm_still_theirs(sub, sub.headline_card))


def tm_headline_choices_checked(db: Session, game: models.CastleGame, phase: Optional[models.CastleHeadlinesPhase],
                                user_id: Optional[int], user_name: str) -> None:
    """10: before the reveal, a choice one of whose cards the moderator has moved is taken back and its player
    chooses again: a card supports one Headline only (audit 4, MOD-4)."""
    if game.game_type_code != "tm" or phase is None or phase.status != "pending":
        return
    for sub in list(phase.submissions):
        if not (_tm_still_theirs(sub, sub.headline_card) and _tm_still_theirs(sub, sub.support_card)):
            who = sub.player.faction if sub.player else None
            tm_headline_take_back(db, phase, sub)
            _log(db, game.id, phase.turn_number, user_id, user_name, "headlines_choice_taken_back", {"faction": who})


def tm_force_card_to_removed(
    db: Session, game: models.CastleGame, natural_id: str,
    user_id: int, user_name: str, reason: str = "forced",
    compensate: bool = True, side_effects: bool = True,
) -> Optional[models.CastleGameCardInstance]:
    """Move the named TM card to the removed pile from wherever it is, unless
    it's already there. Logs ``forced_card_played``. Used for TM-025 Boabdil
    YES response and as a primitive for other forced-card paths."""
    if game.game_type_code != "tm":
        return None
    inst = (
        db.query(models.CastleGameCardInstance)
        .join(models.CastleCard, models.CastleCard.id == models.CastleGameCardInstance.card_id)
        .filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleCard.card_natural_id == natural_id,
        ).first()
    )
    if not inst or inst.state == "removed":
        return inst
    from_state = inst.state
    from_faction = None
    compensate_player = None
    if inst.held_by_player_id:
        holder = db.query(models.CastleGamePlayer).filter(
            models.CastleGamePlayer.id == inst.held_by_player_id
        ).first()
        from_faction = holder.faction if holder else None
        if from_state == "in_hand" and holder:
            compensate_player = holder
    inst.state = "removed"
    inst.held_by_player_id = None
    db.flush()
    turn = _current_turn(db, game.id)
    _log(db, game.id, turn, user_id, user_name, "forced_card_played", {
        "card_natural_id": natural_id,
        "card_name": inst.card.name,
        "from_state": from_state,
        "from_faction": from_faction,
        "reason": reason,
    }, card_instance_id=inst.id)
    if compensate_player and compensate:
        replacement = (
            _lock_deck_rows(
                db.query(models.CastleGameCardInstance)
                .filter(
                    models.CastleGameCardInstance.game_id == game.id,
                    models.CastleGameCardInstance.deck_type == "main",
                    models.CastleGameCardInstance.state == "in_deck",
                )
                .order_by(models.CastleGameCardInstance.draw_order.asc().nullslast(),
                  models.CastleGameCardInstance.id)
            )
            .first()
        )
        if replacement:
            replacement.state = "in_hand"
            replacement.held_by_player_id = compensate_player.id
            replacement.drawn_at = datetime.now(timezone.utc)
            db.flush()
            _log(db, game.id, turn, user_id, user_name, "toggle_compensation_draw", {
                "faction": compensate_player.faction,
                "reason": reason,
            }, card_instance_id=replacement.id)
            _wake(db, game, compensate_player, user_id, user_name, replacement)
    if side_effects:   # a surrender removes ruler cards without crowning their ruler
        _tm_maybe_flip_toggle_for_card(
            db, game, natural_id, turn, user_id, user_name, inst.card.name,
        )
        _tm_maybe_apply_succession_for_card(
            db, game, natural_id, turn, user_id, user_name, inst.card.name,
            reason=reason or "forced_card",
        )
    return inst


def advance_turn_manually(
    db: Session,
    game: models.CastleGame,
    user_id: int,
    user_name: str,
) -> dict:
    """Advance the turn — only works when all confirmed non-moderator players
    have passed. Returns the result dict from ``_advance_turn``."""
    if game.status != "active":
        raise ValueError("Game is not active")
    from .game_end import pending as _end_pending
    if _end_pending(game):
        raise ValueError("The game has ended: its moderator confirms the end, or undoes the decision that ended it")
    if _ie_gw_on(game):
        from .games.ie import sequence_db as _ie_mod
        if not _ie_mod.is_moderator(game, user_id):
            raise ValueError("In the Great War the turn ends by itself after the Winter Step (27.7, 29.0); only the "
                             "moderator may advance it by hand")
    confirmed = [p for p in game.players if p.status == "confirmed" and p.faction != "moderator"]
    if not all(p.passed_current_turn for p in confirmed):
        raise ValueError("All players must pass before the turn can advance")
    if game.game_type_code == "cos" and ((game.game_variables or {}).get("cos") or {}).get("stage") != "year_end":
        raise ValueError("The year is not over: CASTLE's turn ends after the sixth interim")
    missing = _ie_militarism_missing(db, game)
    if missing:
        # the End Phase runs with the turn advance: every power chooses its Militarism first
        # (after all have passed: Georgios, 13 Dec 2026)
        raise ValueError("Every power chooses its Militarism (20.1) before the turn ends; still to choose: "
                         + ", ".join(m.replace("_", " ").title() if m != "uk" else "UK" for m in missing))
    from .games.ie import end_db as _ie_end
    who = _ie_end.waiting_for(game) if game.game_type_code == "ie" else []
    if who:
        # IE-6: a choice of the End Phase (or of a stability loss) still open
        raise ValueError("A choice is still open before the turn ends; waiting for: "
                         + ", ".join(w.replace("_", " ").title() if w != "uk" else "UK" for w in who))
    if game.game_type_code == "ie":
        from .games.ie import sequence_db as _ie_seq
        if _ie_seq.on(game) and _ie_seq.crisis_due(game):      # 23.0: never lost without a word
            if _ie_seq.SEQ.mode(game.game_variables or {}, "order") == "enforce":
                raise ValueError("World Tension is at 5: the Crisis roll (23.0) comes before the turn ends "
                                 "(the Crisis box, under the hand)")
            _ie_seq.warn(db, game, user_id, user_name, None, [_ie_seq.CRISIS_DUE])
    if game.game_type_code == "tm":
        from .games.tm.events import surrender_hold as _surrender_hold
        gv = game.game_variables or {}
        hold = _surrender_hold(gv) or tm_question_open(gv, game.current_turn or 1)
        if hold:                                  # 18.7, 9.4, 13.1...: what is asked belongs to this turn
            raise ValueError(hold)
    turn = _current_turn(db, game.id)
    return _advance_turn(db, game, user_id, user_name, turn)


def move_card_admin(
    db: Session,
    game: models.CastleGame,
    card_instance: models.CastleGameCardInstance,
    target_state: str,
    target_player: Optional[models.CastleGamePlayer],
    user_id: int,
    user_name: str,
    container: Optional[int] = None,
    deck_position: Optional[str] = None,
) -> None:
    """The moderator: move any card to any state/player. Back into the deck,
    `deck_position` "top" makes it the next card drawn (a mistaken draw
    undone), "bottom" the last."""
    if deck_position not in (None, "top", "bottom"):
        raise ValueError("deck_position must be 'top' or 'bottom'")
    if deck_position and target_state != "in_deck":
        raise ValueError("deck_position only applies to a card going back into the deck")
    valid_states = {"in_deck", "in_hand", "discarded", "hc_discarded", "removed", "in_play", "on_board", "on_board_pt", "stored_loot", "on_colony", "nostradamus_preview", "election_committed", "headlines_committed"}
    if target_state not in valid_states:
        raise ValueError(f"Invalid target_state: {target_state}")
    if _is_home(card_instance.card) and target_state not in ("removed", "hc_discarded", "discarded", "in_hand"):
        raise ValueError("Home cards can only be removed or discarded, not moved to other states")
    if target_state == "in_hand" and not target_player:
        raise ValueError("target_faction required when moving to in_hand")
    if target_state == "stored_loot" and not target_player:
        raise ValueError("target_faction required when moving to stored_loot")
    # Universal rule: an HC may only ever be held by its rightful owner.
    if _is_home(card_instance.card) and target_state == "in_hand":
        rightful = _resolve_home_card_player(db, game, card_instance.card)
        if rightful and target_player.id != rightful.id:
            raise ValueError(
                f"'{card_instance.card.name}' is a home card and can only be held by "
                f"its rightful owner ({rightful.faction})"
            )

    loot_container_value: Optional[int] = None
    if target_state == "stored_loot":
        loot_container_value = _validate_loot_container(
            game, target_player.faction, container
        )

    turn = _current_turn(db, game.id)
    old_state = card_instance.state
    old_faction = None
    if card_instance.held_by_player_id:
        old_p = db.query(models.CastleGamePlayer).filter(
            models.CastleGamePlayer.id == card_instance.held_by_player_id
        ).first()
        if old_p:
            old_faction = old_p.faction

    card_instance.state = target_state
    card_instance.held_by_player_id = target_player.id if target_player else None
    card_instance.loot_container = loot_container_value
    if (game.game_type_code == "tm" and target_state == "in_play" and old_state in ("discarded", "removed")
            and card_instance.card.card_natural_id in TM_TWO_PHASE_CARDS):
        # a card put back on the table by mistake undoes its resolution: the next one is
        # counted again from there (a War against Burgundy discarded by accident, 17 Dec 2026)
        gv = dict(game.game_variables or {})
        counts = gv.get("tm_resolve_counts")
        counts = dict(counts) if isinstance(counts, dict) else _tm_resolve_counts_from_log(db, game.id)
        k = str(card_instance.id)
        if int(counts.get(k, 0)) > 0:
            counts[k] = int(counts[k]) - 1
            gv["tm_resolve_counts"] = counts
            game.game_variables = gv
            from sqlalchemy.orm.attributes import flag_modified
            flag_modified(game, "game_variables")
    if target_state == "in_deck":
        card_instance.draw_order = None
        card_instance.drawn_at = None
        if deck_position:
            from sqlalchemy import func as sa_func
            agg = sa_func.min if deck_position == "top" else sa_func.max
            edge = db.query(agg(models.CastleGameCardInstance.draw_order)).filter(
                models.CastleGameCardInstance.game_id == game.id,
                models.CastleGameCardInstance.deck_type == card_instance.deck_type,
                models.CastleGameCardInstance.state == "in_deck",
                models.CastleGameCardInstance.id != card_instance.id,
            ).scalar()
            if edge is None:                       # an unordered deck: nulls are drawn last
                card_instance.draw_order = 0 if deck_position == "top" else None
            else:
                card_instance.draw_order = edge - 1 if deck_position == "top" else edge + 1
    db.flush()

    log_data = {
        "card_name": card_instance.card.name,
        "from_state": old_state,
        "to_state": target_state,
        "from_faction": old_faction,
        "to_faction": target_player.faction if target_player else None,
    }
    if loot_container_value is not None:
        log_data["container"] = loot_container_value
    if target_state == "in_deck" and deck_position:
        log_data["deck_position"] = deck_position
    _log(db, game.id, turn, user_id, user_name, "admin_move_card", log_data)
    if game.game_type_code == "tm":
        tm_headline_choices_checked(db, game, db.query(models.CastleHeadlinesPhase).filter_by(
            game_id=game.id, turn_number=turn).first(), user_id, user_name)


def reshuffle_deck(
    db: Session,
    game: models.CastleGame,
    user_id: int,
    user_name: str,
    deck_type: Optional[str] = None,
) -> None:
    """Moderator: reassign random draw_order to in_deck cards (all decks or one deck_type)."""
    turn = _current_turn(db, game.id)
    if deck_type:
        in_deck = db.query(models.CastleGameCardInstance).filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.state == "in_deck",
            models.CastleGameCardInstance.deck_type == deck_type,
        ).all()
        in_deck = sorted(in_deck, key=lambda i: i.id)
        positions = list(range(1, len(in_deck) + 1))
        positions = rng_for(db, game).shuffled(positions, why=f"reshuffle {deck_type} deck")
        for inst, pos in zip(in_deck, positions):
            inst.draw_order = pos
        db.flush()
    else:
        _shuffle_deck(db, game.id)
    _log(db, game.id, turn, user_id, user_name, "deck_reshuffled", {"deck_type": deck_type or "all"})

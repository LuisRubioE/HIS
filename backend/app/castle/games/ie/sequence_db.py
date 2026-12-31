"""Imperial Elegy: the sequence (sequence.py) against the database. The hooks the
engine calls (deck_engine: a card played, a pass, an un-pass, a hand emptied, a
mandatory card discarded, the deal; routers/diplomacy.py: the Diplomacy closed),
the waiting bar (castle/waits.py) and the moderator's switch.

Every hook does nothing in a game without game_variables.ie_seq: the games that
were going on before IE-1 play exactly as before (design section 6), and so do
the recorded cases (tests/replay_cases), whose genesis has no ie_seq.
"""
import copy
from typing import Dict, List, Optional

from sqlalchemy.orm.attributes import flag_modified

from ... import models as cm
from . import sequence as SEQ


def _de():
    from ... import deck_engine
    return deck_engine


def on(game) -> bool:
    return (game is not None and game.game_type_code == "ie" and game.status == "active"
            and SEQ.is_on(game.game_variables or {}))


def get(game) -> Optional[dict]:
    return SEQ.state(game.game_variables or {}) if game is not None else None


def save(db, game, st: dict) -> None:
    gv = dict(game.game_variables or {})
    gv[SEQ.KEY] = st
    game.game_variables = gv
    flag_modified(game, "game_variables")
    db.flush()


def log(db, game, uid, uname, kind: str, data: dict) -> None:
    _de()._log(db, game.id, game.current_turn or 1, uid, uname, kind, data)


def warn(db, game, uid, uname, power: Optional[str], warnings: List[str], what: str = "Sequence") -> None:
    """A rule broken in "warn": a journal line and the game's Problems list."""
    if not warnings:
        return
    from ... import client_events
    for w in warnings:
        log(db, game, uid, uname, "ie_seq_warning", {"faction": power, "warning": w})
        client_events.record(db, "rule_warning", f"IE {what}: {w}", user_id=uid, game_id=game.id,
                             detail={"turn": game.current_turn or 1, "faction": power})


def is_moderator(game, uid: Optional[int]) -> bool:
    from ... import acting
    return uid is not None and acting.is_moderator(game, uid)


# ── reading the game ─────────────────────────────────────────────────────────

def _confirmed(game) -> List[cm.CastleGamePlayer]:
    return [p for p in game.players if p.status == "confirmed" and p.faction in SEQ.ORDER]


def players(game) -> List[str]:
    return SEQ.order_of(p.faction for p in _confirmed(game))


def player_of(game, power: Optional[str]):
    """The confirmed player of a power, or None."""
    return next((p for p in _confirmed(game) if p.faction == power), None)


def for_good(game) -> set:
    return {p.faction for p in _confirmed(game) if p.passed_current_turn}


def _hand(db, game, player) -> List[cm.CastleGameCardInstance]:
    return db.query(cm.CastleGameCardInstance).filter(
        cm.CastleGameCardInstance.game_id == game.id,
        cm.CastleGameCardInstance.state == "in_hand",
        cm.CastleGameCardInstance.held_by_player_id == player.id).all()


def home_pending(db, game) -> List[str]:
    """The powers that still hold both Home Cards (11.2: one is chosen in Diplomacy,
    the other discarded face down). Who, never which."""
    de = _de()
    out = []
    for p in _confirmed(game):
        if sum(1 for i in _hand(db, game, p) if i.card is not None and de._is_home(i.card)) >= 2:
            out.append(p.faction)
    return SEQ.order_of(out)


def kept(db, game) -> Dict[str, int]:
    """How many action cards each power holds (what it keeps for the next turn, A-6).
    A count only: which cards is the player's secret."""
    de = _de()
    return {p.faction: sum(1 for i in _hand(db, game, p)
                           if i.deck_type == "main" and i.card is not None and not de._is_home(i.card)
                           and not de._is_mandatory(i.card))
            for p in _confirmed(game)}


def forbidden_kept(db, game) -> Dict[str, int]:
    """The home cards and mandatory events each power holds (never kept, 12.0). Counts."""
    de = _de()
    return {p.faction: sum(1 for i in _hand(db, game, p) if i.deck_type == "main" and i.card is not None
                           and (de._is_home(i.card) or de._is_mandatory(i.card)))
            for p in _confirmed(game)}


def _diplomacy_row(db, game):
    return db.query(cm.CastleDiplomacyPhase).filter(
        cm.CastleDiplomacyPhase.game_id == game.id,
        cm.CastleDiplomacyPhase.turn_number == (game.current_turn or 1)).first()


def diplomacy_open(db, game) -> bool:
    """Whether the turn's Diplomacy is still to be finished: under way, or not begun. Turn 1's
    row is made when somebody first reads the Diplomacy: until then a card played would
    skip the phase whole."""
    row = _diplomacy_row(db, game)
    return row is None or row.status == "active"


def diplomacy_who(db, game) -> Optional[str]:
    row = _diplomacy_row(db, game)
    if row is None or row.status != "active":
        return None
    from ..common import diplomacy as _dip
    order = _dip.order(game.game_type_code)
    i = row.current_proposer_index or 0
    return order[i] if 0 <= i < len(order) else None


def goals_who(db, game) -> List[str]:
    """The powers that still owe their National Goal (turns 1, 3 and 5): the turn does not end before."""
    de, turn = _de(), game.current_turn or 1
    return SEQ.order_of(de.ie_ng_players_pending(db, game, turn)) if turn in de.IE_NG_DRAW_TURNS else []


def crisis_due(game) -> bool:
    """World Tension is at 5 and the Crisis has not been rolled (23.0): a roll brings it down, or
    the Great War. Not while one already rolled waits to be detonated ("gw" not in ie_auto)."""
    from . import gw_db as _gw
    gv = game.game_variables or {}
    if gv.get("great_war") or not _gw.map_on(gv) or _gw.wtt(gv) < 5:
        return False
    last = gv.get(_gw.CRISIS) or {}
    return not (last.get("gw") and last.get("turn") == (game.current_turn or 1))


CRISIS_DUE = "World Tension is at 5: the active player rolls on the Crisis table (23.0) before going on"


def end_who(db, game) -> List[str]:
    try:
        return list(_de()._ie_militarism_missing(db, game)) or goals_who(db, game)
    except Exception:          # noqa: BLE001 - a reading only
        return []


# ── the transitions, as the game moves ───────────────────────────────────────

def sync(db, game, uid=None, uname: str = "CASTLE", playing: bool = False) -> Optional[dict]:
    """Bring the sequence up to where the game is: a new turn (its Prep, then the
    Diplomacy CASTLE opens with the deal), the Diplomacy closed (the Action Phase),
    every power passed (the End Phase). playing: a card is being played and no
    Diplomacy was opened this turn: the Action Phase it is."""
    if not on(game):
        return None
    st = get(game)
    st0 = st
    turn = game.current_turn or 1
    if st.get("turn") != turn:
        st, done = SEQ.start_turn(st, turn)
        log(db, game, uid, uname, "ie_seq_phase", {"phase": "prep", "turn": turn, "cleared": done})
        from . import end_db as _end
        _end.zouaves(db, game, uid, uname)          # 33.3 (B-2): at the start of any Prep Phase
        st = SEQ.to_diplomacy(st)          # CASTLE opens the Diplomacy with the deal (IE-R21 records it)
        log(db, game, uid, uname, "ie_seq_phase", {"phase": "diplomacy", "turn": turn})
    if st.get("phase") == "prep":
        st = SEQ.to_diplomacy(st)
        log(db, game, uid, uname, "ie_seq_phase", {"phase": "diplomacy", "turn": turn})
    if st.get("phase") == "diplomacy":
        row = _diplomacy_row(db, game)
        if (row is not None and row.status != "active") or (row is None and playing):
            st = SEQ.to_action(st, players(game), for_good(game))
            log(db, game, uid, uname, "ie_seq_phase", {"phase": "action", "turn": turn,
                                                       "first": (st["impulse"] or {}).get("active"),
                                                       "home_pending": home_pending(db, game)})
            from . import end_db as _end
            st = _end.metternich(db, game, st, uid, uname)      # 33.4 (B-7): the end of turn 1's Diplomacy
    if st.get("phase") == "action":
        conf = _confirmed(game)
        if conf and all(p.passed_current_turn for p in conf) and not SEQ.open_impulse(st) and not st.get("war"):
            # (a power whose last card emptied its hand is passed already: its impulse ends first,
            # and a war declared in it is over first)
            st = _close_action(db, game, st, uid, uname)
    if st is not st0:
        save(db, game, st)
    if st.get("phase") == "end":
        from . import events as _ev              # what lasts until the start of the End Phase (IE-026, IE-032)
        _ev.end_phase_begins(db, game, uid, uname)
        st = get(game) or st
    return st


def _close_action(db, game, st: dict, uid, uname) -> dict:
    """Every power has passed: the Action Phase's boundary (P8) and the End Phase."""
    k = kept(db, game)
    st, done = SEQ.to_end(st, k)
    de = _de()
    de._ie_clear_all_chains(db, game, game.current_turn or 1, uid, uname)      # 12.14, on this path too
    log(db, game, uid, uname, "ie_seq_phase", {"phase": "end", "turn": game.current_turn or 1, "cleared": done})
    # a consequence (P3): noted in "warn" and in "enforce" alike (judge would drop a refused one)
    warn(db, game, uid, uname, None, SEQ.notes(SEQ.saved_problems(k, forbidden_kept(db, game)),
                                               game.game_variables or {}))
    return st


# ── a card played ────────────────────────────────────────────────────────────

def classify(card, power: str, st: Optional[dict], play_type: str, playing: bool = False) -> dict:
    """What a play is in the sequence: {use, response, impulsive}. A response or
    combat card (as the registry types it, or the catalogue when the registry has
    no entry) played for its event outside the player's own impulse is not an
    impulse; for its CP it is one, like any card (9.1.2 and 9.1.3 speak of the
    events alone). The Impulsive Ruler never is (9.1.5). playing: responses.py plays it at its moment."""
    from . import cards as CARDS
    de = _de()
    nid = card.card_natural_id
    reg = CARDS.get(nid)
    mandatory = de._is_mandatory(card)
    use = "mandatory" if (play_type == "event" and mandatory) else ("cp" if play_type == "ops" else "event")
    if nid == "IE-105" and use != "cp":
        return {"use": use, "response": True, "impulsive": True}
    timings = CARDS.timings(reg) if reg else ()
    out_of_turn = (set(timings) & {"response", "combat"}) if reg else {(card.card_type or "").lower()} & {"response", "combat"}
    own = SEQ.active(st) == power and not SEQ.open_impulse(st) and not playing
    if out_of_turn and use != "cp" and not ("impulse" in timings and own):
        return {"use": use, "response": True, "impulsive": False}
    return {"use": use, "response": False, "impulsive": False}


def check_play(db, game, player, card, play_type: str, uid: Optional[int]) -> Optional[dict]:
    """Before the card moves: the sequence's verdict. Raises ValueError when refused
    (a group in "enforce", a player); otherwise the context note_play needs."""
    if (game.game_variables or {}).get("great_war"):
        from . import gw_left                  # IE-7: a GW card in the Great War's own sequence (27.1, 27.4)
        return gw_left.check_play(db, game, player, card, play_type, uid)
    if not on(game) or player is None or player.faction not in SEQ.ORDER:
        return None
    why, w, cl = _verdict(game, player, card, play_type, uid, sync_probe(db, game, get(game)),
                          home_pending(db, game), diplomacy_open(db, game))
    if why:
        raise ValueError(why)
    return dict(cl, warnings=w)


def event_draws(card) -> bool:
    """Whether the event's text lets a player draw (the hand is looked at after the event, not before)."""
    from . import cards as CARDS
    return "draw" in (CARDS.get(card.card_natural_id) or CARDS.NONE).tags


def _controls(game, spaces) -> set:
    from . import control as C
    from . import gw_db as _gw
    gv = game.game_variables or {}
    if not _gw.map_on(gv):
        return {None}
    ctl = C.Control([m for m in gv["ie_markers"] if isinstance(m, dict)], C.real())
    return {ctl.controller(s) for s in spaces}


def leaves_the_deck(game, card) -> bool:
    """IE-079 Loose Grip: "Remove from the game if Tunisia and Libya are no longer Ottoman controlled"."""
    return card is not None and card.card_natural_id == "IE-079" \
        and not _controls(game, ("tunisia", "tripoli", "benghazi")) & {"ottoman", None}


def leaves_the_game(game, card, play_type: str) -> bool:
    """The three cards the catalogue marks "sometimes": IE-069 "if played during or after turn 5",
    IE-070 "if played for CP and Italy is unified", IE-079 (leaves_the_deck)."""
    nid = card.card_natural_id
    if nid == "IE-069":
        return (game.current_turn or 1) >= 5
    if nid == "IE-070":
        from . import control as C
        ms = (game.game_variables or {}).get("ie_markers")
        return play_type == "ops" and isinstance(ms, list) and C.flag(ms, "italy_unified")
    return leaves_the_deck(game, card)


def note_taken_back(db, game, player, inst) -> None:
    """IE-002: "Take any response or combat card from the discard pile. It cannot be played this
    impulse": the card taken back in that impulse is noted (card_problems)."""
    st = get(game) if on(game) else None
    o = SEQ.open_impulse(st)
    if not o or o.get("active") != player.faction or (o.get("card") or {}).get("nid") != "IE-002":
        return
    st = copy.deepcopy(st)
    st["impulse"].setdefault("once", {})["held_back"] = inst.card.card_natural_id
    save(db, game, st)


def card_problems(game, power: str, card, play_type: str, probe: Optional[dict]) -> List[dict]:
    """What the card itself forbids: "Playable by", "Cannot be played by", IE-061 after Dreadnought
    (its event; for CP any power plays it, and a mandatory event is anybody's), and IE-002's card."""
    from . import cards as CARDS
    from . import effects as EFF
    out: List[dict] = []
    nid = card.card_natural_id
    reg = CARDS.get(nid) or CARDS.NONE
    gv = game.game_variables or {}
    if ((SEQ.open_impulse(probe) or {}).get("once") or {}).get("held_back") == nid and SEQ.active(probe) == power:
        out.append(SEQ.problem("9.1.3", "order", f"{card.name} was taken back with German General Staff: it cannot be "
                                                 "played this impulse"))
    if nid == "IE-105" and play_type == "event":
        from sqlalchemy.orm import object_session
        from . import events as EV
        db = object_session(game)
        if EV.live(game) and not (db is not None and db.info.get(EV.RULER)):
            out.append(SEQ.problem("9.1.5", "order", f"{card.name} is played when World Tension rises, by itself (see the card); "
                                                     "with three cards or fewer in your hand, for its CP"))
    if play_type != "event" or _de()._is_mandatory(card) or reg.kind in ("home", "ng", "gw"):
        return out
    if not CARDS.may_play(reg, power):
        out.append(SEQ.problem("9.0", "order", f"The event of {card.name} is not for {SEQ.label(power)} (see the card): "
                                               "it may be played for its CP"))
    elif power == "germany" and reg.req == CARDS.GE_AFTER_UNIFICATION and isinstance(gv.get("ie_markers"), list):
        from . import national as NAT
        if not NAT.germany_unified(gv["ie_markers"]):
            out.append(SEQ.problem("9.0", "order", f"Germany plays the event of {card.name} only once it is unified "
                                                   "(see the card): it may be played for its CP"))
    from . import events as EV
    if EV.live(game):                       # "Playable if...": what the card prints, read on the map
        from sqlalchemy.orm import object_session
        from .events_cards import requirement
        lacks = requirement(object_session(game), game, power, nid)
        if lacks:
            out.append(SEQ.problem("9.0", "order", f"The event of {card.name} cannot be played now: {lacks} (see the card). "
                                                   "It may be played for its CP"))
    if nid == "IE-061" and EFF.active(gv, "dreadnought", game.current_turn or 1):
        out.append(SEQ.problem("9.0", "order", "Ironclads cannot be used after Dreadnought (see the card): it may be "
                                               "played for its CP"))
    return out


# IE-006 Aux Armes: "Take either the French Intervention or Papal Influence card from the discard
# pile. You may play it immediately": the one card played inside another card's impulse.
AUX_ARMES = ("IE-046", "IE-070")


def may_follow(probe: Optional[dict], power: str, nid: Optional[str]) -> bool:
    o = SEQ.open_impulse(probe)
    c = (o or {}).get("card") or {}
    return bool(o and o.get("active") == power and c.get("nid") == "IE-006" and c.get("use") == "event"
                and nid in AUX_ARMES)


def home_card_problems(card, power: str, pending: List[str]) -> List[dict]:
    """A Home Card whose event is a response (the UK's Balance of Power) is no impulse, but the
    power still holding both has not chosen the one it keeps (11.2): it plays neither yet."""
    if power not in pending or not _de()._is_home(card):
        return []
    return [SEQ.problem("11.2", "order", "Choose first which Home Card you keep this turn; the other is discarded "
                                         "face down (11.2)")]


def play_problems(game, power: str, card, play_type: str, probe: Optional[dict], pending: List[str], dip_open: bool):
    """(the problems, what the play is): what a card's play meets, for the play itself, the hand and the menu."""
    from sqlalchemy.orm import object_session
    from . import responses as R
    db = object_session(game)
    playing = bool(db is not None and db.info.get(R.PLAYING))
    cl = classify(card, power, probe, play_type, playing)
    probs = card_problems(game, power, card, play_type, probe)
    if db is not None:
        probs = R.moment_problems(db, game, card, power, play_type, not cl["response"]) + probs
    if not cl["impulsive"] and not playing:
        from . import events as EV
        probs = R.waiting_problems(game) + EV.waiting_problems(game) + probs
    if cl["response"]:
        probs = home_card_problems(card, power, pending) + probs
    elif not may_follow(probe, power, card.card_natural_id):
        probs = SEQ.play_problems(probe, power, cl["use"], pending, dip_open) + probs
    return probs, cl


def _verdict(game, player, card, play_type: str, uid: Optional[int], probe: Optional[dict],
             pending: List[str], dip_open: bool):
    """(why it is refused or None, the warnings, what the play is): the one judgement of a
    card, for the play itself (check_play) and for the buttons of the hand (hand_options)."""
    probs, cl = play_problems(game, player.faction, card, play_type, probe, pending, dip_open)
    why, w = SEQ.judge(probs, game.game_variables or {}, is_moderator(game, uid))
    return why, w, cl


def hand_options(db, game, player, insts, uid: Optional[int]) -> Dict[int, dict]:
    """For a player's own hand: {instance id: {"ops": why or None, "event": why or None}}, None
    meaning the player may (the owner's request of 24 Dec 2026: IE's hand offers only what can be
    played now, as TM's does). Only where the order of play is enforced: with a warning, or off,
    every button stays. The same judgement as the play, so no button the server would take is
    hidden: a response or combat card keeps its event, whose moment is on the card and the
    server does not know (A-12, A-13). Read only."""
    if (not on(game) or player is None or player.faction not in SEQ.ORDER or is_moderator(game, uid)
            or SEQ.mode(game.game_variables or {}, "order") != "enforce"):
        return {}
    from ..common import cards as _cards
    from . import card_rules as CR
    de = _de()
    probe, pending, dip_open = sync_probe(db, game, get(game)), home_pending(db, game), diplomacy_open(db, game)
    out: Dict[int, dict] = {}
    for inst in insts:
        card = inst.card
        if card is None or inst.state != "in_hand" or inst.deck_type == "ng":
            continue
        o = {}
        for t in ("ops", "event"):
            why = _cards.play_type_problem(t, name=card.name, forced_dual=False,
                                           mandatory=de._is_mandatory(card) and not CR.ruler_for_cp(db, game, player, card),
                                           aligned_faction=None, card_type=card.card_type)
            why = why or _verdict(game, player, card, t, uid, probe, pending, dip_open)[0]
            o[t] = why.replace(SEQ.ENFORCED_TAIL, "") if why else None
        out[inst.id] = o
    return out


def prep_verdict(db, game, uid: Optional[int]):
    """The Prep Phase's discard for stability (10.4: after the deal, before the turn is played),
    once the Diplomacy is over: (why it is refused or None, the warnings)."""
    if not on(game):
        return None, []
    st = sync_probe(db, game, get(game)) or {}
    if st.get("phase") in ("prep", "diplomacy"):
        return None, []
    return SEQ.judge([SEQ.problem("10.4", "order", "The Prep Phase is over: a card is discarded for stability before "
                                                   "the Diplomacy Phase ends (10.4)")],
                     game.game_variables or {}, is_moderator(game, uid))


def sync_probe(db, game, st: Optional[dict]) -> Optional[dict]:
    """The state the next write would find, without writing (a reading: the menu, a check)."""
    if st is None:
        return None
    if st.get("turn") != (game.current_turn or 1):
        st, _d = SEQ.start_turn(st, game.current_turn or 1)
    if st.get("phase") in ("prep", "diplomacy"):
        row = _diplomacy_row(db, game)
        if row is not None and row.status != "active":
            st = SEQ.to_action(st, players(game), for_good(game))
        elif st.get("phase") == "prep":
            st = SEQ.to_diplomacy(st)
    return st


def note_play(db, game, player, inst, ctx: Optional[dict], uid, uname) -> None:
    if ctx and ctx.get("gw"):
        from . import gw_left                  # IE-7 (26.1, 27.1)
        gw_left.note_play(db, game, player, inst, ctx, uid, uname)
        return
    if not ctx or not on(game):
        return
    card = inst.card
    st = sync(db, game, uid, uname, playing=not ctx.get("response"))
    if st is None:
        return
    cp = int(card.ops_value or 0) if ctx["use"] in ("cp", "mandatory") and not ctx.get("response") else 0
    st, notes = SEQ.note_play(st, player.faction, ctx["use"], {"instance_id": inst.id, "nid": card.card_natural_id,
                                                               "name": card.name}, cp,
                              response=ctx.get("response"), impulsive=ctx.get("impulsive"))
    save(db, game, st)
    warn(db, game, uid, uname, player.faction, list(ctx.get("warnings") or []) + notes, "Impulse")
    if ctx.get("impulsive"):
        # 9.1.5: the Impulsive Ruler draws a card instead of its CP
        try:
            _de().draw_card(db, game, player, uid, uname, deck_type="main")
            log(db, game, uid, uname, "ie_seq_impulsive_ruler", {"faction": player.faction, "drawn": 1})
        except ValueError as e:
            warn(db, game, uid, uname, player.faction, [f"Impulsive Ruler: no card drawn ({e})"])
    elif not ctx.get("response") and ctx["use"] != "event" and st.get("phase") == "action":
        log(db, game, uid, uname, "ie_seq_impulse", {"faction": player.faction, "n": (st["impulse"] or {}).get("n"),
                                                     "card": card.card_natural_id, "use": ctx["use"], "cp": cp})


# ── passes ───────────────────────────────────────────────────────────────────

def check_pass(db, game, player, uid: Optional[int]) -> Optional[List[str]]:
    """Before a pass: the sequence's verdict (the cards held are deck_engine's, A-4).
    Raises ValueError when refused; otherwise the warnings to note."""
    if not on(game) or player is None or player.faction not in SEQ.ORDER:
        return None
    probe = sync_probe(db, game, get(game))
    from . import events as EV
    from . import responses as R
    probs = R.waiting_problems(game) + EV.waiting_problems(game) + SEQ.pass_problems(probe, player.faction)
    if probe and probe.get("phase") in ("prep", "diplomacy") and diplomacy_open(db, game):
        probs.append(SEQ.problem("12.0", "order", "The Diplomacy Phase is still under way (12.0)"))
    why, w = SEQ.judge(probs, game.game_variables or {}, is_moderator(game, uid))
    if why:
        raise ValueError(why)
    return w


def on_pass(db, game, player, uid, uname, warnings: Optional[List[str]] = None) -> None:
    """A pass made (once, or for good: player.passed_current_turn already set)."""
    if not on(game) or player is None or player.faction not in SEQ.ORDER:
        return
    st = sync(db, game, uid, uname, playing=True)
    if st is None or st.get("phase") != "action":
        warn(db, game, uid, uname, player.faction, warnings or [], "Pass")
        return
    st, over = SEQ.note_pass(st, player.faction, for_good(game))
    warn(db, game, uid, uname, player.faction, warnings or [], "Pass")
    if over:
        # A-5: every power passed in a row: all are passed now, so the End Phase's
        # steps (Militarism, the turn advance) open as when all pass for good
        for p in _confirmed(game):
            p.passed_current_turn = True
        db.flush()
        log(db, game, uid, uname, "ie_seq_action_over", {"turn": game.current_turn or 1, "by": "consecutive_passes"})
        st = _close_action(db, game, st, uid, uname)
    save(db, game, st)
    sync(db, game, uid, uname)


def on_unpass(db, game, player, uid, uname) -> None:
    if not on(game) or player is None or player.faction not in SEQ.ORDER:
        return
    st = sync(db, game, uid, uname)
    if st is None:
        return
    st, notes = SEQ.unpass(st, player.faction, for_good(game))
    save(db, game, st)
    for n in notes:
        log(db, game, uid, uname, "ie_seq_phase", {"phase": st.get("phase"), "turn": game.current_turn or 1,
                                                   "note": n})


def on_auto_pass(db, game, player, uid, uname) -> None:
    """The player's hand ran out (deck_engine._auto_pass_if_hand_empty): passed for
    good, its impulse skipped; the phase closes if it was the last."""
    if not on(game) or player is None or player.faction not in SEQ.ORDER:
        return
    st = get(game)
    if st and st.get("phase") == "action" and st.get("turn") == (game.current_turn or 1):
        save(db, game, SEQ.skip_if_active(st, player.faction, for_good(game)))
    sync(db, game, uid, uname)


# ── a mandatory card discarded (9.1.4, A-10) ─────────────────────────────────

def mandatory_discarded(db, game, player, inst, uid, uname) -> None:
    """A mandatory event discarded from a hand fires at once: the discarder resolves
    it as the active player. The server does it (events.py); in a game without "events" in ie_auto the
    table waits for it (pending, "Event resolved").
    Its lasting switch goes on as when it is played (games/ie/effects.py)."""
    if not on(game) or player is None or inst is None or inst.card is None:
        return
    de = _de()
    if not de._is_mandatory(inst.card):
        return
    if db.info.get("ie_ev_as"):                     # 12.13.1: given to the Ottomans, who conduct it
        player = next((p for p in game.players if p.faction == db.info["ie_ev_as"]), player)
    st = sync(db, game, uid, uname)
    if st is None:
        return
    from . import events as EV
    if EV.live(game) and EV.has_handler(inst.card.card_natural_id):
        log(db, game, uid, uname, "ie_seq_mandatory_discarded", {"faction": player.faction,
                                                                 "card_natural_id": inst.card.card_natural_id,
                                                                 "card_name": inst.card.name})
        de.ie_effect_from_card(db, game, inst.card, player.faction, game.current_turn or 1, uid, uname)
        de.ie_event_unlocks(db, game, player, inst.card, game.current_turn or 1, uid, uname)
        EV.discarded(db, game, player, inst, uid, uname)
        return
    st = SEQ.mandatory_discarded(st, player.faction, inst.card.card_natural_id, inst.card.name)
    save(db, game, st)
    log(db, game, uid, uname, "ie_seq_mandatory_discarded", {"faction": player.faction,
                                                             "card_natural_id": inst.card.card_natural_id,
                                                             "card_name": inst.card.name})
    de.ie_effect_from_card(db, game, inst.card, player.faction, game.current_turn or 1, uid, uname)


# ── the deal (IE-R20) ────────────────────────────────────────────────────────

def deal_count(db, game, player, n: int) -> int:
    """How many cards the deal gives this player. IE-R20, settled on 21 Dec 2026 as
    "extra" (the best reading of 12.0, 10.2 and 33.2, and CASTLE's behaviour before
    IE-1): the full hand on top of the card kept. "counts", a per-game switch, deals
    the hand minus the action cards kept. Only with the sequence on."""
    if not on(game) or SEQ.rules(game.game_variables or {}).get("saved_card") != "counts" or n <= 0:
        return n
    held = kept(db, game).get(player.faction, 0)
    return max(0, n - held)


# ── the moderator's switch (design 6.2) ──────────────────────────────────────

def switch_problems(db, game, turn_on: bool) -> Optional[str]:
    if game.game_type_code != "ie":
        return "Only in Imperial Elegy"
    gv = game.game_variables or {}
    if turn_on:
        if SEQ.state(gv):
            return "The sequence is on already"
        if gv.get("great_war"):
            return "The Great War has begun: its sequence comes with phase IE-7"
        if any(p.passed_current_turn for p in _confirmed(game)):
            return ("The sequence is switched on at the start of an Action Phase (design 6.2): "
                    "somebody has passed this turn already")
    elif not SEQ.state(gv):
        return "The sequence is off already"
    return None


def _so_far(db, game, st: dict) -> dict:
    """What this turn already holds in a game that ran without the sequence, for the one switched on (a table on
    turn 3, 30 Dec 2026): the CP Chains (12.14), who has industrialized (12.13) and the cards played. The board and
    the hands need nothing. The chains and the track of the players' boards rule: the journal only names the cards."""
    from ...undo_steps import live_lines
    st = dict(st, chains={}, industrialized={}, log=[])
    chained: Dict[str, list] = {}
    last: Dict[str, dict] = {}
    for e in live_lines(db, game.id, ("play_ops", "play_event", "ie_chain_added", "ie_chain_cleared",
                                      "ie_industrialization"), game.current_turn or 1):
        d = e.action_data or {}
        f = d.get("faction")
        if f not in SEQ.ORDER:
            continue
        if e.action_type in ("play_ops", "play_event"):
            last[f] = {"nid": d.get("card_natural_id"), "name": d.get("card_name")}
            st["log"].append({"player": f, "card": last[f]["nid"], "name": last[f]["name"], "n": 0,
                              "kind": "event" if e.action_type == "play_event" else "cp", "cp": 0, "outside": True})
        elif e.action_type == "ie_chain_added":
            chained.setdefault(f, []).append({"instance_id": None, **last.get(f, {"nid": "?", "name": None}), "cp": int(d.get("cp") or 0)})
        elif e.action_type == "ie_chain_cleared":
            chained.pop(f, None)
        elif int(d.get("delta") or 0) > 0:
            st["industrialized"][f] = (last.get(f) or {}).get("nid") or "?"
    for p in _confirmed(game):
        x = p.extra_state or {}
        cp, n = int(x.get("chain_cp") or 0), int(x.get("chain_count") or 0)
        cards = chained.get(p.faction) or []
        if n and (len(cards), sum(c["cp"] for c in cards)) != (n, cp):
            cards = [{"instance_id": None, "nid": "?", "name": None, "cp": cp if i == 0 else 0} for i in range(n)]
        if n:
            st["chains"][p.faction] = cards
        if not int(x.get("industrialization") or 0):          # taken back by hand
            st["industrialized"].pop(p.faction, None)
    return st


def switch(db, game, turn_on: bool, uid, uname, rules: Optional[dict] = None) -> dict:
    """The moderator switches the sequence on (it starts where the game is: in the
    Diplomacy, or at the first impulse of the Action Phase, no CP spent) or off,
    and sets the rule groups."""
    why = switch_problems(db, game, turn_on) if turn_on is not None else None
    if why:
        raise ValueError(why)
    gv = dict(game.game_variables or {})
    if rules:
        cur = dict(gv.get(SEQ.RULES_KEY) or {})
        for k, v in rules.items():
            if k == "auto":
                if not isinstance(v, list) or any(x not in SEQ.AUTO for x in v):
                    raise ValueError(f"Unknown rule setting auto={v}")
                gv[SEQ.AUTO_KEY] = [x for x in SEQ.AUTO if x in v]
                continue
            if k in SEQ.GROUPS and v in SEQ.MODES:
                cur[k] = v
            elif k == "saved_card" and v in SEQ.SAVED_CARD:
                cur[k] = v
            else:
                raise ValueError(f"Unknown rule setting {k}={v}")
        gv[SEQ.RULES_KEY] = cur
    if turn_on is True:
        # 23 Dec 2026: the groups this game never stored start in "enforce" (SEQ.NEW_RULES); the
        # ones it stored (or the moderator sends now) stay as they are
        gv[SEQ.RULES_KEY] = dict(SEQ.NEW_RULES, **(gv.get(SEQ.RULES_KEY) or {}))
        st = _so_far(db, game, SEQ.fresh(game.current_turn or 1, "diplomacy"))
        gv[SEQ.KEY] = st
        gv.setdefault(SEQ.AUTO_KEY, list(SEQ.AUTO))
        from . import negotiation as _neg       # section 11: the Ready gate comes with it
        row = _diplomacy_row(db, game)
        gv = _neg.turn_on(gv, game.current_turn or 1, row is not None and row.status == "active"
                          and bool((row.current_proposer_index or 0) or row.proposals))
    elif turn_on is False:
        gv.pop(SEQ.KEY, None)
    game.game_variables = gv
    flag_modified(game, "game_variables")
    db.flush()
    log(db, game, uid, uname, "ie_seq_switch", {"on": turn_on, "rules": SEQ.rules(gv)})
    if turn_on:
        sync(db, game, uid, uname)
    return {"on": SEQ.state(game.game_variables or {}) is not None, "rules": SEQ.rules(game.game_variables or {}),
            "auto": list((game.game_variables or {}).get(SEQ.AUTO_KEY) or [])}


def new_games_on() -> bool:
    """Whether new games start with the sequence. Not yet in production (21 Dec 2026,
    out of caution: IE games are being played there, and the exit criterion of IE-1
    is two staging games first): there a moderator switches it on, or the deploy sets
    CASTLE_IE_SEQ_NEW_GAMES=on. Everywhere else (staging, tests, local) it is on."""
    import os
    flag = os.getenv("CASTLE_IE_SEQ_NEW_GAMES", "").lower()
    if flag in ("on", "off"):
        return flag == "on"
    return os.getenv("ENVIRONMENT", "development").lower() != "production"


def new_game(gv: dict, turn: int) -> dict:
    """A game created from IE-1 on starts with the sequence (design 6.1), where
    new_games_on() says so; from 23 Dec 2026 its rule groups in SEQ.NEW_RULES ("enforce"
    but vp and gw; before, "warn", 5.6). Its first Prep is the initial deal: it starts in
    the Diplomacy."""
    gv = dict(gv or {})
    if not new_games_on():
        return gv
    if SEQ.KEY not in gv:
        gv[SEQ.KEY] = SEQ.fresh(turn, "diplomacy")
    gv.setdefault(SEQ.RULES_KEY, dict(SEQ.NEW_RULES))
    gv.setdefault(SEQ.AUTO_KEY, list(SEQ.AUTO))
    from . import negotiation as _neg           # section 11: the Diplomacy's Ready gate, as TM's
    gv.setdefault(_neg.SETTING, _neg.default_on())
    return gv


# ── whom the table waits for (section 11) ────────────────────────────────────

def waiting(db, game) -> Optional[dict]:
    """Whom the table waits for. While response cards are awaited it names nobody (responses.py)."""
    from . import responses as R
    if game is not None and game.game_type_code == "ie" and R.windows(game):
        return {"phase": "Responses", "who": [], "what": R.WAITING}
    return _waiting(db, game)


def _waiting(db, game) -> Optional[dict]:
    from . import wait_who as _ww               # the battles, the negotiation, unseated powers
    if not on(game):
        if game is None or game.game_type_code != "ie":
            return None
        from . import gw_db as _gw              # IE-7: the Great War's own sequence, where it runs
        if not _gw.on(game):
            return _ww.great_war_unstarted(game)
        gw = _gw.waiting(db, game)
        return _ww.normalise((_ww.battle(game, gw["phase"]) if gw else None) or gw, game)
    st = sync_probe(db, game, get(game))
    if st and st.get("phase") == "action":
        bw = _ww.battle(game, SEQ.PHASE_LABEL["action"])
        if bw:
            return _ww.normalise(bw, game)
    if st and st.get("phase") in ("action", "end"):
        aw = _ww.asked_apart(game, SEQ.PHASE_LABEL[st["phase"]])
        if aw:
            return _ww.normalise(aw, game)
    w = SEQ.waiting(st, home_pending(db, game), diplomacy_who(db, game), end_who(db, game),
                    _ww.negotiation(db, game))
    from . import events as _ev
    if w and st.get("phase") in ("action", "end") and (not st.get("war") or _ev.waiting(game)) and crisis_due(game):
        # 23.0: whoever is acting rolls it; once the impulses are over, whoever the moderator says
        w = dict(w, who=[SEQ.active(st)] if st["phase"] == "action" and SEQ.active(st) else ["moderator"], what=CRISIS_DUE)
    elif w and st.get("phase") == "end" and w["who"] == goals_who(db, game) \
            and not _de()._ie_militarism_missing(db, game):
        w = dict(w, what="Each power chooses its National Goal (turns 1, 3 and 5)")
    return _ww.normalise(w, game)

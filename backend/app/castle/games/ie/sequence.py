"""Imperial Elegy: the sequence of play, the impulses and the CP ledger (phase IE-1
of docs/CASTLE_IE_REGLAS_DISENO.md, sections 5.1 and 5.2). Pure: game_variables in,
game_variables out; the database side is sequence_db.py.

game_variables.ie_seq, changed only by the named transitions below:

  v           1 (the shape's version)
  turn        the game turn it is for
  phase       prep | diplomacy | action | end
  impulse     in the Action Phase (None otherwise):
                order          the powers in play, in the order of 4.3
                active         whose impulse it is now (None: nobody left)
                n              impulses taken this turn
                passed_in_row  who has passed since the last card played (A-5)
                open           True while a card's impulse is under way
                card           {instance_id, nid, name, use: cp|event|mandatory, cp} of that impulse
                cp             {total, spent, lines: [{kind, cp, note}], chain: [...], single: bool}
                once           the "once per impulse" counters (IE-2 fills them)
  chains      {power: [{instance_id, nid, cp}]} the CP Chain cards of this Action Phase (12.14)
  industrialized  {power: nid} the card played into Industrialization this turn (12.13)
  war         None, or the war declared in an impulse (war.py, IE-5); {attacker, n} alone where the table plays it
  pending     [{who, what, ...}] what the game waits for besides the impulse:
                what = "event": a discarded mandatory event to resolve (9.1.4, A-10)
  saved       {power: n} how many cards each power kept at the end of the Action Phase (A-6)
  log         [{n, player, kind, card?, cp?, out_of_order?}] this turn's impulses and passes

No hand is ever named here (P13): game_variables are public. A card appears only
once it is played face up.

The rules are grouped (design 5.6), each group off, warn or enforce per game,
game_variables.ie_rules:
  order   whose impulse it is, one card an impulse, the phases, the Home Card
          chosen before the Action Phase, the saved card (A-2 to A-7, A-14, B-6)
  cp      the CP ledger: spending more than the impulse has, the CP Chain (12.14)
          and Industrialization (12.13) limits
  influence  IE-2b (influence.py): influence and diplomacy markers, the MPIT, minor
          alliances, Austria's special actions (12.5 to 12.9, 33.4). Not in
          DEFAULT_RULES, so that new games store what they stored before; mode()
          reads it as "warn" when a game has not set it
  build   where and what a power builds (IE-2a, build.py): recruitment, fleets,
          forts, EFs, the counter mix, stacking, manpower and reserves
  vp      IE-8 (victory.py, victory_db.py): at the moments the rules score (the Great
          War's outbreak, the end of turn 7), "warn" journals the computed VP against
          the VP track, "enforce" also moves the VP markers. Not in DEFAULT_RULES either
  war     IE-5a/5c (war.py, war_db.py): declaring a war (12.17.1, 13.0 to 13.4), its aim
          and targets. Not in DEFAULT_RULES either (mode() reads "warn")
  gw      IE-7 (gw.py, gw_db.py): the crisis roll, the Great War's own rules (trenches, the
          GW actions, surrenders). Not in DEFAULT_RULES either (mode() reads "warn")
and two table settings: saved_card (IE-R20) and the prep discard window (IE-R21).
"""
import copy
from typing import Dict, Iterable, List, Optional, Tuple

ORDER = ("germany", "uk", "france", "austria", "russia", "ottoman")       # 4.3
PHASES = ("prep", "diplomacy", "action", "end")
KEY = "ie_seq"
RULES_KEY = "ie_rules"
GROUPS = ("order", "cp", "influence", "build", "vp", "move", "war", "gw")
MODES = ("off", "warn", "enforce")
VERSION = 1

# The defaults of a new game (design 5.6: each delivered group starts in "warn").
# IE-R20, settled 21 Dec 2026: "extra", the best reading of 12.0, 10.2 and 33.2 and
# what CASTLE already did, the full hand dealt on top of the card kept
# (deck_engine._auto_draw_for_players); "counts", a per-game switch, deals the hand
# size minus the cards kept.
DEFAULT_RULES = {"order": "warn", "cp": "warn", "build": "warn", "saved_card": "extra"}
# DEFAULT_RULES is also how a game READS a group it never stored (rules(), mode()): the games that
# had the sequence before 23 Dec 2026 keep reading "warn" where they stored nothing.

# From assisted to enforced (23 Dec 2026; design, "De asistido a exige"): a game created from now on,
# or whose moderator switches the sequence on from now on, STORES these groups in "enforce" (the
# groups it already stored stay as they were). "vp" stays as it is (its "enforce" writes the VP
# track, another meaning) and "gw" in "warn" (too many open questions). In "enforce" only the
# unequivocal rules are refused; a problem marked as a reading (problem(..., reading=True): it rests
# on our interpretation, an open table question or a decision not signed) only warns, as in "warn".
ENFORCED = ("order", "cp", "influence", "build", "move", "war")
NEW_RULES = dict(DEFAULT_RULES, **{g: "enforce" for g in ENFORCED})
# How many of each group's soft rules are readings, of how many (the places in games/ie/*.py that
# build a soft problem; a "when ..." reading counted as one): the moderator's panel shows it.
# tests/test_ie_enforce_defaults.py counts them again from the code and fails when they drift.
READINGS = {"order": (0, 29), "cp": (6, 18), "influence": (8, 31), "build": (11, 46), "move": (8, 24),
            "war": (34, 89), "gw": (5, 22)}

# What the server now does by itself, per game (22 Dec 2026): a game created from here on, or
# whose sequence the moderator switches on from here on, has them all; a game that already had
# the sequence (a game being played on staging) has none, and goes on as before, until its
# moderator switches one on (rules {"auto": [...]}, /ie/seq/switch).
#   end    IE-6: the End Phase by itself after the last Militarism (ports, excess armies,
#          independence...), its choices, Unstable Situation, Metternich's Legacy, the Zouaves
#   move   IE-4: the menu no longer offers to declare a move, and a build that brings land
#          units into an uncontrolled space places its pacification marker
#   war    IE-5: what a war does by itself (a naval battle that starts on entering a box
#          with enemies, the end of a war's maneuver, the peace's automatic steps)
#   gw     IE-7: what the Great War does by itself (a crisis that detonates it, the Outbreak's
#          steps, the GW cards dealt, the budgets, the turn order, the move from step to step and
#          to the next GW turn, the surrenders); without it the moderator carries it on (gw_step)
#   map    5.7 (free_edit.py): a player's hand edit of the markers the influence actions place
#          (influence, diplomacy, ally, control, MPIT, Austrian citizenship) is judged as a
#          problem of the group "influence" (warn: a journal line; enforce: refused)
#   nat    national characteristics and NG abilities the server applies (national.py): the
#          pacification at 2 CP (33.1, 33.4), the German naval limit until unification, India
#          after independence, the City of Light, the Third Republic's free CP, Napoleon's Legacy
#   events the events of the cards (events.py): the server resolves each one, asks its choices
#          and ends an impulse that has nothing left; the effects that last (card_rules.py), the
#          National Goals of the Great War's outbreak (goals.py) and the VP track (victory_db.py)
#   responses  the response and combat cards are asked for at their moment, in private (responses.py)
#   hand   what "war", "end" and "move" still left to the table (28 December 2026: war_settle.py,
#          war_extra.py, militarism.py), each with its own feature on too; a game that had those
#          before goes on as it was until the moderator adds it
AUTO_KEY = "ie_auto"
#   board  the board and its counters change only through the game's actions: a player's hand edits, dice
#          modifiers and corrections are refused, as in TM; only the moderator corrects (30 December 2026)
AUTO = ("end", "move", "war", "gw", "map", "nat", "events", "responses", "hand", "board")


def auto(gv: Optional[dict], feature: str) -> bool:
    return feature in ((gv or {}).get(AUTO_KEY) or [])


def hand(gv: Optional[dict], feature: str) -> bool:
    """What the feature left by hand is the server's in this game."""
    return auto(gv, feature) and auto(gv, "hand")


def closed(gv: Optional[dict]) -> bool:
    """Only the moderator does things by hand in this game: "board" on, with the sequence's order in "enforce" (a
    table in "warn" is told, never stopped) and the server doing all the rest by itself on the map. The Great War included."""
    return (state(gv) is not None and bool(gv.get("ie_board")) and isinstance(gv.get("ie_markers"), list)
            and all(auto(gv, x) for x in AUTO) and mode(gv, "order") == "enforce")


SAVED_CARD = ("extra", "counts")

SAVE_LIMIT = {"uk": 2}          # A-6: each player keeps 1 card, the UK 2 (British Banking, 33.2)
SAVE_LIMIT_DEFAULT = 1
CHAIN_MAX = 2                   # 12.14: at most two cards in the CP Chain
CHAIN_ACTION_MAX = 4            # 12.14: the chained CP pay one action of 4 CP at most (IE-R8 open)

# 12.1 (catalogue C-1): the CP actions and what they cost (low, high). In IE-1 the
# player declares the line; the costs only warn. IE-2 makes them real actions.
ACTIONS: Dict[str, Tuple[str, int, int]] = {
    "recruit": ("Recruitment", 1, 4),
    "naval_move": ("Naval move", 1, 1),
    "fleet": ("Fleet", 1, 3),
    "influence": ("Place influence or diplomacy", 1, 1),
    "remove_influence": ("Remove influence or diplomacy", 1, 1),
    "mpit": ("MPIT", 1, 4),
    "minor_alliance": ("Alliance with a minor power", 3, 3),
    "remove_alliance": ("Remove an alliance", 4, 4),
    "ef": ("Expeditionary force", 1, 2),
    "pacification": ("Pacification", 1, 2),          # 2 under Continental Focus / Power (33.1, 33.4)
    "fort": ("Fort", 1, 2),
    "redeploy": ("Redeploy", 1, 1),
    "rebel_battle": ("Land battle against rebels", 1, 1),
    "declare_war": ("Declare war", 1, 4),
    "austria_special": ("Austria's special action (33.4)", 3, 3),
    "event_cp": ("CP the event gave (added to the impulse)", 0, 10),
    "other": ("Other (say which)", 0, 10),
}

LABEL = {"germany": "Germany", "uk": "the UK", "france": "France", "austria": "Austria",
         "russia": "Russia", "ottoman": "the Ottoman Empire"}
PHASE_LABEL = {"prep": "Prep Phase", "diplomacy": "Diplomacy Phase", "action": "Action Phase", "end": "End Phase"}


def label(p: Optional[str]) -> str:
    return LABEL.get(p or "", p or "nobody")


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


# ── the switch and the rules ─────────────────────────────────────────────────

def state(gv: Optional[dict]) -> Optional[dict]:
    st = (gv or {}).get(KEY)
    return st if isinstance(st, dict) and st.get("v") == VERSION else None


def is_on(gv: Optional[dict]) -> bool:
    """The sequence runs in this game: it has an ie_seq, and the Great War has not
    begun (its own sequence is phase IE-7: until then the sequence stands still)."""
    return state(gv) is not None and not (gv or {}).get("great_war")


def rules(gv: Optional[dict]) -> dict:
    raw = (gv or {}).get(RULES_KEY)
    out = dict(DEFAULT_RULES)
    if isinstance(raw, dict):
        for g in GROUPS:
            if raw.get(g) in MODES:
                out[g] = raw[g]
        if raw.get("saved_card") in SAVED_CARD:
            out["saved_card"] = raw["saved_card"]
    return out


def mode(gv: Optional[dict], group: str) -> str:
    return rules(gv).get(group, "warn")


def save_limit(power: str) -> int:
    return SAVE_LIMIT.get(power, SAVE_LIMIT_DEFAULT)


# ── problems: {rule, group, severity: hard | soft, msg, reading?} ────────────

def problem(rule: str, group: str, msg: str, hard: bool = False, reading: bool = False) -> dict:
    """A problem of a play. hard: what cannot physically be done, always refused. Soft: a rule,
    judged by its group's mode. reading (soft only): the rule rests on our reading (an open table
    question in docs/CASTLE_IE_PREGUNTAS_MESA.md, a decision of section 8 not signed, a READING in
    the code, a card exception not modelled): it warns even in "enforce", and is never refused."""
    out = {"rule": rule, "group": group, "severity": "hard" if hard else "soft", "msg": msg}
    if reading and not hard:
        out["reading"] = True
    return out


# What a player reads after a refused rule of a group in "enforce" (P9): the way round it.
ENFORCED_TAIL = " · Enforced rule: if the table rules otherwise, the moderator does it by hand"


def judge(problems: Iterable[dict], gv: Optional[dict], moderator: bool = False) -> Tuple[Optional[str], List[str]]:
    """(why it is refused, or None; the warnings to note). Hard problems are always
    refused. A soft one is refused only in "enforce", never for the moderator (P9: the
    moderator does it by hand, and the journal says so) and never when it is a reading
    (it is noted, as in "warn"); in "warn" it is noted; in "off" nothing. A refusal of a
    soft rule ends with ENFORCED_TAIL, the way round it."""
    refuse, warnings = None, []
    for p in problems or []:
        m = mode(gv, p.get("group") or "order")
        if p.get("severity") == "hard":
            refuse = refuse or p["msg"]
        elif m == "off":
            continue
        elif m == "enforce" and not moderator and not p.get("reading"):
            refuse = refuse or p["msg"] + ENFORCED_TAIL
        else:
            warnings.append(p["msg"])
    return refuse, warnings


def notes(problems: Iterable[dict], gv: Optional[dict]) -> List[str]:
    """What happened already and cannot be refused (P3: a consequence, e.g. the cards kept when
    the Action Phase closes): every soft problem of a group not "off", whatever its mode."""
    return [p["msg"] for p in problems or [] if p.get("severity") == "hard"
            or mode(gv, p.get("group") or "order") != "off"]


# ── the order of the impulses (4.3) ──────────────────────────────────────────

def order_of(players: Iterable[str]) -> List[str]:
    ps = set(players)
    return [p for p in ORDER if p in ps]


def next_after(order: List[str], player: Optional[str], skip: Iterable[str] = ()) -> Optional[str]:
    """The next power in impulse order after player (None: from the first) that is
    not skipped (passed for good)."""
    skip = set(skip)
    if not order:
        return None
    start = order.index(player) + 1 if player in order else 0
    for k in range(len(order)):
        p = order[(start + k) % len(order)]
        if p not in skip:
            return p
    return None


def next_after_war(order: List[str], declarer: str, skip: Iterable[str] = ()) -> Optional[str]:
    """IE-R19, whose impulse follows a war. The rules do not say it outright (12.17:
    wars are "mini turns within a normal game turn, with play resuming normally
    once the war ends"). The most reasonable reading, STILL TO BE CONFIRMED WITH THE
    TABLE: the player after the one who declared it, the declaration having been
    the declarer's impulse; and the war breaks any run of consecutive passes
    (cleanup, boundary "war"). This is the one place that decides who follows."""
    return next_after(order, declarer, skip)


# ── building and the boundaries ──────────────────────────────────────────────

def fresh(turn: int, phase: str = "prep") -> dict:
    return {"v": VERSION, "turn": int(turn), "phase": phase, "impulse": None, "chains": {},
            "industrialized": {}, "war": None, "pending": [], "saved": {}, "log": []}


# P8: what each boundary clears, in one place, applied by cleanup() on every path
# (the impulse ended by its player or by the next card, the Action Phase closed by
# the passes or by the moderator's advance, the turn advanced, a war ended). The
# database side runs its own half (sequence_db.cleanup: the chains in the players'
# CP Chain counters, 12.14).
BOUNDARIES = {
    "impulse": ("the impulse's card and CP: CP not spent are lost (5.2)",),
    "war": ("the war marker; the next impulse is IE-R19's",),
    "action": ("an impulse left open is closed", "the CP Chain cards are discarded (12.14)",
               "the cards each player keeps are counted (A-6)"),
    "turn": ("this turn's impulses and passes", "the Industrialization card of the turn (12.13)",
             "the events still waiting (they belonged to the turn)", "the cards kept last turn"),
}


def _drop_war(st: dict) -> None:
    """IE-5: a war run by the server (war.py) ended by hand before its peace: archived as
    such, and its choices still open dropped (their ids start with "war")."""
    w = st.get("war")
    if isinstance(w, dict) and w.get("stage") and w.get("stage") != "over":
        st.setdefault("wars_done", []).append({"id": w.get("id"), "attacker": w.get("attacker"),
                                               "defender": w.get("defender"), "aim": w.get("aim"),
                                               "targets": w.get("targets"), "sides": w.get("sides"),
                                               "by_hand": True, "stage": w.get("stage"), "turn": st.get("turn")})
    if st.get("pending"):
        st["pending"] = [p for p in st["pending"] if not str(p.get("id") or "").startswith("war")]


def cleanup(st: dict, boundary: str) -> Tuple[dict, List[str]]:
    """Clear what ends at this boundary: (new state, what was cleared, for the journal)."""
    if boundary not in BOUNDARIES:
        raise ValueError(f"unknown boundary {boundary}")
    st = copy.deepcopy(st)
    done: List[str] = []
    imp = st.get("impulse") or None
    if boundary in ("impulse", "action", "war") and imp and imp.get("open"):
        left = cp_left(st)
        if left:
            done.append(f"{label(imp.get('active'))} lost {left} CP not spent")
        _close_into_log(st)
    if boundary in ("war", "action"):
        _drop_war(st)
    if boundary == "war":
        st["war"] = None
        if st.get("impulse"):
            st["impulse"]["passed_in_row"] = []      # IE-R19: a war breaks any run of consecutive passes
    if boundary == "action":
        chained = {p: list(c) for p, c in (st.get("chains") or {}).items() if c}
        if chained:
            done.append("CP Chain cards discarded: " + ", ".join(f"{label(p)} {len(c)}" for p, c in chained.items()))
        st["chains"] = {}
        st["war"] = None
    if boundary == "turn":
        st["log"] = []
        st["industrialized"] = {}
        st["chains"] = {}
        st["pending"] = []
        st["saved"] = {}
        st["war"] = None
        st["impulse"] = None
    return st, done


def _close_into_log(st: dict) -> None:
    imp = st["impulse"]
    if not imp or not imp.get("open"):
        return
    led = imp.get("cp") or {}
    for e in reversed(st.get("log") or []):
        if e.get("n") == imp.get("n") and e.get("kind") in ("cp", "event", "mandatory"):
            e["spent"] = int(led.get("spent") or 0)
            e["total"] = int(led.get("total") or 0)
            break
    imp["open"] = False
    imp["card"] = None
    imp["cp"] = None
    imp["once"] = {}


def start_turn(st: Optional[dict], turn: int) -> Tuple[dict, List[str]]:
    """A new turn: its Prep Phase (10.0), the turn's state cleared."""
    st = st or fresh(turn)
    st, done = cleanup(st, "turn")
    st["turn"] = int(turn)
    st["phase"] = "prep"
    return st, done


def to_diplomacy(st: dict) -> dict:
    st = copy.deepcopy(st)
    st["phase"] = "diplomacy"
    st["impulse"] = None
    return st


def to_action(st: dict, players: Iterable[str], for_good: Iterable[str] = ()) -> dict:
    """The Action Phase begins (12.0): the first impulse is the first power in
    the order of 4.3 that has not passed."""
    st = copy.deepcopy(st)
    order = order_of(players)
    st["phase"] = "action"
    st["impulse"] = {"order": order, "active": next_after(order, None, for_good), "n": 0,
                     "passed_in_row": [], "open": False, "card": None, "cp": None, "once": {}}
    return st


def to_end(st: dict, kept: Optional[Dict[str, int]] = None) -> Tuple[dict, List[str]]:
    """The Action Phase is over: its boundary's cleanup, then the End Phase (20.0).
    kept: the cards each power keeps (counted by the database side, A-6)."""
    st, done = cleanup(st, "action")
    st["phase"] = "end"
    if st.get("impulse"):
        st["impulse"]["active"] = None
    st["saved"] = {p: int(n) for p, n in (kept or {}).items() if int(n)}
    return st, done


def saved_problems(kept: Dict[str, int], forbidden: Optional[Dict[str, int]] = None) -> List[dict]:
    """A-6 (12.0, 33.2): each player may hold 1 card (the UK 2) for the next turn,
    never a home card or a mandatory event. Passing already asks for it
    (deck_engine.validate_end_turn); a card received after passing can leave more.
    forbidden: the home cards and mandatory events each power still holds."""
    out = []
    for p, n in sorted((forbidden or {}).items(), key=lambda x: ORDER.index(x[0]) if x[0] in ORDER else 9):
        if n:
            out.append(problem("12.0", "order", f"{_cap(label(p))} still holds {n} home card or mandatory event"
                                                f"{'s' if n != 1 else ''} at the end of the Action Phase: they are "
                                                "never kept for the next turn (12.0)"))
    for p, n in sorted(kept.items(), key=lambda x: ORDER.index(x[0]) if x[0] in ORDER else 9):
        lim = save_limit(p)
        if n > lim:
            out.append(problem("12.0", "order", f"{_cap(label(p))} keeps {n} cards for the next turn; "
                                                f"{'the UK keeps 2' if p == 'uk' else 'a player keeps 1'} (12.0, 33.2)"))
    return out


# ── whose impulse ────────────────────────────────────────────────────────────

def active(st: Optional[dict]) -> Optional[str]:
    imp = (st or {}).get("impulse") or {}
    return imp.get("active")


def open_impulse(st: Optional[dict]) -> Optional[dict]:
    imp = (st or {}).get("impulse") or {}
    return imp if imp.get("open") else None


def cp_left(st: Optional[dict]) -> int:
    imp = open_impulse(st)
    if not imp:
        return 0
    led = imp.get("cp") or {}
    return max(0, int(led.get("total") or 0) - int(led.get("spent") or 0))


def play_problems(st: Optional[dict], power: str, use: str, home_pending: Iterable[str] = (),
                  diplomacy_open: bool = False) -> List[dict]:
    """Why this power may not take an impulse with a card now (a card for CP, for
    its event, or a mandatory event). Response and combat cards played out of turn
    are not asked (A-13, A-12: their windows are later phases)."""
    out: List[dict] = []
    if not st:
        return out
    ph = st.get("phase")
    if ph != "action":
        if ph in ("prep", "diplomacy") and diplomacy_open:
            out.append(problem("12.0", "order", "The Diplomacy Phase is still under way: the impulses begin "
                                                "in the Action Phase (2.1, 12.0)"))
        elif ph == "end":
            out.append(problem("12.0", "order", "The Action Phase is over: every player has passed (12.0)"))
        return out
    hp = [p for p in order_of(home_pending)]
    if hp:
        out.append(problem("11.2", "order", "Every player chooses a Home Card before the Action Phase (11.2); "
                                            "still to choose: " + ", ".join(label(p) for p in hp)))
    if st.get("war"):
        out.append(problem("12.17.2", "order", f"{_cap(label(st['war'].get('attacker')))}'s war is under way: "
                                               "normal play resumes when it is over (12.17.2)"))
    imp = st.get("impulse") or {}
    o = open_impulse(st)
    if o and imp.get("active") != power:
        out.append(problem("12.0", "order", f"{_cap(label(imp.get('active')))}'s impulse is still under way "
                                            "(one card an impulse, 12.0)"))
    elif o:
        out.append(problem("12.0", "order", "Your impulse is under way: one card an impulse (12.0). End it first"))
    elif imp.get("active") and imp.get("active") != power:
        out.append(problem("4.3", "order", f"It is {label(imp.get('active'))}'s impulse, not yours "
                                           "(4.3: Germany, the UK, France, Austria, Russia, the Ottoman Empire)"))
    elif not imp.get("active"):
        out.append(problem("12.0", "order", "Nobody's impulse is due: every player has passed (12.0)"))
    return out


def pass_problems(st: Optional[dict], power: str) -> List[dict]:
    """Why this power may not pass now (the cards it holds are deck_engine's, A-4)."""
    out: List[dict] = []
    if not st or st.get("phase") != "action":
        return out
    imp = st.get("impulse") or {}
    o = open_impulse(st)
    if o and imp.get("active") == power:
        out.append(problem("12.0", "order", "Your impulse is under way: end it; a pass is an impulse of its own (12.0)"))
    elif o:
        out.append(problem("12.0", "order", f"{_cap(label(imp.get('active')))}'s impulse is still under way"))
    elif imp.get("active") and imp.get("active") != power:
        out.append(problem("4.3", "order", f"It is {label(imp.get('active'))}'s impulse, not yours (4.3)"))
    return out


def note_play(st: dict, power: str, use: str, card: dict, cp: int, response: bool = False,
              impulsive: bool = False) -> Tuple[dict, List[str]]:
    """A card played: an impulse (use cp | event | mandatory; a mandatory event gives
    its event then its CP, 9.1.4), or a card out of the impulses (a response or
    combat card, the Impulsive Ruler: no impulse, no CP). Returns the new state and
    what the journal should say about an impulse left open."""
    st = copy.deepcopy(st)
    st.setdefault("log", [])
    notes: List[str] = []
    entry = {"player": power, "card": card.get("nid"), "name": card.get("name")}
    if response or impulsive:
        st["log"].append(dict(entry, n=(st.get("impulse") or {}).get("n", 0),
                              kind="impulsive_ruler" if impulsive else "response"))
        return st, notes
    imp = st.get("impulse")
    if st.get("phase") != "action" or not imp:
        # out of the Action Phase (the warning was noted): recorded, no impulse
        st["log"].append(dict(entry, n=(imp or {}).get("n", 0), kind=use, cp=int(cp), outside=True))
        return st, notes
    if imp.get("open"):
        left = cp_left(st)
        if left:
            notes.append(f"{_cap(label(imp.get('active')))}'s impulse closed by the next card: {left} CP not spent lost")
        _close_into_log(st)
        imp = st["impulse"]
    out_of_order = imp.get("active") != power
    imp["n"] = int(imp.get("n") or 0) + 1
    imp["active"] = power
    imp["open"] = True
    imp["passed_in_row"] = []
    imp["card"] = {"instance_id": card.get("instance_id"), "nid": card.get("nid"), "name": card.get("name"),
                   "use": use, "cp": int(cp)}
    imp["cp"] = {"total": int(cp), "spent": 0, "lines": [], "chain": [], "single": False}
    imp["once"] = {}
    st["log"].append(dict(entry, n=imp["n"], kind=use, cp=int(cp), **({"out_of_order": True} if out_of_order else {})))
    return st, notes


def end_impulse_problems(st: Optional[dict], power: str) -> List[dict]:
    o = open_impulse(st)
    if not o or (st.get("impulse") or {}).get("active") != power:
        return [problem("12.0", "order", f"{_cap(label(power))} has no impulse under way to end", hard=True)]
    return []


def end_impulse(st: dict, power: str, skip: Iterable[str] = ()) -> Tuple[dict, List[str]]:
    """The player ends the impulse ("End impulse", 5.2): CP not spent are lost; the
    next power in order is up."""
    if end_impulse_problems(st, power):
        raise ValueError(end_impulse_problems(st, power)[0]["msg"])
    st, done = cleanup(st, "impulse")
    imp = st["impulse"]
    imp["active"] = next_after(imp.get("order") or [], power, skip)
    return st, done


def note_pass(st: dict, power: str, for_good: Iterable[str]) -> Tuple[dict, bool]:
    """A pass (12.0): an impulse of its own. for_good: the powers passed for the
    rest of the phase (CASTLE's "Pass"; skipped, counted as passing), after this
    one. Returns (new state, the Action Phase is over: everyone passed in a row,
    A-5)."""
    st = copy.deepcopy(st)
    for_good = set(for_good)
    imp = st.get("impulse")
    st.setdefault("log", [])
    if st.get("phase") != "action" or not imp:
        st["log"].append({"n": (imp or {}).get("n", 0), "player": power, "kind": "pass", "outside": True})
        return st, False
    if imp.get("open") and imp.get("active") == power:
        _close_into_log(st)
        imp = st["impulse"]
    out_of_order = imp.get("active") not in (None, power)
    imp["n"] = int(imp.get("n") or 0) + 1
    if power not in imp.setdefault("passed_in_row", []):
        imp["passed_in_row"].append(power)
    st["log"].append({"n": imp["n"], "player": power, "kind": "pass_for_good" if power in for_good else "pass",
                      **({"out_of_order": True} if out_of_order else {})})
    if not imp.get("open"):
        imp["active"] = next_after(imp.get("order") or [], power, for_good)
    return st, everyone_passed(st, for_good)


def everyone_passed(st: Optional[dict], for_good: Iterable[str]) -> bool:
    """A-5: every power has passed in consecutive impulses (since the last card
    played); a power passed for good counts as passing."""
    imp = (st or {}).get("impulse") or {}
    order = imp.get("order") or []
    if not order or imp.get("open"):
        return False
    return set(order) <= set(imp.get("passed_in_row") or []) | set(for_good)


def unpass(st: dict, power: str, for_good: Iterable[str]) -> Tuple[dict, List[str]]:
    """A power takes back its pass (CASTLE's Resume): back in the order; if nobody
    was left, or the Action Phase had closed, the impulse is its."""
    st = copy.deepcopy(st)
    notes = []
    if st.get("phase") == "end":
        st["phase"] = "action"
        notes.append(f"the Action Phase reopened: {label(power)} takes back its pass")
    imp = st.get("impulse")
    if st.get("phase") != "action":
        return st, notes
    if not imp:
        st = to_action(st, ORDER, for_good)
        imp = st["impulse"]
    imp["passed_in_row"] = [p for p in imp.get("passed_in_row") or [] if p != power]
    if not imp.get("active"):
        imp["active"] = power
    return st, notes


def skip_if_active(st: dict, power: str, for_good: Iterable[str]) -> dict:
    """A power passed for good without passing in its impulse (its hand ran out):
    if the impulse was its, the next one's."""
    imp = (st or {}).get("impulse")
    if not imp or imp.get("open") or imp.get("active") != power:
        return st
    st = copy.deepcopy(st)
    st["impulse"]["active"] = next_after(st["impulse"].get("order") or [], power, for_good)
    return st


# ── the CP ledger (5.2): IE-1 records what the player declares ───────────────

def _ledger_problems(st: Optional[dict], power: str) -> List[dict]:
    o = open_impulse(st)
    if not o or o.get("active") != power:
        return [problem("12.1", "cp", f"{_cap(label(power))} has no impulse under way: CP are spent in your own "
                                      "impulse, after its card (12.1)", hard=True)]
    return []


def _action_name(kind: str) -> str:
    return ACTIONS[kind][0].split(" (")[0].lower() if kind in ACTIONS else kind


def spend_problems(st: Optional[dict], power: str, kind: str, cp: int) -> List[dict]:
    out = _ledger_problems(st, power)
    if kind not in ACTIONS:
        return out + [problem("12.1", "cp", "Unknown action", hard=True)]
    try:
        cp = int(cp)
    except (TypeError, ValueError):
        return out + [problem("12.1", "cp", "How many CP?", hard=True)]
    if cp < 0 or cp > 10:
        return out + [problem("12.1", "cp", "Between 0 and 10 CP", hard=True)]
    if out:
        return out
    name, lo, hi = ACTIONS[kind]
    led = open_impulse(st)["cp"]
    if kind == "event_cp":
        if (open_impulse(st).get("card") or {}).get("use") not in ("event", "mandatory"):
            out.append(problem("9.0", "cp", "Only an event gives CP: this card was played for its CP"))
        return out
    if kind == "austria_special" and power != "austria":
        out.append(problem("33.4", "cp", "Only Austria-Hungary takes its special action (33.4)"))
    if kind != "other" and not lo <= cp <= hi:
        # a reading for a recruit (Naval Arms Race's discount, question 6) and a declaration (the cards)
        out.append(problem("12.1", "cp", f"{name} costs {lo if lo == hi else f'{lo} to {hi}'} CP, not {cp} (12.1)",
                           reading=kind in ("recruit", "declare_war")))
    if int(led.get("spent") or 0) + cp > int(led.get("total") or 0):
        out.append(problem("12.1", "cp", f"{_cap(label(power))} spends {int(led.get('spent') or 0) + cp} CP in an "
                                         f"impulse that has {int(led.get('total') or 0)} (12.1)"))
    only = led.get("only")
    if only and kind not in only and kind != "other":
        # the CP an event gives for some actions only (events.give_cp)
        out.append(problem("9.0", "cp", f"The CP of this event are for {', '.join(_action_name(k) for k in only)}"))
    if led.get("single"):
        if any(ln.get("kind") not in ("chain_in",) for ln in led.get("lines") or []):
            out.append(problem("12.14", "cp", "CP from the CP Chain pay a single action (12.14)", reading=True))
        if cp > CHAIN_ACTION_MAX:
            out.append(problem("12.14", "cp", f"An action paid with the CP Chain costs {CHAIN_ACTION_MAX} CP at most "
                                              "(12.14; IE-R8: the whole action counted)", reading=True))
    return out


def spend(st: dict, power: str, kind: str, cp: int, note: str = "") -> Tuple[dict, dict]:
    """A line of the ledger: the player says what the CP paid for. Hard problems
    raise; soft ones are the caller's to judge (spend_problems)."""
    hard = [p for p in spend_problems(st, power, kind, cp) if p["severity"] == "hard"]
    if hard:
        raise ValueError(hard[0]["msg"])
    st = copy.deepcopy(st)
    led = st["impulse"]["cp"]
    cp = int(cp)
    line = {"kind": kind, "cp": cp, "note": (note or "")[:120]}
    if kind == "event_cp":
        led["total"] = int(led.get("total") or 0) + cp
    else:
        led["spent"] = int(led.get("spent") or 0) + cp
    led.setdefault("lines", []).append(line)
    if kind == "declare_war":
        st["war"] = {"attacker": power, "n": st["impulse"].get("n")}
        st["impulse"]["passed_in_row"] = []          # IE-R19: a war breaks any run of consecutive passes
    return st, line


def chain_problems(st: Optional[dict], power: str) -> List[dict]:
    """12.14: the impulse's card goes into the CP Chain, its CP kept for later."""
    out = _ledger_problems(st, power)
    if out:
        return out
    o = open_impulse(st)
    card, led = o.get("card") or {}, o.get("cp") or {}
    if card.get("use") == "event":
        out.append(problem("12.14", "cp", "A card played for its event has no CP to chain (9.0)", hard=True))
    if int(led.get("spent") or 0) or led.get("lines"):
        out.append(problem("12.14", "cp", "The card's CP have been spent already: a chained card keeps all of them"))
    if led.get("chain"):
        out.append(problem("12.14", "cp", "This impulse spends the CP Chain: it cannot add to it", reading=True))
    if len((st.get("chains") or {}).get(power) or []) >= CHAIN_MAX:
        out.append(problem("12.14", "cp", f"At most {CHAIN_MAX} cards in the CP Chain (12.14)"))
    return out


def chain(st: dict, power: str) -> Tuple[dict, int]:
    hard = [p for p in chain_problems(st, power) if p["severity"] == "hard"]
    if hard:
        raise ValueError(hard[0]["msg"])
    st = copy.deepcopy(st)
    imp = st["impulse"]
    card, led = imp["card"], imp["cp"]
    cp = max(0, int(led.get("total") or 0) - int(led.get("spent") or 0))
    led["spent"] = int(led.get("spent") or 0) + cp
    led.setdefault("lines", []).append({"kind": "chain_out", "cp": cp, "note": ""})
    st.setdefault("chains", {}).setdefault(power, []).append(
        {"instance_id": card.get("instance_id"), "nid": card.get("nid"), "cp": cp})
    return st, cp


def use_chain_problems(st: Optional[dict], power: str) -> List[dict]:
    out = _ledger_problems(st, power)
    if out:
        return out
    if not (st.get("chains") or {}).get(power):
        return [problem("12.14", "cp", "Your CP Chain is empty", hard=True)]
    led = open_impulse(st).get("cp") or {}
    if led.get("chain"):
        return [problem("12.14", "cp", "This impulse spends the CP Chain already", hard=True)]
    if (open_impulse(st).get("card") or {}).get("use") == "event":
        out.append(problem("12.14", "cp", "The CP Chain is spent with a card played for CP (12.14)", reading=True))
    if any(ln.get("kind") == "chain_out" for ln in led.get("lines") or []):
        out.append(problem("12.14", "cp", "This impulse's card went into the CP Chain", reading=True))
    if any(ln.get("kind") == "industrialize" for ln in led.get("lines") or []):
        out.append(problem("12.14", "cp", "The CP Chain never pays for Industrialization (12.14)"))
    return out


def use_chain(st: dict, power: str) -> Tuple[dict, int]:
    """The chained cards' CP join the impulse's, for one action (12.14)."""
    hard = [p for p in use_chain_problems(st, power) if p["severity"] == "hard"]
    if hard:
        raise ValueError(hard[0]["msg"])
    st = copy.deepcopy(st)
    cards = st["chains"].pop(power)
    cp = sum(int(c.get("cp") or 0) for c in cards)
    led = st["impulse"]["cp"]
    led["total"] = int(led.get("total") or 0) + cp
    led["chain"] = cards
    led["single"] = True
    led.setdefault("lines", []).append({"kind": "chain_in", "cp": cp, "note": ""})
    return st, cp


def industrialize_problems(st: Optional[dict], power: str) -> List[dict]:
    """12.13: one card a turn, face up, any CP; chained cards never."""
    out = _ledger_problems(st, power)
    if out:
        return out
    o = open_impulse(st)
    card, led = o.get("card") or {}, o.get("cp") or {}
    if card.get("use") == "event":
        out.append(problem("12.13", "cp", "A card played for its event (not a mandatory one) gives no CP to "
                                          "Industrialization (9.0)", hard=True))
    if led.get("chain"):
        out.append(problem("12.14", "cp", "The CP Chain never pays for Industrialization (12.14)"))
    if int(led.get("spent") or 0) or any(ln.get("kind") != "event_cp" for ln in led.get("lines") or []):
        out.append(problem("12.13", "cp", "Industrialization takes the whole card: its CP are spent already (12.13)"))
    if (st.get("industrialized") or {}).get(power):
        out.append(problem("12.13", "cp", "One card a turn goes into Industrialization (12.13)"))
    if power == "ottoman" and card.get("nid") not in ("IE-011", "IE-027"):      # IE-027: "including OT"
        out.append(problem("12.13.1", "cp", "The Ottoman Empire industrializes through Modernization (12.13.1)"))
    return out


def industrialize(st: dict, power: str) -> Tuple[dict, int]:
    hard = [p for p in industrialize_problems(st, power) if p["severity"] == "hard"]
    if hard:
        raise ValueError(hard[0]["msg"])
    st = copy.deepcopy(st)
    imp = st["impulse"]
    led = imp["cp"]
    cp = max(0, int(led.get("total") or 0) - int(led.get("spent") or 0))
    led["spent"] = int(led.get("spent") or 0) + cp
    led.setdefault("lines", []).append({"kind": "industrialize", "cp": cp, "note": ""})
    st.setdefault("industrialized", {})[power] = (imp.get("card") or {}).get("nid") or "?"
    return st, cp


# ── wars (IE-5): only their place in the sequence ────────────────────────────

def war_over_problems(st: Optional[dict]) -> List[dict]:
    if not (st or {}).get("war"):
        return [problem("12.17.2", "order", "No war is under way", hard=True)]
    return []


def war_over(st: dict, for_good: Iterable[str]) -> Tuple[dict, List[str]]:
    """The war declared in an impulse is over (where the server does not run it, IE-5): the
    declarer's impulse ends and play resumes with next_after_war (IE-R19)."""
    if war_over_problems(st):
        raise ValueError("No war is under way")
    declarer = st["war"].get("attacker")
    st, done = cleanup(st, "war")
    imp = st.get("impulse")
    if imp:
        imp["active"] = next_after_war(imp.get("order") or [], declarer, for_good)
    return st, done


# ── a discarded mandatory event (9.1.4, A-10) ────────────────────────────────

def mandatory_discarded(st: dict, power: str, nid: str, name: str) -> dict:
    """It fires at once; the player who discarded it resolves it as the active
    player. Two in one impulse are resolved in turn order."""
    st = copy.deepcopy(st)
    pend = list(st.get("pending") or [])
    pend.append({"who": power, "what": "event", "card": nid, "name": name})
    events = sorted((p for p in pend if p.get("what") == "event"),
                    key=lambda p: ORDER.index(p["who"]) if p["who"] in ORDER else 9)
    st["pending"] = events + [p for p in pend if p.get("what") != "event"]
    return st


def event_resolved_problems(st: Optional[dict], power: str, nid: Optional[str] = None) -> List[dict]:
    mine = [p for p in (st or {}).get("pending") or [] if p.get("what") == "event" and p.get("who") == power
            and (nid is None or p.get("card") == nid)]
    if not mine:
        return [problem("9.1.4", "order", "No discarded mandatory event of yours waits", hard=True)]
    first = next((p for p in (st or {}).get("pending") or [] if p.get("what") == "event"), None)
    if first and first.get("who") != power:
        return [problem("9.1.4", "order", f"{_cap(label(first['who']))}'s event is resolved first (turn order, 9.1.4)")]
    return []


def event_resolved(st: dict, power: str, nid: Optional[str] = None) -> dict:
    st = copy.deepcopy(st)
    pend = list(st.get("pending") or [])
    i = next((k for k, p in enumerate(pend) if p.get("what") == "event" and p.get("who") == power
              and (nid is None or p.get("card") == nid)), None)
    if i is not None:
        pend.pop(i)
    st["pending"] = pend
    return st


# ── whom the table waits for (section 11, castle/waits.py) ────────────────────

def waiting(st: Optional[dict], home_pending: Iterable[str] = (), diplomacy_who: Optional[str] = None,
            end_who: Iterable[str] = (), negotiation: Optional[dict] = None) -> Optional[dict]:
    """{"phase", "who", "what"}: never a state with nobody to wait for (section 9),
    unless the turn is the moderator's to advance. negotiation: the Diplomacy's Ready gate
    still holding the announcements (negotiation.waiting: the players not Ready yet)."""
    if not st:
        return None
    ph = st.get("phase")
    title = PHASE_LABEL.get(ph, ph or "")
    ev = [p for p in st.get("pending") or [] if p.get("what") == "event"]
    if ev:
        e = ev[0]
        return {"phase": title, "who": [e["who"]],
                "what": f"{_cap(label(e['who']))} resolves the mandatory event it discarded ({e.get('card')}, 9.1.4)"}
    # IE-6 (end_steps.py): a choice the server cannot make for a player or the moderator. One
    # that does not hold the game up (Metternich's Legacy while the impulses go on) is waited
    # for only where the moderator would be
    ch = [p for p in st.get("pending") or [] if p.get("what") == "choice"]
    first = _choices_waiting([p for p in ch if p.get("blocking", True)], title)
    if first:
        return first
    late = _choices_waiting(ch, title)
    if ph in ("prep", "diplomacy"):
        if negotiation and negotiation.get("who"):
            return dict(negotiation)
        if diplomacy_who:
            return {"phase": "Diplomacy Phase", "who": [diplomacy_who],
                    "what": f"{_cap(label(diplomacy_who))} announces its card draws (11.1)"}
        return late or {"phase": title, "who": ["moderator"], "what": "The Diplomacy Phase closes (11.0)"}
    if ph == "action":
        hp = order_of(home_pending)
        if hp:
            return {"phase": "Home Cards", "who": hp, "what": "Each player chooses its Home Card (11.2)"}
        from .war_moves import waiting as _war_waiting       # IE-5b: a war in its maneuver
        ww = _war_waiting(st)
        if ww:
            return ww
        if st.get("war"):
            from . import war as _war          # IE-5: a war run by the server waits for whom its stage names
            ww = _war.waiting(st["war"], title)
            if ww:
                return ww
            return {"phase": title, "who": ["moderator"],
                    "what": f"{_cap(label(st['war'].get('attacker')))}'s war, played by hand (12.17.2)"}
        imp = st.get("impulse") or {}
        a = imp.get("active")
        if a:
            what = f"{_cap(label(a))}'s impulse"
            if imp.get("open"):
                what = f"{_cap(label(a))} spends the impulse's CP"
                if not cp_left(st):
                    what = (f"{_cap(label(a))} carries out its event, then ends the impulse"
                            if (imp.get("card") or {}).get("use") == "event"
                            else f"{_cap(label(a))} has no CP left: it ends the impulse")
            return {"phase": title, "who": [a], "what": what}
        return late or {"phase": title, "who": ["moderator"], "what": "Every player has passed"}
    if ph == "end":
        ew = order_of(end_who)
        if ew:
            return {"phase": title, "who": ew, "what": "Each power chooses its Militarism (20.1)"}
        return late or {"phase": title, "who": ["moderator"], "what": "The End Phase steps and the turn advance (20.0)"}
    return None


def _choices_waiting(ch: List[dict], title: str) -> Optional[dict]:
    if not ch:
        return None
    # a choice of a power nobody plays (Italy, a minor) is the moderator's to answer
    who = order_of(p.get("who") for p in ch) + (["moderator"] if any(p.get("who") not in ORDER for p in ch) else [])
    return {"phase": title, "who": who,
            "what": ch[0].get("msg") if len(ch) == 1 else f"{len(ch)} choices: {ch[0].get('msg')}; ..."}


def public_view(st: Optional[dict]) -> Optional[dict]:
    """What any player may read of the sequence (all of it: no hand is ever in it)."""
    return copy.deepcopy(st) if st else None

"""TM impulses (11.0), apart from the database (Phase 2, PR 9a;
docs/CASTLE_FASE2_DISENO.md section 16). In "warn" mode: the server keeps whose
impulse it is and says when someone else plays, without refusing.

game_variables.tm_impulse = {
  turn        the turn it is for (a new turn starts again from the first);
  n           impulses taken this turn;
  current     the player whose impulse it is now (None: nobody left);
  log         [{n, player, kind ('ops' | 'event' | 'pass'), card, cp, out_of_order}];
              a kind 'granted': the CP an event gives a player who did not play it (TM-033,
              TM-079), on top of the impulse it was played in until that player ends them (grant_cp);
  passes      passes in a row (11.0: all four in a row end the phase; the table's
              own end, every player passed, is kept as it is);
}

The order (3.1): Muslim, Portugal, Spain, France. A player who has passed (and not
taken it back) is skipped, as the table plays: in the rulebook he would pass again.
A Response or Combat card played by someone whose impulse it is not is not an
impulse: those cards are played out of turn (11.0, 6.1).
"""
from typing import List, Optional, Tuple

ORDER = ("muslim", "portugal", "spain", "france")
MANDATORY_CP = 3                      # 6.1: a Mandatory Event gives 3 CP after it
WITCHCRAFT_CP = 2                     # TM-062: the cancelled impulse gives just 2 CP


def out_of_turn_card(natural_id: Optional[str], card_type: Optional[str]) -> bool:
    """Response and Combat cards (TM-042 to TM-062 in the deck), played out of turn."""
    if (card_type or "").lower() in ("response", "combat"):
        return True
    try:
        n = int(str(natural_id or "").split("-")[1])
    except (IndexError, ValueError):
        return False
    return str(natural_id).startswith("TM-") and 42 <= n <= 62


def fresh(turn: int, passed: set) -> dict:
    return {"turn": turn, "n": 0, "current": next_after(None, passed), "log": [], "passes": 0}


def next_after(player: Optional[str], passed: set) -> Optional[str]:
    """The next player in impulse order after player (None: from the first) who has not passed."""
    start = ORDER.index(player) + 1 if player in ORDER else 0
    for k in range(len(ORDER)):
        p = ORDER[(start + k) % len(ORDER)]
        if p not in passed:
            return p
    return None


# The kinds of an impulse of the Action Phase in which its player acts (anticipation: Strategic Foresight's 3 CP)
OPEN = ("ops", "event", "anticipation")


# How the player in turn plays a Response card before his impulse has begun: he chooses (the owner's ruling
# of 27 Dec 2026, in place of "with no impulse open it is his own"): it is the card of his impulse, or a
# response, and then he plays another card in this impulse (owes_card).
AS_IMPULSE, AS_RESPONSE = "impulse", "response"
AS_CHOICE = ("It is your turn and your impulse has not begun: say how you play it, as the card of your impulse, or as a "
             "response and then another card in this impulse (6.1, 11.0)")


def before_own(state: Optional[dict], turn: int, player: str, passed=()) -> bool:
    """The player is in turn and has not begun his impulse."""
    st = state if state and state.get("turn") == turn else fresh(turn, set(passed))
    return st.get("current") == player and not open_impulse(st, turn)


def owes_card(state: Optional[dict], turn: int, player: str) -> Optional[str]:
    """The Response card the player in turn played as a response before beginning his impulse: he still
    plays another card in it. None when there is none, or he has begun."""
    if not state or state.get("turn") != turn or not before_own(state, turn, player):
        return None
    for e in reversed(state.get("log") or []):
        if e.get("kind") != "response":
            return None
        if e.get("player") == player and e.get("owes"):
            return e.get("card") or "a response card"
    return None


def is_response(st: dict, turn: int, player: str, kind: str, how: Optional[str] = None) -> bool:
    """Whether a Response or Combat card played now is out of turn, no impulse of its player's. how: what
    the player in turn chose (AS_RESPONSE)."""
    if kind == "event" and how == AS_RESPONSE:
        return True
    if kind == "ops" and _new_impulse(st, player) is not None:
        return False                       # for its CP, the "brand new impulse" of TM-080 or the card TM-005 retrieved
    return player != st.get("current") or (kind == "event" and bool(open_impulse(st, turn)))


def _new_impulse(st: dict, player: str) -> Optional[int]:
    """The place in the log of the player's impulse that gives him another card to play (TM-005, TM-080), or None."""
    log = st.get("log") or []
    i = next((i for i in range(len(log) - 1, -1, -1) if log[i].get("kind") != "response"), None)
    if i is None or log[i].get("player") != player or not (log[i].get("grants") or {}).get("new_impulse") \
            or log[i].get("bonus_taken"):
        return None
    return i


def just_had_impulse(state: Optional[dict], turn: int, player: Optional[str]) -> bool:
    """TM-058: "not immediately after one of your impulses has concluded": the last impulse taken
    was the player's (his pass and another Strategic Foresight are impulses too; one the Holy
    Inquisition took away, and the CP an event gave another player, never were one)."""
    if not state or state.get("turn") != turn:
        return False
    last = next((e for e in reversed(state.get("log") or []) if e.get("kind") not in ("response", "skipped", "granted")), None)
    return bool(last) and last.get("player") == player and last.get("kind") in OPEN + ("pass",)


def note(state: Optional[dict], turn: int, player: str, kind: str, passed: set, card: Optional[str] = None,
         cp: int = 0, out_of_turn: bool = False, home: Optional[List[str]] = None,
         how: Optional[str] = None) -> Tuple[dict, List[str]]:
    """An impulse taken (or an out-of-turn card): the new state and the warnings. how: is_response.
    passed: the players who have passed, after this one."""
    st = dict(state) if state and state.get("turn") == turn else fresh(turn, set(passed) - {player})
    st["log"] = list(st.get("log") or [])
    warnings = []
    expected = st.get("current")
    if out_of_turn and is_response(st, turn, player, kind, how):
        # 6.1: a Response card "interrupts a player's impulse", so while one is under way it is never
        # the next player's own impulse (`current` is already his since the card was played)
        st["log"].append({"n": st["n"], "player": player, "kind": "response", "card": card,
                          **({"owes": True} if before_own(st, turn, player) else {})})
        return st, []
    bonus = False
    i = _new_impulse(st, player) if kind in ("ops", "event") else None
    if i is not None:
        # Italian Renaissance (TM-080): "Now play any card from your hand as a brand new impulse"
        st["log"][i] = dict(st["log"][i], bonus_taken=True)
        expected, bonus = player, True
    if expected and player != expected:
        warnings.append(f"it was {label(expected)}'s impulse, not {label(player)}'s (11.0: impulses in the order "
                        f"Muslim, Portugal, Spain, France)")
    st["n"] = int(st.get("n") or 0) + 1
    st["log"].append({"n": st["n"], "player": player, "kind": kind, "card": card, "cp": int(cp or 0),
                      "out_of_order": bool(warnings), **({"bonus": True} if bonus else {}),
                      **({"home": list(home)} if home else {})})
    if kind in ("ops", "event") and (st.get("owed") or {}).get(player):
        # free naval moves another player's event gave him, not used yet (TM-067)
        o = st["owed"][player]
        st["owed"] = {k: v for k, v in st["owed"].items() if k != player}
        if int(o.get("naval_move") or 0) > 0:
            st["log"][-1]["grants"] = {"naval_move": int(o["naval_move"]), "from": [o.get("from")]}
    st["passes"] = int(st.get("passes") or 0) + 1 if kind == "pass" else 0
    st["current"] = next_after(player, set(passed))
    return st, warnings


def unpass(state: Optional[dict], turn: int, player: str, passed: set) -> dict:
    """A player takes back a pass: if nobody is left, the impulse is his; while another's is under
    way, the next one is worked out again with him in it (11.0: the order Muslim, Portugal, Spain, France)."""
    st = dict(state) if state and state.get("turn") == turn else fresh(turn, passed)
    e = impulse_of(st, turn, granted=False)
    if e and e.get("kind") in ("ops", "event") and not e.get("done"):
        st["current"] = next_after(e.get("player"), set(passed))
    if st.get("current") is None:
        st["current"] = player
    return st


def label(p: Optional[str]) -> str:
    return {"muslim": "the Muslim player", "portugal": "Portugal", "spain": "Spain", "france": "France"}.get(p or "", p or "nobody")


def last_of(state: Optional[dict], turn: int, player: str) -> Optional[dict]:
    """The player's latest impulse this turn (not a response)."""
    if not state or state.get("turn") != turn:
        return None
    return next((e for e in reversed(state.get("log") or []) if e.get("player") == player and e.get("kind") != "response"), None)


# ── CP (11.1; PR 9b): what each action costs, what an impulse has spent ─────────
# The actions of the Player Cards, with their cost from the rulebook (None: the
# player says how much, the cost varies). Some are spent by the server itself
# (auto): a land move, an assault, piracy.
ACTIONS = {
    "move_clear": ("Move formation in clear", 1),
    "move_pass": ("Move formation over pass", 2),
    "naval_transport": ("Naval transport (1 CP per Sea Zone or port entered, 2 at least)", 2),
    "naval_move": ("Naval move", 1),
    "assault": ("Assault fortified space", 1),
    "control": ("Control unfortified space", 1),
    "unrest": ("Remove unrest", 1),
    "regular": ("Recruit regular infantry", 2),
    "militia": ("Recruit militia infantry", 1),
    "cavalry": ("Recruit cavalry", 3),
    "artillery": ("Recruit siege artillery (Aragon, France)", 3),
    "squadron": ("Build naval squadron", 2),
    "corsair": ("Build corsair (Muslim)", 1),
    "escort": ("Build naval escort", 1),
    "send_escort": ("Send naval escort", 1),
    "nao": ("Build Nao (from Turn 3)", 2),
    "fortress_settlement": ("Build fortress (settlement)", 2),
    "fortress_main": ("Build fortress (main map)", 3),
    "piracy": ("Initiate piracy", 2),
    "influence": ("Buy diplomatic influence", None),
    "foreign_war": ("Fight foreign war", 1),
    "consolidate": ("Consolidate power (France)", 1),
    "north_sea": ("Improve North Sea Trade (France)", 2),
    "marriage": ("Promote marriage (the dowry)", None),
    "guanche": ("Build a Guanche unit (with a Guanche card)", 1),
    "other": ("Other (say which)", None),
}
# Declaring war is not an action of the Action Phase: it is paid with cards in the
# War Segment of the Diplomacy Phase (9.4), or comes from an event (Holy War, Sultanate
# of Fez, Papal Bull...), from the activation of a minor, or, against the Papacy, costs a
# random card from the hand (21.7); none of them spends an impulse's CP.
# Actions whose cost is a minimum, more with the distance: a naval transport is 1 CP
# to put to sea and 1 CP for each further Sea Zone or port, so 2 at least (16.3:
# "must have at least 2 CP remaining").
AT_LEAST = {"naval_transport"}


# 11.0 (the box "Important" after the Player Card actions): when a Home card is played
# for CP, or its event grants CP, the four recruit actions build only units of the
# major power the card belongs to, and the moves, assaults, foreign wars and naval
# transports need a land unit of that power in them; so for every CP of the impulse,
# a resource's included. Tanto Monta, Monta Tanto (TM-005) is both Castile's and
# Aragon's: no limit. The Papal Bull (TM-130) is no major power's: none either.
HOME_POWERS = {"TM-001": ("nasrid",), "TM-002": ("north_africa",), "TM-003": ("portugal",),
               "TM-004": ("beltranejos",), "TM-006": ("castile",), "TM-007": ("aragon",),
               "TM-008": ("france",), "TM-009": ("catalonia",), "TM-010": ("france",),
               "TM-011": ("portugal",), "TM-012": ("north_africa",)}
_HOME_NAMES = {"The Alhambra in Granada": "TM-001", "Sultanate of Fez": "TM-002", "The Kingdom of Overseas": "TM-003",
               "Juana la Beltraneja, Queen": "TM-004", "Germ of an Empire": "TM-006", "The Crown of Aragon": "TM-007",
               "The Power of the Crown": "TM-008", "Consell del Principat": "TM-009", "The Rise of France": "TM-010",
               "Portuguese Explorations": "TM-011", "Berberiscos Tremecén": "TM-012"}
HOME_BUILDS = ("regular", "militia", "cavalry", "artillery")
HOME_WITH_UNIT = ("move_clear", "move_pass", "assault", "foreign_war", "naval_transport")


def home_powers(natural_id: Optional[str]) -> Optional[List[str]]:
    """The powers a Home card limits its CP to, or None (no Home card, or no limit)."""
    pw = HOME_POWERS.get(str(natural_id or ""))
    return list(pw) if pw else None


def home_limit(state: Optional[dict], turn: int, player: str) -> Optional[dict]:
    """{card, powers} when the player's open impulse is a Home card's (11.0), else None."""
    imp = impulse_of(state, turn)
    if imp is None or imp.get("player") != player or imp.get("kind") not in ("ops", "event", "headline"):
        return None
    pw = imp.get("home")
    if pw is None:                      # an impulse noted before the Home card was recorded
        pw = home_powers(_HOME_NAMES.get(imp.get("card") or ""))
    return {"card": imp.get("card"), "powers": list(pw)} if pw else None


def foreign_war_fought(state: Optional[dict], turn: int, player: str, box: str) -> bool:
    """20.9: the war on this card was already fought in the player's impulse under way
    ("in a future impulse" the player may fight it again)."""
    imp = impulse_of(state, turn)
    return bool(imp) and imp.get("player") == player and any(
        s.get("action") == "foreign_war" and s.get("note") == box for s in imp.get("spent") or [])


def home_refusal(state: Optional[dict], turn: int, player: str, action: str, powers=None) -> Optional[str]:
    """Why a Home card's CP may not pay for this (11.0), or None. powers: for a build,
    the power of the unit built; for a move, assault, foreign war or naval transport,
    the powers of the land units that take part."""
    g = grants_of(state, turn, player)
    if g.get("guanche_only") and action in HOME_WITH_UNIT and "guanche" not in (powers or []) \
            and not (impulse_of(state, turn) or {}).get("extensions"):
        return f"the CP of {g.get('only_label') or 'this event'} are only for the Guanche units (21.8)"
    lim = home_limit(state, turn, player)
    if not lim or action not in HOME_BUILDS + HOME_WITH_UNIT:
        return None
    if any(("north_africa" if p == "ottoman" else p) in lim["powers"] for p in (powers or [])):      # 20.2
        return None
    from .moves import power_name
    who = " or ".join(power_name(p) for p in lim["powers"])
    if action in HOME_BUILDS:
        return (f"the CP of the Home card {lim['card']} recruit only {who} units (11.0), "
                f"a resource's CP included")
    return (f"with the CP of the Home card {lim['card']}, {ACTIONS[action][0].lower()} needs at least one land unit "
            f"of {who} taking part (11.0)")


GUANCHE_ACTS = ("move_clear", "move_pass", "assault")


def guanche_refusal(state: Optional[dict], turn: int, player: str, action: str, cp: Optional[int], powers=None) -> Optional[str]:
    """TM-111 Bencomo, Guanche Leader: "take 5 CP to move, assault, or add Guanches units. Finally
    take 2 CP for use on any desired actions". Why these CP may not pay for something else, or None
    (the owner's ruling of 25 Dec 2026: the 5 CP are kept for the Guanches, in any order; a
    resource's CP are as free as the 2). An impulse opened before it has no guanche_keep."""
    g = grants_of(state, turn, player)
    if g.get("naval_keep"):
        return _naval_keep_refusal(state, turn, player, action, cp, g)
    keep = int(g.get("guanche_keep") or 0)
    if not keep or action == "guanche" or (action in GUANCHE_ACTS and "guanche" in (powers or [])):
        return None
    imp = impulse_of(state, turn) or {}
    others = sum(int(s.get("cp") or 0) for s in paid(imp) if not s.get("guanche"))
    if others + int(cp or 0) <= max(0, budget(state, turn, player)["total"] - keep) or not cp:
        return None
    return f"{keep} of this impulse's CP are only for building, moving or assaulting with Guanche units (21.8)"


def _naval_keep_refusal(state, turn: int, player: str, action: str, cp: Optional[int], g: dict) -> Optional[str]:
    """TM-033 played by the Muslim: 6 CP for naval moves and piracy, and the 3 of every Mandatory Event
    for anything (6.1; the owner's ruling of 26 Dec 2026: they add up)."""
    keep, acts = int(g["naval_keep"]), g.get("keep_for") or []
    if action in acts or not cp:
        return None
    imp = impulse_of(state, turn) or {}
    others = sum(int(s.get("cp") or 0) for s in paid(imp) if s.get("action") not in acts)
    if others + int(cp) <= max(0, budget(state, turn, player)["total"] - keep):
        return None
    return f"{keep} of this impulse's CP are only for naval moves and piracy ({g.get('only_label') or 'the event'})"


def piracy_unmarked(state: Optional[dict], turn: int, player: Optional[str]) -> bool:
    """Whether the piracy the player starts now is the event's, with no marker: while any of the
    event's own CP are left, when they share the impulse with others (naval_keep). Never the piracy a
    resource's CP pay for (the owner's ruling of 27 Dec 2026)."""
    g = grants_of(state, turn, player)
    imp = impulse_of(state, turn) or {}
    if not g.get("piracy_no_markers") or _by_resource(imp, ACTIONS["piracy"][1]):
        return False
    if not g.get("naval_keep"):
        return True
    return sum(int(s.get("cp") or 0) for s in imp.get("spent") or [] if s.get("action") in (g.get("keep_for") or [])) < int(g["naval_keep"])


def _beltranejos_out(gv: dict, turn: int) -> bool:
    """22.1: the Beltranejos in temporary surrender, read from the map as it stands."""
    if not (gv.get("tm_board") and isinstance(gv.get("tm_markers"), list)):
        return False
    from ... import deck_engine as de
    from .engagement import board
    return "temporary" in (de.tm_power_statuses(board(gv, turn), gv).get("beltranejos") or [])


def resistance(gv: Optional[dict]) -> bool:
    """20.4: the Beltranejos surrendered and came back with TM-107 (which sets tui_key, True or False since)."""
    return bool((gv or {}).get("beltranejos_surrender")) and "tui_key" in gv


def beltranejos_refusal(gv: dict, turn: int, player: str, action: str, powers, cp: Optional[int] = None) -> Optional[str]:
    """20.4: after the Peace of Alcaçovas "Beltranejos units on the map may only undertake
    move, recruit, and assault actions when the Beltranejos Home card is played as an event"
    (its CP and a resource's that extends that impulse); 22.1: nor, Peace or no Peace, while
    they hold none of their home keys (the temporary surrender). After TM-107, with a resource's
    CP only (resistance_refusal). None if they may."""
    if resistance(gv) and player == "portugal" and "beltranejos" in (powers or []) \
            and action in HOME_BUILDS + ("squadron", "move_clear", "move_pass", "assault", "naval_transport", "control"):
        return resistance_refusal(gv, turn, cp)
    if player != "portugal" or (gv or {}).get("beltranejos_surrender") or "beltranejos" not in (powers or []) \
            or action not in HOME_BUILDS + ("squadron", "move_clear", "move_pass", "assault", "naval_transport"):
        return None
    from .diplomacy import alcacovas_signed
    peace = alcacovas_signed(gv)
    if not peace and not _beltranejos_out(gv, turn):
        return None
    lim = home_limit((gv or {}).get("tm_impulse"), turn, player)
    imp = impulse_of((gv or {}).get("tm_impulse"), turn) or {}
    if lim and "beltranejos" in lim["powers"] and imp.get("kind") in ("event", "headline"):
        return None
    if not peace:
        return ("the Beltranejos hold none of their home keys (temporary surrender): only their Home card played "
                "as an event gives them CP (22.1)")
    return ("after the Peace of Alcaçovas the Beltranejos units move, recruit and assault only when "
            "their Home card is played as an event (20.4)")


def morisco_refusal(gv: dict, turn: int, cp: Optional[int] = None) -> Optional[str]:
    """20.1, after the Nasrid surrender: "Each turn, the Muslim player may only use CPs from a
    single resource (never a card)" to recruit Morisco militia or the Nasrid corsair and to move,
    control, assault or pirate with them. Why such an action of cp CP may not be paid now, or None.
    game_variables.tm_morisco_active, the Morisco Activated marker: {turn, n: the impulse, cp: spent}."""
    if not (gv or {}).get("nasrids_surrender"):
        return None
    return _resource_only(gv, turn, MORISCO_ACTIVE, "muslim", "after the Nasrid surrender the Moriscos",
                          "20.1", "the Morisco Activated marker", cp)


def resistance_refusal(gv: dict, turn: int, cp: Optional[int] = None) -> Optional[str]:
    """20.4, after Resistance of the Beltranejos (TM-107): their units "may only expend CPs for actions
    from a single resource that is played to extend a single Portuguese impulse". As morisco_refusal, with
    game_variables.tm_resistance_active, the Beltranejos Resistance Activated marker."""
    if not resistance(gv):
        return None
    return _resource_only(gv, turn, RESISTANCE_ACTIVE, "portugal", "after their resistance event the Beltranejos",
                          "20.4", "the Beltranejos Resistance Activated marker", cp)


MORISCO_ACTIVE, RESISTANCE_ACTIVE = "tm_morisco_active", "tm_resistance_active"


def _resource_only(gv: dict, turn: int, key: str, player: str, who: str, rule: str, marker: str,
                   cp: Optional[int]) -> Optional[str]:
    """Units that act only with the CP of one resource, in one impulse a turn."""
    imp = impulse_of(gv.get("tm_impulse"), turn)
    act = gv.get(key)
    act = act if isinstance(act, dict) and act.get("turn") == turn else {}
    if act and act.get("n") != (imp or {}).get("n"):
        return (f"{who} act in one impulse a turn, with the CP of a single "
                f"resource, never a card ({rule}, {marker})")
    if not imp or imp.get("player") != player:
        return None                                       # whose impulse it is: may_spend
    ext = max((int(x.get("cp") or 0) for x in imp.get("extensions") or []), default=0)
    if not ext:
        return (f"{who} act only with the CP of a resource, never a card: "
                f"extend your impulse with one first ({rule})")
    left = ext - int(act.get("cp") or 0)
    if cp and cp > left:
        return (f"{who} act with the CP of a single resource: it has {max(0, left)} left "
                f"for them and this costs {cp} ({rule})")
    return None


def resource_mark(gv: dict, turn: int, key: str, cp: int = 0) -> dict:
    """gv with that marker (Morisco or Beltranejos Resistance Activated) and the CP this action took
    from the resource."""
    imp = impulse_of(gv.get("tm_impulse"), turn)
    act = gv.get(key)
    if not (isinstance(act, dict) and act.get("turn") == turn):
        act = {"turn": turn, "n": imp.get("n") if imp else None}
    return dict(gv, **{key: dict(act, cp=int(act.get("cp") or 0) + int(cp or 0))})


def morisco_spend(gv: dict, turn: int, cp: int) -> dict:
    """gv with the Morisco Activated marker and the CP this action took from the resource."""
    return resource_mark(gv, turn, MORISCO_ACTIVE, cp)


def _last(state: Optional[dict], turn: int, granted: bool = True) -> Optional[int]:
    """The index in the log of the impulse whose CP are being spent: the last one
    taken (not a response, nor CP an event granted to another player and already over),
    unless it was a pass. granted False: the impulse below such CP, still being spent."""
    if not state or state.get("turn") != turn:
        return None
    log = state.get("log") or []
    i = next((i for i in range(len(log) - 1, -1, -1) if log[i].get("kind") != "response"
              and not (log[i].get("kind") == "granted" and (log[i].get("done") or not granted))), None)
    return i if i is not None and log[i].get("kind") not in ("pass", "headline_end", "winter_end") else None


def impulse_of(state: Optional[dict], turn: int, granted: bool = True) -> Optional[dict]:
    i = _last(state, turn, granted)
    return (state.get("log") or [])[i] if i is not None else None


def place_now(state: Optional[dict], turn: int) -> Optional[list]:
    """Which impulse is being taken now, whoever's: [turn, its place in the log]; None between two
    impulses, or when none is kept."""
    e = impulse_of(state, turn)
    return [turn, _last(state, turn)] if e and not e.get("done") else None


def grant_cp(state: Optional[dict], turn: int, player: str, card: str, cp: int, **grants) -> Optional[dict]:
    """The CP an event gives a player who did not play it ("the player listed on the card resolves the
    action, not the active player", 11.0): an entry of their own on top of the impulse under way, which
    goes on when that player ends them. None with no impulse under way."""
    if spending(state, turn) is None:
        return None
    st = dict(state)
    st["log"] = list(st.get("log") or []) + [
        {"n": int(st.get("n") or 0), "player": player, "kind": "granted", "card": card, "cp": int(cp or 0),
         "grants": dict(grants, **{"from": [card]})}]
    return st


def granted_player(state: Optional[dict], turn: int) -> Optional[str]:
    """Who is spending CP another player's event gave him, or None."""
    e = impulse_of(state, turn)
    return e.get("player") if e and e.get("kind") == "granted" else None


def spending(state: Optional[dict], turn: int) -> Optional[dict]:
    """The impulse whose CP may be spent now: the one under way, or an executing Headline Event's,
    "a normal impulse for the purposes of resolving the event" (10). None between impulses."""
    e = impulse_of(state, turn)
    return e if e and not e.get("done") and e.get("kind") != "skipped" else None


# 16.1: one Naval Move action (1 CP) moves every naval unit and Nao of one major
# power, wherever they are, each to an adjacent place, all at once. Spain's navy is
# one; the Muslim and France name the power that moves (North Africa or the Nasrids;
# France or Catalonia, one force on Turn 1); Muslim Naos move with North Africa.
NAVIES = {"spain": ("spain", "castile", "aragon"), "portugal": ("portugal",),
          "muslim": ("north_africa", "nasrid", "papacy"),          # the Papacy under Borgia (21.7; naval.fleet)
          "france": ("france", "catalonia")}


def fleet_of(player: str, powers, turn: int) -> Optional[str]:
    """The navy a naval move of these powers belongs to (None: only allied minors or
    lent squadrons, which move with whichever navy of the player is moving)."""
    if player in ("spain", "portugal"):
        return player
    if player == "france" and turn == 1:
        return "france"
    return next((p for p in powers or () if p in NAVIES.get(player, ())), None)


def _list(x) -> list:
    return [] if x is None else [x] if isinstance(x, str) else list(x)


def nao_marks(nid: str, frm: str, to: Optional[str] = None) -> List[str]:
    """What a Nao's attempt leaves on its Naval Move action (16.1, 16.6): that Nao has used
    its move, and, when it did not get through (to), nobody else of that stack goes there
    "until a new Naval Move action is undertaken"."""
    return [f"nao:{nid}"] + ([f"{frm}>{to}"] if to else [])


def nao_used(state: Optional[dict], turn: int, player: str, nid: str) -> bool:
    """Whether the Nao has used its move in the Naval Move action that is open now."""
    imp = impulse_of(state, turn)
    if imp and imp.get("player") == player:
        last = (imp.get("spent") or [None])[-1]
    else:                                             # a Naval Move an event gave out of turn
        last = (((state or {}).get("owed") or {}).get(player) or {}).get("last")
    return bool(last) and last.get("action") == "naval_move" and f"nao:{nid}" in (last.get("arrived") or [])


def _repeats_cost_more(e: dict) -> bool:
    """11.0, Limitation: the +1 of a repeated action is for "any card other than a Home card or a
    Mandatory Event for its CP value" (a Mandatory Event's impulse is kind "event")."""
    return e.get("kind") == "ops" and not e.get("home") and e.get("card") not in _home_cards()


def _by_resource(e: dict, cp: int) -> bool:
    """Whether an action of cp CP would be paid, whole or in part, with the CP of the resource that extended the
    impulse: the card's CP are the first spent, whenever the resource was played (11.0)."""
    return bool(e.get("extensions")) and sum(int(s.get("cp") or 0) for s in e.get("spent") or []) + cp > int(e.get("cp") or 0)


def _repeated(e: dict, action: str, base: int, what: Optional[str] = None) -> bool:
    """11.0: the resource's CP would repeat an action the card's CP paid for: it costs 1 more. what: which
    of the two Control actions of 12.2 it is, "strategic" or "simple": they are two (the owner's ruling
    of 27 Dec 2026); one spent before that was kept counts for both."""
    if not _repeats_cost_more(e) or not _by_resource(e, base):
        return False
    used = 0
    for s in e.get("spent") or []:
        used += int(s.get("cp") or 0)
        if s["action"] == action and used <= int(e.get("cp") or 0) and (not what or s.get("what") in (None, what)):
            return True
    return False


_HOME_CARDS: set = set()


def _home_cards() -> set:
    """The names of the Home cards, as the impulse's entry keeps them (from the catalogue, so a
    game under way needs nothing new in its state)."""
    if not _HOME_CARDS:
        from ...catalog_code import rows
        _HOME_CARDS.update(_HOME_NAMES)
        _HOME_CARDS.update(r["name"] for r in rows("tm") if r["is_home_card"] == "TRUE")
    return _HOME_CARDS


def _joins_naval_move(last: Optional[dict], fleet: Optional[str], start) -> bool:
    """A naval move belongs to the Naval Move action just taken: the last thing the
    impulse spent CP on, by the same navy, and not moving ships that this action
    already moved (they arrived where this move starts: a second Naval Move). start: a
    place, or several marks (a Nao's: nao_marks). Once its interceptions and combats are
    resolved ("closed") no more ships join it (16.1: they all move first); a Nao still does."""
    if not last or last.get("action") != "naval_move":
        return False
    if last.get("closed") and isinstance(start, str):
        return False
    if fleet and last.get("fleet") and fleet != last["fleet"]:
        return False
    return not any(s in (last.get("arrived") or []) for s in _list(start))


def _naval_open(state: Optional[dict], turn: int, player: str) -> Optional[dict]:
    """The player's last action, in his impulse or with what an event gave him, if it is a Naval Move."""
    imp = impulse_of(state, turn)
    if imp is not None and imp.get("player") == player:
        last = (imp.get("spent") or [None])[-1]
    else:
        last = ((((state or {}).get("owed") or {}).get(player)) or {}).get("last")
    return last if last and last.get("action") == "naval_move" else None


def arrived_now(state: Optional[dict], turn: int, player: str, fleet: Optional[str], start: str) -> list:
    """Where the ships of the Naval Move that this move would join have arrived (16.1); [] for a new one."""
    last = _naval_open(state, turn, player)
    return list(last.get("arrived") or []) if _joins_naval_move(last, fleet, start) else []


def close_naval_move(state: Optional[dict], turn: int, player: str) -> Optional[dict]:
    """The Naval Move just taken goes to its interceptions and combats: no more stacks in it (16.1)."""
    import copy
    if not state or state.get("turn") != turn or not _naval_open(state, turn, player):
        return state
    st = copy.deepcopy(state)
    _naval_open(st, turn, player)["closed"] = True
    return st


# TM-059 Torrential Rains: "2 CP are lost. For the rest of the impulse, no land unit of that player
# may move more than 1 space; assault, piracy, naval moves, and naval transport are prohibited."
RAINS_BAR = ("assault", "piracy", "naval_move", "naval_transport", "send_escort")


def rained(state: Optional[dict], turn: int, player: str) -> Optional[dict]:
    """Torrential Rains played against the player: 2 CP of his impulse are lost (what is left of
    them) and the actions it bars are kept on the impulse ("rains": the players it hit)."""
    i = _last(state, turn)
    if i is None:
        return state
    st = dict(state)
    st["log"] = [dict(e) for e in st.get("log") or []]
    e = st["log"][i]
    e["rains"] = sorted(set(e.get("rains") or []) | {player})
    if e.get("player") == player:
        lost = min(2, budget(state, turn, player)["left"])
        if lost:
            e["spent"] = list(e.get("spent") or []) + [
                {"action": "other", "cp": lost, "note": "lost to Torrential Rains", "auto": True, "rains": True}]
    return st


def fog(state: Optional[dict], turn: int, zone: str) -> Optional[dict]:
    """16.1 step 5, Sea Fog: "No further interception attempts may be made into that zone this
    impulse": the zone is kept on the impulse ("fog")."""
    i = _last(state, turn)
    if i is None:
        return state
    st = dict(state, log=[dict(e) for e in state.get("log") or []])
    st["log"][i]["fog"] = sorted(set(st["log"][i].get("fog") or []) | {zone})
    return st


def fogged(state: Optional[dict], turn: int, zone: str) -> bool:
    return zone in ((impulse_of(state, turn) or {}).get("fog") or [])


def rains_on(state: Optional[dict], turn: int, player: Optional[str]) -> bool:
    """Did Torrential Rains fall on this player in the impulse going on?"""
    return player in ((impulse_of(state, turn) or {}).get("rains") or [])


def rains_bar(state: Optional[dict], turn: int, player: str, action: str) -> Optional[str]:
    """Why Torrential Rains forbids this action for the rest of the impulse, or None."""
    imp = impulse_of(state, turn)
    if action not in RAINS_BAR or not imp or player not in (imp.get("rains") or []):
        return None
    return ("Torrential Rains: no assault, piracy, naval move or naval transport for the rest of this impulse (TM-059)")


def spend(state: dict, turn: int, player: str, action: str, cp: Optional[int] = None, note: str = "",
          auto: bool = False, fleet: Optional[str] = None, start: Optional[str] = None,
          arrive: Optional[str] = None, guanche: bool = False, what: Optional[str] = None) -> Tuple[dict, dict, List[str]]:
    """CP spent on an action: (new state, the entry, warnings). Warns when it is not
    the player's impulse, when the impulse has not the CP left, and, after a
    resource extended the impulse, when an action the card already paid for is
    repeated without its +1 (11.0). guanche: Guanche units do it (guanche_refusal). A naval move (fleet, start, arrive: a stack or
    Nao moving) joins the Naval Move action just taken at no cost (16.1)."""
    if action not in ACTIONS:
        raise ValueError("Unknown action")
    label_, base = ACTIONS[action]
    st = dict(state or {})
    st["log"] = [dict(e) for e in (st.get("log") or [])]
    imp = impulse_of(st, turn)
    warnings = []
    if cp is None:
        if base is None:
            raise ValueError(f"{label_}: say how many CP it costs")
        cp = base
    cp = int(cp)
    if cp < 0 or cp > 10:
        raise ValueError("Between 0 and 10 CP")
    if imp is None or imp.get("player") != player:
        entry = _spend_owed(st, player, action, note, auto, fleet, start, arrive)
        if entry is not None:
            return st, entry, warnings
        warnings.append(f"{label(player)} spends {cp} CP on {label_.lower()} outside its own impulse (11.1)")
        entry = {"action": action, "cp": cp, "note": note[:120], "auto": auto, "outside": True}
        return st, entry, warnings
    idx = _last(st, turn)
    e = st["log"][idx]
    spent = list(e.get("spent") or [])
    by_resource = _by_resource(e, cp)
    moving = action == "naval_move" and (start is not None or arrive is not None)
    if moving and _joins_naval_move(spent[-1] if spent else None, fleet, start):
        last = dict(spent[-1])
        last["arrived"] = list(last.get("arrived") or []) + _list(arrive)
        last["moves"] = int(last.get("moves") or 0) + 1
        if fleet and not last.get("fleet"):
            last["fleet"] = fleet
        spent[-1] = last
        e["spent"] = spent
        st["log"][idx] = e
        return st, {"action": action, "cp": 0, "note": note[:120], "auto": auto, "joins": True,
                    **({"fleet": last["fleet"]} if last.get("fleet") else {})}, warnings
    if action in AT_LEAST and cp < base:
        warnings.append(f"{label_}: {cp} CP; it costs {base} at least (16.3)")
    if base is not None and action not in AT_LEAST and cp < base + 1 and _repeated(e, action, base, what):
        warnings.append(f"{label_}: repeated with the resource's CP it costs {base + 1}, not {cp} (11.0)")
    total = int(e.get("cp") or 0) + sum(int(x.get("cp") or 0) for x in (e.get("extensions") or []))
    used = sum(int(s.get("cp") or 0) for s in spent)
    g = dict(e.get("grants") or {})
    free = False
    if (cp == 0 or moving) and int(g.get(action) or 0) > 0:   # a free action the event gave
        g[action] = int(g[action]) - 1
        e["grants"] = g
        free, cp = True, 0
    if g.get("only") and not free and _only_kept(e, action, cp):
        warnings.append(f"{label_}: this impulse's CP ({g.get('only_label') or 'the event'}) are only for "
                        f"{', '.join(ACTIONS[a][0].lower() for a in g['only'] if a in ACTIONS)}")
    if used + cp > total:
        warnings.append(f"{label(player)} spends {used + cp} CP in an impulse that has {total} (11.1)")
    entry = {"action": action, "cp": cp, "note": note[:120], "auto": auto, "ext": by_resource, **({"free": True} if free else {}),
             **({"guanche": True} if guanche or action == "guanche" else {}), **({"what": what} if what else {})}
    if action == "naval_move":                                 # a Naval Move action opens (16.1)
        entry.update(fleet=fleet, arrived=_list(arrive), moves=1 if moving else 0)
    spent.append(entry)
    e["spent"] = spent
    st["log"][idx] = e
    return st, entry, warnings


# ── free actions an event played by another player gives (TM-067 Albuquerque) ──
# state.owed {player: {action: left, "from": the card, "last": the Naval Move open (16.1)}}:
# usable at once, in the other player's impulse; what is left when the player's own
# impulse begins joins that impulse's grants (note). Absent in the games before it.

def owe(state: Optional[dict], turn: int, player: str, source: str, action: str, n: int) -> Optional[dict]:
    """Free actions for a player whose impulse it is not; None if no impulse record is kept this turn."""
    if not state or state.get("turn") != turn:
        return None
    st = dict(state)
    mine = dict((st.get("owed") or {}).get(player) or {})
    mine[action] = int(mine.get(action) or 0) + int(n)
    mine["from"] = source
    st["owed"] = dict(st.get("owed") or {}, **{player: mine})
    return st


def _owed_pays(state: Optional[dict], turn: int, player: str, action: str, fleet=None, start=None) -> bool:
    if not state or state.get("turn") != turn or not (state.get("owed") or {}).get(player):
        return False
    return _spend_owed(dict(state), player, action, "", False, fleet, start, None) is not None


def _spend_owed(st: dict, player: str, action: str, note: str, auto: bool, fleet, start, arrive) -> Optional[dict]:
    """In place: the action paid with one the player was given, or a ship joining the
    Naval Move just taken with it; None when it gave none (or none is left)."""
    o = dict((st.get("owed") or {}).get(player) or {})
    if not o:
        return None
    entry = {"action": action, "cp": 0, "note": note[:120], "auto": auto, "free": True, "by_event": o.get("from")}
    if action == "naval_move" and start is not None and _joins_naval_move(o.get("last"), fleet, start):
        last = dict(o["last"])
        last["arrived"] = list(last.get("arrived") or []) + _list(arrive)
        o["last"] = last
        entry["joins"] = True
    elif int(o.get(action) or 0) > 0:
        o[action] = int(o[action]) - 1
        if action == "naval_move":
            o["last"] = {"action": action, "fleet": fleet, "arrived": _list(arrive)}
            entry["fleet"] = fleet
    else:
        return None
    st["owed"] = dict(st.get("owed") or {}, **{player: o})
    return entry


TREATY_BEFORE = "treaty_before"        # of the turn's state: France signed at its impulse, before its card


def signed_before(st: Optional[dict], turn: int, e: Optional[dict]) -> bool:
    """France signed a treaty before the card of this impulse: its one extension is taken (11.0). Only in a
    game of before 27 Dec 2026: since then a treaty is signed after the card (treaty_problem)."""
    n = (st or {}).get(TREATY_BEFORE)
    if n is None or not e or e.get("player") != "france" or (st or {}).get("turn") != turn:
        return False
    first = next((x for x in st.get("log") or [] if x.get("player") == "france"
                  and x.get("kind") in ("ops", "event") and int(x.get("n") or 0) > int(n)), None)
    return first is not None and first.get("n") == e.get("n")


def treaty_problem(st: Optional[dict], turn: int) -> Optional[str]:
    """Why France may not extend its impulse by signing now (11.0, 20.7), or None: like any extension,
    only in its own impulse, after the CP of its card (extension_problem); not after a resource; a second
    treaty goes in the same extension."""
    e = impulse_of(st, turn) or {}
    if e.get("kind") == "headline":
        return "The Headline Event is never extended (10)"
    if e.get("kind") == "anticipation" and e.get("player") == "france" and not e.get("done"):      # the owner's ruling of 28 Dec 2026
        return "The CP of Strategic Foresight are extended with a resource only: no treaty is signed with them (11.0, 20.7)"
    if e.get("player") != "france" or e.get("done") or e.get("kind") not in OPEN:
        return "In the Action Phase France signs it by extending its own impulse, after the card it played in it (11.0, 20.7)"
    if e.get("no_extend"):
        return resource_barred(e)
    if e.get("extensions"):
        return "This impulse was already extended with a resource: one extension an impulse, a treaty or a resource (11.0)"
    if e.get("special_ext") or signed_before(st, turn, e):      # the owner's ruling of 27 Dec 2026: one treaty an impulse
        return "This impulse was already extended with a treaty: France signs one an impulse (11.0)"
    return unspent_problem(e)


def note_treaty(st: Optional[dict], turn: int, name: str) -> Optional[dict]:
    """The treaty just signed noted as the impulse's extension (None: outside the Action Phase)."""
    if not st or st.get("turn") != turn:
        return st
    st = dict(st, log=[dict(e) for e in (st.get("log") or [])])
    i = _last(st, turn)
    e = st["log"][i] if i is not None else {}
    if e.get("player") == "france" and not e.get("done"):
        e["special_ext"] = {"kind": "treaty", "names": list((e.get("special_ext") or {}).get("names") or []) + [name]}
    return st


# ── 11.0: an impulse is extended after the CP of its card (the owner's ruling of 27 Dec 2026) ──
# "Unless the power passed, he may then extend his impulse by playing a resource": a resource, a
# treaty of France or Spain's two ways come once the card's CP are all spent, or given up, for good
# (give_up): an entry of "spent" with "given_up", which pays for nothing. An impulse already
# extended before the ruling, with CP of its card left, goes on as it was.

def paid(e: dict) -> list:
    """What the impulse's CP paid for: the CP given up are no action."""
    return [s for s in e.get("spent") or [] if not s.get("given_up")]


def card_left(e: Optional[dict]) -> int:
    """The CP of the impulse's own card (or event) not spent yet; 0 once it is extended."""
    if not e or e.get("extensions"):
        return 0
    return max(0, int(e.get("cp") or 0) - sum(int(s.get("cp") or 0) for s in e.get("spent") or []))


def unspent_problem(e: Optional[dict]) -> Optional[str]:
    """Why the impulse is not extended yet, or None."""
    n = card_left(e)
    return f"Spend the CP of your card first ({n} left), or give them up: the impulse is extended after them (11.0)" if n else None


def to_give_up(state: Optional[dict], turn: int, player: str) -> int:
    """The CP the player may give up now to extend his impulse, or 0: those his card has left, in an impulse
    that something may still extend."""
    e = impulse_of(state, turn)
    if not e or e.get("player") != player or e.get("kind") not in OPEN or e.get("done") or e.get("no_extend") \
            or e.get("special_ext") or signed_before(state, turn, e) \
            or (resource_barred(e) and player not in ("spain", "france")):
        return 0
    return card_left(e)


def give_up(state: Optional[dict], turn: int, player: str) -> Tuple[dict, int]:
    """The CP the player's card has left given up, so that he may extend the impulse: (the new state, how
    many). Raises ValueError when there is nothing to give up."""
    n = to_give_up(state, turn, player)
    if not n:
        raise ValueError("There are no CP of your card to give up now: that is done in your own impulse, before extending it (11.0)")
    st = dict(state, log=[dict(e) for e in state.get("log") or []])
    e = st["log"][_last(st, turn)]
    e["spent"] = list(e.get("spent") or []) + [
        {"action": "other", "cp": n, "note": "given up to extend the impulse", "auto": True, "given_up": True}]
    return st, n


def extend(state: Optional[dict], turn: int, player: str, card: str, cp: int) -> Tuple[dict, List[str]]:
    """A resource played to extend the impulse (11.0): its CP join the impulse's."""
    st = dict(state or {})
    st["log"] = [dict(e) for e in (st.get("log") or [])]
    imp = impulse_of(st, turn)
    if imp is None or imp.get("player") != player:
        return st, [f"{label(player)} plays a resource outside its own impulse: it can only extend an impulse in which it played a card (11.0)"]
    idx = _last(st, turn)
    e = st["log"][idx]
    warnings = []
    if e.get("no_extend"):
        warnings.append(f"{label(player)}'s impulse cannot be extended: its card was cancelled by {e['no_extend']} (TM-062)")
    elif resource_barred(e):
        warnings.append(resource_barred(e))
    if e.get("extensions") or e.get("special_ext") or signed_before(st, turn, e):
        warnings.append(f"{label(player)}'s impulse was already extended: one resource an impulse (11.0, 18.8)")
    e["extensions"] = list(e.get("extensions") or []) + [{"card": card, "cp": int(cp or 0)}]
    st["log"][idx] = e
    return st, warnings


def no_extension(state: dict, turn: int, player: str, why: str) -> dict:
    """The player's impulse may not be extended by a resource (Witchcraft)."""
    st = dict(state or {})
    st["log"] = [dict(e) for e in (st.get("log") or [])]
    imp = impulse_of(st, turn)
    if imp is not None and imp.get("player") == player:
        idx = _last(st, turn)
        st["log"][idx] = dict(st["log"][idx], no_extend=why)
    return st


def cancelled(state: Optional[dict], turn: int) -> Tuple[Optional[dict], Optional[str]]:
    """TM-062 against the card of the impulse already noted (TM-090): "just 2CP of actions" and no
    extension. (The new state, its player)."""
    imp = impulse_of(state, turn)
    if imp is None or imp.get("kind") not in ("ops", "event"):
        return state, None
    st = no_extension(state, turn, imp["player"], "Witchcraft")
    i = _last(st, turn)
    st["log"][i] = dict(st["log"][i], kind="ops", card=f"{imp.get('card')} (cancelled by Witchcraft)", cp=WITCHCRAFT_CP)
    return st, imp["player"]


def set_event_cp(state: Optional[dict], turn: int, player: str, cp: int) -> Tuple[dict, List[str]]:
    """The CP an event gave (6.1: some events and Home cards grant CP)."""
    st = dict(state or {})
    st["log"] = [dict(e) for e in (st.get("log") or [])]
    imp = impulse_of(st, turn)
    if imp is None or imp.get("player") != player or imp.get("kind") not in ("event", "headline"):
        raise ValueError("Only after playing an event in your own impulse")
    idx = _last(st, turn)
    st["log"][idx] = dict(st["log"][idx], cp=int(cp))
    return st, []


# ── the Headline Event (10): "Treat this segment as a normal impulse for the purposes
# of resolving the event; this event can never be extended". The executed headline
# is an entry of kind "headline" in the turn's impulse log, with the CP its event
# gives (a Mandatory Event's 3, a Home card's...), spent like any impulse's; an entry
# "headline_end" closes it. Neither counts as an impulse of the Action Phase.

def open_headline(state: Optional[dict], turn: int, player: str, card: Optional[str], cp: int = 0,
                  home: Optional[List[str]] = None) -> dict:
    st = dict(state) if state and state.get("turn") == turn else fresh(turn, set())
    st["log"] = [dict(e) for e in (st.get("log") or [])]
    st["log"].append({"n": 0, "player": player, "kind": "headline", "card": card, "cp": int(cp or 0),
                      **({"home": list(home)} if home else {})})
    return st


def headline_player(state: Optional[dict], turn: int) -> Optional[str]:
    """The player whose Headline Event impulse is open, or None."""
    imp = impulse_of(state, turn, granted=False)
    return imp.get("player") if imp and imp.get("kind") == "headline" else None


def close_headline(state: Optional[dict], turn: int) -> Optional[dict]:
    """The open headline impulse closed (None if none is open)."""
    p = headline_player(state, turn)
    if p is None:
        return None
    st = dict(state)
    st["log"] = list(st.get("log") or []) + [{"n": 0, "player": p, "kind": "headline_end"}]
    return st


# ── the Winter's Algiers Regency step (18.1; TM-033 required by the Winter of Turn 5): "up to 6 CP
# to conduct naval moves and/or piracy". An entry of kind "winter", spent like an impulse's, which
# "winter_end" closes; it is no impulse of the Action Phase.

def open_winter(state: Optional[dict], turn: int, player: str, card: str, cp: int, **grants) -> dict:
    st = dict(state) if state and state.get("turn") == turn else fresh(turn, set())
    st["n"] = int(st.get("n") or 0) + 1               # what was lost at sea in the last impulse may move again (16.1)
    st["log"] = [dict(e) for e in (st.get("log") or [])]
    st["log"].append({"n": st["n"], "player": player, "kind": "winter", "card": card, "cp": int(cp), "grants": dict(grants)})
    return st


def winter_player(state: Optional[dict], turn: int) -> Optional[str]:
    """The player whose CP of the Winter's Algiers Regency step are open, or None."""
    imp = impulse_of(state, turn)
    return imp.get("player") if imp and imp.get("kind") == "winter" else None


def close_winter(state: Optional[dict], turn: int) -> Optional[dict]:
    p = winter_player(state, turn)
    if p is None:
        return state
    return dict(state, log=list(state.get("log") or []) + [{"n": state.get("n"), "player": p, "kind": "winter_end"}])


# ── what an event allows for the rest of its impulse ─────────────────────────
# grants on the impulse entry: "naval_move": free Naval Move actions left (TM-003,
# TM-011, TM-067, TM-092); "only": the actions its CP may pay for (TM-012, TM-033),
# with "only_label"; "piracy_no_markers": piracy places no marker, a zone once during
# the event (TM-012, TM-033; "piracy_zones": those done), and ignores the markers
# already there unless "piracy_limits" (TM-012, 16.4); "nao_settlement": a Nao built or added may
# go straight into one of the player's settlements (TM-011, TM-067, TM-092);
# "mapping": the modifier to the Terra Incognita rolls (TM-092 Sea Dog, +1);
# "from": the cards that gave them.
NAVAL_ONLY = ["corsair", "squadron", "naval_move", "send_escort", "piracy"]     # 16.1: the escort is a Naval Move


def grant(state: Optional[dict], turn: int, player: str, source: str, **grants) -> Optional[dict]:
    """The event's grants on the player's impulse (none outside it: a headline, the Winter)."""
    st = dict(state or {})
    st["log"] = [dict(e) for e in (st.get("log") or [])]
    imp = impulse_of(st, turn)
    if imp is None or imp.get("player") != player:
        return None
    idx = _last(st, turn)
    g = dict(st["log"][idx].get("grants") or {})
    for k, v in grants.items():
        if k in ("naval_move", "mapping"):
            g[k] = int(g.get(k) or 0) + int(v)
        else:
            g[k] = v
    g["from"] = list(g.get("from") or []) + [source]
    st["log"][idx] = dict(st["log"][idx], grants=g)
    return st


def piracy_zone(state: Optional[dict], turn: int, player: str, zone: str) -> Optional[dict]:
    """A Sea Zone pirated with the event's piracy, in the player's impulse that grants it (16.4)."""
    if not grants_of(state, turn, player).get("piracy_no_markers"):
        return state
    st = dict(state)
    st["log"] = [dict(e) for e in st["log"]]
    e = st["log"][_last(st, turn)]
    e["grants"] = dict(e["grants"], piracy_zones=list(e["grants"].get("piracy_zones") or []) + [zone])
    return st


def grants_of(state: Optional[dict], turn: int, player: str) -> dict:
    imp = impulse_of(state, turn)
    return dict(imp.get("grants") or {}) if imp and imp.get("player") == player else {}


# ── what happened earlier in the impulse (PR 9c) ─────────────────────────────

def count_for(state: Optional[dict], turn: int, player: str, extra: bool = False) -> Optional[int]:
    """The player's impulses this turn (cards played and passes), or None if not kept.
    extra: Strategic Foresight's CP (TM-058) counted too, for what 15.1 bars only "in the
    same impulse": the siege laid in the impulse before may be assaulted with them."""
    if not state or state.get("turn") != turn:
        return None
    kinds = ("ops", "event", "pass") + (("anticipation", "granted") if extra else ())
    return sum(1 for e in state.get("log") or [] if e.get("player") == player and e.get("kind") in kinds)


def mark_lost(state: Optional[dict], turn: int, space: str, powers, units: int, leaders=()) -> Optional[dict]:
    """A formation that lost a field battle in this impulse, where it ended up (13.1, 13.3), and its army leaders."""
    if not state or state.get("turn") != turn or not space or units <= 0:
        return state
    st = dict(state)
    st["lost"] = [x for x in (st.get("lost") or []) if x.get("n") == st.get("n")] + [
        {"n": st.get("n"), "space": space, "powers": sorted(set(powers)), "units": int(units),
         **({"leaders": sorted(leaders)} if leaders else {})}]
    return st


def move_lost(state: Optional[dict], turn: int, frm: str, to: str, powers, units: int) -> Optional[dict]:
    """The marks of mark_lost go with the units that avoid battle: 13.3 speaks of a field battle
    lost "during this impulse", wherever they are now."""
    left = min(int(units or 0), lost_here(state, turn, frm, powers))
    if left <= 0:
        return state
    out = []
    for x in state.get("lost") or []:
        k = min(left, int(x.get("units") or 0)) if x.get("n") == state.get("n") and x.get("space") == frm \
            and set(x.get("powers") or []) & set(powers) else 0
        left -= k
        if k:
            out.append(dict(x, space=to, units=k))
        if not k or k < x["units"]:
            out.append(dict(x, units=x["units"] - k, **({"leaders": []} if k and x.get("leaders") else {})))
    return dict(state, lost=out)


def lost_here(state: Optional[dict], turn: int, space: str, powers) -> int:
    """Units of these powers in a space that lost a field battle earlier in this impulse."""
    if not state or state.get("turn") != turn:
        return 0
    return sum(int(x.get("units") or 0) for x in state.get("lost") or []
               if x.get("n") == state.get("n") and x.get("space") == space and set(x.get("powers") or []) & set(powers))


def lost_leaders(state: Optional[dict], turn: int) -> List[str]:
    """The army leaders of the formations that lost a field battle earlier in this impulse (13.1)."""
    if not state or state.get("turn") != turn:
        return []
    return [i for x in state.get("lost") or [] if x.get("n") == state.get("n") for i in x.get("leaders") or []]
def mark_lost_at_sea(state: Optional[dict], turn: int, space: str, ships: dict) -> Optional[dict]:
    """The ships {power: n} of a stack that lost a naval combat in this impulse, where it ended up:
    "No naval unit may participate in a Naval Move if it was part of a stack of naval units that lost
    a naval combat earlier in the impulse" (16.1)."""
    if not state or state.get("turn") != turn or not space or not ships:
        return state
    st = dict(state)
    st["lost_sea"] = [x for x in (st.get("lost_sea") or []) if x.get("n") == st.get("n")] + [
        {"n": st.get("n"), "space": space, "power": q, "units": int(n)} for q, n in sorted(ships.items()) if n]
    return st


def lost_at_sea(state: Optional[dict], turn: int, space: str, power: str) -> int:
    """Ships of this power in a place that lost a naval combat earlier in this impulse."""
    if not state or state.get("turn") != turn:
        return 0
    return sum(int(x.get("units") or 0) for x in state.get("lost_sea") or []
               if x.get("n") == state.get("n") and x.get("space") == space and x.get("power") == power)


# ── the action menu (games/tm/actions.py): what is left, what an action costs ──

def budget(state: Optional[dict], turn: int, player: str) -> Optional[dict]:
    """The impulse being spent, if it is this player's: {total, used, left}; None otherwise."""
    imp = impulse_of(state, turn)
    if imp is None or imp.get("player") != player:
        return None
    total = int(imp.get("cp") or 0) + sum(int(x.get("cp") or 0) for x in (imp.get("extensions") or []))
    used = sum(int(s.get("cp") or 0) for s in (imp.get("spent") or []))
    return {"total": total, "used": used, "left": max(0, total - used)}


def responded(state: Optional[dict], turn: int, player: str) -> bool:
    """The player played a response card in the impulse going on (after its card)."""
    if not state or state.get("turn") != turn:
        return False
    for e in reversed(state.get("log") or []):
        if e.get("kind") != "response":
            return False
        if e.get("player") == player:
            return True
    return False


def cp_now(state: Optional[dict], turn: int, player: str, action: str, cp: Optional[int],
           fleet: Optional[str] = None, start: Optional[str] = None) -> int:
    """What the action would really cost now in the player's impulse: nothing for a free
    one the event gave, or for a ship joining the Naval Move just taken (16.1)."""
    import copy
    _st, entry, _w = spend(copy.deepcopy(state), turn, player, action, cp=cp, fleet=fleet, start=start)
    return int(entry.get("cp") or 0)


def _only_kept(imp: dict, action: str, cp: Optional[int]) -> bool:
    """The CP an event gives "only" for some actions (TM-012's 8) do not pay for this one: just the CP of
    a resource that extends the impulse do (11.0), less what they already paid for."""
    only = (imp.get("grants") or {}).get("only")
    if not only or action in only or not cp:
        return False
    free = sum(int(x.get("cp") or 0) for x in imp.get("extensions") or [])
    others = sum(int(s.get("cp") or 0) for s in paid(imp) if s.get("action") not in only)
    return others + int(cp) > free


def only_refusal(state: Optional[dict], turn: int, player: str, action: str, cp: Optional[int]) -> Optional[str]:
    """Why the event's CP do not pay for this action, or None: the one test of the menu and the map."""
    imp = impulse_of(state, turn)
    if not imp or imp.get("player") != player or not _only_kept(imp, action, cp):
        return None
    g = imp["grants"]
    if imp.get("extensions") and not g.get("guanche_only"):
        return f"{int(imp.get('cp') or 0)} of this impulse's CP are only for naval actions ({g.get('only_label') or 'the event'})"
    return only_text(g)


def only_text(grants: dict) -> str:
    """Why the event's CP do not pay for an action it does not name (TM-012, TM-019, TM-033)."""
    what = "the Guanche units (21.8)" if grants.get("guanche_only") else "naval actions"
    return f"this impulse's CP ({grants.get('only_label') or 'the event'}) are only for {what}"


def may_spend(state: Optional[dict], turn: int, player: str, action: str, cp: Optional[int],
              fleet: Optional[str] = None, start: Optional[str] = None) -> Optional[str]:
    """Why the player may not take this action now, the rules enforced (11.0, 11.1),
    or None: only in its own impulse, and only with the CP the impulse has left. A
    player who just played a response card may do what it says, out of turn."""
    imp = impulse_of(state, turn)
    wet = rains_bar(state, turn, player, action)
    if wet:
        return wet
    if imp is None or imp.get("player") != player or (imp.get("done") and owes_card(state, turn, player)):
        if owes_card(state, turn, player) and not _owed_pays(state, turn, player, action, fleet, start):
            return "Play a card first: your impulse has no CP until you do (11.0, 11.1)"
        if responded(state, turn, player) or _owed_pays(state, turn, player, action, fleet, start):
            return None
        if state and state.get("turn") == turn and state.get("current") == player and not open_impulse(state, turn) \
                and headline_player(state, turn) is None:
            return "Play a card first: your impulse has no CP until you do (11.0, 11.1)"
        who = label(imp.get("player")) + "'s" if imp else "nobody's"
        return f"It is {who} impulse, not yours: you act in your own impulse, or with a response card (11.0)"
    if imp.get("done"):
        return "You have ended this impulse: its CP are gone (11.1)"
    need = cp_now(state, turn, player, action, cp, fleet=fleet, start=start)
    kept = only_refusal(state, turn, player, action, need)
    if kept:
        return kept
    left = budget(state, turn, player)["left"]
    if need > left:
        return f"{ACTIONS[action][0]} costs {need} CP and your impulse has {left} left (11.1)"
    return None


def cost_now(state: Optional[dict], turn: int, player: str, action: str, base: Optional[int] = None,
             what: Optional[str] = None) -> Optional[int]:
    """What the action costs now: its base, +1 when repeated with a resource's CP after the card already paid for it (11.0)."""
    base = ACTIONS[action][1] if base is None else base
    imp = impulse_of(state, turn)
    if base is None or imp is None or imp.get("player") != player:
        return base
    if int((imp.get("grants") or {}).get(action) or 0) > 0:
        return 0                                          # a free one the event gave (naval moves)
    return base + 1 if _repeated(imp, action, base, what) else base


# ── ending an impulse, and passing (11.0; the table's requests of 14 Dec 2026) ──
# A player ends his impulse with a button: the journal (and the push) says who is
# up next. A pass is for one impulse in the rulebook ("A power holding one or more
# cards that passes during an impulse does not have to continue to pass"); the
# player may also pass for good, for the rest of the Action Phase (CASTLE's pass
# before, the players who passed so being skipped). The phase is over once every
# player has passed in consecutive impulses, those passed for good counted in.

def open_impulse(state: Optional[dict], turn: int) -> Optional[dict]:
    """The impulse still under way (a card played, not ended, not a pass), or None."""
    e = impulse_of(state, turn)
    return e if e and e.get("kind") in OPEN + ("granted",) and not e.get("done") else None


def under_way(state: Optional[dict], turn: int, player: str) -> bool:
    """The player has an impulse not ended, also while another spends the CP its event gave him."""
    return any(e is not None and e.get("player") == player and not e.get("done")
               and e.get("kind") in OPEN + ("granted",)
               for e in (impulse_of(state, turn), impulse_of(state, turn, granted=False)))


def in_own_impulse(state: Optional[dict], turn: int, player: str) -> bool:
    """Before or during the player's own impulse: his to begin, the one before it over, or under way; not
    another's, even while he spends the CP its event gave him, nor the 3 CP of Strategic Foresight (28 Dec 2026)."""
    top, own = open_impulse(state, turn), impulse_of(state, turn, granted=False)
    if top:
        return top.get("player") == player and own is not None and own.get("player") == player and own.get("kind") != "anticipation"
    return bool(state) and state.get("turn") == turn and state.get("current") == player


def close(state: Optional[dict], turn: int, player: str) -> dict:
    """The player ends his impulse. Raises ValueError when no impulse of his is open."""
    st = dict(state or {})
    st["log"] = [dict(e) for e in (st.get("log") or [])]
    e = impulse_of(st, turn)
    if e is not None and e.get("kind") == "headline":
        raise ValueError("A Headline Event is ended in the Headlines panel")
    if e is None or e.get("player") != player or e.get("kind") not in ("ops", "event", "anticipation", "granted"):
        raise ValueError(f"{label(player)} has no impulse under way to end")
    if e.get("done"):
        raise ValueError(f"{label(player)} has already ended this impulse")
    st["log"][_last(st, turn)] = dict(e, done=True)
    if (e.get("grants") or {}).get("new_impulse") and not e["grants"].get("new_card") and not e.get("bonus_taken"):
        st["current"] = player            # Italian Renaissance (TM-080): his brand new impulse comes next
    return st


def free_moves(state: Optional[dict], turn: int, player: str) -> int:
    """The free naval moves the event gave that the player's impulse still has (TM-003, TM-011, TM-067, TM-092)."""
    return int(grants_of(state, turn, player).get("naval_move") or 0)


def cp_left(state: Optional[dict], turn: int, player: str) -> int:
    e = impulse_of(state, turn)
    if not e or e.get("player") != player:
        return 0
    total = int(e.get("cp") or 0) + sum(int(x.get("cp") or 0) for x in e.get("extensions") or [])
    return max(0, total - sum(int(x.get("cp") or 0) for x in e.get("spent") or []))


def everyone_passed(state: Optional[dict], turn: int, players, for_good: set) -> bool:
    """11.0: every player has passed in consecutive impulses (since the last card
    played); a player passed for good counts as passing."""
    if not state or state.get("turn") != turn:
        return False
    seen = set()
    for e in reversed(state.get("log") or []):
        if e.get("kind") == "response":
            continue
        if e.get("kind") != "pass":
            break
        seen.add(e.get("player"))
    return bool(seen) and set(players) <= seen | set(for_good)


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


ANY_CARD = "any"


def headline_takes(state: Optional[dict], turn: int, player: Optional[str], nid: Optional[str], deck: Optional[str] = "main") -> bool:
    """Whether this card may be played as the new impulse of the Headline under way (headline_new_card)."""
    x = headline_new_card(state, turn, player)
    return x is not None and (x == nid or x == ANY_CARD and (deck or "main") not in ("naval", "caravan"))


def headline_new_card(state: Optional[dict], turn: int, player: Optional[str]) -> Optional[str]:
    """The card that may be played in the same segment as the Headline that allows it (10: "Treat this
    segment as a normal impulse"): the one TM-005 has just retrieved ("playing or holding that card"; the
    owner's ruling of 26 Dec 2026), or ANY_CARD of the hand after Italian Renaissance ("Now play any card
    from your hand as a brand new impulse"; 28 Dec 2026). None when there is none, or it was played."""
    e = impulse_of(state, turn) or {}
    if e.get("kind") != "headline" or e.get("player") != player or e.get("bonus_taken"):
        return None
    g = e.get("grants") or {}
    return g.get("new_card") or (ANY_CARD if g.get("new_impulse") else None)


def new_impulse_problem(state: Optional[dict], turn: int, player: str, nid: str) -> Optional[str]:
    """TM-005: the impulse under way goes on only with the card retrieved, "playing or holding that card"."""
    e = impulse_of(state, turn) or {}
    g = e.get("grants") or {}
    if e.get("player") != player or e.get("done") or e.get("bonus_taken") or g.get("new_card") in (None, nid):
        return None
    return f"Only the card just retrieved ({g.get('new_card_name') or g['new_card']}) may be played in this impulse (TM-005). End it, or play that card"


def resource_barred(e: dict) -> Optional[str]:
    """Why no resource extends this impulse: its card was cancelled (TM-062), or the card itself says so."""
    if e.get("no_extend"):
        return f"This impulse cannot be extended: its card was cancelled by {e['no_extend']} (TM-062)"
    if (e.get("grants") or {}).get("no_resource"):
        return "Supply Shortage, played as an event, does not let you extend this impulse with a resource (TM-094)"
    return None


def may_play(state: Optional[dict], turn: int, player: str, for_good, resource: bool = False) -> Optional[str]:
    """Why the player may not play a card now in the Action Phase, the rules enforced
    (11.0), or None. A card (for CP or as an event) only in his own impulse, once the
    one before has ended; a resource only to extend his own impulse, after its card.
    Response and Combat cards are not asked here: they are played out of turn."""
    st = state if state and state.get("turn") == turn else fresh(turn, set(for_good))
    mine = impulse_of(st, turn)
    if resource:
        if mine and mine.get("player") == player and mine.get("kind") in OPEN and not mine.get("done"):
            why = resource_barred(mine)
            if why:
                return why
            if mine.get("extensions") or mine.get("special_ext") or signed_before(st, turn, mine):
                # "by playing one of those resources"; 18.8 "assuming the impulse has not already been extended"
                return "This impulse was already extended: one resource an impulse (11.0, 18.8)"
            return unspent_problem(mine)
        return "A resource extends only your own impulse, after the card you played in it (11.0)"
    if player in set(for_good):
        return "You have passed for the rest of the Action Phase: take it back (Resume) to play again"
    o = open_impulse(st, turn)
    if o and o.get("player") != player:
        return f"{_cap(label(o.get('player')))}'s impulse is still under way: wait for it to end (11.0)"
    if o:
        if o.get("kind") == "granted":
            return f"You are spending the CP of {o.get('card')}: end them first (End impulse)"
        if (o.get("grants") or {}).get("new_impulse") and not o.get("bonus_taken"):
            return None                       # Italian Renaissance (TM-080): a brand new impulse
        return "Your impulse is under way: one card an impulse (11.0). End it, or extend it with a resource"
    cur = st.get("current")
    if cur and cur != player:
        return f"It is {label(cur)}'s impulse, not yours (11.0: impulses in the order Muslim, Portugal, Spain, France)"
    return None

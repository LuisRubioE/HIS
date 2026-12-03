"""Castles of Sand: the year, as the Guidebook runs it (TURNS).

New Year: the draw (decks.new_year), then
  bid    each player secretly bids CP for the turn order; the bids are revealed
         together when all are in, and paid;
  order  from the highest bidder to the lowest (ties: the earlier in the turn
         order first), each stays where they are or swaps places with a player
         who has not chosen yet;
  main   each player puts one Main Event face down and adds its CP to the pool.
Then six turns, each a player phase and an interim:
  player the dominant player reveals their face-down Main Event; then the
         active player acts (a council action: 2 CP per council token already
         spent, then one token is spent) or passes, and the token goes round
         in turn order; when the dominant player passes they gain 5 CP and the
         interim begins;
  interim the season's event, by hand; ending it hands the dominant player
         token to the next in the turn order. After the sixth interim the year
         is over: CASTLE's next turn is the next year.

Proxies (powers with no player; Guidebook 2.2 and the Player Phase): the
server passes for a proxy that is the active player; a proxy that is dominant
passes on its first turn of the token and goes to the interim on its second;
on its turn the ruling player resolves the top card of the Main Event deck
instead of a face-down card.
The Ruling Player token (Guidebook 3.3) goes to the first player in the turn
order once the order is set; after each single choice it is passed to the next
player in turn order.

Optional rules (cos.options, set before any bid of the year is in):
  initiative "option1"  from the lowest bidder up, each stays or takes any
                        position, the others shifting to make room;
             "option2"  from the lowest bidder up, each stays or swaps with
                        any other power;
  ruling_bid            a second secret bid: the highest wins the Ruling Player
                        token (both bids are paid);
  pass_time             when every player bids 0 (not in the scenario's first
                        New Year), time passes: one exploding pip die per
                        player; a total up to the number of players is a short
                        pass (1 year), more a long pass (5 years).
Ties go to the power higher in the turn order (Guidebook 3): it counts as the
higher bidder, so it picks first in the standard rule and later in options 1
and 2, which go from the lowest bidder up.

Public state: game_variables.cos (stage, order, dominant, active, cp, council,
bids_in, bids, picks, main_set, revealed, ruling, options, pass_time). Secret state, never sent with the
game (schemas._scrub_game_variables): game_variables.cos_secret =
{"bids": {power: n}, "ruling_bids": {power: n},
"main": {power: {"id": card instance, "cp": n}}}.
Nothing here enforces the event texts: the board and the cards are moved by hand.
"""
import copy
from typing import Callable, Dict, List, Optional, Tuple

from . import setup as COS

SECRET = "cos_secret"
STAGES = ("bid", "order", "main", "player", "interim", "year_end", "pass_time")
INITIATIVE = {"standard": "Highest bidder first: stay, or swap with a player who has not chosen",
              "option1": "Lowest bidder first: stay, or take any position (the others shift)",
              "option2": "Lowest bidder first: stay, or swap with any other power"}
OPTION_TEXT = {
    "ruling_bid": "Bidding for Ruling Player: a second secret bid, the highest wins the Ruling Player token",
    "pass_time": "Pass Time / Period of Peace: if all players bid 0, time passes (1 or 5 years)",
}
SHORT_PASS = [
    "All locations under siege surrender and are occupied; the defending units go on the turn track",
    "Crusade and jihad nobles go to their current target, devastating the path; roll a die: even, "
    "disband the units and econ there and fully convert it; odd, remove half and place it under siege. "
    "Then remove half of each crusade's or jihad's units and econ",
    "Turn track up 1 year (units on that year return to their pools); deactivate all minor powers; "
    "mercenaries and militia return to their pools",
    "Remove half of the depletion in each theater; each major power removes 2 devastation or unrest in "
    "its theater, then the ruling player removes 2 in each theater",
    "Major powers earn trade and harvest income and may repay loans; empires roll on their focus tables",
    "Remove 5 build or demolition tokens from each project and one +1 from each truce and loan tracker; "
    "refresh all campaign tokens",
    "In turn order, each player may play a mandatory Main Event and add its CP, or discard a "
    "non-mandatory one; each may discard 1 reaction",
]
LONG_PASS = [
    "All locations under siege surrender: fully convert them to the besieging power",
    "For each crusade or jihad target roll a die: even, fully convert it to the crusade or jihad; all "
    "crusade and jihad units, nobles and econ go back to their pools",
    "Turn track up 5 years; deactivate all minor powers; units on the turn track, crusade and jihad units "
    "and nobles, militia, mercenaries and garrisons go back to their pools",
    "Each major power moves its nobles to the capital or a regional center in their titled area, with "
    "their guards; each noble's econ becomes 3; half of the professional units go back to the pools, "
    "the rest are spread among nobles or owned regional centers",
    "Remove all depletion; each power removes 4 devastation or unrest in its theater, and the ruling "
    "player 4 in each theater",
    "Major powers earn trade and harvest income twice and repay all loans; empires roll twice on their "
    "focus tables",
    "Remove all alliances and timers (loans, truces, build and demolition tokens); refresh all campaign tokens",
    "+1 to all complete trade routes",
    "Each major power fully converts one owned location to its culture and two adjacent locations to its "
    "political control",
    "Each minor power fully converts one adjacent location to its political control (the ruling player "
    "chooses until each has moved)",
    "Each patriarch fully converts one location within 2 areas (the ruling player chooses for "
    "uncontrolled patriarchs)",
    "The ruling player adjusts 12 relationships up or down 1",
    "In turn order, each player plays a mandatory Main Event without gaining CP until none is left, then "
    "discards the Main and reaction events and draws a new hand of 3 of each; each player gains 10 CP",
    "The ruling player disbands one noble from each player",
]
PASS_GAIN = 5            # the dominant player's pass (Player Phase, Action Phase 1.2)
COUNCIL_STEP = 2         # CP per council token already spent (Player Phase, Act)


def _label(f: Optional[str]) -> str:
    return COS.LABELS.get(f, f or "no one")


def _cos(gv: dict) -> dict:
    return gv.setdefault("cos", {})


def _secret(gv: dict) -> dict:
    s = gv.setdefault(SECRET, {})
    s.setdefault("bids", {})
    s.setdefault("main", {})
    s.setdefault("ruling_bids", {})
    return s


def options(gv: dict) -> dict:
    o = dict((gv.get("cos") or {}).get("options") or {})
    o.setdefault("initiative", "standard")
    o.setdefault("ruling_bid", False)
    o.setdefault("pass_time", False)
    return o


def set_option(gv: dict, key: str, value) -> List[str]:
    """Choose an optional rule: only while the year's bidding is open and no
    bid is in, so it never changes under a player's feet."""
    cos = _cos(gv)
    if cos.get("stage") != "bid" or cos.get("bids_in"):
        raise ValueError("The optional rules are chosen at the New Year, before any bid is in")
    o = options(gv)
    if key == "initiative":
        if value not in INITIATIVE:
            raise ValueError("The initiative rules are " + ", ".join(INITIATIVE))
        line = f"Initiative: {INITIATIVE[value]}"
    elif key in OPTION_TEXT:
        if not isinstance(value, bool):
            raise ValueError("On or off")
        line = f"{OPTION_TEXT[key].split(':')[0]}: {'on' if value else 'off'}"
    else:
        raise ValueError(f"No optional rule {key!r}")
    o[key] = value
    cos["options"] = o
    return [line]


def start_year(gv: dict) -> List[str]:
    """Open the bidding of a new year. A power with no player bids 0, stays
    where it is in the turn order and puts no Main Event down."""
    cos = _cos(gv)
    cos.setdefault("order", list(COS.ORDER))
    cos.update(stage="bid", turn_in_year=1, bids_in=[], bids=None, picks=None, main_set=[],
               active=None, revealed=False, passed=[], dominant=cos["order"][0], dom_passed=False,
               ruling_bids=None, ruling_won=None, pass_time=None)
    sec = gv.get(SECRET) or {}
    sec.update(bids={}, main={})                 # a battle's secret tactics, if any, stay
    sec.pop("ruling_bids", None)
    gv[SECRET] = sec
    return ["The bidding for the turn order is open"]


def _need(cos: dict, stage: str) -> None:
    if cos.get("stage") != stage:
        raise ValueError(f"Not now: the year is at {cos.get('stage') or 'its start'}, not {stage}")


def bid(gv: dict, faction: str, n: int, seated: List[str], ruling: Optional[int] = None,
        dice: Optional[Callable[[int, int], List[int]]] = None) -> Tuple[List[str], Optional[dict]]:
    """A secret bid (and, with the optional rule, a bid for the Ruling Player);
    it may be changed until the last one is in. When all are in, they are
    revealed and paid, and the order picks begin, or time passes."""
    cos = _cos(gv)
    _need(cos, "bid")
    opt = options(gv)
    cp = int((cos.get("cp") or {}).get(faction, 0))
    r = 0 if ruling is None else ruling
    if not isinstance(n, int) or n < 0 or not isinstance(r, int) or r < 0:
        raise ValueError("A bid is a whole number of CP, 0 or more")
    if r and not opt["ruling_bid"]:
        raise ValueError("Bidding for the Ruling Player is not in use")
    if n + r > cp:
        raise ValueError(f"You have {cp} CP")
    sec = _secret(gv)
    sec["bids"][faction] = n
    sec["ruling_bids"][faction] = r
    if faction not in cos["bids_in"]:
        cos["bids_in"] = cos["bids_in"] + [faction]
    order = cos.get("order") or list(COS.ORDER)
    if not all(f in sec["bids"] for f in order if f in seated):
        return [f"{_label(faction)} has bid"], None
    bids = {f: int(sec["bids"].get(f, 0)) for f in order}
    rbids = {f: int(sec["ruling_bids"].get(f, 0)) for f in order} if opt["ruling_bid"] else None
    for f in order:
        cos["cp"][f] = int(cos["cp"].get(f, 0)) - bids[f] - (rbids[f] if rbids else 0)
    queue = sorted(order, key=lambda f: (-bids[f], order.index(f)))
    if opt["initiative"] != "standard":
        queue.reverse()                            # from the lowest bidder up
    sec["bids"], sec["ruling_bids"] = {}, {}
    lines = [f"{_label(faction)} has bid", "The bids are revealed: " +
             ", ".join(f"{_label(f)} {bids[f]}" for f in sorted(order, key=lambda f: (-bids[f], order.index(f))))]
    won = None
    if rbids:
        best = max(rbids.values())
        won = next((f for f in order if rbids[f] == best and f in seated), None) if best > 0 else None
        lines.append("The bids for the Ruling Player: " + ", ".join(f"{_label(f)} {rbids[f]}" for f in order if f in seated)
                     + (f"; {_label(won)} wins the token" if won else "; no one bid: it goes to the first player"))
    cos.update(bids=bids, ruling_bids=rbids, ruling_won=won)
    if (opt["pass_time"] and dice is not None and not cos.get("first_new_year")
            and all(bids[f] == 0 for f in order if f in seated)):
        lines += _pass_time(cos, [f for f in order if f in seated], dice)
        return lines, bids
    cos.update(stage="order", picks={"queue": queue, "done": []})
    _skip_unseated_picks(cos, seated)
    if cos["stage"] == "main":
        lines += _order_set(cos, seated)
    return lines, bids


def _pass_time(cos: dict, players: List[str], dice) -> List[str]:
    """Pass Time / Period of Peace: one exploding pip die per player."""
    from . import battle as BT
    r = BT.roll("pip", max(1, len(players)), dice)
    short = r["total"] <= len(players)
    cos.update(stage="pass_time", active=None, pass_time={
        "faces": r["faces"], "total": r["total"], "players": len(players), "kind": "short" if short else "long",
        "years": 1 if short else 5, "steps": SHORT_PASS if short else LONG_PASS})
    return [f"Every player bid 0: time passes. Pip dice {BT.describe(r)} against {len(players)} players: "
            + ("a short pass, 1 year of inward focus" if short else "a long pass, 5 years of inward focus")]


def end_pass_time(gv: dict) -> List[str]:
    cos = _cos(gv)
    _need(cos, "pass_time")
    years = (cos.get("pass_time") or {}).get("years", 1)
    cos.update(stage="year_end", active=None)
    return [f"The period of peace is over ({years} year{'s' if years > 1 else ''}): "
            "the next CASTLE turn is the New Year"]


def picker(cos: dict) -> Optional[str]:
    p = cos.get("picks") or {}
    return next((f for f in p.get("queue", []) if f not in p.get("done", [])), None)


def _order_set(cos: dict, seated: List[str]) -> List[str]:
    """The order is set: the first player or proxy holds the Dominant and Active
    Player tokens; the Ruling Player token goes to the first player in the turn
    order, or to the winner of its bid."""
    first = next((f for f in cos["order"] if f in seated), None)
    cos["ruling"] = cos.get("ruling_won") or first
    return ["The turn order: " + ", ".join(_label(f) for f in cos["order"])
            + (f". {_label(cos['ruling'])} holds the Ruling Player token" if cos["ruling"] else "")]


def _skip_unseated_picks(cos: dict, seated: List[str]) -> None:
    """Powers with no player stay where they are."""
    while cos.get("stage") == "order":
        f = picker(cos)
        if f is None or f in seated:
            break
        cos["picks"]["done"].append(f)
        _after_pick(cos)


def _after_pick(cos: dict) -> None:
    if picker(cos) is None:
        cos.update(stage="main", dominant=cos["order"][0])


def pick(gv: dict, faction: str, swap_with: Optional[str], seated: List[str], to: Optional[int] = None) -> List[str]:
    cos = _cos(gv)
    _need(cos, "order")
    if picker(cos) != faction:
        raise ValueError(f"It is {_label(picker(cos))}'s choice now")
    rule = options(gv)["initiative"]
    order = cos["order"]
    if to is not None:
        if rule != "option1":
            raise ValueError("Taking any position is the optional Initiative rule, option 1")
        if not isinstance(to, int) or not 1 <= to <= len(order):
            raise ValueError(f"A position from 1 to {len(order)}")
        order.remove(faction)
        order.insert(to - 1, faction)
        line = f"{_label(faction)} takes position #{to}; the others shift"
    elif swap_with:
        if rule == "option1":
            raise ValueError("With Initiative option 1, take a position instead of swapping")
        if swap_with not in order or swap_with == faction:
            raise ValueError("Swap with another power in the turn order")
        if rule == "standard" and swap_with in cos["picks"]["done"]:
            raise ValueError(f"{_label(swap_with)} has already chosen")
        i, j = order.index(faction), order.index(swap_with)
        order[i], order[j] = order[j], order[i]
        line = f"{_label(faction)} swaps places with {_label(swap_with)}: now #{j + 1}"
    else:
        line = f"{_label(faction)} stays #{order.index(faction) + 1}"
    cos["picks"]["done"].append(faction)
    _after_pick(cos)
    _skip_unseated_picks(cos, seated)
    lines = [line]
    if cos["stage"] == "main":
        lines += _order_set(cos, seated)
    return lines


def pass_ruling(gv: dict, faction: str, seated: List[str]) -> List[str]:
    """The ruling player has made a single choice: the token goes to the next
    player in turn order."""
    cos = _cos(gv)
    holder = cos.get("ruling")
    if holder and holder in seated and holder != faction:
        raise ValueError(f"{_label(holder)} holds the Ruling Player token")
    order = cos.get("order") or list(COS.ORDER)
    start = holder if holder in order else faction
    i = order.index(start)
    nxt = next((f for f in order[i + 1:] + order[:i + 1] if f in seated), None)
    cos["ruling"] = nxt
    return [f"The Ruling Player token passes to {_label(nxt)}"]


def choose_main(gv: dict, faction: str, inst_id: int, value: int, seated: List[str]) -> List[str]:
    """Put a Main Event face down and add its CP to the pool. It may be changed
    until everyone has chosen (the CP follow the card)."""
    cos = _cos(gv)
    _need(cos, "main")
    sec = _secret(gv)
    old = sec["main"].get(faction)
    if old:
        cos["cp"][faction] = int(cos["cp"].get(faction, 0)) - int(old.get("cp") or 0)
    sec["main"][faction] = {"id": int(inst_id), "cp": int(value)}
    cos["cp"][faction] = int(cos["cp"].get(faction, 0)) + int(value)
    if faction not in cos["main_set"]:
        cos["main_set"] = cos["main_set"] + [faction]
    lines = [f"{_label(faction)} puts a Main Event face down ({value:+d} CP)" if not old else
             f"{_label(faction)} changes the face-down Main Event ({value:+d} CP)"]
    if all(f in cos["main_set"] for f in seated):
        _begin_turn(cos, 1)
        lines.append(_turn_line(cos, seated))
    return lines


def _turn_line(cos: dict, seated: Optional[List[str]]) -> str:
    d = cos["dominant"]
    if seated is not None and d not in seated:
        return (f"Turn {cos['turn_in_year']}: {_label(d)} is dominant, a proxy: the ruling player "
                "resolves the top card of the Main Event deck")
    return f"Turn {cos['turn_in_year']}: {_label(d)} is the dominant player"


def _begin_turn(cos: dict, t: int) -> None:
    order = cos["order"]
    dom = order[(t - 1) % len(order)]
    cos.update(stage="player", turn_in_year=t, dominant=dom, active=dom, revealed=False, passed=[], dom_passed=False)


def reveal(gv: dict, faction: str) -> Optional[int]:
    """The dominant player's face-down Main Event: returns its card instance,
    or None when the power has none (no player, or none was put down)."""
    cos = _cos(gv)
    _need(cos, "player")
    if faction != cos.get("dominant"):
        raise ValueError(f"{_label(cos.get('dominant'))} is the dominant player")
    if cos.get("revealed"):
        raise ValueError("The Main Event of this turn is already revealed")
    cos["revealed"] = True
    m = _secret(gv)["main"].pop(faction, None)
    return int(m["id"]) if m else None


def reveal_proxy(gv: dict, seated: List[str]) -> str:
    """A proxy's turn: the ruling player resolves the top card of the Main
    Event deck (the caller flips it). Returns the proxy."""
    cos = _cos(gv)
    _need(cos, "player")
    d = cos.get("dominant")
    if d in seated:
        raise ValueError(f"{_label(d)} has a player: they reveal their own Main Event")
    if cos.get("revealed"):
        raise ValueError("The Main Event of this turn is already revealed")
    cos["revealed"] = True
    return d


def proxies(gv: dict, seated: List[str]) -> List[str]:
    """Proxies pass (Player Phase, Action Phase): one that is merely active
    passes the token on; the dominant proxy does so on its first pass and on
    its second the interim begins."""
    cos = _cos(gv)
    lines = []
    for _ in range(4 * len(cos.get("order") or COS.ORDER)):
        if cos.get("stage") != "player" or not cos.get("revealed"):
            break
        a = cos.get("active")
        if a in seated:
            break
        if a == cos["dominant"]:
            if cos.get("dom_passed"):
                cos.update(stage="interim", active=None)
                lines += [f"{_label(a)}, a proxy and the dominant power, passes again",
                          f"Interim of turn {cos['turn_in_year']}: {COS.SEASONS[cos['turn_in_year']]}"]
                break
            cos["dom_passed"] = True
        else:
            cos["passed"] = cos.get("passed", []) + [a]
        cos["active"] = _next(cos, a)
        lines.append(f"{_label(a)} (a proxy) passes; {_label(cos['active'])} is the active player")
    return lines


def _next(cos: dict, f: str) -> str:
    order = cos["order"]
    return order[(order.index(f) + 1) % len(order)]


def act(gv: dict, faction: str, council: str) -> Tuple[List[str], int]:
    """A council action: pay 2 CP per council token already spent, spend this
    one, and the active player token moves on. Returns (lines, cost)."""
    cos = _cos(gv)
    _need(cos, "player")
    _active_check(cos, faction)
    tokens = cos.setdefault("council", {}).setdefault(faction, {c: "ready" for c in COS.COUNCIL})
    if council not in COS.COUNCIL:
        raise ValueError("The council tokens are " + ", ".join(COS.COUNCIL))
    if tokens.get(council) != "ready":
        raise ValueError(f"The {council} council token is spent: refresh it first (15 CP)")
    cost = COUNCIL_STEP * sum(1 for v in tokens.values() if v != "ready")
    cp = int(cos["cp"].get(faction, 0))
    if cost > cp:
        raise ValueError(f"Calling a council costs {cost} CP; you have {cp}")
    cos["cp"][faction] = cp - cost
    tokens[council] = "spent"
    cos["active"] = _next(cos, faction)
    return [f"{_label(faction)} calls a {council} council ({cost} CP)",
            f"{_label(cos['active'])} is the active player"], cost


def pass_(gv: dict, faction: str) -> List[str]:
    cos = _cos(gv)
    _need(cos, "player")
    _active_check(cos, faction)
    if faction == cos["dominant"]:
        cos["cp"][faction] = int(cos["cp"].get(faction, 0)) + PASS_GAIN
        cos.update(stage="interim", active=None)
        return [f"{_label(faction)}, the dominant player, passes and gains {PASS_GAIN} CP",
                f"Interim of turn {cos['turn_in_year']}: {COS.SEASONS[cos['turn_in_year']]}"]
    cos["passed"] = cos.get("passed", []) + [faction]
    cos["active"] = _next(cos, faction)
    return [f"{_label(faction)} passes", f"{_label(cos['active'])} is the active player"]


def _active_check(cos: dict, faction: str) -> None:
    if not cos.get("revealed"):
        raise ValueError(f"First {_label(cos['dominant'])} reveals the Main Event of the turn")
    if faction != cos.get("active"):
        raise ValueError(f"{_label(cos.get('active'))} is the active player")


def end_interim(gv: dict, seated: Optional[List[str]] = None) -> List[str]:
    cos = _cos(gv)
    _need(cos, "interim")
    t = int(cos.get("turn_in_year") or 1)
    if t < 6:
        _begin_turn(cos, t + 1)
        return [_turn_line(cos, seated)]
    cos.update(stage="year_end", active=None)
    return ["The year is over: the next CASTLE turn is the New Year"]


def refresh_council(gv: dict, faction: str, council: str, cost: int = 15) -> List[str]:
    """15 CP: refresh a council token (Actions, Command Points 3)."""
    cos = _cos(gv)
    tokens = cos.setdefault("council", {}).setdefault(faction, {c: "ready" for c in COS.COUNCIL})
    if tokens.get(council) == "ready":
        raise ValueError(f"The {council} council token is ready")
    cp = int(cos["cp"].get(faction, 0))
    if cost > cp:
        raise ValueError(f"Refreshing a council token costs {cost} CP; you have {cp}")
    cos["cp"][faction] = cp - cost
    tokens[council] = "ready"
    return [f"{_label(faction)} refreshes the {council} council token ({cost} CP)"]


def mine(gv: dict, faction: str) -> dict:
    """What only this power sees: its bid and its face-down Main Event."""
    sec = gv.get(SECRET) or {}
    return {"bid": (sec.get("bids") or {}).get(faction),
            "ruling_bid": (sec.get("ruling_bids") or {}).get(faction),
            "main": (sec.get("main") or {}).get(faction)}


def public_copy(gv: dict) -> dict:
    return copy.deepcopy(gv.get("cos") or {})

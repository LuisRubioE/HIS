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

Public state: game_variables.cos (stage, order, dominant, active, cp, council,
bids_in, bids, picks, main_set, revealed). Secret state, never sent with the
game (schemas._scrub_game_variables): game_variables.cos_secret =
{"bids": {power: n}, "main": {power: {"id": card instance, "cp": n}}}.
Nothing here enforces the event texts: the board and the cards are moved by hand.
"""
import copy
from typing import Dict, List, Optional, Tuple

from . import setup as COS

SECRET = "cos_secret"
STAGES = ("bid", "order", "main", "player", "interim", "year_end")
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
    return s


def start_year(gv: dict) -> List[str]:
    """Open the bidding of a new year. A power with no player bids 0, stays
    where it is in the turn order and puts no Main Event down."""
    cos = _cos(gv)
    cos.setdefault("order", list(COS.ORDER))
    cos.update(stage="bid", turn_in_year=1, bids_in=[], bids=None, picks=None, main_set=[],
               active=None, revealed=False, passed=[], dominant=cos["order"][0])
    sec = gv.get(SECRET) or {}
    sec.update(bids={}, main={})                 # a battle's secret tactics, if any, stay
    gv[SECRET] = sec
    return ["The bidding for the turn order is open"]


def _need(cos: dict, stage: str) -> None:
    if cos.get("stage") != stage:
        raise ValueError(f"Not now: the year is at {cos.get('stage') or 'its start'}, not {stage}")


def bid(gv: dict, faction: str, n: int, seated: List[str]) -> Tuple[List[str], Optional[dict]]:
    """A secret bid; it may be changed until the last one is in. When all are
    in, they are revealed and paid, and the order picks begin."""
    cos = _cos(gv)
    _need(cos, "bid")
    cp = int((cos.get("cp") or {}).get(faction, 0))
    if not isinstance(n, int) or n < 0:
        raise ValueError("A bid is a whole number of CP, 0 or more")
    if n > cp:
        raise ValueError(f"You have {cp} CP")
    sec = _secret(gv)
    sec["bids"][faction] = n
    if faction not in cos["bids_in"]:
        cos["bids_in"] = cos["bids_in"] + [faction]
    order = cos.get("order") or list(COS.ORDER)
    if not all(f in sec["bids"] for f in order if f in seated):
        return [f"{_label(faction)} has bid"], None
    bids = {f: int(sec["bids"].get(f, 0)) for f in order}
    for f, b in bids.items():
        cos["cp"][f] = int(cos["cp"].get(f, 0)) - b
    queue = sorted(order, key=lambda f: (-bids[f], order.index(f)))
    cos.update(stage="order", bids=bids, picks={"queue": queue, "done": []})
    sec["bids"] = {}
    _skip_unseated_picks(cos, seated)
    return [f"{_label(faction)} has bid", "The bids are revealed: " +
            ", ".join(f"{_label(f)} {bids[f]}" for f in queue)], bids


def picker(cos: dict) -> Optional[str]:
    p = cos.get("picks") or {}
    return next((f for f in p.get("queue", []) if f not in p.get("done", [])), None)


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


def pick(gv: dict, faction: str, swap_with: Optional[str], seated: List[str]) -> List[str]:
    cos = _cos(gv)
    _need(cos, "order")
    if picker(cos) != faction:
        raise ValueError(f"It is {_label(picker(cos))}'s choice now")
    order = cos["order"]
    if swap_with:
        if swap_with not in order or swap_with == faction:
            raise ValueError("Swap with another power in the turn order")
        if swap_with in cos["picks"]["done"]:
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
        lines.append("The turn order: " + ", ".join(_label(f) for f in cos["order"]))
    return lines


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
        lines.append(f"Turn 1: {_label(cos['dominant'])} is the dominant player")
    return lines


def _begin_turn(cos: dict, t: int) -> None:
    order = cos["order"]
    dom = order[(t - 1) % len(order)]
    cos.update(stage="player", turn_in_year=t, dominant=dom, active=dom, revealed=False, passed=[])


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


def end_interim(gv: dict) -> List[str]:
    cos = _cos(gv)
    _need(cos, "interim")
    t = int(cos.get("turn_in_year") or 1)
    if t < 6:
        _begin_turn(cos, t + 1)
        return [f"Turn {t + 1}: {_label(cos['dominant'])} is the dominant player"]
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
            "main": (sec.get("main") or {}).get(faction)}


def public_copy(gv: dict) -> dict:
    return copy.deepcopy(gv.get("cos") or {})

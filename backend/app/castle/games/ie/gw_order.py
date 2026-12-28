"""Imperial Elegy, the Great War's turn order with its bonus impulses (25.7, 25.7.1, 29.3, 30.1). Pure.

The order is a list of slots: a power, or a bonus impulse of an alliance ("bonus_ta1", "bonus_te2"...).
gw["slots"] holds it for the whole war, war["slots"] for the GW turn under way; the powers alone stay in
gw["order"] and war["initiative"]. A Great War begun without slots goes on without them until its next
Planning Step.

While the turn is a bonus impulse's, war["turn_of"] is its name: any player of that alliance with a war
budget may act (the first that does takes it: war["bonus"] keeps the slot, turn_of is that player), or let
it go without spending (war["bonus_passed"]); it is over when one has acted or all have let it go.

Readings:
  - an alliance with n players fewer has n bonus impulses, in the places its missing players would have;
  - Italy and the US are no players: they make no difference to the count and take no bonus impulse.
"""
from typing import Dict, List, Optional

PLAYERS = ("germany", "uk", "france", "austria", "russia", "ottoman")
LAST = ("usa", "italy")
SIDE = {"ta": "attacker", "te": "defender"}
LABEL = {"ta": "the Triple Alliance's bonus impulse", "te": "the Triple Entente's bonus impulse"}


def is_bonus(x: Optional[str]) -> bool:
    return isinstance(x, str) and x.startswith("bonus_")


def alliance(x: str) -> str:
    return x[6:8]


def label(x: str) -> str:
    return LABEL.get(alliance(x), x)


def _new(slots: List[str], a: str) -> str:
    n = 1
    while f"bonus_{a}{n}" in slots:
        n += 1
    return f"bonus_{a}{n}"


def _tail(slots: List[str]) -> int:
    """Where the players' part ends (26.3: the US and Italy go last)."""
    return next((i for i, x in enumerate(slots) if x in LAST), len(slots))


def slots(sides: Dict[str, List[str]], order: List[str], first: Optional[str]) -> List[str]:
    """The order of the players (already alternating) with a bonus impulse where an alliance runs out."""
    left = {a: [p for p in order if p in PLAYERS and p in (sides.get(a) or [])] for a in ("ta", "te")}
    if not left["ta"] or not left["te"]:
        return list(order)
    a = first if first in left else "ta"
    b = "te" if a == "ta" else "ta"
    out: List[str] = []
    for i in range(max(len(left["ta"]), len(left["te"]))):
        for x in (a, b):
            out.append(left[x][i] if i < len(left[x]) else _new(out, x))
    return out + [p for p in order if p not in PLAYERS]


def order_of(sl: List[str]) -> List[str]:
    return [x for x in sl if not is_bonus(x)]


def out(sl: List[str], p: str, a: Optional[str]) -> List[str]:
    """30.1: p's place becomes a bonus impulse of its alliance; if both alliances would have one, one of
    each goes and the order closes up. Italy and the US just leave."""
    if p not in sl:
        return list(sl)
    if p not in PLAYERS or not a:
        return [x for x in sl if x != p]
    b = "te" if a == "ta" else "ta"
    theirs = [x for x in sl if is_bonus(x) and alliance(x) == b]
    if theirs:
        return [x for x in sl if x not in (p, theirs[-1])]
    return [_new(sl, a) if x == p else x for x in sl]


def join(sl: List[str], p: str, a: str, n: Dict[str, int]) -> List[str]:
    """29.3: p takes the lowest place no player has: its alliance's bonus impulse where there is one, else the
    next after the last; the other alliance gains a bonus impulse if it is outnumbered now. n: the players
    of each alliance, p counted."""
    sl = [x for x in sl if x != p]
    b = "te" if a == "ta" else "ta"
    mine = next((x for x in sl if is_bonus(x) and alliance(x) == a), None)
    if mine:
        sl = [p if x == mine else x for x in sl]
    else:
        sl.insert(_tail(sl), p)
    theirs = [x for x in sl if is_bonus(x) and alliance(x) == b]
    if n.get(a, 0) - n.get(b, 0) > len(theirs):
        sl.insert(_tail(sl), _new(sl, b))
    return sl


# ── the GW turn under way (war_moves.py) ─────────────────────────────────────

def _budget(war: dict, p: str) -> int:
    try:
        return int((war.get("budget") or {}).get(p) or 0)
    except (TypeError, ValueError):
        return 0


def of_war(war: dict) -> List[str]:
    """The slots of the GW turn, with whoever has joined or gone since."""
    init = [p for p in war.get("initiative") or [] if isinstance(p, str)]
    sl = [x for x in war.get("slots") or [] if is_bonus(x) or (x in init and x in PLAYERS)]
    sl += [p for p in init if p in PLAYERS and p not in sl]
    return sl + [p for p in init if p not in PLAYERS]


def takers(war: dict, x: str) -> List[str]:
    """The players that may still act in the bonus impulse x."""
    gone = set(war.get("knocked_out") or []) | set(war.get("bonus_passed") or [])
    return [p for p in (war.get("sides") or {}).get(SIDE[alliance(x)]) or []
            if p in PLAYERS and p not in gone and _budget(war, p) > 0]


def may_take(war: dict, p: Optional[str]) -> bool:
    x = war.get("turn_of")
    return is_bonus(x) and p in takers(war, x)


def usable(war: dict, x: str) -> bool:
    if is_bonus(x):
        return bool(takers(war, x))
    return x not in (war.get("knocked_out") or []) and _budget(war, x) > 0


def first(war: dict) -> Optional[str]:
    return next((x for x in of_war(war) if usable(war, x)), None)


def after(war: dict, cur: Optional[str]) -> Optional[str]:
    """The slot that comes after cur."""
    war.pop("bonus_passed", None)
    sl = of_war(war)
    k = sl.index(cur) + 1 if cur in sl else 0
    return next((x for x in sl[k:] + sl[:k] if usable(war, x)), None)

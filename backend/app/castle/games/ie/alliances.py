"""IE: the Alliance Resolution Step (8.6), apart from the database (Phase 2,
PR 7b-2; docs/CASTLE_FASE2_DISENO.md section 15). The rulebook 8.1, 8.4, 8.5,
8.6, 8.6.1 and the example 8.7.

  - The powers (the players, and Italy once unified) are resolved from the one
    with the most influence on the MPIT (its three markers added) down; ties by
    turn order (4.3: GE, UK, FR, AU, RU, OT), Italy after them (a decision of
    ours: the rulebook does not place it).
  - One kind of influence of 1 or more: the power shifts that way, without a
    roll. Two or three: a die for each of them, plus its influence; it shifts
    towards the highest result. A tie: its player chooses among the tied ones
    (Italy rerolls). Highest minus second highest 10 or more: two shifts.
  - A shift goes to the next box that way on the Alliance Track (TA committed,
    TA aligned, Neutral, TE aligned, TE committed): towards the other alliance
    it goes to Neutral first; towards Neutrality it stops there. No shift into
    an alliance that has three player powers (8.4; Italy is not counted and is
    not stopped). A roll that could change nothing is not made (8.7: "no roll is
    needed, RU remains neutral").
  - Then the power's MPIT marker of its new position goes to 1, the other two
    to 0 (8.5), before the next power.
"""
import re
from typing import Callable, Dict, List, Optional, Tuple

from ...hand_sizes import IE_PLAYERS
from .sequence import label

KINDS = ("te", "ta", "neutral")
NAMES = {"te": "Triple Entente", "ta": "Triple Alliance", "neutral": "Neutrality"}
BOXES = ("alliance.ta_committed", "alliance.ta_aligned", "alliance.neutral",
         "alliance.te_aligned", "alliance.te_committed")
POS = {b: i - 2 for i, b in enumerate(BOXES)}           # TA -2 -1, neutral 0, TE +1 +2
MAX_PLAYERS = 3
DOUBLE = 10


def _one(markers: list, t: str) -> Optional[dict]:
    return next((m for m in markers if m.get("type") == t), None)


def italy_unified(markers: list) -> bool:
    m = _one(markers, "italy_unified")
    return bool(m and int(m.get("face") or 0) == 1)


def powers(markers: list) -> List[str]:
    """The powers that resolve: the players with an alliance marker on the
    track, and Italy if unified."""
    out = [p for p in IE_PLAYERS if (_one(markers, f"{p}_alliance") or {}).get("space") in POS]
    if italy_unified(markers) and (_one(markers, "italy_alliance") or {}).get("space") in POS:
        out.append("italy")
    return out


def influence(markers: list, p: str) -> Dict[str, int]:
    out = {}
    for k in KINDS:
        m = _one(markers, f"{p}_mpit_{k}")
        g = re.search(r"\.(\d+)$", (m or {}).get("space") or "")
        out[k] = (int(g.group(1)) + (10 if int((m or {}).get("face") or 0) == 1 else 0)) if g else 0
    return out


def position(markers: list, p: str) -> int:
    return POS[_one(markers, f"{p}_alliance")["space"]]


def order(markers: list) -> List[str]:
    ps = powers(markers)
    rank = {p: i for i, p in enumerate(list(IE_PLAYERS) + ["italy"])}
    return sorted(ps, key=lambda p: (-sum(influence(markers, p).values()), rank[p]))


def members(markers: list, side: str, but: str) -> int:
    """The player powers in an alliance (both of its boxes), but one."""
    want = (-2, -1) if side == "ta" else (1, 2)
    return sum(1 for p in IE_PLAYERS if p != but and (_one(markers, f"{p}_alliance") or {}).get("space") in POS
               and position(markers, p) in want)


def shift_once(markers: list, p: str, pos: int, kind: str) -> Tuple[int, Optional[str]]:
    """One shift of power p, now at pos, towards kind: (new position, why not)."""
    if kind == "neutral":
        return (pos, "already neutral") if pos == 0 else (pos - (1 if pos > 0 else -1), None)
    step = -1 if kind == "ta" else 1
    new = pos + step
    if abs(new) > 2:
        return pos, "already committed"
    if pos == 0 and p != "italy" and members(markers, kind, p) >= MAX_PLAYERS:
        return pos, f"the {NAMES[kind]} already has three players (8.4)"
    return new, None


def moves(markers: list, p: str, kind: str, times: int) -> Tuple[int, int, List[str]]:
    """(from, to, why a shift did not happen) for up to `times` shifts."""
    start = pos = position(markers, p)
    why = []
    for i in range(times):
        if kind == "neutral" and i > 0 and pos == 0:
            why.append("stops at Neutral")
            break
        new, no = shift_once(markers, p, pos, kind)
        if no:
            why.append(no)
            break
        pos = new
    return start, pos, why


def resolve(markers: list, p: str, die: Callable[[str], int], choice: Optional[str] = None,
            rolls: Optional[Dict[str, dict]] = None, stuck: Optional[str] = None) -> dict:
    """resolve_ with the special of IE-015 and IE-111: stuck, the power that left the neutral box with that
    card, does not come back to it in this resolution."""
    out = _resolve(markers, p, die, choice, rolls)
    if p == stuck and out.get("to") == BOXES[2] and out.get("from") != BOXES[2]:
        out.update(to=out["from"], why=list(out.get("why") or [])
                   + ["it began this impulse in the neutral box: it cannot shift back into neutrality (the card)"])
    return out


def _resolve(markers: list, p: str, die: Callable[[str], int], choice: Optional[str] = None,
             rolls: Optional[Dict[str, dict]] = None) -> dict:
    """Resolve power p (8.6). die(why) gives a die. Returns either
    {'ask': [tied kinds], 'rolls'} (its player must choose; call again with the
    choice and the same rolls) or the outcome {'kind', 'from', 'to', 'shifts',
    'rolls', 'auto', 'no_roll', 'why'}."""
    inf = influence(markers, p)
    have = [k for k in KINDS if inf[k] >= 1]
    base = {"power": p, "influence": inf}
    if not have:
        return dict(base, kind=None, auto=True, rolls={}, **_to(markers, p, None, 0))
    if len(have) == 1:
        return dict(base, kind=have[0], auto=True, rolls={}, **_to(markers, p, have[0], 1))
    if not rolls and all(moves(markers, p, k, 1)[1] == position(markers, p) for k in have):
        return dict(base, kind=None, auto=False, no_roll=True, rolls={}, **_to(markers, p, None, 0),
                    why_no_roll="no shift is possible whatever the roll (8.7)")
    while True:
        if not rolls:
            rolls = {}
            for k in have:
                d = die(f"IE 8.6 Alliance Resolution: {label(p)}, {NAMES[k]}")
                rolls[k] = {"die": d, "total": d + inf[k]}
        tops = sorted((r["total"] for r in rolls.values()), reverse=True)
        best = [k for k in have if rolls[k]["total"] == tops[0]]
        if len(best) > 1 and p == "italy":
            rolls = None                                   # 8.6: Italy rerolls a tie
            continue
        break
    if len(best) > 1:
        if choice not in best:
            return dict(base, ask=best, rolls=rolls)
        kind = choice
    else:
        kind = best[0]
    times = 2 if tops[0] - tops[1] >= DOUBLE else 1
    return dict(base, kind=kind, auto=False, rolls=rolls, chosen=len(best) > 1, double=times == 2,
                **_to(markers, p, kind, times))


def _to(markers: list, p: str, kind: Optional[str], times: int) -> dict:
    if not kind or not times:
        pos = position(markers, p)
        return {"from": BOXES[pos + 2], "to": BOXES[pos + 2], "why": []}
    a, b, why = moves(markers, p, kind, times)
    return {"from": BOXES[a + 2], "to": BOXES[b + 2], "why": why}


def apply(markers: list, p: str, outcome: dict) -> None:
    """In place: the alliance marker to its new box, the MPIT reset (8.5)."""
    _one(markers, f"{p}_alliance")["space"] = outcome["to"]
    pos = POS[outcome["to"]]
    here = "neutral" if pos == 0 else ("ta" if pos < 0 else "te")
    for k in KINDS:
        m = _one(markers, f"{p}_mpit_{k}")
        if m is not None:
            m["space"] = f"mpit.{p}.{1 if k == here else 0}"
            if m.get("face"):
                m["face"] = 0

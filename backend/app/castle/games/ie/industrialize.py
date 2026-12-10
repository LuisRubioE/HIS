"""IE: the Industrialization step of the End Phase, on the server (Phase 2, PR 7a;
docs/CASTLE_FASE2_DISENO.md section 15). The rulebook, 12.13 and 20.6, and 3.3
for the bonus.

Every power that played a card into industrialization this turn (its CP are
recorded in the Actions panel, the Ottoman's from Modernization too, 12.13.1):
  - with the auto industrialization chit, it industrializes without a roll;
  - otherwise it rolls one die and adds the card's CP, and +1 if it dominates
    the Power Projection flashpoint (3.3: the two powers with the highest Power
    Projection; nobody tied for second place dominates); 5 or more, 6 for
    Russia and the Ottoman, and it industrializes.
It industrializes: its industry marker goes up one box (never past the top of
its track) and it discards the auto chit. It fails: it takes the auto chit.
The players' answers (24 November 2026, the IE test table): a later step of
the End Phase uses the new industry level, so a button runs this step at its
time (and the turn advance runs it if nobody did); the server works the bonus
out from the Power Projection it tracks; the Ottoman's target is 6.
"""
from typing import Dict, List, Optional, Set

from ...hand_sizes import IE_PLAYERS

TARGET = {"russia": 6, "ottoman": 6}
DEFAULT_TARGET = 5


def target(power: str) -> int:
    return TARGET.get(power, DEFAULT_TARGET)


def dominating(pp: Dict[str, int]) -> Set[str]:
    """3.3: the two powers with the highest Power Projection dominate its flashpoint;
    a tie for second place gives it to none of the tied (and three or more tied at
    the top leave second place tied). No Power Projection, no dominance."""
    vals = sorted(((v, p) for p, v in pp.items() if v and v > 0), reverse=True)
    if not vals:
        return set()
    top = vals[0][0]
    at_top = [p for v, p in vals if v == top]
    if len(at_top) >= 3:
        return set()
    if len(at_top) == 2:
        return set(at_top)
    rest = [(v, p) for v, p in vals if v < top]
    if not rest:
        return set(at_top)
    second = rest[0][0]
    at_second = [p for v, p in rest if v == second]
    return set(at_top) | (set(at_second) if len(at_second) == 1 else set())


def roll_one(power: str, cp: int, auto: bool, bonus: int, die: Optional[int]) -> dict:
    """The outcome for one power: {'auto', 'die', 'total', 'target', 'success'}."""
    if auto:
        return {"auto": True, "die": None, "total": None, "target": target(power), "success": True}
    total = int(die) + int(cp) + int(bonus)
    return {"auto": False, "die": die, "total": total, "target": target(power), "success": total >= target(power)}


def order(powers) -> List[str]:
    return [p for p in IE_PLAYERS if p in powers]

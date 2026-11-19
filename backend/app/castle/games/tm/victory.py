"""TM Victory Determination Phase (22): the rules' decisions, apart from the
database (PR 10). The turn advance (deck_engine._tm_victory_phase) runs the
surrenders, saves, journal lines and the record; what it decides is here.
"""
from typing import Dict, List, Optional

# 22.3 Lord of Italy: the eight cities France counts.
ITALY = ("naples", "rome", "ravenna", "milan", "genoa", "venice", "florence", "otranto")


def tiebreak(record: dict, cands: list, before: int) -> list:
    """Ties go to whoever had more VP at the end of the turn before, and so on back."""
    for t in range(before - 1, 0, -1):
        rec = record.get(str(t))
        if not rec or len(cands) < 2:
            continue
        best = max(int(rec.get(f) or 0) for f in cands)
        cands = [f for f in cands if int(rec.get(f) or 0) == best]
    return cands


def check_victory(record: dict, ended: int, last_turn: int) -> Optional[dict]:
    """22.4: a standard victory (48 VP from Turn 4), a domination (7 ahead of
    everyone from Turn 4), or the time limit; None while the game goes on."""
    vp = {f: int(v or 0) for f, v in (record.get(str(ended)) or {}).items()}
    if not vp:
        return None
    top = max(vp.values())
    leaders = [f for f, v in vp.items() if v == top]
    if ended >= 4 and top >= 48:
        return {"type": "standard", "winners": tiebreak(record, leaders, ended)}
    if ended >= 4 and len(leaders) == 1 and all(top >= v + 7 for f, v in vp.items() if f != leaders[0]):
        return {"type": "domination", "winners": leaders}
    if ended >= last_turn:
        return {"type": "time_limit", "winners": tiebreak(record, leaders, ended)}
    return None


def overruled(gv: dict, kind: str, turn: int, player: Optional[str] = None) -> bool:
    """Has the moderator overruled this victory (kind 'phase' or 'automatic')?"""
    return any(o.get("turn") == turn and (o.get("type") == kind or (kind != "automatic" and o.get("type") != "automatic"))
               and (player is None or o.get("player") in (None, player))
               for o in (gv.get("tm_victory_overruled") or []) if isinstance(o, dict))


def nasrid_resistance(gv: dict, ended: int) -> Optional[List[int]]:
    """22.3: from Turn 5, Spain loses a VP each Victory Phase while the Nasrids
    hold out. The turns of Resistance after this one, or None if nothing changes."""
    if ended < 5 or gv.get("nasrids_surrender"):
        return None
    nres = [int(x) for x in (gv.get("tm_nasrid_resistance") or []) if str(x).isdigit()]
    return None if ended in nres else nres + [ended]


def barcelona_turns(gv: dict, ended: int) -> Optional[List[int]]:
    """22.3: France gains 1 VP each turn Catalonia (not surrendered) holds
    Barcelona. The turns counted after this one, or None if already counted."""
    done = [int(x) for x in (gv.get("tm_barcelona_vp_turns") or []) if str(x).isdigit()]
    return None if ended in done else done + [ended]


def lord_of_italy(held: int, done: Dict[str, dict]) -> int:
    """22.3: VP for France holding `held` of the eight Italian cities: 5 give
    1, 6 or 7 give 2, all 8 give 3 the first time and 2 afterwards; fewer, 0."""
    if held < 5:
        return 0
    if held == 5:
        return 1
    if held < 8:
        return 2
    return 2 if any(int(x.get("held") or 0) == 8 for x in done.values()) else 3

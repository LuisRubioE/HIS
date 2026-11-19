"""PIP Winter: the rules' decisions, apart from the database (PR 10),
separated step by step.

The turn advance (deck_engine._advance_turn) runs the steps in their order,
saves and writes the journal; the board changes are decided here, on the
game's variables alone, changing in place the dicts they are given (as the
advance always did) and saying whether anything changed:

  - step 2: every plunder marker comes off the map;
  - the committed archbishops, patriarchs, Rome and the Caliph are free again;
  - the minors resolved this turn go back to their starting influence;
  - the alliances between two major powers end (with the Crusade or a minor,
    and every war, they stay).
"""
from typing import Tuple

MAJORS = {"seljuk", "byzantium", "hre", "normandy", "papacy"}


def clear_plunder(markers: list) -> Tuple[list, int]:
    """Step 2: the markers without plunder, and how many came off."""
    kept = [m for m in markers if not (isinstance(m, dict) and m.get("kind") == "plunder")]
    return kept, len(markers) - len(kept)


def uncommit_religious(stems: dict) -> bool:
    """In place: archbishops and patriarchs, Rome and the Caliph uncommitted."""
    touched = False
    for group in ("arch", "patr"):
        for a in (stems.get(group) or {}).values() if isinstance(stems.get(group), dict) else []:
            if isinstance(a, dict) and a.get("committed"):
                a["committed"] = False
                touched = True
    for single in ("rome", "caliph"):
        s = stems.get(single)
        if isinstance(s, dict) and s.get("committed"):
            s["committed"] = False
            touched = True
    return touched


def reset_resolved_minors(minors: dict) -> bool:
    """In place: the minors resolved this turn back to their starting influence."""
    touched = False
    for mv in minors.values():
        if isinstance(mv, dict) and mv.get("resolved"):
            if isinstance(mv.get("init"), dict):
                mv["infl"] = dict(mv["init"])
            mv["resolved"] = False
            touched = True
    return touched


def cancel_major_alliances(diplo: dict) -> bool:
    """In place: 'allied' between two majors becomes 'none'."""
    touched = False
    for key, rel in list(diplo.items()):
        if rel != "allied":
            continue
        parts = str(key).split(":")
        if len(parts) == 2 and parts[0] in MAJORS and parts[1] in MAJORS:
            diplo[key] = "none"
            touched = True
    return touched


# ── step 16: natural mortality ──────────────────────────────────────────────

def mortality_roll(ruler_key: str, winter_turn: int, rng):
    """(has_check, died, die, threshold) for this ruler's Winter mortality
    check: dies on 1..threshold; a threshold of 6 or more is an automatic death
    (die None). has_check is False when the ruler has no entry this Winter."""
    from ... import deck_engine as de
    for (t, mx) in de.PIP_RULER_MORTALITY.get(ruler_key, []):
        if t == winter_turn:
            if mx >= 6:
                return (True, True, None, mx)
            d = rng.die(why=f"PIP mortality: {ruler_key}")
            return (True, d <= mx, d, mx)   # dies on 1..mx
    return (False, False, None, None)


def successor(faction: str, ruler_key: str) -> str:
    """Who follows a ruler dead of natural causes: a Conclave for the Pope,
    else his natural successor, or a regency when there is none."""
    from ... import deck_engine as de
    if faction == "papacy":
        return "conclave"
    succ = de.PIP_NATURAL_SUCCESSOR.get(ruler_key)
    return succ if (succ and succ in de.PIP_RULERS) else "regency"

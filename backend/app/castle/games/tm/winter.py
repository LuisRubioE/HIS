"""TM Winter Phase (18): the rules' decisions, apart from the database
(docs/CASTLE_FASE1_DISENO.md, PR 10), separated step by step.

The turn advance (deck_engine._advance_turn) runs the steps in their order and
writes the journal; the board changes each step makes are decided here, on the
game's variables alone. They change the lists and dicts they are given in
place, as the advance always did, and say what they changed.

Steps here so far:
  - 18.10: the minors resolved this turn go back to their starting influence
    (but never a marker for whoever declared war on them, 9.4);
  - 18.2: a Nasrid home space Spain took and still holds loses its home
    property (the special Spanish control marker turns to its normal side);
  - 18.9: the alliances between major powers end (wars, and alliances with
    minors, stay).
"""
from typing import List, Tuple

MAJORS = {"nasrid", "north_africa", "portugal", "spain", "france"}


def reset_resolved_minors(tm_minors: dict) -> List[str]:
    """18.10, in place. Returns the minors reset."""
    reset = []
    for mk, mv in tm_minors.items():
        if isinstance(mv, dict) and mv.get("resolved"):
            if isinstance(mv.get("init"), dict):
                mv["infl"] = dict(mv["init"])
            for bp in mv.get("banned") or []:     # 9.4: no marker after declaring war on it
                mv.setdefault("infl", {})[bp] = 0
            mv["resolved"] = False
            reset.append(mk)
    return reset


def clear_nasrid_home_seals(markers: list) -> List[str]:
    """18.2, in place: every special (Arabic seal) control marker turns to its
    normal side. Returns the spaces that had one."""
    flipped = [m.get("space") for m in markers
               if isinstance(m, dict) and m.get("kind") == "control" and m.get("special")]
    if flipped:
        for m in markers:
            if isinstance(m, dict) and m.get("kind") == "control":
                m.pop("special", None)
    return flipped


def _major_alliance(m) -> bool:
    if not (isinstance(m, dict) and m.get("kind") == "piece" and m.get("type") == "allied" and m.get("face") != "back"):
        return False
    parts = (m.get("space") or "").split(".")
    return len(parts) == 3 and parts[0] == "dip" and parts[1] in MAJORS and parts[2] in MAJORS


def end_major_alliances(markers: list) -> Tuple[list, int]:
    """18.9: the markers without the Allied markers between two major powers,
    and how many came off."""
    kept = [m for m in markers if not _major_alliance(m)]
    return kept, len(markers) - len(kept)

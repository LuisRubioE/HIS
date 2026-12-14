"""The counters the scenario keeps out of the force pool until later.

Scenario Book, 1470 setup, Muslim player: "Separate from your force pool the
following North African, Nasrid, and Ottoman units that do not become
available until later in the game". They sit in the off-board box `BOX`, so
every count of the force pool (17.1) finds them in use, and they come back
to the pool when their moment comes:

  * the start of Turn 4 (20.2, the Berbers of Tlemcen): one North African
    regular of value 2, another of value 1, two North African militia of
    value 1 and one North African naval squadron. The three counters of
    value 1 are the ones placed in Tlemcen, Oran and Bejaia; the 2 and the
    squadron go to the North African force pool;
  * Muley Hacén Seizes Zahara (TM-022): one Nasrid regular of value 4;
  * Algiers Regency (TM-033): three North African corsairs.

The Ottoman counters the same paragraph lists are not modelled here: no
power builds Ottomans, the events that bring them place them directly.
The Spanish ones (the Military Orders, the crossed swords counters) are
already kept apart as special counters in the catalogue.

The box never takes part in a remake of stacks (5.3): the counters in it are
those counters, not a strength. A moderator may move counters in or out of
it like any other box; untagged counters are released by their type.
"""
from typing import Dict, List

BOX = "set_aside"

# (counter type, value, face, released by)
AT_START = [
    ("north_africa.inf.2", 2, "R", "turn4"),
    ("north_africa.inf.1", 1, "R", "turn4"),
    ("north_africa.inf.1", 1, "M", "turn4"),
    ("north_africa.inf.1", 1, "M", "turn4"),
    ("north_africa.ns", 1, "S", "turn4"),
    ("nasrid.inf.4", 4, "R", "zahara"),
    ("north_africa.ns", 1, "S", "algiers"),
    ("north_africa.ns", 1, "S", "algiers"),
    ("north_africa.ns", 1, "S", "algiers"),
]

WHEN = {"turn4": "at the start of Turn 4", "zahara": "with Muley Hacén Seizes Zahara",
        "algiers": "with the Algiers Regency"}


def markers() -> List[dict]:
    """The box's counters at the start of the 1470 scenario."""
    return [{"kind": "unit", "space": BOX, "ctype": ct, "v": v, "face": f, "until": u}
            for ct, v, f, u in AT_START]


def _wanted(until: str) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for ct, _v, _f, u in AT_START:
        if u == until:
            out[ct] = out.get(ct, 0) + 1
    return out


def release(ms: list, until: str) -> List[dict]:
    """Take out of the box the counters released by `until`, back to the
    force pool: those tagged for it, then untagged ones of the same types (a
    moderator's), never more than the scenario keeps for that moment. Changes
    `ms` in place; returns the counters released."""
    want = _wanted(until)
    out = []
    for m in [m for m in ms if isinstance(m, dict) and m.get("space") == BOX and m.get("until") == until]:
        ms.remove(m)
        out.append(m)
        want[m.get("ctype")] = want.get(m.get("ctype"), 0) - 1
    for m in [m for m in ms if isinstance(m, dict) and m.get("space") == BOX and not m.get("until")]:
        if want.get(m.get("ctype"), 0) > 0:
            ms.remove(m)
            out.append(m)
            want[m["ctype"]] -= 1
    return out


def note(released: List[dict]) -> str:
    """'1 North African regular (2), 1 squadron…' for the log."""
    from . import moves as mv
    from ... import deck_engine as de
    cat = de._tm_board_def()["catalog"]
    parts: Dict[str, int] = {}
    for m in released:
        c = cat.get(m.get("ctype")) or {}
        kind = {"inf": "infantry", "ns": "naval squadron", "cav": "cavalry"}.get(c.get("unit"), c.get("unit") or "unit")
        k = f"{mv.power_name(c.get('power') or '')} {kind} ({int(m.get('v') or 1)})"
        parts[k] = parts.get(k, 0) + 1
    return ", ".join(f"{n} {k}" for k, n in sorted(parts.items()))


# ── games begun before the box existed (the owner's request, 14 Dec 2026) ──────
# The staging games of TM began before 5371793: no counter in the box. `missing`
# says which the scenario still keeps apart at this point of the game, and
# whether the force pool still has each free (17.1: catalogue count minus the
# counters in use); a counter the pool lacks is reported, never forced.

def released(gv: dict, turn: int, until: str) -> bool:
    if until == "turn4":
        return turn >= 4 or bool(gv.get("tm_berbers_entered"))
    if until == "zahara":
        return bool(gv.get("muley_hacen_zahara"))
    if until == "algiers":
        return bool(gv.get("algiers_regency"))
    return True


def missing(ms: list, gv: dict, turn: int, catalog: dict):
    """([counters to put in the box], [notes]) for a game under way."""
    add, notes = [], []
    in_box = [m for m in ms if isinstance(m, dict) and m.get("space") == BOX]
    for ct, v, f, u in AT_START:
        if released(gv, turn, u):
            continue
        same = next((m for m in in_box if m.get("ctype") == ct and m.get("until") in (u, None)), None)
        if same is not None:
            in_box.remove(same)               # already there (or a moderator's untagged one)
            continue
        used = sum(1 for m in ms if isinstance(m, dict) and m.get("ctype") == ct) + sum(1 for m in add if m["ctype"] == ct)
        total = int((catalog.get(ct) or {}).get("count") or 0)
        if used >= total:
            notes.append(f"{ct} ({WHEN[u]}): every counter of that type is in use, none put aside")
            continue
        add.append({"kind": "unit", "space": BOX, "ctype": ct, "v": v, "face": f, "until": u})
    return add, notes

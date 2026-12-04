"""Castles of Sand: the long sums of the year, done by CASTLE.

CASTLE cannot read armies, depots or agreements from the map (the unit
counters carry no owner or type), so each power says what it has and
CASTLE rolls, adds up, charges or credits the treasury and writes it in the
journal. Three tools (Guidebook):

  Attrition    Replenish Stockpiles, Foraging, Resolve Attrition: 1 advantage
               die per 4 units in the stack (round up); each sword shatters 1
               unit or destroys 2 econ (owner's choice). If the stack is in a
               desert, mountain, sea or peripheral area; in an enemy controlled
               area or location; or in a location with enemy units, E and E+W
               also count as swords; if more than one of these is true,
               shields count as swords too.
  Pay Wages    Interim Turn 4: 1 econ per army unit and siege weapon, 5 per
               naval unit; the treasury may pay 5 per depot and owned embassy.
               Half of the unpaid units are disbanded, half of the unpaid
               depots and embassies go back to their pool.
  Foreign      Interim Turn 3: imports x1, exports x2, 3 per pilgrimage site
  Trade        per matching pilgrim import, plus the route bonuses.

Payments may be drawn from the treasury, local resources or baggage (Econ,
Payments): the treasury is charged what the player does not say comes from
baggage or local draws. Depots and embassies are paid by the treasury only.

Readings that are ours, not the Guidebook's (CASTLE_COS_DISENO.md, Q44 and
Q45): a face with two symbols counts each symbol (sword+shield is 2 swords
when shields count); half of an odd number unpaid is shown both ways.
"""
from math import ceil
from typing import Callable, Dict, List, Optional

from . import battle as BT

HOSTILE = {
    "terrain": "in a desert, mountain, sea or peripheral area",
    "enemy_ground": "in an enemy controlled area or location",
    "enemy_units": "in a location with enemy units",
}
WAGE_RATES = {"army": 1, "siege": 1, "naval": 5, "depots": 5, "embassies": 5}
WAGE_LABEL = {"army": "army unit", "siege": "siege weapon", "naval": "naval unit", "depots": "depot",
              "embassies": "embassy"}
TREASURY_ONLY = ("depots", "embassies")
TRADE_RATES = {"imports": 1, "exports": 2, "pilgrims": 3}
MAX = 999


def _n(v, what: str) -> int:
    if v is None:
        return 0
    if not isinstance(v, int) or isinstance(v, bool) or v < 0 or v > MAX:
        raise ValueError(f"{what}: a whole number from 0 to {MAX}")
    return v


def _plural(n: int, word: str) -> str:
    if n == 1:
        return f"1 {word}"
    return f"{n} {word[:-1] + 'ies' if word.endswith('y') else word + 's'}"


# ── attrition ───────────────────────────────────────────────────────────────
def attrition_dice(units: int) -> int:
    return ceil(units / 4)


def attrition(units: int, hostile: List[str], dice: Callable[[int, int], List[int]]) -> dict:
    """Roll a stack's attrition; ``dice(count, sides)`` is the game's RNG."""
    units = _n(units, "Units in the stack")
    if units < 1:
        raise ValueError("A stack has at least 1 unit")
    bad = [h for h in hostile or [] if h not in HOSTILE]
    if bad:
        raise ValueError(f"Unknown condition {bad[0]!r}")
    hostile = [h for h in HOSTILE if h in set(hostile or [])]
    n = attrition_dice(units)
    r = BT.roll("advantage", n, dice)
    e_count, shields = len(hostile) >= 1, len(hostile) >= 2
    swords = 0
    for face in r["faces"]:
        for sym in face.split("+"):
            if sym == "sword" or (sym == "E" and e_count) or (sym == "shield" and shields):
                swords += 1     # an E+W face is one E
    counts = ["swords"] + (["E and E+W"] if e_count else []) + (["shields"] if shields else [])
    return {"units": units, "dice": n, "hostile": hostile, "faces": r["faces"], "swords": swords,
            "counting": counts}


def attrition_text(stack: str, a: dict) -> str:
    where = "; ".join(HOSTILE[h] for h in a["hostile"]) or "no hostile condition"
    hit = (f"{_plural(a['swords'], 'sword')}: shatter {_plural(a['swords'], 'unit')} or destroy "
           f"{2 * a['swords']} econ, the owner's choice (1 unit or 2 econ per sword)") if a["swords"] else "no loss"
    return (f"Attrition, {stack}: {a['units']} units, {a['dice']} advantage {'die' if a['dice'] == 1 else 'dice'}"
            f" ({where}; counting {', '.join(a['counting'])}): {', '.join(a['faces'])}. {hit}")


# ── wages ───────────────────────────────────────────────────────────────────
def wages(counts: Dict[str, int], unpaid: Optional[Dict[str, int]] = None, baggage: int = 0,
          treasury: int = 0) -> dict:
    """Pay Wages/Maintenance for one power. ``counts`` are what it has,
    ``unpaid`` what it leaves unpaid, ``baggage`` the econ the stacks pay from
    their baggage or local draws; the treasury pays the rest."""
    counts = {k: _n((counts or {}).get(k), f"Number of {WAGE_LABEL[k]}s") for k in WAGE_RATES}
    unpaid = {k: _n((unpaid or {}).get(k), f"Unpaid {WAGE_LABEL[k]}s") for k in WAGE_RATES}
    baggage = _n(baggage, "Econ from baggage and local draws")
    for k in WAGE_RATES:
        if unpaid[k] > counts[k]:
            raise ValueError(f"More unpaid {WAGE_LABEL[k]}s than there are")
    rows, bill, units_bill = [], 0, 0
    for k, rate in WAGE_RATES.items():
        paid = counts[k] - unpaid[k]
        cost = paid * rate
        bill += cost
        if k not in TREASURY_ONLY:
            units_bill += cost
        lost = unpaid[k] / 2
        rows.append({"kind": k, "label": WAGE_LABEL[k], "rate": rate, "count": counts[k], "unpaid": unpaid[k],
                     "paid": paid, "cost": cost, "lose_low": int(lost), "lose_high": ceil(lost)})
    if baggage > units_bill:
        raise ValueError(f"Baggage and local draws pay only the units ({units_bill} econ): "
                         "the treasury pays the depots and embassies")
    charge = bill - baggage
    if charge > treasury:
        raise ValueError(f"The treasury holds {treasury} econ and would pay {charge}: leave more unpaid "
                         "or pay more from baggage")
    return {"rows": rows, "bill": bill, "baggage": baggage, "charge": charge}


def wages_lines(name: str, w: dict, before: int, after: int) -> List[str]:
    paid = [f"{_plural(r['paid'], r['label'])} × {r['rate']}" for r in w["rows"] if r["paid"]]
    out = [f"{name} pays wages: {w['bill']} econ" + (f" ({', '.join(paid)})" if paid else "")
           + f"; treasury {w['charge']} ({before} → {after})"
           + (f", baggage and local draws {w['baggage']}" if w["baggage"] else "")]
    for r in w["rows"]:
        if not r["unpaid"]:
            continue
        what = "disbanded" if r["kind"] not in TREASURY_ONLY else "back to the pool"
        half = (str(r["lose_low"]) if r["lose_low"] == r["lose_high"]
                else f"{r['lose_low']} or {r['lose_high']} (half of {r['unpaid']}; the Guidebook does not say how to round)")
        out.append(f"Unpaid: {_plural(r['unpaid'], r['label'])}; {half} {what}")
    return out


# ── foreign trade ───────────────────────────────────────────────────────────
def foreign_trade(imports: int = 0, exports: int = 0, pilgrims: int = 0, bonus: int = 0,
                  power: Optional[str] = None) -> dict:
    """Foreign Trade; ``power`` halves it for the Feudal and Nomad economies
    ("Trade income is halved", faction boards; rounded up)."""
    from .control import HALF_TRADE, halve_trade
    v = {"imports": _n(imports, "Import agreements"), "exports": _n(exports, "Export agreements"),
         "pilgrims": _n(pilgrims, "Pilgrimage sites matched by a pilgrim import"),
         "bonus": _n(bonus, "Route bonuses")}
    parts = {k: v[k] * r for k, r in TRADE_RATES.items()}
    gross = sum(parts.values()) + v["bonus"]
    total = halve_trade(power, gross) if power else gross
    return {**v, "parts": parts, "gross": gross, "total": total,
            "halved": HALF_TRADE.get(power) if total != gross else None}


def foreign_line(name: str, t: dict, before: int, after: int) -> str:
    bits = [f"{_plural(t['imports'], 'import')} × 1", f"{_plural(t['exports'], 'export')} × 2",
            f"{_plural(t['pilgrims'], 'pilgrimage')} × 3", f"route bonuses {t['bonus']}"]
    half = f"; {t['gross']} halved by its {t['halved']}, rounded up" if t.get("halved") else ""
    return f"{name} collects Foreign Trade: {t['total']} econ ({before} → {after}): {', '.join(bits)}{half}"

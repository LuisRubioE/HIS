"""Castles of Sand: the long sums of the year, done by CASTLE.

CASTLE cannot read armies, depots or agreements from the map (the unit
counters carry no owner or type), so each power says what it has and
CASTLE rolls, adds up, charges or credits the treasury and writes it in the
journal. Three tools (Guidebook):

  Attrition    Replenish Stockpiles, Foraging, Resolve Attrition: 1 advantage
               die per 4 units in the stack (round up), and another set of as
               many dice if the stack is in terrain bad for the time of year
               (mountains in winter, swamp in spring and fall, desert in
               summer, deep desert all year). Only swords count: each shatters
               1 unit or destroys 2 econ (owner's choice). (Daniel Hartsig,
               4 Dec 2026.)
  Pay Wages    Interim Turn 4: 1 econ per army unit and siege weapon, 5 per
               naval unit; the treasury may pay 5 per depot and owned embassy.
               Half of the unpaid units are disbanded, half of the unpaid
               depots and embassies go back to their pool.
  Foreign      Interim Turn 3: imports x1, exports x2, 3 per pilgrimage site
  Trade        per matching pilgrim import, plus the route bonuses.

Payments may be drawn from the treasury, local resources or baggage (Econ,
Payments): the treasury is charged what the player does not say comes from
baggage or local draws. Depots and embassies are paid by the treasury only.

Half of an odd number unpaid rounds up (rules, Rounding: "round up from 1/2";
Daniel Hartsig, 4 Dec 2026). A sword+shield face is one sword.
"""
from math import ceil
from typing import Callable, Dict, List, Optional

from . import battle as BT

HOSTILE = {
    "season": "in terrain bad for the time of year (mountains in winter, swamp in spring and fall, "
              "desert in summer, deep desert all year)",
}
WAGE_RATES = {"army": 1, "siege": 1, "naval": 5, "depots": 5, "embassies": 5}
WAGE_LABEL = {"army": "army unit", "siege": "siege weapon", "naval": "naval unit", "depots": "depot",
              "embassies": "embassy"}
TREASURY_ONLY = ("depots", "embassies")
FEUDAL = ("jerusalem", "antioch")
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
    sets = 2 if hostile else 1
    r = BT.roll("advantage", n * sets, dice)
    swords = sum(face.split("+").count("sword") for face in r["faces"])
    return {"units": units, "dice": n * sets, "sets": sets, "hostile": hostile, "faces": r["faces"], "swords": swords,
            "counting": ["swords only"]}


def attrition_text(stack: str, a: dict) -> str:
    where = "; ".join(HOSTILE[h] for h in a["hostile"]) or "no hostile condition"
    hit = (f"{_plural(a['swords'], 'sword')}: shatter {_plural(a['swords'], 'unit')} or destroy "
           f"{2 * a['swords']} econ, the owner's choice (1 unit or 2 econ per sword)") if a["swords"] else "no loss"
    sets = " (two sets)" if a.get("sets") == 2 else ""
    return (f"Attrition, {stack}: {a['units']} units, {a['dice']} advantage {'die' if a['dice'] == 1 else 'dice'}{sets}"
            f" ({where}; only swords count): {', '.join(a['faces'])}. {hit}")


# ── wages ───────────────────────────────────────────────────────────────────
def wages(counts: Dict[str, int], unpaid: Optional[Dict[str, int]] = None, baggage: int = 0,
          treasury: int = 0, power: Optional[str] = None) -> dict:
    """Pay Wages/Maintenance for one power. A Feudal economy (Jerusalem, Antioch)
    pays only its mercenary units, naval units, depots and embassies (faction
    boards v20261201): it counts only those. ``counts`` are what it has,
    ``unpaid`` what it leaves unpaid, ``baggage`` the econ the stacks pay from
    their baggage or local draws; the treasury pays the rest."""
    counts = {k: _n((counts or {}).get(k), f"Number of {WAGE_LABEL[k]}s") for k in WAGE_RATES}
    unpaid = {k: _n((unpaid or {}).get(k), f"Unpaid {WAGE_LABEL[k]}s") for k in WAGE_RATES}
    baggage = _n(baggage, "Econ from baggage and local draws")
    for k in WAGE_RATES:
        if unpaid[k] > counts[k]:
            raise ValueError(f"More unpaid {WAGE_LABEL[k]}s than there are")
    feudal = power in FEUDAL
    if feudal and counts["siege"]:
        raise ValueError("A Feudal economy pays no siege weapons: count only mercenary units, naval units, depots and embassies")
    rows, bill, units_bill = [], 0, 0
    for k, rate in WAGE_RATES.items():
        paid = counts[k] - unpaid[k]
        cost = paid * rate
        bill += cost
        if k not in TREASURY_ONLY:
            units_bill += cost
        lost = unpaid[k] / 2
        rows.append({"kind": k, "label": "mercenary unit" if feudal and k == "army" else WAGE_LABEL[k], "rate": rate, "count": counts[k], "unpaid": unpaid[k],
                     "paid": paid, "cost": cost, "lose_low": ceil(lost), "lose_high": ceil(lost)})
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
                else f"{r['lose_low']} or {r['lose_high']}")
        out.append(f"Unpaid: {_plural(r['unpaid'], r['label'])}; {half} {what}")
    return out


# ── foreign trade ───────────────────────────────────────────────────────────
def foreign_trade(imports: int = 0, exports: int = 0, pilgrims: int = 0, bonus: int = 0) -> dict:
    """Foreign Trade: every economy collects it whole (the Feudal and Nomad ones
    halve only the income of their Regional Centers: Guidebook v20270101, boards v20261201)."""
    v = {"imports": _n(imports, "Import agreements"), "exports": _n(exports, "Export agreements"),
         "pilgrims": _n(pilgrims, "Pilgrimage sites matched by a pilgrim import"),
         "bonus": _n(bonus, "Route bonuses")}
    parts = {k: v[k] * r for k, r in TRADE_RATES.items()}
    return {**v, "parts": parts, "total": sum(parts.values()) + v["bonus"]}


def foreign_line(name: str, t: dict, before: int, after: int) -> str:
    bits = [f"{_plural(t['imports'], 'import')} × 1", f"{_plural(t['exports'], 'export')} × 2",
            f"{_plural(t['pilgrims'], 'pilgrimage')} × 3", f"route bonuses {t['bonus']}"]
    return f"{name} collects Foreign Trade: {t['total']} econ ({before} → {after}): {', '.join(bits)}"

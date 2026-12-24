"""Castles of Sand: who controls each location, read from the pieces on the
map, and the counts that follow from it (Guidebook 2.3, 2.8; Interim Turn 3,
Local Trade; Turn 5, Harvest).

Every location has a control block printed on the map: three squares for its
political owner, its religion and its culture, in the scenario's starting
state (cos-board.json, each location's ``ctl`` and ``blk``, read from the
v20261101 map). A marker put on a square covers what is printed:

  political square   ctl-<power>, or an Uncontrolled marker (no owner)
  religion square    rel-<religion>
  culture square     culture-<culture>

A control marker put on the location itself, rather than on its block, counts
too. When several cover the same square, the one on top counts.

Nothing here is enforced: the counts follow whatever the players put on the
map. A regional centre is its own area; minor locations share an area with the
locations whose blocks are printed in the same group.

Local Trade (Interim Turn 3): the capital earns its DV (+1, it is a capital),
each owned regional centre that is not besieged 2; -1 for each Italian Quarter,
devastation and unrest in these locations; +1 for each Public Works.
Harvest (Turn 5): Good and Poor Harvest tokens cancel 1:1 in an area; then an
area with Good Harvest gives 1 econ per owned, unbesieged location to its
major power owner; an area with no Poor Harvest loses all its depletion.
Sieges are not on the map: the players say which, and Public Works too when the
+1 tile is not on the location.
"""
import math
from collections import Counter, defaultdict
from typing import Dict, Iterable, List, Optional, Tuple

from . import board as BOARD
from . import setup as COS

PITCH = 18.15             # between the squares of a block, in map units
ON_SQUARE = 11.0          # a marker this close to a square's centre covers it
REACH = {"major": 46.0, "minor": 24.0}   # as board.where: a piece on the location
HARVEST_REACH = 160.0     # a harvest token belongs to the area of the nearest location

MAJORS = list(COS.ORDER)
CTL_PIECE = {"byzantium": "ctl-byzantium", "seljuk": "ctl-seljuk", "antioch": "ctl-antioch",
             "artoquids": "ctl-artoquids", "jerusalem": "ctl-jerusalem", "fatimids": "ctl-fatimids",
             "danishmends": "ctl-danishmends",
             # the other eight minors: their flags are in the TTS module (24 Dec 2026)
             **{m: f"ctl-{m}" for m in ("aleppo", "damascus", "edessa", "hethumids", "mosul", "rubenids", "tripoli",
                                        "vasilids")},
             "hospitallers": "ctl-hospitallers", "templars": "ctl-templars",
             "nizari": "ctl-nizari", "independent": "ctl-independent",
             # an Italian Quarter can revolt: its plain flag is its control token
             "venice": "ctl-venice", "genoa": "ctl-genoa", "pisa": "ctl-pisa"}   # the last seven: Daniel Hartsig, 4 Dec 2026
RELIGIONS = ["latin", "orthodox", "armenian", "sunni", "shia", "minor"]
CULTURES = ["arab", "armenian", "byzantine", "frank", "persian", "turk"]
UNCONTROLLED = {"plains": "uncontrolled-plains", "marsh": "uncontrolled-marsh",
                "mountains": "uncontrolled-mountains", "desert": "uncontrolled-desert"}
NO_OWNER = ("independent", "uncontrolled-plains", "uncontrolled-marsh", "uncontrolled-mountains",
            "uncontrolled-desert")
NAMES = {"byzantium": "Byzantium", "seljuk": "Seljuks", "antioch": "Antioch", "artoquids": "Artoquids",
         "jerusalem": "Jerusalem", "fatimids": "Fatimids", "danishmends": "Danishmends", "aleppo": "Aleppo",
         "damascus": "Damascus", "edessa": "Edessa", "hethumids": "Hethumids", "mosul": "Mosul",
         "rubenids": "Rubenids", "tripoli": "Tripoli", "vasilids": "Vasilids", "independent": "Independent",
         "hospitallers": "Hospitallers", "templars": "Templars", "nizari": "Nizari",
         "venice": "Venice", "genoa": "Genoa", "pisa": "Pisa",
         None: "Uncontrolled"}
REL_NAMES = {"latin": "Latin", "orthodox": "Orthodox", "armenian": "Armenian", "sunni": "Sunni", "shia": "Shia",
             "minor": "Minor religions"}
CUL_NAMES = {"arab": "Arab", "armenian": "Armenian", "byzantine": "Byzantine", "frank": "Frankish",
             "persian": "Persian", "turk": "Turkic", "E": "Egyptian",
             None: "none printed"}   # E = Egyptian; Kahta is R (Armenian), Buissera A (Arab) (Daniel Hartsig, 4 Dec 2026)
POWER_RELIGION = {"jerusalem": "latin", "antioch": "latin", "artoquids": "sunni", "fatimids": "shia",
                  "byzantium": "orthodox", "seljuk": "sunni"}
TRADE_MINUS = ("iq-venice", "iq-genoa", "iq-pisa", "devastation", "unrest")
# Public Works, "Developed" until the Guidebook v20261201 (Daniel Hartsig, 4 Dec 2026): a +1 marker on the location's DV.
# Build Public Works places it "topped by 9 build tokens": with construction
# tiles still on the location it is not developed yet.
DEVELOP = ("plus-1-tile",)
# Power abilities printed on the faction boards (v20261201): "Regional Center trade
# income is halved and harvest never produces econ" (Feudal Economy: Jerusalem,
# Antioch; Nomad Economy: the Seljuks). Halves round up (Guidebook: "round up from 1/2").
HALF_TRADE = {"jerusalem": "Feudal Economy", "antioch": "Feudal Economy", "seljuk": "Nomad Economy"}


def halve_trade(power: str, gross: int) -> int:
    """The Regional Center income after the power's economy: halved for the Feudal and
    Nomad economies, below 0 too (Daniel Hartsig, 4 Dec 2026: "off
    loading the local economy also means off loading the risks"). Halves round
    up, to the next higher whole number (rules, Rounding): 3 → 2, −3 → −1."""
    if power in HALF_TRADE:
        return -((-gross) // 2)
    return gross
BUILDING = ("construction-tile", "construction-tile-2", "construction-tile-3", "construction-tile-4")


def owner_name(o: Optional[str]) -> str:
    return NAMES.get(o, o or "Uncontrolled")


def locations() -> List[dict]:
    return BOARD.definition()["locations"]


def squares(loc: dict) -> Dict[str, Tuple[float, float]]:
    x, y = loc["blk"]
    return {"p": (x, y), "r": (x + PITCH, y), "c": (x + 2 * PITCH, y)}


def _owner_of(flag: Optional[str]) -> Optional[str]:
    """The printed flag as an owner: None for an uncontrolled or independent location."""
    return None if flag in NO_OWNER else flag


def _kind(pid: str) -> Optional[str]:
    if pid.startswith("ctl-") or pid.startswith("uncontrolled-"):
        return "p"
    if pid.startswith("rel-"):
        return "r"
    if pid.startswith("culture-"):
        return "c"
    return None


def _covers(m: dict, at: Tuple[float, float]) -> bool:
    return abs(m["x"] - at[0]) <= ON_SQUARE and abs(m["y"] - at[1]) <= ON_SQUARE


def markers(gv: dict) -> Dict[str, Dict[str, List[dict]]]:
    """The control markers covering each location's squares (or put on the
    location itself), bottom to top: {loc: {"p": [...], "r": [...], "c": [...]}}."""
    locs = locations()
    sq = [(l, k, at) for l in locs for k, at in squares(l).items()]
    out: Dict[str, Dict[str, List[dict]]] = defaultdict(lambda: {"p": [], "r": [], "c": []})
    for m in BOARD.state(gv)["pieces"]:
        if m.get("b") != "map":
            continue
        k = _kind(m.get("p") or "")
        if not k:
            continue
        hit = next((l for l, kk, at in sq if kk == k and _covers(m, at)), None)
        if hit is None:                         # on the location itself, not on a block
            best, bd = None, 1e9
            for l in locs:
                d = math.hypot(l["x"] - m["x"], l["y"] - m["y"])
                if d <= REACH[l["kind"]] and d < bd:
                    best, bd = l, d
            hit = best
        if hit is not None:
            out[hit["id"]][k].append(m)
    return out


def control(gv: dict) -> Dict[str, dict]:
    """Each location: owner (a power, an NPP, or None), religion, culture, and
    whether a marker or the printed block says so."""
    mk = markers(gv)
    res = {}
    for l in locations():
        flag, rel, cul = l["ctl"]
        own, own_by = _owner_of(flag), "printed"
        here = mk.get(l["id"]) or {"p": [], "r": [], "c": []}
        if here["p"]:
            top = here["p"][-1]["p"]
            own, own_by = (None if top.startswith("uncontrolled-") else _owner_of(top[4:])), "marker"
        r_by = "printed"
        if here["r"]:
            rel, r_by = here["r"][-1]["p"][4:], "marker"
        c_by = "printed"
        if here["c"]:
            cul, c_by = here["c"][-1]["p"][8:], "marker"
        res[l["id"]] = {"owner": own, "owner_by": own_by, "printed": flag, "religion": rel, "religion_by": r_by,
                        "culture": cul, "culture_by": c_by}
    return res


def areas() -> Dict[str, List[str]]:
    out: Dict[str, List[str]] = defaultdict(list)
    for l in sorted(locations(), key=lambda l: l["name"].lower()):
        out[l["area"]].append(l["id"])
    return dict(out)


def area_name(area: str) -> str:
    names = [BOARD.location(i)["name"] for i in areas().get(area, [])]
    return " / ".join(names) if names else area


def _majority(values: Iterable) -> Optional[str]:
    vals = list(values)
    if not vals:
        return None
    v, n = Counter(vals).most_common(1)[0]
    return v if n * 2 > len(vals) else None


def area_control(ctl: Dict[str, dict]) -> Dict[str, dict]:
    """Each area: the owner, religion and culture of more than half of its
    locations (None: contested). Coastal areas, counted from their connected
    ports, are not covered: the map does not say which ports connect where."""
    out = {}
    for a, ids in areas().items():
        out[a] = {"locations": ids,
                  "owner": _majority(ctl[i]["owner"] for i in ids),
                  "religion": _majority(ctl[i]["religion"] for i in ids),
                  "culture": _majority(ctl[i]["culture"] for i in ids)}
    return out


def _pieces_by_location(gv: dict, kinds: Tuple[str, ...]) -> Dict[str, List[dict]]:
    """Pieces of these kinds on each location (not on a control block)."""
    locs = locations()
    blocks = [at for l in locs for at in squares(l).values()]
    out: Dict[str, List[dict]] = defaultdict(list)
    for m in BOARD.state(gv)["pieces"]:
        if m.get("b") != "map" or m.get("p") not in kinds:
            continue
        if any(_covers(m, at) for at in blocks):
            continue
        near = min(locs, key=lambda l: math.hypot(l["x"] - m["x"], l["y"] - m["y"]))
        if math.hypot(near["x"] - m["x"], near["y"] - m["y"]) <= REACH[near["kind"]]:
            out[near["id"]].append(m)
    return out


def capital(power: str) -> Optional[dict]:
    return next((l for l in locations() if l.get("cap") == power), None)


def local_trade(gv: dict, power: str, besieged: Iterable[str] = (), developed: Iterable[str] = (),
                ctl: Optional[Dict[str, dict]] = None) -> dict:
    """Interim Turn 3, Local Trade, for one power: the capital earns its DV
    (+1 for being a capital), each owned Regional Center not besieged earns 2
    (the capital is one too), less 1 per Italian Quarter, devastation and
    unrest in the power's locations, plus 1 per Public Works in a centre or the
    capital (a +1 tile on it, or ticked by the player). The Feudal and Nomad
    economies halve all of it but the capital's DV (Guidebook v20270101; the
    boards' Finances: Capital DV x1, Unbesieged RC x1, Dev/Unr/IT Qtr /-2, Public
    Works /2). The total may be below 0
    (Daniel Hartsig, 4 Dec 2026). Checked against the faction boards' 1110 finances (Capital DV, Unbesieged
    RC x2, Dev/Unr/IT Qtr x-1): Jerusalem 4 + 4x2 - 3 IQ."""
    if power not in MAJORS:
        raise ValueError(f"No major power {power!r}")
    ctl = ctl or control(gv)
    besieged, developed = set(besieged or ()), set(developed or ())
    rows = []
    minus = _pieces_by_location(gv, TRADE_MINUS)
    marks = _pieces_by_location(gv, DEVELOP + BUILDING)
    for l in locations():
        if ctl[l["id"]]["owner"] != power:
            continue
        major = l["kind"] == "major"
        cap = l.get("cap") == power
        here = [BOARD.piece_name(m["p"]) for m in minus.get(l["id"], [])]
        if not major and not here:
            continue                               # a minor location counts only for what is on it
        kinds = {m["p"] for m in marks.get(l["id"], [])}
        tile = major and bool(kinds & set(DEVELOP))
        building = bool(kinds & set(BUILDING))
        row = {"id": l["id"], "name": l["name"], "capital": cap, "dv": l.get("dv"), "besieged": False,
               "centre": major, "base": 0, "minus": here, "developed_tile": tile and not building,
               "developing": tile and building, "net": 0}
        row["developed"] = major and (row["developed_tile"] or l["id"] in developed)
        if l["id"] in besieged and major:
            row["besieged"] = True
            if not cap:
                row["minus"] = []
                rows.append(row)
                continue
        row["base"] = (int(l.get("dv") or 0) + 1 if cap else 0) + (2 if major and not row["besieged"] else 0)
        row["net"] = row["base"] - len(row["minus"]) + (1 if row["developed"] else 0)
        rows.append(row)
    rows.sort(key=lambda r: (not r["capital"], not r["centre"], r["name"]))
    gross = sum(r["net"] for r in rows)
    whole = sum(int(r["dv"] or 0) + 1 for r in rows if r["capital"])       # the capital's DV is never halved
    total = whole + halve_trade(power, gross - whole)
    cap = capital(power)
    return {"power": power, "rows": rows, "gross": gross, "whole": whole, "total": total, "halved": HALF_TRADE.get(power)
            if total != gross else None,
            "capital": cap["id"] if cap else None,
            "capital_held": bool(cap and ctl[cap["id"]]["owner"] == power)}


def _area_of_point(x: float, y: float) -> Optional[str]:
    best, bd = None, 1e9
    for l in locations():
        d = math.hypot(l["x"] - x, l["y"] - y)
        if d < bd:
            best, bd = l, d
    return best["area"] if best and bd <= HARVEST_REACH else None


def harvest(gv: dict, besieged: Iterable[str] = (), ctl: Optional[Dict[str, dict]] = None) -> dict:
    """Turn 5, Harvest, from the Good (bumper crop) and Poor (failed harvest)
    tokens on the map. A token counts in the area of the nearest location."""
    ctl = ctl or control(gv)
    besieged = set(besieged or ())
    tok: Dict[str, Counter] = defaultdict(Counter)
    tokens, stray = [], []
    for m in BOARD.state(gv)["pieces"]:
        if m.get("b") != "map" or m.get("p") not in ("bumper-crop", "failed-harvest"):
            continue
        a = _area_of_point(m["x"], m["y"])
        kind = "good" if m["p"] == "bumper-crop" else "poor"
        if a is None:
            stray.append(m["id"])
            continue
        tok[a][kind] += 1
        tokens.append({"id": m["id"], "kind": kind, "area": a})
    rows, income = [], Counter()
    for a, c in sorted(tok.items(), key=lambda kv: area_name(kv[0])):
        good, poor = max(0, c["good"] - c["poor"]), max(0, c["poor"] - c["good"])
        gain = Counter()
        if good:
            for i in areas()[a]:
                o = ctl[i]["owner"]
                if o in MAJORS and i not in besieged and o not in HALF_TRADE:
                    gain[o] += 1            # Feudal and Nomad economies: harvest never produces econ
        income.update(gain)
        notes = []
        if poor >= 2:
            notes.append("the ruling player distributes 2 devastation and 2 unrest")
        if good >= 2:
            notes.append("the ruling player removes 2 devastation and 2 unrest")
        rows.append({"area": a, "name": area_name(a), "good": c["good"], "poor": c["poor"], "net_good": good,
                     "net_poor": poor, "income": dict(gain), "notes": notes})
    poor_areas = {r["area"] for r in rows if r["net_poor"]}
    depletion = [m["id"] for m in BOARD.state(gv)["pieces"]
                 if m.get("b") == "map" and m.get("p") == "depletion"
                 and _area_of_point(m["x"], m["y"]) not in poor_areas]
    return {"areas": rows, "income": {p: income.get(p, 0) for p in MAJORS}, "tokens": tokens, "stray": stray,
            "depletion": depletion}


def summary(gv: dict) -> dict:
    """Per power: locations, regional centres, areas held; per religion and
    culture: locations; and the control of every location and area."""
    ctl = control(gv)
    ac = area_control(ctl)
    per = {}
    for p in MAJORS:
        mine = [i for i, c in ctl.items() if c["owner"] == p]
        rcs = [i for i in mine if BOARD.location(i)["kind"] == "major"]
        per[p] = {"locations": len(mine), "centres": sorted(rcs, key=lambda i: BOARD.location(i)["name"]),
                  "areas": sum(1 for a in ac.values() if a["owner"] == p),
                  "religion": POWER_RELIGION.get(p),
                  "religion_locations": sum(1 for c in ctl.values() if c["religion"] == POWER_RELIGION.get(p)),
                  "capital": (capital(p) or {}).get("id"),
                  "capital_held": bool(capital(p) and ctl[capital(p)["id"]]["owner"] == p)}
    return {"powers": per,
            "religions": {r: sum(1 for c in ctl.values() if c["religion"] == r) for r in RELIGIONS},
            "cultures": dict(Counter(c["culture"] for c in ctl.values())),
            "owners": dict(Counter(c["owner"] or "uncontrolled" for c in ctl.values())),
            "locations": ctl, "areas": ac}


# ── changing control: markers put on (or taken off) the block ─────────────

def set_ops(gv: dict, loc_id: str, what: str, value: Optional[str]) -> Tuple[List[dict], str]:
    """Board operations that make ``loc_id``'s owner, religion or culture
    ``value``: the markers on that square come off, and one goes on unless the
    printed block already says it. value None: uncontrolled (owner only);
    "printed": back to the printed state."""
    loc = BOARD.location(loc_id)
    if not loc or "blk" not in loc:
        raise ValueError(f"No location {loc_id!r}")
    k = {"owner": "p", "religion": "r", "culture": "c"}.get(what)
    if not k:
        raise ValueError("Set the owner, the religion or the culture")
    flag, rel, cul = loc["ctl"]
    printed = {"p": _owner_of(flag), "r": rel, "c": cul}[k]
    here = markers(gv).get(loc_id, {}).get(k, [])
    ops = [{"op": "remove", "id": m["id"]} for m in here]
    now = control(gv)[loc_id][{"p": "owner", "r": "religion", "c": "culture"}[k]]
    want = printed if value == "printed" else (None if (k == "p" and value in (None, "uncontrolled")) else value)
    if now == want and not (here and want == printed):
        shown = {"p": owner_name, "r": lambda v: REL_NAMES.get(v, v), "c": lambda v: CUL_NAMES.get(v, v)}[k](now)
        raise ValueError(f"{loc['name']}: the {what} is already {shown}")
    at = squares(loc)[k]
    piece, label = None, None
    if value == "printed":
        label = "as printed"
    elif k == "p":
        if value is None or value == "uncontrolled":
            label = "uncontrolled"
            if flag not in NO_OWNER:
                piece = UNCONTROLLED[loc["t"]]
        else:
            label = owner_name(value)
            if value != printed:
                piece = CTL_PIECE.get(value)
                if not piece:
                    raise ValueError(f"There is no control marker for {owner_name(value)}: "
                                     "only the printed owner can be given back to it")
    elif k == "r":
        if value not in RELIGIONS:
            raise ValueError("The religions are " + ", ".join(RELIGIONS))
        label = REL_NAMES[value]
        piece = f"rel-{value}" if value != printed else None
    else:
        if value not in CULTURES:
            raise ValueError("The cultures are " + ", ".join(CULTURES))
        label = CUL_NAMES[value]
        piece = f"culture-{value}" if value != printed else None
    if piece:
        ops.append({"op": "add", "p": piece, "b": "map", "x": at[0], "y": at[1]})
    if not ops:
        raise ValueError(f"{loc['name']} is already {label}")
    return ops, f"{loc['name']}: {what} {label}"

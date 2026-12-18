"""Castles of Sand: the boards and the pieces on them.

The boards (the map, the six faction boards and the Agreement Board) are
pictures from the TTS module; the page draws the pieces over them where the
players put them. Nothing is enforced: a piece is a picture at a point.

The definition (boards, the 242 named locations of the map, the piece
catalogue) is ``frontend/castle/static/data/cos-board.json``, built from the
TTS folder. Coordinates are board units: PDF points for the map (2016 x 3168),
points at 72 per inch for the other boards.

State: ``game_variables.cos_board = {"seq": n, "pieces": [{id, p, b, x, y, f}]}``
  id  the piece's number in this game
  p   the catalogue piece (cos-board.json "pieces")
  b   the board it is on ("map", a power, "trade")
  x,y its centre, in board units
  f   the face shown (0 front, 1 back)
The list order is the drawing order: the last is on top.

Changes come as operations (``apply_ops``) the server applies one by one on
its own copy, so two players moving pieces at once never undo each other's
work, which a whole-list save would.
"""
import copy
import json
import math
import os
from functools import lru_cache
from typing import Dict, List, Optional, Tuple

KEY = "cos_board"
MAX_OPS = 300

_DEF_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "..",
                         "frontend", "castle", "static", "data", "cos-board.json")


@lru_cache(maxsize=1)
def definition() -> dict:
    with open(_DEF_PATH, encoding="utf-8") as f:
        d = json.load(f)
    from . import nobles as NOBLES          # the Noble boards: no picture, slots drawn by the page
    for bid, g in NOBLES.boards().items():
        d["boards"].setdefault(bid, g)
    return d


def location(loc_id: str) -> Optional[dict]:
    return next((l for l in definition()["locations"] if l["id"] == loc_id), None)


def piece_name(pid: str) -> str:
    pc = definition()["pieces"].get(pid)
    return pc["n"] if pc else pid


def board_name(bid: str) -> str:
    b = definition()["boards"].get(bid)
    return b["name"] if b else bid


def where(b: str, x: float, y: float) -> str:
    """Where a point is, in words: the nearest named location of the map if the
    point is on it, else the board."""
    if b.startswith("nobles-"):
        from . import nobles as NOBLES
        k = NOBLES.slot_at(b, x, y)
        return f"{board_name(b)}, slot {k}" if k else board_name(b)
    if b != "map":
        return f"the {board_name(b)} board" if not board_name(b).endswith("Board") else f"the {board_name(b)}"
    best, bd = None, 1e9
    for l in definition()["locations"]:
        reach = 46 if l["kind"] == "major" else 24
        d = math.hypot(l["x"] - x, l["y"] - y)
        if d <= reach and d < bd:
            best, bd = l, d
    return best["name"] if best else "the map"


def state(gv: dict) -> dict:
    st = gv.get(KEY)
    if not isinstance(st, dict) or not isinstance(st.get("pieces"), list):
        st = {"seq": 0, "pieces": []}
    return st


def _num(v, name) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a number")
    if math.isnan(f) or math.isinf(f):
        raise ValueError(f"{name} must be a number")
    return f


def _place(b: str, x, y) -> Tuple[float, float]:
    bd = definition()["boards"].get(b)
    if not bd:
        raise ValueError(f"No board {b!r}")
    x, y = _num(x, "x"), _num(y, "y")
    return round(min(max(x, 0.0), bd["w"]), 1), round(min(max(y, 0.0), bd["h"]), 1)


# How many of a piece the game has (Daniel Hartsig, 18 Dec 2026: "the repeated units
# did represent a unit cap (nobles and units are not unlimited)"). Each piece of the
# counter sheets is one physical counter, so it is on the boards once at most; a stack
# marker number goes up to 8 times (3 regional centres and 5 other locations of a
# titled land). The other pieces have no cap yet.
CAP_BY_GROUP = {"a1": 1, "b1": 1, "b2": 1, "c1": 1, "militia": 1, "stacks": 8}


_CAPS_PATH = os.path.join(os.path.dirname(_DEF_PATH), "cos-caps.json")


@lru_cache(maxsize=1)
def _caps() -> Dict[str, int]:
    """One of each counter of the sheets (the sheets repeat a counter as often as
    the game has it, and the catalogue keeps the repeats as ids of their own);
    the militia as many as the designer's TTS module has of each (the catalogue
    has one id a kind): cos-caps.json, built by scripts/cos/cos_tts_setup.py."""
    out = {pid: n for g in definition()["groups"] for pid in g["p"]
           for n in [CAP_BY_GROUP.get(g["id"])] if n}
    try:
        with open(_CAPS_PATH, encoding="utf-8") as f:
            for pid, n in (json.load(f).get("militia") or {}).items():
                if pid in out and isinstance(n, int) and n > 0:
                    out[pid] = n
    except FileNotFoundError:
        pass
    return out


def cap(pid: str) -> Optional[int]:
    return _caps().get(pid)


def apply_ops(gv: dict, ops: List[dict]) -> Tuple[dict, List[str], List[str]]:
    """Apply ``ops`` to a copy of the board state of ``gv``.

    Returns (new state, journal lines, refusals). An operation that cannot be
    done (a piece someone else just removed, an unknown picture) is refused on
    its own; the others still apply.

      {"op": "add",    "p": piece, "b": board, "x": .., "y": .., "f": 0}
      {"op": "move",   "id": n, "x": .., "y": .., "b": board (optional)}
      {"op": "flip",   "id": n}
      {"op": "remove", "id": n}
      {"op": "top",    "id": n}             bring to the top of its pile
    """
    if not isinstance(ops, list) or not ops:
        raise ValueError("No operations")
    if len(ops) > MAX_OPS:
        raise ValueError(f"At most {MAX_OPS} operations at a time")
    st = copy.deepcopy(state(gv))
    pieces = st["pieces"]
    cat = definition()["pieces"]
    lines, refused = [], []

    def find(i):
        try:
            i = int(i)
        except (TypeError, ValueError):
            return None
        return next((m for m in pieces if m.get("id") == i), None)

    for op in ops:
        kind = (op or {}).get("op") if isinstance(op, dict) else None
        try:
            if kind == "add":
                pid = op.get("p")
                if pid not in cat:
                    raise ValueError(f"No piece {pid!r}")
                n = cap(pid)
                if n is not None and sum(1 for m in pieces if m["p"] == pid) >= n:
                    raise ValueError(f"{cat[pid]['n']}: all {n} already on the boards" if n > 1
                                     else f"{cat[pid]['n']} is already on the boards (one counter)")
                b = op.get("b") or "map"
                x, y = _place(b, op.get("x"), op.get("y"))
                nf = len(cat[pid].get("f") or [None])
                f = int(op.get("f") or 0)
                st["seq"] = int(st.get("seq") or 0) + 1
                pieces.append({"id": st["seq"], "p": pid, "b": b, "x": x, "y": y, "f": f if 0 <= f < nf else 0})
                lines.append(f"placed {cat[pid]['n']} in {where(b, x, y)}")
            elif kind in ("move", "flip", "remove", "top"):
                m = find(op.get("id"))
                if not m:
                    raise ValueError("That piece is no longer there")
                name = piece_name(m["p"])
                if kind == "move":
                    b = op.get("b") or m["b"]
                    x, y = _place(b, op.get("x"), op.get("y"))
                    before = where(m["b"], m["x"], m["y"])
                    m.update(b=b, x=x, y=y)
                    pieces.remove(m)
                    pieces.append(m)            # a moved piece lands on top
                    after = where(b, x, y)
                    lines.append(f"moved {name} from {before} to {after}" if before != after else f"moved {name} in {after}")
                elif kind == "flip":
                    nf = len(cat.get(m["p"], {}).get("f") or [None])
                    if nf < 2:
                        raise ValueError(f"{name} has one side")
                    m["f"] = (int(m.get("f") or 0) + 1) % nf
                    lines.append(f"flipped {name} in {where(m['b'], m['x'], m['y'])}")
                elif kind == "remove":
                    pieces.remove(m)
                    lines.append(f"took {name} off {where(m['b'], m['x'], m['y'])}")
                else:
                    pieces.remove(m)
                    pieces.append(m)
            else:
                raise ValueError(f"Unknown operation {kind!r}")
        except ValueError as e:
            refused.append(str(e))
    return st, lines, refused


# ── the 1110 scenario on the boards (Scenario Guide 2019, 9 to 16) ───────────

# Track boxes of the map, in map units (measured on the v20261101 map).
_BAGHDAD_CENTRAL = (1888.0, 2048.0)
_FERVOR_ROW_Y = {"latin": 2975.0, "shia": 3041.0, "sunni": 3107.5}
_FERVOR_BOX_X = [1165.6, 1205.3, 1245.0, 1284.8, 1324.5]      # Calm, 2, 3, 4, WAR!
_YEAR_1110 = (1597.5, 2273.0)
_PLAYER_TURN_1 = (1520.5, 2390.5)

# 9.1, the Italian Quarters, by location (two scenario places are not on the 2026 map)
ITALIAN_QUARTERS = {
    "pisa": [("antioch", 1), ("lattikeh", 1)],
    "genoa": [("jableh", 2), ("gibelet", 2), ("tripoli", 1), ("ceasarea", 1), ("acre", 1), ("arsuf", 1)],
    "venice": [("constantinople", 1), ("acre", 1), ("alexandria", 1), ("callipoli", 1), ("abydos", 1), ("smyrna", 1)],
}

# The 1110 treasuries and Command Points printed on the 2026 faction boards
# (Daniel Hartsig, 4 Dec 2026: the boards are right; the Scenarios guide still
# lists 100/80/60).
TREASURY_1110 = {"byzantium": 100, "fatimids": 95, "seljuk": 18, "antioch": 30, "jerusalem": 17, "artoquids": 10}
CP_1110 = {"byzantium": 5, "seljuk": 13, "antioch": 11, "artoquids": 11, "jerusalem": 11, "fatimids": 2}

# What the guide asks for that the server cannot do for the players: which unit
# or noble counter is meant is not said, or the players choose, or the TTS
# module keeps it off the boards. Shown under the map as a list that anyone can
# tick off (cos.setup_done). From the Scenarios guide v20261101 (3 Dec 2026).
MERCENARIES_1110 = {
    "Anatolian": "one each of Cuman Veteran Professional Missile Cavalry (Sunni), Turkoman Professional Missile "
                 "Cavalry (Sunni), Turkoman Professional Missile Cavalry (other), Norman Veteran Heavy Cavalry (Latin), "
                 "Hungarian Professional Infantry (Latin), Bulgar Militia Infantry (Orthodox), Armenian Veteran Heavy "
                 "Infantry (Armenian); two Merchants Militia Naval (no religion)",
    "Levantine": "one each of Turkoman Veteran Professional Cavalry (Sunni), Kurds Veteran Professional Infantry "
                 "(Sunni), Kurds Professional Infantry (Shia), Bedouin Veteran Militia Cavalry (Shia), Azabs Veteran "
                 "Heavy Cavalry (Armenian), Merchants Militia Naval (no religion), Engineer (Armenian)",
    "Sinai": "one each of Sudanese Professional Infantry (Other), Bedouin Veteran Militia Infantry (Shia), Bedouin "
             "Veteran Militia Cavalry (Shia), Bedouin Veteran Professional Cavalry (Shia), Armenians Veteran Heavy "
             "Infantry (Armenian), Merchants Militia Naval (no religion); two Sudanese Veteran Professional Infantry (Other)",
}
TODO_1110 = [
    "Byzantium: 14 depletion, 10 devastation and 7 unrest in owned locations, half of them in Areas 5, 6, 8 and 9.",
    "Seljuks of Rum: 3 depletion, 2 unrest and 1 devastation in owned locations.",
    "Antioch: 4 devastation, 3 depletion and 2 unrest in owned locations.",
    "Jerusalem: 3 depletion, 2 unrest and 1 devastation in owned locations.",
    "Fatimids: 6 depletion, 4 unrest and 3 devastation in owned locations.",
    "NPP locations: the Seljuks, Antioch, the Artoquids and the Fatimids each put 2 devastation, 2 depletion and "
    "2 unrest on the NPP locations of their theater.",
    "Nobles: their counters are on the map as in the TTS set-up; there each noble's card, with its units, its econ "
    "and its stack marker, lies in front of its player, off these boards: give each noble its units and econ.",
    "Damascus besieges Baalbek (the breach is placed): at Baalbek the NPP defense and the Damascus siege force, a Levant "
    "noble with the Head card and a Damascus engineer with weapons; in Damascus a Levant noble with the Area 21 title; "
    "units and econ as for Activating a Minor Power.",
    "Holy Warriors (the Crusade 1 markers are placed, Beirut and Sidon): the King of Norway in Mediterranean Powers #3 "
    "with 2 European professional naval units, 1 European professional heavy infantry, 2 European militia infantry "
    "and 25 econ.",
    "Available mercenaries by theater (the TTS pools are placed on the map; check them against the guide): " + "; ".join(f"{t}: {m}" for t, m in MERCENARIES_1110.items()) + ".",
    "Econ: 3 on each noble and 5 on each embassy (the embassies are printed in grey on each faction board; the TTS "
    "set-up puts them there, but only 3 on each of Byzantium's).",
]


def _near(loc: dict, k: int, n: int) -> Tuple[float, float]:
    """Where the k-th of n markers sits on a location: under its lower left,
    fanned so that all show."""
    r = 40.0 if loc["kind"] == "major" else 17.0
    return round(loc["x"] - r * 0.55 + k * 9.0, 1), round(loc["y"] + r * 0.6 + k * 4.0, 1)


_TTS_PATH = os.path.join(os.path.dirname(__file__), "setup_1110_tts.json")


@lru_cache(maxsize=1)
def tts_1110() -> Tuple[dict, ...]:
    """The pieces the designer's Tabletop Simulator module lays out for 1110,
    on the map, the faction boards and the Agreement Board (built by
    scripts/cos/cos_tts_setup.py from the module's save)."""
    with open(_TTS_PATH, encoding="utf-8") as f:
        return tuple(json.load(f)["pieces"])


def set_up_1110(gv: dict) -> dict:
    """Put on the boards what the 1110 scenario places: the pieces of the TTS
    module's opening (tts_1110), and the markers the server places itself
    where the module has none; return a report with what was not placed."""
    st = {"seq": 0, "pieces": []}
    cat = definition()["pieces"]

    def put(pid, b, x, y, f=0):
        st["seq"] += 1
        st["pieces"].append({"id": st["seq"], "p": pid, "b": b, "x": round(x, 1), "y": round(y, 1), "f": f})

    unknown, keep = {}, []
    for m in tts_1110():
        if m["p"] in cat:
            keep.append(m)
            continue
        # a marker the catalogue has no picture for yet (the minor powers' flags)
        unknown[m["p"]] = unknown.get(m["p"], 0) + 1
        if m["p"].startswith("ctl-"):
            # it still hides the control marker under it (at Tripoli the
            # Tripoli flag lies on a Genoa flag): leave that out too
            keep = [q for q in keep if not (q["p"].startswith("ctl-") and q["b"] == m["b"]
                                            and math.hypot(q["x"] - m["x"], q["y"] - m["y"]) < 8)]
    for m in keep:
        put(m["p"], m["b"], m["x"], m["y"], m.get("f") or 0)
    from_tts = {m["p"] for m in st["pieces"] if m["b"] == "map"}

    def own(pid, *at):
        if pid not in from_tts:
            put(pid, "map", *at)

    own("turn-token", *_YEAR_1110)
    if "turn-token" not in from_tts:
        put("turn-token", "map", *_PLAYER_TURN_1)
    own("baghdad-policy-token", *_BAGHDAD_CENTRAL)
    # the module has the Sunni marker in the Shia row and the Shia one in the
    # Sunni row: the server places the three itself
    put("fervor-christian", "map", _FERVOR_BOX_X[4], _FERVOR_ROW_Y["latin"])     # Latin: War!
    put("fervor-sunni", "map", _FERVOR_BOX_X[1], _FERVOR_ROW_Y["sunni"])         # 2nd box from the left
    put("fervor-shia", "map", _FERVOR_BOX_X[2], _FERVOR_ROW_Y["shia"])           # centre box

    # Damascus lays siege to Baalbek, which has 1 breach (guide 13.7.2)
    own("breach-tile-1", *_near(location("baalbek"), 0, 1))
    # the Holy Warriors' targets: primary Beirut, secondary Sidon (guide 14.2.1)
    if "holy-war-crusade-1-secondary" not in from_tts:
        put("holy-war-crusade-1", "map", *_near(location("beirut"), 0, 1))
        put("holy-war-crusade-1-secondary", "map", *_near(location("sidon"), 0, 1))

    missing = []
    if not any(p.startswith("iq-") for p in from_tts):
        for city, places in ITALIAN_QUARTERS.items():
            for loc_id, n in places:
                loc = location(loc_id)
                if not loc:
                    missing.append(f"{n} {city.capitalize()} quarter{'s' if n > 1 else ''} in {loc_id.capitalize()}")
                    continue
                already = sum(1 for m in st["pieces"] if m["p"].startswith("iq-") and _owner(m, loc))
                for k in range(n):
                    put(f"iq-{city}", "map", *_near(loc, already + k, n))

    gv[KEY] = st
    cos = gv.setdefault("cos", {})
    cos["treasury"] = dict(TREASURY_1110)
    cos["cp"] = {**(cos.get("cp") or {}), **CP_1110}
    cos["setup_done"] = []
    cos["setup_todo"] = list(TODO_1110) + (
        [f"Italian Quarters not on the 2026 map: {', '.join(missing)}. Place them by hand."] if missing else [])
    return {"placed": len(st["pieces"]), "missing_places": missing,
            "not_in_catalogue": dict(sorted(unknown.items()))}


def toggle_setup(gv: dict, i) -> Tuple[List[str], bool]:
    """Tick (or untick) an item of the 1110 set-up list, for everyone to see."""
    cos = gv.setdefault("cos", {})
    todo = cos.get("setup_todo") or []
    if not isinstance(i, int) or not 0 <= i < len(todo):
        raise ValueError("No such set-up item")
    done = list(cos.get("setup_done") or [])
    on = i not in done
    cos["setup_done"] = sorted(done + [i]) if on else [x for x in done if x != i]
    head = todo[i].split(":")[0]
    return [("Set up: " if on else "Not set up: ") + head], on


def _owner(m: dict, loc: dict) -> bool:
    r = 60.0 if loc["kind"] == "major" else 30.0
    return m["b"] == "map" and math.hypot(m["x"] - loc["x"], m["y"] - loc["y"]) <= r

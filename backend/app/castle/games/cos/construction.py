"""Castles of Sand: the Construction step of every interim (Guidebook, Interim
Phase 3), done on the map's own tokens.

  "Remove 1 build and 1 demolition token from each location that is not under
  siege. For each demo token removed from a location, add 1 breach. Once no
  tokens remain on a project, it is complete [and] takes effect immediately."

The tokens are tiles that carry a number (the TTS pictures): a Construction
Tile shows 1, 2, 3 or 4 build tokens; a Demolition Tile 1 or, turned over, 2;
Breach Tile 1 shows 1 or 2, Breach Tile 3 shows 3 or 4. So removing one token
lowers the top tile of the pile by one: a 4 becomes a 3, a 1 goes.

A location is under siege when an Invested marker is on it, or the players
say so. Repair Defenses tops each breach with a build token ("When the build
token is removed, remove the breach token"): the map cannot tell a repair from
a project, so the players name the locations being repaired.

What a finished work does (walls, +1 DV, a structure, a razing) is the
players' to apply: CASTLE says which work finished and what the rule asks. A
+1 tile whose build tokens are gone counts as Developed for Local Trade by
itself (control.local_trade).
"""
import math
from collections import defaultdict
from typing import Dict, Iterable, List, Optional, Tuple

from . import board as BOARD
from . import control as C

BUILD = {"construction-tile": (1,), "construction-tile-2": (2,), "construction-tile-3": (3,), "construction-tile-4": (4,)}
BUILD_TILE = {1: "construction-tile", 2: "construction-tile-2", 3: "construction-tile-3", 4: "construction-tile-4"}
DEMO = {"demolition-tile": (1, 2)}
BREACH = {"breach-tile-1": (1, 2), "breach-tile-3": (3, 4)}
INVESTED = "invested"
FORTS = ("fort-tile", "castle-tile")
RAZED = "razed"
MARKS = tuple(BUILD) + tuple(DEMO) + tuple(BREACH) + (INVESTED, RAZED) + FORTS + C.DEVELOP
_OFFSETS = [(12, 12), (-12, 12), (12, -12), (-12, -12), (0, 16), (16, 0), (-16, 0), (0, -16)]


def value(m: dict) -> int:
    faces = BUILD.get(m["p"]) or DEMO.get(m["p"]) or BREACH.get(m["p"]) or (0,)
    return faces[min(int(m.get("f") or 0), len(faces) - 1)]


def by_location(gv: dict) -> Dict[str, List[dict]]:
    """The construction pieces on each location, bottom to top: on the location
    itself or on one of its control squares (a religious structure is built on
    the religion square)."""
    locs = C.locations()
    sq = [(l["id"], at) for l in locs for at in C.squares(l).values()]
    out: Dict[str, List[dict]] = defaultdict(list)
    for m in BOARD.state(gv)["pieces"]:
        if m.get("b") != "map" or m.get("p") not in MARKS:
            continue
        on = next((lid for lid, at in sq if C._covers(m, at)), None)
        if on is None:
            near = min(locs, key=lambda l: math.hypot(l["x"] - m["x"], l["y"] - m["y"]))
            if math.hypot(near["x"] - m["x"], near["y"] - m["y"]) <= C.REACH[near["kind"]]:
                on = near["id"]
        if on:
            out[on].append(m)
    return out


def _total(pieces: Iterable[dict], kinds) -> int:
    return sum(value(m) for m in pieces if m["p"] in kinds)


def preview(gv: dict) -> List[dict]:
    """Every location with build or demolition tokens: what the step would do."""
    names = {l["id"]: l["name"] for l in C.locations()}
    rows = []
    for lid, ps in sorted(by_location(gv).items(), key=lambda kv: names.get(kv[0], kv[0])):
        b, d = _total(ps, BUILD), _total(ps, DEMO)
        if not (b or d):
            continue
        rows.append({"location": lid, "name": names.get(lid, lid), "build": b, "demolition": d,
                     "breaches": _total(ps, BREACH), "invested": any(m["p"] == INVESTED for m in ps),
                     "developing": any(m["p"] in C.DEVELOP for m in ps), "fort": any(m["p"] in FORTS for m in ps),
                     "razed": any(m["p"] == RAZED for m in ps)})
    return rows


def _free_spot(loc: dict) -> Tuple[float, float]:
    """A point on the location, off every control square, for a new breach."""
    blocks = [at for l in C.locations() for at in C.squares(l).values()]
    for dx, dy in _OFFSETS:
        x, y = loc["x"] + dx, loc["y"] + dy
        if not any(abs(x - a) <= C.ON_SQUARE and abs(y - b) <= C.ON_SQUARE for a, b in blocks):
            return x, y
    return loc["x"], loc["y"] + 8


def _lower(m: dict) -> List[dict]:
    """Ops to take one token off a numbered tile."""
    v, p = value(m), m["p"]
    if v <= 1:
        return [{"op": "remove", "id": m["id"]}]
    if p in BUILD:
        return [{"op": "remove", "id": m["id"]}, {"op": "add", "p": BUILD_TILE[v - 1], "b": "map", "x": m["x"], "y": m["y"]}]
    if p == "breach-tile-3" and v == 3:
        return [{"op": "remove", "id": m["id"]}, {"op": "add", "p": "breach-tile-1", "b": "map", "x": m["x"], "y": m["y"], "f": 1}]
    return [{"op": "flip", "id": m["id"]}]          # demolition 2 → 1, breach 2 → 1, breach 4 → 3


def _raise_breach(ps: List[dict], loc: dict) -> List[dict]:
    """Ops to add one breach token on a location."""
    br = [m for m in ps if m["p"] in BREACH]
    for want in (1, 3):                             # a 1 turns to 2, a 3 to 4
        m = next((m for m in reversed(br) if value(m) == want), None)
        if m:
            return [{"op": "flip", "id": m["id"]}]
    m = next((m for m in reversed(br) if value(m) == 2), None)
    if m:
        return [{"op": "remove", "id": m["id"]}, {"op": "add", "p": "breach-tile-3", "b": "map", "x": m["x"], "y": m["y"]}]
    x, y = _free_spot(loc)
    return [{"op": "add", "p": "breach-tile-1", "b": "map", "x": x, "y": y}]


def _apply(gv: dict, ops: List[dict]) -> None:
    st, _lines, refused = BOARD.apply_ops(gv, ops)
    if refused:
        raise ValueError("; ".join(refused))
    gv[BOARD.KEY] = st


def run(gv: dict, besieged: Iterable[str] = (), repairs: Iterable[str] = ()) -> dict:
    """The Construction step, in place on gv. Returns {"rows", "lines"}."""
    besieged, repairs = set(besieged or ()), set(repairs or ())
    rows, lines = [], []
    for r in preview(gv):
        lid, name = r["location"], r["name"]
        loc = BOARD.location(lid)
        if r["invested"] or lid in besieged:
            rows.append({**r, "skipped": "under siege"})
            lines.append(f"{name}: under siege, no work done")
            continue
        did, notes = [], []
        if r["build"]:
            ps = by_location(gv)[lid]
            top = [m for m in ps if m["p"] in BUILD][-1]
            _apply(gv, _lower(top))
            left = r["build"] - 1
            if lid in repairs and r["breaches"]:
                ps = by_location(gv)[lid]
                _apply(gv, _lower([m for m in ps if m["p"] in BREACH][-1]))
                did.append(f"build {r['build']} → {left}, a breach repaired")
            else:
                did.append(f"build {r['build']} → {left}")
            if not left:
                if lid in repairs:
                    notes.append("the repair is done")
                elif r["developing"]:
                    notes.append("Public Works complete: the +1 raises its DV by 1 (Developed)")
                elif r["fort"]:
                    notes.append("fortifications complete: they take effect now")
                else:
                    notes.append("the work is complete and takes effect now")
        if r["demolition"]:
            ps = by_location(gv)[lid]
            top = [m for m in ps if m["p"] in DEMO][-1]
            _apply(gv, _lower(top) + _raise_breach(ps, loc))
            left = r["demolition"] - 1
            did.append(f"demolition {r['demolition']} → {left}, +1 breach")
            if not left:
                notes.append("razing complete: place unrest there and remove all its breaches; it is no longer fortified"
                             if r["razed"] else "the demolition is complete and takes effect now")
        after = by_location(gv).get(lid, [])
        row = {**r, "skipped": None, "done": did, "complete": notes,
               "build_after": _total(after, BUILD), "demolition_after": _total(after, DEMO),
               "breaches_after": _total(after, BREACH)}
        rows.append(row)
        said = "; ".join(notes)
        lines.append(f"{name}: {', '.join(did)}" + (f". {said[:1].upper()}{said[1:]}" if notes else ""))
    if not rows:
        lines.append("No build or demolition tokens on the map")
    return {"rows": rows, "lines": lines}

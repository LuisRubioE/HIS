"""Primus Inter Pares: each major power's VP, worked out by the server.

The browser used to work them out (castle-app.js, _pipTotalVp) and save them,
and browsers that disagreed overwrote each other (production game 35: the
Papacy's VP went 5 <-> 7). The server now works them out the same way after
every write (castle/derived.py) and the browser only shows them.

The sum, as _pipTotalVp has it:
  * keys: the power's VP for the number of keys it holds (a control marker of
    the power on a key, not in unrest or plague), by its table; at or beyond
    its autowin count, the table's last value;
  * Normandy: +1 per fortress it controls, at most 9 (a printed fortress, or a
    plain space with a fortification);
  * Papacy: the excommunications track (0..12);
  * 1 per cathedral on a space the power controls;
  * the VP markers of the power's store, the old manual 'Cathedral controlled'
    entries left out.
A space's controller is its control marker's power, else its first colour.
"""
import json
import os
from typing import Dict, Optional

MAJORS = ("seljuk", "byzantium", "hre", "normandy", "papacy")
VP_TABLE = {   # [cards, VP] by number of keys
    "seljuk":    [[1, 0], [2, 1], [2, 3], [3, 5], [3, 7], [3, 9], [4, 11], [4, 13], [4, 15], [5, 17], [5, 19], [5, 21]],
    "byzantium": [[1, 0], [1, 2], [2, 4], [3, 6], [3, 8], [4, 10], [4, 12], [5, 14], [5, 16], [5, 18], [6, 20]],
    "hre":       [[1, 0], [1, 0], [1, 0], [2, 1], [2, 2], [3, 3], [3, 4], [4, 5], [4, 6], [5, 7], [5, 8], [6, 9],
                  [6, 10], [7, 11], [7, 12], [8, 13], [8, 14]],
    "normandy":  [[1, 0], [2, 2], [2, 4], [3, 6], [3, 8], [4, 10], [4, 12], [5, 14], [5, 16], [6, 18]],
    "papacy":    [[1, 0], [1, 2], [2, 3], [2, 4], [3, 5], [3, 6], [4, 7], [4, 8]],
}
AUTOWIN = {"seljuk": 12, "byzantium": 11, "hre": 17, "normandy": 10, "papacy": 8}
CATHEDRAL_MANUAL = "Cathedral controlled"

_BOARD: Optional[dict] = None


def board() -> dict:
    global _BOARD
    if _BOARD is None:
        path = os.path.join(os.path.dirname(__file__), "..", "..", "..", "frontend", "castle", "static", "data", "pip-board.json")
        try:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
        except OSError:
            d = {}
        _BOARD = {"cities": {c["id"]: c for c in d.get("cities", []) if isinstance(c, dict) and c.get("id")},
                  "initial": d.get("initialMarkers", [])}
    return _BOARD


def _num(x) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def _row(power: str, keys: int):
    if keys < 0:
        return None
    if keys >= AUTOWIN[power]:
        return VP_TABLE[power][-1]
    t = VP_TABLE[power]
    return t[keys] if keys < len(t) else t[-1]


def compute(gv: dict) -> Dict[str, dict]:
    gv = gv or {}
    b = board()
    cities = b["cities"]
    ms = gv.get("pip_markers")
    markers = [m for m in (ms if isinstance(ms, list) else b["initial"]) if isinstance(m, dict)]
    ctrl: Dict[str, str] = {}
    for m in markers:                 # the first control marker on a space counts, as in the browser
        if m.get("kind") == "control" and m.get("city") not in ctrl:
            ctrl[m.get("city")] = m.get("power")

    def controller(cid):
        if cid in ctrl:
            return ctrl[cid]
        c = cities.get(cid) or {}
        cols = c.get("colors") or []
        return cols[0] if cols else "grey"

    blocked = {m.get("city") for m in markers if m.get("kind") in ("unrest", "plague")}
    keys = {p: 0 for p in MAJORS}
    for m in markers:
        if m.get("kind") != "control" or m.get("city") in blocked:
            continue
        c = cities.get(m.get("city"))
        if c and c.get("shape") == "key" and m.get("power") in keys:
            keys[m["power"]] += 1
    fortified = {m.get("city") for m in markers if m.get("kind") == "fortification"}
    fortresses = sum(1 for cid, c in cities.items()
                     if (c.get("shape") == "fortress" or ((c.get("shape") or "space") == "space" and cid in fortified))
                     and controller(cid) == "normandy")
    cathedrals = {m.get("city") for m in markers if m.get("kind") == "cathedral" and m.get("city") in cities}
    excom = int(max(0, min(12, _num(gv.get("pip_excom") or 0))))
    store = gv.get("pip_vp_store") if isinstance(gv.get("pip_vp_store"), dict) else {}
    out = {}
    for p in MAJORS:
        row = _row(p, keys[p])
        items = store.get(p) if isinstance(store.get(p), list) else []
        o = {
            "keys": keys[p],
            "keys_vp": row[1] if row else 0,
            "fortresses": min(9, fortresses) if p == "normandy" else 0,
            "excom": excom if p == "papacy" else 0,
            "cathedrals": sum(1 for c in cathedrals if controller(c) == p),
            "store": sum(_num(x.get("vp")) for x in items
                         if isinstance(x, dict) and str(x.get("label") or "") != CATHEDRAL_MANUAL),
        }
        total = o["keys_vp"] + o["fortresses"] + o["excom"] + o["cathedrals"] + o["store"]
        o["total"] = int(total) if float(total).is_integer() else total
        out[p] = o
    return out


def totals(gv: dict) -> Dict[str, int]:
    return {p: v["total"] for p, v in compute(gv).items()}


def refresh(db, game, user_id: Optional[int] = None, user_name: str = "system") -> Dict[str, int]:
    """Set each PIP major's current_vp to what the board gives, and journal the
    changes. Returns the changes {faction: new VP}."""
    if getattr(game, "game_type_code", None) != "pip" or getattr(game, "status", None) not in ("active", None):
        return {}
    gv = game.game_variables or {}
    if not isinstance(gv.get("pip_markers"), list):
        return {}          # the map was never opened: nothing on it to count yet
    from . import models as m
    from .deck_engine import _log
    want = totals(gv)
    players = db.query(m.CastleGamePlayer).filter(m.CastleGamePlayer.game_id == game.id,
                                                   m.CastleGamePlayer.faction.in_(MAJORS)).all()
    new, old = {}, {}
    for p in players:
        v = want.get(p.faction)
        if v is not None and p.current_vp != v:
            old[p.faction], new[p.faction] = p.current_vp, v
            p.current_vp = v
    if new:
        db.flush()
        _log(db, game.id, game.current_turn or 1, user_id, user_name, "pip_vp_from_map", {"vp": new, "old_vp": old})
    return new

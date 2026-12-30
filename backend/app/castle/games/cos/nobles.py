"""Castles of Sand: the Noble boards, one per power.

On the table (and in TTS) a Noble card is played in front of its player, the
cards that change it (faction cards, title cards, events assigned to it) go
with it, and so do the units and the econ with that noble (Daniel Hartsig,
18 Dec 2026: "Once a noble card is played their stats could be listed on their
Noble Board with subsequent card plays listed as adjustments to those stats ...
with space for units and econ to be dropped ... Minor powers will need slots
for their nobles").

Each board is a grid of slots. A slot holds a noble: its name, its printed
stats (P, S, T; a "Null" noble has none) and the adjustments, each a card's name
and what it adds; the page shows the totals. The units and econ are ordinary
pieces of the boards (board.py), placed on a Noble board inside the slot's
frame: the board ids are "nobles-<power>". The 9th copy of a stack marker goes
there too: it tags the noble that holds that title. Until 24 December 2026 all the
minors shared one board, "nobles-minors": it stays for the games that used it.

Nothing is enforced: the players keep it as they keep the table. Since 30 December 2026
a slot and its adjustments may be the real cards (noble_cards.py); what is written by hand
here stays for the rest (an injury, a trait) and for the older games. The Holy Warriors'
nobles have a board of their own, "nobles-holy".

State: game_variables.cos_nobles = {board id: {slot number (str): slot}}
  slot = {"name": str, "base": {"P": n, "S": n, "T": n} | None, "owner": power | None,
          "mods": [{"name": str, "d": {"P": n, "S": n, "T": n}}], "note": str}
  With a real card: "inst" (the card instance) on the slot; "inst", "kind" (royal, office,
  title, event) and "power" (whose hand it goes back to) on an adjustment.
"""
import re
from typing import Dict, List, Optional, Tuple

from . import relations as RELATIONS
from . import setup as COS

KEY = "cos_nobles"
STATS = ("P", "S", "T")
COLS, SLOT_W, SLOT_H = 3, 300, 230
# 3 nobles + the most titles before the power wins (Daniel Hartsig, 24 Dec 2026). A
# minor has 3, and 6 when it is played as a major power.
SLOTS = {"byzantium": 15, "antioch": 7, "fatimids": 10, "seljuk": 10, "artoquids": 6, "jerusalem": 6}
MINOR_SLOTS = 6
SHARED, SHARED_SLOTS = "nobles-minors", 18
HOLY = "nobles-holy"
_STAT = re.compile(r"P\s*([+-]?\d+)\s*S\s*([+-]?\d+)\s*T\s*([+-]?\d+)", re.I)


def boards() -> Dict[str, dict]:
    """The Noble boards, as board.py's definition lists boards (no picture)."""
    out = {}
    for p in COS.ORDER:
        out[f"nobles-{p}"] = _geom(f"{COS.LABELS[p]}: nobles", SLOTS[p])
    for p in RELATIONS.MINORS:
        out[f"nobles-{p}"] = _geom(f"{RELATIONS.LABELS[p]}: nobles", MINOR_SLOTS)
    out[HOLY] = _geom("Holy Warriors: nobles", MINOR_SLOTS)
    out[SHARED] = _geom("Minor powers: nobles", SHARED_SLOTS)
    return out


def _geom(name: str, n: int) -> dict:
    rows = (n + COLS - 1) // COLS
    return {"name": name, "virtual": "nobles", "slots": n, "cols": COLS, "slot_w": SLOT_W, "slot_h": SLOT_H,
            "w": COLS * SLOT_W, "h": rows * SLOT_H}


def slot_at(board: str, x: float, y: float) -> Optional[int]:
    g = boards().get(board)
    if not g:
        return None
    k = int(y // SLOT_H) * COLS + int(x // SLOT_W) + 1
    return k if 1 <= k <= g["slots"] else None


def parse_stats(text: str) -> Optional[Dict[str, int]]:
    """"Eastern Noble (P7 S5 T2)" → {P: 7, S: 5, T: 2}; "Faction Head (P+3 S+2 T+1)" → {P: 3, ...}."""
    m = _STAT.search(text or "")
    return {k: int(v) for k, v in zip(STATS, m.groups())} if m else None


def state(gv: dict) -> Dict[str, Dict[str, dict]]:
    st = gv.get(KEY)
    return st if isinstance(st, dict) else {}


def totals(slot: dict) -> Optional[Dict[str, int]]:
    if not slot.get("base"):
        return None
    t = dict(slot["base"])
    for m in slot.get("mods") or []:
        for k in STATS:
            t[k] = t.get(k, 0) + int((m.get("d") or {}).get(k, 0))
    return t


def _stats(v, name: str, delta: bool) -> Optional[Dict[str, int]]:
    if v is None:
        return parse_stats(name)
    if not isinstance(v, dict) or set(v) - set(STATS):
        raise ValueError("Stats are P, S and T")
    out = {}
    for k in STATS:
        n = v.get(k, 0)
        if not isinstance(n, int) or not (-20 <= n <= 20):
            raise ValueError(f"{k}: a whole number, -20 to 20")
        out[k] = n
    return out


def apply_ops(gv: dict, ops: List[dict]) -> Tuple[dict, List[str], List[str]]:
    """Apply ops to a copy of the Noble boards; return (state, journal lines, refusals).

      {"op": "seat",  "board": b, "slot": n, "name": str, "stats": {P,S,T} | None, "owner": power}
                      a noble into an empty slot (stats read from the name when not given)
      {"op": "clear", "board": b, "slot": n}            the noble leaves (its pieces stay where they are)
      {"op": "mod",   "board": b, "slot": n, "name": str, "d": {P,S,T} | None}   an adjustment
      {"op": "unmod", "board": b, "slot": n, "k": index}
      {"op": "adjust", "board": b, "slot": n, "k": index, "d": {P,S,T}}    what a card on the noble gives him
      {"op": "note",  "board": b, "slot": n, "note": str}
    """
    import copy
    if not isinstance(ops, list) or not ops or len(ops) > 50:
        raise ValueError("Send 1 to 50 operations")
    st = copy.deepcopy(state(gv))
    lines, refused = [], []
    geo = boards()
    for op in ops:
        try:
            if not isinstance(op, dict):
                raise ValueError("Bad operation")
            kind, b, n = op.get("op"), op.get("board"), op.get("slot")
            if b not in geo:
                raise ValueError(f"No Noble board {b!r}")
            slots = st.setdefault(b, {})
            cur = slots.get(str(n))
            # a noble seated when the board had more slots (until 24 Dec 2026) keeps its place
            if not isinstance(n, int) or not (1 <= n <= geo[b]["slots"] or cur):
                raise ValueError(f"No slot {n!r} on {geo[b]['name']}")
            where = f"{geo[b]['name']}, slot {n}"
            if kind == "seat":
                if cur:
                    raise ValueError(f"{where} holds {cur['name']}: clear it first")
                name = (op.get("name") or "").strip()[:80]
                if not name:
                    raise ValueError("Name the noble")
                owner = op.get("owner") or None
                if b == SHARED and owner is not None and not isinstance(owner, str):
                    raise ValueError("Bad owner")
                slots[str(n)] = {"name": name, "base": _stats(op.get("stats"), name, False),
                                 "owner": (owner or "")[:40] or None, "mods": [], "note": ""}
                lines.append(f"{name} takes {where}")
            elif kind in ("clear", "mod", "unmod", "adjust", "note"):
                if not cur:
                    raise ValueError(f"{where} is empty")
                if kind == "clear" and cur.get("inst"):
                    raise ValueError(f"{where}: {cur['name']} is a card in play: disband it")
                if kind == "clear":
                    slots.pop(str(n))
                    lines.append(f"{cur['name']} leaves {where}")
                elif kind == "mod":
                    name = (op.get("name") or "").strip()[:80]
                    if not name:
                        raise ValueError("Name the card that changes the noble")
                    if len(cur["mods"]) >= 12:
                        raise ValueError("12 adjustments at most")
                    cur["mods"].append({"name": name, "d": _stats(op.get("d"), name, True) or {k: 0 for k in STATS}})
                    lines.append(f"{cur['name']} ({where}): {name}")
                elif kind == "unmod":
                    k = op.get("k")
                    if not isinstance(k, int) or not 0 <= k < len(cur["mods"]):
                        raise ValueError("No such adjustment")
                    if cur["mods"][k].get("inst"):
                        raise ValueError(f"{cur['mods'][k]['name']} is a card in play: say where it goes")
                    gone = cur["mods"].pop(k)
                    lines.append(f"{cur['name']} ({where}): {gone['name']} taken off")
                elif kind == "adjust":
                    k = op.get("k")
                    if not isinstance(k, int) or not 0 <= k < len(cur["mods"]):
                        raise ValueError("No such adjustment")
                    d = _stats(op.get("d") or {}, "", True)
                    cur["mods"][k]["d"] = d
                    lines.append(f"{cur['name']} ({where}): {cur['mods'][k]['name']} gives "
                                 + " ".join(f"{s}{d[s]:+d}" for s in STATS))
                else:
                    cur["note"] = (op.get("note") or "").strip()[:160]
                    lines.append(f"{cur['name']} ({where}): note {cur['note'] or 'cleared'}")
            else:
                raise ValueError(f"Unknown operation {kind!r}")
        except ValueError as e:
            refused.append(str(e))
    return st, lines, refused

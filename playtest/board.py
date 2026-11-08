"""PIP map: static board definition, marker edits and derived values.

Mirrors what castle-app.js does in the browser, because with no browser open
nobody else seeds the board, consolidates stacks or recomputes victory points.
Sources: castle-app.js (_pipConsolidateMarkers, _pipAssignControl, _pipKeyCounts,
_pipTotalVp, _PIP_VP_TABLE) and deck_engine.py (_pip_key_counts).
"""
from __future__ import annotations

import copy
import json
import os
from collections import defaultdict
from typing import Any

from .config import MAJORS

_BOARD_PATH = os.path.join(os.path.dirname(__file__), "..", "frontend", "castle", "static", "data", "pip-board.json")
# Off-board boxes, as castle-app.js _PIP_OFFBOARD has them, and the Turn Track
# (eliminated naval units and naval leaders wait there; they go back to the
# pool when the turn advances).
HOLDING_BOXES = ["crusade", "fw_karakhanid", "fw_pechenegs", "fw_georgia", "fw_nizari", "turn_track"]
HOLDING_NAMES = {"crusade": "Crusade", "fw_karakhanid": "Karakhanid War (Seljuk foreign war)",
                 "fw_pechenegs": "War against the Pechenegs (Byzantine foreign war)", "fw_georgia": "War of Georgia (Seljuk foreign war)",
                 "fw_nizari": "Nizari Revolts (Seljuk foreign war)",
                 "turn_track": "Turn Track (eliminated naval squadrons and naval leaders wait here until the next turn)"}

# The counters each major power has (castle-app.js PIP_MAJOR_MIX / _pipCounterKinds):
# (value, how many, troop types that counter can show). Every power's troop
# stacks, wherever they are, must be makeable from these at once.
_MAJOR_MIX = {"byzantium": [1, 1, 4, 16], "hre": [2, 2, 5, 16], "normandy": [2, 2, 4, 6], "papacy": [1, 2, 3, 3]}


def counter_kinds(power: str):
    if power == "seljuk":
        return [(6, 2, {"R", "C"}), (4, 4, {"R", "C"}), (2, 4, {"R", "C"}), (1, 8, {"R", "C"})]
    if power in _MAJOR_MIX:
        return [(v, n, {"R", "M"}) for v, n in zip((6, 4, 2, 1), _MAJOR_MIX[power])]
    return None   # minor powers: not checked here


def counters_fit(power: str, stacks: list[tuple[int, str]]) -> bool:
    """Can the power's counters make all these (total, troop type) stacks at once?"""
    kinds = counter_kinds(power)
    if kinds is None:
        return True
    stacks = sorted(stacks, reverse=True)
    if any(t not in {x for k in kinds for x in k[2]} for _, t in stacks):
        return False
    memo = {}

    def go(j, avail):
        if j == len(stacks):
            return True
        key = (j, avail)
        if key in memo:
            return memo[key]
        total, ttype = stacks[j]
        usable = [i for i, k in enumerate(kinds) if ttype in k[2]]
        ok = False

        def pick(ui, rem, av):
            nonlocal ok
            if ok:
                return
            if rem == 0:
                ok = go(j + 1, tuple(av))
                return
            if ui == len(usable):
                return
            i = usable[ui]
            v = kinds[i][0]
            for c in range(min(av[i], rem // v), -1, -1):
                av2 = list(av); av2[i] -= c
                pick(ui + 1, rem - c * v, av2)
                if ok:
                    return
        pick(0, total, list(avail))
        memo[key] = ok
        return ok
    return go(0, tuple(k[1] for k in kinds))


def unfit_powers(markers: list) -> set:
    by: dict[str, list] = defaultdict(list)
    for m in markers:
        if m.get("kind") == "troops" and int(m.get("count") or 0) > 0:
            by[m.get("power")].append((int(m["count"]), m.get("ttype")))
    return {p for p, st in by.items() if not counters_fit(p, st)}
STATUS_KINDS = {"unrest", "plunder", "madrasa", "cathedral", "plague", "fortification", "hospital"}
UNIT_KINDS = {"troops", "ship", "leader", "naval_leader", "antipope"}
TROOP_TYPES = {"R": "regular", "M": "mercenary", "C": "cavalry"}

_AUTOWIN = {"seljuk": 12, "byzantium": 11, "hre": 17, "normandy": 10, "papacy": 8}
_VP_TABLE = {   # index = key count, value = [cards, vp]
    "seljuk":    [[1,0],[2,1],[2,3],[3,5],[3,7],[3,9],[4,11],[4,13],[4,15],[5,17],[5,19],[5,21]],
    "byzantium": [[1,0],[1,2],[2,4],[3,6],[3,8],[4,10],[4,12],[5,14],[5,16],[5,18],[6,20]],
    "hre":       [[1,0],[1,0],[1,0],[2,1],[2,2],[3,3],[3,4],[4,5],[4,6],[5,7],[5,8],[6,9],[6,10],[7,11],[7,12],[8,13],[8,14]],
    "normandy":  [[1,0],[2,2],[2,4],[3,6],[3,8],[4,10],[4,12],[5,14],[5,16],[6,18]],
    "papacy":    [[1,0],[1,2],[2,3],[2,4],[3,5],[3,6],[4,7],[4,8]],
}
# Initial minor-power influence (castle-app.js PIP_MINORS; marked there as a best guess).
MINOR_INIT = {
    "fatimids":   {"seljuk": 0, "byzantium": 0, "hre": 1, "normandy": 0, "papacy": 2},
    "hungary":    {"seljuk": 2, "byzantium": 0, "hre": 0, "normandy": 0, "papacy": 1},
    "poland":     {"seljuk": 1, "byzantium": 0, "hre": 2, "normandy": 0, "papacy": 0},
    "venice":     {"seljuk": 0, "byzantium": 1, "hre": 0, "normandy": 2, "papacy": 0},
    "kievan_rus": {"seljuk": 0, "byzantium": 3, "hre": 1, "normandy": 2, "papacy": 0},
}


class Board:
    def __init__(self, path: str = _BOARD_PATH):
        with open(path, encoding="utf-8") as f:
            self.d = json.load(f)
        self.cities = {c["id"]: c for c in self.d["cities"]}
        self.seas = {s["id"]: s for s in self.d["seas"]}
        self.adj: dict[str, list[tuple[str, bool]]] = defaultdict(list)
        for e in self.d["edges"]:
            is_pass = e.get("type") == "pass"
            self.adj[e["from"]].append((e["to"], is_pass))
            self.adj[e["to"]].append((e["from"], is_pass))

    # ── static description for the agents' system prompt ───────────────────
    def describe(self) -> str:
        lines = ["MAP (id | name | shape | base colours | land connections, (P)=mountain pass | ports):"]
        for c in self.d["cities"]:
            nbrs = ", ".join(f"{n}{'(P)' if p else ''}" for n, p in sorted(self.adj.get(c["id"], [])))
            ports = ",".join(p["sea"] for p in c.get("ports", []))
            cap = " CAPITAL" if c.get("capital") else ""
            lines.append(f"{c['id']} | {c['name']} | {c.get('shape','space')}{cap} | {'/'.join(c.get('colors', []))}"
                         f" | {nbrs or '-'} | {ports or '-'}")
        lines.append("SEA ZONES: " + ", ".join(f"{s['id']} ({s['name']})" for s in self.d["seas"]))
        divs = self.d.get("seaDivisions") or []
        pairs = [d.get("between") for d in divs if d.get("between")]
        if pairs:
            lines.append("ADJACENT SEA ZONES (drawn dividers): " + "; ".join("-".join(p) for p in pairs))
        lines.append("OFF-MAP HOLDING BOXES (units parked there; no control): " + "; ".join(f"{b} = {HOLDING_NAMES[b]}" for b in HOLDING_BOXES))
        lines.append("COUNTERS: each major power's troops must be makeable from its counters at all times (regular/mercenary counters of 6, 4, 2, 1): "
                     + "; ".join(f"{p} {n6}x6 {n4}x4 {n2}x2 {n1}x1" for p, (n6, n4, n2, n1) in _MAJOR_MIX.items())
                     + "; seljuk 2x6 4x4 4x2 8x1 (regulars or cavalry; the Seljuks have no mercenaries, and only they have cavalry). "
                     "An edit that leaves a power with stacks its counters cannot make is refused.")
        lines.append("Shapes: space = plain space, key = key (square), fortress = fortified space, region = special area with fixed control.")
        return "\n".join(lines)

    def initial_markers(self) -> list:
        return consolidate(copy.deepcopy(self.d["initialMarkers"]))

    def is_place(self, pid: str) -> bool:
        return pid in self.cities or pid in self.seas

    def adjacent(self, a: str, b: str) -> tuple[bool, bool]:
        for n, p in self.adj.get(a, []):
            if n == b:
                return True, p
        return False, False

    # ── control and derived values ──────────────────────────────────────────
    def control(self, markers: list, city: str) -> str:
        for m in markers:
            if m.get("city") == city and m.get("kind") == "control":
                return m.get("power")
        c = self.cities.get(city)
        return (c.get("colors") or ["grey"])[0] if c else "grey"

    def key_counts(self, markers: list) -> dict:
        unrest = {m.get("city") for m in markers if m.get("kind") in ("unrest", "plague")}
        counts = {p: 0 for p in MAJORS}
        for m in markers:
            if m.get("kind") != "control" or m.get("city") in unrest:
                continue
            c = self.cities.get(m.get("city"))
            if c and c.get("shape") == "key" and m.get("power") in counts:
                counts[m["power"]] += 1
        return counts

    def fortress_count_normandy(self, markers: list) -> int:
        fortified = {m.get("city") for m in markers if m.get("kind") == "fortification"}
        n = 0
        for c in self.d["cities"]:
            shape = c.get("shape") or "space"
            if (shape == "fortress" or (shape == "space" and c["id"] in fortified)) and self.control(markers, c["id"]) == "normandy":
                n += 1
        return min(9, n)

    def cathedral_count(self, markers: list, power: str) -> int:
        """1 VP per Cathedral to whoever controls its space (counted from the map)."""
        spaces = {m.get("city") for m in markers if m.get("kind") == "cathedral" and m.get("city") in self.cities}
        return sum(1 for c in spaces if self.control(markers, c) == power)

    def total_vp(self, game_vars: dict) -> dict:
        markers = game_vars.get("pip_markers") or []
        store = game_vars.get("pip_vp_store") or {}
        excom = int(game_vars.get("pip_excom") or 0)
        keys = self.key_counts(markers)
        out = {}
        for p in MAJORS:
            k = keys[p]
            tbl = _VP_TABLE[p]
            key_vp = tbl[-1][1] if k >= _AUTOWIN[p] else tbl[k][1]
            vp = key_vp + sum(int(x.get("vp") or 0) for x in (store.get(p) or [])
                              if isinstance(x, dict) and x.get("label") != "Cathedral controlled")
            vp += self.cathedral_count(markers, p)
            if p == "normandy":
                vp += self.fortress_count_normandy(markers)
            if p == "papacy":
                vp += excom
            out[p] = vp
        return out

    def autowin(self, markers: list) -> list[str]:
        keys = self.key_counts(markers)
        return [p for p in MAJORS if keys[p] >= _AUTOWIN[p]]

    # ── readable snapshot of the current map ────────────────────────────────
    def render(self, markers: list) -> str:
        by_place: dict[str, list] = defaultdict(list)
        for m in markers:
            by_place[m.get("city")].append(m)
        lines = []
        for pid in list(self.cities) + list(self.seas) + HOLDING_BOXES:
            ms = by_place.get(pid)
            if not ms:
                continue
            c = self.cities.get(pid)
            shape = c.get("shape") if c else ("off-map box" if pid in HOLDING_BOXES else "sea")
            parts = []
            for m in ms:
                k = m.get("kind")
                if k == "control":
                    continue
                if k == "troops":
                    parts.append(f"{m.get('power')} {m.get('count')}{m.get('ttype')}")
                elif k == "hospital":
                    parts.append("[Hospital of Saint John marker: first hit in each won battle/assault removes no unit]")
                    continue
                elif k == "ship":
                    loan = f" loaned to {m['loanedTo']}" if m.get("loanedTo") else ""
                    parts.append(f"{m.get('power')} {m.get('count')}{m.get('unit') or 'SQ'} naval{loan}")
                elif k in ("leader", "naval_leader", "antipope"):
                    stats = "/".join(str(m[x]) for x in ("mil", "lead", "naval") if m.get(x) is not None)
                    ex = " EXCOMMUNICATED" if m.get("excom") else ""
                    ex += " +SONG OF ROLAND marker (+4 dice in his next battle/assault)" if m.get("roland") else ""
                    parts.append(f"{m.get('power')} {k} '{m.get('name')}'{f' ({stats})' if stats else ''}{ex}")
                else:
                    parts.append(f"[{k}{' ' + m['power'] if m.get('power') else ''}]")
            ctrl = self.control(markers, pid) if c else "-"
            lines.append(f"{pid} ({shape}, control: {ctrl}): " + ("; ".join(parts) if parts else "no units"))
        # Control that differs from the base colour, for spaces with no units.
        listed = {l.split(" ", 1)[0] for l in lines}
        for m in markers:
            if m.get("kind") == "control" and m.get("city") not in listed:
                c = self.cities.get(m["city"], {})
                lines.append(f"{m['city']} ({c.get('shape','?')}, control: {m.get('power')}): no units")
                listed.add(m["city"])
        return "\n".join(lines)


# ── marker list operations ─────────────────────────────────────────────────
def consolidate(markers: list) -> list:
    out, seen = [], {}
    for m in markers or []:
        if not isinstance(m, dict):
            continue
        k = None
        if m.get("kind") == "troops":
            k = ("t", m.get("city"), m.get("power"), m.get("ttype"))
        elif m.get("kind") == "ship":
            k = ("s", m.get("city"), m.get("power"), m.get("unit") or "SQ", m.get("loanedTo") or "")
        if k is not None:
            if k in seen:
                out[seen[k]]["count"] = int(out[seen[k]].get("count") or 0) + int(m.get("count") or 0)
                continue
            seen[k] = len(out)
            out.append(dict(m))
        else:
            out.append(m)
    return [m for m in out if not (m.get("kind") in ("troops", "ship") and int(m.get("count") or 0) <= 0)]


def _match(m: dict, op: dict, place_key: str) -> bool:
    if m.get("city") != op.get(place_key):
        return False
    if op.get("kind") and m.get("kind") != op["kind"]:
        return False
    if op.get("power") and m.get("power") != op["power"]:
        return False
    if m.get("kind") == "troops" and op.get("ttype") and m.get("ttype") != op["ttype"]:
        return False
    if m.get("kind") == "ship" and (op.get("unit") or "SQ") != (m.get("unit") or "SQ"):
        return False
    if op.get("name") and (m.get("name") or "").lower() != op["name"].lower():
        return False
    return True


def apply_ops(board: Board, markers: list, ops: list[dict]) -> tuple[list, list[str], list[str]]:
    """Apply edit operations to a copy. Returns (new_markers, journal_lines, errors_and_notes)."""
    ms = copy.deepcopy(markers)
    journal, notes = [], []
    for i, op in enumerate(ops):
        kind_of_op = op.get("op")
        tag = f"op {i + 1} ({kind_of_op})"
        try:
            if kind_of_op == "move":
                src, dst = op.get("from"), op.get("to")
                if not board.is_place(src) and src not in HOLDING_BOXES:
                    raise ValueError(f"unknown origin '{src}'")
                if not board.is_place(dst) and dst not in HOLDING_BOXES:
                    raise ValueError(f"unknown destination '{dst}'")
                cand = [m for m in ms if _match(m, op, "from")]
                if not cand:
                    raise ValueError(f"no matching {op.get('kind')} of {op.get('power')} in {src}")
                m = cand[0]
                if m.get("kind") in ("troops", "ship"):
                    qty = int(op.get("count") or m.get("count") or 0)
                    have = int(m.get("count") or 0)
                    if qty <= 0 or qty > have:
                        raise ValueError(f"cannot move {qty}, only {have} there")
                    if qty == have:
                        m["city"] = dst
                    else:
                        m["count"] = have - qty
                        ms.append({**m, "city": dst, "count": qty})
                    what = f"{qty}{m.get('ttype') or m.get('unit') or 'SQ'}"
                else:
                    m["city"] = dst
                    what = f"{m.get('kind')} {m.get('name')}"
                if dst in board.seas and m.get("kind") in ("troops", "leader") and not (m.get("kind") == "leader" and m.get("naval") is not None):
                    notes.append(f"{tag}: NOTE {m.get('kind')} placed in sea zone {dst} (land units may only cross the sea by naval transport)")
                if src in board.cities and dst in board.cities:
                    adj, is_pass = board.adjacent(src, dst)
                    if not adj:
                        notes.append(f"{tag}: NOTE {src} and {dst} are not directly connected (fine if this was a multi-step move, transport or a retreat)")
                    elif is_pass:
                        notes.append(f"{tag}: crossed a mountain pass")
                journal.append(f"⤳ {src} → {dst}: {what} {m.get('power')}")
            elif kind_of_op == "add":
                mk = dict(op.get("marker") or {})
                if mk.get("kind") not in UNIT_KINDS | STATUS_KINDS:
                    raise ValueError(f"marker kind must be one of {sorted(UNIT_KINDS | STATUS_KINDS)}; use set_control for control")
                if not (board.is_place(mk.get("city", "")) or mk.get("city") in HOLDING_BOXES):
                    raise ValueError(f"unknown place '{mk.get('city')}'")
                if mk.get("kind") == "troops" and mk.get("ttype") not in TROOP_TYPES:
                    raise ValueError("troops need ttype R, M or C")
                if mk.get("kind") in ("troops", "ship"):
                    mk["count"] = int(mk.get("count") or 1)
                ms.append(mk)
                journal.append(f"＋ {mk.get('city')}: {mk.get('count', '')}{mk.get('ttype') or mk.get('unit') or ''} {mk.get('kind')} {mk.get('name') or ''} {mk.get('power') or ''}".replace("  ", " "))
            elif kind_of_op == "remove":
                cand = [m for m in ms if _match(m, op, "city")]
                if not cand:
                    raise ValueError(f"nothing matching in {op.get('city')}")
                m = cand[0]
                if m.get("kind") in ("troops", "ship"):
                    qty = int(op.get("count") or m.get("count") or 0)
                    if qty > int(m.get("count") or 0):
                        raise ValueError(f"cannot remove {qty}, only {m.get('count')} there")
                    m["count"] = int(m.get("count") or 0) - qty
                    what = f"{qty}{m.get('ttype') or m.get('unit') or 'SQ'}"
                else:
                    ms.remove(m)
                    what = f"{m.get('kind')} {m.get('name') or ''}"
                journal.append(f"✕ {op.get('city')}: {what} {m.get('power') or ''}")
            elif kind_of_op == "set_control":
                city, power = op.get("city"), op.get("power")
                c = board.cities.get(city)
                if not c:
                    raise ValueError(f"unknown city '{city}'")
                if c.get("shape") == "region":
                    raise ValueError(f"{city} has fixed control")
                prev = board.control(ms, city)
                ms = [m for m in ms if not (m.get("city") == city and m.get("kind") == "control")]
                cols, is_key = c.get("colors") or [], c.get("shape") == "key"
                if power in MAJORS:
                    if is_key:
                        ms.append({"city": city, "kind": "control", "power": power, "shape": "square"})
                    elif not (len(cols) == 1 and cols[0] == power):
                        ms.append({"city": city, "kind": "control", "power": power, "shape": "hexagon"})
                elif power == "grey":
                    if not (len(cols) == 1 and cols[0] == "grey"):
                        ms.append({"city": city, "kind": "control", "power": "grey", "shape": "square" if is_key else "hexagon"})
                # minor powers: control shown by base colour, never a marker
                journal.append(f"🚩 {c['name']}: {prev} → {board.control(ms, city)} control")
            elif kind_of_op == "add_status":
                k = op.get("kind")
                if k not in STATUS_KINDS:
                    raise ValueError(f"status kind must be one of {sorted(STATUS_KINDS)}")
                if k == "hospital":
                    if op.get("city") != "crusade":
                        raise ValueError("the Hospital of Saint John marker goes only in the 'crusade' box")
                    if any(m.get("kind") == "hospital" for m in ms):
                        raise ValueError("the Hospital marker is already in play")
                elif not board.is_place(op.get("city", "")):
                    raise ValueError(f"unknown place '{op.get('city')}'")
                mk = {"city": op["city"], "kind": k}
                if op.get("power"):
                    mk["power"] = op["power"]
                ms.append(mk)
                journal.append(f"＋ {op['city']}: {k}{' ' + op['power'] if op.get('power') else ''}")
            elif kind_of_op == "remove_status":
                cand = [m for m in ms if m.get("city") == op.get("city") and m.get("kind") == op.get("kind")
                        and (not op.get("power") or m.get("power") == op.get("power"))]
                if not cand:
                    raise ValueError(f"no {op.get('kind')} marker in {op.get('city')}")
                ms.remove(cand[0])
                journal.append(f"✕ {op['city']}: {op['kind']}")
            elif kind_of_op == "set_leader_field":
                cand = [m for m in ms if m.get("kind") in ("leader", "naval_leader", "antipope")
                        and (m.get("name") or "").lower() == (op.get("name") or "").lower()]
                if not cand:
                    raise ValueError(f"no leader named {op.get('name')}")
                field_name = op.get("field")
                if field_name not in ("excom", "roland", "mil", "lead", "naval", "power"):
                    raise ValueError("field must be excom, roland, mil, lead, naval or power")
                if field_name == "roland" and not (cand[0].get("power") == "normandy" and (cand[0].get("name") or "").lower().startswith("william")):
                    raise ValueError("only William carries the Song of Roland marker")
                if op.get("value") is None:
                    cand[0].pop(field_name, None)
                else:
                    cand[0][field_name] = op.get("value")
                journal.append(f"✎ {op.get('name')}: {field_name} = {op.get('value')}")
            else:
                raise ValueError("unknown op; use move, add, remove, set_control, add_status, remove_status, set_leader_field")
        except ValueError as exc:
            notes.append(f"{tag}: ERROR {exc} (this op was skipped)")
    out = consolidate(ms)
    # The browser refuses a change its counters cannot make; so does the harness.
    newly = unfit_powers(out) - unfit_powers(consolidate(markers))
    if newly:
        notes.append("ERROR: refused, the whole edit was undone: " + ", ".join(sorted(newly))
                     + " would have troop stacks its counters cannot make (see COUNTERS in the map description). Split or merge differently.")
        return consolidate(markers), [], notes
    return out, journal, notes

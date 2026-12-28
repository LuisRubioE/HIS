"""Imperial Elegy: lines of communication and displacement (phase IE-3 of
docs/CASTLE_IE_REGLAS_DISENO.md, section 5.4; catalogue K-1, K-2, K-3, D-14,
D-15, F-2; rulebook 5.6, 5.6.1, 5.6.2, 5.6.3, 5.7, 12.5.1, 17.1, 20.4, 21.1).

Pure: functions of (game_variables, or a Relations built from them) that change
nothing. `apply` moves pieces in a copy of the markers, for whoever decides to.

The trace (5.6). A chain of land connections and naval boxes back to a supply
source, of any length:
  - at peace only through the power's own controlled spaces (4.9.1); to place
    influence also through its allied minors' spaces (12.5.1);
  - at war through friendly spaces, controlled or occupied (4.9.4, 15.3);
  - never through neutral spaces, nor uncontrolled ones;
  - naval boxes always, but at war not a box holding enemy units;
  - the Black Sea and the Eastern Mediterranean meet through the Dardanelles
    space (3.2.9, 3.4.1), so only for who may trace through it; the Eastern
    Mediterranean and the Indian Ocean only once the Suez Canal is built (3.4.3).

Supply sources. A player's: each home key it controls that traces to another of
its controlled home keys (5.6). A minor's: each home key it controls, and the
sources of the player allied with it (5.6.1). Italy, once unified, as a player.

Readings, with their switch (READINGS; a game may override them in
game_variables.ie_rules["loc"], and a caller per call). None is signed yet
(design section 8):
  - IE-R28 `colonial_sources`: colonial home keys (India, Canada...) are home keys,
    so supply sources (the literal "any home key"; they are keys, if not
    territorial ones, 3.2.5). `lone_source`: a player down to one home key has no
    supply source (literal: it must trace "to at least one other").
  - IE-R10 `influence_by_sea`: influence may go to an uncontrolled space next to
    the power's LoC by land, or to a port on a naval box its LoC reaches (the
    design's proposal: 5.6 admits naval boxes). Off: by land only.
  - `start_space` "free": the unit's own space is where the chain starts and is not
    itself tested (an army pacifying an uncontrolled space with its influence, 12.11,
    or in a rebel space it controlled, 21.1, keeps its LoC through its neighbours);
    "strict": the army's space must be traceable too.
  - `dardanelles` "holder": the Black Sea passage only for who may trace through the
    Dardanelles space; "open": for everyone (the controller's permission of 3.4.1
    granted). `suez` "holder": once built, closed at war when an enemy holds Egypt;
    "open": once built, always (the owner's denial, 3.4.3, is not modelled).
  - IE-R29 (20.4) `port_minor_allies`: an allied minor's port is not a "friendly
    port" at peace (literal: the End Phase is at peace, and "if a power does not
    control a port their naval units are eliminated"); uncontrolled ports with the
    power's influence are (20.4 says so).
  - 5.7 "closest": counted in connections over the whole map (land connections,
    port to box, box to box), whoever holds the spaces between; a tie is a choice.
    No friendly controlled space with a LoC: `stranded` (READING), and with none the units
    are eliminated.
"""
import copy
from collections import deque
from typing import Dict, Iterable, List, Optional, Set, Tuple

from .control import PLAYERS, Board, real
from .relations import FRIEND, SELF, Relations, relations

READINGS = {
    "colonial_sources": True,
    "lone_source": False,
    "influence_by_sea": True,
    "start_space": "free",
    "dardanelles": "holder",
    "suez": "holder",
    "port_minor_allies": False,
}
_CHOICES = {"start_space": ("free", "strict"), "dardanelles": ("holder", "open"), "suez": ("holder", "open")}
GATES = {frozenset({"east_med", "black_sea"}): "dardanelles", frozenset({"east_med", "indian"}): "suez"}
BLOCKADE_SEAS = frozenset({"baltic", "black_sea"})         # 17.1: tracing only to these is a blockade


def readings(gv: Optional[dict] = None, **over) -> dict:
    out = dict(READINGS)
    raw = ((gv or {}).get("ie_rules") or {}).get("loc") if isinstance((gv or {}).get("ie_rules"), dict) else None
    for src in (raw if isinstance(raw, dict) else {}, over):
        for k, v in src.items():
            if k not in READINGS:
                continue
            if k in _CHOICES and v not in _CHOICES[k]:
                continue
            if k not in _CHOICES and not isinstance(v, bool):
                continue
            out[k] = v
    return out


def _name(board: Board, p: Optional[str]) -> str:
    return ((board.raw.get("powers") or {}).get(p or "") or {}).get("name") or p or "nobody"


def _sname(board: Board, sid: str) -> str:
    return (board.spaces.get(sid) or board.seas.get(sid) or {}).get("name") or sid


class Loc:
    """The LoC of one power, for one purpose ("army" or "influence")."""

    def __init__(self, rel: Relations, power: str, purpose: str = "army", **over):
        self.rel, self.power, self.purpose = rel, power, purpose
        self.ctl, self.board = rel.ctl, rel.board
        self.r = readings(rel.gv, **over)
        self._over = over
        self.peace = rel.at_peace(power)
        self.is_minor = power not in PLAYERS and not (power == "italy" and self.ctl.italy_unified)
        self._ports_of_box: Dict[str, List[str]] = {}
        for sid in self.board.spaces:
            for z in self.board.ports(sid, self.ctl.suez_built):
                self._ports_of_box.setdefault(z, []).append(sid)
        self.sources: Set[str] = self._sources()
        self.network: Set[str] = self._reach(self.sources)

    # ── what the trace may pass ──────────────────────────────────────────────
    def space_ok(self, sid: str) -> bool:
        p, ctl = self.power, self.ctl
        if self.peace:
            c = ctl.controller(sid)
            if c is None:
                return False
            if c == p:
                return True
            if self.purpose == "influence" and self.rel.allies.get(c) == p:
                return True                                         # 12.5.1
            if self.is_minor and c == self.rel.allies.get(p):
                return True                                         # 5.6.1: to its ally's sources
            return False
        return self.rel.friendly_space(p, sid)

    def box_ok(self, z: str) -> bool:
        return self.peace or not self.rel.enemy_units(self.power, z)

    def ok(self, node: str) -> bool:
        return self.space_ok(node) if node in self.board.spaces else self.box_ok(node)

    def _gate_open(self, a: str, b: str) -> bool:
        g = GATES.get(frozenset({a, b}))
        if g == "suez":
            if not self.ctl.suez_built:
                return False
            if self.r["suez"] == "open" or self.peace or "egypt" not in self.board.spaces:
                return True
            return not self.rel.enemy_space(self.power, "egypt")
        if g == "dardanelles":
            if self.r["dardanelles"] == "open" or "dardanelles" not in self.board.spaces:
                return True
            return self.space_ok("dardanelles")
        return True

    def neighbours(self, node: str) -> List[str]:
        b = self.board
        if node in b.spaces:
            return sorted(b.land[node]) + b.ports(node, self.ctl.suez_built)
        out = [o for x, y in b.sea_edges for o, me in ((y, x), (x, y)) if me == node and self._gate_open(x, y)]
        return out + self._ports_of_box.get(node, [])

    def _reach(self, start: Iterable[str]) -> Set[str]:
        seen = {s for s in start if self.ok(s)}
        q = deque(seen)
        while q:
            x = q.popleft()
            for y in self.neighbours(x):
                if y not in seen and self.ok(y):
                    seen.add(y)
                    q.append(y)
        return seen

    # ── supply sources (5.6, 5.6.1) ──────────────────────────────────────────
    def _sources(self) -> Set[str]:
        ctl, p = self.ctl, self.power
        keys = {h for h in ctl.home_keys(p, colonial=self.r["colonial_sources"]) if self.space_ok(h)}
        if self.is_minor:
            out = set(keys)
            ally = self.rel.allies.get(p)
            if ally and (self.peace or self.rel.relation(p, ally) == FRIEND):
                out |= Loc(self.rel, ally, "army", **self._over).sources
            return out
        if self.r["lone_source"] and len(keys) == 1:
            return keys
        out = set()
        for h in keys:
            if h in out:
                continue
            comp = self._reach([h])
            mine = comp & keys
            if len(mine) >= 2:
                out |= mine
        return out

    # ── questions ────────────────────────────────────────────────────────────
    def has_loc(self, where: str) -> bool:
        """An army in `where` (a space or a naval box) traces a LoC."""
        if where in self.network:
            return True
        if self.r["start_space"] == "strict" and where in self.board.spaces:
            return False
        return any(n in self.network for n in self.neighbours(where))

    def influence_reach(self, sid: str) -> Optional[str]:
        """How the LoC reaches a space for an influence marker (F-2): "land" or the box,
        None if it does not."""
        if sid in self.network:
            return "land"
        if any(n in self.network for n in self.board.land.get(sid, ())):
            return "land"
        if self.r["influence_by_sea"]:
            for z in self.board.ports(sid, self.ctl.suez_built):
                if z in self.network:
                    return z
        return None

    def blockaded(self) -> bool:
        """17.1: the capital traces to no naval box but the Baltic or the Black Sea."""
        from .control import capital
        cap = capital(self.ctl, self.power, self.rel.gv)
        if not cap or not self.space_ok(cap):
            return True
        boxes = {n for n in self._reach([cap]) if n in self.board.seas}
        return not (boxes - BLOCKADE_SEAS)


def _rel(gv_or_rel, markers=None, board=None) -> Relations:
    return gv_or_rel if isinstance(gv_or_rel, Relations) else relations(gv_or_rel, markers, board)


def loc(gv_or_rel, power: str, purpose: str = "army", markers=None, board=None, **over) -> Loc:
    return Loc(_rel(gv_or_rel, markers, board), power, purpose, **over)


# ── F-2: influence (12.5.1) ──────────────────────────────────────────────────

def influence_ok(gv_or_rel, power: str, space: str, markers=None, board=None, **over) -> Tuple[bool, str]:
    """The LoC half of F-2 (12.5.1): may `power` trace a LoC to `space` to place an
    influence marker there? (True, how) or (False, why not, for the menu).

    `gv_or_rel` is game_variables (its ie_markers are read) or a Relations already
    built (to ask about many spaces at once, build `loc(rel, power, "influence")` and
    call its influence_reach). It does not check the rest of 12.5.1 (the space
    uncontrolled, one player's influence per space) nor 12.5.2 (Africa)."""
    L = loc(gv_or_rel, power, "influence", markers, board, **over)
    b = L.board
    if space not in b.spaces:
        return False, f"{space}: no such space"
    if not L.sources:
        return False, f"{_name(b, power)} has no supply source: no home key it controls traces to another (5.6)"
    how = L.influence_reach(space)
    if how == "land":
        return True, f"LoC by land to {_sname(b, space)}"
    if how:
        return True, f"LoC by sea to {_sname(b, space)} (port on the {_sname(b, how)}, IE-R10)"
    by_sea = " or naval box" if L.r["influence_by_sea"] else ""
    return False, (f"No LoC to {_sname(b, space)}: no adjacent space{by_sea} of {_name(b, power)}'s LoC "
                   f"(its own spaces and its allied minors', back to a supply source; 5.6, 12.5.1)")


def influence_spaces(gv_or_rel, power: str, markers=None, board=None, **over) -> List[str]:
    """Every uncontrolled space with no influence marker that power's LoC reaches (F-2)."""
    L = loc(gv_or_rel, power, "influence", markers, board, **over)
    return sorted(s for s in L.board.spaces
                  if L.ctl.owner(s) is None and L.ctl.influence(s) is None
                  and not (L.board.spaces[s].get("outOfPlay")) and L.influence_reach(s))


# ── broken LoCs (K-3, D-15) ──────────────────────────────────────────────────

def _stacks(rel: Relations, power: str) -> Dict[str, dict]:
    """power's armies on the map, by space or box, with the ECs that go with them."""
    out: Dict[str, dict] = {}
    places = set(rel.board.spaces) | set(rel.board.seas)
    for i, m in enumerate(rel.ctl.markers):
        sid = m.get("space")
        if sid not in places:
            continue
        g = rel.board.group(m)
        if g not in ("army", "ec"):
            continue
        u = {"i": i, "power": rel.ctl.unit_power(m), "group": g}
        if u["power"] != power or (sid in rel.board.spaces and rel.rebel_unit(u, sid)):
            continue
        st = out.setdefault(sid, {"armies": [], "ecs": []})
        st["armies" if g == "army" else "ecs"].append(i)
    return {s: v for s, v in out.items() if v["armies"]}


def broken(gv_or_rel, power: str, markers=None, board=None, **over) -> List[dict]:
    """power's stacks whose armies cannot trace a LoC (5.6.2): [{power, space, armies,
    ecs}]. Only armies check (5.6); at war each such stack loses a step at the start of
    its owner's impulse, fights at -1 and gives no support (K-3, phase IE-5)."""
    rel = _rel(gv_or_rel, markers, board)
    L = Loc(rel, power, "army", **over)
    return [{"power": power, "space": s, "armies": v["armies"], "ecs": v["ecs"]}
            for s, v in sorted(_stacks(rel, power).items()) if not L.has_loc(s)]


# ── displacement (5.7, D-14) ─────────────────────────────────────────────────

def _distances(board: Board, origin: str, suez_built: bool) -> Dict[str, int]:
    """Connections from origin over the whole map, whoever holds what (5.7: "picked up
    and moved")."""
    ports: Dict[str, List[str]] = {}
    for sid in board.spaces:
        for z in board.ports(sid, suez_built):
            ports.setdefault(z, []).append(sid)
    seas: Dict[str, Set[str]] = {}
    for a, b in board.sea_edges:
        if GATES.get(frozenset({a, b})) == "suez" and not suez_built:
            continue
        seas.setdefault(a, set()).add(b)
        seas.setdefault(b, set()).add(a)
    dist = {origin: 0}
    q = deque([origin])
    while q:
        x = q.popleft()
        nxt = (list(board.land.get(x, ())) + board.ports(x, suez_built)) if x in board.spaces \
            else (list(seas.get(x, ())) + ports.get(x, []))
        for y in nxt:
            if y not in dist:
                dist[y] = dist[x] + 1
                q.append(y)
    return dist


def land_destinations(gv_or_rel, power: str, origin: str, armies: bool = True, markers=None, board=None,
                      **over) -> dict:
    """5.7: where land units of power in `origin` displace to: the closest friendly
    controlled spaces with a LoC. {"to": [...], "distance": n | None}; several at the
    same distance are the owner's choice; none: {"to": []}. At peace "friendly
    controlled" is the power's own (4.9.1); at war its own and its friends'
    (4.9.4). Armies never go to naval bases (3.2.8)."""
    rel = _rel(gv_or_rel, markers, board)
    L = Loc(rel, power, "army", **over)
    ctl, b = rel.ctl, rel.board
    dist = _distances(b, origin, ctl.suez_built)
    cands = []
    for sid, sp in b.spaces.items():
        if sid == origin or sid not in dist or sp.get("outOfPlay"):
            continue
        if armies and sp.get("type") == "navalbase":
            continue
        c = ctl.controller(sid)
        if c is None:
            continue
        if L.peace:
            if c != power:
                continue
        elif rel.relation(power, c) not in (SELF, FRIEND) or not rel.friendly_space(power, sid):
            continue
        if L.has_loc(sid):
            cands.append(sid)
    if not cands:
        return {"to": [], "distance": None}
    d = min(dist[s] for s in cands)
    return {"to": sorted(s for s in cands if dist[s] == d), "distance": d}


def naval_destinations(gv_or_rel, power: str, origin: str, markers=None, board=None) -> dict:
    """5.7: naval units displace to an adjacent naval box (a choice when the port is on
    two). {"to": [...]}; a unit already at sea does not move."""
    rel = _rel(gv_or_rel, markers, board)
    if origin not in rel.board.spaces:
        return {"to": []}
    return {"to": rel.board.ports(origin, rel.ctl.suez_built)}


def stranded(rel: Relations, power: str, origin: str, armies: bool = True) -> List[str]:
    """READING (5.7 says "the closest friendly controlled space with a LoC" and nothing of a power with
    none): the closest space the power itself controls, LoC or not; for a minor power, else its ally's.
    []: there is none, and the units are eliminated."""
    b, ctl = rel.board, rel.ctl
    dist = _distances(b, origin, ctl.suez_built)
    for who in [power] + ([rel.allies[power]] if rel.allies.get(power) else []):
        cands = [s for s, sp in b.spaces.items() if s != origin and s in dist and not sp.get("outOfPlay")
                 and ctl.controller(s) == who and not (armies and sp.get("type") == "navalbase")]
        if cands:
            d = min(dist[s] for s in cands)
            return sorted(s for s in cands if dist[s] == d)
    return []


def displacement(gv_or_rel, power: str, space: str, markers=None, board=None, last_resort: bool = False, **over) -> dict:
    """5.7 for all of power's units in a space (the end of a war, an event, an
    independence; last_resort: with nowhere to go, `stranded`): {"power", "space", "land": {units, to, auto, distance},
    "naval": {units, to, auto}}. `auto` is the destination when there is no choice."""
    rel = _rel(gv_or_rel, markers, board)
    us = [u for u in rel.ctl.units(space) if u["power"] == power]
    land = [u["i"] for u in us if u["group"] in ("army", "ec", "ef")]
    naval = [u["i"] for u in us if u["group"] == "naval"]
    out = {"power": power, "space": space, "land": None, "naval": None}
    if land:
        has_army = any(u["group"] == "army" for u in us)
        d = land_destinations(rel, power, space, armies=has_army, **over)
        if last_resort and not d["to"]:
            d = {"to": stranded(rel, power, space, has_army), "distance": None}
        out["land"] = {"units": land, "to": d["to"], "distance": d["distance"],
                       "auto": d["to"][0] if len(d["to"]) == 1 else None}
    if naval:
        d = naval_destinations(rel, power, space)
        out["naval"] = {"units": naval, "to": d["to"], "auto": d["to"][0] if len(d["to"]) == 1 else None}
    return out


def peace_displacements(gv_or_rel, powers: Optional[Iterable[str]] = None, markers=None, board=None,
                        **over) -> List[dict]:
    """D-15 (5.6.3, 21.1): at peace an army with a broken LoC displaces at once, with
    the ECs stacked with it. Every such stack of the powers at peace (all the players
    and minors on the map, by default): [{power, space, land: {units, to, auto,
    distance}}]. Powers at war are left out (their broken LoC is K-3)."""
    rel = _rel(gv_or_rel, markers, board)
    if powers is None:
        seen = []
        for m in rel.ctl.markers:
            if rel.board.group(m) == "army":
                p = rel.ctl.unit_power(m)
                if p and p != "rebels" and p not in seen:
                    seen.append(p)
        powers = sorted(seen, key=lambda p: (p not in PLAYERS, PLAYERS.index(p) if p in PLAYERS else 0, p))
    out = []
    for p in powers:
        if not rel.at_peace(p):
            continue
        for st in broken(rel, p, **over):
            if st["space"] not in rel.board.spaces:
                continue                                    # land units at sea: they land with their move
            d = land_destinations(rel, p, st["space"], armies=True, **over)
            units = st["armies"] + st["ecs"]
            out.append({"power": p, "space": st["space"],
                        "land": {"units": units, "to": d["to"], "distance": d["distance"],
                                 "auto": d["to"][0] if len(d["to"]) == 1 else None}})
    return out


# ── 20.4: naval units go to port (IE-R29) ────────────────────────────────────

def port_destinations(gv_or_rel, power: str, where: str, markers=None, board=None, **over) -> dict:
    """20.4: the nearest friendly port for power's naval units in `where` (a box, or a
    port): {"to": [...], "adjacent": bool}; {"to": []}: none, the units are eliminated.
    Friendly: a port the power controls, or an uncontrolled one with its influence;
    an allied minor's only with the reading port_minor_allies (IE-R29). A unit already
    in such a port stays."""
    rel = _rel(gv_or_rel, markers, board)
    r = readings(rel.gv, **over)
    ctl, b = rel.ctl, rel.board

    def friendly(sid: str) -> bool:
        if not b.ports(sid, ctl.suez_built):
            return False
        c = ctl.controller(sid)
        if c == power:
            return True
        if c is None and ctl.owner(sid) is None and ctl.influence(sid) == power:
            return True
        return bool(r["port_minor_allies"] and c and rel.allies.get(c) == power)

    if where in b.spaces and friendly(where):
        return {"to": [where], "adjacent": True}
    start = [where] if where in b.seas else b.ports(where, ctl.suez_built)
    if not start:
        return {"to": [], "adjacent": False}
    ports = [sid for sid in b.spaces if friendly(sid)]
    best, bd = [], None
    for z in start:
        dist = _sea_distances(b, z, ctl.suez_built)
        for sid in ports:
            # boxes crossed to reach it: a port on this very box is 1
            d = min((dist[zz] + 1 for zz in b.ports(sid, ctl.suez_built) if zz in dist), default=None)
            if d is None:
                continue
            if bd is None or d < bd:
                best, bd = [sid], d
            elif d == bd and sid not in best:
                best.append(sid)
    if bd is None:
        return {"to": [], "adjacent": False}
    return {"to": sorted(best), "adjacent": bd == 1}


def _sea_distances(board: Board, box: str, suez_built: bool) -> Dict[str, int]:
    seas: Dict[str, Set[str]] = {}
    for a, b in board.sea_edges:
        if GATES.get(frozenset({a, b})) == "suez" and not suez_built:
            continue
        seas.setdefault(a, set()).add(b)
        seas.setdefault(b, set()).add(a)
    dist = {box: 0}
    q = deque([box])
    while q:
        x = q.popleft()
        for y in seas.get(x, ()):
            if y not in dist:
                dist[y] = dist[x] + 1
                q.append(y)
    return dist


# ── applying a plan ──────────────────────────────────────────────────────────

def apply(markers: list, plan: dict, choice: Optional[dict] = None, board: Optional[Board] = None
          ) -> Tuple[list, List[str]]:
    """Move the units of a displacement plan in a copy of the markers: {"land": dest,
    "naval": dest} from `choice`, or the plan's `auto`. Returns (markers, journal
    lines). A part with no destination is left where it is, and said so (P3)."""
    b = board or real()
    out = copy.deepcopy(markers)
    lines = []
    choice = choice or {}
    for part in ("land", "naval"):
        p = plan.get(part)
        if not p:
            continue
        dest = choice.get(part) or p.get("auto")
        if dest and p.get("to") and dest not in p["to"]:
            raise ValueError(f"{dest} is not among the displacement choices {p['to']}")
        if not dest:
            lines.append(f"{_name(b, plan.get('power'))} {part} units in {_sname(b, plan.get('space'))}: "
                         f"no destination{' chosen' if p.get('to') else ' (none with a LoC)'}, left for the moderator")
            continue
        for i in p["units"]:
            out[i]["space"] = dest
        lines.append(f"{_name(b, plan.get('power'))} {part} units displaced from {_sname(b, plan.get('space'))} "
                     f"to {_sname(b, dest)} (5.7)")
    return out, lines

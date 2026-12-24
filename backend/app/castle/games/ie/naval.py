"""IE: naval battles (19.0), apart from the database (Phase 2, PR 7c-2;
docs/CASTLE_FASE2_DISENO.md section 15). The rulebook 5.2, 19.1 to 19.9 and its
Naval Battle Example.

A naval battle comes from a naval movement into a naval box (or port) holding
enemy naval units, or into a box next to enemy ports that intercept. The map is
moved freely by the players, so the active player starts it: where, against
whom, and from which box the attackers came. Then:
  - interception (19.1): each enemy player may intercept from its adjacent
    ports; one die per port, 5 or more with the modifiers of 19.1.1; into a
    naval box only;
  - avoiding battle (19.2): each defending player may try, to a friendly port or
    a naval box free of enemies, not the one the attackers came from; 5 or more
    with the modifiers; failing costs -1 in the battle;
  - mines (19.4): in a port that is a key, the defender rolls as many dice as the
    game turn, each 4+ a hit on the attacker; after two the attacker may retreat;
  - the battle (19.5): firepower (a squadron 2, reduced 1; a dreadnought 3,
    reduced 2; any enemy dreadnought halves a side's squadrons, the total rounded
    up; a defending fort its level), stability, ports adjacent to the area
    (none: -2; two more than the enemy: +1), only reduced units -1, failed to
    avoid -1, and what each side adds; the CRT of the land battles; a decisive
    result doubles the loser's losses (with Hydraulic Recoil, its asterisks);
  - losses (19.6): the majority on dreadnoughts while any can take them;
    non-player units eliminated last; land units at sea lost with their ships
    (19.61);
  - retreat (19.7): the loser; attackers to the box they came from, defenders to
    an adjacent friendly port or a box free of enemies, not that one; none:
    eliminated. A defender losing in a port loses its fort, and victorious
    attackers in a port go back to their box (19.9).
"""
import math
from typing import Dict, List, Optional, Set, Tuple

from ...hand_sizes import IE_PLAYERS, _ie_control_of
from . import battle as LB

OCEAN_EXCEPT = ("west_med", "east_med", "baltic", "black_sea")      # 19.2: not "ocean boxes"
PORT_STACK = 4


def is_box(board: dict, sid: str) -> bool:
    return any(z["id"] == sid for z in board["seas"])


def box_ports(board: dict, box: str) -> List[str]:
    return [s["id"] for s in board["spaces"] if box in (s.get("ports") or [])]


def box_neighbours(board: dict, box: str) -> List[str]:
    out = set()
    for e in board.get("sea_edges_raw", []):
        if e["a"] == box:
            out.add(e["b"])
        elif e["b"] == box:
            out.add(e["a"])
    return sorted(out)


def units(board: dict, markers: list, space: str, side: Set[str]) -> List[dict]:
    """A side's ships in a space, and its land units at sea there (keyed like the land battle's)."""
    out = []
    seen: Dict[str, int] = {}
    sea = is_box(board, space)
    for i, m in enumerate(markers):
        if m.get("space") != space:
            continue
        pc = board["pieces"].get(m.get("type")) or {}
        g = pc.get("group")
        if g not in ("naval", "army", "ec", "ef") or (g != "naval" and not sea):
            continue
        if pc.get("power") not in side:
            continue
        k = seen.get(m["type"], 0)
        seen[m["type"]] = k + 1
        out.append({"key": f"{space}|{m['type']}|{k}", "i": i, "type": m["type"], "space": space,
                    "group": g, "dn": m["type"].endswith("_dn") or m["type"].endswith("_dn_nar"),
                    "face": int(m.get("face") or 0), "power": pc.get("power"), "minor": bool(pc.get("minor"))})
    return out


def ships(us: List[dict]) -> List[dict]:
    return [u for u in us if u["group"] == "naval"]


def dreadnoughts(board: dict, markers: list) -> Dict[str, int]:
    """How many dreadnoughts each power has on the map."""
    out: Dict[str, int] = {}
    for m in markers:
        t = m.get("type") or ""
        if t.endswith(("_dn", "_dn_nar")) and (m.get("space") in board["by_id"] or is_box(board, m.get("space"))):
            p = (board["pieces"].get(t) or {}).get("power")
            out[p] = out.get(p, 0) + 1
    return out


def firepower(own: List[dict], enemy: List[dict]) -> int:
    """5.2: squadron 2 (1 reduced), dreadnought 3 (2 reduced); an enemy dreadnought
    halves the total of the squadrons, rounded up."""
    sq = sum(1 if u["face"] else 2 for u in ships(own) if not u["dn"])
    dn = sum(2 if u["face"] else 3 for u in ships(own) if u["dn"])
    if any(u["dn"] for u in ships(enemy)):
        sq = math.ceil(sq / 2)
    return sq + dn


def holder(board: dict, markers: list, sid: str) -> Optional[str]:
    """Who holds a port: its occupier, else its controller (4.9.4)."""
    pcs = board["pieces"]
    occ = next((pcs[m["type"]].get("power") for m in markers if m.get("space") == sid
                and (pcs.get(m.get("type")) or {}).get("group") == "occupied"), None)
    return occ or _ie_control_of(markers, sid)


def ports_of(board: dict, markers: list, box: str, side: Set[str]) -> int:
    """The ports on a naval box a side controls or occupies (its allies' count: 19.0 example)."""
    return sum(1 for p in box_ports(board, box) if holder(board, markers, p) in side)


def area_box(board: dict, space: str, came_from: Optional[str]) -> Optional[str]:
    """19.5 **: a battle in a port counts its area as an adjacent naval box (the attacker's)."""
    if is_box(board, space):
        return space
    zs = (board["by_id"].get(space) or {}).get("ports") or []
    return came_from if came_from in zs else (zs[0] if zs else None)


def modifiers(board: dict, markers: list, space: str, came_from: Optional[str], au: List[dict], du: List[dict],
              att: Set[str], dfn: Set[str], failed_avoid: bool) -> Dict[str, list]:
    out = {"att": [("Firepower", firepower(au, du))], "def": [("Firepower", firepower(du, au))]}
    if not is_box(board, space):
        lvl = LB.fort_level(markers, space)
        if lvl:
            out["def"].append((f"Fort (level {lvl})", lvl))
    for side, us in (("att", au), ("def", du)):
        worst, why = 0, None
        for u in ships(us):
            if u["power"] not in IE_PLAYERS:
                continue
            st = LB._track(markers, f"{u['power']}_stability")
            if st is None:
                continue
            v = (LB.OT_BM if u["power"] == "ottoman" else LB.BM).get(st, 0)
            if v < worst:
                worst, why = v, f"{u['power']} stability {st}"
        if worst:
            out[side].append((f"Low stability ({why})", worst))
    box = area_box(board, space, came_from)
    if box:
        pa, pd = ports_of(board, markers, box, att), ports_of(board, markers, box, dfn)
        for side, mine, theirs in (("att", pa, pd), ("def", pd, pa)):
            if mine == 0:
                out[side].append(("No friendly port on the area", -2))
            elif mine - theirs >= 2:
                out[side].append(("Two more ports than the enemy on the area", 1))
    for side, us in (("att", au), ("def", du)):
        s = ships(us)
        if s and all(u["face"] for u in s):
            out[side].append(("Only reduced units", -1))
    if failed_avoid:
        out["def"].append(("Failed to avoid battle", -1))
    return out


# ── interception (19.1) and avoiding battle (19.2) ───────────────────────────

def owner(markers: list, power: Optional[str]) -> Optional[str]:
    """The player who answers for a power: itself, or the player it is allied to (12.8)."""
    from ... import ie_tracks as _iet
    if power in IE_PLAYERS:
        return power
    return next((p for p in IE_PLAYERS if power and power in _iet.allied_minors(markers, p)), None)


def intercept_ports(board: dict, markers: list, box: str, enemy: Set[str]) -> Dict[str, List[str]]:
    """{player: [ports]} the enemy may intercept from: its ships in ports on the box."""
    out: Dict[str, List[str]] = {}
    for p in box_ports(board, box):
        here = units(board, markers, p, enemy)
        if not ships(here):
            continue
        for u in ships(here):
            who = owner(markers, u["power"])
            if who:
                out.setdefault(who, [])
                if p not in out[who]:
                    out[who].append(p)
    return out


def intercept_drm(board: dict, markers: list, box: str, port: str, enemy: Set[str], att: Set[str], uk: bool) -> List[tuple]:
    d = []
    if ports_of(board, markers, box, enemy) >= 3:
        d.append(("three or more friendly ports on the box", 1))
    if ports_of(board, markers, box, att) == 0:
        d.append(("the moving units have no friendly port on the box", 1))
    if ships(units(board, markers, box, enemy)):
        d.append(("friendly naval units already in the box", 1))
    if uk and box == "north_atlantic":
        d.append(("UK into the North Atlantic", 1))
    return d


def avoid_destinations(board: dict, markers: list, space: str, came_from: Optional[str], side: Set[str],
                       enemy: Set[str]) -> List[str]:
    """19.2: a friendly port or a naval box with no enemy units, not where the attackers came from."""
    if is_box(board, space):
        cand = [p for p in box_ports(board, space) if holder(board, markers, p) in side] + box_neighbours(board, space)
    else:
        cand = list((board["by_id"].get(space) or {}).get("ports") or [])
    return [c for c in cand if c != came_from and not ships(units(board, markers, c, enemy))
            and not (not is_box(board, c) and units(board, markers, c, enemy))]


def avoid_drm(board: dict, markers: list, space: str, came_from: Optional[str], side: Set[str], enemy: Set[str]) -> List[tuple]:
    d = []
    box = area_box(board, space, came_from)
    if is_box(board, space) and space not in OCEAN_EXCEPT:
        d.append(("in an ocean box", 1))
    if box:
        pe, ps = ports_of(board, markers, box, enemy), ports_of(board, markers, box, side)
        if pe == 0:
            d.append(("the attacker has no friendly port on the box", 1))
        if pe - ps >= 2:
            d.append(("the attacker has two more ports", -1))
    return d


# ── losses (19.6, 19.61) ─────────────────────────────────────────────────────

def apply_losses(markers: list, us: List[dict], plan: Dict[str, int], n: int, forced: bool = False) -> Tuple[list, dict]:
    """A side's step losses in a naval battle: ships only; the majority on
    dreadnoughts while any can take them; non-player ships eliminated only when
    the player ships are reduced; land units at sea go when no ship is left.
    forced: the server's own plan where no plan meets both 19.6 rules (a reduced minor
    dreadnought beside full player squadrons): the majority is waived, never the loss (P3;
    the table's question, docs/CASTLE_IE_PREGUNTAS_MESA.md)."""
    import copy as _c
    ms = _c.deepcopy(markers)
    by = {u["key"]: dict(u, face0=u["face"]) for u in ships(us)}
    if any(k not in by for k in plan):
        raise ValueError("Only the side's ships take the losses of a naval battle")
    seq = sorted([k for k, v in plan.items() for _ in range(int(v or 0))],
                 key=lambda k: (1 if by[k]["minor"] else 0, by[k]["face"]))
    gone: Set[int] = set()
    rep = {"reduced": [], "eliminated": [], "also": []}
    left = lambda u: 0 if u["i"] in gone else (1 if u["face"] else 2)
    taken = dn_taken = 0
    for k in seq:
        if taken >= n:
            break
        u = by[k]
        if not left(u):
            raise ValueError(f"{u['type']}: no step left")
        if u["face"] and u["minor"] and any(not x["minor"] and x["i"] not in gone and not x["face"] for x in by.values()):
            raise ValueError("a non-player ship is eliminated only when the player ships are reduced (19.6)")
        if u["face"]:
            gone.add(u["i"])
            rep["eliminated"].append(k)
        else:
            ms[u["i"]]["face"] = 1
            u["face"] = 1
            rep["reduced"].append(k)
        taken += 1
        dn_taken += 1 if u["dn"] else 0
    avail = sum(left(u) for u in by.values())
    if taken < n and avail:
        raise ValueError(f"{n} loss{'es' if n != 1 else ''} to take: {taken} chosen, and ships can still take more")
    dn_start = sum(1 if x["face0"] else 2 for x in by.values() if x["dn"])
    need = min(taken // 2 + 1, dn_start) if dn_start and taken else 0
    if dn_taken < need and not forced:
        raise ValueError(f"the majority of the losses must be taken by dreadnoughts while any can: {need} of {taken} (19.6)")
    if not any(x["i"] not in gone for x in by.values()):
        land = [u for u in us if u["group"] != "naval"]
        gone |= {u["i"] for u in land}
        rep["also"] += [u["key"] for u in land]
    rep["taken"], rep["short"] = taken, n - taken
    if forced and dn_taken < need:
        rep["dn_majority_waived"] = True
    return [m for i, m in enumerate(ms) if i not in gone], rep


def auto_plan(us: List[dict], n: int) -> Dict[str, int]:
    """A legal plan: dreadnoughts first for the majority, then the rest, players before
    non-players, full before reduced. The first plan in that order that apply_losses accepts
    (P11, 23 Dec 2026: taking the steps one by one, a minor dreadnought before a full player
    squadron broke 19.6, and the server's own plan was refused); fewer losses only when no
    plan of n is legal."""
    import itertools
    s = sorted(ships(us), key=lambda u: (0 if u["dn"] else 1, 1 if u["minor"] else 0, u["face"]))
    cap = [1 if u["face"] else 2 for u in s]
    probe = [{} for _ in range(max((u["i"] for u in s), default=-1) + 1)]
    for forced in (False, True):
        for t in range(min(n, sum(cap)), 0, -1):
            for combo in itertools.combinations_with_replacement(range(len(s)), t):
                if any(combo.count(i) > cap[i] for i in set(combo)):
                    continue
                plan: Dict[str, int] = {}
                for i in combo:
                    plan[s[i]["key"]] = plan.get(s[i]["key"], 0) + 1
                try:
                    apply_losses(probe, us, plan, n, forced=forced)
                except ValueError:
                    continue
                return plan
    return {}


# ── retreat (19.7) ───────────────────────────────────────────────────────────

def retreat_destinations(board: dict, markers: list, space: str, came_from: Optional[str], side: Set[str],
                         enemy: Set[str], attacker: bool) -> List[str]:
    if attacker:
        ok = came_from and not ships(units(board, markers, came_from, enemy))
        return [came_from] if ok else []
    return avoid_destinations(board, markers, space, came_from, side, enemy)


def move_all(markers: list, us: List[dict], to: Optional[str]) -> list:
    """The side's units there go to `to`, or are eliminated (None)."""
    import copy as _c
    ms = _c.deepcopy(markers)
    idx = {u["i"] for u in us}
    if to is None:
        return [m for i, m in enumerate(ms) if i not in idx]
    for i in idx:
        ms[i]["space"] = to
    return ms


def mines(turn: int, die) -> List[int]:
    return [die() for _ in range(max(0, int(turn)))]

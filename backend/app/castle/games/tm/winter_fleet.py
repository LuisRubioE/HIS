"""TM Winter 18.7: Naos and naval units return, on the server.

Naos on the Exploration Map (an Ocean Zone), each by its player's choice:
  * to one of the player's settlements, if it is the closest to the Nao's Ocean
    Zone and no Navigation arrow (a Hazardous Passage, 2.5) lies between
    the two zones; a settlement holds at most one Nao; no check;
  * to the Built Naos box, with a Navigation Check at +2: with a resource on board
    (its loot, 16.5) the resource goes to the Warehouse and the Nao to the Turn
    Track; with none, the Nao to the Built Naos box;
  * stay, with a Navigation Check (+1 when at least two Naos of the same player
    try to stay in that zone); none for Columbus's and Vasco da Gama's Naos on the
    turn Overseas Voyages was played.
  A Nao already in a settlement may return to the Built Naos box the same way ("You can
  voluntarily return a Nao with or without a resource directly to the Built Naos Box");
  otherwise it keeps there.
  The player with the Experienced Pilot (TM-075) makes none of these checks.
  Every check also takes the crew and Maritime Technology, as in 16.6. Columbus's
  and Vasco da Gama's Naos, sunk, leave the game (16.7).

Naval units on the main map go to the nearest port controlled by their major
power, counted in moves between Sea Zones and ports (the straits of Gibraltar and
Messina and Seville's river as for any naval move, naval.adjacent); a squadron of
a controlled minor may go instead to the nearest home port of that minor held by
it or by its ally. Equidistant ports are the player's choice, a stack may split.
No interception, no combat, no attrition. With no valid port the unit is
eliminated. Naval leaders in a Sea Zone, or in a port these units leave empty (16.1),
go with one of the units that started there.

An escort squadron in an Ocean Zone stays, or tries to go home: Navigation Check
at +3; arrives in a controlled home port of its power, damaged stays, sunk is
destroyed.

CASTLE's readings, where the rules are silent:
  * "closest settlement": the player's settlements reachable without crossing a
    Navigation arrow, at the fewest zone crossings; only those, and only if free;
  * a Nao going to the Built Naos box that rolls "damaged" arrives damaged (one
    already damaged sinks, as in 16.6); a sunk Nao's loot is lost;
  * the Spanish player's squadrons count Castilian, Aragonese and Spanish ports as
    their major power's; the Nasrid and North African ones only their own nation's;
    Ottoman squadrons any port of the Muslim player's two nations;
  * a naval leader alone in a Sea Zone (no unit of its player there) goes to a home
    port of its power as from the Turn Track (winter.naval_leader_home);
  * squadrons of a minor with no ally stay where they are.
"""
from collections import deque
from typing import Dict, List, Optional, Tuple

from ... import deck_engine as de
from . import engagement as E
from . import exploration as XP
from . import founding as F
from . import movecheck as C
from . import moves as mv
from . import naval as N
from . import ocean_piracy as OP

MAJOR_POWERS = {"castile", "aragon", "spain", "portugal", "beltranejos", "france", "catalonia", "north_africa", "nasrid"}
OWN_NATION = {"nasrid", "north_africa"}
MUSLIM_ANY = {"ottoman"}
EXPLORERS = ("columbus", "vasco_da_gama")


class Refused(Exception):
    pass


def _d():
    return de._tm_board_def()


def _is_ns(m) -> bool:
    return m.get("kind") == "unit" and (_d()["catalog"].get(m.get("ctype")) or {}).get("unit") == "ns"


def _player(gv, power: Optional[str]) -> Optional[str]:
    return E.power_player(gv, power)


def _major_set(gv, power: str) -> set:
    """The powers whose ports count as the unit's major power's: its own alone ("the nearest
    port controlled by their major power", 18.7), not its player's other power (the French and
    the Catalans, the Portuguese and the Beltranejos); Spain's crowns have one navy, and an
    allied minor's ships any port of its ally's."""
    from . import borgia as BG
    if power == "nasrid" and (gv or {}).get("nasrids_surrender"):
        return set(OWN_NATION)                          # 22.1: North African from then on
    if power in OWN_NATION:
        return {power}
    if power in MUSLIM_ANY:
        return set(OWN_NATION)
    if power == "papacy" and BG.active(gv):
        return {"papacy"}
    if power in MAJOR_POWERS and power not in de._TM_SPANISH:
        return {power}
    pl = _player(gv, power)
    return {q for q in MAJOR_POWERS if E.player_of(q) == pl} if pl else set()


def _ports(gv, turn) -> Dict[str, dict]:
    b = E.board(gv, turn)
    return {s: sp for s, sp in _d()["spaces"].items() if sp.get("ports") and b.in_play(s)}


def valid_ports(gv, turn, power: str) -> Tuple[set, set]:
    """(ports of the major power, home ports of the minor held by it or its ally)."""
    b = E.board(gv, turn)
    majors = _major_set(gv, power)
    ports = _ports(gv, turn)
    major = {s for s in ports if b.controller(s) in majors}
    minor = set()
    if power not in MAJOR_POWERS and power not in MUSLIM_ANY:
        minor = {s for s, sp in ports.items() if power in (sp.get("home"), sp.get("home2"))
                 and b.controller(s) in majors | {power}}
    return major, minor


def nearest(gv, turn, loc: str, power: str, targets: set) -> Tuple[Optional[int], List[str]]:
    """The ports among targets at the fewest naval moves from loc (no sailing through ports)."""
    if not targets:
        return None, []
    if loc in targets:
        return 0, [loc]
    seen, q, found, best = {loc: 0}, deque([loc]), [], None
    while q:
        x = q.popleft()
        dx = seen[x]
        if best is not None and dx >= best:
            break
        for y in N.adjacent(gv, turn, x, [power]):
            if y in seen:
                continue
            seen[y] = dx + 1
            if C.kind(y) == "space":
                if y in targets:
                    found.append(y)
                    best = dx + 1
                continue
            q.append(y)
    return best, sorted(set(found))


def _ocean_dist(frm: str) -> Dict[str, int]:
    """Ocean Zones reachable from frm without crossing an arrow (a Hazardous Passage, 2.5), with the crossings."""
    zones = [z["id"] for z in mv.raw().get("seas", []) if str(z.get("id", "")).startswith("ocean_")]
    seen, q = {frm: 0}, deque([frm])
    while q:
        x = q.popleft()
        for y in zones:
            if y not in seen and XP.border(x, y) and not XP.arrows(x, y):
                seen[y] = seen[x] + 1
                q.append(y)
    return seen


def settlement_options(gv, nid: str, player: str) -> List[str]:
    m = OP.nao_marker(gv, nid)
    if not m:
        return []
    dist = _ocean_dist(m.get("space"))
    own = [(dist[F.zone_of(c)], c) for c, col in F._colonies(gv).items()
           if isinstance(col, dict) and col.get("owner") == player and F.zone_of(c) in dist]
    if not own:
        return []
    best = min(d for d, _ in own)
    full = {x.get("space") for x in E._ms(gv) if x.get("kind") == "nao"}
    return sorted(c for d, c in own if d == best and c not in full)


def _naos(gv, player: str) -> List[dict]:
    """The player's Naos on the Exploration Map: in an Ocean Zone or in a settlement."""
    cols = F._colonies(gv)
    return sorted((m for m in E._ms(gv) if m.get("kind") == "nao" and (XP.is_ocean(m.get("space") or "") or m.get("space") in cols)
                   and XP.controller(gv, m.get("id")) == player), key=lambda m: m["id"])


def _escorts(gv, player: str) -> List[Tuple[str, dict]]:
    out, k = [], {}
    for m in sorted((m for m in E._ms(gv) if _is_ns(m) and XP.is_ocean(m.get("space") or "")
                     and _player(gv, E._power(m)) == player), key=lambda m: (m["space"], m["ctype"])):
        n = k[(m["space"], m["ctype"])] = k.get((m["space"], m["ctype"]), 0) + 1
        out.append((f"{m['space']}|{m['ctype']}|{n}", m))
    return out


def _home_ports(gv, turn, power: str) -> List[str]:
    b = E.board(gv, turn)
    ok = _major_set(gv, power) | ({power} if power not in MAJOR_POWERS else set())
    return sorted(s for s, sp in _ports(gv, turn).items() if (set(de._tm_homes(s, gv)) & ok) and b.controller(s) in ok
                  and C.river_open(gv, turn, s, [power]))                   # 2.4: Seville only with Jerez


def _fleets(gv, turn, player: str) -> List[dict]:
    """The player's naval stacks on the main map, by place and power, with their nearest ports."""
    stacks = {}
    for m in E._ms(gv):
        loc = m.get("space") or ""
        if not _is_ns(m) or C.kind(loc) is None:
            continue
        q = E._power(m)
        if _player(gv, q) != player:
            continue
        stacks.setdefault((loc, q), []).append(m)
    out = []
    for (loc, q), ms in sorted(stacks.items()):
        major, minor = valid_ports(gv, turn, q)
        d1, p1 = nearest(gv, turn, loc, q, major)
        d2, p2 = nearest(gv, turn, loc, q, minor)
        opts = sorted(set(p1) | set(p2))
        out.append({"ref": f"{loc}|{q}", "space": loc, "power": q, "n": len(ms), "options": opts,
                    "stay": loc in opts,
                    # 18.7: a minor's squadrons in a port of its ally "have the option to go to the nearest home port of that minor"
                    **({"may_go": p2} if loc in p1 and p2 and loc not in p2 else {}), "distance": d1 if d2 is None else d2 if d1 is None else min(d1, d2)})
    return out


def _leaders(gv, turn, player: str, fleets: List[dict]) -> List[dict]:
    seas = C._seas()
    lds = _d()["leaders"]
    out = []
    for m in E._ms(gv):
        lid, loc = m.get("id"), m.get("space")
        if m.get("kind") != "leader" or not (lds.get(lid) or {}).get("naval") or loc not in seas and (
                not any(f["space"] == loc and not f["stay"] for f in fleets) or any(f["space"] == loc and f["stay"] for f in fleets)):
            continue                                    # in a port: only if all his player's ships there leave it (16.1)
        if _player(gv, (lds.get(lid) or {}).get("power")) != player:
            continue
        with_units = sorted({p for f in fleets if f["space"] == loc for p in f["options"]})
        out.append({"id": lid, "space": loc, "options": with_units, "alone": not with_units})
    return out


def options(gv, turn: int, player: str, flags: Optional[dict] = None) -> dict:
    flags = flags or {}
    naos = []
    for m in _naos(gv, player):
        nid = m["id"]
        loot = (gv.get(OP.LOOT_KEY) or {}).get(nid)
        ashore = not XP.is_ocean(m["space"])
        naos.append({"id": nid, "name": mv.item_name({"kind": "nao", "id": nid}), "zone": m["space"], "ashore": ashore,
                     "zone_name": F.name(m["space"]) if ashore else mv.place_name(m["space"]), "damaged": bool(m.get("damaged")),
                     "crew": int(XP.nao(nid).get("crew") or 0), "loot": bool(loot),
                     "settlements": [] if ashore else [{"id": c, "name": F.name(c)} for c in settlement_options(gv, nid, player)],
                     "no_check": nid in EXPLORERS and bool(flags.get("overseas_turn"))})
    escorts = [{"ref": ref, "zone": m["space"], "zone_name": mv.place_name(m["space"]),
                "name": f"{(_d()['powers'].get(E._power(m)) or {}).get('name', E._power(m))} squadron",
                "home": [{"id": s, "name": mv.place_name(s)} for s in _home_ports(gv, turn, E._power(m))]}
               for ref, m in _escorts(gv, player)]
    fleets = _fleets(gv, turn, player)
    for f in fleets:
        f["space_name"] = mv.place_name(f["space"])
        f["power_name"] = (_d()["powers"].get(f["power"]) or {}).get("name", f["power"])
        f["option_names"] = {s: mv.place_name(s) for s in f["options"]}
    leaders = _leaders(gv, turn, player, fleets)
    for x in leaders:
        x["name"] = (_d()["leaders"].get(x["id"]) or {}).get("name", x["id"])
        x["option_names"] = {s: mv.place_name(s) for s in x["options"]}
    return {"player": player, "tech": bool(flags.get("tech")), "pilot": bool(flags.get("pilot")), "naos": naos, "escorts": escorts,
            "fleets": [f for f in fleets if not f["stay"]], "staying": [f for f in fleets if f["stay"]],
            "leaders": leaders}


def _nav(port, nid_or_name: str, crew: int, tech: bool, mods: int, damaged: bool) -> Tuple[List[int], str]:
    d = port.roll(2, f"TM 18.7 Navigation Check: {nid_or_name}")
    res = XP.navigation(d, crew, tech, mods)
    if res == "damaged" and damaged:
        res = "sunk"
    return d, res


def apply(port, player: str, plan: dict, flags: Optional[dict] = None) -> dict:
    """Carry out the player's 18.7 (plan: naos {id: built|stay|settlement:<id>}, escorts {ref:
    stay|home:<port>}, fleets {ref: {port: n}}, leaders {id: port}). Refused if incomplete."""
    import copy
    flags = flags or {}
    gv = copy.deepcopy(port.gv())
    turn = port.turn()
    tech = bool(flags.get("tech"))
    opt = options(gv, turn, player, flags)
    plan = plan or {}
    pn, pe, pf, pl = (plan.get("naos") or {}), (plan.get("escorts") or {}), (plan.get("fleets") or {}), (plan.get("leaders") or {})
    # validate everything first
    used = set()
    pn = dict({x["id"]: "keep" for x in opt["naos"] if x["ashore"]}, **pn)       # in its settlement, unless told otherwise
    for x in opt["naos"]:
        c = pn.get(x["id"])
        if x["ashore"]:
            if c not in ("keep", "built"):
                raise Refused(f"{x['name']} keeps in {x['zone_name']} or returns to the Built Naos box (18.7)")
            continue
        if c not in ("built", "stay") and not (isinstance(c, str) and c.startswith("settlement:")):
            raise Refused(f"Say where {x['name']} goes: a settlement, the Built Naos box, or stay")
        if c.startswith("settlement:"):
            s = c.split(":", 1)[1]
            if s not in [y["id"] for y in x["settlements"]]:
                raise Refused(f"{x['name']} may not go to {F.name(s)}: only to your closest free settlement with no Navigation arrow between (18.7)")
            if s in used:
                raise Refused(f"A settlement holds at most one Nao (18.7): {F.name(s)}")
            used.add(s)
    for x in opt["escorts"]:
        c = pe.get(x["ref"], "stay")
        if c != "stay" and not (c.startswith("home:") and c.split(":", 1)[1] in [h["id"] for h in x["home"]]):
            raise Refused(f"The escort in {x['zone_name']} stays, or tries a controlled home port")
    moves = {}
    for f in opt["fleets"]:
        if not f["options"]:
            moves[f["ref"]] = {}
            continue
        want = pf.get(f["ref"]) or {f["options"][0]: f["n"]}
        want = {k: int(v) for k, v in want.items() if int(v or 0) > 0}
        if set(want) - set(f["options"]) or sum(want.values()) != f["n"]:
            raise Refused(f"The {f['n']} {f['power_name']} squadron(s) in {f['space_name']} go to "
                          f"{' or '.join(f['option_names'].values())} (the nearest), all of them")
        moves[f["ref"]] = want
    for f in opt["staying"]:                          # they stay, unless told to go to their own home port
        want = {k: int(v) for k, v in (pf.get(f["ref"]) or {}).items() if int(v or 0) > 0}
        if set(want) - {f["space"], *f.get("may_go", [])} or want and sum(want.values()) != f["n"]:
            raise Refused(f"The {f['n']} {f['power_name']} squadron(s) in {f['space_name']} stay"
                          + (f", or go to {' or '.join(f['option_names'][p] for p in f['may_go'])}" if f.get("may_go") else "") + " (18.7)")
        if set(want) - {f["space"]}:
            moves[f["ref"]] = want
    lmoves = {}
    for x in opt["leaders"]:
        if x["alone"]:
            continue
        to = pl.get(x["id"])
        dests = {p for f in opt["fleets"] if f["space"] == x["space"] for p in moves.get(f["ref"], {})}
        to = to if to in dests else (sorted(dests)[0] if dests else None)
        lmoves[x["id"]] = to
    rep = {"player": player, "naos": [], "escorts": [], "fleets": [], "leaders": []}
    ms = E._ms(gv)
    loot = dict(gv.get(OP.LOOT_KEY) or {})
    cargo, home = [], []
    # Naos
    staying = {}
    for x in opt["naos"]:
        if pn[x["id"]] == "stay":
            staying[x["zone"]] = staying.get(x["zone"], 0) + 1
    for x in opt["naos"]:
        nid, c = x["id"], pn[x["id"]]
        m = next(y for y in ms if y.get("kind") == "nao" and y.get("id") == nid)
        row = {"nao": nid, "name": x["name"], "zone": x["zone_name"], "choice": c}
        if c.startswith("settlement:"):
            s = c.split(":", 1)[1]
            m["space"] = s
            row["to"] = F.name(s)
        elif c == "keep":
            continue
        elif c == "stay" and x["no_check"]:
            row["result"] = "stays (no check: Overseas Voyages this turn)"
        elif c == "stay" and opt["pilot"]:
            row["result"] = "stays (no check: Experienced Pilot)"
        else:
            mods = 2 if c == "built" else (1 if staying.get(x["zone"], 0) >= 2 else 0)
            if opt["pilot"]:                               # TM-075: "does not have to make any Navigation Checks"
                res = "ok"
            else:
                d, res = _nav(port, nid, x["crew"], tech, mods, x["damaged"])
                row.update(dice=d, mods=mods, result=res)
            cont = loot.get(nid)
            if res == "sunk":
                if nid in EXPLORERS:                       # 16.7: sunk, they leave the game
                    ms.remove(m)
                    row["removed"] = True
                else:
                    m["space"] = XP.TURN_TRACK
                    m.pop("damaged", None)
                    m.pop("boarded", None)
                if cont:
                    port.discard_loot(port.loot_ids(player, int(cont)))
                    loot.pop(nid, None)
                    row["lost_loot"] = True
            else:
                if res == "damaged":
                    m["damaged"] = True
                if c == "built":
                    # a damaged Nao brings one resource only (17.4): its owner says which (26 Dec 2026)
                    ids = port.loot_ids(player, int(cont)) if cont else []
                    n = len(ids)
                    if m.get("damaged") and n > OP.capacity(True):
                        n = OP.capacity(True)
                        cargo.append((x["name"], int(cont)))
                    elif n:
                        home.append(int(cont))
                    loot.pop(nid, None)
                    m["space"] = XP.TURN_TRACK if n else XP.BUILT
                    row["resources"] = n
        rep["naos"].append(row)
    # escorts
    esc = dict(_escorts(gv, player))
    for x in opt["escorts"]:
        c = pe.get(x["ref"], "stay")
        row = {"zone": x["zone_name"], "name": x["name"], "choice": c}
        if c.startswith("home:"):
            if opt["pilot"]:
                res = "ok"
            else:
                d, res = _nav(port, f"escort in {x['zone_name']}", 0, tech, 3, False)
                row.update(dice=d, result=res)
            m = esc[x["ref"]]
            if res == "sunk":
                ms.remove(m)
            elif res == "ok":
                m["space"] = c.split(":", 1)[1]
                row["to"] = mv.place_name(m["space"])
        rep["escorts"].append(row)
    # main-map squadrons
    for f in opt["fleets"] + [f for f in opt["staying"] if f["ref"] in moves]:
        stack = [m for m in ms if _is_ns(m) and m.get("space") == f["space"] and E._power(m) == f["power"]]
        want = moves[f["ref"]]
        if not want:
            for m in stack:
                ms.remove(m)
            rep["fleets"].append({"from": f["space_name"], "power": f["power_name"], "n": f["n"], "eliminated": True})
            continue
        it = iter(stack)
        for to, n in sorted(want.items()):
            for _ in range(n):
                next(it)["space"] = to
        rep["fleets"].append({"from": f["space_name"], "power": f["power_name"], "n": f["n"],
                              "to": {mv.place_name(k): v for k, v in sorted(want.items())}})
    # naval leaders
    from .winter import naval_leader_home
    b = E.board(dict(gv, tm_markers=ms), turn)
    for x in opt["leaders"]:
        m = next(y for y in ms if y.get("kind") == "leader" and y.get("id") == x["id"])
        to = lmoves.get(x["id"]) if not x["alone"] else naval_leader_home(b, (_d()["leaders"].get(x["id"]) or {}).get("power"))
        if to:
            m["space"] = to
        rep["leaders"].append({"name": x["name"], "to": mv.place_name(to) if to else None})
    gv["tm_markers"] = ms
    gv[OP.LOOT_KEY] = loot
    if cargo:
        from . import events as EV
        EV.ask_cargo(gv, [{"player": player, "nao": name, "ids": port.loot_to_hand(player, c)} for name, c in cargo])
    port.save_gv(gv)
    # after the save: a resource revealed may write VP, units or a +1 Card marker of its own (18.8)
    for c in home:
        port.loot_home(player, c, now=False)
    return rep

"""Imperial Elegy, phase IE-4: peacetime movement and pacification as real server
actions that move the counters and spend the impulse's CP (docs/CASTLE_IE_REGLAS_DISENO.md,
section 7, IE-4; catalogue D-1 to D-7, D-10, D-12, D-16, F-6), each with one journal
line (ie_move, ie_pacify).

  redeploy    12.15 (D-2): 1 CP; land units (armies, ECs, EFs) from one space to another
              any distance by land, through spaces the power controls or uncontrolled
              spaces with its influence (4.9.1, D-1), never through an allied minor's in
              peacetime; entering a space with rebels stops the move (21.1, D-16), which
              may end there. ECs, elite colonial EFs and the Zouaves may also go by sea,
              to join a friendly army (12.15).
  naval_move  12.3 (D-3): 1 CP gives each of the power's naval units, and one land unit,
              1 NMP. Leaving a port costs 1 NMP, which carries on any distance in European
              waters when the port's box is one of them (Example 1 of 12.3); from a box, any
              distance in European waters 1; entering or leaving a non-European box 1 a box
              crossed; entering a port from a box 0. One stack at a time, as often as the CP allow.
              The restricted entries (D-4 to D-7): the South Atlantic and the Indian Ocean
              are reached from the main map only through their boxes on the board (the
              South Atlantic from the North Atlantic or the Western Mediterranean; the
              Indian Ocean from the Eastern Mediterranean through Suez, once built, or from
              Egypt's port); the Dardanelles with the permission of Istanbul's controller;
              the Suez Canal and, while Denmark is at war, the Danish straits unless their
              holder denies them (games/ie/passage.py).
  pacify      12.11 (F-6): 1 CP, a land unit of the power in the space: 2d6 + the
              pacification marker (+1 with a naval unit of the power in a box the space is a
              port on, +1 with its elite colonial EF or the Zouaves there) >= 10 (11 the
              Boers, 12 the Graveyard of Empires, 12.11.2) gives control; a failure adds 1
              to the marker. Once a space an impulse. A verifiable roll ("IE 12.11 ...").
              The marker: placed at 0 (2 in a naval base) when land units enter an
              uncontrolled space, and removed when the last of them leaves.

"One action, many stacks": a redeploy moves "all land units" and a naval move gives every
naval unit its NMP, so the next stack moved straight after, in the same impulse, belongs to
the same action and costs nothing more, unless a unit already moved in it (it has spent its
move: a new action, 1 CP) or, at sea, the action's one land unit is taken. Kept in
ie_seq.impulse.once.move; any other action in between closes it (the ledger's last line).

Legality from IE-3 (control.py, relations.py, loc.py); stacking, ports and the counters from
IE-2a's build.py. Every rule is soft, in the rule group "move" (off / warn / enforce,
sequence.judge; "warn" by default); the CP are the "cp" group's. Hard: what cannot
physically be: no such unit there, a place that is not on the board, the Suez Canal not
built, no impulse of yours open. The moderator is never refused a soft rule and keeps the
free board.

Readings (marked READING in the code, listed in the design document):
  - from a non-European box, entering European waters and going on through them are two costs;
  - a port entered ends the move: leaving it is another NMP (12.3);
  - a rebel space may be entered when it is the power's own or uncontrolled (12.15), never
    another power's;
  - entering an uncontrolled space places the pacification marker even with rebels there;
  - pacifying needs the power's influence in an uncontrolled space; another player's
    influence there is IE-R11 (open: a warning); on success the power's influence turns to
    its control side (a new one if it had none), another's comes off.
Continental Focus and Continental Power (2 CP a pacification) are national.pacify_cost's; what
Divide and Conquer, Quagmire and Indian Ocean Arms Trade do is their events' (events_cards.py).
After a war these same actions are the free moves of 17.0 (war_settle.free_turn).
"""
import copy
import heapq
from collections import Counter, deque
from typing import Callable, Dict, List, Optional, Tuple

from sqlalchemy.orm.attributes import flag_modified

from . import build as BUILD
from . import card_rules as CR
from . import passage as PASS
from . import sequence as SEQ
from . import sequence_db as DB
from . import war_settle as SETTLE
from .control import PLAYERS
from .relations import FRIEND, SELF, relations

GROUP = "move"
KINDS = ("redeploy", "naval_move", "pacify")
LEDGER = {"redeploy": "redeploy", "naval_move": "naval_move", "pacify": "pacification"}
LABEL = {"redeploy": "Redeploy (12.15)", "naval_move": "Naval move (12.3)", "pacify": "Pacification (12.11)"}
LAND = ("army", "ec", "ef")
NMP = 1                                  # 12.3: a naval move gives each unit 1 NMP
LAND_PER_NAVAL_MOVE = 1                  # 12.3: "plus 1 land unit"
PAC_TARGET = 10                          # 12.11
PAC_TOP = 6                              # the marker's highest side
CHIT = "boers"                           # face 0 the Boers (11), face 1 the Graveyard of Empires (12)
CHIT_TARGET = {0: 11, 1: 12}


def _soft(rule: str, msg: str, group: str = GROUP, reading: bool = False) -> dict:
    return SEQ.problem(rule, group, msg, reading=reading)


def _hard(rule: str, msg: str) -> dict:
    return SEQ.problem(rule, GROUP, msg, hard=True)


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def map_on(gv: dict) -> bool:
    return bool(gv.get("ie_board") and isinstance(gv.get("ie_markers"), list))


def declared(gv: dict, ledger_kind: str) -> bool:
    """The ledger lines that are actions of their own where the map is in use: the impulse
    menu no longer offers to declare them (a declared one is still accepted as before, so
    the recorded games replay unchanged)."""
    return ledger_kind in LEDGER.values() and map_on(gv) and SEQ.auto(gv, "move")


# ── the map as these rules read it, once per request ─────────────────────────

class World:
    def __init__(self, gv: dict, power: str, turn: int, bd):
        self.gv, self.p, self.turn, self.bd = gv, power, turn, bd
        self.markers = [m for m in gv.get("ie_markers") or [] if isinstance(m, dict)]
        self.rel = relations(gv, self.markers)
        self.ctl = self.rel.ctl
        self.b = self.ctl.board
        self.peace = self.rel.at_peace(power)
        self._enter: Dict[str, Optional[str]] = {}
        self._reach: Dict[tuple, tuple] = {}
        self._sea: Dict[tuple, dict] = {}
        self._loc = None
        self.box_ports: Dict[str, List[str]] = {}
        for sid in self.b.spaces:
            for z in self.b.ports(sid, self.ctl.suez_built):
                self.box_ports.setdefault(z, []).append(sid)
        self.sea_adj: Dict[str, List[str]] = {}
        for a, b in self.b.sea_edges:
            self.sea_adj.setdefault(a, []).append(b)
            self.sea_adj.setdefault(b, []).append(a)

    # names and pieces
    def pc(self, t: str) -> dict:
        return self.b.pieces.get(t) or {}

    def group(self, t: str) -> str:
        return self.pc(t).get("group", "marker")

    def name(self, sid: Optional[str]) -> str:
        if sid in self.b.spaces:
            return self.b.spaces[sid].get("name") or sid
        if sid in self.b.seas:
            return (self.b.seas[sid].get("name") or sid) + " Box"
        return sid or "?"

    def who(self, p: Optional[str]) -> str:
        if p in PLAYERS:
            return SEQ.label(p)
        return ((self.b.raw.get("powers") or {}).get(p or "") or {}).get("name") or p or "nobody"

    def unit_name(self, t: str) -> str:
        return self.pc(t).get("name") or t

    def is_place(self, x) -> bool:
        return isinstance(x, str) and (x in self.b.spaces or x in self.b.seas)

    def mine(self, i: int) -> bool:
        return self.ctl.unit_power(self.markers[i]) == self.p

    def units_at(self, where: str, groups=LAND + ("naval",), mine: bool = True) -> List[int]:
        return [i for i, m in enumerate(self.markers) if m.get("space") == where and self.group(m.get("type")) in groups
                and (not mine or self.mine(i))]

    def pac_marker(self, sid: str) -> Optional[dict]:
        return next((m for m in self.markers if m.get("space") == sid and self.group(m.get("type")) == "pacification"),
                    None)

    def loc(self):
        if self._loc is None:
            from .loc import Loc
            self._loc = Loc(self.rel, self.p, "army")
        return self._loc

    # ── D-1 (4.9.1): where the power's units may enter ───────────────────────
    def enter_problem(self, sid: str) -> Optional[str]:
        if sid in self._enter:
            return self._enter[sid]
        ctl, p, nm = self.ctl, self.p, self.name(sid)
        own = ctl.owner(sid)
        why = None
        if CR.boxers(self.gv, self.markers, sid):
            why = None                          # IE-094: "all player units can enter spaces containing Boxer armies"
        elif (self.b.spaces[sid] or {}).get("outOfPlay"):
            why = f"{nm} is out of play (3.4.5)"
        elif own == p:
            why = None
        elif own is None and ctl.influence(sid) == p:
            why = None
        elif not self.peace and self.rel.friendly_space(p, sid):
            why = None                          # IE-5 will give the wartime moves their own rules
        elif own is None and ctl.in_rebellion(sid):
            why = None                          # READING: rebel spaces may be entered (12.15)
        elif own is not None and self.rel.allies.get(own) == p:
            why = (f"{nm} is {self.who(own)}'s, your ally: at peace your units never enter an allied space "
                   "(4.9.1, 12.15)")
        elif own is not None:
            whose = "an independent minor's" if own not in PLAYERS else f"{self.who(own)}'s"
            why = (f"{nm} is {whose}: at peace your units enter only spaces you control, or uncontrolled "
                   "spaces with your influence (4.9.1)")
        elif ctl.influence(sid):
            why = (f"{nm} has {self.who(ctl.influence(sid))}'s influence, not yours: at peace your units enter only "
                   "spaces you control, or uncontrolled spaces with your influence (4.9.1)")
        else:
            why = (f"{nm} is uncontrolled and has no influence of yours: at peace your units enter only spaces you "
                   "control, or uncontrolled spaces with your influence (4.9.1)")
        self._enter[sid] = why
        return why

    # ── 12.15: where a redeploy reaches ─────────────────────────────────────
    def _gate(self, a: str, b: str) -> Optional[dict]:
        return PASS.problem(self.gv, self.rel, self.turn, self.p, a, b)

    def land_reach(self, frm: str, sea: bool = False) -> Tuple[Dict[str, str], Dict[str, str]]:
        """({destination: "land" | "sea"}, {space refused on the way: why}). By land through
        the spaces the power may enter, stopping at a space with rebels (D-16); with sea, the
        ECs' and elite colonial EFs' special redeploy through the naval boxes, open passages
        only."""
        key = (frm, sea)
        if key in self._reach:
            return self._reach[key]
        b = self.b
        dests: Dict[str, str] = {}
        refused: Dict[str, str] = {}
        for by_sea in ((False, True) if sea else (False,)):
            seen = {frm}
            q = deque([(frm, False)])
            while q:
                x, wet = q.popleft()
                if x in b.spaces:
                    nxt = sorted(b.land.get(x, ())) + (b.ports(x, self.ctl.suez_built) if by_sea else [])
                else:
                    nxt = self.sea_adj.get(x, []) + self.box_ports.get(x, [])
                for y in nxt:
                    if y in seen:
                        continue
                    if y in b.seas:
                        if x in b.seas and self._gate(x, y):
                            continue
                        seen.add(y)
                        q.append((y, True))
                        continue
                    seen.add(y)
                    why = self.enter_problem(y)
                    if why:
                        refused.setdefault(y, why)
                        continue
                    if y not in dests:
                        dests[y] = "sea" if wet else "land"
                    if not self.ctl.in_rebellion(y):
                        q.append((y, wet))
        dests.pop(frm, None)
        refused = {k: v for k, v in refused.items() if k not in dests and k != frm}
        self._reach[key] = (dests, refused)
        return dests, refused

    def by_land(self, frm: str) -> set:
        """Every space joined to frm by land, whoever holds it (what a redeploy could ever reach)."""
        key = ("land", frm)
        if key not in self._reach:
            seen, q = {frm}, deque([frm])
            while q:
                for y in self.b.land.get(q.popleft(), ()):
                    if y not in seen:
                        seen.add(y)
                        q.append(y)
            self._reach[key] = seen
        return self._reach[key]

    # ── 12.3: the NMP to each box and port ──────────────────────────────────
    def _steps(self, x: str, leg: bool):
        b = self.b
        if x in b.spaces:
            if x != self._from:
                return                                     # READING: a port entered ends the move
            for z in b.ports(x, self.ctl.suez_built):
                yield z, 1, bool((b.seas.get(z) or {}).get("european")), None   # leaving a port: 1, on through European waters
            return
        for s in self.box_ports.get(x, []):
            yield s, 0, False, None                        # entering a port: 0
        eu = bool((b.seas.get(x) or {}).get("european"))
        for y in self.sea_adj.get(x, []):
            if eu and (b.seas.get(y) or {}).get("european"):
                yield y, 0 if leg else 1, True, (x, y)     # European waters: 1 for any distance
            else:
                yield y, 1, False, (x, y)                  # into or out of a non-European box: 1

    def from_outside(self, frm: str) -> bool:
        """From a non-European box: whether European waters entered are gone through on the same NMP is a reading."""
        return frm in self.b.seas and not (self.b.seas[frm] or {}).get("european")

    def sea_costs(self, frm: str, strict: bool) -> Dict[str, Tuple[int, tuple]]:
        """{place: (NMP, passage problems on the way)}. strict: only through the passages
        open to the power; else through every passage, its problems noted."""
        key = (frm, strict)
        if key in self._sea:
            return self._sea[key]
        self._from = frm
        best: Dict[tuple, Tuple[int, tuple]] = {}
        heap = [(0, 0, frm, False, ())]
        n = 0
        while heap:
            cost, _np, x, leg, probs = heapq.heappop(heap)
            if (x, leg) in best:
                continue
            best[(x, leg)] = (cost, probs)
            for y, dc, nleg, edge in self._steps(x, leg):
                p2 = probs
                if edge is not None:
                    g = self._gate(*edge)
                    if g:
                        if strict:
                            continue
                        p2 = probs + (g,)
                n += 1
                heapq.heappush(heap, (cost + dc, len(p2) * 100000 + n, y, nleg, p2))
        out: Dict[str, Tuple[int, tuple]] = {}
        for (x, _leg), v in best.items():
            if x == frm:
                continue
            if x not in out or (v[0], len(v[1])) < (out[x][0], len(out[x][1])):
                out[x] = v
        self._sea[key] = out
        return out


def world(c) -> Optional[World]:
    """The map for c's power, worked out once per request (kept in the session)."""
    gv = c.gv
    ms = gv.get("ie_markers")
    if not map_on(gv):
        return None
    cache = c.db.info.get("ie_move_world")
    if cache and cache[0] is gv and cache[1] is ms and cache[2] == c.power:
        return cache[3]
    bd = BUILD.board_for(c)
    w = World(gv, c.power, c.game.current_turn or 1, bd)
    c.db.info["ie_move_world"] = (gv, ms, c.power, w)
    return w


def _forget(c) -> None:
    c.db.info.pop("ie_move_world", None)
    c.db.info.pop("ie_build_board", None)


# ── the action under way: one redeploy or naval move, many stacks ────────────

def _under_way(st: Optional[dict], power: str) -> Optional[dict]:
    f = SETTLE.free_turn(st, power)
    if f is not None:                    # 17.0: a free redeployment and naval movement after a war
        return f.get("move")
    o = SEQ.open_impulse(st)
    if not o or o.get("active") != power:
        return None
    um = (o.get("once") or {}).get("move")
    lines = ((o.get("cp") or {}).get("lines")) or []
    if not isinstance(um, dict) or um.get("line") != len(lines) - 1:
        return None
    return um


def _cost(st: Optional[dict], power: str, kind: str, frm: str, picks: List[str], land_n: int) -> int:
    """0 when this stack joins the redeploy or naval move just taken (none of its units has
    moved in it, and at sea the action's land unit is still free), else 1 CP: a new action."""
    if SETTLE.free_turn(st, power) is not None:
        return 0
    um = _under_way(st, power)
    if not um or um.get("kind") != kind:
        return 1
    if kind == "naval_move" and int(um.get("land") or 0) + land_n > LAND_PER_NAVAL_MOVE:
        return 1
    moved = Counter((t, s) for t, s in um.get("moved") or [])
    want = Counter(picks)
    return 1 if any(moved[(t, frm)] for t in want) else 0


# ── the problems of one action: (item, problems) ─────────────────────────────

def _picks(args: dict) -> Optional[List[str]]:
    p = args.get("picks")
    if isinstance(p, str):
        p = [p]
    if not isinstance(p, list) or not p or len(p) > 40 or not all(isinstance(t, str) for t in p):
        return None
    return p


def _resolve_units(w: World, frm: str, picks: List[str]) -> Tuple[Optional[List[int]], Optional[str]]:
    """The markers the picks name, in frm (indices of w.markers), or why not."""
    used: List[int] = []
    for t in picks:
        i = next((i for i in w.units_at(frm) if w.markers[i].get("type") == t and i not in used), None)
        if i is None:
            have = sum(1 for i in w.units_at(frm) if w.markers[i].get("type") == t)
            return None, (f"No {w.unit_name(t)} of {w.who(w.p)} in {w.name(frm)}" if not have else
                          f"{w.who(w.p)[:1].upper() + w.who(w.p)[1:]} has {have} {w.unit_name(t)} in {w.name(frm)}, "
                          f"not {picks.count(t)}")
        used.append(i)
    return used, None


def _common(c, w: World, st: Optional[dict], kind: str, cost: int) -> List[dict]:
    out = []
    from . import war_loose as LOOSE
    if LOOSE.belligerent_in_maneuver(c.gv, c.power):
        out.append(LOOSE.peacetime_problem(c.power))             # IE-5: H-19, the "war" group's rule
    elif (st or {}).get("war"):
        out.append(_soft("15.2", "A war is under way: its maneuver has only the wartime actions (15.2)", reading=True))
    if cost:
        out += SEQ.spend_problems(st, c.power, LEDGER[kind], cost)
    else:
        out += SEQ._ledger_problems(st, c.power)
    return out


def _arrival(w: World, frm: str, to: str, units: List[int]) -> List[dict]:
    """What the units find where they arrive, and what they leave behind (D-8, D-10, D-12,
    D-13, D-15)."""
    out: List[dict] = []
    groups = [w.group(w.markers[i].get("type")) for i in units]
    armies = groups.count("army")
    naval = groups.count("naval")
    if to in w.b.spaces:
        sp = w.b.spaces[to]
        nm = w.name(to)
        if armies and sp.get("type") == "navalbase":
            out.append(_soft("3.2.8", f"Armies never enter naval bases ({nm}, 3.2.8)"))
        if armies and w.bd is not None:
            out += [dict(p, group=GROUP, msg=p["msg"].replace("(5.5.1)", "(5.5.1; overstacking only while moving, "
                                                                          "5.5.3)"))
                    for p in BUILD.stacking_problems(w.bd, to, add=armies)]
        if naval and w.bd is not None:
            n = len(w.bd.naval_at(to))
            if n + naval > BUILD.PORT_STACK:
                out.append(_soft("5.5.4", f"{n + naval} naval units in the port of {nm}: a port holds "
                                          f"{BUILD.PORT_STACK} (5.5.4)"))
        if armies and not w.loc().has_loc(to) and not CR.boxers(w.gv, w.markers, to):
            out.append(_soft("5.6.3", f"An army in {nm} would trace no LoC (5.6): at peace it is displaced at once "
                                      "(5.6.3)", reading=True))
    if "ec" in groups:
        with_army = armies or any(w.group(w.markers[i].get("type")) == "army" for i in w.units_at(to))
        if not with_army:
            out.append(_soft("5.1.3", f"An Elite Corps ends its move with an army: none of yours in {w.name(to)} "
                                      "(5.1.3)"))
    left = [i for i in w.units_at(frm) if i not in units]
    if any(w.group(w.markers[i].get("type")) == "ec" for i in left) and \
            not any(w.group(w.markers[i].get("type")) == "army" for i in left):
        out.append(_soft("5.1.3", f"The Elite Corps left in {w.name(frm)} without an army is eliminated (5.1.3)", reading=True))
    return out


def _special(w: World, t: str) -> bool:
    g = w.group(t)
    return g == "ec" or (g == "ef" and (t.endswith("_colef") or t == "france_zouave"))


def move_problems(c, w: World, st: Optional[dict], kind: str, args: dict) -> Tuple[Optional[dict], List[dict]]:
    args = args or {}
    frm, to, picks = args.get("from"), args.get("to"), _picks(args)
    if not w.is_place(frm):
        return None, [_hard("12.1", "Move from a space or a naval box of the map")]
    if picks is None:
        return None, [_hard("12.1", "Choose the units that move")]
    units, why = _resolve_units(w, frm, picks)
    if units is None:
        return None, [_hard("12.1", why)]
    if not w.is_place(to):
        return None, [_hard("12.1", "Move to a space or a naval box of the map")]
    if to == frm:
        return None, [_hard("12.1", f"The units are in {w.name(frm)} already")]
    groups = [w.group(w.markers[i].get("type")) for i in units]
    land_n = sum(1 for g in groups if g in LAND)
    out: List[dict] = []
    if kind == "redeploy":
        if "naval" in groups:
            return None, [_hard("12.15", "A redeploy moves land units: naval units move by a naval move (12.3)")]
        if frm not in w.b.spaces or to not in w.b.spaces:
            return None, [_hard("12.15", "A redeploy goes by land, from a space to a space (12.15); by sea, a naval "
                                         "move carries one land unit (12.3)")]
        special = all(_special(w, w.markers[i].get("type")) for i in units)
        dests, refused = w.land_reach(frm, sea=special)
        if to in dests:
            if dests[to] == "sea":
                friends = [i for i in w.units_at(to, ("army",), mine=False)
                           if w.rel.relation(w.p, w.ctl.unit_power(w.markers[i]) or "") in (SELF, FRIEND)]
                if not friends:
                    out.append(_soft("12.15", f"ECs and elite colonial EFs redeploy by sea only to join a friendly "
                                              f"army: none in {w.name(to)} (12.15)"))
        elif to not in w.by_land(frm) and not special:
            return None, [_hard("12.15", f"No land route joins {w.name(frm)} to {w.name(to)}: a redeploy goes by land "
                                         "(12.15); by sea, a naval move carries one land unit (12.3)")]
        elif w.enter_problem(to):
            out.append(_soft("4.9.1", w.enter_problem(to)))
        else:
            out.append(_soft("12.15", f"No way by land from {w.name(frm)} to {w.name(to)} through spaces you control "
                                      "or uncontrolled spaces with your influence; a space with rebels stops the "
                                      "move (12.15, 21.1)"))
        verb = "redeployed"
    else:
        if "naval" not in groups and land_n > LAND_PER_NAVAL_MOVE:
            return None, [_hard("12.3", "A naval move moves naval units, with one land unit at most, escorted or not (12.3); "
                                        "land units go by land with a redeploy (12.15)")]
        if land_n > LAND_PER_NAVAL_MOVE:
            out.append(_soft("12.3", f"A naval move carries {LAND_PER_NAVAL_MOVE} land unit (12.3), not {land_n}"))
        costs = w.sea_costs(frm, strict=True)
        if to in costs and costs[to][0] <= NMP:
            pass
        else:
            loose = w.sea_costs(frm, strict=False)
            if to in loose and loose[to][0] <= NMP:
                for g in loose[to][1]:
                    out.append(_hard(PASS.PASSAGES[g["passage"]]["rule"], g["msg"]) if g["hard"] else
                               _soft(PASS.PASSAGES[g["passage"]]["rule"], g["msg"], reading=True))
            else:
                k = min([x[0] for x in (costs.get(to), loose.get(to)) if x] or [None]) \
                    if (costs.get(to) or loose.get(to)) else None
                if k is None:
                    return None, [_hard("12.3", f"Naval units go to a naval box or a port: {w.name(to)} is neither "
                                                f"reachable by sea from {w.name(frm)}")]
                out.append(_soft("12.3", f"{w.name(to)} is {k} NMP away; a naval move gives each unit {NMP} NMP "
                                         "(leaving a port 1, European waters 1 for any distance, into or out of a "
                                         "non-European box 1, into a port 0; 12.3)", reading=w.from_outside(frm)))
        if land_n and to in w.b.seas:
            free = SETTLE.free_turn(st, c.power)
            cp = 0 if free is not None else SEQ.cp_left(st) - _cost(st, c.power, kind, frm, picks, land_n) if SEQ.open_impulse(st) else 1
            if cp < 1:                       # v1.1: at peace it ends the impulse in a port its power controls
                out.append(_soft("12.3", f"A land unit at sea must end the impulse in a port you control (12.3): from {w.name(to)} "
                                         "another naval move, and its CP, would be needed"))
        if to == CR.THE_SOUTH:
            why = CR.south_problem(w.gv, w.markers, w.p, lambda m: w.group(m.get("type")), w.ctl.unit_power,
                                   [w.markers[i].get("type") for i in units])
            out += [_soft("IE-032", why)] if why else []
        elif to in w.b.spaces and w.enter_problem(to):
            out.append(_soft("4.9.1", w.enter_problem(to)))
        verb = "moved by sea"
    out += _arrival(w, frm, to, units)
    cost = _cost(st, c.power, kind, frm, picks, land_n if kind == "naval_move" else 0)
    free = SETTLE.free_turn(st, c.power)
    out += _common(c, w, st, kind, cost) if free is None else \
        SETTLE.free_problems(free, kind, picks, frm, land_n if kind == "naval_move" else 0, LAND_PER_NAVAL_MOVE)
    names = Counter(w.unit_name(w.markers[i].get("type")) for i in units)
    what = ", ".join(f"{n}{f' ×{k}' if k > 1 else ''}" for n, k in names.items())
    item = {"kind": kind, "from": frm, "to": to, "picks": picks, "units": units, "cost": cost, "land": land_n,
            "text": f"{verb} {what} from {w.name(frm)} to {w.name(to)}"
                    + (" (the free moves after the war, 17.0)" if free is not None else " (the same action)" if not cost else "")}
    return item, out


def at_sea_problems(c) -> List[dict]:
    """12.3 (v1.1), ending the impulse: a land unit that went to sea in it lands in a port of its power, while
    there is CP for another naval move (none left: 20.4 brings it to port in the End Phase)."""
    st = c.st()
    o = SEQ.open_impulse(st)
    if not (o and (o.get("cp") or {}).get("lines")) or SEQ.cp_left(st) < 1 or c.gv.get("great_war"):
        return []
    w = world(c)
    if w is None:
        return []
    went = {t for t, _s in ((o.get("once") or {}).get("move") or {}).get("moved") or []}
    sea = sorted({z for z in w.b.seas for i in w.units_at(z, LAND) if w.markers[i].get("type") in went})
    return [_soft("12.3", f"A land unit of yours is in {w.name(z)}: it must end the impulse in a port you control, and you "
                          "have the CP for another naval move (12.3)") for z in sea]


# ── 12.11: pacification ──────────────────────────────────────────────────────

def _pac_value(m: Optional[dict]) -> int:
    return int((m or {}).get("face") or 0)


def pacify_problems(c, w: World, st: Optional[dict], args: dict) -> Tuple[Optional[dict], List[dict]]:
    sid = (args or {}).get("space")
    if not (isinstance(sid, str) and sid in w.b.spaces):
        return None, [_hard("12.11", "Pacify a space of the map")]
    nm = w.name(sid)
    units = [i for i in w.units_at(sid, ("army", "ef"))]
    if not units:
        return None, [_hard("12.11", f"No army or EF of {w.who(w.p)} in {nm}: a pacification needs a land unit "
                                     "there (12.11)")]
    ctl = w.ctl
    own = ctl.owner(sid)
    pac = w.pac_marker(sid)
    if own == w.p and pac is None:
        return None, [_hard("12.11", f"{nm} is yours and has no pacification marker: nothing to pacify (12.11)")]
    out: List[dict] = []
    if own is not None and own != w.p:
        out.append(_soft("12.11", f"{nm} is {w.who(own)}'s: you pacify an uncontrolled space with your influence, "
                                  "or your own space with a pacification marker (12.11)"))
    elif own is None:
        infl = ctl.influence(sid)
        if infl is None:
            out.append(_soft("12.11", f"{nm} has no influence of yours: you pacify an uncontrolled space with your "
                                      "influence (12.11)", reading=True))
        elif infl != w.p:
            out.append(_soft("IE-R11", f"{nm} has {w.who(infl)}'s influence: whether a power pacifies a space where "
                                       "another player has influence is not settled (IE-R11, open)", reading=True))
    if ctl.in_rebellion(sid):
        out.append(_soft("12.12.1", f"There are rebels (or a WoI marker) in {nm}: they are defeated before the space "
                                    "is pacified (12.12.1)", reading=True))
    o = SEQ.open_impulse(st) or {}
    if sid in ((o.get("once") or {}).get("pacified") or []) and o.get("active") == w.p:
        out.append(_soft("12.11", f"{nm} has been pacified once in this impulse: once a space an impulse (12.11)"))
    value = _pac_value(pac)
    drm, why = 0, []
    if any(w.units_at(z, ("naval",)) for z in w.b.ports(sid, ctl.suez_built)):
        drm += 1
        why.append("+1 a naval unit of yours in an adjacent box")
    if any(_special(w, w.markers[i].get("type")) and w.group(w.markers[i].get("type")) == "ef" for i in units):
        drm += 1
        why.append("+1 an elite colonial EF")
    chit = next((m for m in w.markers if m.get("space") == sid and m.get("type") == CHIT), None)
    target = CHIT_TARGET.get(int((chit or {}).get("face") or 0), PAC_TARGET) if chit else PAC_TARGET
    from . import national as NAT                   # R-1: Continental Focus and Continental Power (2 CP)
    cost, cost_why = NAT.pacify_cost(c.gv, w.markers, w.p)
    out += NAT.india_problems(c.gv, sid, "move")      # R-2: India uncontrollable after its independence
    out += _common(c, w, st, "pacify", cost)
    item = {"kind": "pacify", "space": sid, "cost": cost, "value": value, "drm": drm, "drm_why": why,
            "target": target, "chit": bool(chit), "owner": own,
            "text": f"pacify {nm}: 2d6 + {value} (marker){''.join(' ' + x for x in why)} ≥ {target}"
                    + (f"; {cost} CP, {cost_why}" if cost_why else "")}
    return item, out


# ── the validator and the apply (actions.ACTIONS) ────────────────────────────

def problems(c, kind: str, args: dict, st: Optional[dict] = None) -> Tuple[Optional[dict], List[dict]]:
    w = world(c)
    if w is None:
        return None, [_hard("—", "The map is not in use in this game")]
    st = st if st is not None else c.st()
    if kind == "pacify":
        return pacify_problems(c, w, st, args)
    return move_problems(c, w, st, kind, args)


def why_not(kind: str) -> Callable:
    def fn(c, args: dict) -> List[dict]:
        return problems(c, kind, args)[1]
    return fn


def pacification_marks(markers: list, frm: Optional[str], to: Optional[str], board=None) -> List[str]:
    """In place (12.11): the pacification marker placed at 0 (2 in a naval base) when land
    units enter an uncontrolled space that has none, and removed from an uncontrolled space
    the last land unit has left. Returns what it did, for the journal."""
    from .control import Control
    ctl = Control(markers, board)
    b = ctl.board
    out = []

    def grp(m):
        return b.group(m)
    if to in b.spaces and ctl.owner(to) is None and \
            not any(grp(m) == "pacification" for m in markers if m.get("space") == to) and \
            any(grp(m) in LAND for m in markers if m.get("space") == to):
        m = {"kind": "piece", "type": "pacification", "space": to}
        if (b.spaces[to] or {}).get("type") == "navalbase":
            m["face"] = 2
        markers.append(m)
        out.append(f"a pacification marker {m.get('face', 0)} placed in {b.spaces[to].get('name') or to}")
    if frm in b.spaces and ctl.owner(frm) is None and \
            not any(grp(m) in LAND for m in markers if m.get("space") == frm):
        pm = next((m for m in markers if m.get("space") == frm and grp(m) == "pacification"), None)
        if pm is not None:
            markers.remove(pm)
            out.append(f"the pacification marker removed from {b.spaces[frm].get('name') or frm}")
    return out


def _save_markers(c, markers: list) -> None:
    gv = dict(c.game.game_variables or {})
    gv["ie_markers"] = markers
    c.game.game_variables = gv
    flag_modified(c.game, "game_variables")
    c.db.flush()
    _forget(c)


def _apply_move(c, kind: str, args: dict) -> dict:
    st = DB.sync(c.db, c.game, c.uid, c.uname)
    if st is None:
        raise ValueError("The sequence is off in this game")
    item, probs = problems(c, kind, args, st)
    hard = [p for p in probs if p["severity"] == "hard"]
    if item is None or hard:
        raise ValueError((hard or probs)[0]["msg"])
    w = world(c)
    markers = [copy.deepcopy(m) for m in w.markers]
    for i in item["units"]:
        markers[i]["space"] = item["to"]
    notes = pacification_marks(markers, item["from"], item["to"], w.b) if item["land"] else []
    _save_markers(c, markers)
    if item["cost"]:
        st, _line = SEQ.spend(st, c.power, LEDGER[kind], item["cost"], f"{item['text']}"[:120])
        st["impulse"].setdefault("once", {})["move"] = {"kind": kind, "line": len(st["impulse"]["cp"]["lines"]) - 1,
                                                        "moved": [], "land": 0}
    moved = [[markers[i]["type"], item["to"]] for i in item["units"]]
    free = SETTLE.free_turn(st, c.power)
    if free is not None:
        st = copy.deepcopy(st)
        SETTLE.free_moved(SETTLE.free_turn(st, c.power), kind, moved, item["land"])
    else:
        um = st["impulse"].setdefault("once", {})["move"]
        um["moved"] = list(um.get("moved") or []) + moved
        um["land"] = int(um.get("land") or 0) + (item["land"] if kind == "naval_move" else 0)
    DB.save(c.db, c.game, st)
    left = SEQ.cp_left(st)
    text = item["text"] + ("; " + "; ".join(notes) if notes else "")
    DB.log(c.db, c.game, c.uid, c.uname, "ie_move",
           {"faction": c.power, "mode": kind, "from": item["from"], "to": item["to"],
            "units": [markers[i]["type"] for i in item["units"]], "cp": item["cost"], "left": left,
            "continues": not item["cost"], "text": text})
    return {"moved": len(item["units"]), "from": item["from"], "to": item["to"], "cp": item["cost"], "left": left,
            "text": text}


def free_pacify(c, sid: str) -> dict:
    """The pacification roll an event gives (events.pacify): no CP, not the impulse's one roll in the space."""
    return _apply_pacify(c, {"space": sid}, free=True)


def _apply_pacify(c, args: dict, free: bool = False) -> dict:
    from ... import rng as _rng
    st = DB.get(c.game) if free else DB.sync(c.db, c.game, c.uid, c.uname)
    if st is None:
        raise ValueError("The sequence is off in this game")
    item, probs = problems(c, "pacify", args, st)
    hard = [] if free else [p for p in probs if p["severity"] == "hard"]
    if item is None or hard:
        raise ValueError((hard or probs)[0]["msg"])
    if free:
        # IE-046 pacifies Indochina or Mexico under a minor power: control passes as in an uncontrolled space
        item = dict(item, cost=0, owner=item["owner"] if item["owner"] in PLAYERS else None)
    w = world(c)
    sid, nm = item["space"], w.name(item["space"])
    dice = _rng.rng_for(c.db, c.game).dice(2, why=f"IE 12.11 pacification of {nm}")
    total = sum(dice) + item["value"] + item["drm"]
    ok = total >= item["target"]
    markers = [copy.deepcopy(m) for m in w.markers]
    pm = next((m for m in markers if m.get("space") == sid and w.group(m.get("type")) == "pacification"), None)
    note = ""
    if ok:
        for m in [m for m in markers if m.get("space") == sid and (w.group(m.get("type")) == "pacification"
                                                                    or m.get("type") == CHIT)]:
            markers.remove(m)
        if item["owner"] is None:
            mine = next((m for m in markers if m.get("space") == sid and m.get("type") == f"{w.p}_infl"), None)
            if mine is not None:
                mine["face"] = 1
                if free:
                    markers[:] = [m for m in markers if m.get("space") != sid or w.group(m.get("type"))
                                  not in ("minor_control", "imp", "diplomacy")]
            elif w.bd is not None and w.bd.pool_left(f"{w.p}_infl") <= 0 and not SEQ.hand(c.gv, "move"):
                note = "; no influence marker of yours left in the pool: the moderator places the control (P3)"
            else:
                markers.append({"kind": "piece", "type": f"{w.p}_infl", "space": sid, "face": 1})
            other = w.ctl.influence(sid)
            if other not in (None, w.p) and not SEQ.hand(c.gv, "move"):
                note += f"; {w.who(other)}'s influence stays there, for the table (IE-R11)"
            elif other not in (None, w.p):             # READING (IE-R11): a controlled space holds nobody's influence (12.5.1)
                markers[:] = [m for m in markers if not (m.get("space") == sid and m.get("type") == f"{other}_infl")]
                note += f"; {w.who(other)}'s influence comes off (IE-R11)"
        result = "pacified: " + (f"{_cap(w.who(w.p))} controls it" if item["owner"] is None else "the marker removed")
    else:
        if pm is None:
            markers.append({"kind": "piece", "type": "pacification", "space": sid, "face": 1})
        else:
            pm["face"] = min(PAC_TOP, item["value"] + 1)
        result = f"failed: the marker goes to {min(PAC_TOP, item['value'] + 1)}"
    _save_markers(c, markers)
    if not free:
        st, _line = SEQ.spend(st, c.power, "pacification", item["cost"], f"Pacify {nm}")
        once = st["impulse"].setdefault("once", {})
        once["pacified"] = list(once.get("pacified") or []) + [sid]
        DB.save(c.db, c.game, st)
    left = SEQ.cp_left(st)
    drm = "".join(f" {x}" for x in item["drm_why"])
    text = (f"pacification of {nm} (12.11): 2d6 {dice[0]}+{dice[1]} + {item['value']} (marker){drm} = {total}, "
            f"needs {item['target']}: {result}{note}")
    DB.log(c.db, c.game, c.uid, c.uname, "ie_pacify",
           {"faction": c.power, "space": sid, "dice": dice, "value": item["value"], "drm": item["drm"],
            "target": item["target"], "total": total, "success": ok, "cp": item["cost"], "left": left, "text": text})
    return {"space": sid, "dice": dice, "total": total, "target": item["target"], "success": ok, "cp": item["cost"],
            "left": left, "text": text}


def apply(kind: str) -> Callable:
    def fn(c, args: dict) -> dict:
        return _apply_pacify(c, args) if kind == "pacify" else _apply_move(c, kind, args)
    return fn


# ── what the map shows: a place's units, a move's destinations ───────────────

def _verdict(c, kind: str, args: dict, st) -> Tuple[Optional[str], List[str], Optional[dict]]:
    item, probs = problems(c, kind, args, st)
    from .events import held
    why, warns = SEQ.judge(held(c.game) + probs, c.gv, c.moderator)
    return why, warns, item


def targets(c, kind: str, frm: str, picks, to: Optional[str] = None) -> dict:
    """Every place the chosen units may be moved to from frm, each with its verdict (the
    POST's own, P1) and cost; with `to`, that place only. The map lights the good ones up
    and says why for the rest before anything is sent."""
    w = world(c)
    if w is None or kind not in ("redeploy", "naval_move"):
        return {"on": False, "targets": []}
    st = c.st()
    args = {"from": frm, "picks": picks}
    cands: List[str] = []
    if to is not None:
        cands = [to]
    elif w.is_place(frm) and _picks(args):
        units, _why = _resolve_units(w, frm, _picks(args))
        if kind == "redeploy" and frm in w.b.spaces:
            special = bool(units) and all(_special(w, w.markers[i].get("type")) for i in units)
            dests, refused = w.land_reach(frm, sea=special)
            cands = sorted(dests) + sorted(refused)
        elif kind == "naval_move":
            costs = w.sea_costs(frm, strict=False)
            cands = sorted(x for x, (k, _p) in costs.items() if k <= NMP)
    out = []
    cost = None
    for t in cands:
        why, warns, item = _verdict(c, kind, dict(args, to=t), st)
        if item is not None:
            cost = item["cost"]
        out.append({"to": t, "name": w.name(t) if w.is_place(t) else str(t), "ok": why is None, "why": why,
                    "warn": warns, "cost": item["cost"] if item else None})
    return {"on": True, "kind": kind, "from": frm, "cost": cost, "targets": out}


def place_info(c, place: str) -> dict:
    """The map's panel for one place: the power's units there (what may move), the action
    under way, and the pacification of the space (its verdict, P1)."""
    w = world(c)
    if w is None or not w.is_place(place):
        return {"on": False}
    st = c.st()
    o = SEQ.open_impulse(st)
    mine = bool(o and o.get("active") == c.power)
    units = Counter(w.markers[i].get("type") for i in w.units_at(place))
    rows = [{"type": t, "name": w.unit_name(t), "group": w.group(t), "n": n}
            for t, n in sorted(units.items(), key=lambda x: (w.group(x[0]) != "army", w.group(x[0]), x[0]))]
    um = _under_way(st, c.power)
    out = {"on": True, "power": c.power, "place": place, "name": w.name(place), "left": SEQ.cp_left(st) if mine else None,
           "units": rows, "under_way": ({"kind": um.get("kind"), "label": LABEL[um["kind"]],
                                         "moved": um.get("moved") or []} if um and um.get("kind") in LABEL else None),
           "modes": [k for k, ok in (("redeploy", place in w.b.spaces and any(w.group(t) in LAND for t in units)),
                                     ("naval_move", any(w.group(t) == "naval" for t in units)
                                      or (bool(units) and (place in w.b.seas or bool(w.b.ports(place, w.ctl.suez_built)))))) if ok],
           "pacify": None, **({"free": True} if SETTLE.free_turn(st, c.power) is not None else {})}
    if place in w.b.spaces and w.units_at(place, ("army", "ef")):
        if w.ctl.owner(place) != c.power or w.pac_marker(place) is not None:
            why, warns, item = _verdict(c, "pacify", {"space": place}, st)
            if item is not None:
                out["pacify"] = {"kind": "pacify", "args": {"space": place}, "label": f"Pacify {w.name(place)}",
                                 "cp": item["cost"], "ok": why is None, "why": why, "warn": warns,
                                 "target": item["target"], "value": item["value"], "drm": item["drm"]}
    from . import war_loose as LOOSE
    return LOOSE.panel_move(c, out)          # IE-5 (15.2, H-19): a belligerent in its war's maneuver


def menu_options(c, option: Callable) -> List[dict]:
    """The pacifications of the impulse menu: each space where the power has an army or an
    EF and something to pacify. With its impulse under way, every one it may take; else
    one, to say why not now."""
    w = world(c)
    if w is None:
        return []
    st = c.st()
    o = SEQ.open_impulse(st)
    mine = bool(o and o.get("active") == c.power)
    spaces = sorted({w.markers[i].get("space") for i, m in enumerate(w.markers)
                     if m.get("space") in w.b.spaces and w.group(m.get("type")) in ("army", "ef") and w.mine(i)})
    out, refused = [], False
    for sid in spaces:
        if w.ctl.owner(sid) == c.power and w.pac_marker(sid) is None:
            continue
        from . import national as NAT
        opt = option(c, "pacify", {"space": sid}, f"Pacify {w.name(sid)}",
                     cp=NAT.pacify_cost(c.gv, w.markers, w.p)[0], group="pacify")
        if opt["ok"] and mine:
            out.append(opt)
        elif not refused:
            refused = True
            out.append(opt)
    return out

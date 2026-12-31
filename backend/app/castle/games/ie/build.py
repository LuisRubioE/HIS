"""Imperial Elegy, phase IE-2 (part a): the BUILD side of the peacetime CP actions
(docs/CASTLE_IE_REGLAS_DISENO.md, section 7, IE-2), as real server actions that
change the map and spend from the impulse's CP ledger, with one journal line each (ie_recruit, ie_fleet, ie_fort, ie_ef).
Until IE-2 the player only
declared these lines ("spend"); in a game with the sequence (ie_seq) they are now
actions of their own, and the ledger line is the server's.

  recruit  12.2 (E-1 to E-5): a standing army (1 CP a step, full = 2 CP) in a
           controlled home territorial key; a step back on a reduced army (1 CP);
           a reserve army into the reserve box (1 CP a step); an Elite Corps
           (2 CP) with an army of yours
  fleet    12.4 (E-7, E-8): a squadron (2 CP, reduced 1) or a dreadnought (3 CP,
           reduced 2) in a controlled territorial home key with a port on the main
           map; a refit (1 CP) of a reduced naval unit in a friendly territorial
           home port, never in a box
  fort     12.12 (E-9, IE-R12): a level 1 or 2 fort (1 or 2 CP) in a space of the
           main map the player CONTROLS; a level 1 fort up to level 2 (+1 CP); one a
           space, three a player; level 3 only by Impregnable (events_cards.py)
  ef       12.10 (D-9, E-10): an Expeditionary Force built (2 CP) or moved (1 CP,
           no LoC) to a space the player controls (or an allied minor's) or an
           uncontrolled space with its influence; the elite colonial EF rebuilt
           (1 CP) in a controlled colonial key, the Zouaves in Algeria (33.3)

With every one: the counter limit (E-7: a counter not in the pool cannot be
placed), stacking as a warning (D-11, D-13) and naval bases (D-8: never an army).

Each action is one validator (why_not) and one apply, registered in actions.ACTIONS
(principle P1): the impulse menu, the map's place panel (GET /ie/place-options)
and the POST all ask the same function. Problems:
  hard   what cannot physically be done (no such counter in the pool, no impulse
         of yours open, a fort already there): always refused
  soft   a rule of the rulebook, in the rule group "build" (off / warn / enforce,
         sequence.judge); the CP spent past the impulse's total and the CP Chain
         limits are the "cp" group's, as for a declared line (sequence.spend_problems;
         IE-R8 stays a warning)
The moderator is never refused a soft rule, and keeps the free board.

Control and LoC: a simple local reading of the control markers (hand_sizes /
ie_tracks: who holds a space, the land connection to the capital). The full
relations, control and LoC (IE-3) will replace these helpers; until then the LoC
an Elite Corps needs (12.2) is NOT checked (marked below).

Readings the rulebook leaves open are soft, marked "reading" in the code, and listed
in the design document (IE-2, Avance del 22 de diciembre).

The units appear on the map as ie-map.js writes them: one entry of
game_variables.ie_markers per counter, {kind: 'piece', type, space, face?}, face 1 for
a reduced unit, no face when full.
"""
import copy
from typing import Callable, Dict, List, Optional, Tuple

from sqlalchemy.orm.attributes import flag_modified

from . import effects as EFF
from . import end_phase as EP
from . import sequence as SEQ
from . import sequence_db as DB

GROUP = "build"
KINDS = ("recruit", "fleet", "fort", "ef")
# The ledger kinds of sequence.ACTIONS that are real actions now: the impulse menu no
# longer offers to declare them (a declared line is still accepted, as before: the
# recorded games replay unchanged).
REAL = KINDS

KEYS = ("key", "capital", "subcapital")
CAPITAL_NAME = {"germany": "Berlin", "uk": "London", "france": "Paris", "austria": "Vienna",
                "russia": "St Petersburg", "ottoman": "Istanbul"}
MAIN_STACK, OTHER_STACK, OT_HOME_STACK = 3, 2, 2      # 5.5.1, 33.6 (Poor Infrastructure)
PORT_STACK = 4                                         # 5.5.4
FORTS_PER_PLAYER = 3                                   # 12.12
GERMAN_NAVAL_LIMIT = 2                                 # 4.2: GE's squadrons and dreadnoughts before Naval Arms Race
NP_BOX = "build_box"                                   # nonplayer.BOX: the End Phase Build Box
INDIA = ("india", "bengal")                            # 33.2: where the Indian armies are raised


def _soft(rule: str, msg: str, group: str = GROUP, reading: bool = False) -> dict:
    return SEQ.problem(rule, group, msg, reading=reading)


def _hard(rule: str, msg: str) -> dict:
    return SEQ.problem(rule, GROUP, msg, hard=True)


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


# ── the map, read once per request ───────────────────────────────────────────

class Board:
    """The map as these rules read it, for one power."""

    def __init__(self, markers: list, power: str, gv: dict, turn: int):
        from ... import ie_tracks as T
        from ...hand_sizes import _ie_control_of
        self.T = T
        self._control_of = _ie_control_of
        self.markers = markers
        self.p = power
        self.gv = gv
        self.turn = turn
        b = T.board()
        self.b = b
        self.pieces = b["pieces"]
        self.by_id = b["by_id"]
        self.seas = {z["id"]: z for z in b["seas"]}
        self.slots = set(b["cell_ids"])
        from .control import homes
        self.homes = homes(markers)
        self.reb = T.in_rebellion(markers)
        self.reach = T.land_reach(markers, power)
        self.allies = T.allied_minors(markers, power)
        self._ctl: Dict[str, Optional[str]] = {}

    # who and what
    def pc(self, t: str) -> dict:
        return self.pieces.get(t) or {}

    def group(self, m: dict) -> str:
        return self.pc(m.get("type")).get("group", "marker")

    def power_of(self, m: dict) -> Optional[str]:
        return self.pc(m.get("type")).get("power")

    def ctl(self, sid: str) -> Optional[str]:
        """Who controls a space (ie-map.js controlInfo); nobody while rebels are in it (4.7, 21.1)."""
        if sid not in self._ctl:
            self._ctl[sid] = None if sid in self.reb else self._control_of(self.markers, sid)
        return self._ctl[sid]

    def at(self, sid: str) -> List[dict]:
        return [m for m in self.markers if m.get("space") == sid]

    def on_board(self, t: str) -> int:
        return sum(1 for m in self.markers if m.get("type") == t)

    def pool_left(self, t: str) -> int:
        return int(self.pc(t).get("count") or 1) - self.on_board(t)

    cap: Dict[str, int] = {}                 # track -> its value at most (20.1: militarism.py)

    def track(self, t: str) -> Optional[int]:
        v = EP._at(EP._one(self.markers, t))
        return min(v, self.cap[t]) if v is not None and t in self.cap else v

    # names
    def place(self, sid: Optional[str]) -> str:
        if not sid:
            return "?"
        if sid in self.by_id:
            return self.by_id[sid].get("name") or sid
        if sid in self.seas:
            return (self.seas[sid].get("name") or sid) + " Box"
        if sid.endswith(".reserve"):
            return "the reserve box"
        return sid

    def name(self, t: str) -> str:
        return self.pc(t).get("name") or t

    @property
    def who(self) -> str:
        return SEQ.label(self.p)

    # the spaces of the power
    def is_home(self, sid: str) -> bool:
        sp = self.by_id.get(sid) or {}
        if sid in self.homes:                       # a card made it a home space (control.homes)
            return self.homes[sid] == self.p
        # reading: the German unification spaces count as GE's home once it holds them (33.1:
        # they are territorial for GE); the rest is the printed colour
        return sp.get("home") == self.p or (self.p == "germany" and sp.get("unif") == "germany")

    def key_class(self, sid: str) -> Optional[str]:
        """'territorial', 'colonial' or 'arab' for a key the power controls (3.2.1, as
        ie_tracks.key_counts counts them), None for anything else."""
        sp = self.by_id.get(sid)
        if not sp or sp.get("type") not in KEYS or sp.get("outOfPlay") or self.ctl(sid) != self.p:
            return None
        p = self.p
        if p == "ottoman":
            if sid in self.T.OT_LAND_LOC and sid not in self.reach:
                return "colonial"
            return "arab" if ("arab" in (sp.get("nat") or []) or sp.get("egyptian")) else "territorial"
        if p in ("austria", "russia"):
            return "territorial"
        if p == "germany" and sp.get("unif") == "germany":
            return "territorial"
        return "territorial" if sid in self.reach else "colonial"

    def own_influence(self, sid: str) -> bool:
        return any(self.group(m) == "influence" and not (m.get("face") or 0) and self.power_of(m) == self.p
                   for m in self.at(sid))

    def friendly(self, sid: str) -> bool:
        """In peacetime: the power's own space, or an allied minor's (12.8). Reading:
        IE-3's relations will decide it (P5)."""
        c = self.ctl(sid)
        return c == self.p or (c is not None and c in self.allies)

    def armies_at(self, sid: str) -> List[dict]:
        return [m for m in self.at(sid) if self.group(m) == "army"]

    def naval_at(self, sid: str) -> List[dict]:
        return [m for m in self.at(sid) if self.group(m) == "naval"]

    def mine_at(self, sid: str, group: str) -> List[dict]:
        return [m for m in self.at(sid) if self.group(m) == group and self.power_of(m) == self.p]

    def stack_limit(self, sid: str) -> int:
        sp = self.by_id.get(sid) or {}
        if sp.get("home") == "ottoman":
            return OT_HOME_STACK
        return MAIN_STACK if sp.get("map") == "main" else OTHER_STACK

    def forts_of(self) -> List[str]:
        """The spaces where the power has a fort (a fort is its controller's; the Indian fort apart)."""
        return [m.get("space") for m in self.markers if m.get("type") == "fort" and self.ctl(m.get("space")) == self.p]

    def ever(self, key: str) -> bool:
        """An effect that has come into play this game (the counters it adds stay)."""
        return bool((self.gv.get("ie_effects") or {}).get(key))


def board_for(c) -> Optional[Board]:
    """The map for c's power, worked out once per request (kept in the session)."""
    gv = c.gv
    ms = gv.get("ie_markers")
    if not (gv.get("ie_board") and isinstance(ms, list)):
        return None
    cache = c.db.info.get("ie_build_board")
    if cache and cache[0] is ms and cache[1] == c.power:
        return cache[2]
    bd = Board([m for m in ms if isinstance(m, dict)], c.power, gv, c.game.current_turn or 1)
    c.db.info["ie_build_board"] = (ms, c.power, bd)
    return bd


# ── where each thing may be built: the rules (soft) ──────────────────────────

def _home_key_problems(bd: Board, sid: str, what: str, rule: str = "12.2") -> List[dict]:
    """A controlled home territorial key (12.2, 12.4)."""
    sp = bd.by_id.get(sid) or {}
    nm = bd.place(sid)
    if sp.get("type") not in KEYS:
        return [_soft(rule, f"{nm} is not a key: {what} in a controlled home territorial key ({rule})")]
    if not bd.is_home(sid):
        return [_soft(rule, f"{nm} is not a home space of {bd.who}: {what} in a controlled home territorial key ({rule})", reading=bd.p == "russia" and EFF.active(bd.gv, "conquest_central_asia")
                      and not SEQ.auto(bd.gv, "events"))]
    if bd.ctl(sid) != bd.p:
        return [_soft(rule, f"{_cap(bd.who)} does not control {nm} ({rule})")]
    if bd.key_class(sid) != "territorial" and bd.p != "ottoman":
        return [_soft(rule, f"{nm} is a colonial key: no land connection to {CAPITAL_NAME.get(bd.p, 'the capital')} "
                            f"through your own spaces ({rule}, 3.2.1)")]
    return []


def army_place_problems(bd: Board, t: str, sid: str) -> List[dict]:
    """Where a standing army of counter t may be raised (12.2, 33.2, 33.6, 3.2.8)."""
    pc = bd.pc(t)
    sp = bd.by_id.get(sid) or {}
    nm = bd.place(sid)
    out: List[dict] = []
    if sp.get("type") == "navalbase":
        out.append(_soft("3.2.8", f"Armies never enter naval bases ({nm}, 3.2.8)"))
    if bd.p == "uk" and pc.get("indian"):
        if sid not in INDIA:
            out.append(_soft("33.2", "Indian armies are raised in India or Bengal (33.2)"))
        elif bd.ctl(sid) != "uk":
            out.append(_soft("33.2", f"The UK does not control {nm} (33.2)"))
        from . import national as NAT               # R-2: one Indian army after India's independence
        return out + NAT.india_army_problems(bd.gv, bd.markers, bd.pieces)
    if bd.p == "ottoman":
        if sp.get("type") not in KEYS or not bd.is_home(sid) or bd.ctl(sid) != "ottoman":
            out.append(_soft("12.2", f"{nm} is not a home key the Ottoman Empire controls (12.2)"))
        elif pc.get("arab") and "arab" not in (sp.get("nat") or []):
            out.append(_soft("33.6", f"Arab armies are raised only in the Arab keys, Egypt included ({nm}, 33.6)"))
        elif not pc.get("arab") and sp.get("nat"):
            out.append(_soft("33.6", f"Turkish armies are raised in keys with no minority nationality "
                                     f"({nm}: {', '.join(sp.get('nat'))}, 33.6)"))
        return out
    out += _home_key_problems(bd, sid, "an army is raised")
    if bd.p == "uk":
        if t == "uk_cw":
            out.append(_soft("33.2", "The Commonwealth army is raised only in the Great War (33.2)"))
        elif t != "uk_army_1":
            out.append(_soft("33.2", "Before the Great War the UK raises only the British 1st Army (33.2)"))
    return out


def _manpower_kind(bd: Board, t: str) -> str:
    pc = bd.pc(t)
    if bd.p == "uk":
        return "uk_colmanpower" if pc.get("indian") else "uk_manpower"
    if bd.p == "ottoman":
        return "ottoman_arabmanpower" if pc.get("arab") else "ottoman_manpower"
    return f"{bd.p}_manpower"


def manpower_problems(bd: Board, t: str) -> List[dict]:
    """E-2 (7.2, 12.2): in peacetime the standing armies on the map are at most the
    manpower (each manpower apart for the UK and the OT)."""
    kind = _manpower_kind(bd, t)
    mp = bd.track(kind)
    if mp is None:
        return []
    n = len(EP.standing_armies(bd.markers, bd.b, bd.p).get(kind, []))
    if n + 1 > mp:
        what = {"uk_colmanpower": "Indian armies", "ottoman_arabmanpower": "Arab armies"}.get(kind, "standing armies")
        return [_soft("7.2", f"{_cap(bd.who)} has {n} {what} on the map and a manpower of {mp}: "
                             f"one more is over the limit (7.2)", reading=bd.p == "russia" and EFF.active(bd.gv, "conquest_central_asia")
                      and not SEQ.auto(bd.gv, "events"))]
    return []


def stacking_problems(bd: Board, sid: str, add: int = 1) -> List[dict]:
    """D-11 (5.5.1, 33.6), a warning: armies over the stacking limit."""
    n = len(bd.armies_at(sid))
    lim = bd.stack_limit(sid)
    if n + add > lim:
        return [_soft("5.5.1", f"{n + add} armies in {bd.place(sid)}: the stacking limit there is {lim} (5.5.1)")]
    return []


def reserve_limit(bd: Board) -> Tuple[int, str]:
    """E-3 (7.3): reserves ≤ min(industry, manpower); Russian Steamroller +1 (33.5);
    Extreme Militarism (IE-110) +1 for the power that played it. Reading: the OT
    counts its Turkish manpower here; its Arab reserves apart, arab_reserve_problems."""
    ind = bd.track(f"{bd.p}_industry") or 0
    mp = bd.track(f"{bd.p}_manpower") or 0
    lim, why = min(ind, mp), f"industry {ind}, manpower {mp}"
    if bd.p == "russia":
        lim, why = lim + 1, why + ", +1 Russian Steamroller"
    if EFF.active(bd.gv, "extreme_militarism") and EFF.by(bd.gv, "extreme_militarism") == bd.p:
        lim, why = lim + 1, why + ", +1 Extreme Militarism"
    return lim, why


def arab_reserves_on(bd: Board) -> bool:
    """The Ottomans' Arab and Turkish reserves told apart (28 Dec 2026): where "move" and "hand" are in ie_auto."""
    return bd.p == "ottoman" and SEQ.hand(bd.gv, "move")


def ottoman_reserve_problems(bd: Board, t: str) -> List[dict]:
    """READING (7.3 with 33.6, "OT tracks Arab and Turkish manpower separately"): the reserves of each
    kind are at most that kind's manpower, and all together at most the industry."""
    arab = bool(bd.pc(t).get("arab"))
    mine = reserves(bd)
    n = sum(1 for m in mine if bool(bd.pc(m.get("type")).get("arab")) == arab)
    ind, mp = bd.track("ottoman_industry") or 0, bd.track(_manpower_kind(bd, t)) or 0
    kind = "Arab" if arab else "Turkish"
    xm = 1 if EFF.active(bd.gv, "extreme_militarism") and EFF.by(bd.gv, "extreme_militarism") == bd.p else 0
    out = []
    if n + 1 > mp + xm:
        out.append(_soft("7.3", f"{_cap(bd.who)} has {n} {kind} reserve arm{'ies' if n != 1 else 'y'} and a {kind} manpower of "
                                f"{mp} (7.3, 33.6)", reading=True))
    if len(mine) + 1 > ind + xm:
        out.append(_soft("7.3", f"{_cap(bd.who)} has {len(mine)} reserve arm{'ies' if len(mine) != 1 else 'y'}; at most its "
                                f"industry, {ind} (7.3)", reading=True))
    return out


def reserve_kinds(bd: Board) -> List[dict]:
    """The new reserve armies to offer: the first counter left and, for the OT, the first Arab one too."""
    if not arab_reserves_on(bd):
        return [{}]
    out = []
    for arab in (False, True):
        t = next((t for t in _armies(bd, True) if bd.pool_left(t) > 0 and bool(bd.pc(t).get("arab")) == arab), None)
        out += [{"counter": t}] if t else []
    return out or [{}]


def reserves(bd: Board) -> List[dict]:
    return [m for m in bd.markers if bd.power_of(m) == bd.p and bd.pc(m.get("type")).get("reserveArmy")]


def _port_home_problems(bd: Board, sid: str, what: str) -> List[dict]:
    sp = bd.by_id.get(sid) or {}
    if not sp.get("ports"):
        return [_soft("12.4", f"{bd.place(sid)} is not a port: {what} (12.4)")]
    return []


def fleet_place_problems(bd: Board, sid: str) -> List[dict]:
    """E-8 (12.4): a controlled territorial home key with a port on the main map."""
    sp = bd.by_id.get(sid) or {}
    out = _port_home_problems(bd, sid, "fleets are built in a home key with a port")
    if sp.get("map") != "main":
        out.append(_soft("12.4", f"{bd.place(sid)} is not on the main map: fleets are built there (12.4)"))
    out += _home_key_problems(bd, sid, "a fleet is built", "12.4")
    if bd.p == "ottoman" and bd.key_class(sid) == "arab":
        # reading: "territorial" for the OT is its Turkish keys (33.6 counts the Arab ones apart)
        out.append(_soft("12.4", f"{bd.place(sid)} is an Arab key, not a territorial one (12.4, 33.6)", reading=True))
    return out


def port_stack_problems(bd: Board, sid: str) -> List[dict]:
    """D-13 (5.5.4), a warning: a port holds 4 naval units."""
    n = len(bd.naval_at(sid))
    if sid in bd.by_id and n + 1 > PORT_STACK:
        return [_soft("5.5.4", f"{n + 1} naval units in the port of {bd.place(sid)}: a port holds {PORT_STACK} (5.5.4)")]
    return []


def ef_place_problems(bd: Board, sid: str, build: bool = False) -> List[dict]:
    """D-9 (12.10): a friendly controlled space, a home space, or a space with the power's
    influence or control marker (rebels or a pacification in it change nothing). Reading: the same for building an EF as for moving one (question 5:
    a reading, it only warns); for a move, a space a player holds is unequivocal, an
    uncontrolled one or a minor's (whether "friendly" takes in more, P5) a reading."""
    if bd.friendly(sid):
        return []
    if bd.own_influence(sid) and bd.ctl(sid) is None:
        return []
    if bd._control_of(bd.markers, sid) == bd.p:              # its control marker, or its home space, under rebels
        return []
    who = bd.ctl(sid)
    return [_soft("12.10", f"{bd.place(sid)} is {'held by ' + SEQ.label(who) if who else 'uncontrolled'}: an EF goes to "
                           "a space you control, a home space of yours, or a space with your influence (12.10)",
                  reading=build or who not in SEQ.ORDER)]


# ── each action: its args resolved into what it does ─────────────────────────

def _steps(args: dict) -> Optional[int]:
    try:
        n = int(args.get("steps", 2))
    except (TypeError, ValueError):
        return None
    return n if n in (1, 2) else None


def _space(bd: Board, sid) -> Optional[str]:
    return sid if isinstance(sid, str) and sid in bd.by_id else None


def _armies(bd: Board, reserve: bool) -> List[str]:
    """The power's army counters (standing or reserve), lowest number first."""
    out = [t for t, pc in bd.pieces.items() if pc.get("group") == "army" and pc.get("power") == bd.p
           and not pc.get("minor") and bool(pc.get("reserveArmy")) == reserve]
    return sorted(out, key=lambda t: (bd.pieces[t].get("army") or 99, t))


def pick_army(bd: Board, sid: Optional[str], reserve: bool = False) -> Optional[str]:
    """The counter a new army takes from the pool: the lowest number of the kind the
    space calls for (Indian in India and Bengal; Arab in an Arab key; the British 1st
    Army first; the Commonwealth army never by default)."""
    sp = bd.by_id.get(sid or "") or {}
    cands = [t for t in _armies(bd, reserve) if bd.pool_left(t) > 0 and t != "uk_cw"]
    if bd.p == "uk":
        want_indian = sid in INDIA
        cands = [t for t in cands if bool(bd.pc(t).get("indian")) == want_indian]
    if bd.p == "ottoman":
        want_arab = "arab" in (sp.get("nat") or [])
        pref = [t for t in cands if bool(bd.pc(t).get("arab")) == want_arab]
        cands = pref or cands
    return cands[0] if cands else None


def _naval_types(bd: Board, kind: str) -> List[str]:
    k = "sq" if kind == "squadron" else "dn"
    return [t for t in (f"{bd.p}_{k}", f"{bd.p}_{k}_nar") if t in bd.pieces]


def naval_cost(bd: Board, kind: str, steps: int) -> int:
    """12.4: a squadron 2 CP (reduced 1), a dreadnought 3 (reduced 2); Naval Arms Race
    (IE-092) 1 CP off for the power that played it and the one it chose (EFF.racing), this
    turn and the next. Reading: never below 1 CP."""
    cost = (2 if kind == "squadron" else 3) - (0 if steps == 2 else 1)
    if bd.p in EFF.racing(bd.gv, bd.turn):
        cost = max(1, cost - 1)
    return cost


def resolve(bd: Board, kind: str, args: dict) -> Tuple[Optional[dict], List[dict]]:
    """What the action would do: (item, problems). item is None when a hard problem
    stops it before anything can be said of it."""
    args = args or {}
    what = args.get("what")
    fn = {("recruit", "army"): _army, ("recruit", "step"): _step, ("recruit", "reserve"): _reserve,
          ("recruit", "reserve_step"): _step, ("recruit", "ec"): _ec,
          ("recruit", "minor_army"): _minor_army, ("recruit", "minor_step"): _minor_step, ("recruit", "minor_ec"): _minor_ec,
          ("fleet", "minor_squadron"): _minor_ship, ("fleet", "minor_dreadnought"): _minor_ship,
          ("fleet", "minor_refit"): _minor_step,
          ("fleet", "squadron"): _ship, ("fleet", "dreadnought"): _ship, ("fleet", "refit"): _refit,
          ("fort", "build"): _fort, ("fort", "upgrade"): _upgrade,
          ("ef", "build"): _ef_build, ("ef", "move"): _ef_move, ("ef", "rebuild"): _ef_rebuild}.get((kind, what))
    if fn is None:
        return None, [_hard("12.1", "Unknown build action")]
    return fn(bd, dict(args, kind=kind))


def _item(args: dict, **kw) -> dict:
    return dict({"kind": args["kind"], "what": args.get("what")}, **kw)


def liberal_reforms_problems(bd: Board, reserve: bool = False) -> List[dict]:
    """IE-016 Liberal Reforms: "The CP from this card cannot be used to build new armies" (steps for
    an army that is there may be; whether a reserve army is one of those "new armies", a reading)."""
    card = (SEQ.open_impulse(SEQ.state(bd.gv)) or {}).get("card") or {}
    if card.get("nid") != "IE-016":
        return []
    return [_soft("9.1.4", "The CP of Liberal Reforms cannot be used to build new armies (see the card)", reading=reserve)]


def _army(bd: Board, args: dict):
    sid = _space(bd, args.get("space"))
    steps = _steps(args)
    if sid is None:
        return None, [_hard("12.2", "Armies are raised in a space of the map")]
    if steps is None:
        return None, [_hard("12.2", "An army is raised with 1 or 2 steps")]
    t = args.get("counter") or pick_army(bd, sid)
    pc = bd.pc(t) if t else {}
    from . import card_rules as CR
    if CR.asia_recruit(bd, sid) and (pc.get("reserveArmy") or not t or manpower_problems(bd, t)):
        t = t if pc.get("reserveArmy") else pick_army(bd, sid, reserve=True)     # IE-081: outside the manpower
        if t and bd.pool_left(t) > 0:
            return _item(args, space=sid, counter=t, steps=steps, cost=steps,
                         text=f"{bd.name(t)} ({steps} step{'s' if steps > 1 else ''}) in {bd.place(sid)} (Conquest of Central Asia)",
                         verb=("Recruit", "recruited")), army_place_problems(bd, t, sid) + stacking_problems(bd, sid)
    if not t or pc.get("group") != "army" or pc.get("power") != bd.p or pc.get("minor") or pc.get("reserveArmy"):
        return None, [_hard("4.2", f"{_cap(bd.who)} has no standing army counter left in the pool (4.2)")]
    if bd.pool_left(t) <= 0:
        return None, [_hard("4.2", f"{bd.name(t)} is on the map already (4.2)")]
    item = _item(args, space=sid, counter=t, steps=steps, cost=steps,
                 text=f"{bd.name(t)} ({steps} step{'s' if steps > 1 else ''}) in {bd.place(sid)}",
                 verb=("Recruit", "recruited"))
    return item, (army_place_problems(bd, t, sid) + manpower_problems(bd, t) + stacking_problems(bd, sid)
                  + liberal_reforms_problems(bd))


def _step(bd: Board, args: dict):
    reserve = args.get("what") == "reserve_step"
    sid = f"pd.{bd.p}.reserve" if reserve else _space(bd, args.get("space"))
    if sid is None:
        return None, [_hard("12.2", "A step goes back on an army of yours on the map")]
    want = args.get("counter")
    m = next((m for m in bd.at(sid) if bd.group(m) == "army" and bd.power_of(m) == bd.p
              and (m.get("face") or 0) == 1 and (want is None or m.get("type") == want)), None)
    if m is None:
        return None, [_hard("12.2", f"No reduced army of {bd.who} in {bd.place(sid)}")]
    t = m["type"]
    item = _item(args, space=sid, counter=t, cost=1, text=f"a step on {bd.name(t)} in {bd.place(sid)}",
                 verb=("Rebuild", "rebuilt"))
    if reserve:
        return item, []
    return item, army_place_problems(bd, t, sid)


def _reserve(bd: Board, args: dict):
    steps = _steps(args)
    slot = f"pd.{bd.p}.reserve"
    if steps is None:
        return None, [_hard("12.2", "A reserve army is raised with 1 or 2 steps")]
    if slot not in bd.slots:
        return None, [_hard("33.2", f"{_cap(bd.who)} has no reserve box (33.2: the UK has no reserves)")]
    t = args.get("counter") or pick_army(bd, None, reserve=True)
    pc = bd.pc(t) if t else {}
    if not t or pc.get("group") != "army" or pc.get("power") != bd.p or not pc.get("reserveArmy"):
        return None, [_hard("4.2", f"{_cap(bd.who)} has no reserve army counter left in the pool (4.2)")]
    if bd.pool_left(t) <= 0:
        return None, [_hard("4.2", f"{bd.name(t)} is in play already (4.2)")]
    item = _item(args, space=slot, counter=t, steps=steps, cost=steps,
                 text=f"{bd.name(t)} ({steps} step{'s' if steps > 1 else ''}) in the reserve box",
                 verb=("Raise", "raised"))
    out = []
    if arab_reserves_on(bd):
        return item, ottoman_reserve_problems(bd, t) + liberal_reforms_problems(bd, reserve=True)
    lim, why = reserve_limit(bd)
    n = len(reserves(bd))
    if n + 1 > lim:
        out.append(_soft("7.3", f"{_cap(bd.who)} has {n} reserve arm{'ies' if n != 1 else 'y'}; at most "
                                f"{lim} ({why}; 7.3)", reading=bd.p == "ottoman"))
    return item, out + liberal_reforms_problems(bd, reserve=True)


def _ec(bd: Board, args: dict):
    sid = _space(bd, args.get("space"))
    if sid is None:
        return None, [_hard("12.2", "An Elite Corps is built in a space of the map")]
    types = [t for t in (args.get("counter"),) if t] or [f"{bd.p}_ec", f"{bd.p}_ec_yt"]
    t = next((t for t in types if bd.pc(t).get("group") == "ec" and bd.pc(t).get("power") == bd.p
              and bd.pool_left(t) > 0), None)
    if t is None:
        return None, [_hard("4.2", f"{_cap(bd.who)} has no Elite Corps left in the pool (4.2)")]
    item = _item(args, space=sid, counter=t, cost=2, text=f"{bd.name(t)} in {bd.place(sid)}", verb=("Build", "built"))
    out = []
    if t.endswith("_ec_yt") and not EFF.active(bd.gv, "young_turks"):
        out.append(_soft("33.6", "The second Ottoman Elite Corps comes with The Young Turks (IE-106, 33.6)"))
    if not bd.mine_at(sid, "army"):
        out.append(_soft("12.2", f"An Elite Corps is built with an army of yours: none in {bd.place(sid)} (12.2)"))
    # NOT CHECKED until IE-3 (loc.py): that army's line of communication (12.2, 5.6)
    return item, out


def _ship(bd: Board, args: dict):
    kind = args.get("what")
    sid = _space(bd, args.get("space"))
    steps = _steps(args)
    if sid is None:
        return None, [_hard("12.4", "Fleets are built in a space of the map")]
    if steps is None:
        return None, [_hard("12.4", "A fleet is built full (2 steps) or reduced (1)")]
    types = _naval_types(bd, kind)
    t = args.get("counter") or next((x for x in types if bd.pool_left(x) > 0), None)
    noun = "squadron" if kind == "squadron" else "dreadnought"
    if not t or t not in types:
        return None, [_hard("4.2", f"{_cap(bd.who)} has no {noun} left in the pool (4.2)")]
    if bd.pool_left(t) <= 0:
        return None, [_hard("4.2", f"{_cap(bd.who)} has no {bd.name(t)} left in the pool (4.2)")]
    item = _item(args, space=sid, counter=t, steps=steps, cost=naval_cost(bd, kind, steps),
                 text=f"{bd.name(t)} ({'full' if steps == 2 else 'reduced'}) in {bd.place(sid)}", verb=("Build", "built"))
    out = fleet_place_problems(bd, sid)
    if kind == "dreadnought" and not EFF.active(bd.gv, "dreadnought"):
        out.append(_soft("12.4", "Dreadnoughts are built once Dreadnought (IE-099) is in force (12.4)"))
    if t.endswith("_nar") and bd.p not in EFF.racing(bd.gv):
        out.append(_soft("4.2", f"The {bd.name(t)} counters come into play with Naval Arms Race (IE-092, 4.2)"))
    from . import national as NAT                   # R-1: Continental Focus lifts it at unification
    if bd.p == "germany" and bd.p not in EFF.racing(bd.gv) and NAT.german_naval_limit(bd.gv, bd.markers):
        n = bd.on_board(t)
        if n + 1 > GERMAN_NAVAL_LIMIT:
            out.append(_soft("4.2", f"Germany has {GERMAN_NAVAL_LIMIT} {noun}s until Naval Arms Race (IE-092, 4.2)", reading=True))
    out += port_stack_problems(bd, sid)
    return item, out


def _refit(bd: Board, args: dict):
    sid = args.get("space")
    if not isinstance(sid, str) or not (sid in bd.by_id or sid in bd.seas):
        return None, [_hard("12.4", "A refit is made where the ship is")]
    want = args.get("counter")
    m = next((m for m in bd.at(sid) if bd.group(m) == "naval" and bd.power_of(m) == bd.p
              and (m.get("face") or 0) == 1 and (want is None or m.get("type") == want)), None)
    if m is None:
        return None, [_hard("12.4", f"No reduced naval unit of {bd.who} in {bd.place(sid)}")]
    t = m["type"]
    item = _item(args, space=sid, counter=t, cost=1, text=f"{bd.name(t)} in {bd.place(sid)}", verb=("Refit", "refitted"))
    if sid in bd.seas:
        return item, [_soft("12.4", "A refit is never made in a naval box: only in a friendly territorial home port (12.4)")]
    out = _port_home_problems(bd, sid, "a refit is made in a friendly territorial home port")
    out += _home_key_problems(bd, sid, "a refit is made", "12.4") if (bd.by_id[sid].get("type") in KEYS) else \
        ([] if (bd.is_home(sid) and bd.ctl(sid) == bd.p) else
         [_soft("12.4", f"{bd.place(sid)} is not a home port of {bd.who} that it controls (12.4)")])
    return item, out


# ── the units of an allied minor power (12.2, 12.4, 12.8) ─────────────────────

NOT_BUILT = ("italy", "usa")                # their units come by the Italy card (22.4) and the US entry (32.1)


def _minor_ctl(bd: Board):
    from .control import Control
    if getattr(bd, "_mctl", None) is None:
        bd._mctl = Control(bd.markers)
    return bd._mctl


def _minor_of(bd: Board, args: dict) -> Tuple[Optional[str], Optional[str], List[dict]]:
    """(space, minor, problems) of a build for the minor power that holds the space."""
    sid = _space(bd, args.get("space"))
    if sid is None:
        return None, None, [_hard("12.2", "A minor power's units are built in a space of the map")]
    ctl = _minor_ctl(bd)
    minor = ctl.owner(sid)
    if not minor or minor in SEQ.ORDER or minor in NOT_BUILT:
        return sid, None, [_hard("12.2", f"{bd.place(sid)} belongs to no minor power whose units a player builds (12.2)")]
    out = []
    if minor not in bd.allies:
        out.append(_soft("12.2", f"{_cap(SEQ.label(minor))} is not allied with {bd.who}: a player builds units only for its "
                                 "minor power allies (12.2)"))
    if not ctl.is_home(minor, sid) or ctl.controller(sid) != minor:
        out.append(_soft("12.2", f"{bd.place(sid)} is not a home space {SEQ.label(minor)} controls: a minor power's units are "
                                 "built in one of its home spaces (12.2, 12.4)"))
    return sid, minor, out


def _minor_counter(bd: Board, types: List[str], generic: Optional[str], minor: str, most: int = 0) -> Optional[str]:
    """The counter for a new unit of the minor: one of its own waiting in the build box or off the board; the generic
    one of its group when it has none of its own (12.8: the counter mix is the limit; most: of generic ones)."""
    def free(t):
        n = sum(1 for m in bd.markers if m.get("type") == t and m.get("space") != NP_BOX)
        return n < int(bd.pc(t).get("count") or 1)
    t = next((t for t in types if free(t)), None)
    if t or types or not generic:
        return t
    gen = [x for x in bd.pieces if x == generic or x.startswith(generic + "_")]
    has = sum(1 for m in bd.markers if m.get("type") in gen and m.get("minor") == minor)
    return next((x for x in sorted(gen) if free(x)), None) if has < most else None


def _minor_text(bd: Board, t: str, minor: str) -> str:
    return bd.name(t) + (f" of {SEQ.label(minor)}" if not bd.power_of({"type": t}) else "")


def _minor_army(bd: Board, args: dict):
    from . import nonplayer as NP
    sid, minor, out = _minor_of(bd, args)
    steps = _steps(args)
    if minor is None:
        return None, out
    if steps is None:
        return None, [_hard("12.2", "An army is raised with 1 or 2 steps")]
    ctl = _minor_ctl(bd)
    std, res = NP.standing_types(ctl.board, minor), list(NP.RESERVE_ARMIES.get(minor, ()))
    t = _minor_counter(bd, std + res, "m_generic_army", minor, most=1)
    if t is None:
        return None, [_hard("4.2", f"{_cap(SEQ.label(minor))} has no army counter left (4.2, 12.8)")]
    where = NP.RESERVE_BOX[minor] if t in res else sid
    item = _item(args, space=where, counter=t, steps=steps, cost=steps, minor=minor,
                 text=f"{_minor_text(bd, t, minor)} ({steps} step{'s' if steps > 1 else ''}) in "
                      + ("its reserve box" if t in res else bd.place(sid)), verb=("Recruit", "recruited"))
    if minor == "poland":                                    # 22.5 (1)
        n = sum(1 for m in bd.markers if m.get("type") in std + res and m.get("space") != NP_BOX)
        lim = NP.poland_limit(ctl)
        if n + 1 > lim:
            out.append(_soft("22.5", f"Poland has {n} armies: at most the Polish spaces it controls and one more, {lim} (22.5)"))
    return item, out + (stacking_problems(bd, sid) if t not in res else []) + liberal_reforms_problems(bd)


def _minor_step(bd: Board, args: dict):
    """A step on a reduced army (12.2) or ship (12.4) of an allied minor."""
    group = "army" if args.get("kind") == "recruit" else "naval"
    sid, minor, out = _minor_of(bd, args)
    if minor is None:
        return None, out
    ctl, want = _minor_ctl(bd), args.get("counter")
    m = next((m for m in bd.at(sid) if bd.group(m) == group and ctl.unit_power(m) == minor
              and (m.get("face") or 0) == 1 and (want is None or m.get("type") == want)), None)
    if m is None:
        return None, [_hard("12.2", f"No reduced {'army' if group == 'army' else 'naval unit'} of {SEQ.label(minor)} in {bd.place(sid)}")]
    t = m["type"]
    army = group == "army"
    return _item(args, space=sid, counter=t, cost=1, minor=minor,
                 text=(f"a step on {_minor_text(bd, t, minor)}" if army else _minor_text(bd, t, minor)) + f" in {bd.place(sid)}",
                 verb=("Rebuild", "rebuilt") if army else ("Refit", "refitted")), out


def _minor_ec(bd: Board, args: dict):
    sid, minor, out = _minor_of(bd, args)
    if minor is None:
        return None, out
    ctl = _minor_ctl(bd)
    own = [t for t, pc in bd.pieces.items() if pc.get("group") == "ec" and pc.get("power") == minor]
    t = _minor_counter(bd, own, "m_generic_ec", minor, most=1)
    if t is None:
        return None, [_hard("12.8", f"{_cap(SEQ.label(minor))} has its Elite Corps, or none is left: a minor power has one (12.8)")]
    if not any(bd.group(m) == "army" and ctl.unit_power(m) == minor for m in bd.at(sid)):
        out.append(_soft("12.2", f"An Elite Corps is built with an army: {SEQ.label(minor)} has none in {bd.place(sid)} (12.2)"))
    return _item(args, space=sid, counter=t, cost=2, minor=minor, text=f"{_minor_text(bd, t, minor)} in {bd.place(sid)}",
                 verb=("Build", "built")), out


def _minor_ship(bd: Board, args: dict):
    sid, minor, out = _minor_of(bd, args)
    steps = _steps(args)
    if minor is None:
        return None, out
    if steps is None:
        return None, [_hard("12.4", "A fleet is built full (2 steps) or reduced (1)")]
    dn = args.get("what") == "minor_dreadnought"
    own = [t for t, pc in bd.pieces.items() if pc.get("group") == "naval" and pc.get("power") == minor and t.endswith("_dn") == dn]
    t = _minor_counter(bd, own, None if dn else "m_generic_sq", minor, most=1)
    if t is None:
        return None, [_hard("4.2", f"{_cap(SEQ.label(minor))} has no {'dreadnought' if dn else 'squadron'} counter left (4.2, 12.8)")]
    if dn and not EFF.active(bd.gv, "dreadnought"):
        out.append(_soft("12.4", "Dreadnoughts are built once Dreadnought (IE-099) is in force (12.4)"))
    item = _item(args, space=sid, counter=t, steps=steps, cost=(3 if dn else 2) - (0 if steps == 2 else 1), minor=minor,
                 text=f"{_minor_text(bd, t, minor)} ({'full' if steps == 2 else 'reduced'}) in {bd.place(sid)}", verb=("Build", "built"))
    return item, out + _port_home_problems(bd, sid, "a minor power's ships are built in a home space with a port") \
        + port_stack_problems(bd, sid)


def minor_candidates(bd: Board, sid: str) -> List[Tuple[str, dict]]:
    """The builds for the allied minor power that holds the space."""
    ctl = _minor_ctl(bd)
    minor = ctl.owner(sid)
    if minor not in bd.allies or minor in NOT_BUILT or not ctl.is_home(minor, sid) or ctl.controller(sid) != minor:
        return []
    out = [("recruit", {"what": "minor_army", "space": sid, "steps": n}) for n in (1, 2)]
    out.append(("recruit", {"what": "minor_ec", "space": sid}))
    for m in bd.at(sid):
        g = bd.group(m)
        if g in ("army", "naval") and ctl.unit_power(m) == minor and (m.get("face") or 0) == 1:
            out.append(("recruit", {"what": "minor_step", "space": sid, "counter": m["type"]}) if g == "army" else
                       ("fleet", {"what": "minor_refit", "space": sid, "counter": m["type"]}))
    if (bd.by_id.get(sid) or {}).get("ports"):
        out += [("fleet", {"what": w, "space": sid, "steps": n}) for w in ("minor_squadron", "minor_dreadnought") for n in (2, 1)]
    return out


def _fort_here(bd: Board, sid: str) -> Optional[dict]:
    return next((m for m in bd.at(sid) if bd.group(m) == "fort"), None)


def _fort_common(bd: Board, sid: str) -> List[dict]:
    sp = bd.by_id.get(sid) or {}
    out = []
    if sp.get("map") != "main":
        out.append(_soft("12.12", f"Forts are built only on the main map ({bd.place(sid)}, 12.12)"))
    if bd.ctl(sid) != bd.p:
        out.append(_soft("12.12", f"{_cap(bd.who)} does not control {bd.place(sid)}: a fort is built in a space "
                                  "you control (12.12, IE-R12)", reading=True))
    return out


def _fort(bd: Board, args: dict):
    sid = _space(bd, args.get("space"))
    if sid is None:
        return None, [_hard("12.12", "A fort is built in a space of the map")]
    try:
        level = int(args.get("level", 1))
    except (TypeError, ValueError):
        level = 0
    if level not in (1, 2):
        return None, [_hard("12.12", "A fort is built at level 1 or 2 (level 3 only by Impregnable, 12.12)")]
    if _fort_here(bd, sid):
        return None, [_hard("5.5.1", f"There is a fort in {bd.place(sid)} already: one a space (5.5.1); upgrade it")]
    if bd.pool_left("fort") <= 0:
        return None, [_hard("4.2", "No fort marker left (4.2)")]
    item = _item(args, space=sid, counter="fort", level=level, cost=level,
                 text=f"a level {level} fort in {bd.place(sid)}", verb=("Build", "built"))
    out = _fort_common(bd, sid)
    n = len(bd.forts_of())
    if n + 1 > FORTS_PER_PLAYER:
        out.append(_soft("12.12", f"{_cap(bd.who)} has {n} forts: {FORTS_PER_PLAYER} at most (12.12)"))
    return item, out


def _upgrade(bd: Board, args: dict):
    sid = _space(bd, args.get("space"))
    m = _fort_here(bd, sid) if sid else None
    if m is None or m.get("type") != "fort":
        return None, [_hard("12.12", f"No fort to upgrade in {bd.place(sid)}")]
    level = int(m.get("face") or 0) + 1
    item = _item(args, space=sid, counter="fort", level=level + 1, cost=1,
                 text=f"the fort in {bd.place(sid)} to level {level + 1}", verb=("Upgrade", "upgraded"))
    if level >= 2:          # shown, to say why: this action stops at level 2
        return item, [_hard("12.12", f"The fort in {bd.place(sid)} is level {level}: an upgrade takes a level 1 "
                                     "fort to level 2 (level 3 only by Impregnable, 12.12)")]
    return item, _fort_common(bd, sid)


def _ef_types(bd: Board) -> List[str]:
    return [t for t, pc in bd.pieces.items() if pc.get("group") == "ef" and pc.get("power") == bd.p]


def _ef_build(bd: Board, args: dict):
    sid = _space(bd, args.get("space"))
    if sid is None:
        return None, [_hard("12.10", "An EF is built in a space of the map")]
    t = f"{bd.p}_ef"
    if t not in bd.pieces or bd.pool_left(t) <= 0:
        return None, [_hard("4.2", f"{_cap(bd.who)} has no Expeditionary Force left in the pool (4.2)")]
    item = _item(args, space=sid, counter=t, cost=2, text=f"{bd.name(t)} in {bd.place(sid)}", verb=("Build", "built"))
    return item, ef_place_problems(bd, sid, build=True)


def _ef_move(bd: Board, args: dict):
    sid = _space(bd, args.get("space"))
    frm = args.get("from")
    if sid is None:
        return None, [_hard("12.10", "An EF moves to a space of the map")]
    want = args.get("counter")
    m = next((m for m in bd.at(frm) if bd.group(m) == "ef" and bd.power_of(m) == bd.p
              and (want is None or m.get("type") == want)), None) if isinstance(frm, str) else None
    if m is None:
        return None, [_hard("12.10", f"No Expeditionary Force of {bd.who} in {bd.place(frm)}")]
    if frm == sid:
        return None, [_hard("12.10", "The EF is there already")]
    t = m["type"]
    item = _item(args, space=sid, counter=t, **{"from": frm}, cost=1,
                 text=f"{bd.name(t)} from {bd.place(frm)} to {bd.place(sid)}", verb=("Move", "moved"))
    return item, ef_place_problems(bd, sid)


def _ef_rebuild(bd: Board, args: dict):
    """E-10 (5.1.5, 33.3). Reading: CASTLE does not know whether the counter was ever in
    play; it is rebuilt from the pool (open question in the design document)."""
    sid = _space(bd, args.get("space"))
    if sid is None:
        return None, [_hard("5.1.5", "It is rebuilt in a space of the map")]
    own = [t for t in _ef_types(bd) if t != f"{bd.p}_ef"]          # the elite colonial EF, the Zouaves
    t = args.get("counter") or next(iter(own), None)
    if not t or t not in own:
        return None, [_hard("5.1.5", f"{_cap(bd.who)} has no elite colonial EF")]
    if bd.pool_left(t) <= 0:
        return None, [_hard("5.1.5", f"{bd.name(t)} is on the map already")]
    item = _item(args, space=sid, counter=t, cost=1, text=f"{bd.name(t)} in {bd.place(sid)}", verb=("Rebuild", "rebuilt"))
    if t == "france_zouave":
        if sid != "algeria" or bd.ctl("algeria") != "france":
            return item, [_soft("33.3", "The Zouaves are rebuilt in Algeria, under French control (33.3)")]
        return item, []
    if bd.key_class(sid) != "colonial":
        return item, [_soft("5.1.5", f"The elite colonial EF is rebuilt in a colonial key {bd.who} controls "
                                     f"({bd.place(sid)} is not one, 5.1.5)")]
    return item, []


# ── the validator and the apply (actions.ACTIONS) ────────────────────────────

def problems(c, kind: str, args: dict) -> Tuple[Optional[dict], List[dict]]:
    """Everything wrong with this build: its own problems first (hard, then the rules),
    then the CP ledger's (sequence.spend_problems: no impulse of yours is hard; CP past
    the impulse's and the CP Chain's limits are the "cp" group's)."""
    bd = board_for(c)
    if bd is None:
        return None, [_hard("—", "The map is not in use in this game")]
    item, out = resolve(bd, kind, args)
    if item is None:
        return None, out
    st = c.st()
    from . import national as NAT
    h19 = NAT.build_in_war(c, kind, item)                    # H-19: a belligerent in its war's maneuver
    if h19:
        out.append(h19)
    elif (st or {}).get("war"):
        out.append(_soft("15.2", "A war is under way: its maneuver has only the wartime actions, no building (15.2)", reading=True))
    out += event_cp_problems(bd, st, kind, item)
    out += SEQ.spend_problems(st, c.power, kind, item["cost"])
    return item, out


def event_cp_problems(bd: Board, st: Optional[dict], kind: str, item: dict) -> List[dict]:
    """What the event that gave the impulse its CP allows (events.give_cp's limits): IE-010 one Elite Corps
    at most; IE-003 Indian army steps or an EF, in India or Bengal."""
    led = (SEQ.open_impulse(st) or {}).get("cp") or {}
    lim, out = led.get("limits") or {}, []
    name = ((SEQ.open_impulse(st) or {}).get("card") or {}).get("name") or "this event"
    if item.get("what") in ("ec", "minor_ec") and "ec" in lim:
        done = sum(1 for ln in led.get("lines") or [] if ln.get("what") in ("ec", "minor_ec"))
        if done >= int(lim["ec"]):
            out.append(_soft("9.0", f"The CP of {name} build {lim['ec']} Elite Corps at most (see the card)"))
    if lim.get("where") and item.get("space") not in lim["where"]:
        out.append(_soft("9.0", f"The CP of {name} are spent in {' or '.join(bd.place(s) for s in lim['where'])} (see the card)"))
    if lim.get("what") and item.get("what") not in lim["what"]:
        out.append(_soft("9.0", f"The CP of {name} do not pay this (see the card)"))
    if lim.get("indian") and kind == "recruit" and not bd.pc(item.get("counter")).get("indian"):
        out.append(_soft("9.0", f"The CP of {name} build Indian armies (see the card)"))
    return out


def why_not(kind: str) -> Callable:
    def fn(c, args: dict) -> List[dict]:
        return problems(c, kind, args)[1]
    return fn


def _apply_to(markers: list, bd: Board, item: dict, marks: bool = True) -> None:
    """In place: the counter on the map, as a hand would put it (ie-map.js)."""
    k, what, sid, t = item["kind"], item["what"], item["space"], item["counter"]

    def find(space, pred):
        return next(m for m in markers if m.get("space") == space and pred(m))
    if what in ("minor_army", "minor_ec", "minor_squadron", "minor_dreadnought"):
        m = next((m for m in markers if m.get("type") == t and m.get("space") == NP_BOX), None)
        if m is None:
            m = {"kind": "piece", "type": t}
            markers.append(m)
        m["space"] = sid
        m.pop("face", None)
        if item.get("steps") == 1:
            m["face"] = 1
        if not bd.pc(t).get("power"):
            m["minor"] = item["minor"]
        return
    if what in ("minor_step", "minor_refit"):
        find(sid, lambda m: m.get("type") == t and (m.get("face") or 0) == 1).pop("face")
        return
    if (k, what) in (("recruit", "army"), ("recruit", "reserve"), ("fleet", "squadron"), ("fleet", "dreadnought")):
        m = {"kind": "piece", "type": t, "space": sid}
        if item.get("steps") == 1:
            m["face"] = 1
        markers.append(m)
    elif (k, what) in (("recruit", "ec"), ("ef", "build"), ("ef", "rebuild")):
        markers.append({"kind": "piece", "type": t, "space": sid})
    elif (k, what) in (("recruit", "step"), ("recruit", "reserve_step"), ("fleet", "refit")):
        m = find(sid, lambda m: m.get("type") == t and (m.get("face") or 0) == 1)
        m.pop("face", None)
    elif (k, what) == ("fort", "build"):
        m = {"kind": "piece", "type": "fort", "space": sid}
        if item.get("level") == 2:
            m["face"] = 1
        markers.append(m)
    elif (k, what) == ("fort", "upgrade"):
        m = find(sid, lambda m: m.get("type") == "fort")
        m["face"] = 1
    elif (k, what) == ("ef", "move"):
        m = find(item["from"], lambda m: m.get("type") == t)
        m["space"] = sid
    else:                                           # resolve() knows no other
        raise ValueError("Unknown build action")
    if marks and k in ("recruit", "ef") and what in ("army", "ec", "build", "move", "rebuild"):
        # IE-4 (12.11): land units entering an uncontrolled space bring its pacification
        # marker; the last leaving takes it away (games/ie/move.py)
        from .move import pacification_marks
        item["notes"] = pacification_marks(markers, item.get("from"), sid)


def apply(kind: str) -> Callable:
    def fn(c, args: dict) -> dict:
        st = DB.sync(c.db, c.game, c.uid, c.uname)
        if st is None:
            raise ValueError("The sequence is off in this game")
        item, probs = problems(c, kind, args)
        hard = [p for p in probs if p["severity"] == "hard"]
        if item is None or hard:
            raise ValueError((hard or probs)[0]["msg"])
        bd = board_for(c)
        gv = dict(c.game.game_variables or {})
        markers = [copy.deepcopy(m) for m in gv["ie_markers"] if isinstance(m, dict)]
        _apply_to(markers, bd, item, marks=SEQ.auto(gv, "move"))
        gv["ie_markers"] = markers
        c.game.game_variables = gv
        flag_modified(c.game, "game_variables")
        c.db.flush()
        c.db.info.pop("ie_build_board", None)
        verb = item["verb"]
        st, line = SEQ.spend(st, c.power, kind, item["cost"], f"{verb[0]} {item['text']}")
        if ((SEQ.open_impulse(st) or {}).get("cp") or {}).get("limits"):
            line["what"] = item["what"]                       # the CP of an event count what they paid (its limits)
        DB.save(c.db, c.game, st)
        DB.log(c.db, c.game, c.uid, c.uname, f"ie_{kind}",
               {"faction": c.power, "kind": kind, "what": item["what"], "space": item["space"],
                "counter": item["counter"], "cp": item["cost"], "left": SEQ.cp_left(st),
                "text": f"{verb[1]} {item['text']}" + "".join(f"; {n}" for n in item.get("notes") or ()),
                **({"from": item["from"]} if item.get("from") else {})})
        return {"built": item["what"], "space": item["space"], "counter": item["counter"], "cp": item["cost"],
                "left": SEQ.cp_left(st)}
    return fn


LABEL = {"recruit": "Recruitment (12.2)", "fleet": "Fleet (12.4)", "fort": "Fort (12.12)",
         "ef": "Expeditionary force (12.10)"}


# ── the options: the impulse menu and the map's place panel ──────────────────

def _cand(bd: Board, kind: str, args: dict) -> Optional[Tuple[str, dict, str, int]]:
    item, _p = resolve(bd, kind, args)
    if item is None:
        return None
    args = dict(args, counter=item["counter"]) if item["counter"] != "fort" else args
    return kind, args, f"{item['verb'][0]} {item['text']}", item["cost"]


def candidates(bd: Board, place: Optional[str] = None) -> List[Tuple[str, dict, str, int]]:
    """The builds worth showing: at one place (the place panel: everything that could
    be built there, possible or not), or anywhere (the impulse menu: the power's own
    spaces). Every one goes through the validator before it is shown."""
    p = bd.p
    spaces = [place] if place else None
    out: List = []

    def add(kind, args):
        c = _cand(bd, kind, args)
        if c:
            out.append(c)

    def mine_or_home(sid):
        sp = bd.by_id[sid]
        return bd.ctl(sid) == p or sp.get("home") == p

    if place and place.endswith(".reserve") and place.startswith(f"pd.{p}."):
        for k in reserve_kinds(bd):
            for n in (1, 2):
                add("recruit", dict(k, what="reserve", steps=n))
        for m in bd.at(place):
            if bd.group(m) == "army" and bd.power_of(m) == p and (m.get("face") or 0) == 1:
                add("recruit", {"what": "reserve_step", "counter": m["type"]})
        return out
    if place and place in bd.seas:
        for m in bd.mine_at(place, "naval"):
            if (m.get("face") or 0) == 1:
                add("fleet", {"what": "refit", "space": place, "counter": m["type"]})
        return out
    if place and place not in bd.by_id:
        return out
    if spaces is None:
        spaces = [sid for sid in bd.by_id if mine_or_home(sid) or bd.mine_at(sid, "army") or bd.own_influence(sid)
                  or bd.friendly(sid)]
    home_keys = [s for s in spaces if bd.by_id[s].get("type") in KEYS and (bd.is_home(s) or place)
                 or (p == "uk" and s in INDIA)]
    for sid in home_keys:
        if place or (bd.is_home(sid) and bd.ctl(sid) == p) or (p == "uk" and sid in INDIA):
            for n in (1, 2):
                add("recruit", {"what": "army", "space": sid, "steps": n})
    for sid in spaces:
        for k, a in minor_candidates(bd, sid):
            add(k, a)
        seen = set()
        for m in bd.mine_at(sid, "army"):
            if (m.get("face") or 0) == 1 and m["type"] not in seen:
                seen.add(m["type"])
                add("recruit", {"what": "step", "space": sid, "counter": m["type"]})
        if place or bd.mine_at(sid, "army"):
            add("recruit", {"what": "ec", "space": sid})
        sp = bd.by_id[sid]
        if sp.get("ports") and (place or (sp.get("type") in KEYS and bd.is_home(sid) and bd.ctl(sid) == p)):
            for kind in ("squadron", "dreadnought"):
                for n in (2, 1):
                    add("fleet", {"what": kind, "space": sid, "steps": n})
        for m in bd.mine_at(sid, "naval"):
            if (m.get("face") or 0) == 1:
                add("fleet", {"what": "refit", "space": sid, "counter": m["type"]})
        fort = _fort_here(bd, sid)
        if fort is not None:
            if fort.get("type") == "fort" and (place or bd.ctl(sid) == p):
                add("fort", {"what": "upgrade", "space": sid})
        elif place or (sp.get("map") == "main" and bd.ctl(sid) == p):
            for lv in (1, 2):
                add("fort", {"what": "build", "space": sid, "level": lv})
        if place or bd.friendly(sid) or bd.own_influence(sid):
            add("ef", {"what": "build", "space": sid})
            for t in _ef_types(bd):
                if t != f"{p}_ef" and bd.pool_left(t) > 0 and (place or t != "france_zouave" or sid == "algeria"):
                    add("ef", {"what": "rebuild", "space": sid, "counter": t})
            for m in bd.markers:
                if bd.group(m) == "ef" and bd.power_of(m) == p and m.get("space") in bd.by_id and m.get("space") != sid:
                    add("ef", {"what": "move", "space": sid, "from": m["space"], "counter": m["type"]})
    if not place:
        for k in reserve_kinds(bd):
            for n in (1, 2):
                add("recruit", dict(k, what="reserve", steps=n))
        for m in bd.at(f"pd.{p}.reserve"):
            if bd.group(m) == "army" and bd.power_of(m) == p and (m.get("face") or 0) == 1:
                add("recruit", {"what": "reserve_step", "counter": m["type"]})
    # one option per distinct action
    uniq, keys = [], set()
    for k, a, lab, cost in out:
        key = (k, tuple(sorted((x, str(y)) for x, y in a.items())))
        if key not in keys:
            keys.add(key)
            uniq.append((k, a, lab, cost))
    return uniq


def menu_options(c, option: Callable) -> List[dict]:
    """The build options of the impulse menu. With an impulse of the power's under way:
    every build it may take (in "warn", with its warnings), and for each kind one it may
    not, to say why. Otherwise one per kind, to say why not now."""
    bd = board_for(c)
    if bd is None:
        return []
    st = c.st()
    o = SEQ.open_impulse(st)
    mine = bool(o and o.get("active") == c.power)
    out, refused = [], set()
    for kind, args, label, cost in candidates(bd):
        opt = option(c, kind, args, label, cp=cost, build=True)
        if opt["ok"] and mine:
            out.append(opt)
        elif kind not in refused:
            refused.add(kind)
            out.append(opt)
    return out


def place_options(c, place: str, option: Callable) -> List[dict]:
    """Everything the power could build at one place of the map, each with its cost
    and, when it cannot, why (the same verdict as the POST, P1)."""
    bd = board_for(c)
    if bd is None or not isinstance(place, str):
        return []
    from . import national as NAT
    return NAT.panel_build(c, [option(c, kind, args, label, cp=cost, build=True)
                               for kind, args, label, cost in candidates(bd, place)])

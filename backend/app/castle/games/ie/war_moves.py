"""Imperial Elegy, phase IE-5b: the war's maneuver (docs/CASTLE_IE_REGLAS_DISENO.md, IE-5,
part 5b; catalogue H-17 to H-31, I-13, I-16, I-18 to I-20, J-9, J-10). The war itself lives in
ie_seq["war"] (the contract shared with IE-5a: its stage, initiative, turn_of, budget, passed,
result); this module owns everything while the stage is "maneuver", and the end of the war.

The wartime impulses (15.0, H-17): in initiative order, each power whose turn it is takes one
war action for 1 CP of its war budget, or passes (only with a budget of 2 or less). A power
with no budget left passes by itself. Every power passing in a row ends the war (15.5).

The war actions, real server actions on the map, each with one validator (P1) in
actions.ACTIONS and one journal line:
  war_march    15.2.4 (H-23): land units of one space, 2 spaces along clear connections or 1
               along difficult or severe ones; never into enemy land units, an enemy fort or a
               neutral space; through empty enemy spaces; rebels stop the move. The power's
               allied minors move with it (15.4, H-27). Ending in an empty enemy space
               occupies it (15.3, H-26). Enemy ships in a port entered are displaced (19.11,
               J-9).
  war_rail     15.2.5 (H-24): ceil(industry / 2) armies (Italy's industry counts 1, 15.4.1),
               any distance through friendly spaces, never along a severe connection; an EC
               with an army goes free; ECs and EFs alone count as armies. Several stacks may
               go in one rail action until it is used up ("Done" ends it sooner).
  war_deploy   15.2.3 (H-22): half the industry (rounded up, at least 1, at most 3) reserve
               armies from the reserve box to a main-map space the power controls or occupies
               (never an ally's) with a land-only LoC.
  war_naval    15.2.1 (H-20): IE-4's naval move (its NMP and passages) that stops on entering a
               box with enemy units; an empty enemy naval base is occupied (its EFs alone are
               eliminated), after which the ships may go on to one adjacent box and stop. Ships
               that meet enemy ships fight: the naval battle starts by itself (J-10, also from
               the ports that may intercept, 19.1) where the game has "war" in ie_auto.
  war_battle   15.2.6 (H-25): IE's land battle (deck_engine, battle.py) from an adjacent
               space, or against rebels in the same space; with rebels and enemy units in a
               space, the enemy is fought first (21.4, I-16); from a naval box, an amphibious
               assault (19.10, I-18; into an empty port the armies simply land), the Eastern
               Mediterranean landing in the Dardanelles (3.4.1, I-19); Istanbul's fort counts in
               the Dardanelles while the Ottomans control both (3.4.1, I-20). A decisive win
               gives the units that advanced a free battle or one more space (18.8, I-13).
  war_jno      15.2.2 (H-21): a joint naval operations marker, 1 CP of the budget; the joint
               operation: war_extra.joint, without "war" the table's (the catalogue says only that
               leftover markers are removed and their CP lost at the end of the war).
  war_pass     15.0: pass the war impulse.
  war_done     the war action under way ends (a rail or naval move with stacks left, a
               deployment, or the decisive victory's extra not taken).
  war_end      15.5, 15.6 (H-30, H-31): a primary belligerent's capital occupied (subcapitals
               do not count before the Great War); every power passed; a surrender; a
               negotiated or white peace (offered by one primary belligerent, accepted by the
               other). Writes war["result"] and the stage "ended" (the peace is IE-5c's).

What the server does by itself is behind SEQ.auto(gv, "war"): the naval battles that start on
entering a box with enemies (J-10) and the displaced ships' battle (J-9), and the end of the
war (a capital taken, everybody passed). A game without it gets the same actions, and the
table starts those battles and ends the war with the same buttons.

Rules group "war" (off / warn / enforce, "warn" by default, not in DEFAULT_RULES). Hard: what
cannot physically be (no war in its maneuver, no such unit there, a battle being resolved,
not a power of the war). The moderator is never refused a soft rule.

Readings (READING in the code; the design document lists them):
  - a march's "2 spaces (clear)": both connections clear; a cross-map (xmap) or Trans-Siberian
    (tsrr) connection counts as a slow one; passing through an empty enemy space does not
    occupy it (IE-R25 open), and the units of one space march together, to one place;
  - an uncontrolled space nobody holds is entered when it has the power's influence or rebels
    (D-1, 12.15), as at peace; any other uncontrolled space is neutral;
  - rail never along a severe or cross-map connection, along the Trans-Siberian yes;
  - one war action an impulse: a unit that moved in it does not move again in it;
  - Italy's impulses are taken by the primary belligerent of its side (15.4.1; IE-R2 open);
  - the units of the attacker in the space after a decisive win are the ones that advanced;
  - the defending primary belligerent is asked whether it accepts the attacker's surrender.
With "hand" in ie_auto too, the opening battles, Rapid Deployment, the joint naval operation, the
displacements of 15.6 and 19.11 and that surrender are war_extra.py's.
"""
import copy
import math
from collections import Counter, deque
from typing import Callable, Dict, List, Optional, Tuple

from sqlalchemy.orm.attributes import flag_modified

from . import build as BUILD
from . import gw_order as ORDER
from . import gw_trench as TRENCH
from . import move as MOVE
from . import sequence as SEQ
from . import sequence_db as DB
from . import war_extra as EXTRA
from .control import PLAYERS, capital
from .relations import ENEMY, FRIEND, NEUTRAL, REBELS, SELF

GROUP = "war"
STAGE = "maneuver"
KINDS = ("war_march", "war_rail", "war_deploy", "war_naval", "war_battle", "war_jno", "war_pass", "war_done",
         "war_end")
LABEL = {"war_march": "March (15.2.4)", "war_rail": "Rail (15.2.5)", "war_deploy": "Deploy reserves (15.2.3)",
         "war_naval": "Naval move (15.2.1)", "war_battle": "Land battle (15.2.6)",
         "war_jno": "Joint naval operations (15.2.2)", "war_pass": "Pass the war impulse (15.0)",
         "war_done": "End the war action under way", "war_end": "End the war (15.5)"}
MOVES = ("war_march", "war_rail", "war_naval", "war_deploy")
LAND = MOVE.LAND
SLOW = ("difficult", "severe", "xmap", "tsrr")      # READING: xmap and tsrr count as slow for a march
NO_RAIL = ("severe", "xmap")                        # READING: the Trans-Siberian carries rail
ENDS = ("capital", "passes", "surrender", "negotiated", "white")
PASS_MAX = 2                                        # 15.0: pass only with a budget of 2 or less
AMPHIBIOUS_ARMIES = 2                               # 19.10: at most 2 armies from the same box
END_LABEL = {"capital": "a primary belligerent's capital is occupied", "passes": "every power has passed",
             "surrender": "a surrender", "negotiated": "a negotiated peace", "white": "a white peace"}


def _soft(rule: str, msg: str, reading: bool = False) -> dict:
    return SEQ.problem(rule, GROUP, msg, reading=reading)


def _hard(rule: str, msg: str) -> dict:
    return SEQ.problem(rule, GROUP, msg, hard=True)


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _who(p: Optional[str]) -> str:
    if ORDER.is_bonus(p):
        return ORDER.label(p)
    return SEQ.label(p) if p in PLAYERS else "the US" if p == "usa" else (p or "nobody").replace("_", " ").title()


# ── the war (the contract with IE-5a) ────────────────────────────────────────

from .war import current  # noqa: E402  the war under way: IE-5a's helper is the one source


def maneuver(gv: Optional[dict]) -> Optional[dict]:
    w = current(gv)
    return w if w and w.get("stage") == STAGE else None


def _whose(t: Optional[str]) -> str:
    return ORDER.label(t) if ORDER.is_bonus(t) else f"{_who(t)}'s war impulse"


def initiative(war: dict) -> List[str]:
    out = [p for p in war.get("initiative") or [] if isinstance(p, str)]
    return [p for p in out if p not in (war.get("knocked_out") or [])]


def budget(war: dict, p: Optional[str]) -> int:
    try:
        return int((war.get("budget") or {}).get(p) or 0)
    except (TypeError, ValueError):
        return 0


def sides(war: dict) -> Tuple[List[str], List[str]]:
    s = war.get("sides") if isinstance(war.get("sides"), dict) else {}
    a = [p for p in s.get("attacker") or [war.get("attacker")] if p]
    d = [p for p in s.get("defender") or [war.get("defender")] if p]
    return a, d


def primaries(war: dict) -> Tuple[Optional[str], Optional[str]]:
    """The primary belligerents: war["primary"] (a player that aids an attacked minor is the
    defender, 13.4, 14.1), else the two powers of the declaration."""
    a, d = sides(war)
    pr = war.get("primary") if isinstance(war.get("primary"), dict) else {}
    return (pr.get("attacker") or war.get("attacker") or (a[0] if a else None),
            pr.get("defender") or war.get("defender") or (d[0] if d else None))


def side_of(war: dict, p: Optional[str]) -> Optional[str]:
    a, d = sides(war)
    return "attacker" if p in a else "defender" if p in d else None


def actor_of(war: dict, p: Optional[str]) -> Optional[str]:
    """Who takes p's war impulses: p itself, or for a non-player in the initiative (Italy) the
    primary belligerent of its side (READING 15.4.1; IE-R2 open: 22.4 says the earliest of its
    side in the initiative)."""
    if p in PLAYERS or p is None:
        return p
    if war.get("kind") == "gw":                  # 30.1: never a power that surrendered
        a, d = sides(war)
        return next((q for q in (a if side_of(war, p) == "attacker" else d if side_of(war, p) == "defender" else [])
                     if q in PLAYERS and q not in (war.get("knocked_out") or [])), None)
    pa, pd = primaries(war)
    return pa if side_of(war, p) == "attacker" else pd if side_of(war, p) == "defender" else None


def all_passed(war: dict) -> bool:
    init = initiative(war)
    passed = set(war.get("passed") or [])
    return bool(init) and all(p in passed or budget(war, p) <= 0 for p in init)


def advance(war: dict) -> None:
    """The war impulse is over: the next power in initiative order with a budget (a power with
    none passes by itself); nobody when every power has passed (15.0)."""
    war["impulse"] = None
    if war.get("uk_free"):                       # 33.2: the free naval move came before the first war impulse
        war["turn_of"] = war.pop("uk_free").get("back")
        return
    cur = war.get("turn_of")
    x = war.get("gw_extra")                      # 27.1: the GW card's second action in the same impulse
    if x and x.get("power") == cur and not x.get("half"):
        x["half"] = True
        if budget(war, cur) > 0:
            return
    war.pop("gw_extra", None)
    for q, f in list((war.get("fresh") or {}).items()):       # IE-301, IE-302: until the active player's next impulse ends
        if f.get("by") == cur and f.get("no") != war.get("impulse_no"):
            war["fresh"].pop(q)
    if war.get("turn_of") == "germany":
        war.pop("ge_free", None)                 # 33.1: only during Germany's first impulse of the war
    if war.get("turn_of") in (war.get("rapid_free") or {}):
        war["rapid_free"].pop(war["turn_of"])    # IE-063: "during your first impulse"
    bonus = war.pop("bonus", None)               # 25.7.1: the order goes on after the bonus impulse
    init = initiative(war)
    if not init or all_passed(war):
        war["turn_of"] = None
        return
    if war.get("slots"):
        war["turn_of"] = ORDER.after(war, bonus or war.get("turn_of"))
        if war["turn_of"]:
            war["impulse_no"] = int(war.get("impulse_no") or 0) + 1
        return
    full = [p for p in war.get("initiative") or [] if isinstance(p, str)]
    cur = war.get("turn_of")
    start = full.index(cur) + 1 if cur in full else 0
    out = set(war.get("knocked_out") or [])
    for k in range(len(full)):
        p = full[(start + k) % len(full)]
        if p not in out and budget(war, p) > 0:
            war["turn_of"] = p
            war["impulse_no"] = int(war.get("impulse_no") or 0) + 1      # a war impulse begins (K-3, war_loose)
            return
    war["turn_of"] = None


def waiting(st: Optional[dict]) -> Optional[dict]:
    """Whom the table waits for while a war is in its maneuver (sequence.waiting asks it)."""
    war = (st or {}).get("war") if isinstance(st, dict) else None
    if not isinstance(war, dict) or war.get("stage") != STAGE:
        return None
    t = war.get("turn_of")
    if ORDER.is_bonus(t):
        return {"phase": SEQ.PHASE_LABEL["action"], "who": ORDER.takers(war, t),
                "what": f"{_cap(ORDER.label(t))}: one of its players acts, or all let it go (25.7.1)"}
    if t:
        a = actor_of(war, t) or "moderator"
        imp = war.get("impulse") or {}
        j = imp.get("joint")
        if j:
            return {"phase": SEQ.PHASE_LABEL["action"], "what": "The joint naval operation (15.2.2)",
                    "who": sorted({actor_of(war, p) or "moderator" for p in j["powers"] if p not in j["done"]}) or [a]}
        if war.get("uk_free"):
            return {"phase": SEQ.PHASE_LABEL["action"], "who": [a], "what": "The UK's free naval movement (Rapid Deployment, 33.2)"}
        what = (f"{_cap(_who(t))}'s war impulse (war budget {budget(war, t)}, 15.0)"
                + (": the decisive victory's extra (18.8)" if imp.get("extra") else ""))
        return {"phase": SEQ.PHASE_LABEL["action"], "who": [a], "what": what}
    return {"phase": SEQ.PHASE_LABEL["action"], "who": ["moderator"],
            "what": "Every power in the war has passed: the war ends (15.5)"}


# ── the map as the war reads it ──────────────────────────────────────────────

class WarWorld(MOVE.World):
    """IE-4's World (its control, relations, NMP and passages) with the wartime rules."""

    def __init__(self, gv: dict, power: str, turn: int, bd, war: dict):
        super().__init__(gv, power, turn, bd)
        self.war = war
        self.ours = {power} | self.rel.allied_minors(power)
        self.kind: Dict[tuple, str] = {}
        for e in self.b.raw.get("edges", []):
            self.kind[(e.get("a"), e.get("b"))] = self.kind[(e.get("b"), e.get("a"))] = e.get("kind") or "clear"
        self._march: Dict[tuple, tuple] = {}
        self._landloc = None

    def mine(self, i: int) -> bool:
        return self.ctl.unit_power(self.markers[i]) in self.ours           # 15.4: allied minors move with it

    def edge(self, a: str, b: str) -> Optional[str]:
        return self.kind.get((a, b))

    def enemies(self, where: str, groups: Optional[tuple] = None) -> List[dict]:
        return [u for u in self.rel.enemy_units(self.p, where) if groups is None or u["group"] in groups]

    def hostile_rebels(self, sid: str) -> bool:
        return any(u["power"] == REBELS or self.rel.rebel_unit(u, sid) for u in self.enemies(sid, LAND))

    def fort_at(self, sid: str) -> Tuple[int, Optional[str]]:
        """(level, where): the space's own fort, or Istanbul's in the Dardanelles while the
        Ottomans control both (3.4.1, I-20)."""
        from .battle import fort_level
        lvl = fort_level(self.markers, sid)
        if lvl:
            return lvl, sid
        if sid == "dardanelles" and "istanbul" in self.b.spaces and self.ctl.controller("istanbul") == "ottoman" \
                and self.ctl.controller("dardanelles") == "ottoman":
            lvl = fort_level(self.markers, "istanbul")
            if lvl:
                return lvl, "istanbul"
        return 0, None

    def enemy_fort(self, sid: str) -> bool:
        return bool(self.fort_at(sid)[0]) and self.rel.space_relation(self.p, sid) == ENEMY

    def stance(self, sid: str) -> str:
        return self.rel.space_relation(self.p, sid)

    # 15.2.4: where the power's land units may enter at war
    def land_problem(self, sid: str) -> Optional[str]:
        nm = self.name(sid)
        if (self.b.spaces.get(sid) or {}).get("outOfPlay") and not (
                sid == "the_south" and self.p == "usa" and TRENCH.on(self.gv)):        # 32.1: the US's own space
            return f"{nm} is out of play (3.4.5)"
        if any(m.get("type") == "trench_battle" and m.get("space") == sid for m in self.markers):
            return None                                          # 28.1.5: a trench battle is marched into and out of
        if self.enemies(sid, LAND):
            return f"{nm} holds enemy units: a march never enters them; attack with a land battle (15.2.4, 15.2.6)"
        if self.enemy_fort(sid):
            return f"{nm} has an enemy fort: a march never enters it; attack it with a land battle (15.2.4)"
        r = self.stance(sid)
        if r in (SELF, FRIEND, ENEMY):
            return None
        h = self.ctl.holder(sid)
        if h is not None:
            return f"{nm} is {_who(h)}'s, neutral in this war: a march never enters a neutral space (15.2.4)"
        if self.ctl.influence(sid) == self.p or self.ctl.in_rebellion(sid):
            return None                                          # READING: as at peace (D-1, 12.15)
        return (f"{nm} is uncontrolled and has no influence of yours: at war it is a neutral space, and a march "
                "never enters one (15.2.4)")

    def march_reach(self, frm: str, one: bool = False) -> Tuple[Dict[str, int], Dict[str, str]]:
        """({space: spaces marched}, {space refused: why}) from frm (15.2.4)."""
        key = (frm, one)
        if key in self._march:
            return self._march[key]
        dests: Dict[str, int] = {}
        refused: Dict[str, str] = {}
        for y in sorted(self.b.land.get(frm, ())):
            why = self.land_problem(y) or TRENCH.exit_problem(self, frm, y)
            if why:
                refused[y] = why
                continue
            dests[y] = 1
        for y in [y for y, n in sorted(dests.items()) if n == 1]:
            if one or self.edge(frm, y) in SLOW or self.ctl.in_rebellion(y):
                continue                                         # rebels stop the move (21.1)
            for z in sorted(self.b.land.get(y, ())):
                if z == frm or z in dests:
                    continue
                k = self.edge(y, z)
                if k in SLOW:
                    refused.setdefault(z, f"{self.name(z)} is two spaces away, through {self.name(y)} and a {k} "
                                          "connection: a march goes two spaces along clear connections, one along "
                                          "difficult or severe ones (15.2.4)")
                    continue
                why = self.land_problem(z) or TRENCH.exit_problem(self, y, z)
                if why:
                    refused.setdefault(z, why)
                    continue
                dests[z] = 2
        refused = {k: v for k, v in refused.items() if k not in dests and k != frm}
        self._march[key] = (dests, refused)
        return dests, refused

    def rail_reach(self, frm: str) -> Tuple[Dict[str, int], Dict[str, str]]:
        """15.2.5: through friendly spaces, never along a severe connection."""
        gone = _gone(self.gv)
        tb = TRENCH.marked(self.gv, self.markers)

        def ok(s):
            if gone and self.ctl.controller(s) in gone and not self.ctl.occupier(s):
                return False                                     # 30.1: an eliminated power's spaces, once occupied
            return self.rel.friendly_space(self.p, s) and not self.enemies(s, LAND)
        seen, q = {frm}, deque([frm])
        dests: Dict[str, int] = {}
        refused: Dict[str, str] = {}
        while q:
            x = q.popleft()
            for y in sorted(self.b.land.get(x, ())):
                if y in seen:
                    continue
                k = self.edge(x, y)
                if k in NO_RAIL:
                    refused.setdefault(y, f"Rail never goes along a {k} connection ({self.name(x)} to {self.name(y)}, "
                                          "15.2.5)")
                    continue
                if not ok(y) and y in tb and x not in tb:            # 28.1.5: into a trench battle, no further
                    seen.add(y)
                    dests[y] = 1
                    continue
                if not ok(y):
                    refused.setdefault(y, f"{self.name(y)} was controlled by a power out of the war: nobody goes by rail "
                                          "through it until it is occupied (30.1)" if gone and self.ctl.controller(y) in gone
                                          and not self.ctl.occupier(y) else
                                          f"{self.name(y)} is not a friendly space: rail goes only through friendly "
                                          "spaces (15.2.5)")
                    continue
                seen.add(y)
                dests[y] = 1
                q.append(y)
        return dests, {k: v for k, v in refused.items() if k not in dests and k != frm}

    def land_loc(self) -> set:
        """The spaces a land-only LoC reaches (15.2.3): from the power's supply sources, by
        land, through friendly spaces."""
        if self._landloc is None:
            from .loc import Loc
            src = {s for s in Loc(self.rel, self.p, "army").sources if s in self.b.spaces}
            seen, q = set(src), deque(src)
            while q:
                x = q.popleft()
                for y in self.b.land.get(x, ()):
                    if y not in seen and self.rel.friendly_space(self.p, y):
                        seen.add(y)
                        q.append(y)
            self._landloc = seen
        return self._landloc

    def _steps(self, x: str, leg: bool):
        # 15.2.1: a naval move stops on entering a box with enemy units
        if x in self.b.seas and x != self._from and self.enemies(x):
            return
        yield from MOVE.World._steps(self, x, leg)

    def european(self, box: str) -> bool:
        return bool((self.b.seas.get(box) or {}).get("european"))

    def european_place(self, x: str) -> bool:
        """A European box, or a port on one."""
        return self.european(x) if x in self.b.seas else any(self.european(z) for z in self.b.ports(x, self.ctl.suez_built))

    def sea_reaches(self, frm: str, to: str, shut: set) -> bool:
        """Whether a naval move gets from frm to `to` within its NMP without passing through the
        boxes in shut (open passages only)."""
        self._from = frm
        seen, q = {}, deque([(frm, False, 0)])
        while q:
            x, leg, n = q.popleft()
            if x == to:
                return True
            if x in shut or seen.get((x, leg), 99) <= n:
                continue
            seen[(x, leg)] = n
            for y, dc, nleg, edge in self._steps(x, leg):
                if n + dc <= MOVE.NMP and not (edge is not None and self._gate(*edge)):
                    q.append((y, nleg, n + dc))
        return False

    def attacked_from(self, frm: str, to: str) -> str:
        """19.7: the place next to `to` on the shortest open way from frm: where the attackers came from, so
        where they retreat."""
        self._from = frm
        seen, q = {(frm, False)}, deque([(frm, False, 0, frm)])
        while q:
            x, leg, n, prev = q.popleft()
            if x == to:
                return prev
            for y, dc, nleg, edge in self._steps(x, leg):
                if n + dc <= MOVE.NMP and (y, nleg) not in seen and not (edge is not None and self._gate(*edge)):
                    seen.add((y, nleg))
                    q.append((y, nleg, n + dc, x))
        return frm

    def port_problem(self, sid: str, land: bool = False) -> Optional[str]:
        """Where ships may end at war: a friendly port; an enemy one to attack its ships, or
        an empty enemy naval base (15.2.1)."""
        nm = self.name(sid)
        r = self.stance(sid)
        if r in (SELF, FRIEND):
            return None
        if r == ENEMY:
            if self.enemies(sid, ("naval",)):
                return None
            if land and sid in TRENCH.marked(self.gv, self.markers):
                return None                                      # 28.1.5: a land unit goes by sea into its trench battle
            if (self.b.spaces.get(sid) or {}).get("type") == "navalbase" and \
                    all(u["group"] == "ef" for u in self.enemies(sid)):
                return None
            return (f"{nm} is an enemy port: ships enter it only to attack the ships there (19.0) or to occupy an "
                    "empty naval base (15.2.1)")
        h = self.ctl.holder(sid)
        if h is not None:
            return f"{nm} is {_who(h)}'s, neutral in this war: ships enter friendly ports (15.2.1)"
        if self.ctl.influence(sid) == self.p:
            return None
        return f"{nm} is uncontrolled and has no influence of yours: ships enter friendly ports (15.2.1)"


def world(c, power: Optional[str] = None, st: Optional[dict] = None) -> Optional[WarWorld]:
    gv = c.gv
    ms = gv.get("ie_markers")
    if not MOVE.map_on(gv):
        return None
    power = power or c.power
    war = current(gv) or {}
    cache = c.db.info.get("ie_war_world")
    if cache and cache[0] is gv and cache[1] is ms and cache[2] == power:
        return cache[3]
    w = WarWorld(gv, power, c.game.current_turn or 1, BUILD.board_for(c), war)
    c.db.info["ie_war_world"] = (gv, ms, power, w)
    return w


def _forget(c) -> None:
    c.db.info.pop("ie_war_world", None)
    MOVE._forget(c)


def _industry(w: WarWorld, p: str) -> int:
    from . import end_phase as EP
    if p == "italy":
        return 1                                                  # 15.4.1: Italy's industry counts 1
    return EP._at(EP._one(w.markers, f"{p}_industry")) or 0


def rail_capacity(w: WarWorld, p: str) -> int:
    return max(0, math.ceil(_industry(w, p) / 2))


def deploy_capacity(w: WarWorld, p: str, war: Optional[dict] = None) -> int:
    """15.2.3; Rapid Mobilization (IE-063): "an extra reserve army (to a maximum of three)"."""
    return max(1, min(3, max(1, math.ceil(_industry(w, p) / 2)) + (1 if p in ((war or {}).get("rapid") or []) else 0)))


def free_deploy(war: dict, p: str) -> Optional[str]:
    """The free deployment p still has, in its first impulse of the war: Superior Staff Work (33.1) or
    Rapid Mobilization (IE-063): the key of the war it is in."""
    if p == "germany" and isinstance(war.get("ge_free"), dict):
        return "ge_free"
    return "rapid_free" if isinstance((war.get("rapid_free") or {}).get(p), dict) else None


def _free_used(war: dict, p: str, key: str, n: Optional[int] = None) -> int:
    """How many armies that free deployment has taken; with n, noted."""
    d = war["ge_free"] if key == "ge_free" else war["rapid_free"][p]
    if n is not None:
        d["used"] = n
    return int(d.get("used") or 0)


def _rail_count(w: WarWorld, units: List[int]) -> int:
    g = Counter(w.group(w.markers[i].get("type")) for i in units)
    return g["army"] + g["ef"] + (g["ec"] if not g["army"] else 0)


# ── the frame of every war action ────────────────────────────────────────────

def _frame(c, args: dict, st: Optional[dict]) -> Tuple[Optional[dict], Optional[str], List[dict]]:
    """(the war, the power acting, problems): a war in its maneuver, no battle under way, a
    power of the war (or Italy, for its side's primary belligerent)."""
    war = (st or {}).get("war") if isinstance(st, dict) else None
    if not isinstance(war, dict) or war.get("stage") != STAGE:
        return None, None, [_hard("15.0", "No war is in its maneuver now (15.0)")]
    gv = c.gv
    if gv.get("ie_battle") or gv.get("ie_naval"):
        return war, None, [_hard("18.1", "A battle is being resolved: it is finished first (18.1, 19.0)")]
    from .war import war_choices
    if EXTRA.on(gv, war) and war_choices(st):
        return war, None, [_hard("15.0", "A choice of the war waits: it is answered first")]
    who = args.get("for") or c.power
    out: List[dict] = []
    if who != c.power:
        if who in PLAYERS or who not in initiative(war):
            return war, None, [_hard("15.4.1", "A power acts for itself; only Italy's war impulses are taken for it "
                                               "(15.4.1)")]
        if actor_of(war, who) != c.power:
            out.append(_soft("IE-R2", f"{_cap(_who(who))}'s war impulses are taken by {_who(actor_of(war, who))} "
                                      "(15.4.1; IE-R2 open: 22.4 says the earliest of its side in the initiative)", reading=True))
    if side_of(war, who) is None and who not in initiative(war):
        return war, None, [_hard("15.0", f"{_cap(_who(who))} is not in this war")]
    if who in (war.get("knocked_out") or []):
        out.append(_soft("15.6", f"{_cap(_who(who))} has been knocked out of the war (15.6)"))
    return war, who, out


# READING (questions 62 and 63): the refusals of a place that rest on our reading of the map at war
# (a cross-map or Trans-Siberian connection slow for a march, or not carrying rail; an uncontrolled
# space without the power's influence neutral) only warn, even in "enforce".
_READING_WHY = ("uncontrolled and has no influence", "xmap connection", "tsrr connection")


def _many(war: dict) -> bool:
    """IE-R23 (question 57): the initiative of a war of three or more powers is our reading; the
    Great War's turn order is its own (25.7, gw_db.py)."""
    return war.get("kind") != "gw" and len(initiative(war)) > 2


def _reading_why(why: Optional[str]) -> bool:
    return any(k in (why or "") for k in _READING_WHY)


def _within(w, frm: str, to: str, n: int) -> bool:
    """Whether to is at most n land connections from frm, whatever the connections and whoever
    holds the spaces between: beyond that a march never reaches it, under any reading."""
    seen, edge = {frm}, {frm}
    for _ in range(n):
        edge = {y for x in edge for y in w.b.land.get(x, ())} - seen
        seen |= edge
    return to in seen


def _impulse(war: dict, who: str, cost: int) -> List[dict]:
    """A new war impulse: whose it is, one action an impulse, the budget (15.0, 14.3)."""
    out: List[dict] = []
    if not cost:
        return out
    t = war.get("turn_of")
    order = ", ".join(_who(p) for p in initiative(war))
    if t is None:
        out.append(_soft("15.5", "Every power in the war has passed: the war is over (15.5)"))
    elif t != who and not ORDER.may_take(war, who):
        out.append(_soft("15.0", f"It is {_whose(t)}, not yours (15.0: the war's impulses go in "
                                 f"initiative order: {order})", reading=_many(war)))
    imp = war.get("impulse") or {}
    if imp.get("power") == who:
        out.append(_soft("15.0", f"Your war action ({LABEL.get(imp.get('kind'), imp.get('kind'))}) is under way: one "
                                 "action an impulse (15.0); end it first"))
    elif imp.get("power"):
        out.append(_soft("15.0", f"{_cap(_who(imp['power']))}'s war action is still under way (15.0)"))
    if budget(war, who) < cost:
        out.append(_soft("15.0", f"{_cap(_who(who))} has no war budget left (14.3, 15.0)"))
    return out


def _under_way(war: dict, who: str, kind: str) -> Optional[dict]:
    imp = war.get("impulse") or {}
    if kind == "war_naval" and EXTRA.joint(war, who):
        return EXTRA.joint_under(copy.deepcopy(war), who)
    if imp.get("joint"):
        return None
    return imp if imp.get("power") == who and imp.get("kind") == kind and not imp.get("extra") else None


def _extra(war: dict, who: str) -> Optional[dict]:
    """I-13 (18.8): the decisive victory's extra, waiting for its power."""
    imp = war.get("impulse") or {}
    return imp.get("extra") if imp.get("power") == who and imp.get("extra") else None


def _picks(args: dict) -> Optional[List[str]]:
    return MOVE._picks(args)


def _arrival(w: WarWorld, frm: str, to: str, units: List[int]) -> List[dict]:
    out: List[dict] = []
    groups = [w.group(w.markers[i].get("type")) for i in units]
    armies = groups.count("army")
    if to in w.b.spaces:
        if armies and (w.b.spaces[to] or {}).get("type") == "navalbase":
            out.append(_soft("3.2.8", f"Armies never enter naval bases ({w.name(to)}, 3.2.8)"))
        if armies and w.bd is not None:
            out += [dict(p, group=GROUP) for p in BUILD.stacking_problems(w.bd, to, add=armies)]
    if "ec" in groups and not armies and not any(w.group(w.markers[i].get("type")) == "army" for i in w.units_at(to)):
        out.append(_soft("5.1.3", f"An Elite Corps ends its move with an army: none of yours in {w.name(to)} (5.1.3)"))
    left = [i for i in w.units_at(frm) if i not in units]
    if any(w.group(w.markers[i].get("type")) == "ec" for i in left) and \
            not any(w.group(w.markers[i].get("type")) == "army" for i in left):
        out.append(_soft("5.1.3", f"The Elite Corps left in {w.name(frm)} without an army is eliminated (5.1.3)", reading=True))
    return out


def _units(w: WarWorld, frm, args) -> Tuple[Optional[List[int]], Optional[List[str]], Optional[dict]]:
    picks = _picks(args)
    if picks is None:
        return None, None, _hard("15.2", "Choose the units that move")
    units, why = MOVE._resolve_units(w, frm, picks)
    if units is None:
        return None, None, _hard("15.2", why)
    return units, picks, None


def _what(w: WarWorld, units: List[int]) -> str:
    names = Counter(w.unit_name(w.markers[i].get("type")) for i in units)
    return ", ".join(f"{n}{f' ×{k}' if k > 1 else ''}" for n, k in names.items())


# ── each action's problems: (item, problems) ─────────────────────────────────

def _march(c, w: WarWorld, war: dict, who: str, args: dict) -> Tuple[Optional[dict], List[dict]]:
    frm, to = args.get("from"), args.get("to")
    if frm in w.b.seas:
        return None, [_hard("15.2.4", "Units at sea go ashore with a naval move to a friendly port or an amphibious "
                                      "assault (15.2.1, 19.10)")]
    if frm not in w.b.spaces:
        return None, [_hard("15.2.4", "March from a space of the map")]
    units, picks, bad = _units(w, frm, args)
    if bad:
        return None, [bad]
    if any(w.group(w.markers[i].get("type")) == "naval" for i in units):
        return None, [_hard("15.2.4", "A march moves land units: ships move with a naval move (15.2.1)")]
    if to not in w.b.spaces:
        return None, [_hard("15.2.4", "March to a land space of the map (15.2.4)")]
    if to == frm:
        return None, [_hard("15.2.4", f"The units are in {w.name(frm)} already")]
    out: List[dict] = []
    ex = _extra(war, who)
    if ex:
        cost = 0
        if frm != ex.get("space") or Counter(picks) - Counter(ex.get("units") or []):
            out.append(_soft("18.8", f"The decisive victory's extra is for the units that advanced into "
                                     f"{w.name(ex.get('space'))}: one more space or a free battle (18.8)", reading=True))
        dests, refused = w.march_reach(frm, one=True)
    else:
        cost = 1
        dests, refused = w.march_reach(frm)
    if to in refused:
        out.append(_soft("15.2.4", refused[to], reading=_reading_why(refused[to])))
    elif to not in dests:
        out.append(_soft("15.2.4", f"{w.name(to)} is beyond a march from {w.name(frm)}: "
                                   + ("the decisive victory's extra is one space (18.8)" if ex else
                                      "two spaces along clear connections, one along difficult or severe ones "
                                      "(15.2.4)"), reading=_within(w, frm, to, 1 if ex else 2)))
    out += _arrival(w, frm, to, units)
    out += _impulse(war, who, cost)
    ships = [u for u in w.enemies(to, ("naval",))]
    item = {"kind": "war_march", "power": who, "from": frm, "to": to, "picks": picks, "units": units, "cost": cost,
            "extra": bool(ex), "displace": len(ships),
            "text": f"marched {_what(w, units)} from {w.name(frm)} to {w.name(to)}"
                    + (" (the decisive victory's extra space, 18.8)" if ex else "")}
    return item, out


def _rail(c, w: WarWorld, war: dict, who: str, args: dict) -> Tuple[Optional[dict], List[dict]]:
    frm, to = args.get("from"), args.get("to")
    if frm not in w.b.spaces:
        return None, [_hard("15.2.5", "Rail from a land space of the map")]
    units, picks, bad = _units(w, frm, args)
    if bad:
        return None, [bad]
    if any(w.group(w.markers[i].get("type")) == "naval" for i in units):
        return None, [_hard("15.2.5", "Rail moves land units (15.2.5)")]
    if to not in w.b.spaces:
        return None, [_hard("15.2.5", "Rail to a land space of the map (15.2.5)")]
    if to == frm:
        return None, [_hard("15.2.5", f"The units are in {w.name(frm)} already")]
    out: List[dict] = []
    um = _under_way(war, who, "war_rail")
    cost = 0 if um else 1
    used = int((um or {}).get("used") or 0)
    if um:
        moved = Counter((t, s) for t, s in um.get("moved") or [])
        if any(moved[(t, frm)] for t in picks):
            out.append(_soft("15.0", "A unit that moved in this rail action does not move again in it: one war action "
                                     "an impulse (15.0)", reading=True))
    if _extra(war, who):
        out.append(_soft("18.8", "The decisive victory's extra is one more space or a free battle, not a rail move "
                                 "(18.8): end it first", reading=True))
    n = _rail_count(w, units)
    cap = rail_capacity(w, who)
    if used + n > cap:
        out.append(_soft("15.2.5", f"Rail moves {cap} arm{'y' if cap == 1 else 'ies'} an action (half the industry, "
                                   f"rounded up; ECs with an army free, 15.2.5): this makes {used + n}", reading=who == "russia"))
    dests, refused = w.rail_reach(frm)
    if to in refused:
        out.append(_soft("15.2.5", refused[to], reading=_reading_why(refused[to])))
    elif to not in dests:
        out.append(_soft("15.2.5", f"No rail route from {w.name(frm)} to {w.name(to)} through friendly spaces "
                                   "(15.2.5)", reading=True))
    out += _arrival(w, frm, to, units)
    out += _impulse(war, who, cost)
    item = {"kind": "war_rail", "power": who, "from": frm, "to": to, "picks": picks, "units": units, "cost": cost,
            "count": n, "cap": cap, "used": used,
            "text": f"railed {_what(w, units)} from {w.name(frm)} to {w.name(to)}"
                    + (" (the same rail action)" if not cost else "")}
    return item, out


def _deploy(c, w: WarWorld, war: dict, who: str, args: dict) -> Tuple[Optional[dict], List[dict]]:
    frm = args.get("from") or f"pd.{who}.reserve"
    to = args.get("to")
    if frm != f"pd.{who}.reserve":
        return None, [_hard("15.2.3", "Reserves are deployed from the power's own reserve box (15.2.3)")]
    units, picks, bad = _units(w, frm, args)
    if bad:
        return None, [_hard("15.2.3", f"No such reserve army in {_who(who)}'s reserve box")] if units is None and \
            _picks(args) is not None else [bad]
    if to not in w.b.spaces:
        return None, [_hard("15.2.3", "Deploy reserves to a land space of the map (15.2.3)")]
    out: List[dict] = []
    um = _under_way(war, who, "war_deploy")
    cost = 0 if um else 1
    used = int((um or {}).get("used") or 0)
    if _extra(war, who):
        out.append(_soft("18.8", "The decisive victory's extra is one more space or a free battle (18.8): end it "
                                 "first", reading=True))
    cap = deploy_capacity(w, who, war)
    fk = free_deploy(war, who) if not um else None
    free = fk is not None and not _extra(war, who)
    if free:                                     # 33.1 Superior Staff Work: besides its impulse's own action
        cost, used = 0, _free_used(war, who, fk)
    if used + len(units) > cap:
        out.append(_soft("15.2.3", f"{_cap(_who(who))} deploys {cap} reserve arm{'y' if cap == 1 else 'ies'} an action "
                                   f"(half the industry, rounded up, at least 1 and at most 3; 15.2.3): this makes "
                                   f"{used + len(units)}"))
    nm = w.name(to)
    holder = w.ctl.holder(to)
    if holder != who:
        if holder is not None and w.rel.relation(who, holder) == FRIEND:
            out.append(_soft("15.2.3", f"{nm} is {_who(holder)}'s: reserves deploy to your own controlled or occupied "
                                       "spaces, never an ally's (15.2.3)"))
        else:
            out.append(_soft("15.2.3", f"{nm} is not a space you control or occupy (15.2.3)"))
    if (w.b.spaces.get(to) or {}).get("map") != "main":
        out.append(_soft("15.2.3", f"{nm} is not on the main map: reserves deploy there only (15.2.3)"))
    if to not in w.land_loc():
        out.append(_soft("15.2.3", f"{nm} traces no LoC by land: reserves deploy to a space with a land-only LoC "
                                   "(15.2.3)", reading=True))
    out += _arrival(w, frm, to, units)
    if free and war.get("turn_of") != who:
        out.append(_soft("15.0", f"It is {_who(war.get('turn_of'))}'s war impulse, not yours (15.0): the free deployment "
                                 f"is taken in {_who(who)}'s first one ({'33.1' if fk == 'ge_free' else 'Rapid Mobilization'})",
                         reading=_many(war)))
    out += _impulse(war, who, cost)
    item = {"kind": "war_deploy", "power": who, "from": frm, "to": to, "picks": picks, "units": units, "cost": cost,
            "cap": cap, "used": used, "free": free, **({"free_key": fk} if free else {}),
            "text": f"deployed {_what(w, units)} from the reserve box to {nm}"
                    + (" (free, besides the impulse's action: "
                       + ("Superior Staff Work, 33.1)" if fk == "ge_free" else "Rapid Mobilization)") if free else
                       " (the same deployment)" if not cost else "")}
    return item, out


def _enemy_powers(w: WarWorld, where: str) -> List[str]:
    """The players (or their minors' players) of the enemy ships there, for a naval battle."""
    from .naval import owner
    ms = w.markers
    out = set()
    for u in w.enemies(where, ("naval",)):
        out.add(owner(ms, u["power"]) or u["power"])
    return sorted(p for p in out if p)


def _interceptors(w: WarWorld, box: str) -> List[str]:
    """19.1: enemy players with ships in ports on the box (they may intercept)."""
    out = set()
    for sid in w.box_ports.get(box, []):
        out |= set(_enemy_powers(w, sid))
    return sorted(out)


def _on_the_way(w: WarWorld, frm: str, to: str, at: str) -> List[dict]:
    """19.1: a fleet that enters a box joined to a port with enemy ships may be intercepted there,
    also where it only passes through. The server rolls an interception where a move stops, so a
    move that cannot go round such a box stops in it first and then goes on (the same action,
    its NMP counted from where it began). at: where the units are now (a stop made already)."""
    risky = {z for z in w.b.seas if z not in (frm, to, at) and _interceptors(w, z)}
    if not risky or at != frm or w.sea_reaches(frm, to, risky):
        return []
    first = next((z for z in sorted(risky) if w.sea_reaches(frm, to, risky - {z})), None)
    names = w.name(first) if first else " and the ".join(w.name(z) for z in sorted(risky) if w.sea_reaches(frm, z, set()))
    who = sorted({p for z in ([first] if first else sorted(risky)) for p in _interceptors(w, z)})
    return [_soft("19.1", f"The way from {w.name(frm)} to {w.name(to)} passes through the {names}, where "
                          f"{', '.join(_who(p) for p in who)} may intercept from port (19.1): move there first; if the "
                          "way is still open the same naval move goes on from there")]


def _naval(c, w: WarWorld, war: dict, who: str, args: dict) -> Tuple[Optional[dict], List[dict]]:
    frm, to = args.get("from"), args.get("to")
    if not w.is_place(frm):
        return None, [_hard("15.2.1", "Move from a space or a naval box of the map")]
    units, picks, bad = _units(w, frm, args)
    if bad:
        return None, [bad]
    if not w.is_place(to):
        return None, [_hard("15.2.1", "Move to a space or a naval box of the map")]
    if to == frm:
        return None, [_hard("15.2.1", f"The units are in {w.name(frm)} already")]
    groups = [w.group(w.markers[i].get("type")) for i in units]
    land_n = sum(1 for g in groups if g in LAND)
    if "naval" not in groups and land_n > MOVE.LAND_PER_NAVAL_MOVE:
        return None, [_hard("15.2.1", "A naval move moves naval units, with one land unit at most, escorted or not (12.3, 15.2.1)")]
    out: List[dict] = []
    if "naval" not in groups and w.enemies(to, ("naval",)):
        out.append(_soft("19.61", f"A land unit caught alone at sea is eliminated (19.61): there are enemy naval units in {w.name(to)}"))
    um = _under_way(war, who, "war_naval")
    cost = 0 if um else 1
    hop = (um or {}).get("hop") or {}
    hopping = bool(um and hop.get("base") == frm and not (Counter(picks) - Counter(hop.get("units") or [])))
    # 19.1: the same move going on after a stop in a box on the way: counted from where it began
    began = {((um or {}).get("route") or {}).get(f"{t}|{frm}") for t in picks}
    origin = next(iter(began)) if len(began) == 1 and not hopping else None
    halt = ((um or {}).get("halt") or {}).get(frm)
    onward = False                                          # 19.8: a decisive victory: on through European waters
    if origin and halt:
        next_port = to in w.b.spaces and to in w.box_ports.get(frm, [])
        onward = halt == "decisive" and not next_port and w.european(frm) and w.european_place(to)
        if halt == "avoided":
            out.append(_soft("19.2", f"An enemy force avoided battle in {w.name(frm)}: the attacking force moves no further "
                                     "(19.2)"))
        elif not next_port and not onward:
            out.append(_soft("19.8", f"These units won a decisive victory in {w.name(frm)}: they go on through European "
                                     "waters only, or into an adjacent friendly port (19.1, 19.8)") if halt == "decisive" else
                       _soft("19.8", f"These units fought a naval battle in {w.name(frm)}: after a battle won they may only "
                                     "enter an adjacent friendly port (19.1, 19.8)"))
    if um and not hopping and not origin:
        moved = Counter((t, s) for t, s in um.get("moved") or [])
        if any(moved[(t, frm)] for t in picks):
            out.append(_soft("15.0", "A unit that moved in this naval move does not move again in it: one war action "
                                     "an impulse (15.0)", reading=True))
    if _extra(war, who):
        out.append(_soft("18.8", "The decisive victory's extra is one more space or a free battle (18.8): end it "
                                 "first", reading=True))
    if (EXTRA.joint(war, who) or {}).get("after") and halt not in ("fought", "decisive"):
        out.append(_soft("15.2.1", "The joint operation's battles are fought: only the ships that won one still move, into an "
                                   "adjacent friendly port (15.2.1, 19.8)", reading=True))
    landing = EXTRA.uk_landing(w, war, to, land_n)
    if landing:
        out.append(landing)
    if int((um or {}).get("land") or 0) + (0 if hopping or origin else land_n) > MOVE.LAND_PER_NAVAL_MOVE:
        out.append(_soft("12.3", f"A naval move carries {MOVE.LAND_PER_NAVAL_MOVE} land unit (12.3), not "
                                 f"{int((um or {}).get('land') or 0) + land_n}"))
    if hopping:
        if to not in w.b.ports(frm, w.ctl.suez_built):
            out.append(_soft("15.2.1", f"From the naval base it occupied the ships go on to one adjacent box and stop "
                                       f"(15.2.1): {w.name(to)} is not one"))
    else:
        start = origin if origin and origin != to and not onward else frm
        costs = w.sea_costs(start, strict=True)
        if to in costs and costs[to][0] <= MOVE.NMP:
            out += _on_the_way(w, start, to, frm)
        else:
            loose = w.sea_costs(start, strict=False)
            if to in loose and loose[to][0] <= MOVE.NMP:
                from . import passage as PASS
                for g in loose[to][1]:
                    out.append(_hard(PASS.PASSAGES[g["passage"]]["rule"], g["msg"]) if g["hard"] else
                               _soft(PASS.PASSAGES[g["passage"]]["rule"], g["msg"], reading=True))
            else:
                k = min([x[0] for x in (costs.get(to), loose.get(to)) if x] or [None]) \
                    if (costs.get(to) or loose.get(to)) else None
                if k is None:
                    held = [z for z in w.b.ports(to, w.ctl.suez_built) if z != start and w.enemies(z)]
                    if held:                                         # by sea it is, but not past the enemy
                        return None, [_hard("15.2.1", f"Ships stop on entering a box with enemy units (15.2.1): {w.name(to)} "
                                                      f"is beyond {w.name(held[0])}")]
                    return None, [_hard("15.2.1", f"Naval units go to a naval box or a port: {w.name(to)} is not "
                                                  f"reachable by sea from {w.name(frm)}")]
                out.append(_soft("15.2.1", f"{w.name(to)} is {k} NMP away, or beyond a box with enemy units: a naval "
                                           f"move gives each unit {MOVE.NMP} NMP and stops on entering a box with "
                                           "enemy units (12.3, 15.2.1)", reading=w.from_outside(start)))
    if to in w.b.spaces:
        why = w.port_problem(to, bool(land_n))
        if why:
            out.append(_soft("15.2.1", why, reading=_reading_why(why)))
        ships = len(w.bd.naval_at(to)) if w.bd is not None else 0
        if w.enemies(to, ("naval",)) and groups.count("naval") > BUILD.PORT_STACK:
            out.append(_soft("5.5.4", f"A port is attacked with {BUILD.PORT_STACK} naval units at most (5.5.4)"))
        elif not w.enemies(to, ("naval",)) and ships + groups.count("naval") > BUILD.PORT_STACK:
            out.append(_soft("5.5.4", f"{ships + groups.count('naval')} naval units in the port of {w.name(to)}: a port "
                                      f"holds {BUILD.PORT_STACK} (5.5.4)"))
    out += _impulse(war, who, cost)
    base = "naval" in groups and to in w.b.spaces and (w.b.spaces[to] or {}).get("type") == "navalbase" and w.stance(to) == ENEMY \
        and all(u["group"] == "ef" for u in w.enemies(to))
    battle = _enemy_powers(w, to) if (to in w.b.spaces or w.enemies(to)) else []
    if to in w.b.seas and not battle:
        battle = _interceptors(w, to)
    item = {"kind": "war_naval", "power": who, "from": frm, "to": to, "picks": picks, "units": units, "cost": cost,
            "land": 0 if hopping or origin else land_n, "hop": hopping, "base": base, "battle": battle,
            "origin": origin,
            "text": f"moved {_what(w, units)} by sea from {w.name(frm)} to {w.name(to)}"
                    + (" (the same naval move)" if not cost else "")}
    return item, out


def _battle(c, w: WarWorld, war: dict, who: str, args: dict) -> Tuple[Optional[dict], List[dict]]:
    frm, to = args.get("from"), args.get("to")
    if to not in w.b.spaces:
        return None, [_hard("15.2.6", "Attack a land space of the map (15.2.6)")]
    out: List[dict] = []
    amph = frm in w.b.seas
    nm, fnm = w.name(to), w.name(frm)
    defenders = w.enemies(to, LAND)
    lvl, fort_where = w.fort_at(to)
    fort = bool(lvl) and w.stance(to) == ENEMY
    flags = {"amphibious": amph, "enemy_only": False, "fort_from": fort_where if fort and fort_where != to else None}
    armies: List[int] = []
    if amph:
        if frm not in w.b.ports(to, w.ctl.suez_built):
            if to == "istanbul" and frm == "east_med":
                return None, [_hard("3.4.1", "Istanbul is no port on the Eastern Mediterranean: a landing from it goes "
                                             "ashore in the Dardanelles first (3.4.1)")]
            return None, [_hard("19.10", f"{nm} is not a port on the {fnm}: an amphibious assault goes from a box into "
                                         "a port on it (19.10)")]
        armies = w.units_at(frm, ("army",))
        if not armies:
            return None, [_hard("19.10", f"No army of yours at sea in the {fnm}: an amphibious assault is made by "
                                         "armies (19.10)")]
        if len(armies) > AMPHIBIOUS_ARMIES:
            out.append(_soft("19.10", f"At most {AMPHIBIOUS_ARMIES} armies from the same box assault (19.10): hold "
                                      "back the others in the declaration"))
        mine_ships = len(w.units_at(frm, ("naval",)))
        theirs = len(w.enemies(to, ("naval",)))
        if theirs and mine_ships < 2 * theirs:
            out.append(_soft("19.10", f"An amphibious assault needs twice the defender's naval units in the port: "
                                      f"{mine_ships} against {theirs} (19.10)"))
        if not defenders and not fort and w.stance(to) not in (ENEMY,):
            why = w.land_problem(to)
            if why:
                out.append(_soft("19.10", why, reading=_reading_why(why)))
    else:
        if frm not in w.b.spaces:
            return None, [_hard("15.2.6", "Attack from a land space of the map, or from a naval box (19.10)")]
        if not w.units_at(frm, LAND):
            return None, [_hard("15.2.6", "The attacking space must contain a unit of yours (15.2.6)")]
        if to == frm and TRENCH.inside(w, frm):
            flags["inside"] = True                             # 28.1.2: a trench battle, fought within its space
        elif to == frm:
            if not w.hostile_rebels(frm):
                return None, [_hard("15.2.6", "A battle within one space is only against rebels there (12.16, 15.2.6)")]
            if [u for u in w.enemies(frm, LAND) if not w.rel.rebel_unit(u, frm) and u["power"] != REBELS]:
                out.append(_soft("21.4", f"There are rebels and enemy units in {nm}: the enemy is fought first (21.4)"))
        else:
            if w.edge(frm, to) is None:
                return None, [_hard("15.2.6", "The defending space must be adjacent to the attacking one (15.2.6)")]
            if not defenders and not fort:
                others = [u for u in w.ctl.units(to) if u["group"] in LAND and u["power"] not in w.ours]
                if others:
                    p = others[0]["power"]
                    out.append(_soft("15.2.6", f"{_cap(_who(p))}'s units in {nm} are not your enemies in this war "
                                               "(15.2.6)"))
                elif lvl:
                    out.append(_soft("15.2.6", f"The fort in {nm} is not an enemy's (15.2.6)"))
                else:
                    return None, [_hard("15.2.6", "There are no units or fort to attack there")]
            rebels = [u for u in defenders if w.rel.rebel_unit(u, to) or u["power"] == REBELS]
            if rebels and len(rebels) < len(defenders):
                flags["enemy_only"] = True                         # 21.4: the enemy first (I-16)
    ex = _extra(war, who)
    if ex:
        cost = 0
        if amph or frm != ex.get("space"):
            out.append(_soft("18.8", f"The decisive victory's free battle is fought by the units that advanced into "
                                     f"{w.name(ex.get('space'))} (18.8)", reading=True))
    else:
        cost = 1
        out += _impulse(war, who, cost)
    if (war.get("impulse") or {}).get("power") == who and (war.get("impulse") or {}).get("kind") in MOVES:
        pass                                                         # said by _impulse
    land_only = amph and not defenders and not fort
    item = {"kind": "war_battle", "power": who, "from": frm, "to": to, "cost": cost, "extra": bool(ex),
            "land_only": land_only, "armies": armies[:AMPHIBIOUS_ARMIES], **flags,
            "text": (f"landed from the {fnm} in {nm}, an empty port (19.10)" if land_only else
                     f"attacked in the trench battle in {nm} (28.1.2)" if flags.get("inside") else
                     f"{'an amphibious assault from the ' + fnm if amph else 'attacked from ' + fnm} on {nm}"
                     + (" (the enemy first, the rebels apart: 21.4)" if flags["enemy_only"] else "")
                     + (f" (the fort in {w.name(flags['fort_from'])} counts: 3.4.1)" if flags["fort_from"] else "")
                     + (" (the decisive victory's free battle, 18.8)" if ex else ""))}
    return item, out


def _simple(c, w, war: dict, who: str, kind: str, args: dict) -> Tuple[Optional[dict], List[dict]]:
    out: List[dict] = []
    imp = war.get("impulse") or {}
    if kind == "war_pass":
        t = war.get("turn_of")
        free = ORDER.may_take(war, who)              # 25.7.1: a bonus impulse is let go at any budget
        if t != who and not free:
            out.append(_soft("15.0", "Every power in the war has passed (15.5)" if t is None else
                                     f"It is {_whose(t)}, not yours (15.0)", reading=t is not None and _many(war)))
        if imp.get("power"):
            out.append(_soft("15.0", "A war action is under way: end it first (15.0)"))
        if budget(war, who) > PASS_MAX and not free and not war.get("bonus") and not (war.get("gw_extra") or {}).get("half"):
            out.append(_soft("15.0", f"A power passes its war impulse only with a war budget of {PASS_MAX} or less: "
                                     f"{_who(who)} has {budget(war, who)} (15.0; IE-R24 open: with no legal action)", reading=True))
        return {"kind": kind, "power": who, "cost": 0,
                "text": "let the bonus impulse go (25.7.1)" if free else "passed the war impulse"}, out
    if kind == "war_done" and EXTRA.joint(war, who):
        return {"kind": kind, "power": who, "cost": 0, "text": "finished its moves in the joint naval operation (15.2.2)"}, out
    if kind == "war_done":
        if imp.get("power") != who or imp.get("battle") or imp.get("joint"):
            return None, [_hard("15.0", "No war action of yours is under way")]
        return {"kind": kind, "power": who, "cost": 0,
                "text": ("let the decisive victory's extra go (18.8)" if imp.get("extra") else
                         f"ended the {LABEL.get(imp.get('kind'), 'war action')}")}, out
    if kind == "war_jno":
        if _extra(war, who):
            out.append(_soft("18.8", "The decisive victory's extra is one more space or a free battle (18.8)", reading=True))
        out += _impulse(war, who, 1)
        if not EXTRA.auto(c.gv, war):
            return {"kind": kind, "power": who, "cost": 1,
                    "text": "placed a joint naval operations marker (15.2.2; the joint operation is the table's)"}, out
        mates = EXTRA.joint_mates(war, who)
        return {"kind": kind, "power": who, "cost": 1, "mates": mates,
                "text": "placed a joint naval operations marker (15.2.2): an ally of its side who takes this action "
                        "after it moves its ships together with it" if not mates else "took a joint naval operation (15.2.2)"}, out
    return None, [_hard("15.0", "Unknown war action")]


def capitals(w: WarWorld, war: dict) -> Tuple[Optional[dict], List[dict]]:
    """15.5, 15.6: (a primary belligerent's capital occupied by an enemy, or None; the other
    players of the war whose capital is occupied: knocked out). Subcapitals do not count
    before the Great War."""
    pa, pd = primaries(war)
    a, d = sides(war)
    taken, knocked = None, []
    auto = EXTRA.on(w.gv, war)
    for p in [x for x in a + d if x in PLAYERS or (x == "italy" and auto)]:
        cap = "rome" if p == "italy" else capital(w.ctl, p, w.gv)
        occ = w.ctl.occupier(cap) if cap else None
        if not occ or w.rel.relation(p, occ) != ENEMY:
            continue
        row = {"power": p, "capital": cap, "by": occ}
        if p in (pa, pd):
            taken = taken or row
        elif p not in (war.get("knocked_out") or []):
            knocked.append(row)
    return taken, knocked


def _end(c, w: WarWorld, war: dict, who: str, args: dict) -> Tuple[Optional[dict], List[dict]]:
    how = args.get("how")
    if how not in ENDS:
        return None, [_hard("15.5", "How does the war end: capital, passes, surrender, negotiated or white (15.5)")]
    pa, pd = primaries(war)
    out: List[dict] = []
    item = {"kind": "war_end", "power": who, "how": how, "cost": 0, "ends": True, "offer": False}
    if how == "capital":
        taken, _k = capitals(w, war)
        if not taken:
            out.append(_soft("15.5", "No primary belligerent's capital is occupied by an enemy (15.5; subcapitals do "
                                     "not count before the Great War)"))
        else:
            item["capital"] = taken
    elif how == "passes":
        if not all_passed(war):
            out.append(_soft("15.5", "Not every power in the war has passed in a row (15.0, 15.5)"))
    else:
        if who not in (pa, pd):
            out.append(_soft("15.5", f"Only a primary belligerent ({_who(pa)} or {_who(pd)}) {'surrenders' if how == 'surrender' else 'makes peace'} "
                                     "(15.5)"))
        if how == "surrender":
            if (war.get("impulse") or {}).get("power"):
                out.append(_soft("15.5", "A surrender comes at the start or the end of an impulse, not during a war "
                                         "action (15.5)"))
        else:
            off = war.get("offer") or {}
            deal = None
            if how == "negotiated":
                deal, bad = _deal(args, c.gv)
                if bad:
                    return None, [bad]
            same = off.get("how") == how and off.get("by") not in (None, who) and \
                (deal is None or deal == (off.get("deal") or {}))
            item["offer"] = not same and not c.moderator
            item["ends"] = not item["offer"]
            if how == "negotiated":
                # H-32: a negotiated peace is binding: its terms are the offer's when accepted as made
                item["deal"] = deal if deal is not None else (off.get("deal") if same else None) or \
                    {"winner": None, "options": 0, "terms": ""}
    deal = item.get("deal") or {}
    item["text"] = (f"offered {'a negotiated' if how == 'negotiated' else 'a white'} peace (15.5)" if item["offer"] else
                    f"the war ends: {END_LABEL[how]} (15.5)") + (_deal_text(deal, c.gv) if how == "negotiated" else "")
    return item, out


def _deal(args: dict, gv: Optional[dict] = None) -> Tuple[Optional[dict], Optional[dict]]:
    """A negotiated peace's terms (15.5, H-32 "binding"): the side that takes treaty options
    (or none), how many (0 to 2, as a major victory), and the rest in words. None: not given
    (an acceptance of the offer as made)."""
    if not any(k in args for k in ("winner", "options", "terms")):
        return None, None
    win = args.get("winner") or None
    if win not in (None, "attacker", "defender"):
        return None, _hard("15.5", "The side that takes treaty options is the attacker's, the defender's or none")
    try:
        n = int(args.get("options") or 0)
    except (TypeError, ValueError):
        n = -1
    if not 0 <= n <= 2:
        return None, _hard("16.1", "A negotiated peace gives 0 to 2 treaty options (16.1)")
    if n and not win:
        return None, _hard("16.1", "Name the side that takes the treaty options")
    terms = str(args.get("terms") or "").strip()[:300]
    out = {"winner": win, "options": n if win else 0, "terms": terms}
    if args.get("picks"):                       # 16.1.4: the treaty options agreed, by name
        from . import war_settle as SETTLE
        bad = SETTLE.deal_problem(gv or {}, win, args["picks"])
        if bad:
            return None, _hard("16.1", bad)
        out.update(picks=list(args["picks"]), options=max(out["options"], len(args["picks"])))
    return out, None


def _deal_text(deal: dict, gv: Optional[dict] = None) -> str:
    if not deal:
        return ""
    win, n, terms = deal.get("winner"), int(deal.get("options") or 0), deal.get("terms") or ""
    return ((f": {n} treaty option{'s' if n != 1 else ''} for the {win}'s side" if win and n else ": no treaty option")
            + _deal_picks(deal, gv)
            + (f"; terms: {terms}" if terms else ""))


def _deal_picks(deal: dict, gv: Optional[dict]) -> str:
    from . import war_settle as SETTLE
    return SETTLE.deal_text(gv or {}, deal)


def problems(c, kind: str, args: dict, st: Optional[dict] = None) -> Tuple[Optional[dict], List[dict]]:
    args = args or {}
    st = st if st is not None else c.st()
    if not MOVE.map_on(c.gv):
        return None, [_hard("—", "The map is not in use in this game")]
    war, who, out = _frame(c, args, st)
    if who is None:
        return None, out
    w = world(c, who)
    fn = {"war_march": _march, "war_rail": _rail, "war_deploy": _deploy, "war_naval": _naval,
          "war_battle": _battle, "war_end": _end}.get(kind)
    if fn is not None:
        item, probs = fn(c, w, war, who, args)
    else:
        item, probs = _simple(c, w, war, who, kind, args)
    if war.get("kind") == "gw":                     # IE-7: the Great War's own rules (gw_db.py)
        from . import gw_db as GW
        probs = GW.gw_problems(c, w, war, who, kind, args) + probs
    # whose turn it is and the budget come first: the reason a player reads (15.0)
    probs = sorted(probs, key=lambda p: p["rule"] not in ("15.0", "15.5"))
    return item, out + probs


def why_not(kind: str) -> Callable:
    def fn(c, args: dict) -> List[dict]:
        return problems(c, kind, args)[1]
    return fn


# ── applying ─────────────────────────────────────────────────────────────────

def _save_markers(c, markers: list) -> None:
    gv = dict(c.game.game_variables or {})
    gv["ie_markers"] = markers
    c.game.game_variables = gv
    flag_modified(c.game, "game_variables")
    c.db.flush()
    _forget(c)


def _fresh(c) -> Tuple[dict, dict]:
    st = DB.sync(c.db, c.game, c.uid, c.uname)
    if st is None:                                  # IE-7: the GW's Maneuver Step (the sequence stands still)
        from . import gw_db as GW
        st = GW.war_state(c.game)
    if st is None:
        raise ValueError("The sequence is off in this game")
    st = copy.deepcopy(st)
    return st, st.get("war") or {}


def _checked(c, kind: str, args: dict) -> Tuple[dict, dict, dict]:
    st, war = _fresh(c)
    item, probs = problems(c, kind, args, st)
    hard = [p for p in probs if p["severity"] == "hard"]
    if item is None or hard:
        raise ValueError((hard or probs)[0]["msg"])
    return st, war, item


def _open(war: dict, item: dict, kind: str) -> dict:
    """The war impulse that this action starts (cost 1) or continues (cost 0)."""
    who = item["power"]
    if item["cost"]:
        if ORDER.may_take(war, who):
            war["bonus"] = war["turn_of"]    # 25.7.1: this player acts in the bonus impulse
        war.setdefault("budget", {})[who] = budget(war, who) - item["cost"]
        war["impulse"] = {"power": who, "kind": kind, "moved": [], "used": 0, "land": 0}
        war["passed"] = []
        war["turn_of"] = who                 # out of turn (accepted in "warn"): the order goes on after it
        if (war.get("gw_extra") or {}).get("power") == who:
            war["gw_extra"].setdefault("done", []).append(kind + (f":{item['what']}" if item.get("what") else ""))
    return war["impulse"]


def _gone(gv: dict) -> set:
    """30.1: the players eliminated from the Great War (with "gw" in ie_auto)."""
    if not (gv.get("great_war") and SEQ.auto(gv, "gw")):
        return set()
    from .gw_out import out_of_game
    return out_of_game(gv) & set(PLAYERS)


def occupy(markers: list, power: str, sid: str, gv: dict) -> List[str]:
    """15.3 (H-26), in place: the last power alone in a space occupies it, an enemy space
    only; its own or a friend's space it frees of an enemy's occupation. Not while hostile
    rebels are there (21.4, I-16). Returns what it did."""
    from .relations import relations
    if power not in PLAYERS:
        return []
    rel = relations(gv, markers)
    b, ctl = rel.board, rel.ctl
    if sid not in b.spaces:
        return []
    here = [u for u in ctl.units(sid) if u["group"] in ("army", "ec", "ef")]
    if not here or any(rel.relation(power, u["power"] or "", space=sid) not in (SELF, FRIEND) for u in here):
        return []
    if any(u["power"] != power for u in here if u["group"] == "army") and \
            not any(u["power"] == power for u in here if u["group"] == "army"):
        return []
    nm = (b.spaces[sid] or {}).get("name") or sid
    occ = ctl.occupier(sid)
    base = ctl.controller(sid)
    out = []
    if occ == power:
        return []
    dead = base != power and base in _gone(gv)                    # 30.1: a former ally occupies its spaces too
    if base is not None and rel.relation(power, base) in (SELF, FRIEND) and not (dead and occ is None):
        if occ is not None:
            for m in [m for m in markers if m.get("space") == sid and b.group(m) == "occupied"]:
                markers.remove(m)
            out.append(f"{nm} freed of {_who(occ)}'s occupation (15.3)")
        return out
    if base is None and occ is None:
        return []                                                 # nobody's space: nothing to occupy
    if occ is not None and rel.relation(power, occ) != ENEMY:
        return []
    if base is not None and rel.relation(power, base) != ENEMY and occ is None and not dead:
        return []
    for m in [m for m in markers if m.get("space") == sid and b.group(m) == "occupied"]:
        markers.remove(m)
    markers.append({"kind": "piece", "type": f"{power}_occupied", "space": sid})
    out.append(f"{nm} occupied by {_who(power)} (15.3)")
    return out


def _log(c, kind: str, item: dict, war: dict, notes: List[str], **extra) -> str:
    who = item["power"]
    text = item["text"] + ("; " + "; ".join(notes) if notes else "")
    DB.log(c.db, c.game, c.uid, c.uname, kind,
           dict({"faction": who, "action": item["kind"], "cp": item.get("cost", 0), "budget": budget(war, who),
                 "next": war.get("turn_of"), "text": text}, **extra))
    return text


def _after(c, st: dict, war: dict, notes: List[str]) -> None:
    from . import national as NAT                   # 33.3 Paris, 33.2.2 India: before the war may end and its markers go
    NAT.city_of_light(c.db, c.game, c.uid, c.uname)
    NAT.india_at_war(c.db, c.game, c.uid, c.uname)
    _after_action(c, st, war, notes)


def _after_action(c, st: dict, war: dict, notes: List[str]) -> None:
    """After any war action: the capitals (15.5, 15.6) and everybody passed (15.5). With
    "war" in ie_auto the server ends the war; else the journal says so and war_end does it."""
    if war.get("kind") == "gw":                     # IE-7: the GW's surrenders and the end of its step
        from . import gw_db as GW
        GW.after_action(c, war, notes)
        return
    gv = c.game.game_variables or {}
    w = WarWorld(gv, war.get("attacker") or c.power, c.game.current_turn or 1, None, war)
    taken, knocked = capitals(w, war)
    auto = SEQ.auto(gv, "war")
    for k in knocked:
        war.setdefault("knocked_out", []).append(k["power"])
        notes.append(f"{_cap(_who(k['power']))}'s capital {w.name(k['capital'])} is occupied: {_who(k['power'])} is "
                     "knocked out of the war (15.6)")
        notes += _knockout_displace(c, w, war, k["power"], auto)
        if war.get("turn_of") == k["power"]:
            advance(war)
    how = "capital" if taken else "passes" if war.get("turn_of") is None and all_passed(war) else None
    if how and auto:
        _finish(c, w, war, how, None, taken)
        notes.append(f"the war ends: {END_LABEL[how]} (15.5)")
    elif how:
        notes.append(f"the war is over: {END_LABEL[how]} (15.5); end it from the war's menu")


def _knockout_displace(c, w: WarWorld, war: dict, p: str, auto: bool) -> List[str]:
    """15.6: the knocked-out power's allies' units in its territory displace (5.7)."""
    if EXTRA.on(c.game.game_variables or {}, war):
        return EXTRA.knockout(c, w, war, p)
    from . import loc as LOC
    out = []
    mates = [q for q in (sides(war)[0] if side_of(war, p) == "attacker" else sides(war)[1]) if q != p]
    markers = copy.deepcopy(w.markers)
    moved = False
    for sid in sorted(s for s in w.b.spaces if w.ctl.is_home(p, s)):
        for q in mates:
            if not any(u["power"] == q for u in w.ctl.units(sid)):
                continue
            d = LOC.displacement(w.rel, q, sid)
            land = d.get("land") or {}
            if auto and land.get("auto"):
                for i in land["units"]:
                    markers[i]["space"] = land["auto"]
                moved = True
                out.append(f"{_who(q)}'s units in {w.name(sid)} displaced to {w.name(land['auto'])} (5.7)")
            else:
                out.append(f"{_who(q)}'s units in {w.name(sid)} displace (5.7): the table moves them (P3)")
    if moved:
        _save_markers(c, markers)
    return out


def _finish(c, w: WarWorld, war: dict, how: str, by: Optional[str], taken: Optional[dict] = None,
            deal: Optional[dict] = None) -> None:
    """H-30: the war's result, and the stage "ended" (IE-5c makes the peace). A negotiated
    peace's deal (winner, options, terms) is what 5c reads (war.victory)."""
    pa, pd = primaries(war)
    winner = (deal or {}).get("winner") if how == "negotiated" else None
    if how == "capital" and taken:
        winner = "defender" if side_of(war, taken["power"]) == "attacker" else "attacker"
    elif how == "surrender" and by:
        winner = "defender" if side_of(war, by) == "attacker" else "attacker"
    occupied: Dict[str, List[str]] = {}
    for m in w.markers:
        if w.group(m.get("type")) == "occupied" and m.get("space") in w.b.spaces:
            occupied.setdefault((w.pc(m.get("type")) or {}).get("power") or "?", []).append(m["space"])
    war["result"] = {"how": how, "by": by, "winner": winner,
                     "winner_power": (pa if winner == "attacker" else pd if winner == "defender" else None),
                     "loser_power": (pd if winner == "attacker" else pa if winner == "defender" else None),
                     "capital": taken, "occupied": {k: sorted(v) for k, v in occupied.items()},
                     "knocked_out": list(war.get("knocked_out") or []),
                     "jno_lost": {k: v for k, v in (war.get("jno") or {}).items() if v},   # H-21: their CP lost
                     "turn": c.game.current_turn or 1}
    if how == "negotiated":
        war["result"].update(options=int((deal or {}).get("options") or 0), terms=(deal or {}).get("terms") or "",
                             **({"picks": list(deal["picks"])} if (deal or {}).get("picks") else {}))
    war["jno"] = {}
    war.pop("j9", None)
    war["stage"] = "ended"
    war["turn_of"] = None
    war["impulse"] = None
    war.pop("offer", None)


def _store(c, st: dict, war: dict) -> None:
    st = copy.deepcopy(DB.get(c.game) or st)
    st["war"] = war
    DB.save(c.db, c.game, st)


def _apply_move(c, kind: str, args: dict) -> dict:
    st, war, item = _checked(c, kind, args)
    w = world(c, item["power"])
    markers = [copy.deepcopy(m) for m in w.markers]
    for i in item["units"]:
        markers[i]["space"] = item["to"]
        if kind == "war_deploy":
            markers[i]["reserve"] = True             # 17.0 (H-40): home at the demobilization (war.py _demob)
    types = [markers[i]["type"] for i in item["units"]]       # before a counter that goes shifts the others
    gv = c.game.game_variables or {}
    notes: List[str] = []
    to, frm, who = item["to"], item["from"], item["power"]
    if kind != "war_naval" or to in w.b.spaces:
        notes += MOVE.pacification_marks(markers, frm if frm in w.b.spaces else None, to, w.b)
    if kind == "war_naval" and item["base"]:
        # 15.2.1: an empty enemy naval base is occupied; its EFs alone are eliminated
        efs = [i for i, m in enumerate(markers) if m.get("space") == to and w.group(m.get("type")) == "ef"
               and w.rel.relation(who, w.ctl.unit_power(m) or "") == ENEMY]
        if efs:
            notes.append(f"{len(efs)} enemy EF{'s' if len(efs) > 1 else ''} in {w.name(to)} eliminated (15.2.1)")
            markers = [m for i, m in enumerate(markers) if i not in set(efs)]
        if who in PLAYERS:
            markers = [m for m in markers if not (m.get("space") == to and w.group(m.get("type")) == "occupied")]
            markers.append({"kind": "piece", "type": f"{who}_occupied", "space": to})
            notes.append(f"{w.name(to)} occupied (15.2.1)")
    elif kind == "war_naval" and to in w.b.seas and not w.enemies(to, ("naval",)):
        lost = {u["i"] for u in w.enemies(to, LAND)}            # 19.61 (2): land units caught alone at sea
        if lost:
            notes.append(f"{len(lost)} enemy land unit{'s' if len(lost) > 1 else ''} caught alone in the {w.name(to)}, with no "
                         "naval unit: eliminated (19.61)")
            markers = [m for i, m in enumerate(markers) if i not in lost]
    elif kind in ("war_march", "war_rail", "war_deploy"):
        if (w.b.spaces.get(to) or {}).get("type") == "key" and w.stance(to) == ENEMY:
            _attacked(war, who)                      # IE-308: an empty enemy key occupied counts
        notes += occupy(markers, who, to, dict(gv, ie_markers=markers))
    displaced = []
    if kind == "war_march" and item["displace"]:
        # 19.11 (J-9): enemy ships in a port entered are displaced
        ships = [i for i, m in enumerate(markers) if m.get("space") == to and w.group(m.get("type")) == "naval"
                 and w.rel.relation(who, w.ctl.unit_power(m) or "") == ENEMY]
        box = (w.b.ports(to, w.ctl.suez_built) or [None])[0]
        if box and ships and EXTRA.on(gv, war):
            box = EXTRA.displace_ships(c, war, w.rel, to, [{"power": w.ctl.unit_power(markers[i])} for i in ships])
            if box is None:
                notes.append(f"the enemy ships in {w.name(to)} are displaced (19.11): their owner says to which box")
                ships = []
        if box and ships and not SEQ.auto(gv, "war"):
            # 19.11: the table moves them and fights from the box (the free naval battle, war_loose)
            owners = {w.ctl.unit_power(markers[i]) for i in ships}
            actors = sorted({p if p in PLAYERS else next((q for q in PLAYERS if p in w.rel.allied_minors(q)), None)
                             for p in owners} - {None})
            war.setdefault("j9", []).append({"port": to, "box": box, "actors": actors})
        if SEQ.auto(gv, "war") and box:
            for i in ships:
                markers[i]["space"] = box
            displaced = [w.ctl.unit_power(markers[i]) for i in ships]
            if ships:
                notes.append(f"the enemy ships in {w.name(to)} displaced to the {w.name(box)} (19.11)")
        elif ships:
            notes.append(f"the enemy ships in {w.name(to)} are displaced to an adjacent box (19.11): the table moves "
                         "them")
    _save_markers(c, markers)
    if item.get("free"):
        fk = item["free_key"]
        n = _free_used(war, who, fk, _free_used(war, who, fk) + len(item["units"]))
        if n >= deploy_capacity(w, who, war):
            war.pop("ge_free", None) if fk == "ge_free" else war["rapid_free"].pop(who, None)
        _after(c, st, war, notes)
        _store(c, st, war)
        text = _log(c, "ie_war_move", item, war, notes, mode=kind, **{"from": frm, "to": to},
                    units=types)
        return {"moved": len(item["units"]), "from": frm, "to": to, "cp": 0, "budget": budget(war, who),
                "next": war.get("turn_of"), "text": text, "battle": None}
    imp = _open(war, item, kind)
    if kind == "war_naval" and EXTRA.joint(war, who):
        imp = EXTRA.joint_under(war, who)
    if item.get("extra"):
        imp.pop("extra", None)
        imp["extra_used"] = True
    imp["moved"] = list(imp.get("moved") or []) + [[t, to] for t in types]
    imp["used"] = int(imp.get("used") or 0) + (item.get("count") if kind == "war_rail" else len(item["units"])
                                               if kind == "war_deploy" else 0)
    if kind == "war_naval":
        imp["land"] = int(imp.get("land") or 0) + int(item.get("land") or 0)
        if to in w.b.seas and not item["hop"]:           # 19.1: a stop on the way; the move may go on from here
            route = dict(imp.get("route") or {})
            route.update({f"{t}|{to}": item.get("origin") or frm for t in types})
            imp["route"] = route
    if kind == "war_naval":
        if item["base"]:
            imp["hop"] = {"base": to, "units": [t for t in types if w.group(t) == "naval"]}
        elif item["hop"]:
            imp.pop("hop", None)
    done = (kind == "war_march" or (kind == "war_rail" and imp["used"] >= rail_capacity(w, who))
            or (kind == "war_deploy" and imp["used"] >= deploy_capacity(w, who, war)))
    if done:
        advance(war)
    _after(c, st, war, notes)
    _store(c, st, war)
    battle = None
    came = w.attacked_from(frm, to) if kind == "war_naval" and item["battle"] else frm
    j = EXTRA.joint(war, who) if kind == "war_naval" else None
    if j and item["battle"]:
        j["battles"] = [x for x in j["battles"] if x["at"] != to] + [{"who": who, "at": to, "against": item["battle"], "from": came}]
        _store(c, st, war)
        notes.append(f"a naval battle in {w.name(to)} when the joint operation's moves are over (15.2.1, 15.2.2)")
    elif kind == "war_naval" and item["battle"] and maneuver(c.game.game_variables):
        if SEQ.auto(c.game.game_variables, "war"):
            battle = _start_naval(c, who, to, item["battle"], came)
            notes.append(f"a naval battle in {w.name(to)} (19.0)" + ("" if battle else ": none to start"))
        else:
            notes.append(f"a naval battle is due in {w.name(to)} (19.0): start it from the map")
    if displaced and maneuver(c.game.game_variables):
        _j9(c, w, to, displaced, notes, box)
    text = _log(c, "ie_war_move", item, war, notes, mode=kind, **{"from": frm, "to": to},
                units=types)
    return {"moved": len(item["units"]), "from": frm, "to": to, "cp": item["cost"], "budget": budget(war, who),
            "next": war.get("turn_of"), "text": text, "battle": battle}


def _player_of(c, power: str):
    return next((p for p in c.game.players if p.faction == power and p.status == "confirmed"), None)


def _start_naval(c, who: str, where: str, against: List[str], came_from: Optional[str],
                 no_avoid: bool = False, opening: bool = False, player=None) -> Optional[dict]:
    from . import naval_db as ND
    player = player or _player_of(c, who) or c.player
    try:
        return ND.start(c.db, c.game, player, where, against, came_from, c.uid, c.uname, no_avoid=no_avoid, opening=opening)
    except ValueError as e:
        DB.log(c.db, c.game, c.uid, c.uname, "ie_war_battle", {"faction": who, "text": f"no naval battle in {where}: {e}"})
        return None


def _j9(c, w: WarWorld, port: str, displaced: List[str], notes: List[str], box: str) -> None:
    """19.11: the displaced ships attack the ships of the side that displaced them in the box
    they went to (they may be intercepted, never avoid battle)."""
    gv = c.game.game_variables or {}
    if EXTRA.auto(gv, maneuver(gv)):
        EXTRA.attack(c, port, box, displaced, notes)
        return
    from .relations import relations
    rel = relations(gv)
    for p in sorted({x for x in displaced if x}):
        actor = p if p in PLAYERS else next((q for q, mi in ((pl, rel.allied_minors(pl)) for pl in PLAYERS) if p in mi),
                                            None)
        if actor is None or not _player_of(c, actor):
            notes.append(f"{_who(p)}'s displaced ships attack in the {w.name(box)} (19.11): the table fights it")
            continue
        enemies = sorted({u["power"] for u in rel.enemy_units(actor, box) if u["group"] == "naval"} & set(PLAYERS))
        if enemies:
            _start_naval(c, actor, box, enemies, port, no_avoid=True)
            notes.append(f"{_who(actor)}'s displaced ships attack in the {w.name(box)} (19.11)")
        return


def _attacked(war: dict, who: str) -> None:
    if war.get("pressure"):
        from . import events_gw
        events_gw.attacked(war, who)


def _apply_battle(c, args: dict) -> dict:
    st, war, item = _checked(c, "war_battle", args)
    who = item["power"]
    w = world(c, who)
    notes: List[str] = []
    if item["land_only"]:
        # 19.10: an empty port is simply entered
        markers = [copy.deepcopy(m) for m in w.markers]
        for i in item["armies"]:
            markers[i]["space"] = item["to"]
        notes += MOVE.pacification_marks(markers, None, item["to"], w.b)
        notes += occupy(markers, who, item["to"], dict(c.game.game_variables or {}, ie_markers=markers))
        _attacked(war, who)
        _save_markers(c, markers)
        _open(war, item, "war_battle")
        advance(war)
        _after(c, st, war, notes)
        _store(c, st, war)
        text = _log(c, "ie_war_battle", item, war, notes, **{"from": item["from"], "to": item["to"]})
        return {"landed": len(item["armies"]), "budget": budget(war, who), "next": war.get("turn_of"), "text": text}
    from ... import deck_engine as de
    flags = {k: item[k] for k in ("amphibious", "enemy_only", "fort_from", "inside") if item.get(k)}
    player = _player_of(c, who) or c.player
    view = de.ie_land_battle_start(c.db, c.game, player, item["from"], item["to"], c.uid, c.uname, war=flags)
    st2 = copy.deepcopy(DB.get(c.game))
    war = st2.get("war") or war
    prev = copy.deepcopy(war.get("impulse") or {})
    imp = _open(war, item, "war_battle")
    if item["extra"]:
        imp["battle"] = {"att": item["from"], "dfn": item["to"], "cost": 0, "extra": prev.get("extra")}
        imp.pop("extra", None)
        imp["extra_used"] = True
    else:
        imp["battle"] = {"att": item["from"], "dfn": item["to"], "cost": item["cost"]}
    st2["war"] = war
    DB.save(c.db, c.game, st2)
    text = _log(c, "ie_war_battle", item, war, notes, **{"from": item["from"], "to": item["to"]}, step="start")
    return {"battle": view, "budget": budget(war, who), "text": text}


def after_naval(db, game, nst: dict, why: Optional[str], uid, uname) -> None:
    """naval_db's battle is over: in a war's maneuver, the naval move that brought it on stops
    there (19.2 after a battle avoided, 19.8 after one fought); in the Great War, 30.0."""
    st = DB.get(game)
    war = (st or {}).get("war") if st else None
    if not isinstance(war, dict) or war.get("stage") != STAGE:
        return
    imp = war.get("impulse") or {}
    res = nst.get("result") or {}
    how = ("decisive" if res.get("victor") == "att" and res.get("decisive") else "fought") if res else \
        "avoided" if nst.get("avoided") else None
    if how and imp.get("kind") == "war_naval" and imp.get("power") == nst.get("attacker") \
            and any(k.endswith(f"|{nst['space']}") for k in imp.get("route") or {}):
        st = copy.deepcopy(st)
        imp = st["war"]["impulse"]
        imp["halt"] = dict(imp.get("halt") or {}, **{nst["space"]: how})
        DB.save(db, game, st)
    elif how and imp.get("joint"):
        st = copy.deepcopy(st)
        EXTRA.halted(st["war"], nst["space"], how)
        DB.save(db, game, st)
    if war.get("kind") == "gw":
        from . import gw_db as GW
        GW.after_naval_battle(db, game, nst, uid, uname)
    EXTRA.resume(db, game, uid, uname)


def _trench_held(w: WarWorld, markers: list, bst: dict, state: str) -> List[str]:
    """28.1.1: the attacker won and advanced, the defender stays in the space: the trench battle
    marker instead of a retreat, and no occupation yet. In place on the markers."""
    from . import gw as G
    from . import war_left as LEFT
    dfn, nm = bst["dfn"], w.name(bst["dfn"])
    inside = [m for m in markers if m.get("space") == dfn and w.group(m.get("type")) in LAND
              and w.ctl.unit_power(m) in set(bst.get("att_powers") or [])]
    if not inside:
        return [f"no unit is left to advance into {nm}: no trench battle there (28.1.1)"]
    LEFT.trench_marker(markers, dfn, state)             # as many as needed: no counter limit (4.2.1)
    out = [f"{nm}: the trench battle goes on, now {G.TRENCH_LABEL[state]} (28.1.1)" if bst.get("inside") else
           f"{nm} {'is held (They Shall Not Pass)' if bst.get('stand') else 'has trenches'}: the defender does not retreat, the attacker's units are in the space with it, the fort "
           f"stands (28.1.1); trench battle: {G.TRENCH_LABEL[state]}"]
    if (bst.get("result") or {}).get("decisive"):
        out.append("a decisive result in a trench battle gives no further battle or march (28.1.4)")
    return out


def after_land_battle(db, game, bst: dict, uid, uname, cancelled: bool = False) -> None:
    """deck_engine's land battle is over (or called off before the dice): the war action that
    started it ends; occupation (15.3), the decisive victory's extra (18.8, I-13), the capitals
    (15.5, 15.6). Nothing in a game whose war is not in its maneuver."""
    st = DB.get(game)
    war = (st or {}).get("war") if st else None
    if not isinstance(war, dict) or war.get("stage") != STAGE:
        return
    imp = war.get("impulse") or {}
    b = imp.get("battle") or {}
    if not b or b.get("att") != bst.get("att") or b.get("dfn") != bst.get("dfn"):
        return
    st = copy.deepcopy(st)
    war = st["war"]
    imp = war["impulse"]
    who = imp["power"]
    from .actions import Ctx
    player = next((p for p in game.players if p.faction == who), None)
    c = Ctx(db, game, player, uid, uname, False)
    notes: List[str] = []
    item = {"kind": "war_battle", "power": who, "cost": b.get("cost", 0), "text": ""}
    if cancelled:
        if b.get("cost"):
            war.setdefault("budget", {})[who] = budget(war, who) + int(b["cost"])
            war["impulse"] = None
        else:
            imp.pop("battle", None)
            imp["extra"] = b.get("extra")
            imp.pop("extra_used", None)
        item["text"] = (f"called off the battle on {bst.get('dfn')}: the war impulse is not spent")
        st["war"] = war
        DB.save(db, game, st)
        _log(c, "ie_war_battle", item, war, notes, step="cancelled")
        _loose(db, game, uid, uname)
        return
    _attacked(war, who)
    gv = game.game_variables or {}
    res = bst.get("result") or {}
    w = WarWorld(gv, who, game.current_turn or 1, None, war)
    dfn, att = bst["dfn"], bst["att"]
    markers = [copy.deepcopy(m) for m in w.markers]
    from . import war_left as LEFT                  # 28.1.1: a trench battle; 19.11: ships in the port advanced into
    hold = bst.get("trench_hold")
    inside = bool(bst.get("inside"))
    if res.get("victor") == "att" and (att != dfn or inside) and not bst.get("cancelled"):
        if hold:
            notes += _trench_held(w, markers, bst, hold)
        else:
            if war.get("kind") == "gw" and SEQ.auto(gv, "gw") and LEFT.trench_marker(markers, dfn, None):
                notes.append(f"the trench battle in {w.name(dfn)} is over: its marker comes off (28.1.1)")
            notes += occupy(markers, who, dfn, dict(gv, ie_markers=markers))
    elif bst.get("cancelled"):
        notes.append(f"the fort in {w.name(dfn)} is removed to cancel the retreat: the defender stays (28.2)")
    if war.get("kind") == "gw":
        fell = TRENCH.drop_fort(gv, markers, dfn) if not bst.get("own_fort") else None
        if fell:
            notes.append(fell)
    if notes:
        gv2 = dict(gv, ie_markers=markers)
        game.game_variables = gv2
        flag_modified(game, "game_variables")
        db.flush()
        db.info.pop("ie_war_world", None)
        db.info.pop("ie_move_world", None)
        db.info.pop("ie_build_board", None)
        w = WarWorld(game.game_variables, who, game.current_turn or 1, None, war)
    advanced = [m.get("type") for m in w.markers if m.get("space") == dfn and w.group(m.get("type")) in LAND
                and w.ctl.unit_power(m) in w.ours]
    if not hold:
        notes += LEFT.after_battle(c, war, bst)
    nm = w.name(dfn)
    if res.get("victor") == "att" and res.get("decisive") and advanced and not hold and not bst.get("cancelled") \
            and (att != dfn or (inside and bst.get("wiped"))) \
            and not imp.get("extra_used"):
        imp.pop("battle", None)
        imp["extra"] = {"space": dfn, "units": advanced, "from": att}
        notes.append(f"a decisive victory: the units that advanced into {nm} may fight a free battle or march one "
                     "more space (18.8)")
    else:
        advance(war)
    if war.get("kind") == "gw":                     # 30.0: a decisive defeat costs stability
        from . import gw_db as GW
        notes += GW.battle_stability(db, game, bst)
    item["text"] = f"the battle on {nm} is over: the {'attacker' if res.get('victor') == 'att' else 'defender'} won" + \
        (" decisively" if res.get("decisive") else "")
    _after(c, st, war, notes)
    st = copy.deepcopy(DB.get(game))
    st["war"] = war
    DB.save(db, game, st)
    _log(c, "ie_war_battle", item, war, notes, step="done", victor=res.get("victor"), decisive=bool(res.get("decisive")),
         **{"from": att, "to": dfn})
    _loose(db, game, uid, uname)
    if war.get("kind") == "gw":                     # IE-7: the GW's steps after a battle (gw_db.py)
        from . import gw_db as GW
        GW.after_land_battle(db, game, uid, uname)
    elif war.get("stage") == "ended":               # 15.5, 16.0: a war that ends in a battle goes on to its peace
        from . import war_db as WDB
        WDB.advance(db, game, uid, uname)


def _apply_simple(c, kind: str, args: dict) -> dict:
    st, war, item = _checked(c, kind, args)
    who = item["power"]
    notes: List[str] = []
    due: List[dict] = []
    if kind == "war_pass" and ORDER.may_take(war, who):
        war["bonus_passed"] = list(war.get("bonus_passed") or []) + [who]
        if not ORDER.takers(war, war["turn_of"]):
            advance(war)
    elif kind == "war_pass":
        war["impulse"] = None
        war["turn_of"] = who
        x = war.pop("gw_extra", None)
        if x and x.get("power") == who:          # the GW card's action let go: its CP goes with it (27.1)
            war["budget"][who] = max(0, budget(war, who) - 1)
        if not (x and x.get("half")):
            war["passed"] = list(dict.fromkeys(list(war.get("passed") or []) + [who]))
        advance(war)
    elif kind == "war_done" and EXTRA.joint(war, who):
        if EXTRA.joint_done(c, war, who):
            j = war["impulse"]["joint"]
            if j["battles"] and not j.get("after"):
                due, j["battles"], j["after"] = j["battles"], [], True
            else:
                advance(war)
    elif kind == "war_done":
        advance(war)
    elif kind == "war_jno" and item.get("mates"):
        _open(war, item, kind)
        item["text"] = EXTRA.joint_open(war, who, item["mates"])
    elif kind == "war_jno":
        _open(war, item, kind)
        war.setdefault("jno", {})[who] = int((war.get("jno") or {}).get(who) or 0) + 1
        advance(war)
    _after(c, st, war, notes)
    _store(c, st, war)
    text = _log(c, {"war_pass": "ie_war_pass", "war_jno": "ie_war_jno"}.get(kind, "ie_war_impulse"), item, war, notes)
    if due:
        EXTRA.joint_battles(c.db, c.game, c.uid, c.uname, due)
        EXTRA.resume(c.db, c.game, c.uid, c.uname)
        war = (DB.get(c.game) or {}).get("war") or war
    return {"budget": budget(war, who), "next": war.get("turn_of"), "stage": war.get("stage"), "text": text}


def _apply_end(c, args: dict) -> dict:
    st, war, item = _checked(c, "war_end", args)
    who = item["power"]
    w = world(c, who)
    if item["offer"]:
        war["offer"] = {"how": item["how"], "by": who}
        if item.get("deal") is not None:
            war["offer"]["deal"] = item["deal"]
    elif item["how"] == "surrender" and EXTRA.on(c.gv, war) and EXTRA.ask_surrender(c, w, war, who):
        item["text"] = "surrenders: the defending primary belligerent says whether it accepts (15.5)"
    elif item["how"] == "negotiated" and EXTRA.on(c.gv, war) and EXTRA.ask_consent(c, w, war, who, item):
        item["text"] = "agrees to the peace: the allies its treaty options are imposed on say whether they consent (16.1.4)"
    else:
        _finish(c, w, war, item["how"], who if item["how"] in ("surrender", "negotiated", "white") else None,
                item.get("capital"), item.get("deal"))
    _store(c, st, war)
    text = _log(c, "ie_war_end", item, war, [], how=item["how"], result=war.get("result"))
    return {"stage": war.get("stage"), "result": war.get("result"), "offer": war.get("offer"), "text": text}


def apply(kind: str) -> Callable:
    def fn(c, args: dict) -> dict:
        if kind in MOVES:
            out = _apply_move(c, kind, args)
        elif kind == "war_battle":
            out = _apply_battle(c, args)
        elif kind == "war_end":
            out = _apply_end(c, args)
        else:
            out = _apply_simple(c, kind, args)
        _loose(c.db, c.game, c.uid, c.uname)
        return out
    return fn


def _loose(db, game, uid, uname) -> None:
    from . import war_loose as LOOSE       # K-3 at a war impulse's start; the budget markers (14.3)
    LOOSE.after_action(db, game, uid, uname)


# ── H-18 (15.1): the maneuver begins ─────────────────────────────────────────

def opening_boxes(gv: dict) -> List[dict]:
    """15.1: the naval boxes where opposing units of the war already stand: [{box, powers}]."""
    from .relations import relations
    war = maneuver(gv)
    if not war:
        return []
    rel = relations(gv)
    out = []
    for z in rel.board.seas:
        us = [u for u in rel.ctl.units(z) if u["power"]]
        a = {u["power"] for u in us if side_of(war, u["power"]) == "attacker" or
             rel.relation(primaries(war)[0] or "", u["power"]) in (SELF, FRIEND)}
        d = {u["power"] for u in us if rel.relation(primaries(war)[0] or "", u["power"]) == ENEMY}
        if a and d:
            out.append({"box": z, "attacker": sorted(a), "defender": sorted(d)})
    return out


def maneuver_begins(db, game, uid, uname) -> List[str]:
    """For IE-5a to call once it sets the stage "maneuver" (15.1, H-18): opposing units already
    in a naval box fight. With "war" in ie_auto the first such battle starts (the initiative's
    first power attacking); with "hand" too, every one of them, one after another, and then the
    UK's free naval move (Rapid Deployment, 33.2) is its to make (war_extra.py)."""
    gv = game.game_variables or {}
    war = maneuver(gv)
    if not war:
        return []
    boxes = opening_boxes(gv)
    notes = [f"opposing units in the {b['box']} fight first (15.1)" for b in boxes]
    if notes:
        DB.log(db, game, uid, uname, "ie_war_battle", {"faction": war.get("attacker"), "text": "; ".join(notes)})
    if EXTRA.on(gv, war):
        EXTRA.opening(db, game, uid, uname, boxes)
    elif boxes and SEQ.auto(gv, "war"):
        from .actions import Ctx
        first = boxes[0]
        att = next((p for p in initiative(war) if p in first["attacker"] + first["defender"] and p in PLAYERS), None)
        player = next((p for p in game.players if p.faction == att), None)
        if player is not None:
            c = Ctx(db, game, player, uid, uname, False)
            against = first["defender"] if att in first["attacker"] else first["attacker"]
            _start_naval(c, att, first["box"], [p for p in against if p in PLAYERS], None)
    _loose(db, game, uid, uname)
    return notes


# ── what the map and the menus show ──────────────────────────────────────────

def _verdict(c, kind: str, args: dict, st) -> Tuple[Optional[str], List[str], Optional[dict]]:
    item, probs = problems(c, kind, args, st)
    from .events import held
    why, warns = SEQ.judge(held(c.game) + probs, c.gv, c.moderator)
    return why, warns, item


def targets(c, kind: str, frm: str, picks, to: Optional[str] = None, for_: Optional[str] = None) -> dict:
    """Every place the chosen units may go (or, for a battle, be attacked) from frm, each with
    the POST's verdict (P1) and cost; with `to`, that place only."""
    st = c.st()
    war = maneuver(c.gv)
    if war is None or kind not in ("war_march", "war_rail", "war_naval", "war_deploy", "war_battle"):
        return {"on": False, "targets": []}
    who = for_ or c.power
    w = world(c, who)
    if w is None:
        return {"on": False, "targets": []}
    args = {"from": frm, "picks": picks}
    if for_:
        args["for"] = for_
    cands: List[str] = []
    if to is not None:
        cands = [to]
    elif kind == "war_march" and frm in w.b.spaces:
        dests, refused = w.march_reach(frm, one=bool(_extra(war, who)))
        cands = sorted(dests) + sorted(refused)
    elif kind == "war_rail" and frm in w.b.spaces:
        dests, refused = w.rail_reach(frm)
        cands = sorted(dests) + sorted(refused)
    elif kind == "war_naval" and w.is_place(frm):
        um = _under_way(war, who, "war_naval") or {}
        hop = um.get("hop") or {}
        if hop.get("base") == frm:
            cands = list(w.b.ports(frm, w.ctl.suez_built))
        else:
            cands = sorted(x for x, (k, _p) in w.sea_costs(frm, strict=False).items() if k <= MOVE.NMP)
    elif kind == "war_deploy":
        cands = sorted(s for s in w.b.spaces if w.ctl.holder(s) == who or
                       (w.ctl.holder(s) is not None and w.rel.relation(who, w.ctl.holder(s)) == FRIEND
                        and (w.b.spaces.get(s) or {}).get("map") == "main" and s in w.land_loc()))
    elif kind == "war_battle":
        cands = battle_targets(w, frm)
    out = []
    cost = None
    for t in cands:
        why, warns, item = _verdict(c, kind, dict(args, to=t), st)
        if item is not None:
            cost = item["cost"]
        out.append({"to": t, "name": w.name(t) if w.is_place(t) else str(t), "ok": why is None, "why": why,
                    "warn": warns, "cost": item["cost"] if item else None})
    return {"on": True, "kind": kind, "from": frm, "cost": cost, "targets": out}


def battle_targets(w: WarWorld, frm: str) -> List[str]:
    if frm in w.b.seas:                      # a landing: not the power's own ports or its side's, unless enemies are there
        return sorted(s for s in w.box_ports.get(frm, [])
                      if w.stance(s) not in ("self", "friend") or w.enemies(s, LAND))
    if frm not in w.b.spaces:
        return []
    out = []
    for y in sorted(w.b.land.get(frm, ())):
        if w.enemies(y, LAND) or w.fort_at(y)[0] or \
                any(u["group"] in LAND and u["power"] not in w.ours for u in w.ctl.units(y)):
            out.append(y)
    tb = TRENCH.marked(w.gv, w.markers)
    out = [y for y in out if y not in tb]                    # 28.1.2: only from inside
    if w.hostile_rebels(frm) or TRENCH.inside(w, frm):
        out.insert(0, frm)
    return out


def place_info(c, place: str, for_: Optional[str] = None) -> dict:
    """The map's panel for one place while a war is in its maneuver: the power's units there,
    its war turn and budget, the action under way, the battles from here (each with its
    verdict, P1) and the reserves it may deploy here."""
    war = maneuver(c.gv)
    if war is None:
        return {"on": False}
    now = war.get("turn_of")                        # whoever takes a non-player's impulse moves its units (15.4.1, 26.3)
    if not for_ and now is not None and now not in PLAYERS and actor_of(war, now) == c.power:
        for_ = now
    who = for_ or c.power
    w = world(c, who)
    if w is None or not w.is_place(place):
        return {"on": False}
    st = c.st()
    units = Counter(w.markers[i].get("type") for i in w.units_at(place))
    rows = [{"type": t, "name": w.unit_name(t), "group": w.group(t), "n": n}
            for t, n in sorted(units.items(), key=lambda x: (w.group(x[0]) != "army", w.group(x[0]), x[0]))]
    imp = war.get("impulse") or {}
    has_land = any(w.group(t) in LAND for t in units)
    modes = [k for k, ok in (("war_march", place in w.b.spaces and has_land),
                             ("war_rail", place in w.b.spaces and has_land),
                             ("war_naval", any(w.group(t) == "naval" for t in units)
                                      or (bool(units) and (place in w.b.seas or bool(w.b.ports(place, w.ctl.suez_built)))))) if ok]
    battles = []
    if (place in w.b.spaces and has_land) or (place in w.b.seas and w.units_at(place, ("army",))):
        for t in battle_targets(w, place):
            why, warns, item = _verdict(c, "war_battle", {"from": place, "to": t, **({"for": for_} if for_ else {})}, st)
            battles.append({"to": t, "name": w.name(t), "ok": why is None, "why": why, "warn": warns,
                            "cost": item["cost"] if item else None,
                            "amphibious": bool(item and item.get("amphibious")),
                            "land_only": bool(item and item.get("land_only"))})
    reserves = []
    if place in w.b.spaces:
        res = [w.markers[i].get("type") for i in w.units_at(f"pd.{who}.reserve", ("army",))]
        if res:
            cap = deploy_capacity(w, who, war)
            used = int((_under_way(war, who, "war_deploy") or {}).get("used") or 0)
            picks = res[:max(1, cap - used)]
            why, warns, item = _verdict(c, "war_deploy", {"to": place, "picks": picks,
                                                          **({"for": for_} if for_ else {})}, st)
            reserves = [{"picks": picks, "names": [w.unit_name(t) for t in picks], "ok": why is None, "why": why,
                         "warn": warns, "cost": item["cost"] if item else None, "cap": cap}]
    return {"on": True, "power": who, "for": for_ if for_ != c.power else None, "place": place, "name": w.name(place), "units": rows, "modes": modes,
            "turn_of": war.get("turn_of"), "my_turn": war.get("turn_of") == who or ORDER.may_take(war, who), "budget": budget(war, who),
            "initiative": initiative(war), "budgets": {p: budget(war, p) for p in initiative(war)},
            "under_way": ({"kind": imp.get("kind"), "label": LABEL.get(imp.get("kind")), "moved": imp.get("moved") or [],
                           "hop": imp.get("hop")} if imp.get("power") == who and not imp.get("extra") else None),
            "extra": imp.get("extra") if imp.get("power") == who else None,
            "battles": battles, "reserves": reserves}


def menu_options(c, option: Callable) -> List[dict]:
    """The war's own options for the impulse menu (the moves are on the map): pass, end the
    action under way, a joint naval operation, and the ways the war ends (15.5)."""
    war = maneuver(c.gv)
    if war is None or not MOVE.map_on(c.gv):
        return []
    who = c.power
    if side_of(war, who) is None and who not in initiative(war):
        return []
    out = []
    imp = war.get("impulse") or {}
    now = war.get("turn_of")
    acts = {who: {}}                                # and the non-player whose impulses it takes (Italy, the US: 15.4.1, 26.3)
    if now not in PLAYERS and now is not None and actor_of(war, now) == who:
        acts[now] = {"for": now}
    if ORDER.may_take(war, who):
        now = who
    if now in acts and not imp.get("power"):
        name = f"{_cap(_who(now))}: " if acts[now] else ""
        out.append(option(c, "war_pass", dict(acts[now]), name + LABEL["war_pass"], group="war"))
        out.append(option(c, "war_jno", dict(acts[now]), name + LABEL["war_jno"] + " · 1 war CP", group="war"))
    for p in (imp.get("joint") or {}).get("powers") or []:
        if p not in PLAYERS and actor_of(war, p) == who:
            acts[p] = {"for": p}
        if p in acts and EXTRA.joint(war, p):
            out.append(option(c, "war_done", dict(acts[p]), (f"{_cap(_who(p))}: " if acts[p] else "")
                              + "Finish my moves in the joint naval operation (15.2.2)", group="war"))
    if imp.get("power") in acts and not imp.get("battle") and not imp.get("joint"):
        out.append(option(c, "war_done", dict(acts[imp["power"]]),
                          ("Let the decisive victory's extra go (18.8)" if imp.get("extra")
                           else f"End the {LABEL.get(imp.get('kind'), 'war action')}"), group="war"))
    if war.get("kind") == "gw":                     # IE-7: the Great War does not end by 15.5 (31.0)
        return out
    w = world(c, who)
    taken, _k = capitals(w, war) if w is not None else (None, [])
    if taken:
        out.append(option(c, "war_end", {"how": "capital"}, f"End the war: {w.name(taken['capital'])} is occupied (15.5)",
                          group="war"))
    if all_passed(war):
        out.append(option(c, "war_end", {"how": "passes"}, "End the war: every power has passed (15.5)", group="war"))
    pa, pd = primaries(war)
    if who in (pa, pd):
        out.append(option(c, "war_end", {"how": "surrender"}, "Surrender (15.5)", group="war"))
        off = war.get("offer") or {}
        for how, lbl in (("negotiated", "a negotiated peace"), ("white", "a white peace")):
            accept = off.get("how") == how and off.get("by") != who
            out.append(option(c, "war_end", {"how": how}, f"{'Accept' if accept else 'Offer'} {lbl} (15.5)", group="war"))
    return out


def public(gv: Optional[dict]) -> Optional[dict]:
    """The war as anyone may read it (no hand in it)."""
    war = current(gv)
    if not war:
        return None
    return {"stage": war.get("stage"), "attacker": war.get("attacker"), "defender": primaries(war)[1],
            "sides": dict(zip(("attacker", "defender"), sides(war))), "initiative": initiative(war),
            "turn_of": war.get("turn_of"), "actor": actor_of(war, war.get("turn_of")),
            "budget": {p: budget(war, p) for p in initiative(war)}, "passed": list(war.get("passed") or []),
            "slots": ORDER.of_war(war) if war.get("slots") else None, "bonus": war.get("bonus"),
            "impulse": war.get("impulse"), "knocked_out": list(war.get("knocked_out") or []),
            "offer": war.get("offer"), "result": war.get("result"), "jno": war.get("jno") or {},
            "opening": opening_boxes(gv or {}) if war.get("stage") == STAGE else []}

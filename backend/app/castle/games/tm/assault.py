"""TM assault on a besieged fortified space (15.1 of the printed rulebook), on
the server (Phase 2, PR 4b step 2; docs/CASTLE_FASE2_DISENO.md section 12).

The trigger is the besieger's "Assault (1 CP)" on a space it besieges. Each
requirement of 15.1 is checked on its own (requirements()); the owner chose to
start them by warning ("avisa": the assault goes ahead and the journal says
which requirement it broke) and refusing only what makes no sense at all (no
siege there, no unit to assault with):

  siege       the space is under siege by this player                 (refused)
  previous    not in the same impulse the siege began: the besieger
              has played a card or passed since, or it is a new turn    (warn)
  once        one assault per space per impulse                        (warn)
  loc         a line of communication to the space (12.1)              (warn)
  blockade    the controller has no naval unit in an adjacent Sea Zone,
              and if it has squadrons in the port the assaulter has more
              in adjacent Sea Zones; corsairs ignored                  (warn)
  formation   a single formation (5.1)                                 (warn)

Impulses are not tracked until PR 9: an impulse is counted as a card played or
a pass by the besieger this turn (the owner's choice, 23 November 2026).
Exceptions: Gibraltar between Castile and the Nasrids not at war (no naval
requirement, 20.1); the Beltranejos after the Peace of Alcaçovas assault on
arrival and may repeat (20.4); the Moriscos after the Nasrid surrender may
assault spaces not under siege at the start of the impulse (20.1).

The sequence (15.1 steps 2-10), in game_variables.tm_engagement like a move:
  a_rains    Torrential Rains: the other players (it prohibits the assault);
  a_resp     Nobles Return Home / Mercenary Militias: any player;
  a_catt     the attacker's Combat cards, each open to
  a_cancel   cancellation (Ambush, Witchcraft) by any other player;
  a_cdef     each defending player's Combat cards;
  (roll)     attacker: half the infantry (rounded up) with defenders, all of it
             without, artillery (1 die, or 2 without defenders), leader;
             defender: infantry, leader, 1; only the defender hits on a 4;
  a_alhambra The Alhambra of Granada, a Home card everybody knows he holds: the Nasrid defender is asked first
             (the owner's ruling of 28 Dec 2026), and again when another card changes the dice;
  a_after    Leadership (the two sides) and Master of Siege Artillery (any player): when one of them, or the
             Alhambra, changes the dice, whoever had passed is asked again (the same ruling);
  a_losses   one unit per hit (cavalry and artillery may go), the defenders'
             split evenly between allied powers;
  (result)   success: at least 1 hit, no defender left, at least 1 attacker
             left: control, besieged leaders captured, the defender's ships
             and naval leaders to the Turn Track; failure: the siege holds if
             the besiegers still outnumber those inside, else it is broken
             (sieges.py); attackers all gone: their leaders displaced (12.5);
  a_control  a mixed formation took it: the attacker chooses whose marker (20.8);
  a_sack     Sack (56): the attacker, after taking the space.
"""
import copy
import math
from collections import deque
from typing import Dict, List, Optional, Tuple

from ... import deck_engine as de
from . import battle as B
from . import engagement as E
from . import impulses as IMP
from . import moves as mv
from . import sieges as SG
from . import spring as sp
from . import windows as W

COMBAT_ASSAULT = ("TM-042", "TM-044", "TM-046")          # Arquebusiers, Fierce Defense, Surprise Attack
SPECIAL_LEADERS = E.REMOVED_IF_CAPTURED
SPANISH = ("castile", "aragon", "spain")


def _navy(p: Optional[str]) -> Optional[str]:
    return "spain" if p in SPANISH else p


def squadrons(gv, where: str, *powers: str) -> int:
    """Naval squadrons of a power (or of several, each ship once) in a space or Sea Zone
    (corsairs are ignored), an active minor's being its ally's (21.3); in the Tyrrhenian
    Sea and the Central Mediterranean the Papacy's and its ally's are joint (the Papacy
    addendum, 10)."""
    from . import papal_front as PF
    d = de._tm_board_def()
    navies = {_navy(x) for p in powers for x in PF.joint_navy(gv, E.major_of(gv, p), where)}
    return sum(int(m.get("v") or 0) for m in E._ms(gv) if m.get("kind") == "unit" and m.get("space") == where
               and (d["catalog"].get(m.get("ctype")) or {}).get("unit") == "ns" and (m.get("face") or "S") == "S"
               and _navy(E.major_of(gv, de._tm_unit_power(m, d))) in navies)


# ── the requirements (15.1), one by one ──────────────────────────────────────

def has_loc(gv, turn, powers, target: str) -> bool:
    """12.1: a path from a friendly-controlled fortified or strategic home space
    of the power or an ally (or a port it controls in the Canaries) through
    friendly-controlled spaces free of enemy units, unrest and plague (the
    target excepted); Sea Zones count if each holds a friendly naval unit and
    is entered through a friendly-controlled port, the straits and Seville's river
    being open to these powers (2.4, 16.8)."""
    from . import movecheck as C
    d = de._tm_board_def()
    b = E.board(gv, turn)
    ms = E._ms(gv)
    blocked = {m.get("space") for m in ms if m.get("kind") == "status" and m.get("type") == "plague"} | E.unrest_spaces(gv, powers)
    mine = lambda c: any(c == p or E.friendly(gv, p, E.holder(gv, c)) for p in powers)
    enemy_here = {m.get("space") for m in ms if m.get("kind") in ("unit", "leader", "nao")
                  and any(E.enemy(gv, p, E._power(m), m.get("space")) for p in powers)}
    friendly_ship = {m.get("space") for m in ms if m.get("kind") == "unit"
                     and (d["catalog"].get(m.get("ctype")) or {}).get("unit") == "ns"
                     and any(_navy(E._power(m)) == _navy(p) or E.friendly(gv, p, E._power(m)) for p in powers)}
    # 20.1: with a Nasrid control marker, "it does not serve as a Nasrid home space"; a key always does
    lost = {m.get("space") for m in ms if m.get("kind") == "control" and m.get("power") == "nasrid"
            and (d["spaces"].get(m.get("space")) or {}).get("type") != "key"}
    homes = [sid for sid, s in d["spaces"].items() if b.in_play(sid) and mine(b.controller(sid))
             and (de.tm_space_type(gv, sid) == "strategic" or E.fortified(gv, sid))
             and any(h == p or E.friendly(gv, p, h) or (h in SPANISH and p in SPANISH) for p in powers
                     for h in E.home_of(gv, sid) - ({"nasrid"} if sid in lost else set()))]
    # "any port you control in the Canary Islands": not an ally's, which serves only on the way
    us = {E.power_player(gv, p) for p in powers} - {None}
    homes += [sid for sid, s in d["spaces"].items() if s.get("zone") == SG.CANARIES and s.get("ports") and mine(b.controller(sid))
              and b.player_of(b.controller(sid)) in us]
    # 21.7: with Rome the Muslim's, "Papal units are considered to be able to trace LOC to any fortified
    # space controlled by a Christian player"
    refuge = {sid for sid in d["spaces"] if sid != target and b.in_play(sid) and E.fortified(gv, sid)
              and b.player_of(b.controller(sid)) in ("spain", "france", "portugal")} \
        if "papacy" in powers and b.player_of(b.controller("rome")) == "muslim" else set()
    sea_adj: Dict[str, set] = {}
    for a in de._tm_board_def().get("seaAdjacency") or mv.raw().get("seaAdjacency") or []:
        if a.get("border") == "conditional" and not C.strait_open(gv, turn, a["a"], a["b"], powers):
            continue
        sea_adj.setdefault(a["a"], set()).add(a["b"])
        sea_adj.setdefault(a["b"], set()).add(a["a"])

    def passable(sid):
        return sid in d["spaces"] and b.in_play(sid) and mine(b.controller(sid)) and sid not in enemy_here and sid not in blocked

    # the space a path starts from is on the path too: free of unrest, plague and enemies (12.1)
    homes = [h for h in homes if passable(h) or h == target] + [h for h in refuge if h not in enemy_here and h not in blocked]
    seen = set(homes)
    q = deque(homes)
    while q:
        x = q.popleft()
        if x == target:
            return True
        if x in d["spaces"]:
            nxt = list(E.neighbours(x)) + [z for z in C.port_seas(gv, turn, x, powers) if z in friendly_ship]
        else:                                          # a Sea Zone holding a friendly ship
            nxt = [z for z in sea_adj.get(x, ()) if z in friendly_ship]
            nxt += [s for s in d["spaces"] if x in C.port_seas(gv, turn, s, powers)]
        for y in nxt:
            if y in seen:
                continue
            if y == target:
                return True
            if y in d["spaces"] and not passable(y):
                continue
            if x not in d["spaces"] and y in d["spaces"] and not passable(y):
                continue
            seen.add(y)
            q.append(y)
    return False


# what is wrong when a requirement is not met: the refusal and the warning say the fact, not the rule
UNMET = {"siege": "the space is not under siege by this power (15.1)",
         "war": "you are not at war with the power that holds the space (15)",
         "previous": "the siege began in this same impulse: assault it in a later one (15.1)",
         "once": "this space has already been assaulted in this impulse (15.1)",
         "loc": "there is no line of communication to the space (12.1)",
         "blockade": "the controller has a naval unit in an adjacent Sea Zone (15.1)",
         "blockade_port": "you need more squadrons in the adjacent Sea Zones than the defender has in the port (15.1)",
         "units": "no land units to assault with"}


def requirements(gv, turn, sid: str, player: str, powers, picks: list, impulse: int) -> List[dict]:
    """Every requirement of 15.1: [{code, ok, text, refuse}]; the text of one not met says why."""
    out = _requirements(gv, turn, sid, player, powers, picks, impulse)
    return [r if r["ok"] or r["code"] not in UNMET else dict(r, text=r.get("why") or UNMET[r["code"]]) for r in out]


def _beltranejos_assaults(gv, turn, impulse: int) -> list:
    """The spaces the Beltranejos assaulted in this impulse after the Peace of Alcaçovas, in order (20.4)."""
    x = gv.get("tm_beltranejos_assaults") or {}
    return list(x.get("spaces") or []) if (x.get("turn"), x.get("impulse")) == (turn, impulse) else []


def _alcacovas_rules(gv, powers) -> bool:
    """20.4: the Beltranejos assault on arrival after the Peace of Alcaçovas, and after TM-107,
    Peace or no Peace ("the rules described for Beltranejos under the Peace of Alcaçovas")."""
    from .impulses import resistance
    return set(powers) <= {"beltranejos"} and (sp.dip.alcacovas_signed(gv) or resistance(gv))


def _extended(gv, turn) -> bool:
    from .impulses import impulse_of
    return bool((impulse_of(gv.get("tm_impulse"), turn) or {}).get("extensions"))


def _moment(gv, turn) -> Optional[list]:
    """The impulse under way, or the moment after the last one (immediate assaults are played there too)."""
    last = IMP._last(gv.get("tm_impulse"), turn)
    return IMP.place_now(gv.get("tm_impulse"), turn) or (None if last is None else [turn, last, "after"])


def _assaulted(gv, turn, siege: Optional[dict], impulse: int) -> bool:
    """15.1: "one assault in a single impulse", the one under way, whoever's (an immediate assault
    may come in another player's). A siege of before: by its besieger's count of impulses."""
    if not siege:
        return False
    if siege.get("assault_at"):
        return _moment(gv, turn) in siege["assault_at"]
    return impulse in (siege.get("assaults") or []) and siege.get("assault_turn") == turn


def _not_assaulted(gv: dict, st: dict) -> dict:
    """An assault that Torrential Rains prohibits has not taken place: the space's one of this impulse (15.1) is
    still to come (the owner's ruling of 28 Dec 2026)."""
    sid, now = st["to"], _moment(gv, st["turn"])
    for x in SG.parties(SG.sieges(gv).get(sid)):
        x = dict(x, assault_at=[m for m in x.get("assault_at") or [] if m != now])
        if x["besieger"] == st["mover"] and x.get("assaults"):
            x["assaults"] = list(x["assaults"])[:-1]
        gv = SG.put(gv, sid, x["besieger"], x)
    return gv


def _requirements(gv, turn, sid: str, player: str, powers, picks: list, impulse: int) -> List[dict]:
    out = []
    whole = SG.sieges(gv).get(sid)
    siege = SG.siege_of(gv, sid, player) or whole     # 15: each allied besieger from its own siege
    alcacovas = _alcacovas_rules(gv, powers)
    morisco = bool(gv.get("nasrids_surrender")) and set(powers) <= {"morisco"}
    ok = bool(siege) and (siege.get("besieger") == player or E.guanches(powers) and "guanche" in (siege.get("powers") or [])
                          or set(powers) == {"papacy"} and "papacy" in (siege.get("powers") or []))
    out.append({"code": "siege", "ok": ok or alcacovas, "refuse": True,
                "text": "the space must be under siege by this power (15.1)"})
    if siege and not E.guanches(powers) and not set(powers) <= {"papacy", "independent"}:
        # 15: "enemy land units in that space" besiege it; at peace (20.4) there is nothing to assault
        own = E.war_powers(picks) or powers
        calm = [q for q in own if q not in E.INDEPENDENT_POWERS and not SG.besiegeable(gv, turn, sid, [q])]
        out.append({"code": "war", "ok": not calm, "refuse": False, "hard": True,
                    "text": "at war with the power that holds the space (15)",
                    **({"why": f"{', '.join(mv.power_name(q) for q in calm)} not at war with the power that holds the space: "
                               f"its units do not assault with the others (2.2, 15)"} if calm and len(calm) < len(own) else {})})
    repeats = _beltranejos_assaults(gv, turn, impulse) if alcacovas else []
    guanche = set(powers) <= {"guanche"}           # 15.1, 21.8: the Guanches assault without a siege first
    if siege:
        new_turn = siege.get("turn") != turn
        later = new_turn or impulse > int(siege.get("since_impulse") or 0)
        out.append({"code": "previous", "ok": later or alcacovas or morisco or guanche, "refuse": False, "hard": True,
                    "text": "not in the same impulse in which the siege began (15.1)"})
    done = _assaulted(gv, turn, siege, impulse) or sid in repeats
    if siege or done:
        # 20.4: extended with a resource, the Home card's impulse lets the Beltranejos repeat one
        # assault, on a single space of those they assaulted in it
        again = alcacovas and _extended(gv, turn) and len(repeats) == len(set(repeats))
        out.append({"code": "once", "ok": not done or again, "refuse": False, "hard": True,
                    "text": "one assault per space per impulse (15.1)"})
    out.append({"code": "loc", "ok": guanche or has_loc(gv, turn, powers, sid), "refuse": False,   # 21.8: they need none
                "text": "a line of communication to the space (12.1)"})
    ctrl = E.board(gv, turn).controller(sid)
    spc = de._tm_board_def()["spaces"].get(sid) or {}
    zones = spc.get("ports") or []
    gibraltar = sid == "gibraltar" and set(powers) <= {"castile", "nasrid"} and E.gibraltar_truce(gv)
    from . import borgia as BG
    papal = BG.active(gv) and set(powers) <= {"papacy", "independent"}   # 21.7: no naval requirement for them
    if ctrl and zones and not gibraltar and not papal:
        near = sum(squadrons(gv, z, ctrl) for z in zones)
        out.append({"code": "blockade", "ok": near == 0, "refuse": False, "hard": True,
                    "text": "the controller has no naval unit in an adjacent Sea Zone (15.1)"})
        inport = squadrons(gv, sid, ctrl)
        if inport:
            from .movecheck import river_open
            river = river_open(gv, turn, sid, powers)      # 16.8: Seville's Sea Zone counts only with Jerez
            mine = sum(squadrons(gv, z, *powers) for z in zones) if river else 0
            out.append({"code": "blockade_port", "ok": mine > inport, "refuse": False, "hard": True,
                        "text": "more squadrons than the defender's in the port, in adjacent Sea Zones (15.1)",
                        **({} if river else {"why": "your squadrons in the Gulf of Cadiz count against Seville only if you "
                                                    "control Jerez, or its controller lets you through (16.8)"})})
    river = (spc.get("riverPort"))
    if river and siege:
        held = E.held_by(gv, turn, river)
        inside = SG.inside_powers(gv, sid, powers)
        out.append({"code": "river", "ok": not any(held == q or E.friendly(gv, q, held) for q in inside if held), "refuse": False,
                    "hard": True,
                    "text": "no assault on Seville while the besieged power controls Jerez, unless with Treachery (16.8)"})
    units, leaders = E.picked(gv, sid, picks)
    from .movecheck import formation_problem           # the same 5.1 as a move (PR 5)
    why = (formation_problem(units, leaders, gv) or sp.entry_problem(
        gv, sid, sid, {E._power(m) for m in units}, [m.get("id") for m in leaders])) if units else None              # 20.5: the split crowns
    out.append({"code": "formation", "ok": why is None, "refuse": False, "hard": True,
                "text": f"a single formation: {why}" if why else "a single formation (5.1)"})
    out.append({"code": "units", "ok": bool(units), "refuse": True, "text": "land units to assault with"})
    return out


# ── the dice (15.1 steps 3, 4, 7) ────────────────────────────────────────────

def counts(gv, sid: str, picks: Optional[list], powers) -> dict:
    """reg/mil/cav/art and the best Battle Rating of a set of picks (or of every unit of these powers there)."""
    if picks is None:
        return B.forces(gv, sid, powers)
    units, leaders = E.picked(gv, sid, picks)
    out = {"reg": 0, "mil": 0, "cav": 0, "art": 0}
    for m in units:
        out[B._kind(m)] += int(m.get("v") or 0)
    out["br"] = E.best_br(leaders)
    out["leaders"] = [m.get("id") for m in leaders]
    out["total"] = out["reg"] + out["mil"] + out["cav"] + out["art"]
    return out


def attacker_dice(f: dict, defended: bool, cards: list, immediate: Optional[str] = None) -> int:
    inf = f["reg"] + f["mil"]
    art = min(f["art"], inf)                           # 5.3: artillery beyond the infantry is not used in assault
    n = (math.ceil(inf / 2) + art if defended else inf + 2 * art) + f["br"]
    if "TM-042" in cards:
        n += 2 + (1 if B.GREAT_CAPTAIN in f["leaders"] else 0)
    if immediate == "TM-052":                          # Master of Siege Artillery, second option
        n += 1
    return n


def defender_dice(f: dict, cards: list) -> Tuple[int, int]:
    """(dice, how many of them may hit on a 4: from regulars and from being the defender)."""
    n = f["reg"] + f["mil"] + f["br"] + 1
    src = f["reg"] + 1
    if "TM-042" in cards:
        n += 2 + (1 if B.GREAT_CAPTAIN in f["leaders"] else 0)
        src += 2                                       # "these two dice are considered to come from regulars", not his
    if "TM-044" in cards:
        n += f["reg"] + f["mil"]                       # one more die per unit contributing dice
    return n, src


# ── the sequence ─────────────────────────────────────────────────────────────

# Immediate assaults: a Response card starts the assault out of the normal
# order. What each one waives, and the card's own condition (Part 4 of the
# card texts in docs/CASTLE_FASE2_DISENO.md section 12):
#   TM-052 Master of Siege Artillery, second option: "Allows an immediate
#     assault to take place against a space besieged this same impulse by any
#     player. Attacker adds 1 extra die."
#   TM-055 Sabotaged Port Entrance: "Play to immediately initiate an assault on
#     a besieged fortified port space on behalf of the besieging power. Assault
#     may take place regardless of the presence of defending naval squadrons in
#     the port or adjacent sea zones, if the port was just placed under siege
#     this impulse, and even if the assaulting power is not the active power."
#   TM-095 Treachery! (an event): "Play against any fortified space that is currently
#     under siege, even a space where a besieging power does not meet the requirements
#     for assault (either because of a lack of a LOC or because of the presence of naval
#     units). Immediately initiate an assault by a besieging power ... If after the
#     assault, the besieging units still outnumber the units within: all defending units
#     are eliminated; defending leaders are captured; space becomes controlled by
#     besieging power." Every requirement is waived but the siege itself.
# The owner's rulings of 28 Dec 2026: a Response card's assault is outside the limit of one a space and
# impulse (15.1), whatever came before it and without using it up; and when a third player plays it, the
# besieger says which of his units make up the one formation (step "a_formation").
RESPONSE_ASSAULTS = ("TM-052", "TM-055")
IMMEDIATE = {"TM-052": ("previous", "once"), "TM-055": ("previous", "once", "blockade", "blockade_port"),
             "TM-095": ("previous", "blockade", "blockade_port", "loc", "once", "river", "units", "formation")}


def immediate_problem(gv, turn, sid: str, card: str, impulse: int, besieger: Optional[str] = None) -> Optional[dict]:
    """The card's own condition, as a requirement row (None when it has none)."""
    siege = SG.siege_of(gv, sid, besieger) or SG.sieges(gv).get(sid) or {}
    if card == "TM-055":
        port_space = bool((de._tm_board_def()["spaces"].get(sid) or {}).get("ports"))
        return {"code": "card", "ok": port_space, "refuse": True,
                "text": "Sabotaged Port Entrance: a besieged fortified port space"}
    if card == "TM-052":
        if siege.get("since_at"):
            same = siege["since_at"] == IMP.place_now(gv.get("tm_impulse"), turn)
        else:
            same = siege.get("turn") == turn and impulse <= int(siege.get("since_impulse") or 0)
        return {"code": "card", "ok": same, "refuse": False,
                "text": "Master of Siege Artillery: a space besieged this same impulse"}
    return None


def start(port, sid: str, picks: list, player: str, card: Optional[str] = None, played: bool = False,
          waived: Optional[str] = None, extra: Optional[dict] = None, enforce: bool = False) -> dict:
    """An assault by player's formation (picks); or, with card (IMMEDIATE),
    played by player for the besieging power: then the besieger assaults, with every
    besieging unit there if they are a single formation (15.1), or with those he
    chooses (step "a_formation", when another plays the card); picks: his own choice.
    enforce (a player, the rules enforced; never the moderator): the requirements
    the rulebook leaves no doubt about ("hard": the previous impulse, once an impulse,
    a single formation, the naval blockade, Seville's river port) are refused too;
    the line of communication stays a warning (audit, 14 Dec 2026)."""
    gv = port.gv()
    if E.state(gv):
        raise E.Refused("A move or an assault is being resolved; finish it first")
    by, choose = player, None
    if card:
        if card not in IMMEDIATE:
            raise E.Refused("That card does not start an assault")
        siege = SG.siege_of(gv, sid, by) or SG.sieges(gv).get(sid)      # his own, or the first besieger's
        if not siege:
            raise E.Refused("the space must be under siege (15.1)")
        if not played and not port.holds(by, card):          # played: already played as an event (Treachery!)
            raise E.Refused("You do not hold that card")
        player = siege["besieger"]
        if by != player or not picks:
            able = [q for q in siege["powers"] if q in E.INDEPENDENT_POWERS or SG.besiegeable(gv, port.turn(), sid, [q])]
            there = E.picks_of(gv, sid, able or siege["powers"])      # not the units of a power at peace with it (2.2)
            if picks and not E._within(there, picks):
                raise E.Refused("Choose the formation among the besieging units there")
            if by != player and card in RESPONSE_ASSAULTS and player in port.players():      # his units, his choice
                picks = there + _lent_leaders(gv, sid, player, there)
                choose = _formation_why(gv, sid, picks)
            picks = picks or there
    powers = E.mover_powers(picks)
    if not powers:
        raise E.Refused("Choose the formation that assaults")
    turn = port.turn()
    impulse = E._impulses(port, player)
    reqs = requirements(gv, turn, sid, player, powers, picks, impulse)
    if card:
        for r in reqs:
            if r["code"] in IMMEDIATE[card] and not r["ok"]:
                r["ok"], r["waived"] = True, card
        extra = immediate_problem(gv, turn, sid, card, impulse, player)
        if extra:
            reqs.append(extra)
    if waived:                                          # an assault the rules exempt (Maximilian's forces, 15)
        for r in reqs:
            if not r["ok"]:
                r["ok"], r["waived"] = True, waived
    if choose:                                          # the formation is still to be chosen
        reqs = [r for r in reqs if r["code"] != "formation"]
    hard = [r for r in reqs if not r["ok"] and (r["refuse"] or (enforce and r.get("hard")))]
    if hard:
        raise E.Refused("; ".join(r["text"] for r in hard))
    warn = [r["text"] for r in reqs if not r["ok"]]
    card_name = (port.play_out(by, card) if not played else card) if card else None
    how = {"card": card, "card_name": card_name, "by": by, "warnings": warn, "waived": [r["text"] for r in reqs if r.get("waived")]}
    if choose:
        inside, players = _defenders(port, gv, sid, powers)
        st = {"id": int(((gv.get("tm_engagement") or {}).get("id") or 0)) + 1, "kind": "assault", "turn": turn,
              "mover": player, "powers": powers, "war": E.war_powers(picks), "from": sid, "to": sid, "picks": picks, "warnings": warn,
              "battle": {"att": {"player": player, "powers": list(powers)}, "def": {"players": players, "powers": inside},
                         "cards": {"att": [], "def": []}, "di": 0, "roll": None, "notes": [], "immediate": card, "immediate_by": by},
              "step": "a_formation", "waiting": [player], "how": how,
              "pending": {"ask": "formation", "avail": picks, "too_many": choose}}
        port.save_gv(dict(port.gv(), tm_engagement=st))
        port.log("tm_engage_card", {"id": st["id"], "player": by, "card": card_name or card, "window": "a_formation",
                                    "effect": "an immediate assault; the besieger chooses his formation"})
        return E._advance(port)
    _begin(port, sid, picks, powers, player, how, extra)
    return E._advance(port)


def _lent_leaders(gv: dict, sid: str, player: str, there: list) -> list:
    """The army leaders there of the besieger's other power, who may lend his command (5.1), as picks."""
    has = {p["item"]["id"] for p in there if p.get("item")}
    return [{"item": {"kind": "leader", "id": m.get("id")}} for m in E._ms(gv)
            if m.get("space") == sid and E._is_army_leader(m) and m.get("id") not in has and E.power_player(gv, E._power(m)) == player]


def _formation_why(gv: dict, sid: str, picks: list) -> Optional[str]:
    """Why these units and leaders are no single formation (5.1), or None."""
    from .movecheck import formation_problem
    return formation_problem(*E.picked(gv, sid, picks), gv)


def _formation_chosen(port, st: dict, picks: list) -> dict:
    """The besieger's answer to "a_formation": the assault starts with those units."""
    gv, sid = port.gv(), st["to"]
    if not picks or not E._within(st["pending"]["avail"], picks):
        raise E.Refused("Choose the formation among the besieging units there")
    powers = E.mover_powers(picks)
    hard = [r for r in requirements(gv, st["turn"], sid, st["mover"], powers, picks, E._impulses(port, st["mover"]))
            if r["code"] in ("formation", "units") and not r["ok"]]
    if hard:
        raise E.Refused("; ".join(r["text"] for r in hard))
    return _begin(port, sid, picks, powers, st["mover"], st["how"], None, eid=st["id"])


def _begin(port, sid: str, picks: list, powers: list, player: str, how: dict, extra: Optional[dict], eid: Optional[int] = None) -> dict:
    """The formation known: the assault under way, written down and in the journal."""
    gv, turn, impulse = port.gv(), port.turn(), E._impulses(port, player)
    card, by, card_name, warn = how["card"], how["by"], how["card_name"], how["warnings"]
    gv, lent = E.lend(gv, {"turn": turn, "to": sid, "powers": powers, "war": E.war_powers(picks), "picks": picks})
    powers = lent["powers"]
    inside, players = _defenders(port, gv, sid, powers)
    st = {"id": eid or int(((gv.get("tm_engagement") or {}).get("id") or 0)) + 1, "kind": "assault", "turn": turn,
          "mover": player, "powers": powers, "war": E.war_powers(picks), "from": sid, "to": sid, "picks": picks, "warnings": warn,
          "battle": {"att": {"player": player, "powers": list(powers)},
                     "def": {"players": players, "powers": inside},
                     "cards": {"att": [], "def": []}, "di": 0, "roll": None, "notes": [],
                     **({"immediate": card, "immediate_by": by} if card else {})},
          "step": "a_rains", "waiting": [p for p in port.players() if p != player], "pending": {"cards": ["TM-059"]},
          # TM-059: "May not be used to stop Treachery!, Sabotaged Port Entrance or Master of Siege Artillery events"
          **({"step": "a_rains_done", "waiting": [], "pending": None} if card else {}),
          **(extra or {})}
    counts_ = card not in RESPONSE_ASSAULTS
    if counts_ and _alcacovas_rules(gv, powers):    # 20.4, the one repeated
        gv = dict(gv, tm_beltranejos_assaults={"turn": turn, "impulse": impulse,
                                               "spaces": _beltranejos_assaults(gv, turn, impulse) + [sid]})
    siege = SG.siege_of(gv, sid, player) or SG.sieges(gv).get(sid)
    if siege and counts_:
        now = _moment(gv, turn)
        gv = SG.put(gv, sid, siege["besieger"], dict(siege, assaults=list(siege.get("assaults") or []) + [impulse], assault_turn=turn))
        for x in SG.parties(SG.sieges(gv).get(sid)) if now else []:       # 15.1: the space's one assault, for its allies too
            gv = SG.put(gv, sid, x["besieger"], dict(x, assault_at=list(x.get("assault_at") or []) + [now]))
    port.save_gv(dict(gv, tm_engagement=st))
    port.log("tm_assault_start", {"id": st["id"], "player": player, "place": mv.place_name(sid),
                                  "what": E.describe(gv, sid, picks), "warnings": warn,
                                  "defenders": B.forces(gv, sid, inside)["total"],
                                  **({"card": card_name or card, "by": by,
                                      "waived": how["waived"]} if card else {})})
    return st


def _defenders(port, gv, sid: str, powers) -> Tuple[List[str], List[str]]:
    """The powers inside, and the players who defend: those with units there, and the one who controls
    the space, "always considered the defender in an assault" (15.1 step 4), with nobody inside too."""
    inside = SG.inside_powers(gv, sid, powers)
    players = B._players_of(gv, inside)
    holder = E.power_player(gv, E.board(gv, port.turn()).controller(sid))
    if holder and holder not in players and holder in port.players() and holder != E.power_player(gv, powers[0]):
        players = sorted(players + [holder], key=lambda p: E.IMPULSE.index(p))
    return inside, players


def _nasrid_defends(gv, st: dict) -> bool:
    """TM-001: "As a Nasrid defender of an assault": Nasrid units inside, or their space without any."""
    return "nasrid" in st["battle"]["def"]["powers"] or E.board(gv, st["turn"]).controller(st["to"]) == "nasrid"


def _more_militia(gv, st: dict, player: str, add: list) -> None:
    """In place on st: the attacker's militia just added there (Mercenary Militias) join the assault,
    as many as fit in the one formation (15.1 steps 2, 3 and the last paragraph; 5.1)."""
    from .movecheck import formation_problem
    att = st["battle"]["att"]
    for a in add:
        if player != att["player"] or a.get("space") != st["to"]:
            continue
        cls = f"{a['power']}|inf|M"
        for k in range(int(a["n"]), 0, -1):
            picks = [dict(p) for p in st["picks"]]
            old = next((p for p in picks if p.get("cls") == cls), None)
            if old:
                old["n"] += k
            else:
                picks.append({"cls": cls, "n": k})
            if formation_problem(*E.picked(gv, st["to"], picks), gv) is None:
                st["picks"] = picks
                for ps in ({id(x): x for x in (st["powers"], att["powers"])}).values():
                    if a["power"] not in ps:
                        ps.append(a["power"])
                break


def _siege_over(port, st: dict) -> bool:
    """15.3: "A siege is broken immediately if the besieging stack no longer contains more land units
    than are in the fortification", by a card before the dice too: then there is no assault. (The
    stack retreats with the recount of the sieges, sieges.check.)"""
    gv = port.gv()
    left = B.forces(gv, st["to"], st["battle"]["att"]["powers"])["total"]
    if st.get("maximilian") or left and (SG.siege_of(gv, st["to"], st["mover"]) is None or SG.holds(gv, st["to"], st["mover"])):
        return False
    st["step"], st["waiting"], st["pending"] = "done", [], None
    port.log("tm_engage_end", {"id": st["id"], "result": "the siege is broken before the dice: no assault" if left
                               else "no assault: the attacker has no units left"})
    return True


def advance(port, st: dict) -> dict:
    step = st["step"]
    b = st["battle"]
    if step == "a_rains_done":
        st["step"], st["waiting"], st["pending"] = "a_resp", list(port.players()), {"cards": sorted(B.RESP)}
        return st
    if step == "a_resp_done":
        # the units a card added or took away (step 2) count from here
        b["def"]["powers"], b["def"]["players"] = _defenders(port, port.gv(), st["to"], b["att"]["powers"])
        return st if _siege_over(port, st) else B.offer_trade(port, st, "a", "before", "a_traded")
    if step == "a_traded":
        if not _siege_over(port, st):                 # the trade of Holy War may have broken it too
            st["step"] = "a_catt"
        return st
    if step == "a_catt":
        st["waiting"], st["pending"] = [b["att"]["player"]], {"ask": "combat", "side": "att",
                                                              "cards": [c for c in COMBAT_ASSAULT if c != "TM-044"]}
        return st
    if step == "a_cdef":
        ps = b["def"]["players"]
        if b["di"] < len(ps):
            st["waiting"], st["pending"] = [ps[b["di"]]], {"ask": "combat", "side": "def", "cards": list(COMBAT_ASSAULT)}
        else:
            st["step"] = "a_roll"
        return st
    if step == "a_roll":
        return _roll(port, st)
    if step == "a_alhambra_done":
        return _after(port, st)
    if step == "a_after_done":
        r = b["roll"]
        other = "def" if r.get("first") == "att" else "att"
        if r.get("first") and other not in r:         # Surprise Attack: the losses of its roll, then the other side rolls
            st["step"] = "a_roll"
            if r[r["first"]]["hits"] and b[other]["powers"]:
                B._queue_losses(port, st, other, r[r["first"]]["hits"], first_cav=False, then="a_roll", half=False, step="a_losses")
            return st
        return _casualties(port, st)
    if step == "a_losses":
        return B.ask_losses(port, st)
    if step == "a_result":
        return _result(port, st)
    if step == "a_sack_done":
        st["step"], st["waiting"], st["pending"] = "done", [], None
        port.log("tm_engage_end", {"id": st["id"], "result": "the assault took the space"})
        return st
    raise RuntimeError(f"assault: unknown step {step}")


def _roll(port, st: dict) -> dict:
    gv = port.gv()
    b = st["battle"]
    sid = st["to"]
    fa = counts(gv, sid, st["picks"], b["att"]["powers"])
    fd = B.forces(gv, sid, b["def"]["powers"])
    defended = fd["total"] > 0
    ca, cd = b["cards"]["att"], b["cards"]["def"]
    surprise = ("att" if "TM-046" in ca and "TM-046" not in cd else "def" if "TM-046" in cd and "TM-046" not in ca else None)
    r = b.get("roll") or {}
    if surprise and not r.get("first"):
        if surprise == "att":
            dice = port.roll(max(0, attacker_dice(fa, defended, ca, b.get("immediate"))), "TM 15.1 assault (Surprise Attack: the attacker first)")
            h, src = de._tm_hits(dice, 0, 0), 0
        else:
            n, src = defender_dice(fd, cd)
            dice = port.roll(max(0, n), "TM 15.1 assault (Surprise Attack: the defender first)")
            h = de._tm_hits(dice, src, 0)
        b["roll"] = {"first": surprise, surprise: {"dice": dice, "hits": h, "src": src}, "led": True}
        port.log("tm_battle_surprise", {"id": st["id"], "side": surprise, "dice": dice, "hits": h})
        # Leadership of the side that rolled, "before the opponent rolls" (TM-051)
        st["step"], st["waiting"], st["pending"] = "a_after", B.surprise_players(port, b), {"cards": ["TM-051"], "first": True}
        return st
    if surprise:
        other = "def" if surprise == "att" else "att"
        if other == "att":
            dice = port.roll(max(0, attacker_dice(fa, defended, ca, b.get("immediate"))), "TM 15.1 assault: attacker")
            r["att"] = {"dice": dice, "hits": de._tm_hits(dice, 0, 0)}
        else:
            n, src = defender_dice(fd, cd)
            dice = port.roll(max(0, n), "TM 15.1 assault: defender")
            r["def"] = {"dice": dice, "hits": de._tm_hits(dice, src, 0), "src": src}
        r["applied"] = {other: r[surprise]["hits"]}
    else:
        a_d = port.roll(max(0, attacker_dice(fa, defended, ca, b.get("immediate"))), "TM 15.1 assault: attacker")
        n, src = defender_dice(fd, cd)
        d_d = port.roll(max(0, n), "TM 15.1 assault: defender")
        r = {"att": {"dice": a_d, "hits": de._tm_hits(a_d, 0, 0)}, "def": {"dice": d_d, "hits": de._tm_hits(d_d, src, 0), "src": src}}
    r["defended"] = defended
    b["roll"] = r
    port.log("tm_assault_roll", {"id": st["id"], "place": mv.place_name(sid),
                                 "attacker": {"dice": r["att"]["dice"], "hits": r["att"]["hits"]},
                                 "defender": {"dice": r["def"]["dice"], "hits": r["def"]["hits"]},
                                 "cards": {"att": [B.COMBAT[c] for c in ca], "def": [B.COMBAT[c] for c in cd]},
                                 "defended": defended})
    b["alhambra"] = _nasrid_defends(gv, st) and surprise != "att"         # after an attacker's Surprise Attack, his hits were taken already
    b["led"] = B.surprise_players(port, b) if surprise and r.get("led") else []        # their Leadership was before this roll (TM-051)
    return _dice_changed(port, st)


def _dice_changed(port, st: dict, still: Optional[list] = None) -> dict:
    """The dice are on the table, or a card has just changed them: The Alhambra of Granada first, to the
    Nasrid defender who holds it (everybody knows whether he does), while there are hits of the attacker
    to undo; the other cards after his answer. still: once a card has changed the dice, who had not
    answered yet; those who had are asked again only if they hold a card for it."""
    b = st["battle"]
    b["still"] = still
    who = [p for p in b["def"]["players"] if port.holds(p, "TM-001")] if b.get("alhambra") and b["roll"]["att"]["hits"] else []
    if not who:
        return _after(port, st)
    st["step"], st["waiting"], st["pending"] = "a_alhambra", who, {"cards": ["TM-001"]}
    return st


def _after(port, st: dict) -> dict:
    b = st["battle"]
    st["step"], st["pending"] = "a_after", {"cards": ["TM-051", "TM-052"]}
    if b.get("led"):
        st["pending"]["led"] = list(b["led"])
    still = b.get("still")
    st["waiting"] = [p for p in port.players() if still is None or p in still or any(port.holds(p, c) for c in W.may_answer(st, p))]
    return st if st["waiting"] else window_closed(port, st)


def _casualties(port, st: dict) -> dict:
    b = st["battle"]
    r = b["roll"]
    to_att = r["def"]["hits"] - (r.get("applied") or {}).get("att", 0)
    to_def = r["att"]["hits"] - (r.get("applied") or {}).get("def", 0)
    st["loss_queue"] = []
    if to_def > 0 and b["def"]["powers"]:
        B._queue_losses(port, st, "def", to_def, first_cav=False, then="a_result", half=False, step="a_losses")
    if to_att > 0:
        B._queue_losses(port, st, "att", to_att, first_cav=False, then="a_result", half=False, step="a_losses")
    if not st.get("loss_queue"):
        st["step"] = "a_result"
    return st


def _result(port, st: dict) -> dict:
    """15.1 steps 9 and 10."""
    gv = port.gv()
    b = st["battle"]
    sid = st["to"]
    r = b["roll"]
    left_def = B.forces(gv, sid, b["def"]["powers"])["total"] if b["def"]["powers"] else 0
    left_att = B.forces(gv, sid, b["att"]["powers"])
    success = r["att"]["hits"] >= 1 and left_def == 0 and left_att["total"] >= 1
    if not success and b.get("immediate") == "TM-095" and left_att["total"] > left_def:
        # Treachery!: the besiegers still outnumber those inside: the defenders are all eliminated
        # (its squadrons are lost in an assault: _take sends them to the Turn Track, 17.3)
        gone = [m for m in E._ms(gv) if E._is_land_unit(m) and m.get("space") == sid and E._power(m) in b["def"]["powers"]]
        gv = dict(gv, tm_markers=[m for m in E._ms(gv) if m not in gone])
        port.save_gv(dict(gv, tm_engagement=st))
        if not st.get("control_to"):                  # here again once the marker is chosen: written down already
            port.log("tm_assault_treachery", {"id": st["id"], "place": mv.place_name(sid), "eliminated": sum(int(m.get("v") or 1) for m in gone)})
        success = True
    if success:
        gain = _may_gain(gv, st)
        if len(gain) > 1 and not st.get("control_to"):       # the player chooses the marker (12.2, 20.8)
            st["step"], st["waiting"] = "a_control", [b["att"]["player"]]
            st["pending"] = {"ask": "control", "powers": [{"value": q, "label": mv.power_name(q)} for q in gain]}
            return st
        gv, info = _take(gv, st)
        port.save_gv(dict(gv, tm_engagement=st))
        port.log("tm_assault_result", dict({"id": st["id"], "place": mv.place_name(sid), "success": True}, **info))
        if st.get("maximilian"):
            from .maximilian import after_assault       # 20.7 step 2: the city is his independents'
            after_assault(port, st, True)
            st["step"], st["waiting"], st["pending"] = "done", [], None
            port.log("tm_engage_end", {"id": st["id"], "result": "Maximilian's assault took the space"})
            return st
        st["step"], st["waiting"], st["pending"] = "a_sack", [b["att"]["player"]], {"cards": ["TM-056"]}
        return st
    info = {"id": st["id"], "place": mv.place_name(sid), "success": False}
    if left_att["total"] == 0 and left_att["leaders"]:
        gv, where = displace(gv, st["turn"], left_att["leaders"], b["att"]["powers"])
        info["displaced"] = where
        port.save_gv(dict(gv, tm_engagement=st))
    port.log("tm_assault_result", info)
    if st.get("maximilian"):
        from .maximilian import after_assault
        after_assault(port, st, False)
    st["step"], st["waiting"], st["pending"] = "done", [], None
    port.log("tm_engage_end", {"id": st["id"], "result": "the assault failed"})
    return st


def _algiers_free(gv: dict, sid: str) -> bool:
    """20.2: "No power can control this space while it is independent"."""
    return sid == "algiers" and not gv.get("algiers_regency")


def _may_gain(gv: dict, st: dict) -> List[str]:
    """The powers whose control marker the attacker may place on taking the space: those of
    his own units left in the formation (12.2; "a French or Catalan control marker as desired
    by the French player", 20.8). One Spain: the same marker."""
    if st.get("maximilian") or _algiers_free(gv, st["to"]):
        return []
    units, _l = E.picked(gv, st["to"], st["picks"])
    out: List[str] = []
    for q in sorted({E._power(m) for m in units}):
        if E.player_of(q) == st["battle"]["att"]["player"]:
            q = E.control_for(gv, q, st["to"])
            if q not in out and not (q in SPANISH and set(out) & set(SPANISH)):
                out.append(q)
    return out


def _take(gv: dict, st: dict) -> Tuple[dict, dict]:
    """A successful assault: control, captured leaders, the defender's ships away."""
    d = de._tm_board_def()
    b = st["battle"]
    sid = st["to"]
    gv = copy.deepcopy(gv)
    ms = E._ms(gv)
    units, _l = E.picked(gv, sid, st["picks"])
    by_power: Dict[str, int] = {}
    for m in units:
        q = E.control_power(gv, E._power(m))              # an allied minor's units win it for its ally (9.2)
        by_power[q] = by_power.get(q, 0) + int(m.get("v") or 0)
    power = max(sorted(by_power), key=lambda p: by_power[p]) if by_power else E.control_power(gv, b["att"]["powers"][0])
    power = st.get("control_to") or E.control_for(gv, power, sid)   # 20.8: chosen; 20.1, 9.4: whose marker
    b["prev_owner"] = E.power_player(gv, E.board(gv, st["turn"]).controller(sid))     # for Sack
    b["prev_key"] = de._tm_is_key(sid, gv)
    from . import papal_front as PF
    # an inactive Papacy's own units (21.7, Threat to Rome) take the space for the Papacy
    if sid == "paris" and power != "france":              # 20.7: its control is France's alone
        b["no_control"] = "the control of Paris is France's alone (20.7)"
    elif _algiers_free(gv, sid):                          # the siege is over all the same: nobody is left to assault
        b["no_control"] = "Algiers is independent until the Algiers Regency (20.2)"
        gv["tm_sieges"] = {s: x for s, x in SG.sieges(gv).items() if s != sid}
    elif power == "papacy" and E.power_player(gv, power) is None or PF.may_control(gv, st.get("mover") or E.player_of(power), sid):
        de._tm_set_control(ms, d, sid, power)
    else:                                                 # the Papacy addendum, 9: the units inside eliminated, Rome not taken
        b["no_control"] = "not at war with the Papacy before the assault (the Papacy addendum)"
    caught, removed, away = [], [], []
    inside = SG.inside_powers(gv, sid, b["att"]["powers"])
    for m in list(ms):
        if m.get("space") != sid:
            continue
        p = E._power(m)
        # the defender's ships and naval leader, with no garrison inside too (15.1 step 9)
        theirs = p not in b["att"]["powers"] and not any(E.friendly(gv, q, p) for q in b["att"]["powers"])
        info = (d["leaders"].get(m.get("id")) or {}) if m.get("kind") == "leader" else {}
        if info.get("naval") and theirs:
            m["space"] = "turn_track"
            away.append(info.get("name", m.get("id")))
        elif m.get("kind") == "leader" and not info.get("naval") and p in inside:
            caught.append(m.get("id"))
        elif m.get("kind") == "unit" and (d["catalog"].get(m.get("ctype")) or {}).get("unit") == "ns" and theirs:
            m["space"] = "turn_track"
            away.append(mv.cls_short(sp._cls(m), int(m.get("v") or 1)))
    gv["tm_markers"] = ms
    if caught and (st.get("maximilian") or E.guanches(b["att"]["powers"])):
        # independents take no prisoners: the leaders go to the Turn Track (14 step 9)
        gv["tm_markers"] = [dict(m, space="turn_track") if m.get("kind") == "leader" and m.get("id") in caught and m.get("space") == sid
                            else m for m in gv["tm_markers"]]
        caught = []
    elif caught:
        gv = E.capture(gv, caught, b["att"]["player"])
        removed = [i for i in caught if i in E.REMOVED_IF_CAPTURED]
        caught = [i for i in caught if i not in removed]
    return gv, {"control": None if b.get("no_control") else mv.power_name(power),
                "captured": [d["leaders"].get(i, {}).get("name", i) for i in caught],
                "removed": [d["leaders"].get(i, {}).get("name", i) for i in removed], "turn_track": away, **({"no_control": b["no_control"]} if b.get("no_control") else {})}


def displace(gv: dict, turn: int, leader_ids: list, powers) -> Tuple[dict, dict]:
    """12.5: to the nearest fortified space of their power or their player (events.displaced_to); their
    owner may choose another as near, or a controlled home key (events.ask_displaced)."""
    from . import events as EV
    d = de._tm_board_def()
    gv = copy.deepcopy(gv)
    out, went = {}, {}
    for m in gv.get("tm_markers") or []:
        if m.get("kind") != "leader" or m.get("id") not in leader_ids:
            continue
        p = (d["leaders"].get(m.get("id")) or {}).get("power")
        start = m.get("space")
        hits = EV.displaced_to(gv, turn, start, p, leader=m.get("id"))
        if hits:
            m["space"] = hits[0]
            went.setdefault(start, []).append((m, p, False, hits))
            out[(d["leaders"].get(m.get("id")) or {}).get("name", m.get("id"))] = mv.place_name(hits[0])
    for start, rows in went.items():
        EV.ask_displaced(gv, turn, start, rows)
    return gv, out


# ── answers ──────────────────────────────────────────────────────────────────

WINDOW_STEPS = ("a_rains", "a_resp", "a_cancel", "a_alhambra", "a_after", "a_sack")


def window_closed(port, st: dict) -> dict:
    step = st["step"]
    b = st["battle"]
    st["waiting"], st["pending"] = [], None
    if step == "a_rains":
        st["step"] = "a_rains_done"
    elif step == "a_resp":
        st["step"] = "a_resp_done"
    elif step in ("a_alhambra", "a_after"):
        st["step"] = step + "_done"
    elif step == "a_sack":
        st["step"] = "a_sack_done"
    elif step == "a_cancel":
        st["step"] = b.pop("cancel_of", {}).get("back", "a_catt")
    return st


def answer(port, st: dict, player: str, action: str, data: dict) -> dict:
    b = st["battle"]
    step, ctx = st["step"], st.get("pending") or {}
    gv = port.gv()
    if step in WINDOW_STEPS:
        if action == "pass":
            st["waiting"] = [p for p in st["waiting"] if p != player]
            if not st["waiting"]:
                st = window_closed(port, st)
            return st
        if action != "card":
            raise E.Refused("Answer pass, or play a card")
        nid = data.get("nid") or (ctx.get("cards") or [None])[0]
        if nid not in (ctx.get("cards") or []):
            raise E.Refused("That card does not answer this")
        if nid == "TM-001" and player not in b["def"]["players"]:
            raise E.Refused("The Alhambra of Granada is played by the Nasrid defender")
        if nid == "TM-051" and player != b["att"]["player"] and player not in b["def"]["players"]:
            raise E.Refused("Leadership is played by a side in the assault")
        if nid == "TM-051" and player in (ctx.get("led") or []):
            raise E.Refused("After a Surprise Attack, Leadership is played before the opponent rolls (TM-051)")
        if step == "a_cancel" and ctx.get("by") == player:
            raise E.Refused("You cannot cancel your own card")
        if not port.holds(player, nid):
            raise E.Refused("That card is not in your hand")
        if step == "a_resp":
            data = B.check_resp(port, st, player, nid, data)    # before the card is spent
        if step == "a_after" and nid == "TM-051":
            B.check_leadership(gv, st, player, data)
        name = port.play_out(player, nid)
        port.log("tm_engage_card", {"id": st["id"], "player": player, "card": name, "window": step,
                                    **(B.resp_effect(gv, data) if step == "a_resp" else {})})
        return _card(port, st, player, nid, data)
    if step == "a_formation":
        if action != "formation":
            raise E.Refused("Choose the formation that assaults")
        return _formation_chosen(port, st, data.get("picks") or [])
    if step in ("a_catt", "a_cdef"):
        if action == "done":
            st["waiting"], st["pending"] = [], None
            if step == "a_catt":
                st["step"], b["di"] = "a_cdef", 0
            else:
                b["di"] += 1
            return st
        if action != "card":
            raise E.Refused("Play a Combat card, or done")
        nid = data.get("nid")
        side = ctx["side"]
        if nid not in COMBAT_ASSAULT:
            raise E.Refused("Not a Combat card for an assault")
        if nid == "TM-044" and side != "def":
            raise E.Refused("Fierce Defense is played by the defender")
        if nid in b["cards"][side]:
            raise E.Refused("Already played in this assault")
        if not port.holds(player, nid):
            raise E.Refused("That card is not in your hand")
        name = port.play_out(player, nid)
        port.log("tm_engage_card", {"id": st["id"], "player": player, "card": name, "window": step})
        b["cards"][side].append(nid)
        b["cancel_of"] = {"nid": nid, "side": side, "back": step}
        st["step"] = "a_cancel"
        st["waiting"] = [p for p in port.players() if p != player]
        st["pending"] = {"cards": B.cancel_cards(port), "by": player, "card": B.COMBAT[nid]}
        return st
    if step == "a_losses":
        lo = st["loss_queue"][0]
        if action != "losses":
            raise E.Refused("Choose the units lost")
        picks = data.get("picks") or []
        why = B.why_illegal(gv, lo["space"], lo["powers"], lo["n"], False, picks, False, lo.get("split", False))
        if why:
            raise E.Refused("Not these losses: " + why)
        B._take(port, st, lo, picks, auto=False)
        return st
    if step == "a_trade":
        return B.trade_answered(st, action)
    if step == "a_control":
        if action != "control" or data.get("power") not in [x["value"] for x in ctx.get("powers") or []]:
            raise E.Refused("Choose which of your powers gains control of the space (12.2, 20.8)")
        st["control_to"] = data["power"]
        st["step"], st["waiting"], st["pending"] = "a_result", [], None
        return st
    raise E.Refused("Nothing to answer at this step")


def _card(port, st: dict, player: str, nid: str, data: dict) -> dict:
    b = st["battle"]
    step = st["step"]
    gv = port.gv()
    if step == "a_rains":                              # Torrential Rains: the assault is prohibited
        st["step"], st["waiting"], st["pending"] = "done", [], None
        port.save_gv(_not_assaulted(gv, st))
        port.log("tm_engage_end", {"id": st["id"], "result": "Torrential Rains: no assault this impulse (2 CP lost)"})
        if not st.get("maximilian"):
            E.rained(port, st)
        return st
    if step == "a_cancel":
        c = b.pop("cancel_of", {})
        if c.get("nid") in b["cards"].get(c.get("side"), []):
            b["cards"][c["side"]].remove(c["nid"])
        port.log("tm_battle_cancel", {"id": st["id"], "player": player, "cancelled": B.COMBAT.get(c.get("nid"), c.get("nid"))})
        st["step"], st["waiting"], st["pending"] = c.get("back", "a_catt"), [], None
        return st
    if step == "a_resp":
        gv = B._adjust(gv, data.get("remove") or [], data.get("add") or [])
        _more_militia(gv, st, player, data.get("add") or [])
        st["waiting"] = W.replied(gv, st, player, nid, port.holds, getattr(port, "has_cards", None))
        port.save_gv(dict(gv, tm_engagement=st))
        if not st["waiting"]:
            st = window_closed(port, st)
        return st
    if step in ("a_alhambra", "a_after"):              # the Alhambra in a_after: a window open since before 28 Dec 2026
        r = b["roll"]
        dice_changed = True
        if nid == "TM-001":                            # the Alhambra: the attacker rerolls with three fewer dice
            # all of them, the ones a card added too; the three come off the ordinary dice first, and Master of
            # Siege Artillery's still hit on 3 or more (the owner's ruling of 26 Dec 2026)
            plain, extra = len(r["att"]["dice"]), len(r["att"].get("siege") or [])
            off = min(3, plain)
            plain, extra = plain - off, max(0, extra - (3 - off))
            dice = port.roll(plain, "TM The Alhambra of Granada: the attacker rerolls with three fewer dice")
            siege = port.roll(extra, "TM The Alhambra of Granada: Master of Siege Artillery's dice again, hitting on 3-6") if extra else []
            before = r["att"]["hits"]
            sure = int(r["att"].get("sure") or 0)        # a leader's, given up for them: no dice, they stay
            r["att"] = {"dice": dice, "hits": de._tm_hits(dice, 0, 0) + sum(1 for x in siege if x >= 3) + sure, **({"siege": siege} if siege else {}),
                        **({"sure": sure} if sure else {})}
            port.log("tm_assault_alhambra", {"id": st["id"], "player": player, "dice": dice, "hits": r["att"]["hits"], "before": before,
                                             **({"siege": siege} if siege else {})})
        elif nid == "TM-052":                            # Master of Siege Artillery: 3 more attacking dice, hitting on 3-6
            dice = port.roll(3, "TM Master of Siege Artillery")
            add = sum(1 for x in dice if x >= 3)
            r["att"]["hits"] += add
            r["att"]["siege"] = dice
            port.log("tm_assault_siege_master", {"id": st["id"], "player": player, "dice": dice, "added": add})
        else:                                          # Leadership
            side = "att" if player == b["att"]["player"] else "def"
            if (data.get("option") or "reroll") == "reroll":
                # Master of Siege Artillery's too, which missed on 1 and 2 (as with the Alhambra above)
                misses = B.missed(r[side]["dice"], {"src": r[side].get("src") or 0, "min": 5}) \
                    + sum(1 for x in r[side].get("siege") or [] if x < 3)
                dice = port.roll(misses, "TM Leadership: the dice that missed again, hitting on 5-6")
                add = sum(1 for x in dice if x >= 5)
                r[side]["hits"] += add
                port.log("tm_battle_leadership", {"id": st["id"], "player": player, "reroll": dice, "added": add})
            else:
                lid = data.get("leader")              # check_leader, before the card was spent
                br = int((de._tm_board_def()["leaders"].get(lid) or {}).get("battle") or 0)
                r[side]["hits"] += br + 1
                r[side]["sure"] = int(r[side].get("sure") or 0) + br + 1
                dice_changed = False
                gv = copy.deepcopy(gv)
                gv["tm_markers"] = [m for m in gv.get("tm_markers") or [] if not (m.get("kind") == "leader" and m.get("id") == lid)]
                port.save_gv(dict(gv, tm_engagement=st))
                port.log("tm_battle_leadership", {"id": st["id"], "player": player, "added": br + 1, "removed": True,
                                                  "leader": de._tm_board_def()["leaders"].get(lid, {}).get("name", lid)})
        if dice_changed and not (st.get("pending") or {}).get("first"):
            return _after(port, st) if step == "a_alhambra" else _dice_changed(port, st, [p for p in st["waiting"] if p != player])
        st["waiting"] = W.replied(port.gv(), st, player, nid, port.holds, getattr(port, "has_cards", None))
        if not st["waiting"]:
            st = window_closed(port, st)
        return st
    if step == "a_sack":                               # Sack: the dice, the resource and the cards
        sid = st["to"]
        key = b.get("prev_key") or (de._tm_board_def()["spaces"].get(sid) or {}).get("type") == "key"      # Tui was one (20.4)
        draw = getattr(port, "draw_to_hand", None)
        d1 = port.roll(1, "TM Sack: a card from the deck on 5-6")
        out = {"id": st["id"], "player": player, "naval_resource": True, "deck": d1, "deck_card": d1[0] >= 5}
        if draw:
            out["resource_given"] = bool(draw(player, "naval"))
            if out["deck_card"]:
                out["deck_card_given"] = bool(draw(player, "main"))
        prev = b.get("prev_owner")
        if key and prev and prev != player and prev in E.IMPULSE:
            d2 = port.roll(1, "TM Sack: a card from the previous owner's hand on 5-6")
            out.update(hand=d2, hand_card=d2[0] >= 5, from_player=prev)
            steal = getattr(port, "steal_card", None)
            if out["hand_card"] and steal:
                out["hand_card_given"] = bool(steal(prev, player))
        port.log("tm_assault_sack", out)
        st = window_closed(port, st)
        return st
    return st

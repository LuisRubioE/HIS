"""TM: is this move within the rules? (Phase 2, PR 5; docs/CASTLE_FASE2_DISENO.md
section 13). Every check only WARNS (G3, "avisa"): the move is made and the
journal and the game's Problems list say what it broke, so the warnings can be
measured in real games before any of them refuses.

What it checks, from the printed rulebook:
  land moves (13 and 13.1):
    - the destination is adjacent (over a pass it costs 2 CP: noted, not a
      warning), or it is a naval transport (16.3);
    - a single formation (5.1): the leaders' command (four with none; one
      leader's rating plus one cavalry; the two best, but Ferdinand and the
      Great Captain never add up, plus one cavalry), artillery and leaders not
      counted; two major powers only under a leader who commands both;
    - the destination's control: own, independent, or a power the mover is at
      war or allied with;
    - the units already there: allies only, enemies only, the enemy
      controller's side, or a siege where the mover sides with one side
      against the other; independent regulars never stop it;
    - army leaders alone never enter an enemy space or enemy units;
    - no unit enters a Plague space (and leaving one, the dice: noted);
    - besiegers do not move in the impulse they laid the siege (the impulse
      counted as in 4b: cards played and passes);
  the Strait of Gibraltar (2.4, 20.1): its two passes only with a friendly
    space at one end (south to north a normal connection for the Muslim who
    holds Gibraltar); Castile and the Nasrids fight in Gibraltar without a war,
    entering from Jerez and Sohail (or by sea), Aragonese and North African
    units not at all while they are not at war;
  naval transport (16.3): five land units at most (artillery and cavalry
    count), a naval unit of the mover in every Sea Zone crossed, no enemy
    naval unit in the destination port; the special Castilian move to the
    Canary Islands (4 CP) needs none;
  naval moves (16.1): to an adjacent port or Sea Zone (the straits of
    Gibraltar and Messina only with a controller on the mover's side); into
    another player's port only to attack enemy naval units there; naval
    leaders go with a naval unit of their power and never stay behind alone.

Not checked (said in the design doc): Naos and the Exploration Map; a
formation that lost a field battle (or a naval combat) earlier in the impulse
(the impulse is not kept until PR 9); permission to pass a strait; CP.
"""
from typing import Dict, List, Optional, Tuple

from ... import deck_engine as de
from . import engagement as E
from . import moves as mv
from . import spring as sp

# 21.8, 9.4: independent spaces may be entered at any time, and "the Guanches
# can be attacked without a declaration of war like the Independents"; tribal
# units are independents too (21.8).
INDEPENDENT = (None,) + E.INDEPENDENT_CONTROL          # with Ragusa's and Tunis's homes: 21.8
STRAITS = {frozenset(("alboran", "cadiz")): ("tangier", "ceuta", "gibraltar"),
           frozenset(("tyrrhenian", "central_med")): ("messina",)}
CANARY_SEA = "canaries"
STRAIT_PASSES = {frozenset(("ceuta", "gibraltar")), frozenset(("tangier", "gibraltar"))}
MUSLIM = ("north_africa", "nasrid")
TRANSPORT_MAX = 5


def _d():
    return de._tm_board_def()


def _raw():
    return mv.raw()


def _seas() -> Dict[str, dict]:
    return {z["id"]: z for z in _raw().get("seas", []) if not str(z.get("id", "")).startswith("ocean_")}


def _space(sid: str) -> dict:
    return _d()["spaces"].get(sid) or {}


def kind(pid: str) -> Optional[str]:
    """'space' (a land space on the main map), 'sea' (a Sea Zone), or None (a box, a settlement, an Ocean Zone)."""
    if pid in _d()["spaces"]:
        return "space"
    if pid in _seas():
        return "sea"
    return None


def ports_of(sid: str) -> List[str]:
    return list(_space(sid).get("ports") or [])


def _movers_player(gv, powers) -> Optional[str]:
    """The player who commands them, an active minor's ally among them (21.3)."""
    return next((E.power_player(gv, p) for p in powers or [] if E.power_player(gv, p)), None)


def river_open(gv, turn, sid: str, powers) -> bool:
    """16.8: Seville, an inland river port, reaches the Gulf of Cadiz only for a
    power that controls Jerez, or is allied to the power that does and that lets
    it through (asked and granted: games/tm/passage.py)."""
    from . import passage as PS
    river = _space(sid).get("riverPort")
    if not river:
        return True
    ctrl = E.held_by(gv, turn, river)
    mine = _movers_player(gv, powers)
    if ctrl and (ctrl in powers or mine and E.power_player(gv, ctrl) == mine):
        return True
    return _on_side(gv, powers, ctrl) and PS.granted(gv, turn, mine, "jerez")


def port_seas(gv, turn, sid: str, powers) -> List[str]:
    """The Sea Zones a port reaches for these powers (16.1, 16.8)."""
    return ports_of(sid) if river_open(gv, turn, sid, powers) else []


def sea_link(a: str, b: str) -> Optional[str]:
    """The border between two Sea Zones: 'blue', 'direct', 'conditional', or None."""
    for x in _raw().get("seaAdjacency", []):
        if {x.get("a"), x.get("b")} == {a, b}:
            return x.get("border")
    return None


def _player(power: Optional[str]) -> Optional[str]:
    return E.player_of(power) if power else None


def _on_side(gv, powers, other: Optional[str]) -> bool:
    """other is one of these powers, the same player's, or an ally."""
    return bool(other) and any(other == p or E.friendly(gv, p, other) for p in powers)


def _enemy(gv, powers, other: Optional[str], sid: Optional[str] = None) -> bool:
    """An enemy there (E.enemy); in some home spaces, the attacks on (and by) the limited powers of 9.4."""
    if E.guanches(powers) and other not in INDEPENDENT:
        return True                                   # 21.8: every power in the Canaries
    return any(E.enemy(gv, p, other, sid, limited=True) for p in powers)


def _naval_powers_at(gv, pid: str) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for m in E._ms(gv):
        if m.get("kind") == "unit" and m.get("space") == pid:
            c = _d()["catalog"].get(m.get("ctype")) or {}
            if c.get("unit") == "ns":
                q = m.get("lent_to") or c.get("power")              # a lent squadron is the receiver's (9.2)
                out[q] = out.get(q, 0) + int(m.get("v") or 0)
    return out


def _has_ships(gv, pid: str, player: str) -> bool:
    return any(E.power_player(gv, q) == player and n > 0 for q, n in _naval_powers_at(gv, pid).items())


def _enemy_ships(gv, pid: str, powers) -> bool:
    """Enemy naval units there: also with Portugal and Spain at war at sea only (20.4), and
    Ragusa's squadron, everybody's enemy in its port (21.8)."""
    from . import naval as N
    return any(n > 0 and (_enemy(gv, powers, q) or any(N.naval_war(gv, p, q) for p in powers))
               for q, n in _naval_powers_at(gv, pid).items())


def _carriers(gv, turn, pid: str, player: str, powers) -> bool:
    """16.3: "naval units controlled by the active power": of the formation's own fleet, not of
    its player's other power (that one lends them, 9.2 c)."""
    from . import naval as N
    if not powers:
        return _has_ships(gv, pid, player)
    return bool(N.fleet_at(gv, turn, pid, powers))


def strait_open(gv, turn, a: str, b: str, powers) -> bool:
    keys = STRAITS.get(frozenset((a, b)))
    if not keys:
        return True
    bd = E.board(gv, turn)
    if any(_on_side(gv, powers, E.holder(gv, bd.controller(s))) for s in keys):
        return True
    from . import passage as PS                       # 2.4: or one of them lets you through
    return PS.granted(gv, turn, _movers_player(gv, powers), PS.SEAS[frozenset((a, b))])


def _power_of_unit(m) -> Optional[str]:
    return de._tm_unit_power(m, _d())


# ── 5.1 a single formation ───────────────────────────────────────────────────

def formation_problem(units: list, leaders: list, gv: Optional[dict] = None) -> Optional[str]:
    """Why these land units and army leaders are not one formation (5.1), or None. With gv,
    an active minor's units are its ally's (21.3)."""
    cat = _d()["catalog"]
    powers = {(cat.get(m.get("ctype")) or {}).get("power") for m in units}
    players = {E.power_player(gv, p) for p in powers} - {None}
    if len(players) > 1:
        return "units of two players in one formation (5.1)"
    lids = [m.get("id") for m in leaders]
    as_ = {sp.major_of(gv, p) if p == "nasrid" else sp.formation_as(gv, p) for p in powers if p}      # the exiles: 22.1
    if {"morisco", "north_africa"} <= as_:
        return "Moriscos never form with North African units, whoever leads them (20.1)"
    for a in sorted(as_):
        b = sp.COMPANION.get(a)
        if b in as_ and sp.major_of(gv, a) != sp.major_of(gv, b) and not any({a, b} <= sp.MULTI.get(l, set()) for l in lids):
            names = ", ".join(sorted({(_d()["leaders"].get(l) or {}).get("name", l)
                                      for l, ps in sp.MULTI.items() if {a, b} <= ps}))
            return (f"{mv.power_name(a)} and {mv.power_name(b)} units together only under a leader who "
                    f"commands both ({names}) (5.1)")
    if "guanche" in powers and (len(powers) > 1 or any(x != "bencomo" for x in lids)):
        return "the Guanches form no formation with other units or leaders (21.8)"
    n, cav = sp._count(units)
    lim, bonus = sp.formation_limit(leaders, units, gv)
    if n > lim + (bonus if cav else 0):
        return f"a formation of {n} units; its leaders allow {lim}{' plus one cavalry' if bonus else ''} (5.1)" \
            + ("; on his red side Ferdinand commands only Aragonese units (20.5)"
               if "ferdinand_aragon" in lids and "castile" in powers else "")
    return None


# ── 16.3 naval transport ─────────────────────────────────────────────────────

def transport_path(gv, frm: str, to: str, player: str, turn: int = 1, powers=()) -> Optional[List[str]]:
    """The Sea Zones a formation crosses from port frm to port to, each holding a
    naval unit of the powers' own fleet (16.3), shortest first; None if there is none."""
    own = list(powers)
    powers = own or [player]
    starts = [z for z in port_seas(gv, turn, frm, powers) if z in _seas() and _carriers(gv, turn, z, player, own)]
    ends = set(port_seas(gv, turn, to, powers))
    seas = _seas()
    prev = {z: None for z in starts}
    queue = list(starts)
    while queue:
        z = queue.pop(0)
        if z in ends:
            path = [z]
            while prev[path[0]]:
                path.insert(0, prev[path[0]])
            return path
        for y in seas:
            if y in prev or not sea_link(z, y) or not _carriers(gv, turn, y, player, own):
                continue
            if sea_link(z, y) == "conditional" and not strait_open(gv, turn, z, y, powers):
                continue                              # 2.4: Gibraltar or Messina closed to them
            prev[y] = z
            queue.append(y)
    return None


def _canary_move(gv, turn, frm: str, to: str, powers) -> bool:
    """16.3, the special Castilian transport: a controlled home port on the Gulf of
    Cadiz to a Castilian-controlled Canary port, with no naval units (4 CP)."""
    if set(powers) != {"castile"}:
        return False
    bd = E.board(gv, turn)
    a, b = _space(frm), _space(to)
    # outside their home spaces the map does not tell Castile from Aragon: a Spanish marker
    return ("cadiz" in port_seas(gv, turn, frm, powers) and "castile" in (a.get("home"), a.get("home2"))
            and bd.controller(frm) == "castile" and CANARY_SEA in (b.get("ports") or [])
            and _player(bd.controller(to)) == "spain")


# ── the checks ───────────────────────────────────────────────────────────────
# Two grades (G3): a warning ("avisa") is noted and the move goes on; a Hard one
# ("exige") is refused for a player when the game enforces the rules
# (game_variables.tm_rules.enforce). Hard: what the server judges with no doubt
# (the map, the formation, the Plague, sieges, the impulse's own record, the land
# Strait, Gibraltar under the truce, the Moriscos, Borgia, Alcaçovas, other players'
# ports; the owner's ruling of 14 Dec 2026), and the diplomatic states of 13.1
# (neither at war nor allied: the owner's ruling of 15 Dec 2026, once the special
# cases were checked: Gibraltar under the truce, one Spain, the locked wars of the
# Beltranejos and Catalonia, the Papacy's spaces allied to France by TM-010).

# 15: "The land units under siege may not move": refused (the ruling of 25 Dec 2026, MOVE-15; a warning before)
BESIEGED = "units under siege may not move until the siege is broken (15)"


class Hard(str):
    """A warning the rules leave no doubt about."""


def hard(warnings) -> List[str]:
    return [str(w) for w in warnings or [] if isinstance(w, Hard)]


def _guanche_move(gv, frm: str, to: str, units: list, leaders: list) -> List[str]:
    """21.8: the special rules of the Guanches' moves."""
    warn = []
    if _space(to).get("zone") != "Canarias":
        warn.append(Hard("the Guanches never leave the Canary Islands (21.8)"))
    n = E.n_units(units)
    total = sum(E.n_units(f["units"]) for q, f in E.land_at(gv, frm).items() if q == "guanche")
    if leaders and not units:
        warn.append(Hard("Bencomo never moves alone (21.8)"))
    elif n < 2 and total > 1:
        warn.append(Hard("the Guanches move at least two units together, unless there is only one in the space (21.8)"))
    if units and any(m.get("kind") == "leader" and m.get("id") == "bencomo" and m.get("space") == frm for m in E._ms(gv)):
        with_him, others = (n, total - n) if leaders else (total - n, n)
        if with_him < others or not with_him:
            warn.append(Hard("Bencomo goes with the larger part of his stack and is never left alone (21.8)"))
    return warn


def _land(gv, turn, frm, to, picks, powers, player, impulse) -> Tuple[List[str], List[str], Optional[int]]:
    warn, notes, cost = [], [], None
    units, leaders = E.picked(gv, frm, picks)
    bd = E.board(gv, turn)
    link = E.edge(frm, to)
    strait = frozenset((frm, to)) in STRAIT_PASSES
    if strait and not any(_on_side(gv, powers, E.holder(gv, bd.controller(s))) for s in (frm, to)):
        warn.append(Hard("across the Strait of Gibraltar only if you hold, or are friendly with whoever holds, "
                    "the space you leave or the one you enter (2.4)"))
    if E.strait_road(gv, turn, frm, to, powers):
        link = "road"                                 # 2.4, 20.1: south to north, a normal connection for the Muslim
    homes = {(de._tm_board_def()["spaces"].get(to) or {}).get(k) for k in ("home", "home2")}
    if "portugal" in powers and gv.get("peace_alcacovas") \
            and (de._tm_board_def()["spaces"].get(to) or {}).get("zone") == "Canarias":
        warn.append(Hard("Portugal may no longer enter the Canary Islands after the Peace of Alcaçovas (20.4)"))
    if (de._tm_board_def()["spaces"].get(to) or {}).get("zone") == "Canarias":
        if E.castile_only(to, leaders=[l.get("id") for l in leaders]):      # the Aragonese units: E.barred
            warn.append(Hard(E.CASTILE_ONLY))
        if {E._power(m) for m in units + leaders} & {"beltranejos", "catalonia"}:
            warn.append(Hard("Beltranejos and Catalan units may not enter the Canary Islands (21.8)"))
    truced = {q for q in map(E._power, leaders) if q in E.GIB_TRUCE}          # 20.1: "Castilians", "Nasrids": the leaders too
    for why in dict.fromkeys(E.barred(gv, q, to) for q in sorted({_power_of_unit(m) for m in units} | truced)):
        if why and why not in warn:                    # 9.4, 20.1: not in that space, whoever holds it
            warn.append(Hard(why))
    if gv.get("nasrids_surrender") and set(powers) & {"portugal", "france"} and not homes & {"castile", "nasrid"} \
            and any(E._power(m) == "morisco" for m in E._ms(gv) if m.get("space") == to and E._is_land_unit(m)):
        warn.append(Hard("Portugal and France attack Morisco units only in Castilian or Nasrid home spaces (9.4)"))
    from . import borgia as BG
    if BG.active(gv) and any(_player(q) == "muslim" for q in powers) and (bd.controller(to) == "papacy"
                                                        or any(E._power(m) == "papacy" for m in E._ms(gv)
                                                               if m.get("space") == to and E._is_land_unit(m))):
        warn.append(Hard("Muslim units may not attack Papal units nor enter Papal-controlled spaces while the Muslim "
                    "controls the Papacy through Borgia (21.7)"))
    if not BG.active(gv) and "papacy" not in homes and any(_power_of_unit(m) == "papacy" for m in units):
        from . import minors as MN
        by = (gv or {}).get("tm_borgia_by")
        if not (any(l.get("id") == "borgia" for l in leaders) and by and by == MN.papacy_ally(gv)):
            warn.append(Hard("Papal land units may not leave the Papal home spaces (21.7 and the Papacy addendum), "
                             "but in Cesare Borgia's formation when he serves the Papacy's ally"))
    if link:
        cost = 2 if link == "pass" else 1
        if link == "pass":
            notes.append("over a pass (2 CP)")
    elif ports_of(frm) and ports_of(to):
        n_all = E.n_units(units)
        if _canary_move(gv, turn, frm, to, powers):
            cost = 4
            notes.append("Castilian naval transport to the Canary Islands (16.3, 4 CP)")
        else:
            path = transport_path(gv, frm, to, player, turn, powers)
            if path is None:
                warn.append(Hard(f"{mv.place_name(to)} is not adjacent, and no Sea Zone between the two ports holds "
                                 f"a naval unit of yours for a naval transport (13.1, 16.3)"))
            else:
                cost = len(path) + 1
                notes.append(f"naval transport across {', '.join(mv.place_name(z) for z in path)} ({cost} CP, 16.3)")
        if n_all > TRANSPORT_MAX:
            warn.append(Hard(f"naval transport of {n_all} land units; at most {TRANSPORT_MAX}, artillery and cavalry included (16.3)"))
        if _enemy_ships(gv, to, powers):
            warn.append(Hard(f"a naval transport may not end in a port with enemy naval units ({mv.place_name(to)}, 16.3)"))
    else:
        warn.append(Hard(f"{mv.place_name(to)} is not adjacent to {mv.place_name(frm)} (13.1)"))
    from . import impulses as IMP
    for q, refusal in (("morisco", IMP.morisco_refusal), ("beltranejos", IMP.resistance_refusal)):     # 20.1; 20.4, TM-107
        why = q in powers and refusal(gv, turn, cost)
        if why:
            warn.append(Hard(why))
    wet = E.wet_problem(gv, turn, frm, picks, player)
    if wet:
        warn.append(Hard(wet))
    if "guanche" in powers:
        warn += _guanche_move(gv, frm, to, units, leaders)
    if units:
        guns = sum(p["n"] for p in E.excess_artillery(picks))
        if guns:
            warn.append(Hard(f"{guns} siege artillery unit{'s' if guns != 1 else ''} too many: each one that moves needs "
                             f"an infantry unit with it (5.3)"))
        why = formation_problem(units, leaders, gv)
        if why:
            warn.append(Hard(why))
    why = sp.entry_problem(gv, frm, to, {_power_of_unit(m) for m in units}, [m.get("id") for m in leaders])
    if why:
        warn.append(Hard(why))
    # 20.1: Castile and the Nasrids may fight in Gibraltar without a war
    truce = to == "gibraltar" and E.gibraltar_truce(gv)
    gib = truce and (set(powers) & {"castile", "nasrid"})
    if gib:
        by_sea = not link
        if "nasrid" in powers and not (frm == "sohail" or by_sea):
            warn.append(Hard("without a war, the Nasrids enter Gibraltar only from Sohail or by naval transport (20.1)"))
        if "castile" in powers and not (frm == "jerez" or by_sea):
            warn.append(Hard("without a war, Castile enters Gibraltar only from Jerez or by naval transport (20.1)"))
    # the destination's control (13.1): what its land units may do; a leader of another power lends no war
    own = E.war_powers(picks) or powers
    ctrl = E.holder(gv, bd.controller(to))
    if gib and ctrl in ("castile", "nasrid"):
        ctrl = None                                   # the other side's Gibraltar: open to them (20.1)
    from .spring import italy_allied_gv                # TM-010: the Papacy's spaces allied to France this turn
    if ctrl not in INDEPENDENT and not _on_side(gv, own, ctrl) and not _enemy(gv, own, ctrl, to) \
            and not any(italy_allied_gv(gv, turn, q, to, ctrl) for q in own):
        warn.append(Hard(f"{mv.place_name(to)} is held by {mv.power_name(ctrl)}, and you are neither at war nor allied with it (13.1)"))
    # the units already there (13.1)
    here = {q: f for q, f in E.land_at(gv, to).items()
            if q not in own and q not in INDEPENDENT and (f["units"] or f["leaders"])
            and not (gib and q in ("castile", "nasrid"))
            and not (q == "papacy" and any(italy_allied_gv(gv, turn, p, to, ctrl) for p in own))   # TM-010: an allied space
            # 13.1 bars "a space containing land units from another power": not a neutral's leader alone
            and (f["units"] or _on_side(gv, own, q) or _enemy(gv, own, q, to))}
    if here:
        allies = [q for q in here if _on_side(gv, own, q)]
        enemies = [q for q in here if _enemy(gv, own, q, to)]
        others = [q for q in here if q not in allies and q not in enemies]
        from .sieges import outside_powers
        siege = E.sieges(gv).get(to) or {}
        sides_ok = False
        if siege and E.fortified(gv, to):
            besiegers = outside_powers(siege)
            inside = [q for q in here if q not in besiegers and not any(E.friendly(gv, q, b) for b in besiegers)]
            outside = [q for q in here if q not in inside]
            if not inside and ctrl not in INDEPENDENT and ctrl not in outside:
                inside = [ctrl]                       # an empty fortress is under siege too (15.1): its controller's
            sides_ok = (all(_on_side(gv, own, q) for q in inside) and all(_enemy(gv, own, q, to) for q in outside)) or \
                       (all(_enemy(gv, own, q, to) for q in inside) and all(_on_side(gv, own, q) for q in outside))
            # one enemy besieges another, an ally of theirs neutral to the mover beside them too (13.1)
            both = inside + outside
            between = (inside and outside and (all(_on_side(gv, own, q) for q in both) or not allies
                                               and any(_enemy(gv, own, q, to) for q in inside) and any(q in enemies for q in outside)))
        else:
            between = False
        # 13.1 lets a formation in only where all the units are allies or all enemies; 9.2 adds
        # that "all allied units will add to the defense of a space even if only one of the
        # defending powers is at war with the attacker": an enemy's allies may stand with it.
        # Without an enemy unit there, the units of a power neither at war nor allied with the
        # mover bar the way, whoever controls the space (the owner's ruling, 19 Dec 2026).
        enemy_side = bool(enemies) and all(q in enemies or any(E.friendly(gv, q, e) for e in enemies) for q in here)
        if between and enemies:                       # though all of them are enemies (13.1)
            warn.append(Hard(f"{mv.place_name(to)} is a fortified space where one enemy besieges another (13.1)"))
        elif enemy_side and E.fortified(gv, to) and _on_side(gv, own, ctrl) and all(E.friendly(gv, ctrl, q) for q in here):
            warn.append(Hard(f"{mv.place_name(to)} is a fortified space of an ally of yours that is also allied to the "
                             f"units there (13.1)"))
        elif sides_ok or enemy_side:
            pass
        elif others:
            warn.append(Hard(f"{mv.place_name(to)} holds units of {', '.join(mv.power_name(q) for q in others)}, "
                             f"with whom you are neither at war nor allied (13.1)"))
        elif allies and enemies:
            warn.append(Hard(f"{mv.place_name(to)} holds both allied and enemy units, and not as besieged and besiegers (13.1)"))
        elif between:
            warn.append(Hard(f"{mv.place_name(to)} is a fortified space where one ally besieges another (13.1)"))
    why = E.peace_problem(gv, turn, to, own)
    if why:
        warn.append(Hard(why))
    if leaders and not units:
        # 20.1: in Gibraltar under the truce the other side's units are enemies too (E.enemy)
        if _enemy(gv, own, ctrl, to) or any(_enemy(gv, own, q, to) for q in here) \
                or gib and any(E.enemy(gv, p, q, to) for p in own for q in E.land_at(gv, to)):
            warn.append(Hard("army leaders without land units may not enter an enemy space or a space with enemy units (13.1)"))
    statuses = {(m.get("space"), m.get("type")) for m in E._ms(gv) if m.get("kind") == "status"}
    if (to, "plague") in statuses:
        warn.append(Hard(f"no unit may enter a space with a Plague marker ({mv.place_name(to)}, 13.1)"))
    from .sieges import siege_of
    siege = siege_of(gv, frm, player)
    if siege and siege.get("turn") == turn \
            and impulse is not None and impulse <= int(siege.get("since_impulse") or 0):
        warn.append(Hard("besiegers may not move in the impulse they laid the siege (13.1)"))
    from . import sieges as SG
    held = SG.sieges(gv).get(frm)                     # whoever besieges, not this player's own siege
    if held and any(q in SG.inside_powers(gv, frm, SG.outside_powers(held)) for q in powers):
        warn.append(Hard(BESIEGED))
    from .impulses import lost_here, lost_leaders     # PR 9c
    lost = lost_here(gv.get("tm_impulse"), turn, frm, powers)
    # the units there that lost nothing may still go (the markers do not say which is which)
    if lost and E.n_units(units) > sum(E.n_units(f["units"]) for q, f in E.land_at(gv, frm).items() if q in powers) - lost:
        warn.append(Hard("units of a formation that lost a field battle earlier in this impulse may not move (13.1)"))
    elif set(lost_leaders(gv.get("tm_impulse"), turn)) & {m.get("id") for m in leaders}:
        warn.append(Hard("army leaders of a formation that lost a field battle earlier in this impulse may not move (13.1)"))
    return warn, notes, cost


def _naval(gv, turn, frm, to, picks, powers, player) -> Tuple[List[str], List[str], Optional[int]]:
    warn: List[str] = []
    kf, kt = kind(frm), kind(to)
    ships = [p for p in picks if p.get("cls") and mv.cls_parts(p["cls"])[1] == "ns"]
    lids = [p["item"]["id"] for p in picks if (p.get("item") or {}).get("kind") == "leader"]
    if kf == "space" and kt == "space":
        warn.append(Hard(f"naval units leave a port only for an adjacent Sea Zone, never overland to "
                         f"{mv.place_name(to)} (16.1)"))
    elif kf == "space" and to not in ports_of(frm) or kt == "space" and frm not in ports_of(to):
        warn.append(Hard(f"{mv.place_name(to)} is not adjacent to {mv.place_name(frm)} (16.1)"))
    elif not river_open(gv, turn, frm if kf == "space" else to, powers):
        warn.append(Hard("between Seville and the Gulf of Cadiz only if you control Jerez, or an ally that controls it "
                         "lets you through (16.8): ask it for passage (the “Table” tab, Ask for passage)"))
    elif kf == "sea" and kt == "sea":
        link = sea_link(frm, to)
        if not link:
            warn.append(Hard(f"{mv.place_name(to)} is not adjacent to {mv.place_name(frm)} (16.1)"))
        elif link == "conditional" and not strait_open(gv, turn, frm, to, powers):
            keys = ", ".join(mv.place_name(s) for s in STRAITS[frozenset((frm, to))])
            warn.append(Hard(f"between {mv.place_name(frm)} and {mv.place_name(to)} only if you or an ally control "
                             f"{keys}, or its controller lets you through (2.4): ask for passage (the “Table” tab, Ask for passage)"))
    if kt == "space":
        ctrl = E.board(gv, turn).controller(to)
        owner = E.power_player(gv, ctrl)
        from . import borgia as BG
        if BG.active(gv) and player == "muslim" and owner == player and ("papacy" in powers) != (ctrl == "papacy"):
            warn.append(Hard(f"the Papacy of Borgia is at war with the Muslim powers too: neither's ships enter the "
                             f"other's port ({mv.place_name(to)}, 21.7)"))
        if owner and owner != player and not _enemy_ships(gv, to, powers):
            warn.append(Hard(f"into another player's port ({mv.place_name(to)}) only to attack enemy naval units there (16.1)"))
    if lids and not ships:
        warn.append(Hard("a naval leader moves only with a naval unit of his power (16.1)"))
    if ships:
        from . import impulses as IMP
        from . import naval as N
        lost = 0
        moving = N.by_power(ships)
        for q, n in _naval_powers_at(gv, frm).items():
            lost = max(lost, moving.get(q, 0) - max(0, n - IMP.lost_at_sea(gv.get("tm_impulse"), turn, frm, q)))
        if lost > 0:
            warn.append(Hard(f"{lost} of these naval units lost a naval combat earlier in this impulse: they take part in "
                             f"no other Naval Move (16.1)"))
        going = N.fleets(gv, turn, moving)
        here = [(m, N.fleet(gv, turn, N.leader_power(m))) for m in E._ms(gv) if m.get("space") == frm and N.leader_power(m)]
        warn += [Hard(N.alone_text(x)) for x in N.left_alone(gv, turn, frm, moving, lids)]     # by fleet: Bernat sails with Spain's
        going |= {f for m, f in here if m.get("id") in lids}
        if len(going) > 1:
            warn.append(Hard(f"one Naval Move is of one major power: {' and '.join(mv.power_name(f) for f in sorted(going))} "
                             f"move apart (16.1)"))
    if any(m.get("kind") == "status" and m.get("type") == "plague" and m.get("space") == to for m in E._ms(gv)):
        warn.append(Hard(f"no unit may enter a space with a Plague marker ({mv.place_name(to)}, 13.1; The Plague)"))
    return warn, [], 1


# 20.1 after the Nasrid surrender: "Each turn, the Muslim player may only use CPs from a single
# resource (never a card) to ... move Morisco units ... Once the Muslim player has used a resource
# to act with the Morisco, place the Morisco Activated marker" (game_variables.tm_morisco_active:
# the turn and the impulse in which they acted).
def _impulse_n(gv, turn) -> Optional[int]:
    from . import impulses as IMP
    imp = IMP.impulse_of(gv.get("tm_impulse"), turn)
    return imp.get("n") if imp else None


def morisco_mark(gv: dict, turn: int, picks: list) -> dict:
    """gv with the Morisco Activated marker when Moriscos move after the surrender (in place), or the
    Beltranejos Resistance Activated one when the Beltranejos do after TM-107 (20.4)."""
    from . import impulses as IMP
    if IMP.resistance(gv) and "beltranejos" in E.mover_powers(picks):
        gv[IMP.RESISTANCE_ACTIVE] = IMP.resource_mark(gv, turn, IMP.RESISTANCE_ACTIVE)[IMP.RESISTANCE_ACTIVE]
    if gv.get("nasrids_surrender") and "morisco" in E.mover_powers(picks):
        act = gv.get("tm_morisco_active")
        if not (isinstance(act, dict) and act.get("turn") == turn):
            gv["tm_morisco_active"] = {"turn": turn, "n": _impulse_n(gv, turn)}
    return gv


def check(gv: dict, turn: int, frm: str, to: str, picks: list, impulse: Optional[int] = None) -> dict:
    """{'warnings': [...], 'notes': [...], 'cost': CP or None} for a move between
    places of the main map; nothing for boxes, settlements and the Exploration Map."""
    out = {"warnings": [], "notes": [], "cost": None, "hard": []}
    if picks and to and frm != to and kind(to) == "space" and not ports_of(to) \
            and any(p.get("cls") and mv.pick_cat(p) == "naval" for p in picks):
        # the audit of 17 Dec 2026: a squadron back from a war box went to Villena, inland
        inland = [Hard(f"naval units go to a port or a Sea Zone; {mv.place_name(to)} has no port (16.1)")]
        if kind(frm) is None:                 # from a box: nothing else to check
            out.update(warnings=[str(x) for x in inland], hard=hard(inland))
            return out
    else:
        inland = []
    if not picks or not frm or not to or frm == to or kind(frm) is None or kind(to) is None:
        return out
    if any((p.get("item") or {}).get("kind") == "nao" for p in picks):
        return out
    powers = E.mover_powers(picks)
    player = E.mover_player(gv, picks)
    if not player:
        return out
    if kind(to) == "space" and not E.board(gv, turn).in_play(to):       # 2.4: "ignored as if they did not exist"
        out["warnings"] = [f"{mv.place_name(to)} is not in play until Turn 4 (2.4)"]
        out["hard"] = list(out["warnings"])
        return out
    if mv.pick_cat(picks[0]) == "naval":
        w, n, c = _naval(gv, turn, frm, to, picks, powers, player)
    else:
        if kind(frm) != "space" or kind(to) != "space":
            return out                       # land units never end at sea: refused already (moves.problem)
        w, n, c = _land(gv, turn, frm, to, picks, powers, player, impulse)
    if len({mv.pick_cat(p) for p in picks}) > 1:
        # the audit of 16 Dec 2026: a squadron went overland from Seville with a land formation,
        # and the move into the enemy opened no battle (engagement.needs_sequence: land picks only)
        w = list(w) + [Hard("naval and land units move apart: squadrons between a port and its Sea Zones (16.1), "
                            "land units overland or carried by a naval transport (16.3)")]
    w = list(w) + inland
    out.update(warnings=[str(x) for x in w], notes=n, cost=c, hard=hard(w))
    return out


def targets(gv: dict, turn: int, frm: str, picks: list, impulse: Optional[int] = None) -> List[dict]:
    """Where these pieces may go from frm in one move, for the map to light up (the
    owner, 21 Dec 2026): each place with its CP, or why the move would be refused (the
    same checks the move itself gets: moves.problem and the Hard rules of check). Land
    pieces: the adjacent spaces, and from a port the ports a naval transport reaches
    (only those it does reach). Naval pieces: a port's Sea Zones; from a Sea Zone the
    adjacent ones and its ports. Nothing for boxes, settlements and the Exploration Map."""
    if not picks or not frm or kind(frm) is None:
        return []
    naval = mv.pick_cat(picks[0]) == "naval"
    near, far = set(), set()
    if naval:
        if kind(frm) == "space":
            near |= set(ports_of(frm))
        else:
            near |= {z for z in _seas() if z != frm and sea_link(frm, z)}
            near |= {s for s, x in _d()["spaces"].items() if frm in (x.get("ports") or [])}
    elif kind(frm) == "space":
        near |= set(E.neighbours(frm))
        if ports_of(frm):
            far |= {s for s, x in _d()["spaces"].items() if x.get("ports") and s != frm} - near
    out = []
    bd = E.board(gv, turn)
    for to in sorted(x for x in near | far if kind(x) != "space" or bd.in_play(x)):      # 2.4: Tlemcen before Turn 4
        why = mv.problem(gv, frm, to, picks, turn)
        c = {} if why else check(gv, turn, frm, to, picks, impulse=impulse)
        if not why and c.get("hard"):
            why = "; ".join(c["hard"])
        if why and to in far:
            continue                     # a port no transport reaches: not worth naming
        t = {"to": to, "cost": c.get("cost"), "why": why, "warnings": list(c.get("warnings") or []),
             "transport": to in far}
        if not why:
            f = fight(gv, turn, frm, to, picks, transport=to in far)
            if f:
                t["fight"] = f
        out.append(t)
    return out


def fight(gv: dict, turn: int, frm: str, to: str, picks: list, transport: bool = False) -> Optional[dict]:
    """What a legal move to `to` starts, for the map to say before the click (the owner,
    21 Dec 2026: combat from the map). The move itself runs the sequence (engagement.py
    for land, naval.py at sea); this only reads the same tests:
      kind "battle": enemy land units there (13.1, a field battle unless they avoid or
                     withdraw inside); "siege": an empty enemy or independent fortified
                     space (15), or one whose garrison no player answers for, that always
                     withdraws inside (21.1; withdraws: how many); "inside": the same, but the
                     formation does not outnumber it and goes back or on (13.4); "naval": enemy ships there (16.1); "capture": only enemy
                     leaders there; None when nothing happens there;
      intercept: the players who may try to intercept on the way (13.2, 16.1 step 4)."""
    from . import naval as N
    from . import sieges as SG
    powers = [q for q in E.mover_powers(picks) if q]
    mp = E.mover_player(gv, picks)
    if not powers or not mp:
        return None
    own = E.war_powers(picks)
    out: Dict[str, object] = {}
    if all(mv.pick_cat(p) == "land" for p in picks):
        d = E.defenders_in(gv, to, own)
        with_units = sorted(q for q, f in d.items() if f["units"])
        if with_units:
            out = {"kind": "battle", "against": with_units}
            n = E.always_inside(gv, turn, to, own)
            if n:
                more = sum(E.n_units(f["units"]) for q, f in E.land_at(gv, to).items() if q in powers)
                out = {"kind": "siege" if sum(E.by_class(picks).values()) + more > E.n_inside(d) else "inside",
                       "against": with_units, "withdraws": n}
        elif d:
            out = {"kind": "capture", "against": sorted(d)}
        elif SG.besiegeable(gv, turn, to, own):
            out = {"kind": "siege", "against": [q for q in [E.board(gv, turn).controller(to)] if q]}
        if E.enabled(gv) and (E.edge(frm, to) or transport):
            ic = E.intercept_candidates(gv, turn, frm, to, own, mp)
            if ic:
                out["intercept"] = sorted({c["player"] for c in ic}, key=lambda p: E.IMPULSE.index(p) if p in E.IMPULSE else 9)
    elif all(mv.pick_cat(p) == "naval" for p in picks) and not any((p.get("item") or {}).get("kind") == "nao" for p in picks):
        en = N.enemies_at(gv, to, powers, mp, turn)
        if en:
            out = {"kind": "naval", "against": en}
        if E.enabled(gv) and kind(to) == "sea" and not N.fleet_at(gv, turn, to, powers):
            ic = N.intercept_candidates(N.sailed(gv, frm, to, picks), turn, to, powers, mp)
            if ic:
                out["intercept"] = sorted({c["player"] for c in ic}, key=lambda p: E.IMPULSE.index(p) if p in E.IMPULSE else 9)
    if not out:
        return None
    out["against"] = [mv.power_name(q) for q in out.get("against") or []]
    return out


def action_phase(gv: dict, turn: int) -> bool:
    """Whether moves now follow 13 and 16: not during the Spring deployment (its
    own route checks it) nor once the Winter has begun (18: units go home)."""
    stp = gv.get("tm_spring")
    if isinstance(stp, dict) and stp.get("turn") == turn and stp.get("stage") not in (None, "done"):
        return False
    return gv.get("tm_winter_started_turn") != turn

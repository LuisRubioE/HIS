"""TM sieges (section 15 of the printed rulebook): their life on the server
(Phase 2, PR 4b, step 1; docs/CASTLE_FASE2_DISENO.md section 12).

game_variables.tm_sieges = {space: siege}, one per besieged fortified space:
  besieger, powers          the player and powers besieging (outside);
  defender, def_powers      the player and powers inside (none for an empty space);
  turn, since_impulse       when it began: the besieger's impulse count that
                            turn (cards played or passes; the app tracks no
                            impulse until PR 9), for "not in the same impulse"
                            of the assault (15.1);
  since_at                  the impulse, whoever's, in which it began (impulses.place_now;
                            absent: none was kept), for "besieged this same impulse" (TM-052);
  assaults                  the impulse counts at which it was assaulted; assault_at: the
                            impulses, whoever's ("one assault in a single impulse", 15.1);
  allies                    (only when there is one) the sieges of other players at the
                            same space, records like this one: 15, "under siege by two
                            powers at once if those powers are allies, both are at war
                            with the power that controls this fortified space, and each
                            power possesses more units in the space than the power inside".
                            Each counts, assaults and breaks on its own (9.2).

A siege begins (15) when the defenders withdraw into the fortification as the
enemy enters (13.4) or after losing a field battle (14.1) and the enemy
outnumbers them, and when a formation enters an empty fortified space of an
enemy (or an independent one): "Fortified spaces that are empty also have to
be put under siege in one impulse before they can be assaulted" (15.1).

It is recounted after every write (castle/derived.py). It ends:
  - taken: the space is now the besieger's (an assault, a negotiation, an event);
  - lifted: no besieging unit is left there;
  - broken (15.3): the besiegers no longer outnumber those inside (cavalry and
    artillery count). Then they "must retreat to any adjacent space" that is
    not in unrest or plague, holds no units but their own or their allies',
    is not a sea zone, and is not independent or another power's unless an
    ally's. With one such space they go at once; with none they are
    eliminated and their leaders captured; with several their player chooses
    (game_variables.tm_siege_retreats).
"""
import copy
from typing import Dict, List, Optional, Tuple

from . import engagement as E
from . import moves as mv

CANARIES = "Canarias"            # the Canary Islands map section (21.8)


def sieges(gv) -> dict:
    return E.sieges(gv)


def parties(siege: Optional[dict]) -> List[dict]:
    """Each player's siege of the space: the first besieger's, then its allies'."""
    return [siege] + list(siege.get("allies") or []) if siege else []


def siege_of(gv, sid: str, player: Optional[str]) -> Optional[dict]:
    """This player's own siege of the space, or None."""
    return next((x for x in parties(sieges(gv).get(sid)) if x.get("besieger") == player), None)


def outside_powers(siege: Optional[dict]) -> List[str]:
    """Every power besieging the space, whoever's it is."""
    return sorted({q for x in parties(siege) for q in x.get("powers") or []})


def _join(found: List[dict]) -> dict:
    """One siege record of the space from each player's."""
    first = {k: v for k, v in found[0].items() if k != "allies"}
    rest = [{k: v for k, v in x.items() if k != "allies"} for x in found[1:]]
    return dict(first, allies=rest) if rest else first


def put(gv: dict, sid: str, player: Optional[str], new: Optional[dict]) -> dict:
    """This player's siege of the space replaced by new (None: it ends); its allies' stay."""
    s = dict(sieges(gv))
    old = parties(s.pop(sid, None))
    if any(x.get("besieger") == player for x in old):
        found = [new if x.get("besieger") == player else x for x in old]
    else:
        found = old + [new]
    found = [x for x in found if x]
    if found:
        s[sid] = _join(found)
    return dict(gv, tm_sieges=s)


def _units(gv, sid: str, powers) -> int:
    return sum(E.n_units(f["units"]) for q, f in E.land_at(gv, sid).items() if q in (powers or []))


def _same_side(gv, q: str, b: str) -> bool:
    """q fights on b's side: the same power, or friendly either way (a minor is
    friendly to its ally, not by itself; two minors of one ally are both its units, 9.2). Two
    powers with no player (an inactive minor and the independents) are not on one side for that alone."""
    if q == b:
        return True
    if E.player_of(E.major_of(gv, q)) is None and E.player_of(E.major_of(gv, b)) is None:
        return False
    return E.friendly(gv, q, b) or E.friendly(gv, b, q)


def besieging_allies(gv, sid: str, besiegers) -> List[str]:
    """The powers with land units in the space, not yet among the besiegers but
    of the same player (an allied minor's units that came with the besieger, or
    joined it later): they are outside with the besiegers, never inside. Another
    player's units do not add to them (9.2): they besiege on their own (15)."""
    mine = {E.power_player(gv, b) for b in besiegers} - {None}
    return sorted(q for q, f in E.land_at(gv, sid).items()
                  if q not in besiegers and f["units"] and E.power_player(gv, q) in mine)


def inside_powers(gv, sid: str, besiegers) -> List[str]:
    """Who is inside: every power in the space not on the besiegers' side. Worked
    out each time, not kept from the start: an empty fortification may be
    garrisoned later (an event, a relief force)."""
    return [q for q, f in E.land_at(gv, sid).items()
            if q not in besiegers and not any(_same_side(gv, q, b) for b in besiegers)
            and (f["units"] or f["leaders"])]   # both ways: a minor is friendly to its ally, not by itself (12 Dec 2026)


def besiegeable(gv, turn, sid: str, powers) -> bool:
    """A fortified space held by an enemy of these powers, or independent."""
    if not E.fortified(gv, sid):
        return False
    ctrl = E.held_by(gv, turn, sid)
    if any(ctrl and _same_side(gv, p, ctrl) for p in powers):
        return False
    if E.guanches(powers):                            # 21.8: only one defended by enemy units; an empty one is theirs at once
        return any(f["units"] for q, f in E.land_at(gv, sid).items() if q not in E.INDEPENDENT_POWERS)
    return ctrl is None or ctrl in E.INDEPENDENT_CONTROL or any(E.enemy(gv, p, ctrl, sid, limited=True) for p in powers)


def record(gv: dict, sid: str, besieger: str, powers, defender: Optional[str], def_powers, turn: int,
           impulse: int, since: Optional[int] = None) -> dict:
    """A siege begins; beside an ally's already there, not in its place (15)."""
    from . import impulses as IMP
    at = IMP.place_now(gv.get("tm_impulse"), turn)
    new = {"besieger": besieger, "powers": list(powers), "defender": defender, "def_powers": list(def_powers or []),
           "turn": turn, "since_impulse": impulse, "assaults": [], **({"since": since} if since else {}),
           **({"since_at": at} if at else {})}
    old = sieges(gv).get(sid)
    if old and any(_same_side(gv, p, q) for p in powers for q in outside_powers(old)):
        return put(gv, sid, besieger, new)
    return dict(gv, tm_sieges=dict(sieges(gv), **{sid: new}))


def may_begin(gv, turn, sid: str, player: str, powers) -> Optional[int]:
    """How many are inside if this player's stack there lays a siege by itself (15): an
    enemy's fortified space, empty or besieged by its allies only, and more units than
    those inside. None if not, or if it already besieges it."""
    old = sieges(gv).get(sid)
    if siege_of(gv, sid, player) or not besiegeable(gv, turn, sid, powers):
        return None
    if old and not any(_same_side(gv, p, q) for p in powers for q in outside_powers(old)):
        return None
    inside = _units(gv, sid, inside_powers(gv, sid, sorted(set(powers) | set(outside_powers(old)))))
    return inside if _units(gv, sid, powers) > inside else None


def _suits_all(gv, turn, sid: str, powers) -> List[str]:
    """15.3: the spaces legal for every one of these powers with units in the stack. An enemy leader alone in the open does not close it: he is captured (13.1)."""
    b = E.board(gv, turn)
    powers = E.who_leaves(gv, sid, powers)
    blocked = {m.get("space") for m in E._ms(gv) if m.get("kind") == "status" and m.get("type") == "plague"} \
        | E.unrest_spaces(gv, powers)               # the Morisco Uprising markers too (20.1)
    out = []
    for s in E.neighbours(sid):
        if s in blocked or not b.in_play(s):
            continue
        c = E.holder(gv, b.controller(s))
        go = E.retreat_as(powers, s)
        if not all(c and _same_side(gv, q, c) for q in go) or E.shut_by_enemy(gv, s, go):
            continue
        if any(f["units"] and not (r in powers or all(_same_side(gv, r, q) for q in go)) for r, f in E.land_at(gv, s).items()):
            continue
        out.append(s)
    return E.open_to(gv, sid, powers, out)


def retreat_spaces(gv, turn, sid: str, powers) -> List[str]:
    """15.3: where a broken siege's stack may go: a space that suits it all or, with none, a part of it
    (E.where_some_may)."""
    return E.where_some_may(E.who_leaves(gv, sid, powers), lambda qs: _suits_all(gv, turn, sid, qs))


def retreat_closed(gv, turn, sid: str, powers, dest: Optional[str]) -> List[str]:
    """The powers of the stack whose units dest is closed to: they are eliminated (E.closed_to)."""
    return E.closed_to(E.who_leaves(gv, sid, powers), lambda qs: _suits_all(gv, turn, sid, qs), dest)


def shut_note(gv, turn, sid: str, powers, dests) -> dict:
    """{"shut": {space: the powers it is closed to}} of these destinations, or nothing: for the page."""
    shut = {s: q for s in dests for q in [retreat_closed(gv, turn, sid, powers, s)] if q}
    return {"shut": shut} if shut else {}


def _leave(gv, turn, sid: str, siege: dict, dest: Optional[str]) -> Tuple[dict, dict]:
    """The besieging stack leaves for dest, or is eliminated (no legal space); its leaders are
    captured by whoever is inside now (an empty fortress may have been garrisoned since)."""
    inside = inside_powers(gv, sid, siege["powers"])
    captor = next((p for p in (E.power_player(gv, q) for q in inside) if p), None) \
        or (None if (E.held_by(gv, turn, sid) or "independent") in E.INDEPENDENT_CONTROL else siege.get("defender"))      # 15.1 step 9: no captor
    return E.stack_leaves(gv, sid, siege["powers"], dest, captor, siege.get("besieger") or siege.get("player"),
                          retreat_closed(gv, turn, sid, siege["powers"], dest))


def _break(gv: dict, turn: int, sid: str, x: dict, ev: dict) -> Tuple[dict, dict]:
    """15.3: this player's stack leaves a siege that is over: at once with one legal space or none,
    else its player chooses (tm_siege_retreats). ev, the journal's entry, says what happened."""
    # the leaders of another power of the player go too, though none of its units is there
    more = [q for q, f in E.land_at(gv, sid).items()
            if f["leaders"] and not f["units"] and q not in x["powers"] and E.power_player(gv, q) == x["besieger"]]
    x = dict(x, powers=list(x["powers"]) + more)
    dests = retreat_spaces(gv, turn, sid, x["powers"])
    if len(dests) <= 1:
        gv, how = _leave(gv, turn, sid, x, dests[0] if dests else None)
        return gv, dict(ev, **how)
    rest = [p for p in gv.get("tm_siege_retreats") or [] if (p.get("space"), p.get("player")) != (sid, x["besieger"])]
    return dict(gv, tm_siege_retreats=rest + [{"space": sid, "player": x["besieger"], "powers": x["powers"],
                                               "defender": x.get("defender"), "destinations": dests,
                                               **shut_note(gv, turn, sid, x["powers"], dests)}]), dict(ev, choose=True)


def holds(gv: dict, sid: str, player: str) -> bool:
    """Whether this player's siege of the space still stands: "more land units than are in the
    fortification" (15.3)."""
    x = _own(gv, sid, siege_of(gv, sid, player))
    around = sorted(set(outside_powers(sieges(gv).get(sid))) | set(x["powers"]))
    return _units(gv, sid, x["powers"]) > _units(gv, sid, inside_powers(gv, sid, around))


def peace(gv: dict, turn: int, a: str, b: str) -> Tuple[dict, List[dict]]:
    """Two players no longer at war (20.4): with no "enemy land units in that space" (15) the sieges
    of one against the other are over. The besiegers are displaced, to the nearest fortified space of
    theirs or a home key (12.5; the owner's ruling of 26 Dec 2026: not a retreat of 15.3); a power of
    theirs still at war with the space goes on besieging it."""
    from . import events as EV
    events = []
    board = E.board(gv, turn)
    for sid, siege in sorted(sieges(gv).items()):
        ctrl = board.player_of(board.controller(sid))
        for x in parties(siege):
            if {x["besieger"], ctrl} != {a, b}:
                continue
            x = _own(gv, sid, x)
            go = [q for q in x["powers"] if not besiegeable(gv, turn, sid, [q])]
            if not go:
                continue
            left = [q for q in x["powers"] if q not in go]
            gv = put(gv, sid, x["besieger"], dict(x, powers=left) if _units(gv, sid, left) else None)
            gv = copy.deepcopy(gv)
            events.append({"space": mv.place_name(sid), "result": "peace", "besieger": x["besieger"],
                           "displaced": EV.displace(gv, turn, sid, go)})
    return gv, events


def begin(gv: dict, turn: int, sid: str, player: str) -> Tuple[dict, dict]:
    """A siege standing on the map but never recorded, begun by its player: their
    stack in a fortified space of an enemy at war with it (or independent),
    outnumbering whoever is inside, and no siege there. A move into such a space
    records its siege (15.1); this is for the stacks it could not: those that
    entered before their powers were at war (the one Spain ruling, 29 November
    2026: Aragon and the Beltranejos, the staging report of 30 November), or
    placed by hand. When it began nobody knows: it counts from an earlier
    impulse, so the stack may assault at once."""
    if siege_of(gv, sid, player):
        raise E.Refused("That space is already under siege")
    open_eng = E.state(gv)
    if open_eng and open_eng.get("to") == sid:
        raise E.Refused("A move or battle there is still being resolved")
    if not E.fortified(gv, sid):
        raise E.Refused("Only a fortified space can be besieged (15)")
    here = E.land_at(gv, sid)
    powers = sorted(q for q, f in here.items() if f["units"] and E.power_player(gv, q) == player)   # its minors' too (21.3)
    if not powers:
        raise E.Refused("You have no units there")
    powers = [q for q in powers if besiegeable(gv, turn, sid, [q])]       # a power at peace with it besieges nothing
    if not powers:
        raise E.Refused("The space is not held by an enemy at war with you, nor independent")
    old = sieges(gv).get(sid)
    if old and not any(_same_side(gv, p, q) for p in powers for q in outside_powers(old)):
        raise E.Refused("That space is already under siege")
    outside = _units(gv, sid, powers)
    inside_p = inside_powers(gv, sid, sorted(set(powers) | set(outside_powers(old))))
    inside = _units(gv, sid, inside_p)
    if outside <= inside:
        raise E.Refused(f"Your {outside} units do not outnumber the {inside} inside (15)")
    defender = next((E.power_player(gv, q) for q in inside_p), None)
    new = {"besieger": player, "powers": powers, "defender": defender, "def_powers": inside_p,
           "turn": turn, "since_impulse": 0, "assaults": [], "detected": True}
    return put(gv, sid, player, new), {"place": mv.place_name(sid), "besieger": player, "inside": inside, "detected": True}


def _own(gv, sid: str, siege: dict) -> dict:
    """The siege with its own player's powers only: those there now (an allied minor's units
    besiege too, 12 Dec 2026), without another player's that an older save counted in."""
    me = siege["besieger"]
    keep = [q for q in siege["powers"] if E.power_player(gv, q) in (me, None)]
    keep += [q for q in besieging_allies(gv, sid, keep) if besiegeable(gv, 0, sid, [q])]      # at war with it themselves (15)
    return dict(siege, powers=keep) if keep else siege


def _bystanders(gv, turn, sid: str, siege: dict, players: List[str]) -> List[dict]:
    """The sieges that allied players with units outside, and none recorded, would have."""
    by: Dict[str, List[str]] = {}
    around = outside_powers(siege)
    for q, f in E.land_at(gv, sid).items():
        pl = E.power_player(gv, q)
        if pl and pl not in players and f["units"] and any(_same_side(gv, q, p) for p in around):
            by.setdefault(pl, []).append(q)
    out = []
    for pl, qs in sorted(by.items(), key=lambda kv: E.IMPULSE.index(kv[0]) if kv[0] in E.IMPULSE else 9):
        if not besiegeable(gv, turn, sid, qs):
            continue
        old = any(q in siege["powers"] for q in qs)              # counted in the first siege: as old as it
        out.append({"besieger": pl, "powers": sorted(qs), "defender": siege.get("defender"),
                    "def_powers": list(siege.get("def_powers") or []), "turn": siege.get("turn") if old else turn,
                    "since_impulse": siege.get("since_impulse") if old else 0, "assaults": [], "detected": True})
    return out


def check(gv: dict, turn: int) -> Tuple[dict, List[dict]]:
    """Recount every siege: (new gv, what happened, for the journal)."""
    s = dict(sieges(gv))
    if not s:
        return gv, []
    open_eng = E.state(gv)
    busy = open_eng.get("to") if open_eng else None
    b = E.board(gv, turn)
    events = []
    for sid, siege in sorted(s.items()):
        if sid == busy:
            continue                                  # a move or battle there is still being resolved
        found = [_own(gv, sid, x) for x in parties(siege)]
        around = sorted(set(outside_powers(siege)) | {q for x in found for q in x["powers"]})
        inside = _units(gv, sid, inside_powers(gv, sid, around))
        ctrl = E.holder(gv, b.controller(sid))
        name = mv.place_name(sid)
        if ctrl and any(_same_side(gv, ctrl, q) for q in around):
            s.pop(sid)
            events.append({"space": name, "result": "taken", "besieger": siege["besieger"]})
            continue
        # each player's units count for his own siege only (15, 9.2)
        stay, broken, lone = [], [], []
        for x in found:
            n = _units(gv, sid, x["powers"])
            if n == 0:
                lone.append(x)
            else:
                (stay if n > inside else broken).append((x, n))
        # an ally's units there with no siege of their own (they came too few, or a siege saved
        # before 25 Dec 2026 counted them with the first besieger): theirs from now if they
        # outnumber those inside; if no siege is left, they leave with the besiegers
        for x in _bystanders(gv, turn, sid, siege, [x["besieger"] for x in found]):
            n = _units(gv, sid, x["powers"])
            if n > inside:
                stay.append((x, n))
            elif not stay:
                broken.append((x, n))
        s.pop(sid)
        if stay:
            s[sid] = _join([x for x, _n in stay])
        for x in lone:
            # no unit of theirs left: lifted; the leaders the stack left behind retreat too (15.3)
            ev = {"space": name, "result": "lifted", "besieger": x["besieger"]}
            if not stay and any(f["leaders"] for q, f in E.land_at(gv, sid).items() if E.power_player(gv, q) == x["besieger"]):
                gv, ev = _break(dict(gv, tm_sieges=s), turn, sid, x, dict(ev, leaders=True))
            events.append(ev)
        for x, outside in broken:                     # 15.3: broken; the besiegers retreat
            gv, ev = _break(dict(gv, tm_sieges=s), turn, sid, x,
                            {"space": name, "result": "broken", "besieger": x["besieger"], "inside": inside, "outside": outside})
            events.append(ev)
    return dict(gv, tm_sieges=s), events


def retreat(gv: dict, turn: int, sid: str, player: str, dest: str) -> Tuple[dict, dict]:
    """The besieger of a broken siege chooses where its stack goes (15.3), of the spaces that may
    take it now: with none left it is eliminated, as when the siege breaks with none."""
    pend = [p for p in (gv.get("tm_siege_retreats") or []) if p.get("space") == sid]
    if not pend:
        raise E.Refused("No broken siege to leave there")
    p = next((x for x in pend if x["player"] == player), None)
    if not p:
        raise E.Refused("Not your siege")
    if (E.state(gv) or {}).get("to") in (sid, dest):      # its units were not there when that began
        raise E.Refused("A move or battle there is still being resolved")
    dests = retreat_spaces(gv, turn, sid, p["powers"])
    if dests and dest not in dests:
        raise E.Refused("Not a legal space (15.3)")
    gv2, how = _leave(gv, turn, sid, p, dest if dests else None)
    gv2 = dict(gv2, tm_siege_retreats=[x for x in (gv.get("tm_siege_retreats") or []) if x is not p])
    return gv2, dict(how, space=mv.place_name(sid), player=player)


def retreats_due(gv: dict, turn: int) -> Tuple[dict, List[dict]]:
    """The retreats still to choose, against the map as it is now: a stack that has left asks nothing; with
    one legal space or none left there is nothing to choose (15.3, as _break). (new gv, what happened)."""
    todo, events, keep = gv.get("tm_siege_retreats") or [], [], []
    for p in todo:
        here = E.land_at(gv, p["space"])
        if not any(q in here for q in p["powers"]):
            continue
        dests = p["destinations"] if E.state(gv) else retreat_spaces(gv, turn, p["space"], p["powers"])
        if len(dests) > 1 or E.state(gv):
            keep.append(dict({k: v for k, v in p.items() if k != "shut"}, destinations=dests,
                             **shut_note(gv, turn, p["space"], p["powers"], dests)))
            continue
        gv, how = _leave(gv, turn, p["space"], p, dests[0] if dests else None)
        events.append(dict(how, space=mv.place_name(p["space"]), player=p["player"]))
    return (dict(gv, tm_siege_retreats=keep) if keep != todo else gv), events


# 18.5: besiegers stand in a fortified space their power does not control, so
# in Winter they "must return to a fortified space that is controlled by their
# power": the siege ends. Section 18 says nothing else of sieges. The
# exceptions where units may stay: the Canary Islands (18.5, 21.8: "even in
# non-controlled spaces"), and L'Aquila, Atella (after Death of Ferrante of
# Naples, 21.7) and Otranto (after the Ottomans take Otranto, 20.2). There the
# siege is kept, and the recount ends it when the besiegers leave.
WINTER_KEEP = ("l_aquila", "atella", "otranto")


def winter(gv: dict) -> Tuple[dict, List[str]]:
    """Winter (18.5): the besiegers go home, so the sieges end, but where units may stay."""
    from ... import deck_engine as de
    s = sieges(gv)
    spaces = de._tm_board_def()["spaces"]
    keep = {sid: x for sid, x in s.items() if (spaces.get(sid) or {}).get("zone") == CANARIES or sid in WINTER_KEEP}
    ended = [mv.place_name(sid) for sid in s if sid not in keep]
    if not ended and not gv.get("tm_siege_retreats"):
        return gv, []
    return dict(gv, tm_sieges=keep, tm_siege_retreats=[]), ended


def in_winter(gv: Optional[dict], turn: Optional[int] = None) -> bool:
    """The Winter Phase of the turn is under way: begun, and its upkeep still to come."""
    t = (gv or {}).get("tm_winter_started_turn")
    return t is not None and turn in (None, t) and (gv or {}).get("tm_winter_done_turn") != t


def suspend(gv: dict) -> dict:
    """18.5: every player's units go home at the same time, and with them every siege ends (but where units
    may stay). While the players make those moves, one after another here, nobody's going home breaks a
    siege: no recount, and no retreat to choose. The besiegers go home in their own step. A retreat asked
    before this rule (30 Dec 2026) is asked no more, and its siege is on record again (20.1: the Moriscos
    of a besieging formation). A siege nobody is left at goes off the record."""
    for p in gv.get("tm_siege_retreats") or []:
        sid, x = p.get("space"), {k: p.get(k) for k in ("powers", "defender")}
        if _units(gv, sid, x["powers"]) and not siege_of(gv, sid, p.get("player")):
            gv = put(gv, sid, p.get("player"), dict(x, besieger=p.get("player"), def_powers=[], turn=0, since_impulse=0, assaults=[]))
    kept = {sid: x for sid, x in sieges(gv).items()
            if any(E.power_player(gv, q) in {y["besieger"] for y in parties(x)} or q in outside_powers(x)
                   for q, f in E.land_at(gv, sid).items() if f["units"] or f["leaders"])}
    return dict(gv, tm_sieges=kept, tm_siege_retreats=[])


def refresh(db, game, user_id=None, user_name="system") -> List[dict]:
    """After every write (castle/derived.py): recount the sieges and journal what changed."""
    gv = game.game_variables or {}
    if getattr(game, "game_type_code", None) != "tm" or not (gv.get("tm_sieges") or gv.get("tm_siege_retreats")):
        return []
    if in_winter(gv, game.current_turn or 1):
        new, events, left = suspend(copy.deepcopy(gv)), [], []
    else:
        new, events = check(copy.deepcopy(gv), game.current_turn or 1)
        new, left = retreats_due(new, game.current_turn or 1)
    if not events and new == gv:
        return []
    game.game_variables = new
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    from ...deck_engine import _log
    for ev in events:
        _log(db, game.id, game.current_turn or 1, user_id, user_name, "tm_siege_end", ev)
    for ev in left:
        _log(db, game.id, game.current_turn or 1, user_id, user_name, "tm_siege_retreat", ev)
    return events

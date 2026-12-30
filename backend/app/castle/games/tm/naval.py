"""TM: a naval move into the enemy, on the server (Phase 2, PR 6a;
docs/CASTLE_FASE2_DISENO.md section 14). The printed rulebook, 16.1 Naval
Movement Procedure (steps 3 to 9) and 16.2 Naval Combat.

It shares the slot of the land sequence (game_variables.tm_engagement, one at
a time), with kind "naval" and steps "n_...":

  n_gather     the player moves the other ships of the same Naval Move, all of them
               simultaneous, or has it resolved (only from the page's move);
  n_rains      Torrential Rains? (the other players): the naval move is prohibited;
  n_enter      the ships go to their destinations;
  n_intercept  enemy stacks next to a Sea Zone the mover entered "vertically" (no
               ships of his there) may intercept, in Impulse Order: 2 dice + the
               best naval leader's Battle Rating, 9 or more; once one power
               succeeds, no other power tries;
  n_fog_i      a successful interception: Sea Fog makes it fail (any player), and
               no further interception into that zone this impulse;
  n_avoid      with no interception, enemy ships in that Sea Zone may avoid
               battle, all of a fleet's together, to an adjacent port it
               controls or a Sea Zone free of its enemies: 9 or more;
  n_fog_a      a failed avoid battle: Sea Fog makes it succeed (any player);
  n_place      combats in several places: the mover chooses where to fight first;
  n_order      several enemy powers there: the mover chooses whom to fight first
               (allied enemy stacks are not combined); he goes on until he loses
               a combat or has fought each once;
  n_catt/n_cdef  Combat cards: Arquebusiers (3 dice), the only one for naval
               combat; n_cancel: Witchcraft against it;
  n_adm_before  Admiralty, second option, for the Nasrid: 4 dice, and Kemal Reis's
               if he is on the map (his loan for the turn: by hand);
  (the roll)   2 dice a squadron, 1 a corsair, the best naval leader's Battle
               Rating; the defender 1 more in a port (2 in Ragusa); 5-6 hit;
  n_after      Admiralty, first option: 5 dice for either side (any player);
  (result)     more hits win, a tie to the defender; one squadron lost per two
               hits, then the Muslim's corsairs one per hit, an odd hit is one
               more squadron for the loser only; both wiped out: the side that
               rolled more dice (the defender if equal) keeps one; the losses and
               the naval leaders of a side wiped out to the Turn Track;
  n_losses     the owner chooses which squadrons, when they are of several powers;
  n_retreat    in a port the attacker always retreats, to a Sea Zone of that port
               free of enemy ships; in a Sea Zone the loser does, to a port it
               controls or a Sea Zone free of its enemies; none: eliminated.

The Portugal-Spain "War at Sea" after Alcaçovas (20.4) is read from its marker
on the map. Not here: Boarding and Capture (by hand), piracy (PR 6b, 6c).
"""
import copy
from typing import Dict, List, Optional, Tuple

from ... import deck_engine as de
from . import diplomacy as DIP
from . import engagement as E
from . import movecheck as C
from . import moves as mv
from . import spring as sp

TURN_TRACK = "turn_track"
KEMAL = "kemal_reis"
RAGUSA = "ragusa"
# 21.8: Ragusa's squadron is an independent one: it never moves, and any major power may attack it in its port
# (the Djerba corsair, based in Tunis, is the ship of whoever holds Tunis: djerba.py)
INDEPENDENT_NAVY = ("independent", "ragusa")
CARD_NAME = {"TM-059": "Torrential Rains", "TM-057": "Sea Fog", "TM-047": "Admiralty", "TM-042": "Arquebusiers",
             "TM-062": "Witchcraft", "TM-049": "Boarding and Capture"}
WINDOW_STEPS = ("n_rains", "n_fog_i", "n_fog_a", "n_board", "n_adm_before", "n_after", "n_cancel")
WINDOW_CARD = {"n_rains": "TM-059", "n_fog_i": "TM-057", "n_fog_a": "TM-057", "n_adm_before": "TM-047",
               "n_after": "TM-047", "n_cancel": "TM-062", "n_board": "TM-049"}
GREAT_CAPTAIN = "gran_capitan"


def _d():
    return de._tm_board_def()


def _player(p: Optional[str]) -> Optional[str]:
    return E.player_of(p) if p else None


# ── the ships on the map ─────────────────────────────────────────────────────

def _ns(m) -> Optional[str]:
    """The power of a naval unit marker, or None."""
    if m.get("kind") != "unit":
        return None
    c = _d()["catalog"].get(m.get("ctype")) or {}
    return (m.get("lent_to") or c.get("power")) if c.get("unit") == "ns" else None


def ships(gv, loc: str) -> Dict[str, Dict[str, int]]:
    """{power: {'S': squadrons, 'C': corsairs}} in a port or Sea Zone."""
    out: Dict[str, Dict[str, int]] = {}
    for m in E._ms(gv):
        q = _ns(m)
        if q and m.get("space") == loc:
            e = out.setdefault(q, {"S": 0, "C": 0})
            e["C" if m.get("face") == "C" else "S"] += int(m.get("v") or 0)
    return {q: e for q, e in out.items() if e["S"] or e["C"]}


# 16.1: "allied enemy stacks are not combined", and the Muslim and France say which of their
# two powers moves: ships are one force with their own major power's only. Spain's are one
# navy (5.4), France's and Catalonia's on Turn 1, the Muslim's once the Nasrids surrender
# (22.1), and an allied minor's are its major power's (21.3).
ONE_FLEET = {"castile": "spain", "aragon": "spain", "beltranejos": "portugal", "ottoman": "north_africa"}


def fleet(gv, turn, q: Optional[str]) -> Optional[str]:
    """The fleet a power's ships belong to, by the name of its major power (a minor allied to
    nobody, the independents and the Muslim's Papacy: their own)."""
    if not q or q in INDEPENDENT_NAVY:
        return q
    if not _player(q):
        from . import borgia as BG
        from .minors import MAIN_POWER
        pl = E.power_player(gv, q)
        if not pl or q == "papacy" and BG.active(gv):      # 21.7: a limited major power, allied to no Muslim power
            return q
        ctrl = "" if q == "papacy" else (DIP.minors(gv).get(q) or {}).get("control")
        q = ctrl if ctrl and ctrl != "muslim" and _player(ctrl) else MAIN_POWER[pl]
    if q == "catalonia" and turn == 1:
        return "france"
    if q in ("nasrid", "morisco") and (gv or {}).get("nasrids_surrender"):
        return "north_africa"
    return ONE_FLEET.get(q, q)


def fleets(gv, turn, powers) -> set:
    return {fleet(gv, turn, q) for q in powers or () if q}


def navy(gv, turn, player: str, powers) -> Optional[str]:
    """impulses.fleet_of, an allied minor's ships counted with their major power's (21.3)."""
    from . import impulses as IMP
    return IMP.fleet_of(player, [fleet(gv, turn, q) for q in powers or () if q], turn)


def may_join(gv, turn, player: str) -> bool:
    """16.1: whether some ship or Nao of the player may still move as part of the Naval Move action he has just
    taken, at no further CP: one of that navy that has not moved in it (impulses._joins_naval_move)."""
    from . import exploration as XP
    from . import impulses as IMP
    last = IMP._naval_open((gv or {}).get("tm_impulse"), turn, player)
    if not last:
        return False
    d, moved = _d(), last.get("arrived") or []
    same = lambda f: not f or not last.get("fleet") or f == last["fleet"]
    for m in E._ms(gv):
        at = m.get("space")
        if m.get("kind") == "nao":
            nid = m.get("id")
            if (XP.is_ocean(at) or at == XP.BUILT or XP.settlement_zone(at)) and f"nao:{nid}" not in moved \
                    and XP.controller(gv, nid) == player and same(IMP.fleet_of(player, [(XP.nao(nid) or {}).get("power")], turn)):
                return True
        elif not last.get("closed") and _ns(m) and int(m.get("v") or 0) > 0 and at not in moved \
                and (at in d["spaces"] or at in d["seas"]) and E.power_player(gv, _ns(m)) == player and same(navy(gv, turn, player, [_ns(m)])):
            return True
    return False


def leader_power(m: dict) -> Optional[str]:
    """A naval leader's power (Kemal Reis on loan: the Nasrids), or None for the others."""
    from .kemal import power_of
    x = _d()["leaders"].get(m.get("id")) or {}
    return power_of(m, x.get("power")) if m.get("kind") == "leader" and x.get("naval") else None


def naval_leaders(gv, loc: str, player: str, powers=None, turn=0) -> list:
    """The player's naval leaders in a place; with powers, only those of these powers' fleets."""
    own = None if powers is None else fleets(gv, turn, powers)
    return [m for m in E._ms(gv) if m.get("space") == loc and leader_power(m)
            and (E.power_player(gv, leader_power(m)) == player if own is None else fleet(gv, turn, leader_power(m)) in own)]


def left_alone(gv, turn, loc: str, moving: Dict[str, int], with_them=()) -> list:
    """16.1: "that naval leader must accompany one of the naval units that is leaving": the names of the
    naval leaders these ships ({power: n}) would leave alone in loc; with_them: the ids that go too."""
    left: Dict[str, int] = {}
    for q, e in ships(gv, loc).items():
        f = fleet(gv, turn, q)
        left[f] = left.get(f, 0) + e["S"] + e["C"] - moving.get(q, 0)
    going = fleets(gv, turn, moving)
    return [(_d()["leaders"].get(m.get("id")) or {}).get("name", m.get("id")) for m in E._ms(gv)
            if m.get("space") == loc and leader_power(m) and m.get("id") not in with_them
            and fleet(gv, turn, leader_power(m)) in going and left.get(fleet(gv, turn, leader_power(m)), 1) <= 0]


def no_ships_left(gv, loc: str, player: str) -> List[dict]:
    """5.1: "Remove a naval leader from the map if there are no longer naval units present in his location. Return
    him to any home port ... at the start of the next turn": in place, once ships of the player's have left loc by a
    loan or a capture and none is there. What the journal says of each (tm_naval_leader_alone)."""
    if any(E.power_player(gv, q) == player for q in ships(gv, loc)):
        return []
    lead = naval_leaders(gv, loc, player)
    for m in lead:
        m["space"] = TURN_TRACK
    return [{"leader": (_d()["leaders"].get(m["id"]) or {}).get("name", m["id"]), "place": mv.place_name(loc), "rule": "5.1"} for m in lead]


def alone_text(name: str) -> str:
    return f"{name} would stay alone: a naval leader must go with the last naval unit of his power (16.1)"


def by_power(picks: list) -> Dict[str, int]:
    """The ships of the picks, {power: n}."""
    out: Dict[str, int] = {}
    for c, n in E.by_class(picks).items():
        out[mv.cls_parts(c)[0]] = out.get(mv.cls_parts(c)[0], 0) + n
    return out


def caught_alone(gv) -> List[dict]:
    """13.1: "If a naval leader is ever alone in an unfortified space when enemy land units enter due to
    enemy movement, retreat, or interception, place that leader on the Turn Track": those leaders."""
    out = []
    for m in E._ms(gv):
        q, sid = leader_power(m), m.get("space")
        if not q or C.kind(sid) != "space" or E.fortified(gv, sid):
            continue
        land = [p for p, f in E.land_at(gv, sid).items() if f["units"]]
        if any(E.enemy(gv, q, p, sid) for p in land) and all(E.enemy(gv, q, p, sid) for p in land + list(ships(gv, sid))):
            out.append(m)
    return out


def clear_alone(db, game) -> bool:
    """After every write (castle/derived.py): the naval leaders the enemy finds alone (13.1)."""
    gv = game.game_variables or {}
    if not gv.get("tm_board") or not isinstance(gv.get("tm_markers"), list) or not caught_alone(gv):
        return False
    gv = copy.deepcopy(gv)
    caught = [(m["id"], m["space"]) for m in caught_alone(gv)]
    for m in caught_alone(gv):
        m["space"] = TURN_TRACK
    de._tm_save_gv(db, game, gv)
    for lid, sid in caught:
        de._log(db, game.id, game.current_turn or 1, None, "system", "tm_naval_leader_alone", {
            "leader": (_d()["leaders"].get(lid) or {}).get("name", lid), "place": mv.place_name(sid)})
    return True


def _br(leader_markers: list) -> int:
    d = _d()["leaders"]
    return max([int((d.get(m.get("id")) or {}).get("battle") or 0) for m in leader_markers] or [0])


def war_at_sea(gv) -> bool:
    """20.4: after Alcaçovas, Portugal and Spain are still at war at sea while its marker is on the map."""
    return any(m.get("type") == "war_at_sea" for m in E._ms(gv) if m.get("kind") in ("piece", "status", "marker"))


def naval_war(gv, a: Optional[str], b: Optional[str]) -> bool:
    if not a or not b or E.power_player(gv, a) and E.power_player(gv, a) == E.power_player(gv, b):
        return False
    if any(x in INDEPENDENT_NAVY for x in (a, b)):
        return True                                   # independent ships defend their port against anybody (21.8)
    if E.at_war(gv, a, b):
        return True
    return war_at_sea(gv) and {E.power_player(gv, a), E.power_player(gv, b)} == {"portugal", "spain"}


def _hostile(gv, q: str, powers) -> bool:
    return any(naval_war(gv, q, p) for p in powers)


def adjacent(gv, turn, loc: str, powers) -> List[str]:
    """16.1: a port's Sea Zones; a Sea Zone's ports and the Sea Zones across its
    boundaries (the straits of Gibraltar and Messina only when open to these powers)."""
    seas = C._seas()
    if C.kind(loc) == "space":
        return [z for z in C.port_seas(gv, turn, loc, powers) if z in seas]
    if loc not in seas:
        return []
    bd = E.board(gv, turn)
    out = [s for s, x in _d()["spaces"].items() if loc in (x.get("ports") or []) and bd.in_play(s)      # 2.4
           and C.river_open(gv, turn, s, powers)]
    for y in seas:
        link = C.sea_link(loc, y)
        if link and (link != "conditional" or C.strait_open(gv, turn, loc, y, powers)):
            out.append(y)
    return sorted(set(out))


def picks_at(gv, loc: str, powers, player: str, turn=None) -> list:
    """The ships of these powers and the player's naval leaders in a place, as picks
    (with the turn, only the leaders of these powers' fleets)."""
    classes: Dict[str, int] = {}
    for m in E._ms(gv):
        q = _ns(m)
        if q in powers and m.get("space") == loc:
            c = sp._cls(m)
            classes[c] = classes.get(c, 0) + int(m.get("v") or 0)
    out = [{"cls": c, "n": n} for c, n in sorted(classes.items()) if n]
    lead = naval_leaders(gv, loc, player) if turn is None else naval_leaders(gv, loc, player, powers, turn)
    return out + [{"item": {"kind": "leader", "id": m.get("id")}} for m in lead]


def player_powers_at(gv, loc: str, player: str) -> List[str]:
    return sorted(q for q in ships(gv, loc) if E.power_player(gv, q) == player)


def fleet_at(gv, turn, loc: str, powers) -> List[str]:
    """The powers whose ships in a place are of the same fleet as any of these."""
    own = fleets(gv, turn, powers)
    return sorted(q for q in ships(gv, loc) if fleet(gv, turn, q) in own)


def _mover(picks) -> List[str]:
    return [q for q in E.mover_powers(picks) if q]


def enemies_at(gv, loc: str, powers, mover_player: str, turn=0) -> List[str]:
    """The enemy powers with ships in a place. A fleet with a power at war is an enemy whole (16.1)."""
    own = fleets(gv, turn, powers)
    foe = {fleet(gv, turn, q) for q in ships(gv, loc) if E.power_player(gv, q) != mover_player and _hostile(gv, q, powers)}
    return sorted(q for q in ships(gv, loc) if fleet(gv, turn, q) in foe - own)


def _in_order(gv, turn, powers) -> List[Tuple[str, str]]:
    """[(player, fleet)] of these powers in Impulse Order (a player's main power first); not
    those no player answers for."""
    from .minors import MAIN_POWER
    out = {(E.power_player(gv, q), fleet(gv, turn, q)) for q in powers}
    order = {p: i for i, p in enumerate(E.IMPULSE)}
    return sorted((x for x in out if x[0] in order), key=lambda x: (order[x[0]], x[1] != MAIN_POWER.get(x[0]), x[1]))


def intercept_candidates(gv, turn, to: str, powers, mover_player: str) -> List[dict]:
    """16.1 step 4: the enemy stacks next to the Sea Zone entered that may intercept."""
    if C.kind(to) != "sea" or C.kind(to) is None:
        return []
    here = ships(gv, to)
    own = fleets(gv, turn, powers)
    out = []
    locs = [s for s, x in _d()["spaces"].items() if to in (x.get("ports") or [])] + \
           [y for y in C._seas() if C.sea_link(to, y)]
    for loc in sorted(set(locs)):
        there = ships(gv, loc)
        if any(fleet(gv, turn, q) in own for q in there):
            continue                                  # a place with the active power's ships may not intercept
        for pl, fl in _in_order(gv, turn, enemies_at(gv, loc, powers, mover_player, turn)):
            qs = [q for q in there if fleet(gv, turn, q) == fl]
            link = C.sea_link(loc, to) if C.kind(loc) == "sea" else "port"
            if link == "conditional" and not C.strait_open(gv, turn, loc, to, qs):
                continue
            if link == "port" and not C.river_open(gv, turn, loc, qs):
                continue                              # 16.8: Seville without Jerez
            if any(E.power_player(gv, r) != pl and fleet(gv, turn, r) not in own and _hostile(gv, r, qs) for r in here):
                continue                              # hostile ships already there, normally oriented
            out.append({"player": pl, "fleet": fl, "space": loc, "powers": qs})
    order = _in_order(gv, turn, [q for c in out for q in c["powers"]])
    return sorted(out, key=lambda c: (order.index((c["player"], c["fleet"])), c["space"]))


def may_sequence(gv, turn, frm: str, to: str, picks: list) -> bool:
    """A naval move the 16.1 sequence can carry: ships (not a leader alone, not a
    Nao) of one player to an adjacent place, the engagement on. With no enemy to
    answer it, it still opens for Torrential Rains when someone wants to be asked."""
    if not E.enabled(gv) or not picks:
        return False
    if any(mv.pick_cat(p) != "naval" or (p.get("item") or {}).get("kind") == "nao" for p in picks):
        return False
    if not any(p.get("cls") for p in picks) or C.kind(frm) is None or C.kind(to) is None:
        return False
    powers = _mover(picks)
    player = E.power_player(gv, powers[0]) if powers else None
    return bool(player) and to in adjacent(gv, turn, frm, powers)


def needs_sequence(gv, turn, frm: str, to: str, picks: list) -> bool:
    """Does this naval move open the 16.1 sequence? Ships (not a leader alone, not
    a Nao) to an adjacent place with enemy ships, or into a Sea Zone where enemy
    ships next to it may intercept."""
    if not may_sequence(gv, turn, frm, to, picks):
        return False
    powers = _mover(picks)
    player = E.power_player(gv, powers[0])
    if enemies_at(gv, to, powers, player, turn):
        return True
    return not fleet_at(gv, turn, to, powers) and bool(intercept_candidates(sailed(gv, frm, to, picks), turn, to, powers, player))


def sailed(gv, frm: str, to: str, picks: list) -> dict:
    """The map once these ships have moved: who may intercept is judged then (16.1 steps 2 and 4,
    "a location that now contains naval units from the active power")."""
    try:
        return E.relocate(gv, frm, to, picks)
    except E.Refused:
        return gv


# ── the sequence ─────────────────────────────────────────────────────────────

def start(port, frm: str, to: str, picks: list, by: str, warnings: Optional[list] = None, gather: bool = False) -> dict:
    """gather: wait for the other stacks of the same Naval Move, if the fleet has more ships (16.1 step 2)."""
    gv = port.gv()
    if E.state(gv):
        raise E.Refused(E.busy_text(E.state(gv)))
    why = mv.problem(gv, frm, to, picks, port.turn())
    if why:
        raise E.Refused(why)
    powers = _mover(picks)
    mover = E.power_player(gv, powers[0])
    st = {"id": int(((gv.get("tm_engagement") or {}).get("id") or 0)) + 1, "kind": "naval", "turn": port.turn(),
          "mover": mover, "powers": powers, "from": frm, "to": to, "picks": picks,
          "vertical": C.kind(to) == "sea" and not fleet_at(gv, port.turn(), to, powers),
          "step": "n_rains", "waiting": [p for p in port.players() if p != mover], "pending": {"cards": ["TM-059"]},
          "cands": None, "ci": 0, "iwin": None, "fogged": False, "avoiders": None, "ai": 0,
          "fought": [], "fight": None, "notes": []}
    from . import impulses as IMP
    moved = IMP.arrived_now(gv.get("tm_impulse"), port.turn(), mover, navy(gv, port.turn(), mover, powers), frm)
    if gather and others_to_move(E.relocate(gv, frm, TURN_TRACK, picks), port.turn(), powers, moved):
        st["stacks"], st["moved"] = [{"from": frm, "to": to, "picks": picks}], moved
        st["step"], st["waiting"], st["pending"] = "n_gather", [mover], {"ask": "n_gather"}
    port.save_gv(dict(gv, tm_engagement=st))
    port.log("tm_naval_start", {"id": st["id"], "mover": mover, "from": mv.place_name(frm), "to": mv.place_name(to),
                                "what": E.describe(gv, frm, picks), **({"warnings": warnings} if warnings else {})})
    return E._advance(port)


def ask_nao(port, frm: str, to: str, picks: list, player: str, naval: dict) -> dict:
    """16.1 step 3: Torrential Rains against the move of Naos, "declared prior to any rolls for Navigation or
    for exploration of the Terra Incognita". naval: what tm_spend_cp takes, for when it is over."""
    gv = port.gv()
    if E.state(gv):
        raise E.Refused(E.busy_text(E.state(gv)))
    st = {"id": int(((gv.get("tm_engagement") or {}).get("id") or 0)) + 1, "kind": "nao_voyage", "turn": port.turn(),
          "mover": player, "powers": [], "from": frm, "to": to, "picks": picks, "nao": picks[0]["item"]["id"], "naval": naval,
          "step": "n_rains", "waiting": [p for p in port.players() if p != player], "pending": {"cards": ["TM-059"]}, "notes": []}
    port.save_gv(dict(gv, tm_engagement=st))
    return E._advance(port)


# ── one Naval Move, several stacks (16.1 step 2: "all moves are considered simultaneous") ──
# A move the enemy may answer waits in n_gather for the other stacks of the same Naval Move
# (st["stacks"]); the player then has it resolved: all of them move, and steps 4, 6 and 9 go
# over their destinations (st["stops"], each with its own copy of the PER_STOP fields, the
# one at hand, st["k"], in the state itself). A sequence without "stacks" is a single move.
PER_STOP = ("from", "to", "picks", "vertical", "cands", "ci", "iwin", "ifleet", "fogged", "avoiders", "ai", "avoid",
            "fought", "fight", "mover_out")


def gathering(gv, picks: list) -> bool:
    """A Naval Move waits for its other stacks, and these ships are of the fleet that moves."""
    st = E.state(gv) or {}
    powers = _mover(picks or [])
    return st.get("step") == "n_gather" and bool(powers) and fleets(gv, st["turn"], powers) <= fleets(gv, st["turn"], st["powers"]) \
        and all(mv.pick_cat(p) == "naval" and (p.get("item") or {}).get("kind") != "nao" for p in picks)


def unmoved(gv, st: dict) -> dict:
    """The map with only the ships the open Naval Move has not taken yet at their places."""
    for x in st.get("stacks") or []:
        gv = E.relocate(gv, x["from"], TURN_TRACK, x["picks"])
    return gv


def others_to_move(gv, turn, powers, moved=()) -> bool:
    """Has the fleet more ships on the main map that may still move in this Naval Move?"""
    places = {m.get("space") for m in E._ms(gv) if _ns(m) and int(m.get("v") or 0) > 0 and C.kind(m.get("space"))}
    return any(left_to_move(gv, turn, x, powers) for x in places - set(moved))


def left_to_move(gv, turn, loc: str, powers) -> int:
    """Ships of this fleet in a place that lost no naval combat in this impulse (16.1)."""
    from . import impulses as IMP
    here = {q: e["S"] + e["C"] for q, e in ships(gv, loc).items() if q in fleet_at(gv, turn, loc, powers)}
    return sum(max(0, n - IMP.lost_at_sea(gv.get("tm_impulse"), turn, loc, q)) for q, n in here.items())


def check_stack(port, frm: str, to: str, picks: list) -> None:
    """Whether these ships may join the Naval Move that waits in n_gather (Refused if not)."""
    gv = port.gv()
    st = E.state(gv)
    left = unmoved(gv, st)
    if frm in (st.get("moved") or []):
        raise E.Refused(f"The ships in {mv.place_name(frm)} have already moved in this Naval Move (16.1): "
                        f"resolve it, and take another (1 CP)")
    why = mv.problem(left, frm, to, picks, port.turn())
    if why:
        raise E.Refused(why)
    if to not in adjacent(gv, st["turn"], frm, _mover(picks)) or not any(p.get("cls") for p in picks):
        raise E.Refused(f"{mv.place_name(to)} is not adjacent to {mv.place_name(frm)} (16.1)")


def add_stack(port, frm: str, to: str, picks: list, warnings: Optional[list] = None) -> dict:
    """Another stack of the Naval Move that waits in n_gather."""
    check_stack(port, frm, to, picks)
    gv = port.gv()
    st = copy.deepcopy(E.state(gv))
    left = unmoved(gv, st)
    st["stacks"].append({"from": frm, "to": to, "picks": picks})
    st["powers"] = st["powers"] + [q for q in _mover(picks) if q not in st["powers"]]
    port.save_gv(dict(gv, tm_engagement=st))
    port.log("tm_naval_start", {"id": st["id"], "mover": st["mover"], "from": mv.place_name(frm), "to": mv.place_name(to),
                                "what": E.describe(left, frm, picks), "same_move": True,
                                **({"warnings": warnings} if warnings else {})})
    if not others_to_move(unmoved(gv, st), st["turn"], st["powers"], st.get("moved") or []):
        _resolve(port, st)
        port.save_gv(dict(port.gv(), tm_engagement=st))
    return E._advance(port)


def _resolve(port, st: dict) -> None:
    """No more stacks: the other players' cards, and the moves (16.1 steps 2 and 3)."""
    from . import impulses as IMP
    gv = port.gv()
    if gv.get("tm_impulse"):
        port.save_gv(dict(gv, tm_impulse=IMP.close_naval_move(gv["tm_impulse"], st["turn"], st["mover"])))
    st["step"], st["waiting"], st["pending"] = "n_rains", [p for p in port.players() if p != st["mover"]], {"cards": ["TM-059"]}


def _put(st: dict, k: int) -> None:
    """The k-th destination becomes the one at hand; the one that was goes back to its place."""
    if st.get("k") is not None:
        st["stops"][st["k"]].update({f: st.get(f) for f in PER_STOP})
    st["k"] = k
    st.update({f: copy.deepcopy(st["stops"][k].get(f)) for f in PER_STOP})


def _next_stop(st: dict, step: str) -> bool:
    """The step for the next destination, if there is one; else back to the first (16.1: each
    step is done for all of them before the next)."""
    if not st.get("stops"):
        return False
    more = st["k"] + 1 < len(st["stops"])
    _put(st, st["k"] + 1 if more else 0)
    if more:
        st["step"] = step
    return more


def _enter(port, st: dict) -> dict:
    """16.1 step 2: every stack of the Naval Move goes to its destination."""
    gv = port.gv()
    stacks = st.get("stacks") or [{"from": st["from"], "to": st["to"], "picks": st["picks"]}]
    if st.get("stacks"):
        left = unmoved(gv, st)                        # "a Sea Zone with no units controlled by the active major power"
        stops = []
        for x in stacks:
            if x["to"] not in [y["to"] for y in stops]:
                stops.append({"from": x["from"], "to": x["to"], "picks": x["picks"], "cands": None, "ci": 0, "iwin": None,
                              "fogged": False, "avoiders": None, "ai": 0, "fought": [], "fight": None,
                              "vertical": C.kind(x["to"]) == "sea" and not fleet_at(left, st["turn"], x["to"], st["powers"])})
        if len(stops) > 1:
            st["stops"], st["k"] = stops, None
            _put(st, 0)
        else:
            st.update(stops[0])
    for x in stacks:
        gv = E.relocate(gv, x["from"], x["to"], x["picks"])
    port.save_gv(dict(gv, tm_engagement=st))
    for x in stacks:
        port.log("tm_naval_enter", {"id": st["id"], "to": mv.place_name(x["to"]), "what": E.describe(gv, x["to"], x["picks"])})
    st["step"], st["ci"], st["cands"] = "n_intercept", 0, None
    return st


def _end(port, st: dict, result: str) -> dict:
    st["step"], st["waiting"], st["pending"] = "done", [], None
    port.log("tm_engage_end", {"id": st["id"], "result": result})
    return st


def _may_go_first(gv, st: dict) -> List[dict]:
    """16.1 step 4: the player's other stacks still to try, any of which may go before the one asked."""
    cands, i = st["cands"], st["ci"]
    return [c for c in cands[i + 1:] if c["player"] == cands[i]["player"] and not _may_not_intercept(st, c)
            and any(p.get("cls") for p in picks_at(gv, c["space"], c["powers"], c["player"], st["turn"]))]


def _may_not_intercept(st: dict, c: dict) -> bool:
    """Sea Fog stops them all; once one power succeeds, no other tries (16.1)."""
    if st["fogged"]:
        return True
    if st.get("ifleet"):
        return c.get("fleet") != st["ifleet"]
    return bool(st["iwin"]) and c["player"] != st["iwin"]


def advance(port, st: dict) -> dict:
    from . import impulses as IMP
    gv = port.gv()
    step = st["step"]
    if step == "n_gather":
        st["waiting"], st["pending"] = [st["mover"]], {"ask": "n_gather"}
        return st
    if step == "n_enter":
        return _enter(port, st)
    if step == "n_intercept":
        if st["cands"] is None:
            st["cands"] = intercept_candidates(gv, st["turn"], st["to"], st["powers"], st["mover"]) if st["vertical"] else []
            st["fogged"] = bool(st["fogged"]) or IMP.fogged(gv.get("tm_impulse"), st["turn"], st["to"])   # by an earlier move
        cands = st["cands"]
        while st["ci"] < len(cands) and _may_not_intercept(st, cands[st["ci"]]):
            st["ci"] += 1
        if st["ci"] < len(cands):
            c = cands[st["ci"]]
            avail = picks_at(gv, c["space"], c["powers"], c["player"], st["turn"])
            if not any(p.get("cls") for p in avail):      # gone to intercept elsewhere
                st["ci"] += 1
                return st
            st["waiting"] = [c["player"]]
            st["pending"] = {"ask": "n_intercept", "space": c["space"], "powers": c["powers"], "avail": avail}
            rest = [x["space"] for x in _may_go_first(gv, st)]
            if rest:                                  # "the owning player chooses the order of those attempts"
                st["pending"]["others"] = rest
            return st
        if not _next_stop(st, "n_intercept"):
            st["step"] = "n_avoid"
        return st
    if step == "n_avoid":
        if st["avoiders"] is None:                    # step 6: only where nobody intercepted a "vertical" stack
            foes = enemies_at(gv, st["to"], st["powers"], st["mover"], st["turn"]) if st["vertical"] and not st["iwin"] else []
            st["avoiders"], st["ai"] = [{"player": p, "fleet": f} for p, f in _in_order(gv, st["turn"], foes)], 0
        av = st["avoiders"]
        if st["ai"] < len(av):
            a = av[st["ai"]] if isinstance(av[st["ai"]], dict) else {"player": av[st["ai"]]}     # a saved game: a player
            powers = _avoiding(gv, st, a)
            st["waiting"] = [a["player"]]
            st["pending"] = {"ask": "n_avoid", "powers": powers,
                             "destinations": avoid_destinations(gv, st["turn"], st["to"], a["player"], powers)}
            return st
        if not _next_stop(st, "n_avoid"):
            st["step"] = "n_places" if st.get("stops") else "n_fights"
        return st
    if step == "n_places":
        return _next_place(port, st)
    if step == "n_fights":
        return _next_fight(port, st)
    if step == "n_catt":
        st["waiting"] = [st["mover"]]
        st["pending"] = {"ask": "combat", "side": "att", "cards": ["TM-042"]}
        return st
    if step == "n_cdef":
        st["waiting"] = [st["fight"]["def_player"]]
        st["pending"] = {"ask": "combat", "side": "def", "cards": ["TM-042"]}
        return st
    if step == "n_adm_before_open":
        f = st["fight"]
        if "nasrid" in f["att_powers"] + f["def_powers"] and not f.get("admiralty"):
            st["step"], st["waiting"], st["pending"] = "n_adm_before", list(port.players()), dict({"cards": ["TM-047"]}, **({"kemal": True} if _kemal_in_play(gv) else {}))
        else:
            st["step"] = "n_roll"
        return st
    if step == "n_roll":
        return _roll(port, st)
    if step == "n_result" and st.get("kind") == "ov_war":
        st["step"], st["waiting"], st["pending"] = "done", [], None       # ov_war.after_admiralty
        return st
    if step == "n_result":
        return _result(port, st)
    if step == "n_retreat_open":
        return _retreat_open(port, st)
    raise RuntimeError(f"naval: unknown step {step}")


def _avoiding(gv, st: dict, a: dict) -> List[str]:
    """The powers that avoid battle together: a fleet's (in a saved game, a player's)."""
    if not a.get("fleet"):
        return player_powers_at(gv, st["to"], a["player"])
    return [q for q in ships(gv, st["to"]) if fleet(gv, st["turn"], q) == a["fleet"]]


def _open_to(gv, turn, bd, loc: str, player: str, powers) -> bool:
    """A port ships may avoid battle or retreat to: one their power controls (16.1 step 6, 16.2
    step 9), without Plague (TM-117: "No land or naval units may move into these spaces") nor Unrest (12.4:
    "Units may not ... retreat, or avoid battle into or through a space in unrest")."""
    ctrl = bd.controller(loc)
    if loc in E.unrest_spaces(gv, powers):
        return False
    if any(m.get("kind") == "status" and m.get("type") == "plague" and m.get("space") == loc for m in E._ms(gv)):
        return False
    return bool(ctrl) and (E.power_player(gv, ctrl) or ctrl) == player and fleet(gv, turn, ctrl) in fleets(gv, turn, powers)


def avoid_destinations(gv, turn, sid: str, player: str, powers=None) -> List[str]:
    powers = powers or player_powers_at(gv, sid, player)
    bd = E.board(gv, turn)
    out = []
    for loc in adjacent(gv, turn, sid, powers):
        if C.kind(loc) == "space":
            if _open_to(gv, turn, bd, loc, player, powers):
                out.append(loc)
        elif not any(_hostile(gv, q, powers) for q in ships(gv, loc)):
            out.append(loc)
    return out


# ── the combats ──────────────────────────────────────────────────────────────

def _against(gv, st: dict) -> List[str]:
    """The enemy fleets still to fight at the place at hand, each by one of its powers there."""
    t = st["turn"]
    foes = enemies_at(gv, st["to"], st["powers"], st["mover"], t)
    if st.get("only"):                                # 9.4: the two powers now at war, nobody else
        foes = [q for q in foes if fleet(gv, t, q) in st["only"] and q in st.get("at_war", [q])]
    done = fleets(gv, t, st["fought"])
    out = {}
    for q in foes:
        f = fleet(gv, t, q)
        if f not in done:
            out[f] = f if f in foes else out.get(f, q)
    return sorted(out.values())


def _next_place(port, st: dict) -> dict:
    """16.1 step 9: the naval combats of a Naval Move "in any order it desires"."""
    gv = port.gv()
    _put(st, st["k"])
    todo = []
    for i, x in enumerate(st["stops"]):
        here = dict(st, **x)
        if not x.get("done") and fleet_at(gv, st["turn"], x["to"], st["powers"]) and _against(gv, here):
            todo.append({"k": i, "to": x["to"], "against": _against(gv, here)})
    if not todo:
        return _end(port, st, "naval combats fought" if any(x["fought"] for x in st["stops"]) else "no naval combat")
    if len(todo) > 1:
        st["step"], st["waiting"], st["pending"] = "n_place", [st["mover"]], {"ask": "n_place", "options": todo}
        return st
    _put(st, todo[0]["k"])
    st["step"] = "n_fights"
    return st


def _place_done(port, st: dict, result: str) -> dict:
    """No more combats at the place at hand."""
    if not st.get("stops"):
        return _end(port, st, result)
    st["stops"][st["k"]]["done"] = True
    st["step"], st["waiting"], st["pending"] = "n_places", [], None
    return st


def _next_fight(port, st: dict) -> dict:
    gv = port.gv()
    if st.get("mover_out"):
        return _place_done(port, st, "the attacker was wiped out" if st["mover_out"] == "wiped" else "the attacker retreated")
    own = [q for q in fleet_at(gv, st["turn"], st["to"], st["powers"]) if q in st.get("at_war", [q])]
    left = _against(gv, st) if own else []
    if not left:
        return _place_done(port, st, "no naval combat" if not st["fought"] else "naval combats fought")
    may = _may_board(port, gv, st)
    if may:                                           # TM-049: "playable even before a naval combat"
        st["asked_board"] = (st.get("asked_board") or []) + [st["to"]]
        st["step"], st["waiting"], st["pending"] = "n_board", may, {"cards": ["TM-049"]}
        return st
    if len(left) > 1:
        st["waiting"], st["pending"] = [st["mover"]], {"ask": "n_order", "options": left}
        st["step"] = "n_order"
        return st
    return _begin_fight(port, st, left[0])


def _may_board(port, gv: dict, st: dict) -> List[str]:
    """Who could capture a squadron in the Sea Zone at hand (TM-049), asked once before its combats."""
    from .events import boarding_targets
    if C.kind(st["to"]) != "sea" or st["to"] in (st.get("asked_board") or []) \
            or (gv.get("tm_impulse") or {}).get("turn") != st["turn"]:      # a Response card: in the Action Phase (6.1)
        return []
    here = lambda p: [i for i in boarding_targets(gv, p)[1] if E._ms(gv)[i].get("space") == st["to"]]
    return [p for p in port.players() if here(p)]


def _board(port, st: dict, player: str, data: dict) -> dict:
    """TM-049 in the window before the combats: the squadron {cls} of the zone changes sides, and
    whoever still has an enemy there fights."""
    from . import events as EV
    gv = port.gv()
    i = _boardable(gv, st, player, data)
    ref = EV.squadron_ref(E._ms(gv)[i])
    form = EV._form("Boarding and Capture", [EV._pick("target", "Capture", [ref])])
    EV._boarding_finish(port, player, {"form": form, "data": {}}, {"target": ref})
    st["step"], st["waiting"], st["pending"] = "n_fights", [], None
    return st


def board_options(gv: dict, st: dict, player: str) -> List[dict]:
    """The squadrons of the Sea Zone the player's Boarding and Capture may take, one of each kind."""
    from . import spring as SP
    from .events import boarding_targets
    kinds = {SP._cls(E._ms(gv)[i]) for i in boarding_targets(gv, player)[1] if E._ms(gv)[i].get("space") == st["to"]}
    return [{"cls": c, "label": mv.cls_label(c)} for c in sorted(kinds)]


def _boardable(gv: dict, st: dict, player: str, data: dict) -> int:
    from . import spring as SP
    from .events import boarding_targets
    got = [i for i in boarding_targets(gv, player)[1] if E._ms(gv)[i].get("space") == st["to"]
           and data.get("cls") in (None, SP._cls(E._ms(gv)[i]))]
    if not got or (data.get("cls") is None and len({SP._cls(E._ms(gv)[i]) for i in got}) > 1):
        raise E.Refused("Choose the squadron of an opponent to capture, in this Sea Zone")
    return got[0]


def _begin_fight(port, st: dict, q: str) -> dict:
    gv = port.gv()
    t = st["turn"]
    # 9.4: "between the two powers" now at war: not the ships of their fleets that have wars of their own
    side = lambda powers: [x for x in fleet_at(gv, t, st["to"], powers) if x in st.get("at_war", [x])]
    foes = [q] + [x for x in side([q]) if x != q]
    st["fight"] = {"def_power": q, "def_player": E.power_player(gv, q) or q, "def_powers": foes,
                   "att_powers": side(st["powers"]),
                   "cards": {"att": [], "def": []}, "extra": {"att": 0, "def": 0}, "roll": None, "notes": []}
    st["fought"] += foes
    st["step"], st["waiting"], st["pending"] = "n_catt", [], None
    port.log("tm_naval_combat", {"id": st["id"], "place": mv.place_name(st["to"]), "attacker": st["mover"],
                                 "defender": " + ".join(mv.power_name(x) for x in foes), "port": C.kind(st["to"]) == "space"})
    return st


def side_dice(gv, loc: str, powers, player: str, turn=0) -> int:
    n = 0
    for q, e in ships(gv, loc).items():
        if q in powers:
            n += 2 * e["S"] + e["C"]
    return n + _br(naval_leaders(gv, loc, player, powers, turn))


def _kemal_in_play(gv) -> bool:
    return any(m.get("kind") == "leader" and m.get("id") == KEMAL and m.get("space") not in (TURN_TRACK,)
               and not str(m.get("space") or "").startswith("dungeon") for m in E._ms(gv))


def arquebusiers(gv, loc: str, powers) -> int:
    """TM-042 in a naval combat: 3 dice, and "if the Great Captain is present for your side in any of
    these types of combats add 1 additional die"."""
    there = any(m.get("kind") == "leader" and m.get("id") == GREAT_CAPTAIN and m.get("space") == loc for m in E._ms(gv))
    return 4 if there and set(powers) & {"spain", "castile", "aragon"} else 3


def fight_dice(gv, st: dict) -> Tuple[int, int]:
    """The dice of the attacker and the defender in the combat at hand (16.2), with the cards played."""
    f = st["fight"]
    loc = st["to"]
    att = side_dice(gv, loc, f["att_powers"], st["mover"], st["turn"]) + (arquebusiers(gv, loc, f["att_powers"]) if "TM-042" in f["cards"]["att"] else 0) + f["extra"]["att"]
    dfn = side_dice(gv, loc, f["def_powers"], f["def_player"], st["turn"]) + (arquebusiers(gv, loc, f["def_powers"]) if "TM-042" in f["cards"]["def"] else 0) + f["extra"]["def"]
    if C.kind(loc) == "space":
        dfn += 2 if loc == RAGUSA else 1              # the defender in a port (21.8 Ragusa: 2)
    return att, dfn


def _roll(port, st: dict) -> dict:
    gv = port.gv()
    f = st["fight"]
    loc = st["to"]
    att, dfn = fight_dice(gv, st)
    a = port.roll(max(0, att), "TM 16.2 naval combat: attacker")
    d = port.roll(max(0, dfn), "TM 16.2 naval combat: defender")
    hits = lambda xs: sum(1 for x in xs if x >= 5)
    f["roll"] = {"att": {"dice": a, "hits": hits(a)}, "def": {"dice": d, "hits": hits(d)}}
    port.log("tm_naval_roll", {"id": st["id"], "place": mv.place_name(loc),
                               "attacker": f["roll"]["att"], "defender": f["roll"]["def"],
                               "cards": {"att": [CARD_NAME[c] for c in f["cards"]["att"]],
                                         "def": [CARD_NAME[c] for c in f["cards"]["def"]]}})
    st["step"], st["waiting"], st["pending"] = "n_after", list(port.players()), {"cards": ["TM-047"]}
    return st


def losses_for(sq: int, cor: int, hits: int, loser: bool) -> tuple:
    """16.2 step 8: (squadrons, corsairs) lost to these hits: a squadron for every two; "each
    remaining hit eliminates one corsair"; an odd hit still left, one more squadron of the loser."""
    ks = min(sq, hits // 2)
    rest = hits - 2 * ks
    kc = min(cor, rest)
    if (rest - kc) % 2 and loser and sq > ks:
        ks += 1
    return ks, kc


def fleet_counts(gv, loc: str, powers) -> Tuple[int, int]:
    """(squadrons, corsairs) of these powers in a place."""
    here = [e for q, e in ships(gv, loc).items() if q in powers]
    return sum(e["S"] for e in here), sum(e["C"] for e in here)


def loss_plan(have: Dict[str, tuple], hits: Dict[str, int], dice: Dict[str, int]) -> tuple:
    """16.2 steps 7 to 9, by side ("att", "def"): who wins, what each loses ({sq, cor, ks, kc}: present and
    lost) and, both wiped out, the side that keeps one (the one with more dice)."""
    winner = "att" if hits["att"] > hits["def"] else "def"
    plan = {}
    for side in ("att", "def"):
        sq, cor = have[side]
        ks, kc = losses_for(sq, cor, hits["def" if side == "att" else "att"], loser=(side != winner))
        plan[side] = {"sq": sq, "cor": cor, "ks": ks, "kc": kc}
    keep = None
    if all(p["ks"] == p["sq"] and p["kc"] == p["cor"] and (p["sq"] + p["cor"]) > 0 for p in plan.values()):
        keep = "att" if dice["att"] > dice["def"] else "def"
        plan[keep]["ks" if plan[keep]["ks"] else "kc"] -= 1
    return winner, plan, keep


def _result(port, st: dict) -> dict:
    gv = port.gv()
    f = st["fight"]
    loc = st["to"]
    r = f["roll"]
    ah, dh = r["att"]["hits"], r["def"]["hits"]
    winner, plan, keep = loss_plan({s: fleet_counts(gv, loc, f[f"{s}_powers"]) for s in ("att", "def")}, {"att": ah, "def": dh},
                                   {s: len(r[s]["dice"]) + int(r[s].get("more") or 0) for s in ("att", "def")})    # Admiralty's dice too
    f["winner"] = winner
    if keep:
        f["notes"].append(f"both sides wiped out: the {'attacker' if keep == 'att' else 'defender'} keeps one (16.2)")
    f["plan"] = plan
    port.log("tm_naval_result", {"id": st["id"], "place": mv.place_name(loc), "winner": winner,
                                 "attacker_hits": ah, "defender_hits": dh, "notes": f["notes"]})
    f["queue"] = [s for s in ("def", "att") if plan[s]["ks"] or plan[s]["kc"]]
    return _apply_next_loss(port, st)


def _apply_next_loss(port, st: dict) -> dict:
    f = st["fight"]
    while f["queue"]:
        side = f["queue"][0]
        powers, pl = (f["att_powers"], st["mover"]) if side == "att" else (f["def_powers"], f["def_player"])
        gv = port.gv()
        p = f["plan"][side]
        sq_classes = [x for x in picks_at(gv, st["to"], powers, pl, st["turn"]) if x.get("cls") and mv.cls_parts(x["cls"])[2] != "C"]
        if p["ks"] and len(sq_classes) > 1 and pl in port.players():
            st["step"], st["waiting"] = "n_losses", [pl]
            st["pending"] = {"ask": "n_losses", "side": side, "n": p["ks"], "avail": sq_classes}
            return st
        picks = [{"cls": sq_classes[0]["cls"], "n": p["ks"]}] if p["ks"] and sq_classes else []
        _lose(port, st, side, picks)
    return _after_losses(port, st)


def _lose(port, st: dict, side: str, sq_picks: list) -> None:
    """The squadrons chosen and the corsairs due go to the Turn Track (16.2 step 10)."""
    f = st["fight"]
    powers, pl = (f["att_powers"], st["mover"]) if side == "att" else (f["def_powers"], f["def_player"])
    gv = port.gv()
    p = f["plan"][side]
    cor = [x for x in picks_at(gv, st["to"], powers, pl, st["turn"]) if x.get("cls") and mv.cls_parts(x["cls"])[2] == "C"]
    picks = [x for x in sq_picks if x["n"] > 0]
    left = p["kc"]
    for c in cor:
        k = min(left, c["n"])
        if k:
            picks.append({"cls": c["cls"], "n": k})
            left -= k
    if picks:
        gv = E.relocate(gv, st["to"], TURN_TRACK, picks)
    lost = E.describe(port.gv(), st["to"], picks) if picks else "nothing"
    gone = []
    if not any(q in powers for q in ships(gv, st["to"])):
        lead = naval_leaders(gv, st["to"], pl, powers, st["turn"])
        if lead:
            gv = E.relocate(gv, st["to"], TURN_TRACK, [{"item": {"kind": "leader", "id": m["id"]}} for m in lead])
            gone = [(_d()["leaders"].get(m["id"]) or {}).get("name", m["id"]) for m in lead]
    f["queue"] = f["queue"][1:]
    port.save_gv(dict(gv, tm_engagement=st))
    port.log("tm_naval_losses", {"id": st["id"], "player": pl, "lost": lost, "leaders": gone})


def _after_losses(port, st: dict) -> dict:
    st["step"], st["waiting"], st["pending"] = "n_retreat_open", [], None
    return st


def retreat_destinations(gv, turn, loc: str, powers, player: str, in_port: bool) -> List[str]:
    bd = E.board(gv, turn)
    out = []
    for x in adjacent(gv, turn, loc, powers):
        if C.kind(x) == "space":
            if not in_port and _open_to(gv, turn, bd, x, player, powers):
                out.append(x)
        elif not any(_hostile(gv, q, powers) for q in ships(gv, x)):
            out.append(x)
    return out


def _retreat_open(port, st: dict) -> dict:
    gv = port.gv()
    f = st["fight"]
    loc = st["to"]
    in_port = C.kind(loc) == "space"
    side = "att" if in_port or f["winner"] == "def" else "def"
    powers, pl = (f["att_powers"], st["mover"]) if side == "att" else (f["def_powers"], f["def_player"])
    gone = not any(q in powers for q in ships(gv, loc))
    if side == "att":
        st["mover_out"] = "wiped" if gone else True
    if gone:
        return _next_fight(port, dict(st, step="n_fights"))
    dests = retreat_destinations(gv, st["turn"], loc, powers, pl, in_port)
    f["retreat"] = {"side": side, "player": pl, "powers": powers}
    if len(dests) == 1 or not dests or pl not in port.players():
        # one place, none, or a minor or independent side no player answers for: at once
        return _do_retreat(port, st, dests[0] if dests else None)
    st["step"], st["waiting"], st["pending"] = "n_retreat", [pl], {"ask": "n_retreat", "destinations": dests}
    return st


def _do_retreat(port, st: dict, dest: Optional[str]) -> dict:
    gv = port.gv()
    f = st["fight"]
    rt = f["retreat"]
    loc = st["to"]
    picks = picks_at(gv, loc, rt["powers"], rt["player"], st["turn"])
    lost = {q: e["S"] + e["C"] for q, e in ships(gv, loc).items() if q in rt["powers"]}
    gv = E.relocate(gv, loc, dest or TURN_TRACK, picks)
    if dest and f["winner"] != rt["side"] and gv.get("tm_impulse"):
        from . import impulses as IMP                 # 16.1: no other Naval Move for them in this impulse
        gv["tm_impulse"] = IMP.mark_lost_at_sea(gv["tm_impulse"], st["turn"], dest, lost)
    st["step"], st["waiting"], st["pending"] = "n_fights", [], None
    port.save_gv(dict(gv, tm_engagement=st))
    port.log("tm_naval_retreat", {"id": st["id"], "player": rt["player"], "what": E.describe(gv, dest or TURN_TRACK, picks),
                                  "to": mv.place_name(dest) if dest else None, "eliminated": not dest})
    return st


# ── the windows and the answers ──────────────────────────────────────────────

def window_closed(port, st: dict) -> dict:
    """A card window closed with nobody playing (all passed, or nobody asked)."""
    step = st["step"]
    st["waiting"], st["pending"] = [], None
    if step == "n_rains" and st.get("kind") == "nao_voyage":
        st["step"], st["sail"] = "done", "go"         # the voyage itself: deck_engine.tm_sequence_over
    elif step == "n_rains":
        st["step"] = "n_enter"
    elif step == "n_fog_i":
        _intercept_in(port, st)
    elif step == "n_fog_a":
        port.log("tm_naval_avoid_end", {"id": st["id"], "player": st["avoid"]["player"], "success": False})
        st["ai"] += 1
        st["step"] = "n_avoid"
    elif step == "n_board":
        st["step"] = "n_fights"
    elif step == "n_adm_before":
        st["step"] = "n_roll"
    elif step == "n_after":
        st["step"] = "n_result"
    elif step == "n_cancel":
        st["step"] = st["fight"].pop("cancel_back", "n_cdef")
    elif step == "n_catt":
        st["step"] = "n_cdef"
    elif step == "n_cdef":
        st["step"] = "n_adm_before_open"
    return st


def _intercept_in(port, st: dict) -> None:
    """A successful interception that stands: the interceptors enter the Sea Zone."""
    w = st.pop("iwait")
    st["ci"] += 1
    st["step"] = "n_intercept"
    E._leave_plague(port, st, dict(w, fleet=w.get("fleet"), powers=st["cands"][st["ci"] - 1].get("powers") or []), "n_intercept")
    port.save_gv(dict(port.gv(), tm_engagement=st))


def answer(port, st: dict, player: str, action: str, data: dict) -> dict:
    gv = port.gv()
    step, ctx = st["step"], st.get("pending") or {}
    if step in WINDOW_STEPS:
        if action == "pass":
            st["waiting"] = [p for p in st["waiting"] if p != player]
            if not st["waiting"]:
                st = window_closed(port, st)
            return st
        if action != "card":
            raise E.Refused("Answer pass, or play the card")
        nid = WINDOW_CARD[step]
        if (data.get("nid") or nid) != nid:
            raise E.Refused(f"Only {CARD_NAME[nid]} fits here")
        if not port.holds(player, nid):
            raise E.Refused(f"{CARD_NAME[nid]} is not in your hand")
        if step == "n_after" and data.get("side") not in ("att", "def"):       # before the card is spent
            raise E.Refused("Say which side Admiralty helps")
        if step == "n_board":
            _boardable(gv, st, player, data)
        name = port.play_out(player, nid)
        return _card(port, st, player, nid, name, data)
    if step == "n_intercept":
        if action == "first":
            c = next((c for c in _may_go_first(gv, st) if c["space"] == data.get("space")), None)
            if c is None:
                raise E.Refused("Not a stack of yours still to try (16.1)")
            i = st["ci"]
            st["cands"] = st["cands"][:i] + [c] + [x for x in st["cands"][i:] if x is not c]
            st["waiting"], st["pending"] = [], None
            return st
        if action == "decline":
            port.log("tm_naval_intercept", {"id": st["id"], "player": player, "space": mv.place_name(ctx["space"]), "tried": False})
            st["ci"] += 1
            st["waiting"], st["pending"] = [], None
            return st
        if action != "intercept":
            raise E.Refused("Intercept or decline")
        picks = data.get("picks") or ctx["avail"]
        if not E._within(ctx["avail"], picks) or not any(p.get("cls") for p in picks):
            raise E.Refused("Choose ships that are there")
        lead = [{"id": p["item"]["id"]} for p in picks if p.get("item")]
        alone = left_alone(gv, st["turn"], ctx["space"], by_power(picks), [x["id"] for x in lead])
        if alone:
            raise E.Refused(alone_text(alone[0]))
        dice = port.roll(2, f"TM 16.1 naval interception into {mv.place_name(st['to'])}")
        br = _br(lead)
        ok = sum(dice) + br >= 9
        port.log("tm_naval_intercept", {"id": st["id"], "player": player, "space": mv.place_name(ctx["space"]),
                                        "what": E.describe(gv, ctx["space"], picks), "tried": True, "dice": dice, "br": br,
                                        "total": sum(dice) + br, "success": ok})
        if not ok:
            st["ci"] += 1
            st["waiting"], st["pending"] = [], None
            return st
        st["iwait"] = {"player": player, "space": ctx["space"], "picks": picks, "fleet": st["cands"][st["ci"]].get("fleet")}
        st["step"], st["waiting"], st["pending"] = "n_fog_i", list(port.players()), {"cards": ["TM-057"]}
        return st
    if step == "n_avoid":
        if action == "decline":
            port.log("tm_naval_avoid", {"id": st["id"], "player": player, "tried": False})
            st["ai"] += 1
            st["waiting"], st["pending"] = [], None
            return st
        if action != "avoid":
            raise E.Refused("Avoid battle or decline")
        dest = data.get("to")
        if dest not in (ctx.get("destinations") or []):
            raise E.Refused("Not a place to avoid battle to (16.1)")
        powers = ctx.get("powers") or player_powers_at(gv, st["to"], player)
        lead = naval_leaders(gv, st["to"], player, powers, st["turn"])
        dice = port.roll(2, f"TM 16.1 naval avoid battle from {mv.place_name(st['to'])}")
        br = _br(lead)
        ok = sum(dice) + br >= 9
        port.log("tm_naval_avoid", {"id": st["id"], "player": player, "to": mv.place_name(dest), "tried": True,
                                    "dice": dice, "br": br, "total": sum(dice) + br, "success": ok})
        st["avoid"] = {"player": player, "to": dest, "powers": powers}
        if ok:
            _avoid_out(port, st)
            return st
        st["step"], st["waiting"], st["pending"] = "n_fog_a", list(port.players()), {"cards": ["TM-057"]}
        return st
    if step == "n_gather":
        if action != "resolve":
            raise E.Refused("Move the other ships of this Naval Move, or have it resolved")
        _resolve(port, st)
        return st
    if step == "n_place":
        got = next((x for x in ctx.get("options") or [] if x["to"] == data.get("to")), None)
        if action != "place" or not got:
            raise E.Refused("Choose where to fight first")
        _put(st, got["k"])
        st["step"], st["waiting"], st["pending"] = "n_fights", [], None
        return st
    if step == "n_order":
        if action != "order" or data.get("power") not in (ctx.get("options") or []):
            raise E.Refused("Choose which enemy to fight first")
        return _begin_fight(port, st, data["power"])
    if step in ("n_catt", "n_cdef"):
        side = "att" if step == "n_catt" else "def"
        if action == "done":
            st["step"] = "n_cdef" if step == "n_catt" else "n_adm_before_open"
            st["waiting"], st["pending"] = [], None
            return st
        nid = data.get("nid")
        if action != "card" or nid != "TM-042":
            raise E.Refused("Only Arquebusiers is a Combat card for a naval combat")
        if not port.holds(player, nid):
            raise E.Refused("Arquebusiers is not in your hand")
        name = port.play_out(player, nid)
        st["fight"]["cards"][side].append(nid)
        port.log("tm_naval_card", {"id": st["id"], "player": player, "card": name,
                                   "effect": f"{arquebusiers(gv, st['to'], st['fight'][side + '_powers'])} more dice"})
        st["fight"]["cancel_of"] = {"side": side, "nid": nid}
        st["fight"]["cancel_back"] = "n_cdef" if step == "n_catt" else "n_adm_before_open"
        if not getattr(port, "in_action_phase", lambda: True)():       # Witchcraft: "during the Action Phase"
            st["step"], st["waiting"], st["pending"] = "n_cancel", [], None
            return window_closed(port, st)
        st["step"], st["waiting"], st["pending"] = "n_cancel", [p for p in port.players() if p != player], {"cards": ["TM-062"]}
        return st
    if step == "n_losses":
        picks = data.get("picks") or []
        n = sum(int(p.get("n") or 0) for p in picks if p.get("cls"))
        if n != ctx["n"] or not E._within(ctx["avail"], picks):
            raise E.Refused(f"Choose {ctx['n']} squadron{'s' if ctx['n'] != 1 else ''} among yours there")
        _lose(port, st, ctx["side"], picks)
        st["waiting"], st["pending"] = [], None
        st = copy.deepcopy(port.gv()["tm_engagement"])
        return _apply_next_loss(port, st)
    if step == "n_retreat":
        dest = data.get("to")
        if dest not in (ctx.get("destinations") or []):
            raise E.Refused("Not a place to retreat to (16.2)")
        return _do_retreat(port, st, dest)
    raise E.Refused("Nothing to answer here")


def _avoid_out(port, st: dict) -> None:
    a = st["avoid"]
    gv = port.gv()
    powers = a.get("powers") or player_powers_at(gv, st["to"], a["player"])
    picks = picks_at(gv, st["to"], powers, a["player"], st["turn"])
    gv = E.relocate(gv, st["to"], a["to"], picks)
    st["ai"] += 1
    st["step"], st["waiting"], st["pending"] = "n_avoid", [], None
    port.save_gv(dict(gv, tm_engagement=st))


def _card(port, st: dict, player: str, nid: str, name: str, data: dict) -> dict:
    step = st["step"]
    if step == "n_rains" and st.get("kind") == "nao_voyage":
        port.log("tm_naval_card", {"id": st["id"], "player": player, "card": name, "effect": "2 CP lost; no naval move this impulse"})
        st["sail"] = "rains"                          # its CP and the 2 lost: deck_engine.tm_sequence_over
        return _end(port, st, "Torrential Rains: the naval move is prohibited (the ships stay)")
    if step == "n_rains":
        port.log("tm_naval_card", {"id": st["id"], "player": player, "card": name,
                                   "effect": "2 CP lost; no naval move this impulse"})
        E.rained(port, st)
        return _end(port, st, "Torrential Rains: the naval move is prohibited (the ships stay)")
    if step == "n_fog_i":
        w = st.pop("iwait")
        st["fogged"] = True
        gv = port.gv()
        if gv.get("tm_impulse"):                      # "into that zone this impulse": the next moves too
            from . import impulses as IMP
            port.save_gv(dict(gv, tm_impulse=IMP.fog(gv["tm_impulse"], st["turn"], st["to"])))
        st["ci"] += 1
        port.log("tm_naval_card", {"id": st["id"], "player": player, "card": name,
                                   "effect": f"the interception from {mv.place_name(w['space'])} fails; no more interceptions into that zone"})
        st["step"], st["waiting"], st["pending"] = "n_intercept", [], None
        return st
    if step == "n_fog_a":
        port.log("tm_naval_card", {"id": st["id"], "player": player, "card": name, "effect": "the avoid battle succeeds"})
        _avoid_out(port, st)
        return copy.deepcopy(port.gv()["tm_engagement"])
    if step == "n_board":
        return _board(port, st, player, data)
    f = st["fight"]
    if step == "n_adm_before":
        side = "att" if "nasrid" in f["att_powers"] else "def"
        from . import kemal as KR
        gv = port.gv()
        # "he may be immediately loaned": the player of the card says (an answer that does not: he is)
        kemal = data.get("kemal") is not False and KR.lend_admiralty(gv, port.turn(), st["to"])
        if kemal:
            port.save_gv(gv)
        f["extra"][side] += 4
        f["admiralty"] = True
        port.log("tm_naval_card", {"id": st["id"], "player": player, "card": name,
                                   "effect": "for the Nasrid: 4 more dice" + (", and Kemal Reis joins the combat (his Battle Rating, "
                                                                              "if he is the best leader there); he is lent to the "
                                                                              "Nasrid for the rest of the turn" if kemal else "")})
        st["step"], st["waiting"], st["pending"] = "n_roll", [], None
        return st
    if step == "n_after":
        side = data["side"]
        dice = port.roll(5, "TM Admiralty: 5 more dice")
        add = sum(1 for x in dice if x >= 5)
        f["roll"][side]["hits"] += add
        f["roll"][side]["more"] = int(f["roll"][side].get("more") or 0) + 5
        port.log("tm_naval_card", {"id": st["id"], "player": player, "card": name,
                                   "effect": f"5 dice for the {'attacker' if side == 'att' else 'defender'}: {' '.join(map(str, dice))} → +{add}"})
        st["waiting"] = [p for p in st["waiting"] if p != player]
        st["step"], st["waiting"], st["pending"] = "n_result", [], None
        return st
    if step == "n_cancel":
        c = f.pop("cancel_of", {})
        if c.get("nid") in f["cards"].get(c.get("side"), []):
            f["cards"][c["side"]].remove(c["nid"])
        port.log("tm_naval_card", {"id": st["id"], "player": player, "card": name, "effect": f"cancels {CARD_NAME.get(c.get('nid'), '')}"})
        st["step"], st["waiting"], st["pending"] = f.pop("cancel_back", "n_cdef"), [], None
        return st
    return st


# ── 9.4: the naval battle when a war begins ──────────────────────────────────
# "If naval units of the two powers now at war occupy the same Sea Zone, fight an immediate naval
# battle between the two powers with the power earlier in Impulse order as the attacker." A new war
# is noted in game_variables.tm_sea_wars ([[a, b, *the zones whose battle the moderator closed]],
# only when such a zone exists); each battle opens
# as a naval sequence at its combats as soon as nothing else is being resolved (castle/derived.py).
SEA_WARS = "tm_sea_wars"
OWN_WARS = ("papacy", "beltranejos", "catalonia")     # of another power's fleet, not of its wars (21.7, 9.4)


def _in_war(gv, turn, zone: str, x: str) -> List[str]:
    """The powers with ships in a zone that are in the wars of x: its fleet's, but for those with wars of their own."""
    return [q for q in fleet_at(gv, turn, zone, [x]) if q == x or x not in OWN_WARS and q not in OWN_WARS]


def _sides(gv, turn, zone: str, a: str, b: str) -> Optional[tuple]:
    here = [(x, _in_war(gv, turn, zone, x)) for x in (a, b)]
    return tuple(here) if all(q for _x, q in here) else None


def _shared(gv, turn, a: str, b: str) -> List[str]:
    return sorted(z for z in C._seas() if C.kind(z) == "sea" and _sides(gv, turn, z, a, b))


def war_broke_out(gv: dict, a: str, b: str) -> None:
    """In place: a new war between two powers, their sea battles still to fight."""
    if [a, b] not in [x[:2] for x in gv.get(SEA_WARS) or []] and _shared(gv, 1, a, b):      # Turn 1's fleets, the widest: checked again
        gv[SEA_WARS] = list(gv.get(SEA_WARS) or []) + [[a, b]]


def outbreak_waits(gv: dict, turn: int) -> bool:
    """One of those battles is still to open (at the next write, outbreak_due)."""
    return E.enabled(gv) and any(naval_war(gv, a, b) and any(z not in over for z in _shared(gv, turn, a, b))
                                 for a, b, *over in gv.get(SEA_WARS) or [])


def outbreak_due(port) -> Optional[dict]:
    """The next of those battles, if one is due and nothing else is under way."""
    from .events import pending
    gv = port.gv()
    todo = list(gv.get(SEA_WARS) or [])
    if not todo or E.state(gv) or pending(gv):
        return None
    turn = port.turn()
    while todo:
        a, b, *over = todo[0]
        zones = [z for z in _shared(gv, turn, a, b) if z not in over] if E.enabled(gv) and naval_war(gv, a, b) else []
        if zones:
            break
        todo.pop(0)
    gv = {k: v for k, v in gv.items() if k != SEA_WARS} | ({SEA_WARS: todo} if todo else {})
    if not todo:
        port.save_gv(gv)
        return None
    order = {p: i for i, p in enumerate(E.IMPULSE)}
    att, dfn = sorted((a, b), key=lambda q: order.get(E.power_player(gv, q), 9))
    zone = zones[0]
    st = {"id": int(((gv.get("tm_engagement") or {}).get("id") or 0)) + 1, "kind": "naval", "turn": turn, "outbreak": True,
          "mover": E.power_player(gv, att) or att, "powers": _in_war(gv, turn, zone, att), "only": [fleet(gv, turn, dfn)],
          "at_war": sorted(_in_war(gv, turn, zone, att) + _in_war(gv, turn, zone, dfn)),
          "from": zone, "to": zone, "picks": [], "vertical": False, "step": "n_fights", "waiting": [], "pending": None,
          "cands": [], "ci": 0, "iwin": None, "fogged": False, "avoiders": [], "ai": 0, "fought": [], "fight": None, "notes": []}
    # opened, never again: whatever comes of it, nothing waits for it once it is over
    todo[0] = todo[0] + [zone]
    port.save_gv(dict(gv, **{SEA_WARS: todo}, tm_engagement=st))
    port.log("tm_naval_outbreak", {"id": st["id"], "place": mv.place_name(zone), "attacker": mv.power_name(att),
                                   "defender": mv.power_name(dfn)})
    return E._advance(port)


def outbreaks(port) -> bool:
    """All of those battles, one after another, up to the first that asks something. Whether any was opened."""
    n = 0
    while n < 50 and outbreak_due(port):
        n += 1
    return n > 0


def outbreak_closed(gv: dict, st: dict) -> dict:
    """The moderator closed this battle: it does not open again."""
    todo = [list(x) for x in gv.get(SEA_WARS) or []]
    return dict(gv, **{SEA_WARS: [todo[0] + [st["to"]]] + todo[1:]}) if st.get("outbreak") and todo else gv


PORT_RETREATS = "tm_port_retreats"


def _port_dests(gv: dict, turn: int, sid: str, q: str) -> List[str]:
    return sorted(z for z in adjacent(gv, turn, sid, [q]) if C.kind(z) != "space"
                  and not any(_hostile(gv, x, [q]) for x in ships(gv, z)))


def port_changed_hands(gv: dict, turn: int, sid: str, new_power: str) -> Tuple[dict, List[dict]]:
    """12.2: a port taken with the Control Unfortified Space action: the naval units there
    not friendly to its new controller retreat at once to a Sea Zone next to it free of
    their enemies' ships (16.2 step 9), or are eliminated when there is none. With one
    such Sea Zone they go there; with several their owner chooses (the moderator's ruling
    of 17 Dec 2026), and they wait in tm_port_retreats. (gv, the retreats)."""
    out = []
    pend = [p for p in (gv.get(PORT_RETREATS) or []) if p.get("space") != sid]
    for q in sorted(ships(gv, sid)):
        if q == new_power or E.friendly(gv, q, new_power) or E.power_player(gv, q) == E.power_player(gv, new_power):
            continue
        pl = E.power_player(gv, q) or q
        dests = _port_dests(gv, turn, sid, q)
        picks = picks_at(gv, sid, [q], pl)
        what = E.describe(gv, sid, picks)
        if len(dests) > 1:
            pend.append({"space": sid, "power": q, "player": pl, "destinations": dests})
            out.append({"power": q, "player": pl, "what": what, "to": None, "eliminated": False,
                        "port": mv.place_name(sid), "choose": [mv.place_name(z) for z in dests]})
            continue
        dest = dests[0] if dests else None
        gv = E.relocate(gv, sid, dest or TURN_TRACK, picks)
        out.append({"power": q, "player": pl, "what": what, "to": mv.place_name(dest) if dest else None,
                    "eliminated": not dest, "port": mv.place_name(sid)})
    gv = dict(gv, **{PORT_RETREATS: pend}) if pend or gv.get(PORT_RETREATS) else gv
    return gv, out


def port_retreat(gv: dict, turn: int, sid: str, power: str, player: str, dest: str) -> Tuple[dict, dict]:
    """12.2: the owner of the naval units in a port taken from him chooses their Sea Zone.
    A Sea Zone that has since filled with enemy ships is no longer open; with none left
    open they are eliminated (16.2 step 9)."""
    pend = [p for p in (gv.get(PORT_RETREATS) or []) if p.get("space") == sid and (not power or p.get("power") == power)]
    if not pend:
        raise E.Refused("No naval units wait to leave that port")
    p = pend[0]
    if p["player"] != player:
        raise E.Refused("Not your naval units")
    dests = [z for z in p["destinations"] if z in _port_dests(gv, turn, sid, p["power"])]
    if dests and dest not in dests:
        raise E.Refused("Not a Sea Zone next to the port free of enemy naval units (12.2, 16.2 step 9)")
    to = dest if dests else None
    picks = picks_at(gv, sid, [p["power"]], player)
    what = E.describe(gv, sid, picks)
    gv = E.relocate(gv, sid, to or TURN_TRACK, picks)
    gv = dict(gv, **{PORT_RETREATS: [x for x in (gv.get(PORT_RETREATS) or []) if x is not p and x != p]})
    return gv, {"power": p["power"], "player": player, "what": what, "port": mv.place_name(sid),
                "to": mv.place_name(to) if to else None, "eliminated": not to}

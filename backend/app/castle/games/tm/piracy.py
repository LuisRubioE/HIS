"""TM: piracy on the main map, on the server (Phase 2, PR 6b;
docs/CASTLE_FASE2_DISENO.md section 14). The printed rulebook, 16.4.

The Initiate Piracy action (2 CP): the naval units of one power of a player (its
navy, impulses.fleet_of: the Muslim's and France's name which; Spain's is one) in a
Sea Zone target a major power that controls a port on it: Spain (Castile and Aragon, one
foreign policy and one control marker), Portugal, the Beltranejos, France,
Catalonia, the Nasrids or North Africa (the owner's ruling, 24 November 2026).
The target's cards and its choice of awards are its player's.

  1. Declare: refused without naval units of the player in the zone or a port
     of the target on it, not at war with the target (allowed to the Muslim's
     corsairs and to France with Casanove and squadrons), a second piracy of the
     player in that zone this turn, a third player in the zone, a fourth piracy
     of the player this turn. Only WARNED (G3): Seville without Jerez (16.8). A
     piracy marker of the player is placed in the zone, unless it is by Barbary
     Pirates of Tlemcen or Algiers Regency: no marker, each zone once during the
     event, and only Algiers Regency goes where a Muslim marker already is.
     Torrential Rains (the other players) prohibits it.
  2. The target's dice: 2 for each of its naval units in the zone (only in the
     two peacetime cases, when they share it); 1 for each squadron of the
     target, or of a power at war with the pirate, in a port (without Plague)
     or a Sea Zone next to the zone; 1 for each fortress (not a key) on the
     zone held by them, not in unrest nor under siege; 1 against the Muslim
     for a Spanish Military Order in a port on the zone.
  3. Each 5-6 hits the pirates: the Muslim's corsairs first, one a hit; then a
     squadron for every two hits; one hit left: one more squadron. To the
     Turn Track.
  4. If ships of the pirate remain (a corsair, against a power not at war),
     1 die (one ship, or one port of the target on the zone) or 2, plus the
     Piracy Rating of the naval leaders there.
  5. Each 5-6 is an award the TARGET chooses: one of its naval units in or next
     to the zone (to the Turn Track); a card of its hand, drawn at random by
     the pirate (never a resource, 6.3); 1 VP for the pirate (the corsair
     track if by corsairs, at most 12; else a Piracy VP marker, at most 6); a
     Spanish Military Order removed (Spain targeted, one next to the zone).
     Only awards of some benefit, divided as equally as possible: none a
     second time until every one possible has been given once.
"""
import copy
from typing import Dict, List, Optional

from ... import deck_engine as de
from . import diplomacy as DIP
from . import engagement as E
from . import movecheck as C
from . import moves as mv
from . import naval as N

MARKER = {"muslim": "pirate_m", "portugal": "pirate_p", "spain": "pirate_s", "france": "pirate_f"}
VP_MARKER = {"muslim": "vp_piracy_m", "portugal": "vp_piracy_p", "spain": "vp_piracy_s", "france": "vp_piracy_f"}
CASANOVE = "casanove"
MO = "castile.order.1"
DJERBA = "tunis.ns"            # 21.8: its class keeps its own counter as the 4th part
AWARDS = ("ship", "card", "vp", "order")
# the major powers piracy may target, each with the powers it stands for
TARGETS = {"spain": ("castile", "aragon", "spain"), "portugal": ("portugal",), "beltranejos": ("beltranejos",),
           "france": ("france",), "catalonia": ("catalonia",), "nasrid": ("nasrid",), "north_africa": ("north_africa",)}


def target_powers(target: str) -> List[str]:
    return list(TARGETS.get(target) or ())


def _of(gv, powers) -> List[str]:
    """These powers and the active minors allied to them: their ships and spaces count as
    theirs (21.3), and the Papacy's squadron as its ally's (21.7)."""
    from . import borgia as BG                             # under Borgia the Papacy is nobody's ally (21.7)
    ally = lambda q: (None if BG.active(gv) else DIP.MAIN_POWER.get(E.power_player(gv, q))) if q == "papacy" else E.major_of(gv, q)
    return list(powers) + [q for q in ("papacy", "ottoman", *DIP.MINORS)      # the Ottomans: 20.2
                           if q not in powers and ally(q) in powers]


def target_player(target: str) -> Optional[str]:
    return E.player_of((TARGETS.get(target) or (None,))[0])
AWARD_NAME = {"ship": "a naval unit eliminated", "card": "a card drawn from the hand", "vp": "1 VP for piracy",
              "order": "a Military Order removed"}
CORSAIR_CAP, MARKER_CAP = 12, 6
BY_HAND = "hand"                        # start's event when the moderator does it by hand: no marker, no limit
WINTER_ZONES = "tm_algiers_zones"       # {"turn", "zones"}: pirated in the Winter's Algiers Regency step (18.1)


def _d():
    return de._tm_board_def()


def player_powers(player: str) -> List[str]:
    return [q for q, x in _d()["powers"].items() if E.player_of(q) == player] + (
        ["castile", "aragon", "spain"] if player == "spain" else [])


def pirate_powers(player: str, power: Optional[str], turn: int) -> List[str]:
    """16.4: the powers of the player that pirate together, the "active power" and its ships: one
    navy (16.1). power None: a piracy begun before CASTLE asked which, the player's powers together."""
    from . import impulses as IMP
    own = player_powers(player)
    if power is None:
        return own
    first = (IMP.NAVIES.get(player) or (player,))[0]
    return [q for q in own if (IMP.fleet_of(player, [q], turn) or first) == power]


def _navy(gv, player: str, power: Optional[str], turn: int) -> List[str]:
    """pirate_powers with the active minors allied to them, whose ships are theirs (21.3), and, after
    the Nasrid surrender, the Muslim's two as one (22.1; naval.fleet)."""
    if power is None:
        return _of(gv, pirate_powers(player, None, turn))
    if power == "papacy":                                  # its own under Borgia
        return ["papacy"]
    return [q for q in _of(gv, player_powers(player)) if _navy_of(gv, turn, player, q) == power] \
        or _of(gv, pirate_powers(player, power, turn))


def _navy_of(gv, turn: int, player: str, q: str) -> str:
    from . import impulses as IMP
    return N.navy(gv, turn, player, [q]) or (IMP.NAVIES.get(player) or (player,))[0]


def pirates_in(gv, turn, zone: str, player: str) -> Dict[str, Dict[str, dict]]:
    """{navy of the player: its ships in the zone}, who may pirate there."""
    out: Dict[str, Dict[str, dict]] = {}
    for q, e in N.ships(gv, zone).items():
        if E.power_player(gv, q) == player:           # an allied minor's with its ally's (21.3)
            out.setdefault(_navy_of(gv, turn, player, q), {})[q] = e
    return out


def pirate_choice(gv, turn, zone: str, player: str, target: str) -> Optional[str]:
    """The navy that pirates when nobody says which: one that may, the one with more ships first."""
    from . import impulses as IMP
    order = list(IMP.NAVIES.get(player) or ())
    navies = pirates_in(gv, turn, zone, player)
    rank = lambda p: (not _may_target(gv, turn, zone, player, p, navies[p], target),
                      -sum(e["S"] + e["C"] for e in navies[p].values()), order.index(p) if p in order else 9)
    return min(navies, key=rank) if navies else None


def _active(gv, turn, zone: str, player: str, power: Optional[str]) -> List[str]:
    """16.4: "the active power", one, whose wars bring defenders: the power that pirates, not the others
    whose ships would sail with it: the Papacy, whose wars are its own (21.7), the Moriscos or the
    Beltranejos; but those with the ships when none in the zone is the power's own or its minor's."""
    from . import impulses as IMP
    if power is None:
        return _navy(gv, player, None, turn)
    own = [q for q in pirate_powers(player, power, turn) if q in IMP.NAVIES.get(player, ())]
    mine = [q for q in N.ships(gv, zone) if q in _navy(gv, player, power, turn)]
    return own if not mine or any(E.major_of(gv, q) in own for q in mine) else mine


def _at_war(gv, q: Optional[str], powers) -> bool:
    """q at war with one of these. Not the independent ships, which defend only their own port (21.8)."""
    return q not in N.INDEPENDENT_NAVY and any(N.naval_war(gv, q, p) for p in powers)


def _may_target(gv, turn, zone, player, power, mine, target) -> bool:
    """16.4: at war with the target, or with corsairs, or France's squadrons with Casanove."""
    if any(_at_war(gv, t, list(mine) or _navy(gv, player, power, turn)) for t in target_powers(target)):
        return True
    if any(e["C"] for e in mine.values()):           # the Muslim's, or whoever's the Djerba corsair is (21.8)
        return True
    return (power or player) == "france" and any(e["S"] for e in mine.values()) and any(
        m.get("kind") == "leader" and m.get("id") == CASANOVE and m.get("space") == zone for m in E._ms(gv))


def target_ports(gv, turn, zone: str, target: str, pirate_powers) -> List[str]:
    """The ports on the zone held by the target power."""
    bd = E.board(gv, turn)
    tp = _of(gv, target_powers(target))
    out = []
    for sid, x in _d()["spaces"].items():
        if zone in (x.get("ports") or []) and bd.in_play(sid) and bd.controller(sid) in tp:      # 2.4
            out.append(sid)
    return sorted(out)


def connected_ports(gv, turn, zone: str, target: str, pirate_powers) -> List[str]:
    """Those the piracy dice count (16.4): Seville is a port of its zone for who also controls Jerez (2.4), or
    whom Jerez lets through (16.8), be it the target or the pirate."""
    tp = _of(gv, target_powers(target))
    return [s for s in target_ports(gv, turn, zone, target, pirate_powers)
            if C.river_open(gv, turn, s, tp) or C.river_open(gv, turn, s, pirate_powers)]


def _markers(gv, zone: Optional[str] = None) -> list:
    return [m for m in E._ms(gv) if m.get("kind") == "piece" and str(m.get("type") or "").startswith("pirate_")
            and (zone is None or m.get("space") == zone)]


def event_zones(gv, turn, player: str) -> List[str]:
    """The zones already pirated by the event under way: its impulse's, or the Winter's Algiers step's (18.1)."""
    from . import impulses as IMP
    w = gv.get(WINTER_ZONES) if isinstance(gv.get(WINTER_ZONES), dict) else {}
    return list(IMP.grants_of(gv.get("tm_impulse"), turn, player).get("piracy_zones") or []) \
        + (list(w.get("zones") or []) if w.get("turn") == turn else [])


def note_event_zone(gv, turn, player: str, zone: str) -> dict:
    from . import impulses as IMP
    if IMP.grants_of(gv.get("tm_impulse"), turn, player).get("piracy_no_markers"):
        return dict(gv, tm_impulse=IMP.piracy_zone(gv.get("tm_impulse"), turn, player, zone))
    if gv.get("tm_winter_started_turn") != turn:
        return gv
    return dict(gv, **{WINTER_ZONES: {"turn": turn, "zones": event_zones(gv, turn, player) + [zone]}})


def nasrid_alone(gv, zone: str, player: str) -> bool:
    """The Nasrid corsair without a North African ship in the zone: after the surrender, an
    action of the Moriscos (20.1)."""
    mine = {q for q in N.ships(gv, zone) if E.power_player(gv, q) == player}
    return mine == {"nasrid"}


def limits(gv, turn, zone: str, player: str, event) -> List[dict]:
    """The limits of 16.4 step 1, the same in a Sea Zone and in an Ocean Zone. event: by Barbary Pirates of
    Tlemcen or Algiers Regency, no marker and a zone only once; BY_HAND (the moderator): none at all."""
    if event == BY_HAND:
        return []
    from . import impulses as IMP
    out = []
    if event:
        out.append({"code": "event_once", "ok": zone not in event_zones(gv, turn, player), "refuse": True,
                    "text": "a zone only once during the event (16.4)"})
    # only Algiers Regency goes "in zones where a Muslim piracy marker is already present"
    if not event or IMP.grants_of(gv.get("tm_impulse"), turn, player).get("piracy_limits"):
        here = _markers(gv, zone)
        out.append({"code": "once", "ok": not any(m.get("type") == MARKER.get(player) for m in here), "refuse": True,
                    "text": "once per turn in a Sea Zone (16.4)"})
        others = {m.get("type") for m in here} - {MARKER.get(player)}
        out.append({"code": "two", "ok": len(others) < 2, "refuse": True,
                    "text": "no more than two players' piracy in a Sea Zone per turn (16.4)"})
    if not event:
        mine_all = [m for m in _markers(gv) if m.get("type") == MARKER.get(player)]
        out.append({"code": "three", "ok": len(mine_all) < 3, "refuse": True,
                    "text": "no more than three piracy actions per turn (16.4)"})
    return out


def requirements(gv, turn, zone: str, player: str, target: str, event, power: Optional[str] = None) -> List[dict]:
    """power: the navy that pirates (pirates_in), as start settles it."""
    out = []
    mine = {q: e for q, e in N.ships(gv, zone).items() if q in _navy(gv, player, power, turn)}
    out.append({"code": "ships", "ok": bool(mine), "refuse": True, "text": "naval units of yours in the Sea Zone (16.4)"})
    powers = list(mine) or _navy(gv, player, power, turn)
    ports = target_ports(gv, turn, zone, target, powers)
    out.append({"code": "port", "ok": bool(ports) and target_player(target) not in (None, player), "refuse": True,
                "text": "a port on that Sea Zone held by the target, another player's power (16.4)"})
    out.append({"code": "war", "ok": _may_target(gv, turn, zone, player, power, mine, target), "refuse": True,
                "text": "at war with the target, unless with corsairs, or France with Casanove (16.4)"})
    if "seville" in ports and not C.river_open(gv, turn, "seville", powers):
        out.append({"code": "seville", "ok": len(ports) > 1, "refuse": True,
                    "text": "Seville only with Jerez yours, or if its controller lets you through (16.8): ask for passage (the “Table” tab, Ask for passage)"})
    return out + limits(gv, turn, zone, player, event)


# ── the dice ─────────────────────────────────────────────────────────────────

def _next_to(gv, turn, zone: str, powers) -> List[str]:
    return N.adjacent(gv, turn, zone, powers)


def defence_dice(gv, turn, zone: str, player: str, target: str, peacetime: bool, power: Optional[str] = None) -> Dict[str, int]:
    tp = _of(gv, target_powers(target))
    ap = _active(gv, turn, zone, player, power)
    bd = E.board(gv, turn)
    side = lambda q: q in tp or _at_war(gv, q, ap)       # "or another power at war with the active power"
    statuses = {(m.get("space"), m.get("type")) for m in E._ms(gv) if m.get("kind") == "status"}
    out = {"in_zone": 0, "ships": 0, "fortresses": 0, "order": 0}
    if peacetime:
        out["in_zone"] = 2 * sum(e["S"] + e["C"] for q, e in N.ships(gv, zone).items() if q in tp)
    for loc in _next_to(gv, turn, zone, tp):
        if C.kind(loc) == "space" and (loc, "plague") in statuses:
            continue
        out["ships"] += sum(e["S"] for q, e in N.ships(gv, loc).items() if side(q))
    sieges = E.sieges(gv)
    for sid, x in _d()["spaces"].items():
        if zone not in (x.get("ports") or []) or not bd.in_play(sid):      # 2.4
            continue
        fortress = x.get("type") == "fortified" or (sid, "fortress") in statuses
        if fortress and side(bd.controller(sid)) and (sid, "unrest") not in statuses and sid not in sieges:
            out["fortresses"] += 1
        if player == "muslim" and any(m.get("kind") == "unit" and m.get("space") == sid and m.get("ctype") == MO
                                      for m in E._ms(gv)):
            out["order"] = 1
    out["total"] = sum(out.values())
    return out


def _classes(gv, zone: str, powers, face: str) -> List[dict]:
    """The squadrons (S) or corsairs (C) of these powers in the zone, by class (a squadron on loan and the
    Djerba corsair keep their own counter: their class has a 4th part), the most first."""
    out = [p for p in N.picks_at(gv, zone, list(powers), "") if p.get("cls") and mv.cls_parts(p["cls"])[2] == face]
    return sorted(out, key=lambda p: (-p["n"], p["cls"]))


def pirate_losses(sq: int, cor: int, hits: int, muslim: bool) -> tuple:
    """16.4 step 3: (squadrons, corsairs) lost."""
    kc = min(cor, hits) if muslim else 0
    rest = hits - kc
    ks = min(sq, rest // 2)
    rest -= 2 * ks
    if rest == 1 and sq > ks:
        ks += 1
    return ks, kc


def award_caps(gv, turn, zone: str, player: str, target: str, hand: int, by_corsairs: bool) -> Dict[str, int]:
    """How many times each award can still be given (0: none of benefit)."""
    tp = _of(gv, target_powers(target))
    ships = 0
    for loc in [zone] + _next_to(gv, turn, zone, tp):
        ships += sum(e["S"] + e["C"] for q, e in N.ships(gv, loc).items() if q in tp)
    tv = gv.get("tm_vp") if isinstance(gv.get("tm_vp"), dict) else {}
    if by_corsairs:
        vp_room = max(0, CORSAIR_CAP - int(tv.get("corsairs") or 0))
    else:
        have = sum(1 for x in ((tv.get("store") or {}).get(player) or []) if isinstance(x, dict) and x.get("type") == VP_MARKER[player])
        vp_room = max(0, MARKER_CAP - have)
    orders = 0
    if target == "spain":
        for sid in N.adjacent(gv, turn, zone, tp):
            orders += sum(int(m.get("v") or 1) for m in E._ms(gv) if m.get("kind") == "unit" and m.get("space") == sid
                          and m.get("ctype") == MO)
    return {"ship": ships, "card": hand, "vp": vp_room, "order": orders}


def fair(choice: Dict[str, int], caps: Dict[str, int], hits: int) -> Optional[str]:
    """Why this division of the hits is not allowed (16.4 step 5), or None."""
    if sum(choice.values()) != min(hits, sum(caps.values())):
        return f"Give {min(hits, sum(caps.values()))} award{'s' if hits != 1 else ''}"
    for a, n in choice.items():
        if n < 0 or n > caps.get(a, 0):
            return f"{AWARD_NAME.get(a, a)}: at most {caps.get(a, 0)}"
    for a, n in choice.items():
        for b, cap in caps.items():
            if b != a and n > choice.get(b, 0) + 1 and choice.get(b, 0) < cap:
                return f"divide the hits as equally as possible: give {AWARD_NAME[b]} before {AWARD_NAME[a]} again"
    return None


# ── the sequence ─────────────────────────────────────────────────────────────

def start(port, zone: str, target: str, player: str, event=False, power: Optional[str] = None) -> dict:
    """event: True by an event without markers, BY_HAND by the moderator (limits). power: the navy that
    pirates (16.4: the active power), when the player has ships of two there; None: pirate_choice."""
    gv = port.gv()
    if E.state(gv):
        raise E.Refused(E.busy_text(E.state(gv)))
    if C.kind(zone) != "sea":
        raise E.Refused("Piracy is initiated in a Sea Zone of the main map (16.4)")
    if target not in TARGETS:
        raise E.Refused("Target Spain, Portugal, the Beltranejos, France, Catalonia, the Nasrids or North Africa (16.4)")
    turn = port.turn()
    navies = pirates_in(gv, turn, zone, player)
    if power and power not in navies:
        raise E.Refused(f"No naval units of {mv.power_name(power)} in that Sea Zone (16.4)")
    power = power or pirate_choice(gv, turn, zone, player, target)
    reqs = requirements(gv, turn, zone, player, target, event, power)
    hard = [r for r in reqs if not r["ok"] and r["refuse"]]
    if hard:
        raise E.Refused("; ".join(r["text"] for r in hard))
    warn = [r["text"] for r in reqs if not r["ok"]]
    st = {"id": int(((gv.get("tm_engagement") or {}).get("id") or 0)) + 1, "kind": "piracy", "turn": turn,
          "mover": player, "power": power, "target": target, "target_player": target_player(target), "from": zone, "to": zone, "event": bool(event), "warnings": warn,
          "step": "p_rains", "waiting": [p for p in port.players() if p != player], "pending": {"cards": ["TM-059"]}}
    if not event:
        gv = copy.deepcopy(gv)
        gv["tm_markers"] = E._ms(gv) + [{"kind": "piece", "type": MARKER[player], "space": zone}]
    elif event != BY_HAND:                            # 16.4: the event leaves no marker, but a zone only once
        gv = note_event_zone(gv, turn, player, zone)
    port.save_gv(dict(gv, tm_engagement=st))
    port.log("tm_piracy_start", {"id": st["id"], "player": player, "target": target, "target_name": mv.power_name(target),
                                 "zone": mv.place_name(zone),
                                 "warnings": warn, "event": bool(event),
                                 **({"power_name": mv.power_name(power)} if len(navies) > 1 else {})})
    return E._advance(port)


def advance(port, st: dict) -> dict:
    if st["step"] == "p_roll":
        return _roll(port, st)
    raise RuntimeError(f"piracy: unknown step {st['step']}")


def window_closed(port, st: dict) -> dict:
    st["waiting"], st["pending"] = [], None
    st["step"] = "p_roll"
    return st


def _end(port, st, result: str) -> dict:
    st["step"], st["waiting"], st["pending"] = "done", [], None
    port.log("tm_engage_end", {"id": st["id"], "result": result})
    return st


def _roll(port, st: dict) -> dict:
    gv = port.gv()
    turn, zone, player, target = st["turn"], st["to"], st["mover"], st["target"]
    pp = _navy(gv, player, st.get("power"), turn)
    tp = _of(gv, target_powers(target))
    tpl = st.get("target_player") or target_player(target)
    mine = {q: e for q, e in N.ships(gv, zone).items() if q in pp}
    war = any(N.naval_war(gv, q, t) for q in mine for t in target_powers(target))     # the Papacy's wars are not its ally's (21.7)
    peacetime = not war
    dd = defence_dice(gv, turn, zone, player, target, peacetime, st.get("power"))
    d = port.roll(dd["total"], "TM 16.4 piracy: the target's dice against the pirates")
    hits = sum(1 for x in d if x >= 5)
    sq = sum(e["S"] for e in mine.values())
    cor = sum(e["C"] for e in mine.values())
    ks, kc = pirate_losses(sq, cor, hits, cor > 0)
    avail = _classes(gv, zone, mine, "S")
    st["defence"] = {"dice": d, "hits": hits, "from": dd, "ks": ks, "kc": kc}
    if 0 < ks < sq and len(avail) > 1:                   # 16.4 step 3: "chosen by active player"
        st["step"], st["waiting"] = "p_losses", [player]
        st["pending"] = {"ask": "n_losses", "n": ks, "avail": avail}
        return st
    return _after_defence(port, st, None)


def _after_defence(port, st: dict, chosen: Optional[list]) -> dict:
    """16.4 steps 3 to 7: the pirates' losses (chosen: the squadrons, when their player had a choice),
    then the piracy dice."""
    gv = port.gv()
    turn, zone, player, target = st["turn"], st["to"], st["mover"], st["target"]
    pp = _navy(gv, player, st.get("power"), turn)
    tp = _of(gv, target_powers(target))
    tpl = st.get("target_player") or target_player(target)
    mine = {q: e for q, e in N.ships(gv, zone).items() if q in pp}
    peacetime = not any(N.naval_war(gv, q, t) for q in mine for t in target_powers(target))
    r = st.pop("defence")
    d, hits, dd, ks, kc = r["dice"], r["hits"], r["from"], r["ks"], r["kc"]
    picks = [{"cls": p["cls"], "n": int(p["n"])} for p in chosen or [] if int(p.get("n") or 0)]
    if picks:
        ks = 0
    for x in _classes(gv, zone, mine, "S"):
        k = min(ks, x["n"])
        if k:
            picks.append({"cls": x["cls"], "n": k})
            ks -= k
    for x in _classes(gv, zone, mine, "C"):
        k = min(kc, x["n"])
        if k:
            picks.append({"cls": x["cls"], "n": k})
            kc -= k
    if picks:
        gv = E.relocate(gv, zone, N.TURN_TRACK, picks)
    lead = [m for m in E._ms(gv) if m.get("kind") == "leader" and m.get("space") == zone
            and (_d()["leaders"].get(m.get("id")) or {}).get("naval") and E.power_player(gv, (_d()["leaders"].get(m.get("id")) or {}).get("power")) == player]
    left = {q: e for q, e in N.ships(gv, zone).items() if q in pp}
    gone = []
    if lead and not any(E.power_player(gv, q) == player for q in N.ships(gv, zone)):     # 5.1: no ship of his, nor of his minor (21.3)
        gv = E.relocate(gv, zone, N.TURN_TRACK, [{"item": {"kind": "leader", "id": m["id"]}} for m in lead])
        gone = [(_d()["leaders"].get(m["id"]) or {}).get("name", m["id"]) for m in lead]
        lead = []
    port.save_gv(dict(gv, tm_engagement=st))
    port.log("tm_piracy_defence", {"id": st["id"], "target": target, "target_name": mv.power_name(target), "dice": d, "hits": hits, "from": dd,
                                   "lost": E.describe(gv, zone, picks) if picks else None, "leaders": gone})
    # a stack with corsairs, squadrons or not, is piracy "by corsairs" (the owner's ruling, 24 November 2026)
    # but the Djerba corsair's VPs "count against the 6 piracy VPs" of Naos and squadrons (21.8)
    by_corsairs = player == "muslim" and any(x["cls"].split("|")[3:] != [DJERBA] for x in _classes(gv, zone, left, "C"))
    if not left or (peacetime and not any(e["C"] for e in left.values()) and not ((st.get("power") or player) == "france" and lead and any(e["S"] for e in left.values()))):
        return _end(port, st, "the pirates are gone" if not left else "no corsair left: no piracy against a power not at war")
    n_ships = sum(e["S"] + e["C"] for e in left.values())
    ports = connected_ports(gv, turn, zone, target, list(left))
    base = 1 if n_ships == 1 or len(ports) <= 1 else 2
    rating = sum(int((_d()["leaders"].get(m["id"]) or {}).get("piracy") or 0) for m in lead)
    p = port.roll(base + rating, "TM 16.4 piracy dice")
    phits = sum(1 for x in p if x >= 5)
    st["roll"] = {"dice": p, "hits": phits, "base": base, "rating": rating}
    st["by_corsairs"] = by_corsairs
    port.log("tm_piracy_roll", {"id": st["id"], "player": player, "dice": p, "hits": phits, "base": base, "rating": rating})
    if not phits:
        return _end(port, st, "no piracy hit")
    hand = port.hand_size(tpl) if hasattr(port, "hand_size") else 0
    caps = award_caps(gv, turn, zone, player, target, hand, by_corsairs)
    st["caps"] = caps
    n = min(phits, sum(caps.values()))
    if n == 0:
        return _end(port, st, "nothing left to award")
    valid = [a for a in AWARDS if caps[a] > 0]
    if len(valid) == 1 or tpl not in port.players():
        choice = _even(caps, n)
        return _award(port, st, choice, ships=None)
    st["step"], st["waiting"] = "p_awards", [tpl]
    st["pending"] = {"ask": "p_awards", "n": n, "caps": caps, "ships": _ship_avail(gv, turn, zone, target)}
    return st


def _even(caps: Dict[str, int], n: int) -> Dict[str, int]:
    """The division the server makes when nobody chooses: round robin in the printed order."""
    out = {a: 0 for a in AWARDS}
    while n > 0:
        for a in AWARDS:
            if n and out[a] < caps.get(a, 0):
                out[a] += 1
                n -= 1
    return out


def _ship_avail(gv, turn, zone, target) -> list:
    tp = _of(gv, target_powers(target))
    out = []
    for loc in [zone] + _next_to(gv, turn, zone, tp):
        for p in N.picks_at(gv, loc, [q for q in N.ships(gv, loc) if q in tp], target_player(target)):
            if p.get("cls"):
                out.append({"space": loc, "cls": p["cls"], "n": p["n"]})
    return out


def answer(port, st: dict, player: str, action: str, data: dict) -> dict:
    if st["step"] in ("p_rains",):
        if action == "pass":
            st["waiting"] = [p for p in st["waiting"] if p != player]
            if not st["waiting"]:
                st = window_closed(port, st)
            return st
        if action != "card" or not port.holds(player, "TM-059"):
            raise E.Refused("Torrential Rains is not in your hand")
        name = port.play_out(player, "TM-059")
        port.log("tm_naval_card", {"id": st["id"], "player": player, "card": name, "effect": "2 CP lost; no piracy this impulse"})
        E.rained(port, st)
        return _end(port, st, "Torrential Rains: the piracy is prohibited")
    if st["step"] == "p_losses":
        ctx, picks = st["pending"], data.get("picks") or []
        n = sum(int(p.get("n") or 0) for p in picks if p.get("cls"))
        if action != "losses" or n != ctx["n"] or not E._within(ctx["avail"], picks):
            raise E.Refused(f"Choose {ctx['n']} squadron{'s' if ctx['n'] != 1 else ''} among yours there")
        st["waiting"], st["pending"] = [], None
        return _after_defence(port, st, picks)
    if st["step"] == "p_awards":
        if action != "awards":
            raise E.Refused("Choose the awards")
        choice = {a: int((data.get("choice") or {}).get(a) or 0) for a in AWARDS}
        why = fair(choice, st["pending"]["caps"], st["pending"]["n"])
        if why:
            raise E.Refused(why)
        ships = data.get("ships") or []
        if choice["ship"]:
            if not among(st["pending"]["ships"], ships, choice["ship"]):
                raise E.Refused(f"Choose {choice['ship']} naval unit{'s' if choice['ship'] != 1 else ''} among yours there")
        return _award(port, st, choice, ships)
    raise E.Refused("Nothing to answer here")


def among(avail: list, ships: list, n: int) -> bool:
    """n ships in all, no more of a class in a place than the {space, cls, n} of avail, one given twice added up."""
    have = {(x["space"], x["cls"]): x["n"] for x in avail}
    want: Dict[tuple, int] = {}
    for x in ships:
        k = (x.get("space"), x.get("cls"))
        want[k] = want.get(k, 0) + int(x.get("n") or 0)
    return sum(want.values()) == n and all(int(x.get("n") or 0) >= 0 for x in ships) \
        and all(v <= have.get(k, 0) for k, v in want.items())


def _award(port, st: dict, choice: Dict[str, int], ships: Optional[list]) -> dict:
    gv = port.gv()
    zone, player, target = st["to"], st["mover"], st["target"]
    done = []
    if choice.get("ship"):
        if ships is None:
            left, ships = choice["ship"], []
            for x in _ship_avail(gv, st["turn"], zone, target):
                k = min(left, x["n"])
                if k:
                    ships.append(dict(x, n=k))
                    left -= k
        for x in ships:
            if int(x.get("n") or 0):
                gv = E.relocate(gv, x["space"], N.TURN_TRACK, [{"cls": x["cls"], "n": int(x["n"])}])
                done.append(f"{mv.cls_short(x['cls'], int(x['n']))} in {mv.place_name(x['space'])} to the Turn Track")
    if choice.get("order"):
        left = choice["order"]
        ms = E._ms(gv)
        for sid in N.adjacent(gv, st["turn"], zone, target_powers(target)):
            for m in list(ms):
                if left and m.get("kind") == "unit" and m.get("space") == sid and m.get("ctype") == MO:
                    ms.remove(m)
                    left -= 1
                    done.append(f"a Military Order removed from {mv.place_name(sid)}")
        gv = dict(gv, tm_markers=ms)
    if choice.get("vp"):
        tv = copy.deepcopy(gv.get("tm_vp")) if isinstance(gv.get("tm_vp"), dict) else None
        if tv is None:
            from ...tm_vp import VP_START_STORE
            tv = {"store": copy.deepcopy(VP_START_STORE), "corsairs": 0}
        if st.get("by_corsairs"):
            tv["corsairs"] = min(CORSAIR_CAP, int(tv.get("corsairs") or 0) + choice["vp"])
            done.append(f"{choice['vp']} VP on the corsair track")
        else:
            store = tv.setdefault("store", {})
            store[player] = list(store.get(player) or []) + [
                {"type": VP_MARKER[player], "label": "Piracy (16.4)", "vp": 1} for _ in range(choice["vp"])]
            done.append(f"{choice['vp']} Piracy VP marker{'s' if choice['vp'] != 1 else ''}")
        gv = dict(gv, tm_vp=tv)
    port.save_gv(dict(gv, tm_engagement=st))
    if choice.get("card"):
        for _ in range(choice["card"]):
            got = port.steal_card(st.get("target_player") or target_player(target), player)
            if got and got is not True:
                port.save_gv(E.note_stolen(port.gv(), st["turn"], got))
                done.append("a card drawn at random from the hand (it may not be played this impulse)")
    port.log("tm_piracy_awards", {"id": st["id"], "player": player, "target": target, "target_name": mv.power_name(target),
                                  "awards": done})
    return _end(port, st, "piracy resolved")

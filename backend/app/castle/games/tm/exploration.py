"""TM: a Nao's voyage between Ocean Zones (16.1 restrictions and 16.6 of the printed
rulebook), on the server (Phase 2, the TM rule gaps after PR 9;
docs/CASTLE_FASE2_DISENO.md section 16).

When a player moves Naos into an Ocean Zone (from another, from the Built Naos box
or from a settlement of the zone) in the Action Phase:
  - where it may go (16.1): on Turns 1 and 2 only Portugal, to the zone of the turn
    (any of 1, 2, 3 with School of Sagres, Henry the Navigator); from Turn 3 zones
    1, 2 and 3; the others only once Overseas Voyages has been played. At most two
    Naos of a player on the Exploration Map. A player held to the rules is refused
    (limit_problem; the owner's ruling of 27 Dec 2026), the moderator warned.
  - each Nao crossing a Hazardous Passage (the arrows of the printed map: ARROWS)
    makes a Navigation Check for each arrow (2D6 + crew; +1 Maritime Technology):
    2-5 sunk (to the Turn Track), 6-7 damaged (already damaged: sunk). The border
    between Zones 1 and A has two arrows (Columbus "from two to one", 16.7; Vasco da
    Gama's Nao none on its first attempt to explore Zone 4). None between Zone 1 and
    Zone A for a player who controls five or more Canary Islands, and none with
    Experienced Pilot. Columbus's Nao, on its first attempt to explore Zone A, makes one.
  - into a zone the player has not explored, one Nao (the first the player moved)
    rolls on the Terra Incognita table (2D6 + crew; +1 Maritime Technology; +1 for
    the Muslim to zones 1, 2, 3, A and B with Ceuta, or Gibraltar taken before
    Muley Hacén Seizes Zahara): 2-5 sunk (no effect and no advance with
    Experienced Pilot played for him this turn), 6-8 damaged and back where it
    started, 9-10 explored, 11+ explored and a Cartography VP (if one is left).
    The others go with it if it explores, and stay if not.
"""
from typing import Dict, List, Optional, Tuple

from ... import deck_engine as de
from . import moves as mv
from . import weddings as W

BUILT = "built_naos"
TURN_TRACK = "turn_track"
FIRST_ZONES = ("ocean_1", "ocean_2", "ocean_3")
MUSLIM_ZONES = ("ocean_1", "ocean_2", "ocean_3", "ocean_A", "ocean_B")
# the seven Canary Islands (12.6), by their spaces
ISLANDS = {"Gran Canaria": ("galdar", "telde", "real_de_las_palmas"),
           "Tenerife": ("anaza", "acentejo", "la_laguna", "taoro"),
           "La Palma": ("benahoare",), "El Hierro": ("el_hierro",), "La Gomera": ("la_gomera",),
           "Fuerteventura": ("fuerteventura",), "Lanzarote": ("lanzarote",)}


def is_ocean(sid: str) -> bool:
    return ((de._tm_board_def()["seas"].get(sid) or {}).get("kind") == "ocean")


def border(a: str, b: str) -> Optional[str]:
    """'blue', 'red' (a zone closed until Overseas Voyages, 2.5), or None if not adjacent."""
    if {a, b} == {BUILT, "ocean_1"}:
        return "blue"
    for e in mv.raw().get("seaAdjacency", []):
        if {e["a"], e["b"]} == {a, b}:
            return e.get("border")
    return None


# 2.5, the Hazardous Passages: the arrows printed on the borders of the map, whatever their colour (the
# red ones only recall that a zone waits for Overseas Voyages). None on 1-2, 2-3, 5-6 and 7-A.
ARROWS = {frozenset(("ocean_1", "ocean_A")): 2, frozenset(("ocean_2", "ocean_B")): 1,
          frozenset(("ocean_3", "ocean_B")): 1, frozenset(("ocean_3", "ocean_4")): 1,
          frozenset(("ocean_4", "ocean_5")): 1, frozenset(("ocean_7", "ocean_8")): 1,
          frozenset(("ocean_A", "ocean_B")): 1, frozenset(("ocean_8", "ocean_B")): 1}
SPECIAL_NAOS = ("columbus", "vasco_da_gama")       # 16.7: outside the limit of two Naos
COLUMBUS_A = "tm_columbus_tried_a"      # Columbus's first attempt to explore Zone A is made
GAMA_4 = "tm_gama_tried_4"              # Vasco da Gama's first attempt to explore Zone 4 is made


def adjacent_problem(frm: str, to: str, turn: int) -> Optional[str]:
    """16.1: a Nao goes to an adjacent Ocean Zone, the Built Naos box is adjacent only to Ocean
    Zone 1 and a settlement only to the Ocean Zone of its own box. On Turn 2 too: from the box to
    Zone 1 and from Zone 1 to Zone 2 (the owner's ruling of 25 Dec 2026)."""
    if frm != to and (settlement_zone(frm) or settlement_zone(to)):
        if settlement_zone(frm) == to or settlement_zone(to) == frm:
            return None
        return f"{mv.place_name(to)} is not adjacent to {mv.place_name(frm)}: a settlement is adjacent only to its own Ocean Zone (16.1)"
    if frm == to or border(frm, to):
        return None
    return f"{mv.place_name(to)} is not adjacent to {mv.place_name(frm)} (16.1)"


def arrows(a: str, b: str) -> int:
    """Hazardous Passage arrows on the border between two zones (the printed map)."""
    return ARROWS.get(frozenset((a, b)), 0)


def settlement_zone(sid: str) -> Optional[str]:
    """The Ocean Zone of a settlement of the Exploration Map (16.1: adjacent only to it)."""
    from . import founding as F
    return F.zone_of(sid)


def naos_on_map(gv: dict, player: str) -> List[str]:
    """The player's Naos that count for the limit of two on the Exploration Map (5.2, 16.1): in its
    Ocean Zones and settlements, not those in the Built Naos box, nor Columbus's and Vasco da Gama's (16.7)."""
    return [m["id"] for m in (gv.get("tm_markers") or []) if isinstance(m, dict) and m.get("kind") == "nao"
            and m.get("id") not in SPECIAL_NAOS and controller(gv, m.get("id")) == player
            and (is_ocean(m.get("space") or "") or settlement_zone(m.get("space") or ""))]


def built_naos(gv: dict, player: str) -> List[str]:
    """The player's Naos in the Built Naos box that count for that limit."""
    return [m["id"] for m in (gv.get("tm_markers") or []) if isinstance(m, dict) and m.get("kind") == "nao" and m.get("space") == BUILT
            and m.get("id") not in SPECIAL_NAOS and controller(gv, m.get("id")) == player]


def nao(nid: str) -> dict:
    return next((x for x in mv.raw().get("naos", []) if x.get("id") == nid), {}) or {}


def nao_name(nid: str) -> str:
    """How a player knows a Nao: its explorer, or the crew and piracy printed on it (moves.item_name)."""
    return {"columbus": "Columbus", "vasco_da_gama": "Vasco da Gama"}.get(nid) or mv.item_name({"kind": "nao", "id": nid}).removeprefix("nao ")


def islands_of(gv, turn, player: str) -> int:
    b = de._TmBoard(_g(gv), turn)
    return sum(1 for spaces in ISLANDS.values() if all(b.benefits(player, s) for s in spaces))      # 12.4


def _g(gv):
    from . import engagement as E
    return E._g(gv)


def where_problem(zone: str, player: str, turn: int, overseas: bool, sagres: bool) -> Optional[str]:
    if turn <= 2:
        if player != "portugal":
            return "on Turns 1 and 2 only Portugal has Naos (16.1)"
        if sagres:
            return None if zone in FIRST_ZONES else "with School of Sagres, Portugal may enter zones 1, 2 and 3 (16.1)"
        if zone in FIRST_ZONES[:turn]:                       # Turn 2: Zone 1 is on the way (the owner's ruling of 25 Dec 2026)
            return None
        return "on Turn 1 Portugal's Naos go only to Ocean Zone 1 (16.1)" if turn == 1 else \
            "on Turn 2 Portugal's Naos go no further than Ocean Zone 2 (16.1)"
    if zone in FIRST_ZONES or overseas:
        return None
    return "Ocean Zones 4 to 8, A and B only once Overseas Voyages has been played (16.1)"


def limit_problem(gv: dict, turn: int, player: str, frm: str, to: str, ids: List[str], overseas: bool, sagres: bool) -> Optional[str]:
    """Why these Naos may not go there now (16.1): a zone not open yet, or a third Nao on the Exploration Map."""
    if not is_ocean(to):
        return None
    why = where_problem(to, player, turn, overseas, sagres)
    more = [n for n in ids if n not in SPECIAL_NAOS]
    if not why and frm == BUILT and more and len(naos_on_map(gv, player)) + len(more) > 2:
        why = "a player never has more than two Naos on the Exploration Map: to sail another, first remove one of yours (16.1, 17.4)"
    return why


def withdraw_problem(gv: dict, player: str, nid: str) -> Optional[str]:
    """17.4: "If you have two Naos on the Exploration Map, you may not move another one from the Built Naos box to
    the map (zone 1) unless you voluntarily remove one of your other Naos from the map": why he may not now, or None."""
    here = naos_on_map(gv, player)
    if nid not in here:
        return "Only a Nao of yours on the Exploration Map is removed (17.4)"
    if len(here) < 2 or not built_naos(gv, player):
        return "A Nao is removed from the Exploration Map only to sail a third one from your Built Naos box (17.4)"
    return None


def reaches(frm: str) -> List[str]:
    """Every place a Nao may be moved to from there (adjacent_problem)."""
    if settlement_zone(frm):
        return [settlement_zone(frm)]
    seas = [z for z in de._tm_board_def()["seas"] if is_ocean(z)]
    return [z for z in [BUILT, *seas] if z != frm and border(frm, z)] + \
        [x["id"] for x in mv.raw().get("settlements") or [] if settlement_zone(x["id"]) == frm]


def navigation(die2: List[int], crew: int, tech: bool, mods: int = 0) -> str:
    """The Navigation Table (16.6); mods: 18.7's +2 to the Built Naos box, +1 staying in a group, +3 an escort home."""
    t = sum(die2) + crew + (1 if tech else 0) + mods
    return "sunk" if t <= 5 else "damaged" if t <= 7 else "ok"


def terra_incognita(die2: List[int], crew: int, mods: int, pilot: bool) -> str:
    t = sum(die2) + crew + mods
    if t <= 5:
        return "stay" if pilot else "sunk"
    if t <= 8:
        return "damaged"
    return "cartography" if t >= 11 else "explored"


def voyage(gv: dict, turn: int, player: str, frm: str, to: str, picks: list, roll2, flags: dict) -> Tuple[dict, list, dict]:
    """(gv with the damage, the sinkings and the exploration marker, the picks that
    still move to `to`, the report). flags: tech, overseas, sagres, pilot, muslim_bonus."""
    import copy
    gv = copy.deepcopy(gv)
    ms = gv["tm_markers"]
    ids = [p["item"]["id"] for p in picks if (p.get("item") or {}).get("kind") == "nao"]
    rep = {"from": frm, "to": to, "player": player, "warnings": [], "navigation": [], "terra": None}
    rep["warnings"] += [w for w in (
        limit_problem(gv, turn, player, frm, to, ids, bool(flags.get("overseas")), bool(flags.get("sagres"))),
        adjacent_problem(frm, to, turn)) if w]
    mk = {m["id"]: m for m in ms if m.get("kind") == "nao"}
    alive = []
    # no Navigation Check with five Canary Islands (between 1 and A), nor with Experienced Pilot played for him
    n_arrows = 0 if ({frm, to} == {"ocean_1", "ocean_A"} and flags.get("canaries5")) or flags.get("pilot") \
        else arrows(frm, to)
    first_a = to == "ocean_A" and "columbus" in ids and not gv.get(COLUMBUS_A) and not W.explored_by(gv, to, player)
    if first_a:
        gv[COLUMBUS_A] = True
    first_4 = to == "ocean_4" and "vasco_da_gama" in ids and not gv.get(GAMA_4) and not W.explored_by(gv, to, player)
    if first_4:
        gv[GAMA_4] = True                             # 16.7: no Navigation Check at all, that once
    for nid in ids:
        m = mk.get(nid)
        if not m:
            continue
        checks = min(n_arrows, 1) if (first_a and nid == "columbus") else 0 if (first_4 and nid == "vasco_da_gama") else n_arrows
        sunk = False
        for k in range(checks):
            d = roll2(f"TM 16.6 Navigation Check: {nid}" + (f" ({k + 1} of {checks})" if checks > 1 else ""))
            res = navigation(d, int(nao(nid).get("crew") or 0), bool(flags.get("tech")))
            if res == "damaged" and m.get("damaged"):
                res = "sunk"
            rep["navigation"].append({"nao": nid, "dice": d, "result": res})
            if res == "sunk":
                m["space"] = TURN_TRACK
                m.pop("damaged", None)
                m.pop("boarded", None)
                sunk = True
                break
            if res == "damaged":
                m["damaged"] = True
        if sunk:
            continue
        alive.append(nid)
    moving = list(alive)
    if alive and not W.explored_by(gv, to, player):
        lead = alive[0]
        m = mk[lead]
        mods = (1 if flags.get("tech") else 0) + (1 if player == "muslim" and to in MUSLIM_ZONES and flags.get("muslim_bonus") else 0)
        # Sea Dog's +1 is on the Mapping (Cartography) table only (16.6): cartography_roll
        d = roll2(f"TM 16.6 Terra Incognita: {lead} into {to}")
        res = terra_incognita(d, int(nao(lead).get("crew") or 0), mods, bool(flags.get("pilot")))
        rep["terra"] = {"nao": lead, "dice": d, "mods": mods, "result": res}
        if res in ("explored", "cartography"):
            ms.append({"kind": "control", "space": to, "power": W.EXPLORER_POWER[player], "shape": "hex"})
            if res == "cartography" and not W.cartography_problem(gv, to, player):
                gv, rep["cartography"] = W.cartography(gv, to, player)
                ms = gv["tm_markers"]
        else:
            moving = []
            if res == "sunk" or (res == "damaged" and m.get("damaged")):
                m2 = next(x for x in ms if x.get("kind") == "nao" and x.get("id") == lead)
                m2["space"] = TURN_TRACK
                m2.pop("damaged", None)
                m2.pop("boarded", None)
                rep["terra"]["result"] = "sunk"
            elif res == "damaged":
                next(x for x in ms if x.get("kind") == "nao" and x.get("id") == lead)["damaged"] = True
    gv["tm_markers"] = ms
    rep["moved"] = moving
    return gv, [{"item": {"kind": "nao", "id": n}} for n in moving], rep


def _owner(nid: str) -> Optional[str]:
    from . import engagement as E
    return E.player_of(nao(nid).get("power"))


def controller(gv, nid: str) -> Optional[str]:
    """Who controls the Nao: its owner, or the player who boarded it (TM-049 Boarding and
    Capture: "under control of the capturing power until eliminated or recaptured")."""
    m = next((x for x in (gv or {}).get("tm_markers") or [] if isinstance(x, dict) and x.get("kind") == "nao" and x.get("id") == nid), None)
    if not m or m.get("space") == TURN_TRACK:          # eliminated: the capture is over
        return _owner(nid)
    return m.get("boarded") or _owner(nid)


# ── 16.6 Cartography: a later attempt at a zone's 1 VP marker ───────────────

def cartography_naos(gv: dict, player: str, zone: str) -> List[str]:
    """The player's Naos in that Ocean Zone, the best crew first."""
    ids = [m["id"] for m in (gv.get("tm_markers") or []) if isinstance(m, dict) and m.get("kind") == "nao"
           and m.get("space") == zone and controller(gv, m.get("id")) == player]
    return sorted(ids, key=lambda n: (-int(nao(n).get("crew") or 0), n))


def escorts(gv: dict, player: str, zone: str) -> int:
    """The player's Naval Escort squadrons in this Ocean Zone (16.6's +1: "deployed as an escort in the zone you
    mean to map", the author's answer 6.6 of 27 Dec 2026)."""
    from . import engagement as E
    return sum(1 for m in (gv.get("tm_markers") or []) if isinstance(m, dict) and m.get("kind") == "unit"
               and m.get("space") == zone and E.power_player(gv, E._power(m)) == player)


def cartography_roll(gv: dict, player: str, zone: str, nid: Optional[str], roll2, flags: dict) -> Tuple[dict, dict]:
    """A Nao in a zone the player explored uses its naval movement to roll on the
    Cartography table (2D6 + crew; +1 Maritime Technology, +1 Sea Dog, +1 with a
    naval escort in that zone, +1 for the Muslim in zones 1, 2, 3, A and B with Ceuta or
    Gibraltar before Zahara): 2-5 sunk (no effect with Experienced Pilot), 6-10
    nothing, 11+ the zone's Cartography VP. Raises ValueError when it may not."""
    import copy
    if not is_ocean(zone):
        raise ValueError("Cartography is rolled in an Ocean Zone")
    why = W.cartography_problem(gv, zone, player)
    if why:
        raise ValueError(why)
    naos = cartography_naos(gv, player, zone)
    nid = nid or (naos[0] if naos else None)
    if not nid or nid not in naos:
        raise ValueError("A Nao of yours in that Ocean Zone makes the Cartography roll (16.6)")
    gv = copy.deepcopy(gv)
    mods = (1 if flags.get("tech") else 0) + int(flags.get("mapping") or 0) \
        + (1 if escorts(gv, player, zone) else 0) \
        + (1 if player == "muslim" and zone in MUSLIM_ZONES and flags.get("muslim_bonus") else 0)
    crew = int(nao(nid).get("crew") or 0)
    d = roll2(f"TM 16.6 Cartography: {nid} in {zone}")
    total = sum(d) + crew + mods
    res = "cartography" if total >= 11 else "none" if total >= 6 else ("none" if flags.get("pilot") else "sunk")
    rep = {"player": player, "zone": zone, "zone_name": mv.place_name(zone), "nao": nid, "dice": d, "crew": crew,
           "mods": mods, "total": total, "result": res}
    if res == "sunk":
        m = next(x for x in gv["tm_markers"] if isinstance(x, dict) and x.get("kind") == "nao" and x.get("id") == nid)
        m["space"] = TURN_TRACK
        m.pop("damaged", None)
        m.pop("boarded", None)
    elif res == "cartography":
        gv, rep["cartography"] = W.cartography(gv, zone, player)
    return gv, rep

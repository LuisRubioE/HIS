"""Imperial Elegy, the Great War's trench battles and forts (28.1.1 to 28.1.5, 28.2) with "gw" in ie_auto. Small
hooks for deck_engine's land battle (st["inside"]: both forces in one space), war_moves.py and gw_db.py; the first
attack on a trench space is war_left.py's (trench_won).

Readings (docs/CASTLE_IE_PREGUNTAS_MESA.md):
  - 28.1's extra loss and full-strength army go with every attack in a trench space, also from inside it, by the
    Defender too: "for attacking a trench space";
  - trench battle markers have no counter limit (4.2.1): a trench battle always begins;
  - 28.1.5: rail goes into a trench battle space next to the way, and no further;
  - ships enter a port in a trench battle only with the land unit they carry (or if it is their side's);
  - 28.2: cancelling the retreat with the fort is for GW turn 0 ("prior to GW turn 1", of the Great War's combat);
    the fort of level 1 that drops a level is gone, the Indian fort too.
"""
from typing import Dict, List, Optional

from . import gw as G
from . import sequence as SEQ
from .control import PLAYERS
from .relations import ENEMY, FRIEND, SELF

LAND = ("army", "ec", "ef")
FORTS = ("fort", "uk_india_fort")


def on(gv: Optional[dict]) -> bool:
    return isinstance(gv, dict) and bool(gv.get("great_war")) and SEQ.auto(gv, "gw") and bool(SEQ.state(gv))


def marked(gv: dict, markers: Optional[list] = None) -> set:
    """The spaces in a trench battle; nothing without the switch."""
    return {t["space"] for t in G.trench_battles(gv.get("ie_markers") or [] if markers is None else markers)} if on(gv) else set()


def _gw(gv: dict) -> dict:
    return ((gv or {}).get("ie_seq") or {}).get("gw") or {}


def by_hand(gv: dict, markers: list, sid: Optional[str] = None) -> List[str]:
    """The spaces whose marker was set from the panel with one side alone there: sid joins them; the ones that
    have both sides by now, or no marker, leave them."""
    from .relations import relations
    rel = relations(dict(gv, ie_markers=markers), markers)
    was = set(_gw(gv).get("trench_hand") or []) | ({sid} if sid else set())
    return sorted(x for x in was & marked(gv, markers) if len(_sides(rel, x)) < 2)


def _sides(rel, sid: str) -> Dict[str, List[str]]:
    """{alliance: its powers with land units there}, rebels apart."""
    sd = ((rel.gv.get("ie_seq") or {}).get("gw") or {}).get("sides") or {}
    lead = {a: next(iter(sd.get(a) or []), None) for a in G.ALLIANCES}
    out: Dict[str, List[str]] = {}
    for u in rel.ctl.units(sid):
        if u["group"] not in LAND or not u["power"] or rel.rebel_unit(u, sid):
            continue
        for a, p in lead.items():
            if p and rel.relation(p, u["power"]) in (SELF, FRIEND):
                out.setdefault(a, []).append(u["power"])
    return out


def holder_side(rel, sid: str) -> Optional[str]:
    h = rel.ctl.holder(sid)
    sd = ((rel.gv.get("ie_seq") or {}).get("gw") or {}).get("sides") or {}
    return next((a for a in G.ALLIANCES if h and sd.get(a) and rel.relation(sd[a][0], h) in (SELF, FRIEND)), None)


def _fort(markers: list, sid: str) -> Optional[dict]:
    return next((m for m in markers if m.get("space") == sid and m.get("type") in FORTS), None)


def inside(w, sid: str) -> bool:
    """28.1.2: w's power may attack within sid: a trench battle, with the enemy (or its fort) in it."""
    if sid not in marked(w.gv, w.markers):
        return False
    foes = [u for u in w.enemies(sid, LAND) if not w.rel.rebel_unit(u, sid)]
    return bool(foes) or (bool(_fort(w.markers, sid)) and w.stance(sid) == ENEMY)


def exit_problem(w, frm: str, to: str) -> Optional[str]:
    """28.1.5: the first space entered on leaving a trench battle space."""
    tb = marked(w.gv, w.markers)
    if frm not in tb or to in tb or w.stance(to) != ENEMY:
        return None
    return (f"{w.name(to)} is an enemy space: the first space entered on leaving a trench battle ({w.name(frm)}) cannot be enemy "
            "controlled or occupied, unless it is in a trench battle too (28.1.5)")


def sweep(gv: dict, markers: list) -> List[str]:
    """28.1.5, in place: a trench battle that one side has vacated ends; the other occupies the space, or keeps
    it. A fort holds the space for its side (28.2). A marker set from the panel with one side there (gw.trench_hand,
    a correction) waits until both sides have been in the space."""
    from .relations import relations
    from . import war_moves as WM
    out: List[str] = []
    for sid in sorted(marked(gv, markers)):
        g2 = dict(gv, ie_markers=markers)
        rel = relations(g2, markers)
        there = _sides(rel, sid)
        if _fort(markers, sid) and holder_side(rel, sid):
            there.setdefault(holder_side(rel, sid), [])
        if len(there) > 1 or sid in (_gw(gv).get("trench_hand") or []):
            continue
        nm = (rel.board.spaces.get(sid) or {}).get("name") or sid
        markers[:] = [m for m in markers if not (m.get("type") == "trench_battle" and m.get("space") == sid)]
        out.append(f"{nm}: one side has left it, the trench battle is over (28.1.5)")
        for a, ps in there.items():
            for p in sorted(dict.fromkeys(ps), key=lambda q: q not in PLAYERS):
                q = p if p in PLAYERS else next((x for x in PLAYERS if p in rel.allied_minors(x)), None)
                more = WM.occupy(markers, q, sid, g2) if q else []
                if not more and q and p != q and holder_side(rel, sid) not in (a, None):
                    # a minor alone: its player's marker (only the six players have one)
                    markers[:] = [m for m in markers if not (m.get("space") == sid and rel.board.group(m) == "occupied")]
                    markers.append({"kind": "piece", "type": f"{q}_occupied", "space": sid})
                    more = [f"{nm} occupied by {G.name(q)} (15.3)"]
                if more:
                    out += more
                    break
    return out


def drop_fort(gv: dict, markers: list, sid: str) -> Optional[str]:
    """28.2, in place: "if a defending fort remains in a space after a battle, it automatically reduces by one level"."""
    m = _fort(markers, sid) if on(gv) else None
    if m is None:
        return None
    from .control import real
    nm = (real().spaces.get(sid) or {}).get("name") or sid
    lvl = int(m.get("face") or 0) + 1
    if lvl <= 1:
        markers[:] = [x for x in markers if x is not m]
        return f"the fort in {nm} (level 1) falls after the battle (28.2)"
    m["face"] = lvl - 2
    return f"the fort in {nm} drops to level {lvl - 1} after the battle (28.2)"


def may_cancel(gv: dict, st: dict, markers: list, units: list) -> bool:
    """28.2: before GW turn 1 the defender forced to retreat may remove its fort and stay: with a unit left, and
    never with the Indian fort."""
    if not on(gv) or int(gv.get("war_turn") or 0) >= 1 or not units or st.get("inside") or st.get("own_fort"):
        return False
    return any(m.get("space") == st["dfn"] and m.get("type") == "fort" for m in markers)


def cancel(markers: list, sid: str) -> list:
    return [m for m in markers if not (m.get("space") == sid and m.get("type") == "fort")]


def exhausted(gv: dict, p: Optional[str], markers: Optional[list] = None) -> bool:
    """27.6: the power's manpower is spent (every kind it has: gw_build.exhausted; Italy's and the US's on the GW display)."""
    if not on(gv) or not p:
        return False
    ms = gv.get("ie_markers") or [] if markers is None else markers
    ks = [f"{p}_manpower"] + {"uk": ["uk_colmanpower"], "ottoman": ["ottoman_arabmanpower"]}.get(p, [])
    vals = [G.at(G._one(ms, k)) for k in ks]
    return all(x is not None and x <= 0 for x in vals)


def fleet_lead(us: List[dict]) -> Optional[str]:
    """The power that leads a defending fleet: the one with most naval units in it (READING, 27.6)."""
    ps = [u.get("power") for u in us if u.get("group") == "naval" and u.get("power")]
    return max(sorted(set(ps)), key=ps.count) if ps else None


EXHAUSTED = "Exhausted manpower (27.6)"


# ── 32.1: the US goes to war through North America first ─────────────────────

NEIGHBOURS = ("mexico", "canada")


def us_enemies_near(w) -> List[str]:
    """Mexico and Canada while they are the US's enemies and its side has not occupied them. "An occupied space does not
    need to contain a land unit to remain occupied" (15.3): with no US occupied counter, gw["us_held"] remembers it."""
    from .relations import relations
    rel = relations(w.gv, w.markers)
    out = []
    for sid in NEIGHBOURS:
        if sid not in rel.board.spaces or rel.space_relation("usa", sid) != ENEMY:
            continue
        us = [rel.relation("usa", u["power"]) if u["power"] else ENEMY for u in rel.ctl.units(sid) if u["group"] in LAND]
        held = not us and sid in (_gw(w.gv).get("us_held") or [])
        if not held and (not us or any(r not in (SELF, FRIEND) for r in us) or _fort(w.markers, sid)):
            out.append(sid)
    return out


def us_occupied(w) -> List[str]:
    """What gw["us_held"] is after an action: the neighbours the US's side holds, by its units or since it left."""
    from .relations import relations
    rel, near = relations(w.gv, w.markers), us_enemies_near(w)
    return [sid for sid in NEIGHBOURS if sid in rel.board.spaces and sid not in near and rel.space_relation("usa", sid) == ENEMY]


def us_problem(w, who: str, kind: str, args: dict) -> Optional[str]:
    """32.1: why a move or an attack is against the US's own rules, or None."""
    from . import war_moves as WM
    if not on(w.gv):
        return None
    frm, to = (args or {}).get("from"), (args or {}).get("to")
    if to == "the_south" and who != "usa":
        return "Only the US has units in the South: it is never invaded (32.1)"
    if frm not in w.b.spaces or (w.b.spaces[frm] or {}).get("map") != "na" or (w.b.spaces.get(to) or {}).get("map") == "na":
        return None
    if kind == "war_battle":                               # from the submap to another one: none is adjacent
        return None
    units, _picks, bad = WM._units(w, frm, args)
    if bad or not any(w.group(w.markers[i].get("type")) == "army" and w.ctl.unit_power(w.markers[i]) == "usa" for i in units):
        return None
    left = us_enemies_near(w)
    if left:
        return (f"{' and '.join(w.name(s) for s in left)} {'is' if len(left) == 1 else 'are'} the US's enemy: the US or its "
                "allies occupy it before a US army leaves North America (32.1)")
    return None

"""TM: founding a settlement on the Exploration Map, on the server (16.6
Founding Settlements; 16.7; 20.4).

  "A Nao in an Ocean Zone where there is a vacant Exploration Map Space may, as
  its move within a player's Naval Move action, enter this vacant space and
  found a settlement. The active player moves the Nao to the Turn Track (to
  reenter play in a future turn) and places a settlement counter in their color
  on the Exploration Map Space. Draw a naval resource from the pool and place it
  (facedown) on the space as well."

REFUSED: the Nao is not the player's or not in an Ocean Zone; the space is not
a free settlement space of that zone; a space printed in Portugal's colour
(Cape Verde in Zone 1, São Tomé in Zone 2) founded by another player; no
settlement counter left in the player's force pool (COUNTERS).

REFUSED to a player held to the rules, WARNED for the moderator (the owner's ruling
of 27 Dec 2026; "refuse": False, enforce): a second settlement in the same zone
in one impulse; on Turns 1 and 2 Portugal founding off its own coloured spaces
(unless School of Sagres was played, which frees Zones 1 to 3); Portugal
founding a grey space while its coloured space in that zone is still free; the
Peace of Alcaçovas (Spain not in Zones 1 and 2) and the Treaty of Tordesillas
(Portugal not in Zones 7 and 8, Spain not in 4 to 6) while they hold.

Overseas Voyage (16.6): the first settlement founded in Zone 7 gives Spain 2 VP
when Columbus's Nao founds it, else 1 VP to whoever founds it; the same in
Zone 5 for Portugal with Vasco da Gama's Nao. The VP markers are those of the
events Christopher Columbus / Vasco da Gama (vp_voyages_s / vp_voyages_p for 2
VP, vp_voyages_1 for the 1 VP side), which flip it.
"""
from typing import Dict, List, Optional

from ... import deck_engine as de
from . import engagement as E
from . import exploration as XP
from . import moves as mv

TURN_TRACK = "turn_track"
RESERVED = {"ocean_1": "cape_verde", "ocean_2": "sao_tome"}       # printed in Portugal's colour
FIRST_ZONES = ("ocean_1", "ocean_2", "ocean_3")
VOYAGE_ZONE = {"ocean_7": ("spain", "columbus", "vp_voyages_s"), "ocean_5": ("portugal", "vasco_da_gama", "vp_voyages_p")}
KEY = "tm_founded"            # {"turn", "impulse", "zones": [...]} and "voyage": {zone: player}


# "A settlement may only be created if additional settlement counters for your player
# remain in the counter mix" (16.6). The counters of each player, counted in the Vassal
# module 4.1 (its Settlement folder and the 14 set-ups that place them; the owner's
# request of 25 Dec 2026). The Muslim's fifth is set apart until Gibraltar is his before
# Muley Hacén Seizes Zahara (20.1), or Ceuta at any time (20.2); once received it stays.
COUNTERS = {"spain": 10, "portugal": 12, "france": 4, "muslim": 4}


def _colonies(gv) -> dict:
    return gv.get("colonies") if isinstance(gv.get("colonies"), dict) else {}


def name(colony: str) -> str:
    return next((x.get("name") for x in mv.raw().get("settlements") or [] if x.get("id") == colony), None) \
        or colony.replace("_", " ").title()


def zone_of(colony: str) -> Optional[str]:
    z = next((x.get("ocean") for x in mv.raw().get("settlements") or [] if x.get("id") == colony), None)
    return f"ocean_{z}" if z is not None else None


def counters_left(gv, turn: int, player: str) -> int:
    """The settlement counters the player still has in his force pool (never below 0)."""
    have = COUNTERS.get(player, 0)
    if player == "muslim":
        b = E.board(gv, turn)
        if gv.get("gibraltar_before_zahara") or gv.get("gibraltar_controlled_by_nasrids") or gv.get("tm_fifth_settlement") \
                or b.player_of(b.controller("ceuta")) == "muslim":
            have += 1
    ids = {x.get("id") for x in mv.raw().get("settlements") or []}
    return max(0, have - sum(1 for n, c in _colonies(gv).items() if n in ids and isinstance(c, dict) and c.get("owner") == player))


def free_spaces(gv, zone: str) -> List[str]:
    out = []
    for x in mv.raw().get("settlements") or []:
        n = x.get("id")
        if f"ocean_{x.get('ocean')}" != zone or (de.TM_COLONIES.get(n) or {}).get("type") == "caravan":
            continue
        if (_colonies(gv).get(n) or {}).get("owner") in (None, "none"):
            out.append(n)
    return out


def nao_at(gv, nid: str) -> Optional[dict]:
    return next((m for m in E._ms(gv) if m.get("kind") == "nao" and m.get("id") == nid), None)


def _controller(gv, nid: str) -> Optional[str]:
    m = nao_at(gv, nid)
    return (m or {}).get("boarded") or XP._owner(nid)


def _alcacovas(gv) -> bool:
    return bool(gv.get("peace_alcacovas"))


def _tordesillas(gv) -> bool:
    from .alcacovas import tordesillas_in_force
    return tordesillas_in_force(gv)


def _impulse_mark(gv, turn: int) -> tuple:
    st = gv.get("tm_impulse") or {}
    return turn, (st.get("n") if st.get("turn") == turn else None)


def mark(gv, turn: int, zone: str) -> None:
    """In place: a settlement founded in this zone in this impulse (16.6: one at most), by an action or by the
    event of Columbus or Vasco da Gama (16.7: "Found a settlement ... as usual")."""
    t, n = _impulse_mark(gv, turn)
    f = dict(gv.get(KEY) or {})
    if f.get("turn") != t or f.get("impulse") != n:
        f.update(turn=t, impulse=n, zones=[])
    f["zones"] = list(f.get("zones") or []) + [zone]
    gv[KEY] = f


def requirements(gv, turn: int, player: str, nid: str, colony: str) -> List[dict]:
    m = nao_at(gv, nid)
    zone = (m or {}).get("space")
    out = [{"code": "nao", "ok": bool(m) and XP.is_ocean(zone or "") and _controller(gv, nid) == player, "refuse": True,
            "text": "a Nao of yours in an Ocean Zone (16.6)"},
           {"code": "space", "ok": bool(m) and colony in free_spaces(gv, zone or ""), "refuse": True,
            "text": "a vacant settlement space in the Nao's Ocean Zone (16.6)"}]
    out.append({"code": "counters", "ok": counters_left(gv, turn, player) > 0, "refuse": True,
                "text": "a settlement counter left in your force pool (16.6)"})
    reserved_here = RESERVED.get(zone or "")
    out.append({"code": "reserved", "ok": colony not in RESERVED.values() or player == "portugal", "refuse": True,
                "text": "Cape Verde and São Tomé are reserved for Portuguese settlements (16.6)"})
    if player == "portugal" and reserved_here and colony != reserved_here:
        out.append({"code": "reserved_first", "ok": reserved_here not in free_spaces(gv, zone), "refuse": False,
                    "text": f"Portugal founds {name(reserved_here)} first while it is vacant (16.6)"})
    if player == "portugal" and turn < 3 and not gv.get("tm_sagres_played"):
        out.append({"code": "early", "ok": colony in RESERVED.values(), "refuse": False,
                    "text": "on Turns 1 and 2 Portugal founds only on the spaces printed in its colour (16.1)"})
    f = gv.get(KEY) or {}
    t, n = _impulse_mark(gv, turn)
    if f.get("turn") == t and f.get("impulse") == n and n is not None:
        out.append({"code": "once", "ok": zone not in (f.get("zones") or []), "refuse": False,
                    "text": "at most one settlement in each Ocean Zone in a single impulse (16.6)"})
    if player == "spain" and _alcacovas(gv) and zone in ("ocean_1", "ocean_2"):
        out.append({"code": "alcacovas", "ok": False, "refuse": False,
                    "text": "the Peace of Alcaçovas: Castile no longer founds settlements in Ocean Zones 1 and 2 (20.4)"})
    if _tordesillas(gv):
        if player == "portugal" and zone in ("ocean_7", "ocean_8"):
            out.append({"code": "tordesillas", "ok": False, "refuse": False,
                        "text": "the Treaty of Tordesillas: Portugal founds no settlement in Ocean Zones 7 and 8 (20.4)"})
        if player == "spain" and zone in ("ocean_4", "ocean_5", "ocean_6"):
            out.append({"code": "tordesillas", "ok": False, "refuse": False,
                        "text": "the Treaty of Tordesillas: Spain founds no settlement in Ocean Zones 4, 5 and 6 (20.4)"})
    return out


def options(gv, turn: int, player: str, enforce: bool = False) -> List[dict]:
    """Every (Nao, space) the player may found now, with the warnings each would carry (enforce: those with none)."""
    out = []
    for m in E._ms(gv):
        if m.get("kind") != "nao" or not XP.is_ocean(m.get("space") or "") or _controller(gv, m.get("id")) != player:
            continue
        for c in free_spaces(gv, m["space"]):
            req = requirements(gv, turn, player, m["id"], c)
            if any((r["refuse"] or enforce) and not r["ok"] for r in req):
                continue
            out.append({"nao": m["id"], "colony": c, "zone": m["space"],
                        "warnings": [r["text"] for r in req if not r["ok"]]})
    return out


def _voyage_vp(gv, player: str, nid: str, zone: str) -> Optional[dict]:
    """16.6: the first settlement in Zone 7 (Columbus) or Zone 5 (Vasco da Gama)."""
    if zone not in VOYAGE_ZONE:
        return None
    voy = dict(gv.get(KEY, {}).get("voyage") or {})
    if zone in voy:
        return None
    who, special, typ = VOYAGE_ZONE[zone]
    store = ((gv.get("tm_vp") or {}).get("store") or {})
    if any(isinstance(x, dict) and x.get("type") == typ for x in store.get(who) or []):
        return None                                  # the event gave it already
    if player == who and nid == special:
        return {"player": who, "type": typ, "vp": 2, "label": "Overseas Voyage (2 VP)"}
    return {"player": player, "type": "vp_voyages_1", "vp": 1, "label": "Overseas Voyage (1 VP)"}


def naos_for(gv, turn: int, player: str, colony: str) -> List[dict]:
    """For the settlement's panel: the player's Naos in its zone, each with why it may not found it, or None."""
    zone = zone_of(colony)
    out = []
    for m in E._ms(gv):
        if m.get("kind") == "nao" and zone and m.get("space") == zone and _controller(gv, m.get("id")) == player:
            bad = [r["text"] for r in requirements(gv, turn, player, m["id"], colony) if not r["ok"]]
            out.append({"nao": m["id"], "why": "; ".join(bad) or None})
    return out


def found(gv, turn: int, player: str, nid: str, colony: str, enforce: bool = False) -> Dict:
    """The founding on gv (in place, but for the owner and the resource, which the
    database side sets). enforce: a player held to the rules, refused what the moderator is only
    warned of. Raises E.Refused. Returns the report."""
    req = requirements(gv, turn, player, nid, colony)
    bad = [r["text"] for r in req if (r["refuse"] or enforce) and not r["ok"]]
    if bad:
        raise E.Refused("To found a settlement: " + "; ".join(bad))
    warnings = [r["text"] for r in req if not r["ok"]]
    m = nao_at(gv, nid)
    zone = m["space"]
    m["space"] = TURN_TRACK                         # the Nao dismantled into the stockade
    m.pop("damaged", None)
    m.pop("boarded", None)
    mark(gv, turn, zone)
    vp = _voyage_vp(gv, player, nid, zone)
    if zone in VOYAGE_ZONE:
        gv[KEY]["voyage"] = dict(gv[KEY].get("voyage") or {}, **{zone: player})
    if vp:
        de._tm_add_vp(gv, vp["player"], [{"type": vp["type"], "label": vp["label"], "vp": vp["vp"]}])
    return {"player": player, "nao": nid, "colony": colony, "zone": zone, "warnings": warnings, "vp": vp}

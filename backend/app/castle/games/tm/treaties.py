"""France's International Treaties signed without a card (21.7 France Turns Towards Italy).

Treaty of Senlis 1493 (with Maximilian): France signs it alone, by extending
its impulse in the Action Phase or announcing it in the Diplomacy Phase; only
on Turn 3 or later and not while France fights a Foreign War against Burgundy
or Brittany. Once the Emperor Maximilian of Austria event has been played
(the Maximilian Played marker), signing it costs a random resource or a card
France chooses; without them it cannot be signed. On the turn it is signed the
Maximilian event may not be executed (CP only); from then on Maximilian no
longer intervenes over Metz; if he is besieging Milan or Metz, he leaves the
map with his besieging army."""
from typing import Optional

from . import engagement as E

WARS = ("war_burgundy", "war_brittany")
CITIES = ("milan", "metz")


def _flags_fr(gv: dict) -> dict:
    tv = gv.get("tm_vp") if isinstance(gv.get("tm_vp"), dict) else {}
    return ((tv.get("flags") or {}).get("france") or {}) if isinstance(tv.get("flags"), dict) else {}


def senlis_signed(gv: dict) -> bool:
    return bool(_flags_fr(gv or {}).get("senlis"))


def senlis_blocks_maximilian(gv: dict, turn: int) -> bool:
    """The Maximilian event may not be executed on the turn Senlis is signed."""
    return (gv or {}).get("senlis_turn") == turn


def maximilian_cities(gv: dict) -> tuple:
    """The cities Maximilian still intervenes over: not Metz after Senlis."""
    return ("milan",) if senlis_signed(gv) else CITIES


def in_foreign_war(gv: dict) -> list:
    """France's Foreign Wars against Burgundy or Brittany going on: over once no independent
    unit is left on the card (20.9), whatever Castilian militia outlived the Bretons there."""
    from .foreign_war import independents_left
    return [w for w in WARS if independents_left(gv, w)]


def senlis_cost(gv: dict) -> bool:
    """True when signing costs a random resource or a chosen card (Maximilian played)."""
    gv = gv or {}
    return bool(gv.get("maximilian_played")) or any(
        isinstance(m, dict) and m.get("kind") == "piece" and m.get("type") == "maximilian_played"
        for m in gv.get("tm_markers") or [])


def senlis_problem(gv: dict, turn: int) -> Optional[str]:
    gv = gv or {}
    if senlis_signed(gv):
        return "The Treaty of Senlis is signed already"
    if turn < 3:
        return "The Treaty of Senlis can be signed from Turn 3 (21.7)"
    wars = in_foreign_war(gv)
    if wars:
        return "Not while France fights the Foreign War against " + " and ".join(
            "Burgundy" if w == "war_burgundy" else "Brittany" for w in wars) + " (21.7)"
    return None


def senlis_sign(gv: dict, turn: int) -> tuple:
    """The treaty's effects. Returns (gv, report)."""
    gv = dict(gv)
    tv = dict(gv.get("tm_vp") or {})
    fl = dict(tv.get("flags") or {})
    fr = dict(fl.get("france") or {})
    fr["senlis"] = True
    fl["france"] = fr
    tv["flags"] = fl
    gv["tm_vp"] = tv
    gv["senlis_turn"] = turn
    rep = {"turn": turn, "removed": []}
    ms = [m for m in (gv.get("tm_markers") or []) if isinstance(m, dict)]
    mx = next((m for m in ms if m.get("kind") == "leader" and m.get("id") == "maximilian"), None)
    camp = gv.get("tm_maximilian") if isinstance(gv.get("tm_maximilian"), dict) else None
    sid = (camp or {}).get("city") or (mx or {}).get("space")
    sieges = dict(E.sieges(gv))
    besieging = sid in CITIES and (camp or (sid in sieges and sieges[sid].get("powers") == ["independent"]))
    if mx is not None and besieging:
        # his besieging army: the independents in the city that are not its own garrison (the city is French or besieged)
        f = E.land_at(gv, sid).get("independent")
        rep["units"] = E.n_units(f["units"]) if f else 0
        gone = [m for m in ms if m.get("space") == sid and m.get("kind") == "unit" and E._power(m) == "independent"]
        ms = [m for m in ms if m is not mx and not any(m is g for g in gone)]
        if sieges.get(sid, {}).get("powers") == ["independent"]:
            sieges.pop(sid)
            gv["tm_sieges"] = sieges
        gv.pop("tm_maximilian", None)
        rep["removed"] = [sid]
        gv["tm_markers"] = ms
    return gv, rep

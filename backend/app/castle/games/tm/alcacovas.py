"""The Peace of Alcaçovas (20.4): its immediate effects, on the server.

Signed by the event card (TM-106) or by agreement between Portugal and Castile
in the Diplomacy Phase from Turn 3 (their peace term in a deal, deals.py; the
moderator's toggle is a correction); both call deck_engine.tm_peace_signed_cleanup,
which runs sign() and then asks Spain for the card of war reparations.

    • Portugal and the Beltranejos are no longer allies (spring._friendly): the
      Portuguese units in Beltranejos-controlled spaces are displaced (12.5),
      and the Beltranejos units in Portuguese-controlled spaces.
    • The war between Portugal and Spain ends; peace is binding for the rest of
      the turn and one more (alcacovas_turn: no declaration between them,
      diplomacy.dow_options). The war at sea goes on for as long (the War at Sea
      marker, taken off by expire() after that second turn); no alliance between
      them while it lasts (deals.py).
    • Spain founds no settlement in Ocean Zones 1 and 2 (founding.py).
    • Portugal leaves the Canaries: the Canary spaces it controls go to Castile,
      its units there displaced; it may not enter them again (movecheck.py).
    • Portugal 3 VP.
    • The wedding of Isabella and Afonso, at once, if both live (weddings.py).
    • The home spaces each holds of the other go back, displacing the units but
      the new controller's; the difference in fortified, strategic and key
      spaces returned is in Alcaçovas bonus VP to the one who returned more.
    • The card of war reparations from Spain's hand to Portugal (a form Spain
      answers, events.py), or a draw for Portugal when Spain has no card.
    • Signed by agreement: the card leaves the deck (tm_activate_toggle).
"""
from types import SimpleNamespace
from typing import List, Optional, Tuple

from ... import deck_engine as de
from . import moves as mv

SPANISH = ("castile", "aragon", "spain")
COUNTED = ("key", "strategic", "fortified")


def _board(gv: dict, turn: int):
    return de._TmBoard(SimpleNamespace(game_variables=gv), turn)


def _ms(gv) -> list:
    return gv["tm_markers"]


def in_force(gv: dict, turn: int) -> bool:
    """Portugal and Spain bound to peace: the turn it was signed and the next."""
    t = gv.get("alcacovas_turn")
    return bool(gv.get("peace_alcacovas")) and t is not None and turn <= int(t) + 1


def tordesillas_in_force(gv: dict) -> bool:
    """The Treaty of Tordesillas signed and not broken: a war between Portugal and
    Spain breaks the peace (deck_engine.tm_watch_treaties turns peace_alcacovas
    off for good), and with it the treaty, for the rest of the game (20.4)."""
    gv = gv or {}
    return bool(gv.get("treaty_tordesillas")) and bool(gv.get("peace_alcacovas"))


def counts(gv: dict, sid: str) -> bool:
    """20.4, 20.7: a space returned that counts for the bonus: "fortifications, strategic spaces, and
    keys" (22.3: "fortresses"), one built (2.1) too."""
    from . import engagement as E
    return de._tm_board_def()["spaces"][sid].get("type") in COUNTED or E.fortified(gv, sid)


SUPPORT = ("burgos", "vitoria")


def support(gv: dict) -> Optional[str]:
    """20.4, Foreign Support for the Beltranejos Cause, looked at when a French impulse ends: the space
    where a Portuguese stack with a leader and a French one (with a leader, or three units) meet;
    None when they do not, once it was granted, after the Peace of Alcaçovas, or while "France and
    Portugal (and this includes the Beltranejos; 9.2)" are not allies."""
    from . import engagement as E
    gv = gv or {}
    if gv.get("tm_beltranejos_support") or not E.sp.beltranejos_french(gv):
        return None
    store = ((gv.get("tm_vp") or {}).get("store") or {})
    if any(isinstance(x, dict) and x.get("type") in ("vp_beltr_p", "vp_beltr_f") for xs in store.values() for x in xs or []):
        return None                                   # placed by hand before CASTLE looked at it
    for sid in SUPPORT:
        here = E.land_at(gv, sid)
        p, f = (here.get(q) or {"units": [], "leaders": []} for q in ("portugal", "france"))
        if p["units"] and p["leaders"] and f["units"] and (f["leaders"] or E.n_units(f["units"]) >= 3):
            return sid
    return None


def _power(m) -> Optional[str]:
    from . import engagement as E
    return E._power(m)


def _displace(gv: dict, turn: int, sid: str, power: str, home_of) -> List[str]:
    """In place: the units and leaders of power in sid go to the nearest fortified
    space (or home key) that home_of(controller) accepts; naval ones to such a port.
    Strict on the controller: after the peace the Beltranejos and Portugal are
    not each other's refuge."""
    from . import engagement as E
    from . import events as EV
    d = de._tm_board_def()
    b = _board(gv, turn)
    out, went = [], []
    for m in [m for m in _ms(gv) if m.get("space") == sid and m.get("kind") in ("unit", "leader")]:
        if _power(m) != power:
            continue
        naval = (m.get("kind") == "unit" and (d["catalog"].get(m.get("ctype")) or {}).get("unit") == "ns") or \
                (m.get("kind") == "leader" and (d["leaders"].get(m.get("id")) or {}).get("naval"))
        if naval:
            ok = lambda x: EV.is_port(x) and home_of(b.controller(x))
        else:
            who = ((), [m.get("id")]) if m.get("kind") == "leader" else ([power],)
            ok = lambda x: home_of(b.controller(x)) and not E.sp.no_entry(gv, sid, x, *who) and (      # 20.1: Gibraltar
                E.fortified(gv, x) or (d["spaces"][x].get("type") == "key" and d["spaces"][x].get("home")))
        hits = EV._nearest_all(gv, turn, sid, ok)
        to = hits[0] if hits else None
        what = (d["leaders"].get(m.get("id")) or {}).get("name", m.get("id")) if m.get("kind") == "leader" \
            else mv.cls_short(EV.sp_cls(m), int(m.get("v") or 1))
        if to:
            went.append((m, power, bool(naval), hits))
            m["space"] = to
            out.append(f"{what} to {mv.place_name(to)}")
        else:
            out.append(f"{what} has nowhere to go (stays in {mv.place_name(sid)})")
    EV.ask_displaced(gv, turn, sid, went)
    return out


def _is(*powers):
    return lambda c: c in powers


def _displace_others(gv: dict, turn: int, sid: str, new) -> List[str]:
    """20.4: a space goes back "displacing any units that are there except those of the new
    controller", a third power's too."""
    there = sorted({_power(m) for m in _ms(gv) if m.get("space") == sid and m.get("kind") in ("unit", "leader") and _power(m)})
    return [x for q in there if q not in new
            for x in _displace(gv, turn, sid, q, _is(*(SPANISH if q in SPANISH else (q,))))]


def sign(gv: dict, turn: int) -> Tuple[dict, dict]:
    """The immediate effects but the card of reparations (it needs Spain's choice)."""
    from . import weddings as WED
    gv = dict(gv)
    gv["tm_markers"] = [dict(m) if isinstance(m, dict) else m for m in gv.get("tm_markers") or []]
    d = de._tm_board_def()
    rep: dict = {"displaced": [], "canaries": [], "returned": {"portugal": [], "spain": []}}
    gv["alcacovas_turn"] = turn
    # the war between them ends; the war at sea goes on (20.4)
    ms = _ms(gv)
    ms[:] = [m for m in ms if not (isinstance(m, dict) and m.get("kind") == "piece" and m.get("type") == "allied"
                                   and m.get("face") == "back" and m.get("space") in ("dip.portugal.spain", "dip.spain.portugal"))]
    if not any(isinstance(m, dict) and m.get("type") == "war_at_sea" for m in ms):
        ms.append({"kind": "piece", "type": "war_at_sea", "space": "dip.portugal.spain", "src": "alcacovas"})
        rep["war_at_sea"] = True
    # who is displaced, once every space has changed hands: none about to be given back is anybody's refuge (12.5)
    leaving = []
    # Portugal and the Beltranejos part ways
    b = _board(gv, turn)
    for sid in sorted(d["spaces"]):
        c = b.controller(sid)
        if c in ("beltranejos", "portugal"):
            q = "portugal" if c == "beltranejos" else "beltranejos"
            leaving.append(lambda sid=sid, q=q: _displace(gv, turn, sid, q, _is(q)))
    # Portugal out of the Canaries
    b = _board(gv, turn)
    for sid, sp in sorted(d["spaces"].items()):
        if sp.get("zone") == "Canarias" and b.controller(sid) == "portugal":
            de._tm_set_control(ms, d, sid, "castile")
            rep["canaries"].append(mv.place_name(sid))
            leaving.append(lambda sid=sid: _displace(gv, turn, sid, "portugal", _is("portugal")))
    # the home spaces each holds of the other go back
    b = _board(gv, turn)
    counted = {"portugal": 0, "spain": 0}
    for sid, sp in sorted(d["spaces"].items()):
        homes = set(b.homes(sid))
        c = b.controller(sid)
        if sp.get("home") == "portugal" and c in SPANISH:
            de._tm_set_control(ms, d, sid, "portugal")
            leaving.append(lambda sid=sid: _displace_others(gv, turn, sid, ("portugal",)))
            rep["returned"]["spain"].append(mv.place_name(sid))
            counted["spain"] += counts(gv, sid)
        elif c == "portugal" and homes & {"castile", "aragon"}:
            to = "aragon" if "aragon" in homes else "castile"
            de._tm_set_control(ms, d, sid, to)
            leaving.append(lambda sid=sid: _displace_others(gv, turn, sid, SPANISH))
            rep["returned"]["portugal"].append(mv.place_name(sid))
            counted["portugal"] += counts(gv, sid)
    for go in leaving:
        rep["displaced"] += go()
    diff = counted["spain"] - counted["portugal"]
    if diff:
        who = "spain" if diff > 0 else "portugal"
        de._tm_add_vp(gv, who, [{"type": "vp_alcacovas_1", "label": "Alcaçovas bonus (1 VP)", "vp": 1}
                                for _ in range(abs(diff))])
        rep["bonus"] = {"to": who, "vp": abs(diff)}
    # Portugal 3 VP, once
    tv = (gv.get("tm_vp") or {}).get("store") or {}
    if not any(isinstance(x, dict) and x.get("type") == "vp_alcacovas_3" for x in tv.get("portugal") or []):
        de._tm_add_vp(gv, "portugal", [{"type": "vp_alcacovas_3", "label": "Peace of Alcaçovas (3 VP)", "vp": 3}])
        rep["vp"] = 3
    # the wedding of Isabella and Afonso
    gv["peace_alcacovas"] = True
    # the sieges between them end: no enemy besieges (2.2, 15); the besiegers are displaced (12.5; the
    # owner's ruling of 26 Dec 2026, sieges.peace)
    from . import sieges as SG
    gv, ends = SG.peace(gv, turn, "portugal", "spain")
    if ends:
        rep["sieges"] = ends
    why = WED.problem(gv, "alcacovas", None, turn)
    if why is None:
        gv, _ = WED.apply(gv, "alcacovas", None, turn, lambda n: [])
        rep["wedding"] = True
    else:
        rep["wedding"] = why
    return gv, rep


def expire(gv: dict, turn: int) -> Optional[dict]:
    """The War at Sea the peace left, off once the obligation has expired (after
    the turn following the signing); None when nothing changes."""
    t = gv.get("alcacovas_turn")
    if t is None or turn <= int(t) + 1:
        return None
    ms = gv.get("tm_markers") or []
    kept = [m for m in ms if not (isinstance(m, dict) and m.get("type") == "war_at_sea" and m.get("src") == "alcacovas")]
    if len(kept) == len(ms):
        return None
    return dict(gv, tm_markers=kept)

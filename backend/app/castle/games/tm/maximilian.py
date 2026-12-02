"""TM: Maximilian's relief of a besieged Milan or Metz (20.7 step 1, TM-013 Emperor
Maximilian of Austria), on the server.

When the event is played and France besieges Milan and/or Metz, Maximilian (2-8)
arrives with eight independent regulars in each besieged city, and a relief field
battle is fought at once: the units inside join Maximilian's in the attack on the
French besiegers. The player executing the event (Spain when France plays it)
answers for Maximilian's side where a player must (combat cards); the independents'
losses are taken by the server. Then:

  - Maximilian's side wins (more hits): the French retreat as the losers of a
    field battle, the siege is broken, and every surviving independent stays in
    the city as its garrison;
  - equal hits: up to four independent units go (back) inside, the rest are removed;
  - fewer hits: the relief force is eliminated (those who were inside go back in).

Either way Maximilian leaves the map after the combat and is available at once
for the other besieged city (the executing player chose the order), then for a
French Foreign War (step 4). French leaders left without units are not captured
by independents: they go to the Turn Track (14 step 9).

Reconquering a French-held Milan or Metz (step 2) is still played by hand.
"""
import copy
from typing import List, Optional

from ... import deck_engine as de
from . import battle as B
from . import engagement as E
from . import moves as mv

CITIES = ("milan", "metz")
RELIEF_UNITS = 8
LEADER = "maximilian"
UNIT = "independent.reg.2-1"
IND = ["independent"]


def besieged_by_france(gv: dict) -> List[str]:
    """Milan and Metz under a French siege now."""
    return [c for c in CITIES if (E.sieges(gv).get(c) or {}).get("powers")
            and all(E.player_of(q) == "france" for q in E.sieges(gv)[c]["powers"])]


def executor(player: str) -> str:
    """France does not execute Maximilian against itself: Spain does (TM-013)."""
    return "spain" if player == "france" else player


def _ms(gv: dict) -> list:
    """The game's marker list itself, to add to (engagement._ms gives a filtered copy)."""
    gv.setdefault("tm_markers", [])
    return gv["tm_markers"]


def _without_leader(gv: dict) -> dict:
    gv = copy.deepcopy(gv)
    gv["tm_markers"] = [m for m in _ms(gv) if not (m.get("kind") == "leader" and m.get("id") == LEADER)]
    return gv


def _n(gv: dict, sid: str) -> int:
    return B.forces(gv, sid, IND)["total"]


def start(port, cities: List[str], player: str, war_after: Optional[str] = None) -> dict:
    """The relief battle in the first city; the others follow when it ends."""
    gv = port.gv()
    if E.state(gv):
        raise E.Refused(E.busy_text(E.state(gv)))
    sid, rest = cities[0], list(cities[1:])
    siege = E.sieges(gv)[sid]
    inside = _n(gv, sid)
    gv = _without_leader(gv)
    for _ in range(RELIEF_UNITS):
        _ms(gv).append({"kind": "unit", "space": sid, "ctype": UNIT, "v": 1})
    _ms(gv).append({"kind": "leader", "id": LEADER, "space": sid})
    dpow = [q for q in siege["powers"] if B.forces(gv, sid, [q])["total"] or B.forces(gv, sid, [q])["leaders"]]
    who = executor(player)
    st = {"id": int(((gv.get("tm_engagement") or {}).get("id") or 0)) + 1, "kind": "maximilian", "turn": port.turn(),
          "mover": who, "powers": IND, "from": sid, "to": sid, "picks": E.picks_of(gv, sid, IND),
          "maximilian": {"inside": inside, "next": rest, "war_after": war_after, "player": player},
          "battle": {"att": {"player": who, "powers": IND},
                     "def": {"players": B._players_of(dpow), "powers": dpow},
                     "strategic": False, "charge": {"att": False, "def": False}, "cards": {"att": [], "def": []},
                     "di": 0, "roll": None, "notes": []},
          "step": "b_resp", "waiting": list(port.players()), "pending": {"cards": sorted(B.RESP)}, "notes": []}
    port.save_gv(dict(gv, tm_engagement=st))
    port.log("tm_maximilian_relief_start", {"id": st["id"], "place": mv.place_name(sid), "player": who, "inside": inside,
                                            "attacker": B.forces(gv, sid, IND), "defender": B.forces(gv, sid, dpow)})
    return E._advance(port)


def leaders_off(port, st: dict, lose: str) -> None:
    """14 step 9: French leaders left with no unit after losing to independents go to the Turn Track."""
    if lose != "def":
        return
    gv = port.gv()
    lp = st["battle"]["def"]["powers"]
    left = B.forces(gv, st["to"], lp)
    if left["total"] == 0 and left["leaders"]:
        gv = E.relocate(gv, st["to"], "turn_track", [{"item": {"kind": "leader", "id": i}} for i in left["leaders"]])
        port.save_gv(dict(gv, tm_engagement=st))
        port.log("tm_maximilian_leaders_off", {"id": st["id"], "leaders": [
            (de._tm_board_def()["leaders"].get(i) or {}).get("name", i) for i in left["leaders"]]})


def after_battle(port, st: dict) -> dict:
    """In place of the retreats: the outcome of 20.7 step 1, Maximilian leaves the map."""
    mx = st["maximilian"]
    b = st["battle"]
    sid = st["to"]
    ah, dh = b["roll"]["att"]["hits"], b["roll"]["def"]["hits"]
    gv = _without_leader(port.gv())
    port.save_gv(dict(gv, tm_engagement=st))
    if ah > dh:
        mx["result"] = "won"
        mx["french_retreat"] = True
        port.log("tm_maximilian_relief", {"id": st["id"], "place": mv.place_name(sid), "result": "won", "garrison": _n(gv, sid)})
        return B._retreat(port, st)                 # the French retreat as losers; the siege is broken
    have = _n(gv, sid)
    keep = min(have, 4) if ah == dh else min(have, mx["inside"])
    if have > keep:
        out, left = [], have - keep
        for p in E.picks_of(gv, sid, IND):
            if p.get("cls") and left:
                k = min(p["n"], left)
                out.append({"cls": p["cls"], "n": k})
                left -= k
        gv = E.remove_units(gv, sid, out)
    mx["result"] = "tie" if ah == dh else "lost"
    port.save_gv(dict(gv, tm_engagement=st))
    port.log("tm_maximilian_relief", {"id": st["id"], "place": mv.place_name(sid), "result": mx["result"],
                                      "garrison": keep, "removed": have - keep})
    return end(port, st)


def end(port, st: dict) -> dict:
    """The battle is over: the siege broken if the French are gone; the next city, or
    Maximilian to France's Foreign War (step 4)."""
    mx = st["maximilian"]
    sid = st["to"]
    gv = port.gv()
    if not any(B.forces(gv, sid, [q])["total"] for q in st["battle"]["def"]["powers"]):
        s = dict(E.sieges(gv))
        if s.pop(sid, None) is not None:
            gv = dict(gv, tm_sieges=s)
    st["step"], st["waiting"], st["pending"] = "done", [], None
    port.save_gv(dict(gv, tm_engagement=st))
    port.log("tm_engage_end", {"id": st["id"], "result": f"Maximilian's relief of {mv.place_name(sid)}: {mx.get('result')}"})
    rest = [c for c in mx.get("next") or [] if c in besieged_by_france(port.gv())]
    if rest:
        gv = port.gv()
        gv.pop("tm_engagement", None)
        port.save_gv(gv)
        return start(port, rest, mx["player"], mx.get("war_after"))
    if mx.get("war_after"):
        gv = port.gv()
        _ms(gv).append({"kind": "leader", "id": LEADER, "space": mx["war_after"]})
        port.save_gv(gv)
        port.log("tm_maximilian_to_war", {"war": mv.place_name(mx["war_after"])})
    return port.gv().get("tm_engagement")

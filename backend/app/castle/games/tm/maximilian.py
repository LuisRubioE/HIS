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

Step 2, reconquering a French-held Milan or Metz: Maximilian and eight independent
regulars go to the city the executing player chose and attack at once, one round;
the round is repeated at the start of every later impulse of the player who played
the event (a pass too; deck_engine.tm_impulse_note) until either side has no unit
there. A round is a field battle; with four French units or fewer France may take
refuge inside instead, and then, as once the city is besieged by him, it is an
assault (no requirement: 15 exempts Maximilian's forces). Maximilian beaten in the
field, or left without enough units to besiege, leaves with his whole formation;
the city taken (by an assault, even when no French unit is left in it: 15.1)
keeps his surviving independents as its garrison and he leaves. gv["tm_maximilian"] holds the campaign.
"""
import copy
from typing import List, Optional

from ... import deck_engine as de
from . import battle as B
from . import engagement as E
from . import moves as mv
from . import sieges as SG

CITIES = ("milan", "metz")
RELIEF_UNITS = 8
LEADER = "maximilian"
UNIT = "independent.reg.2-1"
IND = ["independent"]


def besieged_by_france(gv: dict) -> List[str]:
    """Milan and Metz under a French siege now."""
    from .treaties import maximilian_cities
    return [c for c in maximilian_cities(gv) if (SG.siege_of(gv, c, "france") or {}).get("powers")]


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
    siege = SG.siege_of(gv, sid, "france")
    inside = _n(gv, sid)
    gv = _without_leader(gv)
    for _ in range(RELIEF_UNITS):
        _ms(gv).append({"kind": "unit", "space": sid, "ctype": UNIT, "v": 1})
    _ms(gv).append({"kind": "leader", "id": LEADER, "space": sid})
    dpow = [q for q in siege["powers"] if B.forces(gv, sid, [q])["total"] or B.forces(gv, sid, [q])["leaders"]]
    # "the units inside those cities join in the attack": independents, or the units of the
    # power holding the city when it is not independent (a Spanish or Portuguese Milan)
    around = SG.outside_powers(E.sieges(gv)[sid])                 # another besieger is not inside
    att = IND + [q for q in E.land_at(gv, sid) if q not in IND and q not in dpow and q not in around]
    who = executor(player)
    st = {"id": int(((gv.get("tm_engagement") or {}).get("id") or 0)) + 1, "kind": "maximilian", "turn": port.turn(),
          "mover": who, "powers": att, "from": sid, "to": sid, "picks": E.picks_of(gv, sid, att),
          "maximilian": {"inside": inside, "next": rest, "war_after": war_after, "player": player},
          "battle": {"att": {"player": who, "powers": att},
                     "def": {"players": B._players_of(gv, dpow), "powers": dpow},
                     "strategic": False, "charge": {"att": False, "def": False}, "cards": {"att": [], "def": []},
                     "di": 0, "roll": None, "notes": []},
          "step": "b_resp", "waiting": list(port.players()), "pending": {"cards": sorted(B.RESP)}, "notes": []}
    port.save_gv(dict(gv, tm_engagement=st))
    port.log("tm_maximilian_relief_start", {"id": st["id"], "place": mv.place_name(sid), "player": who, "inside": inside,
                                            "attacker": B.forces(gv, sid, att), "defender": B.forces(gv, sid, dpow),
                                            "with": [mv.power_name(q) for q in att if q not in IND]})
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
    if mx.get("mode") == "reconquer":
        return _reconquer_after_battle(port, st)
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
    extra: list = []
    if have > keep:
        out, left = [], have - keep
        for p in E.picks_of(gv, sid, IND):
            if p.get("cls") and left:
                k = min(p["n"], left)
                out.append({"cls": p["cls"], "n": k})
                left -= k
        gv, extra = E.remove_units(gv, sid, out)
        keep -= sum(x["n"] for x in extra)
    mx["result"] = "tie" if ah == dh else "lost"
    port.save_gv(dict(gv, tm_engagement=st))
    port.log("tm_maximilian_relief", {"id": st["id"], "place": mv.place_name(sid), "result": mx["result"],
                                      "garrison": keep, "removed": have - keep, **({"extra": E.short_note(extra)} if extra else {})})
    return end(port, st)


def end(port, st: dict) -> dict:
    """The battle is over: the siege broken if the French are gone; the next city, or
    Maximilian to France's Foreign War (step 4)."""
    mx = st["maximilian"]
    if mx.get("mode") == "reconquer":
        return _reconquer_after_retreat(port, st)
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
    if port.gv().get("tm_maximilian_next"):          # step 2 waits for the relief (20.7)
        gv = port.gv()
        nxt = gv.pop("tm_maximilian_next")
        gv.pop("tm_engagement", None)
        port.save_gv(gv)
        return reconquer_start(port, nxt["city"], nxt["player"], nxt.get("war_after"))
    _to_war(port, mx.get("war_after"))
    return port.gv().get("tm_engagement")


# ── step 2: reconquering a French-held Milan or Metz ────────────────────────────

def french_held(gv: dict, turn: int) -> List[str]:
    from .treaties import maximilian_cities
    b = E.board(gv, turn)
    return [c for c in maximilian_cities(gv) if E.power_player(gv, b.controller(c)) == "france"]


def campaign(gv: dict) -> Optional[dict]:
    c = gv.get("tm_maximilian")
    return c if isinstance(c, dict) and c.get("city") else None


def _french(gv: dict, sid: str) -> List[str]:
    return [q for q in E.land_at(gv, sid) if E.power_player(gv, q) == "france"]


def _french_n(gv: dict, sid: str) -> int:
    return B.forces(gv, sid, _french(gv, sid))["total"]


def reconquer_start(port, city: str, player: str, war_after: Optional[str] = None) -> Optional[dict]:
    """Maximilian's formation attacks the French-held city (one round, at once).
    war_after: France's Foreign War he goes to if that round ends his attack (step 4)."""
    gv = _without_leader(port.gv())
    for _ in range(RELIEF_UNITS):
        _ms(gv).append({"kind": "unit", "space": city, "ctype": UNIT, "v": 1})
    _ms(gv).append({"kind": "leader", "id": LEADER, "space": city})
    gv["tm_maximilian"] = {"city": city, "player": player, "executor": executor(player), "since_turn": port.turn(),
                           **({"war_after": war_after} if war_after else {})}
    port.save_gv(gv)
    port.log("tm_maximilian_reconquer_start", {"place": mv.place_name(city), "player": executor(player),
                                               "french": _french_n(gv, city)})
    return round_(port)


def _finish(port, result: str, take: bool = False) -> None:
    """The campaign is over, Maximilian leaves the map. taken: the city is his
    independents' (take: control set here; an assault set it already); beaten or
    too_few: his whole formation goes with him."""
    gv = _without_leader(port.gv())
    war = (campaign(gv) or {}).get("war_after")
    sid = (campaign(gv) or {}).get("city")
    if sid and take:
        de._tm_set_control(_ms(gv), de._tm_board_def(), sid, "independent")
    if sid and result in ("beaten", "too_few"):
        gv["tm_markers"] = [m for m in _ms(gv) if not (m.get("space") == sid and m.get("kind") == "unit" and E._power(m) in IND)]
    s = dict(E.sieges(gv))
    if sid in s and s[sid].get("powers") == IND:
        s.pop(sid)
        gv["tm_sieges"] = s
    gv.pop("tm_maximilian", None)
    port.save_gv(gv)
    port.log("tm_maximilian_reconquer_end", {"place": mv.place_name(sid) if sid else None, "result": result,
                                             "garrison": _n(gv, sid) if sid and result == "taken" else 0})
    _to_war(port, war)


def _to_war(port, war: Optional[str]) -> None:
    """20.7 step 4: not (or no longer) besieging Milan or Metz, he joins France's active Foreign War."""
    from .foreign_war import independents_left
    if not war or not independents_left(port.gv(), war):
        return
    gv = port.gv()
    _ms(gv).append({"kind": "leader", "id": LEADER, "space": war})
    port.save_gv(gv)
    port.log("tm_maximilian_to_war", {"war": mv.place_name(war)})


def round_(port) -> Optional[dict]:
    """One round of Maximilian's attack on the city."""
    gv = port.gv()
    c = campaign(gv)
    if not c:
        return None
    if E.state(gv):
        gv["tm_maximilian"] = dict(c, due=True)          # after the battle being fought (engagement._advance)
        port.save_gv(gv)
        return E.state(gv)
    if c.get("due"):
        gv["tm_maximilian"] = {k: v for k, v in c.items() if k != "due"}
        port.save_gv(gv)
    if c.get("war_after"):               # step 4 belongs to the event: only its own round sends him to the war
        c = {k: v for k, v in c.items() if k != "due" and (k != "war_after" or not c.get("begun"))}
        gv["tm_maximilian"] = c = dict(c, begun=True)
        port.save_gv(gv)
    sid = c["city"]
    if _n(gv, sid) == 0:
        _finish(port, "too_few")
        return None
    nf = _french_n(gv, sid)
    siege = E.sieges(gv).get(sid)
    if nf == 0 or (siege and siege.get("powers") == IND):
        # an empty French city is still taken only by a successful assault (15.1 steps 3 and 9)
        return _assault(port, c)
    if nf <= 4:
        st = {"id": int(((gv.get("tm_engagement") or {}).get("id") or 0)) + 1, "kind": "maximilian", "turn": port.turn(),
              "mover": c["executor"], "powers": IND, "from": sid, "to": sid, "picks": E.picks_of(gv, sid, IND),
              "maximilian": {"mode": "reconquer"}, "step": "m_refuge", "waiting": ["france"],
              "pending": {"ask": "m_refuge", "n": nf}, "notes": []}
        port.save_gv(dict(gv, tm_engagement=st))
        return E._advance(port)
    return _field(port, c)


def _field(port, c: dict) -> dict:
    gv = port.gv()
    sid = c["city"]
    dpow = _french(gv, sid)
    st = {"id": int(((gv.get("tm_engagement") or {}).get("id") or 0)) + 1, "kind": "maximilian", "turn": port.turn(),
          "mover": c["executor"], "powers": IND, "from": sid, "to": sid, "picks": E.picks_of(gv, sid, IND),
          "maximilian": {"mode": "reconquer", "player": c["player"]},
          "battle": {"att": {"player": c["executor"], "powers": IND},
                     "def": {"players": B._players_of(gv, dpow), "powers": dpow},
                     "strategic": False, "charge": {"att": False, "def": False}, "cards": {"att": [], "def": []},
                     "di": 0, "roll": None, "notes": []},
          "step": "b_resp", "waiting": list(port.players()), "pending": {"cards": sorted(B.RESP)}, "notes": []}
    port.save_gv(dict(gv, tm_engagement=st))
    port.log("tm_maximilian_round", {"place": mv.place_name(sid), "kind": "field battle",
                                     "attacker": _n(gv, sid), "defender": _french_n(gv, sid)})
    return E._advance(port)


def _assault(port, c: dict) -> dict:
    from . import assault as A
    gv = port.gv()
    sid = c["city"]
    port.log("tm_maximilian_round", {"place": mv.place_name(sid), "kind": "assault",
                                     "attacker": _n(gv, sid), "defender": _french_n(gv, sid)})
    return A.start(port, sid, E.picks_of(gv, sid, IND), c["executor"], waived="Maximilian's forces (15, 20.7)",
                   extra={"maximilian": {"mode": "reconquer"}})


def answer(port, st: dict, player: str, action: str, data: dict) -> dict:
    """France's choice with four units or fewer: take refuge inside (an assault at once) or fight in the field."""
    if st.get("step") != "m_refuge" or player != "france" or action not in ("refuge", "field"):
        raise E.Refused("Choose to take refuge inside or to fight in the field")
    gv = port.gv()
    c = campaign(gv)
    sid = st["to"]
    st["step"], st["waiting"], st["pending"] = "done", [], None
    port.log("tm_maximilian_refuge", {"place": mv.place_name(sid), "refuge": action == "refuge"})
    if action == "refuge":
        gv = SG.record(gv, sid, c["executor"], IND, "france", _french(gv, sid), port.turn(), E._impulses(port, c["executor"]))
    port.save_gv(dict(gv, tm_engagement=st))
    return (_assault(port, c) if action == "refuge" else _field(port, c)) or st


def _reconquer_after_battle(port, st: dict) -> dict:
    """Field battle: Maximilian beaten (or equal hits) leaves with his whole formation;
    winning, the French retreat as losers (into the city, four at most, if they wish)."""
    b = st["battle"]
    ah, dh = b["roll"]["att"]["hits"], b["roll"]["def"]["hits"]
    if ah > dh:
        st["maximilian"]["french_retreat"] = True
        return B._retreat(port, st)
    port.save_gv(dict(port.gv(), tm_engagement=st))
    _finish(port, "beaten")
    st["step"], st["waiting"], st["pending"] = "done", [], None
    port.save_gv(dict(port.gv(), tm_engagement=st))
    port.log("tm_engage_end", {"id": st["id"], "result": "Maximilian is beaten and leaves"})
    return st


def _reconquer_after_retreat(port, st: dict) -> dict:
    """After the French retreat: the city empty of French is his; those inside under
    siege if he still outnumbers them; else he cannot besiege it and leaves."""
    gv = port.gv()
    sid = st["to"]
    inside = _french_n(gv, sid)
    st["step"], st["waiting"], st["pending"] = "done", [], None
    port.save_gv(dict(gv, tm_engagement=st))
    if inside == 0:
        port.log("tm_maximilian_siege", {"place": mv.place_name(sid), "inside": 0, "outside": _n(gv, sid)})   # he assaults it next
    elif _n(gv, sid) > inside:
        port.log("tm_maximilian_siege", {"place": mv.place_name(sid), "inside": inside, "outside": _n(gv, sid)})
    else:
        _finish(port, "too_few")
    port.log("tm_engage_end", {"id": st["id"], "result": "Maximilian's round is over"})
    return port.gv().get("tm_engagement") or st


def after_assault(port, st: dict, success: bool) -> None:
    """An assault round: the city taken ends it; failing, he stays only while he outnumbers those inside."""
    gv = port.gv()
    sid = st["to"]
    if success:
        _finish(port, "taken")
    elif _n(gv, sid) <= _french_n(gv, sid):
        _finish(port, "too_few")


def on_impulse(port, faction: str) -> None:
    """A new impulse of the player who played the event: another round (20.7 step 2)."""
    c = campaign(port.gv())
    if c and c.get("player") == faction:
        round_(port)

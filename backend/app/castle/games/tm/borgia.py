"""TM-120 Cesare Borgia, Condottiere with Alexander VI (21.7): the Muslim controls the Papacy.

  "If Alexander VI is the Pope, the Papacy is inactive (i.e., the Muslim player
  won the most recent Diplomatic Status check), and the Muslim player plays the
  Cesare Borgia, Condottiere card event, then the Muslim player gains control
  over the Papacy (and Borgia) as a limited major power."

The state is game_variables.tm_papal_muslim ({"turn"}), with tm_borgia_by
"muslim". While it lasts (rules.txt 21.7):

  * the Muslim player moves Borgia and the Papal units (engagement.mover_player,
    minor_player), though the Papacy is allied to no Muslim power;
  * the Papal units are at war with every power on the map, the Muslims
    included (spring._at_war); At War markers in the Papacy column remind it;
  * Muslim units may not attack Papal units nor enter Papal-controlled spaces
    (a movecheck warning);
  * Papal units control spaces with their own markers (the assault's control
    goes to the power that took it), and assault fortified ports without the
    naval requirements (assault.requirements);
  * Winter of Turn 4: a Papal regular as a reinforcement in Rome (upkeep);
    Turn 5: spring deployment from Rome (spring.deploy_powers);
  * the Papal Bull is the Muslim's (deck_engine's deal).

It ends when Alexander VI dies (Julius II, TM-039) or when the Muslim loses the
Papacy by the Roman Curia (TM-089): the Muslim gains 1 VP for every key,
strategic or fortified space (or fortress) with a Papal control marker in
Italy (Nice is in its zone), Sardinia, Corsica or Sicily, the Papal home
spaces excepted; Papal units outside the Papal home spaces are displaced; the
Papal control markers come off, each space back to its home power, and an
inactive minor that regains one gets back the units it started the game with
there.

CASTLE's readings, where the rules are silent:
  * "the Papacy is inactive" is read from the board (no Christian ally), as the
    rules equate it with the Muslim's win of the last check;
  * the card's own placement (Borgia and four militia in a space of yours in
    Italy) gives way to 21.7's (Borgia and seven Papal regulars in Rome,
    Ravenna or Ancona);
  * the Roman Curia takes the Papacy from the Muslim when its status check is
    won by a Christian player; the At War reminders come off when it ends;
  * when the regime ends with Alexander VI still Pope, Borgia stays the
    Muslim's leader until the Card Draw Phase removes him (or not, 21.7).
"""
from typing import Dict, List, Optional

from ... import deck_engine as de
from . import engagement as E
from . import moves as mv

REGIME = "tm_papal_muslim"
POPE = "alexander_vi"
PAPAL_BULL = "TM-130"
REG = "papacy.reg.2-1"
SEAT = ("rome", "ravenna", "ancona")
VP_ZONES = ("Italy", "Sardinia", "Corsica", "Sicily")
CHRISTIAN = ("spain", "france", "portugal")


def active(gv) -> bool:
    return bool((gv or {}).get(REGIME))


def papal_player(gv) -> Optional[str]:
    """Who commands the Papal units: the Muslim in the regime, else the Christian ally."""
    if active(gv):
        return "muslim"
    a = (gv or {}).get("papacy_ally")
    return a if a in CHRISTIAN else None


def can_take(gv) -> Optional[str]:
    """None if the Muslim's Borgia takes the Papacy now; else why not."""
    if (gv or {}).get("current_pope") != POPE:
        return "Alexander VI is not the Pope"
    if (gv or {}).get("papacy_ally") in CHRISTIAN:
        return "the Papacy is not inactive"
    if active(gv):
        return "the Muslim already controls the Papacy"
    return None


def _homes() -> List[str]:
    return [s for s, sp in de._tm_board_def()["spaces"].items() if sp.get("home") == "papacy"]


def take(gv, turn: int) -> Dict:
    """In place: the Papal regulars off the map, Borgia and seven Papal regulars in Rome, else
    Ravenna, else Ancona (the first still the Papacy's; if none, Ancona's units displaced)."""
    from .events import displace
    ms = gv.setdefault("tm_markers", [])
    gone = sum(int(m.get("v") or 1) for m in ms if isinstance(m, dict) and m.get("ctype") == REG)
    ms[:] = [m for m in ms if not (isinstance(m, dict) and (m.get("ctype") == REG
                                                             or (m.get("kind") == "leader" and m.get("id") == "borgia")))]
    b = E.board(gv, turn)
    where = next((s for s in SEAT if b.controller(s) == "papacy"), None)
    rep = {"removed": gone, "displaced": []}
    if where is None:
        where = "ancona"
        here = sorted({E._power(m) for m in ms if isinstance(m, dict) and m.get("space") == where and m.get("kind") in ("unit", "leader")})
        if here:
            rep["displaced"] = displace(gv, turn, where, here)
        de._tm_set_control(gv["tm_markers"], de._tm_board_def(), where, "papacy")
        ms = gv["tm_markers"]
    ms.append({"kind": "leader", "id": "borgia", "space": where})
    for v in (2, 2, 2, 1):
        ms.append({"kind": "unit", "space": where, "ctype": REG, "v": v})
    from . import diplomacy as DIP
    for q in CHRISTIAN:
        DIP._set_relation(gv, q, "papacy", "war")
    gv[REGIME] = {"turn": turn}
    gv["tm_borgia_by"] = "muslim"
    rep["space"] = where
    rep["place"] = mv.place_name(where)
    return rep


def _vp_space(gv, sid: str) -> bool:
    return de.tm_space_type(gv, sid) in ("key", "strategic", "fortified") or any(
        m.get("kind") == "status" and m.get("type") == "fortress" and m.get("space") == sid for m in E._ms(gv))


def end(gv, turn: int, why: str) -> Dict:
    """In place: the end of the Muslim's Papacy (Alexander VI dies, or the Roman Curia)."""
    from .events import displace
    from . import diplomacy as DIP
    d = de._tm_board_def()
    homes = set(_homes())
    b = E.board(gv, turn)
    held = [s for s, sp in d["spaces"].items() if s not in homes and sp.get("zone") in VP_ZONES
            and b.controller(s) == "papacy" and _vp_space(gv, s)]
    rep = {"why": why, "vp": len(held), "vp_spaces": [mv.place_name(s) for s in held], "displaced": [], "returned": [], "restored": []}
    if held:
        de._tm_add_vp(gv, "muslim", [{"type": "vp_borgia_papacy", "label": f"Papal spaces when the Muslim's Papacy ended (Turn {turn})",
                                      "vp": len(held)}])
    ms = gv["tm_markers"]
    initial = [m for m in d.get("initial") or [] if isinstance(m, dict) and m.get("kind") == "unit"]
    for m in [m for m in ms if isinstance(m, dict) and m.get("kind") == "control" and m.get("power") == "papacy"]:
        s = m.get("space")
        if s in homes:
            continue
        home = (d["spaces"].get(s) or {}).get("home") or "independent"
        ally = DIP.minors(gv)[home].get("control") if home in DIP.MINORS else None
        de._tm_set_control(ms, d, s, ally or home)            # an active minor's space: its ally's marker (9.1, 21.2)
        rep["returned"].append(mv.place_name(s))
        if home in DIP.MINORS and not ally \
                and not (home == "naples" and gv.get("naples_dissolved")):      # an inactive minor
            back = [dict(u) for u in initial if u.get("space") == s and E._power(u) == home]
            if back:
                ms.extend(back)
                n = sum(int(u.get("v") or 1) for u in back)
                rep["restored"].append(f"{n} {(d['powers'].get(home) or {}).get('name', home)} unit(s) in {mv.place_name(s)}")
    # the Papal units, once the markers are off: to the Papal home spaces, not to a space they lose
    for s in sorted({m.get("space") for m in E._ms(gv) if m.get("kind") == "unit" and E._power(m) == "papacy"} - homes - {None}):
        rep["displaced"] += displace(gv, turn, s, ["papacy"])
    for q in CHRISTIAN:
        if DIP.relation(gv, q, "papacy") == "war":
            DIP._set_relation(gv, q, "papacy", None)
    gv.pop(REGIME, None)
    return rep


def add_regulars(ms: list, where: str, n: int) -> int:
    """n strength of Papal regulars at where, within the six two-faced counters (5.3: what
    the pool has, no more; 17.1: a 1-face counter there turned to its 2 face first).
    When every counter is on the map, two 1-face counters sharing a space become one 2-face
    and the freed counter serves. The strength added. The audit of 16 Dec 2026 found seven
    of them on the map."""
    added = 0
    for m in ms:
        if n <= 0:
            break
        if isinstance(m, dict) and m.get("ctype") == REG and m.get("space") == where and int(m.get("v") or 1) == 1:
            m["v"] = 2
            n -= 1
            added += 1
    left = int((de._tm_board_def()["catalog"].get(REG) or {}).get("count") or 0) \
        - sum(1 for m in ms if isinstance(m, dict) and m.get("ctype") == REG)
    while n > 0:
        if left <= 0:
            # 17.1: two 1-face counters in one space become one 2-face, which frees the other
            # (the moderator's ruling of 16 Dec 2026); none to merge: no more strength
            ones = {}
            for m in ms:
                if isinstance(m, dict) and m.get("ctype") == REG and int(m.get("v") or 1) == 1:
                    ones.setdefault(m.get("space"), []).append(m)
            pair = next((v for k, v in sorted(ones.items(), key=lambda kv: str(kv[0])) if len(v) >= 2), None)
            if not pair:
                break
            pair[0]["v"] = 2
            ms.remove(pair[1])
            left += 1
            continue
        v = 2 if n >= 2 else 1
        ms.append({"kind": "unit", "space": where, "ctype": REG, "v": v})
        n -= v
        added += v
        left -= 1
    return added


def winter_reinforcement(gv, turn: int, ms: list) -> Optional[str]:
    """Winter of Turn 4 (only): a Papal regular in Rome, in place on ms. What the journal says, or None."""
    if not active(gv) or turn != 4:
        return None
    b = E.board(dict(gv, tm_markers=ms), turn)
    if b.controller("rome") != "papacy":
        return "no Papal reinforcement: Rome is not the Papacy's"
    if not add_regulars(ms, "rome", 1):
        return "no Papal reinforcement: every Papal regular counter is on the map (5.3)"
    return "a Papal regular in Rome (21.7, Winter of Turn 4); the Papal units go back to fortified spaces as a major power's"

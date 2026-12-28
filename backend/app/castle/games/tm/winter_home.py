"""TM Winter 18.5: land units return to fortified spaces, on the server.

Each player's land units, stack by stack (a place and a power):
  * in a home key of their power that the power controls: they stay; nothing
    else in this step may stay without a reason;
  * in a fortified space their power controls (not a home key): they may stay,
    at most four land units in the space; the excess, and any that wish, go to a
    controlled home key (1. Stacking Violations);
  * anywhere else (unfortified, or fortified and not their power's): they go to
    a controlled home key, or to the nearest fortified space their power
    controls if that leaves at most four land units there (2. Return Units). A
    stack may split; equidistant nearest spaces are all open.
  Where units may stay all the same: one land unit in a controlled strategic
  space; the Canary Islands, controlled or not; Atella and L'Aquila after Death
  of Ferrante of Naples, Otranto after the Ottomans take it (exception 6: one
  formation of a single leader there, or up to four units).
  Units with nowhere to go (no controlled home key, 1. Enemy-Controlled Key) are
  eliminated.

Attrition: units moving between the same two spaces are one stack. With no open
path from where it stands to where it goes (every space on it but the first
friendly-controlled, own or allied, and free of Unrest; Sea Zones always open,
enemy units ignored) the stack loses half its units, rounded up, the owner's
choice. Leaders never suffer attrition.

Army leaders: in a space their units leave empty, they go with one of those
stacks or to a controlled home key; a leader alone may always go home.

National exceptions (2 to 5): Castile and Aragon each return to their own spaces,
but Castilian units may use the Aragonese home spaces in Sicily and Sardinia,
units with Ferdinand or the Great Captain the other crown's home spaces, and
either any fortified space the Spanish player holds that is a home space of
neither. North African units go to North African spaces, Nasrid units to Nasrid
ones, North African units with a Nasrid leader to Nasrid ones too. French units
to Catalan fortified spaces in the Principality (Barcelona: one formation);
Catalan units to Gerona, Palamós and Tarragona under French control and fortified,
to French spaces in Roussillon, to French home spaces only with Anjou. Portuguese
units to fortified Beltranejos home spaces (a key: one formation), never after
Alcaçovas; Beltranejos units never to Portuguese spaces.

CASTLE's readings, where the rules are silent:
  * "nearest" counts moves along roads and passes and, by the owner's ruling of
    4 Dec 2026, the sea too: each Sea Zone traversed is one step, as in 9.2
    (port, Sea Zone, port: one step);
  * a full nearest space (more than four with the newcomers) is not replaced by
    the next one: the units go to a home key;
  * minor power units are "treated just like units ... of the major power" (21.3): its home
    keys and fortified and strategic spaces are theirs, and also those of their minor; a
    minor's home space under its ally's control marker is the minor's; the Papal units never leave the Papal
    home spaces (21.7): Rome, Ravenna's one unit, and Ravenna without limit while the
    Muslim holds Rome;
  * the four land units are counted over all the player's land units in the space, but the
    one formation of the French in Barcelona and of the Portuguese in a Beltranejos key, over
    theirs alone;
  * Morisco units never go home (20.1): only those of a besieging formation move, to the
    nearest fortified space of theirs, or another when they have none (winter.besiegers_home);
  * the strategic space's one unit, and exceptions 4 and 5's "winter in strategic
    spaces controlled by the other", allow units to stay, not to move there;
  * Atella and L'Aquila, "as if they were home keys only for purposes of eligibility for the return of
    units" (21.7), also take in one formation of a single leader, or four units, from anywhere; Otranto
    only lets units stay;
  * a space the particular rules close to a unit or a leader (20.1, 20.5, 20.8, 21.8: spring.no_entry, the
    test of moves and the Spring Deployment) is not one it returns to;
  * a leader alone in a fortified space its power controls may stay.
"""
import copy
from collections import deque
from typing import Dict, List, Optional, Tuple

from ... import deck_engine as de
from . import engagement as E
from . import movecheck as C
from . import moves as mv
from . import spring as SP

SPANISH = ("castile", "aragon")
OTHER_CROWN = {"castile": "aragon", "aragon": "castile"}
CROWN_LEADERS = ("ferdinand", "gran_capitan")
NASRID_LEADERS = ("muley_hacen", "el_zagal", "boabdil")
CATALAN_ARAGON = ("gerona", "palamos", "tarragona")
SPECIAL = {"atella": (("castile", "aragon"), "naples_dissolved"),
           "l_aquila": (("france",), "naples_dissolved"),
           "otranto": (("north_africa",), "otranto_seized")}
RETURN_KEYS = ("atella", "l_aquila")       # 21.7: like home keys for the return of units
LIMIT = 4
# the default losses to attrition: the cheapest first
LOSS_ORDER = ("inf|M", "inf|R", "reg|", "order|", "cav|", "art|")


class Refused(Exception):
    pass


def _d():
    return de._tm_board_def()


def _sp(sid: str) -> dict:
    return _d()["spaces"].get(sid) or {}


# ── who may stand where ──────────────────────────────────────────────────────

# 20.2: the Ottoman regulars are the North African power's reinforcements ("the same color
# as the North African units"), and 22.1 makes the exiled Nasrids North African after the
# surrender: they winter where the North Africans do
_as_power = de._tm_winter_power


def _ctrl(b, sid):
    return b.controller(sid)


def _is_key(gv, sid) -> bool:
    """A key; and Paris, "the same characteristics as a French home key" (21.7 Paris and
    French Keys; the moderator's ruling of 17 Dec 2026), though the map draws it as a box; and Tui (20.4)."""
    return de._tm_is_key(sid, gv)


def _home(gv, sid, power) -> bool:
    return _as_power(power, gv) in de._tm_homes(sid, gv)


def _holds(gv, b, sid: str, power: str) -> bool:
    """The power controls sid. A minor's home space under its ally's control marker is
    still the minor's (an activated minor's spaces carry its ally's markers: minors.apply);
    the Papacy review of 16 Dec 2026 found the Papal units in Rome sent to the ally's keys."""
    c = _ctrl(b, sid)
    power = _as_power(power, gv)
    if c == power:
        return True
    if c and E.player_of(power) is None and _home(gv, sid, power):
        ally = E.power_player(gv, power)
        return bool(ally) and b.player_of(c) == ally
    return False


def _sides(gv, power: str) -> List[str]:
    """The powers whose spaces serve these units: their own and, for an active minor's, its major's,
    "just like units ... of the major power" (21.3); not the Papacy's, which has its own (21.7)."""
    p = _as_power(power, gv)
    if p == "papacy" or E.player_of(p) is not None or not E.power_player(gv, p):
        return [p]
    m = E.major_of(gv, p)
    if m == p:
        from .minors import MAIN_POWER
        m = MAIN_POWER[E.power_player(gv, p)]
    return [p] + (list(SPANISH) if m == "spain" else [m])


def _as_major(gv, power: str) -> str:
    """The power an exception of 18.5 names: a minor's units are its major's (21.3), of neither crown for Spain."""
    qs = _sides(gv, power)
    return qs[0] if len(qs) == 1 else qs[1] if len(qs) == 2 else "spain"


def _own_key(gv, sid: str, power: str) -> bool:
    return _is_key(gv, sid) and any(_home(gv, sid, q) for q in _sides(gv, power))


def _rome_lost(gv, b) -> bool:
    """21.7: Rome held by the Muslim player in the Winter: Papal units winter in Ravenna without limit."""
    return b.player_of(_ctrl(b, "rome")) == "muslim" and _holds(gv, b, "ravenna", "papacy")


def home_keys(gv, turn, power: str) -> List[str]:
    """1: the keys a power's units may return to: its own controlled home keys; a
    minor's units also their major power's (_sides), but the
    Papacy's, which never leave the Papal home spaces (21.7, the Papacy addendum)."""
    b = E.board(gv, turn)
    out = {s for s, sp in _d()["spaces"].items() if _is_key(gv, s) and b.in_play(s)
           and _home(gv, s, power) and _holds(gv, b, s, power)}
    if power == "papacy":
        if _rome_lost(gv, b):
            out.add("ravenna")
        return sorted(out)
    for q in _sides(gv, power)[1:]:                 # a minor: its major's keys too
        out |= {s for s, sp in _d()["spaces"].items() if _is_key(gv, s) and b.in_play(s)
                and _home(gv, s, q) and _ctrl(b, s) == q}
    return sorted(out)


def _player_powers(player: str) -> List[str]:
    return {"spain": ["castile", "aragon"], "muslim": ["north_africa", "nasrid"],
            "portugal": ["portugal", "beltranejos"], "france": ["france", "catalonia"]}.get(player, [])


def own_space(gv, turn, power: str, sid: str, leaders: Tuple[str, ...] = ()) -> Tuple[bool, Optional[str]]:
    """Whether sid counts as a space 'controlled by the power' for its units this
    winter, and the leader exception it needs (None: none)."""
    b = E.board(gv, turn)
    c = _ctrl(b, sid)
    sp = _sp(sid)
    power = _as_power(power, gv)
    if not c or not b.in_play(sid) or (sp.get("zone") == "Canarias" and E.barred(gv, power, sid)):      # 21.8
        return False, None
    if len(_sides(gv, power)) > 1 and not _holds(gv, b, sid, power):      # a minor's: as its major's units (21.3)
        got = [own_space(gv, turn, q, sid, leaders) for q in _sides(gv, power)[1:]]
        return next((x for x in got if x[0] and not x[1]), None) or next((x for x in got if x[0]), got[0])
    if _holds(gv, b, sid, power):
        if power == "catalonia" and _home(gv, sid, "france") and sp.get("zone") != "Ros":
            return False, None
        return True, None
    if power in SPANISH:
        if c == "spain":                                           # 2 c)
            return True, None
        if c == OTHER_CROWN[power]:
            if power == "castile" and sp.get("zone") in ("Sicily", "Sardinia") and _home(gv, sid, "aragon"):
                return True, None                                  # 2 a)
            if _home(gv, sid, c):
                ok = any(l in CROWN_LEADERS for l in leaders)      # 2 b)
                return ok, "crown"
            return False, None
    if power == "north_africa" and c == "nasrid":                  # 3
        return any(l in NASRID_LEADERS for l in leaders), "nasrid"
    if power == "france" and c == "catalonia" and _home(gv, sid, "catalonia"):
        return True, None                                          # 4
    if power == "catalonia" and c == "france":
        if sid in CATALAN_ARAGON or sp.get("zone") == "Ros":
            return True, None
        if _home(gv, sid, "france"):
            return "anjou" in leaders, "anjou"
        return False, None
    if power == "portugal" and c == "beltranejos" and _home(gv, sid, "beltranejos") \
            and not SP.dip.alcacovas_signed(gv):
        return True, None                                          # 5
    return False, None


def _guest_key(gv, sid: str, power: str) -> bool:
    """Exceptions 4 and 5: Barcelona for the French, a Beltranejos home key for the Portuguese:
    one valid formation of theirs, whatever the Catalans or Beltranejos in their own key. The same
    for the home keys that a leader opens (the owner's rulings of 25 Dec 2026, WINTER-8 and 9)."""
    power = _as_major(gv, power)
    return (power == "france" and sid == "barcelona") or \
           (power == "portugal" and _is_key(gv, sid) and _home(gv, sid, "beltranejos")) or _leader_key(gv, sid, power)


# whose home keys a leader opens to another power's units (exceptions 2 b, 3 and 4)
LEADER_KEYS = {"castile": "aragon", "aragon": "castile", "north_africa": "nasrid", "catalonia": "france"}


def _leader_key(gv, sid: str, power: str) -> bool:
    host = LEADER_KEYS.get(power)
    return bool(host) and _is_key(gv, sid) and _home(gv, sid, host) and not _home(gv, sid, power)


def leader_keys(gv, turn, power: str, leaders: Tuple[str, ...]) -> Dict[str, str]:
    """{key: the leader it needs}: the other crown's controlled home keys for a formation with
    Ferdinand or the Great Captain, wherever they are; the Nasrid ones with a Nasrid leader and the
    French ones with Anjou, the same (18.5, exceptions 2 b, 3 and 4; the owner's ruling, WINTER-9)."""
    out = {}
    for s in sorted(_d()["spaces"]):
        if leaders and _leader_key(gv, s, _as_power(power, gv)):
            ok, need = own_space(gv, turn, power, s, leaders)
            if ok and need:
                out[s] = need
    return out


def _counted(gv, sid: str, player: str) -> Optional[str]:
    """Whose units count towards the space's limit: the visitors alone in _guest_key
    ("French units ... may not exceed one valid formation"); None, all the player's."""
    return next((q for q in _player_powers(player) if _guest_key(gv, sid, q)), None)


def _counts(gv, q: Optional[str], power: str) -> bool:
    return q is None or _as_major(gv, power) == q


def _formation(gv, power: str, leaders: List[dict], cavalry: bool) -> int:
    """5.1: what the leaders may command of this power, and one more unit if it is cavalry (four
    units with none)."""
    n, bonus = SP.formation_limit([l for l in leaders if SP.commands(gv, l.get("id"), power)], [], gv)
    return n + (bonus if cavalry else 0)


def _cap(gv, sid: str, power: str, leaders: List[dict], cavalry: bool = False) -> int:
    """The most land units the space may hold this winter (a key of one's own: no limit)."""
    if _own_key(gv, sid, power):
        return 10 ** 6
    if sid in RETURN_KEYS:
        return special_stay(gv, power, sid, leaders, cavalry) or LIMIT
    return _formation(gv, power, leaders, cavalry) if _guest_key(gv, sid, power) else LIMIT


def special_stay(gv, power: str, sid: str, leaders: List[dict], cavalry: bool = False) -> int:
    """Exception 6 and the Canaries: how many may stay (0: no exception here)."""
    if _sp(sid).get("zone") == "Canarias":
        return 10 ** 6
    x = SPECIAL.get(sid)
    if x and set(_sides(gv, power)) & set(x[0]) and (gv or {}).get(x[1]):
        return max([_formation(gv, power, [l], cavalry) for l in leaders] or [LIMIT])       # "a single leader present"
    return 0


def return_keys(gv, turn, power: str) -> List[str]:
    """21.7: L'Aquila for the French while France controls it, Atella for the Spanish, from Ferrante's death on."""
    return [s for s in RETURN_KEYS if special_stay(gv, power, s, []) and own_space(gv, turn, power, s)[0]]


# ── paths ────────────────────────────────────────────────────────────────────

def _links(sid: str, by_sea: bool) -> List[str]:
    seas = C._seas()
    if sid in seas:
        out = [s for s, x in _d()["spaces"].items() if sid in (x.get("ports") or [])]
        out += [y for y in seas if y != sid and C.sea_link(sid, y)]
        return out
    out = list(E.neighbours(sid))
    if by_sea:
        out += [z for z in C.ports_of(sid) if z in seas]
    return out


def _dist(frm: str, shut=()) -> Dict[str, int]:
    """Steps from frm by land and sea (the owner's ruling of 4 Dec 2026: the sea counts).
    Each land connection is one step and each Sea Zone traversed another, as in 9.2:
    port, Sea Zone, port is one step (0-1 breadth-first search). shut: the spaces not in play (2.4)."""
    seas = C._seas()
    seen, q = {frm: 0}, deque([frm])
    while q:
        x = q.popleft()
        for y in _links(x, True):
            if y in shut:
                continue
            w = 0 if (x in seas and y not in seas) else 1
            if y not in seen or seen[x] + w < seen[y]:
                seen[y] = seen[x] + w
                (q.appendleft if w == 0 else q.append)(y)
    return seen


def nearest(frm: str, targets: set, shut=()) -> Tuple[Optional[int], List[str]]:
    """The targets at the fewest steps, by land and sea."""
    if not targets:
        return None, []
    dist = _dist(frm, shut)
    hit = [(dist[t], t) for t in targets if t in dist]
    if not hit:
        return None, []
    best = min(dd for dd, _ in hit)
    return best, sorted(t for dd, t in hit if dd == best)


def safe_path(gv, turn, power: str, frm: str, to: str) -> bool:
    """Attrition: an open path of land spaces and Sea Zones, every space on it but the
    first friendly-controlled and free of Unrest (enemy units ignored)."""
    if frm == to:
        return True
    b = E.board(gv, turn)
    seas = C._seas()
    unrest = E.unrest_spaces(gv, [power])

    def ok(s):
        if s in seas:
            return True
        c = E.holder(gv, _ctrl(b, s))
        if not c or s in unrest or not b.in_play(s):
            return False
        return c == power or E.friendly(gv, power, c)      # Portugal and the Beltranejos no more after Alcaçovas (20.4)
    seen, q = {frm}, deque([frm])
    while q:
        x = q.popleft()
        for y in _links(x, True):
            if y in seen or not ok(y):
                continue
            if y == to:
                return True
            seen.add(y)
            q.append(y)
    return False


# ── the player's stacks ──────────────────────────────────────────────────────

def _on_map(sid) -> bool:
    return C.kind(sid or "") == "space"


def _land(gv):
    return [m for m in E._ms(gv) if E._is_land_unit(m) and _on_map(m.get("space"))]


def _classes(units: List[dict]) -> Dict[str, int]:
    out = {}
    for m in units:
        c = SP._cls(m)
        if c:
            out[c] = out.get(c, 0) + int(m.get("v") or 1)
    return out


def _label(cls: str) -> str:
    try:
        return mv.cls_label(cls)
    except Exception:
        return cls


def _leaders_at(gv, sid: str, player: str) -> List[dict]:
    return [m for m in E._ms(gv) if E._is_army_leader(m) and m.get("space") == sid
            and E.power_player(gv, E._power(m)) == player]


def _leader_ok(gv, m, power) -> bool:
    if len(_sides(gv, power)) > 1:                                 # a minor's: its major's leaders (21.3)
        return E._power(m) == power or SP.commands(gv, m.get("id"), power)
    power = _as_power(power, gv)
    return E._power(m) == power or power in SP.MULTI.get(m.get("id"), set())


def _player_land_at(gv, sid: str, player: str, power: Optional[str] = None) -> int:
    """The player's land units there; with power, that power's alone (_guest_key)."""
    return sum(int(m.get("v") or 1) for m in _land(gv) if m.get("space") == sid
               and E.power_player(gv, E._power(m)) == player and _counts(gv, power, E._power(m)))


def stacks(gv, turn: int, player: str) -> List[dict]:
    """The player's land stacks, by place and power, with what each may do."""
    b = E.board(gv, turn)
    groups: Dict[Tuple[str, str], list] = {}
    for m in _land(gv):
        q = E._power(m)
        if E.power_player(gv, q) != player or q == "morisco":
            continue                # 20.1: the Moriscos "remain in place and never return home" (but winter.besiegers_home)
        groups.setdefault((m["space"], q), []).append(m)
    out = []
    for (sid, q), units in sorted(groups.items()):
        lds = [l for l in _leaders_at(gv, sid, player) if _leader_ok(gv, l, q)]
        lids = tuple(l["id"] for l in lds)
        n = E.n_units(units)
        cav = any((_d()["catalog"].get(m.get("ctype")) or {}).get("unit") == "cav" for m in units)
        own, with_whom = own_space(gv, turn, q, sid, lids)
        home = sorted(set(home_keys(gv, turn, q)) - {sid})
        if _is_key(gv, sid) and _home(gv, sid, q) and own:
            continue                                    # in a home key: they never move
        if q == "papacy" and sid == "ravenna" and _rome_lost(gv, b):
            continue                                    # 21.7: Rome the Muslim's, Ravenna takes them all
        fort = E.fortified(gv, sid) or _is_key(gv, sid)
        status, stay, horse = "must", 0, False       # horse: the last of those who may stay must be cavalry (5.1)
        if E.player_of(q) is None and sid in home_keys(gv, turn, q):
            # a minor's units in a home key of their ally: they may stay there, without limit,
            # or go to a key of their minor (the moderator's ruling of 17 Dec 2026: Navarre
            # in Lyon may stay or go to Pamplona; in Pamplona they never move)
            status, stay = "may", 10 ** 6
        elif fort and own:
            status, stay = "may", _cap(gv, sid, q, lds, cav)
            horse = stay > _cap(gv, sid, q, lds)
        extra = special_stay(gv, q, sid, lds, cav)
        if extra:
            status, stay, horse = "may", max(stay, extra), horse and stay >= extra or extra > max(stay, special_stay(gv, q, sid, lds))
        elif status == "must" and de.tm_space_type(gv, sid) == "strategic" and (own and with_whom != "anjou" or _strategic_other(gv, turn, q, sid)):
            stay = 1
        # the nearest fortified spaces the power holds (each with room for 4)
        targets = set()
        excepts = {}
        for s in _d()["spaces"]:
            if s == sid or not E.fortified(gv, s):
                continue
            ok, need = own_space(gv, turn, q, s, lids)
            if ok and not SP.no_entry(gv, sid, s, [q]):          # 20.1 Gibraltar, 20.5 Italy
                targets.add(s)
                if need:
                    excepts[s] = need
        # in the Canaries or by exception 6 they stay "if desired": from a space that is not their own
        # fortified one, the nearest is open to them too (18.5)
        dist, near = nearest(sid, targets, {s for s in _d()["spaces"] if not b.in_play(s)}) \
            if status == "must" or extra and not (fort and own) else (None, [])
        opened = {x: w for x, w in {**leader_keys(gv, turn, q, lids), **dict.fromkeys(return_keys(gv, turn, q))}.items()
                  if x != sid and x not in near and not SP.no_entry(gv, sid, x, [q])}
        out.append({"ref": f"{sid}|{q}", "space": sid, "power": q, "n": n, "status": status, "stay": stay,
                    **({"stay_horse": True} if horse else {}), **({"stay_needs": with_whom} if status == "may" and with_whom and own else {}),
                    "classes": _classes(units), "leaders": list(lids), "nearest": near + sorted(opened), "distance": dist,
                    **({"opened": sorted(opened)} if opened else {}),
                    "home": home, "needs_leader": dict({s: excepts[s] for s in near if s in excepts}, **{x: w for x, w in opened.items() if w})})
    return out


def _strategic_other(gv, turn, q: str, sid: str) -> bool:
    """Exceptions 4 and 5: French and Catalan units may winter in home, strategic spaces the other
    controls "in either Catalonia or Aragon", Portuguese ones in those the Beltranejos control."""
    c, q = _ctrl(E.board(gv, turn), sid), _as_major(gv, q)
    if {q, c} == {"france", "catalonia"}:
        return _home(gv, sid, "catalonia") or _home(gv, sid, "aragon")
    return (q, c) == ("portugal", "beltranejos") and not SP.dip.alcacovas_signed(gv)


def _leaders(gv, turn, player: str, sts: List[dict]) -> List[dict]:
    out = []
    by_space = {}
    for s in sts:
        by_space.setdefault(s["space"], []).append(s)
    for m in E._ms(gv):
        if not E._is_army_leader(m) or not _on_map(m.get("space")) or E.power_player(gv, E._power(m)) != player:
            continue
        sid = m["space"]
        powers = [E._power(m)] + sorted(SP.MULTI.get(m["id"], set()) - {E._power(m)})
        home = sorted({k for q in powers for k in home_keys(gv, turn, q)} - {sid})
        here = by_space.get(sid, [])
        units_here = _player_land_at(gv, sid, player)
        own_fort = E.fortified(gv, sid) and any(own_space(gv, turn, q, sid)[0] for q in powers)
        home_key = _is_key(gv, sid) and any(_home(gv, sid, q) and own_space(gv, turn, q, sid)[0] for q in powers)
        # 20.8, 20.1, 21.8: with the units, but not where he may not go himself
        never = sorted({x for s in here for x in s["nearest"] + s["home"] if SP.no_entry(gv, sid, x, leaders=[m["id"]])})
        out.append({"id": m["id"], "space": sid, "home": home, "stacks": [s["ref"] for s in here], **({"never": never} if never else {}),
                    "alone": units_here == 0, "may_stay_alone": own_fort or home_key})
    return sorted(out, key=lambda x: x["id"])


def options(gv, turn: int, player: str) -> dict:
    sts = stacks(gv, turn, player)
    nm = mv.place_name
    for s in sts:
        s["space_name"] = nm(s["space"])
        s["power_name"] = (_d()["powers"].get(s["power"]) or {}).get("name", s["power"])
        s["class_names"] = {c: _label(c) for c in s["classes"]}
        s["cheapest"] = sorted(s["classes"], key=_loss_key)         # what attrition takes first unless the player says
        s["dest_names"] = {x: nm(x) for x in s["nearest"] + s["home"]}
        s["safe"] = {x: safe_path(gv, turn, s["power"], s["space"], x) for x in s["nearest"] + s["home"]}
    lds = _leaders(gv, turn, player, sts)
    for x in lds:
        x["name"] = (_d()["leaders"].get(x["id"]) or {}).get("name", x["id"])
        x["home_names"] = {k: nm(k) for k in x["home"]}
    opt = {"player": player, "stacks": sts, "leaders": lds, "loss_order": list(LOSS_ORDER)}
    # the default plan, checked as apply would carry it out: the nearest spaces while
    # they have room; else straight to a home key; else no counter split at all (the
    # audit of 16 Dec 2026 found the server refusing its own plan: two powers of a player
    # in one space, a split the counters could not make)
    for mode in ("near", "home", "whole"):
        _defaults(gv, player, sts, mode)
        if mode == "whole" or _dry_run(gv, turn, player, opt) is None:
            break
    return opt


def keeps(gv, player: str, sts: List[dict]) -> List[int]:
    """How many of each stack stay by default: a strategic space keeps one land unit of
    the player's, whichever power; a fortified space no more than its limit with the
    units that never move (in a home key) counted."""
    one_left: Dict[str, int] = {}
    cap_left: Dict[str, int] = {}
    out = []
    for s in sts:
        keep = s["stay"]
        if s["status"] == "must" and s["stay"] == 1:
            keep = one_left.get(s["space"], 1)
            one_left[s["space"]] = 0
        elif s["status"] == "may" and _counts(gv, _counted(gv, s["space"], player), s["power"]):
            sid = s["space"]
            if sid not in cap_left:
                q = _counted(gv, sid, player)
                here = [st for st in sts if st["space"] == sid and _counts(gv, q, st["power"])]
                cap = max(st["stay"] for st in here if st["status"] == "may")
                cap_left[sid] = cap - (_player_land_at(gv, sid, player, q) - sum(st["n"] for st in here))
            keep = max(0, min(keep, s["n"], cap_left[sid]))
            cap_left[sid] -= keep
        out.append(keep)
    return out


def _defaults(gv, player: str, sts: List[dict], mode: str) -> None:
    room = _room(gv, player, sts)
    for s, keep in zip(sts, keeps(gv, player, sts)):
        if mode == "whole" and keep < s["n"]:
            keep = 0                       # the whole stack goes: no counter is split
        # the visitors' one formation in a key leaves its own power's units out (WINTER-8)
        host = {x: 10 ** 6 for x in s["nearest"] if not _counts(gv, _counted(gv, x, player), s["power"])}
        left = dict(room, **host)
        s["default"] = _default(s, left if mode == "near" else {x: 0 for x in s["nearest"]}, keep)
        room.update({x: v for x, v in left.items() if x not in host})


class _DryPort:
    def __init__(self, gv, turn):
        self._gv, self._turn = gv, turn

    def gv(self):
        return self._gv

    def turn(self):
        return self._turn

    def save_gv(self, gv):
        self._gv = gv


def _dry_run(gv, turn: int, player: str, opt: dict) -> Optional[str]:
    """Why the default plan would be refused (None: it would not)."""
    try:
        apply(_DryPort(gv, turn), player, {}, _opt=copy.deepcopy(opt))
    except Refused as e:
        return str(e)
    return None


# ── carrying it out ──────────────────────────────────────────────────────────

def _default(s: dict, room: Dict[str, int], keep: Optional[int] = None) -> Dict[str, Dict[str, int]]:
    """Stay where allowed (keep: fewer, when another power of the player's already keeps the
    one unit of a strategic space); the rest to the nearest spaces while they have room,
    then a home key (none: eliminated), each reached without attrition when there is one. room is spent as it goes."""
    plan, left = {}, s["stay"] if keep is None else min(keep, s["stay"])
    # opened (21.7, exceptions 2 to 4): the player's to choose; without a home key, better than eliminated
    near = [x for x in s["nearest"] if x not in s["needs_leader"] and (x not in s.get("opened", ()) or not s["home"])]
    safe = s.get("safe") or {}           # a key reached without attrition before one that costs units
    home = next((x for x in s["home"] if safe.get(x, True)), (s["home"] or ["eliminated"])[0])
    near = [x for x in near if safe.get(x, True)] + ([x for x in near if not safe.get(x, True)] if not safe.get(home, True) or home == "eliminated" else [])
    for c, n in sorted(s["classes"].items(), key=lambda kv: _loss_key(kv[0]), reverse=True):
        k = min(n, left)
        left -= k
        row = {"stay": k} if k else {}
        rest = n - k
        for x in near:
            g = min(rest, max(0, room.get(x, LIMIT)))
            if g:
                row[x] = row.get(x, 0) + g
                room[x] = room.get(x, LIMIT) - g
                rest -= g
        if rest:
            row[home] = row.get(home, 0) + rest
        plan[c] = row
    return plan


def _room(gv, player: str, sts: List[dict]) -> Dict[str, int]:
    """Room left for newcomers in each nearest space, once the stacks there stay."""
    room = {}
    for s in sts:
        for x in s["nearest"]:
            q = _counted(gv, x, player)
            if x not in room and _counts(gv, q, s["power"]):
                here = [st for st in sts if st["space"] == x and _counts(gv, q, st["power"])]
                held = _player_land_at(gv, x, player, q) - sum(st["n"] for st in here) \
                    + sum(min(st["n"], st["stay"]) for st in here)
                room[x] = min(_cap(gv, x, s["power"], []), 10 ** 6) - held
    return room


def _loss_key(cls: str) -> int:
    pw, unit, face = cls.split("|")[:3]
    k = f"{unit}|{face}"
    return LOSS_ORDER.index(k) if k in LOSS_ORDER else len(LOSS_ORDER)


def _attrition(groups: dict, by_ref: dict, plose: dict, rep: dict) -> Dict[Tuple[str, str], Dict[str, int]]:
    """18.5: half (rounded up) of the units on a journey that is not safe, in one sum for all of the player's
    on the same one, Castile's and Aragon's together (the owner's ruling of 27 Dec 2026); he says which. Their
    lines go to rep. Returns {(stack, destination): {class: lost}}."""
    trips: Dict[Tuple[str, str], Dict[Tuple[str, str], int]] = {}
    for (ref, frm, dest), cls_n in sorted(groups.items()):
        if dest != "eliminated" and not by_ref[ref]["safe"].get(dest, True):
            trips.setdefault((frm, dest), {}).update({(ref, c): k for c, k in cls_n.items()})
    out: Dict[Tuple[str, str], Dict[str, int]] = {}
    for (frm, dest), units in trips.items():
        n, refs = sum(units.values()), {ref for ref, _c in units}
        need = -(-n // 2)
        order = sorted(units, key=lambda x: (_loss_key(x[1]), x))              # the cheapest first
        want = {(ref, c): int(v) for ref in refs for c, v in (plose.get(f"{ref}>{dest}") or {}).items() if int(v or 0) > 0}
        if want:
            # a plan left ready before the ruling counted each stack by itself: what is over is not lost
            over = sum(want.values()) - need
            if over > 0 and sum(want.values()) == sum(-(-sum(k for (r, _c), k in units.items() if r == ref) // 2) for ref in refs):
                for x in reversed([x for x in order if x in want]):
                    back = min(over, want[x])
                    want[x] -= back
                    over -= back
            if sum(want.values()) != need or any(k > units.get(x, 0) for x, k in want.items()):
                raise Refused(f"Attrition on the way from {mv.place_name(frm)} to {mv.place_name(dest)}: "
                              f"choose {need} of the {n} units")
        else:
            left = need
            for x in order:
                want[x] = min(left, units[x])
                left -= want[x]
        named: Dict[str, int] = {}
        for (ref, c), k in want.items():
            if k:
                out.setdefault((ref, dest), {})[c] = k
                named[_label(c)] = named.get(_label(c), 0) + k
        rep["attrition"].append({"from": mv.place_name(frm), "to": mv.place_name(dest), "n": n, "lost": need, "units": named})
    return out


def apply(port, player: str, plan: dict, _opt: Optional[dict] = None) -> dict:
    """Carry out the player's 18.5. plan: units {ref: {cls: {dest|'stay': n}}} (a stack not
    given: the default), lose {'ref>dest': {cls: n}}, leaders {id: 'stay'|<space>}."""
    gv = copy.deepcopy(port.gv())
    turn = port.turn()
    opt = _opt if _opt is not None else options(gv, turn, player)
    plan = plan or {}
    pu, plose, pl = plan.get("units") or {}, plan.get("lose") or {}, plan.get("leaders") or {}
    moves = []          # (ref, cls, dest, n)
    arriving: Dict[str, int] = {}
    staying: Dict[str, int] = {}
    strategic_used: Dict[str, int] = {}
    horses = set()          # the spaces where cavalry stays
    stayed = []             # the stacks some of whose units stay
    leader_to = {}
    for x in opt["leaders"]:
        v = pl.get(x["id"])
        if v:
            leader_to[x["id"]] = v
    for s in opt["stacks"]:
        want = pu.get(s["ref"]) or s["default"]
        legal = set(s["nearest"]) | set(s["home"]) | ({"stay"} if s["stay"] else set())
        if not s["home"]:
            # no controlled home key for the units the nearest spaces cannot hold (four at most):
            # eliminated, as the default plan says (the audit of 17 Dec 2026: Beltranejos in
            # Atienza, Villena full, refused both ways and the Winter stuck)
            legal.add("eliminated")
        tot_stay, horse = 0, False
        for c, n in s["classes"].items():
            row = {k: int(v) for k, v in (want.get(c) or {}).items() if int(v or 0) > 0}
            if sum(row.values()) != n:
                raise Refused(f"{s['power_name']} in {s['space_name']}: say where each of the {n} "
                              f"{s['class_names'][c]} goes")
            bad = set(row) - legal
            if bad:
                where = ", ".join(s["dest_names"].get(x, x) for x in bad)
                near = [x for x in s["nearest"] if x not in s.get("opened", [])]
                led, free = ([x for x in s.get("opened", []) if (x in s["needs_leader"]) == y] for y in (True, False))
                raise Refused(f"{s['power_name']} in {s['space_name']} may not go to {where}: a controlled home key"
                              + (f", the nearest fortified space ({', '.join(s['dest_names'][x] for x in near)})"
                                 if near else "")
                              + (f", with the leader {', '.join(s['dest_names'][x] for x in led)}" if led else "")
                              + (f", one formation to {', '.join(s['dest_names'][x] for x in free)}" if free else "") + (" or stay" if s["stay"] else "") + " (18.5)")
            for dest, k in row.items():
                if dest == "stay":
                    tot_stay += k
                    horse = horse or c.split("|")[1] == "cav"
                    continue
                moves.append((s, c, dest, k))
        if tot_stay > s["stay"]:
            raise Refused(f"In {s['space_name']} at most {s['stay']} {s['power_name']} land unit"
                          f"{'s' if s['stay'] != 1 else ''} may stay (18.5)")
        if tot_stay == s["stay"] and s.get("stay_horse") and not horse:
            raise Refused(f"In {s['space_name']} at most {s['stay'] - 1} {s['power_name']} land units may stay, "
                          f"plus one that is cavalry (5.1, 18.5)")
        if tot_stay:
            stayed.append(s)
        if tot_stay and _counts(gv, _counted(gv, s["space"], player), s["power"]):
            staying[s["space"]] = staying.get(s["space"], 0) + tot_stay
            if horse:
                horses.add(s["space"])
            if s["status"] == "must" and s["stay"] == 1:
                strategic_used[s["space"]] = strategic_used.get(s["space"], 0) + tot_stay
    for sid, n in strategic_used.items():
        if n > 1:
            raise Refused(f"One land unit may remain in {mv.place_name(sid)} (a strategic space, 18.5)")
    # the four in a fortified space: who is there and stays, and who comes
    limited = [(s, c, d, k) for s, c, d, k in moves
               if d in s["nearest"] and _counts(gv, _counted(gv, d, player), s["power"])]     # WINTER-8: not the host's own
    for s, c, dest, k in limited:
        arriving[dest] = arriving.get(dest, 0) + k
    def present(sid):      # the player's land units left in sid before anyone arrives
        q = _counted(gv, sid, player)
        return _player_land_at(gv, sid, player, q) \
            - sum(st["n"] for st in opt["stacks"] if st["space"] == sid and _counts(gv, q, st["power"])) + staying.get(sid, 0)
    for sid in {st["space"] for st in opt["stacks"] if st["status"] == "may" and staying.get(st["space"])}:
        cap = max((st["stay"] for st in opt["stacks"] if st["space"] == sid and st["status"] == "may"
                   and _counts(gv, _counted(gv, sid, player), st["power"])), default=10 ** 6)
        if present(sid) > cap:
            raise Refused(f"{mv.place_name(sid)} would hold {present(sid)} land units: at most {cap} (18.5); "
                          f"the excess go to a controlled home key")
    # a leader exception needs the leader along, or there with those who stay
    for s, dest, at in [(s, dest, dest) for s, c, dest, k in moves] + [(s, s["space"], "stay") for s in stayed]:
        need = s["needs_leader"].get(dest) if at != "stay" else s.get("stay_needs")
        if need:
            who = {"crown": CROWN_LEADERS, "nasrid": NASRID_LEADERS, "anjou": ("anjou",)}[need]
            if not any(leader_to.get(l, "stay") == at for l in s["leaders"] if l in who):
                raise Refused(f"{s['power_name']} units may winter in {mv.place_name(dest)} only with "
                              f"{' or '.join(mv.item_name({'kind': 'leader', 'id': l}) for l in who if l in s['leaders'])} (18.5)")
    for dest, k in arriving.items():
        # the leaders who go there, and those there who stay
        lds = [{"kind": "leader", "id": x["id"]} for x in opt["leaders"]
               if leader_to.get(x["id"], "stay") == (dest if x["space"] != dest else "stay")]
        horse = dest in horses or any(d == dest and c.split("|")[1] == "cav" for s, c, d, k in limited)
        cap = max([_cap(gv, dest, s["power"], [l for l in lds if _leader_ok(gv, l, s["power"])], horse)
                   for s, c, d, k in limited if d == dest] or [LIMIT])
        if present(dest) + k > cap:
            raise Refused(f"{mv.place_name(dest)} would hold {present(dest) + k} land units: at most {cap} "
                          f"(18.5); the rest go to a home key")
    # the leaders
    leaving = {}
    for s, c, dest, k in moves:
        leaving.setdefault(s["space"], set()).add(dest)
    stays_after = {}
    for s in opt["stacks"]:
        moved = sum(k for st, c, d, k in moves if st is s)
        stays_after[s["space"]] = stays_after.get(s["space"], 0) + s["n"] - moved
    lrep = []
    lmoves = {}
    for x in opt["leaders"]:
        sid = x["space"]
        units_after = _player_land_at(gv, sid, player) - sum(st["n"] for st in opt["stacks"] if st["space"] == sid) \
            + stays_after.get(sid, 0)
        dests = leaving.get(sid, set()) - {"eliminated"} - set(x.get("never") or [])
        legal = set(x["home"]) | dests
        if units_after > 0 or (x["alone"] and x["may_stay_alone"]):
            legal.add("stay")
        default = "stay" if "stay" in legal else (sorted(dests) or x["home"] or ["stay"])[0]
        to = leader_to.get(x["id"], default)
        if to not in legal:
            if to == "stay" and not legal:
                lmoves[x["id"]] = None
                continue
            if to == "stay":
                raise Refused(f"{x['name']} may not stay in {mv.place_name(sid)}: with one of the units leaving "
                              f"it, or to a controlled home key (18.5)")
            raise Refused(f"{x['name']} goes with units leaving {mv.place_name(sid)} or to a controlled home key (18.5)")
        lmoves[x["id"]] = None if to == "stay" else to
    # carry it out
    ms = E._ms(gv)
    lots: List[tuple] = []
    rep = {"player": player, "moves": [], "eliminated": [], "attrition": [], "leaders": []}
    groups: Dict[Tuple[str, str, str], Dict[str, int]] = {}
    for s, c, dest, k in moves:
        groups.setdefault((s["ref"], s["space"], dest), {})
        groups[(s["ref"], s["space"], dest)][c] = groups[(s["ref"], s["space"], dest)].get(c, 0) + k
    by_ref = {st["ref"]: st for st in opt["stacks"]}
    dead = _attrition(groups, by_ref, plose, rep)
    for (ref, frm, dest), cls_n in sorted(groups.items()):
        s = by_ref[ref]
        n = sum(cls_n.values())
        lost = dead.get((ref, dest), {})
        for c, k in cls_n.items():
            gone = lost.get(c, 0)
            if dest == "eliminated":
                gone = k
            lots.append((frm, c, k, None if dest == "eliminated" else dest, k - gone))
        if dest == "eliminated":
            rep["eliminated"].append({"from": s["space_name"], "power": s["power_name"], "n": n})
        else:
            rep["moves"].append({"from": s["space_name"], "power": s["power_name"], "to": mv.place_name(dest),
                                 "n": n - sum(lost.values())})
    ms = _carry(ms, lots, rep)
    for x in opt["leaders"]:
        to = lmoves.get(x["id"])
        if not to:
            continue
        m = next(y for y in ms if y.get("kind") == "leader" and y.get("id") == x["id"])
        m["space"] = to
        rep["leaders"].append({"name": x["name"], "from": mv.place_name(x["space"]), "to": mv.place_name(to)})
    if player == "muslim":                      # 20.1: the besieging Moriscos, with the rest
        from .winter import besiegers_home
        bs = besiegers_home(gv, turn, ms)
        if bs:
            rep["besiegers"] = bs
    gv["tm_markers"] = ms
    port.save_gv(gv)
    return rep


def _carry(ms: list, lots: List[tuple], rep: dict) -> list:
    """The units home and those lost on the way: one stack after another or, when the counters fall
    short on the way, all in one step (5.3: the 1s coming home make change too). Units are lost
    beyond the attrition only when no choice of counters shows the end of it, and it is said."""
    end = SP.class_totals(ms)
    for frm, c, k, dest, n in lots:
        end[(frm, c)] = end.get((frm, c), 0) - k
        if dest:
            end[(dest, c)] = end.get((dest, c), 0) + n
        end[(None, c)] = end.get((None, c), 0) - k + n
    out, err = ms, None
    try:
        for frm, c, k, dest, n in lots:
            out = _lose_and_move(out, frm, c, k, k - n, dest or "eliminated")
    except Refused as e:
        err = e
    now = SP.class_totals(out)
    if err is None and all(now.get(x, 0) == n for x, n in end.items()):
        return out
    together = SP.moved_together(ms, lots)
    if together is not None:
        return together
    if err is not None:
        raise err
    short = [{"cls": c, "n": n - now.get((None, c), 0)} for (sid, c), n in end.items()
             if sid is None and n > now.get((None, c), 0)]
    if short:
        rep["short"] = E.short_note(short)
    return out


def _lose_and_move(ms: list, frm: str, cls: str, k: int, gone: int, dest: str) -> list:
    """k units of a class leave frm for dest, gone of them lost on the way (attrition, or
    all when dest is "eliminated"). The losses are taken at the start, or else, when the
    counters cannot show what is left there, at the end, among the units already in dest
    (17.1: the audit of 16 Dec 2026 lost 3 of 4 Nasrid regulars on the way to Almería with
    every 1-counter on the map; the one left joins the 1 already there as a 2)."""
    try:
        out = _remove(ms, frm, cls, gone) if gone else ms
        if k - gone:
            nxt, err = mv._shift(out, frm, cls, k - gone, dest)
            if err:
                raise Refused(err)
            out = nxt
        return out
    except Refused:
        if not gone:
            raise
        if dest == "eliminated" or gone >= k:
            return _remove_at_least(ms, frm, cls, gone)
    nxt, err = mv._shift(ms, frm, cls, k, dest)
    if err:
        raise Refused(err)
    return _remove_at_least(nxt, dest, cls, gone)


def _remove_at_least(ms: list, sid: str, cls: str, n: int) -> list:
    """n units off at sid or, when the counters cannot show what is left, the fewest more that
    they can (5.3: "that power loses additional units from the space ... until a number is
    reached that can be represented with the available counters"; the audit of 17 Dec 2026
    stuck the Winter on 1 Nasrid regular that no counter could show at Almería)."""
    t = sum(int(m.get("v") or 1) for m in ms if m.get("kind") == "unit" and m.get("space") == sid and SP._cls(m) == cls)
    err = None
    for more in range(n, max(n, t) + 1):
        try:
            return _remove(ms, sid, cls, more)
        except Refused as e:
            err = err or e
    raise err


def _remove(ms: list, sid: str, cls: str, n: int) -> list:
    """n units of a class off the map at sid (back to the pool)."""
    t = sum(int(m.get("v") or 1) for m in ms if m.get("kind") == "unit" and m.get("space") == sid and SP._cls(m) == cls)
    if n >= t:
        return [m for m in ms if not (m.get("kind") == "unit" and m.get("space") == sid and SP._cls(m) == cls)]
    nxt = SP.remake_in_pool(ms, cls, sid, t - n)
    if nxt is None:
        raise Refused(f"{_label(cls)}: the pool has no counters to make {t - n} at {mv.place_name(sid)}")
    return nxt

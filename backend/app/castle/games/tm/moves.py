"""TM: moving pieces on the map, on the server (Phase 2, PR 4a).

Until now the page moved them (tm-map.js finishMove) and saved the whole map.
Every move goes through the server now: this module does what finishMove did,
on the game's variables alone, and says what the journal says; the route
saves. The land sequence of 13.1 (interception, avoid battle, field battle)
builds on it.

What a move is (as the page builds it): a place it leaves, a place it goes,
and picks, each either a class stack and how many of it ({cls, n}, cls =
"power|unit|face") or one piece ({item: {kind: leader|nao, id}}).

The checks, in finishMove's order:
  - 20.9: from a foreign war box France's units go back only to Paris, and
    Portugal's to a home key it controls;
  - the noble houses' tracks, the VP depot, the Cartography boxes and the
    Pope's box hold no units;
  - land units never end in a Sea Zone;
  - only Naos go in the Built Naos box;
  - a settlement takes one Nao of the power that owns it (18.7), and a caravan
    box none.
Then the stacks are split and joined with the map's counter solver (the pool
is limited), all or nothing, and the leaders and Naos follow.
"""
import copy
import json
import os
from typing import List, Optional, Tuple

PLAYERS = ("muslim", "portugal", "spain", "france")
FACTION_POWER = {"muslim": "north_africa", "portugal": "portugal", "spain": "spain", "france": "france"}
CARAVAN_BOX = {"fez": "fez_caravan", "marrakech": "marrakech_caravan", "tlemcen": "tlemcen_caravan"}
WAR_HOME = {"war_burgundy": "france", "war_brittany": "france", "tribal_insurrection": "portugal"}
FACE_LABEL = {"R": "regulars", "M": "militia", "S": "squadrons", "C": "corsairs"}
FACE_SHORT = {"R": "R", "M": "M", "S": "NS", "C": "corsair"}
UNIT_LABEL = {"inf": "infantry", "cav": "cavalry", "art": "siege artillery", "reg": "regulars", "order": "Military Orders",
              "ns": "naval squadrons"}
UNIT_SHORT = {"cav": "C", "art": "A", "reg": "R", "order": "MO"}

_RAW: Optional[dict] = None


class MoveError(ValueError):
    pass


def raw() -> dict:
    """The whole board file, as the page reads it."""
    global _RAW
    if _RAW is None:
        path = os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "..", "frontend", "castle", "static", "data",
                            "tm-board.json")
        with open(path, encoding="utf-8") as f:
            _RAW = json.load(f)
    return _RAW


def place_name(pid: str) -> str:
    """tm-map.js placeName: spaces, labelled seas, boxes and settlements, then the off-board boxes."""
    r = raw()
    for s in r.get("spaces", []):
        if s.get("id") == pid:
            return s.get("name")
    for z in r.get("seas", []):
        if z.get("id") == pid and z.get("label"):
            return z.get("name")
    for b in r.get("boxes", []):
        if b.get("id") == pid:
            return b.get("name")
    for t in r.get("settlements", []) or []:
        if t.get("id") == pid:
            return t.get("name")
    vb = next((b for b in r.get("virtualBoxes", []) if b.get("id") == pid), None)
    return vb.get("name") if vb else pid


def power_name(p: str) -> str:
    return ((raw().get("powers") or {}).get(p) or {}).get("name") or p


def _leader(lid: str) -> dict:
    return next((x for x in raw().get("leaders", []) if x.get("id") == lid), {}) or {}


def _nao(nid: str) -> dict:
    return next((x for x in raw().get("naos", []) if x.get("id") == nid), {}) or {}


def cls_parts(cls: str) -> Tuple[str, str, str]:
    power, unit, face = (cls.split("|") + ["", "", ""])[:3]
    return power, unit, face


def _lent_note(cls: str) -> str:
    """ (lent by X) for a class of squadrons on loan (9.2): its 4th part is the lender's counter."""
    parts = cls.split("|")
    if len(parts) > 3 and parts[3]:
        from ... import deck_engine as de
        lender = (de._tm_board_def()["catalog"].get(parts[3]) or {}).get("power") or parts[3].split(".")[0]
        return f" (lent by {power_name(lender)})"
    return ""


def cls_label(cls: str) -> str:
    power, unit, face = cls_parts(cls)
    return f"{power_name(power)} {FACE_LABEL[face] if face else UNIT_LABEL.get(unit, unit)}{_lent_note(cls)}"


def cls_short(cls: str, n: int) -> str:
    power, unit, face = cls_parts(cls)
    return f"{n}{FACE_SHORT[face] if face else UNIT_SHORT.get(unit, unit)} {power_name(power)}{_lent_note(cls)}"


def item_name(it: dict) -> str:
    if it.get("kind") == "leader":
        return _leader(it.get("id")).get("name") or it.get("id")
    n = _nao(it.get("id"))
    return f"nao C{n.get('crew')}·P{n.get('piracy')}"


def _is_sea(pid: str) -> bool:
    return any(z.get("id") == pid for z in raw().get("seas", []))


def holds_units(pid: str) -> bool:
    box = next((b for b in raw().get("boxes", []) if b.get("id") == pid), None)
    return not box or (box.get("kind") not in ("noble", "depot", "cart") and pid != "pope")


def pick_cat(p: dict) -> str:
    if p.get("cls"):
        return "naval" if cls_parts(p["cls"])[1] == "ns" else "land"
    it = p.get("item") or {}
    if it.get("kind") == "nao":
        return "naval"
    return "naval" if _leader(it.get("id")).get("naval") else "land"


def _stack(ms: list, place: str, cls: str) -> list:
    from .spring import _cls
    return [m for m in ms if m.get("kind") == "unit" and m.get("space") == place and _cls(m) == cls]


def _sum(ms: list) -> int:
    return sum(int(m.get("v") or 0) for m in ms)


def _war_return(gv: dict, turn: int, frm: str, picks: list) -> Optional[list]:
    from types import SimpleNamespace
    from ... import deck_engine as de
    pw = WAR_HOME.get(frm)
    if not pw:
        return None
    pick_power = lambda p: cls_parts(p["cls"])[0] if p.get("cls") else _leader((p.get("item") or {}).get("id")).get("power")
    if not any(pick_power(p) == pw for p in picks):
        return None
    if pw == "france":
        return ["paris"]
    b = de._TmBoard(SimpleNamespace(game_variables=gv), turn)
    return [s["id"] for s in raw().get("spaces", []) if s.get("home") == "portugal" and s.get("type") == "key"
            and b.controller(s["id"]) == "portugal"]


def _colony_at(pid: str) -> bool:
    return any(t.get("id") == pid for t in raw().get("settlements", []) or []) or pid in CARAVAN_BOX.values()


def _nao_settlement_block(gv: dict, ms: list, to: str, picks: list) -> Optional[str]:
    if not any(t.get("id") == to for t in raw().get("settlements", []) or []):
        return "Caravan boxes hold markers only; set them in the caravan panel."
    if any((p.get("item") or {}).get("kind") != "nao" for p in picks):
        return "Only a Nao may go to a settlement; set its owner in the settlement panel."
    colonies = gv.get("colonies") if isinstance(gv.get("colonies"), dict) else {}
    owner = FACTION_POWER.get((colonies.get(to) or {}).get("owner"))
    if not owner:
        return f"{place_name(to)} has no owner: found the settlement first."
    from . import exploration as XP                    # a boarded Nao is its captor's (TM-049)
    if any(XP.controller(gv, p["item"].get("id")) != (colonies.get(to) or {}).get("owner") for p in picks):
        return f"Only {power_name(owner)}'s Naos may go to {place_name(to)}, its settlement."
    if len(picks) > 1 or any(m.get("kind") == "nao" and m.get("space") == to for m in ms):
        return "A settlement holds at most one Nao (18.7)."
    return None


def _subset(stack: list, n: int) -> Optional[list]:
    """Counters of the stack whose values add up to n exactly (fewest first), or None."""
    best = {0: []}
    for m in sorted(stack, key=lambda x: -int(x.get("v") or 0)):
        for s, picked in list(best.items()):
            k = s + int(m.get("v") or 0)
            if k <= n and k not in best:
                best[k] = picked + [m]
    return best.get(n)


def _split_options(ms: list, frm: str, cls: str) -> List[int]:
    from .spring import _remake
    st = _stack(ms, frm, cls)
    t = _sum(st)
    return [k for k in range(1, t + 1)
            if _subset(st, k) is not None or _remake(ms, cls, [(frm, t - k), ("__away__", k)]) is not None]


def _shift(ms: list, frm: str, cls: str, n: int, to: str):
    """(new markers, None) or (None, why): n of the class split off at frm and joined at to."""
    from .spring import _remake, _remake_class
    t = _sum(_stack(ms, frm, cls))
    if n < 1 or n > t:
        return None, "Nothing to move."
    d = _sum(_stack(ms, to, cls))
    nxt = _remake_class(ms, cls, [(frm, t - n), (to, d + n)])
    if nxt is None:
        # no change can be made (the class may be overdrawn): the very counters
        # that add up to n still move, as they would at the table
        moving = _subset(_stack(ms, frm, cls), n)
        if moving is not None:
            ids = {id(m) for m in moving}
            nxt = [dict(m, space=to) if id(m) in ids else m for m in ms]
    if nxt is None:
        # 17.1: change made with the stacks of the other face that share the counters
        nxt = _remake(ms, cls, [(frm, t - n), (to, d + n)])
    if nxt is None:
        opts = ", ".join(str(k) for k in _split_options(ms, frm, cls)) or "none"
        return None, (f"{cls_label(cls)}: the pool has no counters left to split {n} off {t}. "
                      f"Amounts that can move: {opts}.")
    return nxt, None


def shift_all(ms: list, frm: str, picks: list, to: str):
    """(new markers, None) or (None, why): every class of picks ({cls, n}) moved from frm to to in
    one step (5.3): the counters one of them frees may show another."""
    from .spring import remake_classes
    out, err = ms, None
    for p in picks:
        out, err = _shift(out, frm, p["cls"], p["n"], to)
        if err:
            break
    if err and len(picks) > 1:
        want: dict = {}
        for p in picks:
            want[p["cls"]] = want.get(p["cls"], 0) + p["n"]
        have = {c: _sum(_stack(ms, frm, c)) for c in want}
        if all(1 <= n <= have[c] for c, n in want.items()):
            nxt = remake_classes(ms, {**{(frm, c): have[c] - n for c, n in want.items()},
                                      **{(to, c): _sum(_stack(ms, to, c)) + n for c, n in want.items()}})
            if nxt is not None:
                return nxt, None
    return (None, err) if err else (out, None)


def problem(gv: dict, frm: str, to: str, picks: list, turn: int) -> Optional[str]:
    """Why this move cannot be made, as finishMove says it; None if it can."""
    if not picks or not frm or not to or to == frm:
        return None                       # nothing to do (finishMove returns quietly)
    for p in picks:
        if p.get("cls"):
            if not isinstance(p.get("n"), int) or isinstance(p.get("n"), bool):
                return "Nothing to move."
        elif (p.get("item") or {}).get("kind") not in ("leader", "nao"):
            return "Nothing to move."
    back = _war_return(gv, turn, frm, picks)
    if back is not None and to not in back:
        return (f"From {place_name(frm)} the units go back only to {' or '.join(place_name(x) for x in back)} (20.9)."
                if back else f"Portugal controls no home key: its units stay on {place_name(frm)} until it regains one (20.9).")
    if not holds_units(to):
        return f"Units cannot go to {place_name(to)}."
    naval = pick_cat(picks[0]) == "naval"
    if not naval and _is_sea(to):
        return "Land units cannot end in a sea zone."
    if to == "built_naos" and any((p.get("item") or {}).get("kind") != "nao" for p in picks):
        return "Only naos go in the Built Naos box."
    ms = [m for m in (gv.get("tm_markers") or []) if isinstance(m, dict)]
    if _colony_at(to):
        why = _nao_settlement_block(gv, ms, to, picks)
        if why:
            return why
    return None


def apply(gv: dict, frm: str, to: str, picks: list, turn: int) -> Tuple[dict, dict]:
    """The move on a copy of the game's variables: (new gv, what the journal says). MoveError if it cannot be made."""
    if not picks or not frm or not to or to == frm:
        return gv, {"from": frm, "to": to, "parts": [], "text": None}
    why = problem(gv, frm, to, picks, turn)
    if why:
        raise MoveError(why)
    gv = copy.deepcopy(gv)
    from .movecheck import morisco_mark
    morisco_mark(gv, turn, picks)
    ms = [m for m in (gv.get("tm_markers") or []) if isinstance(m, dict)]
    parts = []
    units = [p for p in picks if p.get("cls")]
    before = ms
    ms, err = shift_all(before, frm, units, to)
    if err:
        raise MoveError(err)
    gone: dict = {}
    for p in units:
        gone[p["cls"]] = gone.get(p["cls"], 0) + p["n"]
        rest = _sum(_stack(before, frm, p["cls"])) - gone[p["cls"]]
        parts.append(cls_short(p["cls"], p["n"]) + (f" ({rest} stay)" if rest > 0 else ""))
    for p in [p for p in picks if p.get("item")]:
        it = p["item"]
        m = next((x for x in ms if x.get("kind") == it.get("kind") and x.get("id") == it.get("id") and x.get("space") == frm), None)
        if m is not None:
            m["space"] = to
            parts.append(item_name(it))
    gv["tm_markers"] = ms
    text = f"⤳ {place_name(frm)} → {place_name(to)}: {' + '.join(parts)}" if parts else None
    return gv, {"from": frm, "to": to, "parts": parts, "text": text}

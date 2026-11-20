"""PIP minor powers' diplomatic status, resolved on the server (Phase 2, PR 3).

Until now the page did it (castle-app.js _pipMinorDoResolve): it asked the
server for the dice, then decided the winner, set the minor's control and
resolved flag, turned the minor to its new controller's religion, saved both
as board edits and asked the server to deal the minor's home card. The
decision is the rules', so it is made here, on the game's variables alone, with
the dice from the caller; the route saves, deals the home card and writes one
journal line.

  - Who rolls: every major power, or, when a power resolves it, those whose
    influence (with the modifiers) is at least the resolver's; alone at the
    top, the resolver wins without a roll.
  - Each roll: d6 + influence + the modifiers given; for Poland, +1 to the
    power that controls Hungary.
  - Ties: the Activate powers first, then the Deactivate ones, in the minor's
    order. An Activate winner takes control; a Deactivate one leaves the minor
    with no controller.
  - A minor with a new controller adopts its religion (Byzantium's is Orthodox
    after the Schism); with no controller it keeps the one it had. The
    Fatimids are always Muslim.
"""
import copy
from typing import Callable, List, Optional, Tuple

MAJORS = ("seljuk", "byzantium", "hre", "normandy", "papacy")
MINORS = {
    "fatimids": {"name": "Fatimids", "act": ["seljuk", "normandy", "byzantium"], "deact": ["hre", "papacy"],
                 "init": {"seljuk": 0, "byzantium": 0, "hre": 1, "normandy": 0, "papacy": 2}},
    "hungary": {"name": "Hungary", "act": ["hre", "papacy", "byzantium"], "deact": ["seljuk", "normandy"],
                "init": {"seljuk": 2, "byzantium": 0, "hre": 0, "normandy": 0, "papacy": 1}},
    "poland": {"name": "Poland", "act": ["hre", "papacy", "normandy"], "deact": ["byzantium", "seljuk"],
               "init": {"seljuk": 1, "byzantium": 0, "hre": 2, "normandy": 0, "papacy": 0}},
    "venice": {"name": "Venice", "act": ["hre", "papacy", "byzantium"], "deact": ["normandy", "seljuk"],
               "init": {"seljuk": 0, "byzantium": 1, "hre": 0, "normandy": 2, "papacy": 0}},
    "kievan_rus": {"name": "Kievan Rus", "act": ["byzantium", "normandy", "seljuk"], "deact": ["hre", "papacy"],
                   "init": {"seljuk": 0, "byzantium": 3, "hre": 1, "normandy": 2, "papacy": 0}},
}
RELIGIONS = ("catholic", "orthodox", "muslim")


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def minor_state(gv: dict, key: str) -> dict:
    """One minor as the page reads it (castle-app.js _pipMinorsFromServer)."""
    s = (gv or {}).get("pip_minors")
    src = (s.get(key) if isinstance(s, dict) else None) or {}
    src = src if isinstance(src, dict) else {}
    m = MINORS[key]
    raw = src.get("infl") if isinstance(src.get("infl"), dict) else {}
    infl = {p: raw[p] if _num(raw.get(p)) else m["init"][p] for p in MAJORS}
    c = src.get("control")
    return {"infl": infl, "resolved": bool(src.get("resolved")), "control": c if c in MAJORS else None,
            "init": dict(m["init"])}


def religion_state(gv: dict) -> dict:
    """pip_religion as the page reads it (_pipReligionFromServer)."""
    s = (gv or {}).get("pip_religion")
    s = s if isinstance(s, dict) else {}
    raw = s.get("minors") if isinstance(s.get("minors"), dict) else {}
    minors = {k: "muslim" if k == "fatimids" else (raw.get(k) if raw.get(k) in RELIGIONS else "catholic") for k in MINORS}
    return {"schism": bool(s.get("schism")), "minors": minors}


def major_religion(power: str, schism: bool) -> str:
    if power == "seljuk":
        return "muslim"
    if power == "byzantium":
        return "orthodox" if schism else "catholic"
    return "catholic"


def problem(gv: dict, key: str, resolver: Optional[str], adj: dict) -> Optional[str]:
    if key not in MINORS:
        return "Not a minor power"
    if resolver is not None and resolver not in MAJORS:
        return "The resolver is one of the five powers, or nobody"
    if any(k not in MAJORS or not isinstance(v, int) or isinstance(v, bool) or abs(v) > 12 for k, v in (adj or {}).items()):
        return "Modifiers are whole numbers for the five powers"
    if minor_state(gv, key)["resolved"]:
        return "Already resolved this turn"
    return None


def resolve(gv: dict, key: str, resolver: Optional[str], adj: dict, roll: Callable[[int], List[int]]) -> dict:
    """Who rolls, the dice, the totals and the winner (_pipMinorDoResolve)."""
    m, st, adj = MINORS[key], minor_state(gv, key), adj or {}
    tie = m["act"] + m["deact"]
    bonus = {p: 0 for p in MAJORS}
    hungary_bonus = None
    if key == "poland":
        hu = minor_state(gv, "hungary")["control"]
        if hu:
            bonus[hu] += 1
            hungary_bonus = hu
    eff = {p: st["infl"][p] + bonus[p] + (adj.get(p) or 0) for p in MAJORS}
    rollers = [p for p in MAJORS if eff[p] >= eff[resolver]] if resolver else list(MAJORS)
    out = {"rollers": rollers, "eff": eff, "dice": [], "totals": {}, "tie": False, "outright": False,
           "hungary_bonus": hungary_bonus}
    if resolver and len(rollers) == 1:
        winner = resolver
        out["outright"] = True
    else:
        dice = list(roll(len(rollers)))
        tot = {p: dice[i] + eff[p] for i, p in enumerate(rollers)}
        best = max(tot.values())
        topped = [p for p in rollers if tot[p] == best]
        winner = next((p for p in tie if p in topped), topped[0])
        out.update(dice=dice, totals=tot, tie=len(topped) > 1)
    out.update(winner=winner, activates=winner in m["act"])
    return out


def apply(gv: dict, key: str, resolver: Optional[str], adj: dict, roll: Callable[[int], List[int]]) -> Tuple[dict, dict]:
    """The whole resolution on a copy of the game's variables: (new gv, what the journal says)."""
    gv = copy.deepcopy(gv or {})
    res = resolve(gv, key, resolver, adj, roll)
    st = minor_state(gv, key)
    prev = st["control"]
    control = res["winner"] if res["activates"] else None
    raw = dict(gv.get("pip_minors")) if isinstance(gv.get("pip_minors"), dict) else {}
    raw[key] = {"infl": dict(st["infl"]), "resolved": True, "control": control, "init": dict(st["init"])}
    gv["pip_minors"] = raw
    religion = None
    if key != "fatimids" and control:
        rel = religion_state(gv)
        new_rel = major_religion(control, rel["schism"])
        if rel["minors"][key] != new_rel:
            rs = dict(gv.get("pip_religion")) if isinstance(gv.get("pip_religion"), dict) else {}
            rs["schism"] = rel["schism"]
            rs["minors"] = dict(rel["minors"], **{key: new_rel})
            gv["pip_religion"] = rs
            religion = new_rel
    journal = dict(res, minor=key, name=MINORS[key]["name"], resolver=resolver,
                   adj={k: v for k, v in (adj or {}).items() if v}, control=control, previous_control=prev,
                   religion=religion)
    return gv, journal

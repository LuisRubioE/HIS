"""TM: dismounting cavalry (5.3 of the printed rulebook; 15.1 steps 3 and 4),
on the server (the owner's request, 30 November 2026).

"A player may choose to dismount a cavalry unit, swapping it for a regular of
the same power at any time (even just before combat), but this action is
irreversible." In an assault cavalry rolls no dice, "although there is a
possibility of irreversible dismount by the cavalry units at this time" (for the
attacker, step 3; for the defender, step 4).

The swap re-makes the two stacks with the pool's counters (the same change-making
as a loss or a deployment): the cavalry stack loses n, the regulars (infantry on
its regular side; a minor power's regulars) gain n. While a move, battle or
assault is being resolved in a space, the moving or assaulting stack keeps its
cavalry there (its formation was chosen with it; the attacker dismounts in the
assault's own dialog, before it starts); the others may dismount.
"""
import copy
from typing import Optional, Tuple

from . import engagement as E
from . import moves as mv
from . import spring as sp


def regular_class(power: str) -> Optional[str]:
    cat = sp._d()["catalog"]
    if any(c.get("power") == power and c.get("unit") == "inf" for c in cat.values()):
        return f"{power}|inf|R"
    if any(c.get("power") == power and c.get("unit") == "reg" and not c.get("special") for c in cat.values()):
        return f"{power}|reg|"
    return None


def cavalry_at(gv, sid: str, power: str) -> int:
    return sum(int(m.get("v") or 0) for m in E._ms(gv)
               if m.get("kind") == "unit" and m.get("space") == sid and sp._cls(m) == f"{power}|cav|")


def dismount(gv: dict, sid: str, power: str, n: int, engaged_ok: bool = False) -> Tuple[dict, dict]:
    """n cavalry units of power in sid become regulars: (new gv, what, for the journal)."""
    if not isinstance(n, int) or n < 1:
        raise E.Refused("Dismount at least one cavalry unit")
    have = cavalry_at(gv, sid, power)
    if n > have:
        raise E.Refused(f"There {'is' if have == 1 else 'are'} only {have} cavalry of that power there")
    reg = regular_class(power)
    if not reg:
        raise E.Refused("That power has no regulars to dismount into")
    st = E.state(gv)
    if st and not engaged_ok and sid in (st.get("to"), st.get("from")) and power in (st.get("powers") or []):
        raise E.Refused("That stack is moving or assaulting there: dismount in the assault's dialog, before it starts")
    ms = copy.deepcopy(E._ms(gv))
    regs = sum(int(m.get("v") or 0) for m in ms if m.get("kind") == "unit" and m.get("space") == sid and sp._cls(m) == reg)
    nxt = sp._remake(ms, f"{power}|cav|", [(sid, have - n)])
    nxt = sp._remake(nxt, reg, [(sid, regs + n)]) if nxt is not None else None
    if nxt is None:
        raise E.Refused("The counter pool cannot make that change")
    return dict(gv, tm_markers=nxt), {"place": mv.place_name(sid), "power": power, "n": n}


def convert_picks(picks: list, power: str, n: int) -> list:
    """An assault's formation after dismounting n of its cavalry: the cavalry pick
    smaller, the regulars' larger."""
    reg = regular_class(power)
    out, added = [], False
    for p in picks:
        p = dict(p)
        if p.get("cls") == f"{power}|cav|":
            p["n"] -= n
            if p["n"] <= 0:
                continue
        if p.get("cls") == reg:
            p["n"] += n
            added = True
        out.append(p)
    if not added:
        out.append({"cls": reg, "n": n})
    return out


def refit(gv: dict, sid: str, power: str) -> dict:
    """5.3: "at any time", so also while something is asked about that stack: the cavalry that is no
    longer there is the regulars it became in the open question (the losses to the Plague, 13.1; an
    interception, avoiding battle, the losses of a battle...). The same gv if nothing asked about it."""
    cav, have = f"{power}|cav|", cavalry_at(gv, sid, power)

    def now(picks):
        k = sum(int(p.get("n") or 0) for p in picks or [] if p.get("cls") == cav) - have
        return convert_picks(picks, power, k) if k > 0 else picks

    out = dict(gv)
    pend = gv.get("tm_plague")
    if isinstance(pend, dict) and pend.get("from") == sid:
        out["tm_plague"] = dict(pend, picks=now(pend.get("picks")))
    spring = gv.get("tm_spring")
    if isinstance(spring, dict) and spring.get("plague"):
        pl = spring["plague"]
        rolls = {p: dict(r, picks=now(r.get("picks"))) if r.get("origin") == sid else r for p, r in pl["rolls"].items()}
        plans = [dict(x, units=E.by_class(now([{"cls": c, "n": int(n or 0)} for c, n in x["units"].items() if int(n or 0) > 0])))
                 if x.get("origin") == sid and x.get("units") else x for x in pl["plans"]]
        out["tm_spring"] = dict(spring, plague=dict(pl, rolls=rolls, plans=plans))
    st = E.state(gv)
    if st:
        st = copy.deepcopy(st)
        ask = st.get("pending") or {}
        if ask.get("avail") and (ask.get("space") or st.get("to")) == sid:
            ask["avail"] = now(ask["avail"])
        lo = st.get("losses") or {}
        if lo.get("space") == sid:
            if lo.get("avail"):
                lo["avail"] = now(lo["avail"])
            if lo.get("plague"):
                lo["plague"]["picks"] = now(lo["plague"]["picks"])
        inside = ((st.get("battle") or {}).get("relief") or {}).get("inside")
        if inside and st.get("to") == sid:
            st["battle"]["relief"]["inside"] = now(inside)
        out["tm_engagement"] = st
    from . import events as EV
    return EV.refit_deploy(out)

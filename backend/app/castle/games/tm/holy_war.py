"""TM-079 Holy War: the unit trade in its combats.

  "The Muslim may declare war on a major or minor power at no cost and then
  takes 6 CP of actions. If a field battle or assault occurs as part of these
  CP, the Muslim may eliminate one of his own infantry or cavalry units in
  exchange for eliminating one opposing unit of the same type, either before
  or after the combat."

The event grants "holy_war" on the Muslim's impulse (impulses.grant); while that
impulse lasts, in a field battle or assault (game_variables.tm_engagement, its
"battle" part) where the Muslim is one of the sides, he may trade once: one of
his own infantry (regular or militia) for one opposing infantry, or a cavalry
for a cavalry, both of the Muslim's choice. Before the combat (until the Combat
cards) or after it (once its casualties are taken, or the sequence is over);
never in the middle of it.

CASTLE's readings: "infantry" covers regulars and militia alike, and the Muslim
chooses the opposing unit (the card names no one else); one trade a combat. He is asked before
the dice and after the casualties (battle.offer_trade); after an assault, once it ends.
"""
from typing import Dict, List, Optional

from . import engagement as E
from . import impulses as IMP
from . import moves as mv

GRANT = "holy_war"
MUSLIM = "muslim"
DURING = {"b_catt", "b_cancel", "b_cdef", "b_roll", "b_after", "b_after_done", "b_losses", "b_pre_losses_done",
          "a_catt", "a_cancel", "a_cdef", "a_roll", "a_alhambra", "a_alhambra_done", "a_after", "a_after_done", "a_losses"}


ASKED = ("b_trade", "a_trade")                          # the Muslim is asked for it (battle.offer_trade)


def _too_late(st: dict) -> bool:
    """A field battle whose casualties are taken: he was asked then, and its outcome (step 9: the
    leaders captured, the retreat) has followed. An assault offers it again once it ends."""
    b = st.get("battle") or {}
    return bool(b.get("trade_after")) and st.get("step") not in ASKED + ("b_capture",)


def _cat(kind: str) -> Optional[str]:
    return "cav" if kind == "cav" else ("inf" if kind in ("reg", "mil") else None)


def active(gv, turn: int) -> bool:
    imp = IMP.impulse_of(gv.get("tm_impulse"), turn)
    return bool(imp and imp.get("player") == MUSLIM and (imp.get("grants") or {}).get(GRANT))


def _sides(gv, st: dict):
    """(the Muslim's powers, the opposing powers) of the combat, or None if the Muslim is not in it."""
    b = (st or {}).get("battle") or {}
    att, dfn = b.get("att") or {}, b.get("def") or {}
    if att.get("player") == MUSLIM:
        return list(att.get("powers") or []), list(dfn.get("powers") or [])
    if MUSLIM in (dfn.get("players") or []):
        mine = [q for q in dfn.get("powers") or [] if E.power_player(gv, q) == MUSLIM]
        return mine, list(att.get("powers") or [])
    return None


def _units(gv, sid: str, powers) -> List[dict]:
    from . import battle as B
    return [{"cls": c, "n": n, "cat": _cat(k)} for c, n, k in B._classes(gv, sid, powers) if _cat(k)]


def offer(gv, turn: int) -> Optional[Dict]:
    """What the Muslim may trade now, for the page: space, his units, the opposing ones; None if nothing."""
    st = gv.get("tm_engagement") or {}
    sides = _sides(gv, st)
    if not active(gv, turn) or not sides or st.get(GRANT) or st.get("turn") != turn or st.get("step") in DURING \
            or _too_late(st):
        return None
    sid = st.get("to")
    mine, theirs = _units(gv, sid, sides[0]), _units(gv, sid, sides[1])
    cats = {u["cat"] for u in mine} & {u["cat"] for u in theirs}
    if not cats:
        return None
    return {"space": sid, "place": mv.place_name(sid), "id": st.get("id"),
            "mine": [u for u in mine if u["cat"] in cats], "theirs": [u for u in theirs if u["cat"] in cats],
            "when": st["pending"]["when"] if st.get("step") in ASKED and st.get("pending") else
            "after" if st.get("step") == "done" or st.get("step", "").endswith(("retreat", "retreat_ask", "siege",
                                                                                        "capture", "result", "sack",
                                                                                        "pursuit", "break_ask")) else "before"}


def trade(gv, turn: int, own: str, theirs: str) -> Dict:
    """In place on gv: one of the Muslim's units for one opposing unit of the same type. Raises E.Refused."""
    st = gv.get("tm_engagement") or {}
    sides = _sides(gv, st)
    if not active(gv, turn):
        raise E.Refused("Only in the impulse of Holy War (TM-079)")
    if not sides or st.get("turn") != turn:
        raise E.Refused("No field battle or assault of the Muslim in this impulse")
    if st.get(GRANT):
        raise E.Refused("Holy War: one trade in each combat")
    if st.get("step") in DURING:
        raise E.Refused("Holy War: before or after the combat, not during it")
    if _too_late(st):
        raise E.Refused("Holy War: the trade after the combat is made when it is asked, before its outcome")
    sid = st["to"]
    mine = {u["cls"]: u for u in _units(gv, sid, sides[0])}
    opp = {u["cls"]: u for u in _units(gv, sid, sides[1])}
    if own not in mine or theirs not in opp:
        raise E.Refused("Choose one of your infantry or cavalry units there, and an opposing one")
    if mine[own]["cat"] != opp[theirs]["cat"]:
        raise E.Refused("Holy War: a unit of the same type (infantry for infantry, cavalry for cavalry)")
    lost_own = E.describe(gv, sid, [{"cls": own, "n": 1}])
    lost_their = E.describe(gv, sid, [{"cls": theirs, "n": 1}])
    new, extra = E.remove_units(gv, sid, [{"cls": own, "n": 1}, {"cls": theirs, "n": 1}])
    gv.clear()
    gv.update(new)
    st = dict(st)
    st[GRANT] = True
    if st.get("step") in ASKED:                       # the question is answered: the combat goes on (the route advances it)
        st["step"], st["waiting"], st["pending"] = st["battle"]["trade_then"], [], None
    gv["tm_engagement"] = st
    return {"space": sid, "place": mv.place_name(sid), "own": lost_own, "theirs": lost_their,
            **({"extra": E.short_note(extra)} if extra else {})}

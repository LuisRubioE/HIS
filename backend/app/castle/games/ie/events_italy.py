"""Imperial Elegy: the Italy card (IE-030), the Italian Minor Power Table (22.1), the unification
(22.1.5, 22.2) and the Kingdom of Italy Table (22.3.1). A step of events.py, like any card's event;
an Italian war of unification won rolls for the unification through `unification_war` (22.1.6)."""
from typing import List, Optional

from . import control as C
from . import nonplayer as NP
from .events import Ev, View, PLAYERS, cap, handler, pname, sname

STATES = ("sardinia", "two_sicilies")
EAST_MED = ("rhodes", "cyprus")


def italian(v: View) -> List[str]:
    return v.spaces(lambda s: v.b.spaces[s].get("unif") == "italy")


def by_player(v: View) -> List[str]:
    return [s for s in italian(v) if v.ctl.owner(s) in PLAYERS]


@handler("IE-030")
def italy(e: Ev) -> None:
    if e.see(lambda v: v.ctl.italy_unified):
        return kingdom(e)
    dom = e.see(lambda v: (C.flashpoints(v.ms).get("italy") or {}).get("dominator"))
    drm = 0
    if dom in PLAYERS and e.yes(dom, "you dominate the Italy flashpoint: a -2 to the die", "Apply -2", "No modifier",
                                rule="22.1", default="no"):
        drm = -2
    d = e.die("Italian Minor Power Table (22.1)")
    r = d + drm
    e.say(f"Italian Minor Power Table: die {d}" + (f" {drm} = {r}" if drm else ""))
    if r <= 0:
        return lost_dream(e)
    if r == 1:
        return uprising(e)
    if r <= 3:
        return petition(e)
    if r <= 5:
        return internal_war(e)
    nationalist_wave(e)


def lost_dream(e: Ev) -> None:
    from ... import models as cm

    def f():
        i = e.db.get(cm.CastleGameCardInstance, int(e.ev.get("inst") or 0))
        if i is not None:
            i.state = "removed"
            e.db.flush()
        return True
    e.rec("removed", f)
    e.say("A Lost Dream: the Italy card leaves the game")


def uprising(e: Ev) -> None:
    ss = e.see(lambda v: [s for s in by_player(v) if not v.ctl.in_rebellion(s)])
    if not e.see(by_player):
        e.say("Uprising, and no player controls an Italian space: Italy unifies at once (22.1.1)")
        return unify(e)
    s = e.space(e.who, "the Italian space that rises", ss, rule="22.1.1")
    if s:
        t = e.see(lambda v: next((t for t in NP.standing_types(v.b, "italy") if v.left(t) > 0), None))
        e.rebels(s, army=t)
    else:
        e.say("Uprising: every Italian space under a player is in rebellion already")


def petition(e: Ev) -> None:
    """22.1.2."""
    ops = e.see(lambda v: [m for m in STATES if v.allies.get(m) in {v.ctl.owner(s) for s in by_player(v)}])
    m = e.ask(e.who, "the state whose alliance ends", [(x, f"{cap(pname(x))}") for x in ops], rule="22.1.2")
    if m:
        def f(v):
            p = v.allies.get(m)
            v.drop(lambda x: v.group(x) == "diplomacy" and x.get("face") and v.power(x) == p
                   and v.ctl.owner(x.get("space")) == m)
            return f"{cap(pname(p))}'s ally marker leaves {pname(m)}"
        e.do("ally_off", f)

    def box(v):
        if any(x.get("type") == "card_plus1" and x.get("space") == "event.italy" for x in v.ms):
            return "The Italian unification box has its +1 card marker already"
        v.put("card_plus1", "event.italy")
        return "Italy looks for a foreign power: a +1 card marker for the winner of an Italian war of unification (22.1.2)"
    e.do("box", box, loc=False)


def _state(e: Ev, msg: str) -> Optional[str]:
    """Sardinia-Piedmont or the Two Sicilies: a state that still stands."""
    ms = e.see(lambda v: [m for m in STATES if v.independent(m)])
    return e.ask(e.who, msg, [(m, cap(pname(m))) for m in ms], rule="22.1")


def _free_keys(v: View, m: str) -> List[str]:
    return [s for s in italian(v) if v.b.is_key(s) and v.ctl.owner(s) not in PLAYERS and v.ctl.owner(s) != m]


def _take(e: Ev, sid: str, m: str) -> None:
    def f(v):
        k = v.drop(lambda x: x.get("space") == sid and v.group(x) == "army" and v.power(x) not in PLAYERS)
        return f"The army of {pname(v.power(k[0]))} is eliminated" if k else None
    e.do("army_off", f, loc=False)
    e.control(sid, m)


def internal_war(e: Ev) -> None:
    m = _state(e, "an internal Italian war: the state that grows")
    if not m:
        return e.say("Neither Sardinia-Piedmont nor the Two Sicilies stands: no internal war")

    def gain(v):
        from .influence import named_space
        home = named_space(v.ms, m) or next((s for s in italian(v) if v.ctl.owner(s) == m), None)
        out = []
        army = next((t for t in NP.standing_types(v.b, m) if v.left(t) > 0), None)
        ship = "m_piedmont_sq" if m == "sardinia" else "m_naples_sq"
        if v.left(ship) <= 0:
            ship = "m_generic_sq" if v.left("m_generic_sq") > 0 else None
        for t, what in ((army, "an army"), (ship, "a naval squadron")):
            if t and home:
                v.put(t, home, **({"minor": m} if t.startswith("m_generic") else {}))
                out.append(what)
        return f"{cap(pname(m))} gains {' and '.join(out) or 'nothing: no counter left (4.2)'}"
    e.do("gain", gain, loc=False)
    near = e.see(lambda v: [s for s in _free_keys(v, m) if any(v.ctl.owner(n) == m for n in v.b.land.get(s, ()))])
    s = e.space(e.who, f"the neighbouring key {pname(m)} takes", near, rule="22.1.3")
    if s:
        _take(e, s, m)
    if e.see(lambda v: max(sum(1 for s in italian(v) if v.b.is_key(s) and v.ctl.owner(s) == x) for x in STATES)) >= 3:
        unification_roll(e)


def nationalist_wave(e: Ev) -> None:
    m = _state(e, "a nationalist wave: the state that rides it")
    if m:
        for k in range(2):
            s = e.space(e.who, f"key {k + 1} of 2 that {pname(m)} takes", e.see(lambda v: _free_keys(v, m)), rule="22.1.4")
            if s:
                _take(e, s, m)
    unification_roll(e)


def unification_roll(e: Ev, winner: Optional[str] = None) -> None:
    """22.1.5."""
    r = e.see(lambda v: {"none": not by_player(v),
                         "keys": max([sum(1 for s in italian(v) if v.b.is_key(s) and v.ctl.owner(s) == m)
                                      for m in C.ITALIAN_MINORS] or [0])})
    d = e.die("Italian unification (22.1.5): 7 or more")
    t = d + (2 if r["none"] else 0) + r["keys"]
    e.say(f"Italian unification: die {d}" + (" +2 (no player in Italy)" if r["none"] else "") + f" +{r['keys']} (keys of the "
          f"largest state) = {t}: " + ("Italy unifies" if t >= 7 else "not yet"))
    if t >= 7:
        unify(e, winner)


def unify(e: Ev, winner: Optional[str] = None) -> None:
    """22.2."""
    def f(v):
        rng_roll = _roller(e)
        sp = italian(v)
        for s in sp:
            v.drop(lambda m, s=s: m.get("space") == s and (v.group(m) in ("diplomacy", "minor_control", "imp")
                                                           or (v.group(m) == "influence" and not m.get("face"))))
        v.drop(lambda m: v.power(m) in C.ITALIAN_MINORS or m.get("minor") in C.ITALIAN_MINORS)
        it = v.one("italy_unified")
        if it is None:
            it = v.put("italy_unified", "event.italy")
        it["face"] = 1
        v.drop(lambda m: m.get("type") == "fp_italy")
        for t in ("m_italy_army_1", "m_italy_army_2", "m_italy_army_3"):
            # a rebel Italian army's counter comes back to the kingdom's own (22.2)
            v.drop(lambda m, t=t: m.get("type") == t)
            v.put(t, "rome")
        if v.left("m_italy_sq") > 0:
            v.put("m_italy_sq", "naples")
        for t in ("italy_alliance", "italy_mpit_ta", "italy_mpit_te", "italy_mpit_neutral"):
            v.drop(lambda m, t=t: m.get("type") == t)
        v.put("italy_alliance", _neutral_box())
        for k in ("ta", "te", "neutral"):
            v.put(f"italy_mpit_{k}", f"mpit.italy.{1 if k == 'neutral' else 0}")
        v.fresh()
        rep = NP.italy(v.ms, rng_roll, v.b, v.gv)
        return ["Italy is unified (22.2): every Italian space no player holds joins the kingdom", NP.text([], rep, v.b)]
    e.do("unify", f)
    for s in e.see(lambda v: [s for s in italian(v) if v.ctl.owner(s) == "italy"
                              and any(v.power(m) in PLAYERS for m in v.at(s) if v.group(m) in ("army", "ef", "ec", "naval"))]):
        e.displace(s, ["italy"])
    if winner:
        n = e.ask(winner, "2 free CP to influence Italy on the MPIT (22.2)",
                  [("ta", "The Triple Alliance"), ("te", "The Triple Entente"), ("neutral", "Neutrality"), ("no", "None")],
                  rule="22.2")
        if n and n != "no":
            influence_italy(e, n, 2)


def _neutral_box() -> str:
    from .alliances import BOXES
    return BOXES[2]


def _roller(e: Ev):
    from . import end_db as END
    rng = END._rng(e.db, e.game)
    return lambda n, why: rng.die(int(n), why=why)


def influence_italy(e: Ev, kind: str, n: int) -> None:
    from .war import mpit_add

    def f(v):
        v.need(f"italy_mpit_{kind}")
        r = mpit_add(v.ms, "italy", kind, n)
        nm = {"ta": "Triple Alliance", "te": "Triple Entente", "neutral": "neutral"}[kind]
        return f"Italy's {nm} influence {r[0]} → {r[1]}" if r else "Italy has no influence markers on the Major Power Influence Track"
    e.do("mpit", f, loc=False)


@handler("unification_war")
def unification_war(e: Ev) -> None:
    """22.1.6: the winner of an Italian war of unification rolls for the unification, and takes the +1 card marker."""
    def f(v):
        m = next((m for m in v.ms if m.get("type") == "card_plus1" and m.get("space") == "event.italy"), None)
        if m is None:
            return None
        v.drop(lambda x: x is m)
        from . import stability as STAB
        STAB.take_card_marker(v.ms, e.who, "card_plus1")
        return f"{cap(pname(e.who))} takes the +1 card marker of the Italian unification box (22.1.2)"
    e.do("prize", f, loc=False)
    if not e.see(lambda v: v.ctl.italy_unified):
        unification_roll(e, e.who)


# ── the Kingdom of Italy (22.3) ──────────────────────────────────────────────

def kingdom(e: Ev) -> None:
    d = e.die("Kingdom of Italy Table (22.3.1)")
    r = d + (1 if e.turn >= 5 else 0)
    e.say(f"Kingdom of Italy Table: die {d}" + (f" +1 (turn {e.turn}) = {r}" if e.turn >= 5 else ""))
    if r <= 2:
        e.say("The King vacillates")
        return influence_italy(e, "neutral", 2)
    if r <= 4:
        ss = e.see(lambda v: v.spaces(lambda s: v.b.spaces[s].get("type") == "navalbase" and v.ctl.owner(s) is None))
        s = e.space(e.who, "the naval base Italy takes", ss, rule="22.3.1")
        return e.control(s, "italy") if s else e.say("No uncontrolled naval base for Italy")
    if r > 6 and e.see(allied_with_ot):
        # 22.3.1: "If Italy and OT are allied, shift Italy into the neutral box and end this procedure"
        def leave(v):
            v.need("italy_alliance")["space"] = _neutral_box()
            return "Italy and the Ottoman Empire are allied: Italy shifts to the neutral box and attacks nobody (22.3.1)"
        return e.do("leave", leave, loc=False)
    if r <= 6 or not war_on_ot(e):
        extra_units(e)


def allied_with_ot(v: View) -> bool:
    from . import alliances as AL
    pos = [AL.POS.get((v.one(f"{p}_alliance") or {}).get("space"), 0) for p in ("italy", "ottoman")]
    return pos[0] * pos[1] > 0


def extra_units(e: Ev) -> None:
    from . import effects as EFF

    def f(v):
        out = []
        t = next((t for t in NP.RESERVE_ARMIES["italy"] if v.left(t) > 0), None)
        if t:
            v.put(t, NP.RESERVE_BOX["italy"])
            out.append("a reserve army")
        s = next((t for t in ("m_italy_sq", "m_italy_dn") if v.left(t) > 0
                  and (t != "m_italy_dn" or EFF.active(v.gv, "dreadnought"))), None)
        if s:
            port = next((p for p in NP.ITALY_PORTS if v.ctl.controller(p) == "italy"), NP.ITALY_PORTS[0])
            v.put(s, port)
            out.append(f"a {'squadron' if s.endswith('sq') else 'dreadnought'} in {sname(port)}")
        return "Italy gains " + (" and ".join(out) or "nothing: no counter left (4.2)") + " for good"
    e.do("extra", f, loc=False)


def war_on_ot(e: Ev) -> bool:
    """7 or more: Italy against the Ottomans. False: treated as a 5."""
    def look(v):
        base = v.spaces(lambda s: v.b.spaces[s].get("type") == "navalbase" and v.ctl.owner(s) == "ottoman"
                        and "east_med" in (v.b.spaces[s].get("ports") or ()))
        libya = v.ctl.owner("tripoli") == "ottoman" or v.ctl.owner("benghazi") == "ottoman"
        truce = any(m.get("type") == "italy_truce" and "ottoman" in str(m.get("space")) for m in v.ms) or \
            any(m.get("type") == "ottoman_truce" and "italy" in str(m.get("space")) for m in v.ms)
        return {"base": base, "tun": v.ctl.owner("tunisia") == "ottoman", "libya": libya, "truce": truce}
    r = e.see(look)
    if r["truce"] or not (r["base"] or r["tun"] or r["libya"]):
        e.say("Italy and the Ottoman Empire have a truce, or there is nothing to take: treated as a 5")
        return False
    b = e.space(e.who, "the Ottoman naval base Italy sets out to take", r["base"], rule="22.3.1")
    a = e.ask(e.who, "and in Africa", ([("tunisia", "Tunisia")] if r["tun"] else []) + ([("libya", "Libya")] if r["libya"] else []),
              rule="22.3.1")

    def drms(v):
        main = lambda s: (v.b.spaces.get(s) or {}).get("map") == "main" or s in ("north_atlantic", "baltic", "west_med",
                                                                                "east_med", "black_sea")
        n = lambda p: sum(1 for m in v.ms if v.group(m) == "naval" and v.power(m) == p and main(m.get("space")))
        afr = any(v.group(m) == "army" and v.power(m) == "ottoman" and v.cont(m.get("space")) == "africa" for m in v.ms)
        return [n("italy"), n("ottoman"), 2 if afr else 0]
    i, o, f = e.see(drms)
    d = e.die("Italy against the Ottoman Empire: 4 or more")
    t = d + i - o - f
    won = t >= 4
    e.say(f"Italy against the Ottoman Empire: die {d} +{i} (Italian naval units) -{o} (Ottoman naval units)"
          + (f" -{f} (an Ottoman army in Africa)" if f else "") + f" = {t}: " + ("Italy wins" if won else "Italy is beaten back"))
    if won:
        spaces = ([b] if b else []) + ({"tunisia": ["tunisia"], "libya": ["tripoli", "benghazi"]}.get(a) or [])
        for s in spaces:
            if e.see(lambda v: v.ctl.owner(s) == "ottoman"):
                e.control(s, "italy")
    return True

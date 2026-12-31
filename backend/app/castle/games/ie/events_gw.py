"""Imperial Elegy: the events of the Great War deck (IE-301 to IE-310; the combat and response cards of
that deck are in responses.py). Same engine as the others (events.py), with the Great War's own state:

  ie_seq["gw"]   sides, neutral, order, budget; stay_out {minor: the player it was allied with when the
                 war broke out}: 25.2.1, a pre-GW ally is not in the war until a card or the crisis brings it
  ie_seq["war"]  the GW turn's maneuver: budget, initiative, pressure [{p, done}] (IE-308, IE-309),
                 exhaustion {no} (IE-310), fresh {power: {by, no}} (a power that has just entered)
"""
import copy
from typing import Callable, List, Optional

from . import gw as G
from . import gw_db as GWDB
from . import tables as T
from . import effects as EFF
from . import gw_left as LEFT
from . import sequence_db as DB
from .events import PLAYERS, Ev, View, _de, _seat, cap, handler, pname
from .events_cards import gain_army, no_effect

NEUTRAL_MARK = "strictly_neutral"
SIDE = {"ta": -1, "te": 1}


def _change(e: Ev, name: str, fn: Callable):
    """The sequence's Great War changed in place by fn(gw, war), war None outside the Maneuver Step."""
    def step():
        st = copy.deepcopy(DB.get(e.game))
        r = fn(st["gw"], st.get("war") if (st.get("war") or {}).get("kind") == "gw" else None)
        DB.save(e.db, e.game, st)
        GWDB._wb_markers(e.db, e.game, dict((st.get("war") or st["gw"]).get("budget") or {}))
        return r
    return e.rec(name, step)


def _gw(v: View) -> dict:
    return (v.gv.get("ie_seq") or {}).get("gw") or {}


def _war(v: View) -> dict:
    w = (v.gv.get("ie_seq") or {}).get("war") or {}
    return w if w.get("kind") == "gw" else {}


def at_war(v: View) -> List[str]:
    return [p for p in GWDB._belligerents(_gw(v)) if p in PLAYERS]


def members(v: View, a: str) -> List[str]:
    out = set(_gw(v).get("surrendered") or [])
    return [p for p in G.players_of(_gw(v).get("sides") or {}, a) if p not in out]


def _note_fresh(e: Ev, gw: dict, war: Optional[dict], who: str) -> None:
    """"their units cannot move or attack until after the active player's next impulse"."""
    (gw if war is None else war).setdefault("fresh", {})[who] = {"by": e.who, "no": (war or {}).get("impulse_no")}


# ── IE-301 Minor Power Entry ─────────────────────────────────────────────────

def minors(v: View) -> List[str]:
    """The minor powers still out of the war: on the map, on no side, with no strict neutrality marker."""
    rel = v.rel()
    shut = {v.ctl.owner(m["space"]) for m in v.ms if m.get("type") == NEUTRAL_MARK}
    names = {v.ctl.owner(s) for s in v.b.spaces} - set(PLAYERS) - {None, "usa", "italy", "rebels", "minor"}
    return sorted((m for m in names if m not in shut and not rel.belligerent(m) and v.named(m)), key=pname)


def sides_for(v: View, minor: str) -> List[str]:
    """It never fights its pre-GW ally, but for the Balkan powers (IE-301, 25.2.1)."""
    out = [a for a in G.ALLIANCES if members(v, a)]
    a = G.side_of(_gw(v).get("sides") or {}, v.allies.get(minor))
    return out if a is None or minor in T.BALKAN_STATES.values() else [x for x in out if x == a]


@handler("IE-301")
def minor_power_entry(e: Ev) -> None:
    r = e.see(lambda v: {"all": minors(v), "can": [m for m in minors(v) if sides_for(v, m)],
                         "marks": v.left(NEUTRAL_MARK)})
    a = e.ask(e.who, "choose", ([("enter", "A minor power joins the war (on a 3 or more)")] if r["can"] else [])
              + ([("neutral", "A minor power is strictly neutral")] if r["all"] and r["marks"] > 0 else []))
    if a is None:
        return no_effect(e, "no minor power is out of the war")
    if a == "neutral":
        m = e.ask(e.who, "the minor power that stays strictly neutral", [(x, cap(pname(x))) for x in r["all"]])

        def mark(v):
            v.put(NEUTRAL_MARK, v.named(m))
            return f"{cap(pname(m))} is strictly neutral: it cannot join the Great War"
        return e.do("neutral", mark, loc=False)
    m = e.ask(e.who, "the minor power that may join the war", [(x, cap(pname(x))) for x in r["can"]])
    a = e.ask(e.who, f"the side {pname(m)} would join", [(x, cap(G.ALLIANCE_LABEL[x])) for x in e.see(lambda v: sides_for(v, m))])
    d = e.die(f"{pname(m)} joins the war on a 3 or more")
    if d < 3:
        return e.say(f"Die {d}: {pname(m)} stays out of the war")
    e.say(f"Die {d}: {pname(m)} joins {G.ALLIANCE_LABEL[a]}")
    p = e.player(e.who, f"the power that controls {pname(m)}", e.see(lambda v: members(v, a)))
    e.ally(p, m)
    _change(e, "enter", lambda gw, war: ((gw.get("stay_out") or {}).pop(m, None), _note_fresh(e, gw, war, m)) and None)
    gain_army(e, m)
    e.say(f"The units of {pname(m)} neither move nor attack until {pname(e.who)}'s next impulse is over")


# ── IE-302 Major Power Entry, and the US at the committed box (32.1, 32.2) ───

def us_out(v: View) -> bool:
    return v.one("usa_alliance") is not None and G.side_of(_gw(v).get("sides") or {}, "usa") is None


def italy_out(v: View) -> bool:
    return v.ctl.italy_unified and G.side_of(_gw(v).get("sides") or {}, "italy") is None


def _to_track(v: View, t: str, sid: str) -> None:
    m = v.one(t)
    if m is None:
        v.put(t, sid)
    else:
        m["space"] = sid


def major_joins(e: Ev, who: str, a: str) -> None:
    """The US (32.1) or Italy (32.2) enters the war: its tracks, its units, its place in the order (26.3)."""
    dn = e.see(lambda v: bool(EFF.active(v.gv, "dreadnought", v.turn)))

    def f(v):
        out = [f"{cap(pname(who))} joins the Great War on the side of {G.ALLIANCE_LABEL[a]}"]
        for t in ("stability", "manpower"):
            _to_track(v, f"{who}_{t}", f"gw.{t}.3")
        if who == "usa":
            put = []
            for t in ("m_usa_army_1", "m_usa_army_2", "m_usa_army_3", "m_usa_sq", "m_usa_sq") + (("m_usa_dn", "m_usa_dn") if dn else ()):
                v.drop(lambda m, t=t: m.get("type") == t and m.get("space") not in v.b.spaces and m.get("space") not in v.b.seas)
                if v.left(t) > 0:
                    v.put(t, "the_south")
                    put.append(t)
            armies = sum(1 for t in put if "army" in t)
            out.append(f"{armies} US armies and {len(put) - armies} naval units come to the South")
        return out
    e.do("joins", f, loc=False)
    cp = 1 if who == "usa" else G.BUDGET_FIXED[who]

    def seq(gw, war):
        gw["sides"][a] = list(gw["sides"].get(a) or []) + [who]
        gw["neutral"] = [p for p in gw.get("neutral") or [] if p != who]
        order = [p for p in gw.get("order") or [] if p != who]
        gw["order"] = [p for p in order if p != "italy"] + ([who, "italy"] if "italy" in order else [who])
        _note_fresh(e, gw, war, who)
        if war is not None:
            side = "attacker" if a == "ta" else "defender"
            war["sides"][side] = list(war["sides"].get(side) or []) + [who]
            init = [p for p in war.get("initiative") or [] if p != who]
            war["initiative"] = [p for p in init if p != "italy"] + ([who, "italy"] if "italy" in init else [who])
            war.setdefault("budget", {})[who] = cp
    _change(e, "enter", seq)
    e.say(f"{cap(pname(who))} has {cp} CP this GW turn; its units neither move nor attack until {pname(e.who)}'s next "
          "impulse is over")


def us_shift(e: Ev, a: str) -> None:
    if not e.see(us_out):
        return e.say("The US is not on the Alliance Track, or already in the war: it does not shift")
    e.shift("usa", SIDE[a])
    if e.see(lambda v: (v.one("usa_alliance") or {}).get("space")) == f"alliance.{a}_committed":
        major_joins(e, "usa", a)


@handler("IE-302")
def major_power_entry(e: Ev) -> None:
    r = e.see(lambda v: {"italy": italy_out(v), "usa": us_out(v)})
    if not (r["italy"] or r["usa"]):
        def swap():
            from ... import models as cm
            inst = e.db.get(cm.CastleGameCardInstance, int(e.ev.get("inst") or 0))
            if inst is not None and inst.state == "discarded":
                inst.state = "removed"
            try:
                _de().draw_card(e.db, e.game, _seat(e.game, e.who), e.uid, e.uname, deck_type="gw")
            except ValueError as x:
                e._log(f"No card drawn ({x})")
            return True
        e.say("Neither Italy nor the US can join the war: the card leaves the game and another is drawn")
        return e.rec("draw", swap)
    who = e.ask(e.who, "the power that shifts", ([("italy", "Italy (it joins on a 4 or more)")] if r["italy"] else [])
                + ([("usa", "The US")] if r["usa"] else []))
    a = e.ask(e.who, f"towards which alliance {pname(who)} shifts", [(x, cap(G.ALLIANCE_LABEL[x])) for x in G.ALLIANCES])
    if who == "usa":
        return us_shift(e, a)
    d = e.die("Italy joins on a 4 or more")
    if d < 4:
        return no_effect(e, f"die {d}: Italy stays out of the war")
    e.say(f"Die {d}: Italy shifts into {G.ALLIANCE_LABEL[a]}")
    e.do("italy", lambda v: _to_track(v, "italy_alliance", f"alliance.{a}_aligned"), loc=False)
    major_joins(e, "italy", a)


# ── IE-305 Capable Commander, as an event ────────────────────────────────────

@handler("IE-305")
def capable_commander(e: Ev) -> None:
    from . import cards as CARDS
    down = e.see(lambda v: sorted((n, r.get("holder")) for n, r in (_gw(v).get("combat") or {}).items() if not r.get("face_up")))
    n = e.ask(e.who, "the face-down combat card that turns face up",
              [(n, f"{(CARDS.get(n) or CARDS.Card(n, 'gw')).name}: {cap(pname(h))}") for n, h in down])
    if n is None:
        return no_effect(e, "no Great War combat card is face down")
    _change(e, "flip", lambda gw, war: LEFT.turn_up(e.db, e.game, gw["combat"][n], n))
    e.say(f"{(CARDS.get(n) or CARDS.Card(n, 'gw')).name} is face up: {pname(dict(down)[n])} may play it")


# ── IE-307 Submarines ────────────────────────────────────────────────────────

def blockaded(rel, powers) -> List[str]:
    from .loc import Loc
    return [p for p in powers if Loc(rel, p).blockaded()]


@handler("IE-307")
def submarines(e: Ev) -> None:
    def look(v):
        shut = set(blockaded(v.rel(), at_war(v))) | set(_gw(v).get("blockaded") or [])
        ps = [p for p in at_war(v) if p not in shut]
        mine = G.side_of(_gw(v)["sides"], e.who)
        return sorted(ps, key=lambda p: mine is not None and G.side_of(_gw(v)["sides"], p) == mine)
    ps = e.see(look)
    if not ps:
        return no_effect(e, "every power at war is blockaded, or was last turn")
    p = e.ask(e.who, "the player the submarines hunt", [(x, cap(pname(x))) for x in ps])
    drm = int(e.ask(e.who, "the modifier to the die, before rolling (4 or more: 2 CP; 6 or more: the US shifts towards "
                           f"the side of {pname(p)} too)", [("0", "None"), ("2", "+2"), ("-2", "−2")]))
    d = e.die("submarines")
    total = d + drm

    def hit(gw, war):
        b = (war or gw).setdefault("budget", {})
        was = int(b.get(p) or 0)
        now = max(0, was - 1)
        if total >= 4 and now > 1:
            now -= 1
        b[p] = now
        return [was, now]
    was, now = _change(e, "hit", hit)
    e.say(f"Die {d}" + (f" {drm:+d} = {total}".replace("-", "−") if drm else "") + f": {pname(p)}'s war budget {was} → {now}")
    if total >= 6:
        us_shift(e, e.see(lambda v: G.side_of(_gw(v)["sides"], p)))


# ── IE-308, IE-309 Political Pressure ────────────────────────────────────────

def faces_an_army(v: View, p: str) -> bool:
    """An army of p next to an enemy army (or in the same space: a trench battle)."""
    rel = v.rel()
    enemy = {s for s in v.b.spaces if any(u["group"] == "army" for u in rel.enemy_units(p, s))}
    return any(m.get("space") in v.b.spaces and v.group(m) == "army" and v.power(m) == p
               and (m["space"] in enemy or enemy & set(v.b.land[m["space"]])) for m in v.ms)


@handler("IE-308", "IE-309")
def political_pressure(e: Ev) -> None:
    ps = e.see(lambda v: [p for p in at_war(v) if int((_war(v).get("budget") or {}).get(p) or 0) >= 2 and faces_an_army(v, p)])
    if not ps:
        return no_effect(e, "no player with a war budget of 2 or more has an army next to an enemy's")
    p = e.player(e.who, "the player that must attack this GW turn", ps)

    def f(gw, war):
        war.setdefault("pressure", []).append({"p": p})
    _change(e, "pressure", f)
    e.say(f"{cap(pname(p))} must fight a land battle as the attacker, or occupy an empty enemy key, before this GW turn "
          "ends: else it loses 1 stability")


def attacked(war: Optional[dict], p: str) -> None:
    """The attack of p meets the pressure put on it before."""
    for x in (war or {}).get("pressure") or []:
        if x["p"] == p:
            x["done"] = True


def pressure_due(db, game, war: dict) -> List[str]:
    """At the end of the GW turn: the players that did not attack, those no longer next to an enemy army apart."""
    v = View(db, game)
    out = []
    for x in war.get("pressure") or []:
        if not x.get("done") and x["p"] in at_war(v):
            if faces_an_army(v, x["p"]):
                out.append(GWDB._stab(db, game, x["p"], -1, "it did not attack (Political Pressure)"))
            else:
                out.append(f"{cap(pname(x['p']))} has no enemy army next to its own: Political Pressure is void")
    return out


# ── IE-310 Exhaustion ────────────────────────────────────────────────────────

@handler("IE-310")
def exhaustion(e: Ev) -> None:
    r = e.see(lambda v: {"turn": int(_gw(v).get("war_turn") or 0), "neutral": bool(_gw(v).get("neutral"))})
    if not r["turn"]:
        return no_effect(e, "GW turn 0")
    a = e.ask(e.who, "choose", [("defeats", "The decisive defeats of this GW turn cost 2 stability instead of 1, from the end "
                                            "of this impulse")]
              + ([("vp", "Every player at war loses 1 VP")] if r["neutral"] else []))
    if a == "defeats":
        _change(e, "exhaustion", lambda gw, war: war is not None and war.update(exhaustion={"no": int(war.get("impulse_no") or 0)}))
        return e.say("From the end of this impulse, a decisive defeat costs 2 stability this GW turn")

    def f(v):
        out = []
        for p in at_war(v):
            m, was = v.one(f"{p}_vp"), v.track(f"{p}_vp")
            if m is None or was is None:
                out.append(f"{cap(pname(p))} has no VP marker on its track: it is at 0 VP already")
                continue
            m["space"] = f"vp.{max(0, was - 1)}"
            out.append(f"{cap(pname(p))} VP {was} → {max(0, was - 1)}")
        return out
    e.do("vp", f, loc=False)

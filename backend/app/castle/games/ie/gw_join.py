"""Imperial Elegy, who joins the Great War and how, on the engine of gw_ask.py:

  gw_empty         25.2.2  an alliance with no player
  gw_crisis_sides  23.3, 23.5  what the crisis leaves to choose: the Balkan states, the bordering nation,
                   the neutral players drawn in
  gw_rebels        32.5    the players' units that share a space with rebels displace
  gw_joined        29.3    a neutral player that joins: its marker, its free redeployment and deployment
  gw_stays         29.3    one that does not: its free redeployment, the CP it may give
  gw_declare       32.4    war on a neutral non-player power

Readings (docs/CASTLE_IE_PREGUNTAS_MESA.md):
  - 25.2.2: of the two powers the die names, the first goes to the Triple Alliance unless the second is
    Germany; a pair with a power nobody plays is rolled again.
  - 23.3: "borders" is a land connection between a space of each; the US is never the bordering power.
  - 23.5: involved in the Bosnian Crisis are Austria-Hungary and the power blamed; in the Moroccan Crisis and
    the 'Urabi Revolt, those that took a side in the event.
  - 23.5: several neutrals drawn in: in a random order, each to an alliance that may take it, by die when both may.
  - 32.4: a strictly neutral power (Minor Power Entry) and one allied to, or with a diplomacy marker of, a
    player of the attacker's alliance are not attacked; a neutral player that joins so gets its budget at
    once and no free action.
  - 29.3: the LoC of the CP goes from the giver's capital to the receiver's, through the giver's own spaces
    and the receiver's side's.
"""
import math
from typing import Dict, List, Optional

from . import build as BUILD
from . import events_gw as EVGW
from . import gw as G
from . import gw_order as ORDER
from . import move as MOVE
from . import tables as T
from .control import CAPITAL, PLAYERS
from .events import Ev, View, cap, handler, pname, sname
from .gw_ask import OTHER, agree, change, members, side, unit_name, _gw

LAND = ("army", "ec", "ef")
STATES = tuple(s for s in T.BALKAN_STATES.values() if s != "choice")
EMPTY_PAIRS = {1: ("germany", "france"), 2: ("france", "uk"), 3: ("uk", "russia"), 4: ("russia", "ottoman"),
               5: ("ottoman", "austria"), 6: ("austria", "germany")}


def _box(v: View, p: str, a: str, box: str) -> None:
    EVGW._to_track(v, f"{p}_alliance", f"alliance.{a}_{box}")


def _order_markers(e: Ev) -> None:
    from . import gw_db as GWDB

    def step():
        if _gw(View(e.db, e.game)).get("slots"):
            GWDB.order_markers(e.db, e.game, GWDB.state(e.game))
        return True
    e.rec("order", step)


# ── 25.2.2: an alliance with no player ───────────────────────────────────────

@handler("gw_empty")
def empty(e: Ev) -> None:
    r = e.see(lambda v: {"sd": G.sides(v.ms), "there": v.players()})
    mem = {a: G.players_of(r["sd"], a) for a in G.ALLIANCES}
    if mem["ta"] and mem["te"]:
        return
    if mem["ta"] or mem["te"]:
        a = "ta" if mem["ta"] else "te"
        opts = [p for p in G.PLAYERS if p in r["there"] and p not in mem[a]]
        t = agree(e, [p for p in mem[a] if p in r["there"]], "the player your alliance declares war on",
                  [(p, cap(pname(p))) for p in opts], "25.2.2")
        if t is None:
            return e.say(f"{G.cap(G.ALLIANCE_LABEL[OTHER[a]])} has no player, and nobody is left to join it (25.2.2)")
        e.do("empty", lambda v: _box(v, t, OTHER[a], "committed"), loc=False)
        return e.say(f"{G.cap(G.ALLIANCE_LABEL[OTHER[a]])} has no player: {G.ALLIANCE_LABEL[a]} declares war on {pname(t)}, which "
                     f"joins {G.ALLIANCE_LABEL[OTHER[a]]}, committed (25.2.2)")
    can = {k: x for k, x in EMPTY_PAIRS.items() if all(p in r["there"] for p in x)}
    if not can:
        return e.say("Neither alliance has a player, and no pair of the rule is played (25.2.2)")
    d = e.die("two powers go to war")
    while d not in can:
        d = e.die("two powers go to war (rolled again: a power nobody plays)")
    x, y = can[d] if can[d][1] != "germany" else can[d][::-1]
    e.do("empty", lambda v: (_box(v, x, "ta", "committed"), _box(v, y, "te", "committed")) and None, loc=False)
    e.say(f"Neither alliance has a player: die {d}, {pname(x)} and {pname(y)} go to war, each committed to its side (25.2.2)")


# ── 23.3, 23.5: what the crisis leaves to choose ─────────────────────────────

def drawn_in(gw: dict, cr: dict, extra: List[str] = ()) -> List[str]:
    """The neutral players the crisis draws in (23.5), but for those only the active player can name."""
    ps = [cr.get("target"), cr.get("blamed"), cr.get("appeals_to")] + list(cr.get("involved") or []) + list(extra)
    if cr.get("group") == "bosnian_crisis":
        ps.append("austria")
    return [p for p in G.PLAYERS if p in ps and p in (gw.get("neutral") or [])]


def crisis_asks(gw: dict) -> bool:
    """Whether the crisis leaves something to choose, or to several neutrals: else gw_db's sides step does it."""
    cr = gw.get("crisis") or {}
    if not cr.get("gw"):
        return False
    neutral = gw.get("neutral") or []
    if cr.get("ask") or cr.get("border"):
        return True
    drawn = drawn_in(gw, cr)
    if drawn and (drawn != [cr.get("blamed")] or not G.allowed_alliances(gw["sides"])):
        return True
    return bool(neutral) and (cr.get("group") == "assassination" or (cr.get("group") == "moroccan_crisis" and "involved" not in cr))


def _bordering(v: View, t: str) -> Dict[str, List[str]]:
    """{"minor": [...], "player": [...], "italy": [...]}: the powers that border t and are not allied to it."""
    ctl = v.ctl
    near = {ctl.owner(n) for s in v.b.spaces if ctl.owner(s) == t for n in v.b.land.get(s, ())} - {None, t, "usa", "rebels", "minor"}
    mine = side(v, t)
    out: Dict[str, List[str]] = {"minor": [], "player": [], "italy": []}
    for p in sorted(near):
        if p in PLAYERS:
            if p in v.players() and not (mine and side(v, p) == mine):
                out["player"].append(p)
        elif p == "italy" and v.ctl.italy_unified:
            if not (mine and side(v, p) == mine):
                out["italy"].append(p)
        elif v.independent(p) and v.allies.get(p) != t:
            out["minor"].append(p)
    return out


def _joins(e: Ev, minor: str, a: str, why: str) -> None:
    """The minor enters the war in the alliance a: the ally marker of one of its players (23.3)."""
    r = e.see(lambda v: {"mem": members(v, a), "ally": v.allies.get(minor)})
    if not r["mem"]:
        return e.say(f"{cap(pname(minor))} finds no player in {G.ALLIANCE_LABEL[a]}: it stays out ({why})")
    if r["ally"] in r["mem"]:
        p = r["ally"]
        e.say(f"{cap(pname(minor))}, {pname(p)}'s ally, joins the war with {G.ALLIANCE_LABEL[a]} ({why})")
    else:
        p = agree(e, r["mem"], f"the player that places its ally marker in {pname(minor)}",
                  [(q, cap(pname(q))) for q in r["mem"]], why)
        e.say(f"{cap(pname(minor))} joins the war with {G.ALLIANCE_LABEL[a]} ({why})")
        e.ally(p, minor)
    change(e, "enter", lambda gw, war: (gw.get("stay_out") or {}).pop(minor, None) and None)


def _side(e: Ev, p: str, a: str, box: str = "aligned") -> None:
    """A neutral player goes into an alliance during the outbreak (no order yet)."""
    def f(gw, war):
        gw["sides"][a] = [q for q in gw["sides"].get(a) or [] if q != p] + [p]
        gw["neutral"] = [q for q in gw.get("neutral") or [] if q != p]
    change(e, "side", f)
    e.do("side", lambda v: _box(v, p, a, box), loc=False)


@handler("gw_crisis_sides")
def crisis_sides(e: Ev) -> None:
    r = e.see(lambda v: {"cr": _gw(v).get("crisis") or {}, "there": v.players(), "neutral": _gw(v).get("neutral") or [],
                         "ind": [s for s in STATES if v.independent(s)], "allies": v.allies})
    cr = r["cr"]
    by = cr.get("by") if cr.get("by") in r["there"] else "moderator"
    group, extra = cr.get("group"), []
    target = cr.get("target")
    if group == "assassination" and (cr.get("border") or r["neutral"]):
        target = e.ask(by, "the player the Assassination was aimed at (23.5)", [(p, cap(pname(p))) for p in G.PLAYERS if p in r["there"]],
                       rule="23.5")
        e.say(f"The Assassination was aimed at {pname(target)} (23.5)")
        extra.append(target)
    if group == "moroccan_crisis" and "involved" not in cr and r["neutral"]:
        got = e.ask_all([dict(who=by, msg=f"was {pname(p)} one of the powers in the Moroccan Crisis or the 'Urabi Revolt?",
                              options=[("yes", "Yes"), ("no", "No")], rule="23.5", default="no") for p in r["neutral"]])
        extra += [p for p, a in zip(r["neutral"], got) if a["pick"] == "yes"]
    # the Balkan states of the active player's choice (Balkan States table, 1)
    ask, threat = list(cr.get("ask") or []), cr.get("threatened")
    others = [m for m in cr.get("minors") or [] if m != threat]
    respondent = cr.get("appeals_to")
    if "threatened" in ask:
        threat = e.ask(by, "the Balkan state that is threatened", [(s, cap(pname(s))) for s in r["ind"] if s not in others], rule="23.2")
        fb = next((str(x["result"])[len("ally_else_"):] for x in cr.get("rolls") or [] if str(x.get("result")).startswith("ally_else_")), None)
        if threat:
            respondent = r["allies"].get(threat) or fb
            e.say(f"{cap(pname(threat))} is threatened; it appeals to {pname(respondent)} (23.3.3)")
    for _k in range(ask.count("balkan")):
        s = e.ask(by, "the Balkan state drawn in", [(s, cap(pname(s))) for s in r["ind"] if s != threat and s not in others], rule="23.3")
        if s is None:
            e.say("No other independent Balkan state is left to draw in (23.4)")
        else:
            others.append(s)
    # the bordering nation
    blamed = None
    if cr.get("border"):
        if not target:
            e.say("The bordering nation: nobody was targeted (23.4: no effect on the game)")
        else:
            near = e.see(lambda v: _bordering(v, target))
            opts = near["player"] + near["minor"] or near["italy"]
            blamed = e.ask(by, f"the power bordering {pname(target)} that is blamed", [(p, cap(pname(p))) for p in opts], rule="23.3")
            if blamed is None:
                e.say(f"Every power bordering {pname(target)} is its ally: the blame falls on the opposing alliance, with no effect "
                      "on the game (23.4)")
            else:
                e.say(f"{cap(pname(blamed))} is blamed (23.3)")
                extra.append(blamed)
    # the neutral players drawn in
    ps = e.see(lambda v: drawn_in(_gw(v), dict(cr, target=target, appeals_to=respondent), extra))
    many = len(ps) > 1
    if many:
        rolls = _order_by_die(e, ps, "who is drawn in first")
        ps = sorted(ps, key=lambda p: -rolls[p])
    for p in ps:
        opts = e.see(lambda v: G.allowed_alliances(_gw(v)["sides"]))
        if not opts:
            e.say(f"{cap(pname(p))} is drawn in, but no alliance may take it: it stays neutral (23.5)")
            continue
        if len(opts) == 1:
            a = opts[0]
        elif many:
            d = e.die(f"the alliance of {pname(p)} (odd: the Triple Alliance)")
            a = "ta" if d % 2 else "te"
            e.say(f"Die {d} for {pname(p)}: {G.ALLIANCE_LABEL[a]} (23.5)")
        else:
            a = e.ask(p, "you are drawn in by the crisis: your alliance (not the one with more players, not one with 3)",
                      [(x, G.cap(G.ALLIANCE_LABEL[x])) for x in opts], rule="23.5")
        _side(e, p, a)
        e.say(f"{cap(pname(p))}, drawn in by the crisis, joins {G.ALLIANCE_LABEL[a]} (23.5)")
    # the minors
    sides = e.see(lambda v: _gw(v)["sides"])
    if group == "bosnian_crisis":
        a = G.side_of(sides, "austria")
        for s in others:
            if a:
                _joins(e, s, OTHER[a], "23.3.2")
            else:
                e.say(f"{cap(pname(s))} finds no alliance to oppose: it stays out (23.4)")
    elif threat or others:
        a = G.side_of(sides, respondent)
        for s in [threat] * bool(threat) + others:
            if a:
                _joins(e, s, a if s == threat else OTHER[a], "23.3.3")
            else:
                e.say(f"{cap(pname(s))} finds no alliance to join: it stays out (23.4)")
    if blamed and blamed not in PLAYERS:
        a = G.side_of(sides, target)
        if not a:
            e.say(f"{cap(pname(target))} is neutral: {pname(blamed)} has no alliance to join (23.4)")
        elif blamed == "italy":
            _side(e, "italy", OTHER[a])

            def note(gw, war):
                gw["sides"][a] = [q for q in gw["sides"].get(a) or [] if q != "italy"]
                gw["crisis"] = dict(gw.get("crisis") or {}, blamed="italy")
            change(e, "blamed", note)
            e.say(f"Italy shifts into {G.ALLIANCE_LABEL[OTHER[a]]} and joins the war (23.3, 25.3)")
        else:
            _joins(e, blamed, OTHER[a], "23.3")


def _order_by_die(e: Ev, ps: List[str], why: str) -> Dict[str, int]:
    """A die each, ties rolled again among those tied: {power: its place, higher first}."""
    rank: Dict[str, int] = {}

    def go(group: List[str], lo: int) -> None:
        rolls = {p: e.die(f"{why}: {pname(p)}") for p in group}
        e.say("; ".join(f"{cap(pname(p))} rolls {d}" for p, d in rolls.items()) + f" ({why})")
        for d in sorted(set(rolls.values())):
            tied = [p for p in group if rolls[p] == d]
            if len(tied) == 1:
                rank[tied[0]] = lo
            else:
                go(tied, lo)
            lo += len(tied)
    go(list(ps), 1)
    return rank


# ── 32.5: rebels and the players' units ──────────────────────────────────────

@handler("gw_rebels")
def rebels(e: Ev) -> None:
    def look(v):
        rel = v.rel()
        out = []
        for s in v.b.spaces:
            us = [u for u in rel.ctl.units(s) if u["group"] in LAND]
            if any(rel.rebel_unit(u, s) for u in us) and any(u["power"] in PLAYERS for u in us):
                out.append(s)
        return out
    for s in e.see(look):
        e.say(f"Rebels hold {sname(s)}: the units there displace, the Great War has no shared spaces with them (32.5)")
        e.displace(s, [])


# ── joining a war under way (29.3, 32.4) ─────────────────────────────────────

def enters(gw: dict, war: Optional[dict], ms: list, p: str, a: str) -> None:
    """In place: a player joins the alliance a: the sides, the order (29.3), and in the Maneuver Step its budget."""
    gw["sides"][a] = [q for q in gw["sides"].get(a) or [] if q != p] + [p]
    gw["neutral"] = [q for q in gw.get("neutral") or [] if q != p]
    gone = set(gw.get("surrendered") or [])
    n = {x: len([q for q in G.players_of(gw["sides"], x) if q not in gone]) for x in G.ALLIANCES}
    if gw.get("slots"):
        gw["slots"] = ORDER.join(gw["slots"], p, a, n)
        gw["order"] = ORDER.order_of(gw["slots"])
    else:
        order = [q for q in gw.get("order") or [] if q != p]
        gw["order"] = [q for q in order if q in G.PLAYERS] + [p] + [q for q in order if q not in G.PLAYERS]
    if war is not None:
        war["sides"][ORDER.SIDE[a]] = [q for q in war["sides"].get(ORDER.SIDE[a]) or [] if q != p] + [p]
        war["initiative"] = [q for q in gw["order"] if q == p or q in (war.get("initiative") or [])]
        if gw.get("slots"):
            war["slots"] = list(gw["slots"])
        war.setdefault("budget", {})[p] = G.budgets(ms, {a: [p]})[p]["cp"]


def _w(v: View, p: str):
    from .war_moves import WarWorld
    return WarWorld(dict(v.gv, ie_markers=v.ms), p, v.turn, v.bd(p), {"kind": "gw"})


def _fits(v: View, w, p: str, to: str, types: List[str]) -> bool:
    """Where units may end a free redeployment or deployment (5.1.3, 5.5.1, 3.2.8, 32.5)."""
    armies = sum(1 for t in types if v.b.pieces[t]["group"] == "army")
    if v.ctl.in_rebellion(to) or (v.b.spaces[to] or {}).get("outOfPlay"):
        return False
    if armies and ((v.b.spaces[to] or {}).get("type") == "navalbase" or BUILD.stacking_problems(w.bd, to, add=armies)):
        return False
    if not armies and any(v.b.pieces[t]["group"] == "ec" for t in types):
        return any(v.group(m) == "army" and v.power(m) == p for m in v.at(to))
    return True


def _movable(v: View, p: str, moved: List[List[str]]) -> Dict[str, List[str]]:
    """{space: the counters of p there that have not moved yet}."""
    out: Dict[str, List[str]] = {}
    for s in v.b.spaces:
        us = [m["type"] for m in v.at(s) if v.group(m) in LAND and v.power(m) == p]
        for t, to in moved:
            if to == s and t in us:
                us.remove(t)
        if us:
            out[s] = sorted(us)
    return out


def redeploys(v: View, p: str, moved: List[List[str]]) -> List[dict]:
    """[{id, label, from, types, to: [...]}]: a whole stack, or one unit of it, and where it may go (12.15)."""
    w = MOVE.World(dict(v.gv, ie_markers=v.ms), p, v.turn, v.bd(p))
    out = []
    for s, us in sorted(_movable(v, p, moved).items(), key=lambda x: sname(x[0])):
        here = [m["type"] for m in v.at(s) if v.group(m) in LAND and v.power(m) == p]
        groups = ([("all", us)] if len(us) > 1 else []) + [(t, [t]) for t in sorted(set(us))]
        for k, ts in groups:
            left = list(here)
            for t in ts:
                left.remove(t)
            grp = [v.b.pieces[t]["group"] for t in left]
            if "ec" in grp and "army" not in grp:
                continue                                    # 5.1.3: an EC is never left alone
            special = all(t == "france_zouave" or t.endswith("_colef") or v.b.pieces[t]["group"] == "ec" for t in ts)
            by_land, _no = w.land_reach(s)
            dests = {d for d in by_land if _fits(v, w, p, d, ts)}
            if special:
                by_sea, _no = w.land_reach(s, sea=True)
                dests |= {d for d in by_sea if _fits(v, w, p, d, ts)
                          and any(v.group(m) == "army" and v.power(m) == p for m in v.at(d))}
            if dests:
                out.append({"id": f"{s}|{k}", "from": s, "types": ts, "to": sorted(dests, key=sname),
                            "label": (f"Every unit in {sname(s)}" if k == "all" else f"{v.b.pieces[ts[0]].get('name') or ts[0]} in {sname(s)}")})
    return out


def redeploy(e: Ev, p: str, rule: str = "29.3") -> None:
    """A free redeployment (12.15): one stack or unit at a time, until its player has done."""
    moved: List[List[str]] = []
    for _k in range(60):
        rows = e.see(lambda v: redeploys(v, p, moved))
        if not rows:
            break
        x = e.ask(p, "your free redeployment: the units that move by land (12.15)", [(r["id"], r["label"]) for r in rows]
                  + [("done", "No more moves" if moved else "Move nothing")], rule=rule, default="done", auto=False)
        if x == "done":
            break
        r = next(r for r in rows if r["id"] == x)
        to = e.space(p, "where they go", r["to"], rule=rule)

        def go(v, r=r, to=to):
            names = []
            for t in r["types"]:
                m = next(m for m in v.at(r["from"]) if m.get("type") == t)
                m["space"] = to
                names.append(unit_name(v, m))
            return f"{cap(pname(p))} redeploys {', '.join(names)} from {sname(r['from'])} to {sname(to)} (free, {rule})"
        e.do("redeploy", go, loc=False)
        moved += [[t, to] for t in r["types"]]
    if not moved:
        e.say(f"{cap(pname(p))} redeploys nothing (its free redeployment, {rule})")


def deploy(e: Ev, p: str, rule: str = "29.3") -> None:
    """A free Deploy Reserves action (15.2.3)."""
    from . import war_moves as WM

    def look(v):
        w = _w(v, p)
        spaces = [s for s in w.land_loc() if s in v.b.spaces and v.ctl.holder(s) == p and v.b.spaces[s].get("map") == "main"]
        res = [m["type"] for m in v.at(f"pd.{p}.reserve") if v.group(m) in ("army", "ec")]
        out = []
        for t in sorted(set(res)):
            to = [s for s in spaces if _fits(v, w, p, s, [t])]
            if to:
                out.append({"t": t, "army": v.b.pieces[t]["group"] == "army", "name": v.b.pieces[t].get("name") or t, "to": sorted(to, key=sname)})
        return {"rows": out, "cap": WM.deploy_capacity(w, p, None)}
    n = 0
    for _k in range(20):
        r = e.see(look)
        rows = [x for x in r["rows"] if not x["army"] or n < r["cap"]]
        if not rows or (n >= r["cap"] and not any(not x["army"] for x in rows)):
            break
        x = e.ask(p, f"your free deployment: the reserve that comes to the map ({r['cap']} armies at most, 15.2.3)",
                  [(x["t"], x["name"]) for x in rows] + [("done", "No more reserves")], rule=rule, default="done", auto=False)
        if x == "done":
            break
        row = next(z for z in rows if z["t"] == x)
        to = e.space(p, "where it goes", row["to"], rule=rule)

        def go(v, row=row, to=to):
            m = next(m for m in v.at(f"pd.{p}.reserve") if m.get("type") == row["t"])
            m["space"] = to
            return f"{cap(pname(p))} deploys {row['name']} from its reserve to {sname(to)} (free, {rule})"
        e.do("deploy", go, loc=False)
        n += 1 if row["army"] else 0


@handler("gw_joined")
def joined(e: Ev) -> None:
    p, a = e.ev["power"], e.ev["side"]
    e.do("box", lambda v: _box(v, p, a, "aligned"), loc=False)
    _order_markers(e)
    redeploy(e, p)
    deploy(e, p)
    if p == "uk":
        from .gw_out import rapid_deployment
        rapid_deployment(e)


def giving(v: View, p: str) -> List[str]:
    """29.3: the belligerents whose capital p traces a LoC to."""
    from .loc import Loc
    rel = v.rel()
    out = []
    for q in members(v, "ta") + members(v, "te"):
        net = Loc(rel, q)
        ok = net.ok
        net.ok = lambda n, ok=ok: ok(n) or (n in v.b.spaces and rel.ctl.holder(n) == p)
        if CAPITAL.get(p) and CAPITAL.get(q) in net._reach([CAPITAL[p]]):
            out.append(q)
    return out


@handler("gw_stays")
def stays(e: Ev) -> None:
    p = e.ev["power"]
    redeploy(e, p)
    ps = e.see(lambda v: giving(v, p) if int(_gw(v).get("war_turn") or 0) < T.GW_TURNS[-1] else [])
    if not ps:
        return
    to = e.ask(p, "give 1 CP for its next war budget to a power at war you trace a line of communication to",
               [("no", "Give none")] + [(q, f"Give 1 CP to {pname(q)}") for q in ps], rule="29.3", default="no")
    if to == "no":
        return e.say(f"{cap(pname(p))} gives no CP (29.3)")

    def f(gw, war):
        b = gw.setdefault("bonus_cp", {})
        b[to] = int(b.get(to) or 0) + 1
    change(e, "give", f)
    e.say(f"{cap(pname(p))} gives 1 CP to {pname(to)} for the next Planning Step (29.3)")


# ── 32.4: war on a neutral non-player power ──────────────────────────────────

def attackable(v: View, p: str) -> List[str]:
    a = side(v, p)
    if not a:
        return []
    mine = set(members(v, a))
    out = [m for m in EVGW.minors(v) if v.allies.get(m) not in mine and v.dipl.get(m) not in mine]
    if EVGW.italy_out(v):
        out.append("italy")
    if EVGW.us_out(v):
        out.append("usa")
    return out


@handler("gw_declare")
def declare(e: Ev) -> None:
    p = e.who
    m = e.ev.get("target") or e.ask(p, "the neutral power you declare war on", [(x, cap(pname(x))) for x in e.see(lambda v: attackable(v, p))]
                                    + [("no", "Nobody")], rule="32.4", default="no")
    if m in (None, "no"):
        return
    a = e.see(lambda v: OTHER[side(v, p)])
    e.say(f"{cap(pname(p))} declares war on {pname(m)} (32.4)")
    if m in ("italy", "usa"):
        e.do("shift", lambda v: EVGW._to_track(v, f"{m}_alliance", f"alliance.{a}_committed"), loc=False)
        EVGW.major_joins(e, m, a)
        return _order_markers(e)
    r = e.see(lambda v: {"by": [q for q in dict.fromkeys([v.allies.get(m), v.dipl.get(m)]) if q in (_gw(v).get("neutral") or [])
                                and q in v.players()], "n": len(members(v, a))})
    for q in r["by"]:
        if r["n"] >= 3:
            e.say(f"{cap(pname(q))} cannot join: {G.ALLIANCE_LABEL[a]} has three players")
            continue
        if e.yes(q, f"{pname(p)} attacks {pname(m)}: do you join the Great War with {G.ALLIANCE_LABEL[a]}?", "Join the war", "Stay neutral",
                 rule="32.4"):
            r["n"] += 1
            e.do("box", lambda v, q=q: _box(v, q, a, "aligned"), loc=False)
            change(e, "enter", lambda gw, war, q=q: enters(gw, war, (e.game.game_variables or {}).get("ie_markers") or [], q, a))
            e.say(f"{cap(pname(q))} joins {G.ALLIANCE_LABEL[a]} (32.4)")
            _order_markers(e)
    _joins(e, m, a, "32.4")

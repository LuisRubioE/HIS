"""Imperial Elegy, who leaves the Great War (30.1, 30.2), on the engine of gw_ask.py, and the UK's Rapid
Deployment (33.2) as it enters one.

  gw_out        a power that surrendered: its minors in the war to a member of its alliance, its units and
                markers off, its place in the order (gw_order.out, done by gw_db._surrender)
  gw_rapid      33.2: the UK's free naval movement action when it enters the Great War

Readings (docs/CASTLE_IE_PREGUNTAS_MESA.md):
  - the forts of the spaces it still holds go with its units ("other players may freely march through");
  - its occupied markers stay: they say who may retake those spaces;
  - its surviving allies occupy its spaces too (30.1 names them), with their own marker;
  - Rapid Deployment goes only where nobody has to be fought.
"""
from collections import Counter
from typing import Dict, List

from . import build as BUILD
from . import gw as G
from . import move as MOVE
from .control import PLAYERS
from .events import Ev, View, cap, handler, pname, sname
from .gw_ask import _gw, agree, members, unit_name

UNITS = ("army", "naval", "ec", "ef")
LAND = ("army", "ec", "ef")


def out_of_game(gv: dict) -> set:
    """The powers eliminated from the Great War under way."""
    st = gv.get("ie_seq") if isinstance(gv.get("ie_seq"), dict) else {}
    return set((st.get("gw") or {}).get("surrendered") or []) if gv.get("great_war") else set()


@handler("gw_out")
def left(e: Ev) -> None:
    p = e.ev["power"]
    r = e.see(lambda v: {"a": G.side_of(_gw(v).get("sides") or {}, p),
                         "minors": sorted(v.rel().allied_minors(p)) if p in PLAYERS else []})
    if p in PLAYERS:
        for m in r["minors"]:
            q = agree(e, e.see(lambda v: members(v, r["a"])), f"who takes {pname(m)}, the ally of {pname(p)}, which is out of the war",
                      e.see(lambda v: [(x, cap(pname(x))) for x in members(v, r["a"])]), "30.1")
            if q:
                e.ally(q, m)
                e.say(f"{cap(pname(m))} fights on as {pname(q)}'s ally (30.1)")

    def off(v: View):
        gone = v.drop(lambda m: v.group(m) in UNITS and v.power(m) == p)
        n = Counter(v.group(m) for m in gone)
        bits = [f"{n[g]} {name}" for g, name in (("army", "armies"), ("ec", "elite corps"), ("ef", "EFs"), ("naval", "naval units")) if n[g]]
        out = [f"{cap(pname(p))} is out of the war: its units leave play ({', '.join(bits) or 'none left'}, "
               f"{'30.1' if p in PLAYERS else '30.2'})"]
        if p in PLAYERS:
            forts = v.drop(lambda m: v.group(m) == "fort" and v.ctl.holder(m.get("space")) == p)
            if forts:
                out.append(f"The forts it still held go with them: {', '.join(sname(m.get('space')) for m in forts)}")
            v.drop(lambda m: m.get("type") in (f"{p}_alliance", f"{p}_initiative"))
            v.drop(lambda m: m.get("type") == f"{p}_dipl" and m.get("face"))
        else:
            v.drop(lambda m: m.get("type") == f"{p}_alliance")
        return out
    e.do("out", off, loc=False)

    def order():
        from . import gw_db as GWDB
        gw = GWDB.state(e.game)
        if gw.get("slots"):
            GWDB.order_markers(e.db, e.game, gw)
            from . import gw_order as ORDER
            return ", ".join(ORDER.label(x) if ORDER.is_bonus(x) else pname(x) for x in gw["slots"])
        return ""
    now = e.rec("order", order)
    if now:
        e.say(f"The GW turn order now: {now} (25.7, 30.1)")


# ── 33.2 Rapid Deployment ────────────────────────────────────────────────────

def _moves(v: View, moved: List[List[str]], land_used: bool) -> List[dict]:
    from .war_moves import WarWorld
    p = "uk"
    w = WarWorld(dict(v.gv, ie_markers=v.ms), p, v.turn, v.bd(p), {"kind": "gw"})
    out = []
    for s in list(v.b.spaces) + list(v.b.seas):
        ships = [m["type"] for m in v.at(s) if v.group(m) == "naval" and v.power(m) == p]
        for t, to in moved:
            if to == s and t in ships:
                ships.remove(t)
        if not ships:
            continue
        costs = w.sea_costs(s, strict=True)
        # a naval box may have enemy ships in it: they fight as the maneuver begins (15.1; war_extra.py)
        dests = [d for d, c in costs.items() if d != s and c[0] <= MOVE.NMP and (d in v.b.seas or not w.enemies(d) and not w.port_problem(d))]
        if not dests:
            continue
        armies = [] if land_used else [m["type"] for m in v.at(s) if v.group(m) in ("army", "ef") and v.power(m) == p]
        for k, ts in ([("all", ships)] if len(ships) > 1 else []) + [(t, [t]) for t in sorted(set(ships))]:
            fit = [d for d in dests if d in v.b.seas or len([m for m in v.at(d) if v.group(m) == "naval"]) + len(ts) <= BUILD.PORT_STACK]
            if fit:
                out.append({"id": f"{s}|{k}", "from": s, "types": ts, "to": sorted(fit, key=sname), "land": sorted(set(armies)),
                            "ports": [d for d in fit if d in v.b.spaces and w.rel.friendly_space(p, d)],
                            "label": (f"Every ship in {sname(s)}" if k == "all" else f"{v.b.pieces[ts[0]].get('name') or ts[0]} in {sname(s)}")})
    return sorted(out, key=lambda r: r["label"])


def rapid_deployment(e: Ev) -> None:
    p, moved, land = "uk", [], False
    from .gw_join import _fits, _w
    for _k in range(30):
        rows = e.see(lambda v: _moves(v, moved, land))
        if not rows:
            break
        x = e.ask(p, "Rapid Deployment: your free naval movement action as you enter the Great War (33.2)",
                  [(r["id"], r["label"]) for r in rows] + [("done", "No more ships" if moved else "Move nothing")], rule="33.2",
                  default="done", auto=False)
        if x == "done":
            break
        r = next(r for r in rows if r["id"] == x)
        to = e.space(p, "where the ships go", r["to"], rule="33.2")
        unit = None
        if r["land"] and to in r["ports"]:
            can = e.see(lambda v: [t for t in r["land"] if _fits(v, _w(v, p), p, to, [t])])
            if can:
                unit = e.ask(p, f"the land unit they carry to {sname(to)} (one for the whole action)",
                             [("no", "None")] + e.see(lambda v: [[t, v.b.pieces[t].get("name") or t] for t in can]), rule="33.2", default="no")

        def go(v: View, r=r, to=to, unit=unit):
            names = []
            for t in r["types"] + ([unit] if unit not in (None, "no") else []):
                m = next(m for m in v.at(r["from"]) if m.get("type") == t)
                m["space"] = to
                names.append(unit_name(v, m))
            return f"Rapid Deployment: {', '.join(names)} from {sname(r['from'])} to {sname(to)} (33.2)"
        e.do("rapid", go, loc=False)
        moved += [[t, to] for t in r["types"]]
        land = land or unit not in (None, "no")

    def fight():
        from . import war_extra as EXTRA
        return EXTRA.gw_opening(e.db, e.game, e.uid, e.uname, sorted({to for _t, to in moved}))
    if moved:
        e.rec("fight", fight)


@handler("gw_rapid")
def rapid(e: Ev) -> None:
    rapid_deployment(e)

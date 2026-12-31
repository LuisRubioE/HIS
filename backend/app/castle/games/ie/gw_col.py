"""Imperial Elegy, the Great War's Winter Step (29.0): the Blockade (29.1, 29.1.1) and the Colonial War
(29.2, 29.2.1). gw_db._winter calls `blockade` and pushes the "gw_colonial" procedure (gw_ask.py).

Readings (READING below; the questions, docs/CASTLE_IE_PREGUNTAS_MESA.md):
  - 29.1 lowers the top of the player's industry track by 1 each year it is blockaded, never below 3; the
    industry comes down only when it stands above the new top. gw["ind_max"] keeps the tops lowered: no
    counter shows them, the Great War panel does.
  - 29.2 counts the land units of the powers at war (their minors in the war too), not the rebels nor the
    neutrals; "elite unit" is an EC or an elite colonial EF; naval supremacy needs ships of the alliance in
    both boxes and nobody else's, neutrals included.
  - the die of the alliance that does not control the continent counts as 0, its modifiers stand.
  - the losers and the winners choose as an alliance: its leader among those with something to choose does it
    (gw_ask.led; the table's ruling, 31 Dec 2026), with whoever asked for a say; a die breaks a dispute (as
    in 25.2.2, 25.7, 30.1 and 32.4). A Colonial War begun before that ruling ("led" is not in it) asks them all.
  - the winner takes a space with no unit in it that an enemy or nobody controls; not a neutral power's,
    not one in rebellion.
  - "controls all the spaces": those of the neutral powers do not count; one that nobody controls, or in
    rebellion, does.
  - the bonus CP go to players (Italy's and the US' budgets are fixed, 26.2).
"""
import itertools
from typing import Dict, List, Optional

from . import gw as G
from . import tables as T
from .events import Ev, View, cap, handler, pname, set_control, sname
from .gw_ask import OTHER, agree, answers_for, change, keys, led, side, stability, unit_name, units_on, _gw, members

CONTINENTS = {"africa": "Africa", "asia": "Asia"}
SUPREMACY = {"africa": ("south_atlantic", "indian"), "asia": ("pacific", "indian")}
RU_SPACES = ("central_asia", "qajar_persia", "manchuria")
IND_FLOOR = 3
BIG = 4                                     # 29.2: "by 4 or more"
ELITE_EF = "elite colonial EF"


def on_map(v: View, cont: str) -> List[str]:
    return [s for s, sp in v.b.spaces.items() if (sp or {}).get("map") == cont]


# ── 29.1: the blockade ───────────────────────────────────────────────────────

def is_blockaded(rel, p: str) -> bool:
    """29.1: no LoC from the capital to a naval box but the Baltic and the Black Sea; Russia reaches the
    Pacific only with the Trans-Siberian Railroad completed."""
    from .end_phase import tsrr
    from .loc import Loc
    net = Loc(rel, p)
    if p == "russia" and not tsrr(rel.ctl.markers):
        ok = net.ok
        net.ok = lambda n: n != "pacific" and ok(n)
    return net.blockaded()


def top_of(gw: Optional[dict], p: str) -> int:
    return int(((gw or {}).get("ind_max") or {}).get(p) or T.INDUSTRY_TOP[p])


def blockade(ms: list, gw: dict, rel, powers: List[str]) -> List[str]:
    """In place, at the end of each GW year from GW turn 1."""
    out = []
    for p in powers:
        if not is_blockaded(rel, p):
            continue
        was = top_of(gw, p)
        now = max(IND_FLOOR, was - 1)
        if now == was:
            out.append(f"{cap(pname(p))} is blockaded: its maximum industry is already {was} (never below {IND_FLOOR})")
            continue
        gw.setdefault("ind_max", {})[p] = now
        m = G._one(ms, f"{p}_industry")
        v = G.at(m)
        t = f"{cap(pname(p))} is blockaded: its maximum industry {was} → {now}"
        if v is not None and v > now:
            m["space"] = f"{m['space'].rsplit('.', 1)[0]}.{now}"
            t += f", its industry {v} → {now}"
        out.append(t)
    return ["Blockade (29.1): " + ("; ".join(out) if out else "no player at war is blockaded")]


def us_blockade(ms: list, rel) -> Optional[str]:
    """29.1.1: enemy ships in the North Atlantic cost the US 1 stability (in place on ms)."""
    if not any(u["group"] == "naval" for u in rel.enemy_units("usa", G.NORTH_ATLANTIC)):
        return None
    m = G._one(ms, "usa_stability")
    v = G.at(m)
    if v is None or not str(m.get("space") or "").startswith("gw.stability."):
        v = 3                                       # 32.1: it starts at 3; the counter comes to its track now
        if m is None:
            m = {"kind": "piece", "type": "usa_stability"}
            ms.append(m)
    m["space"] = f"gw.stability.{max(0, v - 1)}"
    return f"Enemy ships in the North Atlantic: the US stability {v} → {max(0, v - 1)} (29.1.1)"


# ── 29.2: what each alliance brings to a continent ───────────────────────────

def _elite(v: View, m: dict) -> bool:
    t = str(m.get("type"))
    return t == "france_zouave" or t.endswith("_colef")


def supremacy(v: View, cont: str) -> Optional[str]:
    """The alliance alone in both boxes of the continent."""
    ctl = v.ctl
    got = set()
    for z in SUPREMACY[cont]:
        here = {side(v, u["power"]) for u in ctl.units(z) if u["group"] == "naval"}
        if len(here) != 1:
            return None
        got |= here
    return got.pop() if len(got) == 1 else None


def controls(v: View, cont: str) -> Optional[str]:
    """The alliance that controls every space of the continent, the neutral powers' apart (29.2.1)."""
    ctl = v.ctl
    got = set()
    for s in on_map(v, cont):
        h = ctl.holder(s)
        if h is not None and side(v, h) is None:
            continue
        got.add(side(v, h) if h else None)
    return got.pop() if len(got) == 1 else None


def forces(v: View, cont: str) -> Dict[str, dict]:
    """{alliance: {"mod", "why"}}."""
    here = set(on_map(v, cont))
    units = units_on(v, lambda s: s in here)
    sup = supremacy(v, cont)
    out = {}
    for a in G.ALLIANCES:
        mine = [u for u in units if u["side"] == a]
        n = {g: sum(1 for u in mine if u["group"] == g) for g in ("army", "ef")}
        elite = sum(1 for u in mine if u["group"] == "ec" or (u["group"] == "ef" and _elite(v, u["m"])))
        bits = [t for t, k in ((f"EF +{n['ef']}", n["ef"]), (f"elite units +{elite}", elite), (f"armies +{n['army']}", n["army"]),
                               ("naval supremacy +2", 2 if sup == a else 0)) if k]
        out[a] = {"mod": n["ef"] + elite + n["army"] + (2 if sup == a else 0), "why": ", ".join(bits)}
    return out


# ── 29.2: what it costs and what it gives ────────────────────────────────────

def _losses(v: View, cont: str, a: str) -> List[dict]:
    """The units (or army steps) the losing alliance may give up: one entry for each kind in each space."""
    here = set(on_map(v, cont))
    out, seen = [], set()
    for u in units_on(v, lambda s: s in here):
        if u["side"] != a:
            continue
        m = u["m"]
        key = f"{m['type']}|{u['space']}|{int(m.get('face') or 0)}"
        if key in seen:
            continue
        seen.add(key)
        end = "it is reduced" if u["group"] == "army" and not int(m.get("face") or 0) else "it is eliminated"
        out.append({"id": key, "label": f"{unit_name(v, m)} in {sname(u['space'])}: {end}", "power": u["power"]})
    return sorted(out, key=lambda x: x["label"])


def _lose(key: str):
    from .events_cards import lose_step
    t, sid, face = key.split("|")

    def f(v: View):
        m = next(x for x in v.at(sid) if x.get("type") == t and int(x.get("face") or 0) == int(face))
        if v.group(m) == "army":
            return lose_step(v, m) + " (Colonial War, 29.2)"
        from . import end_steps as ES
        nm = unit_name(v, m)
        ES.eliminate(v.ms, v.b, [m])
        return f"{nm} in {sname(sid)} is eliminated (Colonial War, 29.2)"
    return f


def _reaches(v: View, cont: str, a: str) -> Dict[str, List[str]]:
    """{space the winning alliance may take: its players that trace a LoC to it}."""
    from .loc import Loc
    rel, ctl = v.rel(), v.ctl
    nets = {p: Loc(rel, p) for p in members(v, a)}
    out = {}
    for s in on_map(v, cont):
        h = ctl.holder(s)
        if s in v.b.follows or ctl.units(s) or ctl.in_rebellion(s) or (v.b.spaces[s] or {}).get("outOfPlay"):
            continue
        if h is not None and side(v, h) != OTHER[a]:
            continue
        who = [p for p, n in nets.items() if n.influence_reach(s)]
        if who:
            out[s] = who
    return out


def _take(sid: str, p: str):
    def f(v: View):
        v.drop(lambda m: m.get("space") == sid and v.group(m) == "occupied")
        v.fresh()
        base = v.ctl.controller(sid)
        if base is not None and side(v, base) == side(v, p):
            return f"{sname(sid)} is free of the enemy's occupation (Colonial War, 29.2)"
        set_control(v, sid, p)
        return f"{cap(pname(p))} takes control of {sname(sid)} (Colonial War, 29.2)"
    return f


# ── the procedure ────────────────────────────────────────────────────────────

@handler("gw_colonial")
def colonial(e: Ev) -> None:
    rolls = {}
    for cont, nm in CONTINENTS.items():
        r = e.see(lambda v: {"f": forces(v, cont), "ctl": controls(v, cont)})
        tot, bits = {}, []
        for a in G.ALLIANCES:
            d = e.die(f"the Colonial War in {nm}, {G.ALLIANCE_LABEL[a]}")
            zero = r["ctl"] == OTHER[a]
            f = r["f"][a]
            tot[a] = (0 if zero else d) + f["mod"]
            bits.append(f"{G.cap(G.ALLIANCE_LABEL[a])} {d}" + (" (counts as 0: the enemy controls the continent)" if zero else "")
                        + (f" + {f['mod']} ({f['why']})" if f["mod"] else "") + f" = {tot[a]}")
        diff = tot["ta"] - tot["te"]
        win = "ta" if diff > 0 else "te" if diff < 0 else None
        n = 2 if abs(diff) >= BIG else 1
        rolls[cont] = win
        e.say(f"The Colonial War in {nm} (29.2): " + "; ".join(bits) + ". "
              + ("A tie: nothing happens" if win is None else
                 f"{G.cap(G.ALLIANCE_LABEL[win])} wins by {abs(diff)}: {n} unit{'s' if n > 1 else ''} or army "
                 f"step{'s' if n > 1 else ''} lost, up to {n} space{'s' if n > 1 else ''} taken"))
        if win is None:
            continue
        _losers(e, cont, nm, OTHER[win], n)
        _winners(e, cont, nm, win, n)
        if e.see(lambda v: "uk" in members(v, OTHER[win])):
            stability(e, "uk", -1, f"its alliance lost the Colonial War in {nm}", "29.2.1")
    keys(e)
    if e.see(russia_loses):
        stability(e, "russia", -1, "the enemy controls at least two of Central Asia, Qajar Persia and Manchuria", "29.2.1")
    _bonus(e)


def _losers(e: Ev, cont: str, nm: str, a: str, n: int) -> None:
    for _k in range(n):
        opts = e.see(lambda v: [dict(x, who=answers_for(v, x["power"])) for x in _losses(v, cont, a)])
        if not opts:
            e.say(f"{G.cap(G.ALLIANCE_LABEL[a])} has no {'more ' if _k else ''}unit in {nm} to lose (29.2)")
            return
        who = [p for p in G.PLAYERS if any(p in o["who"] for o in opts)]
        key = (led if e.ev.get("led") else agree)(e, who, f"the unit your alliance loses in {nm}", [(o["id"], o["label"]) for o in opts], "29.2")
        e.do("lose", _lose(key), loc=False)


def _winners(e: Ev, cont: str, nm: str, a: str, n: int) -> None:
    for _k in range(n):
        can = e.see(lambda v: _reaches(v, cont, a))
        if not can:
            e.say(f"{G.cap(G.ALLIANCE_LABEL[a])} has no {'other ' if _k else ''}space to take in {nm} (29.2: unoccupied, not its own, "
                  "with a LoC)")
            return
        who = [p for p in G.PLAYERS if any(p in ps for ps in can.values())]
        if e.ev.get("led"):                          # the space and who takes it, in one answer
            opts = [(f"{s}|{p}", f"{sname(s)}, for {pname(p)}") for s in sorted(can, key=sname) for p in can[s]]
            got = led(e, who, f"the space your alliance takes in {nm}, and for whom", opts + [("no", "Take none")], "29.2")
            if got == "no":
                e.say(f"{G.cap(G.ALLIANCE_LABEL[a])} takes no {'other ' if _k else ''}space in {nm} (29.2)")
                return
            e.do("take", _take(*got.split("|")), loc=False)
            continue
        opts = [(s, sname(s)) for s in sorted(can, key=sname)] + [("no", "Take none")]
        s = agree(e, who, f"the space your alliance takes in {nm}", opts, "29.2")
        if s == "no":
            e.say(f"{G.cap(G.ALLIANCE_LABEL[a])} takes no {'other ' if _k else ''}space in {nm} (29.2)")
            return
        p = agree(e, can[s], f"the power that takes {sname(s)}", [(q, cap(pname(q))) for q in can[s]], "29.2")
        e.do("take", _take(s, p), loc=False)


def russia_loses(v: View) -> bool:
    if "russia" not in members(v, "ta") + members(v, "te"):
        return False
    a = OTHER[side(v, "russia")]
    return sum(1 for s in RU_SPACES if side(v, v.ctl.holder(s)) == a) >= 2


# ── 29.2.1: the bonus CP and how the alliance shares them ────────────────────

def shares(n: int, who: List[str]) -> List[Dict[str, int]]:
    """Every way to divide n CP among them."""
    out = [dict(zip(who, c)) for c in itertools.product(range(n + 1), repeat=len(who)) if sum(c) == n]
    return sorted(out, key=lambda d: (max(d.values()) - min(d.values()), [-d[p] for p in who]))


def _share_text(d: Dict[str, int]) -> str:
    return ", ".join(f"{cap(pname(p))} {k}" for p, k in d.items() if k)


def _bonus(e: Ev) -> None:
    r = e.see(lambda v: {"turn": int(_gw(v).get("war_turn") or 0), "ctl": {c: controls(v, c) for c in CONTINENTS},
                         "blockaded": [p for p in members(v, "ta") + members(v, "te") if is_blockaded(v.rel(), p)],
                         "members": {a: members(v, a) for a in G.ALLIANCES}})
    if r["turn"] >= T.GW_TURNS[-1]:
        return                                      # no Planning Step comes after it
    for a in G.ALLIANCES:
        got = [c for c in CONTINENTS if r["ctl"][c] == a]
        if not got:
            continue
        n = 3 if len(got) == 2 else 1
        lead = f"{G.cap(G.ALLIANCE_LABEL[a])} controls {' and '.join(CONTINENTS[c] for c in got)}: {n} bonus CP for the next Planning Step"
        who = [p for p in r["members"][a] if p not in r["blockaded"]]
        if not who:
            e.say(f"{lead}, lost: every player of it is blockaded (29.2.1)")
            continue
        e.say(lead + " (29.2.1)")
        ways = shares(n, who)
        got_way = ways[0] if len(ways) == 1 else _divide(e, a, n, who, r["members"][a], ways)
        if got_way is None:
            e.say(f"No agreement: the {n} bonus CP are lost (29.2.1)")
            continue

        def give(gw, war, way=got_way):
            b = gw.setdefault("bonus_cp", {})
            for p, k in way.items():
                if k:
                    b[p] = int(b.get(p) or 0) + int(k)
        change(e, "bonus", give)
        e.say(f"The bonus CP of {G.ALLIANCE_LABEL[a]}: {_share_text(got_way)} (29.2.1)")


def _divide(e: Ev, a: str, n: int, who: List[str], all_: List[str], ways: List[dict]) -> Optional[dict]:
    """Each player that may receive them proposes in turn; the others accept or refuse (READING: "come to an
    agreement"); lost when every proposal has been refused."""
    for p in who:
        k = e.ask(p, f"how your alliance divides its {n} bonus CP (the others must accept it)",
                  [(str(i), _share_text(w)) for i, w in enumerate(ways)], rule="29.2.1", default="0")
        w = ways[int(k)]
        rest = [q for q in all_ if q != p]
        got = e.ask_all([dict(who=q, msg=f"{pname(p)} proposes for the {n} bonus CP: {_share_text(w)}. Without agreement they are lost",
                              options=[("yes", "Accept"), ("no", "Refuse")], rule="29.2.1", default="yes") for q in rest])
        no = [q for q, x in zip(rest, got) if x["pick"] != "yes"]
        if not no:
            return w
        e.say(f"{cap(pname(p))} proposed {_share_text(w)}: refused by {', '.join(pname(q) for q in no)} (29.2.1)")
    return None

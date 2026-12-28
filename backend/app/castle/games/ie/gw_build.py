"""Imperial Elegy, the Great War's own actions (27.5, 27.6): refit, draft, elite corps, refit a fleet.
With "gw" in ie_auto the player says which unit and where and CASTLE changes the counters and the
manpower; an action asked without saying it is asked for (the "gw_build" procedure, gw_ask.py).

  gw_action {what: "refit", unit}              unit: "<counter>@<space>"
  gw_action {what: "draft", units: [a, b]}     each "<counter>@<space>"; b only when there is a place for it
  gw_action {what: "ec", space}
  gw_action {what: "refit_fleet", unit}

Readings (docs/CASTLE_IE_PREGUNTAS_MESA.md):
  - an allied minor's units are refitted by the player that moves them, with the minor's own LoC;
  - a draft's two armies take their manpower from one track (the UK's British or colonial, the Ottomans'
    Turkish or Arab); an EF and an ally's army take the power's main one; one EF and one ally's army at most;
  - new armies take the lowest free counter, the standing ones before the reserve ones;
  - the UK's drafted armies may go both to London while Join Your Country's Army is there.
"""
import re
from typing import Dict, List, Optional, Tuple

from . import build as BUILD
from . import gw as G
from . import nonplayer as NP
from .control import COLONIAL_HOME, PLAYERS
from .events import Ev, View, cap, handler, pname, sname
from .gw_ask import unit_name
from .loc import Loc

INDIA = ("india", "bengal")
CW_SPACES = ("australia", "new_zealand", "canada")
JYCA = "uk_gw_armies"
NONE = "none"


def _key(t: str, sid: str) -> str:
    return f"{t}@{sid}"


def split(x) -> Tuple[Optional[str], Optional[str]]:
    t, _s, sid = str(x or "").partition("@")
    return (t, sid) if t and sid else (None, None)


def _mine(v: View, p: str) -> List[str]:
    """The power and the minors in the war that it moves (26.3)."""
    return [p] + sorted(v.rel().allied_minors(p)) if p in PLAYERS else [p]


# ── 27.5.1, 27.5.4: refits ───────────────────────────────────────────────────

def refits(v: View, p: str) -> List[Tuple[str, str]]:
    rel = v.rel()
    out: Dict[str, str] = {}
    for q in _mine(v, p):
        net = Loc(rel, q)
        for s in list(v.b.spaces) + list(v.b.seas):
            for u in rel.ctl.units(s):
                m = v.ms[u["i"]]
                if u["group"] == "army" and u["power"] == q and int(m.get("face") or 0) == 1 \
                        and not (s in v.b.spaces and rel.rebel_unit(u, s)) and net.has_loc(s):
                    out[_key(m["type"], s)] = f"{unit_name(v, m)} in {sname(s)}"
    return sorted(out.items(), key=lambda x: x[1])


def fleet_refits(v: View, p: str) -> List[Tuple[str, str]]:
    rel = v.rel()
    out: Dict[str, str] = {}
    for q in _mine(v, p):
        for s in v.b.spaces:
            if not rel.friendly_space(q, s):
                continue
            for u in rel.ctl.units(s):
                m = v.ms[u["i"]]
                if u["group"] == "naval" and u["power"] == q and int(m.get("face") or 0) == 1:
                    out[_key(m["type"], s)] = f"{unit_name(v, m)} in {sname(s)}"
    return sorted(out.items(), key=lambda x: x[1])


# ── 27.5.3: an elite corps ───────────────────────────────────────────────────

def ec_type(p: str) -> str:
    return f"{p}_ec" if p in PLAYERS else "m_generic_ec"


def ec_spaces(v: View, p: str) -> List[Tuple[str, str]]:
    if v.left(ec_type(p)) <= 0:
        return []
    rel = v.rel()
    nets: Dict[str, Loc] = {}
    out = []
    for s in v.b.spaces:
        for u in rel.ctl.units(s):
            q = u["power"]
            if u["group"] != "army" or not q or rel.rebel_unit(u, s) or rel.relation(p, q) not in ("self", "friend"):
                continue
            if nets.setdefault(q, Loc(rel, q)).has_loc(s):
                out.append((s, sname(s)))
                break
    return sorted(out, key=lambda x: x[1])


# ── 27.5.2, 27.6: the draft ──────────────────────────────────────────────────

def manpower_kind(v: View, p: str, t: str) -> str:
    pc = v.b.pieces.get(t) or {}
    if pc.get("group") == "army" and pc.get("power") == p:
        if p == "uk" and (pc.get("indian") or t == "uk_cw"):
            return "uk_colmanpower"
        if p == "ottoman" and pc.get("arab"):
            return "ottoman_arabmanpower"
    return f"{p}_manpower"


def _army_types(v: View, p: str) -> List[List[str]]:
    """The power's free army counters by kind, the standing ones first."""
    pcs = v.b.pieces
    kinds: Dict[str, List[str]] = {}
    for t, pc in pcs.items():
        if pc.get("group") == "army" and pc.get("power") == p and v.left(t) > 0:
            k = "cw" if t == "uk_cw" else "indian" if pc.get("indian") else "arab" if pc.get("arab") else "own"
            kinds.setdefault(k, []).append(t)
    for ts in kinds.values():
        ts.sort(key=lambda t: (bool(pcs[t].get("reserveArmy")), pcs[t].get("army") or 99, t))
    return [kinds[k] for k in ("own", "indian", "cw", "arab") if k in kinds]


def _open_space(v: View, rel, p: str, s: str) -> bool:
    """The power controls it, no enemy in it and no trench battle marker."""
    return rel.ctl.controller(s) == p and rel.ctl.holder(s) == p and not rel.enemy_units(p, s) \
        and not any(m.get("type") == "trench_battle" for m in v.at(s))


def _army_spaces(v: View, rel, p: str, t: str) -> List[str]:
    keys = [s for s in rel.ctl.home_keys(p) if _open_space(v, rel, p, s)]
    if p not in PLAYERS:
        return keys
    bd = v.bd(p)
    if t == "uk_cw":
        # 33.2.1: Australia / New Zealand (one space of the board) or Canada
        keys = [s for s in keys if s in CW_SPACES]
    elif p == "uk" and (v.b.pieces[t] or {}).get("indian"):
        keys = [s for s in keys if s in INDIA and not BUILD.army_place_problems(bd, t, s)]
    elif p == "ottoman":
        keys = [s for s in keys if not BUILD.army_place_problems(bd, t, s)]
    else:
        keys = [s for s in keys if not BUILD._home_key_problems(bd, s, "an army is raised")]
    return [s for s in keys if not BUILD.stacking_problems(bd, s)]


def draft_options(v: View, p: str, first: Optional[str] = None) -> List[Tuple[str, str]]:
    """What a draft may bring: the first unit, or the second once the first is chosen."""
    rel = v.rel()
    pcs = v.b.pieces
    t1, s1 = split(first)
    kind1 = manpower_kind(v, p, t1) if t1 else None
    own1 = bool(t1) and (pcs.get(t1) or {}).get("group") == "army" and pcs[t1].get("power") == p
    ef1 = bool(t1) and (pcs.get(t1) or {}).get("group") == "ef"
    out: List[Tuple[str, str]] = []

    def add(t: str, s: str) -> None:
        k = manpower_kind(v, p, t)
        mp = v.track(k)
        if (kind1 and k != kind1) or (mp is not None and mp < G.DRAFT_MANPOWER):
            return
        label = (pcs.get(t) or {}).get("name") or t
        out.append((_key(t, s), f"{label} in {sname(s)}"
                    + ("" if k == f"{p}_manpower" else " (colonial manpower)" if p == "uk" else " (Arab manpower)")))
    for ts in _army_types(v, p):
        ts = [t for t in ts if t != t1]
        if not ts:
            continue
        for s in sorted(_army_spaces(v, rel, p, ts[0]), key=sname):
            jyca = p == "uk" and s == "london" and any(m.get("type") == JYCA for m in v.at(s))
            if own1 and s == s1 and not jyca:
                continue                                    # no more than one per space
            add(ts[0], s)
    if p in PLAYERS and not ef1:
        net = Loc(rel, p)
        efs = [t for t in (f"{p}_ef", f"{p}_colef") + (("france_zouave",) if p == "france" else ()) if t in pcs and v.left(t) > 0]
        for s in sorted(rel.ctl.home_keys(p), key=sname):
            if _open_space(v, rel, p, s) and (s not in COLONIAL_HOME or net.has_loc(s)):
                for t in efs:
                    add(t, s)
    if p in PLAYERS and not (t1 and not own1 and not ef1):
        for q in sorted(rel.allied_minors(p)):
            t = next((t for t in NP.standing_types(v.b, q) if v.left(t) > 0
                      or any(m.get("type") == t and m.get("space") == NP.BOX for m in v.ms)), None)
            if t:
                for s in sorted(v.b.spaces, key=sname):
                    if rel.ctl.is_home(q, s) and _open_space(v, rel, q, s):
                        add(t, s)
    return out


def exhausted(v: View, p: str) -> bool:
    ks = [f"{p}_manpower"] + {"uk": ["uk_colmanpower"], "ottoman": ["ottoman_arabmanpower"]}.get(p, [])
    vals = [v.track(k) for k in ks]
    return all(x is not None and x <= 0 for x in vals)


# ── the action's own checks and its effect (gw_db.action_problems, action_apply) ─────────────

EMPTY = {"refit": ("27.5.1", "No reduced army of yours has a line of communication (27.5.1)"),
         "draft": ("27.5.2", "No army, EF or ally's army can be drafted: no counter left, or no controlled home key free "
                             "for it (27.5.2)"),
         "ec": ("27.5.3", "No elite corps left in the pool, or no friendly army with a line of communication (27.5.3)"),
         "refit_fleet": ("27.5.4", "No reduced naval unit of yours is in a friendly port (27.5.4)")}


def options(v: View, p: str, what: str) -> List[Tuple[str, str]]:
    return {"refit": refits, "refit_fleet": fleet_refits, "ec": ec_spaces, "draft": draft_options}[what](v, p)


def chosen(args: dict, what: str) -> List[str]:
    if what == "ec":
        return [str(args["space"])] if args.get("space") else []
    if what == "draft":
        xs = args.get("units")
        return [str(x) for x in xs][:2] if isinstance(xs, list) else []
    return [str(args["unit"])] if args.get("unit") else []


def problems(v: View, p: str, args: dict) -> List[dict]:
    """The choice itself: nothing to do, or something the rule does not allow."""
    from .gw_db import _hard, _soft
    what = args["what"]
    opts = options(v, p, what)
    rule, msg = EMPTY[what]
    if not opts:
        if what == "draft" and exhausted(v, p):
            return [_hard("27.6", f"{G.cap(G.name(p))}'s manpower is exhausted (0): no builds, no draft (27.6)")]
        return [_hard(rule, msg)]
    picks = chosen(args, what)
    if not picks:
        return []
    ids = [i for i, _l in opts]
    if picks[0] not in ids:
        return [_hard(rule, f"Not a unit and a place this action may take ({rule})")]
    if what == "draft":
        more = [i for i, _l in draft_options(v, p, picks[0])]
        if len(picks) == 2 and picks[1] not in more:
            return [_hard(rule, "The second unit does not go there: one army a space, one EF and one ally's army at most, "
                                "one manpower track (27.5.2)")]
        if len(picks) == 1 and more:
            return [_soft(rule, "A draft brings two units (27.5.2)")]
    return []


def complete(v: View, p: str, args: dict) -> Optional[dict]:
    """The arguments filled in where there is only one way; None: the player must say it."""
    what = args["what"]
    picks = chosen(args, what)
    if not picks:
        opts = options(v, p, what)
        if len(opts) != 1:
            return None
        picks = [opts[0][0]]
    if what == "draft":
        if len(picks) == 1:
            more = draft_options(v, p, picks[0])
            if len(more) > 1 and args.get("units") is None:
                return None
            if len(more) == 1:
                picks.append(more[0][0])
        return dict(args, units=picks)
    return dict(args, **({"space": picks[0]} if what == "ec" else {"unit": picks[0]}))


def apply(v: View, p: str, args: dict) -> Tuple[str, List[str]]:
    """In place on v.ms: (what it did, the notes)."""
    what = args["what"]
    picks = chosen(args, what)
    if what == "ec":
        v.put(ec_type(p), picks[0], **({} if p in PLAYERS else {"minor": p}))
        return f"an elite corps joins the army in {sname(picks[0])} (27.5.3)", []
    if what in ("refit", "refit_fleet"):
        t, s = split(picks[0])
        m = next(m for m in v.at(s) if m.get("type") == t and int(m.get("face") or 0) == 1)
        m.pop("face")
        return f"{unit_name(v, m)} in {sname(s)} back to full strength ({EMPTY[what][0]})", []
    bits = []
    for x in picks:
        t, s = split(x)
        pc = v.b.pieces.get(t) or {}
        army = pc.get("group") == "army"
        v.drop(lambda m, t=t: m.get("type") == t and m.get("space") == NP.BOX)
        v.put(t, s, 1 if army else 0)
        bits.append(f"{pc.get('name') or t}{' (reduced)' if army else ''} in {sname(s)}")
    k = manpower_kind(v, p, split(picks[0])[0])
    m, was = v.one(k), v.track(k)
    notes = []
    if was is not None:
        m["space"] = re.sub(r"\.\d+$", f".{max(0, was - G.DRAFT_MANPOWER)}", m["space"])
        what_mp = {"uk_colmanpower": "colonial manpower", "ottoman_arabmanpower": "Arab manpower"}.get(k, "manpower")
        notes.append(f"{what_mp} {was} → {max(0, was - G.DRAFT_MANPOWER)}")
        if was - G.DRAFT_MANPOWER <= 0:
            notes.append(f"{pname(p)}'s {what_mp} is exhausted (27.6)")
    return "draft: " + " and ".join(bits) + " (27.5.2)", notes


# ── asked for: which unit, where ─────────────────────────────────────────────

ASK = {"refit": "the army that goes back to full strength (1 CP)", "ec": "the army the elite corps joins (1 CP)",
       "refit_fleet": "the naval unit that goes back to full strength (1 CP)", "draft": "the first unit of the draft (1 CP, 1 manpower)"}
STOP = ("no", "Leave it: no action taken")


@handler("gw_build")
def build(e: Ev) -> None:
    a = dict(e.ev["args"])
    p, what = e.ev["power"], a["what"]
    rule = EMPTY[what][0]
    x = e.ask(e.who, ASK[what], [tuple(o) for o in e.see(lambda v: options(v, p, what))] + [STOP], rule=rule, default="no")
    if x == "no" or x is None:
        return e.say(f"{cap(pname(p))} takes no action yet")
    if what == "draft":
        more = e.see(lambda v: draft_options(v, p, x))
        y = e.ask(e.who, "the second unit of the draft", [tuple(o) for o in more] + ([STOP] if more else []), rule=rule, default="no")
        if y == "no":
            return e.say(f"{cap(pname(p))} takes no action yet")
        a["units"] = [x] + ([y] if y else [])
    elif what == "ec":
        a["space"] = x
    else:
        a["unit"] = x

    def do():
        from . import events as EV
        from . import gw_db as GWDB
        c = EV._ctx(e.db, e.game, e.who, e.uid, e.uname)
        bad = [q["msg"] for q in GWDB.action_problems(c, a) if q["severity"] == "hard"]
        if bad:
            e._log(bad[0])
            return False
        GWDB.action_apply(c, a)
        return True
    e.rec("action", do)

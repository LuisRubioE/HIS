"""Imperial Elegy: what a war's preparation and its peace still left to the table (28 December
2026), for a game with "war" and "hand" in ie_auto; war.Engine asks here. Pure, like war.py: it works on
the engine's copies.

  shifters      8.2, 14.2, 14.2.1: who shifts on the Alliance Track for a declaration of war
  italy_follows 14.2: a neutral unified Italy attacked and aided goes where the aiding player goes
  need_marker   4.2: an alliance gained with no counter left in the pool: the player says which
                of its counters on the board goes there (the pool holds five)
  award         16.2.5 "Important": what the treaty gained, awarded to an ally of the winning side
  free_step     17.0: each belligerent player's free redeployment and then free naval movement,
                the winning side first, made on the map with move.py's own actions at no CP
  indian        33.2: the Indian armies go home at the conclusion of a war the UK fought in
  deal_*        16.1.4: a negotiated peace that names its treaty options, binding

READINGS (docs/CASTLE_IE_PREGUNTAS_MESA.md, agent B, 28 December):
  - joiners never shift; the second power attacked (IE-001, IE-006), or the ally that defends
    it, is a defender too and shifts;
  - Balance of Power: only the power named in the declaration shifts; a minor power has no
    alliance marker, so then nobody does (not even its ally);
  - 17.0: a white peace has no winning side: the attacker's side goes first. In a side, the
    primary belligerent first, then the turn order. The free naval movement carries one land
    unit, like any (12.3), and closes the redeployment;
  - 33.2: the Indian armies go home after the free moves (the war's conclusion).
"""
from typing import Dict, List, Optional

from . import sequence as SEQ
from .control import PLAYERS

FREE_KINDS = ("redeploy", "naval_move")


def on(gv: Optional[dict]) -> bool:
    return SEQ.hand(gv, "war")


# ── 8.2, 14.2, 14.2.1: who shifts ────────────────────────────────────────────

def shifters(eng) -> List[str]:
    w = eng.w
    named, d = w.get("defender"), (w.get("primary") or {}).get("defender")

    def track(p):
        return p in PLAYERS or p == "italy"
    if (w.get("balance") or {}).get("in"):
        return [named] if track(named) else []           # 14.2.1: "only the power that was initially attacked"
    out = [p for p in dict.fromkeys([d, named if named == "italy" else None]) if track(p)]
    s = w.get("second")
    if s:
        s = s if track(s) else eng.rel().allies.get(s)
        if s and s in eng.side("defender") and s not in out:
            out.append(s)
    return out


# ── 4.2: no diplomacy counter left ───────────────────────────────────────────

def counters_left(eng, p: str) -> int:
    t = f"{p}_dipl"
    return int((eng.b.pieces.get(t) or {}).get("count") or 5) - sum(1 for m in eng.ms if m.get("type") == t)


def need_marker(eng, p: str, space: str, minor: Optional[str]) -> str:
    """Asked at the engine's next step, one at a time (war.Engine.run)."""
    eng.w.setdefault("need_marker", []).append({"power": p, "space": space, "minor": minor})
    return f"; {eng.n(p)} has no diplomacy counter left (4.2): it says which of its counters goes there"


def ask_marker(eng) -> bool:
    """True when a choice was opened."""
    from .war import sname
    due = eng.w.get("need_marker") or []
    while due:
        x = due.pop(0)
        p, sid = x["power"], x["space"]
        if counters_left(eng, p) > 0:
            place_ally(eng, p, sid)
            continue
        opts = [{"id": m["space"], "label": sname(eng.b, m["space"]) + (" (alliance)" if int(m.get("face") or 0) else " (diplomacy)")}
                for m in eng.ms if m.get("type") == f"{p}_dipl" and m.get("space") != sid]
        plain = [o["id"] for o in opts if o["label"].endswith("(diplomacy)")]
        eng.choice(p, "war_marker", "4.2", f"Your alliance with {eng.n(x['minor']) if x.get('minor') else sname(eng.b, sid)}: no diplomacy "
                                           "counter is left, which one do you take from the board (4.2)?",
                   opts, [(plain or [o["id"] for o in opts])[0]], power=p, space=sid)
        return True
    return False


def place_ally(eng, p: str, sid: str) -> None:
    b = eng.b
    eng.ms[:] = [m for m in eng.ms if not (b.group(m) == "diplomacy" and m.get("space") == sid)]
    eng.ms.append({"kind": "piece", "type": f"{p}_dipl", "space": sid, "face": 1})


def take_marker(eng, p: str, frm: str, sid: str) -> str:
    from .war import cap, sname
    m = next((m for m in eng.ms if m.get("type") == f"{p}_dipl" and m.get("space") == frm), None)
    if m is not None:
        eng.ms.remove(m)
    place_ally(eng, p, sid)
    return f"{cap(eng.n(p))}'s counter in {sname(eng.b, frm)} goes to {sname(eng.b, sid)} as its ally marker (4.2)"


# ── 16.2: what is awarded to an ally ─────────────────────────────────────────

def gained(eng, by: Optional[str], side: str, space: Optional[str] = None, card: bool = False) -> None:
    if on(eng.gv) and by:
        eng.w.setdefault("peace", {}).setdefault("gains", []).append({"by": by, "side": side, "space": space, "card": card})


def award(eng) -> bool:
    """One question a time to whoever chose the treaty: keep the rest, or give one gain to an ally."""
    from .war import sname
    pz = eng.w.setdefault("peace", {})
    while pz.get("gains"):
        g = pz["gains"][0]
        by, side = g["by"], g["side"]
        opts = []
        if by in PLAYERS:
            allies = sorted(p for p in eng.side_set(side) if p != by and p != "rebels")
            ctl = eng.rel().ctl
            for x in [x for x in pz["gains"] if x["by"] == by and x["side"] == side]:
                for q in allies:
                    if x.get("card"):
                        if q in PLAYERS:
                            opts.append({"id": f"card:{q}", "label": f"The +1 card marker to {eng.n(q)}"})
                    elif q in PLAYERS or f"m_{q}_control" in eng.b.pieces or ctl.natural_minor(x["space"]) == q:
                        opts.append({"id": f"{x['space']}:{q}", "label": f"{sname(eng.b, x['space'])} to {eng.n(q)}"})
        if not opts:
            pz["gains"] = [x for x in pz["gains"] if not (x["by"] == by and x["side"] == side)]
            continue
        eng.choice(by, "war_award", "16.2", "What the treaty gives may be awarded to an ally of your side (16.2.5): keep it, "
                                            "or give one gain",
                   [{"id": "keep", "label": "Keep it"}] + opts, ["keep"], power=by, side=side)
        return False
    return True


def awarded(eng, c: dict, pick: str) -> str:
    from .war import cap, sname
    pz = eng.w["peace"]
    d = c.get("data") or {}
    by, side = d.get("power"), d.get("side")
    if pick == "keep":
        pz["gains"] = [x for x in pz.get("gains") or [] if not (x["by"] == by and x["side"] == side)]
        return f"{cap(eng.n(by))} keeps what the treaty gives (16.2.5)"
    what, _, q = pick.partition(":")
    x = next((x for x in pz.get("gains") or [] if x["by"] == by and x["side"] == side
              and (x.get("card") if what == "card" else x.get("space") == what)), None)
    if x is not None:
        pz["gains"].remove(x)
    if what == "card":
        m = next((m for m in eng.ms if m.get("type") == "card_plus1" and str(m.get("space") or "").startswith(f"pd.{by}.")), None)
        if m is not None:
            eng.ms.remove(m)
        eng._card_marker(q, "card_plus1")
        return f"{cap(eng.n(by))} awards the +1 card marker to {eng.n(q)} (16.2.5)"
    eng._control(what, q)
    return f"{cap(eng.n(by))} awards {sname(eng.b, what)} to {eng.n(q)} (16.2.5)"


# ── 17.0: the free redeployment and the free naval movement ──────────────────

def free_order(eng) -> List[str]:
    w = eng.w
    win = ((w.get("peace") or {}).get("victory") or {}).get("winner")
    first = win or "attacker"                      # READING: nobody won: the attacker's side first
    out: List[str] = []
    for s in (first, "defender" if first == "attacker" else "attacker"):
        prim = (w.get("primary") or {}).get(s)
        side = [p for p in PLAYERS if p in eng.side(s) and p in eng.players()]
        out += sorted(side, key=lambda p: (p != prim, PLAYERS.index(p)))
    return list(dict.fromkeys(out))


def _has_units(eng, p: str) -> bool:
    ctl = eng.rel().ctl
    return any(eng.b.group(m) in ("army", "ec", "ef", "naval") and ctl.unit_power(m) == p
               and (m.get("space") in eng.b.spaces or m.get("space") in eng.b.seas) for m in eng.ms)


def free_step(eng) -> bool:
    w = eng.w
    f = w.get("free")
    if f is None:
        f = w["free"] = {"left": free_order(eng), "who": None}
        if f["left"]:
            eng.line("The free redeployment and then the free naval movement (17.0): " + ", ".join(eng.n(p) for p in f["left"]))
    f["who"] = None
    f.pop("move", None)
    while f["left"]:
        p = f["left"].pop(0)
        if not _has_units(eng, p):
            continue
        f["who"] = p
        eng.choice(p, "war_free", "17.0", "Your free redeployment, then your free naval movement (17.0): move your units on the "
                                          "map (Redeploy, Naval move) at no CP, and say when you are done",
                   [{"id": "done", "label": "Done with my free moves"}], ["done"], power=p)
        return False
    return True


def free_turn(st: Optional[dict], power: Optional[str]) -> Optional[dict]:
    """The free moves under way of `power` (17.0), or None: move.py takes them at no CP."""
    w = (st or {}).get("war") if isinstance(st, dict) else None
    f = w.get("free") if isinstance(w, dict) and w.get("stage") == "peace" and w.get("step") == "free" else None
    return f if isinstance(f, dict) and power and f.get("who") == power else None


def free_problems(f: dict, kind: str, picks: List[str], frm: str, land: int, limit: int) -> List[dict]:
    """12.15 and 12.3 as one free action each: a unit moves once in it; the redeployment comes first."""
    um = f.get("move") or {}
    out: List[dict] = []
    if kind == "redeploy" and um.get("kind") == "naval_move":
        out.append(SEQ.problem("17.0", "move", "Your free naval movement has begun: the free redeployment came before it (17.0)"))
        return out
    if um.get("kind") == kind:
        moved = [tuple(x) for x in um.get("moved") or []]
        if any((t, frm) in moved for t in picks):
            out.append(SEQ.problem("17.0", "move", "A unit moves once in the free redeployment, and once in the free naval "
                                                   "movement (17.0)"))
        if kind == "naval_move" and int(um.get("land") or 0) + land > limit:
            out.append(SEQ.problem("12.3", "move", f"The free naval movement carries {limit} land unit (12.3)"))
    return out


def free_moved(f: dict, kind: str, units: List[list], land: int) -> None:
    um = f.get("move") or {}
    if um.get("kind") != kind:
        um = {"kind": kind, "moved": [], "land": 0}
    um["moved"] = list(um.get("moved") or []) + units
    um["land"] = int(um.get("land") or 0) + (land if kind == "naval_move" else 0)
    f["move"] = um


# ── 33.2: the Indian armies ──────────────────────────────────────────────────

def indian(eng) -> bool:
    w = eng.w
    if w.get("indian_done"):
        return True
    w["indian_done"] = True
    if "uk" not in eng.side("attacker") + eng.side("defender"):
        return True
    from . import end_steps as ES
    run = ES.Run(eng.ms, dict(eng.gv, ie_seq=eng.st), eng.die, eng.b, int(eng.st.get("turn") or 1), {})
    run.indian_armies()
    for s in run.steps:
        eng.line(s["text"])
    for c in run.choices:
        w["k"] = int(w.get("k") or 0) + 1
        c.update(id=f"war{w.get('id', 1)}.{w['k']}.{c['kind']}")
        eng.st["pending"] = list(eng.st.get("pending") or []) + [c]
    return not run.choices


# ── 16.1.4: a negotiated peace that names its options ────────────────────────

def deal_options(gv: dict, war: Optional[dict] = None) -> Dict[str, List[dict]]:
    """The treaty options each side could take now, for the offer's form and its check."""
    from .war import PLAYERS as _P, Engine, other
    if not on(gv):
        return {}
    eng = Engine(gv, lambda n, why: 1)
    out = {}
    for s in ("attacker", "defender"):
        loser = eng.w["primary"].get(other(s))
        if eng.w["primary"].get(s) in _P and loser:
            out[s] = eng.treaty_options(s, loser, 2, eng.others(s))
    return out


def deal_problem(gv: dict, winner: Optional[str], picks) -> Optional[str]:
    if not isinstance(picks, list) or not all(isinstance(p, str) for p in picks) or len(set(picks)) != len(picks):
        return "The treaty options agreed are named once each (16.1.4)"
    if not picks:
        return None
    if winner not in ("attacker", "defender"):
        return "Name the side that takes the treaty options"
    from .war import twice_on_one
    kinds = [p.partition(":")[0].partition("@")[0] for p in picks]
    if twice_on_one(picks):
        return "One treaty option at most on a player who is not a primary belligerent (16.2)"
    if len(picks) > 2 or len(set(kinds)) != len(kinds):
        return "Two treaty options at most, each kind once (16.2)"
    ids = {o["id"] for o in deal_options(gv).get(winner) or []}
    bad = [p for p in picks if p not in ids]
    return f"{bad[0]} is not a treaty option that side may take now (16.2)" if bad else None


def deal_text(gv: dict, deal: dict) -> str:
    picks = deal.get("picks") or []
    if not picks:
        return ""
    labels = {o["id"]: o["label"] for o in deal_options(gv).get(deal.get("winner")) or []}
    return ": " + ", ".join(labels.get(p, p) for p in picks)

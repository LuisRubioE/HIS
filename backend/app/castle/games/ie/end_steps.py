"""Imperial Elegy: the End Phase with the sequence on (phase IE-6 of
docs/CASTLE_IE_REGLAS_DISENO.md; catalogue M-3 to M-5, M-12, E-11, L-1, L-8, L-9, N-1
to N-4, R-2; rulebook 20.0 to 20.10, 22.4, 22.5, 33.2). Pure: in place on a copy of the
markers; the dice come from the caller (roll(sides, why), the game's rng, "IE ..."); the
database side is end_db.py.

A game without game_variables.ie_seq keeps end_phase.run as it was (forts, manpower,
truces, WoIs, tension). With it, in the rulebook's order:

  20.2  forts degrade (end_phase.degrade_forts, the Militarism choices kept);
  20.3  the non-player builds (nonplayer.py): Italy, the minors of the build box, Poland;
  20.4  every naval unit, and every land unit at sea, to the nearest friendly port
        (loc.port_destinations; IE-R29 its reading). One port: there. Several at the
        same distance: the owner's choice (a minor's: a die, P2). None: eliminated
        (an Italian unit to the build box, 22.4);
  20.5  manpower (end_phase.set_manpower); standing armies over the new limit: the
        owner chooses which go (M-5);
  20.7  truces; 20.8 WoIs: a space that gains independence takes its control (4.7.1;
        several flags, IE-R30: the player that loses it chooses, READINGS["several_flags"],
        or a die with no such player), its
        loser loses 1 stability (N-2, with stability.after_change: N-3, N-4), and every
        unit there but the new minor's is displaced (5.7, loc.displacement: one place,
        there; several, the owner's choice or a minor's die; none, loc.stranded, and
        without that it is eliminated). India (33.2.2, R-2): the Indian fort and every Indian army but
        one (the UK's choice) are eliminated;
  20.10 World Tension;
  33.2  the Indian armies displace to Bengal or India, the closer the UK controls (a
        tie: the UK's choice; neither: they stay in a space the UK controls, or displace
        as any other unit, 5.7) (M-12).

What a player or the moderator must choose is a "choice": {"what": "choice", "id",
"who", "kind", "rule", "msg", "options": [{"id", "label"}], "pick": n, "default": [...],
"data"}. end_db.py keeps them in the sequence's pending list; answer() applies one.
"""
import copy
from typing import Callable, Dict, List, Optional

from . import end_phase as EP
from . import loc as LOC
from . import nonplayer as NP
from . import sequence as SEQ
from . import stability as STAB
from .control import ITALIAN_MINORS, NAT_POWER, PLAYERS, Board, Control, real
from .relations import relations

READINGS = {"several_flags": "loser"}
_CHOICES = {"several_flags": ("loser", "moderator", "first")}
INDIA_SPACES = ("india", "bengal")
Roll = Callable[[int, str], int]


def readings(gv: Optional[dict] = None) -> dict:
    out = dict(READINGS)
    out.update(NP.readings(gv))
    rules = (gv or {}).get("ie_rules")
    raw = rules.get("end") if isinstance(rules, dict) else None
    for k, v in (raw if isinstance(raw, dict) else {}).items():
        if k in _CHOICES and v in _CHOICES[k]:
            out[k] = v
    return out


# ── names ────────────────────────────────────────────────────────────────────

def sname(b: Board, sid: Optional[str]) -> str:
    return (b.spaces.get(sid) or b.seas.get(sid) or {}).get("name") or str(sid or "?").replace("_", " ").title()


def pname(b: Board, p: Optional[str]) -> str:
    if p == "uk":
        return "UK"
    if p == "moderator":
        return "the moderator"
    return ((b.raw.get("powers") or {}).get(p) or {}).get("name") or str(p or "?").replace("_", " ").title()


def uname(b: Board, t: str) -> str:
    return (b.pieces.get(t) or {}).get("name") or t


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


# ── units ────────────────────────────────────────────────────────────────────

def _ctl(markers: list, board: Optional[Board]) -> Control:
    ctl = Control(markers, board)
    ctl.markers = markers
    return ctl


def _unit_power(ctl: Control, m: dict) -> Optional[str]:
    return ctl.unit_power(m)


def take(markers: list, ctl: Control, where: str, power: str, types: List[str]) -> List[dict]:
    """The markers of the listed unit types (a type once per unit) of power in `where`."""
    out, used = [], set()
    for t in types:
        m = next((x for x in markers if id(x) not in used and x.get("space") == where and x.get("type") == t
                  and _unit_power(ctl, x) == power), None)
        if m is not None:
            used.add(id(m))
            out.append(m)
    return out


def eliminate(markers: list, b: Board, ms: List[dict]) -> List[str]:
    """Off the map: an Italian unit to the build box (22.4), any other back to the counter mix."""
    out = []
    for m in ms:
        out.append(m.get("type"))
        if (b.pieces.get(m.get("type")) or {}).get("power") == "italy":
            m["space"] = NP.BOX
            m.pop("face", None)
        elif m in markers:
            markers.remove(m)
    return out


class Run:
    """One End Phase: its steps' lines and the choices it opens."""

    def __init__(self, markers: list, gv: dict, roll: Roll, board: Optional[Board] = None, turn: int = 1,
                 board_dict: Optional[dict] = None):
        self.ms = markers
        self.bd = board_dict or _board_dict()
        self.gv = gv
        self.roll = roll
        self.b = board or real()
        self.turn = turn
        self.steps: List[dict] = []
        self.choices: List[dict] = []
        self.unstable: List[dict] = []
        self.flags: Dict[str, object] = {}
        self.r = readings(gv)
        self.hand = SEQ.auto(gv, "hand")          # what was left to the table, done (28 December 2026)

    def step(self, kind: str, text: str, **data) -> None:
        self.steps.append(dict(data, kind=kind, text=text))

    def choice(self, who: str, kind: str, rule: str, msg: str, options: List[dict], pick: int = 1,
               default: Optional[List[str]] = None, **data) -> dict:
        c = {"what": "choice", "id": f"t{self.turn}.{kind}.{len(self.choices) + 1}", "who": who, "kind": kind,
             "rule": rule, "msg": msg, "options": options, "pick": int(pick),
             "default": list(default if default is not None else [o["id"] for o in options[:pick]]), "data": data}
        self.choices.append(c)
        return c

    def rel(self):
        return relations(dict(self.gv, ie_markers=self.ms), markers=self.ms, board=self.b)

    # ── 20.3 ─────────────────────────────────────────────────────────────────
    def builds(self) -> None:
        it = NP.italy(self.ms, self.roll, self.b, self.gv)
        minors = NP.minor_builds(self.ms, self.b)
        if it and it.get("choose"):
            ch = it["choose"]
            self.choice("moderator", "italy_redeploy", "22.4",
                        f"Italian redeployment (22.4, IE-R33): {ch['pick']} armies to spaces next to a "
                        f"player-controlled space ({len(ch['options'])} such spaces)",
                        [{"id": s, "label": sname(self.b, s)} for s in ch["options"]], pick=ch["pick"],
                        units=ch["units"])
        self.step("build", "Non-player builds (20.3): " + NP.text(minors, it, self.b), minors=minors, italy=it)

    # ── 20.4 ─────────────────────────────────────────────────────────────────
    def ports(self) -> None:
        rel = self.rel()
        ctl, b = rel.ctl, self.b
        groups: Dict[tuple, List[dict]] = {}
        for m in self.ms:
            sid = m.get("space")
            g = b.group(m)
            if g not in ("army", "naval", "ec", "ef"):
                continue
            if sid in b.seas or (g == "naval" and sid in b.spaces):
                p = ctl.unit_power(m)
                if p and p != "rebels":
                    groups.setdefault((p, sid), []).append(m)
        moved, gone, asked = [], [], []
        for (p, where), units in sorted(groups.items(), key=lambda kv: (kv[0][0] not in PLAYERS, kv[0])):
            d = LOC.port_destinations(rel, p, where)
            to = d["to"]
            if to == [where]:
                continue
            types = [m["type"] for m in units]
            if not to:
                gone.append({"power": p, "where": where, "units": eliminate(self.ms, b, units)})
                continue
            if len(to) > 1 and p in PLAYERS:
                self.choice(p, "port", "20.4", f"{_cap(pname(b, p))}'s units in {sname(b, where)} return to port "
                                              f"(20.4): the nearest friendly ports are {len(to)}",
                            [{"id": s, "label": sname(b, s)} for s in to], power=p, where=where, units=types)
                asked.append({"power": p, "where": where, "to": to})
                continue
            dest = to[0] if len(to) == 1 else to[self.roll(len(to), f"IE 20.4 {pname(b, p)} to port from "
                                                                    f"{sname(b, where)}: {len(to)} ports") - 1]
            for m in units:
                m["space"] = dest
            moved.append({"power": p, "where": where, "to": dest, "units": types, "die": len(to) > 1})
        parts = [f"{_cap(pname(b, x['power']))} {len(x['units'])} from {sname(b, x['where'])} to "
                 f"{sname(b, x['to'])}{' (die)' if x['die'] else ''}" for x in moved]
        parts += [f"{_cap(pname(b, x['power']))} {len(x['units'])} in {sname(b, x['where'])} eliminated (no friendly "
                  f"port)" for x in gone]
        parts += [f"{_cap(pname(b, x['power']))} chooses a port for its units in {sname(b, x['where'])}"
                  for x in asked]
        if parts:
            self.step("port", "Naval units to port (20.4): " + "; ".join(parts), moved=moved, eliminated=gone,
                      asked=asked)

    # ── 20.5 ─────────────────────────────────────────────────────────────────
    def excess(self, over: List[dict]) -> None:
        b = self.b
        for o in over:
            p, t = o["power"], o["type"]
            armies = EP.standing_armies(self.ms, self.bd, p).get(t) or []
            ms = [m for m in self.ms if m.get("type") in armies and m.get("space") in b.spaces]
            if len(ms) <= o["limit"]:
                continue
            n = len(ms) - o["limit"]
            opts = [{"id": unit_id(m), "label": f"{uname(b, m['type'])} in {sname(b, m.get('space'))}"
                     + (" (reduced)" if int(m.get("face") or 0) == 1 else "")} for m in ms]
            order = sorted(ms, key=lambda m: (-int(m.get("face") or 0), -_num(m["type"])))
            kind = "Indian " if "col" in t else "Arab " if "arab" in t else ""
            self.choice(p, "excess", "20.5", f"{_cap(pname(b, p))} has {len(ms)} standing {kind}armies for "
                                             f"{o['limit']} manpower: {n} to eliminate (20.5)",
                        opts, pick=n, default=[unit_id(m) for m in order[:n]], power=p, manpower=t)
            self.step("excess", f"Manpower (20.5): {_cap(pname(b, p))} has {len(ms)} standing {kind}armies for "
                                f"{o['limit']}: it chooses {n} to eliminate", power=p, armies=len(ms),
                      limit=o["limit"])

    # ── 20.8 ─────────────────────────────────────────────────────────────────
    def independence(self, wois: dict, displace: bool = True) -> None:
        b = self.b
        for x in wois.get("independent") or []:
            sid = x["space"]
            bits, new = [], None
            if x.get("marked") is None:
                text, new = self._flags(sid, x.get("loser"))
                bits.append(text)
            if x.get("loser"):
                bits.append(self.stability(x["loser"], -1, f"{sname(b, sid)} independent (20.8)"))
            if sid == "india":
                bits.append(self._india())
            bits += self._displace(sid, new) if displace else []
            self.step("independence", f"{sname(b, sid)} gains independence (20.8): "
                      + "; ".join(t for t in bits if t), space=sid, loser=x.get("loser"))

    def _flags(self, sid: str, loser: Optional[str] = None) -> tuple:
        """4.7.1 and IE-R30: a space of several flags takes a new minor's control marker. READING:
        the rule names nobody to choose it: the player that loses the space, else a die."""
        b = self.b
        sp = b.spaces.get(sid) or {}
        opts = []
        for n in sp.get("nat") or ():
            minor = NAT_POWER.get(n)
            if minor and f"m_{minor}_control" in b.pieces and minor not in [o["id"] for o in opts]:
                opts.append({"id": minor, "label": _cap(pname(b, minor))})
        if not opts and not self.hand:
            return "no minor's control marker for its flags: the moderator marks it (IE-R30)", set()
        if not opts:
            self.ms.append({"kind": "piece", "type": "imp", "space": sid})
            return "an independent minor power marker placed", None
        if len(opts) == 1 or self.r["several_flags"] == "first":
            self.ms.append({"kind": "piece", "type": f"m_{opts[0]['id']}_control", "space": sid})
            return f"{opts[0]['label']}'s control marker placed", None
        who = "moderator" if self.r["several_flags"] == "moderator" or not self.hand else loser
        if who != "moderator" and who not in PLAYERS:
            o = opts[self.roll(len(opts), f"IE 4.7.1 {sname(b, sid)} independent: which of its {len(opts)} flags") - 1]
            self.ms.append({"kind": "piece", "type": f"m_{o['id']}_control", "space": sid})
            return f"{o['label']}'s control marker placed (by die, IE-R30)", None
        self.choice(who, "flags", "4.7.1", f"{sname(b, sid)} gains independence: which of its flags "
                                           "becomes the minor power (4.7.1, IE-R30)?", opts, space=sid)
        return f"{'the moderator' if who == 'moderator' else pname(b, who)} chooses which flag takes it (IE-R30)", {o["id"] for o in opts}

    def _india(self) -> str:
        """33.2.2: the Indian fort and every Indian army but one eliminated (the UK chooses)."""
        b = self.b
        fort = [m for m in self.ms if m.get("type") == "uk_india_fort"]
        for m in fort:
            self.ms.remove(m)
        armies = [m for m in self.ms if (b.pieces.get(m.get("type")) or {}).get("indian")
                  and (m.get("space") in b.spaces or m.get("space") in b.seas)]
        self.flags["india_independent"] = True
        out = ["the Indian fort eliminated" if fort else "no Indian fort"]
        if len(armies) > 1:
            opts = [{"id": unit_id(m), "label": f"{uname(b, m['type'])} in {sname(b, m.get('space'))}"} for m in armies]
            best = sorted(armies, key=lambda m: (int(m.get("face") or 0), _num(m["type"])))[0]
            self.choice("uk", "india_keep", "33.2.2", "India is independent: the UK keeps one Indian army, the "
                                                      "others are eliminated (33.2.2)", opts, default=[unit_id(best)])
            out.append("the UK keeps one Indian army of its choice")
        return "; ".join(out)

    def _displace(self, sid: str, new: Optional[set] = None) -> List[str]:
        """5.7: every unit in the space but the new minor's (new: the minors it may be,
        while the moderator chooses its flag; None: the space's owner now)."""
        rel = self.rel()
        ctl, b = rel.ctl, self.b
        stay = {ctl.owner(sid)} if new is None else set(new)
        powers = []
        for u in ctl.units(sid):
            if u["power"] and u["power"] not in stay and u["power"] != "rebels" and u["power"] not in powers:
                powers.append(u["power"])
        out = []
        for p in powers:
            plan = LOC.displacement(rel, p, sid, last_resort=self.hand)
            for part in ("land", "naval"):
                pp = plan.get(part)
                if not pp:
                    continue
                types = [ctl.markers[i]["type"] for i in pp["units"]]
                units = [ctl.markers[i] for i in pp["units"]]
                to = pp["to"]
                what = "naval units" if part == "naval" else "units"
                if not to and not self.hand:
                    out.append(f"{pname(b, p)}'s {what} stay: no space to displace to, for the moderator (P3)")
                    continue
                if not to:
                    eliminate(self.ms, b, units)
                    out.append(f"{pname(b, p)}'s {what} eliminated: no space to displace to")
                    continue
                if len(to) > 1 and p in PLAYERS:
                    self.choice(p, "displace", "5.7", f"{_cap(pname(b, p))}'s {what} leave {sname(b, sid)} "
                                                      f"(independence, 5.7): {len(to)} places at the same distance",
                                [{"id": s, "label": sname(b, s)} for s in to], power=p, where=sid, units=types)
                    out.append(f"{pname(b, p)} chooses where its {what} go")
                    continue
                dest = to[0] if len(to) == 1 else to[self.roll(len(to), f"IE 5.7 {pname(b, p)} displaced from "
                                                                         f"{sname(b, sid)}: {len(to)} places") - 1]
                for m in units:
                    m["space"] = dest
                out.append(f"{pname(b, p)}'s {what} displaced to {sname(b, dest)}")
        return out

    # ── stability (N-1 to N-4) ───────────────────────────────────────────────
    def stability(self, p: str, delta: int, why: str) -> str:
        b = self.b
        ch = STAB.change(self.ms, p, delta)
        if ch is None:
            return f"{pname(b, p)} has no stability marker on its track"
        text = f"{pname(b, p)} stability {ch['from']} → {ch['to']} ({why})"
        after = STAB.after_change(self.ms, ch, bool(self.gv.get("great_war")))
        if after["third_republic"]:
            text += "; France becomes the Third Republic (33.3)"
        if after["unstable"]:
            self.unstable.append({"power": p, "why": why})
            text += "; Unstable Situation (33.4): Austria-Hungary rolls"
        return text

    # ── 33.2: the Indian armies ──────────────────────────────────────────────
    def indian_armies(self) -> None:
        rel = self.rel()
        ctl, b = rel.ctl, self.b
        homes = [s for s in INDIA_SPACES if s in b.spaces and ctl.controller(s) == "uk"]
        parts = []
        for m in list(self.ms):
            if not (b.pieces.get(m.get("type")) or {}).get("indian"):
                continue
            sid = m.get("space")
            if sid in INDIA_SPACES or not (sid in b.spaces or sid in b.seas):
                continue
            dist = LOC._distances(b, sid, ctl.suez_built)
            near = [s for s in homes if s in dist]
            if near:
                d = min(dist[s] for s in near)
                to = sorted(s for s in near if dist[s] == d)
            elif not self.hand:
                parts.append(f"{uname(b, m['type'])} stays in {sname(b, sid)}: "
                             + ("no way to Bengal or India (P3)" if homes else "the UK controls neither Bengal nor India (P3)"))
                continue
            else:                          # READING: with neither Bengal nor India British, a unit like any other
                if sid in b.spaces and ctl.controller(sid) == "uk":
                    parts.append(f"{uname(b, m['type'])} stays in {sname(b, sid)}: the UK controls neither Bengal nor India")
                    continue
                to = LOC.land_destinations(rel, "uk", sid)["to"] or LOC.stranded(rel, "uk", sid)
                if not to:
                    eliminate(self.ms, b, [m])
                    parts.append(f"{uname(b, m['type'])} eliminated: no space to displace to")
                    continue
            if len(to) > 1:
                self.choice("uk", "india_return", "33.2", f"{uname(b, m['type'])} in {sname(b, sid)} displaces "
                                                          + ("to Bengal or India (33.2): both as close" if near else
                                                             f"(33.2): {len(to)} places at the same distance"),
                            [{"id": s, "label": sname(b, s)} for s in to], power="uk", where=sid, units=[m["type"]])
                parts.append(f"the UK chooses where {uname(b, m['type'])} goes")
                continue
            m["space"] = to[0]
            parts.append(f"{uname(b, m['type'])} from {sname(b, sid)} to {sname(b, to[0])}")
        if parts:
            self.step("india", "Indian armies (33.2): " + "; ".join(parts))


def unit_id(m: dict) -> str:
    """A unit in a choice: its type and where it is ("type@space")."""
    return f"{m.get('type')}@{m.get('space')}"


def _by_id(markers: list, b: Board, uid: str) -> Optional[dict]:
    t, _, sid = uid.partition("@")
    return next((x for x in markers if x.get("type") == t and (not sid or x.get("space") == sid)
                 and (x.get("space") in b.spaces or x.get("space") in b.seas)), None)


def _num(t: str) -> int:
    tail = str(t).rsplit("_", 1)[-1]
    return int(tail) if tail.isdigit() else 0


_BD: Optional[dict] = None


def _board_dict() -> dict:
    global _BD
    if _BD is None:
        from ... import ie_tracks
        _BD = ie_tracks.board()
    return _BD


def run(markers: list, board: dict, counts: Dict[str, Dict[str, int]], militarism: Dict[str, dict],
        bonus: Dict[str, int], turn: int, gv: dict, roll: Roll, extra: Optional[Dict[str, tuple]] = None,
        b: Optional[Board] = None) -> dict:
    """The End Phase with the sequence on. In place on markers (a copy of the game's) and
    bonus. Returns end_phase.run's report, with "seq": True, "steps" (one journal line
    each), "choices" (to open), "unstable" (Austria's rolls to make, 33.4) and "flags"."""
    R = Run(markers, gv, roll, b, turn, board)
    rep: dict = {"seq": True}
    protected = {c.get("space") for p, c in militarism.items()
                 if (c or {}).get("kind") == "fort" and not EP.militarism_problem(markers, p, c)}
    rep["militarism"] = {p: c for p, c in militarism.items() if c}
    rep["forts"] = EP.degrade_forts(markers, protected)
    R.builds()
    R.ports()
    mp, over, cits = EP.set_manpower(markers, board, counts, bonus, turn, extra)
    rep["citizenships"] = cits
    rep["manpower"], rep["over"], rep["bonus"] = mp, over, dict(bonus)
    R.excess(over)
    rep["truces"] = EP.progress_truces(markers, board)
    rep["wois"] = EP.progress_wois(markers)
    R.independence(rep["wois"])
    rep["tension"] = EP.lower_tension(markers)
    R.indian_armies()
    rep["steps"], rep["choices"], rep["unstable"], rep["flags"] = R.steps, R.choices, R.unstable, R.flags
    return rep


# ── answering a choice ───────────────────────────────────────────────────────

def problems(choice: dict, picks) -> Optional[str]:
    """Why these picks do not answer the choice, or None."""
    if not isinstance(picks, list) or not all(isinstance(p, str) for p in picks):
        return "Choose from the options"
    ids = [o["id"] for o in choice.get("options") or []]
    n = int(choice.get("pick") or 1)
    if len(picks) != n:
        return f"Choose {n} of the options" if n != 1 else "Choose one of the options"
    bad = [p for p in picks if p not in ids]
    if bad:
        return f"{bad[0]} is not one of the options"
    if len(set(picks)) != len(picks):
        return "Choose each option once"
    return None


def answer(markers: list, choice: dict, picks: List[str], board: Optional[Board] = None) -> dict:
    """In place: apply an answered choice. {"text", "discard": bool (33.4: the DB side discards)}."""
    b = board or real()
    ctl = _ctl(markers, b)
    k, d = choice["kind"], choice.get("data") or {}
    out = {"text": "", "discard": False}
    if k in ("port", "displace", "india_return"):
        ms = [m for wh, us in d.get("all") or [[d["where"], d["units"]]] for m in take(markers, ctl, wh, d["power"], us)]
        for m in ms:
            m["space"] = picks[0]
        out["text"] = f"{_cap(pname(b, d['power']))}'s {len(ms)} unit{'s' if len(ms) != 1 else ''} from " \
                      f"{sname(b, d['where'])} to {sname(b, picks[0])} ({choice['rule']})"
    elif k == "excess":
        gone = []
        for u in picks:
            m = _by_id(markers, b, u)
            if m is not None:
                gone += eliminate(markers, b, [m])
        out["text"] = f"{_cap(pname(b, d['power']))} eliminates " + ", ".join(uname(b, t) for t in gone) + " (20.5)"
    elif k == "flags":
        markers.append({"kind": "piece", "type": f"m_{picks[0]}_control", "space": d["space"]})
        out["text"] = f"{sname(b, d['space'])} becomes {pname(b, picks[0])}'s (4.7.1, IE-R30)"
    elif k == "india_keep":
        gone = []
        keep = _by_id(markers, b, picks[0])
        for m in [x for x in markers if (b.pieces.get(x.get("type")) or {}).get("indian") and x is not keep
                  and (x.get("space") in b.spaces or x.get("space") in b.seas)]:
            gone += eliminate(markers, b, [m])
        kept = picks[0].partition("@")[0]
        out["text"] = f"The UK keeps {uname(b, kept)}; eliminated: " + (", ".join(uname(b, t) for t in gone) or "none") \
                      + " (33.2.2)"
    elif k == "italy_redeploy":
        placed = []
        for t, s in zip(d.get("units") or [], picks):
            m = next((x for x in markers if x.get("type") == t), None)
            if m is not None:
                m["space"] = s
                placed.append(f"{uname(b, t)} to {sname(b, s)}")
        out["text"] = "Italian redeployment (22.4): " + ("; ".join(placed) or "no army to move")
    elif k == "unstable":
        if picks[0] == "marker":
            STAB.take_card_marker(markers, "austria")
            out["text"] = "Austria-Hungary takes a -1 card marker (33.4 Unstable Situation)"
        else:
            out["discard"] = True
            out["text"] = "Austria-Hungary discards a random card (33.4 Unstable Situation)"
    elif k == "metternich":
        from . import influence as INF
        got = []
        for minor in picks:
            sid = INF.named_space(markers, minor)
            if not sid:
                continue
            m = next((x for x in markers if x.get("space") == sid and x.get("type") == "austria_dipl"), None)
            if m is None:
                markers.append({"kind": "piece", "type": "austria_dipl", "space": sid, "face": 1})
            else:
                m["face"] = 1
            got.append(f"{pname(b, minor)} ({sname(b, sid)})")
        out["text"] = "Metternich's Legacy (33.4): Austria-Hungary allied with " + " and ".join(got)
    else:
        raise ValueError(f"unknown choice {k}")
    return out


def describe(c: dict, board: Optional[Board] = None) -> str:
    """The bar's text for a choice waiting."""
    b = board or real()
    return f"{_cap(pname(b, c.get('who')))}: {c.get('msg')}"


# ── B-7 Metternich's Legacy (33.4) ───────────────────────────────────────────

def metternich_options(markers: list, board: Optional[Board] = None) -> List[dict]:
    """The minor powers Austria-Hungary may ally with at the end of turn 1's Diplomacy: on
    the map, with a space named after them, and no opponent's diplomacy marker in theirs."""
    from . import influence as INF
    b = board or real()
    ctl = _ctl(markers, b)
    minors = []
    for sid in b.spaces:
        o = ctl.owner(sid)
        if o and o not in PLAYERS and o not in ("rebels", "india", "csa") and o not in minors \
                and not (o in ITALIAN_MINORS and ctl.italy_unified):
            minors.append(o)
    out = []
    for mi in sorted(minors):
        spaces = [s for s in b.spaces if ctl.owner(s) == mi]
        if not INF.named_space(markers, mi):
            continue
        if any(m.get("space") in spaces and b.group(m) == "diplomacy"
               and (b.pieces.get(m.get("type")) or {}).get("power") not in (None, "austria") for m in markers):
            continue
        out.append({"id": mi, "label": _cap(pname(b, mi))})
    return out


def copy_markers(markers: list) -> list:
    return [copy.deepcopy(m) for m in markers if isinstance(m, dict)]

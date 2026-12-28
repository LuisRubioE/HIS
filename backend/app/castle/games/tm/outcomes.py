"""TM: every way a fight can end up, with its chance (the owner, 27 Dec 2026: "show all the possible
outcomes with their percentages ... it is not only winning or losing the battle"), told as a realignment
is previewed: one row for each way the place ends up.

odds.py counts the throws: how often each pair of losses comes. Here each pair is PLAYED to its end by the
code of the fight itself (battle.advance and answer, assault.advance, naval.advance, and the recount of the
sieges, sieges.check) over a copy of the map that nobody keeps (_Play), and what is on that map afterwards
is read (_read): who is left and where, who holds or besieges the place, whose leaders are captured. No
rule is written here a second time.

Where a player will choose between going inside and retreating (14.1) both ways are played, and the outcome
says that it is a choice. Losses that leave a choice are taken in the first legal way that costs no more
units than the hits (5.3): what is told is how many are left, not which.

Big stacks: a fight never ends worse for a side that has more units left, or whose enemy has fewer. So when
the best and the worst of a group of throws end alike, all of them do, and only those two are played
(_Ends.fill). The tests hold that against playing every one.
"""
import copy
from typing import Dict, Iterable, Iterator, List, Optional, Tuple

from . import assault as A
from . import battle as B
from . import engagement as E
from . import moves as mv
from . import naval as N
from . import sieges as SG
from . import spring as sp

# not the players' private settings, nor what waits for this fight to be over
NOT_READ = ("tm_battle_orders", "tm_plans", "tm_window_cfg", "tm_resp_cfg", "tm_maximilian_next", "tm_siege_retreats", "tm_engagement")
Cell = Tuple[bool, bool, int, int]              # the attacker had more hits; equal hits; units each side loses to the dice
RARE = 0.005                                    # rows under this are told together


class _Counter(dict):
    """A counter of the map: its values are plain, so it is copied in one go."""

    def __deepcopy__(self, _memo):
        return _Counter(self)


class _Same(dict):
    """A part of the game that no fight writes in place: not copied again."""

    def __deepcopy__(self, _memo):
        return self


class _Play:
    """A port that plays on a copy in memory: no game, no hands, no journal, and no dice."""

    def __init__(self, gv: dict, turn: int):
        self._gv, self._turn, self.told = gv, turn, []
        self.chose = False                             # a player chooses where the losers go

    def gv(self) -> dict:
        return self._gv

    def turn(self) -> int:
        return self._turn

    def players(self) -> List[str]:
        return list(E.IMPULSE)

    def save_gv(self, gv: dict) -> None:
        self._gv = gv

    def log(self, action_type: str, data: dict) -> None:
        self.told.append((action_type, data))

    def holds(self, _player: str, _nid: str) -> bool:
        return False                                   # the cards still to come are not counted

    def impulses(self, _player: str) -> int:
        return 0

    def roll(self, n: int, _why: str) -> List[int]:
        return [1] * n                                 # 9.2, which ally takes the odd loss: the number lost is the same

    def fork(self) -> "_Play":
        out = _Play(self._gv, self._turn)
        out.told, out.chose = list(self.told), self.chose
        return out


def near(gv: dict, sid: str, *also: str) -> List[dict]:
    """The markers that a land fight in sid reads: of the units, those of the place, next to it and in also and,
    elsewhere, those of the same kinds (5.3: the pool that makes change)."""
    here = {sid, B._hold(sid), *also}
    close = here | set(E.neighbours(sid))
    fam = lambda m: mv.cls_parts(sp._cls(m) or "||")[:2]
    units = [m for m in E._ms(gv) if m.get("kind") == "unit"]
    kinds = {fam(m) for m in units if m.get("space") in here}
    return [m for m in E._ms(gv) if m.get("kind") != "unit" or m.get("space") in close or fam(m) in kinds]


def bare(gv: dict, sid: str, naval: bool = False) -> dict:
    """The game as a fight in sid reads it, light to copy (at sea, of the units, every ship)."""
    ms = [m for m in E._ms(gv) if m.get("kind") != "unit" or N._ns(m)] if naval else near(gv, sid)
    out = {k: copy.deepcopy(v) for k, v in gv.items() if k not in NOT_READ + ("tm_markers", "tm_sieges")}
    out = {k: _Same(v) if isinstance(v, dict) else v for k, v in out.items()}
    siege = SG.sieges(gv).get(sid)
    return dict(out, tm_markers=[_Counter(m) for m in ms], tm_sieges={sid: copy.deepcopy(siege)} if siege else {})


# ── one fight, played to its end ─────────────────────────────────────────────

def _asked(gv: dict, st: dict) -> Optional[str]:
    """The player this question is put to, or None when no player answers for that side (engagement._stand_in)."""
    who = st["waiting"][0]
    if who in E.IMPULSE:
        return who
    return E.minor_player(gv, (st.get("pending") or {}).get("powers") or st["battle"]["def"]["powers"])


def _lose(port: _Play, st: dict) -> dict:
    """The next loss of the queue (battle.ask_losses, without the list of every choice that its form needs)."""
    gv, lo, field = port.gv(), st["loss_queue"][0], st["step"] == "b_losses"
    rule = (lo["first_cav"], B._half(gv, st, lo) if field else lo.get("half", True), lo.get("split", False), lo.get("all_cav", False))
    if lo["player"] in E.IMPULSE or E.minor_player(gv, lo["powers"]):
        have = sorted(E.by_class(E.picks_of(gv, lo["space"], lo["powers"])).items())
        ways = ([{"cls": c, "n": n} for c, n in lost.items() if n] for lost in E.loss_ways(have, min(lo["n"], sum(n for _c, n in have))))
        first = None
        for picks in ways:
            if B.why_illegal(gv, lo["space"], lo["powers"], lo["n"], rule[0], picks, *rule[1:]) is None:
                first = first or picks
                if not E.extra_losses(gv, lo["space"], picks):       # 5.3: no unit more than the hits
                    first = picks
                    break
        picks = first or []
    else:                                              # nobody answers for them: the server takes the first
        picks = (B.loss_options(gv, lo["space"], lo["powers"], lo["n"], *rule) or [[]])[0]
    B._take(port, st, lo, picks, auto=True)
    return st


def _answer(port: _Play, st: dict) -> dict:
    """What is asked on the way: no card, and any legal answer where it does not change how the place ends up."""
    step, pend, who = st["step"], st.get("pending") or {}, st["waiting"][0]
    mod = {"a": A, "b": B, "n": N}[step[0]]
    one = lambda xs: (port.__setattr__("chose", port.chose or len(xs or []) > 1), (xs or [None])[0])[1]
    if step == "n_losses":
        picks, left = [], pend["n"]
        for x in pend["avail"]:
            k = min(left, x["n"])
            left -= k
            picks += [{"cls": x["cls"], "n": k}] if k else []
        return N.answer(port, st, who, "losses", {"picks": picks})
    if step in ("b_trade", "a_trade"):
        return B.trade_answered(st, "pass")
    if step == "a_control":
        return A.answer(port, st, who, "control", {"power": pend["powers"][0]["value"]})
    if step == "b_break_ask":
        return B.answer(port, st, who, "break", {"to": one(pend["destinations"])})
    if step == "n_retreat":
        return N.answer(port, st, who, "retreat", {"to": one(pend["destinations"])})
    if step == "b_retreat_ask":                       # a garrison nobody plays
        return B.answer(port, st, who, *E.STAND_IN["retreat"](st))
    return B._window_closed(port, st) if mod is B else mod.window_closed(port, st)


class Fight:
    """A fight about to be rolled, and what each way of losing units leaves. kind: "battle", "assault" or "naval";
    gv and st: the map and the sequence as odds.py counted them."""

    def __init__(self, kind: str, gv: dict, st: dict):
        self.kind, self.sid, self.turn = kind, st["to"], st["turn"]
        self.naval = kind == "naval"
        self.gv = bare(gv, self.sid, self.naval)
        st = copy.deepcopy(st)
        if st.get("maximilian"):                       # his other city and his war are other fights
            st["maximilian"] = {k: v for k, v in st["maximilian"].items() if k not in ("next", "war_after")}
            if isinstance(self.gv.get("tm_maximilian"), dict):
                self.gv["tm_maximilian"] = _Same({k: v for k, v in self.gv["tm_maximilian"].items() if k not in ("war_after", "due")})
        self.st = st
        f = st["fight"] if self.naval else st["battle"]
        self.powers = {s: list(f[f"{s}_powers"] if self.naval else f[s]["powers"]) for s in ("att", "def")}
        self.me = st["mover"] if self.naval else f["att"]["player"]
        self.lead = {s: self._leaders(s) for s in ("att", "def")}
        self.siege = SG.sieges(self.gv).get(self.sid)
        self.ties = bool(st.get("maximilian") or not self.naval and f.get("relief"))         # 15.2, 20.7: equal hits end in another way
        self.units = {s: self._here(self.gv, s) for s in ("att", "def")}

    # what is on the map
    def _is(self, m: dict) -> bool:
        return bool(N._ns(m)) if self.naval else E._is_land_unit(m)

    def _here(self, gv: dict, side: str) -> int:
        return self._at(gv, side).get(self.sid, 0)

    def _at(self, gv: dict, side: str) -> Dict[str, int]:
        """How many units of the side's powers in each place of the map."""
        out: Dict[str, int] = {}
        for m in E._ms(gv):
            if m.get("kind") == "unit" and self._is(m) and (N._ns(m) if self.naval else E._power(m)) in self.powers[side]:
                s = m.get("space")
                if s and s != N.TURN_TRACK and not str(s).startswith("dungeon"):
                    out[s] = out.get(s, 0) + int(m.get("v") or 0)
        return out

    def _leaders(self, side: str) -> List[str]:
        if self.naval:
            who = self.me if side == "att" else self.st["fight"]["def_player"]
            return [m["id"] for m in N.naval_leaders(self.gv, self.sid, who, self.powers[side], self.turn)]
        return B.forces(self.gv, self.sid, self.powers[side])["leaders"]

    def force(self) -> Dict[str, list]:
        """The pieces of each side there now, as picks."""
        if self.naval:
            who = {"att": self.me, "def": self.st["fight"]["def_player"]}
            return {s: N.picks_at(self.gv, self.sid, self.powers[s], who[s], self.turn) for s in who}
        return {s: E.picks_of(self.gv, self.sid, self.powers[s]) for s in ("att", "def")}

    # the fight
    def play(self, cell: Cell, dice: Tuple[int, int]) -> dict:
        """The fight from its losses on: _read's facts. The winner is said apart from the losses, so that a bound
        no throw gives (more lost, and still more hits) may be played too (_Ends)."""
        port, st = self._struck(cell, dice)
        st, after = self._on(port, st, None)
        if st["step"] != "b_retreat_ask":
            return self._read(port, st, cell, after)
        ends, pend = [], st["pending"]
        for way in ("inside", "away") if pend.get("inside_max") or pend.get("leaders_in") else ("away",):      # 14.1: as its owner chooses
            gone = self._leave(port, st, way)
            if gone:
                p, s = gone
                s, _a = self._on(p, s, after)
                ends.append(self._read(p, s, cell, after))
        return _either(ends)

    def _leave(self, port: _Play, st: dict, way: str) -> Optional[Tuple[_Play, dict]]:
        """The retreat answered this way, by every owner of that side: the first of the answers (_ways) that the
        fight itself accepts, for the counters may not show some amounts (5.3), nor a space suit all those left out."""
        if st["step"] != "b_retreat_ask":
            return port, st
        for action in self._ways(st, way):
            p = port.fork()
            p.chose = action.pop("chose") or p.chose
            try:
                s = B.answer(p, copy.deepcopy(st), st["waiting"][0], "retreat", action)
            except E.Refused:
                continue
            p.save_gv(dict(p.gv(), tm_engagement=s))
            done = self._leave(p, s, way)
            if done:
                return done
        return None

    def counters(self, side: str, left: int) -> int:
        """The units left on the map of a side whose hits leave it these: fewer when the counters cannot show them (5.3)."""
        n = self.units[side] - left
        port, st = self._struck((False, False, n, 0) if side == "att" else (True, False, 0, n), (1, 0))
        return self._on(port, st, None, losses=True)[1][side]

    def _struck(self, cell: Cell, dice: Tuple[int, int]) -> Tuple[_Play, dict]:
        """The sequence with its dice thrown: the losses still to be taken."""
        won, tie, la, ld = cell
        port, st = _Play(self.gv, self.turn), copy.deepcopy(self.st)
        st["waiting"], st["pending"] = [], None
        hits = {"att": ld, "def": la}
        if self.naval:
            f = st["fight"]
            f.update(winner="att" if won else "def", roll={s: {"dice": [], "hits": hits[s]} for s in hits},
                     plan={s: self._ships(s, n) for s, n in (("att", la), ("def", ld))})
            f["queue"] = [s for s in ("def", "att") if f["plan"][s]["ks"] or f["plan"][s]["kc"]]          # as naval._result leaves it
            st = N._apply_next_loss(port, st)
        else:
            b = st["battle"]
            b["roll"] = {s: {"dice": [], "hits": hits[s], "n": n} for s, n in zip(("att", "def"), dice)}
            st = (A if self.kind == "assault" else B)._casualties(port, st)
            if self.kind == "battle":
                b = st["battle"]
                b["winner"] = "att" if won else "def"
                for s, h in (("att", 2 if won else 1), ("def", 1 if won or tie else 2)):
                    b["roll"][s]["hits"] = h
        port.save_gv(dict(port.gv(), tm_engagement=st))
        return port, st

    def _ships(self, side: str, n: int) -> dict:
        """The plan of naval.loss_plan for a side that loses n ships (corsairs or squadrons: as many leave)."""
        have = N.fleet_counts(self.gv, self.sid, self.powers[side])
        kc = min(n, have[1])
        return {"sq": have[0], "cor": have[1], "ks": n - kc, "kc": kc}

    def _on(self, port: _Play, st: dict, after: Optional[dict], losses: bool = False) -> Tuple[dict, dict]:
        """On to the end, or to a retreat its owner chooses (losses: until they are taken). after: who was left then."""
        for _ in range(200):
            step = st["step"]
            if after is None and (step in ("b_capture", "a_result", "done") or self.naval and step != "n_losses"):
                after = {s: self._here(port.gv(), s) for s in ("att", "def")}
            over = step not in ("n_losses", "n_retreat_open", "n_retreat") if self.naval else step == "done"      # at sea, the next fleet's is another fight
            if losses and after or over or step == "b_retreat_ask" and st.get("waiting") and _asked(port.gv(), st):
                return st, after
            if step in ("b_losses", "a_losses") and st.get("loss_queue"):
                st = _lose(port, st)
            else:
                st = _answer(port, st) if st.get("waiting") else {"a": A, "b": B, "n": N}[step[0]].advance(port, st)
            port.save_gv(dict(port.gv(), tm_engagement=st))
        raise RuntimeError(st["step"])                # a fight has an end

    @staticmethod
    def _ways(st: dict, way: str) -> Iterator[dict]:
        """The answers to a retreat, the likeliest first. inside: as many as fit, with their leaders, then fewer; away:
        everybody, if there is somewhere to go. An owner who has only one of the two does that. chose: those left
        outside have several spaces to go to."""
        pend = st["pending"]
        if pend.get("split"):                          # 15.2: the losses all of the relief force, or all of the besieged
            for i in (1, 0) if way == "inside" else (0, 1):
                yield {"to": pend["destinations"][0], "inside": [{"cls": c, "n": r[i]} for c, r in pend["split"].items() if r[i]], "chose": False}
            return
        dests, room, shut = pend.get("destinations") or [], int(pend.get("inside_max") or 0), pend.get("shut") or {}
        units = [(p["cls"], p["n"]) for p in pend.get("avail") or [] if p.get("cls")]
        ids = [p["item"]["id"] for p in pend.get("avail") or [] if p.get("item")] if pend.get("leaders_in") else []
        most = min(room, sum(n for _c, n in units))

        def told(inside: Dict[str, int], leaders: list) -> Iterator[dict]:
            out = {c.split("|")[0] for c, n in units if n > inside.get(c, 0)}
            fit = [s for s in dests if not out & set(shut.get(s) or [])] or [s for s in dests if out - set(shut.get(s) or [])]
            for to in fit + [s for s in dests if s not in fit] + ([] if fit else [None]):
                yield {"to": to, "inside": [{"cls": c, "n": n} for c, n in inside.items() if n], "leaders": leaders,
                       "chose": bool(out or pend.get("again")) and len(fit) > 1}
        may_in = bool(most or ids)
        if may_in and (way == "inside" or not dests):
            for k in range(most, -1 if ids else 0, -1):
                for lost in reversed(list(E.loss_ways(units, k))):
                    yield from told(lost, ids)
        if way == "away" and dests or not may_in:
            yield from told({}, [])

    # what it came to
    def _read(self, port: _Play, st: dict, cell: Cell, after: dict) -> dict:
        gv, sid, notes = port.gv(), self.sid, []
        retreats = [d for t, d in port.told if t in ("tm_battle_retreat", "tm_naval_retreat") or t == "tm_engage_end" and "eliminated" in d]
        if self.siege and not self.naval and SG.sieges(gv):      # at sea bare() left the besieging army out: the siege stays as it is
            gv, told = SG.check(gv, self.turn)
            retreats += told
        if any(d.get("eliminated") for d in retreats):
            notes.append("unfit" if any(d.get("eliminated") and d.get("inside") and d.get("result") != "broken" for d in retreats) else "no_way")
        chose = port.chose or any(d.get("choose") for d in retreats)
        f = {"after": after, "cell": cell, "siege": SG.siege_of(gv, sid, self.me), "round": SG.sieges(gv).get(sid)}
        spaces = {m.get("id"): str(m.get("space") or "") for m in E._ms(gv) if m.get("kind") == "leader"}
        caught = {}
        for s in ("att", "def"):
            at, was = self._at(gv, s), self._at(self.gv, s)
            f[s] = {"here": at.get(sid, 0), "away": sum(at.values()) - at.get(sid, 0) - (sum(was.values()) - was.get(sid, 0))}
            f[s]["to"] = () if chose or st.get("foreign_war") else tuple(sorted(mv.place_name(x) for x, n in at.items() if x != sid and n > was.get(x, 0)))
            caught[s] = tuple(i for i in self.lead[s] if i != "maximilian" and spaces.get(i, "dungeon").startswith("dungeon"))
        code = getattr(self, f"_{self.kind}_end")(f, st, port)
        side = "att" if f["att"]["away"] else "def"
        return dict(f, code=code, key=(code, f[side]["to"] if len(f[side]["to"]) == 1 else (), caught["att"], caught["def"], tuple(notes)))

    def _battle_end(self, f: dict, st: dict, _port) -> str:
        won, tie, _la, _ld = f["cell"]
        a, d = f["att"], f["def"]
        if st.get("foreign_war"):
            from .foreign_war import independents_left
            return "war_won" if not independents_left(_port.gv(), self.sid) else "war_on" if a["here"] else "war_wiped"
        if st["battle"].get("relief") or self.siege and set(SG.outside_powers(self.siege)) & set(self.powers["def"]):
            if not f["round"] or not set(SG.outside_powers(f["round"])) & set(self.powers["def"]):
                return "relieved" if won else "relieved_lost" if a["here"] + a["away"] > 0 else "relieved_dead"
            return "relief_on" if won else "relief_tie" if tie and a["here"] else "relief_back" if a["away"] else "relief_wiped"
        if a["here"]:
            # 20.7: a French city that Maximilian has won in the field is still to be assaulted, with nobody inside too
            if f["siege"] or (self.st.get("maximilian") or {}).get("mode") == "reconquer":
                return "siege" if d["here"] else "siege_left" if d["away"] else "siege_empty"
            return "beside" if d["here"] else "hold_left" if d["away"] else "hold"
        if a["away"]:
            if d["here"]:
                return "back" if not won else "denied" if E.fortified(self.gv, self.sid) else "won_back"
            return "back_empty"
        return "wiped" if d["here"] else "wiped_left" if d["away"] else "nobody"

    def _assault_end(self, f: dict, _st: dict, port) -> str:
        done = next((d for t, d in port.told if t == "tm_assault_result"), {})
        if done.get("success"):
            return "taken" if done.get("control") else "taken_not"
        own = SG.siege_of(self.gv, self.sid, self.me)      # 15, 9.2: an ally's siege there is another one
        if (f["siege"] if own else f["round"] or not self.siege and f["att"]["here"]):
            return "holds_out"
        if f["round"]:
            return "broken_ally" if f["after"]["att"] else "wiped"
        return "broken" if f["after"]["att"] else "assault_wiped"

    def _naval_end(self, f: dict, _st: dict, _port) -> str:
        a, d = f["att"], f["def"]
        if N.C.kind(self.sid) == "space":
            return ("port_on" if d["here"] else "port_sunk") if a["here"] + a["away"] else "sea_wiped"
        if a["here"]:
            return "sea_left" if d["away"] else "sea_sunk"
        if not a["away"]:
            return "sea_wiped"
        return "sea_back" if d["here"] else "sea_back_sunk"


def _either(ends: List[dict]) -> dict:
    """One outcome of the two that a player chooses between; it favours whom the better of them for that player does."""
    if len(ends) == 1 or ends[0]["key"] == ends[1]["key"]:
        return ends[0]
    a, b = ends
    both = lambda i: tuple(x for x in a["key"][i] if x in b["key"][i])
    code = {("siege", "siege_left"): "siege_choice", ("siege", "siege_empty"): "siege_choice", ("denied", "siege_left"): "denied_choice",
            ("denied", "siege_empty"): "denied_choice", ("wiped", "siege_left"): "wiped_choice", ("wiped", "siege_empty"): "wiped_choice",
            ("wiped", "siege"): "wiped_choice", ("denied", "siege"): "denied_choice", ("relieved_lost", "relief_back"): "relief_choice"}.get((a["code"], b["code"]), a["code"])
    return dict(a, code=code, key=(code, a["key"][1] if a["code"] == b["code"] and a["key"][1] == b["key"][1] else (), both(2), both(3), both(4)))


class _Ends:
    """How each cell of some fights ends. They are one battle that a Plague may have thinned out first (13.1):
    those with the same leaders left share what is played, by the units left."""

    def __init__(self, fights: List[Fight]):
        self.base: Dict[tuple, Fight] = {}
        for x in fights:
            k = tuple(x.lead["att"])
            if k not in self.base or x.units["att"] > self.base[k].units["att"]:
                self.base[k] = x
        self.known: Dict[tuple, dict] = {}
        self.played = 0

    def spot(self, x: Fight, cell: Cell) -> tuple:
        """The cell by the units left: (which fight plays it, won, tie, attackers left, defenders left)."""
        return tuple(x.lead["att"]), cell[0], cell[1] and x.ties, x.units["att"] - cell[2], x.units["def"] - cell[3]

    def play(self, spot: tuple, dice=(1, 0)) -> dict:
        if spot not in self.known:
            x = self.base[spot[0]]
            self.known[spot] = x.play((spot[1], spot[2], x.units["att"] - spot[3], x.units["def"] - spot[4]), dice)
            self.played += 1
        return self.known[spot]

    def fill(self, spots: Iterable[tuple]) -> Dict[tuple, dict]:
        groups: Dict[tuple, list] = {}
        for s in set(spots):
            groups.setdefault(s[:3], []).append(s[3:])
        out: Dict[tuple, dict] = {}
        for g, left in groups.items():
            self._fill(g, left, out)
        return out

    def _fill(self, g: tuple, left: list, out: dict) -> None:
        a, d = [x[0] for x in left], [x[1] for x in left]
        low, high = (min(a), max(d)), (max(a), min(d))
        if low == high:
            out[g + low] = self.play(g + low)
            return
        if self.play(g + low)["key"] == self.play(g + high)["key"]:
            out.update({g + x: self.known[g + low] for x in left})
            return
        # cut in two by the side whose units left make the difference
        i = 0 if min(a) < max(a) and (min(d) == max(d) or self.play(g + (min(a), min(d)))["key"] != self.play(g + high)["key"]) else 1
        ends = sorted(x[i] for x in left)
        cut = (ends[0] + ends[-1]) / 2
        self._fill(g, [x for x in left if x[i] <= cut], out)
        self._fill(g, [x for x in left if x[i] > cut], out)


# ── the rows ─────────────────────────────────────────────────────────────────

BETTER = ("taken", "hold", "hold_left", "siege_empty", "siege_left", "siege", "siege_choice", "war_won", "relieved", "relieved_lost", "relief_choice",
          "sea_sunk", "sea_left", "port_sunk")
NEITHER = ("relieved_dead", "denied_choice", "denied", "beside", "back_empty", "wiped_left", "nobody", "taken_not", "holds_out", "war_on", "relief_on",
           "relief_tie", "port_on", "sea_back_sunk")
WORSE = ("won_back", "back", "wiped", "wiped_choice", "broken", "broken_ally", "assault_wiped", "war_wiped", "relief_back", "relief_wiped", "sea_back", "sea_wiped", "plague")
ORDER = BETTER + NEITHER + WORSE


def favours(code: str) -> Optional[str]:
    """Whom the end of it favours, whoever had more hits: "att", "def", or None."""
    return "att" if code in BETTER else "def" if code in WORSE else None


def shares(ps: List[float], whole: int = 100) -> List[int]:
    """Whole percentages that add up to whole: the points that rounding loses go to the largest remainders."""
    out = [int(p * 100 + 1e-9) for p in ps]
    rest = sorted(range(len(ps)), key=lambda i: (out[i] - ps[i] * 100, -ps[i]))
    for i in rest[:max(0, whole - sum(out))]:
        out[i] += 1
    return out


Item = Tuple[float, Fight, Dict[Cell, tuple]]      # its weight, the fight, {Cell: (its chance, the dice of each)}


def table(fights: List[Item], nobody: float = 0.0, others: Iterable[List[Item]] = ()) -> Tuple[List[dict], List[dict]]:
    """One row for each way the place ends up, the best for the attacker first: {code, favours, p, pct, to, caught
    (leaders) and notes, each with always (in every throw of the row), lines: [{att, def: units left once the dice are paid, pct}], less: the pct of the lines under 1%, few: how
    many they are}. nobody: the chance that none gets there (13.1). others: the same fights with other dice (a cavalry
    charge); for each, only {better, worse}: how often it ends well or badly for the attacker."""
    ends = _Ends([x for _w, x, _c in fights])
    spots = lambda items: [(w * p, ends.spot(x, c), dice) for w, x, cells in items for c, (p, dice) in cells.items() if w * p > 0]
    mine, more = spots(fights), [spots(o) for o in others]
    how = ends.fill([s for cells in [mine] + more for _p, s, _d in cells])
    left = _left(ends, mine)
    groups: Dict[tuple, dict] = {}
    for p, s, _dice in mine:
        end = how[s]
        g = groups.setdefault((end["code"], end["key"][1]), {"code": end["code"], "to": end["key"][1], "p": 0.0, "caught": {"att": {}, "def": {}},
                                                             "notes": {}, "lines": {}})
        g["p"] += p
        for side, i in (("att", 2), ("def", 3)):
            for x in end["key"][i]:
                g["caught"][side][x] = g["caught"][side].get(x, 0.0) + p
        for x in end["key"][4]:
            g["notes"][x] = g["notes"].get(x, 0.0) + p
        k = (left[(s[0], "att", s[3])], left[(s[0], "def", s[4])])
        g["lines"][k] = g["lines"].get(k, 0.0) + p
    if nobody > 0:
        groups[("plague", ())] = {"code": "plague", "to": (), "p": nobody, "caught": {"att": {}, "def": {}}, "notes": {},
                                  "lines": {(0, max((x.units["def"] for _w, x, _c in fights), default=0)): nobody}}

    def good(cells: list) -> dict:
        by = {"att": 0.0, None: 0.0, "def": nobody}
        for p, s, _d in cells:
            by[favours(how[s]["code"])] += p
        return dict(zip(("better", "neither", "worse"), shares([by["att"], by[None], by["def"]])))
    return _told(sorted(groups.values(), key=lambda g: (ORDER.index(g["code"]), -g["p"]))), [good(c) for c in more]


def _left(ends: _Ends, cells: list) -> Dict[tuple, int]:
    """(leaders, side, units left by the hits) → the units left on the map: fewer when the counters cannot show them (5.3)."""
    out: Dict[tuple, int] = {}
    for s, end in ends.known.items():
        if not s[3] and not s[4]:                      # a bound no throw gives: one side always keeps a unit then (14 step 8)
            continue
        out[(s[0], "att", s[3])], out[(s[0], "def", s[4])] = end["after"]["att"], end["after"]["def"]
    for _p, s, _d in cells:
        for side, n in (("att", s[3]), ("def", s[4])):
            if (s[0], side, n) not in out:
                out[(s[0], side, n)] = ends.base[s[0]].counters(side, n)
    return out


def _name(lid: str) -> str:
    from ... import deck_engine as de
    return (de._tm_board_def()["leaders"].get(lid) or {}).get("name", lid)


def _told(groups: List[dict]) -> List[dict]:
    rare = [g for g in groups if g["p"] < RARE]
    if len(rare) > 1:                                 # a last row for all that hardly ever happens
        groups = [g for g in groups if g["p"] >= RARE] + [{"code": "rare", "to": (), "p": sum(g["p"] for g in rare), "parts": rare}]
    out = []
    for g, pct in zip(groups, shares([g["p"] for g in groups])):
        always = lambda p: p > g["p"] - 1e-9
        row = {"code": g["code"], "favours": favours(g["code"]), "p": g["p"], "pct": pct}
        if g["code"] == "rare":
            row["parts"] = [{"code": x["code"], "favours": favours(x["code"])} for x in g["parts"]]
            out.append(row)
            continue
        lines = sorted(g["lines"].items(), key=lambda x: (-x[1], x[0]))
        big = [x for x in lines if x[1] >= 0.01] or lines[:3]
        ps = shares([p for _k, p in big] + [g["p"] - sum(p for _k, p in big)], pct)
        row.update(to=list(g["to"]), notes=[{"code": x, "always": always(p)} for x, p in sorted(g["notes"].items())],
                   caught={s: [{"name": _name(i), "always": always(p)} for i, p in sorted(x.items())] for s, x in g["caught"].items() if x},
                   lines=[{"att": k[0], "def": k[1], "pct": n} for (k, p), n in zip(big, ps)], less=ps[-1], few=len(lines) - len(big))
        out.append(row)
    return out

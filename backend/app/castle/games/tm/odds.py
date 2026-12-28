"""TM: the odds of a fight before anybody commits to it (the owner, 26 Dec 2026).

What a field battle (14), an assault (15.1) or a naval combat (16.2) would give with the pieces on
the map as they are: each side's dice, the hits and losses to expect, and how often the attacker
wins. Exact figures, by counting every throw of the dice, never by drawing any: nothing here rolls,
writes or logs.

Nothing of the rules is copied. The forces, the dice of each side and the hits of a throw come from
the functions the fight itself uses (battle.forces, side_dice and hits; assault.counts,
attacker_dice and defender_dice; naval.fight_dice and loss_plan), and who fights whom from the same
openings (battle.init, assault._defenders, naval._begin_fight), looked at through a port that can
only read (_Look).

Only what is on the map and the Combat cards already declared (with what the Plague takes of those who
leave it, 13.1, and the other ships of the same Naval Move, 16.1): never a hand, an order given ahead
or a plan. So not counted, and the page says so: the cards still to come, interception, avoiding
the battle and withdrawing inside.

A Surprise Attack (TM-046) rolls first and the other side answers with what is left, which depends
on the units its player gives up: counted with those that leave it the best chance.
"""
import copy
from functools import lru_cache
from itertools import combinations
from math import comb
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from . import assault as A
from . import battle as B
from . import engagement as E
from . import outcomes as O
from . import plague as PL
from . import spring as sp

SURPRISE, ARQUEBUSIERS, TREACHERY = "TM-046", "TM-042", "TM-095"
Pool = Tuple[int, int, int]                     # dice, how many may hit on a 4, the lowest number that hits


class _Look:
    """A port that only looks: the openings of the fights read the map through it."""

    def __init__(self, gv: dict, turn: int):
        self._gv, self._turn = gv, turn

    def gv(self) -> dict:
        return self._gv

    def turn(self) -> int:
        return self._turn

    def players(self) -> List[str]:
        return list(E.IMPULSE)

    def log(self, *_a, **_k) -> None:
        """Nothing is written down."""


def _carry(gv: dict, frm: str, to: str, picks: list) -> Optional[dict]:
    """The map with these pieces already there, for the count alone (None: they are not all in frm). No
    change of counters is made for it: whether the counters allow the move is the move's own affair (5.3)."""
    ms, out = [dict(m) for m in E._ms(gv)], []
    want = E.by_class(picks)
    items = [(p["item"].get("kind"), p["item"].get("id")) for p in picks if p.get("item")]
    for m in ms:
        if m.get("space") == frm and m.get("kind") == "unit" and want.get(sp._cls(m)):
            have, c = int(m.get("v") or 0), sp._cls(m)
            k = min(have, want[c])
            want[c] -= k
            out.append(dict(m, space=to, v=k))
            if have > k:
                out.append(dict(m, v=have - k))
        elif m.get("space") == frm and (m.get("kind"), m.get("id")) in items:
            out.append(dict(m, space=to))
        else:
            out.append(m)
    return None if any(want.values()) else dict(gv, tm_markers=out)


# ── the dice ─────────────────────────────────────────────────────────────────

@lru_cache(maxsize=4096)
def hit_chances(n: int, four: int, low: int) -> Tuple[float, ...]:
    """The chance of 0, 1, 2… hits with n dice. Every mix of sixes, fives, fours and lower numbers,
    each as often as it comes, judged by battle.hits."""
    n = max(0, n)
    ways = [0] * (n + 1)
    d = {"src": four, "min": low}
    for six in range(n + 1):
        for five in range(n - six + 1):
            for fours in range(n - six - five + 1):
                rest = n - six - five - fours
                k = B.hits([6] * six + [5] * five + [4] * fours + [1] * rest, d)
                ways[k] += comb(n, six) * comb(n - six, five) * comb(n - six - five, fours) * 3 ** rest
    return tuple(w / 6 ** n for w in ways)


# a settled throw: (attacker's hits, defender's hits, dice of each) -> (did the attacker win, its losses, the defender's)
Settle = Callable[[int, int, int, int], Tuple[bool, int, int]]


class Sum(list):
    """[won, equal hits, hits of each, losses of each], and cells: how often each pair of losses comes, whoever
    had more hits: {(attacker had more, equal, the attacker's, the defender's): (chance, dice of each)} (outcomes.Cell)."""

    def __init__(self):
        super().__init__([0.0] * 6)
        self.cells: Dict[tuple, tuple] = {}

    def add(self, p: float, other: "Sum") -> None:
        for i, x in enumerate(other):
            self[i] += p * x
        for k, (q, dice) in other.cells.items():
            self.cells[k] = (self.cells.get(k, (0.0,))[0] + p * q, dice)


def _add(out: Sum, p: float, ah: int, dh: int, na: int, nd: int, settle: Settle) -> None:
    won, la, ld, *taken = settle(ah, dh, na, nd)
    for i, x in enumerate((1.0 if won else 0.0, 1.0 if ah == dh else 0.0, ah, dh, la, ld)):
        out[i] += p * x
    k = (won, ah == dh, *(taken or (la, ld)))
    out.cells[k] = (out.cells.get(k, (0.0,))[0] + p, (na, nd))


def _together(att: Pool, dfn: Pool, settle: Settle) -> Sum:
    out = Sum()
    dd = hit_chances(*dfn)
    for ah, pa in enumerate(hit_chances(*att)):
        for dh, pd in enumerate(dd):
            if pa and pd:
                _add(out, pa * pd, ah, dh, max(0, att[0]), max(0, dfn[0]), settle)
    return out


def _first(side: str, pool: Pool, answers: Callable[[int], Iterable[Tuple[float, Iterable[Pool]]]], settle: Settle) -> Sum:
    """side rolls first; answers(hits): [(the chance, the dice the other side may be left with, one for each way of
    taking those losses)], several when a die shares them out (9.2). It keeps what wins it most often."""
    out = Sum()
    for h, p in enumerate(hit_chances(*pool)):
        if not p:
            continue
        for share, others in answers(h):
            best = None
            for other in set(others):
                one = Sum()
                for k, q in enumerate(hit_chances(*other)):
                    if q and side == "att":
                        _add(one, q, h, k, max(0, pool[0]), max(0, other[0]), settle)
                    elif q:
                        _add(one, q, k, h, max(0, other[0]), max(0, pool[0]), settle)
                better = best is None or (one[0] < best[0] if side == "att" else one[0] > best[0])
                best = one if better else best
            if best:
                out.add(p * share, best)
    return out


def percent(p: float) -> int:
    """Whole percentages; 0 and 100 only when it is certain."""
    k = round(100 * p)
    return 1 if k == 0 and p > 1e-12 else 99 if k == 100 and p < 1 - 1e-12 else k


def _surprise(cards: Dict[str, list]) -> Optional[str]:
    """Who rolls first (battle._roll, assault._roll): the side that surprises, unless both do."""
    who = [s for s in ("att", "def") if SURPRISE in (cards.get(s) or [])]
    return who[0] if len(who) == 1 else None


def _told(kind: str, s: Sum, dice: Dict[str, float], units: Dict[str, int], who: Dict[str, dict], **more) -> dict:
    """The figures as they are given out; those of INNER only for this module."""
    return dict({"kind": kind, "raw": list(s), "win": percent(s[0]), "tie": percent(s[1]),
                 **{side: dict(who[side], dice=max(0, dice[side]), units=units[side],
                               hits=round(s[2 + i], 1), loses=round(s[4 + i], 1))
                    for i, side in enumerate(("att", "def"))}},
                **{k: v for k, v in more.items() if v})


# raw: the sums before they are rounded; cells: Sum.cells; at: (the map, the sequence) they were counted on;
# parts: with a Plague, [(the chance, units lost to it, the fight of those left)]
INNER = ("raw", "cells", "at", "parts")


def _clean(odds: List[dict], ends: bool = True) -> List[dict]:
    """What is given out. ends: with every way each fight can end up (outcomes.py)."""
    drop = lambda x: {k: v for k, v in x.items() if k not in INNER}
    out = []
    for x in odds:
        if ends:
            x = _ended(x)
        out.append(dict(drop(x), **({"charge": [drop(c) for c in x["charge"]]} if "charge" in x else {}),
                        **({"inside": drop(x["inside"])} if x.get("inside") else {})))
    return out


def _ended(x: dict) -> dict:
    """x with its outcomes, and what a charge or the besieged staying inside would change of them."""
    if "at" not in x:
        return x
    parts = [p for p in x.get("parts") or [(1.0, 0, x)] if p[0] > 0]
    fights = {id(y): O.Fight(x["kind"], *y["at"]) for _p, _h, y in parts if y}
    items = [(p, fights[id(y)], y["cells"]) for p, _h, y in parts if y]
    charged = [[(p, fights[id(y)], _charging(y, c["who"])["cells"]) for p, _h, y in parts if y] for c in x.get("charge") or []]
    rows, more = O.table(items, sum(p for p, _h, y in parts if not y), charged)
    gv, st = x["at"]
    if (st.get("battle") or {}).get("relief"):         # 15.2: whom the losses take, cavalry first after a charge, tells who may go inside
        more = []
        for c in x.get("charge") or []:
            its = [(p, *_charged(x["kind"], y, _charging(y, c["who"]))) for p, _h, y in parts if y]
            more.append(O.table(its, sum(p for p, _h, y in parts if not y), [its])[1][0])
    whole = O.Fight(x["kind"], gv, st) if x.get("parts") else items[0][1]
    out = dict(x, outcomes=rows, space=st["to"], units=whole.units, force=whole.force(),
               better=sum(r["pct"] for r in rows if r["favours"] == "att"), worse=sum(r["pct"] for r in rows if r["favours"] == "def"))
    if "charge" in x:
        out["charge"] = [dict(c, **g) for c, g in zip(x["charge"], more)]
    if x.get("inside") and "at" in x["inside"]:
        kept = x["inside"]
        out["inside"] = dict(kept, **O.table([(1.0, O.Fight(x["kind"], *kept["at"]), {})], 0.0, [[(1.0, O.Fight(x["kind"], *kept["at"]), kept["cells"])]])[1][0])
    return out


def _charged(kind: str, x: dict, c: dict) -> Tuple[O.Fight, dict]:
    """The fight x with the charges of c (_charging) already made, and its cells."""
    gv, st = x["at"]
    done = dict(st["battle"].get("charge") or {}, **{s: True for s in c.get("who") or []})
    return O.Fight(kind, gv, dict(st, battle=dict(st["battle"], charge=done))), c["cells"]


def _charging(x: dict, sides: list) -> dict:
    """x with these charges, or those of them it still has cavalry for."""
    left = [c for c in x.get("charge") or [] if set(c["who"]) <= set(sides)]
    return max(left, key=lambda c: len(c["who"])) if left else {"raw": x["raw"], "cells": x["cells"], "dice": {q: x[q]["dice"] for q in ("att", "def")}}


KINDS = ("reg", "mil", "cav", "art")


class _OneMore(Exception):
    """The split of the losses asks for a die more than those given (_Dice)."""


class _Dice(O._Play):
    """A port with these faces for the dice of 9.2."""

    def __init__(self, gv: dict, turn: int, faces: tuple):
        super().__init__(gv, turn)
        self.faces = list(faces)

    def roll(self, n: int, _why: str) -> List[int]:
        if len(self.faces) < n:
            raise _OneMore
        out, self.faces = self.faces[:n], self.faces[n:]
        return out


def _shared(gv: dict, st: dict, side: str, n: int, first_cav: bool, half: bool, step: str) -> List[Tuple[float, list]]:
    """[(the chance, the loss queue)]: how the fight splits n losses of a side between its powers, over every die of 9.2."""
    todo, out = [((), 1.0)], {}
    while todo:
        faces, p = todo.pop()
        s = {**{k: v for k, v in st.items() if k != "loss_queue"}, "battle": dict(st["battle"])}
        try:
            B._queue_losses(_Dice(gv, st.get("turn") or 1, faces), s, side, n, first_cav, then="", half=half, step=step)
        except _OneMore:
            todo += [(faces + (x,), p / 6) for x in range(1, 7)]
            continue
        k = repr(s["loss_queue"])
        out[k] = (out.get(k, (0.0,))[0] + p, s["loss_queue"])
    return list(out.values())


def _after_shared(gv: dict, st: dict, side: str, f: dict, n: int, first_cav: bool, half: bool, step: str) -> Iterable[Tuple[float, List[dict]]]:
    """_after_losses for a side of several powers: [(the chance, the force f after each way of losing n units)]."""
    for p, queue in _shared(gv, st, side, n, first_cav, half, step):
        left = {(0, (0,) * len(KINDS))}                 # (regulars and cavalry given so far: 14 step 8 counts the whole side's; lost, by KINDS)
        for i, lo in enumerate(queue):
            have, nxt = B._classes(gv, lo["space"], lo["powers"]), set()
            m = min(lo["n"], sum(h for _c, h, _k in have))
            for given in {g for g, _lost in left}:
                due = lambda x: dict(x, rc_need=max(0, x["rc_need"] - given)) if x.get("rc_need") is not None else x
                now = due(lo)
                need = B._half(gv, {"loss_queue": [now] + [due(x) for x in queue[i + 1:]]}, now)
                ways = {tuple(sum(w.get(c, 0) for c, _h, k in have if k == kind) for kind in KINDS)
                        for w in E.loss_ways([(c, h) for c, h, _k in have], m)
                        if B.loss_problem(have, m, lo["first_cav"], w, need, lo.get("split", False)) is None}
                nxt |= {(given + w[0] + w[2], tuple(a + b for a, b in zip(lost, w))) for g, lost in left if g == given for w in ways}
            left = nxt or left
        yield p, [dict(f, **dict(zip(KINDS, kept)), total=sum(kept)) for kept in {tuple(f[k] - x for k, x in zip(KINDS, lost)) for _g, lost in left}]


def _several(gv: dict, sid: str, powers) -> bool:
    return len({E._power(m) for q, f in E.land_at(gv, sid).items() if q in powers for m in f["units"]}) > 1


def _after_losses(f: dict, n: int, first_cav: bool, half: bool, outside: int = 0) -> Iterable[dict]:
    """The force f after each legal way (battle.loss_problem) of losing n units. outside: units of the
    same powers there that are not in the formation (15.1); they may be the ones lost."""
    have = [(k, f[k], k) for k in KINDS if f[k]] + ([("outside", outside, "reg")] if outside else [])
    n = min(n, sum(h for _c, h, _k in have))
    for lost in E.loss_ways([(c, h) for c, h, _k in have], n):
        if B.loss_problem(have, n, first_cav, lost, half) is not None:
            continue
        g = dict(f, **{k: f[k] - lost.get(k, 0) for k in KINDS})
        yield dict(g, total=sum(g[k] for k in KINDS))


# ── the field battle (14) ────────────────────────────────────────────────────

def _field(gv: dict, st: dict, charge: Dict[str, bool]) -> dict:
    b, sid = st["battle"], st["to"]
    f = {s: B.forces(gv, sid, b[s]["powers"]) for s in ("att", "def")}
    cards = b.get("cards") or {}

    def pool(side: str, force: dict) -> Pool:
        d = B.side_dice(force, side, side == "def" and bool(b.get("strategic")), charge[side], cards.get(side) or [],
                        cards.get("def" if side == "att" else "att") or [], st["mover"],
                        bonus=side == "att" or not st.get("foreign_war"))
        return d["n"], d["src"], d["min"]

    def settle(ah: int, dh: int, na: int, nd: int) -> Tuple[bool, int, int]:
        """battle._casualties: a tie is the defender's; both wiped out, the side with more dice keeps one."""
        la, ld = min(dh, f["att"]["total"]), min(ah, f["def"]["total"])
        if la == f["att"]["total"] and ld == f["def"]["total"]:
            la, ld = (la - 1, ld) if na > nd else (la, ld - 1)
        return ah > dh, la, ld
    mine = {s: pool(s, f[s]) for s in f}
    first = _surprise(cards)
    if first:
        other = "def" if first == "att" else "att"
        cav = charge[other] and ARQUEBUSIERS not in (cards.get(first) or [])          # battle._charged
        if _several(gv, sid, b[other]["powers"]):
            answers = lambda h: [(p, [pool(other, g) for g in gs]) for p, gs in _after_shared(gv, st, other, f[other], h, cav, True, "b_losses")]
        else:
            answers = lambda h: [(1.0, [pool(other, g) for g in _after_losses(f[other], h, cav, not b.get("relief"))])]
        s = _first(first, mine[first], answers, settle)
    else:
        s = _together(mine["att"], mine["def"], settle)
    return _told("battle", s, {k: v[0] for k, v in mine.items()}, {k: v["total"] for k, v in f.items()},
                 {"att": {"player": b["att"].get("player"), "powers": b["att"]["powers"]},
                  "def": {"players": b["def"].get("players") or [], "powers": b["def"]["powers"]}}, first=first,
                 # 21.8, as battle._retreat reads it: the attacker who wins must leave if any of them is left
                 holds=not b.get("relief") and not E.fortified(gv, sid) and all(q in E.INDEPENDENT_POWERS for q in b["def"]["powers"]),
                 cells=s.cells, at=(gv, st))


BEFORE_ATT = ("b_relief_ask", "b_resp", "b_resp_done", "b_trade", "b_charge_att")     # the charges not yet decided


def field(gv: dict, st: dict, charges: bool = True) -> Optional[dict]:
    """The field battle st["battle"] opens, with who may still charge: the figures without a charge, and
    what each charge would make of them (charges: False, when only the figures are wanted)."""
    b, sid = st["battle"], st["to"]
    f = {s: B.forces(gv, sid, b[s]["powers"]) for s in ("att", "def")}
    if not f["att"]["total"] or not f["def"]["total"]:
        return None                                   # no battle without two sides
    done = b.get("charge") or {}
    out = _field(gv, st, {s: bool(done.get(s)) for s in f})
    step = st.get("step")
    may = [s for s in f if f[s]["cav"] and not done.get(s) and (step in BEFORE_ATT or s == "def" and step == "b_charge_def")
           and (s == "att" or b["def"].get("players"))]          # a garrison nobody plays never charges
    out["charge"] = []
    if not charges:
        return out
    for who in [[s] for s in may] + ([may] if len(may) > 1 else []):
        x = _field(gv, st, {s: bool(done.get(s)) or s in who for s in f})
        out["charge"].append({"who": who, "win": x["win"], "raw": x["raw"], "cells": x["cells"], "dice": {s: x[s]["dice"] for s in f}})
    return out


def _with_relief(gv: dict, st: dict, charges: bool = True) -> Optional[dict]:
    """battle.init's figures; with units inside who may come out (15.2), those with them all, and in
    "inside" the chance if they stay in."""
    rel = st["battle"].get("relief") or {}
    if st["step"] != "b_relief_ask" or not rel.get("inside"):
        return field(gv, st, charges)

    def joined_by(chosen: list) -> Optional[dict]:
        port = O._Play(gv, st["turn"])
        s = B._relief_join(port, copy.deepcopy(st), chosen)
        return field(port.gv(), s, charges)
    out, kept = joined_by(rel["inside"]), joined_by([])
    if out and kept:
        out["inside"] = {"win": kept["win"], "raw": kept["raw"], "dice": kept["att"]["dice"], "cells": kept["cells"], "at": kept["at"]}
    return out


# ── the assault (15.1) ───────────────────────────────────────────────────────

def _lost(gv: dict, sid: str, powers, n: int) -> int:
    """What n hits cost these powers there: more when the counters cannot show what is left (5.3), with the
    losses that cost them least."""
    have = [(p["cls"], p["n"]) for p in E.picks_of(gv, sid, powers) if p.get("cls")]
    n = min(n, sum(h for _c, h in have))
    best = None
    for lost in E.loss_ways(have, n) if n else ():
        k = n + sum(x["n"] for x in E.extra_losses(gv, sid, [{"cls": c, "n": i} for c, i in lost.items() if i]))
        best = k if best is None else min(best, k)
        if best == n:
            break
    return n if best is None else best


def assault(gv: dict, sid: str, picks: list, b: dict, turn: int = 1, st: Optional[dict] = None) -> Optional[dict]:
    """b: the assault's battle (assault.start): sides, cards and the immediate assault's card. turn, st: the turn, or the
    sequence under way."""
    f, inside = A.counts(gv, sid, picks, b["att"]["powers"]), B.forces(gv, sid, b["def"]["powers"])
    if not f["total"]:
        return None
    there = B.forces(gv, sid, b["att"]["powers"])["total"]        # the losses may fall outside the formation too
    cards = b.get("cards") or {}
    ca, cd = cards.get("att") or [], cards.get("def") or []

    def att_pool(force: dict) -> Pool:
        return A.attacker_dice(force, inside["total"] > 0, ca, b.get("immediate")), 0, 5

    def def_pool(force: dict) -> Pool:
        n, four = A.defender_dice(force, cd)
        return n, four, 5

    costs = lru_cache(maxsize=None)(lambda side, n: _lost(gv, sid, b[side]["powers"], n))

    def settle(ah: int, dh: int, _na: int, _nd: int) -> Tuple[bool, int, int]:
        """assault._result: a hit at least, nobody left inside and somebody left to go in."""
        la, ld = costs("att", dh), costs("def", ah)
        won = ah >= 1 and ld == inside["total"] and la < there
        if b.get("immediate") == TREACHERY and there - la > inside["total"] - ld:
            won = True
        return won, la, ld, min(dh, there), min(ah, max(1, inside["total"]))         # with nobody inside a hit still counts
    mine = {"att": att_pool(f), "def": def_pool(inside)}
    first = _surprise(cards)
    if first == "att":
        if _several(gv, sid, b["def"]["powers"]):
            at = {"battle": b, "to": sid, "turn": turn}
            answers = lambda h: [(p, [def_pool(g) for g in gs]) for p, gs in _after_shared(gv, at, "def", inside, costs("def", h), False, False, "a_losses")]
        else:
            answers = lambda h: [(1.0, [def_pool(g) for g in _after_losses(inside, costs("def", h), False, False)])]
        s = _first("att", mine["att"], answers, settle)
    elif first:
        s = _first("def", mine["def"], lambda h: [(1.0, [att_pool(g) for g in _after_losses(f, costs("att", h), False, False, max(0, there - f["total"]))])], settle)
    else:
        s = _together(mine["att"], mine["def"], settle)
    out = _told("assault", s, {k: v[0] for k, v in mine.items()}, {"att": f["total"], "def": inside["total"]},
                {"att": {"player": b["att"].get("player"), "powers": b["att"]["powers"]},
                 "def": {"players": b["def"].get("players") or [], "powers": b["def"]["powers"]}}, first=first,
                cells=s.cells, at=(gv, dict(st or {"id": 0, "kind": "assault", "turn": turn, "mover": b["att"].get("player"), "powers": b["att"]["powers"],
                                                  "from": sid, "to": sid, "picks": picks}, battle=dict({"notes": [], "di": 0, "cards": {"att": [], "def": []}}, **b))))
    out["tie"] = 0                                    # equal hits decide nothing in an assault
    return out


def assault_plan(gv: dict, turn: int, sid: str, picks: list, dismount: Optional[dict] = None,
                 card: Optional[str] = None) -> List[dict]:
    """An assault not yet begun, by the formation chosen; dismount: {power: n}, as the assault's own dialog."""
    from . import dismount as DIS
    for pw, n in sorted((dismount or {}).items()):
        if n:
            gv, _what = DIS.dismount(gv, sid, pw, n)
            picks = DIS.convert_picks(picks, pw, n)
    powers = [q for q in E.mover_powers(picks) if q]
    if not powers:
        return []
    gv, st = E.lend(gv, {"turn": turn, "to": sid, "powers": powers, "war": E.war_powers(picks), "picks": picks})
    powers = st["powers"]
    inside, players = A._defenders(_Look(gv, turn), gv, sid, powers)
    out = assault(gv, sid, picks, {"att": {"player": E.mover_player(gv, picks), "powers": powers},
                                   "def": {"players": players, "powers": inside}, "immediate": card}, turn)
    return _clean([out] if out else [])


# ── the naval combat (16.2) ──────────────────────────────────────────────────

def naval(gv: dict, st: dict) -> Optional[dict]:
    """The combat st["fight"] opens."""
    from . import naval as N
    f, loc = st["fight"], st["to"]
    na, nd = N.fight_dice(gv, st)
    have = {s: N.fleet_counts(gv, loc, f[f"{s}_powers"]) for s in ("att", "def")}
    if not sum(have["att"]) or not sum(have["def"]):
        return None

    def settle(ah: int, dh: int, a: int, d: int) -> Tuple[bool, int, int]:
        won, plan, _keep = N.loss_plan(have, {"att": ah, "def": dh}, {"att": a, "def": d})
        return won == "att", plan["att"]["ks"] + plan["att"]["kc"], plan["def"]["ks"] + plan["def"]["kc"]
    s = _together((na, 0, 5), (nd, 0, 5), settle)
    return _told("naval", s, {"att": na, "def": nd}, {k: sum(v) for k, v in have.items()},
                 {"att": {"player": st["mover"], "powers": f["att_powers"]},
                  "def": {"players": [f["def_player"]] if f["def_player"] in E.IMPULSE else [], "powers": f["def_powers"]}},
                 cells=s.cells, at=(gv, st))


def _each_fleet(gv: dict, st: dict) -> List[dict]:
    """The enemy fleets in the place, each fought on its own (16.2): the figures against each as the map is now."""
    from . import naval as N
    if not N.fleet_at(gv, st["turn"], st["to"], st["powers"]):
        return []
    look, st = _Look(gv, st["turn"]), dict(st, fought=list(st.get("fought") or []))
    out = [naval(gv, N._begin_fight(look, dict(st, fought=list(st["fought"])), q)) for q in N._against(gv, st)]
    return [x for x in out if x]


# ── what is asked ────────────────────────────────────────────────────────────

def _gathered(gv: dict) -> Optional[dict]:
    """The map with the stacks of the Naval Move that waits for the others already at their destinations:
    "all moves are considered simultaneous" (16.1 step 2)."""
    for x in E.state(gv).get("stacks") or []:
        gv = _carry(gv, x["from"], x["to"], x["picks"]) if gv else None
    return gv


def _arrived(gv: dict, turn: int, frm: str, to: str, picks: list, charges: bool = True) -> List[dict]:
    """The fights these pieces would have in to."""
    from . import moves as mv
    from . import naval as N
    powers, mover = [q for q in E.mover_powers(picks) if q], E.mover_player(gv, picks)
    if not powers or not mover:
        return []
    st = {"id": 0, "turn": turn, "mover": mover, "powers": powers, "war": E.war_powers(picks), "from": frm, "to": to, "picks": picks}
    there = _carry(gv, frm, to, picks)
    joins = bool(there) and N.gathering(gv, picks)
    if joins:                                         # these first: a stack that waits may be bound for frm
        there = _gathered(there)
        st["powers"] = st["war"] = powers + [q for q in E.state(gv)["powers"] if q not in powers]
    if not there:
        return []
    there, st = E.lend(there, st)
    if all(mv.pick_cat(p) == "naval" for p in picks):
        return [dict(x, **({"joined": True} if joins else {})) for x in _each_fleet(there, st)]
    if not E.edge(frm, to):
        st["transport"] = True                        # 16.3: beaten, it is eliminated
    out = _with_relief(there, B.init(_Look(there, turn), st), charges)
    return [out] if out else []


def _out_of_the_plague(gv: dict, turn: int, frm: str, to: str, picks: list) -> List[dict]:
    """13.1: each unit that leaves a Plague is eliminated on a 1, 2 or 3 and each leader goes to the Turn
    Track on a 1 or 2, before the fight. Every throw of those dice, the units lost those that leave the
    mover the best chance ("the moving player may then decide which ones to lose")."""
    n, leaders = PL.units_of(picks), PL.leaders_of(picks)
    have = sorted(E.by_class(picks).items())
    whole = _arrived(gv, turn, frm, to, picks)
    if not whole:
        return []
    if whole[0]["kind"] == "battle":                 # 13.1 asks for many: only the units that these fights read
        gv = dict(gv, tm_markers=O.near(gv, to, frm))
    # none of these left: the other ships of the same Naval Move fight alone, if any go there
    there = _gathered(gv) if whole[0].get("joined") else None
    others = _each_fleet(there, dict(E.state(gv), to=to)) if there else []
    parts = []                                        # (the chance, the units lost, the fights of those left)
    for k in range(len(leaders) + 1):
        for out in combinations(leaders, k):
            p = (1 / 3) ** k * (2 / 3) ** (len(leaders) - k)
            for h in range(n + 1):
                best, most = others if h == n else [], -1.0
                for lost in E.loss_ways(have, h) if h < n else ():
                    left = PL.left(picks, [{"cls": c, "n": x} for c, x in lost.items()], list(out))
                    won = sum(x["raw"][0] for x in _arrived(gv, turn, frm, to, left, charges=False))
                    if won > most:
                        best, most = left, won
                if most >= 0:
                    best = _arrived(gv, turn, frm, to, best)
                parts.append((p * comb(n, h) / 2 ** n, h, best))
    return [_mixed(x, [(p, h, next((y for y in got if y["def"]["powers"] == x["def"]["powers"]), None)) for p, h, got in parts])
            for x in whole]


def _mixed(whole: dict, parts: List[Tuple[float, int, Optional[dict]]]) -> dict:
    """One figure of all those: whole, the one with nobody lost; None, nobody is left to fight."""
    mean = lambda f: sum(p * f(x) for p, _h, x in parts if x)
    s = [mean(lambda x: x["raw"][i]) for i in range(6)]
    s[4] += sum(p * h for p, h, _x in parts)
    who = {side: {k: v for k, v in whole[side].items() if k in ("player", "players", "powers")} for side in ("att", "def")}
    out = _told(whole["kind"], s, {"att": round(mean(lambda x: x["att"]["dice"]), 1), "def": whole["def"]["dice"]},
                {side: whole[side]["units"] for side in ("att", "def")}, who, plague=True, holds=whole.get("holds"), joined=whole.get("joined"), parts=parts,
                cells=whole["cells"], at=whole["at"])
    if "charge" in whole:
        out["charge"] = [{"who": c["who"], "win": percent(mean(lambda x: _charging(x, c["who"])["raw"][0])),
                          "dice": {"att": round(mean(lambda x: _charging(x, c["who"])["dice"]["att"]), 1), "def": c["dice"]["def"]}}
                         for c in whole["charge"]]
    if whole.get("inside"):
        out["inside"] = {"win": percent(mean(lambda x: (x.get("inside") or x)["raw"][0])),
                         "dice": round(mean(lambda x: x["inside"]["dice"] if x.get("inside") else x["att"]["dice"]), 1)}
    return out


def move(gv: dict, turn: int, frm: str, to: str, picks: list, ends: bool = False) -> List[dict]:
    """A legal move not yet made (movecheck.fight): the battle, or the naval combats, it would start if
    nobody intercepts, avoids it or withdraws. ends: with every way they can end up, for the destination chosen."""
    if not E.enabled(gv):
        return []                                     # the server does not run the fights of this game
    return _clean((_out_of_the_plague if PL.here(gv, frm) else _arrived)(gv, turn, frm, to, picks), ends)


def foreign_war(gv: dict, turn: int, box: str, player: str) -> List[dict]:
    """The battle of a Fight Foreign War action not yet taken (20.9)."""
    from . import foreign_war as FW
    port = O._Play(dict({k: v for k, v in gv.items() if k not in O.NOT_READ}, tm_engagement=None), turn)
    try:
        FW.start(port, box, player)
    except E.Refused:
        return []
    return now(port.gv())


NOT_JOINED = ("avoid", "organized", "withdraw_ask")            # the mover is there; the defender may still leave
FIELD_CARDS = BEFORE_ATT + ("b_charge_def", "b_catt", "b_cdef", "b_cancel")
ASSAULT_CARDS = ("a_rains", "a_resp", "a_trade", "a_catt", "a_cdef", "a_cancel")
NAVAL_CARDS = ("n_catt", "n_cdef", "n_cancel", "n_adm_before", "n_adm_before_open")


def now(gv: dict) -> List[dict]:
    """The fight being resolved (tm_engagement), until its dice are thrown, with the Combat cards declared."""
    return _clean(_now(gv))


def _now(gv: dict) -> List[dict]:
    from . import moves as mv
    st = E.state(gv)
    if not st:
        return []
    step, b = str(st.get("step") or ""), st.get("battle")
    if step == "n_gather":                            # the combats the stacks so far would have (16.1 step 2)
        there, places = _gathered(gv), list(dict.fromkeys(x["to"] for x in st.get("stacks") or []))
        return [dict(x, **({"place": mv.place_name(s)} if len(places) > 1 else {}))
                for s in places for x in _each_fleet(there, dict(st, to=s))] if there else []
    if step.startswith("n_"):
        if step in NAVAL_CARDS and st.get("fight") and not st["fight"].get("roll"):
            out = naval(gv, st)
            return [out] if out else []
        return _each_fleet(gv, st) if step in ("n_avoid", "n_order", "n_board") else []
    if step in NOT_JOINED and not b:
        b = B.init(_Look(gv, st["turn"]), st)
        out = _with_relief(gv, b)
        return [out] if out else []
    if not b or b.get("roll") or b.get("winner"):
        return []
    out = assault(gv, st["to"], st["picks"], b, st["turn"], st) if step in ASSAULT_CARDS else _with_relief(gv, st) if step in FIELD_CARDS else None
    return [out] if out else []

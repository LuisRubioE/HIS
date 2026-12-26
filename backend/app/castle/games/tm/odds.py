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

Only what is on the map and the Combat cards already declared: never a hand, an order given ahead
or a plan. So not counted, and the page says so: the cards still to come, interception, avoiding
the battle and withdrawing inside.

A Surprise Attack (TM-046) rolls first and the other side answers with what is left, which depends
on the units its player gives up: counted with those that leave it the best chance.
"""
from functools import lru_cache
from math import comb
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from . import assault as A
from . import battle as B
from . import engagement as E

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
Sum = List[float]                               # won, equal hits, hits of each, losses of each


def _add(out: Sum, p: float, ah: int, dh: int, na: int, nd: int, settle: Settle) -> None:
    won, la, ld = settle(ah, dh, na, nd)
    for i, x in enumerate((1.0 if won else 0.0, 1.0 if ah == dh else 0.0, ah, dh, la, ld)):
        out[i] += p * x


def _together(att: Pool, dfn: Pool, settle: Settle) -> Sum:
    out: Sum = [0.0] * 6
    dd = hit_chances(*dfn)
    for ah, pa in enumerate(hit_chances(*att)):
        for dh, pd in enumerate(dd):
            if pa and pd:
                _add(out, pa * pd, ah, dh, max(0, att[0]), max(0, dfn[0]), settle)
    return out


def _first(side: str, pool: Pool, answers: Callable[[int], Iterable[Pool]], settle: Settle) -> Sum:
    """side rolls first; answers(hits): the dice the other side may be left with, one for each way of
    taking those losses. It keeps what wins it most often."""
    out: Sum = [0.0] * 6
    for h, p in enumerate(hit_chances(*pool)):
        if not p:
            continue
        best = None
        for other in set(answers(h)):
            one: Sum = [0.0] * 6
            for k, q in enumerate(hit_chances(*other)):
                if q and side == "att":
                    _add(one, q, h, k, max(0, pool[0]), max(0, other[0]), settle)
                elif q:
                    _add(one, q, k, h, max(0, other[0]), max(0, pool[0]), settle)
            better = best is None or (one[0] < best[0] if side == "att" else one[0] > best[0])
            best = one if better else best
        for i, x in enumerate(best or []):
            out[i] += p * x
    return out


def percent(p: float) -> int:
    """Whole percentages; 0 and 100 only when it is certain."""
    k = round(100 * p)
    return 1 if k == 0 and p > 1e-12 else 99 if k == 100 and p < 1 - 1e-12 else k


def _surprise(cards: Dict[str, list]) -> Optional[str]:
    """Who rolls first (battle._roll, assault._roll): the side that surprises, unless both do."""
    who = [s for s in ("att", "def") if SURPRISE in (cards.get(s) or [])]
    return who[0] if len(who) == 1 else None


def _told(kind: str, s: Sum, dice: Dict[str, int], units: Dict[str, int], who: Dict[str, dict], **more) -> dict:
    return dict({"kind": kind, "win": percent(s[0]), "tie": percent(s[1]),
                 **{side: dict(who[side], dice=max(0, dice[side]), units=units[side],
                               hits=round(s[2 + i], 1), loses=round(s[4 + i], 1))
                    for i, side in enumerate(("att", "def"))}},
                **{k: v for k, v in more.items() if v})


KINDS = ("reg", "mil", "cav", "art")


def _after_losses(f: dict, n: int, first_cav: bool, half: bool, outside: int = 0) -> Iterable[dict]:
    """The force f after each legal way (battle.loss_problem) of losing n units. outside: units of the
    same powers there that are not in the formation (15.1); they may be the ones lost."""
    have = [(k, f[k], k) for k in KINDS if f[k]] + ([("outside", outside, "reg")] if outside else [])
    n = min(n, sum(h for _c, h, _k in have))

    def ways(i: int, left: int, lost: dict):
        if i == len(have):
            if not left and B.loss_problem(have, n, first_cav, lost, half) is None:
                yield lost
            return
        for k in range(min(have[i][1], left) + 1):
            yield from ways(i + 1, left - k, dict(lost, **{have[i][0]: k}))
    for lost in ways(0, n, {}):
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
        s = _first(first, mine[first], lambda h: [pool(other, g) for g in _after_losses(f[other], h, cav, not b.get("relief"))], settle)
    else:
        s = _together(mine["att"], mine["def"], settle)
    return _told("battle", s, {k: v[0] for k, v in mine.items()}, {k: v["total"] for k, v in f.items()},
                 {"att": {"player": b["att"].get("player"), "powers": b["att"]["powers"]},
                  "def": {"players": b["def"].get("players") or [], "powers": b["def"]["powers"]}}, first=first)


BEFORE_ATT = ("b_relief_ask", "b_resp", "b_resp_done", "b_trade", "b_charge_att")     # the charges not yet decided


def field(gv: dict, st: dict) -> Optional[dict]:
    """The field battle st["battle"] opens, with who may still charge: the figures without a charge, and
    what each charge would make of them."""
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
    for who in [[s] for s in may] + ([may] if len(may) > 1 else []):
        x = _field(gv, st, {s: bool(done.get(s)) or s in who for s in f})
        out["charge"].append({"who": who, "win": x["win"], "dice": {s: x[s]["dice"] for s in f}})
    return out


def _with_relief(gv: dict, st: dict) -> Optional[dict]:
    """battle.init's figures; with units inside who may come out (15.2), those with them all, and in
    "inside" the chance if they stay in."""
    rel = st["battle"].get("relief") or {}
    if st["step"] != "b_relief_ask" or not rel.get("inside"):
        return field(gv, st)
    b = st["battle"]
    kept = field(E.relocate(gv, st["to"], B._hold(st["to"]), rel["inside"]), st)
    joined = dict(b, att=dict(b["att"], powers=list(b["att"]["powers"]) + list(rel.get("mixed") or [])))
    out = field(gv, dict(st, battle=joined))
    if out and kept:
        out["inside"] = {"win": kept["win"], "dice": kept["att"]["dice"]}
    return out


# ── the assault (15.1) ───────────────────────────────────────────────────────

def assault(gv: dict, sid: str, picks: list, b: dict) -> Optional[dict]:
    """b: the assault's battle (assault.start): sides, cards and the immediate assault's card."""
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

    def settle(ah: int, dh: int, _na: int, _nd: int) -> Tuple[bool, int, int]:
        """assault._result: a hit at least, nobody left inside and somebody left to go in."""
        la, ld = min(dh, there), min(ah, inside["total"])
        won = ah >= 1 and ld == inside["total"] and la < there
        if b.get("immediate") == TREACHERY and there - la > inside["total"] - ld:
            won = True
        return won, la, ld
    mine = {"att": att_pool(f), "def": def_pool(inside)}
    first = _surprise(cards)
    if first == "att":
        s = _first("att", mine["att"], lambda h: [def_pool(g) for g in _after_losses(inside, h, False, False)], settle)
    elif first:
        s = _first("def", mine["def"], lambda h: [att_pool(g) for g in _after_losses(f, h, False, False, max(0, there - f["total"]))], settle)
    else:
        s = _together(mine["att"], mine["def"], settle)
    out = _told("assault", s, {k: v[0] for k, v in mine.items()}, {"att": f["total"], "def": inside["total"]},
                {"att": {"player": b["att"].get("player"), "powers": b["att"]["powers"]},
                 "def": {"players": b["def"].get("players") or [], "powers": b["def"]["powers"]}}, first=first)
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
    inside, players = A._defenders(_Look(gv, turn), gv, sid, powers)
    out = assault(gv, sid, picks, {"att": {"player": E.mover_player(gv, picks), "powers": powers},
                                   "def": {"players": players, "powers": inside}, "immediate": card})
    return [out] if out else []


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
                  "def": {"players": [f["def_player"]] if f["def_player"] in E.IMPULSE else [], "powers": f["def_powers"]}})


def _each_fleet(gv: dict, st: dict) -> List[dict]:
    """The enemy fleets in the place, each fought on its own (16.2): the figures against each as the map is now."""
    from . import naval as N
    if not N.fleet_at(gv, st["turn"], st["to"], st["powers"]):
        return []
    look, st = _Look(gv, st["turn"]), dict(st, fought=list(st.get("fought") or []))
    out = [naval(gv, N._begin_fight(look, dict(st, fought=list(st["fought"])), q)) for q in N._against(gv, st)]
    return [x for x in out if x]


# ── what is asked ────────────────────────────────────────────────────────────

def move(gv: dict, turn: int, frm: str, to: str, picks: list) -> List[dict]:
    """A legal move not yet made (movecheck.fight): the battle, or the naval combats, it would start if
    nobody intercepts, avoids it or withdraws."""
    from . import moves as mv
    if not E.enabled(gv):
        return []                                     # the server does not run the fights of this game
    powers, mover = [q for q in E.mover_powers(picks) if q], E.mover_player(gv, picks)
    if not powers or not mover:
        return []
    st = {"id": 0, "turn": turn, "mover": mover, "powers": powers, "from": frm, "to": to, "picks": picks}
    try:
        there = E.relocate(gv, frm, to, picks)
    except E.Refused:
        return []
    if all(mv.pick_cat(p) == "naval" for p in picks):
        return _each_fleet(there, st)
    out = _with_relief(there, B.init(_Look(there, turn), st))
    return [out] if out else []


NOT_JOINED = ("avoid", "organized", "withdraw_ask")            # the mover is there; the defender may still leave
FIELD_CARDS = BEFORE_ATT + ("b_charge_def", "b_catt", "b_cdef", "b_cancel")
ASSAULT_CARDS = ("a_rains", "a_resp", "a_trade", "a_catt", "a_cdef", "a_cancel")
NAVAL_CARDS = ("n_catt", "n_cdef", "n_cancel", "n_adm_before", "n_adm_before_open")


def now(gv: dict) -> List[dict]:
    """The fight being resolved (tm_engagement), until its dice are thrown, with the Combat cards declared."""
    st = E.state(gv)
    if not st:
        return []
    step, b = str(st.get("step") or ""), st.get("battle")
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
    out = assault(gv, st["to"], st["picks"], b) if step in ASSAULT_CARDS else _with_relief(gv, st) if step in FIELD_CARDS else None
    return [out] if out else []

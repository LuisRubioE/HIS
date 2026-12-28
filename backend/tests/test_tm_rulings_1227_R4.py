"""TM: every way a fight can end up, with its chance (castle/games/tm/outcomes.py; the owner, 27 Dec 2026).
Small fights are fought to their end with every throw of their dice by the server's own code, over a port
that gives those dice, and what is then on the map is told in this file's own words: the rows must say the same,
with the same chances."""
import copy
import inspect
import itertools
import json
import time

import pytest

from app.castle import models as cm
from app.castle.games.tm import assault as A
from app.castle.games.tm import battle as B
from app.castle.games.tm import engagement as E
from app.castle.games.tm import foreign_war as FW
from app.castle.games.tm import naval as N
from app.castle.games.tm import odds as O
from app.castle.games.tm import outcomes as OC
from app.castle.games.tm import sieges as SG
from app.castle.games.tm import spring as sp
from tests.test_rules_tm_assault import _besieged
from tests.test_rules_tm_battle import _find_from_home, _own
from tests.test_rules_tm_engagement import Fake, _board, _walk
from tests.test_rules_tm_naval import _gv as _sea, _ship
from tests.test_rules_tm_relief import _relief
from tests.test_tm_naval_transport_landing import _portuguese_leader
from tests.test_tm_audit2_f import SHIP, table  # noqa: F401  (table: a fixture)

FACES = ((1, 3 / 6), (4, 1 / 6), (6, 2 / 6))                 # 1, 2 and 3 never hit; 5 and 6 do alike (no card here changes that)

IND = "independent.reg.2-1"
LEADER = _portuguese_leader()


def throws(n):
    for t in itertools.product(FACES, repeat=n):
        w = 1.0
        for _f, p in t:
            w *= p
        yield w, [f for f, _p in t]


def ask(gv):
    """The odds as they are told at the last window before the dice (the map here is ready to roll)."""
    st = gv["tm_engagement"]
    step = {"b_roll": "b_catt", "a_roll": "a_cdef"}.get(st["step"], st["step"])
    return O.now(dict(gv, tm_engagement=dict(st, step=step, waiting=st["waiting"] or ["portugal"])))


def at(gv, sid, powers):
    return sum(int(m.get("v") or 0) for m in gv["tm_markers"] if m.get("kind") == "unit" and m.get("space") == sid
               and str(m.get("ctype", "")).split(".")[0] in powers and not str(m.get("ctype", "")).endswith(".ns"))


def total(gv, powers):
    return sum(int(m.get("v") or 0) for m in gv["tm_markers"] if m.get("kind") == "unit" and m.get("space") and m["space"] != "turn_track"
               and str(m.get("ctype", "")).split(".")[0] in powers and not str(m.get("ctype", "")).endswith(".ns"))


def finished(port, st, inside):
    """The fight to its end; whoever loses goes inside (as many as may) or away, as asked."""
    for _ in range(80):
        if not st or st["step"] in ("done", "battle", "n_fights", "n_places"):
            return st
        if not st.get("waiting"):
            st = E._advance(port)
            continue
        pend, who = st.get("pending") or {}, st["waiting"][0]
        if st["step"] == "b_retreat_ask":
            if pend.get("split"):                                # 15.2: the losses shared out between besieged and relief
                st = E.answer(port, who, "retreat", {"to": (pend.get("destinations") or [None])[0],
                                                     "inside": [{"cls": c, "n": r[1 if inside else 0]} for c, r in pend["split"].items() if r[1 if inside else 0]]})
                continue
            room, picks = pend.get("inside_max") or 0, []
            for p in [x for x in pend.get("avail") or [] if x.get("cls")]:
                k = min(room, p["n"])
                room -= k
                picks += [{"cls": p["cls"], "n": k}] if k else []
            dests = pend.get("destinations") or []
            ids = [p["item"]["id"] for p in pend.get("avail") or [] if p.get("item")] if pend.get("leaders_in") else []
            go_in = inside or not dests
            st = E.answer(port, who, "retreat", {"to": (dests or [None])[0], "inside": picks if go_in else [], "leaders": ids if go_in else []})
        elif st["step"] in ("b_losses", "a_losses"):
            st = E.answer(port, who, "losses", {"picks": pend["options"][0] if pend.get("options") else first_loss(st, port)})
        else:
            st = _walk(port, st, {}, stop=("battle", "b_retreat_ask", "b_losses", "a_losses", "n_fights"))
    raise AssertionError("did not finish")


def first_loss(st, port):
    left, out = st["pending"]["n"], []
    for x in sorted(st["pending"]["avail"], key=lambda c: "cav" not in str(c.get("cls"))):
        k = min(left, x["n"])
        left -= k
        out += [{"cls": x["cls"], "n": k}] if k else []
    return out


def told(gv, was, sid, att, dfn, won, tie):
    """What this file sees on the map after a field battle in the open or at a fortified place."""
    a, d = at(gv, sid, att), at(gv, sid, dfn)
    a_away = total(gv, att) - a > total(was, att) - at(was, sid, att)
    d_away = total(gv, dfn) - d > total(was, dfn) - at(was, sid, dfn)
    if a:
        if sid in (gv.get("tm_sieges") or {}):
            return "siege" if d else "siege_left" if d_away else "siege_empty"
        return "hold_left" if d_away else "hold" if not d else "beside"
    if a_away:
        return ("back" if not won else "won_back" if not E.fortified(was, sid) else "denied") if d else "back_empty"
    return "wiped" if d else "wiped_left" if d_away else "nobody"


def every_throw(gv, how, na, nd):
    """{what this file calls the end: its chance}, over every throw of the real fight; how(port, inside) → the end."""
    out = {}
    seen = {}                                               # what a pair of hits comes to is played once; every throw is rolled
    st = gv["tm_engagement"]
    for w, faces in throws(na + nd):
        k = None
        if "TM-046" not in str(st["battle"]["cards"]):
            r = B._roll(Fake(gv, dice=faces), copy.deepcopy(st))["battle"]["roll"]
            k = r["att"]["hits"], r["def"]["hits"]
            if k in seen:
                out[seen[k]] += w
                continue
        ends = []
        for inside in (True, False):
            port = Fake(gv, dice=faces + [1] * 12)
            finished(port, E._advance(port), inside)
            ends.append(how(port))
        name = ends[0] if ends[0] == ends[1] else {("siege", "siege_left"): "siege_choice", ("siege", "siege_empty"): "siege_choice",
                                                    ("denied", "siege_left"): "denied_choice", ("denied", "siege_empty"): "denied_choice",
                                                    ("wiped", "siege_left"): "wiped_choice", ("wiped", "siege_empty"): "wiped_choice"}.get(tuple(ends), ends[0])
        out[name] = out.get(name, 0.0) + w
        if k:
            seen[k] = name
    return out


def same(rows, want):
    got = {}
    for r in rows:
        assert r["code"] != "rare", r                       # not in fights as small as these
        got[r["code"]] = got.get(r["code"], 0.0) + r["p"]
    assert set(got) == set(want), (got, want)
    for k, p in want.items():
        assert abs(got[k] - p) < 1e-9, (k, got[k], p)
    whole(rows)


def whole(rows):
    """The percentages add up to 100, the lines of a row to its own, and the best for the attacker is first."""
    assert sum(r["pct"] for r in rows) == 100
    for r in rows:
        assert r["code"] == "rare" or sum(x["pct"] for x in r["lines"]) + r["less"] == r["pct"]
    order = [{"att": 0, None: 1, "def": 2}[r["favours"]] for r in rows if r["code"] != "rare"]
    assert order == sorted(order)


# ── the field battle (14.1) ──────────────────────────────────────────────────

def battle(att, dfn, kind="simple", leader=False, dfn_power="castile", charge=None, cards=None, **more):
    frm, to, _s, _o = _find_from_home(kind)
    ct = IND if dfn_power == "independent" else None
    gv = _own(_board(portugal=[(to, n, c) for n, c in att], **{dfn_power: [(to, dfn, ct)]}), frm, "portugal")
    if leader:
        gv["tm_markers"].append({"kind": "leader", "id": LEADER, "space": to})
    st = {"id": 1, "turn": 1, "mover": "portugal", "powers": ["portugal"], "from": frm, "to": to, "picks": E.picks_of(gv, to, ["portugal"]),
          "waiting": [], "pending": None, "notes": [], **more}
    st = B.init(Fake(gv), st)
    st["battle"]["cards"] = {"att": [], "def": [], **(cards or {})}
    st["battle"]["charge"] = {"att": False, "def": False, **(charge or {})}
    st["step"], st["waiting"], st["pending"] = "b_roll", [], None
    return dict(gv, tm_engagement=st), to


BATTLES = [
    dict(att=[(2, None)], dfn=1),
    dict(att=[(1, None)], dfn=2),
    dict(att=[(3, None)], dfn=1, kind="fortified"),
    dict(att=[(2, None)], dfn=2, kind="fortified"),                       # wins the dice and may not besiege: leaves
    dict(att=[(2, None)], dfn=2, dfn_power="independent"),                # 21.8: they hold, and the winner leaves
    dict(att=[(2, None)], dfn=1, leader=True),
    dict(att=[(2, None)], dfn=1, transport=True),                         # 16.3
    dict(att=[(1, None)], dfn=1, transport=True, leader=True),
    dict(att=[(1, None), (1, "portugal.cav.2-1")], dfn=1, charge={"att": True}),
    dict(att=[(2, None)], dfn=1, cards={"att": ["TM-046"]}),              # Surprise Attack
    dict(att=[(2, None)], dfn=1, cards={"def": ["TM-046"]}),
    dict(att=[(3, None)], dfn=2, kind="fortified", leader=True),
    dict(att=[(2, None)], dfn=2, dfn_power="independent", kind="fortified"),
]


@pytest.mark.parametrize("case", BATTLES)
def test_a_battle_ends_as_told_whatever_the_dice(case):
    gv, to = battle(**case)
    x = ask(gv)[0]
    dfn = [case.get("dfn_power", "castile")]

    def end(port):
        r = port.logged("tm_battle_result")[0]
        return told(port._gv, gv, to, ["portugal"], dfn, r["winner"] == "att", False)
    same(x["outcomes"], every_throw(gv, end, x["att"]["dice"], x["def"]["dice"]))


def test_the_losses_told_inside_a_row_are_those_of_the_dice():
    gv, to = battle(att=[(3, None)], dfn=2, kind="fortified")
    x = ask(gv)[0]
    want = {}
    for w, faces in throws(x["att"]["dice"] + x["def"]["dice"]):
        port = Fake(gv, dice=faces)
        st = B._casualties(port, B._roll(port, copy.deepcopy(gv["tm_engagement"])))
        lost = {s: sum(q["n"] for q in st.get("loss_queue") or [] if q["side"] == s) for s in ("att", "def")}
        k = (3 - lost["att"], 2 - lost["def"])
        want[k] = want.get(k, 0.0) + w
    got = {}
    for r in x["outcomes"]:
        for q in r["lines"]:
            got[(q["att"], q["def"])] = got.get((q["att"], q["def"]), 0) + q["pct"]
    assert x["units"] == {"att": 3, "def": 2}
    for k, p in got.items():
        assert abs(p - want[k] * 100) < 2.5, (k, p, want[k])           # whole points, in at most a few rows


def test_winning_the_dice_is_not_taking_the_place():
    """What the owner asked for: the dice and what comes of them are two things."""
    gv, _to = battle(att=[(2, None)], dfn=2, dfn_power="independent")
    rows = {r["code"]: r for r in ask(gv)[0]["outcomes"]}
    assert rows["won_back"]["favours"] == "def"                          # more hits, and he must leave (21.8)
    gv, _to = battle(att=[(2, None)], dfn=1)
    x = ask(gv)[0]
    assert {r["code"]: r["favours"] for r in x["outcomes"]}["back_empty"] is None      # equal hits, and nobody left inside


def test_a_leader_left_without_units_is_told_captured():
    gv, _to = battle(att=[(1, None)], dfn=3, leader=True, transport=True)
    lost = [r for r in ask(gv)[0]["outcomes"] if r["code"] == "wiped"][0]
    assert lost["caught"]["att"] == [{"name": OC._name(LEADER), "always": True}]


# ── relief (15.2) ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("n_relief,n_inside,n_besiegers", [(1, 1, 1), (2, 1, 2), (1, 2, 1)])
def test_a_relief_ends_as_told(n_relief, n_inside, n_besiegers):
    gv, frm, to = _relief(n_relief=n_relief, n_inside=n_inside, n_besiegers=n_besiegers)
    port = Fake(gv)
    st = _walk(port, E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t"), {}, stop=("battle", "b_relief_ask"))
    assert st["step"] == "b_relief_ask"
    x = O.now(port._gv)[0]
    assert x["inside"]["better"] + x["inside"]["neither"] + x["inside"]["worse"] == 100
    port = Fake(port._gv)
    st = E.answer(port, "portugal", "relief", {"picks": st["battle"]["relief"]["inside"]})
    now = dict(port._gv, tm_engagement=dict(copy.deepcopy(st), step="b_roll", waiting=[], pending=None))

    def end(port):
        r = port.logged("tm_battle_result")[0]
        after, _ev = SG.check(port._gv, 1)
        a, d = at(after, to, ["portugal"]), at(after, to, ["castile"])
        away = at(after, frm, ["portugal"])
        if to not in after["tm_sieges"]:
            return "relieved" if r["winner"] == "att" else "relieved_lost" if a + away else "relieved_dead"
        roll = port.logged("tm_battle_roll")[0]
        tie = roll["attacker"]["hits"] == roll["defender"]["hits"]
        assert d
        return "relief_on" if r["winner"] == "att" else "relief_tie" if tie and a else "relief_back" if away else "relief_wiped"
    want = {}
    for w, faces in throws(x["att"]["dice"] + x["def"]["dice"]):
        ends = []
        for inside in (True, False):                  # equal hits: his player chooses (the audit of 28 Dec 2026, ODDS-5)
            port = Fake(now, dice=faces)
            finished(port, E._advance(port), inside)
            ends.append(end(port))
        k = "relief_choice" if ends == ["relieved_lost", "relief_back"] else ends[0]
        want[k] = want.get(k, 0.0) + w
    same(x["outcomes"], want)


# ── the assault (15.3) ───────────────────────────────────────────────────────

@pytest.mark.parametrize("n_out,n_in,cards,immediate", [(3, 1, {}, None), (3, 2, {}, None), (2, 1, {}, "TM-052"), (2, 0, {}, None),
                                                        (2, 1, {"def": ["TM-046"]}, None), (4, 2, {}, None)])
def test_an_assault_ends_as_told(n_out, n_in, cards, immediate):
    gv, to = _besieged(n_out=n_out, n_in=n_in)
    picks = E.picks_of(gv, to, ["portugal"])
    inside, players = A._defenders(Fake(gv), gv, to, ["portugal"])
    st = {"id": 1, "kind": "assault", "turn": 1, "mover": "portugal", "powers": ["portugal"], "from": to, "to": to, "picks": picks,
          "battle": {"att": {"player": "portugal", "powers": ["portugal"]}, "def": {"players": players, "powers": inside},
                     "cards": {"att": [], "def": [], **cards}, "di": 0, "roll": None, "notes": [], **({"immediate": immediate} if immediate else {})},
          "step": "a_roll", "waiting": [], "pending": None}
    gv = dict(gv, tm_engagement=st)
    x = ask(gv)[0]
    before = E.board(gv, 1).controller(to)

    def end(port):
        after, _ev = SG.check(port._gv, 1)
        if port.logged("tm_assault_result")[0]["success"]:
            assert E.board(after, 1).controller(to) == "portugal" != before and to not in after["tm_sieges"]
            return "taken"
        if to in after["tm_sieges"]:
            return "holds_out"
        lost = port.logged("tm_battle_losses") + port.logged("tm_assault_losses")
        assert total(after, ["portugal"]) < n_out or lost
        return "broken" if total(after, ["portugal"]) else "assault_wiped"
    want = {}
    for w, faces in throws(x["att"]["dice"] + x["def"]["dice"]):
        port = Fake(gv, dice=faces + [1] * 8)
        finished(port, E._advance(port), True)
        k = end(port)
        want[k] = want.get(k, 0.0) + w
    same(x["outcomes"], want)


# ── the naval combat (16.2) ──────────────────────────────────────────────────

@pytest.mark.parametrize("place,mine,theirs", [("alboran", (1, 0), (1, 0)), ("alboran", (1, 1), (1, 0)), ("alboran", (2, 0), (0, 1)),
                                               ("alboran", (1, 0), (0, 2)), ("corunna", (2, 0), (1, 0))])
def test_a_naval_combat_ends_as_told(place, mine, theirs):
    foe = "north_africa" if place == "alboran" else "france"
    gv = _sea(*[_ship(place) for _ in range(mine[0])], *[_ship(place, face="C") for _ in range(mine[1])],
              *[_ship(place, foe) for _ in range(theirs[0])], *[_ship(place, foe, "C") for _ in range(theirs[1])])
    frm = "cadiz" if place == "alboran" else "biscay"
    st = {"id": 1, "kind": "naval", "turn": 1, "mover": "spain", "powers": ["spain"], "from": frm, "to": place, "picks": [],
          "fought": [], "notes": [], "waiting": ["spain"], "pending": None, "path": [frm, place]}
    st = N._begin_fight(Fake(gv), st, foe)
    gv = dict(gv, tm_engagement=dict(st, waiting=["spain"]))
    x = ask(gv)[0]
    ships = lambda g, sid, p: sum((N.ships(g, sid).get(p) or {}).get(f, 0) for f in "SC")
    alive = lambda g, p: sum(int(m.get("v") or 0) for m in g["tm_markers"] if N._ns(m) == p and m.get("space") and m["space"] != N.TURN_TRACK)
    want = {}
    for w, faces in throws(x["att"]["dice"] + x["def"]["dice"]):
        port = Fake(gv, dice=faces)
        s = N._result(port, N._roll(port, copy.deepcopy(gv["tm_engagement"])))
        for _ in range(20):
            if s["step"] in ("n_fights", "n_places", "done"):
                break
            port.save_gv(dict(port.gv(), tm_engagement=s))
            if s["step"] == "n_losses":
                s = N.answer(port, s, s["waiting"][0], "losses", {"picks": first_loss(s, port)})
            elif s["step"] == "n_retreat":
                s = N.answer(port, s, s["waiting"][0], "retreat", {"to": s["pending"]["destinations"][0]})
            else:
                s = N.window_closed(port, dict(s, waiting=[])) if s.get("waiting") else N.advance(port, s)
        g = port._gv
        a, d, a_all, d_all = ships(g, place, "spain"), ships(g, place, foe), alive(g, "spain"), alive(g, foe)
        if place == "alboran":
            k = ("sea_left" if d_all > d else "sea_sunk") if a else "sea_wiped" if not a_all else "sea_back" if d else "sea_back_sunk"
        else:
            assert not a                                              # 16.2: from a port the mover always leaves
            k = "sea_wiped" if not a_all else "port_on" if d else "port_sunk"
        want[k] = want.get(k, 0.0) + w
    same(x["outcomes"], want)


def test_of_two_fleets_each_fight_is_told_alone():
    alone = lambda *foes: O.move(_sea(*[_ship("cadiz") for _ in range(3)], *[_ship("portuguese", f) for f in foes]), 1, "cadiz", "portuguese",
                                 [{"cls": "spain|ns|S", "n": 3}], ends=True)
    one, two = alone("france"), alone("france", "portugal")
    assert len(two) == 2 and two[0]["outcomes"] == one[0]["outcomes"] and two[1]["outcomes"] == alone("portugal")[0]["outcomes"]
    assert one[0]["outcomes"][0]["code"] == "sea_sunk"


# ── a foreign war (20.9) ─────────────────────────────────────────────────────

@pytest.mark.parametrize("mine,theirs", [(1, 1), (2, 1), (2, 2), (1, 2)])
def test_a_foreign_war_ends_as_told_before_and_during(mine, theirs):
    gv = _board(france=[("war_burgundy", mine, "france.inf.1")], independent=[("war_burgundy", theirs, IND)])
    before = copy.deepcopy(gv)
    plan = O.foreign_war(gv, 1, "war_burgundy", "france")
    assert gv == before and len(plan) == 1
    port = Fake(gv)
    FW.start(port, "war_burgundy", "france")
    assert O.now(port._gv) == plan
    now = dict(port._gv, tm_engagement=dict(copy.deepcopy(port._gv["tm_engagement"]), step="b_roll", waiting=[], pending=None))
    want = {}
    for w, faces in throws(plan[0]["att"]["dice"] + plan[0]["def"]["dice"]):
        p = Fake(now, dice=faces)
        finished(p, E._advance(p), True)
        k = ("war_won" if p.logged("tm_foreign_war_end")[0]["won"] else "war_on" if at(p._gv, "war_burgundy", ["france"]) else "war_wiped")
        want[k] = want.get(k, 0.0) + w
    same(plan[0]["outcomes"], want)
    assert O.foreign_war(gv, 1, "war_burgundy", "portugal") == [] and O.foreign_war(gv, 1, "war_brittany", "france") == []


# ── a Plague before the battle (13.1) ────────────────────────────────────────

def test_after_a_plague_the_rows_are_those_of_the_battles_of_who_is_left():
    frm, to, _s, _o = _find_from_home()
    gv = _own(_board(portugal=[(frm, 2, None)], castile=[(to, 1, None)]), frm, "portugal")
    picks = E.picks_of(gv, frm, ["portugal"])
    gv["tm_markers"].append({"kind": "status", "type": "plague", "space": frm})
    x = O.move(gv, 1, frm, to, picks, ends=True)[0]
    assert x["plague"] and x["units"] == {"att": 2, "def": 1}
    want = {"plague": 0.25}                                             # each of two is lost on a 1, 2 or 3
    for n, p in ((1, 0.5), (2, 0.25)):
        there, sid = battle(att=[(n, None)], dfn=1)
        there["tm_markers"].append({"kind": "status", "type": "plague", "space": frm})
        for r in ask(there)[0]["outcomes"]:
            want[r["code"]] = want.get(r["code"], 0.0) + p * r["p"]
    same(x["outcomes"], want)
    assert [r for r in x["outcomes"] if r["code"] == "plague"][0]["pct"] == 25


# ── before it begins, the same as when it is fought ──────────────────────────

def test_a_transport_is_told_before_it_lands():
    frm, to = "lisbon", "seville"
    assert not E.edge(frm, to)
    gv = _own(_board(portugal=[(frm, 2, None)], castile=[(to, 3, None)]), frm, "portugal")
    rows = O.move(gv, 1, frm, to, E.picks_of(gv, frm, ["portugal"]), ends=True)[0]["outcomes"]
    whole(rows)
    assert not {"back", "back_empty"} & {r["code"] for r in rows} and "wiped" in {r["code"] for r in rows}       # 16.3: never back


def test_only_the_destination_chosen_gets_every_outcome():
    frm, to, _s, _o = _find_from_home()
    gv = _own(_board(portugal=[(frm, 3, None)], castile=[(to, 2, None)]), frm, "portugal")
    picks = E.picks_of(gv, frm, ["portugal"])
    quick, full = O.move(gv, 1, frm, to, picks)[0], O.move(gv, 1, frm, to, picks, ends=True)[0]
    assert "outcomes" not in quick and full["win"] == quick["win"]
    assert not any(k in full for k in O.INNER) and json.dumps(full)


def test_what_a_charge_changes_is_told_in_the_same_terms():
    gv, _to = battle(att=[(1, None), (3, "portugal.cav.2-1")], dfn=2)
    gv["tm_engagement"]["step"] = "b_charge_att"
    x = ask(gv)[0]
    c = x["charge"][0]
    assert c["better"] + c["neither"] + c["worse"] == 100 and c["better"] > x["better"]
    gv["tm_engagement"].update(step="b_catt")
    gv["tm_engagement"]["battle"]["charge"]["att"] = True
    y = ask(gv)[0]
    assert abs(y["better"] - c["better"]) <= 1                          # one rounds the rows, the other their sum


# ── the shortcut of the big stacks ───────────────────────────────────────────

BIG = [("fortified", 7, 5, "castile"), ("simple", 6, 6, "castile"), ("simple", 6, 5, "independent"), ("fortified", 5, 7, "castile")]


@pytest.mark.parametrize("kind,n,m,power", BIG)
def test_the_best_and_the_worst_speak_for_those_between(kind, n, m, power):
    gv, _to = battle(att=[(n, None)], dfn=m, kind=kind, dfn_power=power, leader=True)
    st = gv["tm_engagement"]
    x = OC.Fight("battle", gv, st)
    cells = O.field(gv, st)["cells"]
    ends = OC._Ends([x])
    spots = [ends.spot(x, c) for c in cells]
    short = ends.fill(spots)
    played = ends.played
    for s in spots:
        assert short[s]["code"] == ends.play(s)["code"] and short[s]["key"] == ends.play(s)["key"], s
    assert played < len(set(spots))


@pytest.mark.parametrize("kind", ["simple", "fortified"])
def test_a_big_battle_is_quick(kind):
    frm, to, _s, _o = _find_from_home(kind)
    gv = _board()
    for cls, sid, n in (("portugal|inf|R", frm, 12), ("portugal|inf|M", frm, 4), ("portugal|cav|", frm, 4),
                        ("castile|inf|R", to, 12), ("castile|inf|M", to, 5), ("castile|cav|", to, 3)):
        gv["tm_markers"] = sp._remake(gv["tm_markers"], cls, [(sid, n)])
    gv = _own(gv, frm, "portugal")
    took = []
    for _ in range(3):
        t = time.perf_counter()
        x = O.move(gv, 1, frm, to, E.picks_of(gv, frm, ["portugal"]), ends=True)[0]
        took.append(time.perf_counter() - t)
    whole(x["outcomes"])
    assert x["att"]["dice"] == 20 and min(took) < 1.0, took              # about 0.15 s; a busy machine is slower


def test_rounded_they_always_add_up():
    assert OC.shares([1 / 3, 1 / 3, 1 / 3]) == [34, 33, 33] and sum(OC.shares([0.005] * 200)) == 100
    assert OC.shares([0.996, 0.004]) == [100, 0]


# ── nothing is given away, nothing is written ────────────────────────────────

def test_no_private_order_changes_the_rows_and_the_game_is_not_touched():
    src = inspect.getsource(OC)
    assert "import random" not in src and "_hand" not in src
    gv, _to = battle(att=[(3, None)], dfn=2, kind="fortified")
    before = copy.deepcopy(gv)
    want = ask(gv)
    assert gv == before
    gv["tm_battle_orders"] = {"spain": {"combat": {"TM-044": "always"}}}
    gv["tm_plans"], gv["tm_resp_cfg"] = {"spain": {"x": 1}}, {"spain": {"TM-044": "never"}}
    assert ask(gv) == want


def test_the_route_tells_the_fight_of_a_move_and_of_a_war(table):  # noqa: F811
    t = table([SHIP("cadiz", "spain"), SHIP("cadiz", "spain"), SHIP("portuguese", "france"),
               {"kind": "unit", "space": "war_burgundy", "ctype": "france.inf.1", "v": 2, "face": "R"},
               {"kind": "unit", "space": "war_burgundy", "ctype": IND, "v": 1}], tm_rules={"engagement": True})
    gv, n = copy.deepcopy(t.gv), t.db.query(cm.CastleActionLog).count()
    pk = json.dumps([{"cls": "spain|ns|S", "n": 2}])
    r = t.call("spain", "GET", "/tm/odds", **{"from": "cadiz", "to": "portuguese", "picks": pk})
    assert r.status_code == 200 and r.json()["odds"][0]["outcomes"]
    whole(r.json()["odds"][0]["outcomes"])
    assert t.call("france", "GET", "/tm/odds", **{"from": "cadiz", "to": "portuguese", "picks": pk}).status_code == 403
    war = t.call("france", "GET", "/tm/odds", space="war_burgundy").json()["odds"]
    assert {x["code"] for x in war[0]["outcomes"]} <= {"war_won", "war_on", "war_wiped", "rare"}
    assert t.gv == gv and t.db.query(cm.CastleActionLog).count() == n


def test_the_page_has_words_for_every_end():
    from pathlib import Path
    js = (Path(__file__).resolve().parents[2] / "frontend/castle/static/js/tm-odds.js").read_text()
    words = js[js.index("const END"):js.index("const NOTE")]
    assert len(set(OC.ORDER)) == len(OC.ORDER)
    for code in OC.ORDER + ("rare",):
        assert f"\n  {code}: (" in words, code
    ends = set(__import__("re").findall(r'"([a-z_]+)"', "".join(inspect.getsource(f) for f in (
        OC.Fight._battle_end, OC.Fight._assault_end, OC.Fight._naval_end))))
    assert ends & {"hold", "taken", "sea_sunk"} and set(OC.ORDER) - ends == {"siege_choice", "denied_choice", "wiped_choice", "relief_choice", "plague"}

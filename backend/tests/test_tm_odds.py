"""TM: the odds of a fight before it is fought (castle/games/tm/odds.py). The figures are held against
the fight itself: every throw of the dice, run through the server's own battle, assault and combat."""
import copy
import inspect
import itertools
import json

import pytest

from app.castle import deck_engine as de, models as cm
from app.castle.games.tm import assault as A
from app.castle.games.tm import battle as B
from app.castle.games.tm import engagement as E
from app.castle.games.tm import naval as N
from app.castle.games.tm import odds as O
from tests.test_rules_tm_assault import _besieged
from tests.test_rules_tm_battle import _find_from_home, _own
from tests.test_rules_tm_engagement import Fake, _board, _walk
from tests.test_rules_tm_naval import _gv, _ship
from tests.conftest import tm_headlines_over
from tests.test_tm_audit2_f import LEAD, SHIP, SQ, card, table  # noqa: F401  (table: a fixture)

FACES = ((1, 3 / 6), (4, 1 / 6), (5, 1 / 6), (6, 1 / 6))        # 1, 2 and 3 never hit anything


def throws(n):
    for t in itertools.product(FACES, repeat=n):
        w = 1.0
        for _f, p in t:
            w *= p
        yield w, [f for f, _p in t]


def close(got, want, what=""):
    assert abs(got - want) < 1e-9, f"{what}: {got} against {want}"


@pytest.fixture
def raw(monkeypatch):
    """The figures before they are rounded: the last sum told."""
    seen = []
    told = O._told
    monkeypatch.setattr(O, "_told", lambda kind, s, *a, **k: (seen.append(list(s)), told(kind, s, *a, **k))[1])
    return seen


# ── the dice ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("n,four,low", [(0, 0, 5), (1, 1, 5), (3, 0, 5), (4, 2, 5), (4, 4, 5), (5, 5, 5), (3, 3, 6)])
def test_the_hits_of_a_throw_are_the_engines(n, four, low):
    want = [0.0] * (n + 1)
    for t in itertools.product(range(1, 7), repeat=n):
        want[B.hits(list(t), {"src": four, "min": low})] += 1 / 6 ** n
    got = O.hit_chances(n, four, low)
    assert len(got) == n + 1
    for a, b in zip(got, want):
        close(a, b)


def test_never_a_certainty_that_is_not_one():
    assert O.percent(0.9999) == 99 and O.percent(1.0) == 100 and O.percent(0.0001) == 1 and O.percent(0.0) == 0
    assert O.percent(0.496) == 50


# ── the field battle ─────────────────────────────────────────────────────────

def _battle(att, dfn, cards=None, charge=None, leaders=(), kind="simple"):
    """(the map with the battle open, before its dice)."""
    frm, to, _side, _o = _find_from_home(kind)
    gv = _own(_board(portugal=[(to, n, c) for n, c in att], castile=[(to, n, c) for n, c in dfn]), frm, "portugal")
    gv["tm_markers"] += [{"kind": "leader", "id": i, "space": to} for i in leaders]
    st = {"id": 1, "turn": 1, "mover": "portugal", "powers": ["portugal"], "from": frm, "to": to, "picks": E.picks_of(gv, to, ["portugal"]),
          "waiting": [], "pending": None, "notes": []}
    st = B.init(Fake(gv), st)
    st["battle"]["cards"] = {"att": [], "def": [], **(cards or {})}
    st["battle"]["charge"] = {"att": False, "def": False, **(charge or {})}
    st["step"], st["waiting"], st["pending"] = "b_catt", ["portugal"], None
    return dict(gv, tm_engagement=st)


CASES = [
    dict(att=[(2, None)], dfn=[(1, None)]),
    dict(att=[(1, None)], dfn=[(2, None)]),
    dict(att=[(1, None), (1, "portugal.cav.2-1")], dfn=[(1, None)], charge={"att": True}),
    dict(att=[(2, None)], dfn=[(1, None)], cards={"def": ["TM-044"]}),
    dict(att=[(2, None)], dfn=[(1, None)], cards={"def": ["TM-043"]}),
    dict(att=[(1, None)], dfn=[(1, None)], cards={"att": ["TM-042"]}),
]


@pytest.mark.parametrize("case", CASES)
def test_a_field_battle_against_every_throw_of_the_real_one(case, raw):
    gv = _battle(**case)
    out = O.now(gv)[0]
    na, nd = out["att"]["dice"], out["def"]["dice"]
    want = [0.0] * 6
    for w, faces in throws(na + nd):
        port = Fake(gv, dice=faces + [1] * 6)
        st = B._casualties(port, B._roll(port, copy.deepcopy(gv["tm_engagement"])))
        r = st["battle"]["roll"]
        assert len(r["att"]["dice"]) == na and len(r["def"]["dice"]) == nd
        lost = {s: min(sum(x["n"] for x in st.get("loss_queue") or [] if x["side"] == s), out[s]["units"]) for s in ("att", "def")}
        ah, dh = r["att"]["hits"], r["def"]["hits"]
        for i, x in enumerate((st["battle"]["winner"] == "att", ah == dh, ah, dh, lost["att"], lost["def"])):
            want[i] += w * x
    for i, x in enumerate(want):
        close(raw[0][i], x, ("won", "tie", "att hits", "def hits", "att loses", "def loses")[i])
    assert out["win"] == O.percent(want[0])


def test_a_surprise_attack_counts_the_losses_before_the_answer(raw):
    for side in ("att", "def"):
        raw.clear()
        gv = _battle(att=[(2, None)], dfn=[(1, None)], cards={side: ["TM-046"]})
        out = O.now(gv)[0]
        assert out["first"] == side
        won = 0.0
        for w, faces in throws(out["att"]["dice"] + out["def"]["dice"]):
            port = Fake(gv, dice=faces + [1] * 6)
            st = dict(copy.deepcopy(gv["tm_engagement"]), step="b_roll", waiting=[])
            port.save_gv(dict(gv, tm_engagement=st))
            _walk(port, E._advance(port), {}, stop=("battle", "b_retreat_ask"))
            won += w * (port.logged("tm_battle_result")[0]["winner"] == "att")
        close(raw[0][0], won, side)


def test_surprised_he_gives_up_what_costs_him_least():
    # artillery rolls no dice in the field: of one loss, the attacker struck first gives up a gun when the rule lets him
    left = list(O._after_losses({"reg": 2, "mil": 0, "cav": 0, "art": 1, "br": 0, "leaders": [], "total": 3}, 1, False, True))
    assert {(g["reg"], g["art"]) for g in left} == {(1, 1), (2, 0)}
    left = list(O._after_losses({"reg": 2, "mil": 0, "cav": 1, "art": 1, "br": 0, "leaders": [], "total": 4}, 1, True, True))
    assert {(g["cav"], g["total"]) for g in left} == {(0, 3)}            # his side charged: the first is cavalry


def test_the_charge_is_told_with_and_without_it():
    gv = _battle(att=[(1, None), (3, "portugal.cav.2-1")], dfn=[(2, None), (1, "castile.cav.2-1")])
    gv["tm_engagement"]["step"] = "b_charge_att"
    out = O.now(gv)[0]
    assert [x["who"] for x in out["charge"]] == [["att"], ["def"], ["att", "def"]]
    a, d, both = out["charge"]
    assert a["dice"]["att"] == out["att"]["dice"] + B.charge_dice(3) and a["win"] > out["win"]
    assert d["dice"]["def"] == out["def"]["dice"] + B.charge_dice(1) and d["win"] < out["win"]
    assert both["dice"] == {"att": a["dice"]["att"], "def": d["dice"]["def"]}
    gv["tm_engagement"]["step"] = "b_charge_def"
    assert [x["who"] for x in O.now(gv)[0]["charge"]] == [["def"]]
    gv["tm_engagement"]["step"] = "b_catt"
    assert O.now(gv)[0]["charge"] == []


def test_a_planned_move_gives_what_the_battle_then_has():
    frm, to, _s, _o = _find_from_home()
    gv = _own(_board(portugal=[(frm, 4, None)], castile=[(to, 3, None)]), frm, "portugal")
    before = copy.deepcopy(gv)
    plan = O.move(gv, 1, frm, to, [{"cls": "portugal|inf|R", "n": 3}], ends=True)[0]
    assert gv == before and (plan["att"]["dice"], plan["def"]["dice"]) == (3, 4) and plan["att"]["units"] == 3
    port = Fake(gv)
    st = _walk(port, E.start(port, frm, to, [{"cls": "portugal|inf|R", "n": 3}], by="t"), {}, stop=("avoid", "b_resp"))
    if st["step"] == "avoid":
        assert O.now(port._gv) == [plan]              # told to the one who decides to stand and fight, too
        st = _walk(port, st, {}, stop=("b_resp",))
    assert O.now(port._gv) == [plan]
    assert O.move(dict(gv, tm_rules={"engagement": False}), 1, frm, to, [{"cls": "portugal|inf|R", "n": 3}]) == []
    assert O.move(gv, 1, frm, to, [{"cls": "portugal|inf|R", "n": 9}]) == []          # more than there are


# ── the assault ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("n_out,n_in,cards,immediate", [
    (3, 1, {}, None), (2, 0, {}, None), (2, 1, {"def": ["TM-044"]}, None), (2, 1, {}, "TM-052"), (2, 1, {}, "TM-095"),
    (2, 1, {"att": ["TM-046"]}, None), (2, 1, {"def": ["TM-046"]}, None)])
def test_an_assault_against_every_throw_of_the_real_one(n_out, n_in, cards, immediate, raw):
    gv, to = _besieged(n_out=n_out, n_in=n_in)[:2]
    att = next(iter(gv["tm_sieges"][to]["powers"]))
    picks = E.picks_of(gv, to, [att])
    inside, players = A._defenders(Fake(gv), gv, to, [att])
    st = {"id": 1, "kind": "assault", "turn": 1, "mover": E.player_of(att), "powers": [att], "from": to, "to": to, "picks": picks,
          "battle": {"att": {"player": E.player_of(att), "powers": [att]}, "def": {"players": players, "powers": inside},
                     "cards": {"att": [], "def": [], **cards}, "di": 0, "roll": None, "notes": [], **({"immediate": immediate} if immediate else {})},
          "step": "a_cdef", "waiting": players, "pending": None}
    gv = dict(gv, tm_engagement=st)
    out = O.now(gv)[0]
    assert out["kind"] == "assault" and out["def"]["units"] == n_in
    won = 0.0
    for w, faces in throws(out["att"]["dice"] + out["def"]["dice"]):
        port = Fake(dict(gv, tm_engagement=dict(copy.deepcopy(st), step="a_roll", waiting=[])), dice=faces + [1] * 8)
        _walk(port, E._advance(port), {})
        won += w * bool(port.logged("tm_assault_result")[0]["success"])
    close(raw[0][0], won)
    if not cards and not immediate:                   # and the same before it begins
        assert O.assault_plan(gv, 1, to, picks) == [out]


def test_dismounting_first_changes_the_assaults_dice():
    gv, to = _besieged(n_out=2, n_in=1)[:2]
    att = next(iter(gv["tm_sieges"][to]["powers"]))
    gv["tm_markers"].append({"kind": "unit", "space": to, "ctype": f"{att}.cav.2-1", "v": 2})
    picks = E.picks_of(gv, to, [att])
    before = copy.deepcopy(gv)
    a, b = O.assault_plan(gv, 1, to, picks)[0], O.assault_plan(gv, 1, to, picks, {att: 2})[0]
    assert (a["att"]["dice"], b["att"]["dice"]) == (1, 2) and gv == before


# ── the naval combat ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("mine,theirs", [((1, 0), (1, 0)), ((1, 0), (0, 2)), ((1, 1), (1, 0)), ((2, 0), (0, 1))])
def test_a_naval_combat_against_every_throw_of_the_real_one(mine, theirs, raw):
    gv = _gv(*[_ship("alboran") for _ in range(mine[0])], *[_ship("alboran", face="C") for _ in range(mine[1])],
             *[_ship("alboran", "north_africa") for _ in range(theirs[0])], *[_ship("alboran", "north_africa", "C") for _ in range(theirs[1])])
    st = {"id": 1, "kind": "naval", "turn": 1, "mover": "spain", "powers": ["spain"], "from": "cadiz", "to": "alboran", "picks": [],
          "fought": [], "notes": [], "waiting": ["spain"], "pending": None}
    st = N._begin_fight(Fake(gv), st, "north_africa")
    gv = dict(gv, tm_engagement=dict(st, waiting=["spain"]))
    out = O.now(gv)[0]
    want = [0.0] * 6
    for w, faces in throws(out["att"]["dice"] + out["def"]["dice"]):
        port = Fake(gv, dice=faces)
        st = N._result(port, N._roll(port, copy.deepcopy(gv["tm_engagement"])))
        f = st["fight"]
        p, r = f["plan"], f["roll"]
        for i, x in enumerate((f["winner"] == "att", r["att"]["hits"] == r["def"]["hits"], r["att"]["hits"], r["def"]["hits"],
                               p["att"]["ks"] + p["att"]["kc"], p["def"]["ks"] + p["def"]["kc"])):
            want[i] += w * x
    for i, x in enumerate(want):
        close(raw[0][i], x, str(i))


def test_the_defender_in_a_port_has_its_die():
    st = lambda to: {"id": 1, "turn": 1, "mover": "spain", "powers": ["spain"], "to": to, "fought": []}
    at = lambda to: O._each_fleet(_gv(_ship(to), _ship(to, "france")), st(to))[0]
    assert (at("portuguese")["def"]["dice"], at("corunna")["def"]["dice"]) == (2, 3)


def test_a_naval_move_is_told_one_combat_for_each_enemy_fleet():
    gv = _gv(_ship("cadiz"), _ship("cadiz"), _ship("portuguese", "france"), _ship("portuguese", "portugal"))
    before = copy.deepcopy(gv)
    out = O.move(gv, 1, "cadiz", "portuguese", SQ("spain", 2))
    assert [x["def"]["powers"] for x in out] == [["france"], ["portugal"]] and gv == before
    assert all((x["att"]["dice"], x["def"]["dice"]) == (4, 2) and x["win"] > 50 for x in out)


def test_the_places_a_move_reaches_come_with_the_odds_of_their_fight(table):  # noqa: F811
    t = table([SHIP("cadiz", "spain"), SHIP("cadiz", "spain"), SHIP("portuguese", "france")], tm_rules={"engagement": True},
              tm_impulse={"turn": 1, "n": 1, "current": "spain", "passes": 0,          # in Spain's impulse: out of it nothing may move (audit 4, CORG-7)
                          "log": [{"n": 1, "player": "spain", "kind": "ops", "card": "X", "cp": 5, "spent": []}]})
    tm_headlines_over(t.db, t.gid, 1)
    gv = copy.deepcopy(t.gv)
    r = t.call("spain", "GET", "/tm/move-targets", **{"from": "cadiz", "picks": json.dumps(SQ("spain", 2))}).json()["targets"]
    fights = [x["fight"] for x in r if (x.get("fight") or {}).get("kind") == "naval"]
    assert fights and all(f["odds"] and 0 <= f["odds"][0]["win"] <= 100 for f in fights)
    assert not any("odds" in (x.get("fight") or {}) for x in r if (x.get("fight") or {}).get("kind") != "naval") and t.gv == gv


# ── nothing is given away, nothing is written ────────────────────────────────

def test_only_the_map_and_the_cards_declared():
    src = inspect.getsource(O)
    for word in ("holds(", "_hand", "tm_plans", "tm_battle_orders", "tm_window_cfg", "tm_resp_cfg", "import random", "rng", "save_gv", ".roll("):
        assert word not in src, word
    gv = _battle(att=[(2, None)], dfn=[(2, None)])
    same = O.now(gv)
    gv["tm_battle_orders"] = {"spain": {"combat": {"TM-044": "always"}}}
    gv["tm_plans"] = {"spain": {"x": 1}}
    gv["tm_window_cfg"] = {}
    assert O.now(gv) == same


def test_through_the_routes_the_same_for_everybody_and_nothing_written(table):  # noqa: F811
    t = table([SHIP("alboran", "spain"), SHIP("alboran", "spain"), SHIP("gibraltar", "north_africa", "C")], tm_rules={"engagement": True})
    gv = copy.deepcopy(t.gv)
    rows = lambda: (t.db.query(cm.CastleCommand).count(), t.db.query(cm.CastleActionLog).count())
    seen = lambda: t.call("spain", "GET", "").json()["sync_token"]
    n, token = rows(), seen()
    r = t.call("spain", "GET", "/tm/odds")
    assert r.status_code == 200 and r.json() == {"odds": []}               # no fight under way
    # an assault of his own: read only; with another's pieces, no
    pk = json.dumps([{"cls": "castile|inf|R", "n": 1}])
    assert t.call("spain", "GET", "/tm/odds", space="granada", picks=pk).status_code == 200
    assert t.call("france", "GET", "/tm/odds", space="granada", picks=pk).status_code == 403
    assert t.call("spain", "GET", "/tm/odds", space="granada", picks="nonsense").status_code == 422
    assert t.gv == gv and rows() == n and seen() == token


def test_a_card_played_for_another_besieger_counts_all_his_units(table):  # noqa: F811
    gv, to = _besieged(n_out=4, n_in=1)
    t = table()
    t.put({"tm_markers": gv["tm_markers"], "tm_sieges": gv["tm_sieges"]})
    r = t.call("france", "GET", "/tm/odds", space=to, card="TM-052").json()["odds"]
    assert r[0]["att"]["units"] == 4 and r[0]["att"]["dice"] == 3          # half of four, and the card's die
    pk = json.dumps([{"cls": "portugal|inf|R", "n": 4}])
    assert t.call("portugal", "GET", "/tm/odds", space=to, picks=pk).json()["odds"][0]["att"]["dice"] == 2


def test_the_combat_panels_figures_do_not_change_with_a_hand(table):  # noqa: F811
    gv = _battle(att=[(3, None)], dfn=[(2, None)])
    t = table()
    t.put({"tm_markers": gv["tm_markers"], "tm_engagement": gv["tm_engagement"], "tm_rules": gv["tm_rules"]})
    ask = lambda who: t.call(who, "GET", "/tm/odds").json()
    first = ask("spain")
    assert first["odds"][0]["kind"] == "battle"
    card(t, "TM-044", "Fierce Defense", holder="spain")
    assert all(ask(who) == first for who in ("spain", "portugal", "france", "muslim", "moderator"))


def test_a_game_saved_before_this_reads_as_nothing():
    for gv in ({}, {"tm_engagement": None}, {"tm_engagement": {"step": "done"}}, {"tm_engagement": {"id": 1, "step": "rains", "to": "toledo"}},
               {"tm_engagement": {"id": 1, "step": "p_losses", "kind": "piracy"}}):
        assert O.now(gv) == []

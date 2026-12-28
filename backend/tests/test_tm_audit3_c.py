"""TM: the third audit's findings on battles, sieges, movement, the change of counters (5.3, 17.1)
and the odds. Each test names its finding and its rule."""
import collections
import copy
import json
import math
import random
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from app.castle import deck_engine as de
from app.castle.games.tm import actions as ACT
from app.castle.games.tm import assault as A
from app.castle.games.tm import battle as B
from app.castle.games.tm import diplomacy as DIP
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import movecheck as MC
from app.castle.games.tm import moves as MV
from app.castle.games.tm import naval as N
from app.castle.games.tm import odds as ODDS
from app.castle.games.tm import sieges as SG
from app.castle.games.tm import spring as SP
from app.castle.games.tm import winter_fleet as WF
from app.castle.games.tm import winter_home as WH
from tests.test_rules_tm_engagement import D, Fake, _board, _find, _walk, in_battle
from tests.test_rules_tm_ocean_piracy import OFake

CAT = D["catalog"]


def inf(space, power, *values, face="R"):
    """The infantry counters of these values in a space."""
    return [{"kind": "unit", "space": space, "ctype": f"{power}.inf.{v}", "v": v, "face": face} for v in values]


def ind(space, *values):
    """The independents of a space."""
    return [{"kind": "unit", "space": space, "ctype": f"independent.reg.{'5' if v == 5 else '2'}-1", "v": v} for v in values]


def total(ms, space, cls):
    return SP.class_totals(ms).get((space, cls), 0)


def stacks(ms):
    return {k: n for k, n in SP.class_totals(ms).items() if k[0] is not None}


# ── 5.3, 17.1: the change of counters over the whole board ───────────────────

def _cases(n, seed):
    rnd = random.Random(seed)
    classes = sorted({c for ct in CAT if CAT[ct]["unit"] != "ns"
                      for c in [SP._cls({"kind": "unit", "ctype": ct, "v": 1})]})
    for _ in range(n):
        kinds = SP._kinds(rnd.choice(classes))
        avail = tuple(rnd.randint(0, min(3, CAT[k["ct"]]["count"])) for k in kinds)
        totals = tuple(sorted((rnd.randint(1, 8) for _ in range(rnd.randint(1, 4))), reverse=True))
        yield kinds, tuple(tuple(k["values"]) for k in kinds), avail, totals


def test_change_is_found_whenever_there_is_one():
    found = 0
    for kinds, values, avail, totals in _cases(1200, 7):
        got, want = SP.make_change(values, avail, totals), SP._solve(kinds, list(avail), list(totals))
        assert (got is None) == (want is None), (kinds, avail, totals)
        if got:
            found += 1
            used = collections.Counter(i for s in got for i, _v in s)
            assert all(used[i] <= avail[i] for i in used)
            assert [sum(v for _i, v in s) for s in got] == list(totals)
            assert all(v in values[i] for s in got for i, v in s)
    assert found > 100


def test_the_page_makes_the_same_change(tmp_path):
    if not shutil.which("node"):
        pytest.skip("node is not here")
    src = (Path(__file__).resolve().parents[2] / "frontend/castle/static/js/tm-map.js").read_text(encoding="utf-8")
    fn = re.search(r"^export function makeChange\(.*?^}\n", src, re.S | re.M).group(0)
    cases = [[v, a, t] for _k, v, a, t in _cases(300, 11)]
    (tmp_path / "t.mjs").write_text(fn + f"\nconsole.log(JSON.stringify({json.dumps(cases)}.map(c => makeChange(...c))));\n")
    out = json.loads(subprocess.run(["node", str(tmp_path / "t.mjs")], capture_output=True, check=True, timeout=60).stdout)
    for (values, avail, totals), got in zip(cases, out):
        assert (got is None) == (SP.make_change(values, avail, totals) is None)
        if got:
            used = collections.Counter(i for s in got for i, _v in s)
            assert all(used[i] <= avail[i] for i in used) and [sum(v for _i, v in s) for s in got] == list(totals)


def test_a_loss_takes_no_more_units_when_there_is_change():
    # PAGEA-A1, 5.3: 6+2+1 at Granada for 4+4+1, and 1 of the 2 at Baza can be shown
    ms = inf("granada", "nasrid", 2, 6, 1) + inf("almeria", "nasrid", 4) + inf("ronda", "nasrid", 4) + inf("baza", "nasrid", 2) \
        + inf("albox", "nasrid", 1, 1, 1) + inf("malaga", "nasrid", 1, 2, face="M") + inf("loja", "nasrid", 2, face="M") \
        + inf("ronda", "nasrid", 1, face="M")
    left, short = E.remove_units({"tm_markers": ms}, "baza", [{"cls": "nasrid|inf|R", "n": 1}])
    out = left["tm_markers"]
    assert not short and not SP.overdrawn(out)
    assert stacks(out) == {**stacks(ms), **{("baza", "nasrid|inf|R"): 1}}


def test_a_recruit_is_refused_only_when_no_choice_of_counters_shows_it():
    # ORAACT-3, 17.1: Ávila's five regulars in 1s; 4+1 frees three of them for a militia
    ms = inf("avila", "castile", 1, 1, 1, 1, 1) + [m for s in ("toro", "zamora", "burgos") for m in inf(s, "castile", 1, 1, 1)] \
        + inf("seville", "castile", 6, 6, 2) + inf("cordoba", "castile", 4, 4, 2)
    assert sum(m["ctype"] == "castile.inf.1" for m in ms) == CAT["castile.inf.1"]["count"]
    nxt, cls, have = ACT._build_plan(ms, "castile", "mil", "calatrava")
    assert have == 0 and nxt is not None and not SP.overdrawn(nxt)
    assert stacks(nxt) == {**stacks(ms), **{("calatrava", cls): 1}}
    # and when there is none, it is refused: every stack is odd, and there are as many as 1s
    odd = [m for i in range(14) for m in inf(f"s{i}", "castile", 1)]
    assert ACT._build_plan(odd, "castile", "mil", "calatrava")[0] is None


def test_a_stack_splits_by_making_change_elsewhere():
    # ORAACT-3 (c), 5.3: 3 of the 6 regulars of Paris, by change with the militia and the other stacks
    ms = inf("paris", "france", 2, 4) + inf("bourges", "france", 1) + inf("lyon", "france", 2, 2) + inf("dijon", "france", 1, 6, 1) \
        + inf("rouen", "france", 2, 1) + inf("nantes", "france", 1, 4) + inf("bordeaux", "france", 1, 1) \
        + inf("lyon", "france", 2, 6, face="M") + inf("bordeaux", "france", 2, face="M")
    for s, v in (("metz", 1), ("bourges", 1), ("bourges", 1), ("rouen", 1), ("dijon", 1)):
        ms += inf(s, "france", v, face="M")
    out, err = MV._shift(ms, "paris", "france|inf|R", 3, "nancy")
    assert err is None and not SP.overdrawn(out)
    assert stacks(out) == {**stacks(ms), **{("paris", "france|inf|R"): 3, ("nancy", "france|inf|R"): 3}}


def test_the_losses_of_two_faces_are_made_in_one_step():
    # 5.3: the 1 the militia leaves shows the regular that stays, whichever is taken off first
    ms = inf("cordoba", "nasrid", 2) + inf("cordoba", "nasrid", 1, face="M") + [m for i in range(5) for m in inf(f"s{i}", "nasrid", 1)]
    left, short = E.remove_units({"tm_markers": ms}, "cordoba", [{"cls": "nasrid|inf|R", "n": 1}, {"cls": "nasrid|inf|M", "n": 1}])
    out = left["tm_markers"]
    assert not short and total(out, "cordoba", "nasrid|inf|R") == 1 and total(out, "cordoba", "nasrid|inf|M") == 0


def _deploy(ms, picks):
    gv = {"tm_board": True, "tm_markers": ms + [{"kind": "unit", "space": "tribal_insurrection", "ctype": "tribal.reg.2-1", "v": 2}]}

    class Port(Fake):
        def __init__(self):
            super().__init__(gv)
    port = Port()
    p = {"data": {"box": "tribal_insurrection"}, "form": {"fields": []}, "asks": "portugal"}
    form = EV.fw_deploy_form(port.gv(), "tribal_insurrection")
    p["form"] = form
    EV._fw_deploy_finish(port, "portugal", p, {f["key"]: picks if f["key"] == "units" else [] for f in form["fields"]})
    return port


def test_a_foreign_wars_deployment_is_one_step_and_says_what_it_cannot_show():
    # FIXEV-3, 20.9: "Units may be chosen from multiple stacks in different spaces"
    cls = "portugal|inf|R"
    ms = inf("lisbon", "portugal", 2) + inf("evora", "portugal", 2) + [m for i in range(10) for m in inf(f"s{i}", "portugal", 1)] \
        + inf("beja", "portugal", 2, 2) + inf("oporto", "portugal", 4)
    # one from each 2: neither can be split alone (no 1 left), and no change shows two more 1s
    with pytest.raises(EV.Refused, match="Amounts that can move"):
        _deploy(ms, [f"lisbon|{cls}|1", f"oporto|{cls}|1", f"oporto|{cls}|2", f"oporto|{cls}|3", f"oporto|{cls}|4"])
    # an odd one from two stacks, the 1s of the map all in use but by stacks of 1 + 1 a 2 may show
    ms = inf("lisbon", "portugal", 4) + inf("evora", "portugal", 4) + [m for i in range(5) for m in inf(f"s{i}", "portugal", 1, 1, face="M")]
    port = _deploy(ms, [f"lisbon|{cls}|{k}" for k in (1, 2, 3)] + [f"evora|{cls}|{k}" for k in (1, 2, 3)])
    out = port._gv["tm_markers"]
    assert total(out, "tribal_insurrection", cls) == 6 and total(out, "lisbon", cls) == total(out, "evora", cls) == 1
    assert not SP.overdrawn(out)


def test_the_way_home_makes_change_with_the_counters_that_come_back():
    # ORAWIN-5, 18.5 and 5.3: six 1s come home too, so of the eleven that arrive none is lost for want of a 1
    one = ("baza", "guadix", "loja", "sohail", "zahara", "setenil")
    gv = _board()
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") == "control" and m.get("space") in one + ("granada",))] \
        + [{"kind": "control", "space": s, "power": "nasrid"} for s in one + ("granada",)] \
        + [m for s in one for m in inf(s, "nasrid", 1)] + inf("avila", "nasrid", 2) + inf("granada", "nasrid", 4)
    c = "nasrid|inf|R"
    port = OFake(gv)
    rep = WH.apply(port, "muslim", {"units": {f"{s}|nasrid": {c: {"granada": 2 if s == "avila" else 1}} for s in one + ("avila",)}})
    assert [(a["n"], a["lost"]) for a in rep["attrition"]] == [(2, 1)]
    assert total(port._gv["tm_markers"], "granada", c) == 11 and "short" not in rep


# ── who fights, who is under siege, who may come in ──────────────────────────

def _own(gv, **who):
    """These spaces under these powers' control: power=[spaces]."""
    for power, spaces in who.items():
        for s in spaces:
            de._tm_set_control(gv["tm_markers"], D, s, power)
    return gv


def _put(gv, *ms):
    gv["tm_markers"] += list(ms)
    return gv


def lead(space, lid):
    return {"kind": "leader", "space": space, "id": lid}


def test_who_went_into_a_fortress_empty_when_the_siege_began_is_under_siege():
    # FIXLAND-3, 15: "The land units under siege may not move, attack, intercept, or avoid battle"
    frm, to, side, other = _find("fortified")
    gv = _own(_board(portugal=[(to, 5, None), (frm, 1, None)], castile=[(to, 4, None)]), portugal=[frm])
    gv = SG.record(gv, to, "portugal", ["portugal"], None, [], 1, 0)            # nobody inside then
    assert E._besieged(gv, to, "castile") and not E._besieged(gv, to, "portugal")
    port = Fake(gv)
    st = _walk(port, E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t"), {}, stop=("avoid", "withdraw_ask"))
    assert st["step"] == "done" and SG.siege_of(port._gv, to, "portugal")       # nobody asked, no battle: the siege goes on
    # nor may they intercept the besiegers who leave
    assert not [c for c in E.intercept_candidates(gv, 1, to, side, ["portugal"], "portugal") if c["space"] == to]


def test_mercenary_militias_of_another_power_of_the_player_fight_too():
    # FIXLAND-5, 14 step 3: "1 die for each defending infantry or cavalry unit in the space"
    frm, to, side, other = _find("simple")
    gv = _put(_own(_board(portugal=[(frm, 4, None)]), portugal=[frm]), *inf(to, "aragon", 2))
    port = Fake(gv, dice=[1] * 60, hands={"spain": ["TM-061"]})
    st = _walk(port, E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t"), {}, stop=("battle", "b_resp"))
    st = E.answer(port, "spain", "card", {"nid": "TM-061", "option": "add", "add": [{"space": to, "power": "castile", "n": 4}]})
    assert set(st["battle"]["def"]["powers"]) == {"aragon", "castile"} and st["battle"]["def"]["players"] == ["spain"]
    _walk(port, st, {}, stop=("battle",))
    assert len(port.logged("tm_battle_roll")[0]["defender"]["dice"]) == 2 + 4 + 1


def test_mercenary_militias_go_over_to_an_ottoman_stack_as_north_africans():
    # FIXLAND-12, TM-061: "add the same number of militia from your power's counter mix"; 20.2: there are no Ottoman militia
    frm, to, side, other = _find("simple")
    gv = _put(_own(_board(), portugal=[to], north_africa=[frm]), *inf(to, "portugal", 1, 1, face="M"),
              {"kind": "unit", "space": frm, "ctype": "ottoman.reg.1", "v": 1}, {"kind": "unit", "space": frm, "ctype": "ottoman.reg.1", "v": 1})
    port = Fake(gv, dice=[1] * 60, hands={"muslim": ["TM-061"]})
    st = _walk(port, E.start(port, frm, to, E.picks_of(gv, frm, ["ottoman"]), by="t"), {}, stop=("battle", "b_resp"))
    one = lambda q: {"nid": "TM-061", "option": "switch", "remove": [{"space": to, "cls": "portugal|inf|M", "n": 1}],
                     "add": [{"space": to, "power": q, "n": 1}]}
    with pytest.raises(E.Refused):
        E.answer(port, "muslim", "card", one("nasrid"))
    st = E.answer(port, "muslim", "card", one("north_africa"))
    assert st["battle"]["att"]["powers"] == ["ottoman", "north_africa"] == st["powers"]
    _walk(port, st, {}, stop=("battle",))
    assert len(port.logged("tm_battle_roll")[0]["attacker"]["dice"]) == 3


def _rel(gv, **pairs):
    for rel, two in pairs.items():
        for a, b in two:
            DIP._set_relation(gv, a, b, rel)
    return gv


def _why(gv, frm, to, powers, turn=1):
    return "; ".join(MC.check(gv, turn, frm, to, E.picks_of(gv, frm, powers))["hard"])


def test_an_empty_fortress_one_enemy_besieges_from_another_is_closed():
    # ORAMOVE-6, 13.1 and 15.1: "Fortified spaces that are empty also have to be put under siege"
    gv = _own(_board(castile=[("gibraltar", 2, None)], north_africa=[("ceuta", 3, None)]), portugal=["ceuta"], castile=["gibraltar"])
    gv = SG.record(gv, "ceuta", "muslim", ["north_africa"], None, [], 1, 0)
    _rel(gv, war=[("spain", "portugal"), ("spain", "north_africa"), ("portugal", "north_africa")])
    assert "one enemy besieges another (13.1)" in _why(gv, "gibraltar", "ceuta", ["castile"])
    gv["tm_sieges"] = {}                                          # no siege: the enemies hold it together
    assert "besieges" not in _why(gv, "gibraltar", "ceuta", ["castile"])


def test_a_neutral_leader_alone_does_not_bar_the_way():
    # ORAMOVE-9, 13.1: "a space containing land units from another power"
    gv = _put(_board(castile=[("gerona", 3, None)]), lead("puigcerda", "louis_xi"))
    _own(gv, catalonia=["puigcerda"], aragon=["gerona"])
    DIP._set_relation(gv, "spain", "france", None)
    assert not E.at_war(gv, "castile", "france") and not E.friendly(gv, "castile", "france")
    assert not _why(gv, "gerona", "puigcerda", ["castile"])
    _put(gv, *inf("puigcerda", "france", 1))
    assert "neither at war nor allied" in _why(gv, "gerona", "puigcerda", ["castile"])


# ── the losses and the retreat of a battle ───────────────────────────────────

def _battle(frm, to, att, units, dice, answers=None, hands=None, stop=("battle",), rel=None, **own):
    """A move of att's units from frm into a battle in to, walked: (port, state)."""
    gv = _put(_own(_board(), **own), *units)
    _rel(gv, **(rel or {}))
    port = Fake(gv, dice=dice, hands=hands or {})
    return port, _walk(port, E.start(port, frm, to, E.picks_of(gv, frm, att), by="t"), answers or {}, stop=stop)


FRANCE_ALONE = {"war": [("spain", "france"), ("portugal", "france")], "allied": [("spain", "portugal")]}


def test_the_losses_are_split_between_the_powers_not_the_players():
    # ORAWAR-5, 14 step 8: "if there were units of more than one power on either side, the number of casualties
    # must be split between them as evenly as possible"
    units = inf("jaca", "castile", 2, 1) + inf("jaca", "aragon", 2, 1) + inf("jaca", "portugal", 2, 1) + inf("saint_jean_pied_de_port", "france", 6)
    frm = "saint_jean_pied_de_port"
    port, st = _battle(frm, "jaca", ["france"], units, [6] * 6 + [1] * 10, rel=FRANCE_ALONE, aragon=["jaca"], france=[frm])
    left = port.logged("tm_engage_losses")
    assert " / ".join(sorted(x["lost"] for x in left)) in ("1R Aragon + 1R Castile / 1R Portugal", "2R Aragon + 2R Castile / 2R Portugal")
    assert B._spread_losses({"spain": ({"castile": 3, "aragon": 1}, 0), "portugal": ({"portugal": 3}, 0)}, 6,
                            lambda *_a: [1]) == {"castile": 3, "aragon": 1, "portugal": 2}
    # an odd loss never falls twice on the same power
    assert max(B._spread_losses({q: ({q: 3}, 0) for q in "abc"}, 5, lambda *_a: [1]).values()) == 2


def test_half_of_the_losses_are_regulars_of_the_side_not_of_each_player():
    # ORAWAR-6, 14 step 8: "at least half (rounded down) must be taken from regulars or cavalry units if possible"
    frm = "saint_jean_pied_de_port"
    two = lambda q: inf("jaca", q, 2) + inf("jaca", q, 2, face="M")
    port, st = _battle(frm, "jaca", ["france"], two("castile") + two("portugal") + inf(frm, "france", 6), [6, 6, 1, 1, 1, 1] + [1] * 10,
                       rel=FRANCE_ALONE, stop=("battle", "b_losses"), aragon=["jaca"], france=[frm])
    one, two_ = st["waiting"][0], [lo["player"] for lo in st["loss_queue"]][1]
    q = {"spain": "castile", "portugal": "portugal"}
    st = E.answer(port, one, "losses", {"picks": [{"cls": f"{q[one]}|inf|M", "n": 1}]})
    # the other one has the regular to give: there is nothing to ask
    assert port.logged("tm_engage_losses")[1]["lost"] == f"1R {'Portugal' if two_ == 'portugal' else 'Castile'}"
    # and the other way round: with the regulars already given, the second may give militia only
    port, st = _battle(frm, "jaca", ["france"], [m for x in ("castile", "portugal") for m in inf("jaca", x, 2, 1) + inf("jaca", x, 2, 1, face="M")]
                       + inf(frm, "france", 6), [6] * 6 + [1] * 14,
                       rel=FRANCE_ALONE, stop=("battle", "b_losses"), aragon=["jaca"], france=[frm])
    one, two_ = st["waiting"][0], [lo["player"] for lo in st["loss_queue"]][1]
    st = E.answer(port, one, "losses", {"picks": [{"cls": f"{q[one]}|inf|R", "n": 3}]})
    assert st["waiting"] == [two_] and not any("must be" in x for x in st["pending"]["rules"])
    E.answer(port, two_, "losses", {"picks": [{"cls": f"{q[two_]}|inf|M", "n": 3}]})
    assert port.logged("tm_engage_losses")[1]["lost"].startswith("3M")


def test_a_surprise_without_a_hit_costs_no_cavalry():
    # NOV-A1, 14 step 8 and TM-046; NOV-1: and the odds count it
    frm = "saint_jean_pied_de_port"
    cav = [{"kind": "unit", "space": frm, "ctype": "france.cav.1", "v": 1} for _ in range(3)]
    port, st = _battle(frm, "jaca", ["france"], inf(frm, "france", 2, 1) + cav + inf("jaca", "aragon", 1), [1, 1] + [1] * 8,
                       answers={"charge": ("charge", {}), "combat": lambda s: ("card", {"nid": "TM-046"}) if s["waiting"] == ["spain"]
                                and not s["battle"]["cards"]["def"] else ("done", {})},
                       hands={"spain": ["TM-046"]}, aragon=["jaca"], france=[frm], rel={"war": [("spain", "france")]},
                       stop=("battle", "b_after"))
    assert port.logged("tm_battle_surprise")[0]["hits"] == 0 and not port.logged("tm_engage_losses")
    assert B.loss_problem([("c", 3, "cav")], 0, True, {}) is None
    f = {"reg": 3, "mil": 0, "cav": 3, "art": 0}
    assert [dict(x) for x in ODDS._after_losses(f, 0, True, True)] == [dict(f, total=6)]


def test_a_retreat_is_judged_by_the_powers_still_there():
    # ORAWAR-3, 14.1: "a space controlled by another power unless that power is an ally of the retreating power"
    gv = _put(_board(), *inf("loja", "nasrid", 2, 1))
    near = E.neighbours("loja")
    _own(gv, castile=near)
    _rel(gv, allied=[("spain", "north_africa")], war=[("spain", "nasrid")])
    assert B.retreat_spaces(gv, 4, "loja", ["nasrid", "north_africa"], False, "x") == []          # the North African fell
    assert SG.retreat_spaces(gv, 4, "loja", ["nasrid", "north_africa"]) == []
    gv = _put(gv, *inf("loja", "north_africa", 1))
    # with him it is his ally's space and still an enemy's for the Nasrids: open to him alone (the author, 27 Dec 2026)
    pair = ["nasrid", "north_africa"]
    to = B.retreat_spaces(gv, 4, "loja", pair, False, "x")
    assert to and B.retreat_closed(gv, 4, "loja", pair, False, "x", to[0]) == ["nasrid"]


# ── the assault ──────────────────────────────────────────────────────────────

def _assault(power, side, dice, hands, inside="castile", turn=2, extra=()):
    """power's four regulars assault the Castilian (or Nasrid) fortress of `inside`: (port, state)."""
    to = _find("fortified")[1] if inside == "castile" else "malaga"
    gv = SG.record(_put(_board(), *inf(to, power, 4), *inf(to, inside, 1, 1), *extra), to, side, [power],
                   E.player_of(inside), [inside], 1, 0)
    port = Fake(gv, dice=dice, hands=hands)
    port.turn, port.impulses = (lambda: turn), (lambda p: 1)
    return port, _walk(port, A.start(port, to, E.picks_of(gv, to, [power]), side), {}, stop=("battle", "a_after"))


def test_both_response_cards_after_the_roll_of_an_assault():
    # RUL78-A1, 15.1 step 7: "Master of Siege Artillery and/or Leadership may be used at this time"
    port, st = _assault("portugal", "portugal", [6, 1, 1, 1, 1, 5, 6, 1, 1], {"portugal": ["TM-051", "TM-052"]})
    for p in list(st["waiting"]):
        if p != "portugal":
            st = E.answer(port, p, "pass", {})
    assert st["step"] == "a_after" and st["waiting"] == ["portugal"]
    st = E.answer(port, "portugal", "card", {"nid": "TM-051", "option": "reroll"})
    assert st["step"] == "a_after" and st["waiting"] == ["portugal"]          # the second card may still come
    st = E.answer(port, "portugal", "card", {"nid": "TM-052"})
    assert st["step"] != "a_after" and st["battle"]["roll"]["att"]["hits"] == 1 + 1 + 1
    # one who does not want the window without a card that fits it is not kept waiting
    port, st = _assault("portugal", "portugal", [6, 1, 1, 1, 1, 1], {"portugal": ["TM-051"]})
    port._gv["tm_window_cfg"]["portugal"]["after_assault"] = "held"
    for p in list(st["waiting"]):
        if p != "portugal":
            st = E.answer(port, p, "pass", {})
    assert E.answer(port, "portugal", "card", {"nid": "TM-051", "option": "reroll"})["step"] != "a_after"


@pytest.mark.parametrize("who", ["def", "att", None])
def test_the_alhambra_after_the_defenders_surprise_attack(who):
    # FIXLAND-9, TM-001: "Play after seeing both sides roll"; the attacker's hits are not taken yet when he rolled second
    hands = {"muslim": ["TM-001"] + (["TM-046"] if who == "def" else []), "spain": ["TM-046"] if who == "att" else []}
    port, st = _assault("castile", "spain", [1] * 20, hands, inside="nasrid")
    port = Fake(port._gv, dice=[1] * 20, hands=hands)
    port.turn, port.impulses = (lambda: 2), (lambda p: 1)
    port._gv.pop("tm_engagement")
    side = {"spain": "att", "muslim": "def"}
    st = _walk(port, A.start(port, "malaga", E.picks_of(port._gv, "malaga", ["castile"]), "spain"),
               {"combat": lambda s: ("card", {"nid": "TM-046"}) if side[s["waiting"][0]] == who and not s["battle"]["cards"][who] else ("done", {})},
               stop=("battle", "a_after"))
    if who:                                                       # Leadership of the one who rolled first
        assert st["pending"]["cards"] == ["TM-051"]
        for p in list(st["waiting"]):
            st = E.answer(port, p, "pass", {})
    assert st["step"] == "a_after" and ("TM-001" in st["pending"]["cards"]) == (who != "att")


def test_one_assault_on_the_space_in_an_impulse_whichever_ally_makes_it():
    # FIXLAND-10, 15.1: "A space may only be subjected to one assault in a single impulse"
    to = _find("fortified")[1]
    gv = _put(_board(), *inf(to, "portugal", 4), *inf(to, "france", 4), *inf(to, "castile", 1, 1))
    gv["tm_impulse"] = {"turn": 2, "log": [{"n": 1, "player": "portugal", "kind": "card", "cp": 5, "spent": 0}]}
    for q in ("portugal", "france"):
        gv = SG.record(gv, to, q, [q], "spain", ["castile"], 1, 0)
    assert len(SG.parties(SG.sieges(gv)[to])) == 2
    port = Fake(gv, dice=[1] * 20)
    port.turn, port.impulses = (lambda: 2), (lambda p: 1)
    st = _walk(port, A.start(port, to, E.picks_of(gv, to, ["portugal"]), "portugal"), {}, stop=("battle",))
    assert st["step"] == "done"
    r = {x["code"]: x["ok"] for x in A.requirements(port._gv, 2, to, "france", ["france"], E.picks_of(gv, to, ["france"]), 1)}
    assert r["siege"] and not r["once"]


# ── interception, avoiding the battle, going on after a withdrawal ───────────

def test_a_stack_of_two_powers_avoids_the_battle_only_where_all_of_it_may_go():
    # FIXLAND-4, 13.3 and 20.1: "Aragon or the North African Alliance are not able to enter Gibraltar, though Ferdinand may"
    gv = _put(_own(_board(), castile=["jerez", "gibraltar"], portugal=["seville"]), *inf("jerez", "castile", 1), *inf("jerez", "aragon", 2),
              lead("jerez", "ferdinand"), *inf("seville", "portugal", 4))
    port = Fake(gv, dice=[6, 6] + [1] * 40)
    st = _walk(port, E.start(port, "seville", "jerez", E.picks_of(gv, "seville", ["portugal"]), by="t"), {}, stop=("avoid",))
    assert "gibraltar" in st["pending"]["destinations"] and st["pending"]["shut"] == {"gibraltar": ["aragon"]}
    with pytest.raises(E.Refused, match="Gibraltar is closed to the units of Aragon"):
        E.answer(port, "spain", "avoid", {"to": "gibraltar"})
    st = E.answer(port, "spain", "avoid", {"to": "gibraltar", "picks": [{"cls": "castile|inf|R", "n": 1},
                                                                        {"item": {"kind": "leader", "id": "ferdinand"}}]})
    assert total(port._gv["tm_markers"], "gibraltar", "castile|inf|R") == 1 and total(port._gv["tm_markers"], "jerez", "aragon|inf|R") == 2


def test_a_leader_alone_is_captured_by_an_interception():
    # FIXLAND-7, 13.1: "alone in an unfortified space when enemy land units enter due to enemy ... interception"
    gv = _put(_own(_board(), nasrid=["granada", "guadix"], castile=["baza"]), lead("guadix", "el_zagal"), *inf("granada", "nasrid", 2, 1),
              *inf("baza", "castile", 2, 1))
    _rel(gv, war=[("spain", "nasrid")])
    port = Fake(gv, dice=[6, 6] + [1] * 30)
    st = _walk(port, E.start(port, "granada", "guadix", E.picks_of(gv, "granada", ["nasrid"]), by="t"), {"intercept": ("intercept", {})})
    assert in_battle(st)
    assert next(m for m in port._gv["tm_markers"] if m.get("id") == "el_zagal")["space"] == "dungeon.spain"
    assert port.logged("tm_battle_capture")[0]["captor"] == "spain"


def test_going_on_after_a_withdrawal_takes_cp_left():
    # FIXLAND-13, 13.4: "If there are CP remaining to be played in this impulse"
    frm, to, side, other = _find("fortified")
    gv = _own(_board(portugal=[(frm, 1, None)], castile=[(to, 2, None)]), portugal=[frm])
    gv["tm_impulse"] = {"turn": 1, "log": [{"n": 1, "player": "portugal", "kind": "ops", "cp": 1, "extensions": [{"card": "x", "cp": 2}],
                                            "spent": [{"action": "move_clear", "cp": 1}]}]}   # the card's CP are gone
    port = Fake(gv, dice=[1] * 10)
    port.impulses = lambda p: 1
    st = _walk(port, E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t"), {"withdraw": ("withdraw", {})}, stop=("after_withdraw",))
    onward = st["pending"]["onward"]
    assert onward and min(x["cost"] for x in onward) == 2        # 1, and 1 more with a resource's CP (11.0)
    if not shutil.which("node"):
        pytest.skip("node is not here")
    src = (Path(__file__).resolve().parents[2] / "frontend/castle/static/js/tm-map.js").read_text(encoding="utf-8")
    fn = re.search(r"^export (function onwardWith\(.*?})\n", src, re.M).group(1)
    js = f"{fn}\nconst l = {json.dumps(onward)};console.log(JSON.stringify([onwardWith(l, 0), onwardWith(l, null)]));"
    out = json.loads(subprocess.run(["node", "-e", js], capture_output=True, check=True, timeout=60).stdout)
    assert out == [[], onward]


# ── the way home in Winter (18.5, 18.7) ──────────────────────────────────────

def test_a_unit_of_the_canaries_may_go_to_the_nearest_fortress_of_its_power():
    # ORAMOVE-10, 18.5: they "may remain there if desired"; "Return to the nearest fortified space controlled by the power"
    gv = _put(_own(_board(), castile=["fuerteventura", "lanzarote"]), *inf("fuerteventura", "castile", 1),
              {"kind": "status", "space": "lanzarote", "type": "fortress"})
    c = "castile|inf|R"
    s = next(x for x in WH.options(gv, 1, "spain")["stacks"] if x["space"] == "fuerteventura")
    assert s["nearest"] == ["lanzarote"] and s["default"] == {c: {"stay": 1}}
    port = OFake(gv)
    WH.apply(port, "spain", {"units": {"fuerteventura|castile": {c: {"lanzarote": 1}}}})
    assert total(port._gv["tm_markers"], "lanzarote", c) == 1
    # in a fortress of its own the units over the limit go to a home key only, as before
    gv = _put(_own(_board(), castile=["lanzarote"]), *inf("lanzarote", "castile", 1), {"kind": "status", "space": "lanzarote", "type": "fortress"})
    assert next(x for x in WH.options(gv, 1, "spain")["stacks"] if x["space"] == "lanzarote")["nearest"] == []


def test_a_minors_squadron_in_its_allys_port_may_go_to_its_own():
    # ORAMOVE-11, 18.7: "have the option to go to the nearest home port of that minor power instead"
    gv = _own(_board(), france=["marseille"], genoa=["genoa"])
    gv["tm_minors"] = {"genoa": {"control": "france"}}
    _put(gv, *[{"kind": "unit", "space": "marseille", "ctype": "genoa.ns", "v": 1, "face": "S"} for _ in range(2)])
    f = next(x for x in WF.options(gv, 1, "france")["staying"] if x["power"] == "genoa")
    assert f["may_go"] == ["bastia", "genoa"]
    at = lambda port: sorted(m["space"] for m in port._gv["tm_markers"] if m.get("ctype") == "genoa.ns")
    port = OFake(gv)
    WF.apply(port, "france", {})
    assert at(port) == ["marseille", "marseille"]
    rep = WF.apply(port, "france", {"fleets": {f["ref"]: {"marseille": 1, "genoa": 1}}})
    assert at(port) == ["genoa", "marseille"] and rep["fleets"][0]["to"] == {"Genoa": 1, "Marseille": 1}
    with pytest.raises(WF.Refused):
        WF.apply(OFake(gv), "france", {"fleets": {f["ref"]: {"bordeaux": 2}}})


# ── the odds told before a fight ─────────────────────────────────────────────

FULL = {"castile": (14, 6), "nasrid": (6, 4)}        # how many 1s and 2s of each power there are


def _no_change(gv, power, keep=(), ones=None):
    """Every 1 and 2 of the power alone in a space of its own: no change can be made anywhere (5.3)."""
    spaces = [s for s in sorted(D["spaces"]) if s not in keep]
    n1, n2 = FULL[power]
    n1 = n1 if ones is None else ones
    return _put(gv, *[m for s in spaces[:n1] for m in inf(s, power, 1)], *[m for s in spaces[n1:n1 + n2] for m in inf(s, power, 2)])


def test_a_garrison_nobody_plays_shuts_itself_in_and_no_battle_is_announced():
    # NOV-4, 21.1: "If there are four or fewer land units in a space, they will always withdraw into the fortifications"
    def told(att, there):
        gv = _put(_board(), *inf("paris", "france", *att), *ind("metz", *there))
        pk = E.picks_of(gv, "paris", ["france"])
        f = MC.fight(gv, 1, "paris", "metz", pk)
        port = Fake(gv, dice=[1] * 40)
        st = _walk(port, E.start(port, "paris", "metz", pk, by="t"), {}, stop=("after_withdraw", "battle"))
        return f, port, st
    f, port, st = told([6], [2, 2])
    assert (f["kind"], f["withdraws"]) == ("siege", 4) and st["step"] == "done" and "metz" in port._gv["tm_sieges"]
    f, port, st = told([4], [2, 2])
    assert (f["kind"], f["withdraws"]) == ("inside", 4) and st["step"] == "after_withdraw"
    f, port, st = told([6], [5])                                     # five of them: they fight
    assert f["kind"] == "battle" and port.logged("tm_battle_start")
    frm, to, _side, _o = _find("fortified")                             # and a player's garrison may choose
    gv = _own(_board(portugal=[(frm, 4, None)], castile=[(to, 2, None)]), portugal=[frm])
    assert MC.fight(gv, 1, frm, to, E.picks_of(gv, frm, ["portugal"]))["kind"] == "battle"


def test_the_plague_on_the_way_out_is_in_the_odds():
    # NOV-2, 13.1: "if they roll a 1, 2 or 3 they are eliminated"
    gv = _put(_own(_board(), france=["zaragoza"]), *inf("zaragoza", "france", 6), lead("zaragoza", "la_tremoille"), *inf("jaca", "aragon", 2, 1))
    _rel(gv, war=[("france", "aragon")])
    pk = E.picks_of(gv, "zaragoza", ["france"])
    ill = _put(copy.deepcopy(gv), {"kind": "status", "space": "zaragoza", "type": "plague"})
    whole, out = ODDS.move(gv, 1, "zaragoza", "jaca", pk)[0], ODDS.move(ill, 1, "zaragoza", "jaca", pk)[0]
    won = 0.0
    for n in range(1, 7):
        for led, p in ((True, 2 / 3), (False, 1 / 3)):
            part = [{"cls": "france|inf|R", "n": n}] + ([p for p in pk if p.get("item")] if led else [])
            won += math.comb(6, n) / 64 * p * ODDS._arrived(gv, 1, "zaragoza", "jaca", part)[0]["raw"][0]
    assert out["win"] == ODDS.percent(won) and out["plague"] and "plague" not in whole and out["win"] < whole["win"] - 20
    assert out["att"]["units"] == 6 and out["att"]["loses"] >= 3 and "raw" not in out and all("raw" not in c for c in out["charge"])


def test_the_plague_takes_the_units_that_cost_the_mover_least():
    gv = _put(_own(_board(), france=["zaragoza"]), *inf("zaragoza", "france", 1), *inf("zaragoza", "france", 1, face="M"),
              {"kind": "unit", "space": "zaragoza", "ctype": "france.art.2-1", "v": 1}, *inf("jaca", "aragon", 1),
              {"kind": "status", "space": "zaragoza", "type": "plague"})
    _rel(gv, war=[("france", "aragon")])
    pk = E.picks_of(gv, "zaragoza", ["france"])
    assert any("|art|" in p["cls"] for p in pk)
    part = lambda *cs: ODDS._arrived(gv, 1, "zaragoza", "jaca", [p for p in pk if any(c in p["cls"] for c in cs)])[0]["raw"][0]
    r, m, a = "|inf|R", "|inf|M", "|art|"
    want = (part(r, m, a) + 3 * max(part(r, m), part(r, a), part(m, a)) + 3 * max(part(r), part(m), part(a))) / 8
    assert ODDS.move(gv, 1, "zaragoza", "jaca", pk)[0]["win"] == ODDS.percent(want)


def test_the_stacks_of_one_naval_move_are_counted_together():
    # NOV-3, 16.1 step 2: "all moves are considered simultaneous"
    ship = lambda s, p: {"kind": "unit", "space": s, "ctype": f"{p}.ns", "v": 1, "face": "S"}
    gv = _put(_own(_board(), castile=["malaga", "cartagena"]), *[ship("malaga", "spain") for _ in range(2)],
              *[ship("cartagena", "spain") for _ in range(2)], *[ship("alboran", "france") for _ in range(3)])
    pk = [{"cls": "spain|ns|S", "n": 2}]
    first = ODDS.move(gv, 1, "malaga", "alboran", pk, ends=True)[0]
    assert (first["att"]["dice"], first["def"]["dice"]) == (4, 6) and "joined" not in first
    port = Fake(gv)
    assert N.start(port, "malaga", "alboran", pk, by="t", gather=True)["step"] == "n_gather"
    assert ODDS.now(port._gv) == [first]
    both = ODDS.move(port._gv, 1, "cartagena", "alboran", pk)[0]
    assert (both["att"]["dice"], both["joined"], both["win"] > first["win"]) == (8, True, True)
    # the ones that leave the Plague may all die: the first two still fight
    ill = _put(copy.deepcopy(port._gv), {"kind": "status", "space": "cartagena", "type": "plague"})
    out = ODDS.move(ill, 1, "cartagena", "alboran", pk)[0]
    assert first["win"] < out["win"] < both["win"] and out["att"]["dice"] == 6
    # and every way it can end up, too, with those left of the ones that sailed
    whole = ODDS.move(ill, 1, "cartagena", "alboran", pk, ends=True)[0]
    assert sum(r["pct"] for r in whole["outcomes"]) == 100 and whole["units"] == {"att": 4, "def": 3}


def test_independents_in_the_open_hold_unless_all_are_eliminated():
    # NOV-5, 21.8: "if they are not eliminated in the field battle, the attacker must retreat"
    gv = _put(_own(_board(), france=["lucca"]), *inf("lucca", "france", 2, 1), *ind("modena", 2, 1))
    out = ODDS.move(gv, 1, "lucca", "modena", E.picks_of(gv, "lucca", ["france"]))[0]
    assert out["holds"] is True
    gv = _put(_own(_board(), france=["zaragoza"]), *inf("zaragoza", "france", 2), *inf("jaca", "aragon", 1))
    _rel(gv, war=[("france", "aragon")])
    assert "holds" not in ODDS.move(gv, 1, "zaragoza", "jaca", E.picks_of(gv, "zaragoza", ["france"]))[0]


def test_an_assault_counts_the_units_the_counters_cannot_show():
    # NOV-6, 5.3: "that power loses additional units": four regulars in one counter, and one hit takes them all
    gv = SG.record(_no_change(_put(_board(), *inf("malaga", "castile", 4)), "castile", keep=("malaga",)), "malaga", "spain", ["castile"],
                   "muslim", [], 1, 0)
    pk = [{"cls": "castile|inf|R", "n": 4}]
    assert sum(x["n"] for x in E.extra_losses(gv, "malaga", [{"cls": "castile|inf|R", "n": 1}])) == 3
    out = ODDS.assault_plan(gv, 2, "malaga", pk)[0]
    n, d = out["att"]["dice"], out["def"]["dice"]
    none = (2 / 3) ** d                                                 # no hit on the four, and one at least by them
    assert d > 0 and out["win"] == ODDS.percent((1 - (2 / 3) ** n) * none)
    assert out["att"]["loses"] == round(4 * (1 - none), 1)


def test_what_a_choice_of_losses_costs_is_said_before_it_is_made():
    # PAGEA-4, 5.3: three losses of regulars and militia, some of them dearer than others
    gv = _no_change(_put(_board(), *inf("cordoba", "castile", 4), *inf("cordoba", "castile", 1, face="M")), "castile", keep=("cordoba",), ones=13)
    avail = E.picks_of(gv, "cordoba", ["castile"])
    dear = E.dear_losses(gv, "cordoba", avail, 1)["dear"]
    assert dear == [{"lost": {"castile|inf|R": 1}, "extra": E.extra_losses(gv, "cordoba", [{"cls": "castile|inf|R", "n": 1}])}]
    st = {"id": 1, "to": "cordoba", "turn": 1, "loss_queue": [{"player": "spain", "side": "att", "space": "cordoba", "powers": ["castile"], "n": 1,
                                                               "first_cav": False, "half": False}]}
    assert B.ask_losses(Fake(gv), st)["pending"]["dear"] == dear
    plain = _put(_board(), *inf("cordoba", "castile", 1, 1), *inf("cordoba", "castile", 1, face="M"))
    assert E.dear_losses(plain, "cordoba", E.picks_of(plain, "cordoba", ["castile"]), 1) == {}


def test_a_relief_the_counters_cannot_set_apart_has_its_odds_all_the_same():
    # NOV-7: three of the regulars at Coimbra to Oporto, others besieged inside: no exception for the whole map
    gv = _own(_board(), castile=["coimbra", "oporto"])
    _put(gv, *inf("coimbra", "castile", 4, 1), *inf("oporto", "castile", 2), *inf("oporto", "portugal", 4))
    gv = SG.record(gv, "oporto", "portugal", ["portugal"], "spain", ["castile"], 1, 0)
    gv = _no_change(gv, "castile", keep=("coimbra", "oporto"))
    pk = [{"cls": "castile|inf|R", "n": 3}]
    out = ODDS.move(gv, 1, "coimbra", "oporto", pk)[0]
    assert out["att"]["units"] == 5 and out["inside"]["dice"] == 3 and "raw" not in out["inside"]

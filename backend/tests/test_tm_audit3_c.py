"""TM: the third audit's findings on battles, sieges, movement, the change of counters (5.3, 17.1)
and the odds. Each test names its finding and its rule."""
import collections
import copy
import json
import random
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from app.castle.games.tm import actions as ACT
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import moves as MV
from app.castle.games.tm import spring as SP
from app.castle.games.tm import winter_home as WH
from tests.test_rules_tm_engagement import D, Fake, _board
from tests.test_rules_tm_ocean_piracy import OFake

CAT = D["catalog"]


def inf(space, power, *values, face="R"):
    """The infantry counters of these values in a space."""
    return [{"kind": "unit", "space": space, "ctype": f"{power}.inf.{v}", "v": v, "face": face} for v in values]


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
    short = []
    out = E.remove_units({"tm_markers": ms}, "baza", [{"cls": "nasrid|inf|R", "n": 1}], short)["tm_markers"]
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
    short = []
    out = E.remove_units({"tm_markers": ms}, "cordoba", [{"cls": "nasrid|inf|R", "n": 1}, {"cls": "nasrid|inf|M", "n": 1}], short)["tm_markers"]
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

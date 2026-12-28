"""TM, the owner's rulings of 28 December 2026 (the fourth audit's questions):
docs/CASTLE_FASE2_DISENO.md, section 87."""
import copy

import pytest

from app.castle.games.tm import battle as B
from app.castle.games.tm import deals as TD
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import exploration as XP
from app.castle.games.tm import impulses as IMP
from app.castle.games.tm import ocean_piracy as O
from app.castle.games.tm import passage as PS
from app.castle.games.tm import piracy as PI
from tests import test_rules_tm_deals as deals
from tests import test_rules_tm_ocean_piracy as sea
from tests import test_rules_tm_piracy as pirates
from tests.test_rules_tm_events import FakeHands, _gv, _own
from tests.test_tm_audit2_g import _opts, _play
from tests.test_tm_audit3_c import _assault


# ── 9.1: the two powers of one player ────────────────────────────────────────

def test_a_space_goes_back_to_the_players_other_power():
    gv = deals._gv()
    _own(gv, "granada", "north_africa")
    TD.check(gv, 2, "muslim", "muslim", [{"kind": "space", "id": "granada", "from": "north_africa", "to": "nasrid"}])
    assert any(x["id"] == "granada" and x["to"] == "nasrid" for x in TD.options(gv, 2, "muslim", "muslim")["spaces"])
    with pytest.raises(TD.Refused, match="9.1 a to f"):                       # Fez is no home of the Nasrids: the conditions are the same
        TD.check(gv, 2, "muslim", "muslim", [{"kind": "space", "id": "fez", "from": "north_africa", "to": "nasrid"}])


def test_militia_between_the_powers_of_one_player_one_way_and_three_at_most():
    gv = deals._gv()
    gv["tm_markers"] += [{"kind": "unit", "space": "fez", "ctype": "north_africa.inf.1", "v": 1, "face": "M"} for _ in range(4)]
    o = TD.options(gv, 2, "muslim", "muslim")
    assert any(x["space"] == "fez" for x in o["militia"]["north_africa"]) and o["militia_to"]["north_africa"][0]["n"] == 3
    home = o["militia_homes"]["nasrid"][0]["space"]
    give = lambda n: {"kind": "militia", "from": "north_africa", "to": "nasrid", "take": {"fez": n}, "place": {home: n}}
    TD.check(gv, 2, "muslim", "muslim", [give(1)])
    with pytest.raises(TD.Refused, match="Three militia"):
        TD.check(gv, 2, "muslim", "muslim", [give(4)])
    book = {"militia": {"north_africa>nasrid": 1}}
    with pytest.raises(TD.Refused, match="one way only"):
        TD._militia(copy.deepcopy(gv), 2, "muslim", "muslim", {"kind": "militia", "from": "nasrid", "to": "north_africa",
                                                              "take": {home: 1}, "place": {"fez": 1}}, book)


def test_nothing_else_is_dealt_with_oneself():
    with pytest.raises(TD.Refused):
        TD.check(deals._gv(), 2, "muslim", "muslim", [{"kind": "cards", "from": "muslim", "to": "muslim", "n": 1}])


# ── 16.8: Seville ────────────────────────────────────────────────────────────

def test_seville_is_pirated_only_with_leave_from_jerez():
    gv = pirates._gv(pirates._ship("cadiz", "france"))
    _own(gv, "seville", "castile")
    ports = lambda g: PI.target_ports(g, 1, "cadiz", "spain", ["france"])
    for s in [x for x in ports(gv) if x != "seville"]:                           # Seville, its only port there
        _own(gv, s, "portugal")
    _own(gv, "jerez", "portugal")
    assert ports(gv) == ["seville"]
    seville = lambda g: next((r for r in PI.requirements(g, 1, "cadiz", "france", "spain", False) if r["code"] == "seville"), None)
    assert not seville(gv)["ok"] and seville(gv)["refuse"]
    r = PS.ask(gv, 1, "france", "jerez")
    assert r["holders"] == ["portugal"]
    PS.answer(gv, 1, r["id"], "portugal", True)
    assert seville(gv) is None


# ── 15.1 step 7: the Alhambra first, and asked again when the dice change ────

def _hands(**h):
    return {**{"muslim": ["TM-001"]}, **h}


def _after_the_roll(dice, hands):
    port, st = _assault("castile", "spain", dice, hands, inside="nasrid")
    if st["step"] == "battle":
        raise AssertionError(st)
    return port, st


@pytest.fixture
def walk_to_alhambra(monkeypatch):
    """The assault of _assault, stopped at the first window after its dice."""
    from tests import test_tm_audit3_c as c
    walk = c._walk
    monkeypatch.setattr(c, "_walk", lambda port, st, answers, stop=(): walk(port, st, answers, stop=tuple(stop) + ("a_alhambra",)))


def test_the_alhambra_is_asked_before_leadership(walk_to_alhambra):
    port, st = _after_the_roll([6, 6, 1] + [1] * 3 + [5] * 9, _hands(spain=["TM-051"]))
    assert st["step"] == "a_alhambra" and st["waiting"] == ["muslim"]
    with pytest.raises(E.Refused):
        E.answer(port, "spain", "card", {"nid": "TM-051", "option": "reroll"})
    st = E.answer(port, "muslim", "card", {"nid": "TM-001"})
    assert port.logged("tm_assault_alhambra") and st["step"] == "a_after" and "spain" in st["waiting"]


def test_the_alhambra_is_not_asked_when_the_assault_has_no_hits(walk_to_alhambra):
    _port, st = _after_the_roll([1] * 12, _hands(spain=["TM-052"]))
    assert st["step"] == "a_after"


def test_whoever_passed_is_asked_again_when_a_card_changes_the_dice(walk_to_alhambra):
    port, st = _after_the_roll([6, 1, 1] + [1] * 3 + [6] * 9, _hands(spain=["TM-052"], france=["TM-051"]))
    first = st["battle"]["roll"]["att"]["hits"]
    port.dice = [6] * 12
    st = E.answer(port, "muslim", "pass", {})
    for p in [x for x in st["waiting"] if x != "spain"]:
        st = E.answer(port, p, "pass", {})
    st = E.answer(port, "spain", "card", {"nid": "TM-052"})                        # three dice more, all of them hits
    assert st["step"] == "a_alhambra" and st["waiting"] == ["muslim"]
    st = E.answer(port, "muslim", "card", {"nid": "TM-001"})
    assert port.logged("tm_assault_alhambra")[0]["before"] == first + 3
    assert st["step"] != "a_after"                                                # nobody else holds a card for it: France is no side


def test_the_hits_of_a_leader_given_up_are_no_dice(walk_to_alhambra):
    port, st = _after_the_roll([6, 1, 1] + [1] * 3 + [1] * 9, _hands())
    st["battle"]["roll"]["att"].update(hits=5, sure=4)
    port.save_gv(dict(port.gv(), tm_engagement=st))
    E.answer(port, "muslim", "card", {"nid": "TM-001"})
    assert port.logged("tm_assault_alhambra")[0]["hits"] == 4


# ── TM-058: its 3 CP are extended with a resource alone ──────────────────────

def test_no_treaty_nor_war_on_the_papacy_with_strategic_foresight():
    st = {"turn": 4, "n": 1, "current": "portugal", "log": [{"n": 1, "player": "france", "kind": "anticipation", "cp": 3,
                                                             "spent": [{"action": "other", "cp": 3}]}]}
    assert "Strategic Foresight" in IMP.treaty_problem(st, 4) and not IMP.in_own_impulse(st, 4, "france")
    own = dict(st, log=[dict(st["log"][0], kind="ops")])
    assert IMP.treaty_problem(own, 4) is None and IMP.in_own_impulse(own, 4, "france")


# ── the VP and the rolls of the events ───────────────────────────────────────

def test_the_university_and_lorenzo_pay_every_time():
    port = FakeHands(_gv())
    n = []
    for _ in range(2):
        _play(port, "TM-088", "france")
        EV.answer(port, "france", {"mode": "vp"})
        n.append(sum(x["vp"] for x in port._gv["tm_vp"]["store"]["france"] if x["type"] == "vp_univ_f1"))
    for _ in range(2):
        _play(port, "TM-082", "france")
        EV.answer(port, "france", {"option": "medici"})
        n.append(sum(x["vp"] for x in port._gv["tm_vp"]["store"]["france"] if x["type"] == "vp_lorenzo"))
    assert n == [1, 2, 1, 2]


def test_spain_and_portugal_both_roll_in_the_mediterranean():
    gv = _gv()
    _own(gv, "genoa", "castile")
    port = FakeHands(gv, dice=[6, 6, 1, 1])
    _play(port, "TM-021", "spain")
    ev = port.logged("tm_event")[0]
    assert ev["trade"]["roller"] == "spain" and ev["trade2"]["roller"] == "portugal"


def test_a_ransomed_leader_goes_home_to_his_own_power():
    gv = _gv()
    for s in ("toro", "villena"):
        _own(gv, s, "beltranejos")
    _own(gv, "lisbon", "portugal")
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("id") != "joao_ii"] + [{"kind": "leader", "id": "joao_ii", "space": "dungeon.spain"}]
    port = FakeHands(gv)
    _play(port, "TM-087", "france")
    p = EV.answer(port, "france", {"leaders": ["joao_ii"]})
    assert "lisbon" in _opts(p, "l0") and not {"toro", "villena"} & set(_opts(p, "l0"))


# ── 16.7: Columbus's Nao that goes home ──────────────────────────────────────

def test_the_nao_of_an_explorer_says_it_leaves_the_game_before_it_goes_home():
    st = {"step": "x_home_open", "mover": "spain", "nao": "columbus", "waiting": [], "pending": None}
    assert O.advance(None, copy.deepcopy(st))["pending"] == {"ask": "x_home", "gone": "Columbus"}
    assert O.advance(None, dict(st, nao=sea.NAO))["pending"] == {"ask": "x_home"}
    assert "columbus" in XP.SPECIAL_NAOS


# ── TM-053: another stack, in the same space too ─────────────────────────────

def test_nobles_return_home_on_both_stacks_of_a_space():
    gv = _gv()
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("space") != "malaga" or m.get("kind") == "control"] \
        + [{"kind": "unit", "space": "malaga", "ctype": f"{q}.inf.1", "v": 1, "face": "M"} for q in ("castile", "nasrid") for _ in range(4)]
    port = FakeHands(gv)
    p = _play(port, "TM-053", "france")
    a, b = [v for v in _opts(p, "first") if v.startswith("malaga|")]
    EV.answer(port, "france", {"first": [a], "second": [b], "n2": ["2"]})
    left = {q: sum(m["v"] for m in port._gv["tm_markers"] if m.get("space") == "malaga" and str(m.get("ctype", "")).startswith(q + ".inf"))
            for q in ("castile", "nasrid")}
    assert left == {"castile": 2, "nasrid": 2}
    st = {"step": "b_resp", "to": "malaga", "battle": {"att": {"player": "spain", "powers": ["castile"]}, "def": {"players": ["muslim"], "powers": ["nasrid"]}}}
    two = [{"space": "malaga", "cls": f"{q}|inf|M", "n": 2} for q in ("castile", "nasrid")]
    assert len(B.check_resp(FakeHands(gv), st, "france", "TM-053", {"remove": two})["remove"]) == 2

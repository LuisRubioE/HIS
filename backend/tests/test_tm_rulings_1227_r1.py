"""TM: the owner's rulings of 27 Dec 2026 on war, relations, retreats and displacement. Each test
names its ruling, on the real map with only the pieces it needs."""
import copy
from types import SimpleNamespace as NS

import pytest

from app.castle import deck_engine as de
from app.castle.games.tm import actions as A
from app.castle.games.tm import assault as AS
from app.castle.games.tm import battle as B
from app.castle.games.tm import diplomacy as DIP
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import movecheck as C
from app.castle.games.tm import odds as ODDS
from app.castle.games.tm import sieges as SG
from tests.test_rules_tm_engagement import D, Fake, _walk, in_battle
from tests.test_rules_tm_events import FakeEv
from tests.test_tm_audit_move import _gv, _hard, _lead, _u


def _n(gv, sid, power):
    return E.n_units((E.land_at(gv, sid).get(power) or {"units": []})["units"])


def _at(gv, lid):
    return next(m["space"] for m in gv["tm_markers"] if m.get("kind") == "leader" and m.get("id") == lid)


def _muslims(sid, nasrid, na, war, leader="muley_hacen", **k):
    """Nasrid and North African units with a leader of both; war: which of the two is at war with Spain."""
    other = "north_africa" if war == "nasrid" else "nasrid"
    return _gv(_u(sid, "nasrid", nasrid), _u(sid, "north_africa", na), _lead(sid, leader) if leader else [], *k.pop("more", ()),
               war=[("spain", war)], peace=[("spain", other)], muley_hacen_zahara=True, **k)


# ── 1.2: a unit fights only its own power's wars ─────────────────────────────

def test_1_2_a_formation_with_units_at_peace_does_not_enter_an_enemy_space():
    gv = _muslims("loja", 2, 2, "nasrid")
    why = _hard(gv, "loja", "cordoba", ["nasrid", "north_africa"], 5)
    assert len(why) == 1 and "North Africa not at war with" in why[0]
    assert not _hard(gv, "loja", "cordoba", ["nasrid"], 5)
    # the map says it before the click, and what the Nasrids alone would start
    t = {x["to"]: x for x in C.targets(gv, 5, "loja", E.picks_of(gv, "loja", ["nasrid", "north_africa"]))}
    assert t["cordoba"]["why"] == why[0] and not t["alhama"]["why"]
    # a leader lends his command, not his war: Muley Hacén, a Nasrid at war, with North Africans at peace
    gv = _muslims("loja", 0, 2, "nasrid")
    assert any("neither at war" in x for x in _hard(gv, "loja", "cordoba", ["north_africa", "nasrid"], 5))
    # and at peace himself he leads those at war
    gv = _muslims("loja", 0, 2, "north_africa", more=[_u("cordoba", "castile", 1)])
    picks = E.picks_of(gv, "loja", ["north_africa", "nasrid"])
    assert not C.check(gv, 5, "loja", "cordoba", picks)["hard"]
    assert C.fight(gv, 5, "loja", "cordoba", picks)["against"] == ["Castile"]
    assert E.needs_sequence(gv, 5, "loja", "cordoba", picks)
    # with everybody at war, nothing changes
    both = _gv(_u("loja", "nasrid", 2), _u("loja", "north_africa", 2), _lead("loja", "muley_hacen"),
               war=[("spain", "nasrid"), ("spain", "north_africa")], muley_hacen_zahara=True)
    assert not _hard(both, "loja", "cordoba", ["nasrid", "north_africa"], 5)


def test_1_2_enemy_units_in_a_space_of_ones_own_count_too():
    # Nasrid Alhama, besieged by Castile: the North Africans, at peace, do not come to fight there
    gv = _muslims("loja", 2, 2, "nasrid", more=[_u("alhama", "castile", 2)])
    assert "North Africa not at war with Castile" in _hard(gv, "loja", "alhama", ["nasrid", "north_africa"], 5)[0]
    assert not _hard(gv, "loja", "alhama", ["nasrid"], 5)


def test_1_2_a_power_at_peace_neither_besieges_nor_assaults():
    gv = _muslims("cordoba", 2, 3, "nasrid", more=[_u("cordoba", "castile", 1)])
    new, _r = SG.begin(gv, 5, "cordoba", "muslim")
    assert SG.siege_of(new, "cordoba", "muslim")["powers"] == ["nasrid"]
    new, events = SG.check(dict(new, tm_impulse=None), 5)
    assert not events and SG.siege_of(new, "cordoba", "muslim")["powers"] == ["nasrid"]        # nor does it join later
    # two Nasrids against two inside are not enough, the North Africans beside them do not count
    two = _muslims("cordoba", 2, 3, "nasrid", more=[_u("cordoba", "castile", 2)])
    with pytest.raises(E.Refused, match="do not outnumber"):
        SG.begin(two, 5, "cordoba", "muslim")
    peace = _muslims("cordoba", 0, 3, "nasrid", more=[_u("cordoba", "castile", 1)])
    with pytest.raises(E.Refused, match="not held by an enemy"):
        SG.begin(peace, 5, "cordoba", "muslim")
    # the assault: each power in it, in words; the Nasrids alone may
    war = lambda qs: next(r for r in AS.requirements(new, 5, "cordoba", "muslim", qs, E.picks_of(new, "cordoba", qs), 3) if r["code"] == "war")
    assert war(["nasrid"])["ok"]
    r = war(["nasrid", "north_africa"])
    assert not r["ok"] and r["hard"] and r["text"].startswith("North Africa not at war")


def test_1_2_a_card_that_assaults_with_everybody_leaves_out_those_at_peace():
    gv = SG.record(_muslims("cordoba", 2, 3, "nasrid", more=[_u("cordoba", "castile", 1)]), "cordoba", "muslim",
                   ["nasrid", "north_africa"], "spain", ["castile"], 4, 0)                       # a siege of before the ruling
    port = Fake(gv, dice=[1] * 30, hands={"france": ["TM-095"]})
    port.turn = lambda: 5
    AS.start(port, "cordoba", [], "france", card="TM-095")
    st = E.state(port.gv()) or port.gv()["tm_engagement"]
    assert {p["cls"].split("|")[0] for p in st["picks"] if p.get("cls")} == {"nasrid"}


def test_1_2_those_inside_join_a_relief_force_only_in_a_war_of_their_own():
    def st_of(war):
        gv = _muslims("alhama", 0, 2, war, leader="el_zagal", more=[_u("alhama", "castile", 3), _u("loja", "nasrid", 2)])
        if war == "north_africa":
            DIP._set_relation(gv, "spain", "nasrid", "war")
        gv = SG.record(gv, "alhama", "spain", ["castile"], "muslim", ["north_africa"], 4, 0)
        port = Fake(gv, dice=[6, 6] + [1] * 40)
        port.turn = lambda: 5
        st = E.start(port, "loja", "alhama", E.picks_of(gv, "loja", ["nasrid"]), by="t")
        st = _walk(port, st, {}, stop=("battle", "b_relief_ask"))
        return st["battle"]["relief"]
    assert st_of("north_africa").get("mixed") == ["north_africa"]
    calm = st_of("nasrid")
    assert "mixed" not in calm and not [p for p in calm["inside"] if p.get("cls")]


def test_1_2_the_sequence_and_the_odds_fight_the_units_war():
    gv = _muslims("loja", 0, 3, "north_africa", more=[_u("cordoba", "castile", 2)])
    picks = E.picks_of(gv, "loja", ["north_africa", "nasrid"])
    port = Fake(gv, dice=[1] * 60)
    st = _walk(port, E.start(port, "loja", "cordoba", picks, by="t"), {"withdraw": ("withdraw", {})}, stop=("battle",))
    assert st["war"] == ["north_africa"] and SG.siege_of(port._gv, "cordoba", "muslim")
    assert ODDS.move(gv, 5, "loja", "cordoba", picks)[0]["def"]["powers"] == ["castile"]
    # one begun before the ruling keeps the wars of all its powers
    assert E.fighters({"powers": ["north_africa", "nasrid"]}) == ["north_africa", "nasrid"]


# ── 1.3: enemies without a war (9.4, 20.1) ───────────────────────────────────

def _limited(*groups, **k):
    """Portugal at war with Spain and not with France's Catalans, who are Spain's enemies too."""
    return _gv(*groups, war=[("spain", "portugal")], peace=[("portugal", "france")], **k)


def test_1_3_whoever_may_attack_without_a_war_is_an_enemy_there_for_everything():
    home = next(s for s, x in D["spaces"].items() if x.get("home") == "catalonia" and x.get("type") == "fortified")
    gv = _limited(_u(home, "portugal", 2))
    assert not E.at_war(gv, "portugal", "catalonia")
    assert E.enemy(gv, "portugal", "catalonia", home) and E.enemy(gv, "catalonia", "portugal", home)
    assert not E.enemy(gv, "portugal", "catalonia", "lisbon")
    # in an Aragonese home space only the Portuguese may attack: enemies there both ways, all the same
    ara = next(s for s, x in D["spaces"].items() if x.get("home") == "aragon" and "catalonia" not in E.home_of(gv, s))
    assert E.enemy(gv, "portugal", "catalonia", ara, limited=True) and not E.enemy(gv, "catalonia", "portugal", ara, limited=True)
    assert E.enemy(gv, "catalonia", "portugal", ara)


def test_1_3_they_close_a_retreat_and_avoiding_battle():
    gv = _limited()
    home = lambda s: "catalonia" in E.home_of(gv, s)
    a, b = next((a, b) for a in sorted(D["spaces"]) for b in E.neighbours(a) if home(a) and home(b))
    gv = _limited(_u(a, "catalonia", 2), _u(b, "portugal", 1), ctrl={a: "catalonia", b: "catalonia"})
    free = _limited(_u(a, "catalonia", 2), ctrl={a: "catalonia", b: "catalonia"})
    assert b in E.avoid_destinations(free, 1, a, "x", "catalonia") and b not in E.avoid_destinations(gv, 1, a, "x", "catalonia")
    assert b in B.retreat_spaces(free, 1, a, ["catalonia"], False, "x") and b not in B.retreat_spaces(gv, 1, a, ["catalonia"], False, "x")
    assert b in SG.retreat_spaces(free, 1, a, ["catalonia"]) and b not in SG.retreat_spaces(gv, 1, a, ["catalonia"])


def test_1_3_the_truce_of_gibraltar_and_control_from_next_door():
    gv = _gv(_u("gibraltar", "castile", 1), ctrl={"gibraltar": "castile"}, peace=[("spain", "nasrid")])
    assert E.gibraltar_truce(gv) and E.enemy(gv, "nasrid", "castile", "gibraltar") and E.enemy(gv, "castile", "nasrid", "gibraltar")
    # Sohail is next to Gibraltar: the Castilian there, whom the Nasrids may attack, bars their control from next door
    moors = lambda *g: _gv(_u("malaga", "nasrid", 1), *g, peace=[("spain", "nasrid")])
    assert A._adjacent_powers(moors(), "sohail", "muslim") == ["nasrid"]
    assert A._adjacent_powers(moors(_u("gibraltar", "castile", 1)), "sohail", "muslim") == []


# ── 3.1: an enemy leader alone ───────────────────────────────────────────────

def _open_pair(gv, power):
    """Two adjacent simple spaces with another neighbour each: (a, b)."""
    simple = lambda s: D["spaces"][s].get("type") == "simple" and not E.barred(gv, power, s)
    return next((a, b) for a in sorted(D["spaces"]) if simple(a) for b in E.neighbours(a) if simple(b) and len(E.neighbours(a)) > 2)


def test_3_1_an_enemy_leader_alone_in_the_open_closes_no_retreat_and_is_captured():
    base = _gv(war=[("spain", "portugal")])
    a, b = _open_pair(base, "castile")
    others = {s: "portugal" for s in E.neighbours(a) if s != b}
    gv = _gv(_u(a, "castile", 2), _lead(b, "braganza"), ctrl={**others, a: "castile", b: "castile"}, war=[("spain", "portugal")])
    assert B.retreat_spaces(gv, 1, a, ["castile"], False, "x") == [b]
    assert SG.retreat_spaces(gv, 1, a, ["castile"]) == [b] and E.avoid_destinations(gv, 1, a, "x", "castile") == [b]
    # units bar it, and so does a leader alone inside a fortified space
    assert not B.retreat_spaces(dict(gv, tm_markers=gv["tm_markers"] + _u(b, "portugal", 1)), 1, a, ["castile"], False, "x")
    fort = dict(gv, tm_markers=gv["tm_markers"] + [{"kind": "status", "type": "fortress", "space": b}])
    assert not B.retreat_spaces(fort, 1, a, ["castile"], False, "x") and not E.avoid_destinations(fort, 1, a, "x", "castile")
    assert not SG.retreat_spaces(fort, 1, a, ["castile"])
    # a broken siege's stack takes him on arrival
    new, how = E.stack_leaves(gv, a, ["castile"], b, None, "spain")
    assert _at(new, "braganza") == "dungeon.spain" and how["takes"]
    # and so does the stack that avoids battle
    frm = next(iter(others))
    port = Fake(dict(gv, tm_markers=gv["tm_markers"] + _u(frm, "portugal", 3)), dice=[6, 6])
    st = _walk(port, E.start(port, frm, a, [{"cls": "portugal|inf|R", "n": 3}], by="t"), {"avoid": ("avoid", {"to": b})}, stop=("pursuit",))
    assert st["step"] in ("done", "pursuit") and _n(port._gv, b, "castile") == 2 and _at(port._gv, "braganza") == "dungeon.spain"
    assert port.logged("tm_battle_capture")[0]["captor"] == "spain"


# ── 3.2: a retreat that suits every power with units left ────────────────────

def test_3_2_a_mixed_stack_retreats_only_where_all_of_it_may():
    near = E.neighbours("loja")
    stack = [_u("loja", "nasrid", 2), _u("loja", "north_africa", 1)]
    gv = _gv(*stack, ctrl={s: "castile" for s in near}, war=[("spain", "nasrid")], allied=[("spain", "north_africa")], muley_hacen_zahara=True)
    pair = ["nasrid", "north_africa"]
    assert B.retreat_spaces(gv, 5, "loja", pair, False, "x") == [] and SG.retreat_spaces(gv, 5, "loja", pair) == []
    de._tm_set_control(gv["tm_markers"], D, "alhama", "nasrid")
    assert B.retreat_spaces(gv, 5, "loja", pair, False, "x") == ["alhama"] and SG.retreat_spaces(gv, 5, "loja", pair) == ["alhama"]
    # the units of one of them bar it though it is empty of the other's enemies
    gv["tm_markers"] += _u("alhama", "castile", 1)
    assert B.retreat_spaces(gv, 5, "loja", pair, False, "x") == []


def _lost(gv, sid, powers, player="muslim"):
    """A field battle just lost by the defenders of a fortified space: (port, the state that asks for the retreat)."""
    port = Fake(gv)
    port.turn = lambda: 5
    st = {"id": 1, "turn": 5, "mover": "spain", "powers": ["castile"], "from": "x", "to": sid, "picks": [], "step": "b_retreat", "waiting": [],
          "battle": {"att": {"player": "spain", "powers": ["castile"]}, "def": {"players": [player], "powers": powers}, "winner": "att",
                     "cards": {"att": [], "def": []}, "notes": []}}
    return port, B._retreat(port, st)


def test_3_2_part_goes_inside_and_the_rest_where_it_may():
    near = E.neighbours("alhama")
    gv = _gv(_u("alhama", "nasrid", 3), _u("alhama", "north_africa", 3), _u("alhama", "castile", 7),
             ctrl={**{s: "castile" for s in near}, "loja": "nasrid"}, war=[("spain", "nasrid")], allied=[("spain", "north_africa")],
             muley_hacen_zahara=True)
    port, st = _lost(gv, "alhama", ["nasrid", "north_africa"])
    p = st["pending"]
    assert "loja" in p["destinations"] and p["destinations"][0] == "loja" and "loja" not in p["shut"]
    other = next(s for s in p["destinations"] if s != "loja")
    assert p["shut"][other] == ["nasrid"]
    nas, na = {"cls": "nasrid|inf|R", "n": 3}, {"cls": "north_africa|inf|R", "n": 1}
    with pytest.raises(E.Refused, match="closed to the units of the Nasrid|closed to the units of Nasrid"):
        B.answer(port, st, "muslim", "retreat", {"to": other, "inside": [na]})
    B.answer(port, st, "muslim", "retreat", {"to": other, "inside": [nas, na]})
    assert _n(port._gv, "alhama", "nasrid") == 3 and _n(port._gv, other, "north_africa") == 2


def test_3_2_with_no_space_for_all_those_outside_they_are_lost_only_if_the_player_says_so():
    near = E.neighbours("alhama")
    gv = _gv(_u("alhama", "nasrid", 3), _u("alhama", "north_africa", 3), _u("alhama", "castile", 7),
             ctrl={s: "castile" for s in near}, war=[("spain", "nasrid")], allied=[("spain", "north_africa")], muley_hacen_zahara=True)
    port, st = _lost(gv, "alhama", ["nasrid", "north_africa"])
    d = st["pending"]["destinations"][0]
    ins = [{"cls": "nasrid|inf|R", "n": 2}, {"cls": "north_africa|inf|R", "n": 2}]
    with pytest.raises(E.Refused, match="is closed to the units"):
        B.answer(port, copy.deepcopy(st), "muslim", "retreat", {"to": d, "inside": ins})
    B.answer(port, st, "muslim", "retreat", {"to": None, "inside": ins})
    assert _n(port._gv, "alhama", "nasrid") == 2 and _n(port._gv, "alhama", "north_africa") == 2
    assert port.logged("tm_battle_retreat")[0]["eliminated"]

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


# ── 3.2: a retreat that suits every power with units left or, with none, some of them (the author, 27 Dec 2026) ────────────────────

def test_3_2_a_mixed_stack_retreats_where_all_of_it_may_or_some():
    near = E.neighbours("loja")
    stack = [_u("loja", "nasrid", 2), _u("loja", "north_africa", 1)]
    gv = _gv(*stack, ctrl={s: "castile" for s in near}, war=[("spain", "nasrid")], allied=[("spain", "north_africa")], muley_hacen_zahara=True)
    pair = ["nasrid", "north_africa"]
    some = B.retreat_spaces(gv, 5, "loja", pair, False, "x")                 # an ally's spaces for the North Africans alone
    assert "alhama" in some and SG.retreat_spaces(gv, 5, "loja", pair) == some
    assert B.retreat_closed(gv, 5, "loja", pair, False, "x", "alhama") == SG.retreat_closed(gv, 5, "loja", pair, "alhama") == ["nasrid"]
    de._tm_set_control(gv["tm_markers"], D, "alhama", "nasrid")
    assert B.retreat_spaces(gv, 5, "loja", pair, False, "x") == ["alhama"] and SG.retreat_spaces(gv, 5, "loja", pair) == ["alhama"]
    assert not B.retreat_closed(gv, 5, "loja", pair, False, "x", "alhama")
    # the units of one of them bar it though it is empty of the other's enemies
    gv["tm_markers"] += _u("alhama", "castile", 1)
    assert "alhama" not in _to_suit(gv, "loja", ["nasrid"]) and B.retreat_closed(gv, 5, "loja", pair, False, "x", some[-1]) == ["nasrid"]


def _to_suit(gv, sid, powers):
    return B.retreat_spaces(gv, 5, sid, powers, False, "x")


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


def test_3_2_with_no_space_for_all_those_outside_only_those_it_is_closed_to_are_lost():
    near = E.neighbours("alhama")
    gv = _gv(_u("alhama", "nasrid", 3), _u("alhama", "north_africa", 3), _u("alhama", "castile", 7),
             ctrl={s: "castile" for s in near}, war=[("spain", "nasrid")], allied=[("spain", "north_africa")], muley_hacen_zahara=True)
    port, st = _lost(gv, "alhama", ["nasrid", "north_africa"])
    d = st["pending"]["destinations"][0]
    ins = [{"cls": "nasrid|inf|R", "n": 2}, {"cls": "north_africa|inf|R", "n": 2}]
    assert st["pending"]["shut"][d] == ["nasrid"]
    with pytest.raises(E.Refused, match="Not a legal retreat"):               # not all of them given up
        B.answer(port, copy.deepcopy(st), "muslim", "retreat", {"to": None, "inside": ins})
    B.answer(port, st, "muslim", "retreat", {"to": d, "inside": ins})
    assert _n(port._gv, "alhama", "nasrid") == 2 and _n(port._gv, "alhama", "north_africa") == 2
    assert _n(port._gv, d, "north_africa") == 1 and not _n(port._gv, d, "nasrid")
    log = port.logged("tm_battle_retreat")[0]
    assert not log["eliminated"] and log["shut_out"].startswith("1R Nasrid") and len(log["shut_powers"]) == 1

    # nobody to answer for them: the server sends the rest where they may all go, or nowhere
    way = {"ask": "retreat", "inside_max": 4, "avail": [{"cls": "nasrid|inf|R", "n": 3}, {"cls": "north_africa|inf|R", "n": 3}],
           "destinations": ["loja", "granada"], "shut": {"loja": ["north_africa"]}}
    assert E._stand_in_retreat({"waiting": ["muslim"], "pending": way})[1]["to"] == "granada"
    way = dict(way, destinations=["loja"])
    assert E._stand_in_retreat({"waiting": ["muslim"], "pending": way})[1]["to"] == "loja"


def test_3_2_the_leader_of_the_units_shut_out_is_captured():
    near = E.neighbours("loja")
    stack = [_u("loja", "nasrid", 2), _u("loja", "north_africa", 1), _lead("loja", "muley_hacen")]
    gv = _gv(*stack, ctrl={s: "castile" for s in near}, war=[("spain", "nasrid")], allied=[("spain", "north_africa")], muley_hacen_zahara=True)
    pair = ["nasrid", "north_africa"]
    to = SG.retreat_spaces(gv, 5, "loja", pair)[0]
    new, how = E.stack_leaves(gv, "loja", pair, to, "spain", "muslim", SG.retreat_closed(gv, 5, "loja", pair, to))
    assert _n(new, to, "north_africa") == 1 and not _n(new, to, "nasrid") and not _n(new, "loja", "nasrid")
    assert _at(new, "muley_hacen") == "dungeon.spain" and how["shut_powers"]


def test_3_2_two_owners_and_a_space_that_suits_only_the_first():
    """The first owner leaves for a space the second one's units may not enter: the one that suits both, in the end."""
    near = E.neighbours("alhama")
    gv = _gv(_u("alhama", "nasrid", 4), _u("alhama", "portugal", 4), _u("alhama", "castile", 9),
             ctrl={**{s: "nasrid" for s in near}, "loja": "nasrid", "alhama": "nasrid"}, war=[("spain", "nasrid"), ("spain", "portugal")],
             allied=[("portugal", "nasrid")], muley_hacen_zahara=True)
    port, st = _lost(gv, "alhama", ["nasrid", "portugal"])
    owners = [st["waiting"][0]]
    spaces = list(st["pending"]["destinations"])
    st = B.answer(port, st, owners[0], "retreat", {"to": spaces[0], "inside": []})
    assert st["waiting"] != owners and st["pending"]["destinations"] == [spaces[0]]
    st["battle"]["retreat"]["to"] = "calatrava"                              # as if it did not suit the second one
    st = B.answer(port, dict(st, pending=dict(st["pending"], destinations=["calatrava"])), st["waiting"][0], "retreat",
                  {"to": "calatrava", "inside": []})
    assert st["pending"]["again"] and st["waiting"] == owners and set(st["pending"]["destinations"]) == set(spaces)
    with pytest.raises(E.Refused, match="Not a legal retreat"):
        B.answer(port, copy.deepcopy(st), owners[0], "retreat", {"to": "calatrava"})
    B.answer(port, st, owners[0], "retreat", {"to": spaces[1]})
    assert _n(port._gv, spaces[1], "nasrid") == 4 and _n(port._gv, spaces[1], "portugal") == 4


# ── 2.1, 2.2: Intervention (9.4) ─────────────────────────────────────────────

def _barcelona(relation):
    """Aragon's stack in Catalan Barcelona, besieging it, and France intervening for Navarre against Spain."""
    return _gv(_u("barcelona", "aragon", 4), _u("barcelona", "catalonia", 1), _u("valladolid", "france", 1), _u("valladolid", "castile", 1),
               ctrl={"barcelona": "catalonia"}, tm_sieges=SG.record({"tm_markers": []}, "barcelona", "spain", ["aragon"], "france",
                                                                    ["catalonia"], 1, 0)["tm_sieges"], **relation)


def test_2_1_an_intervention_moves_nobody_between_two_powers_already_at_war():
    new, _moved, lines = DIP.intervention(_barcelona({"war": [("france", "spain")]}), 3, "navarre", "france", "spain")
    assert _n(new, "barcelona", "aragon") == 4 and _n(new, "valladolid", "france") == 1 and not lines
    new, _moved, lines = DIP.intervention(_barcelona({"peace": [("france", "spain")]}), 3, "navarre", "france", "spain")
    assert DIP.relation(new, "france", "spain") == "war" and _n(new, "valladolid", "france") == 0 and lines       # a new war


def _alcacovas(turn=4, **k):
    return _gv(peace=[("portugal", "spain")], peace_alcacovas=True, alcacovas_turn=3, **k)


def test_2_2_in_the_compulsory_period_of_alcacovas_only_isolation():
    from tests.test_rules_tm_ransom_war import FakePort
    cur = {"minor": "venice", "winner": "spain", "rolls": [], "declarer_power": "portugal"}
    st = {"turn": 4, "stage": "war", "captives": [], "war": {"order": ["portugal", "spain"], "idx": 0, "step": "intervene", "done": [],
                                                              "queue": [], "by_of": {"venice": "portugal"}, "declarer": "portugal", "cur": cur}}
    port = FakePort(turn=4, gv=dict(_alcacovas(), tm_dipl=copy.deepcopy(st)))
    assert "Only Isolation" in DIP.view(port, "spain")["war"]["cur"]["isolation_only"]
    with pytest.raises(ValueError, match="Only Isolation"):
        DIP.intervene(port, "spain", True)
    DIP.intervene(port, "spain", False)
    assert DIP.relation(port.gv, "portugal", "spain") != "war"
    # over, or between others: both answers
    assert DIP.isolation_only(_alcacovas(), 5, "spain", "portugal") is None
    assert DIP.isolation_only(_alcacovas(), 4, "france", "portugal") is None
    assert DIP.isolation_only(_alcacovas(), 4, "portugal", "spain")


def test_2_2_the_same_after_a_free_declaration():
    gv = _alcacovas()
    port = FakeEv(gv, dice=[6 if p == "spain" else 1 for p in DIP.MINOR_LINES["venice"]["act"] if p != "portugal"])
    port.turn = lambda: 4
    form = EV._minor_step4(port, "portugal", {"by": "portugal", "target": "venice"})
    assert form["who"] == "spain" and "Only Isolation" in form["text"]
    assert [o["value"] for o in form["fields"][0]["options"]] == ["isolate"]
    old = {"data": form["data"], "form": copy.deepcopy(form)}             # a form opened before the ruling
    old["form"]["fields"][0]["options"].insert(0, {"value": "intervene", "label": "x"})
    with pytest.raises(EV.Refused, match="Only Isolation"):
        EV._intervene_finish(port, old, {"choice": ["intervene"]})


# ── 2.4: a surrender displaces the allies in what changes hands (22.1, 12.5) ─

def _surrender(new_game, admin_api, db, fn, *add, ctrl, **k):
    from app.castle import models as cm
    from tests.test_tm_play_a import _game, _get
    gid = _game(new_game, admin_api, db)
    game = _get(db, gid)
    gv = copy.deepcopy(game.game_variables)
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("kind") not in ("unit", "leader")] + [copy.deepcopy(m) for g in add for m in g]
    for sid, power in ctrl.items():
        de._tm_set_control(gv["tm_markers"], D, sid, power)
    game.game_variables = gv
    db.commit()
    fn(db, _get(db, gid), 1, 1, None, "t", **k)
    db.commit()
    kind = {"_tm_nasrid_surrender": "tm_nasrid_surrender", "_tm_beltranejos_surrender": "tm_beltranejos_surrender",
            "_tm_catalan_surrender": "tm_catalan_surrender"}[fn.__name__]
    info = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type=kind).one().action_data
    return _get(db, gid).game_variables, info


def test_2_4_the_allies_of_a_power_that_surrenders_leave_its_spaces(new_game, admin_api, db):
    # North Africans in Baza, at peace with Spain or at war all the same; the Castilians in Loja stay
    gv, info = _surrender(new_game, admin_api, db, de._tm_nasrid_surrender, _u("baza", "north_africa", 2), _u("loja", "castile", 2),
                          ctrl={"baza": "nasrid", "loja": "nasrid", "granada": "castile", "malaga": "castile", "almeria": "castile"}, case="keys")
    assert not _n(gv, "baza", "north_africa") and _n(gv, "loja", "castile") == 2
    assert info["displaced"] and all(x.startswith("Baza: ") for x in info["displaced"])
    # the Portuguese in a Beltranejo space
    gv, info = _surrender(new_game, admin_api, db, de._tm_beltranejos_surrender, _u("arevalo", "portugal", 2), ctrl={"arevalo": "beltranejos"},
                          why="victory_phase")
    assert not _n(gv, "arevalo", "portugal") and info["displaced"]


def test_2_4_a_french_unit_keeps_only_what_becomes_french(new_game, admin_api, db):
    cat = next(s for s, x in D["spaces"].items() if x.get("home") == "catalonia" and s != "barcelona" and x.get("type") == "fortified")
    ara = next(s for s, x in D["spaces"].items() if x.get("home") == "aragon" and x.get("type") == "fortified"
               and "catalonia" not in (x.get("home2"),))
    gv, info = _surrender(new_game, admin_api, db, de._tm_catalan_surrender, _u(cat, "france", 1), _u(ara, "france", 1),
                          ctrl={"barcelona": "aragon", cat: "catalonia", ara: "catalonia"})
    assert _n(gv, cat, "france") and not _n(gv, ara, "france") and len(info["displaced"]) == 1


# ── 4.4: war on the Papacy (21.7) in one's own impulse only ──────────────────

def test_4_4_before_or_during_ones_own_impulse():
    from app.castle.games.tm import impulses as IMP
    open_ = lambda player, kind="ops", **k: {"n": 1, "player": player, "kind": kind, "card": "A", "cp": 3, **k}
    st = lambda cur, *log: {"turn": 1, "n": 1, "current": cur, "passes": 0, "log": list(log)}
    may = lambda s, p: IMP.in_own_impulse(s, 1, p)
    assert may(st("spain"), "spain") and not may(st("spain"), "france")
    assert may(st("france", open_("spain")), "spain") and not may(st("france", open_("spain")), "france")     # the next one waits
    assert not may(st("france", open_("spain", done=True)), "spain") and may(st("france", open_("spain", done=True)), "france")
    # CP that an event gives in another's impulse do not make it his
    assert not may(st("france", open_("spain", "event"), open_("portugal", "granted")), "portugal")
    assert not may({"turn": 2, "current": "spain", "log": []}, "spain")


def test_4_4_the_route_refuses_the_next_player_and_the_moderator_may(new_game, admin_api, player_api, db):
    from tests.test_tm_papacy_war import _hand, _setup
    from tests.test_tm_play_a import _api
    gid = _setup(new_game, admin_api, db, current="spain")
    from app.castle import models as cm
    game = db.get(cm.CastleGame, gid)
    imp = {"turn": 1, "n": 1, "current": "spain", "passes": 0, "log": [{"n": 1, "player": "portugal", "kind": "ops", "card": "A", "cp": 3}]}
    game.game_variables = dict(game.game_variables, tm_impulse=imp)
    db.commit()
    r = _api(player_api, "spain")("POST", f"/games/{gid}/tm/papacy-war", ok=False)
    assert r.status_code == 400 and "before or during your own" in r.text
    assert _hand(db, gid, "spain")
    admin_api("POST", f"/games/{gid}/tm/papacy-war", params={"faction": "spain"})


# ── p. 44: Boabdil, the Moriscos and the exiled Nasrids ──────────────────────

def test_fixpow_5_boabdil_leads_moriscos_and_exiled_nasrids_together():
    moors = [{"kind": "unit", "space": "granada", "ctype": "morisco.reg.1", "v": 1}] * 2
    exiles, na = _u("granada", "nasrid", 2), _u("granada", "north_africa", 1)
    gv = _gv(nasrids_surrender=True, muley_hacen_zahara=True)
    assert C.formation_problem(moors + exiles, _lead("granada", "boabdil"), gv) is None
    assert "only under Boabdil" in C.formation_problem(moors + exiles, [], gv)
    for lids in ([], _lead("granada", "boabdil")):
        assert "never form with North African" in C.formation_problem(moors + na, lids, gv)
        assert "never form with North African" in C.formation_problem(moors + exiles + na, lids, gv)
    # his command counts for both, and the stack avoids battle as one
    from app.castle.games.tm import spring as SP
    assert SP.formation_limit(_lead("granada", "boabdil"), moors + exiles, gv)[0] >= 4
    here = dict(gv, tm_markers=gv["tm_markers"] + moors + exiles + _lead("granada", "boabdil"))
    assert [sorted(g["powers"]) for g in E.avoid_groups(here, "granada", ["morisco", "nasrid"])] == [["morisco", "nasrid"]]
    assert len(E.avoid_groups(here, "granada", ["morisco", "north_africa"])) == 2

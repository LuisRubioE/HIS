"""TM: the owner's rulings of 25 Dec 2026 on the external audit's open questions, and the
last gaps of that audit (docs/CASTLE_FASE2_DISENO.md, sections 68 to 70)."""
import copy
from types import SimpleNamespace as NS

import pytest

from app.castle import deck_engine as de
from app.castle import tm_vp
from app.castle.games.tm import assault as AS
from app.castle.games.tm import diplomacy as DIP
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import impulses as IMP
from app.castle.games.tm import minors as MN
from app.castle.games.tm import movecheck as C
from app.castle.games.tm import ocean_piracy as OP
from app.castle.games.tm import spring as SPR
from tests.test_rules_tm_engagement import Fake, _board, _find, _walk
from tests.test_rules_tm_events import FakeHands, _field_of, _n, _own, _play
from tests.test_rules_tm_events import _gv as _ev_gv
from tests.test_rules_tm_ocean_piracy import OFake
from tests.test_rules_tm_relief import _relief, _units
from tests.test_tm_audit_powers import IND
from tests.test_tm_audit_move import _gv, _impulse, _lead, _status, _u


# ── cards: CARDS-8, CARDS-9 ──────────────────────────────────────────────────

def _cards(gv, player, turn=3):
    return de._tm_card_markers(de._TmBoard(NS(game_variables=gv), turn), player)


def test_one_card_less_for_each_foreign_war():
    gv = _gv()
    breton = {"kind": "unit", "space": "war_brittany", "ctype": IND, "v": 1}
    at = lambda *ms: dict(gv, tm_markers=[m for m in gv["tm_markers"] if m.get("space") not in ("war_burgundy", "war_brittany")] + list(ms))
    burgundy = [dict(breton, space="war_burgundy")]
    brittany = _u("war_brittany", "castile", 1) + [breton]
    base = _cards(at(), "france")
    assert [_cards(at(*x), "france") - base for x in (burgundy, brittany, burgundy + brittany)] == [-1, -1, -2]


def test_the_inactive_papacy_and_rome_add_up():
    gv = _gv(ctrl={"rome": "north_africa"})
    gone = _gv(ctrl={"rome": "france"})
    on = lambda g: dict(g, papacy_ally="france")
    base = _cards(on(gone), "muslim")
    assert [_cards(g, "muslim") - base for g in (gone, on(gv), gv)] == [1, 1, 2]


# ── MOVE-9: whose units a leader commands ────────────────────────────────────

def test_a_leader_commands_his_own_power_and_the_named_ones_both():
    gv = _gv()
    assert SPR.commands(gv, "gran_capitan", "castile") and SPR.commands(gv, "gran_capitan", "aragon")
    assert SPR.commands(gv, "duke_alba", "castile") and not SPR.commands(gv, "duke_alba", "aragon")
    limit = lambda lids, units: SPR.formation_limit([{"id": l} for l in lids], units, gv)
    assert limit(["duke_alba"], {"aragon|inf|R": 5}) == (4, 0)              # nobody leads them: the four of 5.1
    assert limit(["duke_alba"], {"castile|inf|R": 5})[0] > 4
    assert limit(["gran_capitan"], {"castile|inf|R": 3, "aragon|inf|R": 3})[0] > 4
    assert limit(["duke_alba"], {"castile|inf|R": 3, "aragon|inf|R": 3}) == (4, 0)


# ── MOVE-25: the interceptors leave a Plague space ───────────────────────────

def _intercept(extra, dice, answers=None):
    frm, to, side, _x = _find()
    gv = _board(portugal=[(frm, 2, None)], castile=[(side, 3, None)])
    gv["tm_markers"] += _status(side, "plague") + extra(side)
    port = Fake(gv, dice=dice)
    st = E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t")
    a = {"intercept": ("intercept", {})}
    a.update(answers or {})
    return port, _walk(port, st, a), side, to


def test_interceptors_roll_for_the_plague_once_they_succeed():
    port, st, side, to = _intercept(lambda s: [], [5, 4] + [1, 6, 6])          # 9: success; one of the three dies
    assert port.logged("tm_plague_leave")[0]["hits"] == 1
    assert _units(port, to, "castile") == 2 and _units(port, side, "castile") == 0
    assert st["step"].startswith("b_") or st["step"] == "battle"


def test_interceptors_that_fail_do_not_roll_for_the_plague():
    port, _st, side, _to = _intercept(lambda s: [], [1, 1])
    assert not port.logged("tm_plague_leave") and _units(port, side, "castile") == 3


def test_interceptors_all_dead_never_arrive():
    port, st, side, to = _intercept(lambda s: [], [5, 4] + [1, 2, 3])
    assert _units(port, to, "castile") == 0 and _units(port, side, "castile") == 0
    assert st["step"] == "done" and _units(port, to, "portugal") == 2


def test_the_interceptor_chooses_which_units_the_plague_takes():
    cav = lambda s: _u(s, "castile", 1, "cav")
    seen = []

    def lose(st):
        seen.append(st["pending"])
        return "losses", {"picks": [{"cls": "castile|cav|", "n": 1}]}
    port, st, side, to = _intercept(cav, [6, 6] + [1, 6, 6, 6], {"losses": lose})
    assert seen and seen[0]["n"] == 1 and seen[0]["rules"]
    left = E.picks_of(port._gv, to, ["castile"])
    assert [p for p in left if p.get("cls")] == [{"cls": "castile|inf|R", "n": 3}]


# ── VICTORY-1: a Morisco Uprising cancels the VP of its space ────────────────

def test_an_uprising_cancels_the_vp_of_its_space_for_all_but_the_nasrids():
    from tests.test_rules_tm_engagement import D
    sid = next(s for s, x in D["spaces"].items() if x.get("type") == "key" and x.get("home") == "nasrid")
    up = [{"kind": "piece", "type": "moriscos_up", "space": sid}]
    for power, player in (("castile", "spain"), ("nasrid", "muslim")):
        gv = _gv(ctrl={sid: power})
        calm, hot = tm_vp.compute(gv, 5)[player], tm_vp.compute(dict(gv, tm_markers=gv["tm_markers"] + up), 5)[player]
        assert sid in calm["spaces"] and (sid in hot["spaces"]) == (power == "nasrid")


# ── DIPLO-8: a war with a minor before Zahara ────────────────────────────────

def test_only_north_africa_goes_to_war_with_spain_before_zahara():
    gv = _ev_gv()
    gv["tm_minors"] = {"navarre": {"infl": {"spain": 2}}}
    assert DIP.na_only(gv, "navarre", "spain", ["nasrid"]) and not DIP.na_only(gv, "navarre", "france", ["nasrid"])
    out, _moved, _d = DIP.intervention(gv, 1, "navarre", "spain", "nasrid", None)
    power = MN.control_power("navarre", "spain")
    assert DIP.relation(out, power, "north_africa") == "war" and DIP.relation(out, power, "nasrid") != "war"
    late = dict(gv, muley_hacen_zahara=True)
    assert not DIP.na_only(late, "navarre", "spain", ["nasrid"])
    out, _moved, _d = DIP.intervention(late, 4, "navarre", "spain", "nasrid", None)
    assert DIP.relation(out, power, "nasrid") == "war"


# ── POWERS-A-9 and Otranto ───────────────────────────────────────────────────

def test_the_nasrids_stay_in_algiers():
    gv = _ev_gv()
    gv["tm_markers"] += _u("algiers", "nasrid", 2) + _u("algiers", "castile", 1)
    port = FakeHands(gv)
    EV.forced(port, "TM-033", "Algiers Regency")
    assert _n(port, "algiers", "nasrid") == 2 and _n(port, "algiers", "castile") == 0


def test_otranto_stays_muslim_when_naples_changes_hands():
    gv = _gv(ctrl={"otranto": "north_africa"})
    b = lambda g: E.board(g, 5).controller("otranto")
    for seized in (True, False):
        g = dict(copy.deepcopy(gv), otranto_seized=seized)
        MN.activate(g, "naples", "aragon", 5, ["spain", "france"])
        if seized:
            assert b(g) == "north_africa"
        MN.deactivate(g, "naples", 5)
        if seized:
            assert b(g) == "north_africa"


# ── TM-101: the power in the Canaries builds, whoever plays the card ─────────

def test_the_power_in_the_canaries_receives_the_6_cp():
    gv = _ev_gv()
    _own(gv, "lanzarote", "castile")
    port = FakeHands(gv)
    p = _play(port, "TM-101", "france")
    assert p["asks"] == "spain"
    reg = next(o["value"] for o in _field_of(p, "u0")["options"] if o["value"] == "reg|lanzarote")
    EV.answer(port, "spain", {"u0": reg, "u1": reg, "u2": reg})
    EV.answer(port, "spain", {"q0": "castile", "q1": "castile", "q2": "castile"})
    assert _n(port, "lanzarote", "castile") >= 3 and port.cps == [("france", 4)]


def test_two_powers_in_the_canaries():
    gv = _ev_gv()
    islands = [s for s in EV.CANARIES]
    _own(gv, islands[0], "castile")
    _own(gv, islands[1], "portugal")
    port = FakeHands(gv)
    p = _play(port, "TM-101", "france")
    assert p["asks"] == "france" and {o["value"] for o in _field_of(p, "power")["options"]} == {"spain", "portugal"}
    assert EV.answer(port, "france", {"power": "portugal"})["asks"] == "portugal"


# ── 15.2: the other power of the same player joins the relief battle ─────────

def _mixed(lid=None):
    """Aragon comes to relieve; Castilians and Aragonese are inside, Portugal besieges."""
    from app.castle.games.tm import sieges as SG
    frm, to, _s, _o = _find("fortified")
    gv = _gv(_u(frm, "aragon", 3), _u(to, "aragon", 1), _u(to, "castile", 2), _u(to, "portugal", 3),
             *([_lead(frm, lid)] if lid else []), war=[("spain", "portugal")], ctrl={to: "castile", frm: "castile"})
    return SG.record(gv, to, "portugal", ["portugal"], "spain", ["aragon", "castile"], 1, 0), frm, to


def test_the_other_powers_units_join_only_with_a_leader_of_both():
    for lid, both in ((None, False), ("gran_capitan", True)):
        gv, frm, to = _mixed(lid)
        port = Fake(gv, dice=[6] * 20)
        picks = E.picks_of(gv, frm, ["aragon"]) + ([{"item": {"kind": "leader", "id": lid}}] if lid else [])
        st = _walk(port, E.start(port, frm, to, picks, by="t"), {}, stop=("relief", "b_relief"))
        inside = {p["cls"].split("|")[0] for p in st["battle"]["relief"]["inside"] if p.get("cls")}
        assert ("castile" in inside) is both, st["step"]
        if both:                                        # they fight beside the others
            st = E.answer(port, "spain", "relief", {})
            assert set(st["battle"]["att"]["powers"]) == {"aragon", "castile"}
            assert port.logged("tm_battle_start")[0]["attacker"]["total"] == 6


def test_the_other_powers_units_inside_need_that_leader_in_the_battle():
    gv, frm, to = _mixed()
    gv["tm_markers"] += _lead(to, "gran_capitan")                # inside, he may stay out of it
    port = Fake(gv, dice=[6] * 20)
    st = _walk(port, E.start(port, frm, to, E.picks_of(gv, frm, ["aragon"]), by="t"), {}, stop=("relief", "b_relief"))
    with pytest.raises(E.Refused, match="commands both"):
        E.answer(port, "spain", "relief", {"picks": [{"cls": "castile|inf|R", "n": 2}]})


def _relief(came, inside, lead_in=None, lead_out=None, besieger="portugal", war=(("spain", "portugal"),), others=()):
    """`came` ({power: units}) relieves a fortress where `inside` is besieged: who joins from inside, and the attacking powers."""
    from app.castle.games.tm import sieges as SG
    frm, to, _s, _o = _find("fortified")
    gv = _gv(*[_u(frm, q, n) for q, n in came.items()], *[_u(to, q, n) for q, n in inside.items()], _u(to, besieger, 5),
             *([_lead(frm, lead_out)] if lead_out else []), *([_lead(to, lead_in)] if lead_in else []),
             war=list(war), ctrl={to: list(inside)[0], frm: list(came)[0]})
    who = E.power_player(gv, list(came)[0])
    gv = SG.record(gv, to, E.power_player(gv, besieger), [besieger], who, list(inside), 1, 0)
    port = Fake(gv, dice=[6] * 40)
    picks = E.picks_of(gv, frm, list(came)) + ([{"item": {"kind": "leader", "id": lead_out}}] if lead_out else [])
    st = _walk(port, E.start(port, frm, to, picks, by="t"), {}, stop=("relief", "b_relief"))
    rel = st["battle"]["relief"]
    joins = {p["cls"].split("|")[0] for p in rel["inside"] if p.get("cls")}
    if st["step"] == "b_relief_ask":
        st = E.answer(port, who, "relief", {})
    return joins, set(st["battle"]["att"]["powers"]), port.logged("tm_battle_start")[0]["attacker"]["total"]


def test_a_relief_battle_with_castilians_and_aragonese():
    """15.2, 5.1: the table's three questions of 30 Dec 2026."""
    c, a = "castile", "aragon"
    # 1: a Castilian force, an Aragonese garrison: it stays inside, and the battle is fought without it
    assert _relief({c: 3}, {a: 2})[0] == set() and _relief({c: 3}, {a: 2})[1] == {c}
    # 2: a mixed garrison: only its Castilians; everybody with a leader of both, inside or in the relief force
    assert _relief({c: 3}, {c: 2, a: 2})[0] == {c}
    assert _relief({c: 3}, {c: 2, a: 2}, lead_in="gran_capitan")[0] == {c, a}
    assert _relief({c: 3}, {c: 2, a: 2}, lead_out="gran_capitan")[0] == {c, a}
    # 3: a mixed force under the Great Captain: everybody, though they are more than he may command
    assert _relief({c: 5, a: 5}, {c: 2, a: 2}, lead_out="gran_capitan")[:2] == ({c, a}, {c, a})


def test_a_relief_battle_with_the_two_muslim_powers():
    """The same for the other pairs of powers, each in its own wars only (2.2)."""
    n, g = "north_africa", "nasrid"
    wars = [("spain", "nasrid"), ("spain", "north_africa")]
    at = lambda war, **kw: _relief({n: 3}, {n: 2, g: 2}, besieger="castile", war=war, **kw)[0]  # noqa: E731
    assert at(wars) == {n}
    assert at(wars, lead_in="el_zagal") == {n, g}
    assert at(wars[1:], lead_in="el_zagal") == {n}               # Granada is at peace with Spain


# ── TM-059: one space for the rest of the impulse ────────────────────────────

def test_torrential_rains_one_space_a_unit():
    gv = _impulse(_gv(_u("arevalo", "castile", 2)), 1, "spain")
    picks = [{"cls": "castile|inf|R", "n": 1}]
    assert E.wet_problem(E.note_wet(gv, 1, "arevalo", picks, "spain"), 1, "arevalo", picks, "spain") is None    # no rain
    gv = dict(gv, tm_impulse=IMP.rained(gv["tm_impulse"], 1, "spain"))
    wet = E.note_wet(gv, 1, "arevalo", picks, "spain")
    assert E.wet_problem(wet, 1, "arevalo", picks, "spain") is None                              # the other one of the two
    two = [{"cls": "castile|inf|R", "n": 2}]
    assert "1 space" in E.wet_problem(wet, 1, "arevalo", two, "spain")
    to = E.neighbours("arevalo", passes=False)[0]
    assert any("Torrential Rains" in w for w in C.check(wet, 1, "arevalo", to, two)["hard"])
    assert not any("Torrential Rains" in w for w in C.check(wet, 1, "arevalo", to, picks)["hard"])


# ── the last gaps of the audit ───────────────────────────────────────────────

def _event_move(units, dice, cavalry=0):
    gv = _ev_gv()
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("space") != "zaragoza" or m.get("kind") not in ("unit", "leader")]
    gv["tm_markers"] += _u("zaragoza", "aragon", units) + (_u("zaragoza", "aragon", cavalry, "cav") if cavalry else []) + _status("zaragoza", "plague")
    port = FakeHands(gv, dice=dice)
    _play(port, "TM-007", "spain")
    EV.answer(port, "spain", {"option": "move"})
    EV.answer(port, "spain", {"from": "aragon|zaragoza"})
    pick = [f"aragon|inf|R|{k}" for k in range(1, units + 1)] + [f"aragon|cav||{k}" for k in range(1, cavalry + 1)]
    p = EV.answer(port, "spain", {"units": pick})
    dest = next(o["value"] for o in _field_of(p, "dest")["options"] if o["value"] not in (EV.NO_MOVE, "zaragoza"))
    was = _n(port, dest, "aragon")
    return port, EV.answer(port, "spain", {"dest": dest}), dest, was


def test_an_events_move_out_of_the_plague_rolls_for_it():
    port, p, dest, was = _event_move(3, [1, 6, 6])
    assert not p and _n(port, dest, "aragon") - was == 2 and _n(port, "zaragoza", "aragon") == 0
    assert port.logged("tm_plague_leave") and port.logged("tm_plague_losses") and port.cps == [("spain", 2)]
    port, p, dest, was = _event_move(3, [1, 1, 1])                              # none is left to arrive
    assert not p and _n(port, dest, "aragon") == was and _n(port, "zaragoza", "aragon") == 0 and port.cps == [("spain", 2)]


def test_an_events_move_out_of_the_plague_asks_which_ones_are_lost():
    port, p, dest, was = _event_move(2, [1, 6, 6], cavalry=1)
    assert p["data"]["step"] == "mv_plague" and _n(port, "zaragoza", "aragon") == 3
    p = EV.answer(port, "spain", {"lost": ["aragon|cav||1"]})
    assert not p and _n(port, dest, "aragon") - was == 2
    assert not any(m.get("ctype", "").startswith("aragon.cav") and m.get("space") in ("zaragoza", dest) for m in port._gv["tm_markers"])


def test_the_pope_without_rome_traces_loc_to_any_christian_fortress():
    from tests.test_rules_tm_engagement import D
    fort, near = next((s, n) for s in D["spaces"] for n in E.neighbours(s, passes=False)
                      if E.fortified({"tm_markers": []}, s) and D["spaces"][s].get("home") == "naples" and not E.fortified({"tm_markers": []}, n))

    def loc(rome, holder):
        gv = _gv(ctrl={"rome": rome, fort: holder, near: "papacy"})
        gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("kind") != "control" or m.get("space") in ("rome", fort, near)]
        return AS.has_loc(gv, 5, ["papacy"], near)
    assert loc("north_africa", "france") and not loc("north_africa", "north_africa") and not loc("france", "france")


def test_a_damaged_nao_of_another_player_also_gives_up_a_resource():
    gv = _board()
    gv["tm_markers"] += [{"kind": "nao", "id": "nao_p12", "space": "ocean_1", "damaged": True},
                         {"kind": "nao", "id": "nao_s01", "space": "ocean_1", "damaged": True}]
    gv[OP.LOOT_KEY] = {"nao_p12": 1, "nao_s01": 1}
    port = OFake(gv, loot={("portugal", 1): [501, 502], ("spain", 1): [601, 602]})
    if OP.nao_player("nao_s01", gv) != "spain":
        pytest.skip("no such Nao")
    assert OP.cargo_check(port, "portugal")["waiting"] == ["portugal"] and OP.cargo_check(port, "spain") is None
    st = E.answer(port, "portugal", "keep", {"keep": [501]})
    assert st["waiting"] == ["spain"] and st["pending"]["ids"] == [601, 602]
    E.answer(port, "spain", "keep", {"keep": [602]})
    assert port.loot == {("portugal", 1): [501], ("spain", 1): [602]} and not E.state(port._gv)

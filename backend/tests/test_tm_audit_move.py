"""TM: the external audit's findings on movement, interception, control and LOC
(rules 2, 5.1, 9.4, 12, 13 and 15 of the printed rulebook), each on the real map with
only the pieces it needs."""
import copy

import pytest

from app.castle import deck_engine as de
from app.castle.games.tm import actions as A
from app.castle.games.tm import assault as AS
from app.castle.games.tm import diplomacy as DIP
from app.castle.games.tm import engagement as E
from app.castle.games.tm import impulses as IMP
from app.castle.games.tm import movecheck as C
from app.castle.games.tm import sieges as SG
from tests.conftest import FACTIONS
from tests.test_rules_tm_engagement import D, Fake, _board, _walk


def _u(sid, power, n=1, kind="inf"):
    face = {"face": "R"} if kind == "inf" else {}
    return [{"kind": "unit", "space": sid, "ctype": f"{power}.{kind}.{'1' if kind == 'inf' else '2-1'}", "v": 1, **face} for _ in range(n)]


def _lead(sid, lid):
    return [{"kind": "leader", "id": lid, "space": sid}]


def _status(sid, typ, kind="status"):
    return [{"kind": kind, "type": typ, "space": sid}]


def _ship(sid, power):
    return [{"kind": "unit", "space": sid, "ctype": f"{power}.ns", "v": 1, "face": "S"}]


def _gv(*groups, ctrl=None, war=(), peace=(), allied=(), **extra):
    gv = _board()
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") == "status")]
    for sid, power in (ctrl or {}).items():
        de._tm_set_control(gv["tm_markers"], D, sid, power)
    gv["tm_markers"] += [copy.deepcopy(m) for g in groups for m in g]
    for pairs, rel in ((war, "war"), (peace, None), (allied, "allied")):
        for a, b in pairs:
            DIP._set_relation(gv, a, b, rel)
    gv.update(extra)
    return gv


def _impulse(gv, turn, player, cp=5):
    st, _ = IMP.note(gv.get("tm_impulse"), turn, player, "ops", set(), card="A", cp=cp)
    return dict(gv, tm_impulse=st)


def _hard(gv, frm, to, powers, turn=1):
    return C.check(gv, turn, frm, to, E.picks_of(gv, frm, powers))["hard"]


def _control(gv, player, turn=3):
    return {o["value"]: o for o in A.choices(gv, turn, player, "control")}


# ── interception (13.2) ──────────────────────────────────────────────────────

def test_units_and_leaders_intercept_once_in_an_impulse():
    # MOVE-3: two of three Castilians and their leader try, fail and may not try again; a unit that did not try may
    gv = _impulse(_gv(_u("arevalo", "portugal", 4), _u("guadalajara", "castile", 3), _lead("guadalajara", "duke_alba")), 1, "portugal")
    port = Fake(gv, dice=[1, 1])
    st = _walk(port, E.start(port, "arevalo", "segovia", [{"cls": "portugal|inf|R", "n": 1}], by="t"),
               {"intercept": ("intercept", {"picks": [{"cls": "castile|inf|R", "n": 2}, {"item": {"kind": "leader", "id": "duke_alba"}}]})})
    assert st["step"] == "done" and port.logged("tm_engage_intercept")[0]["success"] is False
    gv = port.gv()
    assert E.may_try(gv, 1, "guadalajara", ["castile"]) == [{"cls": "castile|inf|R", "n": 1}]
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("space") != "segovia"]
    port = Fake(gv, dice=[])
    st = _walk(port, E.start(port, "arevalo", "segovia", [{"cls": "portugal|inf|R", "n": 1}], by="t"), {}, stop=("intercept",))
    assert st["pending"]["avail"] == [{"cls": "castile|inf|R", "n": 1}]
    with pytest.raises(E.Refused):
        E.answer(port, "spain", "intercept", {"picks": [{"cls": "castile|inf|R", "n": 2}]})
    # all of them tried: no window at all; in the next impulse they may again
    tried = E.note_tried(gv, 1, "guadalajara", [{"cls": "castile|inf|R", "n": 1}])
    assert not E.intercept_candidates(tried, 1, "arevalo", "segovia", ["portugal"], "portugal")
    nxt = _impulse(tried, 1, "spain")
    assert E.intercept_candidates(nxt, 1, "arevalo", "segovia", ["portugal"], "portugal")


def test_the_attempts_follow_the_units_that_made_them():
    gv = _impulse(_gv(_u("guadalajara", "castile", 3)), 1, "portugal")
    gv = E.note_tried(gv, 1, "guadalajara", [{"cls": "castile|inf|R", "n": 2}])
    moved = E.relocate(gv, "guadalajara", "segovia", [{"cls": "castile|inf|R", "n": 2}])
    assert not E.may_try(moved, 1, "segovia", ["castile"])
    assert E.may_try(moved, 1, "guadalajara", ["castile"]) == [{"cls": "castile|inf|R", "n": 1}]
    lost, _extra = E.remove_units(gv, "guadalajara", [{"cls": "castile|inf|R", "n": 2}])
    assert E.may_try(lost, 1, "guadalajara", ["castile"]) == [{"cls": "castile|inf|R", "n": 1}]
    # a game in progress, or one whose impulses are not kept: nobody has tried
    assert E.may_try(_gv(_u("guadalajara", "castile", 3)), 1, "guadalajara", ["castile"]) == [{"cls": "castile|inf|R", "n": 3}]


def test_an_interception_is_a_single_formation():
    # MOVE-4: six units without a leader, or a leader alone where he has no friends
    gv = _gv(_u("arevalo", "portugal", 1), _u("guadalajara", "castile", 6))
    port = Fake(gv, dice=[])
    st = _walk(port, E.start(port, "arevalo", "segovia", E.picks_of(gv, "arevalo", ["portugal"]), by="t"), {}, stop=("intercept",))
    assert "6 units" in st["pending"]["too_many"]
    with pytest.raises(E.Refused, match="5.1"):
        E.answer(port, "spain", "intercept", {})
    port.dice = [6, 6]
    E.answer(port, "spain", "intercept", {"picks": [{"cls": "castile|inf|R", "n": 4}]})
    assert "over_limit" not in port.logged("tm_engage_intercept")[0]

    gv = _gv(_u("arevalo", "portugal", 1), _u("guadalajara", "castile", 1), _lead("guadalajara", "duke_alba"))
    port = Fake(gv, dice=[6, 6])
    _walk(port, E.start(port, "arevalo", "segovia", E.picks_of(gv, "arevalo", ["portugal"]), by="t"), {}, stop=("intercept",))
    with pytest.raises(E.Refused, match="alone"):
        E.answer(port, "spain", "intercept", {"picks": [{"item": {"kind": "leader", "id": "duke_alba"}}]})


def test_interception_into_an_independent_space():
    # MOVE-8: an independent space is nobody's: it does not bar who intercepts
    gv = _gv(_u("turin", "portugal", 1), _u("lucca", "castile", 2))
    assert E.board(gv, 1).controller("pavia") in E.INDEPENDENT_CONTROL
    assert [c["space"] for c in E.intercept_candidates(gv, 1, "turin", "pavia", ["portugal"], "portugal")] == ["lucca"]


def test_the_muslim_intercepts_into_gibraltar_from_ceuta():
    # MOVE-18: 20.1, south to north a normal connection while the Muslim holds Gibraltar
    gv = _gv(_u("ceuta", "north_africa", 3), _u("jerez", "castile", 2), ctrl={"gibraltar": "nasrid", "ceuta": "north_africa"},
             war=[("nasrid", "spain"), ("north_africa", "spain")])
    spaces = lambda g: [c["space"] for c in E.intercept_candidates(g, 1, "jerez", "gibraltar", ["castile"], "spain")]
    assert spaces(gv) == ["ceuta"]
    gv2 = _gv(_u("ceuta", "north_africa", 3), _u("jerez", "castile", 2), ctrl={"gibraltar": "castile", "ceuta": "north_africa"},
              war=[("nasrid", "spain"), ("north_africa", "spain")])
    assert spaces(gv2) == []


# ── where a formation may go (2.4, 9.4, 13.1) ────────────────────────────────

def test_tunis_is_independent():
    # MOVE-7: "the independent space of Tunis" (21.8)
    gv = _gv(ctrl={})
    assert E.board(gv, 4).controller("tunis") == "tunis" and "tunis" in C.INDEPENDENT
    assert SG.besiegeable(gv, 4, "tunis", ["castile"])
    gv = _gv(_u("palermo", "aragon", 1), _ship("central_med", "spain"), _ship("tyrrhenian", "spain"), ctrl={"messina": "aragon"})
    assert not [w for w in _hard(gv, "palermo", "tunis", ["aragon"], turn=4) if "held by" in w or "at war" in w]


def test_ferdinands_red_side_does_not_command_castilians():
    # MOVE-9: 20.5
    red = [{"kind": "leader", "id": "ferdinand_aragon"}]
    assert "20.5" in C.formation_problem(_u("x", "castile", 6), red)
    assert C.formation_problem(_u("x", "castile", 4), red) is None
    assert C.formation_problem(_u("x", "aragon", 6), red) is None
    assert C.formation_problem(_u("x", "castile", 6), [{"kind": "leader", "id": "ferdinand"}]) is None


def test_not_where_one_enemy_besieges_another():
    # MOVE-14, the first exception of 13.1
    gv = _gv(_u("melilla", "north_africa", 1), _u("melilla", "castile", 2), _u("majjouja", "portugal", 2), ctrl={"majjouja": "portugal"},
             war=[("portugal", "north_africa"), ("portugal", "spain"), ("north_africa", "spain")])
    gv = SG.record(gv, "melilla", "spain", ["castile"], "muslim", ["north_africa"], 1, 0)
    assert any("one enemy besieges another" in w for w in _hard(gv, "majjouja", "melilla", ["portugal"]))
    free = dict(gv, tm_sieges={}, tm_markers=[m for m in gv["tm_markers"] if m.get("ctype") != "castile.inf.1"])
    assert not _hard(free, "majjouja", "melilla", ["portugal"])


def test_not_into_an_allys_fortress_with_his_allies_inside():
    # MOVE-14, the second one: Castile into Guarda, Portugal allied to it and to the French there
    gv = _gv(_u("guarda", "france", 1), _u("avila", "castile", 2), war=[("spain", "france")],
             allied=[("spain", "portugal"), ("portugal", "france")])
    assert any("ally of yours" in w for w in _hard(gv, "avila", "guarda", ["castile"]))


def test_the_besieged_are_refused_on_every_path():
    # MOVE-15: refused (the owner's ruling of 25 Dec 2026; a warning before), also when the enemy may answer
    gv = _gv(_u("villena", "beltranejos", 2), _u("villena", "castile", 3))
    gv = SG.record(gv, "villena", "spain", ["castile"], "portugal", ["beltranejos"], 1, 0)
    res = C.check(gv, 1, "villena", "guadalajara", E.picks_of(gv, "villena", ["beltranejos"]))
    assert C.BESIEGED in res["hard"]
    assert C.BESIEGED not in C.check(gv, 1, "villena", "guadalajara", E.picks_of(gv, "villena", ["castile"]))["hard"]


def test_tlemcen_is_not_there_before_turn_4():
    # MOVE-19: 2.4
    gv = _gv(_u("melilla", "north_africa", 2))
    picks = E.picks_of(gv, "melilla", ["north_africa"])
    assert "Turn 4" in _hard(gv, "melilla", "tlemcen", ["north_africa"])[0]
    assert "tlemcen" not in [t["to"] for t in C.targets(gv, 3, "melilla", picks)]
    assert "tlemcen" in [t["to"] for t in C.targets(gv, 4, "melilla", picks)]
    gv = _gv(_u("bone", "north_africa", 1), _u("mascara", "north_africa", 1), ctrl={"bone": "castile", "mascara": "castile"},
             war=[("north_africa", "spain")])
    assert not {"bone", "mascara"} & set(_control(gv, "muslim", 3))


def test_the_beltranejos_and_the_catalans_keep_to_their_spaces():
    # MOVE-21: 9.4
    gv = _gv(_u("villena", "beltranejos", 1), _u("calatayud", "catalonia", 1), _u("arevalo", "beltranejos", 1))
    assert any("9.4" in w for w in _hard(gv, "villena", "teruel", ["beltranejos"]))          # Aragonese
    assert not _hard(gv, "villena", "guadalajara", ["beltranejos"])                         # Castilian
    assert any("9.4" in w for w in _hard(gv, "calatayud", "guadalajara", ["catalonia"]))
    assert not _hard(gv, "calatayud", "teruel", ["catalonia"])
    # Portugal's home spaces, while they are its allies
    assert not _hard(gv, "arevalo", "guarda", ["beltranejos"])
    assert any("9.4" in w for w in _hard(dict(gv, peace_alcacovas=True), "arevalo", "guarda", ["beltranejos"]))
    # nor do they intercept there
    gv = _gv(_u("guadalajara", "castile", 1), _u("villena", "beltranejos", 2), ctrl={"calatayud": "castile"})
    assert not E.intercept_candidates(gv, 1, "calatayud", "teruel", ["castile"], "spain")


@pytest.mark.parametrize("power,frm,to,peace", [
    ("portugal", "vic", "barcelona", False), ("north_africa", "zaragoza", "lerida", False),
    ("france", "vitoria", "burgos", True), ("nasrid", "baza", "villena", True)])
def test_at_war_with_spain_they_may_attack_the_limited_powers(power, frm, to, peace):
    # MOVE-21: 9.4, with no war against the Beltranejos or Catalonia
    q = "beltranejos" if peace else "catalonia"
    main = {"north_africa": "north_africa", "nasrid": "nasrid"}.get(power, power)
    gv = _gv(_u(frm, power, 2), _u(to, q, 1), war=[(main, "spain")], peace_alcacovas=peace)
    assert not _hard(gv, frm, to, [power])
    assert E.defenders_in(gv, to, [power]).keys() == {q}
    assert SG.besiegeable(gv, 1, to, [power])
    calm = _gv(_u(frm, power, 2), _u(to, q, 1), peace=[(main, "spain")], peace_alcacovas=peace)
    assert _hard(calm, frm, to, [power])
    if peace:                                                          # before the Peace, they are Portugal's allies
        before = dict(gv, peace_alcacovas=False)
        assert not E.defenders_in(before, to, [power]) and not SG.besiegeable(before, 1, to, [power])
        assert bool(_hard(before, frm, to, [power])) == (power != "france")     # 9.2: France, Portugal's ally, may enter
    # the other way round, only in the limited power's own home spaces
    away = {"beltranejos": "segovia", "catalonia": "teruel"}[q]
    assert E.limited_war(gv, power, q, away) and not E.limited_war(gv, q, power, away)
    assert E.limited_war(gv, q, power, to)


def test_a_beaten_formation_binds_itself_and_no_other():
    # MOVE-16: 13.1
    gv = _impulse(_gv(_u("segovia", "castile", 5), _lead("segovia", "duke_alba") + _lead("segovia", "mendoza")), 1, "spain")
    gv["tm_impulse"] = IMP.mark_lost(gv["tm_impulse"], 1, "segovia", ["castile"], 1, ["mendoza"])
    some = [{"cls": "castile|inf|R", "n": 2}]
    chk = lambda extra=(): C.check(gv, 1, "segovia", "guadalajara", some + list(extra))["hard"]
    assert not chk() and not chk([{"item": {"kind": "leader", "id": "duke_alba"}}])
    assert any("lost a field battle" in w for w in chk([{"item": {"kind": "leader", "id": "mendoza"}}]))
    assert any("lost a field battle" in w for w in C.check(gv, 1, "segovia", "guadalajara", [{"cls": "castile|inf|R", "n": 5}])["hard"])


# ── the Morisco Uprising markers are unrest (20.1) ───────────────────────────

def test_the_uprising_markers_close_a_space_to_those_who_leave():
    # MOVE-24, BATTLE-20
    gv = _gv(_u("arevalo", "castile", 1))
    assert "segovia" in E.avoid_destinations(gv, 1, "arevalo", "guarda", "castile")
    assert "segovia" in SG.retreat_spaces(gv, 1, "arevalo", ["castile"])
    up = _gv(_u("arevalo", "castile", 1), _status("segovia", "moriscos_up", "piece"))
    assert "segovia" not in E.avoid_destinations(up, 1, "arevalo", "guarda", "castile")
    assert "segovia" not in SG.retreat_spaces(up, 1, "arevalo", ["castile"])
    # but not to the Nasrids
    up = _gv(_u("alhama", "nasrid", 1), _status("loja", "moriscos_up", "piece"))
    assert "loja" in SG.retreat_spaces(up, 1, "alhama", ["nasrid"])


# ── the defenders withdrew and are more (13.4) ───────────────────────────────

def _withdrew(gv, frm, to, powers, transport=False):
    port = Fake(gv)
    st = _walk(port, E.start(port, frm, to, E.picks_of(gv, frm, powers), by="t"), {"withdraw": ("withdraw", {})}, stop=("after_withdraw",))
    assert st["step"] == "after_withdraw"
    return port, st


def test_going_back_follows_the_retreat_rules():
    # MOVE-17, BATTLE-18: Arévalo is Castile's: no way back, the formation is lost
    gv = _gv(_u("arevalo", "portugal", 2), _lead("arevalo", "joao_ii"), _u("avila", "castile", 3), ctrl={"arevalo": "castile"})
    port, st = _withdrew(gv, "arevalo", "avila", ["portugal"])
    assert st["pending"]["back"] is False
    E.answer(port, "portugal", "back", {})
    assert "portugal" not in E.land_at(port._gv, "avila") and "portugal" not in E.land_at(port._gv, "arevalo")
    assert next(m for m in port._gv["tm_markers"] if m.get("id") == "joao_ii")["space"].startswith("dungeon.spain")
    assert "14.1" in port.logged("tm_engage_end")[-1]["result"]
    # from a space of its own it goes back
    gv = _gv(_u("guarda", "portugal", 2), _u("avila", "castile", 3))
    port, st = _withdrew(gv, "guarda", "avila", ["portugal"])
    assert st["pending"]["back"] is True
    E.answer(port, "portugal", "back", {})
    assert E.n_units(E.land_at(port._gv, "guarda")["portugal"]["units"]) == 2


def test_moving_on_names_the_next_space():
    gv = _gv(_u("guarda", "portugal", 2), _u("avila", "castile", 3))
    port, st = _withdrew(gv, "guarda", "avila", ["portugal"])
    onward = {x["to"]: x["cost"] for x in st["pending"]["onward"]}
    assert onward["segovia"] == 1 and set(onward) <= set(E.neighbours("avila"))
    for bad in ({}, {"to": "madrid"}, {"to": "lisbon"}):
        with pytest.raises(E.Refused, match="13.4"):
            E.answer(port, "portugal", "on", bad)
    assert E.answer(port, "portugal", "on", {"to": "segovia"})["step"] == "done"


# ── control (12.2) ───────────────────────────────────────────────────────────

def test_a_built_fortress_is_not_an_unfortified_space():
    # MOVE-6
    gv = _gv(_u("guadalajara", "portugal", 1), ctrl={"avila": "portugal", "segovia": "portugal"})
    assert "guadalajara" in _control(gv, "portugal")
    gv["tm_markers"] += _status("guadalajara", "fortress")
    assert "guadalajara" not in _control(gv, "portugal")


def test_portugal_takes_from_the_beltranejos_and_france_from_catalonia():
    # MOVE-12, POWERS-B-2: 12.2, 20.8
    gv = _gv(_u("tui", "portugal", 1))
    assert "tui" in _control(gv, "portugal")
    gv2, _r = A.execute(gv, 3, "portugal", "control", "tui")
    assert E.board(gv2, 3).controller("tui") == "portugal"
    for s in ("puigcerda", "vic", "ampurias"):
        gv = _gv(_u(s, "france", 1))
        assert E.board(gv, 3).controller(s) == "catalonia" and s in _control(gv, "france"), s
        gv2, _r = A.execute(gv, 3, "france", "control", s)
        assert E.board(gv2, 3).controller(s) == "france"
    # the Catalans alone gain nothing there, nor the Beltranejos in Tui
    assert "vic" not in _control(_gv(_u("vic", "catalonia", 1)), "france")
    assert "tui" not in _control(_gv(_u("tui", "beltranejos", 1)), "portugal")


def test_the_player_chooses_which_power_gains_control():
    # MOVE-13, POWERS-B-16: 12.2, 20.8
    gv = _gv(_u("jaca", "france", 1), _u("jaca", "catalonia", 1), _lead("jaca", "anjou"), war=[("spain", "france")])
    opt = _control(gv, "france")["jaca"]
    assert [p["value"] for p in opt["powers"]] == ["catalonia", "france"]
    with pytest.raises(A.Refused, match="Choose which power"):
        A.execute(gv, 3, "france", "control", "jaca")
    with pytest.raises(A.Refused):
        A.execute(gv, 3, "france", "control", "jaca", power="castile")
    for q in ("catalonia", "france"):
        gv2, rep = A.execute(gv, 3, "france", "control", "jaca", power=q)
        assert E.board(gv2, 3).controller("jaca") == q and D["powers"][q]["name"] in rep["where"]
    # Castile and Aragon are one Spain: nothing to choose
    gv = _gv(_u("santarem", "castile", 1), _u("santarem", "aragon", 1), ctrl={"lisbon": "castile", "castelo_branco": "castile", "avila": "castile",
                                                                              "plasencia": "castile"})
    opt = _control(gv, "spain")["santarem"]
    assert "powers" not in opt


def test_the_beltranejos_give_portugal_its_home_spaces_back():
    # MOVE-13: 9.4
    gv = _gv(_u("santarem", "beltranejos", 1), ctrl={"santarem": "castile"})
    gv2, _r = A.execute(gv, 3, "portugal", "control", "santarem")
    assert E.board(gv2, 3).controller("santarem") == "portugal"


def test_a_mixed_formation_that_takes_a_space_by_assault_chooses_the_marker():
    # POWERS-B-16: 20.8
    def taken():
        gv = _gv(_u("lerida", "france", 2), _u("lerida", "catalonia", 1), _lead("lerida", "anjou"), ctrl={"lerida": "aragon"}, war=[("spain", "france")])
        gv = SG.record(gv, "lerida", "france", ["catalonia", "france"], None, [], 1, 0)
        port = Fake(gv, dice=[6] * 5)
        port.impulses = lambda p: 1
        port.roll = lambda n, why: [6] * n if "attacker" in why else [1] * n
        st = AS.start(port, "lerida", E.picks_of(gv, "lerida", ["france", "catalonia"]), "france")
        return port, _walk(port, st, {}, stop=("a_control",))
    for q in ("catalonia", "france"):
        port, st = taken()
        assert st["step"] == "a_control" and st["waiting"] == ["france"] and len(st["pending"]["powers"]) == 2
        with pytest.raises(E.Refused):
            E.answer(port, "france", "control", {"power": "spain"})
        st = E.answer(port, "france", "control", {"power": q})
        assert E.board(port._gv, 1).controller("lerida") == q
        assert port.logged("tm_assault_result")[0]["control"] == D["powers"][q]["name"]


# ── the line of communication (12.1) ─────────────────────────────────────────

def test_the_loc_does_not_cross_a_closed_strait():
    # MOVE-10: Messina and Syracuse French, Palermo Spanish
    held = {s: "france" for s, sp in D["spaces"].items() if sp.get("ports") and "aragon" in (sp.get("home"), sp.get("home2")) and s != "palermo"}
    held.update({s: "france" for s, sp in D["spaces"].items() if s != "palermo" and {"castile", "aragon"} & {sp.get("home"), sp.get("home2")}})
    sea = [_ship(z, "spain") for z in ("tyrrhenian", "central_med")]
    port = next(s for s, sp in sorted(D["spaces"].items()) if sp.get("ports") == ["central_med"] and s != "tunis" and not sp.get("berber"))
    gv = _gv(*sea, ctrl=held)
    assert not C.strait_open(gv, 1, "tyrrhenian", "central_med", ["castile"])
    assert not AS.has_loc(gv, 1, ["castile"], port)
    gv = _gv(*sea, ctrl={**held, "messina": "aragon"})
    assert AS.has_loc(gv, 1, ["castile"], port)


def test_seville_is_no_port_for_the_loc_without_jerez():
    held = {s: "portugal" for s, sp in D["spaces"].items() if s != "seville" and {"castile", "aragon"} & {sp.get("home"), sp.get("home2")}}
    gv = _gv(_ship("cadiz", "spain"), ctrl=held)
    assert not AS.has_loc(gv, 1, ["castile"], "tangier")
    gv = _gv(_ship("cadiz", "spain"), ctrl={**held, "jerez": "castile"})
    assert AS.has_loc(gv, 1, ["castile"], "tangier")


def test_where_a_loc_starts():
    # MOVE-11: a home space with a fortress built there does; a Nasrid one that lost its home property does not
    held = {s: "castile" for s, sp in D["spaces"].items() if {"portugal", "beltranejos"} & {sp.get("home"), sp.get("home2")} and s != "braga"}
    gv = _gv(ctrl=held)
    assert not AS.has_loc(gv, 1, ["portugal"], "oporto")
    gv["tm_markers"] += _status("braga", "fortress")
    assert AS.has_loc(gv, 1, ["portugal"], "oporto")

    held = {s: "castile" for s, sp in D["spaces"].items() if {"nasrid", "north_africa"} & {sp.get("home"), sp.get("home2")} and s != "alhama"}
    gv = _gv(ctrl=held)
    assert AS.has_loc(gv, 1, ["nasrid"], "loja")
    gv["tm_markers"] += [{"kind": "control", "space": "alhama", "power": "nasrid", "shape": "hex", "lost": True}]
    assert not AS.has_loc(gv, 1, ["nasrid"], "loja")


# ── displacement (12.5) ──────────────────────────────────────────────────────

def test_displaced_units_go_to_a_space_of_their_own_power():
    # MOVE-28: Plasencia, next door, is the Beltranejos'
    from app.castle.games.tm import events as EV
    gv = _gv(_u("talavera", "portugal", 1))
    EV.displace(gv, 1, "talavera", ["portugal"])
    at = next(m["space"] for m in gv["tm_markers"] if m.get("ctype") == "portugal.inf.1")
    assert E.board(gv, 1).controller(at) == "portugal" and at != "plasencia"
    # with nothing of its own left, another power of the same player
    held = {s: "castile" for s, sp in D["spaces"].items() if sp.get("home") == "portugal" or E.board(gv, 1).controller(s) == "portugal"}
    gv = _gv(_u("talavera", "portugal", 1), ctrl=held)
    EV.displace(gv, 1, "talavera", ["portugal"])
    assert next(m["space"] for m in gv["tm_markers"] if m.get("ctype") == "portugal.inf.1") == "plasencia"


# ── the routes ───────────────────────────────────────────────────────────────

def _game(new_game, db, power, gv, cp):
    from app.castle import models as cm
    from tests.conftest import tm_headlines_over
    gid = new_game("tm")["id"]
    tm_headlines_over(db, gid)
    game = db.query(cm.CastleGame).get(gid)
    game.game_variables = dict(game.game_variables, tm_markers=gv["tm_markers"])
    de.tm_impulse_note(db, game, next(p for p in game.players if p.faction == power), "ops", None, "t", cp=cp)
    db.commit()
    return gid


def _vars(admin_api, gid):
    return admin_api("GET", f"/games/{gid}").json()["game_variables"]


def _cp(gv):
    return sum(x.get("cp") or 0 for e in gv["tm_impulse"]["log"] for x in e.get("spent") or [])


def _as(player_api, power):
    return player_api(f"p{FACTIONS['tm'].index(power) + 1}")


@pytest.mark.parametrize("cp", [1, 2])
def test_the_formation_moves_on_for_its_cp(new_game, admin_api, player_api, db, cp):
    # MOVE-17: 13.4, "may spend 1 CP ... to continue movement into an adjacent space"
    gid = _game(new_game, db, "portugal", _gv(_u("guarda", "portugal", 2), _u("avila", "castile", 3)), cp)
    pt, sp = _as(player_api, "portugal"), _as(player_api, "spain")
    r = pt("POST", f"/games/{gid}/tm/move", json={"from": "guarda", "to": "avila", "picks": [{"cls": "portugal|inf|R", "n": 2}]},
           params={"faction": "portugal"}).json()["engagement"]
    for _ in range(12):
        gv = _vars(admin_api, gid)
        st = E.state(gv) or {}
        if st.get("step") == "after_withdraw":
            break
        ask = (st.get("pending") or {}).get("ask")
        sp("POST", f"/games/{gid}/tm/engagement", params={"faction": "spain"},
           json={"action": "withdraw" if ask == "withdraw" or st["step"] == "withdraw_ask" else "decline" if ask in ("avoid", "intercept") else "pass"})
    assert st["step"] == "after_withdraw" and _cp(gv) == 1, r
    on = pt("POST", f"/games/{gid}/tm/engagement", json={"action": "on", "data": {"to": "segovia"}}, params={"faction": "portugal"}, ok=False)
    after = _vars(admin_api, gid)
    if cp == 1:                                       # no CP left: nothing changes, it still has to choose
        assert on.status_code == 400 and "left" in on.json()["detail"]
        assert E.state(after)["step"] == "after_withdraw" and "portugal" in E.land_at(after, "avila")
        pt("POST", f"/games/{gid}/tm/engagement", json={"action": "back"}, params={"faction": "portugal"})
        assert "portugal" in E.land_at(_vars(admin_api, gid), "guarda")
    else:
        st = E.state(after)                           # a new move, that those in Ávila may intercept
        assert on.status_code == 200 and (st["from"], st["to"]) == ("avila", "segovia") and _cp(after) == 2


def test_a_formation_lost_to_the_plague_paid_its_move(new_game, admin_api, player_api, db, monkeypatch):
    # MOVE-26: 13.1 step 3
    gid = _game(new_game, db, "spain", _gv(_u("segovia", "castile", 1), _status("segovia", "plague")), 3)
    monkeypatch.setattr(de, "rng_for", lambda db, game: type("R", (), {"die": lambda self, sides=6, *, why="": 1})())
    r = _as(player_api, "spain")("POST", f"/games/{gid}/tm/move", params={"faction": "spain"},
                                 json={"from": "segovia", "to": "guadalajara", "picks": [{"cls": "castile|inf|R", "n": 1}]}).json()
    assert "nobody left to move" in r["text"]
    assert _cp(_vars(admin_api, gid)) == 1


def test_the_control_route_takes_the_power_chosen(new_game, admin_api, player_api, db):
    # MOVE-13
    gv = _gv(_u("jaca", "france", 1), _u("jaca", "catalonia", 1), war=[("spain", "france")])
    gid = _game(new_game, db, "france", gv, 3)
    fr = _as(player_api, "france")
    body = {"action": "control", "choice": "jaca"}
    no = fr("POST", f"/games/{gid}/tm/actions", json=body, params={"faction": "france"}, ok=False)
    assert no.status_code == 400 and "Choose which power" in no.json()["detail"]
    fr("POST", f"/games/{gid}/tm/actions", json={**body, "power": "catalonia"}, params={"faction": "france"})
    assert E.board(_vars(admin_api, gid), 1).controller("jaca") == "catalonia"

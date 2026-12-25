"""TM: the audit findings on field battle, siege and assault (the printed rulebook,
14 to 15.3 and 5.3), one test or more for each, on the real map with fixed dice."""
import copy

import pytest

from app.castle.games.tm import assault as A
from app.castle.games.tm import battle as B
from app.castle.games.tm import diplomacy as DIP
from app.castle.games.tm import engagement as E
from app.castle.games.tm import movecheck as MC
from app.castle.games.tm import sieges as SG
from tests.test_rules_tm_battle import _own, _units
from tests.test_rules_tm_engagement import D, Fake, _board, _find, _walk

INF = "castile|inf|R"


def _lead(gv, lid, sid):
    gv["tm_markers"].append({"kind": "leader", "space": sid, "id": lid})
    return gv


def _where(port_or_gv, lid):
    gv = port_or_gv if isinstance(port_or_gv, dict) else port_or_gv._gv
    return next((m["space"] for m in gv["tm_markers"] if m.get("kind") == "leader" and m.get("id") == lid), None)


def _add(gv, sid, ctype, n, face="R"):
    for _ in range(n):
        gv["tm_markers"].append({"kind": "unit", "space": sid, "ctype": ctype, "v": 1, **({"face": face} if ".inf." in ctype else {})})
    return gv


def _run(gv, frm, to, powers, dice, answers=None, stop=(), hands=None, **kw):
    port = Fake(gv, dice=dice, hands=hands)
    st = E.start(port, frm, to, E.picks_of(gv, frm, powers), by="t", **kw)

    def losses(s):
        lo = s["loss_queue"][0]
        return "losses", {"picks": B.loss_options(port._gv, lo["space"], lo["powers"], lo["n"], lo["first_cav"],
                                                  lo.get("half", True), lo.get("split", False), lo.get("all_cav", False))[0]}
    return port, _walk(port, st, dict({"losses": losses}, **(answers or {})), stop=("battle",) + tuple(stop))


# ── BATTLE-2: a garrison nobody plays that lost, with more than four units left ──

def _milan(dice=(6, 6)):
    gv = _board()
    gv["tm_markers"] += [copy.deepcopy(m) for m in D["initial"] if m.get("space") == "milan" and m.get("kind") == "unit"]
    n = E.n_units(E.land_at(gv, "milan")["independent"]["units"])
    _add(_own(gv, "turin", "france"), "turin", "france.inf.1", 8)
    return gv, n, list(dice) + [1] * 40


def test_battle2_independents_with_more_than_four_units_keep_four_inside_and_lose_the_rest():
    gv, n, dice = _milan()
    assert n - 2 > 4
    port, st = _run(gv, "turin", "milan", ["france"], dice)
    assert st["step"] == "done" and not st.get("waiting")
    assert _units(port, "milan", "independent") == 4 and _units(port, "milan", "france") == 8
    assert port._gv["tm_sieges"]["milan"]["besieger"] == "france"
    # nowhere else: the rest did not retreat
    assert sum(E.n_units(f["units"]) for s in D["spaces"] for q, f in E.land_at(port._gv, s).items() if q == "independent") == 4


def _stuck():
    """The state such a battle was left in by the server of before."""
    gv, n, dice = _milan()
    port = Fake(gv, dice=dice)
    keep = E._stand_in
    E._stand_in = lambda *a: None
    try:
        st = _walk(port, E.start(port, "turin", "milan", E.picks_of(gv, "turin", ["france"]), by="t"), {}, stop=("battle", "b_retreat_ask"))
    finally:
        E._stand_in = keep
    assert st["step"] == "b_retreat_ask" and st["waiting"] == [None] and st["pending"]["destinations"]
    st["pending"].pop("leaders_in", None)
    port._gv["tm_engagement"] = st
    return port


def test_battle2_a_saved_battle_already_stuck_goes_on():
    port = _stuck()
    assert "None" not in E.busy_text(port._gv["tm_engagement"])          # it was a server error
    st = E.answer(port, None, "resume", {})
    assert st["step"] == "done" and _units(port, "milan", "independent") == 4


def test_battle2_the_button_works_by_the_routes(new_game, player_api, db):
    from app.castle import models as cm
    from tests.conftest import FACTIONS
    gid = new_game("tm")["id"]
    game = db.get(cm.CastleGame, gid)
    game.game_variables = dict(game.game_variables or {}, **_stuck()._gv)
    db.commit()
    france = player_api(f"p{FACTIONS['tm'].index('france') + 1}")
    picks = E.picks_of(_board(portugal=[("trujillo", 1, None)]), "trujillo", ["portugal"])
    busy = france("POST", f"/games/{gid}/tm/move", json={"from": "turin", "to": "genoa", "picks": picks},
                  params={"faction": "france"}, ok=False)
    assert busy.status_code in (403, 409)                                # not a server error
    r = france("POST", f"/games/{gid}/tm/engagement", json={"action": "resume"}).json()
    assert r["engagement"]["step"] == "done"


def test_battle2_resume_never_answers_for_a_player():
    frm, to, _s, _o = _find("simple")
    port, st = _run(_board(portugal=[(frm, 2, None)], castile=[(to, 2, None)]), frm, to, ["portugal"], [], stop=("avoid",))
    with pytest.raises(E.Refused):
        E.answer(port, "france", "resume", {})


# ── BATTLE-3, BATTLE-10, BATTLE-6: leaders of a side with no unit left ──

def test_battle3_the_leaders_of_a_winner_without_units_are_captured_too():
    frm, to, _s, _o = _find("simple")
    gv = _lead(_own(_board(portugal=[(frm, 1, None)], castile=[(to, 5, None)]), frm, "portugal"), "joao_ii", frm)
    br = int(D["leaders"]["joao_ii"].get("battle") or 0)
    port, st = _run(gv, frm, to, ["portugal"], [6] * (1 + br) + [6] + [1] * 5)
    assert st["step"] == "done" and port.logged("tm_battle_result")[0]["winner"] == "att"
    assert _units(port, to, "portugal") == 0 and _where(port, "joao_ii") == "dungeon.spain"


def test_battle10_the_pursuit_that_takes_the_last_unit_captures_the_leaders():
    frm, to, _s, _o = _find("simple")
    gv = _own(_board(portugal=[(frm, 3, "portugal.cav.2-1"), (frm, 2, None)], castile=[(to, 2, None)]), frm, "portugal")
    _lead(gv, "isabella", to)
    br = int(D["leaders"]["isabella"].get("battle") or 0)
    port, st = _run(gv, frm, to, ["portugal"], [6, 1, 1, 1, 1] + [1] * (3 + br) + [6] * 5, hands={"portugal": ["TM-050"]},
                    answers={"b_pursuit": lambda s: ("card", {"nid": "TM-050"}) if s["waiting"][0] == "portugal" else ("pass", {})})
    assert st["step"] == "done" and _units(port, to, "castile") == 0
    assert _where(port, "isabella") == "dungeon.portugal"


@pytest.mark.parametrize("lid", ["bencomo", "maximilian", "borgia"])
def test_battle6_three_leaders_are_removed_when_captured(lid):
    frm, to, _s, _o = _find("simple")
    gv = E.capture(_lead(_board(), lid, to), [lid], "france")
    assert _where(gv, lid) is None                                      # 14 step 9: "simply removed from the board"
    assert (gv.get("tm_vp") or {}).get("store", {}).get("france")       # the first capture still gives its VP
    assert _where(E.capture(_lead(_board(), lid, to), [lid], None), lid) == "turn_track"


# ── BATTLE-4: the army leaders choose to go inside or to leave ──

def _beaten_fort(n_def=6, answers=None, dice=None, lead="isabella"):
    frm, to, _s, _o = _find("fortified")
    gv = _lead(_own(_board(portugal=[(frm, 8, None)], castile=[(to, n_def, None)]), frm, "portugal"), lead, to)
    port, st = _run(gv, frm, to, ["portugal"], dice or [6, 1, 1, 1, 1, 1, 1, 1] + [1] * 20, stop=("b_retreat_ask",))
    assert st["step"] == "b_retreat_ask" and st["pending"]["leaders_in"]
    return port, st, frm, to


def test_battle4_a_leader_may_leave_with_the_units_outside():
    port, st, frm, to = _beaten_fort()
    dest = st["pending"]["destinations"][0]
    E.answer(port, "spain", "retreat", {"to": dest, "inside": [{"cls": INF, "n": 2}], "leaders": []})
    assert _units(port, to, "castile") == 2 and _where(port, "isabella") == dest


def test_battle4_a_leader_may_go_inside_alone_and_is_besieged():
    port, st, frm, to = _beaten_fort()
    dest = st["pending"]["destinations"][0]
    st = E.answer(port, "spain", "retreat", {"to": dest, "inside": [], "leaders": ["isabella"]})
    assert st["step"] == "done" and _where(port, "isabella") == to and _units(port, to, "castile") == 0
    assert port._gv["tm_sieges"][to]["besieger"] == "portugal" and "pending_check" not in port._gv["tm_sieges"][to]
    assert SG.check(copy.deepcopy(port._gv), 1)[1] == []                # and the siege holds
    assert "Isabella" in port.logged("tm_battle_retreat")[0]["inside"]


def test_battle4_an_answer_that_names_no_leader_works_as_before():
    port, st, frm, to = _beaten_fort()
    dest = st["pending"]["destinations"][0]
    E.answer(port, "spain", "retreat", {"to": dest, "inside": [{"cls": INF, "n": 2}]})
    assert _where(port, "isabella") == to
    port, st, frm, to = _beaten_fort()
    E.answer(port, "spain", "retreat", {"to": dest, "inside": []})
    assert _where(port, "isabella") == dest
    port, st, frm, to = _beaten_fort()
    with pytest.raises(E.Refused):                                      # not a leader there
        E.answer(port, "spain", "retreat", {"to": dest, "inside": [], "leaders": ["joao_ii"]})


# ── BATTLE-24: two owners among the losers ──

def _two_owners(n_castile=3, n_france=3, dice=None):
    frm, to, _s, _o = _find("fortified")
    gv = _own(_board(portugal=[(frm, 9, None)], castile=[(to, n_castile, None)]), frm, "portugal")
    _add(gv, to, "france.inf.1", n_france)
    DIP._set_relation(gv, "spain", "france", "allied")
    DIP._set_relation(gv, "portugal", "france", "war")
    port, st = _run(gv, frm, to, ["portugal"], dice or [6, 1, 1, 1, 1, 1, 1, 1, 1] + [1] * 20, stop=("b_retreat_ask",))
    return port, st, to


def test_battle24_each_owner_decides_their_own_retreat():
    port, st, to = _two_owners()
    assert st["step"] == "b_retreat_ask" and st["waiting"] == ["spain"]
    assert {p["cls"].split("|")[0] for p in st["pending"]["avail"]} == {"castile"} and st["pending"]["inside_max"] == 4
    left = _units(port, to, "france"), _units(port, to, "castile")
    dest = st["pending"]["destinations"][0]
    with pytest.raises(E.Refused):
        E.answer(port, "spain", "retreat", {"to": dest, "inside": [{"cls": "france|inf|R", "n": 1}]})
    st = E.answer(port, "spain", "retreat", {"to": dest, "inside": [{"cls": INF, "n": 1}], "leaders": []})
    assert st["waiting"] == ["france"] and st["pending"]["inside_max"] == 3
    assert st["pending"]["destinations"] == [dest]                      # the units outside leave as one stack
    with pytest.raises(E.Refused):
        E.answer(port, "spain", "retreat", {"to": dest, "inside": []})
    st = E.answer(port, "france", "retreat", {"to": dest, "inside": [{"cls": "france|inf|R", "n": 2}], "leaders": []})
    assert st["step"] == "done"
    assert (_units(port, to, "castile"), _units(port, to, "france")) == (1, 2)
    assert (_units(port, dest, "castile"), _units(port, dest, "france")) == (left[1] - 1, left[0] - 2)
    assert set(port._gv["tm_sieges"][to]["def_powers"]) == {"castile", "france"}


def test_battle24_a_question_already_open_to_one_owner_still_works():
    port, st, to = _two_owners()
    st["battle"].pop("retreat")                                         # as saved by the server of before
    st["pending"] = {"ask": "retreat", "destinations": st["pending"]["destinations"], "inside_max": 4,
                     "avail": E.picks_of(port._gv, to, ["castile", "france"])}
    port._gv["tm_engagement"] = st
    st = E.answer(port, "spain", "retreat", {"to": st["pending"]["destinations"][0],
                                             "inside": [{"cls": INF, "n": 1}, {"cls": "france|inf|R", "n": 1}]})
    assert st["step"] == "done" and (_units(port, to, "castile"), _units(port, to, "france")) == (1, 1)


# ── BATTLE-7: siege artillery beyond the infantry (5.3) ──

ART = "france.art.2-1"


def _guns(sid, art, inf):
    gv = _own(_board(), sid, "france")
    return _add(_add(gv, sid, "france.inf.1", inf), sid, ART, art)


def test_battle7_excess_artillery_rolls_no_dice_in_an_assault():
    _f, to, _s, _o = _find("fortified")
    gv = _guns(to, 4, 1)
    f = A.counts(gv, to, E.picks_of(gv, to, ["france"]), ["france"])
    assert A.attacker_dice(f, False, []) - A.attacker_dice(dict(f, art=1), False, []) == 0
    assert A.attacker_dice(f, True, []) - A.attacker_dice(dict(f, art=0), True, []) == 1


def test_battle7_excess_artillery_does_not_move():
    frm, to, _s, _o = _find("simple")
    gv = _guns(frm, 2, 1)
    picks = E.picks_of(gv, frm, ["france"])
    hard = MC.check(gv, 1, frm, to, picks)["hard"]
    assert any("siege artillery" in w and "(5.3)" in w for w in hard)
    fine = [dict(p, n=1) for p in picks]
    assert not any("siege artillery" in w for w in MC.check(gv, 1, frm, to, fine)["hard"])


def test_battle7_a_forced_retreat_leaves_the_excess_behind_eliminated():
    frm, to, _s, _o = _find("simple")
    gv = _guns(frm, 2, 2)
    _add(gv, to, "castile.inf.1", 6)
    DIP._set_relation(gv, "spain", "france", "war")
    port, st = _run(gv, frm, to, ["france"], [1, 1] + [6] + [1] * 20,
                    answers={"losses": ("losses", {"picks": [{"cls": "france|inf|R", "n": 1}]})})
    here = {p["cls"].split("|")[1]: p["n"] for p in E.picks_of(port._gv, frm, ["france"])}
    assert st["step"] == "done" and here == {"inf": 1, "art": 1}
    assert port.logged("tm_battle_retreat")[0]["artillery_eliminated"] == 1


# ── BATTLE-8, BATTLE-9: a beaten relief force ──

def _sea_relief(def_hits):
    gv = _board(portugal=[("lisbon", 3, None), ("gibraltar", 1, None)], castile=[("gibraltar", 4, None)])
    _lead(_own(gv, "gibraltar", "portugal"), "joao_ii", "lisbon")
    gv = SG.record(gv, "gibraltar", "spain", ["castile"], "portugal", ["portugal"], 1, 0)
    br = int(D["leaders"]["joao_ii"].get("battle") or 0)
    return _run(gv, "lisbon", "gibraltar", ["portugal"], [1] * (4 + br) + [6] * def_hits + [1] * 8, transport=True,
                answers={"relief": ("relief", {})}, stop=("b_retreat_ask",))


def test_battle8_a_relief_force_from_the_sea_does_not_go_back_to_its_port():
    port, st = _sea_relief(1)                                           # fewer hits: beaten
    assert st["step"] == "done" and _units(port, "lisbon", "portugal") == 0
    assert _units(port, "gibraltar", "portugal") <= 1 and _where(port, "joao_ii") == "dungeon.spain"
    port, st = _sea_relief(0)                                           # equal hits: inside, or lost
    assert st["step"] == "b_retreat_ask" and st["pending"]["destinations"] == []


def test_battle9_the_units_of_another_power_inside_take_places_too():
    frm, to, _s, _o = _find("fortified")
    gv = _own(_own(_board(castile=[(to, 5, None)]), to, "france"), frm, "portugal")
    _add(_add(gv, to, "france.inf.1", 3), frm, "portugal.inf.1", 4)
    DIP._set_relation(gv, "portugal", "france", "allied")
    DIP._set_relation(gv, "spain", "portugal", "war")
    DIP._set_relation(gv, "spain", "france", "war")
    gv = SG.record(gv, to, "spain", ["castile"], "france", ["france"], 1, 0)
    port, st = _run(gv, frm, to, ["portugal"], [6, 1, 1, 1] + [6] + [1] * 10, stop=("b_retreat_ask",))
    assert st["pending"]["inside_max"] == 1


# ── BATTLE-11: who takes the leaders of a broken siege ──

def _surrounded(besiegers, inside, siege_defender):
    _f, to, _s, _o = _find("fortified")
    gv = _board(portugal=[(to, besiegers, None)], castile=[(to, inside, None)] + [(s, 1, None) for s in E.neighbours(to)])
    for s in E.neighbours(to):
        _own(gv, s, "castile")
    _lead(gv, "joao_ii", to)
    return SG.record(gv, to, "portugal", ["portugal"], siege_defender, ["castile"] if siege_defender else [], 1, 0), to


def test_battle11_a_garrison_that_came_later_captures_the_leaders():
    gv, to = _surrounded(2, 3, None)                                    # begun against an empty fortress
    new, ev = SG.check(gv, 1)
    assert ev and _where(new, "joao_ii") == "dungeon.spain"


def test_battle11_leaders_of_a_siege_broken_by_the_battle():
    frm, to, _s, _o = _find("fortified")
    gv = _board(portugal=[(frm, 3, None)], castile=[(to, 5, None)])
    _lead(gv, "joao_ii", frm)
    for s in E.neighbours(to):
        _own(gv, s, "castile")
    br = int(D["leaders"]["joao_ii"].get("battle") or 0)
    port, st = _run(gv, frm, to, ["portugal"], [6] * 3 + [1] * br + [6, 6] + [1] * 10, stop=("b_retreat_ask", "b_break_ask"))
    assert st["step"] == "b_retreat_ask"
    st = E.answer(port, "spain", "retreat", {"to": (st["pending"]["destinations"] or [None])[0], "inside": [{"cls": INF, "n": 2}]})
    if st["step"] == "b_break_ask":
        assert not st["pending"]["destinations"]
        st = E.answer(port, "portugal", "break", {"to": None})
    assert st["step"] == "done" and _units(port, to, "portugal") == 0 and _where(port, "joao_ii") == "dungeon.spain"


# ── BATTLE-15: a naval leader in a port taken with nobody inside ──

def test_battle15_the_naval_leader_leaves_a_port_without_a_garrison():
    gv = _lead(_own(_board(portugal=[("gibraltar", 3, None)]), "gibraltar", "aragon"), "bernat", "gibraltar")
    gv["tm_markers"].append({"kind": "unit", "space": "gibraltar", "ctype": "spain.ns", "v": 1, "face": "S"})
    gv = SG.record(gv, "gibraltar", "portugal", ["portugal"], None, [], 1, 0)
    port = Fake(gv, dice=[6] * 3 + [1] * 6)
    port.impulses = lambda p: 3
    st = _walk(port, A.start(port, "gibraltar", E.picks_of(gv, "gibraltar", ["portugal"]), "portugal"), {}, stop=("battle",))
    assert port.logged("tm_assault_result")[0]["success"] and st["step"] == "done"
    assert _where(port, "bernat") == "turn_track"


# ── BATTLE-17: both sides wiped out after a charge ──

def test_battle17_the_unit_kept_is_not_a_cavalry_unit_that_charged():
    cls = [("portugal|cav|", 2, "cav"), ("portugal|inf|R", 1, "reg")]
    assert B.loss_problem(cls, 2, True, {"portugal|cav|": 1, "portugal|inf|R": 1}, all_cav=True)
    assert B.loss_problem(cls, 2, True, {"portugal|cav|": 2}, all_cav=True) is None
    assert B.loss_problem(cls, 2, True, {"portugal|cav|": 1, "portugal|inf|R": 1}) is None      # an ordinary loss
    only = [("portugal|cav|", 3, "cav")]
    assert B.loss_problem(only, 2, True, {"portugal|cav|": 2}, all_cav=True) is None            # "unless they were the only unit"


def test_battle17_in_a_battle():
    frm, to, _s, _o = _find("simple")
    gv = _own(_board(portugal=[(frm, 2, "portugal.cav.2-1"), (frm, 1, None)], castile=[(to, 2, None)]), frm, "portugal")
    port, st = _run(gv, frm, to, ["portugal"], [6] * 4 + [6, 6, 6], answers={"charge": ("charge", {})}, stop=("b_losses",))
    # more dice: one of the three stays, and there is only one legal choice, the server's
    assert st["step"] == "done" and [p["cls"] for p in E.picks_of(port._gv, to, ["portugal"])] == ["portugal|inf|R"]


# ── BATTLE-19: the losses of a battle with relief forces ──

def test_battle19_a_surprise_attack_on_a_relief_battle_has_no_half_rule():
    frm, to, _s, _o = _find("fortified")
    gv = _own(_own(_board(portugal=[(frm, 2, None), (to, 1, None)], castile=[(to, 2, None)]), frm, "portugal"), to, "portugal")
    _add(gv, to, "castile.inf.1", 3, face="M")
    gv = SG.record(gv, to, "spain", ["castile"], "portugal", ["portugal"], 1, 0)
    port, st = _run(gv, frm, to, ["portugal"], [6, 6, 1], hands={"portugal": ["TM-046"]}, stop=("b_losses",),
                    answers={"relief": ("relief", {}),
                             "combat": lambda s: ("card", {"nid": "TM-046"}) if s["pending"]["side"] == "att"
                             and not s["battle"]["cards"]["att"] else ("done", {})})
    assert st["step"] == "b_losses" and st["loss_queue"][0]["half"] is False
    assert not any("half" in r for r in st["pending"]["rules"])

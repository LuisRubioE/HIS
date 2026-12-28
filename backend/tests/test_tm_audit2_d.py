"""TM: the second audit's findings on land movement, interception, battle, siege and assault
(the printed rulebook, 11.1 to 15.3, and the cards played in them), one test or more for each."""
import copy

import pytest

from app.castle import deck_engine as de
from app.castle.games.tm import alcacovas as ALC
from app.castle.games.tm import assault as A
from app.castle.games.tm import battle as B
from app.castle.games.tm import engagement as E
from app.castle.games.tm import holy_war as HW
from app.castle.games.tm import impulses as IMP
from app.castle.games.tm import movecheck as MC
from app.castle.games.tm import naval as N
from app.castle.games.tm import sieges as SG
from app.castle.games.tm import windows as W
from tests.test_rules_tm_assault import _besieged, _port_siege, _start
from tests.test_rules_tm_engagement import D, Fake, _board, _find, _walk
from tests.test_tm_audit_battle import _add, _own, _run, _where, _lead as _put_lead
from tests.test_tm_audit_move import _as, _game, _gv, _impulse, _lead, _ship, _u, _vars

PT, CA = "portugal|inf|R", "castile|inf|R"


def _n(gv, sid, power):
    f = E.land_at(getattr(gv, "_gv", gv), sid).get(power)
    return E.n_units(f["units"]) if f else 0


def _picks(*xs):
    return [{"cls": c, "n": n} if isinstance(n, int) else {"item": {"kind": "leader", "id": c}} for c, n in xs]


# ── RULC-1: a leader left alone by the units that avoid battle (13.3) ─────────

def test_rulc1_a_leader_left_alone_is_captured_and_not_asked():
    gv = _gv(_u("talavera", "castile", 3), _u("trujillo", "portugal", 2), _lead("trujillo", "joao_ii"), ctrl={"trujillo": "portugal"})
    port = Fake(gv, dice=[6, 6])
    st = E.start(port, "talavera", "trujillo", E.picks_of(gv, "talavera", ["castile"]), by="t")
    asked = []

    def avoid(s):
        asked.append(s["pending"])
        return "avoid", {"to": s["pending"]["destinations"][0], "picks": [{"cls": PT, "n": 2}]}
    st = _walk(port, st, {"avoid": avoid})
    assert st["step"] == "done" and len(asked) == 1
    assert _where(port, "joao_ii") == "dungeon.spain"
    assert port.logged("tm_battle_capture")[0]["captor"] == "spain"
    assert any(x.get("type") == E.VP_CAPTIVE["spain"] for x in port._gv["tm_vp"]["store"]["spain"])


# ── RULC-2: the controller defends an empty fortress (15.1 step 4) ───────────

def test_rulc2_the_controller_plays_his_cards_with_nobody_inside():
    gv, to = _besieged(n_out=2, n_in=0)
    port, st = _start(gv, to, dice=[6, 6] + [1] * 5, hands={"spain": ["TM-044"]})
    assert st["battle"]["def"] == {"players": ["spain"], "powers": []}
    st = _walk(port, st, {"combat": lambda s: ("done", {})}, stop=("a_cdef",))
    assert st["step"] == "a_cdef" and st["waiting"] == ["spain"]


def test_rulc2_the_alhambra_for_an_empty_nasrid_fortress():
    gv = _gv(_u("malaga", "castile", 3), ctrl={"malaga": "nasrid"}, war=[("nasrid", "spain")])
    gv = SG.record(gv, "malaga", "spain", ["castile"], "muslim", [], 1, 0)
    port = Fake(gv, dice=[6] * 3 + [1] * 4, hands={"muslim": ["TM-001"]})
    port.impulses = lambda p: 1
    st = _walk(port, A.start(port, "malaga", E.picks_of(gv, "malaga", ["castile"]), "spain"), {}, stop=("a_alhambra",))
    assert "TM-001" in st["pending"]["cards"] and "TM-001" in W.may_answer(st, "muslim")


# ── EV3-3: Torrential Rains does not stop the immediate assaults of a card ────

def test_ev3_3_no_rains_window_before_a_card_s_assault():
    gv, to = _besieged(impulse=1)
    port = Fake(gv, dice=[1] * 9, hands={"portugal": ["TM-052"], "spain": ["TM-059"]})
    port.impulses = lambda p: 1
    assert A.start(port, to, [], "portugal", card="TM-052")["step"] == "a_resp"
    port = Fake(gv, hands={"spain": ["TM-059"]})
    port.impulses = lambda p: 2
    assert A.start(port, to, E.picks_of(gv, to, ["portugal"]), "portugal")["step"] == "a_rains"    # an action: it does


# ── EV3-4: Leadership rolls again only the dice that did not hit ──────────────

def test_ev3_4_a_4_that_hit_is_not_a_miss():
    assert B.missed([4, 4, 1], {"src": 2, "min": 5}) == 2             # two dice from regulars: a 4 counted as a hit
    assert B.missed([5, 6, 1], {"src": 0, "min": 6}) == 2             # Favorable Terrain: a 5 missed
    gv, to = _besieged(n_out=4, n_in=2)
    port, st = _start(gv, to, dice=[1, 1] + [4, 4, 1] + [1], hands={"spain": ["TM-051"]})
    st = _walk(port, st, {}, stop=("a_after",))
    assert st["battle"]["roll"]["def"]["hits"] == 1
    port.dice = [6] * 9
    st = E.answer(port, "spain", "card", {"nid": "TM-051", "option": "reroll"})
    assert len(port.dice) == 9 - 2 - (len(st["battle"]["roll"]["def"]["dice"]) - 3)       # the 4 that hit stays


# ── EV3-5: after a Surprise Attack, Leadership before the opponent's roll ─────

def test_ev3_5_leadership_of_the_surprise_side_before_the_other_rolls():
    frm, to, side, other = _find()
    gv = _own(_board(portugal=[(frm, 3, None)], castile=[(to, 3, None)]), frm, "portugal")
    port, st = _run(gv, frm, to, ["portugal"], [1, 1, 1], hands={"portugal": ["TM-046", "TM-051"], "spain": ["TM-051"]},
                    answers={"combat": lambda s: ("card", {"nid": "TM-046"}) if s["pending"]["side"] == "att"
                             and not s["battle"]["cards"]["att"] else ("done", {})}, stop=("b_after",))
    assert st["step"] == "b_after" and st["waiting"] == ["portugal"] and "def" not in st["battle"]["roll"]
    port.dice = [6, 6, 1] + [1, 1, 1, 1]
    st = E.answer(port, "portugal", "card", {"nid": "TM-051", "option": "reroll"})
    while st["step"] in ("b_after", "b_losses") and st["waiting"] != ["spain"] or st["step"] == "b_losses":
        st = E.answer(port, st["waiting"][0], *(("losses", {"picks": [{"cls": CA, "n": 2}]}) if st["step"] == "b_losses" else ("pass", {})))
    assert len(port.logged("tm_battle_roll")[0]["defender"]["dice"]) == 2                 # one unit left of three, and the defender's
    assert st["step"] == "b_after" and st["waiting"] == ["spain"]                         # only the other side now


def test_ev3_5_in_an_assault_too():
    gv, to = _besieged(n_out=4, n_in=1)
    port, st = _start(gv, to, dice=[1, 1], hands={"portugal": ["TM-046", "TM-051", "TM-052"]})
    st = _walk(port, st, {"combat": lambda s: ("card", {"nid": "TM-046"}) if s["pending"]["side"] == "att"
                          and not s["battle"]["cards"]["att"] else ("done", {})}, stop=("a_after",))
    assert st["pending"]["first"] and st["waiting"] == ["portugal"] and "def" not in st["battle"]["roll"]
    port.dice = [1] * 4
    st = E.answer(port, "portugal", "pass", {})
    assert st["step"] == "a_after" and st["battle"]["roll"]["def"]["dice"]
    assert "TM-051" not in W.may_answer(st, "portugal") and "TM-052" in W.may_answer(st, "portugal")
    with pytest.raises(E.Refused, match="before the opponent rolls"):
        E.answer(port, "portugal", "card", {"nid": "TM-051", "option": "reroll"})


# ── EV3-6: a siege broken by a card before the dice (15.3) ────────────────────

def test_ev3_6_no_assault_once_those_inside_are_as_many():
    gv, to = _besieged(n_out=3, n_in=1)
    port, st = _start(gv, to, dice=[], hands={"spain": ["TM-061"]})
    port.turn = lambda: 1
    st = _walk(port, st, {}, stop=("a_resp",))
    gv = _add(port.gv(), to, "castile.inf.1", 2)                      # what the militia added inside would do
    port.save_gv(gv)
    st = _walk(port, st, {})
    assert st["step"] == "done" and not port.logged("tm_assault_roll")
    assert "broken" in port.logged("tm_engage_end")[-1]["result"]


# ── EV3-7: the militia added by the attacker join the formation (15.1) ────────

def test_ev3_7_militia_added_roll_as_many_as_the_formation_takes():
    gv, to = _besieged(n_out=2, n_in=1)
    port, st = _start(gv, to, dice=[])
    A._more_militia(_add(port.gv(), to, "portugal.inf.1", 4, face="M"), st, "portugal", [{"space": to, "power": "portugal", "n": 4}])
    assert sum(p["n"] for p in st["picks"]) == 4                      # 5.1: four units without a leader
    st["picks"] = _picks((PT, 2))
    A._more_militia(port.gv(), st, "spain", [{"space": to, "power": "portugal", "n": 4}])
    assert sum(p["n"] for p in st["picks"]) == 2                      # only the attacker's own


# ── EV3-8: a side left without units before the dice (14) ─────────────────────

def _emptied(side):
    frm, to, _s, _o = _find()
    gv = _own(_board(portugal=[(frm, 2, None)], castile=[(to, 1, None)]), frm, "portugal")
    _put_lead(gv, "duke_alba", to)
    _put_lead(gv, "joao_ii", frm)
    port, st = _run(gv, frm, to, ["portugal"], [], stop=("b_catt",))
    assert st["step"] == "b_catt"
    sp, cls, n = {"def": (to, CA, 1), "att": (to, PT, 2)}[side]
    port.save_gv(E.remove_units(port.gv(), sp, [{"cls": cls, "n": n}])[0])
    st = _walk(port, E.state(port._gv), {}, stop=("battle",))
    return port, st, to


def test_ev3_8_the_side_without_units_rolls_nothing_and_loses_its_leaders():
    port, st, to = _emptied("def")
    assert st["step"] == "done" and not port.logged("tm_battle_roll")
    assert _where(port, "duke_alba") == "dungeon.portugal" and _n(port, to, "portugal") == 2
    assert port.logged("tm_engage_end")[-1]["result"].startswith("no battle")
    port, st, to = _emptied("att")
    assert not port.logged("tm_battle_roll") and _where(port, "joao_ii") == "dungeon.spain"


# ── EV3-9: Heavy Cavalry (TM-045) ─────────────────────────────────────────────

def _heavy(gv, sid, att, dfn, side, by):
    port = Fake(gv)
    st = {"id": 1, "to": sid, "step": "b_catt", "mover": att[0], "powers": att[1],
          "battle": {"att": {"player": att[0], "powers": att[1]}, "def": {"players": dfn[0], "powers": dfn[1]},
                     "cards": {"att": [], "def": []}}}
    B.apply_combat_card_effects(port, st, side, "TM-045", back="b_catt", by=by)
    return st["loss_queue"][0]


def test_ev3_9_two_for_each_french_cavalry_of_the_french_player_only():
    foe = _u("sanabria", "north_africa", 5)
    cat = _gv(foe, _u("sanabria", "catalonia", 1, "cav"), _u("sanabria", "france", 1, "cav"))
    q = _heavy(cat, "sanabria", ("france", ["france", "catalonia"]), (["muslim"], ["north_africa"]), "att", "france")
    n = lambda p: E.n_units(E.land_at(cat, "sanabria")[p]["units"])
    assert q["n"] == 2 * n("france") + n("catalonia")
    assert q["half"] is False                                         # "of their choice": no half rule
    joint = _gv(foe, _u("sanabria", "castile", 1, "cav"), _u("sanabria", "france", 1, "cav"))
    q = _heavy(joint, "sanabria", ("muslim", ["north_africa"]), (["spain", "france"], ["castile", "france"]), "def", "france")
    assert q["side"] == "att" and q["n"] == 2 * n("france")           # the cavalry of who plays it


# ── EV3-10: both sides eliminated after a Surprise Attack (14 step 8) ─────────

def test_ev3_10_more_dice_keeps_a_unit_though_struck_first():
    frm, to, _s, _o = _find()
    gv = _own(_board(portugal=[(frm, 1, None)], castile=[(to, 1, None)]), frm, "portugal")
    port, st = _run(gv, frm, to, ["portugal"], [6, 6], hands={"portugal": ["TM-046"]},
                    answers={"combat": lambda s: ("card", {"nid": "TM-046"}) if s["pending"]["side"] == "att"
                             and not s["battle"]["cards"]["att"] else ("done", {})})
    # one die each: the attacker's hit takes the only defender, whose last die (as the defender) hits too; a tie of dice
    assert len(port.logged("tm_battle_roll")[0]["defender"]["dice"]) == 1
    assert _n(port, to, "castile") == 1 and _n(port, to, "portugal") == 0
    assert _n(port, frm, "portugal") == 0


# ── EV3-11: Leadership sacrifices a leader of its player ──────────────────────

def test_ev3_11_not_the_ally_s_leader():
    gv = _gv(_lead("segovia", "duke_alba"), _lead("segovia", "joao_ii"))
    B.check_leader(gv, "spain", "duke_alba", ["duke_alba", "joao_ii"])
    with pytest.raises(E.Refused, match="your participating leaders"):
        B.check_leader(gv, "spain", "joao_ii", ["duke_alba", "joao_ii"])


def test_ev3_11_refused_before_the_card_is_spent():
    gv, to = _besieged(n_out=4, n_in=1)
    port, st = _start(gv, to, dice=[1] * 9, hands={"spain": ["TM-051"]})
    st = _walk(port, st, {}, stop=("a_after",))
    with pytest.raises(E.Refused):
        E.answer(port, "spain", "card", {"nid": "TM-051", "option": "leader", "leader": "joao_ii"})
    assert port.hands["spain"] == ["TM-051"]


# ── EV3-18, EV3-19: "in a single impulse" is the impulse under way, whoever's ──

def _log(gv, *players):
    for p in players:
        gv = _impulse(gv, 1, p)
    return gv


def test_ev3_18_an_assault_does_not_bar_a_response_card_s_nor_the_other_way_round():
    """The owner's ruling of 28 Dec 2026: a Response card's assault is outside the limit of one an impulse (15.1)."""
    gv, sid, _z = _port_siege()
    gv = _log(gv, "portugal")
    gv["tm_sieges"][sid].update(assaults=[1], assault_turn=1, assault_at=[IMP.place_now(gv["tm_impulse"], 1)])
    was = copy.deepcopy(gv["tm_sieges"][sid])
    port = Fake(gv, dice=[1] * 9, hands={"portugal": ["TM-055"]})
    port.impulses = lambda p: 1
    assert A.start(port, sid, [], "portugal", card="TM-055", enforce=True)["step"] == "a_resp"
    assert port.gv()["tm_sieges"][sid] == was and "once" not in str(port.logged("tm_assault_start")[0]["warnings"])
    # and it does not use up the space's own assault
    fresh = copy.deepcopy(gv)
    fresh["tm_sieges"][sid].update(assaults=[], assault_at=[])
    port = Fake(fresh, dice=[1] * 9, hands={"portugal": ["TM-055"]})
    port.impulses = lambda p: 1
    A.start(port, sid, [], "portugal", card="TM-055", enforce=True)
    assert not A._assaulted(port.gv(), 1, port.gv()["tm_sieges"][sid], 1)


def test_ev3_19_the_same_impulse_of_the_siege_is_the_one_under_way():
    gv, sid, _z = _port_siege()
    gv = _log(gv, "portugal")
    gv["tm_sieges"] = {}
    gv = SG.record(gv, sid, "portugal", ["portugal"], "spain", ["castile"], 1, 1)
    assert gv["tm_sieges"][sid]["since_at"] == IMP.place_now(gv["tm_impulse"], 1) and "since_impulse" in gv["tm_sieges"][sid]
    same = lambda g, n: A.immediate_problem(g, 1, sid, "TM-052", n, "portugal")["ok"]
    assert same(gv, 1) and not same(_log(gv, "france"), 1)            # France's: Portugal's own count is still 1
    old = copy.deepcopy(gv)
    del old["tm_sieges"][sid]["since_at"]
    assert same(old, 1) and not same(old, 2)                          # a siege of before: by that count


# ── REGA-12: Treachery! is written once ───────────────────────────────────────

def test_rega12_treachery_is_logged_once():
    # two powers of the player may take the space: the result is worked out again once he has chosen
    lead = next(l for l, ps in E.sp.MULTI.items() if {"nasrid", "north_africa"} <= ps)
    gv = _gv(_u("cordoba", "nasrid", 1), _u("cordoba", "north_africa", 3), _lead("cordoba", lead), _u("cordoba", "castile", 1),
             ctrl={"loja": "nasrid"}, war=[("nasrid", "spain"), ("north_africa", "spain")])
    gv = SG.record(gv, "cordoba", "muslim", ["nasrid", "north_africa"], "spain", ["castile"], 1, 0)
    port = Fake(gv, dice=[1] * 12, hands={"muslim": ["TM-095"]})
    port.impulses = lambda p: 3
    chosen = []

    def control(s):
        chosen.append(s["pending"]["powers"])
        return "control", {"power": s["pending"]["powers"][0]["value"]}
    st = _walk(port, A.start(port, "cordoba", E.picks_of(gv, "cordoba", ["nasrid", "north_africa"]), "muslim", card="TM-095",
                             extra={"treachery": True}), {"control": control})
    assert st["step"] == "done" and chosen
    assert len(port.logged("tm_assault_treachery")) == 1 and port.logged("tm_assault_result")[0]["success"]


# ── EV2-15: the Great Captain's extra die of Arquebusiers is not a regular's ──

def test_ev2_15_only_two_dice_from_regulars():
    f = {"reg": 1, "mil": 0, "cav": 0, "art": 0, "br": 0, "leaders": []}
    n, src = A.defender_dice(f, ["TM-042"])
    n2, src2 = A.defender_dice(dict(f, leaders=[B.GREAT_CAPTAIN]), ["TM-042"])
    assert (n2, src2) == (n + 1, src)


# ── RULC-5: into an empty fortress besieged by one's own units (13.2) ─────────

def test_rulc5_an_empty_besieged_fortress_may_be_intercepted_into():
    def cands(*inside):
        gv = _gv(_u("segovia", "castile", 1), _u("avila", "portugal", 3), _u("guarda", "portugal", 3), *inside)
        gv = SG.record(gv, "avila", "portugal", ["portugal"], "spain", ["castile"], 1, 0)
        return [c["space"] for c in E.intercept_candidates(gv, 1, "segovia", "avila", ["castile"], "spain")]
    assert cands() == ["guarda"]
    assert cands(_u("avila", "castile", 1)) == []                     # "units under siege (from any power)"


# ── RULC-7: at sea the owner chooses the order of the attempts (16.1 step 4) ──

def test_rulc7_another_stack_first():
    st = {"kind": "naval", "turn": 1, "to": "z", "powers": ["castile"], "mover": "spain", "fogged": False, "iwin": None, "ci": 0,
          "step": "n_intercept", "waiting": ["portugal"], "vertical": True, "id": 1, "pending": {"space": "biscay"}}
    seas = [s for s in ("lisbon", "porto", "faro") if s in D["spaces"]][:2]
    gv = _gv(*[_ship(s, "portugal") for s in seas])
    st["cands"] = [{"player": "portugal", "fleet": "portugal", "space": s, "powers": ["portugal"]} for s in seas]
    port = Fake(gv)
    st = N.advance(port, st)
    assert st["pending"]["space"] == seas[0] and st["pending"]["others"] == [seas[1]]
    st = N.advance(port, N.answer(port, st, "portugal", "first", {"space": seas[1]}))
    assert st["pending"]["space"] == seas[1] and st["pending"]["others"] == [seas[0]]
    with pytest.raises(E.Refused):
        N.answer(port, st, "portugal", "first", {"space": "segovia"})


# ── RULC-9: a leader alone does not hold a space against the control action ────

def test_rulc9_an_enemy_leader_alone_does_not_bar_control():
    from tests.test_tm_audit_move import _control
    gv = _gv(_u("trujillo", "portugal", 2), war=[("portugal", "spain")])
    assert "palos" in _control(gv, "portugal", 1)
    assert "palos" in _control(_gv(_u("trujillo", "portugal", 2), _lead("palos", "isabella"), war=[("portugal", "spain")]), "portugal", 1)
    assert "palos" not in _control(_gv(_u("trujillo", "portugal", 2), _u("palos", "castile"), war=[("portugal", "spain")]), "portugal", 1)


# ── RULC-8 and RULC-A1: the retreat of a broken siege (15.3) ──────────────────

def test_rulc_a1_the_leader_left_behind_by_the_besiegers_retreats():
    gv = _gv(_lead("avila", "alfonso_v"), _u("avila", "castile", 1), ctrl={"guarda": "portugal"})
    gv["tm_sieges"] = {"avila": {"besieger": "portugal", "powers": ["portugal"], "defender": "spain", "inside": ["castile"], "turn": 1}}
    new, events = SG.check(gv, 1)
    assert events[0]["result"] == "lifted" and events[0]["leaders"]
    if events[0].get("choose"):
        assert new["tm_siege_retreats"][0]["player"] == "portugal"
    else:
        assert _where(new, "alfonso_v") != "avila"
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("id") != "alfonso_v"]
    assert SG.check(gv, 1)[1] == [{"space": events[0]["space"], "result": "lifted", "besieger": "portugal"}]


def test_rulc8_the_winner_who_must_leave_goes_by_15_3():
    gv = _gv(_u("avila", "france", 3), _u("avila", "castile", 3), _u("guarda", "north_africa", 1),
             ctrl={"guarda": "portugal", "segovia": "france", "avila": "castile",
                   "arevalo": "castile", "plasencia": "castile", "toledo": "castile"},      # else Beltranejo: France's friends (9.2)
             war=[("france", "spain")], peace=[("france", "north_africa")], allied=[("france", "portugal")])
    gv = SG.record(gv, "avila", "france", ["france"], "spain", ["castile"], 2, 0)
    port = Fake(gv)
    st = B._siege(port, {"id": 1, "turn": 2, "to": "avila", "from": "segovia", "step": "b_siege", "waiting": [], "pending": None,
                         "powers": ["france"], "mover": "france",
                         "battle": {"winner": "att", "att": {"player": "france", "powers": ["france"]},
                                    "def": {"players": ["spain"], "powers": ["castile"]}}})
    assert st["step"] == "b_break_ask" and st["pending"]["destinations"] == ["segovia"]
    assert "guarda" in B.retreat_spaces(gv, 2, "avila", ["france"], False, "")            # the 14.1 list, which it used to offer


# ── REGA-3: closing the sequence brings back the units held inside (15.2) ─────

def test_rega3_the_moderator_s_close_does_not_lose_the_units_held_back():
    gv = _gv(_u("segovia", "castile", 5), _u("avila", "castile", 2), _u("avila", "portugal", 3))
    gv = SG.record(gv, "avila", "portugal", ["portugal"], "spain", ["castile"], 1, 0)
    port = Fake(gv)
    st = _walk(port, E.start(port, "segovia", "avila", _picks((CA, 4)), by="t"),
               {"relief": ("relief", {"picks": []}), "b_relief_ask": ("relief", {"picks": []})}, stop=("battle", "b_catt"))
    assert st["step"] == "b_catt" and _n(port, "avila", "castile") == 4
    E.answer(port, None, "close", {}, by_moderator=True)
    assert _n(port, "avila", "castile") == 6 and not any("~" in str(m.get("space")) for m in port._gv["tm_markers"])


# ── REGA-5: the units that lost a battle keep it when they avoid the next (13.3) ──

def test_rega5_the_mark_goes_with_the_units():
    st = {"turn": 1, "n": 3, "lost": [{"n": 3, "space": "segovia", "powers": ["castile"], "units": 2, "leaders": ["duke_alba"]}]}
    out = IMP.move_lost(st, 1, "segovia", "guadalajara", ["castile"], 2)
    assert IMP.lost_here(out, 1, "guadalajara", ["castile"]) == 2 and IMP.lost_here(out, 1, "segovia", ["castile"]) == 0
    assert IMP.lost_leaders(out, 1) == ["duke_alba"]
    part = IMP.move_lost(st, 1, "segovia", "guadalajara", ["castile"], 1)
    assert [IMP.lost_here(part, 1, s, ["castile"]) for s in ("segovia", "guadalajara")] == [1, 1]
    assert IMP.lost_leaders(part, 1) == ["duke_alba"] and st["lost"][0]["space"] == "segovia"
    # and in the sequence: no roll the second time either
    gv = _impulse(_gv(_u("arevalo", "portugal", 3), _u("segovia", "castile", 2)), 1, "portugal")
    gv["tm_impulse"] = IMP.mark_lost(gv["tm_impulse"], 1, "segovia", ["castile"], 2)
    port = Fake(gv, dice=[])
    _walk(port, E.start(port, "arevalo", "segovia", E.picks_of(gv, "arevalo", ["portugal"]), by="t"),
          {"avoid": lambda s: ("avoid", {"to": "guadalajara"})})
    assert _n(port, "guadalajara", "castile") == 2
    assert IMP.lost_here(port._gv["tm_impulse"], 1, "guadalajara", ["castile"]) == 2


# ── REGA-6: once one power intercepts, no other, of the same player neither ───

def test_rega6_the_other_power_of_the_player_does_not_intercept():
    st = {"iwin_powers": ["nasrid"]}
    gv = _gv()
    assert E._still_may(gv, st, ["north_africa"]) == [] and E._still_may(gv, st, ["nasrid", "morisco"]) == ["nasrid", "morisco"]
    assert E._still_may(gv, {}, ["north_africa"]) == ["north_africa"]                  # a state of before
    gv = _gv(_u("talavera", "castile", 1), _u("guadalajara", "nasrid", 3), _u("calatrava", "north_africa", 3),
             war=[("nasrid", "spain"), ("spain", "north_africa")])
    frm = "talavera"
    to = next((t for t in E.neighbours(frm, passes=False)
               if {"nasrid", "north_africa"} <= {q for c in E.intercept_candidates(gv, 4, frm, t, ["castile"], "spain") for q in c["powers"]}), None)
    if to is None:
        return
    port = Fake(gv, dice=[6, 6])
    port.turn = lambda: 4
    st = _walk(port, E.start(port, frm, to, _picks((CA, 1)), by="t"), {"intercept": lambda s: ("intercept", {})})
    assert len(port.logged("tm_engage_intercept")) == 1


# ── REGA-9: where one enemy besieges another (13.1) ───────────────────────────

@pytest.mark.parametrize("ally", [True, False])
def test_rega9_a_neutral_ally_of_the_besieger_does_not_open_the_space(ally):
    gv = _gv(_u("ceuta", "portugal", 2), _u("ceuta", "castile", 4), *([_u("ceuta", "north_africa", 1)] if ally else []),
             _u("tangier", "france", 3), ctrl={"ceuta": "portugal", "tangier": "france"},
             war=[("france", "portugal"), ("france", "spain")], peace=[("france", "north_africa")],
             allied=[("spain", "north_africa")])
    gv = SG.record(gv, "ceuta", "spain", ["castile"], "portugal", ["portugal"], 1, 0)
    if ally:
        gv["tm_sieges"]["ceuta"]["powers"] = ["castile"]
    assert any("one enemy besieges another" in w for w in MC.check(gv, 1, "tangier", "ceuta", E.picks_of(gv, "tangier", ["france"]))["hard"])
    gv = E.relocate(gv, "tangier", "ceuta", _picks(("france|inf|R", 3)))
    st = {"to": "ceuta", "turn": 1, "powers": ["france"], "mover": "france", "picks": _picks(("france|inf|R", 3))}
    assert B.relief_of(gv, st) is None                                # France relieves nobody there


# ── REGA-11: the rains' mark stays with the units that moved (TM-059) ─────────

def test_rega11_the_unit_that_moved_keeps_its_mark():
    gv = _impulse(_gv(_u("arevalo", "portugal", 3)), 1, "portugal")
    gv["tm_impulse"] = IMP.rained(gv["tm_impulse"], 1, "portugal")
    gv = E.note_wet(gv, 1, "arevalo", _picks((PT, 1)), "portugal")
    gv = E.relocate(gv, "arevalo", "segovia", _picks((PT, 1)))        # one of the two that had not moved
    units = gv["tm_wet"]["units"]
    assert units["arevalo"][PT] == 1 and units.get("segovia", {}).get(PT, 0) == 0
    assert E.wet_problem(gv, 1, "arevalo", _picks((PT, 2)), "portugal")
    assert E.wet_problem(gv, 1, "arevalo", _picks((PT, 1)), "portugal") is None
    both = E.relocate(gv, "arevalo", "segovia", _picks((PT, 2)))
    assert both["tm_wet"]["units"]["segovia"][PT] == 1


# ── EV3-23: Cavalry Pursuit strikes the stack that avoided battle ─────────────

def test_ev3_23_only_those_that_avoided_are_lost():
    gv = _gv(_u("baza", "nasrid", 1))
    gv = _add(gv, "baza", "nasrid.inf.1", 3, face="M")
    port = Fake(gv, dice=[6, 6, 6])
    st = {"id": 1, "turn": 1, "step": "pursuit", "ai": 0, "to": "guadix", "waiting": ["spain"], "pending": {}}
    st = E._pursuit(port, st, {"space": "baza", "player": "muslim", "powers": ["nasrid"], "picks": _picks(("nasrid|inf|R", 1))})
    assert st["losses"]["n"] == 1
    E._ask_losses(port, port.gv(), st)
    left = {p["cls"]: p["n"] for p in E.picks_of(port._gv, "baza", ["nasrid"])}
    assert left == {"nasrid|inf|M": 3}


# ── EV4-3: the trade of Holy War is asked before and after the combat ─────────

def _holy(trade_at=None):
    gv = _gv(_u("loja", "nasrid", 3), _u("cordoba", "castile", 2), ctrl={"loja": "nasrid", "cordoba": "castile"},
             war=[("nasrid", "spain")])
    gv = _impulse(gv, 1, "muslim", cp=6)
    gv["tm_impulse"]["log"][-1]["grants"] = {"holy_war": True}
    port = Fake(gv, dice=[1] * 12)
    asked = []

    def trade(s):
        asked.append((s["step"], s["pending"]["when"], HW.offer(port._gv, 1)["when"]))
        return "pass", {}
    st = _walk(port, E.start(port, "loja", "cordoba", E.picks_of(gv, "loja", ["nasrid"]), by="t"), {"trade": trade},
               stop=("battle",) + (("b_trade",) if trade_at else ()))
    return port, st, asked


def test_ev4_3_the_muslim_is_asked_before_and_after_a_field_battle():
    port, st, asked = _holy()
    assert asked == [("b_trade", "before", "before"), ("b_trade", "after", "after")]
    port, st, _a = _holy(trade_at="before")
    assert st["step"] == "b_trade" and st["waiting"] == ["muslim"]
    gv = port.gv()
    HW.trade(gv, 1, "nasrid|inf|R", CA)
    assert E.state(gv)["step"] == "b_charge_att" and not E.state(gv)["waiting"]
    port.save_gv(gv)
    st = _walk(port, E._advance(port), {}, stop=("battle",))
    assert len(port.logged("tm_battle_roll")[0]["defender"]["dice"]) <= 3 and st["step"] == "done"       # once a combat: not asked again


def test_ev4_3_without_the_card_nobody_is_asked():
    gv = _impulse(_gv(_u("loja", "nasrid", 3), _u("cordoba", "castile", 2), ctrl={"loja": "nasrid"}, war=[("nasrid", "spain")]), 1, "muslim")
    port = Fake(gv, dice=[1] * 12)
    _walk(port, E.start(port, "loja", "cordoba", E.picks_of(gv, "loja", ["nasrid"]), by="t"),
          {"trade": lambda s: pytest.fail("asked")}, stop=("battle",))


# ── EV5-1: the Peace of Alcaçovas ends the sieges between the two (20.4) ──────

def _alcacovas():
    gv = _gv(_u("segovia", "portugal", 4), _u("segovia", "castile", 1), _u("faro", "castile", 4), _u("faro", "portugal", 1),
             war=[("portugal", "spain")])
    gv = SG.record(gv, "segovia", "portugal", ["portugal"], "spain", ["castile"], 3, 0)
    return SG.record(gv, "faro", "spain", ["castile"], "portugal", ["portugal"], 3, 0)


def test_ev5_1_the_sieges_end_at_the_signing():
    gv, rep = ALC.sign(_alcacovas(), 3)
    assert gv["tm_sieges"] == {} and {x["result"] for x in rep["sieges"]} == {"peace"} and len(rep["sieges"]) == 2
    due = {p["space"] for p in gv.get("tm_siege_retreats") or []}
    assert _n(gv, "segovia", "portugal") == 0 or "segovia" in due
    assert _n(gv, "faro", "castile") == 0 or "faro" in due
    assert _n(gv, "segovia", "castile") == 1 and _n(gv, "faro", "portugal") == 1
    # a peace kills nobody: with no legal retreat the stack is displaced (12.5), whole
    total = lambda g, p: sum(m["v"] for m in g["tm_markers"] if m.get("kind") == "unit" and E._power(m) == p)
    assert total(gv, "portugal") == 5 and total(gv, "castile") == 5
    assert any(x.get("displaced") for x in rep["sieges"])


def test_ev5_1_no_assault_without_a_war():
    gv = _alcacovas()
    code = lambda g: {r["code"]: r["ok"] for r in A.requirements(g, 3, "segovia", "portugal", ["portugal"],
                                                                 E.picks_of(g, "segovia", ["portugal"]), 2)}
    assert code(gv)["war"]
    from app.castle.games.tm import diplomacy as DIP
    DIP._set_relation(gv, "portugal", "spain", None)
    assert not code(gv)["war"]
    port = Fake(gv)
    port.turn, port.impulses = (lambda: 3), (lambda p: 2)
    with pytest.raises(E.Refused, match="at war"):
        A.start(port, "segovia", E.picks_of(gv, "segovia", ["portugal"]), "portugal", enforce=True)


# ── the routes ────────────────────────────────────────────────────────────────

def _open_move(new_game, db, admin_api, player_api):
    gv = _gv(_u("gerona", "aragon", 1), _u("barcelona", "france", 3), ctrl={"gerona": "aragon", "palamos": "aragon", "barcelona": "france"},
             war=[("spain", "france")])
    gid = _game(new_game, db, "spain", gv, 5)
    sp = _as(player_api, "spain")
    r = sp("POST", f"/games/{gid}/tm/move", params={"faction": "spain"},
           json={"from": "gerona", "to": "palamos", "picks": [{"cls": "aragon|inf|R", "n": 1}]}).json()
    st = E.state(_vars(admin_api, gid))
    assert st and st["step"] == "intercept", r
    return gid, sp


def test_play5_one_action_at_a_time(new_game, admin_api, player_api, db):
    gid, sp = _open_move(new_game, db, admin_api, player_api)
    q = {"faction": "spain"}
    menu = sp("GET", f"/games/{gid}/tm/actions", params=q).json()
    assert menu["actions"] and all("still being resolved" in (a.get("why_not") or "") for a in menu["actions"])
    recruit = next(a for a in menu["actions"] if a.get("server") and a.get("choices"))
    body = {"action": recruit["key"], "choice": recruit["choices"][0]["value"]}
    for path, json in ((f"/games/{gid}/tm/actions", body), (f"/games/{gid}/tm/cp", {"action": "regular", "cp": 1}),
                       (f"/games/{gid}/tm/siege-begin", {"space": "barcelona"}),
                       (f"/games/{gid}/tm/foreign-war", {"box": "ottoman_venetian_war"}),
                       (f"/games/{gid}/tm/found-settlement", {"nao": "x", "colony": "y"})):
        r = sp("POST", path, params=q, json=json, ok=False)
        assert r.status_code == 409 and "still being resolved" in r.json()["detail"], (path, r.text)
    # the moderator is not held to it, and the table goes on once it is answered
    assert admin_api("POST", f"/games/{gid}/tm/cp", params=q, json={"action": "regular", "cp": 1}, ok=False).status_code != 409
    _as(player_api, "france")("POST", f"/games/{gid}/tm/engagement", params={"faction": "france"}, json={"action": "decline"})
    assert E.state(_vars(admin_api, gid)) is None
    r = sp("POST", f"/games/{gid}/tm/cp", params=q, json={"action": "regular", "cp": 1}, ok=False)
    assert r.status_code == 200, r.text


def test_play5_no_resource_while_a_move_is_open(new_game, admin_api, player_api, db):
    from app.castle import models as cm
    gid, sp = _open_move(new_game, db, admin_api, player_api)
    game = db.query(cm.CastleGame).get(gid)
    db.refresh(game)
    pl = next(p for p in game.players if p.faction == "spain")
    card = cm.CastleCard(game_type_code="tm", card_natural_id="TM-601", name="naval 1", card_type="resource", deck_type="naval", ops_value=2)
    why = de.tm_play_problem(db, game, pl, card, "naval", "ops")
    assert why and "still being resolved" in why
    from app.castle.games.tm import impulses as IMP
    gv = dict(game.game_variables, tm_engagement=None)
    gv["tm_impulse"], _n = IMP.give_up(gv["tm_impulse"], game.current_turn or 1, "spain")      # the CP of the card first (27 Dec 2026)
    game.game_variables = gv
    assert de.tm_play_problem(db, game, pl, card, "naval", "ops") is None


def test_ev3_a1_treachery_by_the_assault_route_keeps_the_order(new_game, admin_api, player_api, db):
    gv = _gv(_u("malaga", "castile", 3), _u("malaga", "nasrid", 1), war=[("nasrid", "spain")])
    gid = _game(new_game, db, "france", gv, 6)
    from app.castle import models as cm
    game = db.query(cm.CastleGame).get(gid)
    g = SG.record(dict(game.game_variables), "malaga", "spain", ["castile"], "muslim", ["nasrid"], 1, 0)
    game.game_variables = g
    sp = next(p for p in game.players if p.faction == "spain")
    card = cm.CastleCard(game_type_code="tm", card_natural_id="TM-095", name="Treachery!", card_type="event", deck_type="main", ops_value=2)
    db.add(card)
    db.flush()
    db.add(cm.CastleGameCardInstance(game_id=gid, card_id=card.id, deck_type="main", state="in_hand", held_by_player_id=sp.id))
    db.commit()
    r = _as(player_api, "spain")("POST", f"/games/{gid}/tm/assault", params={"faction": "spain"},
                                 json={"space": "malaga", "picks": [], "card": "TM-095"}, ok=False)
    assert r.status_code == 400 and "impulse" in r.json()["detail"], r.text
    last = _vars(admin_api, gid)["tm_impulse"]["log"][-1]
    assert last["player"] == "france" and not last.get("done")

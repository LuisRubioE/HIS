"""TM field battle (castle/games/tm/battle.py; Phase 2, PR 4a; the printed
rulebook, 14 and 14.1, and the Combat and Response card texts). Each case on
the real map, with only the pieces it needs, walked with fixed dice."""
import pytest

from app.castle.games.tm import battle as B
from app.castle.games.tm import engagement as E
from tests.test_rules_tm_engagement import D, Fake, _board, _find, _walk


def _find_from_home(kind="simple"):
    """A Castilian space of this kind, entered by road from a space that the test
    gives to Portugal (so a beaten attacker can go back: 14.1 forbids
    retreating into an enemy's space)."""
    frm, to, side, other = _find(kind)
    return frm, to, side, other


def _own(gv, sid, power):
    from app.castle import deck_engine as de
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), sid, power)
    return gv


def _start(where, dice, hands=None, kind="simple"):
    frm, to, side, other = _find_from_home(kind)
    gv = _own(_board(**where(frm, to, side)), frm, "portugal")
    port = Fake(gv, dice=dice, hands=hands or {})
    st = E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t")
    return port, st, frm, to, side


def _units(port, sid, power):
    f = E.land_at(port._gv, sid).get(power)
    return E.n_units(f["units"]) if f else 0


def test_a_plain_battle_the_attacker_wins_and_wipes_out_the_defender():
    port, st, frm, to, side = _start(lambda f, t, s: {"portugal": [(f, 3, None)], "castile": [(t, 2, None)]},
                                     dice=[6, 6, 1, 1, 1, 1])     # attacker 3 dice: 2 hits; defender 2+1 dice: none
    st = _walk(port, st, {}, stop=("battle",))
    assert st["step"] == "done"
    r = port.logged("tm_battle_roll")[0]
    assert len(r["attacker"]["dice"]) == 3 and len(r["defender"]["dice"]) == 3
    assert _units(port, to, "castile") == 0 and _units(port, to, "portugal") == 3
    assert port.logged("tm_battle_result")[0]["winner"] == "att"


def test_a_tie_goes_to_the_defender_and_the_attacker_goes_back():
    port, st, frm, to, side = _start(lambda f, t, s: {"portugal": [(f, 3, None)], "castile": [(t, 3, None)]},
                                     dice=[6, 1, 1, 6, 1, 1, 1])  # one hit each
    st = _walk(port, st, {}, stop=("battle",))
    assert port.logged("tm_battle_result")[0]["winner"] == "def"
    assert _units(port, frm, "portugal") == 2 and _units(port, to, "portugal") == 0   # back where it came from
    assert _units(port, to, "castile") == 2 and st["step"] == "done"


def test_the_first_four_hits_with_two_dice_from_regulars_or_the_defender():
    port, st, frm, to, side = _start(lambda f, t, s: {"portugal": [(f, 1, None)], "castile": [(t, 1, None)]},
                                     dice=[1, 4, 4])              # attacker 1 die; defender 1 unit + 1 = 2 sources: one 4 hits
    st = _walk(port, st, {}, stop=("battle",))
    r = port.logged("tm_battle_roll")[0]
    assert r["defender"]["hits"] == 1 and r["attacker"]["hits"] == 0


def test_a_charge_makes_the_first_loss_cavalry_and_the_player_chooses_when_there_is_a_choice():
    port, st, frm, to, side = _start(lambda f, t, s: {"portugal": [(f, 2, None), (f, 2, "portugal.cav.2-1")],
                                                      "castile": [(t, 4, None)]},
                                     dice=[1, 1, 1, 1, 1, 6, 6, 1, 1, 1])   # attacker 4 + 1 charge = 5 dice; defender 5 dice: 2 hits
    st = _walk(port, st, {"charge": ("charge", {})}, stop=("battle", "b_losses"))
    assert st["pending"]["ask"] == "losses" and st["pending"]["first_cav"]
    reg = next(p["cls"] for p in st["pending"]["avail"] if "|inf|" in p.get("cls", ""))
    cav = next(p["cls"] for p in st["pending"]["avail"] if "|cav|" in p.get("cls", ""))
    with pytest.raises(E.Refused):
        E.answer(port, "portugal", "losses", {"picks": [{"cls": reg, "n": 2}]})     # the first loss must be cavalry
    st = E.answer(port, "portugal", "losses", {"picks": [{"cls": cav, "n": 1}, {"cls": reg, "n": 1}]})
    st = _walk(port, st, {}, stop=("battle",))
    assert _units(port, frm, "portugal") == 2 and _units(port, to, "portugal") == 0    # beaten: the two left go back


def test_losses_with_one_way_are_taken_at_once():
    port, st, frm, to, side = _start(lambda f, t, s: {"portugal": [(f, 3, None)], "castile": [(t, 3, None)]},
                                     dice=[6, 6, 1, 6, 1, 1, 1])
    st = _walk(port, st, {}, stop=("battle",))
    assert all(x["auto"] for x in port.logged("tm_engage_losses"))


def test_the_defender_loses_and_retreats():
    port, st, frm, to, side = _start(lambda f, t, s: {"portugal": [(f, 4, None)], "castile": [(t, 3, None)]},
                                     dice=[6, 6, 1, 1, 1, 1, 1, 1])
    st = _walk(port, st, {}, stop=("battle",))
    ret = port.logged("tm_battle_retreat")[0]
    assert ret["to"] and _units(port, to, "castile") == 0 and st["step"] == "done"


def test_both_wiped_out_the_side_with_more_dice_keeps_one():
    port, st, frm, to, side = _start(lambda f, t, s: {"portugal": [(f, 2, None)], "castile": [(t, 1, None)]},
                                     dice=[6, 6, 6, 6])           # attacker 2 dice 2 hits; defender 2 dice 2 hits
    st = _walk(port, st, {}, stop=("battle",))
    # equal dice (2 and 2): the defender keeps one unit, and wins the tie
    assert _units(port, to, "castile") == 1 and port.logged("tm_battle_result")[0]["winner"] == "def"


def test_arquebusiers_and_its_cancellation():
    where = lambda f, t, s: {"portugal": [(f, 2, None)], "castile": [(t, 2, None)]}
    port, st, frm, to, side = _start(where, dice=[1] * 5 + [1] * 3, hands={"portugal": ["TM-042"]})
    st = _walk(port, st, {"combat": lambda s: ("card", {"nid": "TM-042"}) if s["battle"]["cards"]["att"] == [] else ("done", {})},
               stop=("battle",))
    assert len(port.logged("tm_battle_roll")[0]["attacker"]["dice"]) == 5        # 2 + 3
    port, st, frm, to, side = _start(where, dice=[1] * 2 + [1] * 3, hands={"portugal": ["TM-042"], "spain": ["TM-048"]})
    st = _walk(port, st, {"combat": lambda s: ("card", {"nid": "TM-042"}) if not port.logged("tm_engage_card") else ("done", {}),
                          "b_cancel": lambda s: ("card", {"nid": "TM-048"}) if s["waiting"][0] == "spain" else ("pass", {})},
               stop=("battle",))
    assert port.logged("tm_battle_cancel") and len(port.logged("tm_battle_roll")[0]["attacker"]["dice"]) == 2


def test_fierce_defense_is_for_the_defender_only():
    where = lambda f, t, s: {"portugal": [(f, 2, None)], "castile": [(t, 3, None)]}
    port, st, frm, to, side = _start(where, dice=[1] * 2 + [1] * 6, hands={"spain": ["TM-044"], "portugal": ["TM-044"]})
    st = _walk(port, st, {}, stop=("battle", "b_catt"))
    with pytest.raises(E.Refused):
        E.answer(port, "portugal", "card", {"nid": "TM-044"})
    st = E.answer(port, "portugal", "done", {})
    st = _walk(port, st, {"combat": lambda s: ("card", {"nid": "TM-044"}) if not s["battle"]["cards"]["def"] else ("done", {})},
               stop=("battle",))
    assert len(port.logged("tm_battle_roll")[0]["defender"]["dice"]) == 3 + 1 + 2   # units, defender, ceil(3/2)


def test_leadership_adds_the_leader_and_removes_him():
    frm, to, side, other = _find_from_home()
    gv = _own(_board(portugal=[(frm, 2, None)], castile=[(to, 3, None)]), frm, "portugal")
    lid = next(i for i, l in D["leaders"].items() if l.get("power") == "portugal" and not l.get("naval") and int(l.get("battle") or 0) >= 1)
    gv["tm_markers"].append({"kind": "leader", "space": frm, "id": lid})
    br = int(D["leaders"][lid]["battle"])
    port = Fake(gv, dice=[1] * (2 + br) + [1] * 4, hands={"portugal": ["TM-051"]})
    st = E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t")
    st = _walk(port, st, {"b_after": lambda s: ("card", {"nid": "TM-051", "option": "leader", "leader": lid})
                          if s["waiting"][0] == "portugal" else ("pass", {})}, stop=("battle",))
    ld = port.logged("tm_battle_leadership")[0]
    assert ld["added"] == br + 1 and not any(m.get("id") == lid for m in port._gv["tm_markers"] if m.get("kind") == "leader")


def test_heavy_cavalry_makes_the_opponent_remove_units_before_the_battle():
    where = lambda f, t, s: {"portugal": [(f, 2, None), (f, 1, "portugal.cav.2-1")], "castile": [(t, 3, None)]}
    port, st, frm, to, side = _start(where, dice=[1] * 3 + [1] * 3, hands={"portugal": ["TM-045"]})
    st = _walk(port, st, {"combat": lambda s: ("card", {"nid": "TM-045"}) if not s["battle"]["cards"]["att"] else ("done", {})},
               stop=("battle",))
    assert port.logged("tm_battle_heavy_cavalry")[0]["units"] == 1
    assert len(port.logged("tm_battle_roll")[0]["defender"]["dice"]) == 2 + 1     # one fewer unit before the battle


def test_withdrawing_into_the_fortification_after_losing_and_the_siege():
    port, st, frm, to, side = _start(lambda f, t, s: {"portugal": [(f, 6, None)], "castile": [(t, 5, None)]},
                                     dice=[6, 6, 1, 1, 1, 1] + [1] * 6, kind="fortified")
    st = _walk(port, st, {"retreat": lambda s: ("retreat", {"to": None, "inside": [{"cls": s["pending"]["avail"][0]["cls"], "n": 3}]})},
               stop=("battle",))
    assert port._gv["tm_sieges"][to]["defender"] == "spain" and _units(port, to, "castile") == 3
    assert st["step"] == "done"


def test_surprise_attack_rolls_first_and_the_losses_come_before_the_other_side_counts():
    where = lambda f, t, s: {"portugal": [(f, 3, None)], "castile": [(t, 3, None)]}
    port, st, frm, to, side = _start(where, dice=[6, 6, 1] + [1, 1], hands={"portugal": ["TM-046"]})
    st = _walk(port, st, {"combat": lambda s: ("card", {"nid": "TM-046"}) if not s["battle"]["cards"]["att"] else ("done", {})},
               stop=("battle",))
    assert port.logged("tm_battle_surprise")[0]["hits"] == 2
    assert len(port.logged("tm_battle_roll")[0]["defender"]["dice"]) == 1 + 1    # one unit left, and the defender's die


def test_a_surprise_attack_that_misses_goes_on_to_the_other_side_s_roll():
    """The audit of 16 Dec 2026: a Surprise Attack with no hit left an empty loss queue
    and the server answered 500 at the defender's "done"."""
    where = lambda f, t, s: {"portugal": [(f, 3, None)], "castile": [(t, 3, None)]}
    port, st, frm, to, side = _start(where, dice=[1, 1, 1] + [1, 1, 1, 1], hands={"portugal": ["TM-046"]})
    st = _walk(port, st, {"combat": lambda s: ("card", {"nid": "TM-046"}) if not s["battle"]["cards"]["att"] else ("done", {})},
               stop=("battle",))
    assert port.logged("tm_battle_surprise")[0]["hits"] == 0
    assert len(port.logged("tm_battle_roll")[0]["defender"]["dice"]) == 3 + 1    # nothing lost before it rolled
    assert st["step"] == "done"


def test_favorable_terrain_for_the_defender_the_attacker_hits_only_on_six():
    where = lambda f, t, s: {"portugal": [(f, 3, None)], "castile": [(t, 3, None)]}
    port, st, frm, to, side = _start(where, dice=[5, 5, 6] + [1, 1, 1, 1], hands={"spain": ["TM-043"]})
    st = _walk(port, st, {"combat": lambda s: ("card", {"nid": "TM-043"}) if s["waiting"][0] == "spain" and not s["battle"]["cards"]["def"]
                          else ("done", {})}, stop=("battle",))
    assert port.logged("tm_battle_roll")[0]["attacker"]["hits"] == 1


def test_cavalry_pursuit_after_winning():
    where = lambda f, t, s: {"portugal": [(f, 3, None), (f, 1, "portugal.cav.2-1")], "castile": [(t, 3, None)]}
    port, st, frm, to, side = _start(where, dice=[6, 6, 1, 1] + [1, 1, 1, 1] + [5, 6, 1, 1, 1], hands={"portugal": ["TM-050"]})
    st = _walk(port, st, {"b_pursuit": ("card", {"nid": "TM-050"})}, stop=("battle",))
    assert port.logged("tm_engage_pursuit")[0]["hits"] == 2
    assert _units(port, to, "castile") == 0 and not port.logged("tm_battle_retreat")      # 2 in battle + 1 in pursuit: none left


def test_a_battle_won_in_an_enemy_fortress_puts_it_under_siege_even_empty():
    """14 step 11: "If the battle occurred in a fortified space and the active player won,
    check to see if the active formation has more units than the losing player has inside
    the fortifications. If so, this space is now under siege." The audit of 16 Dec 2026:
    four Portuguese regulars won in Gibraltar's field and stayed there with no siege."""
    port, st, frm, to, side = _start(lambda f, t, s: {"portugal": [(f, 3, None)], "castile": [(t, 1, None)]},
                                     dice=[6, 6, 1, 1, 1], kind="fortified")
    st = _walk(port, st, {}, stop=("battle",))
    assert port.logged("tm_battle_result")[0]["winner"] == "att" and st["step"] == "done"
    assert _units(port, to, "castile") == 0 and _units(port, to, "portugal") == 3
    s = E.sieges(port._gv).get(to)
    assert s and s["besieger"] == "portugal"
    assert port.logged("tm_siege_start")


# ── 14 step 8: the three casualty rules, enforced and said (the players' request, 17 Dec 2026) ──

def test_the_three_casualty_rules_each_refused_with_its_reason():
    cls = [("castile|cav|", 2, "cav"), ("castile|inf|M", 3, "mil"), ("castile|inf|R", 3, "reg")]
    p = lambda counts, **k: B.loss_problem(cls, 5, True, counts, **k)
    assert "cavalry" in p({"castile|inf|R": 3, "castile|inf|M": 2})                  # charged: a cavalry first
    # 5 losses, 1 cavalry first: of the other 4, at least 2 regulars or cavalry
    assert "at least 2" in p({"castile|cav|": 1, "castile|inf|M": 3, "castile|inf|R": 1})
    assert p({"castile|cav|": 1, "castile|inf|M": 2, "castile|inf|R": 2}) is None
    assert p({"castile|cav|": 1, "castile|inf|M": 3, "castile|inf|R": 1}, half_regular=False) is None   # relief force


def test_two_major_powers_of_one_player_split_their_losses_evenly():
    cls = [("aragon|inf|R", 3, "reg"), ("castile|inf|M", 2, "mil"), ("castile|inf|R", 3, "reg")]
    p = lambda counts: B.loss_problem(cls, 4, False, counts, split=True)
    assert "evenly" in p({"castile|inf|R": 3, "castile|inf|M": 1})                    # 4 to 0: refused
    assert "evenly" in p({"castile|inf|R": 3, "aragon|inf|R": 1})                     # 3 to 1: refused
    assert p({"castile|inf|R": 2, "aragon|inf|R": 2}) is None
    assert p({"castile|inf|M": 2, "aragon|inf|R": 2}) is None                         # "regardless of type"
    # Aragon has only 1 unit: once it is gone, the rest from Castile
    one = [("aragon|inf|R", 1, "reg"), ("castile|inf|R", 5, "reg")]
    assert B.loss_problem(one, 4, False, {"aragon|inf|R": 1, "castile|inf|R": 3}, split=True) is None
    assert B.loss_problem(one, 4, False, {"castile|inf|R": 4}, split=True)
    # an allied minor's losses count for either major
    mix = [("france|inf|R", 2, "reg"), ("catalonia|inf|R", 2, "reg"), ("navarre|reg|", 2, "reg")]
    assert B.loss_problem(mix, 3, False, {"france|inf|R": 2, "navarre|reg|": 1}, split=True) is None   # 2 / 0+1
    assert B.loss_problem(mix, 3, False, {"france|inf|R": 2, "catalonia|inf|R": 0, "navarre|reg|": 0}, split=False) is None
    # a major and its own minor ally only: nothing to split
    assert B.loss_problem([("france|inf|R", 2, "reg"), ("navarre|reg|", 2, "reg")], 2, False,
                          {"navarre|reg|": 2}, split=True) is None


def test_the_battle_splits_castile_and_aragon_losses_by_itself_when_there_is_one_way():
    port, st, frm, to, side = _start(lambda f, t, s: {"portugal": [(f, 4, None)], "castile": [(t, 2, None)],
                                                      "aragon": [(t, 2, "aragon.inf.1")]},
                                     dice=[6, 6, 1, 1, 1, 1, 1, 1, 1])        # 2 hits on 2 + 2 regulars
    st = _walk(port, st, {}, stop=("battle",))
    lost = port.logged("tm_engage_losses")[0]
    assert lost["auto"] and lost["lost"] == "1R Aragon + 1R Castile"            # not 2 Castilians


def test_the_battle_splits_the_odd_loss_of_castile_and_aragon_by_a_die_and_says_so():
    """9.2: "roll randomly to see who suffers any odd loss" (the audit of 25 Dec 2026: the player chose it)."""
    port, st, frm, to, side = _start(lambda f, t, s: {"portugal": [(f, 4, None)], "castile": [(t, 3, None), (t, 1, "castile.cav.2-1")],
                                                      "aragon": [(t, 2, "aragon.inf.1")]},
                                     dice=[6, 6, 6, 1, 1, 1, 1, 1, 1, 1, 1, 1])   # 3 hits: 2 + 1; the die: Aragon 1, Castile 2
    st = _walk(port, st, {}, stop=("battle", "b_losses"))
    assert st["step"] == "b_losses" and st["waiting"] == ["spain"]
    rules = " ".join(st["pending"]["rules"])
    assert "evenly" in rules and "Aragon 1, Castile 2" in rules and "at least 1" in rules
    cas = next(p["cls"] for p in st["pending"]["avail"] if p.get("cls", "").startswith("castile|inf"))
    ara = next(p["cls"] for p in st["pending"]["avail"] if p.get("cls", "").startswith("aragon|"))
    for picks in ([{"cls": cas, "n": 3}], [{"cls": cas, "n": 1}, {"cls": ara, "n": 2}]):
        with pytest.raises(E.Refused, match="evenly"):
            E.answer(port, "spain", "losses", {"picks": picks})
    E.answer(port, "spain", "losses", {"picks": [{"cls": cas, "n": 2}, {"cls": ara, "n": 1}]})
    assert port.logged("tm_engage_losses")[-1]["lost"] == "2R Castile + 1R Aragon"

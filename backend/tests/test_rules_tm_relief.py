"""TM relief forces (castle/games/tm/battle.py, 15.2 of the printed rulebook):
a formation entering a fortified space where its own power is besieged. On the
real map, with fixed dice."""
import pytest

from app.castle.games.tm import engagement as E
from app.castle.games.tm import sieges as SG
from tests.test_rules_tm_engagement import D, Fake, _board, _find, _walk


def _relief(n_relief=2, n_inside=2, n_besiegers=3):
    """Castilians besiege a Portuguese-held fortification with Portuguese inside;
    a Portuguese relief force comes from next door."""
    from app.castle import deck_engine as de
    frm, to, side, other = _find("fortified")
    gv = _board(portugal=[(frm, n_relief, None), (to, n_inside, None)], castile=[(to, n_besiegers, None)])
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), to, "portugal")
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), frm, "portugal")
    gv = SG.record(gv, to, "spain", ["castile"], "portugal", ["portugal"], 1, 0)
    return gv, frm, to


def _units(port, sid, power):
    f = E.land_at(port._gv, sid).get(power)
    return E.n_units(f["units"]) if f else 0


def _run(gv, frm, to, dice, join=None, answers=None, stop=()):
    port = Fake(gv, dice=dice)
    st = E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t")
    a = {"relief": ("relief", {"picks": join} if join is not None else {})}
    a.update(answers or {})
    st = _walk(port, st, a, stop=("battle",) + tuple(stop))
    return port, st


def test_the_units_inside_join_and_the_relief_force_breaks_the_siege():
    gv, frm, to = _relief(n_relief=2, n_inside=2, n_besiegers=3)
    # attacker: 2 relief + 2 inside = 4 dice (all hit) ; defender 3 + 1 = 4 dice (none)
    port, st = _run(gv, frm, to, dice=[6, 6, 6, 1] + [1, 1, 1, 1])
    start = port.logged("tm_battle_start")[0]
    assert start["relief"] and start["attacker"]["total"] == 4
    assert port.logged("tm_battle_result")[0]["winner"] == "att"
    assert _units(port, to, "castile") == 0 and _units(port, to, "portugal") == 4
    new, ev = SG.check(port._gv, 1)
    assert ev and ev[0]["result"] in ("lifted", "taken") and to not in new["tm_sieges"]


def test_units_held_back_neither_roll_nor_suffer():
    gv, frm, to = _relief(n_relief=2, n_inside=2, n_besiegers=3)
    # only the relief force fights: 2 dice; the defender's 4 dice: 3 hits on the 2 attackers
    port, st = _run(gv, frm, to, dice=[1, 1] + [6, 6, 6, 1], join=[])
    assert len(port.logged("tm_battle_roll")[0]["attacker"]["dice"]) == 2
    assert _units(port, to, "portugal") == 2                     # the two held back are inside again, untouched
    assert not any(m.get("space", "").endswith("~inside") for m in port._gv["tm_markers"])


def test_beaten_with_fewer_hits_those_inside_go_back_and_the_rest_retreat():
    gv, frm, to = _relief(n_relief=3, n_inside=1, n_besiegers=4)
    # attacker 4 dice: 1 hit; defender 5 dice: 2 hits
    port, st = _run(gv, frm, to, dice=[6, 1, 1, 1] + [6, 6, 1, 1, 1],
                    answers={"losses": lambda s: ("losses", {"picks": [{"cls": s["pending"]["avail"][0]["cls"], "n": s["pending"]["n"]}]})})
    assert port.logged("tm_battle_result")[0]["winner"] == "def"
    assert _units(port, to, "portugal") == 1                     # the one that was inside is inside again
    assert _units(port, frm, "portugal") == 1                    # 4 - 2 lost - 1 inside = 1 goes back


def test_beaten_on_equal_hits_the_player_chooses_who_goes_inside_at_most_four():
    gv, frm, to = _relief(n_relief=3, n_inside=1, n_besiegers=4)
    port, st = _run(gv, frm, to, dice=[6, 1, 1, 1] + [6, 1, 1, 1, 1], stop=("b_retreat_ask",),
                    answers={"losses": lambda s: ("losses", {"picks": [{"cls": s["pending"]["avail"][0]["cls"], "n": s["pending"]["n"]}]})})
    assert st["step"] == "b_retreat_ask" and st["pending"]["inside_max"] == 4
    cls = st["pending"]["avail"][0]["cls"]
    with pytest.raises(E.Refused):
        E.answer(port, "portugal", "retreat", {"to": frm, "inside": [{"cls": cls, "n": 5}]})
    st = E.answer(port, "portugal", "retreat", {"to": frm, "inside": [{"cls": cls, "n": 3}]})
    assert _units(port, to, "portugal") == 3 and st["step"] == "done"


def test_a_relief_force_wiped_out_loses_its_leaders():
    gv, frm, to = _relief(n_relief=1, n_inside=1, n_besiegers=4)
    lid = next(i for i, l in D["leaders"].items() if l.get("power") == "portugal" and not l.get("naval"))
    gv["tm_markers"].append({"kind": "leader", "space": frm, "id": lid})
    br = int(D["leaders"][lid].get("battle") or 0)
    port, st = _run(gv, frm, to, dice=[1] * (2 + br) + [6, 6, 6, 1, 1], join=[],
                    answers={"losses": lambda s: ("losses", {"picks": [{"cls": s["pending"]["avail"][0]["cls"], "n": s["pending"]["n"]}]})})
    assert next(m for m in port._gv["tm_markers"] if m.get("id") == lid)["space"] == "dungeon.spain"


def test_a_relief_force_wiped_out_does_not_retreat():
    gv, frm, to = _relief(n_relief=1, n_inside=1, n_besiegers=4)
    port, st = _run(gv, frm, to, dice=[1, 1] + [6, 6, 1, 1, 1])        # both of them join and both are lost
    assert port.logged("tm_battle_result")[0]["winner"] == "def"
    assert _units(port, to, "portugal") == 0 and _units(port, frm, "portugal") == 0
    assert not port.logged("tm_battle_retreat")
    assert "beaten" in port.logged("tm_engage_end")[-1]["result"]

"""TM cards completed in batch C: the Alhambra's assault reroll (TM-001) and the
Morisco Uprising placed as 20.1 says (TM-125)."""
from app.castle import deck_engine as de
from app.castle.games.tm import assault as A, engagement as E, events as EV, sieges as SG
from tests.test_rules_tm_engagement import Fake, _board, _walk
from tests.test_rules_tm_events import FakeHands, _field_of, _gv, _play


def _baza(n_out=4):
    gv = _board(castile=[("baza", n_out, None)])
    gv["tm_markers"].append({"kind": "unit", "space": "baza", "ctype": "nasrid.inf.1", "v": 1, "face": "R"})
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), "baza", "nasrid")
    return SG.record(gv, "baza", "castile", ["castile"], "muslim", ["nasrid"], 1, 0)


def _assault(gv, dice, hands):
    port = Fake(gv, dice=dice, hands=hands)
    port.impulses = lambda p: 1
    return port, A.start(port, "baza", E.picks_of(gv, "baza", ["castile"]), "spain")


def test_the_alhambra_makes_the_attacker_reroll_with_three_fewer_dice():
    port, st = _assault(_baza(n_out=8), [5] * 4 + [1] * 12 + [5], {"muslim": ["TM-001"]})
    st = _walk(port, st, {"a_after": lambda s: ("card", {"nid": "TM-001"}) if s["waiting"][0] == "muslim" else ("pass", {})},
               stop=("battle",))
    roll = port.logged("tm_assault_roll")[0]
    alh = port.logged("tm_assault_alhambra")[0]
    assert alh["before"] == roll["attacker"]["hits"] and len(alh["dice"]) == len(roll["attacker"]["dice"]) - 3
    assert port.hands["muslim"] == []


def test_the_alhambra_is_only_for_a_nasrid_defender():
    port, st = _assault(_baza(), [1] * 20, {"spain": ["TM-001"]})
    st = _walk(port, st, {}, stop=("a_after",))
    assert "TM-001" in st["pending"]["cards"]
    import pytest
    with pytest.raises(E.Refused):
        E.answer(port, "spain", "card", {"nid": "TM-001"})


def _spain_holds(gv, *sids):
    for s in sids:
        de._tm_set_control(gv["tm_markers"], de._tm_board_def(), s, "castile")
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") in ("unit", "leader") and m.get("space") in sids)]
    return gv


def test_morisco_uprising_regulars_and_markers_where_20_1_says():
    port = FakeHands(_spain_holds(_gv(), "malaga", "setenil", "sohail", "zahara"))
    p = _play(port, "TM-125", "france")
    reg = [o["value"] for o in _field_of(p, "reg")["options"]]
    up = [o["value"] for o in _field_of(p, "up")["options"]]
    assert "malaga" in reg and "malaga" not in up and {"setenil", "sohail", "zahara"} <= set(up)
    import pytest
    with pytest.raises(EV.Refused):
        EV.answer(port, "muslim", {"reg": ["setenil"], "up": ["setenil"]})
    EV.answer(port, "muslim", {"reg": ["malaga", "setenil"], "up": ["sohail", "zahara"]})
    gv = port._gv
    b = E.board(gv, 1)
    assert all(b.controller(s) == "nasrid" for s in ("malaga", "setenil", "sohail", "zahara"))
    regs = [m["space"] for m in gv["tm_markers"] if m.get("ctype") == "morisco.reg.1"]
    ups = [m["space"] for m in gv["tm_markers"] if m.get("type") == "moriscos_up"]
    assert sorted(regs) == ["malaga", "setenil"] and sorted(ups) == ["sohail", "zahara"]
    lost = {m["space"] for m in gv["tm_markers"] if m.get("kind") == "control" and m.get("power") == "nasrid" and m.get("lost")}
    assert lost == {"setenil", "sohail"}            # Nasrid non-key home spaces: not home spaces until the Winter


def test_morisco_regulars_both_in_one_space_and_only_two_of_them():
    gv = _spain_holds(_gv(), "malaga", "setenil")
    gv["tm_markers"].append({"kind": "unit", "space": "albox", "ctype": "morisco.reg.1", "v": 1})
    gv["tm_markers"].append({"kind": "unit", "space": "albox", "ctype": "morisco.reg.1", "v": 1})
    port = FakeHands(gv)
    _play(port, "TM-125", "france")
    EV.answer(port, "muslim", {"reg": ["setenil"], "up": []})
    regs = [m["space"] for m in port._gv["tm_markers"] if m.get("ctype") == "morisco.reg.1"]
    assert regs == ["setenil", "setenil"]

"""21.7 and the Papacy addendum: Papal land units never leave the Papal home spaces (but in
Cesare Borgia's formation when he serves the Papacy's ally, and in the Muslim's Borgia
regime). The audit of 16 Dec 2026 wintered Papal regulars from Rome in Gibraltar."""
import copy

from app.castle import deck_engine as de
from app.castle.games.tm import battle as B
from app.castle.games.tm import movecheck as C
from app.castle.games.tm import winter_home as WH

D = de._tm_board_def()
REG = "papacy.reg.2-1"


def _gv(ally="france"):
    return {"tm_board": True, "tm_markers": copy.deepcopy(D["initial"]), "papacy_ally": ally}


def _papal_warning(gv, frm, to, picks):
    return any("Papal home spaces" in w for w in C.check(gv, 2, frm, to, picks)["hard"])


def test_papal_units_do_not_move_out_of_the_papal_home_spaces():
    gv = _gv()
    pick = [{"cls": "papacy|reg|", "n": 1}]
    assert _papal_warning(gv, "rome", "siena", pick)
    assert not _papal_warning(gv, "rome", "ancona", pick)              # Ancona is a Papal home space
    # with Borgia serving the Papacy's ally, his formation may leave
    gv["tm_markers"].append({"kind": "leader", "id": "borgia", "space": "rome"})
    gv["tm_borgia_by"] = "france"
    assert not _papal_warning(gv, "rome", "siena", pick + [{"item": {"kind": "leader", "id": "borgia"}}])
    assert _papal_warning(gv, "rome", "siena", pick)                   # without him, not
    gv["tm_borgia_by"] = "spain"                                       # Borgia serves another power
    assert _papal_warning(gv, "rome", "siena", pick + [{"item": {"kind": "leader", "id": "borgia"}}])


def test_papal_units_retreating_out_of_the_papal_home_spaces_are_eliminated():
    gv = _gv()
    regs = [{"cls": "papacy|reg|", "n": 2}]
    assert B._papal_stay_home(gv, "siena", regs)
    assert not B._papal_stay_home(gv, "ancona", regs)
    assert not B._papal_stay_home(gv, "siena", [{"cls": "france|reg|", "n": 2}])
    gv["tm_borgia_by"] = "france"
    assert not B._papal_stay_home(gv, "siena", regs + [{"item": {"kind": "leader", "id": "borgia"}}])


def test_papal_units_winter_in_the_papal_home_spaces_only():
    gv = _gv()                                    # the Papacy allied to France: French markers on its spaces
    sts = {s["space"]: s for s in WH.stacks(gv, 1, "france") if s["power"] == "papacy"}
    assert "rome" not in sts                      # in Rome, a Papal home key under the ally's marker: they stay
    assert sts["ravenna"]["home"] == ["rome"] and sts["ravenna"]["stay"] == 1
    assert WH.home_keys(gv, 1, "papacy") == ["rome"]                   # never the ally's keys
    # Rome the Muslim's: Ravenna takes them without limit
    de._tm_set_control(gv["tm_markers"], D, "rome", "north_africa")
    gv["tm_markers"] += [{"kind": "unit", "space": "ravenna", "ctype": REG, "v": 2} for _ in range(3)]
    sts = {s["space"]: s for s in WH.stacks(gv, 1, "france") if s["power"] == "papacy"}
    assert "ravenna" not in sts and "ravenna" in WH.home_keys(gv, 1, "papacy")


def test_an_allied_minor_s_units_stay_in_its_home_key_under_the_ally_s_marker():
    """The same reading for every minor: Venice's units in Venice under French markers
    are in their own home key."""
    from app.castle.games.tm import minors as MN
    gv, _j = MN.apply(_gv(), "venice", "event", "france", None, {}, lambda n: [6] * n, 2)
    assert de._TmBoard(type("G", (), {"game_variables": gv})(), 2).controller("venice") == "france"
    assert not [s for s in WH.stacks(gv, 2, "france") if s["power"] == "venice" and s["space"] == "venice"]

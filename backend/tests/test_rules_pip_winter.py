"""PIP Winter: the rules' decisions, without the database (castle/games/pip/winter.py)."""
from app.castle.games.pip import winter as W


class Dice:
    def __init__(self, *v):
        self.v = list(v)

    def die(self, why=""):
        return self.v.pop(0)


def test_plunder_off_religious_free_minors_back_major_alliances_end():
    ms = [{"kind": "plunder", "space": "x"}, {"kind": "unit", "space": "y"}, {"kind": "plunder"}]
    kept, n = W.clear_plunder(ms)
    assert n == 2 and kept == [{"kind": "unit", "space": "y"}]
    stems = {"arch": {"a": {"committed": True}, "b": {"committed": False}}, "rome": {"committed": True},
             "patr": "not a dict", "caliph": {}}
    assert W.uncommit_religious(stems) and not stems["arch"]["a"]["committed"] and not stems["rome"]["committed"]
    assert not W.uncommit_religious(stems)
    mins = {"venice": {"resolved": True, "init": {"hre": 1}, "infl": {"hre": 3}}, "x": {"resolved": False}}
    assert W.reset_resolved_minors(mins) and mins["venice"] == {"resolved": False, "init": {"hre": 1}, "infl": {"hre": 1}}
    d = {"hre:papacy": "allied", "hre:crusade": "allied", "seljuk:byzantium": "war", "normandy:venice": "allied"}
    assert W.cancel_major_alliances(d)
    assert d == {"hre:papacy": "none", "hre:crusade": "allied", "seljuk:byzantium": "war", "normandy:venice": "allied"}


def test_mortality_and_succession():
    from app.castle.deck_engine import PIP_RULER_MORTALITY
    ruler, (turn, thr) = next((r, e[0]) for r, e in PIP_RULER_MORTALITY.items() if e and e[0][1] < 6)
    assert W.mortality_roll(ruler, turn, Dice(thr)) == (True, True, thr, thr)          # dies on 1..threshold
    assert W.mortality_roll(ruler, turn, Dice(thr + 1)) == (True, False, thr + 1, thr)
    assert W.mortality_roll(ruler, 99, Dice()) == (False, False, None, None)           # no entry this Winter
    auto = next(((r, t, m) for r, es in PIP_RULER_MORTALITY.items() for t, m in es if m >= 6), None)
    if auto:
        assert W.mortality_roll(auto[0], auto[1], Dice()) == (True, True, None, auto[2])  # no die rolled
    assert W.successor("papacy", "anyone") == "conclave"
    assert W.successor("hre", "no-such-ruler") == "regency"


def test_william_ii_dies_naturally_and_robert_ii_follows():
    """William II: 1-3 in Turn 4's Winter, automatic in Turn 5's; Robert II next."""
    assert W.mortality_roll("william_ii", 3, Dice()) == (False, False, None, None)
    assert W.mortality_roll("william_ii", 4, Dice(3)) == (True, True, 3, 3)
    assert W.mortality_roll("william_ii", 4, Dice(4)) == (True, False, 4, 3)
    assert W.mortality_roll("william_ii", 5, Dice()) == (True, True, None, 6)
    assert W.successor("normandy", "william_ii") == "robert_ii"

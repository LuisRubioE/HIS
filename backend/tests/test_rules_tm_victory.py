"""TM Victory Determination (22): the rules' decisions (castle/games/tm/victory.py)."""
from app.castle.games.tm import victory as V


def test_standard_domination_and_time_limit_with_ties_back_in_time():
    rec = {"3": {"spain": 30, "france": 31}, "4": {"spain": 48, "france": 48, "muslim": 10}}
    assert V.check_victory(rec, 4, 7) == {"type": "standard", "winners": ["france"]}
    assert V.check_victory({"4": {"spain": 30, "france": 23}}, 4, 7) == {"type": "domination", "winners": ["spain"]}
    assert V.check_victory({"4": {"spain": 30, "france": 24}}, 4, 7) is None
    assert V.check_victory({"3": {"spain": 30, "france": 20}}, 3, 7) is None          # not before Turn 4
    assert V.check_victory({"7": {"spain": 20, "france": 20}, "6": {"spain": 19, "france": 18}}, 7, 7) == \
        {"type": "time_limit", "winners": ["spain"]}


def test_overruled_by_the_moderator():
    gv = {"tm_victory_overruled": [{"turn": 4, "type": "phase"}, {"turn": 5, "type": "automatic", "player": "spain"}]}
    assert V.overruled(gv, "phase", 4) and not V.overruled(gv, "phase", 5)
    assert V.overruled(gv, "automatic", 5, "spain") and not V.overruled(gv, "automatic", 5, "france")


def test_the_vp_of_the_victory_phase():
    assert V.nasrid_resistance({}, 4) is None
    assert V.nasrid_resistance({"tm_nasrid_resistance": [5]}, 6) == [5, 6]
    assert V.nasrid_resistance({"tm_nasrid_resistance": [5, 6]}, 6) is None             # once a turn
    assert V.nasrid_resistance({"nasrids_surrender": True}, 6) is None
    assert V.barcelona_turns({"tm_barcelona_vp_turns": ["2"]}, 3) == [2, 3]
    assert V.barcelona_turns({"tm_barcelona_vp_turns": [3]}, 3) is None
    assert [V.lord_of_italy(n, {}) for n in (4, 5, 6, 7, 8)] == [0, 1, 2, 2, 3]
    assert V.lord_of_italy(8, {"5": {"held": 8, "vp": 3}}) == 2                         # all eight: 3 only the first time

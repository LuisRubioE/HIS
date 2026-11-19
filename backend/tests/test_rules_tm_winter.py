"""TM Winter (18): the rules' decisions, without the database
(castle/games/tm/winter.py)."""
from app.castle.games.tm import winter as W


def test_resolved_minors_go_back_to_their_start_but_never_for_their_aggressor():
    mins = {"venice": {"resolved": True, "init": {"france": 2, "muslim": 1}, "infl": {"france": 0, "muslim": 3},
                       "banned": ["muslim"]},
            "genoa": {"resolved": False, "infl": {"portugal": 1}},
            "naples": {"resolved": True, "infl": {"spain": 2}}}
    assert W.reset_resolved_minors(mins) == ["venice", "naples"]
    assert mins["venice"]["infl"] == {"france": 2, "muslim": 0} and not mins["venice"]["resolved"]
    assert mins["genoa"] == {"resolved": False, "infl": {"portugal": 1}}          # untouched
    assert mins["naples"]["infl"] == {"spain": 2} and mins["naples"]["resolved"] is False


def test_the_arabic_seal_turns_to_its_normal_side():
    ms = [{"kind": "control", "space": "malaga", "power": "spain", "special": True},
          {"kind": "control", "space": "ronda", "power": "spain"},
          {"kind": "unit", "space": "malaga", "special": True}]
    assert W.clear_nasrid_home_seals(ms) == ["malaga"]
    assert "special" not in ms[0] and ms[2]["special"] is True                  # only control markers
    assert W.clear_nasrid_home_seals(ms) == []


def test_alliances_between_majors_end_wars_and_minors_stay():
    ms = [{"kind": "piece", "type": "allied", "space": "dip.portugal.france"},
          {"kind": "piece", "type": "allied", "space": "dip.spain.france", "face": "back"},     # a war
          {"kind": "piece", "type": "allied", "space": "dip.spain.venice"},                    # with a minor
          {"kind": "unit", "space": "x"}]
    kept, removed = W.end_major_alliances(ms)
    assert removed == 1 and kept == ms[1:]

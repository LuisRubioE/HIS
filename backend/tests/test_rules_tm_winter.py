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


def _board(extra, **gv):
    import copy
    from app.castle.deck_engine import _tm_board_def
    return dict({"tm_board": True, "tm_markers": list(extra) + copy.deepcopy(_tm_board_def()["initial"])}, **gv)


def test_upkeep_orders_plague_moriscos_and_markers_off():
    from app.castle.deck_engine import _TM_ORDER_SPACES
    s = "melilla"                                   # an order space in play from turn 1 (not Berber)
    assert s in _TM_ORDER_SPACES
    from app.castle.deck_engine import _tm_board_def
    d = _tm_board_def()
    taken = {m.get("space") for m in d["initial"]}
    empty = next(x for x, sp in sorted(d["spaces"].items()) if x not in taken and not sp.get("berber"))
    dice = iter([6, 5, 1, 2])
    gv = _board([{"kind": "control", "space": s, "power": "castile"},
                 {"kind": "unit", "space": s, "ctype": "castile.order.1", "v": 1},
                 {"kind": "status", "type": "plague", "space": empty},
                 {"kind": "unit", "space": empty, "ctype": "castile.inf.1", "face": "R", "v": 3},
                 {"kind": "piece", "type": "loan_spain", "space": "x"},
                 {"kind": "piece", "type": "admin_france", "space": "y"}],
                tm_vp={"corsairs": 4})
    info, ms = W.upkeep(gv, 3, lambda n: [next(dice) for _ in range(n)])
    assert info["orders"]["dice"] == [6] and info["orders"]["after"] == 3 and gv["tm_vp"]["corsairs"] == 3
    rows = info["plague"][0]["rolls"]
    assert rows[0]["dice"] == [5, 1, 2] and rows[0]["lost"] == 1 and info["back_turn"] == 5
    assert not any(m.get("type") == "plague" for m in ms)
    assert info["removed"] == {"loans": 1, "admin": 1}
    assert not any(str(m.get("type", "")).startswith(("loan_", "admin_")) for m in ms)


def test_upkeep_with_nothing_to_do_says_only_the_turn():
    info, ms = W.upkeep(_board([]), 2, lambda n: [1] * n)
    assert info == {"turn": 2}

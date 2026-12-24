"""2.4: a space split between two home powers is a home space for whichever holds it (actions._home_spaces)."""
import copy

from app.castle import deck_engine as de
from app.castle.games.tm import actions as A

D = de._tm_board_def()


def _gv(empty=(), **extra):
    ms = [m for m in copy.deepcopy(D["initial"]) if m.get("space") not in empty]
    return dict({"tm_board": True, "tm_markers": ms}, **extra)


def _homes(gv, player, turn=3):
    return dict(A._home_spaces(gv, turn, player))


def test_castile_recruits_in_a_beltranejo_space_it_holds():
    gv = _gv(empty=("toledo",))
    de._tm_set_control(gv["tm_markers"], D, "toledo", "castile")
    assert _homes(gv, "spain").get("toledo") == "castile"


def test_the_nasrids_in_zahara_and_north_africa_in_algiers_only_after_the_regency():
    gv = _gv(empty=("zahara", "algiers"))
    de._tm_set_control(gv["tm_markers"], D, "zahara", "nasrid")
    assert _homes(gv, "muslim").get("zahara") == "nasrid"
    de._tm_set_control(gv["tm_markers"], D, "algiers", "north_africa")
    assert "algiers" not in _homes(gv, "muslim", 4)
    gv["algiers_regency"] = True
    assert _homes(gv, "muslim", 4).get("algiers") == "north_africa"      # TM-033 is a Turn 4 card
    assert "oran" not in _homes(gv, "muslim") and _homes(gv, "muslim", 4).get("oran") == "north_africa"   # 20.2


def test_no_catalan_recruits_after_the_surrender():
    gv = _gv()
    assert _homes(gv, "france").get("barcelona") == "catalonia"
    gv["catalans_surrender"] = True
    assert "barcelona" not in _homes(gv, "france")

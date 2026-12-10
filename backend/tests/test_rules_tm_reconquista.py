"""TM 20.1 Control Markers in Nasrid Home Spaces, on the server (deck_engine._tm_set_control):
the rules' own example (Loja, Baza, Albox), and recruiting where the home property is lost."""
import copy

from app.castle import deck_engine as de
from app.castle.games.tm import actions as A

D = de._tm_board_def()


def _ctl(ms, sid):
    return [m for m in ms if m.get("kind") == "control" and m.get("space") == sid]


def test_the_nasrid_home_spaces_with_reconquista_markers():
    assert sorted(s for s, sp in D["spaces"].items() if de._tm_nasrid_home(sp)) == \
        ["albox", "alhama", "baza", "guadix", "loja", "setenil", "sohail"]


def test_the_rules_example():
    ms = []
    # Portugal captures Loja; Spain captures Baza and Albox: special Spanish markers
    de._tm_set_control(ms, D, "loja", "portugal")
    de._tm_set_control(ms, D, "baza", "castile")
    de._tm_set_control(ms, D, "albox", "castile")
    assert _ctl(ms, "loja")[0]["power"] == "portugal"
    assert _ctl(ms, "baza")[0].get("special") and _ctl(ms, "albox")[0].get("special")
    # Winter: Baza's marker turned to the normal side
    _ctl(ms, "baza")[0].pop("special")
    # The Nasrids recapture Loja (marker removed: home again) and Baza (a Nasrid marker: home lost)
    de._tm_set_control(ms, D, "loja", "nasrid")
    de._tm_set_control(ms, D, "baza", "nasrid")
    assert _ctl(ms, "loja") == []
    assert _ctl(ms, "baza") == [{"kind": "control", "space": "baza", "power": "nasrid", "shape": "hex", "lost": True}]
    # Albox recaptured that turn: the special marker removed
    de._tm_set_control(ms, D, "albox", "nasrid")
    assert _ctl(ms, "albox") == []
    # Spain retaking Baza from a Nasrid marker: a normal Spanish marker
    de._tm_set_control(ms, D, "baza", "aragon")
    assert _ctl(ms, "baza") == [{"kind": "control", "space": "baza", "power": "spain", "shape": "hex"}]


def test_the_nasrid_surrender_places_normal_markers():
    ms = []
    de._tm_set_control(ms, D, "guadix", "castile", reconquista=False)
    assert not _ctl(ms, "guadix")[0].get("special")


def test_no_nasrid_recruits_where_the_home_property_is_lost():
    gv = {"tm_board": True, "tm_markers": copy.deepcopy(D["initial"])}
    homes = lambda: {s for s, _p in A._home_spaces(gv, 2, "muslim")}
    assert "baza" in homes()
    gv["tm_markers"].append({"kind": "control", "space": "baza", "power": "nasrid", "shape": "hex", "lost": True})
    assert "baza" not in homes()

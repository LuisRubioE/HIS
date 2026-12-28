"""TM, the owner's rulings of 28 December 2026, block 4 of the fourth audit's questions: the Headlines whose event is
for another moment, and Italian Renaissance as a Headline (docs/CASTLE_FASE2_DISENO.md, section 87)."""
import pytest

from app.castle.games.tm import events as EV
from app.castle.games.tm import impulses as IMP
from tests.test_tm_audit2_c import table  # noqa: F401 (the fixture)

OTHERS = (("france", "TM-081", "TM-093"),)


def _end(t, status=200):
    return t.call("spain", "POST", "/tm/headlines/end-impulse", status)


def _france(t, shift="no", houses=()):
    p = EV.pending(t.gv)
    assert p["nid"] == EV.REN_LATER and p["asks"] == "france"
    t.answer("france", shift=[shift], houses=list(houses))


@pytest.mark.parametrize("nid", ["TM-074", "TM-097"])
def test_a_headline_for_another_moment_is_taken_and_does_nothing(table, nid):
    t = table()
    t.headlines(("spain", nid, "TM-055"), *OTHERS, turn=3)
    t.headline("spain")
    assert EV.pending(t.gv) is None and not t.left("spain")
    assert t.phase().current_rank == 2 and t.state_of(nid) == "discarded"


def _renaissance(t):
    t.headlines(("spain", "TM-080", "TM-055"), *OTHERS, turn=4)
    t.card("TM-108", "spain", "in_hand")
    t.card("TM-053", "spain", "in_hand")
    t.headline("spain")
    assert t.left("spain") == 2 and (t.phase().extra_state or {}).get("waiting") == "spain"


def test_italian_renaissance_as_a_headline_gives_its_new_impulse_there(table):
    t = table()
    _renaissance(t)
    assert t.why("spain", "TM-108", "ops") is None and t.why("spain", "TM-053", "ops") is None       # any card of the hand
    assert t.why("france", "TM-093", "ops")
    t.play("spain", "TM-108", "ops")
    assert t.left("spain") and t.why("spain", "TM-053", "ops")                                      # one, no more
    assert EV.pending(t.gv) is None                                                               # France: after that impulse
    _end(t)
    assert t.phase().current_rank == 1 and (t.phase().extra_state or {}).get("waiting") == "spain"
    _france(t)
    es = t.phase().extra_state or {}
    assert t.phase().current_rank == 2 and not es.get("waiting") and not es.get("ended")
    assert EV.REN not in t.gv and IMP.headline_player(t.gv["tm_impulse"], 4) is None
    assert t.state_of("TM-108") == "discarded" and t.state_of("TM-053") == "in_hand"


def test_italian_renaissance_without_the_new_card(table):
    """The segment ended with nothing more played: France still has its choice, and is asked once."""
    t = table()
    _renaissance(t)
    _end(t)
    _france(t)
    assert t.phase().current_rank == 2 and EV.pending(t.gv) is None and EV.REN not in t.gv


def test_the_new_card_may_be_an_event(table):
    t = table()
    _renaissance(t)
    t.card("TM-083", "spain", "in_hand")
    assert t.why("spain", "TM-083", "event") is None
    t.card("TM-124", "spain", "in_hand")
    assert "Action Phase only" in t.why("spain", "TM-124", "event")                # still a Headline segment

"""TM, the owner's rulings of 28 December 2026, block 4 of the fourth audit's questions: the Headlines whose event is
for another moment, and Italian Renaissance as a Headline (docs/CASTLE_FASE2_DISENO.md, section 87)."""
import pytest

from app.castle.games.tm import events as EV
from app.castle.games.tm import impulses as IMP
from tests.test_tm_audit2_c import table  # noqa: F401 (the fixture)
from tests.test_tm_audit2_e import give  # noqa: F401 (the fixture)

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


def test_boarding_and_capture_only_just_before_a_naval_combat():
    """A table's request (28 Dec 2026): the condition leaves out the pauses between actions, which stop
    for everybody whose card could be played."""
    from app.castle.games.tm import windows as W
    assert W.clean_rules([{"fight": True, "movers": ["spain"]}, {"fight": "yes"}]) == [{"fight": True, "movers": ["spain"]}]
    assert W.COND_PARTS["boarding"] == ("fight", "movers")
    gv = lambda *rules: {"tm_window_cfg": {"muslim": {"boarding": W.stored("held", list(rules))}}}
    holds = lambda p, c: c == "TM-049"
    st = lambda step, mover="spain": {"step": step, "mover": mover, "to": "alboran", "picks": [], "turn": 3,
                                      "pending": {"cards": ["TM-049"]}}
    asked = lambda g, *a: W.wants(g, st(*a), "muslim", holds)
    assert asked(gv(), "i_board") and asked(gv(), "n_board")                       # no conditions: as always
    assert not asked(gv({"fight": True}), "i_board") and asked(gv({"fight": True}), "n_board")
    assert not asked(gv({"fight": True, "movers": ["france"]}), "n_board")
    assert asked(gv({"fight": True}, {"movers": ["spain"]}), "i_board")            # any one rule is enough


def test_that_condition_asks_before_the_combat_of_a_real_naval_move(new_game, player_api, db, give):
    from tests.test_tm_audit2_e import _api, _engage, _move, _phase, _sea
    game, ps = _phase(new_game, db)
    give(game, ps["muslim"], "TM-049", "Boarding and Capture", "response")
    _sea(db, game, ps)
    me, path = _api(player_api, "muslim"), f"/games/{game.id}/tm/window-config"
    me("POST", path, params={"faction": "muslim"},
       json={"settings": {"boarding": "held"}, "conditions": {"boarding": [{"fight": True}]}})
    got = me("GET", path, params={"faction": "muslim"}).json()
    assert got["conditions"]["boarding"] == [{"fight": True}] and got["cond_parts"]["boarding"] == ["fight", "movers"]
    _move(player_api, "spain", game.id, "cartagena", "alboran", [{"cls": "spain|ns|S", "n": 2}])
    st = _engage(player_api, db, game, ("n_board", "done"))
    assert st["step"] == "n_board" and st["waiting"] == ["muslim"]

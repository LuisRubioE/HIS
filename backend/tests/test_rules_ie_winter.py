"""IE end of turn: the rules' decisions, without the database (castle/games/ie/winter.py)."""
from app.castle.games.ie import winter as W


def test_the_turn_tracks_go_back_to_zero():
    assert W.chain_reset({"chain_cp": 0, "chain_count": 0}) is None and W.chain_reset(None) is None
    extra, freed, cards = W.chain_reset({"chain_cp": 3, "chain_count": 2, "keep": 1})
    assert (extra, freed, cards) == ({"chain_cp": 0, "chain_count": 0, "keep": 1}, 3, 2)
    assert W.industrialization_reset({"industrialization": 0}) is None
    assert W.industrialization_reset({"industrialization": 4, "keep": 1}) == ({"industrialization": 0, "keep": 1}, 4)


def test_card_markers_leave_the_displays_not_the_turn_track():
    ms = [{"type": "card_plus", "space": "pd.uk"}, {"type": "card_minus", "space": "turn.3"},
          {"type": "army", "space": "pd.uk"}]
    keep, n = W.card_markers_after_deal(ms)
    assert n == 1 and keep == ms[1:]


def test_the_great_war_track():
    assert W.next_war_turn(0, 5) == 1 and W.next_war_turn(4, 5) == 5 and W.next_war_turn(5, 5) is None

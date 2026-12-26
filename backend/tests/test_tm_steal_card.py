"""6.1: "Home Cards can never be taken from a power's hand when a random draw is
required (either by Event card play, diplomatic agreement, or piracy)"; the Papal
Bull "may never be drawn by another player". The audit of 16 Dec 2026: TM-127
(Bartolomé de las Casas) took a Home card from Spain, and giving it back failed with
a server error."""
from types import SimpleNamespace as NS

from app.castle import deck_engine as de
from app.castle.games.tm.engagement_db import DbPort


def _card(i, kind="event", home=None):
    return NS(id=i, held_by_player_id=1, card=NS(is_home_card=None, card_type=kind, home_card_faction=home))


class _Rng:
    def __init__(self):
        self.seen = None

    def choice(self, items, key=None, why=""):
        self.seen = [key(x) for x in items]
        return items[0]


def test_home_cards_the_papal_bull_and_headline_cards_are_never_drawn(monkeypatch):
    hand = [_card(1, "home", "spain"), _card(2, "home", "papacy"), _card(3), _card(4)]
    port = DbPort(NS(flush=lambda: None), NS(game_type_code="tm", id=1), 1, "x")
    port._rng = _Rng()
    monkeypatch.setattr(port, "_hand", lambda f: hand)
    monkeypatch.setattr(port, "_resources", lambda f: [])
    monkeypatch.setattr(port, "_player", lambda f: NS(id=2, passed_current_turn=False))

    def reserved(db, game, inst):
        if inst.id == 4:
            raise ValueError("reserved")
    monkeypatch.setattr(de, "_tm_assert_not_reserved_in_headlines", reserved)
    assert port.steal_card("spain", "portugal") == 3
    assert port._rng.seen == [3]
    hand[:] = hand[:2]
    assert port.steal_card("spain", "portugal") is False

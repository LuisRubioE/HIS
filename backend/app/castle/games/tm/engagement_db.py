"""The database side of games/tm/engagement.py: the game's variables, its
players, the dice, the hands and the journal."""
from datetime import datetime, timezone
from typing import List, Optional

from ... import deck_engine as de
from ... import models as m
from ...rng import rng_for
from ..common.cards import ACTION_TO_STATE
from . import engagement as E
from .engagement import IMPULSE


class Paused(Exception):
    """The card just played waits for a possible Witchcraft (deck_engine.tm_hold_window_card):
    nothing else has been done, and the state is to be kept."""


class DbPort:
    pause_as: Optional[dict] = None        # how to play again the card being played, if it is held (tm_play_window_card)

    def __init__(self, db, game, uid, uname):
        self.db, self.game, self.uid, self.uname = db, game, uid, uname
        self._rng = None

    def gv(self) -> dict:
        return dict(self.game.game_variables or {})

    def turn(self) -> int:
        return self.game.current_turn or 1

    def players(self) -> List[str]:
        have = {p.faction for p in self.game.players if p.status == "confirmed"}
        return [f for f in IMPULSE if f in have]

    def save_gv(self, gv: dict) -> None:
        de._tm_save_gv(self.db, self.game, gv)

    def log(self, action_type: str, data: dict) -> None:
        de._log(self.db, self.game.id, self.turn(), self.uid, self.uname, action_type, data)

    def roll(self, n: int, why: str) -> List[int]:
        if self._rng is None:
            self._rng = rng_for(self.db, self.game)
        return self._rng.dice(n, why=why)

    def shuffled(self, items: list, why: str) -> list:
        if self._rng is None:
            self._rng = rng_for(self.db, self.game)
        return self._rng.shuffled(items, why=why)

    def impulses(self, faction: str) -> int:
        """The player's impulses this turn so far: cards played and passes (no
        impulse is tracked until PR 9; this is the stand-in 15.1 needs)."""
        return impulses_of(self.db, self.game, faction)

    def _player(self, faction: str):
        return next((p for p in self.game.players if p.faction == faction and p.status == "confirmed"), None)

    def _card(self, faction: str, nid: str):
        pl = self._player(faction)
        if pl is None:
            return None
        return (self.db.query(m.CastleGameCardInstance).join(m.CastleCard, m.CastleGameCardInstance.card_id == m.CastleCard.id)
                .filter(m.CastleGameCardInstance.game_id == self.game.id, m.CastleGameCardInstance.state == "in_hand",
                        m.CastleGameCardInstance.held_by_player_id == pl.id, m.CastleCard.card_natural_id == nid,
                        m.CastleGameCardInstance.id.notin_(E.stolen(self.game.game_variables, self.game.current_turn or 1))).first())

    def war_card_over(self, nid: str) -> Optional[str]:
        """A Foreign War won (20.9): its card leaves the table for its pile, by the card's
        own rule (TM-016 and TM-017: discarded the first time, removed the second;
        TM-024: always discarded). The pile it went to, or None if it was not on the table."""
        inst = (self.db.query(m.CastleGameCardInstance).join(m.CastleCard, m.CastleGameCardInstance.card_id == m.CastleCard.id)
                .filter(m.CastleGameCardInstance.game_id == self.game.id, m.CastleGameCardInstance.state == "in_play",
                        m.CastleCard.card_natural_id == nid).first())
        if inst is None:
            return None
        allowed = de.valid_resolve_actions(self.db, inst) or ["discard"]
        action = "remove" if allowed == ["remove"] else "discard"
        de.resolve_active_event(self.db, self.game, inst, action, self.uid, self.uname or "CASTLE",
                                notes="the Foreign War is over (20.9)")
        return "removed" if action == "remove" else "discarded"

    def holds(self, faction: str, nid: str) -> bool:
        return self._card(faction, nid) is not None

    def play_out(self, faction: str, nid: str) -> str:
        inst = self._card(faction, nid)
        if self.pause_as and de.tm_hold_window_card(self.db, self.game, faction, inst, self.pause_as, self.uid, self.uname):
            raise Paused()
        inst.state = ACTION_TO_STATE.get(inst.card.after_event_action, "discarded")
        if inst.state == "in_play":
            inst.state = "discarded"
        home = de._is_home(inst.card)
        if not home:                          # a used Home card stays its owner's (6.1)
            inst.held_by_player_id = None
        inst.played_at = datetime.now(timezone.utc)
        self.db.flush()
        if home:                              # 6.1: two Home cards a turn, the Alhambra in an assault too
            de._tm_note_hc_play(self.db, self.game, faction, self.turn(), self.uid, self.uname or "CASTLE", inst.card)
        return inst.card.name


    # ── piracy (games/tm/piracy.py): the target's hand, cards or resources (6.3) ──
    def _hand(self, faction: str):
        pl = self._player(faction)
        if pl is None:
            return []
        return (self.db.query(m.CastleGameCardInstance)
                .filter(m.CastleGameCardInstance.game_id == self.game.id, m.CastleGameCardInstance.state == "in_hand",
                        m.CastleGameCardInstance.held_by_player_id == pl.id,
                        ~m.CastleGameCardInstance.deck_type.in_(("naval", "caravan")))
                .order_by(m.CastleGameCardInstance.id).all())

    def _drawable(self, inst) -> bool:
        c = inst.card
        if c is None or c.is_home_card or (c.card_type or "") == "home" or c.home_card_faction:
            return False
        try:
            de._tm_assert_not_reserved_in_headlines(self.db, self.game, inst)
        except ValueError:
            return False
        return True

    def has_cards(self, faction: str) -> bool:
        """A card in hand other than the Home Card (the Combat card window, windows.ALWAYS)."""
        return any(i.card is not None and not i.card.is_home_card and (i.card.card_type or "") != "home" for i in self._hand(faction))

    def _resources(self, faction: str):
        """The CP resources in the player's Warehouse: part of the hand for a random draw (6.3)."""
        pl = self._player(faction)
        if pl is None:
            return []
        return (self.db.query(m.CastleGameCardInstance)
                .filter(m.CastleGameCardInstance.game_id == self.game.id, m.CastleGameCardInstance.state == "in_hand",
                        m.CastleGameCardInstance.held_by_player_id == pl.id,
                        m.CastleGameCardInstance.deck_type.in_(("naval", "caravan")))
                .order_by(m.CastleGameCardInstance.id).all())

    def _draw_pile(self, faction: str) -> list:
        """6.3: "If the target has more cards than resources, draw randomly from the cards";
        with "more resources than cards, or an equal number", from the resources. Only the cards
        that may be drawn count (6.1: never the Home cards or the Papal Bull)."""
        cards = [i for i in self._hand(faction) if self._drawable(i)]
        res = self._resources(faction)
        return cards if len(cards) > len(res) else res

    def hand_size(self, faction: str) -> int:
        """How many draws the hand can give (16.4: no award without benefit)."""
        return sum(1 for i in self._hand(faction) if self._drawable(i)) + len(self._resources(faction))

    def draw_to_hand(self, faction: str, deck_type: str) -> bool:
        """The next card of a deck (main, or the naval resource pool) to a player's hand,
        unnamed in the journal (it is secret there); a resource is revealed (6.3), and only
        the CP ones stay. The reveal writes the game's state: read it again after this."""
        pl = self._player(faction)
        if pl is None:
            return False
        inst = (self.db.query(m.CastleGameCardInstance)
                .filter(m.CastleGameCardInstance.game_id == self.game.id, m.CastleGameCardInstance.deck_type == deck_type,
                        m.CastleGameCardInstance.state == "in_deck")
                .order_by(m.CastleGameCardInstance.draw_order.asc().nullslast(), m.CastleGameCardInstance.id).first())
        if inst is None:
            return False
        inst.state = "in_hand"
        inst.held_by_player_id = pl.id
        inst.drawn_at = datetime.now(timezone.utc)
        self.db.flush()
        if deck_type in ("naval", "caravan"):
            de._tm_resource_arrives(self.db, self.game, inst, faction, self.uid, self.uname)
        else:
            de._wake(self.db, self.game, pl, self.uid, self.uname, inst)
        return True

    def steal_card(self, from_faction: str, to_faction: str) -> bool:
        """A card or a resource (6.3, _draw_pile) of from_faction's hand, drawn at random (the verifiable dice), to to_faction's.
        6.1: "Home Cards can never be taken from a power's hand when a random draw is
        required (either by Event card play, diplomatic agreement, or piracy)", nor the
        Papal Bull ("This card may never be drawn by another player"); nor a card set
        down for the Headlines (the audit of 16 Dec 2026: TM-127 took a Home card, and
        giving it back then failed with a server error)."""
        cards = self._draw_pile(from_faction)
        to = self._player(to_faction)
        if not cards or to is None:
            return False
        if self._rng is None:
            self._rng = rng_for(self.db, self.game)
        inst = self._rng.choice(cards, key=lambda i: i.id, why=f"TM 16.4 piracy: a card from {from_faction}'s hand"
                                if getattr(cards[0], "deck_type", None) not in ("naval", "caravan")
                                else f"TM 6.3: a resource from {from_faction}'s hand")
        inst.held_by_player_id = to.id
        self.db.flush()
        de._wake(self.db, self.game, to, self.uid, self.uname, inst)
        return inst.id                                     # truthy: which card (events.py keeps track of it)


    # ── the Exploration Map (games/tm/ocean_piracy.py): settlements and Nao loot ──
    def choose(self, items: list, why: str):
        if self._rng is None:
            self._rng = rng_for(self.db, self.game)
        return self._rng.choice(sorted(items), why=why)

    def loot_containers(self, faction: str) -> int:
        return de._max_loot_containers(self.game, faction)

    def loot_ids(self, faction: str, container: int) -> List[int]:
        pl = self._player(faction)
        if pl is None:
            return []
        q = (self.db.query(m.CastleGameCardInstance.id)
             .filter(m.CastleGameCardInstance.game_id == self.game.id, m.CastleGameCardInstance.state == "stored_loot",
                     m.CastleGameCardInstance.held_by_player_id == pl.id,
                     m.CastleGameCardInstance.loot_container == container)
             .order_by(m.CastleGameCardInstance.id))
        return [i for (i,) in q.all()]

    def discard_loot(self, ids: List[int]) -> None:
        for i in ids:
            inst = self.db.query(m.CastleGameCardInstance).filter(m.CastleGameCardInstance.id == i).first()
            if inst is not None and inst.state == "stored_loot":
                inst.state, inst.held_by_player_id, inst.loot_container = "discarded", None, None
                inst.played_at = datetime.now(timezone.utc)
        self.db.flush()

    def colony_to_loot(self, colony: str, faction: str, container: int) -> None:
        de._tm_colony_take_resource(self.db, self.game, colony, "stored_loot", self._player(faction), self.uid, self.uname,
                                    action_type="tm_ocean_piracy_resource", extra_data={"piracy": True},
                                    container=container, acting_faction=faction, secret=True)

    def loot_to_hand(self, faction: str, container: int) -> List[int]:
        """A damaged Nao home with more than it may carry (17.4): both resources to the player's hand, not
        revealed, until he says which one is delivered (events 18.7/cargo)."""
        pl, ids = self._player(faction), self.loot_ids(faction, container)
        for i in ids:
            inst = self.db.query(m.CastleGameCardInstance).filter(m.CastleGameCardInstance.id == i).first()
            inst.state, inst.held_by_player_id, inst.loot_container = "in_hand", pl.id, None
        self.db.flush()
        return ids

    def reveal_resource(self, faction: str, inst_id: int) -> None:
        inst = self.db.query(m.CastleGameCardInstance).filter(m.CastleGameCardInstance.id == inst_id).first()
        if inst is not None and inst.state == "in_hand":
            inst.drawn_at = datetime.now(timezone.utc)
            self.db.flush()
            de._tm_reveal_resource(self.db, self.game, inst, faction, self.uid, self.uname)      # in the Winter

    def loot_home(self, faction: str, container: int, now: bool = True) -> int:
        """A Nao home with its loot: the resources to the Warehouse, revealed as in 18.8. now: outside
        the Winter, when a "draw card" draws at once (6.3); in the Winter it is a +1 Card marker."""
        pl = self._player(faction)
        ids = self.loot_ids(faction, container)
        for i in ids:
            inst = self.db.query(m.CastleGameCardInstance).filter(m.CastleGameCardInstance.id == i).first()
            inst.state, inst.held_by_player_id, inst.loot_container = "in_hand", pl.id, None
            inst.drawn_at = datetime.now(timezone.utc)
            self.db.flush()
            de._tm_reveal_resource(self.db, self.game, inst, faction, self.uid, self.uname, now=now)
        self.db.flush()
        return len(ids)


def impulses_of(db, game, faction: str) -> int:
    """The player's impulses this turn: from the impulse record (PR 9), else from the journal."""
    from .impulses import count_for
    n = count_for((game.game_variables or {}).get("tm_impulse"), game.current_turn or 1, faction, extra=True)
    if n is not None:
        return n
    rows = (db.query(m.CastleActionLog.action_data)
            .filter(m.CastleActionLog.game_id == game.id, m.CastleActionLog.turn_number == (game.current_turn or 1),
                    m.CastleActionLog.action_type.in_(("play_event", "play_ops", "player_passed"))).all())
    return sum(1 for (d,) in rows if isinstance(d, dict) and d.get("faction") == faction)

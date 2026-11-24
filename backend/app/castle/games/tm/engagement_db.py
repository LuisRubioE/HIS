"""The database side of games/tm/engagement.py: the game's variables, its
players, the dice, the hands and the journal."""
from datetime import datetime, timezone
from typing import List

from ... import deck_engine as de
from ... import models as m
from ...rng import rng_for
from ..common.cards import ACTION_TO_STATE
from .engagement import IMPULSE


class DbPort:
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
                        m.CastleGameCardInstance.held_by_player_id == pl.id, m.CastleCard.card_natural_id == nid).first())

    def holds(self, faction: str, nid: str) -> bool:
        return self._card(faction, nid) is not None

    def play_out(self, faction: str, nid: str) -> str:
        inst = self._card(faction, nid)
        inst.state = ACTION_TO_STATE.get(inst.card.after_event_action, "discarded")
        if inst.state == "in_play":
            inst.state = "discarded"
        inst.held_by_player_id = None
        inst.played_at = datetime.now(timezone.utc)
        self.db.flush()
        return inst.card.name


    # ── piracy (games/tm/piracy.py): the target's hand, never its resources (6.3) ──
    def _hand(self, faction: str):
        pl = self._player(faction)
        if pl is None:
            return []
        return (self.db.query(m.CastleGameCardInstance)
                .filter(m.CastleGameCardInstance.game_id == self.game.id, m.CastleGameCardInstance.state == "in_hand",
                        m.CastleGameCardInstance.held_by_player_id == pl.id,
                        ~m.CastleGameCardInstance.deck_type.in_(("naval", "caravan")))
                .order_by(m.CastleGameCardInstance.id).all())

    def hand_size(self, faction: str) -> int:
        return len(self._hand(faction))

    def steal_card(self, from_faction: str, to_faction: str) -> bool:
        """A card of from_faction's hand, drawn at random (the verifiable dice), to to_faction's."""
        cards = self._hand(from_faction)
        to = self._player(to_faction)
        if not cards or to is None:
            return False
        if self._rng is None:
            self._rng = rng_for(self.db, self.game)
        inst = self._rng.choice(cards, key=lambda i: i.id, why=f"TM 16.4 piracy: a card from {from_faction}'s hand")
        inst.held_by_player_id = to.id
        self.db.flush()
        return True


def impulses_of(db, game, faction: str) -> int:
    rows = (db.query(m.CastleActionLog.action_data)
            .filter(m.CastleActionLog.game_id == game.id, m.CastleActionLog.turn_number == (game.current_turn or 1),
                    m.CastleActionLog.action_type.in_(("play_event", "play_ops", "player_passed"))).all())
    return sum(1 for (d,) in rows if isinstance(d, dict) and d.get("faction") == faction)

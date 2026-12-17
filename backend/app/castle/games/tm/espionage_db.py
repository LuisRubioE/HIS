"""The TM Espionage rules' port on the database (castle/games/tm/espionage.py
has the rules). It looks like the game for what the rules read
(``game_variables``, ``current_turn``, ``game_type_code``, ``status``); each
method does what the rules did in place before they were moved out."""
from typing import List, Optional

from sqlalchemy.orm import Session

from ... import deck_engine as de
from ... import models
from .espionage import ESPIONAGE, ORDER


class DbPort:
    def __init__(self, db: Session, game: models.CastleGame):
        self.db, self.game = db, game

    @property
    def game_variables(self):
        return self.game.game_variables

    @property
    def current_turn(self):
        return self.game.current_turn

    @property
    def game_type_code(self):
        return self.game.game_type_code

    @property
    def status(self):
        return self.game.status

    def save_gv(self, gv: dict) -> None:
        de._tm_save_gv(self.db, self.game, gv)

    def log(self, uid, uname, action_type, data) -> None:
        de._log(self.db, self.game.id, self.game.current_turn or 1, uid, uname, action_type, data)

    def has_player(self, faction: str) -> bool:
        return bool(de._tm_res_player(self.game, faction))

    # ── the Espionage card ──────────────────────────────────────────────────
    def _esp(self):
        return self.db.query(models.CastleGameCardInstance).join(models.CastleCard).filter(
            models.CastleGameCardInstance.game_id == self.game.id,
            models.CastleCard.card_natural_id == ESPIONAGE).first()

    def espionage_card(self) -> Optional[int]:
        i = self._esp()
        return i.id if i else None

    def espionage_holder(self) -> Optional[str]:
        """The faction holding it in hand, by the seat that holds it."""
        i = self._esp()
        if not i or i.state not in ("in_hand", "headlines_committed"):
            return None         # committed to his own Headline: playing it gives it back first
        p = next((p for p in self.game.players if p.id == i.held_by_player_id), None)
        return p.faction if p and p.faction in ORDER else None

    def _inst(self, card_id):
        return self.db.query(models.CastleGameCardInstance).filter(
            models.CastleGameCardInstance.id == card_id).first()

    def holds(self, card_id: int, faction: str) -> bool:
        """This card is in hand, held by the faction's seat."""
        i = self._inst(card_id)
        p = de._tm_res_player(self.game, faction)
        return bool(i and p and i.state == "in_hand" and i.held_by_player_id == p.id)

    def hand(self, faction: str) -> List[dict]:
        seat = de._tm_res_player(self.game, faction)
        if not seat:
            return []
        rows = self.db.query(models.CastleGameCardInstance).filter(
            models.CastleGameCardInstance.game_id == self.game.id,
            models.CastleGameCardInstance.state == "in_hand",
            models.CastleGameCardInstance.held_by_player_id == seat.id).all()
        return [{"id": i.id, "name": i.card.name, "nid": i.card.card_natural_id, "cp": i.card.ops_value,
                 "deck_type": i.deck_type, "home": bool(i.card.is_home_card or i.card.card_type == "home")}
                for i in rows if i.card]

    def exchange(self, taken_id: int, taker: str, given_id: int, receiver: str) -> None:
        self._inst(taken_id).held_by_player_id = de._tm_res_player(self.game, taker).id
        self._inst(given_id).held_by_player_id = de._tm_res_player(self.game, receiver).id
        self.db.flush()

    def discard(self, card_id: int) -> None:
        i = self._inst(card_id)
        i.state, i.held_by_player_id = "discarded", None
        self.db.flush()

    # ── the rest of the game ────────────────────────────────────────────────
    def headlines_open(self) -> bool:
        return self.db.query(models.CastleHeadlinesPhase).filter(
            models.CastleHeadlinesPhase.game_id == self.game.id,
            models.CastleHeadlinesPhase.turn_number == (self.game.current_turn or 1)).first() is not None

    def _headlines(self):
        return self.db.query(models.CastleHeadlinesPhase).filter(
            models.CastleHeadlinesPhase.game_id == self.game.id,
            models.CastleHeadlinesPhase.turn_number == (self.game.current_turn or 1)).first()

    def headlines_pending(self) -> bool:
        ph = self._headlines()
        return bool(ph and ph.status == "pending")

    def return_submission(self, faction: str) -> bool:
        """This player's Headline and Support go back to his hand (the choice is undone)."""
        ph, seat = self._headlines(), de._tm_res_player(self.game, faction)
        sub = next((x for x in (ph.submissions if ph else []) if seat and x.player_id == seat.id), None)
        if not sub:
            return False
        for inst in (sub.headline_card, sub.support_card):
            if inst is not None and inst.state == "headlines_committed":
                inst.state = "in_hand"
        ph.submissions.remove(sub)        # delete-orphan: the row goes
        self.db.flush()
        return True

    def diplomacy_done(self) -> bool:
        """The negotiations closed, and then (only then: asking may open them)
        the Ransom and War Segments over."""
        from ... import tm_diplomacy
        ph = self.db.query(models.CastleDiplomacyPhase).filter(
            models.CastleDiplomacyPhase.game_id == self.game.id,
            models.CastleDiplomacyPhase.turn_number == (self.game.current_turn or 1)).first()
        return bool(ph and ph.status == "completed") and tm_diplomacy.done(self.db, self.game)

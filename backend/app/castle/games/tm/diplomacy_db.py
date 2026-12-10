"""The TM Diplomacy rules' port on the database (castle/games/tm/diplomacy.py
has the rules): the game's variables, its cards, its journal, its dice.

Every method does exactly what the rules did in place before they were moved
out, in the same way: saving the board goes through deck_engine._tm_save_gv
(which also works the VP out again), journal lines through deck_engine._log.
"""
from typing import Callable, List, Optional

from sqlalchemy.orm import Session

from ... import deck_engine as de
from ... import models
from ...rng import rng_for


class DbPort:
    def __init__(self, db: Session, game: models.CastleGame):
        self.db, self.game = db, game
        self.game_type = game.game_type_code

    @property
    def turn(self) -> int:
        return self.game.current_turn or 1

    @property
    def gv(self) -> dict:
        return self.game.game_variables or {}

    def save_gv(self, gv: dict) -> None:
        de._tm_save_gv(self.db, self.game, gv)

    def log(self, uid, uname, action_type, data, card_instance_id=None) -> None:
        de._log(self.db, self.game.id, self.turn, uid, uname, action_type, data,
                card_instance_id=card_instance_id)

    # ── seats and cards ─────────────────────────────────────────────────────
    def _seat(self, faction):
        return de._tm_res_player(self.game, faction)

    def has_player(self, faction: str) -> bool:
        return bool(self._seat(faction))

    def _in_hand(self, seat):
        return self.db.query(models.CastleGameCardInstance).filter(
            models.CastleGameCardInstance.game_id == self.game.id,
            models.CastleGameCardInstance.state == "in_hand",
            models.CastleGameCardInstance.held_by_player_id == seat.id)

    def hand(self, faction: str) -> List[dict]:
        seat = self._seat(faction)
        if not seat:
            return []
        out = []
        for i in self._in_hand(seat).all():
            c = i.card
            if not c:
                continue
            out.append({"id": i.id, "name": c.name, "nid": c.card_natural_id, "cp": c.ops_value,
                        "deck_type": i.deck_type, "home": bool(c.is_home_card or c.card_type == "home"),
                        "mandatory": bool(de._is_mandatory(c))})
        return out

    def _inst(self, card_id):
        return self.db.query(models.CastleGameCardInstance).filter(
            models.CastleGameCardInstance.id == card_id).first()

    def give(self, card_id: int, to_faction: str) -> None:
        self._inst(card_id).held_by_player_id = self._seat(to_faction).id

    def discard(self, card_ids: List[int]) -> None:
        for cid in card_ids:
            inst = self._inst(cid)
            inst.state, inst.held_by_player_id = "discarded", None
        self.db.flush()

    def _naval_pool(self):
        return self.db.query(models.CastleGameCardInstance).filter(
            models.CastleGameCardInstance.game_id == self.game.id,
            models.CastleGameCardInstance.deck_type == "naval",
            models.CastleGameCardInstance.state == "in_deck")

    def draw_naval(self, faction: str) -> Optional[int]:
        seat = self._seat(faction)
        inst = de._lock_deck_rows(self._naval_pool().order_by(
            models.CastleGameCardInstance.draw_order.asc().nullslast(),
            models.CastleGameCardInstance.id)).first()
        if not inst:
            return None
        inst.state, inst.held_by_player_id = "in_hand", seat.id
        self.db.flush()
        return inst.id

    def draw_main(self, faction: str, uid=None, uname: str = "system") -> bool:
        """A card from the main deck to the player's hand (War Preparations); False when none is left."""
        try:
            return de.draw_card(self.db, self.game, self._seat(faction), uid, uname, "main") is not None
        except ValueError:
            return False

    def reveal_resource(self, card_id: int, faction: str, uid, uname) -> None:
        de._tm_reveal_resource(self.db, self.game, self._inst(card_id), faction, uid, uname, now=True)

    def naval_pool(self) -> int:
        return self._naval_pool().count()

    # ── dice ────────────────────────────────────────────────────────────────
    def die(self, why: str) -> int:
        return rng_for(self.db, self.game).die(why=why)

    def choice(self, items: list, key: Callable, why: str):
        return rng_for(self.db, self.game).choice(items, key=key, why=why)

    # ── the rest of the game ────────────────────────────────────────────────
    def tordesillas_played(self) -> bool:
        return bool(de._tm_card_in_state(self.db, self.game, de.TM_TORDESILLAS_CARD, "removed")
                    or de._tm_card_in_state(self.db, self.game, de.TM_TORDESILLAS_CARD, "discarded"))

    def negotiation_done(self) -> bool:
        ph = self.db.query(models.CastleDiplomacyPhase).filter(
            models.CastleDiplomacyPhase.game_id == self.game.id,
            models.CastleDiplomacyPhase.turn_number == self.turn,
        ).first()
        return bool(ph and ph.status == "completed")

    def headlines_started(self) -> bool:
        return self.db.query(models.CastleHeadlinesPhase).filter(
            models.CastleHeadlinesPhase.game_id == self.game.id,
            models.CastleHeadlinesPhase.turn_number == self.turn).first() is not None

    def espionage_holder(self) -> Optional[str]:
        from ... import tm_espionage
        return tm_espionage.holder(self.db, self.game)

    def espionage_card_id(self) -> Optional[int]:
        from ... import tm_espionage
        inst = tm_espionage._inst(self.db, self.game)
        return inst.id if inst else None

    def espionage_decide(self, faction: str, use: bool, target: Optional[str]) -> None:
        from ... import tm_espionage
        tm_espionage.decide(self.db, self.game, faction, use, target)

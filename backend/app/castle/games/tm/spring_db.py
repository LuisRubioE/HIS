"""The TM Spring rules' port on the database (castle/games/tm/spring.py has
the rules). It looks like the game for what the rules read from the map
(``game_variables``, ``current_turn``); each method does what the rules did in
place before they were moved out: saving through deck_engine._tm_save_gv (and
with it the VP), the journal through deck_engine._log, War Preparations played
and a card drawn the way it always was."""
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from ... import deck_engine as de
from ... import models

WAR_PREP = "TM-097"


class DbPort:
    def __init__(self, db: Session, game: models.CastleGame):
        self.db, self.game = db, game
        self.game_type = game.game_type_code

    @property
    def game_variables(self):
        return self.game.game_variables

    @property
    def current_turn(self):
        return self.game.current_turn

    def save_gv(self, gv: dict) -> None:
        de._tm_save_gv(self.db, self.game, gv)

    def log(self, uid, uname, action_type, data, card_instance_id=None) -> None:
        de._log(self.db, self.game.id, self.game.current_turn or 1, uid, uname, action_type, data,
                card_instance_id=card_instance_id)

    def has_player(self, faction: str) -> bool:
        return bool(de._tm_res_player(self.game, faction))

    def war_prep_card(self, faction: str) -> Optional[int]:
        pl = de._tm_res_player(self.game, faction)
        if not pl:
            return None
        inst = self.db.query(models.CastleGameCardInstance).join(models.CastleCard).filter(
            models.CastleGameCardInstance.game_id == self.game.id,
            models.CastleGameCardInstance.state == "in_hand",
            models.CastleGameCardInstance.held_by_player_id == pl.id,
            models.CastleCard.card_natural_id == WAR_PREP).first()
        return inst.id if inst else None

    def play_out(self, card_id: int) -> None:
        inst = self.db.query(models.CastleGameCardInstance).filter(
            models.CastleGameCardInstance.id == card_id).first()
        inst.state, inst.held_by_player_id = "discarded", None
        inst.played_at = datetime.now(timezone.utc)
        self.db.flush()

    def draw_main(self, faction: str, uid, uname) -> bool:
        """A card from the main deck, drawn in the actor's name; ValueError when none can be drawn."""
        pl = de._tm_res_player(self.game, faction)
        return de.draw_card(self.db, self.game, pl, uid, uname, "main") is not None

    def die(self, why: str) -> int:
        return de.rng_for(self.db, self.game).die(why=why)

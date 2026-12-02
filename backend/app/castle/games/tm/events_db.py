"""The database side of games/tm/events.py: the engagement port, plus the CP an event gives."""
from ... import deck_engine as de
from .engagement_db import DbPort


class EventPort(DbPort):
    def event_cp(self, faction: str, cp: int) -> None:
        """The event's CP on the impulse (9b); nothing outside the Action Phase."""
        pl = self._player(faction)
        if pl is None:
            return
        try:
            de.tm_set_event_cp(self.db, self.game, pl, cp, self.uid, self.uname)
        except ValueError:
            pass

    def new_pope(self, key: str, nid: str) -> None:
        """The Pope of the card is now the one in Rome (and the journal says so)."""
        de._apply_pope_succession(self.db, self.game, self.turn(), self.uid, self.uname, new_pope=key, source_card=nid)

    def remove_card(self, nid: str, reason: str) -> None:
        """A card out of the game (from the deck or a hand: its holder draws another)."""
        de.tm_force_card_to_removed(self.db, self.game, nid, self.uid, self.uname, reason=reason, compensate=True, side_effects=False)

    def colony_take(self, name: str, state: str, faction, why: str) -> None:
        """A settlement's resource: discarded, or to a player's hand (unnamed in the journal)."""
        de._tm_colony_take_resource(self.db, self.game, name, state, self._player(faction) if faction else None,
                                    self.uid, self.uname, action_type="colony_discard" if state == "discarded" else "colony_take_to_hand",
                                    extra_data={"reason": why})

    def colony_owner(self, name: str, owner: str) -> None:
        de.tm_set_colony_owner(self.db, self.game, name, owner, self.uid, self.uname)

    def passed(self) -> set:
        return {p.faction for p in self.game.players if p.status == "confirmed" and p.passed_current_turn}

    def discard_pile(self, faction: str) -> list:
        """The main deck's discard pile (public), with what 6.2 needs to know of each card."""
        from ... import models as m
        turn = self.turn()
        mine = {(r.action_data or {}).get("card_natural_id") for r in self.db.query(m.CastleActionLog).filter(
            m.CastleActionLog.game_id == self.game.id, m.CastleActionLog.turn_number == turn,
            m.CastleActionLog.action_type.in_(("play_event", "play_ops"))).all()
            if (r.action_data or {}).get("faction") == faction}
        rows = (self.db.query(m.CastleGameCardInstance).join(m.CastleCard, m.CastleGameCardInstance.card_id == m.CastleCard.id)
                .filter(m.CastleGameCardInstance.game_id == self.game.id, m.CastleGameCardInstance.state == "discarded",
                        m.CastleGameCardInstance.deck_type == "main").all())
        return [{"id": i.id, "nid": i.card.card_natural_id, "name": i.card.name, "mandatory": de._is_mandatory(i.card),
                 "mine_this_turn": i.card.card_natural_id in mine} for i in rows]

    def retrieve(self, inst_id: int, faction: str):
        from ... import models as m
        inst = self.db.query(m.CastleGameCardInstance).filter_by(id=inst_id, game_id=self.game.id).first()
        pl = self._player(faction)
        if inst is None or pl is None:
            return None
        de.retrieve_from_discard(self.db, self.game, pl, inst, self.uid, self.uname)
        return inst.card.name

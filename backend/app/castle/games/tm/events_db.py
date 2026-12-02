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

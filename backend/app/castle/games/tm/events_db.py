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

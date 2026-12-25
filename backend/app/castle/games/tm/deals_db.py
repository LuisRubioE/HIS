"""The database side of games/tm/deals.py: the board, and the cards or
resources drawn at random from one hand to another (the verifiable dice)."""
from ... import models as m
from .engagement_db import DbPort

PAPAL_BULL = "TM-130"


class DealPort(DbPort):
    def sign_alcacovas(self, frm: str) -> None:
        """20.4: the Peace of Alcaçovas signed by agreement: the card leaves the deck
        (a player holding it draws another) and every immediate effect is applied."""
        from ... import deck_engine as de
        de.tm_activate_toggle(self.db, self.game, "peace_alcacovas", "TM-106", self.uid, self.uname, actor_faction=frm)

    def _pick(self, faction: str, resources: bool):
        pl = self._player(faction)
        if pl is None:
            return []
        q = (self.db.query(m.CastleGameCardInstance).join(m.CastleCard, m.CastleGameCardInstance.card_id == m.CastleCard.id)
             .filter(m.CastleGameCardInstance.game_id == self.game.id, m.CastleGameCardInstance.state == "in_hand",
                     m.CastleGameCardInstance.held_by_player_id == pl.id))
        if resources:
            return q.filter(m.CastleGameCardInstance.deck_type.in_(("naval", "caravan"))).order_by(m.CastleGameCardInstance.id).all()
        rows = q.filter(~m.CastleGameCardInstance.deck_type.in_(("naval", "caravan"))).order_by(m.CastleGameCardInstance.id).all()
        # 9.1: Home cards and the Papal Bull are ignored when drawing at random from a hand
        return [i for i in rows if not i.card.is_home_card and i.card.card_natural_id != PAPAL_BULL]

    def can_give(self, faction: str, resources: bool) -> int:
        """How many cards (Home cards and the Papal Bull aside) or resources it could give now."""
        return len(self._pick(faction, resources))

    def random_give(self, frm: str, to: str, resources: bool, n: int) -> int:
        dest = self._player(to)
        if dest is None:
            return 0
        from ...rng import rng_for
        got = 0
        for _ in range(n):
            pool = self._pick(frm, resources)
            if not pool:
                break
            if self._rng is None:
                self._rng = rng_for(self.db, self.game)
            inst = self._rng.choice(pool, key=lambda i: i.id,
                                    why=f"TM 9.1: a {'resource' if resources else 'card'} from {frm}'s hand to {to}")
            inst.held_by_player_id = dest.id
            self.db.flush()
            got += 1
        return got

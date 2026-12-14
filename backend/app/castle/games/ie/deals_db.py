"""The database side of games/ie/deals.py: the cards that can be drawn from a
hand (action cards only), and the draws themselves (the game's verifiable dice)."""
from ... import models as m


class DealPort:
    def __init__(self, db, game):
        self.db, self.game, self._rng = db, game, None

    def _player(self, faction: str):
        return next((p for p in self.game.players if p.faction == faction and p.status == "confirmed"), None)

    def _pool(self, faction: str) -> list:
        pl = self._player(faction)
        if pl is None:
            return []
        rows = (self.db.query(m.CastleGameCardInstance)
                .filter(m.CastleGameCardInstance.game_id == self.game.id, m.CastleGameCardInstance.state == "in_hand",
                        m.CastleGameCardInstance.held_by_player_id == pl.id,
                        m.CastleGameCardInstance.deck_type == "main")      # action cards: never the National Goals (ng)
                .order_by(m.CastleGameCardInstance.id).all())
        # 11.1: home cards can never be drawn from a player's hand
        return [i for i in rows if i.card is not None and not i.card.is_home_card and (i.card.card_type or "").upper() != "HOME"]

    def eligible(self, faction: str) -> int:
        return len(self._pool(faction))

    def draw(self, frm: str, to: str, n: int) -> list:
        """n cards at random from frm's hand, not moved yet."""
        from ...rng import rng_for
        pool, out = self._pool(frm), []
        for _ in range(n):
            if not pool:
                break
            if self._rng is None:
                self._rng = rng_for(self.db, self.game)
            inst = self._rng.choice(pool, key=lambda i: i.id, why=f"IE 11.1: a card from {frm}'s hand to {to}")
            pool = [i for i in pool if i.id != inst.id]
            out.append(inst)
        return out

    def give(self, cards: list, to: str) -> None:
        dest = self._player(to)
        if dest is None:
            return
        for inst in cards:
            inst.held_by_player_id = dest.id
        self.db.flush()

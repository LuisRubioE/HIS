"""The database side of games/tm/events.py: the engagement port, plus the CP an event gives."""
from ... import deck_engine as de
from .engagement_db import DbPort


class EventPort(DbPort):
    def __init__(self, db, game, uid, uname):
        super().__init__(db, game, uid, uname)
        from .spring import class_totals
        ms = (game.game_variables or {}).get("tm_markers")
        self._units_before = class_totals(ms if isinstance(ms, list) else [])   # what the event adds, for fit_pool
        self._ports_before = self._port_control(game.game_variables or {})

    def _port_control(self, gv: dict) -> dict:
        """{port space: controller} (12.2 when an event changes it)."""
        if not isinstance(gv.get("tm_markers"), list):
            return {}
        from . import engagement as E
        b = E.board(gv, self.turn())
        return {sid: b.controller(sid) for sid, sp in de._tm_board_def()["spaces"].items() if sp.get("ports")}

    def save_gv(self, gv: dict) -> None:
        """The event's markers saved, within the force pool (5.3): the counters it
        placed one by one re-made with the class's other values, and the units the
        pool cannot give not received (spring.fit_pool)."""
        from . import moves as mv
        from .spring import fit_pool
        ms = gv.get("tm_markers")
        dropped = []
        if isinstance(ms, list):
            tidy, dropped = fit_pool(ms, self._units_before)
            if tidy is not ms:
                gv = dict(gv, tm_markers=tidy)
        gv, gone = self._ports_taken(gv)
        super().save_gv(gv)
        if gone:
            self.log("tm_event", {"note": "12.2: naval units leave a port that changed hands", "naval_retreats": gone})
        if dropped:
            n: dict = {}
            for sid, cls in dropped:
                k = f"{mv.cls_label(cls)} in {mv.place_name(sid)}"
                n[k] = n.get(k, 0) + 1
            self.log("tm_event", {"note": "not in the force pool, so not received (5.3): "
                                          + ", ".join(f"{v} {k}" for k, v in n.items())})

    def _ports_taken(self, gv: dict):
        """12.2 for a port an event hands to another power (TM-037 took Béjaïa from North
        Africa with its squadron still inside, the audit of 17 Dec 2026): its naval units
        not friendly to the new controller retreat, as with the Control action."""
        from . import naval as NV
        gone = []
        now = self._port_control(gv)
        for sid, c in now.items():
            if c and c != self._ports_before.get(sid):
                gv, out = NV.port_changed_hands(gv, self.turn(), sid, c)
                gone += out
        self._ports_before = now
        return gv, gone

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

    def nasrid_uprising_over(self) -> None:
        """22.1: what follows the Morisco Uprising of a declared surrender."""
        de.tm_nasrid_uprising_over(self.db, self.game, self.uid, self.uname)

    def card_to_hand(self, nid: str, faction: str):
        """A named card to a player's hand from wherever it is (21.7: the Papal Bull to the Muslim);
        a player who held it draws a card from the deck instead. Who held it (or None)."""
        from datetime import datetime, timezone
        from ... import models as m
        pl = self._player(faction)
        inst = (self.db.query(m.CastleGameCardInstance).join(m.CastleCard, m.CastleGameCardInstance.card_id == m.CastleCard.id)
                .filter(m.CastleGameCardInstance.game_id == self.game.id, m.CastleCard.card_natural_id == nid).first())
        if pl is None or inst is None or (inst.state == "in_hand" and inst.held_by_player_id == pl.id):
            return None
        holder = None
        if inst.state == "in_hand" and inst.held_by_player_id:
            holder = next((p.faction for p in self.game.players if p.id == inst.held_by_player_id), None)
        inst.state, inst.held_by_player_id = "in_hand", pl.id
        inst.drawn_at = datetime.now(timezone.utc)
        self.db.flush()
        de._wake(self.db, self.game, pl, self.uid, self.uname, inst)
        if holder:
            self.draw_to_hand(holder, "main")
        return holder

    def ruler_ill(self, faction: str) -> None:
        """TM-090's effect on a player's ruler."""
        de._apply_tm090_ruler_falls_ill(self.db, self.game, self.turn(), self.uid, self.uname, target_faction=faction)

    def remove_card(self, nid: str, reason: str) -> None:
        """A card out of the game (from the deck or a hand: its holder draws another)."""
        de.tm_force_card_to_removed(self.db, self.game, nid, self.uid, self.uname, reason=reason, compensate=True, side_effects=False)

    def colony_take(self, name: str, state: str, faction, why: str) -> None:
        """A settlement's resource: discarded, or to a player's hand (unnamed in the journal)."""
        inst = de._tm_colony_take_resource(
            self.db, self.game, name, state, self._player(faction) if faction else None,
            self.uid, self.uname, action_type="colony_discard" if state == "discarded" else "colony_take_to_hand",
            extra_data={"reason": why})
        if state == "in_hand" and faction:           # 6.3: revealed as it arrives (the state is written: read it again)
            de._tm_resource_arrives(self.db, self.game, inst, faction, self.uid, self.uname)

    def colony_owner(self, name: str, owner: str, refill: bool = True) -> None:
        de.tm_set_colony_owner(self.db, self.game, name, owner, self.uid, self.uname, refill=refill)

    def in_action_phase(self) -> bool:
        return de._tm_in_action_phase(self.db, self.game)

    def passed(self) -> set:
        return {p.faction for p in self.game.players if p.status == "confirmed" and p.passed_current_turn}

    def discard_pile(self, faction: str) -> list:
        """The main deck's discard pile (public), with what 6.2 needs to know of each card. A used
        Home card is not in it: 6.1 puts it on its player's card, "not into the discard pile"; nor are the
        Headline and Support cards while the Headlines are executed: "Finally, all cards selected
        by the players are discarded" (10)."""
        from ... import models as m
        shown = {x for s in self.db.query(m.CastleHeadlinesSubmission).join(m.CastleHeadlinesPhase).filter(
                     m.CastleHeadlinesPhase.game_id == self.game.id, m.CastleHeadlinesPhase.turn_number == self.turn(),
                     m.CastleHeadlinesPhase.status == "revealed")
                 for x in (s.headline_card_instance_id, s.support_card_instance_id)}
        mine = {x for f, x, _ev in de.tm_played_this_turn(self.db, self.game, self.turn()) if f == faction}
        rows = (self.db.query(m.CastleGameCardInstance).join(m.CastleCard, m.CastleGameCardInstance.card_id == m.CastleCard.id)
                .filter(m.CastleGameCardInstance.game_id == self.game.id, m.CastleGameCardInstance.state == "discarded",
                        m.CastleGameCardInstance.deck_type == "main").all())
        return [{"id": i.id, "nid": i.card.card_natural_id, "name": i.card.name, "mandatory": de._is_mandatory(i.card),
                 "mine_this_turn": i.card.card_natural_id in mine or i.card.name in mine} for i in rows
                if not de._is_home(i.card) and i.id not in shown]

    def retrieve(self, inst_id: int, faction: str):
        from ... import models as m
        inst = self.db.query(m.CastleGameCardInstance).filter_by(id=inst_id, game_id=self.game.id).first()
        pl = self._player(faction)
        if inst is None or pl is None:
            return None
        if de._is_home(inst.card):       # 6.1: not in the discard pile (an answer given before it was left out)
            return None
        de.retrieve_from_discard(self.db, self.game, pl, inst, self.uid, self.uname)
        return inst.card.name


    # ── hands (the card events that discard, give, keep or show cards) ─────────
    def hand_cards(self, faction: str) -> list:
        """The main-deck cards in a player's hand: id, card code, name, Home card or not."""
        return [{"id": i.id, "nid": i.card.card_natural_id, "name": i.card.name, "home": de._is_home(i.card),
                 "mandatory": bool(de._is_mandatory(i.card))} for i in self._hand(faction)]

    def payables(self, faction: str) -> list:
        """The cards and resources in a player's hand with their CP (a card or resource discarded
        for its value: The Desert, TM-071): id, name, cp, resource."""
        from ... import models as m
        pl = self._player(faction)
        if pl is None:
            return []
        rows = (self.db.query(m.CastleGameCardInstance)
                .filter(m.CastleGameCardInstance.game_id == self.game.id, m.CastleGameCardInstance.state == "in_hand",
                        m.CastleGameCardInstance.held_by_player_id == pl.id)
                .order_by(m.CastleGameCardInstance.id).all())
        return [{"id": i.id, "name": i.card.name, "cp": int(i.card.ops_value or 0),
                 "resource": i.deck_type in ("naval", "caravan"), "home": i.deck_type == "main" and bool(de._is_home(i.card)),
                 "mandatory": i.deck_type == "main" and bool(de._is_mandatory(i.card))} for i in rows]

    def discard_payable(self, faction: str, inst_id: int) -> str:
        """Discard a card (as discard_card) or a resource (to the discard, as 18.3) from a hand."""
        from datetime import datetime, timezone
        inst = self._inst(inst_id)
        pl = self._player(faction)
        if inst is None or pl is None or inst.state != "in_hand" or inst.held_by_player_id != pl.id:
            raise ValueError("not in that hand")
        if inst.deck_type not in ("naval", "caravan"):
            return self.discard_card(faction, inst_id)
        inst.state, inst.held_by_player_id = "discarded", None
        inst.played_at = datetime.now(timezone.utc)
        self.db.flush()
        return inst.card.name

    def random_card(self, faction: str):
        """A card (or a resource, 6.3) of a player's hand drawn at random (the verifiable dice); it stays there."""
        from ...rng import rng_for
        cards = self._draw_pile(faction)
        if not cards:
            return None
        if self._rng is None:
            self._rng = rng_for(self.db, self.game)
        return self._rng.choice(cards, key=lambda i: i.id, why=f"TM: a card from {faction}'s hand at random").id

    def _inst(self, inst_id: int):
        from ... import models as m
        return self.db.query(m.CastleGameCardInstance).filter_by(id=int(inst_id), game_id=self.game.id).first()

    def play_response(self, faction: str, inst_id: int, against: str) -> str:
        """A card of faction's hand played as a response to another card (Power of the Crown)."""
        inst = self._inst(inst_id)
        if self.pause_as and de.tm_hold_window_card(self.db, self.game, faction, inst, self.pause_as, self.uid, self.uname):
            from .engagement_db import Paused
            raise Paused()                                # Witchcraft may cancel it (TM-062)
        de.tm_play_response(self.db, self.game, self._player(faction), inst, against, self.uid, self.uname)
        return inst.card.name

    def discard_card(self, faction: str, inst_id: int) -> str:
        inst = self._inst(inst_id)
        de.discard_from_hand(self.db, self.game, self._player(faction), inst, self.uid, self.uname, notes="card event")
        return inst.card.name

    def give_card(self, frm: str, to: str, inst_id: int) -> str:
        from .events import Refused
        inst = self._inst(inst_id)
        if inst is None or self._player(frm) is None or self._player(to) is None:
            raise Refused("That card is not there any more")
        if inst.deck_type in ("naval", "caravan"):            # a resource drawn in place of a card (6.3)
            if inst.state != "in_hand" or inst.held_by_player_id != self._player(frm).id:
                raise Refused("That card is not there any more")
            inst.held_by_player_id = self._player(to).id
            self.db.flush()
            return inst.card.name
        try:
            de.give_card(self.db, self.game, self._player(frm), self._player(to), inst, self.uid, self.uname, notes="card event")
        except ValueError as e:          # a refusal for the player, never a server error
            raise Refused(str(e))
        return inst.card.name

    def show_hand(self, frm: str, to: str) -> int:
        """frm's hand shown privately to to's player (as the Show hand button)."""
        pl, other = self._player(frm), self._player(to)
        hand = self._hand(frm)
        if pl is None or other is None or not hand:
            return 0
        de.show_cards_to_player(self.db, self.game, pl, other.user_id, hand, "hand", self.uid, self.uname,
                                to_faction=to, notes="card event")
        return len(hand)

    def show_cards(self, frm: str, to: str, ids: list) -> int:
        """Some cards of frm's hand shown privately to to's player, in this order."""
        pl, other = self._player(frm), self._player(to)
        cards = [i for i in (self._inst(x) for x in ids) if i is not None]
        if pl is None or other is None or not cards:
            return 0
        de.show_cards_to_player(self.db, self.game, pl, other.user_id, cards, "hand", self.uid, self.uname,
                                to_faction=to, notes="card event")
        return len(cards)

    def draw_cp_resource(self, faction: str, deck: str) -> bool:
        """A resource that awards CP: the others drawn go back to the pool (8.4)."""
        pl = self._player(faction)
        if pl is None:
            return False
        got, _skipped = de.tm_draw_cp_resource(self.db, self.game, pl, self.turn(), self.uid, self.uname,
                                               reason="card event", deck_type=deck)
        return got is not None

    def colony_refill(self, name: str) -> bool:
        """A settlement (or caravan box) emptied by an event gets a new resource from its pool."""
        gv = self.game.game_variables or {}
        col = (gv.get("colonies") or {}).get(name)
        if not isinstance(col, dict):
            return False
        return de._tm_refill_single_colony(self.db, self.game, name, col, self.turn(), self.uid, self.uname) is not None

    def resource_to_nao(self, faction: str, nid: str) -> bool:
        """A naval resource drawn from the pool onto one of the player's Naos (its
        loot box, as piracy loot is kept): TM-108. False with no free box, no room
        on the Nao (two resources, one if damaged) or an empty pool."""
        from datetime import datetime, timezone
        from ... import models as m
        from . import ocean_piracy as OP
        gv = self.gv()
        nao = OP.nao_marker(gv, nid)
        pl = self._player(faction)
        if nao is None or pl is None:
            return False
        c = OP.container_of(self, gv, nid, faction)
        if c is None or len(self.loot_ids(faction, c)) >= OP.capacity(bool(nao.get("damaged"))):
            return False
        inst = (self.db.query(m.CastleGameCardInstance)
                .filter(m.CastleGameCardInstance.game_id == self.game.id, m.CastleGameCardInstance.deck_type == "naval",
                        m.CastleGameCardInstance.state == "in_deck")
                .order_by(m.CastleGameCardInstance.draw_order.asc().nullslast(), m.CastleGameCardInstance.id).first())
        if inst is None:
            return False
        inst.state, inst.held_by_player_id, inst.loot_container = "stored_loot", pl.id, c
        inst.drawn_at = datetime.now(timezone.utc)
        self.db.flush()
        loot = dict(gv.get(OP.LOOT_KEY) or {})
        loot[nid] = c
        self.save_gv(dict(gv, **{OP.LOOT_KEY: loot}))
        return True

"""TM cards completed in batch D: the impulse flow (castle/games/tm/events.py and
deck_engine.play_card)."""
import copy

import pytest

from app.castle import deck_engine as de
from tests.test_rules_tm_events import D


def test_a_retrieved_card_is_not_played_as_an_event_twice_in_a_turn(new_game, admin_api, db):
    from app.castle import models as cm
    g = new_game("tm")
    gid = g["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": copy.deepcopy(D["initial"]), "tm_board": True}})
    card = cm.CastleCard(game_type_code="tm", card_natural_id="TM-105", name="Marine technology", deck_type="main",
                         card_type="event", ops_value=3, after_event_action="discard")
    db.add(card)
    db.flush()
    game = db.get(cm.CastleGame, gid)
    pl = next(p for p in game.players if p.faction == "france")
    inst = cm.CastleGameCardInstance(game_id=gid, card_id=card.id, deck_type="main", state="in_hand", held_by_player_id=pl.id)
    db.add(inst)
    db.flush()
    de.play_card(db, game, pl, inst, "event", 1, "t")
    db.commit()
    admin_api("POST", f"/games/{gid}/tm/event", json={"answers": {"player": "spain"}})
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    inst = db.get(cm.CastleGameCardInstance, inst.id)
    sp = next(p for p in game.players if p.faction == "spain")
    inst.state, inst.held_by_player_id = "in_hand", sp.id               # taken back by Tanto Monta
    db.flush()
    with pytest.raises(ValueError, match="already played as an event this turn"):
        de.play_card(db, game, sp, inst, "event", 1, "t")
    de.play_card(db, game, sp, inst, "ops", 1, "t")                     # for its CP: fine
    db.rollback()


# ── TM-008 Power of the Crown against Tanto Monta's retrieval ─────────────────

from app.castle.games.tm import events as EV, impulses as I
from tests.test_rules_tm_events import FakePile, _field_of, _gv, _play

PILE = [{"id": 2, "nid": "TM-085", "name": "Peasant Revolts", "mandatory": False, "mine_this_turn": False}]


class CrownPile(FakePile):
    def __init__(self, gv, crown=True):
        super().__init__(gv, PILE)
        self.crown, self.responses = crown, []

    def hand_cards(self, faction):
        return [{"id": 9, "nid": "TM-008", "name": "Power of the Crown", "home": True}] if faction == "france" and self.crown else []

    def play_response(self, faction, i, against):
        self.responses.append((faction, i, against))
        self.crown = False
        return "Power of the Crown"


def test_power_of_the_crown_cancels_tanto_monta_retrieval():
    port = CrownPile(_gv())
    _play(port, "TM-005", "spain")
    EV.answer(port, "spain", {"option": "retrieve"})
    p = EV.answer(port, "spain", {"card": "2"})
    assert p["asks"] == "france" and "Peasant Revolts" in str(p)
    with pytest.raises(EV.Refused):
        EV.answer(port, "spain", {"crown": "yes"})                     # France's to answer
    assert EV.answer(port, "france", {"crown": "yes"}) is None
    assert port.responses == [("france", 9, "TM-005")] and not port.taken


def test_france_may_let_the_retrieval_happen():
    port = CrownPile(_gv())
    _play(port, "TM-005", "spain")
    EV.answer(port, "spain", {"option": "retrieve"})
    EV.answer(port, "spain", {"card": "2"})
    EV.answer(port, "france", {"crown": "no"})
    assert port.taken == [(2, "spain")] and not port.responses
    port = CrownPile(_gv(), crown=False)                               # played already: not asked
    _play(port, "TM-005", "spain")
    EV.answer(port, "spain", {"option": "retrieve"})
    assert EV.answer(port, "spain", {"card": "2"}) is None and port.taken == [(2, "spain")]


# ── TM-062 Witchcraft: the cancelled impulse ─────────────────────────────────

def test_a_cancelled_impulse_cannot_be_extended():
    st, _ = I.note(None, 1, "spain", "ops", set(), card="X (cancelled by Witchcraft)", cp=I.WITCHCRAFT_CP)
    st = I.no_extension(st, 1, "spain", "Witchcraft")
    st, w = I.extend(st, 1, "spain", "a naval resource", 2)
    assert st["log"][-1]["cp"] == 2 and w and "cannot be extended" in w[0]


def _card(db, nid, name, ops=3, ctype="event", home=None):
    from app.castle import models as cm
    c = cm.CastleCard(game_type_code="tm", card_natural_id=nid, name=name, deck_type="main", card_type=ctype,
                      ops_value=ops, after_event_action="discard", is_home_card=bool(home), home_card_faction=home)
    db.add(c)
    db.flush()
    return c


def test_witchcraft_cancels_a_card_played_for_its_cp(new_game, admin_api, player_api, db):
    from app.castle import models as cm
    g = new_game("tm")
    gid = g["id"]
    game = db.get(cm.CastleGame, gid)
    ps = {p.faction: p for p in game.players}
    wc = cm.CastleGameCardInstance(game_id=gid, card_id=_card(db, "TM-062", "Witchcraft", 2, "response").id,
                                   deck_type="main", state="in_hand", held_by_player_id=ps["france"].id)
    played = cm.CastleGameCardInstance(game_id=gid, card_id=_card(db, "TM-085", "Peasant Revolts", 4).id,
                                       deck_type="main", state="in_hand", held_by_player_id=ps["spain"].id)
    db.add_all([wc, played])
    db.commit()
    fr, sp = player_api("p4"), player_api("p3")
    cfg = fr("GET", f"/games/{gid}/tm/response-config").json()
    assert cfg["holds"] and cfg["options"][0]["id"] == "CP"
    fr("POST", f"/games/{gid}/tm/response-config", json={"mode": "pause", "targets": {"CP": "spain"}})
    sp("POST", f"/games/{gid}/cards/{played.id}/play", json={"play_type": "ops"})
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    pend = game.game_variables["pending_witchcraft"]
    assert pend["waiting"] == "france" and db.get(cm.CastleGameCardInstance, played.id).state == "in_hand"
    fr("POST", f"/games/{gid}/events/witchcraft-response", json={"use": True, "faction": "france"})
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    assert "pending_witchcraft" not in game.game_variables
    assert db.get(cm.CastleGameCardInstance, played.id).state == "discarded"
    assert db.get(cm.CastleGameCardInstance, wc.id).state == "discarded"
    imp = game.game_variables["tm_impulse"]["log"][-1]
    assert imp["player"] == "spain" and imp["cp"] == 2 and imp["no_extend"] == "Witchcraft"
    assert not db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="play_ops").count()


def test_a_cancelled_home_card_stays_its_owners(new_game, db):
    from app.castle import models as cm
    g = new_game("tm")
    game = db.get(cm.CastleGame, g["id"])
    sp = next(p for p in game.players if p.faction == "spain")
    inst = cm.CastleGameCardInstance(game_id=game.id, card_id=_card(db, "TM-005", "Tanto Monta", 5, "home", "spain").id,
                                     deck_type="main", state="in_hand", held_by_player_id=sp.id)
    db.add(inst)
    db.flush()
    de.tm_witchcraft_cancelled_impulse(db, game, {"kind": "replay_play", "instance_id": inst.id, "player_id": sp.id}, 1, "t")
    assert inst.state == "discarded" and inst.held_by_player_id == sp.id
    assert game.game_variables["tm_hc_played_this_turn"]["spain"] == 1
    db.rollback()


# ── TM-080 Italian Renaissance: a brand new impulse, then France's choice ──────

def test_the_new_impulse_is_not_out_of_order():
    st, _ = I.note(None, 1, "muslim", "ops", set())
    st, _ = I.note(st, 1, "portugal", "event", set(), card="Italian Renaissance")
    st = I.grant(st, 1, "portugal", "Italian Renaissance", new_impulse=True)
    st, w = I.note(st, 1, "portugal", "ops", set(), card="Any card", cp=3)
    assert not w and st["log"][-1]["bonus"] and st["current"] == "spain"
    st, w = I.note(st, 1, "portugal", "ops", set(), card="Another")                # only one
    assert w


def test_renaissance_asks_france_after_the_new_impulse(new_game, db):
    from app.castle import models as cm
    from app.castle.games.tm.events_db import EventPort
    g = new_game("tm")
    game = db.get(cm.CastleGame, g["id"])
    ps = {p.faction: p for p in game.players}
    de.tm_impulse_note(db, game, ps["muslim"], "ops", None, "t", cp=2)
    de.tm_impulse_note(db, game, ps["portugal"], "event", None, "t")
    EV.on_play(EventPort(db, game, None, "t"), "TM-080", "Italian Renaissance", "portugal")
    gv = game.game_variables
    assert gv["tm_renaissance"]["player"] == "portugal" and not gv.get("tm_event")
    assert gv["tm_impulse"]["log"][-1]["grants"]["new_impulse"] and gv["tm_impulse"]["log"][-1]["cp"] == 2
    de.tm_impulse_note(db, game, ps["portugal"], "ops", None, "t", cp=3)        # the new impulse
    assert not game.game_variables.get("tm_event")
    assert not db.query(cm.CastleActionLog).filter_by(game_id=game.id, action_type="tm_impulse_warning").count()
    de.tm_impulse_note(db, game, ps["spain"], "ops", None, "t", cp=3)           # the next one: France asked
    p = game.game_variables["tm_event"]
    assert p["nid"] == "TM-080/loyalty" and p["asks"] == "france" and "tm_renaissance" not in game.game_variables
    EV.answer(EventPort(db, game, None, "t"), "france", {"shift": "no"})
    assert not game.game_variables.get("tm_event")
    assert game.game_variables["tm_impulse"]["log"][-1]["cp"] == 3              # no CP from the later question
    db.rollback()

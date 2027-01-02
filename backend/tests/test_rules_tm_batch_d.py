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
    from tests.conftest import tm_headlines_over
    tm_headlines_over(db, g["id"])
    gid = g["id"]
    game = db.get(cm.CastleGame, gid)
    ps = {p.faction: p for p in game.players}
    wc = cm.CastleGameCardInstance(game_id=gid, card_id=_card(db, "TM-062", "Witchcraft", 2, "response").id,
                                   deck_type="main", state="in_hand", held_by_player_id=ps["france"].id)
    played = cm.CastleGameCardInstance(game_id=gid, card_id=_card(db, "TM-085", "Peasant Revolts", 4).id,
                                       deck_type="main", state="in_hand", held_by_player_id=ps["spain"].id)
    db.add_all([wc, played])
    gv = dict(game.game_variables or {})          # Spain's impulse (11.0, the order enforced)
    gv["tm_impulse"] = {"turn": game.current_turn or 1, "n": 2, "current": "spain", "log": [], "passes": 0}
    game.game_variables = gv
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
    from tests.conftest import tm_headlines_over
    tm_headlines_over(db, g["id"])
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


# ── TM-074 Espionage in the Action Phase ─────────────────────────────────────

def test_espionage_in_the_action_phase(new_game, db):
    from app.castle import models as cm
    from app.castle.games.tm.events_db import EventPort
    g = new_game("tm")
    from tests.conftest import tm_headlines_over
    tm_headlines_over(db, g["id"])
    game = db.get(cm.CastleGame, g["id"])
    ps = {p.faction: p for p in game.players}
    def mk(state, deck="main", who=None, nid="TM-085"):
        i = cm.CastleGameCardInstance(game_id=game.id, card_id=_card(db, nid, nid).id, deck_type=deck, state=state,
                                      held_by_player_id=who.id if who else None)
        db.add(i)
        return i
    for k in range(4):
        mk("in_deck")
    mk("in_deck", "naval")
    mk("in_hand", who=ps["spain"])
    db.flush()
    hand0 = {i.id for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=game.id, state="in_hand", held_by_player_id=ps["portugal"].id)}
    port = EventPort(db, game, None, "t")
    p = EV.on_play(port, "TM-074", "Espionage", "portugal")
    assert "spain" in [o["value"] for o in _field_of(p, "target")["options"]] and "portugal" not in str(_field_of(p, "target")["options"])
    p = EV.answer(port, "portugal", {"target": "spain"})
    hand = db.query(cm.CastleGameCardInstance).filter_by(game_id=game.id, state="in_hand", held_by_player_id=ps["portugal"].id).all()
    new = [i for i in hand if i.id not in hand0]
    assert sum(i.deck_type == "main" for i in new) == 3 and sum(i.deck_type == "naval" for i in new) == 1
    assert _field_of(p, "discard")["min"] == 2
    shown = db.query(cm.CastleActionLog).filter(cm.CastleActionLog.game_id == game.id,
                                               cm.CastleActionLog.action_type.like("%show%")).count()
    assert shown >= 1
    two = [i.id for i in new if i.deck_type == "main"][:2]
    assert EV.answer(port, "portugal", {"discard": [str(x) for x in two]}) is None
    assert all(db.get(cm.CastleGameCardInstance, x).state == "discarded" for x in two)
    db.rollback()


# ── TM-079 Holy War: the trade in its combats ────────────────────────────────

def _hw_gv(step="b_resp"):
    from app.castle.games.tm import battle as B
    gv = _gv(north_africa=[("oran", 3, "north_africa.inf.1")], castile=[("oran", 2, None)])
    st, _ = I.note(None, 1, "muslim", "event", set(), card="Holy War")
    gv["tm_impulse"] = I.grant(st, 1, "muslim", "Holy War", holy_war=True)
    gv["tm_engagement"] = {"id": 1, "turn": 1, "to": "oran", "step": step,
                           "battle": {"att": {"player": "muslim", "powers": ["north_africa"]},
                                      "def": {"players": ["spain"], "powers": ["castile"]}}}
    return gv, B


def test_holy_war_trades_one_unit_before_the_combat():
    from app.castle.games.tm import holy_war as HW, engagement as E
    gv, B = _hw_gv()
    o = HW.offer(gv, 1)
    assert o and o["when"] == "before" and o["space"] == "oran"
    own, theirs = o["mine"][0]["cls"], o["theirs"][0]["cls"]
    before = (B.forces(gv, "oran", ["north_africa"])["total"], B.forces(gv, "oran", ["castile"])["total"])
    HW.trade(gv, 1, own, theirs)
    assert (B.forces(gv, "oran", ["north_africa"])["total"], B.forces(gv, "oran", ["castile"])["total"]) == (before[0] - 1, before[1] - 1)
    assert HW.offer(gv, 1) is None
    with pytest.raises(E.Refused):
        HW.trade(gv, 1, own, theirs)                                   # once a combat


def test_holy_war_not_during_the_combat_nor_in_another_impulse():
    from app.castle.games.tm import holy_war as HW, engagement as E
    gv, _B = _hw_gv("b_catt")
    assert HW.offer(gv, 1) is None
    o_cls = [u["cls"] for u in HW._units(gv, "oran", ["north_africa"])][0]
    t_cls = [u["cls"] for u in HW._units(gv, "oran", ["castile"])][0]
    with pytest.raises(E.Refused, match="not during"):
        HW.trade(gv, 1, o_cls, t_cls)
    gv, _B = _hw_gv("done")
    assert HW.offer(gv, 1)["when"] == "after"
    gv["tm_impulse"], _ = I.note(gv["tm_impulse"], 1, "portugal", "ops", set())
    assert HW.offer(gv, 1) is None


# ── TM-007 / TM-010: an event's move by the Spring Deployment rules ──────────

def test_crown_of_aragon_moves_a_formation_by_the_spring_rules():
    from tests.test_rules_tm_events import FakeHands
    gv = _gv(castile=[("seville", 3, None)])
    gv["tm_markers"].append({"kind": "leader", "id": "gran_capitan", "space": "seville"})
    port = FakeHands(gv)
    _play(port, "TM-007", "spain")
    p = EV.answer(port, "spain", {"option": "move"})
    frm = [o["value"] for o in _field_of(p, "from")["options"]]
    assert "castile|seville" in frm
    p = EV.answer(port, "spain", {"from": "castile|seville"})
    units = [o["value"] for o in _field_of(p, "units")["options"] if o["value"].startswith("castile|inf|R|")][:2]
    p = EV.answer(port, "spain", {"units": units, "leader": ["gran_capitan"]})
    dests = [o["value"] for o in _field_of(p, "dest")["options"]]
    assert dests and "seville" not in dests
    to = dests[0]
    EV.answer(port, "spain", {"dest": to})
    assert any(m.get("id") == "gran_capitan" and m.get("space") == to for m in port._gv["tm_markers"])
    assert port.cps == [("spain", 2)]



def test_an_event_move_with_nothing_picked_goes_back_to_the_origins_and_may_end_with_no_move():
    """Nothing picked at the units step goes back to the origins, never to the destination
    step; and the move may be given up for the 2 CP alone (the audit of 16 Dec 2026 left
    TM-007 waiting when no formation could reach any space, or the pool could not split it)."""
    from tests.test_rules_tm_events import FakeHands
    gv = _gv(castile=[("seville", 3, None)])
    gv["tm_markers"].append({"kind": "leader", "id": "gran_capitan", "space": "seville"})
    port = FakeHands(gv)
    _play(port, "TM-007", "spain")
    EV.answer(port, "spain", {"option": "move"})
    p = EV.answer(port, "spain", {"from": "castile|seville"})
    p = EV.answer(port, "spain", {"units": [], "leader": []})
    assert port._gv["tm_event"]["data"]["step"] == "mv_from"
    assert "none" in [o["value"] for o in _field_of(p, "from")["options"]]
    p = EV.answer(port, "spain", {"from": "castile|seville"})
    p = EV.answer(port, "spain", {"units": [], "leader": ["gran_capitan"]})
    assert "none" in [o["value"] for o in _field_of(p, "dest")["options"]]
    p = EV.answer(port, "spain", {"dest": "none"})                      # back from the destinations, to who goes
    assert port._gv["tm_event"]["data"]["step"] == "mv_units"
    assert (_field_of(p, "units")["preset"], _field_of(p, "leader")["preset"]) == ([], ["gran_capitan"])
    p = EV.answer(port, "spain", {"units": [], "leader": []})
    assert port._gv["tm_event"]["data"]["step"] == "mv_from"
    EV.answer(port, "spain", {"from": "none"})
    assert not port._gv.get("tm_event") and port.cps == [("spain", 2)]
    assert any(m.get("id") == "gran_capitan" and m.get("space") == "seville" for m in port._gv["tm_markers"])


def test_an_event_move_the_counters_cannot_split_is_refused_at_the_units_step():
    """5.3: 2 off a single 4-counter with every Castilian counter on the board, each its
    own stack (no change can be made, not even with the militia's counters, 17.1):
    refused while the units can be picked again (before, the destination step refused
    it, with no way back)."""
    from tests.test_rules_tm_events import FakeHands
    gv = _gv()
    gv["tm_markers"].append({"kind": "unit", "space": "seville", "ctype": "castile.inf.4", "v": 4, "face": "R"})
    spaces = iter(s for s in sorted(D["spaces"]) if s != "seville" and D["spaces"][s].get("type") in ("simple", "fortified", "key"))
    for ct, n in (("castile.inf.1", 14), ("castile.inf.2", 6), ("castile.inf.4", 2), ("castile.inf.6", 2)):
        gv["tm_markers"] += [{"kind": "unit", "space": next(spaces), "ctype": ct, "v": int(ct[-1]), "face": "M"} for _ in range(n)]
    port = FakeHands(gv)
    _play(port, "TM-007", "spain")
    EV.answer(port, "spain", {"option": "move"})
    p = EV.answer(port, "spain", {"from": "castile|seville"})
    boxes = [o["value"] for o in _field_of(p, "units")["options"] if o["value"].startswith("castile|inf|R|")]
    with pytest.raises(EV.Refused) as e:
        EV.answer(port, "spain", {"units": boxes[:2], "leader": []})
    assert "amounts that can move: 4" in str(e.value)
    assert port._gv["tm_event"]["data"]["step"] == "mv_units"
    p = EV.answer(port, "spain", {"units": boxes[:4], "leader": []})
    assert _field_of(p, "dest")["options"]

def test_rise_of_france_allies_the_italian_independents_for_the_turn():
    from app.castle.games.tm import spring as SPR
    gv = _gv()
    assert not SPR.italy_allied_gv(gv, 1, "france", "siena")
    gv[SPR.RISE] = {"turn": 1}
    assert SPR.italy_allied_gv(gv, 1, "france", "siena") and SPR.italy_allied_gv(gv, 1, "france", "ancona", ctrl="papacy")
    assert not SPR.italy_allied_gv(gv, 1, "france", "milan")              # a key, not a simple space
    assert not SPR.italy_allied_gv(gv, 1, "spain", "siena") and not SPR.italy_allied_gv(gv, 2, "france", "siena")


def test_the_event_destinations_cross_passes_only_when_allowed():
    from types import SimpleNamespace
    from app.castle.games.tm import spring as SPR
    from app.castle import deck_engine as de
    gv = _gv(castile=[("lyon", 2, "france.inf.1")])
    g = SimpleNamespace(game_variables=gv, current_turn=1, game_type_code="tm", status="active")
    d0 = SPR.event_destinations(g, "france", "lyon", 2)
    d1 = SPR.event_destinations(g, "france", "lyon", 2, passes=1)
    assert set(d0) <= set(d1)
    passes = {a if b == "lyon" else b for a, b, k in de._tm_board_def()["edges"] if k == "pass" and "lyon" in (a, b)}
    assert not (passes & set(d0))


# ── TM-038: Spain shows three cards to France in the next Card Draw ──────────

def test_castile_split_shows_three_cards_to_france(new_game, db):
    from app.castle import models as cm
    from app.castle.games.tm.events_db import EventPort
    g = new_game("tm")
    game = db.get(cm.CastleGame, g["id"])
    ps = {p.faction: p for p in game.players}
    ids = []
    for k in range(4):
        i = cm.CastleGameCardInstance(game_id=game.id, card_id=_card(db, f"TM-08{k}", f"C{k}").id, deck_type="main",
                                      state="in_hand", held_by_player_id=ps["spain"].id)
        db.add(i)
        db.flush()
        ids.append(i.id)
    gv = dict(game.game_variables or {})
    gv["tm_castile_split"] = {"turn": (game.current_turn or 1) - 1}
    gv["rulers"] = dict(gv.get("rulers") or {}, spain="ferdinand_ii")
    de._tm_save_gv(db, game, gv)
    port = EventPort(db, game, None, "t")
    p = EV.castile_split_due(port)
    assert p["asks"] == "spain" and "tm_castile_split" not in game.game_variables
    p = EV.answer(port, "spain", {"show": [str(x) for x in ids[:3]]})
    # France reads the names; the rest of the table reads no option at all (tests/test_tm_audit3_e.py)
    assert p["asks"] == "france" and _field_of(p, "keep")["secret"]
    assert [(o["value"], o["label"]) for o in _field_of(p, "keep")["options"]] == [(str(x), f"C{k}") for k, x in enumerate(ids[:3])]
    assert db.query(cm.CastleShownCard).filter_by(game_id=game.id).count() == 3
    EV.answer(port, "france", {"keep": str(ids[1])})
    assert db.get(cm.CastleGameCardInstance, ids[1]).held_by_player_id == ps["france"].id
    gv = dict(game.game_variables)
    gv["tm_castile_split"] = {"turn": 0}
    gv["rulers"] = dict(gv["rulers"], spain="cardinal_cisneros")          # no longer the ruler: nothing
    de._tm_save_gv(db, game, gv)
    assert EV.castile_split_due(port) is None and not game.game_variables.get("tm_event")
    db.rollback()


def test_castile_split_shows_what_is_left_once_the_hand_shrinks(new_game, db):
    """The form asks for 3, then Spain gives two cards to its headline: it shows the 2
    it holds (audit: 'choose 3' could never be answered, the turn stuck)."""
    from app.castle import models as cm
    from app.castle.games.tm.events_db import EventPort
    g = new_game("tm")
    game = db.get(cm.CastleGame, g["id"])
    ps = {p.faction: p for p in game.players}
    for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=game.id, state="in_hand", held_by_player_id=ps["spain"].id):
        i.state, i.held_by_player_id = "discarded", None
    ins = []
    for k in range(4):
        i = cm.CastleGameCardInstance(game_id=game.id, card_id=_card(db, f"TM-08{k}", f"C{k}").id, deck_type="main",
                                      state="in_hand", held_by_player_id=ps["spain"].id)
        db.add(i)
        db.flush()
        ins.append(i)
    gv = dict(game.game_variables or {})
    gv["tm_castile_split"] = {"turn": (game.current_turn or 1) - 1}
    gv["rulers"] = dict(gv.get("rulers") or {}, spain="ferdinand_ii")
    de._tm_save_gv(db, game, gv)
    port = EventPort(db, game, None, "t")
    p = EV.castile_split_due(port)
    assert _field_of(p, "show")["min"] == 3
    for i in ins[:2]:
        i.state = "discarded"
        i.held_by_player_id = None
    db.flush()
    with pytest.raises(EV.Refused):
        EV.answer(port, "spain", {"show": [str(ins[2].id)]})
    p = EV.answer(port, "spain", {"show": [str(ins[2].id), str(ins[3].id)]})
    assert p["asks"] == "france" and len(_field_of(p, "keep")["options"]) == 2
    db.rollback()


# ── TM-049: a boarded Nao serves its captor, and may be recaptured ─────────

def test_boarded_nao_serves_its_captor_and_is_recaptured():
    from tests.test_rules_tm_events import _gv, _play, _field_of, FakeHands
    from app.castle.games.tm import events as EV, exploration as XP, ocean_piracy as OP
    gv = _gv()
    gv["tm_markers"] += [{"kind": "nao", "id": "nao_p01", "space": "ocean_2"},
                         {"kind": "nao", "id": "nao_s01", "space": "ocean_2"}]
    port = FakeHands(gv)
    p = _play(port, "TM-049", "spain")
    t = next(o["value"] for o in _field_of(p, "target")["options"] if o["value"] == "nao|nao_p01")
    EV.answer(port, "spain", {"target": t})
    assert XP.controller(port._gv, "nao_p01") == "spain" and OP.nao_player("nao_p01", port._gv) == "spain"
    # Portugal recaptures it from the zone where its other Nao sails
    port._gv["tm_markers"].append({"kind": "nao", "id": "nao_p11", "space": "ocean_2"})
    p = _play(port, "TM-049", "portugal")
    opts = _field_of(p, "target")["options"]
    lab = next(o for o in opts if o["value"] == "nao|nao_p01")
    assert "boarded by" in lab["label"]
    EV.answer(port, "portugal", {"target": "nao|nao_p01"})
    m = next(x for x in port._gv["tm_markers"] if x.get("id") == "nao_p01")
    assert "boarded" not in m and XP.controller(port._gv, "nao_p01") == "portugal"


def test_boarded_nao_eliminated_returns_to_its_owner():
    from app.castle.games.tm import exploration as XP
    gv = {"tm_markers": [{"kind": "nao", "id": "nao_p01", "space": "turn_track", "boarded": "spain"}]}
    assert XP.controller(gv, "nao_p01") == "portugal"


def test_boarded_squadron_is_recaptured():
    from tests.test_rules_tm_events import _gv, _play, _field_of, FakeHands
    from app.castle.games.tm import events as EV
    gv = _gv()
    sea = next(iter(D["seas"]))
    gv["tm_markers"] += [{"kind": "unit", "space": sea, "ctype": "france.ns", "v": 1, "face": "S"},
                         {"kind": "unit", "space": sea, "ctype": "spain.ns", "v": 1, "face": "S"}]
    port = FakeHands(gv)
    p = _play(port, "TM-049", "france")
    t = next(o["value"] for o in _field_of(p, "target")["options"] if o["value"].startswith("ns|"))
    EV.answer(port, "france", {"target": t})
    i = next(i for i, m in enumerate(port._gv["tm_markers"]) if m.get("boarded"))
    assert port._gv["tm_markers"][i]["orig"] == "spain.ns"
    port._gv["tm_markers"].append({"kind": "unit", "space": sea, "ctype": "spain.ns", "v": 1, "face": "S"})
    p = _play(port, "TM-049", "spain")
    EV.answer(port, "spain", {"target": EV.squadron_ref(port._gv["tm_markers"][i])})
    m = port._gv["tm_markers"][i]
    assert m["ctype"] == "spain.ns" and "boarded" not in m and "orig" not in m


# ── TM-120 with Alexander VI: the Muslim's Papacy (21.7) ─────────────────────

def _papal_gv():
    from tests.test_rules_tm_events import _gv
    gv = _gv()
    gv["current_pope"] = "alexander_vi"
    gv["papacy_ally"] = "none"
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), "rome", "papacy")    # the test board shows Rome as France's
    return gv


class _BullPort:
    def __init__(self, base):
        self.base, self.bull = base, []

    def __getattr__(self, k):
        return getattr(self.base, k)

    def card_to_hand(self, nid, faction):
        self.bull.append((nid, faction))
        return "spain"


def _regs(gv, sid):
    return sum(int(m.get("v") or 1) for m in gv["tm_markers"] if m.get("space") == sid and m.get("ctype") == "papacy.reg.2-1")


def test_the_muslims_borgia_takes_the_papacy_with_alexander_vi():
    from tests.test_rules_tm_events import FakeEv, _play
    from app.castle.games.tm import events as EV, borgia as BG, engagement as E
    gv = _papal_gv()
    gv["tm_markers"].append({"kind": "unit", "space": "ravenna", "ctype": "papacy.reg.2-1", "v": 2})
    port = FakeEv(gv)
    port.card_to_hand = lambda nid, f: port.__dict__.setdefault("bull", []).append((nid, f)) or "spain"
    assert _play(port, "TM-120", "muslim") is None
    g = port._gv
    assert BG.active(g) and g["tm_borgia_by"] == "muslim" and port.bull == [("TM-130", "muslim")]
    assert _regs(g, "rome") == 7 and _regs(g, "ravenna") == 0
    assert any(m.get("id") == "borgia" and m.get("space") == "rome" for m in g["tm_markers"])
    j = port.logged("tm_borgia_papacy")[0]
    assert j["place"] == "Rome" and j["bull"] == "spain"
    # the Papal units: the Muslim's to move, at war with everybody, the Muslims included
    picks = [{"cls": "papacy|reg|", "n": 2}]
    assert E.mover_player(g, picks) == "muslim" and E.mover_player(g, [{"item": {"kind": "leader", "id": "borgia"}}]) == "muslim"
    assert E.at_war(g, "papacy", "castile") and E.at_war(g, "north_africa", "papacy") and not E.friendly(g, "papacy", "nasrid")


def test_borgia_without_alexander_vi_is_the_cards_placement():
    from tests.test_rules_tm_events import FakeEv, _play
    from app.castle.games.tm import borgia as BG
    gv = _papal_gv()
    gv["current_pope"] = "innocent_viii"
    port = FakeEv(gv)
    _play(port, "TM-120", "muslim")                       # no Italian space of the Muslim: nothing
    assert not BG.active(port._gv)
    assert BG.can_take(dict(gv, current_pope="alexander_vi", papacy_ally="spain")) == "the Papacy is not inactive"


def test_the_papal_units_of_a_christian_ally_are_its_own():
    from tests.test_rules_tm_events import _gv
    from app.castle.games.tm import engagement as E
    gv = _gv()
    gv["papacy_ally"] = "spain"
    assert E.mover_player(gv, [{"cls": "papacy|reg|", "n": 1}]) == "spain"
    assert E.friendly(gv, "castile", "papacy") and E.at_war(gv, "nasrid", "papacy") and not E.at_war(gv, "france", "papacy")


def test_alexander_vi_dies_and_the_muslims_papacy_ends():
    from tests.test_rules_tm_events import FakeEv, _play, _vp, _own
    from app.castle.games.tm import events as EV, borgia as BG
    gv = _papal_gv()
    BG.take(gv, 3)
    _own(gv, "florence", "papacy")                          # a key taken by the Papal units
    _own(gv, "nice", "papacy")                              # a strategic space (Nice counts)
    gv["tm_markers"].append({"kind": "unit", "space": "florence", "ctype": "papacy.reg.2-1", "v": 2})
    port = FakeEv(gv, dice=[1, 1, 1, 6])
    _play(port, "TM-039", "portugal")                       # Julius II: Alexander VI dies
    g = port._gv
    j = port.logged("tm_borgia_papacy_end")[0]
    assert j["vp"] == 2 and set(j["vp_spaces"]) == {"Florence", "Nice"} and "vp_borgia_papacy" in _vp(port, "muslim")
    assert not BG.active(g) and _regs(g, "florence") == 0
    b = EV._board(g, 3)
    assert b.controller("florence") == "florence" and b.controller("nice") == "independent"
    assert any(m.get("space") == "florence" and EV.E._power(m) == "florence" for m in g["tm_markers"] if m.get("kind") == "unit")


def test_the_roman_curia_takes_the_papacy_from_the_muslim():
    from tests.test_rules_tm_events import FakeEv, _play
    from app.castle.games.tm import borgia as BG
    gv = _papal_gv()
    BG.take(gv, 3)
    port = FakeEv(gv, dice=[6, 1, 1, 1])                    # Spain wins the check
    _play(port, "TM-089", "spain")
    from app.castle.games.tm import events as EV
    EV.answer(port, "spain", {"option": "infl", "check": "yes"})
    assert not BG.active(port._gv) and port.logged("tm_borgia_papacy_end")[0]["why"] == "the Roman Curia"


def test_the_papal_winter_reinforcement_and_spring_deployment():
    from types import SimpleNamespace
    from app.castle.games.tm import borgia as BG, spring as SPR
    gv = _papal_gv()
    BG.take(gv, 3)
    ms = list(gv["tm_markers"])
    assert BG.winter_reinforcement(gv, 4, ms) and _regs(dict(gv, tm_markers=ms), "rome") == 8
    assert BG.winter_reinforcement(gv, 5, list(gv["tm_markers"])) is None
    g5 = SimpleNamespace(game_variables=gv, current_turn=5, game_type_code="tm", status="active")
    assert "papacy" in SPR.deploy_powers(g5, "muslim")
    assert "papacy" not in SPR.deploy_powers(SimpleNamespace(game_variables=gv, current_turn=4), "muslim")


def test_papal_regulars_never_beyond_their_six_counters():
    """5.3: the audit of 16 Dec 2026 found seven Papal regular counters on the map (a
    reinforcement, a top-up after the succession, with counters elsewhere)."""
    from app.castle.games.tm import borgia as BG
    gv = _papal_gv()
    BG.take(gv, 3)                                            # 2, 2, 2, 1 in Rome
    ms = list(gv["tm_markers"]) + [{"kind": "unit", "space": s, "ctype": "papacy.reg.2-1", "v": 2} for s in ("florence", "naples")]
    assert BG.winter_reinforcement(gv, 4, ms)                 # the 1 in Rome turned to its 2 face
    assert sum(1 for m in ms if m.get("ctype") == "papacy.reg.2-1") == 6 and _regs(dict(gv, tm_markers=ms), "rome") == 8
    ms2 = list(ms)
    assert "5.3" in BG.winter_reinforcement(gv, 4, ms2) and len(ms2) == len(ms)
    assert BG.add_regulars(ms2, "ravenna", 3) == 0


def test_borgia_stays_while_alexander_vi_is_pope(new_game, admin_api, db):
    from app.castle import models as cm
    g = new_game("tm")
    gid = g["id"]
    ms = copy.deepcopy(D["initial"]) + [{"kind": "leader", "id": "borgia", "space": "naples"}]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": ms, "tm_board": True,
                                                                           "current_pope": "alexander_vi"}})
    game = db.query(cm.CastleGame).get(gid)
    de._tm_borgia_leaves(db, game, 2, 1, "t")
    db.commit()
    ms = admin_api("GET", f"/games/{gid}").json()["game_variables"]["tm_markers"]
    assert any(m.get("id") == "borgia" for m in ms)


def test_the_papal_bull_goes_to_the_muslims_hand(new_game, db):
    from app.castle import models as cm
    from app.castle.games.tm.events_db import EventPort
    g = new_game("tm")
    game = db.query(cm.CastleGame).get(g["id"])
    port = EventPort(db, game, 1, "t")
    sp = port._player("spain")
    inst = cm.CastleGameCardInstance(game_id=game.id, card_id=_card(db, "TM-130", "Papal Bull", 4, "home", "papacy").id,
                                     deck_type="main", state="in_hand", held_by_player_id=sp.id)
    spare = cm.CastleGameCardInstance(game_id=game.id, card_id=_card(db, "TM-085", "Peasant Revolts", 4).id,
                                      deck_type="main", state="in_deck")
    db.add_all([inst, spare])
    db.flush()
    before = len(port._hand("spain"))
    assert port.card_to_hand("TM-130", "muslim") == "spain"
    assert inst.state == "in_hand" and inst.held_by_player_id == port._player("muslim").id
    assert len(port._hand("spain")) == before            # it went, and a card came from the deck instead


# ── TM-125: the Morisco units' rules (20.1) ─────────────────────────────────

def test_the_moriscos_are_the_muslims_and_nasrid_at_war():
    from tests.test_rules_tm_events import _gv
    from app.castle.games.tm import engagement as E, diplomacy as DIP
    gv = _gv()
    DIP._set_relation(gv, "spain", "nasrid", "war")
    assert E.player_of("morisco") == "muslim"
    assert E.at_war(gv, "morisco", "castile") and E.friendly(gv, "morisco", "nasrid")
    assert E.mover_player(gv, [{"cls": "morisco|reg|", "n": 1}]) == "muslim"
    gv["nasrids_surrender"] = True                         # then on the North African's side, but always against Spain (9.4)
    assert E.at_war(gv, "morisco", "portugal") == E.at_war(gv, "north_africa", "portugal")
    assert E.at_war(gv, "morisco", "castile") and not E.at_war(gv, "north_africa", "castile")


def test_the_moriscos_move_only_into_nasrid_spaces():
    from tests.test_rules_tm_events import _gv
    from app.castle.games.tm import movecheck as MC
    gv = _gv()
    gv["tm_markers"].append({"kind": "unit", "space": "zahara", "ctype": "morisco.reg.1", "v": 1})
    picks = [{"cls": "morisco|reg|", "n": 1}]
    w = MC.check(gv, 1, "zahara", "jerez", picks)["warnings"]
    assert any("original Nasrid home spaces" in x for x in w)
    assert not any("original Nasrid home spaces" in x for x in MC.check(gv, 1, "zahara", "setenil", picks)["warnings"])


def test_the_uprising_markers_are_unrest_for_all_but_the_nasrid():
    from tests.test_rules_tm_events import _gv
    from app.castle.games.tm import engagement as E, actions as A
    gv = _gv()
    gv["tm_markers"] += [{"kind": "piece", "type": "moriscos_up", "space": "sohail"},
                         {"kind": "unit", "space": "sohail", "ctype": "castile.inf.1", "v": 1}]
    assert "sohail" in E.unrest_spaces(gv, ["castile"]) and "sohail" not in E.unrest_spaces(gv, ["nasrid", "morisco"])
    assert "sohail" in [o["value"] for o in A.choices(gv, 1, "spain", "unrest")]
    assert "sohail" not in [o["value"] for o in A.choices(gv, 1, "france", "unrest")]
    gv2, _rep = A.execute(gv, 1, "spain", "unrest", "sohail")
    assert not E.uprising_spaces(gv2)


def test_besieging_moriscos_go_to_the_nearest_nasrid_fortified_space_in_winter():
    from tests.test_rules_tm_events import _gv
    from app.castle.games.tm import winter as W
    gv = _gv()
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), "setenil", "castile")
    gv["tm_markers"].append({"kind": "unit", "space": "setenil", "ctype": "morisco.reg.1", "v": 1})
    gv["tm_sieges"] = {"setenil": {"besieger": "muslim", "powers": ["morisco"], "turn": 1}}
    info, ms = W.upkeep(gv, 1, lambda n: [6] * n)
    row = next(m for m in info["morisco"] if m["what"] == "besiegers")
    m = next(x for x in ms if x.get("ctype") == "morisco.reg.1")
    assert row["to"] and m["space"] != "setenil"


def test_after_the_surrender_the_moriscos_act_in_one_impulse_a_turn():
    from tests.test_rules_tm_events import _gv
    from app.castle.games.tm import movecheck as MC, moves as mv
    gv = _gv()
    gv["nasrids_surrender"] = True
    gv["tm_impulse"] = {"turn": 1, "n": 1, "current": "muslim", "log": [{"n": 1, "player": "muslim", "kind": "ops", "cp": 2}]}
    gv["tm_markers"].append({"kind": "unit", "space": "zahara", "ctype": "morisco.reg.1", "v": 1})
    picks = [{"cls": "morisco|reg|", "n": 1}]
    gv2, _ = mv.apply(gv, "zahara", "setenil", picks, 1)
    assert gv2["tm_morisco_active"] == {"turn": 1, "n": 1}
    assert not any("one impulse a turn" in w for w in MC.check(gv2, 1, "setenil", "zahara", picks)["warnings"])
    gv2["tm_impulse"]["log"].append({"n": 2, "player": "muslim", "kind": "ops", "cp": 2})
    assert any("one impulse a turn" in w for w in MC.check(gv2, 1, "setenil", "zahara", picks)["warnings"])


def test_an_event_move_too_big_for_its_leader_is_refused_at_the_units_step():
    """5.0: more units than the leader commands is refused while the units can be
    picked again (before, the destination step refused it, with no way back: audit)."""
    from tests.test_rules_tm_events import FakeHands
    gv = _gv(castile=[("seville", 8, None)])
    port = FakeHands(gv)
    _play(port, "TM-007", "spain")
    EV.answer(port, "spain", {"option": "move"})
    p = EV.answer(port, "spain", {"from": "castile|seville"})
    boxes = [o["value"] for o in _field_of(p, "units")["options"] if o["value"].startswith("castile|inf|R|")]
    with pytest.raises(EV.Refused, match="Too many units, 6"):
        EV.answer(port, "spain", {"units": boxes[:6], "leader": []})
    assert port._gv["tm_event"]["data"]["step"] == "mv_units"
    p = EV.answer(port, "spain", {"units": boxes[:4], "leader": []})
    assert _field_of(p, "dest")["options"]


def test_an_event_move_of_both_powers_without_their_leader_is_refused_at_the_units_step():
    """The audit of 16 Dec 2026: Aragonese units picked with a Castilian leader (Ferdinand,
    who commands both, stays behind) were refused only at the destination, with no way
    back; now at the units step, which stays open."""
    from tests.test_rules_tm_events import FakeHands
    gv = _gv(castile=[("seville", 3, None)])
    gv["tm_markers"] += [{"kind": "unit", "space": "seville", "ctype": "aragon.inf.1", "v": 1, "face": "R"} for _ in range(2)]
    gv["tm_markers"] += [{"kind": "leader", "id": "mendoza", "space": "seville"},
                         {"kind": "leader", "id": "ferdinand", "space": "seville"}]
    port = FakeHands(gv)
    _play(port, "TM-007", "spain")
    EV.answer(port, "spain", {"option": "move"})
    p = EV.answer(port, "spain", {"from": "castile|seville"})
    arag = [o["value"] for o in _field_of(p, "units")["options"] if o["value"].startswith("aragon|")][:1]
    assert arag
    with pytest.raises(EV.Refused, match="commands both"):
        EV.answer(port, "spain", {"units": arag, "leader": ["mendoza"]})
    assert port._gv["tm_event"]["data"]["step"] == "mv_units"
    p = EV.answer(port, "spain", {"units": arag, "leader": ["ferdinand"]})
    assert _field_of(p, "dest")["options"]


def test_papal_reinforcement_merges_two_one_face_counters_to_free_one():
    """17.1 (the moderator's ruling of 16 Dec 2026): with all six Papal regular counters on
    the map, two 1-face counters in one space become one 2-face counter, and the freed one
    brings the reinforcement; with no pair to merge, there is no reinforcement."""
    from app.castle.games.tm import borgia as BG
    REG = "papacy.reg.2-1"
    ms = [{"kind": "unit", "space": "rome", "ctype": REG, "v": 2} for _ in range(4)] + \
         [{"kind": "unit", "space": "ancona", "ctype": REG, "v": 1} for _ in range(2)]
    assert BG.add_regulars(ms, "rome", 1) == 1
    assert sum(1 for m in ms if m.get("ctype") == REG) == 6
    assert sorted(int(m["v"]) for m in ms if m.get("space") == "ancona") == [2]
    assert sum(int(m["v"]) for m in ms if m.get("space") == "rome") == 9
    # 1-face counters in different spaces cannot be merged
    ms = [{"kind": "unit", "space": "rome", "ctype": REG, "v": 2} for _ in range(4)] + \
         [{"kind": "unit", "space": s, "ctype": REG, "v": 1} for s in ("ancona", "ravenna")]
    assert BG.add_regulars(ms, "rome", 1) == 0 and len(ms) == 6

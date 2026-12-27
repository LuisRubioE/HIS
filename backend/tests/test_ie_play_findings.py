"""IE: what playing whole games by hand found (24 Dec 2026), one test each."""
import copy
import json
import os

from app.castle import deck_engine as de
from app.castle import models as cm
from app.castle.games.ie import sequence as S
from app.castle.games.ie import sequence_db as DB
from app.castle.games.ie import victory as V
from tests.test_ie_enforce_defaults import OLD_STORED, POWERS, SEAT, _act, _action_game, _by_hand, _gv, _store
from tests.test_ie_hand_options import _give, _opts, _play

BOARD = json.load(open(os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "castle", "static", "data",
                                    "ie-board.json")))


def _empty_hand(db, gid, power):
    p = next(x for x in db.get(cm.CastleGame, gid).players if x.faction == power)
    for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, held_by_player_id=p.id, state="in_hand"):
        i.state, i.held_by_player_id = "discarded", None
    db.commit()


def _passed(db, gid, power):
    db.expire_all()
    return next(x for x in db.get(cm.CastleGame, gid).players if x.faction == power).passed_current_turn


def _map(db, gid, **tracks):
    """The set-up's map in play, with these tracks moved: wtt=5 -> wtt.5."""
    ms = copy.deepcopy(BOARD["initialMarkers"])
    for t, n in tracks.items():
        m = next(m for m in ms if m["type"] == t)
        m["space"] = f"{t}.{n}"
    gv = _gv(db, gid)
    gv.update(ie_board=True, ie_markers=ms)
    _store(db, gid, gv)


def _draw(api, gid, f):
    return api("POST", f"/games/{gid}/cards/draw", params={"faction": f}, json={"deck_type": "main"})


# 12.0: there is no hard passing
def test_the_last_card_that_draws_leaves_the_player_in(new_game, admin_api, player_api, db):
    gid = _action_game(new_game, admin_api, player_api)
    ge = player_api(SEAT["germany"])
    _empty_hand(db, gid, "germany")
    iid = _give(db, gid, "germany", "IE-068", "Colonial Troops", "event")
    from app.castle.games.ie import cards as CARDS
    assert "draw" in CARDS.get("IE-068").tags
    gv = _gv(db, gid)                                            # the event resolved by hand
    _store(db, gid, dict(gv, ie_auto=[x for x in gv["ie_auto"] if x != "events"]))
    _play(ge, gid, "germany", iid, "event")
    assert not _passed(db, gid, "germany")                       # its draw is still to be made
    _act(ge, gid, "germany", "end_impulse")
    assert _passed(db, gid, "germany")                           # nothing drawn: passed now
    pl = next(p for p in db.get(cm.CastleGame, gid).players if p.faction == "germany")
    de.draw_card(db, db.get(cm.CastleGame, gid), pl, 1, "test")  # a card comes late: it plays on
    db.commit()
    assert not _passed(db, gid, "germany")


def test_who_passed_by_itself_stays_passed_when_a_card_comes(new_game, admin_api, player_api, db):
    gid = _action_game(new_game, admin_api, player_api)
    _empty_hand(db, gid, "germany")
    player_api(SEAT["germany"])("POST", f"/games/{gid}/end-turn", params={"faction": "germany"})
    pl = next(p for p in db.get(cm.CastleGame, gid).players if p.faction == "germany")
    assert "auto_passed" not in (pl.extra_state or {})
    de.draw_card(db, db.get(cm.CastleGame, gid), pl, 1, "test")
    db.commit()
    assert _passed(db, gid, "germany")


# 23.0: the active player rolls the crisis
def test_world_tension_at_5_holds_the_impulse_until_the_crisis_is_rolled(new_game, admin_api, player_api, db):
    gid = _action_game(new_game, admin_api, player_api)
    ge = player_api(SEAT["germany"])
    iid = _give(db, gid, "germany", "IE-951", "An event", "event")
    _play(ge, gid, "germany", iid, "event")
    _map(db, gid, wtt=5)
    w = admin_api("GET", f"/games/{gid}/ie/seq").json()["waiting"]
    assert w["who"] == ["germany"] and "Crisis" in w["what"]
    r = _act(ge, gid, "germany", "end_impulse", ok=False)
    assert r.status_code == 400 and "Crisis table" in r.json()["detail"]
    gv = _gv(db, gid)
    gv["ie_rules"] = dict(OLD_STORED)                            # "warn": it goes on, with a line
    _store(db, gid, gv)
    _act(ge, gid, "germany", "end_impulse")


# IE-021, IE-027
def test_national_railroad_industrializes_with_no_roll(new_game, admin_api, player_api, db):
    gid = _action_game(new_game, admin_api, player_api)
    ge = player_api(SEAT["germany"])
    iid = _give(db, gid, "germany", "IE-021", "National Railroad", "event")
    _play(ge, gid, "germany", iid, "ops")
    _act(ge, gid, "germany", "industrialize")
    db.expire_all()
    out = de.ie_industrialize(db, db.get(cm.CastleGame, gid), 1, "test")["results"]
    ge_row = next(r for r in out if r["faction"] == "germany")
    assert ge_row["auto"] and ge_row["success"] and ge_row["die"] is None and ge_row["card"] == "IE-021"
    pl = next(p for p in db.get(cm.CastleGame, gid).players if p.faction == "germany")
    assert not {"industrialization_card"} & set(pl.extra_state or {})


# 2.4
def test_austrias_ninth_goal_is_not_in_the_1850_campaign(new_game, db):
    if db.query(cm.CastleCard).filter_by(game_type_code="ie", card_natural_id="IE-231").first() is None:
        db.add(cm.CastleCard(game_type_code="ie", card_natural_id="IE-231", name="Precarious Position", card_type="objective",
                             deck_type="ng", ops_value=0, home_card_faction="austria"))
        db.commit()
    try:
        gid = new_game("ie")["id"]
    finally:                                                     # the catalogue is shared by the tests
        db.delete(db.query(cm.CastleCard).filter_by(game_type_code="ie", card_natural_id="IE-231").one())
        db.commit()
    ids = {i.card.card_natural_id for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, deck_type="ng")}
    assert "IE-231" not in ids


# IE-069, IE-070, IE-079
def test_the_cards_that_leave_the_game_sometimes(new_game, db):
    gid = new_game("ie")["id"]
    _map(db, gid)
    g = db.get(cm.CastleGame, gid)
    card = lambda n: cm.CastleCard(game_type_code="ie", card_natural_id=n, name=n, card_type="event")
    g.current_turn = 4
    assert not DB.leaves_the_game(g, card("IE-069"), "event")
    g.current_turn = 5
    assert DB.leaves_the_game(g, card("IE-069"), "event")
    assert not DB.leaves_the_game(g, card("IE-070"), "ops") and not DB.leaves_the_deck(g, card("IE-079"))
    ms = [m for m in copy.deepcopy(g.game_variables["ie_markers"])]
    for m in ms:
        if m["type"] == "italy_unified":
            m["face"] = 1
    ms += [{"kind": "piece", "type": "uk_infl", "space": s, "face": 1} for s in ("tunisia", "tripoli", "benghazi")]
    g.game_variables = dict(g.game_variables, ie_markers=ms)
    assert DB.leaves_the_game(g, card("IE-070"), "ops") and not DB.leaves_the_game(g, card("IE-070"), "event")
    assert DB.leaves_the_deck(g, card("IE-079")) and not DB.leaves_the_game(g, card("IE-046"), "event")
    db.rollback()


# IE-006, IE-002
def test_the_card_aux_armes_takes_back_may_be_played_at_once(new_game, admin_api, player_api, db):
    gid = _action_game(new_game, admin_api, player_api)
    gv = _gv(db, gid)
    st = gv["ie_seq"]
    st["impulse"].update(active="france", open=True, n=3, once={}, passed_in_row=[],
                         card={"nid": "IE-006", "name": "Aux Armes", "use": "event", "cp": 0},
                         cp={"total": 0, "spent": 0, "lines": [], "chain": [], "single": False})
    _store(db, gid, gv)
    fr = player_api(SEAT["france"])
    back = _give(db, gid, "france", "IE-046", "French Intervention", "event")
    other = _give(db, gid, "france", "IE-951", "An event", "event")
    o = _opts(fr, gid, "france")
    assert o[back] == {"ops": None, "event": None} and o[other]["ops"]
    _play(fr, gid, "france", back, "event")
    assert _gv(db, gid)["ie_seq"]["impulse"]["card"]["nid"] == "IE-046"
    assert "one card an impulse" in _opts(fr, gid, "france")[other]["ops"]


def test_the_card_german_general_staff_takes_back_waits(new_game, admin_api, player_api, db):
    gid = _action_game(new_game, admin_api, player_api)
    _by_hand(db, gid, "responses")
    gv = _gv(db, gid)
    gv["ie_seq"]["impulse"].update(active="germany", open=True, n=1, once={}, passed_in_row=[],
                                   card={"nid": "IE-002", "name": "German General Staff", "use": "event", "cp": 0},
                                   cp={"total": 0, "spent": 0, "lines": [], "chain": [], "single": False})
    _store(db, gid, gv)
    ge = player_api(SEAT["germany"])
    iid = _give(db, gid, "germany", "IE-062", "Miscommunication", "combat")
    inst = db.get(cm.CastleGameCardInstance, iid)
    inst.state, inst.held_by_player_id = "discarded", None
    db.commit()
    g = db.get(cm.CastleGame, gid)
    de.retrieve_from_discard(db, g, next(p for p in g.players if p.faction == "germany"), inst, 1, "test")
    db.commit()
    assert "cannot be played this impulse" in _opts(ge, gid, "germany")[iid]["event"]
    assert _play(ge, gid, "germany", iid, "event", ok=False).status_code == 400
    _act(ge, gid, "germany", "end_impulse")
    assert _opts(ge, gid, "germany")[iid]["event"] is None        # a combat card, out of its impulse


# "Playable by", "Cannot be played by"
def test_an_event_that_is_not_for_that_power(new_game, admin_api, player_api, db):
    gid = _action_game(new_game, admin_api, player_api)
    ge = player_api(SEAT["germany"])
    papal = _give(db, gid, "germany", "IE-070", "Papal Influence", "event")
    qing = _give(db, gid, "germany", "IE-034", "Decline of the Qing", "event")
    iron = _give(db, gid, "germany", "IE-061", "Ironclads", "combat")
    _map(db, gid)
    _by_hand(db, gid, "responses")                      # its moment on the card, not asked for
    o = _opts(ge, gid, "germany")
    assert o[papal]["ops"] is None and "not for Germany" in o[papal]["event"]
    assert o[qing]["ops"] is None and "once it is unified" in o[qing]["event"]
    assert o[iron]["event"] is None
    gv = _gv(db, gid)
    gv["ie_effects"] = {"dreadnought": {"turn": 1}}
    _store(db, gid, gv)
    assert "after Dreadnought" in _opts(ge, gid, "germany")[iron]["event"]
    assert _play(ge, gid, "germany", papal, "event", ok=False).status_code == 400
    _play(ge, gid, "germany", papal, "ops")


# IE-082
def test_wilhelm_ii_takes_bismarck_away_at_the_end_of_the_turn(new_game, db):
    card = db.query(cm.CastleCard).filter_by(game_type_code="ie", is_home_card=True, home_card_faction="germany").first()
    was = card.card_natural_id
    card.card_natural_id = "IE-001"                              # one of the test catalogue's, for this test only
    db.commit()
    try:
        _bismarck(new_game, db)
    finally:
        card.card_natural_id = was
        db.commit()


def _bismarck(new_game, db):
    for auto in (True, False):
        gid = new_game("ie")["id"]
        g = db.get(cm.CastleGame, gid)
        g.game_variables = dict(g.game_variables or {}, ie_effects={"wilhelm_ii": {"turn": 4, "by": "germany"}},
                                ie_auto=["end"] if auto else [])
        db.commit()
        of = lambda: (db.query(cm.CastleGameCardInstance).join(cm.CastleCard)
                      .filter(cm.CastleGameCardInstance.game_id == gid, cm.CastleCard.card_natural_id == "IE-001").one())
        de._ie_wilhelm_ii(db, g, 3, 1, "test")
        assert of().state != "removed"
        de._ie_wilhelm_ii(db, g, 4, 1, "test")
        assert (of().state == "removed") == auto
        line = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="ie_card_removed").one()
        assert bool(line.action_data.get("by_hand")) != auto
        db.commit()


# 2.4.1: the bar names who owes a National Goal
def test_the_end_phase_waits_for_the_national_goals(new_game, admin_api, player_api, db):
    gid = _action_game(new_game, admin_api, player_api)
    gv = _gv(db, gid)
    gv["ie_seq"]["phase"] = "end"
    _store(db, gid, gv)
    for p in db.get(cm.CastleGame, gid).players:
        p.passed_current_turn = p.faction != "moderator"
        done = {"militarism": {"kind": "army", "turn": 1}}
        p.extra_state = dict(p.extra_state or {}, **done, ng_selected_turns=[1] if p.faction == "uk" else [])
    db.commit()
    w = admin_api("GET", f"/games/{gid}/ie/seq").json()["waiting"]
    assert w["who"] == [p for p in POWERS if p != "uk"] and "National Goal" in w["what"]


# IE-016
def test_the_cp_of_liberal_reforms_build_no_new_army(db):
    from app.castle.games.ie import build as B
    st = S.fresh(1, "action")
    st["impulse"] = {"active": "germany", "open": True, "card": {"nid": "IE-016"}}
    bd = lambda nid: B.Board([], "germany", {"ie_seq": dict(st, impulse=dict(st["impulse"], card={"nid": nid}))}, 1)
    ps = B.liberal_reforms_problems(bd("IE-016"))
    assert ps and "new armies" in ps[0]["msg"] and not ps[0].get("reading")
    assert B.liberal_reforms_problems(bd("IE-016"), reserve=True)[0]["reading"]
    assert B.liberal_reforms_problems(bd("IE-017")) == []


# IE-049
def test_bavaria_under_austria_still_counts_as_its_ally_for_the_goals():
    ms = [m for m in copy.deepcopy(BOARD["initialMarkers"]) if m.get("space") != "bavaria"]
    held = ms + [{"kind": "piece", "type": "austria_infl", "space": "bavaria", "face": 1}]
    eff = {"south_german_confederation": {"turn": 1, "by": "austria"}}
    n = lambda m, e: V.m_alliances(V.Scene(m, effects=e), "austria")
    assert n(held, eff) == n(held, {}) + 1
    assert n(ms, eff) == n(ms, {})                                # Austria no longer controls it


def test_the_set_ups_hands_are_what_its_map_gives():
    from app.castle.hand_sizes import ie_hand_size
    assert de._HAND_SIZES_BY_GAME["ie"] == {p: ie_hand_size(BOARD["initialMarkers"], p) for p in POWERS}


def test_the_bar_says_an_event_is_carried_out():
    st = S.fresh(1, "action")
    st["impulse"] = {"active": "uk", "open": True, "card": {"nid": "IE-017", "use": "event"}, "cp": {"total": 0, "spent": 0}}
    assert "carries out its event" in S.waiting(st)["what"]
    st["impulse"].update(card={"nid": "IE-017", "use": "cp"}, cp={"total": 2, "spent": 0})
    assert "spends the impulse's CP" in S.waiting(st)["what"]

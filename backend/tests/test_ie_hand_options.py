"""IE: a player's hand offers only what can be played now, as TM's does (the owner's request of
24 Dec 2026), where the order of play is enforced; with a warning every button stays, and the
moderator sees that player's, and the page gives him the others if he asks. The buttons and the play use one judgement (sequence_db._verdict).
And a response or combat card played for its CP is an impulse like any other (9.1.2 and 9.1.3
speak of the events): it was noted as a response, with neither the impulse nor the CP."""
from app.castle import models as cm
from app.castle.games.ie import sequence as S
from tests.test_ie_enforce_defaults import OLD_STORED, POWERS, SEAT, _act, _action_game, _by_hand, _gv, _store


def _give(db, gid, power, nid, name, kind, ops=3, mandatory=False):
    p = next(x for x in db.get(cm.CastleGame, gid).players if x.faction == power)
    card = db.query(cm.CastleCard).filter_by(game_type_code="ie", card_natural_id=nid).first()
    if card is None:
        card = cm.CastleCard(game_type_code="ie", card_natural_id=nid, name=name, card_type=kind,
                             deck_type="main", ops_value=ops, mandatory_event=mandatory,
                             available_from_turn=99)        # never dealt in other games
        db.add(card)
        db.flush()
    inst = cm.CastleGameCardInstance(game_id=gid, card_id=card.id, deck_type="main", turn_entered=1,
                                     state="in_hand", held_by_player_id=p.id)
    db.add(inst)
    db.commit()
    return inst.id


def _opts(api, gid, f):
    return {c["id"]: c.get("ie_play") for c in
            api("GET", f"/games/{gid}/hand", params={"faction": f}).json() if c["deck_type"] != "ng"}


def _play(api, gid, f, iid, t, ok=True):
    return api("POST", f"/games/{gid}/cards/{iid}/play", params={"faction": f}, json={"play_type": t}, ok=ok)


def test_the_active_power_may_play_and_the_others_only_their_responses(new_game, admin_api, player_api, db):
    gid = _action_game(new_game, admin_api, player_api)
    ids = {}
    for f in ("germany", "uk"):
        ids[f] = (_give(db, gid, f, "IE-951", "An event", "event"),
                  _give(db, gid, f, "IE-023", "New Rifles", "response"),
                  _give(db, gid, f, "IE-952", "A mandatory", "mandatory", mandatory=True))
    o = _opts(player_api(SEAT["germany"]), gid, "germany")
    ev, resp, mand = ids["germany"]
    assert o[ev] == {"ops": None, "event": None}
    assert o[resp]["ops"] is None and "when its moment comes" in o[resp]["event"]      # CASTLE asks for it (responses.py)
    assert o[mand]["event"] is None and "must be played as an event" in o[mand]["ops"]
    o = _opts(player_api(SEAT["uk"]), gid, "uk")
    ev, resp, mand = ids["uk"]
    assert "Germany's impulse, not yours" in o[ev]["ops"] and o[ev]["event"] == o[ev]["ops"]
    assert S.ENFORCED_TAIL not in o[ev]["ops"]
    assert "when its moment comes" in o[resp]["event"] and "not yours" in o[resp]["ops"]
    assert o[mand]["ops"] and o[mand]["event"]
    # a game without the response system: its event is offered always, its moment on the card
    _by_hand(db, gid, "responses")
    assert _opts(player_api(SEAT["uk"]), gid, "uk")[resp]["event"] is None
    # the moderator in a player's view sees the same (28 Dec 2026)
    assert _opts(admin_api, gid, "uk") == _opts(player_api(SEAT["uk"]), gid, "uk")


def test_the_buttons_say_what_the_play_answers(new_game, admin_api, player_api, db):
    gid = _action_game(new_game, admin_api, player_api)
    uk, ge = player_api(SEAT["uk"]), player_api(SEAT["germany"])
    mine = [_give(db, gid, "uk", "IE-951", "An event", "event"), _give(db, gid, "uk", "IE-023", "New Rifles", "response")]
    o = _opts(uk, gid, "uk")
    for iid in mine:
        for t in ("ops", "event"):
            r = _play(uk, gid, "uk", iid, t, ok=False)
            assert (r.status_code == 200) == (o[iid][t] is None), (t, r.text)
            if o[iid][t]:
                assert r.json()["detail"] == o[iid][t] + S.ENFORCED_TAIL
    # one card an impulse: Germany's other cards rest until its impulse ends, then the UK's wake
    a, b = _give(db, gid, "germany", "IE-951", "An event", "event"), _give(db, gid, "germany", "IE-951", "An event", "event")
    _play(ge, gid, "germany", a, "ops")
    o = _opts(ge, gid, "germany")
    assert "one card an impulse" in o[b]["ops"] and o[b]["event"]
    _act(ge, gid, "germany", "end_impulse")
    assert _opts(uk, gid, "uk")[mine[0]] == {"ops": None, "event": None}


def test_where_the_order_only_warns_every_button_stays(new_game, admin_api, player_api, db):
    gid = _action_game(new_game, admin_api, player_api)
    for rules in (dict(OLD_STORED), None, dict(S.NEW_RULES, order="off")):
        gv = _gv(db, gid)
        gv.pop("ie_rules", None)
        if rules:
            gv["ie_rules"] = rules
        _store(db, gid, gv)
        for f in POWERS:
            o = _opts(player_api(SEAT[f]), gid, f)
            assert o and all(v is None for v in o.values()), (f, rules)


def test_a_response_card_for_its_cp_is_an_impulse(new_game, admin_api, player_api, db):
    gid = _action_game(new_game, admin_api, player_api)
    _by_hand(db, gid, "responses")
    iid = _give(db, gid, "germany", "IE-023", "New Rifles", "response")
    _play(player_api(SEAT["germany"]), gid, "germany", iid, "ops")
    st = _gv(db, gid)["ie_seq"]
    ops = db.get(cm.CastleGameCardInstance, iid).card.ops_value
    assert S.active(st) == "germany" and S.open_impulse(st) and S.cp_left(st) == ops > 0
    # its event, out of the impulse, takes none
    iid = _give(db, gid, "uk", "IE-023", "New Rifles", "response")
    _play(player_api(SEAT["uk"]), gid, "uk", iid, "event")
    st = _gv(db, gid)["ie_seq"]
    assert S.active(st) == "germany" and st["log"][-1]["kind"] == "response"


def test_no_card_before_the_diplomacy_even_if_nobody_opened_it(new_game, player_api, db):
    gid = new_game("ie")["id"]                         # no page has read the Diplomacy: no row yet
    ge = player_api(SEAT["germany"])
    iid = _give(db, gid, "germany", "IE-951", "An event", "event")
    assert "Diplomacy Phase is still under way" in _opts(ge, gid, "germany")[iid]["ops"]
    assert _play(ge, gid, "germany", iid, "ops", ok=False).status_code == 400
    assert _gv(db, gid)["ie_seq"]["phase"] == "diplomacy"

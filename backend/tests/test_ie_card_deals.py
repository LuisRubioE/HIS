"""IE 11.1: card draws announced on the Diplomacy panel, confirmed, and made when the phase ends."""
import pytest

from app.castle.games.ie import deals as IED


def test_clean_merges_and_orders_both_ways():
    t = IED.clean("germany", "uk", [{"kind": "cards", "from": "uk", "to": "germany", "n": 1},
                                    {"kind": "cards", "from": "germany", "to": "uk", "n": 2},
                                    {"kind": "cards", "from": "germany", "to": "uk", "n": 0}])
    assert t == [{"kind": "cards", "from": "germany", "to": "uk", "n": 2},
                 {"kind": "cards", "from": "uk", "to": "germany", "n": 1}]
    assert IED.describe(t[1]) == "UK gives 1 card drawn at random to Germany"


@pytest.mark.parametrize("terms,msg", [
    ([], "at least one card"),
    ([{"kind": "cards", "from": "germany", "to": "uk", "n": 0}], "at least one card"),
    ([{"kind": "space", "id": "x"}], "only card draws"),
    ([{"kind": "cards", "from": "france", "to": "uk", "n": 1}], "two players"),
    ([{"kind": "cards", "from": "germany", "to": "uk", "n": -1}], "How many"),
])
def test_clean_refuses(terms, msg):
    with pytest.raises(IED.Refused, match=msg):
        IED.clean("germany", "uk", terms)


def test_check_counts_only_cards_that_can_be_drawn():
    t = IED.clean("germany", "uk", [{"kind": "cards", "from": "germany", "to": "uk", "n": 3}])
    IED.check(lambda f: 3, t)
    with pytest.raises(IED.Refused, match="Germany holds only 2 cards that can be drawn"):
        IED.check(lambda f: 2, t)


def test_store_is_per_turn():
    gv = IED.store({}, 2, 7, [{"kind": "cards", "from": "a", "to": "b", "n": 1}])
    assert IED.terms_of(gv, 2, 7) and not IED.terms_of(gv, 3, 7)


def test_due_lists_the_confirmed_draws_in_order_once():
    t1 = [{"kind": "cards", "from": "a", "to": "b", "n": 1}]
    t2 = [{"kind": "cards", "from": "b", "to": "c", "n": 2}]
    gv = IED.store(IED.store({}, 3, 9, t2), 3, 4, t1)
    assert IED.due(gv, 3, [9, 4, 7]) == [(4, t1), (9, t2)]          # 7: a note without draws
    assert IED.due(gv, 3, [9]) == [(9, t2)]                          # 4 was declined
    assert IED.due(IED.settled(gv, 3), 3, [4, 9]) == []
    assert IED.terms_of(IED.settled(gv, 3), 3, 4) == t1


def _close(call, base, seats=("p2", "p3", "p4", "p5")):
    """Germany's round is over: the others end theirs, and the phase closes."""
    for u in seats:
        call[u]("POST", f"{base}/end-round")


def _hand(db, game, faction, specs):
    """Replace faction's hand by cards [(natural id, deck, home?)]; returns {nid: instance id}."""
    from app.castle import models as cm
    seat = next(p for p in game.players if p.faction == faction)
    db.query(cm.CastleGameCardInstance).filter(cm.CastleGameCardInstance.game_id == game.id,
                                               cm.CastleGameCardInstance.held_by_player_id == seat.id).delete(synchronize_session=False)
    ids = {}
    for nid, deck, home in specs:
        card = db.query(cm.CastleCard).filter_by(game_type_code="ie", card_natural_id=nid).first()
        if card is None:
            card = cm.CastleCard(game_type_code="ie", card_natural_id=nid, name=nid, deck_type=deck,
                                 card_type="home" if home else "event", is_home_card=home,
                                 ops_value=2, available_from_turn=99)        # never dealt in the other tests' games
            db.add(card)
            db.flush()
        inst = cm.CastleGameCardInstance(game_id=game.id, card_id=card.id, deck_type=deck, state="in_hand",
                                         held_by_player_id=seat.id)
        db.add(inst)
        db.flush()
        ids[nid] = inst.id
    db.commit()
    return ids


def test_a_card_draw_announced_and_confirmed_through_the_api(new_game, player_api, db):
    from app.castle import models as cm
    g = new_game("ie")
    gid = g["id"]
    game = db.get(cm.CastleGame, gid)
    ger = _hand(db, game, "germany", [(f"IE-H{gid}", "main", True), (f"IE-G{gid}", "ng", False),
                                       (f"IE-A{gid}", "main", False), (f"IE-B{gid}", "main", False)])
    uk = _hand(db, game, "uk", [(f"IE-C{gid}", "main", False)])
    p1, p2 = player_api("p1"), player_api("p2")              # Germany, the UK
    base = f"/games/{gid}/diplomacy"
    bad = p1("POST", f"{base}/propose", ok=False, json={"from_faction": "germany", "to_faction": "uk",
                                                         "terms": [{"kind": "cards", "from": "germany", "to": "uk", "n": 3}]})
    assert bad.status_code == 400 and "Germany holds only 2 cards" in bad.text      # never the home card nor a goal
    ph = p1("POST", f"{base}/propose", json={"from_faction": "germany", "to_faction": "uk", "text": "for Belgium",
                                            "terms": [{"kind": "cards", "from": "germany", "to": "uk", "n": 2},
                                                      {"kind": "cards", "from": "uk", "to": "germany", "n": 1}]}).json()
    pid = ph["proposals"][-1]["id"]
    assert ph["proposals"][-1]["text"].startswith("Germany gives 2 cards drawn at random to UK; UK gives 1 card")
    assert ph["proposals"][-1]["text"].endswith("| for Belgium")
    p1("POST", f"{base}/end-round")
    p2("POST", f"{base}/proposals/{pid}/respond", json={"accept": True})
    db.expire_all()
    seats = {p.faction: p.id for p in db.get(cm.CastleGame, gid).players}
    held = lambda i: db.get(cm.CastleGameCardInstance, i).held_by_player_id
    # confirmed, but "it is done at the end of the diplomacy phase": nothing moves yet
    assert held(ger[f"IE-A{gid}"]) == held(ger[f"IE-B{gid}"]) == seats["germany"]
    assert not db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="ie_cards_drawn").count()
    _close({u: player_api(u) for u in ("p2", "p3", "p4", "p5")}, base)
    db.expire_all()
    assert db.get(cm.CastleDiplomacyPhase, ph["id"]).status == "completed"
    assert held(ger[f"IE-A{gid}"]) == held(ger[f"IE-B{gid}"]) == seats["uk"]
    assert held(ger[f"IE-H{gid}"]) == held(ger[f"IE-G{gid}"]) == seats["germany"]
    assert held(uk[f"IE-C{gid}"]) == seats["germany"]
    line = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="ie_cards_drawn").one()
    assert [d["drawn"] for d in line.action_data["draws"]] == [2, 1]


def test_a_draw_no_longer_possible_can_only_be_declined(new_game, player_api, db):
    from app.castle import models as cm
    g = new_game("ie")
    gid = g["id"]
    game = db.get(cm.CastleGame, gid)
    _hand(db, game, "germany", [(f"IE-D{gid}", "main", False)])
    p1, p2 = player_api("p1"), player_api("p2")
    base = f"/games/{gid}/diplomacy"
    ph = p1("POST", f"{base}/propose", json={"from_faction": "germany", "to_faction": "uk",
                                            "terms": [{"kind": "cards", "from": "germany", "to": "uk", "n": 1}]}).json()
    pid = ph["proposals"][-1]["id"]
    p1("POST", f"{base}/end-round")
    _hand(db, game, "germany", [])                                # the card went elsewhere meanwhile
    bad = p2("POST", f"{base}/proposals/{pid}/respond", ok=False, json={"accept": True})
    assert bad.status_code == 400 and "can only be declined" in bad.text
    p2("POST", f"{base}/proposals/{pid}/respond", json={"accept": False})


def test_a_plain_note_is_still_allowed(new_game, player_api):
    g = new_game("ie")
    ph = player_api("p1")("POST", f"/games/{g['id']}/diplomacy/propose",
                          json={"from_faction": "germany", "to_faction": "uk", "text": "no war in Belgium"}).json()
    assert ph["proposals"][-1]["text"] == "no war in Belgium"


def test_the_moderator_adds_a_card_draw(new_game, player_api, admin_api, db):
    """A draw agreed only in words (2 Jan 2027): confirmed at once, and made when the phase ends."""
    from app.castle import models as cm
    g = new_game("ie")
    gid = g["id"]
    game = db.get(cm.CastleGame, gid)
    card = _hand(db, game, "germany", [(f"IE-M{gid}", "main", False)])
    call = {u: player_api(u) for u in ("p1", "p2", "p3", "p4", "p5")}
    base = f"/games/{gid}/diplomacy"
    term = {"kind": "cards", "from": "germany", "to": "uk", "n": 1}
    body = {"from_faction": "germany", "to_faction": "uk"}
    assert admin_api("POST", f"{base}/mod-add", ok=False, json=dict(body, terms=[dict(term, n=2)])).status_code == 400
    ph = admin_api("POST", f"{base}/mod-add", json=dict(body, terms=[term])).json()
    assert ph["proposals"][-1]["status"] == "accepted" and "(11.1)" in ph["proposals"][-1]["text"]
    _close(call, base, ("p1", "p2", "p3", "p4", "p5"))
    db.expire_all()
    seats = {p.faction: p.id for p in db.get(cm.CastleGame, gid).players}
    assert db.get(cm.CastleGameCardInstance, card[f"IE-M{gid}"]).held_by_player_id == seats["uk"]
    late = admin_api("POST", f"{base}/mod-add", ok=False, json=dict(body, terms=[term]))
    assert late.status_code == 400 and "already made" in late.text


def test_at_the_end_of_the_phase_the_draws_follow_the_order_announced(new_game, player_api, db):
    """Germany gives the UK 2 cards, then the UK gives France 3: the UK's third card
    is one of Germany's. A hand that ran out gives what it holds, once."""
    from app.castle import models as cm
    g = new_game("ie")
    gid = g["id"]
    game = db.get(cm.CastleGame, gid)
    _hand(db, game, "germany", [(f"IE-E{gid}", "main", False), (f"IE-F{gid}", "main", False)])
    uk = _hand(db, game, "uk", [(f"IE-K{gid}", "main", False)])
    _hand(db, game, "france", [])
    call = {u: player_api(u) for u in ("p1", "p2", "p3", "p4", "p5")}
    base = f"/games/{gid}/diplomacy"
    a = call["p1"]("POST", f"{base}/propose", json={"from_faction": "germany", "to_faction": "uk",
                                                   "terms": [{"kind": "cards", "from": "germany", "to": "uk", "n": 2}]}).json()
    call["p1"]("POST", f"{base}/end-round")
    call["p2"]("POST", f"{base}/proposals/{a['proposals'][-1]['id']}/respond", json={"accept": True})
    bad = call["p2"]("POST", f"{base}/propose", ok=False, json={"from_faction": "uk", "to_faction": "france",
                                                               "terms": [{"kind": "cards", "from": "uk", "to": "france", "n": 2}]})
    assert bad.status_code == 400 and "UK holds only 1 card" in bad.text   # checked against the hand as it is now
    b = call["p2"]("POST", f"{base}/propose", json={"from_faction": "uk", "to_faction": "france",
                                                   "terms": [{"kind": "cards", "from": "uk", "to": "france", "n": 1}]}).json()
    call["p2"]("POST", f"{base}/end-round")
    call["p3"]("POST", f"{base}/proposals/{b['proposals'][-1]['id']}/respond", json={"accept": True})
    ger2 = _hand(db, game, "germany", [(f"IE-L{gid}", "main", False)])      # meanwhile Germany's hand fell to one card
    _close(call, base, ("p3", "p4", "p5"))
    db.expire_all()
    seats = {p.faction: p.id for p in db.get(cm.CastleGame, gid).players}
    held = lambda i: db.get(cm.CastleGameCardInstance, i).held_by_player_id
    lines = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="ie_cards_drawn").order_by(cm.CastleActionLog.sequence_number).all()
    assert [(l.action_data["from_faction"], [(d["n"], d["drawn"]) for d in l.action_data["draws"]]) for l in lines] == \
        [("germany", [(2, 1)]), ("uk", [(1, 1)])]
    # Germany gave its one card to the UK first; the UK then gave France one of its two
    assert held(ger2[f"IE-L{gid}"]) in (seats["uk"], seats["france"])
    assert sorted([held(ger2[f"IE-L{gid}"]), held(uk[f"IE-K{gid}"])]) == sorted([seats["uk"], seats["france"]])
    # closing again changes nothing
    from app.castle.games.ie import deals as D
    assert D.due(db.get(cm.CastleGame, gid).game_variables, db.get(cm.CastleGame, gid).current_turn or 1, [1, 2, 3]) == []

"""IE 11.1: card draws announced on the Diplomacy panel and carried out when confirmed."""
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
                                 card_type="home" if home else "event", is_home_card=home)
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

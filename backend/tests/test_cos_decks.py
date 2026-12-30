"""Castles of Sand: the card catalogue and the decks (castle/games/cos/decks.py)."""
import collections
import csv

from app.castle import models as cm
from app.castle.games.cos import decks as COSD
from app.castle.games.cos import setup as COS

WHO = {f: f"p{k + 1}" for k, f in enumerate(["jerusalem", "antioch", "artoquids", "fatimids", "byzantium", "seljuk"])}


def _rows():
    with open(COSD.CSV_PATH, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_the_catalogue_has_every_deck_of_the_print_sheets():
    n = collections.Counter(r["deck_type"] for r in _rows())
    assert n == {"main": 119, "response": 65, "levant": 85, "eastern": 35, "southern": 35,
                 "western": 51, "title": 50, "faction": 54}
    home = collections.Counter((r["home_card_faction"], r["name"].split(" (")[0]) for r in _rows() if r["type"] == "home")
    for p in COS.ORDER:   # each major: Head, Heir, Regent, Marshall, Chancellor, Treasurer
        assert {k[1] for k in home if k[0] == p} == {"Faction Head", "Faction Heir", "Faction Regent",
                                                      "Marshall", "Chancellor", "Treasurer"}
    assert all(int(r["ops_value"]) < 0 for r in _rows() if r["deck_type"] == "response")


def test_rarity_and_decades():
    class C:  # a card
        description = "Text\n\nRarity: 1120, Unique, Mandatory"
    assert COSD.rarity(C) == {"decade": 1120, "rarity": "Unique", "tags": ["Mandatory"]}
    later = {r["available_from_turn"] for r in _rows() if "Rarity: 1130," in r["description"]}
    assert later == {"21"}                          # 1130 is year 21


def _game(new_game, db):
    g = new_game("cos")
    return g, db.get(cm.CastleGame, g["id"])


def _held(db, game, faction, deck=None):
    p = next(p for p in game.players if p.faction == faction)
    return [i for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=game.id, held_by_player_id=p.id, state="in_hand")
            if deck is None or i.deck_type == deck]


def test_the_1110_set_up(new_game, db, player_api):
    g, game = _game(new_game, db)
    insts = db.query(cm.CastleGameCardInstance).filter_by(game_id=game.id).all()
    by = collections.defaultdict(list)
    for i in insts:
        by[i.state].append(i)
    # the 1095 cards are out of play, but the four kept and the sets' offers
    out = {i.card.name for i in by["removed"]}
    assert "Cannibalism" in out and not out & set(COSD.KEEP_1095)
    assert all(COSD.rarity(i.card)["decade"] == 1095 for i in by["removed"])
    # in play in front of Byzantium, Antioch, Jerusalem; Tripoli's unheld
    in_play = {(i.card.name, i.held_by_player.faction if i.held_by_player else None) for i in by["in_play"]}
    assert in_play == {("Treaty of Devol", "byzantium"), ("Holy Lance", "antioch"),
                       ("True Cross", "jerusalem"), ("Genoese Assistance Available", None)}
    # half the rare cards of each deck discarded
    rares = collections.Counter(i.deck_type for i in insts if COSD.rarity(i.card)["rarity"] == "Rare")
    disc = collections.Counter(i.deck_type for i in by["discarded"])
    assert disc["main"] >= rares["main"] // 2 - 2 and disc["response"] >= rares["response"] // 2 - 2
    assert all(COSD.rarity(i.card)["rarity"] == "Rare" for i in by["discarded"])
    # no 1095 card left anywhere but the four kept and the sets' offers; a name with a
    # 1110 copy (Exodus) is offered as the 1110 card, never dealt as a stray 1095 one
    stray = [i.card.name for i in insts if COSD.rarity(i.card)["decade"] == 1095 and i.state != "removed"
             and i.card.name not in COSD.KEEP_1095 and i.state != "in_hand"]
    assert not stray, stray
    assert not [i for i in insts if i.card.name == "Exodus" and COSD.rarity(i.card)["decade"] == 1095
                and i.state != "removed"]
    # no unique card of a later decade yet
    assert all((COSD.rarity(i.card)["decade"] or 0) <= 1110 for i in insts)
    # Daniel Hartsig, 18 Dec 2026: the deal waits for every set's opening choice; till
    # then each holds its faction cards and the set's two cards, nothing more. The faction
    # cards of its 1110 nobles are on them (30 Dec 2026)
    on = {"byzantium": 5, "antioch": 4, "fatimids": 5, "seljuk": 5, "artoquids": 3, "jerusalem": 4}
    cos = game.game_variables["cos"]
    assert cos["deal_pending"] is True
    for f in COS.ORDER:
        assert len(_held(db, game, f, "faction")) == 6 - on[f]
        assert {i.id for i in _held(db, game, f) if i.deck_type in COSD.EVENT_DECKS} == set(cos["offers"][f])
    log = db.query(cm.CastleActionLog).filter_by(game_id=game.id, action_type="cos_setup_1110").one()
    assert log.action_data["deal_pending"] and not log.action_data.get("top30")
    returned = []
    for k, f in enumerate(COS.ORDER):
        keep, other = cos["offers"][f]
        r = player_api(WHO[f])("POST", f"/games/{g['id']}/cos/keep-offer", params={"faction": f}, json={"keep": keep})
        assert r.json()["dealt"] is (k == len(COS.ORDER) - 1)
        returned.append(other)
        # secret: the journal names no card
        kept_log = db.query(cm.CastleActionLog).filter_by(game_id=game.id, action_type="cos_offer_kept").order_by(cm.CastleActionLog.id).all()[-1]
        assert kept_log.action_data == {"faction": f}
    db.expire_all()
    game = db.get(cm.CastleGame, g["id"])
    assert not game.game_variables["cos"]["deal_pending"]
    # every major: its six faction cards, at least 3 + 3 event cards
    for f in COS.ORDER:
        assert len(_held(db, game, f, "faction")) == 6 - on[f]
        assert len(_held(db, game, f, "main")) >= 3 and len(_held(db, game, f, "response")) >= 3
    # Daniel Hartsig, 4 Dec 2026: no unique card dealt to each player; the 1110 cards not
    # offered, and the six returned, are shuffled into the top 30 of the draw deck, and
    # the hands drawn from it
    deal = db.query(cm.CastleActionLog).filter_by(game_id=game.id, action_type="cos_deal_1110").one()
    # the 20 main 1110 uniques less the 11 the sets offer (guide v20261201): 9, and the
    # returned cards with them
    back = collections.Counter(db.get(cm.CastleGameCardInstance, i).deck_type for i in returned)
    want = {"main": 9 + back["main"], **({"response": back["response"]} if back["response"] else {})}
    assert deal.action_data["top30"] == want
    assert not log.action_data.get("uniques_dealt")
    deck = COSD._deck(db, game, "main")
    on_top = {i.id for i in deck[:30 + 15]}
    held_ids = {i.id for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=game.id, state="in_hand")}
    for i in returned:
        assert i in on_top or i in held_ids or db.get(cm.CastleGameCardInstance, i).deck_type != "main"
    # "Sack" is now "Fear of Reprisal": every set has its two cards
    assert log.action_data["missing"] == []


def test_keeping_one_of_the_two_cards(new_game, db, player_api):
    g, game = _game(new_game, db)
    offers = game.game_variables["cos"]["offers"]
    assert set(offers) == set(COS.ORDER)        # Jerusalem: Fear of Reprisal (once "Sack") and the Keys
    keep, other = offers["seljuk"]
    api = player_api("p6")                                                              # the Seljuk player
    r = api("POST", f"/games/{g['id']}/cos/keep-offer", params={"faction": "seljuk"}, json={"keep": keep})
    assert r.json()["returned"]
    db.expire_all()
    assert db.get(cm.CastleGameCardInstance, keep).state == "in_hand"
    # face down to its deck, set aside for the top 30 that the last choice builds
    db.expire_all()
    game = db.get(cm.CastleGame, g["id"])
    back = db.get(cm.CastleGameCardInstance, other)
    assert back.state == "in_deck" and back.held_by_player_id is None
    assert game.game_variables["cos"]["returned_offers"] == [other]
    assert r.json()["dealt"] is False
    assert "seljuk" not in db.get(cm.CastleGame, g["id"]).game_variables["cos"]["offers"]
    r = api("POST", f"/games/{g['id']}/cos/keep-offer", params={"faction": "seljuk"}, json={"keep": keep}, ok=False)
    assert r.status_code == 400


def test_an_empty_deck_is_made_from_its_discard_pile(new_game, db):
    g, game = _game(new_game, db)
    for i in COSD._deck(db, game, "response"):
        i.state = "discarded"
    db.flush()
    p = next(p for p in game.players if p.faction == "antioch")
    got = COSD.draw(db, game, p, "response")
    assert got is not None and got.state == "in_hand"


def test_the_new_year_draws_three_only_when_out_of_a_category_and_deals_a_decade(new_game, db):
    # Daniel Hartsig, 4 Dec 2026: "players only draw 3 if out of cards for that category"
    g, game = _game(new_game, db)
    for i in _held(db, game, "jerusalem", "main"):
        i.state, i.held_by_player_id = "discarded", None
    one = _held(db, game, "antioch", "main")[0]         # Antioch still holds 2 Main Events
    one.state, one.held_by_player_id = "discarded", None
    db.flush()
    from app.castle import deck_engine as de
    de._add_new_turn_cards(db, game, 11, None, "t", game.game_variables)    # 1120 opens a decade
    rep = COSD.new_year(db, game, 11)
    assert rep["drawn"]["jerusalem"]["main"] == 3
    assert "main" not in rep["drawn"].get("antioch", {})
    assert set(rep["uniques_dealt"]) == set(COS.ORDER)
    assert all(COSD.rarity(i.card)["decade"] == 1120 for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=game.id, turn_entered=11)
               if COSD.rarity(i.card)["rarity"] == "Unique" and i.state == "in_hand")


def test_the_moderator_advances_to_1111(new_game, admin_api, db):
    """The year's turn advance runs the New Year: hands back to 3 + 3, no
    yearly recycling of the discard piles."""
    g, game = _game(new_game, db)
    for f, ids in dict(game.game_variables["cos"]["offers"]).items():   # the opening choices, then the deal
        COSD.keep_offer(db, game, f, ids[0])
    db.commit()
    discarded = {i.id for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=game.id, state="discarded")}
    for p in game.players:
        if p.faction != "moderator":
            p.passed_current_turn = True
    db.commit()
    r = admin_api("POST", f"/games/{g['id']}/advance-turn", params={"faction": "moderator"}, ok=False)
    assert r.status_code == 400 and "not over" in r.text                # not in the middle of the year
    gv = dict(game.game_variables)
    gv["cos"] = {**gv["cos"], "stage": "year_end"}
    game.game_variables = gv
    db.commit()
    r = admin_api("POST", f"/games/{g['id']}/advance-turn", params={"faction": "moderator"})
    assert r.status_code == 200, r.text
    db.expire_all()
    game = db.get(cm.CastleGame, g["id"])
    assert game.current_turn == 2 and game.game_variables["cos"]["turn_in_year"] == 1
    still = {i.id for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=game.id, state="discarded")}
    assert discarded <= still
    for f in COS.ORDER:
        assert len(_held(db, game, f, "main")) >= 3 and len(_held(db, game, f, "response")) >= 3
    assert db.query(cm.CastleActionLog).filter_by(game_id=game.id, action_type="cos_new_year").count() == 1


def test_the_1110_sets_of_the_v20261201_guide(new_game, db):
    """Scenarios guide v20261201, 10. Event Decks: the new pairs, the Holy Lance with
    Antioch's Marshal and the True Cross with Jerusalem's Faction Head."""
    g, game = _game(new_game, db)
    offers = game.game_variables["cos"]["offers"]
    names = {f: sorted(db.get(cm.CastleGameCardInstance, i).card.name for i in ids) for f, ids in offers.items()}
    assert names == {f: sorted(pair) for f, pair in COSD.OFFERS.items()}
    # Set A's Genoese Assistance is the 1110 copy; Tripoli keeps the 1095 one in play
    gen = [db.get(cm.CastleGameCardInstance, i) for i in offers["byzantium"]]
    gen = next(i for i in gen if i.card.name == "Genoese Assistance Available")
    assert gen.card.card_natural_id == "COS-078"
    trip = db.query(cm.CastleGameCardInstance).filter_by(game_id=game.id, state="in_play").all()
    assert {i.card.card_natural_id for i in trip if i.card.name == "Genoese Assistance Available"} == {"COS-069"}
    held = {db.get(cm.CastleGameCardInstance, int(k)).card.name: v for k, v in game.game_variables["cos"]["assigned"].items()}
    assert held == {"Holy Lance": "Marshall", "True Cross": "Head"}
    log = db.query(cm.CastleActionLog).filter_by(game_id=game.id, action_type="cos_setup_1110").one()
    assert log.action_data["in_play"]["antioch"] == "Holy Lance, assigned to the Marshall"


def test_a_loaded_catalogue_gets_the_fear_of_reprisal_text_once(new_game, db):
    g, game = _game(new_game, db)
    card = db.query(cm.CastleCard).filter_by(game_type_code="cos", card_natural_id="COS-031").one()
    assert "at any point they may discard" in card.description                  # from the CSV
    old, new = COSD.TEXT_FIXES["COS-031"]
    card.description = card.description.replace(new, old)                        # a catalogue loaded before
    db.flush()
    assert COSD.load_catalog(db) == 0 and "at any point they may discard" in card.description
    card.description = "edited by an admin"
    assert COSD.fix_texts(db) == 0 and card.description == "edited by an admin"

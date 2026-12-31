"""Castles of Sand: the year — secret bids, order picks, face-down Main Events,
the player phases and interims (castle/games/cos/year.py)."""
import pytest

from app.castle import models as cm
from tests.seeding import cos_answers as answers
from app.castle.games.cos import year as YEAR
from app.castle.games.cos import setup as COS

ORDER = ["jerusalem", "antioch", "artoquids", "fatimids", "byzantium", "seljuk"]
WHO = dict(zip(ORDER, ["p1", "p2", "p3", "p4", "p5", "p6"]))


def _main_cards(db, gid, faction):
    game = db.get(cm.CastleGame, gid)
    pl = next(p for p in game.players if p.faction == faction)
    return db.query(cm.CastleGameCardInstance).filter_by(
        game_id=gid, state="in_hand", deck_type="main", held_by_player_id=pl.id).all()


def test_a_whole_year(new_game, db, player_api):
    g = new_game("cos")
    gid = g["id"]
    api = {f: player_api(WHO[f]) for f in ORDER}
    y = lambda f, **b: api[f]("POST", f"/games/{gid}/cos/year", params={"faction": f}, json=b)
    no = lambda f, **b: api[f]("POST", f"/games/{gid}/cos/year", params={"faction": f}, json=b, ok=False)
    cos = api["jerusalem"]("GET", f"/games/{gid}").json()["game_variables"]["cos"]
    assert cos["stage"] == "bid" and cos["order"] == ORDER
    assert cos["cp"] == {"jerusalem": 12, "antioch": 11, "artoquids": 10, "fatimids": 2, "byzantium": 5, "seljuk": 12}

    # the sets' opening choice comes before the bids
    for f, ids in (cos.get("offers") or {}).items():
        api[f]("POST", f"/games/{gid}/cos/keep-offer", params={"faction": f}, json={"keep": ids[0]})

    # CP by hand (a card's cost, a gain): Jerusalem 12 + 10, Byzantium 5 + 6
    y("jerusalem", action="cp", n=10, why="test")
    y("byzantium", action="cp", n=6)
    assert no("seljuk", action="cp", n=-14).status_code == 400

    # the bids are secret until all are in
    assert no("jerusalem", action="bid", n=23).status_code == 400
    r = y("jerusalem", action="bid", n=7).json()
    assert r["mine"]["bid"] == 7 and r["cos"]["bids_in"] == ["jerusalem"]
    gv = api["antioch"]("GET", f"/games/{gid}").json()["game_variables"]
    assert "cos_secret" not in gv and gv["cos"]["bids"] is None
    assert api["antioch"]("GET", f"/games/{gid}/cos/year/mine", params={"faction": "antioch"}).json()["bid"] is None
    assert api["jerusalem"]("GET", f"/games/{gid}/cos/year/mine", params={"faction": "jerusalem"}).json()["bid"] == 7
    assert player_api("p7")("POST", f"/games/{gid}/cos/year", json={"action": "bid", "n": 0}, ok=False).status_code == 403
    y("byzantium", action="bid", n=6)
    y("byzantium", action="bid", n=5)                      # changed before the reveal
    for f in ("antioch", "artoquids", "fatimids"):
        y(f, action="bid", n=0)
    r = y("seljuk", action="bid", n=0).json()
    c = r["cos"]
    assert c["stage"] == "order" and c["bids"]["jerusalem"] == 7 and c["bids"]["byzantium"] == 5
    assert c["cp"]["jerusalem"] == 15 and c["cp"]["byzantium"] == 6
    assert c["picks"]["queue"] == ["jerusalem", "byzantium", "antioch", "artoquids", "fatimids", "seljuk"]
    db.expire_all()
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="cos_bid").count() == 7
    assert all("n" not in l.action_data for l in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="cos_bid").order_by(cm.CastleActionLog.id))

    # the order picks, from the highest bidder
    assert no("antioch", action="pick").status_code == 400
    y("jerusalem", action="pick")
    assert "already chosen" in no("byzantium", action="pick", swap_with="jerusalem").json()["detail"]
    y("byzantium", action="pick", swap_with="antioch")
    assert no("antioch", action="pick").status_code == 400          # the swap put it below two with the same bid
    y("artoquids", action="pick")
    y("fatimids", action="pick")
    r = y("antioch", action="pick").json()                          # the last one, the Seljuks, stays by itself
    assert "Seljuks of Rum, the last to choose, stays #6" in r["lines"]
    c = r["cos"]
    order = ["jerusalem", "byzantium", "artoquids", "fatimids", "antioch", "seljuk"]
    assert c["stage"] == "main" and c["order"] == order

    # a Main Event face down each; its CP go to the pool
    chosen = {}
    for f in order:
        cards = _main_cards(db, gid, f)
        assert cards, f
        chosen[f] = cards[0]
        r = y(f, action="main", card=cards[0].id).json()
        assert r["mine"]["main"]["name"] == cards[0].card.name
    c = r["cos"]
    assert c["stage"] == "player" and c["dominant"] == c["active"] == "jerusalem" and c["turn_in_year"] == 1
    assert c["cp"]["jerusalem"] == 15 + chosen["jerusalem"].card.ops_value // 2           # Feudal Economy: half
    assert "cos_secret" not in api["byzantium"]("GET", f"/games/{gid}").json()["game_variables"]
    bad = _main_cards(db, gid, "jerusalem")
    assert no("jerusalem", action="main", card=bad[-1].id).status_code == 400          # not at this stage

    # turn 1: Jerusalem reveals, then act or pass round the table
    assert "reveals" in no("jerusalem", action="pass").json()["detail"]
    assert no("byzantium", action="reveal").status_code == 400
    r = y("jerusalem", action="reveal").json()
    assert r["card"]["name"] == chosen["jerusalem"].card.name
    db.expire_all()
    assert db.get(cm.CastleGameCardInstance, chosen["jerusalem"].id).state in ("discarded", "removed", "in_play")
    log = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="cos_main_revealed").one()
    assert log.action_data["card"]["name"] == chosen["jerusalem"].card.name
    answers(lambda f, **b: y(f, **b).json(), r["cos"])                               # whoever has 20 CP lets it be
    cp0 = r["cos"]["cp"]["jerusalem"]
    r = y("jerusalem", action="act", council="political", on="tripoli").json()       # 2 CP, and the token stays till Next
    assert r["cos"]["active"] == "jerusalem" and r["cos"]["council"]["jerusalem"]["political"] == "spent"
    assert r["cos"]["cp"]["jerusalem"] == cp0 - 2 and r["cos"]["council_on"] == {"jerusalem": {"political": "tripoli"}}
    assert "press Next" in no("jerusalem", action="act", council="civic").json()["detail"]
    assert "press Next" in no("jerusalem", action="pass").json()["detail"]
    cp0 -= 2
    assert y("jerusalem", action="next").json()["cos"]["active"] == "byzantium"
    assert no("jerusalem", action="pass").status_code == 400                          # not the active player
    for f in ("byzantium", "artoquids", "fatimids", "antioch", "seljuk"):
        y(f, action="pass")
    assert "spent" in no("jerusalem", action="act", council="political").json()["detail"]
    assert "council token" in no("jerusalem", action="act", council="civic", on="tripoli").json()["detail"]
    r = y("jerusalem", action="act", council="civic").json()                         # 4 CP: the second token
    assert r["cos"]["cp"]["jerusalem"] == cp0 - 4
    cp0 -= 2
    y("jerusalem", action="next")
    for f in ("byzantium", "artoquids", "fatimids", "antioch", "seljuk"):
        before = y(f, action="pass").json()["cos"]["cp"]
    c = y("jerusalem", action="pass").json()["cos"]
    assert c["stage"] == "interim" and c["cp"]["jerusalem"] == cp0 - 2 + 5 + 5          # the pass and the upkeep
    assert c["cp"]["seljuk"] == before["seljuk"] + 5 and c["interim_steps"][-1].startswith("Advance Player Turn")
    # in the interim a council token is refreshed for 5 CP; the steps are ticked off for all to see
    r = y("jerusalem", action="refresh", council="political").json()
    assert r["cos"]["council_on"] == {"jerusalem": {}} and "comes back from Tripoli" in r["lines"][0]
    assert r["cos"]["cp"]["jerusalem"] == cp0 - 2 + 5 + 5 - 5
    r = api["antioch"]("POST", f"/games/{gid}/cos/year", json={"action": "step", "n": 2}).json()
    assert r["cos"]["interim_done"] == [2] and r["lines"][0] == "Done: Construction"
    assert no("antioch", action="offboard").status_code == 400                       # only at the Year End
    assert player_api("p7")("POST", f"/games/{gid}/cos/year", json={"action": "end_interim"}, ok=False).status_code == 403
    c = y("seljuk", action="end_interim").json()["cos"]
    assert (c["stage"], c["turn_in_year"], c["dominant"], c["revealed"]) == ("player", 2, "byzantium", False)

    # a whole-variables save cannot touch the year
    api["jerusalem"]("PATCH", f"/games/{gid}/variables",
                     json={"game_variables": {"cos": {"stage": "bid"}, "cos_secret": {"bids": {}}}})
    db.expire_all()
    gv = db.get(cm.CastleGame, gid).game_variables
    assert gv["cos"]["stage"] == "player" and gv["cos_secret"]["main"]["byzantium"]["id"] == chosen["byzantium"].id


def test_the_year_ends_after_the_sixth_interim():
    gv = {"cos": {"order": list(ORDER), "cp": {f: 0 for f in ORDER}}}
    YEAR.start_year(gv)
    seated = ORDER[:2]                                     # four powers have no player
    YEAR.bid(gv, "jerusalem", 0, seated)
    lines, bids = YEAR.bid(gv, "antioch", 0, seated)
    assert bids == {f: 0 for f in ORDER} and gv["cos"]["stage"] == "order"
    YEAR.pick(gv, "jerusalem", None, seated)
    YEAR.pick(gv, "antioch", None, seated)
    assert gv["cos"]["stage"] == "main"                    # the others stayed where they were
    YEAR.choose_main(gv, "jerusalem", 1, 3, seated)
    YEAR.choose_main(gv, "jerusalem", 2, 5, seated)        # changed: the CP follow the card
    assert gv["cos"]["cp"]["jerusalem"] == 5
    YEAR.choose_main(gv, "antioch", 3, 4, seated)
    for t in range(1, 7):
        cos = gv["cos"]
        assert cos["stage"] == "player" and cos["turn_in_year"] == t and cos["dominant"] == ORDER[t - 1]
        YEAR.reveal(gv, cos["dominant"])
        YEAR.pass_(gv, cos["dominant"])
        YEAR.end_interim(gv)
    assert gv["cos"]["stage"] == "year_end"
    assert gv["cos"]["cp"]["artoquids"] == 5 + 6 * 5        # its dominant pass, and six upkeeps
    YEAR.start_year(gv)
    assert gv["cos"]["stage"] == "bid" and gv["cos_secret"] == {"bids": {}, "main": {}}


def _to_main(gv, seated, picks=None):
    for f in seated:
        YEAR.bid(gv, f, 0, seated)
    for f in seated:
        if gv["cos"]["stage"] == "order":
            YEAR.pick(gv, YEAR.picker(gv["cos"]), None, seated)


def test_proxies_pass_and_the_ruling_token():
    gv = {"cos": {"order": list(ORDER), "cp": {f: 0 for f in ORDER}}}
    YEAR.start_year(gv)
    seated = ["jerusalem", "fatimids"]                    # the other four are proxies
    _to_main(gv, seated)
    assert gv["cos"]["stage"] == "main" and gv["cos"]["ruling"] == "jerusalem"
    YEAR.choose_main(gv, "jerusalem", 1, 2, seated)
    lines = YEAR.choose_main(gv, "fatimids", 2, 4, seated)
    assert "Jerusalem is the dominant player" in lines[-1]
    gv["cos"]["cp"]["jerusalem"] = 2                       # the council it calls
    # the Ruling Player token: only its holder passes it, to the next player
    try:
        YEAR.pass_ruling(gv, "fatimids", seated)
        assert False
    except ValueError as e:
        assert "holds the Ruling Player token" in str(e)
    YEAR.pass_ruling(gv, "jerusalem", seated)
    assert gv["cos"]["ruling"] == "fatimids"
    YEAR.pass_ruling(gv, "fatimids", seated)
    assert gv["cos"]["ruling"] == "jerusalem"
    # turn 1: Jerusalem acts, the proxies pass, Fatimids pass, back to Jerusalem
    YEAR.reveal(gv, "jerusalem")
    assert YEAR.proxies(gv, seated) == []                 # Jerusalem is active
    YEAR.act(gv, "jerusalem", "political")
    assert YEAR.proxies(gv, seated) == []                 # the council is carried out before Next
    YEAR.next_(gv, "jerusalem")
    lines = YEAR.proxies(gv, seated)
    assert gv["cos"]["active"] == "fatimids" and len(lines) == 2
    YEAR.pass_(gv, "fatimids", seated)
    YEAR.proxies(gv, seated)
    assert gv["cos"]["active"] == "jerusalem"
    YEAR.pass_(gv, "jerusalem", seated)
    lines = YEAR.end_interim(gv, seated)
    assert "a proxy" in lines[0] and gv["cos"]["dominant"] == "antioch"
    # turn 2: a proxy is dominant; it passes on its first turn of the token
    try:
        YEAR.reveal_proxy(gv, ["antioch"])                  # a seated power reveals its own card
        assert False
    except ValueError as e:
        assert "has a player" in str(e)
    assert YEAR.reveal_proxy(gv, seated) == "antioch"
    YEAR.proxies(gv, seated)
    c = gv["cos"]
    assert c["active"] == "fatimids" and c["dom_passed"] and c["passed"] == ["artoquids"]
    YEAR.pass_(gv, "fatimids", seated)
    YEAR.proxies(gv, seated)
    YEAR.pass_(gv, "jerusalem", seated)                           # not dominant: the token goes on
    lines = YEAR.proxies(gv, seated)                      # back to Antioch: its second pass
    assert gv["cos"]["stage"] == "interim" and "passes again" in lines[-3]
    assert gv["cos"]["cp"]["antioch"] == 0


def test_the_initiative_options():
    gv = {"cos": {"order": list(ORDER), "cp": {f: 10 for f in ORDER}}}
    YEAR.start_year(gv)
    YEAR.set_option(gv, "initiative", "option1")
    YEAR.set_option(gv, "ruling_bid", True)
    YEAR.bid(gv, "byzantium", 3, ORDER, ruling=2)
    try:
        YEAR.set_option(gv, "pass_time", True)
        assert False
    except ValueError as e:
        assert "before any bid" in str(e)
    try:
        YEAR.bid(gv, "seljuk", 6, ORDER, ruling=5)
        assert False
    except ValueError as e:
        assert "10 CP" in str(e)
    YEAR.bid(gv, "seljuk", 1, ORDER, ruling=4)
    YEAR.bid(gv, "jerusalem", 1, ORDER, ruling=4)          # tie: higher in the turn order wins
    for f in ("antioch", "artoquids"):
        YEAR.bid(gv, f, 0, ORDER)
    lines, _ = YEAR.bid(gv, "fatimids", 0, ORDER)
    c = gv["cos"]
    assert c["ruling_won"] == "jerusalem" and "Jerusalem wins the token" in lines[-1]
    assert c["cp"]["byzantium"] == 5 and c["cp"]["seljuk"] == 5
    # from the lowest bidder up; a tie favours the higher in the turn order (Guidebook 1.3), so it picks first
    assert c["picks"]["queue"] == ["antioch", "artoquids", "fatimids", "jerusalem", "seljuk", "byzantium"]
    YEAR.pick(gv, "antioch", None, ORDER, to=1)           # the others shift down
    assert c["order"][:4] == ["antioch", "jerusalem", "artoquids", "fatimids"]
    try:
        YEAR.pick(gv, "artoquids", "jerusalem", ORDER)
        assert False
    except ValueError as e:
        assert "option 1" in str(e)
    for f in ("artoquids", "fatimids", "jerusalem", "seljuk"):
        YEAR.pick(gv, f, None, ORDER)
    lines = YEAR.pick(gv, "byzantium", None, ORDER, to=6)
    assert c["order"][-1] == "byzantium" and c["stage"] == "main" and c["ruling"] == "jerusalem"
    # option 2: swap with any power, even one that has chosen
    YEAR.start_year(gv)
    YEAR.set_option(gv, "initiative", "option2")
    YEAR.set_option(gv, "ruling_bid", False)
    for f in ORDER:
        YEAR.bid(gv, f, 0, ORDER)
    first = YEAR.picker(gv["cos"])
    YEAR.pick(gv, first, None, ORDER)
    second = YEAR.picker(gv["cos"])
    YEAR.pick(gv, second, first, ORDER)
    assert gv["cos"]["picks"]["done"] == [first, second] and gv["cos"]["stage"] == "order"


def test_time_passes_when_all_bid_nothing():
    gv = {"cos": {"order": list(ORDER), "cp": {f: 0 for f in ORDER}, "first_new_year": True}}
    YEAR.start_year(gv)
    YEAR.set_option(gv, "pass_time", True)
    # a pip die: 1-3 blank, 4-5 a 1, 6 a 2 that explodes
    six = iter([4, 4, 4, 1, 1, 6, 6, 1])                   # 1 + 1 + 1 + 0 + 0 + (2 + 2 + 0) = 7
    dice = lambda c, s: [next(six) for _ in range(c)]
    # the first New Year too (Daniel Hartsig, 4 Dec 2026: the boards give CP, no exception)
    for f in ORDER[:-1]:
        YEAR.bid(gv, f, 0, ORDER, dice=dice)
    lines, _ = YEAR.bid(gv, "seljuk", 0, ORDER, dice=dice)
    pt = gv["cos"]["pass_time"]
    assert gv["cos"]["stage"] == "pass_time" and pt["players"] == 6 and pt["total"] == 7
    assert pt["kind"] == "long" and pt["years"] == 5 and len(pt["steps"]) == 14
    assert "time passes" in lines[-1]
    # "if time is passed then all tokens are refreshed for free" (Daniel Hartsig)
    gv["cos"]["council"] = {"jerusalem": {"campaign": "spent", "civic": "spent", "political": "ready", "religious": "ready"}}
    gv["cos"]["council_on"] = {"jerusalem": {"civic": "tripoli"}}
    lines = YEAR.end_pass_time(gv)
    assert gv["cos"]["stage"] == "year_end" and "every council token" in lines[0] and "council_on" not in gv["cos"]
    assert all(gv["cos"]["council"][f] == {c: "ready" for c in COS.COUNCIL} for f in ORDER)


def test_a_proxy_turn_flips_the_top_card(new_game, db, player_api):
    g = new_game("cos")
    gid = g["id"]
    game = db.get(cm.CastleGame, gid)
    for p in game.players:
        if p.faction not in ("jerusalem", "fatimids"):
            p.status = "pending"
    gv = dict(game.game_variables)
    gv["cos"] = {**gv["cos"], "stage": "player", "order": list(ORDER), "turn_in_year": 2, "dominant": "antioch",
                 "active": "antioch", "revealed": False, "passed": [], "dom_passed": False}
    game.game_variables = gv
    db.commit()
    top = db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, deck_type="main", state="in_deck") \
        .order_by(cm.CastleGameCardInstance.draw_order).first()
    api = player_api("p1")
    r = api("POST", f"/games/{gid}/cos/year", params={"faction": "jerusalem"}, json={"action": "reveal"}).json()
    assert r["card"]["id"] == top.id and r["cos"]["active"] == "fatimids" and r["cos"]["dom_passed"]
    assert any("proxy" in l for l in r["lines"])
    db.expire_all()
    assert db.get(cm.CastleGameCardInstance, top.id).state in ("discarded", "removed", "in_play")
    log = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="cos_main_revealed").one()
    assert log.action_data["proxy"] and log.action_data["faction"] == "antioch"
    # the optional rules: set at the New Year only
    assert api("POST", f"/games/{gid}/cos/year", ok=False,
               json={"action": "option", "key": "pass_time", "value": True}).status_code == 400


def test_off_board_support():
    gv = {"cos": {"order": list(ORDER), "cp": {f: 0 for f in ORDER}, "stage": "interim", "turn_in_year": 6,
                  "treasury": {"jerusalem": 60, "antioch": 60, "artoquids": 60, "fatimids": 100, "byzantium": 10,
                               "seljuk": 80}}}
    # (2d6 - 8) x 10 for Byzantium and the Fatimids, (1d6 - 3) x 10 for the others (Guidebook v20270101)
    rolls = iter([[6], [3], [1], [6, 4], [3, 1], [4]])      # in the order of the powers
    def dice(n, sides):
        r = next(rolls)
        assert (len(r), sides) == (n, 6)
        return r
    lines, res = YEAR.offboard(gv, dice)
    assert res["jerusalem"]["amount"] == 30 and res["antioch"]["amount"] == 0
    assert res["artoquids"]["amount"] == -20 and res["fatimids"]["amount"] == 20
    # owing more than it holds: the treasury stops at 0 and the power suffers civil war
    assert res["byzantium"] == {"die": 4, "dice": [3, 1], "amount": -40, "before": 10, "after": 0, "owed": 30, "civil_war": True}
    assert gv["cos"]["treasury"]["seljuk"] == 90 and "30 short" in lines[0]
    assert len(lines) == 2 and "Byzantium cannot pay 30" in lines[1] and "CIVIL WAR" in lines[1]
    try:
        YEAR.offboard(gv, lambda c, s: [5])
        assert False
    except ValueError as e:
        assert "this year" in str(e)


def _err(fn, *a, **k):
    try:
        fn(*a, **k)
    except ValueError as e:
        return str(e)
    raise AssertionError("not refused")


def _turn(cp, **more):
    gv = {"cos": {"order": list(ORDER), "cp": dict(cp)}}
    YEAR.start_year(gv)
    gv["cos"].update(stage="player", turn_in_year=1, dominant="jerusalem", active="jerusalem", revealed=True, ruling="antioch", **more)
    return gv


def test_the_question_of_neutralizing_the_main_event():
    """Any player pays 20 CP for a card that is not mandatory; the turn waits for those who can
    (Daniel Hartsig, 31 Dec 2026)."""
    cp = {f: 4 for f in ORDER}
    gv = _turn({**cp, "jerusalem": 30, "antioch": 25, "seljuk": 20})
    c = gv["cos"]
    lines = YEAR.main_revealed(gv, {"id": 7, "name": "Off-board War", "mandatory": False}, ORDER)
    assert "Antioch, Seljuks of Rum" in lines[0] and YEAR.waiting(c) == ["antioch", "seljuk"]
    for f in (YEAR.next_, YEAR.pass_):
        assert "Antioch, Seljuks of Rum must say" in _err(f, gv, "jerusalem")
    assert "is not asked" in _err(YEAR.let_it_be, gv, "byzantium", 7)
    YEAR.let_it_be(gv, "antioch", 7)
    c["cp"]["seljuk"] = 19                                # who can no longer pay is not waited for
    assert YEAR.waiting(c) == []
    c["cp"]["seljuk"] = 20
    assert "Only Jerusalem" in _err(YEAR.neutralize, gv, "seljuk", "gift", 7, ORDER)
    lines, iid = YEAR.neutralize(gv, "seljuk", "cp", 7, ORDER)
    assert iid == 7 and c["cp"]["seljuk"] == 0 and "Seljuks of Rum neutralizes Off-board War" in lines[0]
    assert c["neutralized"] == "cp" and YEAR.waiting(c) == []
    assert "has been neutralized" in _err(YEAR.neutralize, gv, "jerusalem", "cp", 7, ORDER)
    YEAR.next_(gv, "jerusalem")
    # the moderator does not wait for ever
    gv = _turn({**cp, "antioch": 25})
    YEAR.main_revealed(gv, {"id": 7, "name": "X"}, ORDER)
    YEAR.close_question(gv)
    assert "No one" in _err(YEAR.close_question, gv)
    assert YEAR.next_(gv, "jerusalem")


def test_an_event_that_cannot_be_resolved_falls_to_the_dominant_player():
    gv = _turn({f: 25 for f in ORDER})
    c = gv["cos"]
    assert YEAR.main_revealed(gv, {"id": 7, "name": "Piracy", "mandatory": True}, ORDER) == [] and not YEAR.waiting(c)
    assert "Piracy is mandatory" in _err(YEAR.neutralize, gv, "antioch", "cp", None, ORDER)
    assert "cp or gift" in _err(YEAR.neutralize, gv, "jerusalem", "council", None, ORDER)      # no longer two councils
    YEAR.neutralize(gv, "jerusalem", "gift", None, ["jerusalem", "antioch", "seljuk"])
    assert c["cp"] == {"jerusalem": 25, "antioch": 30, "artoquids": 25, "fatimids": 25, "byzantium": 25, "seljuk": 30}
    gv = _turn({f: 25 for f in ORDER})
    YEAR.main_revealed(gv, {"id": 7, "name": "Piracy", "mandatory": True}, ORDER)
    YEAR.neutralize(gv, "jerusalem", "cp", 7, ORDER)
    assert gv["cos"]["cp"]["jerusalem"] == 5
    # a proxy's event falls to the ruling player
    gv = _turn({f: 4 for f in ORDER})
    YEAR.main_revealed(gv, {"id": 7, "name": "Piracy", "mandatory": True}, ORDER[1:])
    YEAR.neutralize(gv, "antioch", "gift", 7, ORDER[1:])
    assert gv["cos"]["cp"]["jerusalem"] == 4 and gv["cos"]["cp"]["antioch"] == 9
    # before the reveal, and a turn begun before this rule: the dominant player alone, as then
    gv = _turn({f: 25 for f in ORDER})
    assert "revealed this turn's event" in _err(YEAR.neutralize, gv, "antioch", "cp", None, ORDER)
    gv["cos"]["revealed"] = False
    assert "Reveal" in _err(YEAR.neutralize, gv, "jerusalem", "gift", None, ORDER)
    gv["cos"]["revealed"] = True
    assert YEAR.neutralize(gv, "jerusalem", "cp", None, ORDER)[1] is None


def test_a_response_card_may_be_neutralized_and_nothing_waits():
    gv = _turn({f: 4 for f in ORDER})
    gv["cos"]["cp"]["byzantium"] = 21
    YEAR.response_played(gv, {"id": 9, "name": "Ruse", "mandatory": False}, "antioch", ORDER)
    assert gv["cos"]["responses"][0]["ask"] == ["byzantium"]
    assert YEAR.next_(gv, "jerusalem")
    lines, iid = YEAR.neutralize(gv, "byzantium", "cp", 9, ORDER)
    assert iid == 9 and gv["cos"]["cp"]["byzantium"] == 1 and not gv["cos"].get("neutralized")
    assert "already" in _err(YEAR.neutralize, gv, "antioch", "cp", 9, ORDER)
    assert "not played this turn" in _err(YEAR.neutralize, gv, "antioch", "cp", 10, ORDER)


def test_a_swap_that_moves_a_tie_changes_who_chooses_next():
    """Daniel Hartsig's case, 31 Dec 2026: the Artoquids swap, Byzantium goes up above the
    Fatimids with the same bid, so Byzantium is the next to choose."""
    gv = {"cos": {"order": list(ORDER), "cp": {f: 9 for f in ORDER}}}
    YEAR.start_year(gv)
    for f, n in {"jerusalem": 0, "antioch": 0, "artoquids": 5, "fatimids": 0, "byzantium": 0, "seljuk": 0}.items():
        YEAR.bid(gv, f, n, ORDER)
    c = gv["cos"]
    assert c["picks"]["queue"] == ["artoquids", "jerusalem", "antioch", "fatimids", "byzantium", "seljuk"]
    YEAR.pick(gv, "artoquids", "byzantium", ORDER)
    YEAR.pick(gv, "jerusalem", None, ORDER)
    YEAR.pick(gv, "antioch", None, ORDER)
    assert c["order"] == ["jerusalem", "antioch", "byzantium", "fatimids", "artoquids", "seljuk"]
    assert YEAR.picker(c) == "byzantium"
    YEAR.pick(gv, "byzantium", None, ORDER)
    lines = YEAR.pick(gv, "fatimids", "seljuk", ORDER)
    assert c["stage"] == "main" and any("Seljuks of Rum, the last to choose, stays #4" in l for l in lines)
    # with the optional rules the last one still has something to choose
    for rule in ("option1", "option2"):
        gv = {"cos": {"order": list(ORDER), "cp": {f: 9 for f in ORDER}}}
        YEAR.start_year(gv)
        YEAR.set_option(gv, "initiative", rule)
        for i, f in enumerate(ORDER):
            YEAR.bid(gv, f, i, ORDER)
        for f in ORDER[:-1]:
            YEAR.pick(gv, f, None, ORDER)
        assert gv["cos"]["stage"] == "order" and YEAR.picker(gv["cos"]) == "seljuk"


def test_councils_cost_2_cp_a_token_and_go_on_free_minor_powers():
    gv = _turn({f: 30 for f in ORDER})
    free = YEAR.council_places(gv, "byzantium")
    assert "hethumids" in free and "hethumids" not in YEAR.council_places(gv, "seljuk")          # Byzantium's vassal
    paid = []
    for council, on in zip(COS.COUNCIL, YEAR.council_places(gv, "jerusalem") + [None] * 4):
        paid.append(YEAR.act(gv, "jerusalem", council, on)[1])
        gv["cos"].update(active="jerusalem", acted=False)
    assert paid == [2, 4, 6, 8]
    taken = set(gv["cos"]["council_on"]["jerusalem"].values())
    assert taken and not taken & set(YEAR.council_places(gv, "antioch"))
    assert "goes on a minor power" in _err(YEAR.act, {"cos": {**gv["cos"], "active": "antioch"}}, "antioch", "civic", "seljuk")
    one = next(iter(taken))
    gv["cos"]["active"] = "antioch"
    assert "has a council token of Jerusalem on it" in _err(YEAR.act, gv, "antioch", "civic", one)


def test_a_game_in_the_middle_of_an_interim_keeps_its_own_steps():
    """A step added to the interim later does not move the ticks of a game that
    is in one: its list is the one it was given."""
    old = ["one", "two", "End of the interim"]
    gv = {"cos": {"order": list(ORDER), "stage": "interim", "turn_in_year": 2, "interim_steps": old}}
    assert YEAR.toggle_step(gv, 1) == (["Done: two"], True)
    assert gv["cos"]["interim_steps"] == old and gv["cos"]["interim_done"] == [1]
    with pytest.raises(ValueError):
        YEAR.toggle_step(gv, 7)


def test_the_three_tokens_after_the_bids_and_by_the_moderator(new_game, db, player_api, admin_api):
    """Daniel Hartsig, 30 Dec 2026: the Ruling, the Dominant and the Acting Player reset to the
    first in the turn order once the bids are resolved; the moderator may correct a token."""
    gv = {"cos": {"order": list(ORDER), "cp": {f: 9 for f in ORDER}}}
    YEAR.start_year(gv)
    first = ORDER[2]
    for i, f in enumerate(ORDER):
        YEAR.bid(gv, f, 5 if f == first else 0, ORDER)
    YEAR.pick(gv, first, ORDER[0], ORDER)
    while gv["cos"]["stage"] == "order":
        YEAR.pick(gv, YEAR.picker(gv["cos"]), None, ORDER)
    c = gv["cos"]
    assert c["order"][0] == first == c["ruling"] == c["dominant"]
    with pytest.raises(ValueError):
        YEAR.set_token(gv, "active", ORDER[1], ORDER)            # nobody acts before the Main Events are down
    for i, f in enumerate(ORDER):
        YEAR.choose_main(gv, f, i + 1, 1, ORDER)
    assert c["active"] == c["dominant"] == first
    YEAR.set_token(gv, "active", c["order"][3], ORDER)
    YEAR.set_token(gv, "ruling", c["order"][2], ORDER)
    assert (c["ruling"], c["dominant"], c["active"]) == (c["order"][2], first, c["order"][3])
    # over the page: the moderator only
    g = new_game("cos")
    body = {"action": "token", "key": "ruling", "value": "byzantium"}
    assert player_api("p1")("POST", f"/games/{g['id']}/cos/year", json=body, ok=False).status_code == 403
    r = admin_api("POST", f"/games/{g['id']}/cos/year", json=body, ok=False)
    assert r.status_code == 400 and "when the bids" in r.json()["detail"]


def test_next_moves_the_acting_player_and_only_the_dominant_players_pass_ends_the_phase():
    """Daniel Hartsig, 30 Dec 2026: "Next" for the Acting Player, "PASS" beside the Dominant Player."""
    gv = {"cos": {"order": list(ORDER), "cp": {f: 0 for f in ORDER}}}
    YEAR.start_year(gv)
    seated = ["jerusalem", "fatimids"]
    _to_main(gv, seated)
    YEAR.choose_main(gv, "jerusalem", 1, 2, seated)
    YEAR.choose_main(gv, "fatimids", 2, 4, seated)
    YEAR.reveal(gv, "jerusalem")
    cp = dict(gv["cos"]["cp"])
    YEAR.next_(gv, "jerusalem")                           # the Dominant Player acts by hand: no pass, no CP
    YEAR.proxies(gv, seated)
    assert (gv["cos"]["stage"], gv["cos"]["active"]) == ("player", "fatimids") and gv["cos"]["cp"] == cp
    try:
        YEAR.next_(gv, "jerusalem")
        assert False
    except ValueError as e:
        assert "is the Acting Player" in str(e)
    YEAR.next_(gv, "fatimids")
    YEAR.proxies(gv, seated)
    assert gv["cos"]["active"] == "jerusalem"
    YEAR.pass_(gv, "jerusalem", seated)
    assert gv["cos"]["stage"] == "interim" and gv["cos"]["cp"]["jerusalem"] == cp["jerusalem"] + 10     # 5 and the upkeep's 5

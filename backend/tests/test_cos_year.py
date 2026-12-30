"""Castles of Sand: the year — secret bids, order picks, face-down Main Events,
the player phases and interims (castle/games/cos/year.py)."""
import pytest

from app.castle import models as cm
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
    for f in ("antioch", "artoquids", "fatimids"):
        y(f, action="pick")
    c = y("seljuk", action="pick").json()["cos"]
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
    assert db.get(cm.CastleGameCardInstance, chosen["jerusalem"].id).state in ("discarded", "removed")
    log = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="cos_main_revealed").one()
    assert log.action_data["card"]["name"] == chosen["jerusalem"].card.name
    cp0 = r["cos"]["cp"]["jerusalem"]
    r = y("jerusalem", action="act", council="political").json()
    assert r["cos"]["active"] == "byzantium" and r["cos"]["council"]["jerusalem"]["political"] == "spent"
    assert no("jerusalem", action="pass").status_code == 400                          # not the active player
    for f in ("byzantium", "artoquids", "fatimids", "antioch", "seljuk"):
        y(f, action="pass")
    assert "spent" in no("jerusalem", action="act", council="political").json()["detail"]
    r = y("jerusalem", action="act", council="civic").json()                         # 2 CP: one token spent
    assert r["cos"]["cp"]["jerusalem"] == cp0 - 2
    for f in ("byzantium", "artoquids", "fatimids", "antioch", "seljuk"):
        before = y(f, action="pass").json()["cos"]["cp"]
    c = y("jerusalem", action="pass").json()["cos"]
    assert c["stage"] == "interim" and c["cp"]["jerusalem"] == cp0 - 2 + 5 + 5          # the pass and the upkeep
    assert c["cp"]["seljuk"] == before["seljuk"] + 5 and c["interim_steps"][-1].startswith("Advance Player Turn")
    # in the interim a council token is refreshed for 5 CP; the steps are ticked off for all to see
    r = y("jerusalem", action="refresh", council="political").json()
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
    lines = YEAR.end_pass_time(gv)
    assert gv["cos"]["stage"] == "year_end" and "every council token" in lines[0]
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
    assert db.get(cm.CastleGameCardInstance, top.id).state in ("discarded", "removed")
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


def test_neutralizing_an_event():
    gv = {"cos": {"order": list(ORDER), "cp": {f: 4 for f in ORDER}}}
    YEAR.start_year(gv)
    gv["cos"].update(stage="player", turn_in_year=1, dominant="jerusalem", active="jerusalem", revealed=False)
    try:
        YEAR.neutralize(gv, "jerusalem", "gift")
        assert False
    except ValueError as e:
        assert "Reveal" in str(e)
    gv["cos"]["revealed"] = True
    try:
        YEAR.neutralize(gv, "jerusalem", "cp")
        assert False
    except ValueError as e:
        assert "costs 20 CP" in str(e) and "4 CP" in str(e)
    YEAR.neutralize(gv, "jerusalem", "gift", seated=["jerusalem", "antioch", "seljuk"])
    assert gv["cos"]["cp"] == {"jerusalem": 4, "antioch": 9, "artoquids": 4, "fatimids": 4, "byzantium": 4, "seljuk": 9}
    try:
        YEAR.neutralize(gv, "jerusalem", "cp", 1)
        assert False
    except ValueError as e:
        assert "has been neutralized" in str(e)
    gv["cos"]["neutralized"] = None
    gv["cos"]["council"] = {"jerusalem": {"campaign": "spent", "civic": "ready", "political": "ready", "religious": "ready"}}
    try:
        YEAR.neutralize(gv, "jerusalem", "council", councils=["campaign", "civic"])
        assert False
    except ValueError as e:
        assert "available" in str(e)
    YEAR.neutralize(gv, "jerusalem", "council", councils=["civic", "political"])
    assert gv["cos"]["council"]["jerusalem"] == {"campaign": "spent", "civic": "spent", "political": "spent", "religious": "ready"}
    gv["cos"]["neutralized"] = None
    gv["cos"]["cp"]["jerusalem"] = 23
    YEAR.neutralize(gv, "jerusalem", "cp", 3)              # always 20 (Command Points: nullify a Main Event)
    assert gv["cos"]["cp"]["jerusalem"] == 3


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

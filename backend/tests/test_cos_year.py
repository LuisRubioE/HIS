"""Castles of Sand: the year — secret bids, order picks, face-down Main Events,
the player phases and interims (castle/games/cos/year.py)."""
from app.castle import models as cm
from app.castle.games.cos import year as YEAR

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

    # CP by hand (a card's cost, a gain): Jerusalem 10, Byzantium 6
    y("jerusalem", action="cp", n=10, why="test")
    y("byzantium", action="cp", n=6)
    assert no("seljuk", action="cp", n=-1).status_code == 400

    # the bids are secret until all are in
    assert no("jerusalem", action="bid", n=11).status_code == 400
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
    assert c["cp"]["jerusalem"] == 3 and c["cp"]["byzantium"] == 1
    assert c["picks"]["queue"] == ["jerusalem", "byzantium", "antioch", "artoquids", "fatimids", "seljuk"]
    db.expire_all()
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="cos_bid").count() == 7
    assert all("n" not in l.action_data for l in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="cos_bid"))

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
    assert c["cp"]["jerusalem"] == 3 + chosen["jerusalem"].card.ops_value // 2           # Feudal Economy: half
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
        y(f, action="pass")
    c = y("jerusalem", action="pass").json()["cos"]
    assert c["stage"] == "interim" and c["cp"]["jerusalem"] == cp0 - 2 + 5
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
    assert gv["cos"]["cp"]["artoquids"] == 5                # its dominant pass
    YEAR.start_year(gv)
    assert gv["cos"]["stage"] == "bid" and gv["cos_secret"] == {"bids": {}, "main": {}}

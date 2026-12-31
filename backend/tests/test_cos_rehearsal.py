"""Castles of Sand: a whole year played through the API by six players, from
the first New Year's bids to the bids of the next year (the MVP rehearsal).
Each step is what a player's page sends; nothing is set by hand in the
database."""
from app.castle import models as cm
from tests.seeding import cos_answers as answers

ORDER = ["jerusalem", "antioch", "artoquids", "fatimids", "byzantium", "seljuk"]
WHO = dict(zip(ORDER, ["p1", "p2", "p3", "p4", "p5", "p6"]))


def _hand(db, gid, faction, deck=None):
    game = db.get(cm.CastleGame, gid)
    pl = next(p for p in game.players if p.faction == faction)
    q = db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, state="in_hand", held_by_player_id=pl.id)
    if deck:
        q = q.filter_by(deck_type=deck)
    return q.all()


def test_a_year_from_bids_to_the_next_new_year(new_game, db, player_api):
    g = new_game("cos")
    gid = g["id"]
    api = {f: player_api(WHO[f]) for f in ORDER}
    url = f"/games/{gid}"
    y = lambda f, **b: api[f]("POST", f"{url}/cos/year", params={"faction": f}, json=b).json()
    state = lambda: api["jerusalem"]("GET", url).json()

    # The 1110 set-up: hands of 3 + 3 (the set's offers kept first), the treasuries
    db.expire_all()
    gv = state()["game_variables"]
    offers = (gv.get("cos") or {}).get("offers") or {}
    assert offers, "the 1110 sets offer their two cards"
    f0 = next(iter(offers))                          # no bid before the opening choice
    r = api[f0]("POST", f"{url}/cos/year", params={"faction": f0}, json={"action": "bid", "n": 0}, ok=False)
    assert r.status_code == 400 and "opening choice" in r.json()["detail"]
    for f, ids in offers.items():
        api[f]("POST", f"{url}/cos/keep-offer", params={"faction": f}, json={"keep": ids[0]})
    db.expire_all()
    for f in ORDER:
        assert len(_hand(db, gid, f, "main")) == 3, f
    treasury0 = dict(state()["game_variables"]["cos"]["treasury"])

    # New Year: everyone bids 0, the order stays; a Main Event face down each
    for f in ORDER:
        c = y(f, action="bid", n=0)["cos"]
    assert c["stage"] == "order"
    while c["stage"] == "order":
        c = y(next(f for f in c["picks"]["queue"] if f not in c["picks"]["done"]), action="pick")["cos"]
    assert c["stage"] == "main"
    order = c["order"]
    for f in order:
        c = y(f, action="main", card=_hand(db, gid, f, "main")[0].id)["cos"]
    assert c["stage"] == "player" and c["turn_in_year"] == 1

    # Six turns: the dominant reveals, one council, the others pass, the dominant passes
    for t in range(1, 7):
        c = state()["game_variables"]["cos"]
        dom = order[(t - 1) % 6]
        assert (c["stage"], c["turn_in_year"], c["dominant"], c["active"]) == ("player", t, dom, dom)
        r = y(dom, action="reveal")
        assert r["card"], f"turn {t}: {dom} has no Main Event"
        assert r["cos"]["event"]["name"] == r["card"]["name"]
        c = answers(y, r["cos"])
        if t == 1:
            y(dom, action="act", council="campaign")
            c = y(dom, action="next")["cos"]
        while c["active"] != dom:
            c = y(c["active"], action="pass")["cos"]
        c = y(dom, action="pass")["cos"]
        assert c["stage"] == "interim"
        if t == 3:                                   # CASTLE's turn cannot end in the middle of the year
            r = api["seljuk"]("POST", f"{url}/end-turn", params={"faction": "seljuk"}, ok=False)
            assert r.status_code == 400 and "not over" in r.json()["detail"]
        if t == 1:                                   # Local Trade and the Harvest, once a year
            tr = api["jerusalem"]("POST", f"{url}/cos/control", params={"faction": "jerusalem"},
                                  json={"action": "trade"}).json()
            assert "jerusalem" in tr["trade_done"]
            api["seljuk"]("POST", f"{url}/cos/control", params={"faction": "seljuk"}, json={"action": "harvest"})
        for i in range(len(c["interim_steps"]) - 1):
            api["antioch"]("POST", f"{url}/cos/year", json={"action": "step", "n": i})
        if t == 6:
            api["byzantium"]("POST", f"{url}/cos/year", json={"action": "offboard"})
        api["byzantium"]("POST", f"{url}/cos/relations/resolve", params={"faction": "byzantium"})
        c = api["seljuk"]("POST", f"{url}/cos/year", json={"action": "end_interim"}).json()["cos"]
    assert c["stage"] == "year_end"

    # Year over: each player ends the CASTLE turn, then the turn advances to the New Year
    db.expire_all()
    before = {f: (len(_hand(db, gid, f, "main")), len(_hand(db, gid, f, "response"))) for f in ORDER}
    for f in ORDER:
        r = api[f]("POST", f"{url}/end-turn", params={"faction": f})
        assert r.status_code == 200, (f, r.text)
    r = api["jerusalem"]("POST", f"{url}/advance-turn", params={"faction": "jerusalem"})
    assert r.status_code == 200, r.text
    g2 = state()
    c = g2["game_variables"]["cos"]
    assert g2["current_turn"] == 2
    assert c["stage"] == "bid" and c["turn_in_year"] == 1 and c["order"] == order
    assert c["treasury"] != treasury0
    db.expire_all()
    for f in ORDER:      # 3 of a category only when out of it (Daniel Hartsig, 4 Dec 2026)
        m0, r0 = before[f]
        assert len(_hand(db, gid, f, "main")) == (m0 or 3), f
        assert len(_hand(db, gid, f, "response")) == (r0 or 3), f
    # the year's once-only steps are open again
    c = y("jerusalem", action="bid", n=0)["cos"]
    assert c["bids_in"] == ["jerusalem"]

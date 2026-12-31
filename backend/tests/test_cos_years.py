"""Castles of Sand: many years played through the API by six players, from
1110 past the 1120 decade to a victory (the multi-year rehearsal). Each step
is what a player's page sends; nothing is set by hand in the database.

Each year varies: bids that change the turn order, swaps, a neutralized event,
council tokens spent and refreshed, Local Trade, the Harvest, off-board
support, the relations at the year's end; one year everybody bids 0 and time
passes. (The deck made again from its discard pile is test_cos_decks: since
Daniel Hartsig's 4 Dec 2026 answer a player draws only when out of a category,
and these years no longer empty the Main Event deck.)
"""
from app.castle import models as cm
from app.castle.games.cos import setup as COS
from tests.seeding import cos_answers as answers

ORDER = ["jerusalem", "antioch", "artoquids", "fatimids", "byzantium", "seljuk"]
WHO = dict(zip(ORDER, ["p1", "p2", "p3", "p4", "p5", "p6"]))
PEACE = 4              # the 5th year: everybody bids 0, with Pass Time on
YEARS = 13             # years played at least (a pass is not played), past 1120, before the victory


def _hand(db, gid, faction, deck):
    game = db.get(cm.CastleGame, gid)
    pl = next(p for p in game.players if p.faction == faction)
    return (db.query(cm.CastleGameCardInstance)
            .filter_by(game_id=gid, state="in_hand", held_by_player_id=pl.id, deck_type=deck).all())


def _logs(db, gid, kind):
    return db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type=kind).order_by(cm.CastleActionLog.id).all()


def test_years_from_1110_past_1120_to_a_victory(new_game, db, player_api):
    g = new_game("cos")
    gid = g["id"]
    api = {f: player_api(WHO[f]) for f in ORDER}
    url = f"/games/{gid}"
    y = lambda f, **b: api[f]("POST", f"{url}/cos/year", params={"faction": f}, json=b).json()
    state = lambda: api["jerusalem"]("GET", url).json()

    offers = (state()["game_variables"].get("cos") or {}).get("offers") or {}
    for f, ids in offers.items():
        api[f]("POST", f"{url}/cos/keep-offer", params={"faction": f}, json={"keep": ids[0]})

    k, seen_orders, passes, win, acts, played = 0, set(), [], None, [], []
    before = {}
    while True:
        g_ = state()
        turn, c = g_["current_turn"], g_["game_variables"]["cos"]
        assert c["stage"] == "bid", (turn, c["stage"])
        db.expire_all()
        ny = [l for l in _logs(db, gid, "cos_new_year") if l.turn_number == turn]
        extra = (ny[-1].action_data.get("uniques_dealt") or {}) if ny else {}
        for f in ORDER:   # the New Year's 3 of a category only when out of it (Daniel Hartsig,
            # 4 Dec 2026), then a decade's unique card to each player
            m0, r0 = before.get(f, (0, 0))
            n = len(_hand(db, gid, f, "main")) + len(_hand(db, gid, f, "response"))
            assert n == (m0 or 3) + (r0 or 3) + (1 if f in extra else 0), (turn, f, n, m0, r0, extra)
        assert all(v >= 0 for v in c["cp"].values()), (turn, c["cp"])

        # ── New Year: the bids ──
        if k == PEACE:
            y("jerusalem", action="option", key="pass_time", value=True)
            for f in ORDER:
                c = y(f, action="bid", n=0)["cos"]
            assert c["stage"] == "pass_time", c["stage"]
            years = c["pass_time"]["years"]
            c = api["seljuk"]("POST", f"{url}/cos/year", json={"action": "end_pass_time"}).json()["cos"]
            assert c["stage"] == "year_end"
            passes.append((turn, years))
        else:
            for i, f in enumerate(ORDER):
                n = min(int(c["cp"].get(f, 0)), (i + k) % 4)
                c = y(f, action="bid", n=n)["cos"]
            assert c["stage"] == "order"
            j = -1
            while c["stage"] == "order":
                j += 1
                f = next(x for x in c["picks"]["queue"] if x not in c["picks"]["done"])
                later = [x for x in c["order"] if x not in c["picks"]["done"] and x != f]
                if j == 0 and k % 2 and later:       # the first picker swaps with someone yet to choose
                    c = y(f, action="pick", swap_with=later[-1])["cos"]
                else:
                    c = y(f, action="pick")["cos"]
            assert c["stage"] == "main"
            order = c["order"]
            seen_orders.add(tuple(order))
            played.append(turn)
            for f in order:
                c = y(f, action="main", card=_hand(db, gid, f, "main")[0].id)["cos"]
            assert c["stage"] == "player" and c["turn_in_year"] == 1

            # ── Six turns ──
            for t in range(1, 7):
                c = state()["game_variables"]["cos"]
                dom = order[(t - 1) % 6]
                assert (c["stage"], c["turn_in_year"], c["dominant"]) == ("player", t, dom), (turn, t)
                r = y(dom, action="reveal")
                assert r["card"], f"{turn}/{t}: {dom} has no Main Event"
                c = answers(y, r["cos"])
                if (t + k) % 5 == 0:                  # an event that cannot be resolved
                    c = y(dom, action="neutralize", key="gift")["cos"]
                ready = [x for x in COS.COUNCIL if (c.get("council", {}).get(dom) or {}).get(x, "ready") == "ready"]
                if t in (1, 4) and ready:             # a council action with a token still ready
                    y(dom, action="act", council=ready[(k + t) % len(ready)])
                    c = y(dom, action="next")["cos"]
                    acts.append(turn)
                while c["active"] != dom:
                    c = y(c["active"], action="pass")["cos"]
                c = y(dom, action="pass")["cos"]
                assert c["stage"] == "interim", (turn, t, c["stage"])
                if t == 1:
                    for f in ORDER:                   # Local Trade, each power its own
                        api[f]("POST", f"{url}/cos/control", params={"faction": f}, json={"action": "trade"})
                    api["seljuk"]("POST", f"{url}/cos/control", params={"faction": "seljuk"}, json={"action": "harvest"})
                    # Bureaucratic Upkeep: a spent council token refreshed for 5 CP
                    tok = c.get("council", {}).get(dom, {})
                    spent = [x for x, v in tok.items() if v != "ready"]
                    if spent and int(c["cp"].get(dom, 0)) >= 5:
                        c = y(dom, action="refresh", council=spent[0])["cos"]
                for i in range(len(c["interim_steps"]) - 1):
                    api["antioch"]("POST", f"{url}/cos/year", json={"action": "step", "n": i})
                if t == 6:
                    api["byzantium"]("POST", f"{url}/cos/year", json={"action": "offboard"})
                r = api["byzantium"]("POST", f"{url}/cos/relations/resolve", params={"faction": "byzantium"})
                assert r.status_code == 200, r.text
                if len(played) >= YEARS and turn >= 12 and t == 2 and not win:
                    # Jerusalem holds its 4th title: the WIN box of its campaign track
                    api["jerusalem"]("POST", f"{url}/cos/vp", params={"faction": "jerusalem"},
                                     json={"power": "jerusalem", "field": "titles", "value": 4})
                r = api["seljuk"]("POST", f"{url}/cos/year", json={"action": "end_interim"}).json()
                c = r["cos"]
                if not win and c.get("winner"):
                    win = (turn, t, c["winner"])
            assert c["stage"] == "year_end"

        # ── Year over: CASTLE's turn ends ──
        db.expire_all()
        before = {f: (len(_hand(db, gid, f, "main")), len(_hand(db, gid, f, "response"))) for f in ORDER}
        for f in ORDER:
            r = api[f]("POST", f"{url}/end-turn", params={"faction": f})
            assert r.status_code == 200, (turn, f, r.text)
        r = api["jerusalem"]("POST", f"{url}/advance-turn", params={"faction": "jerusalem"})
        assert r.status_code == 200, (turn, r.text)
        after = state()["current_turn"]
        assert after == turn + (passes[-1][1] if passes and passes[-1][0] == turn else 1), (turn, after, passes)
        k += 1
        if win:
            break
        assert len(played) <= YEARS + 2, "no victory"

    assert set(acts) == set(played), (acts, played)     # council actions, every year played
    # The turn order moved with the bids and the swaps
    assert len(seen_orders) > 1
    # Time passed once, by 1 or by 5 years
    assert len(passes) == 1 and passes[0][1] in (1, 5)
    # The 1120 unique cards were dealt at the New Year that reached 1120
    db.expire_all()
    dealt = [l.action_data.get("uniques_dealt") for l in _logs(db, gid, "cos_new_year") if l.action_data.get("uniques_dealt")]
    assert len(dealt) == 1 and len(dealt[0]) == 6, dealt
    # The victory: Jerusalem, on its campaign track, at once ("wins immediately": a WIN box
    # does not wait for the year's end, only the 20 VP way does)
    wturn, wt, w = win
    assert w["power"] == "jerusalem" and "campaign" in w["how"] and wturn >= 12 and wt == 2
    assert len(_logs(db, gid, "cos_victory")) == 1


def test_a_long_pass_moves_the_year_marker_5_years_and_deals_the_decade_it_crosses(new_game, db, player_api):
    """Guidebook, Pass Time: a long pass "Move[s] the turn tracker up 5 years";
    from 1117 that is 1122, and the 1120 unique cards are still dealt."""
    g = new_game("cos")
    gid = g["id"]
    api = {f: player_api(WHO[f]) for f in ORDER}
    url = f"/games/{gid}"
    offers = (api["jerusalem"]("GET", url).json()["game_variables"].get("cos") or {}).get("offers") or {}
    for f, ids in offers.items():
        api[f]("POST", f"{url}/cos/keep-offer", params={"faction": f}, json={"keep": ids[0]})
    # 1117 (turn 8): everybody bid 0 and the pip dice gave a long pass, now over
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    gv = dict(game.game_variables)
    gv["cos"] = {**gv["cos"], "stage": "year_end", "first_new_year": False,
                 "pass_time": {"faces": ["2+1"] * 6, "total": 9, "players": 6, "kind": "long", "years": 5, "steps": []}}
    game.game_variables = gv
    game.current_turn = 8
    db.query(cm.CastleGameState).filter_by(game_id=gid).update({"current_turn": 8})
    db.commit()
    for f in ORDER:
        api[f]("POST", f"{url}/end-turn", params={"faction": f})
    api["jerusalem"]("POST", f"{url}/advance-turn", params={"faction": "jerusalem"})
    g2 = api["jerusalem"]("GET", url).json()
    assert g2["current_turn"] == 13 and COS.year_of(13) == 1122
    assert g2["game_variables"]["cos"]["stage"] == "bid"
    db.expire_all()
    ny = _logs(db, gid, "cos_new_year")[-1].action_data
    assert ny["years_passed"] == 5 and len(ny["uniques_dealt"]) == 6
    # the 1120 cards entered the decks though turn 11 was never played
    assert db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, turn_entered=11).count() == 14


def test_a_short_pass_is_that_year():
    from app.castle.games.cos import year as YEAR
    assert YEAR.years_passed({"cos": {"stage": "year_end", "pass_time": {"years": 1}}}) == 1
    assert YEAR.years_passed({"cos": {"stage": "year_end", "pass_time": {"years": 5}}}) == 5
    assert YEAR.years_passed({"cos": {"stage": "year_end", "pass_time": None}}) == 1
    assert YEAR.years_passed({"cos": {"stage": "bid", "pass_time": {"years": 5}}}) == 1


def test_a_victory_is_announced_by_push():
    from app.castle import push_dispatcher as P
    assert P._describe("cos_victory", {"power": "jerusalem", "how": "WIN on the campaign track"}, "x") \
        == "🏆 [JERUSALEM] wins: WIN on the campaign track"
    assert P._describe("cos_victory", {"power": None, "how": "WIN boxes reached by a, b"}, "x").startswith("🏆 Victory to settle")

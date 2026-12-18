"""Castles of Sand: VP on each power's own tracks, the victory check and the
faction abilities that change a Main Event's CP (castle/games/cos/vp.py)."""
from app.castle import models as cm
from app.castle.games.cos import vp as V


def test_the_tracks():
    assert V.score(V.TRACKS["jerusalem"]["campaign"], 1) == 2
    assert V.score(V.TRACKS["jerusalem"]["campaign"], 4) == V.WIN
    assert V.score(V.TRACKS["byzantium"]["campaign"], 5) == 0 and V.score(V.TRACKS["byzantium"]["campaign"], 7) == 2
    assert V.score(V.TRACKS["seljuk"]["campaign"], 1) == 0                     # the board skips 1
    # the boxes run in steps of five: 15 ends the 11 box, 16 opens the next (question 16)
    assert V.score(V.TRACKS["fatimids"]["civic"], 15) == 3 and V.score(V.TRACKS["fatimids"]["civic"], 16) == 4
    assert V.score(V.TRACKS["fatimids"]["civic"], 25) == 5 and V.score(V.TRACKS["fatimids"]["civic"], 26) == 6
    assert V.score(V.TRACKS["antioch"]["political"], 4) == 1 and V.score(V.TRACKS["antioch"]["political"], 15) == V.WIN
    assert V.score(V.TRACKS["fatimids"]["religious"], 55) == V.WIN


def test_the_1110_boxes():
    # the boxes each board marks; political from the 1110 Relationship Board
    s = V.compute({}, {"jerusalem": 5, "antioch": 3, "artoquids": 7, "fatimids": 5, "byzantium": 9, "seljuk": 1})
    assert s["jerusalem"]["vp"] == {"campaign": 2, "civic": 1, "political": 2, "religious": 2, "mission": 2}
    assert s["fatimids"]["vp"] == {"campaign": 3, "civic": 6, "political": 2, "religious": 2, "mission": 5}
    # religious: the boards of 17 Dec 2026 mark Orthodox 60-64 (2 VP) and Sunni 65-69 (3 VP)
    assert s["byzantium"]["vp"] == {"campaign": 2, "civic": 4, "political": 4, "religious": 2, "mission": 2}
    assert s["seljuk"]["vp"]["religious"] == 3 and s["artoquids"]["vp"]["religious"] == 3
    assert {p: x["total"] for p, x in s.items()} == {
        "jerusalem": 9, "antioch": 9, "artoquids": 10, "fatimids": 18, "byzantium": 14, "seljuk": 8}
    assert V.victory(s) is None


def test_victory():
    base = {"jerusalem": 5, "antioch": 3, "artoquids": 7, "fatimids": 5, "byzantium": 9, "seljuk": 1}
    gv = {"cos": {"vp_in": {"fatimids": {"titles": 6, "routes": 26, "majority": 50, "mission": 5}}}}
    s = V.compute(gv, base)                                          # 6+6+2+6+5 = 25
    assert s["fatimids"]["total"] == 25 and V.victory(s)["power"] == "fatimids"
    gv["cos"]["vp_in"]["byzantium"] = {"titles": 12}
    w = V.victory(V.compute(gv, base))                               # a WIN box comes first
    assert w["power"] == "byzantium" and "campaign" in w["how"]


def test_main_event_cp():
    # a half rounds up (Guidebook 1.2: "round up from 1/2 or higher")
    assert (V.main_cp("jerusalem", 5), V.main_cp("antioch", 4), V.main_cp("fatimids", 3), V.main_cp("seljuk", 3)) == (3, 2, 6, 3)
    assert V.main_cp("antioch", 1) == 1 and V.main_cp("jerusalem", 0) == 0


def test_the_routes(new_game, db, player_api):
    g = new_game("cos")
    gid = g["id"]
    api = player_api("p2")
    r = api("GET", f"/games/{gid}/cos/vp").json()
    assert r["scores"]["byzantium"]["positive"] == 9 and r["scores"]["byzantium"]["vp"]["political"] == 4
    assert r["leader"] is None and [p["name"] for p in r["policies"]["seljuk"]] == ["Independent Sultanate", "Glory over All"]
    r = api("POST", f"/games/{gid}/cos/vp", params={"faction": "antioch"},
            json={"power": "antioch", "field": "titles", "value": 2}).json()
    assert r["vp"]["campaign"] == 3 and r["total"] == 11
    db.expire_all()
    log = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="cos_vp").one()
    assert (log.action_data["before"], log.action_data["after"], log.action_data["total"]) == (1, 2, 11)
    assert api("POST", f"/games/{gid}/cos/vp", ok=False, json={"power": "antioch", "field": "mission", "value": 6}).status_code == 400
    assert api("POST", f"/games/{gid}/cos/vp", ok=False, json={"power": "antioch", "field": "policy", "value": "Nope"}).status_code == 400
    api("POST", f"/games/{gid}/cos/vp", json={"power": "antioch", "field": "policy", "value": "King of the Latins"})
    assert player_api("p7")("POST", f"/games/{gid}/cos/vp", ok=False,
                            json={"power": "antioch", "field": "titles", "value": 0}).status_code == 403


def test_a_win_box_wins_at_once_and_20_vp_at_the_year_end(new_game, db, player_api):
    """A WIN box "wins immediately"; more than 20 VP and the most wins "at
    year's end" (Year End, step 5; Daniel Hartsig, 4 Dec 2026)."""
    big = {p: {"wins": [], "total": 5} for p in V.TRACKS}
    big["fatimids"]["total"] = 22
    assert V.victory(big, year_end=False) is None and V.victory(big)["power"] == "fatimids"
    big["seljuk"]["wins"] = ["campaign"]
    assert V.victory(big, year_end=False)["power"] == "seljuk"
    g = new_game("cos")
    gid = g["id"]
    game = db.get(cm.CastleGame, gid)
    gv = dict(game.game_variables)
    gv["cos"] = {**gv["cos"], "stage": "interim", "turn_in_year": 2, "order": list(V.TRACKS)}
    game.game_variables = gv
    db.commit()
    api = player_api("p5")
    api("POST", f"/games/{gid}/cos/vp", json={"power": "byzantium", "field": "titles", "value": 12})
    r = api("POST", f"/games/{gid}/cos/year", params={"faction": "byzantium"}, json={"action": "end_interim"}).json()
    assert r["cos"]["winner"]["power"] == "byzantium" and any("Victory" in l for l in r["lines"])
    db.expire_all()
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="cos_victory").count() == 1


def test_the_main_event_cp_follow_the_faction(new_game, db, player_api):
    g = new_game("cos")
    gid = g["id"]
    game = db.get(cm.CastleGame, gid)
    gv = dict(game.game_variables)
    gv["cos"] = {**gv["cos"], "stage": "main", "main_set": []}
    game.game_variables = gv
    db.commit()
    jer = next(p for p in game.players if p.faction == "jerusalem")
    card = db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, state="in_hand", deck_type="main",
                                                         held_by_player_id=jer.id).first()
    r = player_api("p1")("POST", f"/games/{gid}/cos/year", params={"faction": "jerusalem"},
                         json={"action": "main", "card": card.id}).json()
    assert r["cos"]["cp"]["jerusalem"] == 11 + card.card.ops_value // 2          # 11 printed on the board for 1110

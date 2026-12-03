"""Castles of Sand: the game's dice and battles with secret tactics
(castle/games/cos/battle.py)."""
import itertools

from app.castle import models as cm
from app.castle.games.cos import battle as B


def _fixed(values):
    it = iter(values)
    return lambda count, sides: [next(it) for _ in range(count)]


def test_the_faces_of_the_dice():
    assert len(B.COMBAT) == len(B.ADVANTAGE) == 10
    assert all(len(t) == 20 for t in B.MOVE.values())
    assert B.MOVE["desert"].count("box") == 3 and B.MOVE["water"].count("blank") == 9
    r = B.roll("combat", 3, _fixed([1, 2, 10]))
    assert r["faces"] == ["sword", "skull", "M"]
    r = B.roll("advantage", 3, _fixed([3, 8, 10]))
    assert (r["swords"], r["shields"], r["engineer"]) == (1, 3, 1)
    assert B.roll("move-water", 1, _fixed([4]))["faces"] == ["sword (on a coast)"]
    assert B.roll("move-plains", 1, _fixed([20]))["faces"] == ["blank"]
    assert B.roll("d10", 2, _fixed([1, 10]))["faces"] == ["0", "9"]
    assert B.roll("2d6", 1, _fixed([6, 5]))["total"] == 11
    # the pip die explodes on a 2
    r = B.roll("pip", 2, _fixed([6, 6, 4, 1]))
    assert r["faces"] == ["2+2+1", "blank"] and r["total"] == 5
    for bad in (("combat", 0), ("combat", 41), ("bones", 1), ("2d6", 2)):
        try:
            B.roll(*bad, _fixed(itertools.repeat(1)))
            raise AssertionError(bad)
        except ValueError:
            pass


def test_a_battle_with_secret_tactics(new_game, db, player_api):
    g = new_game("cos")
    gid = g["id"]
    jer, sel, ant = player_api("p1"), player_api("p6"), player_api("p2")
    bt = lambda api, f, **b: api("POST", f"/games/{gid}/cos/battle", params={"faction": f}, json=b)
    no = lambda api, f, **b: api("POST", f"/games/{gid}/cos/battle", params={"faction": f}, json=b, ok=False)

    assert no(jer, "jerusalem", action="open", where="Ascalon", attackers=["jerusalem"], defenders=[]).status_code == 400
    r = bt(jer, "jerusalem", action="open", where="Ascalon", attackers=["jerusalem", "antioch"], defenders=["seljuk"]).json()
    assert r["battle"]["engagement"] == 1
    assert no(sel, "seljuk", action="open", where="Iconium", attackers=["seljuk"], defenders=["byzantium"]).status_code == 400

    assert "exactly 1" in no(jer, "jerusalem", action="pick", tactic="S", units=2).json()["detail"]
    assert no(player_api("p3"), "artoquids", action="pick", tactic="FD", units=3).status_code == 400   # not in it
    r = bt(jer, "jerusalem", action="pick", tactic="FD", units=4, noble="Baldwin I").json()
    assert r["revealed"] is None and r["battle"]["picks_in"] == ["jerusalem"]
    # secret: not in the game, only in the picker's own view
    gv = sel("GET", f"/games/{gid}").json()["game_variables"]
    assert "cos_secret" not in gv and "tactics" not in str(gv["cos_battle"])
    assert jer("GET", f"/games/{gid}/cos/battle/mine", params={"faction": "jerusalem"}).json()["pick"]["tactic"] == "FD"
    assert sel("GET", f"/games/{gid}/cos/battle/mine", params={"faction": "seljuk"}).json()["pick"] is None
    assert no(jer, "jerusalem", action="next").status_code == 400                                     # not revealed yet
    bt(ant, "antioch", action="pick", tactic="VS", units=2)
    r = bt(sel, "seljuk", action="pick", tactic="F", units=3).json()
    rev = r["revealed"]
    assert rev["picks"]["jerusalem"] == {"tactic": "FD", "units": 4, "noble": "Baldwin I", "note": ""}
    assert rev["picks"]["seljuk"]["tactic"] == "F" and rev["warnings"] == []
    db.expire_all()
    log = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="cos_tactics_revealed").one()
    assert log.action_data["engagement"] == 1
    assert all("tactic" not in str(l.action_data) for l in
               db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="cos_tactic_in"))

    # engagement 2: after a Full Deployment, both sides FD or FR
    r = bt(jer, "jerusalem", action="next").json()
    assert r["battle"]["engagement"] == 2 and r["battle"]["picks_in"] == []
    bt(jer, "jerusalem", action="pick", tactic="FD", units=4)
    bt(ant, "antioch", action="pick", tactic="FD", units=2)
    rev = bt(sel, "seljuk", action="pick", tactic="F", units=3).json()["revealed"]
    assert any("no Feint after a Full Deployment" in w for w in rev["warnings"])
    bt(jer, "jerusalem", action="next")
    for f, api in (("jerusalem", jer), ("antioch", ant), ("seljuk", sel)):
        bt(api, f, action="pick", tactic="FR", units=1)
    assert "3 engagements" in no(jer, "jerusalem", action="next").json()["detail"]
    r = bt(sel, "seljuk", action="end", result="The Seljuks hold the field").json()
    assert r["battle"]["open"] is False and len(r["battle"]["history"]) == 3
    # a whole-variables save leaves the battle alone
    jer("PATCH", f"/games/{gid}/variables", json={"game_variables": {"cos_battle": {"open": True}}})
    db.expire_all()
    assert db.get(cm.CastleGame, gid).game_variables["cos_battle"]["open"] is False


def test_the_dice_route(new_game, db, player_api):
    g = new_game("cos")
    api = player_api("p4")
    r = api("POST", f"/games/{g['id']}/cos/dice", params={"faction": "fatimids"},
            json={"kind": "advantage", "n": 5, "why": "siege of Ascalon"}).json()
    assert len(r["faces"]) == 5 and all(f in B.ADVANTAGE for f in r["faces"]) and "sword" in r["text"]
    db.expire_all()
    log = db.query(cm.CastleActionLog).filter_by(game_id=g["id"], action_type="cos_dice").one()
    assert log.action_data["why"] == "siege of Ascalon" and log.action_data["text"] == r["text"]
    assert api("POST", f"/games/{g['id']}/cos/dice", json={"kind": "bones", "n": 1}, ok=False).status_code == 400
    assert player_api("p7")("POST", f"/games/{g['id']}/cos/dice", json={"kind": "d10", "n": 1}, ok=False).status_code == 403


def _engagement(b_fortified=False, engagement=1):
    gv = {}
    B.open_battle(gv, "Dorylaeum", ["jerusalem"], ["seljuk"], b_fortified)
    gv["cos_battle"]["engagement"] = engagement
    return gv


def test_rolling_an_engagement_unit_by_unit():
    gv = _engagement()
    seated = ["jerusalem", "seljuk"]
    # Full Deployment against a Feint in the 1st engagement: Jerusalem's units are debuffed
    B.pick(gv, "jerusalem", "FD", 0, "Baldwin", "", seated,
           detail=[{"n": 2, "s": "P", "vet": True}, {"n": 1, "s": "H"}], adv=1)
    # Feint: the mounted missile cavalry is buffed and grants 1 advantage die each
    _, rec = B.pick(gv, "seljuk", "F", 0, "Kilij Arslan", "", seated,
                    detail=[{"n": 2, "s": "M", "cav": "missile"}])
    assert rec["picks"]["jerusalem"]["units"] == 3
    # combat: 1 sword 2 skull 3-4 blank 5 V 6-7 G 8 H 9 P 10 M; advantage: 1-2 E 3-4 E+W 5-7 shield
    # 8-9 sword+shield 10 shield+shield
    lines, res = B.resolve(gv, _fixed([10, 5, 1, 2, 8, 10, 8, 1]))
    jer, sel = res["powers"]["jerusalem"], res["powers"]["seljuk"]
    assert [r["as"] for r in jer["rolls"]] == ["M", "P"] and "debuffed" in jer["notes"][0]
    assert (jer["routs"], jer["shatters"], jer["self_routs"]) == (1, 2, 0)        # M: rout; V veteran, sword P: shatters
    assert sel["rolls"][0]["as"] == "P" and sel["adv_dice"] == 2
    assert (sel["routs"], sel["shatters"], sel["self_routs"]) == (0, 0, 1)        # skull: its own rout; H is above P
    att, dfn = res["sides"]["attackers"], res["sides"]["defenders"]
    assert (att["shields"], dfn["swords"], dfn["shields"], dfn["engineer"]) == (2, 1, 1, 1)
    assert att["suffered"] == {"routs": 0, "shatters": 0, "cancelled": 1, "downgraded": 0, "excess": 0}
    # 1 + 1 routs, 2 shatters; the shield turns a shatter into a rout: 3 routs on 2 units, 1 becomes a shatter
    assert dfn["suffered"] == {"routs": 2, "shatters": 2, "cancelled": 0, "downgraded": 1, "excess": 1}
    assert att["inflicted"] == 4 and "Seljuks of Rum: 2 rout(s) to take" in " ".join(lines)
    assert gv["cos_battle"]["history"][0]["rolled"] == res
    try:
        B.resolve(gv, _fixed([1] * 20))
        assert False
    except ValueError as e:
        assert "has been rolled" in str(e)


def test_a_fighting_retreat_stops_the_engagement():
    gv = _engagement()
    seated = ["jerusalem", "seljuk"]
    B.pick(gv, "jerusalem", "FD", 0, "", "", seated, detail=[{"n": 4, "s": "P"}])
    B.pick(gv, "seljuk", "FR", 0, "", "", seated, detail=[{"n": 2, "s": "M"}])
    lines, res = B.resolve(gv, _fixed([]))
    assert res["stopped"] == "seljuk" and "Fighting Retreat" in lines[0]


def test_rolling_needs_every_side_listed(new_game, db, player_api):
    g = new_game("cos")
    gid = g["id"]
    jer, sel = player_api("p1"), player_api("p6")
    bt = lambda api, f, **b: api("POST", f"/games/{gid}/cos/battle", params={"faction": f}, json=b)
    bt(jer, "jerusalem", action="open", where="Ascalon", attackers=["jerusalem"], defenders=["seljuk"])
    bt(jer, "jerusalem", action="pick", tactic="VS", detail=[{"n": 2, "s": "H", "cav": "heavy"}], adv=1)
    bt(sel, "seljuk", action="pick", tactic="VS", units=3)
    r = jer("POST", f"/games/{gid}/cos/battle", params={"faction": "jerusalem"}, json={"action": "roll"}, ok=False)
    assert r.status_code == 400 and "Seljuks" in r.json()["detail"]
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    gv = dict(game.game_variables)
    gv["cos_battle"] = {**gv["cos_battle"], "engagement": 2, "revealed": None, "picks_in": []}
    game.game_variables = gv
    db.commit()
    bt(jer, "jerusalem", action="pick", tactic="VS", detail=[{"n": 2, "s": "H", "cav": "heavy"}], adv=1)
    rev = bt(sel, "seljuk", action="pick", tactic="FD", detail=[{"n": 3, "s": "M"}], gift=2).json()["revealed"]
    assert rev["picks"]["seljuk"]["detail"][0]["s"] == "M"
    r = bt(jer, "jerusalem", action="roll").json()
    s = r["revealed"]["rolled"]["sides"]
    assert s["attackers"]["adv"] == 1 + 2 + 2              # its own, 2 heavy cavalry in VS, 2 granted by the Seljuks
    assert r["battle"]["history"][-1]["rolled"] == r["revealed"]["rolled"]
    db.expire_all()
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="cos_engagement_rolled").count() == 1
    assert bad_rows_refused(jer, gid)


def bad_rows_refused(api, gid):
    for rows in ([{"n": 0, "s": "P"}], [{"n": 1, "s": "X"}], [{"n": 1, "s": "P", "buff": 5}], [{"n": 1, "s": "P", "cav": "camel"}]):
        r = api("POST", f"/games/{gid}/cos/battle", params={"faction": "jerusalem"}, ok=False,
                json={"action": "pick", "tactic": "VS", "detail": rows})
        assert r.status_code == 400, rows
    return True

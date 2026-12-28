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
               db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="cos_tactic_in").order_by(cm.CastleActionLog.id))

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


def test_the_default_pair_off():
    assert B.auto_pairs(["jerusalem"], ["seljuk"]) == [{"attackers": ["jerusalem"], "defenders": ["seljuk"]}]
    # three against two: 1:1 for all, then the third makes a 2:1
    assert B.auto_pairs(["jerusalem", "antioch", "byzantium"], ["seljuk", "fatimids"]) == [
        {"attackers": ["jerusalem", "byzantium"], "defenders": ["seljuk"]},
        {"attackers": ["antioch"], "defenders": ["fatimids"]}]
    # the defenders outnumber
    assert B.auto_pairs(["seljuk"], ["jerusalem", "antioch"]) == [{"attackers": ["seljuk"], "defenders": ["jerusalem", "antioch"]}]
    gv = {}
    B.open_battle(gv, "Antioch", ["jerusalem", "antioch"], ["seljuk", "fatimids"], False)
    assert gv["cos_battle"]["pairs"] == [{"attackers": ["jerusalem"], "defenders": ["seljuk"]},
                                         {"attackers": ["antioch"], "defenders": ["fatimids"]}]


def _refused(fn, *args, says=""):
    try:
        fn(*args)
    except ValueError as e:
        assert says in str(e), str(e)
        return True
    raise AssertionError(f"accepted: {args}")


def test_the_attacker_pairs_off_by_the_rules():
    gv = {}
    B.open_battle(gv, "Edessa", ["jerusalem", "antioch", "byzantium", "artoquids"], ["seljuk", "fatimids"], False)
    one = lambda a, d: {"attackers": a, "defenders": d}
    assert _refused(B.set_pairs, gv, "seljuk", [one(["jerusalem"], ["seljuk"])], says="attacker pairs off")
    # three against one and one against one: all at 2:1 before 3:1
    assert _refused(B.set_pairs, gv, "jerusalem", [one(["jerusalem", "antioch", "byzantium"], ["seljuk"]),
                                                   one(["artoquids"], ["fatimids"])], says="before going to 3:1")
    assert _refused(B.set_pairs, gv, "jerusalem", [one(["jerusalem", "antioch"], ["seljuk"])], says="exactly one pair")
    assert _refused(B.set_pairs, gv, "jerusalem", [one(["jerusalem", "antioch"], ["seljuk", "fatimids"]),
                                                   one(["byzantium", "artoquids"], [])], says="one stack against")
    lines = B.set_pairs(gv, "antioch", [one(["jerusalem", "artoquids"], ["fatimids"]), one(["antioch", "byzantium"], ["seljuk"])])
    assert "Jerusalem + Artoquids against Fatimids" in lines[0]
    gv2 = {}
    B.open_battle(gv2, "Acre", ["jerusalem", "antioch"], ["seljuk", "fatimids"], False)
    # two against two: 1:1, not one 2:1 and an idle stack
    assert _refused(B.set_pairs, gv2, "jerusalem", [one(["jerusalem", "antioch"], ["seljuk"]), one([], ["fatimids"])])
    assert _refused(B.set_pairs, gv2, "jerusalem", [one(["jerusalem"], ["seljuk", "fatimids"]), one(["antioch"], [])])
    B.set_pairs(gv2, "jerusalem", [one(["jerusalem"], ["fatimids"]), one(["antioch"], ["seljuk"])])
    B.pick(gv2, "jerusalem", "VS", 1, "", "", ["jerusalem", "antioch", "seljuk", "fatimids"])
    assert _refused(B.set_pairs, gv2, "jerusalem", [one(["jerusalem"], ["seljuk"]), one(["antioch"], ["fatimids"])],
                    says="before any tactic")


def test_each_pair_fights_on_its_own():
    gv = {}
    seated = ["jerusalem", "antioch", "seljuk", "fatimids"]
    B.open_battle(gv, "Acre", ["jerusalem", "antioch"], ["seljuk", "fatimids"], False)
    B.set_pairs(gv, "jerusalem", [{"attackers": ["jerusalem"], "defenders": ["fatimids"]},
                                  {"attackers": ["antioch"], "defenders": ["seljuk"]}])
    for f in seated:
        _, rec = B.pick(gv, f, "VS", 0, "", "", seated, detail=[{"n": 1, "s": "H"}])
    assert rec["pairs"][0]["defenders"] == ["fatimids"]
    # pair 1: Jerusalem H (rout on its Fatimid opponent), Fatimids blank;
    # pair 2: Antioch blank, Seljuks sword (a Heavy unit's shatter on Antioch)
    lines, res = B.resolve(gv, _fixed([8, 3, 3, 1]))
    g1, g2 = res["groups"]
    assert g1["sides"]["defenders"]["suffered"]["routs"] == 1 and g1["sides"]["attackers"]["inflicted"] == 1
    assert g2["sides"]["defenders"]["suffered"] == {"routs": 0, "shatters": 0, "cancelled": 0, "downgraded": 0, "excess": 0}
    assert g2["sides"]["attackers"]["suffered"]["shatters"] == 1
    assert "sides" not in res and "Jerusalem against Fatimids:" in lines
    assert "Fatimids: 1 rout(s) to take" in " ".join(lines)


def test_two_stacks_against_one_pool_their_damage():
    gv = {}
    seated = ["jerusalem", "antioch", "seljuk"]
    B.open_battle(gv, "Dorylaeum", ["jerusalem", "antioch"], ["seljuk"], False)
    B.pick(gv, "jerusalem", "VS", 0, "", "", seated, detail=[{"n": 1, "s": "H"}])
    B.pick(gv, "antioch", "VS", 0, "", "", seated, detail=[{"n": 1, "s": "H"}])
    B.pick(gv, "seljuk", "VS", 0, "", "", seated, detail=[{"n": 1, "s": "M"}])
    # two H routs on the one Seljuk unit: the second becomes a shatter; the
    # Seljuk M rout falls on the pair, for its two players to share
    lines, res = B.resolve(gv, _fixed([8, 8, 10]))
    s = res["sides"]
    assert s["defenders"]["suffered"] == {"routs": 1, "shatters": 1, "cancelled": 0, "downgraded": 0, "excess": 1}
    assert s["attackers"]["suffered"]["routs"] == 1 and s["attackers"]["committed"] == 2


def test_a_fighting_retreat_stops_only_its_pair():
    gv = {}
    seated = ["jerusalem", "antioch", "seljuk", "fatimids"]
    B.open_battle(gv, "Acre", ["jerusalem", "antioch"], ["seljuk", "fatimids"], False)
    B.pick(gv, "jerusalem", "FD", 0, "", "", seated, detail=[{"n": 2, "s": "P"}])
    B.pick(gv, "seljuk", "FR", 0, "", "", seated, detail=[{"n": 1, "s": "M"}])
    B.pick(gv, "antioch", "VS", 0, "", "", seated, detail=[{"n": 1, "s": "H"}])
    B.pick(gv, "fatimids", "VS", 0, "", "", seated, detail=[{"n": 1, "s": "H"}])
    lines, res = B.resolve(gv, _fixed([8, 3]))
    assert res["groups"][0]["stopped"] == "seljuk" and "stopped" not in res
    assert res["groups"][1]["sides"]["defenders"]["suffered"]["routs"] == 1
    assert set(res["powers"]) == {"antioch", "fatimids"}


def test_pairing_off_through_the_route(new_game, db, player_api):
    g = new_game("cos")
    gid = g["id"]
    jer, ant, sel = player_api("p1"), player_api("p2"), player_api("p6")
    bt = lambda api, f, **b: api("POST", f"/games/{gid}/cos/battle", params={"faction": f}, json=b)
    bt(jer, "jerusalem", action="open", where="Acre", attackers=["jerusalem", "antioch"], defenders=["seljuk", "fatimids"])
    pairs = [{"attackers": ["jerusalem"], "defenders": ["fatimids"]}, {"attackers": ["antioch"], "defenders": ["seljuk"]}]
    r = sel("POST", f"/games/{gid}/cos/battle", params={"faction": "seljuk"}, json={"action": "pair", "pairs": pairs}, ok=False)
    assert r.status_code == 400 and "attacker" in r.json()["detail"]
    r = bt(ant, "antioch", action="pair", pairs=pairs).json()
    assert r["battle"]["pairs"] == pairs
    db.expire_all()
    log = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="cos_battle_pairs").one()
    assert log.action_data["faction"] == "antioch" and log.action_data["pairs"] == pairs


def test_a_minor_in_battle_is_managed_and_the_boxes_are_kept(new_game, db, player_api):
    """Daniel Hartsig, 18 Dec 2026: any faction may be attacker or defender (a power
    with no player is managed by a player's power, who picks its tactic); and the
    reserve, routed and pursuing boxes are kept per stack."""
    g = new_game("cos")
    gid = g["id"]
    jer, sel, ant = player_api("p1"), player_api("p6"), player_api("p2")
    bt = lambda api, f, **b: api("POST", f"/games/{gid}/cos/battle", params={"faction": f}, json=b)
    no = lambda api, f, **b: api("POST", f"/games/{gid}/cos/battle", params={"faction": f}, json=b, ok=False)
    r = bt(jer, "jerusalem", action="open", where="Banias", attackers=["jerusalem", "tripoli"],
           defenders=["damascus"], managers={"damascus": "seljuk"}).json()
    b = r["battle"]
    assert b["attackers"] == ["jerusalem", "tripoli"] and b["defenders"] == ["damascus"]
    assert b["managers"] == {"tripoli": "jerusalem", "damascus": "seljuk"}
    # only its manager picks for Damascus; Antioch has nothing to do with it
    assert no(ant, "antioch", action="pick", power="damascus", tactic="FD", units=3).status_code == 403
    bt(jer, "jerusalem", action="pick", tactic="FD", units=4)
    r = bt(jer, "jerusalem", action="pick", power="tripoli", tactic="VS", units=2).json()
    assert r["revealed"] is None and set(r["battle"]["picks_in"]) == {"jerusalem", "tripoli"}
    assert sel("GET", f"/games/{gid}/cos/battle/mine", params={"faction": "seljuk", "power": "damascus"}).json()["pick"] is None
    r = bt(sel, "seljuk", action="pick", power="damascus", tactic="FR", units=3).json()
    assert r["revealed"] and set(r["revealed"]["picks"]) == {"jerusalem", "tripoli", "damascus"}
    # the boxes: public, by the stack's player
    r = bt(sel, "seljuk", action="boxes", power="damascus", boxes={"reserve": 2, "routed": 1, "pursuing": 0}).json()
    assert r["battle"]["boxes"]["damascus"] == {"reserve": 2, "routed": 1, "pursuing": 0, "note": ""}
    assert no(ant, "antioch", action="boxes", power="damascus", boxes={"reserve": 1}).status_code == 403
    assert no(jer, "jerusalem", action="boxes", boxes={"reserve": -1}).status_code == 400
    db.expire_all()
    log = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="cos_battle_boxes").one()
    assert log.action_data["faction"] == "damascus" and log.action_data["reserve"] == 2

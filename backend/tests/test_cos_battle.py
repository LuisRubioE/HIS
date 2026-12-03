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

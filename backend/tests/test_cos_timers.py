"""Castles of Sand: the timers of the cards in Ongoing Events (games/cos/timers.py)."""
from app.castle import models as cm
from app.castle.games.cos import timers as T


def test_the_printed_timer_and_the_tick():
    assert T.printed("Place this card with a 6 turn timer in Ongoing Events.") == 6
    assert T.printed("Assign this card and a 2 turn timer to that Noble.") == 2
    assert T.printed("No timer here.") is None
    gv = {}
    T.set_timer(gv, 5, "Off-board War", 2)
    T.set_timer(gv, 6, "Extreme Weather", 1)
    T.set_timer(gv, 7, "Gone", 3)
    lines = T.tick(gv, [5, 6])               # 7 is no longer in play
    assert gv[T.KEY] == {"5": {"left": 1, "name": "Off-board War"}, "6": {"left": 0, "name": "Extreme Weather"}}
    assert any("Extreme Weather" in l and "run out" in l for l in lines)
    T.tick(gv, [5, 6])
    assert gv[T.KEY]["5"]["left"] == 0 and gv[T.KEY]["6"]["left"] == 0      # stays at 0 till discarded
    T.set_timer(gv, 5, "Off-board War", 6)
    T.tick(gv, [5, 6], times=6)              # a short Pass Time
    assert gv[T.KEY]["5"]["left"] == 0
    assert T.set_timer(gv, 6, "Extreme Weather", None) and "6" not in gv[T.KEY]
    assert len(T.remove_all(gv)) == 1 and gv[T.KEY] == {}


def test_the_timer_route_and_the_interim(new_game, db, player_api):
    g = new_game("cos")
    gid = g["id"]
    game = db.get(cm.CastleGame, gid)
    inst = db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, state="in_play").first()
    api = player_api("p1")
    r = api("POST", f"/games/{gid}/cos/timer", params={"faction": "jerusalem"}, json={"instance_id": inst.id, "left": 3})
    assert r.json()["timers"][str(inst.id)]["left"] == 3
    hand = db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, state="in_hand").first()
    assert api("POST", f"/games/{gid}/cos/timer", params={"faction": "jerusalem"},
               json={"instance_id": hand.id, "left": 3}, ok=False).status_code == 400
    assert api("POST", f"/games/{gid}/cos/timer", params={"faction": "jerusalem"},
               json={"instance_id": inst.id, "left": 99}, ok=False).status_code == 400
    db.expire_all()
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="cos_timer").count() == 1

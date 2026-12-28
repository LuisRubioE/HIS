"""TM: the players say Ready when they have negotiated, and the announcements wait
for every player but one (games/tm/negotiation.py); the moderator's clocks count
how long the table waits for each faction (castle/waits.py)."""
from datetime import datetime, timedelta, timezone

from app.castle import models as cm
from app.castle import waits

BASE = "/games/{}/diplomacy"
SEATS = {"muslim": "p1", "portugal": "p2", "spain": "p3", "france": "p4"}


def _turn2(db, gid):
    game = db.get(cm.CastleGame, gid)
    game.current_turn = 2
    db.commit()


def _open_waits(db, gid):
    db.expire_all()
    return sorted(w.faction for w in db.query(cm.CastleWait).filter_by(game_id=gid, ended_at=None))


def test_the_announcements_wait_until_all_but_one_are_ready(new_game, admin_api, player_api, db):
    gid = new_game("tm")["id"]
    _turn2(db, gid)
    b = BASE.format(gid)
    p1 = player_api("p1")
    r = p1("POST", f"{b}/end-round", ok=False)
    assert r.status_code == 409 and "0 of 3" in r.json()["detail"]
    assert player_api("p2")("POST", f"{b}/ready", json={"faction": "muslim"}, ok=False).status_code == 403
    player_api("p2")("POST", f"{b}/ready", json={"faction": "portugal"})
    out = player_api("p3")("POST", f"{b}/ready", json={"faction": "spain"}).json()
    assert out["ready"] == ["portugal", "spain"] and not out["over"]
    w = admin_api("GET", f"/games/{gid}/tm/waiting").json()
    assert w["phase"] == "Diplomacy" and w["who"] == ["muslim", "france"] and "2 of 3" in w["what"]
    player_api("p3")("POST", f"{b}/ready", json={"faction": "spain", "ready": False})     # taken back
    player_api("p3")("POST", f"{b}/ready", json={"faction": "spain"})
    out = player_api("p4")("POST", f"{b}/ready", json={"faction": "france"}).json()
    assert out["over"]                                           # every player but the Muslim: over
    w = admin_api("GET", f"/games/{gid}/tm/waiting").json()
    assert w["who"] == ["muslim"] and "announcements" in w["what"]
    p1("POST", f"{b}/end-round")
    assert player_api("p2")("POST", f"{b}/ready", json={"faction": "portugal"}, ok=False).status_code == 409
    kinds = [e.action_type for e in db.query(cm.CastleActionLog).filter_by(game_id=gid).order_by(cm.CastleActionLog.id)]
    assert kinds.count("tm_negotiation_ready") == 5 and kinds.count("tm_negotiation_over") == 1


def test_the_moderator_is_never_held_and_can_end_or_switch_it_off(new_game, admin_api, player_api, db):
    gid = new_game("tm")["id"]
    _turn2(db, gid)
    b = BASE.format(gid)
    admin_api("POST", f"{b}/end-round", params={"faction": "muslim"})          # acting for the Muslim
    admin_api("POST", f"{b}/negotiation", json={"end": True})
    player_api("p2")("POST", f"{b}/end-round")
    out = admin_api("POST", f"{b}/negotiation", json={"on": False}).json()
    assert out["enabled"] is False
    assert player_api("p2")("POST", f"{b}/negotiation", json={"end": True}, ok=False).status_code == 403


def test_an_older_game_without_the_setting_is_not_held(new_game, player_api, db):
    gid = new_game("tm")["id"]
    game = db.get(cm.CastleGame, gid)
    gv = dict(game.game_variables)
    gv.pop("tm_negotiation_gate")
    game.game_variables = gv
    game.current_turn = 2
    db.commit()
    player_api("p1")("POST", f"{BASE.format(gid)}/end-round")


def test_the_clocks_follow_whom_the_table_waits_for(new_game, admin_api, player_api, db):
    gid = new_game("tm")["id"]
    _turn2(db, gid)
    b = BASE.format(gid)
    player_api("p2")("POST", f"{b}/ready", json={"faction": "portugal"})
    assert _open_waits(db, gid) == ["france", "muslim", "spain"]
    player_api("p3")("POST", f"{b}/ready", json={"faction": "spain"})
    player_api("p4")("POST", f"{b}/ready", json={"faction": "france"})
    assert _open_waits(db, gid) == ["muslim"]                                  # the announcements: his turn
    # an hour on the Muslim's clock
    w = db.query(cm.CastleWait).filter_by(game_id=gid, faction="muslim", ended_at=None).one()
    w.started_at = datetime.now(timezone.utc) - timedelta(hours=1)
    db.commit()
    player_api("p1")("POST", f"{b}/end-round")
    assert _open_waits(db, gid) == ["portugal"]
    c = admin_api("GET", f"/games/{gid}/moderator/clocks").json()
    tot = {t["faction"]: t for t in c["totals"]}
    assert tot["muslim"]["total"] >= 3600 and tot["muslim"]["count"] == 1
    assert c["last"]["faction"] == "muslim" and c["last"]["seconds"] >= 3600
    assert [x["faction"] for x in c["current"]] == ["portugal"]
    assert player_api("p1")("GET", f"/games/{gid}/moderator/clocks", ok=False).status_code == 403


def test_the_clocks_never_change_the_game(new_game, player_api, db, monkeypatch):
    """A failing clock is forgotten, and reading whom the table waits for writes nothing."""
    gid = new_game("tm")["id"]
    _turn2(db, gid)
    from app.castle.fingerprint import state_fingerprint
    player_api("p2")("POST", f"{BASE.format(gid)}/ready", json={"faction": "portugal"})
    db.expire_all()
    last = db.query(cm.CastleCommand).filter_by(game_id=gid).order_by(cm.CastleCommand.seq.desc()).first()
    assert state_fingerprint(db, db.get(cm.CastleGame, gid))[0] == last.hash_after   # nothing written after the record
    monkeypatch.setattr(waits, "update", lambda *a, **k: 1 / 0)
    out = player_api("p3")("POST", f"{BASE.format(gid)}/ready", json={"faction": "spain"}).json()
    assert out["ready"] == ["portugal", "spain"]


def test_clocks_switched_off(new_game, player_api, db, monkeypatch):
    monkeypatch.setenv("CASTLE_CLOCKS", "off")
    gid = new_game("tm")["id"]
    _turn2(db, gid)
    player_api("p2")("POST", f"{BASE.format(gid)}/ready", json={"faction": "portugal"})
    assert _open_waits(db, gid) == []

"""The live channel (castle/live.py): a commit that writes a game tells its open
pages; a rollback tells no one; the stream pings and carries the news across
threads; only a ticket for this user and this game opens it."""
import asyncio
import threading
from datetime import datetime, timezone

from app.castle import live
from app.castle import models as cm


def _record(monkeypatch):
    seen = []
    monkeypatch.setattr(live, "publish", lambda gid: seen.append(gid))
    return seen


def test_a_commit_that_writes_a_game_tells_its_pages(new_game, admin_api, monkeypatch):
    gid = new_game("tm")["id"]
    seen = _record(monkeypatch)
    admin_api("PATCH", f"/games/{gid}/variables", params={"faction": "moderator"},
              json={"game_variables": {"note_x": 1}})
    assert gid in seen


def test_a_rollback_tells_no_one_and_a_later_commit_only_its_own(db, new_game, monkeypatch):
    gid = new_game("tm")["id"]
    other = new_game("ie")["id"]
    seen = _record(monkeypatch)
    game = db.get(cm.CastleGame, gid)
    game.game_variables = {**(game.game_variables or {}), "note_y": 1}
    db.flush()
    db.rollback()
    assert seen == []
    g2 = db.get(cm.CastleGame, other)
    g2.game_variables = {**(g2.game_variables or {}), "note_y": 2}
    db.commit()
    assert seen == [other]


def test_a_savepoint_rolled_back_keeps_the_outer_news(db, new_game, monkeypatch):
    gid = new_game("tm")["id"]
    seen = _record(monkeypatch)
    game = db.get(cm.CastleGame, gid)
    game.game_variables = {**(game.game_variables or {}), "note_z": 1}
    db.flush()
    sp = db.begin_nested()
    db.add(cm.CastleWait(game_id=gid, faction="spain", phase="Action", what="probe", turn=1,
                         started_at=datetime.now(timezone.utc)))
    db.flush()
    sp.rollback()
    db.commit()
    assert seen == [gid]


def test_the_stream_pings_and_carries_news_from_another_thread():
    async def run():
        gen = live.stream(4242, lambda: _false())
        first = [await gen.__anext__(), await gen.__anext__()]
        assert first[0].startswith("retry:") and first[1] == live.PING
        assert live.subscriber_count(4242) == 1
        t = threading.Thread(target=live.publish, args=(4242,))
        t.start()
        t.join()
        msg = await asyncio.wait_for(gen.__anext__(), 2)
        assert '"id": 4242' in msg and msg.startswith("data:")
        await gen.aclose()
        assert live.subscriber_count(4242) == 0

    async def _false():
        return False
    asyncio.run(run())


def test_only_a_ticket_for_this_user_and_game_opens_it(new_game, admin_api, player_api, users):
    gid = new_game("tm")["id"]
    t = player_api("p1")("POST", f"/games/{gid}/live-ticket").json()
    assert t["enabled"] is True
    assert live.check_ticket(t["ticket"], gid) is not None
    assert live.check_ticket(t["ticket"], gid + 1) is None              # another game
    assert live.check_ticket(users["p1"]["token"], gid) is None              # a session token is no ticket
    assert live.check_ticket("nonsense", gid) is None
    r = admin_api("GET", f"/games/{gid}/live", params={"ticket": "nonsense"}, ok=False)
    assert r.status_code == 401


def test_a_ticket_can_never_serve_as_a_session(new_game, player_api, client):
    gid = new_game("tm")["id"]
    ticket = player_api("p1")("POST", f"/games/{gid}/live-ticket").json()["ticket"]
    r = client.get(f"/api/castle/games/{gid}", headers={"Authorization": f"Bearer {ticket}"})
    assert r.status_code == 401


def test_switched_off(new_game, admin_api, monkeypatch):
    gid = new_game("tm")["id"]
    monkeypatch.setenv("CASTLE_LIVE", "off")
    assert admin_api("POST", f"/games/{gid}/live-ticket").json()["enabled"] is False
    assert admin_api("GET", f"/games/{gid}/live", params={"ticket": "x"}, ok=False).status_code == 404

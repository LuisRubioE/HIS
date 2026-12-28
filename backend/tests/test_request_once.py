"""castle/once.py: a write the browser sends twice by itself (the connection cut before the answer) is
done once, and the second copy gets the first one's answer. Fourth audit of TM, PAGEC-A1; every game."""
import threading
import time

import pytest

from app.castle import models as cm, once
from tests.test_tm_audit3_a import T
from tests.test_tm_audit_move import _u

GAME_TYPES = ("vq", "tm", "pip", "ie")


def _lines(db, gid, text):
    db.expire_all()
    return [a for a in db.query(cm.CastleActionLog).filter_by(game_id=gid).order_by(cm.CastleActionLog.id) if text in str(a.action_data)]


def _cmds(db, gid):
    db.expire_all()
    return db.query(cm.CastleCommand).filter_by(game_id=gid).count()


@pytest.mark.parametrize("code", GAME_TYPES)
def test_the_second_copy_gets_the_first_answer(new_game, admin_api, db, code):
    gid = new_game(code)["id"]
    say = lambda rid: admin_api("POST", f"/games/{gid}/message", json={"message": "hello there", "faction": "moderator"}, request_id=rid)
    a, b = say("one"), say("one")
    assert (a.status_code, a.json()) == (b.status_code, b.json())
    assert len(_lines(db, gid, "hello there")) == 1
    say("two")                                      # a second click has its own id
    assert len(_lines(db, gid, "hello there")) == 2


def test_without_the_header_nothing_changes(new_game, admin_api, db):
    gid = new_game("tm")["id"]
    for _ in range(2):
        admin_api("POST", f"/games/{gid}/message", json={"message": "again", "faction": "moderator"})
    assert len(_lines(db, gid, "again")) == 2


def test_tm_one_move_one_recruit(new_game, admin_api, player_api, db):
    g = T(new_game, admin_api, player_api, db, {"tm_map_units": _u("paris", "france", 4), "tm_leaders": [], "tm_naval_units": []},
          who="france", cp=5)
    move = {"from": "paris", "to": "orleans", "picks": [{"cls": "france|inf|R", "n": 1}]}
    send = lambda rid: player_api("p4")("POST", f"/games/{g.gid}/tm/move", json=move, params={"faction": "france"},
                                        request_id=rid, ok=False)
    before = g.units("paris", "france"), g.spent()
    a = send("m1")
    assert a.status_code == 200, a.text
    after, n = (g.units("paris", "france"), g.units("orleans", "france"), g.spent()), _cmds(db, g.gid)
    assert after[0] == before[0] - 1
    b = send("m1")
    assert b.status_code == 200 and b.json() == a.json()
    assert (g.units("paris", "france"), g.units("orleans", "france"), g.spent()) == after and _cmds(db, g.gid) == n


def test_a_refused_request_may_be_sent_again(new_game, admin_api, db):
    gid = new_game("tm")["id"]
    for _ in range(2):
        r = admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"papacy_ally": "nobody"}}, request_id="bad", ok=False)
        assert r.status_code == 400
    assert db.query(cm.CastleRequestAnswer).filter_by(game_id=gid).count() == 0


def test_the_answer_is_only_for_who_asked(new_game, admin_api, player_api, db):
    gid = new_game("tm")["id"]
    body = {"message": "mine", "faction": "moderator"}
    admin_api("POST", f"/games/{gid}/message", json=body, request_id="x")
    r = player_api("p2")("POST", f"/games/{gid}/message", json=body, request_id="x", ok=False)
    assert r.status_code >= 400 or len(_lines(db, gid, "mine")) == 2      # their own request, on its own merits


def test_the_second_waits_for_the_answer_of_the_first(new_game, admin_api, db, monkeypatch):
    gid = new_game("tm")["id"]
    keep, done = once._keep, threading.Event()

    def slow(*a):
        done.set()
        time.sleep(0.6)
        keep(*a)
    monkeypatch.setattr(once, "_keep", slow)
    got = {}
    say = lambda k: got.__setitem__(k, admin_api("POST", f"/games/{gid}/message", json={"message": "slow", "faction": "moderator"},
                                                 request_id="s", ok=False))
    t = threading.Thread(target=say, args=("a",))
    t.start()
    assert done.wait(10)                            # committed, its answer not kept yet
    say("b")
    t.join()
    assert got["a"].status_code == got["b"].status_code < 300 and got["a"].json() == got["b"].json()
    assert len(_lines(db, gid, "slow")) == 1


def test_an_answer_that_never_came(new_game, admin_api, db, monkeypatch):
    """The server stopped between the action and its answer: not again, and the page is told."""
    gid = new_game("tm")["id"]
    monkeypatch.setattr(once, "_keep", lambda *a: None)
    monkeypatch.setattr(once, "WAIT_SECONDS", 0.1)
    say = lambda: admin_api("POST", f"/games/{gid}/message", json={"message": "lost", "faction": "moderator"}, request_id="l", ok=False)
    assert say().status_code < 300
    r = say()
    assert r.status_code == 409 and r.json()["code"] == "already_done"
    assert len(_lines(db, gid, "lost")) == 1


def test_old_answers_go(new_game, admin_api, db):
    from datetime import timedelta
    gid = new_game("tm")["id"]
    say = lambda rid: admin_api("POST", f"/games/{gid}/message", json={"message": "x", "faction": "moderator"}, request_id=rid)
    say("old")
    row = db.query(cm.CastleRequestAnswer).filter_by(game_id=gid).one()
    row.created_at -= once.KEEP + timedelta(hours=1)
    db.commit()
    say("new")
    db.expire_all()
    assert db.query(cm.CastleRequestAnswer).filter_by(game_id=gid).count() == 1


def test_the_migration_twice():
    import importlib.util
    import os
    import sqlalchemy as sa
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    path = os.path.join(os.path.dirname(__file__), "..", "migrations", "versions", "0016_castle_request_answers.py")
    spec = importlib.util.spec_from_file_location("m0016", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    eng = sa.create_engine("sqlite://")
    with eng.begin() as conn:
        conn.execute(sa.text("CREATE TABLE castle_games (id INTEGER PRIMARY KEY)"))
        with Operations.context(MigrationContext.configure(conn)):
            mod.upgrade()
            mod.upgrade()
            assert {c["name"] for c in sa.inspect(conn).get_columns(mod.TABLE)} == set(cm.CastleRequestAnswer.__table__.columns.keys())
            mod.downgrade()
            assert not sa.inspect(conn).has_table(mod.TABLE)

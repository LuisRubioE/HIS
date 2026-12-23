"""Test setup: a throwaway database, the app, users and a card catalog.

SQLite by default. To run against Postgres (row locks, JSONB, savepoints as in
production): CASTLE_TEST_DATABASE_URL=postgresql://user:pass@host/db pytest
(the database is wiped first).
"""
import os
import tempfile

import pytest

_URL = os.environ.get("CASTLE_TEST_DATABASE_URL") or f"sqlite:///{tempfile.mkdtemp()}/castle_test.db"
os.environ["DATABASE_URL"] = _URL
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ.setdefault("ENVIRONMENT", "test")
os.environ["CASTLE_COMMANDS"] = "record"

from app.database import Base, SessionLocal, engine  # noqa: E402
from app import models as his_models  # noqa: E402
from app.castle import models as cm  # noqa: E402

if engine.dialect.name == "postgresql":
    Base.metadata.drop_all(bind=engine)
# The app's start-up migration expects the base tables to exist (as in
# production); create them first, then let it run.
Base.metadata.create_all(bind=engine)

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app.auth import create_access_token, hash_password  # noqa: E402

from tests.seeding import FACTIONS, PREFIX, game_players, seed_catalog, seed_users  # noqa: E402,F401

_seed_catalog = seed_catalog     # the old name


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def users(client):
    db = SessionLocal()
    try:
        return seed_users(db)
    finally:
        db.close()


class Api:
    def __init__(self, client, token):
        self.c, self.h = client, {"Authorization": f"Bearer {token}"}

    def __call__(self, method, path, json=None, params=None, request_id=None, ok=True):
        h = dict(self.h)
        if request_id:
            h["X-Castle-Request-Id"] = request_id
        r = self.c.request(method, f"/api/castle{path}", json=json, params=params, headers=h)
        if ok:
            assert r.status_code < 300, (r.status_code, r.text[:500])
        return r


@pytest.fixture(scope="session")
def admin_api(client, users):
    return Api(client, users["admin"]["token"])


@pytest.fixture(scope="session")
def player_api(client, users):
    return lambda name: Api(client, users[name]["token"])


_counter = {"n": 0}


@pytest.fixture
def new_game(admin_api, users):
    """Create a game of the given type, the admin as moderator, p1.. as players."""
    def make(code, moderator=True, ie_ready_gate=False):
        _counter["n"] += 1
        players = game_players(code, users, moderator)
        r = admin_api("POST", "/games", json={"game_type_code": code, "name": f"{code} test {_counter['n']}",
                                              "players": players})
        if code == "ie" and not ie_ready_gate:
            # IE's Diplomacy Ready gate (games/ie/negotiation.py) is on in a new game with the
            # sequence; the tests that end the Diplomacy rounds directly have it off (its own
            # tests ask for it: tests/test_ie_diplomacy_clock.py, the audit bot plays it)
            _ie_gate_off(r.json()["id"])
        return r.json()
    return make


def _ie_gate_off(gid):
    from sqlalchemy.orm.attributes import flag_modified
    from app.castle.games.ie import negotiation as _neg
    s = SessionLocal()
    try:
        g = s.get(cm.CastleGame, gid)
        gv = dict(g.game_variables or {})
        if _neg.SETTING in gv:
            gv[_neg.SETTING] = False
            g.game_variables = gv
            flag_modified(g, "game_variables")
            s.commit()
    finally:
        s.close()


@pytest.fixture
def db():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


def tm_headlines_over(db, gid, turn=None):
    """TM: this turn's Headline Phase over, so the Action Phase may begin (no impulse
    card is played before the Headlines; the moderator, 17 Dec 2026)."""
    from app.castle import models as cm
    game = db.get(cm.CastleGame, gid)
    t = turn or game.current_turn or 1
    hp = db.query(cm.CastleHeadlinesPhase).filter_by(game_id=gid, turn_number=t).first()
    if hp is None:
        hp = cm.CastleHeadlinesPhase(game_id=gid, turn_number=t, status="completed", current_rank=0, extra_state={})
        db.add(hp)
    else:
        hp.status = "completed"
    db.commit()

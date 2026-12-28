"""Test setup: a throwaway database, the app, users and a card catalog.

SQLite by default. To run against Postgres (row locks, JSONB, savepoints as in
production): CASTLE_TEST_DATABASE_URL=postgresql://user:pass@host/db pytest
(the database is wiped first).
"""
import atexit
import os
import shutil
import tempfile

import pytest

# every temporary file of the run, the replays' and their processes' too, in one folder that goes when it ends
_DIR = os.environ["TMPDIR"] = tempfile.tempdir = tempfile.mkdtemp(prefix="castle-tests-")
atexit.register(shutil.rmtree, _DIR, ignore_errors=True)
_URL = os.environ.get("CASTLE_TEST_DATABASE_URL") or f"sqlite:///{_DIR}/castle_test.db"
os.environ["DATABASE_URL"] = _URL
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ.setdefault("ENVIRONMENT", "test")
os.environ["CASTLE_COMMANDS"] = "record"
os.environ["CASTLE_PUSH"] = "inline"            # castle/push_queue.py: at the commit, no waiting
os.environ["CASTLE_REMINDERS"] = "off"          # castle/reminders.py: its own tests call it
os.environ["CASTLE_IE_READY_GATE"] = "off"      # see new_game below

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

from tests.seeding import FACTIONS, IE_WARN, PREFIX, game_players, seed_catalog, seed_users  # noqa: E402,F401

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


# A new IE game stores its rule groups in "enforce" since 23 Dec 2026 (sequence.NEW_RULES). The test
# modules written for the earlier "warn" start, which switch "enforce" on themselves where they test
# it, say IE_RULES = IE_WARN: their games are put back in "warn" by the moderator's switch right after
# being created (a recorded command, as a moderator would). tests/test_ie_enforce_defaults.py tests
# the new start itself. (IE_WARN: tests/seeding.py)


@pytest.fixture
def new_game(admin_api, users, request):
    """Create a game of the given type, the admin as moderator, p1.. as players."""
    ie_rules = getattr(request.module, "IE_RULES", None)

    def make(code, moderator=True, ie_ready_gate=False):
        _counter["n"] += 1
        players = game_players(code, users, moderator)
        # IE's Diplomacy Ready gate (games/ie/negotiation.py) is on in a new game with the
        # sequence; the tests that end the Diplomacy rounds directly have it off (its own tests
        # ask for it: tests/test_ie_diplomacy_clock.py)
        os.environ["CASTLE_IE_READY_GATE"] = "on" if ie_ready_gate else "off"
        try:
            r = admin_api("POST", "/games", json={"game_type_code": code, "name": f"{code} test {_counter['n']}",
                                                  "players": players})
        finally:
            os.environ["CASTLE_IE_READY_GATE"] = "off"
        g = r.json()
        if code == "ie" and ie_rules and moderator:
            if admin_api("POST", f"/games/{g['id']}/ie/seq/switch", json={"rules": ie_rules},
                         ok=False).status_code < 300:
                g = admin_api("GET", f"/games/{g['id']}").json()
        return g
    return make


@pytest.fixture
def db():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture(autouse=True)
def _tm_catalogue_of_its_own(users):
    """The database is one for the whole run: a TM card a test adds to the catalogue (its text, its deck)
    would be dealt in the games of the tests after it. It leaves the catalogue with the test."""
    s = SessionLocal()
    try:
        had = {i for i, in s.query(cm.CastleCard.id).filter_by(game_type_code="tm")}
        yield
        s.rollback()
        for c in s.query(cm.CastleCard).filter_by(game_type_code="tm"):
            if c.id not in had:
                c.game_type_code = "tm-test"
        s.commit()
    finally:
        s.close()


@pytest.fixture(autouse=True)
def _ie_catalogue_as_it_was(users, request):
    """The same for IE: a card of the seed a test turns into another (the Great War's ids are National Goals
    in the seed) is again what it was for the tests after it."""
    if not request.module.__name__.split(".")[-1].startswith("test_ie"):
        yield
        return
    cols = [c.key for c in cm.CastleCard.__table__.columns if c.key != "id"]
    s = SessionLocal()
    try:
        had = {c.id: {k: getattr(c, k) for k in cols} for c in s.query(cm.CastleCard).filter_by(game_type_code="ie")}
        s.rollback()
        yield
        s.rollback()
        for c in s.query(cm.CastleCard).filter(cm.CastleCard.id.in_(list(had))):
            for k, v in had[c.id].items():
                if getattr(c, k) != v:
                    setattr(c, k, v)
        s.commit()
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

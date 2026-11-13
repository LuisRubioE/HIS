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

FACTIONS = {
    "vq": ["ottoman", "spain", "england", "france", "hre", "protestant"],
    "tm": ["muslim", "portugal", "spain", "france"],
    "pip": ["seljuk", "byzantium", "hre", "normandy", "papacy"],
    "ie": ["germany", "uk", "france", "austria", "russia", "ottoman"],
}
PREFIX = {"vq": "VQ", "tm": "TM", "pip": "PIP", "ie": "IE"}


def _seed_catalog(db):
    """A small synthetic catalog per game: 40 main-deck cards (ids 500+, clear
    of the cards the engine special-cases) and one home card per faction."""
    for code, factions in FACTIONS.items():
        p = PREFIX[code]
        for i in range(40):
            db.add(cm.CastleCard(game_type_code=code, card_natural_id=f"{p}-{500 + i}", name=f"{p} card {i}",
                                 card_type="event", deck_type="main", ops_value=1 + i % 4))
        for j, f in enumerate(factions):
            db.add(cm.CastleCard(game_type_code=code, card_natural_id=f"{p}-{900 + j}", name=f"{f} home",
                                 card_type="home", deck_type="main", ops_value=3, is_home_card=True,
                                 home_card_faction=f))
            if code == "vq" and j == 0:    # VQ's treasures deck (Spain's and Portugal's boards)
                for k in range(12):
                    db.add(cm.CastleCard(game_type_code="vq", card_natural_id=f"VQ-{700 + k}",
                                         name=f"treasure {k}", card_type="treasure", deck_type="treasures",
                                         ops_value=1))
            if code == "ie":    # each power's private National Goals deck
                for k in range(10):
                    db.add(cm.CastleCard(game_type_code="ie", card_natural_id=f"IE-{300 + j * 10 + k}",
                                         name=f"{f} goal {k}", card_type="event", deck_type="ng",
                                         ops_value=0, home_card_faction=f))
    db.commit()


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def users(client):
    db = SessionLocal()
    try:
        out = {}
        for i, name in enumerate(["admin"] + [f"p{k}" for k in range(1, 8)]):
            u = his_models.User(first_name=name, last_name="Test", email=f"{name}@castle.test",
                                hashed_password=hash_password("x"),
                                role=his_models.UserRole.admin if name == "admin" else his_models.UserRole.player)
            db.add(u)
            db.flush()
            out[name] = {"id": u.id, "token": create_access_token({"sub": u.email, "tv": 0})}
        if not db.query(cm.CastleCard).count():
            _seed_catalog(db)
        db.commit()
        return out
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
    def make(code, moderator=True):
        _counter["n"] += 1
        players = [{"faction": f, "user_id": users[f"p{i + 1}"]["id"]} for i, f in enumerate(FACTIONS[code])]
        if moderator:
            players.append({"faction": "moderator", "user_id": users["admin"]["id"]})
        r = admin_api("POST", "/games", json={"game_type_code": code, "name": f"{code} test {_counter['n']}",
                                              "players": players})
        return r.json()
    return make


@pytest.fixture
def db():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()

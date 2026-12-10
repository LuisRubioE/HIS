#!/usr/bin/env python3
"""Seed a fresh CASTLE database and serve the app, for the browser smoke tests.

    python e2e/castle/serve.py --port 8781 --manifest /tmp/castle-e2e.json

1. A fresh database: a new SQLite file by default, or --database-url (a
   Postgres database is wiped first).
2. The schema (create_all: the app cannot start on an empty database), the
   synthetic card catalog and users of the pytest suite (backend/tests/seeding.py).
3. One game of each type (vq, tm, ie, pip): the admin as moderator, p1.. as players.
4. A JSON manifest for the tests: base URL, users with their tokens, game ids.
5. uvicorn on 127.0.0.1:<port> until killed.

The tokens are signed with SECRET_KEY, which this process sets (default
"castle-e2e-secret") before the app is imported, so server and tokens agree.
"""
import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--port", type=int, default=8781)
    ap.add_argument("--database-url", default=os.environ.get("CASTLE_E2E_DATABASE_URL"),
                    help="default: a new SQLite file in a temporary directory")
    ap.add_argument("--manifest", default=str(ROOT / "e2e" / "castle" / "artifacts" / "manifest.json"))
    ap.add_argument("--seed-only", action="store_true", help="seed and write the manifest, do not serve")
    args = ap.parse_args()

    url = args.database_url or f"sqlite:///{tempfile.mkdtemp(prefix='castle-e2e-')}/castle_e2e.db"
    os.environ["DATABASE_URL"] = url
    os.environ.setdefault("SECRET_KEY", "castle-e2e-secret")
    os.environ.setdefault("ENVIRONMENT", "test")
    os.environ.setdefault("CASTLE_COMMANDS", "record")
    sys.path.insert(0, str(BACKEND))

    from app.database import Base, SessionLocal, engine
    from app import models as _his_models  # noqa: F401  (registers the tables)
    from app.castle import models as _castle_models  # noqa: F401
    if engine.dialect.name == "postgresql":
        Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    from fastapi.testclient import TestClient
    from app.main import app
    from tests.seeding import FACTIONS, game_players, seed_users

    with TestClient(app) as client:          # runs the start-up migrations once
        db = SessionLocal()
        try:
            users = seed_users(db)
        finally:
            db.close()
        auth = {"Authorization": f"Bearer {users['admin']['token']}"}
        games = {}
        for code in ("vq", "tm", "ie", "pip", "cos"):
            r = client.post("/api/castle/games", headers=auth, json={
                "game_type_code": code, "name": f"e2e {code}", "players": game_players(code, users)})
            assert r.status_code == 201, (code, r.status_code, r.text[:500])
            g = r.json()
            games[code] = {"id": g["id"], "factions": FACTIONS[code],
                           # the player who plays the first faction (p1)
                           "player": "p1", "player_faction": FACTIONS[code][0]}

    base = f"http://127.0.0.1:{args.port}"
    manifest = {"base_url": base, "database_url": url.split("@")[-1], "users": users, "games": games}
    Path(args.manifest).parent.mkdir(parents=True, exist_ok=True)
    Path(args.manifest).write_text(json.dumps(manifest, indent=2))
    seeded = ", ".join(f"{c}={g['id']}" for c, g in games.items())
    print(f"castle-e2e: seeded {seeded}; manifest {args.manifest}", flush=True)
    if args.seed_only:
        return

    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()

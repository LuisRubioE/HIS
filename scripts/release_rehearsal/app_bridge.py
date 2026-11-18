"""Runs inside one version of the app (its backend on PYTHONPATH, DATABASE_URL
set by common.run_bridge). Reads a JSON payload on stdin, prints one JSON line.

  tokens       {"users": [{"id", "email", "tv"}]}  -> {"<id>": "<jwt>"}
  derived      {"game_ids": [...]}                  -> {"<gid>": derived_checks.run_all(...)}
  fingerprint  {"game_ids": [...]}                  -> {"<gid>": {"parts": ..., "doc": ...}}
  fixture_base {}                                   -> create the non-CASTLE tables (fixture only)
  fixture_seed {"users": [...]}                     -> users + a synthetic card catalog (fixture only)

The read commands connect read-only (default_transaction_read_only): they
cannot change the copy even by mistake.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def _out(x) -> None:
    sys.stdout.write(json.dumps(x, default=str) + "\n")


def tokens(payload):
    from app.auth import create_access_token
    return {str(u["id"]): create_access_token({"sub": u["email"], "tv": int(u.get("tv") or 0)}, 6 * 3600)
            for u in payload["users"]}


def _games(db, ids):
    from app import models as _his  # noqa: F401 - the castle models refer to User
    from app.castle import models as m
    q = db.query(m.CastleGame).filter(m.CastleGame.id.in_(ids)).order_by(m.CastleGame.id)
    return q.all()


def derived(payload):
    import derived_checks
    from app.database import SessionLocal
    from app.castle import models as m
    db = SessionLocal()
    try:
        out = {}
        for g in _games(db, payload["game_ids"]):
            game = {"id": g.id, "game_type_code": g.game_type_code, "status": g.status,
                    "current_turn": g.current_turn, "game_variables": g.game_variables or {}}
            players = [{"id": p.id, "faction": p.faction, "user_id": p.user_id, "current_vp": p.current_vp,
                        "cards_next_turn": p.cards_next_turn, "status": p.status}
                       for p in db.query(m.CastleGamePlayer).filter(m.CastleGamePlayer.game_id == g.id)
                       .order_by(m.CastleGamePlayer.id)]
            out[str(g.id)] = derived_checks.run_all(game, players, g)
        return out
    finally:
        db.rollback()
        db.close()


def fingerprint(payload):
    from app.database import SessionLocal
    try:
        from app.castle.fingerprint import state_document, parts
    except ImportError as e:
        return {"unavailable": str(e)}
    db = SessionLocal()
    try:
        out = {}
        for g in _games(db, payload["game_ids"]):
            doc = state_document(db, g)
            out[str(g.id)] = {"parts": parts(doc), "doc": doc}
        return out
    finally:
        db.rollback()
        db.close()


# ── Fixture only (a fresh castle_rehearsal_fixture database) ─────────────────

def fixture_base(payload):
    """Create the parent site's tables from the models, as conftest does; the
    CASTLE tables are left to the app's own start-up DDL, as in production."""
    from app.database import Base, engine
    from app import models  # noqa: F401
    from app.castle import models as cm  # noqa: F401
    tables = [t for t in Base.metadata.sorted_tables if not t.name.startswith("castle_")]
    Base.metadata.create_all(bind=engine, tables=tables)
    return {"created": [t.name for t in tables]}


FACTIONS = {
    "vq": ["ottoman", "spain", "england", "france", "hre", "protestant"],
    "tm": ["muslim", "portugal", "spain", "france"],
    "pip": ["seljuk", "byzantium", "hre", "normandy", "papacy"],
    "ie": ["germany", "uk", "france", "austria", "russia", "ottoman"],
}
PREFIX = {"vq": "VQ", "tm": "TM", "pip": "PIP", "ie": "IE"}


def fixture_seed(payload):
    """Users and a small synthetic card catalog (the same shape as
    backend/tests/conftest.py: 40 main-deck cards and one home card per faction)."""
    from app.database import SessionLocal
    from app import models as hm
    from app.auth import hash_password
    from app.castle import models as cm
    db = SessionLocal()
    try:
        ids = {}
        for u in payload["users"]:
            row = hm.User(first_name=u["name"], last_name="Fixture", email=u["email"],
                          hashed_password=hash_password("x"),
                          role=hm.UserRole.admin if u.get("admin") else hm.UserRole.player)
            db.add(row)
            db.flush()
            ids[u["name"]] = {"id": row.id, "email": row.email}
        for code, factions in FACTIONS.items():
            p = PREFIX[code]
            for i in range(40):
                db.add(cm.CastleCard(game_type_code=code, card_natural_id=f"{p}-{500 + i}", name=f"{p} card {i}",
                                     card_type="event", deck_type="main", ops_value=1 + i % 4))
            for j, f in enumerate(factions):
                db.add(cm.CastleCard(game_type_code=code, card_natural_id=f"{p}-{900 + j}", name=f"{f} home",
                                     card_type="home", deck_type="main", ops_value=3, is_home_card=True,
                                     home_card_faction=f))
                if code == "vq" and j == 0:
                    for k in range(12):
                        db.add(cm.CastleCard(game_type_code="vq", card_natural_id=f"VQ-{700 + k}",
                                             name=f"treasure {k}", card_type="treasure", deck_type="treasures",
                                             ops_value=1))
                if code == "ie":
                    for k in range(10):
                        db.add(cm.CastleCard(game_type_code="ie", card_natural_id=f"IE-{300 + j * 10 + k}",
                                             name=f"{f} goal {k}", card_type="event", deck_type="ng",
                                             ops_value=0, home_card_faction=f))
        db.commit()
        return {"users": ids}
    finally:
        db.close()


def tm_totals(payload):
    """What the server's TM VP code makes of a board (no database)."""
    from app.castle import tm_vp
    return tm_vp.totals(payload["game_variables"], payload["turn"])


COMMANDS = {"tokens": tokens, "derived": derived, "fingerprint": fingerprint,
            "fixture_base": fixture_base, "fixture_seed": fixture_seed, "tm_totals": tm_totals}

if __name__ == "__main__":
    import logging
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    cmd = sys.argv[1]
    data = json.loads(sys.stdin.read() or "{}")
    _out(COMMANDS[cmd](data))

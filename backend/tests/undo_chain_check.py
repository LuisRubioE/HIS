"""Run on a replayed scratch database: every recipe of every game leads back,
command by command, to the state recorded before it (docs/CASTLE_DESHACER_DISENO.md).
    python -m tests.undo_chain_check DATABASE_URL"""
import json
import sys

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


def main(url: str) -> int:
    from app import models as _his_models  # noqa: F401  (User, for the mappers)
    from app.castle import models as m
    from app.castle.undo_steps import check_chain
    db = sessionmaker(bind=create_engine(url))()
    rc, out = 0, {}
    for g in db.query(m.CastleGame).all():
        r = check_chain(db, g)
        n = db.query(m.CastleCommand).filter_by(game_id=g.id).count()
        out[g.id] = dict(r, commands=n)
        # every command but the setup (the first, which created the game) has its recipe
        if r["bad"] or r["steps"] < n - 1:
            rc = 1
    print(json.dumps(out))
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))

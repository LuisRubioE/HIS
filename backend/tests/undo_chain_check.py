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
    from app.castle.undo_steps import check_chain, kept_for_replay
    db = sessionmaker(bind=create_engine(url))()
    rc, out = 0, {}
    for g in db.query(m.CastleGame).all():
        n = db.query(m.CastleCommand).filter_by(game_id=g.id).count()
        if g.status == "completed" and not kept_for_replay(g):
            # a finished game keeps no recipe: they go when it ends (7.4), but for the games with a replay
            left = db.query(m.CastleUndoStep).filter_by(game_id=g.id).count()
            out[g.id] = {"completed": True, "recipes_left": left, "commands": n}
            rc = rc or (1 if left else 0)
            continue
        r = check_chain(db, g)
        out[g.id] = dict(r, commands=n)
        # every command but the setup (the first, which created the game) has its recipe
        if r["bad"] or r["steps"] < n - 1:
            rc = 1
    print(json.dumps(out))
    return rc




def undo_all(url: str) -> int:
    """Undo every game of a replayed database, half first and then the rest, through
    the moderator's undo itself (castle/undo_steps.undo), and check the state
    reached is the genesis one but for the dice. Rolled back at the end."""
    from app import models as _his_models  # noqa: F401
    from app.castle import models as m
    from app.castle import undo_steps as U
    from app.castle.fingerprint import parts, state_document
    db = sessionmaker(bind=create_engine(url))()
    rc, out = 0, {}
    for g in db.query(m.CastleGame).all():
        seqs = [s for (s,) in db.query(m.CastleUndoStep.command_seq).filter_by(game_id=g.id).order_by(m.CastleUndoStep.command_seq)]
        if not seqs:
            continue
        try:
            # half way (the undo checks itself against the record), then, from the end again,
            # everything: outside the app the undo is no recorded command, so one at a time
            U.undo(db, g, seqs[len(seqs) // 2], None, "check", finished_ok=True)
            db.rollback()
            U.undo(db, db.get(m.CastleGame, g.id), seqs[0], None, "check", finished_ok=True)
            snap = (db.query(m.CastleSnapshot).filter_by(game_id=g.id).order_by(m.CastleSnapshot.command_seq).first())
            now = parts(state_document(db, db.get(m.CastleGame, g.id)))
            want = parts(snap.state)
            # the dice stay used, and the players' private settings stay as they are now
            # (game_types undo_keep_keys: response windows, planned passes, battle orders)
            stay = {"rng"} | {f"gv.{k}" for k in U._keep_keys(g)}
            diff = sorted(k for k in set(now) | set(want) if k not in stay and now.get(k) != want.get(k))
            out[g.id] = {"undone": len(seqs), "differs": diff}
            rc = rc or (1 if diff else 0)
        except U.Refused as e:
            out[g.id] = {"refused": str(e)}
            rc = 1
    db.rollback()
    print(json.dumps(out))
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]) or undo_all(sys.argv[1]))

"""Export the whole history of a game type before it leaves CASTLE
(docs/CASTLE_FASE0_DISENO.md, 5.9).

    cd backend && python -m app.castle.retire_game_type vq --out vq_archive.json [--reveal-open]

Steps of a retirement:
  1. Mark the type ``retired=True`` in castle/game_types.py and deploy: no new
     games of that type can be created; existing ones stay readable.
  2. Run this script with --reveal-open: the seed of every game of that type
     still open is published in its journal (they will not be played on), then
     every game is exported (game, players, cards, journal, commands,
     snapshots, seeds, and the type's card catalog) to one file, encrypted with
     BACKUP_ENCRYPTION_KEY exactly like a backup (scripts/decrypt_backup.py
     reads it).
  3. Only then, if wanted, delete the games (deleting a game deletes its
     commands, snapshots and seeds with it).

Reads DATABASE_URL and BACKUP_ENCRYPTION_KEY. It never deletes anything.
"""
import argparse
import json
import sys
from datetime import datetime, timezone
from typing import List

from sqlalchemy import text
from sqlalchemy.orm import Session

from . import models as m
from .game_types import spec_for

# Per-game tables, keyed the way their rows point at a game.
_BY_GAME = ["castle_game_players", "castle_game_state", "castle_game_card_instances",
            "castle_action_log", "castle_shown_cards", "castle_diplomacy_phases",
            "castle_headlines_phases", "castle_edict_phases", "castle_game_rng",
            "castle_commands", "castle_snapshots", "castle_undo_steps", "castle_waits",
            "castle_player_prefs", "castle_request_answers"]
_BY_PHASE = {"castle_diplomacy_proposals": "castle_diplomacy_phases",
             "castle_headlines_submissions": "castle_headlines_phases",
             "castle_edict_submissions": "castle_edict_phases"}


def reveal_open_games(db: Session, code: str) -> List[int]:
    """Publish the seed of every game of the type that has not ended."""
    from . import commands
    from .rng import reveal_current_epoch
    done = []
    games = (db.query(m.CastleGame)
             .filter(m.CastleGame.game_type_code == code, m.CastleGame.status != "completed")
             .order_by(m.CastleGame.id).all())
    for g in games:
        commands.begin_system_command(db, g, "system.retire_reveal", {"game_type": code})
        if reveal_current_epoch(db, g) is not None:
            done.append(g.id)
        db.commit()
        db.info.pop("castle_cmd", None)
    return done


def build_archive(db: Session, code: str) -> dict:
    from ..routers.admin_import import _backup_value

    def rows(sql: str, **params) -> list:
        return [{k: _backup_value(v) for k, v in r.items()}
                for r in db.execute(text(sql), params).mappings().all()]

    game_ids = [r.id for r in db.query(m.CastleGame.id)
                .filter(m.CastleGame.game_type_code == code).order_by(m.CastleGame.id)]
    tables = {"castle_cards": rows("SELECT * FROM castle_cards WHERE game_type_code = :c ORDER BY id", c=code)}
    if game_ids:
        ids = ",".join(str(int(i)) for i in game_ids)     # integers from the database
        tables["castle_games"] = rows(f"SELECT * FROM castle_games WHERE id IN ({ids}) ORDER BY id")
        for t in _BY_GAME:
            tables[t] = rows(f"SELECT * FROM {t} WHERE game_id IN ({ids}) ORDER BY id")
        for t, parent in _BY_PHASE.items():
            pids = [r["id"] for r in tables[parent]]
            tables[t] = rows(f"SELECT * FROM {t} WHERE phase_id IN ({','.join(str(int(p)) for p in pids)}) ORDER BY id") if pids else []
    return {"kind": "castle-game-type-archive", "version": 1, "game_type": code,
            "game_type_name": spec_for(code).name,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "game_ids": game_ids, "tables": tables}


def write_encrypted(archive: dict, path: str) -> None:
    from ..routers.admin_import import _backup_key_material, encrypt_backup
    key = _backup_key_material()
    if not key:
        raise RuntimeError("BACKUP_ENCRYPTION_KEY is not set: the archive holds the seeds and every "
                           "hidden choice, so it is never written unencrypted")
    envelope = encrypt_backup(json.dumps(archive, ensure_ascii=False).encode("utf-8"), key)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(envelope, f)


def main(argv: List[str]) -> int:
    from ..database import SessionLocal
    from .. import models as _his_models  # noqa: F401 - registers User for the CASTLE mappers
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("game_type")
    ap.add_argument("--out", required=True)
    ap.add_argument("--reveal-open", action="store_true")
    a = ap.parse_args(argv)
    code = a.game_type.lower()
    if not spec_for(code).retired:
        print(f"'{code}' is not marked retired in castle/game_types.py: mark it and deploy first, "
              "so no new game starts while it is exported.")
        return 2
    db = SessionLocal()
    try:
        if a.reveal_open:
            print("seeds published for games:", reveal_open_games(db, code))
        archive = build_archive(db, code)
        write_encrypted(archive, a.out)
        n = {t: len(v) for t, v in archive["tables"].items()}
        print(f"{len(archive['game_ids'])} {code} games exported to {a.out}: {n}")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

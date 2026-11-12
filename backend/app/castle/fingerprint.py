"""The fingerprint of a game's state (docs/CASTLE_FASE0_DISENO.md, 5.2).

``state_document(db, game)`` gathers everything that makes up the state of one
game into one canonical JSON document; ``state_fingerprint`` hashes it. The
command recorder (castle/commands.py) takes it before and after every command,
and keeps the full document in castle_snapshots at key points.

Included: the game row (status, turn, game_variables in full, including the
private keys), the game state row, players, card instances, shown cards, every
phase table (diplomacy, headlines, edicts) and the generator's epoch and
counter (never the seed). Excluded: every timestamp (``*_at``: not
deterministic), the game's name, ``state_version`` (command bookkeeping) and
the journal (a narrative derived from the state).

Every phase table is read for every game type, whether that game uses it or
not: a table that is empty costs one indexed query, and a game that starts
using a table it did not use before is still covered. State that a game keeps
anywhere else is declared in its game_types entry (``fingerprint_extra``).
"""
import hashlib
import json
from typing import Any, Dict, Tuple

from sqlalchemy import inspect as sa_inspect
from sqlalchemy.orm import Session

from . import models as m
from .game_types import spec_for

FINGERPRINT_SCHEMA = 1

# Columns left out of every row, besides the *_at timestamps.
_SKIP = {"name", "state_version"}


def canonical(x: Any) -> str:
    return json.dumps(x, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def _row(obj) -> Dict[str, Any]:
    out = {}
    for col in sa_inspect(type(obj)).columns:
        k = col.key
        if k.endswith("_at") or k in _SKIP:
            continue
        out[k] = getattr(obj, k)
    return out


def _rows(db: Session, model, *filters) -> list:
    return [_row(o) for o in db.query(model).filter(*filters).order_by(model.id).all()]


def state_document(db: Session, game: m.CastleGame) -> Dict[str, Any]:
    gid = game.id
    g = _row(game)
    g["deleted"] = game.deleted_at is not None

    dip_ids = [r.id for r in db.query(m.CastleDiplomacyPhase.id).filter(m.CastleDiplomacyPhase.game_id == gid)]
    hl_ids = [r.id for r in db.query(m.CastleHeadlinesPhase.id).filter(m.CastleHeadlinesPhase.game_id == gid)]
    ed_ids = [r.id for r in db.query(m.CastleEdictPhase.id).filter(m.CastleEdictPhase.game_id == gid)]

    rng = (
        db.query(m.CastleGameRng)
        .filter(m.CastleGameRng.game_id == gid)
        .order_by(m.CastleGameRng.epoch)
        .all()
    )
    doc = {
        "schema": FINGERPRINT_SCHEMA,
        "game": g,
        "state": _rows(db, m.CastleGameState, m.CastleGameState.game_id == gid),
        "players": _rows(db, m.CastleGamePlayer, m.CastleGamePlayer.game_id == gid),
        "cards": _rows(db, m.CastleGameCardInstance, m.CastleGameCardInstance.game_id == gid),
        "shown": _rows(db, m.CastleShownCard, m.CastleShownCard.game_id == gid),
        "diplomacy": _rows(db, m.CastleDiplomacyPhase, m.CastleDiplomacyPhase.game_id == gid),
        "proposals": _rows(db, m.CastleDiplomacyProposal, m.CastleDiplomacyProposal.phase_id.in_(dip_ids)) if dip_ids else [],
        "headlines": _rows(db, m.CastleHeadlinesPhase, m.CastleHeadlinesPhase.game_id == gid),
        "headline_picks": _rows(db, m.CastleHeadlinesSubmission, m.CastleHeadlinesSubmission.phase_id.in_(hl_ids)) if hl_ids else [],
        "edicts": _rows(db, m.CastleEdictPhase, m.CastleEdictPhase.game_id == gid),
        "edict_picks": _rows(db, m.CastleEdictSubmission, m.CastleEdictSubmission.phase_id.in_(ed_ids)) if ed_ids else [],
        "rng": [{"epoch": r.epoch, "counter": int(r.counter), "revealed": r.revealed_at is not None} for r in rng],
    }
    extra = spec_for(game.game_type_code).fingerprint_extra
    if extra is not None:
        doc["extra"] = extra(db, game)
    # Round-trip through canonical JSON so the document stored in a snapshot is
    # exactly the one that was hashed (tuples become lists, keys become strings).
    return json.loads(canonical(doc))


def digest(doc: Dict[str, Any]) -> str:
    return hashlib.sha256(canonical(doc).encode("utf-8")).hexdigest()


def state_fingerprint(db: Session, game: m.CastleGame) -> Tuple[str, Dict[str, Any]]:
    doc = state_document(db, game)
    return digest(doc), doc

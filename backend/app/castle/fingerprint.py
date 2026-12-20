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

from sqlalchemy import inspect as sa_inspect, select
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


def _columns(model, times: bool = False) -> list:
    return [c for c in model.__table__.columns
            if (times or not c.key.endswith("_at")) and c.key not in _SKIP]


# Plain Core selects, not ORM objects: a fingerprint reads ~300 card rows twice
# per command, and building ORM objects for them was most of its cost.
def _rows(db: Session, model, *filters, times: bool = False) -> list:
    t = model.__table__
    stmt = select(*_columns(model, times)).where(*filters).order_by(t.c.id)
    return [dict(r._mapping) for r in db.execute(stmt)]


def _child_rows(db: Session, model, phase_model, gid: int, times: bool = False) -> list:
    """Rows of a phase's child table for one game, in one query."""
    t, pt = model.__table__, phase_model.__table__
    stmt = (select(*_columns(model, times)).join(pt, pt.c.id == t.c.phase_id)
            .where(pt.c.game_id == gid).order_by(t.c.id))
    return [dict(r._mapping) for r in db.execute(stmt)]


def state_document(db: Session, game: m.CastleGame, times: bool = False) -> Dict[str, Any]:
    """The state document. With times, every row also keeps its ``*_at`` columns
    (the undo recipe needs them: the discard piles are ordered by played_at);
    ``without_times`` of that document is exactly the document without them."""
    gid = game.id
    # The game row as the DATABASE has it, not as the object in memory: a write
    # caught just before it is flushed (commands.py) must see the state before.
    gt = m.CastleGame.__table__
    row = db.execute(select(gt).where(gt.c.id == gid)).mappings().one()
    g = {k: v for k, v in row.items() if (times or not k.endswith("_at")) and k not in _SKIP}
    g["deleted"] = row["deleted_at"] is not None

    rt = m.CastleGameRng.__table__
    rng = db.execute(select(rt.c.epoch, rt.c.counter, rt.c.revealed_at)
                     .where(rt.c.game_id == gid).order_by(rt.c.epoch)).all()
    doc = {
        "schema": FINGERPRINT_SCHEMA,
        "game": g,
        "state": _rows(db, m.CastleGameState, m.CastleGameState.__table__.c.game_id == gid, times=times),
        "players": _rows(db, m.CastleGamePlayer, m.CastleGamePlayer.__table__.c.game_id == gid, times=times),
        "cards": _rows(db, m.CastleGameCardInstance, m.CastleGameCardInstance.__table__.c.game_id == gid, times=times),
        "shown": _rows(db, m.CastleShownCard, m.CastleShownCard.__table__.c.game_id == gid, times=times),
        "diplomacy": _rows(db, m.CastleDiplomacyPhase, m.CastleDiplomacyPhase.__table__.c.game_id == gid, times=times),
        "proposals": _child_rows(db, m.CastleDiplomacyProposal, m.CastleDiplomacyPhase, gid, times=times),
        "headlines": _rows(db, m.CastleHeadlinesPhase, m.CastleHeadlinesPhase.__table__.c.game_id == gid, times=times),
        "headline_picks": _child_rows(db, m.CastleHeadlinesSubmission, m.CastleHeadlinesPhase, gid, times=times),
        "edicts": _rows(db, m.CastleEdictPhase, m.CastleEdictPhase.__table__.c.game_id == gid, times=times),
        "edict_picks": _child_rows(db, m.CastleEdictSubmission, m.CastleEdictPhase, gid, times=times),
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


# The sections of the document that are lists of table rows (each with its id).
ROW_SECTIONS = ("state", "players", "cards", "shown", "diplomacy", "proposals", "headlines",
                "headline_picks", "edicts", "edict_picks")


def without_times(full: Dict[str, Any]) -> Dict[str, Any]:
    """The document of ``state_document(times=True)`` as ``state_document()`` gives it."""
    out = dict(full)
    out["game"] = {k: v for k, v in full["game"].items() if not k.endswith("_at")}
    for sec in ROW_SECTIONS:
        if sec in full:
            out[sec] = [{k: v for k, v in r.items() if not k.endswith("_at")} for r in full[sec]]
    return out


def state_fingerprint_full(db: Session, game: m.CastleGame) -> Tuple[str, Dict[str, Any], Dict[str, Any]]:
    """(hash, document, document with times), from one read: the hash and the
    document are those of ``state_fingerprint``."""
    full = state_document(db, game, times=True)
    doc = without_times(full)
    return digest(doc), doc, full


PART_HEX = 12      # a short digest per part is enough to tell which part differs


def parts(doc: Dict[str, Any]) -> Dict[str, str]:
    """A short digest of each part of the document: every top-level section,
    the game row without its variables, and each key of game_variables. Kept
    with every command so a replay can say WHICH part of the state differs,
    not only that the whole fingerprint does."""
    h = lambda x: hashlib.sha256(canonical(x).encode("utf-8")).hexdigest()[:PART_HEX]
    out: Dict[str, str] = {}
    for key, value in doc.items():
        if key == "game" and isinstance(value, dict):
            gv = value.get("game_variables") or {}
            out["game"] = h({k: v for k, v in value.items() if k != "game_variables"})
            for k in sorted(gv):
                out[f"gv.{k}"] = h(gv[k])
        else:
            out[key] = h(value)
    return out


def differing_parts(a: Dict[str, str], b: Dict[str, str]) -> list:
    return sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))


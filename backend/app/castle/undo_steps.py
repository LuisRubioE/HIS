"""The recipe that undoes one recorded command (docs/CASTLE_DESHACER_DISENO.md, 3).

The recorder (castle/commands.py) holds the state document of the game before
and after every command; ``inverse`` keeps what turns the one after back into
the one before:

    {"game":  {"cols": {column: value before}, "gv": [ops after -> before]},
     "rows":  {section: {"delete": [ids the command created],
                         "put":    [rows before, whole, times included]}},
     "parts_before": fingerprint.parts of the state before}

The rows are compared by id, so moving one card keeps one row, not the deck.
The generator (section "rng") is left out: the dice used stay used (the
owner's decision of 20 Dec 2026). Nothing here reads or writes the database
but ``record``; nothing applies a recipe yet (that is PR 2).

CASTLE_UNDO=off switches the recipes off (the recorder works as before).
"""
import logging
import os
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from . import models as m
from .effect import diff_variables
from .fingerprint import ROW_SECTIONS, canonical, parts, without_times

logger = logging.getLogger(__name__)


def enabled() -> bool:
    return os.getenv("CASTLE_UNDO", "on").strip().lower() != "off"


def _by_id(rows) -> Dict[Any, dict]:
    return {r["id"]: r for r in rows or []}


def inverse(full_before: Dict[str, Any], full_after: Dict[str, Any]) -> Dict[str, Any]:
    """The recipe from the state after (documents with times) back to the state before."""
    gb, ga = full_before.get("game") or {}, full_after.get("game") or {}
    cols = {k: gb.get(k) for k in set(gb) | set(ga)
            if k != "game_variables" and canonical(gb.get(k)) != canonical(ga.get(k))}
    gv_ops = diff_variables(ga.get("game_variables") or {}, gb.get("game_variables") or {})
    rows: Dict[str, dict] = {}
    for sec in ROW_SECTIONS:
        before, after = _by_id(full_before.get(sec)), _by_id(full_after.get(sec))
        delete = sorted(i for i in after if i not in before)
        put = [before[i] for i in sorted(before) if i not in after or canonical(before[i]) != canonical(after[i])]
        if delete or put:
            rows[sec] = {**({"delete": delete} if delete else {}), **({"put": put} if put else {})}
    return {"game": {"cols": cols, "gv": gv_ops}, "rows": rows,
            "parts_before": parts(without_times(full_before))}


def record(db: Session, game_id: int, seq: int, full_before: Optional[dict], full_after: Optional[dict]) -> None:
    """Keep the recipe of command ``seq`` (again, if the command was committed twice:
    the recipe always goes from the state before the command to the latest after)."""
    if not enabled() or full_before is None or full_after is None:
        return
    inv = inverse(full_before, full_after)
    size = len(canonical(inv).encode("utf-8"))
    row = db.query(m.CastleUndoStep).filter_by(game_id=game_id, command_seq=seq).first()
    if row is None:
        db.add(m.CastleUndoStep(game_id=game_id, command_seq=seq, inverse=inv, size=size))
    else:
        row.inverse, row.size = inv, size
    db.flush()


def apply_to_document(full_after: Dict[str, Any], inv: Dict[str, Any]) -> Dict[str, Any]:
    """The document (with times) before the command, from the one after and the
    recipe; pure, for the checks (the database is restored in PR 2). The
    generator's section is kept as it is after: the dice used stay used."""
    import copy
    from .effect import apply_effect
    doc = copy.deepcopy(full_after)
    g = dict(doc.get("game") or {})
    g.update(copy.deepcopy(inv["game"]["cols"]))        # the game row has the same columns before and after
    g["game_variables"] = apply_effect(g.get("game_variables") or {}, inv["game"]["gv"])
    doc["game"] = g
    for sec, ch in (inv.get("rows") or {}).items():
        rows = {r["id"]: r for r in doc.get(sec) or []}
        for i in ch.get("delete") or []:
            rows.pop(i, None)
        for r in ch.get("put") or []:
            rows[r["id"]] = copy.deepcopy(r)
        doc[sec] = [rows[i] for i in sorted(rows)]
    return doc


def same_but_dice(parts_a: Dict[str, str], parts_b: Dict[str, str]) -> bool:
    """Two states equal but for the generator's position (fingerprint.parts)."""
    return {k: v for k, v in parts_a.items() if k != "rng"} == {k: v for k, v in parts_b.items() if k != "rng"}


def check_chain(db: Session, game) -> dict:
    """Walk the recipes back from the state now, one command at a time, and check
    each state reached against the one recorded before that command (all but
    the dice). {"steps": recipes walked, "missing": commands without one,
    "bad": [seq whose recipe does not lead to the state before it]}."""
    from .fingerprint import state_document
    doc = state_document(db, game, times=True)
    cmds = (db.query(m.CastleCommand.seq, m.CastleCommand.hash_parts)
            .filter(m.CastleCommand.game_id == game.id).order_by(m.CastleCommand.seq.desc()).all())
    parts_after = {c.seq: c.hash_parts for c in cmds}
    steps = {s.command_seq: s.inverse for s in db.query(m.CastleUndoStep).filter_by(game_id=game.id)}
    out = {"steps": 0, "missing": [], "bad": []}
    for c in cmds:
        inv = steps.get(c.seq)
        if inv is None:
            out["missing"].append(c.seq)
            break                       # nothing before a gap can be reached
        doc = apply_to_document(doc, inv)
        here = parts(without_times(doc))
        prev = parts_after.get(c.seq - 1)
        if not same_but_dice(here, inv["parts_before"]) or (prev is not None and not same_but_dice(here, prev)):
            out["bad"].append(c.seq)
            break
        out["steps"] += 1
    return out

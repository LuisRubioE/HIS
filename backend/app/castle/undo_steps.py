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
from typing import Any, Dict, List, Optional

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


# ── PR 2: undoing (docs/CASTLE_DESHACER_DISENO.md, 4) ───────────────────────────
# Document section -> table, parents first (deletes go the other way).
SECTION_TABLES = (
    ("players", "castle_game_players"), ("state", "castle_game_state"),
    ("cards", "castle_game_card_instances"), ("shown", "castle_shown_cards"),
    ("diplomacy", "castle_diplomacy_phases"), ("proposals", "castle_diplomacy_proposals"),
    ("headlines", "castle_headlines_phases"), ("headline_picks", "castle_headlines_submissions"),
    ("edicts", "castle_edict_phases"), ("edict_picks", "castle_edict_submissions"),
)


class Refused(Exception):
    pass


def _keep_keys(game) -> tuple:
    from .game_types import spec_for
    return tuple(spec_for(game.game_type_code).undo_keep_keys)


def _comparable(p: Dict[str, str], keep=()) -> Dict[str, str]:
    """The parts that must match: all but the dice and the players' own settings."""
    drop = {"rng"} | {f"gv.{k}" for k in keep}
    return {k: v for k, v in (p or {}).items() if k not in drop}


def undone_ranges(db: Session, game_id: int) -> List[tuple]:
    """The journal lines the moderator's undos took back, (first, last) of each. The journal is never
    rewritten: the newest undo is read first, and an undo itself undone (a redo) no longer counts."""
    out: List[tuple] = []
    for seq, d in (db.query(m.CastleActionLog.sequence_number, m.CastleActionLog.action_data)
                   .filter(m.CastleActionLog.game_id == game_id, m.CastleActionLog.action_type == "moderator_undo")
                   .order_by(m.CastleActionLog.sequence_number.desc())):
        a, b = (d or {}).get("log_from"), (d or {}).get("log_to")
        if a is not None and not any(x <= seq <= y for x, y in out):
            out.append((int(a), int(a if b is None else b)))
    return out


def live_lines(db: Session, game_id: int, kinds, turn: Optional[int] = None) -> list:
    """The journal lines of these kinds (of the turn) that still stand, in order: what the rules read as
    "played" or "rolled". Left out: the lines a moderator's undo took back, and a card played for CP
    that its player took back into the hand (tm_card_taken_back)."""
    L = m.CastleActionLog
    kinds = set(kinds)
    q = db.query(L).filter(L.game_id == game_id, L.action_type.in_(kinds | {"tm_card_taken_back"}))
    if turn is not None:
        q = q.filter(L.turn_number == turn)
    gone = undone_ranges(db, game_id)
    out: list = []
    for e in q.order_by(L.sequence_number):
        if any(a <= e.sequence_number <= b for a, b in gone):
            continue
        if e.action_type == "tm_card_taken_back":
            i = next((i for i in range(len(out) - 1, -1, -1) if out[i].action_type == "play_ops"
                      and out[i].card_instance_id == e.card_instance_id), None)
            if i is not None:
                out.pop(i)
        if e.action_type in kinds:
            out.append(e)
    return out


def alone_since(db: Session, game_id: int, card_instance_id: int) -> bool:
    """Whether the journal shows nothing since that card's play for its CP but table talk (and what the
    moderator has undone since: the state is the one after the play again): it may go back to the hand."""
    plays = [e.sequence_number for e in live_lines(db, game_id, ("play_ops",)) if e.card_instance_id == card_instance_id]
    if not plays:
        return False
    gone = undone_ranges(db, game_id)
    L = m.CastleActionLog
    later = db.query(L.sequence_number, L.action_type).filter(L.game_id == game_id, L.sequence_number > plays[-1])
    return all(t in ("message", "tm_impulse_warning", "moderator_undo") or any(a <= n <= b for a, b in gone)
               for n, t in later)


def prune(db: Session, game_id: int) -> int:
    """A finished game's recipes: nothing is undone any more."""
    return (db.query(m.CastleUndoStep).filter(m.CastleUndoStep.game_id == game_id)
            .delete(synchronize_session=False))


def kept_for_replay(game) -> bool:
    """The replay of a finished game walks its recipes back (castle/film.py): those
    of a game that offers one stay."""
    from .game_types import spec_for
    return bool(spec_for(game.game_type_code).replay)


def _words_of(c) -> Optional[str]:
    """What an answer with no line of its own in the journal said (a table, 1 Jan 2027)."""
    if c.verb != "gameplay.tm_event_answer" or c.log_seq_from is not None:
        return None
    from .games.tm.events import answer_words
    return answer_words(((c.args or {}).get("body") or {}).get("answers")) or None


def undoable(db: Session, game, limit: int = 60) -> list:
    """The latest commands, newest first, each with whether the moderator may undo
    back to it: its recipe and every recipe after it are there."""
    cmds = (db.query(m.CastleCommand).filter(m.CastleCommand.game_id == game.id)
            .order_by(m.CastleCommand.seq.desc()).limit(limit).all())
    have = {s for (s,) in db.query(m.CastleUndoStep.command_seq).filter(
        m.CastleUndoStep.game_id == game.id, m.CastleUndoStep.command_seq >= (cmds[-1].seq if cmds else 0))}
    out, chain = [], True
    for c in cmds:
        chain = chain and c.seq in have
        out.append({"seq": c.seq, "kind": c.kind, "verb": c.verb, "actor_user_id": c.actor_user_id,
                    "actor_role": c.actor_role, "log_from": c.log_seq_from, "log_to": c.log_seq_to,
                    "at": c.created_at.isoformat() if c.created_at else None, "undoable": chain,
                    "words": _words_of(c)})
    return out


def target_of(db: Session, game, to_seq: int, finished_ok: bool = False) -> tuple:
    """(the state now, the state before command to_seq, the commands undone, newest
    first), both documents with times, every step checked; or Refused."""
    from .fingerprint import state_document
    from .game_types import spec_for
    if game.status != "active" and not finished_ok:      # finished_ok: the checks on replayed cases only
        raise Refused("Only a game in progress can be undone")
    if spec_for(game.game_type_code).fingerprint_extra is not None:
        raise Refused("This game keeps state the undo cannot restore yet")
    cmds = (db.query(m.CastleCommand).filter(m.CastleCommand.game_id == game.id,
                                              m.CastleCommand.seq >= int(to_seq) - 1)
            .order_by(m.CastleCommand.seq.desc()).all())
    undo = [c for c in cmds if c.seq >= int(to_seq)]
    if not undo or int(to_seq) < 1:
        raise Refused("There is no such decision to undo")
    prev_parts = {c.seq: c.hash_parts for c in cmds}
    steps = {s.command_seq: s.inverse for s in db.query(m.CastleUndoStep).filter(
        m.CastleUndoStep.game_id == game.id, m.CastleUndoStep.command_seq >= int(to_seq))}
    missing = [c.seq for c in undo if c.seq not in steps]
    if missing:
        raise Refused(f"Decision {max(missing)} cannot be undone (it was recorded before the undo existed, "
                      f"or without its recipe): nothing at or before it can be undone")
    now = state_document(db, game, times=True)
    keep = _keep_keys(game)
    if _comparable(parts(without_times(now)), keep) != _comparable(undo[0].hash_parts, keep):
        raise Refused("The game changed outside its record since the last decision: it cannot be undone safely")
    doc = now
    for c in undo:
        doc = apply_to_document(doc, steps[c.seq])
        here = _comparable(parts(without_times(doc)), keep)
        prev = prev_parts.get(c.seq - 1)
        if here != _comparable(steps[c.seq]["parts_before"], keep) or (prev is not None and here != _comparable(prev, keep)):
            raise Refused(f"Decision {c.seq} does not undo cleanly: nothing was changed")
    return now, doc, undo


def _typed(table, row: dict) -> dict:
    """A document row as the table takes it: the times back to datetimes."""
    from datetime import datetime
    from sqlalchemy import DateTime
    out = {}
    for col in table.columns:
        if col.key not in row:
            continue
        v = row[col.key]
        if isinstance(col.type, DateTime) and isinstance(v, str):
            v = datetime.fromisoformat(v)
        out[col.key] = v
    return out


def _seats_of_today(now: dict, target: dict) -> dict:
    """The target with who sits where today: the moderator and the players replaced or
    added since keep their seats, whatever is undone."""
    then = _by_id(target.get("players"))
    for i, r in _by_id(now.get("players")).items():
        then[i] = dict(then[i], user_id=r["user_id"]) if i in then else r
    return dict(target, players=[then[i] for i in sorted(then)])


def _plans_of_then(now, then) -> dict:
    """{faction: its decisions ahead} as they are now, without those made after the point restored."""
    out = {}
    for f, p in (now or {}).items():
        was = (then or {}).get(f)
        if isinstance(p, dict) and isinstance(was, dict):
            p = {k: v for k, v in p.items() if was.get(k) == v}
        elif p != was:
            continue
        if p:
            out[f] = p
    return out


def write(db: Session, game, now: dict, target: dict) -> None:
    """Put the game's rows as the target document has them (not the generator,
    not the players' own settings, which stay as they are now, but for the
    decisions ahead made since)."""
    from sqlalchemy import delete, insert, update
    from ..database import Base
    _t = Base.metadata.tables.__getitem__
    from .game_types import spec_for
    keep, plans = _keep_keys(game), spec_for(game.game_type_code).undo_plan_keys
    db.flush()
    gt = _t("castle_games")
    g = {k: v for k, v in target["game"].items() if k not in ("id", "deleted")}
    gv = dict(g.get("game_variables") or {})
    cur_gv = (now["game"].get("game_variables") or {})
    for k in keep:
        if k in cur_gv:
            gv[k] = _plans_of_then(cur_gv[k], gv.get(k)) if k in plans else cur_gv[k]
        else:
            gv.pop(k, None)
    g["game_variables"] = gv
    db.execute(update(gt).where(gt.c.id == game.id).values(**_typed(gt, g)))
    for sec, name in reversed(SECTION_TABLES):
        t = _t(name)
        gone = sorted({r["id"] for r in now.get(sec) or []} - {r["id"] for r in target.get(sec) or []})
        if gone:
            db.execute(delete(t).where(t.c.id.in_(gone)))
    for sec, name in SECTION_TABLES:
        t = _t(name)
        old = {r["id"]: r for r in now.get(sec) or []}
        for r in target.get(sec) or []:
            if r["id"] not in old:
                db.execute(insert(t).values(**_typed(t, r)))
            elif canonical(old[r["id"]]) != canonical(r):
                db.execute(update(t).where(t.c.id == r["id"]).values(**_typed(t, {k: v for k, v in r.items() if k != "id"})))
    db.expire_all()


def undo(db: Session, game, to_seq: int, user_id: Optional[int], user_name: str, finished_ok: bool = False) -> dict:
    """The moderator's undo: the game back to the state before decision to_seq, the
    dice left where they are; checked again once written (Refused: nothing changed,
    the caller rolls back)."""
    from .fingerprint import state_document
    from . import deck_engine
    now, target, undone = target_of(db, game, to_seq, finished_ok)
    target = _seats_of_today(now, target)
    write(db, game, now, target)
    game = db.get(m.CastleGame, game.id)
    keep = _keep_keys(game)
    if _comparable(parts(state_document(db, game)), keep) != _comparable(parts(without_times(target)), keep):
        raise Refused("The undo did not reach the state it should: nothing was changed")
    logs = [(c.log_seq_from, c.log_seq_to) for c in undone if c.log_seq_from is not None]
    data = {"to_seq": int(to_seq), "from_seq": undone[0].seq, "decisions": len(undone),
            "log_from": min(a for a, _ in logs) if logs else None,
            "log_to": max(b for _, b in logs) if logs else None}
    deck_engine._log(db, game.id, game.current_turn or 1, user_id, user_name, "moderator_undo", data)
    return data

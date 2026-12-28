"""The replay of a finished game: every play, one at a time, with every hand face up.

The owner's ruling (26 Dec 2026): in the replay all the hands are always seen, by
whoever may open the finished game, without asking the table. So it exists only once
the game is COMPLETED: while it is played, or its end waits for the moderator
(castle/game_end.py: the game is still "active"), ``build`` refuses, for everybody.

Where the states come from. Not from playing the commands again (castle/replay.py):
a game lasts months, the rules' code changes meanwhile, and a command played on
today's code may do something else. They come from what the recorder kept at the
time: the recipe of each command (castle/undo_steps.py) turns the state after it into
the state before it. The film walks back from the final state in memory, one recipe at
a time, and turns each into its opposite, a step forward: exact by construction, and
checked against every snapshot on the way (a full state, kept each turn). Nothing is
written, and the real rows are only read.

Where a recipe is missing (a game older than them) the film leaps to the snapshot
before, and that step says so (``leap``). A game with neither has no replay.

    {"start": <state>, "steps": [{"seq", "turn", "at", "ops": [...], "log": [lines]}],
     "cards": {instance: [card, deck]}, "catalog": {card: {...}}, "leaps", "patched"}

A state is {"turn", "gv", "players": {id: row}, "cards": {instance: [state, holder]}};
``ops`` turn the state before a step into the one after it, applied in order:

    {"op": "set", "path", "value"} | {"op": "del", "path"} |
    {"op": "splice", "path", "at", "del", "ins"}

What the moderator undid is not a play: those steps are folded into the undo's own.
"""
import gzip
import json
import threading
from collections import OrderedDict
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from . import models as m
from .effect import diff_variables
from .fingerprint import state_document
from .game_types import spec_for

# Bookkeeping of the server, of no use on the map (and the bulk of the recipes).
_BOOKKEEPING = frozenset({"tm_undo", "tm_action_moment_seen", "tm_cargo_asks"})
_PLAYER = ("id", "faction", "current_vp", "seat_order", "cards_next_turn", "passed_current_turn")
SKIP_LINES = frozenset({"message"})


class Refused(Exception):
    pass


def offered(game) -> bool:
    """Whether this game's replay may be asked for now."""
    return bool(spec_for(game.game_type_code).replay) and game.status == "completed"


# ── the state as the replay shows it ─────────────────────────────────────────

def _hidden(code: str) -> frozenset:
    # a player's own settings and orders are not his hand: they stay his
    return spec_for(code).private_gv_keys | _BOOKKEEPING


def _card(r: dict) -> list:
    return [r.get("state"), r.get("held_by_player_id"), r.get("loot_container")]


def _seat(r: dict) -> dict:
    return {k: r.get(k) for k in _PLAYER}


def view(doc: Dict[str, Any], hidden: frozenset) -> Dict[str, Any]:
    g = doc["game"]
    return {"turn": g.get("current_turn"),
            "gv": {k: v for k, v in (g.get("game_variables") or {}).items() if k not in hidden},
            "players": {str(r["id"]): _seat(r) for r in doc.get("players") or []},
            "cards": {str(r["id"]): _card(r) for r in doc.get("cards") or []}}


# ── a recipe backwards, and its opposite ─────────────────────────────────────

def _do(state: dict, op: dict) -> dict:
    """Carry out ``op`` on the state, in place; the operation that takes it back."""
    path = op["path"]
    at = state
    for k in path[:-1]:
        at = at[k]
    last = path[-1]
    if op["op"] == "splice":
        lst, i = at[last], op["at"]
        gone = lst[i:i + op["del"]]
        lst[i:i + op["del"]] = op["ins"]
        return {"op": "splice", "path": path, "at": i, "del": len(op["ins"]), "ins": gone}
    back = ({"op": "set", "path": path, "value": at[last]} if last in at else {"op": "del", "path": path})
    if op["op"] == "set":
        at[last] = op["value"]
    elif op["op"] == "del":
        at.pop(last, None)
    else:
        raise ValueError(f"unknown operation {op['op']!r}")
    return back


def _backwards(inv: dict, hidden: frozenset) -> List[dict]:
    """The recipe as operations on the shown state, in the order they are applied."""
    ops: List[dict] = []
    for op in reversed((inv.get("game") or {}).get("gv") or []):     # as effect.apply_effect does
        if op["path"] and op["path"][0] not in hidden:
            ops.append({**op, "path": ["gv", *op["path"]]})
    cols = (inv.get("game") or {}).get("cols") or {}
    if "current_turn" in cols:
        ops.append({"op": "set", "path": ["turn"], "value": cols["current_turn"]})
    for sec, make in (("players", _seat), ("cards", _card)):
        ch = (inv.get("rows") or {}).get(sec) or {}
        ops += [{"op": "del", "path": [sec, str(i)]} for i in ch.get("delete") or []]
        ops += [{"op": "set", "path": [sec, str(r["id"])], "value": make(r)} for r in ch.get("put") or []]
    return ops


def _forwards(state: dict, inv: dict, hidden: frozenset) -> Optional[List[dict]]:
    """Take the state back through a recipe, in place; the way forward again. None, and
    the state as it was, if the recipe does not fit it (the game was changed outside)."""
    out: List[dict] = []
    for op in _backwards(inv, hidden):
        try:
            back = _do(state, op)
        except (KeyError, IndexError, TypeError):
            for o in reversed(out):
                _do(state, o)
            return None
        if not (back["op"] == "set" and op["op"] == "set" and back["value"] == op["value"]):
            out.append(back)
    out.reverse()
    return out


# ── the film ─────────────────────────────────────────────────────────────────

def _lines(db: Session, game) -> list:
    """The journal, with the names the end of the game makes public; without the chat, nor
    the seals of the dice (castle/rng.py)."""
    from .rng import SEAL_LOG_TYPES
    out = []
    for e in (db.query(m.CastleActionLog).filter(m.CastleActionLog.game_id == game.id)
              .order_by(m.CastleActionLog.sequence_number)):
        if e.action_type in SEAL_LOG_TYPES or e.action_type in SKIP_LINES:
            continue
        out.append({"id": e.id, "sequence_number": e.sequence_number, "turn_number": e.turn_number,
                    "action_type": e.action_type, "action_data": e.action_data or {}, "user_name": e.user_name})
    return out


def _between(a: dict, b: dict) -> List[dict]:
    """From one snapshot to the next, in the order the operations are applied."""
    return list(reversed(diff_variables(a, b)))


class _Walk:
    """The way back from the final state, one command at a time."""

    def __init__(self, db: Session, game, hidden: frozenset):
        self.db, self.game, self.hidden = db, game, hidden
        self.state = view(state_document(db, game), hidden)
        self.cmds = {c.seq: c for c in db.query(
            m.CastleCommand.seq, m.CastleCommand.log_seq_from, m.CastleCommand.log_seq_to, m.CastleCommand.created_at,
            m.CastleCommand.verb, m.CastleCommand.rng_draws)
            .filter(m.CastleCommand.game_id == game.id)}
        self.snaps: Dict[int, List[int]] = {}
        for i, seq in (db.query(m.CastleSnapshot.id, m.CastleSnapshot.command_seq)
                       .filter(m.CastleSnapshot.game_id == game.id).order_by(m.CastleSnapshot.id)):
            self.snaps.setdefault(seq, []).append(i)
        self._recipes: Dict[int, dict] = {}
        self._read_to: Optional[int] = None       # the lowest command whose recipe was looked for
        self.patched = 0

    def recipe(self, seq: int) -> Optional[dict]:
        if self._read_to is None or seq < self._read_to:      # a long game's, a few at a time
            self._read_to = seq - 199
            self._recipes = dict(self.db.query(m.CastleUndoStep.command_seq, m.CastleUndoStep.inverse).filter(
                m.CastleUndoStep.game_id == self.game.id, m.CastleUndoStep.command_seq >= self._read_to,
                m.CastleUndoStep.command_seq <= seq).all())
        return self._recipes.pop(seq, None)

    def snapshot(self, i: int) -> dict:
        return view(self.db.query(m.CastleSnapshot.state).filter(m.CastleSnapshot.id == i).scalar(), self.hidden)

    def check(self, seq: int) -> List[dict]:
        """The state after command ``seq`` against the snapshots kept there. Different
        (the game was changed outside its record, castle/commands.py "resync"): the
        snapshot is the truth, and what turns it into ours goes into the next step."""
        out: List[dict] = []
        for i in reversed(self.snaps.get(seq) or []):
            real = self.snapshot(i)
            if real != self.state:
                out = _between(real, self.state) + out
                self.state = real
                self.patched += 1
        return out

    def _step(self, seq: int, ops: List[dict], since: int) -> dict:
        from .routers.gameplay import _game_rolls
        logs = [self.cmds[k] for k in range(since, seq + 1) if k in self.cmds]
        first = min((c.log_seq_from for c in logs if c.log_seq_from is not None), default=None)
        to = max((c.log_seq_to for c in logs if c.log_seq_to is not None), default=None)
        c = self.cmds.get(seq)
        dice = []
        for c_ in logs:
            dice += _game_rolls(c_, self.game.game_type_code)     # as the dice tray groups them
        return {"seq": seq, "at": c.created_at.isoformat() if c is not None and c.created_at else None,
                "ops": ops, "from": first, "to": to, "log": [], "dice": dice}

    def back(self) -> List[dict]:
        """The steps, oldest first; ``state`` is then the state before the first of them."""
        steps: List[dict] = []
        seq = max(self.cmds, default=0)
        while seq >= 0:
            late = self.check(seq)
            if late and steps:
                steps[-1]["ops"] = late + steps[-1]["ops"]
            elif late:                     # changed since the last command, outside the record
                steps.append({**self._step(seq, late, seq + 1), "leap": True})
            if seq == 0:
                break
            inv = self.recipe(seq)
            ops = _forwards(self.state, inv, self.hidden) if inv is not None else None
            if ops is not None:
                steps.append(self._step(seq, ops, seq))
                seq -= 1
                continue
            low = max((k for k in self.snaps if k < seq), default=None)      # by its snapshots, a leap
            if low is None:
                break
            real = self.snapshot(self.snaps[low][-1])
            steps.append({**self._step(seq, _between(real, self.state), low + 1), "leap": True})
            self.state = real
            seq = low
        steps.reverse()
        return steps


def build(db: Session, game) -> dict:
    if not spec_for(game.game_type_code).replay:
        raise Refused("This game has no replay")
    if game.status != "completed":
        raise Refused("The replay opens when the game is over")
    walk = _Walk(db, game, _hidden(game.game_type_code))
    steps = walk.back()
    if not steps:
        raise Refused("CASTLE has no record of the plays of this game")
    state = walk.state
    start_log = _hand_out(_lines(db, game), steps)
    steps = _fold(steps, redo=game.game_type_code == "tm")
    turn = state["turn"]
    for s in steps:
        for op in s["ops"]:
            if op["path"] == ["turn"]:
                turn = op["value"]
        s["turn"] = turn
        s.pop("from"), s.pop("to")
        if not s["dice"]:
            s.pop("dice")
    ids = db.query(m.CastleGameCardInstance.id, m.CastleGameCardInstance.card_id,
                   m.CastleGameCardInstance.deck_type).filter(m.CastleGameCardInstance.game_id == game.id).all()
    cat = db.query(m.CastleCard).filter(m.CastleCard.id.in_({c for _, c, _ in ids})).all() if ids else []
    return {
        "game_id": game.id, "type": game.game_type_code, "start": state, "start_log": start_log, "steps": steps,
        "leaps": sum(1 for s in steps if s.get("leap")), "patched": walk.patched,
        "cards": {str(i): [c, d] for i, c, d in ids},
        "catalog": {str(c.id): {"nid": c.card_natural_id, "name": c.name, "type": c.card_type, "ops": c.ops_value,
                                "home": c.home_card_faction} for c in cat},
    }


def _hand_out(lines: list, steps: List[dict]) -> list:
    """Each journal line to the step that wrote it; those before the first one are returned."""
    start = next((s["from"] for s in steps if s["from"] is not None), None)
    if start is None:
        return lines
    before = [e for e in lines if e["sequence_number"] < start]
    i = len(before)
    last = None
    for s in steps:
        if s["to"] is None:
            continue
        last = s
        while i < len(lines) and lines[i]["sequence_number"] <= s["to"]:
            s["log"].append(lines[i])
            i += 1
    last["log"] += lines[i:]
    return before


def _undo_target(step: dict) -> Optional[int]:
    for e in step["log"]:
        if e["action_type"] == "moderator_undo":
            return int((e["action_data"] or {}).get("to_seq") or 0) or None
    return None


def _fold(steps: List[dict], redo: bool = False) -> List[dict]:
    """The steps worth stopping at: what was undone goes into the undo, and a command that
    says nothing (a setting saved, a card moved by the machinery) into the next one. redo: an undo
    itself undone gives back the plays it had taken, each its own step again, as the journal shows
    them (undo_steps.undone_ranges; audit 4, PAGEC-3)."""
    out: List[dict] = []
    was: Dict[int, tuple] = {}           # each undo's command: the steps before it, its own changes
    for s in steps:
        to = _undo_target(s)
        if redo and to is not None:
            was[s["seq"]] = (list(out), s["ops"])
        while to is not None and out and out[-1]["seq"] >= to and not out[-1].get("leap"):
            gone = out.pop()
            if gone["seq"] in was:
                out, own = list(was[gone["seq"]][0]), was[gone["seq"]][1]
                s["ops"] = own + s["ops"]
                continue
            s["ops"] = gone["ops"] + s["ops"]       # (its dice are gone with it)
        out.append(s)
    kept: List[dict] = []
    carry: List[dict] = []
    for s in out:
        s["ops"] = carry + s["ops"]
        carry = []
        if not s["log"] and not s["dice"] and not s.get("leap"):
            carry = s["ops"]
            continue
        kept.append(s)
    if carry and kept:
        kept[-1]["ops"] = kept[-1]["ops"] + carry
    return kept


# ── kept in memory: the answer of the last games watched ─────────────────────

_KEEP = 8
_cache: "OrderedDict[tuple, bytes]" = OrderedDict()
_lock = threading.Lock()        # one film at a time: a second reader waits for the first's


def body(db: Session, game) -> bytes:
    """The film as JSON, gzipped (about a tenth). The checks of ``build`` come first, kept or not."""
    if not offered(game):
        build(db, game)         # says why
        raise Refused("This game has no replay")
    last = (db.query(m.CastleCommand.seq).filter(m.CastleCommand.game_id == game.id)
            .order_by(m.CastleCommand.seq.desc()).limit(1).scalar())
    key = (game.id, last, str(game.completed_at))
    with _lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
        raw = json.dumps(build(db, game), separators=(",", ":"), ensure_ascii=False, default=str).encode("utf-8")
        out = _cache[key] = gzip.compress(raw, 6)
        while len(_cache) > _KEEP:
            _cache.popitem(last=False)
        return out

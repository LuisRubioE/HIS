"""Replay a recorded CASTLE game (Phase 1, docs/CASTLE_FASE1_DISENO.md, 5).

    cd backend && python -m app.castle.replay GAME_ID --source SOURCE_URL [--scratch SCRATCH_URL]
    cd backend && python -m app.castle.replay case CASE.json [--scratch SCRATCH_URL]
    cd backend && python -m app.castle.replay export (GAME_ID --source URL | --from HISTORY.json) --out CASE.json

1. Reads the game's history from SOURCE, read only: its genesis snapshot, its
   recorded commands, its seeds, the card catalog, the users it involves (id
   and role only) and the journal up to the snapshot.
2. Builds a scratch database from the genesis snapshot, and checks that its
   fingerprint is the snapshot's.
3. Plays every recorded command again, through the app itself (same endpoint,
   engine and recorder as the player), and compares the state's fingerprint
   after each one with the recorded one. On the first difference it stops and
   names the parts of the state that differ.

The scratch database must be empty. By default it is a new SQLite file in a
temporary folder; a Postgres scratch database is closer to production. The
source is never written.

Exit code: 0 every command reproduced, 1 a command diverged, 3 some commands
could not be replayed (and none diverged), 2 the replay could not start.
"""
import argparse
import os
import secrets
import sys
import tempfile
from typing import Any, Dict, List, Optional

# Rows the recorder lists in created_rows: on replay, each gets back the id it
# had in the original, so ids stored anywhere (game_variables included) match.
TRACKED_TABLES = (
    "castle_game_players", "castle_game_state", "castle_game_card_instances",
    "castle_shown_cards", "castle_diplomacy_phases", "castle_diplomacy_proposals",
    "castle_headlines_phases", "castle_headlines_submissions",
    "castle_edict_phases", "castle_edict_submissions",
)

# Snapshot document section -> table, in an order that respects foreign keys.
_SECTIONS = (
    ("players", "castle_game_players"),
    ("state", "castle_game_state"),
    ("cards", "castle_game_card_instances"),
    ("shown", "castle_shown_cards"),
    ("diplomacy", "castle_diplomacy_phases"),
    ("proposals", "castle_diplomacy_proposals"),
    ("headlines", "castle_headlines_phases"),
    ("headline_picks", "castle_headlines_submissions"),
    ("edicts", "castle_edict_phases"),
    ("edict_picks", "castle_edict_submissions"),
)

OK, DIVERGE, SKIP = "OK", "DIVERGE", "NOT REPLAYABLE"


# ── 1. the case, read from the source database ──────────────────────────────
def read_case(conn, game_id: int, start: Optional[str] = None) -> dict:
    """The game's history, read on an open connection (read only). With
    ``start`` (a snapshot reason, e.g. "manual") the case begins at the first
    snapshot of that kind instead of the genesis: a game frozen in the middle,
    as the code of that day wrote it."""
    from sqlalchemy import select
    from ..database import Base
    from .. import models as _his  # noqa: F401 - registers the tables
    from . import models as _cm    # noqa: F401

    t = Base.metadata.tables
    rows = lambda stmt: [dict(r._mapping) for r in conn.execute(stmt)]
    game = rows(select(t["castle_games"]).where(t["castle_games"].c.id == game_id))
    if not game:
        raise ReplayError(f"game {game_id} does not exist in the source")
    game = game[0]
    snaps = rows(select(t["castle_snapshots"])
                 .where(t["castle_snapshots"].c.game_id == game_id)
                 .order_by(t["castle_snapshots"].c.command_seq, t["castle_snapshots"].c.id))
    if not snaps:
        raise ReplayError(f"game {game_id} has no snapshot: nothing has been recorded yet")
    commands = rows(select(t["castle_commands"]).where(t["castle_commands"].c.game_id == game_id)
                    .order_by(t["castle_commands"].c.seq))
    if start:
        chosen = [s for s in snaps if s["reason"] == start]
        if not chosen:
            raise ReplayError(f"game {game_id} has no {start!r} snapshot to start from")
        genesis = chosen[0]
    else:
        genesis = start_snapshot(snaps, commands, game_id)
    rng = rows(select(t["castle_game_rng"]).where(t["castle_game_rng"].c.game_id == game_id)
               .order_by(t["castle_game_rng"].c.epoch))
    catalog = rows(select(t["castle_cards"])
                   .where(t["castle_cards"].c.game_type_code == game["game_type_code"])
                   .order_by(t["castle_cards"].c.id))
    journal = rows(select(t["castle_action_log"]).where(t["castle_action_log"].c.game_id == game_id)
                   .order_by(t["castle_action_log"].c.sequence_number))
    doc = genesis["state"]
    uids = {game["created_by_id"]}
    uids |= {p["user_id"] for p in doc.get("players", [])}
    uids |= {s["to_user_id"] for s in doc.get("shown", [])}
    uids |= {c["actor_user_id"] for c in commands if c["actor_user_id"]}
    users = rows(select(t["users"].c.id, t["users"].c.role).where(t["users"].c.id.in_(sorted(uids))))

    after = [c for c in commands if c["seq"] > genesis["command_seq"]]
    cut = min((c["log_seq_from"] for c in after if c["log_seq_from"] is not None), default=None)
    journal = [j for j in journal if cut is None or j["sequence_number"] < cut]
    for r in rng:
        r["seed"] = bytes(r["seed"])
    return {"version": CASE_VERSION, "game": game, "genesis": genesis, "commands": commands, "rng": rng,
            "catalog": catalog, "journal": journal,
            "users": [{"id": u["id"], "role": getattr(u["role"], "value", u["role"])} for u in users]}


def start_snapshot(snaps: list, commands: list, game_id: int) -> dict:
    """Where a replay can start: the genesis snapshot, unless the history has
    a gap (a command whose chain is broken: the game changed outside the log
    before it). Then the earliest snapshot that comes after the last gap: the
    'resync' snapshot the recorder keeps of the real state just before the
    broken command, or any snapshot taken after it (a new turn, or one taken
    by hand)."""
    breaks = [c["seq"] for c in commands if c["chain_ok"] is False]
    if not breaks:
        firsts = [s for s in snaps if s["reason"] == "genesis"]
        if firsts:
            return firsts[0]
        raise ReplayError(f"game {game_id} has no genesis snapshot")
    b = breaks[-1]
    ok = [s for s in snaps
          if (s["reason"] == "resync" and s["command_seq"] == b - 1) or s["command_seq"] >= b]
    if ok:
        return ok[0]
    raise ReplayError(
        f"game {game_id} changed outside the command log before command {b}, and has no snapshot "
        "after that: take one (the moderator's 'Take snapshot' button) and it can be replayed from there")


def load_case(source_url: str, game_id: int, start: Optional[str] = None) -> dict:
    from sqlalchemy import create_engine
    eng = create_engine(source_url)
    try:
        with eng.connect() as c:
            return read_case(c, game_id, start)
    finally:
        eng.dispose()


# ── case files (JSON) ────────────────────────────────────────────────────────
CASE_VERSION = 1


def _encode(x):
    from datetime import date, datetime
    from enum import Enum
    if isinstance(x, (bytes, memoryview)):
        return {"$bytes": bytes(x).hex()}
    if isinstance(x, datetime):
        return {"$dt": x.isoformat()}
    if isinstance(x, date):
        return {"$date": x.isoformat()}
    if isinstance(x, Enum):
        return x.value
    raise TypeError(f"cannot store {type(x).__name__} in a case")


def _decode(obj):
    from datetime import date, datetime
    if len(obj) == 1:
        if "$bytes" in obj:
            return bytes.fromhex(obj["$bytes"])
        if "$dt" in obj:
            return datetime.fromisoformat(obj["$dt"])
        if "$date" in obj:
            return date.fromisoformat(obj["$date"])
    return obj


def dumps_case(case: dict) -> str:
    import json
    # keys in the order they came: a command's body must go back to the
    # server exactly as the game received it (models.CastleCommand.args)
    return json.dumps(case, default=_encode, ensure_ascii=False, indent=1)


def loads_case(text: str) -> dict:
    import json
    case = json.loads(text, object_hook=_decode)
    if case.get("version") != CASE_VERSION:
        raise ReplayError(f"unknown case version {case.get('version')!r}")
    return case


def unrevealed_epochs(case: dict) -> list:
    return [r["epoch"] for r in case["rng"] if r.get("revealed_at") is None]


# ── anonymising a case ──────────────────────────────────────────────────────
# Keys whose values people write freely: messages, notes, comments, proposals.
FREE_TEXT_KEYS = frozenset({"text", "notes", "note", "comment", "message", "game_name"})


def _scrub(x, keys=FREE_TEXT_KEYS):
    if isinstance(x, dict):
        # A placeholder, not "": some endpoints refuse an empty text.
        return {k: (("[redacted]" if v else v) if k in keys and isinstance(v, str) else _scrub(v, keys))
                for k, v in x.items()}
    if isinstance(x, list):
        return [_scrub(v, keys) for v in x]
    return x


def anonymise(case: dict) -> dict:
    """No names, no e-mails, no free text: what a test case keeps in the
    repository. Its fingerprints no longer hold afterwards (texts are part of
    the state), so the export replays it once more to record the new ones."""
    import copy
    c = copy.deepcopy(case)
    g = c["game"]      # only what the replay uses: the state comes from the genesis snapshot
    c["game"] = {"id": g["id"], "game_type_code": g["game_type_code"], "created_by_id": g["created_by_id"],
                 "name": f"Replay case {g['id']}"}
    c["genesis"]["state"] = _scrub(c["genesis"]["state"])
    for j in c["journal"]:
        j["user_name"] = f"user{j['user_id']}" if j.get("user_id") else "system"
        j["action_data"] = _scrub(j.get("action_data") or {})
    for cmd in c["commands"]:
        cmd["args"] = _scrub(cmd.get("args") or {}, FREE_TEXT_KEYS | {"name"})   # e.g. the game's name
        cmd["effect"] = _scrub(cmd["effect"]) if cmd.get("effect") else cmd.get("effect")
        cmd["rng_draws"] = [["", d[1], d[2]] for d in (cmd.get("rng_draws") or [])] or None
    c["anonymised"] = True
    return c


class ReplayError(Exception):
    pass


# ── 2. the scratch database ─────────────────────────────────────────────────
def _resync_sequences(conn, tables) -> None:
    from sqlalchemy import text
    if conn.dialect.name != "postgresql":
        return
    for table in tables:
        conn.execute(text(f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
                          f"COALESCE((SELECT MAX(id) FROM {table}), 1))"))


def restore(case: dict, engine) -> None:
    from datetime import datetime, timezone
    from sqlalchemy import func, insert, inspect, select
    from ..database import Base
    from .. import models as his_models

    t = Base.metadata.tables
    if inspect(engine).has_table("users"):
        with engine.connect() as c:
            if c.execute(select(func.count()).select_from(t["users"])).scalar():
                raise ReplayError("the scratch database is not empty: give an empty one")
    Base.metadata.create_all(bind=engine)
    now = datetime.now(timezone.utc)
    doc = case["genesis"]["state"]
    roles = {u["id"]: u["role"] for u in case["users"]}
    with engine.begin() as c:
        for uid in sorted(roles):
            c.execute(insert(t["users"]).values(
                id=uid, first_name="Replay", last_name=f"User{uid}",
                email=f"replay-user-{uid}@replay.invalid", hashed_password="!",
                role=his_models.UserRole(roles[uid] or "player")))
        if case["catalog"]:
            c.execute(insert(t["castle_cards"]), case["catalog"])
        g = {k: v for k, v in doc["game"].items() if k != "deleted"}
        g.update(name=f"Replay of game {g['id']}", deleted_at=now if doc["game"].get("deleted") else None)
        c.execute(insert(t["castle_games"]).values(**g))
        for section, table in _SECTIONS:
            if doc.get(section):
                c.execute(insert(t[table]), doc[section])
        revealed = {r["epoch"]: r["revealed"] for r in doc.get("rng", [])}
        counters = {r["epoch"]: r["counter"] for r in doc.get("rng", [])}
        for r in case["rng"]:
            if r["epoch"] not in counters:
                continue            # opened after the snapshot: the replay opens it (REPLAY_SEEDS)
            c.execute(insert(t["castle_game_rng"]).values(
                game_id=g["id"], epoch=r["epoch"], seed=r["seed"], commitment=r["commitment"],
                counter=counters[r["epoch"]], revealed_at=now if revealed.get(r["epoch"]) else None))
        if case["journal"]:
            c.execute(insert(t["castle_action_log"]), case["journal"])
        _resync_sequences(c, TRACKED_TABLES + ("castle_action_log", "castle_cards", "users"))


# ── 3. playing the commands again ───────────────────────────────────────────
def _has_digest(x: Any) -> bool:
    if isinstance(x, dict):
        return "$digest" in x or "$raw" in x or any(_has_digest(v) for v in x.values())
    if isinstance(x, list):
        return any(_has_digest(v) for v in x)
    return False


def _free_edit_body(cmd: dict, gv_now: dict) -> Optional[dict]:
    """A board save as the server applied it: the merged values, no base."""
    from .effect import apply_effect
    ops = cmd["effect"] or []
    if any(op["op"] == "del" and len(op["path"]) == 1 for op in ops):
        return None                 # a whole key removed: no request expresses that
    new_gv = apply_effect(gv_now, ops)
    body = dict((cmd["args"] or {}).get("body") or {})
    body.pop("base", None)
    # Only the keys the page sent: the effect also holds what the server
    # itself added during the request (a surrender pending, an automatic
    # victory), and sending those back as if the page had would keep the
    # server from doing it again (TM: the game would not end).
    sent = set((body.get("game_variables") or {}).keys())
    keys = sent or {op["path"][0] for op in ops if op["path"]}
    if keys:
        body["game_variables"] = {k: new_gv.get(k) for k in sorted(keys) if k in new_gv}
    else:
        body.pop("game_variables", None)
    return None if _has_digest(body) else body


class _IdQueue:
    """Hands the recorded ids to the rows a command creates, in order."""
    def __init__(self):
        self.expected: Dict[str, List[int]] = {}
        self.extra: Dict[str, int] = {}

    def load(self, created_rows: Optional[dict]) -> None:
        self.expected = {t: sorted(ids) for t, ids in (created_rows or {}).items()}
        self.extra = {}

    def before_flush(self, session, flush_context, instances) -> None:
        for obj in list(session.new):
            table = getattr(obj, "__tablename__", None)
            if table not in TRACKED_TABLES or getattr(obj, "id", None) is not None:
                continue
            q = self.expected.get(table)
            if q:
                obj.id = q.pop(0)
            else:
                self.extra[table] = self.extra.get(table, 0) + 1

    def mismatch(self) -> Optional[str]:
        left = {t: len(q) for t, q in self.expected.items() if q}
        if left or self.extra:
            return f"rows created differ from the original: missing {left or 'none'}, extra {self.extra or 'none'}"
        return None


def replay(case: dict, out=print, rebase: bool = False) -> int:
    """Play the case again on the app's own database (DATABASE_URL), which
    must be the empty scratch database. Returns the exit code.

    rebase=True records, instead of checking, the fingerprints the replay
    reaches (into ``case``): how an anonymised case gets its expected values."""
    from sqlalchemy import event
    from sqlalchemy.orm import Session
    from ..database import SessionLocal, engine
    from ..auth import create_access_token
    from . import models as cm
    from .fingerprint import differing_parts, parts, state_fingerprint
    from .rng import REPLAY_SEEDS

    from fastapi.testclient import TestClient
    from ..database import Base
    from ..main import app

    gid = case["game"]["id"]
    genesis = case["genesis"]
    # The app's start-up migrations run first (they may touch data, as they
    # did on the source), then the snapshot goes in and is checked.
    Base.metadata.create_all(bind=engine)
    counts = {OK: 0, DIVERGE: 0, SKIP: 0}
    todo = [c for c in case["commands"] if c["seq"] > genesis["command_seq"]]
    ids = _IdQueue()
    listener = ids.before_flush
    with TestClient(app) as client:
        restore(case, engine)
        db = SessionLocal()
        try:
            h, _ = state_fingerprint(db, db.get(cm.CastleGame, gid))
        finally:
            db.close()
        if rebase:
            genesis["state_hash"] = h
        elif h != genesis["state_hash"]:
            out(f"game {gid}: the scratch copy of the genesis snapshot does not match it (catalog or schema changed?)")
            return 2
        out(f"game {gid} ({case['game']['game_type_code']}): {genesis.get('reason', 'genesis')} after command "
            f"{genesis['command_seq']} restored")

        for r in case["rng"]:
            REPLAY_SEEDS[(gid, r["epoch"])] = r["seed"]
        event.listen(Session, "before_flush", listener)
        tokens = {u["id"]: create_access_token({"sub": f"replay-user-{u['id']}@replay.invalid", "tv": 0})
                  for u in case["users"]}
        creator = case["game"]["created_by_id"]
        try:
            for i, cmd in enumerate(todo):
                status, why = (None, "") if rebase else _check_before(cmd, gid)
                if rebase:
                    cmd["hash_before"] = _fingerprint_now(gid)[0]
                if status is None:
                    status, why = _replay_one(client, cmd, gid, tokens, creator, ids)
                if status == OK:
                    db = SessionLocal()
                    try:
                        mine = (db.query(cm.CastleCommand).filter(cm.CastleCommand.game_id == gid)
                                .order_by(cm.CastleCommand.seq.desc()).first())
                        h_now, doc_now = state_fingerprint(db, db.get(cm.CastleGame, gid))
                    finally:
                        db.close()
                    if rebase:
                        cmd["hash_after"], cmd["hash_parts"] = h_now, parts(doc_now)
                        if mismatch := ids.mismatch():
                            status, why = DIVERGE, mismatch
                    elif h_now != cmd["hash_after"]:
                        status = DIVERGE
                        diff = differing_parts(parts(doc_now), cmd["hash_parts"] or {}) if cmd["hash_parts"] else []
                        why = ("parts that differ: " + ", ".join(diff)) if diff else "the state differs"
                    elif mismatch := ids.mismatch():
                        status, why = DIVERGE, mismatch
                    elif mine is None:
                        status, why = DIVERGE, "the replay recorded no command"
                counts[status] += 1
                out(f"  {cmd['seq']:>5} {cmd['verb']:<40} {status}{(': ' + why) if why else ''}")
                if status == DIVERGE:
                    rest = len(todo) - i - 1
                    if rest:
                        out(f"  stopped: {rest} later command(s) not replayed")
                    break
        finally:
            event.remove(Session, "before_flush", listener)
            for r in case["rng"]:
                REPLAY_SEEDS.pop((gid, r["epoch"]), None)
    out(f"game {gid}: {counts[OK]} reproduced, {counts[DIVERGE]} diverged, {counts[SKIP]} not replayable")
    if counts[DIVERGE]:
        return 1
    return 3 if counts[SKIP] else 0


def _fingerprint_now(gid: int):
    from . import models as cm
    from ..database import SessionLocal
    from .fingerprint import state_fingerprint
    db = SessionLocal()
    try:
        return state_fingerprint(db, db.get(cm.CastleGame, gid))
    finally:
        db.close()


def _check_before(cmd: dict, gid: int):
    """Is the copy where the original was when this command ran? If not, say why."""
    from . import models as cm
    from ..database import SessionLocal
    from .fingerprint import state_fingerprint
    if not cmd["hash_before"]:
        return None, ""
    db = SessionLocal()
    try:
        h, _ = state_fingerprint(db, db.get(cm.CastleGame, gid))
    finally:
        db.close()
    if h == cmd["hash_before"]:
        return None, ""
    if cmd["chain_ok"] is False:
        return DIVERGE, ("the game was changed outside the command log just before this command "
                         "(its chain is broken): that change was never recorded, so it cannot be replayed")
    return DIVERGE, "the state before this command already differs"


def _replay_one(client, cmd: dict, gid: int, tokens: dict, creator: int, ids: _IdQueue):
    from . import models as cm
    from ..database import SessionLocal

    args = cmd["args"] or {}
    verb, method = cmd["verb"], cmd["http_method"]
    if method == "SYSTEM":
        ids.load(cmd["created_rows"])
        if verb == "system.heal_orphan_cards":      # the repair made while reading the game
            r = client.get(f"/api/castle/games/{gid}", headers=_auth(tokens, creator))
            return (OK, "") if r.status_code < 400 else (DIVERGE, f"the read failed: {r.status_code}")
        if verb == "system.retire_reveal":          # retire_game_type --reveal-open
            from . import commands
            from .rng import reveal_current_epoch
            db = SessionLocal()
            try:
                game = db.get(cm.CastleGame, gid)
                commands.begin_system_command(db, game, verb, args)
                reveal_current_epoch(db, game)
                db.commit()
            finally:
                db.close()
            return OK, ""
        if verb == "system.tm_set_aside":            # setup_repair.backfill_tm_set_aside, at start-up
            from . import commands
            from .setup_repair import _tm_set_aside
            db = SessionLocal()
            try:
                game = db.get(cm.CastleGame, gid)
                commands.begin_system_command(db, game, verb, args)
                _tm_set_aside(db, game, None, "CASTLE", True, [], [])
                db.commit()
            finally:
                db.close()
            return OK, ""
        if verb == "system.tm_real_counters":        # setup_repair.backfill_tm_counters, at start-up
            from . import commands
            from .deck_engine import tm_real_counters
            db = SessionLocal()
            try:
                game = db.get(cm.CastleGame, gid)
                commands.begin_system_command(db, game, verb, args)
                tm_real_counters(db, game)
                db.commit()
            finally:
                db.close()
            return OK, ""
        return SKIP, f"system command {verb} has no replay"
    if method not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        return SKIP, f"recorded by {method}, not by a request"
    actor = cmd["actor_user_id"]
    if method == "GET" and actor not in tokens:
        actor = creator          # a read that wrote: whoever reads it writes the same
    if actor is None or actor not in tokens:
        return SKIP, "no actor recorded"
    if verb == "games.update_variables":
        db = SessionLocal()
        try:
            gv_now = dict(db.get(cm.CastleGame, gid).game_variables or {})
        finally:
            db.close()
        body = _free_edit_body(cmd, gv_now)
        if body is None:
            return SKIP, "board save that cannot be rebuilt (a key removed, or values digested)"
    else:
        body = args.get("body")
        if _has_digest(body):
            return SKIP, "its arguments were stored digested"
        if verb == "games.moderator_undo" and isinstance(body, dict):
            body = _undo_body_here(body, cmd["seq"], gid)
    path = cmd["route"]
    for k, v in {"game_id": gid, **(args.get("path") or {})}.items():
        path = path.replace("{" + k + "}", str(v)).replace("{" + k + ":path}", str(v))
    if "{" in path:
        return SKIP, f"route with unknown parameters: {path}"
    headers = _auth(tokens, actor)
    if cmd["request_id"]:
        headers["X-Castle-Request-Id"] = cmd["request_id"]      # "~dup" too: it ran, before castle/once.py
    ids.load(cmd["created_rows"])
    r = client.request(method, path, params=args.get("query") or None,
                       json=body if body is not None else None, headers=headers)
    if r.status_code >= 400:
        return DIVERGE, f"the request failed in the replay: {r.status_code} {r.text[:200]}"
    return OK, ""


def _undo_body_here(body: dict, seq: int, gid: int) -> dict:
    """The moderator's undo names decisions by their number (to_seq, expect_last). The
    copy numbers its own commands from 1 after the snapshot it starts from, so the
    same decision has a smaller number here: shifted by the gap between the two."""
    from . import models as cm
    from ..database import SessionLocal
    db = SessionLocal()
    try:
        last = (db.query(cm.CastleCommand.seq).filter(cm.CastleCommand.game_id == gid)
                .order_by(cm.CastleCommand.seq.desc()).first())
    finally:
        db.close()
    gap = seq - ((last[0] if last else 0) + 1)
    out = dict(body)
    for k in ("to_seq", "expect_last"):
        if isinstance(out.get(k), int):
            out[k] -= gap
    return out


def _auth(tokens: dict, uid: int) -> dict:
    return {"Authorization": f"Bearer {tokens[uid]}"}


# ── command line ────────────────────────────────────────────────────────────
def _bind_app_to(scratch: str) -> None:
    """The app binds its database at import: point it at the scratch one first."""
    os.environ["DATABASE_URL"] = scratch
    os.environ["SECRET_KEY"] = secrets.token_hex(32)
    os.environ["CASTLE_COMMANDS"] = "record"
    os.environ.pop("ADMIN_EMAIL", None)
    os.environ.pop("ADMIN_PASSWORD", None)


def _new_sqlite() -> str:
    return f"sqlite:///{tempfile.mkdtemp(prefix='castle-replay-')}/replay.db"


def _main_game(argv: List[str]) -> int:
    ap = argparse.ArgumentParser(prog="replay GAME_ID", description="Replay a recorded game from a database.")
    ap.add_argument("game_id", type=int)
    ap.add_argument("--source", required=True, help="database URL to read the game from (never written)")
    ap.add_argument("--scratch", help="EMPTY database URL to replay on (default: a new SQLite file)")
    a = ap.parse_args(argv)
    scratch = a.scratch or _new_sqlite()
    if scratch == a.source:
        print("the scratch database cannot be the source")
        return 2
    _bind_app_to(scratch)
    try:
        return replay(load_case(a.source, a.game_id))
    except ReplayError as e:
        print(f"cannot replay: {e}")
        return 2


def _main_case(argv: List[str]) -> int:
    ap = argparse.ArgumentParser(prog="replay case", description="Replay a case file.")
    ap.add_argument("file")
    ap.add_argument("--scratch", help="EMPTY database URL to replay on (default: a new SQLite file)")
    ap.add_argument("--rebase-to", help="record the fingerprints reached into this new case file")
    a = ap.parse_args(argv)
    _bind_app_to(a.scratch or _new_sqlite())
    try:
        with open(a.file, encoding="utf-8") as f:
            case = loads_case(f.read())
        rc = replay(case, rebase=bool(a.rebase_to))
        if a.rebase_to and rc == 0:
            with open(a.rebase_to, "w", encoding="utf-8") as f:
                f.write(dumps_case(case))
        return rc
    except ReplayError as e:
        print(f"cannot replay: {e}")
        return 2


def _run_case(path: str, *extra: str) -> tuple:
    import subprocess
    backend = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
    r = subprocess.run([sys.executable, "-m", "app.castle.replay", "case", path, *extra],
                       cwd=backend, env=env, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def export_case(case: dict, out_path: str, allow_unrevealed: bool = False, log=print) -> int:
    """Turn a game's history into an anonymised test case:
    1. the original replays exactly (else it is no baseline);
    2. it is anonymised, and replayed once more to record its fingerprints;
    3. the anonymised case replays exactly on its own."""
    hidden = unrevealed_epochs(case)
    if hidden and not allow_unrevealed:
        log(f"game {case['game']['id']} still has secret seeds (epochs {hidden}): a case would reveal its "
            "future rolls. Export it once the game has ended, or pass --allow-unrevealed for a test game.")
        return 2
    work = tempfile.mkdtemp(prefix="castle-case-")
    raw, anon = os.path.join(work, "raw.json"), os.path.join(work, "anon.json")
    with open(raw, "w", encoding="utf-8") as f:
        f.write(dumps_case(case))
    rc, out = _run_case(raw)
    if rc != 0:
        log("the original game does not replay exactly, so it cannot be a test case:\n" + out)
        return 1
    with open(anon, "w", encoding="utf-8") as f:
        f.write(dumps_case(anonymise(case)))
    rc, out = _run_case(anon, "--rebase-to", out_path)
    if rc != 0:
        log("the anonymised game did not replay:\n" + out)
        return 1
    rc, out = _run_case(out_path)
    if rc != 0:
        log("the case does not replay on its own:\n" + out)
        return 1
    log(f"case written to {out_path}")
    return 0


def _main_export(argv: List[str]) -> int:
    ap = argparse.ArgumentParser(prog="replay export", description="Make an anonymised test case of a game.")
    ap.add_argument("game_id", type=int, nargs="?")
    ap.add_argument("--source", help="database URL to read the game from (never written)")
    ap.add_argument("--from", dest="from_file", help="a history file downloaded from the admin endpoint")
    ap.add_argument("--out", required=True)
    ap.add_argument("--allow-unrevealed", action="store_true",
                    help="also export a game whose seed is still secret (test games only)")
    a = ap.parse_args(argv)
    os.environ.setdefault("DATABASE_URL", "sqlite://")      # only the models are needed here
    try:
        if a.from_file:
            with open(a.from_file, encoding="utf-8") as f:
                case = loads_case(f.read())
        elif a.source and a.game_id is not None:
            case = load_case(a.source, a.game_id)
        else:
            ap.error("give GAME_ID --source URL, or --from FILE")
        return export_case(case, a.out, a.allow_unrevealed)
    except ReplayError as e:
        print(f"cannot export: {e}")
        return 2


def main(argv: List[str]) -> int:
    if argv[:1] == ["case"]:
        return _main_case(argv[1:])
    if argv[:1] == ["export"]:
        return _main_export(argv[1:])
    return _main_game(argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

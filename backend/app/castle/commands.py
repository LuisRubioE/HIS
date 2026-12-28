"""The command log (docs/CASTLE_FASE0_DISENO.md, 5).

Every request that changes the state of a game is recorded as one row of
castle_commands, in the same transaction as the change: what was asked (verb,
arguments), by whom, which random values it drew, what it changed in
game_variables, and the fingerprint of the game state before and after. The
journal (castle_action_log) stays the narrative for people; this is the
machine record that later phases replay.

How it is captured, without touching the endpoints:

* ``command_context`` is the dependency every CASTLE game router already runs
  for its row lock. On a write request on a game it takes the lock (as
  before), then opens a CommandContext in ``db.info``: verb, arguments, actor,
  the state before.
* ``after_flush`` notes the ids of rows the command creates and the journal
  rows it writes.
* ``before_commit`` closes the command: fingerprint after, effect, random
  draws, the seed revealed if the game just ended (D11), snapshots (genesis,
  new turn), and inserts the row. A request that commits twice is still one
  command: the second commit updates the row.

Nothing is recorded when nothing changed (same fingerprint, no draws), nor for
a request that fails (its transaction, row included, is rolled back). A failure
of the recorder itself is logged and never blocks the game: the change is
committed without its command, and the next command shows the gap
(``chain_ok`` false).

Set CASTLE_COMMANDS=off to switch recording off (the lock stays).
"""
import hashlib
import json
import logging
import os
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from fastapi import Depends, HTTPException, Request
from sqlalchemy import event
from sqlalchemy.orm import Session

from ..database import get_db
from . import models as m
from .effect import diff_variables
from . import undo_steps
from .fingerprint import canonical, parts as fingerprint_parts, state_fingerprint, state_fingerprint_full
from .game_types import spec_for
from .locking import lock_game

logger = logging.getLogger(__name__)

_CTX_KEY = "castle_cmd"
_READ_KEY = "castle_read"
_REREAD_KEY = "castle_reread"
_READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
ARG_VALUE_LIMIT = 4096          # bytes of canonical JSON before a value is digested
ENV_SCHEMA = 1

# Rows whose creation is noted in created_rows (Phase 1 maps their ids on replay).
_TRACKED_TABLES = frozenset({
    "castle_game_players", "castle_game_state", "castle_game_card_instances",
    "castle_shown_cards", "castle_diplomacy_phases", "castle_diplomacy_proposals",
    "castle_headlines_phases", "castle_headlines_submissions",
    "castle_edict_phases", "castle_edict_submissions",
})


def clocks_enabled() -> bool:
    """CASTLE_CLOCKS=off stops the moderator's clocks (castle/waits.py) without a deploy."""
    return os.environ.get("CASTLE_CLOCKS", "on").strip().lower() not in ("off", "0", "false", "no")


def recording_enabled() -> bool:
    return os.getenv("CASTLE_COMMANDS", "record").strip().lower() != "off"


# ── the context of one command ──────────────────────────────────────────────
@dataclass
class CommandContext:
    game_id: int
    verb: str
    http_method: str
    route: str
    args: dict
    actor_user_id: Optional[int]
    actor_role: Optional[str]
    request_id: Optional[str]
    kind_hint: Optional[str] = None
    setup: bool = False                    # the command that created the game
    t0: float = field(default_factory=time.monotonic)
    gv_before: Any = None
    status_before: Optional[str] = None
    turn_before: Optional[int] = None
    hash_before: Optional[str] = None
    doc_before: Optional[dict] = None
    full_before: Optional[dict] = None     # the document with times, for the undo recipe
    full_after: Optional[dict] = None
    rng_epoch_before: Optional[int] = None
    rng_counter_before: int = 0
    draws: list = field(default_factory=list)
    created_rows: Dict[str, List[int]] = field(default_factory=lambda: defaultdict(list))
    log_seq_min: Optional[int] = None
    log_seq_max: Optional[int] = None
    row_id: Optional[int] = None           # set once the command row exists
    snap_turns: set = field(default_factory=set)
    finalizing: bool = False


def current(db: Session) -> Optional[CommandContext]:
    return db.info.get(_CTX_KEY)


def _rng_position(db: Session, game_id: int):
    row = (
        db.query(m.CastleGameRng.epoch, m.CastleGameRng.counter)
        .filter(m.CastleGameRng.game_id == game_id)
        .order_by(m.CastleGameRng.epoch.desc())
        .first()
    )
    return (row.epoch, int(row.counter)) if row else (None, 0)


def begin_command(db: Session, game: m.CastleGame, *, verb: str, http_method: str, route: str,
                  args: dict, actor_user_id: Optional[int] = None, actor_role: Optional[str] = None,
                  request_id: Optional[str] = None, kind: Optional[str] = None,
                  setup: bool = False) -> Optional[CommandContext]:
    """Open the command for ``game`` in this session. Does nothing if recording
    is off or a command is already open in the session."""
    if not recording_enabled() or current(db) is not None:
        return None
    ctx = CommandContext(game_id=game.id, verb=verb, http_method=http_method, route=route,
                         args=args, actor_user_id=actor_user_id, actor_role=actor_role,
                         request_id=request_id, kind_hint=kind, setup=setup)
    if not setup:
        # Everything "before" is read from the database (the fingerprint
        # document), which also holds when the command is opened just before
        # a write is flushed (_open_on_write).
        if undo_steps.enabled():
            ctx.hash_before, ctx.doc_before, ctx.full_before = state_fingerprint_full(db, game)
        else:
            ctx.hash_before, ctx.doc_before = state_fingerprint(db, game)
        g = ctx.doc_before["game"]
        ctx.gv_before = g.get("game_variables") or {}
        ctx.status_before = g.get("status")
        ctx.turn_before = g.get("current_turn")
        ctx.rng_epoch_before, ctx.rng_counter_before = _rng_position(db, game.id)
    db.info[_CTX_KEY] = ctx
    return ctx


def attach_draw_sink(db: Session, game_id: int, rng) -> None:
    """Called by rng_for: the draws of the open command's game go to the command."""
    ctx = current(db)
    if ctx is not None and ctx.game_id == game_id:
        rng.draws = ctx.draws


# ── arguments ────────────────────────────────────────────────────────────────
def _digest_value(x: Any) -> dict:
    c = canonical(x)
    return {"$digest": hashlib.sha256(c.encode("utf-8")).hexdigest(), "$size": len(c)}


def shrink(x: Any, limit: int = ARG_VALUE_LIMIT) -> Any:
    """Replace every value larger than ``limit`` bytes by its digest, keeping
    the structure of dicts (a board save keeps its small keys readable)."""
    if len(canonical(x)) <= limit:
        return x
    if isinstance(x, dict):
        return {k: shrink(v, limit) for k, v in x.items()}
    return _digest_value(x)


def _parse_body(body: bytes, content_type: str) -> Any:
    if not body:
        return None
    if "json" in (content_type or ""):
        try:
            return json.loads(body)
        except ValueError:
            pass
    return {"$raw": len(body), "$digest": hashlib.sha256(body).hexdigest()}


def _request_args(request: Request, body: bytes) -> dict:
    path = {k: v for k, v in request.path_params.items() if k != "game_id"}
    args = {}
    if path:
        args["path"] = path
    if request.query_params:
        args["query"] = dict(request.query_params)
    parsed = _parse_body(body, request.headers.get("content-type", ""))
    if parsed is not None:
        args["body"] = parsed
    return shrink(args)


def _verb_of(request: Request) -> str:
    endpoint = request.scope.get("endpoint")
    if endpoint is None:
        return f"{request.method} {request.url.path}"[:80]
    module = (getattr(endpoint, "__module__", "") or "").rsplit(".", 1)[-1]
    return f"{module}.{endpoint.__name__}"[:80]


def _route_of(request: Request) -> str:
    route = request.scope.get("route")
    return (getattr(route, "path", None) or request.url.path)[:200]


def _actor(db: Session, request: Request, game: m.CastleGame, body_args: Any):
    """(user id, role) of the caller, without ever failing the request."""
    try:
        from ..auth import decode_access_token, get_user_by_email
        from .. import models as his_models
        auth = request.headers.get("authorization", "")
        token = request.cookies.get("his_session") or (auth[7:] if auth.lower().startswith("bearer ") else None)
        if not token:
            return None, None
        user = get_user_by_email(db, decode_access_token(token).get("sub", ""))
        if user is None:
            return None, None
        # A query, NOT game.players: loading that relationship here would freeze
        # it in the session before the request adds its players (create_game
        # adds them right after the setup command opens), and the game's
        # set-up would then deal to nobody.
        owned = sorted(f for (f,) in db.query(m.CastleGamePlayer.faction)
                       .filter(m.CastleGamePlayer.game_id == game.id,
                               m.CastleGamePlayer.user_id == user.id,
                               m.CastleGamePlayer.faction.isnot(None)))
        claimed = request.query_params.get("faction")
        if not claimed and isinstance(body_args, dict):
            claimed = body_args.get("faction") if isinstance(body_args.get("faction"), str) else None
        claimed = (claimed or "").strip().lower() or None
        if claimed and claimed in owned:
            role = claimed
        elif claimed and "moderator" in owned:
            role = f"moderator:{claimed}"[:30]     # acting for that faction (castle/acting.py)
        elif len(owned) == 1:
            role = owned[0]
        elif user.role == his_models.UserRole.admin:
            role = "admin"
        else:
            role = None
        return user.id, role
    except Exception:          # noqa: BLE001 - attribution is best effort
        return None, None


# ── the dependency ───────────────────────────────────────────────────────────
async def request_body(request: Request) -> bytes:
    """The raw body of a write request (Starlette caches it, so the endpoint
    can still read it)."""
    if request.method in _READ_METHODS:
        return b""
    try:
        return await request.body()
    except Exception:          # noqa: BLE001 - e.g. a stream already consumed by a form
        return b""


def _caller(db: Session, request: Request):
    from ..auth import decode_access_token, get_user_by_email
    auth = request.headers.get("authorization", "")
    token = request.cookies.get("his_session") or (auth[7:] if auth.lower().startswith("bearer ") else None)
    return get_user_by_email(db, decode_access_token(token).get("sub", "")) if token else None


def _mark_acting(db: Session, request: Request, game_id: int) -> None:
    """A write by the moderator naming another faction in ?faction= (the
    page's "acting as") is done for that faction: the session is marked, and
    the journal says so (castle/acting.py). Not the body's "faction": there
    it may mean something else (a colony's new owner). Never fails the
    request; the route still checks who may do what."""
    try:
        claimed = (request.query_params.get("faction") or "").strip().lower()
        if not claimed or claimed == "moderator":
            return
        user = _caller(db, request)
        game = db.get(m.CastleGame, game_id) if user is not None else None
        if game is not None:
            from . import acting
            acting.seat_for(db, game, user.id, claimed)
    except Exception:          # noqa: BLE001
        logger.exception("CASTLE acting mark failed (game %s)", game_id)


# While a game's end waits for its moderator (castle/game_end.py) the players
# cannot change it; the chat stays open. The moderator may do anything: confirm,
# undo, edit, act for a power.
_OPEN_WHILE_END_PENDING = frozenset({"games.post_message", "games.game_live_ticket"})     # a ticket changes nothing


def _refuse_while_end_pending(db: Session, request: Request, game_id: int) -> None:
    game = db.get(m.CastleGame, game_id)
    if game is None or not (game.game_variables or {}).get("castle_end_pending"):
        return
    if _verb_of(request) in _OPEN_WHILE_END_PENDING:
        return
    try:
        user = _caller(db, request)
    except Exception:          # noqa: BLE001 - the route answers for a bad token
        user = None
    if user is None or db.query(m.CastleGamePlayer.id).filter(
            m.CastleGamePlayer.game_id == game_id, m.CastleGamePlayer.user_id == user.id,
            m.CastleGamePlayer.faction == "moderator").first():
        return
    raise HTTPException(409, "The game has ended: it waits for its moderator to confirm the end")


# Once the end is confirmed (or at once, without a moderator) nothing in the game changes any more,
# for its moderator neither (the owner, 28 Dec 2026): the chat, each one's own settings, and what an
# administrator does with the table itself (its name, the bin, a snapshot), never with what is on it.
_OPEN_ONCE_OVER = _OPEN_WHILE_END_PENDING | {"table.set_my_table", "table.set_presence"}
_ADMIN_ONCE_OVER = frozenset({"games.rename_game", "games.delete_game", "games.restore_deleted_game", "games.admin_snapshot"})
OVER = "This game is over and its end is final: only the chat stays open"


def _refuse_once_over(db: Session, request: Request, game_id: int) -> None:
    if db.query(m.CastleGame.status).filter(m.CastleGame.id == game_id).scalar() != "completed":
        return
    verb = _verb_of(request)
    if verb in _OPEN_ONCE_OVER:
        return
    if verb in _ADMIN_ONCE_OVER:
        try:
            user = _caller(db, request)
        except Exception:      # noqa: BLE001 - the route answers for a bad token
            return
        if user is None or getattr(user.role, "value", user.role) == "admin":
            return
    raise HTTPException(409, OVER)


def _refuse_deleted(db: Session, request: Request, game_id: int) -> None:
    """A deleted game waits up to 30 days for an administrator to restore it: until then no route
    but that one reads or changes it (audit 4, COMPAT-3)."""
    if _verb_of(request) == "games.restore_deleted_game":
        return
    if (db.query(m.CastleGame.id).filter(m.CastleGame.id == game_id, m.CastleGame.deleted_at.is_not(None))
            .first() is not None):
        raise HTTPException(404, "Game not found")


def _once(db: Session, request: Request, game_id: int, body: bytes) -> None:
    """The same request again (the browser's own resend) gets the first one's answer (castle/once.py)."""
    from . import once
    if not request.headers.get(once.HEADER):
        return
    try:
        user = _caller(db, request)
    except Exception:          # noqa: BLE001 - the route answers for a bad token
        return
    once.begin(db, request, game_id, user, body)


def command_context(request: Request, body: bytes = Depends(request_body),
                    db: Session = Depends(get_db)) -> None:
    """Router dependency: the game's row lock, then the command's context.

    A read (GET) costs next to nothing: it only notes what it is, and becomes a command
    if, and when, it is about to write (_open_on_write)."""
    raw = request.path_params.get("game_id")
    if raw is None:
        return
    try:
        game_id = int(raw)
    except (TypeError, ValueError):
        return
    if request.method in _READ_METHODS:
        _refuse_deleted(db, request, game_id)
        if recording_enabled():
            db.info[_READ_KEY] = (game_id, request)
        return
    lock_game(db, game_id)
    _once(db, request, game_id, body)
    _refuse_deleted(db, request, game_id)
    _refuse_once_over(db, request, game_id)
    _refuse_while_end_pending(db, request, game_id)
    _mark_acting(db, request, game_id)
    if not recording_enabled():
        return
    try:
        game = db.get(m.CastleGame, game_id)
        if game is None:
            return
        args = _request_args(request, body)
        user_id, role = _actor(db, request, game, args.get("body"))
        begin_command(
            db, game, verb=_verb_of(request), http_method=request.method, route=_route_of(request),
            args=args, actor_user_id=user_id, actor_role=role,
            request_id=(request.headers.get("x-castle-request-id") or None),
        )
    except Exception:          # noqa: BLE001 - recording never blocks the game
        logger.exception("CASTLE command context failed (game %s)", game_id)
        db.info.pop(_CTX_KEY, None)


def begin_setup_command(db: Session, game: m.CastleGame, request: Optional[Request]) -> None:
    """The command that creates a game (POST /games has no game_id in its path,
    so the dependency cannot open it). Call right after the game row is flushed."""
    try:
        user_id = role = None
        args: dict = {}
        if request is not None:
            body = getattr(request, "_body", b"") or b""
            args = _request_args(request, body)
            user_id, _ = _actor(db, request, game, args.get("body"))
            role = "creator"
        begin_command(db, game, verb="games.create_game", http_method="POST",
                      route=_route_of(request) if request is not None else "/api/castle/games",
                      args=args, actor_user_id=user_id, actor_role=role,
                      request_id=(request.headers.get("x-castle-request-id") if request is not None else None),
                      kind="setup", setup=True)
    except Exception:          # noqa: BLE001
        logger.exception("CASTLE setup command failed (game %s)", game.id)
        db.info.pop(_CTX_KEY, None)


def begin_system_command(db: Session, game: m.CastleGame, verb: str, args: Optional[dict] = None) -> None:
    """A change the server makes on its own, outside a write request (it takes
    the game's lock first, like a request would)."""
    lock_game(db, game.id)
    try:
        begin_command(db, game, verb=verb, http_method="SYSTEM", route="-", args=args or {},
                      actor_role="system", kind="system")
    except Exception:          # noqa: BLE001
        logger.exception("CASTLE system command failed (game %s)", game.id)
        db.info.pop(_CTX_KEY, None)


# ── closing the command ─────────────────────────────────────────────────────
def _kind(ctx: CommandContext, game: m.CastleGame) -> str:
    if ctx.kind_hint:
        return ctx.kind_hint
    if "/admin/" in ctx.route:
        return "admin"
    if ctx.actor_role == "moderator":
        return "moderator"
    if ctx.verb in spec_for(game.game_type_code).free_edit_verbs:
        return "free_edit"
    return "action"


_catalog_cache: Dict[str, tuple] = {}
_CATALOG_TTL = 600.0


def invalidate_catalog_cache() -> None:
    _catalog_cache.clear()


def _catalog_digest(db: Session, game_type: str) -> str:
    hit = _catalog_cache.get(game_type)
    if hit and time.monotonic() - hit[1] < _CATALOG_TTL:
        return hit[0]
    from .fingerprint import _row
    rows = [_row(c) for c in db.query(m.CastleCard)
            .filter(m.CastleCard.game_type_code == game_type).order_by(m.CastleCard.id)]
    d = hashlib.sha256(canonical(rows).encode("utf-8")).hexdigest()[:16]
    _catalog_cache[game_type] = (d, time.monotonic())
    return d


def _env(db: Session, game: m.CastleGame) -> dict:
    return {
        "code": os.getenv("RAILWAY_GIT_COMMIT_SHA") or os.getenv("GIT_COMMIT") or "unknown",
        "catalog": _catalog_digest(db, game.game_type_code),
        "schema": ENV_SCHEMA,
    }


def _snapshot(db: Session, game_id: int, command_seq: int, reason: str, doc: dict, h: str) -> None:
    db.add(m.CastleSnapshot(game_id=game_id, command_seq=command_seq, reason=reason,
                            state=doc, state_hash=h))


def take_snapshot(db: Session, game: m.CastleGame, reason: str = "manual") -> m.CastleSnapshot:
    """Keep the game's full state as it is now (after its last command)."""
    db.flush()
    h, doc = state_fingerprint(db, game)
    last = (db.query(m.CastleCommand.seq).filter(m.CastleCommand.game_id == game.id)
            .order_by(m.CastleCommand.seq.desc()).first())
    snap = m.CastleSnapshot(game_id=game.id, command_seq=last.seq if last else 0, reason=reason,
                            state=doc, state_hash=h)
    db.add(snap)
    db.flush()
    return snap


def _record(db: Session, ctx: CommandContext) -> None:
    from . import rng as rng_mod

    game = db.get(m.CastleGame, ctx.game_id)
    if game is None:
        return

    # D11: the game has just ended: publish its seed. Whatever path ended it.
    if ctx.status_before != "completed" and game.status == "completed":
        rng_mod.reveal_current_epoch(db, game)
        db.flush()

    if ctx.full_before is not None:
        hash_after, doc_after, ctx.full_after = state_fingerprint_full(db, game)
    else:
        hash_after, doc_after = state_fingerprint(db, game)
    epoch_after, counter_after = _rng_position(db, game.id)
    changed = hash_after != ctx.hash_before or bool(ctx.draws)
    if not changed and ctx.row_id is None:
        return

    ops = diff_variables(ctx.gv_before or {}, game.game_variables or {})
    effect = shrink(ops, 64 * 1024) if ops else None
    rng_from = ctx.rng_counter_before if epoch_after == ctx.rng_epoch_before else 0
    duration = int((time.monotonic() - ctx.t0) * 1000)
    created = {k: v for k, v in ctx.created_rows.items() if v} or None

    if ctx.row_id is None:
        prev = (
            db.query(m.CastleCommand)
            .filter(m.CastleCommand.game_id == game.id)
            .order_by(m.CastleCommand.seq.desc())
            .first()
        )
        seq = (prev.seq + 1) if prev else 1
        if prev is None and not ctx.setup and ctx.doc_before is not None:
            # The first command recorded for a game that existed before Phase 0:
            # its history becomes reproducible from here.
            _snapshot(db, game.id, 0, "genesis", ctx.doc_before, ctx.hash_before)
        chain_ok = None
        if prev is not None and prev.hash_after and ctx.hash_before:
            chain_ok = prev.hash_after == ctx.hash_before
        if chain_ok is False and ctx.doc_before is not None:
            # The game changed outside the log since the previous command. Keep
            # the real state before this one: a replay can start again from it.
            _snapshot(db, game.id, seq - 1, "resync", ctx.doc_before, ctx.hash_before)
        request_id = ctx.request_id[:64] if ctx.request_id else None
        if request_id and db.query(m.CastleCommand.id).filter(
                m.CastleCommand.game_id == game.id, m.CastleCommand.request_id == request_id).first():
            request_id = f"{request_id[:52]}~dup{seq}"     # one id for two different requests: keep both, flag it
        game.state_version = (game.state_version or 0) + 1
        row = m.CastleCommand(
            game_id=game.id, seq=seq, kind=_kind(ctx, game), verb=ctx.verb,
            http_method=ctx.http_method, route=ctx.route, args=ctx.args, effect=effect,
            actor_user_id=ctx.actor_user_id, actor_role=ctx.actor_role, request_id=request_id,
            state_version=game.state_version, hash_before=ctx.hash_before, hash_after=hash_after,
            hash_parts=fingerprint_parts(doc_after),
            chain_ok=chain_ok, rng_epoch=epoch_after, rng_from=rng_from if epoch_after is not None else None,
            rng_to=counter_after if epoch_after is not None else None,
            rng_draws=list(ctx.draws) or None, created_rows=created,
            log_seq_from=ctx.log_seq_min, log_seq_to=ctx.log_seq_max,
            env=_env(db, game), duration_ms=duration,
        )
        db.add(row)
        db.flush()
        ctx.row_id = row.id
        if ctx.setup:
            _snapshot(db, game.id, seq, "genesis", doc_after, hash_after)
            ctx.snap_turns.add(game.current_turn)
    else:
        row = db.get(m.CastleCommand, ctx.row_id)
        if row is None:
            return
        row.hash_after = hash_after
        row.hash_parts = fingerprint_parts(doc_after)
        row.effect = effect
        row.rng_epoch = epoch_after
        row.rng_to = counter_after if epoch_after is not None else None
        row.rng_draws = list(ctx.draws) or None
        row.created_rows = created
        row.log_seq_from, row.log_seq_to = ctx.log_seq_min, ctx.log_seq_max
        row.duration_ms = duration

    if (ctx.turn_before is not None and game.current_turn != ctx.turn_before
            and game.current_turn not in ctx.snap_turns):
        _snapshot(db, game.id, row.seq, "turn", doc_after, hash_after)
        ctx.snap_turns.add(game.current_turn)
    db.flush()


# Tables whose rows are a game's state (the journal is not: a read that only
# writes to the journal is not a command).
_STATE_TABLES = _TRACKED_TABLES | {"castle_games", "castle_game_rng"}


def reread_for_write(session: Session) -> bool:
    """A read (GET) about to write: it read the game without the lock, and another command may have
    been saved since. Lock the game first and forget what was read: True, and the caller looks again.
    False when there is nothing to do: a command holds the lock from its beginning."""
    read = session.info.get(_READ_KEY)
    if read is None or session.info.get(_CTX_KEY) is not None or session.info.get(_REREAD_KEY) or session.dirty or session.new:
        return False
    session.info[_REREAD_KEY] = True
    lock_game(session, read[0])
    session.expire_all()
    return True


@event.listens_for(Session, "before_flush")
def _open_on_write(session: Session, flush_context, instances) -> None:
    """A read that is about to write to a game's state becomes a command
    (kind "read"): lock the game, take the state before from the database,
    which does not have the change yet, and record it like any other."""
    if session.info.get(_CTX_KEY) is not None:
        return
    read = session.info.get(_READ_KEY)
    if read is None:
        return
    touched = [o for o in list(session.new) + list(session.dirty) + list(session.deleted)
               if getattr(o, "__tablename__", None) in _STATE_TABLES]
    if not touched:
        return
    game_id, request = read
    session.info.pop(_READ_KEY, None)
    try:
        with session.no_autoflush:
            lock_game(session, game_id)
            game = session.get(m.CastleGame, game_id)
            if game is None:
                return
            args = _request_args(request, b"")
            user_id, role = _actor(session, request, game, None)
            begin_command(session, game, verb=_verb_of(request), http_method=request.method,
                          route=_route_of(request), args=args, actor_user_id=user_id, actor_role=role,
                          request_id=None, kind="read")
    except Exception:          # noqa: BLE001 - recording never blocks the game
        logger.exception("CASTLE read command failed (game %s)", game_id)
        session.info.pop(_CTX_KEY, None)


@event.listens_for(Session, "after_flush")
def _after_flush(session: Session, flush_context) -> None:
    ctx = session.info.get(_CTX_KEY)
    if ctx is None:
        return
    for obj in session.new:
        table = getattr(obj, "__tablename__", None)
        if table == "castle_action_log":
            if getattr(obj, "game_id", None) == ctx.game_id and obj.sequence_number is not None:
                s = obj.sequence_number
                ctx.log_seq_min = s if ctx.log_seq_min is None else min(ctx.log_seq_min, s)
                ctx.log_seq_max = s if ctx.log_seq_max is None else max(ctx.log_seq_max, s)
        elif table in _TRACKED_TABLES and getattr(obj, "id", None) is not None:
            ctx.created_rows[table].append(obj.id)


@event.listens_for(Session, "before_commit")
def _before_commit(session: Session) -> None:
    ctx = session.info.get(_CTX_KEY)
    if ctx is None or ctx.finalizing:
        return
    ctx.finalizing = True
    try:
        session.flush()        # the command's own changes; an error here is the request's
        # Values worked out from the state (VP...), in line before the state is
        # recorded (castle/derived.py). Never blocks the game.
        try:
            game = session.get(m.CastleGame, ctx.game_id)
            if game is not None:
                with session.begin_nested():
                    from .derived import refresh as _refresh_derived
                    _refresh_derived(session, game)
        except Exception:      # noqa: BLE001
            logger.exception("CASTLE derived values not refreshed (game %s)", ctx.game_id)
        try:
            with session.begin_nested():
                _record(session, ctx)
        except Exception:      # noqa: BLE001 - never block the game on the recorder
            logger.exception("CASTLE command not recorded (game %s, %s)", ctx.game_id, ctx.verb)
        # The undo recipe apart (docs/CASTLE_DESHACER_DISENO.md): if it fails, that
        # command cannot be undone, and nothing else changes; the command is recorded.
        if ctx.row_id is not None and ctx.full_after is not None:
            try:
                with session.begin_nested():
                    seq = session.get(m.CastleCommand, ctx.row_id).seq
                    undo_steps.record(session, ctx.game_id, seq, ctx.full_before, ctx.full_after)
            except Exception:  # noqa: BLE001
                logger.exception("CASTLE undo recipe not kept (game %s, %s)", ctx.game_id, ctx.verb)
        # The game has just ended: nothing is undone any more, and its recipes go
        # (docs/CASTLE_DESHACER_DISENO.md, 7.4), unless its replay is made of them (castle/film.py).
        if ctx.status_before != "completed":
            try:
                game = session.get(m.CastleGame, ctx.game_id)
                if game is not None and game.status == "completed" and not undo_steps.kept_for_replay(game):
                    with session.begin_nested():
                        undo_steps.prune(session, ctx.game_id)
            except Exception:  # noqa: BLE001
                logger.exception("CASTLE undo recipes not pruned (game %s)", ctx.game_id)
        # The moderator's clocks: whom the table waits for now (castle/waits.py)
        if ctx.row_id is not None and clocks_enabled():
            begun = []
            try:
                with session.begin_nested():
                    from . import waits
                    begun = waits.update(session, ctx.game_id)
            except Exception:  # noqa: BLE001
                logger.exception("CASTLE clocks not updated (game %s)", ctx.game_id)
            if begun:          # "Your move", to whom it now waits for; its failure is its own
                try:
                    with session.begin_nested():
                        waits.notify(session, ctx.game_id, begun, ctx.actor_user_id)
                except Exception:  # noqa: BLE001
                    logger.exception("CASTLE: your-move push not sent (game %s)", ctx.game_id)
    finally:
        ctx.finalizing = False


@event.listens_for(Session, "after_soft_rollback")
def _after_rollback(session: Session, previous_transaction) -> None:
    # Cached generators hold rows the rollback may have discarded: re-read them.
    session.info.pop("castle_rng", None)

"""The moderator's clocks: how long the table waits for each faction (the owner,
21 Dec 2026). Only the game's moderator sees them.

After every recorded command the recorder asks the game whom the table waits
for now (TM: deck_engine.tm_waiting, the bar at the top of the page) and keeps
one row per faction and stretch of waiting (castle_waits): it opens when the
faction starts being waited for and closes when it no longer is. When several
are waited for at once (the Headline cards, the negotiation) each one's clock
runs. The moderator, when waited for, has a row too; a moment whose waiting is
private (a response window, a moment for response cards) has a row marked PRIVATE,
which the moderator's clocks leave out and only its own player ever reads.

The same rows say, in My Games, which tables wait for a member (mine, below), and a
player who starts being waited for gets a push of their own (notify; 25 Dec 2026).

Not game state: no fingerprint, no undo (the time spent was spent), no replay.
Never blocks the game: any failure here is logged and forgotten.
"""
import logging
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional

from sqlalchemy.orm import Session

from . import models as m

logger = logging.getLogger(__name__)


def _tm(db: Session, game) -> Optional[dict]:
    from .deck_engine import tm_waiting
    return tm_waiting(db, game)


def _ie(db: Session, game) -> Optional[dict]:
    """IE (phase IE-1): only a game with the sequence on has someone to wait for;
    before it the players play in parallel (games/ie/sequence_db.py)."""
    from .games.ie.sequence_db import waiting
    return waiting(db, game)


WAITING: Dict[str, Callable] = {"tm": _tm, "ie": _ie}


def waiting_now(db: Session, game) -> Optional[dict]:
    """{"phase", "who", "what"} as the game says, computed inside a savepoint that is
    rolled back: reading it may create a phase lazily, and that must not ride
    along after the command was recorded."""
    fn = WAITING.get(game.game_type_code)
    if fn is None or game.status != "active":
        return None
    sp = db.begin_nested()
    try:
        w = fn(db, game)
        return dict(w) if w else None
    finally:
        sp.rollback()


# The phase of a private row: "private:Battle". Nobody but its player learns of it.
PRIVATE = "private:"


def is_private(row) -> bool:
    return (row.phase or "").startswith(PRIVATE)


def everyone_of(w: Optional[dict]) -> Dict[str, dict]:
    """{faction: {"phase", "what"}} of what waiting_now said: whom it names, and those of its "also"."""
    out: Dict[str, dict] = {}
    for x in [w or {}, *((w or {}).get("also") or [])]:
        for f in x.get("who") or []:
            if isinstance(f, str) and f:
                out.setdefault(f, {"phase": x.get("phase"), "what": x.get("what")})
    return out


def private_now(game) -> List[dict]:
    """[{"faction", "phase", "what"}] of what only its own player is told: a card window of a battle,
    a card held for Witchcraft (games/tm/open_questions.py), the moment for response cards round an
    impulse (games/tm/windows.py); and a passage asked of them, which stops nobody. Only the game's
    variables are read."""
    if game.game_type_code == "ie" and game.status == "active":        # its response and combat cards
        from .games.ie import responses as _resp
        return _resp.private_now(game)
    if game.game_type_code != "tm" or game.status != "active":
        return []
    out = _private_cards(game)
    from .games.tm import impulses as _imp, passage as _PS
    for r in _PS.state(game.game_variables or {}, game.current_turn or 1).get("requests") or []:      # 2.4, 16.8
        if r.get("status") != "open" or r.get("passage") not in _PS.PASSAGES:
            continue
        for f in r.get("holders") or []:
            if f not in (r.get("answers") or {}) and not any(x["faction"] == f for x in out):
                out.append({"faction": f, "phase": "Passage",
                            "what": f"an answer to {_imp.label(r.get('asker'))}: passage through {_PS.PASSAGES[r['passage']]['name']}"})
    return out


def _private_cards(game) -> List[dict]:
    from .deck_engine import tm_gate
    from .games.tm import impulses as _imp, open_questions as _oq
    gv, turn = game.game_variables or {}, game.current_turn or 1
    q = _oq.first(gv, turn)
    if q:
        return [{"faction": f, "phase": q["phase"], "what": q["mine"]} for f in q["who"]] if q["private"] else []
    g = tm_gate(gv, turn)
    if not g:
        return []
    what = (f"response cards after {_imp.label(g['next'])}'s last action" if g.get("kind") == "action"
            else f"response cards before {_imp.label(g['next'])}'s impulse begins")
    return [{"faction": f, "phase": "Action Phase", "what": what} for f in g.get("waiting") or []]


def update(db: Session, game_id: int, now: Optional[datetime] = None) -> List[dict]:
    """Opens and closes the rows; the waits that begin now: [{"faction", "phase", "what"}]."""
    game = db.get(m.CastleGame, game_id)
    if game is None or game.game_type_code not in WAITING:
        return []
    now = now or datetime.now(timezone.utc)
    w = (waiting_now(db, game) if game.status == "active" else None) or {}
    game = db.get(m.CastleGame, game_id)            # the savepoint's rollback expired it
    who = {f: ((x["phase"] or "")[:40] or None, (x["what"] or "")[:200] or None) for f, x in everyone_of(w).items()}
    hidden = {p["faction"]: p for p in private_now(game) if p["faction"] not in who}
    begun: List[dict] = []
    rows = db.query(m.CastleWait).filter(m.CastleWait.game_id == game_id, m.CastleWait.ended_at.is_(None)).all()
    have, have_hidden = set(), set()
    for r in rows:
        if is_private(r):
            if r.faction in hidden and r.phase == (PRIVATE + hidden[r.faction]["phase"])[:40]:
                have_hidden.add(r.faction)
            else:
                r.ended_at = now
        elif r.faction in who:
            have.add(r.faction)
            phase, what = who[r.faction]
            # what is asked now, of the same wait ("a card, or a pass", then "the rest of the
            # impulse"). IE's rows keep their phase: the negotiation's time is read from it.
            if (r.phase or None) == phase or game.game_type_code == "tm":
                if (r.phase, r.what) != (phase, what):
                    r.phase, r.what = phase, what
        else:
            r.ended_at = now
    for f in sorted(set(who) - have):
        phase, what = who[f]
        db.add(m.CastleWait(game_id=game_id, faction=f[:30], phase=phase, what=what, turn=game.current_turn, started_at=now))
        begun.append({"faction": f, "phase": phase, "what": what})
    for f in sorted(set(hidden) - have_hidden):
        p = hidden[f]
        db.add(m.CastleWait(game_id=game_id, faction=f[:30], phase=(PRIVATE + p["phase"])[:40], what=p["what"][:200],
                            turn=game.current_turn, started_at=now))
        begun.append(dict(p))
    db.flush()
    return begun


def catch_up(db: Session) -> int:
    """When the server starts: a new version may wait for another player than the one before it wrote
    down, and a table that stands still would keep naming the wrong one in My Games and in the reminders
    (audit 4, COMPAT-5). Nobody is told now. Returns how many games changed."""
    from . import live
    from .commands import lock_game
    ids = [i for (i,) in db.query(m.CastleGame.id).filter(
        m.CastleGame.status == "active", m.CastleGame.deleted_at.is_(None),
        m.CastleGame.game_type_code.in_(list(WAITING))).order_by(m.CastleGame.id)]
    # a table that has not moved since the clocks exist has no rows: of_games asks the game itself
    ids = [i for i in ids if db.query(m.CastleWait.id).filter(m.CastleWait.game_id == i).first()]
    changed = 0
    is_open = lambda i: {(r.faction, r.phase, r.what) for r in db.query(m.CastleWait).filter(
        m.CastleWait.game_id == i, m.CastleWait.ended_at.is_(None))}
    for i in ids:
        try:
            lock_game(db, i)
            before = is_open(i)
            update(db, i)
            changed += is_open(i) != before
            live.quiet(db)
            db.commit()
        except Exception:      # noqa: BLE001 - each on its own; never stops the start
            logger.exception("CASTLE clocks not brought up to date (game %s)", i)
            db.rollback()
    return changed


def notify(db: Session, game_id: int, begun: List[dict], actor_user_id: Optional[int] = None) -> None:
    """A push of their own to each player the table starts to wait for: once a wait, and never
    to whoever made the move that brought it round to themselves. Private windows too: it
    goes to that player alone. A game whose end waits for the moderator asks nothing of anyone."""
    from . import push_dispatcher as _pd
    if not begun or not _pd.is_configured():
        return
    game = db.get(m.CastleGame, game_id)
    if game is None or game.deleted_at is not None or (game.game_variables or {}).get("castle_end_pending"):
        return
    seats = {}
    for p in game.players:
        if p.faction and p.user_id and p.user_id != actor_user_id:
            seats.setdefault(p.faction, p.user_id)
    told = set()
    for w in begun:
        uid = seats.get(w["faction"])
        if uid and uid not in told:
            told.add(uid)
            _pd.push_your_move(db, game, uid, w.get("phase") or "", w.get("what") or "")


ENDING = {"phase": "End of the game", "what": "to confirm the end of the game"}


def _utc(t: Optional[datetime]) -> Optional[datetime]:
    return t.replace(tzinfo=timezone.utc) if t is not None and t.tzinfo is None else t


FALLBACK_MAX = 6


def _as_rows(db: Session, game) -> list:
    try:
        w = waiting_now(db, game) or {}
        found = ([(f, x["phase"] or "", x["what"] or "") for f, x in everyone_of(w).items()]
                 + [(p["faction"], PRIVATE + p["phase"], p["what"]) for p in private_now(game)])
    except Exception:   # noqa: BLE001
        logger.exception("CASTLE: whom game %s waits for", game.id)
        return []
    return [m.CastleWait(faction=f, phase=ph, what=wh) for f, ph, wh in found]


def of_games(db: Session, games: list, user_id: int) -> Dict[int, dict]:
    """{game id: {"my_wait", "waiting_for"}} for the lists of games. my_wait: what the table
    asks of this member's own seats, and since when, or None; waiting_for: whom it waits for
    as the top bar of the game tells everybody (never a private window). One query."""
    live = {g.id: g for g in games if g.game_type_code in WAITING and g.status == "active" and g.deleted_at is None}
    if not live:
        return {}
    rows: Dict[int, list] = {}
    for r in (db.query(m.CastleWait).filter(m.CastleWait.game_id.in_(list(live)), m.CastleWait.ended_at.is_(None))
              .order_by(m.CastleWait.started_at)):
        rows.setdefault(r.game_id, []).append(r)
    # a table that has not moved since the clocks exist has no rows yet: asked of the game itself
    # (a few at most; its first command writes them)
    bare = [gid for gid in live if gid not in rows]
    if bare:
        known = {i for (i,) in db.query(m.CastleWait.game_id).filter(m.CastleWait.game_id.in_(bare)).distinct()}
        for gid in [i for i in bare if i not in known][:FALLBACK_MAX]:
            rows[gid] = _as_rows(db, live[gid])
    out = {}
    for gid, g in live.items():
        mine = {p.faction for p in g.players if p.user_id == user_id and p.faction}
        if (g.game_variables or {}).get("castle_end_pending"):
            out[gid] = {"waiting_for": ["moderator"],
                        "my_wait": dict(ENDING, factions=["moderator"], since=None) if "moderator" in mine else None}
            continue
        opened = [(r.faction, (r.phase or "").removeprefix(PRIVATE), r.what, _utc(r.started_at), is_private(r))
                  for r in rows.get(gid, [])]
        own = [x for x in opened if x[0] in mine]
        out[gid] = {
            "waiting_for": [x[0] for x in opened if not x[4]],
            "my_wait": {"factions": [x[0] for x in own], "phase": own[0][1], "what": own[0][2] or "",
                        "since": own[0][3].isoformat() if own[0][3] else None} if own else None,
        }
    return out


def open_for(db: Session, user_id: int) -> List[dict]:
    """The tables that wait for this member, the longest wait first."""
    # the games by id: a DISTINCT over whole rows fails on Postgres (their JSON columns have no equality)
    seats = db.query(m.CastleGamePlayer.game_id).filter(m.CastleGamePlayer.user_id == user_id)
    games = (db.query(m.CastleGame)
             .filter(m.CastleGame.id.in_(seats), m.CastleGame.deleted_at.is_(None),
                     m.CastleGame.status == "active", m.CastleGame.game_type_code.in_(list(WAITING))).all())
    of = of_games(db, games, user_id)
    out = [dict(of[g.id]["my_wait"], id=g.id, name=g.name, game_type_code=g.game_type_code, turn=g.current_turn)
           for g in games if (of.get(g.id) or {}).get("my_wait")]
    return sorted(out, key=lambda x: (x["since"] is not None, x["since"] or "", x["id"]))


def _secs(a: datetime, b: datetime) -> float:
    if a.tzinfo is None:
        a = a.replace(tzinfo=timezone.utc)
    if b.tzinfo is None:
        b = b.replace(tzinfo=timezone.utc)
    return max((b - a).total_seconds(), 0.0)


def clocks(db: Session, game, now: Optional[datetime] = None) -> dict:
    """What the moderator's panel shows: each faction's total, the last stretch that
    ended for a player, and whom the table waits for right now, since when."""
    now = now or datetime.now(timezone.utc)
    rows = (db.query(m.CastleWait).filter(m.CastleWait.game_id == game.id)
            .order_by(m.CastleWait.started_at).all())
    rows = [r for r in rows if not is_private(r)]
    per: Dict[str, dict] = {}
    for r in rows:
        d = _secs(r.started_at, r.ended_at or now)
        p = per.setdefault(r.faction, {"faction": r.faction, "total": 0.0, "count": 0, "longest": 0.0})
        p["total"] += d
        p["count"] += 1
        p["longest"] = max(p["longest"], d)
    closed = [r for r in rows if r.ended_at is not None and r.faction != "moderator"]
    last = max(closed, key=lambda r: r.ended_at, default=None)
    current = [{"faction": r.faction, "phase": r.phase, "what": r.what, "since": r.started_at.isoformat(),
                "seconds": _secs(r.started_at, now)} for r in rows if r.ended_at is None]
    order = [p.faction for p in game.players if p.faction and p.faction != "moderator"]
    totals = sorted(per.values(), key=lambda p: (order.index(p["faction"]) if p["faction"] in order else 99))
    extra = {}
    if game.game_type_code == "ie":
        # B-8: this turn's negotiation time, shown to the moderator (never cut): games/ie/negotiation.py
        from .games.ie import negotiation as _ieneg
        gate = _ieneg.enabled(game.game_variables or {})
        extra["negotiation"] = _ieneg.elapsed(rows, game.current_turn, now, gate,
                                              _ieneg.over_at(db, game) if gate else None)
    return {
        **extra,
        "now": now.isoformat(),
        "totals": [dict(p, total=round(p["total"]), longest=round(p["longest"])) for p in totals],
        "last": ({"faction": last.faction, "phase": last.phase, "what": last.what,
                  "seconds": round(_secs(last.started_at, last.ended_at)), "ended": last.ended_at.isoformat()}
                 if last else None),
        "current": [dict(c, seconds=round(c["seconds"])) for c in current],
    }

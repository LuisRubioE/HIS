"""The end of a game, confirmed by its moderator (docs/CASTLE_DESHACER_DISENO.md, 6).

Every path that ends a game goes through finish():

- a game WITHOUT a moderator ends at once, exactly as before;
- a game WITH a moderator does not end yet: the end waits in game_variables
  (castle_end_pending) and the game is frozen for the players
  (commands.command_context refuses their writes, chat aside). Nothing is
  revealed yet: not the seed (the recorder publishes it when the status becomes
  "completed"), not what the end reveals (IE's National Goals at the last turn).
  The moderator confirms (confirm(), then everything happens as it did before),
  or undoes the decision that ended the game (its recipe takes the pending end
  away with the rest), or, in TM, reverts the victory.

With CASTLE_UNDO=off the end is immediate for every game, as before.
"""
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from . import models as m
from . import undo_steps

PENDING = "castle_end_pending"


def has_moderator(game: m.CastleGame) -> bool:
    return any(p.faction == "moderator" and p.user_id for p in game.players)


def pending(game: m.CastleGame) -> Optional[dict]:
    return (game.game_variables or {}).get(PENDING)


def _set_gv(game: m.CastleGame, gv: dict) -> None:
    game.game_variables = gv
    flag_modified(game, "game_variables")


def finish(db: Session, game: m.CastleGame, turn: int, user_id: Optional[int], user_name: str,
           entry: Optional[dict], reveal: Optional[str] = None, why: str = "") -> bool:
    """The game has ended. entry: its game_completed journal line (None: none, as
    for a TM automatic victory, whose tm_victory line says it). reveal: what the
    end reveals ("ie_ng"). True: completed now; False: waiting for the moderator."""
    if has_moderator(game) and undo_steps.enabled():
        gv = dict(game.game_variables or {})
        gv[PENDING] = {"turn": turn, "entry": entry, "reveal": reveal, "why": why}
        _set_gv(game, gv)
        from .deck_engine import _log
        _log(db, game.id, turn, user_id, user_name, "game_end_pending", {"why": why, **(entry or {})})
        return False
    _close(db, game, turn, user_id, user_name, entry, reveal)
    return True


def _close(db: Session, game: m.CastleGame, turn: int, user_id: Optional[int], user_name: str,
           entry: Optional[dict], reveal: Optional[str]) -> None:
    from .deck_engine import _ie_reveal_all_ng, _log
    game.status = "completed"
    game.completed_at = datetime.now(timezone.utc)
    if reveal == "ie_ng":
        n = _ie_reveal_all_ng(db, game, turn, user_id, user_name)
        if entry is not None:
            entry = dict(entry, ng_revealed=n)
        # IE-8: the end of turn 7 scores (2.2.1), now that the NGs are shown; games with ie_seq only
        from .games.ie import victory_db as _iev
        _iev.score(db, game, turn, "end", user_id, user_name)
    if entry is not None:
        _log(db, game.id, turn, user_id, user_name, "game_completed", entry)


def confirm(db: Session, game: m.CastleGame, user_id: Optional[int], user_name: str) -> dict:
    """The moderator confirms the pending end: the game ends as it would have."""
    p = pending(game)
    if not p:
        raise ValueError("No end of the game is waiting for confirmation")
    if game.status != "active":
        raise ValueError("The game is not in progress")
    gv = dict(game.game_variables or {})
    gv.pop(PENDING, None)
    _set_gv(game, gv)
    from .deck_engine import _log
    turn = int(p.get("turn") or game.current_turn or 1)
    _log(db, game.id, turn, user_id, user_name, "game_end_confirmed", {"why": p.get("why")})
    _close(db, game, turn, user_id, user_name, p.get("entry"), p.get("reveal"))
    return p


def drop(game: m.CastleGame) -> None:
    """The pending end goes away (TM: the moderator reverts the victory)."""
    gv = dict(game.game_variables or {})
    if gv.pop(PENDING, None) is not None:
        _set_gv(game, gv)

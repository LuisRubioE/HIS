"""The moderator acting for a faction.

The holder of a faction's seat acts for himself. The holder of the game's
moderator seat may act for any faction, when a player is absent or a step
must be put right: every server action a player can take, the moderator can
take in his name. A site admin has no such power: he may be playing the game.

When the moderator acts for a faction, the request's session carries the
mark, and every journal line written in that request says so: the name
reads "<moderator> (the moderator, for <Faction>)" and its data holds
by_moderator=<faction>. One listener does it for every journal writer, so no
route can forget it. The session is made for one request (database.get_db),
so the mark never outlives it.
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy import event
from sqlalchemy.orm import Session

from . import models as cm

KEY = "castle_acting_for"


def mark(db: Session, faction: str) -> None:
    db.info[KEY] = faction


def acting_for(db: Session) -> Optional[str]:
    return db.info.get(KEY)


def is_moderator(game: cm.CastleGame, user_id: int) -> bool:
    return any(p.user_id == user_id and p.faction == "moderator" for p in game.players)


def tm_manual_only_moderator(game: cm.CastleGame, user_id: int, what: str) -> None:
    """Tanto Monta: the server does by the rules what these hand tools did (draws,
    gifts, random discards, cards out of the discard, settlements and loot); a
    player may not use them, only the moderator's seat (a site admin is no
    exception). Raises HTTPException 403."""
    if game is not None and game.game_type_code == "tm" and not is_moderator(game, user_id):
        from fastapi import HTTPException
        raise HTTPException(403, f"In Tanto Monta only the moderator may {what} by hand: "
                                 "CASTLE does it by the rules")


def ie_closed_to(game: cm.CastleGame, user_id: int) -> bool:
    """Imperial Elegy with everything automatic (sequence.closed): what this player may not do by hand."""
    if game is None or game.game_type_code != "ie" or is_moderator(game, user_id):
        return False
    from .games.ie.sequence import closed
    return closed(game.game_variables)


def ie_manual_only_moderator(game: cm.CastleGame, user_id: int, what: str) -> None:
    """The hand tools of IE, for the moderator alone where the server does it by the rules. Raises 403."""
    if ie_closed_to(game, user_id):
        from fastapi import HTTPException
        raise HTTPException(403, f"In this game only the moderator may {what} by hand: "
                                 "CASTLE does it by the rules")


def manual_only_moderator(game: cm.CastleGame, user_id: int, what: str) -> None:
    """The hand tools the games share (draws, gifts, discards...): tm_ and ie_manual_only_moderator."""
    tm_manual_only_moderator(game, user_id, what)
    ie_manual_only_moderator(game, user_id, what)


def tm_still_played(game: cm.CastleGame, user_id: int) -> None:
    """Tanto Monta: a game that is over changes no more, but for its moderator's corrections.
    Raises HTTPException 400."""
    if game.status != "active" and not is_moderator(game, user_id):
        from fastapi import HTTPException
        raise HTTPException(400, "Game is not active")


def seat_for(db: Session, game: cm.CastleGame, user_id: int,
             faction: Optional[str]) -> Optional[cm.CastleGamePlayer]:
    """The confirmed seat of `faction` that this user may act for: his own,
    or any faction's when he holds the moderator seat (the session is then
    marked). None if neither."""
    if not faction or faction == "moderator":
        return None
    seat = next((p for p in game.players if p.faction == faction and p.status == "confirmed"), None)
    if seat is None:
        return None
    if seat.user_id == user_id:
        return seat
    if is_moderator(game, user_id):
        mark(db, faction)
        return seat
    return None


def seat_of(game: cm.CastleGame, user_id: int,
            faction: Optional[str]) -> Optional[cm.CastleGamePlayer]:
    """seat_for without marking the session: for helpers with no session at
    hand. A write naming the faction in ?faction= is marked anyway
    (commands.command_context)."""
    if not faction or faction == "moderator":
        return None
    seat = next((p for p in game.players if p.faction == faction and p.status == "confirmed"), None)
    if seat is None:
        return None
    return seat if (seat.user_id == user_id or is_moderator(game, user_id)) else None


def label(faction: str) -> str:
    return faction.replace("_", " ").title()


@event.listens_for(Session, "before_flush")
def _stamp(session: Session, _ctx, _instances) -> None:
    f = session.info.get(KEY)
    if not f:
        return
    for obj in session.new:
        if not isinstance(obj, cm.CastleActionLog):
            continue
        data = dict(obj.action_data or {})
        if data.get("by_moderator"):
            continue
        data["by_moderator"] = f
        obj.action_data = data
        tag = f" (the moderator, for {label(f)})"
        if obj.user_name and not obj.user_name.endswith(tag):
            obj.user_name = (obj.user_name + tag)[:200]

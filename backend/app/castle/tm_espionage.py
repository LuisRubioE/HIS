"""TM-074 Espionage before the Headlines (first option of the card).

The rules live in castle/games/tm/espionage.py, apart from the database, and
reach the game through a port (castle/games/tm/espionage_db.py). This module
keeps the names and signatures the rest of CASTLE has always called (the
routes, the War Segment, the Headlines, the card play check).

State: game_variables.tm_esp_private (the decision; scrubbed from every API
response), tm_espionage (public once announced), tm_espionage_forced (the
instance the target must not play as an event).
"""
from typing import Optional

from sqlalchemy.orm import Session

from . import models
from .games.tm import espionage as rules
from .games.tm.espionage_db import DbPort

ESPIONAGE, PRIVATE, ORDER = rules.ESPIONAGE, rules.PRIVATE, rules.ORDER
forced_instance = rules.forced_instance        # reads the game's variables only


def _inst(db, game) -> Optional[models.CastleGameCardInstance]:
    return DbPort(db, game)._esp()


def holder(db, game) -> Optional[str]:
    """The faction holding Espionage now (before the Headlines), if any."""
    return rules.holder(DbPort(db, game))


def window_open(db, game) -> bool:
    return rules.window_open(DbPort(db, game))


def ask_now(db, game) -> bool:
    return rules.ask_now(DbPort(db, game))


def decide(db: Session, game, faction: str, use: bool, target: Optional[str]) -> dict:
    return rules.decide(DbPort(db, game), faction, use, target)


def ready(db: Session, game) -> bool:
    """May the Headline Phase open? (no pending decision, no pending pick)"""
    return rules.ready(DbPort(db, game))


def maybe_run(db: Session, game, uid=None, uname="system") -> bool:
    """Called when only the Headlines are left: announce a 'yes'. True if it started."""
    return rules.maybe_run(DbPort(db, game), uid, uname)


def pick(db: Session, game, faction: str, card_id: int, uid=None, uname="") -> dict:
    return rules.pick(DbPort(db, game), faction, card_id, uid, uname)


def view(db: Session, game, me: Optional[str]) -> dict:
    return rules.view(DbPort(db, game), me)


def t1_ready(db: Session, game, faction: str, espionage: Optional[dict], uid=None, uname="") -> dict:
    """Turn 1: each player confirms he is ready for the Headlines; the holder
    of Espionage gives his answer with it, so his turn looks like the others'."""
    return rules.t1_ready(DbPort(db, game), faction, espionage, uid, uname)

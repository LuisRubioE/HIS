"""TM Diplomacy Phase, after the Negotiation Segment (9.3, 9.4): the Ransom and
War Segments.

The rules live in castle/games/tm/diplomacy.py, apart from the database, and
reach the game through a port (castle/games/tm/diplomacy_db.py). This module
keeps the names and signatures the rest of CASTLE has always called (the
routes, the Spring and Headline phases, Espionage, the turn's chart).
"""
from typing import Optional

from sqlalchemy.orm import Session

from . import models
from .games.tm import diplomacy as rules
from .games.tm.diplomacy_db import DbPort

MAJORS, MINORS, ORDER = rules.MAJORS, rules.MINORS, rules.ORDER
MINOR_LINES, INFL_START, MAIN_POWER = rules.MINOR_LINES, rules.INFL_START, rules.MAIN_POWER
WAR_PREPARATIONS, NAMES = rules.WAR_PREPARATIONS, rules.NAMES
player_of = rules.player_of


def _gv(game) -> dict:
    return game.game_variables or {}


# ── the chart, as the rest of CASTLE reads it ───────────────────────────────

def powers_of(game: models.CastleGame, player: str) -> list:
    return rules.powers_of(_gv(game), player)


def _markers(game) -> list:
    return rules.markers(_gv(game))


def _minors(game) -> dict:
    return rules.minors(_gv(game))


def relation(game, a: str, b: str) -> Optional[str]:
    """'war', 'allied' or None between a major and another power."""
    return rules.relation(_gv(game), a, b)


def chart_snapshot(game) -> dict:
    return rules.chart_snapshot(_gv(game))


def dow_options(db: Session, game: models.CastleGame, player: str) -> list:
    return rules.dow_options(DbPort(db, game), player)


def unrest_options(game, power: str) -> list:
    return rules.unrest_options(_gv(game), game.current_turn or 1, power)


# ── the segments ────────────────────────────────────────────────────────────

def state(db: Session, game: models.CastleGame, uid=None, uname="system") -> Optional[dict]:
    return rules.state(DbPort(db, game), uid, uname)


def done(db: Session, game: models.CastleGame) -> bool:
    """May the Headline Phase open?"""
    return rules.done(DbPort(db, game))


def ransom(db: Session, game, player: str, lid: str, action: str, pay: Optional[str] = None,
           card_id: Optional[int] = None, key: Optional[str] = None, uid=None, uname="") -> dict:
    return rules.ransom(DbPort(db, game), player, lid, action, pay, card_id, key, uid, uname)


def benefit(db: Session, game, player: str, lid: str, action: str, spaces: Optional[list] = None,
            uid=None, uname="") -> dict:
    return rules.benefit(DbPort(db, game), player, lid, action, spaces, uid, uname)


def declare(db: Session, game, player: str, decls: list, pay: list, uid=None, uname="",
            espionage: Optional[dict] = None) -> dict:
    return rules.declare(DbPort(db, game), player, decls, pay, uid, uname, espionage)


def muslim_join(db: Session, game, player: str, join: bool, uid=None, uname="") -> dict:
    return rules.muslim_join(DbPort(db, game), player, join, uid, uname)


def intervene(db: Session, game, player: str, yes: bool, uid=None, uname="") -> dict:
    return rules.intervene(DbPort(db, game), player, yes, uid, uname)


def skip(db: Session, game, uid=None, uname="") -> dict:
    """Moderator: close both segments (when the players did them by hand)."""
    return rules.skip(DbPort(db, game), uid, uname)


def check(db: Session, game, player: str, decls: list, pay: list) -> int:
    """What the declarations cost; ValueError if they could not be made now (tm_plans)."""
    if not decls:
        raise ValueError("Say on whom")
    return rules.check_declarations(DbPort(db, game), player, decls, pay)["total"]


def ahead(db: Session, game, me: str) -> Optional[dict]:
    """What the player may decide before his turn of the War Segment comes, or None:
    {"none_only"} while the negotiations go on (whom he may attack is not known yet)."""
    if game.game_type_code != "tm" or (game.current_turn or 1) < 2 or not DbPort(db, game).has_player(me):
        return None
    st = rules.state(DbPort(db, game))
    if st is None:
        ph = db.query(models.CastleDiplomacyPhase).filter_by(game_id=game.id, turn_number=game.current_turn, status="active").first()
        return {"none_only": True} if ph is not None else None
    return {} if rules.to_declare(st, me) else None


def view(db: Session, game, me: Optional[str]) -> Optional[dict]:
    out = rules.view(DbPort(db, game), me)
    if out is None and me and ahead(db, game, me):
        # the negotiations go on: he may already say that he will declare no war (tm_plans)
        out = {"turn": game.current_turn, "stage": "negotiation", "captives": [], "war": None, "names": rules.NAMES,
               "ahead": {"none_only": True}}
    return out

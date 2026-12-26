"""TM Spring Phase, after the Headline Event Segment (10): Naval Escort and
Troop Deployment.

The rules live in castle/games/tm/spring.py, apart from the database, and
reach the game through a port (castle/games/tm/spring_db.py). This module
keeps the names and signatures the rest of CASTLE has always called (the
routes, the Headlines when they end).
"""
from typing import Optional

from sqlalchemy.orm import Session

from . import models
from .games.tm import spring as rules
from .games.tm.spring_db import DbPort

ORDER, NAMES, EXPLORER, NAV_POWERS = rules.ORDER, rules.NAMES, rules.EXPLORER, rules.NAV_POWERS
MULTI, COMPANION, WAR_PREP = rules.MULTI, rules.COMPANION, rules.WAR_PREP

# what reads the map only: the game itself is enough
deploy_powers = rules.deploy_powers
home_keys_with_troops = rules.home_keys_with_troops
formation_limit = rules.formation_limit
destinations = rules.destinations
explored_oceans = rules.explored_oceans
naval_options = rules.naval_options
state = rules.state
active = rules.active


def _then_gate(db: Session, game, out):
    """The deployments over, the Action Phase begins: a moment before its first impulse for
    whoever asked for one (TM-058, TM-060), as before every other (deck_engine.tm_open_gate)."""
    if not rules.active(game):
        from . import deck_engine
        deck_engine.tm_open_gate(db, game)
    return out


def start(db: Session, game: models.CastleGame, uid=None, uname="system"):
    """Called when the Headlines end."""
    return _then_gate(db, game, rules.start(DbPort(db, game), uid, uname))


def naval_move(db: Session, game, player: str, frm: Optional[str], to: Optional[str], uid=None, uname="") -> dict:
    return _then_gate(db, game, rules.naval_move(DbPort(db, game), player, frm, to, uid, uname))


def play_war_preparations(db: Session, game, player: str, power: str, key: str, uid=None, uname="") -> dict:
    return rules.play_war_preparations(DbPort(db, game), player, power, key, uid, uname)


def deploy_all(db: Session, game, player: str, plans: list, uid=None, uname="") -> dict:
    return _then_gate(db, game, rules.deploy_all(DbPort(db, game), player, plans, uid, uname))


def plague_losses(db: Session, game, player: str, losses: dict, uid=None, uname="") -> dict:
    return _then_gate(db, game, rules.plague_losses(DbPort(db, game), player, losses, uid, uname))


def skip_all(db: Session, game, uid=None, uname="") -> dict:
    return _then_gate(db, game, rules.skip_all(DbPort(db, game), uid, uname))


current = rules._current


def powers_to_deploy(game, player: str) -> list:
    st = rules.state(game) or {"done": {}}
    return [p for p in rules.deploy_powers(game, player) if not st["done"].get(f"troops:{p}")]


def _headlines_on(db: Session, game) -> bool:
    hp = db.query(models.CastleHeadlinesPhase).filter_by(game_id=game.id, turn_number=game.current_turn or 1).first()
    return hp is not None and hp.status not in ("completed", "skipped")


def ahead_parts(db: Session, game, me: str) -> list:
    """What the player may decide before his turn of the Spring comes (tm_plans): from the
    Headline Phase on, when the Diplomacy Phase is over."""
    port = DbPort(db, game)
    if game.game_type_code != "tm" or not port.has_player(me) or (rules.state(game) is None and not _headlines_on(db, game)):
        return []
    return rules.ahead_parts(port, me)


def ahead(db: Session, game, me: str) -> dict:
    return rules.ahead(DbPort(db, game), me) if ahead_parts(db, game, me) else {}


def check_naval(db: Session, game, player: str, frm, to) -> None:
    rules.check_naval(DbPort(db, game), player, frm, to)


def check_troops(db: Session, game, player: str, plans: list) -> None:
    rules.check_deployments(DbPort(db, game), rules.state(game) or {"done": {}}, player, plans)


def view(db: Session, game, me: Optional[str]) -> Optional[dict]:
    out = rules.view(DbPort(db, game), me)
    if out is None and me:
        more = ahead(db, game, me)
        if more:                         # the Headlines go on: he may already decide his Spring
            out = {"turn": game.current_turn or 1, "stage": "headlines", "order": [], "current": None,
                   "done": {}, "names": NAMES, "ahead": more}
    return out

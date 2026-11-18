"""Values the server works out from a game's state, after every write.

Anything that follows from the board (VP from keys and spaces, and soon hand
sizes) used to be worked out by each browser and saved, and browsers that
disagreed (an old tab, a map that failed to load) overwrote each other. They
are the server's now: the command recorder calls ``refresh`` just before each
write command is committed (castle/commands.py, before_commit), so every
route is covered, the server's own changes and the turn advance included, and
the state the recorder keeps is the corrected one.
"""
import logging

logger = logging.getLogger(__name__)


def refresh(db, game) -> dict:
    """Bring a game's derived values in line with its state. Returns what changed."""
    code = getattr(game, "game_type_code", None)
    if code == "tm":
        from .tm_vp import refresh as tm
        return {"vp": tm(db, game)}
    if code == "pip":
        from .pip_vp import refresh as pip
        return {"vp": pip(db, game)}
    return {}

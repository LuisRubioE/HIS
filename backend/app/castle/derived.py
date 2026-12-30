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


def _sea_battles(db, game, out: dict) -> bool:
    """The naval battles of the wars that have just begun (9.4), up to the first that asks something; once
    they are over, what waited for them: a headline's impulse (10) and the decisions taken ahead (tm_plans)."""
    from .games.tm import naval as N
    from .games.tm.engagement_db import DbPort
    from .tm_plans import run as tm_plans
    fought = False
    for _ in range(8):                                       # a war declared ahead may begin another
        if not (game.game_variables or {}).get(N.SEA_WARS):
            break
        fought = N.outbreaks(DbPort(db, game, None, "system")) or fought
        if (game.game_variables or {}).get(N.SEA_WARS):      # one is open, or waits for another question
            break
        from .routers.headlines import resume
        resume(db, game)
        out["plans"] += tm_plans(db, game)
    return fought


def refresh(db, game) -> dict:
    """Bring a game's derived values in line with its state. Returns what changed."""
    code = getattr(game, "game_type_code", None)
    out = {}
    if code == "tm":
        # what a player decided ahead of his turn (no war, his Spring deployment...), now that it has come
        from .tm_plans import run as tm_plans
        out["plans"] = tm_plans(db, game)
        # counters of no power, left by the Death of Ferrante before 26 Dec 2026, made real (21.7)
        from .deck_engine import tm_real_counters
        out["counters"] = tm_real_counters(db, game)
        # the sieges first (a broken siege moves units and may capture leaders)
        from .games.tm.sieges import refresh as tm_sieges
        out["sieges"] = tm_sieges(db, game)
        # what asks nothing any more: the ships that have left a lost port, the Plague's losses of another turn
        from .games.tm.open_questions import tidy
        was = game.game_variables or {}
        kept = tidy(was, game.current_turn or 1)
        out["questions"] = kept is not was
        if out["questions"]:
            from .deck_engine import _tm_save_gv
            _tm_save_gv(db, game, kept)
        # 13.1: a naval leader alone in an unfortified space the enemy has entered, to the Turn Track
        from .games.tm.naval import clear_alone
        out["naval_leaders"] = clear_alone(db, game)
        # Ferdinand's counter on the side the Spanish ruler calls for (20.5)
        from .deck_engine import tm_ferdinand_sync
        out["ferdinand"] = tm_ferdinand_sync(db, game)
        # after the Catalan surrender, a Spanish hex marker on a Catalan home space is idle
        from .deck_engine import tm_catalan_tidy
        out["catalan_markers"] = tm_catalan_tidy(game)
        # Rome, the home keys, the treaties read from the map, the automatic victory
        from .deck_engine import tm_watch_map
        tm_watch_map(db, game)
        # 9.4: two powers now at war with ships in the same Sea Zone fight there at once
        # (before the dice below: a battle of an 18.1 event belongs to its step)
        out["sea_battle"] = _sea_battles(db, game, out)
        # 10: the Headline whose rank has come, and the Spring decided ahead once the last is over
        from .routers.headlines import run as tm_headlines
        out["headlines"] = tm_headlines(db, game)
        if out["headlines"]:
            out["sea_battle"] = _sea_battles(db, game, out) or out["sea_battle"]
            out["plans"] += tm_plans(db, game)
        # the Winter's Plague and militia dice, held back while an 18.1 event waited for an answer
        from .deck_engine import tm_winter_resume
        # the Winter itself, held back while something of the Action Phase waited for its answer (11.1)
        from .deck_engine import tm_phase_settle
        out["winter_dice"] = tm_phase_settle(db, game) or tm_winter_resume(db, game)
        if out["winter_dice"]:
            out["plans"] += tm_plans(db, game)                   # 18.6 comes after them
        # 18.5: the Plague markers off the map once its losses are taken
        from .deck_engine import tm_plague_over
        out["plague_over"] = tm_plague_over(db, game)
        from .tm_vp import refresh as tm
        out["vp"] = tm(db, game)
    if code == "cos":
        from .games.cos.noble_cards import tidy as cos_tidy
        out["nobles"] = cos_tidy(db, game)
    if code == "pip":
        from .pip_vp import refresh as pip
        out["vp"] = pip(db, game)
    if code == "ie":
        # IE's key and power projection markers first: the hand sizes read the keys
        from .ie_tracks import refresh as ie_tracks
        out["ie_tracks"] = ie_tracks(db, game)
    if code in ("tm", "ie"):
        from .hand_sizes import refresh as hands
        out["hand_sizes"] = hands(db, game)
    return out

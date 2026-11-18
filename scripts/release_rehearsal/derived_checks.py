"""Values the server works out from the board ("derived values").

When a release moves a value from the browser to the server (TM VP in
November 2026; PIP VP and TM/IE hand sizes next), the first write to a game
after the release replaces the stored value with the server's. This file says,
for each game of the copy, what the stored value is and what the NEW code will
make it, so the owner knows beforehand which live games will change and by how
much.

Adding a check is one function: decorate it with ``@check(name, game_types)``.
It receives the game (a dict: id, game_type_code, status, current_turn,
game_variables), its players (dicts: id, faction, user_id, current_vp,
cards_next_turn, status) and the ORM game object (read-only session), and
returns a list of
``{"faction", "field", "stored", "derived"}``. It runs inside app_bridge.py
with the NEW code importable as ``app``; import what you need inside the
function. Raise ``Unavailable`` when the code it needs does not exist.
"""
from typing import Callable, Dict, List, Tuple

CHECKS: List[Tuple[str, Tuple[str, ...], Callable]] = []


class Unavailable(Exception):
    pass


def check(name: str, game_types: Tuple[str, ...]):
    def deco(fn):
        CHECKS.append((name, tuple(game_types), fn))
        return fn
    return deco


def _vp_rows(players, want):
    return [{"faction": p["faction"], "field": "current_vp", "stored": p["current_vp"], "derived": want[p["faction"]]}
            for p in players if p["faction"] in want]


@check("tm_vp", ("tm",))
def tm_vp(game: dict, players: List[dict], orm_game=None) -> List[dict]:
    """TM VP from the map (castle/tm_vp.py): every write to an active TM game
    sets current_vp to ``totals(gv, turn)``."""
    try:
        from app.castle import tm_vp as mod
    except ImportError as e:
        raise Unavailable(str(e))
    return _vp_rows(players, mod.totals(game.get("game_variables") or {}, game.get("current_turn") or 1))


@check("pip_vp", ("pip",))
def pip_vp(game: dict, players: List[dict], orm_game=None) -> List[dict]:
    """PIP VP from the board (castle/pip_vp.py): every write to an active PIP
    game whose map has been saved sets current_vp to ``totals(gv)``."""
    try:
        from app.castle import pip_vp as mod
    except ImportError as e:
        raise Unavailable(str(e))
    gv = game.get("game_variables") or {}
    if not isinstance(gv.get("pip_markers"), list):
        return []          # refresh leaves a game whose map was never saved alone
    return _vp_rows(players, mod.totals(gv))


def _hand_sizes(fn_name: str, players: List[dict], orm_game) -> List[dict]:
    try:
        from app.castle import hand_sizes as mod
    except ImportError as e:
        raise Unavailable(str(e))
    fn = getattr(mod, fn_name, None)
    if fn is None:
        raise Unavailable(f"hand_sizes.{fn_name} does not exist")
    want = fn(orm_game)
    if not isinstance(want, dict):
        raise Unavailable(f"hand_sizes.{fn_name} returned {type(want).__name__}, not a dict")
    return [{"faction": p["faction"], "field": "cards_next_turn", "stored": p["cards_next_turn"],
             "derived": want[p["faction"]]} for p in players if p["faction"] in want]


@check("tm_hand_sizes", ("tm",))
def tm_hand_sizes(game: dict, players: List[dict], orm_game=None) -> List[dict]:
    """TM hand sizes, once the server works them out (castle/hand_sizes.py)."""
    return _hand_sizes("tm_hand_sizes", players, orm_game)


@check("ie_hand_sizes", ("ie",))
def ie_hand_sizes(game: dict, players: List[dict], orm_game=None) -> List[dict]:
    """IE hand sizes, once the server works them out (castle/hand_sizes.py)."""
    return _hand_sizes("ie_hand_sizes", players, orm_game)


def run_all(game: dict, players: List[dict], orm_game=None) -> Dict[str, dict]:
    """Every check that applies to this game: {name: {"ok", "values" | "error"}}."""
    out = {}
    for name, types, fn in CHECKS:
        if game.get("game_type_code") not in types:
            continue
        try:
            vals = fn(game, players, orm_game)
            for v in vals:
                v["changes"] = v["stored"] != v["derived"]
                try:
                    v["delta"] = v["derived"] - v["stored"]
                except TypeError:
                    v["delta"] = None
            out[name] = {"ok": True, "values": vals}
        except Unavailable as e:
            out[name] = {"ok": False, "unavailable": True, "error": str(e)}
        except Exception as e:  # noqa: BLE001 - a crash in a check is a finding, not a tool failure
            out[name] = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    return out

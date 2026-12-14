"""TM: undoing the last action taken from the impulse menu.

The owner's ruling (11 Dec 2026): an action may be undone only when undoing it
gives away nothing. Not one that rolled or drew at random (a Nao is drawn
from the force pool), nor one that let anybody answer (a move may draw a
response card, and seeing that nobody played one is information): moves are
never undone. What the menu carries out is none of those, so its last action
may be undone by the player who took it (or by the moderator for them), while
nothing at all has happened in the game since; a player's private settings do
not count.

When an action is taken, the state keeps under KEY the operations that turn
the state after it back into the state before it (effect.diff_variables, a
few hundred bytes) and a fingerprint of the state after it. Undoing replays
those operations, and only while the fingerprint still matches: any later
change anywhere in the game's variables (another action, a move, a card, a
roll) makes the record stale, and it is never offered again.
"""
import hashlib
from typing import Optional

from ...effect import apply_effect, diff_variables
from ...fingerprint import canonical

KEY = "tm_undo"


class Refused(Exception):
    pass


# a player's private settings (the response card windows) change nothing in the
# game: saving them must not make the last action stale (12 Dec 2026)
SETTINGS = ("tm_window_cfg", "tm_resp_cfg", "tm_pass_plan")


def _bare(gv: dict) -> dict:
    return {k: v for k, v in (gv or {}).items() if k != KEY}


def _hash(gv: dict) -> str:
    return hashlib.sha256(canonical({k: v for k, v in _bare(gv).items() if k not in SETTINGS}).encode()).hexdigest()


def record(before: dict, after: dict, *, player: str, turn: int, label: str, where: str, cp: int) -> dict:
    """The state after the action, with what undoes it."""
    out = _bare(after)
    out[KEY] = {"by": player, "turn": turn, "label": label, "where": where, "cp": cp,
                "hash": _hash(out), "back": diff_variables(out, _bare(before))}
    return out


def clear(gv: dict) -> dict:
    """The state with no action to undo (an action that may not be undone)."""
    return _bare(gv) if KEY in (gv or {}) else gv


def offer(gv: dict, turn: int, player: str) -> Optional[dict]:
    """What this player may undo now: {label, where, cp}, or None."""
    u = (gv or {}).get(KEY)
    if not u or u.get("by") != player or u.get("turn") != turn or u.get("hash") != _hash(gv):
        return None
    return {"label": u["label"], "where": u["where"], "cp": u["cp"]}


def undo(gv: dict, turn: int, player: str) -> (dict, dict):
    """(the state before the action, what was undone). Refused when it may not be."""
    u = (gv or {}).get(KEY)
    if not u or u.get("by") != player:
        raise Refused("There is no action of yours to undo")
    if u.get("turn") != turn or u.get("hash") != _hash(gv):
        raise Refused("Something has happened in the game since that action: it can no longer be undone")
    back = apply_effect(_bare(gv), u["back"])
    return back, {"label": u["label"], "where": u["where"], "cp": u["cp"]}

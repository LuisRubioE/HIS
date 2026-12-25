"""TM 21.8, Tunis and the Pirates of Djerba, on the server.

"Control of the independent space of Tunis grants the controlling power an
independent corsair naval unit from Djerba to use as its own naval unit
(including its corsair characteristic) as long as it maintains control of that
space. At the start of each turn, receive this corsair as a free reinforcement
in Tunis if it has been sunk. The moment the mandatory event Algiers Regency is
played, immediately remove this corsair unit from the game. The possible piracy
VPs obtained by this corsair count against the 6 piracy VPs that each player can
obtain with Naos or naval squadrons."

The counter waits in its printed box while nobody holds Tunis. With a holder it
carries their "lent_to" mark, as a squadron on loan does (9.2), so it moves,
fights, pirates and winters as theirs; the mark does not end with the loans
(18.4) but with the control of Tunis. `sync` runs on every save of the game and
only acts when the holder changes, so a moderator may put the counter anywhere.
"""
from __future__ import annotations

from typing import Optional

CTYPE = "tunis.ns"
BOX = "djerba"
TUNIS = "tunis"


def is_it(m) -> bool:
    return isinstance(m, dict) and m.get("kind") == "unit" and m.get("ctype") == CTYPE


def holder(gv: dict, turn: int) -> Optional[str]:
    """The power whose ship it is: the controller of Tunis, by the name of its fleet; None while
    Tunis is independent."""
    from . import engagement as E
    from . import naval as N
    q = E.board(gv, turn).controller(TUNIS)
    return N.fleet(gv, turn, q) if q and E.player_of(q) else None


def sync(gv: dict, turn: int) -> dict:
    """The counter follows the control of Tunis (the same gv when there is nothing to do)."""
    ms = gv.get("tm_markers")
    if not isinstance(ms, list) or not any(is_it(m) for m in ms):
        return gv
    if gv.get("algiers_regency"):
        return dict(gv, tm_markers=[m for m in ms if not is_it(m)])
    to, out = holder(gv, turn), []
    for m in ms:
        if is_it(m) and not m.get("boarded") and (m.get("lent_to") or None) != to:      # boarded: captured (TM-049)
            m = {k: v for k, v in m.items() if k != "lent_to"}
            if not to:
                m["space"] = BOX
            else:
                m["lent_to"] = to
                if m.get("space") in (None, BOX):
                    m["space"] = TUNIS
        out.append(m)
    return dict(gv, tm_markers=out) if out != ms else gv


def new_turn(gv: dict, turn: int) -> tuple:
    """(gv, whether it came back): the start of a turn, before the Turn Track is emptied. Sunk, it
    returns to Tunis for whoever holds it, or to its box."""
    ms = gv.get("tm_markers")
    if not isinstance(ms, list) or gv.get("algiers_regency"):
        return gv, False
    if any(is_it(m) and m.get("space") != "turn_track" for m in ms):
        return gv, False
    to = holder(gv, turn)
    new = {"kind": "unit", "space": TUNIS if to else BOX, "ctype": CTYPE, "v": 1, "face": "C"}
    if to:
        new["lent_to"] = to
    return dict(gv, tm_markers=[m for m in ms if not is_it(m)] + [new]), bool(to)

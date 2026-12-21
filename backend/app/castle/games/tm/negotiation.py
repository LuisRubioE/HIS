"""TM Negotiation Segment: the players say when they are Ready (the owner, 21 Dec 2026).

The Diplomacy panel's announcements go in impulse order, the Muslim player
first; before them the players negotiate freely (chat, a call). So that the
table's clocks (castle/waits.py) do not charge that time to the Muslim player
alone, each player says when he has finished negotiating. Once every player
but one is Ready the negotiation is over (one player alone has no one left to
negotiate with) and the announcements begin: from then on the table waits for
the current announcer.

The gate is a setting of the game, game_variables.tm_negotiation_gate: on for
the games created from 21 Dec 2026 (deck_engine._tm_initial_setup), off for the
older ones, so a game in progress plays on as it did; the moderator may switch
it either way. The moderator may also end the negotiation at once, and is
never held by it.

State: game_variables.tm_negotiation = {"turn", "ready": [factions], "over": bool}.
Pure: works on game_variables; the routes save them (castle/routers/diplomacy.py).
"""
from typing import List, Optional

SETTING = "tm_negotiation_gate"
KEY = "tm_negotiation"


def enabled(gv: dict) -> bool:
    return bool((gv or {}).get(SETTING))


def state(gv: dict, turn: int) -> dict:
    st = (gv or {}).get(KEY)
    if isinstance(st, dict) and st.get("turn") == turn:
        return {"turn": turn, "ready": list(st.get("ready") or []), "over": bool(st.get("over"))}
    return {"turn": turn, "ready": [], "over": False}


def needed(order: List[str]) -> int:
    """Every player but one."""
    return max(len(order) - 1, 0)


def open_(gv: dict, turn: int) -> bool:
    """Is the negotiation still holding the announcements back?"""
    return enabled(gv) and not state(gv, turn)["over"]


def not_ready(gv: dict, turn: int, order: List[str]) -> List[str]:
    ready = set(state(gv, turn)["ready"])
    return [f for f in order if f not in ready]


def set_ready(gv: dict, turn: int, order: List[str], faction: str, ready: bool) -> tuple:
    """(new game_variables, the negotiation just ended?). ValueError when refused."""
    if faction not in order:
        raise ValueError(f"{faction} does not negotiate")
    st = state(gv, turn)
    if st["over"]:
        raise ValueError("The negotiation is over: the announcements have begun")
    r = [f for f in st["ready"] if f != faction]
    if ready:
        r.append(faction)
    st["ready"] = [f for f in order if f in r]
    ended = len(st["ready"]) >= needed(order)
    st["over"] = ended
    return dict(gv or {}, **{KEY: st}), ended


def end(gv: dict, turn: int) -> dict:
    """The moderator ends the negotiation at once."""
    st = state(gv, turn)
    st["over"] = True
    return dict(gv or {}, **{KEY: st})


def refusal(gv: dict, turn: int, order: List[str]) -> Optional[str]:
    """Why an announcement must wait, or None."""
    if not open_(gv, turn):
        return None
    st = state(gv, turn)
    return (f"The negotiation is still on: the announcements begin when every player but one is Ready "
            f"({len(st['ready'])} of {needed(order)} so far)")

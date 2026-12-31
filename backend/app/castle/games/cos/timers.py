"""Castles of Sand: the timers on the cards in Ongoing Events.

Many events are placed (or assigned to a noble) "with a 6 turn timer" and are
discarded when it runs out; some do something when it expires (Daniel Hartsig,
18 Dec 2026: "Some active events have timers that tick down before the event is
discarded. How should we track that in CASTLE?"). The timers tick in the
interim's Progress Timers step, with the truce timers (relations.advance_timers):
once per interim; a short Pass Time advances them six times, a long one removes
them ("Remove all alliances and timers").

A timer at 0 is not discarded by CASTLE: the card may have an effect when its
timer expires, so the journal says so and its player resolves it and discards it.

State: game_variables.cos_timers = {card instance id: {"left": n, "name": card name}}
"""
import re
from typing import Dict, Iterable, List, Optional

KEY = "cos_timers"
_TURNS = re.compile(r"(\d+)\s*-?\s*turn timer", re.I)


def printed(description: str) -> Optional[int]:
    """The timer the card's text gives ("with a 6 turn timer"), if any."""
    m = _TURNS.search(description or "")
    return int(m.group(1)) if m else None


def state(gv: dict) -> Dict[str, dict]:
    st = gv.get(KEY)
    return st if isinstance(st, dict) else {}


def start(gv: dict, inst) -> List[str]:
    """A card that goes on the table starts the timer its text gives; one already running goes on."""
    left = printed(inst.card.description)
    if inst.state != "in_play" or left is None or str(inst.id) in state(gv):
        return []
    return set_timer(gv, inst.id, inst.card.name, left)


def set_timer(gv: dict, inst_id: int, name: str, left: Optional[int]) -> List[str]:
    """Start, change or take off (left None) a card's timer."""
    st = dict(state(gv))
    k = str(inst_id)
    if left is None:
        if st.pop(k, None) is None:
            return []
        gv[KEY] = st
        return [f"{name}: its timer is taken off"]
    if not isinstance(left, int) or not 0 <= left <= 60:
        raise ValueError("A timer is 0 to 60 turns")
    st[k] = {"left": left, "name": name}
    gv[KEY] = st
    return [f"{name}: timer {left} turn{'s' if left != 1 else ''}"]


def tick(gv: dict, in_play: Iterable[int], times: int = 1) -> List[str]:
    """Progress Timers: every timer of a card still in play ticks down ``times``;
    one that reaches 0 is announced; a card no longer in play loses its timer."""
    if not state(gv):
        return []                    # nothing to tick: the game's state is left as it was
    live = {str(i) for i in in_play}
    st, lines = {}, []
    for k, t in sorted(state(gv).items(), key=lambda kv: kv[1].get("name", "")):
        if k not in live:
            continue
        left = int(t.get("left") or 0)
        if left <= 0:
            st[k] = t
            continue
        left = max(0, left - times)
        st[k] = {**t, "left": left}
        lines.append(f"{t.get('name', 'A card')}: the timer has run out: resolve what it does when it expires, "
                     "then discard it" if left == 0 else f"{t.get('name', 'A card')}: timer {left}")
    gv[KEY] = st
    return lines


def remove_all(gv: dict) -> List[str]:
    """A long Pass Time removes every timer."""
    st = state(gv)
    if not st:
        return []
    gv[KEY] = {}
    return [f"{t.get('name', 'A card')}: its timer is removed (long pass)" for t in st.values()]

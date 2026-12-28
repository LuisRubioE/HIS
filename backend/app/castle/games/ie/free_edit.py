"""Imperial Elegy: a player's free edits of the map, where the server's actions now place
the same markers (docs/CASTLE_IE_REGLAS_DISENO.md, 5.7 and the IE-2 "Falta").

The map (ie-map.js) saves the whole board through PATCH /games/{id}/variables
(game_variables.ie_markers). With the sequence on and the map in use, the influence
actions of IE-2b (influence.py) place, remove and turn over these markers:

  <power>_infl            influence, and its control side (face 1)
  <power>_dipl            diplomacy, and its ally side (face 1)
  <power>_mpit_<kind>     the Major Power Influence Track markers
  austria_citizenship     Austria's rights and citizenship

A player who drags, adds, removes or turns one of them by hand bypasses those actions.
Such a write is judged as one problem of the group "influence" (sequence.judge): "off",
as before; "warn", saved, and one journal line (ie_seq_warning, the game's Problems list)
says what changed; "enforce", the same since 23 Dec 2026: the rule is a reading (question
88, whether the table holds a player to the actions or lets the board be fixed by hand), so
it only warns (sequence.problem reading=True; the refusal below is for a group a later
decision makes unequivocal). The moderator's seat is never judged (P9: the board stays
free for the moderator); a site admin is not a moderator.

Never judged either:
  - a game without the sequence (on(game) false, the Great War included), or without the
    map in use: the board is as free as before;
  - a game whose ie_auto (sequence.AUTO) lacks "map": games that had the sequence before this
    rule (the live ones) play as before until the moderator ticks it;
  - the other counters (units, tracks, control of minors, pacification...);
  - READING (question in docs/CASTLE_IE_PREGUNTAS_MESA.md): the power whose impulse card was
    played for its event, or that has a discarded mandatory event to resolve (9.1.4), moves
    these markers itself for the event. Only where the server does not resolve the events
    ("events" not in ie_auto).

Nothing is guessed from the difference (design 5.7): the write is only noticed, never
turned into an action, and no CP are spent.
"""
from collections import Counter
from typing import List, Optional, Tuple

from . import sequence as SEQ
from . import sequence_db as DB

GROUP = "influence"
FEATURE = "map"                     # sequence.AUTO: a game that had the sequence before plays as before
RULE = "12.5"
PLAYERS = SEQ.ORDER


def covered(t: Optional[str]) -> bool:
    """A marker the influence actions place, remove or turn over."""
    if not isinstance(t, str):
        return False
    if t == "austria_citizenship":
        return True
    p, _, rest = t.partition("_")
    if p not in PLAYERS and p != "italy":
        return False
    return (p in PLAYERS and rest in ("infl", "dipl")) or rest.startswith("mpit_")


def _key(m: dict) -> Tuple[str, str, int]:
    try:
        f = int(m.get("face") or 0)
    except (TypeError, ValueError):
        f = 0
    return (m.get("type"), str(m.get("space") or ""), f)


def changes(before, after) -> Tuple[List[tuple], List[tuple]]:
    """(added, taken): the covered markers this write adds and takes away, as
    (type, space, face), a moved or turned marker counting once each way."""
    def bag(ms):
        return Counter(_key(m) for m in (ms if isinstance(ms, list) else []) if isinstance(m, dict) and covered(m.get("type")))
    b, a = bag(before), bag(after)
    return sorted((a - b).elements()), sorted((b - a).elements())


def _space_name(sid: str) -> str:
    from . import influence as INF
    if sid.startswith("mpit."):
        return "the MPIT"
    if sid.startswith("pd.austria.citizenship."):
        return "Austria's display"
    return INF.name(sid)


def _marker_name(t: str, f: int) -> str:
    from . import influence as INF
    p, _, rest = t.partition("_")
    who = INF.power_name(p)
    if rest == "infl":
        return f"{who} {'control' if f else 'influence'}"
    if rest == "dipl":
        return f"{who} {'ally' if f else 'diplomacy'}"
    if rest.startswith("mpit_"):
        return f"{who} MPIT"
    return "Austrian citizenship" if f else "Austrian rights"


def describe(added: List[tuple], taken: List[tuple]) -> str:
    bits = [f"+ {_marker_name(t, f)} in {_space_name(s)}" for t, s, f in added[:4]]
    bits += [f"− {_marker_name(t, f)} from {_space_name(s)}" for t, s, f in taken[:4]]
    more = len(added) + len(taken) - len(bits)
    return "; ".join(bits) + (f"; and {more} more" if more > 0 else "")


def _seat_power(game, uid: int, faction: Optional[str]) -> Optional[str]:
    seats = [p.faction for p in game.players if p.user_id == uid and p.status == "confirmed" and p.faction in PLAYERS]
    if faction in seats:
        return faction
    return seats[0] if seats else None


def _event_exempt(st: Optional[dict], power: Optional[str]) -> bool:
    """READING: the power resolving an event itself (its impulse's card played for the
    event, or a discarded mandatory event of its own to resolve, 9.1.4)."""
    if not st or not power:
        return False
    o = SEQ.open_impulse(st) or {}
    if o.get("active") == power and (o.get("card") or {}).get("use") in ("event", "mandatory"):
        return True
    return any(p.get("what") == "event" and p.get("who") == power for p in st.get("pending") or [])


def judge(db, game, old_vars: dict, new_vars: dict, uid: int, uname: str, faction: Optional[str] = None) -> None:
    """PATCH /variables of an IE game, before it is saved. Raises HTTPException(403) when a
    player's free edit of these markers is refused (an unequivocal rule in "enforce": none since
    23 Dec 2026, see the module's notes); otherwise one journal line.
    Does nothing where the rules do not reach (see the module's notes)."""
    if game is None or game.game_type_code != "ie" or not DB.on(game):
        return
    gv = game.game_variables or {}
    if not (new_vars.get("ie_board") and isinstance(new_vars.get("ie_markers"), list)):
        return
    if not SEQ.auto(gv, FEATURE) or SEQ.mode(gv, GROUP) == "off" or DB.is_moderator(game, uid):
        return
    added, taken = changes(old_vars.get("ie_markers"), new_vars.get("ie_markers"))
    if not added and not taken:
        return
    power = _seat_power(game, uid, faction)
    if not SEQ.auto(gv, "events") and _event_exempt(DB.get(game), power):
        return
    what = describe(added, taken)
    p = SEQ.problem(RULE, GROUP, "Influence, diplomacy, ally, control and MPIT markers are placed by the "
                                 f"influence actions of the place's panel (12.5 to 12.9), not by hand: {what}", reading=True)
    why, warnings = SEQ.judge([p], gv, moderator=False)
    if why:
        from fastapi import HTTPException
        raise HTTPException(403, why + ". Ask the moderator for a correction")
    DB.warn(db, game, uid, uname, power, warnings, "Map edited by hand")

"""IE's Diplomacy Phase: the negotiation, its Ready gate and its elapsed time (design
section 11; rules 11.1 and the designer's note of 11.2, catalogue B-8).

The Diplomacy announces its card draws in turn order (11.1, the common Diplomacy panel:
castle/routers/diplomacy.py). Before the announcements the players negotiate freely, and
the same Ready gate as TM's (games/tm/negotiation.py, the pattern this module reuses)
keeps the table's clocks (castle/waits.py) from charging that time to the first announcer:
each player says Ready when done negotiating, and once every player but one is Ready the
announcements begin. From then on the table waits for the current announcer.

Only games with the sequence of play (ie_seq) have it: the setting
game_variables.ie_negotiation_gate is set for the games born with the sequence
(sequence_db.new_game) and when a moderator switches the sequence on; a game that already
had the sequence before (the staging one) has no gate and plays on as it did, until its
moderator switches it on from the Diplomacy panel. The moderator is never held by it and may
end the negotiation at once. State: game_variables.ie_negotiation = {"turn", "ready", "over"}
(TM's shape). Pure; the routes save the variables.

The elapsed negotiation time (B-8: the designer's group caps the Diplomacy at 10 minutes;
here nothing is cut, the moderator only sees it) is read from the clocks' own rows
(castle_waits), never from the game state: elapsed() below.
"""
from datetime import datetime, timezone
from typing import Iterable, List, Optional

from ..tm import negotiation as TMN
from . import sequence as SEQ

SETTING = "ie_negotiation_gate"
KEY = "ie_negotiation"
WHAT = "The negotiation: Ready when done"     # the clocks' rows of the negotiation start with this
PHASE = "Diplomacy Phase"                     # sequence.waiting's phase title for the Diplomacy
SUGGESTED = 600                               # 11.2 design note: 10 minutes (shown, never enforced)


def default_on() -> bool:
    """New games with the sequence are born with the gate; the test suite's fixture turns the
    default off (CASTLE_IE_READY_GATE=off) for the tests that end the Diplomacy rounds directly."""
    import os
    return os.getenv("CASTLE_IE_READY_GATE", "on").lower() != "off"


def _tm(gv: dict) -> dict:
    """The IE variables as TM's module reads them."""
    gv = gv or {}
    return {TMN.SETTING: enabled(gv), TMN.KEY: gv.get(KEY)}


def available(gv: dict) -> bool:
    """The gate can be used: the game has the sequence of play."""
    return SEQ.state(gv or {}) is not None


def enabled(gv: dict) -> bool:
    return available(gv) and bool((gv or {}).get(SETTING))


def state(gv: dict, turn: int) -> dict:
    return TMN.state(_tm(gv), turn)


needed = TMN.needed


def open_(gv: dict, turn: int) -> bool:
    return TMN.open_(_tm(gv), turn)


def not_ready(gv: dict, turn: int, order: List[str]) -> List[str]:
    return TMN.not_ready(_tm(gv), turn, order)


def set_ready(gv: dict, turn: int, order: List[str], faction: str, ready: bool) -> tuple:
    """(new game_variables, the negotiation just ended?). ValueError when refused."""
    out, ended = TMN.set_ready(_tm(gv), turn, order, faction, ready)
    return dict(gv or {}, **{KEY: out[TMN.KEY]}), ended


def end(gv: dict, turn: int) -> dict:
    return dict(gv or {}, **{KEY: TMN.end(_tm(gv), turn)[TMN.KEY]})


def refusal(gv: dict, turn: int, order: List[str]) -> Optional[str]:
    return TMN.refusal(_tm(gv), turn, order)


def order(game) -> List[str]:
    """The powers that negotiate: the Diplomacy's turn order (11.1), those with a player only
    (a power nobody plays has nobody to say Ready for it)."""
    from ..common import diplomacy as _dip
    seated = {p.faction for p in game.players if p.faction and p.faction != "moderator"
              and (p.status or "confirmed") == "confirmed"}
    return [f for f in _dip.order("ie") if f in seated]


def waiting(gv: dict, turn: int, powers: List[str]) -> Optional[dict]:
    """Whom the table waits for while the negotiation holds the announcements: the players
    not Ready yet (each one's clock runs), or None."""
    if not open_(gv, turn):
        return None
    st = state(gv, turn)
    return {"phase": PHASE, "who": not_ready(gv, turn, powers),
            "what": f"{WHAT} ({len(st['ready'])} of {needed(powers)} ready, 11.1)"}


def turn_on(gv: dict, turn: int, announcing: bool) -> dict:
    """The moderator switches the sequence on: the gate comes with it (as for a new game),
    unless the game already says; if this turn's announcements have begun, this turn's
    negotiation is over already."""
    gv = dict(gv or {})
    gv.setdefault(SETTING, True)
    if announcing and enabled(gv):
        gv = end(gv, turn)
    return gv


# ── B-8: the elapsed negotiation time, from the clocks' rows ─────────────────

def _aware(t: datetime) -> datetime:
    return t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t


def over_at(db, game) -> Optional[datetime]:
    """When this turn's negotiation ended (its journal line), or None."""
    from ... import models as cm
    row = (db.query(cm.CastleActionLog).filter(cm.CastleActionLog.game_id == game.id,
                                               cm.CastleActionLog.turn_number == (game.current_turn or 1),
                                               cm.CastleActionLog.action_type == "ie_negotiation_over")
           .order_by(cm.CastleActionLog.id).first())
    return row.created_at if row is not None else None


def elapsed(rows: Iterable, turn: Optional[int], now: datetime, gate: bool,
            ended: Optional[datetime] = None) -> Optional[dict]:
    """This turn's negotiation time. rows: the clocks' rows (castle_waits: phase, what, turn,
    started_at, ended_at); it starts with the first wait of this turn's Diplomacy. With the
    Ready gate it ends when the announcements begin (ended: the negotiation's end, over_at);
    without it the whole Diplomacy Phase is the negotiation, until no row of it is open. None
    when this turn has had no Diplomacy with the sequence."""
    dip = [r for r in rows if r.turn == turn and (r.phase or "") == PHASE]
    if not dip:
        return None
    start = min(_aware(r.started_at) for r in dip)
    if gate:
        running = ended is None and any(r.ended_at is None for r in dip)
        end_ = now if running else (_aware(ended) if ended is not None
                                    else max(_aware(r.ended_at or now) for r in dip))
    else:
        running = any(r.ended_at is None for r in dip)
        end_ = now if running else max(_aware(r.ended_at) for r in dip)
    return {"turn": turn, "seconds": round(max((end_ - start).total_seconds(), 0.0)), "since": start.isoformat(),
            "running": running, "kind": "negotiation" if gate else "diplomacy", "gate": bool(gate),
            "suggested": SUGGESTED}

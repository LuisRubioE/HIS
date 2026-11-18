"""The common frame for a phase's rules (docs/CASTLE_FASE1_DISENO.md, 7.2).

A phase's rules are pure: they get a state in memory and an action, and give
back the events (the journal lines) after changing the state; no database, no
clock, and the random generator only as an argument. An adapter loads the
state from the database and saves it back with the events, in the same form
the journal always had, so routes and the page do not change.

    load(db, game)          -> state
    rules(state, ...)       -> [Event]      (or raises RuleError)
    save(db, game, state, events)
"""
from dataclasses import dataclass, field
from typing import Any, Dict


@dataclass
class Event:
    """One journal line a phase produces: its action_type and data. A system
    line is written in CASTLE's name, not the acting player's."""
    action_type: str
    data: Dict[str, Any] = field(default_factory=dict)
    system: bool = False


class RuleError(Exception):
    """An action the rules refuse. ``status`` is the HTTP status a route
    answers with (400 not allowed now, 403 not yours, 404 no such thing), and
    the message is the one players have always seen."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message, self.status = message, status


@dataclass(frozen=True)
class Actor:
    """Who acts: the factions this user plays in the game, and whether they
    are its moderator."""
    factions: frozenset = frozenset()
    moderator: bool = False


def http(err: RuleError):
    """The HTTPException a route raises for a refused action."""
    from fastapi import HTTPException
    return HTTPException(err.status, err.message)


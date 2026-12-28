"""The Action Phase's card mechanics common to every game: the rules'
decisions, without the database (docs/CASTLE_FASE1_DISENO.md, PR 9).

Playing, discarding and passing go through deck_engine (play_card,
discard_from_hand, end_turn), which also runs each game's hooks after a play
(successions, IE's New Administration, VQ's Philippines, TM's toggles...).
Those hooks are effects and stay there; what is decided here is what every
game shares:

  - whether a card may be played, and how (play_problem, play_type_problem);
  - where it goes once played (destination) and whether it keeps its owner
    (keeps_holder); the CP the journal shows (ops_used);
  - whether a card may be discarded, and where it goes;
  - which cards count against the admin limit when passing, and what passing
    above it does (pass_over_admin).
"""
from typing import Optional, Tuple

# A card's after_event_action, as the pile it goes to.
ACTION_TO_STATE = {
    "discard": "discarded",
    "remove": "removed",
    "sometimes": "in_play",         # active event — resolved later with discard OR remove
    "active_discard": "in_play",    # active event — resolved later with discard only
}
# Decks whose cards never count against the admin limit.
NON_REGULAR_DECK_TYPES = ("treasures", "naval", "caravan", "ng")
TM_MAXIMILIAN_CARD = "TM-013"
# Mandatory FOREIGN WARS: played as active event AND CP, they stay on the table
# until a player resolves them, and they always go back to the discard pile.
TM_MANDATORY_FOREIGN_WARS = {"TM-024"}
PIP_RULER_FALLS_ILL = "PIP-037"


def play_problem(*, game_active: bool, in_hand: bool, mine: bool, play_type: str) -> Optional[str]:
    """The checks every play starts with, in their order."""
    if not game_active:
        return "Game is not active"
    if not in_hand:
        return "Card is not in hand"
    if not mine:
        return "Card does not belong to this player"
    if play_type not in ("event", "ops"):
        return "play_type must be 'event' or 'ops'"
    return None


def play_type_problem(play_type: str, *, name: str, mandatory: bool, forced_dual: bool,
                      aligned_faction: Optional[str], card_type: Optional[str]) -> Optional[str]:
    """Whether this card may be played this way: a mandatory event is never
    ops alone, nor another power's aligned card (PIP); CP and resource cards
    are never events."""
    if play_type == "ops" and mandatory:
        return f"'{name}' must be played as an event, not for its CP alone"
    if play_type == "ops" and forced_dual:
        return (f"'{name}' is aligned to {aligned_faction} — "
                f"when you play another faction's aligned card you must play it as "
                f"event AND CP, not ops only.")
    if play_type == "event" and card_type in ("cp", "naval", "caravan"):
        return f"'{name}' cannot be played as event (ops-only card type)"
    return None


def destination(game_type: str, play_type: str, *, card_type: Optional[str], deck_type: Optional[str],
                after_event_action: Optional[str], natural_id: Optional[str], home: bool, turn: int,
                faction: Optional[str], pip_disposition: Optional[str] = None,
                pip_target: Optional[str] = None) -> str:
    """The pile a played card goes to. ValueError when the play is missing
    something (Ruler Falls Ill needs a target)."""
    is_resource = card_type in ("treasure", "naval", "caravan") or deck_type in ("treasures", "naval", "caravan")
    if play_type == "event" or is_resource:
        # resources respect after_event_action even when used for their CP
        new_state = ACTION_TO_STATE.get(after_event_action, "discarded")
    else:
        new_state = "discarded"
    # TM-013 Emperor Maximilian: to the discard pile in T1-T4, removed in T5-T7.
    if game_type == "tm" and natural_id == TM_MAXIMILIAN_CARD:
        new_state = "discarded" if turn <= 4 else "removed"
    # TM mandatory foreign wars stay on the table until a player resolves them.
    if game_type == "tm" and natural_id in TM_MANDATORY_FOREIGN_WARS and play_type == "event":
        new_state = "in_play"
    # VQ and IE: Home cards go to their own discard pile.
    if home and new_state == "discarded" and game_type in ("vq", "ie"):
        new_state = "hc_discarded"
    # PIP: the page works out the disposition from the whole board.
    if game_type == "pip" and pip_disposition in ("discarded", "removed", "in_play"):
        new_state = pip_disposition
    # Ruler Falls Ill as an event always stays on the table in front of its target.
    if game_type == "pip" and natural_id == PIP_RULER_FALLS_ILL and play_type == "event":
        if not pip_target or pip_target == faction:
            raise ValueError("Ruler Falls Ill needs another power as its target")
        new_state = "in_play"
    return new_state


def keeps_holder(new_state: str, home: bool) -> bool:
    """A Home card keeps its owner in any pile (it goes back to him); so does
    a card in the Home-card discard pile."""
    return new_state == "hc_discarded" or home


def ops_used(play_type: str, *, mandatory: bool, forced_dual: bool, ops_value: Optional[int]) -> Optional[int]:
    """The CP the journal shows for a play: for ops, and for an event that is
    also CP (a mandatory, another power's aligned card)."""
    return ops_value if (play_type == "ops" or mandatory or forced_dual) else None


def discard_problem(*, in_hand: bool, mine: bool, natural_id: Optional[str]) -> Optional[str]:
    if not in_hand:
        return "Card is not in hand"
    if not mine:
        return "Card does not belong to this player"
    if natural_id == "VQ-006":
        return "VQ-006 Selim II cannot be discarded"
    return None


def discard_destination(game_type: str, home: bool) -> str:
    return "hc_discarded" if home and game_type in ("vq", "ie") else "discarded"


def counts_against_admin(*, deck_type: Optional[str], home: bool, mandatory: bool) -> bool:
    """Main-deck cards that are neither Home cards nor Mandatory Events."""
    return deck_type not in NON_REGULAR_DECK_TYPES and not home and not mandatory


def pass_over_admin(game_type: str, *, admin: Optional[int], kept: int, court_intrigues_on_me: bool,
                    holds_card_worth_2: bool) -> Tuple[Optional[str], int]:
    """Passing with more cards than the admin limit allows: (why not, or None;
    the Court Intrigues excess). PIP-103 Court Intrigues: a power under it with
    no card worth 2 CP or more passes anyway, taking a -1 card marker per card
    above its rating. Otherwise PIP and TM play down to the limit and the other games
    discard down to it."""
    if admin is None or kept <= admin:
        return None, 0
    excess = kept - admin
    if game_type == "pip" and court_intrigues_on_me:
        if holds_card_worth_2:
            return (f"Court Intrigues: you still hold a card worth 2 CP or more, so you must "
                    f"discard one and roll to cancel the event (or play down to your admin "
                    f"limit of {admin}) before passing."), 0
        return None, excess
    if game_type == "pip":
        return (f"Your admin limit is {admin} card(s) in hand to pass, but you have "
                f"{kept}. Play {excess} more before passing (a card aligned to another "
                f"power fires its event when played)."), 0
    if game_type == "tm":                                    # TM 11.0: no discard, a card a impulse is played
        return (f"Your admin limit is {admin} card(s) in hand to pass, but you have "
                f"{kept}. Play {excess} more before passing (11.0)."), 0
    return (f"Your admin limit is {admin} card(s) in hand to pass, "
            f"but you have {kept}. Discard {excess} before passing."), 0

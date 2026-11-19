"""TM Headline Event Segment (10): the rules' decisions, apart from the routes.

The Headlines keep their state in their own rows (castle_headlines_phases and
their submissions), and each headline is played through the card engine
(deck_engine.play_card), which is the Action Phase's mechanics (PR 9). So the
routes (castle/routers/headlines.py) still load the rows, play the cards and
write the journal; every decision they take is made here, without the database:

  - which cards may go in each slot (submission_problem);
  - the order of the four players (rank_order): support CP, highest first;
    then fewer VP; then impulse order;
  - what the rank-2 roll gives (rank2_outcome) and what its admin tradeoff
    costs (tradeoff_cost);
  - what follows a player's turn (after_turn): the next rank, the rank-2 roll,
    the rank-4 prompt, the end of the phase, or nothing when the request comes
    from a rank that is no longer current (a double click).
"""
from typing import Iterable, List, Optional, Tuple

IMPULSE_ORDER = ["muslim", "portugal", "spain", "france"]
HEADLINE_ALLOWED_TYPES = {"home", "mandatory", "event"}
SUPPORT_ALLOWED_TYPES = {"home", "event", "response", "combat", "cp"}
MINOR_POWERS = ["papacy", "navarre", "genoa", "venice", "florence", "naples"]

RANK1_MESSAGE = "Congratulations. You gain 1 VP (don't forget to add it here and in the board)."
RANK4_MESSAGE = "You lost the event — pick a minor power and add 1 influence there."
ESPIONAGE_AS_HEADLINE = ("The Espionage you received can only support your headline or be played for CP, "
                         "never as its event")


def impulse_index(faction: Optional[str]) -> int:
    try:
        return IMPULSE_ORDER.index(faction or "")
    except ValueError:
        return 99


def support_cp(ops_value_headline: Optional[int], ops_value: Optional[int]) -> int:
    """A support card's CP: its Headline value when it has one."""
    if ops_value_headline is not None:
        return ops_value_headline
    return ops_value or 0


def rank_order(entries: Iterable[Tuple[object, int, int, Optional[str]]]) -> List[object]:
    """entries: (key, support CP, VP, faction). The keys from rank 1 to 4:
    more CP first, then fewer VP, then impulse order."""
    return [k for k, _cp, _vp, _f in sorted(
        entries, key=lambda e: (-(e[1] or 0), e[2] or 0, impulse_index(e[3])))]


def expected_submissions(factions: Iterable[Optional[str]]) -> int:
    """One per player (the moderator does not submit)."""
    return len([f for f in factions if f and f != "moderator"])


def submission_problem(slot: str, *, in_my_hand: bool, deck_type: str, card_type: Optional[str],
                       forced_espionage: bool = False) -> Optional[str]:
    """Why this card may not go in this slot ('Headline' or 'Support'), or None."""
    allowed = HEADLINE_ALLOWED_TYPES if slot == "Headline" else SUPPORT_ALLOWED_TYPES
    if not in_my_hand:
        return f"{slot} card must be in your hand"
    if deck_type != "main":
        return f"{slot} card must come from the main deck"
    if (card_type or "") not in allowed:
        return f"{slot} card type '{card_type}' is not allowed in this slot"
    if slot == "Headline" and forced_espionage:
        return ESPIONAGE_AS_HEADLINE
    return None


def rank2_outcome(roll: int) -> Tuple[str, str]:
    """(outcome, message) of the rank-2 die: 5-6 a VP, 3-4 a VP for admin, else nothing."""
    if roll >= 5:
        return "vp", RANK1_MESSAGE
    if roll >= 3:
        return "admin_tradeoff", "You might reduce your admin value to get 1 VP."
    return "none", "Unlucky — no bonus VP for you this time."


def tradeoff_cost(roll: int) -> Optional[int]:
    """Admin lost (and VP gained) by the tradeoff: 1 on a 4, 2 on a 3."""
    return 1 if roll == 4 else 2 if roll == 3 else None


def after_turn(current_rank: int, player_rank: Optional[int]) -> Tuple[str, int]:
    """What follows the turn of the player at player_rank: ('none', rank)
    when he has no rank; ('stale', rank) when his rank is no longer the
    current one (nothing moves); else the new rank and what it brings:
    'roll_rank2', 'prompt_rank4', 'complete', or 'next'."""
    if player_rank is None:
        return "none", current_rank
    if player_rank != current_rank:
        return "stale", current_rank
    nxt = current_rank + 1
    if nxt == 2:
        return "roll_rank2", nxt
    if nxt == 4:
        return "prompt_rank4", nxt
    if nxt >= 5:
        return "complete", nxt
    return "next", nxt


def minor_power(choice: Optional[str]) -> Optional[str]:
    """The minor power picked by rank 4, normalised, or None if not one."""
    m = (choice or "").strip().lower()
    return m if m in MINOR_POWERS else None

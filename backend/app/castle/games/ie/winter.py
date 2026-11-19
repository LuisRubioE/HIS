"""IE end of turn: the rules' decisions, apart from the database (PR 10).

deck_engine runs them as the turn advances and writes the journal:
  - each power's chained CP not spent are lost, and its Industrialization
    track goes back to zero (both measure this turn only);
  - once the turn's cards are dealt, the plus/minus card markers on the
    player displays come off (10.3; those waiting on the Turn Track stay);
  - after the Great War breaks out, turns follow its own track, and the game
    ends after its last war turn.
"""
from typing import Optional, Tuple


def chain_reset(extra: dict) -> Optional[Tuple[dict, int, int]]:
    """(the player's extra_state with no chain, CP lost, cards chained), or None if no chain."""
    extra = dict(extra or {})
    freed = int(extra.get("chain_cp", 0))
    cards = int(extra.get("chain_count", 0))
    if not (freed or cards):
        return None
    extra["chain_cp"] = 0
    extra["chain_count"] = 0
    return extra, freed, cards


def industrialization_reset(extra: dict) -> Optional[Tuple[dict, int]]:
    """(the player's extra_state with the track at zero, the total it had), or None if at zero."""
    extra = dict(extra or {})
    total = int(extra.get("industrialization", 0))
    if not total:
        return None
    extra["industrialization"] = 0
    return extra, total


def card_markers_after_deal(markers: list) -> Tuple[list, int]:
    """10.3: the markers without the card markers on a player display, and how many came off."""
    on_display = lambda m: (isinstance(m, dict) and str(m.get("type", "")).startswith("card_")
                            and str(m.get("space", "")).startswith("pd."))
    keep = [m for m in markers if not on_display(m)]
    return keep, len(markers) - len(keep)


def next_war_turn(war_turn: int, last: int) -> Optional[int]:
    """The next Great War turn, or None when the war (and the game) is over."""
    nxt = int(war_turn) + 1
    return None if nxt > last else nxt

"""Castles of Sand: the powers, the calendar and the opening state.

A CASTLE turn is one year of the game. A year is the New Year phase and six
turns, each a player phase followed by an interim; the interim of each turn
carries its seasonal event (Guidebook, TURNS):

  1 Recruit, 2 Popularity and Strife, 3 Trade, 4 Administration, 5 Harvest,
  6 Year End.

The game has no fixed end: at the end of any player turn the power with the
most VP over 20 wins (Guidebook, 1.2). CASTLE's turn limit is only a ceiling.
"""
from typing import Dict, List

# The six major powers with a board, in the 1110 scenario's opening turn order
# (Scenario Guide 2019, Player Order: #1 Set E, #2 C, #3 D, #4 F, #5 A, #6 B).
ORDER: List[str] = ["jerusalem", "antioch", "artoquids", "fatimids", "byzantium", "seljuk"]

LABELS: Dict[str, str] = {
    "jerusalem": "Jerusalem",
    "antioch": "Antioch",
    "artoquids": "Artoquids",
    "fatimids": "Fatimids",
    "byzantium": "Byzantium",
    "seljuk": "Seljuks of Rum",
}

# The scenario's sets (Scenario Guide 2019, Sets).
SETS: Dict[str, str] = {
    "A": "byzantium", "B": "seljuk", "C": "antioch",
    "D": "artoquids", "E": "jerusalem", "F": "fatimids",
}

START_YEAR = 1110
TURNS_PER_YEAR = 6
MAX_YEARS = 41            # 1110-1150, the last decade with cards; an average game runs about 25 years

SEASONS: Dict[int, str] = {
    1: "Recruit",
    2: "Popularity and Strife",
    3: "Trade",
    4: "Administration",
    5: "Harvest",
    6: "Year End",
}

# The New Year draw: three Main Event and three Response cards each.
HAND = {"main": 3, "response": 3}
HAND_SIZE = HAND["main"] + HAND["response"]

VP_TO_WIN = 20            # more than this, and the most, at a player turn's end
VP_CATEGORIES = ["campaign", "civic", "political", "religious", "mission"]

# The four council tokens each power acts with (Guidebook, Player Phase, Act).
COUNCIL = ["campaign", "civic", "political", "religious"]


def year_of(turn: int) -> int:
    """The calendar year of CASTLE turn ``turn`` (turn 1 is 1110)."""
    return START_YEAR + max(1, int(turn or 1)) - 1


def initial_gv() -> dict:
    """The opening game_variables: the calendar and an empty ledger per power."""
    return {
        "cos": {
            "beta": True,
            "scenario": "1110",
            "turn_in_year": 1,                 # 1..6, the player turn inside the year
            "stage": "new_year",               # new_year | player | interim
            "order": list(ORDER),              # this year's turn order (after the bids)
            "dominant": ORDER[0],
            "cp": {p: 0 for p in ORDER},
            "vp": {p: {c: 0 for c in VP_CATEGORIES} for p in ORDER},
            "council": {p: {c: "ready" for c in COUNCIL} for p in ORDER},
        }
    }

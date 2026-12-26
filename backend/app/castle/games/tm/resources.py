"""TM Winter rolls (18.3 to 18.8): the rules' decisions, apart from the
database (PR 10).

deck_engine.tm_resources_roll still rolls the dice, moves the resources,
draws the cards and writes the journal; what it decides is here:

  - the order of rule 18, for each player (first_due): forced events,
    discard, Plague, militia, units home, Naos and squadrons, then the rolls;
  - the Return of resources table (18.8): which row a total falls in, and the
    results for each colony, with or without a plunderer (naval_results);
  - a blocked caravan's fate (caravan_outcome);
  - how many resources a trade roll gives (trade_gain).
"""
from typing import List, Optional

WINTER_RANK = {"algiers": 0.5, "discard": 1, "plague": 2, "disband": 3, "home": 4, "fleet": 5, "naval": 6,
               "caravan_send": 6, "caravan": 6, "trade": 6, "reveal": 7}
RET_FREE = {"lo": ["eliminated"] * 3, "5": ["arrives", "eliminated", "remains"],
            "7": ["arrives", "remains", "eliminated"], "hi": ["arrives"] * 3}
RET_PLUNDER = {"lo": ["eliminated"] * 3, "5": ["plundered", "remains", "arrives"],
               "7": ["plundered", "arrives", "remains"], "hi": ["arrives"] * 3}
CARAVAN_INTERCEPTOR = {"fez": "portugal", "marrakech": "portugal", "tlemcen": "spain"}


def ret_row(total: int) -> str:
    """The row of the Return of resources table: 4 or less, 5-6, 7-8, 9 or more."""
    return "lo" if total <= 4 else "5" if total <= 6 else "7" if total <= 8 else "hi"


def first_due(items: list, item: dict) -> Optional[dict]:
    """The step the same player must do before this one (rule 18's order), if any."""
    rank = WINTER_RANK.get(item["kind"], 0)
    owed = lambda it: it["kind"] in ("plague", "disband") and it.get("auto_wait") and it["player"] == item["player"]   # CASTLE's dice (18.5)
    return next((it for it in items if (it.get("actor") == item.get("actor") or owed(it)) and not it.get("done")
                 and WINTER_RANK.get(it["kind"], 0) < rank), None)


def naval_results(total: int, subject_to_plunder: bool, colonies: int) -> List[str]:
    """18.8: the result for each of a zone's colonies with a resource."""
    table = RET_PLUNDER if subject_to_plunder else RET_FREE
    return table[ret_row(total)][:colonies]


def caravan_outcome(total: int) -> str:
    """A caravan blocked on its way: eliminated, remains, plundered, or (9+) the Muslim player's choice."""
    return {"lo": "eliminated", "5": "remains", "7": "plundered", "hi": "choice"}[ret_row(total)]


def trade_gain(trade: str, total: int) -> int:
    """Resources one trade roll gives: French Mediterranean 8-11 one, 12+ two;
    Ragusa (one die) 5 one, 6+ two; the others 10-11 one, 12+ two."""
    if trade == "france_med":
        return 0 if total <= 7 else 1 if total <= 11 else 2
    if trade == "ragusa":
        return 0 if total <= 4 else 1 if total == 5 else 2
    return 0 if total <= 9 else 1 if total <= 11 else 2

"""Castles of Sand: victory points, from the faction boards (CoS Boards Faction
v20261201, 17 Dec 2026), and the victory check.

Each power scores five categories against its own track:
  campaign   titles held
  civic      route bonuses
  political  positive relations (every positive relation on its row of the
             Relationship Board, counted by the server: relations.summary)
  religious  locations where its religion is the majority
  mission    0 to 5, from its policy and events (by hand)
A box marked WIN in campaign, civic, political or religious wins at once; a
power with more than 20 VP and the most wins (Guidebook 1.2).

The 1110 values are the boxes each board marks. Where a marked box is a range
(civic 3-5) the count is the exact one of the board's Finances, which scores the same.
State: game_variables.cos.vp_in = {power: {titles, routes, majority, mission, policy}}.
"""
from typing import Dict, List, Optional, Tuple

WIN = "WIN"
CATEGORIES = ["campaign", "civic", "political", "religious", "mission"]
INPUT_OF = {"campaign": "titles", "civic": "routes", "religious": "majority", "mission": "mission"}
INPUT_LABEL = {"titles": "Titles", "routes": "Route bonuses", "majority": "Majority locations", "mission": "Mission VP"}

# (lowest count, VP) per box, left to right
_CIVIC = [(0, 0), (1, 1), (3, 2), (6, 3), (8, 4), (11, 5), (13, 6), (16, WIN)]
# Fatimids and Byzantium: boxes of five, 1-5, 6-10, 11-15, 16-20, 21-25, 26-30,
# 31+ (Daniel Hartsig, 4 Dec 2026, question 16; the boards of 4 Dec print it so).
_CIVIC_BIG = [(0, 0), (1, 1), (6, 2), (11, 3), (16, 4), (21, 5), (26, 6), (31, WIN)]
_POLITICAL = [(0, 0), (3, 1), (5, 2), (7, 3), (9, 4), (11, 5), (13, 6), (15, WIN)]
_LATIN = [(0, 0), (5, 1), (10, 2), (15, 3), (20, 4), (25, 5), (30, 6), (35, WIN)]
_SUNNI = [(0, 0), (55, 1), (60, 2), (65, 3), (70, 4), (75, 5), (80, 6), (85, WIN)]
_SHIA = [(0, 0), (25, 1), (30, 2), (35, 3), (40, 4), (45, 5), (50, 6), (55, WIN)]
_ORTHODOX = _SUNNI

TRACKS: Dict[str, Dict[str, list]] = {
    "jerusalem": {"campaign": [(0, 0), (1, 2), (2, 4), (3, 6), (4, WIN)], "civic": _CIVIC, "religious": _LATIN},
    "antioch": {"campaign": [(0, 0), (1, 1), (2, 3), (3, 4), (4, 6), (5, WIN)], "civic": _CIVIC, "religious": _LATIN},
    "artoquids": {"campaign": [(0, 0), (1, 2), (2, 4), (3, 6), (4, WIN)], "civic": _CIVIC, "religious": _SUNNI},
    "fatimids": {"campaign": [(0, 0), (1, 1), (2, 2), (3, 3), (4, 4), (5, 5), (6, 6), (7, WIN)], "civic": _CIVIC_BIG,
                 "religious": _SHIA},
    "byzantium": {"campaign": [(0, 0), (6, 1), (7, 2), (8, 3), (9, 4), (10, 5), (11, 6), (12, WIN)], "civic": _CIVIC_BIG,
                  "religious": _ORTHODOX},
    # the Seljuk board goes 0-1, 2, 3 ...: one title scores nothing (Daniel Hartsig, 4 Dec 2026)
    "seljuk": {"campaign": [(0, 0), (2, 1), (3, 2), (4, 3), (5, 4), (6, 5), (7, 6), (8, WIN)], "civic": _CIVIC,
               "religious": _SUNNI},
}
for _t in TRACKS.values():
    _t["political"] = _POLITICAL

RELIGION = {"jerusalem": "Latin", "antioch": "Latin", "artoquids": "Sunni", "fatimids": "Shia",
            "byzantium": "Orthodox", "seljuk": "Sunni"}

# The boxes marked for 1110 (political is counted from the Relationship Board); the route
# bonuses are the exact counts of each board's Finances (Route Bonuses). Religious: the
# boards of 17 Dec 2026 mark Orthodox 60-64 and Sunni 65-69 (the map's Religious Pool of
# the same day agrees)
START_1110 = {
    "jerusalem": {"titles": 1, "routes": 1, "majority": 10, "mission": 2, "policy": "King of the Latins"},
    "antioch": {"titles": 1, "routes": 3, "majority": 10, "mission": 3, "policy": "Independent Principality"},
    "artoquids": {"titles": 0, "routes": 5, "majority": 65, "mission": 2, "policy": "Master of the Kurds"},
    "fatimids": {"titles": 3, "routes": 28, "majority": 30, "mission": 5, "policy": "Trade Monopoly"},
    "byzantium": {"titles": 7, "routes": 16, "majority": 60, "mission": 2, "policy": "Defend the Faith"},
    "seljuk": {"titles": 3, "routes": 0, "majority": 65, "mission": 3, "policy": "Independent Sultanate"},
}

POLICIES: Dict[str, List[Tuple[str, str]]] = {
    "jerusalem": [
        ("King of the Latins", "3 VP for positive relations between Jerusalem, Tripoli, Edessa, and Antioch. 2 VP for "
         "control of Jerusalem and more VP in any two other areas (campaign, civic, political) than all other Latin "
         "Major Powers."),
        ("Latin Bastion", "1/3 VP per neutral or better relations with a non-Latin power, max 3 VP. Hold to Oath: "
         "2 VP for alliance with Antioch."),
    ],
    "antioch": [
        ("Independent Principality", "2 VP for not having an alliance with any major power, 2 VP for not having "
         "positive relations with any major power, 1 VP for having a vassal, 1 VP for Jerusalem having 2 or less "
         "Mission VP, max of 5 VP."),
        ("King of the Latins", "3 VP for positive relations between Jerusalem, Tripoli, and Edessa. 2 VP for control "
         "of Antioch and more VP in any two other areas (campaign, civic, political) than all other Latin Major Powers."),
    ],
    "artoquids": [
        ("Isolation of Mosul", "2 VP per: alliance or fealty of Aleppo, Damascus. 1 VP if Mosul is neutralized. "
         "\"Neutralized\" = owns <5 locations."),
        ("Master of the Kurds", "1 VP per controlled mountain area, max of 5 VP."),
    ],
    "fatimids": [
        ("Trade Monopoly", "Duplicate Economic VP, max of 5 VP."),
        ("Master of the Levant", "Duplicate Diplomatic VP, max of 5."),
    ],
    "byzantium": [
        ("Defend the Faith", "1 VP for every 3 powers that have neutral or better relations with the Greek Orthodox "
         "religion, max of 3 VP. Hold to Oath: 2 VP for control of Antioch or vassalization of the Principality of "
         "Antioch."),
        ("Rebuild the Empire", "1 VP each for control of Iconium, Ceasarea Mazacha and Kastomone, while also "
         "controlling at least one area adjacent to that regional center. Hold to Oath: 2 VP for control of Antioch or "
         "vassalization of the Principality of Antioch."),
    ],
    "seljuk": [
        ("Independent Sultanate", "2 VP for control of 6 or more RC. Regional Powerhouse: 1 VP each for vassalization "
         "or neutralization of: Aleppo, Artoquid, Hetumid, Danishmends, Rubenid, Vasilid. \"Neutralized\" <5 owned "
         "locations, max of 3 VP."),
        ("Glory over All", "Control of Constantinople = WIN."),
    ],
}

# Faction abilities that change the CP of the Main Event put down each year:
# Feudal Economy (halve) and Bureaucratic Administration (double).
MAIN_CP = {"jerusalem": (1, 2), "antioch": (1, 2), "fatimids": (2, 1), "byzantium": (2, 1)}
MAIN_CP_RULE = {"jerusalem": "Feudal Economy: half", "antioch": "Feudal Economy: half",
                "fatimids": "Bureaucratic Administration: double", "byzantium": "Bureaucratic Administration: double"}


def main_cp(power: str, value: int) -> int:
    """A Main Event's CP for this power. A half rounds up: the Guidebook's
    rounding when none is specified ("round up from 1/2 or higher")."""
    num, den = MAIN_CP.get(power, (1, 1))
    return (2 * int(value) * num + den) // (2 * den)


def score(track: list, n: int):
    """The VP of the box ``n`` falls in (or WIN)."""
    out = track[0][1]
    for low, vp in track:
        if n >= low:
            out = vp
    return out


def inputs(gv: dict, power: str) -> dict:
    cur = ((gv.get("cos") or {}).get("vp_in") or {}).get(power)
    base = dict(START_1110.get(power, {}))
    base.update(cur or {})
    return base


def compute(gv: dict, positives: Dict[str, int]) -> Dict[str, dict]:
    out = {}
    for p, tr in TRACKS.items():
        inp = inputs(gv, p)
        cats = {
            "campaign": score(tr["campaign"], int(inp.get("titles") or 0)),
            "civic": score(tr["civic"], int(inp.get("routes") or 0)),
            "political": score(tr["political"], int(positives.get(p, 0))),
            "religious": score(tr["religious"], int(inp.get("majority") or 0)),
            "mission": max(0, min(5, int(inp.get("mission") or 0))),
        }
        wins = [c for c, v in cats.items() if v == WIN]
        total = sum(v for v in cats.values() if v != WIN)
        out[p] = {"inputs": inp, "positive": int(positives.get(p, 0)), "vp": cats, "wins": wins, "total": total}
    return out


def victory(scores: Dict[str, dict], year_end: bool = True) -> Optional[dict]:
    """A WIN box wins at once ("wins immediately"); otherwise more than 20 VP
    and the most (alone), "at year's end" only (Year End, step 5; Daniel
    Hartsig, 4 Dec 2026): ``year_end`` False checks the WIN boxes alone."""
    win = [p for p, s in scores.items() if s["wins"]]
    if len(win) == 1:
        p = win[0]
        return {"power": p, "how": f"WIN on the {', '.join(scores[p]['wins'])} track"}
    if len(win) > 1:
        return {"power": None, "how": "WIN boxes reached by " + ", ".join(win) + ": the players decide", "tied": win}
    if not year_end:
        return None
    best = max(s["total"] for s in scores.values())
    top = [p for p, s in scores.items() if s["total"] == best]
    if best > 20 and len(top) == 1:
        return {"power": top[0], "how": f"{best} VP, more than 20 and the most"}
    return None


def set_input(gv: dict, power: str, field: str, value) -> Tuple[object, object]:
    if power not in TRACKS:
        raise ValueError(f"No power {power!r}")
    cos = gv.setdefault("cos", {})
    row = cos.setdefault("vp_in", {}).setdefault(power, dict(START_1110[power]))
    if field == "policy":
        names = [n for n, _ in POLICIES[power]]
        if value not in names:
            raise ValueError("The policies are " + ", ".join(names))
    elif field in INPUT_LABEL:
        if not isinstance(value, int) or value < 0 or value > (5 if field == "mission" else 999):
            raise ValueError("Mission VP is 0 to 5" if field == "mission" else "A count is a whole number, 0 or more")
    else:
        raise ValueError(f"Unknown field {field!r}")
    before = row.get(field)
    row[field] = value
    return before, value

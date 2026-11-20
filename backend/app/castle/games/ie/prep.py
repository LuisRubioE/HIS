"""IE Prep Phase discard for stability (10.4), on the server (Phase 2, PR 3).

Until now the page did it in three separate writes (ie-map.js prepDiscard):
the random discard, then the stability marker (or India's), then the note that
the player had used it this turn; a failure between them lost the card for
nothing. It is one server action now: the route discards the card and this
module moves the marker and keeps the note, all saved together.

  - Once per Prep Phase, a player discards a random card from hand (never a
    home card or a mandatory event) for +1 stability, up to 6.
  - The UK may flip India to its stable side instead.
  - Refused (before any card is lost) when it would gain nothing: stability
    at 6 already, or India stable already. The page used to discard anyway.
"""
import copy
import re
from typing import Optional, Tuple

PLAYERS = ("germany", "uk", "france", "austria", "russia", "ottoman")
KINDS = ("stab", "india")
TOP = 6


def done_this_turn(gv: dict, turn: int) -> list:
    raw = (gv or {}).get("ie_prep_stability")
    raw = raw if isinstance(raw, dict) else {}
    v = raw.get(str(turn))
    return v if isinstance(v, list) else []


def _markers(gv: dict) -> Optional[list]:
    ms = (gv or {}).get("ie_markers")
    return ms if isinstance(ms, list) else None


def _stability(ms: list, p: str):
    m = next((x for x in ms if isinstance(x, dict) and x.get("type") == f"{p}_stability"), None)
    k = re.search(r"\.(\d+)$", (m or {}).get("space") or "")
    return m, (int(k.group(1)) if k else None)


def _india(ms: list):
    return next((x for x in ms if isinstance(x, dict) and x.get("type") == "uk_india"), None)


def problem(gv: dict, p: str, kind: str, turn: int) -> Optional[str]:
    if p not in PLAYERS:
        return "Only a player discards for stability"
    if kind not in KINDS:
        return "Unknown choice"
    if kind == "india" and p != "uk":
        return "Only the UK flips India"
    if p in done_this_turn(gv, turn):
        return "Already done this Prep Phase"
    ms = _markers(gv)
    if ms is None:
        return "The map is not set up yet"
    if kind == "stab":
        m, n = _stability(ms, p)
        if m is None or n is None:
            return "No stability marker on the map"
        if n >= TOP:
            return f"Stability is at {TOP} already: a discard would gain nothing"
    else:
        m = _india(ms)
        if m is None or not m.get("face"):
            return "India is stable already: a discard would gain nothing"
    return None


def apply(gv: dict, p: str, kind: str, turn: int) -> Tuple[dict, dict]:
    """The marker and the note, on a copy of the game's variables: (new gv, what the journal says)."""
    gv = copy.deepcopy(gv or {})
    ms = _markers(gv)
    j = {"player": p, "kind": kind, "turn": turn}
    if kind == "stab":
        m, n = _stability(ms, p)
        m["space"] = re.sub(r"\d+$", str(n + 1), m["space"])
        j.update({"from": n, "to": n + 1})
    else:
        m = _india(ms)
        m.pop("face", None)
    raw = dict(gv.get("ie_prep_stability")) if isinstance(gv.get("ie_prep_stability"), dict) else {}
    raw[str(turn)] = done_this_turn(gv, turn) + [p]
    gv["ie_prep_stability"] = raw
    return gv, j

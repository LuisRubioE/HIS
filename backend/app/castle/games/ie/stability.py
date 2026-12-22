"""Imperial Elegy: stability done by the server (phase IE-6 of
docs/CASTLE_IE_REGLAS_DISENO.md; catalogue N-1 to N-4; rulebook 7.1, 7.1.1, 20.8,
33.3, 33.4). Pure: functions of the markers (game_variables.ie_markers), in place
on the list they are given.

  - N-1 (7.1): stability runs from 0 to 6; a change never leaves the track.
  - N-2 (7.1.1, 20.8): the changes CASTLE knows of on its own. Here: a space that
    gains independence costs its loser 1 (20.8). The war's (major victory and
    defeat, conquest, a dreadnought lost) come with phase IE-5.
  - N-3 (33.4) Unstable Situation: whenever Austria-Hungary loses stability, a die,
    +1 for each nationality with rights (full citizenship keeps them, 33.4.1); 6 or
    more and nothing happens (IE-R37, resolved: "AU passes" means the roll
    succeeds); otherwise AU discards a random card or takes a -1 card marker (its
    choice; with no card to discard, the marker). Never during the Great War.
  - N-4 (33.3): France becomes the Third Republic when its stability reaches 1
    (READING: 1 or less, since a loss of several steps may pass through 1) or when
    it loses a war (IE-5, IE-R36); never during the Great War. The French
    government marker turns to its Third Republic side.
"""
import re
from typing import Dict, List, Optional

TOP = 6
BOTTOM = 0
UNSTABLE_TARGET = 6                      # 33.4: a roll of 6 or higher, and nothing happens
THIRD_REPUBLIC_AT = 1                    # 33.3: "if FR stability ever reaches 1"
AU_NATIONALITIES = ("italian", "polish", "czech", "croat", "hungarian", "romanian", "serbian", "bosnian")
CARD_MARKER_SPACE = "pd.{p}.events"      # where a card marker goes on a player display (hand_sizes reads pd.<p>.*)


def _marker(markers: list, t: str) -> Optional[dict]:
    return next((m for m in markers if isinstance(m, dict) and m.get("type") == t), None)


def value(markers: list, p: str) -> Optional[int]:
    """The power's stability, from its marker on its display (pd.<p>.stability.<n>)."""
    m = _marker(markers, f"{p}_stability")
    k = re.match(rf"^pd\.{re.escape(p)}\.stability\.(\d+)$", (m or {}).get("space") or "")
    return int(k.group(1)) if k else None


def change(markers: list, p: str, delta: int) -> Optional[dict]:
    """In place: the stability marker moves by delta, never off the track (N-1).
    {"power", "from", "to", "lost"} or None with no marker on the track."""
    was = value(markers, p)
    if was is None:
        return None
    new = max(BOTTOM, min(TOP, was + int(delta)))
    _marker(markers, f"{p}_stability")["space"] = f"pd.{p}.stability.{new}"
    return {"power": p, "from": was, "to": new, "lost": max(0, was - new)}


def rights(markers: list) -> List[str]:
    """The nationalities with rights on Austria's display (full citizenship included)."""
    out = []
    for m in markers:
        g = re.match(r"^pd\.austria\.citizenship\.(\w+)$", (m or {}).get("space") or "")
        if (m or {}).get("type") == "austria_citizenship" and g and g.group(1) in AU_NATIONALITIES \
                and g.group(1) not in out:
            out.append(g.group(1))
    return out


def unstable_roll(markers: list, die: int) -> dict:
    """33.4 Unstable Situation: {"die", "drm", "total", "ok"}; ok: no further effect."""
    drm = len(rights(markers))
    total = int(die) + drm
    return {"die": int(die), "drm": drm, "total": total, "ok": total >= UNSTABLE_TARGET}


def take_card_marker(markers: list, p: str, kind: str = "card_minus1") -> dict:
    """In place: a card marker on the power's display (10.2: counted at the next deal,
    then taken off, 10.3)."""
    m = {"kind": "piece", "type": kind, "space": CARD_MARKER_SPACE.format(p=p)}
    markers.append(m)
    return m


def government(markers: list) -> Optional[int]:
    """France's government marker: 0 Second Empire, 1 Third Republic, 2 Third Republic
    (its 2 free CP used this turn); None without the marker."""
    m = _marker(markers, "france_government")
    return None if m is None else int(m.get("face") or 0)


def third_republic(markers: list) -> Optional[dict]:
    """In place, N-4: France at stability 1 or less under the Second Empire becomes the
    Third Republic. The caller says it is not the Great War."""
    if government(markers) != 0:
        return None
    s = value(markers, "france")
    if s is None or s > THIRD_REPUBLIC_AT:
        return None
    _marker(markers, "france_government")["face"] = 1
    return {"power": "france", "stability": s, "why": f"stability {s} (33.3)"}


def after_change(markers: list, ch: Optional[dict], great_war: bool = False) -> Dict[str, object]:
    """What follows a stability change by itself: {"third_republic": {...} | None,
    "unstable": True when Austria lost stability and must roll (33.4)}."""
    out: Dict[str, object] = {"third_republic": None, "unstable": False}
    if not ch or great_war:
        return out
    if ch["power"] == "france":
        out["third_republic"] = third_republic(markers)
    if ch["power"] == "austria" and ch["lost"] > 0:
        out["unstable"] = True
    return out

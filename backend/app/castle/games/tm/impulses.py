"""TM impulses (11.0), apart from the database (Phase 2, PR 9a;
docs/CASTLE_FASE2_DISENO.md section 16). In "warn" mode: the server keeps whose
impulse it is and says when someone else plays, without refusing.

game_variables.tm_impulse = {
  turn        the turn it is for (a new turn starts again from the first);
  n           impulses taken this turn;
  current     the player whose impulse it is now (None: nobody left);
  log         [{n, player, kind ('ops' | 'event' | 'pass'), card, cp, out_of_order}];
  passes      passes in a row (11.0: all four in a row end the phase; the table's
              own end, every player passed, is kept as it is);
}

The order (3.1): Muslim, Portugal, Spain, France. A player who has passed (and not
taken it back) is skipped, as the table plays: in the rulebook he would pass again.
A Response or Combat card played by someone whose impulse it is not is not an
impulse: those cards are played out of turn (11.0, 6.1).
"""
from typing import List, Optional, Tuple

ORDER = ("muslim", "portugal", "spain", "france")
MANDATORY_CP = 3                      # 6.1: a Mandatory Event gives 3 CP after it


def out_of_turn_card(natural_id: Optional[str], card_type: Optional[str]) -> bool:
    """Response and Combat cards (TM-042 to TM-062 in the deck), played out of turn."""
    if (card_type or "").lower() in ("response", "combat"):
        return True
    try:
        n = int(str(natural_id or "").split("-")[1])
    except (IndexError, ValueError):
        return False
    return str(natural_id).startswith("TM-") and 42 <= n <= 62


def fresh(turn: int, passed: set) -> dict:
    return {"turn": turn, "n": 0, "current": next_after(None, passed), "log": [], "passes": 0}


def next_after(player: Optional[str], passed: set) -> Optional[str]:
    """The next player in impulse order after player (None: from the first) who has not passed."""
    start = ORDER.index(player) + 1 if player in ORDER else 0
    for k in range(len(ORDER)):
        p = ORDER[(start + k) % len(ORDER)]
        if p not in passed:
            return p
    return None


def note(state: Optional[dict], turn: int, player: str, kind: str, passed: set, card: Optional[str] = None,
         cp: int = 0, out_of_turn: bool = False) -> Tuple[dict, List[str]]:
    """An impulse taken (or an out-of-turn card): the new state and the warnings.
    passed: the players who have passed, after this one."""
    st = dict(state) if state and state.get("turn") == turn else fresh(turn, set(passed) - {player})
    st["log"] = list(st.get("log") or [])
    warnings = []
    expected = st.get("current")
    if out_of_turn and player != expected:
        st["log"].append({"n": st["n"], "player": player, "kind": "response", "card": card})
        return st, []
    if expected and player != expected:
        warnings.append(f"it was {label(expected)}'s impulse, not {label(player)}'s (11.0: impulses in the order "
                        f"Muslim, Portugal, Spain, France)")
    st["n"] = int(st.get("n") or 0) + 1
    st["log"].append({"n": st["n"], "player": player, "kind": kind, "card": card, "cp": int(cp or 0),
                      "out_of_order": bool(warnings)})
    st["passes"] = int(st.get("passes") or 0) + 1 if kind == "pass" else 0
    st["current"] = next_after(player, set(passed))
    return st, warnings


def unpass(state: Optional[dict], turn: int, player: str, passed: set) -> dict:
    """A player takes back a pass: if nobody is left, the impulse is his."""
    st = dict(state) if state and state.get("turn") == turn else fresh(turn, passed)
    if st.get("current") is None:
        st["current"] = player
    return st


def label(p: Optional[str]) -> str:
    return {"muslim": "the Muslim player", "portugal": "Portugal", "spain": "Spain", "france": "France"}.get(p or "", p or "nobody")


def last_of(state: Optional[dict], turn: int, player: str) -> Optional[dict]:
    """The player's latest impulse this turn (not a response)."""
    if not state or state.get("turn") != turn:
        return None
    return next((e for e in reversed(state.get("log") or []) if e.get("player") == player and e.get("kind") != "response"), None)

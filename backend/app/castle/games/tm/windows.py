"""TM card windows: who is asked (the owner's decision, 21 November 2026,
after PR 4a: a private setting per player, like Witchcraft's).

Each window of a move into the enemy (engagement.py) and of its battle
(battle.py) is open to the players the rule or the card allows. Asking all
of them every time made the table wait on every move next to an enemy. Now
each player says, in private and ahead of time, per group of windows:

  held   ask me only when I hold a card that fits (the default);
  ask    always ask me (to bluff: a pause then says nothing about my hand);
  never  never ask me.

A window waits only for those who want to be asked; when nobody does, it
closes at once, as if everybody had passed. While a window is open the
public game state does not say who it waits for (schemas._scrub_game_variables
hides it); each player learns only whether they themselves are asked
(GET .../tm/engagement/mine). The decisions that are a player's own (whether
to intercept, avoid battle, charge, the losses, the retreat) are always asked.
"""
from typing import Callable, Dict, List, Optional

PRIVATE_KEY = "tm_window_cfg"
MODES = ("held", "ask", "never")
COMBAT = ("TM-042", "TM-043", "TM-044", "TM-045", "TM-046")
# window step -> (group, the cards that fit)
WINDOWS: Dict[str, tuple] = {
    "rains": ("rains", ("TM-059",)),
    "ambush": ("ambush", ("TM-048",)),
    "organized": ("organized", ("TM-054",)),
    "pursuit": ("pursuit", ("TM-050",)),
    "b_resp": ("before_battle", ("TM-053", "TM-061")),
    "b_cancel": ("cancel", ("TM-048", "TM-062")),
    "b_after": ("leadership", ("TM-051",)),
    "b_pursuit": ("pursuit", ("TM-050",)),
    "b_catt": ("combat", COMBAT),
    "b_cdef": ("combat", COMBAT),
    # the assault (assault.py)
    "a_rains": ("rains", ("TM-059",)),
    "a_resp": ("before_battle", ("TM-053", "TM-061")),
    "a_cancel": ("cancel", ("TM-048", "TM-062")),
    "a_after": ("after_assault", ("TM-051", "TM-052")),
    "a_sack": ("sack", ("TM-056",)),
    "a_catt": ("combat", ("TM-042", "TM-046")),
    "a_cdef": ("combat", ("TM-042", "TM-044", "TM-046")),
    # a naval move (naval.py)
    "n_rains": ("rains", ("TM-059",)),
    "n_fog_i": ("sea_fog", ("TM-057",)),
    "n_fog_a": ("sea_fog", ("TM-057",)),
    "n_catt": ("combat", ("TM-042",)),
    "n_cdef": ("combat", ("TM-042",)),
    "n_cancel": ("cancel", ("TM-062",)),
    "n_adm_before": ("admiralty", ("TM-047",)),
    "n_after": ("admiralty", ("TM-047",)),
    # piracy (piracy.py)
    "p_rains": ("rains", ("TM-059",)),
    "x_rains": ("rains", ("TM-059",)),
}
GROUPS = {
    "rains": "Torrential Rains, against another player's move",
    "ambush": "Ambush, after a failed interception",
    "organized": "Organized Retreat, after a failed avoid battle",
    "pursuit": "Cavalry Pursuit, after avoid battle or a battle won",
    "before_battle": "Nobles Return Home or Mercenary Militias, before a battle",
    "combat": "my Combat cards, in a battle of mine",
    "cancel": "Ambush or Witchcraft, against a Combat card just played",
    "leadership": "Leadership, after the roll of a battle of mine",
    "after_assault": "Leadership or Master of Siege Artillery, after an assault roll",
    "sack": "Sack, after taking a space by assault",
    "sea_fog": "Sea Fog, after a naval interception or a failed naval avoid battle",
    "admiralty": "Admiralty, before (for the Nasrid) or after the roll of a naval combat",
}


def is_window(st: Optional[dict]) -> bool:
    return bool(st) and st.get("step") in WINDOWS


def config(gv: dict, player: str) -> Dict[str, str]:
    raw = ((gv or {}).get(PRIVATE_KEY) or {}).get(player) or {}
    return {g: (raw.get(g) if raw.get(g) in MODES else "held") for g in GROUPS}


def fits(step: str, player: str, side: Optional[str] = None) -> tuple:
    """The cards that answer this window for this player."""
    cards = WINDOWS[step][1]
    if step in ("b_catt", "b_cdef", "a_catt", "a_cdef"):
        out = [c for c in cards if not (c == "TM-044" and step in ("b_catt", "a_catt")) and not (c == "TM-045" and player == "muslim")]
        return tuple(out)
    return cards


def wants(gv: dict, step: str, player: str, holds: Callable[[str, str], bool]) -> bool:
    mode = config(gv, player)[WINDOWS[step][0]]
    if mode == "ask":
        return True
    if mode == "never":
        return False
    return any(holds(player, c) for c in fits(step, player))


def screen(gv: dict, st: dict, holds: Callable[[str, str], bool]) -> List[str]:
    """Of those a window is open to, the ones who want to be asked."""
    return [p for p in (st.get("waiting") or []) if wants(gv, st["step"], p, holds)]


def public(st: Optional[dict]) -> Optional[dict]:
    """The sequence as everybody may see it: an open window does not say who it waits for."""
    if not is_window(st):
        return st
    out = dict(st)
    out["waiting"] = []
    out["hidden_wait"] = True
    return out

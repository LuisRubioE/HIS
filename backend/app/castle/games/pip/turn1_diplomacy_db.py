"""The adapter of PIP's Turn 1 limited diplomacy: game_variables.pip_turn1
and the journal (pip/turn1_diplomacy.py has the rules)."""
from typing import Callable, List

from ..common.phase import Event


def run(db, game, user_id, user_name, fn: Callable[..., List[Event]], *args) -> None:
    """Load pip_turn1, apply the rules, save it and write the journal lines
    (raises RuleError, changing nothing, when the rules refuse)."""
    from ... import deck_engine as de
    st = dict((game.game_variables or {}).get("pip_turn1") or {})
    events = fn(st, *args)
    de._pip_t1_save(game, st)
    db.flush()
    turn = de._current_turn(db, game.id)
    for e in events:
        if e.system:
            de._log(db, game.id, turn, None, "system", e.action_type, e.data)
        else:
            de._log(db, game.id, turn, user_id, user_name, e.action_type, e.data)

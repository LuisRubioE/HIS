"""The game types CASTLE hosts, and what each one adds to the common machinery
(docs/CASTLE_FASE0_DISENO.md, 5.8).

Recording commands (castle/commands.py) is the same for every game. What
differs from one game to another is declared here, so that adding a game, or
retiring one, means touching one entry and not the recorder:

* ``free_edit_verbs``: endpoints that write the board freely (recorded as
  kind "free_edit"; the change that was actually applied is kept as the
  command's ``effect``).
* ``private_gv_keys``: game_variables keys that must never reach a client.
  Today they are scrubbed by schemas._scrub_game_variables; a test keeps the
  two lists in step. Phase 1 builds the per-player view on this.
* ``fingerprint_extra``: state that only exists in this game and lives outside
  the common tables (castle/fingerprint.py covers the common ones, including
  every phase table, for every game).
* ``retired``: the game is leaving CASTLE (5.9): no new games; existing ones
  stay readable.
"""
from dataclasses import dataclass, field
from typing import Callable, Dict, FrozenSet, Optional

# Free board edits shared by every game: the board, VP and hand-size editor.
_COMMON_FREE_EDITS = frozenset({"games.update_variables"})


@dataclass(frozen=True)
class GameTypeSpec:
    code: str
    name: str
    free_edit_verbs: FrozenSet[str] = field(default_factory=lambda: _COMMON_FREE_EDITS)
    private_gv_keys: FrozenSet[str] = frozenset()
    fingerprint_extra: Optional[Callable] = None     # (db, game) -> dict
    retired: bool = False


GAME_TYPES: Dict[str, GameTypeSpec] = {
    "tm": GameTypeSpec(
        "tm", "Tanto Monta",
        # Response-card settings and the Espionage decision are private to
        # their holder (deck_engine._TM_RESP_KEY, tm_espionage.PRIVATE).
        private_gv_keys=frozenset({"tm_resp_cfg", "tm_esp_private"}),
    ),
    "pip": GameTypeSpec("pip", "Primus Inter Pares"),
    "ie": GameTypeSpec("ie", "Imperial Elegy"),
    "vq": GameTypeSpec("vq", "Virgin Queen"),
}

# A game type missing here is still recorded, with the common defaults; a test
# checks that every type in use has its own entry.
_DEFAULT = GameTypeSpec("?", "Unknown game type")


def spec_for(code: Optional[str]) -> GameTypeSpec:
    return GAME_TYPES.get((code or "").lower(), _DEFAULT)


def all_private_gv_keys() -> FrozenSet[str]:
    keys = set()
    for spec in GAME_TYPES.values():
        keys |= spec.private_gv_keys
    return frozenset(keys)

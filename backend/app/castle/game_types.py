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
from typing import Callable, Dict, FrozenSet, Optional, Tuple

# Free board edits shared by every game: the board, VP and hand-size editor.
_COMMON_FREE_EDITS = frozenset({"games.update_variables"})


@dataclass(frozen=True)
class PhaseSpec:
    """One step of a game's turn (docs/CASTLE_FASE1_DISENO.md, 7.1).
    ``rules`` names the module whose pure rules run it once it has been
    separated from the routes (castle/games/...), else None; ``note`` says
    what CASTLE does there today."""
    name: str
    rule: str = ""                     # the rulebook section
    rules: Optional[str] = None
    note: str = ""


_DIPLOMACY = "castle.games.common.diplomacy"


@dataclass(frozen=True)
class GameTypeSpec:
    code: str
    name: str
    free_edit_verbs: FrozenSet[str] = field(default_factory=lambda: _COMMON_FREE_EDITS)
    private_gv_keys: FrozenSet[str] = frozenset()
    fingerprint_extra: Optional[Callable] = None     # (db, game) -> dict
    # game_variables keys that are a player's own settings, not the game's state: the
    # moderator's undo leaves them as they are (docs/CASTLE_DESHACER_DISENO.md, 7.3)
    undo_keep_keys: FrozenSet[str] = frozenset()
    # of those, the decisions taken ahead: one made after the point restored goes with the rest
    undo_plan_keys: FrozenSet[str] = frozenset()
    retired: bool = False
    # its finished games can be watched again, play by play (castle/film.py)
    replay: bool = False
    phases: Tuple[PhaseSpec, ...] = ()     # the turn, in order


GAME_TYPES: Dict[str, GameTypeSpec] = {
    "tm": GameTypeSpec(
        "tm", "Tanto Monta",
        # Response-card settings, the Espionage decision and the card-window
        # settings are private to their holder (deck_engine._TM_RESP_KEY,
        # tm_espionage.PRIVATE, games/tm/windows.PRIVATE_KEY).
        private_gv_keys=frozenset({"tm_resp_cfg", "tm_esp_private", "tm_window_cfg", "tm_pass_plan", "tm_plans", "tm_impulse_gate",
                                   "tm_battle_orders", "tm_stolen_cards"}),
        # the same settings games/tm/undo.py leaves out of its check
        undo_keep_keys=frozenset({"tm_window_cfg", "tm_resp_cfg", "tm_pass_plan", "tm_plans", "tm_battle_orders"}),
        undo_plan_keys=frozenset({"tm_pass_plan", "tm_plans"}),
        replay=True,
        phases=(
            PhaseSpec("card_draw", "8", note="server: Charisma, Aragon, noble houses, Perpignan rolls, the deal"),
            PhaseSpec("diplomacy", "9", _DIPLOMACY, "the panel's rounds (common); ransoms 9.3 and wars 9.4: tm_diplomacy.py"),
            PhaseSpec("spring", "10", note="Espionage, Headlines, naval escort, deployment: tm_espionage.py, headlines, tm_spring.py"),
            PhaseSpec("action", "11-17", note="card mechanics only; the map is edited by hand"),
            PhaseSpec("winter", "18", note="server: rolls 18.3/18.5/18.8, replacements 18.6, the rest by hand"),
            PhaseSpec("victory", "22", note="server: surrenders, VP awards, the record, the winner"),
        ),
    ),
    "pip": GameTypeSpec("pip", "Primus Inter Pares", phases=(
        PhaseSpec("turn1_opening", rules="castle.games.pip.turn1_diplomacy",
                  note="Turn 1 only: Civitate, the two limited negotiations (separated), the Macedonian Dynasty"),
        PhaseSpec("diplomacy", rules=_DIPLOMACY, note="from Turn 2"),
        PhaseSpec("spring", note="deployment, by hand on the map"),
        PhaseSpec("edicts", note="routers/edicts.py"),
        PhaseSpec("action", note="card mechanics only"),
        PhaseSpec("winter", note="server: ruler mortality, the Conclave, Romanos IV"),
    )),
    "ie": GameTypeSpec("ie", "Imperial Elegy", replay=True,
                       # the event under way may name a card played face down (games/ie/events.py); the response
                       # settings are their holder's (games/ie/responses.py)
                       private_gv_keys=frozenset({"ie_event", "ie_resp"}), phases=(
        PhaseSpec("preparation", "10", note="the deal and the stability discard"),
        PhaseSpec("diplomacy", rules=_DIPLOMACY),
        PhaseSpec("action", note="card mechanics only"),
        PhaseSpec("national_goals", note="end of turns 1, 3 and 5"),
        PhaseSpec("great_war", note="its own turn track once detonated (the full IE sequence is to be confirmed)"),
    )),
    # Castles of Sand (beta): the board, the cards and the tables, no rules
    # enforcement yet (castle/games/cos). A CASTLE turn is one year.
    "cos": GameTypeSpec("cos", "Castles of Sand", phases=(
        PhaseSpec("new_year", "Turns 2", note="the draw (3 Main + 3 Response), the decade's unique cards, secret initiative bids, the face-down Main Event"),
        PhaseSpec("player", "Turns 3", note="six per year: the dominant player's Main Event, then act or pass with council tokens; by hand"),
        PhaseSpec("interim", "Turns 4", note="Holy War, timers, construction, banking, convoys, upkeep and the seasonal event; by hand"),
    )),
    "vq": GameTypeSpec("vq", "Virgin Queen"),     # recorded and replayed, its rules not separated: it leaves CASTLE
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

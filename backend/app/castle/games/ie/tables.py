"""Imperial Elegy: the game tables as data (phase IE-0 of docs/CASTLE_IE_REGLAS_DISENO.md).

Read from the official Vassal module's charts and player displays (IE 1.0.0; the
images are the same in 1.1.0-beta.4) and checked against the rulebook (21 December
2026, design section 8.1). Short labels and numbers only.

Where the code already holds a table it is not copied here: this module points at
the existing constant, and tests/test_ie_data.py checks that the constant agrees
with the printed value.
  - keys to manpower: end_phase.TABLES, end_phase.UK_COLONIAL, end_phase.OT_ARAB;
  - France's colonial manpower bonus: end_phase.FRANCE_COLONIAL_BONUS;
  - stability battle modifiers: battle.BM, battle.OT_BM, battle.OT_ARAB_BM;
  - Industrialization targets: industrialize.TARGET / DEFAULT_TARGET;
  - Flashpoint cards: hand_sizes._FP_CARDS; the colonial key card: hand_sizes._COLONIAL_CARD;
  - the cards from industry and stability: hand_sizes.ie_hand_size (logic, not a constant).

Open source conflicts (design section 8.1), today's behaviour kept:
  - IE-R47 India's stability: a two sided marker in the rulebook (33.2.2), a 0 to 4
    track on the UK display art. CASTLE follows the marker (INDIA_STABILITY).
  - IE-R48 manpower above the top of its track: end_phase clamps it to the top cell
    and the excess is lost (MANPOWER_TOP).
  - IE-R49 Denmark's third choice on the Minor Power Alliance table: none in the
    rulebook, Germany on the play aid. Kept as the rulebook (MINOR_ALLIANCE_TABLE).
"""
from typing import Dict, Optional, Tuple

from ...hand_sizes import _COLONIAL_CARD, _FP_CARDS
from . import battle, end_phase, industrialize

POWERS = ("germany", "uk", "france", "austria", "russia", "ottoman")

# ── World Tension Track and the Great War turn track (the world map) ────────
WTT_TOP = 5
WTT_NO_WAR = 3            # box 3: "Cannot Declare War" (12.17.1)
WTT_CRISIS = 5            # box 5: roll on the Crisis table (23.0)
GW_TURNS = (0, 1, 2, 3, 4, 5)
GW_TRENCHES_FROM = 1      # GW turn 1, "First Year (Trenches)" (28.1)

# ── Crisis table (23.0; the "CRISIS TRACK" chart) ───────────────────────────
# Each row is the event of the card that pushed the WTT to 5; results for a d6 roll
# of 1 to 6. Result codes are in CRISIS_RESULTS.
CRISIS_TABLE: Tuple[dict, ...] = (
    {"key": "assassination", "event": "Assassination", "cards": ("IE-017",), "incident": "blame",
     "results": ("minority_nationality", "minority_nationality", "bordering_nation", "bordering_nation", "ic", "ic")},
    {"key": "naval_arms_race", "event": "Naval Arms Race", "cards": ("IE-092",), "incident": "naval_incident",
     "results": ("fired_on_fishing_boats", "colonial_proxy_war", "colonial_proxy_war", "ic", "ic", "ic")},
    {"key": "powder_keg_1", "event": "Powder Keg/Balkan Wars: step 1", "cards": ("IE-053", "IE-100"),
     "incident": "random_balkan_state_threatened_by",
     "results": ("balkan_twice", "balkan_twice", "balkan_once", "balkan_once", "ic", "ic")},
    {"key": "powder_keg_2", "event": "Powder Keg/Balkan Wars: step 2", "cards": ("IE-053", "IE-100"),
     "incident": "balkan_state_appeals_to",
     "results": ("ally_else_russia", "ally_else_france", "ally_else_france", "ally_else_austria", "ic", "ic")},
    {"key": "black_hand_1", "event": "The Black Hand: step 1", "cards": ("IE-101",), "incident": "target",
     "results": ("germany", "uk", "france", "russia", "austria", "ottoman")},
    {"key": "black_hand_2", "event": "The Black Hand: step 2", "cards": ("IE-101",),
     "incident": "terrorism_supported_by",
     "results": ("minority_nationality", "minority_nationality", "bordering_nation", "bordering_nation", "ic", "ic")},
    {"key": "bosnian_crisis", "event": "Bosnian Crisis", "cards": ("IE-103",), "incident": "outraged_by_annexation",
     "results": ("balkan_twice", "russia_unless_au_ally", "ottoman_unless_au_ally", "ic", "ic", "ic")},
    {"key": "moroccan_crisis", "event": "Moroccan Crisis/'Urabi Revolt", "cards": ("IE-102", "IE-071"),
     "incident": "outraged_by_annexation",
     "results": ("losing_power", "losing_power", "losing_power", "ic", "ic", "ic")},
    # the chart says "Impulsive Leader"; the card is Impulsive Ruler
    {"key": "impulsive_ruler", "event": "Impulsive Leader", "cards": ("IE-105",), "incident": "rash_decision_by",
     "results": ("germany", "uk", "france", "russia", "austria", "ottoman")},
    # "Roll on state table for target": the rules do not say who the target is
    {"key": "alliance_system", "event": "Alliance System/Shifting Alliances", "cards": ("IE-111", "IE-015"),
     "incident": "state_table_target",
     "results": ("border_incident", "border_incident", "espionage", "espionage", "ic", "ic")},
)
CRISIS_RESULTS: Dict[str, str] = {
    "minority_nationality": "Minority Nationality",
    "bordering_nation": "Bordering Nation (special result, 23.3)",
    "ic": "International Conference: no Great War, WTT back to 4; once per game, reroll a second one",
    "fired_on_fishing_boats": "Fired on fishing boats",
    "colonial_proxy_war": "Colonial proxy war",
    "balkan_twice": "Balkan States table, roll twice (special result, 23.3)",
    "balkan_once": "Balkan States table, roll once (special result, 23.3)",
    "ally_else_russia": "Its ally (Russia if none)",
    "ally_else_france": "Its ally (France if none)",
    "ally_else_austria": "Its ally (Austria if none)",
    "russia_unless_au_ally": "Russia (treat as a 1 if allied to AU)",
    "ottoman_unless_au_ally": "Ottomans (treat as a 1 if allied to AU)",
    "losing_power": "Losing Power",
    "border_incident": "Border incident",
    "espionage": "Espionage",
    **{p: p for p in POWERS},
}
CRISIS_SPECIAL = frozenset({"bordering_nation", "balkan_twice", "balkan_once"})   # the chart's "**" (23.3, 23.4)
CRISIS_UNLESS_AU_ALLY_AS = 1          # "†": treat as a 1 if the player is allied to AU
CRISIS_ABOVE_6 = "ic"                 # results above 6 count as an International Conference
IC_WTT_RESET = 4
IC_ONCE_PER_GAME = True
CRISIS_DRM = {"IE-067": 2}            # International Conference; not against Impulsive Ruler
BALKAN_STATES = {1: "choice", 2: "bosnia", 3: "serbia", 4: "bulgaria", 5: "romania", 6: "greece"}

# ── Flashpoints (3.3; PAC p.2 and the Flashpoint Track) ─────────────────────
# need: ("keys", n) control n keys; ("most_keys", min) the most keys (at least min);
# ("spaces", n) control n spaces; ("suez", None) the canal built and Egypt controlled.
# The card bonus is hand_sizes._FP_CARDS (marker "fp_<key>").
FLASHPOINTS: Dict[str, dict] = {
    "germany": {"need": ("keys", 8)},
    "italy": {"need": ("keys", 4)},
    "china_japan": {"need": ("keys", 3)},
    "africa": {"need": ("most_keys", 5)},
    "low_countries": {"need": ("keys", 2)},
    "balkans": {"need": ("most_keys", None)},
    "central_europe": {"need": ("keys", 3)},
    "great_game": {"need": ("keys", 3)},
    "caucasus": {"need": ("spaces", 5)},
    "suez": {"need": ("suez", None)},
}
for _k, _f in FLASHPOINTS.items():
    _f["cards"] = _FP_CARDS["fp_" + _k]
POWER_PROJECTION_DOMINATORS = 2       # the two highest (industrialize.dominating)
POWER_PROJECTION_IND_DRM = 1          # +1 to Industrialization; no cards

# ── the player displays ─────────────────────────────────────────────────────
# Stability effects: battle modifier (bm; the Ottoman Arab armies abm), VP penalty at
# scoring (7.1), cards. Battle modifiers are battle.BM / OT_BM / OT_ARAB_BM.
STABILITY_TOP = 6
STABILITY_VP = {0: -2, 1: -1, 2: -1}
STABILITY_CARDS = {0: -1, 1: -1, 6: 1}
STABILITY_CARDS_RU = {0: -1, 1: -1, 5: 1, 6: 1}          # Tsarist Repression (33.5): +1 at 5 and 6
STABILITY_BM = battle.BM
STABILITY_BM_OT = battle.OT_BM
STABILITY_ABM_OT = battle.OT_ARAB_BM                     # BM and ABM: apply the worst, never both


def stability_cards(power: str, stability: int) -> int:
    return (STABILITY_CARDS_RU if power == "russia" else STABILITY_CARDS).get(stability, 0)


# Industry: cards dealt (4.1.1, 10.2), steps from (industry, cards); the top of the track.
INDUSTRY_CARDS = ((0, 3), (3, 4), (6, 5))
INDUSTRY_TOP = {p: 6 for p in POWERS}
INDUSTRY_TOP["germany"] = 7
INDUSTRIALIZE_TARGET = {p: industrialize.target(p) for p in POWERS}
HAND_MIN = 3                           # never fewer than 3 cards (10.2)

# Manpower: (from keys, manpower) rows, from end_phase. The track tops are the
# displays' (and the board's cells).
MANPOWER_BY_KEYS = end_phase.TABLES
MANPOWER_UK_COLONIAL = end_phase.UK_COLONIAL
MANPOWER_OT_ARAB = end_phase.OT_ARAB
# IE-R48: a bonus that would pass the top (France's colonial +1, the GE or AU
# unification bonus) is clamped to the top by end_phase and the excess is lost.
# Kept so until the table rules otherwise.
MANPOWER_TOP = {"germany": 5, "france": 5, "austria": 5, "ottoman": 5, "uk": 4, "russia": 6}
MANPOWER_START = {"germany": 2, "france": 4, "austria": 4, "russia": 5,
                  "uk": {"uk": 3, "colonial": 1}, "ottoman": {"turkish": 3, "arab": 1}}
STABILITY_START = {p: 3 for p in POWERS}
INDUSTRY_START = {"germany": 1, "uk": 2, "france": 1, "austria": 1, "russia": 0, "ottoman": 0}
RESERVE_LIMIT_RU_BONUS = 1             # reserves <= min(manpower, industry), Russia +1 (7.3, 33.5)

# Which keys count on each display's keys track, and the automatic victory (2.2.4).
KEYS_TRACK = {"germany": "territorial", "france": "territorial", "austria": "all", "uk": "territorial",
              "russia": "all_plus_tsrr", "ottoman": "non_arab"}
AUTO_VICTORY_KEYS: Dict[str, Optional[int]] = {"germany": 15, "france": 15, "austria": 15, "russia": 20,
                                               "ottoman": 14, "uk": None}

# Colonial keys: the card at 4 (UK 14) is hand_sizes._COLONIAL_CARD; France's +1
# manpower at 6 is end_phase.FRANCE_COLONIAL_BONUS.
COLONIAL_CARD_AT = _COLONIAL_CARD
COLONIAL_MANPOWER_AT = {"france": end_phase.FRANCE_COLONIAL_BONUS}
COLONIAL_VP = {"germany": (6, 2)}      # 6 or more colonial keys: +2 VP (not yet scored by CASTLE)
COLONIAL_KEYS_START = {"germany": 0, "france": 0, "uk": 7}

# IE-R47: India's stability is the rulebook's two sided marker (33.2.2), not the
# 0 to 4 track drawn on the UK display. Kept so until the table rules otherwise.
INDIA_STABILITY = ("stable", "unstable")

# ── Minor Power Alliance table (13.4.3) ─────────────────────────────────────
# First, second and third choice; a pair means both players roll a die and the
# higher goes first (rerolling ties). None: no further choice.
MINOR_ALLIANCE_TABLE: Dict[str, Tuple[Optional[Tuple[str, ...]], ...]] = {
    "netherlands_belgium": (("uk", "germany"), ("france",), None),
    # IE-R49: the play aid prints Germany as Denmark's third choice; the rulebook
    # prints none. Kept as the rulebook until the table rules otherwise.
    "denmark": (("uk", "france"), ("germany", "russia"), None),
    "german_state": (("austria", "germany"), ("russia",), ("france",)),
    "balkan_state": (("russia", "austria"), ("france",), ("uk",)),
    "greece": (("uk", "russia"), ("france", "austria"), None),
    "italy": (("france", "austria"), ("germany",), ("uk",)),           # Italy or an Italian minor
    "egypt": (("uk", "france"), ("ottoman",), None),
    "persia": (("uk", "russia"), ("france",), ("ottoman",)),
    "qing_china": (("uk", "france"), ("russia",), None),
    "japan": (("uk", "france"), ("russia",), None),
    "poland": (("france",), ("austria", "germany"), None),             # once independent
    "ireland": (("france",), ("germany",), None),                      # once independent
}

# ── Italy (22.1, 22.3.1; PAC p.3) ───────────────────────────────────────────
ITALIAN_MINOR_TABLE = ((None, 0, "lost_dream"), (1, 1, "uprising"), (2, 3, "petitions_foreign_power"),
                       (4, 5, "internal_war"), (6, None, "nationalist_wave"))
ITALIAN_MINOR_DRM_DOMINATOR = -2       # optional, for the Italy flashpoint's dominator
KINGDOM_OF_ITALY_TABLE = ((None, 2, "king_vacillates"), (3, 4, "control_naval_base"),
                          (5, 6, "extra_army_and_naval_unit"), (7, None, "war_on_ot"))
KINGDOM_OF_ITALY_DRM_FROM_TURN = 5     # +1 from turn 5

# ── National Will (25.6): VP → (ECs, display track boosts) ──────────────────
NATIONAL_WILL = ((0, (0, 0)), (3, (1, 0)), (5, (1, 1)), (7, (1, 2)), (9, (1, 3)))


def step(rows, value: int):
    """The value of a (from, value) step table at `value`."""
    out = rows[0][1]
    for at, v in rows:
        if value >= at:
            out = v
    return out

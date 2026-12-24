"""Imperial Elegy: the card registry (phase IE-0 of docs/CASTLE_IE_REGLAS_DISENO.md,
section 5.5). One entry per card of the IE catalogue (tests/data_ie_catalog.json:
112 action cards, 49 National Goals, 10 Great War cards), classified by reading each
card's text as loaded in CASTLE (staging, GET /api/castle/cards/export?game_type=ie,
21 December 2026).

No card text here, on purpose: the repository is public and the texts stay in the
database. Each entry holds short codes only:

  name     a short English name (the card's title);
  kind     home | mandatory | event | response | combat (action cards, as the
           catalogue types them), ng (National Goal) or gw (Great War card);
  who      who may play it: "all", a tuple of powers, "not_ot" or "not_uk". Home
           cards and National Goals: their owner. Combat cards: "all", read as a
           participant in the battle (A-12);
  req      the play requirement or trigger printed on the card, as a snake_case
           code, or None. On a card with two options it is the first option's;
  timing   impulse | response | combat | industrialization | scoring (NGs) |
           gw_impulse | gw_combat | gw_response, or a tuple when the card can be
           played two ways (a response, or as an event in one's own impulse);
  remove   whether the card leaves the game after its event: True, False or
           "sometimes" (the card names when);
  tags     what the effect touches (TAGS below);
  bends    the catalogue rules (docs/CASTLE_IE_REGLAS_CATALOGO.md, section 2) the
           card clearly makes an exception to.

Two corrections over the loaded catalogue, from the card images (rulings of 21
December 2026, design section 8.1):
  - IE-101 The Black Hand: the loaded text is another game's. The card raises the
    WTT by 1; mandatory, 2 CP.
  - IE-049, 087, 088, 089, 102, 105, 108 and 112: the loaded text lacks the play
    requirement printed on the card; their `req` comes from the card. IE-105 is the
    only mandatory response (9.1.5): it must be played when the WTT increases.

Nothing here is enforced yet: the phases IE-1 and on read it.
"""
from typing import Dict, NamedTuple, Optional, Tuple, Union

POWERS = ("germany", "uk", "france", "austria", "russia", "ottoman")
KINDS = ("home", "mandatory", "event", "response", "combat", "ng", "gw")
WHO_CODES = ("all", "not_ot", "not_uk")
TIMINGS = ("impulse", "response", "combat", "industrialization", "scoring",
           "gw_impulse", "gw_combat", "gw_response")
TAGS = frozenset({
    # tracks and the player displays
    "stability", "wtt", "alliance_track", "mpit", "industry", "manpower", "city_of_light", "india", "tsrr",
    "power_projection", "flashpoint", "vp",
    # cards
    "draw", "discard", "discard_pile", "card_marker", "home_card", "ng", "no_pass",
    # the map
    "control", "influence", "pacification", "colonial", "minor_power", "home_space", "rebels", "woi",
    "nationality", "suez", "italy", "china", "japan", "usa",
    # forces and actions
    "cp_action", "recruit", "army_steps", "fleet", "fort", "ef", "ec",
    # wars
    "war", "land_battle", "naval_battle", "crisis", "gw_budget", "gw_entry", "trench",
    # timing
    "lasting", "end_phase",
    # National Goals
    "ranked", "partial_vp", "keys", "home_keys", "unification", "no_gw",
})

GE_AFTER_UNIFICATION = "ge_only_after_unification"   # "Playable by UK, FR, RU or GE (GE after unification)"
FOUR = ("uk", "france", "russia", "germany")


class Card(NamedTuple):
    name: str
    kind: str
    who: Union[str, Tuple[str, ...]] = "all"
    req: Optional[str] = None
    timing: Union[str, Tuple[str, ...]] = "impulse"
    remove: Union[bool, str] = False
    tags: Tuple[str, ...] = ()
    bends: Tuple[str, ...] = ()


C = Card
R, I = "response", "impulse"

REGISTRY: Dict[str, Card] = {
    # ── home cards (two per power) ──────────────────────────────────────────
    "IE-001": C("Otto von Bismarck", "home", ("germany",), tags=("stability", "war"), bends=("H-3", "H-13")),
    "IE-002": C("German General Staff", "home", ("germany",), tags=("stability", "discard_pile", "ec")),
    "IE-003": C("Sun Never Sets", "home", ("uk",),
                tags=("stability", "fleet", "cp_action", "ef", "pacification", "india", "fort"), bends=("E-9", "M-2")),
    "IE-004": C("Balance of Power", "home", ("uk",), "another_player_declares_war_not_bismarck", (R, I),
                tags=("stability", "war", "draw"), bends=("H-13", "H-14")),
    "IE-005": C("The City of Light", "home", ("france",), tags=("stability", "cp_action", "city_of_light")),
    "IE-006": C("Aux Armes, Citoyens!", "home", ("france",), tags=("recruit", "war", "stability", "discard_pile"),
                bends=("H-3", "H-8", "G-1")),
    "IE-007": C("Habsburg Dynasty", "home", ("austria",), tags=("minor_power", "card_marker"), bends=("G-9",)),
    "IE-008": C("Kaiserreich", "home", ("austria",), "after_dual_monarchy", tags=("stability", "nationality")),
    "IE-009": C("Russo-Turkish Wars", "home", ("russia",), tags=("minor_power", "war", "stability"),
                bends=("H-4", "H-8")),
    "IE-010": C("God Save the Tsar", "home", ("russia",),
                tags=("stability", "cp_action", "recruit", "fort", "ec", "tsrr")),
    "IE-011": C("Modernization", "home", ("ottoman",), tags=("stability", "industry", "draw", "cp_action")),
    "IE-012": C("Jihad", "home", ("ottoman",), "target_controls_ot_home_space_or_is_ru", tags=("war", "stability"),
                bends=("H-8",)),

    # ── action deck ─────────────────────────────────────────────────────────
    "IE-013": C("Colonial Conflict", "mandatory", tags=("pacification", "colonial")),
    "IE-014": C("Colonial Conflict", "mandatory", tags=("pacification", "colonial")),
    "IE-015": C("Shifting Alliances", "mandatory", tags=("alliance_track", "wtt", "crisis"), bends=("M-9",)),
    "IE-016": C("Liberal Reforms", "mandatory", tags=("recruit",), bends=("E-1",)),
    "IE-017": C("Assassination!", "mandatory", tags=("wtt", "stability", "discard", "crisis")),
    "IE-018": C("Socialist Musings", "event", tags=("stability", "discard")),
    "IE-019": C("Skilled Diplomats", "event", tags=("mpit", "cp_action")),
    "IE-020": C("Diplomatic Incident", "event", tags=("minor_power",), bends=("G-10",)),
    "IE-021": C("National Railroad", "event", "not_ot", timing="industrialization", tags=("industry",),
                bends=("C-5",)),
    "IE-022": C("New Administration", "event", tags=("ng",), bends=("M-11",)),
    "IE-023": C("New Rifles", "response", req="start_of_maneuver_own_war_not_gw", timing=R,
                tags=("land_battle", "war")),
    "IE-024": C("New Artillery", "response", req="start_of_maneuver_own_war_not_gw", timing=R,
                tags=("land_battle", "war")),
    "IE-025": C("Divide and Conquer", "event", tags=("pacification", "rebels", "ef", "colonial"), bends=("D-9",)),
    "IE-026": C("Chinese Intervention", "event", tags=("rebels", "china", "control", "stability", "card_marker")),
    "IE-027": C("Foreign Investment", "event", timing="industrialization", tags=("industry",), bends=("C-3", "C-5")),
    "IE-028": C("The Influence of Sea Power", "mandatory", tags=("power_projection", "card_marker")),
    "IE-029": C("Economic Boom", "event", tags=("stability",)),
    "IE-030": C("Italy", "mandatory", tags=("italy",)),
    "IE-031": C("Graveyard of Empires", "event", req="player_marker_in_afghanistan",
                tags=("pacification", "ef", "card_marker", "influence", "colonial")),
    "IE-032": C("American Civil War", "mandatory", remove=True,
                tags=("usa", "minor_power", "colonial", "card_marker", "lasting", "end_phase")),
    "IE-033": C("Sepoy Mutiny", "mandatory", remove=True, tags=("india", "rebels", "woi")),
    "IE-034": C("Decline of the Qing", "event", FOUR, GE_AFTER_UNIFICATION, tags=("control", "china", "colonial")),
    "IE-035": C("Sick Man of Europe", "event", tags=("stability",)),
    "IE-036": C("Rebellions in China", "event", FOUR, GE_AFTER_UNIFICATION, tags=("control", "china", "colonial")),
    "IE-037": C("The Great Game", "event", ("uk", "ottoman", "france", "russia"),
                tags=("influence", "ef", "pacification", "colonial")),
    "IE-038": C("Second Opium War", "event", remove=True, tags=("control", "china", "colonial")),
    "IE-039": C("Uprising in Ireland", "event", tags=("rebels", "woi", "stability", "card_marker")),
    "IE-040": C("British Trade", "event", tags=("home_card",), bends=("A-14",)),
    "IE-041": C("Prussian Military Tradition", "response", req="start_of_ge_impulse", timing=(R, I),
                tags=("land_battle", "lasting")),
    "IE-042": C("The Ruhr", "event", tags=("industry",), bends=("C-3",)),
    "IE-043": C("At Any Cost", "combat", ("germany",), "ge_attacker_land_battle", "combat",
                tags=("land_battle", "ec", "draw", "discard_pile")),
    "IE-044": C("Paris Commune", "response", req="fr_lost_war_or_fr_stability_decreased", timing=R, remove=True,
                tags=("stability", "draw")),
    "IE-045": C("Folie de Grandeur", "event", tags=("pacification", "stability", "card_marker", "colonial")),
    "IE-046": C("French Intervention", "event", tags=("influence", "ef", "pacification", "colonial"),
                bends=("F-2",)),
    "IE-047": C("The Dual Monarchy", "event", remove=True, tags=("stability", "nationality", "no_pass"),
                bends=("A-4",)),
    "IE-048": C("Multicultural Empire", "event", req="option_1_after_dual_monarchy",
                tags=("nationality", "stability")),
    "IE-049": C("South German Confederation", "event", req="bavaria_independent_austrian_ally", remove=True,
                tags=("minor_power", "control", "home_space", "lasting")),
    "IE-050": C("Reforms of the 1860s", "event", remove=True, tags=("stability", "card_marker")),
    "IE-051": C("Polish Revolt", "event", tags=("rebels", "woi", "stability", "discard")),
    "IE-052": C("Eastern Orthodoxy", "event", tags=("minor_power",), bends=("G-9",)),
    "IE-053": C("Powder Keg", "mandatory", tags=("wtt", "rebels", "woi", "minor_power", "crisis")),
    "IE-054": C("Failed Reforms", "response", req="start_of_ot_impulse_before_young_turks", timing=R,
                tags=("army_steps", "draw")),
    "IE-055": C("Suez Canal", "mandatory", remove=True, tags=("suez", "flashpoint", "lasting")),
    "IE-056": C("Nationalism", "event", tags=("stability", "discard")),
    "IE-057": C("Impregnable", "event", tags=("fort",), bends=("E-9",)),
    "IE-058": C("Siege Guns", "combat", req="land_battle_vs_enemy_fort", timing="combat",
                tags=("land_battle", "fort", "draw")),
    "IE-059": C("Flank Attack", "combat", req="attacker_land_battle", timing="combat", tags=("land_battle", "draw")),
    "IE-060": C("Charge of the Light Brigade", "combat", req="start_of_land_battle", timing="combat",
                tags=("land_battle", "draw")),
    "IE-061": C("Ironclads", "combat", req="naval_battle_before_dreadnought", timing="combat", remove=True,
                tags=("naval_battle", "draw"), bends=("J-3",)),
    "IE-062": C("Miscommunication", "combat", req="start_of_land_battle", timing="combat",
                tags=("land_battle", "draw")),
    "IE-063": C("Rapid Mobilization", "response", req="start_of_maneuver_own_war_not_gw", timing=R,
                tags=("war", "lasting"), bends=("H-15", "H-22")),
    "IE-064": C("Secret Treaty", "response", req="alliance_step_own_war", timing=R, tags=("minor_power", "war"),
                bends=("G-9",)),
    "IE-065": C("Indian Ocean Arms Trade", "response", req="before_pacification_roll", timing=(R, I),
                tags=("pacification", "rebels", "draw")),
    "IE-066": C("Damn the Torpedoes", "response", req="start_of_naval_battle", timing=R,
                tags=("naval_battle", "draw"), bends=("J-3",)),
    "IE-067": C("International Conference", "response", req="wtt_reaches_5_not_impulsive_ruler", timing=(R, I),
                tags=("wtt", "crisis")),
    "IE-068": C("The United States", "event", req="no_civil_war_in_effect_no_csa",
                tags=("draw", "card_marker", "usa", "control", "cp_action")),
    "IE-069": C("Concert of Europe", "mandatory", remove="sometimes", tags=("wtt",)),
    "IE-070": C("Papal Influence", "event", ("france", "austria"), "italy_not_unified", remove="sometimes",
                tags=("minor_power", "italy", "card_marker"), bends=("G-9",)),
    "IE-071": C("Urabi Revolt", "event", req="egypt_minor_controlled", remove=True,
                tags=("control", "wtt", "minor_power", "colonial", "crisis")),
    "IE-072": C("Meiji Restoration", "mandatory", remove=True, tags=("japan", "minor_power", "lasting")),
    "IE-073": C("Economic Panic", "mandatory", tags=("stability", "discard", "card_marker"), bends=("A-10",)),
    "IE-074": C("Berlin Conference", "mandatory", remove=True, tags=("influence", "colonial", "lasting"),
                bends=("F-2", "F-3")),
    "IE-075": C("Second Industrial Revolution", "event", remove=True, tags=("industry", "lasting"),
                bends=("C-3", "C-5")),
    "IE-076": C("Zulus", "event", remove=True, tags=("rebels", "card_marker", "colonial")),
    "IE-077": C("Indian Nationalism", "event", tags=("india",)),
    "IE-078": C("Crack Colonial Troops", "event", tags=("ef", "colonial")),
    "IE-079": C("Loose Grip", "event", ("uk", "france", "germany"), GE_AFTER_UNIFICATION, remove="sometimes",
                tags=("control", "colonial")),
    "IE-080": C("Machine Guns", "mandatory", remove=True, tags=("land_battle", "ec", "lasting")),
    "IE-081": C("Conquest of Central Asia", "event", req="ru_controls_central_asia", remove=True,
                tags=("home_space", "recruit", "lasting"), bends=("E-2", "H-40")),
    "IE-082": C("Wilhelm II", "mandatory", remove=True, tags=("home_card", "lasting", "end_phase")),
    "IE-083": C("Quagmire", "event", tags=("pacification", "card_marker")),
    "IE-084": C("Nationalist Uprising", "event", tags=("rebels", "woi", "stability", "discard")),
    "IE-085": C("Hungarian Obstinacy", "event", remove=True, tags=("nationality", "lasting")),
    "IE-086": C("Boer Wars", "event", remove=True, tags=("pacification", "card_marker", "colonial")),
    "IE-087": C("Mahdist War", "event", req="african_space_with_player_influence_or_control", remove=True,
                tags=("rebels", "pacification", "card_marker", "colonial")),
    "IE-088": C("Our Place in the Sun", "event", FOUR, GE_AFTER_UNIFICATION,
                tags=("cp_action", "fleet", "ef", "pacification")),
    "IE-089": C("Cossacks", "response", req="ru_stability_decreased", timing=R, tags=("stability", "draw")),
    "IE-090": C("The Eiffel Tower", "event", remove=True, tags=("city_of_light",)),
    "IE-091": C("Hydraulic Recoil", "mandatory", remove=True, tags=("land_battle", "naval_battle", "ec", "lasting")),
    "IE-092": C("Naval Arms Race", "mandatory", remove=True,
                tags=("fleet", "alliance_track", "wtt", "lasting", "crisis"), bends=("E-7", "E-8")),
    "IE-093": C("Nicholas II", "mandatory", remove=True, tags=("home_card", "stability", "lasting")),
    "IE-094": C("The Boxer Rebellion", "mandatory", remove=True, tags=("rebels", "china", "card_marker", "lasting")),
    "IE-095": C("Death of Franz Joseph", "mandatory", remove=True, tags=("nationality",)),
    "IE-096": C("Empire of the Sun", "event", req="after_meiji_japan_not_player_controlled",
                tags=("japan", "control", "stability", "fleet", "minor_power")),
    "IE-097": C("Diplomatic Recognition", "event", tags=("woi",), bends=("L-1",)),
    "IE-098": C("Dreyfus Affair", "response", req="start_of_fr_impulse", timing=R, remove=True,
                tags=("land_battle", "draw", "lasting")),
    "IE-099": C("Dreadnought", "event", remove=True, tags=("fleet", "lasting")),
    "IE-100": C("The Balkan Wars", "mandatory", tags=("wtt", "minor_power", "rebels", "control", "crisis")),
    "IE-101": C("The Black Hand", "mandatory", tags=("wtt", "crisis")),
    "IE-102": C("Moroccan Crisis", "event", req="other_player_controls_morocco", remove=True,
                tags=("control", "wtt", "colonial", "crisis")),
    "IE-103": C("Bosnian Crisis", "event", req="ot_not_dominating_balkans", remove=True,
                tags=("control", "home_space", "nationality", "wtt", "crisis")),
    "IE-104": C("The Funeral of Edward VII", "mandatory", remove=True, tags=("wtt",)),
    "IE-105": C("Impulsive Ruler", "mandatory", req="wtt_increases", timing=R, tags=("wtt", "draw", "crisis"),
                bends=("A-7",)),
    "IE-106": C("The Young Turks", "mandatory", remove=True, tags=("ec", "manpower", "lasting")),
    "IE-107": C("World's Fair", "event", tags=("discard", "wtt")),
    "IE-108": C("High Seas Fleet", "event", req="after_dreadnought", tags=("fleet",)),
    "IE-109": C("Revolution of 1905", "response", req="ru_stability_decreases", timing=R, remove=True,
                tags=("stability", "discard", "draw")),
    "IE-110": C("Extreme Militarism", "event", "not_uk", remove=True, tags=("recruit", "vp", "lasting"),
                bends=("E-3",)),
    "IE-111": C("The Alliance System", "mandatory", tags=("alliance_track", "wtt", "crisis"), bends=("M-9",)),
    "IE-112": C("Franz Ferdinand", "event", req="after_death_of_franz_joseph", remove=True, tags=("nationality",)),
}

# ── National Goals (8 per power, 9 for Austria: 2.4) ────────────────────────
_RANKED = {
    "european_keys": ("European Keys", ("ranked", "keys")),
    "flashpoints": ("Flashpoints", ("ranked", "flashpoint", "power_projection")),
    "alliances": (None, ("ranked", "minor_power")),
    "stability": ("Stability", ("ranked", "stability")),
    "africa": ("Scramble for Africa", ("ranked", "keys", "colonial", "minor_power")),
}
_PEACE = ("Peace in Our Time", ("no_gw",))


def _ng(power: str, name: str, tags: Tuple[str, ...], req: Optional[str] = None,
        bends: Tuple[str, ...] = ()) -> Card:
    return Card(name, "ng", (power,), req, "scoring", False, tags, bends)


def _ranked(power: str, what: str, name: Optional[str] = None) -> Card:
    n, tags = _RANKED[what]
    return _ng(power, name or n, tags)


REGISTRY.update({
    # Germany
    "IE-201": _ranked("germany", "european_keys"),
    "IE-202": _ranked("germany", "flashpoints"),
    "IE-203": _ranked("germany", "alliances", "Look to Berlin"),
    "IE-204": _ranked("germany", "stability"),
    "IE-205": _ng("germany", "Our Place in the Sun", ("colonial", "keys", "power_projection")),
    "IE-206": _ng("germany", *_PEACE),
    "IE-207": _ng("germany", "Surrounded", ("alliance_track",)),
    "IE-208": _ng("germany", "Unification", ("unification", "control", "partial_vp")),
    # UK
    "IE-209": _ranked("uk", "africa"),
    "IE-210": _ranked("uk", "flashpoints"),
    "IE-211": _ranked("uk", "alliances", "Look to London"),
    "IE-212": _ranked("uk", "stability"),
    "IE-213": _ng("uk", "Two Power Standard", ("power_projection",)),
    "IE-214": _ng("uk", *_PEACE),
    "IE-215": _ng("uk", "Rule Britannia", ("colonial", "keys")),
    "IE-216": _ng("uk", "Balance of Power", ("keys", "partial_vp")),
    # France
    "IE-217": _ranked("france", "european_keys"),
    "IE-218": _ranked("france", "flashpoints"),
    "IE-219": _ranked("france", "alliances", "Look to Paris"),
    "IE-220": _ranked("france", "stability"),
    "IE-221": _ng("france", "France Resurgent", ("colonial", "keys", "power_projection")),
    "IE-222": _ng("france", *_PEACE),
    "IE-223": _ng("france", "City of Light", ("city_of_light",)),
    "IE-224": _ng("france", "Napoleon's Legacy", ("keys", "minor_power", "partial_vp", "stability", "war"),
                  bends=("H-8", "O-2")),
    # Austria (IE-231 is the 9th card, for the 1870 and 1880 scenarios)
    "IE-225": _ranked("austria", "european_keys"),
    "IE-226": _ranked("austria", "flashpoints"),
    "IE-227": _ranked("austria", "alliances", "Look to Vienna"),
    "IE-228": _ranked("austria", "stability"),
    "IE-229": _ng("austria", "Contain Italy", ("italy", "keys")),
    "IE-230": _ng("austria", "Contain Prussia", ("unification", "keys")),
    "IE-231": _ng("austria", "Precarious Position", ("alliance_track",), req="scenario_1870_or_1880"),
    "IE-232": _ng("austria", *_PEACE),
    "IE-233": _ng("austria", "Bind Them Together", ("nationality", "partial_vp")),
    # Russia
    "IE-234": _ranked("russia", "european_keys"),
    "IE-235": _ranked("russia", "flashpoints"),
    "IE-236": _ranked("russia", "alliances", "Look to St. Petersburg"),
    "IE-237": _ranked("russia", "stability"),
    "IE-238": _ng("russia", "Eastern Ambitions", ("keys", "colonial", "power_projection", "cp_action", "control"),
                  bends=("O-2",)),
    "IE-239": _ng("russia", *_PEACE),
    "IE-240": _ng("russia", "Finish off the Turks", ("control",)),
    "IE-241": _ng("russia", "Russian Hegemony", ("keys", "minor_power", "partial_vp")),
    # Ottoman
    "IE-242": _ranked("ottoman", "africa"),
    "IE-243": _ranked("ottoman", "flashpoints"),
    "IE-244": _ranked("ottoman", "alliances", "Look to Istanbul"),
    "IE-245": _ranked("ottoman", "stability"),
    "IE-246": _ng("ottoman", "Precarious Position", ("alliance_track",)),
    "IE-247": _ng("ottoman", *_PEACE),
    "IE-248": _ng("ottoman", "Europeanization", ("industry",)),
    "IE-249": _ng("ottoman", "Death Grip", ("home_keys", "partial_vp")),
})

# ── Great War cards (one per player each GW turn: 26.0) ─────────────────────
REGISTRY.update({
    "IE-301": C("Minor Power Entry", "gw", timing="gw_impulse", tags=("minor_power", "gw_entry")),
    "IE-302": C("Major Power Entry", "gw", req="not_gw_turn_0", timing="gw_impulse", remove="sometimes",
                tags=("alliance_track", "italy", "usa", "gw_entry")),
    "IE-303": C("Technological Terror", "gw", timing="gw_combat", tags=("land_battle", "trench"), bends=("Q-18",)),
    "IE-304": C("Dawn of Modern Warfare", "gw", timing="gw_combat", tags=("land_battle", "trench"),
                bends=("Q-18",)),
    "IE-305": C("Capable Commander", "gw", timing=("gw_response", "gw_impulse"), tags=("land_battle",),
                bends=("Q-9",)),
    "IE-306": C("They Shall Not Pass", "gw", timing="gw_response", tags=("land_battle",), bends=("I-11",)),
    "IE-307": C("Submarines", "gw", req="target_not_blockaded_this_or_last_turn", timing="gw_impulse",
                tags=("gw_budget", "usa", "alliance_track")),
    "IE-308": C("Political Pressure", "gw", req="target_budget_2_adjacent_to_enemy", timing="gw_impulse",
                tags=("stability", "land_battle")),
    "IE-309": C("Political Pressure", "gw", req="target_budget_2_adjacent_to_enemy", timing="gw_impulse",
                tags=("stability", "land_battle")),
    "IE-310": C("Exhaustion", "gw", req="not_gw_turn_0", timing="gw_impulse", tags=("stability", "vp"),
                bends=("N-2",)),
})


NONE = Card("", "event")           # no entry: nothing special


def get(nid: Optional[str]) -> Optional[Card]:
    return REGISTRY.get(nid or "")


def timings(card: Card) -> Tuple[str, ...]:
    return card.timing if isinstance(card.timing, tuple) else (card.timing,)


def industrializes_alone(nid: Optional[str], power: str) -> bool:
    """The card put into Industrialization raises the industry with no roll: IE-021 National
    Railroad (not the OT's), IE-027 Foreign Investment as the OT's or Russia's."""
    return (nid == "IE-021" and power != "ottoman") or (nid == "IE-027" and power in ("ottoman", "russia"))


def may_play(card: Card, power: str) -> bool:
    """Whether the card's 'who' lets this power play it (its printed requirement aside)."""
    if card.who == "all":
        return True
    if card.who == "not_ot":
        return power != "ottoman"
    if card.who == "not_uk":
        return power != "uk"
    return power in card.who

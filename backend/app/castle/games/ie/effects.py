"""Imperial Elegy: the events whose effect lasts after the card is gone.

Each one is a switch on the game: on for the rest of the game ('game'), for
the rest of the turn it was played ('turn'), or for that turn and the next
('two_turns', Naval Arms Race). Playing the card as an event turns it on
(deck_engine.play_card); a player may also turn one on by hand, and only the
moderator turns one off (a correction).

Where the server resolves the step the effect changes, it applies it:
  - Machine Guns (IE-080) and Hydraulic Recoil (IE-091) in land and naval
    battles (kept in the variables ie_machine_guns / ie_hydraulic_recoil, which
    the battle code has always read);
  - Prussian Military Tradition (IE-041) and Dreyfus Affair (IE-098) as land
    battle modifiers, never during the Great War;
  - Second Industrial Revolution (IE-075): +2 to the other powers'
    Industrialization rolls this turn;
  - The Young Turks (IE-106): +1 Turkish manpower in the End Phase.
The rest are reminders on the page: the server does not resolve those steps.

State: game_variables['ie_effects'] = {key: {'turn': n, 'by': power or None}}.
"""
from typing import Dict, List, Optional

from ...hand_sizes import IE_PLAYERS

EFFECTS: List[dict] = [
    {"key": "machine_guns", "card": "IE-080", "name": "Machine Guns", "span": "game", "applied": True,
     "var": "ie_machine_guns",
     "text": "Land battles: nonrebel units' rolls of 1 or 2 count as 3. ECs and elite colonial EFs are eliminated "
             "if their bonus is used against a nonrebel army."},
    {"key": "hydraulic_recoil", "card": "IE-091", "name": "Hydraulic Recoil", "span": "game", "applied": True,
     "var": "ie_hydraulic_recoil",
     "text": "Apply the * and ** results in land and naval combat."},
    {"key": "berlin_conference", "card": "IE-074", "name": "Berlin Conference", "span": "game", "applied": False,
     "text": "The limit of one influence marker in Africa is lifted."},
    {"key": "conquest_central_asia", "card": "IE-081", "name": "Conquest of Central Asia", "span": "game",
     "applied": False,
     "text": "Central Asia is an RU home space. In peacetime RU may keep one reserve army on the Asia submap "
             "outside its manpower limit."},
    {"key": "nicholas_ii", "card": "IE-093", "name": "Nicholas II", "span": "game", "applied": False,
     "text": "God Save the Tsar grants a stability only on a roll of 3+."},
    {"key": "dreadnought", "card": "IE-099", "name": "Dreadnought", "span": "game", "applied": False,
     "text": "Every player may build dreadnoughts. Ironclads (IE-061) can no longer be used."},
    {"key": "young_turks", "card": "IE-106", "name": "The Young Turks", "span": "game", "applied": True,
     "text": "Turkish manpower +1 (applied in the End Phase). The OT player may field 2 ECs."},
    {"key": "south_german_confederation", "card": "IE-049", "name": "South German Confederation", "span": "game",
     "applied": True,
     "text": "While Austria controls Bavaria it still counts as its ally for the National Goals."},
    {"key": "extreme_militarism", "card": "IE-110", "name": "Extreme Militarism", "span": "game", "applied": False,
     "who": True,
     "text": "The player's reserve armies box holds one more army. −1 VP to that player if the Great War "
             "does not happen."},
    {"key": "prussian_military_tradition", "card": "IE-041", "name": "Prussian Military Tradition", "span": "turn",
     "applied": True,
     "text": "GE +1 in every land battle it attacks in, for the rest of the turn. No effect in the Great War."},
    {"key": "dreyfus_affair", "card": "IE-098", "name": "Dreyfus Affair", "span": "turn", "applied": True,
     "text": "France −1 in land battles for the rest of the turn. No effect in the Great War."},
    {"key": "second_industrial_revolution", "card": "IE-075", "name": "Second Industrial Revolution",
     "span": "turn", "applied": True, "who": True,
     "text": "Every other player +2 to its Industrialization roll this turn."},
    {"key": "hungarian_obstinacy", "card": "IE-085", "name": "Hungarian Obstinacy", "span": "turn",
     "applied": False,
     "text": "Austria-Hungary cannot grant citizenship or rights for the rest of the turn."},
    {"key": "wilhelm_ii", "card": "IE-082", "name": "Wilhelm II", "span": "turn", "applied": False,
     "text": "At the end of this turn remove the German home card Otto von Bismarck from the game."},
    {"key": "naval_arms_race", "card": "IE-092", "name": "Naval Arms Race", "span": "two_turns", "applied": False,
     "who": True,
     "text": "The player and the power it chose: 1 CP discount on naval squadrons and dreadnoughts this turn "
             "and the next."},
]

BY_KEY: Dict[str, dict] = {e["key"]: e for e in EFFECTS}
BY_CARD: Dict[str, dict] = {e["card"]: e for e in EFFECTS}


def _rec(gv: dict, key: str) -> Optional[dict]:
    r = (gv.get("ie_effects") or {}).get(key)
    return r if isinstance(r, dict) else None


def active(gv: dict, key: str, turn: Optional[int] = None) -> bool:
    """Whether the effect is in force (in the given turn, for the limited ones)."""
    e = BY_KEY[key]
    if e.get("var"):
        return bool(gv.get(e["var"]))
    r = _rec(gv, key)
    if not r:
        return False
    if e["span"] == "game" or turn is None:
        return True
    t = int(r.get("turn") or 0)
    return t == turn or (e["span"] == "two_turns" and t + 1 == turn)


def by(gv: dict, key: str) -> Optional[str]:
    r = _rec(gv, key)
    return (r or {}).get("by")


def racing(gv: dict, turn: Optional[int] = None) -> tuple:
    """The powers of the Naval Arms Race (IE-092): who played it and its rival ("with"); with a turn, only
    while its discount lasts. A race noted before the rival was kept: every power may use the counters."""
    if not active(gv, "naval_arms_race", turn):
        return ()
    r = _rec(gv, "naval_arms_race") or {}
    if "with" not in r:
        return (r.get("by"),) if turn is not None else IE_PLAYERS
    return tuple(p for p in (r.get("by"), r.get("with")) if p)


def set_effect(gv: dict, key: str, on: bool, turn: int, power: Optional[str] = None) -> None:
    """Turn one effect on (from this turn, for this power) or off, in gv in place."""
    e = BY_KEY[key]
    effs = dict(gv.get("ie_effects") or {})
    if on:
        effs[key] = {"turn": int(turn), "by": power if power in IE_PLAYERS else None}
    else:
        effs.pop(key, None)
    gv["ie_effects"] = effs
    if e.get("var"):
        gv[e["var"]] = bool(on)


def view(gv: dict, turn: int) -> List[dict]:
    """Every effect for the page: its card, text and whether it is in force now."""
    out = []
    for e in EFFECTS:
        r = _rec(gv, e["key"]) or {}
        out.append({"key": e["key"], "card": e["card"], "name": e["name"], "span": e["span"],
                    "applied": e["applied"], "who": bool(e.get("who")), "text": e["text"],
                    "on": active(gv, e["key"], turn), "turn": r.get("turn"), "by": r.get("by")})
    return out


def battle_modifiers(gv: dict, turn: Optional[int], attacker: str, att_powers, def_powers) -> Dict[str, list]:
    """The land battle modifiers these effects give: {'att': [(label, v)], 'def': [...]}.
    attacker: the attacking player; att_powers / def_powers: the powers with units on each side."""
    out = {"att": [], "def": []}
    if gv.get("great_war"):
        return out
    if active(gv, "prussian_military_tradition", turn) and attacker == "germany":
        out["att"].append(("Prussian Military Tradition", 1))
    if active(gv, "dreyfus_affair", turn):
        if "france" in att_powers:
            out["att"].append(("Dreyfus Affair", -1))
        if "france" in def_powers:
            out["def"].append(("Dreyfus Affair", -1))
    return out


def industrialization_bonus(gv: dict, turn: int, power: str) -> int:
    """Second Industrial Revolution: +2 to every power but the one that played it."""
    if active(gv, "second_industrial_revolution", turn) and by(gv, "second_industrial_revolution") != power:
        return 2
    return 0


def manpower_bonus(gv: dict) -> Dict[str, tuple]:
    """Effects that add to a manpower marker in the End Phase: {power: (v, why)}."""
    out = {}
    if active(gv, "young_turks"):
        out["ottoman"] = (1, "+1 The Young Turks")
    return out

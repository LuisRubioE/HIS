"""TM royal weddings (19), the Death Table and Cartography (16.6), on the
server (Phase 2, PR 3).

Until now the page did them (tm-map.js weddingRoll, deathRoll, marry, the
France isolated and Cartography buttons): it asked the server for the dice,
then decided, and saved the weddings and the VP markers as two separate board
edits. The decisions are the rules', so they are made here, on the game's
variables alone, with the dice from the caller; the route saves and writes one
journal line.

game_variables.tm_weddings holds the dowry invested in each child, who married
whom, who died, the turns the Death Table was rolled and the turns France was
isolated. The page reads it the same way (wedFrom) and draws the royals, the
couples and the Dynastic Alliance markers from it.

  - A wedding (19): 2D6 + the dowry's modifier (the heir John takes +4 for a
    single CP; the others the CP less one); 9 or more marries them: 1 VP to
    Spain and a dynastic alliance with the suitor's house. Otherwise the dowry
    stays, and the next roll is the next turn's (19.1; "rolled" keeps the turn
    of each child's last roll). With the Peace of Alcaçovas, Isabella and Afonso marry at once.
  - The Death Table: one die for each royal at risk this turn, once a turn; a
    postponed wedding loses its dowry when either of its royals dies. On Turn 7
    the royals on the table die without a roll, as the phase ends (19.3): the
    weddings and France's isolation come before (sequence of play, phase 6).
  - France isolated (19.2): the three dynastic alliances at once give Spain
    1 VP, once a turn.
  - Cartography (16.6): a player who explored an Ocean Zone and rolled Gain VP
    takes one of its markers (two in Zones 1-4, A and B, one in 5-8), never
    two in the same zone.
"""
import copy
from typing import Callable, List, Optional, Tuple

ROYAL_TURN = {"isabella": 3, "john": 4, "joanna": 4, "maria": 5, "catherine": 5, "afonso": 3, "manuel": 4,
              "margaret": 4, "philip": 4, "arthur": 5, "henry": 5}
SUITOR_HOUSE = {"afonso": "portugal", "manuel": "portugal", "margaret": "hre", "philip": "hre",
                "arthur": "england", "henry": "england"}
HOUSE_NAME = {"portugal": "Portugal", "hre": "the Holy Roman Empire", "england": "England"}
BRIDES = {"isabella": ["afonso", "manuel"], "john": ["margaret"], "joanna": ["philip"], "maria": ["manuel"],
          "catherine": ["arthur", "henry"]}
# the die results that kill each royal, by turn (19.3); on Turn 7 they all die automatically
DEATH = {"isabella": {3: (1, 1), 4: (1, 1), 5: (1, 5), 6: (1, 5)}, "afonso": {3: (1, 1), 4: (1, 5), 5: (1, 5), 6: (1, 5)},
         "john": {4: (1, 1), 5: (1, 4), 6: (1, 5)}, "philip": {4: (1, 1), 5: (1, 1), 6: (1, 4)},
         "arthur": {5: (1, 4), 6: (1, 5)}}
PLAYERS = ("muslim", "portugal", "spain", "france")
EXPLORER_POWER = {"muslim": "north_africa", "portugal": "portugal", "spain": "spain", "france": "france"}
VP_START_STORE = {"muslim": [{"type": "vp_granada", "vp": 1}, {"type": "vp_anfa_m", "vp": 1}],
                  "portugal": [], "spain": [], "france": []}


def _int(v) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def wed_state(gv: dict) -> dict:
    """tm_weddings as the page reads it (tm-map.js wedFrom)."""
    s = (gv or {}).get("tm_weddings")
    s = s if isinstance(s, dict) else {}
    dowry, married = {}, {}
    for b, n in (s.get("dowry") or {}).items() if isinstance(s.get("dowry"), dict) else ():
        if b in BRIDES:
            dowry[b] = max(0, min(5, _int(n)))
    for b, x in (s.get("married") or {}).items() if isinstance(s.get("married"), dict) else ():
        if b in BRIDES and x in SUITOR_HOUSE:          # only a suitor marries
            married[b] = x
    lst = lambda k: s.get(k) if isinstance(s.get(k), list) else []
    return {"dowry": dowry, "married": married, "dead": [k for k in lst("dead") if k in ROYAL_TURN],
            "deathTurns": [_int(t) for t in lst("deathTurns")], "isolated": [_int(t) for t in lst("isolated")],
            "rolled": {b: _int(t) for b, t in (s.get("rolled") or {}).items() if b in BRIDES}
            if isinstance(s.get("rolled"), dict) else {}}


def alive(w: dict, k: str, t: int) -> bool:
    # married by the Peace of Alcaçovas on Turn 2, Isabella and Afonso are in play before their turn
    early = k in ("isabella", "afonso") and w["married"].get("isabella") == "afonso"
    return (ROYAL_TURN[k] <= t or early) and k not in w["dead"]


def bride_of(w: dict, suitor: str) -> Optional[str]:
    """His living wife: a widower may marry again (19.3, Manuel I and Maria)."""
    return next((b for b in w["married"] if w["married"][b] == suitor and b not in w["dead"]), None)


def suitor_of(w: dict, bride: str, t: int) -> Optional[str]:
    """The suitor a child must marry now: the first of hers still alive;
    Manuel I waits under Isabella while she lives, under Maria once she is dead."""
    lst = ([] if alive(w, "isabella", t) else ["manuel"]) if bride == "maria" else BRIDES[bride]
    first = next((x for x in lst if alive(w, x, t)), None)
    if not first:
        return None
    other = bride_of(w, first)
    return None if other and other != bride else first


def marriage_on(w: dict, bride: str, t: int) -> Optional[str]:
    x = w["married"].get(bride)
    return x if x and alive(w, bride, t) and alive(w, x, t) else None


def allied_houses(w: dict, t: int) -> List[str]:
    out = []
    for b in BRIDES:
        x = marriage_on(w, b, t)
        if x and SUITOR_HOUSE[x] not in out:
            out.append(SUITOR_HOUSE[x])
    return out


def dowry_mod(bride: str, cp: int) -> int:
    return 0 if cp <= 0 else 4 if bride == "john" else cp - 1


def at_risk(w: dict, t: int) -> List[str]:
    return [k for k in DEATH if alive(w, k, t) and (t in DEATH[k] or t >= 7)]


def royal_name(k: str) -> str:
    from ... import deck_engine as de
    return (de._tm_board_def()["pieces"].get("royal_" + k) or {}).get("name") or k


def _spain_vp(gv: dict, vtype: str, label: str) -> None:
    from ... import deck_engine as de
    tv = gv.get("tm_vp") if isinstance(gv.get("tm_vp"), dict) else {"store": copy.deepcopy(VP_START_STORE), "corsairs": 0}
    tv = dict(tv)
    store = dict(tv.get("store") or {}) if isinstance(tv.get("store"), dict) else {}
    store["spain"] = list(store.get("spain") or []) + [
        {"type": vtype, "label": label, "vp": (de._tm_board_def()["pieces"].get(vtype) or {}).get("value") or 1}]
    tv["store"] = store
    gv["tm_vp"] = tv


def _marry(gv: dict, w: dict, b: str, x: str) -> None:
    w["married"][b] = x
    w["dowry"].pop(b, None)
    _spain_vp(gv, "vp_wedding", f"Wedding: {royal_name(b)} and {royal_name(x)}")


def problem(gv: dict, action: str, bride: Optional[str], t: int) -> Optional[str]:
    w = wed_state(gv)
    if action in ("wedding", "alcacovas"):
        b = "isabella" if action == "alcacovas" else bride
        if b not in BRIDES:
            return "Not one of the royal children"
        if action == "alcacovas" and gv.get("peace_alcacovas"):
            t = max(t, ROYAL_TURN[b])          # Turn 2 "if the Peace of Alcaçovas event is played" (Scenario Book, p. 5)
        if ROYAL_TURN[b] > t:
            return f"{royal_name(b)} arrives on Turn {ROYAL_TURN[b]}"
        if not alive(w, b, t):
            return f"{royal_name(b)} is dead"
        if marriage_on(w, b, t):
            return f"{royal_name(b)} is married already"
        x = suitor_of(w, b, t)
        if not x:
            return f"{royal_name(b)} has no suitor available"
        alc = b == "isabella" and x == "afonso" and bool(gv.get("peace_alcacovas"))
        if action == "alcacovas" and not alc:
            return "The Peace of Alcaçovas does not marry them now"
        if action == "wedding" and alc:
            return "With the Peace of Alcaçovas they marry at once (1 VP), without a roll"
        if action == "wedding" and w["dowry"].get(b, 0) < 1:
            return "Promote the marriage first (at least 1 CP of dowry)"
        if action == "wedding" and w["rolled"].get(b) == t:
            return "This wedding was rolled this turn: postponed until the next (19.1)"
        return None
    if action == "death":
        if t in w["deathTurns"]:
            return "The Death Table was rolled this turn"
        if not at_risk(w, t):
            return "Nobody is at risk this turn"
        return None
    if action == "isolated":
        if len(allied_houses(w, t)) < 3:
            return "France is isolated only with all three dynastic alliances"
        if t in w["isolated"]:
            return "Already awarded this turn"
        return None
    return "Unknown action"


def apply(gv: dict, action: str, bride: Optional[str], t: int, roll: Callable[[int], List[int]]) -> Tuple[dict, dict]:
    """The action on a copy of the game's variables: (new gv, what the journal says)."""
    gv = copy.deepcopy(gv or {})
    w = wed_state(gv)
    j: dict = {"action": action, "turn": t}
    if action == "wedding":
        x, cp = suitor_of(w, bride, t), w["dowry"].get(bride, 0)
        mod = dowry_mod(bride, cp)
        d1, d2 = roll(2)
        total = d1 + d2 + mod
        ok = total >= 9
        w["rolled"][bride] = t
        if ok:
            _marry(gv, w, bride, x)
        j.update(bride=bride, suitor=x, dowry=cp, mod=mod, dice=[d1, d2], total=total, married=ok,
                 house=SUITOR_HOUSE[x], bride_name=royal_name(bride), suitor_name=royal_name(x),
                 house_name=HOUSE_NAME[SUITOR_HOUSE[x]])
    elif action == "alcacovas":
        _marry(gv, w, "isabella", "afonso")
        j.update(bride="isabella", suitor="afonso", married=True)
    elif action == "death":
        risk = at_risk(w, t)
        if t >= 7:                                                   # "Dies automatically"
            res = [{"royal": k, "name": royal_name(k), "die": None, "dies": True} for k in risk]
        else:
            dice = roll(len(risk))
            res = [{"royal": k, "name": royal_name(k), "die": dice[i], "dies": DEATH[k][t][0] <= dice[i] <= DEATH[k][t][1]}
                   for i, k in enumerate(risk)]
        couple = {b: suitor_of(w, b, t) for b in list(w["dowry"])}   # before the deaths
        for r in res:
            if r["dies"]:
                w["dead"].append(r["royal"])
        lost = []
        for b, x in couple.items():
            if b in w["dead"] or (x and x in w["dead"]):
                w["dowry"].pop(b, None)
                lost.append(b)
        w["deathTurns"].append(t)
        j.update(rolls=res, dowry_lost=lost)
    elif action == "isolated":
        w["isolated"].append(t)
        _spain_vp(gv, "vp_isolated_france", f"France isolated (Turn {t})")
    gv["tm_weddings"] = w
    return gv, j


# ── Cartography (16.6) ──────────────────────────────────────────────────────

def cart_total(zone: str) -> int:
    return 2 if zone in ("ocean_1", "ocean_2", "ocean_3", "ocean_4", "ocean_A", "ocean_B") else 1


def _markers(gv: dict) -> list:
    from ... import deck_engine as de
    ms = gv.get("tm_markers") if gv.get("tm_board") and isinstance(gv.get("tm_markers"), list) else de._tm_board_def()["initial"]
    return [m for m in ms if isinstance(m, dict)]


def explored_by(gv: dict, zone: str, p: str) -> bool:
    return any(m.get("kind") == "control" and m.get("space") == zone and m.get("power") == EXPLORER_POWER[p]
               for m in _markers(gv))


def cart_holders(gv: dict, zone: str) -> List[str]:
    tv = gv.get("tm_vp") if isinstance(gv.get("tm_vp"), dict) else {"store": VP_START_STORE}
    store = tv.get("store") if isinstance(tv.get("store"), dict) else {}
    return [p for p in PLAYERS if any(isinstance(x, dict) and x.get("type") == f"cart_{zone}" for x in (store.get(p) or []))]


def cartography_problem(gv: dict, zone: str, p: str) -> Optional[str]:
    from ... import deck_engine as de
    z = de._tm_board_def()["seas"].get(zone)
    if not z or z.get("kind") != "ocean":
        return "Not an Ocean Zone"
    if p not in PLAYERS:
        return "Not a player"
    if not explored_by(gv, zone, p):
        return "Only a player who explored the zone takes its Cartography VP"
    if p in cart_holders(gv, zone):
        return "One Cartography marker per player per zone"
    if len(cart_holders(gv, zone)) >= cart_total(zone):
        return "No Cartography marker left in this zone"
    return None


def cartography(gv: dict, zone: str, p: str) -> Tuple[dict, dict]:
    from ... import deck_engine as de
    gv = copy.deepcopy(gv or {})
    name = (de._tm_board_def()["seas"].get(zone) or {}).get("name") or zone
    tv = gv.get("tm_vp") if isinstance(gv.get("tm_vp"), dict) else {"store": copy.deepcopy(VP_START_STORE), "corsairs": 0}
    tv = dict(tv)
    store = dict(tv.get("store") or {}) if isinstance(tv.get("store"), dict) else {}
    store[p] = list(store.get(p) or []) + [{"type": f"cart_{zone}", "label": f"Cartography ({name})", "vp": 1}]
    tv["store"] = store
    gv["tm_vp"] = tv
    return gv, {"player": p, "zone": zone, "zone_name": name, "left": cart_total(zone) - len(cart_holders(gv, zone))}

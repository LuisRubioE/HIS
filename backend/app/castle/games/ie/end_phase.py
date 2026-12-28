"""IE: the End Phase steps the server does on its own (Phase 2, PR 7b-1;
docs/CASTLE_FASE2_DISENO.md section 15). The rulebook 20.1, 20.2, 20.5, 20.7,
20.8 and 20.10; the manpower tables are those printed on the player displays.

  - 20.1 Militarism: each player ticks, in their Actions panel, an army step
    (with the sequence on, asked and made: militarism.py) or one of their forts
    that does not degrade.
  - 20.2 Forts: every fort goes down a level, a level 1 fort comes off; the
    protected ones stay, but a level 3 fort always goes down (12.12); the
    Indian fort never degrades (33.2.3).
  - 20.5 Manpower: every manpower marker is set from the keys (the tables
    below). Imperial Germany (33.1) and A New Way Forward (33.4): +1 from the
    End Phase they are first met, and for the rest of the game (a "one time
    bonus" that stays: the IE test table, 30 November 2026). Standing armies
    over the new limit are listed; their players remove them (their choice).
  - 20.7 Truces: every truce marker on the board is a truce in force (the
    owner's ruling, 30 November 2026): a 1 turn truce comes off, a 2 turn one
    turns to its 1 turn side.
  - 20.8 WoIs: a WoI marker that began the phase on +1 makes its space
    independent: the marker comes off, any player's or other minor's control
    marker there too, and the new minor's control is marked as 4.7.1 says: an
    independent minor power marker in a player's space with one flag (in the
    Egyptian spaces, Egypt's); a minor's own space needs none (its colours); a
    space with several flags takes the new minor's control marker. That marker, the
    displacement (5.7) and the stability loss are end_steps.py's, with the sequence
    on. Every 0 marker turns to +1.
  - 20.10 World Tension goes down one box (never below 0).

20.5 comes before 20.8, so the manpower counts the keys as they were before the
independences, as the rulebook orders it.
"""
import re
from typing import Dict, List, Optional, Set

from ...hand_sizes import IE_PLAYERS, _ie_board, _ie_control_of

# manpower by keys: (from keys, manpower) rows, from the player displays
_STD = ((0, 1), (3, 2), (6, 3), (9, 4), (12, 5))
TABLES = {
    "germany": _STD, "france": _STD, "austria": _STD,
    "russia": ((0, 2), (3, 3), (7, 4), (11, 5), (15, 6)),             # all keys, the TSRR +2
    "uk": ((0, 1), (3, 2), (5, 3)),                                     # territorial keys
    "ottoman": ((0, 1), (3, 2), (7, 3), (10, 4)),                       # all but Arab keys
}
UK_COLONIAL = ((0, 0), (4, 1), (8, 2), (12, 3), (17, 4))
OT_ARAB = ((0, 1), (6, 2))
FRANCE_COLONIAL_BONUS = 6          # 6 or more colonial keys: +1 manpower
TSRR_KEYS = 2
CITIZENSHIP_BONUS = 4              # A New Way Forward: 4 nationalities

# the nationalities of the Austrian display (33.4.1); the Italians are the
# Italian unification spaces (the owner's ruling, 30 November 2026)
NATIONALITIES = ("italian", "polish", "czech", "croat", "hungarian", "romanian", "serbian", "bosnian")


def from_table(rows, keys: int) -> int:
    out = rows[0][1]
    for at, mp in rows:
        if keys >= at:
            out = mp
    return out


def _at(m: Optional[dict]) -> Optional[int]:
    k = re.search(r"\.(\d+)$", (m or {}).get("space") or "")
    return int(k.group(1)) if k else None


def _one(markers: list, t: str) -> Optional[dict]:
    return next((m for m in markers if m.get("type") == t), None)


def tsrr(markers: list) -> bool:
    return any(m.get("type") == "russia_tsrr" and m.get("face") == 1
               and str(m.get("space") or "").startswith("pd.russia.") for m in markers)


# ── the two bonuses ──────────────────────────────────────────────────────────

def germany_unified(markers: list, board: dict) -> bool:
    """33.1.1: GE controls every German unification space; its alliance and
    diplomacy markers count as control."""
    spaces = [s["id"] for s in board["spaces"] if s.get("unif") == "germany"]
    dipl = {m.get("space") for m in markers if m.get("type") == "germany_dipl"}
    return bool(spaces) and all(_ie_control_of(markers, s) == "germany" or s in dipl for s in spaces)


def nationality_spaces(board: dict, nat: str) -> List[str]:
    if nat == "italian":
        return [s["id"] for s in board["spaces"] if s.get("unif") == "italy"]
    return [s["id"] for s in board["spaces"] if nat in (s.get("nat") or [])]


def austrian_citizenships(markers: list, board: dict) -> List[str]:
    """A New Way Forward (33.4): the nationalities with full citizenship (the
    marker on its second side in its box of the Austrian display) of which AU
    controls a space."""
    out = []
    for nat in NATIONALITIES:
        full = any(m.get("type") == "austria_citizenship" and m.get("face") == 1
                   and m.get("space") == f"pd.austria.citizenship.{nat}" for m in markers)
        if full and any(_ie_control_of(markers, s) == "austria" for s in nationality_spaces(board, nat)):
            out.append(nat)
    return out


# ── 20.5 ─────────────────────────────────────────────────────────────────────

def manpower(markers: list, board: dict, counts: Dict[str, Dict[str, int]], bonus: Dict[str, int],
             extra: Optional[Dict[str, tuple]] = None) -> Dict[str, dict]:
    """Every manpower marker's new value: {marker type: {'power', 'value', 'why'}}.
    counts: each power's {'t', 'c'} keys (ie_tracks.key_counts); bonus: the
    powers with a +1 already earned; extra: {power: (v, why)} from lasting events
    (The Young Turks)."""
    out = {}
    for p in IE_PLAYERS:
        k = counts.get(p) or {"t": 0, "c": 0}
        if p == "russia":
            keys = k["t"] + k["c"] + (TSRR_KEYS if tsrr(markers) else 0)
            v, why = from_table(TABLES[p], keys), f"{keys} keys" + (" (TSRR +2)" if tsrr(markers) else "")
        elif p == "uk":
            v, why = from_table(TABLES[p], k["t"]), f"{k['t']} territorial keys"
            c = from_table(UK_COLONIAL, k["c"])
            out["uk_colmanpower"] = {"power": p, "value": c, "why": f"{k['c']} colonial keys"}
        elif p == "ottoman":
            v, why = from_table(TABLES[p], k["t"]), f"{k['t']} keys"
            out["ottoman_arabmanpower"] = {"power": p, "value": from_table(OT_ARAB, k["c"]), "why": f"{k['c']} Arab keys"}
        else:
            keys = k["t"] + (k["c"] if p == "austria" else 0)
            v, why = from_table(TABLES[p], keys), f"{keys} territorial keys"
            if p == "france" and k["c"] >= FRANCE_COLONIAL_BONUS:
                v, why = v + 1, why + f", +1 for {k['c']} colonial keys"
        if bonus.get(p):
            v, why = v + 1, why + (", +1 Imperial Germany" if p == "germany" else ", +1 A New Way Forward")
        if (extra or {}).get(p):
            v, why = v + extra[p][0], why + ", " + extra[p][1]
        out[f"{p}_manpower"] = {"power": p, "value": v, "why": why}
    return out


def standing_armies(markers: list, board: dict, p: str) -> Dict[str, List[str]]:
    """Player p's standing armies on the map, by the manpower that limits them:
    {marker type of the manpower: [army ids]}. Reserve armies and the
    Commonwealth army are not limited by it in peacetime."""
    pieces = board["pieces"]
    out: Dict[str, List[str]] = {}
    for m in markers:
        pc = pieces.get(m.get("type")) or {}
        if pc.get("group") != "army" or pc.get("power") != p or pc.get("reserveArmy") or pc.get("minor"):
            continue
        sp = str(m.get("space") or "")
        if not sp or sp.startswith("pd.") or sp not in board["by_id"]:
            continue
        if p == "uk":
            if m.get("type") == "uk_cw":
                continue
            kind = "uk_colmanpower" if pc.get("indian") else "uk_manpower"
        elif p == "ottoman":
            kind = "ottoman_arabmanpower" if pc.get("arab") else "ottoman_manpower"
        else:
            kind = f"{p}_manpower"
        out.setdefault(kind, []).append(m.get("type"))
    return out


# ── 20.2, 20.7, 20.8, 20.10 ──────────────────────────────────────────────────

def degrade_forts(markers: list, protected: Set[str]) -> List[dict]:
    """In place. protected: the spaces of the forts kept by Militarism."""
    out, keep = [], []
    for m in markers:
        t = m.get("type")
        if t == "uk_india_fort" or t != "fort":
            keep.append(m)
            continue
        level = int(m.get("face") or 0) + 1
        sp = m.get("space")
        if level < 3 and sp in protected:
            out.append({"space": sp, "from": level, "to": level, "maintained": True})
            keep.append(m)
        elif level == 1:
            out.append({"space": sp, "from": 1, "to": 0})
        else:
            m["face"] = level - 2
            out.append({"space": sp, "from": level, "to": level - 1})
            keep.append(m)
    markers[:] = keep
    return out


def progress_truces(markers: list, board: dict) -> List[dict]:
    pieces = board["pieces"]
    out, keep = [], []
    for m in markers:
        pc = pieces.get(m.get("type")) or {}
        if pc.get("group") != "truce":
            keep.append(m)
            continue
        who = pc.get("power")
        if int(m.get("face") or 0) == 1:
            m["face"] = 0
            keep.append(m)
            out.append({"power": who, "space": m.get("space"), "to": "1 turn"})
        else:
            out.append({"power": who, "space": m.get("space"), "to": "returned"})
    markers[:] = keep
    return out


def progress_wois(markers: list) -> Dict[str, list]:
    flipped, independent, keep, gained = [], [], [], []
    for m in markers:
        if m.get("type") != "woi":
            keep.append(m)
            continue
        sp = m.get("space")
        if int(m.get("face") or 0) == 1:
            who = _ie_control_of(markers, sp)
            independent.append({"space": sp, "loser": who if who in IE_PLAYERS else None})
            gained.append(sp)
        else:
            m["face"] = 1
            flipped.append(sp)
            keep.append(m)
    markers[:] = keep
    for x, sp in zip(independent, gained):
        x["marked"] = _mark_independent(markers, sp)
    return {"flipped": flipped, "independent": independent}


def _mark_independent(markers: list, sid: str) -> Optional[str]:
    """4.7.1: the control of a space that gains independence. In place; returns "imp" (an
    independent minor power marker placed), "own" (a minor's space: its colours, no marker)
    or None (several flags: the new minor's control marker is end_steps.py's to place)."""
    d = _ie_board()
    sp = d["spaces"].get(sid) or {}
    group = lambda m: (d["pieces"].get(m.get("type")) or {}).get("group")
    markers[:] = [m for m in markers if not (m.get("space") == sid and (
        group(m) in ("minor_control", "imp") or (group(m) == "influence" and int(m.get("face") or 0) == 1)))]
    for m in markers:                            # no longer the home space a card made it (control.homes)
        if isinstance(m.get("homes"), dict) and sid in m["homes"]:
            m["homes"] = {s: p for s, p in m["homes"].items() if s != sid}
    if sp.get("home") == "minor" or not (sp.get("home") or sp.get("nat")):
        return "own"                            # (no home, no flag: an uncontrolled space again)
    if sp.get("egyptian") or len(sp.get("nat") or []) <= 1:     # a player's home space, flag or not
        markers.append({"kind": "piece", "type": "imp", "space": sid})
        return "imp"
    return None


def lower_tension(markers: list) -> Optional[dict]:
    m = _one(markers, "wtt")
    v = _at(m)
    if m is None or v is None or not re.match(r"^wtt\.\d+$", m.get("space") or ""):
        return None
    new = max(0, v - 1)
    m["space"] = f"wtt.{new}"
    return {"from": v, "to": new}


# ── 20.1 ─────────────────────────────────────────────────────────────────────

def own_forts(markers: list, p: str) -> List[dict]:
    """Player p's forts on the map that Militarism can keep (levels 1 and 2)."""
    return [{"space": m.get("space"), "level": int(m.get("face") or 0) + 1} for m in markers
            if m.get("type") == "fort" and int(m.get("face") or 0) < 2
            and _ie_control_of(markers, m.get("space")) == p]


def militarism_problem(markers: list, p: str, choice: dict) -> Optional[str]:
    kind = (choice or {}).get("kind")
    if kind in (None, "", "army"):
        return None
    if kind != "fort":
        return "Choose an army step or a fort to maintain"
    sp = choice.get("space")
    f = next((m for m in markers if m.get("type") == "fort" and m.get("space") == sp), None)
    if not f:
        return "There is no fort in that space"
    if int(f.get("face") or 0) >= 2:
        return "A level 3 fort cannot be maintained: it always degrades (12.12)"
    if _ie_control_of(markers, sp) != p:
        return "That fort is not yours"
    return None


# ── all of it ────────────────────────────────────────────────────────────────

def run(markers: list, board: dict, counts: Dict[str, Dict[str, int]], militarism: Dict[str, dict],
        bonus: Dict[str, int], turn: int, extra: Optional[Dict[str, tuple]] = None) -> dict:
    """In place on markers (a copy of the game's). militarism: each power's
    choice this turn; bonus: {power: turn earned}, updated in place. Returns the
    report for the journal."""
    rep: dict = {}
    # 20.2, with 20.1's choices
    protected = {c.get("space") for p, c in militarism.items()
                 if (c or {}).get("kind") == "fort" and not militarism_problem(markers, p, c)}
    rep["militarism"] = {p: c for p, c in militarism.items() if c}
    rep["forts"] = degrade_forts(markers, protected)
    # 20.5
    mp, over, cits = set_manpower(markers, board, counts, bonus, turn, extra)
    rep["citizenships"] = cits
    rep["manpower"], rep["over"], rep["bonus"] = mp, over, dict(bonus)
    # 20.7, 20.8, 20.10
    rep["truces"] = progress_truces(markers, board)
    rep["wois"] = progress_wois(markers)
    rep["tension"] = lower_tension(markers)
    return rep


def set_manpower(markers: list, board: dict, counts: Dict[str, Dict[str, int]], bonus: Dict[str, int],
                 turn: int, extra: Optional[Dict[str, tuple]] = None):
    """20.5, in place: the two one time bonuses earned (bonus, in place), every manpower
    marker set, and the standing armies over the new limits. (moves, over, citizenships)."""
    if "germany" not in bonus and germany_unified(markers, board):
        bonus["germany"] = turn
    cits = austrian_citizenships(markers, board)
    if "austria" not in bonus and len(cits) >= CITIZENSHIP_BONUS:
        bonus["austria"] = turn
    new = manpower(markers, board, counts, bonus, extra)
    mp, over = [], []
    for t, v in new.items():
        m = _one(markers, t)
        p = v["power"]
        cells = sorted(int(c.rsplit(".", 1)[1]) for c in board["cell_ids"] if c.startswith(f"pd.{p}.manpower.")
                       and c.rsplit(".", 1)[1].isdigit())
        if not m or not cells:
            continue
        value = max(cells[0], min(cells[-1], v["value"]))
        was = _at(m)
        m["space"] = f"pd.{p}.manpower.{value}"
        mp.append({"type": t, "power": p, "from": was, "to": value, "why": v["why"],
                   "capped": value != v["value"]})
    for p in IE_PLAYERS:
        for t, armies in standing_armies(markers, board, p).items():
            limit = next((x["to"] for x in mp if x["type"] == t), None)
            if limit is not None and len(armies) > limit:
                over.append({"power": p, "type": t, "armies": len(armies), "limit": limit})
    return mp, over, cits

"""TM: resolving a minor power's diplomatic status (21.6, 21.7), on the server
(Phase 2, PR 3).

Until now the page did it (tm-map.js resolveMinor): it asked the server for
the dice, then decided the winner, changed tm_minors, the Papacy's ally or the
Pope, and handed the minor's spaces to its new ally on the map, saving each
change as a board edit. The decision is the rules', so it is made here, on the
game's variables alone, with the dice from the caller; the route saves and
writes one journal line.

  - Who rolls: the Activate players then the Deactivate one, in the minor's
    order (also the tie order). For an event played by one player (not for
    the Papacy), only those at its level of influence or higher roll; alone
    at the top it wins outright.
  - Each roll: d6 + influence + the modifier given (a new Pope's affinity is
    filled in by the page; other effects by hand).
  - A winner among the Activate players makes the minor its ally; otherwise
    the minor has no ally. The minor is resolved for the turn, except the
    Roman Curia (21.7), which sends the markers back to their starting boxes.
  - A new Pope called for the Papacy becomes the one in Rome.
"""
from typing import Callable, Dict, List, Optional

PLAYERS = ("muslim", "portugal", "spain", "france")
MAIN_POWER = {"muslim": "north_africa", "portugal": "portugal", "spain": "spain", "france": "france"}
MINORS = ("papacy", "navarre", "venice", "genoa", "florence", "naples")
LINES = {
    "papacy": {"act": ["spain", "france", "portugal"], "deact": "muslim"},
    "navarre": {"act": ["spain", "france", "portugal"], "deact": "muslim"},
    "venice": {"act": ["france", "spain", "muslim"], "deact": "portugal", "muslim": "north_africa"},
    "genoa": {"act": ["france", "spain", "muslim"], "deact": "portugal", "muslim": "nasrid"},
    "florence": {"act": ["france", "portugal", "spain"], "deact": "muslim"},
    "naples": {"act": ["spain", "portugal", "muslim"], "deact": "france", "muslim": "north_africa"},
}
INFL_START = {"papacy": {"portugal": 1}, "navarre": {"spain": 1}, "venice": {"muslim": 1, "france": 2},
              "genoa": {"portugal": 2}, "florence": {"france": 1, "muslim": 2}, "naples": {"portugal": 1, "spain": 3}}
# What moving a marker into each level costs (21.5; printed on the Diplomatic
# Influence Table): the Papacy and Navarre 1 CP for levels 1-3 and 2 CP for 4-6
# (Navarre also in 21.7), the Italian states 1 CP throughout.
INFL_COST = {"papacy": (1, 1, 1, 2, 2, 2), "navarre": (1, 1, 1, 2, 2, 2), "venice": (1,) * 6, "genoa": (1,) * 6,
             "florence": (1,) * 6, "naples": (1,) * 6}


def infl_cost(m: str, to_level: int) -> int:
    return INFL_COST[m][to_level - 1]


POPES = ("paul_ii", "sixtus_iv", "innocent_viii", "alexander_vi", "julius_ii", "leo_x")
MODES = ("all", "event", "pope", "curia")
SPANISH = {"castile", "aragon", "spain"}


def minor_state(gv: dict, m: str, powers: dict) -> dict:
    """One minor as the page reads it (tm-map.js minorsFrom)."""
    raw = (gv or {}).get("tm_minors")
    src = (raw.get(m) if isinstance(raw, dict) else None) or {}
    src = src if isinstance(src, dict) else {}
    init, infl = {}, {}
    for p in PLAYERS:
        init[p] = INFL_START[m].get(p, 0)
        v = (src.get("infl") or {}).get(p) if isinstance(src.get("infl"), dict) else None
        infl[p] = max(0, min(6, v)) if isinstance(v, int) and not isinstance(v, bool) else init[p]
    banned = [p for p in (src.get("banned") or []) if p in PLAYERS] if isinstance(src.get("banned"), list) else []
    for p in banned:
        infl[p] = 0
    out = {"infl": infl, "resolved": bool(src.get("resolved")), "init": init}
    if banned:
        out["banned"] = banned
    if m != "papacy":
        c = src.get("control")
        out["control"] = c if isinstance(c, str) and c in powers else None
    return out


def papacy_ally(gv: dict) -> Optional[str]:
    a = (gv or {}).get("papacy_ally")
    return a if a in PLAYERS else None


def ally_power(m: str, gv: dict, st: dict) -> Optional[str]:
    """The power allied with the minor now (tm-map.js minorControl)."""
    if m == "papacy":
        p = papacy_ally(gv)
        return MAIN_POWER[p] if p else None
    return st.get("control")


def control_power(m: str, player: str) -> str:
    """The power of a player that becomes the minor's ally (tm-map.js ctrlPowerOf)."""
    return (LINES[m].get("muslim") or "north_africa") if player == "muslim" else MAIN_POWER[player]


def problem(gv: dict, m: str, mode: str, resolver: Optional[str], pope: Optional[str], adj: dict,
            powers: dict) -> Optional[str]:
    if m not in MINORS:
        return "Not a minor power"
    if mode not in MODES:
        return "Unknown way to resolve it"
    if mode in ("pope", "curia") and m != "papacy":
        return "Only the Papacy has a new Pope or the Roman Curia"
    if mode == "event" and resolver not in PLAYERS:
        return "Say which player's event calls for it"
    if mode == "pope" and pope not in POPES:
        return "Pick the new Pope"
    if any(k not in PLAYERS or not isinstance(v, int) or isinstance(v, bool) or abs(v) > 12 for k, v in (adj or {}).items()):
        return "Modifiers are whole numbers for the four players"
    if m == "naples" and (gv or {}).get("naples_dissolved"):
        return "Naples is no longer a minor power (Death of Ferrante of Naples, 21.7)"
    if minor_state(gv, m, powers)["resolved"]:
        return "Already resolved this turn"
    return None


def resolve(st: dict, m: str, mode: str, resolver: Optional[str], adj: dict, roll: Callable[[int], List[int]]) -> dict:
    """Who rolls, the dice, the totals and the winner (tm-map.js resolveMinor)."""
    L = LINES[m]
    order = list(L["act"]) + [L["deact"]]          # also the tie order
    infl, adj = st["infl"], adj or {}
    comps, winner, out = order, None, {"outright": False, "tie": False, "dice": [], "totals": {}}
    if mode == "event" and m != "papacy":
        comps = [p for p in order if infl[p] >= infl[resolver]]
        if len(comps) == 1:
            winner = resolver
            out["outright"] = True
    if winner is None:
        dice = list(roll(len(comps)))
        tot = {p: dice[i] + infl[p] + (adj.get(p) or 0) for i, p in enumerate(comps)}
        best = max(tot[p] for p in comps)
        topped = [p for p in comps if tot[p] == best]
        winner = next(p for p in order if p in topped)
        out.update(dice=dice, totals=tot, tie=len(topped) > 1)
    out.update(comps=comps, winner=winner, activates=winner in L["act"], infl={p: infl[p] for p in comps})
    return out


def transfer_spaces(markers: list, board, d: dict, m: str, from_power: Optional[str], to_power: Optional[str]) -> List[str]:
    """In place: the minor's spaces held by its old ally (or by itself) pass to
    the new one, or back to the minor (tm-map.js transferMinorSpaces)."""
    from ... import deck_engine as de
    norm = lambda p: "spain" if p in SPANISH else p
    frm, to = norm(from_power or m), to_power or m
    if frm == norm(to):
        return []
    moved = []
    for sid, sp in d["spaces"].items():
        first = next((x for x in markers if x.get("kind") == "control" and x.get("space") == sid), None)
        if sp.get("home") != m and (first or {}).get("power") != m:
            continue
        now = board.controller(sid)
        if norm(now) != frm and not (to_power and now == m):   # 21.2 step 3: its own spaces with no marker too
            continue
        de._tm_set_control(markers, d, sid, to)
        moved.append(sp.get("name", sid))
    return moved


def apply(gv: dict, m: str, mode: str, resolver: Optional[str], pope: Optional[str], adj: dict,
          roll: Callable[[int], List[int]], turn: int) -> (dict, dict):
    """The whole resolution on a copy of the game's variables: (new gv, what the journal says)."""
    import copy
    from types import SimpleNamespace
    from ... import deck_engine as de
    d = de._tm_board_def()
    powers = d["powers"]
    gv = copy.deepcopy(gv or {})
    st = minor_state(gv, m, powers)
    res = resolve(st, m, mode, resolver, adj, roll)
    old_pope = gv.get("current_pope") or "paul_ii"
    if mode == "pope" and pope and pope != old_pope:          # the new Pope is now the one in Rome
        gv["current_pope"] = pope
    raw = gv.get("tm_minors") if isinstance(gv.get("tm_minors"), dict) else {}
    raw = dict(raw)
    entry = dict(raw.get(m) or {}) if isinstance(raw.get(m), dict) else {}
    # as the page saves it (minorsFrom): influence, resolved, the starting boxes
    # (the Winter resets from them, 18.10) and who declared war on it (9.4)
    entry["infl"] = dict(st["init"]) if mode == "curia" else dict(st["infl"])   # 21.7: back to the starting boxes
    entry["resolved"] = mode != "curia"
    entry["init"] = dict(st["init"])
    if st.get("banned"):
        entry["banned"] = list(st["banned"])
    prev = ally_power(m, gv, st)
    winner_player = res["winner"]
    from .ov_war import venice_barred
    barred = res["activates"] and venice_barred(gv, m, winner_player)
    if barred:
        res = dict(res, barred=True)                     # 20.9: no Muslim ally; 21.6 step 4's deactivation stands
    if m == "papacy" and res["activates"] and winner_player in ("spain", "france", "portugal"):
        # 21.7: a Christian winner allied with a Muslim power keeps the Papacy inactive
        from .diplomacy import relation
        if any(relation(gv, winner_player, q) == "allied" for q in ("nasrid", "north_africa")):
            res = dict(res, activates=False, muslim_ally=True)
    if m == "papacy":
        v = winner_player if res["activates"] else "none"
        if (papacy_ally(gv) or "none") != v:
            gv["papacy_ally"] = v
        new = MAIN_POWER[v] if v in PLAYERS else None
    else:
        new = None if barred else (control_power(m, winner_player) if res["activates"] else None)
        entry["control"] = new
    raw[m] = entry
    gv["tm_minors"] = raw
    moved = []
    if new != prev:
        ms = [x for x in (gv.get("tm_markers") or []) if isinstance(x, dict)] if isinstance(gv.get("tm_markers"), list) else None
        if ms is not None and gv.get("tm_board"):
            board = de._TmBoard(SimpleNamespace(game_variables=gv), turn)
            moved = transfer_spaces(ms, board, d, m, prev, new)
            gv["tm_markers"] = ms
    journal = dict(res, minor=m, mode=mode, resolver=resolver, pope=pope if mode == "pope" else None,
                   adj={k: v for k, v in (adj or {}).items() if v}, ally=new, previous_ally=prev, moved=moved,
                   new_pope=gv.get("current_pope") if gv.get("current_pope") != old_pope else None)
    return gv, journal

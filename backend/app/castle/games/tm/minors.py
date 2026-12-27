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
    the minor has no ally. Both changes follow the printed procedures (activate,
    21.2; deactivate, 21.4), the same for events, declarations of war and deals. The minor is resolved for the turn, except the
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


def gone(gv: Optional[dict], m: str) -> bool:
    """21.7: with the Death of Ferrante Naples "ceases to exist as a Minor Power": no status
    check, no influence, no declaration of war, whatever its entry in tm_minors says."""
    return m == "naples" and bool((gv or {}).get("naples_dissolved"))


def out_of_table(gv: Optional[dict], m: str) -> tuple:
    """The players with no influence marker on a minor for good: the Muslim on Genoa once the
    Nasrid Kingdom, the power that activates it, has surrendered (22.1); everyone on Naples (21.7)."""
    if gone(gv, m):
        return PLAYERS
    return ("muslim",) if m == "genoa" and (gv or {}).get("nasrids_surrender") else ()


def standing(gv: Optional[dict], ms=MINORS, player: Optional[str] = None) -> List[str]:
    """The minor powers still in play; with a player, those where he still has an influence marker."""
    return [m for m in ms if not gone(gv, m) and player not in out_of_table(gv, m)]


def can_rise(gv: Optional[dict], player: str, ms=MINORS) -> List[str]:
    """The minor powers where this player's influence marker may still go up: he has one there (a
    declaration of war takes it for good, 9.4) and it is not on the column's top box."""
    st = {m: minor_state(gv, m, {}) for m in standing(gv, ms, player)}
    return [m for m, s in st.items() if player not in (s.get("banned") or []) and s["infl"][player] < 6]


def _no_marker(m: str, player: str) -> str:
    from .moves import power_name
    return f"{player.capitalize()} has no influence marker on {power_name(m)} any more"


def marker_problem(gv: dict, m: str, player: str, powers: dict) -> Optional[str]:
    """Why this player's influence marker on this minor cannot be moved now, or None."""
    if gone(gv, m):
        return "Naples is no longer a minor power (Death of Ferrante of Naples, 21.7)"
    st = minor_state(gv, m, powers)
    if player in (st.get("banned") or []):
        return _no_marker(m, player)
    return "Already resolved this turn" if st["resolved"] else None


def minor_state(gv: dict, m: str, powers: dict) -> dict:
    """One minor as the page reads it (tm-map.js minorsFrom)."""
    if gone(gv, m):
        zero = {p: 0 for p in PLAYERS}
        return {"infl": zero, "resolved": True, "init": dict(zero), "banned": list(PLAYERS), "control": None}
    raw = (gv or {}).get("tm_minors")
    src = (raw.get(m) if isinstance(raw, dict) else None) or {}
    src = src if isinstance(src, dict) else {}
    init, infl = {}, {}
    for p in PLAYERS:
        init[p] = INFL_START[m].get(p, 0)
        v = (src.get("infl") or {}).get(p) if isinstance(src.get("infl"), dict) else None
        infl[p] = max(0, min(6, v)) if isinstance(v, int) and not isinstance(v, bool) else init[p]
    banned = [p for p in (src.get("banned") or []) if p in PLAYERS] if isinstance(src.get("banned"), list) else []
    lost = out_of_table(gv, m)
    banned += [p for p in lost if p not in banned]
    for p in banned:
        infl[p] = 0
    for p in lost:
        init[p] = 0
    out = {"infl": infl, "resolved": bool(src.get("resolved")), "init": init}
    if lost:
        out["out"] = list(lost)                       # they do not compete in its status checks either
    if banned:
        out["banned"] = banned
    if src.get("checked"):
        out["checked"] = True
    if m != "papacy":
        c = src.get("control")
        out["control"] = c if isinstance(c, str) and c in powers else None
    return out


def evaluated(st: dict) -> bool:
    """21.6: its status was evaluated this turn, once per turn: its markers in "Resolved this turn", or
    back in their starting boxes since (Lorenzo the Magnificent, events.reset_infl)."""
    return bool(st.get("resolved") or st.get("checked"))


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
    if gone(gv, m):
        return "Naples is no longer a minor power (Death of Ferrante of Naples, 21.7)"
    st = minor_state(gv, m, powers)
    if st["resolved"] or st.get("checked") and mode not in ("pope", "curia"):
        return "Already resolved this turn"
    if mode == "event" and resolver in (st.get("out") or []):
        return _no_marker(m, resolver)
    return None


def resolve(st: dict, m: str, mode: str, resolver: Optional[str], adj: dict, roll: Callable[[int], List[int]]) -> dict:
    """Who rolls, the dice, the totals and the winner (tm-map.js resolveMinor)."""
    L = LINES[m]
    order = [p for p in list(L["act"]) + [L["deact"]] if p not in (st.get("out") or [])]     # also the tie order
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


def transfer_spaces(markers: list, board, d: dict, m: str, from_power: Optional[str], to_power: Optional[str], keep=()) -> List[str]:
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
        if sid in keep or sp.get("home") != m and (first or {}).get("power") != m:
            continue
        now = board.controller(sid)
        if norm(now) != frm and not (to_power and now == m):   # 21.2 step 3: its own spaces with no marker too
            continue
        de._tm_set_control(markers, d, sid, to)
        moved.append(sp.get("name", sid))
    return moved


# ── 21.2 and 21.4: the two procedures, for every check, event, intervention and deal ──

ASKS = "tm_dipl_asks"            # the choices 9.4 and 21.2 still owe the players, asked by events.py


def _spanish(p: Optional[str]) -> Optional[str]:
    return "spain" if p in SPANISH else p


def _set_ally(gv: dict, m: str, power: Optional[str]) -> None:
    from . import engagement as E
    if m == "papacy":
        gv["papacy_ally"] = (E.player_of(power) if power else None) or "none"
        return
    raw = dict(gv.get("tm_minors") or {}) if isinstance(gv.get("tm_minors"), dict) else {}
    raw[m] = dict(raw.get(m) or {}, control=power) if isinstance(raw.get(m), dict) else {"control": power}
    gv["tm_minors"] = raw


def _on_map(gv: dict) -> bool:
    return bool(gv.get("tm_board")) and isinstance(gv.get("tm_markers"), list)


def _others_displaced(gv: dict, turn: int, spaces: list, keep: Callable[[str], bool]) -> List[str]:
    """12.5, in place: every unit and leader in these spaces but those of the powers kept."""
    from . import engagement as E
    from . import events as EV
    from . import moves as mv
    out = []
    for s in spaces:
        here = sorted({E._power(x) for x in E._ms(gv) if x.get("space") == s and x.get("kind") in ("unit", "leader")
                       and E._power(x)})
        go = [q for q in here if q not in E.INDEPENDENT_POWERS and not keep(q)]
        if go:
            out += [f"{mv.place_name(s)}: {x}" for x in EV.displace(gv, turn, s, go)]
    return out


def _go_home(gv: dict, turn: int, m: str) -> List[str]:
    """21.4, in place: the minor's land units to the nearest fortified home space it controls,
    else the nearest unfortified one, else eliminated; its squadrons to its nearest home port,
    else eliminated. Pieces off the map (a war card, a dungeon) or captured stay."""
    from ... import deck_engine as de
    from . import engagement as E
    from . import events as EV
    from . import movecheck as C
    from . import moves as mv
    d = de._tm_board_def()
    b = E.board(gv, turn)
    homes = [s for s, x in d["spaces"].items() if x.get("home") == m and b.controller(s) == m]
    out, gone = [], []
    for x in E._ms(gv):
        at = x.get("space")
        if x.get("kind") != "unit" or E._power(x) != m or x.get("boarded") or x.get("lent_to") or C.kind(at or "") is None:
            continue
        if (d["catalog"].get(x.get("ctype")) or {}).get("unit") == "ns":
            tiers = [[s for s in homes if d["spaces"][s].get("ports")]]
        else:
            tiers = [[s for s in homes if E.fortified(gv, s)], homes]
        to = next((at if at in t else EV._nearest(gv, turn, at, lambda y, t=t: y in t) for t in tiers if t), None)
        if to == at:
            continue
        what = f"{mv.place_name(at)}: {mv.cls_short(EV.sp_cls(x), int(x.get('v') or 1))}"
        if to:
            x["space"] = to
            out.append(f"{what} to {mv.place_name(to)}")
        else:
            gone.append(x)
            out.append(f"{what} eliminated")
    if gone:
        gv["tm_markers"] = [x for x in gv["tm_markers"] if not any(x is y for y in gone)]
    return out


def _seized(gv: dict, m: str, board, keep) -> tuple:
    """keep, and Otranto while the Muslim holds it since Ottomans Seize Otranto: taken by the card, it does
    not follow Naples' status (the owner's ruling of 25 Dec 2026; 21.7 leaves it out of the partition too)."""
    held = m == "naples" and gv.get("otranto_seized") and board.player_of(board.controller("otranto")) == "muslim"
    return tuple(keep) + (("otranto",) if held else ())


def deactivate(gv: dict, m: str, turn: int, keep=()) -> dict:
    """21.4, in place: the minor loses its ally; the ally's control markers off its home
    spaces, the units of other powers there displaced (12.5), and its own units home.
    keep: spaces left as they are, because the card that calls for this has just set them."""
    from types import SimpleNamespace
    from ... import deck_engine as de
    d = de._tm_board_def()
    prev = ally_power(m, gv, minor_state(gv, m, d["powers"]))
    rep = {"minor": (d["powers"].get(m) or {}).get("name", m), "previous_ally": prev, "moved": []}
    _set_ally(gv, m, None)
    if not prev or not _on_map(gv):
        return rep
    gv["tm_markers"] = [dict(x) for x in gv["tm_markers"] if isinstance(x, dict)]
    board = de._TmBoard(SimpleNamespace(game_variables=gv), turn)
    keep = _seized(gv, m, board, keep)
    lost = [s for s, x in d["spaces"].items() if x.get("home") == m and s not in keep
            and _spanish(board.controller(s)) == _spanish(prev)]
    rep["moved"] = transfer_spaces(gv["tm_markers"], board, d, m, prev, None, keep)
    displaced = _others_displaced(gv, turn, lost, lambda q: q == m)
    returned = _go_home(gv, turn, m)
    if displaced:
        rep["displaced"] = displaced
    if returned:
        rep["returned"] = returned
    return rep


def activate(gv: dict, m: str, power: str, turn: int, eligible, keep=()) -> dict:
    """21.2, in place: an inactive minor becomes the ally of this power. eligible: the players
    who could have won it in this status check, whose control markers come off its home spaces
    (steps 3 and 4). A power at war with the minor may declare war on the new ally for free
    (step 2): that choice is left in gv[ASKS] and events.py asks it; when it may not, its
    units leave the minor's spaces at once. The Papacy's wars are its own (21.7) and stay.
    keep: as in deactivate."""
    from types import SimpleNamespace
    from ... import deck_engine as de
    from . import diplomacy as DIP
    from . import engagement as E
    d = de._tm_board_def()
    pl = E.player_of(power)
    at_war = [] if m == "papacy" else [q for q in DIP.MAJORS if E.player_of(q) != pl and DIP.relation(gv, q, m) == "war"]
    _set_ally(gv, m, power)
    rep = {"ally": power, "moved": []}
    if not _on_map(gv):
        return rep
    gv["tm_markers"] = [dict(x) for x in gv["tm_markers"] if isinstance(x, dict)]
    board = de._TmBoard(SimpleNamespace(game_variables=gv), turn)
    keep = _seized(gv, m, board, keep)
    homes = [s for s, x in d["spaces"].items() if x.get("home") == m and s not in keep]
    ctrl = {s: board.controller(s) for s in d["spaces"]}
    own = [s for s, c in ctrl.items() if c == m]
    displaced = []
    # 2: a free declaration of war on the new ally, or its units leave the minor's spaces
    for q in at_war:
        if DIP.relation(gv, q, power) == "war":
            continue                                       # at war with it already: nothing to choose
        if DIP.may_declare(gv, turn, q, power):
            ask(gv, {"kind": "activation", "player": E.player_of(q), "by": q, "target": power, "minor": m, "spaces": own})
        else:
            displaced += leave_spaces(gv, turn, q, own)
    # 3, 4: the markers of the powers that could have activated it, then the activating power's
    ok = set(eligible or ()) | {pl}
    taken = [s for s in homes if ctrl[s] and ctrl[s] != m and _spanish(ctrl[s]) != _spanish(power)
             and E.player_of(ctrl[s]) in ok]
    rep["moved"] = transfer_spaces(gv["tm_markers"], board, d, m, None, power, keep)
    for s in taken:
        de._tm_set_control(gv["tm_markers"], d, s, power)
        rep["moved"].append(d["spaces"][s].get("name", s))
    displaced += _others_displaced(gv, turn, taken, lambda q: q == m or E.player_of(q) == pl)
    # 5: the wars of the minor's column
    for q in DIP.MAJORS if m != "papacy" else ():
        slot = DIP._slot(q, m)
        if any(x.get("type") == "allied" and x.get("space") == slot for x in gv["tm_markers"]):
            DIP._set_relation(gv, q, m, None)
            rep.setdefault("wars_ended", []).append(DIP.NAMES.get(q, q))
    if displaced:
        rep["displaced"] = displaced
    return rep


def leave_spaces(gv: dict, turn: int, q: str, spaces) -> List[str]:
    """21.2 step 2, in place: the units of a power that declares no war leave these spaces (12.5)."""
    return _others_displaced(gv, turn, list(spaces), lambda x: _spanish(x) != _spanish(q))


def ask(gv: dict, item: dict) -> None:
    """In place: a choice of 9.4 or 21.2 for a player, put to him by events.py's panel when
    nothing else waits there (events.dipl_ask, deck_engine.tm_watch_map)."""
    gv[ASKS] = list(gv.get(ASKS) or []) + [item]
    gv["tm_event_queue"] = list(gv.get("tm_event_queue") or []) + [
        {"nid": ASK_NID, "name": ASK_NAME, "player": item["player"], "headline": False}]


ASK_NID = "9.4/war"
ASK_NAME = "Declaration of war"


def apply(gv: dict, m: str, mode: str, resolver: Optional[str], pope: Optional[str], adj: dict,
          roll: Callable[[int], List[int]], turn: int, keep=()) -> (dict, dict):
    """The whole resolution on a copy of the game's variables: (new gv, what the journal says)."""
    import copy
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
        new = MAIN_POWER[winner_player] if res["activates"] else None
    else:
        new = None if barred else (control_power(m, winner_player) if res["activates"] else None)
        entry["control"] = prev
    raw[m] = entry
    gv["tm_minors"] = raw
    regime_end = None
    from . import borgia as BG
    if m == "papacy" and BG.active(gv) and winner_player != "muslim":
        # 21.7: the Muslim loses the Papacy: its VP, units and markers first, then the new ally's
        regime_end = BG.end(gv, turn, "the Roman Curia" if mode == "curia" else "the Papacy's status check")
    off, on = {}, {}
    if new != prev:                                       # 21.6 step 4: nothing when it is the winner's already
        off = deactivate(gv, m, turn, keep)
        if new:
            on = activate(gv, m, new, turn, [p for p in res["comps"] if p in LINES[m]["act"]], keep)
    journal = dict(res, minor=m, mode=mode, resolver=resolver, pope=pope if mode == "pope" else None,
                   adj={k: v for k, v in (adj or {}).items() if v}, ally=new, previous_ally=prev,
                   moved=on.get("moved") or off.get("moved") or [],
                   new_pope=gv.get("current_pope") if gv.get("current_pope") != old_pope else None)
    journal.update({k: v for k, v in (("displaced", (off.get("displaced") or []) + (on.get("displaced") or [])),
                                      ("returned", off.get("returned")), ("wars_ended", on.get("wars_ended")),
                                      ("borgia_end", regime_end)) if v})
    return gv, journal

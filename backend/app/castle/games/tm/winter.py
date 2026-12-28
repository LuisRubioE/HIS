"""TM Winter Phase (18): the rules' decisions, apart from the database
(docs/CASTLE_FASE1_DISENO.md, PR 10), separated step by step.

The turn advance (deck_engine._advance_turn) runs the steps in their order and
writes the journal; the board changes each step makes are decided here, on the
game's variables alone. They change the lists and dicts they are given in
place, as the advance always did, and say what they changed.

Steps here so far:
  - 18.10: the minors resolved this turn go back to their starting influence
    (but never a marker for whoever declared war on them, 9.4);
  - 18.2: a Nasrid home space Spain took and still holds loses its home
    property (the special Spanish control marker turns to its normal side);
  - 18.9: the alliances between major powers end (wars, and alliances with
    minors, stay);
  - 18.2, after the required events: Military Orders against the corsairs
    (orders_against_corsairs);
  - 18.6, after the replacements: the Morisco effects of 20.1 (morisco_effects);
  - the Winter upkeep before the Victory check (upkeep): plague markers, loan,
    piracy and admin markers, and either step above if it did not run. Their
    dice come from the caller (roll), in the same order;
  - the new turn's Card Draw upkeep (8.1, 8.2, 20.2): fortresses back to two,
    the Leader Table, leaders back from the Plague quarantine, the Turn 4
    Berbers (the advance keeps its intermediate saves and journal lines).
"""
from typing import Optional, List, Tuple

MAJORS = {"nasrid", "north_africa", "portugal", "spain", "france"}


def reset_resolved_minors(tm_minors: dict) -> List[str]:
    """18.10, in place. Returns the minors reset."""
    reset = []
    for mk, mv in tm_minors.items():
        if isinstance(mv, dict):
            mv.pop("checked", None)               # evaluated this turn, its markers back since (events.reset_infl)
        if isinstance(mv, dict) and mv.get("resolved") and not mv.get("dissolved"):      # 21.7: Naples is gone for good
            if isinstance(mv.get("init"), dict):
                mv["infl"] = dict(mv["init"])
            for bp in mv.get("banned") or []:     # 9.4: no marker after declaring war on it
                mv.setdefault("infl", {})[bp] = 0
            mv["resolved"] = False
            reset.append(mk)
    return reset


def clear_nasrid_home_seals(markers: list) -> List[str]:
    """18.2, in place: every special (Arabic seal) control marker turns to its
    normal side. Returns the spaces that had one."""
    flipped = [m.get("space") for m in markers
               if isinstance(m, dict) and m.get("kind") == "control" and m.get("special")]
    if flipped:
        for m in markers:
            if isinstance(m, dict) and m.get("kind") == "control":
                m.pop("special", None)
    return flipped


def _major_alliance(m) -> bool:
    if not (isinstance(m, dict) and m.get("kind") == "piece" and m.get("type") == "allied" and m.get("face") != "back"):
        return False
    parts = (m.get("space") or "").split(".")
    return len(parts) == 3 and parts[0] == "dip" and parts[1] in MAJORS and parts[2] in MAJORS


def end_major_alliances(markers: list) -> Tuple[list, int]:
    """18.9: the markers without the Allied markers between two major powers,
    and how many came off."""
    kept = [m for m in markers if not _major_alliance(m)]
    return kept, len(markers) - len(kept)


# 18: "complete the following actions in this order". 18.2 (the Military Orders) and the Morisco
# effects of 18.6 run at their moment of the Winter (deck_engine._tm_winter_step), and these say
# they have, by turn; the turn's close (upkeep) does either when its mark is missing: a Winter
# that began before they existed, or one resolved without the Winter panel.
ORDERS_DONE = "tm_winter_orders_turn"
MORISCOS_DONE = "tm_winter_moriscos_turn"


def _tools(gv: dict, turn: int):
    from types import SimpleNamespace
    from ... import deck_engine as de
    d = de._tm_board_def()
    b = de._TmBoard(SimpleNamespace(game_variables=gv), turn)
    return (de, d, b, lambda s: (d["spaces"].get(s) or {}).get("name", s),
            lambda m: (d["catalog"].get(m.get("ctype")) or {}).get("power"))


def orders_against_corsairs(gv: dict, turn: int, roll, ms: list) -> dict:
    """18.2: a die for each space of the list Spain controls with a Military Order unit; each 5
    or 6 takes one off the corsair piracy track (gv['tm_vp'], in place). {} with no die to roll."""
    de, d, b, sname, _upower = _tools(gv, turn)
    gv[ORDERS_DONE] = turn
    spaces = [s for s in de._TM_ORDER_SPACES if b.in_play(s) and b.player_of(b.controller(s)) == "spain"
              and any(m.get("kind") == "unit" and m.get("space") == s
                      and (d["catalog"].get(m.get("ctype")) or {}).get("unit") == "order" for m in ms)]
    if not spaces:
        return {}
    dice = roll(len(spaces))
    hits = sum(1 for x in dice if x >= 5)
    tv = dict(gv.get("tm_vp") or {})
    before = max(0, min(12, int(tv.get("corsairs") or 0)))
    tv["corsairs"] = max(0, before - hits)
    gv["tm_vp"] = tv
    return {"orders": {"spaces": [sname(s) for s in spaces], "dice": dice, "hits": hits, "before": before, "after": tv["corsairs"]}}


def besiegers_home(gv: dict, turn: int, ms: list, sieges: Optional[dict] = None) -> list:
    """20.1, on ms in place: "In winter, Moriscos units remain in place and never return home,
    except if they are part of a besieging formation. In such a case, they are moved to the
    nearest fortified space they control (or non-fortified if they do not control any)." """
    _de, _d, b, sname, upower = _tools(gv, turn)
    rows = []
    from .events import _nearest
    from .sieges import outside_powers
    from . import engagement as E
    if sieges is None:
        sieges = gv.get("tm_sieges") if isinstance(gv.get("tm_sieges"), dict) else {}
    g2 = dict(gv, tm_markers=ms)
    for sid, sg in sorted(sieges.items()):
        if "morisco" not in outside_powers(sg):
            continue
        movers = [m for m in ms if m.get("kind") == "unit" and m.get("space") == sid and upower(m) == "morisco"]
        if not movers:
            continue
        ours = lambda x: x != sid and b.controller(x) == "nasrid"
        to = _nearest(g2, turn, sid, lambda x: ours(x) and E.fortified(g2, x)) or _nearest(g2, turn, sid, ours)
        if to:
            for m in movers:
                m["space"] = to
        rows.append({"space": sname(sid), "what": "besiegers", "to": sname(to) if to else None,
                     "n": sum(int(m.get("v") or 1) for m in movers)})
    return rows


def morisco_effects(gv: dict, turn: int, roll, ms: list, sieges: Optional[dict] = None) -> dict:
    """The Winter effects of 20.1 (18.6), on ms in place: what the journal says ({}: nothing)."""
    de, d, _b, sname, upower = _tools(gv, turn)
    gv[MORISCOS_DONE] = turn
    morisco = besiegers_home(gv, turn, ms, sieges)      # 18.5: those the home step did not move
    from . import actions as _act

    def _militia(sid: str, n: int) -> int:
        """20.1: n Morisco militia into the space, as many as the force pool still has."""
        put, holder = 0, {"tm_markers": ms}
        for _ in range(n):
            try:
                _act._build(holder, "morisco", "mil", sid)
            except _act.Refused:
                break
            put += 1
        return put
    nasrid_marker = lambda s: next((m for m in ms if m.get("kind") == "control" and m.get("space") == s and m.get("power") == "nasrid"), None)
    for sid, sp in d["spaces"].items():
        if sp.get("home") == "nasrid" and not sp.get("home2") and sp.get("type") != "key" \
                and any(m.get("kind") == "unit" and m.get("space") == sid and upower(m) == "morisco"
                        and de._tm_face(m) != "M" for m in ms):          # a Morisco regular (20.1), not militia
            mk = nasrid_marker(sid)
            if mk is not None:
                ms.remove(mk)
                morisco.append({"space": sname(sid), "what": "regular", "militia": _militia(sid, 2)})
    for up in [m for m in ms if m.get("kind") == "piece" and m.get("type") == "moriscos_up"]:
        x = roll(1)[0]
        sid = up.get("space")
        if x >= 4:
            ms.remove(up)
            mk = nasrid_marker(sid)
            # "the space is once again a Nasrid home space": Zahara, with no marker, would be
            # Castile's (2.4, the bottom colour), so there the Nasrid marker stays
            if mk is not None and not (d["spaces"].get(sid) or {}).get("home2"):
                ms.remove(mk)
            morisco.append({"space": sname(sid), "what": "uprising", "die": x, "militia": _militia(sid, 1)})
        else:
            morisco.append({"space": sname(sid), "what": "uprising", "die": x, "militia": 0})
    # "if the Nasrid kingdom has surrendered but there are Moriscos (regulars or militias) on the
    # map", whether or not they did anything this Winter
    caravan = bool(gv.get("nasrids_surrender")) and any(m.get("kind") == "unit" and upower(m) == "morisco" for m in ms)
    return {**({"morisco": morisco} if morisco else {}), **({"caravan": caravan} if morisco or caravan else {})}


def upkeep(gv: dict, turn: int, roll, sieges: Optional[dict] = None) -> Tuple[dict, list]:
    """The Winter upkeep as the turn closes (18.5 plague markers off (and the
    rolls nobody made), 18.4 / 18.9 / 18.10 loan, piracy and admin markers off;
    18.2 Military Orders and 20.1 Morisco effects if their moment of the Winter
    did not come). sieges: those that stood before the units went home. roll(n) rolls n dice,
    in the order they always were. Changes gv['tm_vp'] in place when the
    corsairs move. Returns (what the journal says, the markers after); the
    journal has something to say when it holds more than the turn."""
    from types import SimpleNamespace
    from ... import deck_engine as de
    from . import engagement as E
    d = de._tm_board_def()
    b = de._TmBoard(SimpleNamespace(game_variables=gv), turn)
    ms = [m for m in gv["tm_markers"] if isinstance(m, dict)]
    sname = lambda s: (d["spaces"].get(s) or {}).get("name", s)
    upower = lambda m: (d["catalog"].get(m.get("ctype")) or {}).get("power")
    info: dict = {"turn": turn}
    # 18.2 Military Orders against the corsairs
    if gv.get(ORDERS_DONE) != turn:
        info.update(orders_against_corsairs(gv, turn, roll, ms))
    # 18.5 plague: the dice are rolled by each player in the Winter rolls panel
    # (before disbanding and moving home); here only the markers come off. A
    # space nobody rolled for (a game mid-winter when this changed) is rolled here.
    st_res = de._tm_res_state(gv, turn)
    rolled = {k.split(":", 1)[1] for k in (st_res.get("done") or {}) if k.startswith("plague:")}
    plague = []
    for sid in sorted({m.get("space") for m in ms if m.get("kind") == "status" and m.get("type") == "plague"}) if not rolled else []:
        per = {}
        for m in ms:
            if m.get("space") == sid and m.get("kind") == "unit":
                pl = E.power_player(gv, upower(m)) or upower(m)     # an allied minor's units are the player's (21.3)
                per[pl] = per.get(pl, 0) + int(m.get("v") or 0)
        rows = []
        for pl, n in sorted(per.items()):
            dice = roll(n)
            rows.append({"who": pl, "units": n, "dice": dice, "lost": dice.count(1)})
        ill = []
        for m in ms:
            if m.get("space") == sid and m.get("kind") == "leader":
                x = roll(1)[0]
                if x == 1:
                    ill.append((d["leaders"].get(m.get("id")) or {}).get("name", m.get("id")))
        plague.append({"space": sname(sid), "rolls": rows, "ill": ill})
    had = any(m.get("kind") == "status" and m.get("type") == "plague" for m in ms)
    if had:
        ms = [m for m in ms if not (m.get("kind") == "status" and m.get("type") == "plague")]
        info["plague_removed"] = True
    if plague:
        info["plague"] = plague
        info["back_turn"] = turn + 2
    if gv.get(MORISCOS_DONE) != turn:
        info.update(morisco_effects(gv, turn, roll, ms, sieges))
    # 18.4 Loaned markers, 18.9 piracy markers, 18.10 Admin markers
    gone = {}
    from . import deals as TD
    back = TD.end_loans(ms)                         # 18.4: the lent squadrons are their owners' again
    if back:
        info["loans_back"] = back
    for kind, pre in (("loans", "loan_"), ("piracy", "pirate_"), ("admin", "admin_")):
        n = sum(1 for m in ms if m.get("kind") == "piece" and str(m.get("type") or "").startswith(pre))
        if n:
            gone[kind] = n
            ms = [m for m in ms if not (m.get("kind") == "piece" and str(m.get("type") or "").startswith(pre))]
    if gone:
        info["removed"] = gone
    from . import borgia as BG                      # 21.7: the Muslim's Papacy, Winter of Turn 4
    papal = BG.winter_reinforcement(gv, turn, ms)
    if papal:
        info["papal"] = papal
    return info, ms


# ── the new turn's Card Draw Phase upkeep (8.1, 8.2, 20.2) ──────────────────

# 20.2: the Tlemcen Berbers that enter on Turn 4.
BERBERS_TURN_4 = [{"kind": "unit", "space": "tlemcen", "ctype": "north_africa.inf.1", "v": 1, "face": "R"},
                  {"kind": "unit", "space": "oran", "ctype": "north_africa.inf.1", "v": 1, "face": "M"},
                  {"kind": "unit", "space": "bejaia", "ctype": "north_africa.inf.1", "v": 1, "face": "M"}]


def top_up_forts(tm_vp: dict, players) -> Tuple[dict, dict]:
    """8.2: every player's fortress markers back to two. (the new tm_vp, what was added)"""
    tv = dict(tm_vp or {})
    forts = dict(tv.get("forts") or {})
    topped = {}
    for p in players:
        cur = forts.get(p) if isinstance(forts.get(p), int) else 2
        if cur < 2:
            topped[p] = 2 - cur
        forts[p] = max(cur, 2)
    tv["forts"] = forts
    return tv, topped


def _names():
    from ... import deck_engine as de
    d = de._tm_board_def()
    return (lambda i: (d["leaders"].get(i) or {}).get("name", i),
            lambda s: (d["spaces"].get(s) or {}).get("name", s) if s else None)


def table_leaders(ms: list, turn: int, nasrids_surrender: bool, board, asks: Optional[list] = None) -> list:
    """8.1, in place: the army leaders the Leader Table brings in, replaces
    or takes off this turn. Returns the changes for the journal; asks gets those whose
    owner may choose another space (deck_engine._tm_ask_leaders), here and below."""
    from ... import deck_engine as de
    lname, sname = _names()
    changes = []
    on_map = lambda i: next((m for m in ms if m.get("kind") == "leader" and m.get("id") == i), None)
    for action, lid, new_id, power in de._TM_LEADER_TABLE.get(turn, []):
        if power == "nasrid" and nasrids_surrender:
            continue
        old = on_map(lid)
        if action in ("remove", "replace") and old is not None:
            ms.remove(old)
        if action == "remove":
            if old is not None:
                changes.append({"leader": lname(lid), "change": "removed"})
            continue
        nid = new_id or lid
        if on_map(nid) is not None:
            continue
        captive = old is not None and str(old.get("space") or "").startswith("dungeon.")
        if action == "replace" and old is not None and not captive:
            where = old.get("space")
        else:
            where = de._tm_leader_home(board, power)
            _ask(asks, nid, power, where, de._tm_leader_homes(board, power))
        # 8.1: with no controlled home space to enter, it waits on the Turn Track and tries again next turn
        ms.append({"kind": "leader", "space": where or TURN_TRACK, "id": nid})
        changes.append({"leader": lname(nid), "change": "replaces " + lname(lid) if action == "replace" else "enters",
                        "space": sname(where)})
    return changes


def _ask(asks: Optional[list], lid: str, power: str, where: Optional[str], homes: list) -> None:
    if asks is not None and where:
        asks.append((lid, power, where, homes))


def quarantine_returns(ms: list, quarantine: list, turn: int, board, asks: Optional[list] = None) -> Tuple[list, list]:
    """18.5 / 8.1, in place: leaders back from the Plague quarantine two turns
    later (unless the Leader Table took them off meanwhile, or they are on the
    map already). Returns (the quarantine still waiting, the changes)."""
    from ... import deck_engine as de
    lname, sname = _names()
    on_map = lambda i: next((m for m in ms if m.get("kind") == "leader" and m.get("id") == i), None)
    gone_by_table = {lid for t, rows in de._TM_LEADER_TABLE.items() if t <= turn
                     for action, lid, _n, _p in rows if action in ("remove", "replace")}
    dead = de.tm_dead_leaders(board.gv)
    keep_q, changes = [], []
    for q in quarantine:
        if int(q.get("back") or 0) > turn:
            keep_q.append(q)
            continue
        lid = dead.get(q.get("id"), q.get("id"))                    # a dead king's successor enters instead
        if lid in gone_by_table or on_map(lid) is not None:
            continue
        homes = entry_homes(board, lid, q.get("power"))
        where = next(iter(homes), None)
        _ask(asks, lid, q.get("power"), where, homes)
        ms.append({"kind": "leader", "space": where or TURN_TRACK, "id": lid})       # 8.1: or it waits on the Turn Track
        changes.append({"leader": lname(lid), "change": "back from the Plague" if lid == q.get("id") else "enters",
                        "space": sname(where)})
    return keep_q, changes


TURN_TRACK = "turn_track"


def naval_leader_homes(board, power: str) -> List[str]:
    """8.1: a naval leader comes back to a home port of its power under friendly
    control: where most of its player's squadrons are, then a key, a fortified, a strategic port."""
    from ... import deck_engine as de
    d = de._tm_board_def()
    me = board.player_of(power)
    ships = {}                                  # the player's squadrons in each port (Aragon's are Spain's)
    for m in board.markers:
        c = d["catalog"].get(m.get("ctype")) or {}
        if m.get("kind") == "unit" and c.get("unit") == "ns" and me and board.unit_player(m) == me:
            ships[m.get("space")] = ships.get(m.get("space"), 0) + 1
    rank = {"key": 0, "fortified": 1, "strategic": 2}
    spots = [(-ships.get(sid, 0), rank.get(sp.get("type"), 3), sid) for sid, sp in board.spaces.items()
             if sp.get("ports") and power in board.homes(sid)
             and (board.controller(sid) == power or (me and board.player_of(board.controller(sid)) == me))]
    return [s for _n, _r, s in sorted(spots)]


def naval_leader_home(board, power: str) -> Optional[str]:
    return next(iter(naval_leader_homes(board, power)), None)


def entry_homes(board, lid: str, power: Optional[str]) -> List[str]:
    """8.1: where this leader comes back: a naval one in a friendly home port, an army one in a controlled home space."""
    from ... import deck_engine as de
    if not power:
        return []
    naval = (de._tm_board_def()["leaders"].get(lid) or {}).get("naval")
    return naval_leader_homes(board, power) if naval else de._tm_leader_homes(board, power)


def turn_track_leaders(ms: list, board, asks: Optional[list] = None) -> list:
    """8.1, in place: the leaders on the Turn Track (fallen in battle or an assault,
    out of a Plague space, Poisoned Wine...) re-enter: an army leader in a controlled
    home space (key, then fortified, then strategic), a naval leader in a friendly
    home port. With none, it stays there and tries again next turn."""
    from ... import deck_engine as de
    from .kemal import surrendered
    d = de._tm_board_def()
    lname, sname = _names()
    changes = []
    for m in ms:
        if m.get("kind") != "leader" or m.get("space") != TURN_TRACK:
            continue
        ld = d["leaders"].get(m.get("id")) or {}
        power = None if surrendered(m, board) else m.get("loaned")          # Kemal Reis lent to the Nasrids (kemal.py)
        power = power or ld.get("power")
        homes = entry_homes(board, m.get("id"), power)
        where = next(iter(homes), None)
        if where:
            m["space"] = where
            _ask(asks, m.get("id"), power, where, homes)
        changes.append({"leader": lname(m.get("id")), "change": "back from the Turn Track", "space": sname(where)})
    return changes

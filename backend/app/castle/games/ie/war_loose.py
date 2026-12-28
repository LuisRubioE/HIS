"""Imperial Elegy, phase IE-5 (the loose ends of the war; docs/CASTLE_IE_REGLAS_DISENO.md, IE-5,
"Avance" of 23 December). What 5a, 5b and 5c left to the table, now hooked in:

  1. The free battle buttons of a space's panel (POST /ie/land-battle, /ie/naval-battle) while
     a server-run war is in its maneuver. A belligerent's land battle is the war's battle action
     (15.2.6, H-25): it goes through war_battle's own validator (its turn, its budget, what it
     may attack) and is then played as that action (the budget spent, the impulse recorded), or
     it is refused with the reason (rule group "war": warn notes, enforce refuses). A
     belligerent's naval battle is part of a naval move (15.2.1, H-20): it is fought where its
     own war naval move stopped (J-10), in a box where opposing units stood as the maneuver
     began (15.1, H-18), or where ships displaced from a port attack (19.11, J-9); elsewhere,
     or against a power that is no enemy in this war, it is a soft "war" problem. The
     moderator is never refused (a free board edit, as before). Outside a maneuver, and in
     games without the sequence, nothing changes.
  2. K-3 (5.6.2): at the start of each power's war impulse, each of its stacks with no LoC
     (loc.broken) loses a step. With "war" in ie_auto the server takes it (the strongest army
     first, battle.auto_plan); without it the journal says which stacks the table reduces.
     The -1 in battle and the support it cannot give: war_left.py (with "war" in ie_auto).
  3. The reserves deployed in a war (war_deploy) carry reserve: true; 5c's demobilization
     sends them home (17.0, H-40). That mark is war_moves' (one line in _apply_move).
  4. The war budget and initiative markers (14.3): with "war" in ie_auto, each player's
     <power>_wb counter sits on a numbered box of its player display equal to its war budget
     (off the map at 0) and its <power>_initiative counter on the Initiative Track at its place
     in the order; both carry ie_war (the war's number) and come off when the maneuver ends.
     Never during the Great War (IE-7's board) and never one the table put on the Great War
     board.
  5. A belligerent's peacetime moves during its war's maneuver (15.2, H-19): the place panel
     shows them refused with the reason (the war's own moves are in the War slot above), and
     the POST's problem is the "war" group's (H-19) instead of the "move" group's.
  6. A negotiated peace's terms (15.5; H-32 "binding"): war_end how="negotiated" carries the
     side that takes treaty options (or none), how many (0 to 2) and the rest in words; the
     other primary belligerent accepts the offer as made (different terms are a counter-offer);
     war_moves._finish writes them into war["result"] (winner, options, terms) and 5c's
     victory gives that many treaty options, the terms in its journal line and its choice.

Readings (READING in the code; questions to the table in docs/CASTLE_IE_PREGUNTAS_MESA.md):
  - K-3 "the start of each owner's impulse" is the start of the power's war impulse in the
    maneuver (a power with no budget left has none); only the power's own stacks (an allied
    minor has no impulse); one step to each stack (an army reduced, or a reduced one
    eliminated, its EC with it, 18.6.2).
  - the war budget marker's track: the first of industry, stability, manpower, colonial and
    territorial keys of the display with a box of that number (the one it is on, if it has).
"""
import copy
from typing import List, Optional

from sqlalchemy.orm.attributes import flag_modified

from . import sequence as SEQ
from . import sequence_db as DB
from .control import PLAYERS

GROUP = "war"
TRACKS = ("industry", "stability", "manpower", "ckeys", "tkeys")      # READING: the war budget marker's track


def _wm():
    from . import war_moves as WM
    return WM


def _who(p: Optional[str]) -> str:
    return _wm()._who(p)


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


# ── 1. the free battle buttons in a war's maneuver ───────────────────────────

def _belligerent_ctx(db, game, player, uid, uname):
    """The action context when the free battle is a belligerent's in a server-run war's
    maneuver, else None (as before: no sequence, no such war, the moderator, a neutral)."""
    if player is None:
        return None
    if not DB.on(game):
        from . import gw_db as GWDB          # the Great War's Maneuver Step runs on the same war actions (IE-7)
        if not GWDB.maneuver_on(game):
            return None
    WM = _wm()
    war = WM.maneuver(game.game_variables or {})
    if war is None:
        return None
    if DB.is_moderator(game, uid):
        return None                                              # never refused: a free board edit
    p = player.faction
    if WM.side_of(war, p) is None and p not in WM.initiative(war):
        return None
    from .actions import Ctx
    return Ctx(db, game, player, uid, uname, False)


def free_land_battle(db, game, player, att: str, dfn: str, uid, uname) -> Optional[dict]:
    """POST /ie/land-battle by a belligerent in its war's maneuver: the war's battle action
    (war_battle, 15.2.6) or a refusal (ValueError) with its reason. None: the battle goes on as
    before (deck_engine.ie_land_battle_start)."""
    c = _belligerent_ctx(db, game, player, uid, uname)
    if c is None:
        return None
    from . import actions as IEA
    try:
        out = IEA.act(c, "war_battle", {"from": att, "to": dfn})
    except IEA.Refused as e:
        raise ValueError(f"{e} (the war's battle action, 15.2.6)")
    view = dict(out.get("battle") or {})
    view["war_action"] = {k: out.get(k) for k in ("text", "budget", "warnings")}
    return view


def naval_problems(c, space: str, against: List[str]) -> List[dict]:
    """A belligerent's naval battle in its war's maneuver (15.2.1, 15.1, 19.11): where it may
    be fought, and against whom."""
    WM = _wm()
    gv = c.gv
    war = WM.maneuver(gv) or {}
    who = c.power
    imp = war.get("impulse") or {}
    out: List[dict] = []
    due = imp.get("power") == who and imp.get("kind") == "war_naval" and \
        any(isinstance(x, list) and len(x) > 1 and x[1] == space for x in imp.get("moved") or [])
    opening = any(b["box"] == space and who in (b["attacker"] + b["defender"]) for b in WM.opening_boxes(gv))
    j9 = any(e.get("box") == space and who in (e.get("actors") or []) for e in war.get("j9") or [])
    from .relations import ENEMY, relations
    rel = relations(gv)
    w = WM.world(c, who)
    nm = w.name(space) if w is not None else space
    if not (due or opening or j9):
        out.append(SEQ.problem("15.2.1", GROUP,
                               f"In the war's maneuver a naval battle is fought where a war naval move stops (15.2.1, "
                               f"J-10), where opposing ships stood as the maneuver began (15.1) or where displaced ships "
                               f"attack (19.11): none of these in {nm}; start a Naval move from the War slot", reading=True))
    for p in against or []:
        if rel.relation(who, p) != ENEMY:
            out.append(SEQ.problem("15.2.1", GROUP, f"{_cap(_who(p))} is not your enemy in this war (15.2.1)"))
    if not [u for u in rel.enemy_units(who, space) if u["group"] == "naval"]:
        out.append(SEQ.problem("15.2.1", GROUP, f"No enemy ships of this war in {nm} (15.2.1)"))
    return out


def free_naval_battle(db, game, player, space: str, against: list, uid, uname) -> None:
    """POST /ie/naval-battle by a belligerent in its war's maneuver: refused (ValueError) with
    the reason, or allowed with its warnings in the journal. Nothing else changes: the naval
    battle is part of the naval move (no war CP of its own)."""
    c = _belligerent_ctx(db, game, player, uid, uname)
    if c is None:
        return
    probs = naval_problems(c, space, [p for p in (against or []) if isinstance(p, str) and p])
    why, warns = SEQ.judge(probs, c.gv, False)
    if why:
        raise ValueError(why)
    DB.warn(db, game, uid, uname, c.power, warns, "Naval battle (19.0)")
    st = DB.get(game)
    war = (st or {}).get("war") or {}
    left = [e for e in war.get("j9") or [] if not (e.get("box") == space and c.power in (e.get("actors") or []))]
    if left != (war.get("j9") or []):
        st = copy.deepcopy(st)
        st["war"]["j9"] = left
        DB.save(db, game, st)


# ── 1b. a battle at peace (12.16) ────────────────────────────────────────────

def peace_battle_problems(c, dfn: str, naval: bool = False) -> List[dict]:
    """A battle outside a war (page finding 6): at peace a power fights only rebels, by land, as
    a CP action of its own impulse (12.16; the CP is the ledger's line "Land battle against
    rebels"). Nothing in a war played by hand (declared in the ledger alone), in the Great War,
    or for a belligerent in its war's maneuver (free_land_battle, naval_problems)."""
    gv = c.gv
    st = c.st()
    if st is None or gv.get("great_war"):
        return []
    from . import war as WAR
    war = st.get("war")
    if war and not WAR.staged(war):
        return []
    if belligerent_in_maneuver(gv, c.power):
        return []
    from .relations import relations
    rel = relations(gv)
    sp = (rel.board.spaces.get(dfn) or rel.board.seas.get(dfn) or {}).get("name") or dfn
    out: List[dict] = []
    if naval:
        out.append(SEQ.problem("12.17", GROUP, f"{_cap(_who(c.power))} fights no naval battle in {sp} outside a "
                                               "war's maneuver: declare a war first (12.17, 19.0)"))
    else:
        us = [u for u in rel.ctl.units(dfn) if u["group"] in ("army", "ec", "ef") and u["power"] != c.power
              and u["power"] not in rel.allied_minors(c.power)]
        if not us or not all(rel.rebel_unit(u, dfn) for u in us):
            out.append(SEQ.problem("12.16", GROUP, f"At peace a power attacks only rebels, and {sp} is not held by rebels "
                                                   "alone (12.16): declare a war first (12.17)"))
    if not out:
        o = SEQ.open_impulse(st)
        if not o or o.get("active") != c.power:
            out.append(SEQ.problem("12.16", GROUP, "An attack on rebels is an action of 1 CP in your own impulse (12.16)"))
    return out


def peace_battle(db, game, player, dfn: str, uid, uname, naval: bool = False) -> None:
    """The free battle routes, outside a war: refused (ValueError) with the reason, or its
    warnings noted. The moderator is never refused."""
    if player is None or not DB.on(game):
        return
    from .actions import Ctx
    mod = DB.is_moderator(game, uid)
    c = Ctx(db, game, player, uid, uname, mod)
    why, warns = SEQ.judge(peace_battle_problems(c, dfn, naval), c.gv, mod)
    if why:
        raise ValueError(why)
    DB.warn(db, game, uid, uname, c.power, warns, "Naval battle (19.0)" if naval else "Land battle (12.16)")


def free_battles(c, place: str) -> dict:
    """For the place panel: why its free battle buttons cannot be used here now, as the routes
    would say (None: they can). In a war's maneuver a belligerent's battles are in the War slot."""
    if c.moderator or c.st() is None:
        return {"land": None, "naval": None}
    if belligerent_in_maneuver(c.gv, c.power):
        return {"land": "In your war's maneuver a land battle is the war's battle action (15.2.6): use the War slot",
                "naval": SEQ.judge(naval_problems(c, place, []), c.gv, False)[0]}
    from .relations import relations
    b = relations(c.gv).board
    near = [place] + sorted(b.land.get(place, ())) if place in b.spaces else [place]
    each = [SEQ.judge(peace_battle_problems(c, s), c.gv, False)[0] for s in near]
    land = None if any(w is None for w in each) else each[0] if "12.16)" in (each[0] or "") and "impulse" in each[0] \
        else "At peace a power attacks only rebels, and there are none alone here or next door (12.16)"
    return {"land": land, "naval": SEQ.judge(peace_battle_problems(c, place, True), c.gv, False)[0]}


# ── 2. K-3: broken LoCs at the start of a war impulse (5.6.2) ────────────────

def _save_markers(db, game, markers: list) -> None:
    gv = dict(game.game_variables or {})
    gv["ie_markers"] = markers
    game.game_variables = gv
    flag_modified(game, "game_variables")
    db.flush()
    for k in ("ie_war_world", "ie_move_world", "ie_build_board"):
        db.info.pop(k, None)


def step_losses(markers: list, power: str, spaces: List[str]) -> tuple:
    """One step off power's stack in each space (18.6 order: the strongest army first; a
    reduced army eliminated takes its EC, 18.6.2). Returns (markers, [what each lost])."""
    from . import battle as B
    from ... import ie_tracks as T
    board = T.board()
    done = []
    for sid in spaces:
        units = [dict(u, main=True) for u in B.keyed(board, markers, sid)
                 if u["power"] == power and u["group"] in ("army", "ec") and not u["rebel"]]
        if not any(u["group"] == "army" for u in units):
            continue
        plan, first = B.auto_plan(units, 1, False, board, markers)
        if not plan:
            continue
        markers, rep = B.apply_losses(board, markers, units, plan, first, 1, False)
        name = lambda k: ((board["pieces"].get(k.split("|")[1]) or {}).get("name") or k.split("|")[1])  # noqa: E731
        sp = (board["by_id"].get(sid) or {}).get("name") or sid
        what = [f"{name(k)} reduced" for k in rep["reduced"]] + [f"{name(k)} eliminated" for k in rep["eliminated"]] + \
            [f"{name(k)} with it" for k in rep["also"]]
        done.append(f"{sp}: {', '.join(what)}")
    return markers, done


def _k3(db, game, uid, uname) -> None:
    st = DB.get(game)
    war = (st or {}).get("war")
    WM = _wm()
    if not isinstance(war, dict) or war.get("stage") != WM.STAGE:
        return
    p = war.get("turn_of")
    no = int(war.get("impulse_no") or 0)
    if not p or str(p).startswith("bonus_") or (war.get("impulse") or {}).get("power") or war.get("k3_no") == no:
        return
    st = copy.deepcopy(st)
    st["war"]["k3_no"] = no
    DB.save(db, game, st)
    gv = game.game_variables or {}
    from . import loc as LOC
    stacks = LOC.broken(gv, p)                 # READING: the power's own stacks (a minor has no impulse)
    if not stacks:
        return
    from .relations import relations
    b = relations(gv).board
    names = [(b.spaces.get(s["space"]) or {}).get("name") or (b.seas.get(s["space"]) or {}).get("name") or s["space"]
             for s in stacks]
    if SEQ.auto(gv, "war"):
        markers, done = step_losses([dict(m) for m in gv.get("ie_markers") or []], p,
                                    [s["space"] for s in stacks if s["space"] in b.spaces or s["space"] in b.seas])
        _save_markers(db, game, markers)
        text = (f"{_cap(_who(p))}'s war impulse begins: its stacks with no LoC lose a step (5.6.2, K-3): "
                + "; ".join(done) + "; they fight at -1 and give no support (the battle reads it, war_left)")
    else:
        text = (f"{_cap(_who(p))}'s war impulse begins: its stacks in {', '.join(names)} trace no LoC (5.6.2, K-3): "
                "each loses a step now (the table takes it), fights at -1 and gives no support")
    DB.log(db, game, uid, uname, "ie_war_loc", {"faction": p, "text": text, "spaces": [s["space"] for s in stacks]})


# ── 4. the war budget and initiative markers (14.3) ──────────────────────────

def _cells() -> set:
    from ... import ie_tracks as T
    return set(T.board().get("cell_ids") or [])


def _budget_cell(cells: set, p: str, n: int, now: Optional[str]) -> Optional[str]:
    if now and now.startswith(f"pd.{p}.") and now.rsplit(".", 1)[0] + f".{n}" in cells:
        return now.rsplit(".", 1)[0] + f".{n}"
    return next((f"pd.{p}.{t}.{n}" for t in TRACKS if f"pd.{p}.{t}.{n}" in cells), None)


def markers_for(markers: list, war: Optional[dict], cells: set) -> list:
    """The board's markers with the war budget and initiative counters where the war in its
    maneuver puts them (pure). A counter the table placed is taken over (it gets ie_war); one
    on the Great War board is left alone; the server's counters come off without a maneuver."""
    WM = _wm()
    ms = [dict(m) for m in markers]
    tag = (war or {}).get("id") or (war or {}).get("n") or 1
    on = isinstance(war, dict) and war.get("stage") == WM.STAGE
    want = {}
    if on:
        full = [p for p in war.get("initiative") or [] if isinstance(p, str)]
        for k, p in enumerate(full):
            if p not in PLAYERS:
                continue
            want[f"{p}_initiative"] = (f"initiative.{k + 1}" if f"initiative.{k + 1}" in cells else None, p)
            want[f"{p}_wb"] = (WM.budget(war, p), p)
    out = []
    seen = set()
    for m in ms:
        t = m.get("type")
        if t in want and str(m.get("space") or "").startswith("gw."):
            seen.add(t)                                # on the Great War board: the table's (IE-7)
            out.append(m)
            continue
        if t in want:
            seen.add(t)
            where, p = want[t]
            if t.endswith("_wb"):
                where = _budget_cell(cells, p, where, m.get("space")) if where > 0 else None
            if where is None:
                if m.get("ie_war") is not None or t.endswith("_wb"):
                    continue                           # off the map: back to the pool
                out.append(m)
                continue
            out.append(dict(m, space=where, ie_war=tag))
            continue
        if m.get("ie_war") is not None and (t or "").endswith(("_wb", "_initiative")) and t not in want:
            continue                                   # the maneuver is over: the server's counters come off
        out.append(m)
    for t, (where, p) in want.items():
        if t in seen:
            continue
        if t.endswith("_wb"):
            where = _budget_cell(cells, p, where, None) if where > 0 else None
        if where:
            out.append({"kind": "piece", "type": t, "space": where, "ie_war": tag})
    return out


def sync_markers(db, game) -> None:
    gv = game.game_variables or {}
    if not SEQ.auto(gv, "war") or gv.get("great_war") or not isinstance(gv.get("ie_markers"), list):
        return
    war = (DB.get(game) or {}).get("war")
    ms = gv["ie_markers"]
    new = markers_for(ms, war, _cells())
    if new != ms:
        _save_markers(db, game, new)


# ── 5. peacetime moves of a belligerent in its war's maneuver (15.2, H-19) ───

def belligerent_in_maneuver(gv: dict, power: str) -> bool:
    WM = _wm()
    war = WM.maneuver(gv)
    return bool(war) and (WM.side_of(war, power) is not None or power in WM.initiative(war))


def peacetime_problem(power: str) -> dict:
    return SEQ.problem("15.2", GROUP, f"During its war's maneuver {_who(power)} moves only by the war's actions (15.2, "
                                      "H-19): March, Rail or Naval move, in the War slot of the place")


def panel_move(c, info: dict) -> dict:
    """The place panel's Move group for a belligerent in its war's maneuver: refused with the
    reason (the war's moves are in the War slot above); the moderator sees it as before."""
    if c.moderator or not info.get("on") or not belligerent_in_maneuver(c.gv, c.power):
        return info
    return {"on": True, "power": info.get("power"), "place": info.get("place"), "name": info.get("name"),
            "left": info.get("left"), "units": [], "modes": [], "pacify": None, "under_way": None,
            "war_only": {"label": "Peacetime moves: redeploy, naval move, pacify (12.1)", "cp": 1,
                         "why": _panel_why(c, peacetime_problem(c.power))}}


def _panel_why(c, p: dict) -> str:
    """What the panel says of a problem it always refuses: the POST's own words (P1), the way
    round included when the group is in "enforce" (sequence.judge)."""
    return SEQ.judge([p], c.gv, False)[0] or p["msg"]


# ── the hook after every war action ──────────────────────────────────────────

def after_action(db, game, uid, uname) -> None:
    """After each war action of the maneuver (war_moves.apply), a land battle's end and the
    maneuver's start: K-3 for the power whose war impulse begins, then the markers."""
    if game is None or not DB.on(game):
        return
    _k3(db, game, uid, uname)
    sync_markers(db, game)


# ── 6. a negotiated peace's terms (15.5, H-32 "binding") ─────────────────────

def negotiate_view(c, war: dict, option) -> Optional[dict]:
    """The war panel's negotiated peace for a primary belligerent: the offer it may make (its
    terms: the side that takes treaty options, how many, the rest in words) and the other
    side's offer it may accept as made, each with the POST's verdict (P1)."""
    WM = _wm()
    from . import war_settle as SETTLE
    pa, pd = WM.primaries(war)
    if c.power not in (pa, pd):
        return None
    off = war.get("offer") or {}
    theirs = off if off.get("how") == "negotiated" and off.get("by") not in (None, c.power) else None
    mine = off if off.get("how") == "negotiated" and off.get("by") == c.power else None
    return {"sides": {"attacker": pa, "defender": pd},
            "offer": option(c, "war_end", {"how": "negotiated", "winner": None, "options": 0, "terms": ""},
                            "Offer a negotiated peace (15.5)"),
            "treaty": SETTLE.deal_options(c.gv),
            "mine": mine, "theirs": theirs,
            "text": WM._deal_text((theirs or mine or {}).get("deal") or {}, c.gv),
            "accept": option(c, "war_end", {"how": "negotiated"}, "Accept the negotiated peace as offered (15.5)")
            if theirs else None}

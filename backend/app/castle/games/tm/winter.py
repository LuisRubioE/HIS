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
  - the Winter upkeep before the Victory check (upkeep): Military Orders
    against the corsairs, plague markers, Morisco effects, loan, piracy and
    admin markers. Its dice come from the caller (roll), in the same order.
"""
from typing import List, Tuple

MAJORS = {"nasrid", "north_africa", "portugal", "spain", "france"}


def reset_resolved_minors(tm_minors: dict) -> List[str]:
    """18.10, in place. Returns the minors reset."""
    reset = []
    for mk, mv in tm_minors.items():
        if isinstance(mv, dict) and mv.get("resolved"):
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


def upkeep(gv: dict, turn: int, roll) -> Tuple[dict, list]:
    """The Winter upkeep (18.2 Military Orders against the corsairs, 18.5
    plague markers off (and the rolls nobody made), 20.1 Morisco effects, 18.4
    / 18.9 / 18.10 loan, piracy and admin markers off). roll(n) rolls n dice,
    in the order they always were. Changes gv['tm_vp'] in place when the
    corsairs move. Returns (what the journal says, the markers after); the
    journal has something to say when it holds more than the turn."""
    from types import SimpleNamespace
    from ... import deck_engine as de
    d = de._tm_board_def()
    b = de._TmBoard(SimpleNamespace(game_variables=gv), turn)
    ms = [m for m in gv["tm_markers"] if isinstance(m, dict)]
    sname = lambda s: (d["spaces"].get(s) or {}).get("name", s)
    upower = lambda m: (d["catalog"].get(m.get("ctype")) or {}).get("power")
    info: dict = {"turn": turn}
    # 18.2 Military Orders against the corsairs
    spaces = [s for s in de._TM_ORDER_SPACES if b.in_play(s) and b.player_of(b.controller(s)) == "spain"
              and any(m.get("kind") == "unit" and m.get("space") == s
                      and (d["catalog"].get(m.get("ctype")) or {}).get("unit") == "order" for m in ms)]
    if spaces:
        dice = roll(len(spaces))
        hits = sum(1 for x in dice if x >= 5)
        tv = dict(gv.get("tm_vp") or {})
        before = max(0, min(12, int(tv.get("corsairs") or 0)))
        tv["corsairs"] = max(0, before - hits)
        gv["tm_vp"] = tv
        info["orders"] = {"spaces": [sname(s) for s in spaces], "dice": dice, "hits": hits, "before": before, "after": tv["corsairs"]}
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
                pl = b.player_of(upower(m)) or upower(m)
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
    # 20.1 Morisco effects in winter
    morisco = []
    nasrid_marker = lambda s: next((m for m in ms if m.get("kind") == "control" and m.get("space") == s and m.get("power") == "nasrid"), None)
    for sid, sp in d["spaces"].items():
        if sp.get("home") == "nasrid" and not sp.get("home2") and sp.get("type") != "key" \
                and any(m.get("kind") == "unit" and m.get("space") == sid and upower(m) == "morisco" for m in ms):
            mk = nasrid_marker(sid)
            if mk is not None:
                ms.remove(mk)
                morisco.append({"space": sname(sid), "what": "regular", "militia": 2})
    for up in [m for m in ms if m.get("kind") == "piece" and m.get("type") == "moriscos_up"]:
        x = roll(1)[0]
        sid = up.get("space")
        if x >= 4:
            ms.remove(up)
            mk = nasrid_marker(sid)
            if mk is not None:
                ms.remove(mk)
            morisco.append({"space": sname(sid), "what": "uprising", "die": x, "militia": 1})
        else:
            morisco.append({"space": sname(sid), "what": "uprising", "die": x, "militia": 0})
    if morisco:
        info["morisco"] = morisco
        info["caravan"] = bool(gv.get("nasrids_surrender")) and any(m.get("kind") == "unit" and upower(m) == "morisco" for m in ms)
    # 18.4 Loaned markers, 18.9 piracy markers, 18.10 Admin markers
    gone = {}
    for kind, pre in (("loans", "loan_"), ("piracy", "pirate_"), ("admin", "admin_")):
        n = sum(1 for m in ms if m.get("kind") == "piece" and str(m.get("type") or "").startswith(pre))
        if n:
            gone[kind] = n
            ms = [m for m in ms if not (m.get("kind") == "piece" and str(m.get("type") or "").startswith(pre))]
    if gone:
        info["removed"] = gone
    return info, ms

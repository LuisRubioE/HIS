"""Imperial Elegy 20.1: the army step of Militarism, asked and made by the server (28 December
2026; games with "end" and "hand" in ie_auto). "Treat the 'gain 1 army step' like a 1 CP recruitment action
[12.2], applying all relevant rules": every step build.py's recruitment accepts for 1 CP is an
option, and the player's pick goes on the map with no CP.

Militarism is the End Phase's first step, before the manpower of 20.5 and the industry of 20.6: the step is asked with
the phase's other choices, but within the manpower and the industry its power had before them (and never over the new
ones, so nothing gained goes at once).
"""
import copy
from typing import Dict, List, Optional

from . import build as B
from . import end_db as END

NONE = {"id": "none", "label": "No army step"}


def _board(gv: dict, p: str, turn: int, limits: Optional[dict] = None):
    bd = B.Board([m for m in gv.get("ie_markers") or [] if isinstance(m, dict)], p, gv, turn)
    bd.cap = dict(limits or {})
    return bd


def limits(markers: list, p: str) -> Dict[str, int]:
    """The power's manpower and industry as the End Phase begins."""
    from . import end_phase as EP
    names = [f"{p}_industry", f"{p}_manpower"] + (["uk_colmanpower"] if p == "uk" else []) + \
        (["ottoman_arabmanpower"] if p == "ottoman" else [])
    at = {t: EP._at(EP._one(markers, t)) for t in names}
    return {t: v for t, v in at.items() if v is not None}


def _candidates(bd) -> List[dict]:
    """The recruitments of 1 CP to try, the steps back on reduced armies first."""
    out = [{"what": "step", "space": m["space"], "counter": m["type"]} for m in bd.markers
           if bd.group(m) == "army" and bd.power_of(m) == bd.p and int(m.get("face") or 0) == 1 and m.get("space") in bd.by_id]
    slot = f"pd.{bd.p}.reserve"
    out += [{"what": "reserve_step", "counter": m["type"]} for m in bd.at(slot)
            if bd.group(m) == "army" and int(m.get("face") or 0) == 1]
    if slot in bd.slots:
        out += [dict(k, what="reserve", steps=1) for k in B.reserve_kinds(bd)]
    keys = [s for s, sp in bd.by_id.items() if sp.get("type") in B.KEYS and bd.ctl(s) == bd.p]
    out += [{"what": "army", "space": s, "steps": 1} for s in keys]
    return out


def options(gv: dict, p: str, turn: int, limits: Optional[dict] = None) -> List[dict]:
    bd = _board(gv, p, turn, limits)
    out, seen = [], set()
    for args in _candidates(bd):
        item, probs = B.resolve(bd, "recruit", args)
        # the Ottomans' reserve limit is a reading, and here it holds: this step is not of the player's own CP
        if item is None or item.get("cost") != 1 or any(not x.get("reading") or x["rule"] == "7.3" for x in probs):
            continue
        cid = ":".join(str(x) for x in (args["what"], item["space"], item["counter"]))
        if cid not in seen:
            seen.add(cid)
            out.append({"id": cid, "label": f"{item['verb'][0]} {item['text']}"})
    return out


def ask(db, game, powers: List[str], uid, uname, turn: int, limits: Optional[dict] = None) -> List[dict]:
    """The choices to open, one for each power that chose the army step."""
    from . import sequence_db as DB
    out = []
    for p in powers:
        lim = (limits or {}).get(p) or {}
        opts = options(game.game_variables or {}, p, turn, lim)
        if not opts:
            DB.log(db, game, uid, uname, "ie_end_militarism", {"faction": p, "text": "Militarism (20.1): no army step it may take "
                                                                                      "(12.2, 7.2, 7.3)"})
            continue
        out.append({"what": "choice", "id": f"t{turn}.army_step.{p}", "who": p, "kind": "army_step", "rule": "20.1",
                    "msg": "Your Militarism (20.1): the army step you gain, like a recruitment of 1 CP (12.2)",
                    "options": opts + [NONE], "pick": 1, "default": [opts[0]["id"]], "data": {"power": p, "limits": lim}})
    return out


def answer(db, game, c: dict, pick: str) -> str:
    """On the map; the journal's text."""
    from . import sequence as SEQ
    p = c["data"]["power"]
    if pick == NONE["id"]:
        return "Militarism (20.1): no army step taken"
    gv = game.game_variables or {}
    what, sid, counter = pick.split(":", 2)
    args = {"what": what, "space": sid, "counter": counter, "steps": 1}
    bd = _board(gv, p, game.current_turn or 1, c["data"].get("limits"))
    item, _probs = B.resolve(bd, "recruit", args)
    if item is None:
        return "Militarism (20.1): that army step cannot be made any more"
    ms = [copy.deepcopy(m) for m in gv["ie_markers"] if isinstance(m, dict)]
    B._apply_to(ms, bd, item, marks=SEQ.auto(gv, "move"))
    END._save_markers(db, game, ms)
    db.info.pop("ie_build_board", None)
    return f"Militarism (20.1): {item['verb'][1]} {item['text']}"

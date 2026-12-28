"""TM: leaving a space with a Plague marker (13.1 of the printed rulebook), on the
server (Phase 2, the TM rule gaps after PR 9; docs/CASTLE_FASE2_DISENO.md section 16).

"Each land or naval unit that attempts to move out of a space with a Plague marker
(in either the Spring or Action Phases) must roll one die: if they roll a 1, 2 or 3
they are eliminated. If several units move out of a Plague space together roll
dice for all units simultaneously; the moving player may then decide which ones to
lose for each roll of a 1, 2, or 3. Roll a separate die for each leader moving from
a Plague space; if they roll a 1 or 2 place them on the Turn Track to reenter play
next turn."

The move route rolls first. With no choice to make (one kind of unit moving, or
all of them lost) it applies the losses and goes on with the survivors; otherwise
the move waits (game_variables.tm_plague) for the player to say which units die.
"""
from typing import List, Optional, Tuple

from . import engagement as E

TURN_TRACK = "turn_track"


def here(gv, sid: str) -> bool:
    return any(m.get("kind") == "status" and m.get("type") == "plague" and m.get("space") == sid for m in E._ms(gv))


def units_of(picks: list) -> int:
    return sum(int(p.get("n") or 0) for p in picks if p.get("cls"))


def leaders_of(picks: list) -> List[str]:
    return [p["item"]["id"] for p in picks if p.get("item") and p["item"].get("kind") == "leader"]


def roll(picks: list, die) -> dict:
    """The dice: one per unit moving, one per leader."""
    ud = [die(f"TM 13.1 Plague: a unit leaving") for _ in range(units_of(picks))]
    ld = {lid: die(f"TM 13.1 Plague: leader {lid} leaving") for lid in leaders_of(picks)}
    return {"unit_dice": ud, "hits": sum(1 for d in ud if d <= 3), "leader_dice": ld,
            "leaders_out": [lid for lid, d in ld.items() if d <= 2]}


def auto_losses(picks: list, hits: int) -> Optional[list]:
    """The units lost when there is nothing to choose: one kind moving, or all of them."""
    cls = [p for p in picks if p.get("cls") and p.get("n")]
    if not hits:
        return []
    if hits >= units_of(picks):
        return [dict(p) for p in cls]
    if len({p["cls"] for p in cls}) == 1:
        return [{"cls": cls[0]["cls"], "n": hits}]
    return None


def check_losses(picks: list, losses: list, hits: int) -> None:
    have, lost = E.by_class(picks), E.by_class(losses)
    if any(not p.get("cls") or int(p.get("n") or 0) < 0 for p in losses) or any(n > have.get(c, 0) for c, n in lost.items()):
        raise E.Refused("Choose the losses among the units moving")
    if sum(lost.values()) != min(hits, units_of(picks)):
        raise E.Refused(f"Choose {min(hits, units_of(picks))} unit(s) lost to the Plague")


def refit(gv: dict, pend: dict) -> Optional[dict]:
    """The question of the losses with the pieces still there (a correction on the map, a save from
    before the table waited for it): None when no unit of those that were leaving is left."""
    at = {}
    for m in E._ms(gv):
        if m.get("space") == pend.get("from") and m.get("kind") == "unit":
            c = E.sp._cls(m)
            at[c] = at.get(c, 0) + int(m.get("v") or 0)
    items = {m.get("id") for m in E._ms(gv) if m.get("space") == pend.get("from") and m.get("kind") != "unit"}
    picks = []
    for p in pend.get("picks") or []:
        if p.get("cls"):
            n = min(int(p.get("n") or 0), at.get(p["cls"], 0))
            at[p["cls"]] = at.get(p["cls"], 0) - n
            if n > 0:
                picks.append(dict(p, n=n))
        elif (p.get("item") or {}).get("id") in items:
            picks.append(p)
    return dict(pend, picks=picks) if units_of(picks) else None


def eliminate(gv: dict, sid: str, losses: list) -> Tuple[dict, list]:
    """The units the Plague takes. 17.3: "When a naval unit is lost place it on the next turn of the Turn Track":
    the squadrons are not built again until the next Card Draw Phase; the land units go back to the pool.
    Also the units lost beyond those for want of counters (5.3)."""
    losses = [p for p in losses if p.get("n")]
    ships = [p for p in losses if p["cls"].split("|")[1] == "ns"]
    if ships:
        try:
            gv = E.relocate(gv, sid, TURN_TRACK, ships)
        except E.Refused:
            ships = []                       # no counters for them there (5.3): off the map, with the others
    return E.remove_units(gv, sid, [p for p in losses if p not in ships])


def apply(gv: dict, frm: str, picks: list, losses: list, leaders_out: List[str]) -> Tuple[dict, list, list]:
    """The losses and the leaders off to the Turn Track: (new gv, the picks that still move, the units lost
    beyond those for want of counters (5.3), which come first off those that were not leaving)."""
    gv, extra = eliminate(gv, frm, losses)
    if leaders_out:
        gv = E.relocate(gv, frm, TURN_TRACK, [{"item": {"kind": "leader", "id": lid}} for lid in leaders_out])
    here: dict = {}
    for m in E._ms(gv):
        if m.get("kind") == "unit" and m.get("space") == frm:
            here[E.sp._cls(m)] = here.get(E.sp._cls(m), 0) + int(m.get("v") or 0)
    go = left(picks, losses, leaders_out)
    more = [{"cls": x["cls"], "n": max(0, E.by_class(go).get(x["cls"], 0) - here.get(x["cls"], 0))} for x in extra]
    return gv, left(go, more, []), extra


def left(picks: list, losses: list, leaders_out: List[str]) -> list:
    """The picks that still move."""
    lost = E.by_class(losses)
    out = []
    for p in picks:
        if p.get("cls"):
            gone = min(int(p.get("n") or 0), lost.get(p["cls"], 0))
            lost[p["cls"]] = lost.get(p["cls"], 0) - gone
            n = int(p.get("n") or 0) - gone
            if n > 0:
                out.append(dict(p, n=n))
        elif p.get("item") and p["item"].get("id") in leaders_out:
            continue
        else:
            out.append(p)
    return out

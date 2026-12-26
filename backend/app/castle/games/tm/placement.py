"""Where pieces go when the rules leave it to their owner (the owner's rulings of 25 Dec 2026).

12.5: displaced land units and leaders go to "the nearest fortified space controlled by their
power or ... a controlled home key", naval ones to the nearest port, and "if two spaces are
equidistant, the space is chosen by the owning player". 20.9: the Great Captain comes home to a
controlled Castilian or Aragonese home space. 18.8: a resource's units go to a space of the best
kind available. 8.1: a leader who enters or comes back goes to "any" controlled home space of
the best kind available, a naval leader to "any home port under friendly control".

CASTLE places them at once, as it always did, so that nothing else waits with pieces in the air;
when there was more than one lawful place, the owner is then asked whether to leave them there or
take them to another (events.py's panel, through the queue, as minors.ask). Optional key of the
game's variables: tm_place_asks = [{"player", "power", "from", "to", "units": {cls: n},
"leaders": [ids], "options": [space ids], "why": "displaced" | "gran_capitan" | "resource" | "enters" |
"returned" (9.1, a captive leader given back) | "split" (20.5, Ferdinand's stack at Isabella's death)}]."""
from typing import List, Optional

from ... import deck_engine as de
from . import engagement as E
from . import moves as mv

ASKS = "tm_place_asks"
NID = "12.5/place"
NAME = "Where the pieces go"


def _label(it: dict, what: str) -> str:
    frm = mv.place_name(it["from"]) if it.get("from") else ""
    return {"displaced": f"{what}, displaced from {frm} (12.5)", "gran_capitan": f"{what}, back from the Ottoman-Venetian War (20.9)",
            "resource": f"{what}, from the resource revealed (18.8)",
            "enters": f"{what}, who enters play (8.1)",
            "returned": f"{what}, given back (9.1)",
            "split": f"{what}, Ferdinand's stack after Isabella's death (20.5)"}[it["why"]]


def ask(gv: dict, player: Optional[str], power: str, frm: Optional[str], to: Optional[str], options: List[str],
        units: Optional[dict] = None, leaders=(), why: str = "displaced") -> None:
    """In place: the owner's choice noted, if there is one to make."""
    opts = [to] + sorted((x for x in set(options) if x != to), key=mv.place_name)
    if not player or not to or len(opts) < 2 or not (units or leaders):
        return
    gv[ASKS] = list(gv.get(ASKS) or []) + [{"player": player, "power": power, "from": frm, "to": to, "units": dict(units or {}),
                                            "leaders": list(leaders), "options": opts, "why": why}]
    q = list(gv.get("tm_event_queue") or [])
    if not any(isinstance(x, dict) and x.get("nid") == NID and x.get("player") == player for x in q):
        gv["tm_event_queue"] = q + [{"nid": NID, "name": NAME, "player": player, "headline": False}]


def _here(gv: dict, it: dict) -> list:
    """What is left of the item's pieces in the space where CASTLE put them, as picks of the map's
    counter solver ([]: they have gone elsewhere since)."""
    from . import spring as SP
    at = [m for m in E._ms(gv) if m.get("space") == it["to"]]
    picks = []
    for cls, n in (it.get("units") or {}).items():
        have = sum(int(m.get("v") or 1) for m in at if m.get("kind") == "unit" and SP._cls(m) == cls)
        if min(have, int(n)) > 0:
            picks.append({"cls": cls, "n": min(have, int(n))})
    ids = set(it.get("leaders") or [])
    if ids & set(de.TM_FERDINAND_SIDES):                  # one counter, turned over since (20.5)
        ids |= set(de.TM_FERDINAND_SIDES)
    return picks + [{"item": {"kind": "leader", "id": m["id"]}} for m in at if m.get("kind") == "leader" and m.get("id") in ids]


def _still(gv: dict, turn: int, it: dict) -> List[str]:
    """The item's options that still hold: where the pieces stand, and what their player still
    controls (the same event may have given a space back since, 12.5, 20.4)."""
    b = E.board(gv, turn)
    return [s for s in it["options"] if s == it["to"] or E.power_player(gv, b.controller(s)) == it["player"]]


def _words(picks: list) -> str:
    return ", ".join(mv.item_name(p["item"]) if p.get("item") else mv.cls_short(p["cls"], p["n"]) for p in picks)


def begin(port, player):
    """One field for each group the player may still place; the first option is where it stands."""
    from . import events as EV
    gv = port.gv()
    todo = [it for it in gv.get(ASKS) or [] if isinstance(it, dict)]
    mine = [it for it in todo if it.get("player") == player]
    gv[ASKS] = [it for it in todo if it.get("player") != player]
    port.save_gv(gv)
    mine = [dict(it, options=_still(gv, port.turn(), it)) for it in mine if _here(gv, it)]
    mine = [it for it in mine if len(it["options"]) > 1]
    if not mine:
        return None
    fields = [EV._pick(f"p{i}", _label(it, _words(_here(gv, it))),
                       [{"value": s, "label": f"{mv.place_name(s)} (where they are now)" if s == it["to"] else mv.place_name(s)} for s in it["options"]])
              for i, it in enumerate(mine)]
    return EV._form("The owner chooses the space", fields) | {"who": player, "data": {"place": mine}}


def finish(port, player, p, answers):
    from . import events as EV
    gv = port.gv()
    lines = []
    for i, it in enumerate(p["data"]["place"]):
        to = EV._chosen(answers, EV._field(p, f"p{i}"))[0]
        picks = _here(gv, it)
        if to == it["to"] or not picks:
            continue
        if to not in _still(gv, port.turn(), it):
            raise EV.Refused(f"{mv.place_name(to)} is no longer yours: choose another space (12.5)")
        try:
            gv = E.relocate(gv, it["to"], to, picks)
        except E.Refused as e:
            raise EV.Refused(str(e))
        lines.append(f"{_words(picks)} from {mv.place_name(it['to'])} to {mv.place_name(to)}")
    if lines:
        port.save_gv(gv)
        port.log("tm_event", {"nid": NID, "player": player, "units": lines})
    return None

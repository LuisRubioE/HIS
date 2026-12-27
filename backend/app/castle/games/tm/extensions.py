"""TM: Spain extends its impulse without a resource (11.0; the table's question of
14 Dec 2026: "how can I extend the impulse to move a leader to the Canaries?").

11.0: "Unless the power passed, he may then extend his impulse by playing a
resource. [...] Additionally, the Spanish player may extend the impulse either by
moving a leader to the Canaries or by rolling on the Mesta Table in the case
indicated in the War of Brittany. The French player also may extend the impulse
to sign the Treaty of Barcelona and/or the Treaty of Senlis." (France's two
treaties have their own panel: routers/gameplay.py tm_barcelona, tm_senlis.)

16.3: "A single Castilian leader may move at no CP cost to one of these Canary
Island port spaces [Castilian-controlled] controlled from any Castilian home space
at the end of a Spanish impulse instead of extending that impulse with a resource."

20.5 / 20.9: "If at the end of a Spanish impulse Castile is supporting the Foreign
War in Brittany with at least two militias, Spain may take an extra roll on the
Mesta Table using the modifiers applicable at that time. This extra roll may only
be taken once per turn and if taken it substitutes for the opportunity to extend
the impulse with a resource."

So either one stands in for the resource: the impulse must be Spain's own, with a
card played in it (not a pass, not the Headline: "this event can never be
extended"), not yet extended by a resource nor by the other way, and not under
Witchcraft ("not able to extend the impulse"), and with the CP of its card spent or given up
(impulses.unspent_problem). Both end the impulse.
Pure functions: the database side is deck_engine.tm_spain_extend.
"""
from typing import List, Optional

from ... import deck_engine as de
from . import impulses as I

KINDS = ("canary_leader", "mesta")
BRITTANY = "war_brittany"
MESTA_KEY = "tm_mesta_extra_turn"            # game_variables: the turn of the extra roll


def _spaces() -> dict:
    return de._tm_board_def()["spaces"]


def canary_ports() -> List[str]:
    """The Canary Island port spaces (on the Canary Islands Sea Zone)."""
    return sorted(sid for sid, s in _spaces().items()
                  if s.get("zone") == "Canarias" and "canaries" in (s.get("ports") or []))


def castilian_leaders() -> set:
    return {lid for lid, l in de._tm_board_def()["leaders"].items() if l.get("power") == "castile" and not l.get("naval")}


def _board(gv: dict, turn: int):
    from types import SimpleNamespace
    return de._TmBoard(SimpleNamespace(game_variables=gv), turn)


def problem(gv: dict, turn: int, player: str) -> Optional[str]:
    """Why this impulse may not be extended this way now, or None."""
    if player != "spain":
        return "Only Spain extends its impulse this way (11.0)"
    e = I.impulse_of(gv.get("tm_impulse"), turn)
    if e is not None and e.get("kind") == "headline":
        return "The Headline Event is never extended (10)"
    if e is None or e.get("player") != player or e.get("kind") not in ("ops", "event"):
        return "Only at the end of your own impulse, after the card you played in it (11.0)"
    if e.get("done"):
        return "This impulse is over"
    if e.get("no_extend"):
        return I.resource_barred(e)
    if e.get("extensions"):
        return "This impulse was already extended with a resource: it is one or the other (16.3, 20.9)"
    if e.get("special_ext"):
        return "This impulse was already extended"
    return I.unspent_problem(e)              # "at the end of a Spanish impulse" (16.3, 20.9)


def canary_moves(gv: dict, turn: int) -> List[dict]:
    """The leaders that may go, each with where to: a Castilian leader in a Castilian
    home space under Spanish control, to a Canary port space Spain controls. 13.1: not into
    the Plague nor a space "containing enemy units"; 15: not out of a siege."""
    from . import engagement as E, plague as PL
    b = _board(gv, turn)
    to = [p for p in canary_ports() if b.player_of(b.controller(p)) == "spain" and not PL.here(gv, p)
          and not E.defenders_in(gv, p, ["castile"])]
    if not to:
        return []
    ids = castilian_leaders()
    out = []
    for m in b.markers:
        if m.get("kind") != "leader" or m.get("id") not in ids:
            continue
        sid = m.get("space")
        if "castile" not in b.homes(sid) or b.player_of(b.controller(sid)) != "spain" \
                or E._besieged(gv, sid, "castile"):          # 16.3: "A formation under siege may not be moved by naval transport"
            continue
        out.append({"leader": m["id"], "from": sid, "to": to})
    return out


def brittany_militia(gv: dict) -> int:
    """Castilian militia supporting the Bretons on the War in Brittany card."""
    cat = de._tm_board_def()["catalog"]
    n = 0
    for m in gv.get("tm_markers") or []:
        if m.get("kind") == "unit" and m.get("space") == BRITTANY and m.get("face") == "M" \
                and (cat.get(m.get("ctype")) or {}).get("power") == "castile":
            n += int(m.get("v") or 1)
    return n


def mesta_problem(gv: dict, turn: int) -> Optional[str]:
    if int(gv.get(MESTA_KEY) or 0) == turn:
        return "The extra Mesta roll is taken once a turn (20.9)"
    if brittany_militia(gv) < 2:
        return "Castile must support the War in Brittany with at least two militias (20.9)"
    from .foreign_war import independents_left
    if not independents_left(gv, BRITTANY):
        return "The War in Brittany is over: no Breton unit is left (20.9)"
    if not any(m.get("kind") == "mesta" for m in gv.get("tm_markers") or []):
        return "No Mesta marker on the map"
    return None


def options(gv: dict, turn: int, player: str) -> dict:
    """What the page offers: {ok, why, canary: [...], mesta: {ok, why}}; give_up: the CP of the card still to spend
    or give up first, and then what there will be to choose from."""
    why = problem(gv, turn, player)
    left = I.to_give_up(gv.get("tm_impulse"), turn, player) if why and player == "spain" else 0
    if left:
        mp = mesta_problem(gv, turn)
        return {"ok": False, "why": why, "give_up": left, "canary": canary_moves(gv, turn), "mesta": {"ok": mp is None, "why": mp}}
    if why:
        return {"ok": False, "why": why, "give_up": 0, "canary": [], "mesta": {"ok": False, "why": why}}
    mp = mesta_problem(gv, turn)
    return {"ok": True, "why": None, "canary": canary_moves(gv, turn),
            "mesta": {"ok": mp is None, "why": mp, "militia": brittany_militia(gv)}}


def move_leader(gv: dict, turn: int, leader: str, to: str, die=None) -> dict:
    """The leader moved (a new game_variables). die: rolled for him if he leaves a Plague space
    (13.1: 1 or 2, to the Turn Track; the caller sees where he is). Raises ValueError."""
    mv = next((x for x in canary_moves(gv, turn) if x["leader"] == leader), None)
    if mv is None:
        raise ValueError("That leader may not go: a Castilian leader in a Castilian home space "
                         "Spain controls, and a Canary port Spain controls (16.3)")
    if to not in mv["to"]:
        raise ValueError("Only to a Canary Island port space Castile controls (16.3), without the Plague or enemy units (13.1)")
    from . import plague as PL
    if die and PL.here(gv, mv["from"]) and die(f"TM 13.1 Plague: leader {leader} leaving") <= 2:
        to = PL.TURN_TRACK
    g = dict(gv)
    g["tm_markers"] = [dict(m, space=to) if m.get("kind") == "leader" and m.get("id") == leader else m
                       for m in gv.get("tm_markers") or []]
    return g


def mark(gv: dict, turn: int, player: str, kind: str, detail: dict) -> dict:
    """The impulse marked as extended this way, and ended (a new game_variables)."""
    st = dict(gv.get("tm_impulse") or {})
    st["log"] = [dict(e) for e in (st.get("log") or [])]
    i = I._last(st, turn)
    st["log"][i] = dict(st["log"][i], special_ext=dict(detail, kind=kind))
    g = dict(gv)
    g["tm_impulse"] = st
    if kind == "mesta":
        g[MESTA_KEY] = turn
    return g

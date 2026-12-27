"""TM: Fight Foreign War (20.9 of the printed rulebook), on the server (Phase 2,
the TM rule gaps after PR 9; docs/CASTLE_FASE2_DISENO.md section 16).

War against Burgundy and War in Brittany (France) and Tribal Insurrection
(Portugal) hold the power's units and the independent units on the card (a
virtual box of the map). Each Fight Foreign War action (1 CP) is a field
battle between all the power's units there and all the independent units,
resolved by battle.py with three differences, flagged by st["foreign_war"]:
  - there is no defender to receive extra dice (no +1, no strategic die);
  - there is no retreat (and so no Cavalry Pursuit and no siege);
  - the power's leaders are not captured if its units are wiped out: they stay
    on the card (the rules name no captor; an assumption, see the design doc).
Tribal insurgents fight as Militia. In Brittany, Castilian militia supporting
the Bretons fight with them, and the French losses on that side alternate:
first a Breton, then a militia.
When no independent unit is left the war is over: the power's units on the
card go to Paris (France) or to a Portuguese home key (stay if Portugal has
none), and the power takes the War Winner VP (once per war).
"""
from typing import List, Optional

from ... import deck_engine as de
from . import battle as B
from . import engagement as E
from . import moves as mv

WARS = {
    "war_burgundy": {"power": "france", "vp": "vp_burgundy_war", "label": "War against Burgundy", "card": "TM-016"},
    "war_brittany": {"power": "france", "vp": "vp_brittany_war", "label": "War in Brittany (Mad War)", "card": "TM-017"},
    "tribal_insurrection": {"power": "portugal", "vp": "vp_tribal", "label": "Tribal Insurrection", "card": "TM-024"},
}
PORTUGAL_HOME_ORDER = ("lisbon", "oporto", "coimbra", "ceuta")


def is_war(box: str) -> bool:
    return box in WARS


def homes(gv: dict, turn: int, box: str) -> List[str]:
    """Where the power's units go when the war is over (20.9)."""
    w = WARS.get(box) or {}
    if w.get("power") == "france":
        return ["paris"]
    b = E.board(gv, turn)
    keys = [s["id"] for s in mv.raw().get("spaces", []) if s.get("home") == "portugal" and s.get("type") == "key"
            and b.controller(s["id"]) == "portugal"]
    return sorted(keys, key=lambda k: PORTUGAL_HOME_ORDER.index(k) if k in PORTUGAL_HOME_ORDER else 9)


def sides(gv: dict, box: str, player: str):
    """(the player's powers with units on the card, the powers that fight them)."""
    here = E.land_at(gv, box)
    att = [q for q, f in here.items() if E.player_of(q) == player and E.n_units(f["units"])]
    indep = [q for q, f in here.items() if q in E.INDEPENDENT_POWERS and E.n_units(f["units"])]
    others = [q for q, f in here.items() if q not in att and q not in indep and E.n_units(f["units"])
              and E.player_of(q) != player]
    return att, indep + others


def independents_left(gv: dict, box: str) -> int:
    return sum(E.n_units(f["units"]) for q, f in E.land_at(gv, box).items() if q in E.INDEPENDENT_POWERS)


def card_move_problem(gv: dict, frm: str, to: str, picks: list, turn: int = 1) -> Optional[str]:
    """20.9, a player's own move onto or off a Foreign War card, or None. Units join a war
    when it begins or are built on it (up to its limit), and none goes home while an
    independent unit is left; the war's power may add an army leader at any time."""
    from . import ov_war as OV
    if OV.BOX in (frm, to):
        return "The server sets the pieces of the Ottoman-Venetian War on its card and takes them home when it ends (20.9)"
    units = any(p.get("cls") for p in picks)
    w = WARS.get(frm)
    if w and units and independents_left(gv, frm):
        return f"{w['label']}: no unit leaves the card until every independent unit there is eliminated (20.9)"
    if w:
        # the war over, units of another power (the Castilian militia in Brittany) go home too, not anywhere
        for pw in {mv.cls_parts(p["cls"])[0] for p in picks if p.get("cls")} - {w["power"]}:
            if to not in E.board(gv, turn).home_keys(pw):
                return f"{w['label']}: the units of {mv.power_name(pw)} leave the card for a home key it controls (20.9)"
    w = WARS.get(to)
    if not w:
        return None
    if units:
        return (f"{w['label']}: units go onto the card when the war begins, or are built there with your CP; "
                "only an army leader may be added by a move (20.9)")
    leaders = _d_leaders()
    ids = [(p.get("item") or {}).get("id") for p in picks]
    if not independents_left(gv, to) or any((leaders.get(i) or {}).get("power") != w["power"] or (leaders.get(i) or {}).get("naval")
                                            for i in ids):
        return f"{w['label']}: only an army leader of {mv.power_name(w['power'])} may be added, while the war goes on (20.9)"
    return None


def room(gv: dict, box: str, player: str, power: Optional[str]) -> int:
    """How many more units of the power Mercenary Militias may add to the player's stack on the card: up to its
    limit; the Castilian militia in Brittany never more than the Bretons (20.9). 0 with no stack of his there."""
    from .actions import FW_LIMITS
    f = E.land_at(gv, box).get(power)
    if not f or not E.n_units(f["units"]) or E.player_of(power) != player:
        return 0
    if power != WARS[box]["power"]:
        return max(0, independents_left(gv, box) - E.n_units(f["units"]))
    return max(0, FW_LIMITS[box][1] - E.n_units(f["units"]))


def _d_leaders() -> dict:
    return de._tm_board_def()["leaders"]


def start(port, box: str, player: str, home: Optional[str] = None) -> dict:
    gv = port.gv()
    if E.state(gv):
        raise E.Refused(E.busy_text(E.state(gv)))
    w = WARS.get(box)
    if not w:
        raise E.Refused("Fight Foreign War is for War against Burgundy, War in Brittany and Tribal Insurrection; "
                        "the Ottoman-Venetian War is still resolved by hand")
    if E.player_of(w["power"]) != player:
        raise E.Refused(f"Only {mv.power_name(w['power'])} fights the {w['label']}")
    att, dpow = sides(gv, box, player)
    if not att:
        raise E.Refused(f"{mv.power_name(w['power'])} has no units on the {w['label']} card")
    if not independents_left(gv, box):
        raise E.Refused(f"No independent units are left on the {w['label']} card: the war is over")
    hs = homes(gv, port.turn(), box)
    if home and home not in hs:
        raise E.Refused(f"{mv.place_name(home)} is not a home the units may return to")
    turn = port.turn()
    st = {"id": int(((gv.get("tm_engagement") or {}).get("id") or 0)) + 1, "kind": "foreign_war", "turn": turn,
          "mover": player, "powers": att, "from": box, "to": box, "picks": E.picks_of(gv, box, att),
          "foreign_war": {"box": box, "home": home or (hs[0] if hs else None)},
          "battle": {"att": {"player": player, "powers": list(att)},
                     "def": {"players": B._players_of(gv, dpow), "powers": dpow},
                     "strategic": False, "charge": {"att": False, "def": False}, "cards": {"att": [], "def": []},
                     "di": 0, "roll": None, "notes": []},
          "step": "b_resp", "waiting": list(port.players()), "pending": {"cards": sorted(B.RESP)}, "notes": []}
    port.save_gv(dict(gv, tm_engagement=st))
    port.log("tm_foreign_war_start", {"id": st["id"], "player": player, "war": w["label"],
                                      "attacker": B.forces(gv, box, att), "defender": B.forces(gv, box, dpow)})
    return E._advance(port)


def alternate_split(gv: dict, sid: str, powers: list, n: int) -> dict:
    """20.9 (Brittany): the losses on the Bretons' side alternate, a Breton first, then a militia."""
    have = {q: sum(h for _c, h, _k in B._classes(gv, sid, [q])) for q in powers}
    order = [q for q in powers if q in E.INDEPENDENT_POWERS] + [q for q in powers if q not in E.INDEPENDENT_POWERS]
    out = {q: 0 for q in powers}
    left = min(n, sum(have.values()))
    while left > 0:
        for q in order:
            if left and out[q] < have[q]:
                out[q] += 1
                left -= 1
    return {q: k for q, k in out.items() if k}


def finish(port, st: dict) -> dict:
    """After the battle: the war is over if no independent unit is left."""
    gv = port.gv()
    fw = st["foreign_war"]
    box = fw["box"]
    w = WARS[box]
    player = st["mover"]
    left = independents_left(gv, box)
    rep = {"id": st["id"], "war": w["label"], "player": player, "independents": left, "won": not left}
    if not left:
        att, _d = sides(gv, box, player)
        here = E.land_at(gv, box)
        mine = [q for q in here if E.player_of(q) == player]
        picks = E.picks_of(gv, box, mine or att)
        hs = homes(gv, st["turn"], box)
        dest = fw.get("home") if fw.get("home") in hs else (hs[0] if hs else None)
        if picks and dest:
            rep["home"] = mv.place_name(dest)
            rep["what"] = E.describe(gv, box, picks)
            gv = E.relocate(gv, box, dest, picks)
        elif picks:
            rep["stay"] = "no home key: the units stay on the card until Portugal controls one (20.9)"
        stuck = [q for q in E.land_at(gv, box) if E.player_of(q) != player]
        if stuck:
            rep["others"] = E.describe(gv, box, E.picks_of(gv, box, stuck))
        # 22.3: 1 VP per victory (Burgundy and Brittany may be fought twice, Tribal Insurrection recurs);
        # one marker for this engagement only, so a repeated finish adds nothing
        store = ((gv.get("tm_vp") or {}).get("store") or {}).get(player) or []
        label = f"{w['label']} won (Turn {st['turn']}, battle {st['id']})"
        if not any(isinstance(x, dict) and x.get("type") == w["vp"] and x.get("label") == label for x in store):
            gv = dict(gv)
            de._tm_add_vp(gv, player, [{"type": w["vp"], "label": label, "vp": 1}])
            rep["vp"] = 1
    st["step"], st["waiting"], st["pending"] = "done", [], None
    port.save_gv(dict(gv, tm_engagement=st))
    if not left:
        # the card leaves the table by itself, to its pile (the moderator, 17 Dec 2026)
        over = getattr(port, "war_card_over", None)
        pile = over(w["card"]) if over else None
        if pile:
            rep["card"] = pile
    port.log("tm_foreign_war_end", rep)
    port.log("tm_engage_end", {"id": st["id"], "result": f"{w['label']}: " + ("won" if not left else "the war goes on")})
    return st

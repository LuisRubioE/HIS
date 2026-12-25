"""TM: a naval move into the enemy, on the server (Phase 2, PR 6a;
docs/CASTLE_FASE2_DISENO.md section 14). The printed rulebook, 16.1 Naval
Movement Procedure (steps 3 to 9) and 16.2 Naval Combat.

It shares the slot of the land sequence (game_variables.tm_engagement, one at
a time), with kind "naval" and steps "n_...":

  n_rains      Torrential Rains? (the other players): the naval move is prohibited;
  n_enter      the ships go to the destination;
  n_intercept  enemy stacks next to a Sea Zone the mover entered "vertically" (no
               ships of his there) may intercept, in Impulse Order: 2 dice + the
               best naval leader's Battle Rating, 9 or more; once one power
               succeeds, no other power tries;
  n_fog_i      a successful interception: Sea Fog makes it fail (any player), and
               no further interception into that zone this impulse;
  n_avoid      with no interception, enemy ships in that Sea Zone may avoid
               battle, all of a player's together, to an adjacent port it
               controls or a Sea Zone free of its enemies: 9 or more;
  n_fog_a      a failed avoid battle: Sea Fog makes it succeed (any player);
  n_order      several enemy powers there: the mover chooses whom to fight first
               (allied enemy stacks are not combined); he goes on until he loses
               a combat or has fought each once;
  n_catt/n_cdef  Combat cards: Arquebusiers (3 dice), the only one for naval
               combat; n_cancel: Witchcraft against it;
  n_adm_before  Admiralty, second option, for the Nasrid: 4 dice, and Kemal Reis's
               if he is on the map (his loan for the turn: by hand);
  (the roll)   2 dice a squadron, 1 a corsair, the best naval leader's Battle
               Rating; the defender 1 more in a port (2 in Ragusa); 5-6 hit;
  n_after      Admiralty, first option: 5 dice for either side (any player);
  (result)     more hits win, a tie to the defender; one squadron lost per two
               hits, then the Muslim's corsairs one per hit, an odd hit is one
               more squadron for the loser only; both wiped out: the side that
               rolled more dice (the defender if equal) keeps one; the losses and
               the naval leaders of a side wiped out to the Turn Track;
  n_losses     the owner chooses which squadrons, when they are of several powers;
  n_retreat    in a port the attacker always retreats, to a Sea Zone of that port
               free of enemy ships; in a Sea Zone the loser does, to a port it
               controls or a Sea Zone free of its enemies; none: eliminated.

The Portugal-Spain "War at Sea" after Alcaçovas (20.4) is read from its marker
on the map. Not here: Boarding and Capture (by hand), piracy (PR 6b, 6c).
"""
import copy
from typing import Dict, List, Optional, Tuple

from ... import deck_engine as de
from . import engagement as E
from . import movecheck as C
from . import moves as mv
from . import spring as sp

TURN_TRACK = "turn_track"
KEMAL = "kemal_reis"
RAGUSA = "ragusa"
# 21.8: Ragusa's squadron is an independent one: it never moves, and any major power may attack it in its port
# (the Djerba corsair, based in Tunis, has its own rules: by hand)
INDEPENDENT_NAVY = ("independent", "ragusa")
CARD_NAME = {"TM-059": "Torrential Rains", "TM-057": "Sea Fog", "TM-047": "Admiralty", "TM-042": "Arquebusiers",
             "TM-062": "Witchcraft"}
WINDOW_STEPS = ("n_rains", "n_fog_i", "n_fog_a", "n_adm_before", "n_after", "n_cancel")
WINDOW_CARD = {"n_rains": "TM-059", "n_fog_i": "TM-057", "n_fog_a": "TM-057", "n_adm_before": "TM-047",
               "n_after": "TM-047", "n_cancel": "TM-062"}


def _d():
    return de._tm_board_def()


def _player(p: Optional[str]) -> Optional[str]:
    return E.player_of(p) if p else None


# ── the ships on the map ─────────────────────────────────────────────────────

def _ns(m) -> Optional[str]:
    """The power of a naval unit marker, or None."""
    if m.get("kind") != "unit":
        return None
    c = _d()["catalog"].get(m.get("ctype")) or {}
    return (m.get("lent_to") or c.get("power")) if c.get("unit") == "ns" else None


def ships(gv, loc: str) -> Dict[str, Dict[str, int]]:
    """{power: {'S': squadrons, 'C': corsairs}} in a port or Sea Zone."""
    out: Dict[str, Dict[str, int]] = {}
    for m in E._ms(gv):
        q = _ns(m)
        if q and m.get("space") == loc:
            e = out.setdefault(q, {"S": 0, "C": 0})
            e["C" if m.get("face") == "C" else "S"] += int(m.get("v") or 0)
    return {q: e for q, e in out.items() if e["S"] or e["C"]}


def naval_leaders(gv, loc: str, player: str) -> list:
    d = _d()["leaders"]
    return [m for m in E._ms(gv) if m.get("kind") == "leader" and m.get("space") == loc
            and (d.get(m.get("id")) or {}).get("naval") and E.power_player(gv, (d.get(m.get("id")) or {}).get("power")) == player]


def _br(leader_markers: list) -> int:
    d = _d()["leaders"]
    return max([int((d.get(m.get("id")) or {}).get("battle") or 0) for m in leader_markers] or [0])


def war_at_sea(gv) -> bool:
    """20.4: after Alcaçovas, Portugal and Spain are still at war at sea while its marker is on the map."""
    return any(m.get("type") == "war_at_sea" for m in E._ms(gv) if m.get("kind") in ("piece", "status", "marker"))


def naval_war(gv, a: Optional[str], b: Optional[str]) -> bool:
    if not a or not b or E.power_player(gv, a) and E.power_player(gv, a) == E.power_player(gv, b):
        return False
    if any(x in INDEPENDENT_NAVY for x in (a, b)):
        return True                                   # independent ships defend their port against anybody (21.8)
    if E.at_war(gv, a, b):
        return True
    return war_at_sea(gv) and {E.power_player(gv, a), E.power_player(gv, b)} == {"portugal", "spain"}


def _hostile(gv, q: str, powers) -> bool:
    return any(naval_war(gv, q, p) for p in powers)


def adjacent(gv, turn, loc: str, powers) -> List[str]:
    """16.1: a port's Sea Zones; a Sea Zone's ports and the Sea Zones across its
    boundaries (the straits of Gibraltar and Messina only when open to these powers)."""
    seas = C._seas()
    if C.kind(loc) == "space":
        return [z for z in C.port_seas(gv, turn, loc, powers) if z in seas]
    if loc not in seas:
        return []
    out = [s for s, x in _d()["spaces"].items() if loc in (x.get("ports") or []) and C.river_open(gv, turn, s, powers)]
    for y in seas:
        link = C.sea_link(loc, y)
        if link and (link != "conditional" or C.strait_open(gv, turn, loc, y, powers)):
            out.append(y)
    return sorted(set(out))


def picks_at(gv, loc: str, powers, player: str) -> list:
    """The ships of these powers and the player's naval leaders in a place, as picks."""
    classes: Dict[str, int] = {}
    for m in E._ms(gv):
        q = _ns(m)
        if q in powers and m.get("space") == loc:
            c = sp._cls(m)
            classes[c] = classes.get(c, 0) + int(m.get("v") or 0)
    out = [{"cls": c, "n": n} for c, n in sorted(classes.items()) if n]
    return out + [{"item": {"kind": "leader", "id": m.get("id")}} for m in naval_leaders(gv, loc, player)]


def player_powers_at(gv, loc: str, player: str) -> List[str]:
    return sorted(q for q in ships(gv, loc) if E.power_player(gv, q) == player)


def _mover(picks) -> List[str]:
    return [q for q in E.mover_powers(picks) if q]


def enemies_at(gv, loc: str, powers, mover_player: str) -> List[str]:
    return sorted(q for q in ships(gv, loc) if E.power_player(gv, q) != mover_player and _hostile(gv, q, powers))


def intercept_candidates(gv, turn, to: str, powers, mover_player: str) -> List[dict]:
    """16.1 step 4: the enemy stacks next to the Sea Zone entered that may intercept."""
    if C.kind(to) != "sea" or C.kind(to) is None:
        return []
    here = ships(gv, to)
    out = []
    locs = [s for s, x in _d()["spaces"].items() if to in (x.get("ports") or [])] + \
           [y for y in C._seas() if C.sea_link(to, y)]
    for loc in sorted(set(locs)):
        there = ships(gv, loc)
        if any(E.power_player(gv, q) == mover_player for q in there):
            continue                                  # a place with the active power's ships may not intercept
        for pl in E.IMPULSE:
            if pl == mover_player:
                continue
            qs = [q for q in there if E.power_player(gv, q) == pl and _hostile(gv, q, powers)]
            if not qs:
                continue
            link = C.sea_link(loc, to) if C.kind(loc) == "sea" else "port"
            if link == "conditional" and not C.strait_open(gv, turn, loc, to, qs):
                continue
            if link == "port" and not C.river_open(gv, turn, loc, qs):
                continue                              # 16.8: Seville without Jerez
            if any(E.power_player(gv, r) not in (pl, mover_player) and _hostile(gv, r, qs) for r in here):
                continue                              # hostile ships already there, normally oriented
            out.append({"player": pl, "space": loc, "powers": qs})
    order = {p: i for i, p in enumerate(E.IMPULSE)}
    return sorted(out, key=lambda c: (order.get(c["player"], 9), c["space"]))


def _stack(gv, q: str) -> str:
    """The major power whose stack q's ships fight in: an active minor's ally (21.3), and the
    Papacy's, whose squadron its ally controls "just like any minor power naval unit" (21.7)."""
    return E.control_power(gv, q)


def may_sequence(gv, turn, frm: str, to: str, picks: list) -> bool:
    """A naval move the 16.1 sequence can carry: ships (not a leader alone, not a
    Nao) of one player to an adjacent place, the engagement on. With no enemy to
    answer it, it still opens for Torrential Rains when someone wants to be asked."""
    if not E.enabled(gv) or not picks:
        return False
    if any(mv.pick_cat(p) != "naval" or (p.get("item") or {}).get("kind") == "nao" for p in picks):
        return False
    if not any(p.get("cls") for p in picks) or C.kind(frm) is None or C.kind(to) is None:
        return False
    powers = _mover(picks)
    player = E.power_player(gv, powers[0]) if powers else None
    return bool(player) and to in adjacent(gv, turn, frm, powers)


def needs_sequence(gv, turn, frm: str, to: str, picks: list) -> bool:
    """Does this naval move open the 16.1 sequence? Ships (not a leader alone, not
    a Nao) to an adjacent place with enemy ships, or into a Sea Zone where enemy
    ships next to it may intercept."""
    if not may_sequence(gv, turn, frm, to, picks):
        return False
    powers = _mover(picks)
    player = E.power_player(gv, powers[0])
    if enemies_at(gv, to, powers, player):
        return True
    vertical = not any(E.power_player(gv, q) == player for q in ships(gv, to))
    return vertical and bool(intercept_candidates(gv, turn, to, powers, player))


# ── the sequence ─────────────────────────────────────────────────────────────

def start(port, frm: str, to: str, picks: list, by: str, warnings: Optional[list] = None) -> dict:
    gv = port.gv()
    if E.state(gv):
        raise E.Refused(E.busy_text(E.state(gv)))
    why = mv.problem(gv, frm, to, picks, port.turn())
    if why:
        raise E.Refused(why)
    powers = _mover(picks)
    mover = E.power_player(gv, powers[0])
    st = {"id": int(((gv.get("tm_engagement") or {}).get("id") or 0)) + 1, "kind": "naval", "turn": port.turn(),
          "mover": mover, "powers": powers, "from": frm, "to": to, "picks": picks,
          "vertical": C.kind(to) == "sea" and not any(E.power_player(gv, q) == mover for q in ships(gv, to)),
          "step": "n_rains", "waiting": [p for p in port.players() if p != mover], "pending": {"cards": ["TM-059"]},
          "cands": None, "ci": 0, "iwin": None, "fogged": False, "avoiders": None, "ai": 0,
          "fought": [], "fight": None, "notes": []}
    port.save_gv(dict(gv, tm_engagement=st))
    port.log("tm_naval_start", {"id": st["id"], "mover": mover, "from": mv.place_name(frm), "to": mv.place_name(to),
                                "what": E.describe(gv, frm, picks), **({"warnings": warnings} if warnings else {})})
    return E._advance(port)


def _end(port, st: dict, result: str) -> dict:
    st["step"], st["waiting"], st["pending"] = "done", [], None
    port.log("tm_engage_end", {"id": st["id"], "result": result})
    return st


def advance(port, st: dict) -> dict:
    gv = port.gv()
    step = st["step"]
    if step == "n_enter":
        gv = E.relocate(gv, st["from"], st["to"], st["picks"])
        port.save_gv(dict(gv, tm_engagement=st))
        port.log("tm_naval_enter", {"id": st["id"], "to": mv.place_name(st["to"]), "what": E.describe(gv, st["to"], st["picks"])})
        st["step"], st["ci"] = "n_intercept", 0
        st["cands"] = intercept_candidates(gv, st["turn"], st["to"], st["powers"], st["mover"]) if st["vertical"] else []
        return st
    if step == "n_intercept":
        cands = st["cands"] or []
        while st["ci"] < len(cands) and (st["fogged"] or (st["iwin"] and cands[st["ci"]]["player"] != st["iwin"])):
            st["ci"] += 1                             # once one power succeeds, no other tries; Sea Fog stops them all
        if st["ci"] < len(cands):
            c = cands[st["ci"]]
            st["waiting"] = [c["player"]]
            st["pending"] = {"ask": "n_intercept", "space": c["space"], "powers": c["powers"],
                             "avail": picks_at(gv, c["space"], c["powers"], c["player"])}
            return st
        if st["iwin"]:
            st["step"] = "n_fights"
        elif st["vertical"]:
            order = {p: i for i, p in enumerate(E.IMPULSE)}
            players = sorted({E.power_player(gv, q) for q in enemies_at(gv, st["to"], st["powers"], st["mover"])},
                             key=lambda p: order.get(p, 9))
            st["avoiders"], st["ai"], st["step"] = [p for p in players if p], 0, "n_avoid"
        else:
            st["step"] = "n_fights"
        return st
    if step == "n_avoid":
        av = st["avoiders"] or []
        if st["ai"] < len(av):
            pl = av[st["ai"]]
            dests = avoid_destinations(gv, st["turn"], st["to"], pl)
            st["waiting"], st["pending"] = [pl], {"ask": "n_avoid", "destinations": dests}
            return st
        st["step"] = "n_fights"
        return st
    if step == "n_fights":
        return _next_fight(port, st)
    if step == "n_catt":
        st["waiting"] = [st["mover"]]
        st["pending"] = {"ask": "combat", "side": "att", "cards": ["TM-042"]}
        return st
    if step == "n_cdef":
        st["waiting"] = [st["fight"]["def_player"]]
        st["pending"] = {"ask": "combat", "side": "def", "cards": ["TM-042"]}
        return st
    if step == "n_adm_before_open":
        f = st["fight"]
        if "nasrid" in f["att_powers"] + f["def_powers"] and not f.get("admiralty"):
            st["step"], st["waiting"], st["pending"] = "n_adm_before", list(port.players()), {"cards": ["TM-047"]}
        else:
            st["step"] = "n_roll"
        return st
    if step == "n_roll":
        return _roll(port, st)
    if step == "n_result":
        return _result(port, st)
    if step == "n_retreat_open":
        return _retreat_open(port, st)
    raise RuntimeError(f"naval: unknown step {step}")


def avoid_destinations(gv, turn, sid: str, player: str) -> List[str]:
    powers = player_powers_at(gv, sid, player)
    bd = E.board(gv, turn)
    out = []
    for loc in adjacent(gv, turn, sid, powers):
        if C.kind(loc) == "space":
            if E.power_player(gv, bd.controller(loc)) == player:
                out.append(loc)
        elif not any(_hostile(gv, q, powers) for q in ships(gv, loc)):
            out.append(loc)
    return out


# ── the combats ──────────────────────────────────────────────────────────────

def _next_fight(port, st: dict) -> dict:
    gv = port.gv()
    if st.get("mover_out"):
        return _end(port, st, "the attacker was wiped out" if st["mover_out"] == "wiped" else "the attacker retreated")
    if not ships(gv, st["to"]) or not player_powers_at(gv, st["to"], st["mover"]):
        return _end(port, st, "no naval combat" if not st["fought"] else "naval combats fought")
    left = [q for q in enemies_at(gv, st["to"], st["powers"], st["mover"]) if q not in st["fought"]]
    if not left:
        return _end(port, st, "no naval combat" if not st["fought"] else "naval combats fought")
    # a minor's ships with their ally's are one stack, not one more enemy to fight (21.3)
    heads = [q for q in left if q == _stack(gv, q) or _stack(gv, q) not in left]
    heads = [q for i, q in enumerate(heads) if _stack(gv, q) not in [_stack(gv, x) for x in heads[:i]]]
    if len(heads) > 1:
        st["waiting"], st["pending"] = [st["mover"]], {"ask": "n_order", "options": heads}
        st["step"] = "n_order"
        return st
    return _begin_fight(port, st, heads[0])


def _begin_fight(port, st: dict, q: str) -> dict:
    gv = port.gv()
    dpow = [q] + [x for x in enemies_at(gv, st["to"], st["powers"], st["mover"])
                  if x != q and x not in st["fought"] and _stack(gv, x) == _stack(gv, q)]
    st["fight"] = {"def_power": q, "def_player": E.power_player(gv, q) or q, "def_powers": dpow,
                   "att_powers": player_powers_at(gv, st["to"], st["mover"]),
                   "cards": {"att": [], "def": []}, "extra": {"att": 0, "def": 0}, "roll": None, "notes": []}
    st["fought"] += dpow
    st["step"], st["waiting"], st["pending"] = "n_catt", [], None
    port.log("tm_naval_combat", {"id": st["id"], "place": mv.place_name(st["to"]), "attacker": st["mover"],
                                 "defender": mv.power_name(q), "port": C.kind(st["to"]) == "space"})
    return st


def side_dice(gv, loc: str, powers, player: str) -> int:
    n = 0
    for q, e in ships(gv, loc).items():
        if q in powers:
            n += 2 * e["S"] + e["C"]
    return n + _br(naval_leaders(gv, loc, player))


def _kemal_in_play(gv) -> bool:
    return any(m.get("kind") == "leader" and m.get("id") == KEMAL and m.get("space") not in (TURN_TRACK,)
               and not str(m.get("space") or "").startswith("dungeon") for m in E._ms(gv))


def _roll(port, st: dict) -> dict:
    gv = port.gv()
    f = st["fight"]
    loc = st["to"]
    att = side_dice(gv, loc, f["att_powers"], st["mover"]) + 3 * f["cards"]["att"].count("TM-042") + f["extra"]["att"]
    dfn = side_dice(gv, loc, f["def_powers"], f["def_player"]) + 3 * f["cards"]["def"].count("TM-042") + f["extra"]["def"]
    if C.kind(loc) == "space":
        dfn += 2 if loc == RAGUSA else 1              # the defender in a port (21.8 Ragusa: 2)
    a = port.roll(max(0, att), "TM 16.2 naval combat: attacker")
    d = port.roll(max(0, dfn), "TM 16.2 naval combat: defender")
    hits = lambda xs: sum(1 for x in xs if x >= 5)
    f["roll"] = {"att": {"dice": a, "hits": hits(a)}, "def": {"dice": d, "hits": hits(d)}}
    port.log("tm_naval_roll", {"id": st["id"], "place": mv.place_name(loc),
                               "attacker": f["roll"]["att"], "defender": f["roll"]["def"],
                               "cards": {"att": [CARD_NAME[c] for c in f["cards"]["att"]],
                                         "def": [CARD_NAME[c] for c in f["cards"]["def"]]}})
    st["step"], st["waiting"], st["pending"] = "n_after", list(port.players()), {"cards": ["TM-047"]}
    return st


def losses_for(sq: int, cor: int, hits: int, loser: bool) -> tuple:
    """16.2 step 8: (squadrons, corsairs) lost to these hits."""
    ks = min(sq, hits // 2)
    rest = hits - 2 * ks
    kc = 0
    if ks == sq and rest > 0:
        kc = min(cor, rest)                           # the Muslim's corsairs, one a hit, once the squadrons are gone
        rest -= kc
    elif rest == 1 and loser and sq > ks:
        ks += 1                                       # an odd hit against the loser
    return ks, kc


def _result(port, st: dict) -> dict:
    gv = port.gv()
    f = st["fight"]
    loc = st["to"]
    r = f["roll"]
    ah, dh = r["att"]["hits"], r["def"]["hits"]
    winner = "att" if ah > dh else "def"
    f["winner"] = winner
    sides = {"att": (f["att_powers"], st["mover"]), "def": (f["def_powers"], f["def_player"])}
    plan = {}
    for side, (powers, _pl) in sides.items():
        here = {q: e for q, e in ships(gv, loc).items() if q in powers}
        sq = sum(e["S"] for e in here.values())
        cor = sum(e["C"] for e in here.values())
        taken = dh if side == "att" else ah
        ks, kc = losses_for(sq, cor, taken, loser=(side != winner))
        plan[side] = {"sq": sq, "cor": cor, "ks": ks, "kc": kc}
    wiped = {s: p["ks"] == p["sq"] and p["kc"] == p["cor"] and (p["sq"] + p["cor"]) > 0 for s, p in plan.items()}
    if wiped["att"] and wiped["def"]:
        keep = "att" if len(r["att"]["dice"]) > len(r["def"]["dice"]) else "def"
        p = plan[keep]
        if p["ks"]:
            p["ks"] -= 1
        else:
            p["kc"] -= 1
        f["notes"].append(f"both sides wiped out: the {'attacker' if keep == 'att' else 'defender'} keeps one (16.2)")
    f["plan"] = plan
    port.log("tm_naval_result", {"id": st["id"], "place": mv.place_name(loc), "winner": winner,
                                 "attacker_hits": ah, "defender_hits": dh, "notes": f["notes"]})
    f["queue"] = [s for s in ("def", "att") if plan[s]["ks"] or plan[s]["kc"]]
    return _apply_next_loss(port, st)


def _apply_next_loss(port, st: dict) -> dict:
    f = st["fight"]
    while f["queue"]:
        side = f["queue"][0]
        powers, pl = (f["att_powers"], st["mover"]) if side == "att" else (f["def_powers"], f["def_player"])
        gv = port.gv()
        p = f["plan"][side]
        sq_classes = [x for x in picks_at(gv, st["to"], powers, pl) if x.get("cls") and mv.cls_parts(x["cls"])[2] != "C"]
        if p["ks"] and len(sq_classes) > 1 and pl in port.players():
            st["step"], st["waiting"] = "n_losses", [pl]
            st["pending"] = {"ask": "n_losses", "side": side, "n": p["ks"], "avail": sq_classes}
            return st
        picks = [{"cls": sq_classes[0]["cls"], "n": p["ks"]}] if p["ks"] and sq_classes else []
        _lose(port, st, side, picks)
    return _after_losses(port, st)


def _lose(port, st: dict, side: str, sq_picks: list) -> None:
    """The squadrons chosen and the corsairs due go to the Turn Track (16.2 step 10)."""
    f = st["fight"]
    powers, pl = (f["att_powers"], st["mover"]) if side == "att" else (f["def_powers"], f["def_player"])
    gv = port.gv()
    p = f["plan"][side]
    cor = [x for x in picks_at(gv, st["to"], powers, pl) if x.get("cls") and mv.cls_parts(x["cls"])[2] == "C"]
    picks = [x for x in sq_picks if x["n"] > 0]
    left = p["kc"]
    for c in cor:
        k = min(left, c["n"])
        if k:
            picks.append({"cls": c["cls"], "n": k})
            left -= k
    if picks:
        gv = E.relocate(gv, st["to"], TURN_TRACK, picks)
    lost = E.describe(port.gv(), st["to"], picks) if picks else "nothing"
    gone = []
    if not player_powers_at(gv, st["to"], pl) or not any(q in powers for q in ships(gv, st["to"])):
        lead = naval_leaders(gv, st["to"], pl)
        if lead:
            gv = E.relocate(gv, st["to"], TURN_TRACK, [{"item": {"kind": "leader", "id": m["id"]}} for m in lead])
            gone = [(_d()["leaders"].get(m["id"]) or {}).get("name", m["id"]) for m in lead]
    f["queue"] = f["queue"][1:]
    port.save_gv(dict(gv, tm_engagement=st))
    port.log("tm_naval_losses", {"id": st["id"], "player": pl, "lost": lost, "leaders": gone})


def _after_losses(port, st: dict) -> dict:
    st["step"], st["waiting"], st["pending"] = "n_retreat_open", [], None
    return st


def retreat_destinations(gv, turn, loc: str, powers, player: str, in_port: bool) -> List[str]:
    bd = E.board(gv, turn)
    out = []
    for x in adjacent(gv, turn, loc, powers):
        if C.kind(x) == "space":
            if not in_port and E.power_player(gv, bd.controller(x)) == player:
                out.append(x)
        elif not any(_hostile(gv, q, powers) for q in ships(gv, x)):
            out.append(x)
    return out


def _retreat_open(port, st: dict) -> dict:
    gv = port.gv()
    f = st["fight"]
    loc = st["to"]
    in_port = C.kind(loc) == "space"
    side = "att" if in_port or f["winner"] == "def" else "def"
    powers, pl = (f["att_powers"], st["mover"]) if side == "att" else (f["def_powers"], f["def_player"])
    gone = not any(q in powers for q in ships(gv, loc))
    if side == "att":
        st["mover_out"] = "wiped" if gone else True
    if gone:
        return _next_fight(port, dict(st, step="n_fights"))
    dests = retreat_destinations(gv, st["turn"], loc, powers, pl, in_port)
    f["retreat"] = {"side": side, "player": pl, "powers": powers}
    if len(dests) == 1 or not dests or pl not in port.players():
        # one place, none, or a minor or independent side no player answers for: at once
        return _do_retreat(port, st, dests[0] if dests else None)
    st["step"], st["waiting"], st["pending"] = "n_retreat", [pl], {"ask": "n_retreat", "destinations": dests}
    return st


def _do_retreat(port, st: dict, dest: Optional[str]) -> dict:
    gv = port.gv()
    f = st["fight"]
    rt = f["retreat"]
    loc = st["to"]
    picks = picks_at(gv, loc, rt["powers"], rt["player"])
    gv = E.relocate(gv, loc, dest or TURN_TRACK, picks)
    st["step"], st["waiting"], st["pending"] = "n_fights", [], None
    port.save_gv(dict(gv, tm_engagement=st))
    port.log("tm_naval_retreat", {"id": st["id"], "player": rt["player"], "what": E.describe(gv, dest or TURN_TRACK, picks),
                                  "to": mv.place_name(dest) if dest else None, "eliminated": not dest})
    return st


# ── the windows and the answers ──────────────────────────────────────────────

def window_closed(port, st: dict) -> dict:
    """A card window closed with nobody playing (all passed, or nobody asked)."""
    step = st["step"]
    st["waiting"], st["pending"] = [], None
    if step == "n_rains":
        st["step"] = "n_enter"
    elif step == "n_fog_i":
        _intercept_in(port, st)
    elif step == "n_fog_a":
        port.log("tm_naval_avoid_end", {"id": st["id"], "player": st["avoid"]["player"], "success": False})
        st["ai"] += 1
        st["step"] = "n_avoid"
    elif step == "n_adm_before":
        st["step"] = "n_roll"
    elif step == "n_after":
        st["step"] = "n_result"
    elif step == "n_cancel":
        st["step"] = st["fight"].pop("cancel_back", "n_cdef")
    elif step == "n_catt":
        st["step"] = "n_cdef"
    elif step == "n_cdef":
        st["step"] = "n_adm_before_open"
    return st


def _intercept_in(port, st: dict) -> None:
    """A successful interception that stands: the interceptors enter the Sea Zone."""
    w = st.pop("iwait")
    gv = E.relocate(port.gv(), w["space"], st["to"], w["picks"])
    st["iwin"] = w["player"]
    st["ci"] += 1
    st["step"] = "n_intercept"
    port.save_gv(dict(gv, tm_engagement=st))


def answer(port, st: dict, player: str, action: str, data: dict) -> dict:
    gv = port.gv()
    step, ctx = st["step"], st.get("pending") or {}
    if step in WINDOW_STEPS:
        if action == "pass":
            st["waiting"] = [p for p in st["waiting"] if p != player]
            if not st["waiting"]:
                st = window_closed(port, st)
            return st
        if action != "card":
            raise E.Refused("Answer pass, or play the card")
        nid = WINDOW_CARD[step]
        if (data.get("nid") or nid) != nid:
            raise E.Refused(f"Only {CARD_NAME[nid]} fits here")
        if not port.holds(player, nid):
            raise E.Refused(f"{CARD_NAME[nid]} is not in your hand")
        name = port.play_out(player, nid)
        return _card(port, st, player, nid, name, data)
    if step == "n_intercept":
        if action == "decline":
            port.log("tm_naval_intercept", {"id": st["id"], "player": player, "space": mv.place_name(ctx["space"]), "tried": False})
            st["ci"] += 1
            st["waiting"], st["pending"] = [], None
            return st
        if action != "intercept":
            raise E.Refused("Intercept or decline")
        picks = data.get("picks") or ctx["avail"]
        if not E._within(ctx["avail"], picks) or not any(p.get("cls") for p in picks):
            raise E.Refused("Choose ships that are there")
        lead = [{"id": p["item"]["id"]} for p in picks if p.get("item")]
        dice = port.roll(2, f"TM 16.1 naval interception into {mv.place_name(st['to'])}")
        br = _br(lead)
        ok = sum(dice) + br >= 9
        port.log("tm_naval_intercept", {"id": st["id"], "player": player, "space": mv.place_name(ctx["space"]),
                                        "what": E.describe(gv, ctx["space"], picks), "tried": True, "dice": dice, "br": br,
                                        "total": sum(dice) + br, "success": ok})
        if not ok:
            st["ci"] += 1
            st["waiting"], st["pending"] = [], None
            return st
        st["iwait"] = {"player": player, "space": ctx["space"], "picks": picks}
        st["step"], st["waiting"], st["pending"] = "n_fog_i", list(port.players()), {"cards": ["TM-057"]}
        return st
    if step == "n_avoid":
        if action == "decline":
            port.log("tm_naval_avoid", {"id": st["id"], "player": player, "tried": False})
            st["ai"] += 1
            st["waiting"], st["pending"] = [], None
            return st
        if action != "avoid":
            raise E.Refused("Avoid battle or decline")
        dest = data.get("to")
        if dest not in (ctx.get("destinations") or []):
            raise E.Refused("Not a place to avoid battle to (16.1)")
        lead = naval_leaders(gv, st["to"], player)
        dice = port.roll(2, f"TM 16.1 naval avoid battle from {mv.place_name(st['to'])}")
        br = _br(lead)
        ok = sum(dice) + br >= 9
        port.log("tm_naval_avoid", {"id": st["id"], "player": player, "to": mv.place_name(dest), "tried": True,
                                    "dice": dice, "br": br, "total": sum(dice) + br, "success": ok})
        st["avoid"] = {"player": player, "to": dest}
        if ok:
            _avoid_out(port, st)
            return st
        st["step"], st["waiting"], st["pending"] = "n_fog_a", list(port.players()), {"cards": ["TM-057"]}
        return st
    if step == "n_order":
        if action != "order" or data.get("power") not in (ctx.get("options") or []):
            raise E.Refused("Choose which enemy to fight first")
        return _begin_fight(port, st, data["power"])
    if step in ("n_catt", "n_cdef"):
        side = "att" if step == "n_catt" else "def"
        if action == "done":
            st["step"] = "n_cdef" if step == "n_catt" else "n_adm_before_open"
            st["waiting"], st["pending"] = [], None
            return st
        nid = data.get("nid")
        if action != "card" or nid != "TM-042":
            raise E.Refused("Only Arquebusiers is a Combat card for a naval combat")
        if not port.holds(player, nid):
            raise E.Refused("Arquebusiers is not in your hand")
        name = port.play_out(player, nid)
        st["fight"]["cards"][side].append(nid)
        port.log("tm_naval_card", {"id": st["id"], "player": player, "card": name, "effect": "3 more dice"})
        st["fight"]["cancel_of"] = {"side": side, "nid": nid}
        st["fight"]["cancel_back"] = "n_cdef" if step == "n_catt" else "n_adm_before_open"
        st["step"], st["waiting"], st["pending"] = "n_cancel", [p for p in port.players() if p != player], {"cards": ["TM-062"]}
        return st
    if step == "n_losses":
        picks = data.get("picks") or []
        n = sum(int(p.get("n") or 0) for p in picks if p.get("cls"))
        if n != ctx["n"] or not E._within(ctx["avail"], picks):
            raise E.Refused(f"Choose {ctx['n']} squadron{'s' if ctx['n'] != 1 else ''} among yours there")
        _lose(port, st, ctx["side"], picks)
        st["waiting"], st["pending"] = [], None
        st = copy.deepcopy(port.gv()["tm_engagement"])
        return _apply_next_loss(port, st)
    if step == "n_retreat":
        dest = data.get("to")
        if dest not in (ctx.get("destinations") or []):
            raise E.Refused("Not a place to retreat to (16.2)")
        return _do_retreat(port, st, dest)
    raise E.Refused("Nothing to answer here")


def _avoid_out(port, st: dict) -> None:
    a = st["avoid"]
    gv = port.gv()
    powers = player_powers_at(gv, st["to"], a["player"])
    picks = picks_at(gv, st["to"], powers, a["player"])
    gv = E.relocate(gv, st["to"], a["to"], picks)
    st["ai"] += 1
    st["step"], st["waiting"], st["pending"] = "n_avoid", [], None
    port.save_gv(dict(gv, tm_engagement=st))


def _card(port, st: dict, player: str, nid: str, name: str, data: dict) -> dict:
    step = st["step"]
    if step == "n_rains":
        port.log("tm_naval_card", {"id": st["id"], "player": player, "card": name,
                                   "effect": "2 CP lost; no naval move this impulse"})
        return _end(port, st, "Torrential Rains: the naval move is prohibited (the ships stay)")
    if step == "n_fog_i":
        w = st.pop("iwait")
        st["fogged"] = True
        st["ci"] += 1
        port.log("tm_naval_card", {"id": st["id"], "player": player, "card": name,
                                   "effect": f"the interception from {mv.place_name(w['space'])} fails; no more interceptions into that zone"})
        st["step"], st["waiting"], st["pending"] = "n_intercept", [], None
        return st
    if step == "n_fog_a":
        port.log("tm_naval_card", {"id": st["id"], "player": player, "card": name, "effect": "the avoid battle succeeds"})
        _avoid_out(port, st)
        return copy.deepcopy(port.gv()["tm_engagement"])
    f = st["fight"]
    if step == "n_adm_before":
        side = "att" if "nasrid" in f["att_powers"] else "def"
        from . import kemal as KR
        gv = port.gv()
        kemal = KR.lend_admiralty(gv, port.turn(), st["to"])
        if kemal:
            port.save_gv(gv)
        f["extra"][side] += 4
        f["admiralty"] = True
        port.log("tm_naval_card", {"id": st["id"], "player": player, "card": name,
                                   "effect": "for the Nasrid: 4 more dice" + (", and Kemal Reis joins the combat (his Battle Rating, "
                                                                              "if he is the best leader there); he is lent to the "
                                                                              "Nasrid for the rest of the turn" if kemal else "")})
        st["step"], st["waiting"], st["pending"] = "n_roll", [], None
        return st
    if step == "n_after":
        side = data.get("side")
        if side not in ("att", "def"):
            raise E.Refused("Say which side Admiralty helps")
        dice = port.roll(5, "TM Admiralty: 5 more dice")
        add = sum(1 for x in dice if x >= 5)
        f["roll"][side]["hits"] += add
        port.log("tm_naval_card", {"id": st["id"], "player": player, "card": name,
                                   "effect": f"5 dice for the {'attacker' if side == 'att' else 'defender'}: {' '.join(map(str, dice))} → +{add}"})
        st["waiting"] = [p for p in st["waiting"] if p != player]
        st["step"], st["waiting"], st["pending"] = "n_result", [], None
        return st
    if step == "n_cancel":
        c = f.pop("cancel_of", {})
        if c.get("nid") in f["cards"].get(c.get("side"), []):
            f["cards"][c["side"]].remove(c["nid"])
        port.log("tm_naval_card", {"id": st["id"], "player": player, "card": name, "effect": f"cancels {CARD_NAME.get(c.get('nid'), '')}"})
        st["step"], st["waiting"], st["pending"] = f.pop("cancel_back", "n_cdef"), [], None
        return st
    return st


PORT_RETREATS = "tm_port_retreats"


def _port_dests(gv: dict, turn: int, sid: str, q: str) -> List[str]:
    return sorted(z for z in adjacent(gv, turn, sid, [q]) if C.kind(z) != "space"
                  and not any(_hostile(gv, x, [q]) for x in ships(gv, z)))


def port_changed_hands(gv: dict, turn: int, sid: str, new_power: str) -> Tuple[dict, List[dict]]:
    """12.2: a port taken with the Control Unfortified Space action: the naval units there
    not friendly to its new controller retreat at once to a Sea Zone next to it free of
    their enemies' ships (16.2 step 9), or are eliminated when there is none. With one
    such Sea Zone they go there; with several their owner chooses (the moderator's ruling
    of 17 Dec 2026), and they wait in tm_port_retreats. (gv, the retreats)."""
    out = []
    pend = [p for p in (gv.get(PORT_RETREATS) or []) if p.get("space") != sid]
    for q in sorted(ships(gv, sid)):
        if q == new_power or E.friendly(gv, q, new_power) or E.power_player(gv, q) == E.power_player(gv, new_power):
            continue
        pl = E.power_player(gv, q) or q
        dests = _port_dests(gv, turn, sid, q)
        picks = picks_at(gv, sid, [q], pl)
        what = E.describe(gv, sid, picks)
        if len(dests) > 1:
            pend.append({"space": sid, "power": q, "player": pl, "destinations": dests})
            out.append({"power": q, "player": pl, "what": what, "to": None, "eliminated": False,
                        "port": mv.place_name(sid), "choose": [mv.place_name(z) for z in dests]})
            continue
        dest = dests[0] if dests else None
        gv = E.relocate(gv, sid, dest or TURN_TRACK, picks)
        out.append({"power": q, "player": pl, "what": what, "to": mv.place_name(dest) if dest else None,
                    "eliminated": not dest, "port": mv.place_name(sid)})
    gv = dict(gv, **{PORT_RETREATS: pend}) if pend or gv.get(PORT_RETREATS) else gv
    return gv, out


def port_retreat(gv: dict, turn: int, sid: str, power: str, player: str, dest: str) -> Tuple[dict, dict]:
    """12.2: the owner of the naval units in a port taken from him chooses their Sea Zone.
    A Sea Zone that has since filled with enemy ships is no longer open; with none left
    open they are eliminated (16.2 step 9)."""
    pend = [p for p in (gv.get(PORT_RETREATS) or []) if p.get("space") == sid and (not power or p.get("power") == power)]
    if not pend:
        raise E.Refused("No naval units wait to leave that port")
    p = pend[0]
    if p["player"] != player:
        raise E.Refused("Not your naval units")
    dests = [z for z in p["destinations"] if z in _port_dests(gv, turn, sid, p["power"])]
    if dests and dest not in dests:
        raise E.Refused("Not a Sea Zone next to the port free of enemy naval units (12.2, 16.2 step 9)")
    to = dest if dests else None
    picks = picks_at(gv, sid, [p["power"]], player)
    what = E.describe(gv, sid, picks)
    gv = E.relocate(gv, sid, to or TURN_TRACK, picks)
    gv = dict(gv, **{PORT_RETREATS: [x for x in (gv.get(PORT_RETREATS) or []) if x is not p and x != p]})
    return gv, {"power": p["power"], "player": player, "what": what, "port": mv.place_name(sid),
                "to": mv.place_name(to) if to else None, "eliminated": not to}

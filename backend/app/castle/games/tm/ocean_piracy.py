"""TM: piracy on the Exploration Map, on the server (Phase 2, PR 6c;
docs/CASTLE_FASE2_DISENO.md section 14). The printed rulebook, 16.5.

A player's Nao in an Ocean Zone targets another player who owns a settlement
there (game_variables.colonies: its ocean and owner). It shares the engagement
slot, steps "x_...":

  1. Declare: refused without that Nao there or a settlement of the target in
     the zone, for France while at war with the North African Alliance, and over
     the piracy marker limits, shared with the main map (16.4, piracy.limits). A
     piracy marker of the player goes in the zone. Torrential Rains (the other
     players) prohibits it.
  2. The target's dice: 1 for each of its settlements there with a Fortress
     marker, 1 for each of its naval squadrons (escorts) in the zone, 2 as
     defender. 5-6 hit.
  3. Two hits or more remove the Nao, and with it its loot; one hit damages it, or
     removes it if it was damaged already. Like any other eliminated Nao it goes to the
     Turn Track and is back in the force pool next turn (17.4; the author's answer 6.2 of
     27 Dec 2026: 16.5's "from the game" is no exception).
  4. The Nao's dice: its Piracy (P) rating, plus 1 if it is damaged or the
     target has one settlement there, else 2.
  5. Each 5-6 is an award the TARGET chooses, of some benefit and divided as
     equally as possible (16.4): one of its squadrons in or next to the zone
     (to the Turn Track); a resource from one of its settlements there, drawn at
     random (chosen by the target if it rolled a fortress die), stored under the
     Nao; 1 VP (a Piracy VP marker, at most 6 from squadrons and Naos).
  6. The loot: an undamaged Nao carries two resources, a damaged one one; over
     that, the pirate chooses which to keep (5.2: also when a voyage damages it,
     cargo_check). Each Nao of the map has its own
     loot container (game_variables.tm_nao_loot = {nao: container}), given
     when it first takes loot.
  7. The pirate chooses whether the Nao returns home now: its resources to the
     Warehouse (revealed as in 18.8) and the Nao to the Turn Track.
"""
import copy
from typing import Dict, List, Optional

from ... import deck_engine as de
from . import engagement as E
from . import moves as mv
from . import naval as N
from . import piracy as P

AWARDS = ("ship", "resource", "vp")
AWARD_NAME = {"ship": "a naval squadron eliminated", "resource": "a resource from a settlement",
              "vp": "1 VP for piracy"}
LOOT_KEY = "tm_nao_loot"
LOST_KEY = "tm_naos_lost"       # in a game of before 27 Dec 2026: Naos kept out for good; back with the next turn


def _d():
    return de._tm_board_def()


def _raw_nao(nid: str) -> dict:
    return next((x for x in mv.raw().get("naos", []) if x.get("id") == nid), {}) or {}


def nao_marker(gv, nid: str) -> Optional[dict]:
    return next((m for m in E._ms(gv) if m.get("kind") == "nao" and m.get("id") == nid), None)


def nao_player(nid: str, gv=None) -> Optional[str]:
    """The Nao's player: its owner, or with gv the player who boarded it (TM-049)."""
    if gv is not None:
        from . import exploration as XP
        return XP.controller(gv, nid)
    return E.player_of(_raw_nao(nid).get("power"))


def is_ocean(pid: Optional[str]) -> bool:
    return str(pid or "").startswith("ocean_")


def ocean_neighbours(zone: str) -> List[str]:
    out = []
    for x in mv.raw().get("seaAdjacency", []):
        if zone in (x.get("a"), x.get("b")):
            o = x["b"] if x.get("a") == zone else x["a"]
            if is_ocean(o):
                out.append(o)
    return sorted(set(out))


def settlements(gv, zone: str, owner: str) -> List[str]:
    cols = gv.get("colonies") if isinstance(gv.get("colonies"), dict) else {}
    return sorted(n for n, c in cols.items() if isinstance(c, dict) and c.get("ocean") == zone and c.get("owner") == owner)


def _fortified(gv, colony: str) -> bool:
    return any(m.get("kind") == "status" and m.get("type") == "fortress" and m.get("space") == colony for m in E._ms(gv))


def _squadrons(gv, loc: str, player: str) -> int:
    return sum(e["S"] for q, e in N.ships(gv, loc).items() if E.power_player(gv, q) == player)      # his minor's too (21.3)


def requirements(gv, turn, zone: str, nid: str, player: str, target: str, event) -> List[dict]:
    m = nao_marker(gv, nid)
    out = [{"code": "nao", "ok": bool(m) and m.get("space") == zone and is_ocean(zone) and nao_player(nid, gv) == player,
            "refuse": True, "text": "a Nao of yours in that Ocean Zone (16.5)"},
           {"code": "target", "ok": target != player and bool(settlements(gv, zone, target)), "refuse": True,
            "text": "a settlement of another player in that Ocean Zone (16.5)"}]
    if player == "france":
        out.append({"code": "france", "ok": not E.at_war(gv, "france", "north_africa"), "refuse": True,
                    "text": "France may not pirate on the Exploration Map while at war with the North African Alliance (16.5)"})
    return out + P.limits(gv, turn, zone, player, event)


def defence_dice(gv, zone: str, target: str) -> Dict[str, int]:
    out = {"fortresses": sum(1 for c in settlements(gv, zone, target) if _fortified(gv, c)),
           "squadrons": _squadrons(gv, zone, target), "defender": 2}
    out["total"] = sum(out.values())
    return out


def nao_hits(damaged: bool, hits: int) -> str:
    """16.5 step 3: 'removed', 'damaged' or 'unharmed'."""
    if hits >= 2 or (hits == 1 and damaged):
        return "removed"
    return "damaged" if hits == 1 else "unharmed"


def piracy_cp(gv, player: str, target: str):
    """3 CP between Spain and Portugal under the Treaty of Tordesillas (20.4); else
    None, the action's own cost (16.5's 2, or a free one an event gave)."""
    from .alcacovas import tordesillas_in_force
    return 3 if tordesillas_in_force(gv) and {player, target} == {"spain", "portugal"} else None


def capacity(damaged: bool) -> int:
    return 1 if damaged else 2


# ── the cargo of a Nao, whatever becomes of it ───────────────────────────────

def cargo(port, gv: dict, nid: str, player: Optional[str]) -> List[int]:
    c = (gv.get(LOOT_KEY) or {}).get(nid)
    return port.loot_ids(player, int(c)) if c and player else []


def bring_home(port, nid: str, player: str, **more) -> int:
    """16.1 step 2, 16.5 step 7: the Nao is home with its loot: the resources to the Warehouse,
    revealed as in 18.8 (which may place units or VP), and the Nao to the Turn Track."""
    loot = dict(port.gv().get(LOOT_KEY) or {})
    c = loot.pop(nid, None)
    n = port.loot_home(player, int(c)) if c else 0
    gv = port.gv()
    ms = E._ms(gv)
    for x in ms:
        if x.get("kind") == "nao" and x.get("id") == nid:
            x["space"] = N.TURN_TRACK
    port.save_gv(dict(gv, tm_markers=ms, **{LOOT_KEY: loot}, **more))
    return n


def lose_loot(port, before: Optional[dict] = None) -> int:
    """The cargo of every Nao no longer in play (sunk, dismantled, removed) is discarded with it: the
    next Nao drawn with its number does not find it aboard. before: the game before the Naos left, to
    know who sailed them (TM-049). How many resources were lost."""
    gv = port.gv()
    loot = dict(gv.get(LOOT_KEY) or {})
    gone = [n for n in loot if (nao_marker(gv, n) or {}).get("space") in (None, N.TURN_TRACK)]
    if not gone:
        return 0
    boxes = [(n, nao_player(n, before or gv), loot.pop(n)) for n in gone]
    kept = {(nao_player(n, gv), int(c)) for n, c in loot.items()}
    ids = [i for _n, player, c in boxes if player and (player, int(c)) not in kept for i in port.loot_ids(player, int(c))]
    port.discard_loot(ids)
    port.save_gv(dict(port.gv(), **{LOOT_KEY: loot}))
    return len(ids)


def new_turn(port) -> None:
    """Before the Turn Track is emptied: no cargo waits for a Nao that is gone (lose_loot; the saved games
    had some), and the Naos that piracy had removed for good are back in the force pool (LOST_KEY)."""
    lose_loot(port)
    gv = port.gv()
    if gv.get(LOST_KEY):
        port.save_gv({k: v for k, v in gv.items() if k != LOST_KEY})


def _overloaded(port, gv: dict, player: str) -> Optional[tuple]:
    """(Nao, its resources, how many it may keep) of a Nao of the player over its capacity (5.2)."""
    for n in sorted(gv.get(LOOT_KEY) or {}):
        m = nao_marker(gv, n)
        if m and m.get("space") != N.TURN_TRACK and nao_player(n, gv) == player:
            ids, cap = cargo(port, gv, n, player), capacity(bool(m.get("damaged")))
            if len(ids) > cap:
                return n, ids, cap
    return None


def cargo_check(port, player: str) -> Optional[dict]:
    """5.2: a Nao damaged on a voyage with two resources aboard keeps one, its player's choice."""
    gv = port.gv()
    over = None if E.state(gv) else _overloaded(port, gv, player)
    if not over:
        return None
    nid, ids, cap = over
    zone = nao_marker(gv, nid).get("space")
    st = {"id": int(((gv.get("tm_engagement") or {}).get("id") or 0)) + 1, "kind": "nao_cargo", "turn": port.turn(),
          "mover": player, "nao": nid, "from": zone, "to": zone, "warnings": [], "step": "x_keep", "waiting": [player],
          "pending": {"ask": "x_keep", "keep": cap, "ids": ids}}
    port.save_gv(dict(gv, tm_engagement=st))
    return st


# ── the sequence ─────────────────────────────────────────────────────────────

def start(port, nid: str, target: str, player: str, event=False) -> dict:
    gv = port.gv()
    if E.state(gv):
        raise E.Refused(E.busy_text(E.state(gv)))
    m = nao_marker(gv, nid)
    zone = (m or {}).get("space")
    reqs = requirements(gv, port.turn(), zone, nid, player, target, event)
    hard = [r for r in reqs if not r["ok"] and r["refuse"]]
    if hard:
        raise E.Refused("; ".join(r["text"] for r in hard))
    warn = [r["text"] for r in reqs if not r["ok"]]
    st = {"id": int(((gv.get("tm_engagement") or {}).get("id") or 0)) + 1, "kind": "ocean_piracy", "turn": port.turn(),
          "mover": player, "target": target, "target_player": target, "nao": nid, "from": zone, "to": zone,
          "event": bool(event), "warnings": warn,
          "step": "x_rains", "waiting": [p for p in port.players() if p != player], "pending": {"cards": ["TM-059"]}}
    if not event:
        gv = copy.deepcopy(gv)
        gv["tm_markers"] = E._ms(gv) + [{"kind": "piece", "type": P.MARKER[player], "space": zone}]
    elif event != P.BY_HAND:
        gv = P.note_event_zone(gv, port.turn(), player, zone)
    port.save_gv(dict(gv, tm_engagement=st))
    port.log("tm_ocean_piracy_start", {"id": st["id"], "player": player, "target": target, "zone": mv.place_name(zone),
                                       "nao": mv.item_name({"kind": "nao", "id": nid}), "warnings": warn, "event": bool(event)})
    return E._advance(port)


def _end(port, st, result: str) -> dict:
    st["step"], st["waiting"], st["pending"] = "done", [], None
    port.log("tm_engage_end", {"id": st["id"], "result": result})
    return st


def advance(port, st: dict) -> dict:
    if st["step"] == "x_roll":
        return _roll(port, st)
    if st["step"] == "x_store":
        return _store_check(port, st)
    if st["step"] == "x_home_open":
        st["step"], st["waiting"] = "x_home", [st["mover"]]
        st["pending"] = {"ask": "x_home"}
        from . import exploration as XP
        if st["nao"] in XP.SPECIAL_NAOS:              # 16.7: no other way back into play (the owner's ruling of 28 Dec 2026)
            st["pending"]["gone"] = XP.nao_name(st["nao"])
        return st
    raise RuntimeError(f"ocean piracy: unknown step {st['step']}")


def window_closed(port, st: dict) -> dict:
    st["waiting"], st["pending"] = [], None
    st["step"] = "x_roll"
    return st


def container_of(port, gv: dict, nid: str, player: str) -> Optional[int]:
    """The Nao's loot container: its own, or the lowest free one (given now)."""
    loot = dict(gv.get(LOOT_KEY) or {})
    if loot.get(nid):
        return int(loot[nid])
    taken = {int(c) for n, c in loot.items() if nao_player(n, gv) == player and nao_marker(gv, n)}
    for c in range(1, port.loot_containers(player) + 1):
        if c not in taken and not port.loot_ids(player, c):
            return c
    return None


def _roll(port, st: dict) -> dict:
    gv = port.gv()
    zone, nid, target, player = st["to"], st["nao"], st["target"], st["mover"]
    m = nao_marker(gv, nid)
    damaged = bool(m.get("damaged"))
    dd = defence_dice(gv, zone, target)
    d = port.roll(dd["total"], "TM 16.5 piracy: the target's dice against the Nao")
    hits = sum(1 for x in d if x >= 5)
    fate = nao_hits(damaged, hits)
    port.log("tm_ocean_piracy_defence", {"id": st["id"], "target": target, "dice": d, "hits": hits, "from": dd, "nao": fate})
    if fate == "removed":
        loot = dict(gv.get(LOOT_KEY) or {})
        c = loot.pop(nid, None)
        if c:
            port.discard_loot(port.loot_ids(player, int(c)))
        gone = {k: v for k, v in m.items() if k not in ("damaged", "boarded")}
        gv = dict(gv, tm_markers=[dict(gone, space="turn_track") if x.get("kind") == "nao" and x.get("id") == nid else x for x in E._ms(gv)],
                  **{LOOT_KEY: loot})
        port.save_gv(dict(gv, tm_engagement=st))
        return _end(port, st, "the Nao is sunk" + (" with its loot" if c else ""))
    if fate == "damaged":
        ms = E._ms(gv)
        for x in ms:
            if x.get("kind") == "nao" and x.get("id") == nid:
                x["damaged"] = True
        gv = dict(gv, tm_markers=ms)
        damaged = True
        port.save_gv(dict(gv, tm_engagement=st))
    cols = settlements(gv, zone, target)
    n = int(_raw_nao(nid).get("piracy") or 0) + (1 if damaged or len(cols) == 1 else 2)
    p = port.roll(n, "TM 16.5 piracy dice")
    phits = sum(1 for x in p if x >= 5)
    st["roll"] = {"dice": p, "hits": phits}
    st["chooses_resource"] = dd["fortresses"] > 0
    port.log("tm_ocean_piracy_roll", {"id": st["id"], "player": player, "dice": p, "hits": phits,
                                      "rating": int(_raw_nao(nid).get("piracy") or 0), "damaged": damaged})
    if not phits:
        st["step"] = "x_store"                    # nothing gained, but the Nao may be damaged now (5.2)
        return st
    caps = caps_now(port, gv, zone, player, target)
    k = min(phits, sum(caps.values()))
    if not k:
        st["step"] = "x_store"
        return st
    valid = [a for a in AWARDS if caps[a] > 0]
    if (len(valid) == 1 and not (valid == ["resource"] and st["chooses_resource"])) or target not in port.players():
        return _award(port, st, _even(caps, k), None, None)
    st["step"], st["waiting"] = "x_awards", [target]
    st["pending"] = {"ask": "x_awards", "n": k, "caps": caps, "ships": _ship_avail(gv, zone, target),
                     "colonies": [c for c in cols if (gv.get("colonies") or {}).get(c, {}).get("resource_id")]
                     if st["chooses_resource"] else []}
    return st


def _even(caps: Dict[str, int], n: int) -> Dict[str, int]:
    out = {a: 0 for a in AWARDS}
    while n > 0:
        for a in AWARDS:
            if n and out[a] < caps.get(a, 0):
                out[a] += 1
                n -= 1
    return out


def caps_now(port, gv, zone, player, target) -> Dict[str, int]:
    ships = sum(_squadrons(gv, loc, target) for loc in [zone] + ocean_neighbours(zone))
    res = sum(1 for c in settlements(gv, zone, target) if (gv.get("colonies") or {}).get(c, {}).get("resource_id"))
    tv = gv.get("tm_vp") if isinstance(gv.get("tm_vp"), dict) else {}
    have = sum(1 for x in ((tv.get("store") or {}).get(player) or []) if isinstance(x, dict) and x.get("type") == P.VP_MARKER[player])
    return {"ship": ships, "resource": res, "vp": max(0, P.MARKER_CAP - have)}


def _ship_avail(gv, zone, target) -> list:
    out = []
    for loc in [zone] + ocean_neighbours(zone):
        for p in N.picks_at(gv, loc, [q for q in N.ships(gv, loc) if E.power_player(gv, q) == target], ""):
            if p.get("cls") and mv.cls_parts(p["cls"])[2] == "S":
                out.append({"space": loc, "cls": p["cls"], "n": p["n"]})
    return out


def fair(choice: Dict[str, int], caps: Dict[str, int], hits: int) -> Optional[str]:
    if sum(choice.values()) != min(hits, sum(caps.values())):
        return f"Give {min(hits, sum(caps.values()))} award{'s' if hits != 1 else ''}"
    for a, n in choice.items():
        if n < 0 or n > caps.get(a, 0):
            return f"{AWARD_NAME.get(a, a)}: at most {caps.get(a, 0)}"
    for a, n in choice.items():
        for b, cap in caps.items():
            if b != a and n > choice.get(b, 0) + 1 and choice.get(b, 0) < cap:
                return f"divide the hits as equally as possible: give {AWARD_NAME[b]} before {AWARD_NAME[a]} again"
    return None


def _award(port, st: dict, choice: Dict[str, int], ships: Optional[list], colonies: Optional[list]) -> dict:
    gv = port.gv()
    zone, player, target, nid = st["to"], st["mover"], st["target"], st["nao"]
    done = []
    if choice.get("ship"):
        if ships is None:
            left, ships = choice["ship"], []
            for x in _ship_avail(gv, zone, target):
                k = min(left, x["n"])
                if k:
                    ships.append(dict(x, n=k))
                    left -= k
        for x in ships:
            if int(x.get("n") or 0):
                gv = E.relocate(gv, x["space"], N.TURN_TRACK, [{"cls": x["cls"], "n": int(x["n"])}])
                done.append(f"{mv.cls_short(x['cls'], int(x['n']))} in {mv.place_name(x['space'])} to the Turn Track")
    if choice.get("vp"):
        tv = copy.deepcopy(gv.get("tm_vp")) if isinstance(gv.get("tm_vp"), dict) else None
        if tv is None:
            from ...tm_vp import VP_START_STORE
            tv = {"store": copy.deepcopy(VP_START_STORE), "corsairs": 0}
        store = tv.setdefault("store", {})
        store[player] = list(store.get(player) or []) + [
            {"type": P.VP_MARKER[player], "label": "Piracy (16.5)", "vp": 1} for _ in range(choice["vp"])]
        gv = dict(gv, tm_vp=tv)
        done.append(f"{choice['vp']} Piracy VP marker{'s' if choice['vp'] != 1 else ''}")
    port.save_gv(dict(gv, tm_engagement=st))
    if choice.get("resource"):
        gv = port.gv()
        c = container_of(port, gv, nid, player)
        if c is None:
            done.append("no free loot box for the Nao: the resources stay (by hand)")
        else:
            loot = dict(gv.get(LOOT_KEY) or {})
            loot[nid] = c
            port.save_gv(dict(gv, **{LOOT_KEY: loot}, tm_engagement=st))
            with_res = lambda: [x for x in settlements(port.gv(), zone, target)
                                if (port.gv().get("colonies") or {}).get(x, {}).get("resource_id")]
            picked = list(colonies or [])
            for _ in range(choice["resource"]):
                avail = with_res()
                if not avail:
                    break
                col = next((x for x in picked if x in avail), None)
                if col:
                    picked.remove(col)
                else:
                    col = port.choose(avail, f"TM 16.5 piracy: a resource from {target}'s settlements")
                port.colony_to_loot(col, player, c)
                done.append(f"a resource from {mv.place_name(col)} under the Nao")
    port.log("tm_ocean_piracy_awards", {"id": st["id"], "player": player, "target": target, "awards": done})
    st = copy.deepcopy(port.gv()["tm_engagement"])
    st["step"], st["waiting"], st["pending"] = "x_store", [], None
    return st


def _store_check(port, st: dict) -> dict:
    """16.5 step 6: over its capacity, the pirate chooses what the Nao keeps."""
    gv = port.gv()
    nid, player = st["nao"], st["mover"]
    c = (gv.get(LOOT_KEY) or {}).get(nid)
    m = nao_marker(gv, nid)
    ids = port.loot_ids(player, int(c)) if c else []
    cap = capacity(bool((m or {}).get("damaged")))
    if len(ids) > cap:
        st["step"], st["waiting"] = "x_keep", [player]
        st["pending"] = {"ask": "x_keep", "keep": cap, "ids": ids}
        return st
    st["step"] = "x_home_open"
    return st


def answer(port, st: dict, player: str, action: str, data: dict) -> dict:
    step, ctx = st["step"], st.get("pending") or {}
    if step == "x_rains":
        if action == "pass":
            st["waiting"] = [p for p in st["waiting"] if p != player]
            if not st["waiting"]:
                st = window_closed(port, st)
            return st
        if action != "card" or not port.holds(player, "TM-059"):
            raise E.Refused("Torrential Rains is not in your hand")
        name = port.play_out(player, "TM-059")
        port.log("tm_naval_card", {"id": st["id"], "player": player, "card": name, "effect": "2 CP lost; no piracy this impulse"})
        E.rained(port, st)
        return _end(port, st, "Torrential Rains: the piracy is prohibited")
    if step == "x_awards":
        if action != "awards":
            raise E.Refused("Choose the awards")
        choice = {a: int((data.get("choice") or {}).get(a) or 0) for a in AWARDS}
        why = fair(choice, ctx["caps"], ctx["n"])
        if why:
            raise E.Refused(why)
        ships = data.get("ships") or []
        if choice["ship"]:
            if not P.among(ctx["ships"], ships, choice["ship"]):
                raise E.Refused(f"Choose {choice['ship']} squadron{'s' if choice['ship'] != 1 else ''} among yours there")
        colonies = data.get("colonies") or []
        if choice["resource"] and ctx.get("colonies"):
            if len(colonies) != choice["resource"] or any(c not in ctx["colonies"] for c in colonies) \
                    or len(set(colonies)) != len(colonies):
                raise E.Refused(f"Choose the {choice['resource']} settlement{'s' if choice['resource'] != 1 else ''} the resources come from")
        return _award(port, st, choice, ships, colonies)
    if step == "x_keep":
        keep = [int(x) for x in (data.get("keep") or [])]
        if action != "keep" or len(keep) != ctx["keep"] or any(k not in ctx["ids"] for k in keep) or len(set(keep)) != len(keep):
            raise E.Refused(f"Choose the {ctx['keep']} resource{'s' if ctx['keep'] != 1 else ''} the Nao keeps")
        gone = [i for i in ctx["ids"] if i not in keep]
        port.discard_loot(gone)
        port.log("tm_ocean_piracy_keep", {"id": st["id"], "player": player, "discarded": len(gone)})
        if st["kind"] == "nao_cargo":             # no piracy: the end, or the next Nao of the same voyage
            # or another player's: in the Winter several fleets are placed at once
            for q in [player] + [p for p in port.players() if p != player]:
                over = _overloaded(port, port.gv(), q)
                if over:
                    zone = nao_marker(port.gv(), over[0]).get("space")
                    st.update(nao=over[0], mover=q, waiting=[q], to=zone, pending={"ask": "x_keep", "keep": over[2], "ids": over[1]},
                              **{"from": zone})
                    return st
            return _end(port, st, "the damaged Nao carries one resource")
        st["step"], st["waiting"], st["pending"] = "x_home_open", [], None
        return st
    if step == "x_home":
        if action not in ("home", "stay"):
            raise E.Refused("Return home, or stay")
        if action == "stay":
            return _end(port, st, "the Nao stays in the Ocean Zone")
        gone = bool(ctx.get("gone"))
        n = bring_home(port, st["nao"], player, tm_engagement=st)
        port.log("tm_ocean_piracy_home", {"id": st["id"], "player": player, "resources": n, **({"gone": True} if gone else {})})
        return _end(port, st, "the Nao returns home")
    raise E.Refused("Nothing to answer here")

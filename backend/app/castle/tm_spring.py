"""TM Spring Phase, after the Headline Event Segment (10).

Naval Escort Segment: each power with an explored Ocean Zone may move one
naval squadron from a home port on the Main Map to an Ocean Zone it has
explored, or bring one back from an Ocean Zone to a home port.

Troop Deployment Segment: each major power with a home key under its control
may move one formation from one of its home keys to a friendly-controlled
space, free of CP, along a path of friendly spaces with no unrest, plague,
pass or units of a non-friendly power, crossing at most one Sea Zone (port to
port, five units at most, not blocked by squadrons of another power), the
formation no bigger than its leaders allow.

Both segments go one player after another in impulse order; the Action Phase
waits for them. A player may move by hand instead ("a card allows it": War
Preparations, The Rise of France, Crown of Aragon) or skip.
State: game_variables.tm_spring, created when the Headlines end.
"""
from collections import deque
from typing import Optional

from sqlalchemy.orm import Session

from . import models
from . import deck_engine as de
from . import tm_diplomacy as dip

ORDER = ("muslim", "portugal", "spain", "france")
EXPLORER = {"muslim": "north_africa", "portugal": "portugal", "spain": "spain", "france": "france"}
NAV_POWERS = {"muslim": ("north_africa", "nasrid"), "portugal": ("portugal",), "spain": ("spain",), "france": ("france",)}
NAMES = {"castile": "Castile", "aragon": "Aragon", "portugal": "Portugal", "france": "France",
         "north_africa": "North Africa", "nasrid": "Nasrids"}
_DIP = {"castile": "spain", "aragon": "spain"}       # the Diplomacy Chart has one Spain


def deploy_powers(game, player: str) -> list:
    gv = game.game_variables or {}
    return {"muslim": ["north_africa"] + ([] if gv.get("nasrids_surrender") else ["nasrid"]),
            "portugal": ["portugal"], "spain": ["castile", "aragon"], "france": ["france"]}[player]


def _d():
    return de._tm_board_def()


def _ms(game):
    return dip._markers(game)


def _upower(m):
    if m.get("kind") == "unit":
        return (_d()["catalog"].get(m.get("ctype")) or {}).get("power")
    if m.get("kind") == "leader":
        return (_d()["leaders"].get(m.get("id")) or {}).get("power")
    return None


def _is_land_unit(m):
    c = _d()["catalog"].get(m.get("ctype")) or {}
    return m.get("kind") == "unit" and c.get("unit") not in ("ns", None)


def _is_squadron(m):
    return m.get("kind") == "unit" and (_d()["catalog"].get(m.get("ctype")) or {}).get("unit") == "ns"


def _player_of(power):
    if power in ("castile", "aragon", "spain"):
        return "spain"
    return (_d()["powers"].get(power) or {}).get("player")


def _friendly(game, me_power: str, other: Optional[str]) -> bool:
    if not other:
        return False
    me = _player_of(me_power)
    if _player_of(other) == me:
        return True
    a, b = _DIP.get(me_power, me_power), _DIP.get(other, other)
    if b in dip.MINORS:
        ctrl = dip._minors(game)[b].get("control")
        return bool(ctrl) and _player_of(ctrl) == me
    if a in dip.MAJORS and b in dip.MAJORS:
        return dip.relation(game, a, b) == "allied"
    return False


def _at_war(game, me_power, other) -> bool:
    a, b = _DIP.get(me_power, me_power), _DIP.get(other, other)
    if a in dip.MAJORS and (b in dip.MAJORS or b in dip.MINORS):
        return dip.relation(game, a, b) == "war"
    return False


# ── Troop Deployment: what may go where ─────────────────────────────────────

def home_keys_with_troops(game, power: str) -> list:
    d = _d()
    b = de._TmBoard(game, game.current_turn or 1)
    ms = _ms(game)
    out = []
    for sid, sp in d["spaces"].items():
        if sp.get("type") != "key" or power not in (sp.get("home"), sp.get("home2")) or not b.in_play(sid):
            continue
        if b.controller(sid) != power:
            continue
        here = [m for m in ms if m.get("space") == sid and (_is_land_unit(m) or m.get("kind") == "leader")
                and (_upower(m) == power or (_is_land_unit(m) and _upower(m) in dip.MINORS and _friendly(game, power, _upower(m))))]
        if any(_is_land_unit(m) for m in here) or any(m.get("kind") == "leader" for m in here):
            out.append(sid)
    return out


def formation_limit(leaders: list, units: list) -> tuple:
    """(max land units, cavalry bonus) per 5.0."""
    d = _d()
    cmds = sorted((int((d["leaders"].get(l.get("id")) or {}).get("command") or 0) for l in leaders), reverse=True)
    if not cmds:
        return 4, 0
    return (cmds[0] if len(cmds) == 1 else cmds[0] + cmds[1]), 1


def _count(units):
    d = _d()
    n = cav = 0
    for m in units:
        c = d["catalog"].get(m.get("ctype")) or {}
        if c.get("unit") == "art":
            continue
        v = int(m.get("v") or 1)
        n += v
        if c.get("unit") == "cav":
            cav += v
    return n, cav


def destinations(game, power: str, origin: str, n_units: int) -> dict:
    """Every legal destination from origin: {space: 'land'|'sea'}."""
    d = _d()
    b = de._TmBoard(game, game.current_turn or 1)
    ms = _ms(game)
    blocked = {m.get("space") for m in ms if m.get("kind") == "status" and m.get("type") in ("unrest", "plague")}
    units_at = {}
    for m in ms:
        if m.get("kind") in ("unit", "leader") and m.get("space") in d["spaces"]:
            units_at.setdefault(m["space"], set()).add(_upower(m))
    adj = {}
    for a, c, kind in d["edges"]:
        if kind == "pass":
            continue
        adj.setdefault(a, set()).add(c)
        adj.setdefault(c, set()).add(a)

    def ok_space(sid):
        if sid in blocked or not b.in_play(sid):
            return False
        if not _friendly(game, power, b.controller(sid)):
            return False
        return all(_friendly(game, power, p) for p in units_at.get(sid, set()) if p)

    def sea_open(z):
        ports = [sid for sid, sp in d["spaces"].items() if z in (sp.get("ports") or [])]
        own = any(_is_squadron(m) and _friendly(game, power, _upower(m)) and _player_of(_upower(m)) == _player_of(power)
                  and (m.get("space") == z or m.get("space") in ports) for m in ms)
        for m in ms:
            if not (_is_squadron(m) and m.get("space") in ports):
                continue
            q = _upower(m)
            if _player_of(q) == _player_of(power) or q not in ("north_africa", "nasrid", "portugal", "spain", "france", "castile", "aragon"):
                continue
            lent = any(x.get("kind") == "piece" and x.get("type") == f"loan_{_DIP.get(power, power)}" and x.get("space") == m.get("space") for x in ms)
            if lent:
                continue
            if _at_war(game, power, q) or not own:
                return False
        return True

    out = {}
    seen = {(origin, False)}
    dq = deque([(origin, False)])
    while dq:
        s, used = dq.popleft()
        nxt = [(t, used) for t in adj.get(s, ())]
        if not used and n_units <= 5:
            for z in (d["spaces"].get(s) or {}).get("ports") or []:
                if not sea_open(z):
                    continue
                for sid, sp in d["spaces"].items():
                    if sid != s and z in (sp.get("ports") or []):
                        nxt.append((sid, True))
        for t, u in nxt:
            if (t, u) in seen or not ok_space(t):
                continue
            seen.add((t, u))
            if t != origin:
                prev = out.get(t)
                out[t] = "land" if (prev == "land" or not u) else "sea"
            dq.append((t, u))
    out.pop(origin, None)
    # the destination may not hold enemy units (ok_space already demands friendly ones)
    return out


# ── Naval Escort: what may go where ─────────────────────────────────────────

def explored_oceans(game, player: str) -> list:
    pw = EXPLORER[player]
    return sorted({m.get("space") for m in _ms(game) if m.get("kind") == "control" and m.get("power") == pw
                   and str(m.get("space") or "").startswith("ocean_")})


def naval_options(game, player: str) -> dict:
    d = _d()
    b = de._TmBoard(game, game.current_turn or 1)
    ms = _ms(game)
    oceans = explored_oceans(game, player)
    if not oceans:
        return {"oceans": [], "out": [], "back": [], "ports": []}
    powers = NAV_POWERS[player]
    homeports = [sid for sid, sp in d["spaces"].items() if sp.get("ports") and b.in_play(sid)
                 and any(p in (sp.get("home"), sp.get("home2")) or (p == "spain" and (sp.get("home") in ("castile", "aragon") or sp.get("home2") in ("castile", "aragon")))
                         for p in powers)
                 and _player_of(b.controller(sid)) == player]
    sq = [m for m in ms if _is_squadron(m) and _upower(m) in powers]
    out = sorted({m["space"] for m in sq if m.get("space") in homeports})
    back = sorted({m["space"] for m in sq if str(m.get("space") or "").startswith("ocean_")})
    return {"oceans": oceans, "out": out, "back": back, "ports": homeports}


# ── state ───────────────────────────────────────────────────────────────────

def start(db: Session, game, uid=None, uname="system"):
    """Called when the Headlines end."""
    if game.game_type_code != "tm":
        return
    st = {"turn": game.current_turn or 1, "stage": "naval", "idx": 0,
          "order": [f for f in ORDER if de._tm_res_player(game, f)], "done": {}}
    _save(db, game, st)
    de._log(db, game.id, st["turn"], uid, uname, "tm_spring_started", {"turn": st["turn"]})
    _advance(db, game, st, uid, uname)


def state(game) -> Optional[dict]:
    st = (game.game_variables or {}).get("tm_spring")
    if isinstance(st, dict) and st.get("turn") == (game.current_turn or 1):
        return st
    return None


def active(game) -> bool:
    st = state(game)
    return bool(st and st.get("stage") != "done")


def _save(db, game, st):
    gv = dict(game.game_variables or {})
    gv["tm_spring"] = st
    de._tm_save_gv(db, game, gv)


def _pending(game, st, player):
    if st["stage"] == "naval":
        o = naval_options(game, player)
        return [] if (not o["oceans"] or not (o["out"] or o["back"]) or st["done"].get(f"naval:{player}")) else ["naval"]
    if st["stage"] == "troops":
        return [p for p in deploy_powers(game, player)
                if not st["done"].get(f"troops:{p}") and home_keys_with_troops(game, p)]
    return []


def _advance(db, game, st, uid, uname):
    turn = st["turn"]
    while st["stage"] in ("naval", "troops"):
        while st["idx"] < len(st["order"]) and not _pending(game, st, st["order"][st["idx"]]):
            st["idx"] += 1
        if st["idx"] < len(st["order"]):
            break
        if st["stage"] == "naval":
            st["stage"], st["idx"] = "troops", 0
            de._log(db, game.id, turn, uid, uname, "tm_spring_troops", {"turn": turn})
        else:
            st["stage"] = "done"
            de._log(db, game.id, turn, uid, uname, "tm_spring_done", {"turn": turn})
    _save(db, game, st)


def _current(st):
    return st["order"][st["idx"]] if st.get("stage") in ("naval", "troops") and st["idx"] < len(st["order"]) else None


def naval_move(db: Session, game, player: str, frm: Optional[str], to: Optional[str], uid=None, uname="") -> dict:
    st = state(game)
    if not st or st["stage"] != "naval" or _current(st) != player:
        raise ValueError("Not your Naval Escort now")
    turn = game.current_turn or 1
    d = _d()
    if frm:
        o = naval_options(game, player)
        if frm in o["out"]:
            if to not in o["oceans"]:
                raise ValueError("Send it to an Ocean Zone you have explored")
        elif frm in o["back"]:
            if to not in o["ports"]:
                raise ValueError("Bring it back to one of your home ports")
        else:
            raise ValueError("No squadron of yours there")
        gv = dict(game.game_variables or {})
        ms = [m for m in (gv.get("tm_markers") or []) if isinstance(m, dict)]
        m = next(m for m in ms if _is_squadron(m) and m.get("space") == frm and _upower(m) in NAV_POWERS[player])
        if int(m.get("v") or 1) > 1:
            m["v"] = int(m["v"]) - 1
            ms.append(dict(m, v=1, space=to))
        else:
            m["space"] = to
        gv["tm_markers"] = ms
        de._tm_save_gv(db, game, gv)
        nm = lambda s: (d["spaces"].get(s) or {}).get("name") or s.replace("ocean_", "Ocean Zone ")
        de._log(db, game.id, turn, uid, uname, "tm_naval_escort", {"faction": player, "from": nm(frm), "to": nm(to)})
    else:
        de._log(db, game.id, turn, uid, uname, "tm_naval_escort", {"faction": player, "skip": True})
    st = state(game)
    st["done"][f"naval:{player}"] = True
    _advance(db, game, st, uid, uname)
    return st


def deploy(db: Session, game, player: str, power: str, origin: Optional[str], picks: list, dest: Optional[str],
           by_hand: bool = False, uid=None, uname="") -> dict:
    """picks: indexes of the markers at origin (as listed by view)."""
    st = state(game)
    if not st or st["stage"] != "troops" or _current(st) != player:
        raise ValueError("Not your Spring Deployment now")
    if power not in deploy_powers(game, player) or st["done"].get(f"troops:{power}"):
        raise ValueError("That power has deployed already")
    turn = game.current_turn or 1
    d = _d()
    nm = lambda s: (d["spaces"].get(s) or {}).get("name", s)
    if origin and not by_hand:
        if origin not in home_keys_with_troops(game, power):
            raise ValueError("Start from a home key of that power with troops")
        cands = _formation_candidates(game, power, origin)
        chosen = [cands[i] for i in sorted(set(picks or [])) if 0 <= i < len(cands)]
        if not chosen:
            raise ValueError("Pick the units and leaders that move")
        leaders = [m for m in chosen if m.get("kind") == "leader"]
        units = [m for m in chosen if m.get("kind") == "unit"]
        n, cav = _count(units)
        lim, bonus = formation_limit(leaders, units)
        if n > lim + (bonus if cav else 0):
            raise ValueError(f"Too many units: {n} (the leaders allow {lim}{' plus one cavalry' if bonus else ''})")
        dests = destinations(game, power, origin, n)
        if dest not in dests:
            raise ValueError(f"{nm(dest)} cannot be reached from {nm(origin)}")
        gv = dict(game.game_variables or {})
        ms = [m for m in (gv.get("tm_markers") or []) if isinstance(m, dict)]
        ids = {id(m) for m in chosen}
        keyset = [(m.get("kind"), m.get("ctype"), m.get("id"), m.get("v"), m.get("face")) for m in chosen]
        moved = 0
        for m in ms:
            k = (m.get("kind"), m.get("ctype"), m.get("id"), m.get("v"), m.get("face"))
            if m.get("space") == origin and k in keyset:
                keyset.remove(k)
                m["space"] = dest
                moved += 1
        gv["tm_markers"] = ms
        de._tm_save_gv(db, game, gv)
        de._log(db, game.id, turn, uid, uname, "tm_spring_deploy", {
            "faction": player, "power": NAMES.get(power, power), "from": nm(origin), "to": nm(dest),
            "units": n, "leaders": [(d["leaders"].get(l.get("id")) or {}).get("name", l.get("id")) for l in leaders],
            "by_sea": dests.get(dest) == "sea"})
    else:
        de._log(db, game.id, turn, uid, uname, "tm_spring_deploy", {
            "faction": player, "power": NAMES.get(power, power), "skip": not by_hand, "by_hand": by_hand})
    st = state(game)
    st["done"][f"troops:{power}"] = True
    _advance(db, game, st, uid, uname)
    return st


def _formation_candidates(game, power, origin) -> list:
    ms = _ms(game)
    return [m for m in ms if m.get("space") == origin and (
        (m.get("kind") == "leader" and _upower(m) == power)
        or (_is_land_unit(m) and (_upower(m) == power or (_upower(m) in dip.MINORS and _friendly(game, power, _upower(m))))))]


def skip_all(db: Session, game, uid=None, uname="") -> dict:
    st = state(game) or {"turn": game.current_turn or 1, "order": [], "idx": 0, "done": {}}
    st["stage"] = "done"
    _save(db, game, st)
    de._log(db, game.id, st["turn"], uid, uname, "tm_spring_done", {"turn": st["turn"], "by_hand": True})
    return st


def view(db: Session, game, me: Optional[str]) -> Optional[dict]:
    st = state(game)
    if not st:
        return None
    d = _d()
    nm = lambda s: (d["spaces"].get(s) or {}).get("name") or s.replace("ocean_", "Ocean Zone ")
    cur = _current(st)
    out = {"turn": st["turn"], "stage": st["stage"], "order": st["order"], "current": cur,
           "done": st["done"], "names": NAMES}
    if me and me == cur and st["stage"] == "naval":
        o = naval_options(game, me)
        out["naval"] = {k: [{"id": s, "name": nm(s)} for s in v] for k, v in o.items()}
    if me and me == cur and st["stage"] == "troops":
        rows = []
        for p in deploy_powers(game, me):
            if st["done"].get(f"troops:{p}"):
                continue
            keys = []
            for k in home_keys_with_troops(game, p):
                cands = _formation_candidates(game, p, k)
                items = []
                for i, m in enumerate(cands):
                    if m.get("kind") == "leader":
                        L = d["leaders"].get(m.get("id")) or {}
                        items.append({"i": i, "label": f"{L.get('name', m.get('id'))} (leader, command {L.get('command')})", "leader": True})
                    else:
                        c = d["catalog"].get(m.get("ctype")) or {}
                        kind = {"inf": "regular" if m.get("face") != "M" else "militia", "cav": "cavalry", "art": "artillery"}.get(c.get("unit"), c.get("unit"))
                        items.append({"i": i, "label": f"{int(m.get('v') or 1)} {kind} ({NAMES.get(c.get('power'), c.get('power'))})",
                                      "n": int(m.get("v") or 1), "cav": c.get("unit") == "cav"})
                n_all, _cav = _count([m for m in cands if m.get("kind") == "unit"])
                dests = destinations(game, p, k, 1)
                dests5 = destinations(game, p, k, 6)
                keys.append({"id": k, "name": nm(k), "items": items,
                             "dests": [{"id": s, "name": nm(s), "sea": how == "sea"} for s, how in sorted(dests.items(), key=lambda x: nm(x[0]))],
                             "land_only": sorted(dests5)})
            rows.append({"power": p, "name": NAMES.get(p, p), "keys": keys})
        out["troops"] = rows
    return out

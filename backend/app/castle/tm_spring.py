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
         "catalonia": "Catalonia", "beltranejos": "Beltranejos",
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

def home_keys_with_troops(game, power: str, st=None) -> list:
    d = _d()
    b = de._TmBoard(game, game.current_turn or 1)
    ms = _ms(game)
    st = st if st is not None else state(game)
    out = []
    for sid, sp in d["spaces"].items():
        if sp.get("type") != "key" or power not in (sp.get("home"), sp.get("home2")) or not b.in_play(sid):
            continue
        if b.controller(sid) != power:
            continue
        if _classes_at(game, power, sid, ms, st) or _leaders_at(game, power, sid, ms, st):
            out.append(sid)
    return out


# 5.0: the leaders who may command units of two powers in one formation
MULTI = {"ferdinand": {"castile", "aragon"}, "ferdinand_aragon": {"castile", "aragon"},
         "gran_capitan": {"castile", "aragon"}, "anjou": {"france", "catalonia"},
         "muley_hacen": {"nasrid", "north_africa"}, "el_zagal": {"nasrid", "north_africa"},
         "boabdil": {"nasrid", "north_africa"}, "alfonso_v": {"portugal", "beltranejos"}}
COMPANION = {"castile": "aragon", "aragon": "castile", "france": "catalonia",
             "north_africa": "nasrid", "nasrid": "north_africa", "portugal": "beltranejos"}
_NO_COMBINE = {"ferdinand", "ferdinand_aragon", "gran_capitan"}   # Ferdinand and the Great Captain never add up


def formation_limit(leaders: list, units: list) -> tuple:
    """(max land units, cavalry bonus) per 5.0."""
    d = _d()
    ls = [(int((d["leaders"].get(l.get("id")) or {}).get("command") or 0), l.get("id")) for l in leaders]
    if not ls:
        return 4, 0
    if len(ls) == 1:
        return ls[0][0], 1
    best = max(ls)[0]
    for i in range(len(ls)):
        for j in range(i + 1, len(ls)):
            a, b = ls[i], ls[j]
            if a[1] in _NO_COMBINE and b[1] in _NO_COMBINE:
                continue
            best = max(best, a[0] + b[0])
    return best, 1


def _locked(st: Optional[dict], space: str) -> tuple:
    """What already moved this Spring and may not move again: ({cls: n}, {leader ids})."""
    st = st or {}
    return dict((st.get("moved") or {}).get(space) or {}), set(st.get("moved_leaders") or [])


def _leaders_at(game, power: str, origin: str, ms: list, st=None) -> list:
    """The leaders who may lead a deployment of this power from origin."""
    _cl, moved = _locked(st, origin)
    out = []
    for m in ms:
        if m.get("kind") != "leader" or m.get("space") != origin or m.get("id") in moved:
            continue
        if _upower(m) == power or power in MULTI.get(m.get("id"), set()):
            out.append(m.get("id"))
    return out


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


# ── denominations: the map's solver (tm-map.js solve/remake), server side ──
# A stack of one class (power, unit type, face) is re-made from its counters
# plus those left in the pool, with as few counters as possible; a split is
# allowed only if counters exist for both sides.

def _cls(m) -> Optional[str]:
    c = _d()["catalog"].get(m.get("ctype")) or {}
    if not c:
        return None
    face = (m.get("face") or ("S" if c.get("unit") == "ns" else "R")) if c.get("unit") in ("inf", "ns") else ""
    return f"{c.get('power')}|{c.get('unit')}|{face}"


def _kinds(cls: str) -> list:
    power, unit, face = cls.split("|")
    cat = _d()["catalog"]
    ks = [(ct, c) for ct, c in cat.items() if c.get("power") == power and c.get("unit") == unit
          and (unit != "ns" or any(f.get("face") == face for f in c.get("faces") or []))]
    plain = [(ct, c) for ct, c in ks if not c.get("special")]
    if plain:
        ks = plain
    return [{"ct": ct, "values": sorted({f.get("v") for f in c.get("faces") or []
                                         if not face or not f.get("face") or f.get("face") == face})}
            for ct, c in ks]


def _solve(kinds: list, avail: list, targets: list):
    memo = {}
    n = len(kinds)

    def rec(i, rem):
        if all(r == 0 for r in rem):
            return (0, [])
        if i == n:
            return None
        key = (i, tuple(rem))
        if key in memo:
            return memo[key]
        best = rec(i + 1, rem)
        slots = [(t, v) for t in range(len(rem)) for v in kinds[i]["values"]]
        cap = avail[i]
        cnt = [0] * len(slots)

        def walk(si, used, r):
            nonlocal best
            if si == len(slots):
                if used == 0:
                    return
                sub = rec(i + 1, r)
                if sub and (best is None or sub[0] + used < best[0]):
                    picks = list(sub[1])
                    for k, (t, v) in enumerate(slots):
                        picks += [(t, kinds[i]["ct"], v)] * cnt[k]
                    best = (sub[0] + used, picks)
                return
            t, v = slots[si]
            c = 0
            while used + c <= cap and c * v <= r[t]:
                cnt[si] = c
                r2 = list(r)
                r2[t] -= c * v
                walk(si + 1, used + c, r2)
                c += 1
            cnt[si] = 0

        walk(0, 0, list(rem))
        memo[key] = best
        return best

    res = rec(0, list(targets))
    if not res:
        return None
    out = [[] for _ in targets]
    for t, ct, v in res[1]:
        out[t].append((ct, v))
    return out


def _remake(ms: list, cls: str, plan: list):
    """plan = [(place, total)]: the class stacks at those places re-made to
    those totals. Returns the new marker list, or None if the pool can't."""
    kinds = _kinds(cls)
    places = {p for p, _t in plan}
    current = [m for m in ms if m.get("kind") == "unit" and _cls(m) == cls and m.get("space") in places]
    cat = _d()["catalog"]
    on_board = lambda ct: sum(1 for m in ms if m.get("kind") == "unit" and m.get("ctype") == ct)
    avail = [int((cat.get(k["ct"]) or {}).get("count") or 0) - on_board(k["ct"])
             + sum(1 for m in current if m.get("ctype") == k["ct"]) for k in kinds]
    sets = _solve(kinds, avail, [t for _p, t in plan])
    if sets is None:
        return None
    face = cls.split("|")[2]
    ids = {id(m) for m in current}
    nxt = [m for m in ms if id(m) not in ids]
    for (place, _t), picks in zip(plan, sets):
        for ct, v in picks:
            m = {"kind": "unit", "space": place, "ctype": ct, "v": v}
            if face:
                m["face"] = face
            nxt.append(m)
    return nxt


def _classes_at(game, power: str, origin: str, ms: list, st=None) -> list:
    """The unit classes a deployment of this power may take from origin:
    [{cls, total (here), avail (not moved yet this Spring), options, needs_multi}].
    Units of the other power of the player join only with a leader who may
    command both (5.0); whatever already deployed this Spring stays put."""
    d = _d()
    comp = COMPANION.get(power)
    multi_here = any(m.get("kind") == "leader" and m.get("space") == origin and {power, comp} <= MULTI.get(m.get("id"), set())
                     for m in ms) if comp else False
    locked, _ml = _locked(st, origin)
    out = {}
    for m in ms:
        if m.get("space") != origin or not _is_land_unit(m):
            continue
        up = _upower(m)
        if up == power or (up in dip.MINORS and _friendly(game, power, up)):
            pass
        elif up == comp and multi_here:
            pass
        else:
            continue
        c = _cls(m)
        out[c] = out.get(c, 0) + int(m.get("v") or 1)
    rows = []
    for c, tot in out.items():
        avail = tot - int(locked.get(c) or 0)
        if avail <= 0:
            continue
        pw, unit, face = c.split("|")
        kind = {"inf": "militia" if face == "M" else "regulars", "cav": "cavalry", "art": "artillery"}.get(unit, unit)
        opts = [k for k in range(1, avail + 1)
                if k == tot or _remake(ms, c, [(origin, tot - k), ("__away__", k)]) is not None]
        rows.append({"cls": c, "total": tot, "avail": avail, "unit": unit, "options": opts,
                     "needs_multi": pw == comp,
                     "label": f"{NAMES.get(pw, (d['powers'].get(pw) or {}).get('name', pw))} {kind}"})
    return sorted(rows, key=lambda r: (r["needs_multi"], r["label"]))


def destinations(game, power: str, origin: str, n_units: int, warprep: bool = False) -> dict:
    """Every legal destination from origin: {space: 'land'|'sea'}. With War
    Preparations (TM-097) the formation may cross passes, take more than five
    units by sea and cross a Sea Zone where other powers have fleets."""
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
        if kind == "pass" and not warprep:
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
        if warprep:
            return True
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
        if not used and (n_units <= 5 or warprep):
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


# ── War Preparations (TM-097), the one card played in this segment ──────────
WAR_PREP = "TM-097"


def _war_prep_inst(db, game, player: str):
    pl = de._tm_res_player(game, player)
    if not pl:
        return None
    return db.query(models.CastleGameCardInstance).join(models.CastleCard).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleGameCardInstance.state == "in_hand",
        models.CastleGameCardInstance.held_by_player_id == pl.id,
        models.CastleCard.card_natural_id == WAR_PREP).first()


def _regular_keys(game, player: str) -> list:
    """The keys where War Preparations may add its regular: keys a power of
    this player controls (the regular is of that power)."""
    d = _d()
    b = de._TmBoard(game, game.current_turn or 1)
    out = []
    for sid, sp in d["spaces"].items():
        if sp.get("type") != "key" or not b.in_play(sid):
            continue
        c = b.controller(sid)
        if _player_of(c) != player:
            continue
        pw = "castile" if c == "spain" else c
        if f"{pw}.inf.1" in d["catalog"]:
            out.append((sid, pw))
    return sorted(out, key=lambda x: (d["spaces"][x[0]].get("name") or x[0]))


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
                if not st["done"].get(f"troops:{p}") and home_keys_with_troops(game, p, st)]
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


def play_war_preparations(db: Session, game, player: str, power: str, key: str, uid=None, uname="") -> dict:
    """TM-097 in the Spring Deployment: first 1 regular on a friendly key, then
    the chosen power's deployment may cross passes, take more than five units
    by sea and cross a Sea Zone with other powers' fleets. Then a card drawn."""
    st = state(game)
    if not st or st["stage"] != "troops" or _current(st) != player:
        raise ValueError("Not your Spring Deployment now")
    if st.get("wp_power"):
        raise ValueError("War Preparations is already in play this Spring")
    if power not in deploy_powers(game, player) or st["done"].get(f"troops:{power}"):
        raise ValueError("Pick one of your powers that has not deployed yet")
    wp = _war_prep_inst(db, game, player)
    if not wp:
        raise ValueError("You do not hold War Preparations")
    keys = dict(_regular_keys(game, player))
    if key not in keys:
        raise ValueError("Pick a key you control for the regular")
    turn = game.current_turn or 1
    d = _d()
    gv = dict(game.game_variables or {})
    ms = [dict(m) for m in (gv.get("tm_markers") or []) if isinstance(m, dict)]
    c = f"{keys[key]}|inf|R"
    here = sum(int(m.get("v") or 1) for m in ms if m.get("kind") == "unit" and m.get("space") == key and _cls(m) == c)
    nxt = _remake(ms, c, [(key, here + 1)])
    added = None
    if nxt is not None:
        ms = nxt
        added = (d["spaces"].get(key) or {}).get("name", key)
    gv["tm_markers"] = ms
    st = dict(st)
    st["wp_power"] = power
    gv["tm_spring"] = st
    de._tm_save_gv(db, game, gv)
    from datetime import datetime, timezone
    wp.state, wp.held_by_player_id = "discarded", None
    wp.played_at = datetime.now(timezone.utc)
    db.flush()
    pl = de._tm_res_player(game, player)
    try:
        drew = de.draw_card(db, game, pl, uid, uname, "main") is not None
    except ValueError:
        drew = False
    de._log(db, game.id, turn, uid, uname, "tm_war_preparations", {
        "faction": player, "power": NAMES.get(power, power), "regular": added, "drew": drew}, card_instance_id=wp.id)
    return state(game)


def deploy(db: Session, game, player: str, power: str, origin: Optional[str], units: dict, leaders: list,
           dest: Optional[str], by_hand: bool = False, uid=None, uname="") -> dict:
    """units: {class: how many}, leaders: leader ids, both at origin."""
    st = state(game)
    if not st or st["stage"] != "troops" or _current(st) != player:
        raise ValueError("Not your Spring Deployment now")
    if power not in deploy_powers(game, player) or st["done"].get(f"troops:{power}"):
        raise ValueError("That power has deployed already")
    turn = game.current_turn or 1
    d = _d()
    nm = lambda s: (d["spaces"].get(s) or {}).get("name", s)
    moved_cls, moved_lids, final_dest = {}, [], None
    if origin and not by_hand:
        if origin not in home_keys_with_troops(game, power, st):
            raise ValueError("Start from a home key of that power with troops that have not deployed yet")
        gv = dict(game.game_variables or {})
        ms = [dict(m) for m in (gv.get("tm_markers") or []) if isinstance(m, dict)]
        classes = {r["cls"]: r for r in _classes_at(game, power, origin, ms, st)}
        amounts = {c: int(n) for c, n in (units or {}).items() if int(n or 0) > 0}
        for c, n in amounts.items():
            if c not in classes or n > classes[c]["avail"]:
                raise ValueError("Those units are not there, or deployed already this Spring")
            if n not in classes[c]["options"]:
                raise ValueError(f"{classes[c]['label']}: the pool has no counters to send {n} of {classes[c]['total']}; "
                                 f"possible: {', '.join(map(str, classes[c]['options']))}")
        allowed = set(_leaders_at(game, power, origin, ms, st))
        lids = [l for l in (leaders or []) if l in allowed]
        if not amounts and not lids:
            raise ValueError("Pick the units and leaders that move")
        comp = COMPANION.get(power)
        if any(classes[c]["needs_multi"] for c in amounts) and not any({power, comp} <= MULTI.get(l, set()) for l in lids):
            names = ", ".join(sorted({(d["leaders"].get(l) or {}).get("name", l) for l, ps in MULTI.items() if {power, comp} <= ps}))
            raise ValueError(f"{NAMES.get(comp, comp)} units go only with a leader who commands both powers ({names})")
        n = sum(v for c, v in amounts.items() if c.split("|")[1] != "art")
        cav = sum(v for c, v in amounts.items() if c.split("|")[1] == "cav")
        lim, bonus = formation_limit([{"id": l} for l in lids], [])
        if n > lim + (bonus if cav else 0):
            raise ValueError(f"Too many units: {n} (the leaders allow {lim}{' plus one cavalry' if bonus else ''})")
        wp_on = st.get("wp_power") == power
        dests = destinations(game, power, origin, n, warprep=wp_on)
        if dest not in dests:
            raise ValueError(f"{nm(dest)} cannot be reached from {nm(origin)}")
        for c, k in amounts.items():
            tot = classes[c]["total"]
            here = sum(int(m.get("v") or 1) for m in ms if m.get("kind") == "unit" and m.get("space") == dest and _cls(m) == c)
            nxt = _remake(ms, c, [(origin, tot - k), (dest, here + k)])
            if nxt is None:      # merging with the stack there needs other counters: keep them apart
                nxt = _remake(ms, c, [(origin, tot - k), ("__away__", k)])
                if nxt is None:
                    raise ValueError(f"{classes[c]['label']}: the pool has no counters for that split")
                for m in nxt:
                    if m.get("space") == "__away__":
                        m["space"] = dest
            ms = nxt
        for m in ms:
            if m.get("kind") == "leader" and m.get("id") in lids and m.get("space") == origin:
                m["space"] = dest
        gv["tm_markers"] = ms
        de._tm_save_gv(db, game, gv)
        moved_cls, moved_lids, final_dest = amounts, lids, dest
        de._log(db, game.id, turn, uid, uname, "tm_spring_deploy", {
            "war_preparations": wp_on,
            "faction": player, "power": NAMES.get(power, power), "from": nm(origin), "to": nm(dest),
            "units": n, "detail": [f"{k} {classes[c]['label']}" for c, k in amounts.items()],
            "leaders": [(d["leaders"].get(l) or {}).get("name", l) for l in lids],
            "by_sea": dests.get(dest) == "sea"})
    else:
        de._log(db, game.id, turn, uid, uname, "tm_spring_deploy", {
            "faction": player, "power": NAMES.get(power, power), "skip": not by_hand, "by_hand": by_hand})
    st = dict(state(game))
    st["done"] = dict(st.get("done") or {})
    st["done"][f"troops:{power}"] = True
    if final_dest:
        # the two deployments of a player are simultaneous: what arrived stays put
        mv = dict(st.get("moved") or {})
        here = dict(mv.get(final_dest) or {})
        for c, k in moved_cls.items():
            here[c] = int(here.get(c) or 0) + k
        mv[final_dest] = here
        st["moved"] = mv
        st["moved_leaders"] = sorted(set(st.get("moved_leaders") or []) | set(moved_lids))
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
        todo = [p for p in deploy_powers(game, me) if not st["done"].get(f"troops:{p}")]
        if not st.get("wp_power") and _war_prep_inst(db, game, me) is not None:
            out["war_prep"] = {"keys": [{"id": k, "name": nm(k), "power": NAMES.get(pw, pw)} for k, pw in _regular_keys(game, me)],
                               "powers": [{"id": p, "name": NAMES.get(p, p)} for p in todo]}
        rows = []
        ms = _ms(game)
        for p in todo:
            wp_on = st.get("wp_power") == p
            keys = []
            for k in home_keys_with_troops(game, p, st):
                classes = _classes_at(game, p, k, ms, st)
                leaders = [{"id": l, "label": f"{(d['leaders'].get(l) or {}).get('name', l)} (command {(d['leaders'].get(l) or {}).get('command')})"
                            + (" · commands both powers" if l in MULTI and {p, COMPANION.get(p)} <= MULTI[l] else ""),
                            "command": (d["leaders"].get(l) or {}).get("command")}
                           for l in _leaders_at(game, p, k, ms, st)]
                dests = destinations(game, p, k, 1, warprep=wp_on)
                dests5 = dests if wp_on else destinations(game, p, k, 6)
                keys.append({"id": k, "name": nm(k), "classes": classes, "leaders": leaders,
                             "dests": [{"id": s2, "name": nm(s2), "sea": how == "sea"} for s2, how in sorted(dests.items(), key=lambda x: nm(x[0]))],
                             "land_only": sorted(dests5)})
            rows.append({"power": p, "name": NAMES.get(p, p), "keys": keys, "war_prep": wp_on})
        out["troops"] = rows
    return out

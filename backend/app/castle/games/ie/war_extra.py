"""Imperial Elegy: what the maneuver of an ordinary war still left to the table (28 December 2026),
for a game with "war" and "hand" in ie_auto. war_moves.py asks here; the Great War has its own (gw_db.py).

  opening    15.1: where opposing units already share a naval box a naval battle is fought at
             once: every such box one after another (war["opening"]), then the UK's free naval
             movement (Rapid Deployment, 33.2: war["uk_free"]), before the first war impulse
  joint      15.2.2: a joint naval operation taken when an ally of the side has its marker down:
             they all move their ships in it, and the battles are fought once every one of them
             has finished moving
  knockout   15.6 and 5.7: the units of the allies of a knocked-out power leave its territory
  displaced  19.11: a port on two boxes: the ships' owner says which one they go to
  surrender  15.5: the defending primary belligerent may refuse the attacker's surrender

READINGS (docs/CASTLE_IE_PREGUNTAS_MESA.md, agent B, 28 December):
  - in an opening battle nobody "came from" anywhere: whoever loses retreats as a defender does;
  - the UK has its free move as the maneuver begins, whichever side it is on, wherever its budget;
  - every ally of the side whose marker is down moves in the joint operation; the markers come off;
  - ships of a power nobody plays (a minor on its own, Italy) fight by the server's own plan.
"""
import copy
from collections import Counter
from types import SimpleNamespace
from typing import Dict, List, Optional

from . import sequence as SEQ
from . import sequence_db as DB
from .control import PLAYERS
from .relations import ENEMY


def _wm():
    from . import war_moves
    return war_moves


def on(gv: Optional[dict], war: Optional[dict]) -> bool:
    return bool(war) and SEQ.hand(gv, "war") and war.get("kind") != "gw"


def auto(gv: Optional[dict], war: Optional[dict]) -> bool:
    """The same, the Great War's maneuver included (its own switch)."""
    from .war_left import feature
    return bool(war) and SEQ.hand(gv, feature(war))


def _war(db, game):
    st = copy.deepcopy(DB.get(game))
    return st, (st or {}).get("war")


# ── 15.1 and 33.2: before the first war impulse ──────────────────────────────

def opening(db, game, uid, uname, boxes: List[dict]) -> None:
    """The maneuver begins: the opening battles are queued, and the UK's free naval movement after them."""
    st, war = _war(db, game)
    war["opening"] = [b["box"] for b in boxes]
    if "uk" in sum(_wm().sides(war), []) and DB.player_of(game, "uk") is not None:
        war["uk_first"] = True
    DB.save(db, game, st)
    pump(db, game, uid, uname)


def gw_opening(db, game, uid, uname, only: Optional[List[str]] = None) -> List[str]:
    """15.1 in the Great War (27.0: "similar to the wartime rules"): the boxes with opposing ships as a GW turn's
    maneuver begins, or those the UK's free movement has just reached (only). gw_db.py fights them (pump)."""
    WM = _wm()
    gv = game.game_variables or {}
    if not auto(gv, WM.maneuver(gv)):
        return []
    boxes = [b["box"] for b in WM.opening_boxes(gv) if only is None or b["box"] in only]
    if boxes:
        st, war = _war(db, game)
        war["opening"] = list(dict.fromkeys(list(war.get("opening") or []) + boxes))
        DB.save(db, game, st)
        DB.log(db, game, uid, uname, "ie_war_battle", {"faction": "uk" if only else None, "text": "; ".join(
            f"opposing units in the {b} fight first (15.1)" for b in boxes)})
    return boxes


def pump(db, game, uid, uname) -> None:
    """The next opening battle, or the UK's free naval movement: nothing while a battle is on."""
    WM = _wm()
    gv = game.game_variables or {}
    if gv.get("ie_naval") or gv.get("ie_battle") or not auto(gv, WM.maneuver(gv)):
        return
    while True:
        st, war = _war(db, game)
        if war.get("opening"):
            box = war["opening"].pop(0)
            DB.save(db, game, st)
            if _opening_battle(db, game, box, uid, uname):
                return
            continue
        if war.pop("uk_first", None):
            if _uk_ships(game):
                war["uk_free"] = {"back": war.get("turn_of")}
                war["turn_of"] = "uk"
                war["impulse"] = {"power": "uk", "kind": "war_naval", "free": True, "moved": []}
                DB.save(db, game, st)
                DB.log(db, game, uid, uname, "ie_war_impulse",
                       {"faction": "uk", "text": "Rapid Deployment (33.2): the UK's free naval movement before the first war "
                                                 "impulse; it ends it when it is done"})
            else:
                DB.save(db, game, st)
        return


def _uk_ships(game) -> bool:
    return any(str(m.get("type") or "").startswith("uk_") and "_nav" in str(m.get("type")) or
               _group(m) == ("uk", "naval") for m in (game.game_variables or {}).get("ie_markers") or [])


def _group(m: dict) -> tuple:
    from .control import real
    pc = real().pieces.get(m.get("type")) or {}
    return pc.get("power"), pc.get("group")


def _opening_battle(db, game, box: str, uid, uname) -> bool:
    WM = _wm()
    gv = game.game_variables or {}
    war = WM.maneuver(gv)
    b = next((x for x in WM.opening_boxes(gv) if x["box"] == box), None)
    if b is None:
        return False
    from . import naval as N
    ms = gv.get("ie_markers") or []

    def fleet(side):                       # who answers for the ships there, a power nobody plays for itself
        return list(dict.fromkeys(N.owner(ms, p) or p for p in b[side] if _ships(gv, box, p)))
    a, d = fleet("attacker"), fleet("defender")
    if not a or not d:
        return False
    att = next((p for p in WM.initiative(war) if p in a + d), a[0])
    from .actions import Ctx
    player = DB.player_of(game, att) or SimpleNamespace(faction=att)
    c = Ctx(db, game, player, uid, uname, False)
    return WM._start_naval(c, att, box, d if att in a else a, None, opening=True, player=player) is not None


def _ships(gv: dict, where: str, p: str) -> bool:
    from .relations import relations
    return any(u["power"] == p and u["group"] == "naval" for u in relations(gv).ctl.units(where))


def uk_landing(w, war: dict, to: str, land: int) -> Optional[dict]:
    """33.2: in the UK's free naval movement "land units must end their movement in a friendly port"."""
    imp = war.get("impulse") or {}
    if not (imp.get("free") and imp.get("power") == "uk" and land):
        return None
    if to in w.b.spaces and w.stance(to) in ("self", "friend"):
        return None
    return SEQ.problem("33.2", "war", "In Rapid Deployment's free naval movement land units end in a friendly port (33.2)")


# ── 15.2.2: the joint naval operation ────────────────────────────────────────

def joint_mates(war: dict, who: str) -> List[str]:
    """The allies of its side with a joint naval operations marker down."""
    WM = _wm()
    s = WM.side_of(war, who)
    return [p for p, n in (war.get("jno") or {}).items() if int(n or 0) > 0 and p != who and WM.side_of(war, p) == s
            and p not in (war.get("knocked_out") or [])]


def joint_open(war: dict, who: str, mates: List[str]) -> str:
    WM = _wm()
    for p in mates:
        war["jno"][p] = int(war["jno"][p]) - 1
    war["impulse"] = {"power": who, "kind": "war_naval", "moved": [], "joint": {"powers": [who] + mates, "done": [], "battles": [],
                                                                               "moves": {}}}
    return (f"took a joint naval operation with {', '.join(WM._who(p) for p in mates)} (15.2.2): each moves its ships, and the "
            "battles are fought when all have finished")


def joint(war: dict, who: Optional[str]) -> Optional[dict]:
    """The joint operation under way in which `who` still moves."""
    j = (war.get("impulse") or {}).get("joint")
    return j if j and who in j["powers"] and who not in j["done"] else None


def joint_under(war: dict, who: str) -> dict:
    """The naval move of `who` inside the joint operation (its own units moved, route, land unit)."""
    return (war["impulse"]["joint"]["moves"]).setdefault(who, {"power": who, "kind": "war_naval", "moved": []})


def joint_done(c, war: dict, who: str) -> bool:
    """`who` has finished: True when it was the last one. An ally "may" remove its marker (15.2.2): one that moved
    nothing keeps it for a later joint operation."""
    j = war["impulse"]["joint"]
    if who not in j["done"] and who != j["powers"][0] and not j.get("after") and not (j["moves"].get(who) or {}).get("moved"):
        war["jno"][who] = int((war.get("jno") or {}).get(who) or 0) + 1
    if who not in j["done"]:
        j["done"].append(who)
    return len(j["done"]) >= len(j["powers"])


def joint_battles(db, game, uid, uname, due: List[dict]) -> None:
    """The battles the joint operation brings, one after another (war["battles_due"])."""
    st, war = _war(db, game)
    war["battles_due"] = [dict(x) for x in due]
    DB.save(db, game, st)
    due_battles(db, game, uid, uname)


def due_battles(db, game, uid, uname) -> None:
    WM = _wm()
    while True:
        gv = game.game_variables or {}
        if gv.get("ie_naval") or gv.get("ie_battle") or not WM.maneuver(gv):
            return
        st, war = _war(db, game)
        if not war.get("battles_due"):
            return
        x = war["battles_due"].pop(0)
        if not war["battles_due"]:
            war.pop("battles_due")
        DB.save(db, game, st)
        from .relations import relations
        rel = relations(gv)
        there = [u for u in rel.enemy_units(x["who"], x["at"]) if u["group"] == "naval"]
        against = sorted({u["power"] for u in there} & set(PLAYERS)) or sorted({u["power"] for u in there if u["power"]}) or x["against"]
        if not _ships(gv, x["at"], x["who"]):
            continue
        from .actions import Ctx
        player = DB.player_of(game, x["who"]) or SimpleNamespace(faction=x["who"])
        if WM._start_naval(Ctx(db, game, player, uid, uname, False), x["who"], x["at"], against, x.get("from"), player=player):
            return


# ── 15.6 and 5.7: the allies of a power knocked out ──────────────────────────

def pend(st: dict, war: dict, who: str, kind: str, rule: str, msg: str, options: List[dict], default: List[str], **data) -> None:
    war["k"] = int(war.get("k") or 0) + 1
    st["pending"] = list(st.get("pending") or []) + [{
        "what": "choice", "id": f"war{war.get('id', 1)}.{war['k']}.{kind}", "who": who, "kind": kind, "rule": rule,
        "msg": msg, "options": options, "pick": 1, "default": default, "data": data}]


def knockout(c, w, war: dict, p: str) -> List[str]:
    """In the game's markers; a tie between places is its player's choice (a power's nobody plays, a die)."""
    from . import loc as LOC
    from .end_steps import eliminate
    from ... import rng as _rng
    WM = _wm()
    b = w.b
    markers = copy.deepcopy(w.markers)
    from .relations import relations
    rel = relations(dict(c.game.game_variables or {}, ie_markers=markers), markers=markers, board=b)
    side = WM.sides(war)[0] if WM.side_of(war, p) == "attacker" else WM.sides(war)[1]
    own = {p} | rel.allied_minors(p)
    mates = sorted({q for m in side for q in {m} | rel.allied_minors(m)} - own)
    out: List[str] = []
    st = copy.deepcopy(DB.get(c.game))
    asked = False
    for sid in sorted(s for s in b.spaces if rel.ctl.is_home(p, s)):
        for q in mates:
            if not any(u["power"] == q for u in rel.ctl.units(sid)):
                continue
            plan = LOC.displacement(rel, q, sid, last_resort=True)
            for part in ("land", "naval"):
                pp = plan.get(part)
                if not pp:
                    continue
                units = [rel.ctl.markers[i] for i in pp["units"]]
                to = [x for x in pp["to"] if x not in b.spaces or not rel.ctl.is_home(p, x)] or pp["to"]
                what = f"{WM._cap(WM._who(q))}'s {'ships' if part == 'naval' else 'units'} in {w.name(sid)}"
                if not to:
                    eliminate(markers, b, units)
                    out.append(f"{what} eliminated: no space to displace to (5.7)")
                    continue
                if len(to) > 1 and q in PLAYERS:
                    pend(st, war, q, "displace", "5.7", f"{what} leave (15.6, 5.7): {len(to)} places at the same distance",
                         [{"id": x, "label": w.name(x)} for x in to], [to[0]], power=q, where=sid, units=[m["type"] for m in units])
                    asked = True
                    continue
                dest = to[0] if len(to) == 1 else to[_rng.rng_for(c.db, c.game).die(
                    len(to), why=f"IE 5.7 {WM._who(q)} displaced from {w.name(sid)}: {len(to)} places") - 1]
                for m in units:
                    m["space"] = dest
                out.append(f"{what} displaced to {w.name(dest)} (5.7)")
    asked = _refuge(c, w, war, p, rel, markers, st, out) or asked
    if markers != w.markers:
        WM._save_markers(c, markers)
    if asked:
        st["war"] = war
        DB.save(c.db, c.game, st)
    return out


def _refuge(c, w, war: dict, p: str, rel, markers: list, st: dict, out: List[str]) -> bool:
    """15.6, in place: the land units of the power knocked out go to one of its unoccupied home spaces, with
    no stacking limit until the end of the war; with none, whoever took its capital names the space. True when
    somebody is asked. READING: "their armies" takes in its corps and EFs; it names the space when it has several."""
    WM, b, ctl = _wm(), w.b, rel.ctl
    land = [m for m in markers if b.group(m) in ("army", "ec", "ef") and ctl.unit_power(m) == p
            and (m.get("space") in b.spaces or m.get("space") in b.seas)]
    if not land:
        return False
    foes = set(WM.sides(war)[1] if WM.side_of(war, p) == "attacker" else WM.sides(war)[0])
    mine = lambda s: ctl.controller(s) == p and not ctl.occupier(s)
    free = lambda s: not any(rel.relation(p, u["power"] or "", space=s) == "enemy" for u in ctl.units(s))
    enter = lambda s: b.spaces[s].get("type") != "navalbase"
    to = [s for s in sorted(b.spaces) if ctl.is_home(p, s) and mine(s) and free(s) and enter(s)]
    who, cap = p, WM.capital(ctl, p, w.gv) if p in PLAYERS else "rome"
    if not to:
        who = ctl.occupier(cap) or next(iter(foes), p)
        to = [s for s in sorted(b.spaces) if mine(s) and free(s) and enter(s)] or \
             [s for s in sorted(b.spaces) if ctl.is_home(p, s) and enter(s)]
    n = {s: sum(1 for m in land if m.get("space") == s) for s in to}
    to.sort(key=lambda s: (-n[s], s))
    text = f"{WM._cap(WM._who(p))}'s land units"
    if len(to) > 1 and who in PLAYERS:
        frm: Dict[str, List[str]] = {}
        for m in land:
            frm.setdefault(m["space"], []).append(m["type"])
        pend(st, war, who, "displace", "15.6", f"{WM._cap(WM._who(p))} is knocked out of the war: the space where its land "
             "units wait until the war ends, with no stacking limit (15.6)", [{"id": s, "label": w.name(s)} for s in to], [to[0]],
             power=p, where=cap, units=[m["type"] for m in land], all=[[s, us] for s, us in sorted(frm.items())])
        return True
    for m in land:
        m["space"] = to[0]
    out.append(f"{text} go to {w.name(to[0])} until the war ends (15.6)")
    return False


# ── 19.11: which box the displaced ships go to ───────────────────────────────

def displace_ships(c, war: dict, rel, port: str, ships: List[dict], box: Optional[str] = None) -> Optional[str]:
    """The box the enemy ships in the port go to; None when their owner is asked (the port is on two)."""
    from . import naval as N
    ports = rel.board.ports(port, rel.ctl.suez_built)
    if box in ports or len(ports) < 2 or not on(c.game.game_variables or {}, war):
        return box if box in ports else (ports or [None])[0]
    ms = rel.ctl.markers
    who = next((o for o in (N.owner(ms, u["power"]) for u in ships) if o and DB.player_of(c.game, o) is not None), None)
    if who is None:
        return ports[0]
    WM = _wm()
    st = copy.deepcopy(DB.get(c.game))
    name = lambda x: (rel.board.spaces.get(x) or rel.board.seas.get(x) or {}).get("name") or x  # noqa: E731
    pend(st, war, who, "war_j9", "19.11", f"Your ships in {WM._cap(name(port))} are displaced to an adjacent box and attack there "
                                          "(19.11): which one?", [{"id": z, "label": name(z)} for z in ports], [ports[0]],
         power=who, port=port, powers=sorted({u["power"] for u in ships}))
    st["war"] = war
    DB.save(c.db, c.game, st)
    return None


def ships_displaced(db, game, ch: dict, box: str, uid, uname) -> str:
    """The answer of war_j9: they go to the box and attack in it."""
    WM = _wm()
    d = ch.get("data") or {}
    from .relations import relations
    gv = game.game_variables or {}
    ms = copy.deepcopy(gv.get("ie_markers") or [])
    rel = relations(gv)
    n = 0
    for u in rel.ctl.units(d["port"]):
        if u["group"] == "naval" and u["power"] in d["powers"]:
            ms[u["i"]]["space"] = box
            n += 1
    from .actions import Ctx
    c = Ctx(db, game, DB.player_of(game, d["power"]) or SimpleNamespace(faction=d["power"]), uid, uname, False)
    WM._save_markers(c, ms)
    notes: List[str] = []
    attack(c, d["port"], box, d["powers"], notes)
    b = rel.board
    return f"{WM._cap(WM._who(d['power']))}'s {n} displaced unit{'s' if n != 1 else ''} go to the {(b.seas.get(box) or {}).get('name') or box} " \
           "(19.11)" + ("; " + "; ".join(notes) if notes else "")


def attack(c, port: str, box: str, powers: List[str], notes: List[str]) -> None:
    """19.11: the displaced ships attack the enemy ships in the box. The owner that a player answers
    for first; else the power itself, and the server plays its part."""
    WM = _wm()
    from . import naval as N
    from .relations import relations
    gv = c.game.game_variables or {}
    rel = relations(gv)
    order = sorted({N.owner(gv.get("ie_markers") or [], p) or p for p in powers if p},
                   key=lambda p: (DB.player_of(c.game, p) is None, p))
    for a in order:
        there = {u["power"] for u in rel.enemy_units(a, box) if u["group"] == "naval" and u["power"]}
        enemies = sorted(there & set(PLAYERS)) or sorted(there)
        if enemies and not (c.game.game_variables or {}).get("ie_naval"):
            player = DB.player_of(c.game, a) or SimpleNamespace(faction=a)
            WM._start_naval(c, a, box, enemies, port, no_avoid=True, player=player)
            notes.append(f"{WM._cap(WM._who(a))}'s displaced ships attack in the "
                         f"{(rel.board.seas.get(box) or {}).get('name') or box} (19.11)")
        return


# ── 15.5: the attacker's surrender ───────────────────────────────────────────

def ask_surrender(c, w, war: dict, who: str) -> bool:
    """True when the defending primary belligerent, a player, is asked whether it accepts."""
    WM = _wm()
    pa, pd = WM.primaries(war)
    if who != pa or pd not in PLAYERS or DB.player_of(c.game, pd) is None or c.moderator:
        return False
    after = copy.deepcopy(war)
    WM._finish(c, w, after, "surrender", who)
    st = copy.deepcopy(DB.get(c.game))
    pend(st, war, pd, "war_surrender", "15.5", f"{WM._cap(WM._who(who))} surrenders, a major victory of yours: you may refuse, and "
                                               "the war goes on (15.5)",
         [{"id": "accept", "label": "Accept the surrender"}, {"id": "refuse", "label": "Refuse: the war goes on"}], ["accept"],
         power=who, result=after["result"])
    st["war"] = war
    DB.save(c.db, c.game, st)
    return True


def ask_consent(c, w, war: dict, who: str, item: dict) -> bool:
    """16.1.4: a negotiated peace may not impose a treaty option on the losing primary belligerent's player ally
    (or its minor allies) without its consent. True when some are asked."""
    from .war import Engine
    WM = _wm()
    deal = item.get("deal") or {}
    if c.moderator or not deal.get("picks") or deal.get("winner") not in ("attacker", "defender"):
        return False
    eng = Engine(c.game.game_variables or {}, lambda n, why: 1)
    left = [q for q in eng.imposed_on(deal["winner"], deal["picks"]) if DB.player_of(c.game, q) is not None]
    if not left:
        return False
    after = copy.deepcopy(war)
    WM._finish(c, w, after, "negotiated", who, None, deal)
    st = copy.deepcopy(DB.get(c.game))
    war["consent"] = {"left": left, "result": after["result"]}
    for q in left:
        pend(st, war, q, "war_consent", "16.1.4", f"The peace agreed imposes a treaty option on you or your minor allies"
                                                  f"{WM._deal_picks(deal, c.game.game_variables or {})}. Do you consent (16.1.4)?",
             [{"id": "agree", "label": "Consent: the war ends"}, {"id": "refuse", "label": "Refuse: the war goes on"}], ["refuse"],
             power=who)
    st["war"] = war
    DB.save(c.db, c.game, st)
    return True


# ── who the server plays in a naval battle ───────────────────────────────────

def server_plays(game, who: Optional[str]) -> bool:
    """A power of the war nobody plays (Italy, a minor on its own): the server answers for it."""
    gv = game.game_variables or {}
    WM = _wm()
    return bool(who) and auto(gv, WM.maneuver(gv)) and DB.player_of(game, who) is None


# ── after a naval battle, or an action ───────────────────────────────────────

def resume(db, game, uid, uname) -> None:
    """A battle is over or called off: the next one due, else what comes after them."""
    if not DB.on(game):
        return
    due_battles(db, game, uid, uname)
    _joint_over(db, game, uid, uname)
    pump(db, game, uid, uname)


def _joint_over(db, game, uid, uname) -> None:
    """15.2.2, 19.8: the joint operation's battles are fought: those who won one may still enter an
    adjacent friendly port (or go on through European waters, a decisive victory); with none, the
    impulse is over."""
    WM = _wm()
    gv = game.game_variables or {}
    st, war = _war(db, game)
    if not isinstance(war, dict) or war.get("stage") != WM.STAGE or gv.get("ie_naval") or war.get("battles_due"):
        return
    j = (war.get("impulse") or {}).get("joint")
    if not j or not j.get("after") or j.get("open"):
        return
    who = war["impulse"]["power"]
    j["done"] = [p for p in j["powers"] if not any(how in ("fought", "decisive") and _ships(gv, z, p) for z, how in
                                                   ((j["moves"].get(p) or {}).get("halt") or {}).items())]
    j["open"] = True
    from .actions import Ctx
    c = Ctx(db, game, DB.player_of(game, who), uid, uname, False)
    if len(j["done"]) >= len(j["powers"]):
        WM.advance(war)
    notes: List[str] = []
    WM._after(c, st, war, notes)
    WM._store(c, st, war)
    if notes:
        DB.log(db, game, uid, uname, "ie_war_impulse", {"faction": who, "text": "The joint naval operation is over; " + "; ".join(notes)})
    WM._loose(db, game, uid, uname)
    if (DB.get(game).get("war") or {}).get("stage") == "ended":
        from . import war_db as WDB
        WDB.advance(db, game, uid, uname)


def halted(war: dict, space: str, how: str) -> bool:
    """In place: the joint operation's ships in the box fought or saw the enemy avoid battle there (19.2, 19.8)."""
    j = (war.get("impulse") or {}).get("joint")
    if not j:
        return False
    for mv in j["moves"].values():
        if any(k.endswith(f"|{space}") for k in mv.get("route") or {}):
            mv["halt"] = dict(mv.get("halt") or {}, **{space: how})
    return True

"""Imperial Elegy, phases IE-5 and IE-7: what the war's battles still left to the table
(docs/CASTLE_IE_REGLAS_DISENO.md, IE-5 and IE-7, "Avance" of 22 December). Small hooks that
deck_engine's land battle and war_moves call; each returns at once outside its case.

  1. K-3 (5.6.2) in battle: an army with no LoC fights at -1 and gives no support. In a
     server-run war's maneuver (or the Great War's Maneuver Step) the battle's view takes the
     -1 off the side whose main force holds such an army, and leaves the support it would give
     out of the support options (so the declaration refuses it).
  2. (Professional Army, 33.2, is a national characteristic: national.professional_army, not here; the amphibious example's
     test types its +1 in unless the battle already shows it.)
  3. The Great War's trenches in battle (28.1, 28.1.3): attacking a trench space costs the
     attacker one more loss; support from a space with a trench battle marker is halved (a
     unit's FP is halved once).
  4. 19.11 after a land battle: the attacker's units that advanced into a port where the
     defender's ships stand displace them (an amphibious assault's to the box it came from,
     19.10's example; any other to the port's first box, the J-9 reading) and they attack
     there (19.11: they may be intercepted, never avoid the battle).

What the server does by itself is behind SEQ.auto: "war" for an ordinary war and before the
Great War, "gw" in the Great War. Without it nothing changes: the battle's modifiers and
support are as before (the table types them in), and the journal says what is due (4).
Games without the sequence: nothing at all.

READINGS (questions to the table in docs/CASTLE_IE_PREGUNTAS_MESA.md, agent B):
  - the -1 of a broken LoC counts once per side, when any army of the side's main force has no
    LoC (a player power's: a minor's LoC is not traced, as in K-3's step losses);
  - the trench's extra loss (28.1) goes with any land battle on a trench space, a trench battle's
    own attacks too (28.1.2, gw_trench.py).
"""
import copy
from typing import Dict, List, Optional, Tuple

from . import sequence as SEQ
from .control import PLAYERS

K3_LABEL = "Broken LoC (5.6.2)"
TRENCH_HALF = "in a trench battle (28.1.3)"


def _war(gv: dict) -> Optional[dict]:
    """The war whose maneuver is under way (an ordinary one or the Great War's), else None."""
    st = gv.get(SEQ.KEY) if isinstance(gv, dict) else None
    w = (st or {}).get("war") if isinstance(st, dict) else None
    return w if isinstance(w, dict) and w.get("stage") == "maneuver" else None


def feature(war: Optional[dict]) -> str:
    return "gw" if (war or {}).get("kind") == "gw" else "war"


def _war_turn(gv: dict) -> int:
    try:
        return int(gv.get("war_turn") or 0)
    except (TypeError, ValueError):
        return 0


def _broken(gv: dict, powers) -> set:
    """{(power, space)} of the stacks with no LoC (loc.broken) of these player powers."""
    from . import loc as LOC
    out = set()
    for p in sorted({p for p in powers if p in PLAYERS}):
        for s in LOC.broken(gv, p):
            out.add((p, s["space"]))
    return out


# ── the war's sides in a battle (18.3, 18.7, 19.1, 4.9.4) ────────────────────

def lineup(gv: dict, power: Optional[str]) -> Optional[Tuple[set, set]]:
    """(the powers of its side, its enemies) for a power of the server-run war (or the Great
    War) whose maneuver is under way, the minors allied to each side's players included; None
    outside it, or for a power that is not in the war."""
    if not power or not isinstance(gv, dict) or _war(gv) is None:
        return None
    from .relations import ENEMY, FRIEND, REBELS, SELF, relations
    rel = relations(gv)
    if not rel.belligerent(power):
        return None
    every = {pc.get("power") for pc in rel.board.pieces.values()} - {None, REBELS}
    ours = {q for q in every if rel.relation(power, q) in (SELF, FRIEND)}
    return ours, {q for q in every if rel.relation(power, q) == ENEMY}


def mixed(gv: dict, power: str, att: str, dfn: str, inside: bool = False) -> dict:
    """Both sides may stand in one space (a trench battle, 28.1.1): the powers there that are no
    part of the attacking (not_att) or the defending (not_def) force; {} otherwise."""
    side = lineup(gv, power) if att != dfn or inside else None
    if side is None:
        return {}
    from ... import ie_tracks as T
    from . import battle as B
    board, ms = T.board(), [m for m in gv.get("ie_markers") or [] if isinstance(m, dict)]
    here = {k: {B.power_of(board, u) for u in B.units(board, ms, s)} for k, s in (("not_att", att), ("not_def", dfn))}
    out = {"not_att": sorted((here["not_att"] & side[1])), "not_def": sorted(here["not_def"] & side[0])}
    out = {k: v for k, v in out.items() if v}
    if (out.get("not_def") or inside) and B.fort_level(ms, dfn):
        from .control import control
        if control(ms).holder(dfn) in side[0]:
            out["own_fort"] = True                     # the fort is the attacker's own: it does not defend
    return out


def _may_support(gv: dict, st: dict, power: Optional[str]) -> set:
    """Whose armies may support this main power: its side in the war; at peace, itself, its
    allied minors (or the player its minor is allied to), and against rebels its alliance's
    members too (21.3)."""
    if not power:
        return set()
    side = lineup(gv, power)
    if side is not None:
        return side[0]
    from . import battle as B
    from .relations import REBELS, relations
    ms = [m for m in gv.get("ie_markers") or [] if isinstance(m, dict)]
    ours = {power}
    if REBELS in (st.get("main_defender"), power) or (st.get("att") == st.get("dfn") and not st.get("inside")):
        rel = relations(gv)
        mine = rel.alliance(power)[0]
        ours |= {q for q in PLAYERS if mine and rel.alliance(q)[0] == mine}
    return B.friendly_powers(ms, ours)


def own_side(gv: dict, st: dict, main_def: Optional[str], support: Dict[str, list]) -> Dict[str, list]:
    """18.3, 4.9.4: only friendly armies support a side. The rule group "war": in "enforce"
    another power's armies are not offered; in "warn" they are, marked (not_friendly) and noted
    in the journal when they are declared; a game without the sequence: as before."""
    mode = SEQ.mode(gv, "war") if isinstance(gv, dict) and SEQ.state(gv) else "off"
    if mode not in ("enforce", "warn"):
        return support
    out = {}
    for side, main in (("att", st.get("attacker")), ("def", main_def)):
        ok = _may_support(gv, st, main)
        rows = []
        for o in support.get(side) or []:
            good = [a for a in o["armies"] if a.get("power") in ok]
            if len(good) == len(o["armies"]):
                rows.append(o)
            elif mode == "warn":
                rows.append(dict(o, not_friendly=[a["type"] for a in o["armies"] if a.get("power") not in ok]))
            elif good:
                rows.append(dict(o, armies=good, max=min(int(o["max"]), len(good))))
        out[side] = rows
    return out


def support_warnings(db, game, options: List[dict], detail: List[dict], power: Optional[str], uid, uname) -> None:
    """In "warn": the declared armies that are not on the side they support."""
    by = {o["space"]: set(o.get("not_friendly") or []) for o in options}
    bad = [t for d in detail for t in d.get("armies") or [] if t in by.get(d.get("space"), ())]
    if not bad:
        return
    from ... import ie_tracks as T
    from . import sequence_db as DB
    pcs = T.board()["pieces"]
    DB.warn(db, game, uid, uname, power, [f"{(pcs.get(t) or {}).get('name') or t} is not on this side: only friendly "
                                          "armies support a battle (18.3, 4.9.4)" for t in bad], "Land battle (18.3)")


# ── 1 to 3: the battle's view (deck_engine._ie_battle_view) ──────────────────

def battle_view(gv: dict, st: dict, mods: Dict[str, list], support: Dict[str, list], af: List[dict],
                df: List[dict]) -> Tuple[Dict[str, list], Dict[str, list]]:
    """The modifiers and the support options of a land battle with what the server reads now:
    K-3's -1 and no support, the trench battle's halved support."""
    if not isinstance(gv, dict) or not SEQ.state(gv):
        return mods, support
    mods = {k: list(v) for k, v in mods.items()}
    support = {k: [dict(o) for o in v] for k, v in support.items()}
    war = _war(gv)
    if war is None or not SEQ.auto(gv, feature(war)):
        return mods, support
    att, dfn = st.get("att"), st.get("dfn")
    # 1. K-3: -1 for a main force with an army with no LoC; no support from such armies
    powers = {u.get("_power") for u in af + df}
    for side in ("att", "def"):
        powers |= {a.get("power") for o in support.get(side) or [] for a in o.get("armies") or []}
    broken = _broken(gv, powers)
    if broken:
        for side, f, sid in (("att", af, att), ("def", df, dfn)):
            if any(u.get("_group") == "army" and (u.get("_power"), sid) in broken for u in f) and \
                    not any(str(lbl).startswith("Broken LoC") for lbl, _v in mods[side]):
                mods[side].append((K3_LABEL, -1))
        for side in ("att", "def"):
            kept = []
            for o in support.get(side) or []:
                arm = [a for a in o.get("armies") or [] if (a.get("power"), o.get("space")) not in broken]
                if arm:
                    kept.append(dict(o, armies=arm, max=min(int(o.get("max") or 1), len(arm))))
            support[side] = kept
    if war.get("kind") == "gw":                      # 27.6: a power with no manpower left leads at -1
        from . import gw_trench as TR
        for side, lead in (("att", st.get("attacker")), ("def", st.get("main_defender"))):
            if TR.exhausted(gv, lead):
                mods[side].append((TR.EXHAUSTED, -1))
    # 3. the Great War's trench battles: support from a trench battle space is halved (28.1.3)
    if war.get("kind") == "gw" and not st.get("no_trench"):
        from . import gw as G
        tb = {t["space"] for t in G.trench_battles(gv.get("ie_markers") or [])}
        for side in ("att", "def"):
            for o in support.get(side) or []:
                if o.get("space") in tb and TRENCH_HALF not in (o.get("why_half") or []):
                    o["why_half"] = list(o.get("why_half") or []) + [TRENCH_HALF]
    return mods, support


def trench_loss(gv: dict, st: dict) -> Optional[str]:
    """28.1: the attacker of a trench space takes one more loss (the Great War, from GW turn 1;
    a trench battle's own attacks too). The reason, or None."""
    war = _war(gv) if isinstance(gv, dict) else None
    if not war or war.get("kind") != "gw" or not SEQ.auto(gv, "gw") or not gv.get("great_war") or st.get("no_trench"):
        return None
    att, dfn = st.get("att"), st.get("dfn")
    if not dfn or (att == dfn and not st.get("inside")):
        return None
    from . import gw as G
    from .control import control
    ctl = control(gv.get("ie_markers") or [])
    if dfn in set(G.trench_spaces(ctl, _war_turn(gv))):
        return "attacking a trench space: one more loss to the attacker (28.1)"
    return None


def after_roll(gv: dict, st: dict, out: dict) -> Tuple[dict, dict]:
    """deck_engine._ie_battle_roll, once the CRT is read: the trench's extra loss (28.1)."""
    why = trench_loss(gv, st)
    if not why:
        return st, out
    st = dict(st, losses=dict(st["losses"], att=int(st["losses"]["att"]) + 1), trench=why)
    out = dict(out, trench=why)
    return st, out


# ── 28.1.1, 28.1.4: a battle for a trench space won ──────────────────────────

def trench_won(gv: dict, st: dict) -> dict:
    """The attacker won a battle for a trench space (the Great War, "gw" in ie_auto) and units
    of the main defense force are left there: the marker's state after it (28.1.1), and whether
    the defender stays (trench_hold: no retreat, the fort stands, no 18.8 extra) or, the
    advantage already the winner's, retreats as after any battle. The state's Defender is the
    side that holds the space (controls or occupied it before the trench battle)."""
    if not trench_loss(gv, st):
        return st
    from ... import ie_tracks as T
    from . import battle as B
    from . import gw as G
    from .control import control
    dfn = st["dfn"]
    board, ms = T.board(), [m for m in gv.get("ie_markers") or [] if isinstance(m, dict)]
    left = [u for u in B.keyed(board, ms, dfn) if u["power"] in set(st.get("def_powers") or [])]
    side = lineup(gv, st.get("attacker"))
    if side is None:
        return st
    role = "defender" if control(ms).holder(dfn) in side[0] else "attacker"
    st = dict(st, keep_fort=True) if role == "defender" else st
    if not left:
        return dict(st, wiped=True)                    # 28.1.4: the main defense force eliminated: a normal victory
    now = next((t["state"] for t in G.trench_battles(ms) if t["space"] == dfn), None)
    if now == role:
        return st                                      # the advantage was the winner's: the loser retreats
    if now is None and len(G.trench_battles(ms)) >= G.TRENCH_MAX:
        return dict(st, no_marker=True)                # READING (E-7): no marker left, no trench battle: a retreat
    new = role if now in (None, "deadlock") else "deadlock"
    return dict(st, trench_hold=new, step="done" if st.get("inside") else "advance")


def stand(gv: dict, st: dict) -> dict:
    """They Shall Not Pass (IE-306): the losers of a battle the attacker won stay in the space, both sides in
    it from now on: a trench battle with the winner's advantage (28.1.1)."""
    from .control import control
    side = lineup(gv, st.get("attacker"))
    mine = side is not None and control(gv.get("ie_markers") or []).holder(st["dfn"]) in side[0]
    return dict(st, trench_hold="defender" if mine else "attacker", keep_fort=True,
                step="done" if st.get("inside") else "advance")


def trench_marker(markers: list, sid: str, state: Optional[str]) -> bool:
    """In place: the space's trench battle marker in this state (None: off). Whether it could."""
    from . import gw as G
    m = next((x for x in markers if x.get("type") == "trench_battle" and x.get("space") == sid), None)
    if state is None:
        if m is not None:
            markers[:] = [x for x in markers if x is not m]
        return m is not None
    if m is None:
        if len(G.trench_battles(markers)) >= G.TRENCH_MAX:
            return False
        markers.append({"kind": "piece", "type": "trench_battle", "space": sid, "face": G.TRENCH_STATES.index(state)})
    else:
        m["face"] = G.TRENCH_STATES.index(state)
    return True


# ── 4. 19.11 after a land battle won ─────────────────────────────────────────

def after_battle(c, war: dict, bst: dict) -> List[str]:
    """war_moves.after_land_battle: the attacker won and its units stand in the port; the
    defender's ships there are displaced (19.11) and attack (J-9). The journal's notes."""
    res = bst.get("result") or {}
    att, dfn = bst.get("att"), bst.get("dfn")
    if res.get("victor") != "att" or not dfn or (att == dfn and not bst.get("inside")) or bst.get("cancelled"):
        return []
    gv = c.game.game_variables or {}
    from .relations import ENEMY, relations
    rel = relations(gv)
    b = rel.board
    who = (war.get("impulse") or {}).get("power") or bst.get("attacker")
    if dfn not in b.spaces or not who:
        return []
    ports = b.ports(dfn, rel.ctl.suez_built)
    if not ports:
        return []
    mine = [u for u in rel.ctl.units(dfn) if u["group"] in ("army", "ec", "ef")
            and (u["power"] == who or u["power"] in rel.allied_minors(who))]
    ships = [u for u in rel.ctl.units(dfn) if u["group"] == "naval" and u["power"]
             and rel.relation(who, u["power"]) == ENEMY]
    if not mine or not ships:
        return []
    box = att if bst.get("amphibious") and att in ports else ports[0]
    from . import war_moves as WM
    nm, bnm = WM._cap(b.spaces[dfn].get("name") or dfn), (b.seas.get(box) or {}).get("name") or box
    owners = sorted({u["power"] for u in ships})
    actors = sorted({p if p in PLAYERS else next((q for q in PLAYERS if p in rel.allied_minors(q)), None)
                     for p in owners} - {None})
    if not SEQ.auto(gv, feature(war)):
        war.setdefault("j9", []).append({"port": dfn, "box": box, "actors": actors})
        return [f"the enemy ships in {nm} are displaced to the {bnm} and attack there (19.11): the table moves them "
                "and starts the naval battle"]
    from . import war_extra as EXTRA
    if EXTRA.on(gv, war):                    # a port on two boxes: the ships' owner says which one
        box = EXTRA.displace_ships(c, war, rel, dfn, ships, att if bst.get("amphibious") else None)
        if box is None:
            return [f"the enemy ships in {nm} are displaced (19.11): their owner says to which box"]
        bnm = (b.seas.get(box) or {}).get("name") or box
    ms = [copy.deepcopy(m) for m in gv.get("ie_markers") or []]
    for u in ships:
        ms[u["i"]]["space"] = box
    WM._save_markers(c, ms)
    notes = [f"the enemy ships in {nm} displaced to the {bnm} (19.11)"]
    if EXTRA.auto(gv, war):
        EXTRA.attack(c, dfn, box, owners, notes)
        return notes
    rel = relations(c.game.game_variables or {})
    for a in actors:
        if not WM._player_of(c, a):
            notes.append(f"{WM._cap(WM._who(a))}'s displaced ships attack in the {bnm} (19.11): the table fights it")
            continue
        enemies = sorted({u["power"] for u in rel.enemy_units(a, box) if u["group"] == "naval"} & set(PLAYERS))
        if enemies and not (c.game.game_variables or {}).get("ie_naval"):
            WM._start_naval(c, a, box, enemies, dfn, no_avoid=True)
            notes.append(f"{WM._cap(WM._who(a))}'s displaced ships attack in the {bnm} (19.11)")
    return notes

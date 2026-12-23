"""Imperial Elegy, phases IE-5 and IE-7: what the war's battles still left to the table
(docs/CASTLE_IE_REGLAS_DISENO.md, IE-5 and IE-7, "Avance" of 22 December). Small hooks that
deck_engine's land battle and war_moves call; each returns at once outside its case.

  1. K-3 (5.6.2) in battle: an army with no LoC fights at -1 and gives no support. In a
     server-run war's maneuver (or the Great War's Maneuver Step) the battle's view takes the
     -1 off the side whose main force holds such an army, and leaves the support it would give
     out of the support options (so the declaration refuses it).
  2. (Professional Army, 33.2, is a national characteristic: not here; the amphibious example's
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
  - the trench's extra loss (28.1) goes with any land battle on a trench space but one within
    a space (28.1.2's trench battle: the table types it in).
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
    # 3. the Great War's trench battles: support from a trench battle space is halved (28.1.3)
    if war.get("kind") == "gw":
        from . import gw as G
        tb = {t["space"] for t in G.trench_battles(gv.get("ie_markers") or [])}
        for side in ("att", "def"):
            for o in support.get(side) or []:
                if o.get("space") in tb and TRENCH_HALF not in (o.get("why_half") or []):
                    o["why_half"] = list(o.get("why_half") or []) + [TRENCH_HALF]
    return mods, support


def trench_loss(gv: dict, st: dict) -> Optional[str]:
    """28.1: the attacker of a trench space takes one more loss (the Great War, from GW turn 1;
    not a battle within one space). The reason, or None."""
    war = _war(gv) if isinstance(gv, dict) else None
    if not war or war.get("kind") != "gw" or not SEQ.auto(gv, "gw") or not gv.get("great_war"):
        return None
    att, dfn = st.get("att"), st.get("dfn")
    if not dfn or att == dfn:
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


# ── 4. 19.11 after a land battle won ─────────────────────────────────────────

def after_battle(c, war: dict, bst: dict) -> List[str]:
    """war_moves.after_land_battle: the attacker won and its units stand in the port; the
    defender's ships there are displaced (19.11) and attack (J-9). The journal's notes."""
    res = bst.get("result") or {}
    att, dfn = bst.get("att"), bst.get("dfn")
    if res.get("victor") != "att" or not dfn or att == dfn:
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
    ms = [copy.deepcopy(m) for m in gv.get("ie_markers") or []]
    for u in ships:
        ms[u["i"]]["space"] = box
    WM._save_markers(c, ms)
    notes = [f"the enemy ships in {nm} displaced to the {bnm} (19.11)"]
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

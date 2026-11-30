"""IE: land battles (18.0), apart from the database (Phase 2, PR 7c-1a;
docs/CASTLE_FASE2_DISENO.md section 15). The rulebook 5.1, 5.3, 18.1 to 18.8,
33.2.2, 33.5 and the stability rows of the player displays.

What the server works out from the map, for both sides:
  - the main forces: every unit in the attacking space (the active player's
    and those stacked with it) and in the defending space (or, attacking rebels
    in one's own space, the rebels there); the main attacker is the active
    player; the main defender a player with units there (its players choose
    which), else the power with most armies;
  - firepower (5.1): a full army 2, a reduced one 1; an EF 2 against rebels and
    EFs only, 0 against any other army; a fort its level, for the defender;
  - the land combat modifiers (18.2.1): low stability (the worst of the
    player powers in the main force, from their display; Indian armies only if
    India is unstable, Arab armies on the Arab row; minor powers alone never),
    attacking along a difficult or severe connection -1, only reduced armies -1
    (not when defending in a fort);
  - the support each side may give (18.3): from at most two spaces adjacent to
    the attacking or the defending space, not only through red (severe)
    connections; all armies of a space adjacent to both, one otherwise; half FP
    (once, the stack's total rounded up) only through difficult connections,
    from another power than the main one, or into, from or through a Russian
    home space (33.5 Endless Space).
Each side then declares its support (the attacker first), commits an elite
unit (+1) and adds what the map cannot know (cards, Jihad, broken LoC,
amphibious landing, exhausted manpower); the server rolls both dice
(verifiable), Machine Guns making 1s and 2s into 3s for non-rebels, and reads
the CRT, with Hydraulic Recoil's asterisks. Losses, retreat and advance are
still done on the map by the players (PR 7c-1b).
"""
import math
from typing import Dict, List, Optional, Set, Tuple

from ...hand_sizes import IE_PLAYERS, _ie_control_of

RED = ("severe", "xmap", "tsrr")              # 18.3.1: no support through them
SUPPORT_SPACES = 2

# the stability rows of the displays: battle modifier by stability
BM = {0: -2, 1: -1, 2: -1}
OT_BM = {0: -2, 1: -2, 2: -1}
OT_ARAB_BM = {0: -2, 1: -2, 2: -2, 3: -1}

# the CRT (18.4): differential (attacker's total minus defender's) → losses att/def, victor, marks
def crt(diff: int) -> dict:
    if diff >= 4:
        return {"att": 0, "def": 2, "victor": "att", "decisive": True, "mark": "*"}
    if diff == 3:
        return {"att": 1, "def": 2, "victor": "att", "decisive": False, "mark": "*"}
    if diff == 2:
        return {"att": 1, "def": 1, "victor": "att", "decisive": False, "mark": "*"}
    if diff in (0, 1):
        return {"att": 1, "def": 1, "victor": "att", "decisive": False, "mark": "**"}
    if diff == -1:
        return {"att": 1, "def": 1, "victor": "def", "decisive": False, "mark": "**"}
    if diff == -2:
        return {"att": 1, "def": 1, "victor": "def", "decisive": False, "mark": "*"}
    if diff == -3:
        return {"att": 2, "def": 1, "victor": "def", "decisive": False, "mark": "*"}
    return {"att": 2, "def": 0, "victor": "def", "decisive": True, "mark": "*"}


def with_recoil(r: dict, recoil: bool) -> dict:
    """18.4: with Hydraulic Recoil, ** gives both sides +1 loss; * lets the victor
    choose to inflict +1 loss on both sides."""
    r = dict(r)
    r["both_plus_one"] = bool(recoil and r["mark"] == "**")
    r["victor_may_add"] = bool(recoil and r["mark"] == "*")
    if r["both_plus_one"]:
        r["att"] += 1
        r["def"] += 1
    return r


# ── the map ──────────────────────────────────────────────────────────────────

def _edges(board: dict) -> Dict[Tuple[str, str], str]:
    if "_ekind" not in board:
        k = {}
        for e in board.get("edges_raw", []):
            k[(e["a"], e["b"])] = k[(e["b"], e["a"])] = e["kind"]
        board["_ekind"] = k
    return board["_ekind"]


def edge(board: dict, a: str, b: str) -> Optional[str]:
    return _edges(board).get((a, b))


def piece(board: dict, m: dict) -> dict:
    return board["pieces"].get(m.get("type")) or {}


def is_rebel(board: dict, markers: list, m: dict) -> bool:
    pc = piece(board, m)
    if pc.get("power") == "rebels" or pc.get("alwaysRebel"):
        return True
    return bool(pc.get("minor") and any(x.get("type") == "woi" and x.get("space") == m.get("space") for x in markers))


def power_of(board: dict, m: dict) -> Optional[str]:
    return piece(board, m).get("power")


def units(board: dict, markers: list, space: str) -> List[dict]:
    """The land units in a space: armies, ECs, EFs (with their index in markers)."""
    out = []
    for i, m in enumerate(markers):
        if m.get("space") != space:
            continue
        g = piece(board, m).get("group")
        if g in ("army", "ec", "ef"):
            out.append(dict(m, _i=i, _group=g))
    return out


def fort_level(markers: list, space: str) -> int:
    f = next((m for m in markers if m.get("space") == space and m.get("type") in ("fort", "uk_india_fort")), None)
    return int(f.get("face") or 0) + 1 if f else 0


def army_fp(m: dict) -> int:
    return 1 if int(m.get("face") or 0) == 1 else 2


def force(board: dict, markers: list, space: str, rebels: Optional[bool] = None) -> List[dict]:
    """The units of a main force; rebels=True only the rebels, False none of them."""
    out = []
    for u in units(board, markers, space):
        r = is_rebel(board, markers, u)
        if rebels is None or r == rebels:
            out.append(dict(u, _rebel=r, _power=power_of(board, u)))
    return out


def has_non_rebel_army(f: List[dict]) -> bool:
    return any(u["_group"] == "army" and not u["_rebel"] for u in f)


def firepower(f: List[dict], enemy: List[dict]) -> int:
    ef_fp = 0 if has_non_rebel_army(enemy) else 2
    return sum(army_fp(u) if u["_group"] == "army" else ef_fp if u["_group"] == "ef" else 0 for u in f)


def _track(markers: list, t: str) -> Optional[int]:
    m = next((x for x in markers if x.get("type") == t), None)
    s = str((m or {}).get("space") or "")
    return int(s.rsplit(".", 1)[1]) if s.rsplit(".", 1)[-1].isdigit() else None


def stability_modifier(board: dict, markers: list, f: List[dict]) -> Tuple[int, Optional[str]]:
    """The worst stability battle modifier among the player armies of a main force
    (18.2.1): (modifier, why)."""
    worst, why = 0, None
    india_unstable = any(m.get("type") == "uk_india" and int(m.get("face") or 0) == 1 for m in markers)
    for u in f:
        p = u["_power"]
        if u["_group"] != "army" or p not in IE_PLAYERS:
            continue
        pc = piece(board, u)
        if p == "uk" and pc.get("indian") and not india_unstable:
            continue
        st = _track(markers, f"{p}_stability")
        if st is None:
            continue
        table = (OT_ARAB_BM if pc.get("arab") else OT_BM) if p == "ottoman" else BM
        v = table.get(st, 0)
        if v < worst:
            worst, why = v, f"{p} stability {st}" + (" (Arab armies)" if p == "ottoman" and pc.get("arab") else "")
    return worst, why


def main_defender(board: dict, f: List[dict]) -> Tuple[Optional[str], List[str]]:
    """(default main defender, the player powers who may be chosen) (18.1.2)."""
    players = sorted({u["_power"] for u in f if u["_power"] in IE_PLAYERS}, key=IE_PLAYERS.index)
    armies: Dict[str, int] = {}
    for u in f:
        if u["_group"] == "army":
            armies[u["_power"]] = armies.get(u["_power"], 0) + 1
    total = sum(armies.values())
    minors = [p for p, n in armies.items() if p not in IE_PLAYERS and n * 2 > total]
    if minors:
        return minors[0], players
    if players:
        return max(players, key=lambda p: armies.get(p, 0)), players
    return (max(armies, key=armies.get) if armies else (f[0]["_power"] if f else None)), players


def modifiers(board: dict, markers: list, att: str, dfn: str, af: List[dict], df: List[dict]) -> Dict[str, list]:
    """The land combat modifiers of each side the map shows: {'att': [(label, v)], 'def': [...]}."""
    out = {"att": [], "def": []}
    out["att"].append(("Firepower", firepower(af, df)))
    out["def"].append(("Firepower", firepower(df, af)))
    lvl = fort_level(markers, dfn) if dfn != att else 0
    if lvl:
        out["def"].append((f"Fort (level {lvl})", lvl))
    for side, f in (("att", af), ("def", df)):
        if not any(u["_power"] in IE_PLAYERS for u in f):
            continue                                       # a minor power alone: never
        v, why = stability_modifier(board, markers, f)
        if v:
            out[side].append((f"Low stability ({why})", v))
    k = edge(board, att, dfn)
    if k and k != "clear":
        out["att"].append((f"Attacking along a {k} connection", -1))
    for side, f in (("att", af), ("def", df)):
        armies = [u for u in f if u["_group"] == "army"]
        if armies and all(int(u.get("face") or 0) == 1 for u in armies) and not (side == "def" and lvl):
            out[side].append(("Only reduced armies", -1))
    return out


# ── support (18.3) ───────────────────────────────────────────────────────────

def _ok_edge(k: Optional[str]) -> bool:
    return k is not None and k not in RED


def support_options(board: dict, markers: list, att: str, dfn: str, side: str, main_power: str,
                    exclude: Set[str]) -> List[dict]:
    """The spaces that may support one side: [{'space', 'both', 'max', 'half', 'why_half',
    'armies': [{'i', 'type', 'power', 'fp'}]}]. exclude: powers that are not on this side
    (the other side's main forces)."""
    by_id = board["by_id"]
    ru_home = lambda s: (by_id.get(s) or {}).get("home") == "russia"
    out = []
    for sid in board["by_id"]:
        if sid in (att, dfn):
            continue
        ka, kd = edge(board, sid, att), edge(board, sid, dfn)
        to_a, to_d = _ok_edge(ka), _ok_edge(kd)
        if not (to_a or to_d):
            continue
        armies = [u for u in units(board, markers, sid) if u["_group"] == "army"
                  and not is_rebel(board, markers, u) and power_of(board, u) not in exclude]
        if not armies:
            continue
        both = to_a and to_d
        kinds = [k for k, ok in ((ka, to_a), (kd, to_d)) if ok]
        why = []
        if all(k == "difficult" for k in kinds):
            why.append("only through difficult connections")
        if ru_home(sid) or ru_home(att) or ru_home(dfn):
            why.append("a Russian home space (Endless Space)")
        out.append({"space": sid, "both": both, "max": len(armies) if both else 1, "why_half": why,
                    "armies": [{"type": u["type"], "power": power_of(board, u), "fp": army_fp(u)}
                               for u in armies]})
    out.sort(key=lambda s: s["space"])
    return out


def support_fp(option: dict, chosen: List[int], main_power: str) -> Tuple[int, bool]:
    """The FP the chosen armies of one space give, and whether halved (18.3.2: once,
    the stack's total rounded up)."""
    picked = [a for a in option["armies"] if a["type"] in chosen]
    if option["why_half"]:
        return math.ceil(sum(a["fp"] for a in picked) / 2), True
    halved = sum(a["fp"] for a in picked if a["power"] != main_power)
    full = sum(a["fp"] for a in picked if a["power"] == main_power)
    return full + math.ceil(halved / 2), bool(halved)


def check_support(options: List[dict], decl: Dict[str, List[str]], main_power: str) -> Tuple[int, List[dict]]:
    """Validate a side's support declaration {space: [army types]}: (FP, detail)."""
    decl = {s: list(v) for s, v in (decl or {}).items() if v}
    if len(decl) > SUPPORT_SPACES:
        raise ValueError("At most two spaces can support each side (18.3)")
    by = {o["space"]: o for o in options}
    total, detail = 0, []
    for s, idx in decl.items():
        o = by.get(s)
        if not o:
            raise ValueError(f"{s} cannot support this battle")
        if len(set(idx)) > o["max"] or any(i not in {a["type"] for a in o["armies"]} for i in idx):
            raise ValueError(f"Only {o['max']} army can support from {s}: it is adjacent to only one of the spaces (18.3.1)"
                             if o["max"] == 1 else f"Those armies cannot support from {s}")
        fp, half = support_fp(o, idx, main_power)
        total += fp
        detail.append({"space": s, "armies": sorted(set(idx)), "fp": fp, "half": half})
    return total, detail


def elites(board: dict, f: List[dict]) -> List[dict]:
    """The units of a main force that may be committed for +1 (18.2.1): ECs, elite
    colonial EFs and the Zouaves."""
    return [{"type": u["type"]} for u in f
            if u["_group"] == "ec" or u["type"].endswith("_colef") or u["type"] == "france_zouave"]


def roll(att_die: int, def_die: int, att_total: int, def_total: int, machine_guns: bool,
         att_rebel: bool, def_rebel: bool) -> dict:
    """Both dice; the strength differential goes to the side ahead (18.2)."""
    a = max(3, att_die) if machine_guns and not att_rebel else att_die
    d = max(3, def_die) if machine_guns and not def_rebel else def_die
    bdrm = att_total - def_total
    diff = (a + max(0, bdrm)) - (d + max(0, -bdrm))
    return {"att_die": att_die, "def_die": def_die, "att_roll": a, "def_roll": d, "bdrm": bdrm, "diff": diff}

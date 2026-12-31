"""Imperial Elegy, phase IE-2 part b: the influence side of the peacetime CP actions
(docs/CASTLE_IE_REGLAS_DISENO.md section 7, IE-2; catalogue F-1, F-3 to F-5, G-6,
G-9, G-10, G-14), as real server actions that spend from the impulse's CP ledger.

  influence_place        place an influence marker (12.5, 12.5.1, 12.5.2)       1 CP
  diplomacy_place        place a diplomacy marker in a minor power (12.5.3)     1 CP
  influence_remove       remove an influence marker (12.6)                      1 CP
  diplomacy_remove       remove a diplomacy marker (12.6)                       1 CP
  mpit                   add influence on the Major Power Influence Track       1-4 CP
                         (8.5, 12.7): any power's marker, any direction
  minor_alliance         flip one's diplomacy marker to its ally side (12.8)    3 CP
  minor_alliance_remove  flip another player's ally marker back (12.9)          4 CP, 3 with
                         naval supremacy (12.9.1, IE-R13)
  au_grant_rights        Austria: grant one nationality rights (33.4)           3 CP
  au_citizenship         Austria: attempt to expand citizenship, one die (33.4) 3 CP
  au_incorporate         Austria: control of an allied minor that has a         3 CP
                         nationality with full citizenship (33.4)

IE-R9 (decided 22 Dec 2026): one placement an impulse in all, influence OR
diplomacy, and one removal an impulse, influence OR diplomacy; the MPIT is not
limited (12.7).

The board is game_variables.ie_markers, written exactly as ie-map.js writes these
counters (one entry per counter):
  {type: "<power>_infl", space}            influence (face 0, no "face" key);
                                           face 1 is the control side (12.11, 4.7)
  {type: "<power>_dipl", space}            diplomacy (face 0); face 1 is the ally side,
                                           in the space named after the minor (12.5.3, 12.8)
  {type: "<power>_mpit_<ta|te|neutral>", space: "mpit.<power>.<0-10>", face?}
                                           face 1 is the "+10" side (alliances.influence)
  {type: "austria_citizenship", space: "pd.austria.citizenship.<nat>", face?}
                                           face 0 rights granted, face 1 full citizenship
  {type: "austria_stability", space: "pd.austria.stability.<n>"}

Every action: why_not(c, args) -> problems (sequence.problem), the one validator the
impulse menu, the map's panel and the POST all use (P1); apply(c, args) moves the
markers, spends the CP and leaves one journal line ("ie_influence"). The rules are the
group "influence" of game_variables.ie_rules (off / warn / enforce); the CP ledger's own
problems stay in the group "cp". A game without the sequence never reaches this module
(actions.act refuses first); a game without the map in use cannot take these actions
(its markers are moved by hand, and the CP declared as before).

Readings of mine where the rulebook text is not in the repository (marked READING in the
code; listed in the design document, IE-2 "Avance del 22 de diciembre"): the Africa of
12.5.2 and of the Berlin Conference is the Africa submap; "another player's unit" of 12.6
is any unit of a player other than the one acting; the American Civil War is under way
while a Confederate control marker is on the map; Incorporate puts Austrian control
markers in every space of the minor and takes its ally marker off.
"""
import re
from typing import Dict, List, Optional, Tuple

from ...hand_sizes import _ie_control_of, _ie_controls
from ... import ie_tracks as T
from . import alliances as AL
from . import effects as EFF
from . import nonplayer as NP
from . import sequence as SEQ
from . import sequence_db as DB

GROUP = "influence"
PLAYERS = SEQ.ORDER
MPIT_KINDS = ("ta", "te", "neutral")
MPIT_NAMES = {"ta": "Triple Alliance", "te": "Triple Entente", "neutral": "neutral"}
MPIT_TOP = 20                       # a marker shows 0-10, and 10 more on its "+10" side
UNIT_GROUPS = ("army", "ec", "ef", "naval")
NATIONALITIES = ("italian", "polish", "czech", "croat", "hungarian", "romanian", "serbian", "bosnian")
AU_COST = 3                         # 33.4: Grant Rights, Expand Citizenship, Incorporate
CITIZENSHIP_TARGET = 3              # 33.4: one die, a roll of 3 or more, +1 per citizenship granted
CITIZENSHIP_DRM = 2                 # 33.4: -1 stability before rolling for +2

# 12.5.3: a diplomacy marker goes in the space named after the minor. Where the minor's
# space bears another name (as printed), its name here; otherwise the minor's own id.
NAMED_SPACE = {"sardinia": "piedmont", "papal_states": "rome", "two_sicilies": "naples",
               "persia": "qajar_persia", "usa": "the_south", "csa": "the_south"}

# the POST kinds: (the CP ledger's kind, sequence.ACTIONS; the label)
KINDS: Dict[str, Tuple[str, str]] = {
    "influence_place": ("influence", "Place influence (12.5)"),
    "diplomacy_place": ("influence", "Place diplomacy (12.5.3)"),
    "influence_remove": ("remove_influence", "Remove influence (12.6)"),
    "diplomacy_remove": ("remove_influence", "Remove diplomacy (12.6)"),
    "mpit": ("mpit", "Major Power Influence Track (12.7)"),
    "minor_alliance": ("minor_alliance", "Alliance with a minor power (12.8)"),
    "minor_alliance_remove": ("remove_alliance", "Remove a minor power's alliance (12.9)"),
    "au_grant_rights": ("austria_special", "Austria: Grant Rights (33.4)"),
    "au_citizenship": ("austria_special", "Austria: Expand Citizenship (33.4)"),
    "au_incorporate": ("austria_special", "Austria: Incorporate (33.4)"),
}
# the ledger kinds these actions now pay for: no longer declared by hand where the map is in use
LEDGER_KINDS = frozenset(k for k, _l in KINDS.values())
ONCE_PLACE, ONCE_REMOVE = "influence_place", "influence_remove"


def _p(rule: str, msg: str, reading: bool = False) -> dict:
    return SEQ.problem(rule, GROUP, msg, reading=reading)


def _hard(rule: str, msg: str) -> dict:
    return SEQ.problem(rule, GROUP, msg, hard=True)


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


# ── reading the board ────────────────────────────────────────────────────────

def map_on(gv: dict) -> bool:
    return bool(gv.get("ie_board")) and isinstance(gv.get("ie_markers"), list)


def markers_of(gv: dict) -> List[dict]:
    return [m for m in (gv.get("ie_markers") or []) if isinstance(m, dict)]


def _pieces() -> dict:
    return T.board()["pieces"]


def _group(t: str) -> str:
    return (_pieces().get(t) or {}).get("group", "marker")


def _owner(t: str) -> Optional[str]:
    return (_pieces().get(t) or {}).get("power")


def _count(t: str) -> int:
    return int((_pieces().get(t) or {}).get("count") or 1)


def space(sid) -> Optional[dict]:
    return T.board()["by_id"].get(sid) if isinstance(sid, str) else None


def name(sid: Optional[str]) -> str:
    sp = space(sid)
    return sp["name"] if sp else str(sid or "?")


def power_name(p: Optional[str]) -> str:
    return T._name(p) if p else "nobody"


def face(m: dict) -> int:
    return int(m.get("face") or 0)


def _set_face(m: dict, f: int) -> None:
    if f:
        m["face"] = f
    else:
        m.pop("face", None)


def control(markers: list, sid: str) -> Optional[str]:
    return _ie_control_of(markers, sid)


def minor_of(markers: list, sid: str) -> Optional[str]:
    """The minor power that controls this space (4.7: its colours, its control marker,
    an independent minor power marker), or None."""
    who = control(markers, sid)
    return who if who and who not in PLAYERS and who != "rebels" else None


def minor_spaces(markers: list, minor: str) -> List[str]:
    if minor in PLAYERS or minor == "rebels":
        return []
    who = _ie_controls(markers)
    return [s["id"] for s in T.board()["spaces"] if who.get(s["id"]) == minor]


def named_space(markers: list, minor: str) -> Optional[str]:
    """The space named after the minor (12.5.3), where its diplomacy and ally markers go."""
    spaces = minor_spaces(markers, minor)
    for cand in (NAMED_SPACE.get(minor), minor):
        if cand in spaces:
            return cand
    want = power_name(minor).lower()
    for s in spaces:
        if name(s).lower() == want:
            return s
    return spaces[0] if len(spaces) == 1 else None


def at(markers: list, sid: str, t: str, f: Optional[int] = None) -> List[dict]:
    return [m for m in markers if m.get("space") == sid and m.get("type") == t and (f is None or face(m) == f)]


def influence_at(markers: list, sid: str) -> List[Tuple[str, dict]]:
    """The influence markers (face 0) in a space: [(their player, marker)]."""
    return [(_owner(m["type"]), m) for m in markers
            if m.get("space") == sid and _group(m.get("type")) == "influence" and face(m) == 0
            and _owner(m.get("type")) in PLAYERS]


def diplomacy_at(markers: list, sid: str, f: Optional[int] = None) -> List[Tuple[str, dict]]:
    return [(_owner(m["type"]), m) for m in markers
            if m.get("space") == sid and _group(m.get("type")) == "diplomacy" and (f is None or face(m) == f)]


def allies_of(markers: list, minor: str) -> List[Tuple[str, dict]]:
    """Who is allied with the minor: [(player, its ally marker)] (12.8: in a space of the minor)."""
    out = []
    for m in markers:
        if _group(m.get("type")) == "diplomacy" and face(m) == 1 and minor_of(markers, m.get("space")) == minor:
            out.append((_owner(m["type"]), m))
    return out


def units_of_others(markers: list, sid: str, power: str) -> List[str]:
    """The players other than `power` with a unit (army, EC, EF, naval unit) in the space."""
    pieces = _pieces()
    out = set()
    for m in markers:
        if m.get("space") != sid or _group(m.get("type")) not in UNIT_GROUPS:
            continue
        who = T.fleet_power(markers, m, pieces) if _group(m.get("type")) == "naval" else _owner(m.get("type"))
        if who in PLAYERS and who != power:
            out.add(who)
    return SEQ.order_of(out)


def civil_war(markers: list) -> bool:
    """READING: the American Civil War (IE-032) is under way while a Confederate States
    control marker is on the map (the card puts the CSA there)."""
    return any(m.get("type") == "m_csa_control" for m in markers)


def naval_units(markers: list, box: str, who: str) -> int:
    pieces = _pieces()
    return sum(1 for m in markers if m.get("space") == box and _group(m.get("type")) == "naval"
               and T.fleet_power(markers, m, pieces) == who)


def naval_supremacy(markers: list, power: str, minor: str, ally: str) -> Optional[str]:
    """12.9.1 as IE-R13 reads it (proposal of 22 Dec 2026, in force until the table says
    otherwise): the minor's own port (the space with its alliance marker, 12.5.3; with
    several ports, any one) touches a naval box where `power` has more naval units than
    the minor's ally. Returns how (for the journal), or None."""
    spaces = minor_spaces(markers, minor)
    first = [m.get("space") for p, m in allies_of(markers, minor) if p == ally]
    ports = [s for s in (first + spaces) if (space(s) or {}).get("ports")]
    seen = set()
    for s in ports:
        for box in space(s)["ports"]:
            if (s, box) in seen:
                continue
            seen.add((s, box))
            mine, theirs = naval_units(markers, box, power), naval_units(markers, box, ally)
            if mine > theirs:
                sea = next((z for z in T.board()["seas"] if z["id"] == box), {})
                return f"{name(s)} on the {sea.get('name', box)} ({mine} naval units to {theirs})"
    return None


def mpit_value(markers: list, target: str, kind: str) -> Optional[int]:
    m = next((x for x in markers if x.get("type") == f"{target}_mpit_{kind}"), None)
    if not m or not re.match(rf"^mpit\.{re.escape(target)}\.\d+$", m.get("space") or ""):
        return None
    return AL.influence(markers, target)[kind]


def mpit_targets(markers: list) -> List[str]:
    return list(PLAYERS) + (["italy"] if AL.italy_unified(markers) else [])


def citizenship(markers: list) -> Dict[str, int]:
    """{nationality: 0 rights granted | 1 full citizenship} on Austria's display."""
    out = {}
    for m in markers:
        g = re.match(r"^pd\.austria\.citizenship\.(\w+)$", m.get("space") or "")
        if m.get("type") == "austria_citizenship" and g and g.group(1) in NATIONALITIES:
            out[g.group(1)] = max(out.get(g.group(1), 0), face(m))
    return out


def minor_nationalities(markers: list, minor: str) -> List[str]:
    out = []
    for s in minor_spaces(markers, minor):
        sp = space(s) or {}
        for n in list(sp.get("nat") or []) + (["italian"] if sp.get("unif") == "italy" else []):
            if n in NATIONALITIES and n not in out:
                out.append(n)
    return out


def stability(markers: list, p: str) -> Optional[int]:
    return T._track_at(markers, f"{p}_stability")


# ── the ledger and the rules every action shares ─────────────────────────────

def _gv(c) -> dict:
    return c.gv


def _st(c) -> Optional[dict]:
    return c.st()


def _base(c, cost: int) -> Tuple[List[dict], Optional[List[dict]]]:
    """(problems, markers): the map in use, and the CP ledger (sequence.spend_problems:
    your own impulse open, the CP left, the CP Chain's single action). markers is None
    when the map is off (then nothing else can be judged)."""
    gv = _gv(c)
    if not map_on(gv):
        return [_hard("12.1", "The map is not in use in this game: its markers are moved by hand "
                              "(note the CP spent instead)")], None
    out = SEQ.spend_problems(_st(c), c.power, "other", cost)
    return out, markers_of(gv)


def _once(c, key: str) -> bool:
    o = SEQ.open_impulse(_st(c)) or {}
    return bool((o.get("once") or {}).get(key))


def _sid(args: dict) -> Optional[str]:
    s = args.get("space")
    return s if isinstance(s, str) and space(s) else None


# ── 12.5: place influence ────────────────────────────────────────────────────

def loc_problems(markers: list, power: str, sid: str, gv: dict = None) -> List[dict]:
    """Catalogue F-2 (12.5.1, IE-R10): influence in an uncontrolled space needs a LoC, traced
    by games/ie/loc.py (IE-3), with the game's readings (ie_rules["loc"]). A soft problem in
    the group "influence": it warns or refuses as the game says, never the moderator."""
    from . import loc as LOC
    ok, why = LOC.influence_ok(dict(gv or {}, ie_markers=markers), power, sid)
    return [] if ok else [_p("12.5.1", why, reading=True)]


def influence_place_why_not(c, args: dict) -> List[dict]:
    out, ms = _base(c, 1)
    if ms is None:
        return out
    sid = _sid(args)
    if sid is None:
        return out + [_hard("12.5", "Choose a space of the map")]
    p = c.power
    if at(ms, sid, f"{p}_infl", 0):
        return out + [_hard("12.5", f"Your influence is in {name(sid)} already")]
    if _once(c, ONCE_PLACE):
        out.append(_p("12.5", "One influence or diplomacy marker is placed an impulse (12.5; IE-R9)"))
    who = control(ms, sid)
    if who:
        out.append(_p("12.5.1", f"{name(sid)} is controlled by {power_name(who)}: influence goes only in "
                                "uncontrolled spaces (12.5.1)"))
    others = [q for q, _m in influence_at(ms, sid) if q != p]
    if others:
        out.append(_p("12.5.1", f"{_cap(power_name(others[0]))} has influence in {name(sid)}: one player a "
                                "space (12.5.1)"))
    if (space(sid) or {}).get("outOfPlay"):
        out.append(_p("3.4.5", f"{name(sid)} is out of play (3.4.5)"))
    if (space(sid) or {}).get("map") == "africa" and not EFF.active(_gv(c), "berlin_conference"):
        # READING: the Africa submap (North Africa, on the main map, is not included)
        held = [m for m in ms if m.get("type") == f"{p}_infl" and face(m) == 0
                and (space(m.get("space")) or {}).get("map") == "africa"]
        if held:
            out.append(_p("12.5.2", f"One influence marker a player on the Africa map until the Berlin "
                                    f"Conference (12.5.2): yours is in {name(held[0].get('space'))}", reading=True))
    if not who:
        out += loc_problems(ms, p, sid, _gv(c))
    from . import national as NAT       # R-2: India uncontrollable after its independence (33.2.2)
    return out + NAT.india_problems(_gv(c), sid, GROUP)


def influence_place_apply(c, args: dict) -> dict:
    sid = _sid(args)
    ms = markers_of(_gv(c))
    m = {"kind": "piece", "type": f"{c.power}_infl", "space": sid}
    ms.append(m)
    return _commit(c, "influence_place", 1, ms, f"placed influence in {name(sid)}", once=ONCE_PLACE,
                   data={"space": sid})


# ── 12.5.3: place diplomacy ──────────────────────────────────────────────────

def _japan_in(ms: list) -> bool:
    """3.4.6, IE-072. The army and the squadron it came with may be gone: whatever else of Japan's tells it too."""
    from . import control as C
    from . import nonplayer as NP
    ctl = C.Control(ms, C.real())
    return NP.in_game(ctl, "japan") or any(m.get("type") == "m_japan_control" or (
        m.get("space") == "japan" and str(m.get("type")).endswith("_dipl")) for m in ms)


def diplomacy_place_why_not(c, args: dict) -> List[dict]:
    out, ms = _base(c, 1)
    if ms is None:
        return out
    sid = _sid(args)
    if sid is None:
        return out + [_hard("12.5.3", "Choose the space of a minor power")]
    p, t = c.power, f"{c.power}_dipl"
    if at(ms, sid, t):
        return out + [_hard("12.5.3", f"Your diplomacy or ally marker is in {name(sid)} already")]
    if sum(1 for m in ms if m.get("type") == t) >= _count(t):
        return out + [_hard("4.2", f"All your {_count(t)} diplomacy markers are on the map (4.2)")]
    if _once(c, ONCE_PLACE):
        out.append(_p("12.5", "One influence or diplomacy marker is placed an impulse (12.5; IE-R9)"))
    minor = minor_of(ms, sid)
    if not minor:
        who = control(ms, sid)
        return out + [_p("12.5.3", f"{name(sid)} is not a minor power's space ({'controlled by ' + power_name(who) if who else 'uncontrolled'}): "
                                   "diplomacy goes only in minor powers (12.5.3)")]
    named = named_space(ms, minor)
    if named and named != sid:
        out.append(_p("12.5.3", f"{_cap(power_name(minor))}'s diplomacy marker goes in {name(named)}, the space "
                                "named after it (12.5.3)"))
    from . import card_rules as CR
    south = sid == CR.THE_SOUTH and CR.civil_war(_gv(c))        # IE-032: "Both the UK and FR may place" one there
    others = [q for q, _m in diplomacy_at(ms, named or sid) if q != p]
    if others and not south:
        out.append(_p("12.5.3", f"{_cap(power_name(others[0]))} has a diplomacy marker in {name(named or sid)}: "
                                "one player a space (12.5.3)"))
    elif allies_of(ms, minor):
        out.append(_p("12.8", f"{_cap(power_name(minor))} is allied with {power_name(allies_of(ms, minor)[0][0])} "
                              "(12.8: one player a minor)", reading=True))
    if minor == "japan" and CR.on(_gv(c)) and not _japan_in(ms):
        out.append(_p("3.4.6", "Japan is not in the game before the Meiji Restoration (3.4.6, IE-072)"))
    if minor == "qing":
        out.append(_p("12.5.3", "Never in Qing China's spaces (12.5.3)"))
    if minor == "italy":
        out.append(_p("12.5.3", "Unified Italy is won over through the MPIT, not with diplomacy (12.5.3, 22.0)"))
    if sid == CR.THE_SOUTH and CR.on(_gv(c)) and (not CR.civil_war(_gv(c)) or p not in CR.SOUTH_POWERS):
        out.append(_p("12.5.3", "Only the UK and France place diplomacy in The South, while the American Civil War lasts "
                                "(IE-032)"))
    elif sid == "the_south" and not civil_war(ms):
        out.append(_p("12.5.3", "The South takes diplomacy only during the American Civil War (12.5.3)", reading=True))
    from . import national as NAT       # R-2: India uncontrollable after its independence (33.2.2)
    return out + NAT.india_problems(_gv(c), sid, GROUP)


def diplomacy_place_apply(c, args: dict) -> dict:
    sid = _sid(args)
    ms = markers_of(_gv(c))
    minor = minor_of(ms, sid)
    ms.append({"kind": "piece", "type": f"{c.power}_dipl", "space": sid})
    return _commit(c, "diplomacy_place", 1, ms,
                   f"placed diplomacy in {name(sid)}{f' ({power_name(minor)})' if minor and name(sid) != power_name(minor) else ''}",
                   once=ONCE_PLACE, data={"space": sid, "minor": minor})


# ── 12.6: remove influence or diplomacy ──────────────────────────────────────

def _whose(args: dict) -> Optional[str]:
    w = args.get("owner")
    return w if w in PLAYERS else None


def influence_remove_why_not(c, args: dict) -> List[dict]:
    out, ms = _base(c, 1)
    if ms is None:
        return out
    sid, owner = _sid(args), _whose(args)
    if sid is None or owner is None or not at(ms, sid, f"{owner}_infl", 0):
        return out + [_hard("12.6", "There is no such influence marker to remove")]
    if _once(c, ONCE_REMOVE):
        out.append(_p("12.6", "One influence or diplomacy marker is removed an impulse (12.6; IE-R9)"))
    who = units_of_others(ms, sid, c.power)
    if who:
        # READING: "another player's unit" is a unit of any player but the one acting
        out.append(_p("12.6", f"{_cap(power_name(who[0]))} has a unit in {name(sid)}: influence is not removed "
                              "from a space holding another player's unit (12.6)", reading=True))
    if (space(sid) or {}).get("map") == "africa" and EFF.active(_gv(c), "berlin_conference"):
        out.append(_p("12.6", "After the Berlin Conference influence in Africa is not removed (12.6, IE-074)", reading=True))
    return out


def influence_remove_apply(c, args: dict) -> dict:
    sid, owner = _sid(args), _whose(args)
    ms = markers_of(_gv(c))
    m = at(ms, sid, f"{owner}_infl", 0)[0]
    ms.remove(m)
    return _commit(c, "influence_remove", 1, ms,
                   f"removed {'its own' if owner == c.power else power_name(owner) + chr(39) + 's'} influence from {name(sid)}",
                   once=ONCE_REMOVE, data={"space": sid, "owner": owner})


def diplomacy_remove_why_not(c, args: dict) -> List[dict]:
    out, ms = _base(c, 1)
    if ms is None:
        return out
    sid, owner = _sid(args), _whose(args)
    if sid is None or owner is None or not at(ms, sid, f"{owner}_dipl"):
        return out + [_hard("12.6", "There is no such diplomacy marker to remove")]
    if not at(ms, sid, f"{owner}_dipl", 0):
        return out + [_hard("12.9", "That marker is on its ally side: an alliance is removed with its own "
                                    "action (12.9)")]
    if _once(c, ONCE_REMOVE):
        out.append(_p("12.6", "One influence or diplomacy marker is removed an impulse (12.6; IE-R9)"))
    return out


def diplomacy_remove_apply(c, args: dict) -> dict:
    sid, owner = _sid(args), _whose(args)
    ms = markers_of(_gv(c))
    ms.remove(at(ms, sid, f"{owner}_dipl", 0)[0])
    return _commit(c, "diplomacy_remove", 1, ms,
                   f"removed {'its own' if owner == c.power else power_name(owner) + chr(39) + 's'} diplomacy from {name(sid)}",
                   once=ONCE_REMOVE, data={"space": sid, "owner": owner})


# ── 12.7: the MPIT ───────────────────────────────────────────────────────────

def _cp(args: dict) -> Optional[int]:
    try:
        return int(args.get("cp"))
    except (TypeError, ValueError):
        return None


def mpit_why_not(c, args: dict) -> List[dict]:
    cp = _cp(args)
    if cp is None or not 1 <= cp <= 4:
        return [_hard("12.7", "The MPIT takes 1 to 4 CP (12.7)")]
    out, ms = _base(c, cp)
    if ms is None:
        return out
    target, kind = args.get("target"), args.get("track")
    if target not in list(PLAYERS) + ["italy"] or kind not in MPIT_KINDS:
        return out + [_hard("12.7", "Choose a power and one of its three influence markers (12.7)")]
    cur = mpit_value(ms, target, kind)
    if cur is None:
        return out + [_hard("12.7", f"{_cap(power_name(target))}'s {MPIT_NAMES[kind]} marker is not on the track")]
    if cur + cp > MPIT_TOP:
        return out + [_hard("12.7", f"{_cap(power_name(target))}'s {MPIT_NAMES[kind]} influence is {cur}: the "
                                    f"marker shows {MPIT_TOP} at most")]
    if target == "italy" and not AL.italy_unified(ms):
        out.append(_p("8.5", "Italy is on the MPIT once it is unified (8.5, 22.0)"))
    return out


def mpit_apply(c, args: dict) -> dict:
    cp, target, kind = _cp(args), args["target"], args["track"]
    ms = markers_of(_gv(c))
    cur = mpit_value(ms, target, kind)
    new = cur + cp
    m = next(x for x in ms if x.get("type") == f"{target}_mpit_{kind}")
    m["space"] = f"mpit.{target}.{new if new <= 10 else new - 10}"
    _set_face(m, 0 if new <= 10 else 1)
    who = "its own" if target == c.power else f"{power_name(target)}'s"
    return _commit(c, "mpit", cp, ms, f"added {cp} to {who} {MPIT_NAMES[kind]} influence on the MPIT ({cur} → {new})",
                   data={"target": target, "track": kind, "from": cur, "to": new})


# ── 12.8: an alliance with a minor ───────────────────────────────────────────

def minor_alliance_why_not(c, args: dict) -> List[dict]:
    out, ms = _base(c, 3)
    if ms is None:
        return out
    sid = _sid(args)
    if sid is None or not at(ms, sid, f"{c.power}_dipl", 0):
        if sid is not None and at(ms, sid, f"{c.power}_dipl", 1):
            return out + [_hard("12.8", f"You are allied there already ({name(sid)})")]
        return out + [_hard("12.8", "An alliance needs your diplomacy marker in the minor power (12.8)")]
    minor = minor_of(ms, sid)
    if not minor:
        return out + [_p("12.8", f"{name(sid)} is not a minor power's space now (12.8)")]
    from . import card_rules as CR
    if sid == CR.THE_SOUTH and CR.on(_gv(c)):
        out.append(_p("IE-032", "The Confederate States' alliance comes with the end of the American Civil War, by its own "
                                "count (IE-032)"))
    others = [q for q, _m in allies_of(ms, minor) if q != c.power]
    if others:
        out.append(_p("12.8", f"{_cap(power_name(minor))} is allied with {power_name(others[0])}: one player a "
                              "minor (12.8)"))
    return out


def minor_alliance_apply(c, args: dict) -> dict:
    sid = _sid(args)
    ms = markers_of(_gv(c))
    minor = minor_of(ms, sid)
    _set_face(at(ms, sid, f"{c.power}_dipl", 0)[0], 1)
    return _commit(c, "minor_alliance", 3, ms, f"allied with {power_name(minor or sid)} ({name(sid)})",
                   data={"space": sid, "minor": minor})


# ── 12.9: remove a minor's alliance ──────────────────────────────────────────

def remove_alliance_cost(c, args: dict) -> Tuple[int, Optional[str]]:
    """4 CP, or 3 with naval supremacy (12.9.1, IE-R13): (cost, how)."""
    gv = _gv(c)
    sid, owner = _sid(args), _whose(args)
    if not map_on(gv) or sid is None or owner is None:
        return 4, None
    ms = markers_of(gv)
    minor = minor_of(ms, sid)
    how = naval_supremacy(ms, c.power, minor, owner) if minor else None
    return (3, how) if how else (4, None)


def minor_alliance_remove_why_not(c, args: dict) -> List[dict]:
    cost, _how = remove_alliance_cost(c, args)
    out, ms = _base(c, cost)
    if ms is None:
        return out
    sid, owner = _sid(args), _whose(args)
    if sid is None or owner is None or not at(ms, sid, f"{owner}_dipl", 1):
        return out + [_hard("12.9", "There is no such ally marker (12.9)")]
    from . import card_rules as CR
    if sid == CR.THE_SOUTH and CR.on(_gv(c)):
        out.append(_p("IE-032", "The alliance with the Confederate States is permanent (IE-032)"))
    if owner == c.power:
        # READING: 12.9 flips "a player's" ally marker: another player's
        out.append(_p("12.9", "The action removes another player's alliance with a minor (12.9)", reading=True))
    return out


def minor_alliance_remove_apply(c, args: dict) -> dict:
    sid, owner = _sid(args), _whose(args)
    cost, how = remove_alliance_cost(c, args)
    ms = markers_of(_gv(c))
    minor = minor_of(ms, sid)
    _set_face(at(ms, sid, f"{owner}_dipl", 1)[0], 0)
    return _commit(c, "minor_alliance_remove", cost, ms,
                   f"removed {power_name(owner)}'s alliance with {power_name(minor or sid)}: back to diplomacy"
                   + (f" (naval supremacy: {how}; 12.9.1, IE-R13)" if how else ""),
                   data={"space": sid, "owner": owner, "minor": minor, "supremacy": how})


# ── 33.4: Austria-Hungary's special actions ──────────────────────────────────

def _au(c) -> List[dict]:
    if c.power != "austria":
        return [_hard("33.4", "Only Austria-Hungary takes its special actions (33.4)")]
    return []


def _obstinacy(c) -> List[dict]:
    gv = _gv(c)
    st = _st(c) or {}
    if EFF.active(gv, "hungarian_obstinacy", st.get("turn")):
        return [_p("33.4", "Hungarian Obstinacy (IE-085): Austria-Hungary cannot grant citizenship or rights "
                           "for the rest of the turn")]
    return []


PEOPLE = {"polish": "Poles"}          # the rest take an s: Czechs, Croats, Romanians...


def people(nat) -> str:
    return PEOPLE.get(str(nat), f"{str(nat).capitalize()}s")


def _nat(args: dict) -> Optional[str]:
    n = args.get("nat")
    return n if n in NATIONALITIES else None


def au_grant_rights_why_not(c, args: dict) -> List[dict]:
    hard = _au(c)
    if hard:
        return hard
    out, ms = _base(c, AU_COST)
    if ms is None:
        return out
    nat = _nat(args)
    if nat is None:
        return out + [_hard("33.4", "Choose a nationality of the Austrian display")]
    have = citizenship(ms)
    if nat in have:
        return out + [_hard("33.4", f"The {people(nat)} have {'full citizenship' if have[nat] else 'rights'} already")]
    if sum(1 for m in ms if m.get("type") == "austria_citizenship") >= _count("austria_citizenship"):
        return out + [_hard("4.2", "Every rights marker is in use")]
    return out + _obstinacy(c)


def au_grant_rights_apply(c, args: dict) -> dict:
    nat = _nat(args)
    ms = markers_of(_gv(c))
    ms.append({"kind": "piece", "type": "austria_citizenship", "space": f"pd.austria.citizenship.{nat}"})
    return _commit(c, "au_grant_rights", AU_COST, ms, f"granted the {people(nat)} rights (Grant Rights, 33.4)",
                   data={"nat": nat})


def citizenship_target(ms: list) -> int:
    return CITIZENSHIP_TARGET + sum(1 for v in citizenship(ms).values() if v == 1)


def au_citizenship_why_not(c, args: dict) -> List[dict]:
    hard = _au(c)
    if hard:
        return hard
    out, ms = _base(c, AU_COST)
    if ms is None:
        return out
    nat = _nat(args)
    if nat is None:
        return out + [_hard("33.4", "Choose a nationality of the Austrian display")]
    have = citizenship(ms)
    if have.get(nat) == 1:
        return out + [_hard("33.4", f"The {people(nat)} have full citizenship already")]
    if nat not in have:
        return out + [_hard("33.4", f"The {people(nat)} have no rights yet: Grant Rights first (33.4)")]
    if args.get("stability"):
        s = stability(ms, "austria")
        if s is None or s <= 0:
            return out + [_hard("33.4", "Austria-Hungary's stability cannot go lower")]
    return out + _obstinacy(c)


def au_citizenship_apply(c, args: dict) -> dict:
    from ... import rng as _rng
    nat, spend = _nat(args), bool(args.get("stability"))
    ms = markers_of(_gv(c))
    target = citizenship_target(ms)
    stab = None
    if spend:
        m = next(x for x in ms if x.get("type") == "austria_stability")
        was = stability(ms, "austria")
        m["space"] = f"pd.austria.stability.{was - 1}"
        stab = {"from": was, "to": was - 1}
    die = _rng.rng_for(c.db, c.game).die(why=f"IE 33.4 Expand Citizenship: the {people(nat)}")
    total = die + (CITIZENSHIP_DRM if spend else 0)
    ok = total >= target
    if ok:
        _set_face(next(x for x in ms if x.get("type") == "austria_citizenship"
                       and x.get("space") == f"pd.austria.citizenship.{nat}"), 1)
    text = (f"Expand Citizenship (33.4) for the {people(nat)}: die {die}"
            + (f" + {CITIZENSHIP_DRM} (stability {stab['from']} → {stab['to']})" if spend else "")
            + f" = {total}, needs {target}: " + ("full citizenship" if ok else "failed"))
    if spend:
        from . import end_db as END          # IE-6 (N-3): rolled by the server where "end" is in ie_auto
        if not END.live(c.game):
            text += "; the Unstable Situation (33.4) is rolled by hand"
        elif not c.gv.get("great_war"):      # in the Great War stability has no peacetime effects (stability.after_change)
            text += "; Unstable Situation (33.4) rolled next"
    out = _commit(c, "au_citizenship", AU_COST, ms, text,
                  data={"nat": nat, "die": die, "drm": CITIZENSHIP_DRM if spend else 0, "target": target,
                        "success": ok, "stability": stab})
    if spend:
        from . import end_db as END          # IE-6 (N-3): the roll, and Austria's choice if it fails
        END.unstable(c.db, c.game, c.uid, c.uname, "Expand Citizenship")
    return out


def _minor_arg(args: dict) -> Optional[str]:
    m = args.get("minor")
    return m if isinstance(m, str) and m not in PLAYERS and m != "rebels" else None


def au_incorporate_why_not(c, args: dict) -> List[dict]:
    hard = _au(c)
    if hard:
        return hard
    out, ms = _base(c, AU_COST)
    if ms is None:
        return out
    minor = _minor_arg(args)
    if minor is None or not minor_spaces(ms, minor):
        return out + [_hard("33.4", "Choose a minor power on the map")]
    if not any(p == "austria" for p, _m in allies_of(ms, minor)):
        out.append(_p("33.4", f"{_cap(power_name(minor))} is not allied with Austria-Hungary (Incorporate, 33.4)"))
    full = [n for n, v in citizenship(ms).items() if v == 1]
    if not set(minor_nationalities(ms, minor)) & set(full):
        out.append(_p("33.4", f"{_cap(power_name(minor))} has no nationality with full citizenship "
                              "(Incorporate, 33.4)"))
    return out


def au_incorporate_apply(c, args: dict) -> dict:
    minor = _minor_arg(args)
    ms = markers_of(_gv(c))
    spaces = minor_spaces(ms, minor)
    for sid in spaces:
        # as ie-map.js setControl does: the control markers there go, Austria's goes in, and
        # Austria's own influence there gives way to it
        ms = [m for m in ms if not (m.get("space") == sid and (
            _group(m.get("type")) in ("minor_control", "imp")
            or (_group(m.get("type")) == "influence" and (face(m) == 1 or m.get("type") == "austria_infl"))))]
        natural = (space(sid) or {}).get("home")
        natural = natural if natural != "minor" else (space(sid) or {}).get("owner")
        if natural != "austria":
            ms.append({"kind": "piece", "type": "austria_infl", "space": sid, "face": 1})
    # READING: the alliance is spent: the minor is Austria's now, its ally marker leaves the map
    ms = [m for m in ms if not (m.get("type") == "austria_dipl" and m.get("space") in spaces)]
    ms = NP.disband(ms, minor)                       # 33.4: "the minor power's armies are eliminated"
    return _commit(c, "au_incorporate", AU_COST, ms,
                   f"incorporated {power_name(minor)} (Incorporate, 33.4): Austrian control of "
                   + ", ".join(name(s) for s in spaces), data={"minor": minor, "spaces": spaces})


# ── applying: the markers, the ledger, the journal ───────────────────────────

def _commit(c, kind: str, cost: int, markers: list, text: str, once: Optional[str] = None,
            data: Optional[dict] = None) -> dict:
    """The CP spent in the ledger (its line), the "once" counter, the markers saved and
    one journal line. Hard problems were refused before (actions.act)."""
    from sqlalchemy.orm.attributes import flag_modified
    st = DB.sync(c.db, c.game, c.uid, c.uname)
    if st is None:
        raise ValueError("The sequence is off in this game")
    ledger, _label = KINDS[kind]
    st, line = SEQ.spend(st, c.power, ledger, int(cost), text)
    if once:
        st["impulse"].setdefault("once", {})[once] = True
    DB.save(c.db, c.game, st)
    gv = dict(c.game.game_variables or {})
    gv["ie_markers"] = markers
    c.game.game_variables = gv
    flag_modified(c.game, "game_variables")
    c.db.flush()
    left = SEQ.cp_left(st)
    DB.log(c.db, c.game, c.uid, c.uname, "ie_influence",
           dict(data or {}, faction=c.power, kind=kind, text=text, cp=int(cost), left=left))
    return {"cp": int(cost), "left": left, "text": text}


# ── the options: the impulse menu and the map's panel ────────────────────────

def cost_of(c, kind: str, args: dict) -> int:
    if kind == "mpit":
        return _cp(args) or 1
    if kind == "minor_alliance_remove":
        return remove_alliance_cost(c, args)[0]
    if kind in ("minor_alliance",):
        return 3
    if kind.startswith("au_"):
        return AU_COST
    return 1


def _label(kind: str, args: dict, ms: list, me: str) -> str:
    sid, owner = args.get("space"), args.get("owner")
    if kind == "influence_place":
        return f"Place influence in {name(sid)}"
    if kind == "diplomacy_place":
        minor = minor_of(ms, sid)
        return f"Place diplomacy in {name(sid)}" + (f" ({power_name(minor)})" if minor and name(sid) != power_name(minor) else "")
    if kind == "influence_remove":
        return f"Remove {'your' if owner == me else power_name(owner) + chr(39) + 's'} influence from {name(sid)}"
    if kind == "diplomacy_remove":
        return f"Remove {'your' if owner == me else power_name(owner) + chr(39) + 's'} diplomacy from {name(sid)}"
    if kind == "mpit":
        t = args.get("target")
        return f"MPIT: +{args.get('cp')} {'your' if t == me else power_name(t) + chr(39) + 's'} {MPIT_NAMES.get(args.get('track'), '?')} influence"
    if kind == "minor_alliance":
        return f"Alliance with {power_name(minor_of(ms, sid) or sid)} ({name(sid)})"
    if kind == "minor_alliance_remove":
        return f"Remove {power_name(owner)}'s alliance with {power_name(minor_of(ms, sid) or sid)}"
    if kind == "au_grant_rights":
        return f"Grant the {people(args.get('nat'))} rights"
    if kind == "au_citizenship":
        return f"Expand citizenship to the {people(args.get('nat'))}" + (" (−1 stability for +2)" if args.get("stability") else "")
    if kind == "au_incorporate":
        return f"Incorporate {power_name(args.get('minor'))}"
    return kind


def _opt(kind: str, args: dict, ms: list, me: str) -> dict:
    return {"kind": kind, "args": args, "label": _label(kind, args, ms, me)}


def candidates(c) -> List[dict]:
    """Every target worth listing in the impulse menu, each kind with its arguments
    (the menu judges each with the one validator). Kept to the plausible targets: a
    space the map panel shows says why not for any other."""
    gv = _gv(c)
    if not map_on(gv):
        return []
    ms = markers_of(gv)
    me = c.power
    out = []
    spaces = T.board()["spaces"]
    for sp in spaces:
        if not control(ms, sp["id"]) and not sp.get("outOfPlay"):
            out.append(_opt("influence_place", {"space": sp["id"]}, ms, me))
    minors = []
    for sp in spaces:
        mn = minor_of(ms, sp["id"])
        if mn and mn not in minors:
            minors.append(mn)
    for mn in minors:
        sid = named_space(ms, mn)
        if sid and mn not in ("qing", "italy"):
            out.append(_opt("diplomacy_place", {"space": sid}, ms, me))
    for m in ms:
        sid, g, f = m.get("space"), _group(m.get("type")), face(m)
        if not space(sid):
            continue
        owner = _owner(m.get("type"))
        if g == "influence" and f == 0 and owner in PLAYERS:
            out.append(_opt("influence_remove", {"space": sid, "owner": owner}, ms, me))
        elif g == "diplomacy" and owner in PLAYERS:
            if f == 0:
                out.append(_opt("diplomacy_remove", {"space": sid, "owner": owner}, ms, me))
                if owner == me:
                    out.append(_opt("minor_alliance", {"space": sid}, ms, me))
            elif owner != me:
                out.append(_opt("minor_alliance_remove", {"space": sid, "owner": owner}, ms, me))
    for t in mpit_targets(ms):
        for k in MPIT_KINDS:
            for cp in (1, 2, 3, 4):
                out.append(_opt("mpit", {"target": t, "track": k, "cp": cp}, ms, me))
    if me == "austria":
        out += austria_options(ms, me)
    return out


def austria_options(ms: list, me: str, nat: Optional[str] = None) -> List[dict]:
    out = []
    have = citizenship(ms)
    for n in ([nat] if nat else NATIONALITIES):
        if n not in have:
            out.append(_opt("au_grant_rights", {"nat": n}, ms, me))
        elif have[n] == 0:
            out.append(_opt("au_citizenship", {"nat": n, "stability": False}, ms, me))
            out.append(_opt("au_citizenship", {"nat": n, "stability": True}, ms, me))
    if nat is None:
        for mn in sorted({minor_of(ms, m.get("space")) for m in ms
                          if m.get("type") == "austria_dipl" and face(m) == 1} - {None}):
            out.append(_opt("au_incorporate", {"minor": mn}, ms, me))
    return out


def place_options(c, place: str) -> List[dict]:
    """The influence actions of one place of the boards, for the map's panel: a map
    space, a cell of the MPIT, a nationality box of Austria's display. Every one is
    judged by the menu (refused ones too: the panel says why)."""
    gv = _gv(c)
    if not map_on(gv) or not isinstance(place, str):
        return []
    ms = markers_of(gv)
    me = c.power
    out = []
    if space(place):
        sid = place
        if not at(ms, sid, f"{me}_infl", 0):
            out.append(_opt("influence_place", {"space": sid}, ms, me))
        minor = minor_of(ms, sid)
        if minor:
            named = named_space(ms, minor) or sid
            if not at(ms, named, f"{me}_dipl"):
                out.append(_opt("diplomacy_place", {"space": named}, ms, me))
        for owner, _m in influence_at(ms, sid):
            out.append(_opt("influence_remove", {"space": sid, "owner": owner}, ms, me))
        for owner, m in diplomacy_at(ms, sid):
            if face(m) == 0:
                if owner == me:
                    out.append(_opt("minor_alliance", {"space": sid}, ms, me))
                out.append(_opt("diplomacy_remove", {"space": sid, "owner": owner}, ms, me))
            elif owner != me:
                out.append(_opt("minor_alliance_remove", {"space": sid, "owner": owner}, ms, me))
        if me == "austria" and minor and any(p == "austria" for p, _m in allies_of(ms, minor)):
            out.append(_opt("au_incorporate", {"minor": minor}, ms, me))
        return out
    g = re.match(r"^mpit\.(\w+)\.\d+$", place)
    if g and g.group(1) in list(PLAYERS) + ["italy"]:
        for k in MPIT_KINDS:
            for cp in (1, 2, 3, 4):
                out.append(_opt("mpit", {"target": g.group(1), "track": k, "cp": cp}, ms, me))
        return out
    g = re.match(r"^pd\.austria\.citizenship\.(\w+)$", place)
    if g and g.group(1) in NATIONALITIES and me == "austria":
        return austria_options(ms, me, g.group(1))
    return out


# the registry actions.py reads: kind -> (why_not, apply, label)
ACTIONS = {
    "influence_place": (influence_place_why_not, influence_place_apply),
    "diplomacy_place": (diplomacy_place_why_not, diplomacy_place_apply),
    "influence_remove": (influence_remove_why_not, influence_remove_apply),
    "diplomacy_remove": (diplomacy_remove_why_not, diplomacy_remove_apply),
    "mpit": (mpit_why_not, mpit_apply),
    "minor_alliance": (minor_alliance_why_not, minor_alliance_apply),
    "minor_alliance_remove": (minor_alliance_remove_why_not, minor_alliance_remove_apply),
    "au_grant_rights": (au_grant_rights_why_not, au_grant_rights_apply),
    "au_citizenship": (au_citizenship_why_not, au_citizenship_apply),
    "au_incorporate": (au_incorporate_why_not, au_incorporate_apply),
}


def spend_declared_problem(gv: dict, kind: str) -> List[dict]:
    """IE-2: where the map is in use these CP are spent by the actions themselves (the
    ledger is computed, no longer declared): the menu no longer offers the line, and a
    line declared by hand for them is a problem of the group "influence" (a warning
    unless the table enforces the group; the games recorded before IE-2b, which never
    set the group, replay as they were)."""
    if kind in LEDGER_KINDS and map_on(gv):
        return [_p("12.1", f"{SEQ.ACTIONS[kind][0]} is an action of its own now: take it from the menu or the "
                           "map (it moves the markers and spends the CP)")]
    return []

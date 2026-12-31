"""Imperial Elegy: the Non-Player Power Build Step of the End Phase (phase IE-6 of
docs/CASTLE_IE_REGLAS_DISENO.md; catalogue M-3, E-11, L-8, L-9; rulebook 20.3, 22.4,
22.5). Pure: in place on a copy of the markers; the dice come from the caller (the
game's verifiable rng, "IE ..." whys).

20.3, in order:
  - a unified Italy rebuilds every unit of hers in the End Phase Build Box at full
    strength, flips her reduced units to full, and redeploys (22.4): one standing
    army in Rome, the other two in Italian spaces next to a player-controlled space
    (two such spaces: one in each; one: both there; none: Rome); her naval units in
    Naples, or Piedmont when Naples is not Italian; her reserve armies in the Italian
    reserve box. More than two such spaces: IE-R33 (open). READINGS["italy_redeploy"]
    "die" (the literal reading of 22.4, "if Italy ever has to choose between two spaces,
    roll a die"; a die of as many sides as spaces, as the tray shows it), or "moderator"
    (the armies wait in Rome and the moderator chooses: a choice of the End Phase).
  - each independent minor power printed in the build box (BUILD_BOX, read off the map:
    the Papal States are not in it, 20.3 example 1) gains one army step: a reduced army
    on the map turns full; with no army on the map, its reduced army comes from the box
    (READING: from the counter mix when the box has none of its counters, as a
    destroyed minor army not put back in the box) and goes in the space named after it
    (20.3 example 2), or else a space it controls. Never a second army.
  - Poland (22.5): two steps, and armies up to the Polish spaces it controls + 1
    (READING: the standing 1st to 3rd first, then the reserve 4th and 5th into its
    reserve box; a step turns a reduced army full before a new one is placed).
  - Japan* (the asterisk printed in the box): READING, Japan builds only once it is in
    the game (3.4.6: through the Meiji Restoration card), that is, once one of its
    counters is on the board (the map or the build box); the footnote of the asterisk
    is not in the rulebook text CASTLE has.
"""
from typing import Callable, Dict, List, Optional

from .control import PLAYERS, Board, Control, real

BUILD_BOX = ("belgium", "netherlands", "denmark", "hanover", "saxony", "bavaria", "poland",
             "sardinia", "tuscany", "two_sicilies", "bosnia", "serbia", "bulgaria", "greece", "romania",
             "egypt", "persia", "japan")
BOX = "build_box"
POLAND_STEPS = 2
LATE_MINORS = ("japan",)                 # the asterisk of the build box (3.4.6)
RESERVE_ARMIES = {"italy": ("m_italy_army_4", "m_italy_army_5"), "poland": ("m_poland_army_4", "m_poland_army_5")}
RESERVE_BOX = {"italy": "reserve.italy", "poland": "reserve.poland"}
ITALY_CAPITAL = "rome"
ITALY_PORTS = ("naples", "piedmont")
# 12.5.3: the space named after a minor, where its name differs from the minor's id
NAMED_SPACE = {"sardinia": "piedmont", "papal_states": "rome", "two_sicilies": "naples",
               "persia": "qajar_persia", "usa": "the_south", "csa": "the_south"}
READINGS = {"italy_redeploy": "die"}
_CHOICES = {"italy_redeploy": ("die", "moderator")}


def readings(gv: Optional[dict] = None) -> dict:
    out = dict(READINGS)
    raw = ((gv or {}).get("ie_rules") or {}).get("end") if isinstance((gv or {}).get("ie_rules"), dict) else None
    for k, v in (raw if isinstance(raw, dict) else {}).items():
        if k in _CHOICES and v in _CHOICES[k]:
            out[k] = v
    return out


def _face(m: dict) -> int:
    return int(m.get("face") or 0)


def _full(m: dict) -> None:
    m.pop("face", None)


def _name(b: Board, sid: str) -> str:
    return (b.spaces.get(sid) or b.seas.get(sid) or {}).get("name") or sid


def _power_name(b: Board, p: str) -> str:
    return ((b.raw.get("powers") or {}).get(p) or {}).get("name") or p


def standing_types(b: Board, minor: str) -> List[str]:
    res = RESERVE_ARMIES.get(minor, ())
    return sorted(t for t, pc in b.pieces.items()
                  if pc.get("group") == "army" and pc.get("power") == minor and t not in res)


def independent(ctl: Control, minor: str) -> bool:
    """The minor power exists on the map: it controls (diplomatically, 4.7) a space. A
    German minor taken by Germany, an Italian one after unification, or a Balkan people
    not yet independent controls none."""
    return any(ctl.owner(sid) == minor for sid in ctl.board.spaces)


def in_game(ctl: Control, minor: str) -> bool:
    """A minor that comes into the game by a card (Japan, 3.4.6): one of its units is on
    the board (on the map or in the build box)."""
    b = ctl.board
    return any((b.pieces.get(m.get("type")) or {}).get("power") == minor and b.group(m) in ("army", "naval")
               and (m.get("space") in b.spaces or m.get("space") in b.seas or m.get("space") == BOX)
               for m in ctl.markers)


def _on_map(ctl: Control, types) -> List[dict]:
    b = ctl.board
    return [m for m in ctl.markers if m.get("type") in types and (m.get("space") in b.spaces or m.get("space") in b.seas)]


def _source(ctl: Control, types) -> Optional[dict]:
    """A counter for a new army: one in the build box, or else one not on the board at all."""
    inbox = sorted((m for m in ctl.markers if m.get("type") in types and m.get("space") == BOX),
                   key=lambda m: m.get("type"))
    if inbox:
        return inbox[0]
    used = {m.get("type") for m in ctl.markers}
    free = [t for t in types if t not in used]
    if free:
        m = {"kind": "piece", "type": free[0], "space": None}
        ctl.markers.append(m)
        return m
    return None


def _home_space(ctl: Control, minor: str) -> Optional[str]:
    b = ctl.board
    for cand in (NAMED_SPACE.get(minor), minor):
        if cand and cand in b.spaces and ctl.controller(cand) == minor:
            return cand
    mine = sorted(sid for sid in b.spaces if ctl.controller(sid) == minor)
    keys = [s for s in mine if b.is_key(s)]
    return (keys or mine or [None])[0]


def _step(ctl: Control, minor: str, limit: int) -> dict:
    """One army step for the minor: {"minor", "did": flipped|placed|reserve|full|no_counter|no_space, ...}."""
    b = ctl.board
    std = standing_types(b, minor)
    res = RESERVE_ARMIES.get(minor, ())
    on = _on_map(ctl, std)
    reserves = [m for m in ctl.markers if m.get("type") in res and m.get("space") == RESERVE_BOX.get(minor)]
    for m in sorted(on + reserves, key=lambda m: m.get("type")):
        if _face(m) == 1:
            _full(m)
            return {"minor": minor, "did": "flipped", "unit": m["type"], "space": m.get("space")}
    if len(on) + len(reserves) >= limit:
        return {"minor": minor, "did": "full"}
    src = _source(ctl, std)
    if src is not None:
        where = _home_space(ctl, minor)
        if where is None:
            if src.get("space") is None:
                ctl.markers.remove(src)
            return {"minor": minor, "did": "no_space"}
        src["space"], src["face"] = where, 1
        return {"minor": minor, "did": "placed", "unit": src["type"], "space": where}
    if res:
        src = _source(ctl, res)
        if src is not None:
            src["space"], src["face"] = RESERVE_BOX[minor], 1
            return {"minor": minor, "did": "reserve", "unit": src["type"], "space": RESERVE_BOX[minor]}
    return {"minor": minor, "did": "no_counter"}


def poland_limit(ctl: Control) -> int:
    """22.5 (1): the Polish spaces Poland controls, + 1."""
    n = sum(1 for sid, sp in ctl.board.spaces.items() if "polish" in (sp.get("nat") or ()) and ctl.controller(sid) == "poland")
    return n + 1


def minor_builds(markers: list, board: Optional[Board] = None) -> List[dict]:
    """In place: every independent minor in the build box gains its step (Poland two)."""
    ctl = Control(markers, board)
    ctl.markers = markers                       # work on the caller's list (Control copied the dicts' refs)
    out = []
    for minor in BUILD_BOX:
        if not independent(ctl, minor):
            continue
        if minor in LATE_MINORS and not in_game(ctl, minor):
            continue
        if minor == "poland":
            for _ in range(POLAND_STEPS):
                out.append(_step(ctl, minor, poland_limit(ctl)))
        else:
            out.append(_step(ctl, minor, 1))
    return out


def disband(markers: list, minor: str, board: Optional[Board] = None) -> list:
    """33.4: Austria takes control of the minor power: "the minor power's armies are eliminated". READING: its ships
    with them (with no port of its own left, 20.4 would eliminate them at the end of the turn)."""
    ctl = Control(markers, board)
    b = ctl.board
    return [m for m in markers if not (b.group(m) in ("army", "ec", "ef", "naval") and ctl.unit_power(m) == minor
                                       and (m.get("space") in b.spaces or m.get("space") in b.seas))]


# ── Italy (20.3, 22.4) ───────────────────────────────────────────────────────

def _italian_units(ctl: Control) -> List[dict]:
    b = ctl.board
    return [m for m in ctl.markers if (b.pieces.get(m.get("type")) or {}).get("power") == "italy"
            and b.group(m) in ("army", "naval", "ef", "ec")]


def redeploy_candidates(ctl: Control) -> List[str]:
    """22.4: the Italian spaces next (by land) to a player-controlled space."""
    b = ctl.board
    return sorted(sid for sid in b.spaces if ctl.controller(sid) == "italy"
                  and any(ctl.controller(n) in PLAYERS for n in b.land.get(sid, ())))


def italy(markers: list, roll: Callable[[int, str], int], board: Optional[Board] = None,
          gv: Optional[dict] = None) -> Optional[dict]:
    """In place, a unified Italy at peace: rebuild, flip, redeploy. roll(sides, why) -> 1..sides.
    Returns the report, with "choose" when the moderator places the two armies (IE-R33 switch),
    or None when Italy is not unified."""
    ctl = Control(markers, board)
    ctl.markers = markers
    if not ctl.italy_unified:
        return None
    b = ctl.board
    rep: Dict[str, object] = {"rebuilt": [], "flipped": [], "armies": {}, "naval": {}, "reserves": [], "choose": None}
    units = _italian_units(ctl)
    for m in units:
        if m.get("space") == BOX:
            rep["rebuilt"].append(m["type"])
            _full(m)
            m["space"] = None                  # placed by the redeployment below
        elif _face(m) == 1:
            rep["flipped"].append(m["type"])
            _full(m)
    std = standing_types(b, "italy")
    armies = sorted((m for m in units if m.get("type") in std), key=lambda m: m["type"])
    cands = redeploy_candidates(ctl)
    targets: List[Optional[str]] = []
    if armies:
        targets.append(ITALY_CAPITAL)
        rest = len(armies) - 1
        if not cands:
            pick = [ITALY_CAPITAL] * rest
        elif len(cands) <= 2:
            pick = [cands[k % len(cands)] for k in range(rest)]
        elif readings(gv)["italy_redeploy"] == "moderator":
            pick = [ITALY_CAPITAL] * rest
            rep["choose"] = {"options": cands, "pick": min(rest, 2), "units": [m["type"] for m in armies[1:3]]}
        else:
            left, pick = list(cands), []
            for k in range(min(rest, 2)):
                d = roll(len(left), f"IE 22.4 Italian redeployment: army {k + 2} of {len(cands)} spaces (IE-R33)")
                pick.append(left.pop(d - 1))
            pick += [ITALY_CAPITAL] * (rest - len(pick))
        targets += pick
    for m, t in zip(armies, targets):
        m["space"] = t
        rep["armies"][m["type"]] = t
    port = next((p for p in ITALY_PORTS if ctl.controller(p) == "italy"), ITALY_PORTS[0])
    for m in units:
        g = b.group(m)
        if g == "naval":
            m["space"] = port
            rep["naval"][m["type"]] = port
        elif m.get("type") in RESERVE_ARMIES["italy"]:
            m["space"] = RESERVE_BOX["italy"]
            rep["reserves"].append(m["type"])
        elif m.get("space") is None:          # an EF or EC rebuilt: with the army in Rome (READING)
            m["space"] = ITALY_CAPITAL
            rep["armies"][m["type"]] = ITALY_CAPITAL
    return rep


def text(rep_minors: List[dict], rep_italy: Optional[dict], board: Optional[Board] = None) -> str:
    b = board or real()
    parts = []
    if rep_italy:
        bits = []
        if rep_italy["rebuilt"]:
            bits.append(f"rebuilt {len(rep_italy['rebuilt'])}")
        if rep_italy["flipped"]:
            bits.append(f"{len(rep_italy['flipped'])} back to full strength")
        if rep_italy["armies"]:
            bits.append("armies to " + ", ".join(_name(b, s) for s in rep_italy["armies"].values()))
        if rep_italy["naval"]:
            bits.append("fleet to " + _name(b, next(iter(rep_italy["naval"].values()))))
        if rep_italy.get("choose"):
            bits.append("the moderator places two armies (IE-R33)")
        parts.append("Italy " + ("; ".join(bits) or "has no units"))
    for x in rep_minors:
        who = _power_name(b, x["minor"])
        if x["did"] == "flipped":
            parts.append(f"{who}: army back to full strength")
        elif x["did"] == "placed":
            parts.append(f"{who}: a reduced army in {_name(b, x['space'])}")
        elif x["did"] == "reserve":
            parts.append(f"{who}: a reduced reserve army")
        elif x["did"] == "no_space":
            parts.append(f"{who}: no space of its own to place an army")
        elif x["did"] == "no_counter":
            parts.append(f"{who}: no army counter left")
    return "; ".join(parts) or "nothing to build"

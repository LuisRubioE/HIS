"""Imperial Elegy: friend, enemy and neutral (phase IE-3 of
docs/CASTLE_IE_REGLAS_DISENO.md, section 5.4 and principle P5; catalogue K-1,
G-1, 4.9.4, 8.1.2, 13.1.1, 13.4, 13.5, 15.3, 21.2, 21.5).

One function answers "what is b to a" for every caller: `Relations.relation(a, b)`
gives "self", "friend", "enemy" or "neutral". Pure: it reads game_variables
(ie_markers, ie_seq, great_war) and changes nothing.

  - Peace (4.9.1): nobody is anybody's enemy but the rebels. A player and the
    minors allied to it (an ally marker, 12.8) are friends, and so are two minors
    allied to the same player; everyone else is neutral. An alliance on the
    Alliance Track does not make friends in peace (4.9.4 defines friend and enemy
    "in wartime and during the GW").
  - War (4.9.2, 4.9.4): the two sides of the war. A belligerent's allied minors
    fight on its side (13.4, 15.4; a reading: the rules do not list them as
    joining). Powers not in the war are neutral to those in it; between
    themselves the peace relations hold.
  - The Great War (4.9.3, 8.1.1, 8.1.2): the Triple Alliance against the Triple
    Entente as the Alliance Track stands (aligned and committed alike); the
    Neutral box stays out. Italy, once unified, goes with its own marker.
  - Rebels (21.0): hostile to every power, except in a war of liberation, where
    those in the spaces the attacker is liberating are its friends (13.1.1, 21.2);
    in the GW always hostile (21.5).
  - The American Civil War: while the Confederate States hold the South (their
    control marker on the map), they and the United States are enemies.

The wars come from ie_seq.war: IE-1 writes only {attacker, n}; phase IE-5 will
add the sides ({"sides": {"attacker": [...], "defender": [...]}} or a
"defender"), with "aim" and "targets" for a war of liberation. A war with no
sides yet is reported by `unsided` and counts as no war here.
"""
from dataclasses import dataclass, field
from typing import Dict, FrozenSet, List, Optional, Tuple

from .control import PLAYERS, Board, Control, diplomacy, minor_allies

TA_BOXES = {"alliance.ta_committed": ("ta", "committed"), "alliance.ta_aligned": ("ta", "aligned"),
            "alliance.neutral": (None, None),
            "alliance.te_aligned": ("te", "aligned"), "alliance.te_committed": ("te", "committed")}

FRIEND, ENEMY, NEUTRAL, SELF = "friend", "enemy", "neutral", "self"
REBELS = "rebels"


@dataclass(frozen=True)
class War:
    sides: Tuple[FrozenSet[str], FrozenSet[str]]
    kind: str = "war"                         # "war" | "gw"
    aim: Optional[str] = None                 # "liberation", "conquest", ...
    attacker: Optional[str] = None
    targets: FrozenSet[str] = field(default_factory=frozenset)

    def side_of(self, p: str) -> Optional[int]:
        for i, s in enumerate(self.sides):
            if p in s:
                return i
        return None


def _as_list(x) -> List[str]:
    if isinstance(x, str):
        return [x]
    return [p for p in (x or []) if isinstance(p, str)]


def _alliance(ctl: Control, p: str) -> Tuple[Optional[str], Optional[str]]:
    m = next((m for m in ctl.markers if m.get("type") == f"{p}_alliance"), None)
    return TA_BOXES.get((m or {}).get("space"), (None, None))


def _expand(side: List[str], other: List[str], allies: Dict[str, str]) -> FrozenSet[str]:
    """A side and the minors allied to its players (not those already on the other side)."""
    out = set(side)
    for mi, pl in allies.items():
        if pl in side and mi not in other:
            out.add(mi)
    return frozenset(out)


def wars_from(gv: Optional[dict], ctl: Control) -> Tuple[List[War], bool]:
    """(the wars under way, whether one was found without its sides)."""
    gv = gv or {}
    allies = minor_allies(ctl)
    if gv.get("great_war"):
        gw = ((gv.get("ie_seq") or {}).get("gw") or {}) if isinstance(gv.get("ie_seq"), dict) else {}
        sides = gw.get("sides") if isinstance(gw, dict) else None
        if isinstance(sides, dict) and ("ta" in sides or "te" in sides):
            ta, te = _as_list(sides.get("ta")), _as_list(sides.get("te"))
        elif isinstance(sides, (list, tuple)) and len(sides) == 2:
            ta, te = _as_list(sides[0]), _as_list(sides[1])
        else:
            who = list(PLAYERS) + (["italy"] if ctl.italy_unified else [])
            ta = [p for p in who if _alliance(ctl, p)[0] == "ta"]
            te = [p for p in who if _alliance(ctl, p)[0] == "te"]
        out = gw.get("stay_out") if isinstance(gw, dict) else None       # 25.2.1: a pre-GW ally joins by a card or the crisis
        if isinstance(out, dict):
            allies = {mi: pl for mi, pl in allies.items() if out.get(mi) != pl}
        return [War((_expand(ta, te, allies), _expand(te, ta, allies)), kind="gw")], False
    st = gv.get("ie_seq")
    w = st.get("war") if isinstance(st, dict) else None
    if not isinstance(w, dict):
        return [], False
    if w.get("free"):                    # 17.0: past the displacements, the free moves are made at peace (war_settle.py)
        return [], False
    att = w.get("attacker")
    sides = w.get("sides")
    a = d = None
    if isinstance(sides, dict):
        a, d = _as_list(sides.get("attacker")), _as_list(sides.get("defender"))
    elif isinstance(sides, (list, tuple)) and len(sides) == 2:
        a, d = _as_list(sides[0]), _as_list(sides[1])
    elif w.get("defender"):
        a, d = _as_list(att), _as_list(w.get("defender"))
    if not a or not d:
        return [], True
    if w.get("stage") == "maneuver" and w.get("knocked_out"):
        # 15.6: until the war ends, a power knocked out is out of it: its unoccupied spaces are neutral.
        # READING: so are its minor power allies, which nobody commands any more
        gone = set(_as_list(w["knocked_out"]))
        gone |= {mi for mi, pl in allies.items() if pl in gone}
        a, d = [p for p in a if p not in gone], [p for p in d if p not in gone]
        if not a or not d:
            return [], True
    return [War((_expand(a, d, allies), _expand(d, a, allies)), aim=w.get("aim"),
                attacker=att or a[0], targets=frozenset(_as_list(w.get("targets"))))], False


class Relations:
    """Friend, enemy and neutral for one game state."""

    def __init__(self, gv: Optional[dict] = None, markers: Optional[list] = None,
                 board: Optional[Board] = None, wars: Optional[List[War]] = None):
        gv = gv or {}
        if markers is None:
            markers = gv.get("ie_markers") if isinstance(gv.get("ie_markers"), list) else []
        self.gv = gv
        self.ctl = Control(markers, board)
        self.board = self.ctl.board
        self.allies = minor_allies(self.ctl)            # minor -> player
        self.dipl = diplomacy(self.ctl)                 # minor -> player (diplomacy side)
        if wars is None:
            self.wars, self.unsided = wars_from(gv, self.ctl)
        else:
            self.wars, self.unsided = list(wars), False
        self.great_war = any(w.kind == "gw" for w in self.wars)
        self.acw = any(self.board.group(m) == "minor_control"
                       and (self.board.pieces.get(m.get("type")) or {}).get("power") == "csa"
                       for m in self.ctl.markers if m.get("space") in self.board.spaces)

    # ── the state ────────────────────────────────────────────────────────────
    @property
    def state(self) -> str:
        return "gw" if self.great_war else "war" if self.wars else "peace"

    def belligerent(self, p: str) -> bool:
        return any(w.side_of(p) is not None for w in self.wars)

    def at_peace(self, p: str) -> bool:
        """p plays by the peacetime rules: no war, or not in it (a neutral power)."""
        return not self.belligerent(p)

    def alliance(self, p: str) -> Tuple[Optional[str], Optional[str]]:
        """("ta" | "te" | None, "aligned" | "committed" | None) on the Alliance Track."""
        return _alliance(self.ctl, p)

    def allied_minors(self, p: str) -> set:
        """The minors allied to p; in the Great War not those still out of it (25.2.1)."""
        out = {}
        if self.great_war and isinstance(self.gv.get("ie_seq"), dict):
            out = (self.gv["ie_seq"].get("gw") or {}).get("stay_out") or {}
        return {mi for mi, pl in self.allies.items() if pl == p and out.get(mi) != pl}

    def truce(self, a: str, b: str) -> bool:
        """A truce between a and b (13.5): a's truce marker on b's display, or b's on a's
        (end_phase.progress_truces: every truce marker on the board is in force)."""
        for m in self.ctl.markers:
            pw = (self.board.pieces.get(m.get("type")) or {}).get("power")
            if self.board.group(m) != "truce":
                continue
            sp = str(m.get("space") or "")
            if (pw == a and sp.startswith(f"pd.{b}.")) or (pw == b and sp.startswith(f"pd.{a}.")):
                return True
        return False

    # ── the relation ─────────────────────────────────────────────────────────
    def _peace(self, a: str, b: str) -> str:
        if self.allies.get(b) == a or self.allies.get(a) == b:
            return FRIEND
        if a not in PLAYERS and b not in PLAYERS and self.allies.get(a) and self.allies.get(a) == self.allies.get(b):
            return FRIEND
        if self.acw and {a, b} == {"usa", "csa"}:
            return ENEMY
        return NEUTRAL

    def relation(self, a: str, b: str, space: Optional[str] = None) -> str:
        """What b is to a: "self", "friend", "enemy" or "neutral". `space` matters only
        for rebels (those being liberated, 13.1.1)."""
        if not a or not b:
            return NEUTRAL
        if a == b:
            return SELF
        if REBELS in (a, b):
            other = b if a == REBELS else a
            for w in self.wars:
                if w.kind != "gw" and w.aim == "liberation" and w.attacker == other \
                        and space is not None and space in w.targets:
                    return FRIEND
            return ENEMY
        for w in self.wars:
            sa, sb = w.side_of(a), w.side_of(b)
            if sa is not None and sb is not None:
                return FRIEND if sa == sb else ENEMY
            if sa is not None or sb is not None:
                return NEUTRAL
        return self._peace(a, b)

    # ── spaces (4.9.4) ───────────────────────────────────────────────────────
    def rebel_unit(self, u: dict, sid: str) -> bool:
        """A rebel unit: the rebels' own counters, or, in a space in rebellion, a minor's
        unit that is on no side of a war (its people rising, 20.8, 21.0)."""
        if u["power"] == REBELS:
            return True
        return (self.ctl.in_rebellion(sid) and u["power"] not in PLAYERS
                and not self.belligerent(u["power"] or ""))

    def _liberated_by(self, p: str, sid: str) -> bool:
        """21.2: in a war of liberation a space holding only the rebels p is liberating
        counts as occupied by p."""
        for w in self.wars:
            if w.aim == "liberation" and w.attacker == p and sid in w.targets and self.ctl.in_rebellion(sid):
                us = self.ctl.units(sid)
                if us and all(self.rebel_unit(u, sid) for u in us):
                    return True
        return False

    def space_relation(self, p: str, sid: str) -> str:
        """What a space is to p. At war (p a belligerent): its holder's relation to p
        (controlled or occupied, 4.9.4); a space nobody holds is "neutral" (it can be
        neither friendly nor enemy). At peace: "self" only for p's own controlled spaces,
        "friend" for its allied minors' spaces, else "neutral"."""
        if self.belligerent(p):
            if self._liberated_by(p, sid):
                return FRIEND
            h = self.ctl.holder(sid)
            return NEUTRAL if h is None else self.relation(p, h)
        h = self.ctl.controller(sid)
        if h is None:
            return NEUTRAL
        r = self.relation(p, h)
        return r if r in (SELF, FRIEND) else NEUTRAL

    def friendly_space(self, p: str, sid: str) -> bool:
        return self.space_relation(p, sid) in (SELF, FRIEND)

    def enemy_space(self, p: str, sid: str) -> bool:
        return self.belligerent(p) and self.space_relation(p, sid) == ENEMY

    def enemy_units(self, p: str, where: str) -> List[dict]:
        """The units in a space or box that are p's enemies (rebels counted where hostile: a
        minor's own army in rebellion too, 21.2)."""
        out = []
        for u in self.ctl.units(where):
            if not u["power"]:
                continue
            reb = self.rebel_unit(u, where)
            if self.relation(p, REBELS if reb else u["power"], space=where) == ENEMY and (not reb or self.belligerent(p)):
                out.append(u)
        return out

    # ── declaring war (8.1.2, 13.4, 13.5; G-1) ───────────────────────────────
    def war_barred(self, a: str, b: str) -> List[Tuple[str, str]]:
        """Why a may not declare war on b: [(rule, text)]; empty if nothing in the
        alliances or truces stops it. (The World Tension box and the war aims are IE-5.)"""
        out = []
        if a == b:
            return [("12.17", "A power cannot declare war on itself")]
        side, _ = self.alliance(a)
        mates = {q for q in list(PLAYERS) + ["italy"] if q != a and side and self.alliance(q)[0] == side}
        if b in mates:
            out.append(("8.1.2", f"{b} is in the same alliance"))
        if b not in PLAYERS and b != "italy":
            ally, dip = self.allies.get(b), self.dipl.get(b)
            if ally == a:
                out.append(("13.4", f"{b} is allied with the attacker"))
            if dip == a:
                out.append(("13.4", f"the attacker has a diplomacy marker on {b}"))
            if ally in mates or dip in mates:
                out.append(("8.1.2", f"{b} is allied with, or has the diplomacy marker of, an alliance member"))
        targets = {b} | ({self.allies[b]} if self.allies.get(b) else set())
        for t in targets:
            if t in PLAYERS or t == "italy":
                if self.truce(a, t):
                    out.append(("13.5", f"a truce with {t} is in force"))
        return out


def relations(gv: Optional[dict] = None, markers: Optional[list] = None, board: Optional[Board] = None,
              wars: Optional[List[War]] = None) -> Relations:
    return Relations(gv, markers, board, wars)

"""Imperial Elegy: who controls each space, and the flashpoints (phase IE-3 of
docs/CASTLE_IE_REGLAS_DISENO.md, section 5.4; catalogue K-5, K-7, K-11).

Pure: it reads a board (ie-board.json, or a small one drawn by hand in a test)
and the markers (game_variables.ie_markers), and changes nothing.

  - Control (4.7, 4.7.1): a space is held by its colour (a player's home space,
    or the minor power whose flag fills a purple space; a purple space with no
    flag is uncontrolled), unless a marker says otherwise: an influence marker on
    its control side, a minor's control marker, or an independent minor power
    marker (the space's own people; in the Egyptian spaces, Egypt). This is
    ie-map.js controlInfo and hand_sizes._ie_control_of, except that an
    independent minor is named by its power id (Serbia, not "serbian").
  - Who controls Egypt controls Sinai and the Great Sand Sea; who controls
    Tripoli, Benghazi (3.4.4, K-11); who controls Istanbul, the Dardanelles
    (3.4.1). These spaces follow their parent whatever markers they hold.
  - After Italy unifies its minors cease (3.2.5.1, 22.2): their spaces are
    Italy's.
  - `owner` is that "diplomatic" control. `controller` is control "for all other
    purposes": nobody while the space holds rebels or a WoI marker (4.7, 21.1;
    the same test as ie_tracks.in_rebellion), nor while a pacification marker
    sits in a space its owner controls (12.11: "the space must be pacified in
    order to count as a controlled space for all other purposes").
  - `occupier`: an occupied marker (15.3, wartime); `holder` is the occupier, or
    else the controller: whose the space is for friend and enemy (4.9.4).
  - Flashpoints (3.3, 3.3.2, 3.3.3, 4.7.3, K-7): tables.FLASHPOINTS. A player
    dominates when it controls the spaces it needs, its allied minors' spaces
    counting as its own; two players tied, nobody; the Italy flashpoint ends
    with unification; Suez, once the canal is built, goes to who controls Egypt
    (or the player allied with Egypt). `flashpoint_moves` says where each marker
    should stand (the dominator's Events box, or back on the Flashpoint Track);
    nothing moves them yet.
"""
import json
import os
from typing import Dict, Iterable, List, Optional, Set

PLAYERS = ("germany", "uk", "france", "austria", "russia", "ottoman")
KEY_TYPES = ("key", "capital", "subcapital")
CAPITAL = {"germany": "berlin", "uk": "london", "france": "paris", "austria": "vienna",
           "russia": "st_petersburg", "ottoman": "istanbul"}

def capital(ctl, power: Optional[str], gv: Optional[dict] = None) -> Optional[str]:
    """The power's capital now: 33.5 (Second Rome), "If RU takes Istanbul, Ankara becomes the OT capital"
    (a game with "hand" in ie_auto)."""
    if power == "ottoman" and "hand" in ((gv or {}).get("ie_auto") or []) and ctl is not None and "ankara" in ctl.board.spaces and ctl.controller("istanbul") == "russia":
        return "ankara"
    return CAPITAL.get(power)


# 3.2.5: colonial home spaces are home spaces but not territorial keys (Egypt "possibly":
# not listed until a card says whose it is).
COLONIAL_HOME = frozenset({"algeria", "canada", "south_africa", "india", "bengal", "singapore", "australia"})

# 3.4.4 and 3.4.1: the space -> the space whose controller also controls it (K-11).
FOLLOWS = {"sinai": "egypt", "great_sand_sea": "egypt", "benghazi": "tripoli", "dardanelles": "istanbul"}

ITALIAN_MINORS = frozenset({"sardinia", "tuscany", "papal_states", "two_sicilies"})

# An independent minor power marker names the space's people (4.7.1): their power.
# Peoples with no minor power of their own on the board keep their name.
NAT_POWER = {"serbian": "serbia", "bulgarian": "bulgaria", "romanian": "romania", "greek": "greece",
             "polish": "poland", "irish": "ireland", "indian": "india", "bosnian": "bosnia",
             "egyptian": "egypt", "persian": "persia", "japanese": "japan", "danish": "denmark",
             "belgian": "belgium", "dutch": "netherlands", "hanoverian": "hanover", "saxon": "saxony",
             "bavarian": "bavaria", "sardinian": "sardinia", "tuscan": "tuscany", "papal": "papal_states",
             "neapolitan": "two_sicilies", "american": "usa", "mexican": "mexico", "chinese": "qing"}

UNIT_GROUPS = ("army", "naval", "ec", "ef")

_REAL: Optional["Board"] = None


class Board:
    """The static map: spaces, land connections, naval boxes and their links. Built
    from a dict shaped like ie-board.json; a hand-drawn test board needs only
    spaces [{id, type, home, owner?, ports?, fp?, unif?, nat?}], edges [{a, b}],
    seas [{id}] and seaEdges [{a, b}] (pieces default to the real ones)."""

    def __init__(self, d: dict, pieces: Optional[dict] = None):
        self.raw = d
        self.spaces: Dict[str, dict] = {s["id"]: s for s in d.get("spaces", []) if isinstance(s, dict) and s.get("id")}
        self.seas: Dict[str, dict] = {z["id"]: z for z in d.get("seas", [])}
        self.pieces: dict = d.get("pieces") or pieces or _real_dict().get("pieces", {})
        self.land: Dict[str, Set[str]] = {sid: set() for sid in self.spaces}
        for e in d.get("edges", []):
            if e.get("a") in self.spaces and e.get("b") in self.spaces:
                self.land[e["a"]].add(e["b"])
                self.land[e["b"]].add(e["a"])
        self.sea_edges: List[tuple] = [(e["a"], e["b"]) for e in d.get("seaEdges", [])
                                       if e.get("a") in self.seas and e.get("b") in self.seas]
        self.follows = {a: b for a, b in FOLLOWS.items() if a in self.spaces and b in self.spaces}
        # flashpoint -> spaces (3.3); "germany" and "italy" are also the unification spaces
        self.fp: Dict[str, List[str]] = {}
        for sid, sp in self.spaces.items():
            for f in sp.get("fp") or ():
                self.fp.setdefault(f, []).append(sid)

    def ports(self, sid: str, suez_built: bool = False) -> List[str]:
        """The naval boxes a space is a port on. Egypt is a port on the Indian Ocean only
        once the Suez Canal is built (3.4.3)."""
        sp = self.spaces.get(sid) or {}
        out = [z for z in (sp.get("ports") or ()) if z in self.seas]
        if sp.get("suezPort") and not suez_built:
            out = [z for z in out if z != sp["suezPort"]]
        return out

    def is_key(self, sid: str) -> bool:
        return (self.spaces.get(sid) or {}).get("type") in KEY_TYPES

    def group(self, m: dict) -> str:
        return (self.pieces.get(m.get("type")) or {}).get("group", "marker")


_REAL_DICT: Optional[dict] = None


def _real_dict() -> dict:
    global _REAL_DICT
    if _REAL_DICT is None:
        path = os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "..", "frontend", "castle", "static",
                            "data", "ie-board.json")
        with open(path, encoding="utf-8") as f:
            _REAL_DICT = json.load(f)
    return _REAL_DICT


def real() -> Board:
    """The printed board (cached)."""
    global _REAL
    if _REAL is None:
        _REAL = Board(_real_dict())
    return _REAL


def _one(markers: Iterable[dict], t: str) -> Optional[dict]:
    return next((m for m in markers if isinstance(m, dict) and m.get("type") == t), None)


def flag(markers: Iterable[dict], t: str) -> bool:
    """An event box counter on its second face: suez (built), italy_unified (yes)."""
    m = _one(markers, t)
    return bool(m and int(m.get("face") or 0) == 1)


def homes(markers: Iterable[dict]) -> Dict[str, str]:
    """The home spaces the cards gave (Bavaria, Bosnia, Central Asia, Egypt): {space: player}. The turn
    marker carries them ("homes"): they last whatever happens to the control of the space."""
    m = next((m for m in markers if isinstance(m, dict) and isinstance(m.get("homes"), dict)), None)
    return dict(m["homes"]) if m else {}


class Control:
    """Control of every space for one set of markers (worked out once)."""

    def __init__(self, markers: Optional[list], board: Optional[Board] = None):
        self.board = b = board or real()
        self.markers = [m for m in (markers or []) if isinstance(m, dict)]
        self.suez_built = flag(self.markers, "suez")
        self.italy_unified = flag(self.markers, "italy_unified")
        self.homes = homes(self.markers)
        here: Dict[str, List[dict]] = {}
        for m in self.markers:
            here.setdefault(m.get("space"), []).append(m)
        self.here = here
        pieces = b.pieces
        self._rebels: Set[str] = set()
        self._pacif: Set[str] = set()
        self._occ: Dict[str, str] = {}
        for m in self.markers:
            pc = pieces.get(m.get("type")) or {}
            g = pc.get("group")
            sid = m.get("space")
            if m.get("type") == "woi" or pc.get("power") == "rebels" or pc.get("alwaysRebel") or m.get("rebel"):
                self._rebels.add(sid)
            elif g == "pacification":
                self._pacif.add(sid)
            elif g == "occupied" and pc.get("power"):
                self._occ[sid] = pc["power"]
        base = {sid: self._base(sid) for sid in b.spaces}
        self._owner = {sid: base[b.follows[sid]] if sid in b.follows else base[sid] for sid in b.spaces}

    # ── control ──────────────────────────────────────────────────────────────
    def _base(self, sid: str) -> Optional[str]:
        sp = self.board.spaces[sid]
        pieces = self.board.pieces
        here = self.here.get(sid, ())
        grp = lambda m: (pieces.get(m.get("type")) or {}).get("group")
        ctl = next((m for m in here if grp(m) == "influence" and int(m.get("face") or 0) == 1), None) \
            or next((m for m in here if grp(m) == "minor_control"), None)
        if ctl:
            who = (pieces.get(ctl.get("type")) or {}).get("power")
        elif any(grp(m) == "imp" for m in here):
            who = "egypt" if sp.get("egyptian") else (sp.get("owner") or NAT_POWER.get((sp.get("nat") or [None])[0])
                                                      or (sp.get("nat") or [None])[0])
        elif sp.get("home") and sp.get("home") != "minor":
            who = sp["home"]
        else:
            who = sp.get("owner") or None
        if who in ITALIAN_MINORS and self.italy_unified:
            who = "italy"
        return who

    def owner(self, sid: str) -> Optional[str]:
        """Control "for diplomatic purposes": the colours and the control markers (4.7)."""
        return self._owner.get(sid)

    def in_rebellion(self, sid: str) -> bool:
        return sid in self._rebels

    def pacifying(self, sid: str) -> bool:
        """A pacification marker in a space someone controls (12.11): not controlled
        for all purposes but the diplomatic ones until it is pacified."""
        return sid in self._pacif and self._owner.get(sid) is not None

    def controller(self, sid: str) -> Optional[str]:
        """Control for every purpose: nobody while rebels or a WoI marker are there (4.7,
        21.1) or while a pacification marker sits in a controlled space (12.11)."""
        if sid in self._rebels or self.pacifying(sid):
            return None
        return self._owner.get(sid)

    def occupier(self, sid: str) -> Optional[str]:
        return self._occ.get(sid)

    def holder(self, sid: str) -> Optional[str]:
        """Whose the space is in wartime (4.9.4: "controlled or occupied"): the occupier,
        else the controller."""
        return self._occ.get(sid) or self.controller(sid)

    def spaces_of(self, power: str) -> Set[str]:
        return {sid for sid in self.board.spaces if self.controller(sid) == power}

    def influence(self, sid: str) -> Optional[str]:
        """Whose influence marker (influence side) is in a space."""
        pieces = self.board.pieces
        m = next((m for m in self.here.get(sid, ()) if (pieces.get(m.get("type")) or {}).get("group") == "influence"
                  and not int(m.get("face") or 0)), None)
        return (pieces.get(m.get("type")) or {}).get("power") if m else None

    def k11_mismatches(self) -> List[dict]:
        """Spaces whose own markers say another controller than the parent they follow
        (3.4.4, 3.4.1): the table forgot to move a control marker. For a warning only."""
        out = []
        for sid, parent in self.board.follows.items():
            own = self._base(sid)
            if own != self._owner[sid]:
                out.append({"space": sid, "follows": parent, "markers_say": own, "is": self._owner[sid]})
        return out

    # ── home spaces and units ────────────────────────────────────────────────
    def natural_minor(self, sid: str) -> Optional[str]:
        """The minor power whose home space this is (its flag, or the independent people)."""
        sp = self.board.spaces.get(sid) or {}
        here = self.here.get(sid, ())
        if sid in self.homes:
            return None                     # a card made it a player's home space (IE-049, IE-071, IE-081)
        if any(self.board.group(m) == "imp" for m in here) and sp.get("home") != "minor":
            n = "egypt" if sp.get("egyptian") else NAT_POWER.get((sp.get("nat") or [None])[0]) or (sp.get("nat") or [None])[0]
        else:
            n = sp.get("owner") if sp.get("home") == "minor" else None
        if n in ITALIAN_MINORS and self.italy_unified:
            n = "italy"
        return n

    def is_home(self, power: str, sid: str) -> bool:
        """A home space of power (3.2.5): its colour; GE also each German unification space
        it controls (3.2.5.1); Italy, once unified, the Italian unification spaces; a minor,
        the spaces of its flag (an independent one's too, 3.2.5.2)."""
        sp = self.board.spaces.get(sid)
        if not sp:
            return False
        if power in PLAYERS:
            if sid in self.homes:
                return self.homes[sid] == power
            if sp.get("home") == power:
                return True
            return power == "germany" and sp.get("unif") == "germany" and self.controller(sid) == "germany"
        if power == "italy" and self.italy_unified and sp.get("unif") == "italy":
            return True
        return self.natural_minor(sid) == power

    def home_keys(self, power: str, colonial: bool = True) -> Set[str]:
        """The home keys power controls (for every purpose)."""
        return {sid for sid in self.board.spaces
                if self.board.is_key(sid) and self.controller(sid) == power and self.is_home(power, sid)
                and (colonial or sid not in COLONIAL_HOME)}

    def unit_power(self, m: dict) -> Optional[str]:
        """Whose unit a marker is: its piece's power; a generic minor counter belongs to
        the minor it was placed for, else to the minor holding its space."""
        pc = self.board.pieces.get(m.get("type")) or {}
        if pc.get("group") not in UNIT_GROUPS:
            return None
        if pc.get("power"):
            return pc["power"]
        if m.get("minor"):
            return m["minor"]
        who = self.owner(m.get("space")) if m.get("space") in self.board.spaces else None
        return who if who and who not in PLAYERS else None

    def units(self, where: str) -> List[dict]:
        """The units in a space or naval box: {i (index in markers), type, power, group}."""
        out = []
        for i, m in enumerate(self.markers):
            if m.get("space") != where:
                continue
            g = self.board.group(m)
            if g in UNIT_GROUPS:
                out.append({"i": i, "type": m.get("type"), "power": self.unit_power(m), "group": g})
        return out


def control(markers: Optional[list], board: Optional[Board] = None) -> Control:
    return Control(markers, board)


def minor_allies(ctl: Control) -> Dict[str, str]:
    """minor -> the player allied with it: a diplomacy marker on its ally side (12.8) in
    one of the minor's spaces."""
    out = {}
    for m in ctl.markers:
        pc = ctl.board.pieces.get(m.get("type")) or {}
        if pc.get("group") == "diplomacy" and int(m.get("face") or 0) == 1 and pc.get("power"):
            who = ctl.owner(m.get("space"))
            if who and who not in PLAYERS:
                out.setdefault(who, pc["power"])
    return out


def diplomacy(ctl: Control) -> Dict[str, str]:
    """minor -> the player with a diplomacy marker (its diplomacy side) on it (12.5.3)."""
    out = {}
    for m in ctl.markers:
        pc = ctl.board.pieces.get(m.get("type")) or {}
        if pc.get("group") == "diplomacy" and not int(m.get("face") or 0) and pc.get("power"):
            who = ctl.owner(m.get("space"))
            if who and who not in PLAYERS:
                out.setdefault(who, pc["power"])
    return out


# ── flashpoints (3.3, K-7) ───────────────────────────────────────────────────

def flashpoints(markers: Optional[list], board: Optional[Board] = None) -> Dict[str, dict]:
    """Each flashpoint of tables.FLASHPOINTS: {need, counts {player: n}, dominator}.
    The Italy flashpoint after unification and Suez before the canal: {gone: True} /
    no dominator."""
    from .tables import FLASHPOINTS
    ctl = control(markers, board)
    allies = minor_allies(ctl)
    mine = {p: {p} | {mi for mi, pl in allies.items() if pl == p} for p in PLAYERS}
    out: Dict[str, dict] = {}
    for key, f in FLASHPOINTS.items():
        kind, n = f["need"]
        row = {"need": [kind, n], "counts": {}, "dominator": None}
        out[key] = row
        if key == "italy" and ctl.italy_unified:
            row["gone"] = True                                   # 3.3.3
            continue
        if kind == "suez":
            if ctl.suez_built and "egypt" in ctl.board.spaces:
                who = ctl.controller("egypt")
                p = who if who in PLAYERS else allies.get(who)
                row["dominator"] = p
                if p:
                    row["counts"] = {p: 1}
            continue
        spaces = ctl.board.fp.get(key, [])
        counts = {}
        for p in PLAYERS:
            c = sum(1 for sid in spaces if ctl.controller(sid) in mine[p] and (kind == "spaces" or ctl.board.is_key(sid)))
            if c:
                counts[p] = c
        row["counts"] = counts
        top = max(counts.values(), default=0)
        leaders = [p for p, c in counts.items() if c == top]
        floor = n if n is not None else 1
        if top >= floor and len(leaders) == 1:                    # 3.3.2: a tie, nobody
            row["dominator"] = leaders[0]
    return out


def flashpoint_moves(markers: Optional[list], board: Optional[Board] = None) -> List[dict]:
    """Where each flashpoint marker should stand and is not: [{type, from, to, power}].
    The dominator takes it to its Events Holding Box "immediately" (3.3); with nobody
    dominating it goes back to the Flashpoint Track (a reading: the rules do not say
    where a lost marker goes). The Italy marker after unification is left alone."""
    fps = flashpoints(markers, board)
    out = []
    for key, row in fps.items():
        if row.get("gone"):
            continue
        t = f"fp_{key}"
        m = _one(markers or [], t)
        if not m:
            continue
        want = f"pd.{row['dominator']}.events" if row["dominator"] else f"fp.{key}"
        if m.get("space") != want:
            out.append({"type": t, "from": m.get("space"), "to": want, "power": row["dominator"]})
    return out

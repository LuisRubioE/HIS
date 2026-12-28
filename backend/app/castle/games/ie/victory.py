"""Imperial Elegy: victory points and the end of the game (phase IE-8 of
docs/CASTLE_IE_REGLAS_DISENO.md; catalogue O-3 to O-8; decision IE-R45).

Pure: the markers of the map (game_variables.ie_markers), the National Goals each
power holds and a few facts of the game (the turn, the Great War) in; the VP out.
Nothing is written here: victory_db.py reads the game and writes the journal.

  - National Goals (2.4.2, O-3): the 49 cards IE-201 to IE-249, each encoded below
    (NG) as a pure condition over the map, with the card's own words next to it
    (games/ie/catalog.json holds the full text). A ranked NG scores 3/2/1 by place,
    with the card's tie-skipping; an achievement NG scores its printed VP (3 or 4,
    from the printed cards: the catalogue keeps no VP for them, ops_value is 0),
    some with a lesser "Gain 2 VPs if ..." step. Only the power holding the card
    scores it.
  - The count (2.2.1, O-4): the NG, the stability penalty (tables.STABILITY_VP),
    the displays' special VP (GE: 6 or more colonial keys +2, tables.COLONIAL_VP;
    RU: The Second Rome, Istanbul +2), the -1/-2 VP markers in a power's "VP &
    Event Holding Box", and Extreme Militarism (IE-110) -1 VP if the Great War does
    not occur.
  - The Great War's winner (2.2.2 and 2.2.3, O-5 and O-6), automatic victory (2.2.4,
    O-7, tables.AUTO_VICTORY_KEYS) and ties (2.3, O-8: everyone tied wins).

A reading the cards or the rules leave open is named in READINGS with the reading
chosen; tests cite them. Nothing here invents a condition: where the state CASTLE
keeps cannot decide a card, it says so (kind "manual").
"""
import re
from typing import Callable, Dict, Iterable, List, Optional, Set, Tuple

from . import control as C
from . import industrialize as IND
from . import tables as T

PLAYERS = C.PLAYERS
RANK_VP = (3, 2, 1)
MOMENTS = ("end", "gw_outbreak")      # the two moments NGs score: end of turn 7, start of the GW (2.2.1, 25.5)

# The readings chosen where a card or rule is open (IE-R45). Each is a switch for the
# table to change; the tests pin them.
READINGS = {
    # IE-240 Finish off the Turks: the second sentence is printed in a grey box, as the
    # alternative of IE-229 and IE-230 (where both cannot hold together). Read as either.
    "ng240": "either",            # "either" | "both"
    # IE-238 "Control 4 keys in Asia": the continent of the space (the catalogue's words;
    # the printed card of the module says "on the Asia map").
    "asia_keys": "continent",     # "continent" | "map"
    # IE-238 "Control 2 colonial keys on the Asia map": RU counts all its keys as
    # territorial on its display (3.2.1), so read "colonial" as a key that is not a
    # Russian home space.
    "ru_colonial": "non_home",
    # IE-249 Death Grip "home keys you've lost": the OT home keys it does not control now
    # (CASTLE keeps no history of keys lost and won back).
    "death_grip": "now",
    # Ranked NGs that count things (keys, flashpoints, alliances): a power with none
    # scores nothing ("the most" of nothing). Read literally, six powers tied at 0 would
    # each take first place. Stability is a level, not a count: it always ranks.
    "ranked_zero": "nothing",     # "nothing" | "counts"
    # The stability penalty and the displays' special VP count at both scoring moments.
    "specials_at_gw": True,
}

RU_ISTANBUL_VP = 2         # RU display, The Second Rome: "Controlling Istanbul at the end of the game
                           # and/or the start of the GW gives Russia 2 VPs."
VP_MARKERS = {"vp_minus1": -1, "vp_minus2": -2}
EXTREME_MILITARISM_VP = -1  # IE-110: "If the GW does not occur you receive -1 VP for playing this event."


# ── reading the map ─────────────────────────────────────────────────────────

def _one(markers, t: str) -> Optional[dict]:
    return next((m for m in markers if isinstance(m, dict) and m.get("type") == t), None)


def track(markers, t: str) -> Optional[int]:
    k = re.search(r"\.(\d+)$", (_one(markers, t) or {}).get("space") or "")
    return int(k.group(1)) if k else None


def side(markers, p: str) -> Optional[str]:
    """'ta' or 'te' when the power's marker is in an alliance's box (aligned or
    committed), None in the Neutral box."""
    sp = (_one(markers, f"{p}_alliance") or {}).get("space") or ""
    if sp.startswith("alliance.ta_"):
        return "ta"
    if sp.startswith("alliance.te_"):
        return "te"
    return None


def committed(markers, p: str) -> Optional[str]:
    sp = (_one(markers, f"{p}_alliance") or {}).get("space") or ""
    return sp if sp.endswith("_committed") else None


class Scene:
    """What the NGs and the count read, worked out once for a set of markers.
    turn: the game turn of the scoring; moment: "end" (end of turn 7, or "if the game
    ended now") or "gw_outbreak"; great_war: the Great War has begun."""

    def __init__(self, markers: list, *, turn: int = 7, moment: str = "end", great_war: bool = False,
                 effects: Optional[dict] = None, manpower_bonus: Optional[dict] = None,
                 start_markers: Optional[list] = None, board: Optional[C.Board] = None,
                 readings: Optional[dict] = None):
        from ... import ie_tracks as IT
        self.IT = IT
        self.markers = [m for m in (markers or []) if isinstance(m, dict)]
        self.board = board or C.real()
        self.ctl = C.Control(self.markers, self.board)
        self.start = C.Control(start_markers if start_markers is not None
                               else self.board.raw.get("initialMarkers") or [], self.board)
        self.turn = int(turn)
        self.moment = moment
        self.great_war = bool(great_war) or moment == "gw_outbreak"
        self.effects = effects or {}
        self.manpower_bonus = manpower_bonus or {}
        self.r = dict(READINGS, **(readings or {}))
        self.allies = C.minor_allies(self.ctl)                      # minor -> player
        self.fps = C.flashpoints(self.markers, self.board)
        self.pp = {p: IT.power_projection(self.markers, p)["value"] for p in PLAYERS}
        self.pp_dom = IND.dominating(self.pp)
        self._kinds: Dict[str, Dict[str, str]] = {}

    # spaces
    def sp(self, sid: str) -> dict:
        return self.board.spaces.get(sid) or {}

    def keys(self) -> List[str]:
        return [sid for sid, s in self.board.spaces.items() if self.board.is_key(sid) and not s.get("outOfPlay")]

    def ctrl(self, sid: str) -> Optional[str]:
        return self.ctl.controller(sid)

    def mine_or_ally(self, sid: str, p: str) -> bool:
        who = self.ctrl(sid)
        return who == p or (who is not None and self.allies.get(who) == p)

    # tracks
    def stability(self, p: str) -> int:
        v = track(self.markers, f"{p}_stability")
        return T.STABILITY_START[p] if v is None else v

    def industry(self, p: str) -> int:
        v = track(self.markers, f"{p}_industry")
        return T.INDUSTRY_START[p] if v is None else v

    def vp_track(self, p: str) -> Optional[int]:
        return track(self.markers, f"{p}_vp")

    def key_kinds(self, p: str) -> Dict[str, str]:
        """{key: 't' territorial | 'c' colonial} of the keys p counts on its display, as
        ie_tracks.key_counts counts them (3.2.1, 33.1, 33.6; a test keeps the two equal)."""
        if p in self._kinds:
            return self._kinds[p]
        IT = self.IT
        b = IT.board()
        own = IT._owner(self.markers, p)
        reach = IT.land_reach(self.markers, p)
        pac = {m.get("space") for m in self.markers if m.get("type") == "pacification"}
        out = {}
        for s in b["spaces"]:
            sid = s["id"]
            if s.get("type") not in C.KEY_TYPES or s.get("outOfPlay") or not own(sid) or sid in pac:
                continue
            if p == "ottoman":
                if sid in IT.OT_LAND_LOC and sid not in reach:
                    continue
                out[sid] = "c" if ("arab" in (s.get("nat") or []) or s.get("egyptian")) else "t"
            elif p in ("austria", "russia"):
                out[sid] = "t"
            elif p == "germany" and s.get("unif") == "germany":
                out[sid] = "t"
            else:
                out[sid] = "t" if sid in reach else "c"
        self._kinds[p] = out
        return out

    def colonial(self, p: str) -> List[str]:
        return sorted(k for k, v in self.key_kinds(p).items() if v == "c")

    def colonial_count(self, p: str) -> int:
        """The colonial keys track's count: India is two for the UK (33.2)."""
        from .card_rules import csa_ally                       # IE-032: "increases that player's colonial keys by 1"
        return sum(2 if (p == "uk" and k == "india") else 1 for k in self.colonial(p)) + int(csa_ally(self.markers, p))


# ── the ranked National Goals (2.4.2) ───────────────────────────────────────
# "This is a ranked National Goal, meaning you compare your total with the other players.
# You gain 3 VPs if you are in first place, 2 for second and 1 for third. There are no tie
# breakers, and if two players are tied for a place the next place VP reward is skipped.
# Similarly if three or more players are tied for a place all subsequent VP rewards are
# skipped."

def rank_vp(values: Dict[str, int], p: str) -> Tuple[int, Optional[int]]:
    """(VP, place 1..) of p among values: tied powers share the place's VP and skip
    as many places as are tied."""
    pos = 0
    for v in sorted(set(values.values()), reverse=True):
        tied = [q for q, x in values.items() if x == v]
        if p in tied:
            return (RANK_VP[pos] if pos < len(RANK_VP) else 0), pos + 1
        pos += len(tied)
    return 0, None


def m_european_keys(s: Scene, p: str) -> int:
    """European Keys: "Control the most European keys." """
    return sum(1 for k in s.keys() if s.sp(k).get("cont") == "europe" and s.ctrl(k) == p)


def m_flashpoints(s: Scene, p: str) -> int:
    """Flashpoints: "Control the most flashpoints. Both 1st and 2nd place in Power
    Projection count as controlling 1 flashpoint." (K-7, control.flashpoints)"""
    return sum(1 for row in s.fps.values() if row.get("dominator") == p) + (1 if p in s.pp_dom else 0)


def m_alliances(s: Scene, p: str) -> int:
    """Look to Berlin / London / Paris / Vienna / St. Petersburg / Istanbul: "Have the
    most minor power alliances." IE-049 South German Confederation: "As long as AU controls
    Bavaria, AU is still treated as being allied to the Bavaria minor power for the purpose of NGs". """
    bavaria = (p == "austria" and "south_german_confederation" in s.effects
               and "bavaria" not in s.allies and s.ctrl("bavaria") == "austria")
    return sum(1 for pl in s.allies.values() if pl == p) + int(bavaria)


def m_stability(s: Scene, p: str) -> int:
    """Stability: "Have the highest stability." (IE-212 adds "Only UK stability counts":
    the UK's track, not India's marker.)"""
    return s.stability(p)


def m_africa(s: Scene, p: str) -> int:
    """Scramble for Africa: "Control the most keys in Africa (including North Africa).
    Minor power alliances in Africa count as control for the purposes of this card." """
    return sum(1 for k in s.keys() if s.sp(k).get("cont") == "africa" and s.mine_or_ally(k, p))


RANKED: Dict[str, Callable[[Scene, str], int]] = {
    "european_keys": m_european_keys, "flashpoints": m_flashpoints, "alliances": m_alliances,
    "stability": m_stability, "africa": m_africa,
}


# ── the achievement National Goals ──────────────────────────────────────────
# Each returns (VP, detail). detail: {"value", "need", "met", "note"?}.

def _det(vp: int, value, need: str, note: str = "") -> Tuple[int, dict]:
    d = {"value": value, "need": need, "met": vp > 0}
    if note:
        d["note"] = note
    return vp, d


def _new_keys(s: Scene, p: str, where: Callable[[str], bool], count_as_mine: Callable[[str], bool]) -> List[str]:
    """Keys satisfying `where` that p holds now (count_as_mine) and did not control at
    the beginning of the game (the 1850 set-up)."""
    return sorted(k for k in s.keys() if where(k) and count_as_mine(k) and s.start.controller(k) != p)


def ng_place_in_sun(s: Scene, p: str = "germany") -> Tuple[int, dict]:
    """IE-205 Our Place in the Sun (3 VP): "Control 4 colonial keys, at least one of which
    must be on the Asia map. Control 2 colonial keys and dominate the power projection
    flashpoint. Clarification: You receive 3 VPs if you complete one of the above
    options, you do not receive 6 VPs if you complete both." """
    col = s.colonial(p)
    asia = [k for k in col if s.sp(k).get("map") == "asia"]
    a = len(col) >= 4 and bool(asia)
    b = len(col) >= 2 and p in s.pp_dom
    return _det(3 if (a or b) else 0, len(col), "4 colonial keys (1 on the Asia map), or 2 and the PP flashpoint",
                f"{len(asia)} on the Asia map; PP flashpoint {'yes' if p in s.pp_dom else 'no'}")


def ng_peace(s: Scene, p: str = "") -> Tuple[int, dict]:
    """Peace in Our Time (3 VP, every power): "The GW does not occur." """
    ok = not s.great_war
    return _det(3 if ok else 0, "no Great War" if ok else "Great War", "the GW does not occur")


def ng_surrounded(s: Scene, p: str = "germany") -> Tuple[int, dict]:
    """IE-207 Surrounded (3 VP): "(1) FR is either neutral or not in the opposing alliance,
    (2) AU and RU are not both in the opposing alliance. Important: for the purpose of this
    card, while GE is in the neutral box both alliances are considered opposing alliances." """
    ge = side(s.markers, "germany")
    opposing = {"ta", "te"} - ({ge} if ge else set())
    fr = side(s.markers, "france")
    c1 = fr is None or fr not in opposing
    c2 = not (side(s.markers, "austria") in opposing and side(s.markers, "russia") in opposing)
    return _det(3 if (c1 and c2) else 0, {"france": fr, "austria": side(s.markers, "austria"),
                                         "russia": side(s.markers, "russia"), "germany": ge},
                "FR not opposing; AU and RU not both opposing",
                f"(1) {'yes' if c1 else 'no'}, (2) {'yes' if c2 else 'no'}")


def _german_spaces(s: Scene) -> List[str]:
    return [sid for sid, sp in s.board.spaces.items() if sp.get("unif") == "germany"]


def ng_unification(s: Scene, p: str = "germany") -> Tuple[int, dict]:
    """IE-208 Unification (4 VP): "Control all German home spaces. Clarification:
    Unification is not sufficient to complete this NG. If you lose a German home space
    after Unification then you do not control all German home spaces. Score 2 VPs if you
    control >= 8 German home spaces." German home spaces: the German unification spaces
    (they become GE home spaces as GE takes them, 3.2.5.1)."""
    gs = _german_spaces(s)
    n = sum(1 for k in gs if s.ctrl(k) == "germany")
    vp = 4 if n == len(gs) and gs else 2 if n >= 8 else 0
    return _det(vp, n, f"all {len(gs)} German home spaces (2 VP with 8)")


def ng_two_power(s: Scene, p: str = "uk") -> Tuple[int, dict]:
    """IE-213 Two Power Standard (3 VP): "The UK has the most power projection, and UK
    power projection is at least double the next highest player." """
    uk = s.pp.get("uk", 0)
    other = max((v for q, v in s.pp.items() if q != "uk"), default=0)
    ok = uk > other and uk >= 2 * other
    return _det(3 if ok else 0, uk, "the most PP, and at least double the next", f"next highest {other}")


def ng_rule_britannia(s: Scene, p: str = "uk") -> Tuple[int, dict]:
    """IE-215 Rule Britannia (3 VP): "Control 8 colonial keys that you did not control at
    the beginning of the game. Controlling 2 naval bases (that you did not control at the
    beginning of the game) count as controlling 1 key for the purpose of this National
    Goal." """
    new = [k for k in s.colonial("uk") if s.start.controller(k) != "uk"]
    bases = [sid for sid, sp in s.board.spaces.items() if sp.get("type") == "navalbase"
             and s.ctrl(sid) == "uk" and s.start.controller(sid) != "uk"]
    n = len(new) + len(bases) // 2
    return _det(3 if n >= 8 else 0, n, "8 new colonial keys (2 new naval bases = 1)",
                f"{len(new)} keys, {len(bases)} naval bases")


def ng_balance_of_power(s: Scene, p: str = "uk") -> Tuple[int, dict]:
    """IE-216 Balance of Power (4 VP): "No player controls >=1 non-home keys in Europe.
    Gain 2 VPs if no player controls >=2 non home keys in Europe. Clarification: 'non-home
    keys' refers to keys that are not that player's home spaces. [...] whenever the GE
    player takes controls of a German unification space it becomes a permanent GE home
    space." """
    per = {}
    for q in PLAYERS:
        per[q] = sum(1 for k in s.keys() if s.sp(k).get("cont") == "europe" and s.ctrl(k) == q
                     and not s.ctl.is_home(q, k))
    top = max(per.values(), default=0)
    vp = 4 if top == 0 else 2 if top <= 1 else 0
    return _det(vp, top, "no player with a non-home European key (2 VP: none with 2)",
                ", ".join(f"{q} {n}" for q, n in per.items() if n))


def ng_france_resurgent(s: Scene, p: str = "france") -> Tuple[int, dict]:
    """IE-221 France Resurgent (3 VP): "Control 6 colonial keys, at least two of which must
    be on the Asia map. Mexico counts as 2 keys for the purposes of this card. Control 3
    colonial keys (Mexico still counts as 2) and dominate the power projection flashpoint.
    Clarification: You receive 3 VPs if you complete one of the above options [...]" """
    col = s.colonial("france")
    n = sum(2 if k == "mexico" else 1 for k in col)
    asia = [k for k in col if s.sp(k).get("map") == "asia"]
    a = n >= 6 and len(asia) >= 2
    b = n >= 3 and "france" in s.pp_dom
    return _det(3 if (a or b) else 0, n, "6 colonial keys (2 on the Asia map), or 3 and the PP flashpoint",
                f"{len(asia)} on the Asia map; PP flashpoint {'yes' if 'france' in s.pp_dom else 'no'}")


def ng_city_of_light(s: Scene, p: str = "france") -> Tuple[int, dict]:
    """IE-223 City of Light (3 VP): "Have 4 City of Lights Points." (the City of Light
    marker's face, 0 to 4)"""
    m = _one(s.markers, "france_city_of_light")
    n = int((m or {}).get("face") or 0)
    return _det(3 if n >= 4 else 0, n, "4 City of Light points")


def _minors_where(s: Scene, p: str, where: Callable[[str], bool]) -> List[str]:
    """The minors allied with p that have a space satisfying `where`."""
    out = []
    for mi, pl in s.allies.items():
        if pl == p and any(s.ctl.owner(sid) == mi and where(sid) for sid in s.board.spaces):
            out.append(mi)
    return sorted(out)


def ng_napoleon(s: Scene, p: str = "france") -> Tuple[int, dict]:
    """IE-224 Napoleon's Legacy (4 VP): "Control 4 European keys that you did not control
    at the beginning of the game, of which one of these can be substituted by a minor power
    alliance in Europe. [...] Gain 2 VPs if you control 3 European keys you did not control
    at the beginning of the game (one of which can be substituted by a minor power alliance
    in Europe)." (Its reveal and the stability it saves: national.napoleon, goals.py.)"""
    eu = lambda k: s.sp(k).get("cont") == "europe"
    new = _new_keys(s, "france", eu, lambda k: s.ctrl(k) == "france")
    minors = _minors_where(s, "france", eu)
    n = len(new) + min(1, len(minors))
    vp = 4 if n >= 4 else 2 if n >= 3 else 0
    return _det(vp, n, "4 new European keys (one may be a minor alliance in Europe; 2 VP with 3)",
                f"{len(new)} keys, {len(minors)} minor alliances in Europe")


def ng_contain_italy(s: Scene, p: str = "austria") -> Tuple[int, dict]:
    """IE-229 Contain Italy (3 VP): "Italian unification does not occur. A unified Italy
    controls <= 3 Italian keys." (The second sentence, in a grey box on the card, is the
    alternative: both cannot hold together.)"""
    if not s.ctl.italy_unified:
        return _det(3, "not unified", "no Italian unification, or Italy with 3 Italian keys at most")
    n = sum(1 for k in s.board.fp.get("italy", []) if s.board.is_key(k) and s.ctrl(k) == "italy")
    return _det(3 if n <= 3 else 0, n, "no Italian unification, or Italy with 3 Italian keys at most",
                "Italy is unified")


def germany_unified(s: Scene) -> bool:
    """German unification has occurred: GE unifies now (33.1.1, end_phase.germany_unified)
    or has unified before (the End Phase recorded its manpower bonus, ie_manpower_bonus)."""
    from .end_phase import germany_unified as gu
    return "germany" in s.manpower_bonus or gu(s.markers, s.IT.board())


def ng_contain_prussia(s: Scene, p: str = "austria") -> Tuple[int, dict]:
    """IE-230 Contain Prussia (3 VP): "German unification does not occur. A unified Germany
    controls <= 8 German keys." (The alternative, as IE-229.)"""
    if not germany_unified(s):
        return _det(3, "not unified", "no German unification, or GE with 8 German keys at most")
    n = sum(1 for k in _german_spaces(s) if s.board.is_key(k) and s.ctrl(k) == "germany")
    return _det(3 if n <= 8 else 0, n, "no German unification, or GE with 8 German keys at most",
                "Germany has unified")


def ng_precarious(s: Scene, p: str) -> Tuple[int, dict]:
    """IE-231 (Austria; the 1870 and 1880 scenarios) and IE-246 (Ottoman) Precarious
    Position (3 VP): "Be in a committed alliance box with another player." """
    box = committed(s.markers, p)
    with_ = [q for q in PLAYERS if q != p and box and committed(s.markers, q) == box]
    return _det(3 if with_ else 0, box or "not committed", "a committed alliance box with another player",
                ", ".join(with_))


def ng_bind_them(s: Scene, p: str = "austria") -> Tuple[int, dict]:
    """IE-233 Bind Them Together (4 VP): "Grant citizenship to 4 minority nationalities.
    You must control a space with that nationality for it to count towards this National
    Goal. Gain 2 VPs if you grant citizenship to 3 minority nationalities." (Full
    citizenship: the marker on its second face, end_phase.austrian_citizenships.)"""
    from .end_phase import austrian_citizenships
    nats = austrian_citizenships(s.markers, s.IT.board())
    vp = 4 if len(nats) >= 4 else 2 if len(nats) >= 3 else 0
    return _det(vp, len(nats), "citizenship to 4 nationalities with a space AU controls (2 VP with 3)",
                ", ".join(nats))


def ng_eastern_ambitions(s: Scene, p: str = "russia") -> Tuple[int, dict]:
    """IE-238 Eastern Ambitions (3 VP): "Control 4 keys in Asia that you did not control at
    the beginning of the game. Control 2 colonial keys on the Asia map and dominate the
    power projection flashpoint. Clarification: You receive 3 VPs if you complete one of
    the above options [...]" READINGS asia_keys and ru_colonial. (Its Special, 3 CP to
    reveal it and take Manchuria or Korea: the action ng_eastern, national.py.)"""
    if s.r["asia_keys"] == "map":
        asia = lambda k: s.sp(k).get("map") == "asia"
    else:
        asia = lambda k: s.sp(k).get("cont") == "asia"
    new = _new_keys(s, "russia", asia, lambda k: s.ctrl(k) == "russia")
    col = [k for k in s.keys() if s.sp(k).get("map") == "asia" and s.ctrl(k) == "russia"
           and not s.ctl.is_home("russia", k)]
    a = len(new) >= 4
    b = len(col) >= 2 and "russia" in s.pp_dom
    return _det(3 if (a or b) else 0, len(new), "4 new keys in Asia, or 2 colonial keys on the Asia map and the PP flashpoint",
                f"{len(col)} non-home keys on the Asia map; PP flashpoint {'yes' if 'russia' in s.pp_dom else 'no'}")


def ng_finish_turks(s: Scene, p: str = "russia") -> Tuple[int, dict]:
    """IE-240 Finish off the Turks (3 VP): "The Ottomans control <= 2 Balkan spaces. The
    Ottomans control no spaces in the Caucasus." The Balkan and Caucasus spaces are those
    flashpoints' spaces. READINGS ng240."""
    bal = sum(1 for k in s.board.fp.get("balkans", []) if s.ctrl(k) == "ottoman")
    cau = sum(1 for k in s.board.fp.get("caucasus", []) if s.ctrl(k) == "ottoman")
    a, b = bal <= 2, cau == 0
    ok = (a and b) if s.r["ng240"] == "both" else (a or b)
    return _det(3 if ok else 0, {"balkans": bal, "caucasus": cau},
                "OT with 2 Balkan spaces at most" + (" and " if s.r["ng240"] == "both" else ", or ") + "no Caucasus space")


def ng_russian_hegemony(s: Scene, p: str = "russia") -> Tuple[int, dict]:
    """IE-241 Russian Hegemony (4 VP): "Control 5 European keys that you did not control at
    the beginning of the game. For this National Goal, alliances with minor powers in the
    Balkans count as control for the purposes of this card. Gain 2 VPs if you control 4
    [...]" (A Balkan minor: one whose space is in the Balkans flashpoint.)"""
    balkans = set(s.board.fp.get("balkans", []))
    bal_minors = set(_minors_where(s, "russia", lambda sid: sid in balkans))
    mine = lambda k: s.ctrl(k) == "russia" or (s.ctrl(k) in bal_minors)
    new = _new_keys(s, "russia", lambda k: s.sp(k).get("cont") == "europe", mine)
    vp = 4 if len(new) >= 5 else 2 if len(new) >= 4 else 0
    return _det(vp, len(new), "5 new European keys, Balkan minor alliances counting (2 VP with 4)",
                ", ".join(new))


def ng_europeanization(s: Scene, p: str = "ottoman") -> Tuple[int, dict]:
    """IE-248 Europeanization (3 VP): "Have industry level 4." (4 or more)"""
    n = s.industry("ottoman")
    return _det(3 if n >= 4 else 0, n, "industry 4")


def ng_death_grip(s: Scene, p: str = "ottoman") -> Tuple[int, dict]:
    """IE-249 Death Grip (4 VP): "You accomplish this National Goal if the total home keys
    you've lost is less than (not equal to) the current turn. Egypt starts the game as a
    'lost' key. [...] Gain 2 VPs if you've lost keys less than the current turn +1."
    READINGS death_grip: the OT home keys it does not control now."""
    home = [sid for sid, sp in s.board.spaces.items() if sp.get("home") == "ottoman" and s.board.is_key(sid)]
    lost = sorted(k for k in home if s.ctrl(k) != "ottoman")
    vp = 4 if len(lost) < s.turn else 2 if len(lost) < s.turn + 1 else 0
    return _det(vp, len(lost), f"fewer home keys lost than the turn ({s.turn}; 2 VP: than {s.turn + 1})",
                ", ".join(lost))


# ── the 49 cards ────────────────────────────────────────────────────────────
# kind "ranked": metric; kind "achievement": fn, vp (the printed VP), partial (the
# "Gain 2 VPs" step, or None). The printed VP come from the cards' pictures
# (img/ie-cards); IE-222 is not in the Vassal module (its picture is made from Germany's,
# scripts/ie/recreate_missing.py): 3 VP, as the other five Peace in Our Time cards and as a
# photograph of the printed card shows (22 Dec 2026).

def _r(power, metric, name):
    return {"power": power, "kind": "ranked", "metric": metric, "name": name, "vp": 3}


def _a(power, name, fn, vp=3, partial=None):
    return {"power": power, "kind": "achievement", "fn": fn, "name": name, "vp": vp, "partial": partial}


NG: Dict[str, dict] = {
    "IE-201": _r("germany", "european_keys", "European Keys"),
    "IE-202": _r("germany", "flashpoints", "Flashpoints"),
    "IE-203": _r("germany", "alliances", "Look to Berlin"),
    "IE-204": _r("germany", "stability", "Stability"),
    "IE-205": _a("germany", "Our Place in the Sun", ng_place_in_sun),
    "IE-206": _a("germany", "Peace in Our Time", ng_peace),
    "IE-207": _a("germany", "Surrounded", ng_surrounded),
    "IE-208": _a("germany", "Unification", ng_unification, 4, 2),
    "IE-209": _r("uk", "africa", "Scramble for Africa"),
    "IE-210": _r("uk", "flashpoints", "Flashpoints"),
    "IE-211": _r("uk", "alliances", "Look to London"),
    "IE-212": _r("uk", "stability", "Stability"),
    "IE-213": _a("uk", "Two Power Standard", ng_two_power),
    "IE-214": _a("uk", "Peace in Our Time", ng_peace),
    "IE-215": _a("uk", "Rule Britannia", ng_rule_britannia),
    "IE-216": _a("uk", "Balance of Power", ng_balance_of_power, 4, 2),
    "IE-217": _r("france", "european_keys", "European Keys"),
    "IE-218": _r("france", "flashpoints", "Flashpoints"),
    "IE-219": _r("france", "alliances", "Look to Paris"),
    "IE-220": _r("france", "stability", "Stability"),
    "IE-221": _a("france", "France Resurgent", ng_france_resurgent),
    "IE-222": _a("france", "Peace in Our Time", ng_peace),
    "IE-223": _a("france", "City of Light", ng_city_of_light),
    "IE-224": _a("france", "Napoleon's Legacy", ng_napoleon, 4, 2),
    "IE-225": _r("austria", "european_keys", "European Keys"),
    "IE-226": _r("austria", "flashpoints", "Flashpoints"),
    "IE-227": _r("austria", "alliances", "Look to Vienna"),
    "IE-228": _r("austria", "stability", "Stability"),
    "IE-229": _a("austria", "Contain Italy", ng_contain_italy),
    "IE-230": _a("austria", "Contain Prussia", ng_contain_prussia),
    "IE-231": _a("austria", "Precarious Position", ng_precarious),
    "IE-232": _a("austria", "Peace in Our Time", ng_peace),
    "IE-233": _a("austria", "Bind Them Together", ng_bind_them, 4, 2),
    "IE-234": _r("russia", "european_keys", "European Keys"),
    "IE-235": _r("russia", "flashpoints", "Flashpoints"),
    "IE-236": _r("russia", "alliances", "Look to St. Petersburg"),
    "IE-237": _r("russia", "stability", "Stability"),
    "IE-238": _a("russia", "Eastern Ambitions", ng_eastern_ambitions),
    "IE-239": _a("russia", "Peace in Our Time", ng_peace),
    "IE-240": _a("russia", "Finish off the Turks", ng_finish_turks),
    "IE-241": _a("russia", "Russian Hegemony", ng_russian_hegemony, 4, 2),
    "IE-242": _r("ottoman", "africa", "Scramble for Africa"),
    "IE-243": _r("ottoman", "flashpoints", "Flashpoints"),
    "IE-244": _r("ottoman", "alliances", "Look to Istanbul"),
    "IE-245": _r("ottoman", "stability", "Stability"),
    "IE-246": _a("ottoman", "Precarious Position", ng_precarious),
    "IE-247": _a("ottoman", "Peace in Our Time", ng_peace),
    "IE-248": _a("ottoman", "Europeanization", ng_europeanization),
    "IE-249": _a("ottoman", "Death Grip", ng_death_grip, 4, 2),
}
# None of the 49 is "manual": every condition reads from the map and the game (with the
# READINGS above). Parts of cards that are not scoring (IE-224's reveal, IE-238's Special)
# are played through national.py and goals.py.
MANUAL: Dict[str, str] = {}


def score_ng(s: Scene, nid: str, holder: Optional[str] = None) -> dict:
    """One National Goal for its holder: {nid, name, kind, vp, max, detail}."""
    d = NG.get(nid)
    if not d:
        return {"nid": nid, "name": nid, "kind": "unknown", "vp": 0, "max": 0, "detail": {"note": "not a National Goal"}}
    p = holder or d["power"]
    if d["kind"] == "ranked":
        f = RANKED[d["metric"]]
        values = {q: f(s, q) for q in PLAYERS}
        vp, place = rank_vp(values, p)
        if values[p] == 0 and d["metric"] != "stability" and s.r["ranked_zero"] == "nothing":
            vp = 0
        detail = {"value": values[p], "place": place, "values": values, "met": vp > 0, "need": "rank 1st, 2nd or 3rd"}
        return {"nid": nid, "name": d["name"], "kind": "ranked", "vp": vp, "max": 3, "detail": detail}
    vp, detail = d["fn"](s, p)
    return {"nid": nid, "name": d["name"], "kind": "achievement", "vp": vp, "max": d["vp"], "detail": detail}


# ── the count (2.2.1, O-4) ──────────────────────────────────────────────────

def specials(s: Scene, p: str) -> List[dict]:
    """The other VP of the count: [{what, vp}]. Lines worth 0 are left out."""
    out = []
    if s.moment == "end" or s.r["specials_at_gw"]:
        pen = T.STABILITY_VP.get(s.stability(p), 0)
        if pen:
            out.append({"what": f"Stability {s.stability(p)} (7.1)", "vp": pen})
        at = T.COLONIAL_VP.get(p)
        if at and s.colonial_count(p) >= at[0]:
            out.append({"what": f"{s.colonial_count(p)} colonial keys (display: {at[0]} or more)", "vp": at[1]})
        if p == "russia" and s.ctrl("istanbul") == "russia":
            out.append({"what": "The Second Rome: RU controls Istanbul", "vp": RU_ISTANBUL_VP})
    for m in s.markers:
        if m.get("type") in VP_MARKERS and m.get("space") == f"pd.{p}.events":
            out.append({"what": f"{VP_MARKERS[m['type']]} VP marker in the VP & Event Holding Box",
                        "vp": VP_MARKERS[m["type"]]})
    em = (s.effects.get("extreme_militarism") or {}) if isinstance(s.effects, dict) else {}
    marked = s.r.get("militarism_marker") == "once" and any(
        m.get("type") == "vp_minus1" and m.get("space") == f"pd.{p}.events" for m in s.markers)
    if em and em.get("by") == p and not s.great_war and not marked:      # its -1 VP marker, if the table put it, is it
        out.append({"what": "Extreme Militarism (IE-110), and no Great War", "vp": EXTREME_MILITARISM_VP})
    return out


def count(s: Scene, held: Dict[str, List[str]]) -> Dict[str, dict]:
    """Every power's VP: {p: {ng: [...], other: [...], total, track, diff}}. held: the
    National Goals in each power's hand (2.4: three are scored)."""
    out = {}
    for p in PLAYERS:
        ngs = [score_ng(s, nid, p) for nid in (held.get(p) or [])]
        oth = specials(s, p)
        total = sum(x["vp"] for x in ngs) + sum(x["vp"] for x in oth)
        tr = s.vp_track(p)
        out[p] = {"ng": ngs, "other": oth, "total": total, "track": tr,
                  "diff": None if tr is None else total - tr}
    return out


# ── winning (2.2.2 to 2.3, O-5 to O-8) ──────────────────────────────────────

def tied_top(values: Dict[str, int]) -> List[str]:
    """O-8 (2.3): everyone tied for the most wins."""
    if not values:
        return []
    top = max(values.values())
    return sorted(p for p, v in values.items() if v == top)


def auto_victory(s: Scene) -> Dict[str, dict]:
    """O-7 (2.2.4): the keys a display counts towards automatic victory against its
    threshold (tables.AUTO_VICTORY_KEYS; the UK has none). The keys track: territorial
    keys (all of them for AU and RU, RU +2 with the Trans-Siberian Railroad; OT its
    non-Arab keys)."""
    from .end_phase import tsrr
    out = {}
    for p in PLAYERS:
        need = T.AUTO_VICTORY_KEYS.get(p)
        k = sum(1 for v in s.key_kinds(p).values() if v == "t")
        if p == "russia" and tsrr(s.markers):
            k += 2
        out[p] = {"keys": k, "need": need, "won": need is not None and k >= need}
    return out


def gw_turn5_winner(vp: Dict[str, int], sides: Dict[str, Optional[str]], stability: Dict[str, int]) -> dict:
    """O-6 (2.2.3, 31.0): the GW ends after GW turn 5 with no alliance defeated: the
    neutral player with the most VP (ties: all of them, 2.3); with no neutral player, the
    highest stability (ties: all)."""
    neutrals = [p for p in vp if sides.get(p) is None]
    if neutrals:
        return {"by": "vp_among_neutrals", "winners": tied_top({p: vp[p] for p in neutrals})}
    return {"by": "stability", "winners": tied_top(dict(stability))}


def gw_alliance_winner(vp: Dict[str, int], sides: Dict[str, Optional[str]], winner: str, gw_turn: int,
                       eliminated: Iterable[str] = ()) -> dict:
    """O-5 (2.2.2): an alliance wins the GW; eliminated players lose. With no neutral player
    its members win as a team, whatever their VP (by "team"). With neutrals each member adds
    4 - GW turn to its VP (it may be zero or negative); if the best member has more than the
    best neutral the whole alliance wins (by "alliance"), if a neutral has more it wins
    alone (by "neutral"); level, they win together (2.3)."""
    bonus = 4 - int(gw_turn)
    gone = set(eliminated)
    team = [p for p in vp if p not in gone and sides.get(p) == winner]
    neutrals = [p for p in vp if p not in gone and sides.get(p) is None]
    out = {p: vp[p] + bonus for p in team}
    out.update({p: vp[p] for p in neutrals})
    if not neutrals or not team:
        return {"bonus": bonus, "scores": out, "winners": team or tied_top(out), "by": "team"}
    best, rival = max(out[p] for p in team), max(out[p] for p in neutrals)
    top = [p for p in neutrals if out[p] == rival]
    if best > rival:
        return {"bonus": bonus, "scores": out, "winners": team, "by": "alliance"}
    if rival > best:
        return {"bonus": bonus, "scores": out, "winners": top, "by": "neutral"}
    return {"bonus": bonus, "scores": out, "winners": team + top, "by": "tie"}


def classify() -> Dict[str, List[str]]:
    """For the report: the NGs encoded, by kind, and the manual ones."""
    out = {"ranked": [], "achievement": [], "manual": sorted(MANUAL)}
    for nid, d in NG.items():
        out[d["kind"]].append(nid)
    return out

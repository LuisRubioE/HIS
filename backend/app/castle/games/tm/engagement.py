"""TM: a land move into the enemy, on the server (Phase 2, PR 4a; the printed
rulebook, 13.1 to 13.4; docs/CASTLE_FASE2_DISENO.md section 11).

A land move by one space along a connection opens this sequence when an enemy
can answer it: a stack at war with the mover is in the destination, or one
next to it could intercept. Otherwise the move is made at once (moves.py).

The steps, each waiting for the players it names (the owner's option A: every
player with a say answers, "pass" or a card; only those the rule or the card
allows):

  rains      Torrential Rains (59, 13.1 step 4): the other players.
  intercept  each enemy stack that may intercept (13.2), in Impulse Order: its
             player attempts it (2D6 + best Battle Rating, +1/-1 for more
             cavalry, 9+) or not. Once one power succeeds no other power may
             try; its own other stacks still may.
  ambush     after a failed interception: Ambush (48), any player.
  (enter)    the formation is placed in the destination. A leader of the enemy
             alone in an unfortified space is captured (13.1).
  avoid      each power with units in the destination, in Impulse Order, may
             try to avoid battle (13.3): a legal adjacent space, the units, 2D6.
  organized  after a failed attempt: Organized Retreat (54), any player.
  pursuit    after a successful one, if the moving formation has cavalry:
             Cavalry Pursuit (50, second option), the mover only; its hits are
             losses for the stack that avoided (losses).
  withdraw   fortified destination held by the defender (or an ally), four
             units or fewer (artillery and cavalry count): its controller may
             withdraw them all inside, no dice (13.4). Then a siege if the
             mover has more units; if not, the mover goes back or moves on.
  battle     enemy units still outside the fortifications: the field battle
             (section 14; battle.py).

One sequence at a time per game, in game_variables.tm_engagement; every step
in the journal. The moderator may answer for any player and may close the
sequence (the map stays as it is). The sieges it starts are kept in
game_variables.tm_sieges for the assault (PR 4b). It is on in every game
unless the moderator switches it off for one (game_variables.tm_rules.engagement).
"""
import copy
from types import SimpleNamespace
from typing import Callable, Dict, Iterator, List, Optional, Protocol, Tuple

from ... import deck_engine as de
from . import moves as mv
from . import spring as sp
from . import windows as W
from . import orders as OR

IMPULSE = ("muslim", "portugal", "spain", "france")
CARD = {"rains": "TM-059", "ambush": "TM-048", "organized": "TM-054", "pursuit": "TM-050"}
CARD_NAME = {"rains": "Torrential Rains", "ambush": "Ambush", "organized": "Organized Retreat", "pursuit": "Cavalry Pursuit"}
VP_CAPTIVE = {"muslim": "vp_captive_m", "portugal": "vp_captive_p", "spain": "vp_captive_s", "france": "vp_captive_f"}
WINDOWS = ("rains", "ambush", "organized", "pursuit")


class Port(Protocol):
    def gv(self) -> dict: ...
    def turn(self) -> int: ...
    def players(self) -> List[str]: ...                    # the confirmed TM players
    def save_gv(self, gv: dict) -> None: ...
    def log(self, action_type: str, data: dict) -> None: ...
    def roll(self, n: int, why: str) -> List[int]: ...
    def holds(self, player: str, nid: str) -> bool: ...
    def play_out(self, player: str, nid: str) -> str: ...  # the card leaves the hand; its name


class Refused(ValueError):
    pass


# ── the map, read for the rules ──────────────────────────────────────────────

def _g(gv):
    return SimpleNamespace(game_variables=gv)


def enabled(gv: dict) -> bool:
    """On in every TM game (the owner's decision, 21 November 2026), unless the
    moderator switched it off in this one (tm_rules.engagement = false)."""
    return ((gv or {}).get("tm_rules") or {}).get("engagement") is not False


def _ms(gv) -> list:
    return [m for m in (gv.get("tm_markers") or []) if isinstance(m, dict)]


def _power(m) -> Optional[str]:
    d = de._tm_board_def()
    if m.get("kind") == "unit":
        return de._tm_unit_power(m, d)
    if m.get("kind") == "leader":
        return m["loaned"] if m.get("loan") == LENT else (d["leaders"].get(m.get("id")) or {}).get("power")
    return None


# 5.1 (the owner's ruling of 27 Dec 2026): a leader of the player's other power, at peace with the enemy of the space, lends
# his command to the formation, not his power's war. While its fight lasts his marker says whose units he leads ("loaned",
# as Kemal Reis's does), so that the units his power already had there are nobody's in it.
LENT = "command"


def lend(gv: dict, st: dict) -> Tuple[dict, dict]:
    """(gv, st) with the leaders of a formation that is in st["to"] who only lend it their command counted as of its units'
    power, and theirs no longer one of the sequence's."""
    calm = at_peace(gv, st["turn"], st["to"], st["powers"])[0] if len(st["powers"]) > 1 else []
    out = [q for q in st["powers"] if q in calm and q not in fighters(st)]
    if not out:
        return gv, st
    ids = {p["item"]["id"] for p in st["picks"] if p.get("item")}
    return (dict(gv, tm_markers=[dict(m, loaned=fighters(st)[0], loan=LENT) if m.get("kind") == "leader" and m.get("id") in ids
                                 and _power(m) in out else m for m in _ms(gv)]),
            dict(st, powers=[q for q in st["powers"] if q not in out]))


def give_back(gv: dict) -> dict:
    """The fight is over: each of those leaders is his own power's again (the same gv if there is none)."""
    if not any(m.get("loan") == LENT for m in _ms(gv)):
        return gv
    return dict(gv, tm_markers=[{k: v for k, v in m.items() if k not in ("loaned", "loan")} if m.get("loan") == LENT else m for m in _ms(gv)])


def _is_land_unit(m) -> bool:
    return m.get("kind") == "unit" and (de._tm_board_def()["catalog"].get(m.get("ctype")) or {}).get("unit") != "ns"


def _is_army_leader(m) -> bool:
    return m.get("kind") == "leader" and not (de._tm_board_def()["leaders"].get(m.get("id")) or {}).get("naval")


def player_of(power: Optional[str]) -> Optional[str]:
    return sp._player_of(power) if power else None


def major_of(gv, power: Optional[str]) -> Optional[str]:
    """The power whose wars, alliances and control markers a power's units share (9.2, 21.3):
    an active minor's ally, else the power itself (spring.major_of). For the player who
    commands them: power_player."""
    return sp.major_of(gv, power)


def at_war(gv, a: Optional[str], b: Optional[str]) -> bool:
    """At war, an active minor sharing its ally's wars (21.3)."""
    return bool(a and b) and (sp._at_war(_g(gv), a, b) or sp._at_war(_g(gv), b, a))


def friendly(gv, a: Optional[str], b: Optional[str]) -> bool:
    return bool(a and b) and sp._friendly(_g(gv), a, b)


def holder(gv, ctrl: Optional[str]) -> Optional[str]:
    """Who holds a space with this control marker, for wars: after the Nasrid surrender the
    Moriscos (20.1), the only ones still taking spaces for the Nasrid marker (22.1)."""
    return "morisco" if ctrl == "nasrid" and (gv or {}).get("nasrids_surrender") else ctrl


def board(gv, turn):
    return de._TmBoard(_g(gv), turn)


def held_by(gv, turn, sid: str) -> Optional[str]:
    """The controller of a space, for whose friend or enemy it is (holder)."""
    return holder(gv, board(gv, turn).controller(sid))


def fortified(gv, sid: str) -> bool:
    """Is this space fortified now: printed so, or with a fortress built there (2.1); Paris has "the
    same characteristics as a French home key" (20.7), and Tui is a key after TM-107 (20.4)."""
    if de._tm_is_key(sid, gv) or sid == "anaza" and sid in sieges(gv):       # a siege laid while CASTLE had Añaza fortified
        return True
    t = (de._tm_board_def()["spaces"].get(sid) or {}).get("type")
    return t == "fortified" or any(m.get("kind") == "status" and m.get("type") == "fortress" and m.get("space") == sid
                                            for m in _ms(gv))


def edge(a: str, b: str) -> Optional[str]:
    """The connection between two spaces: 'road', 'pass', or None."""
    for x, y, kind in de._tm_board_def()["edges"]:
        if {x, y} == {a, b}:
            return kind or "road"
    return None


def strait_road(gv, turn, frm: str, to: str, powers) -> bool:
    """2.4, 20.1: from Tangier or Ceuta to Gibraltar (only that way) the pass is a normal
    connection for the Muslim's powers while the Muslim controls Gibraltar."""
    return to == "gibraltar" and frm in ("tangier", "ceuta") and bool(powers) \
        and all(player_of(p) == "muslim" for p in powers) and player_of(board(gv, turn).controller(to)) == "muslim"


def neighbours(sid: str, passes: bool = True) -> List[str]:
    out = []
    for x, y, kind in de._tm_board_def()["edges"]:
        if kind == "pass" and not passes:
            continue
        if x == sid:
            out.append(y)
        elif y == sid:
            out.append(x)
    return sorted(set(out))


def land_at(gv, sid: str) -> Dict[str, dict]:
    """{power: {'units': [...], 'leaders': [...]}} of land units and army leaders in a space."""
    out: Dict[str, dict] = {}
    for m in _ms(gv):
        if m.get("space") != sid or not (_is_land_unit(m) or _is_army_leader(m)):
            continue
        p = _power(m)
        e = out.setdefault(p, {"units": [], "leaders": []})
        (e["units"] if m.get("kind") == "unit" else e["leaders"]).append(m)
    return out


def n_units(units: list) -> int:
    return sum(int(m.get("v") or 0) for m in units)


def n_cav(units: list) -> int:
    d = de._tm_board_def()
    return sum(int(m.get("v") or 0) for m in units if (d["catalog"].get(m.get("ctype")) or {}).get("unit") == "cav")


def best_br(leaders: list) -> int:
    d = de._tm_board_def()
    return max([int((d["leaders"].get(m.get("id")) or {}).get("battle") or 0) for m in leaders] or [0])


def sieges(gv) -> dict:
    s = gv.get("tm_sieges")
    return s if isinstance(s, dict) else {}


def _besieged(gv, sid: str, power: str) -> bool:
    """15: whether this power's units in the space are under siege: those the siege found inside, and
    those who went into a fortress that was empty when it began (a relief force, Mercenary Militias)."""
    s = sieges(gv).get(sid)
    if not s:
        return False
    if power_player(gv, power) == s.get("defender") or power in (s.get("def_powers") or []):
        return True
    from .sieges import inside_powers, outside_powers
    return power in inside_powers(gv, sid, outside_powers(s))


# ── picks: the same shape as a move ({cls, n} or {item}) ─────────────────────

def picks_of(gv, sid: str, powers) -> list:
    """Every land unit and army leader of these powers in a space, as picks."""
    out, classes = [], {}
    for m in _ms(gv):
        if m.get("space") != sid or _power(m) not in powers:
            continue
        if _is_land_unit(m):
            c = sp._cls(m)
            classes[c] = classes.get(c, 0) + int(m.get("v") or 0)
        elif _is_army_leader(m):
            out.append({"item": {"kind": "leader", "id": m.get("id")}})
    return [{"cls": c, "n": n} for c, n in sorted(classes.items())] + out


def picked(gv, sid: str, picks: list) -> Tuple[list, list]:
    """The markers a set of picks stands for (units by class, as many as asked; leaders)."""
    units, leaders = [], []
    ms = _ms(gv)
    for p in picks:
        if p.get("cls"):
            left = int(p.get("n") or 0)
            for m in ms:
                if left <= 0:
                    break
                if m.get("kind") == "unit" and m.get("space") == sid and sp._cls(m) == p["cls"]:
                    units.append(dict(m, v=min(int(m.get("v") or 0), left)))
                    left -= int(m.get("v") or 0)
        elif (p.get("item") or {}).get("kind") == "leader":
            m = next((x for x in ms if x.get("kind") == "leader" and x.get("id") == p["item"].get("id") and x.get("space") == sid), None)
            if m:
                leaders.append(m)
    return units, leaders


def by_class(picks: list) -> Dict[str, int]:
    """The units of the picks, {class: n}: a class given twice adds up."""
    out: Dict[str, int] = {}
    for p in picks or []:
        if p.get("cls"):
            out[p["cls"]] = out.get(p["cls"], 0) + int(p.get("n") or 0)
    return out


def _within(avail: list, picks: list) -> bool:
    have = by_class(avail)
    items = {p["item"]["id"] for p in avail if p.get("item")}
    for p in picks:
        if p.get("cls"):
            if not isinstance(p.get("n"), int) or p["n"] < 1:
                return False
        elif (p.get("item") or {}).get("id") not in items:
            return False
    return bool(picks) and all(n <= have.get(c, 0) for c, n in by_class(picks).items())


def picks_minus(picks: list, gone: list) -> list:
    """The picks without the units in gone."""
    out = []
    for p in picks:
        k = p["n"] - sum(x["n"] for x in gone if x["cls"] == p["cls"]) if p.get("cls") else 0
        if k > 0:
            out.append(dict(p, n=k))
        elif not p.get("cls"):
            out.append(p)
    return out


def excess_artillery(picks: list) -> list:
    """5.3: the siege artillery among these picks beyond one unit for each infantry unit: it
    "cannot be moved or used in assault", and is eliminated when the stack is forced to retreat."""
    units = [p for p in picks if p.get("cls") and mv.cls_parts(p["cls"])[1] != "ns"]
    guns = [p for p in units if mv.cls_parts(p["cls"])[1] == "art"]
    infantry = sum(p["n"] for p in units if mv.cls_parts(p["cls"])[1] not in ("art", "cav"))
    left = sum(p["n"] for p in guns) - infantry
    out = []
    for p in guns:
        if left > 0:
            out.append({"cls": p["cls"], "n": min(left, p["n"])})
            left -= p["n"]
    return out


def _no_excess_artillery(picks: list) -> None:
    n = sum(p["n"] for p in excess_artillery(picks))
    if n:
        raise Refused(f"{n} siege artillery unit{'s' if n != 1 else ''} too many: each one that moves needs an infantry "
                      f"unit with it (5.3)")


def stack_leaves(gv: dict, sid: str, powers, dest: Optional[str], captor: Optional[str], player: Optional[str] = None,
                 shut=()) -> Tuple[dict, dict]:
    """15.3: the stack (player's) of a broken siege goes to dest (5.3: without its artillery in excess of the
    infantry; without the powers it is closed to, shut_out), where it captures an enemy leader alone (13.1),
    or, with no legal space, is eliminated and
    its leaders captured: (new gv, what happened, for the journal)."""
    picks = picks_of(gv, sid, powers)
    if dest:
        gv, picks, note = shut_out(gv, sid, picks, shut, captor)
        guns = excess_artillery(picks)
        gv, _extra = remove_units(gv, sid, guns)       # the whole stack leaves: what goes beyond them is of it too
        gv = relocate(gv, sid, dest, picks_minus(picks, guns + _extra))
        gv, taken = take_alone(gv, dest, [q for q in powers if q not in shut], player)
        return gv, dict({"to": mv.place_name(dest)}, **note, **({"artillery_eliminated": sum(p["n"] for p in guns)} if guns else {}),
                        **({"extra": short_note(_extra)} if _extra else {}),
                        **({"takes": taken} if taken else {}))
    gv, _extra = remove_units(gv, sid, [p for p in picks if p.get("cls")])      # all of them: no more to lose
    caught = [p["item"]["id"] for p in picks if p.get("item")]
    return capture(gv, caught, captor), {"eliminated": True, "captured": caught}


def relocate(gv, frm: str, to: str, picks: list) -> dict:
    """The pieces moved with the map's counter solver (no move checks: the rules moved them)."""
    gv = _tried_follow(copy.deepcopy(gv), frm, to, picks)
    ms, err = mv.shift_all(_ms(gv), frm, [p for p in picks if p.get("cls")], to)
    if err:
        raise Refused(err)
    for p in [p for p in picks if p.get("item")]:
        m = next((x for x in ms if x.get("kind") == p["item"].get("kind") and x.get("id") == p["item"].get("id")
                  and x.get("space") == frm), None)
        if m is not None:
            m["space"] = to
    gv["tm_markers"] = ms
    return gv


def movable(gv, frm: str, to: str, picks: list) -> list:
    """After the Plague's losses (13.1): these picks, or as many of their units as the counters left let go
    (5.3); [] when none of the units may."""
    have = sorted(by_class(picks).items())
    for k in range(sum(n for _c, n in have)):
        for stay in loss_ways(have, k):
            go = picks_minus(picks, [{"cls": c, "n": n} for c, n in stay.items() if n])
            if mv.shift_all(_ms(gv), frm, [p for p in go if p.get("cls")], to)[1] is None:
                return go
    return [] if have else picks


# 13.2: "Units and army leaders that have already tried to intercept a movement in this same
# impulse (whether or not they were successful) may not try to intercept again". Units have
# no names: what is kept is how many of each class, in each space, have tried
# (game_variables.tm_tried = {"at": the impulse, "units": {space: {cls: n}}, "leaders": [ids]};
# absent: nobody has), and it follows them when they are moved or lost.

def _impulse_at(gv, turn) -> Optional[list]:
    """The impulse going on, or None when none is recorded (then no attempt is counted)."""
    from . import impulses as IMP
    i = IMP._last((gv or {}).get("tm_impulse"), turn)
    return None if i is None else [turn, i]


def _tried(gv, turn, key: str = "tm_tried") -> dict:
    t = (gv or {}).get(key)
    return t if isinstance(t, dict) and t.get("at") and t["at"] == _impulse_at(gv, turn) else {}


def note_tried(gv: dict, turn, sid: str, picks: list, key: str = "tm_tried") -> dict:
    """gv with these units and leaders marked: they have tried to intercept in this impulse."""
    at = _impulse_at(gv, turn)
    if at is None:
        return gv
    old = _tried(gv, turn, key)
    units = {s: dict(c) for s, c in (old.get("units") or {}).items()}
    here = units.setdefault(sid, {})
    for p in picks:
        if p.get("cls"):
            here[p["cls"]] = here.get(p["cls"], 0) + int(p.get("n") or 0)
    leaders = sorted(set(old.get("leaders") or []) | {p["item"]["id"] for p in picks if p.get("item")})
    return dict(gv, **{key: {"at": at, "units": units, "leaders": leaders}})


# 16.4: the card a pirate draws from a hand "cannot be played until a future impulse": its instance id,
# with the impulse (game_variables.tm_stolen_cards, private: it would tell which card it is).
STOLEN = "tm_stolen_cards"
STOLEN_TEXT = "Taken by piracy in this impulse: it may not be played until a future one (16.4)"


def note_stolen(gv: dict, turn, inst_id: int) -> dict:
    at = _impulse_at(gv, turn)
    if at is None:
        return gv
    return dict(gv, **{STOLEN: {"at": at, "ids": stolen(gv, turn) + [inst_id]}})


def stolen(gv, turn) -> List[int]:
    """The cards taken by piracy in the impulse going on."""
    return list(_tried(gv, turn, STOLEN).get("ids") or [])


# Torrential Rains (TM-059): "For the rest of the impulse, no land unit of that player may move more
# than 1 space": the units that have moved theirs, kept in the same way (game_variables.tm_wet).
WET = "tm_wet"


def note_wet(gv: dict, turn, sid: str, picks: list, player: Optional[str]) -> dict:
    """gv with these land units and leaders marked as moved, when the rains fell on their player."""
    from . import impulses as IMP
    land = [p for p in picks if mv.pick_cat(p) == "land"]
    return note_tried(gv, turn, sid, land, WET) if land and IMP.rains_on(gv.get("tm_impulse"), turn, player) else gv


def wet_problem(gv, turn, sid: str, picks: list, player: Optional[str]) -> Optional[str]:
    """Why the rains keep these where they are, or None."""
    from . import impulses as IMP
    t = _tried(gv, turn, WET) if IMP.rains_on((gv or {}).get("tm_impulse"), turn, player) else {}
    if not t:
        return None
    done, gone = (t.get("units") or {}).get(sid) or {}, set(t.get("leaders") or [])
    here = {p["cls"]: p["n"] for p in picks_of(gv, sid, mover_powers(picks)) if p.get("cls")}
    if any(p["item"]["id"] in gone for p in picks if p.get("item")) \
            or any(int(p.get("n") or 0) > here.get(p["cls"], 0) - done.get(p["cls"], 0) for p in picks if p.get("cls")):
        return "Torrential Rains: no land unit moves more than 1 space for the rest of this impulse (TM-059)"
    return None


def _tried_follow(gv: dict, frm: str, to: Optional[str], picks: list) -> dict:
    """The units that have tried (13.2), or moved in the rains, moved with their stack (to) or lost
    (None): those first."""
    for key in ("tm_tried", WET):
        gv = _follow(gv, key, frm, to, _wet_moving(gv, frm, picks) if key == WET and to else picks)
    return gv


def _wet_moving(gv: dict, frm: str, picks: list) -> list:
    """Of these units, those the rains mark that leave with them (before they move): "no land unit of
    that player may move more than 1 space" (TM-059), so the ones that have not moved go first."""
    done = ((gv.get(WET) or {}).get("units") or {}).get(frm) or {}
    here = {}
    for m in _ms(gv):
        if m.get("kind") == "unit" and m.get("space") == frm:
            here[sp._cls(m)] = here.get(sp._cls(m), 0) + int(m.get("v") or 0)
    return [dict(p, n=max(0, int(p.get("n") or 0) - max(0, here.get(p["cls"], 0) - done.get(p["cls"], 0))))
            for p in picks if p.get("cls")]


def _follow(gv: dict, key: str, frm: str, to: Optional[str], picks: list) -> dict:
    t = gv.get(key)
    here = ((t or {}).get("units") or {}).get(frm)
    if not here:
        return gv
    units = {s: dict(c) for s, c in t["units"].items()}
    for p in picks:
        k = min(int(p.get("n") or 0), units[frm].get(p.get("cls"), 0))
        if k > 0:
            units[frm][p["cls"]] -= k
            if to:
                dest = units.setdefault(to, {})
                dest[p["cls"]] = dest.get(p["cls"], 0) + k
    return dict(gv, **{key: dict(t, units=units)})


def may_try(gv, turn, sid: str, powers) -> list:
    """The units and army leaders of these powers in a space that have not tried to
    intercept in this impulse (13.2), as picks."""
    t = _tried(gv, turn)
    done, gone = (t.get("units") or {}).get(sid) or {}, set(t.get("leaders") or [])
    out = []
    for p in picks_of(gv, sid, powers):
        if p.get("item"):
            if p["item"]["id"] not in gone:
                out.append(p)
        elif p["n"] > done.get(p["cls"], 0):
            out.append(dict(p, n=p["n"] - done.get(p["cls"], 0)))
    return out


def lent_leaders(gv, turn, sid: str, powers) -> list:
    """13.2, 5.1 (the owner's ruling of 27 Dec 2026): the army leaders of the player's other power, at peace, who may
    lead an interception of these powers' units, the only ones that go: "lent" picks, of those who have not tried."""
    own = land_unit_powers(may_try(gv, turn, sid, powers))
    out = []
    for q in sorted({sp.COMPANION.get(p) for p in own} - set(powers) - {None}):
        out += [dict(p, lent=True) for p in may_try(gv, turn, sid, [q])
                if p.get("item") and set(own) & sp.MULTI.get(p["item"]["id"], set())] if not _besieged(gv, sid, q) else []
    return out


def describe(gv, sid: str, picks: list) -> str:
    parts = [mv.cls_short(p["cls"], p["n"]) for p in picks if p.get("cls")]
    parts += [mv.item_name(p["item"]) for p in picks if p.get("item")]
    return " + ".join(parts) or "nothing"


# ── who answers a move ───────────────────────────────────────────────────────

def mover_powers(picks: list) -> List[str]:
    out = []
    for p in picks:
        pw = mv.cls_parts(p["cls"])[0] if p.get("cls") else (de._tm_board_def()["leaders"].get((p.get("item") or {}).get("id")) or {}).get("power")
        if pw and pw not in out:
            out.append(pw)
    return out


def land_unit_powers(picks: list) -> List[str]:
    """The powers of the land units among the picks (not the leaders, not the ships): 11.0,
    a Home card's move or assault needs one of its power."""
    out = []
    for p in picks:
        if p.get("cls") and mv.pick_cat(p) == "land" and int(p.get("n") or 1) > 0:
            pw = mv.cls_parts(p["cls"])[0]
            if pw and pw not in out:
                out.append(pw)
    return out


def war_powers(picks: list) -> List[str]:
    """Whose wars a formation fights: its land units' ("a unit fights only if its own power is at war", the
    owner's ruling of 27 Dec 2026). A leader of the player's other power lends them his command (5.1), not
    his war; with no unit, the leaders'."""
    return land_unit_powers(picks) or mover_powers(picks)


def fighters(st: dict) -> List[str]:
    """The war_powers of the formation of a sequence (one begun before they were kept: all of its powers)."""
    return st.get("war") or st["powers"]


def at_peace(gv, turn, sid: str, powers) -> Tuple[List[str], List[str]]:
    """2.2, 13.1, 15 (the ruling of 27 Dec 2026): of these powers, those with no war (nor an attack 9.4 or 20.1
    allows) against the enemy of the others in this space, its controller or the units there; and that
    enemy. Nobody (two empty lists) when they are all at war with it, or none is. The one test for a
    formation: moves, transports, sieges, assaults, relief forces and the militia of TM-061."""
    own = [p for p in powers if p not in INDEPENDENT_POWERS]
    if len(own) < 2:
        return [], []
    fights = lambda p, q: enemy(gv, p, q, sid, limited=True)
    ctrl = held_by(gv, turn, sid)
    holds = [ctrl] if ctrl and ctrl not in INDEPENDENT_CONTROL and any(fights(p, ctrl) for p in own) else []
    there = [q for q, f in land_at(gv, sid).items() if f["units"] and q not in powers and q not in INDEPENDENT_POWERS
             and any(fights(p, q) for p in own)]
    calm = [p for p in own if holds and not fights(p, ctrl) or there and not any(fights(p, q) for q in there)]
    return calm, sorted(set(holds + there)) if calm else []


def peace_problem(gv, turn, sid: str, powers) -> Optional[str]:
    """at_peace in words, or None."""
    calm, against = at_peace(gv, turn, sid, powers)
    if not calm:
        return None
    names = lambda qs: ", ".join(mv.power_name(q) for q in qs)
    return (f"{mv.place_name(sid)}: {names(calm)} not at war with {names(against)}; a formation enters, attacks or besieges only "
            f"where all its units are at war, and another power's leader or units do not lend them theirs (2.2, 13.1)")


def land_unit_powers_at(gv, place: str) -> List[str]:
    """The powers with land units in a space or a box (a Foreign War card's)."""
    return [q for q, f in land_at(gv, place).items() if n_units(f["units"]) > 0]


def home_card_powers(gv, powers) -> List[str]:
    """The powers of the land units taking part, for a Home card's CP (11.0): the Nasrid exiles
    are North African units too (22.1)."""
    return list(powers) + (["north_africa"] if "nasrid" in powers and (gv or {}).get("nasrids_surrender") else [])


INDEPENDENT_POWERS = ("independent", "guanche", "tribal")
# the controllers of independent spaces: Ragusa's home is independent too (21.8; its
# garrison and squadron are independent units), the staging report of 13 Dec 2026; and
# Tunis's ("the independent space of Tunis", 21.8)
INDEPENDENT_CONTROL = INDEPENDENT_POWERS + ("ragusa", "tunis")


def uprising_spaces(gv) -> set:
    return {m.get("space") for m in _ms(gv) if m.get("kind") == "piece" and m.get("type") == "moriscos_up"}


def unrest_spaces(gv, powers) -> set:
    """The spaces in Unrest for these powers: the Unrest markers, and the Morisco Uprising
    markers, which "act as if they are in Unrest for all powers except the Nasrid" (20.1)."""
    out = {m.get("space") for m in _ms(gv) if m.get("kind") == "status" and m.get("type") == "unrest"}
    if not set(powers or []) <= {"nasrid", "morisco"}:
        out |= uprising_spaces(gv)
    return out


def power_player(gv, power: Optional[str]) -> Optional[str]:
    """The player who commands a power's units: a major's own, a minor's ally (21.3), the
    Papacy's ally or, with the Muslim's Borgia and Alexander VI, the Muslim (21.7)."""
    pl = player_of(power)
    if pl or not power:
        return pl
    if power == "papacy":
        from . import borgia as BG
        return BG.papal_player(gv)
    return minor_player(gv, [power])


def control_power(gv, q: Optional[str]) -> Optional[str]:
    """Whose control marker a space gets when q's units win it: their major power's (9.2, 21.3),
    a minor having none of its own; the Nasrid's for the Moriscos (20.1); for Papal units the
    Papacy's own only while the Muslim runs it through Borgia, else its ally's (21.7)."""
    if q == "morisco":
        return "nasrid"
    if q == "papacy":
        from . import borgia as BG
        from . import minors as MN
        ally = BG.papal_player(gv)
        return q if BG.active(gv) or not ally else MN.MAIN_POWER[ally]
    return major_of(gv, q)


def guanche_player(gv) -> Optional[str]:
    """21.8: "During that impulse, the Guanche units are controlled by the player that
    played one of these events": the player of the impulse under way whose event says so."""
    from . import impulses as IMP
    st = (gv or {}).get("tm_impulse") or {}
    o = IMP.spending(st, st.get("turn"))              # a Headline's too (10)
    g = (o or {}).get("grants") or {}
    return o["player"] if g.get("guanche_ok") or g.get("guanche_move") else None


def threat_player(gv) -> Optional[str]:
    """21.7 Threat to Rome: "a Christian player may spend CPs to recruit, move, or assault with
    Papal land units (within Papal home spaces), even though they are not a Papal ally": the
    Christian player of the impulse under way, while the threat lasts."""
    from . import impulses as IMP
    from .actions import threat_to_rome
    st = (gv or {}).get("tm_impulse") or {}
    o = IMP.spending(st, st.get("turn"))              # a Headline's too (10)
    if not o or o.get("player") not in ("spain", "france", "portugal"):
        return None
    return o["player"] if threat_to_rome(gv, st.get("turn")) else None


def guanches(powers) -> bool:
    """A formation of Guanches alone (21.8)."""
    return bool(powers) and set(powers) <= {"guanche"}


def guanche_clear(gv: dict, sid: str) -> dict:
    """21.8: the Guanches "remove control markers from other Powers in Canary Islands spaces at
    no cost when entering an unoccupied space controlled by another power (even fortified
    spaces)", or on winning the field battle there."""
    if (de._tm_board_def()["spaces"].get(sid) or {}).get("zone") != "Canarias":
        return gv
    here = [q for q, f in land_at(gv, sid).items() if f["units"]]
    if here != ["guanche"] or not any(m.get("kind") == "control" and m.get("space") == sid for m in _ms(gv)):
        return gv
    return dict(gv, tm_markers=[m for m in _ms(gv) if not (m.get("kind") == "control" and m.get("space") == sid)])


def mover_player(gv, picks: list) -> Optional[str]:
    """The player moving these picks; Borgia (an independent leader) is the player's he serves (TM-120)."""
    for q in mover_powers(picks):
        pl = power_player(gv, q)
        if pl:
            return pl
        if q == "guanche":
            return guanche_player(gv)
        if q == "papacy" and "papacy" in land_unit_powers(picks):
            return threat_player(gv)
    if any((p.get("item") or {}).get("id") == "borgia" for p in picks):
        return (gv or {}).get("tm_borgia_by")
    return None


MUSLIM_LAND = ("north_africa", "nasrid")
GIB_TRUCE = frozenset(("castile", "nasrid"))


def gibraltar_fight(gv, a: Optional[str], b: Optional[str], sid: Optional[str]) -> bool:
    """20.1: "Leaders and military units from Castile and the Nasrid Kingdom of Granada
    are able to fight in the Gibraltar space even if those two powers are not currently
    at war." (Staging, 22 Dec 2026: the Muslim moved a big stack into Gibraltar, full of
    Castilians, and no battle started: every test here asked only for a war.) Not while the two are
    allies: "spaces controlled by either power become friendly to both" (9.2), and a friend's space is
    not entered to fight, besieged nor assaulted (a reading; the owner has been asked)."""
    side = {"nasrid" if x == "morisco" else x for x in (a, b)}          # Nasrid units still, before the surrender
    return sid == "gibraltar" and side == set(GIB_TRUCE) and not (gv or {}).get("nasrids_surrender") \
        and not friendly(gv, a, b)


def gibraltar_truce(gv) -> bool:
    """20.1's special rules for Gibraltar hold: Castile and the Nasrid Kingdom, while it stands, not at war."""
    return not (gv or {}).get("nasrids_surrender") and not at_war(gv, "castile", "nasrid")


# 9.4 "Limited Major Power Units" (the Beltranejos and Catalonia): the home spaces their
# units may enter, control and fight in, and the powers that, at war with Spain, may fight
# them there though not at war with them.

def limited_homes(gv, q: Optional[str]) -> Optional[set]:
    """9.4: whose home spaces this power's units may enter; None: any."""
    if q == "beltranejos":                          # Portugal's too while they are its allies
        return {"castile", "beltranejos"} | (set() if sp.dip.alcacovas_signed(gv) else {"portugal"})
    if q == "catalonia":                            # and Roussillon (limited_barred)
        return {"catalonia", "aragon", "france"}
    return None


# 18.5 "Catalan units may return to spaces with French control markers in Roussillon"; 22.1 counts the
# Catalan control markers there; the Scenario Book's example, p. 16, takes them across it
ROUSSILLON = ("perpignan", "ceret")


def home_of(gv, sid: str) -> set:
    """Whose home space it is: printed, and Castile's too the Nasrid ones after their surrender (22.1)."""
    sp_ = de._tm_board_def()["spaces"].get(sid) or {}
    out = {h for h in (sp_.get("home"), sp_.get("home2")) if h}
    return out | {"castile"} if "nasrid" in out and (gv or {}).get("nasrids_surrender") else out


def limited_barred(gv, q: Optional[str], sid: str) -> bool:
    """9.4: units of a limited power may not enter, control or fight in this space."""
    homes = limited_homes(gv, q)
    return homes is not None and not homes & home_of(gv, sid) and not (q == "catalonia" and sid in ROUSSILLON)


def truce_barred(gv, q: Optional[str], sid: str) -> Optional[str]:
    """20.1, while Castile and the Nasrid Kingdom are not at war: "units from either Aragon or the North
    African Alliance are not able to enter Gibraltar, though Ferdinand may enter"; and "Castilians may not
    enter Nasrid home spaces, nor may Nasrids enter spaces other than Gibraltar that are home spaces for
    Castile", whoever holds them (but themselves: Alhama after TM-100)."""
    if sid == "gibraltar":
        return "Aragonese and North African units may not enter Gibraltar (Ferdinand may) (20.1)" \
            if q in ("aragon", "north_africa", "ottoman") and gibraltar_truce(gv) else None
    q = "nasrid" if q == "morisco" else q
    homes = {(de._tm_board_def()["spaces"].get(sid) or {}).get(k) for k in ("home", "home2")}
    if not (q == "castile" and "nasrid" in homes and "castile" not in homes or q == "nasrid" and "castile" in homes) \
            or not gibraltar_truce(gv):
        return None
    if any(m.get("kind") == "control" and m.get("space") == sid and player_of(m.get("power")) == player_of(q) for m in _ms(gv)):
        return None
    if q == "castile":
        return f"until Castile and the Nasrids are at war, Castilians may not enter Nasrid home spaces: {mv.place_name(sid)} (20.1)"
    return f"until Castile and the Nasrids are at war, Nasrids may not enter Castilian home spaces but Gibraltar: {mv.place_name(sid)} (20.1)"


FERDINAND = ("ferdinand", "ferdinand_aragon")          # the two sides of his counter (20.5)
CASTILE_ONLY = "Aragonese land units and Ferdinand never go to the Canary Islands (21.8, Castile Only)"


def castile_only(sid: str, q: Optional[str] = None, leaders=()) -> bool:
    """21.8: "The Spanish player can never move Aragonese land units or the leader Ferdinand to the
    Canary Islands spaces": units of q, or one of these leaders, to sid, by any way in."""
    return (de._tm_board_def()["spaces"].get(sid) or {}).get("zone") == "Canarias" \
        and (q == "aragon" or any(l in FERDINAND for l in leaders))


def barred(gv, q: Optional[str], sid: str) -> Optional[str]:
    """Why units of this power may not enter this space whoever holds it, or None: the limited
    powers (9.4), the Moriscos (20.1), the truce of Castile and the Nasrids (20.1), the Canaries (21.8). One test for every way in:
    moves, interceptions, avoiding battle, retreats and the Spring Deployment."""
    if limited_barred(gv, q, sid):
        return (f"{mv.power_name(q)} units may not enter {mv.place_name(sid)}: they enter only the home "
                f"spaces of {', '.join(mv.power_name(h) for h in sorted(limited_homes(gv, q)))}"
                f"{' and Roussillon' if q == 'catalonia' else ''} (9.4)")
    sp_ = de._tm_board_def()["spaces"].get(sid) or {}
    if q == "morisco" and "nasrid" not in (sp_.get("home"), sp_.get("home2")):
        return "Morisco units move, control spaces and assault only into original Nasrid home spaces (20.1)"
    return truce_barred(gv, q, sid) or (CASTILE_ONLY if castile_only(sid, q) else None)


def control_for(gv, q: str, sid: str) -> str:
    """Who gains control of a space taken by this power's units: the Nasrid Kingdom for the
    Moriscos (20.1); Portugal for the Beltranejos in a Portuguese home space while they are
    allies, and France for the Catalans in a French one (9.4)."""
    homes = home_of(gv, sid)
    if q == "beltranejos" and "portugal" in homes and not sp.dip.alcacovas_signed(gv):
        return "portugal"
    if q == "catalonia" and "france" in homes and "catalonia" not in homes:
        return "france"
    return "nasrid" if q == "morisco" else q


def who_leaves(gv, sid: str, powers) -> List[str]:
    """14.1, 15.3: "remaining units and army leaders ... must retreat": of these powers, those that still
    have units in sid, or else leaders there: a retreat is legal or not for them, not for one wiped out."""
    here = land_at(gv, sid)
    return next((x for x in ([q for q in powers if (here.get(q) or {}).get(k)] for k in ("units", "leaders")) if x), list(powers))


def retreat_as(powers, to: str) -> List[str]:
    """Those of these powers whose units a retreat to this space has to suit: not the Papal ones out of
    their homes, which are eliminated (21.7) and hold nobody back."""
    from . import papal_front as PF
    return [q for q in powers if q != "papacy" or to in PF.HOMES] or list(powers)


def where_some_may(powers, legal) -> List[str]:
    """14.1, 15.3: the spaces a stack of these powers may retreat to: those legal for them all or, with none,
    those legal for one at least, where the units of the others are eliminated (closed_to; the author's
    answer 4.5 of 27 Dec 2026). legal(powers): the spaces that suit every one of these."""
    from . import papal_front as PF
    out = legal(powers)
    if out or len(powers) < 2:
        return out
    return list(dict.fromkeys(s for q in powers for s in legal([q]) if q != "papacy" or s in PF.HOMES))


def closed_to(powers, legal, dest: Optional[str]) -> List[str]:
    """Those of these powers whose units may not go to dest with the others (where_some_may)."""
    if not powers or not dest or dest in legal(powers):
        return []
    shut = [q for q in retreat_as(powers, dest) if dest not in legal([q])]
    return shut if set(powers) - set(shut) else []


def shut_out(gv, sid: str, picks: list, shut, captor: Optional[str]) -> Tuple[dict, list, dict]:
    """The pieces of the powers a retreat's space is closed to: units eliminated, leaders captured, as with
    no legal space (14.1). (gv, the picks that go on, what to add to the journal's entry)."""
    if not shut:
        return gv, picks, {}
    lost = [p for p in picks if set(mover_powers([p])) & set(shut)]
    ids = [p["item"]["id"] for p in lost if p.get("item")]
    note = {"shut_out": describe(gv, sid, lost), "shut_powers": [mv.power_name(q) for q in shut]}
    gv, _extra = remove_units(gv, sid, [p for p in lost if p.get("cls")])
    gv = capture(gv, ids, captor)
    if _extra:                                        # part of a power's units stay inside (14.1)
        note["shut_out"] += " " + short_note(_extra)
    return gv, [p for p in picks if p not in lost], note


def open_to(gv, sid: str, powers, spaces: List[str]) -> List[str]:
    """The spaces a stack of these powers may leave sid for (barred): those open to all its land units
    (a retreat takes the stack together, 14.1, 15.3; the owner's ruling of 27 Dec 2026)."""
    here = [q for q in powers if (land_at(gv, sid).get(q) or {}).get("units")]
    return [s for s in spaces if not any(barred(gv, q, s) for q in here)]


# who may fight them so, and the crown whose home spaces are open to those attacks too
_LIMITED_FOES = {"beltranejos": (("france", "nasrid", "north_africa"), "castile"),
                 "catalonia": (("portugal", "nasrid", "north_africa"), "aragon")}


def limited_war(gv, a: Optional[str], b: Optional[str], sid: Optional[str]) -> bool:
    """9.4: a may enter, control and attack b in this space though they are not at war: one is
    a limited power, the other is at war with Spain (for the Beltranejos, only after the Peace
    of Alcaçovas). The limited power attacks so only in its own home spaces."""
    a, b = major_of(gv, a), major_of(gv, b)              # the Ottomans, North African units (20.2)
    lim, foe = (b, a) if b in _LIMITED_FOES else (a, b)
    if not sid or lim not in _LIMITED_FOES or foe not in _LIMITED_FOES[lim][0] or not at_war(gv, foe, "castile") \
            or (lim == "beltranejos" and not sp.dip.alcacovas_signed(gv)) or friendly(gv, a, b):
        return False
    homes = home_of(gv, sid)
    return lim in homes or (b == lim and _LIMITED_FOES[lim][1] in homes)


def enemy(gv, p: Optional[str], q: Optional[str], sid: Optional[str] = None, limited: bool = False) -> bool:
    """2.2: is q an enemy of this power (not of its player's other one) in this space? The one test, with
    the rulebook's exceptions: the Moriscos always at war with Spain after the surrender (20.1, 9.4), the
    Papacy's own wars and Borgia's (21.7) (all in at_war); Castile and the Nasrids in Gibraltar without a
    war (20.1); the Papacy addendum's war in the Papal home spaces only (papal_front.front); and, where 9.4
    lets one of the two attack the other without a war, both, for everything (the owner's ruling of 27 Dec 2026).
    limited: may p attack q there (9.4: the limited power, only at home). At sea: naval.naval_war."""
    from . import papal_front as PF
    return bool(p and q) and (at_war(gv, p, q) or gibraltar_fight(gv, p, q, sid) or PF.front(gv, p, q, sid)
                              or limited_war(gv, p, q, sid) or not limited and limited_war(gv, q, p, sid))


def _enemy_of(gv, powers, q, sid: Optional[str] = None, by_them: bool = False) -> bool:
    """An enemy there (enemy); and independent units (21.8) defend against any power that enters
    their space, as an inactive minor does (21.1); in some home spaces the limited powers (9.4;
    by_them: it is q who attacks)."""
    if q in INDEPENDENT_POWERS and not all(p in INDEPENDENT_POWERS for p in powers):
        return True
    if guanches(powers) and q not in INDEPENDENT_POWERS:
        return True                                 # 21.8: the Guanches fight whoever is in their islands
    return any(enemy(gv, *((q, p) if by_them else (p, q)), sid, limited=True) for p in powers)


def _side_of(gv, q: Optional[str]) -> Optional[str]:
    """The player q's units fight for, an active minor's ally included (21.3); the Papacy's
    are nobody's here: it has wars of its own (21.7)."""
    return player_of(major_of(gv, q))


def defenders_in(gv, to: str, powers) -> Dict[str, dict]:
    """Land forces in the destination that fight the mover: enemies, and the
    powers allied with an enemy there (9.2: they combine their defence)."""
    from . import papal_front as PF
    here = land_at(gv, to)
    enemies = {q for q in here if _enemy_of(gv, powers, q, to)}
    if "papacy" in here and PF.defends(gv, powers, to, board(gv, 1).controller(to)):
        enemies.add("papacy")                       # the addendum, 8: they defend as the ally's allies
    movers = {_side_of(gv, p) for p in powers} - {None}
    out = {}
    for q, f in here.items():
        if q in enemies or any(friendly(gv, q, e) for e in enemies):
            if q not in powers and _side_of(gv, q) not in movers:
                out[q] = f
    return out


def avoid_groups(gv, sid: str, powers) -> List[dict]:
    """13.3: "each major power may, in Impulse Order, announce and resolve an avoid battle
    attempt", an allied minor's units "as a single group with units of their affiliated major
    power": [{player, powers}]. Two powers of a player go together only with a leader there who
    commands both (9.2, 5.1); Spain's minors go with whichever of its powers comes first."""
    lids = [m.get("id") for m in _ms(gv) if m.get("kind") == "leader" and m.get("space") == sid]
    lead = [sp.MULTI.get(i, set()) for i in lids]
    groups: List[dict] = []
    for q in sorted(powers, key=lambda q: q == "papacy" or major_of(gv, q) != q):   # the majors first
        pl, mj = power_player(gv, q), major_of(gv, q)
        mj = "nasrid" if mj == "morisco" else mj
        for g in groups:
            same = {mj, g["major"]}
            if g["player"] == pl and (pl is None or len(same) == 1 or q == "papacy" or "spain" in same
                                      or any(same <= x for x in lead)) and not sp.morisco_mix(gv, g["powers"] + [q], lids):
                g["powers"].append(q)
                break
        else:
            groups.append({"player": pl, "powers": [q], "major": mj})
    return [{"player": g["player"], "powers": g["powers"]} for g in groups]


def _may_go_first(gv, st: dict) -> List[dict]:
    """The other stacks of the player asked that may still try to intercept (13.2), as with ships (16.1)."""
    i, cands = st["ci"], st["cands"] or []
    if i >= len(cands):
        return []
    return [c for c in cands[i + 1:] if c["player"] == cands[i]["player"]
            and (not st.get("iwin") or _still_may(gv, st, c["powers"])) and may_try(gv, st["turn"], c["space"], c["powers"])]


def intercept_candidates(gv, turn, frm: str, to: str, powers, mover_player: str) -> List[dict]:
    """13.2 (printed): the enemy stacks that may try to intercept, in Impulse Order."""
    ctrl = held_by(gv, turn, to)
    if fortified(gv, to) and any(friendly(gv, p, ctrl) for p in powers) and to not in sieges(gv):
        return []                                   # a friendly fortified space not under siege
    dest = land_at(gv, to)
    dest_units = {q for q, f in dest.items() if f["units"]}
    if dest_units and to in sieges(gv):
        from .sieges import inside_powers, outside_powers
        if any(dest[q]["units"] for q in inside_powers(gv, to, outside_powers(sieges(gv)[to]))):
            return []                                   # "units under siege (from any power) in that space"
    # 13.1: "Adjacent units from a power with units in the space are also considered as enemy
    # units and may intercept into the space": an ally of the enemy, standing there with it
    there = {major_of(gv, q) for q, f in defenders_in(gv, to, powers).items()
             if f["units"] and not any(friendly(gv, p, q) for p in powers)}
    out = []
    straits = [s for s in ("ceuta", "tangier") if strait_road(gv, turn, s, to, MUSLIM_LAND)]     # 20.1: no pass that way
    for s in sorted(set(neighbours(to, passes=False)) | set(straits)):          # never across a pass
        if s == frm:
            pass                                     # the space it left may hold enemies too
        by_player: Dict[str, dict] = {}
        for q, f in land_at(gv, s).items():
            if not (_enemy_of(gv, powers, q, to, by_them=True) or major_of(gv, q) in there) or _besieged(gv, s, q):   # the fight is in `to`
                continue
            if barred(gv, q, to) or (s in straits and player_of(q) != "muslim"):
                continue
            left = may_try(gv, turn, s, [q])         # those that have not tried yet in this impulse
            f = {"units": [p for p in left if p.get("cls")], "leaders": [p for p in left if p.get("item")]}
            if not left:
                continue
            pl = power_player(gv, q)                 # an allied minor's units intercept as their ally's (21.3)
            if not pl or pl == mover_player or q == "papacy" and _papal_bound(gv, to):
                continue
            if not f["units"] and not any(friendly(gv, q, r) for r in dest_units):
                continue                             # leaders alone: only to join friendly units
            if dest_units and not all(r == q or friendly(gv, q, r) for r in dest_units):
                continue
            if not dest_units and fortified(gv, to) and not (ctrl == q or friendly(gv, q, ctrl)):
                continue                             # an empty fortified space: its controller or an ally
            if not (ctrl is None or ctrl in INDEPENDENT_CONTROL       # no power's (2.2): not barred
                    or ctrl == q or friendly(gv, q, ctrl) or enemy(gv, q, ctrl, to, limited=True)):
                continue
            e = by_player.setdefault(pl, {"player": pl, "space": s, "powers": []})
            e["powers"].append(q)
        out += list(by_player.values())
    out.sort(key=lambda c: (IMPULSE.index(c["player"]) if c["player"] in IMPULSE else 9, c["space"]))
    return out


def _papal_bound(gv, to: str) -> bool:
    """21.7: Papal land units may not leave the Papal home spaces, but under the Muslim's Borgia."""
    from . import borgia as BG
    from . import papal_front as PF
    return to not in PF.HOMES and not BG.active(gv)


def avoid_destinations(gv, turn, to: str, frm: str, q: str) -> List[str]:
    """13.3: where power q's units may go to avoid battle."""
    b = board(gv, turn)
    out = []
    blocked = {m.get("space") for m in _ms(gv) if m.get("kind") == "status" and m.get("type") == "plague"} \
        | unrest_spaces(gv, [q])                    # the Morisco Uprising markers too (20.1)
    for s in neighbours(to):
        if s == frm or s in blocked or not b.in_play(s) or barred(gv, q, s):
            continue
        c = holder(gv, b.controller(s))
        if not (c == q or friendly(gv, q, c)):
            continue
        if shut_by_enemy(gv, s, [q]):
            continue
        out.append(s)
    return out


def shut_by_enemy(gv, sid: str, powers) -> bool:
    """13.3, 14.1, 15.3: enemies of one of these powers bar a stack that leaves for this space: their units; a
    leader alone only in a fortified one, for in the open he is captured (13.1; the ruling of 27 Dec 2026)."""
    return any(f["units"] or f["leaders"] and fortified(gv, sid) for r, f in land_at(gv, sid).items()
               if r not in powers and any(enemy(gv, q, r, sid) for q in powers))


def captor_of(player: Optional[str], powers) -> Optional[str]:
    """Who keeps the leaders this formation takes: its player; nobody when it is of Guanches, whoever moves
    them: independents take no prisoners (14 step 9, 15.1 step 9, 21.8), the leaders go to the Turn Track."""
    return None if guanches(powers) else player


def take_alone(gv: dict, sid: str, powers, captor: Optional[str]) -> Tuple[dict, List[str]]:
    """13.1: the enemy leaders "alone in an unfortified space when enemy land units enter" (a stack that avoids
    battle or retreats there too) are captured: (gv, their names for the journal)."""
    here = land_at(gv, sid)
    mine = [q for q in powers if (here.get(q) or {}).get("units")]
    them = {q: f for q, f in here.items() if q not in powers and any(enemy(gv, p, q, sid) for p in mine)}
    if fortified(gv, sid) or any(f["units"] for f in them.values()):
        return gv, []
    ids = [m.get("id") for f in them.values() for m in f["leaders"]]
    return capture(gv, ids, captor), [(de._tm_board_def()["leaders"].get(i) or {}).get("name", i) for i in ids]


# ── the sequence ─────────────────────────────────────────────────────────────

def state(gv) -> Optional[dict]:
    st = (gv or {}).get("tm_engagement")
    return st if isinstance(st, dict) and st.get("step") != "done" else None


def needs_sequence(gv, turn, frm: str, to: str, picks: list, transport: bool = False) -> bool:
    """Does this move open the 13.1 sequence? A land move along a connection (or the
    landing of a naval transport, 16.3 step 3) with an enemy in the destination or
    next to it able to intercept."""
    if not enabled(gv) or not picks or any(mv.pick_cat(p) != "land" for p in picks) or not (edge(frm, to) or transport):
        return False
    powers = war_powers(picks)
    mp = mover_player(gv, picks)
    return bool(defenders_in(gv, to, powers) or intercept_candidates(gv, turn, frm, to, powers, mp))


def start(port: Port, frm: str, to: str, picks: list, by: str, warnings: Optional[list] = None,
          cost: Optional[int] = None, transport: bool = False) -> dict:
    """The 13.1 sequence for a move into the enemy. warnings: what the move
    breaks (castle/games/tm/movecheck.py), for the journal; None from callers
    that did not check it (then only the formation size is noted)."""
    gv = port.gv()
    if state(gv):
        raise Refused(busy_text(state(gv)))
    why = mv.problem(gv, frm, to, picks, port.turn())
    if why:
        raise Refused(why)
    relocate(gv, frm, to, picks)        # the counters must allow the split now (5.3), not when it enters:
    powers = mover_powers(picks)        # refused there, it would stop whoever answers last
    mover = mover_player(gv, picks)
    units, leaders = picked(gv, frm, picks)
    limit, _bonus = sp.formation_limit(leaders, units, gv)
    st = {"id": int(((gv.get("tm_engagement") or {}).get("id") or 0)) + 1, "turn": port.turn(), "mover": mover,
          "powers": powers, "war": war_powers(picks), "from": frm, "to": to, "picks": picks,
          "cost": cost if cost is not None else 2 if edge(frm, to) == "pass" else 1,
          "step": "rains", "waiting": [p for p in port.players() if p != mover], "notes": [],
          "cands": None, "ci": 0, "iwin": None, "avoiders": None, "ai": 0, "pending": None}
    st["met"] = any(not _besieged(gv, to, q) for q in defenders_in(gv, to, fighters(st)))
    if warnings is None and n_units(units) > limit:
        st["notes"].append(f"formation of {n_units(units)} units over its limit of {limit} (5.1)")
    if transport:
        st["transport"] = True          # 16.3: lands from the sea; beaten, it is eliminated
        st["notes"].append("naval transport: the landing is treated as a move; if it loses the field battle, "
                           "the transported units are eliminated and their leaders captured (16.3)")
    gv = dict(gv, tm_engagement=st)
    from .movecheck import morisco_mark
    morisco_mark(gv, port.turn(), picks)
    port.save_gv(gv)
    port.log("tm_engage_start", {"id": st["id"], "mover": mover, "from": mv.place_name(frm), "to": mv.place_name(to),
                                 "what": describe(gv, frm, picks),
                                 "cost": st["cost"], "notes": st["notes"], **({"warnings": warnings} if warnings else {})})
    return _advance(port)


# 21.1, 21.3, 21.8: a minor power's units answer through the player it is allied
# to; an inactive minor or an independent has no player, and its units "simply
# defend": the server answers for it at once with what follows.
def _stand_in_retreat(st):
    """21.1: an inactive minor (or independents) that lost keeps up to four units inside its
    fortification and loses the rest; in an open space it retreats where it can (as does the
    rest of a power whose player is not in the game)."""
    pend = st.get("pending") or {}
    room = int(pend.get("inside_max") or 0)
    if room:
        inside, out = [], set()                       # out: the powers left outside, who need a space for all (14.1)
        for p in [x for x in pend.get("avail") or [] if x.get("cls")]:
            k = min(int(p.get("n") or 0), room)
            if k:
                inside.append({"cls": p["cls"], "n": k})
                room -= k
            if k < int(p.get("n") or 0):
                out.add(mv.cls_parts(p["cls"])[0])
        fit = [s for s in pend.get("destinations") or [] if not out & set((pend.get("shut") or {}).get(s) or [])]
        return "retreat", {"to": None if None in st["waiting"] else (fit or pend.get("destinations") or [None])[0], "inside": inside}
    return "retreat", {"to": (pend.get("destinations") or [None])[0], "inside": []}


# 21.1: with four units or fewer an inactive minor (or independents) always withdraws inside
STAND_IN = {"intercept": ("decline", {}), "avoid": ("decline", {}), "withdraw": ("withdraw", {}),
            "charge": ("no_charge", {}), "combat": ("done", {}),
            "retreat": _stand_in_retreat,
            "break": lambda st: ("break", {"to": ((st.get("pending") or {}).get("destinations") or [None])[0]})}


def minor_player(gv, powers) -> Optional[str]:
    """The player a minor power among these is allied to (21.3), if any."""
    from . import diplomacy as dip
    mins = dip.minors(gv)
    for q in powers or []:
        if q == "papacy":
            from . import borgia as BG
            if BG.papal_player(gv):
                return BG.papal_player(gv)
            continue
        ctrl = (mins.get(q) or {}).get("control")
        if ctrl and player_of(ctrl):
            return player_of(ctrl)
    return None


def _stand_in(port: Port, gv: dict, st: dict) -> Optional[dict]:
    """A question put to a side no player answers for: to the minor's ally, or
    answered at once. None when everybody it waits for is a player."""
    players = port.players()
    lost = [w for w in st["waiting"] if w not in players]
    if not lost:
        return None
    pend = st.get("pending") or {}
    ally = minor_player(gv, pend.get("powers") or (st.get("battle") or {}).get("def", {}).get("powers"))
    if ally in players:
        st["waiting"] = [ally if w in lost else w for w in st["waiting"]]
        _set(port, st)
        return _advance(port)
    v = STAND_IN.get(pend.get("ask") or st["step"])
    if v is None:
        return st                                     # nothing to say for it: the moderator answers or closes it
    action, data = v(st) if callable(v) else v
    try:
        return answer(port, lost[0], action, data)
    except Refused:
        return st


def busy_text(st: dict) -> str:
    """Why nothing else moves now: which sequence is open and whom it waits for
    (an open card window does not say who, windows.py)."""
    who = lambda p: {"muslim": "Muslim", "portugal": "Portugal", "spain": "Spain", "france": "France"}.get(p, p)
    if st.get("kind") == "assault":
        what = f"{who(st.get('mover'))}'s assault on {mv.place_name(st.get('to'))}"
    elif st.get("kind") == "ocean_piracy":
        what = f"{who(st.get('mover'))}'s Nao piracy in {mv.place_name(st.get('to'))} against {who(st.get('target'))}"
    elif st.get("kind") == "nao_cargo":
        what = f"{who(st.get('mover'))}'s damaged Nao in {mv.place_name(st.get('to'))}"
    elif st.get("kind") == "piracy":
        what = f"{who(st.get('mover'))}'s piracy in {mv.place_name(st.get('to'))} against {mv.power_name(st.get('target'))}"
    elif st.get("kind") == "ov_war":
        what = "a round of the Ottoman-Venetian War"
    elif st.get("outbreak"):
        what = f"the naval battle in {mv.place_name(st.get('to'))} at the outbreak of war"
    else:
        what = (f"{who(st.get('mover'))}'s {'naval ' if st.get('kind') in ('naval', 'nao_voyage') else ''}move "
                f"{mv.place_name(st.get('from'))} → {mv.place_name(st.get('to'))}")
    if W.is_window(st):
        wait = "a possible card from another player"
    elif st.get("waiting"):
        wait = ", ".join(who(p) for p in st["waiting"] if p) or "a garrison without a player"
    else:
        wait = "nobody (the moderator can close it)"
    return (f"{what} is still being resolved (waiting for {wait}). Finish it first in its panel, in the “Now” tab; "
            f"the moderator can close it")


def _set(port: Port, st: dict) -> None:
    gv = dict(port.gv(), tm_engagement=st)
    port.save_gv(gv)


def _window(st, kind: str, who: List[str], **ctx) -> dict:
    st["step"] = kind
    st["waiting"] = who
    st["pending"] = ctx or None
    return st


def _advance(port: Port) -> dict:
    """Run the steps that need nobody, up to the next one that waits for a player."""
    for _ in range(200):
        gv = port.gv()
        st = copy.deepcopy(gv.get("tm_engagement"))
        if st and st.get("waiting") and not (st.get("pending") or {}).get("screened") \
                and (not W.is_window(st) or st.get("step") in OR.COMBAT_STEPS):
            # a decision the player gave ahead of time (orders.py, 22 Dec 2026)
            out = OR.apply(port, gv, st)
            if out is not None:
                return out
        if st and W.is_window(st) and st.get("waiting") and not (st.get("pending") or {}).get("screened"):
            # a card window waits only for those who want to be asked (windows.py)
            # who the rule lets answer, kept: a player set to never who is watching may still
            # play a card into the window while it waits for someone else (14 Dec 2026)
            eligible = list(st["waiting"])
            st["waiting"] = W.screen(gv, st, port.holds, getattr(port, "has_cards", None))
            st["pending"] = dict(st.get("pending") or {}, screened=True, eligible=eligible)
            if not st["waiting"]:
                st = _close_unasked(port, st)
            _set(port, st)
            continue
        if st and st.get("waiting") and not W.is_window(st):
            out = _stand_in(port, gv, st)
            if out is not None:
                return out
        if not st or st.get("step") == "done" or st.get("waiting"):
            if (not st or st.get("step") == "done") and give_back(gv) is not gv:
                port.save_gv(give_back(gv))
                gv = port.gv()
            if (not st or st.get("step") == "done") and (gv.get("tm_maximilian") or {}).get("due"):
                from . import maximilian as MX      # 20.7 step 2: the round waiting for this to end
                return MX.round_(port)
            return st
        if st.get("losses"):
            st = _ask_losses(port, gv, st)
            _set(port, st)
            continue
        step = st["step"]
        if step.startswith("x_"):
            from . import ocean_piracy as OP        # piracy on the Exploration Map (16.5)
            st = OP.advance(port, st)
            _set(port, st)
            continue
        if step.startswith("p_"):
            from . import piracy as PI              # piracy (16.4)
            st = PI.advance(port, st)
            _set(port, st)
            continue
        if step.startswith("n_"):
            from . import naval as N                # a naval move (16.1, 16.2)
            st = N.advance(port, st)
            _set(port, st)
            continue
        if step.startswith("a_"):
            from . import assault as A              # an assault (15.1)
            st = A.advance(port, st)
            _set(port, st)
            continue
        if step == "battle" or step.startswith("b_"):
            from . import battle as B             # the field battle takes it from here
            st = B.advance(port, st)
            _set(port, st)
            continue
        if step == "rains":
            st["step"] = "intercept"
            st["cands"] = intercept_candidates(gv, st["turn"], st["from"], st["to"], fighters(st), st["mover"])
            st["ci"] = 0
        elif step == "intercept":
            cands = st["cands"] or []
            while st["ci"] < len(cands) and st["iwin"] and (cands[st["ci"]]["player"] != st["iwin"]
                                                            or not _still_may(gv, st, cands[st["ci"]]["powers"])):
                st["ci"] += 1                         # once one power succeeds, no other may try
            if st["ci"] < len(cands):
                c = cands[st["ci"]]
                if st["iwin"]:
                    c = dict(c, powers=_still_may(gv, st, c["powers"]))
                avail = may_try(gv, st["turn"], c["space"], c["powers"]) + lent_leaders(gv, st["turn"], c["space"], cands[st["ci"]]["powers"])
                st["waiting"] = [c["player"]]
                st["pending"] = {"ask": "intercept", "space": c["space"], "powers": c["powers"], "avail": avail}
                rest = [x["space"] for x in _may_go_first(gv, st)]
                if rest:                              # his stacks in the order he wants (the owner, 26 Dec 2026)
                    st["pending"]["others"] = rest
                why = _one_formation(gv, *picked(gv, c["space"], avail))
                if why:                               # the page then asks for a part of the stack
                    st["pending"]["too_many"] = why
            else:
                st["step"] = "enter"
        elif step == "enter":
            _set(port, st)
            _enter(port, st)
            continue
        elif step == "avoid":
            av = st["avoiders"] or []
            if st["ai"] < len(av) and not any(f["units"] for q, f in land_at(gv, st["to"]).items() if q in av[st["ai"]]["powers"]):
                st["ai"] += 1                         # "A leader alone in a space may not avoid battle" (13.3)
            elif st["ai"] < len(av):
                a = av[st["ai"]]
                st["waiting"] = [a["player"]]
                may = {q: avoid_destinations(gv, st["turn"], st["to"], st["from"], q) for q in a["powers"]}
                with_units = [q for q in a["powers"] if (land_at(gv, st["to"]).get(q) or {}).get("units")]
                dests = sorted({s for q in with_units for s in may[q]})
                shut = {s: [q for q in with_units if s not in may[q]] for s in dests}      # where part of them may not go
                st["pending"] = {"ask": "avoid", "powers": a["powers"], "avail": picks_of(gv, st["to"], a["powers"]),
                                 "destinations": sorted(dests, key=lambda s: (len(shut[s]), s)),
                                 **({"shut": {s: x for s, x in shut.items() if x}} if any(shut.values()) else {})}
            else:
                st["step"] = "withdraw"
        elif step == "withdraw":
            _set(port, st)
            _withdraw_or_battle(port, st)
            continue
        elif step in WINDOWS:
            # a window everybody answered without a card
            st = _after_window(port, st, played=None)
        _set(port, st)
    raise RuntimeError("engagement: no progress")


def _close_unasked(port: Port, st: dict) -> dict:
    """A window nobody wants to be asked in closes at once, as if all had passed."""
    step = st["step"]
    st["waiting"] = []
    if step.startswith("x_"):
        from . import ocean_piracy as OP
        return OP.window_closed(port, st)
    if step.startswith("p_"):
        from . import piracy as PI
        return PI.window_closed(port, st)
    if step.startswith("n_"):
        from . import naval as N
        return N.window_closed(port, st)
    if step in ("rains", "ambush", "organized", "pursuit"):
        return _after_window(port, st, played=None)
    from . import battle as B
    if step in ("b_resp", "b_after", "b_pursuit", "b_cancel"):
        return B._window_closed(port, st)
    if step in ("a_rains", "a_resp", "a_cancel", "a_alhambra", "a_after", "a_sack"):
        from . import assault as A
        return A.window_closed(port, st)
    b = st["battle"]
    st["pending"] = None
    if step == "a_catt":
        st["step"] = "a_cdef"
        b["di"] = 0
        return st
    if step == "a_cdef":
        b["di"] += 1
        return st
    if step == "b_catt":
        st["step"] = "b_cdef"
        b["di"] = 0
    else:                                          # b_cdef: the next defending player
        b["di"] += 1
    return st


def _enter(port: Port, st: dict) -> None:
    to = st["to"]
    gv = note_wet(relocate(port.gv(), st["from"], to, st["picks"]), st["turn"], to, st["picks"], st["mover"])
    caught = []
    if not fortified(gv, to):
        defs = defenders_in(gv, to, fighters(st))
        if not any(f["units"] for f in defs.values()):
            for q, f in defs.items():
                for m in f["leaders"]:
                    caught.append(m.get("id"))
            gv = capture(gv, caught, captor_of(st["mover"], st["powers"]))
    gv, st = lend(gv, dict(st))
    port.log("tm_engage_enter", {"id": st["id"], "to": mv.place_name(to), "captured": [de._tm_board_def()["leaders"].get(i, {}).get("name", i) for i in caught],
                                 **({"to_track": True} if caught and captor_of(st["mover"], st["powers"]) is None else {})})
    if st["iwin"]:
        st["step"] = "battle"
    else:
        defs = defenders_in(gv, to, fighters(st))
        there = [q for q, f in defs.items() if (f["units"] or f["leaders"]) and not _besieged(gv, to, q)]
        st["avoiders"] = sorted(avoid_groups(gv, to, there),
                                key=lambda a: IMPULSE.index(a["player"]) if a["player"] in IMPULSE else 9)
        st["ai"] = 0
        st["step"] = "avoid"
    st["waiting"], st["pending"] = [], None
    port.save_gv(dict(gv, tm_engagement=st))


REMOVED_IF_CAPTURED = ("bencomo", "maximilian", "borgia")


def capture(gv: dict, leader_ids: list, captor: Optional[str]) -> dict:
    """Leaders to the captor's dungeon; 1 VP for a first capture (the Leader captured marker).
    With no player to take them (Independents, 14.1 step 9; an inactive minor, the owner's
    ruling of 4 Dec 2026) they go to the Turn Track and return next turn."""
    if not leader_ids:
        return gv
    gv = copy.deepcopy(gv)
    if captor in IMPULSE:
        # Bencomo, Maximilian and Borgia "if captured are simply removed from the board" (14 step 9)
        gv["tm_markers"] = [m for m in gv.get("tm_markers") or [] if not (
            isinstance(m, dict) and m.get("kind") == "leader" and m.get("id") in leader_ids and m.get("id") in REMOVED_IF_CAPTURED)]
    if captor not in IMPULSE:
        for m in gv.get("tm_markers") or []:
            if isinstance(m, dict) and m.get("kind") == "leader" and m.get("id") in leader_ids:
                m["space"] = "turn_track"
        return gv
    for m in gv.get("tm_markers") or []:
        if isinstance(m, dict) and m.get("kind") == "leader" and m.get("id") in leader_ids:
            m["space"] = f"dungeon.{captor}"
    vt = VP_CAPTIVE.get(captor)
    if vt:
        tv = gv.get("tm_vp") if isinstance(gv.get("tm_vp"), dict) else {"store": copy.deepcopy(mv_vp_start()), "corsairs": 0}
        tv = dict(tv)
        store = dict(tv.get("store") or {})
        mine = list(store.get(captor) or [])
        if not any(isinstance(x, dict) and x.get("type") == vt for x in mine):
            mine.append({"type": vt, "label": "First leader captured", "vp": 1})
            store[captor] = mine
            tv["store"] = store
            gv["tm_vp"] = tv
    return gv


def mv_vp_start():
    from .weddings import VP_START_STORE
    return VP_START_STORE


def _majors(gv, powers) -> List[str]:
    """The major powers these units count as: an allied minor's is its ally (21.3), the Moriscos' the Nasrids (20.1)."""
    return sorted({"nasrid" if q == "morisco" else major_of(gv, q) or q for q in powers})


def _still_may(gv, st: dict, powers) -> List[str]:
    """13.2: "Once one power succeeds, no other power may attempt an interception", another of the
    same player's neither. A state of before (no iwin_powers): any of that player's."""
    won = st.get("iwin_powers")
    return [q for q in powers if won is None or _majors(gv, [q])[0] in won]


def n_inside(defs: Dict[str, dict]) -> int:
    return sum(n_units(f["units"]) for f in defs.values())


def _garrison(gv, turn: int, to: str, defs: Dict[str, dict]) -> Tuple[Dict[str, dict], Optional[str], Optional[str]]:
    """Those of the defenders who are not already besieged inside; which of them holds the space (the
    controller's or its friend's, 13.4); the player who decides whether they withdraw (None: nobody plays them)."""
    outside = {q: f for q, f in defs.items() if not _besieged(gv, to, q)}
    ctrl = held_by(gv, turn, to)
    holder = next((q for q in outside if q == ctrl or friendly(gv, q, ctrl)), None)
    asks = next((p for p in (power_player(gv, ctrl), power_player(gv, holder)) if p in IMPULSE), None) if holder else None
    return outside, holder, asks


def always_inside(gv, turn: int, to: str, powers) -> int:
    """21.1: "If there are four or fewer land units in a space, they will always withdraw into the
    fortifications": how many, when nobody plays them (STAND_IN); 0 when they do not."""
    outside, holder, asks = _garrison(gv, turn, to, defenders_in(gv, to, powers))
    n = n_inside(outside)
    return n if fortified(gv, to) and holder and asks is None and 0 < n <= 4 else 0


def refuge(gv: dict, st: Optional[dict]) -> Optional[dict]:
    """While a player is asked about avoiding battle: whether those in the space may next withdraw inside
    (13.4), so that one panel can offer the three ways out. None: not a fortification of his side, or another
    decides. `units`: how many are there; `now`: four or fewer, and nobody else is still to be asked (13.3)."""
    if not isinstance(st, dict) or st.get("step") != "avoid" or not st.get("waiting") or not fortified(gv, st["to"]):
        return None
    outside, holder, asks = _garrison(gv, st["turn"], st["to"], defenders_in(gv, st["to"], fighters(st)))
    if not holder or asks != st["waiting"][0]:
        return None
    here = land_at(gv, st["to"])
    later = any((here.get(q) or {}).get("units") for a in (st.get("avoiders") or [])[st["ai"] + 1:] for q in a["powers"])
    units = n_inside(outside)
    return {"units": units, "now": 0 < units <= 4 and not later}


def _withdraw_or_battle(port: Port, st: dict) -> None:
    gv = port.gv()
    to = st["to"]
    defs = defenders_in(gv, to, fighters(st))
    outside, holder, asks = _garrison(gv, st["turn"], to, defs)
    units = n_inside(outside)
    st = dict(st)
    if not outside:
        st["step"], st["waiting"], st["pending"] = "done", [], None
        if guanches(st["powers"]):
            gv = guanche_clear(gv, to)                # 21.8
        from . import sieges as SG
        inside = SG.may_begin(gv, st["turn"], to, st["mover"], fighters(st))
        if inside is not None:
            # an empty fortified space of the enemy: under siege from now (15.1); one that an
            # ally besieges, by both if this formation too outnumbers those inside (15)
            gv = SG.record(gv, to, st["mover"], st["powers"], (sieges(gv).get(to) or {}).get("defender"), list(defs),
                           st["turn"], _impulses(port, st["mover"]), since=st["id"])
            port.log("tm_siege_start", {"place": mv.place_name(to), "besieger": st["mover"], "inside": inside})
        port.save_gv(dict(gv, tm_engagement=st))
        if st.get("met", True):        # met: somebody stood there when the move began (absent: a state of before)
            port.log("tm_engage_end", {"id": st["id"], "result": "no battle: the enemy left"})
        return
    if st["step"] == "withdraw" and fortified(gv, to) and holder and units <= 4:
        if units == 0:                                # leaders alone in a fortified space go inside (13.3)
            st = _withdrawn(port, gv, st, power_player(gv, holder))
            return
        st["step"] = "withdraw_ask"
        st["waiting"] = [asks]
        st["pending"] = {"ask": "withdraw", "units": units}
        port.save_gv(dict(gv, tm_engagement=st))
        return
    if units == 0:
        st["step"], st["waiting"], st["pending"] = "done", [], None
        caught = [m.get("id") for f in outside.values() for m in f["leaders"]]
        if caught and not fortified(gv, to):          # 13.3: "If the space is unfortified, he is captured"
            captor = captor_of(st["mover"], st["powers"])
            gv = capture(gv, caught, captor)
            port.log("tm_battle_capture", {"id": st["id"], "captor": captor, "leaders": [
                (de._tm_board_def()["leaders"].get(i) or {}).get("name", i) for i in caught]})
        port.save_gv(dict(gv, tm_engagement=st))
        port.log("tm_engage_end", {"id": st["id"], "result": "no battle"})
        return
    st["step"], st["waiting"], st["pending"] = "battle", [], None
    port.save_gv(dict(gv, tm_engagement=st))


def _withdrawn(port: Port, gv: dict, st: dict, defender: str) -> dict:
    to = st["to"]
    defs = defenders_in(gv, to, fighters(st))
    inside = n_inside(defs)
    mine = sum(n_units(f["units"]) for q, f in land_at(gv, to).items() if q in st["powers"])
    st = dict(st)
    if mine > inside:
        from . import sieges as SG
        gv = SG.record(gv, to, st["mover"], st["powers"], defender, list(defs), st["turn"], _impulses(port, st["mover"]), since=st["id"])
        st["step"], st["waiting"], st["pending"] = "done", [], None
        port.save_gv(dict(gv, tm_engagement=st))
        port.log("tm_engage_end", {"id": st["id"], "result": "siege", "inside": inside, "outside": mine,
                                   "place": mv.place_name(to)})
        return st
    st["step"] = "after_withdraw"
    st["waiting"] = [st["mover"]]
    from .movecheck import targets
    st["pending"] = {"ask": "after_withdraw", "inside": inside, "outside": mine, "defender": defender,
                     "back": _way_back(gv, st),       # False: going back would lose the formation (14.1)
                     "onward": [{"to": t["to"], "cost": _onward_cost(gv, st, t["cost"])} for t in
                                targets(gv, st["turn"], to, st["picks"], impulse=_impulses(port, st["mover"]))
                                if not t["why"] and not t["transport"]]}
    port.save_gv(dict(gv, tm_engagement=st))
    port.log("tm_engage_withdrawn", {"id": st["id"], "inside": inside, "outside": mine, "place": mv.place_name(to)})
    return st


def _onward_cost(gv, st: dict, cost: Optional[int]) -> Optional[int]:
    """What going on costs in the impulse under way (1 more when a resource pays for it again, 11.0)."""
    from . import impulses as IMP
    return IMP.cost_now(gv.get("tm_impulse"), st["turn"], st["mover"], "move_pass" if cost == 2 else "move_clear", base=cost)


def _way_back(gv, st: dict) -> bool:
    """13.4, 14.1: whether the formation may retreat to where it came from (a naval
    transport may not: it came from the sea, 16.3)."""
    from .battle import retreat_spaces
    return not st.get("transport") and bool(retreat_spaces(gv, st["turn"], st["to"], st["powers"], True, st["from"]))
def rained(port: Port, st: dict) -> None:
    """Torrential Rains against the player whose action this is: the CP lost and what it bars (TM-059)."""
    from . import impulses as IMP
    gv = port.gv()
    if gv.get("tm_impulse"):
        port.save_gv(dict(gv, tm_impulse=IMP.rained(gv["tm_impulse"], st["turn"], st["mover"])))


def _after_window(port: Port, st: dict, played: Optional[str]) -> dict:
    """A card window closes: with the card (played = who) or without."""
    kind, ctx = st["step"], st.get("pending") or {}
    gv = port.gv()
    st = dict(st)
    st["waiting"], st["pending"] = [], None
    if kind == "rains":
        st["rains"] = played
        if played:
            rained(port, st)
            if st.get("transport"):                   # 16.3, TM-059: "naval transport [is] prohibited", this one too
                st["step"] = "done"
                port.log("tm_engage_end", {"id": st["id"], "result": "Torrential Rains: the naval transport is prohibited (the units stay)"})
                return st
        st["step"] = "intercept"
        st["cands"] = intercept_candidates(gv, st["turn"], st["from"], st["to"], fighters(st), st["mover"])
        st["ci"] = 0
        return st
    if kind == "ambush":
        if played:
            st = _intercepted(port, st, ctx)
        st["ci"] += 1
        st["step"] = "intercept"
        return st
    if kind == "organized":
        if played:
            st = _avoided(port, st, ctx)
            return st
        st["ai"] += 1
        st["step"] = "avoid"
        return st
    if kind == "pursuit":
        st["ai"] += 1
        st["step"] = "avoid"
        return st
    return st


def _one_formation(gv, units: list, leaders: list) -> Optional[str]:
    """Why these are not one formation (5.1), or None; the same count as a move's."""
    from .movecheck import formation_problem
    return formation_problem(units, leaders, gv) if units else None


def _intercepted(port: Port, st: dict, ctx: dict) -> dict:
    return _leave_plague(port, dict(st), ctx, "intercept")


def _leave_plague(port: Port, st: dict, ctx: dict, then: str) -> dict:
    """The interceptors go to the space. 13.1: those that leave a Plague space roll first (the owner's
    ruling of 25 Dec 2026, MOVE-25: once the interception succeeds); with a choice of losses their
    player makes it (step "losses"), and the sequence goes on at the step named."""
    from . import plague as PL
    if not PL.here(port.gv(), ctx["space"]):
        return _arrive(port, st, ctx, ctx["picks"])
    r = PL.roll(ctx["picks"], lambda why: port.roll(1, why)[0])
    port.log("tm_plague_leave", dict(r, place=mv.place_name(ctx["space"]), player=ctx["player"]))
    losses = PL.auto_losses(ctx["picks"], r["hits"])
    pl = dict(ctx, leaders_out=r["leaders_out"])
    if losses is None:
        if ctx["player"] in port.players():
            st["losses"] = {"player": ctx["player"], "space": ctx["space"], "powers": ctx["powers"], "n": r["hits"],
                            "then": then, "plague": pl}
            return st
        losses, left = [], r["hits"]                  # nobody to choose: the first ones
        for p in [p for p in ctx["picks"] if p.get("cls")]:
            k = min(left, p["n"])
            if k:
                losses.append({"cls": p["cls"], "n": k})
                left -= k
    return _plague_lost(port, st, pl, losses, True)


def _plague_lost(port: Port, st: dict, pl: dict, losses: list, auto: bool) -> dict:
    """The interceptors lost to the Plague, and the others into the space; with no unit left, nobody goes."""
    from . import plague as PL
    gv, left, short = PL.apply(port.gv(), pl["space"], pl["picks"], losses, pl["leaders_out"])
    left = movable(gv, pl["space"], st["to"], left)
    if losses or pl["leaders_out"]:
        port.log("tm_plague_losses", {"place": mv.place_name(pl["space"]), "player": pl["player"], "auto": auto,
                                      "leaders": pl["leaders_out"],
                                      "lost": describe(port.gv(), pl["space"], losses) if losses else None, "extra": short_note(short)})
    port.save_gv(gv)
    if not left or (PL.units_of(pl["picks"]) and not PL.units_of(left)):
        return st
    return _arrive(port, st, pl, left)


def _arrive(port: Port, st: dict, ctx: dict, picks: list) -> dict:
    gv, picks = relocate(port.gv(), ctx["space"], st["to"], picks), [dict(p) for p in picks]
    st["iwin"] = ctx["player"]
    if st.get("kind") != "naval":
        st["iwin_powers"] = sorted(set(st.get("iwin_powers") or []) | set(_majors(gv, land_unit_powers(picks) or mover_powers(picks))))
        # 13.1: leaders alone in an unfortified space "when enemy land units enter due to ... interception"; 13.2 step 3:
        # the interceptors are there "before the moving formation arrived", so its side's leaders are alone
        foes = {} if fortified(gv, st["to"]) or not land_unit_powers(picks) else defenders_in(gv, st["to"], land_unit_powers(picks))
        caught = [m.get("id") for f in foes.values() for m in f["leaders"]]
        if caught and not any(f["units"] for f in foes.values()):
            gv = capture(gv, caught, ctx["player"])
            port.log("tm_battle_capture", {"id": st["id"], "captor": ctx["player"], "leaders": [
                (de._tm_board_def()["leaders"].get(i) or {}).get("name", i) for i in caught]})
    if "fleet" in ctx:
        st["ifleet"] = ctx["fleet"]
    port.save_gv(dict(gv, tm_engagement=st))
    return st


def _avoided(port: Port, st: dict, ctx: dict) -> dict:
    from .impulses import move_lost
    gv = relocate(port.gv(), st["to"], ctx["dest"], ctx["picks"])
    if gv.get("tm_impulse"):
        gv["tm_impulse"] = move_lost(gv["tm_impulse"], st["turn"], st["to"], ctx["dest"], ctx["powers"],
                                     sum(int(p.get("n") or 0) for p in ctx["picks"] if p.get("cls")))
    gv, taken = take_alone(gv, ctx["dest"], mover_powers(ctx["picks"]), ctx["player"])
    port.save_gv(dict(gv, tm_engagement=st))
    if taken:
        port.log("tm_battle_capture", {"id": st["id"], "captor": ctx["player"], "leaders": taken})
    st = dict(st)
    units, _l = picked(gv, ctx["dest"], [p for p in ctx["picks"] if p.get("cls")])
    mover_units, _ml = picked(gv, st["to"], st["picks"])
    if n_cav(mover_units) > 0 and units:
        st["step"] = "pursuit"
        st["waiting"] = [st["mover"]]
        st["pending"] = {"card": "pursuit", "space": ctx["dest"], "player": ctx["player"], "powers": ctx["powers"],
                         "picks": [dict(p) for p in ctx["picks"] if p.get("cls")]}
    else:
        st["ai"] += 1
        st["step"] = "avoid"
    return st


# ── answers ──────────────────────────────────────────────────────────────────

def answer(port: Port, player: str, action: str, data: dict, by_moderator: bool = False) -> dict:
    gv = port.gv()
    st = state(gv)
    if not st:
        raise Refused("No move into the enemy is being resolved")
    st = copy.deepcopy(st)
    if action == "close":
        if not by_moderator:
            raise Refused("Only the moderator closes the sequence")
        from .naval import outbreak_closed
        st["step"], st["waiting"], st["pending"] = "done", [], None
        if (st.get("battle") or {}).get("relief"):
            from .battle import _relief_back
            gv = _relief_back(gv, st)                 # 15.2: the units held back stay inside, on the map
        port.save_gv(give_back(dict(outbreak_closed(gv, st), tm_engagement=st)))
        port.log("tm_engage_end", {"id": st["id"], "result": "closed by the moderator"})
        return st
    if action == "resume":
        # a question put to a garrison nobody plays, left unanswered in a state of before
        if any(p in port.players() for p in st.get("waiting") or []):
            raise Refused("A player has to answer now")
        return _advance(port)
    if player not in (st.get("waiting") or []):
        # not asked (set to never, or holding nothing that fits), but the rule lets him answer
        # and he is watching: he may still play his card while the window is open
        if W.is_window(st) and action != "pass" and player in ((st.get("pending") or {}).get("eligible") or []):
            st["waiting"] = list(st.get("waiting") or []) + [player]
        else:
            raise Refused("Nothing for you to answer now")
    step, ctx = st["step"], st.get("pending") or {}
    if step.startswith("m_"):
        from . import maximilian as MX              # 20.7 step 2: France's refuge or field
        return MX.answer(port, st, player, action, data)
    if step.startswith("x_"):
        from . import ocean_piracy as OP
        st = OP.answer(port, st, player, action, data)
        _set(port, st)
        return _advance(port)
    if step.startswith("p_"):
        from . import piracy as PI
        st = PI.answer(port, st, player, action, data)
        _set(port, st)
        return _advance(port)
    if step.startswith("n_"):
        from . import naval as N
        st = N.answer(port, st, player, action, data)
        _set(port, st)
        return _advance(port)
    if step.startswith("a_"):
        from . import assault as A
        st = A.answer(port, st, player, action, data)
        _set(port, st)
        return _advance(port)
    if step.startswith("b_"):
        from . import battle as B
        st = B.answer(port, st, player, action, data)
        _set(port, st)
        return _advance(port)
    if step in WINDOWS:
        if action == "pass":
            st["waiting"] = [p for p in st["waiting"] if p != player]
            port.save_gv(dict(gv, tm_engagement=st))
            if not st["waiting"]:
                st = _after_window(port, st, played=None)
                port.save_gv(dict(port.gv(), tm_engagement=st))
            return _advance(port)
        if action == "card":
            key = st["step"]
            nid = CARD[key]
            if data.get("nid") and data["nid"] != nid:      # another card named: refused, not swapped for this one
                raise Refused(f"Only {CARD_NAME[key]} answers this window")
            if not port.holds(player, nid):
                raise Refused(f"{CARD_NAME[key]} is not in your hand")
            name = port.play_out(player, nid)
            port.log("tm_engage_card", {"id": st["id"], "player": player, "card": name, "window": key,
                                        "effect": _card_effect(key)})
            if key == "pursuit":
                st = _pursuit(port, st, ctx)
                port.save_gv(dict(port.gv(), tm_engagement=st))
                return _advance(port)
            st = _after_window(port, st, played=player)
            port.save_gv(dict(port.gv(), tm_engagement=st))
            return _advance(port)
        raise Refused("Answer pass, or play the card")
    if step == "intercept":
        if action == "first":
            c = next((c for c in _may_go_first(gv, st) if c["space"] == data.get("space")), None)
            if c is None:
                raise Refused("Not a stack of yours still to try (13.2)")
            i = st["ci"]
            st["cands"] = st["cands"][:i] + [c] + [x for x in st["cands"][i:] if x is not c]
            st["waiting"], st["pending"] = [], None
            port.save_gv(dict(gv, tm_engagement=st))
            return _advance(port)
        if action == "decline":
            port.log("tm_engage_intercept", {"id": st["id"], "player": player, "space": mv.place_name(ctx["space"]), "tried": False})
            st["ci"] += 1
            st["waiting"], st["pending"] = [], None
            port.save_gv(dict(gv, tm_engagement=st))
            return _advance(port)
        if action != "intercept":
            raise Refused("Intercept or decline")
        picks = data.get("picks") or ctx["avail"]
        if not _within(ctx["avail"], picks):
            raise Refused("Those units are not there")
        units, leaders = picked(gv, ctx["space"], picks)
        mover_units, _ml = picked(gv, st["from"], st["picks"])
        if not units and not leaders:
            raise Refused("Nothing to intercept with")
        lent = {p["item"]["id"] for p in ctx["avail"] if p.get("lent")} & {m.get("id") for m in leaders}
        led = set(land_unit_powers(picks))
        for i in sorted(lent):
            if not led & sp.MULTI.get(i, set()):
                raise Refused(f"{mv.item_name({'kind': 'leader', 'id': i})} is at peace: he only leads units of a power at war that he commands (13.2, 5.1)")
        _no_excess_artillery(picks)
        why = sp.entry_problem(gv, ctx["space"], st["to"], {_power(m) for m in units}, [m.get("id") for m in leaders])
        if why:
            raise Refused(f"{mv.place_name(st['to'])}: {why}")
        why = _one_formation(gv, units, leaders)
        if why:
            raise Refused(f"Those that intercept go as one formation (13.2): {why}")
        if not units:
            there = [q for q, f in land_at(gv, st["to"]).items() if f["units"]]
            alone = next((l for l in leaders if not any(friendly(gv, _power(l), q) for q in there)), None)
            if alone:
                raise Refused(f"{mv.item_name({'kind': 'leader', 'id': alone.get('id')})} may not intercept alone into a "
                              f"space without units friendly to that leader (13.2)")
        from . import plague as PL
        if not PL.here(gv, ctx["space"]):
            relocate(gv, ctx["space"], st["to"], picks)      # the counters must allow it before the dice (5.3), not after
        cav = 1 if n_cav(units) > n_cav(mover_units) else -1 if n_cav(units) < n_cav(mover_units) else 0
        dice = port.roll(2, f"TM 13.2 interception into {mv.place_name(st['to'])}")
        total = sum(dice) + best_br(leaders) + cav
        ok = total >= 9
        port.log("tm_engage_intercept", {"id": st["id"], "player": player, "space": mv.place_name(ctx["space"]),
                                         "to": mv.place_name(st["to"]), "what": describe(gv, ctx["space"], picks), "tried": True,
                                         "dice": dice, "br": best_br(leaders), "cav": cav, "total": total, "success": ok})
        gv = note_tried(gv, st["turn"], ctx["space"], picks)
        port.save_gv(gv)
        pend = {"space": ctx["space"], "picks": picks, "player": player, "powers": ctx["powers"]}
        st["waiting"], st["pending"] = [], None
        if ok:
            st = _intercepted(port, st, pend)
            st["ci"] += 1
            port.save_gv(dict(port.gv(), tm_engagement=st))
            return _advance(port)
        st = _window(st, "ambush", list(port.players()), card="ambush", **pend)
        port.save_gv(dict(gv, tm_engagement=st))
        return _advance(port)
    if step == "avoid":
        if action == "decline":
            port.log("tm_engage_avoid", {"id": st["id"], "player": player, "tried": False})
            st["ai"] += 1
            st["waiting"], st["pending"] = [], None
            port.save_gv(dict(gv, tm_engagement=st))
            return _advance(port)
        if action in ("withdraw", "stay"):
            # the next question (13.4) answered in the same click: he does not avoid battle, and withdraws or fights
            if not (refuge(gv, st) or {}).get("now"):
                raise Refused("Withdrawing into the fortification is not possible now (13.4)")
            port.log("tm_engage_avoid", {"id": st["id"], "player": player, "tried": False})
            st["ai"], st["step"], st["waiting"], st["pending"] = len(st["avoiders"]), "withdraw", [], None
            port.save_gv(dict(gv, tm_engagement=st))
            _withdraw_or_battle(port, st)
            return answer(port, player, action, {}, by_moderator)
        if action != "avoid":
            raise Refused("Avoid battle or decline")
        dest = data.get("to")
        if dest not in (ctx.get("destinations") or []):
            raise Refused("Not a space those units may avoid battle into (13.3)")
        picks = data.get("picks") or ctx["avail"]
        if not _within(ctx["avail"], picks):
            raise Refused("Those units are not there")
        from .battle import _papal_stay_home
        if _papal_stay_home(gv, dest, picks):
            raise Refused("Papal land units may not leave the Papal home spaces (21.7): choose the units that go without them")
        units, leaders = picked(gv, st["to"], picks)
        if not units and not any(n_units(f["units"]) for q, f in land_at(gv, st["to"]).items() if q in ctx["powers"]):
            raise Refused("A leader alone in a space may not avoid battle (13.3)")
        # every power that goes must be able to enter there (13.3, 20.1), as in an interception
        stay = [q for q in sorted({_power(m) for m in units or leaders})
                if dest not in avoid_destinations(gv, st["turn"], st["to"], st["from"], q)]
        if stay:
            raise Refused(f"{mv.place_name(dest)} is closed to the units of {', '.join(mv.power_name(q) for q in stay)} (13.3): "
                          f"choose another space, or those who go without them")
        why = sp.entry_problem(gv, st["to"], dest, {_power(m) for m in units}, [m.get("id") for m in leaders])
        if why:
            raise Refused(f"{mv.place_name(dest)}: {why}")
        _no_excess_artillery(picks)
        relocate(gv, st["to"], dest, picks)          # the counters must allow it before the dice (5.3), not after
        mover_units, _ml = picked(gv, st["to"], st["picks"])
        cav = 1 if n_cav(units) > n_cav(mover_units) else -1 if n_cav(units) < n_cav(mover_units) else 0
        from .impulses import lost_here
        if units and n_units(units) <= lost_here(gv.get("tm_impulse"), st["turn"], st["to"], ctx["powers"]):
            # 13.3: every unit lost a field battle earlier in this impulse: it avoids battle without a roll
            ok = True
            port.log("tm_engage_avoid", {"id": st["id"], "player": player, "tried": True, "to": mv.place_name(dest),
                                         "what": describe(gv, st["to"], picks), "automatic": True, "success": True})
        else:
            dice = port.roll(2, f"TM 13.3 avoid battle in {mv.place_name(st['to'])}")
            total = sum(dice) + best_br(leaders) + cav
            ok = total >= 9
            port.log("tm_engage_avoid", {"id": st["id"], "player": player, "tried": True, "to": mv.place_name(dest),
                                         "what": describe(gv, st["to"], picks), "dice": dice, "br": best_br(leaders), "cav": cav,
                                         "total": total, "success": ok})
        pend = {"dest": dest, "picks": picks, "player": player, "powers": ctx["powers"]}
        st["waiting"], st["pending"] = [], None
        if ok:
            st = _avoided(port, st, pend)
            port.save_gv(dict(port.gv(), tm_engagement=st))
            return _advance(port)
        st = _window(st, "organized", list(port.players()), card="organized", **pend)
        port.save_gv(dict(gv, tm_engagement=st))
        return _advance(port)
    if step == "losses":
        if action != "losses":
            raise Refused("Choose the units lost")
        lo = st["losses"]
        picks = data.get("picks") or []
        if lo.get("plague"):                          # 13.1: which of the interceptors leaving it die
            from . import plague as PL
            PL.check_losses(lo["plague"]["picks"], picks, lo["n"])
            st["losses"] = None
            st["step"], st["waiting"], st["pending"] = lo["then"], [], None
            st = _plague_lost(port, st, lo["plague"], picks, False)
            port.save_gv(dict(port.gv(), tm_engagement=st))
            return _advance(port)
        avail = lo.get("avail") or picks_of(gv, lo["space"], lo["powers"])
        if not _within([p for p in avail if p.get("cls")], picks) or sum(p["n"] for p in picks) != lo["n"]:
            raise Refused(f"Choose exactly {lo['n']} unit(s) there")
        gv, short = remove_units(gv, lo["space"], picks)
        port.log("tm_engage_losses", {"id": st["id"], "player": player, "place": mv.place_name(lo["space"]),
                                      "lost": describe(gv, lo["space"], picks), "auto": False, "extra": short_note(short)})
        st["losses"] = None
        st["step"], st["waiting"], st["pending"] = lo["then"], [], None
        port.save_gv(dict(gv, tm_engagement=st))
        return _advance(port)
    if step == "withdraw_ask":
        if action == "withdraw":
            port.log("tm_engage_withdraw", {"id": st["id"], "player": player, "withdraw": True})
            st["waiting"], st["pending"] = [], None
            port.save_gv(dict(gv, tm_engagement=st))
            _withdrawn(port, port.gv(), st, player)
            return _advance(port)
        if action == "stay":
            port.log("tm_engage_withdraw", {"id": st["id"], "player": player, "withdraw": False})
            st["step"], st["waiting"], st["pending"] = "battle", [], None
            port.save_gv(dict(gv, tm_engagement=st))
            return _advance(port)                 # the battle opens now (it used to wait for nothing)
        raise Refused("Withdraw or stay")
    if step == "after_withdraw":
        if action == "back":
            all_ = picks_of(gv, st["to"], st["powers"])
            lost, caught = not _way_back(gv, st), []
            note = {}
            if not lost:
                from .battle import retreat_closed
                gv2, go, note = shut_out(gv, st["to"], all_, retreat_closed(gv, st["turn"], st["to"], st["powers"], True, st["from"], st["from"]),
                                         ctx.get("defender"))
                gv2, taken = take_alone(relocate(gv2, st["to"], st["from"], go), st["from"], mover_powers(go), st["mover"])      # 13.1
            else:                                 # 14.1: no legal retreat: eliminated, the leaders captured
                gv2, _extra = remove_units(gv, st["to"], [p for p in all_ if p.get("cls")])      # all of them
                caught = [p["item"]["id"] for p in all_ if p.get("item")]
                captor = ctx.get("defender") or next((minor_player(gv, [q]) or player_of(q)
                                                      for q in defenders_in(gv, st["to"], fighters(st))), None)
                gv2 = capture(gv2, caught, captor)
            st["step"], st["waiting"], st["pending"] = "done", [], None
            gv2 = give_back(gv2)
            if lost:
                port.save_gv(dict(gv2, tm_engagement=st))
                port.log("tm_engage_end", {"id": st["id"], "result": "no legal way back (14.1): the formation is eliminated",
                                           "place": mv.place_name(st["to"]), "lost": describe(gv, st["to"], all_)})
                if caught and captor:
                    port.log("tm_battle_capture", {"id": st["id"], "captor": captor, "leaders": [
                        (de._tm_board_def()["leaders"].get(i) or {}).get("name", i) for i in caught]})
                return st
            port.save_gv(dict(gv2, tm_engagement=st))
            port.log("tm_engage_end", dict({"id": st["id"], "result": "back", "place": mv.place_name(st["from"])}, **note))
            if taken:
                port.log("tm_battle_capture", {"id": st["id"], "captor": st["mover"], "leaders": taken})
            return st
        if action == "on":
            # 13.4: "may spend 1 CP (or 2 CP if the move is over a pass) to continue movement into an
            # adjacent space": the move itself is made, paid and checked by the route, at once
            dest = data.get("to")
            if not dest or not edge(st["to"], dest):
                raise Refused("Choose the adjacent space the formation goes on to (13.4)")
            st["step"], st["waiting"], st["pending"] = "done", [], None
            port.save_gv(give_back(dict(gv, tm_engagement=st)))
            port.log("tm_engage_end", {"id": st["id"], "result": "moves on", "to": mv.place_name(dest)})
            return st
        raise Refused("Go back, or move on (with CP left this impulse)")
    raise Refused("Nothing to answer at this step")


def _card_effect(key: str) -> str:
    return {"rains": "2 CP lost; for the rest of this impulse no land unit of that power moves more than 1 space, and no "
                     "assault, piracy, naval move or naval transport",
            "ambush": "the interception succeeds",
            "organized": "the avoid battle succeeds",
            "pursuit": "3 dice, hitting on 4-6, against the stack that avoided battle"}[key]


def _pursuit(port: Port, st: dict, ctx: dict) -> dict:
    """Cavalry Pursuit, second option: 3 dice hitting on 4-6; the hits are
    losses for the stack that avoided battle (its owner chooses them)."""
    dice = port.roll(3, "TM Cavalry Pursuit")
    hits = sum(1 for x in dice if x >= 4)
    port.log("tm_engage_pursuit", {"id": st["id"], "dice": dice, "hits": hits, "place": mv.place_name(ctx["space"])})
    st = dict(st)
    st["waiting"], st["pending"] = [], None
    if hits:
        gv = port.gv()
        units = [m for q, f in land_at(gv, ctx["space"]).items() if q in ctx["powers"] for m in f["units"]]
        fled = ctx.get("picks")                       # "the opposing player's stack of units that just avoided battle"
        hits = min(hits, sum(p["n"] for p in fled) if fled else n_units(units))
        st["losses"] = {"player": ctx["player"], "space": ctx["space"], "powers": ctx["powers"], "n": hits, "then": "avoid",
                        **({"avail": fled} if fled else {})}
    st["ai"] += 1
    st["step"] = "avoid"
    return st


# ── losses ───────────────────────────────────────────────────────────────────

def loss_choices(gv, sid: str, powers, n: int, avail: Optional[list] = None) -> List[list]:
    """Every distinct way to lose n units from these powers' stacks in a space (or from avail, a part
    of them), as picks (by class). Used to apply them at once when there is only one."""
    classes = [(p["cls"], p["n"]) for p in avail or picks_of(gv, sid, powers) if p.get("cls")]
    out: List[list] = []

    def rec(i, left, cur):
        if left == 0:
            out.append([dict(c) for c in cur])
            return
        if i == len(classes) or len(out) > 1:
            return
        cls, have = classes[i]
        for k in range(min(have, left), -1, -1):
            rec(i + 1, left - k, cur + ([{"cls": cls, "n": k}] if k else []))
    rec(0, n, [])
    return out


def remove_units(gv: dict, sid: str, picks: list) -> Tuple[dict, list]:
    """Units eliminated: the class stacks re-made with fewer (the counters go back to the pool).
    (new gv, the units lost beyond these [{cls, n}]): whoever calls it says so (short_note, extra_lines).
    5.3: if even making change across the board the counters cannot show what is
    left, "that power loses additional units from the space ... until a number is
    reached that can be represented with the available counters", the fewest that
    will do, all the classes at once. A board
    already beyond the pool keeps the old way: the loss made, the counters
    overdrawn, to tidy by hand."""
    gv, short = _tried_follow(copy.deepcopy(gv), sid, None, picks), []
    ms = _ms(gv)
    done = _remove_together(ms, sid, picks, short)
    if done is not None:
        gv["tm_markers"] = done
        return gv, short
    for p in picks:
        if not p.get("cls") or not p.get("n"):
            continue
        t = sum(int(m.get("v") or 0) for m in ms if m.get("kind") == "unit" and m.get("space") == sid and sp._cls(m) == p["cls"])
        left = max(0, t - p["n"])
        nxt = sp.remake_in_pool(ms, p["cls"], sid, left)      # change made elsewhere if need be (5.3)
        if nxt is None and sp.fits_pool(ms, p["cls"]):
            for k in range(left - 1, -1, -1):
                nxt = sp.remake_in_pool(ms, p["cls"], sid, k)
                if nxt is not None:
                    short.append({"cls": p["cls"], "n": left - k})
                    break
        if nxt is None:                 # a loss is always made; the Force pool view shows the counters
            nxt = sp._remake_anywhere(ms, p["cls"], sid, left, beyond_pool=True)    # overdrawn, to tidy by hand
        if nxt is None:
            raise Refused(f"{mv.cls_label(p['cls'])}: the pool cannot re-make that stack")
        ms = nxt
    gv["tm_markers"] = ms
    return gv, short


def _remove_together(ms: list, sid: str, picks: list, short: list) -> Optional[list]:
    """The markers without these units, all their classes re-made in one step with the fewest
    units more that the counters force (5.3), or None (a board beyond the pool)."""
    out: Dict[str, int] = {}
    for p in picks:
        if p.get("cls") and p.get("n"):
            out[p["cls"]] = out.get(p["cls"], 0) + p["n"]
    have = {c: sum(int(m.get("v") or 0) for m in ms if m.get("kind") == "unit" and m.get("space") == sid and sp._cls(m) == c)
            for c in out}
    left = {c: max(0, have[c] - n) for c, n in out.items()}
    classes = list(left)

    def spread(n, i=0):
        """Every way to take n more units off these classes, the first class first."""
        if i == len(classes):
            if n == 0:
                yield {}
            return
        for k in range(min(n, left[classes[i]]), -1, -1):
            for rest in spread(n - k, i + 1):
                yield {classes[i]: k, **rest}
    for extra in range(sum(left.values()) + 1):
        if extra and not all(sp.fits_pool(ms, c) for c in classes):
            return None
        for more in spread(extra):
            nxt = sp.remake_classes(ms, {(sid, c): left[c] - more[c] for c in classes})
            if nxt is not None:
                short += [{"cls": c, "n": k} for c, k in more.items() if k]
                return nxt
    return None


def loss_ways(have: List[Tuple[str, int]], n: int) -> Iterator[Dict[str, int]]:
    """Every way of losing n units of these, {key: how many}."""
    if not have:
        if not n:
            yield {}
        return
    (k, h), rest = have[0], have[1:]
    for i in range(min(h, n) + 1):
        for more in loss_ways(rest, n - i):
            yield {k: i, **more}


def extra_losses(gv: dict, sid: str, picks: list) -> list:
    """The units more, [{cls, n}], that losing these costs because the counters cannot show what is left (5.3)."""
    try:
        return remove_units({"tm_markers": _ms(gv)}, sid, picks)[1]
    except Refused:
        return []


def dear_losses(gv: dict, sid: str, avail: list, n: int) -> dict:
    """For the player who chooses n losses among avail: the choices that cost more units than the hits (5.3)."""
    have = sorted(by_class(avail).items())
    dear = []
    for lost in loss_ways(have, min(n, sum(k for _c, k in have))):
        lost = {c: k for c, k in lost.items() if k}
        extra = extra_losses(gv, sid, [{"cls": c, "n": k} for c, k in lost.items()])
        if extra:
            dear.append({"lost": lost, "extra": extra})
    return {"dear": dear} if dear else {}


def short_note(short: list) -> Optional[str]:
    """The journal's words for the units lost beyond the hits (5.3), or None."""
    if not short:
        return None
    return ("and " + ", ".join(f"{x['n']} more {mv.cls_label(x['cls'])}" for x in short)
            + ": the counters left could not show the rest (5.3)")


def extra_lines(sid: str, short: list) -> List[str]:
    """The same in lines of their own, for the entries that tell of several places."""
    return [f"{x['n']} more {mv.cls_label(x['cls'])} lost in {mv.place_name(sid)}: the counters left could not show the rest (5.3)"
            for x in short]


def _ask_losses(port: Port, gv: dict, st: dict) -> dict:
    lo = st["losses"]
    st = dict(st)
    if lo.get("plague"):
        st["step"], st["waiting"] = "losses", [lo["player"]]
        st["pending"] = {"ask": "losses", "n": lo["n"], "space": lo["space"], "avail": [p for p in lo["plague"]["picks"] if p.get("cls")],
                         **dear_losses(gv, lo["space"], lo["plague"]["picks"], lo["n"]),
                         "rules": ["Units that leave a space with the Plague (13.1): these are lost, the others intercept."]}
        return st
    choices = loss_choices(gv, lo["space"], lo["powers"], lo["n"], lo.get("avail"))
    ally = None if lo["player"] in port.players() else minor_player(gv, lo["powers"])
    if ally:
        lo = st["losses"] = dict(lo, player=ally)
    if len(choices) == 1 or (choices and lo["player"] not in port.players()):
        gv2, short = remove_units(gv, lo["space"], choices[0])
        port.save_gv(dict(gv2, tm_engagement=st))
        port.log("tm_engage_losses", {"id": st["id"], "player": lo["player"], "place": mv.place_name(lo["space"]),
                                      "lost": describe(gv, lo["space"], choices[0]), "auto": True, "extra": short_note(short)})
        st["losses"] = None
        st["step"], st["waiting"], st["pending"] = lo["then"], [], None
        return st
    st["step"] = "losses"
    st["waiting"] = [lo["player"]]
    avail = lo.get("avail") or picks_of(gv, lo["space"], lo["powers"])
    st["pending"] = {"ask": "losses", "n": lo["n"], "space": lo["space"], "avail": avail, **dear_losses(gv, lo["space"], avail, lo["n"])}
    return st


def _impulses(port, player: str) -> int:
    f = getattr(port, "impulses", None)
    return f(player) if f else 0

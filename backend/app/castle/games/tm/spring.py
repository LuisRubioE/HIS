"""TM Spring Phase, after the Headline Event Segment (10).

Naval Escort Segment: each power with an explored Ocean Zone may move one
naval squadron from a home port on the Main Map to an Ocean Zone it has
explored, or bring one back from an Ocean Zone to a home port.

Troop Deployment Segment: each major power with a home key under its control
may move one formation from one of its home keys to a friendly-controlled
space, free of CP, along a path of friendly spaces with no unrest, plague,
pass or units of a non-friendly power, crossing at most one Sea Zone (port to
port, five units at most, siege artillery too, not blocked by squadrons of another power), the
formation no bigger than its leaders allow.

Whoever leaves a space with a Plague marker rolls for it (13.1; plague.py): if there
is a choice of losses the deployments wait for it (tm_spring.plague).

Both segments go one player after another in impulse order; the Action Phase
waits for them. A player may move by hand instead ("a card allows it": War
Preparations, The Rise of France, Crown of Aragon) or skip.
State: game_variables.tm_spring, created when the Headlines end.

These are the rules alone (docs/CASTLE_FASE1_DISENO.md, 7.3): they never touch
the database. The map is read from anything with ``game_variables`` and
``current_turn`` (the port has both); what else they need, and every effect,
goes through the port (Port below; the database's is spring_db.DbPort), in the
order the effects always happened, so the journal stays line by line the same.
A refused action raises ValueError, with the message players have always seen.
"""
from collections import deque
from functools import lru_cache
from typing import Dict, Optional, Protocol

from ... import deck_engine as de
from . import diplomacy as dip

ORDER = ("muslim", "portugal", "spain", "france")
EXPLORER = {"muslim": "north_africa", "portugal": "portugal", "spain": "spain", "france": "france"}
NAV_POWERS = {"muslim": ("north_africa", "nasrid", "ottoman"), "portugal": ("portugal",), "spain": ("spain",), "france": ("france",)}
NAMES = {"castile": "Castile", "aragon": "Aragon", "portugal": "Portugal", "france": "France",
         "catalonia": "Catalonia", "beltranejos": "Beltranejos",
         "north_africa": "North Africa", "nasrid": "Nasrids"}
_DIP = {"castile": "spain", "aragon": "spain"}       # the Diplomacy Chart has one Spain


class Port(Protocol):
    """What the Spring rules ask of the game."""
    game_type: str

    @property
    def game_variables(self) -> dict: ...
    @property
    def current_turn(self) -> Optional[int]: ...
    def save_gv(self, gv: dict) -> None: ...
    def log(self, uid, uname: str, action_type: str, data: dict, card_instance_id: Optional[int] = None) -> None: ...
    def has_player(self, faction: str) -> bool: ...
    def war_prep_card(self, faction: str) -> Optional[int]: ...
    def play_out(self, card_id: int) -> None: ...
    def draw_main(self, faction: str, uid, uname: str) -> bool: ...
    def die(self, why: str) -> int: ...


def deploy_powers(game, player: str) -> list:
    gv = game.game_variables or {}
    from . import borgia as BG
    papal = ["papacy"] if player == "muslim" and BG.active(gv) and (game.current_turn or 1) == 5 else []   # 21.7: Turn 5, from Rome
    # 3.2: "outside the diplomacy section of the rules, assume any rule that applies to a Major
    # Power applies to them as well": the Beltranejos and Catalonia deploy too (the Scenario
    # Book's example, p. 13, from Plasencia). The Beltranejos not once the Peace of Alcaçovas
    # is signed (20.4: they act only through their Home card)
    beltr = [] if gv.get("beltranejos_surrender") or dip.alcacovas_signed(gv) else ["beltranejos"]
    return {"muslim": ["north_africa"] + ([] if gv.get("nasrids_surrender") else ["nasrid"]) + papal,
            "portugal": ["portugal"] + beltr, "spain": ["castile", "aragon"],
            "france": ["france"] + ([] if gv.get("catalans_surrender") else ["catalonia"])}[player]


def _d():
    return de._tm_board_def()


def _ms(game):
    return dip.markers(game.game_variables)


def _upower(m):
    if m.get("kind") == "unit":
        return de._tm_unit_power(m, _d())
    if m.get("kind") == "leader":
        return (_d()["leaders"].get(m.get("id")) or {}).get("power")
    return None


def _is_land_unit(m):
    c = _d()["catalog"].get(m.get("ctype")) or {}
    return m.get("kind") == "unit" and c.get("unit") not in ("ns", None)


def _is_squadron(m):
    """A naval squadron; corsairs are the other type of naval unit (5.4): they neither block nor escort (10)."""
    return m.get("kind") == "unit" and (_d()["catalog"].get(m.get("ctype")) or {}).get("unit") == "ns" and de._tm_face(m) != "C"


def _player_of(power):
    if power in ("castile", "aragon", "spain"):
        return "spain"
    if power == "morisco":                       # 20.1: the Muslim player's
        return "muslim"
    return (_d()["powers"].get(power) or {}).get("player")


def _morisco_as(game) -> str:
    """20.1: "the Morisco regular units on the map are considered Nasrid for all purposes" while
    the Nasrid Kingdom stands; after its surrender CASTLE reads them as the North African's side
    (but against Spain, always their enemy: _at_war)."""
    return "north_africa" if (game.game_variables or {}).get("nasrids_surrender") else "nasrid"


def major_of(gv, power: Optional[str]) -> Optional[str]:
    """9.2, 21.3: "Units of an allied minor power are considered to be units of their controlling
    major power": the power whose wars and alliances these units share. An active minor: its
    ally ("spain" for Castile and Aragon); any other power, itself. An inactive minor stays
    alone, and so does the Papacy, whose wars are "always tracked independently" (21.7).
    After the surrender the exiled Nasrids are "treated as if they were North African units
    for all purposes" (22.1); a space still under a Nasrid marker is the Moriscos': engagement.holder.
    The Ottomans are reinforcements of the North African power (20.2): theirs."""
    if power == "ottoman" or power == "nasrid" and (gv or {}).get("nasrids_surrender"):
        return "north_africa"
    if power in dip.MINORS:
        ctrl = dip.minors(gv)[power].get("control")
        if _player_of(ctrl):
            return ctrl
    return power


def beltranejos_french(gv) -> bool:
    """9.2: the Beltranejos are "automatically allied with France if Portugal and France are allied
    prior to the signing of the Peace of Alcaçovas"."""
    return not dip.alcacovas_signed(gv) and dip.relation(gv or {}, "portugal", "france") == "allied"


def _friendly(game, me_power: str, other: Optional[str]) -> bool:
    if not other:
        return False
    if "papacy" in (me_power, other):
        return _papal_friendly(game, me_power, other)
    # a minor stands with the player that controls it (9.2, 21.3), both ways, in the exceptions below too: the
    # audit of 17 Dec 2026 found Navarre's units, under France, refused entry into the French spaces
    me_power, other = major_of(game.game_variables, me_power), major_of(game.game_variables, other)
    if "morisco" in (me_power, other):
        if (game.game_variables or {}).get("nasrids_surrender") and "spain" in (_player_of(me_power), _player_of(other)):
            return False                 # 9.4: always at war with Spain (_at_war), its alliance with North Africa apart
        me_power, other = [_morisco_as(game) if x == "morisco" else x for x in (me_power, other)]
    if {me_power, other} == {"portugal", "beltranejos"} and dip.alcacovas_signed(game.game_variables):
        return False                     # 20.4: no longer allies after the Peace of Alcaçovas
    if {me_power, other} == {"france", "beltranejos"}:
        return beltranejos_french(game.game_variables)
    me = _player_of(me_power)
    if me and _player_of(other) == me:
        return True
    a, b = _DIP.get(me_power, me_power), _DIP.get(other, other)
    if a in dip.MINORS or b in dip.MINORS:
        return False                     # an inactive minor is nobody's friend (21.1)
    if me is None and _player_of(b) is None:
        return True                      # two powers of no player (the independents), as before
    if a in dip.MAJORS and b in dip.MAJORS:
        return dip.relation(game.game_variables, a, b) == "allied"
    return False


# 20.4, 20.8, 9.4: the Beltranejos and the Principality of Catalonia are not on
# the Diplomacy Chart; they "are locked into their initial wars with Castile
# and Aragon" and may never make peace. Castile and Aragon have one foreign
# policy (one Spain on the Diplomacy Chart, the owner's ruling of 24 November
# 2026): both are at war with both.
LOCKED_WARS = {"beltranejos": ("castile", "aragon", "spain"), "catalonia": ("castile", "aragon", "spain")}


# 21.7 The Papacy: the Muslim powers are always at war with it (Enemy of Islam); a
# Christian power is at war with it by its own declaration (the Diplomacy Chart's
# marker), allied to it when the Papacy is its ally. With the Muslim's Borgia and
# Alexander VI the Papal units are at war with every power and friendly to none.
MUSLIM_POWERS = ("nasrid", "north_africa")


def _papal_friendly(game, a: str, b: str) -> bool:
    from . import borgia as BG
    gv = game.game_variables or {}
    q = major_of(gv, b if a == "papacy" else a)
    if q == "papacy":
        return True
    if BG.active(gv):
        return False
    ally = gv.get("papacy_ally")
    return ally in ("spain", "france", "portugal") and _player_of(q) == ally


def _papal_war(game, a: str, b: str) -> bool:
    from . import borgia as BG
    q = b if a == "papacy" else a
    gv = game.game_variables or {}
    if BG.active(gv) and q in dip.MINORS:
        # 21.7: at war with every power on the map; an inactive Navarre is the one they leave alone
        return q != "navarre" or bool(dip.minors(gv)["navarre"].get("control"))
    q = major_of(gv, q)
    if q == "papacy" or not _player_of(q):
        return False
    if BG.active(gv) or q in MUSLIM_POWERS:
        return True
    return dip.relation(gv, _DIP.get(q, q), "papacy") == "war"


def _at_war(game, me_power, other) -> bool:
    # 21.3: an active minor shares the wars of its ally, and has none of its own (21.2 step 5)
    me_power, other = major_of(game.game_variables, me_power), major_of(game.game_variables, other)
    if other in LOCKED_WARS.get(me_power, ()) or me_power in LOCKED_WARS.get(other, ()):
        return True
    if "papacy" in (me_power, other):
        return _papal_war(game, me_power, other)
    if "morisco" in (me_power, other):
        if (game.game_variables or {}).get("nasrids_surrender") and "spain" in (_player_of(me_power), _player_of(other)):
            return True                  # 9.4: the revolt goes on, whatever Spain agrees with North Africa
        me_power, other = [_morisco_as(game) if x == "morisco" else x for x in (me_power, other)]
    a, b = _DIP.get(me_power, me_power), _DIP.get(other, other)
    if (game.game_variables or {}).get("nasrids_surrender") and "nasrid" in (a, b) \
            and "war" == dip.relation(game.game_variables, *("north_africa" if x == "nasrid" else x for x in (a, b))):
        return True                      # 9.4, 22.1: whoever is at war with North Africa fights the Moriscos' Nasrid markers too
    if a in dip.MAJORS and (b in dip.MAJORS or b in dip.MINORS):
        return dip.relation(game.game_variables, a, b) == "war"
    return False


# ── Troop Deployment: what may go where ─────────────────────────────────────

def _is_key(sid, sp) -> bool:
    """A key, and Paris: "the same characteristics as a French home key" (20.7, Paris and French Keys)."""
    return sp.get("type") == "key" or sid == "paris"


def _port_open(game, sid: str, power: str) -> bool:
    """2.4, 16.8: Seville is a port of the Gulf of Cadiz only for a power that also has Jerez
    (its own, or an ally's that lets it through); any other port always is."""
    from . import movecheck as C
    return C.river_open(game.game_variables or {}, game.current_turn or 1, sid, [power])


def _fleet(gv, turn: int, q: Optional[str]) -> Optional[str]:
    """10 speaks of powers, not of players: the major power whose squadrons these are (naval.fleet; an
    allied minor's are its own, 21.3), the Beltranejos and Catalonia being such too (3.2)."""
    from . import naval as N
    return q if q == "beltranejos" else N.fleet(gv, turn, q)


def _sea_open(game, power: str, z: str, ms: list) -> bool:
    """10: another major power's squadrons in a port of the Sea Zone (not lent to the deploying power)
    block it if they are at war, at sea included (20.4), or if the deploying power has no squadron of
    its own in the Sea Zone or in a port of it. Under Borgia the Papacy is a limited major power (21.7)."""
    from . import borgia as BG, naval as N
    gv, turn = game.game_variables or {}, game.current_turn or 1
    ports = {sid for sid, sp in _d()["spaces"].items() if z in (sp.get("ports") or [])}
    mine = _fleet(gv, turn, power)
    own, others = False, set()
    for m in ms:
        q = _upower(m)
        # Seville without Jerez: cut off from the sea (2.4)
        if not _is_squadron(m) or not (m.get("space") == z or m.get("space") in ports and _port_open(game, m["space"], q)):
            continue
        f = _fleet(gv, turn, q)
        if f == mine:
            own = True
        elif m.get("space") in ports and (_player_of(f) or f == "papacy" and BG.active(gv)) and not any(
                x.get("kind") == "piece" and x.get("type") == f"loan_{_DIP.get(power, power)}" and x.get("space") == m.get("space") for x in ms):
            others |= {q, f}                 # an enemy's allied minor bars the way as he does (21.3)
    return not others or own and not any(N.naval_war(gv, power, q) for q in others)


def home_keys_with_troops(game, power: str, st=None) -> list:
    from . import engagement as E
    d = _d()
    sieges = E.sieges(game.game_variables or {})
    b = de._TmBoard(game, game.current_turn or 1)
    ms = _ms(game)
    st = st if st is not None else state(game)
    out = []
    for sid, sp in d["spaces"].items():
        if not _is_key(sid, sp) or power not in b.homes(sid):      # 22.1: Granada, a Castilian one after the surrender
            continue
        if b.controller(sid) != power or sid in sieges:         # 15: under siege, they may not move
            continue
        if _classes_at(game, power, sid, ms, st) or _leaders_at(game, power, sid, ms, st):
            out.append(sid)
    return out


# 5.0: the leaders who may command units of two powers in one formation
# Ferdinand's red reverse (after Isabella Dies, 20.5) is the Crown of Aragon alone:
# "Ferdinand can only command Aragonese units".
MULTI = {"ferdinand": {"castile", "aragon"},
         "gran_capitan": {"castile", "aragon"}, "anjou": {"france", "catalonia"},
         "muley_hacen": {"nasrid", "north_africa"}, "el_zagal": {"nasrid", "north_africa"},
         "boabdil": {"nasrid", "north_africa"}, "alfonso_v": {"portugal", "beltranejos"}}
COMPANION = {"castile": "aragon", "aragon": "castile", "france": "catalonia",
             "north_africa": "nasrid", "nasrid": "north_africa", "portugal": "beltranejos",
             "beltranejos": "portugal", "catalonia": "france"}


def formation_as(gv, power: Optional[str]) -> Optional[str]:
    """The power whose leaders command these units (5.0): the Ottomans are North African ones (20.2),
    and the Moriscos Nasrid "for all purposes" until the Nasrid surrender (20.1)."""
    if power == "ottoman":
        return "north_africa"
    return "nasrid" if power == "morisco" and not (gv or {}).get("nasrids_surrender") else power


def morisco_mix(gv, powers, leaders) -> Optional[str]:
    """20.1, after the Nasrid surrender: why the Moriscos among these powers' units are not one formation with
    the others, or None. "Boabdil can command Morisco regulars and recruited Morisco militias but never in the
    same formation as North African units (although they can share formation with Nasrid units exiled")."""
    if "morisco" not in powers or not (gv or {}).get("nasrids_surrender"):
        return None
    if {"north_africa", "ottoman"} & set(powers):
        return "Moriscos never form with North African units, whoever leads them (20.1)"
    if "nasrid" in powers and "boabdil" not in set(leaders or ()):
        return "Moriscos and the exiled Nasrids form together only under Boabdil (20.1)"
    return None


def split_crown(gv) -> bool:
    """20.5: between Isabella Dies, Crown of Castile Split and Cardinal Cisneros Regent."""
    return (((gv or {}).get("rulers") or {}).get("spain")) == "ferdinand_ii"


def french_barred(gv, sid: str, leaders) -> Optional[str]:
    """20.8: a French leader in a Catalan home space, passing through it included."""
    d = _d()
    sp = d["spaces"].get(sid) or {}
    if "catalonia" in (sp.get("home"), sp.get("home2")) and not (gv or {}).get("catalans_surrender") \
            and any((d["leaders"].get(l) or {}).get("power") == "france" and l != "anjou" for l in leaders or ()):
        return "until Catalonia surrenders no French leader other than Anjou may enter Catalan home spaces (20.8)"
    return None


def entry_problem(gv, frm: str, to: str, powers, leaders, crown_of_aragon: bool = False) -> Optional[str]:
    """Why units of these powers, with these leaders, may not go together from frm to to
    (frm == to: act there together) whoever holds it, or None: 20.8 (the French leaders in Catalonia) and 20.5 (Castile and
    Aragon after Isabella's death). The Crown of Aragon event (TM-007) takes Castilians to Italy."""
    d = _d()
    zone = lambda s: (d["spaces"].get(s) or {}).get("zone")
    if frm != to and french_barred(gv, to, leaders):
        return french_barred(gv, to, leaders)
    from . import engagement as E
    if frm != to and E.castile_only(to, leaders=leaders):
        return E.CASTILE_ONLY
    if split_crown(gv):
        if {"castile", "aragon"} <= set(powers) \
                and not ("gran_capitan" in leaders and {zone(frm), zone(to)} <= {"Italy", "Sicily"}):
            return ("until Cardinal Cisneros is Regent, Castile and Aragon form one formation only in Italy or Sicily, "
                    "under the Great Captain (20.5)")
        if "castile" in powers and zone(to) == "Italy" and zone(frm) != "Italy" and not crown_of_aragon:
            return "until Cardinal Cisneros is Regent, Castilian units go to Italy only with the event Crown of Aragon (20.5)"
    return None


def no_entry(gv, frm: str, to: str, powers=(), leaders=()) -> Optional[str]:
    """Why land units of these powers, or these leaders, never go from frm to to, whoever holds it, or None:
    entry_problem and engagement.barred (Castile's and the Nasrids' leaders too, 20.1). What the return home of
    the Winter (18.5) and a displacement (12.5) ask of a space, as moves and the Spring Deployment do."""
    from . import engagement as E
    led = {(_d()["leaders"].get(l) or {}).get("power") for l in leaders or ()} & E.GIB_TRUCE
    return entry_problem(gv, frm, to, set(powers), leaders) \
        or next((why for q in sorted(set(powers) | led) for why in [E.barred(gv, q, to)] if why), None)


_NO_COMBINE = {"ferdinand", "ferdinand_aragon", "gran_capitan"}   # Ferdinand and the Great Captain never add up


def commands(gv, lid: str, power: str) -> bool:
    """May this army leader command units of this power? Only his own power's, and the other
    power's of the leaders 5.1 names (MULTI); an active minor's units are its ally's (5.1, 21.3)
    (the owner's ruling of 25 Dec 2026, MOVE-9)."""
    gv = gv or {}
    own = (_d()["leaders"].get(lid) or {}).get("power")
    if lid == "borgia" and gv.get("tm_borgia_by"):        # "acts as a leader for the power playing the event" (21.7)
        if power == "papacy":                             # "controlled by the same power that is allied with the Papacy"
            from . import borgia as BG
            return BG.active(gv) or gv["tm_borgia_by"] == gv.get("papacy_ally")
        return _player_of(major_of(gv, power)) == gv["tm_borgia_by"]
    if power == "papacy":
        return _player_of(own) is not None and _player_of(own) == gv.get("papacy_ally")
    q = major_of(gv, power)
    q = {"morisco": "nasrid", "ottoman": "north_africa"}.get(q, q)      # 20.1; 20.2
    mine = {own} | MULTI.get(lid, set())
    if q == "spain":
        return bool(mine & {"castile", "aragon"})
    return q in mine or (_player_of(q) is None and _player_of(own) is None)


def _by_power(units) -> dict:
    """{power: land units, artillery apart (5.1)} of map counters, or of {class: n}."""
    d, out = _d(), {}
    if isinstance(units, dict):
        rows = [(c.split("|")[0], c.split("|")[1], int(n or 0)) for c, n in units.items()]
    else:
        rows = [((d["catalog"].get(m.get("ctype")) or {}).get("power"), (d["catalog"].get(m.get("ctype")) or {}).get("unit"),
                 int(m.get("v") or 1)) for m in units or []]
    for p, u, n in rows:
        if p and n:
            out[p] = out.get(p, 0) + (0 if u == "art" else n)
    return out


def formation_limit(leaders: list, units, gv=None) -> tuple:
    """(max land units, cavalry bonus) per 5.1, for these units (map counters, or {class: n};
    none: whoever the leaders command). A leader counts only for the units he may command
    (commands); two leaders each for his own, or together for those both command. Ferdinand's
    red side "can only command Aragonese units" (20.5)."""
    d = _d()
    n = _by_power(units)
    ls = []
    for l in leaders:
        mine = {p for p in n if commands(gv, l.get("id"), p)}
        if mine or not n:
            ls.append((int((d["leaders"].get(l.get("id")) or {}).get("command") or 0), l.get("id"), mine))
    best = max([c for c, _i, mine in ls if mine == set(n)] or [0])
    for i in range(len(ls)):
        for j in range(i + 1, len(ls)):
            a, b = ls[i], ls[j]
            if a[1] in _NO_COMBINE and b[1] in _NO_COMBINE or a[2] | b[2] != set(n) \
                    or ((gv or {}).get("boabdil_freed") and {a[1], b[1]} == {"boabdil", "el_zagal"}):    # TM-112
                continue
            only_a, only_b = (sum(n[p] for p in x - y) for x, y in ((a[2], b[2]), (b[2], a[2])))
            # what each may take of the units only he commands, and both of the rest
            lim = a[0] + b[0] if only_a <= a[0] and only_b <= b[0] else \
                min(a[0], only_a) + min(b[0], only_b) + min(sum(n.values()) - only_a - only_b,
                                                            max(0, a[0] - only_a) + max(0, b[0] - only_b))
            best = max(best, lim)
    return (best, 1) if best else (4, 0)


def within_limit(gv, amounts: dict, leaders: list, options=None) -> dict:
    """{class: n} no bigger than these leaders allow (5.1), what a form proposes: the militia stays
    first, then the regulars. options: {class: the amounts its counters allow}."""
    out = {c: int(n) for c, n in amounts.items() if int(n or 0) > 0}
    def rank(c):
        return (c.split("|")[1] == "cav", c.split("|")[2:3] != ["M"], c)
    while True:
        n = sum(v for c, v in out.items() if c.split("|")[1] != "art")
        lim, bonus = formation_limit(leaders, out, gv)
        if n <= lim + (bonus if any(c.split("|")[1] == "cav" for c in out) else 0):
            return out
        c = min((c for c in out if c.split("|")[1] != "art"), key=rank)
        less = [k for k in (options or {}).get(c, range(1, out[c])) if k < out[c]]
        if less:
            out[c] = max(less)
        else:
            del out[c]


def single_leader_limit(lids: list, units, gv=None) -> tuple:
    """5.1, Single-Leader Formations (TM-007, TM-010): "the Command Rating of just one Leader, plus 1
    additional unit which must be cavalry. Other leaders may accompany the designated leader but do
    not contribute to the maximum formation size"."""
    return max([formation_limit([{"id": l}], units, gv) for l in lids] or [formation_limit([], units, gv)], key=lambda x: (x[0] + x[1], x[1]))


def _locked(st: Optional[dict], space: str) -> tuple:
    """What already moved this Spring and may not move again: ({cls: n}, {leader ids})."""
    st = st or {}
    return dict((st.get("moved") or {}).get(space) or {}), set(st.get("moved_leaders") or [])


def _leaders_at(game, power: str, origin: str, ms: list, st=None) -> list:
    """The leaders who may lead a deployment of this power from origin: army leaders
    only (10: "Only land units and army leaders ... may use the Spring deployment"),
    never a naval leader such as the Lion of the Seas (a player, 18 Dec 2026)."""
    _cl, moved = _locked(st, origin)
    navals = {k for k, x in _d()["leaders"].items() if x.get("naval")}
    here = [m for m in ms if m.get("kind") == "leader" and m.get("space") == origin and m.get("id") not in moved | navals]
    out = [m.get("id") for m in here if _upower(m) == power or power in MULTI.get(m.get("id"), set())]
    if any(_both(power, l) for l in out):        # 10: the other power's "units", leaders too (5), go "together with that leader"
        out += [m.get("id") for m in here if _upower(m) == COMPANION.get(power) and m.get("id") not in out]
    return out


def _both(power: str, lid: str) -> bool:
    """A leader who commands the units of both of the player's powers (5.1)."""
    return {power, COMPANION.get(power)} <= MULTI.get(lid, set())


def _own_problem(power: str, classes: dict, amounts: dict, lids: list) -> Optional[str]:
    """10: a formation of both powers is "considered as the spring deployment of the power owning the space
    from which the movement began"; one with no unit or leader of that power is not its deployment
    (Scenario Book, p. 13: "at least one of those moving is Beltranejos"). And the other power's go only
    with a leader who commands both."""
    lp = {l: (_d()["leaders"].get(l) or {}).get("power") for l in lids}
    comp = COMPANION.get(power)
    both = any(_both(power, l) for l in lids)
    if (any(classes[c]["needs_multi"] for c in amounts) or any(p == comp and not _both(power, l) for l, p in lp.items())) and not both:
        names = ", ".join(sorted({(_d()["leaders"].get(l) or {}).get("name", l) for l in MULTI if _both(power, l)}))
        return f"{NAMES.get(comp, comp)} units go only with a leader who commands both powers ({names})"
    if amounts and all(classes[c]["needs_multi"] for c in amounts) and power not in lp.values() \
            and not (both and power in ("castile", "aragon")):       # Ferdinand and the Great Captain are both crowns' leaders
        return (f"at least one unit or leader of {NAMES.get(power, power)} must go: a formation only of "
                f"{NAMES.get(comp, comp)} is not its deployment (10)")
    return None


def _count(units):
    d = _d()
    n = cav = 0
    for m in units:
        c = d["catalog"].get(m.get("ctype")) or {}
        if c.get("unit") == "art":
            continue
        v = int(m.get("v") or 1)
        n += v
        if c.get("unit") == "cav":
            cav += v
    return n, cav


# ── denominations: the map's solver (tm-map.js solve/remake), server side ──
# A stack of one class (power, unit type, face) is re-made from its counters
# plus those left in the pool, with as few counters as possible; a split is
# allowed only if counters exist for both sides.

def _cls(m) -> Optional[str]:
    c = _d()["catalog"].get(m.get("ctype")) or {}
    if not c:
        return None
    face = de._tm_face(m) if c.get("unit") in ("inf", "ns") else ""
    if m.get("lent_to") and c.get("unit") == "ns":     # 9.2: the receiver's to use, its own counter kept
        return f"{m['lent_to']}|ns|{face}|{m.get('ctype')}"
    return f"{c.get('power')}|{c.get('unit')}|{face}"


def _lent_ct(cls: str) -> Optional[str]:
    """The counter of a class of squadrons on loan (its 4th part), or None."""
    parts = cls.split("|")
    return parts[3] if len(parts) > 3 and parts[3] else None


def _kinds(cls: str) -> list:
    power, unit, face = cls.split("|")[:3]
    cat = _d()["catalog"]
    if _lent_ct(cls):
        return [{"ct": _lent_ct(cls), "values": [1]}]
    ks = [(ct, c) for ct, c in cat.items() if c.get("power") == power and c.get("unit") == unit
          and (unit != "ns" or any(f.get("face") == face for f in c.get("faces") or []))]
    plain = [(ct, c) for ct, c in ks if not c.get("special")]
    if plain and power == "ottoman":                # 20.2: only events bring them, so all eleven counters
        ks = [x for x in ks if x not in plain] + plain          # make change, the crossed swords ones last
    elif plain:
        ks = plain
    return [{"ct": ct, "values": sorted({f.get("v") for f in c.get("faces") or []
                                         if not face or not f.get("face") or f.get("face") == face})}
            for ct, c in ks]


def _solve(kinds: list, avail: list, targets: list):
    memo = {}
    n = len(kinds)

    def rec(i, rem):
        if all(r == 0 for r in rem):
            return (0, [])
        if i == n:
            return None
        key = (i, tuple(rem))
        if key in memo:
            return memo[key]
        best = rec(i + 1, rem)
        slots = [(t, v) for t in range(len(rem)) for v in kinds[i]["values"]]
        cap = avail[i]
        cnt = [0] * len(slots)

        def walk(si, used, r):
            nonlocal best
            if si == len(slots):
                if used == 0:
                    return
                sub = rec(i + 1, r)
                if sub and (best is None or sub[0] + used < best[0]):
                    picks = list(sub[1])
                    for k, (t, v) in enumerate(slots):
                        picks += [(t, kinds[i]["ct"], v)] * cnt[k]
                    best = (sub[0] + used, picks)
                return
            t, v = slots[si]
            c = 0
            while used + c <= cap and c * v <= r[t]:
                cnt[si] = c
                r2 = list(r)
                r2[t] -= c * v
                walk(si + 1, used + c, r2)
                c += 1
            cnt[si] = 0

        walk(0, 0, list(rem))
        memo[key] = best
        return best

    res = rec(0, list(targets))
    if not res:
        return None
    out = [[] for _ in targets]
    for t, ct, v in res[1]:
        out[t].append((ct, v))
    return out


def _remake(ms: list, cls: str, plan: list):
    """plan = [(place, total)]: the class stacks at those places re-made to
    those totals: from their own counters and the pool, and if that cannot be
    done, by making change with the class's stacks elsewhere (5.3: at builds,
    losses and moves alike, the owner's rulings of 11 Dec 2026), and at last with
    those of the other face too, "on the reverse side of the same counter". Returns
    the new marker list, or None if no choice of counters can (17.1)."""
    nxt = _remake_class(ms, cls, plan)
    if nxt is None and cls.split("|")[1] != "ns":     # a squadron is one counter: no change to make
        nxt = _remake_shared(ms, [cls], [k["ct"] for k in _kinds(cls)], {(p, cls): t for p, t in plan})
    return nxt


def remake_classes(ms: list, plan: Dict[tuple, int]):
    """_remake for several classes at once: plan = {(place, class): total}. Regulars and
    militia share their counters, so one may be shown only with those the other frees."""
    groups: Dict[tuple, dict] = {}
    for (place, cls), t in plan.items():
        key = (cls,) if _lent_ct(cls) else tuple(k["ct"] for k in _kinds(cls))
        groups.setdefault(key, {})[(place, cls)] = t
    for cts, part in groups.items():
        classes = sorted({c for _p, c in part})
        if len(classes) == 1:
            ms = _remake(ms, classes[0], [(p, t) for (p, _c), t in part.items()])
        else:
            nxt = ms
            for c in classes:                             # each on its own when it can: the fewest stacks touched
                nxt = nxt and _remake_class(nxt, c, [(p, t) for (p, k), t in part.items() if k == c])
            ms = nxt or _remake_shared(ms, classes, list(cts), part)
        if ms is None:
            return None
    return ms


def moved_together(ms: list, lots: list) -> Optional[list]:
    """The markers after several lots of units go or are lost in one step (5.3: the counters one
    lot frees may show another): lots = [(from, class, how many leave, to or None, how many arrive)].
    None when no choice of counters shows the result."""
    have = class_totals(ms)
    plan: Dict[tuple, int] = {}
    for frm, cls, k, to, n in lots:
        plan[(frm, cls)] = plan.get((frm, cls), have.get((frm, cls), 0)) - k
        if to and n:
            plan[(to, cls)] = plan.get((to, cls), have.get((to, cls), 0)) + n
    return remake_classes(ms, plan) if min(plan.values(), default=0) >= 0 else None


def _remake_class(ms: list, cls: str, plan: list):
    """_remake with the counters of the class alone (its own face)."""
    nxt = _remake_local(ms, cls, plan)
    return nxt if nxt is not None else _remake_plan_anywhere(ms, cls, dict(plan))


def _remake_local(ms: list, cls: str, plan: list):
    """_remake from the stacks of the plan and the pool only."""
    kinds = _kinds(cls)
    places = {p for p, _t in plan}
    current = [m for m in ms if m.get("kind") == "unit" and _cls(m) == cls and m.get("space") in places]
    cat = _d()["catalog"]
    on_board = lambda ct: sum(1 for m in ms if m.get("kind") == "unit" and m.get("ctype") == ct)
    lent = _lent_ct(cls)              # lent squadrons only rearrange themselves, nothing from the pool
    avail = [(0 if lent else int((cat.get(k["ct"]) or {}).get("count") or 0) - on_board(k["ct"]))
             + sum(1 for m in current if m.get("ctype") == k["ct"]) for k in kinds]
    sets = _solve(kinds, avail, [t for _p, t in plan])
    if sets is None:
        return None
    face = cls.split("|")[2]
    ids = {id(m) for m in current}
    nxt = [m for m in ms if id(m) not in ids]
    taken = [{k: m[k] for k in ("boarded", "orig")} for m in current if m.get("boarded") and m.get("orig")]   # TM-049
    for (place, _t), picks in zip(plan, sets):
        for ct, v in picks:
            m = {"kind": "unit", "space": place, "ctype": ct, "v": v}
            if face:
                m["face"] = face
            if lent:
                m["lent_to"] = cls.split("|")[0]
            if v == 1 and taken:
                m.update(taken.pop())
            nxt.append(m)
    return nxt


@lru_cache(maxsize=4096)
def make_change(values: tuple, avail: tuple, totals: tuple):
    """5.3, exactly: counters for every one of these stacks at once, or None when no choice
    of counters shows them all. values = the faces of each counter type, avail = how many
    there are, totals = the stacks. Returns, per stack, ((type index, value), ...).
    The 1-only counters fill what the others leave, so only the others are searched: the
    fewest 1s for (stack, others left), which is a few thousand states at most."""
    small = [i for i, v in enumerate(values) if v == (1,)]
    big = [i for i, v in enumerate(values) if v != (1,)]
    ones = sum(avail[i] for i in small)
    if sum(max(v) * n for v, n in zip(values, avail) if v) < sum(totals):
        return None
    options: Dict[int, list] = {}

    def ways(t):
        """[(others used by type, 1s needed, picks)] for a stack of t; per use, the fewest 1s."""
        if t not in options:
            found: Dict[tuple, tuple] = {((0,) * len(big), t): ()}
            for j, i in enumerate(big):
                for v in sorted(values[i], reverse=True):
                    for (use, rest), picks in list(found.items()):
                        for k in range(1, min(rest // v, avail[i] - use[j]) + 1):
                            found.setdefault((use[:j] + (use[j] + k,) + use[j + 1:], rest - k * v), picks + ((i, v),) * k)
            best: Dict[tuple, tuple] = {}
            for (use, rest), picks in found.items():
                if use not in best or rest < best[use][0]:
                    best[use] = (rest, picks)
            options[t] = sorted(((u, r, p) for u, (r, p) in best.items()), key=lambda x: (sum(x[0]) + x[1], x[1], x[0]))
        return options[t]

    memo: Dict[tuple, Optional[tuple]] = {}

    def rec(n, left):
        """(1s, counters, way) of the stacks from the nth on with these others left."""
        if n == len(totals):
            return (0, 0, None)
        if (n, left) not in memo:
            best = None
            for way in ways(totals[n]):
                rest = tuple(a - b for a, b in zip(left, way[0]))
                if way[1] > ones or min(rest, default=0) < 0:
                    continue
                sub = rec(n + 1, rest)
                if sub is not None and way[1] + sub[0] <= ones:
                    cand = (way[1] + sub[0], sum(way[0]) + way[1] + sub[1], way)
                    if best is None or cand[:2] < best[:2]:
                        best = cand
            memo[(n, left)] = best
        return memo[(n, left)]

    left = tuple(avail[i] for i in big)
    if rec(0, left) is None:
        return None
    pure = [i for i in small for _ in range(avail[i])]
    out = []
    for n in range(len(totals)):
        way = rec(n, left)[2]
        left = tuple(a - b for a, b in zip(left, way[0]))
        out.append(way[2] + tuple((pure.pop(0), 1) for _ in range(way[1])))
    return tuple(out)


def _remake_anywhere(ms: list, cls: str, place: str, total: int, beyond_pool: bool = False):
    return _remake_plan_anywhere(ms, cls, {place: total}, beyond_pool)


def _remake_plan_anywhere(ms: list, cls: str, plan: dict, beyond_pool: bool = False):
    """The class stacks at the places of plan re-made to its totals by making
    change with the class's stacks everywhere (5.3), as players do at the table:
    every other stack of the class keeps its total, its counters may change.
    The largest stacks are made first, each with the fewest counters.
    beyond_pool: if even that fails, the counters the pool lacks are taken
    anyway (a loss must always be made; the Force pool view shows them
    overdrawn). Returns the new markers, or None."""
    kinds = _kinds(cls)
    cat = _d()["catalog"]
    from .set_aside import BOX                    # the counters set aside are those counters, never change
    fixed = BOX not in plan
    mine = [m for m in ms if m.get("kind") == "unit" and _cls(m) == cls and not (fixed and m.get("space") == BOX)]
    if _lent_ct(cls):
        return None
    totals = {}
    for m in mine:
        totals[m.get("space")] = totals.get(m.get("space"), 0) + int(m.get("v") or 1)
    totals.update(plan)
    ids = {id(m) for m in mine}
    other = lambda ct: sum(1 for m in ms if m.get("kind") == "unit" and m.get("ctype") == ct and id(m) not in ids)
    avail = [99 if beyond_pool else max(0, int((cat.get(k["ct"]) or {}).get("count") or 0) - other(k["ct"])) for k in kinds]
    face = cls.split("|")[2]
    nxt = [m for m in ms if id(m) not in ids]
    for sid, t in sorted(totals.items(), key=lambda x: (-x[1], str(x[0]))):
        if t <= 0:
            continue
        sets = _solve(kinds, avail, [t])
        if sets is None:
            return None
        for ct, v in sets[0]:
            avail[[k["ct"] for k in kinds].index(ct)] -= 1
            m = {"kind": "unit", "space": sid, "ctype": ct, "v": v}
            if face:
                m["face"] = face
            nxt.append(m)
    return nxt


def tidy_pool(ms: list) -> list:
    """5.3: when a counter type is on the board more times than its force pool holds
    (an event places its units one 1-value counter at a time), every stack of the
    classes that use it (regulars and militia share their counters) is re-made with
    the other values where the pool allows, each stack's total kept (four 1-value
    regulars become one 4). What the pool cannot give stays as it is. The same
    list when nothing is overdrawn."""
    over = overdrawn(ms)
    if not over:
        return ms
    groups: Dict[tuple, set] = {}
    for m in ms:
        c = _cls(m) if m.get("kind") == "unit" and m.get("ctype") in over else None
        if c and not _lent_ct(c):
            groups.setdefault(tuple(k["ct"] for k in _kinds(c)), set()).add(c)
    for cts, classes in sorted(groups.items()):
        nxt = _remake_shared(ms, sorted(classes), list(cts))
        if nxt is not None:
            ms = nxt
    return ms


def overdrawn(ms: list) -> set:
    """The counter types on the board more times than the force pool holds."""
    cat = _d()["catalog"]
    n: Dict[str, int] = {}
    for m in ms:
        if m.get("kind") == "unit":
            n[m.get("ctype")] = n.get(m.get("ctype"), 0) + 1
    return {ct for ct, k in n.items() if (cat.get(ct) or {}).get("count") is not None and k > int(cat[ct]["count"])}


def fits_pool(ms: list, cls: str) -> bool:
    """No counter type of the class beyond the force pool."""
    over = overdrawn(ms)
    return not any(k["ct"] in over for k in _kinds(cls))


def _can_split(ms: list, cls: str, origin: str, tot: int, k: int) -> bool:
    """Whether k of the tot units of the class at origin can split off (5.3, 17.1)."""
    return _remake(ms, cls, [(origin, tot - k), ("__away__", k)]) is not None


def _split_to(ms: list, cls: str, origin: str, tot: int, k: int, dest: str, here: int):
    """The markers with k of the class moved from origin (tot there) to dest (here
    there already), the counters remade as the pool allows; None if it cannot."""
    nxt = _remake_class(ms, cls, [(origin, tot - k), (dest, here + k)])
    if nxt is None:
        nxt = _remake_class(ms, cls, [(origin, tot - k), ("__away__", k)])
        if nxt is not None:
            for m in nxt:
                if m.get("space") == "__away__":
                    m["space"] = dest
    if nxt is None:
        nxt = _remake(ms, cls, [(origin, tot - k), (dest, here + k)])
    return nxt


def remake_in_pool(ms: list, cls: str, place: str, total: int):
    """The class stack at place re-made to total within the force pool (5.3):
    _remake for one stack. The new markers, or None."""
    return _remake(ms, cls, [(place, total)])


def class_totals(ms: list) -> Dict[tuple, int]:
    """{(space, class): units}; {(None, class): units on the whole board}."""
    out: Dict[tuple, int] = {}
    for m in ms:
        c = _cls(m) if m.get("kind") == "unit" else None
        if c:
            v = int(m.get("v") or 1)
            out[(m.get("space"), c)] = out.get((m.get("space"), c), 0) + v
            out[(None, c)] = out.get((None, c), 0) + v
    return out


def fit_pool(ms: list, before: Dict[tuple, int]):
    """5.3: "If through an Event or resource you should receive units and you do
    not have enough units in your force pool, you only receive the ones you
    have." The stacks re-made first (tidy_pool); if the pool still cannot hold
    them, the units the event added (stacks and classes grown since before,
    class_totals) are taken off one at a time, the last placed first, until it
    can; with no stack grown (TM-034 sends away a space's units and puts as many
    of its own there), the last placed of the class. (new markers, [(space, class)] of the units not received)."""
    dropped = []
    while True:
        tidy = tidy_pool(ms)
        over = overdrawn(tidy)
        if not over:
            return tidy, dropped
        now = class_totals(ms)
        grown = {c for (s, c), n in now.items() if s is None and n > before.get((None, c), 0)}
        hit = {c for c in grown if any(k["ct"] in over for k in _kinds(c))}
        pick = last = None
        for i in range(len(ms) - 1, -1, -1):
            m = ms[i]
            c = _cls(m) if m.get("kind") == "unit" else None
            if c not in hit or int(m.get("v") or 1) != 1:
                continue
            if now.get((m.get("space"), c), 0) > before.get((m.get("space"), c), 0):
                pick = i
                break
            last = i if last is None else last
        pick = last if pick is None else pick
        if pick is None:
            return tidy, dropped
        dropped.append((ms[pick].get("space"), _cls(ms[pick])))
        ms = ms[:pick] + ms[pick + 1:]


def _remake_shared(ms: list, classes: list, cts: list, plan: Optional[dict] = None):
    """The stacks of every class made of the counters cts (the faces of one counter
    type) re-made together, each stack's total kept but those of plan ({(space,
    class): total}): the largest first with the fewest counters or, when that finds
    none, any choice that shows them all (make_change). The counters set aside stay
    as they are. None if the pool cannot hold them."""
    from .set_aside import BOX
    cat = _d()["catalog"]
    fixed = not any(p == BOX for p, _c in plan or {})
    classes = set(classes) | {c for c in {_cls(m) for m in ms if m.get("kind") == "unit" and m.get("ctype") in cts}
                              if c and not _lent_ct(c) and [k["ct"] for k in _kinds(c)] == list(cts)}
    mine = [m for m in ms if m.get("kind") == "unit" and _cls(m) in classes and not (fixed and m.get("space") == BOX)]
    ids = {id(m) for m in mine}
    totals: Dict[tuple, int] = {}
    for m in mine:
        k = (str(m.get("space")), _cls(m))
        totals[k] = totals.get(k, 0) + int(m.get("v") or 1)
    totals.update(plan or {})
    avail = [max(0, int((cat.get(ct) or {}).get("count") or 0)
                 - sum(1 for m in ms if m.get("kind") == "unit" and m.get("ctype") == ct and id(m) not in ids)) for ct in cts]
    order = [(sid, cls, t) for (sid, cls), t in sorted(totals.items(), key=lambda x: (-x[1], x[0])) if t > 0]
    left, sets = list(avail), []
    for _sid, cls, t in order:
        got = _solve(_kinds(cls), left, [t])
        if got is None:
            sets = None
            break
        sets.append([(cts.index(ct), v) for ct, v in got[0]])
        for i, _v in sets[-1]:
            left[i] -= 1
    if sets is None:
        faces = {tuple(tuple(k["values"]) for k in _kinds(c)) for c in classes}
        sets = make_change(faces.pop(), tuple(avail), tuple(t for *_x, t in order)) if len(faces) == 1 else None
    if sets is None:
        return None
    nxt = [m for m in ms if id(m) not in ids]
    for (sid, cls, _t), picks in zip(order, sets):
        face = cls.split("|")[2]
        for i, v in picks:
            m = {"kind": "unit", "space": sid, "ctype": cts[i], "v": v}
            if face:
                m["face"] = face
            nxt.append(m)
    return nxt


def _classes_at(game, power: str, origin: str, ms: list, st=None) -> list:
    """The unit classes a deployment of this power may take from origin:
    [{cls, total (here), avail (not moved yet this Spring), options, needs_multi}].
    Units of the other power of the player join only with a leader who may
    command both (5.0); whatever already deployed this Spring stays put."""
    d = _d()
    comp = COMPANION.get(power)
    exiles = major_of(game.game_variables, comp) == power          # 22.1: the Nasrids left are North African units
    multi_here = exiles or any(m.get("kind") == "leader" and m.get("space") == origin and {power, comp} <= MULTI.get(m.get("id"), set())
                     for m in ms) if comp else False
    locked, _ml = _locked(st, origin)
    out = {}
    for m in ms:
        if m.get("space") != origin or not _is_land_unit(m):
            continue
        up = formation_as(game.game_variables, _upower(m))       # 20.1, 20.2
        if up == power or (up in dip.MINORS and _player_of(major_of(game.game_variables, up)) == _player_of(power)):
            pass
        elif up == comp and multi_here:
            pass
        else:
            continue
        c = _cls(m)
        out[c] = out.get(c, 0) + int(m.get("v") or 1)
    rows = []
    for c, tot in out.items():
        avail = tot - int(locked.get(c) or 0)
        if avail <= 0:
            continue
        pw, unit, face = c.split("|")[:3]
        kind = {"inf": "militia" if face == "M" else "regulars", "cav": "cavalry", "art": "artillery"}.get(unit, unit)
        opts = [k for k in range(1, avail + 1) if k == tot or _can_split(ms, c, origin, tot, k)]
        rows.append({"cls": c, "total": tot, "avail": avail, "unit": unit, "options": opts,
                     "needs_multi": formation_as(game.game_variables, pw) == comp and not exiles,
                     "label": f"{NAMES.get(pw, (d['powers'].get(pw) or {}).get('name', pw))} {kind}"})
    return sorted(rows, key=lambda r: (r["needs_multi"], r["label"]))


def artillery_alone(amounts: dict) -> int:
    """5.3: the siege artillery in excess of the infantry of a formation, which cannot be moved."""
    of = lambda c: c.split("|")[1]
    return max(0, sum(v for c, v in amounts.items() if of(c) == "art")
               - sum(v for c, v in amounts.items() if of(c) not in ("art", "cav")))


def art_alone(amounts: dict) -> str:
    return f"Siege artillery moves only with infantry, one unit for each: {artillery_alone(amounts)} too many (5.3)"



def _shut(game, power: str, units=None, leaders=()):
    """9.4, 20.1, 20.8, 12.4, 13.1: whether a space bars these powers' units (engagement.barred), the
    power's own when not said, or these leaders: in the Spring Deployment too, on the way and at its end."""
    from . import engagement as E
    gv = game.game_variables or {}
    led = {(_d()["leaders"].get(l) or {}).get("power") for l in leaders or ()}
    who = {power} if units is None else set(units) | led & E.GIB_TRUCE
    blocked = {m.get("space") for m in _ms(game) if m.get("kind") == "status" and m.get("type") == "plague"} \
        | E.unrest_spaces(gv, who | led)     # the Morisco Uprising markers too (20.1)
    # 10, 14.1: the units of the player's other power go only where they have no enemy themselves: the space is
    # judged by each unit's own wars (the rulings of 27 Dec 2026), though the deployment is the first power's
    guests = [q for q in units or () if major_of(gv, q) not in (power, major_of(gv, power))]
    b = E.board(gv, game.current_turn or 1) if guests else None
    foe = lambda q, sid: E.enemy(gv, q, E.holder(gv, b.controller(sid)), sid) or E.shut_by_enemy(gv, sid, [q])
    return lambda sid: sid in blocked or bool(french_barred(gv, sid, leaders)) or any(E.barred(gv, q, sid) for q in who) \
        or any(foe(q, sid) for q in guests)


def destinations(game, power: str, origin: str, n_units: int, warprep: bool = False, units=None, leaders=()) -> dict:
    """Every legal destination from origin: {space: 'land'|'sea'}; n_units: the
    land units, siege artillery too (10: five by sea); units: their powers; leaders: who go. With War
    Preparations (TM-097) the formation may cross passes, take more than five
    units by sea and cross a Sea Zone where other powers have fleets."""
    from . import engagement as E
    d = _d()
    b = de._TmBoard(game, game.current_turn or 1)
    ms = _ms(game)
    units_at = {}
    for m in ms:
        if m.get("kind") in ("unit", "leader") and m.get("space") in d["spaces"]:
            units_at.setdefault(m["space"], set()).add(_upower(m))
    adj = {}
    for a, c, kind in d["edges"]:
        if kind == "pass" and not warprep:
            continue
        adj.setdefault(a, set()).add(c)
        adj.setdefault(c, set()).add(a)
    if power in MUSLIM_POWERS and _player_of(b.controller("gibraltar")) == "muslim":
        for a in ("tangier", "ceuta"):           # 2.4, 20.1: south to north, a normal connection
            adj.setdefault(a, set()).add("gibraltar")
    shut = _shut(game, power, units, leaders)

    def ok_space(sid):
        if not b.in_play(sid) or shut(sid):
            return False
        if not _friendly(game, power, E.holder(game.game_variables, b.controller(sid))):
            return False
        return all(_friendly(game, power, p) for p in units_at.get(sid, set()) if p)

    sea_open = lambda z: warprep or _sea_open(game, power, z, ms)

    out = {}
    seen = {(origin, False)}
    dq = deque([(origin, False)])
    while dq:
        s, used = dq.popleft()
        nxt = [(t, used) for t in adj.get(s, ())]
        if not used and (n_units <= 5 or warprep) and _port_open(game, s, power):
            for z in (d["spaces"].get(s) or {}).get("ports") or []:
                if not sea_open(z):
                    continue
                for sid, sp in d["spaces"].items():
                    if sid != s and z in (sp.get("ports") or []) and _port_open(game, sid, power):
                        nxt.append((sid, True))
        for t, u in nxt:
            if (t, u) in seen or not ok_space(t):
                continue
            seen.add((t, u))
            if t != origin:
                prev = out.get(t)
                out[t] = "land" if (prev == "land" or not u) else "sea"
            dq.append((t, u))
    out.pop(origin, None)
    # the destination may not hold enemy units (ok_space already demands friendly ones)
    return out


# ── Event moves "using the rules for Spring Deployment" (TM-007, TM-010) ─────
MED = ("alboran", "lion", "barbary", "tyrrhenian", "central_med")
RISE = "tm_rise_of_france"          # TM-010: {"turn"}: Italian independents and the Papacy allied to France


def italy_allied(game, power: str, sid: str) -> bool:
    """TM-010 The Rise of France: "for the rest of the turn treat all simple unfortified
    spaces under independent control in Italy and spaces controlled by Papacy as allied
    spaces (for all purposes except for control of them, if France are at war with the Papacy)"."""
    return italy_allied_gv(game.game_variables or {}, game.current_turn or 1, power, sid)


def italy_allied_gv(gv, turn: int, power: str, sid: str, ctrl: Optional[str] = None) -> bool:
    if (gv.get(RISE) or {}).get("turn") != turn or _player_of(power) != "france":
        return False
    sp = _d()["spaces"].get(sid) or {}
    if ctrl is None:
        from types import SimpleNamespace
        ctrl = de._TmBoard(SimpleNamespace(game_variables=gv), turn).controller(sid)
    return ctrl == "papacy" or (ctrl == "independent" and sp.get("zone") == "Italy" and sp.get("type") == "simple")


def event_destinations(game, power: str, origin: str, n_units: int, *, passes: int = 0, big_by_sea: bool = False,
                       med_chain: bool = False, ignore_fleets: bool = False, units=None, leaders=()) -> dict:
    """As destinations(), with an event's privileges: passes crossed (TM-010: one),
    more than five units by sea, a chain of Mediterranean Sea Zones, other powers'
    fleets ignored (TM-007). {space: 'land'|'sea'}."""
    from . import movecheck as C
    from . import engagement as E
    d = _d()
    b = de._TmBoard(game, game.current_turn or 1)
    ms = _ms(game)
    units_at = {}
    for m in ms:
        if m.get("kind") in ("unit", "leader") and m.get("space") in d["spaces"]:
            units_at.setdefault(m["space"], set()).add(_upower(m))
    adj = {}
    for a, c, kind in d["edges"]:
        adj.setdefault(a, set()).add((c, kind == "pass"))
        adj.setdefault(c, set()).add((a, kind == "pass"))
    shut = _shut(game, power, units, leaders)

    def ok_space(sid):
        if not b.in_play(sid) or shut(sid):
            return False
        if not (_friendly(game, power, E.holder(game.game_variables, b.controller(sid))) or italy_allied(game, power, sid)):
            return False
        return all(_friendly(game, power, p) for p in units_at.get(sid, set()) if p and p != "independent") \
            and ("independent" not in units_at.get(sid, set()) or italy_allied(game, power, sid))

    sea_open = lambda z: ignore_fleets or _sea_open(game, power, z, ms)

    def zones_from(z0):
        """The Sea Zones a crossing may end in, from z0: z0, and with med_chain the Mediterranean ones beyond."""
        out, todo = {z0}, [z0]
        while med_chain and todo:
            z = todo.pop()
            for y in MED:
                if y not in out and z in MED and C.sea_link(z, y) and sea_open(y):
                    out.add(y)
                    todo.append(y)
        return out

    out = {}
    start = (origin, False, 0)
    seen = {start}
    dq = deque([start])
    while dq:
        s, used, pz = dq.popleft()
        nxt = [(t, used, pz + (1 if is_pass else 0)) for t, is_pass in adj.get(s, ()) if pz + (1 if is_pass else 0) <= passes]
        if not used and (n_units <= 5 or big_by_sea) and _port_open(game, s, power):
            for z0 in (d["spaces"].get(s) or {}).get("ports") or []:
                if not sea_open(z0):
                    continue
                for z in zones_from(z0):
                    for sid, sp_ in d["spaces"].items():
                        if sid != s and z in (sp_.get("ports") or []) and _port_open(game, sid, power):
                            nxt.append((sid, True, pz))
        for t, u, p_ in nxt:
            if (t, u, p_) in seen or not ok_space(t):
                continue
            seen.add((t, u, p_))
            if t != origin:
                prev = out.get(t)
                out[t] = "land" if (prev == "land" or not u) else "sea"
            dq.append((t, u, p_))
    out.pop(origin, None)
    return out


def _barred_dest(game, amounts: dict, dest: str) -> None:
    """9.4, 20.1: the spaces some powers' units may not enter (engagement.barred)."""
    from . import engagement as E
    for c in amounts:
        why = E.barred(game.game_variables or {}, c.split("|")[0], dest)
        if why:
            raise ValueError(why)


def event_formations(game, powers) -> list:
    """For an event's form: [{power, origin, classes, leaders}] at the powers' home keys."""
    ms = _ms(game)
    out = []
    for pw in powers:
        for k in home_keys_with_troops(game, pw, st={}):
            out.append({"power": pw, "origin": k, "classes": _classes_at(game, pw, k, ms, {}),
                        "leaders": _leaders_at(game, pw, k, ms, {})})
    return out


def event_move(game, power: str, origin: str, units: dict, leaders: list, dest: str, rolled: bool = False, **privileges) -> dict:
    """Move a single-leader formation from a home key of power to dest (on game.game_variables,
    in place). Raises ValueError. Returns the report. rolled: the formation, checked before, is what
    the Plague left of it (13.1): it goes on as it is, as many as the counters allow (5.3)."""
    d = _d()
    nm = lambda s: (d["spaces"].get(s) or {}).get("name", s)
    if origin not in home_keys_with_troops(game, power, st={}):
        raise ValueError(f"{NAMES.get(power, power)}: start from one of its home keys with troops")
    if rolled:
        return _event_go(game, power, origin, dict(units or {}), list(leaders or []), dest,
                         event_destinations(game, power, origin, sum((units or {}).values()), **privileges).get(dest) == "sea", True)
    ms = [dict(m) for m in (game.game_variables.get("tm_markers") or []) if isinstance(m, dict)]
    classes = {r["cls"]: r for r in _classes_at(game, power, origin, ms, {})}
    amounts = {c: int(n) for c, n in (units or {}).items() if int(n or 0) > 0}
    for c, n in amounts.items():
        if c not in classes or n > classes[c]["avail"] or n not in classes[c]["options"]:
            raise ValueError(f"Those units are not in {nm(origin)} (or the pool has no counters for that split)")
    lids = [l for l in (leaders or []) if l in set(_leaders_at(game, power, origin, ms, {}))]
    if not amounts and not lids:
        raise ValueError("Pick the units and the leader that move")
    why = _own_problem(power, classes, amounts, lids)
    if why:
        raise ValueError(why)
    n = sum(v for c, v in amounts.items() if c.split("|")[1] != "art")
    cav = sum(v for c, v in amounts.items() if c.split("|")[1] == "cav")
    lim, bonus = single_leader_limit(lids, amounts, game.game_variables)
    if n > lim + (bonus if cav else 0):
        raise ValueError(f"Too many units, {n} (a single leader allows {lim}{' plus one cavalry' if bonus else ''})")
    if artillery_alone(amounts):
        raise ValueError(art_alone(amounts))
    _barred_dest(game, amounts, dest)
    why = entry_problem(game.game_variables, origin, dest, {c.split("|")[0] for c in amounts}, lids,
                        crown_of_aragon=bool(privileges.get("med_chain")))       # TM-007's own privilege
    if why:
        raise ValueError(f"{nm(dest)}: {why}")
    dests = event_destinations(game, power, origin, sum(amounts.values()), units={c.split("|")[0] for c in amounts}, leaders=lids, **privileges)
    if dest not in dests:
        raise ValueError(f"{nm(dest)} cannot be reached from {nm(origin)} by these rules")
    return _event_go(game, power, origin, amounts, lids, dest, dests.get(dest) == "sea")


def _event_go(game, power: str, origin: str, amounts: dict, lids: list, dest: str, by_sea: bool, fewer: bool = False) -> dict:
    from . import moves as mv
    d = _d()
    nm = lambda s: (d["spaces"].get(s) or {}).get("name", s)
    label = lambda c: mv.cls_label(c)
    ms = [dict(m) for m in (game.game_variables.get("tm_markers") or []) if isinstance(m, dict)]
    for cls, k in list(amounts.items()):
        tot = sum(int(m.get("v") or 1) for m in ms if m.get("kind") == "unit" and m.get("space") == origin and _cls(m) == cls)
        here = sum(int(m.get("v") or 1) for m in ms if m.get("kind") == "unit" and m.get("space") == dest and _cls(m) == cls)
        nxt = _split_to(ms, cls, origin, tot, k, dest, here)
        while nxt is None and fewer and k > 0:
            k = amounts[cls] = k - 1
            nxt = _split_to(ms, cls, origin, tot, k, dest, here)
        if nxt is None:
            raise ValueError(f"{label(cls)}: the pool has no counters for that split")
        ms = nxt
    for m in ms:
        if m.get("kind") == "leader" and m.get("id") in lids and m.get("space") == origin:
            m["space"] = dest
    n = sum(v for c, v in amounts.items() if c.split("|")[1] != "art")
    game.game_variables["tm_markers"] = ms
    return {"power": NAMES.get(power, power), "from": nm(origin), "to": nm(dest), "units": n,
            "detail": [f"{k} {label(cls)}" for cls, k in amounts.items() if k],
            "leaders": [(d["leaders"].get(l) or {}).get("name", l) for l in lids], "by_sea": by_sea}


# ── War Preparations (TM-097), the one card played in this segment ──────────
WAR_PREP = "TM-097"


def _regular_keys(game, player: str) -> list:
    """TM-097, "a single friendly-controlled key": those a power of this player controls (the regular is of
    that power) and those of its allies (2.2), with a regular of the first of the player's powers that is a
    friend there and may enter."""
    from . import engagement as E, events as EV
    d = _d()
    b = de._TmBoard(game, game.current_turn or 1)
    out = []
    for sid, sp in d["spaces"].items():
        if not (_is_key(sid, sp) or de._tm_is_key(sid, game.game_variables or {})) or not b.in_play(sid):      # Tui (20.4)
            continue
        c = b.controller(sid)
        pw = ("castile" if c == "spain" else c) if _player_of(c) == player else next(
            (q for q in deploy_powers(game, player) if q != "papacy" and _friendly(game, q, E.holder(game.game_variables or {}, c))
             and not E.barred(game.game_variables or {}, q, sid)), None)
        if not pw:
            continue
        if f"{pw}.inf.1" in d["catalog"] and EV.calm(game.game_variables or {}, [sid], pw):      # 17: no Unrest nor Plague
            out.append((sid, pw))
    return sorted(out, key=lambda x: (d["spaces"][x[0]].get("name") or x[0]))


# ── Naval Escort: what may go where ─────────────────────────────────────────

def explored_oceans(game, player: str) -> list:
    pw = EXPLORER[player]
    return sorted({m.get("space") for m in _ms(game) if m.get("kind") == "control" and m.get("power") == pw
                   and str(m.get("space") or "").startswith("ocean_")})


def _may_escort(gv, turn, m: dict) -> bool:
    """16.1, 2.4: a squadron that leaves no naval leader alone, nor Seville without Jerez."""
    from . import movecheck as C, naval as N
    return not N.left_alone(gv, turn, m["space"], {N._ns(m): 1}) and C.river_open(gv, turn, m["space"], [N._ns(m)])


def squadron_kinds(gv, sid: str, powers) -> list:
    """[(kind, class)] of these powers' squadrons in a place: "own", or the counter of one on loan (9.2) or
    captured (TM-049), which is not the same piece: it goes back to its owner in the Winter (18.4)."""
    cs = {_cls(m) for m in (gv or {}).get("tm_markers") or [] if isinstance(m, dict) and _is_squadron(m)
          and m.get("space") == sid and _upower(m) in powers}
    return sorted(((_lent_ct(c) or "own", c) for c in cs), key=lambda x: (x[0] != "own", x))


def of_kind(m: dict, kind: Optional[str]) -> bool:
    return not kind or (_lent_ct(_cls(m) or "") or "own") == kind


def naval_options(game, player: str) -> dict:
    d = _d()
    b = de._TmBoard(game, game.current_turn or 1)
    ms = _ms(game)
    oceans = explored_oceans(game, player)
    if not oceans:
        return {"oceans": [], "out": [], "back": [], "ports": []}
    powers = NAV_POWERS[player]
    homeports = [sid for sid, sp in d["spaces"].items() if sp.get("ports")
                 and set(b.homes(sid)) & (set(powers) | ({"castile", "aragon"} if "spain" in powers else set()))
                 and _player_of(b.controller(sid)) == player and _port_open(game, sid, powers[0])]
    sq = [m for m in ms if _is_squadron(m) and _upower(m) in powers]
    out = sorted({m["space"] for m in sq if m.get("space") in homeports and _may_escort(b.gv, b.turn, m)})
    back = sorted({m["space"] for m in sq if str(m.get("space") or "").startswith("ocean_")})
    return {"oceans": oceans, "out": out, "back": back, "ports": homeports}


# ── state ───────────────────────────────────────────────────────────────────

def start(port: Port, uid=None, uname="system"):
    """Called when the Headlines end."""
    if port.game_type != "tm":
        return
    st = {"turn": port.current_turn or 1, "stage": "naval", "idx": 0,
          "order": [f for f in ORDER if port.has_player(f)], "done": {}}
    _save(port, st)
    port.log(uid, uname, "tm_spring_started", {"turn": st["turn"]})
    _advance(port, st, uid, uname)


def state(game) -> Optional[dict]:
    st = (game.game_variables or {}).get("tm_spring")
    if isinstance(st, dict) and st.get("turn") == (game.current_turn or 1):
        return st
    return None


def active(game) -> bool:
    st = state(game)
    return bool(st and st.get("stage") != "done")


def _save(port: Port, st):
    gv = dict(port.game_variables or {})
    gv["tm_spring"] = st
    port.save_gv(gv)


def _pending(game, st, player):
    if st["stage"] == "naval":
        o = naval_options(game, player)
        return [] if (not o["oceans"] or not (o["out"] or o["back"]) or st["done"].get(f"naval:{player}")) else ["naval"]
    if st["stage"] == "troops":
        todo = [p for p in deploy_powers(game, player) if not st["done"].get(f"troops:{p}")]
        # TM-097 is played "during the Spring Deployment Phase", with no troops needed before it: without
        # any, the player is asked all the same, card in hand or not (stopping only at its holder would tell)
        return [p for p in todo if home_keys_with_troops(game, p, st)] or (todo if _regular_keys(game, player) else [])
    return []


def _advance(port: Port, st, uid, uname):
    turn = st["turn"]
    while st["stage"] in ("naval", "troops"):
        while st["idx"] < len(st["order"]) and not _pending(port, st, st["order"][st["idx"]]):
            st["idx"] += 1
        if st["idx"] < len(st["order"]):
            break
        if st["stage"] == "naval":
            st["stage"], st["idx"] = "troops", 0
            data = {"turn": turn}
            if not any(k.startswith("naval:") for k in st["done"]):
                # nobody could move: say why, so the journal does not seem to skip the segment
                # (on Turn 1 of 1470 nobody has explored an Ocean Zone; Scenario Book, example of play)
                data["naval_skipped"] = ("no power has explored an Ocean Zone yet"
                                         if not any(explored_oceans(port, p) for p in st["order"])
                                         else "no squadron in a home port or an Ocean Zone could move")
            port.log(uid, uname, "tm_spring_troops", data)
        else:
            st["stage"] = "done"
            port.log(uid, uname, "tm_spring_done", {"turn": turn})
    _save(port, st)


def _current(st):
    return st["order"][st["idx"]] if st.get("stage") in ("naval", "troops") and st["idx"] < len(st["order"]) else None


def check_naval(game, player: str, frm: Optional[str], to: Optional[str]) -> dict:
    """One squadron from a home port to an Ocean Zone explored, or back; ValueError if it may not. frm:
    the place, and "|" and which of the two kinds there (squadron_kinds)."""
    o = naval_options(game, player)
    frm, _, kind = str(frm or "").partition("|")
    if kind and kind not in [k for k, _c in squadron_kinds(game.game_variables, frm, NAV_POWERS[player])]:
        raise ValueError("No such squadron of yours there")
    if frm in o["out"]:
        if to not in o["oceans"]:
            raise ValueError("Send it to an Ocean Zone you have explored")
    elif frm in o["back"]:
        if to not in o["ports"]:
            raise ValueError("Bring it back to one of your home ports")
    else:
        raise ValueError("No squadron of yours there")
    return o


def naval_move(port: Port, player: str, frm: Optional[str], to: Optional[str], uid=None, uname="") -> dict:
    game = port
    st = state(game)
    if not st or st["stage"] != "naval" or _current(st) != player:
        raise ValueError("Not your Naval Escort now")
    d = _d()
    lost = None
    if frm:
        from . import plague as PL
        o = check_naval(game, player, frm, to)
        frm, _, kind = frm.partition("|")
        gv = dict(game.game_variables or {})
        ms = [m for m in (gv.get("tm_markers") or []) if isinstance(m, dict)]
        m = next(m for m in ms if _is_squadron(m) and m.get("space") == frm and _upower(m) in NAV_POWERS[player]
                 and of_kind(m, kind) and (frm in o["back"] or _may_escort(gv, st["turn"], m)))
        nm = lambda s: (d["spaces"].get(s) or {}).get("name") or s.replace("ocean_", "Ocean Zone ")
        if PL.here(gv, frm):                     # 13.1: a die for the unit that leaves
            lost = PL.roll([{"cls": _cls(m), "n": 1}], port.die)
            port.log(uid, uname, "tm_plague_leave", dict(lost, place=nm(frm), player=player))
        gone = bool(lost and lost["hits"])
        if int(m.get("v") or 1) > 1:
            m["v"] = int(m["v"]) - 1
            ms.append(dict(m, v=1, space=PL.TURN_TRACK if gone else to))       # 17.3, as plague.eliminate
        else:
            m["space"] = PL.TURN_TRACK if gone else to
        gv["tm_markers"] = ms
        port.save_gv(gv)
        if not gone:
            port.log(uid, uname, "tm_naval_escort", {"faction": player, "from": nm(frm), "to": nm(to)})
    else:
        port.log(uid, uname, "tm_naval_escort", {"faction": player, "skip": True})
    st = state(game)
    st["done"][f"naval:{player}"] = True
    _advance(port, st, uid, uname)
    return st


def play_war_preparations(port: Port, player: str, power: str, key: str, uid=None, uname="") -> dict:
    """TM-097 in the Spring Deployment: first 1 regular on a friendly key, then
    the chosen power's deployment may cross passes, take more than five units
    by sea and cross a Sea Zone with other powers' fleets. Then a card drawn."""
    game = port
    st = state(game)
    if not st or st["stage"] != "troops" or _current(st) != player:
        raise ValueError("Not your Spring Deployment now")
    if st.get("wp_power"):
        raise ValueError("War Preparations is already in play this Spring")
    if power not in deploy_powers(game, player) or st["done"].get(f"troops:{power}"):
        raise ValueError("Pick one of your powers that has not deployed yet")
    wp = port.war_prep_card(player)
    if not wp:
        raise ValueError("You do not hold War Preparations")
    keys = dict(_regular_keys(game, player))
    if key not in keys and keys:                     # no key free of Unrest and Plague: the rest of the card goes on
        raise ValueError("Pick a friendly key for the regular, free of Unrest and Plague")
    d = _d()
    gv = dict(game.game_variables or {})
    ms = [dict(m) for m in (gv.get("tm_markers") or []) if isinstance(m, dict)]
    nxt = None
    if keys:
        c = f"{keys[key]}|inf|R"
        here = sum(int(m.get("v") or 1) for m in ms if m.get("kind") == "unit" and m.get("space") == key and _cls(m) == c)
        nxt = _remake(ms, c, [(key, here + 1)])
    added = None
    if nxt is not None:
        ms = nxt
        added = (d["spaces"].get(key) or {}).get("name", key)
    gv["tm_markers"] = ms
    st = dict(st)
    st["wp_power"] = power
    gv["tm_spring"] = st
    port.save_gv(gv)
    port.play_out(wp)
    try:
        drew = port.draw_main(player, uid, uname)
    except ValueError:
        drew = False
    port.log(uid, uname, "tm_war_preparations", {
        "faction": player, "power": NAMES.get(power, power), "regular": added, "drew": drew,
        **({} if keys else {"no_key": True})}, card_instance_id=wp)
    return state(game)


def _check_plan(game, st, player: str, plan: dict, ms: list) -> dict:
    """Validate one deployment against the board as it stood before any of
    this player's deployments. Returns what to execute."""
    d = _d()
    nm = lambda s: (d["spaces"].get(s) or {}).get("name", s)
    power, origin, dest = plan.get("power"), plan.get("origin"), plan.get("dest")
    if origin not in home_keys_with_troops(game, power, st):
        raise ValueError(f"{NAMES.get(power, power)}: start from one of its home keys with troops")
    classes = {r["cls"]: r for r in _classes_at(game, power, origin, ms, st)}
    amounts = {c: int(n) for c, n in (plan.get("units") or {}).items() if int(n or 0) > 0}
    for c, n in amounts.items():
        if c not in classes or n > classes[c]["avail"]:
            raise ValueError(f"{NAMES.get(power, power)}: those units are not in {nm(origin)}")
        if n not in classes[c]["options"]:
            raise ValueError(f"{classes[c]['label']}: the pool has no counters to send {n} of {classes[c]['total']}; "
                             f"possible: {', '.join(map(str, classes[c]['options']))}")
    allowed = set(_leaders_at(game, power, origin, ms, st))
    lids = list(plan.get("leaders") or [])
    for l in lids:
        if l not in allowed:
            raise ValueError(f"{NAMES.get(power, power)}: {(d['leaders'].get(l) or {}).get('name', l)} may not go with this deployment from {nm(origin)}")
    if not amounts and not lids:
        raise ValueError(f"{NAMES.get(power, power)}: pick the units and leaders that move, or no deployment")
    why = _own_problem(power, classes, amounts, lids)
    if why:
        raise ValueError(why if "both powers" in why else f"{NAMES.get(power, power)}: {why}")
    n = sum(v for c, v in amounts.items() if c.split("|")[1] != "art")
    cav = sum(v for c, v in amounts.items() if c.split("|")[1] == "cav")
    lim, bonus = formation_limit([{"id": l} for l in lids], amounts, game.game_variables)
    if n > lim + (bonus if cav else 0):
        raise ValueError(f"{NAMES.get(power, power)}: too many units, {n} (the leaders allow {lim}{' plus one cavalry' if bonus else ''})")
    wp_on = st.get("wp_power") == power
    if artillery_alone(amounts):
        raise ValueError(f"{NAMES.get(power, power)}: {art_alone(amounts)}")
    _barred_dest(game, amounts, dest)
    why = entry_problem(game.game_variables, origin, dest, {c.split("|")[0] for c in amounts}, lids)
    if why:
        raise ValueError(f"{NAMES.get(power, power)}, {nm(dest)}: {why}")
    dests = destinations(game, power, origin, sum(amounts.values()), warprep=wp_on, units={c.split("|")[0] for c in amounts}, leaders=lids)
    if dest not in dests:
        raise ValueError(f"{NAMES.get(power, power)}: {nm(dest)} cannot be reached from {nm(origin)}")
    return {"power": power, "origin": origin, "dest": dest, "amounts": amounts, "lids": lids, "n": n,
            "classes": classes, "wp": wp_on, "by_sea": dests.get(dest) == "sea"}


def check_deployments(game, st, player: str, plans: list) -> tuple:
    """The player's deployments, one answer for each power still to deploy, all against the board
    as it is; ValueError if they may not be made. (the powers, their answers, what to execute)."""
    todo = [p for p in deploy_powers(game, player) if not st["done"].get(f"troops:{p}")]
    by_power = {p.get("power"): p for p in plans or []}
    if set(by_power) != set(todo):
        raise ValueError("Give one answer for each of your powers: " + ", ".join(NAMES.get(p, p) for p in todo))
    nm = lambda s: (_d()["spaces"].get(s) or {}).get("name", s)
    ms0 = [dict(m) for m in _ms(game)]
    checked = [_check_plan(game, st, player, by_power[p], ms0) for p in todo if not by_power[p].get("skip")]
    # the same counters or leaders may not leave twice
    use = {}
    for c in checked:
        for cls, k in c["amounts"].items():
            key = (c["origin"], cls)
            use[key] = use.get(key, 0) + k
            if use[key] > c["classes"][cls]["avail"]:
                raise ValueError(f"{c['classes'][cls]['label']} in {nm(c['origin'])}: more sent than there are")
    lids_all = [l for c in checked for l in c["lids"]]
    if len(lids_all) != len(set(lids_all)):
        raise ValueError("A leader can lead only one deployment")
    return todo, by_power, checked


def deploy_all(port: Port, player: str, plans: list, uid=None, uname="") -> dict:
    """The player's deployments, one per power still to deploy, given together
    and run together (10: they are simultaneous). Each plan: {power, origin,
    units, leaders, dest} or {power, skip: True}. All are checked against the
    board as it was, so troops arriving with one never leave with the other,
    while those already at a key may still leave from it."""
    game = port
    st = state(game)
    if not st or st["stage"] != "troops" or _current(st) != player:
        raise ValueError("Not your Spring Deployment now")
    if st.get("plague"):
        raise ValueError("First say which units were lost to the Plague (13.1)")
    todo, by_power, checked = check_deployments(game, st, player, plans)
    nm = _space_name
    gv = game.game_variables or {}
    from . import plague as PL
    rolls = {}
    for c in checked:
        if PL.here(gv, c["origin"]):             # 13.1: "in either the Spring or Action Phases"
            picks = [{"cls": cls, "n": k} for cls, k in c["amounts"].items()] \
                + [{"item": {"kind": "leader", "id": l}} for l in c["lids"]]
            r = PL.roll(picks, port.die)
            port.log(uid, uname, "tm_plague_leave", dict(r, place=nm(c["origin"]), player=player))
            rolls[c["power"]] = {"origin": c["origin"], "picks": picks, "hits": r["hits"], "leaders_out": r["leaders_out"],
                                 "losses": PL.auto_losses(picks, r["hits"]), "auto": True}
    if any(r["losses"] is None for r in rolls.values()):       # its player says which: plague_losses
        st = dict(st, plague={"plans": [by_power[p] for p in todo], "rolls": rolls})
        _save(port, st)
        return st
    return _carry_out(port, player, todo, checked, rolls, uid, uname)


def plague_losses(port: Port, player: str, losses: dict, uid=None, uname="") -> dict:
    """13.1: "the moving player may then decide which ones to lose": {power: [{cls, n}]},
    then the deployments already declared go on with the units left."""
    from . import engagement as E, plague as PL
    st = state(port)
    pend = (st or {}).get("plague")
    if not pend or _current(st) != player:
        raise ValueError("No deployment of yours is waiting for Plague losses")
    rolls = {p: dict(r) for p, r in pend["rolls"].items()}
    for p, r in rolls.items():
        if r["losses"] is not None:
            continue
        r["picks"] = (PL.refit(port.game_variables or {}, {"from": r["origin"], "picks": r["picks"]}) or {"picks": []})["picks"]
        mine: Dict[str, int] = {}
        for x in (losses or {}).get(p) or []:
            mine[x.get("cls")] = mine.get(x.get("cls"), 0) + int(x.get("n") or 0)
        r["losses"], r["auto"] = [{"cls": c, "n": n} for c, n in mine.items() if n], False
        try:
            PL.check_losses(r["picks"], r["losses"], r["hits"])
        except E.Refused as e:
            raise ValueError(f"{NAMES.get(p, p)}: {e}")
    ms = [dict(m) for m in _ms(port)]
    checked = []
    for x in [x for x in pend["plans"] if not x.get("skip")]:
        try:
            checked.append(_check_plan(port, st, player, x, ms))
        except ValueError:                       # no longer possible (the map has changed): its losses, and the rest stay
            pass
    return _carry_out(port, player, [x["power"] for x in pend["plans"]], checked, rolls, uid, uname)


def _carry_out(port: Port, player: str, todo: list, checked: list, rolls: dict, uid, uname) -> dict:
    """The deployments checked, all together; rolls: what the Plague took of those that leave it."""
    game = port
    from . import engagement as E, plague as PL
    d = _d()
    nm = lambda s: (d["spaces"].get(s) or {}).get("name", s)
    gv = dict(game.game_variables or {})
    for p, r in rolls.items():
        if r["losses"] or r["leaders_out"]:
            port.log(uid, uname, "tm_plague_losses", {
                "place": nm(r["origin"]), "player": player, "leaders": r["leaders_out"], "auto": r["auto"],
                "lost": E.describe(gv, r["origin"], r["losses"]) if r["losses"] else None,
                "extra": E.short_note(E.extra_losses(gv, r["origin"], r["losses"]))})
        gv, left, _extra = PL.apply(gv, r["origin"], r["picks"], r["losses"], r["leaders_out"])
        c = next((c for c in checked if c["power"] == p), None)
        if c is None:
            continue
        c["amounts"] = {x["cls"]: x["n"] for x in left if x.get("cls")}
        c["lids"] = PL.leaders_of(left)
        c["n"] = sum(v for cls, v in c["amounts"].items() if cls.split("|")[1] != "art")
    ms = [dict(m) for m in (gv.get("tm_markers") or []) if isinstance(m, dict)]
    for c in checked:
        for cls, k in list(c["amounts"].items()):
            tot = sum(int(m.get("v") or 1) for m in ms if m.get("kind") == "unit" and m.get("space") == c["origin"] and _cls(m) == cls)
            here = sum(int(m.get("v") or 1) for m in ms if m.get("kind") == "unit" and m.get("space") == c["dest"] and _cls(m) == cls)
            nxt = _split_to(ms, cls, c["origin"], tot, k, c["dest"], here)
            while nxt is None and rolls and k > 0:      # after the dice: as many as the counters allow (5.3)
                k = c["amounts"][cls] = k - 1
                nxt = _split_to(ms, cls, c["origin"], tot, k, c["dest"], here)
            if nxt is None:
                raise ValueError(f"{c['classes'][cls]['label']}: the pool has no counters for that split")
            ms = nxt
        for m in ms:
            if m.get("kind") == "leader" and m.get("id") in c["lids"] and m.get("space") == c["origin"]:
                m["space"] = c["dest"]
    gv["tm_markers"] = ms
    port.save_gv(gv)
    for p in todo:
        c = next((x for x in checked if x["power"] == p), None)
        if c and p in rolls and not any(c["amounts"].values()) and not c["lids"]:
            continue                             # nobody left to move: the Plague's entries say it
        if c:
            port.log(uid, uname, "tm_spring_deploy", {
                "war_preparations": c["wp"], "faction": player, "power": NAMES.get(p, p),
                "from": nm(c["origin"]), "to": nm(c["dest"]), "units": c["n"],
                "detail": [f"{k} {c['classes'][cls]['label']}" for cls, k in c["amounts"].items() if k],
                "leaders": [(d["leaders"].get(l) or {}).get("name", l) for l in c["lids"]], "by_sea": c["by_sea"]})
        else:
            port.log(uid, uname, "tm_spring_deploy", {"faction": player, "power": NAMES.get(p, p), "skip": True})
    st = dict(state(game))
    st.pop("plague", None)
    st["done"] = dict(st.get("done") or {})
    for p in todo:
        st["done"][f"troops:{p}"] = True
    _advance(port, st, uid, uname)
    return st


def _formation_candidates(game, power, origin) -> list:
    ms = _ms(game)
    return [m for m in ms if m.get("space") == origin and (
        (m.get("kind") == "leader" and _upower(m) == power)
        or (_is_land_unit(m) and (formation_as(game.game_variables, _upower(m)) == power or (_upower(m) in dip.MINORS and _player_of(major_of(game.game_variables, _upower(m))) == _player_of(power)))))]


def skip_all(port: Port, uid=None, uname="") -> dict:
    st = state(port) or {"turn": port.current_turn or 1, "order": [], "idx": 0, "done": {}}
    st["stage"] = "done"
    st.pop("plague", None)
    _save(port, st)
    port.log(uid, uname, "tm_spring_done", {"turn": st["turn"], "by_hand": True})
    return st


def ahead_parts(game, me: str) -> list:
    """The parts of the Spring the player may decide before his turn of each comes (tm_plans)."""
    st = state(game)
    if not st or st["stage"] not in ("naval", "troops") or me not in st["order"]:
        return []
    later = st["order"].index(me) > st["idx"]             # his turn of the stage under way is still to come
    out = ["naval"] if st["stage"] == "naval" and later and _pending(game, st, me) else []
    if (st["stage"] == "naval" or later) and _pending(game, dict(st, stage="troops"), me):
        out.append("troops")
    return out


def ahead(game, me: str) -> dict:
    """{"naval": .., "troops": ..}, those parts in the same shape as view gives them in his turn."""
    st = state(game)
    return {k: _naval_rows(game, me) if k == "naval" else _troop_rows(game, st, me) for k in ahead_parts(game, me)}


def _space_name(s: str) -> str:
    return (_d()["spaces"].get(s) or {}).get("name") or s.replace("ocean_", "Ocean Zone ")


def _naval_rows(game, me: str) -> dict:
    from . import moves as mv
    rows = {k: [{"id": s, "name": _space_name(s)} for s in v] for k, v in naval_options(game, me).items()}
    for k in ("out", "back"):                         # one's own squadron and one on loan in a place: the player says which
        kinds = {x["id"]: squadron_kinds(game.game_variables, x["id"], NAV_POWERS[me]) for x in rows[k]}
        rows[k] = [y for x in rows[k] for y in ([x] if len(kinds[x["id"]]) < 2 else [
            {"id": f"{x['id']}|{q}", "name": f"{x['name']}, {mv.cls_label(c)}"} for q, c in kinds[x["id"]]])]
    return rows


def _troop_rows(game, st, me: str) -> list:
    """For each of the player's powers still to deploy: its keys, what is in them, where it may go."""
    d, nm = _d(), _space_name
    rows = []
    ms = _ms(game)
    for p in [p for p in deploy_powers(game, me) if not st["done"].get(f"troops:{p}")]:
        wp_on = st.get("wp_power") == p
        keys = []
        for k in home_keys_with_troops(game, p, st):
            classes = _classes_at(game, p, k, ms, st)
            leaders = [{"id": l, "label": f"{(d['leaders'].get(l) or {}).get('name', l)} (command {(d['leaders'].get(l) or {}).get('command')})"
                        + (" · commands both powers" if _both(p, l) else ""),
                        **({"needs_multi": True} if (d["leaders"].get(l) or {}).get("power") == COMPANION.get(p) and not _both(p, l) else {}),
                        "command": (d["leaders"].get(l) or {}).get("command")}
                       for l in _leaders_at(game, p, k, ms, st)]
            dests = destinations(game, p, k, 1, warprep=wp_on, units=())
            dests5 = dests if wp_on else destinations(game, p, k, 6, units=())
            only = {}                                  # 9.4, 20.1: where the units with spaces barred to them may go
            for pw in sorted({c["cls"].split("|")[0] for c in classes}):
                may = set(destinations(game, p, k, 1, warprep=wp_on, units={pw}))
                if may != set(dests):
                    only[pw] = sorted(may)
            led = {}                                   # 20.8, 20.1: and where these leaders may
            for x in leaders:
                may = set(destinations(game, p, k, 1, warprep=wp_on, units=(), leaders=[x["id"]]))
                if may != set(dests):
                    led[x["id"]] = sorted(may)
            # what the form begins with: no more than all the leaders it begins with allow (5.1)
            whole = {c["cls"]: c["avail"] for c in classes if not c["needs_multi"]}
            going = [x for x in leaders if not x.get("needs_multi")]
            start = within_limit(game.game_variables, whole, going, {c["cls"]: c["options"] for c in classes})
            keys.append({"id": k, "name": nm(k), "classes": classes, "leaders": leaders, "start": start,
                         **({"limit": formation_limit(going, start, game.game_variables)[0]} if start != whole else {}),
                         **({"dests_of": only} if only else {}), **({"dests_led": led} if led else {}),
                         "plague": any(m.get("kind") == "status" and m.get("type") == "plague" and m.get("space") == k for m in ms),
                         "dests": [{"id": s2, "name": nm(s2), "sea": how == "sea"} for s2, how in sorted(dests.items(), key=lambda x: nm(x[0]))],
                         "land_only": sorted(dests5)})
        keys.sort(key=lambda k: (not k["dests"], k["name"]))     # keys with somewhere to go first
        rows.append({"power": p, "name": NAMES.get(p, p), "keys": keys, "war_prep": wp_on})
    return rows


def view(port: Port, me: Optional[str]) -> Optional[dict]:
    game = port
    st = state(game)
    if not st:
        return None
    d = _d()
    nm = lambda s: (d["spaces"].get(s) or {}).get("name") or s.replace("ocean_", "Ocean Zone ")
    cur = _current(st)
    out = {"turn": st["turn"], "stage": st["stage"], "order": st["order"], "current": cur,
           "done": st["done"], "names": NAMES}
    if me and me == cur and st["stage"] == "naval":
        out["naval"] = _naval_rows(game, me)
    if me and me == cur and st["stage"] == "troops" and st.get("plague"):
        from . import moves as mv
        from . import engagement as E
        out["plague"] = [{"power": p, "name": NAMES.get(p, p), "place": nm(r["origin"]), "hits": r["hits"],
                          **E.dear_losses(game.game_variables or {}, r["origin"], r["picks"], r["hits"]),
                          "units": [{"cls": x["cls"], "n": x["n"], "label": mv.cls_label(x["cls"])} for x in r["picks"] if x.get("cls")]}
                         for p, r in st["plague"]["rolls"].items() if r["losses"] is None]
    elif me and me == cur and st["stage"] == "troops":
        todo = [p for p in deploy_powers(game, me) if not st["done"].get(f"troops:{p}")]
        if not st.get("wp_power") and port.war_prep_card(me) is not None:
            out["war_prep"] = {"keys": [{"id": k, "name": nm(k), "power": NAMES.get(pw, pw)} for k, pw in _regular_keys(game, me)],
                               "powers": [{"id": p, "name": NAMES.get(p, p)} for p in todo]}
        out["troops"] = _troop_rows(game, st, me)
    if me and st["stage"] != "done":
        more = ahead(game, me)
        if more:
            out["ahead"] = more
    return out

"""TM: the action menu of an impulse (11.1), on the server.

When a player has CP to spend in his impulse, the page lists every action of the
Player Cards with its cost and, for those the server carries out, the legal
choices; each one done is carried out and its CP spent (games/tm/impulses.py),
one at a time, until the impulse has none left. An action costing more than what
is left is refused here (the older "Spend CP on..." note and the map's own tools
stay in warn mode).

Carried out here (rules 12 and 17 of the printed rulebook):
  recruit regular (2), militia (1), cavalry (3; the Nasrids 2), siege artillery
  (3; Aragon and France) in a home space of the power, under the player's
  control, with no enemy unit, unrest or Plague; or on a Foreign War card the
  power fights (20.9; first there while under the card's minimum, never above
  its maximum, where CASTLE knows them); Castile's militia on the War in
  Brittany card (20.9: two an impulse, never more than the Bretons); an allied
  minor's regulars in its home spaces (21.3); the Papal regulars under Threat
  to Rome (21.7); each unit made from the force pool (17.1), stacks re-made;
  build a naval squadron (2) in such a home port; a corsair (1, the Muslim) in a
  North African or Nasrid home port; none of them for a power that holds no home key
  (22.1); after the Nasrid surrender, Morisco militia and the Nasrid corsair with a
  resource's CP (20.1); a naval escort (1) in an Ocean Zone the player has
  explored; a Nao (2; from Turn 3, Portugal before: two a turn, three with
  School of Sagres) in the Built Naos box;
  build a fortress on the Main Map (3; a controlled simple home space, no enemy,
  no fortress, no unrest or Plague) or in a settlement of the player (2), with a
  Fortress marker left on the Player Card;
  control an unfortified space (1; 12.2: independent or enemy, with an LoC; a
  strategic space with the player's land units in it, a simple one with them in
  it or next to it and no enemy land unit next to it, passes not counting);
  remove unrest (1; 12.4: the same presence, no LoC needed);
  consolidate power (1, France: a noble house +1);
  improve North Sea Trade (2, France: one trade improvement marker in the North
  Sea Trade box, four a game; each +1 on the Winter North Sea trade roll once
  the Treaty of Etaples is signed; rules, France's Trade in the North Sea);
  buy diplomatic influence (21.5: one level on a minor's column, the cost printed
  on the level it moves into; not at level 6, not once the minor is resolved this
  turn, not after declaring war on it, not on a dissolved Naples);
  promote a marriage (19, Spain from Turn 3: 1 to 5 CP more of dowry for a living,
  unmarried child with a suitor free; the heir John takes his full +4 for 1 CP;
  not Isabella and Afonso under the Peace of Alcacovas, who marry at once).
Done with the map's own tools (their CP spent by the server already): moving a
formation, naval transport, assault, piracy, Fight Foreign War. Declaring war is
not an action of the impulse (9.4).
"""
import contextvars
import copy
import unicodedata
from typing import Dict, List, Optional, Set

from ... import deck_engine as de
from . import diplomacy as DIP
from . import engagement as E
from . import impulses as IMP
from . import moves as mv
from . import exploration as XPN


class Refused(Exception):
    pass


PNAME = {"muslim": "Muslim", "portugal": "Portugal", "spain": "Spain", "france": "France"}
LAND = {"reg": ("regular", "regular"), "mil": ("militia", "militia"), "cav": ("cavalry", "cavalry"), "art": ("artillery", "artillery")}
NAVAL_CTYPE = {"spain": "spain.ns", "portugal": "portugal.ns", "france": "france.ns", "north_africa": "north_africa.ns",
               "nasrid": "nasrid.ns", "catalonia": "catalonia.ns", "beltranejos": "beltranejos.ns"}


def _d():
    return de._tm_board_def()


def _ms(gv) -> list:
    return gv.setdefault("tm_markers", [])


def powers_of(gv, player: str) -> List[str]:
    out = list(DIP.powers_of(gv, player))
    if player == "spain":
        out = ["castile", "aragon"]
    if player == "portugal" and (not gv.get("beltranejos_surrender") or IMP.resistance(gv)):      # 20.4: back with TM-107
        out.append("beltranejos")
    if player == "france":
        out.append("catalonia")
    return out


# A memo for one reading of the menu (menu() below): the menu asks the same questions
# of the same board hundreds of times (the home spaces of each build action, for each
# choice and each pool check: 0.3 s a menu, the slowest read of the page after each
# decision; the owner, 22 Dec 2026, "it takes long"). Only inside menu(), where the board
# is not changed; keyed by the board's identity, so a changed copy is never mistaken for it.
_MEMO: contextvars.ContextVar = contextvars.ContextVar("tm_actions_memo", default=None)


def _memo(key, make, keep=None):
    memo = _MEMO.get()
    if memo is None:
        return make()
    if key not in memo:
        memo[key] = make()
        memo.setdefault(None, []).append(keep)   # held, so no other board takes its id meanwhile
    return memo[key]


def _status(gv, sid, typ) -> bool:
    def make():
        return {(m.get("type"), m.get("space")) for m in _ms(gv) if m.get("kind") == "status"}
    if _MEMO.get() is None:
        return any(m.get("kind") == "status" and m.get("type") == typ and m.get("space") == sid for m in _ms(gv))
    return (typ, sid) in _memo(("status", id(gv)), make, gv)


def _enemy_in(gv, sid: str, player: str, powers=None) -> bool:
    """Enemy units in the space (17.2, 17.3): the enemies there of the power that builds (2.2), or of
    any of the player's when it is not said."""
    mine = powers_of(gv, player) if powers is None else [powers] if isinstance(powers, str) else powers
    for m in _ms(gv):
        if m.get("space") != sid or m.get("kind") not in ("unit", "leader"):
            continue
        q = E._power(m)
        if not q or E.power_player(gv, q) == player:           # an allied minor's units are his (21.3)
            continue
        if q in E.INDEPENDENT_POWERS or any(E.enemy(gv, p, q, sid) for p in mine):
            return True
    return False


def _land_units(gv, sid: str, player: str) -> int:
    return sum(E.n_units(f["units"]) for q, f in E.land_at(gv, sid).items() if E.power_player(gv, q) == player)


def _adjacent_powers(gv, sid: str, player: str) -> List[str]:
    """12.2 (b), 12.4: the player's powers with land units next to the space (passes not counting) and no
    enemy land unit next to it: an enemy is one of the active power's own (2.2), not of another power
    of the same player. 2.2: "Adjacent independent units do not prevent" it, being "neither friend
    nor enemy except for the special case of the Guanche"."""
    there = {(q, n) for n in E.neighbours(sid, passes=False) for q, f in E.land_at(gv, n).items() if f["units"]}
    mine = {q for q, _n in there if E.power_player(gv, q) == player}
    return sorted(q for q in mine if not any(r == "guanche" or E.enemy(gv, q, r, n) for r, n in there if r not in mine))


def _home_spaces(gv, turn, player, ports=False) -> List[tuple]:
    """(space, power) for the home spaces of the player's powers he controls, free of enemies, unrest and Plague."""
    return list(_memo(("homes", id(gv), turn, player, ports), lambda: _home_spaces0(gv, turn, player, ports), gv))


def _home_spaces0(gv, turn, player, ports=False) -> List[tuple]:
    b = E.board(gv, turn)
    pw = powers_of(gv, player)
    out = []
    ms = gv.get("tm_markers") or []
    gone = {q for q, k in (("catalonia", "catalans_surrender"), ("beltranejos", "beltranejos_surrender"),
                           ("nasrid", "nasrids_surrender")) if gv.get(k)}       # 22.1: no recruits after the surrender
    for s, sp in _d()["spaces"].items():
        if de._tm_nasrid_home(sp) and not gv.get("nasrids_surrender"):
            if any(m.get("kind") == "control" and m.get("space") == s and m.get("power") == "nasrid" for m in ms):
                continue                  # 20.1: a Nasrid marker, the home property is lost (no recruits)
        if b.player_of(b.controller(s)) != player or not b.in_play(s):      # 20.2: the Berber spaces from Turn 4
            continue
        # 2.4: a space split between two home powers is a home space for whichever of them holds it
        # (Zahara and Gibraltar, the Catalan and Beltranejo spaces; Algiers for North Africa after the Regency)
        c = b.controller(s)
        homes = [h for h in b.homes(s) if h in pw and (h not in gone or (
            h == c == "beltranejos" and s in ("tui", "sanabria") and IMP.resistance(gv)))]        # 20.4, after TM-107
        if not homes:
            continue
        home = c if c in homes else homes[0]
        if _enemy_in(gv, s, player, home) or _status(gv, s, "unrest") or _status(gv, s, "plague") \
                or ((player != "muslim" or home == "nasrid") and s in E.uprising_spaces(gv)):
            # the marker gives the Nasrid the space "but not the home space property" (20.1's example;
            # the owner's ruling of 26 Dec 2026), Zahara included
            continue
        if ports and not sp.get("ports"):
            continue
        out.append((s, home))
    return sorted(out, key=lambda x: mv.place_name(x[0]))


def _no_builds(gv, turn: int) -> Set[str]:
    """22.1 (2.1): the powers that hold none of their home keys, which "may not use an action to
    construct any units (land or naval) until they regain control of a home key" (France always
    has Paris). Not the Winter's militia (18.6) nor what an event gives."""
    def make():
        codes = de.tm_power_statuses(E.board(gv, turn), gv)
        return {p for p, cs in codes.items() if "no_home_keys" in cs or "temporary" in cs
                or p in ("nasrid", "catalonia") and "pending" in cs}
    return _memo(("nokeys", id(gv), turn), make, gv)


def _no_key_why(powers) -> str:
    who = " and ".join(sorted(mv.power_name(p) for p in powers))
    return f"{who}: no home key held, so no units may be built until one is regained (22.1)"


def _escort_builders(gv, turn: int, player: str) -> List[str]:
    """Whose squadron an escort is: Spain's crowns have one navy."""
    return {"spain": ["castile", "aragon"], "muslim": ["north_africa"]}.get(player, [player])


def _morisco_spaces(gv, turn: int, ports: bool = False) -> List[tuple]:
    """20.1, after the surrender: Morisco militia and the Nasrid corsair are added "to a
    Nasrid-controlled home key or a Nasrid non-key space with no control marker"."""
    if not gv.get("nasrids_surrender"):
        return []
    b = E.board(gv, turn)
    marked = {m.get("space") for m in _ms(gv) if m.get("kind") == "control"}
    return [(s, "morisco") for s, sp in _d()["spaces"].items()
            if "nasrid" in (sp.get("home"), sp.get("home2")) and b.controller(s) == "nasrid"
            and (sp.get("type") == "key" or s not in marked) and (sp.get("ports") or not ports)
            and not (_enemy_in(gv, s, "muslim", "morisco") or _status(gv, s, "unrest") or _status(gv, s, "plague"))]


def _corsair_ports(gv, turn: int) -> List[tuple]:
    """17.3: a corsair in any friendly home port, North African or Nasrid; after the
    surrender the Nasrid one is raised with the Moriscos (20.1, 22.1)."""
    return _home_spaces(gv, turn, "muslim", ports=True) + [(s, "nasrid") for s, _p in _morisco_spaces(gv, turn, ports=True)]


def _alhama(gv, turn, player) -> List[tuple]:
    """TM-100: after Andalusian Nobles Seize Alhama, Castile recruits militia (only)
    in Alhama as if it were a limited home space."""
    if player != "spain" or not gv.get("alhama_event"):
        return []
    b = E.board(gv, turn)
    if b.player_of(b.controller("alhama")) != "spain" or _enemy_in(gv, "alhama", player, "castile") \
            or _status(gv, "alhama", "unrest") or _status(gv, "alhama", "plague"):
        return []
    return [("alhama", "castile")]


def _by_name(o: dict) -> str:
    """Ávila among the A, not after the Z."""
    return "".join(c for c in unicodedata.normalize("NFD", o["label"]) if not unicodedata.combining(c)).lower()


def _opts(pairs, tag=None) -> list:
    return sorted(({"value": s, "label": mv.place_name(s) + (f" ({tag(p)})" if tag else "")} for s, p in pairs), key=_by_name)


# ── where else units are raised: Foreign War cards, allied minors, Threat to Rome ──

# 20.9: "a major power may never exceed the indicated limit of units on a Foreign
# War card" and, below the minimum, "the first units that player recruits must go
# to a Foreign War". The printed numbers are on the cards, not in the rulebook:
# (minimum, maximum) per card, None where CASTLE does not know it yet (then the
# limit is not enforced and the moderator corrects by hand).
FW_LIMITS: Dict[str, tuple] = {"war_burgundy": (6, 10), "war_brittany": (5, 8),      # the printed cards
                               "tribal_insurrection": (5, 9)}                         # (TM-016, TM-017, TM-024)
FW_CASTILE_PER_IMPULSE = 2
ITALY_ZONES = ("Italy", "Sardinia", "Corsica", "Sicily")     # Nice lies in the Italy zone of the map; Zara and Ragusa do not (2.1)


def _fw_units(gv, box: str, powers) -> int:
    return sum(E.n_units(f["units"]) for q, f in E.land_at(gv, box).items() if q in powers)


def _fw_active(gv, box: str) -> bool:
    from . import foreign_war as FW
    return FW.independents_left(gv, box) > 0


def _fw_boxes(gv, player: str) -> List[tuple]:
    """(box, power) of the Foreign War cards in progress the player's power fights (20.9),
    under the card's limit when it is known."""
    from . import foreign_war as FW
    out = []
    for box, w in FW.WARS.items():
        if w["power"] not in powers_of(gv, player) or not _fw_active(gv, box):
            continue
        top = (FW_LIMITS.get(box) or (None, None))[1]
        if top is not None and _fw_units(gv, box, [w["power"]]) >= top:
            continue
        out.append((box, w["power"]))
    return out


def _fw_short(gv, player: str) -> List[str]:
    """The wars the player's power must fill first: under the card's minimum (20.9)."""
    from . import foreign_war as FW
    out = []
    for box, w in FW.WARS.items():
        low = (FW_LIMITS.get(box) or (None, None))[0]
        if w["power"] in powers_of(gv, player) and _fw_active(gv, box) and low is not None \
                and _fw_units(gv, box, [w["power"]]) < low:
            out.append(box)
    return out


def _castile_brittany(gv, turn: int, player: str) -> List[tuple]:
    """20.9 Castile Intervention: up to two Castilian militia an impulse on the War in
    Brittany card while it is active, never more militia there than Bretons."""
    from . import foreign_war as FW
    box = "war_brittany"
    if player != "spain" or not _fw_active(gv, box):
        return []
    if _fw_units(gv, box, ["castile"]) + 1 > FW.independents_left(gv, box):
        return []
    if _castile_built_now(gv, turn) >= FW_CASTILE_PER_IMPULSE:
        return []
    return [(box, "castile")]


def _impulse_key(gv, turn: int):
    return [turn, IMP._last(gv.get("tm_impulse"), turn)]


def _castile_built_now(gv, turn: int) -> int:
    x = gv.get("tm_fw_castile") or {}
    return int(x.get("n") or 0) if x.get("at") == _impulse_key(gv, turn) else 0


def _minor_homes(gv, turn: int, player: str, ports: bool = False) -> List[tuple]:
    """(space, minor) for the home spaces (ports) of the minors allied to the player that
    the minor still holds, free of enemies, unrest and Plague (21.3: Raise Regular Troop
    and Build Naval Squadron for an allied minor, from its counter mix)."""
    from . import borgia as BG
    from . import minors as MN
    b = E.board(gv, turn)
    out = []
    for m in MN.MINORS:
        if m == "papacy":
            if BG.active(gv) or MN.papacy_ally(gv) != player:
                continue
        else:
            if m == "naples" and gv.get("naples_dissolved"):
                continue
            c = MN.minor_state(gv, m, _d()["powers"]).get("control")
            if not c or b.player_of(c) != player:
                continue
        out += _minor_spaces(gv, turn, player, m, ports)
    return out


def _minor_spaces(gv, turn: int, player: str, m: str, ports: bool, allied: bool = True) -> List[tuple]:
    b = E.board(gv, turn)
    out = []
    for s, sp in _d()["spaces"].items():
        c = b.controller(s)
        # the minor's own marker, or its ally's: an activated minor's spaces carry the ally's
        # control markers (minors.transfer_spaces), and stay its home spaces for 21.3
        if sp.get("home") != m or not (c == m or (allied and b.player_of(c) == player)):
            continue
        if ports and not sp.get("ports"):
            continue
        # the Papal units defend their home spaces with their ally's (the Papacy addendum, 8): his enemies too
        if _enemy_in(gv, s, player, [m, *powers_of(gv, player)] if m == "papacy" else m) \
                or _status(gv, s, "unrest") or _status(gv, s, "plague"):
            continue
        out.append((s, m))
    return out


def threat_to_rome(gv, turn: int) -> bool:
    """21.7: the Papacy inactive, Cesare Borgia not on the map, and a space of Italy,
    Sardinia, Corsica or Sicily occupied by Muslim land units or under Muslim control."""
    from . import borgia as BG
    from . import minors as MN
    if MN.papacy_ally(gv) in BG.CHRISTIAN or BG.active(gv):
        return False
    if any(m.get("kind") == "leader" and m.get("id") == "borgia" and m.get("space") in _d()["spaces"] for m in _ms(gv)):
        return False
    b = E.board(gv, turn)
    for s, sp in _d()["spaces"].items():
        if sp.get("zone") not in ITALY_ZONES:
            continue
        if b.player_of(b.controller(s)) == "muslim":
            return True
        if any(E.power_player(gv, q) == "muslim" and E.n_units(f["units"]) for q, f in E.land_at(gv, s).items()):
            return True
    return False


def _papal_threat(gv, turn: int, player: str) -> List[tuple]:
    """21.7 Threat to Rome: a Christian player recruits Papal regulars in the Papal home spaces."""
    if player not in ("spain", "france", "portugal") or not threat_to_rome(gv, turn):
        return []
    return _minor_spaces(gv, turn, player, "papacy", False, allied=False)


def _targets(gv, turn: int, player: str, action: str) -> List[tuple]:
    """(where, power) for a build action, without the powers that may build nothing (22.1)."""
    no = _no_builds(gv, turn)
    return [x for x in _targets0(gv, turn, player, action) if x[1] not in no]


def _targets0(gv, turn: int, player: str, action: str) -> List[tuple]:
    """The home spaces first, then the other places."""
    homes = _home_spaces(gv, turn, player)
    short = _fw_short(gv, player)
    if action in ("regular", "militia", "cavalry", "artillery") and short:
        # 20.9: "the first units that player recruits must go to a Foreign War"
        return [x for x in _fw_boxes(gv, player) if x[0] in short and (action != "artillery" or x[1] in ("aragon", "france"))]
    if action == "regular":
        return homes + _fw_boxes(gv, player) + _minor_homes(gv, turn, player) + _papal_threat(gv, turn, player)
    if action == "militia":
        return homes + _alhama(gv, turn, player) + _fw_boxes(gv, player) + _castile_brittany(gv, turn, player) \
            + (_morisco_spaces(gv, turn) if player == "muslim" else [])
    if action == "cavalry":
        return homes + _fw_boxes(gv, player)
    if action == "artillery":
        return [x for x in homes + _fw_boxes(gv, player) if x[1] in ("aragon", "france")]
    if action == "squadron":
        return _home_spaces(gv, turn, player, ports=True) + _minor_homes(gv, turn, player, ports=True)
    if action == "corsair":
        return _corsair_ports(gv, turn) if player == "muslim" else []
    return []


def _home_card_ok(gv, turn: int, player: str, action: str, pairs: List[tuple]) -> List[tuple]:
    """11.0: with a Home card's CP, only the units of its power are recruited."""
    st = gv.get("tm_impulse")
    return [(s, p) for s, p in pairs if not IMP.home_refusal(st, turn, player, action, [p])
            and not IMP.beltranejos_refusal(gv, turn, player, action, [p], IMP.ACTIONS[action][1])
            and not (_as_morisco(gv, p) and IMP.morisco_refusal(gv, turn, IMP.ACTIONS[action][1]))]


def _as_morisco(gv, power: str) -> bool:
    """The Morisco militia, and the Nasrid corsair after the surrender (20.1)."""
    return power == "morisco" or (power == "nasrid" and bool(gv.get("nasrids_surrender")))


def _target_power(gv, turn: int, player: str, action: str, choice: Optional[str]) -> Optional[str]:
    return next((p for s, p in _targets(gv, turn, player, action) if s == choice), None)


def _adjacent_presence(gv, sid: str, player: str) -> bool:
    """12.2 (b), 12.4: a power of the player's that may act from next door (_adjacent_powers)."""
    return bool(_adjacent_powers(gv, sid, player))


def control_powers(gv, turn: int, player: str, sid: str) -> List[str]:
    """Who may gain control of an unfortified space with a Control action of this player (12.2):
    the powers with land units there or, a simple space, next to it (the ruling of 4 Dec 2026);
    each must have the right to it: an independent space, an enemy's, the Beltranejos' for
    Portugal and Catalonia's for France, the home spaces of 9.4, and its own LOC (12.1).
    With more than one, "that player chooses which power gains control"."""
    from . import assault as A
    has = lambda s: [q for q, f in E.land_at(gv, s).items() if E.power_player(gv, q) == player and f["units"]]
    sp = _d()["spaces"].get(sid) or {}
    here = has(sid)
    if not here and de.tm_space_type(gv, sid) == "simple":
        here = _adjacent_powers(gv, sid, player)
    c = E.board(gv, turn).controller(sid)
    if not here:
        here = ["castile" if player == "spain" else "north_africa" if player == "muslim" else player]
    out = []
    for q in sorted(set(here)):
        to = E.control_for(gv, E.control_power(gv, q), sid)      # an allied minor's units gain it for its ally (9.2, 21.3)
        if E.barred(gv, q, sid) not in (None, E.CASTILE_ONLY) \
                or q == "beltranejos" and IMP.beltranejos_refusal(gv, turn, player, "control", [q], 1) \
                or q == "morisco" and IMP.morisco_refusal(gv, turn, IMP.ACTIONS["control"][1]):
            continue                                   # 9.4, 20.1: not in that space; 20.4, 20.1: only with a resource
        them = sorted({q, E.holder(gv, to)})           # after the surrender the Nasrid marker is the Moriscos', not the exiles'
        if not (c is None or c in E.INDEPENDENT_CONTROL or (to, c) in (("portugal", "beltranejos"), ("france", "catalonia"))
                or E.player_of(c) != player and any(E.enemy(gv, p, E.holder(gv, c), sid, limited=True) for p in them)):
            continue
        if E.player_of(to) == "spain" and out:
            continue                                   # one Spain: the same marker
        if to not in out and A.has_loc(gv, turn, them, sid):
            out.append(to)
    return out


def _forts_left(gv, player) -> int:
    forts = ((gv.get("tm_vp") or {}).get("forts") or {})
    v = forts.get(player)
    return v if isinstance(v, int) else 2


def _naos_built_this_turn(state, turn, player) -> int:
    if not state or state.get("turn") != turn:
        return 0
    return sum(1 for e in state.get("log") or [] if e.get("player") == player for s in e.get("spent") or [] if s.get("action") == "nao")


def _sagres(gv) -> bool:
    return bool(gv.get("tm_sagres_played"))


def _infl_level(gv, m: str, player: str) -> int:
    from . import minors as MN
    return MN.minor_state(gv, m, _d()["powers"])["infl"][player]


def _dowry_choice(choice: Optional[str]):
    """'isabella:2' -> ('isabella', 2)."""
    try:
        b, n = (choice or "").split(":")
        return b, int(n)
    except ValueError:
        return None, 0


NS_MAX = 4   # Improve North Sea Trade: "This action can be used four times per game"


def ns_improvements(gv) -> int:
    """France's trade improvement markers in the North Sea Trade box (0-4)."""
    try:
        return max(0, min(NS_MAX, int(gv.get("tm_ns_improvements") or 0)))
    except (TypeError, ValueError):
        return 0


def cost_for(gv, turn: int, player: str, action: str, choice: Optional[str] = None) -> Optional[int]:
    """The CP an action costs now; recruiting Nasrid cavalry costs 2 (17.2); influence
    what its next level says (21.5); a dowry the CP invested (19)."""
    from . import minors as MN
    base = None
    if action == "cavalry" and choice and _target_power(gv, turn, player, action, choice) == "nasrid":
        base = 2
    if action == "influence":
        if choice not in MN.MINORS:
            return None
        lvl = _infl_level(gv, choice, player)
        if lvl >= 6:
            return None
        base = MN.infl_cost(choice, lvl + 1)
    if action == "marriage":
        _b, n = _dowry_choice(choice)
        if n < 1:
            return None
        base = n
    return IMP.cost_now(gv.get("tm_impulse"), turn, player, action, base=base, what=control_kind(gv, action, choice))


def control_kind(gv, action: str, choice: Optional[str]) -> Optional[str]:
    """12.2: the Control Strategic Space action or the Control Simple Space action: two, for the +1 of 11.0."""
    if action != "control" or not choice:
        return None
    return "strategic" if de.tm_space_type(gv, choice) == "strategic" else "simple"


def nao_settlements(gv, player: str) -> List[tuple]:
    """The player's settlements with no Nao in them (one at most, 18.7): (id, name)."""
    cols = gv.get("colonies") if isinstance(gv.get("colonies"), dict) else {}
    names = {x.get("id"): x.get("name") for x in mv.raw().get("settlements") or []}
    full = {m.get("space") for m in _ms(gv) if m.get("kind") == "nao"}
    return [(n, names.get(n) or n) for n, c in sorted(cols.items())
            if isinstance(c, dict) and c.get("owner") == player and n in names and n not in full]


def naval_move_powers(gv, player: str, turn: int = 0) -> List[dict]:
    """16.1: a Naval Move moves every naval unit and Nao of one major power (Spain's navy is one;
    the Muslim and France name the power; Muslim Naos move with North Africa). "Exception: On
    Turn 1 the Catalan and French navies are considered to be a single force": one choice then."""
    from . import borgia as BG
    navy = {"spain": ["spain"], "portugal": ["portugal"], "france": ["france", "catalonia"],
            "muslim": ["north_africa", "nasrid"] + (["papacy"] if BG.active(gv) else [])}       # 21.7: a power of its own
    has = {E.sp.formation_as(gv, de._tm_unit_power(m, _d())) for m in _ms(gv)      # lent squadrons: the receiver's (9.2)
           if m.get("kind") == "unit" and (_d()["catalog"].get(m.get("ctype")) or {}).get("unit") == "ns"}
    if gv.get("nasrids_surrender") and "nasrid" in has:          # 22.1: North African units for all purposes, one navy
        has = has - {"nasrid"} | {"north_africa"}
    naos = any(m.get("kind") == "nao" and (XPN.nao(m.get("id")).get("power") in ("portugal", "spain", "france", "north_africa")
                                         and E.player_of(XPN.nao(m.get("id")).get("power")) == player) for m in _ms(gv))
    out = []
    for pw in navy.get(player, []):
        if pw in has or (naos and pw in ("portugal", "spain", "france", "north_africa")):
            out.append({"value": pw, "label": f"Navy of {mv.power_name(pw)} and its Naos" if naos and pw in ("portugal", "spain", "france", "north_africa")
                        else f"Navy of {mv.power_name(pw)}"})
    if player == "france" and turn == 1 and len(out) > 1:
        out = [{"value": "france", "label": "Navies of France and Catalonia, one force on Turn 1"
                + (" (and the Naos)" if naos else "")}]
    return out


def _free_naos(gv, player: str) -> List[str]:
    power = "north_africa" if player == "muslim" else player
    on = {m.get("id") for m in _ms(gv) if m.get("kind") == "nao"}
    on.update(gv.get("tm_naos_lost") or [])          # lost to piracy in a game of before 27 Dec 2026, until the next turn
    return [x["id"] for x in mv.raw().get("naos", []) if x.get("power") == power and x["id"] not in on
            and x["id"] not in ("columbus", "vasco_da_gama")]


def _free_nao(gv, player: str, pick=None) -> Optional[str]:
    """17.4: "Randomly draw a Nao counter from your force pool" (pick: the server's random choice)."""
    free = _free_naos(gv, player)
    if not free:
        return None
    return pick(free) if pick and len(free) > 1 else free[0]


# ── the menu ─────────────────────────────────────────────────────────────────

def send_escort_choices(gv, turn: int, player: str) -> List[dict]:
    """16.1, Send Naval Escort: a single squadron of the player's on the Main Map, to any Ocean Zone he
    has explored. Not one that lost a naval combat in this impulse, nor the last with a naval leader
    ("Naval leaders must be in the same stack as a naval unit ... whenever possible"), nor from Seville
    without Jerez (2.4)."""
    from . import movecheck as C
    from . import naval as N
    from . import weddings as W
    zones = sorted(s for s, x in _d()["seas"].items() if x.get("kind") == "ocean" and W.explored_by(gv, s, player))
    out = []
    for loc in sorted({m.get("space") for m in _ms(gv) if N._ns(m) and C.kind(m.get("space"))}) if zones else []:
        here = N.ships(gv, loc)
        for q, e in sorted(here.items()):
            if E.power_player(gv, q) != player or not e["S"] \
                    or e["S"] + e["C"] <= IMP.lost_at_sea(gv.get("tm_impulse"), turn, loc, q) \
                    or N.left_alone(gv, turn, loc, {q: 1}) or not C.river_open(gv, turn, loc, [q]):
                continue
            kinds = E.sp.squadron_kinds(gv, loc, (q,))         # one's own and one on loan there: the player says which
            out += [{"value": f"{loc}|{q}|{z}" + (f"|{k}" if len(kinds) > 1 else ""),
                     "label": f"{mv.power_name(q)} squadron{mv._lent_note(c)}, {mv.place_name(loc)} → {mv.place_name(z)}"}
                    for k, c in kinds for z in zones]
    return out


def choices(gv, turn: int, player: str, action: str) -> List[dict]:
    """The legal choices for an action the server carries out ([] when there is none)."""
    from . import assault as A
    from . import weddings as W
    b = E.board(gv, turn)
    if action in ("regular", "militia", "artillery", "squadron"):
        return _opts(_home_card_ok(gv, turn, player, action, _targets(gv, turn, player, action)),
                     tag=lambda p: mv.power_name(p))
    if action == "cavalry":
        return _opts(_home_card_ok(gv, turn, player, action, _targets(gv, turn, player, action)),
                     tag=lambda p: mv.power_name(p) + (", 2 CP" if p == "nasrid" else ""))
    if action == "corsair":
        return _opts(_home_card_ok(gv, turn, player, action, _targets(gv, turn, player, action)),
                     tag=lambda p: mv.power_name(p))
    if action == "escort":
        if set(_escort_builders(gv, turn, player)) <= _no_builds(gv, turn):
            return []
        zones = sorted(s for s, x in _d()["seas"].items() if x.get("kind") == "ocean" and W.explored_by(gv, s, player))
        return [{"value": z, "label": mv.place_name(z)} for z in zones]
    if action == "send_escort":
        return send_escort_choices(gv, turn, player)
    if action == "nao":
        if not _free_nao(gv, player):
            return []
        out = [{"value": "built_naos", "label": "the Built Naos box"}]
        if IMP.grants_of(gv.get("tm_impulse"), turn, player).get("nao_settlement"):
            out += [{"value": s, "label": f"{n} (your settlement)"} for s, n in nao_settlements(gv, player)]
        return out
    if action == "naval_move":
        return naval_move_powers(gv, player, turn)
    if action == "guanche":
        if not IMP.grants_of(gv.get("tm_impulse"), turn, player).get("guanche_ok"):
            return []
        return [{"value": s, "label": mv.place_name(s)} for s, sp in sorted(_d()["spaces"].items())
                if sp.get("home") == "guanche" and b.controller(s) in ("guanche", "independent", None)
                and all(q == "guanche" for q in E.land_at(gv, s))
                and _build_plan(_ms(gv), "guanche", "reg", s)[0] is not None]      # a counter left (17.1)
    if action == "fortress_main":
        if _forts_left(gv, player) < 1:
            return []
        has_fort = {m.get("space") for m in _ms(gv) if m.get("kind") == "status" and m.get("type") == "fortress"}
        return _opts([x for x in _home_spaces(gv, turn, player) if _d()["spaces"][x[0]].get("type") == "simple"
                      and not de._tm_is_key(x[0], gv) and x[0] not in has_fort])       # Paris (21.7), Tui (20.4): keys, not simple
    if action == "fortress_settlement":
        if _forts_left(gv, player) < 1:
            return []
        has_fort = {m.get("space") for m in _ms(gv) if m.get("kind") == "status" and m.get("type") == "fortress"}
        cols = gv.get("colonies") if isinstance(gv.get("colonies"), dict) else {}
        names = {x.get("id"): x.get("name") for x in mv.raw().get("settlements") or []}
        return [{"value": n, "label": names.get(n) or n} for n, c in sorted(cols.items())
                if isinstance(c, dict) and c.get("owner") == player and n not in has_fort and (de.TM_COLONIES.get(n) or {}).get("type") != "caravan"]
    if action == "north_sea":
        n = ns_improvements(gv)
        if player != "france" or n >= NS_MAX:
            return []
        return [{"value": "north_sea", "label": f"North Sea Trade box: {n} → {n + 1} of {NS_MAX}"}]
    if action == "control":
        out = []
        pw = powers_of(gv, player)
        for s, sp in _d()["spaces"].items():
            typ = de.tm_space_type(gv, s)
            if typ not in ("simple", "strategic") or s == "paris":
                continue                                # 21.7: Paris is France's, unconquerable
            if E.fortified(gv, s) or not b.in_play(s):
                continue                                # 12.2: a fortress built there; 2.4: Tlemcen before Turn 4
            c = b.controller(s)
            owner = b.player_of(c)
            taken = (player, c) in (("portugal", "beltranejos"), ("france", "catalonia"))     # 12.2, 20.8
            if owner == player and not taken:
                continue
            from . import borgia as BG
            from . import papal_front as PF
            if not PF.may_control(gv, player, s):
                continue                                # the Papacy addendum, 4: at war with the Papacy itself
            # 21.7: under the Muslim's Borgia the Papal units, at war with all, take spaces too
            # and the Moriscos theirs, whatever is between Spain and North Africa (20.1)
            more = [q for q in ("papacy", "morisco") if player == "muslim" and (q == "morisco" or BG.active(gv)) and any(
                q in E.land_at(gv, n) for n in [s, *E.neighbours(s, passes=False)])]
            if not (c in ("independent", None) or c in E.INDEPENDENT_CONTROL
                    or any(E.enemy(gv, p, E.holder(gv, c), s, limited=True) for p in pw + more) or taken):
                continue
            if any(E.power_player(gv, q) != player and not any(E.friendly(gv, p, q) for p in pw)
                   for q, f in E.land_at(gv, s).items() if f["units"]):     # 12.2: "land units", not leaders (5)
                continue
            here = _land_units(gv, s, player)
            if typ == "strategic" and not here:
                continue
            if typ == "simple" and not here and not _adjacent_presence(gv, s, player):
                continue
            gain = control_powers(gv, turn, player, s)
            if not gain:
                continue
            out.append({"value": s, "label": f"{mv.place_name(s)} (strategic)" if typ == "strategic" else mv.place_name(s),
                        **({"powers": [{"value": q, "label": mv.power_name(q)} for q in gain]} if len(gain) > 1 else {})})
        return sorted(out, key=_by_name)
    if action == "unrest":
        sps = sorted({m.get("space") for m in _ms(gv) if m.get("kind") == "status" and m.get("type") == "unrest"}
                     | (E.uprising_spaces(gv) if player == "spain" else set()))      # 20.1: Spain (only) removes them
        return [{"value": s, "label": mv.place_name(s)} for s in sps
                if s in _d()["spaces"] and (_land_units(gv, s, player) or _adjacent_presence(gv, s, player))]
    if action == "influence":
        from . import minors as MN
        out = []
        for m in MN.MINORS:
            st = MN.minor_state(gv, m, _d()["powers"])
            lvl = st["infl"][player]
            if lvl >= 6 or st["resolved"] or player in (st.get("banned") or []) or (m == "naples" and gv.get("naples_dissolved")):
                continue
            out.append({"value": m, "label": f"{mv.power_name(m)}: {lvl} → {lvl + 1} ({MN.infl_cost(m, lvl + 1)} CP)"})
        return out
    if action == "marriage":
        if player != "spain" or turn < 3:
            return []
        w = W.wed_state(gv)
        out = []
        for b in W.BRIDES:
            if W.ROYAL_TURN[b] > turn or not W.alive(w, b, turn) or W.marriage_on(w, b, turn):
                continue
            x = W.suitor_of(w, b, turn)
            if not x or (b == "isabella" and x == "afonso" and gv.get("peace_alcacovas")):
                continue
            cur = w["dowry"].get(b, 0)
            top = 1 if b == "john" else 5
            for n in range(1, top - cur + 1):
                out.append({"value": f"{b}:{n}", "label": f"{W.royal_name(b)} and {W.royal_name(x)}: dowry {cur} → {cur + n} "
                                                          f"(+{W.dowry_mod(b, cur + n)}), {n} CP"})
        return out
    if action == "consolidate":
        if player != "france":
            return []
        from .events import HOUSES, noble_level
        return [{"value": h, "label": f"{n} ({noble_level(gv, h) if noble_level(gv, h) >= 0 else 'start'} → {noble_level(gv, h) + 1})"}
                for h, n in HOUSES if h != "navarre" and noble_level(gv, h) < 5]
    return []


SERVER = ("regular", "militia", "cavalry", "artillery", "squadron", "corsair", "escort", "send_escort", "nao",
          "fortress_main", "fortress_settlement", "control", "unrest", "consolidate", "influence", "marriage", "naval_move",
          "guanche", "north_sea")
ON_THE_MAP = {"move_clear": "drag the formation on the map", "move_pass": "drag the formation on the map (over a pass)",
              "naval_transport": "drag the formation by sea on the map",
              "assault": "Do… opens the assault of one of your sieges", "piracy": "Do… opens the piracy dialog",
              "foreign_war": "Do… fights one of your foreign wars"}
DIALOG = ("assault", "piracy", "foreign_war")   # the page does these from the menu, through their dialogs


def menu(gv, turn: int, player: str, sagres: bool = False) -> dict:
    """Every action of the Player Card for this impulse: cost now, whether it may be done, and its choices."""
    tok = _MEMO.set({})
    try:
        return _menu(gv, turn, player, sagres)
    finally:
        _MEMO.reset(tok)


def _menu(gv, turn: int, player: str, sagres: bool = False) -> dict:
    st = gv.get("tm_impulse")
    bud = IMP.budget(st, turn, player)
    if sagres:
        gv = dict(gv, tm_sagres_played=True)
    grants = IMP.grants_of(st, turn, player)
    out = []
    for key, (label, base) in IMP.ACTIONS.items():
        if key in ("other",):
            continue
        cost = IMP.cost_now(st, turn, player, key)
        row = {"key": key, "label": label, "cost": cost}
        if key in IMP.AT_LEAST:
            row["at_least"] = True
        if key in SERVER:
            ch = choices(gv, turn, player, key)
            for o in ch:                    # each choice with its own cost (Nasrid cavalry, influence, dowry)
                o["cp"] = cost_for(gv, turn, player, key, o["value"])
                if key in _BUILDS:          # 17.1: offered only where the pool has a counter for it
                    full = pool_refusal(gv, turn, player, key, o["value"])
                    if full:
                        o["full"] = full
            costs = [o["cp"] for o in ch if o["cp"] is not None]
            if costs:
                row["cost"] = min(costs)
                if max(costs) > min(costs):
                    row["at_least"] = True
            row["choices"] = ch
            why = None
            if not ch:
                there = _targets(gv, turn, player, key)
                wants = (_escort_builders(gv, turn, player) if key == "escort"
                         else {p for _s, p in _targets0(gv, turn, player, key)} if key in _BUILDS else ())
                none = _no_builds(gv, turn) & set(wants)
                if none and not there:
                    why = _no_key_why(none)
                elif any(_as_morisco(gv, p) for _s, p in there):
                    why = IMP.morisco_refusal(gv, turn, base)
                why = why or (IMP.home_refusal(st, turn, player, key) if there else None) or "nowhere legal to do it now"
                short = _fw_short(gv, player) if key in IMP.HOME_BUILDS else []
                if short and IMP.home_limit(st, turn, player):
                    # 20.9 "the first units that player recruits": the player's, whatever its power
                    # (the owner's ruling of 20 Dec 2026), and the Home card's power cannot go there
                    from . import foreign_war as FW
                    wars = ", ".join(FW.WARS[b]["label"] for b in short)
                    why = (f"{wars} is under its minimum: your first recruits must go there (20.9), "
                           f"and {why}")
            elif all(o.get("full") for o in ch):
                why = "; ".join(dict.fromkeys(o["full"] for o in ch))      # each power its own reason
            if key == "nao":
                built = _naos_built_this_turn(st, turn, player)
                if turn < 3 and player != "portugal":
                    why = "only Portugal builds Naos before Turn 3 (17.4)"
                elif turn < 3 and built >= (3 if _sagres(gv) else 2):
                    why = "Portugal builds two Naos a turn on Turns 1 and 2 (three with School of Sagres)"
            if key == "corsair" and player != "muslim":
                why = "the Muslim player only"
            if key == "artillery" and player not in ("spain", "france"):
                why = "Aragon and France only"
            if key == "consolidate" and player != "france":
                why = "France only"
            if key == "north_sea":
                why = ("France only" if player != "france" else
                       f"used the {NS_MAX} times a game allows" if ns_improvements(gv) >= NS_MAX else None)
            if key == "guanche" and not grants.get("guanche_ok"):
                why = "only in the impulse of Island People's Pride or Bencomo, Guanche Leader (21.8)"
            row["why_not"] = why or IMP.only_refusal(st, turn, player, key, row["cost"] or 1)
            row["server"] = True
        elif key in ON_THE_MAP:
            row["how"] = ON_THE_MAP[key]
            kept = IMP.only_refusal(st, turn, player, key, row["cost"] or 1)
            if kept:
                row["why_not"] = kept
            elif key == "foreign_war" and IMP.home_limit(st, turn, player):
                # 11.0: a Home card's CP fight a foreign war only with a land unit of its power
                # on the card (the Catalan card never fights France's wars, the owner, 20 Dec 2026)
                from . import foreign_war as FW
                boxes = list(FW.WARS) + ["ottoman_venetian_war"]
                if not any(not IMP.home_refusal(st, turn, player, key, E.home_card_powers(gv, E.land_unit_powers_at(gv, b))) for b in boxes):
                    row["why_not"] = IMP.home_refusal(st, turn, player, key, [])
        else:
            row["how"] = "note it with its cost"
        if key == "naval_move" and int(grants.get("naval_move") or 0) > 0:
            row["free"] = int(grants["naval_move"])
        wet = IMP.rains_bar(st, turn, player, key)
        if wet:
            row["why_not"] = wet
        elif not row.get("why_not") and not row.get("free") and (key not in IMP.GUANCHE_ACTS or grants.get("naval_keep")):   # those may be the Guanches'
            kept = IMP.guanche_refusal(st, turn, player, key, row["cost"])
            if kept:
                row["why_not"] = kept
        out.append(row)
    notes = []
    if int(grants.get("naval_move") or 0) > 0:
        notes.append(f"{grants['naval_move']} free naval move{'s' if grants['naval_move'] != 1 else ''}")
    if grants.get("only") and bud and bud["total"] > int((IMP.impulse_of(st, turn) or {}).get("cp") or 0) and not grants.get("guanche_only"):
        # a resource's CP are free (11.0)
        notes.append(f"{int((IMP.impulse_of(st, turn) or {}).get('cp') or 0)} of the CP only for naval actions ({grants.get('only_label') or 'the event'})")
    elif grants.get("only"):
        notes.append(f"the CP only for {'the Guanche units' if grants.get('guanche_only') else 'naval actions'} "
                     f"({grants.get('only_label') or 'the event'})")
    if grants.get("piracy_no_markers"):
        notes.append("piracy places no marker; each zone once, and not where a piracy marker of yours already is"
                     if grants.get("piracy_limits") else
                     "piracy places no marker and ignores those already there; each zone once")
        if (IMP.impulse_of(st, turn) or {}).get("extensions"):
            notes.append("the piracy a resource's CP pay for places its marker")      # the owner's ruling of 27 Dec 2026
    if grants.get("nao_settlement"):
        notes.append("a Nao may go straight into one of your settlements")
    if grants.get("naval_keep"):
        notes.append(f"{grants['naval_keep']} of the CP only for naval moves and piracy ({grants.get('only_label') or 'the event'})")
    if grants.get("guanche_cp"):
        notes.append(f"{grants['guanche_cp']} of the CP only for building, moving or assaulting with Guanche units")
    if grants.get("no_resource"):
        notes.append("no resource extends this impulse (Supply Shortage)")
    if grants.get("mapping"):
        notes.append(f"+{grants['mapping']} on Cartography rolls")
    lim = IMP.home_limit(st, turn, player)
    if lim:
        who = " or ".join(mv.power_name(p) for p in lim["powers"])
        notes.append(f"Home card {lim['card']}: recruit only {who} units; moves, assaults, foreign wars and "
                     f"naval transports need a {who} land unit (11.0)")
    return {"budget": bud, "actions": out, "grants": notes, "from": grants.get("from") or []}


# ── doing one ────────────────────────────────────────────────────────────────

_UNIT = {"reg": ("inf", "R"), "mil": ("inf", "M"), "cav": ("cav", ""), "art": ("art", "")}


def _minor_reg(power: str) -> bool:
    cat = _d()["catalog"]
    return any(c.get("power") == power and c.get("unit") == "reg" for c in cat.values()) \
        and not any(c.get("power") == power and c.get("unit") == "inf" for c in cat.values())


_BUILDS = ("regular", "militia", "cavalry", "artillery", "squadron", "corsair", "escort")
_KIND_WORD = {'reg': 'regular', 'mil': 'militia', 'cav': 'cavalry', 'art': 'artillery'}


def _build_plan(ms: list, power: str, kind: str, sid: str, face: Optional[str] = None):
    """(the markers with one more unit at `sid`, or None when the pool can't, the class)."""
    from . import spring as SP
    if kind in _UNIT and not _minor_reg(power):
        unit, f = _UNIT[kind]
    elif kind == "reg":
        unit, f = "reg", ""                    # a minor's (or the Papacy's) regulars: one face
    else:
        unit, f = "ns", face or "S"
    cls = f"{power}|{unit}|{f}"
    have = sum(int(m.get("v") or 1) for m in ms
               if m.get("kind") == "unit" and m.get("space") == sid and SP._cls(m) == cls)
    return SP._remake(ms, cls, [(sid, have + 1)]), cls, have     # change made elsewhere if need be (5.3)


def _build(gv: dict, power: str, kind: str, sid: str, face: Optional[str] = None) -> None:
    """Add one unit to the stack at `sid` the way the counters allow (17.1):
    the stack is re-made from the force pool (a 1 and a 1 may become a 2, 5.3),
    and nothing is built when the pool has no counter left for it."""
    ms = _ms(gv)
    nxt, cls, have = _build_plan(ms, power, kind, sid, face)
    if nxt is None:
        raise Refused(_no_counter(ms, power, kind, cls, have))
    ms[:] = nxt


def _no_counter(ms: list, power: str, kind: str, cls: str, have: int) -> str:
    return (f"No {mv.power_name(power)} {_KIND_WORD.get(kind, 'naval')} counter is left in the force pool (17.1)"
            + _in_use(ms, cls, have))


def _build_power(gv, turn: int, player: str, action: str, choice: str):
    """(the power whose counter a build takes, its kind, its face), as execute builds it."""
    if action in ("regular", "militia", "cavalry", "artillery"):
        kind = {"regular": "reg", "militia": "mil", "cavalry": "cav", "artillery": "art"}[action]
        return _target_power(gv, turn, player, action, choice), kind, None
    if action == "squadron":
        pw = _target_power(gv, turn, player, action, choice)
        return ("spain" if pw in ("castile", "aragon") else pw), "ns", None
    if action == "corsair":
        return _target_power(gv, turn, player, action, choice), "ns", "C"
    if action == "escort":
        return {"spain": "spain", "muslim": "north_africa"}.get(player, player), "ns", None
    return None


def pool_refusal(gv, turn: int, player: str, action: str, choice: str) -> Optional[str]:
    """Why a build there would find no counter in the force pool (17.1), or None."""
    b = _build_power(gv, turn, player, action, choice)
    if not b or not b[0]:
        return None
    pw, kind, face = b
    ms = list(gv.get("tm_markers") or [])
    nxt, cls, have = _build_plan(ms, pw, kind, choice, face)
    return None if nxt is not None else _no_counter(ms, pw, kind, cls, have)


def _in_use(ms: list, cls: str, have: int = 0) -> str:
    """Where the counters of a class are, for the refusal: the squadrons one by
    one (a counter is one squadron), the land counters by value, and those left
    when they cannot make the new stack (a 4 left does not make a stack of 1)."""
    from . import spring as SP
    cat = _d()["catalog"]
    kinds = SP._kinds(cls)
    cts = [k["ct"] for k in kinds]
    total = sum(int((cat.get(ct) or {}).get("count") or 0) for ct in cts)
    used = [m for m in ms if m.get("kind") == "unit" and m.get("ctype") in cts]
    if not total:
        return ""
    if cls.split("|")[1] == "ns":
        where = {}
        for m in used:
            n = mv.place_name(m.get("space") or "?") + (f" ({'captured by' if m.get('boarded') else 'lent to'} {mv.power_name(m['lent_to'])})"
                                                         if m.get("lent_to") else "")
            where[n] = where.get(n, 0) + 1
        return f": {len(used)} of its {total} counters are in use ({', '.join(f'{k} {v}' if v > 1 else k for k, v in sorted(where.items()))})"
    out = f": {len(used)} of its {total} counters are in use"
    left = []
    for k in kinds:
        n = int((cat.get(k["ct"]) or {}).get("count") or 0) - sum(1 for m in used if m.get("ctype") == k["ct"])
        left += [str(max(k["values"] or [1]))] * max(0, n)
    if left:
        out += (f"; those left ({', '.join(sorted(left, key=int))}) cannot make a stack of {have + 1} there,"
                " even making change with the other stacks (5.3)")
    return out


def _unit(power: str, kind: str, sid: str, face: Optional[str] = None) -> dict:
    if kind in ("reg", "mil"):
        return {"kind": "unit", "space": sid, "ctype": f"{power}.inf.1", "v": 1, "face": "R" if kind == "reg" else "M"}
    if kind == "cav":
        return {"kind": "unit", "space": sid, "ctype": f"{power}.cav.2-1", "v": 1}
    if kind == "art":
        return {"kind": "unit", "space": sid, "ctype": f"{power}.art.2-1", "v": 1}
    m = {"kind": "unit", "space": sid, "ctype": NAVAL_CTYPE.get(power, f"{power}.ns"), "v": 1, "face": face or "S"}
    return m


def execute(gv: dict, turn: int, player: str, action: str, choice: str, pick=None, power: Optional[str] = None,
            die=None) -> (dict, dict):
    """(new gv, what the journal says). Raises Refused when the choice is not legal now.
    power: which of the player's powers gains control, when more than one may (12.2). die: the
    server's die, for a squadron that leaves a Plague port (13.1)."""
    legal = {o["value"]: o["label"] for o in choices(gv, turn, player, action)}
    if choice not in legal:
        raise Refused(f"{IMP.ACTIONS.get(action, (action,))[0]}: not possible there now")
    gv = copy.deepcopy(gv)
    rep = {"action": action, "label": IMP.ACTIONS[action][0], "where": legal[choice]}
    if action in ("militia", "corsair") and _as_morisco(gv, _target_power(gv, turn, player, action, choice)):
        rep["morisco"] = True                          # paid with the resource of the Moriscos (20.1)
    if action in _BUILDS and IMP.resistance(gv) and _target_power(gv, turn, player, action, choice) == "beltranejos":
        rep["resistance"] = True                       # and with that of the Beltranejos after TM-107 (20.4)
    if action in ("regular", "militia", "cavalry", "artillery"):
        kind = {"regular": "reg", "militia": "mil", "cavalry": "cav", "artillery": "art"}[action]
        pw = _target_power(gv, turn, player, action, choice)
        _build(gv, pw, kind, choice)
        if choice == "war_brittany" and pw == "castile":
            gv["tm_fw_castile"] = {"at": _impulse_key(gv, turn), "n": _castile_built_now(gv, turn) + 1}
    elif action == "squadron":
        pw = _target_power(gv, turn, player, action, choice)
        _build(gv, "spain" if pw in ("castile", "aragon") else pw, "ns", choice)
    elif action == "corsair":
        pw = _target_power(gv, turn, player, action, choice)
        _build(gv, pw, "ns", choice, face="C")
    elif action == "escort":
        pw = {"spain": "spain", "muslim": "north_africa"}.get(player, player)
        _build(gv, pw, "ns", choice)
    elif action == "send_escort":
        from . import naval as N, plague as PL
        loc, pw, zone, kind = (choice.split("|") + [None])[:4]
        if die and PL.here(gv, loc):
            rep["plague"] = PL.roll([{"cls": f"{pw}|ns|S", "n": 1}], die)
            if rep["plague"]["hits"]:
                zone = PL.TURN_TRACK                  # 17.3, as plague.eliminate
        m = next(m for m in _ms(gv) if N._ns(m) == pw and E.sp.of_kind(m, kind) and m.get("space") == loc and m.get("face") != "C" and int(m.get("v") or 0) > 0)
        if int(m["v"]) > 1:
            m["v"] = int(m["v"]) - 1
            _ms(gv).append(dict(m, v=1, space=zone))
        else:
            m["space"] = zone
    elif action == "nao":
        nid = _free_nao(gv, player, pick)
        _ms(gv).append({"kind": "nao", "id": nid, "space": choice})
        rep["nao"] = nid
        rep["where"] = "the Built Naos box" if choice == "built_naos" else legal[choice]
    elif action == "naval_move":
        rep["note"] = ("move its ships and Naos on the map now, each one space: every move of this navy "
                       "until your next action is part of this Naval Move, at no further CP (16.1)")
    elif action == "guanche":
        _build(gv, "guanche", "reg", choice)        # within the force pool (17.1; the audit of 16 Dec 2026)
    elif action in ("fortress_main", "fortress_settlement"):
        _ms(gv).append({"kind": "status", "type": "fortress", "space": choice})
        tv = dict(gv.get("tm_vp") or {})
        forts = dict(tv.get("forts") or {})
        forts[player] = _forts_left(gv, player) - 1
        tv["forts"] = forts
        gv["tm_vp"] = tv
    elif action == "control":
        gain = control_powers(gv, turn, player, choice)
        if power is None and len(gain) > 1:            # 12.2: the player chooses, never the server
            raise Refused(f"Choose which power gains control: {' or '.join(mv.power_name(q) for q in gain)} (12.2)")
        if power is not None and power not in gain:
            raise Refused(f"{mv.power_name(power)} cannot gain control of {mv.place_name(choice)} now (12.2)")
        power = power or gain[0]
        if len(gain) > 1:
            rep["where"] = f"{legal[choice]} (control: {mv.power_name(power)})"
        if power == "nasrid" and gv.get("nasrids_surrender"):
            rep["morisco"] = True                      # the Moriscos' (22.1), with their resource
        if power == "beltranejos" and IMP.resistance(gv):
            rep["resistance"] = True
        de._tm_set_control(_ms(gv), _d(), choice, power)
        if _d()["spaces"].get(choice, {}).get("ports"):
            from . import naval as NV
            gv, gone = NV.port_changed_hands(gv, turn, choice, power)    # 12.2: the ships in the port retreat
            if gone:
                rep["naval_retreats"] = gone
    elif action == "unrest":
        up = player == "spain" and choice in E.uprising_spaces(gv) and not _status(gv, choice, "unrest")
        gv["tm_markers"] = [m for m in _ms(gv) if not (m.get("space") == choice and (
            (m.get("kind") == "status" and m.get("type") == "unrest") or (up and m.get("kind") == "piece" and m.get("type") == "moriscos_up")))]
    elif action == "consolidate":
        from .events import shift_noble
        rep["noble"] = shift_noble(gv, choice, 1)
    elif action == "influence":
        from .events import shift_infl
        rep["influence"] = shift_infl(gv, choice, player, 1)
    elif action == "north_sea":
        n = min(NS_MAX, ns_improvements(gv) + 1)
        gv["tm_ns_improvements"] = n
        etaples = bool((((gv.get("tm_vp") or {}).get("flags") or {}).get("france") or {}).get("etaples"))
        rep["improvements"] = n
        rep["note"] = (f"+{n} on the Winter North Sea trade roll" if etaples
                       else "they count once the Treaty of Étaples is signed")
    elif action == "marriage":
        from . import weddings as W
        b, n = _dowry_choice(choice)
        w = W.wed_state(gv)
        w["dowry"][b] = w["dowry"].get(b, 0) + n
        gv["tm_weddings"] = w
        rep["dowry"] = {"bride": b, "to": w["dowry"][b], "mod": W.dowry_mod(b, w["dowry"][b])}
    return gv, rep

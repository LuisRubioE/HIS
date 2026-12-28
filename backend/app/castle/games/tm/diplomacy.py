"""TM Diplomacy Phase, after the Negotiation Segment (9.3, 9.4): the rules.

Ransom Segment (9.3), all players at once:
  - the owner of each captured army leader ransoms him (one resource, taken at
    random by the captor, or one card he picks from his hand) and places him
    on a controlled home key, or leaves him captive;
  - the captor may instead release him, as agreed in the negotiations;
  - then, for every leader still captive, the captor may roll one die + the
    leader's Battle Rating: on 5 or more he draws a resource from the pool or
    puts Unrest in up to three home spaces of the leader's power.

War Segment (9.4), one player after another in impulse order:
  - CASTLE lists the declarations he may legally make (Diplomatic Status
    Display, 9.4 restrictions, 21.7) and their cost; he picks none, one or
    several and pays them with cards or CP resources (never Home cards or
    Mandatory Events; War Preparations pays them all);
  - a war on a Muslim power lets the Muslim player bring in his other power;
  - each minor power declared on is resolved at once: the Activate powers
    other than the declarer roll; the winner intervenes (the minor becomes his
    ally and he is at war with the declarer) or leaves it isolated. The
    declarer's influence marker on that minor is gone for the rest of the game.

The Headline Phase opens only when both segments are over.
State: game_variables.tm_dipl (this turn's), tm_dip_start (the chart at the
start of the turn, to know the peace made in the negotiations).

These rules never touch the database. What they need from the game, and every
effect they have on it, goes through a *port* (the Port protocol below; the
database's is diplomacy_db.DbPort), asked in the same order the effects have
always happened: the board saved (and with it the VP worked out again), a
journal line, a die rolled, a card moved. The journal therefore stays what it
always was, line by line (docs/CASTLE_FASE1_DISENO.md, 7.5). The map is read
with deck_engine's board readers, which work on game_variables alone.

A refused action raises ValueError, with the message players have always seen.
"""
from types import SimpleNamespace
from typing import Callable, List, Optional, Protocol

from ... import deck_engine as de

MAJORS = ("nasrid", "north_africa", "portugal", "spain", "france")
MINORS = ("navarre", "venice", "genoa", "florence", "naples")      # the Papacy: 21.7, by card in the Action Phase
ORDER = ("muslim", "portugal", "spain", "france")
_ROW = {p: i for i, p in enumerate(MAJORS)}

# Diplomatic Status Display (Diplomacy Chart). int = CP; strings: NA, ALLIED,
# WAR (printed: never ends), CARD (the Papacy), PS (Portugal-Castile: 1, 4
# after Alcacovas, 6 after Tordesillas). A trailing * on Navarre: only two
# influence levels below another player.
_COST = {
    ("nasrid", "north_africa"): "ALLIED", ("nasrid", "portugal"): 3, ("nasrid", "spain"): "NA",
    ("nasrid", "france"): 4, ("nasrid", "navarre"): "3*", ("nasrid", "venice"): "NA",
    ("nasrid", "genoa"): "NA", ("nasrid", "florence"): "NA", ("nasrid", "naples"): "NA",
    ("north_africa", "portugal"): 1, ("north_africa", "spain"): 5, ("north_africa", "france"): 2,
    ("north_africa", "navarre"): "3*", ("north_africa", "venice"): 1, ("north_africa", "genoa"): 1,
    ("north_africa", "florence"): 2, ("north_africa", "naples"): 1,
    ("portugal", "spain"): "PS", ("portugal", "france"): 3, ("portugal", "navarre"): "3*",
    ("portugal", "venice"): 1, ("portugal", "genoa"): 1, ("portugal", "florence"): 1, ("portugal", "naples"): 3,
    ("spain", "france"): 2, ("spain", "navarre"): "4*", ("spain", "venice"): 1, ("spain", "genoa"): 1,
    ("spain", "florence"): 2, ("spain", "naples"): "NA",
    ("france", "navarre"): "4*", ("france", "venice"): 2, ("france", "genoa"): 1,
    ("france", "florence"): 2, ("france", "naples"): 1,
}
# Diplomatic Influence Table: Activate players in tie order, the Deactivate
# player, and which Muslim power a Muslim win activates (as on the Minor Powers tab).
MINOR_LINES = {
    "navarre": {"act": ["spain", "france", "portugal"], "deact": "muslim"},
    "venice": {"act": ["france", "spain", "muslim"], "deact": "portugal", "muslim": "north_africa"},
    "genoa": {"act": ["france", "spain", "muslim"], "deact": "portugal", "muslim": "nasrid"},
    "florence": {"act": ["france", "portugal", "spain"], "deact": "muslim"},
    "naples": {"act": ["spain", "portugal", "muslim"], "deact": "france", "muslim": "north_africa"},
}
INFL_START = {"navarre": {"spain": 1}, "venice": {"muslim": 1, "france": 2}, "genoa": {"portugal": 2},
              "florence": {"france": 1, "muslim": 2}, "naples": {"portugal": 1, "spain": 3}}
MAIN_POWER = {"muslim": "north_africa", "portugal": "portugal", "spain": "spain", "france": "france"}
WAR_PREPARATIONS = "TM-097"
NAMES = {"nasrid": "Nasrids", "north_africa": "North Africa", "portugal": "Portugal", "spain": "Spain",
         "france": "France", "navarre": "Navarre", "venice": "Venice", "genoa": "Genoa",
         "florence": "Florence", "naples": "Naples", "muslim": "Muslim"}


class Port(Protocol):
    """What the rules ask of the game. ``gv`` is read afresh each time (saving
    changes it). A hand card is a dict: id, name, nid, cp, deck_type, home
    (a Home card), mandatory (a Mandatory Event)."""
    game_type: str
    turn: int

    @property
    def gv(self) -> dict: ...
    def save_gv(self, gv: dict) -> None: ...
    def log(self, uid, uname: str, action_type: str, data: dict, card_instance_id: Optional[int] = None) -> None: ...
    def has_player(self, faction: str) -> bool: ...
    def hand(self, faction: str) -> List[dict]: ...
    def give(self, card_id: int, to_faction: str) -> None: ...
    def discard(self, card_ids: List[int]) -> None: ...
    def draw_naval(self, faction: str) -> Optional[int]: ...
    def reveal_resource(self, card_id: int, faction: str, uid, uname: str) -> None: ...
    def naval_pool(self) -> int: ...
    def die(self, why: str) -> int: ...
    def choice(self, items: list, key: Callable, why: str): ...
    def tordesillas_played(self) -> bool: ...
    def negotiation_done(self) -> bool: ...
    def headlines_started(self) -> bool: ...


# ── the chart, read from game_variables ─────────────────────────────────────

# 9.1, 9.3: their captured leaders are ransomed and given back by the player who has them
_LIMITED = {"beltranejos": "portugal", "catalonia": "france"}


def zahara_war(gv: dict, a: str, b: str) -> bool:
    """20.1, TM-022: since Muley Hacen Seizes Zahara the Nasrids and Spain are at war for the
    rest of the game. Read from the event's flag, in the games where it already happened too."""
    return bool((gv or {}).get("muley_hacen_zahara")) and "nasrid" in (a, b) and bool({a, b} & {"spain", "castile", "aragon"})


def before_zahara(gv: dict, a: str, b: str) -> tuple:
    """9.4: "The Nasrid Kingdom and Spain may only go to war through play of the Mandatory Event Muley
    Hacen Seizes Zahara". Until then an intervention for a minor between the two puts North Africa at
    war in the Nasrids' place (the owner's ruling of 25 Dec 2026, DIPLO-8)."""
    if {a, b} & {"spain", "castile", "aragon"} and "nasrid" in (a, b) and not (gv or {}).get("muley_hacen_zahara"):
        return tuple("north_africa" if q == "nasrid" else q for q in (a, b))
    return a, b


def na_only(gv: dict, m: str, player: str, declarers) -> bool:
    """Does this intervention put only North Africa at war for the Nasrids (before_zahara)?"""
    from . import minors as MN
    power = MN.control_power(m, player)
    return any(before_zahara(gv, power, q) != (power, q) for q in declarers if q)


def permanent_war(gv: dict, a: str, b: str) -> bool:
    """The wars no agreement ends, for the rest of the game: the Nasrids and Spain since Zahara
    (9.4, 20.1); Spain and North Africa since Cardinal Cisneros Regent (20.5); every Christian
    major power and the Muslim ones since the Muslim took Rome (21.7). Read from the events' own
    flags, in the games where they already happened too."""
    gv = gv or {}
    if zahara_war(gv, a, b):
        return True
    x, y = ("spain" if p in ("castile", "aragon") else p for p in (a, b))
    if gv.get("cisneros_regent") and {x, y} == {"spain", "north_africa"}:
        return True
    muslim = {x, y} & {"nasrid", "north_africa"}
    return bool(gv.get("tm_muslim_perpetual_war")) and len(muslim) == 1 and bool({x, y} & {"spain", "france", "portugal"})


def player_of(power: str) -> Optional[str]:
    if power in ("nasrid", "north_africa"):
        return "muslim"
    if power in ("spain", "castile", "aragon"):
        return "spain"
    if power in _LIMITED:                      # 3.2: Limited Major Powers of a player
        return _LIMITED[power]
    return power if power in ORDER else None


def powers_of(gv: dict, player: str) -> list:
    if player == "muslim":
        return ["north_africa"] + ([] if (gv or {}).get("nasrids_surrender") else ["nasrid"])
    return [player]


def _slot(a: str, b: str) -> str:
    if b in _ROW and (a not in _ROW or _ROW[b] < _ROW[a]):
        a, b = b, a
    return f"dip.{a}.{b}"


def cost_raw(a: str, b: str):
    return _COST.get((a, b), _COST.get((b, a), "NA"))


def markers(gv: dict) -> list:
    gv = gv or {}
    ms = gv.get("tm_markers")
    if not (gv.get("tm_board") and isinstance(ms, list)):
        ms = de._tm_board_def()["initial"]
    return [m for m in ms if isinstance(m, dict)]


def minors(gv: dict) -> dict:
    from .minors import gone, out_of_table
    raw = (gv or {}).get("tm_minors") or {}
    out = {}
    for m in MINORS:
        if gone(gv, m):                               # 21.7: no longer a minor power
            out[m] = {"infl": {p: 0 for p in ORDER}, "resolved": True, "control": None, "banned": list(ORDER), "dissolved": True}
            continue
        src = raw.get(m) if isinstance(raw.get(m), dict) else {}
        infl = {p: (src.get("infl") or {}).get(p, INFL_START[m].get(p, 0)) for p in ORDER}
        lost = out_of_table(gv, m)                    # 22.1: the Muslim on Genoa after the Nasrid surrender
        infl.update({p: 0 for p in lost})
        out[m] = dict(src, infl=infl, resolved=bool(src.get("resolved")), control=src.get("control"),
                      banned=list(dict.fromkeys(list(src.get("banned") or []) + list(lost))))
    return out


def relation(gv: dict, a: str, b: str) -> Optional[str]:
    """'war', 'allied' or None between a major and another power."""
    if permanent_war(gv, a, b):
        return "war"
    if b in MINORS or a in MINORS:
        maj, mn = (a, b) if b in MINORS else (b, a)
        ctrl = minors(gv)[mn].get("control")
        if ctrl and player_of(ctrl) == player_of(maj):
            return "allied"
    slot = _slot(a, b)
    for m in markers(gv):
        if m.get("kind") == "piece" and m.get("type") == "allied" and m.get("space") == slot:
            return "war" if m.get("face") == "back" else "allied"
    raw = cost_raw(a, b)
    if raw == "WAR":
        return "war"
    if raw == "ALLIED":
        return "allied"
    return None


def chart_snapshot(gv: dict) -> dict:
    wars, allies = [], []
    for a in MAJORS:
        for b in MAJORS + MINORS:
            if a == b or (b in MAJORS and _ROW[b] < _ROW[a]):
                continue
            r = relation(gv, a, b)
            if r == "war":
                wars.append(f"{a}.{b}")
            elif r == "allied":
                allies.append(f"{a}.{b}")
    return {"war": wars, "allied": allies}


def _key(a, b):
    if b in _ROW and (a not in _ROW or _ROW[b] < _ROW[a]):
        a, b = b, a
    return f"{a}.{b}"


def _board(gv: dict, turn: int):
    """deck_engine's map reader, on these game_variables."""
    return de._TmBoard(SimpleNamespace(game_variables=gv), turn)


def alcacovas_signed(gv: Optional[dict]) -> bool:
    """The Peace of Alcaçovas was signed, in force still or broken since: "from this point on" the Beltranejos
    are no longer allied with Portugal (9.2 "until the signing", 18.5, 20.4). A broken peace lifts only the
    limits on settlements and on the Canary Islands, which read peace_alcacovas itself (20.4)."""
    gv = gv or {}
    return bool(gv.get("peace_alcacovas") or gv.get("alcacovas_turn") is not None or gv.get("peace_alcacovas_locked"))


def _cost(port: Port, a: str, b: str):
    raw = cost_raw(a, b)
    if raw == "PS":
        if port.tordesillas_played():
            return 6                                  # the Treaty of Tordesillas in force (20.4)
        # 9.5: Alcaçovas sets it at 4; a broken Tordesillas returns it to 4 (20.4)
        return 4 if alcacovas_signed(port.gv) else 1
    if isinstance(raw, str) and raw.endswith("*"):
        return int(raw[:-1])
    return raw


def _alc_in_force(gv: dict, turn: int) -> bool:
    from .alcacovas import in_force
    return in_force(gv, turn)


def dow_options(port: Port, player: str, segment: bool = True) -> list:
    """Every declaration this player's powers may make now, with its cost, and
    the ones he may not, with the reason. segment False: outside the War Segment
    (an event, the activation of a minor), where only 9.4's "restrictions at all
    times" apply: not the peace made this Diplomacy Phase, North Africa's Turns 2
    and 3, nor France's three treaties ("in the declarations of war phase", 20.7)."""
    gv = port.gv or {}
    turn = port.turn
    start = gv.get("tm_dip_start") if (gv.get("tm_dip_start") or {}).get("turn") == turn else None
    mins = minors(gv)
    flags_fr = (((gv.get("tm_vp") or {}).get("flags") or {}).get("france") or {})
    out = []
    for by in powers_of(gv, player):
        for tgt in MAJORS + MINORS:
            if tgt == by or player_of(tgt) == player:
                continue
            if tgt == "nasrid" and gv.get("nasrids_surrender") or tgt in MINORS and mins[tgt].get("dissolved"):
                continue
            raw = cost_raw(by, tgt)
            why = None
            rel = relation(gv, by, tgt)
            if rel == "war":
                continue                      # already at war: nothing to declare
            if raw in ("NA", "ALLIED", "WAR"):
                why = "not possible (N/A on the Diplomacy Chart)"
            elif raw == "CARD":
                why = "only in the Action Phase, by a random card (21.7)"
            elif rel == "allied":
                why = "allied with you"
            elif tgt in MINORS and mins[tgt].get("control"):
                why = f"allied to {NAMES.get(mins[tgt]['control'], mins[tgt]['control'])}: declare war on that power instead"
            elif tgt in MINORS and (mins[tgt].get("resolved") or mins[tgt].get("checked")):      # 21.6: once per turn
                why = "already resolved this turn"
            elif segment and start and _key(by, tgt) in start.get("war", []):
                why = "peace was made with it in this Diplomacy Phase"
            elif {by, tgt} == {"portugal", "spain"} and _alc_in_force(gv, turn):
                why = f"the Peace of Alcaçovas binds Portugal and Spain until the end of Turn {int(gv['alcacovas_turn']) + 1} (20.4)"
            elif tgt == "spain" and by == "north_africa" and (not gv.get("muley_hacen_zahara") or segment and turn in (2, 3)):
                why = "not before Muley Hacen Seizes Zahara, nor on Turns 2 and 3"
            elif tgt == "navarre":
                me = mins["navarre"]["infl"].get(player, 0)
                if not any(mins["navarre"]["infl"].get(p, 0) - me >= 2 for p in ORDER if p != player):
                    why = "only with your influence two levels or more below another player's"
            elif segment and by == "france" and tgt in ("genoa", "florence", "venice") and not (
                    flags_fr.get("etaples") and flags_fr.get("senlis") and gv.get("treaty_barcelona")):
                why = "France needs the three treaties (Etaples, Barcelona, Senlis)"
            cost = None if why else _cost(port, by, tgt)
            out.append({"by": by, "target": tgt, "cost": cost, "why_not": why,
                        "minor": tgt in MINORS})
    return out


def event_dow_options(gv: dict, turn: int, player: str) -> list:
    """The declarations of war outside the War Segment (9.4, "at all times")."""
    from .alcacovas import tordesillas_in_force
    port = SimpleNamespace(gv=gv, turn=turn, tordesillas_played=lambda: tordesillas_in_force(gv))
    return dow_options(port, player, segment=False)


def may_declare(gv: dict, turn: int, by: str, tgt: str) -> bool:
    """9.4: this power may declare war on that one outside the War Segment."""
    return any(o["by"] == by and o["target"] == tgt and o["cost"] is not None
               for o in event_dow_options(gv, turn, player_of(by)))


def muslim_other(gv: dict, by: str, tgt: str) -> Optional[str]:
    """9.4, special case a): the other Muslim power, which may enter for free the war `by` has just
    declared on `tgt`; None if it may not. Not with an ally of the declarer: 9.4 never lets a power
    declare war on its ally, and the case does not say "even if they were allied" (the owner's
    ruling, 19 Dec 2026)."""
    if tgt not in ("nasrid", "north_africa") or player_of(by) == "muslim":
        return None
    other = "nasrid" if tgt == "north_africa" else "north_africa"
    if other in powers_of(gv, "muslim") and relation(gv, by, other) not in ("war", "allied") \
            and cost_raw(by, other) not in ("NA", "ALLIED", "WAR"):
        return other
    return None


# ── state ───────────────────────────────────────────────────────────────────

def _players(port: Port) -> list:
    return [f for f in ORDER if port.has_player(f)]


def captives(gv: dict) -> list:
    d = de._tm_board_def()
    out = []
    for m in markers(gv):
        sp = str(m.get("space") or "")
        if m.get("kind") != "leader" or not sp.startswith("dungeon."):
            continue
        captor = sp.split(".", 1)[1]
        L = d["leaders"].get(m.get("id")) or {}
        owner = player_of(L.get("power") or "")
        out.append({"id": m.get("id"), "name": L.get("name", m.get("id")), "power": L.get("power"),
                    "battle": int(L.get("battle") or 0), "captor": captor,
                    "owner": owner if owner in ORDER and owner != captor else None,
                    "status": "open" if owner in ORDER and owner != captor else "kept", "roll": None})
    return out


def state(port: Port, uid=None, uname="system") -> Optional[dict]:
    """This turn's segments, created when the negotiations end. None when they
    do not apply (not TM, Turn 1, negotiations still open)."""
    if port.game_type != "tm" or port.turn < 2:
        return None
    gv = port.gv or {}
    st = gv.get("tm_dipl")
    turn = port.turn
    if isinstance(st, dict) and st.get("turn") == turn:
        return st
    if not port.negotiation_done():
        return None
    if port.headlines_started():
        # this turn went on to the Headlines before these segments existed
        return {"turn": turn, "stage": "done", "captives": [], "war": {}}
    if getattr(port, "reread", lambda: False)():      # several pages read at once: one of them creates the segments
        return state(port, uid, uname)
    caps = captives(gv)
    from .deals import no_roll
    waived = no_roll(gv, turn)                  # agreed in the negotiations (9.1): no benefit roll
    for c in caps:
        if c["id"] in waived:
            c["no_roll"] = True
    st = {"turn": turn, "stage": "ransom", "captives": caps,
          "war": {"order": _players(port), "idx": 0, "step": "declare", "done": [], "queue": [], "cur": None}}
    _save(port, st)
    port.log(uid, uname, "tm_dipl_started", {"turn": turn, "captives": len(caps)})
    _advance(port, st, uid, uname)
    return st


def _save(port: Port, st):
    gv = dict(port.gv or {})
    gv["tm_dipl"] = st
    port.save_gv(gv)


def done(port: Port) -> bool:
    """May the Headline Phase open?"""
    if port.game_type != "tm" or port.turn < 2:
        return True
    st = state(port)
    return bool(st and st.get("stage") == "done")


def _advance(port: Port, st, uid, uname):
    turn = port.turn
    if st["stage"] == "ransom":
        open_ = [c for c in st["captives"] if c["status"] == "open"]
        rolls = [c for c in st["captives"] if c["status"] == "kept" and c["captor"] in ORDER and not c.get("no_roll")
                 and (c["roll"] is None or (isinstance(c["roll"], dict) and c["roll"].get("ok") and not c["roll"].get("choice")))]
        if not open_ and not rolls:
            st["stage"] = "war"
            port.log(uid, uname, "tm_dipl_war_started", {"turn": turn})
    if st["stage"] == "war":
        w = st["war"]
        # Every player takes his turn, even with nothing to declare: a turn
        # that also carries the Espionage question must look like any other.
        if w["step"] == "declare" and w["idx"] >= len(w["order"]):
            st["stage"] = "done"
            port.log(uid, uname, "tm_dipl_done", {"turn": turn})
    _save(port, st)


# ── Ransom Segment ──────────────────────────────────────────────────────────

def _cap(st, lid):
    c = next((c for c in st["captives"] if c["id"] == lid), None)
    if not c:
        raise ValueError("That leader is not captive")
    return c


def home_keys(gv: dict, turn: int, power: str) -> list:
    b = _board(gv, turn)
    if power == "nasrid" and (gv or {}).get("nasrids_surrender"):      # 22.1: Boabdil goes to North Africa
        power = "north_africa"
    keys = b.home_keys(power)
    best = de._tm_leader_home(b, power)      # key with most of his units first (8.1)
    if best in keys:
        keys = [best] + [k for k in keys if k != best]
    elif not keys and best:
        keys = [best]
    return keys


def _place_leader(gv_now: dict, lid: str, where: Optional[str]):
    gv = dict(gv_now or {})
    ms = [m for m in (gv.get("tm_markers") or []) if isinstance(m, dict)]
    for m in ms:
        if m.get("kind") == "leader" and m.get("id") == lid:
            m["space"] = where or "turn_track"      # 8.1: no home space for him: there, and "try again next turn"
            break
    gv["tm_markers"] = ms
    return gv


def _ransom_card(c: dict) -> bool:
    """A card a ransom may be paid with: not a resource, not a Home card."""
    return c["deck_type"] not in ("naval", "caravan") and not c["home"]


def ransom(port: Port, player: str, lid: str, action: str, pay: Optional[str] = None,
           card_id: Optional[int] = None, key: Optional[str] = None, uid=None, uname="") -> dict:
    st = state(port)
    if not st or st["stage"] != "ransom":
        raise ValueError("The Ransom Segment is not open")
    c = _cap(st, lid)
    turn = port.turn
    d = de._tm_board_def()
    if action == "release":
        if c["captor"] != player or c["status"] not in ("open", "kept") or c.get("roll"):
            raise ValueError("Only the captor can release him, before any roll")
        where = de._tm_leader_home(_board(port.gv, turn), c["power"])
        gv = _place_leader(port.gv, lid, where)
        from . import placement as PL          # 9.1: his owner says which (the owner's ruling of 26 Dec 2026)
        PL.ask(gv, c["owner"], c["power"], None, where, home_keys(gv, turn, c["power"]), leaders=[lid], why="returned")
        port.save_gv(gv)
        c["status"] = "released"
        port.log(uid, uname, "tm_leader_released", {
            "faction": player, "leader": c["name"], "owner": c["owner"],
            "space": (d["spaces"].get(where) or {}).get("name", where or "the Turn Track")})
    else:
        if c["owner"] != player or c["status"] != "open":
            raise ValueError("Not yours to ransom")
        if action == "keep":
            c["status"] = "kept"
            port.log(uid, uname, "tm_ransom_declined", {"faction": player, "leader": c["name"]})
        elif action == "pay":
            if not port.has_player(player) or not port.has_player(c["captor"]):
                raise ValueError("Both players must be in the game")
            keys = home_keys(port.gv, turn, c["power"])
            if key and key not in keys:
                raise ValueError("Place him on a home key his power controls")
            where = key or (keys[0] if keys else None)
            hand = port.hand(player)
            if pay == "resource":
                res = [h for h in hand if h["deck_type"] in ("naval", "caravan")]
                if not res:
                    raise ValueError("You have no resource")
                inst = port.choice(res, key=lambda h: h["id"], why="TM 9.3 ransom resource")
                paid = {"type": "resource"}
            elif pay == "card":
                inst = next((h for h in hand if h["id"] == card_id), None)
                if not inst or not _ransom_card(inst):
                    raise ValueError("Pick a card from your hand (not a Home card)")
                paid = {"type": "card", "card": inst["name"]}
            else:
                raise ValueError("Pay with a resource or a card")
            port.give(inst["id"], c["captor"])
            gv = _place_leader(port.gv, lid, where)
            port.save_gv(gv)
            c["status"] = "ransomed"
            port.log(uid, uname, "tm_ransom_paid", dict(paid, faction=player, captor=c["captor"],
                     leader=c["name"], space=(d["spaces"].get(where) or {}).get("name", where or "the Turn Track")),
                     card_instance_id=inst["id"])
        else:
            raise ValueError("Unknown action")
    _advance(port, st, uid, uname)
    return st


def last_benefit(port: Port, c: dict, uid=None, uname="") -> None:
    """9.3: the roll of the last turn's Victory Phase for a leader still captive: on 5+ a resource,
    revealed (never Unrest)."""
    die = port.die(why=f"TM 9.3 captive {c['id']}, the last turn's Victory Phase")
    tot = die + c["battle"]
    port.log(uid, uname, "tm_captive_roll", {"faction": c["captor"], "leader": c["name"], "die": die, "battle": c["battle"],
                                             "total": tot, "ok": tot >= 5, "last": True})
    got = port.draw_naval(c["captor"]) if tot >= 5 else None
    if got is not None:
        port.log(uid, uname, "tm_captive_benefit", {"faction": c["captor"], "leader": c["name"], "choice": "resource"})
        port.reveal_resource(got, c["captor"], uid, uname)


def benefit(port: Port, player: str, lid: str, action: str, spaces: Optional[list] = None,
            uid=None, uname="") -> dict:
    """The captor's extra benefit for a leader still captive: roll or skip, and
    on 5+ a resource or Unrest in up to three home spaces of his power."""
    st = state(port)
    if not st or st["stage"] != "ransom":
        raise ValueError("The Ransom Segment is not open")
    c = _cap(st, lid)
    if c["captor"] != player or c["status"] != "kept":
        raise ValueError("Not your captive")
    if any(x["status"] == "open" for x in st["captives"]):
        raise ValueError("Wait until every ransom has been answered")
    d = de._tm_board_def()
    if action in ("roll", "skip"):
        if c["roll"] is not None:
            raise ValueError("Already decided")
        if c.get("no_roll") and action == "roll":
            raise ValueError("No roll for him: agreed in the negotiations (9.1)")
        if action == "skip":
            c["roll"] = "skip"
        else:
            die = port.die(why=f"TM 9.3 captive {lid}")
            tot = die + c["battle"]
            c["roll"] = {"die": die, "battle": c["battle"], "total": tot, "ok": tot >= 5}
            port.log(uid, uname, "tm_captive_roll", {
                "faction": player, "leader": c["name"], "die": die, "battle": c["battle"], "total": tot, "ok": tot >= 5})
    elif action in ("resource", "unrest"):
        r = c["roll"]
        if not (isinstance(r, dict) and r.get("ok") and not r.get("choice")):
            raise ValueError("No benefit to take")
        if action == "resource":
            got = port.draw_naval(player)
            if got is None:
                raise ValueError("The naval pool is empty")
            r["choice"] = "resource"
            port.log(uid, uname, "tm_captive_benefit", {
                "faction": player, "leader": c["name"], "choice": "resource"})
            port.reveal_resource(got, player, uid, uname)
        else:
            opts = unrest_options(port.gv, port.turn, c["power"])
            sel = [s for s in (spaces or []) if s in opts][:3]
            if not sel:
                raise ValueError("Pick up to three of his power's home spaces")
            gv = dict(port.gv or {})
            ms = [m for m in (gv.get("tm_markers") or []) if isinstance(m, dict)]
            ms += [{"kind": "status", "type": "unrest", "space": s} for s in sel]
            gv["tm_markers"] = ms
            port.save_gv(gv)
            r["choice"] = "unrest"
            r["spaces"] = sel
            port.log(uid, uname, "tm_captive_benefit", {
                "faction": player, "leader": c["name"], "choice": "unrest",
                "spaces": [(d["spaces"].get(s) or {}).get("name", s) for s in sel]})
    else:
        raise ValueError("Unknown action")
    _advance(port, st, uid, uname)
    return st


def unrest_options(gv: dict, turn: int, power: str) -> list:
    d = de._tm_board_def()
    b = _board(gv, turn)
    if power == "nasrid" and (gv or {}).get("nasrids_surrender"):
        power = "north_africa"                         # Boabdil after the surrender (22.1, as leader_homes reads it)
    have = {m.get("space") for m in b.markers if m.get("kind") == "status" and m.get("type") == "unrest"}
    return [sid for sid, sp in d["spaces"].items()
            if power in b.homes(sid) and sid not in have
            and sid != "paris"]                         # 21.7: Paris never has Unrest


# ── War Segment ─────────────────────────────────────────────────────────────

def _set_relation(gv: dict, a: str, b: str, rel: str):
    if rel == "war" and relation(gv, a, b) != "war":
        from . import naval as NV
        NV.war_broke_out(gv, a, b)                    # 9.4: their fleets in the same Sea Zone fight at once
    slot = _slot(a, b)
    ms = [m for m in (gv.get("tm_markers") or []) if isinstance(m, dict)
          and not (m.get("kind") == "piece" and m.get("type") == "allied" and m.get("space") == slot)]
    if rel is None:                                    # no marker: neither at war nor allied
        gv["tm_markers"] = ms
        return
    m = {"kind": "piece", "type": "allied", "space": slot}
    if rel == "war":
        m["face"] = "back"
    ms.append(m)
    gv["tm_markers"] = ms


def payment_cards(port: Port, player: str) -> list:
    out = []
    for c in port.hand(player):
        if c["deck_type"] in ("naval", "caravan"):
            if (c["cp"] or 0) > 0:
                out.append({"id": c["id"], "name": c["name"], "cp": c["cp"], "resource": True})
            continue
        if c["home"] or c["mandatory"]:
            continue
        out.append({"id": c["id"], "name": c["name"], "nid": c["nid"], "cp": c["cp"] or 0,
                    "war_prep": c["nid"] == WAR_PREPARATIONS})
    return out


def check_declarations(port: Port, player: str, decls: list, pay: list) -> dict:
    """The declarations and what pays them, against the board and the hand as they are;
    ValueError when they may not be made. {seen, total, cards, pay, warprep}."""
    opts = {(o["by"], o["target"]): o for o in dow_options(port, player)}
    legal = {k: o for k, o in opts.items() if o["cost"] is not None}
    seen = set()
    per_target = {}
    for dc in decls:
        k = (dc.get("by"), dc.get("target"))
        if k not in legal:
            why = (opts.get(k) or {}).get("why_not") or "already at war, or not a power you can target"
            raise ValueError(f"{NAMES.get(k[0], k[0])} cannot declare war on {NAMES.get(k[1], k[1])}: {why}")
        if k in seen:
            continue
        seen.add(k)
        per_target[k[1]] = max(per_target.get(k[1], 0), legal[k]["cost"])   # 9.4 step 3: the higher cost only
    total = sum(per_target.values())
    cards = {c["id"]: c for c in payment_cards(port, player)}
    pay = list(dict.fromkeys(pay))                    # each card or resource counts once
    if any(p not in cards for p in pay):
        raise ValueError("Pay with cards or CP resources from your hand (not Home cards or Mandatory Events)")
    warprep = any(cards[p].get("war_prep") for p in pay)
    paid = sum(cards[p]["cp"] for p in pay)
    if not warprep and paid < total:
        raise ValueError(f"The declarations cost {total} CP; the cards chosen give {paid}")
    return {"seen": seen, "total": total, "cards": cards, "pay": pay, "warprep": warprep}


def declare(port: Port, player: str, decls: list, pay: list, uid=None, uname="",
            espionage: Optional[dict] = None) -> dict:
    """decls: [{'by': power, 'target': power}], [] for none. pay: card ids.
    espionage: ignored (Espionage is played in the Headline Phase since 17 Dec 2026)."""
    st = state(port)
    if not st or st["stage"] != "war" or st["war"]["step"] != "declare":
        raise ValueError("The War Segment is not waiting for declarations")
    w = st["war"]
    if w["order"][w["idx"]] != player:
        raise ValueError(f"It is {NAMES[w['order'][w['idx']]]}'s turn to declare")
    if not decls:
        port.log(uid, uname, "tm_dow_none", {"faction": player})
        w["done"].append(player)
        w["idx"] += 1
        _advance(port, st, uid, uname)
        return st
    c = check_declarations(port, player, decls, pay)
    seen, total, cards, pay, warprep = c["seen"], c["total"], c["cards"], c["pay"], c["warprep"]
    port.discard(list(pay))
    drew = None
    if warprep:                                       # TM-097: "After playing this event for either option, draw 1 card."
        f = getattr(port, "draw_main", None)
        drew = bool(f and f(player, uid, uname))
    gv = dict(port.gv or {})
    mins = dict(gv.get("tm_minors") or {})
    for by, tgt in seen:
        _set_relation(gv, by, tgt, "war")
        if tgt in MINORS:
            mv = dict(mins.get(tgt) or {})
            infl = dict(mv.get("infl") or {p: INFL_START[tgt].get(p, 0) for p in ORDER})
            infl[player] = 0
            mv["infl"] = infl
            mv["banned"] = sorted(set(mv.get("banned") or []) | {player})
            mins[tgt] = mv
    gv["tm_minors"] = mins
    port.save_gv(gv)
    port.log(uid, uname, "tm_dow", {
        "faction": player, "wars": [{"by": NAMES[b], "target": NAMES[t]} for b, t in sorted(seen)],
        "cost": total, "paid": [cards[p]["name"] for p in pay], "war_preparations": warprep,
        **({"drew": drew} if warprep else {})})
    # the Muslim may bring in his other power (9.4 1a); the minors resolve (step 4)
    muslim_hit = sorted({t for _b, t in seen if t in ("nasrid", "north_africa")})
    # 9.4 step 4: "the order of resolution is chosen by the active player": the order he declared them in
    w["queue"] = list(dict.fromkeys(dc["target"] for dc in decls if dc["target"] in MINORS))
    w["declarer"] = player
    w["by_of"], w["also"] = {}, {}                    # both Muslim powers on Navarre: one check, two declarers (9.4)
    for dc in decls:
        if w["by_of"].setdefault(dc["target"], dc["by"]) != dc["by"]:
            w["also"][dc["target"]] = dc["by"]
    if muslim_hit and player != "muslim":
        dclr = w["by_of"][muslim_hit[0]]
        other = muslim_other(port.gv, dclr, muslim_hit[0])
        if other:
            w["step"] = "muslim_join"
            w["cur"] = {"declarer_power": dclr, "other": other}
            _save(port, st)
            return st
    _next_minor(port, st, uid, uname)
    return st


def muslim_join(port: Port, player: str, join: bool, uid=None, uname="") -> dict:
    st = state(port)
    w = (st or {}).get("war") or {}
    if not st or w.get("step") != "muslim_join" or player != "muslim":
        raise ValueError("Nothing to answer")
    cur = w["cur"]
    if join:
        gv = dict(port.gv or {})
        _set_relation(gv, cur["declarer_power"], cur["other"], "war")
        port.save_gv(gv)
    port.log(uid, uname, "tm_dow_muslim_join", {
        "faction": "muslim", "join": join, "power": NAMES[cur["other"]], "against": NAMES[cur["declarer_power"]]})
    w["step"], w["cur"] = "declare", None
    _next_minor(port, st, uid, uname)
    return st


def _next_minor(port: Port, st, uid, uname):
    """Resolve the next minor declared on (21.6 1a, without the declarer and the
    Deactivate player), then hand the choice to the winner."""
    w = st["war"]
    while w["queue"]:
        m = w["queue"].pop(0)
        mins = minors(port.gv)
        L = MINOR_LINES[m]
        from .minors import out_of_table
        comps = [p for p in L["act"] if p != w["declarer"] and port.has_player(p) and p not in out_of_table(port.gv, m)]
        if not comps:
            _resolved(port, m)
            port.log(uid, uname, "tm_minor_dow_resolved", {"minor": NAMES[m], "rolls": [], "winner": None})
            continue
        rolls = []
        for p in comps:
            die = port.die(why=f"TM 9.4 intervention in {m}: {p}")
            rolls.append({"faction": p, "die": die, "infl": mins[m]["infl"].get(p, 0),
                          "total": die + mins[m]["infl"].get(p, 0)})
        best = max(r["total"] for r in rolls)
        winner = next(p for p in L["act"] if any(r["faction"] == p and r["total"] == best for r in rolls))
        port.log(uid, uname, "tm_minor_dow_resolved", {
            "minor": NAMES[m], "rolls": rolls, "winner": winner, "declarer": w["declarer"]})
        from .ov_war import venice_barred
        if venice_barred(port.gv, m, winner):             # 20.9: no Muslim alliance with Venice during the war
            _resolved(port, m)
            port.log(uid, uname, "tm_minor_intervention", {"faction": winner, "minor": NAMES[m], "intervene": False,
                                                           "against": _against(w["by_of"][m], (w.get("also") or {}).get(m)),
                                                           "spaces": [], "barred": True})
            continue
        w["step"] = "intervene"
        w["cur"] = {"minor": m, "winner": winner, "rolls": rolls, "declarer_power": w["by_of"][m]}
        if (w.get("also") or {}).get(m):
            w["cur"]["also"] = w["also"][m]
        _save(port, st)
        return
    w["done"].append(w["declarer"])
    w["idx"] += 1
    w["step"], w["cur"], w["declarer"] = "declare", None, None
    _advance(port, st, uid, uname)


def _against(by: str, also: Optional[str] = None) -> str:
    return " and ".join(NAMES[q] for q in (by, also) if q)


def _resolved(port: Port, m):
    gv = dict(port.gv or {})
    mins = dict(gv.get("tm_minors") or {})
    mv = dict(mins.get(m) or {})
    mv["resolved"] = True
    mins[m] = mv
    gv["tm_minors"] = mins
    port.save_gv(gv)


def intervention(gv_now: dict, turn: int, m: str, player: str, declarer_power: str, also: Optional[str] = None):
    """9.4 step 4, Intervention: the minor becomes the winner's ally (21.2, minors.activate), at
    war with the power that declared war on it, and with the other Muslim power if it did too
    (also); where units of the winner and of a declarer share a space, those not in a space
    their power controls are displaced (12.5, events.separate_at_war), if that war is new: two powers at war
    already keep their sieges (the owner's ruling of 27 Dec 2026). (new gv, the names of
    the spaces moved, the displacement lines). Used by the War Segment and by the events that
    declare war on a minor for free (events.py)."""
    from . import events as EV
    from . import minors as MN
    gv = dict(gv_now or {})
    power = MN.control_power(m, player)
    declarers = [q for q in (declarer_power, also) if q]
    new = [q for q in declarers if relation(gv, *before_zahara(gv, power, q)) != "war"]
    for q in declarers:
        _set_relation(gv, *before_zahara(gv, power, q), "war")
    who = {player_of(q) for q in declarers}
    rep = MN.activate(gv, m, power, turn, [p for p in MINOR_LINES[m]["act"] if p not in who])
    displaced = list(rep.get("displaced") or [])
    for q in new:
        displaced += EV.separate_at_war(gv, turn, *before_zahara(gv, power, q))
    return gv, rep["moved"], displaced


def isolation_only(gv: dict, turn: int, winner: str, declarer: str) -> Optional[str]:
    """20.4: why the winner may only leave the minor isolated: Intervention would put Portugal and Spain
    at war in the compulsory period of the Peace of Alcaçovas (the owner's ruling of 27 Dec 2026)."""
    if {winner, player_of(declarer)} == {"portugal", "spain"} and _alc_in_force(gv, turn):
        return "Only Isolation: Portugal and Spain may not go to war during the Peace of Alcaçovas (20.4)."
    return None


def intervene(port: Port, player: str, yes: bool, uid=None, uname="") -> dict:
    st = state(port)
    w = (st or {}).get("war") or {}
    if not st or w.get("step") != "intervene" or (w.get("cur") or {}).get("winner") != player:
        raise ValueError("Nothing to answer")
    cur = w["cur"]
    m = cur["minor"]
    moved, displaced = [], []
    if yes and isolation_only(port.gv, port.turn, player, cur["declarer_power"]):
        raise ValueError(isolation_only(port.gv, port.turn, player, cur["declarer_power"]))
    spared = yes and na_only(port.gv, m, player, (cur["declarer_power"], cur.get("also")))
    if yes:
        gv, moved, displaced = intervention(port.gv, port.turn, m, player, cur["declarer_power"], cur.get("also"))
        port.save_gv(gv)
    _resolved(port, m)
    port.log(uid, uname, "tm_minor_intervention", {
        "faction": player, "minor": NAMES[m], "intervene": yes,
        "against": _against(cur["declarer_power"], cur.get("also")),
        "spaces": moved, **({"displaced": displaced} if displaced else {}), **({"na_only": True} if spared else {})})
    w["step"], w["cur"] = "declare", None
    _next_minor(port, st, uid, uname)
    return st


def skip(port: Port, uid=None, uname="") -> dict:
    """Moderator: close both segments (when the players did them by hand)."""
    st = state(port) or {"turn": port.turn, "captives": [], "war": {}}
    st["stage"] = "done"
    _save(port, st)
    port.log(uid, uname, "tm_dipl_done", {"turn": st["turn"], "by_hand": True})
    return st


# ── what one player sees ────────────────────────────────────────────────────

def to_declare(st, player: str) -> bool:
    """The War Segment (9.4) goes on, and this player has still to take his turn of it."""
    w = (st or {}).get("war") or {}
    if not st or st.get("stage") != "war" or player not in (w.get("order") or []):
        return False
    at = w["order"].index(player)
    return at > w["idx"] or (at == w["idx"] and w.get("step") == "declare")


def view(port: Port, me: Optional[str]) -> Optional[dict]:
    st = state(port)
    if not st:
        return None
    d = de._tm_board_def()
    sname = lambda s: (d["spaces"].get(s) or {}).get("name", s)
    out = {"turn": st["turn"], "stage": st["stage"], "captives": [], "war": None, "names": NAMES}
    for c in st["captives"]:
        x = dict(c)
        if me and c["owner"] == me and c["status"] == "open":
            x["keys"] = [{"id": k, "name": sname(k)} for k in home_keys(port.gv, port.turn, c["power"])]
        if me and c["captor"] == me and isinstance(c["roll"], dict) and c["roll"].get("ok") and not c["roll"].get("choice"):
            x["unrest_options"] = [{"id": s, "name": sname(s)} for s in unrest_options(port.gv, port.turn, c["power"])]
            x["pool"] = port.naval_pool()
        out["captives"].append(x)
    if me in ORDER:
        if port.has_player(me) and any(c["owner"] == me and c["status"] == "open" for c in st["captives"]):
            hand = port.hand(me)
            out["ransom_cards"] = [{"id": h["id"], "name": h["name"]} for h in hand if _ransom_card(h)]
            out["has_resource"] = any(h["deck_type"] in ("naval", "caravan") for h in hand)
    w = st.get("war") or {}
    if st["stage"] in ("war", "done") and w:
        cur = w.get("idx", 0) < len(w.get("order") or []) and w["order"][w["idx"]]
        out["war"] = {"order": w.get("order"), "current": cur if st["stage"] == "war" else None,
                      "step": w.get("step"), "done": w.get("done"), "cur": w.get("cur")}
        c = w.get("cur") or {}
        why = w.get("step") == "intervene" and isolation_only(port.gv, port.turn, c.get("winner"), c.get("declarer_power"))
        if why:
            out["war"]["cur"] = dict(c, isolation_only=why)
        if me and st["stage"] == "war" and w.get("step") == "declare" and cur == me:
            out["war"]["options"] = dow_options(port, me)
            out["war"]["pay_cards"] = payment_cards(port, me)
    if me and to_declare(st, me) and "options" not in (out["war"] or {}):      # before his turn: he may decide ahead (tm_plans)
        out["ahead"] = {"options": dow_options(port, me), "pay_cards": payment_cards(port, me)}
    return out


# ── 21.7 a Christian declaration of war on the Papacy ─────────────────────────

def papacy_dow_problem(gv: dict, player: str) -> Optional[str]:
    """Why this player may not declare war on the Papacy now (None: he may).
    21.7: a Christian power not allied with the Papacy, in the Action Phase, by
    paying one random card from his hand; no Diplomatic Status check follows."""
    if player not in ("spain", "france", "portugal"):
        return "Only a Christian power declares war on the Papacy this way (21.7)"
    by = MAIN_POWER[player]
    if relation(gv, by, "papacy") == "war":
        return "You are already at war with the Papacy"
    from . import minors as MN
    if MN.papacy_ally(gv) == player or relation(gv, by, "papacy") == "allied":
        return "You are allied with the Papacy"
    return None


def papacy_dow(gv: dict, player: str) -> dict:
    """Set the war (the card is paid by the caller). Returns the new gv."""
    gv = dict(gv)
    _set_relation(gv, MAIN_POWER[player], "papacy", "war")
    return gv

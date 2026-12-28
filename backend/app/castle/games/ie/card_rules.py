"""Imperial Elegy: what the cards in force change in the rules of the other modules, one question each.

  IE-032 American Civil War       The South takes one squadron of the UK's and one of France's while it lasts, and
                                  the CSA's ally keeps it for good, a colonial key more.
  IE-081 Conquest of Central Asia one Russian reserve army on the Asia submap outside the manpower: raised in a home
                                  key there, gone when it is found elsewhere at peace, left there at a demobilization.
  IE-094 The Boxer Rebellion      every player's units may enter a space with a Boxer army.
  IE-105 Impulsive Ruler          for its CP with three cards or fewer in the hand, and its event does not trigger; it
                                  does not go on to the next turn.

Only with "events" in ie_auto; without it each function answers as the rules did before."""
from typing import List, Optional

from . import control as C
from . import effects as EFF
from . import sequence as SEQ

THE_SOUTH = "the_south"
SOUTH_POWERS = ("uk", "france")
RULER = "IE-105"
RULER_HAND = 3


def on(gv: Optional[dict]) -> bool:
    return SEQ.auto(gv or {}, "events")


def _last(gv: dict) -> dict:
    return (gv or {}).get("ie_lasting") or {}


# ── IE-094 ───────────────────────────────────────────────────────────────────

def boxers(gv: dict, markers: list, sid: str) -> bool:
    return on(gv) and any(m.get("space") == sid and str(m.get("type") or "").startswith("m_boxer_army") for m in markers)


# ── IE-032 ───────────────────────────────────────────────────────────────────

def civil_war(gv: dict) -> bool:
    return on(gv) and bool(_last(gv).get("civil_war"))


def south_problem(gv: dict, markers: list, p: str, group, power, types: List[str]) -> Optional[str]:
    """Why these units of p do not go to The South: None, they do. group, power: of a marker."""
    if not civil_war(gv):
        return "The South is out of play (3.4.5)"
    if p not in SOUTH_POWERS:
        return "Only the UK and France send a squadron to The South in the American Civil War (IE-032)"
    if len(types) != 1 or not types[0].startswith(f"{p}_sq"):
        return "One naval squadron, and nothing else, goes to The South in the American Civil War (IE-032)"
    if any(m.get("space") == THE_SOUTH and group(m) == "naval" and power(m) == p for m in markers):
        return "You have a squadron in The South already: one at most (IE-032)"
    return None


def csa_ally(markers: list, p: str) -> bool:
    """The permanent alliance with the independent Confederate States: a colonial key more."""
    return any(m.get("type") == f"{p}_dipl" and m.get("space") == THE_SOUTH and int(m.get("face") or 0) == 1 for m in markers) \
        and any(m.get("type") == "m_csa_control" for m in markers)


# ── IE-081 ───────────────────────────────────────────────────────────────────

def asia(gv: dict, turn: Optional[int] = None) -> bool:
    return on(gv) and EFF.active(gv, "conquest_central_asia", turn)


def in_asia(sid: Optional[str]) -> bool:
    return (C.real().spaces.get(sid) or {}).get("map") == "asia"


def asia_armies(markers: list) -> List[dict]:
    """Russia's reserve armies standing on the map."""
    b = C.real()
    return [m for m in markers if m.get("space") in b.spaces and (b.pieces.get(m.get("type")) or {}).get("reserveArmy")
            and (b.pieces.get(m.get("type")) or {}).get("power") == "russia"]


def asia_recruit(bd, sid: str) -> bool:
    """build._army: the army raised here may be that reserve army (none stands on the Asia submap)."""
    return bool(bd.p == "russia" and asia(bd.gv, bd.turn) and in_asia(sid) and bd.is_home(sid)
                and not any(in_asia(m.get("space")) for m in asia_armies(bd.markers)))


def _at_peace(game) -> bool:
    from . import sequence_db as DB
    gv = game.game_variables or {}
    war = (DB.get(game) or {}).get("war") or {}
    return not gv.get("great_war") and "russia" not in sum((list(x) for x in (war.get("sides") or {}).values()), []) \
        and "russia" not in (war.get("attacker"), war.get("defender"))


def asia_gone(db, game, uid, uname) -> None:
    """After any action: "It is immediately eliminated if, during peacetime, it is not on the Asia submap"."""
    from . import end_db as END
    from . import sequence_db as DB
    gv = game.game_variables or {}
    if not asia(gv) or not DB.on(game) or not _at_peace(game):
        return
    ms = [m for m in gv.get("ie_markers") or [] if isinstance(m, dict)]
    out = [m for m in asia_armies(ms) if not in_asia(m.get("space"))]
    if not out:
        return
    END._save_markers(db, game, [m for m in ms if not any(m is x for x in out)])
    for m in out:
        DB.log(db, game, uid, uname, "ie_event", {
            "faction": "russia", "nid": "IE-081", "name": "Conquest of Central Asia",
            "text": f"The Russian reserve army in {C.real().spaces[m['space']].get('name')} is not on the Asia submap in peacetime: "
                    "eliminated"})


def asia_left(gv: dict, w: dict, m: dict, p: str) -> None:
    """war.Engine._demob, before a deployed reserve goes home: where one of Russia's stood on the Asia submap."""
    if p == "russia" and asia(gv) and in_asia(m.get("space")):
        w.setdefault("peace", {}).setdefault("asia", []).append(m["space"])


def asia_stays(db, game, w: Optional[dict]) -> None:
    """war_db, the war over: "RU may leave one reserve army on the map"."""
    from . import events as EV
    where = sorted(set(((w or {}).get("peace") or {}).get("asia") or []))
    if where and EV.live(game):
        EV.push(db, game, "asia_army", "russia", "IE-081", "Conquest of Central Asia", queue=True, spaces=where)


# ── IE-105 ───────────────────────────────────────────────────────────────────

def ruler_for_cp(db, game, player, card) -> bool:
    """"May be played for CP if you have <=3 cards in your hand (including this). If played for CP the event does not
    trigger." READING: the cards of the hand, the Home Card with them (National Goals are no cards of the hand)."""
    from . import events as EV
    from . import sequence_db as DB
    if card is None or card.card_natural_id != RULER or db is None or player is None or not EV.live(game):
        return False
    return sum(1 for i in DB._hand(db, game, player) if i.deck_type == "main") <= RULER_HAND

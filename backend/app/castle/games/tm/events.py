"""TM card events on the server, in batches (Phase 2, after the rule gaps;
docs/CASTLE_FASE2_DISENO.md section 17).

REGISTRY says, for every card whose event (or response or combat effect) the
server resolves, how far it goes: "auto" (everything the card says) or
"partial" (what it does, and what stays with the players). The page shows a
mark on those cards from it (schemas.CastleCardOut.automation), so it must
stay honest: a card is listed only once the server really does it.

An event played (deck_engine.play_card) runs its handler. A handler applies
what needs no choice; when the card asks the player to choose (spaces, a
leader, an option), it returns a form, kept in game_variables.tm_event until
the player answers it on the map (POST .../tm/event) or skips it to do it by
hand. Events played while one waits queue behind it. When the event is done,
the CP it gives are set on the impulse (9b), outside Headlines.

The card texts are those of the "Tanto Monta" card sheet (EN), checked
against the sections of the printed rulebook they cite.
"""
import copy
from typing import Callable, Dict, List, Optional

from ... import deck_engine as de
from . import engagement as E
from . import moves as mv


class Refused(Exception):
    pass


PLAYERS = ("muslim", "portugal", "spain", "france")
PNAME = {"muslim": "Muslim", "portugal": "Portugal", "spain": "Spain", "france": "France"}


# ── what the server does, card by card (the mark on the page) ───────────────

def _e(level, does, manual=""):
    return {"level": level, "does": does, "manual": manual}


WINDOWS = "Applied by the server when played in the windows of a field battle, an assault or a naval combat."
REGISTRY: Dict[str, dict] = {
    # combat and response cards, in the battle windows (PR 4a, 4b, 6)
    "TM-042": _e("auto", WINDOWS),
    "TM-043": _e("auto", WINDOWS),
    "TM-044": _e("auto", WINDOWS),
    "TM-045": _e("auto", WINDOWS),
    "TM-046": _e("auto", WINDOWS),
    "TM-047": _e("partial", "Both options, in the naval combat windows.",
                 "Kemal Reis's loan to the Nasrid for the rest of the turn."),
    "TM-048": _e("auto", "Both options: after a failed interception, and to cancel a Combat card in a battle or assault."),
    "TM-050": _e("auto", "Both options: after winning a field battle, and after an enemy avoids battle."),
    "TM-051": _e("auto", "Both options, in field battles and assaults."),
    "TM-052": _e("auto", "Both options: after the assault dice, and the immediate assault from the siege list."),
    "TM-053": _e("partial", "Before a field battle or assault: the units the player names are removed.",
                 "Played outside a battle."),
    "TM-054": _e("auto", "In the avoid-battle window of a move."),
    "TM-055": _e("auto", "The immediate assault from the siege list."),
    "TM-056": _e("auto", "After an assault that takes the space: the dice, the naval resource and the cards drawn."),
    "TM-057": _e("auto", "Both options, in naval moves."),
    "TM-059": _e("auto", "In the window before a move, assault, piracy or naval move."),
    "TM-061": _e("partial", "Before a field battle or assault: the militia the player names.",
                 "Played outside a battle."),
    "TM-062": _e("partial", "Cancels a card in the battle windows, and the events the server resolves (if its holder asks to pause).",
                 "Cancelling any other card."),
    # rulers and Popes (Phase 1)
    **{n: _e("partial", "The new ruler (Charisma, Administrative Value).", "Anything else the card says.")
       for n in ("TM-025", "TM-026", "TM-037", "TM-038")},
    **{n: _e("auto", "The new ruler, and the new leader replaces the old one on the map (18.x Leaders).")
       for n in ("TM-018", "TM-020", "TM-035", "TM-040")},
    **{n: _e("partial", "The new Pope.", "Resolving control of the Papacy (21.7).")
       for n in ("TM-015", "TM-027", "TM-032", "TM-039", "TM-041")},
    "TM-022": _e("partial", "Starts the Reconquest (the state of war).", "Zahara, its units and the VP."),
    "TM-106": _e("partial", "Signs the Peace of Alcaçovas and its clean-up.", "Checking that Castile meets the condition."),
    "TM-118": _e("partial", "Marks the Treaty of Barcelona.", "Ferdinand, Roussillon and the peace."),
    "TM-031": _e("partial", "The Beltranejos surrender.", "The rest of 20.4."),
    "TM-074": _e("partial", "The use before the Headlines (the hand seen, the card kept, Espionage given and its limits).",
                 "The Action Phase use."),
    "TM-075": _e("auto", "Remembered for the player all the turn: no Navigation Checks, Lost at Sea treated as no effect, no Winter plunder."),
    "TM-090": _e("auto", "The ruler's Administrative Value and Charisma for the turn and the next Card Draw."),
    "TM-016": _e("auto", "Places the 7 Burgundian independents on the War against Burgundy card; then Fight (1 CP) on the map.",
                 "France moves its 6 to 10 units to the card (a move)."),
    "TM-017": _e("auto", "Places the 5 Breton independents on the War in Brittany card; then Fight (1 CP) on the map.",
                 "France moves its 5 to 8 units to the card (a move)."),
    "TM-024": _e("auto", "Places the tribal insurgents (one per Portuguese settlement, at least 4) on the card; then Fight (1 CP).",
                 "Portugal moves its 5 to 9 units to the card (a move)."),
}


def automation(nid: Optional[str]) -> Optional[dict]:
    return REGISTRY.get(nid or "")


# ── the pending event (game_variables.tm_event) ─────────────────────────────

def pending(gv) -> Optional[dict]:
    p = (gv or {}).get("tm_event")
    return p if isinstance(p, dict) and p.get("nid") else None


def _form(title: str, fields: list, text: str = "") -> dict:
    return {"title": title, "text": text, "fields": fields}


def _pick(key: str, label: str, options: list, lo: int = 1, hi: int = 1) -> dict:
    return {"key": key, "label": label, "min": lo, "max": hi,
            "options": [o if isinstance(o, dict) else {"value": o, "label": o} for o in options]}


def _space_opts(ids) -> list:
    return sorted(({"value": s, "label": mv.place_name(s)} for s in ids), key=lambda o: o["label"])


def _chosen(answers: dict, field: dict) -> list:
    v = (answers or {}).get(field["key"])
    v = v if isinstance(v, list) else ([] if v in (None, "") else [v])
    allowed = {o["value"] for o in field["options"]}
    if any(x not in allowed for x in v):
        raise Refused(f"{field['label']}: not one of the options")
    if len(set(v)) != len(v):
        raise Refused(f"{field['label']}: the same option twice")
    if not field["min"] <= len(v) <= field["max"]:
        raise Refused(f"{field['label']}: choose {field['min']}" + (f" to {field['max']}" if field["max"] != field["min"] else ""))
    return v


def _field(p: dict, key: str) -> dict:
    return next(f for f in p["form"]["fields"] if f["key"] == key)


# ── helpers on the map ───────────────────────────────────────────────────────

def _ms(gv) -> list:
    gv.setdefault("tm_markers", [])
    return gv["tm_markers"]


def _board(gv, turn):
    return E.board(gv, turn)


def _occupied(gv, sid: str) -> bool:
    d = de._tm_board_def()
    for m in _ms(gv):
        if m.get("space") != sid:
            continue
        if m.get("kind") == "unit":
            return True
    return False


def _status(gv, sid: str, typ: str) -> bool:
    return any(m.get("kind") == "status" and m.get("type") == typ and m.get("space") == sid for m in _ms(gv))


def _vp(gv, player: str, typ: str, label: str, vp: int, once: bool = True) -> bool:
    store = ((gv.get("tm_vp") or {}).get("store") or {}).get(player) or []
    if once and any(isinstance(x, dict) and x.get("type") == typ for x in store):
        return False
    de._tm_add_vp(gv, player, [{"type": typ, "label": label, "vp": vp}])
    return True


def _flags(gv, player: str) -> dict:
    tv = dict(gv.get("tm_vp") or {})
    fl = dict(tv.get("flags") or {})
    mine = dict(fl.get(player) or {})
    return mine


def _set_flag(gv, player: str, key: str, val=True) -> None:
    tv = dict(gv.get("tm_vp") or {})
    fl = dict(tv.get("flags") or {})
    mine = dict(fl.get(player) or {})
    mine[key] = val
    fl[player] = mine
    tv["flags"] = fl
    gv["tm_vp"] = tv


def _main_spaces() -> List[str]:
    return [s for s, sp in de._tm_board_def()["spaces"].items() if sp.get("type")]


# ── the noble houses (20.7) ──────────────────────────────────────────────────

HOUSES = [("armagnac", "Armagnac"), ("orleans", "Orléans"), ("anjou", "Anjou"), ("bourbon", "Bourbon"),
          ("navarre", "Foix-Navarre"), ("alencon", "Alençon")]
LEVELS = ["start", "0", "1", "2", "3", "4", "5"]


def _noble(gv, house: str) -> Optional[dict]:
    return next((m for m in _ms(gv) if m.get("kind") == "piece" and m.get("type") == "noble_" + house), None)


def noble_level(gv, house: str) -> int:
    """-1 on the start box, else 0 to 5."""
    m = _noble(gv, house)
    lv = (m.get("space") or "").split(".")[-1] if m else "start"
    return LEVELS.index(lv) - 1 if lv in LEVELS else -1


def shift_noble(gv, house: str, by: int) -> dict:
    """Moves a house's loyalty marker; the first time at 5, France takes that house's VP (20.7)."""
    m = _noble(gv, house)
    if m is None:
        m = {"kind": "piece", "type": "noble_" + house, "space": f"noble.{house}.start"}
        _ms(gv).append(m)
    old = noble_level(gv, house)
    new = max(-1, min(5, old + by))
    m["space"] = f"noble.{house}.{LEVELS[new + 1]}"
    out = {"house": dict(HOUSES)[house], "from": old, "to": new}
    if new == 5 and old < 5:
        vpm = next((x for x in _ms(gv) if x.get("kind") == "piece" and x.get("type") == "noble_vp_" + house
                    and str(x.get("space") or "").startswith("noble.")), None)
        store = ((gv.get("tm_vp") or {}).get("store") or {}).get("france") or []
        if not any(isinstance(x, dict) and x.get("type") == "noble_vp_" + house for x in store):
            if vpm is not None:
                _ms(gv).remove(vpm)
            de._tm_add_vp(gv, "france", [{"type": "noble_vp_" + house, "label": f"{dict(HOUSES)[house]} 1 VP", "vp": 1}])
            out["vp"] = 1
    return out


def _house_opts(houses=None) -> list:
    return [{"value": h, "label": n} for h, n in HOUSES if h != "navarre" and (houses is None or h in houses)]


# ── the handlers: begin(port, player) -> form | None; finish(port, player, p, answers) -> form | None ──

class H:
    def __init__(self, begin, finish=None, cp=None):
        self.begin, self.finish, self.cp = begin, finish, cp


# TM-014 Portugal, Owner of the Atlantic (20.3)
ATLANTIC = ("tangier", "asilah", "mazagan", "anfa", "agadir", "sale", "safi")


def atlantic_ports(gv, turn) -> List[str]:
    b = _board(gv, turn)
    return [s for s in ATLANTIC if b.player_of(b.controller(s)) == "portugal" and not _status(gv, s, "unrest")]


def _atlantic(port, player):
    gv = port.gv()
    held = atlantic_ports(gv, port.turn())
    n = len(held)
    rep = {"ports": [mv.place_name(s) for s in held], "n": n}
    if n >= 5:
        _vp(gv, "portugal", "vp_master_3", "Master of the Atlantic (3 VP)", 3, once=False)
        rep["vp"] = 3
    elif n == 4:
        _vp(gv, "portugal", "vp_master_2", "Master of the Atlantic (2 VP)", 2, once=False)
        rep["vp"] = 2
    elif n == 3:
        d = port.roll(1, "TM-014 Portugal, Owner of the Atlantic: 4+ for 1 VP")
        rep["die"] = d[0]
        if d[0] >= 4:
            _vp(gv, "portugal", "vp_master_1", "Master of the Atlantic (1 VP)", 1, once=False)
            rep["vp"] = 1
        else:
            port.save_gv(gv)
            rep["card"] = bool(getattr(port, "draw_to_hand", lambda *a: False)("portugal", "main"))
            port.log("tm_event", {"nid": "TM-014", "player": player, **rep})
            return None
    else:
        rep["vp"] = 0
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-014", "player": player, **rep})
    return None


# TM-016, TM-017, TM-024: the foreign wars begin (20.9)
def _war(box: str, n_fn, ctype: str):
    def begin(port, player):
        gv = port.gv()
        n = n_fn(gv)
        for _ in range(n // 2):
            _ms(gv).append({"kind": "unit", "space": box, "ctype": ctype, "v": 2})
        if n % 2:
            _ms(gv).append({"kind": "unit", "space": box, "ctype": ctype, "v": 1})
        port.save_gv(gv)
        port.log("tm_event", {"nid": {"war_burgundy": "TM-016", "war_brittany": "TM-017"}.get(box, "TM-024"),
                              "player": player, "war": mv.place_name(box), "independents": n})
        return None
    return begin


def _settlements(gv) -> int:
    cols = gv.get("colonies") if isinstance(gv.get("colonies"), dict) else {}
    return sum(1 for c in cols.values() if isinstance(c, dict) and c.get("owner") == "portugal")


# TM-070 Consolidating Royal Power / TM-077 Intrigues at the French Court (20.7)
def _consolidate_begin(port, player):
    gv = port.gv()
    if all(noble_level(gv, h) >= 5 for h, _n in HOUSES if h != "navarre"):
        _vp(gv, "france", "vp_consolidation", "Consolidation of Power (2 VP)", 2, once=False)
        port.save_gv(gv)
        port.log("tm_event", {"nid": "TM-070", "player": player, "all_loyal": True, "vp": 2})
        return None
    return _form("Consolidating Royal Power", [
        _pick("mode", "Loyalty", [{"value": "three", "label": "3 houses, 1 level each"},
                                  {"value": "one", "label": "1 house, 2 levels"}]),
        _pick("houses", "Houses", _house_opts(), 1, 3)])


def _consolidate_finish(port, player, p, answers):
    mode = _chosen(answers, _field(p, "mode"))[0]
    hs = _chosen(answers, _field(p, "houses"))
    if mode == "one" and len(hs) != 1:
        raise Refused("Two levels go to a single house")
    if mode == "three" and len(hs) != min(3, len(_field(p, "houses")["options"])):
        raise Refused("Choose three houses")
    gv = port.gv()
    moved = [shift_noble(gv, h, 2 if mode == "one" else 1) for h in hs]
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-070", "player": player, "nobles": moved})
    return None


def _intrigues_begin(port, player):
    return _form("Intrigues at the French Court", [
        _pick("mode", "Loyalty", [{"value": "two", "label": "2 houses, 2 levels each"},
                                  {"value": "five", "label": "5 houses, 1 level each"}]),
        _pick("houses", "Houses", _house_opts(), 1, 5)])


def _intrigues_finish(port, player, p, answers):
    mode = _chosen(answers, _field(p, "mode"))[0]
    hs = _chosen(answers, _field(p, "houses"))
    if len(hs) != (2 if mode == "two" else 5):
        raise Refused("Choose two houses" if mode == "two" else "Choose five houses")
    gv = port.gv()
    moved = [shift_noble(gv, h, -2 if mode == "two" else -1) for h in hs]
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-077", "player": player, "nobles": moved})
    return None


# TM-085 Peasant Revolts / TM-102 Catalan Presses (unrest)
CATALAN = ("puigcerda", "barcelona", "vic", "lerida", "gerona", "ampurias", "palamos", "tarragona")


def _unrest_ok(gv, sid) -> bool:
    return not _occupied(gv, sid) and not _status(gv, sid, "unrest")


def _peasants_begin(port, player):
    gv = port.gv()
    opts = [s for s in _main_spaces() if _unrest_ok(gv, s)]
    return _form("Peasant Revolts", [_pick("spaces", "Unrest in 5 unoccupied spaces", _space_opts(opts), min(5, len(opts)), 5)])


def _catalan_begin(port, player):
    gv = port.gv()
    opts = [s for s in CATALAN if _unrest_ok(gv, s)]
    if not opts:
        _vp(gv, "france", "vp_remences", "Remences (1 VP)", 1)
        port.save_gv(gv)
        port.log("tm_event", {"nid": "TM-102", "player": player, "unrest": [], "vp": 1})
        return None
    return _form("Catalan Presses, Pere Joan Sala", [_pick("spaces", "Unrest in up to 4 of these spaces", _space_opts(opts), 0, 4)])


def _unrest_finish(nid, vp=None):
    def finish(port, player, p, answers):
        sel = _chosen(answers, _field(p, "spaces"))
        gv = port.gv()
        for s in sel:
            if not _unrest_ok(gv, s):
                raise Refused(f"{mv.place_name(s)} is occupied or already in unrest")
            _ms(gv).append({"kind": "status", "type": "unrest", "space": s})
        rep = {"nid": nid, "player": player, "unrest": [mv.place_name(s) for s in sel]}
        if vp and _vp(gv, *vp):
            rep["vp"] = vp[3]
        port.save_gv(gv)
        port.log("tm_event", rep)
        return None
    return finish


# TM-086 Poisoned Wine: a leader to the Turn Track
def _leaders_on_map(gv) -> list:
    d = de._tm_board_def()
    out = []
    for m in _ms(gv):
        sp = str(m.get("space") or "")
        if m.get("kind") == "leader" and sp and not sp.startswith(("dungeon.", "turn_track")) and sp in d["spaces"] | d.get("seas", {}):
            out.append({"value": m["id"], "label": f"{(d['leaders'].get(m['id']) or {}).get('name', m['id'])} ({mv.place_name(sp)})"})
    return sorted(out, key=lambda o: o["label"])


def _poison_begin(port, player):
    gv = port.gv()
    opts = _leaders_on_map(gv)
    if not opts:
        port.log("tm_event", {"nid": "TM-086", "player": player, "leader": None})
        return None
    return _form("Poisoned Wine", [_pick("leader", "Leader to the Turn Track", opts)])


def _poison_finish(port, player, p, answers):
    lid = _chosen(answers, _field(p, "leader"))[0]
    gv = port.gv()
    m = next(x for x in _ms(gv) if x.get("kind") == "leader" and x.get("id") == lid)
    frm = m.get("space")
    m["space"] = "turn_track"
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-086", "player": player, "leader": (de._tm_board_def()["leaders"].get(lid) or {}).get("name", lid),
                          "from": mv.place_name(frm)})
    return None


# TM-088 Rise of the Universities
UNIV = {"muslim": "m", "spain": "s", "france": "f", "portugal": "p"}


def _univ_begin(port, player):
    gv = port.gv()
    if _flags(gv, player).get("university"):
        rep = {"nid": "TM-088", "player": player, "developed": True}
        if _vp(gv, player, f"vp_univ_{UNIV[player]}3", "University 3", 3):
            rep["vp"] = 3
        port.save_gv(gv)
        port.log("tm_event", rep)
        return None
    return _form("Rise of the Universities", [_pick("mode", "Your University box is empty", [
        {"value": "vp", "label": "Gain 1 VP and 4 CP"}, {"value": "dev", "label": "Place a development marker and 3 CP"}])])


def _univ_finish(port, player, p, answers):
    mode = _chosen(answers, _field(p, "mode"))[0]
    gv = port.gv()
    rep = {"nid": "TM-088", "player": player, "choice": mode}
    if mode == "vp":
        if _vp(gv, player, f"vp_univ_{UNIV[player]}1", "University 1", 1):
            rep["vp"] = 1
    else:
        _set_flag(gv, player, "university")
    p.setdefault("data", {})["cp"] = 4 if mode == "vp" else 3
    port.save_gv(gv)
    port.log("tm_event", rep)
    return None


# TM-091 School of Sagres, Henry the Navigator (20.3)
def _sagres(port, player):
    gv = port.gv()
    rep = {"nid": "TM-091", "player": player}
    if _vp(gv, "portugal", "vp_henry", "Henry the Navigator (1 VP)", 1):
        rep["vp"] = 1
    port.save_gv(gv)
    port.log("tm_event", rep)
    return None


# TM-105 Maritime Technology: for Portugal or Spain
def _tech_begin(port, player):
    return _form("Maritime Technology", [_pick("player", "For", [{"value": "portugal", "label": "Portugal"},
                                                                  {"value": "spain", "label": "Spain"}])])


def _tech_finish(port, player, p, answers):
    who = _chosen(answers, _field(p, "player"))[0]
    gv = port.gv()
    _set_flag(gv, who, "tech")
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-105", "player": player, "for": who})
    return None


# TM-117 Black Plague: one Plague marker and two more next to it (not by sea or passes)
def _plague_begin(port, player):
    gv = port.gv()
    opts = [s for s in _main_spaces() if not _status(gv, s, "plague")]
    return _form("Black Plague", [_pick("first", "The first Plague marker", _space_opts(opts)),
                                  _pick("next", "Two more, next to it (not by sea or passes)", _space_opts(opts), 2, 2)])


def _plague_finish(port, player, p, answers):
    first = _chosen(answers, _field(p, "first"))[0]
    nxt = _chosen(answers, _field(p, "next"))
    near = set(E.neighbours(first, passes=False))
    if first in nxt or any(s not in near for s in nxt):
        raise Refused(f"The other two must be next to {mv.place_name(first)} by a road (not by sea or passes)")
    gv = port.gv()
    for s in [first] + nxt:
        _ms(gv).append({"kind": "status", "type": "plague", "space": s})
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-117", "player": player, "plague": [mv.place_name(s) for s in [first] + nxt]})
    return None


HANDLERS: Dict[str, H] = {
    "TM-014": H(_atlantic),
    "TM-016": H(_war("war_burgundy", lambda gv: 7, "independent.reg.2-1")),
    "TM-017": H(_war("war_brittany", lambda gv: 5, "independent.reg.2-1")),
    "TM-024": H(_war("tribal_insurrection", lambda gv: max(4, _settlements(gv)), "tribal.reg.2-1")),
    "TM-070": H(_consolidate_begin, _consolidate_finish, cp=lambda player, p: 4 if player == "france" else 3),
    "TM-077": H(_intrigues_begin, _intrigues_finish, cp=2),
    "TM-085": H(_peasants_begin, _unrest_finish("TM-085")),
    "TM-086": H(_poison_begin, _poison_finish),
    "TM-088": H(_univ_begin, _univ_finish, cp=lambda player, p: (p.get("data") or {}).get("cp")),
    "TM-091": H(_sagres, cp=lambda player, p: None if player == "portugal" else 5),
    "TM-102": H(_catalan_begin, _unrest_finish("TM-102", ("france", "vp_remences", "Remences (1 VP)", 1))),
    "TM-105": H(_tech_begin, _tech_finish),
    "TM-117": H(_plague_begin, _plague_finish),
}

REGISTRY.update({
    "TM-014": _e("auto", "Counts Portugal's Atlantic ports (20.3; none in unrest) and gives the VP; with three, the die and, on 1-3, a card to Portugal."),
    "TM-070": _e("auto", "Loyalty of the houses the player chooses (and their 1 VP at level 5 the first time); 2 VP if all were loyal; the CP."),
    "TM-077": _e("auto", "Loyalty of the houses the player chooses; the 2 CP."),
    "TM-085": _e("auto", "Unrest in the 5 unoccupied spaces the player chooses."),
    "TM-086": _e("partial", "The leader the player chooses goes to the Turn Track.",
                 "Placing it again next turn (a controlled home key, fortress or strategic space)."),
    "TM-088": _e("auto", "The University box: 3 VP with a development marker, else the player's choice (1 VP and 4 CP, or the marker and 3 CP)."),
    "TM-091": _e("partial", "Portugal's VP; 5 CP when another player plays it. Exploration already knows it was played.",
                 "Building three Naos a turn and settlements in Zones 1 to 3 (checked by the players)."),
    "TM-102": _e("auto", "Unrest in the listed spaces the player chooses; France's VP."),
    "TM-105": _e("auto", "The Maritime Technology marker for Portugal or Spain (used by Navigation, Terra Incognita and trade)."),
    "TM-117": _e("partial", "The three Plague markers (the other two next to the first by road); leaving them is checked (13.1).",
                 "No moving into them or recruiting there for the rest of the Action Phase."),
})


# ── the flow ─────────────────────────────────────────────────────────────────

def has_handler(nid: Optional[str]) -> bool:
    return nid in HANDLERS


def on_play(port, nid: str, name: str, player: str, headline: bool = False) -> Optional[dict]:
    """An event played: run it, or queue it behind the one waiting. Returns the pending event, if any."""
    h = HANDLERS.get(nid)
    if not h:
        return None
    gv = port.gv()
    if pending(gv):
        q = list(gv.get("tm_event_queue") or []) + [{"nid": nid, "name": name, "player": player, "headline": headline}]
        port.save_gv(dict(gv, tm_event_queue=q))
        port.log("tm_event_queued", {"nid": nid, "name": name, "player": player})
        return pending(gv)
    return _run(port, nid, name, player, headline)


def _run(port, nid, name, player, headline) -> Optional[dict]:
    h = HANDLERS[nid]
    form = h.begin(port, player)
    p = {"nid": nid, "name": name, "player": player, "headline": headline, "turn": port.turn(), "data": {},
         "level": (REGISTRY.get(nid) or {}).get("level")}
    if form:
        p["form"] = form
        port.save_gv(dict(port.gv(), tm_event=p))
        port.log("tm_event_ask", {"nid": nid, "name": name, "player": player, "title": form["title"]})
        return p
    _done(port, p)
    return pending(port.gv())


def _done(port, p: dict) -> None:
    h = HANDLERS[p["nid"]]
    cp = h.cp(p["player"], p) if callable(h.cp) else h.cp
    gv = port.gv()
    gv.pop("tm_event", None)
    q = list(gv.get("tm_event_queue") or [])
    nxt = q.pop(0) if q else None
    gv["tm_event_queue"] = q
    port.save_gv(gv)
    if cp is not None and not p.get("headline"):
        setter = getattr(port, "event_cp", None)
        if setter:
            setter(p["player"], int(cp))
    if nxt:
        _run(port, nxt["nid"], nxt["name"], nxt["player"], nxt.get("headline", False))


def answer(port, by: str, answers: dict, moderator: bool = False) -> Optional[dict]:
    p = pending(port.gv())
    if not p:
        raise Refused("No event is waiting")
    if by != p["player"] and not moderator:
        raise Refused(f"{PNAME.get(p['player'], p['player'])} answers this event")
    p = copy.deepcopy(p)
    form = HANDLERS[p["nid"]].finish(port, p["player"], p, answers or {})
    if form:
        p["form"] = form
        port.save_gv(dict(port.gv(), tm_event=p))
        return p
    _done(port, p)
    return pending(port.gv())


def skip(port, by: str, moderator: bool = False) -> Optional[dict]:
    """The event is resolved by hand instead."""
    p = pending(port.gv())
    if not p:
        raise Refused("No event is waiting")
    if by != p["player"] and not moderator:
        raise Refused(f"{PNAME.get(p['player'], p['player'])} decides this event")
    port.log("tm_event_by_hand", {"nid": p["nid"], "name": p["name"], "player": p["player"]})
    gv = port.gv()
    gv.pop("tm_event", None)
    q = list(gv.get("tm_event_queue") or [])
    nxt = q.pop(0) if q else None
    gv["tm_event_queue"] = q
    port.save_gv(gv)
    if nxt:
        _run(port, nxt["nid"], nxt["name"], nxt["player"], nxt.get("headline", False))
    return pending(port.gv())

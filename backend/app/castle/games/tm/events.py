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

The card texts are those loaded in CASTLE (staging, GET /api/castle/cards/export),
checked against the sections of the printed rulebook they cite.
"""
import copy
import json
from typing import Callable, Dict, List, Optional

from ... import deck_engine as de
from . import engagement as E
from . import moves as mv
from . import kemal as KR
from . import borgia as BG
from . import movecheck as C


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
    "TM-047": _e("auto", "Both options, in the naval combat windows; Kemal Reis joins the Nasrid combat and stays lent to the "
                         "Nasrids for the rest of the turn."),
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
    "TM-025": _e("auto", "Boabdil as Muslim ruler when its conditions are met (asked when played, rechecked each Winter from Turn 5), "
                         "his Administrative Rating 1 while the Nasrids hold Gibraltar, and the card out of play when they surrender."),
    "TM-026": _e("auto", "The new ruler (Charisma, Administrative Value); the Leader Table replaces Muley Hacén's counter with "
                         "Boabdil in the Card Draw Phase of Turn 3, before the card (in the deck from Turn 3) can be played."),
    "TM-037": _e("partial", "The new ruler (Charisma, Administrative Value).", "Anything else the card says."),
    "TM-038": _e("partial", "The new ruler (Charisma, Administrative Value) and the card drawn by its player.",
                 "In the next Card Draw Phase, Spain showing 3 cards to France, who keeps one."),
    **{n: _e("auto", "The new ruler, and the new leader replaces the old one on the map (18.x Leaders).")
       for n in ("TM-018", "TM-020", "TM-035", "TM-040")},
    **{n: _e("partial", "The new Pope.", "Resolving control of the Papacy (21.7).")
       for n in ("TM-015", "TM-027", "TM-032", "TM-039", "TM-041")},
    "TM-022": _e("partial", "Starts the Reconquest (the state of war).", "Zahara, its units and the VP."),
    "TM-106": _e("auto", "Checks that Castile holds a Beltranejos home key or two of their strategic home spaces, then signs the "
                         "Peace of Alcaçovas with all its immediate effects (20.4): the war over and peace for two turns, the War at "
                         "Sea, Portugal and the Beltranejos apart (units displaced), Portugal out of the Canaries, Portugal 3 VP, "
                         "the wedding of Isabella and Afonso, the home spaces returned with the bonus VP, and Spain's card of war "
                         "reparations."),
    "TM-118": _e("partial", "Marks the Treaty of Barcelona.", "Ferdinand, Roussillon and the peace."),
    "TM-031": _e("auto", "Checks the Peace of Alcaçovas is in force; the Beltranejos surrender; the treaty marked (a war between "
                         "Spain and Portugal costs 6 CP, piracy between them 3 CP); the war at sea over; Portugal's 2 VP. "
                         "Founding a settlement warns of the limits (Portugal not in Ocean Zones 7 and 8, Spain not in 4 to 6)."),
    "TM-074": _e("partial", "The use before the Headlines (the hand seen, the card kept, Espionage given and its limits).",
                 "The Action Phase use."),
    "TM-075": _e("auto", "Remembered for the player all the turn: no Navigation Checks, Lost at Sea treated as no effect, no Winter plunder."),
    "TM-090": _e("auto", "The ruler's Administrative Value and Charisma for the turn and the next Card Draw."),
    "TM-016": _e("auto", "Places the 7 Burgundian independents on the War against Burgundy card, and France chooses its 6 to 10 units "
                         "and a leader from the map to go onto it (20.9); then Fight (1 CP) on the map."),
    "TM-017": _e("auto", "Places the 5 Breton independents on the War in Brittany card, and France chooses its 5 to 8 units "
                         "and a leader from the map to go onto it (20.9); then Fight (1 CP) on the map."),
    "TM-024": _e("auto", "Places the tribal insurgents (one per Portuguese settlement, at least 4) on the card, and Portugal "
                         "chooses its 5 to 9 units and a leader from the map to go onto it (20.9); then Fight (1 CP)."),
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
    """A field of a form. With "count" added to it, its options "class|1", "class|2"… are the units of
    each class one by one, and the page asks how many of each."""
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


# A Mandatory Event is never discarded by choice (a random discard or draw may take it):
# the owner's ruling of 4 Dec 2026.
MANDATORY_KEPT = ("mandatory",)
# 6.1: Home cards "can never be taken from a power's hand when ... a specific card is chosen (Event card play)"
NOT_CHOSEN = ("home",) + MANDATORY_KEPT


def _n_choosable(port, player: str) -> int:
    """How many cards of the hand an event may have its player choose (NOT_CHOSEN)."""
    return sum(1 for c in port.hand_cards(player) if not c.get("home") and not c.get("mandatory")) if getattr(port, "hand_cards", None) else 0


def _choosable(port, player: str) -> bool:
    return _n_choosable(port, player) > 0


def _hand_pick(key: str, label: str, of: str, exclude=(), only=None, lo: int = 1, hi: int = 1, resources: bool = False) -> dict:
    """A choice among the cards of a player's hand (with resources: its resources too). The form names
    no card (the game's variables are the table's to see): the page fills it from that player's own
    hand; the server checks the answer."""
    return {"key": key, "label": label, "min": lo, "max": hi, "options": [],
            "hand": dict({"of": of, "exclude": list(exclude)}, **({"only": [int(x) for x in only]} if only else {}),
                         **({"resources": True} if resources else {}))}


def _hand_chosen(port, p: dict, answers: dict, key: str) -> List[int]:
    f = _field(p, key)
    h = f["hand"]
    v = (answers or {}).get(key)
    v = v if isinstance(v, list) else ([] if v in (None, "") else [v])
    try:
        ids = [int(x) for x in v]
    except (TypeError, ValueError):
        raise Refused(f"{f['label']}: not a card of the hand")
    src = getattr(port, "payables" if h.get("resources") else "hand_cards", lambda f_: [])
    hand = {c["id"]: c for c in src(h["of"])}
    ok = lambda c: not ("home" in h["exclude"] and c.get("home")) and not ("bull" in h["exclude"] and c.get("nid") == "TM-130") \
        and not ("mandatory" in h["exclude"] and c.get("mandatory")) and (not h.get("only") or c["id"] in h["only"])
    if any(i not in hand or not ok(hand[i]) for i in ids) or len(set(ids)) != len(ids):
        raise Refused(f"{f['label']}: not one of the cards you may choose")
    if not f["min"] <= len(ids) <= f["max"]:
        raise Refused(f"{f['label']}: choose {f['min']}" + (f" to {f['max']}" if f["max"] != f["min"] else ""))
    return ids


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


def _main_spaces(b=None) -> List[str]:
    # Paris is a special zone, never an event's target (2.3), never under Plague or Unrest (21.7); with the board b,
    # only the spaces in play: the Berber ones "enter play on Turn 4; before that time they are ignored" (2.4)
    return [s for s, sp in de._tm_board_def()["spaces"].items() if sp.get("type") and s != "paris" and (b is None or b.in_play(s))]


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


# TM-014 Portugal, Master of the Atlantic (20.3)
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
        d = port.roll(1, "TM-014 Portugal, Master of the Atlantic: 4+ for 1 VP")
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
FW_NID = {"war_burgundy": "TM-016", "war_brittany": "TM-017", "tribal_insurrection": "TM-024"}
FW_DEPLOYED = "tm_fw_deployed"       # {box: turn}: the power sent its units onto the card for this war


def _war(box: str, n_fn, ctype: str):
    def begin(port, player):
        gv = port.gv()
        n = n_fn(gv)
        _add_units(gv, box, ctype, n)       # one at a time: save_gv re-makes them, within the pool (5.3)
        dep = dict(gv.get(FW_DEPLOYED) or {})
        dep.pop(box, None)                  # a new war: its deployment is still to come
        gv[FW_DEPLOYED] = dep
        port.save_gv(gv)
        port.log("tm_event", {"nid": FW_NID[box], "player": player, "war": mv.place_name(box), "independents": n})
        return fw_deploy_form(port.gv(), box)
    return begin


# 20.9: "The French or Portuguese player then selects the number of units designated on the
# card from any location on the map (except a space under siege, the Garrison space against
# England, or another Foreign War) and moves those units onto the card ... Army leaders may be
# selected from any location from the board (even under siege)". The cards: Burgundy 6 to 10,
# Brittany 5 to 8, Tribal Insurrection 5 to 9, and one leader if desired. Fewer in play than the
# minimum: all of them go, and the first units recruited go there (actions._fw_short).
# The French player's report of 17 Dec 2026: CASTLE never asked for this step.
def fw_deploy_options(gv, box: str) -> tuple:
    from . import foreign_war as FW
    power = FW.WARS[box]["power"]
    spaces = de._tm_board_def()["spaces"]
    sg = E.sieges(gv)
    sids = sorted({m["space"] for m in _ms(gv) if m.get("kind") == "unit" and m.get("space") in spaces
                   and m["space"] not in sg and E._power(m) == power})
    units = [o for s in sids for o in _slots_of(gv, s, [power])]
    names = de._tm_board_def()["leaders"]
    leaders = sorted(({"value": f"{m['space']}|{m['id']}",
                       "label": f"{(names.get(m['id']) or {}).get('name', m['id'])} in {mv.place_name(m['space'])}"}
                      for m in _ms(gv) if m.get("kind") == "leader" and m.get("space") in spaces
                      and E._power(m) == power and E._is_army_leader(m)), key=lambda o: o["label"])
    return units, leaders


def fw_deploy_form(gv, box: str) -> Optional[dict]:
    from . import foreign_war as FW
    from .actions import FW_LIMITS
    w = FW.WARS[box]
    units, leaders = fw_deploy_options(gv, box)
    lo, hi = FW_LIMITS.get(box) or (0, 99)
    if not units and not leaders:
        return None
    n = len(units)
    fields = [_pick("units", f"The units that go onto the card ({lo} to {hi}; one box per unit)", units, min(lo, n), min(hi, n))]
    if leaders:
        fields.append(_pick("leader", "An army leader with them (if you wish; only the best Battle Rating counts)", leaders, 0, 1))
    text = (f"{w['label']} (20.9): {mv.power_name(w['power'])} takes {lo} to {hi} units off the map onto the card "
            "(not from a space under siege). They stay there until the war is won.")
    if n < lo:
        text += f"\nYou have only {n} that can go: all of them go, and your first units recruited go there too."
    return _form(w["label"], fields, text) | {"who": E.player_of(w["power"]), "data": {"box": box}}


def refit_deploy(gv: dict) -> dict:
    """The form of a deployment (20.9) made again with the units the map has now (5.3: a dismount at any time)."""
    p = pending(gv)
    box = ((p or {}).get("data") or {}).get("box")
    if not p or p["nid"] not in (*FW_NID.values(), *FW_LATER.values()) or not (p.get("form") or {}).get("fields"):
        return gv
    form = fw_deploy_form(gv, box)
    if not form or form["fields"] == p["form"]["fields"]:
        return gv
    p = copy.deepcopy(p)
    _set_form(p, form)
    return dict(gv, tm_event=p)


def fw_deploy_due(gv, box: str) -> bool:
    """A war under way whose power has nothing on the card and never deployed (a war begun
    before CASTLE asked for it: the game of 17 Dec 2026)."""
    from . import foreign_war as FW
    if box not in FW.WARS or not FW.independents_left(gv, box) or box in (gv.get(FW_DEPLOYED) or {}):
        return False
    power = FW.WARS[box]["power"]
    return not any(m.get("space") == box and E._power(m) == power for m in _ms(gv) if m.get("kind") in ("unit", "leader"))


def _fw_deploy_finish(port, player, p, answers):
    box = p["data"]["box"]
    gv = port.gv()
    units, leaders = fw_deploy_options(gv, box)
    ok_u, ok_l = {o["value"] for o in units}, {o["value"] for o in leaders}
    picks = _chosen(answers, _field(p, "units"))
    lid = _chosen(answers, _field(p, "leader")) if any(f["key"] == "leader" for f in p["form"]["fields"]) else []
    if any(v not in ok_u for v in picks) or any(v not in ok_l for v in lid):
        # the form made again with what the map has now: with the old one no answer might be left
        form = fw_deploy_form(gv, box)
        if form and form["fields"] == p["form"]["fields"]:
            raise Refused("The map has changed: choose again")
        return form
    per: Dict[tuple, int] = {}
    for v in picks:
        sid, rest = v.split("|", 1)                    # "sid|power|kind|face|k" (_slots_of)
        cls = rest.rsplit("|", 1)[0]
        per[(sid, cls)] = per.get((sid, cls), 0) + 1
    moved = [f"{k} {mv.cls_label(cls)} from {mv.place_name(sid)}" for (sid, cls), k in sorted(per.items())]
    try:
        out = gv
        for (sid, cls), k in sorted(per.items()):
            out = E.relocate(out, sid, box, [{"cls": cls, "n": k}])
        gv = out
    except E.Refused as e:                             # 5.3: together the counters may show them all
        from . import spring as SPR
        ms = SPR.moved_together(_ms(gv), [(sid, cls, k, box, k) for (sid, cls), k in sorted(per.items())])
        if ms is None:
            raise Refused(str(e))
        gv = dict(gv, tm_markers=ms)
    lead = None
    for v in lid:
        sid, l = v.split("|", 1)
        gv = E.relocate(gv, sid, box, [{"item": {"kind": "leader", "id": l}}])
        lead = (de._tm_board_def()["leaders"].get(l) or {}).get("name", l)
    dep = dict(gv.get(FW_DEPLOYED) or {})
    dep[box] = port.turn()
    gv[FW_DEPLOYED] = dep
    port.save_gv(gv)
    port.log("tm_event", {"nid": FW_NID[box], "player": p.get("asks") or player, "war": mv.place_name(box),
                          "deployed": moved, "units": len(picks), "leader": lead})
    return None


def _fw_late_begin(box: str):
    def begin(port, player):
        return fw_deploy_form(port.gv(), box)
    return begin


FW_LATER = {box: f"{nid}/deploy" for box, nid in FW_NID.items()}
REGISTRY.update({v: _e("auto", "A war begun before CASTLE asked for it: its power sends its units and a leader from the map "
                                 "onto the card, once (20.9).") for v in FW_LATER.values()})


def fw_deploy_late(port, box: str, player: str) -> Optional[dict]:
    """The deployment of a war begun without it (fw_deploy_due), as the card's own form."""
    if not fw_deploy_due(port.gv(), box):
        raise Refused("That war's units are already on its card, or the war is not under way")
    from . import foreign_war as FW
    return on_play(port, FW_LATER[box], FW.WARS[box]["label"], player)


def _settlements(gv) -> int:
    cols = gv.get("colonies") if isinstance(gv.get("colonies"), dict) else {}
    return sum(1 for c in cols.values() if isinstance(c, dict) and c.get("owner") == "portugal")


# TM-070 Consolidation of Power / TM-077 French Court Intrigue (20.7)
# Two steps (the owner's request of 14 Dec 2026, only valid options): the way
# first, then exactly as many houses as it takes. An answer with both at once
# (an older page, the tests) is still taken in one go.

def _houses_two_steps(title, nid, ways: dict, shift: dict, who: Optional[str] = None):
    """ways {mode: (label, houses)}; shift {mode: levels} (+ toward France). who: the player the card
    names (11.0: "the player listed on the card resolves the action, not the active player")."""
    asked = {"who": who} if who else {}

    def begin(port, player):
        return _form(title, [_pick("mode", "Loyalty", [{"value": k, "label": v[0]} for k, v in ways.items()])]) | asked

    def finish(port, player, p, answers):
        keys = {f["key"] for f in p["form"]["fields"]}
        if "mode" in keys:
            mode = _chosen(answers, _field(p, "mode"))[0]
            opts = _house_opts()
            n = min(ways[mode][1], len(opts))
            hf = _pick("houses", f"Houses: {n} ({ways[mode][0]})", opts, n, n)
            if (answers or {}).get("houses") in (None, "", []):
                return dict(_form(title, [hf]), data={"mode": mode}, **asked)
            hs = _chosen(answers, hf)
        else:
            mode = (p.get("data") or {}).get("mode")
            hs = _chosen(answers, _field(p, "houses"))
        gv = port.gv()
        moved = [shift_noble(gv, h, shift[mode]) for h in hs]
        port.save_gv(gv)
        port.log("tm_event", {"nid": nid, "player": player, "nobles": moved})
        return None
    return begin, finish


def _consolidate_begin(port, player):
    gv = port.gv()
    if all(noble_level(gv, h) >= 5 for h, _n in HOUSES if h != "navarre"):
        _vp(gv, "france", "vp_consolidation", "Consolidation of Power (2 VP)", 2, once=False)
        port.save_gv(gv)
        port.log("tm_event", {"nid": "TM-070", "player": player, "all_loyal": True, "vp": 2})
        return None
    return _consolidate_steps[0](port, player)


_consolidate_steps = _houses_two_steps("Consolidation of Power", "TM-070",
                                       {"three": ("3 houses, 1 level each", 3), "one": ("1 house, 2 levels", 1)},
                                       {"three": 1, "one": 2}, who="france")
_consolidate_finish = _consolidate_steps[1]
_intrigues_begin, _intrigues_finish = _houses_two_steps(
    "French Court Intrigue", "TM-077",
    {"two": ("2 houses, 2 levels each", 2), "five": ("5 houses, 1 level each", 5)}, {"two": -2, "five": -1})


# TM-085 Peasant Revolts / TM-102 Catalan Presses (unrest)
CATALAN = ("puigcerda", "barcelona", "vic", "lerida", "gerona", "ampurias", "palamos", "tarragona")


def _unrest_ok(gv, sid) -> bool:
    return not _occupied(gv, sid) and not _status(gv, sid, "unrest")


def _peasants_begin(port, player):
    gv = port.gv()
    opts = [s for s in _main_spaces(_board(gv, port.turn())) if _unrest_ok(gv, s)]
    return _form("Peasant Revolts", [_pick("spaces", "Unrest in 5 unoccupied spaces", _space_opts(opts), min(5, len(opts)), 5)])


def _catalan_begin(port, player):
    gv = port.gv()
    opts = [s for s in CATALAN if _unrest_ok(gv, s)]
    if not opts:
        _vp(gv, "france", "vp_remences", "Remences (1 VP)", 1)
        port.save_gv(gv)
        port.log("tm_event", {"nid": "TM-102", "player": player, "unrest": [], "vp": 1})
        return None
    return _form("Catalan Remences, Pere Joan Sala", [_pick("spaces", "Unrest in up to 4 of these spaces", _space_opts(opts), 0, 4)])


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
        if m.get("kind") == "leader" and sp and not sp.startswith(("dungeon.", "turn_track")) and sp in d["spaces"] | d.get("seas", {}) \
                and sp != "paris":                        # 2.4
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
        if _vp(gv, player, f"vp_univ_{UNIV[player]}3", "University 3", 3, once=False):      # every time (the owner's ruling of 28 Dec 2026)
            rep["vp"] = 3
        port.save_gv(gv)
        port.log("tm_event", rep)
        return None
    return _form("Rise of Universities", [_pick("mode", "Your University box is empty", [
        {"value": "vp", "label": "Gain 1 VP and 4 CP"}, {"value": "dev", "label": "Place a development marker and 3 CP"}])])


def _univ_finish(port, player, p, answers):
    mode = _chosen(answers, _field(p, "mode"))[0]
    gv = port.gv()
    rep = {"nid": "TM-088", "player": player, "choice": mode}
    if mode == "vp":
        if _vp(gv, player, f"vp_univ_{UNIV[player]}1", "University 1", 1, once=False):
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
    gv["tm_sagres_played"] = True          # Portugal's third Nao a turn on Turns 1 and 2 (17.4; actions.py)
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


# TM-117 The Plague: one Plague marker and two more next to it (not by sea or passes)
def _plague_begin(port, player):
    gv = port.gv()
    opts = [s for s in _main_spaces(_board(gv, port.turn())) if not _status(gv, s, "plague")]
    return _form("The Plague", [_pick("first", "The first Plague marker", _space_opts(opts))])


def _plague_finish(port, player, p, answers):
    # two steps (only valid options): the first space, then two of its road neighbours
    keys = {f["key"] for f in p["form"]["fields"]}
    gv = port.gv()
    if "first" in keys:
        first = _chosen(answers, _field(p, "first"))[0]
        near = sorted(s for s in set(E.neighbours(first, passes=False)) if s != first and not _status(gv, s, "plague")
                      and s in set(_main_spaces(_board(gv, port.turn()))))
        n = min(2, len(near))
        nf = _pick("next", f"Two more, next to {mv.place_name(first)} by a road (not by sea or passes)",
                   _space_opts(near), n, n)
        if n and (answers or {}).get("next") in (None, "", []):
            return dict(_form("The Plague", [nf]), data={"first": first})
        nxt = _chosen(answers, nf) if n else []
    else:
        first = (p.get("data") or {}).get("first")
        nxt = _chosen(answers, _field(p, "next"))
    for s in [first] + nxt:
        _ms(gv).append({"kind": "status", "type": "plague", "space": s})
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-117", "player": player, "plague": [mv.place_name(s) for s in [first] + nxt]})
    return None


HANDLERS: Dict[str, H] = {
    "TM-014": H(_atlantic),
    "TM-016": H(_war("war_burgundy", lambda gv: 7, "independent.reg.2-1"), _fw_deploy_finish),
    "TM-017": H(_war("war_brittany", lambda gv: 5, "independent.reg.2-1"), _fw_deploy_finish),
    "TM-024": H(_war("tribal_insurrection", lambda gv: max(4, _settlements(gv)), "tribal.reg.2-1"), _fw_deploy_finish),
    **{FW_LATER[b]: H(_fw_late_begin(b), _fw_deploy_finish) for b in ("war_burgundy", "war_brittany", "tribal_insurrection")},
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
    "TM-091": _e("auto", "Portugal's VP; 5 CP when another player plays it. Building a third Nao a turn on Turns 1 and 2 "
                         "and founding off Portugal's coloured spaces in Zones 1 to 3 then pass the server's checks."),
    "TM-102": _e("auto", "Unrest in the listed spaces the player chooses; France's VP."),
    "TM-105": _e("auto", "The Maritime Technology marker for Portugal or Spain: +1 on Navigation, Mapping and Terra Incognita rolls."),
    "TM-117": _e("partial", "The three Plague markers (the other two next to the first by road); leaving them is checked (13.1).",
                 "No moving into them or recruiting there for the rest of the Action Phase."),
})


# ── batch 2: diplomacy and influence, and the new Popes (21.6, 21.7) ────────

from . import minors as MN

ITALIAN = ("venice", "genoa", "florence", "naples")
CHRISTIAN = ("spain", "france", "portugal")


def _mname(m: str) -> str:
    return (de._tm_board_def()["powers"].get(m) or {}).get("name", m)


def _mstate(gv, m: str) -> dict:
    return MN.minor_state(gv, m, de._tm_board_def()["powers"])


def _entry(gv, m: str) -> dict:
    raw = dict(gv.get("tm_minors") or {}) if isinstance(gv.get("tm_minors"), dict) else {}
    st = _mstate(gv, m)
    e = dict(raw.get(m) or {}) if isinstance(raw.get(m), dict) else {}
    e.setdefault("infl", dict(st["infl"]))
    e.setdefault("init", dict(st["init"]))
    raw[m] = e
    gv["tm_minors"] = raw
    return e


def shift_infl(gv, m: str, player: str, by: int) -> dict:
    """A player's influence marker on a minor's column, kept between 0 and 6."""
    st = _mstate(gv, m)
    e = _entry(gv, m)
    infl = dict(st["infl"])
    old = infl[player]
    new = 0 if player in (st.get("banned") or []) else max(0, min(6, old + by))
    infl[player] = new
    e["infl"] = infl
    return {"minor": _mname(m), "player": player, "from": old, "to": new}


def reset_infl(gv, m: str) -> None:
    """All the minor's influence markers back to their starting boxes, out of "Resolved this turn" too: new
    influence may be bought (21.5). Its status was already evaluated, once per turn (21.6): "checked" keeps that."""
    st = _mstate(gv, m)
    e = _entry(gv, m)
    e["infl"] = dict(st["init"])
    if st["resolved"]:
        e["resolved"], e["checked"] = False, True


deactivate = MN.deactivate                 # 21.4, the one procedure (minors.py)


def check(port, m: str, mode: str, resolver: Optional[str], pope: Optional[str] = None, adj=None, keep=()) -> Optional[dict]:
    """A diplomatic status check (21.6) with the server's dice; None if the minor is already resolved."""
    gv = port.gv()
    if MN.gone(gv, m):
        port.log("tm_event", {"nid": "check", "minor": _mname(m), "skipped": "no longer a minor power (21.7)"})
        return None
    if mode not in ("pope", "curia") and MN.evaluated(_mstate(gv, m)):
        port.log("tm_event", {"nid": "check", "minor": _mname(m), "skipped": "already resolved this turn"})
        return None
    gv2, j = MN.apply(gv, m, mode, resolver, pope, adj or {}, lambda n: port.roll(n, f"TM 21.6 diplomatic status of {_mname(m)}"),
                      port.turn(), keep)
    port.save_gv(gv2)
    end = j.pop("borgia_end", None)
    port.log("tm_minor_resolved", j)
    if end:                                                # 21.7: the Muslim lost the Papacy in this check
        port.log("tm_borgia_papacy_end", dict(end, nid="TM-089" if mode == "curia" else None))
    return j


def _yes_no(key="check", label="Check its diplomatic status now?"):
    return _pick(key, label, [{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}])


def _minor_opts(ms) -> list:
    return [{"value": m, "label": _mname(m)} for m in ms]


def _checkable(gv, ms) -> list:
    return [m for m in ms if not MN.evaluated(_mstate(gv, m))]


def _allied(gv, ms) -> list:
    return [m for m in ms if MN.ally_power(m, gv, _mstate(gv, m))]


def _wants(p, answers, key="check") -> bool:
    f = next((f for f in p["form"]["fields"] if f["key"] == key), None)
    return bool(f) and (_chosen(answers, f) or ["no"])[0] == "yes"


# influence on one minor, then (optionally) its status check, by the event's player
def _infl_check(nid: str, m: str, levels):
    def begin(port, player):
        gv = port.gv()
        n = levels(gv, player) if callable(levels) else levels
        ch = shift_infl(gv, m, player, n)
        port.save_gv(gv)
        port.log("tm_event", {"nid": nid, "player": player, "infl": [ch]})
        if MN.evaluated(_mstate(port.gv(), m)):
            return None
        return _form(REG_TITLE.get(nid, nid), [_yes_no()], text=f"{_mname(m)}: influence {ch['from']} → {ch['to']}.")

    def finish(port, player, p, answers):
        if _wants(p, answers):
            check(port, m, "event", player)
        return None
    return begin, finish


def _navarre_levels(gv, player):
    return 2 if player == "spain" and (gv.get("current_pope") or "paul_ii") == "julius_ii" else 1


# TM-073 Diplomatic Offensive
def _offensive_options(gv, player) -> list:
    """Only the options with something to act on."""
    opts = []
    if MN.can_rise(gv, player):
        opts.append({"value": "infl", "label": "+2 influence in an Italian minor, or +1 in Navarre or the Papacy; then a status check"})
    if _allied(gv, [m for m in MN.MINORS if m != "papacy"]):
        opts.append({"value": "deact", "label": "Deactivate a minor (not the Papacy) from its ally"})
    return opts


NO_RISE = "no minor power where your influence may go up"
NO_OFFENSIVE = "no minor power where your influence may go up and no minor with an ally"


def _offensive_begin(port, player):
    opts = _offensive_options(port.gv(), player)
    if not opts:
        port.log("tm_event", {"nid": "TM-073", "player": player, "note": NO_OFFENSIVE})
        return None
    return _form("Diplomatic Offensive", [_pick("option", "Option", opts)])


def _offensive_finish(port, player, p, answers):
    gv = port.gv()
    step = p["data"].get("step")
    if not step:
        opt = _chosen(answers, _field(p, "option"))[0]
        rises = MN.can_rise(gv, player)
        if opt == "infl" and not rises:                  # a form of before, with the option always there
            port.log("tm_event", {"nid": "TM-073", "player": player, "note": NO_RISE})
            return None
        if opt == "infl":
            return _form("Diplomatic Offensive", [
                _pick("minor", "Influence in", [{"value": m, "label": f"{_mname(m)} (+{2 if m in ITALIAN else 1})"} for m in rises]),
                _pick("check", "Then check the status of (optional; not the Papacy)", _minor_opts(_checkable(gv, [m for m in MN.standing(gv, player=player) if m != "papacy"])), 0, 1)],
                ) | {"data": {"step": "infl"}}
        allied = _allied(gv, [m for m in MN.MINORS if m != "papacy"])
        if not allied:
            port.log("tm_event", {"nid": "TM-073", "player": player, "deactivated": [], "note": "no minor has an ally"})
            return None
        return _form("Diplomatic Offensive", [_pick("minor", "Deactivate", _minor_opts(allied))]) | {"data": {"step": "deact"}}
    m = _chosen(answers, _field(p, "minor"))[0]
    if step == "infl":
        ch = shift_infl(gv, m, player, 2 if m in ITALIAN else 1)
        port.save_gv(gv)
        port.log("tm_event", {"nid": "TM-073", "player": player, "infl": [ch]})
        c = _chosen(answers, _field(p, "check"))
        if c:
            check(port, c[0], "event", player)
        return None
    d = deactivate(gv, m, port.turn())
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-073", "player": player, "deactivated": [d]})
    return None


# TM-082 Lorenzo the Magnificent
def _lorenzo_begin(port, player):
    opts = [{"value": "florence", "label": "+1 influence in Florence, then optionally its status check"}]
    if port.turn() <= 2:
        opts.append({"value": "medici", "label": "France gains 1 VP; Florence, Genoa, Naples and Venice deactivated, their influence reset"})
    return _form("Lorenzo the Magnificent", [_pick("option", "Option", opts)])


def _lorenzo_finish(port, player, p, answers):
    gv = port.gv()
    if p["data"].get("step") == "check":
        if _wants(p, answers):
            check(port, "florence", "event", player)
        return None
    opt = _chosen(answers, _field(p, "option"))[0]
    if opt == "florence":
        ch = shift_infl(gv, "florence", player, 1)
        port.save_gv(gv)
        port.log("tm_event", {"nid": "TM-082", "player": player, "infl": [ch]})
        if MN.evaluated(_mstate(port.gv(), "florence")):
            return None
        return _form("Lorenzo the Magnificent", [_yes_no()]) | {"data": {"step": "check"}}
    ds = [deactivate(gv, m, port.turn()) for m in ("florence", "genoa", "naples", "venice")]
    for m in ("florence", "genoa", "naples", "venice"):
        reset_infl(gv, m)
    rep = {"nid": "TM-082", "player": player, "deactivated": ds, "reset": [_mname(m) for m in ("florence", "genoa", "naples", "venice")]}
    if _vp(gv, "france", "vp_lorenzo", "Lorenzo (1 VP)", 1, once=False):      # every time (the owner's ruling of 28 Dec 2026)
        rep["vp"] = 1
    port.save_gv(gv)
    port.log("tm_event", rep)
    return None


# TM-089 Roman Curia (21.7)
def _curia_begin(port, player):
    gv = port.gv()
    opts = [{"value": "infl", "label": "+1 influence with the Papacy, then optionally its status check (no Pope's affinity)"}]
    if MN.papacy_ally(gv) in CHRISTIAN:
        opts.append({"value": "deact", "label": "Deactivate the Papacy (allied with a Christian power)"})
    return _form("Roman Curia", [_pick("option", "Option", opts), _yes_no(label="With the first option: check the Papacy's status?")],
                 text="After either option every Papal influence marker goes back to its starting box.")


def _two_moves_form(port, winner: str, title: str, among=ITALIAN) -> Optional[dict]:
    """21.7: the winner of the Papacy's status check moves two influence markers (anybody's) one level
    up or down on the Italian minors; the Muslim does it while Rome is his. None when none is on the table."""
    gv = port.gv()
    b = _board(gv, port.turn())
    mover = "muslim" if b.benefits("muslim", "rome") else winner                # not a Rome in Unrest (12.4)
    opts = _infl_move_opts(gv, among)
    if not opts:
        return None
    return _form(title, [_pick("m1", "First move", opts, 0, 1), _pick("m2", "Second move", opts, 0, 1)],
                 text=f"{PNAME[winner]} won the Papacy's status check: move two influence markers (anybody's) one level up or down, "
                      "on any minor but Navarre and the Papacy (21.7).") | {"who": mover, "data": {"winner": winner, "step": "moves"}}


def _two_moves_finish(port, nid: str, p, answers) -> None:
    gv = port.gv()
    moved = []
    for k in ("m1", "m2"):
        for v in _chosen(answers, _field(p, k)):
            m, q, by = v.split("|")
            moved.append(shift_infl(gv, m, q, int(by)))
    port.save_gv(gv)
    port.log("tm_event", {"nid": nid, "player": asks(p), "infl": moved})


def _curia_finish(port, player, p, answers):
    if p.get("data", {}).get("step") == "moves":
        _two_moves_finish(port, "TM-089", p, answers)
        return None
    opt = _chosen(answers, _field(p, "option"))[0]
    gv = port.gv()
    rep = {"nid": "TM-089", "player": player}
    if opt == "infl":
        rep["infl"] = [shift_infl(gv, "papacy", player, 1)]
        port.save_gv(gv)
        if _wants(p, answers):
            port.log("tm_event", rep)
            j = check(port, "papacy", "curia", player)      # 21.7: the markers then go back to their boxes
            winner = (j or {}).get("winner")
            return _two_moves_form(port, winner, "Roman Curia: two influence moves") if winner in PNAME else None
    else:
        rep["deactivated"] = [deactivate(gv, "papacy", port.turn())]
    gv = port.gv() if opt == "infl" else gv
    reset_infl(gv, "papacy")
    rep["reset"] = ["Papacy"]
    port.save_gv(gv)
    port.log("tm_event", rep)
    return None


# TM-109 Venetian Intrigue
def _venice_begin(port, player):
    gv = port.gv()
    b = _board(gv, port.turn())
    n = 2 if MN.papacy_ally(gv) == player or b.benefits(player, "rome") else 1        # not a Rome in Unrest (12.4)
    ch = shift_infl(gv, "venice", player, n)
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-109", "player": player, "infl": [ch]})
    if MN.evaluated(_mstate(port.gv(), "venice")):
        return None
    return _form("Venetian Intrigue", [_yes_no()], text=f"Venice: influence {ch['from']} → {ch['to']}.")


def _venice_finish(port, player, p, answers):
    if p["data"].get("step") == "back":
        picks = _chosen(answers, _field(p, "markers"))
        gv = port.gv()
        moved = [shift_infl(gv, v.split("|")[0], v.split("|")[1], -1) for v in picks]
        port.save_gv(gv)
        port.log("tm_event", {"nid": "TM-109", "player": player, "infl": moved})
        return None
    if not _wants(p, answers):
        return None
    j = check(port, "venice", "event", player)
    # "If Venice becomes your ally or you deactivate it": won, and its ally changed
    if not j or j.get("winner") != player or j.get("ally") == j.get("previous_ally"):
        return None
    gv = port.gv()
    opts = [{"value": f"{m}|{q}", "label": f"{_mname(m)}: {PNAME[q]} ({_mstate(gv, m)['infl'][q]})"}
            for m in ITALIAN if m != "venice" for q in PLAYERS if _mstate(gv, m)["infl"][q] > 0]
    if not opts:
        return None
    k = min(2, len(opts))
    return _form("Venetian Intrigue", [_pick("markers", "Two influence markers on other Italian minors back 1 level", opts, k, k)]) \
        | {"data": {"step": "back"}}


# TM-128 Diplomatic Miscue
def _miscue_rivals(gv, player) -> list:
    """(minor, player, level) of the other major powers' markers that can go down."""
    return [(m, q, _mstate(gv, m)["infl"][q]) for m in MN.MINORS for q in PLAYERS if q != player and _mstate(gv, m)["infl"][q] > 0]


def _miscue_options(gv, player) -> list:
    """Only the options with something to act on."""
    opts = []
    n = sum(lv for _m, _q, lv in _miscue_rivals(gv, player))
    if n:
        opts.append({"value": "reduce", "label": "Reduce other major powers' influence by 4 levels in any combination"
                     if n >= 4 else "Reduce other major powers' influence to 0 (fewer than 4 levels in all)"})
    if _allied(gv, [m for m in MN.MINORS if m != "papacy"]):
        opts.append({"value": "deact", "label": "Deactivate a minor power (not the Papacy)"})
    return opts


NO_MISCUE = "no influence of another major power to reduce and no minor with an ally"


def _miscue_begin(port, player):
    opts = _miscue_options(port.gv(), player)
    if not opts:
        port.log("tm_event", {"nid": "TM-128", "player": player, "note": NO_MISCUE})
        return None
    return _form("Diplomatic Miscue", [_pick("option", "Option", opts)])


def _miscue_finish(port, player, p, answers):
    gv = port.gv()
    step = p["data"].get("step")
    if not step:
        opt = _chosen(answers, _field(p, "option"))[0]
        if opt == "reduce":
            rivals = _miscue_rivals(gv, player)
            if not rivals:                                # a form of before, with both options always there
                port.log("tm_event", {"nid": "TM-128", "player": player, "note": "no influence of another major power to reduce"})
                return None
            opts = [{"value": f"{m}|{q}", "label": f"{_mname(m)}: {PNAME[q]} ({lv})"} for m, q, lv in rivals]
            n = min(4, sum(lv for _m, _q, lv in rivals))          # "by 4 levels", or all there are
            return _form("Diplomatic Miscue", [_pick(f"l{i}", f"Level {i}", opts) for i in range(1, n + 1)],
                         text="One level per line; the same marker may be chosen on several lines.") | {"data": {"step": "reduce"}}
        allied = _allied(gv, [m for m in MN.MINORS if m != "papacy"])
        if not allied:
            port.log("tm_event", {"nid": "TM-128", "player": player, "deactivated": [], "note": "no minor has an ally"})
            return None
        return _form("Diplomatic Miscue", [_pick("minor", "Deactivate", _minor_opts(allied))]) | {"data": {"step": "deact"}}
    if step == "deact":
        m = _chosen(answers, _field(p, "minor"))[0]
        d = deactivate(gv, m, port.turn())
        port.save_gv(gv)
        port.log("tm_event", {"nid": "TM-128", "player": player, "deactivated": [d]})
        return None
    picks = [v for f in p["form"]["fields"] for v in _chosen(answers, f)]
    if not picks and not any(f["options"] for f in p["form"]["fields"]):      # a form of before with nothing to choose
        port.log("tm_event", {"nid": "TM-128", "player": player, "note": "no influence of another major power to reduce"})
        return None
    if not picks:
        raise Refused("Choose at least one level to reduce")
    moved = []
    for v in picks:
        m, q = v.split("|")
        if _mstate(gv, m)["infl"][q] <= 0:
            raise Refused(f"{_mname(m)}: {PNAME[q]} has no more influence to lose")
        moved.append(shift_infl(gv, m, q, -1))
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-128", "player": player, "infl": moved})
    return None


# TM-124 Machiavelli's "The Prince". As a Headline it may be chosen, and nothing happens: the page
# warns of it, as with TM-074 and TM-097 (the owner, 28 Dec 2026).
# In the card's order: the war, with what follows from it (9.4: the minor's status and its winner's
# intervention), then the influence (the owner's ruling of 26 Dec 2026).
PRINCE = 'Machiavelli\'s "The Prince"'
ACTION_PHASE_ONLY = "playable in the Action Phase only, never as a Headline"


def _prince_begin(port, player):
    if getattr(port, "headline_now", False):
        port.log("tm_event", {"nid": "TM-124", "player": player, "note": ACTION_PHASE_ONLY})
        return None
    f = _war_field(port.gv(), port.turn(), player, majors_only=False)
    return _form(PRINCE, [f]) | {"data": {"step": "war"}} if f else _prince_influence(port, player)


def _prince_influence(port, player):
    opts = _minor_opts(MN.can_rise(port.gv(), player, ITALIAN))
    if not opts:
        port.log("tm_event", {"nid": "TM-124", "player": player, "note": "no Italian minor where your influence may go up"})
        return None
    return _form(PRINCE, [_pick("minor", "+1 influence in", opts)]) | {"who": player, "data": {"step": "infl"}}


def _prince_finish(port, player, p, answers):
    step = (p.get("data") or {}).get("step")
    if step == "intervene":
        _intervene_finish(port, p, answers)
        return _prince_influence(port, player) if p["data"].get("prince") else None
    if step == "war":
        form = _minor_step4(port, player, _declare_if(port, player, p, answers, PRINCE))
        if form:
            form["data"]["prince"] = True
            return form
        return _prince_influence(port, player)
    # step "infl", or a form of before the ruling: the influence and the war together
    m = _chosen(answers, _field(p, "minor"))[0]
    gv = port.gv()
    ch = shift_infl(gv, m, player, 1)
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-124", "player": player, "infl": [ch]})
    return _minor_step4(port, player, _declare_if(port, player, p, answers, 'Machiavelli\'s "The Prince"'))


# The new Popes (21.7): TM-015, TM-027, TM-032, TM-039, TM-041
POPE_CARDS = {"TM-015": "sixtus_iv", "TM-027": "innocent_viii", "TM-032": "alexander_vi", "TM-039": "julius_ii", "TM-041": "leo_x"}
AFFINITY = {"sixtus_iv": {"muslim": 3, "portugal": 1}, "innocent_viii": {"spain": 3, "portugal": 1},
            "alexander_vi": {"spain": 1, "muslim": 1}, "julius_ii": {"france": 3, "muslim": 2, "portugal": 1},
            "leo_x": {"portugal": 2, "muslim": 1, "spain": 1}}


def _papal_spaces() -> List[str]:
    return [s for s, sp in de._tm_board_def()["spaces"].items() if sp.get("home") == "papacy"]


def _infl_move_opts(gv, among=ITALIAN) -> list:
    """Only the markers on the table: not those in "Resolved this turn" (21.6), of a dissolved Naples
    (21.7), nor of a player who declared war on that minor (9.4)."""
    out = []
    for m in MN.standing(gv, among):
        st = _mstate(gv, m)
        if st["resolved"] or (m == "naples" and gv.get("naples_dissolved")):
            continue
        for q in PLAYERS:
            if q in (st.get("banned") or []):
                continue
            if st["infl"][q] < 6:
                out.append({"value": f"{m}|{q}|1", "label": f"{_mname(m)}: {PNAME[q]} up ({st['infl'][q]} → {st['infl'][q] + 1})"})
            if st["infl"][q] > 0:
                out.append({"value": f"{m}|{q}|-1", "label": f"{_mname(m)}: {PNAME[q]} down ({st['infl'][q]} → {st['infl'][q] - 1})"})
    return out


def _papal_succession(gv, turn: int, held: dict, at_war: list) -> dict:
    """In place, 21.7 'Succession for the Papacy' after the deactivation and the control
    markers: the Christian units in the Papal home spaces displaced (12.5); a Christian
    power at war with the Papacy that held Rome or Ravenna gains 1 VP for each (once a
    game), and its war ends with the new Pope; five regulars and a squadron restored in
    the Papal home spaces (added in Rome, else Ravenna, else Ancona, under Papal control)."""
    rep = {"displaced": [], "papal_vp": {}, "wars_ended": [], "restored": []}
    for s in _papal_spaces():
        # "any Christian units" (21.7): those of a minor allied to a Christian power too
        pw = sorted({E._power(m) for m in _ms(gv) if m.get("space") == s and m.get("kind") in ("unit", "leader")
                     and E._power(m) not in (None, "papacy") and E.power_player(gv, E._power(m)) in CHRISTIAN})
        if pw:
            rep["displaced"] += displace(gv, turn, s, pw)
    got = list(gv.get("tm_papal_return_vp") or [])
    for q in at_war:
        n = sum(1 for s in ("rome", "ravenna") if held.get(s) == q)
        if n and q not in got:
            de._tm_add_vp(gv, q, [{"type": "vp_papal_return", "label": f"Rome or Ravenna returned to the Papacy (Turn {turn})", "vp": n}])
            got.append(q)
            rep["papal_vp"][q] = n
        DIP._set_relation(gv, q, "papacy", None)
        rep["wars_ended"].append(q)
    gv["tm_papal_return_vp"] = got
    homes = _papal_spaces()
    b = _board(gv, turn)
    where = next((s for s in ("rome", "ravenna", "ancona") if b.controller(s) == "papacy"), None)
    if where:
        regs = sum(int(m.get("v") or 1) for m in _ms(gv) if m.get("space") in homes and m.get("ctype") == "papacy.reg.2-1")
        from . import borgia as BG
        got = BG.add_regulars(_ms(gv), where, 5 - regs) if regs < 5 else 0
        if got:
            rep["restored"].append(f"Papal regulars of strength {got} in {mv.place_name(where)}")
        if regs + got < 5:
            rep["restored"].append("no more: every Papal regular counter is on the map (5.3)")
        ship = next((m for m in _ms(gv) if m.get("ctype") == "papacy.ns"), None)
        if ship is None:
            _ms(gv).append({"kind": "unit", "space": where, "ctype": "papacy.ns", "v": 1, "face": "S"})
            rep["restored"].append(f"the Papal squadron in {mv.place_name(where)}")
        elif ship.get("space") not in homes:
            ship["space"] = where                             # the single counter: back home
            rep["restored"].append(f"the Papal squadron back to {mv.place_name(where)}")
    return rep


def _borgia_to_the_papacy(port, nid: str, winner: str) -> None:
    """21.7: Alexander VI comes in while Borgia is on the map and the Papacy is now allied with
    another Christian player than Borgia's: Borgia and the Papal units with him go to Rome, now
    that player's. A Muslim win changes nothing for Borgia. Rome not Papal: Ravenna, then Ancona, as the
    Muslim's Borgia (21.7), and with none of the three the nearest fortified space of his new master
    (the owner's ruling of 26 Dec 2026)."""
    gv = port.gv()
    ally = gv.get("papacy_ally")
    bm = next((m for m in _ms(gv) if m.get("kind") == "leader" and m.get("id") == "borgia"), None)
    if bm is None or str(bm.get("space") or "").startswith(("dungeon.", "turn_track")) or winner == "muslim" \
            or ally not in ("spain", "france", "portugal") or gv.get("tm_borgia_by") == ally:
        return
    frm = bm.get("space")
    bd = _board(gv, port.turn())
    to = next((s for s in BG.SEAT if bd.controller(s) == "papacy" or bd.player_of(bd.controller(s)) == ally), None) \
        or next(iter(displaced_to(gv, port.turn(), frm, MN.MAIN_POWER[ally], False)), None) or frm
    for m in _ms(gv):
        if m.get("space") == frm and (m is bm or (m.get("kind") == "unit" and E._power(m) == "papacy")):
            m["space"] = to
    gv["tm_borgia_by"] = ally
    port.save_gv(gv)
    port.log("tm_event", {"nid": nid, "player": ally, "note": f"Borgia and the Papal units with him go from {mv.place_name(frm)} "
                                                              f"to {mv.place_name(to)}: now {PNAME[ally]}'s, the Papacy's ally (21.7)"})


def _pope(nid: str):
    key = POPE_CARDS[nid]

    def begin(port, player):
        """player None: the card was resolved in the Winter (no card drawn)."""
        gv = port.gv()
        # 21.7: read before the regime ends and its wars with it: Ravenna or Rome given back is 1 VP all the same
        at_war = [q for q in ("spain", "france", "portugal") if DIP.relation(gv, q, "papacy") == "war"]
        if BG.active(gv):                                 # Alexander VI dies: the Muslim's Papacy ends first (21.7)
            r = BG.end(gv, port.turn(), "Alexander VI dies")
            port.save_gv(gv)
            port.log("tm_borgia_papacy_end", dict(r, nid=nid))
        succeed = getattr(port, "new_pope", None)
        if succeed:
            succeed(key, nid)
        gv = port.gv()
        turn = port.turn()
        b = _board(gv, turn)
        held = {s: b.player_of(b.controller(s)) for s in ("rome", "ravenna")}
        rep = {"nid": nid, "player": player, "deactivated": [deactivate(gv, "papacy", turn)], "returned": []}
        for s in _papal_spaces():                         # Christian control markers off the Papal home spaces
            if b.player_of(b.controller(s)) in CHRISTIAN:
                de._tm_set_control(gv["tm_markers"], de._tm_board_def(), s, "papacy")
                rep["returned"].append(mv.place_name(s))
        rep.update(_papal_succession(gv, turn, held, at_war))
        port.save_gv(gv)
        port.log("tm_event", rep)
        j = check(port, "papacy", "pope", None, pope=key, adj=AFFINITY[key])
        winner = (j or {}).get("winner")
        if not winner:
            return None
        if key == "alexander_vi":
            _borgia_to_the_papacy(port, nid, winner)
        if player is not None:                            # Action Phase or Headlines: the winner draws a card
            got = bool(getattr(port, "draw_to_hand", lambda *a: False)(winner, "main"))
            port.log("tm_event", {"nid": nid, "player": player, "winner": winner, "card": got})
        return _two_moves_form(port, winner, "A new Pope: two influence moves")

    def finish(port, player, p, answers):
        _two_moves_finish(port, nid, p, answers)
        return None
    return begin, finish


def forced(port, nid: str, name: str) -> Optional[dict]:
    """A card the Winter resolves by itself (Required by Winter): its event, with no CP and no card drawn."""
    if nid not in HANDLERS:
        return None
    gv = port.gv()
    if pending(gv):
        q = list(gv.get("tm_event_queue") or []) + [{"nid": nid, "name": name, "player": None, "headline": True}]
        port.save_gv(dict(gv, tm_event_queue=q))
        return pending(gv)
    return _run(port, nid, name, None, True)


# TM-038 Isabella Dies, Crown of Castile Split: the ruler is Phase 1's; the card drawn here.
# "If this card is still in place as the Spanish ruler in the Card Draw Phase just after the
# cards are dealt, the Spanish player chooses 3 cards to show to the French player who
# selects one of them for himself." Marked here (SPLIT); deck_engine asks after the next
# deal (castile_split_due) while Ferdinand II is still Spain's ruler. The three cards are
# shown to France in private (the journal of shown cards); the form names none of them.
SPLIT = "tm_castile_split"
SPLIT_LATER = "TM-038/show"


SICILY = ("palermo", "etna", "syracuse", "messina")          # 20.5: out of the second bullet's displacements


def _split_pieces(gv, sid: str, crown: str) -> list:
    """The land units and army leaders of a crown in a space, Ferdinand apart: his counter follows his own rule."""
    e = E.land_at(gv, sid).get(crown) or {"units": [], "leaders": []}
    return e["units"] + [m for m in e["leaders"] if m.get("id") not in de.TM_FERDINAND_SIDES]


def _split_move(gv, sid: str, ms: list, hits: List[str], home: str, why: str = "displaced") -> List[str]:
    """In place: these pieces go from sid to hits[0], and Spain is asked if there are more (12.5)."""
    d = de._tm_board_def()
    names = [(d["leaders"].get(m["id"]) or {}).get("name", m["id"]) if m.get("kind") == "leader"
             else mv.cls_short(sp_cls(m), int(m.get("v") or 1)) for m in ms]
    if not hits:
        return [f"{x} stays in {mv.place_name(sid)}: Spain controls no {home} home space" for x in names]
    units = {}
    for m in ms:
        m["space"] = hits[0]
        if m.get("kind") == "unit":
            units[sp_cls(m)] = units.get(sp_cls(m), 0) + int(m.get("v") or 1)
    PL.ask(gv, "spain", "castile" if home == "Castilian" else "aragon", sid, hits[0], hits, units,
           [m["id"] for m in ms if m.get("kind") == "leader"], why=why)
    return [f"displaced: {x} from {mv.place_name(sid)} to {mv.place_name(hits[0])}" for x in names]


def split_crowns_apart(gv, turn: int) -> List[str]:
    """In place, 20.5's displacements when Isabella dies: Ferdinand's stack first, then the Castilian
    units in Aragonese home spaces, then the Aragonese in Castilian ones (not in Sicily). Lines for the journal."""
    b = _board(gv, turn)
    spaces = de._tm_board_def()["spaces"]
    is_home = lambda s, crown: crown in b.homes(s)
    ours = lambda crown: (lambda s: is_home(s, crown) and b.player_of(b.controller(s)) == "spain")
    out = []
    fer = next((m for m in _ms(gv) if m.get("kind") == "leader" and m.get("id") in de.TM_FERDINAND_SIDES
                and m.get("space") in spaces), None)
    if fer is not None:
        x = fer["space"]
        cas = _split_pieces(gv, x, "castile")
        if cas and not is_home(x, "castile"):
            out += _split_move(gv, x, cas, _nearest_all(gv, turn, x, ours("castile")), "Castilian")
        near = _nearest_all(gv, turn, x, ours("aragon"))
        every = near[:1] + [s for s in sorted(spaces) if ours("aragon")(s) and s not in near[:1] + [x]]
        stack = [fer] + _split_pieces(gv, x, "aragon")
        if is_home(x, "castile"):
            out += _split_move(gv, x, stack, every, "Aragonese", "split")
        else:                                            # "voluntarily chooses to displace the remaining units"
            _split_move(gv, x, stack, [x] + every, "Aragonese", "split")
    for crown, other, home in (("castile", "aragon", "Castilian"), ("aragon", "castile", "Aragonese")):
        for s in sorted(spaces):
            if s in SICILY or not is_home(s, other) or is_home(s, crown):
                continue
            ms = _split_pieces(gv, s, crown)
            if ms:
                out += _split_move(gv, s, ms, _nearest_all(gv, turn, s, ours(crown)), home)
    return out


def _castile_split(port, player):
    gv = port.gv()
    gv[SPLIT] = {"turn": port.turn()}
    moved = split_crowns_apart(gv, port.turn())
    port.save_gv(gv)
    rep = {"nid": "TM-038", "player": player, **({"units": moved} if moved else {})}
    if player is None:
        port.log("tm_event", dict(rep, note="resolved in the Winter: no card drawn"))
        return None
    n = _draw(port, player, "main")
    port.log("tm_event", dict(rep, note="a card drawn" if n else "no card left to draw"))
    return None


def castile_split_due(port) -> Optional[dict]:
    """After the deal of a later turn's Card Draw Phase: Spain shows 3 cards to France, once."""
    gv = port.gv()
    m = gv.get(SPLIT)
    if not m or int(m.get("turn") or 0) >= port.turn():
        return None
    gv.pop(SPLIT, None)
    port.save_gv(gv)
    if (gv.get("rulers") or {}).get("spain") != "ferdinand_ii":
        return None
    return on_play(port, SPLIT_LATER, "Isabella Dies, Crown of Castile Split", "spain")


def _split_begin(port, player):
    n = min(3, len([c for c in getattr(port, "hand_cards", lambda f: [])("spain") if not c.get("home")]))
    if not n:
        port.log("tm_event", {"nid": "TM-038", "player": "spain", "note": "Spain has no card to show to France"})
        return None
    return _form("Isabella Dies, Crown of Castile Split", [_hand_pick("show", f"Show {n} cards to France", "spain", exclude=("home",), lo=n, hi=n)],
                 text="Ferdinand II is still Spain's ruler: France keeps one of the cards you show.") | {"data": {"step": "show"}}


def _split_finish(port, player, p, answers):
    if p["data"].get("step") == "show":
        # the hand may have shrunk since the form was set (a headline given, a card played):
        # Spain shows what it can, up to 3
        have = len([c for c in getattr(port, "hand_cards", lambda f: [])("spain") if not c.get("home")])
        f = _field(p, "show")
        if have < f["min"]:
            if not have:
                port.log("tm_event", {"nid": "TM-038", "player": "spain", "note": "Spain has no card left to show to France"})
                return None
            f["min"] = f["max"] = have
        ids = _hand_chosen(port, p, answers, "show")
        getattr(port, "show_cards", lambda a, b, i: None)("spain", "france", ids)
        names = {c["id"]: c["name"] for c in port.hand_cards("spain")}
        # "secret": which cards they are, only Spain and France know (schemas.tm_event_for)
        return _form("Isabella Dies, Crown of Castile Split", [
            dict(_pick("keep", "Keep for yourself", [{"value": str(i), "label": names[i]} for i in ids]), secret=True)],
                     text="Spain shows you these cards: keep one. Their texts are in your shown cards, under your hand.") \
            | {"who": "france", "data": {"step": "keep", "ids": ids}}
    cid = int(_chosen(answers, _field(p, "keep"))[0])
    if cid not in [int(x) for x in p["data"].get("ids") or []]:
        raise Refused("One of the cards Spain showed")
    getattr(port, "give_card", lambda a, b, i: None)("spain", "france", cid)
    port.log("tm_event", {"nid": "TM-038", "player": "france", "note": "France keeps one of the cards Spain showed it"})
    return None


HANDLERS["TM-038"] = H(_castile_split)
HANDLERS[SPLIT_LATER] = H(_split_begin, _split_finish, cp=None)


# 20.4 the Peace of Alcaçovas (games/tm/alcacovas.py): the card of war reparations,
# Spain's choice from its hand to Portugal; a draw for Portugal when Spain has none.
ALC_LATER = "TM-106/reparation"


def alcacovas_reparation(port) -> Optional[dict]:
    return on_play(port, ALC_LATER, "Peace of Alcaçovas", "spain")


def _reparation_begin(port, player):
    if not [c for c in getattr(port, "hand_cards", lambda f: [])("spain") if not c.get("home")]:
        n = _draw(port, "portugal", "main")
        port.log("tm_event", {"nid": "TM-106", "player": "spain",
                              "note": "Spain has no card for the war reparations: Portugal draws one" if n
                              else "Spain has no card for the war reparations, and the deck none for Portugal"})
        return None
    return _form("Peace of Alcaçovas: war reparations", [_hand_pick("card", "Give Portugal a card of your choice", "spain", exclude=("home",))],
                 text="20.4: Spain gives Portugal a card from its hand as war reparations.")


def _reparation_finish(port, player, p, answers):
    cid = _hand_chosen(port, p, answers, "card")[0]
    getattr(port, "give_card", lambda a, b, i: None)("spain", "portugal", cid)
    port.log("tm_event", {"nid": "TM-106", "player": "spain", "note": "Spain gives Portugal a card as war reparations"})
    return None


HANDLERS[ALC_LATER] = H(_reparation_begin, _reparation_finish, cp=None)


REG_TITLE = {"TM-078": "Genoese Diplomacy", "TM-122": "Clash of Interests in Navarre"}
_b, _f = _infl_check("TM-078", "genoa", 1)
HANDLERS["TM-078"] = H(_b, _f)
_b, _f = _infl_check("TM-122", "navarre", _navarre_levels)
HANDLERS["TM-122"] = H(_b, _f)
HANDLERS.update({
    "TM-073": H(_offensive_begin, _offensive_finish),
    "TM-082": H(_lorenzo_begin, _lorenzo_finish),
    "TM-089": H(_curia_begin, _curia_finish),
    "TM-109": H(_venice_begin, _venice_finish),
    "TM-128": H(_miscue_begin, _miscue_finish),
    "TM-124": H(_prince_begin, _prince_finish, cp=3),
})
for _n in POPE_CARDS:
    _b, _f = _pope(_n)
    HANDLERS[_n] = H(_b, _f)

POPE_MARK = _e("auto", "21.7's succession: the Papacy deactivated, Christian control markers off its home spaces and their "
                          "units displaced, 1 VP (once a game) to a Christian power at war with the Papacy for Rome and for "
                          "Ravenna returned and its war over, five regulars and a squadron restored; the status check with the "
                          "Pope's affinity (a Christian winner allied with a Muslim power keeps it inactive), the winner's card "
                          "(not in the Winter), the two influence moves; with Alexander VI, Borgia to Rome for the Papacy's new "
                          "ally; the end of the Muslim's Papacy through Borgia when Alexander VI dies (its VP, the Papal units "
                          "displaced and the Papal markers back to their home powers).")
REGISTRY.update({
    **{n: POPE_MARK for n in POPE_CARDS},
    "TM-073": _e("auto", "Either option: the influence (+2 Italian, +1 Navarre or the Papacy) and the optional status check, or the deactivation."),
    "TM-078": _e("auto", "Genoa's influence and the optional status check."),
    "TM-082": _e("auto", "Either option: Florence's influence and the optional check, or (Turns 1-2) France's VP and the four minors deactivated and reset."),
    "TM-089": _e("auto", "Either option (the Papacy's influence and the Roman Curia check, or its deactivation); the markers back to their "
                         "boxes; after the check, the winner's two influence moves (the Muslim's while Rome is his)."),
    "TM-109": _e("auto", "Venice's influence (2 with the Papacy as ally or Rome), the optional check and, if Venice becomes yours or you deactivate it, two markers back on other Italian minors."),
    "TM-122": _e("auto", "Navarre's influence (2 for Spain with Julius II) and the optional status check."),
    "TM-128": _e("auto", "Either option: four levels off the other powers' influence, or a minor deactivated."),
    "TM-124": _e("partial", "+1 influence on the Italian minor the player chooses; the 3 CP.", "The free declaration of war."),
})


# ── batch 3: cards, resources and conditional VP ────────────────────────────

def _draw(port, faction: str, deck: str, n: int = 1) -> int:
    f = getattr(port, "draw_to_hand", None)
    return sum(1 for _ in range(n) if f and f(faction, deck))


def _steal_id(port, frm: str, to: str):
    """As _steal, but which card (its instance id), or None."""
    f = getattr(port, "steal_card", None)
    r = f(frm, to) if f and frm != to else None
    return r if isinstance(r, int) and not isinstance(r, bool) else None


def _steal(port, frm: str, to: str) -> bool:
    f = getattr(port, "steal_card", None)
    return bool(f and frm != to and f(frm, to))


def _holds(gv, turn, player: str, sid: str) -> bool:
    b = _board(gv, turn)
    return b.player_of(b.controller(sid)) == player and not _status(gv, sid, "unrest")


def _settlement_zones(gv, player: str) -> Dict[str, int]:
    cols = gv.get("colonies") if isinstance(gv.get("colonies"), dict) else {}
    out: Dict[str, int] = {}
    for c in cols.values():
        if isinstance(c, dict) and c.get("owner") == player and c.get("ocean"):
            out[str(c["ocean"])] = out.get(str(c["ocean"]), 0) + 1
    return out


# TM-036 Spice Trade
def _spice_begin(port, player):
    gv = port.gv()
    t = port.turn()
    rep = {"nid": "TM-036", "player": player}
    if player == "muslim":
        if _holds(gv, t, "muslim", "agadir") and _holds(gv, t, "muslim", "tangier"):
            if _vp(gv, "muslim", "vp_spice_1", "Spice trade (1 VP)", 1, once=False):
                rep["vp"] = 1
            port.save_gv(gv)
            port.log("tm_event", rep)
            return _form("Spice Trade", [_pick("to", "Give a card from the deck to", [{"value": q, "label": PNAME[q]} for q in PLAYERS if q != "muslim"])])
        rep["note"] = "the Muslim does not hold both Agadir and Tangier"
    elif player in ("spain", "france"):
        b = _board(gv, t)
        ok = any(_holds(gv, t, player, m) or MN.ally_power(m, gv, _mstate(gv, m)) == MN.MAIN_POWER[player]
                 for m in ("genoa", "venice"))
        if ok:
            return _form("Spice Trade", [_pick("who", "Who gains 1 VP", [
                {"value": "me", "label": f"{PNAME[player]} gains 1 VP and the Muslim draws a card"},
                {"value": "muslim", "label": f"The Muslim gains 1 VP and {PNAME[player]} draws a card"}])])
        rep["note"] = "neither Genoa nor Venice held or allied"
    elif player == "portugal":
        zones = _settlement_zones(gv, "portugal")
        if _holds(gv, t, "portugal", "anfa") and _holds(gv, t, "portugal", "agadir") \
                and any(z.endswith("_3") or z == "3" for z in zones):
            if _vp(gv, "portugal", "vp_spice_2", "Spice trade (2 VP)", 2, once=False):
                rep["vp"] = 2
        else:
            rep["note"] = "Portugal needs Anfa, Agadir and a settlement in Ocean Zone 3"
    port.save_gv(gv)
    port.log("tm_event", rep)
    return None


def _spice_finish(port, player, p, answers):
    gv = port.gv()
    if player == "muslim":
        to = _chosen(answers, _field(p, "to"))[0]
        port.log("tm_event", {"nid": "TM-036", "player": player, "gave_to": to, "drawn": _draw(port, to, "main")})
        return None
    who = _chosen(answers, _field(p, "who"))[0]
    gainer, drawer = (player, "muslim") if who == "me" else ("muslim", player)
    _vp(gv, gainer, "vp_spice_1", "Spice trade (1 VP)", 1, once=False)
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-036", "player": player, "vp_to": gainer, "vp": 1, "drew": drawer, "drawn": _draw(port, drawer, "main")})
    return None


# TM-081 Kingdom Tribute (partial)
def _tribute_begin(port, player):
    return _form("Kingdom Tribute", [_pick("n", "Cards to draw", [
        {"value": "2", "label": "2 cards"},
        {"value": "3", "label": "3 cards (each other player puts unrest in a space of yours; you discard a card and take a resource)"}])])


def _tribute_finish(port, player, p, answers):
    if p["data"].get("step") == "unrest":
        return _tribute_unrest(port, player, p, answers)
    if p["data"].get("step") == "discard":
        cid = _hand_chosen(port, p, answers, "card")[0]
        port.discard_card(player, cid)
        port.log("tm_event", {"nid": "TM-081", "player": player, "note": "a card of his hand discarded"})
        return None
    n = int(_chosen(answers, _field(p, "n"))[0])
    gv = port.gv()
    tv = dict(gv.get("tm_vp") or {})
    cards = dict(tv.get("cards") or {})
    cards[player] = list(cards.get(player) or []) + [{"sign": -1, "note": "Kingdom Tribute"}]
    tv["cards"] = cards
    gv["tm_vp"] = tv
    port.save_gv(gv)
    rep = {"nid": "TM-081", "player": player, "drawn": _draw(port, player, "main", n), "minus_card": True}
    if n == 3:
        # "a resource from the pool", with no kind named: the Muslim's is a caravan (the owner, 26 Dec 2026)
        rep["resources"] = _draw(port, player, "caravan" if player == "muslim" else "naval")
    port.log("tm_event", rep)
    if n != 3:
        return None
    p["data"]["queue"] = [q for q in getattr(port, "players", lambda: list(PLAYERS))() if q != player]
    p["data"]["discard"] = True
    return _tribute_ask(port, player, p)


def _tribute_spaces(gv, turn, player) -> List[str]:
    b = _board(gv, turn)
    return [s for s in _main_spaces(b) if b.player_of(b.controller(s)) == player and _unrest_ok(gv, s)]


def _tribute_ask(port, player, p):
    """Each other player, in turn, puts an unrest marker in an unoccupied space the tribute's player controls."""
    while p["data"]["queue"]:
        who = p["data"]["queue"][0]
        sp = _tribute_spaces(port.gv(), port.turn(), player)
        if sp:
            return _form("Kingdom Tribute", [_pick("space", f"Your unrest marker in a space of {PNAME[player]}", _space_opts(sp))]) \
                | {"who": who, "data": {"step": "unrest", "queue": p["data"]["queue"]}}
        p["data"]["queue"] = []
    if p["data"].pop("discard", None) and _choosable(port, player):
        return _form("Kingdom Tribute", [_hand_pick("card", "Discard a card of your choice", player, exclude=NOT_CHOSEN)]) | {
            "who": player, "data": {"step": "discard", "queue": []}}
    return None


def _tribute_unrest(port, player, p, answers):
    sid = _chosen(answers, _field(p, "space"))[0]
    gv = port.gv()
    if not _unrest_ok(gv, sid):
        raise Refused(f"{mv.place_name(sid)} is occupied or already in unrest")
    _ms(gv).append({"kind": "status", "type": "unrest", "space": sid})
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-081", "player": asks(p), "unrest": [mv.place_name(sid)]})
    p["data"]["queue"] = p["data"]["queue"][1:]
    return _tribute_ask(port, player, p)


# TM-083 Missive between Kings (partial)
def _missive(port, player):
    port.log("tm_event", {"nid": "TM-083", "player": player, "drawn": _draw(port, player, "main", 2),
                          "resources": _draw(port, player, "naval")})
    if not any(not c.get("home") and c.get("nid") != "TM-130" for c in getattr(port, "hand_cards", lambda f: [])(player)):
        return None                                        # no card to give away
    others = [q for q in getattr(port, "players", lambda: list(PLAYERS))() if q != player]
    return _form("Missive between Kings", [_hand_pick("card", "Give this card", player, exclude=("home", "bull")),
                                           _pick("to", "To", [{"value": q, "label": PNAME[q]} for q in others])])


def _missive_finish(port, player, p, answers):
    cid = _hand_chosen(port, p, answers, "card")[0]
    to = _chosen(answers, _field(p, "to"))[0]
    port.give_card(player, to, cid)
    port.log("tm_event", {"nid": "TM-083", "player": player, "note": f"a card given to {PNAME[to]}"})
    return None


# TM-099 Aixa, Palace Intrigue (partial)
def _aixa(port, player):
    port.log("tm_event", {"nid": "TM-099", "player": player, "resources": _draw(port, player, "naval")})
    gv = port.gv()
    b = _board(gv, port.turn())
    nasrid_home = [s for s, sp in de._tm_board_def()["spaces"].items() if sp.get("home") == "nasrid"]
    if gv.get("nasrids_surrender") or not any(b.player_of(b.controller(s)) == "spain" for s in nasrid_home):
        port.log("tm_event", {"nid": "TM-099", "player": player,
                              "note": "no hand is looked at: Spain holds no original Nasrid home space, or the Nasrids have surrendered"})
        return None
    return _form("Aixa, Palace Intrigue", [_pick("look", "Choose", [
        {"value": "spain", "label": "(a) Spain looks at the Muslim's hand"},
        {"value": "muslim", "label": "(b) the Muslim looks at Spain's hand"}])])


def _aixa_finish(port, player, p, answers):
    who = _chosen(answers, _field(p, "look"))[0]
    other = "muslim" if who == "spain" else "spain"
    n = getattr(port, "show_hand", lambda a, b_: 0)(other, who)
    port.log("tm_event", {"nid": "TM-099", "player": player, "note": f"{PNAME[who]} looks at {PNAME[other]}'s hand ({n} cards, shown to him alone)"})
    return None


# TM-107 Resistance of the Beltranejos (partial)
def _beltr_res(port, player):
    gv = port.gv()
    rep = {"nid": "TM-107", "player": player}
    if not gv.get("beltranejos_surrender"):
        rep["note"] = "not playable: the Beltranejos have not surrendered"
        port.log("tm_event", rep)
        return None
    for s in ("tui", "sanabria"):                        # theirs again, the other powers' units displaced (12.5)
        de._tm_set_control(gv["tm_markers"], de._tm_board_def(), s, "beltranejos")
    for s in ("tui", "sanabria"):                        # once both have changed hands: neither is a refuge
        pw = sorted({E._power(m) for m in _ms(gv) if m.get("space") == s and m.get("kind") in ("unit", "leader")
                     and E._power(m) != "beltranejos"})
        if pw:
            rep.setdefault("displaced", []).extend(displace(gv, port.turn(), s, pw))
        _ms(gv).append({"kind": "unit", "space": s, "ctype": "beltranejos.inf.1", "v": 1, "face": "R"})
    _ms(gv).append({"kind": "control", "space": "tui", "power": "beltranejos", "shape": "square"})      # "indicate this with a square control marker"
    gv["tui_key"] = True                                 # a key for Portugal's VP while the Beltranejos hold it (20.4)
    if _vp(gv, "portugal", "vp_beltr_res", "Beltranejos resistance (1 VP)", 1):
        rep["vp"] = 1
    rep.update(control=["Tui", "Sanabria"], units=["a regular in Tui", "a regular in Sanabria"])
    port.save_gv(gv)
    port.log("tm_event", rep)
    return None


# TM-110 Baza, Guadix and Almeria Capitulate (partial)
BGA = ("baza", "guadix", "almeria")


def _bga(port, player):
    gv = port.gv()
    b = _board(gv, port.turn())
    sp = [s for s in BGA if b.player_of(b.controller(s)) == "spain"]
    na = [s for s in BGA if b.controller(s) == "nasrid"]
    rep = {"nid": "TM-110", "player": player}
    if len(sp) == 2 and len(na) == 1:
        de._tm_set_control(gv["tm_markers"], de._tm_board_def(), na[0], "castile")
        rep["control"] = [mv.place_name(na[0])]
        others = [q for q in _others_at(gv, na[0], ()) if E.player_of(q) != "spain"]       # ships too (12.5)
        rep["units"] = ["displaced: " + x for x in displace(gv, port.turn(), na[0], others)]
        port.save_gv(gv)
    else:
        rep["note"] = "not playable: Spain must hold two of Baza, Guadix and Almería and the Nasrids the third"
    port.log("tm_event", rep)
    return None


# TM-112 Boabdil Captured by the Catholic Monarchs
def _boabdil_begin(port, player):
    rep = {"nid": "TM-112", "player": player, "stolen": [{"from": "muslim", "to": "spain", "ok": _steal(port, "muslim", "spain")}]}
    gv = port.gv()
    m = next((x for x in _ms(gv) if x.get("kind") == "leader" and x.get("id") == "boabdil"
              and str(x.get("space") or "") in de._tm_board_def()["spaces"]), None)
    if not m:
        rep["note"] = "Boabdil is not on the map"
        port.log("tm_event", rep)
        return None
    rep["captured"] = {"leader": "Boabdil", "from": mv.place_name(m["space"])}
    m["space"] = "dungeon.spain"
    port.save_gv(gv)
    port.log("tm_event", rep)
    return _form("Boabdil captured", [_pick("free", "Boabdil", [
        {"value": "keep", "label": "Keep him in the Spanish dungeon"},
        {"value": "free", "label": "Free him now: Spain gains 1 VP and the Muslim places him in a Nasrid key"}])]) | {"who": "spain"}


def _boabdil_finish(port, player, p, answers):
    gv = port.gv()
    if p["data"].get("step") == "place":
        sid = _chosen(answers, _field(p, "key"))[0]
        next(x for x in _ms(gv) if x.get("kind") == "leader" and x.get("id") == "boabdil")["space"] = sid
        port.save_gv(gv)
        port.log("tm_event", {"nid": "TM-112", "player": "muslim", "placed": mv.place_name(sid)})
        return None
    if _chosen(answers, _field(p, "free"))[0] == "keep":
        port.log("tm_event", {"nid": "TM-112", "player": "spain", "note": "Boabdil stays in the Spanish dungeon"})
        return None
    rep = {"nid": "TM-112", "player": "spain", "note": "Boabdil freed (he may not combine Command Rating with El Zagal)"}
    gv["boabdil_freed"] = True                           # spring.formation_limit
    if _vp(gv, "spain", "vp_boabdil", "Boabdil liberated (1 VP)", 1):
        rep["vp"] = 1
    b = _board(gv, port.turn())
    keys = [s for s, sp in de._tm_board_def()["spaces"].items() if sp.get("type") == "key" and b.controller(s) == "nasrid"]
    m = next(x for x in _ms(gv) if x.get("kind") == "leader" and x.get("id") == "boabdil")
    if not keys:
        m["space"] = "turn_track"
        rep["note"] += "; no Nasrid key to place him: he waits on the Turn Track"
    port.save_gv(gv)
    port.log("tm_event", rep)
    if not keys:
        return None
    return _form("Boabdil freed", [_pick("key", "Place Boabdil in", _space_opts(keys))]) | {"who": "muslim", "data": {"step": "place"}}


# TM-116 Portuguese Commercial Settlements
def _pcs(port, player):
    gv = port.gv()
    zones = _settlement_zones(gv, "portugal")
    n = sum(1 if k == 1 else 2 for k in zones.values())
    dice = port.roll(n, "TM-116 Portuguese Commercial Settlements") if n else []
    fives, sixes = dice.count(5), dice.count(6)
    rep = {"nid": "TM-116", "player": player, "dice": dice, "zones": len(zones)}
    for _ in range(sixes):
        _vp(gv, "portugal", "vp_settlements_p", "Portuguese settlements (1 VP)", 1, once=False)
    if sixes:
        rep["vp"] = sixes
    port.save_gv(gv)
    if fives:
        rep["resources"] = _draw(port, "portugal", "naval", fives)
    port.log("tm_event", rep)
    return None


# TM-123 Jews Expelled (partial)
def _jews(port, player):
    gv = port.gv()
    taken = []
    # his own card is drawn before the other's joins his hand
    for q in sorted(("spain", "portugal"), key=lambda x: x != player):
        if q == player:                                   # his own: a random card of his hand, which stays there
            cid = getattr(port, "random_card", lambda f: None)(q)
        else:
            cid = _steal_id(port, q, player) if getattr(port, "hand_cards", None) else (_steal(port, q, player) or None)
        taken.append({"from": q, "to": player, "ok": bool(cid), "id": cid if isinstance(cid, int) and not isinstance(cid, bool) else None})
    taken.sort(key=lambda x: x["from"] != "spain")
    rep = {"nid": "TM-123", "player": player, "stolen": [{k: v for k, v in t.items() if k != "id"} for t in taken]}
    if _vp(gv, "france", "vp_jews", "Jews expelled (1 VP)", 1):
        rep["vp_to"], rep["vp"] = "france", 1
    port.save_gv(gv)
    rep["drew"], rep["drawn"] = "muslim", _draw(port, "muslim", "main")
    port.log("tm_event", rep)
    ids = [t["id"] for t in taken if t["id"]]
    if len(ids) < 2 or not getattr(port, "hand_cards", None):
        return None
    must = [c["id"] for c in port.hand_cards(player) if c["id"] in ids and c.get("mandatory")]
    # 6.1: a Mandatory Event is never discarded unplayed (the owner's ruling of 26 Dec 2026). The form is
    # the same for the table: only its player reads what is kept private (schemas.tm_event_for)
    return _form("Jews Expelled", [_hand_pick("keep", "Keep this one (the other is discarded)", player,
                                                only=must if len(must) == 1 else ids, resources=bool(getattr(port, "payables", None)))]) \
        | {"data": {"ids": ids}} | ({"private": "A Mandatory Event cannot be discarded: it is the one you keep."} if len(must) == 1 else {})


def _jews_finish(port, player, p, answers):
    keep = _hand_chosen(port, p, answers, "keep")[0]
    for cid in p["data"]["ids"]:
        if cid != keep:
            getattr(port, "discard_payable", port.discard_card)(player, cid)      # a card, or a resource (6.3)
    port.log("tm_event", {"nid": "TM-123", "player": player, "note": "one card kept, the other discarded"})
    return None


# TM-127 Bartolomé de las Casas (partial)
def _casas(port, player):
    rep = {"nid": "TM-127", "player": player, "resources": _draw(port, player, "naval"), "drawn": _draw(port, player, "main")}
    cid = None
    if player != "spain":
        cid = _steal_id(port, "spain", player) if getattr(port, "hand_cards", None) else _steal(port, "spain", player)
        rep["stolen"] = [{"from": "spain", "to": player, "ok": bool(cid)}]
    port.log("tm_event", rep)
    if not cid or isinstance(cid, bool) or not getattr(port, "hand_cards", None):
        return None
    return _form("Bartolomé de las Casas", [
        _pick("what", "The card drawn from Spain", [{"value": "return", "label": "Give it back to Spain"},
                                                     {"value": "exchange", "label": "Keep it and give Spain one of yours instead"}]),
        _hand_pick("give", "Your card for Spain (if you exchange)", player, exclude=("home",), lo=0)]) | {"data": {"taken": cid}}


def _casas_finish(port, player, p, answers):
    taken = p["data"]["taken"]
    if _chosen(answers, _field(p, "what"))[0] == "return":
        port.give_card(player, "spain", taken)
        port.log("tm_event", {"nid": "TM-127", "player": player, "note": "the card goes back to Spain"})
        return None
    give = _hand_chosen(port, p, answers, "give")
    if not give or give[0] == taken:
        raise Refused("Choose one of your own cards to give Spain")
    port.give_card(player, "spain", give[0])
    port.log("tm_event", {"nid": "TM-127", "player": player, "note": "the card kept; one of his own given to Spain in exchange"})
    return None


# TM-108 Slave Trade (partial)
def _slave_spots(port, player: str) -> list:
    """Where TM-108's first resource may go: the player's Naos on the Exploration Map, in an Ocean Zone
    or a settlement (18.7), with room for it (5.2), and its settlements with no resource."""
    from . import ocean_piracy as OP
    gv = port.gv()
    room = lambda m: not (gv.get(OP.LOOT_KEY) or {}).get(m["id"]) or len(OP.cargo(port, gv, m["id"], player)) < OP.capacity(bool(m.get("damaged")))
    out = [{"value": "nao:" + m["id"], "label": f"Nao {XP.nao_name(m['id'])} in {mv.place_name(m['space'])}"}
           for m in _ms(gv) if m.get("kind") == "nao" and OP.nao_player(m.get("id"), gv) == player
           and (OP.is_ocean(m.get("space")) or XP.settlement_zone(m.get("space") or "")) and room(m)]
    out += [{"value": "col:" + n, "label": f"The empty settlement {_col_label(gv, n)}"}
            for n, c in sorted(_colonies(gv).items()) if isinstance(c, dict) and c.get("owner") == player
            and not c.get("resource_id") and (de.TM_COLONIES.get(n) or {}).get("type") != "caravan"]
    return out


def _slave_begin(port, player):
    return _form("Slave Trade", [_pick("option", "Option", [
        {"value": "res", "label": "Three naval resources: one onto a Nao or an empty settlement of yours, two to your Player Card"},
        {"value": "die", "label": "Roll a die: 4-6 a card and 2 CP; 1-3 2 CP or a resource"}])])


def _slave_finish(port, player, p, answers):
    if p["data"].get("step") == "low":
        c = _chosen(answers, _field(p, "low"))[0]
        rep = {"nid": "TM-108", "player": player, "choice": c}
        if c == "res":
            # "a resource", with no kind named: the Muslim's is a caravan (the owner, 27 Dec 2026)
            rep["resources"] = _draw(port, player, "caravan" if player == "muslim" else "naval")
        else:
            p["data"]["cp"] = 2
        port.log("tm_event", rep)
        return None
    if p["data"].get("step") == "spot":
        kind, x = _chosen(answers, _field(p, "spot"))[0].split(":", 1)
        if kind == "nao":
            f = getattr(port, "resource_to_nao", None)
            ok = bool(f and f(player, x))
            where = "onto a Nao"
        else:
            f = getattr(port, "colony_refill", None)
            ok = bool(f and f(x))
            where = f"onto {_col_label(port.gv(), x)}"
        rep = {"nid": "TM-108", "player": player, "resources": _draw(port, player, "naval", 2),
               "note": (f"a naval resource {where}" if ok else f"no resource could go {where} (no room or an empty pool)")
                       + "; two to the Player Card"}
        port.log("tm_event", rep)
        return None
    if _chosen(answers, _field(p, "option"))[0] == "res":
        spots = _slave_spots(port, player)
        if spots:
            return _form("Slave Trade", [_pick("spot", "The first naval resource goes onto", spots)]) | {"data": {"step": "spot"}}
        port.log("tm_event", {"nid": "TM-108", "player": player, "resources": _draw(port, player, "naval", 2),
                              "note": "no Nao with room on the Exploration Map nor empty settlement: only the two to the Player Card"})
        return None
    d = port.roll(1, "TM-108 Slave Trade")[0]
    if d >= 4:
        p["data"]["cp"] = 2
        port.log("tm_event", {"nid": "TM-108", "player": player, "die": d, "drawn": _draw(port, player, "main")})
        return None
    port.log("tm_event", {"nid": "TM-108", "player": player, "die": d})
    return _form("Slave Trade", [_pick("low", f"Die {d}", [{"value": "cp", "label": "2 CP of actions"},
                                                             {"value": "res", "label": "A resource to your Player Card"}])]) | {"data": {"step": "low"}}


_cp_data = lambda player, p: (p.get("data") or {}).get("cp")
HANDLERS.update({
    "TM-036": H(_spice_begin, _spice_finish),
    "TM-081": H(_tribute_begin, _tribute_finish),
    "TM-083": H(_missive, _missive_finish),
    "TM-099": H(_aixa, _aixa_finish, cp=2),
    "TM-107": H(_beltr_res),
    "TM-110": H(_bga, cp=4),
    "TM-112": H(_boabdil_begin, _boabdil_finish),
    "TM-116": H(_pcs, cp=lambda player, p: 2 if player == "portugal" else 5),
    "TM-123": H(_jews, _jews_finish, cp=2),
    "TM-127": H(_casas, _casas_finish),
    "TM-108": H(_slave_begin, _slave_finish, cp=_cp_data),
})
REGISTRY.update({
    "TM-036": _e("auto", "Checks the player's condition (Agadir and Tangier; Genoa or Venice; Anfa, Agadir and Zone 3) and gives the VP and the cards."),
    "TM-081": _e("auto", "The 2 or 3 cards, the -1 Card marker for next turn and, with 3, the resource, each other player's unrest marker in a space of yours (each one chooses) and the card you discard (chosen from your hand)."),
    "TM-083": _e("auto", "The two cards, the naval resource and the card you give (not a Home card or the Papal Bull) to the player you choose."),
    "TM-099": _e("auto", "The naval resource and the 2 CP; with Spain holding an original Nasrid home space and the Nasrids not surrendered, the hand looked at (shown privately)."),
    "TM-107": _e("auto", "Only once the Beltranejos have surrendered: Tui and Sanabria theirs again (other units displaced), a regular in each, Portugal's VP, and Tui a key worth 1 VP to Portugal while they hold it (20.4)"),
    "TM-110": _e("partial", "Checks the condition and gives Spain the third space; the 4 CP.", "Displacing the opposing units there."),
    "TM-112": _e("auto", "The card from the Muslim hand, Boabdil to the Spanish dungeon, Spain's choice, and if freed the VP and the Muslim's key."),
    "TM-116": _e("auto", "The dice per zone with Portuguese settlements, a resource per 5 and a VP per 6; the CP."),
    "TM-123": _e("auto", "A random card from Spain's and from Portugal's hands (your own if you are one of them), the one you keep and the other discarded, France's VP, the Muslim's card, the 2 CP."),
    "TM-127": _e("auto", "The naval resource, the card and (not for Spain) a random card from the Spanish hand, given back or exchanged for one of yours."),
    "TM-108": _e("auto", "Either option: the first naval resource onto the Nao or empty settlement the player picks and two to "
                         "the Player Card, or the die with its card, CP or resource."),
})


# ── batch 4: units and leaders on the map ───────────────────────────────────

from . import diplomacy as DIP
from . import placement as PL

CANARIES = tuple(s for s, sp in de._tm_board_def()["spaces"].items() if sp.get("zone") == "Canarias")
MUSLIM_POWERS = ("north_africa", "nasrid")


def _units_of(gv, sid: str, powers) -> int:
    f = E.land_at(gv, sid)
    return sum(E.n_units(f[q]["units"]) for q in f if q in powers)


def _add_units(gv, sid: str, ctype: str, n: int, face: Optional[str] = None) -> None:
    for _ in range(n):
        m = {"kind": "unit", "space": sid, "ctype": ctype, "v": 1}
        if face:
            m["face"] = face
        _ms(gv).append(m)


def _remove(gv, sid: str, cls: str, n: int, told: list) -> dict:
    """told: the journal's lines, with the units lost beyond these for want of counters (5.3)."""
    gv, extra = E.remove_units(gv, sid, [{"cls": cls, "n": n}])
    told += E.extra_lines(sid, extra)
    return gv


def _major_units_in(gv, sids) -> bool:
    majors = {"castile", "aragon", "spain", "portugal", "beltranejos", "france", "north_africa", "nasrid", "ottoman"}
    return any(m.get("kind") == "unit" and m.get("space") in sids and E._power(m) in majors for m in _ms(gv))      # its squadrons too


# TM-023 Ottomans Seize Otranto (partial)
def _otranto(port, player):
    gv = port.gv()
    others = _others_at(gv, "otranto", ("ottoman",))      # "any units already in that space": ships too (12.5)
    _add_units(gv, "otranto", "ottoman.reg.1", 4)
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), "otranto", "north_africa")
    rep = {"nid": "TM-023", "player": player, "units": ["4 Ottoman regulars in Otranto"], "control": ["Otranto"]}
    gv["otranto_seized"] = True                          # 2 VP while the Muslim holds it (tm_vp.compute)
    rep["vp_to"], rep["vp"] = "muslim", 2
    if others:
        rep["units"] += ["displaced: " + x for x in displace(gv, port.turn(), "otranto", others)]
    port.save_gv(gv)
    port.log("tm_event", rep)
    check(port, "naples", "all", None, keep=("otranto",))     # 21.6 step 1a: all compete; Otranto stays as the card left it
    return None


# TM-037 Cardinal Cisneros Regent (partial; the ruler is Phase 1's)
def _cisneros(port, player):
    gv = port.gv()
    rep = {"nid": "TM-037", "player": player}
    if ((gv.get("rulers") or {}).get("spain")) not in ("ferdinand_ii", "cardinal_cisneros"):
        rep["note"] = "not playable: Isabella has not died"
        port.log("tm_event", rep)
        return None
    # the mark is this event's own: set already (a write between the card's removal and here, 18.1; tm_vp), it
    # would read as a war that has not begun
    gv.pop("cisneros_regent", None)
    at_war = DIP.relation(gv, "spain", "north_africa") == "war"
    if not at_war:                            # before the mark below, which already reads as a war: 9.4, a new war
        DIP._set_relation(gv, "spain", "north_africa", "war")           # may open a naval battle at once
    gv["cisneros_regent"] = True              # 22.3: Oran and Béjaïa VP from now on; 20.5: the war for good
    moved = []
    for s in ("oran", "bejaia"):
        moved += displace(gv, port.turn(), s, _others_at(gv, s, SPANISH))      # ships too, war or no war before (20.5)
        _add_units(gv, s, "castile.order.1", 2)
        de._tm_set_control(gv["tm_markers"], de._tm_board_def(), s, "castile")
    rep.update(units=["2 Order units in Oran", "2 Order units in Béjaïa"] + ["displaced: " + x for x in moved], control=["Oran", "Béjaïa"])
    if not at_war:
        rep["war"] = "Spain and North Africa now at war"
        # allies until now, they may share spaces (the owner's ruling, 19 Dec 2026, as 9.4 Intervention)
        rep["units"] += ["displaced: " + x for x in separate_at_war(gv, port.turn(), "spain", "north_africa")]
    port.save_gv(gv)
    port.log("tm_event", rep)
    return None


# TM-066 Abencerrajes, Influence or Treachery
def _aben_opts(gv) -> list:
    """"A Muslim formation": Nasrid and North African units are one only under a leader of both (5.1)."""
    from . import spring as SP
    out = []
    for s in de._tm_board_def()["spaces"]:
        have = {p["cls"].split("|")[0]: p["n"] for p in E.picks_of(gv, s, MUSLIM_POWERS) if p.get("cls") and p["cls"].endswith("|inf|M")}
        both = len(have) > 1 and any(set(have) <= SP.MULTI.get(m.get("id"), set()) for m in _ms(gv)
                                     if m.get("kind") == "leader" and m.get("space") == s)
        for g in [sorted(have)] if both else [[q] for q in have]:
            label = f"{mv.place_name(s)}: " + " + ".join(f"{have[q]} {_mname(q)}" for q in g) + " militia"
            out.append({"value": f"{s}|{g[0]}|inf|M" if len(g) == 1 else f"{s}|{'+'.join(g)}", "label": label})
    return out


def _splits(have: dict, n: int) -> List[dict]:
    """The ways to take n militia among the powers of a stack: [{power: k}]."""
    out = [{}]
    for q in sorted(have):
        out = [dict(x, **{q: k}) for x in out for k in range(min(have[q], n - sum(x.values())) + 1)]
    return [x for x in out if sum(x.values()) == n]


def _split_label(gv, sid: str, take: dict) -> str:
    """These militia of a space ({power: k}), and how many more go with them for want of counters (5.3)."""
    more = sum(x["n"] for x in E.extra_losses(gv, sid, [{"cls": f"{q}|inf|M", "n": k} for q, k in take.items() if k]))
    return " + ".join(f"{k} {mv.power_name(q)}" for q, k in take.items() if k) + (f" (⚠ {more} more lost, 5.3)" if more else "")


def _split_pick(gv, key: str, sid: str, have: dict, n: int) -> dict:
    """The field that asks which militia of a stack of several powers go."""
    return _pick(key, f"{mv.place_name(sid)}: which militia go", [
        {"value": ",".join(f"{q}:{k}" for q, k in x.items()), "label": _split_label(gv, sid, x)} for x in _splits(have, n)])


def _split_of(value: str) -> dict:
    return {q: int(k) for q, k in (x.split(":") for x in value.split(","))}


def _aben_begin(port, player):
    opts = _aben_opts(port.gv())
    if not opts:
        port.log("tm_event", {"nid": "TM-066", "player": player, "note": "no Muslim militia on the map"})
        return None
    most = min(6, max(_aben_have(port.gv(), o["value"])[1] for o in opts))      # no more than the largest stack has
    return _form("Abencerrajes", [_pick("stack", "The Muslim formation's militia", opts),
                                  _pick("n", "Militia lost", [{"value": str(i), "label": str(i)} for i in range(1, most + 1)])])


def _aben_have(gv, value: str):
    """The militia a formation of the form has: ({power: n}, all of them)."""
    sid, who = value.split("|")[:2]
    mil = {x["cls"].split("|")[0]: x["n"] for x in E.picks_of(gv, sid, MUSLIM_POWERS) if x.get("cls") and x["cls"].endswith("|inf|M")}
    have = {q: mil[q] for q in who.split("+") if q in mil}
    return have, sum(have.values())


def _aben_finish(port, player, p, answers):
    gv = port.gv()
    data = p.get("data") or {}
    if data.get("step") == "split":
        sid, take = data["sid"], _split_of(_chosen(answers, _field(p, "split"))[0])
    else:
        sid = _chosen(answers, _field(p, "stack"))[0].split("|")[0]
        have, all_ = _aben_have(gv, _chosen(answers, _field(p, "stack"))[0])
        n = min(int(_chosen(answers, _field(p, "n"))[0]), all_)
        if len(_splits(have, n)) > 1:                  # "up to 6 militias" of the formation: which ones
            return _form("Abencerrajes", [_split_pick(port.gv(), "split", sid, have, n)]) | {"data": {"step": "split", "sid": sid}}
        take = _splits(have, n)[0]
    n = sum(take.values())
    rep = {"nid": "TM-066", "player": player, "units": [f"{n} militia lost in {mv.place_name(sid)}"]}
    for q, k in take.items():
        if k:
            gv = _remove(gv, sid, f"{q}|inf|M", k, rep["units"])
            if player == "muslim":
                _add_units(gv, sid, f"{q}.inf.1", k, face="R")
    if player == "muslim":
        rep["units"].append(f"{n} regulars added")
    port.save_gv(gv)
    port.log("tm_event", rep)
    return None


# Guanche units in the Canaries
def _guanche_slots(gv, exclude_bencomo: bool = False) -> list:
    out = []
    for s in CANARIES:
        if exclude_bencomo and any(m.get("kind") == "leader" and m.get("id") == "bencomo" and m.get("space") == s for m in _ms(gv)):
            continue
        n = _units_of(gv, s, ("guanche",))
        out += [{"value": f"{s}|{i}", "label": f"{mv.place_name(s)}: Guanche unit {i}"} for i in range(1, n + 1)]
    return out


def _kill_guanches(gv, picks) -> list:
    per: Dict[str, int] = {}
    for v in picks:
        s = v.split("|")[0]
        per[s] = per.get(s, 0) + 1
    out = []
    for s, n in per.items():
        gv2 = _remove(gv, s, "guanche|reg|", n, [])   # counters of 1 only
        gv.clear()
        gv.update(gv2)
        out.append(f"{n} Guanche unit{'s' if n > 1 else ''} in {mv.place_name(s)}")
    return out


# TM-103 Great Drowsiness
def _drowsy_begin(port, player):
    gv = port.gv()
    if not _major_units_in(gv, CANARIES) or not _guanche_slots(gv):
        port.log("tm_event", {"nid": "TM-103", "player": player, "note": "no major power units (or no Guanches) in the Canaries"})
        return None
    return _form("Great Drowsiness", [_pick("units", "Up to 3 Guanche units to eliminate", _guanche_slots(gv), 0, 3)])


def _drowsy_finish(port, player, p, answers):
    gv = port.gv()
    gone = _kill_guanches(gv, _chosen(answers, _field(p, "units")))
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-103", "player": player, "units": [g + " eliminated" for g in gone]})
    return None


# TM-104 Guanche Rebellion on La Gomera (partial)
def _gomera(port, player):
    gv = port.gv()
    rep = {"nid": "TM-104", "player": player, "units": []}
    majors = [q for q in E.land_at(gv, "la_gomera") if q not in ("guanche", "independent")]
    allroll = []
    for p in E.picks_of(gv, "la_gomera", majors):
        if not p.get("cls"):
            continue
        dice = port.roll(p["n"], "TM-104 Guanche Rebellion on La Gomera")
        allroll += dice
        k = sum(1 for x in dice if x >= 4)
        if k:
            rep["units"].append(f"{k} {_mname(p['cls'].split('|')[0])} eliminated")
            gv = _remove(gv, "la_gomera", p["cls"], k, rep["units"])
    rep["dice"] = allroll
    _add_units(gv, "la_gomera", "guanche.reg.1", 2)
    rep["units"].append("2 Guanche units added")
    survivors = [q for q in E.land_at(gv, "la_gomera") if q not in ("guanche", "independent")]
    if survivors:
        rep["units"] += ["displaced: " + x for x in displace(gv, port.turn(), "la_gomera", survivors)]
    gv = E.guanche_clear(gv, "la_gomera")                     # only Guanches left: independent again (the owner, 26 Dec 2026)
    _grant(gv, port, player, "Guanche Rebellion on La Gomera", guanche_move=True)     # its 3 CP may move them or attack with them
    port.save_gv(gv)
    port.log("tm_event", rep)
    return None


# TM-111 Bencomo, Guanche Leader (partial)
def _bencomo(port, player):
    gv = port.gv()
    rep = {"nid": "TM-111", "player": player}
    b = _board(gv, port.turn())
    free = all(q == "guanche" for q in E.land_at(gv, "acentejo"))
    if b.controller("acentejo") not in ("guanche", "independent", None) or not free:
        rep["note"] = "not playable: Acentejo is not independent and free of non-Guanche units"
        port.log("tm_event", rep)
        return None
    present = leaves_the_game(gv, port.turn(), "TM-111")
    if not present:
        _ms(gv)[:] = [m for m in _ms(gv) if not (m.get("kind") == "leader" and m.get("id") == "bencomo")]
        _ms(gv).append({"kind": "leader", "id": "bencomo", "space": "acentejo"})
        rep["units"] = ["Bencomo in Acentejo"]
    _add_units(gv, "acentejo", "guanche.reg.1", 3)
    rep["units"] = rep.get("units", []) + ["3 Guanche units in Acentejo"]
    ok = _grant(gv, port, player, "Bencomo, Guanche Leader", guanche_ok=True, guanche_cp=5, guanche_keep=5)
    rep["note"] = "of the 7 CP, 5 are only for building, moving or assaulting with Guanche units" + \
        (" (Guanche units are built from the action menu)" if ok else "")
    port.save_gv(gv)
    port.log("tm_event", rep)
    if present:                                          # the card leaves the game if Bencomo was already there
        getattr(port, "remove_card", lambda *a: None)("TM-111", "Bencomo was already in play")
    return None


def leaves_the_game(gv: dict, turn: int, nid: Optional[str]) -> Optional[bool]:
    """6.2: whether TM-019 or TM-111 leaves the game with its event ("Remove ... if"), else it goes to the
    discard pile. None for a card with no such condition."""
    if nid == "TM-019":
        b = _board(gv, turn)
        return not any(b.controller(s) in ("guanche", "independent", None) for s in CANARIES)
    if nid == "TM-111":
        return any(m.get("kind") == "leader" and m.get("id") == "bencomo" and str(m.get("space") or "") in de._tm_board_def()["spaces"]
                   for m in _ms(gv))
    return None


# TM-019 Island People's Pride (partial)
def _pride_begin(port, player):
    gv = port.gv()
    if leaves_the_game(gv, port.turn(), "TM-019"):       # whoever plays it, with units there or not
        getattr(port, "remove_card", lambda *a: None)("TM-019", "no independent Canary space")
    # "if you do have units": a squadron alone too, as TM-103 counts it
    if any(m.get("kind") == "unit" and m.get("space") in CANARIES and E.player_of(E._power(m)) == player for m in _ms(gv)):
        slots = _guanche_slots(gv, exclude_bencomo=True)
        if not slots:
            port.log("tm_event", {"nid": "TM-019", "player": player, "note": "no Guanche unit away from Bencomo"})
            return None
        k = min(2, len(slots))
        return _form("Island People's Pride", [_pick("units", "Two Guanche units (not with Bencomo) jump off a cliff", slots, k, k)])
    b = _board(gv, port.turn())
    indep = [s for s in CANARIES if b.controller(s) in ("guanche", "independent", None)]
    if not indep:
        port.log("tm_event", {"nid": "TM-019", "player": player, "note": "no Canary space is independent: the card leaves the game"})
        return None
    if all(_major_units_in(gv, [s]) for s in indep):
        port.log("tm_event", {"nid": "TM-019", "player": player, "note": "every independent Canary space holds a major power's units"})
        return None
    # the event's 5 CP and the 3 of every Mandatory Event (6.1) add up (the owner's ruling of 26 Dec 2026)
    ok = _grant(gv, port, player, "Island People's Pride", guanche_ok=True, guanche_cp=5, guanche_keep=5)
    port.save_gv(gv)
    setter = getattr(port, "event_cp", None)
    if setter:
        setter(player, 8)
    port.log("tm_event", {"nid": "TM-019", "player": player,
                          "note": "5 CP to build (the action menu), move or assault with Guanche units, and the Mandatory Event's 3 CP for "
                                  "any action; Guanches assault without a siege"
                          + ("" if ok else " (by hand: no impulse of yours)")})
    return None


def _pride_finish(port, player, p, answers):
    gv = port.gv()
    gone = _kill_guanches(gv, _chosen(answers, _field(p, "units")))
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-019", "player": player, "units": [g + " eliminated" for g in gone]})
    return None


# TM-120 Cesare Borgia, Condottiere (partial)
MILITIA = {"france": "france.inf.1", "spain": "aragon.inf.1", "portugal": "portugal.inf.1", "muslim": "north_africa.inf.1"}


def _borgia_control(gv, turn) -> List[str]:
    """France takes the independent Italian spaces without troops; their names."""
    b = _board(gv, turn)
    got = [s for s, sp in de._tm_board_def()["spaces"].items()
           if sp.get("zone") == "Italy" and b.controller(s) == "independent" and not E.land_at(gv, s)]
    for s in got:
        de._tm_set_control(gv["tm_markers"], de._tm_board_def(), s, "france")
    return [mv.place_name(s) for s in got]


def _borgia_begin(port, player):
    gv = port.gv()
    if player == "muslim" and BG.can_take(gv) is None:  # 21.7: the Muslim takes the Papacy
        rep = BG.take(gv, port.turn())
        port.save_gv(gv)
        holder = getattr(port, "card_to_hand", lambda *a: None)(BG.PAPAL_BULL, "muslim")
        port.log("tm_borgia_papacy", dict(rep, nid="TM-120", player=player, bull=holder))
        return None
    if player == "france":                               # "update control before placing the units"
        got = _borgia_control(gv, port.turn())
        if got:
            port.save_gv(gv)
            port.log("tm_event", {"nid": "TM-120", "player": player, "control": got})
            gv = port.gv()
    b = _board(gv, port.turn())
    sg = E.sieges(gv)
    opts = [s for s, sp in de._tm_board_def()["spaces"].items()
            if sp.get("zone") == "Italy" and b.player_of(b.controller(s)) == player and s not in sg]
    opts = calm(gv, _not_overrun(gv, opts, player, MILITIA[player].split(".")[0]), MN.MAIN_POWER[player])
    if not opts:
        port.log("tm_event", {"nid": "TM-120", "player": player, "note": "no space of yours in Italy free of siege, enemy units, Unrest and Plague"})
        return None
    return _form("Cesare Borgia, Condottiere", [_pick("space", "Borgia and 4 militia to", _space_opts(opts))])


def _borgia_finish(port, player, p, answers):
    sid = _chosen(answers, _field(p, "space"))[0]
    gv = port.gv()
    rep = {"nid": "TM-120", "player": player, "control": []}
    if player == "france":                               # taken when the card was played; here for a form of before
        rep["control"] = _borgia_control(gv, port.turn())
    _ms(gv)[:] = [m for m in _ms(gv) if not (m.get("kind") == "leader" and m.get("id") == "borgia")]
    _ms(gv).append({"kind": "leader", "id": "borgia", "space": sid})
    gv["tm_borgia_by"] = player                          # whose leader he is (21.7 with Alexander VI)
    _add_units(gv, sid, MILITIA[player], 4, face="M")
    rep["units"] = [f"Cesare Borgia and 4 militia in {mv.place_name(sid)}"]
    rep["note"] = "Borgia leaves the map at the end of the turn; see 21.7 with Alexander VI"
    port.save_gv(gv)
    port.log("tm_event", rep)
    return None


HANDLERS.update({
    "TM-023": H(_otranto),
    "TM-037": H(_cisneros),
    "TM-066": H(_aben_begin, _aben_finish),
    "TM-103": H(_drowsy_begin, _drowsy_finish, cp=3),
    "TM-104": H(_gomera, cp=3),
    "TM-111": H(_bencomo, cp=7),
    "TM-019": H(_pride_begin, _pride_finish),
    "TM-120": H(_borgia_begin, _borgia_finish),
})
REGISTRY.update({
    "TM-023": _e("partial", "The 4 Ottoman regulars, North African control of Otranto, the 2 VP and Naples' status check (all compete).",
                 "Displacing the units that were in Otranto; taking the 2 VP off if Otranto is lost."),
    "TM-037": _e("partial", "The new ruler; with Isabella dead, 2 Order units and control in Oran and in Béjaïa, and Spain and North Africa at war.",
                 "Displacing the enemy units there."),
    "TM-066": _e("auto", "The militia the player chooses are lost (up to 6) and, if the Muslim plays it, as many regulars added."),
    "TM-103": _e("auto", "With major power units in the Canaries: up to 3 Guanche units eliminated (the player's choice); the 3 CP."),
    "TM-104": _e("partial", "A die per major power unit on La Gomera (4-6 eliminates it), 2 Guanche units added, the 3 CP.",
                 "Displacing the surviving major power units."),
    "TM-111": _e("partial", "Checks Acentejo, places Bencomo (if not in play) and 3 Guanche units; the 7 CP.",
                 "Keeping 5 of those CP for Guanche units; removing the card if Bencomo was already there."),
    "TM-019": _e("partial", "With units of yours in the Canaries: the two Guanche units you choose (not with Bencomo) are eliminated.",
                 "Otherwise the 5 CP of Guanche actions; removing the card when no Canary space is independent."),
    "TM-120": _e("partial", "Borgia and 4 of your militia in your Italian space; for France, the independent Italian spaces without troops.",
                 "Removing Borgia at the end of the turn; 21.7 with Alexander VI."),
})


# ── batch 5: the Home cards ─────────────────────────────────────────────────
# A placement step shared by the Home cards: one choice per unit, "kind|space",
# among the kinds the card allows and the spaces it allows.

KIND = {"reg": "regular", "mil": "militia", "cav": "cavalry", "art": "artillery", "ns": "naval squadron", "cor": "corsair"}


def unit_marker(power: str, kind: str, sid: str) -> dict:
    if kind in ("reg", "mil"):
        return {"kind": "unit", "space": sid, "ctype": f"{power}.inf.1", "v": 1, "face": "R" if kind == "reg" else "M"}
    if kind == "cor":
        return {"kind": "unit", "space": sid, "ctype": f"{power}.ns", "v": 1, "face": "C"}
    ctype = {"cav": f"{power}.cav.2-1", "art": f"{power}.art.2-1", "ns": f"{power}.ns"}[kind]
    return {"kind": "unit", "space": sid, "ctype": ctype, "v": 1}


NO_SPACE = "no space free of Unrest and Plague to add the units to"


def is_port(sid: str) -> bool:
    return bool((de._tm_board_def()["spaces"].get(sid) or {}).get("ports"))


def calm(gv, spaces, power) -> List[str]:
    """No card adds units where there is Unrest or Plague (the owner's ruling of 25 Dec 2026: 17's
    "Units may never be constructed in a space with an Unrest or Plague marker" holds for them too).
    power: whose units, or the function that says it for each space. A Morisco Uprising marker is
    no Unrest for the Nasrids (20.1), but no card places a Nasrid unit there either (the owner's ruling of
    27 Dec 2026); a Morisco one, whoever places it, is "morisco"."""
    whose = power if callable(power) else (lambda s: power)
    up = E.uprising_spaces(gv)
    return [s for s in spaces if not _status(gv, s, "plague") and s not in E.unrest_spaces(gv, [whose(s)])
            and not (s in up and whose(s) == "nasrid")]


def home_spaces(gv, turn: int, home, player: str, besieged: bool = False, anyhow: bool = False) -> List[str]:
    """anyhow: with Unrest or Plague too (pieces already on the map that go there)."""
    from .actions import _enemy_in
    homes = (home,) if isinstance(home, str) else tuple(home)
    b = _board(gv, turn)
    sg = E.sieges(gv)
    # 2.4: a space split between two home powers is a home space of both, whoever its first colour is
    # (Algiers for North Africa only after the Regency); 17.2: never where enemy units are
    # and the Nasrid ones are Castile's from the surrender on (22.1)
    out = [s for s in de._tm_board_def()["spaces"]
           if set(b.homes(s)) & set(homes) and b.in_play(s) and b.player_of(b.controller(s)) == player      # 20.2: the Berber spaces from Turn 4
           and (besieged or (s not in sg and not _enemy_in(gv, s, player, homes)))]
    if homes[0] == "nasrid" and not anyhow:           # 20.1: a Morisco Uprising gives the space, "but not the home space property"
        spaces = de._tm_board_def()["spaces"]         # and a reconquered one with a Nasrid marker lost it (never a key)
        lost = {m.get("space") for m in _ms(gv) if m.get("kind") == "control" and m.get("power") == "nasrid"}
        out = [s for s in out if s not in E.uprising_spaces(gv) and not (s in lost and de._tm_nasrid_home(spaces[s]))]
    return out if anyhow else calm(gv, out, homes[0])


def _slots(slots: list, spaces: List[str]) -> list:
    """slots: [(label, [kinds])] -> one field per unit."""
    fields = []
    for i, (label, kinds) in enumerate(slots):
        opts = [{"value": f"{k}|{s}", "label": f"{KIND[k]} in {mv.place_name(s)}"} for k in kinds for s in spaces
                if k != "ns" or is_port(s)]
        fields.append(_pick(f"u{i}", label, opts, min(1, len(opts))))      # no space for it: the rest of the card goes on
    return fields


def _place(port, gv, power: str, p: dict, answers: dict, n: int) -> List[str]:
    out = []
    for i in range(n):
        for v in _chosen(answers, _field(p, f"u{i}")):
            k, s = v.split("|")
            _ms(gv).append(unit_marker(power, k, s))
            out.append(f"{KIND[k]} in {mv.place_name(s)}")
    return out


def _option(title: str, opts: list, extra: Optional[list] = None) -> dict:
    return _form(title, [_pick("option", "Option", [{"value": v, "label": l} for v, l in opts])] + (extra or []))


# TM-001 The Alhambra of Granada
NO_ALHAMBRA = "no Nasrid home space to add units to, and Granada is not the Muslim's"


def _alhambra_spaces(gv, turn) -> List[str]:
    b = _board(gv, turn)
    return [s for s in home_spaces(gv, turn, "nasrid", "muslim") if b.controller(s) == "nasrid"]


def _alhambra_options(gv, turn) -> list:
    """Only the options whose condition is met."""
    opts = [("units", "Add 4 units (cavalry or regulars) to Nasrid home spaces")] if _alhambra_spaces(gv, turn) else []
    b = _board(gv, turn)
    return opts + ([("vp", "Gain 1 VP if you control Granada")] if b.player_of(b.controller("granada")) == "muslim" else [])


def _alhambra_begin(port, player):
    opts = _alhambra_options(port.gv(), port.turn())
    if not opts:
        port.log("tm_event", {"nid": "TM-001", "player": player, "note": NO_ALHAMBRA})
        return None
    return dict(_option("The Alhambra of Granada", opts),
                text="The third option, the attacker's reroll with three fewer dice, is played in an assault on a Nasrid "
                     "defender, after both sides roll.")


def _alhambra_finish(port, player, p, answers):
    gv = port.gv()
    if p["data"].get("step") == "units":
        port.log("tm_event", {"nid": "TM-001", "player": player, "units": _place(port, gv, "nasrid", p, answers, 4)})
        port.save_gv(gv)
        return None
    opt = _chosen(answers, _field(p, "option"))[0]
    if opt == "units":
        sp = _alhambra_spaces(gv, port.turn())
        if not sp:
            port.log("tm_event", {"nid": "TM-001", "player": player, "note": "no Nasrid home space to add them to"})
            return None
        return _form("The Alhambra of Granada", _slots([(f"Unit {i}", ["reg", "cav"]) for i in range(1, 5)], sp)) | {"data": {"step": "units"}}
    if opt == "vp":
        b = _board(gv, port.turn())
        rep = {"nid": "TM-001", "player": player}
        if b.controller("granada") == "nasrid" or b.player_of(b.controller("granada")) == "muslim":
            _vp(gv, "muslim", "vp_alhambra", "Alhambra (1 VP)", 1, once=False)
            rep["vp"] = 1
        else:
            rep["note"] = "the Muslim does not control Granada"
        port.save_gv(gv)
        port.log("tm_event", rep)
        return None
    port.log("tm_event", {"nid": "TM-001", "player": player, "note": "the assault reroll is applied by hand"})
    return None


# TM-002 Sultanate of Fez
def _fez_begin(port, player):
    opts = [("units", "1 cavalry, 1 regular and 2 militia; +1 influence; a status check where all compete")]
    if war_targets(port.gv(), port.turn(), "muslim"):
        opts.append(("war", "A free declaration of war, and 4 CP unless it is against Spain"))
    return _option("Sultanate of Fez", opts)


def _fez_finish(port, player, p, answers):
    gv = port.gv()
    step = p["data"].get("step")
    if step == "units":
        m = next(iter(_chosen(answers, _field(p, "minor"))), None)
        if m and _chosen(answers, _field(p, "check")) == [m]:
            raise Refused(f"Resolve another minor: {_mname(m)} is the one whose influence you advance")
        units = _place(port, gv, "north_africa", p, answers, 4)
        infl = [shift_infl(gv, m, "muslim", 1)] if m else []
        port.save_gv(gv)
        port.log("tm_event", {"nid": "TM-002", "player": player, "units": units, **({"infl": infl} if infl else {})})
        c = _chosen(answers, _field(p, "check"))
        if c:
            check(port, c[0], "all", None)
        return None
    if step == "war2":
        w = _declare_if(port, "muslim", p, answers, "Sultanate of Fez")
        p["data"]["cp"] = 0 if w and w["target"] == "spain" else 4
        return None
    if _chosen(answers, _field(p, "option"))[0] == "units":
        sp = home_spaces(gv, port.turn(), "north_africa", "muslim")
        others = [m for m in MN.MINORS if m != "papacy"]
        rises = MN.can_rise(gv, "muslim", others)
        return _form("Sultanate of Fez", _slots([("Cavalry", ["cav"]), ("Regular", ["reg"]), ("Militia", ["mil"]), ("Militia", ["mil"])], sp) + [
            _pick("minor", "+1 influence in", _minor_opts(rises), min(1, len(rises))),
            _pick("check", "Then resolve another minor (all compete; optional)", _minor_opts(_checkable(gv, others)), 0, 1)]) \
            | {"data": {"step": "units"}}
    return _fez_war_form(port, player, p, gv)


# TM-003 Overseas Kingdom
def _free_naos(gv, power: str, n: int) -> List[str]:
    on = {m.get("id") for m in _ms(gv) if m.get("kind") == "nao"} | set(gv.get("tm_naos_lost") or [])     # 16.5 step 3
    return [x["id"] for x in mv.raw().get("naos", []) if x.get("power") == power and x["id"] not in on
            and x["id"] not in ("vasco_da_gama", "columbus")][:n]


def _grant(gv, port, player: str, source: str, **grants) -> bool:
    """In place: what the event allows for the rest of the player's impulse (impulses.grant);
    nothing outside it (a headline, the Winter)."""
    from . import impulses as IMP
    st = IMP.grant(gv.get("tm_impulse"), port.turn(), player, source, **grants)
    if st is None:
        return False
    gv["tm_impulse"] = st
    return True


def _nao_settle_field(gv, player: str, label: str = "Or put it straight into one of your settlements"):
    from .actions import nao_settlements
    if len(XP.naos_on_map(gv, player)) >= 2:             # 5.2: a settlement is on the Exploration Map
        return None
    opts = [{"value": sid, "label": name} for sid, name in nao_settlements(gv, player)]
    return _pick("settle", label, opts, 0, 1) if opts else None


def _overseas_begin(port, player):
    return _option("Overseas Kingdom", [("a", "2 militia and a naval squadron at home, a Nao; then 2 free naval moves"),
                                         ("b", "3 militia or 1 cavalry to unbesieged spaces you control; 2 CP")])


def _overseas_finish(port, player, p, answers):
    gv = port.gv()
    step = p["data"].get("step")
    if step == "b":
        mix = _chosen(answers, _field(p, "mix"))[0]
        where = [_chosen(answers, _field(p, k)) for k in ("s1", "s2", "s3")]
        if mix == "cav":
            places = [("cav", where[0][0])]
        else:
            if not all(where):
                raise Refused("Choose a space for each of the three militia")
            places = [("mil", w[0]) for w in where]
        for k, sid in places:
            _ms(gv).append(unit_marker("portugal", k, sid))
        p["data"]["cp"] = 2
        port.save_gv(gv)
        port.log("tm_event", {"nid": "TM-003", "player": player, "units": [f"{KIND[k]} in {mv.place_name(x)}" for k, x in places]})
        return None
    if step == "a":
        units = _place(port, gv, "portugal", p, answers, 3)
        rep = {"nid": "TM-003", "player": player, "units": units}
        nao = _free_naos(gv, "portugal", 1)
        if nao:
            _ms(gv).append({"kind": "nao", "id": nao[0], "space": "built_naos"})
            rep["units"].append("a Nao in the Built Naos box")
        if _grant(gv, port, player, "Overseas Kingdom", naval_move=2):
            rep["note"] = "then 2 free naval moves (in the action menu)"
        else:
            rep["note"] = "then 2 naval moves (by hand: no impulse of yours)"
        port.save_gv(gv)
        port.log("tm_event", rep)
        return None
    opt = _chosen(answers, _field(p, "option"))[0]
    if opt == "a":
        sp = home_spaces(gv, port.turn(), "portugal", "portugal")
        return _form("Overseas Kingdom", _slots([("Militia", ["mil"]), ("Militia", ["mil"]), ("Naval squadron", ["ns"])], sp)) | {"data": {"step": "a"}}
    b = _board(gv, port.turn())
    from .actions import _enemy_in
    sg = E.sieges(gv)
    sp = calm(gv, [s for s in de._tm_board_def()["spaces"] if b.player_of(b.controller(s)) == "portugal" and s not in sg
                   and not _enemy_in(gv, s, "portugal", "portugal")], "portugal")          # 17.2: never where enemy units are
    if not sp:
        p["data"]["cp"] = 2
        port.log("tm_event", {"nid": "TM-003", "player": player, "note": NO_SPACE})
        return None
    return _form("Overseas Kingdom", [
        _pick("mix", "Add", [{"value": "mil", "label": "3 militia"}, {"value": "cav", "label": "1 cavalry"}]),
        _pick("s1", "First unit to", _space_opts(sp)),
        _pick("s2", "Second militia to (not with the cavalry)", _space_opts(sp), 0, 1),
        _pick("s3", "Third militia to (not with the cavalry)", _space_opts(sp), 0, 1)]) | {"data": {"step": "b"}}


# TM-004 Joanna la Beltraneja
def _beltranejos_home_key(gv, turn) -> bool:
    b = _board(gv, turn)
    return any(x.get("home") == "beltranejos" and x.get("type") == "key" and b.controller(s) == "beltranejos"
               for s, x in de._tm_board_def()["spaces"].items())


JOANNA_GROUPS = (("a", "(a) spaces with unbesieged Beltranejos units"),
                 ("b", "(b) controlled spaces with neither enemy nor Beltranejos units"))


def _joanna_spaces(gv, turn, g: str) -> List[str]:
    b = _board(gv, turn)
    homes = [s for s, x in de._tm_board_def()["spaces"].items() if x.get("home") == "beltranejos"]
    if g == "a":
        sp = [s for s in homes if _units_of(gv, s, ("beltranejos",)) and _besieged_units(gv, s, "portugal") is None]    # besiegers are not besieged (15)
    else:
        sp = [s for s in homes if b.controller(s) == "beltranejos"
              and not any(q == "beltranejos" or E.enemy(gv, "beltranejos", q, s) for q in E.land_at(gv, s))]
    return calm(gv, sp, "beltranejos")


def _joanna_begin(port, player):
    opts = [("a", "Roll for Beltranejos home spaces (choose which group next); then 4 CP")]
    if _beltranejos_home_key(port.gv(), port.turn()):
        opts.append(("vp", "Gain 1 VP if the Beltranejos control a home key"))
    return _option("Joanna la Beltraneja", opts)


def _joanna_finish(port, player, p, answers):
    gv = port.gv()
    step = p["data"].get("step")
    if not step:
        opt = _chosen(answers, _field(p, "option"))[0]
        if opt == "vp":
            rep = {"nid": "TM-004", "player": player}
            if _beltranejos_home_key(gv, port.turn()):
                _vp(gv, "portugal", "vp_joanna", "Joanna (1 VP)", 1, once=False)
                rep["vp"] = 1
            else:
                rep["note"] = "the Beltranejos control no home key"
            port.save_gv(gv)
            port.log("tm_event", rep)
            return None
        groups = [{"value": g, "label": l} for g, l in JOANNA_GROUPS if _joanna_spaces(gv, port.turn(), g)]
        if not groups:                                    # "Then play 4 CP" all the same
            p["data"]["cp"] = 4
            port.log("tm_event", {"nid": "TM-004", "player": player, "note": "no Beltranejos home space to roll for"})
            return None
        return _form("Joanna la Beltraneja", [_pick("group", "Roll for", groups)]) | {"data": {"step": "group"}}
    if step == "group":
        sp = _joanna_spaces(gv, port.turn(), _chosen(answers, _field(p, "group"))[0])
        rolls, six = [], []
        for s in sp:
            d = port.roll(1, f"TM-004 Joanna la Beltraneja: {mv.place_name(s)}")[0]
            rolls.append(f"{mv.place_name(s)} {d}")
            if d == 5:
                _ms(gv).append(unit_marker("beltranejos", "reg", s))
            elif d == 4:
                _ms(gv).append(unit_marker("beltranejos", "mil", s))
            elif d == 6:
                six.append(s)
        port.save_gv(gv)
        p["data"]["cp"] = 4
        port.log("tm_event", {"nid": "TM-004", "player": player, "units": rolls, "note": "5: a regular; 4: a militia; 6: a regular or a cavalry"})
        if not six:
            return None
        # each 6 places its unit in its own space: only that space's options (the audit, 14 Dec 2026:
        # every field listed every space, and a unit chosen for another space was refused)
        return _form("Joanna la Beltraneja", [dict(_slots([(f"On a 6 in {mv.place_name(s)}", ["reg", "cav"])], [s])[0], key=f"u{i}")
                                                     for i, s in enumerate(six)]) \
            | {"data": {"step": "six", "six": six, "cp": 4}}
    six = p["data"]["six"]
    units = []
    for i, s in enumerate(six):
        k, s2 = _chosen(answers, _field(p, f"u{i}"))[0].split("|")
        if s2 != s:
            raise Refused(f"The unit for {mv.place_name(s)} goes there")
        _ms(gv).append(unit_marker("beltranejos", k, s))
        units.append(f"{KIND[k]} in {mv.place_name(s)}")
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-004", "player": player, "units": units})
    return None


# TM-005 Tanto Monta, Monta Tanto
NO_FERDINAND = "Isabella has died, and Ferdinand has no space to go to"


def _isabella(gv) -> bool:
    return (gv.get("rulers") or {}).get("spain") not in ("ferdinand_ii", "cardinal_cisneros")


def _ferdinand_to(gv, turn) -> List[str]:
    """Where TM-005 may take Ferdinand: "any controlled home space of Aragon or Castile free of unrest and enemy units"."""
    if not any(x.get("kind") == "leader" and x.get("id") in ("ferdinand", "ferdinand_aragon") for x in _ms(gv)):
        return []
    return [s for s in home_spaces(gv, turn, ("aragon", "castile"), "spain", besieged=True, anyhow=True)
            if not _status(gv, s, "unrest") and not E.defenders_in(gv, s, ["castile", "aragon"])]


def _tanto_begin(port, player):
    gv = port.gv()
    opts = [("move", "Move Ferdinand to a controlled home space of Aragon or Castile; 5 CP")] if _ferdinand_to(gv, port.turn()) else []
    if _isabella(gv) and _retrievable(port, player):
        opts.append(("retrieve", "If Isabella is alive, retrieve a card from the discard pile"))
    if not opts:
        port.log("tm_event", {"nid": "TM-005", "player": player, "note": "Ferdinand has no space to go to, and no card may be retrieved"})
        return None
    return _option("Tanto Monta, Monta Tanto", opts)


def _tanto_finish(port, player, p, answers):
    gv = port.gv()
    if p["data"].get("step") == "move":
        sid = _chosen(answers, _field(p, "space"))[0]
        m = next(x for x in _ms(gv) if x.get("kind") == "leader" and x.get("id") in ("ferdinand", "ferdinand_aragon"))
        frm = m.get("space")
        m["space"] = sid
        port.save_gv(gv)
        p["data"]["cp"] = 5
        port.log("tm_event", {"nid": "TM-005", "player": player, "units": [f"Ferdinand from {mv.place_name(frm)} to {mv.place_name(sid)}"]})
        return None
    if p["data"].get("step") == "retrieve":
        return _tanto_retrieve(port, player, p, answers)
    if p["data"].get("step") == "crown":
        return _tanto_crown(port, player, p, answers)
    if _chosen(answers, _field(p, "option"))[0] == "retrieve":
        return _tanto_retrieve_form(port, player, p, gv)
    sp = _ferdinand_to(gv, port.turn())
    if not sp:
        port.log("tm_event", {"nid": "TM-005", "player": player, "note": "Ferdinand has no space to go to"})
        return None
    return _form("Tanto Monta, Monta Tanto", [_pick("space", "Ferdinand to", _space_opts(sp))]) | {"data": {"step": "move"}}


# Home cards that add a fixed set of units: TM-007 (option b), TM-008, TM-009 (option b), TM-012 (option b)
def _units_card(nid, title, opts, plans):
    """opts: [(value, label)]; plans[value] = (power, home, player, slots, cp, extra) or a callable for the others."""
    def begin(port, player):
        # the Council's card and 3 CP only while Catalonia holds Barcelona: not offered otherwise
        now = [o for o in opts if not (nid == "TM-009" and o[0] == "a"
                                       and _board(port.gv(), port.turn()).controller("barcelona") != "catalonia")]
        return _option(title, now)

    def finish(port, player, p, answers):
        gv = port.gv()
        step = p["data"].get("step")
        if str(step or "").startswith("tlemcen_"):
            return _tlemcen_step(port, player, p, answers)
        if step:
            power, check_fn = p["data"]["power"], plans[step][5]
            n = len([f for f in p["form"]["fields"] if f["key"].startswith("u")])
            picks = [v for i in range(n) for v in _chosen(answers, _field(p, f"u{i}"))]
            if check_fn:
                check_fn([v.split("|")[0] for v in picks])
            for box, room in _fw_room(gv).items():
                if sum(1 for v in picks if v.split("|")[1] == box) > max(0, room):      # over it already: no more, but the rest goes on
                    raise Refused(f"{mv.place_name(box)}: units the card still takes: {max(0, room)} (20.9)")
            units = _place(port, gv, power, p, answers, n)
            rep = {"nid": nid, "player": player, "units": units}
            if "house" in [f["key"] for f in p["form"]["fields"]]:
                rep["nobles"] = [shift_noble(gv, _chosen(answers, _field(p, "house"))[0], 1)]
            port.save_gv(gv)
            port.log("tm_event", rep)
            return None
        opt = _chosen(answers, _field(p, "option"))[0]
        plan = plans.get(opt)
        if callable(plan):
            return plan(port, player, p, gv)
        if plan is None:
            port.log("tm_event", {"nid": nid, "player": player, "note": dict(opts)[opt] + ": by hand"})
            return None
        power, home, owner, slots, cp, _chk = plan
        sp = home_spaces(gv, port.turn(), home, owner)
        if callable(slots):
            slots = slots(gv)
        if cp:
            p["data"]["cp"] = cp
        room, home = (_fw_room(gv) if nid == "TM-008" else {}), sp
        sp = sp + [w for w, k in room.items() if k > 0]        # "or foreign war": the ones being fought, up to the card's limit
        fields = _slots(slots, sp)
        if nid == "TM-008":
            for f in fields[len(fields) if home else sum(k for k in room.values() if k > 0):]:
                f["min"] = 0                                   # the wars alone cannot take all three
            fields = [_pick("house", "Loyalty +1 for", _house_opts())] + fields
        return _form(title, fields) | {"data": {"step": opt, "power": power}}
    return begin, finish


def _fw_room(gv) -> Dict[str, int]:
    """France's Foreign Wars being fought: how many more units each card takes (20.9: "a major power
    may never exceed the indicated limit of units on a Foreign War card")."""
    from . import foreign_war as FW
    from .actions import FW_LIMITS
    return {w: FW_LIMITS[w][1] - _units_of(gv, w, ("france",)) for w in ("war_burgundy", "war_brittany") if FW.independents_left(gv, w)}


def _one_of_each(kinds):
    rest = [k for k in kinds if k != "reg"]
    if len(rest) != len(set(rest)):
        raise Refused("More than one regular may be added, but no more than one unit of each other type")


# ── an event's move "using the rules for Spring Deployment" (TM-007, TM-010; spring.event_move) ──
def _shim(port, gv=None):
    from types import SimpleNamespace
    return SimpleNamespace(game_variables=gv if gv is not None else port.gv(), current_turn=port.turn(),
                           game_type_code="tm", status="active")


def _evmove_start(port, player, p, title: str, powers, privileges: dict):
    from . import spring as SPR
    p["data"]["cp"] = 2
    forms = [f for f in SPR.event_formations(_shim(port), powers) if f["classes"] or f["leaders"]]
    if not forms:
        port.log("tm_event", {"nid": p["nid"], "player": player, "note": "no formation at a home key to move; 2 CP"})
        return None
    return _evmove_origins(forms, title) | {"data": {"step": "mv_from", "priv": privileges, "title": title, "powers": list(powers)}}


NO_MOVE = "none"


def _evmove_origins(forms, title: str) -> dict:
    """The origins of the move, and no move at all: a formation may find every way shut
    (the audit of 16 Dec 2026 left TM-007 waiting with no answer the server took)."""
    opts = [{"value": f"{f['power']}|{f['origin']}", "label": f"{mv.power_name(f['power'])} from {mv.place_name(f['origin'])}"} for f in forms]
    opts.append({"value": NO_MOVE, "label": "No move (only the 2 CP)"})
    return _form(title, [_pick("from", "The formation moves from", opts)]) | {"open": True}


def _evmove_back(port, p, title: str) -> dict:
    from . import spring as SPR
    forms = [f for f in SPR.event_formations(_shim(port), p["data"].get("powers") or [p["data"]["power"]]) if f["classes"] or f["leaders"]]
    return _evmove_origins(forms, title) | {"data": {"step": "mv_from"}}


def _evmove_preset(gv, power: str, f: dict) -> tuple:
    """What the form proposes, for its player to change: the best leader there and every unit that may go with him, as
    many as he commands (5.1). A table, 1 Jan 2027: it opened with no unit chosen, and Isabella left Valladolid
    alone. Returns ({class: n}, [leaders])."""
    from . import spring as SPR
    rows = {r["cls"]: r for r in f["classes"]}

    def with_(lids):
        own = {c: r["avail"] for c, r in rows.items() if not r["needs_multi"]}
        for take in ({c: r["avail"] for c, r in rows.items()}, own):
            out = SPR.within_limit(gv, take, [{"id": l} for l in lids], {c: r["options"] for c, r in rows.items()})
            art = [c for c in out if c.split("|")[1] == "art"]
            while SPR.artillery_alone(out) and art:            # 5.3: one for each infantry
                c = art[-1]
                less = [k for k in rows[c]["options"] if k < out[c]]
                if less:
                    out[c] = max(less)
                else:
                    del out[art.pop()]
            out = {c: n for c, n in out.items() if n in rows[c]["options"]}
            if not SPR._own_problem(power, rows, out, lids) and not SPR.artillery_alone(out):
                return out
        return {}
    best = max(([l] for l in f["leaders"]), key=lambda ls: sum(with_(ls).values()), default=[])
    units = with_(best)
    return (units, best) if units or best else ({}, [])


def _evmove_units(port, power: str, origin: str, title: str, chosen: Optional[tuple] = None) -> dict:
    """The step of who goes. chosen: what the player had chosen, when he comes back from the destinations."""
    from . import spring as SPR
    f = next((x for x in SPR.event_formations(_shim(port), [power]) if x["origin"] == origin), None)
    if not f:
        raise Refused("That formation is not there any more")
    take, lead = chosen or _evmove_preset(port.gv(), power, f)
    units = [{"value": f"{r['cls']}|{k}", "label": f"{r['label']} {k}"} for r in f["classes"] for k in range(1, r["avail"] + 1)]
    leaders = [{"value": l, "label": _leader_name(l)} for l in f["leaders"]]
    fields = [_pick("units", "The units that go", units, 0, len(units))
              | {"count": True, "preset": [f"{c}|{k}" for c, n in take.items() for k in range(1, n + 1)]}]
    if leaders:
        fields.append(_pick("leader", "Its leaders (the size is counted with one only)", leaders, 0, len(leaders)) | {"preset": list(lead)})
    odd = [f"{r['label']} {', '.join(map(str, r['options']))}" for r in f["classes"]
           if r["options"] != list(range(1, r["avail"] + 1))]      # 5.3: what the counters allow
    return _form(title, fields, text="A single-leader formation (5.1): the command rating of one leader, one more "
                                     "if cavalry goes; other leaders may go along but add no units; without a leader, 4 units."
                                     + (f" The counters split only as: {'; '.join(odd)}." if odd else "")) \
        | {"mover": origin, "open": True, "back": {"units": [], "leader": []}, "go": "Choose where they go",
           "data": {"step": "mv_units", "power": power, "origin": origin}}


def _leader_name(l: str) -> str:
    return (de._tm_board_def()["leaders"].get(l) or {}).get("name", l)


def _evmove_step(port, player, p, answers):
    """The steps after the origin: the units and the leader, then the destination, then the move."""
    from . import spring as SPR
    d, step, title = p["data"], p["data"]["step"], p["data"].get("title") or p.get("name")
    if step == "mv_from":
        pick = _chosen(answers, _field(p, "from"))[0]
        if pick == NO_MOVE:
            port.log("tm_event", {"nid": p["nid"], "player": player, "note": "no formation moved; 2 CP"})
            return None
        power, origin = pick.split("|")
        return _evmove_units(port, power, origin, title)
    if step == "mv_units":
        amounts: Dict[str, int] = {}
        for v in _chosen(answers, _field(p, "units")):
            cls = v.rsplit("|", 1)[0]
            amounts[cls] = amounts.get(cls, 0) + 1
        lids = _chosen(answers, _field(p, "leader")) if any(f["key"] == "leader" for f in p["form"]["fields"]) else []
        if not amounts and not lids:        # nothing picked: back to the origins (or no move)
            return _evmove_back(port, p, title)
        f = next((x for x in SPR.event_formations(_shim(port), [d["power"]]) if x["origin"] == d["origin"]), None)
        opts = {r["cls"]: r for r in (f or {}).get("classes") or []}
        for c, k in amounts.items():        # 5.3: only the splits the counters allow
            if c in opts and k not in opts[c]["options"]:
                can = ", ".join(str(x) for x in opts[c]["options"]) or "none"
                raise Refused(f"{mv.cls_label(c)}: the counters cannot split {k} off that stack; amounts that can move: {can}")
        why = SPR._own_problem(d["power"], opts, {c: k for c, k in amounts.items() if c in opts}, lids)
        if why:                                  # refused here, not at the destination (the audit of 16 Dec 2026)
            raise Refused(why)
        n = sum(v for c, v in amounts.items() if c.split("|")[1] != "art")
        lim, bonus = SPR.single_leader_limit(lids, amounts, port.gv())
        if n > lim + (bonus if any(c.split("|")[1] == "cav" for c in amounts) else 0):
            # refused here, while the units can still be picked again (5.0)
            raise Refused(f"Too many units, {n} (a single leader allows {lim}{' plus one cavalry' if bonus else ''})")
        if SPR.artillery_alone(amounts):
            raise Refused(SPR.art_alone(amounts))
        dests = {s: how for s, how in SPR.event_destinations(_shim(port), d["power"], d["origin"], sum(amounts.values()),
                                                                  units={c.split("|")[0] for c in amounts}, leaders=lids, **(d.get("priv") or {})).items()
                 if not SPR.entry_problem(port.gv(), d["origin"], s, {c.split("|")[0] for c in amounts}, lids,
                                          crown_of_aragon=bool((d.get("priv") or {}).get("med_chain")))}
        if not dests:
            raise Refused("No space can be reached with that formation")
        opts = [{"value": s, "label": mv.place_name(s) + (" (by sea)" if how == "sea" else "")} for s, how in sorted(dests.items(), key=lambda x: mv.place_name(x[0]))]
        opts.append({"value": NO_MOVE, "label": "Back: change who goes"})
        stay = sum(r["avail"] for r in (f or {}).get("classes") or [])
        who = ", ".join([f"{k} {mv.cls_label(c)}" for c, k in amounts.items()] + [_leader_name(l) for l in lids])
        where = mv.place_name(d["origin"])
        told = f"Leaving {where}: {who}." if amounts or not stay else \
            f"⚠ Leaving {where}: only {who}, with no units. The {stay} units there stay."
        return _form(title, [_pick("dest", "To", opts)]) \
            | {"private": told, "back": {"dest": [NO_MOVE]}, "go": "Move them",
               "data": {"step": "mv_dest", "units": amounts, "leaders": lids}}
    from . import plague as PL
    gv = port.gv()
    if step == "mv_plague":                   # 13.1: "the moving player may then decide which ones to lose"
        dest, r = d["dest"], d["plague"]
        lost: Dict[str, int] = {}
        for v in _chosen(answers, _field(p, "lost")):
            cls = v.rsplit("|", 1)[0]
            lost[cls] = lost.get(cls, 0) + 1
        return _evmove_plague(port, player, p, dest, r, [{"cls": c, "n": n} for c, n in lost.items()], False)
    dest = _chosen(answers, _field(p, "dest"))[0]
    if dest == NO_MOVE:                       # who goes, as it was chosen, to change it
        return _evmove_units(port, d["power"], d["origin"], title, (d.get("units") or {}, d.get("leaders") or []))
    gv = dict(gv)                             # the move is tried on a copy: the Plague may roll first
    try:
        rep = SPR.event_move(_shim(port, gv), d["power"], d["origin"], d.get("units") or {}, d.get("leaders") or [], dest, **(d.get("priv") or {}))
    except ValueError as e:
        raise Refused(str(e))
    if PL.here(port.gv(), d["origin"]):       # 13.1: "in either the Spring or Action Phases"
        picks = [{"cls": c, "n": int(n)} for c, n in (d.get("units") or {}).items() if int(n or 0) > 0] \
            + [{"item": {"kind": "leader", "id": l}} for l in d.get("leaders") or []]
        r = dict(PL.roll(picks, lambda why: port.roll(1, why)[0]), picks=picks)
        port.log("tm_plague_leave", dict({k: v for k, v in r.items() if k != "picks"}, place=mv.place_name(d["origin"]), player=player))
        losses = PL.auto_losses(picks, r["hits"])
        if losses is None:
            opts = [{"value": f"{x['cls']}|{k}", "label": f"{mv.cls_label(x['cls'])} {k}"} for x in picks if x.get("cls") for k in range(1, x["n"] + 1)]
            return _form(title, [dict(_pick("lost", "The units lost to the Plague (13.1)", opts, r["hits"], r["hits"]),
                                      count=True, **E.dear_losses(port.gv(), d["origin"], picks, r["hits"]))],
                         text=f"The formation leaves a space with the Plague: {r['hits']} of its units are lost, the others move on.") \
                | {"data": {"step": "mv_plague", "dest": dest, "plague": r}}
        return _evmove_plague(port, player, p, dest, r, losses, True)
    return _evmove_done(port, player, p, gv, rep)


def _evmove_plague(port, player, p, dest: str, r: dict, losses: list, auto: bool):
    """The formation of an event's move without what the Plague took (13.1), to its destination."""
    from . import plague as PL
    from . import spring as SPR
    d, gv0 = p["data"], port.gv()
    gv, left, extra = PL.apply(gv0, d["origin"], r["picks"], losses, r["leaders_out"])
    left = E.movable(gv, d["origin"], dest, left)
    if losses or r["leaders_out"]:
        port.log("tm_plague_losses", {"place": mv.place_name(d["origin"]), "player": player, "leaders": r["leaders_out"], "auto": auto,
                                      "lost": E.describe(gv0, d["origin"], losses) if losses else None, "extra": E.short_note(extra)})
    if not left:
        port.save_gv(gv)
        return None
    try:
        rep = SPR.event_move(_shim(port, gv), d["power"], d["origin"], {x["cls"]: x["n"] for x in left if x.get("cls")},
                             PL.leaders_of(left), dest, rolled=True, **(d.get("priv") or {}))
    except ValueError as e:                            # the dice stand: those left stay where they are
        port.save_gv(gv)
        port.log("tm_plague_move_void", {"player": player, "from": mv.place_name(d["origin"]), "to": mv.place_name(dest), "why": str(e)})
        return None
    return _evmove_done(port, player, p, gv, rep)


def _evmove_done(port, player, p, gv: dict, rep: dict):
    port.save_gv(gv)
    port.log("tm_event", {"nid": p["nid"], "player": player,
                          "units": [f"{', '.join(rep['detail'] + rep['leaders']) or 'the formation'} from {rep['from']} to {rep['to']}"
                                    + (" by sea" if rep["by_sea"] else "")]})
    return None


CROWN_OF_ARAGON_MOVE = {"big_by_sea": True, "med_chain": True, "ignore_fleets": True}
RISE_OF_FRANCE_MOVE = {"passes": 1}


ANY_LAND = ["reg", "mil", "cav", "art"]
_b7, _f7u = _units_card("TM-007", "Crown of Aragon", [("move", "Move a Spanish single-leader formation from a home key (Spring Deployment rules, "
                                                               "more than 5 by sea, several Mediterranean Sea Zones, past other fleets); then 2 CP"),
                                                      ("units", "Add 4 land units of any type to Aragonese home spaces")],
                        {"move": lambda port, player, p, gv: _evmove_start(port, player, p, "Crown of Aragon", ("castile", "aragon"), CROWN_OF_ARAGON_MOVE),
                         "units": ("aragon", "aragon", "spain", [(f"Unit {i}", ANY_LAND) for i in range(1, 5)], None, _one_of_each)})


def _f7(port, player, p, answers):
    if str(p["data"].get("step") or "").startswith("mv_"):
        return _evmove_step(port, player, p, answers)
    return _f7u(port, player, p, answers)


# TM-008's second option is a response to Tanto Monta's retrieval (asked to France then: _tanto_retrieve)
_b8, _f8 = _units_card("TM-008", "Power of the Crown", [("units", "Loyalty +1 for a house; 2 regulars and 1 cavalry at home or in a foreign war")],
                       {"units": ("france", "france", "france", [("Regular", ["reg"]), ("Regular", ["reg"]), ("Cavalry", ["cav"])], None, None)})


def _council_a(port, player, p, gv):
    b = _board(gv, port.turn())
    rep = {"nid": "TM-009", "player": player}
    if b.controller("barcelona") == "catalonia":
        rep["drew"], rep["drawn"] = "france", _draw(port, "france", "main")
        p["data"]["cp"] = 3
    else:
        rep["note"] = "Barcelona is not controlled by the Principality of Catalonia"
    port.log("tm_event", rep)
    return None


_b9, _f9 = _units_card("TM-009", "Council of the Principality", [("a", "If Catalonia controls Barcelona: a card and 3 CP"),
                                                                 ("units", "1 cavalry, 1 regular and 2 militia to Catalan home spaces")],
                       {"a": _council_a,
                        "units": ("catalonia", "catalonia", "france", [("Cavalry", ["cav"]), ("Regular", ["reg"]), ("Militia", ["mil"]), ("Militia", ["mil"])], None, None)})


def _tlemcen_b(port, player, p, gv):
    if not home_spaces(gv, port.turn(), "north_africa", "muslim"):
        return _tlemcen_resource(port, player, None)       # no space for them: the rest of the card goes on
    return _form("Barbary Pirates of Tlemcen", [
        _pick("mix", "Add", [{"value": "reg", "label": "2 regulars"}, {"value": "mil", "label": "3 militia"}])]) | {"data": {"step": "tlemcen_mix"}}


def _tlemcen_step(port, player, p, answers):
    """TM-012, "to home spaces of the North African Alliance": what, then a space for each unit."""
    gv = port.gv()
    if p["data"]["step"] == "tlemcen_mix":
        mix = _chosen(answers, _field(p, "mix"))[0]
        sp = home_spaces(gv, port.turn(), "north_africa", "muslim")
        if not sp:                                         # shut since the question was put
            return _tlemcen_resource(port, player, None)
        return _form("Barbary Pirates of Tlemcen", _slots([(f"{KIND[mix].capitalize()} {i}", [mix]) for i in range(1, 3 if mix == "reg" else 4)], sp)) \
            | {"data": {"step": "tlemcen_units"}}
    if p["data"]["step"] == "tlemcen_units":
        units = _place(port, gv, "north_africa", p, answers, len(p["form"]["fields"]))
    else:                                                  # tlemcen_b, a form of before: all in one space
        sid, mix = _chosen(answers, _field(p, "space"))[0], _chosen(answers, _field(p, "mix"))[0]
        n = 2 if mix == "reg" else 3
        for _ in range(n):
            _ms(gv).append(unit_marker("north_africa", mix, sid))
        units = [f"{n} {KIND[mix]}{'s' if mix == 'reg' else ''} in {mv.place_name(sid)}"]
    port.save_gv(gv)
    return _tlemcen_resource(port, player, units)


def _tlemcen_resource(port, player, units: Optional[list]):
    """"Take the Tlemcen caravan resource directly to your Player Card and fill its space". units: None
    when there was no space for any."""
    if units is None:
        port.log("tm_event", {"nid": "TM-012", "player": player, "note": NO_SPACE})
    rep = {"nid": "TM-012", "player": player, "units": units or []}
    col = (port.gv().get("colonies") or {}).get("tlemcen") or {}
    if col.get("resource_id") and getattr(port, "colony_take", None):
        port.colony_take("tlemcen", "in_hand", "muslim", "Barbary Pirates of Tlemcen")
        rep["resources"] = 1
        rep["note"] = "the Tlemcen caravan resource to the Muslim's card" + \
            (", and a new one in its space" if getattr(port, "colony_refill", lambda n: False)("tlemcen") else "")
    else:
        rep["note"] = "no caravan resource in Tlemcen to take"
    port.log("tm_event", rep)
    return None


def _tlemcen_a(port, player, p, gv):
    from .impulses import NAVAL_ONLY
    p["data"]["cp"] = 8
    gv = port.gv()
    ok = _grant(gv, port, player, "Barbary Pirates of Tlemcen", only=list(NAVAL_ONLY), only_label="Barbary Pirates of Tlemcen",
                piracy_no_markers=True, piracy_limits=True)
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-012", "player": player, "note": "the 8 CP are only for corsairs, squadrons, naval moves and piracy; "
                          "piracy places no marker" + ("" if ok else " (by hand: no impulse of yours)")})
    return None


_b12, _f12 = _units_card("TM-012", "Barbary Pirates of Tlemcen", [("cp", "Up to 8 CP for corsairs, squadrons, naval moves and piracy"),
                                                                  ("units", "2 regulars or 3 militia to North African Alliance home spaces; the Tlemcen caravan resource to your card")],
                         {"cp": _tlemcen_a, "units": lambda port, player, p, gv: _tlemcen_b(port, player, p, gv)})


# TM-010 The Rise of France
def _rise_begin(port, player):
    return _option("The Rise of France", [("units", "1 cavalry and 1 regular or 2 militia to a space with one of your leaders"),
                                           ("move", "Move a single-leader formation from a French home key (Spring Deployment rules, "
                                                    "one pass); Italian independents and the Papacy allied this turn; 2 CP")])


def _rise_finish(port, player, p, answers):
    gv = port.gv()
    if str(p["data"].get("step") or "").startswith("mv_"):
        return _evmove_step(port, player, p, answers)
    if p["data"].get("step") == "units":
        sid = _chosen(answers, _field(p, "space"))[0]
        mix = _chosen(answers, _field(p, "mix"))[0]
        kinds = ["cav", "reg"] if mix == "reg" else ["cav", "mil", "mil"]
        inside = _besieged_units(gv, sid, "france")
        if inside is not None and inside + len(kinds) > 4:
            raise Refused(f"{mv.place_name(sid)} is under siege: it may end with 4 units at most")
        for k in kinds:
            _ms(gv).append(unit_marker("france", k, sid))
        rep = {"nid": "TM-010", "player": player, "units": [f"{', '.join(KIND[k] for k in kinds)} in {mv.place_name(sid)}"]}
        port.save_gv(gv)
        port.log("tm_event", rep)
        return None
    if _chosen(answers, _field(p, "option"))[0] == "move":
        from . import spring as SPR
        gv[SPR.RISE] = {"turn": port.turn()}          # "During this move and for the rest of the turn"
        port.save_gv(gv)
        port.log("tm_event", {"nid": "TM-010", "player": player,
                              "note": "for the rest of the turn the simple independent spaces of Italy and the Papacy's spaces are allied to France"})
        return _evmove_start(port, player, p, "The Rise of France", ("france",), RISE_OF_FRANCE_MOVE)
    sp = sorted({m.get("space") for m in _ms(gv) if m.get("kind") == "leader" and E.player_of(_power_of_leader(m.get("id"))) == "france"
                 and m.get("space") in de._tm_board_def()["spaces"]})
    lead, sp = bool(sp), [s for s in calm(gv, sp, "france") if (_besieged_units(gv, s, "france") or 0) <= 2]      # room for the two at least
    if not sp:
        port.log("tm_event", {"nid": "TM-010", "player": player, "note": NO_SPACE if lead else "no French leader on the map"})
        return None
    return _form("The Rise of France", [_pick("space", "To the space of", _space_opts(sp)),
                                        _pick("mix", "With the cavalry", [{"value": "reg", "label": "1 regular"}, {"value": "mil", "label": "2 militia"}])]) \
        | {"data": {"step": "units"}}


def _besieged_units(gv, sid: str, player: str) -> Optional[int]:
    """The player's land units under siege in a space ("besieged stacks", 15: at most 4 inside), or None
    when no siege is laid against him there: the besieger's camp has no such limit."""
    from . import sieges as SGS
    siege = E.sieges(gv).get(sid)
    if not siege or any(E.power_player(gv, q) == player for q in SGS.outside_powers(siege)):
        return None
    return sum(E.n_units(f["units"]) for q, f in E.land_at(gv, sid).items() if E.power_player(gv, q) == player)


def _power_of_leader(lid):
    return (de._tm_board_def()["leaders"].get(lid) or {}).get("power")


# TM-011 Portuguese Explorations (partial) and TM-130 Papal Bull (partial)
def _explor_begin(port, player):
    return _option("Portuguese Explorations", [("a", "A naval squadron at home and 2 Naos (one may go to a settlement); then 2 free naval moves"),
                                                ("b", "Two resources from your settlements to your card (one you choose, one at random); 3 CP")])


def _explor_finish(port, player, p, answers):
    gv = port.gv()
    if p["data"].get("step") == "a":
        units = []
        for v in _chosen(answers, _field(p, "u0")):
            s = v.split("|")[1]
            _ms(gv).append(unit_marker("portugal", "ns", s))
            units.append(f"a naval squadron in {mv.place_name(s)}")
        settle = _chosen(answers, _field(p, "settle")) if any(f["key"] == "settle" for f in p["form"]["fields"]) else []
        for i, nid in enumerate(_free_naos(gv, "portugal", 2)):
            where = settle[0] if (i == 0 and settle) else "built_naos"
            _ms(gv).append({"kind": "nao", "id": nid, "space": where})
            units.append("a Nao in the Built Naos box" if where == "built_naos" else f"a Nao in {mv.place_name(where)}")
        ok = _grant(gv, port, player, "Portuguese Explorations", naval_move=2)
        port.save_gv(gv)
        port.log("tm_event", {"nid": "TM-011", "player": player, "units": units,
                              "note": "then 2 free naval moves (in the action menu)" if ok else "then 2 naval moves (by hand: no impulse of yours)"})
        return None
    if p["data"].get("step") == "b":
        p["data"]["cp"] = 3
        cols = gv.get("colonies") or {}
        first = _chosen(answers, _field(p, "first"))[0]
        zones = _chosen(answers, _field(p, "zones"))
        port.colony_take(first, "in_hand", player, "Portuguese Explorations")
        pool = sorted(n for n, c in cols.items() if isinstance(c, dict) and c.get("owner") == player and c.get("resource_id")
                      and str(c.get("ocean")) in zones and n != first)
        taken = [first]
        if pool:
            pick = getattr(port, "choose", lambda items, why: items[0])(pool, "TM-011 Portuguese Explorations: a settlement at random")
            port.colony_take(pick, "in_hand", player, "Portuguese Explorations")
            taken.append(pick)
        refill = getattr(port, "colony_refill", lambda n: False)
        filled = [n for n in taken if refill(n)]
        port.log("tm_event", {"nid": "TM-011", "player": player, "resources": len(taken),
                              "note": f"resources from {', '.join(mv.place_name(n) for n in taken)} to your card"
                                      + (f"; {', '.join(mv.place_name(n) for n in filled)} filled again" if filled else "")})
        return None
    if _chosen(answers, _field(p, "option"))[0] == "b":
        cols = gv.get("colonies") or {}
        mine = sorted(n for n, c in cols.items() if isinstance(c, dict) and c.get("owner") == player and c.get("resource_id")
                      and c.get("ocean"))
        if not mine or not getattr(port, "colony_take", None):
            p["data"]["cp"] = 3
            port.log("tm_event", {"nid": "TM-011", "player": player, "note": "no settlement of yours holds a resource"})
            return None
        zones = sorted({str(cols[n]["ocean"]) for n in mine})
        return _form("Portuguese Explorations", [
            _pick("first", "A resource of your choice, from", _space_opts(mine)),
            _pick("zones", "Two Ocean Zones with your settlements (a resource at random from them)",
                  [{"value": z, "label": mv.place_name(z)} for z in zones], min(2, len(zones)), min(2, len(zones)))]) | {"data": {"step": "b"}}
    sp = [s for s in home_spaces(gv, port.turn(), "portugal", "portugal") if is_port(s)]
    f = _nao_settle_field(gv, "portugal", "One of the two Naos into a settlement of yours instead (optional)")
    return _form("Portuguese Explorations", _slots([("Naval squadron", ["ns"])], sp) + ([f] if f else [])) | {"data": {"step": "a"}}


_cp_d = lambda player, p: (p.get("data") or {}).get("cp")
HANDLERS.update({
    "TM-001": H(_alhambra_begin, _alhambra_finish),
    "TM-002": H(_fez_begin, _fez_finish, cp=_cp_d),
    "TM-003": H(_overseas_begin, _overseas_finish, cp=_cp_d),
    "TM-004": H(_joanna_begin, _joanna_finish, cp=_cp_d),
    "TM-005": H(_tanto_begin, _tanto_finish, cp=_cp_d),
    "TM-007": H(_b7, _f7, cp=_cp_d),
    "TM-008": H(_b8, _f8),
    "TM-009": H(_b9, _f9, cp=_cp_d),
    "TM-010": H(_rise_begin, _rise_finish, cp=_cp_d),
    "TM-011": H(_explor_begin, _explor_finish, cp=_cp_d),
    "TM-012": H(_b12, _f12, cp=_cp_d),
})
REGISTRY.update({
    "TM-001": _e("auto", "Either the 4 units in Nasrid home spaces, or the VP for Granada; in an assault on a Nasrid defender, after "
                         "both rolls, the attacker rerolls with three fewer dice."),
    "TM-002": _e("partial", "The units, the influence and the status check (all compete); or the 4 CP after a war not against Spain.",
                 "The declaration of war itself."),
    "TM-003": _e("auto", "Either the 2 militia, the squadron, the Nao and 2 free naval moves (in the action menu); or the 3 militia or the cavalry and 2 CP."),
    "TM-004": _e("auto", "Either the dice per Beltranejos home space (with the 6's choice) and 4 CP, or the VP for a home key."),
    "TM-005": _e("partial", "Ferdinand to the space the player chooses and 5 CP.", "Retrieving a card from the discard pile."),
    "TM-007": _e("partial", "The 4 Aragonese units (one of each type but regulars); or the 2 CP.", "The Spring Deployment move."),
    "TM-008": _e("partial", "A house's loyalty, the 2 regulars and the cavalry (at home or on a foreign war card).",
                 "Cancelling Tanto Monta's retrieval (as a response)."),
    "TM-009": _e("auto", "Either the card and 3 CP if Catalonia holds Barcelona, or the Catalan units."),
    "TM-010": _e("partial", "The cavalry and the regular or 2 militia with a French leader; or the 2 CP.",
                 "The single-leader formation's move; the 4-unit limit of a besieged space."),
    "TM-011": _e("partial", "The squadron and the 2 Naos (one into a settlement if you wish) and 2 free naval moves (in the action menu); or the 3 CP.", "The settlements' resources (the second option)."),
    "TM-012": _e("partial", "The 8 CP, only for corsairs, squadrons, naval moves and piracy (the action menu holds the rest back), the piracy with no marker; or the 2 regulars or 3 militia.", "The Tlemcen caravan (the second option)."),
    "TM-130": _e("partial", "The 4 CP (for the player who controls the Papacy).", "The Excommunication or the Crusade."),
})


# ── batch 6: Ferrante, Famine, Supply Shortage, City State Rebels, Moriscos ──

import math


def _side(gv, q: str) -> Optional[str]:
    """Whose stack a power's units count for: its player, or the player its minor is allied to."""
    p = E.player_of(q)
    if p:
        return p
    if q in MN.MINORS:
        a = MN.ally_power(q, gv, _mstate(gv, q))
        return E.player_of(a) if a else None
    return None


def _slots_of(gv, sid: str, powers, naval: bool = False) -> list:
    """One option per unit (strength point) of these powers in the space: "sid|cls|k"."""
    out = []
    from . import spring as SPR
    ships: Dict[str, int] = {}
    for m in _ms(gv) if naval else []:                 # picks_of gives the land units and army leaders only
        if m.get("space") == sid and m.get("kind") == "unit" and E._power(m) in powers and not E._is_land_unit(m):
            ships[SPR._cls(m)] = ships.get(SPR._cls(m), 0) + int(m.get("v") or 1)
    for p in E.picks_of(gv, sid, powers) + [{"cls": c, "n": n} for c, n in sorted(ships.items())]:
        if not p.get("cls"):
            continue
        out += [{"value": f"{sid}|{p['cls']}|{k}", "label": f"{mv.place_name(sid)}: {mv.cls_label(p['cls'])} {k}"}
                for k in range(1, p["n"] + 1)]
    return out


def _by_slot(picks) -> Dict[str, Dict[str, int]]:
    """{space: {class: how many}} of these options of _slots_of."""
    per: Dict[str, Dict[str, int]] = {}
    for v in picks:
        sid, cls = v.rsplit("|", 1)[0].split("|", 1)
        per.setdefault(sid, {})[cls] = per.get(sid, {}).get(cls, 0) + 1
    return per


def _kill_slots(gv, picks, what: str) -> List[str]:
    """In place on gv: these units eliminated, all the land units of a space in one step (5.3). The journal's
    lines, with the units lost beyond them for want of counters; what: "lost" or "eliminated"."""
    out = []
    for sid, per in _by_slot(picks).items():
        ships = [{"cls": c, "n": n} for c, n in per.items() if c.split("|")[1] == "ns"]
        gv2, extra = E.remove_units(gv, sid, [{"cls": c, "n": n} for c, n in per.items() if c.split("|")[1] != "ns"])
        if ships:                                      # 17.3: a naval unit lost goes to the Turn Track
            gv2 = E.relocate(gv2, sid, "turn_track", ships)
        gv.clear()
        gv.update(gv2)
        out += [f"{n} {mv.cls_label(c)} in {mv.place_name(sid)} {what}" for c, n in per.items()] + E.extra_lines(sid, extra)
    return out


def _slot_pick(gv, key: str, label: str, slots: list, n: int) -> dict:
    """The question of which n of these units (_slots_of) are lost; dear: the choices that cost more units
    than those because the counters cannot show the rest (5.3), in each space."""
    f, dear, at = _pick(key, label, slots, n, n), [], _by_slot([o["value"] for o in slots])
    for sid, per in at.items():
        avail = [{"cls": c, "n": k} for c, k in per.items() if c.split("|")[1] != "ns"]
        # one space without ships: all n are lost there; else any number of them
        for k in [n] if len(at) == 1 and len(avail) == len(per) else range(1, n + 1):
            dear += [dict(x, space=sid) for x in E.dear_losses(gv, sid, avail, k).get("dear") or []
                     if sum(x["lost"].values()) == k]
    return dict(f, dear=dear) if dear else f


def _auto_losses(gv, sid: str, powers, n: int, what: str) -> List[str]:
    """No choice to make (or nobody to make it): the first units in the list."""
    return _kill_slots(gv, [o["value"] for o in _slots_of(gv, sid, powers)][:n], what)


# TM-076 Famine
def famine_stacks(gv, player: str) -> list:
    """TM-076: "Count all friendly units from major powers and their minor power allies when determining
    the size of a stack": allied majors together make one stack, and the card's player loses one unit only
    from a stack with his own in it (the owner's ruling of 26 Dec 2026)."""
    out = []
    for sid in _main_spaces():
        here = E.land_at(gv, sid)
        sides: Dict[str, list] = {}
        for q, f in here.items():
            if q in E.INDEPENDENT_POWERS or not E.n_units(f["units"]):
                continue
            sides.setdefault(_side(gv, q) or q, []).append(q)
        groups: List[list] = []
        for side, powers in sides.items():
            g = next((g for g in groups if any(E.friendly(gv, a, b) for a in powers for _s, ps in g for b in ps)), None)
            if g is None:
                groups.append([(side, powers)])
            else:
                g.append((side, powers))
        for g in groups:
            powers = [q for _s, ps in g for q in ps]
            n = sum(E.n_units(here[q]["units"]) for q in powers)
            if n >= 5:
                names = [s for s, _p in g]
                out.append({"space": sid, "side": player if player in names else names[0], "powers": powers, "n": n,
                            "lose": 1 if player in names else 2, **({"sides": names} if len(names) > 1 else {})})
    return out


def _famine_begin(port, player):
    gv = port.gv()
    st = famine_stacks(gv, player)
    if not st:
        port.log("tm_event", {"nid": "TM-076", "player": player, "note": "no stack of 5 or more land units"})
        return None
    fields = []
    for i, s in enumerate(st):
        f = _slot_pick(gv, f"s{i}", f"{mv.place_name(s['space'])}, {' and '.join(PNAME.get(x, _mname(x)) for x in s.get('sides') or [s['side']])} ({s['n']} units): {s['lose']} lost",
                       _slots_of(gv, s["space"], s["powers"]), s["lose"])
        fields.append(f)
    return _form("Famine", fields) | {"data": {"stacks": st}}


def _famine_finish(port, player, p, answers):
    gv = port.gv()
    picks = [v for i in range(len(p["data"]["stacks"])) for v in _chosen(answers, _field(p, f"s{i}"))]
    gone = _kill_slots(gv, picks, "lost")
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-076", "player": player, "units": gone})
    return None


# TM-090 Ruler Falls Ill, executed as a Headline Event (10). In the Action Phase it has its own route, which
# asks the ruler before the card is played (routers/games.py).
def _ill_begin(port, player):
    if not getattr(port, "headline_now", False):
        return None
    return _form("Ruler Falls Ill", [_pick("target", "The player whose ruler falls ill",
                                          [{"value": f, "label": PNAME[f]} for f in PLAYERS if f != player])],
                 text="That ruler's administrative rating is 0 for the rest of the turn, and a -1 Card marker is placed "
                      "for the next Card Draw.")


def _ill_finish(port, player, p, answers):
    port.ruler_ill(_chosen(answers, _field(p, "target"))[0])
    return None


# TM-094 Supply Shortage
def _shortage_begin(port, player):
    gv = port.gv()
    opts = []
    if _grant(gv, port, player, "Supply Shortage", no_resource=True):     # "you may not extend your impulse with a resource"
        port.save_gv(gv)
    for sid in _main_spaces():
        here = E.land_at(gv, sid)
        sides = {}
        for q, f in here.items():
            if E.n_units(f["units"]):
                sides.setdefault("independent" if q in E.INDEPENDENT_POWERS else (_side(gv, q) or q), []).append(q)
        for side in sides:
            opts.append({"value": f"{sid}|{side}", "label": f"{mv.place_name(sid)}: {PNAME.get(side, 'the Independents' if side == 'independent' else _mname(side))}"})
    if not opts:
        return None
    return _form("Supply Shortage", [_pick("target", "Space and player", sorted(opts, key=lambda o: o["label"]))],
                 text="If you play this card as an event, you may not extend your impulse with a resource.")


def _shortage_finish(port, player, p, answers):
    gv = port.gv()
    if p["data"].get("step") == "owner":
        gone = _kill_slots(gv, _chosen(answers, _field(p, "units")), "lost")
        port.save_gv(gv)
        port.log("tm_event", {"nid": "TM-094", "player": asks(p), "units": gone})
        return None
    sid, side = _chosen(answers, _field(p, "target"))[0].split("|")
    here = E.land_at(gv, sid)
    powers = [q for q in here if (q in E.INDEPENDENT_POWERS if side == "independent" else (_side(gv, q) or q) == side)]
    n = sum(E.n_units(here[q]["units"]) for q in powers)
    lose = math.ceil(n / 2)
    slots = _slots_of(gv, sid, powers)
    classes = {o["value"].rsplit("|", 1)[0] for o in slots}
    if side not in PLAYERS or len(classes) <= 1:
        gone = _auto_losses(gv, sid, powers, lose, "lost")
        port.save_gv(gv)
        port.log("tm_event", {"nid": "TM-094", "player": player, "units": gone})
        return None
    return _form("Supply Shortage", [_slot_pick(gv, "units", f"{mv.place_name(sid)}: choose your {lose} losses", slots, lose)]) \
        | {"who": side, "data": {"step": "owner"}}


# TM-069 City State Rebels
def rebel_targets(gv, turn) -> List[str]:
    b = _board(gv, turn)
    sg = E.sieges(gv)
    out = []
    for s in _main_spaces(b):
        if not E.fortified(gv, s) or s in sg:             # a fortress built there too (2.1)
            continue
        c = b.controller(s)
        homes = set(_rebel_homes(gv, s))
        if c and c not in homes and not (c in ("castile", "aragon", "spain") and homes & {"castile", "aragon"}):
            out.append(s)
    return calm(gv, out, "independent")


def _rebel_begin(port, player):
    gv = port.gv()
    t = rebel_targets(gv, port.turn())
    if not t:
        port.log("tm_event", {"nid": "TM-069", "player": player, "note": "no fortified space held by a power other than its home power"})
        return None
    return _form("City State Rebels", [_pick("space", "The fortified space that rebels", _space_opts(t))])


REBEL_GARRISON = {"ragusa": [("independent.reg.5-1", 5)],                      # 21.8: five independent regulars
                  "milan": [("independent.reg.5-1", 5), ("independent.reg.2-1", 2), ("independent.reg.2-1", 1)]}   # eight


def _rebel_homes(gv, sid: str) -> List[str]:
    """The home powers the space has now, for the player to give it to: not Naples after Ferrante's death,
    nor the independents before it (21.7); not Catalonia or the Beltranejos once they surrender (22.1);
    Algiers independent before its Regency and North African from then on (20.2). The Nasrid homes stay
    in the list: after the surrender the Moriscos rebel there (20.1)."""
    sp = de._tm_board_def()["spaces"][sid]
    gone = {"naples" if gv.get("naples_dissolved") else "independent" if sp.get("home") == "naples" else None,
            "catalonia" if gv.get("catalans_surrender") else None, "beltranejos" if gv.get("beltranejos_surrender") else None}
    if sid == "algiers":
        gone.add("independent" if gv.get("algiers_regency") else "north_africa")
    return [h for h in (sp.get("home"), sp.get("home2")) if h and h not in gone] or ["independent"]


def _rebel_regular(home: str) -> dict:
    cat = de._tm_board_def()["catalog"]
    if f"{home}.inf.1" in cat:
        return {"ctype": f"{home}.inf.1", "v": 1, "face": "R"}
    ct = next((k for k, v in cat.items() if v.get("power") == home and v.get("unit") == "reg"
               and any(f.get("v") == 1 for f in v.get("faces") or [])), "independent.reg.2-1")
    return {"ctype": ct, "v": 1}


def _rebel_settle(port, gv, player, sid: str, home: str, rep: dict):
    """_rebel_place and the journal; first asked, when both Morisco regulars stand elsewhere, which of them
    goes ("displace one of them and place it there", 20.1): the Muslim player says, whoever plays the card
    (the owner's ruling of 27 Dec 2026)."""
    at = sorted({m.get("space") for m in _ms(gv) if m.get("kind") == "unit" and m.get("ctype") == MORISCO_REG})
    if home == "nasrid" and gv.get("nasrids_surrender") and sid not in REBEL_GARRISON and len(at) > 1:
        port.save_gv(gv)
        if rep.get("captured"):
            port.log("tm_event", rep)
        return _form("City State Rebels", [_pick("from", f"The Morisco regular that goes to {mv.place_name(sid)} leaves (there are only two)",
                                                 _space_opts(at))]) | {"who": "muslim", "data": {"step": "morisco", "space": sid}}
    _rebel_place(gv, sid, home, rep)
    port.save_gv(gv)
    port.log("tm_event", rep)
    return None


def _rebel_place(gv, sid: str, home: str, rep: dict, frm: Optional[str] = None) -> None:
    """Control and the regular(s) for the home power chosen (21.8 Ragusa and Milan; 20.1 after the
    Nasrid surrender a Morisco regular, as the Morisco Uprising rules say City State Rebels places; frm:
    where the one that moves stands, when both are on the map)."""
    if sid in REBEL_GARRISON:
        de._tm_set_control(gv["tm_markers"], de._tm_board_def(), sid, home)
        for ct, v in REBEL_GARRISON[sid]:
            _ms(gv).append({"kind": "unit", "space": sid, "ctype": ct, "v": v})
        n = sum(v for _, v in REBEL_GARRISON[sid])
        rep["units"].append(f"{n} independent regulars in {mv.place_name(sid)} (21.8)")
    elif home == "nasrid" and gv.get("nasrids_surrender"):
        on = [m for m in _ms(gv) if m.get("kind") == "unit" and m.get("ctype") == MORISCO_REG]
        if len(on) >= 2:
            m = next((x for x in on if x.get("space") == frm), on[0])
            _ms(gv).remove(m)
            rep["note"] = f"the Morisco regular in {mv.place_name(m.get('space'))} moves there (only two)"
        _ms(gv).append({"kind": "unit", "space": sid, "ctype": MORISCO_REG, "v": 1})
        _morisco_control(gv, sid)
        rep["units"].append(f"a Morisco regular in {mv.place_name(sid)} (20.1)")
    else:
        de._tm_set_control(gv["tm_markers"], de._tm_board_def(), sid, home)
        _ms(gv).append(dict(_rebel_regular(home), kind="unit", space=sid))
        rep["units"].append(f"a {_mname(home)} regular in {mv.place_name(sid)}")
    rep["control"] = [mv.place_name(sid)]


def _rebel_after(port, player, sid: str):
    """No units left: leaders captured or to the Turn Track; control to a home power (the player's
    choice when the space has two) with its regular(s)."""
    gv = port.gv()
    rep = {"nid": "TM-069", "player": player, "units": []}
    if E.land_at(gv, sid) and any(E.n_units(f["units"]) for f in E.land_at(gv, sid).values()):
        return None
    if any(m.get("kind") == "unit" and m.get("space") == sid for m in _ms(gv)):
        return None                                    # naval units remain
    leaders = [m for m in _ms(gv) if m.get("kind") == "leader" and m.get("space") == sid]
    army = [m["id"] for m in leaders if not (de._tm_board_def()["leaders"].get(m["id"]) or {}).get("naval")]
    for m in leaders:
        if m["id"] not in army:
            m["space"] = "turn_track"
    if army:
        gv = E.capture(gv, army, player)
        rep["captured"] = {"leader": ", ".join((de._tm_board_def()["leaders"].get(i) or {}).get("name", i) for i in army), "from": mv.place_name(sid)}
    homes = _rebel_homes(gv, sid)               # the old marker stays until then: 20.1 reads it (a normal Spanish one)
    if len(homes) > 1:
        port.save_gv(gv)
        if rep.get("captured"):
            port.log("tm_event", rep)
        return _form("City State Rebels", [_pick("home", f"{mv.place_name(sid)} goes to", [{"value": h, "label": _mname(h)} for h in homes])]) \
            | {"data": {"step": "home", "space": sid}}
    return _rebel_settle(port, gv, player, sid, homes[0], rep)


def _rebel_finish(port, player, p, answers):
    gv = port.gv()
    if p["data"].get("step") == "home":
        return _rebel_settle(port, gv, player, p["data"]["space"], _chosen(answers, _field(p, "home"))[0],
                             {"nid": "TM-069", "player": player, "units": []})
    if p["data"].get("step") == "morisco":
        rep = {"nid": "TM-069", "player": player, "units": []}
        _rebel_place(gv, p["data"]["space"], "nasrid", rep, _chosen(answers, _field(p, "from"))[0])
        port.save_gv(gv)
        port.log("tm_event", rep)
        return None
    if p["data"].get("step") == "owner":
        sid = p["data"]["space"]
        gone = _kill_slots(gv, _chosen(answers, _field(p, "units")), "lost")
        port.save_gv(gv)
        port.log("tm_event", {"nid": "TM-069", "player": asks(p), "units": gone})
        return _rebel_after(port, player, sid)
    sid = _chosen(answers, _field(p, "space"))[0]
    b = _board(gv, port.turn())
    owner = b.player_of(b.controller(sid)) or _side(gv, b.controller(sid))
    here = {E._power(m) for m in _ms(gv) if m.get("kind") == "unit" and m.get("space") == sid} - {None}
    powers = sorted(q for q in here if (_side(gv, q) or q) == owner)
    dice = port.roll(6, f"TM-069 City State Rebels: {mv.place_name(sid)}")
    hits = sum(1 for d in dice if d >= 5)
    slots = _slots_of(gv, sid, powers, naval=True)
    hits = min(hits, len(slots))
    port.log("tm_event", {"nid": "TM-069", "player": player, "dice": dice, "note": f"{hits} hit{'s' if hits != 1 else ''} on {mv.place_name(sid)}"})
    if hits and owner in PLAYERS and len({o['value'].rsplit('|', 1)[0] for o in slots}) > 1 and hits < len(slots):
        return _form("City State Rebels", [_slot_pick(gv, "units", f"{mv.place_name(sid)}: choose {hits} losses (land units or squadrons)", slots, hits)]) \
            | {"who": owner, "data": {"step": "owner", "space": sid}}
    if hits:
        gone = _kill_slots(gv, [o["value"] for o in slots][:hits], "lost")
        port.save_gv(gv)
        port.log("tm_event", {"nid": "TM-069", "player": owner, "units": gone})
    return _rebel_after(port, player, sid)


# TM-125 Morisco Uprising (partial)
MORISCO_REG = "morisco.reg.1"
MORISCO_UP = "moriscos_up"


def _nasrid_origin(sp: dict) -> bool:
    return "nasrid" in (sp.get("home"), sp.get("home2"))


def _morisco_spaces(gv, turn, keys=True) -> List[str]:
    """Unoccupied spaces printed in the Nasrid colour that Spain controls (20.1 b, c)."""
    b = _board(gv, turn)
    d = de._tm_board_def()["spaces"]
    busy = {m.get("space") for m in _ms(gv) if m.get("kind") in ("unit", "leader")}
    return [s for s, x in d.items() if _nasrid_origin(x) and b.player_of(b.controller(s)) == "spain" and s not in busy
            and (keys or x.get("type") != "key")]


def _morisco_begin(port, player):
    gv = port.gv()
    cp_draw = getattr(port, "draw_cp_resource", None)
    got = int(bool(cp_draw("muslim", "caravan"))) if cp_draw else _draw(port, "muslim", "caravan")
    port.log("tm_event", {"nid": "TM-125", "player": player, "resources": got,
                          **({} if cp_draw else {"note": "if the caravan resource awards no CP, put it back and draw again by hand"})})
    reg = calm(gv, _morisco_spaces(gv, port.turn()), "morisco")
    up = _morisco_spaces(gv, port.turn(), keys=False)
    if not reg and not up:
        return None
    fields = []
    if reg:
        fields.append(_pick("reg", "Two Morisco regulars in (one or two spaces; a key is a Nasrid home space again at once)",
                            _space_opts(reg), 1, min(2, len(reg))))
    if up:
        fields.append(_pick("up", "Up to two Morisco Uprising markers in (non-key spaces, not where the regulars go)",
                            _space_opts(up), 0, min(2, len(up))))
        at = sorted({m.get("space") for m in _ms(gv) if m.get("kind") == "piece" and m.get("type") == MORISCO_UP})
        if len(at) > 1:                                       # 20.1 c: "or move from another space"
            fields.append(_pick("from", "Both markers are on the map: if you place only one, the one that moves is in", _space_opts(at)))
    return _form("Morisco Uprising", fields,
                 text="Each space becomes Nasrid. A Morisco Uprising marker acts as Unrest for every power but the Nasrid (20.1).") \
        | {"who": "muslim"}


def _morisco_control(gv, sid: str) -> None:
    """20.1: the Nasrid takes the space; a key (and a space of another home power) by its own marker, a
    Nasrid non-key home space by a Nasrid control marker (not a home space until the Winter)."""
    d = de._tm_board_def()
    sp = d["spaces"][sid]
    if sp.get("home") == "nasrid" and sp.get("type") != "key":
        _ms(gv)[:] = [m for m in _ms(gv) if not (m.get("kind") == "control" and m.get("space") == sid)]
        _ms(gv).append({"kind": "control", "space": sid, "power": "nasrid",
                        "shape": de._TM_SHAPE.get(sp.get("type")) or "hex", "lost": True})
    else:
        de._tm_set_control(_ms(gv), d, sid, "nasrid")


def _morisco_finish(port, player, p, answers):
    gv = port.gv()
    keys = {f["key"] for f in p["form"]["fields"]}
    reg = _chosen(answers, _field(p, "reg")) if "reg" in keys else []
    up = _chosen(answers, _field(p, "up")) if "up" in keys else []
    frm = _chosen(answers, _field(p, "from"))[0] if "from" in keys and len(up) == 1 else None
    if set(reg) & set(up):
        raise Refused("A Morisco Uprising marker goes to an unoccupied space, not where a Morisco regular goes")
    slots = (reg * 2)[:2] if len(reg) == 1 else reg              # one space takes both regulars
    # only two of each: the ones on the map move (20.1 b, c)
    moved = []
    for kind, test, n in (("unit", lambda m: m.get("ctype") == MORISCO_REG, len(slots)),
                          ("piece", lambda m: m.get("type") == MORISCO_UP, len(up))):
        on = sorted((m for m in _ms(gv) if m.get("kind") == kind and test(m)), key=lambda m: m.get("space") != frm)
        for m in on[:max(0, len(on) + n - 2)]:
            moved.append(mv.place_name(m.get("space")))
            _ms(gv).remove(m)
    for s in slots:
        _ms(gv).append({"kind": "unit", "space": s, "ctype": MORISCO_REG, "v": 1})
    for s in up:
        _ms(gv).append({"kind": "piece", "type": MORISCO_UP, "space": s})
    for s in sorted(set(slots) | set(up)):
        _morisco_control(gv, s)
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-125", "player": "muslim",
                          "units": [f"a Morisco regular in {mv.place_name(s)}" for s in slots]
                          + [f"a Morisco Uprising marker in {mv.place_name(s)}" for s in up],
                          "control": [mv.place_name(s) for s in sorted(set(slots) | set(up))],
                          **({"note": "moved from " + ", ".join(moved)} if moved else {})})
    return None


# 22.1 the Nasrid surrender: the Muslim's evacuation (up to four regulars or cavalry, and
# Boabdil, to a North African home key; the other Nasrid units leave the game) and, when
# Malaga or Almeria was still Nasrid, the Morisco Uprising (20.1 a, b, c) with one Morisco
# regular at least in the key still held. Asked as a form: with an uprising, inside the Victory
# Phase, whose record and winner wait for it (22.1 "immediately"); else after the next deal;
# until it is answered nobody else goes on (surrender_hold). A game in the middle of an evacuation begun
# before this form keeps the notice on the Muslim's board (tm_nasrid_evacuation without "form").
SURRENDER = "TM-001/surrender"
SURRENDER_TITLE = "The Nasrid Kingdom surrenders"


def surrender_due(port) -> Optional[dict]:
    if not ((port.gv().get("tm_nasrid_evacuation") or {}).get("form")):
        return None
    if surrender_hold(port.gv()):                      # asked already, or in the queue: once only
        return pending(port.gv())
    return on_play(port, SURRENDER, SURRENDER_TITLE, "muslim")


def surrender_by_hand(gv, taken: list) -> None:
    """The form of the surrender among the events taken off the panel or the queue: resolved by hand, its
    evacuation is not asked again after the next deal (22.1: it happens once)."""
    if SURRENDER in [(q or {}).get("nid") for q in taken]:
        gv.pop("tm_nasrid_evacuation", None)


def surrender_hold(gv) -> Optional[str]:
    """Why the others wait, while the Muslim's answer to the surrender is due."""
    if SURRENDER not in [(q or {}).get("nid") for q in [pending(gv)] + list((gv or {}).get("tm_event_queue") or [])]:
        return None
    return "The Nasrid Kingdom has surrendered (22.1): first the Muslim player answers its form on the map"


def _surrender_units(gv) -> list:
    """The Nasrid regulars and cavalry on the map, one option per unit."""
    return [o for s in sorted(de._tm_board_def()["spaces"]) for o in _slots_of(gv, s, ["nasrid"])
            if o["value"].split("|")[2:4] in (["inf", "R"], ["cav", ""])]


def _surrender_begin(port, player):
    gv = port.gv()
    if not gv.get("tm_nasrid_evacuation"):          # answered already (queued twice before 26 Dec 2026)
        return None
    b = _board(gv, port.turn())
    keys = de.tm_na_home_keys(b)
    held = list((gv.get("tm_nasrid_evacuation") or {}).get("morisco_keys") or [])
    if not keys:                    # nowhere to go: the units leave the game, the uprising is still to come
        port.log("tm_event", {"nid": SURRENDER, "player": player, "note": "no friendly North African home key: no Nasrid unit goes (22.1)"})
        _evacuate(port, None, [])
        return _surrender_moriscos(port, player, held)
    units = _surrender_units(gv)
    fields = [_pick("key", "The North African home key they go to (Boabdil too, unless he is a captive)", _space_opts(keys))]
    if units:
        fields.append(_pick("units", "The Nasrid regulars or cavalry that go there (one box per unit)", units, 0, min(4, len(units))))
    return _form(SURRENDER_TITLE, fields, "22.1: every other Nasrid unit leaves the game.") \
        | {"data": {"step": "evacuation", "held": held}}


def _surrender_finish(port, player, p, answers):
    if p["data"].get("step") == "moriscos":
        reg = _chosen(answers, _field(p, "reg"))
        held = p["data"].get("held") or []
        if not set(reg) & set(held):
            raise Refused(f"One Morisco regular at least goes to {' or '.join(mv.place_name(k) for k in held)}, "
                          "still held by the Nasrids (22.1)")
        _morisco_finish(port, player, p, answers)
        rest = getattr(port, "nasrid_uprising_over", None)
        if rest:                                     # the Alhambra and the hand-over, on the map the uprising left
            rest()
        return None
    key = _chosen(answers, _field(p, "key"))[0]
    picks = _chosen(answers, _field(p, "units")) if any(f["key"] == "units" for f in p["form"]["fields"]) else []
    _evacuate(port, key, picks)
    return _surrender_moriscos(port, player, p["data"].get("held") or [])


def _evacuate(port, key: Optional[str], picks: list) -> None:
    """The Nasrid units chosen, and Boabdil, to the key; the others leave the game (22.1)."""
    gv = port.gv()
    if set(picks) - {o["value"] for o in _surrender_units(gv)}:
        raise Refused("The map has changed: choose again")
    per: Dict[tuple, int] = {}
    for v in picks:
        sid, rest = v.split("|", 1)
        c = (sid, rest.rsplit("|", 1)[0])
        per[c] = per.get(c, 0) + 1
    # the units that go leave the map first, then every other Nasrid unit leaves the game
    away = {}
    try:
        for (sid, cls), n in sorted(per.items()):
            gv = E.relocate(gv, sid, "tm_evacuation", [{"cls": cls, "n": n}])
            away[cls] = away.get(cls, 0) + n
        gone = [m for m in _ms(gv) if m.get("kind") == "unit" and E._power(m) == "nasrid" and m.get("space") != "tm_evacuation"]
        gv["tm_markers"] = [m for m in _ms(gv) if m not in gone]
        for cls, n in sorted(away.items()):
            gv = E.relocate(gv, "tm_evacuation", key, [{"cls": cls, "n": n}])
    except E.Refused as e:
        raise Refused(str(e))
    boab = next((m for m in _ms(gv) if m.get("kind") == "leader" and m.get("id") == "boabdil"), None)
    captive = str((boab or {}).get("space") or "").startswith("dungeon.")
    if key and boab is None:
        _ms(gv).append({"kind": "leader", "id": "boabdil", "space": key})
    elif key and not captive:
        boab["space"] = key
    gv.pop("tm_nasrid_evacuation", None)
    port.save_gv(gv)
    port.log("tm_nasrid_evacuation_done", {"key": mv.place_name(key) if key else None, "kept": len(picks),
                                           "removed": sum(int(m.get("v") or 1) for m in gone), "boabdil": bool(key) and not captive})


def _surrender_moriscos(port, player, held: list) -> Optional[dict]:
    """The Morisco Uprising of a surrender with a Nasrid key still held (22.1, third bullet), or None."""
    if not held:
        return None
    form = _morisco_begin(port, player) or _form("Morisco Uprising", [])
    fields = [f for f in form["fields"] if f["key"] in ("up", "from")]
    reg = _space_opts(set(held) | set(_morisco_spaces(port.gv(), port.turn())))
    names = " or ".join(mv.place_name(k) for k in held)
    fields.insert(0, _pick("reg", f"Two Morisco regulars in (one or two spaces, {names} at least)", reg, 1, min(2, len(reg))))
    return dict(form, title="Morisco Uprising", fields=fields, who="muslim", data={"step": "moriscos"})


# TM-034 Death of Ferrante of Naples (21.7)
NAPLES_SPAIN = ("seminara", "taranto", "atella")
NAPLES_FRANCE = ("l_aquila", "gaeta", "pescara")


def _ferrante(port, player):
    """21.7 Case One: North Africa or Portugal holding Naples may refuse the war (then Case Three)."""
    gv = port.gv()
    b = _board(gv, port.turn())
    holder = b.player_of(b.controller("naples"))
    if holder in ("muslim", "portugal"):
        return _form("Death of Ferrante of Naples", [_pick("war", "Go to war with Spain and France to keep Naples?",
                                                           [{"value": "yes", "label": "Yes: war, and two regulars in Naples"},
                                                            {"value": "no", "label": "No: leave Naples (its units displaced, no control marker)"}])],
                     text="You hold the city of Naples (21.7, Case One).") | {"who": holder}
    return _ferrante_apply(port, player)


def _ferrante_finish(port, player, p, answers):
    return _ferrante_apply(port, player, refuse=_chosen(answers, _field(p, "war"))[0] == "no")


def _ferrante_apply(port, player, refuse: bool = False):
    gv = port.gv()
    d = de._tm_board_def()
    rep = {"nid": "TM-034", "player": player, "units": [], "control": []}
    b = _board(gv, port.turn())
    naples_ctrl = b.controller("naples")
    otranto_ctrl = b.controller("otranto")
    # the minor is gone: its influence, its units, its control
    raw = dict(gv.get("tm_minors") or {}) if isinstance(gv.get("tm_minors"), dict) else {}
    raw["naples"] = {"infl": {q: 0 for q in PLAYERS}, "init": {q: 0 for q in PLAYERS}, "resolved": True, "control": None, "dissolved": True}
    gv["tm_minors"] = raw
    gv["naples_dissolved"] = True
    gone = [m for m in _ms(gv) if m.get("kind") == "unit" and (d["catalog"].get(m.get("ctype")) or {}).get("power") == "naples"]
    _ms(gv)[:] = [m for m in _ms(gv) if m not in gone]
    rep["units"].append(f"{sum(int(m.get('v') or 1) for m in gone)} Neapolitan units removed")
    others = [s for s, x in d["spaces"].items() if x.get("home") == "naples" and s not in ("naples", "otranto")]
    # 21.7: the markers come off first, so that no displaced unit counts on a space of the kingdom
    _ms(gv)[:] = [m for m in _ms(gv) if not (m.get("kind") == "control" and m.get("space") in others)]
    for s in others:
        foreign = sorted({E._power(m) for m in _ms(gv) if m.get("space") == s and m.get("kind") in ("unit", "leader")}
                         - {"naples", "independent", None})                # the squadrons in port too
        rep["units"] += ["displaced: " + x for x in displace(gv, port.turn(), s, foreign)]
    # the cases, by who held the city of Naples
    holder = b.player_of(naples_ctrl)
    if holder and refuse:                                # they leave Naples: Case Three
        theirs = sorted({E._power(m) for m in _ms(gv) if m.get("space") == "naples" and m.get("kind") in ("unit", "leader")
                         and E.player_of(E._power(m)) == holder})          # "move all their units from Naples"
        rep["units"] += ["displaced: " + x for x in displace(gv, port.turn(), "naples", theirs)]
        _ms(gv)[:] = [m for m in _ms(gv) if not (m.get("kind") == "control" and m.get("space") == "naples")]
        rep["note"] = f"{PNAME[holder]} refuses the war and leaves Naples"
        holder, naples_ctrl = None, None
    if holder:
        pw = "aragon" if holder == "spain" else naples_ctrl           # one Spain on the map: its regulars here are Aragon's
        for _ in range(2):
            _ms(gv).append(unit_marker(pw, "reg", "naples"))
        for enemy in ("spain", "france"):
            if E.player_of(pw) != enemy and DIP.relation(gv, MN.MAIN_POWER[holder] if holder != "spain" else "spain", enemy) != "war":
                DIP._set_relation(gv, MN.MAIN_POWER[holder] if holder != "spain" else "spain", enemy, "war")
                rep["units"] += ["displaced: " + x for x in separate_at_war(
                    gv, port.turn(), MN.MAIN_POWER[holder] if holder != "spain" else "spain", enemy)]
        rep["units"].append(f"2 regulars of {PNAME[holder]} in Naples (at war with Spain and France)")
    elif naples_ctrl == "papacy":
        for _ in range(2):
            _ms(gv).append({"kind": "unit", "space": "naples", "ctype": "papacy.reg.2-1", "v": 1})
        rep["units"].append("2 Papal regulars in Naples")
    else:
        for _ in range(2):
            _ms(gv).append({"kind": "unit", "space": "naples", "ctype": "independent.reg.2-1", "v": 1})
        rep["units"].append("2 Independents in Naples")
        if otranto_ctrl in (None, "naples", "independent"):          # "if no power controls Otranto": the Papacy is one
            for _ in range(2):
                _ms(gv).append({"kind": "unit", "space": "otranto", "ctype": "independent.reg.2-1", "v": 1})
            rep["units"].append("2 Independents in Otranto")
    # Spain and France divide the kingdom and go to war
    for s in NAPLES_SPAIN:
        de._tm_set_control(gv["tm_markers"], d, s, "aragon")
        rep["control"].append(f"{mv.place_name(s)} (Spain)")
    for s in NAPLES_FRANCE:
        de._tm_set_control(gv["tm_markers"], d, s, "france")
        rep["control"].append(f"{mv.place_name(s)} (France)")
    if DIP.relation(gv, "spain", "france") != "war":
        DIP._set_relation(gv, "spain", "france", "war")
        rep["war"] = "Spain and France now at war"
        rep["units"] += ["displaced: " + x for x in separate_at_war(gv, port.turn(), "spain", "france")]
    for s in ("l_aquila", "gaeta"):
        for _ in range(2):
            _ms(gv).append(unit_marker("france", "reg", s))
    for _ in range(4):
        _ms(gv).append(unit_marker("aragon", "reg", "atella"))
    rep["units"].append("2 French regulars in L'Aquila and in Gaeta, 4 Aragonese regulars in Atella")
    port.save_gv(gv)
    port.log("tm_event", rep)
    rem = getattr(port, "remove_card", None)
    if rem:
        rem("TM-118", "ferrante")                         # the Treaty of Barcelona leaves the game
    return None


HANDLERS.update({
    "TM-076": H(_famine_begin, _famine_finish),
    "TM-090": H(_ill_begin, _ill_finish),
    "TM-094": H(_shortage_begin, _shortage_finish),
    "TM-069": H(_rebel_begin, _rebel_finish),
    "TM-125": H(_morisco_begin, _morisco_finish),
    SURRENDER: H(_surrender_begin, _surrender_finish, cp=None),
    "TM-034": H(_ferrante, _ferrante_finish),
})
REGISTRY.update({
    "TM-076": _e("auto", "Every stack of 5 or more land units (allied minors and allied major powers together) loses 2, or 1 with units of the player in it; the player picks the units."),
    "TM-094": _e("auto", "The space and player chosen lose half their land units (rounded up); the owner picks them (independents: at once)."),
    "TM-069": _e("auto", "The 6 dice (5-6 hit), the owner's losses and, if none remain, the leaders captured or to the Turn Track, "
                         "the space to a home power (the player's choice when it has two) with its regular; Ragusa and Milan with "
                         "5 and 8 independent regulars (21.8); after the Nasrid surrender a Morisco regular (20.1)."),
    "TM-125": _e("partial", "The caravan resource and, in the spaces the Muslim chooses, the Morisco Uprising markers and regulars.",
                 "Redrawing a caravan resource that awards no CP; the Morisco Uprising rules (20.1)."),
    "TM-034": _e("partial", "21.7: Naples dissolved (influence, units, control; its spaces independent), the case by Naples' holder, "
                            "the division between Spain and France with their war and units, the Treaty of Barcelona out of the game.",
                 "Displacing the non-Neapolitan units; North Africa or Portugal refusing the war."),
})
FORCED_EVENTS = set(POPE_CARDS) | {"TM-034"}


# ── batch 7: trade, Seed of an Empire, reinforcements by CP ─────────────────

from . import resources as RES


def _trade_roll(port, roller: str, table: str, mods: list) -> dict:
    """One roll on a trade table (18.8): the resources won go to the roller's Player Card."""
    dice = port.roll(2, f"TM trade roll ({table}) by an event")
    total = sum(dice) + sum(n for _, n in mods)
    won = RES.trade_gain(table, total)
    return {"roller": roller, "table": table, "dice": dice, "mods": mods, "total": total, "won": won,
            "resources": _draw(port, roller, "naval", won) if won else 0}


def _med_mods(gv, turn, player: str) -> list:
    b = _board(gv, turn)
    return [[f"{mv.place_name(s)} held", n] for s, n in (("genoa", 1), ("florence", 1), ("venice", 2)) if b.benefits(player, s)]


# TM-021 Mediterranean Trade Control
def _medtrade(port, player):
    gv = port.gv()
    t = port.turn()
    b = _board(gv, t)
    ally = MN.ally_power("genoa", gv, _mstate(gv, "genoa"))
    rep = {"nid": "TM-021", "player": player}
    # two conditions, each on its own (the owner's ruling of 28 Dec 2026): both roll when Spain holds an inactive Genoa
    rolls = [_trade_roll(port, p, "france_med", _med_mods(gv, t, p))
             for p, yes in (("spain", E.player_of(ally) == "spain" or b.benefits("spain", "genoa")), ("portugal", not ally)) if yes]
    if rolls:
        rep["trade"] = rolls[0]
        if rolls[1:]:
            rep["trade2"] = rolls[1]
    else:
        rep["note"] = "Genoa is allied to neither Spain nor inactive: nobody rolls"
    if player in ("muslim", "france"):
        other = "france" if player == "muslim" else "muslim"
        rep["resources"] = _draw(port, player, "naval")
        rep["stolen"] = [{"from": other, "to": player, "ok": _steal(port, other, player)}]
    port.log("tm_event", rep)
    return None


# TM-029 Trade Rivalry with England
def _rivalry(port, player):
    from types import SimpleNamespace
    gv = port.gv()
    rep = {"nid": "TM-029", "player": player}
    b = de._TmBoard(SimpleNamespace(game_variables=gv), port.turn())
    if any(m.get("kind") == "mesta" for m in b.markers):
        loc = de._tm_mesta_ports(b)
        rep["trade"] = _trade_roll(port, "spain", "mesta", [[f"LoC to {mv.place_name(p)}", 1] for p in loc["ports"]])
    else:
        rep["note"] = "no Mesta marker on the map: no roll"
    if player in ("portugal", "france"):
        other = "france" if player == "portugal" else "portugal"
        rep["resources"] = _draw(port, player, "naval")
        rep["stolen"] = [{"from": other, "to": player, "ok": _steal(port, other, player)}]
    port.log("tm_event", rep)
    return None


# Placement with a CP budget (Unexpected Reinforcements, North African Aid)
COST = {"reg": 2, "mil": 1, "cav": 3, "art": 3, "ns": 2, "cor": 1, "nao": 2}
KIND["nao"] = "Nao"


def _cost(kind: str, power: Optional[str] = None) -> int:
    """17.2: cavalry costs "the Nasrid power (not the North African Alliance)" 2 CP."""
    return 2 if kind == "cav" and power == "nasrid" else COST[kind]


def _power_for(player: str, sid: str, gv=None) -> str:
    home = (de._tm_board_def()["spaces"].get(sid) or {}).get("home")
    if player == "spain":
        return "aragon" if home in ("aragon", "catalonia") else "castile"
    if player == "muslim":
        # 22.1: "no more Nasrid units can be recruited" after the surrender
        return "nasrid" if home == "nasrid" and not (gv or {}).get("nasrids_surrender") else "north_africa"
    return MN.MAIN_POWER[player]


def _naval_power(player: str) -> str:
    return {"spain": "spain", "muslim": "north_africa"}.get(player, MN.MAIN_POWER[player])


# 16.1: "On Turns 1 and 2, only Portugal can possess Naos" (Franck, 14 Dec 2026: Seed of an Empire gave Castile one)
NAO_EARLY = "On Turns 1 and 2 only Portugal may have Naos (16.1)"


def _nao_ok(port, player: str) -> bool:
    return player == "portugal" or (port.turn() or 1) >= 3


def _builder(player: str, kind: str, sid: str, fixed_power: Optional[str] = None, gv=None) -> str:
    """The power a unit bought with an event's CP belongs to."""
    return fixed_power or (_naval_power(player) if kind in SHIPS else _power_for(player, sid, gv))


SHIPS = ("ns", "cor")


def _may_build(gv, player: str, kind: str, sid: str, fixed_power: Optional[str] = None) -> bool:
    """A squadron or corsair (the Muslim's only, 17.3) in a port that is not under siege ("land units
    (only)", TM-096); siege artillery for the powers that have it (17: Aragon and France), any of the
    player's that may have a unit there (Aragon's in Seville; the owner's ruling of 27 Dec 2026)."""
    if kind in SHIPS:
        return is_port(sid) and _besieged_units(gv, sid, player) is None and (kind == "ns" or player == "muslim")
    return kind != "art" or any(_has_artillery(q) for q in ([fixed_power] if fixed_power else _unit_powers(gv, player, kind, sid)))


def _has_artillery(power: str) -> bool:
    return f"{power}.art.2-1" in de._tm_board_def()["catalog"]


def _not_overrun(gv, spaces, player: str, power=None) -> List[str]:
    """17.2: nothing is built in a space occupied by enemy units; one under siege is not occupied.
    power: whose units, or several, when it is not the one of the space (_power_for)."""
    from .actions import _enemy_in
    return [s for s in spaces if s in E.sieges(gv) or not _enemy_in(gv, s, player, power or _power_for(player, s, gv))]


def _budget_fields(gv, player: str, spaces: List[str], kinds: List[str], n: int, fixed_power: Optional[str] = None) -> list:
    fields = []
    for i in range(n):
        opts = []
        for k in kinds:
            if k == "nao":
                opts.append({"value": "nao|built_naos", "label": f"Nao in the Built Naos box ({COST[k]} CP)"})
                continue
            opts += [{"value": f"{k}|{s}", "label": f"{KIND[k]} in {mv.place_name(s)} ({_cost(k, _builder(player, k, s, fixed_power, gv))} CP)"}
                     for s in spaces if _may_build(gv, player, k, s, fixed_power)]
        fields.append(_pick(f"u{i}", f"Unit {i + 1}", opts, 0, 1))
    return fields


def _unit_powers(gv, player: str, kind: str, sid: str) -> List[str]:
    """The powers of the player this unit may belong to there, CASTLE's usual one first (the owner's ruling
    of 26 Dec 2026: with two that could, the player chooses): Castile or Aragon; North Africa or the Nasrids
    (until their surrender; their ships only in a home port of theirs); in a home space of theirs, Portugal
    or the Beltranejos, France or the Catalans (until each surrenders)."""
    first = _builder(player, kind, sid, None, gv)
    pair = {"spain": ("castile", "aragon"), "muslim": ("north_africa", "nasrid"),
            "portugal": ("portugal", "beltranejos"), "france": ("france", "catalonia")}.get(player, ())
    if first not in pair or (kind in SHIPS and player != "muslim"):
        return [first]
    out = [first]
    gone = {"nasrid": "nasrids_surrender", "beltranejos": "beltranejos_surrender", "catalonia": "catalans_surrender"}
    for q in pair:
        if q == first or gv.get(gone.get(q)):
            continue
        if q in ("beltranejos", "catalonia") and q not in de._tm_homes(sid, gv):
            continue
        if kind in SHIPS and q == "nasrid" and "nasrid" not in de._tm_homes(sid, gv):
            continue
        if unit_marker(q, kind, sid)["ctype"] in de._tm_board_def()["catalog"] and calm(gv, [sid], q) \
                and (kind in SHIPS or E.barred(gv, q, sid) in (None, E.CASTILE_ONLY)):     # 21.8 bars moving there, not building
            out.append(q)
    return [q for q in out if _has_artillery(q)] if kind == "art" else out


def _budget_picks(p: dict, answers: dict) -> List[str]:
    return [v for i in range(len([f for f in p["form"]["fields"] if f["key"].startswith("u")])) for v in _chosen(answers, _field(p, f"u{i}"))]


def _budget_two_powers(port, gv, player: str, p: dict, answers: dict, budget: int, title: str):
    """(units placed, None), or (None, the second form) when some of the units may be of either of the
    player's two powers. The units are checked first, with the cheapest powers."""
    import copy
    if (p.get("data") or {}).get("step") == "powers":
        picks = [f"{v}|{_chosen(answers, _field(p, f'q{i}'))[0]}" if ways else v for i, (v, ways) in enumerate(p["data"]["picks"])]
        return _budget_place(port, gv, player, p, answers, budget, picks=picks), None
    rows = []
    for v in _budget_picks(p, answers):
        k, s = v.split("|")
        ways = [] if k == "nao" else _unit_powers(gv, player, k, s)
        if len(ways) == 1 and ways[0] != _builder(player, k, s, None, gv):
            v = f"{v}|{ways[0]}"                    # the only power that has it there (artillery): nothing to ask
        rows.append([v, ways if len(ways) > 1 else []])
    if not any(w for _v, w in rows):
        return _budget_place(port, gv, player, p, answers, budget, picks=[v for v, _w in rows]), None
    cheap = [f"{v}|{min(w, key=lambda q: _cost(v.split('|')[0], q))}" if w else v for v, w in rows]
    _budget_place(port, copy.deepcopy(gv), player, p, answers, budget, picks=cheap)
    fields = []
    for i, (v, ways) in enumerate(rows):
        if ways:
            k, s = v.split("|")
            fields.append(_pick(f"q{i}", f"{KIND[k]} in {mv.place_name(s)}: of which power",
                                [{"value": q, "label": f"{mv.power_name(q)} ({_cost(k, q)} CP)"} for q in ways]))
    return None, _form(title, fields, text=f"{budget} CP at most in all.") | {
        "who": asks(p), "data": {"step": "powers", "picks": rows}}


def _budget_place(port, gv, player: str, p: dict, answers: dict, budget: int, fixed_power: Optional[str] = None,
                  picks: Optional[List[str]] = None) -> List[str]:
    """picks: "kind|space", or "kind|space|power" when the player said which of his powers."""
    picks = _budget_picks(p, answers) if picks is None else picks
    whose = [v.split("|")[2] if v.count("|") == 2 else fixed_power for v in picks]
    picks = ["|".join(v.split("|")[:2]) for v in picks]
    cost = sum(_cost(k, None if k == "nao" else _builder(player, k, s, w, gv)) for (k, s), w in zip((v.split("|") for v in picks), whose))
    if cost > budget:
        raise Refused(f"Those units cost {cost} CP: {budget} at most")
    out = []
    if any(v.split("|")[0] == "nao" for v in picks) and not _nao_ok(port, player):
        raise Refused(NAO_EARLY)
    for v, fixed_power in zip(picks, whose):
        k, s = v.split("|")
        if k == "nao":
            ids = _free_naos(gv, player if player != "muslim" else "north_africa", 1)
            if ids:
                _ms(gv).append({"kind": "nao", "id": ids[0], "space": "built_naos"})
                out.append("a Nao in the Built Naos box")
            continue
        if not _may_build(gv, player, k, s, fixed_power):      # an option of a form of before
            raise Refused(f"No {KIND[k]} can be built in {mv.place_name(s)}")
        _ms(gv).append(unit_marker(_builder(player, k, s, fixed_power, gv), k, s))
        out.append(f"{KIND[k]} in {mv.place_name(s)}")
    over = [s for s in {v.split("|")[1] for v in picks} if (_besieged_units(gv, s, player) or 0) > 4]      # the besieger's camp has no limit
    if over:
        raise Refused("A besieged stack may be reinforced up to 4 land units, not further: " + ", ".join(mv.place_name(s) for s in over))
    return out


# TM-096 Unexpected Reinforcements
def _reinf_begin(port, player):
    gv = port.gv()
    b = _board(gv, port.turn())
    sp = sorted({s for s in de._tm_board_def()["spaces"] if b.in_play(s) and b.player_of(b.controller(s)) == player}
                | {m.get("space") for m in _ms(gv) if m.get("kind") == "unit" and m.get("space") in de._tm_board_def()["spaces"]
                   and E.player_of((de._tm_board_def()["catalog"].get(m.get("ctype")) or {}).get("power")) == player})
    sp = calm(gv, _not_overrun(gv, sp, player), lambda s: _power_for(player, s, gv))
    kinds = ["reg", "mil", "cav", "art", "ns", "cor"] + (["nao"] if _nao_ok(port, player) else [])
    return _form("Unexpected Reinforcements", _budget_fields(gv, player, sp, kinds, 5),
                 text="5 CP of units, in spaces you control or where you have units; besieged stacks up to 4 land units.")


def _reinf_finish(port, player, p, answers):
    gv = port.gv()
    units, form = _budget_two_powers(port, gv, player, p, answers, 5, "Unexpected Reinforcements")
    if form:
        return form
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-096", "player": player, "units": units})
    return None


# TM-113 In support of Al-Andalus, North African Aid
def _aid_begin(port, player):
    gv = port.gv()
    b = _board(gv, port.turn())
    sp = calm(gv, [s for s, x in de._tm_board_def()["spaces"].items()
                   if "nasrid" in (x.get("home"), x.get("home2"))      # Zahara and Gibraltar too (2.4)
                   and b.player_of(b.controller(s)) == "muslim"], "north_africa")
    # 17.2: nor beside the enemies of the Nasrids whose space it is
    sp = _not_overrun(gv, sp, "muslim", ["north_africa"] if gv.get("nasrids_surrender") else ["north_africa", "nasrid"])
    fields = _budget_fields(gv, "muslim", sp, ["reg", "mil", "cav"], 5, "north_africa")
    fleets = KR.nasrid_fleets(gv) if KR.in_play(gv) and (KR.marker(gv) or {}).get("loan") != "aid" else []
    if fleets:
        fields.append(_pick("kemal", "Transfer Kemal Reis to a Nasrid naval unit?",
                            [{"value": "no", "label": "No"}] + [{"value": s, "label": f"Yes, to {mv.place_name(s)}"} for s in fleets]))
    return _form("North African Aid", fields,
                 text="5 CP of North African land units in Nasrid home spaces under Muslim control (even besieged). Kemal Reis may "
                      "become a Nasrid naval leader, until a Card Draw Phase in which he goes back.") | {"who": "muslim"}


def _aid_finish(port, player, p, answers):
    gv = port.gv()
    units = _budget_place(port, gv, "muslim", p, answers, 5, fixed_power="north_africa")
    rep = {"nid": "TM-113", "player": "muslim", "units": units}
    if any(f["key"] == "kemal" for f in p["form"]["fields"]):
        to = _chosen(answers, _field(p, "kemal"))[0]
        if to != "no":
            KR.lend_aid(gv, to)
            rep["kemal"] = f"Kemal Reis to the Nasrid naval unit in {mv.place_name(to)}: a Nasrid naval leader until a Card Draw Phase"
    port.save_gv(gv)
    port.log("tm_event", rep)
    return None


# TM-006 Seed of an Empire
def _seed_spaces(gv, turn) -> (List[str], List[str]):
    b = _board(gv, turn)
    home = home_spaces(gv, turn, "castile", "spain")
    sg = E.sieges(gv)
    # "a Castilian leader not under siege": one who besieges is not (15); in the port, 17.2 as everywhere
    can = [s for s in CANARIES if (is_port(s) and s not in sg and b.player_of(b.controller(s)) == "spain")
           or (_besieged_units(gv, s, "spain") is None and
               any(m.get("kind") == "leader" and m.get("space") == s and _power_of_leader(m.get("id")) == "castile" for m in _ms(gv)))]
    return home, calm(gv, _not_overrun(gv, can, "spain", "castile"), "castile")


def _seed_begin(port, player):
    gv = port.gv()
    home, can = _seed_spaces(gv, port.turn())
    fields = []
    for i in range(5):
        opts = [{"value": f"{k}|{s}", "label": f"{KIND[k]} in {mv.place_name(s)}"} for k in ("reg", "mil", "cav", "ns") for s in home + can
                if k != "ns" or is_port(s) and s not in E.sieges(gv)]            # 17.3: not in the port he besieges
        if _nao_ok(port, player):
            opts.append({"value": "nao|built_naos", "label": "Nao in the Built Naos box"})
        fields.append(_pick(f"u{i}", f"Unit {i + 1}", opts, min(1, len(opts))))
    return _form("Seed of an Empire", fields,
                 text="More than one regular may be added, but no more than one unit of each other type; up to 3 in one Canary space.")


def _seed_finish(port, player, p, answers):
    gv = port.gv()
    picks = [v for i in range(5) for v in _chosen(answers, _field(p, f"u{i}"))]
    kinds = [v.split("|")[0] for v in picks]
    _one_of_each(kinds)
    canary = [v.split("|")[1] for v in picks if v.split("|")[1] in CANARIES]
    if len(canary) > 3 or len(set(canary)) > 1:
        raise Refused("Up to 3 of the units may go to a single Canary space")
    out = []
    if "nao" in kinds and not _nao_ok(port, player):
        raise Refused(NAO_EARLY)
    for v in picks:
        k, s = v.split("|")
        if k == "nao":
            ids = _free_naos(gv, "spain", 1)
            if ids:
                _ms(gv).append({"kind": "nao", "id": ids[0], "space": "built_naos"})
                out.append("a Nao in the Built Naos box")
            continue
        _ms(gv).append(unit_marker("spain" if k == "ns" else "castile", k, s))
        out.append(f"{KIND[k]} in {mv.place_name(s)}")
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-006", "player": player, "units": out})
    return None


HANDLERS.update({
    "TM-021": H(_medtrade),
    "TM-029": H(_rivalry),
    "TM-096": H(_reinf_begin, _reinf_finish),
    "TM-113": H(_aid_begin, _aid_finish, cp=2),
    "TM-006": H(_seed_begin, _seed_finish),
})
REGISTRY.update({
    "TM-021": _e("auto", "The Mediterranean Trade rolls (Spain allied to or holding Genoa; Portugal if Genoa is inactive; both if both) and, for the Muslim or France, "
                         "the naval resource and the card from the other's hand."),
    "TM-029": _e("auto", "Spain's Mesta roll (with its Cantabrian ports) and, for Portugal or France, the naval resource and the card from the other's hand."),
    "TM-096": _e("auto", "Up to 5 CP of units (land, squadrons in ports, the Muslim's corsairs, Naos), where you control or have units; besieged stacks up to 4."),
    "TM-113": _e("auto", "Up to 5 CP of North African land units in Nasrid home spaces held by the Muslim; Kemal Reis to a Nasrid "
                         "naval unit if the player wants (back in a later Card Draw Phase when asked, from his marker); the 2 CP."),
    "TM-006": _e("auto", "The 5 units in Castilian home spaces, the Naos box or one qualifying Canary space (up to 3), one of each type but regulars."),
})


# TM-092 Sea Dog (partial)
def _seadog(port, player):
    gv = port.gv()
    cat = de._tm_board_def()["catalog"]
    back = [m for m in _ms(gv) if m.get("space") == "turn_track" and m.get("kind") == "unit"
            and (cat.get(m.get("ctype")) or {}).get("unit") == "ns" and E.player_of((cat.get(m.get("ctype")) or {}).get("power")) == player]
    _ms(gv)[:] = [m for m in _ms(gv) if m not in back]
    ok = _grant(gv, port, player, "Sea Dog", naval_move=2, nao_settlement=True, mapping=1)
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-092", "player": player, "units": [f"{len(back)} naval unit{'s' if len(back) != 1 else ''} back from the Turn Track to the pool"],
                          "note": "2 free naval moves, a Nao built may go straight into a settlement, +1 on Mapping rolls (the action menu)"
                          if ok else "2 naval moves; a Nao built may go to a settlement; +1 on Mapping rolls: by hand (no impulse of yours)"})
    return None


# TM-097 War Preparations: its two options are played from their own panels, the War
# Segment (diplomacy.declare: the wars declared paid, a card drawn) and the Spring
# Deployment (spring.play_war_preparations: the regular, the privileges, a card drawn);
# play_card refuses it as an event anywhere else. A headline only says so.
def _warprep_begin(port, player):
    port.log("tm_event", {"nid": "TM-097", "player": player,
                          "note": "War Preparations is played in the War Segment or the Spring Deployment, not as a headline"})
    return None


def _warprep_finish(port, player, p, answers):
    return None


def _alhama_displace(gv, turn) -> List[str]:
    """TM-100 "displacing the rest": the Nasrids, their leaders too, and whoever is at war with
    Castile, for no enemies share the space the card gives it (12.5)."""
    return displace(gv, turn, "alhama", [q for q in _others_at(gv, "alhama", SPANISH) if q == "nasrid"
                                         or E.power_player(gv, q) and E.at_war(gv, "castile", q)])


# TM-100 Andalusian Nobles Seize Alhama (partial)
def _alhama_begin(port, player):
    gv = port.gv()
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), "alhama", "castile")
    for _ in range(4):
        _ms(gv).append(unit_marker("castile", "mil", "alhama"))
    gv["alhama_event"] = True
    if not any(m.get("kind") == "piece" and m.get("type") == "alhama" for m in _ms(gv)):
        _ms(gv).append({"kind": "piece", "type": "alhama", "space": "alhama"})       # the "Alhama event played" marker
    port.save_gv(gv)
    n = _units_of(gv, "alhama", ("nasrid",))
    rep = {"nid": "TM-100", "player": player, "control": ["Alhama"], "units": ["4 Castilian militia in Alhama"],
           "note": "Castile may recruit militia in Alhama as a limited home space"}
    lose = math.ceil(n / 2)
    if not lose:                                         # a leader alone, or the other powers' units
        rep["units"] += ["displaced: " + x for x in _alhama_displace(gv, port.turn())]
        port.save_gv(gv)
        port.log("tm_event", rep)
        return None
    slots = _slots_of(gv, "alhama", ["nasrid"])
    if len({o["value"].rsplit("|", 1)[0] for o in slots}) <= 1:
        rep["units"] += _auto_losses(gv, "alhama", ["nasrid"], lose, "eliminated")
        rep["units"] += ["displaced: " + x for x in _alhama_displace(gv, port.turn())]
        port.save_gv(gv)
        port.log("tm_event", rep)
        return None
    port.log("tm_event", rep)
    return _form("Andalusian Nobles Seize Alhama", [_slot_pick(gv, "units", f"Eliminate {lose} Nasrid units in Alhama", slots, lose)]) | {"who": "spain"}


def _alhama_finish(port, player, p, answers):
    gv = port.gv()
    gone = _kill_slots(gv, _chosen(answers, _field(p, "units")), "eliminated")
    moved = _alhama_displace(gv, port.turn())
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-100", "player": "spain", "units": gone + ["displaced: " + x for x in moved]})
    return None


# TM-101 Canary Islands Conquest
NO_CANARY = "no major power controls a Canary space out of Unrest: no units to build"


def _canary_powers(gv, turn) -> List[str]:
    """A space in Unrest gives its holder nothing (12.4)."""
    b = _board(gv, turn)
    return [q for q in PLAYERS if any(b.benefits(q, s) for s in CANARIES)]


def _canary_begin(port, player):
    """"A major power controlling any space in the Canary Islands receives 6 CP": whoever plays the card
    (the owner's ruling of 25 Dec 2026); with two there, the one who played it says which."""
    held = _canary_powers(port.gv(), port.turn())
    if not held:
        port.log("tm_event", {"nid": "TM-101", "player": player, "note": NO_CANARY})
        return None
    if len(held) > 1:
        return _form("Canary Islands Conquest", [_pick("power", "Who receives the 6 CP of units in the Canary Islands",
                                                       [{"value": q, "label": PNAME[q]} for q in held])]) | {"data": {"step": "power"}}
    return _canary_units(port, held[0])


def _canary_units(port, who: str) -> Optional[dict]:
    gv = port.gv()
    b = _board(gv, port.turn())
    sp = calm(gv, _not_overrun(gv, [s for s in CANARIES if b.benefits(who, s)], who), lambda s: _power_for(who, s))
    if not sp:                                            # the Plague, or enemy units there
        port.log("tm_event", {"nid": "TM-101", "player": who, "note": "nothing may be built now in the Canary spaces you control"})
        return None
    return _form("Canary Islands Conquest", _budget_fields(gv, who, sp, ["reg", "mil", "cav", "art", "ns", "cor"], 6), text="6 CP of units in the Canary spaces you control.") \
        | {"who": who, "data": {"step": "units", "for": who}}


def _canary_finish(port, player, p, answers):
    if p["data"].get("step") == "power":
        return _canary_units(port, _chosen(answers, _field(p, "power"))[0])
    gv = port.gv()
    who = p["data"].get("for") or player          # absent: a form of before
    units, form = _budget_two_powers(port, gv, who, p, answers, 6, "Canary Islands Conquest")
    if form:
        form["data"]["for"] = who
        return form
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-101", "player": who, "units": units})
    return None


# TM-087 Ransom
def _ransom_begin(port, player):
    gv = port.gv()
    opts = []
    for m in _ms(gv):
        sp = str(m.get("space") or "")
        if m.get("kind") == "leader" and sp.startswith("dungeon."):
            opts.append({"value": m["id"], "label": f"{(de._tm_board_def()['leaders'].get(m['id']) or {}).get('name', m['id'])} "
                                                    f"(in {PNAME.get(sp.split('.', 1)[1], sp.split('.', 1)[1])}'s dungeon)"})
    if not opts:
        port.log("tm_event", {"nid": "TM-087", "player": player, "note": "no captured leader"})
        return None
    return _form("Ransom", [_pick("leaders", "Leaders to free (from a single dungeon)", opts, 1, len(opts))])


def _ransom_ask(port, p) -> Optional[dict]:
    """The next owner chooses where his freed leaders return."""
    q = p["data"]["queue"]
    while q:
        owner, lids = q[0]
        gv = port.gv()
        b = _board(gv, port.turn())
        # a home space of the leader's own power, those it acquired and the shared ones (2.4) among them, not of
        # his player's other power (the owner's ruling of 28 Dec 2026)
        sp = {l: [s for s in de._tm_board_def()["spaces"] if E.fortified(gv, s) and b.player_of(b.controller(s)) == owner
                  and _power_of_leader(l) in b.homes(s)] for l in lids}
        lost = [l for l in lids if not sp[l]]
        for l in lost:                                     # nowhere to go: the Turn Track, to return next turn
            next(m for m in _ms(gv) if m.get("kind") == "leader" and m.get("id") == l)["space"] = "turn_track"
        if lost:
            port.save_gv(gv)
            lids = [l for l in lids if l not in lost]
            q = p["data"]["queue"] = ([[owner, lids]] if lids else []) + q[1:]
        if lids:
            return _form("Ransom: where your leaders return", [
                _pick(f"l{i}", (de._tm_board_def()["leaders"].get(l) or {}).get("name", l), _space_opts(sp[l])) for i, l in enumerate(lids)]) \
                | {"who": owner, "data": {"step": "place", "queue": q}}
    return None


def _ransom_finish(port, player, p, answers):
    gv = port.gv()
    if p["data"].get("step") == "place":
        owner, lids = p["data"]["queue"][0]
        placed = []
        for i, l in enumerate(lids):
            sid = _chosen(answers, _field(p, f"l{i}"))[0]
            next(m for m in _ms(gv) if m.get("kind") == "leader" and m.get("id") == l)["space"] = sid
            placed.append(f"{(de._tm_board_def()['leaders'].get(l) or {}).get('name', l)} to {mv.place_name(sid)}")
        port.save_gv(gv)
        port.log("tm_event", {"nid": "TM-087", "player": owner, "units": placed})
        p["data"]["queue"] = p["data"]["queue"][1:]
        return _ransom_ask(port, p)
    lids = _chosen(answers, _field(p, "leaders"))
    dungeons = {next(m for m in _ms(gv) if m.get("kind") == "leader" and m.get("id") == l)["space"] for l in lids}
    if len(dungeons) > 1:
        raise Refused("Choose the leaders of a single dungeon")
    by_owner: Dict[str, list] = {}
    for l in lids:
        by_owner.setdefault(E.player_of(_power_of_leader(l)) or "independent", []).append(l)
    p["data"]["queue"] = [[o, ls] for o, ls in sorted(by_owner.items())]
    p["data"]["cp"] = 3
    return _ransom_ask(port, p)


HANDLERS.update({
    "TM-092": H(_seadog, cp=2),
    "TM-097": H(_warprep_begin, _warprep_finish),
    "TM-100": H(_alhama_begin, _alhama_finish),
    "TM-101": H(_canary_begin, _canary_finish, cp=lambda player, p: None if player == "spain" else 4),
    "TM-087": H(_ransom_begin, _ransom_finish, cp=lambda player, p: 3),
})
REGISTRY.update({
    "TM-092": _e("auto", "Your naval units on the Turn Track back to the pool; the 2 CP, 2 free naval moves, a Nao built into one of your settlements and +1 on Cartography (Mapping) rolls for the impulse (16.6)."),
    "TM-097": _e("auto", "In the War Segment it pays for all the wars declared, and a card is drawn; in the Spring Deployment, "
                         "the regular in a friendly key, the chosen power's deployment privileges, and a card drawn."),
    "TM-100": _e("auto", "Castile's control, the 4 militia, half the Nasrid units eliminated (Spain's pick) and the rest displaced "
                         "(12.5), the event marker; from then on Castile's militia recruitment in Alhama (the action menu)."),
    "TM-101": _e("auto", "6 CP of units for the major power that controls a Canary space, in the spaces it controls there; 4 CP for the player of the card if not Spain."),
    "TM-087": _e("auto", "The leaders freed from one dungeon, each owner choosing a controlled fortified home space of the leader's own power; the 3 CP."),
})


# ── batch 8: settlements on the Exploration Map ─────────────────────────────

from . import weddings as WED


def _colonies(gv) -> dict:
    return gv.get("colonies") if isinstance(gv.get("colonies"), dict) else {}


def _fortified_colony(gv, name: str) -> bool:
    return any(m.get("kind") == "status" and m.get("type") == "fortress" and m.get("space") == name for m in _ms(gv))


def unfortified_settlements(gv, owners=None, zones=None) -> List[str]:
    out = []
    for n, c in _colonies(gv).items():
        if not isinstance(c, dict) or c.get("owner") in (None, "none") or (de.TM_COLONIES.get(n) or {}).get("type") == "caravan":
            continue
        if owners is not None and c.get("owner") not in owners:
            continue
        if zones is not None and str(c.get("ocean")) not in zones:
            continue
        if not _fortified_colony(gv, n):
            out.append(n)
    return sorted(out)


def _col_label(gv, n: str) -> str:
    c = _colonies(gv).get(n) or {}
    names = {x.get("id"): x.get("name") for x in (mv.raw().get("settlements") or []) if isinstance(x, dict)}
    return f"{names.get(n) or n.replace('_', ' ').title()} " \
           f"({PNAME.get(c.get('owner'), c.get('owner'))}, {str(c.get('ocean', '')).replace('ocean_', 'zone ')})"


def _col_opts(gv, names) -> list:
    return [{"value": n, "label": _col_label(gv, n)} for n in names]


def _remove_settlement(port, name: str, why: str) -> None:
    """The settlement and its resource leave (the resource discarded)."""
    take, owner = getattr(port, "colony_take", None), getattr(port, "colony_owner", None)
    if take and (_colonies(port.gv()).get(name) or {}).get("resource_id"):
        take(name, "discarded", None, why)
    if owner:
        owner(name, "none")


def _capture_settlement(port, name: str, player: str) -> None:
    """An opponent's settlement becomes the player's; its resource to his Player Card."""
    take, owner = getattr(port, "colony_take", None), getattr(port, "colony_owner", None)
    if take and (_colonies(port.gv()).get(name) or {}).get("resource_id"):
        take(name, "in_hand", player, "settlement taken")
    if owner:
        owner(name, player, refill=False)             # its next resource comes in the Card Draw Phase (8)


def _explored_zones(gv, player: str, zones) -> List[str]:
    return [z for z in zones if WED.explored_by(gv, z, player)]


ALL_ZONES = tuple(f"ocean_{z}" for z in ("1", "2", "3", "4", "5", "6", "7", "8", "A", "B"))


def _take_settlement(nid: str, zones):
    def begin(port, player):
        gv = port.gv()
        ok = _explored_zones(gv, player, zones)
        names = unfortified_settlements(gv, owners=[q for q in PLAYERS if q != player], zones=ok)
        if not names:
            port.log("tm_event", {"nid": nid, "player": player, "note": "no unfortified opponent settlement in a zone you explored"})
            f = _war_field(gv, port.turn(), player) if nid == "TM-098" else None
            if not f:
                return None
            # "Then declare war on a major power at no CP cost if desired": with no settlement too
            return _form(REG_TITLE[nid], [f], text="There is no settlement to take. You may still declare war (9.4), at no CP cost.")
        fields = [_pick("colony", "The settlement", _col_opts(gv, names))]
        if nid == "TM-098":
            f = _war_field(gv, port.turn(), player)
            if f:
                fields.append(f)
        return _form(REG_TITLE.get(nid, nid), fields,
                     text="It becomes yours; its resource goes to your Player Card."
                     if FD.counters_left(gv, port.turn(), player) else
                     "You have no settlement counter left in your force pool: it is removed; its resource goes to your Player Card.")

    def finish(port, player, p, answers):
        if not any(f["key"] == "colony" for f in p["form"]["fields"]):        # TM-098: only the war
            w = _declare_if(port, player, p, answers, REG_TITLE[nid])
            if w:
                port.log("tm_event", {"nid": nid, "player": player,
                                      "note": f"war declared on {DIP.NAMES.get(w['target'], w['target'])}"})
            return None
        n = _chosen(answers, _field(p, "colony"))[0]
        before = (_colonies(port.gv()).get(n) or {}).get("owner")
        label = _col_label(port.gv(), n)
        f = next((f for f in p["form"]["fields"] if f["key"] == "pool"), None)
        # a form opened before CASTLE counted them still asks it
        has_counter = (_chosen(answers, f) or ["yes"])[0] == "yes" if f else FD.counters_left(port.gv(), port.turn(), player) > 0
        if has_counter:
            _capture_settlement(port, n, player)
            note = f"{label} taken from {PNAME.get(before, before)}"
        else:
            take, owner = getattr(port, "colony_take", None), getattr(port, "colony_owner", None)
            if take and (_colonies(port.gv()).get(n) or {}).get("resource_id"):
                take(n, "in_hand", player, "settlement taken")
            if owner:
                owner(n, "none")
            note = f"{label} of {PNAME.get(before, before)} removed (no settlement counter left in the force pool)"
        rep = {"nid": nid, "player": player, "note": note}
        if nid == "TM-098":
            w = _declare_if(port, player, p, answers, "Without Previous Declaration")
            if w:
                rep["war"] = f"war declared on {DIP.NAMES.get(w['target'], w['target'])}"
        port.log("tm_event", rep)
        return None
    return begin, finish


REG_TITLE.update({"TM-093": "Settlement Surrenders", "TM-098": "Without Previous Declaration"})


# TM-115 Natural Disasters
def _disaster_vp(port, gv, player, rep: dict) -> None:
    if player in ("france", "muslim") and _vp(gv, player, "vp_disaster_1", "Natural disaster (1 VP)", 1, once=False):
        rep["vp"] = 1
        port.save_gv(gv)


def _disaster_begin(port, player):
    gv = port.gv()
    names = unfortified_settlements(gv)
    if not names:                                          # the VP is for playing the event (22.3)
        rep = {"nid": "TM-115", "player": player, "note": "no unfortified settlement on the Exploration Map"}
        _disaster_vp(port, gv, player, rep)
        port.log("tm_event", rep)
        return None
    k = min(2, len({str(_colonies(gv)[n].get("ocean")) for n in names}))
    return _form("Natural Disasters", [_pick("cols", "One unfortified settlement in each of two Ocean Zones", _col_opts(gv, names), k, k)])


def _disaster_finish(port, player, p, answers):
    gv = port.gv()
    sel = _chosen(answers, _field(p, "cols"))
    if p["data"].get("step") == "dice":
        for n in sel:
            _remove_settlement(port, n, "Natural Disasters")
        port.log("tm_event", {"nid": "TM-115", "player": player, "note": "removed " + ", ".join(sel) if sel else "no more settlements removed"})
        return None
    if len({str(_colonies(gv)[n].get("ocean")) for n in sel}) != len(sel):
        raise Refused("The two settlements must be in different Ocean Zones")
    gone = [_col_label(gv, n) for n in sel]
    for n in sel:
        _remove_settlement(port, n, "Natural Disasters")
    gv = port.gv()
    rep = {"nid": "TM-115", "player": player, "note": "removed " + ", ".join(gone)}
    _disaster_vp(port, gv, player, rep)
    dice = port.roll(3, "TM-115 Natural Disasters")
    rep["dice"] = dice
    port.log("tm_event", rep)
    k = min(sum(1 for d in dice if d >= 5), len(unfortified_settlements(port.gv())))
    if not k:
        return None
    return _form("Natural Disasters", [_pick("cols", f"More unfortified settlements to remove, if you want: up to {k} (any zone)",
                                             _col_opts(port.gv(), unfortified_settlements(port.gv())), 0, k)]) | {"data": {"step": "dice"}}


# TM-119 Asian Wako Pirates
WAKO_ZONES = ("ocean_4", "ocean_5", "ocean_6")


def _wako_targets(gv) -> list:
    from . import ocean_piracy as OP
    out = []
    for z in WAKO_ZONES:
        for q in PLAYERS:
            if q != "muslim" and OP.settlements(gv, z, q):
                out.append((z, q))
    return out


def _wako_awards(gv, zone: str, target: str) -> list:
    """Each success: a resource, of one of the target's settlements there or drawn from the reserve, the
    Muslim's choice (the owner, 28 Dec 2026), or a settlement of the target there with no resource
    eliminated: "may be a settlement that lost its resource in the piracy from this card"."""
    from . import ocean_piracy as OP
    there = OP.settlements(gv, zone, target)
    has = lambda c: (_colonies(gv).get(c) or {}).get("resource_id")
    return [{"value": "take:" + c, "label": f"Take the resource of {_col_label(gv, c)}"} for c in there if has(c)] + \
        [{"value": "draw:", "label": "Draw a naval resource from the reserve"}] + \
        [{"value": "elim:" + c, "label": f"Eliminate {_col_label(gv, c)} (it has no resource)"} for c in there if not has(c)]


def _wako_award_form(gv, d: dict):
    opts = _wako_awards(gv, d["zone"], d["target"])
    if not opts:
        return None
    return _form("Asian Wako Pirates", [_pick("award", f"Wako success ({d['left']} left): your award", opts)],
                 text="For every success: the resource of one of the target's settlements there, a naval resource drawn "
                      "from the reserve, or the elimination of one of those settlements that has no resource.") | {"who": "muslim", "data": dict(d, step="award")}


def _wako(port, player):
    gv = port.gv()
    rep = {"nid": "TM-119", "player": player}
    if _vp(gv, "muslim", "vp_wako", "Wako pirates (1 VP)", 1, once=False):
        rep["vp_to"], rep["vp"] = "muslim", 1
    port.save_gv(gv)
    targets = _wako_targets(gv)
    if not targets:
        rep["note"] = "no settlement of another player in Ocean Zones 4 to 6: no piracy"
        port.log("tm_event", rep)
        return None
    port.log("tm_event", rep)
    opts = [{"value": f"{z}|{q}", "label": f"{z.replace('ocean_', 'Ocean Zone ')}: {PNAME[q]}"} for z, q in targets]
    return _form("Asian Wako Pirates", [_pick("target", "The piracy with 6 dice: zone and target", opts)],
                 text="No Muslim piracy marker is placed.") | {"who": "muslim", "data": {"step": "target"}}


def _wako_finish(port, player, p, answers):
    from . import ocean_piracy as OP
    gv = port.gv()
    d = p["data"]
    if d.get("step") == "award":
        v = _chosen(answers, _field(p, "award"))[0]
        kind, c = v.split(":", 1)
        if kind == "take":
            take = getattr(port, "colony_take", None)
            if take:
                take(c, "in_hand", "muslim", "Asian Wako Pirates")
            note = f"the resource of {_col_label(gv, c)} taken"
        elif kind == "draw":
            got = _draw(port, "muslim", "naval")
            note = "a naval resource drawn from the reserve" if got else "no naval resource left in the reserve"
        else:
            note = f"{_col_label(gv, c)} eliminated"
            _remove_settlement(port, c, "Asian Wako Pirates")
        port.log("tm_event", {"nid": "TM-119", "player": "muslim", "note": note})
        left = int(d["left"]) - 1
        return _wako_award_form(port.gv(), dict(d, left=left)) if left > 0 else None
    zone, target = _chosen(answers, _field(p, "target"))[0].split("|")
    defence = OP.defence_dice(gv, zone, target)
    ddice = port.roll(defence["total"], "TM-119 Wako: the defence")
    dhits = sum(1 for x in ddice if x >= 5)
    adice = port.roll(max(0, 6 - dhits), "TM-119 Wako: the pirates") if dhits < 6 else []
    k = sum(1 for x in adice if x >= 5)
    port.log("tm_event", {"nid": "TM-119", "player": "muslim", "dice": ddice + adice,
                          "note": f"{zone.replace('ocean_', 'Ocean Zone ')} against {PNAME[target]}: defence {ddice} "
                                  f"({dhits} hit{'s' if dhits != 1 else ''}), {len(adice)} pirate dice {adice}: "
                                  f"{k} success{'es' if k != 1 else ''}"})
    if not k:
        return None
    return _wako_award_form(port.gv(), {"zone": zone, "target": target, "left": k})


HANDLERS["TM-119"] = H(_wako, _wako_finish)
REGISTRY["TM-119"] = _e("auto", "The Muslim's VP; the piracy with 6 dice in Ocean Zone 4, 5 or 6 against the target the Muslim picks "
                                "(each defensive hit takes off a die), and for each success the resource of a target settlement "
                                "there, a naval resource drawn from the reserve, or the elimination of a target settlement there "
                                "with no resource; no piracy marker.")
_b, _f = _take_settlement("TM-093", ALL_ZONES)
HANDLERS["TM-093"] = H(_b, _f)
_b, _f = _take_settlement("TM-098", ("ocean_1", "ocean_2", "ocean_3"))
HANDLERS["TM-098"] = H(_b, _f, cp=3)
HANDLERS["TM-115"] = H(_disaster_begin, _disaster_finish)
REGISTRY.update({
    "TM-093": _e("auto", "The opponent's unfortified settlement in a zone you explored becomes yours (or is removed when your force pool "
                         "has no settlement counter left); its resource to your Player Card."),
    "TM-098": _e("partial", "The same in Ocean Zones 1 to 3; the 3 CP.", "The free declaration of war; the force pool check."),
    "TM-115": _e("auto", "Two unfortified settlements (in two zones) and their resources removed, the three dice and up to one more per 5-6; "
                         "France's or the Muslim's VP."),
})


# ── batch 9: the great voyages, Etaples, Albuquerque, diplomacy and raids ───

from . import exploration as XP
from . import founding as FD


def _nao_on(gv, nid: str) -> Optional[dict]:
    return next((m for m in _ms(gv) if m.get("kind") == "nao" and m.get("id") == nid), None)


# TM-028 Overseas Voyages (16.7)
def _nearest_explored(gv, player: str, order) -> str:
    return next((z for z in order if WED.explored_by(gv, z, player)), "built_naos")


def _overseas(port, player):
    gv = port.gv()
    rep = {"nid": "TM-028", "player": player, "units": []}
    for nid, who, order in (("columbus", "spain", ("ocean_1",)), ("vasco_da_gama", "portugal", ("ocean_3", "ocean_2", "ocean_1"))):
        if _nao_on(gv, nid):
            continue
        z = _nearest_explored(gv, who, order)
        _ms(gv).append({"kind": "nao", "id": nid, "space": z})
        rep["units"].append(f"{XP.nao_name(nid)} in {mv.place_name(z) if z != 'built_naos' else 'the Built Naos box'}")
    rep["note"] = "Naos may now enter the New World and the Indian Ocean"
    port.save_gv(gv)
    port.log("tm_event", rep)
    return None


# TM-121 Christopher Columbus / TM-126 Vasco da Gama (16.7)
VOYAGE = {"TM-121": {"who": "spain", "zone": "ocean_7", "vp": "vp_voyages_s", "label": "Overseas voyages (Spain)"},
          "TM-126": {"who": "portugal", "zone": "ocean_5", "vp": "vp_voyages_p", "label": "Overseas voyages (Portugal)"}}


def _voyage_naos(gv, who: str) -> List[str]:
    """16.7: "a Nao on the map or in the Built Naos box": in an Ocean Zone, in a settlement or in the box;
    one the player controls, not one of his that a rival has boarded (TM-049, 18.4)."""
    return [m["id"] for m in _ms(gv) if m.get("kind") == "nao" and XP.controller(gv, m.get("id")) == who
            and (XP.is_ocean(m.get("space") or "") or XP.settlement_zone(m.get("space") or "") or m.get("space") == "built_naos")]


# 16.6: "only ... if additional settlement counters for your player remain in the counter mix"
NO_COUNTER = "not playable: {0} has no settlement counter left (16.6)"


def _voyage_begin(nid):
    def begin(port, player):
        v = VOYAGE[nid]
        gv = port.gv()
        naos = _voyage_naos(gv, v["who"])
        spots = [n for n, c in _colonies(gv).items() if isinstance(c, dict) and str(c.get("ocean")) == v["zone"] and c.get("owner") in (None, "none")]
        if not FD.counters_left(gv, port.turn(), v["who"]):
            port.log("tm_event", {"nid": nid, "player": player, "note": NO_COUNTER.format(PNAME[v["who"]])})
            return None
        if not naos or not spots:
            port.log("tm_event", {"nid": nid, "player": player, "note": f"not playable: {PNAME[v['who']]} needs a Nao on the Exploration Map "
                                                                       f"or in the Built Naos box, and a free settlement space in {mv.place_name(v['zone'])}"})
            return None
        return _form(REG_TITLE.get(nid, nid), [
            _pick("nao", "The Nao", [{"value": n, "label": f"{XP.nao_name(n)} ({mv.place_name(_nao_on(gv, n)['space']) if _nao_on(gv, n)['space'] != 'built_naos' else 'Built Naos box'})"} for n in naos]),
            _pick("spot", f"Its settlement in {mv.place_name(v['zone'])}", _col_opts(gv, spots))]) | {"who": v["who"]}

    def finish(port, player, p, answers):
        v = VOYAGE[nid]
        nao = _chosen(answers, _field(p, "nao"))[0]
        spot = _chosen(answers, _field(p, "spot"))[0]
        gv = port.gv()
        if nao not in _voyage_naos(gv, v["who"]):                    # a form of before, with a Nao he does not control
            return begin(port, player)
        before = copy.deepcopy(gv)
        if not FD.counters_left(gv, port.turn(), v["who"]):          # asked before CASTLE looked at it
            port.log("tm_event", {"nid": nid, "player": player, "note": NO_COUNTER.format(PNAME[v["who"]])})
            return None
        rep = {"nid": nid, "player": v["who"], "units": []}
        store = ((gv.get("tm_vp") or {}).get("store") or {}).get(v["who"]) or []
        if not any(isinstance(x, dict) and x.get("type") == v["vp"] for x in store):
            tv = dict(gv.get("tm_vp") or {})
            st = dict(tv.get("store") or {})
            # 16.7: the 1 VP side of this voyage flips; the one of the other zone, its founder's, stays
            ones = [i for i, x in enumerate(store) if isinstance(x, dict) and x.get("type") == "vp_voyages_1"]
            other = any(z != v["zone"] and q == v["who"] for z, q in ((gv.get("tm_founded") or {}).get("voyage") or {}).items())
            flips = ones[-1] if len(ones) > int(other) else None
            st[v["who"]] = [x for i, x in enumerate(store) if i != flips]
            tv["store"] = st
            gv["tm_vp"] = tv
            _vp(gv, v["who"], v["vp"], v["label"] + " (2 VP)", 2)
            rep["vp_to"], rep["vp"] = v["who"], 2
        z = v["zone"]
        if not WED.explored_by(gv, z, v["who"]):
            d = port.roll(2, f"{nid}: Terra Incognita in {mv.place_name(z)} (below 9 counts as 9)")
            tech = bool((((gv.get("tm_vp") or {}).get("flags") or {}).get(v["who"]) or {}).get("tech"))
            total = max(9, sum(d) + int(XP.nao(nao).get("crew") or 0) + (1 if tech else 0))      # 16.6: +1 Maritime Technology
            _ms(gv).append({"kind": "control", "space": z, "power": WED.EXPLORER_POWER[v["who"]], "shape": "hex"})
            rep["units"].append(f"{mv.place_name(z)} explored ({'+'.join(map(str, d))} → {total})")
            if total >= 11 and not WED.cartography_problem(gv, z, v["who"]):
                gv, _c = WED.cartography(gv, z, v["who"])
                rep["units"].append("a Cartography VP")
        for m in _ms(gv):                                  # the Nao founds the settlement "as usual" (16.6): to the Turn Track
            if m.get("kind") == "nao" and m.get("id") == nao:
                m["space"] = FD.TURN_TRACK
                m.pop("damaged", None)
                m.pop("boarded", None)
        FD.mark(gv, port.turn(), z)
        gv[FD.KEY]["voyage"] = dict(gv[FD.KEY].get("voyage") or {}, **{z: v["who"]})
        port.save_gv(gv)
        from . import ocean_piracy as OP
        OP.lose_loot(port, before)
        owner = getattr(port, "colony_owner", None)
        if owner:
            owner(spot, v["who"])                          # and its naval resource drawn onto it
        rep["units"].append(f"a settlement at {_col_label(port.gv(), spot)} (the Nao dismantled, to the Turn Track)")
        if _draw(port, player, "naval"):          # "Draw a naval resource": one more, to the card's player
            rep["units"].append(f"a naval resource drawn by {PNAME.get(player, player)}")
        rep["note"] = f"+1 to resource returns from {mv.place_name(z)} (the Overseas Voyage marker)"
        port.log("tm_event", rep)
        return None
    return begin, finish


REG_TITLE.update({"TM-121": "Christopher Columbus Discovers the New World", "TM-126": "Vasco da Gama Arrives in India"})


# TM-030 Treaty of Etaples
def _etaples_naval(m) -> bool:
    cat = de._tm_board_def()["catalog"]
    return (m.get("kind") == "unit" and (cat.get(m.get("ctype")) or {}).get("unit") == "ns") or \
        (m.get("kind") == "leader" and bool((de._tm_board_def()["leaders"].get(m.get("id")) or {}).get("naval")))


def _etaples(port, player):
    gv = port.gv()
    ports = [s for s in home_spaces(gv, port.turn(), "france", "france", besieged=True, anyhow=True) if is_port(s)]
    garrison = [m for m in _ms(gv) if m.get("space") == "england_garrison"]
    for m in garrison:
        if not _etaples_naval(m):
            m["space"] = "paris"
    naval = [m for m in garrison if _etaples_naval(m)]
    _set_flag(gv, "france", "etaples")
    port.save_gv(gv)
    if naval and len(ports) > 1:
        return _form("Treaty of Etaples", [_pick("port", "The French home port for the squadron and Casanove", _space_opts(ports))],
                     text="The land units of the Garrison against England are now in Paris.") | {"who": "france"}
    return _etaples_end(port, player, ports[0] if ports else "paris")


def _etaples_end(port, player, where: str):
    gv = port.gv()
    moved = [m for m in _ms(gv) if m.get("space") == "england_garrison" and _etaples_naval(m)]
    for m in moved:
        m["space"] = where
    rep = {"nid": "TM-030", "player": player,
           "units": ["the Garrison against England to Paris" + (f" (the squadron and Casanove to {mv.place_name(where)})" if moved else "")],
           "note": "free trade in the North Sea: each French trade improvement now counts"}
    port.save_gv(gv)
    port.log("tm_event", rep)
    return None


def _etaples_finish(port, player, p, answers):
    return _etaples_end(port, player, _chosen(answers, _field(p, "port"))[0])


# TM-067 Albuquerque, Lion of the Seas (partial)
def _albuq_begin(port, player):
    opts = [("nao", "Portugal places a Nao in the Built Naos box, or in a settlement with fewer than two on the Exploration Map")]
    if MN.can_rise(port.gv(), "portugal", ("florence", "naples")):
        opts.append(("infl", "Portugal +1 influence with Florence or Naples, and optionally its status check"))
    return _option("Albuquerque, Lion of the Seas", opts)


def _albuq_moves(gv, port) -> str:
    """In place: "Portugal then takes 2 naval moves", whoever plays the card: in Portugal's
    own impulse its grants; in another's, moves it may take at once (impulses.owe)."""
    from . import impulses as IMP
    card = "Albuquerque, Lion of the Seas"
    if _grant(gv, port, "portugal", card, naval_move=2):
        return "then 2 free naval moves for Portugal (in the action menu)"
    st = IMP.owe(gv.get("tm_impulse"), port.turn(), "portugal", card, "naval_move", 2)
    if st is None:
        return "then 2 naval moves for Portugal, by hand"
    gv["tm_impulse"] = st
    return "then 2 free naval moves for Portugal, which it takes now on the map (what is left waits for its next impulse)"


def _albuq_finish(port, player, p, answers):
    gv = port.gv()
    if p["data"].get("step") == "infl":
        m = _chosen(answers, _field(p, "minor"))[0]
        ch = shift_infl(gv, m, "portugal", 1)
        note = _albuq_moves(gv, port)
        port.save_gv(gv)
        port.log("tm_event", {"nid": "TM-067", "player": player, "infl": [ch], "note": note})
        if _wants(p, answers):
            check(port, m, "event", "portugal")
        return None
    if p["data"].get("step") == "nao" or _chosen(answers, _field(p, "option"))[0] == "nao":
        if p["data"].get("step") != "nao":
            f = _nao_settle_field(gv, "portugal", "In a settlement of yours instead of the Built Naos box (optional)")
            if f:
                return _form("Albuquerque, Lion of the Seas", [f]) | {"who": "portugal", "data": {"step": "nao"}}
        settle = _chosen(answers, _field(p, "settle")) if p["data"].get("step") == "nao" else []
        on_map = XP.naos_on_map(gv, "portugal")
        rep = {"nid": "TM-067", "player": player}
        ids = _free_naos(gv, "portugal", 1)
        if ids:                                           # the limit is the map's, not the box's (5.2, 17.4)
            where = settle[0] if settle and len(on_map) < 2 else "built_naos"
            _ms(gv).append({"kind": "nao", "id": ids[0], "space": where})
            rep["units"] = ["a Portuguese Nao in " + ("the Built Naos box" if where == "built_naos" else mv.place_name(where))]
        else:
            rep["units"] = ["no Portuguese Nao left to place"]
        rep["note"] = _albuq_moves(gv, port)
        port.save_gv(gv)
        port.log("tm_event", rep)
        return None
    rises = MN.can_rise(gv, "portugal", ("florence", "naples"))
    return _form("Albuquerque, Lion of the Seas", [_pick("minor", "+1 influence for Portugal in", _minor_opts(rises)), _yes_no()]) \
        | {"who": "portugal", "data": {"step": "infl"}}        # 11.0: "the player listed on the card resolves the action"


# TM-072 Diplomatic Movements
def _dipmov_begin(port, player):
    gv = port.gv()
    from . import impulses as _IMP
    n = _IMP.count_for(gv.get("tm_impulse"), port.turn(), player)
    if not getattr(port, "headline_now", False) and n is not None and n > 1:
        port.log("tm_event", {"nid": "TM-072", "player": player,
                              "note": "not playable: it must be played as a headline or as the first card of the Action Phase"})
        return None
    ms_ = [m for m in MN.MINORS if m != "papacy" and not MN.evaluated(_mstate(gv, m)) and not (m == "naples" and gv.get("naples_dissolved"))]
    disc = [_hand_pick("discard", "Discard an additional card from your hand", player, exclude=NOT_CHOSEN)] if _choosable(port, player) else []
    if not ms_:
        port.log("tm_event", {"nid": "TM-072", "player": player, "note": "every minor is resolved this turn"})
        return _form("Diplomatic Movements", disc) if disc else None
    return _form("Diplomatic Movements", disc + [_pick("minor", "Deactivate (then activate for you, if you may be its ally)",
                                                       _minor_opts(ms_))])


def _dipmov_finish(port, player, p, answers):
    keys = [f["key"] for f in p["form"]["fields"]]
    if "discard" in keys:
        port.discard_card(player, _hand_chosen(port, p, answers, "discard")[0])
        port.log("tm_event", {"nid": "TM-072", "player": player, "note": "an additional card of his hand discarded"})
    if "minor" not in keys:
        return None
    m = _chosen(answers, _field(p, "minor"))[0]
    gv = port.gv()
    rep = {"nid": "TM-072", "player": player, "deactivated": [deactivate(gv, m, port.turn())]}
    from .ov_war import venice_barred
    if player in MN.LINES[m]["act"] and player not in MN.out_of_table(gv, m) and not venice_barred(gv, m, player):
        on = MN.activate(gv, m, MN.control_power(m, player), port.turn(), MN.LINES[m]["act"])
        _entry(gv, m)["resolved"] = True                  # 21.2: a direct alignment resolves it for the turn
        rep["note"] = f"{_mname(m)} now allied to {PNAME[player]}" + (f" ({', '.join(on['moved'])})" if on["moved"] else "")
        if on.get("displaced"):
            rep["displaced"] = on["displaced"]
    port.save_gv(gv)
    port.log("tm_event", rep)
    return None


# TM-084 Nasrid Raids
def raids_source(gv, turn) -> Optional[tuple]:
    """TM-084's condition: Nasrid cavalry within 2 spaces of a Spanish-controlled
    space; a space in between must be Nasrid-controlled, and that path may not
    cross a pass. Returns (cavalry space, Spanish space) or None. A Spanish space
    next to the cavalry counts whatever the connection (the pass clause is about
    the path through an intervening space)."""
    b = _board(gv, turn)
    spanish = lambda s: b.player_of(b.controller(s)) == "spain"
    for sid in sorted(de._tm_board_def()["spaces"]):
        if not E.n_cav((E.land_at(gv, sid).get("nasrid") or {}).get("units") or []):
            continue
        for n in E.neighbours(sid, passes=True):
            if spanish(n):
                return sid, n
        for mid in E.neighbours(sid, passes=False):
            if b.controller(mid) != "nasrid":
                continue
            for n in E.neighbours(mid, passes=False):
                if n != sid and spanish(n):
                    return sid, n
    return None


def _raids_begin(port, player):
    gv = port.gv()
    if gv.get("nasrids_surrender"):
        port.log("tm_event", {"nid": "TM-084", "player": player, "note": "not playable: the Nasrid Kingdom has surrendered"})
        return None
    src = raids_source(gv, port.turn())
    if not src:
        port.log("tm_event", {"nid": "TM-084", "player": player,
                              "note": "not playable: no Nasrid cavalry within 2 spaces of a Spanish-controlled space "
                                      "(through a Nasrid space, no pass)"})
        return None
    rep = {"nid": "TM-084", "player": player, "stolen": [{"from": "spain", "to": "muslim", "ok": _steal(port, "spain", "muslim")}],
           "note": f"Nasrid cavalry in {mv.place_name(src[0])} within reach of {mv.place_name(src[1])}"}
    port.log("tm_event", rep)
    gv = port.gv()
    b = _board(gv, port.turn())
    nas = [s for s in de._tm_board_def()["spaces"] if b.controller(s) == "nasrid"]
    opts = sorted({n for s in nas for n in E.neighbours(s, passes=True)
                   if b.controller(n) != "nasrid" and (de._tm_board_def()["spaces"].get(n) or {}).get("type") in ("simple", "strategic")
                   and not E.fortified(gv, n) and not E.land_at(gv, n)})             # 2.1: a strategic space is unfortified
    if not opts:
        port.log("tm_event", {"nid": "TM-084", "player": "muslim",
                              "note": "no unoccupied, unfortified space next to a Nasrid one: no space is taken"})
        return None
    return _form("Nasrid Raids", [_pick("space", "The Nasrids take control of", _space_opts(opts))]) | {"who": "muslim"}


def _raids_finish(port, player, p, answers):
    sid = _chosen(answers, _field(p, "space"))[0]
    gv = port.gv()
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), sid, "nasrid")
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-084", "player": "muslim", "control": [mv.place_name(sid)]})
    return None


# TM-114 Marriage Policy (partial)
DAUGHTERS = ("isabella", "joanna", "maria", "catherine")


def _marriage(port, player):
    from . import weddings as WD
    gv = port.gv()
    t = port.turn()
    w = WD.wed_state(gv)
    opts = []
    for d in DAUGHTERS:
        x = WD.suitor_of(w, d, t) if WD.alive(w, d, t) and not WD.marriage_on(w, d, t) else None
        if x and not (d == "isabella" and x == "afonso" and gv.get("peace_alcacovas")) and w["dowry"].get(d, 0) < 5:
            opts.append({"value": d, "label": f"{WD.royal_name(d)} and {WD.royal_name(x)} (dowry {w['dowry'].get(d, 0)} → "
                                              f"{min(5, w['dowry'].get(d, 0) + 3)})"})
    if not opts:
        port.log("tm_event", {"nid": "TM-114", "player": player, "note": "no daughter of the Catholic Monarchs can be married now"})
        return None
    return _form("Marriage Policy", [_pick("brides", "Up to two daughters with +3 dowry", opts, 1, min(2, len(opts)))]) | {"who": "spain"}


def _marriage_finish(port, player, p, answers):
    from . import weddings as WD
    gv = port.gv()
    w = WD.wed_state(gv)
    done = []
    for d in _chosen(answers, _field(p, "brides")):
        w["dowry"][d] = min(5, w["dowry"].get(d, 0) + 3)
        done.append(f"{WD.royal_name(d)}: dowry {w['dowry'][d]} (+{WD.dowry_mod(d, w['dowry'][d])})")
    gv["tm_weddings"] = w
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-114", "player": "spain", "note": "; ".join(done) + " — rolled in the Royal Weddings phase"})
    return None


for _n in VOYAGE:
    _b, _f = _voyage_begin(_n)
    HANDLERS[_n] = H(_b, _f, cp=lambda player, p, _n=_n: None if player == VOYAGE[_n]["who"] else 4)
HANDLERS.update({
    "TM-028": H(_overseas),
    "TM-030": H(_etaples, _etaples_finish),
    "TM-067": H(_albuq_begin, _albuq_finish),
    "TM-072": H(_dipmov_begin, _dipmov_finish),
    "TM-084": H(_raids_begin, _raids_finish),
    "TM-114": H(_marriage, _marriage_finish, cp=2),
})
FORCED_EVENTS |= {"TM-028", "TM-030"}
REGISTRY.update({
    "TM-028": _e("auto", "Columbus' Nao in Zone 1 and Vasco da Gama's in Zone 3 (or the nearest zone explored, or the Built Naos box); "
                         "the New World and the Indian Ocean open."),
    "TM-121": _e("auto", "Spain's 2 VP (the 1 VP side flipped), a Castilian Nao to Zone 7, exploring it (below 9 counts as 9), "
                         "the settlement it founds with its resource, one more naval resource drawn; 4 CP if you are not Spain."),
    "TM-126": _e("auto", "Portugal's 2 VP, a Portuguese Nao to Zone 5, exploring it, its settlement with its resource, one more naval resource drawn; 4 CP if you are not Portugal."),
    "TM-030": _e("auto", "The Garrison against England to Paris (the squadron and Casanove to the French home port France chooses); "
                         "the Etaples marker for North Sea trade."),
    "TM-067": _e("auto", "Either the Nao in the Built Naos box or a settlement (with fewer than two on the Exploration Map), or Portugal's influence and the optional check; then 2 free naval moves (in the action menu)."),
    "TM-072": _e("auto", "Checks it is a headline or the first card of the Action Phase; the additional card discarded, the minor "
                         "deactivated and, if you may be its ally, activated for you."),
    "TM-084": _e("auto", "The condition (Nasrid cavalry within 2 spaces of a Spanish space), the card from the Spanish hand and the "
                         "unoccupied unfortified space the Muslim takes next to a Nasrid one."),
    "TM-114": _e("partial", "The 2 CP.", "Spain's weddings with the +3 Dowry, on the Weddings table."),
})


# ── batch 10: the impulse cards and Treachery! ──────────────────────────────

from . import impulses as IMP


def _impulse(gv, turn: int) -> Optional[dict]:
    st = gv.get("tm_impulse")
    return dict(st) if isinstance(st, dict) and st.get("turn") == turn else None


# TM-060 Holy Inquisition
def _inquisition(port, player):
    gv = port.gv()
    st = _impulse(gv, port.turn())
    target = (st or {}).get("current")
    rep = {"nid": "TM-060", "player": player}
    if not st or target not in CHRISTIAN or target == player:
        rep["note"] = "not playable now: it is played just before a Christian player (not you) begins his impulse"
        port.log("tm_event", rep)
        return None
    passed = getattr(port, "passed", lambda: set())()
    st["log"] = list(st.get("log") or []) + [{"n": int(st.get("n") or 0) + 1, "player": target, "kind": "skipped", "card": "Holy Inquisition", "cp": 0}]
    st["n"] = int(st.get("n") or 0) + 1
    st["current"] = IMP.next_after(target, set(passed))
    port.save_gv(dict(gv, tm_impulse=st))
    rep["note"] = f"{PNAME[target]}'s impulse is skipped; next: {PNAME.get(st['current'], 'nobody')}"
    port.log("tm_event", rep)
    return None


# TM-058 Strategic Foresight
def _anticipation(port, player):
    gv = port.gv()
    st = _impulse(gv, port.turn())
    rep = {"nid": "TM-058", "player": player}
    cur = (st or {}).get("current")
    if not st or not cur or cur == player:
        rep["note"] = "not playable now: it is played just before an opponent begins his impulse"
        port.log("tm_event", rep)
        return None
    st["log"] = list(st.get("log") or []) + [{"n": int(st.get("n") or 0) + 1, "player": player, "kind": "anticipation",
                                               "card": "Strategic Foresight", "cp": 3}]
    st["n"] = int(st.get("n") or 0) + 1
    port.save_gv(dict(gv, tm_impulse=st))
    rep["note"] = f"3 CP of actions now (a resource may extend them); then {PNAME[cur]} takes his impulse"
    port.log("tm_event", rep)
    return None


# TM-095 Treachery!, played as an event: the siege to betray, then the assault (assault.py)
def _treachery_begin(port, player):
    from . import sieges as SGS
    sg = SGS.sieges(port.gv())
    if not sg:
        port.log("tm_event", {"nid": "TM-095", "player": player, "note": "no space under siege"})
        return None
    return _form("Treachery!", [_pick("space", "The besieged space", _space_opts(sorted(sg)))])


def _treachery_finish(port, player, p, answers):
    from . import assault as AS
    sid = _chosen(answers, _field(p, "space"))[0]
    try:
        AS.start(port, sid, [], player, card="TM-095", played=True)
    except E.Refused as e:
        raise Refused(str(e))
    return None


HANDLERS.update({"TM-060": H(_inquisition), "TM-058": H(_anticipation), "TM-095": H(_treachery_begin, _treachery_finish)})
REGISTRY.update({
    "TM-060": _e("auto", "The Christian player whose impulse was about to begin loses it; the next in order plays."),
    "TM-058": _e("auto", "An extra impulse of 3 CP before the opponent's (it may be extended with a resource); his turn comes next."),
    "TM-095": _e("auto", "Played as an event (or from the siege list): an assault on the siege you choose with every requirement waived; if the besiegers still "
                         "outnumber those inside, the defenders are eliminated, their leaders captured and the space taken."),
})


# ── batch 11: Maximilian, Algiers Regency, Boarding and Capture ─────────────

INITIAL_GARRISON = {"milan": 8, "metz": 4}


# TM-013 Emperor Maximilian of Austria (partial; 20.7)
def _maximilian(port, player):
    gv = port.gv()
    rep = {"nid": "TM-013", "player": player, "units": []}
    from . import treaties as TR
    if TR.senlis_blocks_maximilian(gv, port.turn()):
        rep["note"] = "not executed: the Treaty of Senlis was signed this turn (20.7); the card is for CP only"
        port.log("tm_event", rep)
        return None
    b = _board(gv, port.turn())
    sg = E.sieges(gv)
    # 3: Milan and Metz back to their starting garrison while independent and not besieged (not Metz after Senlis)
    for s, n in INITIAL_GARRISON.items():
        if s not in TR.maximilian_cities(gv):
            continue
        if s in sg or b.controller(s) not in ("independent", None) or b.player_of(b.controller(s)):
            continue
        have = _units_of(gv, s, ("independent",))
        for _ in range(max(0, n - have)):
            _ms(gv).append({"kind": "unit", "space": s, "ctype": "independent.reg.2-1", "v": 1})
        if n > have:
            rep["units"].append(f"{n - have} independent regulars in {mv.place_name(s)}")
    from . import foreign_war as FW
    # 4: France's foreign wars reinforced, Maximilian to the war (Burgundy first) unless besieging
    wars = [w for w in ("war_burgundy", "war_brittany") if FW.independents_left(gv, w)]
    for w in wars:
        for _ in range(5):
            _ms(gv).append({"kind": "unit", "space": w, "ctype": "independent.reg.2-1", "v": 1})
        rep["units"].append(f"5 independent regulars on {mv.place_name(w)}")
    mx = next((m for m in _ms(gv) if m.get("kind") == "leader" and m.get("id") == "maximilian"), None)
    besieging = mx is not None and mx.get("space") in sg
    from . import maximilian as MX
    relief = MX.besieged_by_france(gv)
    active = MX.campaign(gv)                             # already attacking a French city (step 2)
    reconq = [] if active else MX.french_held(gv, port.turn())
    besieging = besieging or bool(active)
    if relief or reconq:
        # 1 and 2: the relief battles, then the attack on a French city; the Foreign War after them, if he besieges no city (step 4)
        rep["relief"] = [mv.place_name(c) for c in relief]
        rep["reconquer"] = [mv.place_name(c) for c in reconq]
    elif wars and not besieging:
        if mx is None:
            mx = {"kind": "leader", "id": "maximilian", "space": wars[0]}
            _ms(gv).append(mx)
        mx["space"] = wars[0]
        rep["units"].append(f"Maximilian on {mv.place_name(wars[0])}")
    # 5: the event played marker (the Treaty of Senlis costs France more)
    gv["maximilian_played"] = True
    if not any(m.get("kind") == "piece" and m.get("type") == "maximilian_played" for m in _ms(gv)):
        _ms(gv).append({"kind": "piece", "type": "maximilian_played", "space": "senlis"})
    if player == "france":
        rep["note"] = "played by France, Spain executes it"
    war_after = wars[0] if wars and not reconq else None
    if relief and reconq:
        gv["tm_maximilian_next"] = {"city": reconq[0], "player": player, "war_after": wars[0] if wars else None}
    port.save_gv(gv)
    port.log("tm_event", rep)
    if len(relief) > 1:
        return _form("Emperor Maximilian of Austria", [_pick("first", "Relieve first", _space_opts(relief))],
                     text="Maximilian relieves both besieged cities, one after the other (20.7 step 1).") | {
            "who": MX.executor(player), "data": {"relief": relief, "war_after": war_after}}
    if relief:
        _relief_go(port, player, relief, war_after)
    elif len(reconq) > 1:
        return _form("Emperor Maximilian of Austria", [_pick("target", "Maximilian attacks", _space_opts(reconq))],
                     text="Eight independent regulars and Maximilian attack one French-held city, again at the start of "
                          "each of your impulses until one side has no unit there (20.7 step 2).") | {
            "who": MX.executor(player), "data": {"step": "reconquer", "war_after": wars[0] if wars else None}}
    elif reconq:
        _reconquer_go(port, player, reconq[0], wars[0] if wars else None)
    return None


def _reconquer_go(port, player, city, war_after=None):
    from . import maximilian as MX
    try:
        MX.reconquer_start(port, city, player, war_after)
    except E.Refused as e:
        port.log("tm_event", {"nid": "TM-013", "player": player, "note": f"Maximilian's attack could not start: {e}; play it by hand"})


def _relief_go(port, player, cities, war_after):
    from . import maximilian as MX
    try:
        MX.start(port, cities, player, war_after)
    except E.Refused as e:
        port.log("tm_event", {"nid": "TM-013", "player": player, "note": f"the relief battle could not start: {e}; play it by hand"})


def _maximilian_finish(port, player, p, answers):
    if (p.get("data") or {}).get("step") == "reconquer":
        _reconquer_go(port, player, _chosen(answers, _field(p, "target"))[0], p["data"].get("war_after"))
        return None
    first = _chosen(answers, _field(p, "first"))[0]
    cities = p["data"]["relief"]
    _relief_go(port, player, [first] + [c for c in cities if c != first], p["data"].get("war_after"))
    return None


# TM-033, TM-079: "The Muslim player now gains up to 6 CP", "The Muslim ... then takes 6 CP", whoever
# plays the card ("the player listed on the card resolves the action, not the active player", 11.0).
def _muslims_cp(player, p):
    """The event's CP on the impulse of the player who played it: the Muslim's own 6; another keeps
    what the card gives him (a Mandatory Event's 3), the 6 being the Muslim's (_muslim_grant)."""
    return 6 if player == "muslim" else None


def _algiers_cp(player, p):
    """TM-033: the Muslim's own 6 and the 3 of a Mandatory Event (6.1) add up (the owner's ruling of 26 Dec 2026)."""
    return 9 if player == "muslim" else None


def _muslim_grant(gv, port, player, source: str, **grants) -> bool:
    """In place: the event's grants, and its 6 CP when somebody else played it, for the Muslim."""
    from . import impulses as IMP
    if player == "muslim":
        return _grant(gv, port, player, source, **grants)
    st = IMP.grant_cp(gv.get("tm_impulse"), port.turn(), "muslim", source, 6, **grants)
    if st is None:
        return False
    gv["tm_impulse"] = st
    port.log("tm_event_cp", {"faction": "muslim", "cp": 6})
    return True


# TM-033 Algiers Regency, played in the Action Phase (the Winter has its own step)
def _algiers(port, player):
    gv = port.gv()
    rep = {"nid": "TM-033", "player": player, "units": []}
    gv["algiers_regency"] = True              # 20.2: Algiers a Berber home space from now on
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), "algiers", "north_africa")
    from . import set_aside as SA
    SA.release(_ms(gv), "algiers")           # the 3 corsairs set aside at the start are these (Scenario Book)
    gone = displace(gv, port.turn(), "algiers", _others_at(gv, "algiers", ("north_africa", "ottoman", "nasrid")))   # 20.2; the
    # Nasrids are the same player's and stay (the owner's ruling of 25 Dec 2026, POWERS-A-9)
    _add_units(gv, "algiers", "ottoman.reg.1", 4)
    for _ in range(3):
        _ms(gv).append({"kind": "unit", "space": "algiers", "ctype": "north_africa.ns", "v": 1, "face": "C"})
    # 20.2: Barbarossa to Algiers, Kemal Reis out of play; but 20.9: he still fights the
    # Ottoman-Venetian War under way ("Kemal Reis always contributes one die"), and leaves with it
    from . import ov_war as OV
    war = OV.state(gv)
    at_war = bool(war) and any(m.get("kind") == "leader" and m.get("id") == OV.KEMAL and m.get("space") == OV.BOX for m in _ms(gv))
    out = (OV.BARBAROSSA,) if at_war else (OV.KEMAL, OV.BARBAROSSA)
    _ms(gv)[:] = [m for m in _ms(gv) if not (m.get("kind") == "leader" and m.get("id") in out)]
    _ms(gv).append({"kind": "leader", "id": OV.BARBAROSSA, "space": "algiers"})
    if at_war:
        gv["tm_ov_war"] = dict(war, kemal_back=True)
    rep["units"] += ["4 Ottoman regulars and 3 corsairs in Algiers",
                     "Barbarossa in Algiers; Kemal Reis leaves play " + ("when the Ottoman-Venetian War ends" if at_war else "for good")]
    if gone:
        rep["displaced"] = gone
    rep["control"] = ["Algiers"]
    if player is None:                         # forced in the Winter (18.1): the 6 CP are the Winter's Algiers step
        rep["player"] = "muslim"
        rep["note"] = "forced in the Winter: the Muslim's 6 CP of naval moves and piracy are the Winter's Algiers Regency step"
    else:
        kinds = {"naval_keep": 6, "keep_for": ["naval_move", "piracy"]} if player == "muslim" else {"only": ["naval_move", "piracy"]}
        ok = _muslim_grant(gv, port, player, "Algiers Regency", only_label="Algiers Regency", piracy_no_markers=True, **kinds)
        rep["note"] = "the Muslim's 6 CP are for naval moves and piracy only, ignoring earlier piracy and placing no piracy markers" + \
            ("" if ok else " (by hand: no impulse under way)")
    port.save_gv(gv)
    port.log("tm_event", rep)
    return None


# TM-049 Boarding and Capture (partial)
def boarding_targets(gv, player) -> tuple:
    """(Naos, squadron indexes) this player could board now: an opponent's, sharing a zone with his."""
    cat = de._tm_board_def()["catalog"]
    # a squadron: "with whom you share a sea zone"; a port or the Returning Units box is none
    seas = {m.get("space") for m in _ms(gv) if m.get("kind") == "unit" and C.kind(m.get("space")) == "sea"}
    mine_zones = {m.get("space") for m in _ms(gv) if m.get("kind") == "nao" and XP.controller(gv, m.get("id")) == player} | \
                 {m.get("space") for m in _ms(gv) if m.get("kind") == "unit" and (cat.get(m.get("ctype")) or {}).get("unit") == "ns"
                  and E.power_player(gv, E._power(m)) == player}       # a minor ally's too (21.3)
    # an opponent's Nao, or one of yours an opponent boarded (recaptured)
    naos = [m["id"] for m in _ms(gv) if m.get("kind") == "nao" and m.get("space") in mine_zones and XP.is_ocean(m.get("space") or "")
            and XP.controller(gv, m["id"]) not in (player, None) and m["id"] not in ("columbus", "vasco_da_gama")]
    sqs = [i for i, m in enumerate(_ms(gv)) if m.get("kind") == "unit" and m.get("space") in mine_zones & seas
           and (cat.get(m.get("ctype")) or {}).get("unit") == "ns" and m.get("face") != "C"
           and E.power_player(gv, E._power(m)) not in (player, None)]
    return naos, sqs


def squadron_ref(m: dict) -> str:
    """A squadron as the form names it: by what it is and where, never by its place in the list of
    counters, which changes while the question waits. Two alike are the same choice."""
    return "|".join(["ns", str(m.get("space"))] + [str(m.get(k) or "") for k in ("ctype", "face", "boarded", "orig", "lent_to")])


def _boarding_begin(port, player, text: str = ""):
    gv = port.gv()
    naos, sqs = boarding_targets(gv, player)

    def _whose(n):
        b = _nao_on(gv, n).get("boarded")
        return PNAME.get(XP._owner(n)) + (f", boarded by {PNAME.get(b)}" if b else "")
    opts = [{"value": f"nao|{n}", "label": f"Nao {XP.nao_name(n)} ({_whose(n)}) in {mv.place_name(_nao_on(gv, n)['space'])}"} for n in naos] + \
           [{"value": v, "label": l} for v, l in {squadron_ref(_ms(gv)[i]): _squadron_label(_ms(gv)[i]) for i in sqs}.items()]
    if not opts:
        port.log("tm_event", {"nid": "TM-049", "player": player, "note": "no opponent's Nao or squadron shares a zone with yours"})
        return None
    return _form("Boarding and Capture", [_pick("target", "Capture", opts)], text=text)


def _squadron_label(m: dict) -> str:
    return f"{mv.cls_label(sp_cls(m))} in {mv.place_name(m['space'])}"


def sp_cls(m):
    from . import spring as SPR
    return SPR._cls(m)


NAVAL_CTYPE = {"spain": "spain.ns", "portugal": "portugal.ns", "france": "france.ns", "muslim": "north_africa.ns"}


def _boarding_finish(port, player, p, answers):
    from . import naval as N
    f = _field(p, "target")
    value = _chosen(answers, f)[0]
    kind, ref = value.split("|", 1)
    gv = port.gv()
    naos, sqs = boarding_targets(gv, player)
    if ref.isdigit():                                     # a form of before: the counter's place in the list
        said = next((o.get("label") for o in f["options"] if o.get("value") == value), None)
        at = next((i for i in sqs if str(i) == ref and _squadron_label(_ms(gv)[i]) == said), None)
    else:
        at = next((i for i in sqs if squadron_ref(_ms(gv)[i]) == value), None)
    if ref not in naos if kind == "nao" else at is None:  # it is no longer there to be taken
        return _boarding_begin(port, player, text="The ship you chose is no longer within reach: choose again.")
    if kind == "nao":
        m = _nao_on(gv, ref)
        what = f"the Nao {XP.nao_name(ref)} ({PNAME.get(XP._owner(ref))}) in {mv.place_name(m['space'])}"
        if XP._owner(ref) == player:                  # recaptured: its own again
            m.pop("boarded", None)
            port.save_gv(gv)
            port.log("tm_event", {"nid": "TM-049", "player": player, "note": f"{what} recaptured"})
            return None
        m["boarded"] = player
    else:
        m = _ms(gv)[at]
        before, lost_by = sp_cls(m), E.power_player(gv, E._power(m))
        orig = m.get("orig") or m.get("ctype")
        # recaptured: its own again, whichever of the player's powers it was (a minor ally's, 21.3)
        if E.power_player(gv, (de._tm_board_def()["catalog"].get(orig) or {}).get("power")) == player:
            m["ctype"] = orig
            m.pop("lent_to", None)
            m.pop("boarded", None)
            m.pop("orig", None)
            alone = N.no_ships_left(gv, m["space"], lost_by)
            port.save_gv(gv)
            port.log("tm_event", {"nid": "TM-049", "player": player, "note": f"a {mv.cls_label(before)} in {mv.place_name(m['space'])} recaptured"})
            for ev in alone:
                port.log("tm_naval_leader_alone", ev)
            return None
        m.pop("lent_to", None)                        # a lent squadron taken is the captor's (18.4)
        # its own counter with the Boarded marker, the captor's to command (as on loan): so the marks
        # stay with it wherever it goes, "until eliminated or recaptured"
        m["boarded"], m["orig"] = player, orig
        m["ctype"], m["lent_to"] = orig, de._tm_board_def()["catalog"][NAVAL_CTYPE[player]]["power"]
        m["face"] = "S"
        what = f"a {mv.cls_label(before)} in {mv.place_name(m['space'])}"
    alone = N.no_ships_left(gv, m["space"], lost_by) if kind != "nao" else []
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-049", "player": player, "note": f"{what} boarded: under {PNAME[player]}'s control until eliminated or recaptured"})
    for ev in alone:
        port.log("tm_naval_leader_alone", ev)
    return None


HANDLERS.update({"TM-013": H(_maximilian, _maximilian_finish), "TM-033": H(_algiers, cp=_algiers_cp), "TM-049": H(_boarding_begin, _boarding_finish)})
REGISTRY.update({
    "TM-013": _e("auto", "All five steps of 20.7: Maximilian's relief of a French-besieged Milan or Metz (8 independents, the "
                         "battle at once, its outcome; both cities in the order chosen); his attack on a French-held one (8 "
                         "independents, a round at once and at the start of each later impulse of the player of the event: a "
                         "field battle, or an assault once France takes refuge inside or he besieges it); Milan and Metz back to "
                         "their starting garrison (if independent and not besieged); France's foreign wars reinforced with 5 "
                         "independents and Maximilian; the event marker for the Treaty of Senlis."),
    "TM-033": _e("auto", "Played in the Action Phase: Algiers North African, 4 Ottoman regulars, 3 corsairs, Barbarossa for Kemal Reis, 6 CP only for naval moves and piracy (with no marker, ignoring earlier piracy), and 3 CP more for the Muslim who plays it. Required by the Winter: its own Winter step."),
    "TM-049": _e("auto", "The opponent's Nao or squadron sharing a zone with yours is boarded: the squadron joins your fleet, the "
                         "Nao is marked and sails, founds settlements and takes piracy loot for its captor; one of yours "
                         "boarded by an opponent may be recaptured the same way."),
})


# ── batch 12: the cards that were left ──────────────────────────────────────

# TM-068 Armagnac Rebels (partial)
def _armagnac_begin(port, player):
    near = sorted(set(E.neighbours("auch", passes=True)))
    return _form("Armagnac Rebels", [_pick("spaces", "Unrest also in two spaces next to Auch", _space_opts(near), min(2, len(near)), 2),
                                     _pick("houses", "Two other noble houses lose 1 loyalty", _house_opts([h for h, _ in HOUSES if h != "armagnac"]), 2, 2)])


def _armagnac_finish(port, player, p, answers):
    if p["data"].get("step") == "war":
        _declare_if(port, "france", p, answers, "Armagnac Rebels")
        return None
    gv = port.gv()
    sel = ["auch"] + _chosen(answers, _field(p, "spaces"))
    for s in sel:
        if not _status(gv, s, "unrest"):
            _ms(gv).append({"kind": "status", "type": "unrest", "space": s})
    moved = [shift_noble(gv, "armagnac", -3)] + [shift_noble(gv, h, -1) for h in _chosen(answers, _field(p, "houses"))]
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-068", "player": player, "units": ["unrest in " + ", ".join(mv.place_name(s) for s in sel)], "nobles": moved})
    f = _war_field(port.gv(), port.turn(), "france", only=("spain", "castile", "aragon"), label="France declares war on Spain for free (optional)")
    return _form("Armagnac Rebels", [f]) | {"who": "france", "data": {"step": "war"}} if f else None


# TM-071 The Desert, Insufficient Supplies (partial)
NO_DESERT = "no non-Muslim formation in an inland North African home space, nor Portuguese land units in a fortified home space of Fez"


def _desert_options(gv, turn) -> list:
    """Only the options with something to act on."""
    opts = []
    if _desert_formations(gv):
        opts.append(("formation", "A non-Muslim formation in a North African home space with no port loses 3 land units; 2 CP"))
    if _fez_slots(gv, turn):
        opts.append(("fez", "Portugal's land units in the Sultanate of Fez's fortified home spaces it holds are lost, "
                            "unless it discards a card or resource: its CP decide how many stay"))
    return opts


def _desert_begin(port, player):
    opts = _desert_options(port.gv(), port.turn())
    if not opts:
        port.log("tm_event", {"nid": "TM-071", "player": player, "note": NO_DESERT})
        return None
    return _option("The Desert", opts)


def _desert_finish(port, player, p, answers):
    gv = port.gv()
    if p["data"].get("step") == "units":
        f = _field(p, "units")
        sel = _chosen(answers, dict(f, min=1))
        if len({v.split("|", 1)[0] for v in sel}) > 1:
            raise Refused("The 3 land units come from a single formation (one space)")
        k = min(3, sum(1 for o in f["options"] if o["value"].split("|", 1)[0] == sel[0].split("|", 1)[0]))
        if len(sel) != k:                                  # a formation of fewer than 3 loses them all
            raise Refused(f"{f['label']}: choose {k}")
        gone = _kill_slots(gv, sel, "eliminated")
        port.save_gv(gv)
        port.log("tm_event", {"nid": "TM-071", "player": player, "units": gone})
        return None
    if p["data"].get("step") == "space":
        return _desert_losses(gv, _desert_formations(gv), _chosen(answers, _field(p, "space"))[0])
    if p["data"].get("step") == "fez":
        return _desert_fez_pay(port, player, p, answers)
    if p["data"].get("step") == "fez_lose":
        gone = _kill_slots(gv, _chosen(answers, _field(p, "lose")), "eliminated")
        port.save_gv(gv)
        port.log("tm_event", {"nid": "TM-071", "player": player, "units": gone})
        return None
    if _chosen(answers, _field(p, "option"))[0] == "fez":
        slots = _fez_slots(gv, port.turn())
        if not slots:
            port.log("tm_event", {"nid": "TM-071", "player": player,
                                  "note": "no Portuguese land units in a fortified home space of the Sultanate of Fez held by Portugal"})
            return None
        pay = [_hand_pick("pay", "Discard a card or resource to keep land units (2 CP keeps 4, 3 CP 6, 4 CP 8, 5 or more all)",
                          "portugal", exclude=NOT_CHOSEN, lo=0, hi=1, resources=True)] if getattr(port, "payables", None) else []
        return _form("The Desert: Portugal in the Sultanate of Fez", pay,
                     text=f"Portugal has {len(slots)} land unit(s) in the fortified home spaces of Fez it holds; without a "
                          "discard, all are lost.") | {"who": "portugal", "data": {"step": "fez"}}
    p["data"]["cp"] = 2
    found = _desert_formations(gv)
    if not found:
        port.log("tm_event", {"nid": "TM-071", "player": player, "note": "no non-Muslim formation in an inland North African home space"})
        return None
    if len(found) == 1:
        return _desert_losses(gv, found, next(iter(found)))
    return _form("The Desert", [_pick("space", "The formation that loses 3 land units", _space_opts(sorted(found)))]) \
        | {"data": {"step": "space", "cp": 2}}


def _desert_formations(gv) -> Dict[str, list]:
    """The non-Muslim units in each North African home space with no port."""
    out = {}
    for s, x in de._tm_board_def()["spaces"].items():
        if x.get("home") == "north_africa" and not is_port(s):
            slots = _slots_of(gv, s, [q for q in E.land_at(gv, s) if E.player_of(q) != "muslim" and q not in E.INDEPENDENT_POWERS])      # 20.2
            if slots:
                out[s] = slots
    return out


def _desert_losses(gv, found: Dict[str, list], sid: str) -> dict:
    k = min(3, len(found[sid]))
    return _form("The Desert", [_slot_pick(gv, "units", "3 land units of one formation" if k == 3 else f"All the land units of the formation ({k})", found[sid], k)]) \
        | {"data": {"step": "units", "cp": 2}}


FEZ_KEEP = {2: 4, 3: 6, 4: 8}


def _fez_slots(gv, turn) -> list:
    """Portugal's land units in the fortified home spaces of the Sultanate of Fez (the North African
    home spaces that are not the Berbers') under Portuguese control (TM-071)."""
    b = _board(gv, turn)
    out = []
    for s, x in de._tm_board_def()["spaces"].items():
        if x.get("home") == "north_africa" and not x.get("berber") and E.fortified(gv, s) and b.controller(s) == "portugal":
            out += _slots_of(gv, s, ["portugal"])
    return out


def _desert_fez_pay(port, player, p, answers):
    gv = port.gv()
    slots = _fez_slots(gv, port.turn())
    rep = {"nid": "TM-071", "player": player}
    ids = _hand_chosen(port, p, answers, "pay") if any(f["key"] == "pay" for f in p["form"]["fields"]) else []
    cp = 0
    if ids:
        c = next(c for c in port.payables("portugal") if c["id"] == ids[0])
        cp = c["cp"]
        port.discard_payable("portugal", ids[0])
        rep["note"] = f"Portugal discards {'a resource' if c['resource'] else c['name']} ({cp} CP)"
    keep = len(slots) if cp >= 5 else FEZ_KEEP.get(cp, 0)
    lose = max(0, len(slots) - keep)
    if not lose:
        rep["units"] = [f"Portugal keeps its {len(slots)} land unit(s) in the Sultanate of Fez"]
        port.log("tm_event", rep)
        return None
    if not keep:
        rep["units"] = _kill_slots(gv, [o["value"] for o in slots], "eliminated")
        port.save_gv(gv)
        port.log("tm_event", rep)
        return None
    port.log("tm_event", dict(rep, units=[f"Portugal keeps {keep} land units and loses {lose}"]))
    return _form("The Desert: Portugal's losses", [_slot_pick(gv, "lose", f"The {lose} land unit(s) Portugal loses", slots, lose)]) \
        | {"who": "portugal", "data": {"step": "fez_lose"}}


# TM-079 Holy War: the trade in its battles is games/tm/holy_war.py, on the impulse's grant
def _holywar(port, player):
    gv = port.gv()
    if _muslim_grant(gv, port, player, "Holy War", holy_war=True):
        port.save_gv(gv)
        port.log("tm_event", {"nid": "TM-079", "player": player,
                              "note": "in a field battle or assault of these CP, the Muslim may trade one of his infantry or "
                                      "cavalry units for an opposing one of the same type, before or after the combat"})
    f = _war_field(port.gv(), port.turn(), "muslim", majors_only=False, label="The Muslim declares war for free (optional)")
    if not f:
        return None
    by_target = {}
    for o in f["options"]:
        by_target.setdefault(o["value"].split("|")[1], set()).add(o["value"].split("|")[0])
    both = any(len(x) > 1 for x in by_target.values())
    if both:
        f["max"] = 2                       # 9.4, special case b): "with both of his powers"
    return _form("Holy War", [f], text="You may declare it with both of your powers, on the same target (9.4)." if both else "") \
        | {"who": "muslim"}


def _holywar_finish(port, player, p, answers):
    if (p.get("data") or {}).get("step") == "intervene":
        return _intervene_finish(port, p, answers)
    f = next((f for f in p["form"]["fields"] if f["key"] == "war"), None)
    picks = _chosen(answers, f) if f else []
    if len({v.split("|")[1] for v in picks}) > 1:
        raise Refused("One declaration of war: both powers against the same target (9.4)")
    wars = [free_war(port, "muslim", v, "Holy War") for v in sorted(picks)]
    if not wars:
        return None
    return _minor_step4(port, "muslim", dict(wars[0], **({"also": wars[1]["by"]} if len(wars) > 1 else {})))


# TM-080 Italian Renaissance: "Take 2 CP of actions. When complete, draw a card from the
# deck. Now play any card from your hand as a brand new impulse. After this impulse is
# completed, France has the option to decrease the loyalty of three noble houses by one
# level. If the French player opts to make these loyalty shifts, France gains 1 VP."
# The new impulse is noted on the impulse (grant new_impulse: no out-of-order warning);
# France is asked when the next impulse after it starts (renaissance_due). Played
# outside an impulse (a headline), France is asked at once.
REN = "tm_renaissance"
REN_LATER = "TM-080/loyalty"


def _renaissance_form(port):
    """The three must really go down (the owner's ruling of 25 Dec 2026): only the houses above their
    lowest level; with fewer than three there is neither choice nor VP."""
    gv = port.gv()
    opts = [o for o in _house_opts() if noble_level(gv, o["value"]) > -1]
    if len(opts) < 3:
        port.log("tm_event", {"nid": "TM-080", "player": "france", "note": "fewer than three noble houses can lose loyalty: no choice for France"})
        return None
    return _form("Italian Renaissance", [_pick("shift", "France may lower three noble houses by 1 for 1 VP", [
        {"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}]),
        _pick("houses", "The three houses (if yes)", opts, 0, 3)]) | {"who": "france"}


def _renaissance_begin(port, player):
    from . import impulses as IMP
    gv = port.gv()
    # "Take 2 CP of actions. When complete, draw a card": drawn when the impulse of the 2 CP ends,
    # or when the new card is played (renaissance_draw); at once as a headline
    o = IMP.open_impulse(gv.get("tm_impulse"), port.turn())
    later = bool(o and o.get("player") == player)
    drawn = 0 if later else _draw(port, player, "main")
    gv = port.gv()
    if _grant(gv, port, player, "Italian Renaissance", new_impulse=True, **({"draw_after": True} if later else {})):
        imp = IMP.impulse_of(gv.get("tm_impulse"), port.turn()) or {}
        gv[REN] = {"turn": port.turn(), "player": player, "n": int(imp.get("n") or 0)}
        port.save_gv(gv)
        port.log("tm_event", {"nid": "TM-080", "player": player, **({} if later else {"drawn": drawn}),
                              "note": ("2 CP of actions; when they are done (End impulse), a card drawn and any card of the hand "
                                       "played as a brand new impulse" if later else
                                       "2 CP of actions; then play any card from your hand as a brand new impulse")
                                      + ". France chooses its nobles' loyalty after that impulse"})
        return None
    port.log("tm_event", {"nid": "TM-080", "player": player, "drawn": drawn, "note": "now play any card as a new impulse"})
    return _renaissance_form(port)


def renaissance_draw(port) -> None:
    """TM-080: the card drawn once the 2 CP are done (the impulse ended, or the new card played)."""
    gv = port.gv()
    st = gv.get("tm_impulse") or {}
    log = list(st.get("log") or [])
    i = next((i for i, e in enumerate(log) if (e.get("grants") or {}).get("draw_after")), None)
    if st.get("turn") != port.turn() or i is None:
        return
    who = log[i].get("player")
    log[i] = dict(log[i], grants={k: v for k, v in log[i]["grants"].items() if k != "draw_after"})
    port.save_gv(dict(gv, tm_impulse=dict(st, log=log)))
    port.log("tm_event", {"nid": "TM-080", "player": who, "drawn": _draw(port, who, "main"),
                          "note": "the 2 CP are done: a card drawn"})


def renaissance_due(port, ended: bool = False) -> Optional[dict]:
    """After the new impulse of Italian Renaissance: France's choice. Asked when that impulse
    ends (ended), or else when the next one has started."""
    gv = port.gv()
    r = gv.get(REN)
    if not r:
        return None
    st = gv.get("tm_impulse") or {}
    last = next((e for e in reversed(st.get("log") or []) if e.get("kind") not in ("response", "granted")), None)
    if st.get("turn") == r.get("turn") and (not last or int(last.get("n") or 0) <= int(r.get("n") or 0)
                                         or (last.get("bonus") and not ended)):
        return None
    gv.pop(REN, None)
    port.save_gv(gv)
    return on_play(port, REN_LATER, "Italian Renaissance", "france")


def headline_renaissance_due(port) -> Optional[dict]:
    """As a Headline (the owner's ruling of 28 Dec 2026): France's choice once the segment is over, the card
    played as a brand new impulse included."""
    gv = port.gv()
    if (gv.get(REN) or {}).get("turn") != port.turn():
        return None
    gv.pop(REN, None)
    port.save_gv(gv)
    return on_play(port, REN_LATER, "Italian Renaissance", "france")


def _renaissance_finish(port, player, p, answers):
    if _chosen(answers, _field(p, "shift"))[0] != "yes":
        port.log("tm_event", {"nid": "TM-080", "player": "france", "note": "France keeps its nobles' loyalty"})
        return None
    hs = _chosen(answers, _field(p, "houses"))
    if len(hs) != 3:
        raise Refused("Choose three houses")
    gv = port.gv()
    if any(noble_level(gv, h) <= -1 for h in hs):         # a form of before, or a marker moved meanwhile
        raise Refused("The three houses must go down one level: choose houses above their lowest level")
    moved = [shift_noble(gv, h, -1) for h in hs]
    rep = {"nid": "TM-080", "player": "france", "nobles": moved}
    if _vp(gv, "france", "vp_renaissance", "Renaissance (1 VP)", 1, once=False):
        rep["vp"] = 1
    port.save_gv(gv)
    port.log("tm_event", rep)
    return None


# TM-074 Espionage, second option: "Play in the Action Phase to review the hand of an
# opponent. Then draw 3 cards from the deck and 1 resource from the pool. Finally, discard
# any 2 cards from your hand." (The first option, before the Headlines, is tm_espionage.)
# The resource: a caravan for the Muslim, a naval resource for the others (as every draw
# from the pool in CASTLE).
def _spy_begin(port, player):
    if getattr(port, "headline_now", False) or not getattr(port, "in_action_phase", lambda: True)():
        port.log("tm_event", {"nid": "TM-074", "player": player,
                              "note": "Espionage is played in the Action Phase, or before the Headlines from its own panel"})
        return None
    opts = [{"value": q, "label": PNAME[q]} for q in PLAYERS if q != player]
    return _form("Espionage", [_pick("target", "Review the hand of", opts)]) | {"data": {"step": "target"}}


def _spy_finish(port, player, p, answers):
    if p["data"].get("step") == "target":
        target = _chosen(answers, _field(p, "target"))[0]
        seen = getattr(port, "show_hand", lambda a, b: 0)(target, player)
        drawn = _draw(port, player, "main", 3)
        res = _draw(port, player, "caravan" if player == "muslim" else "naval")
        port.log("tm_event", {"nid": "TM-074", "player": player, "drawn": drawn, "resources": res,
                              "note": f"{PNAME[target]}'s hand reviewed ({seen} cards)"})
        n = min(2, _n_choosable(port, player))
        if not n:
            return None
        return _form("Espionage", [_hand_pick("discard", f"Discard {n} cards from your hand", player, exclude=NOT_CHOSEN, lo=n, hi=n)]) \
            | {"data": {"step": "discard"}}
    f = _field(p, "discard")                             # a form of before may ask for more cards than there are
    n = min(f["min"], _n_choosable(port, player))
    ids = _hand_chosen(port, dict(p, form=dict(p["form"], fields=[dict(f, min=n, max=n)])), answers, "discard")
    names = [port.discard_card(player, i) for i in ids]
    port.log("tm_event", {"nid": "TM-074", "player": player, "note": f"{len(names)} cards discarded: " + ", ".join(names)})
    return None


HANDLERS["TM-074"] = H(_spy_begin, _spy_finish)


# TM-129 Ottoman-Venetian War (20.9; games/tm/ov_war.py)
def _otto_venice(port, player):
    from . import ov_war as OV
    if OV.state(port.gv()):
        port.log("tm_event", {"nid": "TM-129", "player": player, "note": "the war is already being fought"})
        return None
    OV.setup(port, player)
    return _form("Ottoman-Venetian War", [_pick("go", "Fight a first round now, for free", [
        {"value": "yes", "label": "Yes" + (" (the Great Captain rolls 2 dice)" if player != "muslim" else "")},
        {"value": "no", "label": "No"}])]) | {"data": {"step": "ov_free"}}


def _otto_venice_finish(port, player, p, answers):
    from . import ov_war as OV
    step = (p.get("data") or {}).get("step")
    try:
        if step == "ov_free":
            if _chosen(answers, _field(p, "go"))[0] != "yes":
                return None
            return OV.fight(port, player, cp=0, first=True)
        if step == "ov_arq":
            return OV.arquebusiers(port, p["data"], _chosen(answers, _field(p, "arq"))[0] == "yes")
        if step == "ov_losses":
            return OV.take_losses(port, _chosen(answers, _field(p, "lose")))
        if step == "ov_end":
            face = (_chosen(answers, _field(p, "as")) or ["S"])[0] if any(f["key"] == "as" for f in p["form"]["fields"]) else "S"
            OV.finish(port, _chosen(answers, _field(p, "port"))[0], face)
            return None
    except E.Refused as e:
        raise Refused(str(e))
    return None


def ask_later(port, nid: str, name: str, player: str, form: dict) -> dict:
    """A form of a card already played (the Ottoman-Venetian War's losses or way home,
    after a Fight Foreign War action): asked through the event panel, no CP given."""
    if pending(port.gv()):
        raise Refused("Another event is waiting for an answer; finish it first")
    p = {"nid": nid, "name": name, "player": player, "headline": False, "turn": port.turn(), "data": {"later": True},
         "level": (REGISTRY.get(nid) or {}).get("level")}
    _set_form(p, form)
    port.save_gv(dict(port.gv(), tm_event=p))
    port.log("tm_event_ask", {"nid": nid, "name": name, "player": p["asks"], "title": form["title"]})
    return p


HANDLERS.update({
    "TM-068": H(_armagnac_begin, _armagnac_finish),
    "TM-071": H(_desert_begin, _desert_finish, cp=_cp_d),
    "TM-079": H(_holywar, _holywar_finish, cp=_muslims_cp),
    "TM-080": H(_renaissance_begin, _renaissance_finish, cp=lambda player, p: 2),
    REN_LATER: H(lambda port, player: _renaissance_form(port), _renaissance_finish, cp=None),
    "TM-129": H(_otto_venice, _otto_venice_finish, cp=lambda player, p: None if (p.get("data") or {}).get("later") else 2),
})
REGISTRY.update({
    "TM-068": _e("partial", "Unrest in Auch and the two spaces chosen next to it, Armagnac -3, two other houses -1.",
                 "France's free declaration of war on Spain."),
    "TM-071": _e("auto", "The first option: 3 land units of one non-Muslim formation in an inland North African home space, and "
                         "2 CP; the second: Portugal discards a card or resource (or none) and keeps 4, 6, 8 or all its land units "
                         "in the fortified Fez home spaces it holds, choosing the ones lost."),
    "TM-079": _e("partial", "The 6 CP.", "The free declaration of war; trading units in its battles."),
    "TM-080": _e("partial", "The 2 CP, the card drawn, France's choice to lower three houses for 1 VP.", "Playing the next card as a new impulse."),
    "TM-129": _e("auto", "The naval foreign war of 20.9: the units and leaders on the card, Venice deactivated if the Muslim's "
                         "ally, the free first round, each Fight Foreign War round (2 dice a unit, Kemal Reis and the Great "
                         "Captain, the acting side +1; a unit sunk for two hits; the Christian losses chosen), the way home with "
                         "a regular a unit, the leaders back, the VP, the card out of the game; and the 2 CP."),
})


# ── completing the partial cards: free declarations of war, the discard pile ─

def war_targets(gv, turn: int, player: str, majors_only: bool = True, only=None) -> list:
    """The declarations this player may make now (diplomacy.dow_options, 9.4), as options "by|target"."""
    out = []
    for o in DIP.event_dow_options(gv, turn, player):
        if o["cost"] is None or (majors_only and o["minor"]) or (only and o["target"] not in only):
            continue
        out.append({"value": f"{o['by']}|{o['target']}", "label": f"{DIP.NAMES.get(o['by'], o['by'])} against {DIP.NAMES.get(o['target'], o['target'])}"})
    return out


def free_war(port, player: str, value: str, card: str) -> dict:
    """A declaration of war at no cost (9.4): the war, and a minor's influence barred, as in the War Segment."""
    by, tgt = value.split("|")
    gv = port.gv()
    DIP._set_relation(gv, by, tgt, "war")
    if tgt in DIP.MINORS:
        e = _entry(gv, tgt)
        infl = dict(_mstate(gv, tgt)["infl"])
        infl[player] = 0
        e["infl"] = infl
        e["banned"] = sorted(set(e.get("banned") or []) | {player})
    other = DIP.muslim_other(gv, by, tgt)
    if other:                                              # 9.4, special case a): asked to the Muslim
        MN.ask(gv, {"kind": "join", "player": "muslim", "by": other, "target": by})
    port.save_gv(gv)
    port.log("tm_dow", {"faction": player, "wars": [{"by": DIP.NAMES.get(by, by), "target": DIP.NAMES.get(tgt, tgt)}], "cost": 0,
                        "paid": [], "war_preparations": False, "free": card})
    return {"by": by, "target": tgt}


def _minor_step4(port, player: str, war: Optional[dict]) -> Optional[dict]:
    """9.4 step 4 after a free declaration of war on a minor: its diplomatic status among
    the Activate players but the declarer (d6 + influence; ties to the higher on the
    table's list), then the winner's choice, Intervention or Isolation (a form he answers).
    Nothing when the war was not on a minor, or nobody may compete (resolved at once)."""
    if not war or war["target"] not in DIP.MINORS:
        return None
    m = war["target"]
    L = DIP.MINOR_LINES[m]
    gv = port.gv()
    comps = [q for q in L["act"] if q != player and q not in MN.out_of_table(gv, m)]
    infl = _mstate(gv, m)["infl"]
    if not comps:
        _entry(gv, m)["resolved"] = True
        port.save_gv(gv)
        port.log("tm_minor_dow_resolved", {"minor": DIP.NAMES[m], "rolls": [], "winner": None, "declarer": player})
        return None
    dice = port.roll(len(comps), f"TM 9.4 intervention in {DIP.NAMES[m]}")
    rolls = [{"faction": q, "die": dice[i], "infl": infl.get(q, 0), "total": dice[i] + infl.get(q, 0)} for i, q in enumerate(comps)]
    best = max(r["total"] for r in rolls)
    winner = next(q for q in L["act"] if any(r["faction"] == q and r["total"] == best for r in rolls))
    port.log("tm_minor_dow_resolved", {"minor": DIP.NAMES[m], "rolls": rolls, "winner": winner, "declarer": player})
    against = " and ".join(DIP.NAMES.get(q, q) for q in (war["by"], war.get("also")) if q)
    from .ov_war import venice_barred
    if venice_barred(gv, m, winner):                     # 20.9: no Muslim alliance with Venice during the war
        gv = port.gv()
        _entry(gv, m)["resolved"] = True
        port.save_gv(gv)
        port.log("tm_minor_intervention", {"faction": winner, "minor": DIP.NAMES[m], "intervene": False,
                                           "against": against, "spaces": [], "barred": True})
        return None
    only = DIP.isolation_only(port.gv(), port.turn(), winner, war["by"])
    return _form(f"{DIP.NAMES[m]}: intervention (9.4)", [_pick("choice", f"{PNAME[winner]} won the status check", ([] if only else [
        {"value": "intervene", "label": f"Intervention: {DIP.NAMES[m]} becomes your ally, at war with {against}"}]) + [
        {"value": "isolate", "label": f"Isolation: {DIP.NAMES[m]} stays inactive, alone against {against}"}])],
        text=(only + " " if only else "") + "Either way everybody loses their influence on it this turn."
             + (" Until Muley Hacén Seizes Zahara only North Africa goes to war, not the Nasrids (9.4)."
                if DIP.na_only(gv, m, winner, (war["by"], war.get("also"))) else "")) | {
        "who": winner, "data": {"step": "intervene", "minor": m, "winner": winner, "by": war["by"],
                                **({"also": war["also"]} if war.get("also") else {})}}


def _intervene_finish(port, p, answers) -> None:
    """The winner's answer to _minor_step4."""
    dt = p["data"]
    m, winner = dt["minor"], dt["winner"]
    yes = _chosen(answers, _field(p, "choice"))[0] == "intervene"
    if yes and DIP.isolation_only(port.gv(), port.turn(), winner, dt["by"]):      # a question of before the ruling
        raise Refused(DIP.isolation_only(port.gv(), port.turn(), winner, dt["by"]))
    gv, moved, displaced = port.gv(), [], []
    spared = yes and DIP.na_only(gv, m, winner, (dt["by"], dt.get("also")))
    if yes:
        # also: Holy War declared with both Muslim powers (9.4 b)
        gv, moved, displaced = DIP.intervention(gv, port.turn(), m, winner, dt["by"], dt.get("also"))
    _entry(gv, m)["resolved"] = True
    port.save_gv(gv)
    port.log("tm_minor_intervention", {"faction": winner, "minor": DIP.NAMES[m], "intervene": yes,
                                       "against": " and ".join(DIP.NAMES.get(q, q) for q in (dt["by"], dt.get("also")) if q),
                                       "spaces": moved,
                                       **({"displaced": displaced} if displaced else {}), **({"na_only": True} if spared else {})})
    return None


# the choices 9.4 and 21.2 leave to a player in the middle of something else (minors.ask):
# the free war of a power at war with a minor just activated, and the Muslim's other power
# in a war declared by an event. Asked here, one by one, when the panel is free.
def _dipl_ask_begin(port, player):
    gv = port.gv()
    todo = list(gv.get(MN.ASKS) or [])
    if not todo:
        return None
    it = todo.pop(next((i for i, x in enumerate(todo) if x.get("player") == player), 0))
    gv[MN.ASKS] = todo
    by, tgt = it["by"], it["target"]
    names = DIP.NAMES.get(by, by), DIP.NAMES.get(tgt, tgt)
    yes_no = lambda yes, no: [{"value": "yes", "label": yes}, {"value": "no", "label": no}]
    if it["kind"] == "join":
        port.save_gv(gv)
        if DIP.relation(gv, by, tgt) in ("war", "allied"):
            return None
        return _form("Declaration of war (9.4)", [_pick("war", f"{names[1]} declared war on one of your powers", yes_no(
            f"Bring {names[0]} into the war too, for free", f"Leave {names[0]} out of it"))]) | {"who": it["player"], "data": {"ask": it}}
    m = it["minor"]
    if DIP.relation(gv, by, tgt) == "war" or MN.ally_power(m, gv, _mstate(gv, m)) != tgt:
        port.save_gv(gv)                                   # at war already, or the minor's ally changed meanwhile
        return None
    if not DIP.may_declare(gv, port.turn(), by, tgt):
        return _dipl_ask_stay_out(port, gv, it)
    port.save_gv(gv)
    return _form(f"{_mname(m)} activated (21.2)", [_pick("war", f"{names[0]} was at war with {_mname(m)}, now allied to {names[1]}", yes_no(
        f"Declare war on {names[1]} for free", f"No war: the units of {names[0]} leave the spaces {_mname(m)} controlled (12.5)"))]) \
        | {"who": it["player"], "data": {"ask": it}}


def _dipl_ask_stay_out(port, gv, it) -> None:
    out = MN.leave_spaces(gv, port.turn(), it["by"], it.get("spaces") or [])
    port.save_gv(gv)
    port.log("tm_event", {"nid": MN.ASK_NID, "player": it["player"], "note": f"no war on {DIP.NAMES.get(it['target'], it['target'])}",
                          **({"displaced": out} if out else {})})
    return None


def _dipl_ask_finish(port, player, p, answers):
    it = p["data"]["ask"]
    yes = _chosen(answers, _field(p, "war"))[0] == "yes"
    gv = port.gv()
    if it["kind"] == "join":
        if yes:
            DIP._set_relation(gv, it["by"], it["target"], "war")
            port.save_gv(gv)
        port.log("tm_dow_muslim_join", {"faction": "muslim", "join": yes, "power": DIP.NAMES[it["by"]], "against": DIP.NAMES[it["target"]]})
        return None
    if yes:
        free_war(port, it["player"], f"{it['by']}|{it['target']}", MN.ASK_NAME)
        return None
    return _dipl_ask_stay_out(port, gv, it)


# 21.7, Enemy of Islam: the Muslim takes Rome (rome.py queues it): every minor power's status
# checked in random order, all competing (as with the Sultanate of Fez) and the Muslim's
# markers at 0; those already resolved this turn from their starting boxes.
ROME_CHECKS = "21.7/rome"
ROME_CHECKS_NAME = "The Muslim takes Rome"
_ROME_TODO = "tm_rome_checks"


def _rome_checks_begin(port, player):
    gv = port.gv()
    todo = [m for m in MN.MINORS if not (m == "naples" and gv.get("naples_dissolved"))]
    todo = list(getattr(port, "shuffled", lambda items, why: items)(todo, "TM 21.7 the Muslim takes Rome: the order of the minor powers"))
    for m in todo:
        st = _mstate(gv, m)
        e = _entry(gv, m)
        e["infl"] = dict(st["init"] if st["resolved"] else st["infl"], muslim=0)
        e["resolved"] = False
        e.pop("checked", None)                         # 21.6: "except for the fall of Rome"
    gv[_ROME_TODO] = todo
    port.save_gv(gv)
    return _rome_checks_next(port)


def _rome_checks_next(port):
    while True:
        gv = port.gv()
        todo = list(gv.get(_ROME_TODO) or [])
        if not todo:
            gv.pop(_ROME_TODO, None)
            port.save_gv(gv)
            return None
        m = todo.pop(0)
        gv[_ROME_TODO] = todo
        port.save_gv(gv)
        j = check(port, m, "curia" if m == "papacy" else "all", None)      # the Papacy's markers then go to their boxes
        if m != "papacy" or not j:
            continue
        gv = port.gv()
        gv["papacy_ally_exile"] = MN.papacy_ally(gv)       # the Pope is in exile, with the ally of this check
        port.save_gv(gv)
        left = [x for x in todo if x in ITALIAN]
        form = _two_moves_form(port, j["winner"], "The Muslim takes Rome: two influence moves", left) if left else None
        if form:                                           # its winner's two influence moves, where they still count
            return form


def _rome_checks_finish(port, player, p, answers):
    _two_moves_finish(port, ROME_CHECKS, p, answers)
    return _rome_checks_next(port)


HANDLERS[ROME_CHECKS] = H(_rome_checks_begin, _rome_checks_finish)
REGISTRY[ROME_CHECKS] = _e("auto", "The status of every minor power checked in random order (21.7), and the influence moves of the "
                                   "Papacy's check.")
HANDLERS[MN.ASK_NID] = H(_dipl_ask_begin, _dipl_ask_finish)
HANDLERS[PL.NID] = H(PL.begin, PL.finish)
REGISTRY[PL.NID] = _e("auto", "The owner's choice of space for displaced pieces (12.5), the Great Captain home from the "
                              "Ottoman-Venetian War (20.9) and a resource's units (18.8).")
REGISTRY[MN.ASK_NID] = _e("auto", "The free declaration of war of a power at war with a minor just activated (21.2), and the Muslim's "
                                  "other power in a war declared by an event (9.4).")


def _war_field(gv, turn, player, majors_only=True, only=None, label="Declare war for free (optional)"):
    opts = war_targets(gv, turn, player, majors_only, only)
    return _pick("war", label, opts, 0, 1) if opts else None


def _declare_if(port, player, p, answers, card) -> Optional[dict]:
    f = next((f for f in p["form"]["fields"] if f["key"] == "war"), None)
    v = _chosen(answers, f) if f else []
    return free_war(port, player, v[0], card) if v else None


# TM-002 Sultanate of Fez, option b: the free war, and 4 CP unless against Spain
def _fez_war_form(port, player, p, gv):
    f = _war_field(gv, port.turn(), "muslim", label="A war for free")
    if not f:
        port.log("tm_event", {"nid": "TM-002", "player": player, "note": "no declaration of war is possible now"})
        return None
    f["min"] = 1
    return _form("Sultanate of Fez", [f]) | {"data": {"step": "war2"}}


# TM-005 Tanto Monta, option b: a card from the discard pile (6.2)
NO_RETRIEVE = {"TM-130", "TM-117"}


def _retrievable(port, player) -> list:
    """The cards of the discard pile TM-005 may take (6.2), as options."""
    return [{"value": str(c["id"]), "label": c["name"]} for c in getattr(port, "discard_pile", lambda f: [])(player)
            if c["nid"] not in NO_RETRIEVE and not c["mandatory"] and not c["mine_this_turn"]]


def _tanto_retrieve_form(port, player, p, gv):
    if not _isabella(gv):
        port.log("tm_event", {"nid": "TM-005", "player": player, "note": "Isabella has died: no card may be retrieved"})
        return None
    opts = _retrievable(port, player)
    if not opts:
        port.log("tm_event", {"nid": "TM-005", "player": player, "note": "no card in the discard pile may be retrieved"})
        return None
    return _form("Tanto Monta, Monta Tanto", [_pick("card", "Retrieve from the discard pile", sorted(opts, key=lambda o: o["label"]))],
                 text="Not the Papal Bull, The Plague, a Mandatory Event, nor a card you played this turn; "
                      "a card already played as an event this turn may not be played as an event again.") | {"data": {"step": "retrieve"}}


def _crown_card(port, player):
    """TM-008 Power of the Crown in France's hand (a Home card: everyone knows it is there)."""
    if player == "france":
        return None
    return next((c for c in getattr(port, "hand_cards", lambda f: [])("france") if c.get("nid") == "TM-008"), None)


def _tanto_retrieve(port, player, p, answers):
    cid = int(_chosen(answers, _field(p, "card"))[0])
    # a Response card answers a Headline only when it gives CP (6.1), and this option gives none
    crown = None if p.get("headline") else _crown_card(port, player)
    if crown:
        # France says whether CASTLE asks it here (Response cards management, group crown;
        # held by default: asked while it holds the card)
        from . import windows as W
        st = {"step": "t_crown", "mover": player, "to": None, "picks": [], "turn": port.turn()}
        if not W.wants(port.gv(), st, "france", lambda f, c: True):
            crown = None
    if crown:
        # TM-008, second option: "Play as a response to cancel play of the Home Card
        # Tanto Monta, Monta Tanto if it was played to retrieve a card from the discard pile."
        pile = {str(c["id"]): c["name"] for c in getattr(port, "discard_pile", lambda f: [])(player)}
        return _form("Tanto Monta, Monta Tanto", [_pick("crown", "Play Power of the Crown to cancel it?", [
            {"value": "no", "label": "No: let Spain retrieve the card"},
            {"value": "yes", "label": "Yes: Power of the Crown cancels Tanto Monta (no card retrieved)"}])],
            text=f"Spain plays Tanto Monta, Monta Tanto to retrieve {pile.get(str(cid), 'a card')} from the discard pile.") \
            | {"who": "france", "data": {"step": "crown", "card": cid, "crown": crown["id"]}}
    return _tanto_take(port, player, p, cid)


def _tanto_crown(port, player, p, answers):
    cid = int(p["data"]["card"])
    if _chosen(answers, _field(p, "crown"))[0] == "yes" and _crown_card(port, player):
        getattr(port, "play_response", lambda f, i, a: None)("france", p["data"]["crown"], "TM-005")
        port.log("tm_event", {"nid": "TM-005", "player": player,
                              "note": "cancelled by France's Power of the Crown: no card retrieved"})
        return None
    return _tanto_take(port, player, p, cid)


def _tanto_take(port, player, p, cid: int):
    name = getattr(port, "retrieve", lambda i, f: None)(cid, player)
    if name is None:
        # a used Home card, offered before it was left out of the discard pile (6.1): Spain chooses again
        return _tanto_retrieve_form(port, player, p, port.gv())
    gv, note = port.gv(), ""
    # "playing or holding that card": it may be played in this same impulse, or Headline (10)
    nid = next((c["nid"] for c in port.hand_cards(player) if c["id"] == cid), None) if getattr(port, "hand_cards", None) else None
    if nid and _grant(gv, port, player, "Tanto Monta, Monta Tanto", new_impulse=True, new_card=nid, new_card_name=name):
        port.save_gv(gv)
        note = ": play it now, or hold it and end the " + ("Headline" if p.get("headline") else "impulse")
    port.log("tm_event", {"nid": "TM-005", "player": player, "note": f"{name} retrieved from the discard pile{note}"})
    return None


# ── 12.5 Displacement, for the events that call for it ──────────────────────

def _sea_next(z: str) -> List[str]:
    out = []
    for x in mv.raw().get("seaAdjacency", []):
        if z in (x.get("a"), x.get("b")):
            out.append(x["b"] if x.get("a") == z else x["a"])
    return out


def _nearest(gv, turn: int, start: str, ok) -> Optional[str]:
    """The first by name of _nearest_all, or None."""
    return next(iter(_nearest_all(gv, turn, start, ok)), None)


def _nearest_all(gv, turn: int, start: str, ok) -> List[str]:
    """Breadth first from start, Sea Zones counting as spaces (12.5): the nearest ones, by name."""
    from collections import deque
    d = de._tm_board_def()
    b = _board(gv, turn)
    seen, q = {start} | {s for s in d["spaces"] if not b.in_play(s)}, deque([start])      # 2.4: no Berber space before Turn 4
    while q:
        layer = []
        for _ in range(len(q)):
            x = q.popleft()
            nxt = list(E.neighbours(x)) if x in d["spaces"] else []
            if x in d["spaces"]:
                nxt += d["spaces"][x].get("ports") or []
            else:
                nxt += [s for s, sp_ in d["spaces"].items() if x in (sp_.get("ports") or [])]
                nxt += _sea_next(x)                       # Sea Zone to Sea Zone: an island is not a dead end
            for y in sorted(nxt):
                if y not in seen:
                    seen.add(y)
                    q.append(y)
                    layer.append(y)
        hits = sorted(y for y in layer if y in d["spaces"] and ok(y))
        if hits:
            return hits
    return []


def _seat(gv, p: str) -> str:
    """The power whose spaces and home keys a displaced piece of p goes to: the Moriscos hold theirs
    under the Nasrid marker (20.1); the Ottomans (20.2) and the Nasrid exiles (22.1) are North African units."""
    return "nasrid" if p == "morisco" else "north_africa" if p == "ottoman" else E.major_of(gv, p) if p == "nasrid" else p


def displaced_to(gv, turn: int, sid: str, p: str, naval: bool = False, leader: Optional[str] = None) -> List[str]:
    """12.5: where a piece of power p (or this leader) displaced from sid may go: the nearest fortified spaces
    (or home keys) its own power controls, one Spain; if none, another power of its player; ships, ports.
    Never where it may not enter (spring.no_entry): Gibraltar before Zahara, the Canaries, Catalonia..."""
    d = de._tm_board_def()
    b = _board(gv, turn)
    papal_ally = MN.papacy_ally(gv)
    seat, pl = _seat(gv, p), E.player_of(E.major_of(gv, p))

    def own(x):
        c = b.controller(x)
        if p == "papacy" and papal_ally and d["spaces"][x].get("home") == p and b.player_of(c) == papal_ally:
            return True                                # 21.7: the Papal homes carry the ally's markers
        return c == seat or (pl == "spain" and b.player_of(c) == "spain")

    def mine(x):                                       # Portugal and the Beltranejos not after Alcaçovas (20.4)
        c = E.holder(gv, b.controller(x))
        return own(x) or (pl is not None and E.player_of(c) == pl and E.friendly(gv, p, c))

    from . import spring as SP

    def ok(x):
        return is_port(x) if naval else not SP.no_entry(gv, sid, x, *(((), [leader]) if leader else ([p],))) and (
            E.fortified(gv, x) or (d["spaces"][x].get("type") == "key" and d["spaces"][x].get("home")))
    return _nearest_all(gv, turn, sid, lambda x: own(x) and ok(x)) or _nearest_all(gv, turn, sid, lambda x: mine(x) and ok(x))


def displace(gv, turn: int, sid: str, powers) -> List[str]:
    """In place: the units and leaders of these powers in sid go to the nearest fortified space (or home key)
    their own power controls (12.5; one Spain), or, if it has none, another power of their player; naval ones to
    the nearest port (displaced_to). Those with nowhere to go stay, and are said. With more than one lawful
    place their owner is asked (placement.py)."""
    d = de._tm_board_def()
    out, went = [], []
    for m in [m for m in _ms(gv) if m.get("space") == sid and m.get("kind") in ("unit", "leader")]:
        p = E._power(m)
        if p not in powers:
            continue
        naval = (m.get("kind") == "unit" and (d["catalog"].get(m.get("ctype")) or {}).get("unit") == "ns") or \
                (m.get("kind") == "leader" and (d["leaders"].get(m.get("id")) or {}).get("naval"))
        hits = displaced_to(gv, turn, sid, p, bool(naval), m.get("id") if m.get("kind") == "leader" else None)
        to = hits[0] if hits else None
        what = (d["leaders"].get(m.get("id")) or {}).get("name", m.get("id")) if m.get("kind") == "leader" \
            else mv.cls_short(sp_cls(m), int(m.get("v") or 1))
        if to:
            went.append((m, p, bool(naval), hits))
            m["space"] = to
            out.append(f"{what} to {mv.place_name(to)}")
        else:
            out.append(f"{what} has nowhere to go (stays in {mv.place_name(sid)})")
    ask_displaced(gv, turn, sid, went)
    return out


def leave_surrendered(gv, turn: int, power: str, handed: dict) -> List[str]:
    """In place, 22.1: the units of the allies of a power that surrenders, its player's other power among them,
    are displaced (12.5) from the spaces that change hands (handed: {space: its new controller}), at war with
    that one or not (the owner's ruling of 27 Dec 2026). Before the surrender is marked; not the Moriscos,
    who stay in the Nasrids' place."""
    pl, out = E.player_of(power), []
    for sid, to in handed.items():
        go = [q for q in _others_at(gv, sid, (power, "morisco")) if E.power_player(gv, q) not in (None, E.player_of(to))
              and (E.power_player(gv, q) == pl or E.friendly(gv, q, power))]
        out += [f"{mv.place_name(sid)}: {x}" for x in (displace(gv, turn, sid, go) if go else [])]
    return out


def ask_displaced(gv, turn: int, sid: str, went: list) -> None:
    """12.5: each power's displaced land pieces, and its naval ones, together: "the nearest fortified space
    controlled by their power or ... a controlled home key", the owner's choice (the ruling of 25 Dec 2026,
    MOVE-28). went: [(marker already moved, power, naval, the nearest spaces)]."""
    from . import winter_home as WH
    groups = {}
    for m, p, naval, hits in went:                    # Ferdinand apart when the Canaries are near (21.8)
        groups.setdefault((p, naval, m["space"], tuple(hits)), []).append((m, hits))
    for (p, naval, to, _hits), rows in groups.items():
        keys = [] if naval else WH.home_keys(gv, turn, _seat(gv, p))
        units = {}
        for m, _h in rows:
            if m.get("kind") == "unit" and sp_cls(m):
                units[sp_cls(m)] = units.get(sp_cls(m), 0) + int(m.get("v") or 1)
        PL.ask(gv, E.power_player(gv, p), p, sid, to, [x for x in rows[0][1] + keys if x != sid], units,
               [m["id"] for m, _h in rows if m.get("kind") == "leader"])


def _others_at(gv, sid: str, own) -> List[str]:
    """The powers, other than own, with units (land or naval) or leaders in a space."""
    return sorted({E._power(m) for m in _ms(gv) if m.get("space") == sid and m.get("kind") in ("unit", "leader")
                   and E._power(m) and E._power(m) not in own})


def separate_at_war(gv, turn: int, a: str, b: str, spare=()) -> List[str]:
    """In place: two powers now at war (9.4 Intervention, and the events that put allies at
    war: TM-037, Ferrante's Naples), "If units from those powers share a space, displace all
    units that are not in a space their power controls (12.5)": the units of these two powers and
    of their minor allies (21.3), one Spain; never those of another power of their players, whose
    wars and sieges were there already (Granada under siege when TM-037 is played). The space's
    controller is read by player. Sea Zones are not spaces: ships there fight (9.4, "fight an
    immediate naval battle"). spare: spaces left as they are. Lines for the journal, "place: what to where"."""
    d = de._tm_board_def()
    fam = lambda q: "spain" if q in SPANISH else q
    who = lambda q: fam(E.major_of(gv, q) or q)
    a, b = fam(a), fam(b)
    if a == b:
        return []
    bd = _board(gv, turn)
    out = []
    for s in sorted({m.get("space") for m in _ms(gv) if m.get("kind") in ("unit", "leader") and m.get("space") in d["spaces"]}):
        here = {E._power(m) for m in _ms(gv) if m.get("space") == s and m.get("kind") in ("unit", "leader")} - {None}
        if s in spare or not {a, b} <= {who(q) for q in here}:
            continue
        owner = E.player_of(who(bd.controller(s))) if bd.controller(s) else None
        go = sorted(q for q in here if who(q) in (a, b) and (owner is None or E.player_of(who(q)) != owner))
        if go:
            out += [f"{mv.place_name(s)}: {x}" for x in displace(gv, turn, s, go)]
    return out


def separate_new_war(gv, turn: int, a: str, b: str) -> List[str]:
    """In place: the same for a war that opens on the map (TM-022 between Spain and the Nasrids; the Muslim
    takes Rome, 21.7; the owner's ruling of 26 Dec 2026): never a siege in progress."""
    return separate_at_war(gv, turn, a, b, spare=E.sieges(gv))


# ── the cards with rules of their own ───────────────────────────────────────

SPANISH = ("castile", "aragon", "spain")


# TM-022 Muley Hacen Seizes Zahara (20.1)
def _zahara(port, player):
    gv = port.gv()
    turn = port.turn()
    rep = {"nid": "TM-022", "player": player, "units": [], "control": ["Zahara"]}
    gone = [m for m in _ms(gv) if m.get("space") == "zahara" and m.get("kind") == "unit" and E._power(m) in SPANISH]
    if gone:
        gv["tm_markers"] = [m for m in _ms(gv) if m not in gone]
        rep["eliminated"] = f"{sum(int(m.get('v') or 1) for m in gone)} Spanish unit(s) in Zahara"
    others = sorted({E._power(m) for m in _ms(gv) if m.get("space") == "zahara" and m.get("kind") in ("unit", "leader")
                     and E._power(m) not in ("nasrid",) + SPANISH})
    if others:
        rep["displaced"] = displace(gv, turn, "zahara", others)
    caught = [m for m in _ms(gv) if m.get("space") == "zahara" and m.get("kind") == "leader" and E._power(m) in SPANISH]
    if caught:                                           # captured, with the VP of a first one (the owner's ruling, 26 Dec 2026)
        rep["note"] = f"{', '.join(mv.item_name(m) for m in caught)} captured by the Muslim in Zahara"
        gv = E.capture(gv, [m["id"] for m in caught], "muslim")
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), "zahara", "nasrid")
    from . import set_aside as SA
    back = SA.release(_ms(gv), "zahara")      # the Nasrid 4 set aside at the start (Scenario Book)
    # the 4 regulars from the counters the pool has (that 4, 17.1), not four 1s it may lack
    from . import spring as SP
    cls = "nasrid|inf|R"
    have = sum(int(m.get("v") or 1) for m in _ms(gv) if m.get("kind") == "unit" and m.get("space") == "zahara" and SP._cls(m) == cls)
    nxt = SP.remake_in_pool(_ms(gv), cls, "zahara", have + 4)
    if nxt is not None:
        _ms(gv)[:] = nxt
    else:                       # what the pool lacks is not received (5.3; EventPort.save_gv)
        _add_units(gv, "zahara", "nasrid.inf.1", 4, "R")
    rep["units"].append("the 4 Nasrid regulars in Zahara")
    if back:
        rep["units"].append(f"back to the force pool: {SA.note(back)}")
    if _vp(gv, "muslim", "vp_zahara", "Muley Hacén seizes Zahara (1 VP)", 1):
        rep["vp"] = 1
    apart = separate_new_war(gv, turn, "spain", "nasrid")      # allies until now (9.4, 12.5)
    if apart:
        rep["displaced"] = list(rep.get("displaced") or []) + apart
    from . import naval as NV
    NV.war_broke_out(gv, "spain", "nasrid")           # 9.4: their fleets in the same Sea Zone fight at once
    port.save_gv(gv)
    port.log("tm_event", rep)
    return None


# TM-118 Treaty of Barcelona 1493 (20.7)
def barcelona_problem(gv: dict, turn: int) -> Optional[str]:
    if (gv or {}).get("treaty_barcelona"):
        return "The Treaty of Barcelona is signed already"
    if turn == 1 or (gv or {}).get("naples_dissolved"):
        return "the Treaty cannot be signed on Turn 1 nor after the Death of Ferrante of Naples (20.7)"
    return None


def barcelona_apply(gv: dict, turn: int, rep: dict, by_event: bool = True) -> dict:
    """The Treaty of Barcelona signed by its event (b) or by France (a): Roussillon to
    Aragon, the home spaces given back with their VP, and peace between Spain and
    France. Ferdinand to Barcelona is the card's own text (TM-118): only by_event (20.7)."""
    d = de._tm_board_def()
    b = _board(gv, turn)
    # Ferdinand to Barcelona, even captive; to Zaragoza if Spain does not hold Barcelona; else he stays
    fer = next((m for m in _ms(gv) if m.get("kind") == "leader" and m.get("id") in ("ferdinand", "ferdinand_aragon")), None)
    to = next((s for s in ("barcelona", "zaragoza") if b.player_of(b.controller(s)) == "spain"), None)
    if by_event and fer is not None and to:
        rep["ferdinand"] = mv.place_name(to)
        fer["space"] = to
    # Roussillon to Aragon, the non-Spanish units displaced: once every space of the treaty has changed hands,
    # so that none about to be given back is anybody's refuge (12.5)
    rous, leaving = [], []
    for s in ("perpignan", "ceret"):
        # "all spaces in Roussillon controlled by France": with a French marker; Catalonia keeps its
        # own (the owner's ruling of 25 Dec 2026, POWERS-B-10)
        if b.controller(s) == "france":
            pw = sorted({E._power(m) for m in _ms(gv) if m.get("space") == s and m.get("kind") in ("unit", "leader")
                         and E.player_of(E._power(m)) != "spain"})
            de._tm_set_control(gv["tm_markers"], d, s, "aragon")
            leaving.append((s, pw))
            rous.append(mv.place_name(s))
    rep["roussillon"] = rous
    # the home spaces each still holds of the other are given back; the difference in VP
    b = _board(gv, turn)
    from .alcacovas import counts
    worth = lambda sid: counts(gv, sid)
    returned = {"spain": [], "france": []}
    for sid in d["spaces"]:
        homes = b.homes(sid)                          # the Nasrid ones are Castile's after the surrender (22.1)
        holder = b.player_of(b.controller(sid))
        if "france" in homes and holder == "spain":
            back, frm = "france", "spain"
        elif set(homes) & {"castile", "aragon"} and b.controller(sid) == "france":
            back, frm = next(h for h in homes if h in ("castile", "aragon")), "france"
        else:
            continue
        pw = sorted({E._power(m) for m in _ms(gv) if m.get("space") == sid and m.get("kind") in ("unit", "leader")
                     and E.player_of(E._power(m)) == frm})
        de._tm_set_control(gv["tm_markers"], d, sid, back)
        leaving.append((sid, pw))
        returned[frm].append(sid)
    for sid, pw in leaving:
        if pw:
            rep.setdefault("displaced", []).extend(displace(gv, turn, sid, pw))
    rep["returned"] = {q: [mv.place_name(x) for x in v] for q, v in returned.items() if v}
    ns, nf = sum(1 for x in returned["spain"] if worth(x)), sum(1 for x in returned["france"] if worth(x))
    if ns != nf:
        win = "spain" if ns > nf else "france"
        de._tm_add_vp(gv, win, [{"type": "vp_barcelona", "label": "Treaty of Barcelona: spaces returned", "vp": abs(ns - nf)}])
        rep["vp"], rep["vp_to"] = abs(ns - nf), win
    if DIP.relation(gv, "france", "spain") == "war":
        DIP._set_relation(gv, "france", "spain", None)
        rep["peace"] = True
        from . import sieges as SG           # no enemy besieges (2.2, 15): as at Alcaçovas (the owner's ruling of 26 Dec 2026)
        gv, ends = SG.peace(gv, turn, "france", "spain")
        if ends:
            rep["sieges"] = ends             # for the caller to journal
    return gv


def _barcelona(port, player):
    gv = port.gv()
    turn = port.turn()
    rep = {"nid": "TM-118", "player": player}
    why = barcelona_problem({k: v for k, v in gv.items() if k != "treaty_barcelona"}, turn)
    if why:
        rep["note"] = why
        port.log("tm_event", rep)
        return None
    gv = barcelona_apply(gv, turn, rep)
    ends = rep.pop("sieges", [])
    port.save_gv(gv)
    port.log("tm_event", rep)
    for ev in ends:
        port.log("tm_siege_end", ev)
    return None


# TM-130 Papal Bull: Excommunication or Crusade ("if you control the Papacy": its ally, or the Muslim
# with Borgia and Alexander VI, 21.7)
def _muslim_ally_of(gv, q: str) -> bool:
    return any(DIP.relation(gv, q, m) == "allied" for m in ("nasrid", "north_africa"))


NOT_THE_PAPACY = "the events are only for the player who controls the Papacy"


def _bull(port, player):
    gv = port.gv()
    if BG.papal_player(gv) != player:
        port.log("tm_event", {"nid": "TM-130", "player": player, "note": NOT_THE_PAPACY})
        return None
    excom = [q for q in CHRISTIAN if q != player and (_muslim_ally_of(gv, q) or DIP.relation(gv, q, "papacy") == "war")]
    muslim_allied = any(_muslim_ally_of(gv, q) for q in CHRISTIAN)
    wars = war_targets(gv, port.turn(), player, only=("nasrid", "north_africa"))
    opts = []
    if excom:
        opts.append({"value": "excom", "label": "Bull of Excommunication: a card of a Christian player's hand discarded"})
    if wars or muslim_allied:
        opts.append({"value": "crusade", "label": "Bull of Crusade: a free war on a Muslim power and/or a card of the Muslim's hand discarded"})
    if not opts:
        port.log("tm_event", {"nid": "TM-130", "player": player,
                              "note": "no Christian player allied to the Muslim or at war with the Papacy, and no Crusade possible"})
        return None
    fields = [_pick("bull", "Bull", opts)]
    if excom:
        fields.append(_pick("target", "Excommunicate (allied to the Muslim or at war with the Papacy)",
                            [{"value": q, "label": PNAME[q]} for q in excom], 0, 1))
    if wars:
        fields.append(_pick("war", "Crusade: declare war for free (optional)", wars, 0, 1))
    if muslim_allied:
        fields.append(_pick("mdiscard", "Crusade: discard a card of the Muslim's hand (he is allied with a Christian player)",
                            [{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}], 0, 1))
    return _form("Papal Bull", fields, text="The card is discarded at random from the hand (never seen by you).")


def _random_discard(port, faction: str) -> bool:
    cid = getattr(port, "random_card", lambda f: None)(faction)
    if not cid:
        return False
    port.discard_card(faction, cid)
    return True


def _bull_finish(port, player, p, answers):
    keys = [f["key"] for f in p["form"]["fields"]]
    which = _chosen(answers, _field(p, "bull"))[0]
    rep = {"nid": "TM-130", "player": player}
    if which == "excom":
        t = _chosen(answers, _field(p, "target")) if "target" in keys else []
        if not t:
            raise Refused("Choose the Christian player to excommunicate")
        rep["excommunicated"] = t[0]
        rep["discarded"] = _random_discard(port, t[0])
    else:
        if "war" in keys:
            w = _declare_if(port, player, p, answers, "Papal Bull (Crusade)")
            if w:
                rep["war"] = DIP.NAMES.get(w["target"], w["target"])
        if "mdiscard" in keys and (_chosen(answers, _field(p, "mdiscard")) or ["no"])[0] == "yes":
            rep["discarded"] = _random_discard(port, "muslim")
            rep["excommunicated"] = "muslim"
    port.log("tm_event", rep)
    return None


HANDLERS.update({"TM-022": H(_zahara), "TM-118": H(_barcelona), "TM-130": H(_bull, _bull_finish, cp=4)})
FORCED_EVENTS |= {"TM-022"}
# 18.1: the Algiers Regency, Cisneros and Isabella's death forced in the Winter do what the card says (no card drawn)
FORCED_EVENTS |= {"TM-033", "TM-037", "TM-038"}
REGISTRY.update({
    "TM-022": _e("auto", "Zahara to the Nasrids, the 4 Nasrid regulars there, the Spanish units there eliminated and the others "
                         "displaced (12.5), the Muslim's VP; and the Reconquest's state of war."),
    "TM-118": _e("auto", "Ferdinand to Barcelona (even captive; Zaragoza if Spain does not hold Barcelona), Roussillon to Aragon "
                         "(non-Spanish units displaced), each one's home spaces held by the other given back with the difference "
                         "as Barcelona VP, and peace between Spain and France (20.7); not on Turn 1 nor after Ferrante's death."),
    "TM-130": _e("auto", "For whoever controls the Papacy: the Excommunication (a random card of a Christian player allied to the Muslim or "
                         "at war with the Papacy, discarded) or the Crusade (a free war on a Muslim power and/or a random card of an "
                         "allied Muslim's hand discarded); the 4 CP."),
    "TM-125": _e("auto", "The caravan resource that awards CP (the others back to the pool); the two Morisco regulars and up "
                            "to two Morisco Uprising markers where the Muslim chooses, moved if already on the map, each space "
                            "Nasrid (a key a home space again); their Winter effects (20.1); and their rules: the Muslim's "
                            "units, Nasrid for war and peace (the North African's side after the surrender), moving, "
                            "controlling and assaulting only into Nasrid home spaces, taking spaces for the Nasrid, the "
                            "Uprising markers as Unrest for all but the Nasrid (Spain alone removes them), besiegers moved "
                            "in Winter to the nearest Nasrid fortified space, one impulse a turn after the surrender."),
})


REGISTRY.update({
    "TM-086": _e("auto", "The leader the player chooses goes to the Turn Track; he comes back in the next Card Draw Phase "
                         "(8.1, the server: a controlled home key, fortified or strategic space)."),
    "TM-114": _e("auto", "Spain's +3 dowry for up to two daughters on the Royal Weddings table (rolled in the Weddings phase); the 2 CP."),
    "TM-023": _e("auto", "The 4 Ottoman regulars, North African control of Otranto, the units there displaced (12.5), Naples' "
                         "status check (all compete), and the 2 VP while the Muslim holds Otranto."),
    "TM-117": _e("auto", "The three Plague markers (the other two next to the first by road); no unit may enter them (warned, 13.1) "
                         "nor be built there (the action menu), and leaving them is checked (13.1)."),
    "TM-019": _e("auto", "With units of yours in the Canaries, the two Guanche units you choose (not with Bencomo) eliminated; "
                         "otherwise 5 CP only for Guanche units (built from the action menu, moved and assaulting on the map); "
                         "besides the 3 CP; "
                         "the card out of the game when no Canary space is independent."),
    "TM-111": _e("auto", "Checks Acentejo, places Bencomo (if not in play) and 3 Guanche units; the 7 CP, 5 of them for Guanche units "
                         "(built from the action menu); the card out of the game if Bencomo was already there."),
})


REGISTRY.update({
    "TM-011": _e("auto", "Either the squadron and the 2 Naos (one into a settlement if you wish) and 2 free naval moves (the action "
                         "menu); or a resource you choose from a settlement and one at random from your settlements in two Ocean "
                         "Zones, to your card, both settlements filled again, and 3 CP."),
    "TM-012": _e("auto", "Either the 8 CP, only for corsairs, squadrons, naval moves and piracy (with no marker); or the 2 regulars "
                         "or 3 militia and the Tlemcen caravan resource to your card, its space filled again."),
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


class _Named:
    """The event's journal lines carry the card's name."""
    def __init__(self, port, name):
        self.port, self.name, self.orig = port, name, None

    def __enter__(self):
        self.orig = self.port.log
        self.port.log = lambda t, d: self.orig(t, dict(d, name=d.get("name") or self.name) if t == "tm_event" else d)

    def __exit__(self, *a):
        self.port.log = self.orig


def _run(port, nid, name, player, headline) -> Optional[dict]:
    h = HANDLERS[nid]
    try:
        port.headline_now = headline              # a handler that depends on it (TM-072) reads it
    except AttributeError:
        pass
    # a Headline whose event cannot happen gives no CP either (6.2: CP "that can be used with that event");
    # in the Action Phase it is refused before it is played (deck_engine.tm_play_problem)
    unmet = bool(headline and event_problem(port.gv(), port.turn(), nid, player, headline=True))
    with _Named(port, name):
        form = h.begin(port, player)
    p = {"nid": nid, "name": name, "player": player, "headline": headline, "turn": port.turn(), "data": {},
         "level": (REGISTRY.get(nid) or {}).get("level"), **({"unmet": True} if unmet else {})}
    if form:
        _set_form(p, form)
        port.save_gv(dict(port.gv(), tm_event=p))
        port.log("tm_event_ask", {"nid": nid, "name": name, "player": p["asks"], "title": form["title"]})
        return p
    _done(port, p)
    return pending(port.gv())


def _set_form(p: dict, form: dict) -> None:
    """A form may carry who answers it (form["who"]; else the card's player) and
    data for the next step (form["data"])."""
    form = dict(form)
    p.setdefault("data", {}).update(form.pop("data", None) or {})
    p["asks"] = form.pop("who", None) or p["player"]
    p["form"] = form


def answer_words(answers) -> str:
    """The places, units and leaders an answer named, for the moderator's list of what he can undo.
    Nothing else of it: a card chosen from a hand is its player's own business."""
    d, said, units = de._tm_board_def(), [], {}
    for got in (answers or {}).values() if isinstance(answers, dict) else ():
        for v in got if isinstance(got, list) else [got]:
            bits = str(v).split("|")
            if len(bits) == 4:                                   # power|unit|face|which one
                units["|".join(bits[:3])] = units.get("|".join(bits[:3]), 0) + 1
            elif bits[-1] in d["spaces"]:
                said.append(mv.place_name(bits[-1]))
            elif bits[-1] in d["leaders"]:
                said.append(_leader_name(bits[-1]))
            elif bits == [NO_MOVE]:
                said.append("back, or none")
    return ", ".join([f"{n} {mv.cls_label(c)}" for c, n in units.items()] + said)


def asks(p: dict) -> Optional[str]:
    return (p or {}).get("asks") or (p or {}).get("player")


# 18.7, 17.4: a Nao damaged on the way home with two resources delivers one; its owner says which, and the
# other goes to the discard pile (the owner's ruling of 26 Dec 2026). Queued by winter_fleet.apply.
CARGO_NID, CARGO_KEY, CARGO_NAME = "18.7/cargo", "tm_cargo_asks", "A damaged Nao comes home"


def ask_cargo(gv: dict, cargo: list) -> None:
    """In place: [{player, nao, ids}] noted, one question each."""
    gv[CARGO_KEY] = list(gv.get(CARGO_KEY) or []) + cargo
    gv["tm_event_queue"] = list(gv.get("tm_event_queue") or []) + [
        {"nid": CARGO_NID, "name": CARGO_NAME, "player": c["player"], "headline": False} for c in cargo]


def _cargo_begin(port, player):
    gv = port.gv()
    todo = list(gv.get(CARGO_KEY) or [])
    it = next((x for x in todo if x.get("player") == player), None)
    if it is None:
        return None
    todo.remove(it)
    gv[CARGO_KEY] = todo
    port.save_gv(gv)
    return _form(CARGO_NAME, [_hand_pick("keep", f"{it['nao']} is damaged and brings one resource: the one it delivers",
                                         player, only=it["ids"], resources=True)],
                 text="The other one is discarded.") | {"who": player, "data": {"cargo": it}}


def _cargo_finish(port, player, p, answers):
    ids = p["data"]["cargo"]["ids"]
    held = [i for i in ids if i in {c["id"] for c in port.payables(player)}]
    # a game saved before the turn waited for this answer: one of the two was used, and that is the one delivered
    keep = _hand_chosen(port, p, answers, "keep")[0] if len(held) == len(ids) else None
    for i in held:
        if i != keep:
            port.discard_payable(player, i)
    if keep is not None:
        port.reveal_resource(player, keep)
    port.log("tm_event", {"nid": CARGO_NID, "player": player, "note": f"{p['data']['cargo']['nao']}, damaged, delivers one resource; the other is discarded"})
    return None


HANDLERS[CARGO_NID] = H(_cargo_begin, _cargo_finish)
REGISTRY[CARGO_NID] = _e("auto", "A Nao damaged on its way home in the Winter with two resources: its owner chooses the one it delivers.")

OWN_QUEUE = (MN.ASK_NID, ROME_CHECKS, PL.NID, CARGO_NID)      # what CASTLE itself queues outside an event


def pump(port) -> None:
    """What was left for the panel outside any event (minors.ask, rome.py), once nothing waits there."""
    gv = port.gv()
    q = list(gv.get("tm_event_queue") or [])
    if pending(gv) or not q or (q[0] or {}).get("nid") not in OWN_QUEUE:
        return
    nxt = q.pop(0)
    port.save_gv(dict(gv, tm_event_queue=q))
    _run(port, nxt["nid"], nxt["name"], nxt["player"], nxt.get("headline", False))


def _done(port, p: dict) -> None:
    h = HANDLERS[p["nid"]]
    cp = h.cp(p["player"], p) if callable(h.cp) else h.cp
    if p.get("unmet"):
        cp = None
    gv = port.gv()
    gv.pop("tm_event", None)
    q = list(gv.get("tm_event_queue") or [])
    nxt = q.pop(0) if q else None
    gv["tm_event_queue"] = q
    port.save_gv(gv)
    if cp is not None:                       # a headline's CP go to its impulse (10)
        setter = getattr(port, "event_cp", None)
        if setter:
            setter(p["player"], int(cp))
    if nxt:
        _run(port, nxt["nid"], nxt["name"], nxt["player"], nxt.get("headline", False))


def answer(port, by: str, answers: dict, moderator: bool = False) -> Optional[dict]:
    p = pending(port.gv())
    if not p:
        raise Refused("No event is waiting")
    if by != asks(p) and not moderator:
        raise Refused(f"{PNAME.get(asks(p), asks(p))} answers this event")
    p = copy.deepcopy(p)
    with _Named(port, p.get("name")):
        form = HANDLERS[p["nid"]].finish(port, p["player"], p, answers or {})
    if form:
        _set_form(p, form)
        port.save_gv(dict(port.gv(), tm_event=p))
        return p
    _done(port, p)
    return pending(port.gv())


def skip(port, by: str, moderator: bool = False) -> Optional[dict]:
    """The event is resolved by hand instead."""
    p = pending(port.gv())
    if not p:
        raise Refused("No event is waiting")
    if by != asks(p) and not moderator:
        raise Refused(f"{PNAME.get(asks(p), asks(p))} decides this event")
    port.log("tm_event_by_hand", {"nid": p["nid"], "name": p["name"], "player": p["player"]})
    gv = port.gv()
    gv.pop("tm_event", None)
    surrender_by_hand(gv, [p])
    q = list(gv.get("tm_event_queue") or [])
    nxt = q.pop(0) if q else None
    gv["tm_event_queue"] = q
    port.save_gv(gv)
    if nxt:
        _run(port, nxt["nid"], nxt["name"], nxt["player"], nxt.get("headline", False))
    return pending(port.gv())


# the marks of the cards completed after batch 12
REGISTRY.update({
    "TM-002": _e("auto", "Either the units, the influence and the status check (all compete); or the free declaration of war "
                         "(only the legal ones, 9.4) and 4 CP unless it is against Spain."),
    "TM-005": _e("auto", "Either Ferdinand to the space chosen and 5 CP, or (Isabella alive) the card chosen from the discard pile "
                         "(not the Papal Bull, The Plague, a Mandatory Event, nor one you played this turn); a card already played "
                         "as an event this turn is refused as an event again (6.2). As a Headline too, the card may be "
                         "played in it or held."),
    "TM-008": _e("auto", "Either a house's loyalty, the 2 regulars and the cavalry (at home or on a foreign war card); or, as a "
                         "response, France is asked when Spain plays Tanto Monta to retrieve a card, and cancels it."),
    "TM-062": _e("auto", "Cancels a card in the battle windows, and in the Action Phase any card another player plays as an "
                         "event or for its CP, if its holder set it to pause for it (in private). The cancelled card is "
                         "discarded and its impulse gives just 2 CP, which no resource extends."),
    "TM-068": _e("auto", "Unrest in Auch and the two spaces chosen next to it, Armagnac -3, two other houses -1, and France's "
                         "optional free declaration of war on Spain."),
    "TM-074": _e("auto", "Before the Headlines: the hand seen, the card kept, Espionage given and its limits. In the Action "
                         "Phase: the opponent's hand shown to the player, 3 cards and 1 resource drawn, 2 cards discarded."),
    "TM-007": _e("auto", "Either the 4 Aragonese units (one of each type but regulars), or the move of a Spanish single-leader "
                         "formation from a home key by the Spring Deployment rules (more than 5 by sea, a chain of Mediterranean "
                         "Sea Zones, past other powers' fleets) and the 2 CP."),
    "TM-010": _e("auto", "Either the cavalry and the regular or 2 militia with a French leader; or the move of a French single-leader "
                         "formation from a home key by the Spring Deployment rules (one pass crossed), the Italian simple independent "
                         "spaces and the Papacy's spaces allied to France for the rest of the turn, and the 2 CP."),
    SPLIT_LATER: _e("auto", "Spain shows three cards to France, who keeps one (Isabella Dies, Crown of Castile Split)."),
    ALC_LATER: _e("auto", "Spain's card of war reparations to Portugal (Peace of Alcaçovas)."),
    SURRENDER: _e("auto", "The units and Boabdil to a North African home key, the other Nasrid units out of the game, and the "
                          "Morisco Uprising when Malaga or Almeria was still Nasrid (22.1)."),
    "TM-038": _e("auto", "The new ruler (Charisma, Administrative Value), 20.5's displacements (Ferdinand's stack, and each crown's "
                         "units out of the other's home spaces), the card drawn by its player, and in the next Card Draw "
                         "Phase, if Ferdinand II still rules Spain, the three cards Spain shows France (in private), who keeps one."),
    REN_LATER: _e("auto", "France's choice after Italian Renaissance's new impulse."),
    "TM-080": _e("auto", "The 2 CP and the card drawn; the next card the player plays is a brand new impulse (no out-of-turn "
                         "warning); when the impulse after it starts, France is asked whether to lower three houses for 1 VP."),
    "TM-079": _e("auto", "The Muslim's optional free declaration of war (only the legal ones), on a minor its status "
                         "check and the winner's intervention or isolation (9.4 step 4), the 6 CP, and in a field battle or "
                         "assault of that impulse one trade of a Muslim unit for an opposing one of the same type, before or "
                         "after the combat."),
    "TM-098": _e("auto", "The opponent's settlement in Zones 1 to 3 becomes yours (or is removed when your force pool has no "
                         "settlement counter left), its resource to your card, the optional free declaration of war, the 3 CP."),
    "TM-124": _e("auto", "+1 influence on an Italian minor, the optional free declaration of war (on a minor, its status "
                         "check and the winner's intervention or isolation, 9.4 step 4) first and the influence after it, "
                         "the 3 CP. In the Action Phase only: as a Headline nothing happens."),
})


# the displacement (12.5) is now the server's in these cards
REGISTRY.update({
    "TM-023": _e("auto", "The 4 Ottoman regulars, North African control of Otranto, the units there displaced (12.5), Naples' "
                         "status check (all compete), and the 2 VP while the Muslim holds Otranto."),
    "TM-037": _e("auto", "The new ruler; with Isabella dead, the enemy units in Oran and Béjaïa displaced (12.5), 2 Order units and "
                         "control in each, and Spain and North Africa at war."),
    "TM-110": _e("auto", "Checks the condition, gives Spain the third space and displaces the opposing units there (12.5); the 4 CP."),
    "TM-104": _e("auto", "A die per major power unit on La Gomera (4-6 eliminates it), the survivors displaced (12.5), 2 Guanche units, the control marker removed, the 3 CP."),
    "TM-100": _e("auto", "Castile's control, the 4 militia, half the Nasrid units eliminated (Spain's pick) and the rest displaced "
                         "(12.5), the event marker; from then on Castile's militia recruitment in Alhama (the action menu)."),
    "TM-034": _e("auto", "21.7: Naples dissolved (influence, units, control; its spaces independent), the foreign units displaced (12.5), "
                         "the case by Naples' holder (North Africa or Portugal may refuse the war and leave Naples), the division "
                         "between Spain and France with their war and units, the Treaty of Barcelona out of the game."),
})

REGISTRY["TM-120"] = _e("auto", "Borgia and 4 of your militia in your Italian space; for France, the independent Italian spaces without "
                                "troops; Borgia leaves the map in the Card Draw Phase unless Alexander VI is the Pope. With "
                                "Alexander VI and the Papacy inactive, the Muslim's play gives him the Papacy (21.7): the Papal Bull, "
                                "Borgia and seven Papal regulars in Rome (or Ravenna, or Ancona), Papal units at war with every "
                                "power and moved by the Muslim, his units warned off Papal spaces, no naval requirement for their "
                                "assaults, the Winter reinforcement of Turn 4 and the spring deployment of Turn 5; it ends when "
                                "Alexander VI dies or the Roman Curia takes it from him.")



# ── TM-053 Nobles Return Home and TM-061 Mercenary Militias outside a battle ──
# In a battle's window the server already applies them (battle.py, b_resp/a_resp);
# played as an event at any other time, they come here.
def _militia_stacks(gv, exclude=(), war: Optional[str] = None) -> list:
    """(space, power, militia) for every stack with militia on the main map (and on a Foreign War's card, war)."""
    out = []
    for sid in ([war] if war else []) + sorted(_main_spaces()):
        if sid in exclude:
            continue
        for q, f in E.land_at(gv, sid).items():
            n = sum(int(m.get("v") or 0) for m in f["units"] if de._tm_face(m) == "M")
            if n:
                out.append((sid, q, n))
    return out


def _stack_opts(stacks) -> list:
    return [{"value": f"{s}|{q}", "label": f"{mv.place_name(s)}: {mv.power_name(q)} "
                                           f"({n} militia)"} for s, q, n in stacks]


def _joint_stacks(gv, war: Optional[str] = None) -> list:
    """(space, {power: militia}) of every stack with militia: the units of friendly powers in a
    space are one stack. war: the Foreign War card being fought, whose militia count too (20.9)."""
    from .battle import _stack_of
    out: dict = {}
    for sid, q, n in _militia_stacks(gv, war=war):
        out.setdefault((sid, tuple(_stack_of(gv, sid, q))), {})[q] = n
    return [(sid, have) for (sid, _p), have in out.items()]


def _joint_opts(stacks, gv=None) -> list:
    """gv: for the stack that loses half, how many more go, if there is a single way of taking them (5.3)."""
    out = []
    for s, have in stacks:
        ways = _splits(have, math.ceil(sum(have.values()) / 2)) if gv else []
        more = sum(x["n"] for x in E.extra_losses(gv, s, [{"cls": f"{q}|inf|M", "n": k} for q, k in ways[0].items() if k])) if len(ways) == 1 else 0
        out.append({"value": f"{s}|{'+'.join(sorted(have))}", "label": f"{mv.place_name(s)}: {' + '.join(mv.power_name(q) for q in sorted(have))} "
                    f"({sum(have.values())} militia)" + (f" (⚠ {more} more lost, 5.3)" if more else "")})
    return out


def nobles_options(gv, war: Optional[str] = None) -> dict:
    """The ways to play it in a battle's window: half of a stack, and one or two of another."""
    def rows(sid, have, n):
        return [{"value": json.dumps([{"space": sid, "cls": f"{q}|inf|M", "n": k} for q, k in x.items() if k]), "space": sid,
                 "label": f"{mv.place_name(sid)}: " + _split_label(gv, sid, x)} for x in _splits(have, n)]
    stacks = _joint_stacks(gv, war)
    return {"first": [r for s, have in stacks for r in rows(s, have, math.ceil(sum(have.values()) / 2))],
            "second": [r for s, have in stacks for n in (2, 1) if sum(have.values()) >= n for r in rows(s, have, n)]}


def _nobles_begin(port, player):
    stacks = _joint_stacks(port.gv())
    if not stacks:
        port.log("tm_event", {"nid": "TM-053", "player": player, "note": "no militia on the map"})
        return None
    fields = [_pick("first", "Half its militia (rounded up) go home: the stack", _joint_opts(stacks, port.gv())),
              _pick("second", "Up to two militia from another stack (optional)", _joint_opts(stacks), 0, 1),
              _pick("n2", "How many from the other stack", [{"value": "2", "label": "2"}, {"value": "1", "label": "1"}], 0, 1)]
    return _form("Nobles Return Home", fields)


def _nobles_finish(port, player, p, answers):
    import math
    gv = port.gv()
    data = p.get("data") or {}
    takes = []                                          # [[space, {power: how many}]]
    if data.get("step") == "split":
        takes = [[sid, take or _split_of(_chosen(answers, _field(p, f"split{i}"))[0])] for i, (sid, take) in enumerate(data["takes"])]
    else:
        first = _chosen(answers, _field(p, "first"))[0]
        second = (_chosen(answers, _field(p, "second")) or [None])[0]
        n2 = next((int(x) for f in p["form"]["fields"] if f["key"] == "n2" for x in _chosen(answers, f)), 2)    # "up to two"
        if second == first:                             # in the same space too: besieger and besieged, say (28 Dec 2026)
            raise Refused("The second stack must be another one")
        ask = []
        for v, want in ((first, lambda n: math.ceil(n / 2)), (second, lambda n: min(n2, n))):
            if not v:
                continue
            sid, qs = v.split("|")
            have = {q: k for s, q, k in _militia_stacks(gv) if s == sid and q in qs.split("+")}
            ways = _splits(have, want(sum(have.values())))
            if len(ways) > 1:
                ask.append(_split_pick(gv, f"split{len(takes)}", sid, have, want(sum(have.values()))))
            takes.append([sid, None if len(ways) > 1 else ways[0]])
        if ask:                                         # a stack of several powers: which militia go
            return _form("Nobles Return Home", ask) | {"data": {"step": "split", "takes": takes}}
    lines = []
    for sid, take in takes:
        gv, extra = E.remove_units(gv, sid, [{"cls": f"{q}|inf|M", "n": k} for q, k in take.items() if k])
        if sum(take.values()):
            lines += [f"{sum(take.values())} militia removed in {mv.place_name(sid)}"] + E.extra_lines(sid, extra)
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-053", "player": player, "units": lines})
    return None


# The powers with no militia counters, and whose militia serve them: Spain's control marker (20.5), the Ottomans (20.2)
_MILITIA_OF = {"spain": ("castile", "aragon"), "ottoman": ("north_africa",)}


def _merc_spaces(gv, turn, player) -> list:
    """TM-061 first option: (space, power) where the player may add 4 militia: a
    space one of its powers controls, or one with its units not under siege; and never a space the enemy
    occupies alone (17.2), its control marker still the player's."""
    from . import sieges as SGS
    b = _board(gv, turn)
    sg = E.sieges(gv)
    out = []
    for sid in sorted(de._tm_board_def()["spaces"]):
        ctrl = b.controller(sid)
        mine = [q for q, f in E.land_at(gv, sid).items() if E.player_of(q) == player and f["units"]]
        free = [q for q in mine if not (sid in sg and q not in SGS.outside_powers(sg[sid]))]
        powers = ([ctrl] if ctrl and E.player_of(ctrl) == player else []) + [q for q in free if q != ctrl]
        powers = list(dict.fromkeys(m for q in powers for m in _MILITIA_OF.get(q, (q,))))
        out += [(sid, q) for q in powers if q in de._tm_board_def()["powers"] and calm(gv, [sid], q)]
    from .actions import _land_units                      # with units of his there it is the battle under way
    out = [(sid, q) for sid, q in out if _land_units(gv, sid, player) or _not_overrun(gv, [sid], player, q)]
    from . import foreign_war as FW                       # 20.9: a Foreign War card with a stack of his, up to its limit
    out += [(box, q) for box in FW.WARS for q in E.land_at(gv, box) if FW.independents_left(gv, box) and FW.room(gv, box, player, q)]
    return out


def _merc_begin(port, player):
    opts = _merc_spaces(port.gv(), port.turn(), player)
    if not opts:
        port.log("tm_event", {"nid": "TM-061", "player": player, "note": "no space you control nor stack of yours out of a siege, free of enemy units, Unrest and Plague"})
        return None
    return _form("Mercenary Militias", [_pick("where", "Add 4 militia of your power to",
                                              [{"value": f"{s}|{q}", "label": f"{mv.place_name(s)} ({mv.power_name(q)})"}
                                               for s, q in opts])],
                 text="Outside a field battle: the first option. (Switching an opponent's militia is played in a battle's window.)")


def _merc_finish(port, player, p, answers):
    from . import spring as SP
    sid, q = _chosen(answers, _field(p, "where"))[0].split("|")
    gv = port.gv()
    ms = E._ms(gv)
    cls = f"{q}|inf|M"
    t = sum(int(m.get("v") or 0) for m in ms if m.get("kind") == "unit" and m.get("space") == sid and SP._cls(m) == cls)
    nxt = SP._remake(ms, cls, [(sid, t + 4)])
    added = 4
    from . import foreign_war as FW
    if FW.is_war(sid) and FW.room(gv, sid, player, q) < 4:      # 20.9: up to the limit of the card
        added = max(1, FW.room(gv, sid, player, q))
        nxt = SP._remake(ms, cls, [(sid, t + added)])
    while nxt is None and added > 1:                    # as many as the pool still has
        added -= 1
        nxt = SP._remake(ms, cls, [(sid, t + added)])
    if nxt is None:
        port.log("tm_event", {"nid": "TM-061", "player": player, "note": "no militia counter left in the pool"})
        return None
    gv["tm_markers"] = nxt
    port.save_gv(gv)
    port.log("tm_event", {"nid": "TM-061", "player": player,
                          "units": [f"{added} militia in {mv.place_name(sid)}" + ("" if added == 4 else " (the limit of the card)" if FW.is_war(sid) and not FW.room(gv, sid, player, q) else " (the pool had no more)")]})
    return None


HANDLERS["TM-053"] = H(_nobles_begin, _nobles_finish)
HANDLERS["TM-061"] = H(_merc_begin, _merc_finish)
REGISTRY["TM-053"] = _e("auto", "Before a field battle or assault, in its window; at any other time as an event: half the militia "
                                "(rounded up) of the stack chosen and up to two of another.")
REGISTRY["TM-061"] = _e("auto", "In a battle's window either option; at any other time as an event, the 4 militia in a space you "
                                "control or with your units out of a siege, or on a Foreign War card with your units, up to its limit.")


# ── the event's own condition, before the card is played ────────────────────
# The owner's request of 21 Dec 2026: a player's hand offers "Play as Event" only when
# the event can happen. The resolution makes the same test (shared here, so the two agree).

def event_problem(gv: dict, turn: int, nid: Optional[str], player: Optional[str],
                  headline: bool = False) -> Optional[str]:
    """Why this card's event cannot happen now (its own "playable if"), or None."""
    if nid in ("TM-124", "TM-074") and headline:
        return ACTION_PHASE_ONLY
    if nid == "TM-130":                                  # "Events are only available if you control the Papacy"
        return None if player and BG.papal_player(gv) == player else NOT_THE_PAPACY
    if nid == "TM-128":
        return None if not player or _miscue_options(gv, player) else NO_MISCUE
    if nid == "TM-107":
        return None if gv.get("beltranejos_surrender") else "the Beltranejos have not surrendered"
    if nid == "TM-110":
        b = _board(gv, turn)
        sp = [s for s in BGA if b.player_of(b.controller(s)) == "spain"]
        na = [s for s in BGA if b.controller(s) == "nasrid"]
        return None if (len(sp) == 2 and len(na) == 1) else \
            "Spain must hold two of Baza, Guadix and Almería and the Nasrids the third"
    if nid == "TM-037":
        return None if ((gv.get("rulers") or {}).get("spain")) in ("ferdinand_ii", "cardinal_cisneros") \
            else "Isabella has not died"
    if nid == "TM-111":
        b = _board(gv, turn)
        free = all(q == "guanche" for q in E.land_at(gv, "acentejo"))
        if b.controller("acentejo") not in ("guanche", "independent", None) or not free:
            return "Acentejo is not independent and free of non-Guanche units"
        return None
    if nid in VOYAGE:
        v = VOYAGE[nid]
        naos = _voyage_naos(gv, v["who"])
        spots = [n for n, c in _colonies(gv).items() if isinstance(c, dict) and str(c.get("ocean")) == v["zone"]
                 and c.get("owner") in (None, "none")]
        if not naos or not spots:
            return (f"{PNAME[v['who']]} needs a Nao on the Exploration Map or in the Built Naos box, "
                    f"and a free settlement space in {mv.place_name(v['zone'])}")
        if not FD.counters_left(gv, turn, v["who"]):
            return f"{PNAME[v['who']]} has no settlement counter left (16.6)"
        return None
    if nid == "TM-073":
        return None if not player or _offensive_options(gv, player) else NO_OFFENSIVE
    if nid == "TM-001":
        return None if _alhambra_options(gv, turn) else NO_ALHAMBRA
    if nid == "TM-005":
        # with Isabella alive a card may be retrieved: the discard pile is not in the game's variables
        return None if _isabella(gv) or _ferdinand_to(gv, turn) else NO_FERDINAND
    if nid == "TM-071":
        return None if _desert_options(gv, turn) else NO_DESERT
    if nid == "TM-101" and player == "spain":            # the others have its 4 CP all the same
        return None if _canary_powers(gv, turn) else NO_CANARY
    if nid == "TM-072":
        n = IMP.count_for(gv.get("tm_impulse"), turn, player) if player else None
        # before the card is played its own impulse is not counted yet
        if not headline and n is not None and n >= 1:
            return "it must be played as a headline or as the first card of the Action Phase"
        return None
    if nid == "TM-084":
        if gv.get("nasrids_surrender"):
            return "the Nasrid Kingdom has surrendered"
        if not raids_source(gv, turn):
            return "no Nasrid cavalry within 2 spaces of a Spanish-controlled space (through a Nasrid space, no pass)"
        return None
    return None

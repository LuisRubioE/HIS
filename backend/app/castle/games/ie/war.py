"""Imperial Elegy: a war's declaration, its preparation and its peace (phase IE-5a and
IE-5c of docs/CASTLE_IE_REGLAS_DISENO.md; catalogue G-3 to G-5, G-11 to G-13, H-1 to
H-16, H-32 to H-43, N-4; rulebook 8.2 to 8.4, 12.17, 13.0 to 14.3, 16.0, 17.0, 33.1,
33.3, 33.5). Pure: the game's variables in, a new state and journal lines out; the
database side is war_db.py. The maneuver (stage "maneuver", H-17 to H-31) is IE-5b's
(war_moves.py), which writes war["result"] and the stage "ended".

The war lives in ie_seq["war"] (the shape shared with IE-5b, the war contract):

    attacker, n            IE-1: who declared it, in which impulse
    id                     the war's number this game (1, 2...): the choices' ids carry it
    defender               whom the attacker named (a player, Italy or a minor power)
    aim, targets           13.0: liberation | unification | conquest | italian_unification,
                           one or two spaces (a war aim marker on each); beneficiary: the
                           Italian minor of an Italian War of Unification (13.2.1)
    stage, step            declared (the War Aim Step: aim, defend, aid) -> preparation
                           (calls_att, calls_def, shift, budget) -> maneuver (IE-5b) ->
                           ended (IE-5b) -> peace (victory, treaty, national, demob, truce) ->
                           over (archived in ie_seq["wars_done"]; the war key cleared)
    primary                {"attacker": power, "defender": power}: the primary belligerents (14.1)
    sides                  {"attacker": [...], "defender": [...]}: the powers at war (their
                           allied minors fight with them: relations._expand)
    cards                  {power: {nid, name, cp}}: the cards played for the war (face up)
    initiative, turn_of, budget, passed     H-15, H-16: set when the maneuver begins
    att_spaces             the spaces the attacker controlled when it declared (16.1.3)
    result                 IE-5b: how the war ended (see victory())
    peace                  5c: {victory, options, ...} what the peace decided

What a player must choose is a choice in ie_seq["pending"], the shape of IE-6's
(end_steps.py): {"what": "choice", "id", "who", "kind": "war_...", "rule", "msg",
"options", "pick", "default", "data"}; "card": true when the answer may (or must) carry
a card from the chooser's hand ("card": instance id, checked by war_db against the hand,
P13: the options never list a hand). Answered with the action end_choice (end_db hands
the war's kinds to war_db). A displacement at the peace is IE-6's own kind "displace".

Readings where the catalogue is unclear (READINGS; a game may override them in
game_variables.ie_rules["war_readings"]); none is signed (design section 8):
  - IE-R17 `neutral_attacker_shift`: a neutral attacker shifts a defender that sits in an
    alliance "away" from it, i.e. towards committed (the literal 8.2); "none": no shift.
  - G-11 `abandon_shift`: "shift away" for a player that abandons its attacked minor ally
    is read as the same Alliance Track shift away from the attacker as 8.2 ("away"); "none".
  - H-12 `defender_card`: the defender may fight without a card ("optional": its budget is
    then its industry alone); "required": a card is needed.
  - IE-R6 `cession_unoccupied`: territorial cession gives "all" the targets (the literal
    16.2.1), or only the "occupied" ones.
  - IE-R3 `reparations_defender`: False, the literal 16.2.3 ("the attacker must occupy"):
    only an attacker that wins takes reparations.
  - IE-R36 France loses a war (33.3) when it is the losing primary belligerent of a major,
    normal or defensive victory; a negotiated peace is the moderator's to say.
  - 8.2 / 14.2: only the defenders shift, never those who join (war_settle.shifters: the
    aider, the second power attacked, the Balance of Power exception of 14.2.1).
  - 13.1 "in rebellion (rebels plus a WoI)": a space with rebels or a WoI marker
    (control.in_rebellion); a "dual home space" is a player's home space that is also
    another power's unification space (Alsace-Lorraine, Lombardy).
  - 13.2.1: the two targets of an Italian War of Unification are adjacent to each other.
"""
import copy
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from . import alliances as AL
from . import sequence as SEQ
from . import stability as STAB
from . import tables
from .control import COLONIAL_HOME, ITALIAN_MINORS, PLAYERS, Board, Control, minor_allies, real
from . import war_settle as SETTLE
from . import war_terms as TERMS
from .relations import Relations, relations

GROUP = "war"
AIMS = {"liberation": "a war of liberation (13.1)", "unification": "a war of unification (13.2)",
        "conquest": "a war of conquest (13.3)", "italian_unification": "an Italian War of Unification (13.2.1)"}
STAGES = ("declared", "preparation", "maneuver", "ended", "peace", "over")
# "balance", "secret", "budget" and "commune" are also the moments of response cards (responses.py): _cards
STEPS = {"declared": ("balance", "aim", "aid", "second"), "preparation": ("calls_att", "calls_def", "secret", "shift", "budget"),
         "peace": ("victory", "commune", "treaty", "award", "national", "demob", "free", "india", "truce")}
MAX_TARGETS = 2
EAST_MED = "east_med"
NO_WAR_ON = ("usa", "csa")                        # 12.17.1
ITALY_BUDGET = 2                                  # H-16, 15.4.1
SECOND_EMPIRE_BONUS = 1                           # 33.3: France's war budget under the Second Empire
VICTORY_OPTIONS = {"major": 2, "normal": 1, "defensive": 1, "negotiated": 1, "white": 0, "knockout": 1}
VICTORY_LABEL = {"major": "a major victory", "normal": "a normal victory", "defensive": "a defensive victory",
                 "negotiated": "a negotiated peace", "white": "a white peace", "knockout": "an ally knocked out"}
TREATY = {"territorial": ("Territorial cession", "16.2.1"), "realign": ("Realignment", "16.2.2"),
          "reparations": ("War reparations", "16.2.3"), "righteous": ("Righteous defense", "16.2.4"),
          "colonial": ("Colonial cession", "16.2.5")}
TRUCE_TURNS = {True: 0, False: 1}                 # face: 0 "1 turn" after a white peace, 1 "2 turns" (13.5)
REPARATIONS = ("card_plus1", "card_minus1")
QING_ARMY = "m_china_army"

READINGS = {"neutral_attacker_shift": "away", "abandon_shift": "away", "defender_card": "optional",
            "cession_unoccupied": "all", "reparations_defender": False}

# 13.4.3: the Minor Power Alliance table's row for each minor power (tables.MINOR_ALLIANCE_TABLE)
TABLE_ROW = {"netherlands": "netherlands_belgium", "belgium": "netherlands_belgium", "denmark": "denmark",
             "hanover": "german_state", "saxony": "german_state", "bavaria": "german_state",
             "serbia": "balkan_state", "bulgaria": "balkan_state", "romania": "balkan_state", "bosnia": "balkan_state",
             "greece": "greece", "sardinia": "italy", "tuscany": "italy", "papal_states": "italy",
             "two_sicilies": "italy", "italy": "italy", "egypt": "egypt", "persia": "persia", "qing": "qing_china",
             "japan": "japan", "poland": "poland", "ireland": "ireland"}
GERMAN_MINORS = ("hanover", "saxony", "bavaria")

Die = Callable[[int, str], int]


def readings(gv: Optional[dict] = None) -> dict:
    out = dict(READINGS)
    over = (((gv or {}).get("ie_rules") or {}).get("war_readings") or {}) if isinstance((gv or {}).get("ie_rules"), dict) else {}
    for k, v in over.items():
        if k in out:
            out[k] = v
    return out


# ── the war of a game (the contract's helper; IE-5b reads it the same way) ────

def current(gv: Optional[dict]) -> Optional[dict]:
    """The war under way (ie_seq["war"]), or None."""
    st = (gv or {}).get("ie_seq")
    w = st.get("war") if isinstance(st, dict) else None
    return w if isinstance(w, dict) else None


def staged(w: Optional[dict]) -> bool:
    """A war run by IE-5 (it has a stage); one declared only in the ledger is played by hand."""
    return bool(w) and w.get("stage") in STAGES


def side_of(w: dict, p: str) -> Optional[str]:
    for s in ("attacker", "defender"):
        if p in ((w.get("sides") or {}).get(s) or []):
            return s
    return None


def other(s: str) -> str:
    return "defender" if s == "attacker" else "attacker"


# ── names ────────────────────────────────────────────────────────────────────

def pname(b: Board, p: Optional[str]) -> str:
    if p == "uk":
        return "the UK"
    if p == "moderator":
        return "the moderator"
    return ((b.raw.get("powers") or {}).get(p) or {}).get("name") or str(p or "?").replace("_", " ").title()


def sname(b: Board, sid: Optional[str]) -> str:
    return (b.spaces.get(sid) or b.seas.get(sid) or {}).get("name") or str(sid or "?").replace("_", " ").title()


def cap(s: str) -> str:
    return s[:1].upper() + s[1:]


# ── the tracks ───────────────────────────────────────────────────────────────

def _one(ms: list, t: str) -> Optional[dict]:
    return next((m for m in ms if isinstance(m, dict) and m.get("type") == t), None)


def _num(m: Optional[dict], prefix: str) -> Optional[int]:
    sp = str((m or {}).get("space") or "")
    if not sp.startswith(prefix):
        return None
    try:
        return int(sp[len(prefix):])
    except ValueError:
        return None


def wtt(ms: list) -> int:
    return _num(_one(ms, "wtt"), "wtt.") or 0


def industry(ms: list, p: str) -> int:
    if p == "italy":
        return 1                                   # 15.4.1: Italy's industry is 1 for rail and deploy
    return _num(_one(ms, f"{p}_industry"), f"pd.{p}.industry.") or 0


def alliance_pos(ms: list, p: str) -> Optional[int]:
    m = _one(ms, f"{p}_alliance")
    return AL.POS.get((m or {}).get("space"))


def _side_of_pos(pos: Optional[int]) -> Optional[str]:
    return None if not pos else ("ta" if pos < 0 else "te")


def mpit_add(ms: list, p: str, kind: str, n: int) -> Optional[Tuple[int, int]]:
    """In place: n more influence on p's `kind` MPIT marker, never past the top. (from, to)."""
    m = _one(ms, f"{p}_mpit_{kind}")
    if m is None or not str(m.get("space") or "").startswith(f"mpit.{p}."):
        return None
    cur = AL.influence(ms, p)[kind]
    new = min(20, cur + int(n))
    m["space"] = f"mpit.{p}.{new if new <= 10 else new - 10}"
    if new > 10:
        m["face"] = 1
    else:
        m.pop("face", None)
    return cur, new


def shift(ms: list, p: str, step: int) -> Optional[Tuple[str, str]]:
    """In place: p's alliance marker one box towards TA (-1) or TE (+1), never off the track.
    (from, to) or None when it cannot move. 8.4's three-player limit is the caller's."""
    m = _one(ms, f"{p}_alliance")
    pos = AL.POS.get((m or {}).get("space"))
    if pos is None:
        return None
    new = max(-2, min(2, pos + step))
    if new == pos:
        return None
    m["space"] = AL.BOXES[new + 2]
    return AL.BOXES[pos + 2], AL.BOXES[new + 2]


def _box(b: str) -> str:
    return {"alliance.ta_committed": "TA committed", "alliance.ta_aligned": "TA aligned", "alliance.neutral": "Neutral",
            "alliance.te_aligned": "TE aligned", "alliance.te_committed": "TE committed"}.get(b, b)


# ── declaring war (H-1 to H-9, G-1, G-13) ────────────────────────────────────

def problem(rule: str, msg: str, hard: bool = False, reading: bool = False) -> dict:
    return SEQ.problem(rule, GROUP, msg, hard=hard, reading=reading)


def _event_play(gv: dict) -> bool:
    """The open impulse's card was played for its event: 12.17.1's World Tension bar is for a war
    declared by CP or a Home Card, and an event's war is exempt."""
    if TERMS.card(gv) in TERMS.HOME_CARDS or SEQ.auto(gv, "events"):      # the only events that declare one are Home Cards
        return False
    imp = ((gv.get("ie_seq") or {}).get("impulse") or {}) if isinstance(gv.get("ie_seq"), dict) else {}
    return bool(imp.get("open")) and (imp.get("card") or {}).get("use") in ("event", "mandatory")


def defenders(gv: dict, board: Optional[Board] = None) -> List[str]:
    """Whom a war may be declared on: the players, Italy once unified, the minor powers."""
    b = board or real()
    ctl = Control(gv.get("ie_markers") if isinstance(gv.get("ie_markers"), list) else [], b)
    out = list(PLAYERS)
    for p in (b.raw.get("powers") or {}):
        if p in PLAYERS or p in ("rebels", "india"):
            continue
        if p in ITALIAN_MINORS and ctl.italy_unified:
            continue
        if p == "italy" and not ctl.italy_unified:
            continue
        out.append(p)
    return out


def _dual_home(sp: dict) -> bool:
    return sp.get("home") in PLAYERS and bool(sp.get("unif")) and sp.get("unif") != sp.get("home")


def defender_side(rel: Relations, defender: str) -> set:
    """The defender, the minors allied to it, and the player allied to a minor defender."""
    out = {defender} | rel.allied_minors(defender)
    if rel.allies.get(defender):
        out.add(rel.allies[defender])
    return out


def target_problems(rel: Relations, attacker: str, defender: str, aim: str, targets: List[str],
                    beneficiary: Optional[str] = None, gv: Optional[dict] = None) -> List[dict]:
    b, ctl = rel.board, rel.ctl
    gv = gv or {}
    terms = TERMS.of(gv)
    out: List[dict] = []
    if not targets:
        return [problem("13.0", "Name one or two target spaces for the war aim (13.0)")]
    if len(targets) > MAX_TARGETS:
        out.append(problem("13.0", f"At most {MAX_TARGETS} target spaces (13.0)"))
    dside = defender_side(rel, defender)
    sec, _more = TERMS.second(gv, rel, defender, dside, targets)
    if sec and aim in (terms.get("two_aims") or AIMS):          # IE-001, IE-006: two different powers
        dside = dside | defender_side(rel, sec)
        for rule, why in rel.war_barred(attacker, sec):
            out.append(problem(rule, cap(why.replace(sec, pname(b, sec))) + f" ({rule})", reading=rule == "8.1.2"))
    from . import national as NAT
    for t in targets:
        sp = b.spaces[t]
        own = ctl.owner(t)
        if aim == "liberation":
            if own not in dside:
                out.append(problem("13.1", f"{sname(b, t)} is not the defender's (13.1)"))
            if not (ctl.in_rebellion(t) or sp.get("home") == attacker
                    or NAT.arbiter(gv, attacker, sp.get("nat"), ctl.italy_unified)      # 33.4
                    or (terms.get("liberates") and "balkans" in (sp.get("fp") or ()))):
                out.append(problem("13.1", f"{sname(b, t)} is neither in rebellion nor one of "
                                           f"{pname(b, attacker)}'s original home spaces (13.1)", reading=True))
            if _dual_home(sp):
                out.append(problem("13.1", f"{sname(b, t)} is a dual home space: never a liberation target (13.1)", reading=True))
        elif aim == "unification":
            if attacker == "germany":
                if sp.get("unif") != "germany":
                    out.append(problem("13.2", f"{sname(b, t)} is not a German space (13.2)"))
            elif attacker == "austria":
                from .influence import citizenship
                full = {n for n, v in citizenship(ctl.markers).items() if v == 1}
                if not set(sp.get("nat") or ()) & full:
                    out.append(problem("13.2", f"{sname(b, t)} holds no nationality with full citizenship (13.2)"))
            if own not in dside:
                out.append(problem("13.2", f"{sname(b, t)} is not the defender's (13.2)"))
        elif aim == "conquest":
            if own not in dside:
                out.append(problem("13.3", f"{sname(b, t)} is not the defender's (13.3)"))
            if sp.get("type") in ("capital", "subcapital"):
                out.append(problem("13.3.1", f"{sname(b, t)} is a {sp.get('type')}: never a target of conquest (13.3.1)"))
        elif aim == "italian_unification":
            if sp.get("unif") != "italy":
                out.append(problem("13.2.1", f"{sname(b, t)} is not an Italian space (13.2.1)"))
            if own not in dside:
                out.append(problem("13.2.1", f"{sname(b, t)} is not the defender's (13.2.1)"))
    if aim == "conquest" and sum(1 for t in targets if b.is_key(t)) > int(terms.get("keys") or 1):
        out.append(problem("13.3.1", "A war of conquest targets one key at most (13.3.1)"))
    if aim == "italian_unification" and len(targets) == 2 and targets[1] not in b.land.get(targets[0], ()):
        out.append(problem("13.2.1", "The two targets of an Italian War of Unification are adjacent (13.2.1; a reading)", reading=True))
    return out


def declare_problems(gv: dict, attacker: str, args: dict, board: Optional[Board] = None,
                     upto: str = "targets") -> List[dict]:
    """Why attacker may not declare this war (the impulse and its CP are the caller's).
    upto: "defender" | "aim" | "targets": how far args go (the panel asks step by step;
    the POST judges everything)."""
    b = board or real()
    ms = gv.get("ie_markers") if isinstance(gv.get("ie_markers"), list) else None
    if ms is None:
        return [problem("12.17", "The map is off in this game: the war is played by hand", hard=True)]
    w = current(gv)
    if staged(w):
        return [problem("12.17.2", f"{cap(pname(b, w.get('attacker')))}'s war is under way: one war at a time", hard=True)]
    if w and w.get("attacker") != attacker:
        return [problem("12.17.2", f"{cap(pname(b, w.get('attacker')))}'s war is under way", hard=True)]
    d = args.get("defender")
    if d not in defenders(gv, b):
        return [problem("12.17", "Name the power you declare war on", hard=True)]
    rel = relations(dict(gv, ie_seq=dict(gv.get("ie_seq") or {}, war=None)), board=b)
    out: List[dict] = []
    if d == attacker:
        return [problem("12.17", "A power cannot declare war on itself", hard=True)]
    if wtt(ms) >= tables.WTT_NO_WAR:
        out.append(problem("12.17.1", f"World Tension is {wtt(ms)}: no war is declared by CP or a Home Card at "
                                      f"{tables.WTT_NO_WAR} or more (12.17.1)", reading=_event_play(gv)))
    if d in NO_WAR_ON:
        out.append(problem("12.17.1", "No war is ever declared on the United States or the Confederate States (12.17.1)"))
    for rule, why in rel.war_barred(attacker, d):
        out.append(problem(rule, cap(why.replace(d, pname(b, d))) + f" ({rule})", reading=rule == "8.1.2"))
    why = TERMS.defender_problem(gv, rel, attacker, d)
    if why:
        out.append(problem("9.0", why))
    if upto == "defender":
        return out
    aim = args.get("aim")
    if aim not in AIMS:
        return out + [problem("13.0", "Choose the war aim: liberation, unification, conquest (13.0)", hard=True)]
    if aim not in (TERMS.of(gv).get("aims") or AIMS):
        out.append(problem("9.0", "Otto von Bismarck declares a war of unification (see the card)"))
    if aim == "unification" and attacker not in ("germany", "austria"):
        out.append(problem("13.2", "Only Germany and Austria-Hungary fight wars of unification (13.2)"))
    ben = args.get("beneficiary")
    if aim == "italian_unification":
        marks = {m for m, p in list(rel.allies.items()) + list(rel.dipl.items()) if p == attacker}
        mine = [m for m in ("sardinia", "two_sicilies") if m in marks]
        held = {m for m in list(rel.allies) + list(rel.dipl) if m not in marks}
        # either state, whichever has the marker (13.2.1, 22.1.6); READING: not one that is another player's
        free = [m for m in ("sardinia", "two_sicilies") if m in mine or (m not in held and _home_of(rel.ctl, m))] if mine else []
        if not mine:
            out.append(problem("13.2.1", "An Italian War of Unification needs your diplomacy or ally marker on "
                                         "Sardinia-Piedmont or the Two Sicilies (13.2.1)"))
        elif ben not in free:
            out.append(problem("13.2.1", "Name the beneficiary: " + " or ".join(pname(b, m) for m in free) + " (13.2.1)",
                               hard=True))
        if rel.ctl.italy_unified:
            out.append(problem("13.2.1", "Italy is unified already (13.2.1)"))
    if upto == "aim":
        return out
    targets = args.get("targets")
    if not isinstance(targets, list) or not all(isinstance(t, str) and t in b.spaces for t in targets) \
            or len(set(targets)) != len(targets):
        return out + [problem("13.0", "The targets are spaces of the map, each once", hard=True)]
    return out + target_problems(rel, attacker, d, aim, targets, ben, gv)


def declare(gv: dict, attacker: str, args: dict, card: dict, players: Iterable[str], war_id: int,
            board: Optional[Board] = None) -> Tuple[dict, list, List[Tuple[str, str, dict]], List[dict]]:
    """The war declared (12.17): (the war, the markers, journal lines, stability changes).
    The war aim markers on the targets (13.0); a war of conquest raises World Tension by 1,
    then costs the attacker as much stability as the new World Tension (13.3)."""
    b = board or real()
    ms = copy.deepcopy(gv.get("ie_markers") or [])
    ctl = Control(ms, b)
    d, aim, targets = args["defender"], args["aim"], list(args.get("targets") or [])
    w = dict(current(gv) or {"attacker": attacker})
    w.update({"attacker": attacker, "id": int(war_id), "defender": d, "aim": aim, "targets": targets,
              "stage": "declared", "step": "aim", "primary": {"attacker": attacker, "defender": None},
              "sides": {"attacker": [attacker], "defender": [d]},
              "cards": {attacker: dict(card)}, "players": [p for p in PLAYERS if p in set(players)],
              "att_spaces": sorted(s for s in b.spaces if ctl.controller(s) == attacker),
              "turn_of": None, "initiative": [], "budget": {}, "passed": [], "result": None, "k": 0})
    allied = ""
    if aim == "italian_unification" and args.get("beneficiary"):
        w["beneficiary"] = args["beneficiary"]
        w["sides"]["attacker"].append(args["beneficiary"])
        if SETTLE.on(gv):                             # 13.2.1: "gains an alliance with that power"
            m = next((m for m in ms if m.get("type") == f"{attacker}_dipl" and not int(m.get("face") or 0)
                      and ctl.owner(m.get("space")) == args["beneficiary"]), None)
            if m is None and relations(gv, board=b).allies.get(args["beneficiary"]) != attacker:
                m = {"kind": "piece", "type": f"{attacker}_dipl", "space": _home_of(ctl, args["beneficiary"])}
                ms.append(m)
            if m is not None:
                m["face"] = 1
                allied = f"; {pname(b, args['beneficiary'])} is now its ally (13.2.1)"
    terms = TERMS.of(gv)
    rel = relations(dict(gv, ie_seq=dict(gv.get("ie_seq") or {}, war=None)), board=b)
    sec, _more = TERMS.second(gv, rel, d, defender_side(rel, d), targets)
    extra = allied
    if sec:
        w["second"] = sec
        extra += f", and on {pname(b, sec)} with it" + _share_ally(ms, b, attacker, d, sec)
    if terms.get("forbid") and args.get("forbid"):
        w["no_join"] = True
        extra += "; no other player may join this war (the card)"
    if TERMS.several(gv, rel, aim, sec, targets):
        w["open_join"] = True
    if terms.get("win"):
        w["win_stability"] = int(terms["win"])
    lines: List[Tuple[str, str, dict]] = []
    placed = 0
    for t in targets:
        if sum(1 for m in ms if m.get("type") == "war_aim") >= int((b.pieces.get("war_aim") or {}).get("count") or 4):
            lines.append(("ie_war_warning", f"No war aim marker left for {sname(b, t)} (4.2): marked in the war only", {}))
            continue
        ms.append({"kind": "piece", "type": "war_aim", "space": t})
        placed += 1
    stab: List[dict] = []
    if aim == "conquest":
        extra += _qing_army(ms, b, ctl, targets)
    ben = f", for {pname(b, w['beneficiary'])}" if w.get("beneficiary") else ""
    text = (f"{cap(pname(b, attacker))} declares war on {pname(b, d)} (12.17): {AIMS[aim]}, "
            f"target{'s' if len(targets) != 1 else ''} {', '.join(sname(b, t) for t in targets) or 'none'}"
            f"{ben}{extra}"
            f"; card {card.get('nid') or '?'} ({card.get('cp', 0)} CP)")
    if aim == "conquest" and terms.get("free"):
        text += "; no World Tension and no stability for it (the card)"
    elif aim == "conquest":
        m = _one(ms, "wtt")
        was = wtt(ms)
        new = min(tables.WTT_TOP, was + 1)
        if m is not None:
            m["space"] = f"wtt.{new}"
        stab.append({"power": attacker, "delta": -new, "why": f"a war of conquest at World Tension {new} (13.3)"})
        text += f"; World Tension {was} → {new} (13.3)"
        if new >= tables.WTT_CRISIS and was < tables.WTT_CRISIS and not SEQ.auto(gv, "events"):   # events.tension_rose
            lines.append(("ie_war_warning", "World Tension reaches 5: the Crisis roll (23.0) is made "
                          + ("from the Great War panel before the impulse ends" if SETTLE.on(gv) else "by hand"), {}))
    lines.insert(0, ("ie_war_declare", text, {"defender": d, "aim": aim, "targets": targets}))
    return w, ms, lines, stab


def _home_of(ctl: Control, minor: str) -> Optional[str]:
    """The space a minor power's counters go to: one of its own it still holds."""
    return next((s for s in ctl.board.spaces if ctl.natural_minor(s) == minor and ctl.owner(s) == minor), None)


def _share_ally(ms: list, b: Board, attacker: str, d: str, sec: str) -> str:
    """13.4.5, in place: two minor powers attacked at once, one with a player ally and one without: that
    player "immediately allies with the unaligned minor power", even with its five markers used."""
    ctl = Control(ms, b)
    allies = minor_allies(ctl)
    if d in PLAYERS or sec in PLAYERS or "italy" in (d, sec) or (d in allies) == (sec in allies):
        return ""
    alone, p = (sec, allies[d]) if d in allies else (d, allies[sec])
    home = _home_of(ctl, alone)
    if p == attacker or home is None:
        return ""
    ms[:] = [m for m in ms if not (b.group(m) == "diplomacy" and ctl.owner(m.get("space")) == alone)]
    ms.append({"kind": "piece", "type": f"{p}_dipl", "space": home, "face": 1})
    return f"; {pname(b, p)}, the other's ally, allies at once with {pname(b, alone)} (13.4.5)"


def _qing_army(ms: list, b: Board, ctl: Control, targets: List[str]) -> str:
    """13.4.4, in place: China attacked in a war of conquest: its army, at full strength, in the targeted key."""
    key = next((t for t in targets if b.is_key(t) and ctl.owner(t) == "qing"), None)
    if key is None or QING_ARMY not in b.pieces:
        return ""
    ms[:] = [m for m in ms if m.get("type") != QING_ARMY]
    ms.append({"kind": "piece", "type": QING_ARMY, "space": key})
    return f"; the Qing army at full strength in {sname(b, key)} (13.4.4)"


# ── choices ──────────────────────────────────────────────────────────────────

def war_choices(st: Optional[dict]) -> List[dict]:
    return [p for p in (st or {}).get("pending") or [] if p.get("what") == "choice"
            and (str(p.get("kind") or "").startswith("war_") or str(p.get("id") or "").startswith("war"))]


def options_problem(c: dict, picks) -> Optional[str]:
    """IE-6's check of the picks (end_steps.problems), and the war's own: a treaty takes
    each kind of option once (16.2) and its compulsory cession (16.2.1)."""
    if not isinstance(picks, list) or not all(isinstance(p, str) for p in picks):
        return "Choose from the options"
    ids = [o["id"] for o in c.get("options") or []]
    n = int(c.get("pick") or 1)
    if len(picks) != n:
        return f"Choose {n} of the options" if n != 1 else "Choose one of the options"
    bad = [p for p in picks if p not in ids]
    if bad:
        return f"{bad[0]} is not one of the options"
    if len(set(picks)) != len(picks):
        return "Choose each option once"
    if c.get("kind") == "war_treaty":
        kinds = [p.partition(":")[0].partition("@")[0] for p in picks]
        if len(set(kinds)) != len(kinds):
            return "Each treaty option is taken once (16.2)"
        if twice_on_one(picks):
            return "One treaty option at most on a player who is not a primary belligerent (16.2)"
        need = (c.get("data") or {}).get("compulsory")
        if need and need not in kinds:
            return "Territorial cession is compulsory in this war (16.2.1)"
    return None


# ── one step of the war at a time ────────────────────────────────────────────

def _complete(w: dict, st: dict) -> None:
    """In place: the fields 5a sets, for a war written another way (IE-5b's tests write one
    straight into its maneuver; a war declared in the ledger and staged by hand)."""
    w.setdefault("id", len(st.get("wars_done") or []) + 1)
    w.setdefault("k", 0)
    sides = w.get("sides") if isinstance(w.get("sides"), dict) else {}
    w["sides"] = {"attacker": list(sides.get("attacker") or [w.get("attacker")]),
                  "defender": list(sides.get("defender") or ([w["defender"]] if w.get("defender") else []))}
    prim = w.get("primary") if isinstance(w.get("primary"), dict) else {}
    w["primary"] = {"attacker": prim.get("attacker") or w.get("attacker"),
                    "defender": prim.get("defender") or (w.get("defender") if w.get("stage") not in ("declared",) else None)}
    w.setdefault("cards", {})
    w.setdefault("targets", [])
    w.setdefault("att_spaces", [])


def twice_on_one(picks) -> bool:
    """16.2: "the victorious player cannot impose more than one treaty option on a player who is not a primary
    belligerent": such an option's id ends in @power."""
    who = [p.partition("@")[2] for p in picks if "@" in p]
    return len(set(who)) != len(who)


class Engine:
    """The war's automatic steps and the answers to its choices, on copies of the markers
    and the sequence. die(n, why) gives a die; every roll's why starts with "IE"."""

    def __init__(self, gv: dict, die: Die, board: Optional[Board] = None, great_war: bool = False):
        self.gv = gv
        self.b = board or real()
        self.ms = copy.deepcopy(gv.get("ie_markers") if isinstance(gv.get("ie_markers"), list) else [])
        self.st = copy.deepcopy(gv.get("ie_seq"))
        self.w = self.st["war"]
        _complete(self.w, self.st)
        self.die = die
        self.r = readings(gv)
        self.auto = SETTLE.on(gv)                 # what 28 Dec 2026 added (war_settle.py) goes with the "war" switch
        self.lines: List[Tuple[str, str, dict]] = []
        self.stab: List[dict] = []                # {power, delta, why}: war_db applies them (33.3, 33.4)
        self.gv_set: Dict[str, object] = {}
        self.over = False
        self.want: Optional[str] = None           # a response window to open before going on (war_db.advance)
        self.draws: List[str] = []                # the players who draw a card now (war_db)
        self.great_war = great_war

    # ── helpers ──────────────────────────────────────────────────────────────
    def rel(self, war: bool = True) -> Relations:
        st = self.st if war else dict(self.st, war=None)
        return relations(dict(self.gv, ie_markers=self.ms, ie_seq=st), markers=self.ms, board=self.b)

    def line(self, text: str, kind: str = "ie_war_step", **data) -> None:
        self.lines.append((kind, text, data))

    def n(self, p: Optional[str]) -> str:
        return pname(self.b, p)

    def choice(self, who: str, kind: str, rule: str, msg: str, options: List[dict], default: List[str],
               pick: int = 1, card: bool = False, **data) -> dict:
        self.w["k"] = int(self.w.get("k") or 0) + 1
        c = {"what": "choice", "id": f"war{self.w.get('id', 1)}.{self.w['k']}.{kind}", "who": who, "kind": kind,
             "rule": rule, "msg": msg, "options": options, "pick": int(pick), "default": list(default), "data": data}
        if card:
            c["card"] = True
        self.st["pending"] = list(self.st.get("pending") or []) + [c]
        return c

    def open(self) -> List[dict]:
        return war_choices(self.st) + [p for p in self.st.get("pending") or []
                                       if p.get("what") == "choice" and p.get("kind") == "displace"
                                       and str(p.get("id") or "").startswith("war")]

    def players(self) -> List[str]:
        return list(self.w.get("players") or PLAYERS)

    def side(self, s: str) -> List[str]:
        return list((self.w.get("sides") or {}).get(s) or [])

    def side_set(self, s: str) -> set:
        """A side with the minors allied to its players."""
        rel = self.rel()
        out = set(self.side(s))
        for p in list(out):
            out |= rel.allied_minors(p)
        return out

    def add(self, s: str, p: str) -> None:
        sides = self.w.setdefault("sides", {"attacker": [], "defender": []})
        if p not in sides.setdefault(s, []):
            sides[s].append(p)

    def stability(self, p: str, delta: int, why: str) -> None:
        if p in PLAYERS and delta:
            self.stab.append({"power": p, "delta": int(delta), "why": why})

    # ── the loop ─────────────────────────────────────────────────────────────
    def run(self, limit: int = 40) -> None:
        """Every step due, until a choice waits, the maneuver begins or the war is over."""
        for _ in range(limit):
            w = self.w
            if self.over or self.open():
                return
            stage = w.get("stage")
            if stage == "ended":
                w["stage"], w["step"] = "peace", "victory"
                w.setdefault("peace", {})
                self.line("The war is over (15.5): the Victory Step (16.0)", result=w.get("result"))
                continue
            if stage not in STEPS:
                return
            if w.get("need_marker") and SETTLE.ask_marker(self):
                return
            step = w.get("step") or STEPS[stage][0]
            done = getattr(self, f"_{step}")()
            if self.want:
                return
            if done:
                self._next(stage, step)

    def _next(self, stage: str, step: str) -> None:
        w = self.w
        seq = STEPS[stage]
        i = seq.index(step)
        if i + 1 < len(seq):
            w["step"] = seq[i + 1]
            return
        if stage == "declared":
            w["stage"], w["step"] = "preparation", "calls_att"
            if self._no_alliance_step():
                w["step"] = "shift"               # Italy, unaided, still shifts by a die (8.2); a minor does not
        elif stage == "preparation":
            self._maneuver()
        elif stage == "peace":
            self._over()

    def _no_alliance_step(self) -> bool:
        """13.4.1, 13.4.2: a non-player power that its ally abandoned, or that nobody aids, fights alone,
        and the war goes on from the initiative and budget step (14.3), with no calls to anyone.
        Aux Armes (IE-006) still lets the neutral powers in."""
        w = self.w
        if not SETTLE.on(self.gv) or w.get("open_join") or any(p in PLAYERS for p in self.side("defender")):
            return False
        d = w["primary"].get("defender") or w["defender"]
        self.line(f"{cap(self.n(d))} fights with no player at its side: the war goes on from the war budgets, "
                  "with no Alliance Step (13.4.1, 13.4.2)")
        return True

    # ── 13.0 to 13.7: the War Aim Step ───────────────────────────────────────
    def _aim(self) -> bool:
        w = self.w
        if w.get("result"):
            if self.auto and not self._shift():       # 13.6: a surrender at once: the defender shifts all the same
                return False
            w["stage"] = "ended"
            return False
        if w["primary"].get("defender"):
            return True
        if w.get("defend_asked"):
            return True                       # answered: abandoned, the minor seeks no aid (step "aid")
        d = w["defender"]
        rel = self.rel()
        ally = rel.allies.get(d)
        if d in PLAYERS:
            w["defend_asked"] = d
            opts = [{"id": "fight", "label": "Fight: play a card for the war budget (13.7)"},
                    {"id": "surrender", "label": "Surrender at once: a major victory for the attacker (13.6)"}]
            self.choice(d, "war_defend", "13.6", f"{cap(self.n(w['attacker']))} declares war on you: fight or surrender "
                                                 "(13.6, 13.7)", opts, ["fight"], card=True, power=d)
            return False
        if ally in PLAYERS:
            w["defend_asked"] = ally
            opts = [{"id": "defend", "label": f"Defend {self.n(d)}: you are the defender (13.4)"},
                    {"id": "abandon", "label": f"Abandon {self.n(d)}: -1 stability and an Alliance Track shift (13.4.1)"}]
            self.choice(ally, "war_defend", "13.4.1", f"{cap(self.n(w['attacker']))} attacks your ally {self.n(d)}: "
                                                      "defend it or abandon it (13.4, 13.4.1)", opts, ["defend"],
                        card=True, power=ally, minor=d)
            return False
        return True

    # ── the moments of the response cards (responses.py) ─────────────────────
    def _cards(self, what: str) -> bool:
        """True when nothing is to be asked, or it has been: the step goes on."""
        if not self.gv.get("ie_resp_on") or what in (self.w.get("card_windows") or []):
            return True
        self.want = what
        return False

    def _balance(self) -> bool:
        """IE-004 Balance of Power: +1 stability; the defender agreeing (a minor power's ally answers for it,
        one with none agrees), its player is the primary belligerent, with the card's CP for its budget."""
        if not self._cards("war_declared"):
            return False
        w = self.w
        bal = w.get("balance")
        if not bal or "in" in bal:
            return True
        by, d = bal["by"], w["defender"]
        self.stability(by, 1, "Balance of Power")
        who = d if d in PLAYERS else self.rel().allies.get(d)
        if who in PLAYERS and who != by:
            bal["in"] = None
            self.choice(who, "war_balance", "9.0", f"{cap(self.n(by))} offers to fight this war in {'your' if who == d else self.n(d)}"
                                                   f"{'' if who == d else chr(39) + 's'} place, as the primary belligerent (Balance of Power)",
                        [{"id": "yes", "label": "Agree: it leads the defense"}, {"id": "no", "label": "Decline"}], ["no"],
                        power=by, minor=None if who == d else d)
            return False
        self.line(self._balance_in(None))
        return not self.open()

    def _balance_in(self, ally: Optional[str]) -> str:
        w, d = self.w, self.w["defender"]
        bal = w["balance"]
        by = bal["by"]
        bal["in"] = True
        w["primary"]["defender"] = by
        self.w["sides"]["defender"].insert(0, by)
        w["cards"][by] = {"nid": bal["nid"], "name": "Balance of Power", "cp": int(bal["cp"])}
        if d in PLAYERS:
            self.choice(d, "war_second", "13.7", f"{cap(self.n(by))} leads your defense: a card for your own war budget (13.7)?",
                        [{"id": "fight", "label": "Fight with a card for the war budget"},
                         {"id": "bare", "label": "Fight without a card: your budget is your industry"}],
                        ["bare"], card=True, power=d)
        elif ally in PLAYERS and ally not in self.side("attacker"):
            self.choice(ally, "war_second", "13.4.1", f"{cap(self.n(by))} leads the defense of your ally {self.n(d)}: defend it "
                                                      "too or abandon it (13.4, 13.4.1)",
                        [{"id": "defend", "label": f"Defend {self.n(d)}: you join the defenders"},
                         {"id": "abandon", "label": f"Abandon {self.n(d)}: -1 stability and an Alliance Track shift (13.4.1)"}],
                        ["defend"], card=True, power=ally, minor=d)
        if d == "ottoman":                        # "take control of an Ottoman naval base in the Eastern Mediterranean"
            ctl = self.rel().ctl
            bases = [s for s, x in self.b.spaces.items() if x.get("type") == "navalbase" and EAST_MED in (x.get("ports") or ())
                     and ctl.controller(s) == "ottoman"]
            if bases:
                self.choice(by, "war_base", "9.0", "The Ottoman naval base you take control of (Balance of Power)",
                            [{"id": s, "label": sname(self.b, s)} for s in bases], [bases[0]], power=by)
        return f"{cap(self.n(by))} is the primary belligerent of {self.n(d)}'s defense (Balance of Power, {bal['cp']} CP)"

    def _secret(self) -> bool:
        return self._cards("war_alliance")        # IE-064 Secret Treaty

    def _commune(self) -> bool:
        """IE-044 Paris Commune: the Victory Step of a war France lost."""
        win = ((self.w.get("peace") or {}).get("victory") or {}).get("winner")
        return True if not win or "france" not in self.side(other(win)) else self._cards("war_victory")

    def _aid(self) -> bool:
        """13.4.2, 13.4.3: a minor power (or Italy) attacked with no player ally seeks aid:
        the player with its diplomacy marker first, then the Minor Power Alliance table
        (a pair rolls off); the attacker and its alliance are left out, and so is a player
        with a truce with the attacker (G-13). IE-R34: when one of a pair is left out the
        other simply goes first."""
        w = self.w
        if w["primary"].get("defender"):
            return True
        d = w["defender"]
        if w.get("defend_asked") and d not in PLAYERS:
            return True                       # abandoned by its ally: it defends alone
        if w.get("no_join") and "aid_queue" not in w:
            w["aid_queue"] = []
            self.line(f"{cap(self.n(d))} defends alone: the other players are kept out of this war (Otto von Bismarck)")
        if "aid_queue" not in w:
            w["aid_queue"] = self._aid_queue(d)
            if not w["aid_queue"]:
                self.line(f"{cap(self.n(d))} finds no player to seek aid from: it defends alone (13.4.2)")
        q = w["aid_queue"]
        if not q:
            w["primary"]["defender"] = d
            return True
        p = q.pop(0)
        w.setdefault("asked", []).append(p)
        self.choice(p, "war_aid", "13.4.2", f"{cap(self.n(d))} is attacked by {self.n(w['attacker'])} and seeks your aid "
                                            "(13.4.2): ally with it and defend it?",
                    [{"id": "aid", "label": f"Aid {self.n(d)}: ally with it and defend it, a card for the budget"},
                     {"id": "refuse", "label": "Refuse"}], ["refuse"], card=True, power=p, minor=d)
        return False

    def _excluded(self) -> set:
        w = self.w
        att = w["attacker"]
        out = set(self.side("attacker")) | {att}
        pos = alliance_pos(self.ms, att)
        sa = _side_of_pos(pos)
        if sa:
            out |= {p for p in PLAYERS if _side_of_pos(alliance_pos(self.ms, p)) == sa}
        rel = self.rel()
        out |= {p for p in PLAYERS if rel.truce(p, att)}
        out |= {p for p in PLAYERS if p not in self.players()}
        return out

    def _aid_queue(self, d: str) -> List[str]:
        rel = self.rel()
        excl = self._excluded()
        out: List[str] = []
        dip = rel.dipl.get(d)
        if dip in PLAYERS and dip not in excl:
            out.append(dip)
        row = tables.MINOR_ALLIANCE_TABLE.get(TABLE_ROW.get(d, ""))
        for group in row or ():
            if not group:
                continue
            cands = [p for p in group if p not in excl and p not in out]
            if len(cands) == 2:
                cands = self._roll_off(cands, d)
            out += cands
        return out

    def _roll_off(self, pair: List[str], d: str) -> List[str]:
        for _ in range(20):
            a = self.die(6, f"IE 13.4.3 Seeking Aid for {self.n(d)}: {self.n(pair[0])}")
            b = self.die(6, f"IE 13.4.3 Seeking Aid for {self.n(d)}: {self.n(pair[1])}")
            if a != b:
                first = pair if a > b else [pair[1], pair[0]]
                self.line(f"Seeking Aid for {self.n(d)} (13.4.3): {self.n(pair[0])} {a}, {self.n(pair[1])} {b}: "
                          f"{self.n(first[0])} is asked first")
                return first
        return pair

    def _second(self) -> bool:
        """IE-001, IE-006: the second power the war was declared on, beside the first. A player fights with a
        card for its budget; a minor power's ally defends it or abandons it (13.4.1)."""
        w = self.w
        s = w.get("second")
        if not s or w.get("second_done") or s in self.side("defender"):
            return self._who_leads()
        w["second_done"] = True
        ally = self.rel().allies.get(s)
        if s in PLAYERS:
            self.add("defender", s)
            self.choice(s, "war_second", "13.7", f"{cap(self.n(w['attacker']))} declares war on you too: a card for the "
                                                 "war budget (13.7)?",
                        [{"id": "fight", "label": "Fight with a card for the war budget"},
                         {"id": "bare", "label": "Fight without a card: your budget is your industry"}],
                        ["bare"], card=True, power=s)
            return False
        self.add("defender", s)
        if ally in PLAYERS and ally not in self.side("defender") and ally not in self.side("attacker"):
            self.choice(ally, "war_second", "13.4.1", f"{cap(self.n(w['attacker']))} attacks your ally {self.n(s)} too: "
                                                      "defend it or abandon it (13.4, 13.4.1)",
                        [{"id": "defend", "label": f"Defend {self.n(s)}: you join the defenders"},
                         {"id": "abandon", "label": f"Abandon {self.n(s)}: -1 stability and an Alliance Track shift (13.4.1)"}],
                        ["defend"], card=True, power=ally, minor=s)
            return False
        self.line(f"{cap(self.n(s))} defends itself in the same war")
        return True

    def _who_leads(self) -> bool:
        """14.1: two players attacked at once "determine, between the two of them, who the primary defender is, and, if
        they cannot agree, the attacker decides". Not when Balance of Power has named it."""
        w = self.w
        one, s = w["primary"].get("defender"), w.get("second")
        two = s if s in PLAYERS else self.rel().allies.get(s) if s else None
        if w.get("led") or not self.auto or not s or (w.get("balance") or {}).get("in") or one == two \
                or one not in PLAYERS or two not in PLAYERS or not {one, two} <= set(self.side("defender")):
            return True
        w["led"] = {"votes": {}, "of": [one, two]}
        for p in (one, two):
            self._ask_lead(p, [one, two], f"You and {self.n(two if p == one else one)} are attacked at once: who is the "
                                          "primary defender? If you do not agree, the attacker decides (14.1)")
        return False

    def _ask_lead(self, p: str, of: List[str], msg: str) -> None:
        self.choice(p, "war_primary", "14.1", msg, [{"id": q, "label": cap(self.n(q))} for q in of], [of[0]])

    def _abandon(self, p: str, minor: str) -> str:
        w = self.w
        self.stability(p, -1, "an attacked minor ally abandoned (13.4.1)")
        txt = f"{cap(self.n(p))} abandons {self.n(minor)} (13.4.1): -1 stability"
        if self.r["abandon_shift"] == "away":
            a = alliance_pos(self.ms, w["attacker"]) or 0
            pp = alliance_pos(self.ms, p) or 0
            step = (1 if a < 0 else -1) if a else ((-1 if pp < 0 else 1) if pp else 0)
            if step:
                mv = shift(self.ms, p, step)
                if mv:
                    txt += f"; Alliance Track {_box(mv[0])} → {_box(mv[1])} (G-11 reading)"
        return txt

    def _neutrals(self) -> int:
        """IE-006: "neutral powers can join the war against you": each decides, at no cost."""
        w = self.w
        n = 0
        for p in self.players():
            if p in self.side("attacker") + self.side("defender") or alliance_pos(self.ms, p) or self._truce_bar(p, "attacker"):
                continue
            n += 1
            self.choice(p, "war_join", "9.0", f"{cap(self.n(w['attacker']))} attacks two keys or two powers: as a neutral power "
                                              "you may join the war against it (Aux Armes, Citoyens!)",
                        [{"id": "join", "label": "Join: a card for the war budget (14.0)"}, {"id": "refuse", "label": "Stay neutral"}],
                        ["refuse"], card=True, power=p, side="defender", free=True)
        return n

    # ── 14.0: the Alliance Step ──────────────────────────────────────────────
    def _calls(self, s: str) -> bool:
        w = self.w
        flag = f"called_{s}"
        if w.get(flag):
            return True
        w[flag] = True
        asked = self._neutrals() if s == "defender" and w.get("open_join") else 0
        prim = w["primary"].get(s)
        if prim not in PLAYERS:
            return not asked                  # a minor defending alone asks nobody
        rel = self.rel()
        pos = alliance_pos(self.ms, prim)
        sa = _side_of_pos(pos)
        from . import national as NAT
        open_uk = NAT.status_quo(self.gv, s, prim)      # 33.2: the UK defending asks neutral players too
        if not sa and not open_uk:
            return not asked                  # 8.1.1: a neutral player is no one's ally
        at_war = set(self.side("attacker")) | set(self.side("defender"))
        cands = [p for p in self.players() if p not in at_war and (_side_of_pos(alliance_pos(self.ms, p)) == sa if alliance_pos(self.ms, p)
                      else open_uk and not self._truce_bar(p, "attacker"))]
        if w.get("no_join") and cands:
            self.line(f"{', '.join(cap(self.n(p)) for p in cands)}: kept out of this war (Otto von Bismarck)")
            cands = []
        n = asked
        for p in cands:
            n += 1
            neutral = not alliance_pos(self.ms, p)
            self.choice(prim, "war_call", "14.0", f"Ask {self.n(p)}, a neutral power, to join the war (Maintaining the Status "
                                                  "Quo, 33.2)?" if neutral else f"Call {self.n(p)} to the war (14.0)?",
                        [{"id": "call", "label": f"Call {self.n(p)}"}, {"id": "no", "label": "Do not call"}], ["no"],
                        power=p, side=s, **({"free": True} if neutral else {}))
        if sa and rel.ctl.italy_unified and "italy" not in at_war and _side_of_pos(alliance_pos(self.ms, "italy")) == sa:
            n += 1
            self.choice(prim, "war_call", "14.0", "Bring Italy into the war (14.0, 15.4.1)?",
                        [{"id": "call", "label": "Bring Italy in"}, {"id": "no", "label": "Leave Italy out"}], ["no"],
                        power="italy", side=s)
        return n == 0

    def _calls_att(self) -> bool:
        return self._calls("attacker")

    def _calls_def(self) -> bool:
        return self._calls("defender")

    # ── 8.2, 14.2: the Alliance Shift Step ───────────────────────────────────
    def _shift(self) -> bool:
        w = self.w
        if w.get("shifted"):
            return True
        w["shifted"] = True
        if self.auto:
            asked = [p for p in SETTLE.shifters(self) if not self._shift_one(p)]
            return not asked
        att, d = w["attacker"], w["primary"].get("defender")
        if d not in PLAYERS and d != "italy":
            return True
        a = alliance_pos(self.ms, att)
        p = alliance_pos(self.ms, d)
        if a is None or p is None:
            self.line(f"Alliance shift (8.2): {self.n(att)} or {self.n(d)} has no alliance marker on the track")
            return True
        if a:
            self._shift_line(d, 1 if a < 0 else -1, f"away from {self.n(att)} (8.2)")
            return True
        if d == "italy" and len(self.side("defender")) == 1:
            r = self.die(6, "IE 8.2 Italy attacked by a neutral power without aid: 1-3 TE, 4-6 TA")
            self._shift_line(d, 1 if r <= 3 else -1, f"die {r}: {'1-3 TE' if r <= 3 else '4-6 TA'} (8.2)")
            return True
        if p == 0:
            self.choice(d, "war_shift", "8.2", f"Both {self.n(att)} and you are neutral: choose where you shift (8.2)",
                        [{"id": "te", "label": "Towards the Triple Entente"}, {"id": "ta", "label": "Towards the Triple Alliance"}],
                        ["te"], power=d)
            return False
        if self.r["neutral_attacker_shift"] == "away":
            self._shift_line(d, -1 if p < 0 else 1, f"away from neutral {self.n(att)}, towards committed (8.2; IE-R17 reading)")
        else:
            self.line(f"Alliance shift (8.2): {self.n(att)} is neutral, {self.n(d)} stays (IE-R17 reading)")
        return True

    def _shift_one(self, p: str) -> bool:
        """8.2, 14.2: one defender's shift; False when it is asked where (both neutral)."""
        w, att = self.w, self.w["attacker"]
        a, pos = alliance_pos(self.ms, att), alliance_pos(self.ms, p)
        aider = next((q for q in SETTLE.shifters(self) if q in PLAYERS), None) if p == "italy" else None
        if a is None or pos is None:
            self.line(f"Alliance shift (8.2): {self.n(att)} or {self.n(p)} has no alliance marker on the track")
        elif a:
            self._shift_line(p, 1 if a < 0 else -1, f"away from {self.n(att)} (8.2)")
        elif p == "italy" and aider is None:
            r = self.die(6, "IE 8.2 Italy attacked by a neutral power without aid: 1-3 TE, 4-6 TA")
            self._shift_line(p, 1 if r <= 3 else -1, f"die {r}: {'1-3 TE' if r <= 3 else '4-6 TA'} (8.2)")
        elif pos == 0 and p == "italy":
            # READING (14.2, "Special"): both shift away from a neutral attacker: Italy to its aider's side
            q = alliance_pos(self.ms, aider)
            if q:
                self._shift_line(p, 1 if q > 0 else -1, f"with {self.n(aider)}, which aids it (14.2)")
            else:
                w["italy_follows"] = True             # its aider is asked now: Italy goes the same way (answer)
        elif pos == 0:
            self.choice(p, "war_shift", "8.2", f"Both {self.n(att)} and you are neutral: choose where you shift (8.2)",
                        [{"id": "te", "label": "Towards the Triple Entente"}, {"id": "ta", "label": "Towards the Triple Alliance"}],
                        ["te"], power=p)
            return False
        elif self.r["neutral_attacker_shift"] == "away":
            self._shift_line(p, -1 if pos < 0 else 1, f"away from neutral {self.n(att)}, towards committed (8.2; IE-R17 reading)")
        else:
            self.line(f"Alliance shift (8.2): {self.n(att)} is neutral, {self.n(p)} stays (IE-R17 reading)")
        return True

    def _shift_line(self, p: str, step: int, why: str, limit: bool = False) -> None:
        if limit:
            pos = alliance_pos(self.ms, p)
            to = (pos or 0) + step
            if pos == 0 and p != "italy" and abs(to) == 1 and \
                    AL.members(self.ms, "ta" if to < 0 else "te", p) >= AL.MAX_PLAYERS:
                self.line(f"Alliance shift: {self.n(p)} stays, the alliance has three players (8.4)")
                return
        mv = shift(self.ms, p, step)
        if mv:
            self.line(f"Alliance shift: {self.n(p)} {_box(mv[0])} → {_box(mv[1])}, {why}")
        else:
            self.line(f"Alliance shift: {self.n(p)} cannot move further, {why}")

    # ── 14.3: initiative and war budgets ─────────────────────────────────────
    def _budget(self) -> bool:
        return self._cards("war_maneuver")        # IE-023, IE-024, IE-063

    def _maneuver(self) -> None:
        w = self.w
        cards = w.get("cards") or {}
        part = [p for p in self.side("attacker") + self.side("defender") if p in PLAYERS]
        rank: Dict[str, tuple] = {}
        for p in part:
            rank[p] = (-int((cards.get(p) or {}).get("cp") or 0), 0 if p == "germany" else 1, -industry(self.ms, p))
        order = sorted(part, key=lambda p: rank[p])
        # ties left after GE and industry: a die each (H-15), rerolled until they differ
        out: List[str] = []
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and rank[order[j + 1]] == rank[order[i]]:
                j += 1
            group = order[i:j + 1]
            if len(group) > 1:
                rolls = {}
                for _ in range(20):
                    rolls = {p: self.die(6, f"IE 14.3 initiative tie: {self.n(p)}") for p in group}
                    if len(set(rolls.values())) == len(group):
                        break
                group = sorted(group, key=lambda p: -rolls[p])
                self.line("Initiative tie (14.3): " + ", ".join(f"{self.n(p)} {rolls[p]}" for p in group))
            out += group
            i = j + 1
        if "italy" in self.side("attacker") + self.side("defender"):
            out.append("italy")                # H-15: Italy always last
        first = [p for p in w.get("rapid") or [] if p in out]          # IE-063: it "automatically moves first"
        out = first + [p for p in out if p not in first]
        budget = {}
        for p in out:
            if p == "italy":
                budget[p] = ITALY_BUDGET
                continue
            b = int((cards.get(p) or {}).get("cp") or 0) + industry(self.ms, p)
            if p == "france" and STAB.government(self.ms) == 0:
                b += SECOND_EMPIRE_BONUS       # 33.3, the Second Empire
            budget[p] = b
        if "germany" in out:
            w["ge_free"] = {"used": 0}                   # 33.1 Superior Staff Work: war_moves._deploy
        w.update({"stage": "maneuver", "step": None, "initiative": out, "budget": budget, "passed": [],
                  "turn_of": out[0] if out else None})
        if "italy" in out:
            # IE-R2 open: 15.4.1 (the primary belligerent of its side) is followed here
            w["italy_by"] = w["primary"].get(side_of(w, "italy") or "attacker")
        self.line("The Maneuver Step (15.0): initiative " + (", ".join(self.n(p) for p in out) or "nobody")
                  + "; war budgets " + (", ".join(f"{self.n(p)} {budget[p]}" for p in out) or "none")
                  + " (14.3)", initiative=out, budget=budget)

    # ── answers ──────────────────────────────────────────────────────────────
    def answer(self, c: dict, picks: List[str], card: Optional[dict]) -> str:
        """Apply an answered war choice (its picks judged before). The journal text."""
        w, k, d = self.w, c["kind"], c.get("data") or {}
        self.st["pending"] = [p for p in self.st.get("pending") or [] if p.get("id") != c["id"]]
        pick = picks[0] if picks else None
        p = d.get("power")
        card_txt = f" with {card['nid']} ({card['cp']} CP)" if card else ""
        if k == "war_defend":
            if pick == "surrender":
                w["result"] = {"how": "surrender", "by": p, "winner": "attacker", "surrendered": "defender"}
                w["primary"]["defender"] = p
                return f"{cap(self.n(p))} surrenders at once (13.6): a major victory for {self.n(w['attacker'])}"
            if pick == "abandon":
                txt = self._abandon(p, d.get("minor"))
                w["primary"]["defender"] = d.get("minor")
                return txt
            w["primary"]["defender"] = p
            if p not in self.side("defender"):
                self.w["sides"]["defender"].insert(0, p)
            if card:
                w["cards"][p] = card
            card_txt += self._aided_qing(p, d.get("minor"))
            return (f"{cap(self.n(p))} {'defends ' + self.n(d.get('minor')) if d.get('minor') else 'fights'}{card_txt}"
                    f"{'' if card else ' with no card: its budget is its industry (H-12 reading)'} (13.7)")
        if k == "war_second":
            if pick == "abandon":
                return self._abandon(p, d.get("minor"))
            self.add("defender", p)
            if card:
                w["cards"][p] = card
            card_txt += self._aided_qing(p, d.get("minor"))
            return (f"{cap(self.n(p))} {'defends ' + self.n(d.get('minor')) if d.get('minor') else 'fights'}{card_txt} (13.7)")
        if k == "war_primary":
            led = w.setdefault("led", {"votes": {}, "of": []})
            me = c["who"]
            if me != w["attacker"]:
                led["votes"][me] = pick
                if len(led["votes"]) < 2:
                    return f"{cap(self.n(me))} names {self.n(pick)} as the primary defender (14.1)"
                if len(set(led["votes"].values())) > 1:
                    self._ask_lead(w["attacker"], led["of"], "The two players attacked do not agree: you decide who the "
                                                             "primary defender is (14.1)")
                    return "The two players attacked do not agree on the primary defender: the attacker decides (14.1)"
            w["primary"]["defender"] = pick
            return f"{cap(self.n(pick))} is the primary defender (14.1)"
        if k == "war_balance":
            if pick == "yes":
                return self._balance_in(c["who"] if d.get("minor") else None)
            w["balance"]["in"] = False
            self.draws.append(p)
            return f"{cap(self.n(c['who']))} declines {self.n(p)}'s offer: {self.n(p)} draws a card (Balance of Power)"
        if k == "war_base":
            self._control(pick, p)
            return f"{cap(self.n(p))} takes control of {sname(self.b, pick)} (Balance of Power)"
        if k == "war_aid":
            minor = d.get("minor")
            if pick == "refuse":
                txt = f"{cap(self.n(p))} refuses to aid {self.n(minor)} (13.4.2)"
                if minor == "italy":
                    mv = mpit_add(self.ms, "italy", "neutral", 10)
                    if mv:
                        txt += f"; Italy's neutral influence {mv[0]} → {mv[1]} (13.4.1)"
                return txt
            w["primary"]["defender"] = p
            self.w["sides"]["defender"].insert(0, p)
            w["aid_queue"] = []
            if card:
                w["cards"][p] = card
            txt = f"{cap(self.n(p))} aids {self.n(minor)} and defends it{card_txt} (13.4.2)"
            if minor != "italy":
                txt += self._ally_with(p, minor) + self._aided_qing(p, minor)
            return txt
        if k == "war_call":
            if pick == "no":
                return f"{cap(self.n(c['who']))} does not call {self.n(p)} (14.0)"
            if p == "italy":
                self.add(d.get("side"), "italy")
                return f"{cap(self.n(c['who']))} brings Italy into the war (14.0, 15.4.1)"
            truce = self._truce_bar(p, other(d.get("side")))
            self.choice(p, "war_join", "14.0", f"{cap(self.n(c['who']))} calls you to its war (14.0): join with a card "
                                              "for the budget, or refuse" + (f" ({truce}: refusing costs nothing)" if truce else ""),
                        ([] if truce else [{"id": "join", "label": "Join: a card for the war budget (14.0)"}])
                        + [{"id": "refuse", "label": "Refuse" + ("" if truce or d.get("free") else " (14.0: the penalty of your alliance box)")}],
                        ["refuse"], card=not truce, power=p, side=d.get("side"), **({"free": True, "asked": True} if d.get("free") else {}))
            return f"{cap(self.n(c['who']))} calls {self.n(p)} to the war (14.0)"
        if k == "war_join":
            s = d.get("side")
            if pick == "join":
                self.add(s, p)
                if not d.get("free") or d.get("asked"):
                    w.setdefault("joined", {})[p] = s
                if card:
                    w["cards"][p] = card
                return f"{cap(self.n(p))} joins the war on the {s}'s side{card_txt} (14.0)"
            if d.get("free"):
                return f"{cap(self.n(p))} stays out of the war"
            return self._refuse(p, other(s))
        if k == "war_shift":
            mv = shift(self.ms, p, 1 if pick == "te" else -1)
            txt = (f"{cap(self.n(p))} shifts {_box(mv[0])} → {_box(mv[1])} (8.2)" if mv
                   else f"{cap(self.n(p))} cannot shift (8.2)")
            if w.pop("italy_follows", None):
                mv = shift(self.ms, "italy", 1 if pick == "te" else -1)
                txt += f"; Italy with it, {_box(mv[0])} → {_box(mv[1])} (14.2)" if mv else ""
            return txt
        if k == "war_marker":
            return SETTLE.take_marker(self, p, pick, d.get("space"))
        if k == "war_award":
            return SETTLE.awarded(self, c, pick)
        if k == "war_free":
            return f"{cap(self.n(p))} has made its free moves (17.0)"
        if k == "war_surrender":
            if pick == "refuse":
                return f"{cap(self.n(c['who']))} refuses {self.n(p)}'s surrender: the war goes on (15.5)"
            w.update(result=dict(d.get("result") or {}), stage="ended", turn_of=None, impulse=None, jno={})
            w.pop("offer", None)
            w.pop("j9", None)
            return f"{cap(self.n(c['who']))} accepts {self.n(p)}'s surrender (15.5)"
        if k == "war_consent":
            con = w.get("consent") or {}
            me = c["who"]
            if pick == "refuse":
                self.st["pending"] = [p for p in self.st.get("pending") or [] if p.get("kind") != "war_consent"]
                w.pop("consent", None)
                w.pop("offer", None)
                return f"{cap(self.n(me))} refuses the treaty option imposed on it: no peace, the war goes on (16.1.4)"
            con["left"] = [q for q in con.get("left") or [] if q != me]
            if not con["left"]:
                w.update(result=dict(con.get("result") or {}), stage="ended", turn_of=None, impulse=None, jno={})
                for key in ("offer", "j9", "consent"):
                    w.pop(key, None)
            return f"{cap(self.n(me))} consents to the treaty option imposed on it (16.1.4)"
        if k == "war_victory":
            w.setdefault("peace", {})["victory"] = self._vic(pick)
            return f"The moderator rules {VICTORY_LABEL.get(pick, pick)} (16.1)"
        if k == "war_treaty":
            return self._apply_treaty(c, picks)
        if k == "war_confed":
            return self._confederation(pick)
        if k == "war_blockade":
            if pick == "enforce":
                self._card_marker(p, "card_minus1")
                return f"The blockade of {self.n(p)} is enforced (17.1): a -1 card marker"
            return f"The blockade of {self.n(p)} is waived (17.1)"
        return ""

    def _aided_qing(self, p: str, minor: Optional[str]) -> str:
        """13.4.4: whoever aids the Qing in a war of conquest gains a +1 card marker, whatever the war's outcome."""
        if minor != "qing" or self.w.get("aim") != "conquest":
            return ""
        self._card_marker(p, "card_plus1")
        return ", and gains a +1 card marker for it (13.4.4)"

    def _ally_with(self, p: str, minor: str) -> str:
        """The aider allies with the minor (13.4.2): its diplomacy marker there turns to its
        ally side, or one is placed in the minor's space, if the counter mix has one."""
        rel = self.rel()
        ctl, b = rel.ctl, self.b
        home = next((s for s in b.spaces if ctl.natural_minor(s) == minor), None)
        mine = next((m for m in self.ms if m.get("type") == f"{p}_dipl" and ctl.owner(m.get("space")) == minor), None)
        if mine is not None:
            mine["face"] = 1
            return f"; its diplomacy marker on {self.n(minor)} turns to its ally side"
        if home is None:
            return ""
        if self.auto and SETTLE.counters_left(self, p) <= 0:
            return SETTLE.need_marker(self, p, home, minor)
        if sum(1 for m in self.ms if m.get("type") == f"{p}_dipl") >= int((b.pieces.get(f"{p}_dipl") or {}).get("count") or 5):
            return "; no diplomacy marker left to mark the alliance (4.2): by hand"
        self.ms[:] = [m for m in self.ms if not (b.group(m) == "diplomacy" and m.get("space") == home)]
        self.ms.append({"kind": "piece", "type": f"{p}_dipl", "space": home, "face": 1})
        return f"; its ally marker placed in {sname(b, home)}"

    def _truce_bar(self, p: str, enemy_side: str) -> Optional[str]:
        rel = self.rel()
        for q in self.side(enemy_side):
            if q in PLAYERS and rel.truce(p, q):
                return f"a truce with {self.n(q)}"
        return None

    def _refuse(self, p: str, enemy_side: str) -> str:
        """G-12 (14.0): refusing a call. Aligned: +5 neutral influence; committed: -1 stability and
        +10 neutral influence; nothing if joining would break a truce."""
        truce = self._truce_bar(p, enemy_side)
        if truce:
            return f"{cap(self.n(p))} refuses the call: {truce}, no penalty (14.0)"
        pos = alliance_pos(self.ms, p) or 0
        txt = f"{cap(self.n(p))} refuses the call (14.0)"
        if abs(pos) == 1:
            mv = mpit_add(self.ms, p, "neutral", 5)
            txt += f": aligned, neutral influence {mv[0]} → {mv[1]}" if mv else ": aligned, no neutral MPIT marker"
        elif abs(pos) == 2:
            self.stability(p, -1, "a call to war refused while committed (14.0)")
            mv = mpit_add(self.ms, p, "neutral", 10)
            txt += ": committed, -1 stability" + (f", neutral influence {mv[0]} → {mv[1]}" if mv else "")
        return txt

    # ── 16.0: the Victory Step ───────────────────────────────────────────────
    def _vic(self, kind: str, winner: Optional[str] = None) -> dict:
        if winner is None:
            winner = {"normal": "attacker", "defensive": "defender"}.get(kind)
        return {"type": kind, "winner": winner, "options": VICTORY_OPTIONS.get(kind, 0) if winner else 0}

    def victory(self) -> Optional[dict]:
        """16.1 (H-32) from how IE-5b says the war ended, war["result"]:
          {"type": major|normal|defensive|negotiated|white, "winner": attacker|defender} as given; or
          IE-5b's {"how": ..., "by": power, "winner": side} (older tests write "by" for "how"):
          "surrender": a major victory for the winner (13.6, 15.5);
          "capital": a primary belligerent's capital occupied, major (16.1.1);
          "white" | "negotiated" (with "winner" and "options" if the table gives them);
          "passes" (or nothing): from the map. Normal if the attacker's side occupies every
          target (IE-R4: "control" read as occupy); defensive if the defender's side occupies a space
          the attacker controlled when it declared (IE-R5: at the end of the war), or blockades it
          (17.1); neither, a white peace; both, the moderator rules (None).
        "knocked_out": [powers] (15.6): each gives its knocker's side one option against it."""
        w = self.w
        res = dict(w.get("result") or {})
        # IE-5b (war_moves._finish) writes "how" (and "by", the power that surrendered or made peace)
        how = res.get("how") or res.get("by")
        if res.get("type") in VICTORY_OPTIONS:
            v = self._vic(res["type"], res.get("winner"))
            if res["type"] in ("negotiated",) and res.get("options") is not None:
                v["options"] = int(res["options"])
            return v
        by = how
        if by == "surrender":
            return self._vic("major", res.get("winner") or other(res.get("surrendered") or "defender"))
        if by == "capital":
            if self.auto and w["primary"].get(other(res.get("winner") or "attacker")) not in PLAYERS:
                return self._vic("normal", res.get("winner") or "attacker")     # 16.1.1: never major against a non-player
            return self._vic("major", res.get("winner") or "attacker")
        if by == "white":
            return self._vic("white")
        if by == "negotiated":
            # H-32 "binding": the terms the two primary belligerents agreed (war_moves' war_end:
            # winner, options, terms); an older result with a winner and no number gives 1
            v = self._vic("negotiated", res.get("winner"))
            n = res.get("options")
            v["options"] = (int(n) if n is not None else 1) if res.get("winner") else 0
            if res.get("terms"):
                v["terms"] = str(res["terms"])
            if res.get("picks") and v["winner"]:
                v["picks"] = list(res["picks"])
                v["options"] = max(v["options"], len(v["picks"]))
            return v
        rel = self.rel()
        att, dfn = self.side_set("attacker"), self.side_set("defender")
        tg = list(w.get("targets") or [])
        normal = bool(tg) and all((rel.ctl.occupier(t) in att) or rel._liberated_by(w["attacker"], t) for t in tg)
        defensive = any(rel.ctl.occupier(s) in dfn for s in w.get("att_spaces") or [])
        from .loc import Loc
        if not defensive and w["attacker"] in PLAYERS:
            defensive = Loc(rel, w["attacker"]).blockaded()
        if normal and defensive:
            if self.auto:
                return self._vic("normal")           # 16.1.3: defensive only where the attacker did not reach its aims
            return None
        return self._vic("normal" if normal else "defensive" if defensive else "white")

    def _victory(self) -> bool:
        w = self.w
        pz = w.setdefault("peace", {})
        if pz.get("victory"):
            return True
        if pz.get("victory_asked"):
            return True
        v = self.victory()
        if v is None:
            pz["victory_asked"] = True
            self.choice("moderator", "war_victory", "16.1",
                        "The attacker's side occupies every target and the defender's side holds an attacker's space "
                        "or blockades it: rule the victory (16.1)",
                        [{"id": "normal", "label": "A normal victory for the attacker"},
                         {"id": "defensive", "label": "A defensive victory for the defender"},
                         {"id": "white", "label": "A white peace"}], ["white"])
            return False
        pz["victory"] = v
        win = v.get("winner")
        self.line(f"Victory (16.1): {VICTORY_LABEL[v['type']]}"
                  + (f" for {self.n(w['primary'].get(win))}'s side" if win else "")
                  + (f", {v['options']} treaty option{'s' if v['options'] != 1 else ''}" if v.get("options") else "")
                  + (f"; the terms agreed, binding (H-32): {v['terms']}" if v.get("terms") else ""),
                  victory=v)
        if v["type"] == "major" and win:
            winp, losp = w["primary"].get(win), w["primary"].get(other(win))
            if winp in PLAYERS and losp in PLAYERS:          # 16.1.1: never against non-players
                self.stability(winp, 1, "a major victory (16.1.1)")
                self.stability(losp, -1, "a major defeat (16.1.1)")
        return True

    # ── 16.2: the treaty ─────────────────────────────────────────────────────
    def _targets_of(self, loser: str) -> List[str]:
        """The targets a territorial cession takes from loser: all of them from the primary
        belligerent; from an ally knocked out, only those it controls (16.1.6)."""
        w = self.w
        tg = list(w.get("targets") or [])
        if loser in (w["primary"].get("defender"), None):
            return tg
        ctl = self.rel().ctl
        return [t for t in tg if ctl.controller(t) == loser]

    def _overland(self, p: str) -> Optional[set]:
        """16.2.5: the spaces joined by land to p's capital through its own spaces; None where
        p does not control its capital (nothing to trace to)."""
        from ... import ie_tracks as IT
        reach = IT.land_reach(self.ms, p)
        return reach or None

    def others(self, win: str) -> List[str]:
        """16.2: the losing side's players besides its primary belligerent: a treaty option may be imposed on them
        too. One knocked out gives its own option (16.1.6), so none here."""
        w, s = self.w, other(win)
        out = set((w.get("result") or {}).get("knocked_out") or w.get("knocked_out") or [])
        return [p for p in self.side(s) if p in PLAYERS and p != w["primary"].get(s) and p not in out]

    def treaty_options(self, win: str, loser: str, n: int, others: Iterable[str] = ()) -> List[dict]:
        """The options against loser; and against each of `others`, their ids ending in @power."""
        out = self._options_on(win, loser)
        for q in others:
            for o in self._options_on(win, q, ally=True):
                kind = o["id"].partition(":")[0]
                out.append(dict(o, id=f"{o['id']}@{q}", label=o["label"] + (f", {self.n(q)}'s" if kind in ("righteous", "colonial")
                                                                           else "")))
        return out

    def _options_on(self, win: str, loser: str, ally: bool = False) -> List[dict]:
        w = self.w
        rel = self.rel()
        ctl, b = rel.ctl, self.b
        winside = self.side_set(win)
        out: List[dict] = []
        tg = self._targets_of(loser) if not ally else []         # the cession's targets are asked of the primary belligerent
        if win == "attacker" and tg:
            label = "liberate" if w.get("aim") == "liberation" else "take control of"
            out.append({"id": "territorial", "label": f"Territorial cession: {label} " + ", ".join(sname(b, t) for t in tg)})
        if loser not in PLAYERS:
            return out
        mins = sorted(rel.allied_minors(loser))
        if w.get("aim") == "unification" and w["attacker"] == "germany" and win == "attacker":
            ger = [m for m in mins if m in GERMAN_MINORS]
            if ger:
                out.append({"id": "realign:german", "label": "Realignment: every German minor allied to "
                                                             f"{self.n(loser)} ({', '.join(self.n(m) for m in ger)})"})
        else:
            for m in mins:
                if m == "csa":                       # IE-032: a permanent alliance
                    continue
                out.append({"id": f"realign:{m}", "label": f"Realignment: {self.n(m)}, {self.n(loser)}'s ally"})
        if (win == "attacker" or self.r["reparations_defender"]) and \
                any(ctl.occupier(s) in winside and ctl.is_home(loser, s) for s in b.spaces):
            out.append({"id": "reparations", "label": f"War reparations: +1 card marker, -1 for {self.n(loser)}"})
        if win == "defender":
            major = (w.get("peace") or {}).get("victory", {}).get("type") == "major"
            for s in sorted(b.spaces):
                sp = b.spaces[s]
                holder = ctl.controller(s)
                enemy_key = holder == loser and s != "india" and sp.get("type") in ("key", "territory") and \
                    (major or ctl.occupier(s) in winside)
                own_home = not ally and ctl.is_home(w["primary"].get("defender") or "", s) and \
                    (ctl.controller(s) if self.auto else ctl.holder(s)) in self.side_set("attacker")
                back = self._home_of(s, winside) if self.auto and not own_home and not ally else None
                # a home space goes back to its owner with no occupation and no LoC; the enemy's needs one at peace
                if own_home or back or (enemy_key and self._traces(s)):
                    q = self._player_of(holder) if own_home or back else None
                    out.append({"id": f"righteous:{s}" + (f"@{q}" if q in self.others(win) else ""),
                                "label": f"Righteous defense: {sname(b, s)}"
                                         + (f", back to {self.n(back)}" if back else "")})
                if self.auto and holder == loser and sp.get("nat") and ctl.occupier(s) in winside and not own_home and not back:
                    out.append({"id": f"righteous:lib/{s}", "label": f"Righteous defense: liberate {sname(b, s)}, "
                                                                     "a new minor power allied to you"})
        home = self._overland(loser)
        for s in sorted(b.spaces):
            sp = b.spaces[s]
            if ctl.controller(s) != loser or s == "india":               # 33.2.2: only the UK can control India
                continue
            # 16.2.5: a key with no contiguous overland LoC to its player's capital, on any map
            # (Germany's own lands count as territorial from the start, as on its keys track: ie_tracks)
            own_land = loser == "germany" and sp.get("unif") == "germany"
            colonial_key = b.is_key(s) and not own_land and (s not in home if home else
                                                             sp.get("map") not in (None, "main"))
            if s in COLONIAL_HOME:
                if ctl.occupier(s) in winside:
                    out.append({"id": f"colonial:{s}", "label": f"Colonial cession: {sname(b, s)} (occupied)"})
            elif colonial_key or sp.get("type") == "navalbase":
                out.append({"id": f"colonial:{s}", "label": f"Colonial cession: {sname(b, s)}"})
        return out

    def _home_of(self, sid: str, side: set) -> Optional[str]:
        """16.2.4: the ally of the defending side whose home space, controlled by the attacker's, this is."""
        ctl = self.rel().ctl
        if ctl.controller(sid) not in self.side_set("attacker"):
            return None
        return next((q for q in sorted(side) if q != self.w["primary"].get("defender") and ctl.is_home(q, sid)), None)

    def _player_of(self, p: Optional[str]) -> Optional[str]:
        return p if p in PLAYERS else self.rel().allies.get(p)

    def imposed_on(self, win: str, picks: Iterable[str]) -> List[str]:
        """16.1.4: the players of the losing side, besides its primary belligerent, whose own (or whose minor
        allies') the options take: a negotiated peace needs their consent."""
        prim, ctl, out = self.w["primary"].get(other(win)), self.rel().ctl, []
        for p in picks:
            p, _, q = p.partition("@")
            kind, _, arg = p.partition(":")
            hit = [q] if q else [self._player_of(ctl.controller(t)) for t in (
                self._targets_of(prim) if kind == "territorial" else [arg] if kind == "righteous" else [])]
            out += [x for x in hit if x in PLAYERS and x != prim and x in self.side(other(win)) and x not in out]
        return out

    def _traces(self, sid: str) -> bool:
        """16.2.4: "The defender must be able to trace a LoC to chosen space during peacetime"."""
        dfn = self.w["primary"].get("defender")
        if not self.auto or not dfn:
            return True
        from .loc import Loc
        if getattr(self, "_loc_dfn", None) is None:
            self._loc_dfn = Loc(self.rel(war=False), dfn)
        return self._loc_dfn.has_loc(sid)

    def _apply_treaty(self, c: dict, picks: List[str]) -> str:
        d = c.get("data") or {}
        win, loser = d.get("side"), d.get("loser")
        winp = self.w["primary"].get(win)
        done = []
        for p in picks:
            p, _, q = p.partition("@")                         # 16.2: imposed on an enemy who is not the primary belligerent
            kind, _, arg = p.partition(":")
            done.append(self._option(kind, arg, winp, q or loser))
        pz = self.w.setdefault("peace", {})
        pz.setdefault("options", []).extend(picks)
        txt = f"Treaty (16.2): {'; '.join(x for x in done if x) or 'nothing'}"
        if sum(1 for p in picks if "@" not in p) + int(d.get("agreed") or 0) >= 2 and loser == self.w["primary"].get(other(win)):
            txt += "; " + self._harsh(winp, loser)
        return txt

    def _control(self, sid: str, p: str) -> None:
        """In place: p takes control of sid (its control marker, or its own colours back)."""
        b = self.b
        self.ms[:] = [m for m in self.ms if not (m.get("space") == sid and b.group(m) in ("influence", "minor_control", "imp"))]
        sp = b.spaces.get(sid) or {}
        if sp.get("home") == p:
            return
        if p in PLAYERS:
            self.ms.append({"kind": "piece", "type": f"{p}_infl", "space": sid, "face": 1})
        elif f"m_{p}_control" in b.pieces:
            self.ms.append({"kind": "piece", "type": f"m_{p}_control", "space": sid})
        elif sp.get("home") != "minor" or Control(self.ms, b).natural_minor(sid) != p:
            self.ms.append({"kind": "piece", "type": "imp", "space": sid})

    def _option(self, kind: str, arg: str, winp: str, loser: str) -> str:
        w, b = self.w, self.b
        rel = self.rel()
        ctl = rel.ctl
        if kind == "territorial":
            tg = self._targets_of(loser)
            if self.r["cession_unoccupied"] == "occupied":
                tg = [t for t in tg if ctl.occupier(t) in self.side_set("attacker") or rel._liberated_by(w["attacker"], t)]
            if w.get("aim") == "liberation":
                for t in tg:
                    self._liberate(t, w["attacker"])
                return "liberated: " + (", ".join(sname(b, t) for t in tg) or "none") + " (13.1.1, 16.2.1)"
            to = w.get("beneficiary") if w.get("aim") == "italian_unification" else winp
            minors = {ctl.owner(t) for t in tg} - set(PLAYERS) - {None, "italy"}
            for t in tg:
                self._control(t, to)
                if w.get("aim") != "italian_unification":
                    SETTLE.gained(self, winp, "attacker", t)
            txt = f"{', '.join(sname(b, t) for t in tg) or 'nothing'} to {self.n(to)} (16.2.1)"
            if w.get("aim") == "unification" and to == "austria":            # 33.4: a minor power taken whole
                left = Control(self.ms, b)
                for m in sorted(m for m in minors if not any(left.owner(s) == m for s in b.spaces)):
                    from .nonplayer import disband
                    self.ms[:] = disband(self.ms, m, b)
                    txt += f"; {self.n(m)}'s units are eliminated (33.4)"
            if w.get("aim") == "italian_unification":
                w["unify"] = winp
                txt += "" if self.gv.get("ie_events_on") or self.auto else "; the unification roll (22.1.5) is made by hand"
            return txt
        if kind == "realign":
            mins = [m for m in rel.allied_minors(loser) if m in GERMAN_MINORS] if arg == "german" else [arg]
            moved, more = [], ""
            for m in mins:
                mk = next((x for x in self.ms if x.get("type") == f"{loser}_dipl" and int(x.get("face") or 0) == 1
                           and ctl.owner(x.get("space")) == m), None)
                if mk is None:
                    continue
                moved.append(self.n(m))
                if self.auto and winp in PLAYERS and SETTLE.counters_left(self, winp) <= 0:      # 4.2: asked which one goes there
                    self.ms.remove(mk)
                    more = SETTLE.need_marker(self, winp, mk["space"], m)
                    continue
                mk["type"] = f"{winp}_dipl"
            return f"realignment: {', '.join(moved) or 'nothing'} now allied to {self.n(winp)} (16.2.2)" + more
        if kind == "reparations":
            self._card_marker(winp, "card_plus1")
            self._card_marker(loser, "card_minus1")
            SETTLE.gained(self, winp, self._side_won(winp), card=True)
            return f"war reparations: {self.n(winp)} +1 card marker, {self.n(loser)} -1 (16.2.3)"
        if kind == "righteous" and arg.startswith("lib/"):
            sid = arg[4:]
            self._liberate(sid, winp)
            return f"righteous defense: {sname(b, sid)} liberated, allied to {self.n(winp)} (16.2.4)"
        if kind in ("righteous", "colonial") and self.auto:
            back = self._home_of(arg, self.side_set("defender")) if kind == "righteous" else None
            self._control(arg, back or winp)
            if not back:
                SETTLE.gained(self, winp, self._side_won(winp), arg)
            return f"{TREATY[kind][0].lower()}: {sname(b, arg)} to {self.n(back or winp)} ({TREATY[kind][1]})"
        if kind in ("righteous", "colonial"):
            self._control(arg, winp)
            return f"{TREATY[kind][0].lower()}: {sname(b, arg)} to {self.n(winp)} ({TREATY[kind][1]}; " \
                   + ("the LoC is checked by hand)" if kind == "righteous" else "no occupation needed)")
        return ""

    def _side_won(self, winp: str) -> str:
        return "attacker" if winp == self.w["primary"].get("attacker") else "defender"

    def _liberate(self, sid: str, liberator: str) -> None:
        """13.1.1: a liberated space becomes an independent minor power allied to the liberator."""
        b = self.b
        self.ms[:] = [m for m in self.ms if not (m.get("space") == sid and (
            b.group(m) in ("influence", "minor_control", "imp", "diplomacy", "woi") or m.get("type") == "woi"))]
        sp = b.spaces.get(sid) or {}
        if sp.get("home") != "minor":
            self.ms.append({"kind": "piece", "type": "imp", "space": sid})
        if sum(1 for m in self.ms if m.get("type") == f"{liberator}_dipl") < \
                int((b.pieces.get(f"{liberator}_dipl") or {}).get("count") or 5):
            self.ms.append({"kind": "piece", "type": f"{liberator}_dipl", "space": sid, "face": 1})
        elif self.auto and liberator in PLAYERS:
            SETTLE.need_marker(self, liberator, sid, None)

    def _card_marker(self, p: str, kind: str) -> None:
        if p in PLAYERS:
            STAB.take_card_marker(self.ms, p, kind)

    def _harsh(self, a: str, b: str) -> str:
        """G-4 (8.3): harsh terms, two options on the primary belligerent: both shift away from
        each other (8.4 holds); both neutral, a die (1-3 the winner towards the Entente)."""
        pa, pb = alliance_pos(self.ms, a), alliance_pos(self.ms, b)
        if pa is None or pb is None or a not in PLAYERS or b not in PLAYERS:
            return "harsh terms: no alliance shift (a non-player)"
        if pa == pb and (pa == 0 or self.auto):      # READING: both in the same box, whichever, as both neutral
            r = self.die(6, f"IE 8.3 harsh terms, both {'neutral' if pa == 0 else 'in the same box'}: {self.n(a)} 1-3 TE, 4-6 TA")
            sa = 1 if r <= 3 else -1
            why = f"harsh terms, die {r} (8.3)"
        elif pa == pb:
            return "harsh terms: no shift, both in the same box (8.3, by hand)"
        else:
            sa = -1 if pa < pb else 1
            why = "harsh terms (8.3)"
        self._shift_line(a, sa, why, limit=True)
        self._shift_line(b, -sa, why, limit=True)
        return "harsh terms: both shift away from each other (8.3)"

    def _treaty(self) -> bool:
        w = self.w
        pz = w.setdefault("peace", {})
        if pz.get("treaty_asked"):
            return True
        pz["treaty_asked"] = True
        v = pz.get("victory") or {}
        win = v.get("winner")
        opened = 0
        if win and v.get("options"):
            loser = w["primary"].get(other(win))
            n = int(v["options"])
            agreed = self._agreed(win, loser, v) if self.auto and v.get("picks") else []
            if n > len(agreed):
                opened += self._treaty_choice(win, loser, n - len(agreed), taken=agreed)
        for ko in (w.get("result") or {}).get("knocked_out") or []:
            ks = side_of(w, ko)
            if ks and ko != w["primary"].get(ks):
                opened += self._treaty_choice(other(ks), ko, 1, knockout=True)
        return opened == 0

    def _agreed(self, win: str, loser: str, v: dict) -> List[str]:
        """16.1.4: "If players agreed on a specific treaty option ... that agreement is binding"."""
        ids = {o["id"] for o in self.treaty_options(win, loser, 2, self.others(win))}
        picks = [p for p in v["picks"] if p in ids]
        if picks:
            self.line(self._apply_treaty({"data": {"side": win, "loser": loser}}, picks) + " (as agreed, 16.1.4)")
        return v["picks"]

    def _award(self) -> bool:
        return SETTLE.award(self) if self.auto else True

    def _free(self) -> bool:
        return SETTLE.free_step(self) if self.auto else True

    def _india(self) -> bool:
        return SETTLE.indian(self) if self.auto else True

    def _treaty_choice(self, win: str, loser: str, n: int, knockout: bool = False, taken: Iterable[str] = ()) -> int:
        w = self.w
        taken = list(taken)
        used = {t.partition(":")[0].partition("@")[0] for t in taken}
        on = sum(1 for t in taken if "@" not in t)
        hit = {t.partition("@")[2] for t in taken if "@" in t}
        opts = [o for o in self.treaty_options(win, loser, n, self.others(win) if self.auto and not knockout else ())
                if o["id"].partition(":")[0].partition("@")[0] not in used and (o["id"].partition("@")[2] or None) not in hit]
        kinds = []
        for o in opts:
            k = o["id"].partition(":")[0].partition("@")[0]
            if k not in kinds:
                kinds.append(k)
        pick = max((k for k in range(1, min(n, len(kinds)) + 1) if self._fits(opts, k)), default=0)
        if not pick:
            self.line(f"Treaty (16.2): no option to take against {self.n(loser)}")
            return 0
        need = "territorial" if win == "attacker" and w.get("aim") in ("liberation", "italian_unification") \
            and any(o["id"] == "territorial" for o in opts) else None
        default, seen = [], set()
        for o in sorted(opts, key=lambda o: (o["id"] != "territorial", "@" in o["id"])):
            k = o["id"].partition(":")[0].partition("@")[0]
            if k not in seen and len(default) < pick and not twice_on_one(default + [o["id"]]):
                default.append(o["id"])
                seen.add(k)
        if len(default) < pick:
            default = self._fits(opts, pick)
        winp = w["primary"].get(win)
        who = winp if winp in PLAYERS else "moderator"
        if self.auto and who == "moderator":
            # a non-player power won by itself: a player at its side chooses, else a die (READING)
            who = next((p for p in self.side(win) if p in PLAYERS), None)
            if who is None:
                picks = [need] if need else []
                while len(picks) < pick:
                    rest = [o for o in opts if o["id"].partition(":")[0].partition("@")[0] not in
                            {p.partition(":")[0].partition("@")[0] for p in picks} and not twice_on_one(picks + [o["id"]])]
                    if not rest:
                        break
                    picks.append(rest[self.die(len(rest), f"IE 16.2 {self.n(winp)}'s treaty option: {len(rest)}") - 1]["id"])
                self.line(self._apply_treaty({"data": {"side": win, "loser": loser, "agreed": on}}, picks)
                          + f" ({self.n(winp)}, by die)")
                return 0
        self.choice(who, "war_treaty", "16.2",
                    f"Treaty (16.2): choose {pick} option{'s' if pick != 1 else ''} against {self.n(loser)}"
                    + (" or its allies (one at most on each ally)" if any("@" in o["id"] for o in opts) else "")
                    + (" (an ally knocked out, 15.6)" if knockout else "") + (": each once" if pick > 1 else "")
                    + ("; territorial cession is compulsory (16.2.1)" if need else "")
                    + (f"; as agreed (binding, H-32): {((w.get('peace') or {}).get('victory') or {}).get('terms')}"
                       if not knockout and ((w.get("peace") or {}).get("victory") or {}).get("terms") else ""),
                    opts, default, pick=pick, side=win, loser=loser, compulsory=need,
                    **({"agreed": on} if on else {}))
        return 1

    @staticmethod
    def _fits(opts: List[dict], k: int) -> List[str]:
        """k options of different kinds, one at most on each enemy who is not the primary belligerent; [] if none."""
        import itertools
        heads: Dict[tuple, str] = {}
        for o in opts:
            heads.setdefault((o["id"].partition(":")[0].partition("@")[0], o["id"].partition("@")[2]), o["id"])
        for combo in itertools.combinations(heads.items(), k):
            if len({h[0] for h, _i in combo}) == k and not twice_on_one([i for _h, i in combo]):
                return [i for _h, i in combo]
        return []

    # ── 33.3, 33.5, 33.1: the national characteristics at the end of a war ─────
    def _national(self) -> bool:
        w = self.w
        pz = w.setdefault("peace", {})
        if pz.get("national_done"):
            return True
        pz["national_done"] = True
        v = pz.get("victory") or {}
        win = v.get("winner")
        if not win:
            return True
        if win == "attacker" and w.get("win_stability"):          # IE-006, IE-009, IE-012
            self.stability(w["attacker"], int(w["win_stability"]), "the war won (the card that declared it)")
        rel = self.rel()
        losp = w["primary"].get(other(win))
        if losp == "france" and v.get("type") in ("major", "normal", "defensive") and not self.great_war:
            if STAB.government(self.ms) == 0:
                _one(self.ms, "france_government")["face"] = 1
                self.line("France loses the war: it becomes the Third Republic (33.3; IE-R36 reading)")
        if "russia" in self.side(win) and rel.ctl.occupier("istanbul") == "russia":
            self._control("istanbul", "russia")
            self.gv_set["ie_second_rome"] = int(self.st.get("turn") or 1)
            self.line("Second Rome (33.5): Russia takes control of Istanbul; Ankara becomes the Ottoman capital"
                      + ("" if self.auto else " (where the server reads the capital, by hand)"))
        opened = False
        if w.get("aim") == "unification" and w["attacker"] == "germany" and win == "attacker":
            mins = [m for m in sorted(rel.allied_minors("germany")) if m in GERMAN_MINORS]
            if mins:
                self.choice("germany", "war_confed", "33.1",
                            "German Confederation (33.1): take control of one German minor ally, which is removed",
                            [{"id": m, "label": self.n(m)} for m in mins] + [{"id": "none", "label": "None"}],
                            [mins[0]], power="germany")
                opened = True
        return not opened

    def _confederation(self, minor: str) -> str:
        if minor == "none":
            return "German Confederation (33.1): no minor taken"
        b = self.b
        ctl = Control(self.ms, b)
        spaces = [s for s in b.spaces if ctl.owner(s) == minor]
        self.ms[:] = [m for m in self.ms if not (ctl.unit_power(m) == minor and (m.get("space") in b.spaces
                                                                               or m.get("space") in b.seas))]
        self.ms[:] = [m for m in self.ms if not (b.group(m) == "diplomacy" and m.get("space") in spaces)]
        for s in spaces:
            self._control(s, "germany")
        return (f"German Confederation (33.1): Germany takes control of {self.n(minor)} "
                f"({', '.join(sname(b, s) for s in spaces) or 'no space'}); its units are removed")

    # ── 17.0: the Demobilization Step ────────────────────────────────────────
    def _demob(self) -> bool:
        w = self.w
        pz = w.setdefault("peace", {})
        if pz.get("demob_done"):
            return True
        pz["demob_done"] = True
        v = pz.get("victory") or {}
        b = self.b
        rel = self.rel()
        # 17.1 the blockade, while the war's relations hold; a major victor is exempt
        from .loc import Loc
        opened = 0
        for s in ("attacker", "defender"):
            for p in self.side(s):
                if p not in PLAYERS or (v.get("type") == "major" and v.get("winner") == s):
                    continue
                if Loc(rel, p).blockaded():
                    enf = self.w["primary"].get(other(s))
                    if self.auto and enf not in PLAYERS:
                        enf = next((q for q in self.side(other(s)) if q in PLAYERS), None)
                        if enf is None:              # READING: a non-player power alone never waives it
                            self._card_marker(p, "card_minus1")
                            self.line(f"{cap(self.n(p))} is blockaded (17.1): a -1 card marker")
                            continue
                    self.choice(enf if enf in PLAYERS else "moderator", "war_blockade", "17.1",
                                f"{cap(self.n(p))}'s capital traces to no naval box but the Baltic or the Black Sea: "
                                "enforce the blockade (17.1)?",
                                [{"id": "enforce", "label": f"Enforce: {self.n(p)} takes a -1 card marker"},
                                 {"id": "waive", "label": "Waive it"}], ["enforce"], power=p)
                    opened += 1
        # reserves home (17.0): the units IE-5b marked "reserve" when deployed
        from . import card_rules as CR
        back = []
        for m in self.ms:
            if m.get("reserve") and (m.get("space") in b.spaces or m.get("space") in b.seas):
                pw = (b.pieces.get(m.get("type")) or {}).get("power")
                if pw in PLAYERS:
                    CR.asia_left(self.gv, w, m, pw)        # IE-081: one of Russia's may stay in Asia
                    m["space"] = f"pd.{pw}.reserve"
                    m.pop("reserve", None)
                    back.append(pw)
        if back:
            self.line("Reserves home (17.0): " + ", ".join(f"{self.n(p)} {back.count(p)}" for p in dict.fromkeys(back)))
        # the war's markers off: occupation (15.3), war aims (13.0), joint naval operations (15.2.2)
        gone = [m for m in self.ms if b.group(m) == "occupied" or m.get("type") == "war_aim"
                or str(m.get("type") or "").endswith("_jno")]
        if gone:
            self.ms[:] = [m for m in self.ms if m not in gone]
            self.line(f"The war's markers off the map (15.3, 13.0): {sum(1 for m in gone if b.group(m) == 'occupied')} "
                      f"occupied, {sum(1 for m in gone if m.get('type') == 'war_aim')} war aim")
        # units in enemy territory displace (17.0, 5.7): read at peace
        opened += self._displace_enemies()
        if not self.auto:
            self.line("Free redeploy, then a free naval move, the winners first (17.0): made on the map by hand")
        return opened == 0

    def _displace_enemies(self) -> int:
        """17.0: the belligerents' units leave every space that is not their own power's: the enemy's, a neutral's,
        and an ally's too. READING: a unit in a space its own power controls stays, home or not (else a garrison of
        its own colony would leave it), and so in an uncontrolled one with its influence (4.9.1)."""
        from . import loc as LOC
        w, b = self.w, self.b
        sides = {s: self.side_set(s) for s in ("attacker", "defender")}
        peace = self.rel(war=False)
        ctl = peace.ctl
        opened = 0
        for s in ("attacker", "defender"):
            mine = sides[s]
            for sid in sorted(b.spaces):
                holder = ctl.owner(sid)                    # with rebels or a pacification marker too (4.9.1)
                for p in sorted({u["power"] for u in ctl.units(sid) if u["power"] in mine}):
                    if holder == p or (holder is None and ctl.influence(sid) == p):
                        continue
                    plan = LOC.displacement(peace, p, sid, last_resort=self.auto)
                    for part in ("land", "naval"):
                        pp = plan.get(part)
                        if not pp:
                            continue
                        units = [ctl.markers[i] for i in pp["units"]]
                        to = pp["to"]
                        what = "naval units" if part == "naval" else "units"
                        if not to and self.auto:
                            from .end_steps import eliminate
                            gone = eliminate(self.ms, b, [m for m in self.ms if any(m is u for u in units)])
                            self.line(f"{cap(self.n(p))}'s {what} in {sname(b, sid)} have nowhere to displace to: "
                                      f"{len(gone)} eliminated (5.7)")
                            continue
                        if not to:
                            self.line(f"{cap(self.n(p))}'s {what} in {sname(b, sid)} have nowhere to displace to: "
                                      "left for the moderator (P3)")
                            continue
                        if len(to) > 1 and p in PLAYERS:
                            self.w["k"] = int(self.w.get("k") or 0) + 1
                            self.st["pending"] = list(self.st.get("pending") or []) + [{
                                "what": "choice", "id": f"war{w.get('id', 1)}.{w['k']}.displace", "who": p,
                                "kind": "displace", "rule": "5.7",
                                "msg": f"{cap(self.n(p))}'s {what} leave {sname(b, sid)} (17.0, 5.7): "
                                       f"{len(to)} places at the same distance",
                                "options": [{"id": x, "label": sname(b, x)} for x in to], "pick": 1,
                                "default": [to[0]], "data": {"power": p, "where": sid,
                                                             "units": [m["type"] for m in units]}}]
                            opened += 1
                            continue
                        dest = to[0] if len(to) == 1 else to[self.die(len(to), f"IE 5.7 {self.n(p)} displaced from "
                                                                               f"{sname(b, sid)}: {len(to)} places") - 1]
                        for m in units:
                            m["space"] = dest
                        self.line(f"{cap(self.n(p))}'s {what} displaced from {sname(b, sid)} to {sname(b, dest)} (17.0, 5.7)")
        return opened

    # ── 16.3: truces ─────────────────────────────────────────────────────────
    def _truce(self) -> bool:
        w, b = self.w, self.b
        pz = w.setdefault("peace", {})
        if pz.get("truces_done"):
            return True
        pz["truces_done"] = True
        white = (pz.get("victory") or {}).get("type") == "white"
        face = TRUCE_TURNS[white]
        made, short = [], []
        for a in [p for p in self.side("attacker") if p in PLAYERS]:
            for d in [p for p in self.side("defender") if p in PLAYERS]:
                for x, y in ((a, d), (d, a)):
                    t = f"{x}_truce"
                    old = next((m for m in self.ms if m.get("type") == t and m.get("space") == f"pd.{y}.events"), None)
                    if old is not None:
                        old["face"] = max(int(old.get("face") or 0), face)
                        continue
                    if sum(1 for m in self.ms if m.get("type") == t) >= int((b.pieces.get(t) or {}).get("count") or 3):
                        short.append(f"{self.n(x)} on {self.n(y)}")
                        continue
                    self.ms.append({"kind": "piece", "type": t, "space": f"pd.{y}.events", "face": face})
                made.append(f"{self.n(a)}-{self.n(d)}")
        if self.auto and "italy" in self.side("attacker") + self.side("defender") and self.rel().ctl.italy_unified:
            # 16.3 "(and a unified Italy)": Italy has its own markers and no display: one on each enemy's stands for both
            for p in [p for p in self.side(other(side_of(w, "italy"))) if p in PLAYERS]:
                old = next((m for m in self.ms if m.get("type") == "italy_truce" and m.get("space") == f"pd.{p}.events"), None)
                if old is not None:
                    old["face"] = max(int(old.get("face") or 0), face)
                elif sum(1 for m in self.ms if m.get("type") == "italy_truce") >= int((b.pieces.get("italy_truce") or {}).get("count") or 3):
                    short.append(f"Italy on {self.n(p)}")
                    continue
                else:
                    self.ms.append({"kind": "piece", "type": "italy_truce", "space": f"pd.{p}.events", "face": face})
                made.append(f"Italy-{self.n(p)}")
        if made or short:
            self.line(f"Truces (16.3), {'1 turn (a white peace)' if white else '2 turns'}: " + (", ".join(made) or "none")
                      + (f"; no truce marker left for {', '.join(short)} (4.2)" if short else ""))
        return True

    def _over(self) -> None:
        w = self.w
        pz = w.get("peace") or {}
        summary = {"id": w.get("id"), "attacker": w.get("attacker"), "defender": w.get("defender"), "aim": w.get("aim"),
                   "targets": w.get("targets"), "sides": w.get("sides"), "result": w.get("result"),
                   "victory": pz.get("victory"), "options": pz.get("options") or [], "turn": self.st.get("turn")}
        self.st.setdefault("wars_done", []).append(summary)
        w["stage"] = "over"
        self.over = True
        v = pz.get("victory") or {}
        self.line("The war is over (17.0)" + (f": {VICTORY_LABEL.get(v.get('type'), '')}" if v else ""),
                  kind="ie_war_over", summary=summary)


# ── whom the table waits for (sequence.waiting) ──────────────────────────────

def waiting(w: Optional[dict], title: str) -> Optional[dict]:
    """With no war choice open (those come first): whom the war waits for."""
    if not staged(w):
        return None
    st = w.get("stage")
    lab = LABEL_STAGE.get(st, st)
    if st == "maneuver":
        t = w.get("turn_of")
        if t:
            return {"phase": title, "who": [t if t != "italy" else (w.get("italy_by") or "moderator")],
                    "what": f"{cap(pname(real(), t))}'s war action (15.0)"}
    return {"phase": title, "who": ["moderator"], "what": f"The war ({lab}) goes on when the moderator carries it on"}


LABEL_STAGE = {"declared": "the War Aim Step", "preparation": "the Alliance Step", "maneuver": "the Maneuver Step",
               "ended": "its end", "peace": "the peace", "over": "over"}

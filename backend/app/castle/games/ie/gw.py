"""Imperial Elegy, phase IE-7: World Tension, the Crisis and the Great War, the rules apart
from the database (docs/CASTLE_IE_REGLAS_DISENO.md, IE-7; catalogue P-1 to P-5, Q-1 to Q-31).
Pure: markers and numbers in, results out; gw_db.py writes them.

The reduced form the design recommends: the server keeps the books (the crisis dice, the sides,
the budgets, the order of play, the trenches as markers) and says what the table does by hand.

  crisis      23.0 to 23.5 (P-1 to P-4): the Crisis table row of the card that took World Tension
              to 5, its dice (the Balkan States table, the "†" results, an International
              Conference), what it names and what the table decides
  sides       25.2 (Q-2): the Triple Alliance and the Triple Entente as the Alliance Track stands
  order       25.7 (Q-7): alternating alliances, the alliance of Germany first (else the UK,
              France, Austria-Hungary, Russia); within each alliance the order it chose
  budgets     26.2 (Q-10): the industry (at least 2), Italy 2, the US 4, the Second Empire +1, the
              colonial war's bonus CP
  trenches    28.1 (Q-18, Q-19): every key from GW turn 1, never a space in rebellion; the trench
              battle markers have three states (deadlock, defender advantage, attacker advantage)
  national will 25.6 (Q-6): ECs and track boosts from the VP

READINGS (marked READING in the code; the questions are in docs/CASTLE_IE_PREGUNTAS_MESA.md):
  - the International Conference card's +2 counts on the crisis' first roll only;
  - a second International Conference result in a game is rolled again ("once per game");
  - the National Will's boosts go to the display's stability, manpower and industry tracks;
  - a neutral player that joins in the winter takes the last place of the players' order.
"""
import itertools
import re
from typing import Callable, Dict, List, Optional, Tuple

from . import tables as T
from .control import CAPITAL, PLAYERS

VERSION = 1
STAGES = ("outbreak", "planning", "maneuver", "winter", "over")
STAGE_LABEL = {"outbreak": "the Outbreak (25.0)", "planning": "the Planning Step (26.0)",
               "maneuver": "the Maneuver Step (27.0)", "winter": "the Winter Step (29.0)", "over": "over"}
ALLIANCES = ("ta", "te")
ALLIANCE_LABEL = {"ta": "the Triple Alliance", "te": "the Triple Entente"}
FIRST_BY = ("germany", "uk", "france", "austria", "russia")      # 25.7: whose alliance goes first
NONPLAYERS_LAST = ("usa", "italy")                                # 26.3: then the US, then Italy
BUDGET_MIN = 2                                                    # 26.2
BUDGET_FIXED = {"italy": 2, "usa": 4}
SECOND_EMPIRE_BONUS = 1                                           # 33.3
WB_TOP = 7                                                        # the GW display's war budget track
ITALY_JOINS_AT = 4                                                # 25.3: an aligned Italy joins on 4+
NW_TRACKS = ("stability", "manpower", "industry")                 # READING (25.6)
NORTH_ATLANTIC = "north_atlantic"                                 # 29.1.1
SUBCAPITAL = {"austria": "hungary", "russia": "moscow", "ottoman": "ankara"}   # 30.1: these need both
TRENCH_STATES = ("deadlock", "defender", "attacker")              # the trench battle marker's faces
TRENCH_LABEL = {"deadlock": "deadlock", "defender": "defender advantage", "attacker": "attacker advantage"}
TRENCH_MAX = 8                                                    # the counter mix
GW_ACTIONS = {                                                    # 27.5: the Great War's own actions
    "refit": ("Refit an army", "27.5", "flip one reduced army to full strength"),
    "draft": ("Draft", "27.5.2", "2 reduced armies in controlled home keys, one per space, not in a trench battle "
                                 "space (an EF or an allied minor's army may replace one)"),
    "ec": ("Elite corps", "27.5", "build an elite corps"),
    "refit_fleet": ("Refit a fleet", "27.5", "flip one reduced naval unit to full strength"),
}
DRAFT_MANPOWER = 1
BONUS_NAME = {"bonus_ta": "the Triple Alliance's bonus impulse", "bonus_te": "the Triple Entente's bonus impulse"}
NAME = {"germany": "Germany", "uk": "the UK", "france": "France", "austria": "Austria-Hungary",
        "russia": "Russia", "ottoman": "the Ottoman Empire", "italy": "Italy", "usa": "the US"}


def name(p: Optional[str]) -> str:
    if str(p or "").startswith("bonus_"):
        return BONUS_NAME.get(str(p)[:8], str(p))
    return NAME.get(p or "", (p or "nobody").replace("_", " ").title())


def cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _one(ms: list, t: str) -> Optional[dict]:
    return next((m for m in ms if isinstance(m, dict) and m.get("type") == t), None)


def at(m: Optional[dict]) -> Optional[int]:
    k = re.search(r"\.(\d+)$", (m or {}).get("space") or "")
    return int(k.group(1)) if k else None


# ── the Crisis table (23.0 to 23.4, P-2, P-3) ────────────────────────────────

def crisis_groups() -> Dict[str, List[dict]]:
    """{group: [its rows in order]}: Powder Keg and the Black Hand have two steps."""
    out: Dict[str, List[dict]] = {}
    for r in T.CRISIS_TABLE:
        g = re.sub(r"_\d+$", "", r["key"])
        out.setdefault(g, []).append(r)
    return out


def crisis_label(group: str) -> str:
    rows = crisis_groups().get(group) or []
    return rows[0]["event"].split(":")[0] if rows else group


def crisis_group_of(nid: Optional[str]) -> Optional[str]:
    """The Crisis table row of a card (the event that took World Tension to 5)."""
    for g, rows in crisis_groups().items():
        if nid and nid in rows[0]["cards"]:
            return g
    return None


def _same_side(ms: list, a: str, b: str) -> bool:
    from .victory import side
    sa, sb = side(ms, a), side(ms, b)
    return sa is not None and sa == sb


def roll_crisis(group: str, die: Callable[[int, str], int], ms: list, allies: Dict[str, str],
                ic_used: bool = False, drm: int = 0, balkan: bool = True) -> dict:
    """23.0: the rows of the group, rolled in order. {"group", "event", "rolls": [...], "ic": bool,
    "gw": bool, "blamed", "target", "appeals_to", "minors": [...], "by_hand": [...], "text"}.
    die(sides, why) is the game's die. ms: the markers (the "†" results read the Alliance Track);
    allies: minor -> its player ally (Powder Keg's appeal). balkan: the threatened Balkan state
    rolled (23.2) and the states' alliances worked out (23.3.2, 23.3.3); False: as before IE-7's
    leftovers (gw_db passes SEQ.auto(gv, "gw"))."""
    rows = crisis_groups().get(group)
    if not rows:
        raise ValueError(f"No such row on the Crisis table: {group}")
    out = {"group": group, "event": crisis_label(group), "rolls": [], "ic": False, "gw": False, "blamed": None,
           "target": None, "appeals_to": None, "minors": [], "by_hand": [], "drm": drm}
    if balkan:                              # what the active player chooses (gw_join.py asks), what is only told (23.4)
        out.update(ask=[], border=False, narrative=[])
    threatened = None
    if balkan and rows[0].get("incident") == "random_balkan_state_threatened_by":
        threatened = _threatened(die, ms, out)
    for i, row in enumerate(rows):
        d = die(6, f"IE 23.0 Crisis: {row['event']}")
        mod = drm if i == 0 else 0          # READING: the International Conference's +2 on the first roll
        res = _result(row, d + mod, ms)
        roll = {"row": row["key"], "die": d, "drm": mod, "result": res}
        rerolls = 0
        while res == "ic" and ic_used and rerolls < 12:
            # READING ("once per game, reroll a second one"): a second Conference is rolled again
            rerolls += 1
            d = die(6, f"IE 23.0 Crisis: {row['event']} (a second International Conference is rolled again)")
            res = _result(row, d, ms)
            roll.setdefault("rerolled", []).append(d)
        roll["result"] = res
        out["rolls"].append(roll)
        if res == "ic":
            out["ic"] = True
            break
        if res in PLAYERS:
            if row["incident"] == "target":
                out["target"] = res
            else:
                out["blamed"] = res
        elif res in ("balkan_twice", "balkan_once"):
            for _k in range(2 if res == "balkan_twice" else 1):
                b = die(6, "IE 23.3 Balkan States table")
                st = T.BALKAN_STATES[b]
                if balkan:
                    # READING (23.2, 23.3.3's example): the threatened state itself, or one that is not
                    # independent, is rolled again
                    for _n in range(30):
                        if st == "choice" or (st != threatened and independent(ms, st)):
                            break
                        b = die(6, "IE 23.3 Balkan States table (rolled again: threatened, or not independent)")
                        st = T.BALKAN_STATES[b]
                    if st == "choice":
                        out["ask"].append("balkan")
                    elif st == threatened or not independent(ms, st):
                        out["narrative"].append("no other independent Balkan state came up (23.4)")
                    elif st not in out["minors"]:
                        out["minors"].append(st)
                    roll.setdefault("balkan", []).append(b)
                    continue
                if st == "choice":
                    out["by_hand"].append("a Balkan state of the active player's choice (23.3, Balkan States 1)")
                elif st == threatened:
                    # READING: the threatened state rolled as its own threatener: the table decides
                    out["by_hand"].append(f"{st.title()} rolled as its own threatener (23.3.3)")
                elif st not in out["minors"]:
                    out["minors"].append(st)
                roll.setdefault("balkan", []).append(b)
        elif res.startswith("ally_else_"):
            fallback = res[len("ally_else_"):]
            if threatened is not None:
                # 23.3.3: the threatened Balkan state appeals to its ally (the fallback without one)
                out["appeals_to"] = allies.get(threatened) or fallback
            elif balkan:
                pass                        # the active player names the threatened state first
            else:
                st = next((m for m in out["minors"] if allies.get(m)), None)
                out["appeals_to"] = allies.get(st) if st else fallback
        elif balkan and res == "bordering_nation":
            out["border"] = True
        else:
            out["narrative" if balkan else "by_hand"].append(T.CRISIS_RESULTS.get(res, res))
    if balkan and not out["ic"]:
        out["balkan"] = balkan_sides(out, threatened, ms, allies)
    out["gw"] = not out["ic"]
    out["text"] = crisis_text(out)
    return out


def independent(ms: list, state: str) -> bool:
    """A Balkan state is independent while its own people hold its space (4.7.1)."""
    from .control import control
    ctl = control(ms)
    return state in ctl.board.spaces and ctl.owner(state) == state


def _threatened(die: Callable[[int, str], int], ms: list, out: dict) -> Optional[str]:
    """23.2: the Balkan Wars' and Powder Keg's incident, a random independent Balkan state
    (rerolled until one is). None when the roll gives the active player's choice."""
    rolls = []
    for _k in range(30):
        b = die(6, "IE 23.2 Balkan States table: the threatened state")
        rolls.append(b)
        st = T.BALKAN_STATES[b]
        if st == "choice" and "ask" in out:
            out["ask"].append("threatened")
            out["threatened_rolls"] = rolls
            return None
        if st == "choice":
            out["by_hand"].append("the threatened Balkan state, the active player's choice (23.2, Balkan States 1)")
            out["threatened_rolls"] = rolls
            return None
        if independent(ms, st):
            out["threatened"] = st
            out["threatened_rolls"] = rolls
            if st not in out["minors"]:
                out["minors"].append(st)
            return st
    out["narrative" if "narrative" in out else "by_hand"].append("no independent Balkan state came up (23.2)")
    out["threatened_rolls"] = rolls
    return None


def balkan_sides(r: dict, threatened: Optional[str], ms: list, allies: Dict[str, str]) -> Optional[dict]:
    """23.3.2 and 23.3.3: the alliance each Balkan state drawn in joins, and those whose ally
    marker a player of that alliance replaces. {"respondent", "join": {state: alliance},
    "markers": [states]} or None when no Balkan state is drawn in."""
    states = [m for m in r.get("minors") or [] if m in T.BALKAN_STATES.values()]
    if not states:
        return None
    sd = sides(ms)
    other = {"ta": "te", "te": "ta"}
    join: Dict[str, Optional[str]] = {}
    respondent = None
    if r.get("group") == "bosnian_crisis":
        a = side_of(sd, "austria")              # 23.3.2: the alliance opposing Austria-Hungary
        for st in states:
            join[st] = other.get(a)
    elif threatened is not None:
        respondent = r.get("appeals_to")
        a = side_of(sd, respondent)            # 23.3.3: the threatened joins the respondent's alliance
        for st in states:
            join[st] = a if st == threatened else other.get(a)
    else:
        return None
    markers = [st for st, a in join.items() if a and side_of(sd, allies.get(st)) != a]
    return {"respondent": respondent, "threatened": threatened, "join": join, "markers": markers}


def _result(row: dict, total: int, ms: list) -> str:
    if total > 6:
        return T.CRISIS_ABOVE_6
    res = row["results"][max(1, total) - 1]
    if res in ("russia_unless_au_ally", "ottoman_unless_au_ally"):
        p = res.split("_")[0]
        if _same_side(ms, p, "austria"):
            return row["results"][T.CRISIS_UNLESS_AU_ALLY_AS - 1]
        return p
    return res


def crisis_text(r: dict) -> str:
    rolls = "; ".join(f"{x['die']}{' + ' + str(x['drm']) if x['drm'] else ''}"
                      f"{' (rerolled ' + ', '.join(map(str, x['rerolled'])) + ')' if x.get('rerolled') else ''}"
                      f" → {T.CRISIS_RESULTS.get(x['result'], x['result'])}" for x in r["rolls"])
    s = f"Crisis roll (23.0), {r['event']}: {rolls}"
    if r["ic"]:
        return s + ". An International Conference: no Great War, World Tension back to 4"
    bits = []
    if r["target"]:
        bits.append(f"the target is {name(r['target'])}")
    if r["blamed"]:
        bits.append(f"{name(r['blamed'])} is blamed")
    if r["minors"]:
        bits.append("drawn in: " + ", ".join(m.replace("_", " ").title() for m in r["minors"]))
    if r.get("threatened"):
        bits.append(f"{r['threatened'].replace('_', ' ').title()} is threatened (23.2)")
    if r["appeals_to"]:
        bits.append(f"the Balkan state appeals to {name(r['appeals_to'])}")
    bk = r.get("balkan") or {}
    for a in ALLIANCES:
        js = [s.title() for s, x in (bk.get("join") or {}).items() if x == a]
        if js:
            bits.append(f"{', '.join(js)} join{'s' if len(js) == 1 else ''} {ALLIANCE_LABEL[a]} (23.3)")
    if bk.get("markers"):
        bits.append("a player of the alliance each joins places an ally marker in "
                    + ", ".join(s.title() for s in bk["markers"]) + " (23.3.3)")
    if r.get("ask") or r.get("border"):
        bits.append("the active player chooses " + " and ".join(
            (["the threatened Balkan state"] if "threatened" in r["ask"] else [])
            + (["a Balkan state drawn in"] if "balkan" in r["ask"] else [])
            + (["the bordering nation that is blamed"] if r["border"] else [])) + " (23.3)")
    if r["by_hand"]:
        bits.append("the table decides: " + "; ".join(r["by_hand"]))
    return s + ". The Great War breaks out" + (": " + "; ".join(bits) if bits else "")


# ── the sides and the order (25.2, 25.3, 25.7) ───────────────────────────────

def sides(ms: list, italy_unified: bool = False) -> Dict[str, List[str]]:
    """25.2: {"ta": [...], "te": [...], "neutral": [...]} the players (and Italy, once unified)
    as the Alliance Track stands, aligned and committed alike; the Neutral box stays out."""
    from .victory import side
    out: Dict[str, List[str]] = {"ta": [], "te": [], "neutral": []}
    for p in PLAYERS:
        out[side(ms, p) or "neutral"].append(p)
    if italy_unified and _one(ms, "italy_alliance") is not None:
        out[side(ms, "italy") or "neutral"].append("italy")
    return out


def italy_box(ms: list) -> Optional[str]:
    """Where Italy's alliance marker stands: "aligned", "committed" or None."""
    sp = (_one(ms, "italy_alliance") or {}).get("space") or ""
    if sp.endswith("_committed"):
        return "committed"
    if sp.endswith("_aligned"):
        return "aligned"
    return None


def first_alliance(sd: Dict[str, List[str]]) -> Optional[str]:
    for p in FIRST_BY:
        for a in ALLIANCES:
            if p in sd.get(a, []):
                return a
    return next((a for a in ALLIANCES if sd.get(a)), None)


def players_of(sd: Dict[str, List[str]], a: str) -> List[str]:
    return [p for p in sd.get(a, []) if p in PLAYERS]


def order_options(members: List[str]) -> List[List[str]]:
    """Every order an alliance may give its players (25.7: chosen in secret)."""
    return [list(x) for x in itertools.permutations(members)]


def turn_order(sd: Dict[str, List[str]], chosen: Dict[str, List[str]]) -> List[str]:
    """25.7 and 26.3: the players alternating by alliance, the first alliance's first; when one
    runs out the other's go on; then the US and Italy, where they are in the war."""
    first = first_alliance(sd)
    if first is None:
        return []
    second = "te" if first == "ta" else "ta"
    a = list(chosen.get(first) or players_of(sd, first))
    b = list(chosen.get(second) or players_of(sd, second))
    out: List[str] = []
    for i in range(max(len(a), len(b))):
        if i < len(a):
            out.append(a[i])
        if i < len(b):
            out.append(b[i])
    for p in NONPLAYERS_LAST:
        if any(p in sd.get(x, []) for x in ALLIANCES):
            out.append(p)
    return out


def side_of(sd: Dict[str, List[str]], p: Optional[str]) -> Optional[str]:
    return next((a for a in ALLIANCES if p in sd.get(a, [])), None)


def allowed_alliances(sd: Dict[str, List[str]]) -> List[str]:
    """23.5 (P-4): a neutral player drawn in joins an alliance that has fewer players than the
    other and fewer than 3."""
    n = {a: len(players_of(sd, a)) for a in ALLIANCES}
    return [a for a in ALLIANCES if n[a] < 3 and n[a] <= n["te" if a == "ta" else "ta"]]


# ── the budgets (26.2) ───────────────────────────────────────────────────────

def industry(ms: list, p: str) -> int:
    return at(_one(ms, f"{p}_industry")) or 0


def budgets(ms: list, sd: Dict[str, List[str]], bonus: Optional[Dict[str, int]] = None) -> Dict[str, dict]:
    """{power: {"cp", "why"}} for every power at war: the industry, at least 2; Italy 2, the US
    4; France's Second Empire +1 (33.3); the colonial war's bonus CP and the CP given in the
    winter (29.2.1, 29.3)."""
    from .stability import government
    bonus = bonus or {}
    out: Dict[str, dict] = {}
    for a in ALLIANCES:
        for p in sd.get(a, []):
            if p in BUDGET_FIXED:
                cp, why = BUDGET_FIXED[p], [f"{name(p)} {BUDGET_FIXED[p]} (26.2)"]
            else:
                ind = industry(ms, p)
                cp = max(BUDGET_MIN, ind)
                why = [f"industry {ind}" + (f", at least {BUDGET_MIN}" if ind < BUDGET_MIN else "")]
                if p == "france" and government(ms) == 0:
                    cp += SECOND_EMPIRE_BONUS
                    why.append(f"Second Empire +{SECOND_EMPIRE_BONUS} (33.3)")
            b = int(bonus.get(p) or 0)
            if b:
                cp += b
                why.append(f"bonus CP +{b} (29.2.1, 29.3)")
            out[p] = {"cp": cp, "why": ", ".join(why)}
    return out


# ── trenches (28.1, 28.1.1) ──────────────────────────────────────────────────

def trench_spaces(ctl, war_turn: int) -> List[str]:
    """28.1: every key has trenches from GW turn 1 (IE-R39: the rule's own "at the start of GW
    turn 1"), never a space in rebellion (21.5)."""
    if int(war_turn) < T.GW_TRENCHES_FROM:
        return []
    return sorted(s for s in ctl.board.spaces if ctl.board.is_key(s) and not ctl.in_rebellion(s))


def trench_battles(ms: list) -> List[dict]:
    """The trench battle markers on the map: [{space, state}]."""
    out = []
    for m in ms:
        if isinstance(m, dict) and m.get("type") == "trench_battle" and m.get("space") \
                and not str(m["space"]).startswith(("gw.", "pd.")):
            f = int(m.get("face") or 0)
            out.append({"space": m["space"], "state": TRENCH_STATES[f] if 0 <= f < len(TRENCH_STATES) else "deadlock"})
    return out


def full_strength_army(ms: list, ctl, sid: str, ours: set) -> bool:
    """28.1: attacking a trench needs a full-strength army (its first face)."""
    return any(u["group"] == "army" and u["power"] in ours and int(ms[u["i"]].get("face") or 0) == 0
               for u in ctl.units(sid))


# ── surrender (30.1) ─────────────────────────────────────────────────────────

def surrender_reason(ms: list, rel, p: str) -> Optional[str]:
    """30.1: a power at stability 0, or its capital occupied by an enemy (AU, RU and OT need
    their capital and subcapital; IE-R41 open: OT after the Second Rome)."""
    from .stability import value
    if value(ms, p) == 0:
        return "its stability is 0"
    need = [CAPITAL[p]] + ([SUBCAPITAL[p]] if p in SUBCAPITAL else [])
    taken = []
    for sid in need:
        occ = rel.ctl.occupier(sid)
        if not occ or rel.relation(p, occ) != "enemy":
            return None
        taken.append(sid)
    return "its capital " + " and subcapital ".join(rel.board.spaces.get(s, {}).get("name", s) for s in taken) + \
        " occupied by the enemy"


def nonplayer_surrender(ms: list, rel, p: str) -> Optional[str]:
    """30.2, 32.1, 32.2: Italy and the US at stability 0; Italy too if Rome is taken."""
    v = at(_one(ms, f"{p}_stability"))
    if v == 0 and str((_one(ms, f"{p}_stability") or {}).get("space") or "").startswith("gw.stability."):
        return "its stability is 0"
    if p == "italy":
        occ = rel.ctl.occupier("rome") or rel.ctl.controller("rome")
        if occ and occ != "italy" and rel.relation("italy", occ) == "enemy":
            return "Rome is taken"
    return None


# ── National Will (25.6) ─────────────────────────────────────────────────────

def national_will(vp: int) -> Tuple[int, int]:
    """(ECs, track boosts) for a power with vp VP (25.6)."""
    return T.step(T.NATIONAL_WILL, int(vp or 0))


def track_top(p: str, track: str) -> Optional[int]:
    if track == "stability":
        return T.STABILITY_TOP
    if track == "manpower":
        return T.MANPOWER_TOP.get(p)
    if track == "industry":
        return T.INDUSTRY_TOP.get(p)
    return None


def track_marker(p: str, track: str) -> str:
    return f"{p}_{track}"


def boost(ms: list, p: str, track: str) -> dict:
    """In place: the power's display track +1. {"track", "from", "to", "maxed"}; a maxed track
    does not move (25.6: a bonus reserve instead, gw_left.bonus_reserve)."""
    m = _one(ms, track_marker(p, track))
    was = at(m)
    top = track_top(p, track)
    if m is None or was is None:
        return {"track": track, "from": None, "to": None, "maxed": False, "missing": True}
    if top is not None and was >= top:
        return {"track": track, "from": was, "to": was, "maxed": True}
    m["space"] = re.sub(r"\.\d+$", f".{was + 1}", m["space"])
    return {"track": track, "from": was, "to": was + 1, "maxed": False}

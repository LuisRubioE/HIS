"""Castles of Sand: the Relationship Board, with its effects worked out.

Relations run from -2 to +2 (Guidebook, Relationship Board). The rows are the
powers that have relations to change: the six majors and the nine minors. The
columns are everyone: those powers, the intervening powers (the caliphs, the
Pontiff, the Nizari, the military orders, the Italians) and the religions.
Between two powers a relation is one number, the same seen from either side.

What the board means for a pair (friend or foe, the aggression allowed, truce,
trade, alliance, how a minor reacts) and the limits on it (rivalries; a power's
standing with a religion capping it with that religion's leader and orders)
follow Daniel Hartsig's workbook, "Relations Board for Play 20261101.xlsx",
sheet MAJOR POWER RELATIONS, where its formulas agree with the Guidebook; where
they do not, the Guidebook.

State: game_variables.cos_rel =
  {"rel":    {power: {other: -2..2}},           both directions for two powers
   "status": {"a|b": {"kind": "truce", "left": n}},   n: the truce timer, in turns
                                                 ("expiring" is an old game's 0)
   "bonds":  {"a|b": {"kind": "ally"} | {"kind": "vassal", "overlord": a}},
   "checks": {power: {other: {kind: drm}}},      the checks to roll at the year's end
   "check_order": ["n", "up", "down"]}            the order a pair's checks are rolled in
A pair may have one check of each kind (Daniel Hartsig, 18 Dec 2026): "n" a
neutral check (the relation may go up or down), "up" a check to increase it (it
stays or goes up), "down" a check to decrease it (it stays or goes down); each
accrues die roll modifiers. An older game's net marker (an int) is a neutral
check with that modifier.
The 1110 values are the workbook's (relations_1110.json).
"""
import copy
import json
import os
from functools import lru_cache
from typing import Dict, List, Optional, Tuple

KEY = "cos_rel"

MAJORS = ["antioch", "artoquids", "byzantium", "fatimids", "jerusalem", "seljuk"]
MINORS = ["aleppo", "damascus", "danishmends", "edessa", "hethumids", "mosul", "rubenids", "tripoli", "vasilids"]
INTERVENING = ["abbasid", "fatimid_caliph", "nizari", "pontiff", "hospitaliers", "templars", "genoa", "pisa", "venice"]
RELIGIONS = ["armenian", "greek", "latin", "shia", "sunni", "other"]
POWERS = MAJORS + MINORS
EVERYONE = POWERS + INTERVENING + RELIGIONS

LABELS = {
    "antioch": "Antioch", "artoquids": "Artoquids", "byzantium": "Byzantium", "fatimids": "Fatimids",
    "jerusalem": "Jerusalem", "seljuk": "Seljuks", "aleppo": "Aleppo", "damascus": "Damascus",
    "danishmends": "Danishmends", "edessa": "Edessa", "hethumids": "Het'umids", "mosul": "Mosul",
    "rubenids": "Rubenids", "tripoli": "Tripoli", "vasilids": "Vasilids", "abbasid": "Abbasid Caliph",
    "fatimid_caliph": "Fatimid Caliph", "nizari": "Nizari", "pontiff": "Pontiff", "hospitaliers": "Hospitaliers",
    "templars": "Templars", "genoa": "Genoa", "pisa": "Pisa", "venice": "Venice", "armenian": "Armenian",
    "greek": "Greek", "latin": "Latin", "shia": "Shia", "sunni": "Sunni", "other": "Other religions",
}

# The major powers' faith, for the year-end check with their caliph (Guidebook, Interim, Relations 4).
CALIPH_OF = {"fatimids": "fatimid_caliph", "seljuk": "abbasid", "artoquids": "abbasid"}

# Holy leaders and orders of a religion: a power's relations with them are capped
# by its relations with the religion (Guidebook, Between Powers and Religions).
LEADERS = {"latin": ["pontiff", "hospitaliers", "templars"], "sunni": ["abbasid"], "shia": ["fatimid_caliph", "nizari"]}
HOLY_LEADERS = {"pontiff", "abbasid", "fatimid_caliph"}
ORDERS = {"hospitaliers", "templars"}
ITALIANS = {"genoa", "pisa", "venice"}

# Rivalries (Guidebook, Fixed and Limited Relations 6): positive relations with
# one side bar positive relations with the other sides.
MUSLIM_SIDE = ["abbasid", "fatimid_caliph", "nizari", "shia", "sunni"]
RIVALRIES: List[List[List[str]]] = [
    [["hospitaliers"], ["templars"], MUSLIM_SIDE],
    [["fatimid_caliph", "nizari", "shia"], ["abbasid", "sunni"]],
    [["genoa"], ["pisa"], ["venice"]],
    [["armenian"], ["greek"]],
]


def label(x: str) -> str:
    return LABELS.get(x, x)


def pair(a: str, b: str) -> str:
    return "|".join(sorted((a, b)))


@lru_cache(maxsize=1)
def _start() -> dict:
    with open(os.path.join(os.path.dirname(__file__), "relations_1110.json"), encoding="utf-8") as f:
        return json.load(f)


def initial_1110() -> dict:
    d = _start()
    rel: Dict[str, Dict[str, int]] = {p: {} for p in POWERS}
    for a, row in d["relations"].items():
        for b, v in row.items():
            rel[a][b] = v
            if b in POWERS:
                rel[b][a] = v
    return {"rel": rel, "status": copy.deepcopy(d["status"]), "bonds": copy.deepcopy(d["bonds"]), "checks": {}}


def state(gv: dict) -> dict:
    st = gv.get(KEY)
    if not isinstance(st, dict) or not isinstance(st.get("rel"), dict):
        st = initial_1110()
    for k in ("status", "bonds", "checks"):
        st.setdefault(k, {})
    return st


def get(st: dict, a: str, b: str) -> Optional[int]:
    """a's relation with b; None where there is none yet (the orders before they appear)."""
    if a in POWERS:
        return st["rel"].get(a, {}).get(b)
    if b in POWERS:
        return st["rel"].get(b, {}).get(a)
    return None


# ── what the board means ─────────────────────────────────────────────────────

def limit(st: dict, a: str, b: str) -> Tuple[int, List[str]]:
    """The best relation a may have with b now, and why."""
    best, why = 2, []

    def cap(n, reason):
        nonlocal best
        if n < best:
            best = n
        why.append(reason)

    if b == "other":
        cap(0, "No one has positive relations with the minor religions")
    for side_groups in RIVALRIES:
        mine = next((g for g in side_groups if b in g), None)
        if not mine:
            continue
        for g in side_groups:
            if g is mine:
                continue
            pos = [x for x in g if x != b and (get(st, a, x) or 0) > 0]
            if pos:
                cap(0, f"Rivalry: positive with {', '.join(label(x) for x in pos)}")
    for faith, leaders in LEADERS.items():
        if b in leaders:
            r = get(st, a, faith)
            if r == -2:
                cap(0, f"-2 with the {label(faith)} religion")
            elif r == -1:
                cap(1, f"-1 with the {label(faith)} religion")
    if b in ORDERS and (get(st, a, "pontiff") or 0) < 0:
        cap(0, "Negative with the Pontiff")
    if b in ITALIANS:
        why.append("Italians: 0, or -2 at war, or +2 allied")
    return best, why


def effects(st: dict, a: str, b: str) -> dict:
    """What a's relation with b allows (the workbook's rows for the pair)."""
    v = get(st, a, b)
    key = pair(a, b)
    s = st["status"].get(key) or {}
    bond = st["bonds"].get(key) or {}
    truce = s.get("kind") in ("truce", "expiring")
    allied = bond.get("kind") in ("ally", "vassal")
    best, why = limit(st, a, b)
    out = {"value": v, "truce": s.get("kind"), "bond": bond.get("kind"),
           "overlord": bond.get("overlord"), "limit": best, "limit_why": why,
           "over_limit": v is not None and v > best, "notes": []}
    if v is None:
        out["friend"] = "No relations yet"
        return out
    if b in RELIGIONS:
        notes = []
        if v == -2:
            notes.append(f"Disband {label(b)} mercenaries")
        group = ["armenian", "greek", "latin"] if b in ("armenian", "greek", "latin") else (
            ["shia", "sunni"] if b in ("shia", "sunni") else [])
        if group:
            vals = [get(st, a, g) or 0 for g in group]
            if -2 in vals and sum(1 for x in vals if x < 0) > 1:
                notes.append(f"Close {'Christian' if 'latin' in group else 'Muslim'} pilgrimage routes; no new ones")
        if b in LEADERS and v < 0:
            notes.append(f"{', '.join(label(x) for x in LEADERS[b])}: {'not positive' if v == -2 else 'not +2'}")
        out.update(friend="Hostile" if v < 0 else ("Favourable" if v > 0 else "Neutral"), notes=notes)
        return out
    if v == -2:
        friend = "Enemy"
    elif allied and v >= 0:
        friend = "Friendly"
    elif v == -1:
        friend = "Enemy"
    else:
        friend = "Neutral"
    if b in HOLY_LEADERS:
        friend += {-2: ". Remove Defender of the Faith and excommunicate",
                   -1: ". Remove Defender of the Faith; excommunication possible by event",
                   1: ". Excommunication revocable by event",
                   2: ". Remove excommunication; Defender of the Faith possible"}.get(v, "")
    if allied:
        aggression = "No harm allowed (allies)"
    elif truce:
        aggression = "Raid only (truce)"
    else:
        aggression = {0: "Raid, blockade, defend territory",
                      -1: "Raid, blockade, annex, evict, broad territory defense",
                      -2: "Unlimited aggression"}.get(v, "No harm allowed")
    out.update(friend=friend, aggression=aggression, truce_possible=v != -2)
    if b not in HOLY_LEADERS:
        if v == -2:
            out["trade"] = "Close trade and pilgrimage agreements"
        elif v == -1:
            out["trade"] = "Possible (vassal)" if bond.get("kind") == "vassal" else "No new agreements"
        else:
            out["trade"] = "Possible"
    out["alliance"] = {-2: "No", -1: "No, unless same religion and a common enemy"}.get(v, "Possible")
    if b in MINORS and a in MAJORS:
        out["reactions"] = ("No" if v < 0 else "Yes" if bond.get("kind") == "vassal" and bond.get("overlord") == a
                            else "If not another's vassal")
    notes = []
    if v == -2 and allied:
        notes.append("At -2 the alliance or vassalage ends")
    elif v == -1 and allied:
        notes.append("At -1 the alliance ends unless same religion and a common enemy")
    if v == -2 and a in POWERS and b in POWERS:
        notes.append("Evict ambassadors, close embassies; both check relations with a power the Ruling Player chooses")
    out["notes"] = notes
    return out


def summary(st: dict, a: str) -> dict:
    """One power's row: positive relations (Political VP) and what is over its limits.

    Every positive relation counts once, with powers and religions alike: the
    workbook's count (countif +1 and +2 over the whole row), and the only count
    that lands each power in the box its faction board marks for 1110."""
    row = {b: get(st, a, b) for b in EVERYONE if b != a}
    return {"positive": sum(1 for v in row.values() if v and v > 0),
            "over_limit": [b for b in row if row[b] is not None and row[b] > limit(st, a, b)[0]]}


# ── changes ──────────────────────────────────────────────────────────────────

def _set(st: dict, a: str, b: str, v: int, lines: List[str], why: str = "") -> None:
    old = get(st, a, b)
    v = max(-2, min(2, int(v)))
    if old == v:
        return
    st["rel"].setdefault(a, {})[b] = v
    if b in POWERS:
        st["rel"].setdefault(b, {})[a] = v
    lines.append(f"{label(a)}–{label(b)}: {_fmt(old)} → {_fmt(v)}{f' ({why})' if why else ''}")
    key = pair(a, b)
    if v == -2 and (st["bonds"].get(key) or {}).get("kind"):
        lines.append(f"{label(a)}–{label(b)}: the {st['bonds'][key]['kind']} ends at -2")
        st["bonds"].pop(key, None)
    if v > 0:
        _rivalry(st, a, b, lines)
    _apply_limits(st, a, lines)


def _rivalry(st: dict, a: str, b: str, lines: List[str]) -> None:
    for side_groups in RIVALRIES:
        mine = next((g for g in side_groups if b in g), None)
        if not mine:
            continue
        for g in side_groups:
            if g is mine:
                continue
            for x in g:
                if (get(st, a, x) or 0) > 0:
                    _set(st, a, x, 0, lines, f"rivalry with {label(b)}")


def _apply_limits(st: dict, a: str, lines: List[str]) -> None:
    for faith, leaders in LEADERS.items():
        r = get(st, a, faith)
        for x in leaders:
            cur = get(st, a, x)
            if cur is None:
                continue
            cap = 0 if r == -2 else 1 if r == -1 else 2
            if x in ORDERS and (get(st, a, "pontiff") or 0) < 0:
                cap = min(cap, 0)
            if cur > cap:
                _set(st, a, x, cap, lines, f"{label(faith)} at {_fmt(r)}")


def _fmt(v) -> str:
    return "—" if v is None else (f"+{v}" if v > 0 else str(v))


CHECK_KINDS = {"n": "neutral", "up": "increase", "down": "decrease"}
CHECK_ORDER = ["n", "up", "down"]      # provisional: Daniel Hartsig is to settle the order


def checks_of(st: dict, a: str, b: str) -> Dict[str, int]:
    """A pair's checks, {kind: drm}; an older game's int is a neutral check."""
    v = ((st.get("checks") or {}).get(a) or {}).get(b)
    if v is None:
        return {}
    if isinstance(v, int):
        return {"n": v}
    return {k: int(d) for k, d in v.items() if k in CHECK_KINDS}


def _check_text(kind: str, drm: int) -> str:
    return f"{CHECK_KINDS[kind]} check" + (f" {drm:+d}" if drm else "")


def apply_ops(gv: dict, ops: List[dict]) -> Tuple[dict, List[str], List[str]]:
    """Apply changes to a copy of the board; return (state, journal lines, refusals).

      {"op": "set",    "a": power, "b": other, "v": -2..2}
      {"op": "check",  "a": power, "b": other, "t": "n"|"up"|"down", "d": +1 | 0 | -1}
                                     place that check (if not there) and add d to its modifier
      {"op": "uncheck","a": power, "b": other, "t": kind or None}  take that check (or all) off
      {"op": "check_order", "order": ["n", "up", "down"] in any order}
      {"op": "truce",  "a": power, "b": other, "kind": "truce"|"expiring"|None, "left": n}
      {"op": "bond",   "a": power, "b": other, "kind": "ally"|"vassal"|None, "overlord": a|b}
    """
    if not isinstance(ops, list) or not ops or len(ops) > 100:
        raise ValueError("Send 1 to 100 operations")
    st = copy.deepcopy(state(gv))
    lines, refused = [], []
    for op in ops:
        try:
            if not isinstance(op, dict):
                raise ValueError("Bad operation")
            kind, a, b = op.get("op"), op.get("a"), op.get("b")
            if kind == "check_order":
                order = op.get("order")
                if not isinstance(order, list) or sorted(order) != sorted(CHECK_KINDS):
                    raise ValueError("The order lists n, up and down once each")
                st["check_order"] = list(order)
                lines.append("A pair's checks are rolled in this order: " + ", ".join(CHECK_KINDS[k] for k in order))
                continue
            if a not in POWERS:
                raise ValueError(f"{a!r} has no relations to change")
            if b not in EVERYONE or b == a:
                raise ValueError(f"No one called {b!r}")
            if kind == "set":
                v = op.get("v")
                if not isinstance(v, int) or not -2 <= v <= 2:
                    raise ValueError("A relation is -2 to +2")
                _set(st, a, b, v, lines)
            elif kind == "check":
                t = op.get("t") or "n"
                d = op.get("d", 0)
                if t not in CHECK_KINDS:
                    raise ValueError("A check is neutral (n), to increase (up) or to decrease (down)")
                if d not in (1, 0, -1):
                    raise ValueError("A modifier is added +1 or -1 at a time")
                cur = checks_of(st, a, b)
                cur[t] = cur.get(t, 0) + d
                st["checks"].setdefault(a, {})[b] = cur
                lines.append(f"{label(a)} checks relations with {label(b)}: {_check_text(t, cur[t])}")
            elif kind == "uncheck":
                t = op.get("t")
                cur = checks_of(st, a, b)
                gone = [k for k in cur if t in (None, k)]
                for k in gone:
                    cur.pop(k)
                if cur:
                    st["checks"].setdefault(a, {})[b] = cur
                else:
                    st["checks"].get(a, {}).pop(b, None)
                if gone:
                    lines.append(f"{label(a)}: the {' and '.join(CHECK_KINDS[k] for k in gone)} check on {label(b)} "
                                 f"{'is' if len(gone) == 1 else 'are'} taken off")
            elif kind == "truce":
                if b not in POWERS:
                    raise ValueError("Truces are between powers")
                k = op.get("kind")
                key = pair(a, b)
                if k in ("truce", "expiring"):
                    if k == "truce" and get(st, a, b) == -2 and key not in st["status"]:
                        raise ValueError("No truce at -2")
                    st["status"][key] = {"kind": k, "left": max(0, int(op.get("left") or 0))}
                    lines.append(f"{label(a)}–{label(b)}: {k}")
                elif k is None:
                    if st["status"].pop(key, None):
                        lines.append(f"{label(a)}–{label(b)}: the truce ends")
                else:
                    raise ValueError("A truce is truce, expiring or none")
            elif kind == "bond":
                if b not in POWERS:
                    raise ValueError("Alliances and vassalage are between powers")
                k = op.get("kind")
                key = pair(a, b)
                if k in ("ally", "vassal"):
                    if get(st, a, b) == -2:
                        raise ValueError("No alliance or vassalage at -2")
                    bond = {"kind": k}
                    if k == "vassal":
                        ov = op.get("overlord")
                        if ov not in (a, b):
                            raise ValueError("The overlord is one of the two")
                        bond["overlord"] = ov
                    st["bonds"][key] = bond
                    lines.append(f"{label(a)}–{label(b)}: " + (
                        "allied" if k == "ally" else f"{label(b if bond['overlord'] == a else a)} vassal of {label(bond['overlord'])}"))
                elif k is None:
                    old = st["bonds"].pop(key, None)
                    if old:
                        lines.append(f"{label(a)}–{label(b)}: the {old['kind']} ends")
                else:
                    raise ValueError("A bond is ally, vassal or none")
            else:
                raise ValueError(f"Unknown operation {kind!r}")
        except (ValueError, TypeError) as e:
            refused.append(str(e))
    return st, lines, refused


# ── the year's end (Guidebook, Interim, Year End, Relations) ─────────────────

def outcome(total: int, current: int) -> int:
    """How far a check moves a relation: 9-12 +1, 13+ +2, 2-4 -1, 1 or less -2;
    out of neutral only on an even total."""
    step = 2 if total >= 13 else 1 if total >= 9 else -2 if total <= 1 else -1 if total <= 4 else 0
    if current == 0 and total % 2:
        step = 0
    return step


def advance_timers(gv: dict, times: int = 1) -> List[str]:
    """Advance Timers, in every interim (Daniel Hartsig, 4 Dec 2026): each truce
    timer ticks down by one; a truce whose timer runs out is removed. Pass Time
    advances all timers 6 times. A truce left "expiring" by an older game has
    no time left and goes at the next tick."""
    st = copy.deepcopy(state(gv))
    lines = []
    for key, s in sorted(st["status"].items()):
        if s.get("kind") not in ("truce", "expiring"):
            continue
        a, b = key.split("|")
        left = 0 if s.get("kind") == "expiring" else int(s.get("left") or 0)
        left -= times
        if left <= 0:
            st["status"].pop(key)
            lines.append(f"{label(a)}–{label(b)}: the truce timer has run out, the truce ends")
        else:
            st["status"][key] = {"kind": "truce", "left": left}
    gv[KEY] = st
    return lines


def long_peace(gv: dict) -> List[str]:
    """A long Pass Time: "Remove all alliances and timers (including loans,
    truces...)". Vassalage is not an alliance and stays."""
    st = copy.deepcopy(state(gv))
    lines = []
    for key in sorted(st["status"]):
        a, b = key.split("|")
        lines.append(f"{label(a)}–{label(b)}: the truce is removed (long pass)")
    st["status"] = {}
    for key in sorted(k for k, v in st["bonds"].items() if v.get("kind") == "ally"):
        a, b = key.split("|")
        st["bonds"].pop(key)
        lines.append(f"{label(a)}–{label(b)}: the alliance is removed (long pass)")
    gv[KEY] = st
    return lines


def year_end(gv: dict, roll2d6) -> Tuple[dict, List[str], List[dict]]:
    """The interim of turn 6: the automatic checks are added (Shia and Sunni
    majors with their caliph, majors with their major-power vassals), then
    every check is rolled: 2d6 + the relation + the markers. ``roll2d6(why)``
    returns the two dice. (Truce timers tick in every interim: advance_timers.)"""
    st = copy.deepcopy(state(gv))
    lines, rolls = [], []
    def add_neutral(x, y, drm):
        cur = checks_of(st, x, y)
        cur["n"] = cur.get("n", 0) + drm
        st["checks"].setdefault(x, {})[y] = cur
    for maj, cal in CALIPH_OF.items():
        add_neutral(maj, cal, -1)
    for key, bond in st["bonds"].items():
        if bond.get("kind") == "vassal":
            a, b = key.split("|")
            if a in MAJORS and b in MAJORS:
                ov = bond["overlord"]
                add_neutral(ov, b if ov == a else a, -1)
    order = st.get("check_order") or CHECK_ORDER
    for a in POWERS:
        for b in sorted(st["checks"].get(a) or {}):
            pending = checks_of(st, a, b)
            for t in [k for k in order if k in pending]:
                mods = pending[t]
                cur = get(st, a, b)
                if cur is None:
                    continue
                dice = list(roll2d6(f"CoS relations check {a}-{b}"))
                total = sum(dice) + cur + mods
                step = outcome(total, cur)
                step = max(step, 0) if t == "up" else min(step, 0) if t == "down" else step
                new = max(-2, min(2, cur + step))
                rolls.append({"a": a, "b": b, "kind": t, "dice": dice, "current": cur, "mods": mods, "total": total, "new": new})
                how = f"{CHECK_KINDS[t]} check: {dice[0]}+{dice[1]}{cur:+d}{mods:+d} = {total}"
                if new != cur:
                    _set(st, a, b, new, lines, how)
                else:
                    lines.append(f"{label(a)}–{label(b)} stays {_fmt(cur)} ({how})")
    st["checks"] = {}
    return st, lines, rolls

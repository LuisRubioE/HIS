"""TM field battle (section 14 and 14.1 of the printed rulebook), on the
server, where the 13.1 sequence (engagement.py) leaves it: enemy units still
outside the fortifications of the destination.

  b_resp     response cards that change the units present (Nobles Return Home 53,
             Mercenary Militias 61), any player, in Impulse Order (step 1);
  b_charge   the attacker, then the defender, decide on a cavalry charge;
  b_catt     the attacker's Combat cards (step 4), each one open to
  b_cancel   cancellation (Ambush 48 second option, Witchcraft 62) by any other player;
  b_cdef     each defending player's Combat cards (step 5);
  (roll)     the dice (step 6), with the formula already proven against the
             rulebook (deck_engine._tm_hits), and the cards' effects;
  b_after    Leadership (51), either side (step 6);
  b_losses   each side's casualties (step 8): the first a cavalry unit if it charged,
             of the rest at least half regulars or cavalry if possible, split
             between allied powers; at once when there is only one way;
  (capture)  leaders of a side wiped out go to the winner's dungeon (step 9);
  b_pursuit  Cavalry Pursuit (50, first option): the winner with cavalry left;
  b_retreat  the loser (14.1): up to four units into its fortification, the rest to
             one legal adjacent space; the attacker goes back where it came from;
  (siege)    in a fortified space won by the attacker: a siege if it has more units
             than those inside, otherwise it leaves (15.3) (step 11).

The Combat cards (42-46) change the numbers as their texts say. Heavy
Cavalry makes the opponent choose units to remove before the battle; Nobles
Return Home and Mercenary Militias are applied as the player states them
(the units they take off or add), noted in the journal.
"""
import copy
import math
from typing import Dict, List, Optional, Tuple

from ... import deck_engine as de
from . import engagement as E
from . import moves as mv
from . import spring as sp
from . import windows as W

COMBAT = {"TM-042": "Arquebusiers", "TM-043": "Favorable Terrain", "TM-044": "Fierce Defense",
          "TM-045": "Heavy Cavalry", "TM-046": "Surprise Attack"}
CANCEL = {"TM-048": "Ambush", "TM-062": "Witchcraft"}
RESP = {"TM-053": "Nobles Return Home", "TM-061": "Mercenary Militias"}
GREAT_CAPTAIN = "gran_capitan"


def cancel_cards(port) -> List[str]:
    """What may cancel a Combat card now: Witchcraft only one played "during the Action Phase" (TM-062)."""
    action = getattr(port, "in_action_phase", lambda: True)()
    return sorted(c for c in CANCEL if action or c != "TM-062")


# ── the sides ────────────────────────────────────────────────────────────────

def _kind(m) -> str:
    c = de._tm_board_def()["catalog"].get(m.get("ctype")) or {}
    u = c.get("unit")
    if c.get("power") == "tribal":
        return "mil"                                 # 20.9: the tribal insurgents fight as Militia
    if u == "cav":
        return "cav"
    if u == "art":
        return "art"
    if u == "inf":
        return "mil" if de._tm_face(m) == "M" else "reg"
    return "reg"                                     # minor regulars, Military Orders


def _cls_kind(cls: str) -> str:
    """_kind of a class of units."""
    return mv.cls_parts(cls)[1] if mv.cls_parts(cls)[1] in ("cav", "art") else "mil" if cls.endswith("|M") else "reg"


def forces(gv, sid: str, powers) -> dict:
    units = [m for q, f in E.land_at(gv, sid).items() if q in powers for m in f["units"]]
    leaders = [m for q, f in E.land_at(gv, sid).items() if q in powers for m in f["leaders"]]
    out = {"reg": 0, "mil": 0, "cav": 0, "art": 0}
    bencomo = any(m.get("id") == "bencomo" for f in E.land_at(gv, sid).values() for m in f["leaders"])
    for m in units:
        k = _kind(m)
        if k == "reg" and m.get("ctype", "").startswith("guanche.") and not bencomo:
            k = "mil"                                  # 21.8: Guanches fight as militia unless with Bencomo
        out[k] += int(m.get("v") or 0)
    out["br"] = E.best_br(leaders)
    out["leaders"] = [m.get("id") for m in leaders]
    out["total"] = out["reg"] + out["mil"] + out["cav"] + out["art"]
    return out


def charge_dice(cav: int) -> int:
    return (1 + (cav - 1) // 2) if cav >= 1 else 0


def side_dice(f: dict, role: str, strategic: bool, charge: bool, mine: list, theirs: list, mover_player: str,
              bonus: bool = True) -> dict:
    """How many dice a side rolls and which of them may hit on a 4 (14 steps 2, 3, 6), with its Combat cards.
    bonus False: a Foreign War, where no defender receives extra dice (20.9)."""
    n = f["reg"] + f["mil"] + f["cav"] + f["br"]
    src = f["reg"] + f["cav"]
    if role == "def" and bonus:
        n += 1 + (1 if strategic else 0)
        src += 1 + (1 if strategic else 0)
    ch = charge_dice(f["cav"]) if charge else 0
    if "TM-042" in theirs:
        ch = 0                                        # Arquebusiers: the opponent loses its charge dice
    n += ch
    extra = 0
    if "TM-042" in mine:
        extra += 3 + (1 if GREAT_CAPTAIN in f["leaders"] else 0)
    if "TM-043" in mine and role == "att":
        extra += 6 if (mover_player == "muslim" and f["cav"] > 0) else 4
    if "TM-044" in mine and role == "def":
        extra += math.ceil((f["reg"] + f["mil"] + f["cav"]) / 2)
    four = src if "TM-042" not in theirs else 0       # Arquebusiers: none of the opponent's 4s hit
    only_six = "TM-043" in theirs and role == "att"   # Favorable Terrain played by the defender
    return {"n": n + extra, "src": 0 if only_six else four, "min": 6 if only_six else 5, "charge": ch, "extra": extra}


def _charged(b: dict, side: str) -> bool:
    """14 step 8: "If your side received any extra dice from a cavalry charge": not when the
    opponent's Arquebusiers (TM-042) took them away."""
    return bool(b["charge"][side]) and "TM-042" not in ((b.get("cards") or {}).get("def" if side == "att" else "att") or [])


def hits(dice: list, d: dict) -> int:
    if d["min"] == 6:
        return sum(1 for x in dice if x == 6)
    return de._tm_hits(dice, d["src"], 0)


# ── losses (14 step 8) ───────────────────────────────────────────────────────

def _classes(gv, sid, powers) -> List[Tuple[str, int, str]]:
    out = {}
    for m in E._ms(gv):
        if m.get("space") == sid and E._is_land_unit(m) and E._power(m) in powers:
            c = sp._cls(m)
            k = _kind(m)
            n, _k = out.get(c, (0, k))
            out[c] = (n + int(m.get("v") or 0), k)
    return [(c, n, k) for c, (n, k) in sorted(out.items())]


# 5.3: the major powers a formation may mix (Anjou, Ferdinand and the Great Captain, the
# Nasrid leaders, Afonso V); Morisco units are Nasrid. Any other power on a side is an
# allied minor (or independent), whose units "are considered to be units of their
# controlling major power" (9.2), so their losses count for whichever major the owner says.
MAJORS = {"castile", "aragon", "france", "catalonia", "north_africa", "nasrid", "portugal", "beltranejos"}


def _major(cls: str) -> Optional[str]:
    p = (cls or "").split("|")[0]
    p = {"morisco": "nasrid", "ottoman": "north_africa"}.get(p, p)      # 20.1; 20.2
    return p if p in MAJORS else None


def _even_ok(have: Dict[str, int], minors_have: int, lost: Dict[str, int], minors_lost: int) -> bool:
    """14 step 8: "the number of casualties must be split between them as evenly as
    possible, regardless of type": no major power loses 2 more than another that could
    still have lost one (allied minors' losses go to whichever major makes it even)."""
    majors = sorted(m for m, h in have.items() if h > 0)
    if len(majors) < 2:
        return True

    def spread(k, i):
        if i == len(majors) - 1:
            yield [k]
            return
        for x in range(k, -1, -1):
            for rest in spread(k - x, i + 1):
                yield [x] + rest
    for f in spread(minors_lost, 0):
        x = {m: lost.get(m, 0) + f[i] for i, m in enumerate(majors)}
        full = {m: lost.get(m, 0) >= have[m] and minors_lost >= minors_have for m in majors}
        if all(x[a_] <= x[b_] + 1 or full[b_] for a_ in majors for b_ in majors):
            return True
    return False


def loss_problem(classes: List[Tuple[str, int, str]], n: int, first_cav: bool, counts: Dict[str, int],
                 half_regular: bool = True, split=False, all_cav: bool = False) -> Optional[str]:
    """Why these losses (counts by class) break 14 step 8 (or 15.1 step 8), or None.
    split: False, or how many each major power loses (loss_quota), or True for the even
    split of a battle saved before the odd loss was rolled for.
    all_cav: both sides eliminated, and the unit this one keeps may not be a cavalry unit that charged.
    half_regular: a number on a side of several players: the regulars or cavalry this one's losses need (_half)."""
    kinds = {c: k for c, _h, k in classes}
    have_by = {c: h for c, h, _k in classes}
    cav = sum(k for c, k in counts.items() if kinds.get(c) == "cav")
    rc = sum(k for c, k in counts.items() if kinds.get(c) in ("reg", "cav"))
    cav_have = sum(h for c, h, k in classes if k == "cav")
    rc_have = sum(h for c, h, k in classes if k in ("reg", "cav"))
    first = 1 if (first_cav and cav_have and n > 0) else 0      # no losses, no first one (TM-046 without a hit)
    if first and cav < 1:
        return "the first loss must be a cavalry unit: your side charged (14 step 8)"
    if all_cav and cav < cav_have < sum(have_by.values()):
        return "the unit you keep may not be a cavalry unit: your side charged (14 step 8)"
    if not isinstance(half_regular, bool):
        if rc < min(half_regular, n, rc_have):
            return (f"at least {min(half_regular, n, rc_have)} of these losses must be regulars or cavalry: half of your side's, "
                    f"rounded down, and your allies have no more to give (14 step 8)")
    elif half_regular:
        need = min((n - first) // 2, rc_have - first)
        if rc - first < need:
            return (f"at least {need} of the {n - first} other losses must be regulars or cavalry "
                    f"(half, rounded down; 14 step 8)")
    if split:
        have = {}
        lost = {}
        mh = ml = 0
        for c, h in have_by.items():
            mj = _major(c)
            if mj:
                have[mj] = have.get(mj, 0) + h
                lost[mj] = lost.get(mj, 0) + counts.get(c, 0)
            else:
                mh += h
                ml += counts.get(c, 0)
        if isinstance(split, dict):
            if any(lost.get(m, 0) > split.get(m, 0) for m in have):
                return f"the losses are split evenly, the odd one by a die: {_quota_text(split)}, whatever the type (9.2)"
        elif not _even_ok(have, mh, lost, ml):
            names = " and ".join(mv.power_name(m) for m in sorted(have) if have[m] > 0)
            return f"the losses must be split as evenly as possible between {names}, whatever the type (14 step 8)"
    return None


def _quota_text(quota: Dict[str, int]) -> str:
    return ", ".join(f"{mv.power_name(m)} {k}" for m, k in sorted(quota.items()))


def loss_quota(gv, sid, powers, n: int, first_cav: bool, half_regular: bool, roll, want: Optional[Dict[str, int]] = None):
    """9.2: "battle and assault losses are split evenly between the powers until a power is
    eliminated; roll randomly to see who suffers any odd loss": how many each major power of
    one player loses, a die for the odd one when either could take it. Its allied minors'
    losses count for whichever the owner says. False with one major power: nothing to split.
    want: how the split of the whole side left them (split_majors), kept if these units allow it."""
    classes = _classes(gv, sid, powers)
    n = min(n, sum(h for _c, h, _k in classes))
    majors = sorted({_major(c) for c, h, _k in classes if h > 0} - {None})
    if len(majors) < 2 or n < 1:
        return False
    a, b = majors[0], majors[1]                      # a player has never more than two
    can = [q for q in ({a: x, b: n - x} for x in range(n + 1))
           if loss_options(gv, sid, powers, n, first_cav, half_regular, q)]
    if not can:
        return False
    if want in can:
        return want
    least = min(abs(q[a] - q[b]) for q in can)
    can = [q for q in can if abs(q[a] - q[b]) == least]
    if len(can) == 1:
        return can[0]
    return can[(roll(1, "TM 9.2 who takes the odd loss")[0] - 1) % len(can)]


def loss_rules(gv, sid, powers, n: int, first_cav: bool, half_regular: bool = True, split=False,
               all_cav: bool = False) -> List[str]:
    """What this player must respect, in words, for the form."""
    classes = _classes(gv, sid, powers)
    n = min(n, sum(c[1] for c in classes))
    cav_have = sum(h for _c, h, k in classes if k == "cav")
    rc_have = sum(h for _c, h, k in classes if k in ("reg", "cav"))
    first = 1 if (first_cav and cav_have) else 0
    out = []
    if first:
        out.append("The first loss is a cavalry unit: your side charged.")
    if all_cav and 0 < cav_have < sum(c[1] for c in classes):
        out.append("Both sides are eliminated and yours keeps one unit: not a cavalry unit, as your side charged.")
    if not isinstance(half_regular, bool):
        if min(half_regular, n, rc_have) > 0:
            out.append(f"At least {min(half_regular, n, rc_have)} must be regulars or cavalry: half of your side's losses, "
                       f"rounded down, less what your allies give.")
    elif half_regular:
        need = min((n - first) // 2, rc_have - first)
        if need > 0:
            out.append(f"Of the {'other ' if first else ''}{n - first} loss{'es' if n - first != 1 else ''}, "
                       f"at least {need} must be regulars or cavalry (half, rounded down).")
    if split:
        majors = sorted({m for c, h, _k in classes if h > 0 for m in [_major(c)] if m})
        if len(majors) > 1:
            minors = any(not _major(c) for c, h, _k in classes if h > 0)
            either = " (allied minor units count for either)" if minors else ""
            if isinstance(split, dict):
                out.append(f"Split evenly, the odd loss by a die: {_quota_text(split)}, whatever the type{either}.")
            else:
                out.append("Split them as evenly as possible between " + " and ".join(mv.power_name(m) for m in majors)
                           + ", whatever the type" + either + ".")
    if not half_regular and not split and not first:
        out.append("Any units you like.")
    return out


def loss_options(gv, sid, powers, n: int, first_cav: bool, half_regular: bool = True, split=False,
                 all_cav: bool = False) -> List[list]:
    """Every distinct legal way to take n losses there (picks by class); stops at two."""
    classes = _classes(gv, sid, powers)
    total = sum(c[1] for c in classes)
    n = min(n, total)
    out: List[list] = []

    def rec(i, left, vec):
        if len(out) > 1:
            return
        if i == len(classes):
            if left == 0 and loss_problem(classes, n, first_cav, {classes[j][0]: k for j, k in enumerate(vec)},
                                          half_regular, split, all_cav) is None:
                out.append([{"cls": classes[j][0], "n": k} for j, k in enumerate(vec) if k])
            return
        for k in range(min(classes[i][1], left), -1, -1):
            rec(i + 1, left - k, vec + [k])
    rec(0, n, [])
    return out


def why_illegal(gv, sid, powers, n: int, first_cav: bool, picks: list, half_regular: bool = True,
                split=False, all_cav: bool = False) -> Optional[str]:
    """None when the picks are a legal choice of the n losses, else the reason in words."""
    classes = _classes(gv, sid, powers)
    have = {c: h for c, h, _k in classes}
    total = sum(have.values())
    n = min(n, total)
    if any(p.get("cls") not in have or int(p.get("n") or 0) < 1 or int(p["n"]) > have[p["cls"]] for p in picks):
        return "choose among the units there"
    if sum(int(p.get("n") or 0) for p in picks) != n:
        return f"choose exactly {n} unit{'s' if n != 1 else ''}"
    counts: Dict[str, int] = {}
    for p in picks:
        counts[p["cls"]] = counts.get(p["cls"], 0) + int(p["n"])
    return loss_problem(classes, n, first_cav, counts, half_regular, split, all_cav)


def legal_loss(gv, sid, powers, n: int, first_cav: bool, picks: list, half_regular: bool = True,
               split=False) -> bool:
    return why_illegal(gv, sid, powers, n, first_cav, picks, half_regular, split) is None


def player_groups(gv, powers) -> Dict[str, List[str]]:
    """The powers of a side by the player who answers for them: a major power's own,
    and an allied minor's with its ally's; a power nobody answers for alone."""
    out: Dict[str, List[str]] = {}
    for q in powers:
        who = E.player_of(q) or E.minor_player(gv, [q]) or q
        out.setdefault(who, []).append(q)
    return out


def split_losses(gv, sid, powers, n: int, roll, groups: Optional[Dict[str, List[str]]] = None) -> Dict[str, int]:
    """9.2: between allied powers (or players: groups) as evenly as possible; an odd loss by a die."""
    return _spread_losses({q: ({q: h}, 0) for q in powers
                           for h in [sum(h for _c, h, _k in _classes(gv, sid, (groups or {}).get(q) or [q]))] if h}, n, roll)


def split_majors(gv, sid, groups: Dict[str, List[str]], n: int, roll) -> Dict[str, Dict[str, int]]:
    """14 step 8, 15.1 step 8: a side's losses "split between them as evenly as possible", power by power, whoever
    plays them: {player: {major power: its losses}}. An allied minor's units are its ally's (9.2), and count for
    either of its major powers; those of a power nobody answers for, for themselves."""
    have = {}
    for g, qs in groups.items():
        own: Dict[str, int] = {}
        minors = 0
        for c, h, _k in _classes(gv, sid, qs):
            if _major(c):
                own[_major(c)] = own.get(_major(c), 0) + h
            else:
                minors += h
        if own or minors:
            have[g] = (own, minors) if own else ({g: minors}, 0)
    lost = _spread_losses(have, n, roll)
    return {g: {q: lost[q] for q in own} for g, (own, _m) in have.items()}


def _spread_losses(have: Dict[str, Tuple[Dict[str, int], int]], n: int, roll) -> Dict[str, int]:
    """have: {group: ({power: its units}, units there that count for any of them)}. One loss each, again and
    again, "until a power is eliminated"; a die for the odd one."""
    group = {q: g for g, (own, _m) in have.items() for q in own}
    out = {q: 0 for q in group}
    left = min(n, sum(sum(own.values()) + m for own, m in have.values()))

    def may_lose(q: str) -> bool:
        own, minors = have[group[q]]
        return sum(max(0, out[x] + (x == q) - h) for x, h in own.items()) <= minors
    while left > 0:
        open_ = [q for q in out if may_lose(q)]
        open_ = [q for q in open_ if out[q] == min(out[x] for x in open_)]
        q = open_[(roll(1, "TM 9.2 who takes the odd loss")[0] - 1) % len(open_)] if left < len(open_) and len(open_) > 1 else open_[0]
        out[q] += 1
        left -= 1
    return out


def _first_cavalry(gv, sid, groups: Dict[str, List[str]], split: Dict[str, int], roll) -> Optional[str]:
    """14 step 8: after a charge "the first casualty" the side takes is a cavalry unit: one for
    the side, not one per ally. Which group gives it: one that has cavalry and a loss to take,
    by a die between several; a lone loss that fell on an ally without cavalry comes to it."""
    cav = [g for g in split if any(h > 0 and k == "cav" for _c, h, k in _classes(gv, sid, groups[g]))]
    if not cav or not any(split.values()):           # a surprise without a hit costs nothing (TM-046)
        return None
    can = [g for g in cav if split[g] > 0] or cav
    g = can[(roll(1, "TM 14 whose cavalry is the first loss")[0] - 1) % len(can)] if len(can) > 1 else can[0]
    if split[g] == 0:
        split[max(split, key=lambda x: split[x])] -= 1
        split[g] = 1
    return g


# ── retreat (14.1) ───────────────────────────────────────────────────────────

def _suits_all(gv, turn, sid: str, powers, attacker_lost: bool, came_from: str) -> List[str]:
    """14.1: the spaces legal for every one of these powers with units left there, empty or not."""
    if attacker_lost:
        cand = [came_from]
    else:
        cand = [s for s in E.neighbours(sid) if s != came_from]
    b = E.board(gv, turn)
    powers = E.who_leaves(gv, sid, powers)
    blocked = {m.get("space") for m in E._ms(gv) if m.get("kind") == "status" and m.get("type") == "plague"} | E.unrest_spaces(gv, powers)
    out = []
    for s in cand:
        if s in blocked or not b.in_play(s):
            continue
        c = E.holder(gv, b.controller(s))             # the Moriscos' after the surrender: never Spain's friend (9.4)
        if not all(c == q or E.friendly(gv, q, c) for q in E.retreat_as(powers, s)):
            continue
        if E.shut_by_enemy(gv, s, E.retreat_as(powers, s)):
            continue
        out.append(s)
    return E.open_to(gv, sid, powers, out)


def retreat_spaces(gv, turn, sid: str, powers, attacker_lost: bool, came_from: str) -> List[str]:
    """14.1: where the losers may go: a space that suits them all or, with none, some of them (E.where_some_may)."""
    return E.where_some_may(E.who_leaves(gv, sid, powers), lambda qs: _suits_all(gv, turn, sid, qs, attacker_lost, came_from))


def retreat_closed(gv, turn, sid: str, powers, attacker_lost: bool, came_from: str, dest: Optional[str]) -> List[str]:
    """The powers of the losers whose units dest is closed to: they are eliminated (E.closed_to)."""
    return E.closed_to(E.who_leaves(gv, sid, powers), lambda qs: _suits_all(gv, turn, sid, qs, attacker_lost, came_from), dest)


def retreat_choices(gv, turn, sid: str, powers, attacker_lost: bool, came_from: str, sure=()) -> dict:
    """14.1 while some may still go inside: the spaces legal for one of these powers at least, with those of
    them each is closed to ("shut"), and for the powers whose units are outside for certain (sure): for all
    of them if any space is. {destinations, shut}, as an avoid battle's question has them."""
    here = [q for q in E.who_leaves(gv, sid, powers) if q not in sure]
    all_ = here + [q for q in sure if q not in here]
    may = {q: set(retreat_spaces(gv, turn, sid, [q], attacker_lost, came_from)) for q in all_}
    out = set.union(*may.values()) if may else set()
    if sure:
        out &= set(retreat_spaces(gv, turn, sid, list(sure), attacker_lost, came_from))
    shut = {s: [q for q in all_ if s not in may[q] and q in E.retreat_as(all_, s)] for s in out}
    return {"destinations": sorted(out, key=lambda s: (len(shut[s]), s)),
            **({"shut": {s: qs for s, qs in shut.items() if qs}} if any(shut.values()) else {})}


# ── the battle as steps of the sequence ──────────────────────────────────────

def _players_of(gv, powers) -> List[str]:
    """The players with units on a side: an active minor's ally among them (21.3)."""
    ps = []
    for q in powers:
        p = E.power_player(gv, q)
        if p and p not in ps:
            ps.append(p)
    return sorted(ps, key=lambda p: E.IMPULSE.index(p) if p in E.IMPULSE else 9)


def _strategic(gv, sid: str, ctrl: Optional[str], dpow, dplayers) -> bool:
    """14 step 3: a strategic space "controlled by the defender", who is a player: any of his powers holds it."""
    return de.tm_space_type(gv, sid) == "strategic" and (ctrl in dpow or E.power_player(gv, ctrl) in dplayers)


def _join_side(gv, st: dict, player: str, data: dict) -> None:
    """In place on st: the militia just added to the battle's space by Mercenary Militias (TM-061) fight
    in it, of a power that had no units there too: "each defending infantry ... unit in the space"
    rolls a die (14 step 3). Not those put inside a fortress under siege."""
    b = st["battle"]
    for q in [a["power"] for a in data.get("add") or [] if a.get("space") == st["to"]]:
        if q in b["att"]["powers"] or q in b["def"]["powers"]:
            continue
        side = "att" if player == b["att"]["player"] else "def"
        if data.get("option") != "switch" and (E._besieged(gv, st["to"], q) or side == "def" and player not in b["def"]["players"]
                                               and q not in E.defenders_in(gv, st["to"], E.fighters(st))):
            continue
        if side == "att" and data.get("option") != "switch" and b["def"]["powers"] \
                and not any(r in E.INDEPENDENT_POWERS or E.enemy(gv, q, r, st["to"], limited=True) for r in b["def"]["powers"]):
            continue                                  # of a power at peace with the defenders (2.2)
        b[side]["powers"] = list(b[side]["powers"]) + [q]
        if side == "att":
            st["powers"] = list(st["powers"]) + [q]
        else:
            b["def"]["players"] = sorted(set(b["def"]["players"]) | set(_players_of(gv, [q])),
                                         key=lambda p: E.IMPULSE.index(p) if p in E.IMPULSE else 9)
            b["strategic"] = b["strategic"] or _strategic(gv, st["to"], E.board(gv, st["turn"]).controller(st["to"]),
                                                          b["def"]["powers"], b["def"]["players"])


def init(port, st: dict) -> dict:
    gv = port.gv()
    defs = E.defenders_in(gv, st["to"], E.fighters(st))
    dpow = [q for q in defs if not E._besieged(gv, st["to"], q)]
    st = dict(st)
    sid = st["to"]
    ctrl = E.held_by(gv, st["turn"], sid)
    dplayers = _players_of(gv, dpow)
    st["battle"] = {"att": {"player": st["mover"], "powers": list(st["powers"])},
                    "def": {"players": dplayers, "powers": dpow},
                    "strategic": _strategic(gv, sid, ctrl, dpow, dplayers),
                    "charge": {"att": False, "def": False}, "cards": {"att": [], "def": []},
                    "di": 0, "roll": None, "notes": []}
    relief = relief_of(gv, st)
    if relief:
        st["battle"]["relief"] = relief
    port.log("tm_battle_start", {"id": st["id"], "place": mv.place_name(sid),
                                 "attacker": forces(gv, sid, st["powers"]), "defender": forces(gv, sid, dpow),
                                 "strategic": st["battle"]["strategic"], "relief": bool(relief)})
    if relief and relief["inside"]:
        # 15.2: the units inside of the same power may join the battle, or be held back
        st["step"], st["waiting"] = "b_relief_ask", [st["mover"]]
        st["pending"] = {"ask": "relief", "avail": relief["inside"]}
        return st
    st["step"], st["waiting"], st["pending"] = "b_resp", list(port.players()), {"cards": sorted(RESP)}
    return st


# ── relief forces (15.2) ─────────────────────────────────────────────────────

def _hold(sid: str) -> str:
    """Where the units held back inside wait while the battle is fought (not a place on the map)."""
    return f"{sid}~inside"


def relief_of(gv, st: dict) -> Optional[dict]:
    """A move into a space where the mover's own power is besieged: a relief
    force. The units of that power that were inside before it came, by class
    (and their leaders), are 'inside'; the relief force is what moved in."""
    from . import sieges as SG
    sid = st["to"]
    siege = SG.sieges(gv).get(sid)
    if not siege or st.get("kind") == "assault":
        return None
    around = SG.outside_powers(siege)
    inside = SG.inside_powers(gv, sid, around)
    if not any(q in st["powers"] or E.power_player(gv, q) == st["mover"] for q in inside):
        return None
    moved = {p["cls"]: p["n"] for p in st["picks"] if p.get("cls")}
    moved_leaders = {p["item"]["id"] for p in st["picks"] if p.get("item")}
    was_inside = []
    # the ruling of 25 Dec 2026: the other power of the same player joins too, with a leader who commands both (5.1)
    mixed = [q for q in inside if q not in st["powers"] and q != "papacy" and E.power_player(gv, q) == st["mover"]
             and any(E.enemy(gv, q, r, sid, limited=True) for r in around)      # its own war, not the relief force's (2.2)
             and any(_both(gv, l, st["powers"], [q]) for l in moved_leaders | _leaders_in(gv, sid))]
    for p in E.picks_of(gv, sid, list(st["powers"]) + mixed):
        if p.get("cls"):
            k = p["n"] - moved.get(p["cls"], 0)
            if k > 0:
                was_inside.append({"cls": p["cls"], "n": k})
        elif p["item"]["id"] not in moved_leaders:
            was_inside.append(p)
    ctrl = E.held_by(gv, st["turn"], sid)
    side = [q for q in inside if q not in st["powers"]] + [ctrl]
    if not was_inside and not any(q in st["powers"] or E.friendly(gv, p, q) or E.friendly(gv, q, p) for q in side for p in st["powers"]):
        return None                                   # nobody of the mover's side is besieged there
    return {"inside": was_inside, "held": [], "joined": was_inside, "besiegers": around, **({"mixed": mixed} if mixed else {})}


def _leaders_in(gv, sid: str) -> set:
    return {m.get("id") for m in E._ms(gv) if m.get("kind") == "leader" and m.get("space") == sid}


def _both(gv, lid: str, powers, others) -> bool:
    """A leader who may command units of all these powers in one formation (5.1)."""
    both = list(powers) + list(others)
    return all(sp.commands(gv, lid, q) for q in both) and not sp.morisco_mix(gv, both, [lid])


def _relief_join(port, st: dict, chosen: list) -> dict:
    """The units inside that the player keeps out of the battle wait aside (15.2)."""
    b = st["battle"]
    rel = b["relief"]
    joined = {p["cls"]: p["n"] for p in chosen if p.get("cls")}
    joined_leaders = {p["item"]["id"] for p in chosen if p.get("item")}
    mixed = [q for q in rel.get("mixed") or [] if any(c.split("|")[0] == q and n for c, n in joined.items())
             or any(E._power({"kind": "leader", "id": l}) == q for l in joined_leaders)]
    if mixed:
        lead = joined_leaders | {p["item"]["id"] for p in st["picks"] if p.get("item")}
        own = sorted({p["cls"].split("|")[0] for p in st["picks"] if p.get("cls")}) or list(st["powers"])
        if not any(_both(port.gv(), l, own, mixed) for l in lead):
            raise E.Refused("Units of your other power join the relief battle only with a leader who commands both (15.2, 5.1)")
        st["powers"] = list(st["powers"]) + mixed          # they fight, retreat and lose as one side with the relief force
        b["att"]["powers"] = list(b["att"]["powers"]) + mixed
    held = []
    for p in rel["inside"]:
        if p.get("cls"):
            k = p["n"] - joined.get(p["cls"], 0)
            if k > 0:
                held.append({"cls": p["cls"], "n": k})
        elif p["item"]["id"] not in joined_leaders:
            held.append(p)
    gv = port.gv()
    if held:
        gv = E.relocate(gv, st["to"], _hold(st["to"]), held)
    rel["held"], rel["joined"] = held, [p for p in rel["inside"] if p not in held] if not held else \
        [{"cls": c, "n": n} for c, n in joined.items() if n] + [p for p in chosen if p.get("item")]
    port.save_gv(dict(gv, tm_engagement=st))
    port.log("tm_battle_relief", {"id": st["id"], "joined": E.describe(gv, st["to"], rel["joined"]) if rel["joined"] else "none",
                                  "held": E.describe(gv, _hold(st["to"]), held) if held else "none"})
    st["step"], st["waiting"], st["pending"] = "b_resp", list(port.players()), {"cards": sorted(RESP)}
    return st


def _relief_back(gv: dict, st: dict) -> dict:
    """The units held back return inside the fortification."""
    rel = st["battle"].get("relief") or {}
    if rel.get("held"):
        gv = E.relocate(gv, _hold(st["to"]), st["to"], E.picks_of(gv, _hold(st["to"]), list(st["powers"]) + list(rel.get("mixed") or [])))
    return gv


def _lead_def(st) -> str:
    b = st["battle"]
    return b["def"]["players"][0] if b["def"]["players"] else None


def advance(port, st: dict) -> dict:
    """One automatic step of the battle; the caller saves and loops."""
    gv = port.gv()
    b = st["battle"] if st.get("battle") else None
    step = st["step"]
    if step == "battle":
        return init(port, st)
    sid = st["to"]
    if step in BEFORE_DICE and not b.get("roll"):
        empty = [x for x in ("att", "def") if not forces(gv, sid, b[x]["powers"])["total"]]
        if empty:
            return _no_battle(port, st, empty)
    if step == "b_resp_done":
        if b.get("relief") and "fought" not in b["relief"]:      # who is there before the first loss (15.2)
            b["relief"]["fought"] = E.by_class([p for p in E.picks_of(gv, sid, b["att"]["powers"]) if p.get("cls")])
        return offer_trade(port, st, "b", "before", "b_charge_att")
    if step == "b_charge_att":
        if forces(gv, sid, b["att"]["powers"])["cav"] > 0:
            st["waiting"], st["pending"] = [b["att"]["player"]], {"ask": "charge", "side": "att"}
        else:
            st["step"] = "b_charge_def"
        return st
    if step == "b_charge_def":
        lead = _lead_def(st)
        if lead and forces(gv, sid, b["def"]["powers"])["cav"] > 0:
            st["waiting"], st["pending"] = [lead], {"ask": "charge", "side": "def"}
        else:
            st["step"] = "b_catt"
        return st
    if step == "b_catt":
        st["waiting"], st["pending"] = [b["att"]["player"]], {"ask": "combat", "side": "att", "cards": sorted(COMBAT)}
        return st
    if step == "b_cdef":
        ps = b["def"]["players"]
        if b["di"] < len(ps):
            st["waiting"], st["pending"] = [ps[b["di"]]], {"ask": "combat", "side": "def", "cards": sorted(COMBAT)}
        else:
            st["step"] = "b_roll"
        return st
    if step == "b_roll":
        return _roll(port, st)
    if step == "b_after_done":
        r = b.get("roll") or {}
        other = "def" if r.get("first") == "att" else "att"
        if r.get("first") and other not in r:         # Surprise Attack: the losses of its roll, then the other side rolls
            _queue_losses(port, st, other, r[r["first"]]["hits"], first_cav=_charged(b, other), then="b_roll")
            return st
        return _casualties(port, st)
    if step == "b_capture":
        if not b.get("trade_after"):
            b["trade_after"] = True
            return offer_trade(port, st, "b", "after", "b_capture")
        return _capture(port, st)
    if step == "b_pursuit_done":
        _capture_eliminated(port, st)                 # 14 step 9 again: the pursuit may have taken the last unit
        st["step"] = "b_retreat"
        return st
    if step == "b_retreat":
        return _retreat(port, st)
    if step == "b_siege":
        return _siege(port, st)
    if step == "b_losses":
        return ask_losses(port, st)
    if step == "b_pre_losses_done":
        st["step"] = b.pop("back", "b_catt")
        return st
    raise RuntimeError(f"battle: unknown step {step}")


# the steps before the dice, at which a side may have lost its last unit (TM-045, TM-053, the trade of TM-079)
BEFORE_DICE = ("b_resp_done", "b_charge_att", "b_charge_def", "b_catt", "b_cdef", "b_roll")


def _no_battle(port, st: dict, empty: list) -> dict:
    """14: "A field battle occurs due to a Move action into a space occupied by an enemy formation":
    a side left without units before the dice does not fight. The other holds the space; the
    leaders left alone go inside their own fortification (13.3) or are captured (13.1)."""
    gv = port.gv()
    b = st["battle"]
    sid = st["to"]
    b["winner"] = "att" if empty == ["def"] or "def" in empty and b.get("relief") else "def"
    b["no_battle"] = True
    one = lambda side: {"dice": [], "n": 0, "hits": 1 if side == b["winner"] else 0}
    b["roll"] = {"att": one("att"), "def": one("def")}
    if len(empty) == 2:                               # both left: nobody captures; the attacker's leaders are displaced (12.5)
        lone = forces(gv, sid, b["att"]["powers"])["leaders"]
        if lone and not st.get("foreign_war"):
            from .assault import displace
            port.save_gv(dict(displace(gv, st["turn"], lone, b["att"]["powers"])[0], tm_engagement=st))
        st["step"] = "b_retreat" if st.get("foreign_war") or st.get("maximilian") else "b_siege"
        return st
    lone = forces(gv, sid, b[empty[0]]["powers"])["leaders"]
    ctrl = E.held_by(gv, st["turn"], sid)
    if lone and empty == ["def"] and not st.get("maximilian") and not st.get("foreign_war") and E.fortified(gv, sid) \
            and any(q == ctrl or E.friendly(gv, q, ctrl) for q in b["def"]["powers"]):
        return _do_retreat(port, st, _lead_def(st), None, [], keep_leaders=set(lone))
    st["step"] = "b_capture"
    return st


def offer_trade(port, st: dict, kind: str, when: str, then: str) -> dict:
    """TM-079 Holy War: the Muslim is asked for the trade of his card before and after the combat;
    without a trade to make, on to the step then. kind: b (field battle) or a (assault)."""
    from . import holy_war as HW
    st["step"] = then
    if HW.MUSLIM in port.players() and HW.offer(dict(port.gv(), tm_engagement=st), st["turn"]):
        st["battle"]["trade_then"] = then
        st["step"], st["waiting"], st["pending"] = kind + "_trade", [HW.MUSLIM], {"ask": "trade", "when": when}
    return st


def trade_answered(st: dict, action: str) -> dict:
    if action != "pass":
        raise E.Refused("Make the trade of Holy War, or go on without it")
    st["step"], st["waiting"], st["pending"] = st["battle"].pop("trade_then"), [], None
    return st


def _roll(port, st: dict) -> dict:
    gv = port.gv()
    b = st["battle"]
    sid = st["to"]
    fa, fd = forces(gv, sid, b["att"]["powers"]), forces(gv, sid, b["def"]["powers"])
    ca, cd = b["cards"]["att"], b["cards"]["def"]
    da = side_dice(fa, "att", False, b["charge"]["att"], ca, cd, st["mover"])
    dd = side_dice(fd, "def", b["strategic"], b["charge"]["def"], cd, ca, st["mover"], bonus=not st.get("foreign_war"))
    surprise = ("att" if "TM-046" in ca and "TM-046" not in cd else "def" if "TM-046" in cd and "TM-046" not in ca else None)
    r = b.get("roll") or {}
    if surprise and not r.get("first"):
        d1 = da if surprise == "att" else dd
        dice = port.roll(max(0, d1["n"]), "TM 14 field battle (Surprise Attack: rolls first)")
        h = hits(dice, d1)
        b["roll"] = {"first": surprise, surprise: {"dice": dice, "hits": h, "n": d1["n"]}, "dice_info": {surprise: d1}, "led": True}
        port.log("tm_battle_surprise", {"id": st["id"], "side": surprise, "dice": dice, "hits": h})
        # TM-051: "If you played 'Surprise Attack' you must play this card and reroll before the opponent rolls"
        st["step"], st["waiting"] = "b_after", surprise_players(port, b)
        st["pending"] = {"cards": ["TM-051"], "first": True}
        return st
    if surprise:
        other = "def" if surprise == "att" else "att"
        d2 = dd if other == "def" else da
        dice = port.roll(max(0, d2["n"]), "TM 14 field battle")
        r[other] = {"dice": dice, "hits": hits(dice, d2), "n": d2["n"]}
        r["applied"] = {other: r[surprise]["hits"]}            # already taken before it rolled
    else:
        a_d = port.roll(max(0, da["n"]), "TM 14 field battle: attacker")
        d_d = port.roll(max(0, dd["n"]), "TM 14 field battle: defender")
        r = {"att": {"dice": a_d, "hits": hits(a_d, da), "n": da["n"]}, "def": {"dice": d_d, "hits": hits(d_d, dd), "n": dd["n"]}}
    r["dice_info"] = dict({"att": da, "def": dd}, **(r.get("dice_info") or {}))
    b["roll"] = r
    port.log("tm_battle_roll", {"id": st["id"], "place": mv.place_name(sid), "attacker": {"dice": r["att"]["dice"], "hits": r["att"]["hits"]},
                                "defender": {"dice": r["def"]["dice"], "hits": r["def"]["hits"]},
                                "cards": {"att": [COMBAT[c] for c in ca], "def": [COMBAT[c] for c in cd]},
                                "charge": b["charge"], "strategic": b["strategic"]})
    st["step"] = "b_after"
    st["waiting"] = [p for p in port.players() if (p == b["att"]["player"] or p in b["def"]["players"])
                     and not (r.get("led") and p in surprise_players(port, b))]
    st["pending"] = {"cards": ["TM-051"]}
    if not st["waiting"]:                             # nobody on the other side to ask
        st["step"], st["pending"] = "b_after_done", None
    return st


def surprise_players(port, b: dict) -> list:
    """The players of the side that rolled first (Surprise Attack)."""
    side = b["roll"]["first"]
    return [p for p in port.players() if (p == b["att"]["player"] if side == "att" else p in b["def"]["players"])]


def missed(dice: list, info: Optional[dict]) -> int:
    """Leadership (TM-051), "all your dice that missed": those not counted as hits, by the 4s that hit
    (14 step 6) and Favorable Terrain. info: side_dice's {src, min}."""
    return len(dice) - hits(dice, info or {"src": 0, "min": 5})


def check_leader(gv, player: str, lid: Optional[str], present: list) -> None:
    """Leadership (TM-051), second option: "one of your participating leaders", not an ally's."""
    owner = E.mover_player(gv, [{"item": {"kind": "leader", "id": lid}}]) if lid in present else None
    if lid not in present or owner and owner != player:
        raise E.Refused("Choose one of your participating leaders")


def _queue_losses(port, st, side: str, n: int, first_cav: bool, then: str, half: bool = True, step: str = "b_losses") -> None:
    """Losses for one side, split between its powers, one power at a time.
    half: the field battle's "at least half regulars or cavalry" (14 step 8);
    the assault has no such rule (15.1 step 8)."""
    gv = port.gv()
    b = st["battle"]
    if b.get("relief"):
        # 14 step 8 (printed): with relief forces neither "at least half regulars or cavalry" nor the split
        # between powers ("the two requirements above"), a card's losses too; the first cavalry loss
        # after a charge stays
        half = False
    powers = b["att"]["powers"] if side == "att" else b["def"]["powers"]
    if st.get("foreign_war") and side == "def" and len(powers) > 1:
        from .foreign_war import alternate_split
        split = alternate_split(gv, st["to"], powers, n)          # 20.9: a Breton, then a Castilian militia
        cav = _first_cavalry(gv, st["to"], {q: [q] for q in powers}, split, port.roll) if first_cav else None
        queue = [{"player": E.player_of(q), "space": st["to"], "powers": [q], "n": k, "first_cav": q == cav, "side": side,
                  "half": half, "split": False} for q, k in split.items() if k > 0]
    else:
        # 9.2 splits the losses between allied players; the powers of one player (an allied
        # minor's units with its ally's, say) are one pool its player chooses from (the
        # staging report of 13 Dec 2026: Venetians and North Africans assaulting Ragusa)
        groups = player_groups(gv, powers)
        # within one player's group, its major powers still split them evenly (14 step 8; 9.2:
        # French and Catalans under Anjou, Castilians and Aragonese under Ferdinand...), checked
        # on the player's choice: not in an assault's attacking formation (15.1 step 8) nor with
        # a relief force (15.2)
        even = half if step == "b_losses" else side == "def"
        want = split_majors(gv, st["to"], groups, n, port.roll) if even and len(groups) > 1 else {}
        split = {g: sum(q.values()) for g, q in want.items()} if want \
            else split_losses(gv, st["to"], list(groups), n, port.roll, groups=groups)
        cav = _first_cavalry(gv, st["to"], groups, split, port.roll) if first_cav else None
        alone = sum(1 for k in split.values() if k > 0) == 1
        queue = [{"player": E.player_of(groups[g][0]) or E.minor_player(gv, groups[g]) or None, "space": st["to"], "powers": groups[g],
                  "n": k, "first_cav": g == cav, "side": side, "half": half,
                  "split": even and loss_quota(gv, st["to"], groups[g], k, g == cav, half and alone, port.roll, want.get(g))}
                 for g, k in split.items() if k > 0]
    if half and len(queue) > 1:
        # "at least half (rounded down)" is of the side's losses, not of each player's (14 step 8)
        first = 1 if any(lo["first_cav"] for lo in queue) else 0
        need = min((sum(lo["n"] for lo in queue) - first) // 2 + first, sum(_most_rc(gv, lo) for lo in queue))
        for lo in queue:
            lo["rc_need"] = need
        queue = _who_gives(gv, queue, need, port)
    st.setdefault("loss_queue", [])
    st["loss_queue"] = queue + st["loss_queue"]
    if not st["loss_queue"]:
        st["step"] = then            # no hits (a Surprise Attack that missed): nothing to take
        return
    st["after_losses"] = then
    st["step"] = step


def _most_rc(gv, lo: dict) -> int:
    """The most regulars and cavalry this player's losses may have."""
    classes = _classes(gv, lo["space"], lo["powers"])
    rc = sum(h for _c, h, k in classes if k in ("reg", "cav"))
    return next((k for k in range(min(lo["n"], rc), 0, -1)
                 if loss_options(gv, lo["space"], lo["powers"], lo["n"], lo["first_cav"], k, lo.get("split", False))), 0)


def _who_gives(gv, queue: list, need: int, port) -> list:
    """The regulars or cavalry the side must give and more than one of its players could: the first asked may leave
    them to the last (_half), so a die says who is asked last (the owner's ruling of 27 Dec 2026, as whose cavalry
    is the first loss); no die when what the others can give already settles it."""
    most = [_most_rc(gv, lo) for lo in queue]
    rest = [lo["n"] - sum(h for _c, h, k in _classes(gv, lo["space"], lo["powers"]) if k not in ("reg", "cav")) for lo in queue]
    # what each gives whatever the others do: what they cannot, his losses beyond his militia, the first cavalry
    least = [min(m, max(0, need - (sum(most) - m), r, int(bool(lo["first_cav"])))) for lo, m, r in zip(queue, most, rest)]
    free = [i for i, lo in enumerate(queue) if most[i] > least[i] and lo["player"] in port.players()]
    if need <= sum(least) or len(free) < 2:
        return queue
    k = free[(port.roll(1, "TM 14 which ally gives the regular or cavalry")[0] - 1) % len(free)]
    return queue[:k] + queue[k + 1:] + [queue[k]]


def _half(gv, st: dict, lo: dict):
    """The half in regulars or cavalry for the losses at hand: on a side of several players, what those still to
    choose could not give (a number). A queue of before: each player's own half, as it was laid down."""
    if lo.get("rc_need") is None:
        return lo.get("half", True)
    rest = [x for x in (st.get("loss_queue") or [])[1:] if x.get("rc_need") is not None and x["side"] == lo["side"]]
    return max(0, lo["rc_need"] - sum(_most_rc(gv, x) for x in rest))


def _casualties(port, st: dict) -> dict:
    """14 steps 7 and 8: the winner, and both sides' losses."""
    gv = port.gv()
    b = st["battle"]
    r = b["roll"]
    ah, dh = r["att"]["hits"], r["def"]["hits"]
    b["winner"] = "att" if ah > dh else "def"
    fa, fd = forces(gv, st["to"], b["att"]["powers"]), forces(gv, st["to"], b["def"]["powers"])
    gone = r.get("gone") or []                        # what the side struck first by a Surprise Attack lost before it rolled
    struck = ("def" if r["first"] == "att" else "att") if gone else None
    to_att = dh - (r.get("applied") or {}).get("att", 0)
    to_def = ah - (r.get("applied") or {}).get("def", 0)
    # both wiped out: the side that rolled more dice keeps one unit (the defender on equal dice)
    keep = None
    if to_att >= fa["total"] and to_def >= fd["total"] and (fa["total"] or struck == "att") and (fd["total"] or struck == "def"):
        keep = "att" if r["att"]["n"] > r["def"]["n"] else "def"
        if not (fa if keep == "att" else fd)["total"]:
            _back_one(port, st, gone, _charged(b, keep))
        elif keep == "att":
            to_att = fa["total"] - 1
        else:
            to_def = fd["total"] - 1
        b["notes"].append("both sides eliminated: the side with more dice keeps one unit")
    port.log("tm_battle_result", {"id": st["id"], "winner": b["winner"], "attacker_hits": ah, "defender_hits": dh,
                                  **({"kept": keep} if keep else {})})
    st["loss_queue"] = []
    if to_def > 0:
        _queue_losses(port, st, "def", to_def, _charged(b, "def"), then="b_capture")
    if to_att > 0:
        _queue_losses(port, st, "att", to_att, _charged(b, "att"), then="b_capture")
    if keep and b["charge"][keep]:
        for lo in st["loss_queue"]:
            if lo["side"] == keep:
                lo["all_cav"] = True                  # "cavalry units that charged may only be chosen if they were the only unit"
    if not st.get("loss_queue"):
        st["step"] = "b_capture"
    return st


def _back_one(port, st: dict, gone: list, charged: bool) -> None:
    """14 step 8: both sides eliminated, and the one that keeps a unit lost its last before it rolled
    (Surprise Attack): one of them comes back, not a cavalry unit that charged unless it had no other."""
    order = ("reg", "mil", "art", "cav") if charged else ("reg", "cav", "mil", "art")
    cls = min((p["cls"] for p in gone), key=lambda c: (order.index(_cls_kind(c)), c))
    gv = add_units(port.gv(), st["to"], cls, 1)
    if gv is not None:
        port.save_gv(dict(gv, tm_engagement=st))


def _captor(gv, st: dict, side: str) -> Optional[str]:
    """Who takes the leaders of this side when they are captured: the enemy's player; None for
    independents, who take no prisoners (14 step 9: the leaders go to the Turn Track)."""
    b = st["battle"]
    if side == "att":
        return _lead_def(st) or E.minor_player(gv, b["def"]["powers"])
    if st.get("maximilian") and set(b["att"]["powers"]) <= set(E.INDEPENDENT_POWERS):
        return None
    return E.captor_of(b["att"]["player"], b["att"]["powers"])


def _capture_eliminated(port, st: dict) -> None:
    """14 step 9: "If one or more leaders are present on a side that is completely eliminated,
    they are captured by the enemy", the side with more hits too."""
    b = st["battle"]
    for side in ("def", "att"):
        gv = port.gv()
        left = forces(gv, st["to"], b[side]["powers"])
        if left["total"] or not left["leaders"] or st.get("foreign_war") and side == "att":
            continue                                  # in a Foreign War the power's leaders stay on the card (20.9 names no captor)
        captor = _captor(gv, st, side)
        port.save_gv(dict(E.capture(gv, left["leaders"], captor), tm_engagement=st))
        port.log("tm_battle_capture", {"id": st["id"], "captor": captor,
                                       "leaders": [de._tm_board_def()["leaders"].get(i, {}).get("name", i) for i in left["leaders"]]})


def _capture(port, st: dict) -> dict:
    gv = port.gv()
    b = st["battle"]
    win = b["winner"]
    lose = "def" if win == "att" else "att"
    left = forces(gv, st["to"], b[lose]["powers"])
    if st.get("maximilian"):
        # 20.7: no captor among independents (French leaders to the Turn Track), no pursuit
        from .maximilian import leaders_off
        leaders_off(port, st, lose)
        st["step"] = "b_retreat"
        return st
    _capture_eliminated(port, st)
    # Cavalry Pursuit (first option): the winner with a cavalry unit left, and something to pursue
    wf = forces(gv, st["to"], b[win]["powers"])
    if st.get("foreign_war") and win != "att":
        st["step"] = "b_retreat"                      # 20.9: the independents have won; nobody plays it for them
    elif wf["cav"] > 0 and left["total"] > 0:
        st["step"] = "b_pursuit"
        st["waiting"] = [b["att"]["player"]] if win == "att" else list(b["def"]["players"])
        st["pending"] = {"cards": ["TM-050"]}
    else:
        st["step"] = "b_retreat"
    return st


def _relief_retreat(port, st: dict) -> dict:
    """15.2 when the relief force lost: with equal hits the player chooses who
    goes inside (at most four inside in all, the units of another power there
    too); with fewer hits those who were inside go back in and the rest retreat
    (14.1). "You are free to distribute the losses as you see fit between the
    besieged and the relief forces": when more than one share-out is possible the
    player says how many of the units left were inside ("split": {class: [least,
    most]}). A relief force wiped out loses its leaders, and one that landed
    from the sea has nowhere to retreat (16.3 step 4)."""
    gv = port.gv()
    b = st["battle"]
    rel = b["relief"]
    sid = st["to"]
    r = b["roll"]
    survivors = [p for p in E.picks_of(gv, sid, st["powers"]) if p.get("cls")]
    if r["att"]["hits"] == r["def"]["hits"]:
        way = {"destinations": []} if st.get("transport") else retreat_choices(gv, st["turn"], sid, st["powers"], True, st["from"])
        from . import sieges as SG
        held_n = sum(p["n"] for p in rel.get("held") or [] if p.get("cls"))
        held_n += forces(gv, sid, [q for q in SG.inside_powers(gv, sid, rel["besiegers"]) if q not in st["powers"]])["total"]
        st["step"], st["waiting"] = "b_retreat_ask", [st["mover"]]
        st["pending"] = {"ask": "retreat", **way, "inside_max": max(0, 4 - held_n),
                         "avail": E.picks_of(gv, sid, st["powers"]), "relief": True, "leaders_in": True}
        return st
    joined = {p["cls"]: p["n"] for p in rel.get("joined") or [] if p.get("cls")}
    # a battle under way since before this was asked has no count of its start: the formation that moved in
    came = {c: n - joined.get(c, 0) for c, n in rel["fought"].items()} if "fought" in rel else E.by_class(st["picks"])
    split = {p["cls"]: [max(0, p["n"] - max(0, came.get(p["cls"], 0))), min(p["n"], joined.get(p["cls"], 0))] for p in survivors}
    split = {c: [min(lo, hi), hi] for c, (lo, hi) in split.items()}
    if any(lo < hi for lo, hi in split.values()) and not st.get("transport"):
        way = retreat_choices(gv, st["turn"], sid, st["powers"], True, st["from"])
        if way["destinations"]:                       # with nowhere to go, those said to be of the relief force are lost too
            st["step"], st["waiting"] = "b_retreat_ask", [st["mover"]]
            st["pending"] = {"ask": "retreat", **way, "inside_max": sum(hi for _lo, hi in split.values()), "avail": survivors,
                             "relief": True, "split": split}
            return st
    return _relief_off(port, st, [{"cls": c, "n": hi} for c, (_lo, hi) in split.items() if hi])


def _relief_off(port, st: dict, back_in: list, dest: Optional[str] = None) -> dict:
    """The relief force beaten with fewer hits: these go back inside and the others retreat (to dest, if named)."""
    gv, sid, rel = port.gv(), st["to"], st["battle"]["relief"]
    left = E.picks_minus([p for p in E.picks_of(gv, sid, st["powers"]) if p.get("cls")], back_in)
    out = sorted({p["cls"].split("|")[0] for p in left})
    dests = [] if st.get("transport") or not out else retreat_spaces(gv, st["turn"], sid, out, True, st["from"])
    # a relief force wiped out: its leaders are captured and there is no retreat (15.2)
    return _do_retreat(port, st, st["mover"], dest if dest in dests else dests[0] if dests else None, back_in,
                       keep_leaders={p["item"]["id"] for p in rel.get("inside") or [] if p.get("item")})


def _retreat(port, st: dict) -> dict:
    if st.get("foreign_war"):
        from .foreign_war import finish             # 20.9: no retreat; the war may be over
        return finish(port, st)
    if st.get("maximilian") and not st["maximilian"].get("french_retreat"):
        from .maximilian import after_battle        # 20.7 step 1: its own outcome
        return after_battle(port, st)
    gv = port.gv()
    b = st["battle"]
    if b.get("relief") and b["winner"] == "def":
        return _relief_retreat(port, st)
    lose = "def" if b["winner"] == "att" else "att"
    lp = b[lose]["powers"]
    left = forces(gv, st["to"], lp)
    if left["total"] == 0 and not left["leaders"]:
        st["step"] = "b_siege"
        return st
    sid = st["to"]
    if lose == "def" and lp and all(q in E.INDEPENDENT_POWERS for q in lp) and not E.fortified(gv, sid):
        # 21.8: independents in an unfortified space never retreat; not eliminated, the attacker retreats
        b["winner"] = "def"
        port.log("tm_battle_independents_hold", {"id": st["id"], "place": mv.place_name(sid)})
        lose, lp = "att", b["att"]["powers"]
        left = forces(gv, sid, lp)
    if lose == "att" and st.get("transport"):
        # 16.3 step 4: a naval transport that loses the field battle in the port: all eliminated, leaders captured
        return _do_retreat(port, st, b["att"]["player"], None, inside=[])
    ctrl = E.held_by(gv, st["turn"], sid)
    can_in = lose == "def" and E.fortified(gv, sid) and any(q == ctrl or E.friendly(gv, q, ctrl) for q in lp)
    dests = retreat_spaces(gv, st["turn"], sid, lp, lose == "att", st["from"])
    player = b["att"]["player"] if lose == "att" else _lead_def(st)
    if not can_in and len(dests) <= 1:
        return _do_retreat(port, st, player, dests[0] if dests else None, inside=[])
    way = retreat_choices(gv, st["turn"], sid, lp, lose == "att", st["from"], sure=() if can_in else E.who_leaves(gv, sid, lp))
    owners = _retreat_owners(port, gv, sid, lp) if can_in else []
    if len(owners) > 1:
        b["retreat"] = {"owners": owners, "destinations": way["destinations"], "to": None, "inside": [], "leaders": [], "in_by": []}
        return _next_owner(port, st)
    st["step"] = "b_retreat_ask"
    st["waiting"] = [player]
    st["pending"] = {"ask": "retreat", **way, "inside_max": 4 if can_in else 0, "leaders_in": can_in,
                     "avail": E.picks_of(gv, sid, lp)}
    return st


def _retreat_owners(port, gv, sid: str, powers) -> List[dict]:
    """14.1: "any number of land units up to four (at the owner's discretion)": the players with
    pieces among the losers, in Impulse Order, and the powers each answers for (a power
    nobody in the game answers for goes with the first)."""
    here = [q for q in powers if E.picks_of(gv, sid, [q])]
    groups = player_groups(gv, here)
    who = sorted((p for p in groups if p in port.players()), key=lambda p: E.IMPULSE.index(p))
    out = [{"player": p, "powers": list(groups[p])} for p in who]
    if out:
        out[0]["powers"] += [q for p, qs in groups.items() if p not in who for q in qs]
    return out


def _next_owner(port, st: dict) -> dict:
    """The next of the owners decides which of their pieces go inside, in what is left of the four
    places; the pieces outside go to one space (14.1), chosen by the first owner who has any there, and
    again if it does not suit all those left outside in the end (the ruling of 27 Dec 2026)."""
    b = st["battle"]
    r = b["retreat"]
    gv = port.gv()
    while r["owners"]:
        o = r["owners"][0]
        room = 4 - sum(p["n"] for p in r["inside"])
        way = retreat_choices(gv, st["turn"], st["to"], o["powers"], False, st["from"], sure=_left_out(gv, st, r))
        if r["to"] and r["to"] in way["destinations"]:
            way = dict(way, destinations=[r["to"]], shut={s: q for s, q in (way.get("shut") or {}).items() if s == r["to"]})
        dests = way["destinations"]
        avail = E.picks_of(gv, st["to"], o["powers"])
        if room or len(dests) > 1 or any(p.get("item") for p in avail):
            st["step"], st["waiting"] = "b_retreat_ask", [o["player"]]
            st["pending"] = {"ask": "retreat", "powers": o["powers"], "inside_max": room, "leaders_in": True, **way, "avail": avail}
            return st
        r["owners"].pop(0)                            # nothing to choose: no place left inside, one space to go
        r["done"] = list(r.get("done") or []) + [o]
        r["to"] = r["to"] or (dests[0] if dests else None)
    out = _left_out(gv, st, r)
    fit = retreat_spaces(gv, st["turn"], st["to"], out, False, st["from"]) if out else []
    if out and r["to"] not in fit:                    # legal for some of them only
        r["to"] = fit[0] if len(fit) == 1 else None
        who = next((o["player"] for o in r.get("done") or [] if set(o["powers"]) & set(out)), None)
        if len(fit) > 1 and who:
            st["step"], st["waiting"] = "b_retreat_ask", [who]
            st["pending"] = {"ask": "retreat", "inside_max": 0, **retreat_choices(gv, st["turn"], st["to"], out, False, st["from"], sure=out),
                             "avail": [], "again": True}
            return st
        r["to"] = r["to"] or (fit[0] if fit else None)
    b.pop("retreat")
    return _do_retreat(port, st, r["in_by"][0] if r["in_by"] else _lead_def(st), r["to"], r["inside"], keep_leaders=set(r["leaders"]))


def _left_out(gv, st: dict, r: dict) -> List[str]:
    """The powers with units outside of the owners who have already chosen (r: battle["retreat"])."""
    gone: Dict[str, int] = {}
    for p in r["inside"]:
        gone[p["cls"]] = gone.get(p["cls"], 0) + p["n"]
    done = [q for o in r.get("done") or [] for q in o["powers"]]
    return sorted({p["cls"].split("|")[0] for p in E.picks_of(gv, st["to"], done) if p.get("cls") and p["n"] > gone.get(p["cls"], 0)})


def _papal_stay_home(gv, dest: str, picks: list) -> bool:
    """21.7: Papal land units in these picks may not go to dest (not a Papal home space),
    unless the Muslim holds the Papacy through Borgia, or Borgia leads them for the
    Papacy's ally."""
    from . import borgia as BG, minors as MN
    if BG.active(gv) or not any((p.get("cls") or "").split("|")[0] == "papacy" for p in picks):
        return False
    sp = de._tm_board_def()["spaces"].get(dest) or {}
    if "papacy" in (sp.get("home"), sp.get("home2")):
        return False
    by = (gv or {}).get("tm_borgia_by")
    return not (any((p.get("item") or {}).get("id") == "borgia" for p in picks) and by and by == MN.papacy_ally(gv))


def _do_retreat(port, st: dict, player: str, dest: Optional[str], inside: list, keep_leaders=None) -> dict:
    gv = port.gv()
    b = st["battle"]
    lose = "def" if b["winner"] == "att" else "att"
    lp = b[lose]["powers"]
    sid = st["to"]
    keep_leaders = {i for i in forces(gv, sid, lp)["leaders"] if i in (keep_leaders or ())}
    relief = bool(b.get("relief")) and lose == "att"
    outside = []
    for p in E.picks_of(gv, sid, lp):
        if p.get("cls"):
            k = p["n"] - sum(x["n"] for x in inside if x.get("cls") == p["cls"])
            if k > 0:
                outside.append({"cls": p["cls"], "n": k})
        elif p["item"]["id"] not in keep_leaders:
            outside.append(p)
    captured, taken = [], []
    papal_lost, extra = 0, []                         # extra: the units lost beyond those that must be (5.3)
    if outside and dest and _papal_stay_home(gv, dest, outside):
        # 21.7: Papal land units forced to retreat out of the Papal home spaces are eliminated
        pap = [p for p in outside if (p.get("cls") or "").split("|")[0] == "papacy"]
        gv, more = E.remove_units(gv, sid, pap)
        extra += more
        papal_lost = sum(int(p.get("n") or 0) for p in pap)
        outside = [p for p in outside if p not in pap]
    left_out = {}
    if outside and dest:                              # a space for some of them only (14.1): the others are lost
        out = [q for q in lp if any((p.get("cls") or "").split("|")[0] == q for p in outside)]
        gv, outside, left_out = E.shut_out(gv, sid, outside, retreat_closed(gv, st["turn"], sid, out, lose == "att", st["from"], dest),
                                           _captor(gv, st, lose))
    guns = E.excess_artillery(outside) if dest else []
    if guns:                                          # 5.3
        gv, more = E.remove_units(gv, sid, guns)
        extra += more
        outside = E.picks_minus(outside, guns + more)
    if outside:
        if dest:
            gv = E.relocate(gv, sid, dest, outside)
            gv, taken = E.take_alone(gv, dest, E.mover_powers(outside), E.captor_of(player, lp))      # 13.1
        else:
            gv, more = E.remove_units(gv, sid, [p for p in outside if p.get("cls")])
            extra += more
            captured = [p["item"]["id"] for p in outside if p.get("item")]
            gv = E.capture(gv, captured, _captor(gv, st, lose))
    there = E.by_class(E.picks_of(gv, sid, lp))       # 5.3: the counters may have taken some of those who went in
    inside = [dict(p, n=min(p["n"], there[p["cls"]])) for p in inside if there.get(p["cls"])]
    # PR 9c: the formation lost a field battle in this impulse (13.1: it does not move again; 13.3: it avoids battle freely)
    from .impulses import mark_lost
    n_out = sum(p.get("n", 0) for p in outside if p.get("cls"))
    n_in = sum(p.get("n", 0) for p in inside if p.get("cls"))
    imp = gv.get("tm_impulse")
    led = lambda ps: [p["item"]["id"] for p in ps if (p.get("item") or {}).get("id")]
    if dest and n_out:
        imp = mark_lost(imp, st["turn"], dest, lp, n_out, led(outside))
    if n_in:
        imp = mark_lost(imp, st["turn"], sid, lp, n_in, led(inside))
    if imp is not None:
        gv = dict(gv, tm_impulse=imp)
    if relief:
        gv = _relief_back(gv, st)                     # the siege goes on or breaks: the recount decides
    elif inside or keep_leaders:
        from . import sieges as SG
        gv = SG.record(gv, sid, b["att"]["player"], b["att"]["powers"], player, lp, st["turn"],
                       E._impulses(port, b["att"]["player"]), since=st["id"])
        me = b["att"]["player"]
        gv = SG.put(gv, sid, me, dict(SG.siege_of(gv, sid, me), pending_check=True))
    port.save_gv(dict(gv, tm_engagement=st))
    kept = list(inside) + [{"item": {"kind": "leader", "id": i}} for i in sorted(keep_leaders)]
    if outside or inside or keep_leaders or guns:     # nobody left (a relief force wiped out): nothing retreats
        port.log("tm_battle_retreat", {"id": st["id"], "player": player, "to": mv.place_name(dest) if dest else None,
                                       "inside": E.describe(gv, sid, kept) if kept else None,
                                       "eliminated": not dest and bool(outside), "captured": captured,
                                       **({"papal_eliminated": papal_lost} if papal_lost else {}), **left_out,
                                       **({"artillery_eliminated": sum(p["n"] for p in guns)} if guns else {}),
                                       **({"extra": E.short_note(extra)} if extra else {})})
    if taken:
        port.log("tm_battle_capture", {"id": st["id"], "captor": E.captor_of(player, lp), "leaders": taken})
    st["step"] = "b_siege"
    st["waiting"], st["pending"] = [], None
    return st


def _siege(port, st: dict) -> dict:
    """14 step 11: a fortified space won by the attacker: a siege, or it leaves (15.3)."""
    if st.get("maximilian"):
        from .maximilian import end                 # 20.7 step 1: the siege broken, the next city
        return end(port, st)
    gv = port.gv()
    b = st["battle"]
    sid = st["to"]
    if b.get("relief"):
        gv = _relief_back(gv, st)
        port.save_gv(dict(gv, tm_engagement=st))
        st["step"], st["waiting"], st["pending"] = "done", [], None
        port.log("tm_engage_end", {"id": st["id"], "result": "relief force: " + ("the siege is broken" if b["winner"] == "att"
                                                                                  else "the relief force is beaten")})
        return st
    from . import sieges as SG
    me = b["att"]["player"]
    mine = SG.siege_of(gv, sid, me)                   # an ally's siege there is not this one's (15)
    if b["winner"] == "att" and E.fortified(gv, sid):
        inside = sum(E.n_units(f["units"]) for q, f in E.land_at(gv, sid).items() if q in b["def"]["powers"])
        outside = forces(gv, sid, b["att"]["powers"])["total"]
        withdrew = mine and (inside > 0 or mine.get("pending_check"))      # army leaders alone too (14.1)
        if withdrew and not outside:                  # the winner lost its last unit: it besieges no more
            port.save_gv(dict(SG.put(gv, sid, me, None), tm_engagement=st))
        elif withdrew and outside > inside:
            gv = SG.put(gv, sid, me, {k: v for k, v in mine.items() if k != "pending_check"})
            port.save_gv(dict(gv, tm_engagement=st))
            port.log("tm_engage_end", {"id": st["id"], "result": "siege", "inside": inside, "outside": outside, "place": mv.place_name(sid)})
        elif withdrew:
            port.save_gv(dict(SG.put(gv, sid, me, None), tm_engagement=st))
            dests = SG.retreat_spaces(port.gv(), st["turn"], sid, b["att"]["powers"])      # 15.3, not 14.1
            st["step"] = "b_break_ask"
            st["waiting"] = [b["att"]["player"]]
            st["pending"] = {"ask": "break", "destinations": dests, **SG.shut_note(port.gv(), st["turn"], sid, b["att"]["powers"], dests)}
            port.log("tm_battle_break", {"id": st["id"], "inside": inside, "outside": outside})
            return st
        elif not mine and outside > inside:
            # 14 step 11: "check to see if the active formation has more units than the losing
            # player has inside the fortifications. If so, this space is now under siege" (an
            # empty fortress too: the audit of 16 Dec 2026 left four Portuguese regulars in
            # Gibraltar, won in the field, with no siege, and the Castilian replacement joined them)
            if SG.besiegeable(gv, st["turn"], sid, E.fighters(st)):
                d_pl, d_pow = (b["def"].get("players") or [None])[0], b["def"].get("powers") or []
                within = SG.inside_powers(gv, sid, SG.outside_powers(SG.sieges(gv).get(sid)) + b["att"]["powers"])
                if within or (E.held_by(gv, st["turn"], sid) or "independent") in E.INDEPENDENT_CONTROL:      # 13.1: the enemy beaten outside may
                    # not be who is besieged: those inside are, or the independents of the key
                    d_pl, d_pow = next((p for p in (E.power_player(gv, q) for q in within) if p), None), within
                gv = SG.record(gv, sid, b["att"]["player"], b["att"]["powers"], d_pl, d_pow, st["turn"],
                               E._impulses(port, b["att"]["player"]), since=st["id"])
                st["step"], st["waiting"], st["pending"] = "done", [], None
                port.save_gv(dict(gv, tm_engagement=st))
                port.log("tm_siege_start", {"place": mv.place_name(sid), "besieger": b["att"]["player"], "inside": inside})
                port.log("tm_engage_end", {"id": st["id"], "result": "siege", "inside": inside, "outside": outside,
                                           "place": mv.place_name(sid)})
                return st
    st["step"], st["waiting"], st["pending"] = "done", [], None
    if b["winner"] == "att" and E.guanches(b["att"]["powers"]):
        port.save_gv(dict(E.guanche_clear(gv, sid), tm_engagement=st))      # 21.8: the control marker goes
    port.log("tm_engage_end", {"id": st["id"], "result": "no battle: a side has no units left" if b.get("no_battle")
                               else f"battle won by the {'attacker' if b['winner'] == 'att' else 'defender'}"})
    return st


# ── answers in the battle ────────────────────────────────────────────────────

def answer(port, st: dict, player: str, action: str, data: dict) -> dict:
    b = st["battle"]
    step, ctx = st["step"], st.get("pending") or {}
    gv = port.gv()
    if step in ("b_resp", "b_after", "b_pursuit", "b_cancel"):
        if action == "pass":
            st["waiting"] = [p for p in st["waiting"] if p != player]
            if not st["waiting"]:
                st = _window_closed(port, st)
            return st
        if action != "card":
            raise E.Refused("Answer pass, or play a card")
        nid = data.get("nid") or (ctx.get("cards") or [None])[0]
        if nid not in (ctx.get("cards") or []):
            raise E.Refused("That card does not answer this")
        if not port.holds(player, nid):
            raise E.Refused("That card is not in your hand")
        if step == "b_cancel" and ctx.get("by") == player:
            raise E.Refused("You cannot cancel your own card")
        if step == "b_resp":
            data = check_resp(port, st, player, nid, data)      # before the card is spent
        if step == "b_after" and nid == "TM-051":
            check_leadership(gv, st, player, data)
        name = port.play_out(player, nid)
        port.log("tm_engage_card", {"id": st["id"], "player": player, "card": name, "window": step, "data": data, **resp_effect(gv, data)})
        return _card_played(port, st, player, nid, data)
    if step in ("b_charge_att", "b_charge_def"):
        if action not in ("charge", "no_charge"):
            raise E.Refused("Charge, or not")
        side = ctx.get("side")
        b["charge"][side] = action == "charge"
        port.log("tm_battle_charge", {"id": st["id"], "player": player, "charge": b["charge"][side]})
        st["step"] = "b_charge_def" if side == "att" else "b_catt"
        st["waiting"], st["pending"] = [], None
        return st
    if step in ("b_catt", "b_cdef"):
        if action == "done":
            st["waiting"], st["pending"] = [], None
            if step == "b_catt":
                st["step"] = "b_cdef"
                b["di"] = 0
            else:
                b["di"] += 1
            return st
        if action != "card":
            raise E.Refused("Play a Combat card, or done")
        nid = data.get("nid")
        if nid not in COMBAT:
            raise E.Refused("Not a Combat card")
        side = ctx["side"]
        if nid == "TM-044" and side != "def":
            raise E.Refused("Fierce Defense is played by the defender")
        if nid == "TM-045" and player == "muslim":
            raise E.Refused("Heavy Cavalry is not playable by the Muslim player")
        if nid in b["cards"][side]:
            raise E.Refused("Already played in this battle")
        if not port.holds(player, nid):
            raise E.Refused("That card is not in your hand")
        name = port.play_out(player, nid)
        port.log("tm_engage_card", {"id": st["id"], "player": player, "card": name, "window": step})
        b["cards"][side].append(nid)
        # a Combat card just played may be cancelled (Ambush, Witchcraft) by any other player
        b["cancel_of"] = {"nid": nid, "side": side, "back": step, "by": player}
        st["step"] = "b_cancel"
        st["waiting"] = [p for p in port.players() if p != player]
        st["pending"] = {"cards": cancel_cards(port), "by": player, "card": COMBAT[nid]}
        return st
    if step == "b_losses":
        lo = st["loss_queue"][0]
        if action != "losses":
            raise E.Refused("Choose the units lost")
        picks = data.get("picks") or []
        why = why_illegal(gv, lo["space"], lo["powers"], lo["n"], lo["first_cav"], picks, _half(gv, st, lo), lo.get("split", False),
                          lo.get("all_cav", False))
        if why:
            raise E.Refused("Not these losses: " + why)
        _take(port, st, lo, picks, auto=False)
        return st
    if step == "b_trade":
        return trade_answered(st, action)
    if step == "b_relief_ask":
        if action != "relief":
            raise E.Refused("Choose which units inside join the battle")
        chosen = data.get("picks")
        chosen = ctx["avail"] if chosen is None else chosen
        if chosen and not E._within(ctx["avail"], chosen):
            raise E.Refused("Those units are not inside")
        return _relief_join(port, st, chosen)
    if step == "b_retreat_ask":
        dest = data.get("to")
        inside = [p for p in data.get("inside") or [] if p.get("cls")]
        if ctx.get("split"):                          # 15.2: how the losses are shared out; unsaid, to the relief force first
            if data.get("inside") is None:
                inside = [{"cls": c, "n": hi} for c, (_lo, hi) in ctx["split"].items() if hi]
            if inside and not E._within([p for p in ctx["avail"] if p.get("cls")], inside):
                raise E.Refused("Those units are not there")
            went = E.by_class(inside)
            for c, (lo, hi) in ctx["split"].items():
                if not lo <= went.get(c, 0) <= hi:
                    raise E.Refused(f"{mv.cls_label(c)}: {lo} to {hi} of those left go back inside, as you share out the losses (15.2)")
            if dest and dest not in ctx["destinations"]:
                raise E.Refused("Not a legal retreat (14.1)")
            return _relief_off(port, st, inside, dest)
        n_in = sum(p.get("n", 0) for p in inside)
        n_all = sum(p["n"] for p in ctx["avail"] if p.get("cls"))
        there = {p["item"]["id"] for p in ctx["avail"] if p.get("item")}
        # 14.1: "any number of army leaders" may go inside; an answer that does not name them
        # (the server's for a garrison nobody plays, a page of before) sends them with the units
        leaders = data.get("leaders")
        leaders = (there if n_in else set()) if leaders is None else set(leaders)
        if leaders - there or leaders and not (ctx["inside_max"] or ctx.get("leaders_in")):
            raise E.Refused("Those leaders cannot go inside")
        left = n_all > n_in or bool(there - leaders)
        r = b.get("retreat")
        if r and ctx.get("again"):                    # the space for all those outside, chosen again
            if dest not in ctx["destinations"]:
                raise E.Refused("Not a legal retreat (14.1)")
            r["to"] = dest
            return _next_owner(port, st)
        # 14.1: a space legal for every power with units left outside; with none, one legal for some of them,
        # and the units of the others are eliminated (the author's answer 4.5 of 27 Dec 2026)
        went = {}
        for p in inside:
            went[p.get("cls")] = went.get(p.get("cls"), 0) + p.get("n", 0)
        out = {p["cls"].split("|")[0] for p in ctx["avail"] if p.get("cls") and p["n"] > went.get(p["cls"], 0)}
        closed = lambda s: sorted(out & set((ctx.get("shut") or {}).get(s) or []))
        fit = [s for s in ctx["destinations"] if not closed(s)]
        some = [s for s in ctx["destinations"] if out - set(closed(s))]
        if ctx["destinations"] and not some and left and out and (not dest or dest in ctx["destinations"]):
            ctx = dict(ctx, destinations=[])          # no space suits any of them: eliminated (14.1), whatever space is named
        elif left and dest in ctx["destinations"] and closed(dest) and (fit or dest not in some):
            if player is not None:
                raise E.Refused(f"{mv.place_name(dest)} is closed to the units of {', '.join(mv.power_name(q) for q in closed(dest))} "
                                f"(14.1): choose another space, or those who go inside")
            dest = (fit or some or [None])[0]
        # 21.1, 21.8: a garrison nobody plays (player None) loses what does not fit inside
        if left and ctx["destinations"] and dest not in ctx["destinations"] and not (player is None and n_in):
            raise E.Refused("Not a legal retreat (14.1)")
        if n_in > ctx["inside_max"]:
            raise E.Refused(f"At most {ctx['inside_max']} units withdraw into the fortification (14.1)")
        avail = [p for p in ctx["avail"] if p.get("cls")]
        if inside and not E._within(avail, inside):
            raise E.Refused("Those units are not there")
        dest = dest if ctx["destinations"] else None
        if r:                                         # one of two owners or more
            r["done"] = list(r.get("done") or []) + [r["owners"].pop(0)]
            r["inside"] += inside
            r["leaders"] += sorted(leaders)
            r["in_by"] += [player] if inside or leaders else []
            kept = r["to"] if r["to"] in ctx["destinations"] else None      # one that suits these units too
            r["to"] = kept or (dest if left else None) or r["to"]
            return _next_owner(port, st)
        return _do_retreat(port, st, player, dest, inside, keep_leaders=leaders)
    if step == "b_break_ask":
        dest = data.get("to")
        b2 = st["battle"]
        if ctx["destinations"] and dest not in ctx["destinations"]:
            raise E.Refused("Not a legal space (15.3)")
        from . import sieges as SG
        to = dest if ctx["destinations"] else None
        gv, how = E.stack_leaves(gv, st["to"], b2["att"]["powers"], to, _captor(gv, st, "att"), b2["att"]["player"],
                                 SG.retreat_closed(gv, st["turn"], st["to"], b2["att"]["powers"], to))
        taken = how.pop("takes", None)
        st["step"], st["waiting"], st["pending"] = "done", [], None
        port.save_gv(dict(gv, tm_engagement=st))
        port.log("tm_engage_end", dict({"id": st["id"], "result": "the siege is broken: the attacker leaves", "to": None}, **how))
        if taken:
            port.log("tm_battle_capture", {"id": st["id"], "captor": b2["att"]["player"], "leaders": taken})
        return st
    raise E.Refused("Nothing to answer at this step")


def _take(port, st, lo, picks, auto: bool) -> None:
    gv, short = E.remove_units(port.gv(), lo["space"], picks)
    port.save_gv(dict(gv, tm_engagement=st))
    port.log("tm_engage_losses", {"id": st["id"], "player": lo["player"], "place": mv.place_name(lo["space"]),
                                  "lost": E.describe(gv, lo["space"], picks), "auto": auto, "extra": E.short_note(short)})
    r = st["battle"].get("roll") or {}
    if st.get("after_losses") == "b_roll" and r.get("first"):
        r["gone"] = list(r.get("gone") or []) + [{"cls": p["cls"], "n": p["n"]} for p in picks if p.get("cls")]
    st["loss_queue"] = st["loss_queue"][1:]
    given = sum(p["n"] for p in picks if p.get("cls") and _cls_kind(p["cls"]) in ("reg", "cav"))
    for x in st["loss_queue"]:
        if lo.get("rc_need") is not None and x.get("rc_need") is not None and x["side"] == lo["side"]:
            x["rc_need"] = max(0, lo["rc_need"] - given)
    st["waiting"], st["pending"] = [], None
    if not st["loss_queue"]:
        st["step"] = st.pop("after_losses", "b_capture")


def ask_losses(port, st: dict) -> dict:
    """The next loss in the queue: at once when there is one way, else ask its player."""
    gv = port.gv()
    if not st.get("loss_queue"):
        st["step"] = st.pop("after_losses", "b_capture")
        return st
    lo = st["loss_queue"][0]
    half = _half(gv, st, lo)
    opts = loss_options(gv, lo["space"], lo["powers"], lo["n"], lo["first_cav"], half, lo.get("split", False),
                        lo.get("all_cav", False))
    if lo["player"] not in port.players():
        ally = E.minor_player(gv, lo["powers"])
        if ally:
            lo["player"] = ally
    if len(opts) <= 1 or lo["player"] not in port.players():      # a minor or independent no player answers for
        _take(port, st, lo, opts[0] if opts else [], auto=True)
        return st
    st["waiting"] = [lo["player"]]
    avail = E.picks_of(gv, lo["space"], lo["powers"])
    st["pending"] = {"ask": "losses", "n": lo["n"], "first_cav": lo["first_cav"], "avail": avail,
                     **E.dear_losses(gv, lo["space"], avail, lo["n"]),
                     "rules": loss_rules(gv, lo["space"], lo["powers"], lo["n"], lo["first_cav"], half,
                                         lo.get("split", False), lo.get("all_cav", False))}
    return st


def _window_closed(port, st: dict) -> dict:
    b = st["battle"]
    step = st["step"]
    st["waiting"], st["pending"] = [], None
    if step == "b_resp":
        st["step"] = "b_resp_done"
    elif step == "b_after":
        st["step"] = "b_after_done"
    elif step == "b_pursuit":
        st["step"] = "b_pursuit_done"
    elif step == "b_cancel":
        c = b.pop("cancel_of", {})
        st["step"] = c.get("back", "b_catt")
        if c.get("nid") == "TM-045":                   # not cancelled: Heavy Cavalry takes effect now
            apply_combat_card_effects(port, st, c["side"], c["nid"], back=st["step"], by=c.get("by"))
    return st


def _card_played(port, st: dict, player: str, nid: str, data: dict) -> dict:
    b = st["battle"]
    step = st["step"]
    gv = port.gv()
    if step == "b_cancel":
        c = b.pop("cancel_of", {})
        if c.get("nid") in b["cards"].get(c.get("side"), []):
            b["cards"][c["side"]].remove(c["nid"])
        port.log("tm_battle_cancel", {"id": st["id"], "player": player, "cancelled": COMBAT.get(c.get("nid"), c.get("nid"))})
        st["step"], st["waiting"], st["pending"] = c.get("back", "b_catt"), [], None
        return st
    if step == "b_resp":
        # Nobles Return Home / Mercenary Militias: the units the player takes off or adds, as stated
        gv = _adjust(gv, data.get("remove") or [], data.get("add") or [])
        _join_side(gv, st, player, data)
        st["waiting"] = W.replied(gv, st, player, nid, port.holds, getattr(port, "has_cards", None))
        port.save_gv(dict(gv, tm_engagement=st))
        if not st["waiting"]:
            st = _window_closed(port, st)
        return st
    if step == "b_after":                              # Leadership
        r = b["roll"]
        side = "att" if player == b["att"]["player"] else "def"
        opt = data.get("option") or "reroll"
        if opt == "reroll":
            misses = missed(r[side]["dice"], (r.get("dice_info") or {}).get(side))
            dice = port.roll(misses, "TM Leadership: the dice that missed again, hitting on 5-6")
            add = sum(1 for x in dice if x >= 5)
            r[side]["hits"] += add
            port.log("tm_battle_leadership", {"id": st["id"], "player": player, "reroll": dice, "added": add})
        else:
            lid = data.get("leader")                  # check_leader, before the card was spent
            br = int((de._tm_board_def()["leaders"].get(lid) or {}).get("battle") or 0)
            r[side]["hits"] += br + 1
            gv = copy.deepcopy(gv)
            gv["tm_markers"] = [m for m in gv.get("tm_markers") or [] if not (m.get("kind") == "leader" and m.get("id") == lid)]
            port.save_gv(dict(gv, tm_engagement=st))
            port.log("tm_battle_leadership", {"id": st["id"], "player": player, "leader": de._tm_board_def()["leaders"].get(lid, {}).get("name", lid),
                                              "added": br + 1, "removed": True})
        st["waiting"] = [p for p in st["waiting"] if p != player]
        if not st["waiting"]:
            st = _window_closed(port, st)
        return st
    if step == "b_pursuit":                            # Cavalry Pursuit, first option
        dice = port.roll(5, "TM Cavalry Pursuit")
        h = sum(1 for x in dice if x >= 5)
        lose = "def" if b["winner"] == "att" else "att"
        port.log("tm_engage_pursuit", {"id": st["id"], "dice": dice, "hits": h, "place": mv.place_name(st["to"])})
        st["waiting"], st["pending"] = [], None
        if h:
            _queue_losses(port, st, lose, h, first_cav=False, then="b_pursuit_done")
        else:
            st["step"] = "b_pursuit_done"
        return st
    return st


def apply_combat_card_effects(port, st: dict, side: str, nid: str, back: str, by: Optional[str] = None) -> None:
    """Heavy Cavalry: before the battle the opponent removes 1 unit "(of their choice)" for each
    cavalry unit of the player of the card (by), 2 for each French one of the French player's
    (an allied minor's units are its major power's, 9.2)."""
    gv = port.gv()
    b = st["battle"]
    if nid != "TM-045":
        return
    player = by or (b["att"]["player"] if side == "att" else _lead_def(st))
    n = 0
    for q in b[side]["powers"]:
        if (E.power_player(gv, q) or player) == player:
            n += forces(gv, st["to"], [q])["cav"] * (2 if player == "france" and E.major_of(gv, q) == "france" else 1)
    if n:
        other = "def" if side == "att" else "att"
        b["back"] = back
        port.log("tm_battle_heavy_cavalry", {"id": st["id"], "player": player, "units": n})
        # not hits: 14 step 8 does not say which of them go
        _queue_losses(port, st, other, n, first_cav=False, then="b_pre_losses_done", half=False)


def check_leadership(gv: dict, st: dict, player: str, data: dict) -> None:
    """Leadership's second option names one of his side's leaders, seen before the card is spent."""
    b = st["battle"]
    if (data.get("option") or "reroll") == "reroll":
        return
    if player == b["att"]["player"]:
        from . import assault as A
        f = A.counts(gv, st["to"], st["picks"], b["att"]["powers"]) if st["step"].startswith("a_") else forces(gv, st["to"], b["att"]["powers"])
    else:
        f = forces(gv, st["to"], b["def"]["powers"])
    check_leader(gv, player, data.get("leader"), f["leaders"])


def _stack_of(gv: dict, sid: str, power: str) -> List[str]:
    """The powers whose units make one stack with this power's in a space: the friendly ones there."""
    return sorted(q for q in E.land_at(gv, sid) if q == power or E.friendly(gv, q, power))


def check_resp(port, st: dict, player: str, nid: str, data: dict) -> dict:
    """Nobles Return Home (TM-053) and Mercenary Militias (TM-061) in a battle's or an
    assault's window, checked against their texts before the card is spent (the owner,
    22 Dec 2026: they used to be applied as stated). Returns data with remove/add
    normalised.
      TM-053: "Remove half (rounding up) of the militias from one stack of your choice and
        up to two militia units from another stack of your choice": militia only, the
        first stack's half rounded up, at most two from a stack in another space; nothing added.
      TM-061, first option: "Add 4 of your power's militias to a single space ... under your
        control or it must contain a stack of your units that are not under siege" (as many
        as the pool still has); any player.
      TM-061, second option: "Up to five of your opponent's militias in the current field
        battle switch sides": a field battle only, a player of one of its sides, militia of
        the other side's powers in the battle space, the same number of his own added there."""
    import math
    from . import events as EV
    gv = port.gv()
    remove = [dict(r, n=int(r.get("n") or 0)) for r in (data.get("remove") or []) if int(r.get("n") or 0) > 0]
    add = [dict(a, n=int(a.get("n") or 0)) for a in (data.get("add") or []) if int(a.get("n") or 0) > 0]
    militia = lambda sid, cls: sum(int(m.get("v") or 0) for m in E._ms(gv)
                                   if m.get("kind") == "unit" and m.get("space") == sid and sp._cls(m) == cls)
    if nid == "TM-053":
        if add:
            raise E.Refused("Nobles Return Home only sends militia home: it adds none")
        if not remove:
            raise E.Refused("Nobles Return Home: one stack, and up to two militia from another")
        stacks: list = []                              # [(space, powers), units taken], the first stack first
        for r in remove:
            if not str(r.get("cls") or "").endswith("|M"):
                raise E.Refused("Nobles Return Home removes only militia")
            if r["n"] > militia(r.get("space"), r["cls"]):
                raise E.Refused(f"Nobles Return Home: not that many militia in {mv.place_name(r.get('space'))}")
            key = (r.get("space"), _stack_of(gv, r.get("space"), r["cls"].split("|")[0]))
            row = next((s for s in stacks if s[0] == key), None)
            if row is None:
                stacks.append([key, r["n"]])
            else:
                row[1] += r["n"]
        if len(stacks) > 2:
            raise E.Refused("Nobles Return Home: one stack, and up to two militia from another")
        if len(stacks) == 2 and stacks[0][0][0] == stacks[1][0][0]:
            raise E.Refused("Nobles Return Home: the second stack must be in another space")
        (sid, powers), n = stacks[0]
        want = math.ceil(sum(militia(sid, f"{q}|inf|M") for q in powers) / 2)
        if n != want:
            raise E.Refused(f"Nobles Return Home: {want} militia from {mv.place_name(sid)} (half of the stack's, rounded up)")
        if len(stacks) == 2 and stacks[1][1] > 2:
            raise E.Refused(f"Nobles Return Home: up to two militia from {mv.place_name(stacks[1][0][0])} (the second stack)")
        return dict(data, remove=remove, add=[])
    if nid != "TM-061":
        return data
    option = data.get("option") or ("switch" if remove else "add")
    if option == "add":
        if remove or len(add) != 1:
            raise E.Refused("Mercenary Militias, first option: add 4 of your militia to a single space")
        a, room = add[0], 4
        from . import foreign_war as FW
        if FW.is_war(a.get("space")):                 # 20.9: "cards that affect a field battle"
            room = FW.room(gv, a["space"], player, a.get("power"))
            if room < 1:
                raise E.Refused("Mercenary Militias: no more militia of that power fit on the Foreign War card (20.9)")
        elif (a.get("space"), a.get("power")) not in EV._merc_spaces(gv, port.turn(), player):
            raise E.Refused("Mercenary Militias: the space must be under your control and free of enemy units, or hold your units "
                            "not under siege, and the militia of one of your powers")
        cls = f"{a['power']}|inf|M"
        t = militia(a["space"], cls)
        n = next((k for k in (4, 3, 2, 1) if k <= room and sp._remake(E._ms(gv), cls, [(a["space"], t + k)]) is not None), 0)
        if not n:
            raise E.Refused("The pool has no militia counters left for that")
        return dict(data, option="add", remove=[], add=[dict(a, n=n)])
    if option != "switch":
        raise E.Refused("Mercenary Militias: add 4 militia, or switch an opponent's militia")
    b = st.get("battle") or {}
    if st.get("step") != "b_resp":
        raise E.Refused("Mercenary Militias, second option: only in a field battle")
    side = "att" if player == (b.get("att") or {}).get("player") else ("def" if player in ((b.get("def") or {}).get("players") or []) else None)
    if side is None:
        raise E.Refused("Mercenary Militias, second option: only a player in this battle switches his opponent's militia")
    other = "def" if side == "att" else "att"
    where = st.get("to")
    total = sum(r["n"] for r in remove)
    if not remove or total > 5:
        raise E.Refused("Mercenary Militias: up to five of your opponent's militia switch sides")
    for r in remove:
        q = str(r.get("cls") or "").split("|")[0]
        if r.get("space") != where or not str(r.get("cls") or "").endswith("|M") or q not in (b[other].get("powers") or []):
            raise E.Refused("Mercenary Militias: only your opponent's militia in this battle switch sides")
        if r["n"] > militia(where, r["cls"]):
            raise E.Refused("Mercenary Militias: your opponent has not that many militia here")
    # there are no Ottoman militia: Ottomans alone on his side serve North Africa (20.2), whose militia they win over
    mine = {q for q in b[side].get("powers") or [] if E.player_of(q) == player}
    mine = set(b[side].get("powers") or []) | ({"north_africa"} if mine == {"ottoman"} else set())
    if len(add) != 1 or add[0].get("space") != where or add[0].get("power") not in mine or add[0]["n"] != total:
        raise E.Refused(f"Mercenary Militias: add {total} militia of your power in the battle, as many as switched")
    from . import foreign_war as FW
    # 20.9: "a major power may never exceed the indicated limit of units on a Foreign War card", read as holding for
    # those that change sides too (a question to the author is open: this condition alone decides it)
    if FW.is_war(where) and total > FW.room(gv, where, player, add[0]["power"]):
        raise E.Refused(f"Mercenary Militias: only {FW.room(gv, where, player, add[0]['power'])} more units of that power fit on the Foreign War card (20.9)")
    return dict(data, option="switch", remove=remove, add=add)


def switch_dear(gv: dict, st: dict, player: str) -> list:
    """For the form of Mercenary Militias' second option: the choices of the opponent's militia that cost him
    more units than those won over, the counters unable to show the rest (5.3; as dear_losses)."""
    b = st.get("battle") or {}
    other = "def" if player == (b.get("att") or {}).get("player") else "att"
    foes = [p for p in E.picks_of(gv, st["to"], (b.get(other) or {}).get("powers") or []) if str(p.get("cls") or "").endswith("|M")]
    return [x for k in range(1, 6) for x in E.dear_losses(gv, st["to"], foes, k).get("dear") or [] if sum(x["lost"].values()) == k]


def _by_space(remove: list) -> Dict[str, list]:
    """The militia a response card takes off, together in each space (5.3)."""
    out: Dict[str, list] = {}
    for r in remove:
        out.setdefault(r["space"], []).append({"cls": r["cls"], "n": int(r["n"])})
    return out


def resp_effect(gv, data: dict) -> dict:
    """What Nobles Return Home or Mercenary Militias does, for the journal: the units lost beyond those
    for want of counters (5.3) too. {effect: text}, or nothing for another card."""
    what = "won over" if data.get("option") == "switch" else "sent home"
    out = []
    for sid, picks in _by_space(data.get("remove") or []).items():
        extra = E.extra_losses(gv, sid, picks)
        out += [f"{p['n']} {mv.cls_label(p['cls'])} in {mv.place_name(sid)} {what}" for p in picks] + E.extra_lines(sid, extra)
    out += [f"{a['n']} {mv.cls_label(a['power'] + '|inf|M')} added in {mv.place_name(a['space'])}" for a in data.get("add") or []]
    return {"effect": "; ".join(out)} if out else {}


def _adjust(gv, remove: list, add: list) -> dict:
    """Units taken off or added by a response card, as the player states them:
    remove [{space, cls, n}], add [{space, power, n}] (militia)."""
    for sid, picks in _by_space(remove).items():
        gv, _extra = E.remove_units(gv, sid, picks)   # resp_effect tells of them
    for a in add:
        gv = add_units(gv, a["space"], f"{a['power']}|inf|M", int(a["n"]))
        if gv is None:
            raise E.Refused("The pool has no militia counters left for that")
    return gv


def add_units(gv: dict, sid: str, cls: str, n: int) -> Optional[dict]:
    """n more units of a class in a space, or None if the pool has not the counters."""
    ms = E._ms(gv)
    t = sum(int(m.get("v") or 0) for m in ms if m.get("kind") == "unit" and m.get("space") == sid and sp._cls(m) == cls)
    nxt = sp._remake(ms, cls, [(sid, t + n)])
    return None if nxt is None else dict(gv, tm_markers=nxt)

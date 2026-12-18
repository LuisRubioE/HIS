"""Castles of Sand: the game's own dice, and battles with secret tactics.

The dice are the TTS module's (07 Dice), face by face:
  combat     d10: sword, skull, blank, blank, V, G, G, H, P, M
             (a committed unit routs on its strength or less: G < M < P < H;
             veterans shatter on V, heavy and professional units on a sword;
             non-veterans rout on a skull)
  advantage  d10 ("Siege Dice Dark"): E x2, E+W x2, shield x3, sword+shield x2,
             shield+shield x1 (a shield cancels a rout, a sword inflicts one)
  move-*     d20 per terrain, the Movement Event Key's symbols, the rest blank
  pip        d6: three blank, two 1, one 2; a 2 explodes (roll again, add)
  d10        0 to 9
  2d6        the relations check

Battles (Guidebook, Prepare Engagement; Battle Board v20250405): up to three
engagements; in each, every player with a stack secretly picks a tactic and
commits units, and all are revealed together. Only the Skirmish's one unit is
enforced; the board's other restrictions are listed beside the reveal.
Pair Off (Guidebook 11.2): the attacker pairs off the opposing stacks 1:1
before 2:1, and all at 2:1 before 3:1; each pair fights on its own, so the
damage is worked out pair by pair (cos_battle.pairs).
Public: game_variables.cos_battle. Secret until the reveal:
game_variables.cos_secret.tactics = {power: {tactic, units, noble, note}}.
"""
from collections import Counter
from typing import Callable, Dict, List, Optional, Tuple

from . import setup as COS

COMBAT = ["sword", "skull", "blank", "blank", "V", "G", "G", "H", "P", "M"]
ADVANTAGE = ["E", "E", "E+W", "E+W", "shield", "shield", "shield", "sword+shield", "sword+shield", "shield+shield"]


def _d20(**faces: int) -> List[str]:
    out = [f for f, n in faces.items() for _ in range(n)]
    return out + ["blank"] * (20 - len(out))


MOVE = {
    "desert": _d20(skull=1, sword=1, sad=1, lost=1, box=3),
    "plains": _d20(skull=2, sword=1, sad=1, lost=1, box=2),
    "mountains": _d20(skull=2, sword=1, sad=1, lost=2, box=3),
    "water": _d20(skull=2, sword=1, **{"sword (on a coast)": 1}, sad=1, lost=2, **{"lost (at sea)": 1}, box=3),
}
PIP = ["blank", "blank", "blank", "1", "1", "2"]
KINDS = ["combat", "advantage", "move-desert", "move-plains", "move-mountains", "move-water", "pip", "d10", "2d6"]
KIND_LABEL = {"combat": "combat", "advantage": "advantage", "move-desert": "move event (desert)",
              "move-plains": "move event (plains)", "move-mountains": "move event (mountains)",
              "move-water": "move event (water)", "pip": "pip", "d10": "d10", "2d6": "2d6"}
FACE_LABEL = {"sad": "sad face", "lost": "??", "lost (at sea)": "?? (at sea)", "box": "box"}


def roll(kind: str, n: int, dice: Callable[[int, int], List[int]]) -> dict:
    """Roll ``n`` dice of a kind; ``dice(count, sides)`` is the game's RNG."""
    if kind not in KINDS:
        raise ValueError("Unknown dice: " + kind)
    if not isinstance(n, int) or not 1 <= n <= (1 if kind == "2d6" else 40):
        raise ValueError("Roll 1 to 40 dice" if kind != "2d6" else "2d6 is one roll")
    if kind == "2d6":
        a, b = dice(2, 6)
        return {"kind": kind, "faces": [str(a), str(b)], "total": a + b}
    if kind == "d10":
        faces = [str(v - 1) for v in dice(n, 10)]
        return {"kind": kind, "faces": faces, "total": sum(int(f) for f in faces)}
    if kind == "pip":
        faces, total = [], 0
        for _ in range(n):
            chain = []
            while True:
                f = PIP[dice(1, 6)[0] - 1]
                chain.append(f)
                if f != "2" or len(chain) >= 10:
                    break
            faces.append("+".join(chain))
            total += sum(int(x) for x in chain if x != "blank")
        return {"kind": kind, "faces": faces, "total": total}
    table = COMBAT if kind == "combat" else ADVANTAGE if kind == "advantage" else MOVE[kind.split("-", 1)[1]]
    faces = [table[v - 1] for v in dice(n, len(table))]
    out = {"kind": kind, "faces": [FACE_LABEL.get(f, f) for f in faces], "count": dict(Counter(FACE_LABEL.get(f, f) for f in faces))}
    if kind == "advantage":
        out["swords"] = sum(f.count("sword") for f in faces)
        out["shields"] = sum(f.count("shield") for f in faces)
        out["engineer"] = sum(1 for f in faces if f.startswith("E"))
    return out


def describe(r: dict) -> str:
    faces = ", ".join(r["faces"])
    if r["kind"] in ("2d6", "d10", "pip"):
        return f"{faces} = {r['total']}"
    if r["kind"] == "advantage":
        return f"{faces} ({r['swords']} sword, {r['shields']} shield, {r['engineer']} E)"
    return faces


# ── battles ─────────────────────────────────────────────────────────────────
# Turkic culture (Daniel Hartsig, 4 Dec 2026): the Seljuks of Rum and the Artoquids
# among the majors; Danishmends, Cumans and Mengucheks among the others.
TURKIC_MAJORS = ("seljuk", "artoquids")
TACTICS = {
    "F": "Feint", "S": "Skirmish", "VS": "Vanguard Strike", "FD": "Full Deployment", "FR": "Fighting Retreat",
}
TACTIC_TEXT = {
    "F": "Commit 1/3 of units (round up). Only a Turkic power leading the stack; not after a FD or if "
         "either side is inside fortifications. Each mounted missile cavalry unit is buffed and grants 1 advantage die.",
    "S": "Commit 1 unit. Not usable after any other tactic or if either side is inside fortifications. "
         "The committed unit is buffed.",
    "VS": "Commit 1/3 of units (round up). Inside fortifications: no advantage dice from fortifications. Committed cavalry "
          "may fight mounted; each committed mounted heavy cavalry grants 1 advantage die. Committed units buffed in the "
          "1st engagement vs. FD, FR or a foraging stack.",
    "FD": "Commit 2/3 (round up) or more of units. Not usable in the 1st engagement when foraging. Each committed "
          "mounted heavy cavalry grants 1 advantage die. Committed units debuffed in the 1st engagement vs. VS, F and FR. "
          "Must be followed on both sides by FD or FR.",
    "FR": "Commit 1/3 of units (round up). No use inside fortifications. If the opponent is inside fortifications, or "
          "in the 1st engagement vs. FD: stop and win the engagement. Each mounted missile cavalry unit is buffed "
          "and grants 1 advantage die. Retreat on a win, break on a loss.",
}
MAX_ENGAGEMENTS = 3


def _label(f: Optional[str]) -> str:
    from .relations import LABELS as REL_LABELS
    return COS.LABELS.get(f) or REL_LABELS.get(f) or f or "?"


def fielders() -> List[str]:
    """Who may have a stack in a battle: the majors, the minors and the intervening
    powers that field units (Daniel Hartsig, 18 Dec 2026: "probably all factions
    should be listed as attacker or defender")."""
    from .relations import MINORS
    return list(COS.ORDER) + list(MINORS) + ["nizari", "hospitaliers", "templars", "genoa", "pisa", "venice",
                                             "abbasid", "fatimid_caliph", "pontiff"]


def manager_of(b: dict, f: str) -> str:
    """The player's power that picks for a stack: its own, or the major that
    manages a power without a player (cos_battle.managers)."""
    return (b.get("managers") or {}).get(f) or f


def open_battle(gv: dict, where: str, attackers: List[str], defenders: List[str], fortified: bool,
                managers: Optional[Dict[str, str]] = None, seated: Optional[List[str]] = None,
                opener: Optional[str] = None) -> List[str]:
    """Open a battle. A power with no player (a minor, an order, an Italian city, or
    a major nobody plays) is managed by a player's power: the one named in
    ``managers``, else the first seated major on its side, else the opener."""
    if (gv.get("cos_battle") or {}).get("open"):
        raise ValueError("A battle is already being fought: end it first")
    where = (where or "").strip()[:80]
    if not where:
        raise ValueError("Say where the battle is")
    ok = set(fielders())
    a = [f for f in dict.fromkeys(attackers or []) if f in ok]
    d = [f for f in dict.fromkeys(defenders or []) if f in ok and f not in a]
    if not a or not d:
        raise ValueError("A battle needs a power on each side")
    seated = list(seated if seated is not None else COS.ORDER)
    mg = {}
    for side in (a, d):
        own = next((f for f in side if f in seated), None)
        for f in side:
            if f in seated:
                continue
            want = (managers or {}).get(f)
            m = want if want in seated else own or (opener if opener in seated else None)
            if m:
                mg[f] = m
    seq = int((gv.get("cos_battle") or {}).get("seq") or 0) + 1
    gv["cos_battle"] = {"open": True, "seq": seq, "where": where, "attackers": a, "defenders": d,
                        "fortified": bool(fortified), "engagement": 1, "picks_in": [], "history": [],
                        "pairs": auto_pairs(a, d), "managers": mg, "boxes": {}}
    gv.setdefault("cos_secret", {}).setdefault("bids", {})
    gv["cos_secret"].setdefault("main", {})
    gv["cos_secret"]["tactics"] = {}
    managed = "; ".join(f"{_label(f)} managed by {_label(m)}" for f, m in mg.items())
    return [f"Battle at {where}: {', '.join(map(_label, a))} attack {', '.join(map(_label, d))}"
            + (" (inside fortifications)" if fortified else "") + (f" ({managed})" if managed else "")]


BOXES = ("reserve", "routed", "pursuing")


def set_boxes(gv: dict, power: str, counts: dict, note: str = "") -> List[str]:
    """The Battle Board's other boxes for a power's stack: how many units are in
    reserve, routed and pursuing (Daniel Hartsig, 18 Dec 2026). Public, as on
    the table; the player keeps them up to date."""
    b = _battle(gv)
    if power not in b["attackers"] + b["defenders"]:
        raise ValueError(f"{_label(power)} has no stack in this battle")
    row = {}
    for k in BOXES:
        v = (counts or {}).get(k, 0)
        if not isinstance(v, int) or not 0 <= v <= 99:
            raise ValueError(f"{k.capitalize()}: 0 to 99 units")
        row[k] = v
    row["note"] = (note or "").strip()[:120]
    b["boxes"] = {**(b.get("boxes") or {}), power: row}
    return [f"{_label(power)} at {b['where']}: " + ", ".join(f"{row[k]} {k}" for k in BOXES)
            + (f" ({row['note']})" if row["note"] else "")]


def auto_pairs(attackers: List[str], defenders: List[str]) -> List[dict]:
    """The default Pair Off: the larger side's stacks, in order, dealt round the
    smaller side's (1:1 for all before any 2:1, all 2:1 before any 3:1)."""
    few, many = (defenders, attackers) if len(attackers) >= len(defenders) else (attackers, defenders)
    groups = [[f] for f in few]
    for i, f in enumerate(many):
        groups[i % len(few)].append(f)
    if few is defenders:
        return [{"attackers": g[1:], "defenders": g[:1]} for g in groups]
    return [{"attackers": g[:1], "defenders": g[1:]} for g in groups]


def pairs_of(b: dict) -> List[dict]:
    """The battle's pairs (a battle opened before Pair Off: the default)."""
    return b.get("pairs") or auto_pairs(b["attackers"], b["defenders"])


def _pair_text(p: dict) -> str:
    return f"{' + '.join(map(_label, p['attackers']))} against {' + '.join(map(_label, p['defenders']))}"


def set_pairs(gv: dict, faction: str, pairs) -> List[str]:
    """Pair Off (Guidebook 11.2), by the attacker before the tactics are
    picked: every stack in one pair, one stack facing one, two or three; as
    many pairs as the smaller side has stacks, and no pair larger by more
    than one stack than another."""
    b = _battle(gv)
    if faction not in b["attackers"]:
        raise ValueError("The attacker pairs off the stacks")
    if b["picks_in"] or (b.get("revealed") or {}).get("engagement") == b["engagement"]:
        raise ValueError("Pair off before any tactic is picked in this engagement")
    if not isinstance(pairs, list) or not pairs:
        raise ValueError("List the pairs")
    out, seen = [], []
    for p in pairs:
        p = p if isinstance(p, dict) else {}
        a = [f for f in p.get("attackers") or [] if isinstance(f, str)]
        d = [f for f in p.get("defenders") or [] if isinstance(f, str)]
        if any(f not in b["attackers"] for f in a) or any(f not in b["defenders"] for f in d):
            raise ValueError("A pair has a power that is not on that side of this battle")
        if not a or not d or min(len(a), len(d)) != 1:
            raise ValueError("Each pair is one stack against one or more")
        out.append({"attackers": a, "defenders": d})
        seen += a + d
    everyone = b["attackers"] + b["defenders"]
    if sorted(seen) != sorted(everyone):
        raise ValueError("Every stack is in exactly one pair")
    if len(out) != min(len(b["attackers"]), len(b["defenders"])):
        raise ValueError("Pair off 1:1 before going to 2:1")
    sizes = [max(len(p["attackers"]), len(p["defenders"])) for p in out]
    if max(sizes) - min(sizes) > 1:
        raise ValueError("Pair off all at 2:1 before going to 3:1")
    b["pairs"] = out
    return [f"{_label(faction)} pairs off at {b['where']}: " + "; ".join(map(_pair_text, out))]


def _battle(gv: dict) -> dict:
    b = gv.get("cos_battle") or {}
    if not b.get("open"):
        raise ValueError("No battle is being fought")
    return b


STRENGTH = ["G", "M", "P", "H"]           # Garrison < Militia < Professional < Heavy
CAVALRY = ("", "missile", "heavy")          # mounted cavalry, for the tactics that use it
SHIELDS = ("shatters", "routs")             # what a side's shields cancel first


def _detail(rows) -> List[dict]:
    """The committed units, one row per kind: {n, s, vet, cav, buff}."""
    if not isinstance(rows, list) or not 1 <= len(rows) <= 12:
        raise ValueError("List the committed units: 1 to 12 rows")
    out = []
    for r in rows:
        r = r or {}
        n, st, buff = r.get("n"), r.get("s"), r.get("buff", 0)
        cav = r.get("cav") or ""
        if not isinstance(n, int) or not 1 <= n <= 99:
            raise ValueError("Each row is 1 or more units")
        if st not in STRENGTH:
            raise ValueError("A unit's strength is G, M, P or H")
        if cav not in CAVALRY:
            raise ValueError("Cavalry is missile or heavy (mounted), or none")
        if not isinstance(buff, int) or not -3 <= buff <= 3:
            raise ValueError("Buffs and debuffs: -3 to +3")
        out.append({"n": n, "s": st, "vet": bool(r.get("vet")), "cav": cav, "buff": buff})
    return out


def pick(gv: dict, faction: str, tactic: str, units: int, noble: str, note: str, seated: List[str],
         detail: Optional[list] = None, adv: int = 0, gift: int = 0, shields: str = "shatters",
         foraging: bool = False) -> Tuple[List[str], Optional[dict]]:
    """A secret pick for this engagement; it may be changed until the last is in.
    When every side's player has picked, all are revealed together. With the
    committed units listed (detail) and the advantage dice, the engagement can
    be rolled by the server once it is revealed (resolve)."""
    b = _battle(gv)
    sides = b["attackers"] + b["defenders"]
    if faction not in sides:
        raise ValueError(f"{_label(faction)} has no stack in this battle")
    if tactic not in TACTICS:
        raise ValueError("The tactics are " + ", ".join(f"{k} ({v})" for k, v in TACTICS.items()))
    rows = _detail(detail) if detail else None
    if rows:
        units = sum(r["n"] for r in rows)
    if not isinstance(units, int) or units < 1 or units > 99:
        raise ValueError("Commit 1 or more units")
    if tactic == "S" and units != 1:
        raise ValueError("A Skirmish commits exactly 1 unit")
    for k, v in (("Advantage dice", adv), ("Dice granted to the opponent", gift)):
        if not isinstance(v, int) or not 0 <= v <= 40:
            raise ValueError(f"{k}: 0 to 40")
    if shields not in SHIELDS:
        raise ValueError("Shields cancel shatters or routs first")
    sec = gv.setdefault("cos_secret", {}).setdefault("tactics", {})
    sec[faction] = {"tactic": tactic, "units": units, "noble": (noble or "").strip()[:80], "note": (note or "").strip()[:200]}
    if rows:
        sec[faction].update(detail=rows, adv=adv, gift=gift, shields=shields, foraging=bool(foraging))
    if faction not in b["picks_in"]:
        b["picks_in"] = b["picks_in"] + [faction]
    if not all(f in sec for f in sides if manager_of(b, f) in seated):
        return [f"{_label(faction)} has chosen a tactic"], None
    picks = {f: sec[f] for f in sides if f in sec}
    warnings = _warnings(b, picks)
    rec = {"engagement": b["engagement"], "picks": picks, "warnings": warnings, "pairs": pairs_of(b)}
    b["history"] = b["history"] + [rec]
    b["revealed"] = rec
    gv["cos_secret"]["tactics"] = {}
    lines = [f"{_label(faction)} has chosen a tactic",
             f"Engagement {b['engagement']} at {b['where']}: " + "; ".join(
                 f"{_label(f)} {TACTICS[p['tactic']]} with {p['units']} unit(s)" + (f", {p['noble']}" if p["noble"] else "")
                 for f, p in picks.items())]
    return lines, rec


def _warnings(b: dict, picks: Dict[str, dict]) -> List[str]:
    """The Battle Board's restrictions this reveal breaks, for the players to settle."""
    out = []
    prev = b["history"][-1]["picks"] if b["history"] else {}
    prev_fd = any(p["tactic"] == "FD" for p in prev.values())
    for f, p in picks.items():
        t, name = p["tactic"], _label(f)
        if t in ("F", "S") and b["fortified"]:
            out.append(f"{name}: {TACTICS[t]} cannot be used when a side is inside fortifications")
        if t == "FR" and b["fortified"] and f in b["defenders"]:
            out.append(f"{name}: Fighting Retreat is of no use inside fortifications")
        if t == "F" and prev_fd:
            out.append(f"{name}: no Feint after a Full Deployment")
        if t == "S" and b["engagement"] > 1 and any(q["tactic"] != "S" for q in prev.values()):
            out.append(f"{name}: no Skirmish after any other tactic")
        if prev_fd and t not in ("FD", "FR"):
            out.append(f"{name}: after a Full Deployment both sides must use FD or FR")
        if t == "F" and f not in TURKIC_MAJORS:
            # Daniel Hartsig, 4 Dec 2026: "All Turkic powers can utilize Feint if they lead a stack"
            out.append(f"{name}: Feint only when a Turkic power leads the stack (Seljuks of Rum, Artoquids, "
                       "Danishmends, Cumans, Mengucheks): check who leads it")
    return out


def _side_of(b: dict, f: str) -> str:
    return "attackers" if f in b["attackers"] else "defenders"


def _tactic_effects(b: dict, f: str, p: dict, picks: Dict[str, dict]) -> Tuple[int, List[str]]:
    """The Battle Board's buff (+1) or debuff (-1) on all of a power's committed
    units, from its tactic against the other side's (``picks``: its pair's)."""
    t, eng = p["tactic"], b["engagement"]
    opp = [q for g, q in picks.items() if _side_of(b, g) != _side_of(b, f)]
    opp_t = {q["tactic"] for q in opp}
    if t == "S":
        return 1, ["Skirmish: the unit is buffed"]
    if t == "VS" and eng == 1 and (opp_t & {"FD", "FR"} or any(q.get("foraging") for q in opp)):
        return 1, ["Vanguard Strike in the 1st engagement against FD, FR or a foraging stack: buffed"]
    if t == "FD" and eng == 1 and opp_t & {"VS", "F", "FR"}:
        return -1, ["Full Deployment in the 1st engagement against VS, F or FR: debuffed"]
    return 0, []


def _retreat_wins(b: dict, picks: Dict[str, dict]) -> Optional[str]:
    """Fighting Retreat stops and wins the engagement if the opponent is inside
    fortifications (the FR side attacks a fortified place), or in the 1st
    engagement against a Full Deployment."""
    for f, p in picks.items():
        if p["tactic"] != "FR":
            continue
        opp_t = {q["tactic"] for g, q in picks.items() if _side_of(b, g) != _side_of(b, f)}
        if (b["fortified"] and f in b["attackers"]) or (b["engagement"] == 1 and "FD" in opp_t):
            return f
    return None


def resolve(gv: dict, dice: Callable[[int, int], List[int]]) -> Tuple[List[str], dict]:
    """Inflict Damage (Guidebook 12) for the revealed engagement: a combat die
    per committed unit and the advantage dice, by the server, pair by pair
    (Pair Off, 11.2): a stack's dice hit only the stacks it is paired with.

    A unit inflicts a rout on a G, M, P or H face up to its strength; a veteran
    a shatter on a V; a Professional or Heavy unit a shatter on a sword; a
    non-veteran suffers a rout on a skull. Advantage dice: each sword inflicts a
    rout; each shield cancels a rout suffered or turns a shatter into a rout (in
    the order the side chose). Routs suffered beyond one per committed unit
    become shatters. When two or three stacks face one, their dice and their
    damage are pooled; the receiving players share the routs, and the inflicting
    player chooses where each shatter falls (provisional: the Guidebook does not
    say). Assigning them, captures, stolen econ, breaking and pursuit stay with
    the players."""
    b = _battle(gv)
    rec = b.get("revealed")
    if not rec or rec.get("engagement") != b["engagement"]:
        raise ValueError("Reveal this engagement's tactics first")
    if rec.get("rolled"):
        raise ValueError("This engagement has been rolled")
    picks = rec["picks"]
    missing = [f for f, p in picks.items() if not p.get("detail")]
    if missing:
        raise ValueError("To roll, every side lists its committed units: missing " + ", ".join(map(_label, missing)))
    pairs = rec.get("pairs") or pairs_of(b)
    lines = [f"{b['where']}, engagement {b['engagement']}:"]
    powers, groups = {}, []
    for pair in pairs:
        members = [f for f in pair["attackers"] + pair["defenders"] if f in picks]
        sub = {f: picks[f] for f in members}
        if len(pairs) > 1:
            lines.append(_pair_text(pair) + ":")
        g = {"attackers": pair["attackers"], "defenders": pair["defenders"]}
        if not any(f in sub for f in pair["attackers"]) or not any(f in sub for f in pair["defenders"]):
            g["empty"] = True
            lines.append("No tactic on one side of this pair: no dice")
            groups.append(g)
            continue
        fr = _retreat_wins(b, sub)
        if fr:
            g.update(stopped=fr, sides={})
            lines.append(f"{_label(fr)}'s Fighting Retreat stops the engagement and wins it; no dice are rolled")
            groups.append(g)
            continue
        g["sides"] = _fight(b, sub, dice, powers, lines)
        groups.append(g)
    res = {"powers": powers, "groups": groups}
    if len(groups) == 1:             # one pair: the whole battle, as before Pair Off
        res["sides"] = groups[0].get("sides", {})
        if groups[0].get("stopped"):
            res["stopped"] = groups[0]["stopped"]
            lines = [f"{b['where']}, engagement {b['engagement']}: {_label(res['stopped'])}'s Fighting Retreat "
                     "stops the engagement and wins it; no dice are rolled"]
    _store(b, res)
    return lines, res


def _fight(b: dict, picks: Dict[str, dict], dice: Callable[[int, int], List[int]],
           powers: dict, lines: List[str]) -> dict:
    """One pair's dice and damage: ``picks`` are its stacks' picks."""
    sides = {"attackers": _blank(), "defenders": _blank()}
    for f, p in picks.items():
        side = sides[_side_of(b, f)]
        tb, notes = _tactic_effects(b, f, p, picks)
        adv = int(p.get("adv") or 0)
        rolls = []
        out = {"routs": 0, "shatters": 0, "self_routs": 0}
        for row in p["detail"]:
            cav_buff = 1 if row["cav"] == "missile" and p["tactic"] in ("F", "FR") else 0
            if row["cav"] == "missile" and p["tactic"] in ("F", "FR") or row["cav"] == "heavy" and p["tactic"] in ("VS", "FD"):
                adv += row["n"]
            rank = max(0, min(3, STRENGTH.index(row["s"]) + row["buff"] + tb + cav_buff))
            faces = [COMBAT[v - 1] for v in dice(row["n"], 10)]
            for face in faces:
                if face in STRENGTH and STRENGTH.index(face) <= rank:
                    out["routs"] += 1
                elif face == "V" and row["vet"]:
                    out["shatters"] += 1
                elif face == "sword" and rank >= 2:
                    out["shatters"] += 1
                elif face == "skull" and not row["vet"]:
                    out["self_routs"] += 1
            rolls.append({"n": row["n"], "as": STRENGTH[rank], "vet": row["vet"], "faces": faces})
        powers[f] = {"tactic": p["tactic"], "notes": notes, "rolls": rolls, "adv_dice": adv, **out}
        side["committed"] += p["units"]
        side["adv"] += adv
        for k in out:
            side[k] += out[k]
        sides["defenders" if _side_of(b, f) == "attackers" else "attackers"]["adv"] += int(p.get("gift") or 0)
        side.setdefault("shields_first", p.get("shields") or "shatters")
    for name, side in sides.items():
        faces = [ADVANTAGE[v - 1] for v in dice(side["adv"], 10)] if side["adv"] else []
        side["adv_faces"] = faces
        side["swords"] = sum(x.count("sword") for x in faces)
        side["shields"] = sum(x.count("shield") for x in faces)
        side["engineer"] = sum(1 for x in faces if x.startswith("E"))
    for name, side in sides.items():
        other = sides["defenders" if name == "attackers" else "attackers"]
        routs = other["routs"] + other["swords"] + side["self_routs"]
        shatters = other["shatters"]
        shields = side["shields"]
        if side.get("shields_first", "shatters") == "shatters":
            down = min(shields, shatters); shatters -= down; routs += down; shields -= down
            cancel = min(shields, routs); routs -= cancel; shields -= cancel
        else:
            cancel = min(shields, routs); routs -= cancel; shields -= cancel
            down = min(shields, shatters); shatters -= down; routs += down; shields -= down
        over = max(0, routs - side["committed"])
        side["suffered"] = {"routs": routs - over, "shatters": shatters + over, "cancelled": cancel,
                            "downgraded": down, "excess": over}
    for name, side in sides.items():
        other = sides["defenders" if name == "attackers" else "attackers"]
        side["inflicted"] = other["suffered"]["routs"] + other["suffered"]["shatters"]
        s = side["suffered"]
        who = ", ".join(_label(f) for f in picks if _side_of(b, f) == name)
        lines.append(f"{who}: {s['routs']} rout(s) to take (max 1 per committed unit) and {s['shatters']} shatter(s) "
                     f"for the other side to choose" + (f" (shields cancelled {s['cancelled']} and turned "
                     f"{s['downgraded']} shatter(s) into routs)" if s["cancelled"] or s["downgraded"] else "") + ".")
    return sides


def _blank() -> dict:
    return {"committed": 0, "adv": 0, "routs": 0, "shatters": 0, "self_routs": 0}


def _store(b: dict, res: dict) -> None:
    b["revealed"]["rolled"] = res
    for h in b["history"]:
        if h["engagement"] == b["engagement"]:
            h["rolled"] = res


def next_engagement(gv: dict) -> List[str]:
    b = _battle(gv)
    if not b.get("revealed") or b["revealed"]["engagement"] != b["engagement"]:
        raise ValueError("Reveal this engagement's tactics first")
    if b["engagement"] >= MAX_ENGAGEMENTS:
        raise ValueError(f"A battle has {MAX_ENGAGEMENTS} engagements at most: end it")
    b.update(engagement=b["engagement"] + 1, picks_in=[], revealed=None)
    gv.setdefault("cos_secret", {})["tactics"] = {}
    return [f"Engagement {b['engagement']} at {b['where']}: choose the tactics"]


def end_battle(gv: dict, result: str) -> List[str]:
    b = _battle(gv)
    b.update(open=False, picks_in=[], result=(result or "").strip()[:200] or None)
    gv.setdefault("cos_secret", {})["tactics"] = {}
    return [f"The battle at {b['where']} is over" + (f": {b['result']}" if b.get("result") else "")]


def my_pick(gv: dict, faction: str) -> Optional[dict]:
    return ((gv.get("cos_secret") or {}).get("tactics") or {}).get(faction)

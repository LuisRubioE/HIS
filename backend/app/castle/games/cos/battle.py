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
TACTICS = {
    "F": "Feint", "S": "Skirmish", "VS": "Vanguard Strike", "FD": "Full Deployment", "FR": "Fighting Retreat",
}
TACTIC_TEXT = {
    "F": "Commit 1/3 of units (round up). Not usable unless Seljuk, Danishmends or Mosul; not after a FD or if "
         "either side is inside fortifications. Each mounted missile cavalry unit is buffed and grants 1 fort die.",
    "S": "Commit 1 unit. Not usable after any other tactic or if either side is inside fortifications. "
         "The committed unit is buffed.",
    "VS": "Commit 1/3 of units (round up). Inside fortifications: no fort dice from fortifications. Committed cavalry "
          "may fight mounted; each committed mounted heavy cavalry grants 1 fort die. Committed units buffed in the "
          "1st engagement vs. FD, FR or a foraging stack.",
    "FD": "Commit 2/3 (round up) or more of units. Not usable in the 1st engagement when foraging. Each committed "
          "mounted heavy cavalry grants 1 fort die. Committed units debuffed in the 1st engagement vs. VS, F and FR. "
          "Must be followed on both sides by FD or FR.",
    "FR": "Commit 1/3 of units (round up). No use inside fortifications. If the opponent is inside fortifications, or "
          "in the 1st engagement vs. FD: stop and win the engagement. Each mounted missile cavalry unit is buffed "
          "and grants 1 fort die. Retreat on a win, break on a loss.",
}
MAX_ENGAGEMENTS = 3


def _label(f: Optional[str]) -> str:
    return COS.LABELS.get(f, f or "?")


def open_battle(gv: dict, where: str, attackers: List[str], defenders: List[str], fortified: bool) -> List[str]:
    if (gv.get("cos_battle") or {}).get("open"):
        raise ValueError("A battle is already being fought: end it first")
    where = (where or "").strip()[:80]
    if not where:
        raise ValueError("Say where the battle is")
    a = [f for f in dict.fromkeys(attackers or []) if f in COS.ORDER]
    d = [f for f in dict.fromkeys(defenders or []) if f in COS.ORDER and f not in a]
    if not a or not d:
        raise ValueError("A battle needs a power on each side")
    seq = int((gv.get("cos_battle") or {}).get("seq") or 0) + 1
    gv["cos_battle"] = {"open": True, "seq": seq, "where": where, "attackers": a, "defenders": d,
                        "fortified": bool(fortified), "engagement": 1, "picks_in": [], "history": []}
    gv.setdefault("cos_secret", {}).setdefault("bids", {})
    gv["cos_secret"].setdefault("main", {})
    gv["cos_secret"]["tactics"] = {}
    return [f"Battle at {where}: {', '.join(map(_label, a))} attack {', '.join(map(_label, d))}"
            + (" (inside fortifications)" if fortified else "")]


def _battle(gv: dict) -> dict:
    b = gv.get("cos_battle") or {}
    if not b.get("open"):
        raise ValueError("No battle is being fought")
    return b


def pick(gv: dict, faction: str, tactic: str, units: int, noble: str, note: str, seated: List[str]) -> Tuple[List[str], Optional[dict]]:
    """A secret pick for this engagement; it may be changed until the last is in.
    When every side's player has picked, all are revealed together."""
    b = _battle(gv)
    sides = b["attackers"] + b["defenders"]
    if faction not in sides:
        raise ValueError(f"{_label(faction)} has no stack in this battle")
    if tactic not in TACTICS:
        raise ValueError("The tactics are " + ", ".join(f"{k} ({v})" for k, v in TACTICS.items()))
    if not isinstance(units, int) or units < 1 or units > 99:
        raise ValueError("Commit 1 or more units")
    if tactic == "S" and units != 1:
        raise ValueError("A Skirmish commits exactly 1 unit")
    sec = gv.setdefault("cos_secret", {}).setdefault("tactics", {})
    sec[faction] = {"tactic": tactic, "units": units, "noble": (noble or "").strip()[:80], "note": (note or "").strip()[:200]}
    if faction not in b["picks_in"]:
        b["picks_in"] = b["picks_in"] + [faction]
    if not all(f in sec for f in sides if f in seated):
        return [f"{_label(faction)} has chosen a tactic"], None
    picks = {f: sec[f] for f in sides if f in sec}
    warnings = _warnings(b, picks)
    rec = {"engagement": b["engagement"], "picks": picks, "warnings": warnings}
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
        if t == "F" and f not in ("seljuk",):
            out.append(f"{name}: Feint only for Seljuk, Danishmend or Mosul stacks (check the stack)")
    return out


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

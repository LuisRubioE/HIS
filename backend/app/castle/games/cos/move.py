"""Castles of Sand: the hidden speed roll of a moving stack (Guidebook, Move
Focus, 1. Speed; Supply, Move All Convoys; Holy War, Movement).

  on water                                   3d10 MP
  on land, no infantry and 5 econ or less    2d10 MP
  on land, otherwise                         1d10 MP
  a Holy War stack on land                   2d10 MP
  a convoy                                   3d10 on water, 1d10 on land
  force march (the strategy check passed)    one die more
  a Foraging token                           half the MP

"The speed roll is made by the next player in turn order, who keeps the result
hidden from the acting player until the stack has expended its movement."
Online the server rolls and keeps it; the next seated player in the year's
order is the keeper and sees it (GET /cos/move/mine). The mover spends MP
crossing by crossing; while the stack can pay, the step is taken. When the MP
are spent, or a crossing costs more than is left, the move ends and the roll
is revealed. A split keeps the MP left; a merge keeps the lesser of the two;
changing between water and land costs half of what is left, then divides it
by 3 (to land) or multiplies it by 3 (to water). Fractions follow the
Guidebook's rounding: up from 1/2, down below it.
A d10 reads 1 to 10.

Public: game_variables.cos_move = {seq, moves: [...]}; secret until the move
ends: game_variables.cos_secret.moves = {id: {faces, total, left}}.
"""
from typing import Callable, Dict, List, Optional, Tuple

from . import setup as COS

KINDS: Dict[str, Tuple[int, str, str]] = {          # dice, medium, label
    "land": (1, "land", "On land"),
    "light": (2, "land", "On land, no infantry and 5 econ or less"),
    "water": (3, "water", "On water"),
    "holy_war": (2, "land", "Holy War stack on land"),
    "convoy_land": (1, "land", "Convoy on land"),
    "convoy_water": (3, "water", "Convoy on water"),
}
MAX_STEP = 30
MAX_OPEN = 30
KEEP_CLOSED = 20


def _label(f: Optional[str]) -> str:
    return COS.LABELS.get(f, f or "?")


def keeper_for(gv: dict, power: str, seated: List[str]) -> Optional[str]:
    """The next seated power after ``power`` in the year's order."""
    order = list((gv.get("cos") or {}).get("order") or COS.ORDER)
    if power not in order:
        order.append(power)
    i = order.index(power)
    for f in order[i + 1:] + order[:i]:
        if f in seated and f != power:
            return f
    return None


def _state(gv: dict) -> dict:
    st = gv.setdefault("cos_move", {"seq": 0, "moves": []})
    st.setdefault("seq", 0)
    st.setdefault("moves", [])
    return st


def _secret(gv: dict) -> dict:
    return gv.setdefault("cos_secret", {}).setdefault("moves", {})


def _find(gv: dict, move_id: int, power: str) -> dict:
    m = next((x for x in _state(gv)["moves"] if x["id"] == move_id), None)
    if not m:
        raise ValueError(f"No move #{move_id}")
    if m["power"] != power:
        raise ValueError(f"Move #{move_id} is {_label(m['power'])}'s")
    if not m["open"]:
        raise ValueError(f"Move #{move_id} has ended")
    return m


def _new(gv: dict, power: str, stack: str, kind: str, medium: str, keeper: Optional[str], **extra) -> dict:
    st = _state(gv)
    if sum(1 for x in st["moves"] if x["open"]) >= MAX_OPEN:
        raise ValueError(f"{MAX_OPEN} moves are open: end some first")
    st["seq"] += 1
    m = {"id": st["seq"], "power": power, "stack": stack, "kind": kind, "medium": medium, "keeper": keeper,
         "open": True, "status": "moving", "spent": 0, "steps": [], "reveal": None, **extra}
    st["moves"] = st["moves"] + [m]
    return m


def _stack_name(stack: Optional[str]) -> str:
    s = (stack or "").strip()[:80]
    if not s:
        raise ValueError("Name the stack (its noble or where it is)")
    return s


def _rnd(num: int, den: int) -> int:
    """num / den rounded as the Guidebook says when nothing else is specified
    (1.2): up from 1/2 or higher, down below it."""
    return (2 * int(num) + den) // (2 * den)


def roll(gv: dict, power: str, stack: str, kind: str, force_march: bool, foraging: bool,
         dice: Callable[[int, int], List[int]], seated: List[str]) -> Tuple[List[str], dict]:
    if kind not in KINDS:
        raise ValueError("The speeds are " + ", ".join(f"{k} ({v[2]})" for k, v in KINDS.items()))
    n, medium, label = KINDS[kind]
    if force_march and medium != "land":
        raise ValueError("Only a stack on land may force march")
    n += 1 if force_march else 0
    stack = _stack_name(stack)
    faces = [int(v) for v in dice(n, 10)]
    total = _rnd(sum(faces), 2) if foraging else sum(faces)
    keeper = keeper_for(gv, power, seated)
    m = _new(gv, power, stack, kind, medium, keeper, dice=n, force_march=bool(force_march), foraging=bool(foraging))
    _secret(gv)[str(m["id"])] = {"faces": faces, "total": total, "left": total}
    who = f"{_label(keeper)} keeps it" if keeper else "the server keeps it"
    extras = [x for x, on in (("force march", force_march), ("foraging: half", foraging)) if on]
    lines = [f"{_label(power)} moves {stack} (#{m['id']}): {label.lower()}, {n}d10"
             + (f" ({', '.join(extras)})" if extras else "") + f"; the speed is hidden, {who}"]
    if total == 0:
        lines += _close(gv, m, "expended")
    return lines, m


def _reveal(gv: dict, m: dict) -> dict:
    sec = _secret(gv).pop(str(m["id"]), None) or {}
    m["reveal"] = {"faces": sec.get("faces", []), "total": sec.get("total", 0), "left": sec.get("left", 0),
                   **({"from": sec["from"], "from_left": sec.get("from_left")} if "from" in sec else {})}
    return m["reveal"]


def _close(gv: dict, m: dict, status: str, after_step: bool = False) -> List[str]:
    """End a move and reveal its speed, and that of the moves merged into it.
    After a step the stack is already named: the line only says why it ends."""
    m.update(open=False, status=status)
    r = _reveal(gv, m)
    why = {"expended": "its movement is spent", "stopped": "the move ends", "ended": "it stops"}[status]
    head = why[0].upper() + why[1:] if after_step else f"{_label(m['power'])} {m['stack']} (#{m['id']}): {why}"
    lines = [f"{head}. Speed {_speed(r)}, {m['spent']} MP spent" + (f", {r['left']} left" if r["left"] else "")]
    st = _state(gv)
    for x in st["moves"]:
        if x.get("merged_into") == m["id"] and x["reveal"] is None:
            rx = _reveal(gv, x)
            lines.append(f"Merged into it: {x['stack']} (#{x['id']}), speed {_speed(rx)}")
    closed = [x for x in st["moves"] if not x["open"] and x["reveal"] is not None]
    if len(closed) > KEEP_CLOSED:
        drop = {x["id"] for x in closed[:len(closed) - KEEP_CLOSED]}
        st["moves"] = [x for x in st["moves"] if x["id"] not in drop]
    return lines


def _speed(r: dict) -> str:
    if r.get("from"):
        return f"{r.get('from_left', 0)} MP split from #{r['from']}"
    faces = r.get("faces") or []
    s = "+".join(map(str, faces)) or "0"
    return f"{s} = {r.get('total', 0)} MP" if len(faces) > 1 else f"{r.get('total', 0)} MP"


def step(gv: dict, power: str, move_id: int, mp: int, note: Optional[str]) -> Tuple[List[str], bool]:
    """Spend ``mp`` on a crossing. Returns (lines, taken)."""
    m = _find(gv, move_id, power)
    if not isinstance(mp, int) or not 1 <= mp <= MAX_STEP:
        raise ValueError(f"A crossing costs 1 to {MAX_STEP} MP")
    note = (note or "").strip()[:120]
    sec = _secret(gv)[str(m["id"])]
    if mp > sec["left"]:
        lines = [f"{_label(power)} {m['stack']} (#{m['id']}) cannot pay {mp} MP" + (f" ({note})" if note else "")]
        return lines + _close(gv, m, "stopped", True), False
    sec["left"] -= mp
    m["spent"] += mp
    m["steps"] = m["steps"] + [{"mp": mp, "note": note}]
    lines = [f"{_label(power)} {m['stack']} (#{m['id']}): {mp} MP" + (f", {note}" if note else "")]
    if sec["left"] == 0:
        lines += _close(gv, m, "expended", True)
    return lines, True


def end(gv: dict, power: str, move_id: int) -> List[str]:
    return _close(gv, _find(gv, move_id, power), "ended")


def switch_medium(gv: dict, power: str, move_id: int) -> List[str]:
    """Embark or debark at a neutral or friendly port: half of what is left,
    then a third (water to land) or three times (land to water)."""
    m = _find(gv, move_id, power)
    sec = _secret(gv)[str(m["id"])]
    to = "land" if m["medium"] == "water" else "water"
    # half of what is left, then a third or three times: one rounding at the end
    sec["left"] = _rnd(sec["left"], 6) if to == "land" else _rnd(sec["left"] * 3, 2)
    m["medium"] = to
    m["steps"] = m["steps"] + [{"mp": 0, "note": f"to {to}"}]
    lines = [f"{_label(power)} {m['stack']} (#{m['id']}) {'debarks' if to == 'land' else 'embarks'}: now moves on {to}"]
    if sec["left"] == 0:
        lines += _close(gv, m, "expended", True)
    return lines


def split(gv: dict, power: str, move_id: int, stack: str) -> Tuple[List[str], dict]:
    m = _find(gv, move_id, power)
    stack = _stack_name(stack)
    left = _secret(gv)[str(m["id"])]["left"]
    n = _new(gv, power, stack, m["kind"], m["medium"], m["keeper"], dice=m.get("dice"), split_from=m["id"])
    _secret(gv)[str(n["id"])] = {"faces": [], "total": left, "left": left, "from": m["id"], "from_left": left}
    return [f"{_label(power)} {stack} (#{n['id']}) splits from {m['stack']} (#{m['id']}) with the MP it has left"], n


def merge(gv: dict, power: str, move_id: int, into: int) -> List[str]:
    if move_id == into:
        raise ValueError("A stack cannot merge with itself")
    a = _find(gv, move_id, power)
    b = _find(gv, into, power)
    sec = _secret(gv)
    sb = sec[str(b["id"])]
    sb["left"] = min(sec[str(a["id"])]["left"], sb["left"])
    a.update(open=False, status="merged", merged_into=b["id"])
    for x in _state(gv)["moves"]:                        # those merged into a now follow b
        if x.get("merged_into") == a["id"]:
            x["merged_into"] = b["id"]
    return [f"{_label(power)} {a['stack']} (#{a['id']}) merges into {b['stack']} (#{b['id']}): the lesser speed is kept"]


def mine(gv: dict, faction: str) -> List[dict]:
    """The open moves this power keeps the speed of."""
    sec = (gv.get("cos_secret") or {}).get("moves") or {}
    out = []
    for m in (gv.get("cos_move") or {}).get("moves") or []:
        s = sec.get(str(m["id"]))
        if m["open"] and m.get("keeper") == faction and s:
            out.append({"id": m["id"], "power": m["power"], "stack": m["stack"], "faces": s["faces"],
                        "total": s["total"], "left": s["left"], "from": s.get("from")})
    return out

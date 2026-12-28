"""Imperial Elegy: the restricted sea passages that hang on another power (phase IE-4 of
docs/CASTLE_IE_REGLAS_DISENO.md; catalogue D-5, D-6, D-7; rulebook 3.4.1, 3.4.2, 3.4.3).
Modelled on TM's strait passage (games/tm/passage.py).

  dardanelles  3.4.1: between the Black Sea and the Eastern Mediterranean through the
               Dardanelles "with the permission of Istanbul's controller". A player asks;
               Istanbul's controller answers yes or no. Reading (as TM's 2.4): a yes holds
               for the rest of the turn. A minor power's Istanbul: the player allied with it
               answers. Nobody's (a rebellion, no controller): the passage is open, for there is
               no "controlling player" to give the permission (READING; games with "move" and
               "hand" in ie_auto, the rest settle it at the table).
  suez         3.4.3: once the canal is built the passage between the Eastern Mediterranean
               and the Indian Ocean is open, but "the Suez owner may deny" it, "at any time,
               in peace and war". The owner (who controls Egypt) records a denial for a
               power; it stands until the owner lifts it, and lapses when Egypt changes hands.
  denmark      3.4.2: "while Denmark is at war, its controller may block" moves between the
               North Atlantic and the Baltic. Recorded as Suez's; a block counts only while
               Denmark is at war (no war has sides before IE-5, so until then it never bites).

game_variables.ie_passage = {"turn": T, "requests": [{id, asker, passage, holder, status:
open | granted | refused}], "denials": [{passage, by, to}]}. A new turn drops the requests
(their grants with them); the denials stay.

Pure: functions of game_variables (and a Relations built from it) that write only the
ie_passage key of the dict they are given.
"""
from typing import List, Optional

from .control import PLAYERS
from .relations import Relations

KEY = "ie_passage"
PASSAGES = {
    "dardanelles": {"name": "the Dardanelles (Black Sea and Eastern Mediterranean)", "rule": "3.4.1",
                    "boxes": frozenset({"black_sea", "east_med"}), "kind": "ask"},
    "suez": {"name": "the Suez Canal (Eastern Mediterranean and Indian Ocean)", "rule": "3.4.3",
             "boxes": frozenset({"east_med", "indian"}), "kind": "deny"},
    "denmark": {"name": "the Danish straits (North Atlantic and Baltic)", "rule": "3.4.2",
                "boxes": frozenset({"north_atlantic", "baltic"}), "kind": "deny"},
}
BY_BOXES = {v["boxes"]: k for k, v in PASSAGES.items()}


class Refused(Exception):
    pass


def _label(p: Optional[str]) -> str:
    from .sequence import label
    return label(p) if p in PLAYERS else (p or "nobody")


def state(gv: Optional[dict], turn: int) -> dict:
    st = (gv or {}).get(KEY)
    st = st if isinstance(st, dict) else {}
    denials = [d for d in st.get("denials") or [] if isinstance(d, dict)]
    reqs = [r for r in st.get("requests") or [] if isinstance(r, dict)] if st.get("turn") == turn else []
    return {"turn": turn, "requests": reqs, "denials": denials}


def holder(rel: Relations, pid: str) -> Optional[str]:
    """Who may grant or deny this passage now: Istanbul's controller (3.4.1), the Suez
    owner, who controls Egypt (3.4.3), Denmark's controller (3.4.2: the player that
    controls Denmark, else the player allied with Denmark). None: nobody (a minor, or
    no one)."""
    ctl = rel.ctl
    if pid == "dardanelles":
        who = ctl.controller("istanbul") if "istanbul" in rel.board.spaces else None
        who = who if who in PLAYERS else rel.allies.get(who or "")
    elif pid == "suez":
        who = ctl.controller("egypt") if "egypt" in rel.board.spaces else None
    elif pid == "denmark":
        who = ctl.controller("denmark") if "denmark" in rel.board.spaces else None
        if who not in PLAYERS:
            who = rel.allies.get("denmark") or rel.allies.get(who or "")
    else:
        return None
    return who if who in PLAYERS else None


def _open(gv: Optional[dict]) -> bool:
    from .sequence import hand
    return hand(gv, "move")


def denmark_at_war(rel: Relations) -> bool:
    who = holder(rel, "denmark")
    return rel.belligerent("denmark") or bool(who and rel.belligerent(who))


def granted(gv: Optional[dict], turn: int, asker: str, pid: str) -> bool:
    return any(r.get("asker") == asker and r.get("passage") == pid and r.get("status") == "granted"
               for r in state(gv, turn)["requests"])


def denied_by(gv: Optional[dict], rel: Relations, power: str, pid: str) -> Optional[str]:
    """The holder who denies power this passage now (a denial by a former holder lapses)."""
    who = holder(rel, pid)
    if not who or who == power:
        return None
    if pid == "denmark" and not denmark_at_war(rel):
        return None
    st = state(gv, 0)
    return who if any(d.get("passage") == pid and d.get("by") == who and d.get("to") == power
                      for d in st["denials"]) else None


def problem(gv: Optional[dict], rel: Relations, turn: int, power: str, a: str, b: str) -> Optional[dict]:
    """What stops power's naval units passing between boxes a and b, or None:
    {"passage", "msg", "hard"}. The Suez Canal not built is physical (hard); the rest is
    the rules' (soft: the caller's group)."""
    pid = BY_BOXES.get(frozenset({a, b}))
    if pid is None:
        return None
    p = PASSAGES[pid]
    if pid == "suez" and not rel.ctl.suez_built:
        return {"passage": pid, "hard": True,
                "msg": "The Suez Canal is not built: no passage between the Eastern Mediterranean and the Indian "
                       "Ocean (3.4.3)"}
    if p["kind"] == "deny":
        who = denied_by(gv, rel, power, pid)
        if who:
            return {"passage": pid, "hard": False,
                    "msg": f"{_label(who)[:1].upper() + _label(who)[1:]} denies you passage through {p['name']} "
                           f"({p['rule']})"}
        return None
    who = holder(rel, pid)
    if who == power or granted(gv, turn, power, pid):
        return None
    if who is None and _open(gv):
        return None
    if who is None:
        return {"passage": pid, "hard": False,
                "msg": f"Nobody who could grant it holds Istanbul: passage through {p['name']} is the table's to "
                       f"settle ({p['rule']})"}
    return {"passage": pid, "hard": False,
            "msg": f"Passage through {p['name']} needs the permission of {_label(who)}, who controls Istanbul "
                   f"({p['rule']}): ask for passage"}


# ── the requests and denials (POST /ie/passage) ──────────────────────────────

def _save(gv: dict, st: dict) -> None:
    gv[KEY] = {"turn": st["turn"], "requests": st["requests"], "denials": st["denials"]}


def ask(gv: dict, rel: Relations, turn: int, asker: str, pid: str) -> dict:
    if pid not in PASSAGES or PASSAGES[pid]["kind"] != "ask":
        raise Refused("Only the Dardanelles are asked for (3.4.1); the Suez Canal and the Danish straits are open "
                      "unless their holder denies them")
    st = state(gv, turn)
    name = PASSAGES[pid]["name"]
    if granted(gv, turn, asker, pid):
        raise Refused(f"You have passage through {name} for the rest of this turn already")
    if any(r.get("asker") == asker and r.get("passage") == pid and r.get("status") == "open" for r in st["requests"]):
        raise Refused("You have asked already: the answer is awaited")
    who = holder(rel, pid)
    if who == asker:
        raise Refused(f"You control Istanbul: you need no passage through {name}")
    if who is None and _open(gv):
        raise Refused(f"Nobody who could grant it holds Istanbul: passage through {name} is open")
    if who is None:
        raise Refused(f"Nobody who could grant it holds Istanbul: the table settles passage through {name}")
    req = {"id": 1 + max([r.get("id", 0) for r in st["requests"]] or [0]), "asker": asker, "passage": pid,
           "holder": who, "status": "open"}
    st["requests"] = st["requests"] + [req]
    _save(gv, st)
    return req


def answer(gv: dict, rel: Relations, turn: int, rid: int, player: str, yes: bool) -> dict:
    st = state(gv, turn)
    reqs = [dict(r) for r in st["requests"]]
    r = next((x for x in reqs if x.get("id") == rid), None)
    if r is None:
        raise Refused("No such request this turn")
    if r.get("status") != "open":
        raise Refused("That request has been answered already")
    if player != holder(rel, r["passage"]):
        raise Refused("Only Istanbul's controller grants passage through the Dardanelles (3.4.1)")
    r["status"] = "granted" if yes else "refused"
    r["by"] = player
    st["requests"] = reqs
    _save(gv, st)
    return r


def withdraw(gv: dict, turn: int, rid: int, player: str) -> None:
    st = state(gv, turn)
    before = len(st["requests"])
    st["requests"] = [r for r in st["requests"] if not (r.get("id") == rid and r.get("asker") == player
                                                         and r.get("status") == "open")]
    if len(st["requests"]) == before:
        raise Refused("No open request of yours with that number")
    _save(gv, st)


def deny(gv: dict, rel: Relations, turn: int, player: str, pid: str, to: str, on: bool = True) -> dict:
    """The Suez owner or Denmark's controller denies (on) or lets through again (off) one
    power."""
    if pid not in PASSAGES or PASSAGES[pid]["kind"] != "deny":
        raise Refused("Only the Suez Canal and the Danish straits are denied by their holder; the Dardanelles are "
                      "asked for")
    who = holder(rel, pid)
    if player != who:
        raise Refused(f"Only {'the Suez owner (who controls Egypt)' if pid == 'suez' else 'Denmark’s controller'} "
                      f"denies passage through {PASSAGES[pid]['name']} ({PASSAGES[pid]['rule']})")
    if to not in PLAYERS or to == player:
        raise Refused("Deny it to another power")
    st = state(gv, turn)
    rest = [d for d in st["denials"] if not (d.get("passage") == pid and d.get("to") == to)]
    if not on and len(rest) == len(st["denials"]):
        raise Refused(f"{_label(to)[:1].upper() + _label(to)[1:]} is not denied that passage")
    st["denials"] = rest + ([{"passage": pid, "by": player, "to": to}] if on else [])
    _save(gv, st)
    return {"passage": pid, "by": player, "to": to, "denied": on}


def public(gv: Optional[dict], rel: Relations, turn: int) -> dict:
    """What anyone may read: the requests of the turn, the denials in force, who holds each
    passage, and whether Denmark is at war."""
    st = state(gv, turn)
    return {"requests": st["requests"],
            "denials": [d for d in st["denials"] if holder(rel, d.get("passage")) == d.get("by")],
            "holders": {pid: holder(rel, pid) for pid in PASSAGES},
            "names": {pid: p["name"] for pid, p in PASSAGES.items()},
            "suez_built": rel.ctl.suez_built, "denmark_at_war": denmark_at_war(rel)}

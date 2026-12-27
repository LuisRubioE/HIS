"""Passage granted by another player (2.4, 16.1, 16.8; the owner's request of 14 Dec 2026).

Three crossings depend on who controls a space:

  * the Strait of Gibraltar, between the Alboran Sea and the Gulf of Cadiz:
    open to whoever controls Tangier, Ceuta or Gibraltar, or is allied with
    whoever does, "or one of those powers allows you to pass through" (2.4);
  * the Strait of Messina, between the Tyrrhenian Sea and the Central
    Mediterranean: the same with Messina (2.4);
  * the Guadalquivir, between Seville and the Gulf of Cadiz: open to whoever
    controls Jerez, or "is allied to a power that controls Jerez that allows
    you to pass through" (16.8): an ally must also say yes.

A player asks; the players who may grant it answer yes or no; one yes opens
it. "If passage is granted at any time during a turn, this player retains
access between these zones for the remainder of the entire turn" (2.4).

game_variables.tm_passage = {"turn": T, "requests": [{"id", "asker", "passage",
"holders": [players], "answers": {player: bool}, "status": "open" | "granted" |
"refused"}]}; a new turn starts it afresh.
"""
from typing import Dict, List, Optional

from . import engagement as E

KEY = "tm_passage"

PASSAGES: Dict[str, dict] = {
    "gibraltar": {"name": "the Strait of Gibraltar (Alboran Sea and Gulf of Cadiz)",
                  "keys": ("tangier", "ceuta", "gibraltar"), "ally_only": False},
    "messina": {"name": "the Strait of Messina (Tyrrhenian Sea and Central Mediterranean)",
                "keys": ("messina",), "ally_only": False},
    "jerez": {"name": "the Guadalquivir (Seville and the Gulf of Cadiz, through Jerez)",
              "keys": ("jerez",), "ally_only": True},
}
SEAS = {frozenset(("alboran", "cadiz")): "gibraltar", frozenset(("tyrrhenian", "central_med")): "messina"}


class Refused(Exception):
    pass


def state(gv: dict, turn: int) -> dict:
    st = (gv or {}).get(KEY) or {}
    return st if st.get("turn") == turn else {"turn": turn, "requests": []}


def granted(gv: dict, turn: int, player: Optional[str], pid: str) -> bool:
    return bool(player) and any(r.get("asker") == player and r.get("passage") == pid and r.get("status") == "granted"
                                for r in state(gv, turn).get("requests") or [])


def _powers_of(player: str) -> List[str]:
    from ... import deck_engine as de
    ps = [p for p in (de._tm_board_def().get("powers") or {}) if E.player_of(p) == player]
    return ps + (["castile", "aragon"] if player == "spain" else [])


def open_already(gv: dict, turn: int, asker: str, pid: str) -> bool:
    """Open to asker without asking: he (or, on the straits, an ally) controls a key space."""
    bd = E.board(gv, turn)
    mine = _powers_of(asker)
    for s in PASSAGES[pid]["keys"]:
        ctrl = E.holder(gv, bd.controller(s))
        if not ctrl:
            continue
        if E.power_player(gv, ctrl) == asker:
            return True
        if not PASSAGES[pid]["ally_only"] and any(E.friendly(gv, q, ctrl) for q in mine):
            return True
    return False


def holders(gv: dict, turn: int, asker: str, pid: str) -> List[str]:
    """The players who may grant this passage to asker (in impulse order)."""
    from .impulses import ORDER
    bd = E.board(gv, turn)
    out = []
    for s in PASSAGES[pid]["keys"]:
        ctrl = E.holder(gv, bd.controller(s))
        who = E.power_player(gv, ctrl) if ctrl else None
        if not who or who == asker or who not in ORDER:
            continue
        if PASSAGES[pid]["ally_only"] and not any(E.friendly(gv, q, ctrl) for q in _powers_of(asker)):
            continue
        if who not in out:
            out.append(who)
    return [p for p in ORDER if p in out]


def ask(gv: dict, turn: int, asker: str, pid: str) -> dict:
    if pid not in PASSAGES:
        raise Refused("No such passage")
    st = state(gv, turn)
    if granted(gv, turn, asker, pid):
        raise Refused(f"You have passage through {PASSAGES[pid]['name']} for the rest of this turn already")
    if any(r.get("asker") == asker and r.get("passage") == pid and r.get("status") == "open" for r in st["requests"]):
        raise Refused("You have asked already: the answer is awaited")
    if open_already(gv, turn, asker, pid):
        raise Refused(f"You need no passage through {PASSAGES[pid]['name']}: you or an ally control it"
                      if not PASSAGES[pid]["ally_only"] else "You control Jerez: you need no passage")
    who = holders(gv, turn, asker, pid)
    if not who:
        raise Refused(f"Nobody else may grant passage through {PASSAGES[pid]['name']}"
                      + (" (16.8: only an ally that controls Jerez)" if PASSAGES[pid]["ally_only"] else ""))
    req = {"id": 1 + max([r.get("id", 0) for r in st["requests"]] or [0]), "asker": asker, "passage": pid,
           "holders": who, "answers": {}, "status": "open"}
    st = dict(st, requests=list(st["requests"]) + [req])
    gv[KEY] = st
    return req


def answer(gv: dict, turn: int, rid: int, player: str, yes: bool) -> dict:
    st = state(gv, turn)
    reqs = [dict(r) for r in st.get("requests") or []]
    r = next((x for x in reqs if x.get("id") == rid), None)
    if r is None:
        raise Refused("No such request this turn")
    if r.get("status") != "open":
        raise Refused("That request has been answered already")
    if player not in (r.get("holders") or []):
        raise Refused("You may not grant that passage")
    r["answers"] = dict(r.get("answers") or {}, **{player: bool(yes)})
    if yes:
        r["status"] = "granted"
    elif all(r["answers"].get(h) is False for h in r["holders"]):
        r["status"] = "refused"
    gv[KEY] = dict(st, requests=reqs)
    return r


def withdraw(gv: dict, turn: int, rid: int, player: str) -> None:
    st = state(gv, turn)
    reqs = [r for r in st.get("requests") or [] if not (r.get("id") == rid and r.get("asker") == player
                                                         and r.get("status") == "open")]
    gv[KEY] = dict(st, requests=reqs)

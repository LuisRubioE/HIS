"""PIP, Turn 1: the two limited negotiations (docs/CASTLE_FASE1_DISENO.md, 7.3, step 1).

Each round has an announcer and a recipient (game_variables.pip_turn1.diplo1
and diplo2). The announcer announces terms, one at a time, and closes the
round; the recipient accepts or declines each one. When the round is closed
and nothing is left unanswered, the opening moves on: after the first, to the
Macedonian Dynasty; after the second, the opening is over.

Pure: the state is the pip_turn1 dict, in memory; the adapter
(turn1_diplomacy_db.py) loads it, saves it and writes the journal lines.
"""
from typing import List

from ..common.phase import Event, RuleError

ROUNDS = ("ltd_diplo_1", "ltd_diplo_2")


def _key(step: str) -> str:
    return "diplo1" if step == "ltd_diplo_1" else "diplo2"


def _open(st: dict):
    step = st.get("step")
    if step not in ROUNDS:
        raise RuleError("No limited diplomacy is open")
    return step, dict(st.get(_key(step)) or {})


def announce(st: dict, faction: str, text: str) -> List[Event]:
    step, d = _open(st)
    if faction != d.get("announcer"):
        raise RuleError(f"Only {d.get('announcer')} may announce in this round")
    if d.get("closed"):
        raise RuleError("Announcements are closed for this round")
    text = (text or "").strip()
    if not text:
        raise RuleError("Announcement text is required")
    items = list(d.get("items") or [])
    nid = int(d.get("next_id") or 1)
    items.append({"id": nid, "text": text[:1000], "status": "pending"})
    d["items"], d["next_id"] = items, nid + 1
    st[_key(step)] = d
    return [Event("pip_t1_announce", {"announcer": faction, "recipient": d.get("recipient"), "text": text})]


def respond(st: dict, faction: str, item_id: int, accept: bool) -> List[Event]:
    step, d = _open(st)
    if faction is not None and faction != d.get("recipient"):
        raise RuleError(f"Only {d.get('recipient')} may answer these announcements")
    items = [dict(x) for x in (d.get("items") or [])]
    it = next((x for x in items if x.get("id") == item_id), None)
    if it is None:
        raise RuleError("Announcement not found")
    if it.get("status") != "pending":
        raise RuleError("Already answered")
    it["status"] = "accepted" if accept else "declined"
    d["items"] = items
    st[_key(step)] = d
    return [Event("pip_t1_respond", {"recipient": d.get("recipient"), "accepted": bool(accept), "text": it.get("text")})] \
        + _maybe_advance(st)


def close(st: dict, faction: str) -> List[Event]:
    step, d = _open(st)
    if faction != d.get("announcer"):
        raise RuleError(f"Only {d.get('announcer')} may end this round")
    d["closed"] = True
    st[_key(step)] = d
    return _maybe_advance(st)


def _maybe_advance(st: dict) -> List[Event]:
    step = st.get("step")
    d = st.get(_key(step)) or {}
    if not d.get("closed") or any(x.get("status") == "pending" for x in (d.get("items") or [])):
        return []
    if step == "ltd_diplo_1":
        st["step"] = "macedonian"
        st["macedonian"] = {"phase": "discard", "committed": {}, "rolls": {}, "cps": {}, "totals": {},
                            "winner": None, "tie": None}
        return [Event("pip_t1_diplo_done", {"round": 1}), Event("pip_macedonian_started", {}, system=True)]
    st["step"] = "done"
    return [Event("pip_t1_diplo_done", {"round": 2}), Event("pip_turn1_opening_done", {}, system=True)]

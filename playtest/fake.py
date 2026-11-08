"""Scripted stand-in for the Anthropic client, for testing the harness plumbing
without spending tokens (PLAYTEST_FAKE_LLM=1). It does the bare minimum each
phase requires so the orchestrator can walk through Turn 1."""
from __future__ import annotations

import itertools
import json
import os
import re
from types import SimpleNamespace

_ids = itertools.count(1)


def _use(name: str, inp: dict):
    return SimpleNamespace(type="tool_use", id=f"tu_{next(_ids)}", name=name, input=inp)


def _resp(blocks, stop="tool_use"):
    return SimpleNamespace(content=blocks, stop_reason=stop,
                           usage=SimpleNamespace(input_tokens=100, output_tokens=20,
                                                 cache_read_input_tokens=0, cache_creation_input_tokens=0))


def _text(messages) -> str:
    c = messages[0]["content"]
    return c if isinstance(c, str) else "\n".join(b.get("text", "") for b in c if isinstance(b, dict))


def _last_results(messages) -> list[str]:
    last = messages[-1]["content"]
    if isinstance(last, list):
        return [r.get("content", "") for r in last if isinstance(r, dict) and r.get("type") == "tool_result"]
    return []


def _hand_iids(text: str, include_home=False) -> list[int]:
    out = []
    for m in re.finditer(r"- iid (\d+) \|[^|]*\|[^|]*\| (HOME|aligned)", text):
        if include_home or m.group(2) != "HOME":
            out.append(int(m.group(1)))
    return out


class _Messages:
    def create(self, model, max_tokens, system, messages, tools=None, **_ignored):
        user = _text(messages)
        task = user.split("YOUR TASK NOW:", 1)[-1]
        me = re.search(r"You are (the MODERATOR|[^.]+)\.", user)
        step = len(messages)             # 1 = first call of this floor
        results = _last_results(messages)
        done = lambda s: _resp([_use("done", {"summary": s})])
        if not tools:
            return _resp([SimpleNamespace(type="text", text="## 1. Bugs de CASTLE\nno observé ninguno (fake)")], "end_turn")
        if step > 1 and not any(k in task for k in ("ACTION PHASE", "MACEDONIAN DYNASTY result", "WINTER")):
            return done("fake: finished")
        if "YOUR DECISION" in task and "BATTLE OF CIVITATE" in task:
            return done("DECLINE: fake")
        if "BATTLE OF CIVITATE" in task:
            return _resp([_use("castle_post", {"path": "/pip/turn1/civitate", "body": {"outcome": "C"}})]) if step == 1 else done("C")
        if "SECRET NEGOTIATION" in task:
            other = re.search(r"with ([^(]+) \(", task).group(1).strip()
            key = {"Seljuks": "seljuk", "Byzantium": "byzantium", "Holy Roman Empire": "hre", "Normandy": "normandy",
                   "Papacy": "papacy"}.get(other.split(" (")[0], "papacy")
            return _resp([_use("send_private", {"to": key, "text": "Peace this turn?"}), _use("done", {"summary": "FINAL: peace"})])
        if "LIMITED DIPLOMACY" in task and "Accept or decline" in task:
            items = [int(x) for x in re.findall(r'"id": (\d+)', task)]
            fac = re.search(r'"faction": "(\w+)"', task.split("respond'", 1)[1]).group(1)
            return _resp([_use("castle_post", {"path": "/pip/turn1/respond", "body": {"faction": fac, "item_id": i, "accept": True}}) for i in items]
                         + [_use("done", {"summary": "answered"})])
        if "LIMITED DIPLOMACY" in task and "announcer" in task:
            fac = re.search(r'"faction": "(\w+)"', task).group(1)
            return _resp([_use("castle_post", {"path": "/pip/turn1/announce", "body": {"faction": fac, "text": "Peace this turn"}}),
                          _use("castle_post", {"path": "/pip/turn1/close-diplo", "body": {"faction": fac}}),
                          _use("done", {"summary": "announced"})])
        if "MACEDONIAN DYNASTY tie" in task:
            w = re.search(r'"tie": \["(\w+)"', task)
            return _resp([_use("castle_post", {"path": "/pip/turn1/macedonian/tiebreak", "body": {"winner": w.group(1) if w else "normandy"}}),
                          _use("done", {"summary": "tiebreak"})])
        if "MACEDONIAN DYNASTY" in task and "commit" in task.lower() and "result" not in task:
            fac = re.search(r'"faction": "(\w+)"', task).group(1)
            return _resp([_use("castle_post", {"path": "/pip/turn1/macedonian/commit",
                                               "body": {"faction": fac, "card_instance_id": _hand_iids(user)[0]}}),
                          _use("done", {"summary": "committed"})])
        if "MACEDONIAN DYNASTY result" in task:
            if step == 1:
                return _resp([_use("castle_get", {"path": "/pip/turn1/gift-options"})])
            if step == 3:
                iid = re.search(r'"instance_id": (\d+)', results[0] if results else "")
                if iid:
                    return _resp([_use("castle_post", {"path": "/pip/turn1/macedonian/gift", "body": {"card_instance_id": int(iid.group(1))}})])
            return done("gift handled")
        if "SPRING DEPLOYMENT (" in task and "Byzantium" in (me.group(1) if me else ""):
            return _resp([_use("edit_board", {"reason": "Spring deployment", "ops": [
                {"op": "move", "power": "byzantium", "kind": "troops", "ttype": "R", "from": "constantinople", "to": "adrianopolis", "count": 1}]}),
                _use("done", {"summary": "deployed"})])
        if "EDICT PHASE" in task and "submit" in task:
            fac = re.search(r'params \{"faction": "(\w+)"\}', task).group(1)
            return _resp([_use("castle_post", {"path": "/pip/edicts/submit", "body": {"card_instance_id": _hand_iids(user)[0]},
                                               "params": {"faction": fac}}), _use("done", {"summary": "edict submitted"})])
        if "EDICT RESOLUTION" in task:
            if "cancellation" in task:
                subs = json.loads(task.split("Revealed edicts:", 1)[1].strip().split("... [truncated")[0])
                mine = me.group(1) if me else ""
                target = next((s["id"] for s in subs if not s.get("is_cancel") and s.get("faction", "") not in mine.lower()), subs[0]["id"])
                return _resp([_use("castle_post", {"path": "/pip/edicts/cancel", "body": {"target_submission_id": target, "restore": False}}),
                              _use("done", {"summary": "cancelled"})])
            return _resp([_use("castle_post", {"path": "/pip/edicts/play-current", "body": {"notes": "fake"}}), _use("done", {"summary": "played"})])
        if "ACTION PHASE" in task:
            iids = _hand_iids(user, include_home=True)
            if step == 1:
                if iids:
                    return _resp([_use("play_card", {"instance_id": iids[0], "play_type": "ops", "notes": "fake CP"})])
                return _resp([_use("pass_turn", {})])
            if results and "REFUSED" in results[0] and "event" in results[0] and iids and step == 3:
                return _resp([_use("play_card", {"instance_id": iids[0], "play_type": "event", "notes": "fake event"})])
            if results and "must" in results[0].lower() and "pass" not in results[0].lower():
                return done("could not play")
            return done("impulse done")
        if "public round of" in task:
            fac = re.search(r"public round of (.+?) \(order:", task).group(1).strip()
            key = {"Seljuks": "seljuk", "Byzantium": "byzantium", "Holy Roman Empire": "hre", "Normandy": "normandy",
                   "Papacy": "papacy"}[fac.split(" (")[0]]
            pend = [int(x) for x in re.findall(r'"id": (\d+)', task.split("Then you may", 1)[0])]
            calls = [_use("castle_post", {"path": f"/diplomacy/proposals/{i}/respond", "body": {"accept": True}}) for i in pend]
            if key == "seljuk":
                calls.append(_use("castle_post", {"path": "/diplomacy/propose",
                                                  "body": {"from_faction": key, "to_faction": "papacy", "text": "Peace (fake)"}}))
            if key != "papacy":
                calls.append(_use("castle_post", {"path": "/diplomacy/end-round"}))
            return _resp(calls + [_use("done", {"summary": "diplomacy round done"})])
        if "ROMANOS IV accession" in task:
            fac = re.search(r'"faction": "(\w+)"', task.split("romanos/pick", 1)[1]).group(1)
            keys = json.loads(re.search(r"Eligible keys: (\[.*?\])", task).group(1))
            return _resp([_use("castle_post", {"path": "/pip/romanos/pick", "body": {"faction": fac, "city": keys[0] if keys else "nicaea"}}),
                          _use("done", {"summary": "picked"})])
        if "PAPAL ELECTION" in task:
            cand = re.search(r'"candidates": \["(\w+)"', task)
            return _resp([_use("castle_post", {"path": "/pip/conclave/choose", "body": {"pope_key": cand.group(1)}}),
                          _use("done", {"summary": "pope chosen"})])
        if "PAPAL CONCLAVE (reformed): you rolled" in task:
            n = int(re.search(r"you rolled (\d+) vote", task).group(1))
            cand = re.search(r"candidates \['(\w+)'", task).group(1)
            fac = re.search(r'"power": "(\w+)"', task).group(1)
            return _resp([_use("castle_post", {"path": "/pip/conclave/assign", "body": {"power": fac, "allocation": {cand: n}}}),
                          _use("done", {"summary": "votes assigned"})])
        if "Simoniac Conclave: decide" in task:
            fac = re.search(r'"power": "(\w+)"', task).group(1)
            return _resp([_use("castle_post", {"path": "/pip/conclave/declare", "body": {"power": fac, "count": 0}}),
                          _use("done", {"summary": "no discards"})])
        if "WINTER PHASE" in task:
            if step == 1 and os.getenv("PLAYTEST_FAKE_SKIP_ADVANCE"):   # test: a moderator that never advances
                return done("winter chores done")
            if step == 1:
                return _resp([_use("castle_post", {"path": "/advance-turn"})])
            if step == 3:
                return _resp([_use("castle_get", {"path": ""})])
            if step == 5:
                cand = re.search(r'"candidates": \[\{[^}]*"key": "(\w+)"', results[0] if results else "") or \
                       re.search(r'"candidates": \["(\w+)"', results[0] if results else "")
                if cand:
                    return _resp([_use("castle_post", {"path": "/pip/conclave/choose", "body": {"pope_key": cand.group(1)}})])
            return done("winter done")
        return done("fake: nothing to do")


class FakeClient:
    def __init__(self):
        self.messages = _Messages()

"""Compare what the old and the new code answer, and classify each difference.

A difference is ``expected`` only when a rule in KNOWN_CHANGES says so, with
its reason; everything else ``needs review``. Server errors on the new side
are ``error``. Keep the rules narrow: a rule that matches too much hides the
change it should have shown.
"""
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from capture import ENDPOINTS

EXPECTED, REVIEW, ERROR = "expected", "review", "error"
_MISSING = object()


# ── Structural diff ──────────────────────────────────────────────────────────

def _is_id_list(x) -> bool:
    return (isinstance(x, list) and x and all(isinstance(e, dict) and "id" in e for e in x)
            and len({repr(e["id"]) for e in x}) == len(x))


def diff(a: Any, b: Any, path: str = "") -> List[dict]:
    """Every difference between two JSON values, as {path, kind, old, new}.
    kind: changed | added (only in new) | removed (only in old) | order.
    Lists of objects with an "id" are matched by id; ``path`` uses [id=N]."""
    out: List[dict] = []
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b), key=str):
            p = f"{path}.{k}" if path else str(k)
            if k not in b:
                out.append({"path": p, "kind": "removed", "old": a[k], "new": None})
            elif k not in a:
                out.append({"path": p, "kind": "added", "old": None, "new": b[k]})
            else:
                out.extend(diff(a[k], b[k], p))
        return out
    if _is_id_list(a) and _is_id_list(b):
        ia = {repr(e["id"]): e for e in a}
        ib = {repr(e["id"]): e for e in b}
        for k, e in ia.items():
            p = f"{path}[id={k}]"
            if k not in ib:
                out.append({"path": p, "kind": "removed", "old": e, "new": None})
            else:
                out.extend(diff(e, ib[k], p))
        for k, e in ib.items():
            if k not in ia:
                out.append({"path": f"{path}[id={k}]", "kind": "added", "old": None, "new": e})
        common_a = [repr(e["id"]) for e in a if repr(e["id"]) in ib]
        common_b = [repr(e["id"]) for e in b if repr(e["id"]) in ia]
        if common_a != common_b:
            out.append({"path": path, "kind": "order", "old": common_a, "new": common_b})
        return out
    if isinstance(a, list) and isinstance(b, list):
        for i in range(max(len(a), len(b))):
            p = f"{path}[{i}]"
            if i >= len(b):
                out.append({"path": p, "kind": "removed", "old": a[i], "new": None})
            elif i >= len(a):
                out.append({"path": p, "kind": "added", "old": None, "new": b[i]})
            else:
                out.extend(diff(a[i], b[i], p))
        return out
    if a != b or isinstance(a, bool) != isinstance(b, bool):     # in Python 1 == True; in JSON not
        out.append({"path": path, "kind": "changed", "old": a, "new": b})
    return out


def pattern(path: str) -> str:
    """The path with ids and indexes generalised: log[id=12].action_data -> log[*].action_data"""
    return re.sub(r"\[(id=)?[^\]]*\]", "[*]", path)


# ── Known changes ────────────────────────────────────────────────────────────

@dataclass
class Rule:
    id: str
    reason: str
    endpoint: str = "*"                      # endpoint name, or "*"
    path: str = ".*"                         # regex on the generalised path (fullmatch)
    kinds: tuple = ("changed", "added", "removed", "order", "status")
    when: Optional[Callable[[dict, dict], bool]] = None   # (difference, context) -> bool
    cls: str = EXPECTED
    _rx: Any = field(default=None, repr=False)

    def matches(self, endpoint: str, d: dict, ctx: dict) -> bool:
        if self.endpoint != "*" and self.endpoint != endpoint:
            return False
        if d["kind"] not in self.kinds:
            return False
        if self._rx is None:
            self._rx = re.compile(self.path)
        if not self._rx.fullmatch(pattern(d["path"])):
            return False
        return self.when(d, ctx) if self.when else True


# Fields and values the new code is known to answer differently, each with why.
# Every one of them was seen on the fixture and checked against the commit that
# introduced it (git log origin/main..develop).
KNOWN_CHANGES: List[Rule] = [
    Rule("players_ordered_by_id", endpoint="game", path=r"players", kinds=("order",),
         reason="The players of a game come in id order (f2379fe, 12 Nov 2026: cards are dealt walking the "
                "players, so their order must not depend on how Postgres returns the rows). Same players, "
                "same values; the SPA sorts them by faction anyway."),
    Rule("players_ordered_by_id_lists", endpoint="my_games", path=r"\[\*\]\.players", kinds=("order",),
         reason="As players_ordered_by_id, in the My Games list."),
    Rule("log_hides_show_recipient", endpoint="log", path=r"\[\*\]\.action_data\.(to_user_id|to_faction)",
         kinds=("removed",),
         reason="Shown cards: the journal is the same for everyone; who a card or hand was shown to is in its "
                "own panel (/shown-cards), seen only by the two players and the moderator (6333257, df84778)."),
    Rule("sync_token", endpoint="game", path=r"sync_token", kinds=("changed",),
         reason="Auto-refresh fingerprint (turn, status, last journal entry, game_variables, players): it "
                "changes when anything it hashes changes, and those differences are listed on their own. "
                "Open tabs refresh once after the release."),
    Rule("sync_token_endpoint", endpoint="sync_token", path=r"token", kinds=("changed",),
         reason="Same fingerprint as game.sync_token, served by /sync-token."),
]


def classify(endpoint: str, d: dict, ctx: dict) -> dict:
    for r in KNOWN_CHANGES:
        if r.matches(endpoint, d, ctx):
            return {**d, "class": r.cls, "rule": r.id}
    return {**d, "class": REVIEW, "rule": None}


# ── Per game ─────────────────────────────────────────────────────────────────

def compare_game(gid: str, old: Dict[str, dict], new: Dict[str, dict], game: dict) -> dict:
    """old/new: {seat_key: {endpoint: response}}. Returns the classified
    differences and the errors of one game."""
    diffs: List[dict] = []
    errors: List[dict] = []
    new_only = {e.name for e in ENDPOINTS if e.new_only}
    ctx = {"game": game}
    for seat in sorted(set(old) | set(new)):
        o, n = old.get(seat, {}), new.get(seat, {})
        for ep in sorted(set(o) | set(n)):
            ro, rn = o.get(ep), n.get(ep)
            if rn is not None and (rn.get("status") is None or rn["status"] >= 500):
                errors.append({"seat": seat, "endpoint": ep, "status": rn.get("status"),
                               "detail": str(rn.get("error") or rn.get("body"))[:500]})
                continue
            if ep in new_only or ro is None or rn is None:
                continue
            if ro.get("status") != rn.get("status"):
                d = {"path": "<status>", "kind": "status", "old": ro.get("status"), "new": rn.get("status")}
                diffs.append({**classify(ep, d, ctx), "seat": seat, "endpoint": ep})
                continue
            for d in diff(ro.get("body"), rn.get("body")):
                diffs.append({**classify(ep, d, ctx), "seat": seat, "endpoint": ep})
    return {"diffs": diffs, "errors": errors}


def summarize(diffs: List[dict], max_examples: int = 3) -> List[dict]:
    """Group differences by (class, endpoint, generalised path, kind, rule)."""
    groups: Dict[tuple, dict] = {}
    for d in diffs:
        k = (d["class"], d["endpoint"], pattern(d["path"]), d["kind"], d["rule"])
        g = groups.setdefault(k, {"class": k[0], "endpoint": k[1], "path": k[2], "kind": k[3], "rule": k[4],
                                  "count": 0, "seats": set(), "examples": []})
        g["count"] += 1
        g["seats"].add(d["seat"])
        if len(g["examples"]) < max_examples:
            g["examples"].append({"seat": d["seat"], "path": d["path"], "old": d["old"], "new": d["new"]})
    out = []
    for g in groups.values():
        g["seats"] = sorted(g["seats"])
        out.append(g)
    order = {ERROR: 0, REVIEW: 1, EXPECTED: 2}
    return sorted(out, key=lambda g: (order[g["class"]], g["endpoint"], g["path"]))


def rules_used(groups: List[dict]) -> Dict[str, str]:
    ids = {g["rule"] for g in groups if g["rule"]}
    return {r.id: r.reason for r in KNOWN_CHANGES if r.id in ids}

"""Three-way merge for CASTLE board state (game_variables).

Why this exists
---------------
Each PIP panel (map, trade, diplomacy, VP, …) keeps a local copy of one
game_variables key and saves the WHOLE key when the player edits it. The server
used to apply it as ``{**old, **new}``: last writer wins. A player whose tab had
been open for half an hour would, on their next click, overwrite every change
the table had made in the meantime with their stale copy.

The fix: a save now also carries ``base`` — the value the client's copy was
derived from. ``merge3(base, mine, theirs)`` works out what THIS player changed
(base → mine) and applies only that onto the current server value (theirs).
Everybody else's work survives.

Semantics
---------
* Unchanged on one side → take the other side.
* Dicts merge key by key, recursively (one player edits Hungary, another edits
  Poland: both land).
* Lists merge as multisets: items this player removed are removed from theirs,
  items they added are appended. Order is kept from theirs.
* A true conflict (both changed the same scalar differently) → ``mine`` wins:
  it is the action being applied now, by a player who just saw the value.

``pip_markers`` gets a smarter list merge (see ``merge_markers``): markers that
have an identity (a leader, a city's control marker, a status marker) are
merged per identity, field by field; fungible stacks (troops, ships) are
expanded into single units first, so "move 1 of 3" composes with "add 2".
"""
from collections import Counter
import json
from typing import Any, Callable, Dict, List, Optional, Tuple

MISSING: Any = object()   # "key absent", distinct from an explicit None


def _canon(x: Any) -> str:
    # Canonical JSON: distinguishes True from 1 (Python's == does not) and
    # makes dict comparison order-independent.
    return json.dumps(x, sort_keys=True, separators=(",", ":"), default=str)


def _eq(a: Any, b: Any) -> bool:
    if a is MISSING or b is MISSING:
        return a is b
    return _canon(a) == _canon(b)


def merge3(base: Any, mine: Any, theirs: Any) -> Any:
    """Apply the change base → mine onto theirs. May return MISSING (deleted)."""
    if _eq(mine, base):
        return theirs
    if _eq(theirs, base):
        return mine
    if _eq(mine, theirs):
        return mine
    if all(isinstance(v, dict) for v in (base, mine, theirs)):
        return _merge_dict(base, mine, theirs)
    if all(isinstance(v, list) for v in (base, mine, theirs)):
        return merge_list(base, mine, theirs)
    # A key that didn't exist at base but now exists on both sides as dicts
    # (both players created it independently): merge against an empty base.
    if base is MISSING and isinstance(mine, dict) and isinstance(theirs, dict):
        return _merge_dict({}, mine, theirs)
    if base is MISSING and isinstance(mine, list) and isinstance(theirs, list):
        return merge_list([], mine, theirs)
    return mine   # genuine conflict on the same value — the current action wins


def _merge_dict(base: dict, mine: dict, theirs: dict) -> dict:
    out: Dict[str, Any] = {}
    keys = list(theirs.keys()) + [k for k in mine.keys() if k not in theirs]
    keys += [k for k in base.keys() if k not in theirs and k not in mine]
    for k in keys:
        r = merge3(base.get(k, MISSING), mine.get(k, MISSING), theirs.get(k, MISSING))
        if r is not MISSING:
            out[k] = r
    return out


def merge_list(base: list, mine: list, theirs: list) -> list:
    """Multiset merge: theirs, minus what I removed, plus what I added."""
    cb, cm = Counter(map(_canon, base)), Counter(map(_canon, mine))
    removed, added = cb - cm, cm - cb
    out = []
    for item in theirs:
        k = _canon(item)
        if removed[k] > 0:          # I removed it (and it is still there): drop
            removed[k] -= 1
            continue
        out.append(item)
    for item in mine:               # append my additions, in my order
        k = _canon(item)
        if added[k] > 0:
            added[k] -= 1
            out.append(item)
    return out


# ── pip_markers ───────────────────────────────────────────────────────────────

_STATUS_KINDS = frozenset({
    "unrest", "plunder", "madrasa", "cathedral", "plague", "fortification",
})
_STACK_KINDS = frozenset({"troops", "ship"})


def _marker_identity(m: Any) -> Optional[Tuple]:
    """A stable identity for markers that are one-of-a-kind; None = fungible.

    Leaders are unique by name (they can move, defect, be excommunicated);
    a city has at most one control marker and one of each status marker."""
    if not isinstance(m, dict):
        return None
    kind = m.get("kind")
    if kind in ("leader", "naval_leader") and m.get("name"):
        return ("leader", m.get("name"))
    if kind == "control" and m.get("city"):
        return ("control", m.get("city"))
    if kind in _STATUS_KINDS and m.get("city"):
        return ("status", kind, m.get("city"), m.get("power"))
    return None


def _stack_key(m: dict) -> Tuple:
    # Mirrors _pipConsolidateMarkers in castle-app.js.
    if m.get("kind") == "troops":
        return ("t", m.get("city"), m.get("power"), m.get("ttype"))
    return ("s", m.get("city"), m.get("power"), m.get("unit") or "SQ", m.get("loanedTo") or "")


def _expand(markers: List[Any]) -> List[Any]:
    """Split every troop/ship stack into single units (count 1), so a diff
    between two board states counts units moved, not whole stacks."""
    out = []
    for m in markers:
        if isinstance(m, dict) and m.get("kind") in _STACK_KINDS:
            n = int(m.get("count") or 0)
            unit = {**m, "count": 1}
            out.extend(dict(unit) for _ in range(max(0, n)))
        else:
            out.append(m)
    return out


def consolidate(markers: List[Any]) -> List[Any]:
    """One stack per (place, power, type) — same rule as the client, so the
    stored board keeps exactly the shape it has always had."""
    out: List[Any] = []
    seen: Dict[Tuple, int] = {}
    for m in markers:
        if isinstance(m, dict) and m.get("kind") in _STACK_KINDS:
            k = _stack_key(m)
            if k in seen:
                cur = out[seen[k]]
                cur["count"] = int(cur.get("count") or 0) + int(m.get("count") or 0)
                continue
            seen[k] = len(out)
            out.append(dict(m))
        else:
            out.append(m)
    return [m for m in out
            if not (isinstance(m, dict) and m.get("kind") in _STACK_KINDS
                    and int(m.get("count") or 0) <= 0)]


def merge_markers(base: list, mine: list, theirs: list) -> list:
    """Three-way merge of the PIP board's marker list.

    * Identified markers (leaders, control, status) merge per identity and
      field by field: one player moves a leader while another excommunicates
      him → he ends up moved AND excommunicated. Two players moving the same
      leader to different places → the current action wins; never two copies.
    * Fungible stacks are expanded to single units and merged as a multiset,
      then re-consolidated.
    """
    if not all(isinstance(v, list) for v in (base, mine, theirs)):
        return merge3(base, mine, theirs)

    def split(lst):
        ids: Dict[Tuple, Any] = {}
        dup: set = set()
        rest = []
        for m in lst:
            ident = _marker_identity(m)
            if ident is None:
                rest.append(m)
            elif ident in ids:
                dup.add(ident)      # duplicate identity: treat the extras as fungible
                rest.append(m)
            else:
                ids[ident] = m
        return ids, rest, dup

    ib, rb, db_ = split(base)
    im, rm, dm = split(mine)
    it, rt, dt = split(theirs)
    # An identity duplicated anywhere can't be tracked one-to-one: fall back
    # to multiset for all of its copies, on every side.
    dups = db_ | dm | dt
    for ids, rest in ((ib, rb), (im, rm), (it, rt)):
        for ident in [i for i in ids if i in dups]:
            rest.append(ids.pop(ident))

    out: List[Any] = []
    order = list(it.keys()) + [i for i in im if i not in it] + [i for i in ib if i not in it and i not in im]
    for ident in order:
        r = merge3(ib.get(ident, MISSING), im.get(ident, MISSING), it.get(ident, MISSING))
        if r is not MISSING:
            out.append(r)

    fungible = merge_list(_expand(rb), _expand(rm), _expand(rt))
    return consolidate(out + fungible)


# Keys whose lists need marker-aware merging. Everything else: generic merge3.
_KEY_MERGERS: Dict[str, Callable[[Any, Any, Any], Any]] = {
    "pip_markers": merge_markers,
}


def merge_variable(key: str, base: Any, mine: Any, theirs: Any) -> Any:
    """Merge one game_variables key. Returns MISSING when the key should be
    removed."""
    # The client sends null when the key didn't exist where it started from.
    if base is None and isinstance(mine, dict):
        base = {} if theirs is not MISSING else MISSING
    elif base is None and isinstance(mine, list):
        base = [] if theirs is not MISSING else MISSING
    fn = _KEY_MERGERS.get(key)
    if fn is not None and not _eq(mine, base) and not _eq(theirs, base):
        return fn(base, mine, theirs)
    return merge3(base, mine, theirs)

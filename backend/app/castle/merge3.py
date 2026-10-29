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

Genuine conflicts — FIRST change wins
-------------------------------------
When both sides changed the same thing differently, the value already stored
(``theirs``) is kept and the incoming change is rejected and REPORTED, so the
client can tell the player who just acted. Rationale: in a conflict the incoming
player by definition did NOT see the current value — their base is outdated —
so their change was decided on a board that no longer exists. And the player
who loses a change is then the one looking at the screen right now, who can
redo it with the right information; under "last wins" the loser would be the
earlier player, who may never find out.

The same rule covers changes whose ORIGIN has vanished: moving a unit that is
no longer there, or editing a list entry someone else already changed. Applying
the "add" half without the "remove" half would conjure a unit (or a duplicate
VP entry) out of nothing, so such a change is rejected as a conflict too.

``pip_markers`` gets a smarter merge (see ``merge_markers``): markers with an
identity (a leader, a city's control marker, a status marker) merge per
identity, field by field; fungible stacks (troops, ships) are expanded into
single units first, so "move 1 of 3" composes with "add 2".
"""
from collections import Counter
import json
from typing import Any, Callable, Dict, List, Optional, Tuple

MISSING: Any = object()   # "key absent", distinct from an explicit None

# Human labels for conflict reports, per game_variables key.
_KEY_LABELS = {
    "pip_markers": "Map", "pip_trade": "Trade", "pip_reforms": "Reforms",
    "pip_vp_store": "VP", "pip_excom": "Excommunication VP",
    "pip_card_markers": "Card markers", "pip_minors": "Minor powers",
    "pip_religion": "Religion", "pip_diplomacy": "Diplomacy",
    "pip_norman": "Norman conquest", "pip_abbeys": "Abbeys",
    "pip_stems": "Stem duchies", "pip_flags": "Game flags",
    "pip_dungeons": "Dungeons", "pip_leaders_entered": "Leaders entered",
    "pip_pope_seated": "Seated Pope", "ruler_modifiers": "Ruler modifiers",
}


def _canon(x: Any) -> str:
    # Canonical JSON: distinguishes True from 1 (Python's == does not) and
    # makes dict comparison order-independent.
    return json.dumps(x, sort_keys=True, separators=(",", ":"), default=str)


def _eq(a: Any, b: Any) -> bool:
    if a is MISSING or b is MISSING:
        return a is b
    return _canon(a) == _canon(b)


def _note(conf: Optional[list], label: str) -> None:
    if conf is not None and label not in conf:
        conf.append(label)


def _path_label(path: Tuple) -> str:
    return " › ".join(str(p) for p in path) if path else "value"


def merge3(base: Any, mine: Any, theirs: Any,
           conf: Optional[list] = None, path: Tuple = ()) -> Any:
    """Apply the change base → mine onto theirs. May return MISSING (deleted).
    Genuine conflicts keep theirs and are appended to ``conf``."""
    if _eq(mine, base):
        return theirs
    if _eq(theirs, base):
        return mine
    if _eq(mine, theirs):
        return mine
    if all(isinstance(v, dict) for v in (base, mine, theirs)):
        return _merge_dict(base, mine, theirs, conf, path)
    if all(isinstance(v, list) for v in (base, mine, theirs)):
        return merge_list(base, mine, theirs, conf, path)
    # A key that didn't exist at base but now exists on both sides as dicts
    # (both players created it independently): merge against an empty base.
    if base is MISSING and isinstance(mine, dict) and isinstance(theirs, dict):
        return _merge_dict({}, mine, theirs, conf, path)
    if base is MISSING and isinstance(mine, list) and isinstance(theirs, list):
        return merge_list([], mine, theirs, conf, path)
    # Both changed the same value differently (or one deleted what the other
    # changed): the change that got there first stands.
    _note(conf, _path_label(path))
    return theirs


def _merge_dict(base: dict, mine: dict, theirs: dict,
                conf: Optional[list], path: Tuple) -> dict:
    out: Dict[str, Any] = {}
    keys = list(theirs.keys()) + [k for k in mine.keys() if k not in theirs]
    keys += [k for k in base.keys() if k not in theirs and k not in mine]
    for k in keys:
        r = merge3(base.get(k, MISSING), mine.get(k, MISSING), theirs.get(k, MISSING),
                   conf, path + (k,))
        if r is not MISSING:
            out[k] = r
    return out


def merge_list(base: list, mine: list, theirs: list,
               conf: Optional[list] = None, path: Tuple = ()) -> list:
    """Multiset merge: theirs, minus what I removed, plus what I added.

    If something I removed is already gone from theirs AND I also added
    something, my change was (at least partly) an edit or a move of an item
    that no longer exists — applying only the "add" half would duplicate it.
    That is a conflict: theirs stands and the change is reported. Pure
    removals of already-removed items, or pure additions, are always safe."""
    cb, cm = Counter(map(_canon, base)), Counter(map(_canon, mine))
    removed, added = cb - cm, cm - cb
    out, unapplied = [], 0
    pending = Counter(removed)
    present = Counter(map(_canon, theirs))
    for k, n in removed.items():
        unapplied += max(0, n - present[k])
    if unapplied and sum(added.values()):
        _note(conf, _path_label(path))
        return list(theirs)
    for item in theirs:
        k = _canon(item)
        if pending[k] > 0:          # I removed it (and it is still there): drop
            pending[k] -= 1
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
    "unrest", "plunder", "madrasa", "cathedral", "plague", "fortification", "hospital",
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


def _identity_label(ident: Tuple) -> str:
    if ident[0] == "leader":
        return f"{ident[1]} (leader)"
    if ident[0] == "control":
        return f"control of {ident[1]}"
    return f"{ident[1]} at {ident[2]}"


def _unit_class(m: Any) -> Tuple:
    """Units that may be moved into one another: same owner and type. The
    location and a ship's loan are what a move or a loan changes."""
    if isinstance(m, dict) and m.get("kind") == "troops":
        return ("troops", m.get("power"), m.get("ttype"))
    if isinstance(m, dict) and m.get("kind") == "ship":
        return ("ship", m.get("power"), m.get("unit") or "SQ")
    return ("other",)


def _class_label(cls: Tuple) -> str:
    if cls[0] == "troops":
        return f"{cls[1]} {cls[2]} units"
    if cls[0] == "ship":
        return f"{cls[1]} ships"
    return "other markers"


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


def merge_markers(base: list, mine: list, theirs: list,
                  conf: Optional[list] = None) -> list:
    """Three-way merge of the PIP board's marker list.

    * Identified markers (leaders, control, status) merge per identity and
      field by field: one player moves a leader while another excommunicates
      him → he ends up moved AND excommunicated. Two players moving the same
      leader → the first move stands, the second is reported; a leader that
      was captured (removed) is never brought back by a stale move.
    * Fungible stacks are expanded to single units and merged per class
      (owner + unit type), then re-consolidated. Moving units that are no
      longer there is rejected for that class rather than creating them.
    """
    if not all(isinstance(v, list) for v in (base, mine, theirs)):
        return merge3(base, mine, theirs, conf, ("Map",))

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
        sub: list = []
        r = merge3(ib.get(ident, MISSING), im.get(ident, MISSING), it.get(ident, MISSING), sub)
        if sub:
            _note(conf, "Map › " + _identity_label(ident))
        if r is not MISSING:
            out.append(r)

    # Fungible units, merged per class so a move of vanished units is caught.
    xb, xm, xt = _expand(rb), _expand(rm), _expand(rt)
    classes = []
    for lst in (xt, xm, xb):
        for m in lst:
            c = _unit_class(m)
            if c not in classes:
                classes.append(c)
    fungible: List[Any] = []
    for c in classes:
        sub = []
        merged = merge_list([m for m in xb if _unit_class(m) == c],
                            [m for m in xm if _unit_class(m) == c],
                            [m for m in xt if _unit_class(m) == c], sub)
        if sub:
            _note(conf, "Map › " + _class_label(c))
        fungible.extend(merged)
    return consolidate(out + fungible)


# Keys whose lists need marker-aware merging. Everything else: generic merge3.
_KEY_MERGERS: Dict[str, Callable[..., Any]] = {
    "pip_markers": merge_markers,
}


def merge_variable(key: str, base: Any, mine: Any, theirs: Any,
                   conf: Optional[list] = None) -> Any:
    """Merge one game_variables key. Returns MISSING when the key should be
    removed. Rejected (conflicting) changes are appended to ``conf`` as
    human-readable labels."""
    # "Nothing" is nothing: an absent key, null, {} and [] mean the same to the
    # game (it reads `gv.x || {}` everywhere), and JSON can't say "absent", so
    # the client sends null — or its own empty default — for a key that didn't
    # exist where it started. Without this, the very first write of any key
    # (the seated Pope, the first game flag, …) looked like a conflict.
    def _nothing(x):
        return x is MISSING or x is None or (isinstance(x, (dict, list)) and not x)
    if _nothing(base) and _nothing(theirs):
        base = theirs               # both empty: the incoming value simply applies
    # A null base against a value someone else has since created: merge
    # against an empty container of the same kind.
    elif base is None and isinstance(mine, dict):
        base = {}
    elif base is None and isinstance(mine, list):
        base = []
    fn = _KEY_MERGERS.get(key)
    if fn is not None and not _eq(mine, base) and not _eq(theirs, base):
        return fn(base, mine, theirs, conf)
    label = _KEY_LABELS.get(key, key)
    sub: list = []
    r = merge3(base, mine, theirs, sub, ())
    for s in sub:
        _note(conf, label if s == "value" else f"{label} › {s}")
    return r

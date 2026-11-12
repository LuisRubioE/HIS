"""What a command actually changed in game_variables (docs/CASTLE_FASE0_DISENO.md, 5.3).

``diff_variables(before, after)`` returns a list of operations that turns
``before`` into ``after`` exactly; ``apply_effect(before, ops)`` replays them.

A board save sends the whole of a key such as ``tm_markers`` (20 to 30 KB)
for a single move. Storing that for every move would make castle_commands huge,
so the diff descends into large dicts key by key and splices large lists
(difflib on the canonical JSON of each item): one move becomes a few hundred
bytes. Small values are simply set whole.

Operations:
  {"op": "set",    "path": [k, ...], "value": v}
  {"op": "del",    "path": [k, ...]}
  {"op": "splice", "path": [k, ...], "at": i, "del": n, "ins": [items]}
    (``at`` is an index of the list as it was before; splices of one list are
    listed in ascending order and replayed from the last to the first.)
"""
import copy
import difflib
from typing import Any, List

from .fingerprint import canonical

SMALL_BYTES = 512


def _eq(a: Any, b: Any) -> bool:
    return canonical(a) == canonical(b)


def _diff(a: Any, b: Any, path: list, ops: list, top: bool = False) -> None:
    if not top and _eq(a, b):
        return
    if isinstance(a, dict) and isinstance(b, dict) and (top or len(canonical(b)) > SMALL_BYTES):
        for k in sorted(set(a) | set(b), key=str):
            if k not in b:
                ops.append({"op": "del", "path": path + [k]})
            elif k not in a:
                ops.append({"op": "set", "path": path + [k], "value": b[k]})
            elif not _eq(a[k], b[k]):
                _diff(a[k], b[k], path + [k], ops)
        return
    if isinstance(a, list) and isinstance(b, list) and len(canonical(b)) > SMALL_BYTES:
        ca = [canonical(x) for x in a]
        cb = [canonical(x) for x in b]
        sm = difflib.SequenceMatcher(None, ca, cb, autojunk=False)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal":
                continue
            ops.append({"op": "splice", "path": list(path), "at": i1, "del": i2 - i1, "ins": b[j1:j2]})
        return
    ops.append({"op": "set", "path": list(path), "value": b})


def diff_variables(before: Any, after: Any) -> List[dict]:
    ops: List[dict] = []
    _diff(before if isinstance(before, dict) else {}, after if isinstance(after, dict) else {},
          [], ops, top=True)
    return ops


def _walk(doc: Any, path: list) -> Any:
    for k in path:
        doc = doc[k]
    return doc


def apply_effect(before: Any, ops: List[dict]) -> Any:
    """Replay ``ops`` on a copy of ``before``. Operations never overlap except
    splices of the same list, so replaying them all from the last to the
    first keeps every splice index valid."""
    doc = copy.deepcopy(before if isinstance(before, dict) else {})
    for op in reversed(ops):
        path = op["path"]
        if op["op"] == "splice":
            lst = _walk(doc, path)
            lst[op["at"]:op["at"] + op["del"]] = copy.deepcopy(op["ins"])
        elif op["op"] == "set":
            if not path:
                doc = copy.deepcopy(op["value"])
            else:
                _walk(doc, path[:-1])[path[-1]] = copy.deepcopy(op["value"])
        elif op["op"] == "del":
            _walk(doc, path[:-1]).pop(path[-1], None)
        else:
            raise ValueError(f"unknown effect op {op['op']!r}")
    return doc

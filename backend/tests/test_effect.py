"""castle/effect.py: the diff of game_variables replays exactly."""
import json
import random as _stdlib_random_for_fuzzing_only  # test data only, not game code

from app.castle.effect import apply_effect, diff_variables
from app.castle.fingerprint import canonical


def _marker(r, i):
    return {"kind": r.choice(["unit", "leader", "control", "status"]), "space": f"s{r.randint(0, 60)}",
            "ctype": r.choice(["inf", "cav", "reg"]), "v": r.randint(1, 6), "n": i}


def _board(r, n=120):
    return {
        "tm_markers": [_marker(r, i) for i in range(n)],
        "tm_vp": {p: r.randint(0, 20) for p in ("muslim", "portugal", "spain", "france")},
        "tm_dipl": {"turn": 3, "segment": "war", "done": {f"k{i}": {"x": i} for i in range(40)}},
        "flag": True,
    }


def _mutate(r, b):
    b = json.loads(json.dumps(b))
    for _ in range(r.randint(1, 6)):
        k = r.random()
        ms = b["tm_markers"]
        if k < 0.3 and ms:
            ms.pop(r.randrange(len(ms)))
        elif k < 0.55:
            ms.insert(r.randrange(len(ms) + 1), _marker(r, 999))
        elif k < 0.7 and ms:
            ms[r.randrange(len(ms))]["space"] = "moved"
        elif k < 0.8:
            b["tm_vp"]["spain"] += 1
        elif k < 0.9:
            b["tm_dipl"]["done"].pop(r.choice(sorted(b["tm_dipl"]["done"])), None)
            b["tm_dipl"]["done"]["new"] = {"y": 1}
        else:
            b.pop("flag", None)
            b["other"] = [1, 2, 3]
    return b


def test_roundtrip_fuzz():
    r = _stdlib_random_for_fuzzing_only.Random(7)
    for _ in range(300):
        a = _board(r)
        b = _mutate(r, a)
        ops = diff_variables(a, b)
        assert canonical(apply_effect(a, ops)) == canonical(b)


def test_one_move_is_small():
    r = _stdlib_random_for_fuzzing_only.Random(1)
    a = _board(r)
    b = json.loads(json.dumps(a))
    b["tm_markers"][17]["space"] = "granada"
    ops = diff_variables(a, b)
    assert len(canonical(ops)) < 400 < len(canonical(b["tm_markers"]))
    assert canonical(apply_effect(a, ops)) == canonical(b)


def test_no_change_no_ops_and_edge_cases():
    assert diff_variables({"a": 1}, {"a": 1}) == []
    assert apply_effect({}, diff_variables({}, {"x": {"y": [1]}})) == {"x": {"y": [1]}}
    assert apply_effect({"x": 1}, diff_variables({"x": 1}, {})) == {}
    assert apply_effect(None, diff_variables(None, {"k": "v"})) == {"k": "v"}

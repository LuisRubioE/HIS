"""TM moves on the server (castle/games/tm/moves.py; Phase 2, PR 4a). Until
now the page moved the pieces (tm-map.js finishMove). The page's own code,
run on 4 500 random boards and moves (2 103 of them made, the rest refused),
gave the same map, the same journal line and the same refusal, word for word;
200 of those cases stay here as a permanent check."""
import collections
import copy
import json
import pathlib

from app.castle import models as cm
from app.castle.deck_engine import _tm_board_def
from app.castle.games.tm import moves as M

HERE = pathlib.Path(__file__).resolve().parent
# the cases were recorded on the page before the box of counters set aside (set_aside.py)
INITIAL = [m for m in _tm_board_def()["initial"] if m.get("space") != "set_aside"]
key = lambda m: json.dumps(m, sort_keys=True)


def _apply(base, d):
    rc = collections.Counter(key(m) for m in d["remove"])
    out = []
    for m in base:
        if rc[key(m)] > 0:
            rc[key(m)] -= 1
            continue
        out.append(copy.deepcopy(m))
    return out + copy.deepcopy(d["add"])


def test_the_same_as_the_page():
    cases = json.loads((HERE / "data_tm_moves_page.json").read_text())
    assert len(cases) == 200
    for c in cases:
        ms = _apply(INITIAL, c["board"])
        gv = {"tm_board": True, "tm_markers": ms, "colonies": c["colonies"]}
        try:
            new, j = M.apply(gv, c["from"], c["to"], c["picks"], c["turn"])
        except M.MoveError as e:
            assert str(e) == c["err"]
            continue
        assert c["err"] is None
        after = _apply(ms, c["change"])
        assert sorted(map(key, new["tm_markers"])) == sorted(map(key, after))
        assert j["text"] == (c["log"][0] if c["log"] else None)


def test_the_route_moves_and_refuses(new_game, admin_api, db):
    g = new_game("tm")
    gid = g["id"]
    ms = copy.deepcopy(INITIAL)
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_board": True, "tm_markers": ms}})
    from app.castle.games.tm.spring import _cls
    m = next(x for x in ms if x.get("kind") == "unit" and x.get("space") == "lisbon")
    cls = _cls(m)
    total = sum(int(x.get("v") or 0) for x in ms if x.get("kind") == "unit" and x.get("space") == "lisbon" and _cls(x) == cls)
    r = admin_api("POST", f"/games/{gid}/tm/move", json={"from": "lisbon", "to": "santarem", "picks": [{"cls": cls, "n": total}]}).json()
    assert r["text"].startswith("⤳ Lisbon → ")
    db.expire_all()
    after = db.get(cm.CastleGame, gid).game_variables["tm_markers"]
    assert not any(x.get("kind") == "unit" and x.get("space") == "lisbon" and _cls(x) == cls for x in after)
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_move").count() == 1
    bad = admin_api("POST", f"/games/{gid}/tm/move", json={"from": "santarem", "to": "portuguese", "picks": [{"cls": cls, "n": 1}]}, ok=False)
    assert bad.status_code == 400


def test_an_overdrawn_class_still_moves_its_own_counters():
    """Losses beyond the pool leave a class overdrawn: no change can be made, yet
    the very counters of a stack still move (audit: a Portuguese battle could not
    close, every answer was refused for the pool split)."""
    from app.castle.games.tm import moves as mv, spring as sp
    cat = sp._d()["catalog"]
    ms = [{"kind": "unit", "space": "lisboa", "ctype": "portugal.inf.1", "v": 1, "face": "R"},
          {"kind": "unit", "space": "lisboa", "ctype": "portugal.inf.2", "v": 2, "face": "R"},
          {"kind": "unit", "space": "evora", "ctype": "portugal.inf.1", "v": 1, "face": "R"}]
    for ct, c in cat.items():
        if ct.startswith("portugal.inf."):
            ms += [{"kind": "unit", "space": "porto", "ctype": ct, "v": int(ct.rsplit(".", 1)[1]), "face": "R"}
                   for _ in range(int(c["count"]))]
    nxt, err = mv._shift(ms, "lisboa", "portugal|inf|R", 3, "evora")
    assert err is None
    assert sum(m["v"] for m in nxt if m["space"] == "evora" and m["ctype"].startswith("portugal")) == 4
    assert not [m for m in nxt if m["space"] == "lisboa"]
    nxt, err = mv._shift(ms, "lisboa", "portugal|inf|R", 2, "evora")
    assert err is None and [m["v"] for m in nxt if m["space"] == "lisboa"] == [1]
    assert mv._split_options(ms, "lisboa", "portugal|inf|R") == [1, 2, 3]


def test_a_squadron_never_ends_in_an_inland_space():
    """The audit of 17 Dec 2026: a Spanish squadron back from a war box went to Villena."""
    from app.castle.games.tm import movecheck as MC
    pk = [{"cls": "spain|ns|S", "n": 1}]
    assert any("no port" in h for h in MC.check({"tm_markers": []}, 7, "ottoman_venetian_war", "villena", pk)["hard"])
    assert not MC.check({"tm_markers": []}, 7, "ottoman_venetian_war", "cartagena", pk)["hard"]

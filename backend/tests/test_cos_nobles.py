"""Castles of Sand: the Noble boards (games/cos/nobles.py)."""
import pytest

from app.castle.games.cos import nobles as N
from app.castle.games.cos import board as COSB


def test_stats_read_from_the_card_names():
    assert N.parse_stats("Eastern Noble (P7 S5 T2)") == {"P": 7, "S": 5, "T": 2}
    assert N.parse_stats("Faction Head (P+3 S+2 T+1)") == {"P": 3, "S": 2, "T": 1}
    assert N.parse_stats("Disgraced (P-2 S0 T-1)") == {"P": -2, "S": 0, "T": -1}
    assert N.parse_stats("Western Noble (Null)") is None


def test_seat_modify_and_clear():
    gv = {}
    st, lines, refused = N.apply_ops(gv, [
        {"op": "seat", "board": "nobles-antioch", "slot": 2, "name": "Eastern Noble (P7 S5 T2)"},
        {"op": "mod", "board": "nobles-antioch", "slot": 2, "name": "Faction Head (P+3 S+2 T+1)"},
        {"op": "mod", "board": "nobles-antioch", "slot": 2, "name": "Wounded", "d": {"S": -2}},
        {"op": "note", "board": "nobles-antioch", "slot": 2, "note": "Governor of Edessa"},
    ])
    assert not refused and len(lines) == 4
    slot = st["nobles-antioch"]["2"]
    assert N.totals(slot) == {"P": 10, "S": 5, "T": 3}
    assert slot["note"] == "Governor of Edessa"
    gv[N.KEY] = st
    st2, _, refused = N.apply_ops(gv, [{"op": "unmod", "board": "nobles-antioch", "slot": 2, "k": 0},
                                       {"op": "seat", "board": "nobles-antioch", "slot": 2, "name": "Another (P1 S1 T1)"}])
    assert N.totals(st2["nobles-antioch"]["2"]) == {"P": 7, "S": 3, "T": 2}
    assert refused and "clear it first" in refused[0]
    assert gv[N.KEY]["nobles-antioch"]["2"]["mods"][0]["name"].startswith("Faction Head")   # a copy changed, not gv
    st3, _, _ = N.apply_ops({N.KEY: st2}, [{"op": "clear", "board": "nobles-antioch", "slot": 2}])
    assert "2" not in st3["nobles-antioch"]


def test_given_stats_win_and_a_null_noble_has_none():
    st, _, refused = N.apply_ops({}, [
        {"op": "seat", "board": "nobles-minors", "slot": 1, "name": "Western Noble (Null)", "owner": "tripoli"},
        {"op": "seat", "board": "nobles-minors", "slot": 2, "name": "Noble (P7 S5 T2)", "stats": {"P": 4, "S": 4, "T": 4}},
    ])
    assert not refused
    assert st["nobles-minors"]["1"]["base"] is None and st["nobles-minors"]["1"]["owner"] == "tripoli"
    assert N.totals(st["nobles-minors"]["2"]) == {"P": 4, "S": 4, "T": 4}


@pytest.mark.parametrize("op", [
    {"op": "seat", "board": "nobles-rome", "slot": 1, "name": "X"},
    {"op": "seat", "board": "nobles-antioch", "slot": 13, "name": "X"},
    {"op": "seat", "board": "nobles-antioch", "slot": 1, "name": " "},
    {"op": "mod", "board": "nobles-antioch", "slot": 1, "name": "X"},
    {"op": "seat", "board": "nobles-antioch", "slot": 1, "name": "X", "stats": {"Q": 1}},
    {"op": "fly", "board": "nobles-antioch", "slot": 1},
])
def test_refusals(op):
    st, lines, refused = N.apply_ops({}, [op])
    assert refused and not lines


def test_the_boards_take_pieces():
    d = COSB.definition()["boards"]
    assert d["nobles-seljuk"]["w"] == 900 and d["nobles-minors"]["h"] == 6 * 230
    assert COSB.where("nobles-seljuk", 450, 300) == "Seljuks of Rum: nobles, slot 5"


def test_the_route_saves_and_logs(new_game, db, player_api):
    from app.castle import models as cm
    gid = new_game("cos")["id"]
    api = player_api("p1")
    r = api("POST", f"/games/{gid}/cos/nobles", params={"faction": "jerusalem"},
            json={"ops": [{"op": "seat", "board": "nobles-jerusalem", "slot": 1, "name": "Eastern Noble (P7 S5 T2)"},
                          {"op": "mod", "board": "nobles-jerusalem", "slot": 9, "name": "X"}]}).json()
    assert r["nobles"]["nobles-jerusalem"]["1"]["base"] == {"P": 7, "S": 5, "T": 2}
    assert r["refused"] == ["Jerusalem: nobles, slot 9 is empty"]
    db.expire_all()
    assert db.get(cm.CastleGame, gid).game_variables[N.KEY]["nobles-jerusalem"]["1"]["name"].startswith("Eastern")
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="cos_nobles").count() == 1
    # a unit goes onto the board, and says which slot it is in
    on = {m["p"] for m in COSB.tts_1110()}
    pid = next(p for g in COSB.definition()["groups"] if g["id"] == "a1" for p in g["p"] if p not in on)
    b = api("POST", f"/games/{gid}/cos/board", params={"faction": "jerusalem"},
            json={"ops": [{"op": "add", "p": pid, "b": "nobles-jerusalem", "x": 150, "y": 160}]}).json()
    assert any(m["b"] == "nobles-jerusalem" for m in b["board"]["pieces"])

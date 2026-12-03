"""Castles of Sand: the hidden speed roll, kept by the next player in turn
order until the stack has spent its movement (castle/games/cos/move.py)."""
from app.castle import models as cm
from app.castle.games.cos import move as M

ORDER = ["jerusalem", "antioch", "artoquids", "fatimids", "byzantium", "seljuk"]


def _gv():
    return {"cos": {"order": list(ORDER)}}


def _dice(*vals):
    it = iter(vals)
    return lambda c, s: [next(it) for _ in range(c)]


def test_the_speed_and_its_keeper():
    gv = _gv()
    lines, m = M.roll(gv, "jerusalem", "Baldwin", "light", True, False, _dice(4, 5, 6), ORDER)
    assert m["dice"] == 3 and m["keeper"] == "antioch" and m["open"]
    assert "15" not in " ".join(lines) and "cos_secret" in gv
    assert M.mine(gv, "antioch")[0]["total"] == 15 and M.mine(gv, "artoquids") == []
    # the next seated power, round the year's order; the server when there is none
    assert M.keeper_for(gv, "seljuk", ["jerusalem", "seljuk"]) == "jerusalem"
    assert M.keeper_for(gv, "antioch", ["antioch"]) is None
    # foraging halves (7 / 2 = 3.5 rounds up: Guidebook 1.2); force march only on land
    _, f = M.roll(gv, "antioch", "Tancred", "land", False, True, _dice(7), ORDER)
    assert gv["cos_secret"]["moves"][str(f["id"])]["total"] == 4
    try:
        M.roll(gv, "fatimids", "Fleet", "water", True, False, _dice(1, 1, 1, 1), ORDER)
        assert False
    except ValueError as e:
        assert "force march" in str(e)


def test_spending_until_it_runs_out():
    gv = _gv()
    _, m = M.roll(gv, "jerusalem", "Baldwin", "land", False, False, _dice(5), ORDER)
    lines, ok = M.step(gv, "jerusalem", m["id"], 2, "into Galilee")
    assert ok and m["spent"] == 2 and m["reveal"] is None and "5" not in " ".join(lines)
    try:
        M.step(gv, "antioch", m["id"], 1, None)
        assert False
    except ValueError as e:
        assert "Jerusalem" in str(e)
    lines, ok = M.step(gv, "jerusalem", m["id"], 3, None)        # exactly spent: revealed
    assert ok and not m["open"] and m["status"] == "expended" and m["reveal"]["total"] == 5
    assert str(m["id"]) not in gv["cos_secret"]["moves"]
    _, m = M.roll(gv, "jerusalem", "Hugh", "land", False, False, _dice(4), ORDER)
    M.step(gv, "jerusalem", m["id"], 3, None)
    lines, ok = M.step(gv, "jerusalem", m["id"], 2, "a solid border")   # 1 left: the move ends
    assert not ok and m["status"] == "stopped" and m["spent"] == 3 and m["reveal"]["left"] == 1
    assert "cannot pay" in lines[0] and lines[1].startswith("The move ends. Speed 4 MP")


def test_split_merge_and_the_change_of_medium():
    gv = _gv()
    _, a = M.roll(gv, "fatimids", "al-Afdal", "water", False, False, _dice(8, 9, 7), ORDER)   # 24
    lines = M.switch_medium(gv, "fatimids", a["id"])                   # 24 -> 12 -> 4 on land
    assert a["medium"] == "land" and gv["cos_secret"]["moves"][str(a["id"])]["left"] == 4
    _, b = M.split(gv, "fatimids", a["id"], "the vanguard")
    assert gv["cos_secret"]["moves"][str(b["id"])]["left"] == 4 and b["keeper"] == a["keeper"]
    M.step(gv, "fatimids", b["id"], 3, None)
    M.merge(gv, "fatimids", a["id"], b["id"])                          # min(4, 1)
    assert a["status"] == "merged" and a["reveal"] is None
    assert gv["cos_secret"]["moves"][str(b["id"])]["left"] == 1
    lines = M.end(gv, "fatimids", b["id"])
    assert b["reveal"]["from"] == a["id"] and a["reveal"]["total"] == 24
    assert any("Merged into it" in l for l in lines)
    assert gv["cos_secret"]["moves"] == {}


def test_the_routes(new_game, db, player_api):
    g = new_game("cos")
    gid = g["id"]
    jer, ant, art = player_api("p1"), player_api("p2"), player_api("p3")
    mv = lambda api, f, **b: api("POST", f"/games/{gid}/cos/move", params={"faction": f}, json=b)
    r = mv(jer, "jerusalem", action="roll", stack="Baldwin", kind="land").json()
    m = r["move"]
    assert m["keeper"] == "antioch" and "reveal" in m and m["reveal"] is None
    gv = ant("GET", f"/games/{gid}").json()["game_variables"]
    assert "cos_secret" not in gv and gv["cos_move"]["moves"][0]["stack"] == "Baldwin"
    keep = ant("GET", f"/games/{gid}/cos/move/mine", params={"faction": "antioch"}).json()["keeping"]
    assert len(keep) == 1 and 1 <= keep[0]["total"] <= 10
    total = keep[0]["total"]
    assert jer("GET", f"/games/{gid}/cos/move/mine", params={"faction": "jerusalem"}).json()["keeping"] == []
    assert art("GET", f"/games/{gid}/cos/move/mine", params={"faction": "artoquids"}).json()["keeping"] == []
    # another power cannot spend Jerusalem's MP; an outsider cannot move
    assert ant("POST", f"/games/{gid}/cos/move", params={"faction": "antioch"}, ok=False,
               json={"action": "step", "move": m["id"], "mp": 1}).status_code == 400
    assert player_api("p7")("POST", f"/games/{gid}/cos/move", ok=False,
                            json={"action": "roll", "stack": "X", "kind": "land"}).status_code == 403
    # a whole-variables save cannot touch the moves
    jer("PATCH", f"/games/{gid}/variables", json={"game_variables": {"cos_move": {"seq": 0, "moves": []}}})
    r = mv(jer, "jerusalem", action="step", move=m["id"], mp=total, note="all of it").json()
    assert r["taken"] and r["moves"]["moves"][0]["reveal"]["total"] == total
    db.expire_all()
    kinds = [l.action_type for l in db.query(cm.CastleActionLog).filter_by(game_id=gid)
             .filter(cm.CastleActionLog.action_type.like("cos_move%")).order_by(cm.CastleActionLog.id)]
    assert kinds == ["cos_move_roll", "cos_move_step"]
    roll = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="cos_move_roll").one()
    assert "total" not in roll.action_data and str(total) + " MP" not in " ".join(roll.action_data["lines"])


def test_fractions_of_movement_round_as_the_guidebook_says():
    # Guidebook 1.2: "round up from 1/2 or higher, and down if lower than 1/2"
    assert [M._rnd(n, 2) for n in (5, 6, 7)] == [3, 3, 4]
    assert [M._rnd(n, 3) for n in (4, 5, 6)] == [1, 2, 2]
    gv = _gv()
    _, a = M.roll(gv, "fatimids", "al-Afdal", "water", False, False, _dice(5, 1, 1), ORDER)   # 7
    M.switch_medium(gv, "fatimids", a["id"])                            # 7 / 2 / 3 = 1.17 -> 1
    assert gv["cos_secret"]["moves"][str(a["id"])]["left"] == 1
    _, b = M.roll(gv, "fatimids", "the fleet", "land", False, False, _dice(7), ORDER)        # 7
    M.switch_medium(gv, "fatimids", b["id"])                            # 7 / 2 * 3 = 10.5 -> 11
    assert gv["cos_secret"]["moves"][str(b["id"])]["left"] == 11

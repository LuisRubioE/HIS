"""Castles of Sand: the Construction step of the interim on the map's numbered
tiles (castle/games/cos/construction.py)."""
from app.castle import models as cm
from app.castle.games.cos import board as B, construction as K, control as C


def _gv():
    gv = {}
    B.set_up_1110(gv)
    return gv


def _add(gv, p, loc, dx=8.0, dy=8.0, f=0):
    l = B.location(loc)
    st, _, refused = B.apply_ops(gv, [{"op": "add", "p": p, "b": "map", "x": l["x"] + dx, "y": l["y"] + dy, "f": f}])
    assert not refused
    gv[B.KEY] = st
    return st["pieces"][-1]


def _row(gv, loc):
    return next((r for r in K.preview(gv) if r["location"] == loc), None)


def test_the_tiles_carry_numbers_and_one_token_goes_each_interim():
    gv = _gv()
    assert K.preview(gv) == []                       # 1110 starts with no works
    _add(gv, "construction-tile-4", "acre")
    _add(gv, "construction-tile-2", "acre", dx=-8)
    _add(gv, "demolition-tile", "tortosa", f=1)      # its back shows 2
    assert _row(gv, "acre")["build"] == 6 and _row(gv, "tortosa")["demolition"] == 2
    r = K.run(gv)
    assert _row(gv, "acre")["build"] == 5           # the top tile: 2 → 1
    assert _row(gv, "tortosa")["demolition"] == 1 and _row(gv, "tortosa")["breaches"] == 1
    assert any("Acre: build 6 → 5" in l for l in r["lines"])
    K.run(gv)
    t = K.by_location(gv)["tortosa"]
    assert not any(m["p"] in K.DEMO for m in t) and K._total(t, K.BREACH) == 2
    assert _row(gv, "acre")["build"] == 4 and [m["p"] for m in K.by_location(gv)["acre"]] == ["construction-tile-4"]


def test_breaches_count_up_on_their_tiles():
    gv = _gv()
    _add(gv, "demolition-tile", "tortosa", f=1)
    _add(gv, "breach-tile-1", "tortosa", dx=-8, f=1)  # 2 breaches already
    K.run(gv)
    t = K.by_location(gv)["tortosa"]
    assert [(m["p"], K.value(m)) for m in t if m["p"] in K.BREACH] == [("breach-tile-3", 3)]
    K.run(gv)
    t = K.by_location(gv)["tortosa"]
    assert [(m["p"], K.value(m)) for m in t if m["p"] in K.BREACH] == [("breach-tile-3", 4)]


def test_a_siege_stops_the_work_and_a_repair_mends_a_breach():
    gv = _gv()
    _add(gv, "construction-tile-3", "acre")
    _add(gv, "invested", "acre", dx=-10)
    r = K.run(gv)
    assert _row(gv, "acre")["build"] == 3 and r["rows"][0]["skipped"] == "under siege"
    gv = _gv()
    _add(gv, "construction-tile-2", "tortosa")
    _add(gv, "breach-tile-3", "tortosa", dx=-8)
    assert "Tortosa: under siege" in K.run(gv, besieged=["tortosa"])["lines"][0]
    K.run(gv, repairs=["tortosa"])
    t = K.by_location(gv)["tortosa"]
    assert K._total(t, K.BUILD) == 1 and [(m["p"], K.value(m)) for m in t if m["p"] in K.BREACH] == [("breach-tile-1", 2)]


def test_a_finished_work_is_announced_and_public_works_develop():
    gv = _gv()
    _add(gv, "plus-1-tile", "acre", dx=8, dy=8)
    _add(gv, "construction-tile", "acre", dx=-8, dy=8)
    acre = lambda: next(row for row in C.local_trade(gv, "jerusalem")["rows"] if row["id"] == "acre")
    assert acre()["developing"] and not acre()["developed"]
    r = K.run(gv)
    assert "Public Works complete" in r["lines"][0]
    assert acre()["developed"]
    gv = _gv()
    _add(gv, "razed", "tortosa", dx=-8)
    _add(gv, "demolition-tile", "tortosa")
    assert "Razing complete: place unrest" in K.run(gv)["lines"][0]


def test_the_route_once_an_interim(new_game, db, player_api):
    g = new_game("cos")
    gid = g["id"]
    jer = player_api("p1")
    game = db.get(cm.CastleGame, gid)
    gv = dict(game.game_variables)
    _add(gv, "construction-tile-2", "acre")
    gv["cos"] = {**gv["cos"], "stage": "player", "turn_in_year": 2}
    game.game_variables = gv
    db.commit()
    do = lambda ok=True, **b: jer("POST", f"/games/{gid}/cos/control", params={"faction": "jerusalem"},
                                  json={"action": "construction", **b}, ok=ok)
    assert do(ok=False).status_code == 400                       # not in the interim
    game = db.get(cm.CastleGame, gid)
    db.refresh(game)
    gv = dict(game.game_variables)
    gv["cos"] = {**gv["cos"], "stage": "interim"}
    game.game_variables = gv
    db.commit()
    v = jer("GET", f"/games/{gid}/cos/control").json()
    assert v["construction"][0]["build"] == 2 and not v["construction_done"]
    v = do().json()
    assert v["construction"][0]["build"] == 1 and v["construction_done"]
    again = do(ok=False)
    assert again.status_code == 400 and "this interim" in again.text
    db.expire_all()
    log = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="cos_construction").one()
    assert any("Acre: build 2 → 1" in l for l in log.action_data["lines"])

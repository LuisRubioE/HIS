"""Castles of Sand: control read from the map, Local Trade and the Harvest
(castle/games/cos/control.py)."""
from app.castle import models as cm
from app.castle.games.cos import board as B, control as C


def _gv():
    gv = {}
    B.set_up_1110(gv)
    return gv


def _add(gv, p, x, y):
    st, _, refused = B.apply_ops(gv, [{"op": "add", "p": p, "b": "map", "x": x, "y": y}])
    assert not refused
    gv[B.KEY] = st
    return st["pieces"][-1]


def test_the_printed_blocks():
    d = B.definition()
    assert len(d["locations"]) == 242 and all("blk" in l and "area" in l for l in d["locations"])
    assert all(2 <= l["dv"] <= 5 for l in d["locations"] if l["kind"] == "major")
    ctl = C.control(_gv())
    assert ctl["antioch"]["owner"] == "antioch" and ctl["antioch"]["religion"] == "latin"
    assert ctl["antioch"]["culture"] == "frank" and ctl["hazart"]["owner"] == "aleppo"
    assert ctl["st-catherine"]["owner"] is None and ctl["jericho"]["culture"] is None
    # an area is its locations: a regional centre on its own, minors by their group of blocks
    assert C.areas()["hazart"] == ["hazart", "turbessel"] and C.areas()["antioch"] == ["antioch"]
    s = C.summary(_gv())
    assert s["powers"]["byzantium"]["locations"] == 68 and len(s["powers"]["byzantium"]["centres"]) == 27
    assert s["religions"] == {"latin": 11, "orthodox": 58, "armenian": 19, "sunni": 63, "shia": 30, "minor": 61}
    assert sum(s["owners"].values()) == 242


def test_markers_change_control():
    gv = _gv()
    turbessel = B.location("turbessel")
    assert C.control(gv)["turbessel"]["owner"] == "edessa"
    x, y = turbessel["blk"]
    _add(gv, "uncontrolled-plains", x + 2, y - 3)               # on the political square
    c = C.control(gv)["turbessel"]
    assert c["owner"] is None and c["owner_by"] == "marker"
    _add(gv, "ctl-antioch", turbessel["x"] + 5, turbessel["y"])    # on the location: the top one counts
    assert C.control(gv)["turbessel"]["owner"] == "antioch"
    assert C.area_control(C.control(gv))["hazart"]["owner"] is None      # 1 Aleppo, 1 Antioch: contested
    # set_ops takes the markers off and puts the right one on the block
    ops, line = C.set_ops(gv, "turbessel", "owner", "printed")
    gv[B.KEY] = B.apply_ops(gv, ops)[0]
    assert C.control(gv)["turbessel"]["owner"] == "edessa" and "as printed" in line
    ops, _ = C.set_ops(gv, "hazart", "owner", "jerusalem")
    gv[B.KEY] = B.apply_ops(gv, ops)[0]
    ops, _ = C.set_ops(gv, "turbessel", "owner", "jerusalem")
    gv[B.KEY] = B.apply_ops(gv, ops)[0]
    assert C.area_control(C.control(gv))["hazart"]["owner"] == "jerusalem"
    ops, _ = C.set_ops(gv, "hazart", "religion", "latin")
    gv[B.KEY] = B.apply_ops(gv, ops)[0]
    assert C.control(gv)["hazart"]["religion"] == "latin" and C.control(gv)["hazart"]["owner"] == "jerusalem"
    for bad in (("hazart", "owner", "aleppo2"), ("hazart", "religion", "pagan"), ("nowhere", "owner", None)):
        try:
            C.set_ops(gv, *bad)
            assert False, bad
        except ValueError:
            pass
    try:
        C.set_ops(gv, "antioch", "owner", "antioch")
        assert False
    except ValueError as e:
        assert "already" in str(e)


def test_local_trade():
    gv = _gv()
    t = C.local_trade(gv, "jerusalem")
    # Jerusalem DV 3 + 1 (capital) + 2 (a centre too); Acre, Hebron, Tiberias 2 each; Acre has two
    # Italian Quarters and Ceasarea, not a centre, one: 4 + 4 x 2 - 3, as on the faction board
    assert [(r["id"], r["base"], len(r["minus"])) for r in t["rows"]] == [
        ("jerusalem", 6, 0), ("acre", 2, 2), ("hebron", 2, 0), ("tiberias", 2, 0), ("ceasarea", 0, 1)]
    assert t["total"] == 9 and t["capital_held"]
    hebron = B.location("hebron")
    _add(gv, "devastation", hebron["x"] + 4, hebron["y"] + 4)
    assert C.local_trade(gv, "jerusalem")["total"] == 8
    t = C.local_trade(gv, "jerusalem", besieged=["tiberias"], developed=["jerusalem"])
    assert t["total"] == 7 and next(r for r in t["rows"] if r["id"] == "tiberias")["besieged"]
    # a control marker on a block is not a piece "in" a neighbouring location
    _add(gv, "ctl-jerusalem", *B.location("hazart")["blk"])
    assert C.local_trade(gv, "jerusalem")["total"] == 8
    # a besieged capital still earns its DV + 1, not the 2 of a centre
    assert C.local_trade(gv, "jerusalem", besieged=["jerusalem"])["total"] == 6


def test_harvest():
    gv = _gv()
    turbessel = B.location("turbessel")
    hazart = B.location("hazart")
    ops, _ = C.set_ops(gv, "hazart", "owner", "antioch")
    gv[B.KEY] = B.apply_ops(gv, ops)[0]
    _add(gv, "bumper-crop", turbessel["x"] + 10, turbessel["y"] + 10)
    _add(gv, "bumper-crop", hazart["x"] - 10, hazart["y"])
    antioch = B.location("antioch")
    _add(gv, "failed-harvest", antioch["x"], antioch["y"] + 20)
    dep = _add(gv, "depletion", hazart["x"] + 3, hazart["y"] - 3)
    dep2 = _add(gv, "depletion", antioch["x"] - 6, antioch["y"])
    h = C.harvest(gv)
    row = next(r for r in h["areas"] if r["area"] == "hazart")
    assert row["net_good"] == 2 and row["income"] == {"antioch": 1} and row["notes"]
    assert h["income"]["antioch"] == 1
    assert dep["id"] in h["depletion"] and dep2["id"] not in h["depletion"]     # Antioch had poor harvest
    assert C.harvest(gv, besieged=["hazart"])["income"]["antioch"] == 0
    # a poor token cancels a good one
    _add(gv, "failed-harvest", turbessel["x"] - 8, turbessel["y"])
    row = next(r for r in C.harvest(gv)["areas"] if r["area"] == "hazart")
    assert row["net_good"] == 1 and row["notes"] == []


def test_the_routes(new_game, db, player_api):
    g = new_game("cos")
    gid = g["id"]
    jer, ant = player_api("p1"), player_api("p2")
    ctl = lambda api, f, ok=True, **b: api("POST", f"/games/{gid}/cos/control", params={"faction": f}, json=b, ok=ok)
    v = jer("GET", f"/games/{gid}/cos/control").json()
    assert v["locations"]["hazart"]["owner"] == "aleppo" and v["trade"]["jerusalem"]["total"] == 9
    v = ctl(ant, "antioch", action="set", location="hazart", what="owner", value="antioch").json()
    assert v["locations"]["hazart"]["owner"] == "antioch" and v["powers"]["antioch"]["locations"] == 16
    assert ctl(ant, "antioch", ok=False, action="set", location="hazart", what="owner",
               value="antioch").status_code == 400
    gv = jer("GET", f"/games/{gid}").json()["game_variables"]
    before = gv["cos"]["treasury"]["jerusalem"]
    v = ctl(jer, "jerusalem", action="trade", besieged=["tiberias"]).json()
    gv = jer("GET", f"/games/{gid}").json()["game_variables"]
    assert gv["cos"]["treasury"]["jerusalem"] == before + 7 and v["trade_done"] == ["jerusalem"]
    assert ctl(jer, "jerusalem", ok=False, action="trade").status_code == 400            # once a year
    assert player_api("p7")("POST", f"/games/{gid}/cos/control", ok=False,
                            json={"action": "harvest"}).status_code == 403
    v = ctl(ant, "antioch", action="harvest").json()
    assert v["harvest_done"] and ctl(ant, "antioch", ok=False, action="harvest").status_code == 400
    db.expire_all()
    kinds = [l.action_type for l in db.query(cm.CastleActionLog).filter_by(game_id=gid)
             .filter(cm.CastleActionLog.action_type.in_(["cos_control", "cos_trade", "cos_harvest"])).order_by(cm.CastleActionLog.id)]
    assert kinds == ["cos_control", "cos_trade", "cos_harvest"]

"""Castles of Sand: attrition, wages and Foreign Trade (games/cos/upkeep.py)
and their route, POST /cos/upkeep."""
import pytest

from app.castle import models as cm
from app.castle.games.cos import upkeep as U

ORDER = ["jerusalem", "antioch", "artoquids", "fatimids", "byzantium", "seljuk"]
WHO = dict(zip(ORDER, ["p1", "p2", "p3", "p4", "p5", "p6"]))


def _fixed(*faces):
    """dice() returning the advantage faces asked for, by their index."""
    idx = [U.BT.ADVANTAGE.index(f) + 1 for f in faces]

    def dice(count, sides):
        assert sides == 10 and count == len(idx)
        return list(idx)
    return dice


def test_attrition_dice_are_one_per_four_units_rounded_up():
    assert [U.attrition_dice(n) for n in (1, 4, 5, 8, 9, 13)] == [1, 1, 2, 2, 3, 4]


def test_attrition_counts_swords_only_and_a_second_set_in_bad_terrain():
    # Daniel Hartsig, 4 Dec 2026: 1 die per 4 units; another set in terrain bad for the
    # time of year; only the sword result counts
    faces = ("sword+shield", "E+W", "shield+shield")
    a = U.attrition(9, [], _fixed(*faces))
    assert a["swords"] == 1 and a["dice"] == 3 and a["sets"] == 1
    a = U.attrition(9, ["season"], _fixed(*faces, "sword+shield", "E", "shield"))
    assert a["swords"] == 2 and a["dice"] == 6 and a["sets"] == 2
    assert "shatter 2 units or destroy 4 econ" in U.attrition_text("Baldwin", a)
    assert "two sets" in U.attrition_text("Baldwin", a) and "only swords count" in U.attrition_text("Baldwin", a)
    with pytest.raises(ValueError):
        U.attrition(0, [], _fixed())
    with pytest.raises(ValueError):
        U.attrition(4, ["terrain"], _fixed("E"))


def test_wages_by_the_rates_and_who_pays():
    counts = {"army": 12, "siege": 1, "naval": 2, "depots": 1, "embassies": 1}
    w = U.wages(counts, None, 0, 100)
    assert w["bill"] == 12 + 1 + 10 + 5 + 5 and w["charge"] == 33
    w = U.wages(counts, {"army": 3, "embassies": 1}, baggage=4, treasury=40)
    assert w["bill"] == 9 + 1 + 10 + 5 and w["charge"] == 21
    lines = U.wages_lines("Jerusalem", w, 40, 19)
    assert "treasury 21 (40 → 19)" in lines[0]
    # half of an odd number rounds up (rules, Rounding; Daniel Hartsig, 4 Dec 2026)
    assert any("3 army units; 2 disbanded" in l for l in lines)
    assert any("1 embassy; 1 back to the pool" in l for l in lines)
    # baggage pays the units only; the treasury cannot go below 0
    with pytest.raises(ValueError, match="depots and embassies"):
        U.wages({"army": 2, "depots": 1}, None, baggage=3, treasury=100)
    with pytest.raises(ValueError, match="treasury holds 10"):
        U.wages(counts, None, 0, 10)
    with pytest.raises(ValueError, match="More unpaid"):
        U.wages({"army": 1}, {"army": 2}, 0, 10)


def test_foreign_trade():
    t = U.foreign_trade(imports=2, exports=1, pilgrims=1, bonus=3)
    assert t["total"] == 2 + 2 + 3 + 3
    assert U.foreign_line("Antioch", t, 10, 20).startswith("Antioch collects Foreign Trade: 10 econ (10 → 20)")


def test_a_feudal_economy_pays_only_its_mercenaries_ships_depots_and_embassies():
    """Faction boards v20261201, Feudal Economy; Guidebook v20270101, Pay Wages."""
    w = U.wages({"army": 2, "naval": 1, "embassies": 1}, None, 0, 100, power="antioch")
    assert w["bill"] == 2 + 5 + 5 and w["rows"][0]["label"] == "mercenary unit"
    with pytest.raises(ValueError, match="siege weapons"):
        U.wages({"army": 2, "siege": 1}, None, 0, 100, power="jerusalem")
    assert U.wages({"army": 2, "siege": 1}, None, 0, 100, power="seljuk")["bill"] == 3


def test_the_route_rolls_charges_and_credits_once_a_year(new_game, db, player_api):
    g = new_game("cos")
    gid = g["id"]
    api = {f: player_api(WHO[f]) for f in ORDER}
    url = f"/games/{gid}/cos"
    api["jerusalem"]("POST", f"{url}/treasury", params={"faction": "jerusalem"}, json={"power": "jerusalem", "value": 30})

    r = api["antioch"]("POST", f"{url}/upkeep", params={"faction": "antioch"},
                       json={"action": "attrition", "stack": "Tancred at Marash", "units": 9, "hostile": ["season"]})
    assert r.status_code == 200, r.text
    a = r.json()["attrition"]
    assert a["dice"] == 6 and len(a["faces"]) == 6 and r.json()["text"].startswith("Attrition, Tancred at Marash")

    up = lambda f, **b: api[f]("POST", f"{url}/upkeep", params={"faction": f}, json=b, ok=False)
    r = up("jerusalem", action="wages", counts={"army": 10, "naval": 1, "depots": 1}, unpaid={"army": 2}, baggage=3)
    assert r.status_code == 200, r.text
    assert r.json()["wages"]["charge"] == 8 + 5 + 5 - 3 and r.json()["treasury"]["jerusalem"] == 30 - 15
    assert up("jerusalem", action="wages", counts={"army": 1}).status_code == 400          # once a year
    assert up("antioch", action="wages", counts={"army": 999, "naval": 999}).status_code == 400           # its treasury is short
    r = up("jerusalem", action="foreign", imports=1, exports=2, pilgrims=1, bonus=2)
    assert r.status_code == 200 and r.json()["treasury"]["jerusalem"] == 15 + 10     # 1 + 4 + 3 + 2, whole for every economy
    assert up("jerusalem", action="foreign", imports=1).status_code == 400
    assert up("jerusalem", action="loot").status_code == 400

    db.expire_all()
    kinds = [l.action_type for l in db.query(cm.CastleActionLog).filter_by(game_id=gid).order_by(cm.CastleActionLog.id).all()]
    assert {"cos_attrition", "cos_wages", "cos_foreign_trade"} <= set(kinds)
    gv = db.get(cm.CastleGame, gid).game_variables["cos"]
    assert gv["upkeep"] == {"wages": {"jerusalem": 1}, "foreign": {"jerusalem": 1}}

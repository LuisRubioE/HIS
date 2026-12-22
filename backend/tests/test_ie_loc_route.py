"""IE-3: GET /games/{id}/ie/loc, the read-only view of the LoC and the flashpoints."""
import copy

from app.castle import models as cm
from app.castle.games.ie import control as C

INITIAL = C._real_dict()["initialMarkers"]


def test_the_loc_route(new_game, admin_api, player_api, db):
    g = new_game("ie")
    gid = g["id"]
    gv = db.get(cm.CastleGame, gid).game_variables or {}
    if not gv.get("ie_board"):
        assert admin_api("GET", f"/games/{gid}/ie/loc").json() == {"on": False}     # no map in use
    ms = copy.deepcopy((db.get(cm.CastleGame, gid).game_variables or {}).get("ie_markers") or INITIAL)
    ms.append({"kind": "piece", "type": "germany_army_3", "space": "westphalia"})
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"ie_board": True, "ie_markers": ms}})
    r = player_api("p2")("GET", f"/games/{gid}/ie/loc", params={"power": "germany"}).json()
    assert r["on"] and r["state"] == "peace" and r["power"] == "germany" and r["at_peace"]
    assert "berlin" in r["sources"] and "westphalia" not in r["spaces"] and "baltic" in r["boxes"]
    assert [b["space"] for b in r["broken"]] == ["westphalia"]
    assert r["displace"][0]["space"] == "westphalia" and r["displace"][0]["land"]["to"]
    assert "morocco" in r["influence"] and r["readings"]["influence_by_sea"] is True
    assert r["flashpoints"]["balkans"]["dominator"] == "ottoman" and r["flashpoint_moves"] == []
    r = admin_api("GET", f"/games/{gid}/ie/loc").json()
    assert "power" not in r and "flashpoints" in r
    assert admin_api("GET", f"/games/{gid}/ie/loc", params={"power": "narnia"}, ok=False).status_code == 400

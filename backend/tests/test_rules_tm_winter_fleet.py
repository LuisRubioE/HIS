"""TM Winter 18.7, Naos and naval units return (castle/games/tm/winter_fleet.py), with fixed dice."""
import pytest

from app.castle import deck_engine as de
from app.castle.games.tm import ocean_piracy as OP
from app.castle.games.tm import winter_fleet as WF
from tests.test_rules_tm_engagement import _board
from tests.test_rules_tm_ocean_piracy import OFake


def _gv(*markers, cols=None, loot=None):
    gv = _board()
    gv["tm_markers"] = [m for m in gv["tm_markers"]] + list(markers)
    gv["colonies"] = cols if cols is not None else {
        "cape_verde": {"ocean": "ocean_1", "owner": "portugal", "resource_id": None, "type": "naval"},
        "elmina": {"ocean": "ocean_1", "owner": "portugal", "resource_id": None, "type": "naval"},
        "guinea": {"ocean": "ocean_1", "owner": "spain", "resource_id": None, "type": "naval"}}
    if loot:
        gv[OP.LOOT_KEY] = loot
    return gv


def _nao(nid, space="ocean_1", **kw):
    return {"kind": "nao", "id": nid, "space": space, **kw}


def _where(port, nid):
    return next(m for m in port._gv["tm_markers"] if m.get("kind") == "nao" and m.get("id") == nid)


def test_settlement_closest_and_free():
    gv = _gv(_nao("nao_p12"), _nao("nao_p01", space="elmina"))
    o = WF.options(gv, 1, "portugal")
    n = next(x for x in o["naos"] if x["id"] == "nao_p12")
    assert [s["id"] for s in n["settlements"]] == ["cape_verde"]          # Elmina holds a Nao; Guinea is Spain's
    port = OFake(gv)
    WF.apply(port, "portugal", {"naos": {"nao_p12": "settlement:cape_verde"}})
    assert _where(port, "nao_p12")["space"] == "cape_verde"


def test_no_settlement_across_a_navigation_arrow():
    gv = _gv(_nao("nao_p12", space="ocean_A"))
    assert WF.options(gv, 1, "portugal")["naos"][0]["settlements"] == []
    with pytest.raises(WF.Refused):
        WF.apply(OFake(gv), "portugal", {"naos": {"nao_p12": "settlement:cape_verde"}})


def test_two_naos_one_settlement_refused():
    gv = _gv(_nao("nao_p12"), _nao("nao_p11"), cols={"cape_verde": {"ocean": "ocean_1", "owner": "portugal", "type": "naval"}})
    with pytest.raises(WF.Refused):
        WF.apply(OFake(gv), "portugal", {"naos": {"nao_p12": "settlement:cape_verde", "nao_p11": "settlement:cape_verde"}})


def test_every_nao_needs_a_choice():
    with pytest.raises(WF.Refused):
        WF.apply(OFake(_gv(_nao("nao_p12"))), "portugal", {})


def test_built_naos_with_loot_to_warehouse_and_turn_track():
    gv = _gv(_nao("nao_p12"), loot={"nao_p12": 1})
    port = OFake(gv, dice=[3, 3], loot={("portugal", 1): [501]})        # 6 + crew 1 + 2 = 9
    rep = WF.apply(port, "portugal", {"naos": {"nao_p12": "built"}})
    assert _where(port, "nao_p12")["space"] == "turn_track" and port.home == [501]
    assert rep["naos"][0]["resources"] == 1 and not port._gv.get(OP.LOOT_KEY)


def test_built_naos_without_loot_and_damaged():
    port = OFake(_gv(_nao("nao_p12")), dice=[2, 2])                      # 4 + 1 + 2 = 7: damaged, arrives
    WF.apply(port, "portugal", {"naos": {"nao_p12": "built"}})
    m = _where(port, "nao_p12")
    assert m["space"] == "built_naos" and m["damaged"]


def test_built_naos_sunk_loses_the_loot():
    port = OFake(_gv(_nao("nao_p12"), loot={"nao_p12": 1}), dice=[1, 1], loot={("portugal", 1): [501]})   # 2+1+2 = 5
    WF.apply(port, "portugal", {"naos": {"nao_p12": "built"}})
    assert _where(port, "nao_p12")["space"] == "turn_track" and port.loot[("portugal", 1)] == [] and port.home == []


def test_stay_in_a_group_of_two():
    port = OFake(_gv(_nao("nao_p12"), _nao("nao_p01")), dice=[3, 3, 2, 2])
    rep = WF.apply(port, "portugal", {"naos": {"nao_p12": "stay", "nao_p01": "stay"}})
    assert [r["mods"] for r in rep["naos"]] == [1, 1]
    # nao_p01 (crew 0) first: 6 + 0 + 1 = 7 damaged; nao_p12: 4 + 1 + 1 = 6 damaged
    assert _where(port, "nao_p01")["damaged"] and _where(port, "nao_p12")["damaged"]
    assert _where(port, "nao_p12")["space"] == "ocean_1"


def test_stay_alone_damaged_sinks():
    port = OFake(_gv(_nao("nao_p12", damaged=True)), dice=[3, 3])        # 6 + 1 = 7: damaged again
    WF.apply(port, "portugal", {"naos": {"nao_p12": "stay"}})
    assert _where(port, "nao_p12")["space"] == "turn_track"


def test_explorers_stay_without_check_on_overseas_turn():
    port = OFake(_gv(_nao("vasco_da_gama", space="ocean_5")))
    rep = WF.apply(port, "portugal", {"naos": {"vasco_da_gama": "stay"}}, {"overseas_turn": True})
    assert "dice" not in rep["naos"][0] and _where(port, "vasco_da_gama")["space"] == "ocean_5"


def test_escort_home_ok_damaged_sunk():
    esc = {"kind": "unit", "space": "ocean_1", "ctype": "portugal.ns", "v": 1}
    gv = _gv(dict(esc), dict(esc), dict(esc))
    o = WF.options(gv, 1, "portugal")
    home = o["escorts"][0]["home"][0]["id"]
    assert "lisbon" in [h["id"] for h in o["escorts"][0]["home"]]
    port = OFake(gv, dice=[3, 2, 1, 2, 1, 1])                           # 8 ok, 6 damaged, 5 sunk
    plan = {"escorts": {x["ref"]: f"home:{home}" for x in o["escorts"]}}
    rep = WF.apply(port, "portugal", plan)
    assert [r["result"] for r in rep["escorts"]] == ["ok", "damaged", "sunk"]
    left = [m["space"] for m in port._gv["tm_markers"] if m.get("ctype") == "portugal.ns" and m.get("space") in ("ocean_1", home)]
    assert sorted(left).count("ocean_1") == 1 and home in left


LION = ({"kind": "unit", "space": "lion", "ctype": "france.ns", "v": 1}, {"kind": "unit", "space": "lion", "ctype": "catalonia.ns", "v": 1})


def test_fleet_to_nearest_ports_split_and_refused():
    gv = _gv(*[dict(m) for m in LION])
    o = WF.options(gv, 1, "france")
    f = next(x for x in o["fleets"] if x["power"] == "france")
    assert f["space"] == "lion" and "marseille" in f["options"] and f["distance"] == 1
    with pytest.raises(WF.Refused):
        WF.apply(OFake(gv), "france", {"fleets": {f["ref"]: {"bordeaux": 1}}})
    port = OFake(gv)
    WF.apply(port, "france", {"fleets": {f["ref"]: {"marseille": 1}}})
    assert any(m.get("ctype") == "france.ns" and m["space"] == "marseille" for m in port._gv["tm_markers"])
    assert not any(m.get("space") == "lion" and WF._is_ns(m) for m in port._gv["tm_markers"])


def test_fleet_without_a_port_is_eliminated():
    gv = _gv({"kind": "unit", "space": "lion", "ctype": "nasrid.ns", "v": 1})
    major, _ = WF.valid_ports(gv, 1, "nasrid")
    for s in major:
        de._tm_set_control(gv["tm_markers"], de._tm_board_def(), s, "castile")
    o = WF.options(gv, 1, "muslim")
    f = next(x for x in o["fleets"] if x["power"] == "nasrid")
    assert f["options"] == []
    port = OFake(gv)
    rep = WF.apply(port, "muslim", {})
    assert rep["fleets"][0]["eliminated"]
    assert not any(m.get("ctype") == "nasrid.ns" and m["space"] == "lion" for m in port._gv["tm_markers"])


def test_spanish_squadron_uses_castilian_and_aragonese_ports():
    gv = _gv({"kind": "unit", "space": "lion", "ctype": "spain.ns", "v": 1})
    f = next(x for x in WF.options(gv, 1, "spain")["fleets"] if x["space"] == "lion")
    assert f["options"] and all(E_ctrl in ("castile", "aragon", "spain") for E_ctrl in
                                (de._TmBoard(type("G", (), {"game_variables": gv})(), 1).controller(s) for s in f["options"]))


def test_naval_leader_goes_with_units_from_his_sea():
    lid = next(k for k, v in de._tm_board_def()["leaders"].items() if v.get("naval") and v.get("power") == "france")
    gv = _gv({"kind": "leader", "id": lid, "space": "lion"}, *[dict(m) for m in LION])
    port = OFake(gv)
    o = WF.options(gv, 1, "france")
    refs = {f["power"]: f["ref"] for f in o["fleets"]}
    WF.apply(port, "france", {"fleets": {refs["france"]: {"marseille": 1}, refs["catalonia"]: {"barcelona": 1}},
                              "leaders": {lid: "barcelona"}})
    assert next(m for m in port._gv["tm_markers"] if m.get("id") == lid)["space"] == "barcelona"


def test_winter_fleet_on_the_database(new_game, admin_api, db):
    import copy
    from app.castle import models as cm
    g = new_game("tm")
    gid = g["id"]
    ms = copy.deepcopy(de._tm_board_def()["initial"]) + [{"kind": "nao", "id": "nao_f12", "space": "ocean_1"}]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": ms, "tm_board": True}})
    game = db.query(cm.CastleGame).get(gid)
    with pytest.raises(ValueError):
        de.tm_winter_fleet(db, game, "france", {}, 1, "t")             # the Nao needs a choice
    rep = de.tm_winter_fleet(db, game, "france", {"naos": {"nao_f12": "built"}}, 1, "t")
    db.commit()
    assert rep["naos"][0]["dice"] and len(rep["fleets"]) == 2              # France's and Catalonia's in the Gulf of Lion
    ms = admin_api("GET", f"/games/{gid}").json()["game_variables"]["tm_markers"]
    assert not any(m.get("space") == "lion" for m in ms)
    assert next(m for m in ms if m.get("id") == "nao_f12")["space"] in ("built_naos", "turn_track")
    logs = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_winter_fleet").order_by(cm.CastleActionLog.id).all()
    assert logs and logs[-1].action_data["faction"] == "france"


def test_a_sunk_explorer_leaves_the_game():
    port = OFake(_gv(_nao("columbus", space="ocean_7")), dice=[1, 1])     # 2 + crew 3 = 5: sunk
    rep = WF.apply(port, "spain", {"naos": {"columbus": "stay"}})
    assert rep["naos"][0]["removed"]
    assert not any(m.get("id") == "columbus" for m in port._gv["tm_markers"])

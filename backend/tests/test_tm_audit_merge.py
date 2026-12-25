"""The audit of 25 December 2026: what the fixes for its findings showed on the way, or where two of them meet."""
from app.castle import deck_engine as de
from app.castle.games.tm import engagement as E
from app.castle.games.tm import moves as MV
from app.castle.games.tm import naval as N
from app.castle.games.tm import papal_front as PF
from app.castle.games.tm import piracy as PI

D = de._tm_board_def()


def _unit(space, ctype, v=1):
    return {"id": f"u-{space}-{ctype}-{v}", "kind": "unit", "space": space, "ctype": ctype, "v": v}


def test_the_muslim_is_always_at_war_with_the_papacy_and_may_take_rome():
    # 21.7, Enemy of Islam: the chart has no box for that war, so may_control never let him
    for sid in PF.HOMES:
        assert PF.may_control({"tm_markers": []}, "muslim", sid)
        assert not PF.may_control({"tm_markers": []}, "france", sid)


def test_a_boarded_nao_goes_to_its_captors_settlement():
    nao = next(n["id"] for n in MV.raw()["naos"] if n["power"] == "portugal")
    to = MV.raw()["settlements"][0]["id"]
    picks = [{"item": {"kind": "nao", "id": nao}}]
    gv = {"colonies": {to: {"owner": "france"}}, "tm_markers": [{"kind": "nao", "id": nao, "space": "ocean_1"}]}
    assert "Only France" in MV._nao_settlement_block(gv, gv["tm_markers"], to, picks)
    gv["tm_markers"][0]["boarded"] = "france"
    assert MV._nao_settlement_block(gv, gv["tm_markers"], to, picks) is None


def test_after_the_nasrid_surrender_the_muslim_pirates_with_one_navy():
    cls = {q: next(k for k, x in D["catalog"].items() if x.get("power") == q and x.get("unit") == "ns") for q in ("nasrid", "north_africa")}
    gv = {"tm_markers": [_unit("alboran", cls["nasrid"]), _unit("alboran", cls["north_africa"])]}
    assert set(PI.pirates_in(gv, 5, "alboran", "muslim")) == {"nasrid", "north_africa"}
    gv["nasrids_surrender"] = 5
    assert list(PI.pirates_in(gv, 5, "alboran", "muslim")) == ["north_africa"]
    assert N.fleet(gv, 5, "nasrid") == "north_africa" and "nasrid" in PI._navy(gv, "muslim", "north_africa", 5)
    assert E.power_player(gv, "nasrid") == "muslim"

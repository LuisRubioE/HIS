"""TM-013 Emperor Maximilian of Austria, step 1 (20.7): Maximilian's relief of a
Milan or Metz besieged by France, fought at once (castle/games/tm/maximilian.py)."""
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import sieges as SG
from tests.test_rules_tm_engagement import _board, _walk
from tests.test_rules_tm_events import FakeHands

IND = "independent.reg.2-1"


def _gv(cities=("milan",), french=6, inside=2, war=False):
    where = {"france": [(c, french, "france.inf.1") for c in cities],
             "independent": [(c, inside, IND) for c in cities] + ([("war_burgundy", 2, IND)] if war else [])}
    gv = _board(**where)
    gv["tm_vp"] = {"store": {p: [] for p in EV.PLAYERS}, "flags": {}}
    for c in cities:
        gv = SG.record(gv, c, "france", ["france"], None, ["independent"], 1, 1)
    return gv


def _n(port, sid, power):
    f = E.land_at(port._gv, sid).get(power)
    return E.n_units(f["units"]) if f else 0


def _maximilian_at(port):
    return [m.get("space") for m in port._gv["tm_markers"] if m.get("kind") == "leader" and m.get("id") == "maximilian"]


def _run(gv, dice, player="spain", answers=None):
    port = FakeHands(gv, dice=dice)
    p = EV.on_play(port, "TM-013", "TM-013", player)
    if answers:
        EV.answer(port, p["asks"], answers)
    st = port._gv.get("tm_engagement")
    _walk(port, st, {}, stop=("battle",))
    return port


def test_maximilian_wins_breaks_the_siege_and_garrisons_the_city():
    # Maximilian's side: 2 inside + 8 relief + his rating 2 = 12 dice; France: 6 + 1 = 7
    port = _run(_gv(), dice=[6] * 12 + [1] * 7)
    start = port.logged("tm_maximilian_relief_start")[0]
    assert start["inside"] == 2 and start["attacker"]["reg"] == 10
    assert port.logged("tm_maximilian_relief")[0]["result"] == "won"
    assert _n(port, "milan", "france") == 0 and _n(port, "milan", "independent") == 10
    assert "milan" not in E.sieges(port._gv)
    assert _maximilian_at(port) == []                     # he leaves the map after the combat
    assert port._gv["tm_engagement"]["step"] == "done"


def test_maximilian_beaten_only_those_inside_go_back_in():
    port = _run(_gv(), dice=[1] * 12 + [6] * 7)             # 7 hits on Maximilian's 10
    r = port.logged("tm_maximilian_relief")[0]
    assert r["result"] == "lost" and r["garrison"] == 2 and r["removed"] == 1
    assert _n(port, "milan", "independent") == 2 and _n(port, "milan", "france") == 6
    assert "milan" in E.sieges(port._gv) and _maximilian_at(port) == []


def test_equal_hits_four_go_inside_the_rest_removed():
    port = _run(_gv(), dice=[6, 6] + [1] * 10 + [6, 6] + [1] * 5)
    r = port.logged("tm_maximilian_relief")[0]
    assert r["result"] == "tie" and r["garrison"] == 4
    assert _n(port, "milan", "independent") == 4 and _n(port, "milan", "france") == 4


def test_both_cities_in_the_order_chosen_then_maximilian_to_the_foreign_war():
    gv = _gv(cities=("milan", "metz"), war=True)
    port = FakeHands(gv, dice=([6] * 12 + [1] * 7) * 2)
    p = EV.on_play(port, "TM-013", "TM-013", "spain")
    assert p["asks"] == "spain" and {o["value"] for o in p["form"]["fields"][0]["options"]} == {"milan", "metz"}
    EV.answer(port, "spain", {"first": ["metz"]})
    _walk(port, port._gv.get("tm_engagement"), {}, stop=("battle",))
    _walk(port, port._gv.get("tm_engagement"), {}, stop=("battle",))
    places = [r["place"] for r in port.logged("tm_maximilian_relief")]
    assert places == ["Metz", "Milan"]
    assert not E.sieges(port._gv)
    assert _maximilian_at(port) == ["war_burgundy"]       # step 4, once the relief is over
    assert _n(port, "war_burgundy", "independent") == 7


def test_played_by_france_spain_fights_for_maximilian():
    port = _run(_gv(), dice=[6] * 12 + [1] * 7, player="france")
    assert port.logged("tm_maximilian_relief_start")[0]["player"] == "spain"


def test_no_siege_no_battle():
    gv = _board(independent=[("milan", 3, IND)])
    gv["tm_vp"] = {"store": {p: [] for p in EV.PLAYERS}, "flags": {}}
    port = FakeHands(gv)
    EV.on_play(port, "TM-013", "TM-013", "spain")
    assert not port.logged("tm_maximilian_relief_start") and _n(port, "milan", "independent") == 8

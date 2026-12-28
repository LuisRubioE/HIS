"""TM: a Nao's voyage between Ocean Zones (castle/games/tm/exploration.py; 16.1 and 16.6
of the printed rulebook)."""
import copy

from app.castle import models as cm
from app.castle.games.tm import exploration as X
from app.castle.games.tm import weddings as W
from tests.conftest import FACTIONS
from tests.test_rules_tm_engagement import D

NAO = lambda nid, sp, dmg=False: dict({"kind": "nao", "id": nid, "space": sp}, **({"damaged": True} if dmg else {}))


def test_the_tables():
    assert X.navigation([2, 3], 0, False) == "sunk" and X.navigation([3, 3], 0, False) == "damaged"
    assert X.navigation([3, 3], 1, True) == "ok"
    assert X.terra_incognita([2, 2], 1, 0, False) == "sunk" and X.terra_incognita([2, 2], 1, 0, True) == "stay"
    assert X.terra_incognita([3, 4], 0, 0, False) == "damaged" and X.terra_incognita([4, 5], 0, 0, False) == "explored"
    assert X.terra_incognita([5, 5], 1, 0, False) == "cartography"


def test_where_a_nao_may_go():
    assert X.where_problem("ocean_1", "portugal", 1, False, False) is None
    assert "Ocean Zone 1" in X.where_problem("ocean_2", "portugal", 1, False, False)
    assert X.where_problem("ocean_3", "portugal", 2, False, True) is None                  # School of Sagres
    assert "only Portugal" in X.where_problem("ocean_1", "spain", 2, False, False)
    assert X.where_problem("ocean_3", "spain", 3, False, False) is None
    assert "Overseas Voyages" in X.where_problem("ocean_4", "spain", 4, False, False)
    assert X.where_problem("ocean_4", "spain", 4, True, False) is None
    assert X.border("ocean_1", "ocean_A") == "red" and X.border("ocean_1", "ocean_2") == "blue"


def _gv(*naos):
    ms = copy.deepcopy(D["initial"]) + [dict(n) for n in naos]
    return {"tm_board": True, "tm_markers": ms}


def _dice(seq):
    it = iter(seq)
    return lambda why: [next(it), next(it)]


def test_a_voyage_explores_and_the_others_follow():
    gv = _gv(NAO("nao_p11", "ocean_1"), NAO("nao_p12", "ocean_1"))
    W.EXPLORER_POWER  # noqa
    gv2, left, rep = X.voyage(gv, 3, "portugal", "ocean_1", "ocean_2", [{"item": {"kind": "nao", "id": "nao_p11"}},
                              {"item": {"kind": "nao", "id": "nao_p12"}}], _dice([4, 5]), {})
    assert rep["terra"]["result"] == "explored" and len(left) == 2 and W.explored_by(gv2, "ocean_2", "portugal")
    gv2, left, rep = X.voyage(gv, 3, "portugal", "ocean_1", "ocean_2", [{"item": {"kind": "nao", "id": "nao_p11"}},
                              {"item": {"kind": "nao", "id": "nao_p12"}}], _dice([3, 3]), {})
    assert rep["terra"]["result"] == "damaged" and left == []                       # nobody advances
    assert next(m for m in gv2["tm_markers"] if m.get("id") == "nao_p11")["damaged"]


def test_a_hazardous_passage_and_the_canaries():
    gv = _gv(NAO("nao_p11", "ocean_1", dmg=True))
    W_ = W
    gv["tm_markers"].append({"kind": "control", "space": "ocean_A", "power": W_.EXPLORER_POWER["portugal"], "shape": "hex"})
    gv2, left, rep = X.voyage(gv, 4, "portugal", "ocean_1", "ocean_A", [{"item": {"kind": "nao", "id": "nao_p11"}}],
                              _dice([3, 3]), {"overseas": True})
    assert rep["navigation"][0]["result"] == "sunk" and left == []                 # already damaged: sunk
    assert next(m for m in gv2["tm_markers"] if m.get("id") == "nao_p11")["space"] == "turn_track"
    gv2, left, rep = X.voyage(gv, 4, "portugal", "ocean_1", "ocean_A", [{"item": {"kind": "nao", "id": "nao_p11"}}],
                              _dice([]), {"overseas": True, "canaries5": True})
    assert rep["navigation"] == [] and len(left) == 1                              # five Canary Islands: no check
    gv2, left, rep = X.voyage(gv, 4, "portugal", "ocean_1", "ocean_A", [{"item": {"kind": "nao", "id": "nao_p11"}}],
                              _dice([]), {"overseas": True, "pilot": True})
    assert rep["navigation"] == [] and len(left) == 1                              # Experienced Pilot: no check either


def test_zone_1_to_a_has_two_arrows_and_columbus_one_on_his_first_try():
    # the printed map: two arrows between Zones 1 and A, one on the other Hazardous Passages (2.5);
    # 16.7: Columbus's first attempt to explore Zone A, "from two to one"
    assert X.arrows("ocean_1", "ocean_A") == 2 and X.arrows("ocean_2", "ocean_B") == 1
    assert X.arrows("ocean_3", "ocean_4") == 1 and X.arrows("ocean_1", "ocean_2") == 0
    gv = _gv(NAO("nao_p11", "ocean_1"))
    gv["tm_markers"].append({"kind": "control", "space": "ocean_A", "power": W.EXPLORER_POWER["portugal"], "shape": "hex"})
    _g, left, rep = X.voyage(gv, 4, "portugal", "ocean_1", "ocean_A", [{"item": {"kind": "nao", "id": "nao_p11"}}],
                             _dice([6, 6, 6, 6]), {"overseas": True})
    assert len(rep["navigation"]) == 2 and len(left) == 1
    _g, left, rep = X.voyage(gv, 4, "portugal", "ocean_1", "ocean_A", [{"item": {"kind": "nao", "id": "nao_p11"}}],
                             _dice([1, 1]), {"overseas": True})
    assert len(rep["navigation"]) == 1 and rep["navigation"][0]["result"] == "sunk"   # no second roll once sunk
    gv = _gv(NAO("columbus", "ocean_1"))
    g2, _left, rep = X.voyage(gv, 4, "spain", "ocean_1", "ocean_A", [{"item": {"kind": "nao", "id": "columbus"}}],
                              _dice([6, 6, 2, 2]), {"overseas": True})
    assert len(rep["navigation"]) == 1 and g2.get(X.COLUMBUS_A)
    g2["tm_markers"] = [m if m.get("id") != "columbus" else dict(m, space="ocean_1") for m in g2["tm_markers"]
                        if not (m.get("kind") == "control" and m.get("space") == "ocean_A")]
    _g, _left, rep = X.voyage(g2, 4, "spain", "ocean_1", "ocean_A", [{"item": {"kind": "nao", "id": "columbus"}}],
                              _dice([6, 6, 6, 6, 6, 6]), {"overseas": True})
    assert len(rep["navigation"]) == 2                                              # the second try: two


def test_two_naos_at_most_on_the_exploration_map():
    gv = _gv(NAO("nao_p11", "ocean_1"), NAO("nao_p12", "ocean_2"), NAO("nao_p01", "built_naos"))
    gv["tm_markers"].append({"kind": "control", "space": "ocean_1", "power": "portugal", "shape": "hex"})
    _gv2, _left, rep = X.voyage(gv, 3, "portugal", "built_naos", "ocean_1", [{"item": {"kind": "nao", "id": "nao_p01"}}],
                                _dice([]), {})
    assert any("two Naos" in w for w in rep["warnings"])


def test_the_route(new_game, admin_api, player_api, db, monkeypatch):
    from app.castle import deck_engine as de
    g = new_game("tm")
    gid = g["id"]
    ms = copy.deepcopy(D["initial"]) + [NAO("nao_p11", "built_naos")]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": ms}})
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_rules": {"engagement": True, "enforce": False}}})   # not about enforcement
    seq = iter([6, 6])

    class R:
        def die(self, sides=6, *, why=""):
            return next(seq)
    monkeypatch.setattr(de, "rng_for", lambda db, game: R())
    portugal = player_api(f"p{FACTIONS['tm'].index('portugal') + 1}")
    r = portugal("POST", f"/games/{gid}/tm/move", json={"from": "built_naos", "to": "ocean_1",
                                                         "picks": [{"item": {"kind": "nao", "id": "nao_p11"}}]},
                 params={"faction": "portugal"}).json()
    gv = admin_api("GET", f"/games/{gid}").json()["game_variables"]
    assert next(m for m in gv["tm_markers"] if m.get("id") == "nao_p11")["space"] == "ocean_1"
    assert W.explored_by(gv, "ocean_1", "portugal")
    assert any(x["type"] == "cart_ocean_1" for x in gv["tm_vp"]["store"]["portugal"])     # 12 + 1: Cartography
    kinds = [x.action_type for x in db.query(cm.CastleActionLog).filter_by(game_id=gid).order_by(cm.CastleActionLog.id)]
    assert "tm_nao_voyage" in kinds and "tm_cartography" in kinds

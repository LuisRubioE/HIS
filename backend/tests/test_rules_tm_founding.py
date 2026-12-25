"""TM: founding a settlement on the server (castle/games/tm/founding.py)."""
import pytest

from app.castle.games.tm import engagement as E
from app.castle.games.tm import founding as F
from tests.test_rules_tm_events import _gv


def _with_nao(nid="nao_p01", zone="ocean_1", **gv_extra):
    gv = _gv()
    gv.update(gv_extra)
    gv["colonies"] = {}
    gv["tm_markers"].append({"kind": "nao", "id": nid, "space": zone})
    return gv


def test_portugal_founds_and_the_nao_goes_to_the_turn_track():
    gv = _with_nao()
    opts = F.options(gv, 3, "portugal")
    assert {o["colony"] for o in opts} == {"cape_verde", "elmina", "guinea"}
    assert next(o for o in opts if o["colony"] == "elmina")["warnings"]         # its own space first
    r = F.found(gv, 3, "portugal", "nao_p01", "cape_verde")
    assert not r["warnings"] and F.nao_at(gv, "nao_p01")["space"] == "turn_track"
    assert gv[F.KEY]["zones"] == ["ocean_1"]


def test_the_refusals():
    gv = _with_nao(nid="nao_s01")
    with pytest.raises(E.Refused):
        F.found(gv, 3, "spain", "nao_s01", "cape_verde")                       # reserved for Portugal
    with pytest.raises(E.Refused):
        F.found(gv, 3, "portugal", "nao_s01", "elmina")                         # not his Nao
    with pytest.raises(E.Refused):
        F.found(gv, 3, "spain", "nao_s01", "sao_tome")                          # not in the Nao's zone
    gv["colonies"] = {"elmina": {"owner": "portugal", "ocean": "ocean_1"}}
    with pytest.raises(E.Refused):
        F.found(gv, 3, "spain", "nao_s01", "elmina")                            # taken


def test_the_warnings():
    gv = _with_nao()
    assert "Turns 1 and 2" in " ".join(F.found(gv, 1, "portugal", "nao_p01", "elmina")["warnings"])
    gv = _with_nao(tm_sagres_played=True)
    assert not any("Turns 1 and 2" in w for w in F.found(gv, 1, "portugal", "nao_p01", "cape_verde")["warnings"])
    gv = _with_nao(nid="nao_s01", peace_alcacovas=True)
    assert "Alcaçovas" in " ".join(F.found(gv, 3, "spain", "nao_s01", "elmina")["warnings"])
    gv = _with_nao(nid="nao_s01", zone="ocean_5", treaty_tordesillas=True, peace_alcacovas=True)
    from app.castle.games.tm import diplomacy as DIP
    broken = dict(gv, tm_markers=list(gv["tm_markers"]), peace_alcacovas=False)   # a war broke it (tm_watch_treaties)
    assert not F.found(broken, 5, "spain", "nao_s01", "goa")["warnings"]
    DIP._set_relation(gv, "spain", "portugal", "peace")
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("kind") != "nao"] + [{"kind": "nao", "id": "nao_s01", "space": "ocean_5"}]
    assert "Tordesillas" in " ".join(F.found(gv, 5, "spain", "nao_s01", "goa")["warnings"])
    gv = _with_nao()
    gv["tm_impulse"] = {"turn": 3, "n": 4}
    gv["tm_markers"].append({"kind": "nao", "id": "nao_p11", "space": "ocean_1"})
    F.found(gv, 3, "portugal", "nao_p01", "cape_verde")
    gv["colonies"]["cape_verde"] = {"owner": "portugal", "ocean": "ocean_1"}
    assert "single impulse" in " ".join(F.found(gv, 3, "portugal", "nao_p11", "elmina")["warnings"])


def test_overseas_voyage_vp():
    gv = _with_nao(nid="columbus", zone="ocean_7")
    r = F.found(gv, 5, "spain", "columbus", "cuba")
    assert r["vp"]["vp"] == 2 and r["vp"]["type"] == "vp_voyages_s"
    gv["tm_markers"].append({"kind": "nao", "id": "nao_s11", "space": "ocean_7"})
    gv["colonies"]["cuba"] = {"owner": "spain", "ocean": "ocean_7"}
    assert F.found(gv, 5, "spain", "nao_s11", "panama")["vp"] is None            # only the first
    gv = _with_nao(nid="nao_p11", zone="ocean_7")
    assert F.found(gv, 5, "portugal", "nao_p11", "cuba")["vp"] == {"player": "portugal", "type": "vp_voyages_1", "vp": 1,
                                                                   "label": "Overseas Voyage (1 VP)"}



def test_the_route(new_game, admin_api, player_api, db):
    import copy
    from app.castle import deck_engine as de
    from app.castle import models as cm
    from tests.conftest import FACTIONS, tm_headlines_over
    from tests.test_rules_tm_engagement import D
    g = new_game("tm")
    gid = g["id"]
    ms = copy.deepcopy(D["initial"]) + [{"kind": "nao", "id": "nao_p01", "space": "ocean_1"}]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": ms, "tm_board": True}})
    for i in range(3):
        card = cm.CastleCard(game_type_code="tm", card_natural_id=f"TM-NRF{i}", name=f"res {i}", deck_type="naval")
        db.add(card)
        db.flush()
        db.add(cm.CastleGameCardInstance(game_id=gid, card_id=card.id, deck_type="naval", state="in_deck", draw_order=i))
    db.commit()
    # 16.6: founding is the Nao's move in a Naval Move of his own impulse (PIRACY-3)
    tm_headlines_over(db, gid)
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    de.tm_impulse_note(db, game, next(p for p in game.players if p.faction == "portugal"), "ops", None, "t", cp=2)
    db.commit()
    portugal = player_api(f"p{FACTIONS['tm'].index('portugal') + 1}")
    spain = player_api(f"p{FACTIONS['tm'].index('spain') + 1}")
    found = lambda who, fac, col, nao="nao_p01": who("POST", f"/games/{gid}/tm/found-settlement", params={"faction": fac},
                                                     json={"nao": nao, "colony": col}, ok=False)
    assert found(spain, "spain", "cape_verde").status_code in (400, 403)     # not Spain's Nao
    r = found(portugal, "portugal", "cape_verde")
    assert r.status_code == 200, r.text
    gv = admin_api("GET", f"/games/{gid}").json()["game_variables"]
    col = gv["colonies"]["cape_verde"]
    assert col["owner"] == "portugal" and col["resource_id"]
    assert next(m for m in gv["tm_markers"] if m.get("id") == "nao_p01")["space"] == "turn_track"
    db.expire_all()
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_settlement_founded").count() == 1
    assert found(portugal, "portugal", "arguin").status_code == 400          # the Nao is on the Turn Track now


def test_the_settlement_counters_of_each_player():
    """16.6: "only ... if additional settlement counters for your player remain in the counter mix"."""
    ids = [x["id"] for x in F.mv.raw()["settlements"] if x["id"] != "elmina"]
    own = lambda who, n: {i: {"owner": who, "ocean": "ocean_8"} for i in ids[:n]}
    for who, n in (("spain", 10), ("portugal", 12), ("france", 4), ("muslim", 4)):
        gv = _with_nao(nid="nao_s01")
        gv["colonies"] = own(who, n - 1)
        assert F.counters_left(gv, 3, who) == 1
        gv["colonies"] = own(who, n)
        assert F.counters_left(gv, 3, who) == 0
    gv["colonies"] = own("spain", 10)
    assert not F.options(gv, 3, "spain")
    with pytest.raises(E.Refused, match="counter"):
        F.found(gv, 3, "spain", "nao_s01", "elmina")


def test_the_fifth_muslim_counter():
    """20.1 Gibraltar before Zahara, 20.2 Ceuta: a fifth, kept; never a sixth."""
    gv = _with_nao()
    assert F.counters_left(gv, 3, "muslim") == 4
    assert F.counters_left(dict(gv, gibraltar_before_zahara=True, tm_fifth_settlement=True), 3, "muslim") == 5
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") == "control" and m.get("space") == "ceuta")] + \
        [{"kind": "control", "space": "ceuta", "power": "north_africa", "shape": "key"}]
    assert F.counters_left(gv, 3, "muslim") == 5


def test_ceuta_once_muslim_leaves_the_fifth_counter(new_game, admin_api, db):
    from app.castle import deck_engine as de
    from app.castle import models as cm
    gid = new_game("tm")["id"]
    ms = [m for m in de._tm_board_def()["initial"] if not (m.get("kind") == "control" and m.get("space") == "ceuta")]
    ceuta = {"kind": "control", "space": "ceuta", "power": "north_africa", "shape": "key"}
    for markers in (ms + [ceuta], ms):
        admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": markers, "tm_board": True}})
        db.expire_all()
        game = db.query(cm.CastleGame).get(gid)
        de.tm_watch_treaties(db, game, 1, "t")
        db.commit()
        assert game.game_variables["tm_fifth_settlement"] and F.counters_left(game.game_variables, 3, "muslim") == 5

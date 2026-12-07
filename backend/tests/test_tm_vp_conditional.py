"""22.3 conditional VP, worked out by the server (tm_vp.conditional), and the
once-only facts kept by tm_vp._record (Allah is Great, Atlantic Coast Supremacy)."""
import copy

from app.castle import models as cm
from app.castle import tm_vp
from app.castle.deck_engine import _tm_board_def
from app.castle.games.tm import diplomacy as DIP


def _ms():
    return copy.deepcopy(_tm_board_def()["initial"])


def _ctrl(ms, sid, power):
    ms[:] = [m for m in ms if not (m.get("kind") == "control" and m.get("space") == sid)]
    ms.append({"kind": "control", "space": sid, "power": power, "shape": "square"})


def _cond(gv, turn=4):
    return {p: {x["type"]: x["vp"] for x in v["cond_list"]} for p, v in tm_vp.compute(gv, turn).items()}


def test_granada_counts_for_the_muslim_only_while_he_holds_it():
    ms = _ms()
    gv = {"tm_markers": ms}
    assert _cond(gv)["muslim"].get("vp_granada") == 1
    _ctrl(ms, "granada", "castile")
    assert "vp_granada" not in _cond(gv)["muslim"]


def test_anfa_one_to_the_muslim_two_to_portugal():
    ms = _ms()
    gv = {"tm_markers": ms}
    assert _cond(gv)["muslim"].get("vp_anfa_m") == 1
    _ctrl(ms, "anfa", "portugal")
    c = _cond(gv)
    assert "vp_anfa_m" not in c["muslim"] and c["portugal"].get("vp_anfa_p") == 2


def test_tunis_only_after_the_algiers_regency():
    ms = _ms()
    _ctrl(ms, "tunis", "north_africa")
    gv = {"tm_markers": ms}
    assert "vp_tunis" not in _cond(gv)["muslim"]
    gv["algiers_regency"] = True
    assert _cond(gv)["muslim"].get("vp_tunis") == 1


def test_algiers_is_nobodys_before_the_regency_and_a_berber_home_after():
    ms = _ms()
    _ctrl(ms, "algiers", "north_africa")
    gv = {"tm_markers": ms}
    before = tm_vp.compute(gv, 4)["muslim"]
    assert "algiers" not in before["spaces"]
    gv["algiers_regency"] = True
    after = tm_vp.compute(gv, 4)["muslim"]
    assert "algiers" in after["spaces"] and after["base"] > before["base"]


def test_oran_and_bejaia_after_cisneros_regent_and_for_spain_under_cisneros():
    ms = _ms()
    for s in ("oran", "bejaia"):
        _ctrl(ms, s, "north_africa")
    gv = {"tm_markers": ms}
    assert not {"vp_oran_m", "vp_bejaia_m"} & set(_cond(gv)["muslim"])
    gv["cisneros_regent"] = True
    assert {"vp_oran_m", "vp_bejaia_m"} <= set(_cond(gv)["muslim"])
    for s in ("oran", "bejaia", "badis", "melilla"):
        _ctrl(ms, s, "castile")
    gv["rulers"] = {"spain": "cardinal_cisneros"}
    c = _cond(gv)["spain"]
    assert c.get("vp_oran_s") == 1 and c.get("vp_bejaia_s") == 1 and c.get("vp_badis_melilla") == 1
    gv["rulers"] = {"spain": "ferdinand_ii"}
    assert not set(_cond(gv)["spain"]) & {"vp_oran_s", "vp_bejaia_s", "vp_badis_melilla"}


def test_dynastic_rights_over_naples_need_naples_and_two_strategic_spaces():
    ms = _ms()
    strat = [s for s, sp in _tm_board_def()["spaces"].items()
             if sp.get("home") == "naples" and sp.get("type") == "strategic"]
    assert len(strat) >= 2
    _ctrl(ms, "naples", "france")
    _ctrl(ms, strat[0], "france")
    gv = {"tm_markers": ms, "naples_dissolved": True}
    assert "vp_naples_f" not in _cond(gv)["france"]
    _ctrl(ms, strat[1], "france")
    assert _cond(gv)["france"].get("vp_naples_f") == 1
    gv["naples_dissolved"] = False
    assert "vp_naples_f" not in _cond(gv)["france"]


def test_gaeta_cerignola_garigliano_are_simple_until_ferrante_dies():
    ms = _ms()
    _ctrl(ms, "gaeta", "france")
    gv = {"tm_markers": ms}
    assert "gaeta" not in tm_vp.compute(gv, 4)["france"]["spaces"]
    gv["naples_dissolved"] = True
    assert "gaeta" in tm_vp.compute(gv, 4)["france"]["spaces"]


def test_metz_milan_ragusa_and_the_three_treaties():
    ms = _ms()
    for s in ("metz", "milan", "ragusa"):
        _ctrl(ms, s, "france")
    gv = {"tm_markers": ms, "tm_vp": {"store": {}, "flags": {"france": {"etaples": True, "senlis": True}}}}
    c = _cond(gv)["france"]
    assert c.get("vp_metz_f") == 1 and c.get("vp_milan_f") == 1 and c.get("vp_ragusa_f") == 1
    assert "vp_treaties" not in c
    gv["treaty_barcelona"] = True
    assert "vp_treaties" not in _cond(gv)["france"]          # 21.7: also Nice or Modena, and Florence, Venice or Genoa
    _ctrl(ms, "modena", "france")
    assert "vp_treaties" not in _cond(gv)["france"]
    _ctrl(ms, "genoa", "france")
    assert _cond(gv)["france"].get("vp_treaties") == 2
    _ctrl(ms, "milan", "independent")
    assert "vp_treaties" not in _cond(gv)["france"]


def test_the_canaries():
    ms = _ms()
    gv = {"tm_markers": ms}
    for s in tm_vp.CANARY["Gran Canaria"]:
        _ctrl(ms, s, "castile")
    c = _cond(gv)["spain"]
    assert c.get("vp_gran_canaria") == 1 and "vp_canaries" not in c
    for isl, sps in tm_vp.CANARY.items():
        for s in sps:
            _ctrl(ms, s, "castile")
    c = _cond(gv)["spain"]
    assert c.get("vp_gran_canaria") == 1 and c.get("vp_tenerife") == 1 and c.get("vp_canaries") == 1


def test_old_hand_placed_markers_of_these_kinds_count_for_nothing():
    ms = _ms()
    _ctrl(ms, "granada", "castile")
    gv = {"tm_markers": ms, "tm_vp": {"store": {"muslim": [{"type": "vp_granada", "vp": 1}], "france": [],
                                                 "spain": [], "portugal": []}}}
    m = tm_vp.compute(gv, 4)["muslim"]
    assert m["items"] == 0 and "vp_granada" not in {x["type"] for x in m["cond_list"]}


def _save(admin_api, gid, gv):
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": gv})


def _gv(db, gid):
    db.expire_all()
    return db.get(cm.CastleGame, gid).game_variables


def test_allah_is_great_stays_after_rome_is_lost(new_game, admin_api, db):
    g = new_game("tm")
    ms = _ms()
    _save(admin_api, g["id"], {"tm_markers": ms})
    assert not (_gv(db, g["id"]).get("tm_vp_once") or {}).get("allah")
    _ctrl(ms, "rome", "north_africa")
    _save(admin_api, g["id"], {"tm_markers": ms})
    assert (_gv(db, g["id"])["tm_vp_once"] or {}).get("allah")
    _ctrl(ms, "rome", "papacy")
    _save(admin_api, g["id"], {"tm_markers": ms})
    gv = _gv(db, g["id"])
    assert any(x["type"] == "vp_allah" and x["vp"] == 5 for x in gv["tm_vp_cond"]["muslim"])


def test_atlantic_supremacy_is_lost_at_the_peace_after_a_war(new_game, admin_api, db):
    g = new_game("tm")
    ms = _ms()
    for s in tm_vp.ATLANTIC:
        _ctrl(ms, s, "portugal")
    gv = {"tm_markers": ms}
    DIP._set_relation(gv, "portugal", "north_africa", None)
    _save(admin_api, g["id"], gv)
    got = _gv(db, g["id"])
    assert got["tm_vp_once"]["atlantic"]["lost"] is False
    assert any(x["type"] == "vp_atlantic_3" for x in got["tm_vp_cond"]["portugal"])
    # a port is lost: the 3 VP stay (first time only)
    _ctrl(ms, "safi", "north_africa")
    _save(admin_api, g["id"], {"tm_markers": ms})
    assert any(x["type"] == "vp_atlantic_3" for x in _gv(db, g["id"])["tm_vp_cond"]["portugal"])
    # war, then peace: lost
    gv = {"tm_markers": ms}
    DIP._set_relation(gv, "portugal", "north_africa", "war")
    _save(admin_api, g["id"], gv)
    assert _gv(db, g["id"])["tm_vp_once"]["atlantic"]["war_seen"] is True
    DIP._set_relation(gv, "portugal", "north_africa", None)
    _save(admin_api, g["id"], gv)
    got = _gv(db, g["id"])
    assert got["tm_vp_once"]["atlantic"]["lost"] is True
    assert not any(x["type"] == "vp_atlantic_3" for x in got["tm_vp_cond"]["portugal"])

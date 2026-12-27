"""TM-129 Ottoman-Venetian War (20.9; castle/games/tm/ov_war.py): a naval Foreign
War between the Christian and Muslim units on its card."""
import pytest

from app.castle import deck_engine as de
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import ov_war as OV
from tests.test_rules_tm_engagement import _board
from tests.test_rules_tm_events import FakeHands


def _gv(*extra):
    import copy
    gv = _board()
    gv.pop("tm_window_cfg")                               # nobody asks to be asked for Admiralty after the rolls (TM-047)
    gv["tm_markers"] = [copy.deepcopy(m) for m in de._tm_board_def()["initial"]] + list(extra)
    gv["tm_vp"] = {"store": {p: [] for p in EV.PLAYERS}, "flags": {}}
    return gv


def _on_card(port):
    return sorted((m.get("ctype") or m.get("id")) for m in port._gv["tm_markers"] if m.get("space") == OV.BOX)


def _at(port, lid):
    return next((m.get("space") for m in port._gv["tm_markers"] if m.get("kind") == "leader" and m.get("id") == lid), None)


def _vp(port, p):
    return sum(x["vp"] for x in port._gv["tm_vp"]["store"].get(p, []) if x.get("type") == "vp_ov_war")


def _units(port, sid, ctype):
    return sum(1 for m in port._gv["tm_markers"] if m.get("space") == sid and m.get("ctype") == ctype)


def test_the_event_sets_up_the_war_and_offers_a_free_round():
    port = FakeHands(_gv())
    p = EV.on_play(port, "TM-129", "TM-129", "spain")
    assert _on_card(port) == sorted(["spain.nsw", "venice.nsw"] + ["ottoman.ns"] * 3 + ["gran_capitan", "kemal_reis"])
    assert p["asks"] == "spain" and p["data"]["step"] == "ov_free"
    assert OV.state(port._gv)["player"] == "spain" and OV.venice_by(port._gv) == "portugal"   # Venice inactive
    assert EV.answer(port, "spain", {"go": ["no"]}) is None and port.cps == [("spain", 2)]


def test_free_round_christian_victory_and_the_way_home():
    # Christians: 2 units x2 + the Great Captain 2 (free round of a Christian event) + 1 for acting = 7; Muslims 3x2 + Kemal = 7
    port = FakeHands(_gv(), dice=[6] * 7 + [1] * 7)
    EV.on_play(port, "TM-129", "TM-129", "spain")
    p = EV.answer(port, "spain", {"go": ["yes"]})
    r = port.logged("tm_ov_war_round")[0]
    assert len(r["christian"]["dice"]) == 7 and len(r["muslim"]["dice"]) == 7 and r["ottoman_sunk"] == 3
    assert p["asks"] == "spain" and p["data"]["step"] == "ov_end"          # which Spanish port in Italy or Sicily
    port_choice = p["form"]["fields"][0]["options"][0]["value"]
    p = EV.answer(port, "spain", {"port": [port_choice]})
    assert p["nid"] == "12.5/place" and p["asks"] == "spain"               # where the Great Captain comes home, Spain's choice
    assert EV.answer(port, "spain", {"p0": ["toledo" if "toledo" in str(p["form"]) else "seville"]}) is None
    assert _units(port, "venice", "venice.nsw") == 1 and _units(port, "venice", "venice.reg.1w") == 1
    assert _units(port, port_choice, "spain.nsw") == 1 and _units(port, port_choice, "aragon.reg.1w") == 1
    assert _vp(port, "spain") == 1 and _vp(port, "portugal") == 1 and _vp(port, "muslim") == 0
    assert _at(port, "gran_capitan") not in (OV.BOX, None) and _at(port, "kemal_reis") not in (OV.BOX, None)
    assert not OV.state(port._gv) and port._gv["tm_ov_war"]["winner"] == "christian"
    assert port.cps == [("spain", 2)]                                        # the card's CP, once


def test_the_player_spending_the_cp_chooses_the_christian_losses():
    port = FakeHands(_gv(), dice=[1] * 5 + [6, 6] + [1] * 6)              # the Muslim acts: 2 hits = 1 Christian sunk
    OV.setup(port, "spain")
    form = OV.fight(port, "muslim", cp=1)
    r = port.logged("tm_ov_war_round")[0]
    assert r["christian"]["great_captain"] == 1 and len(r["christian"]["dice"]) == 5 and len(r["muslim"]["dice"]) == 8
    assert form["who"] == "muslim" and {o["value"] for o in form["fields"][0]["options"]} == {"spain", "venice"}
    assert OV.take_losses(port, ["venice"]) is None
    assert [m["ctype"] for m in OV.ships(port._gv, "christian")] == ["spain.nsw"] and OV.state(port._gv)


def test_two_cp_give_the_great_captain_two_dice():
    port = FakeHands(_gv(), dice=[1] * 7 + [1] * 7)
    OV.setup(port, "muslim")
    OV.fight(port, "spain", cp=2)
    assert port.logged("tm_ov_war_round")[0]["christian"]["great_captain"] == 2


def test_muslim_victory_home_as_corsairs_with_kemal_and_2_vp():
    port = FakeHands(_gv(), dice=[1] * 5 + [6] * 8)                        # 8 hits: 4 sinks, both Christians gone
    port.turn = lambda: 5                                                  # the card's turn: the Berber Sultanates are in play
    OV.setup(port, "spain")
    form = OV.fight(port, "muslim", cp=1)
    assert form["who"] == "muslim" and form["data"]["step"] == "ov_end"
    dest = form["fields"][0]["options"][0]["value"]
    OV.finish(port, dest, "C")
    assert sum(1 for m in port._gv["tm_markers"] if m.get("space") == dest and m.get("ctype") == "ottoman.ns" and m.get("face") == "C") == 3
    assert _units(port, dest, "ottoman.reg.1w") == 3 and _units(port, dest, "ottoman.reg.1") == 0
    assert _at(port, "kemal_reis") == dest and _vp(port, "muslim") == 2


def test_kemal_back_only_for_this_war_when_barbarossa_replaced_him():
    gv = _gv({"kind": "leader", "id": "barbarossa", "space": "tunis"})
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") == "leader" and m.get("id") == "kemal_reis")]
    port = FakeHands(gv, dice=[6] * 6 + [1] * 7)
    OV.setup(port, "spain")
    assert _at(port, "kemal_reis") == OV.BOX
    form = OV.fight(port, "spain", cp=1)                                   # 6 hits: 3 sinks, the Muslims gone
    OV.finish(port, form["fields"][0]["options"][0]["value"])              # the Spanish squadron's port
    p = port._gv.get("tm_ov_war")
    assert not p["active"] and _at(port, "kemal_reis") is None and _at(port, "barbarossa") == "tunis"


def test_venice_allied_to_the_muslim_is_deactivated_and_portugal_fights_it():
    gv = _gv()
    gv["tm_minors"] = {"venice": {"control": "north_africa"}}
    port = FakeHands(gv)
    OV.setup(port, "spain")
    assert port.logged("tm_ov_war_start")[0]["venice_deactivated"]
    assert OV.venice_by(port._gv) == "portugal" and set(OV.fighters(port._gv)) == {"spain", "portugal", "muslim"}
    with pytest.raises(E.Refused):
        OV.fight(port, "france")


def test_fight_through_the_route_spends_the_cp(new_game, admin_api, db, monkeypatch):
    from app.castle import models as cm
    g = new_game("tm")
    game = db.get(cm.CastleGame, g["id"])
    gv = dict(game.game_variables or {}, **_gv())
    de._tm_save_gv(db, game, gv)
    db.commit()
    from app.castle.games.tm.events_db import EventPort
    OV.setup(EventPort(db, game, None, "t"), "spain")
    db.commit()
    spent = []
    monkeypatch.setattr(de, "tm_spend_cp", lambda db, game, p, a, *x, cp=None, **k: spent.append((p, a, cp)))
    r = admin_api("POST", f"/games/{g['id']}/tm/foreign-war", params={"faction": "spain"},
                  json={"box": "ottoman_venetian_war", "two_cp": True})
    assert r.status_code == 200 and spent == [("spain", "foreign_war", 2)]
    r = admin_api("POST", f"/games/{g['id']}/tm/foreign-war", params={"faction": "france"},
                  json={"box": "ottoman_venetian_war"}, ok=False)
    assert r.status_code == 400



def test_during_the_war_the_muslim_rolls_for_venice_but_cannot_make_it_his_ally():
    """20.9: Venice 'will not be able to ally to the Muslim player while this war is active'."""
    from app.castle.games.tm import minors as MN
    port = FakeHands(_gv())
    OV.setup(port, "spain")
    gv = port._gv
    gv["tm_minors"] = {"venice": {"control": "france"}}
    out, j = MN.apply(gv, "venice", "all", None, None, {"muslim": 9}, lambda n: [1] * n, 1)
    assert j["winner"] == "muslim" and j["barred"]
    assert MN.minor_state(out, "venice", de._tm_board_def()["powers"])["control"] is None   # France loses it; not the Muslim's
    gv["tm_ov_war"]["active"] = False                                     # after the war he may
    out, j = MN.apply(gv, "venice", "all", None, None, {"muslim": 9}, lambda n: [1] * n, 1)
    assert not j.get("barred") and MN.minor_state(out, "venice", de._tm_board_def()["powers"])["control"] == "north_africa"


def test_a_free_war_on_venice_won_by_the_muslim_leaves_it_isolated():
    port = FakeHands(_gv(), dice=[1, 6])                                 # Spain declares on Venice: France 1+2, Muslim 6+1
    OV.setup(port, "france")
    EV.on_play(port, "TM-124", "TM-124", "spain")
    p = EV.answer(port, "spain", {"war": ["spain|venice"]})
    assert p["asks"] == "spain" and EV.answer(port, "spain", {"minor": ["genoa"]}) is None      # the influence after the war
    i = port.logged("tm_minor_intervention")[0]
    assert i["faction"] == "muslim" and i["barred"] and not i["intervene"]

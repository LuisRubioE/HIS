"""TM: the counters the Scenario Book (1470) separates from the force pool until
later (games/tm/set_aside.py): Georgios's report of 13 Dec 2026, "The north
Africans have some naval and land units unavailable at start"."""
import copy

from app.castle.games.tm import actions as A
from app.castle.games.tm import events as EV
from app.castle.games.tm import moves as mv
from app.castle.games.tm import set_aside as SA
from app.castle.games.tm import spring as SP
from tests.test_rules_tm_engagement import D
from tests.test_rules_tm_hand_cards import FakeCards


def _start():
    gv = {"tm_board": True, "tm_markers": copy.deepcopy(D["initial"]), "tm_rules": {"engagement": True},
          "tm_vp": {"store": {p: [] for p in EV.PLAYERS}, "flags": {}}}
    return gv


def _box(gv):
    return sorted((m["ctype"], m.get("until")) for m in gv["tm_markers"] if m.get("space") == SA.BOX)


def _used(gv, ct):
    return sum(1 for m in gv["tm_markers"] if m.get("kind") == "unit" and m.get("ctype") == ct)


def test_the_1470_setup_sets_the_scenario_s_counters_aside():
    gv = _start()
    assert len(_box(gv)) == 9 and any(b["id"] == SA.BOX for b in mv.raw()["virtualBoxes"])
    cat = D["catalog"]
    # every North African squadron is in use or set aside: no corsair nor squadron to build before Turn 4
    assert _used(gv, "north_africa.ns") == cat["north_africa.ns"]["count"]
    assert "counter is left in the force pool" in (A.pool_refusal(gv, 1, "muslim", "corsair", "melilla") or "")
    assert _used(gv, "north_africa.inf.2") == cat["north_africa.inf.2"]["count"]
    assert _used(gv, "nasrid.inf.4") == 1


def test_turn_4_gives_the_berbers_counters_back():
    gv = _start()
    back = SA.release(gv["tm_markers"], "turn4")
    assert sorted(m["ctype"] for m in back) == ["north_africa.inf.1"] * 3 + ["north_africa.inf.2", "north_africa.ns"]
    assert {u for _c, u in _box(gv)} == {"zahara", "algiers"}
    assert A.pool_refusal(gv, 4, "muslim", "corsair", "melilla") is None          # one squadron or corsair now
    assert SA.release(gv["tm_markers"], "turn4") == []                            # once


def test_a_moderator_s_untagged_counters_are_released_by_type():
    ms = [{"kind": "unit", "space": SA.BOX, "ctype": "north_africa.ns", "v": 1, "face": "S"} for _ in range(5)]
    assert len(SA.release(ms, "algiers")) == 3 and len(ms) == 2


def test_making_change_never_touches_the_box():
    gv = _start()
    ms = gv["tm_markers"]
    before = [m for m in ms if m.get("space") == SA.BOX]
    # a stack of 7 North African regulars in Fez: change is made with the other stacks, not with the box
    nxt = SP._remake_plan_anywhere(ms, "north_africa|inf|R", {"fez": 7})
    assert nxt is not None
    assert [m for m in nxt if m.get("space") == SA.BOX] == before


def test_zahara_releases_the_nasrid_4_and_places_it_without_overdrawing():
    gv = _start()
    port = FakeCards(gv, {})
    assert EV.on_play(port, "TM-022", "TM-022", "muslim") is None
    ms = port._gv["tm_markers"]
    assert not any(m.get("space") == SA.BOX and m.get("until") == "zahara" for m in ms)
    z = [m for m in ms if m.get("space") == "zahara" and m.get("kind") == "unit"]
    assert sum(int(m["v"]) for m in z) == 4
    for ct in ("nasrid.inf.1", "nasrid.inf.4"):
        assert _used(port._gv, ct) <= D["catalog"][ct]["count"]


def test_the_algiers_regency_s_corsairs_are_the_ones_set_aside():
    gv = _start()
    gv["tm_markers"].append({"kind": "leader", "id": "kemal_reis", "space": "tunis"})
    port = FakeCards(gv, {})
    EV.forced(port, "TM-033", "Algiers Regency")
    ms = port._gv["tm_markers"]
    assert not any(m.get("space") == SA.BOX and m.get("until") == "algiers" for m in ms)
    assert sum(1 for m in ms if m.get("space") == "algiers" and m.get("ctype") == "north_africa.ns") == 3
    assert _used(port._gv, "north_africa.ns") == D["catalog"]["north_africa.ns"]["count"]


def test_the_card_draw_of_turn_4_releases_them_before_the_berbers_enter(new_game, admin_api, db):
    from app.castle import models as cm
    from app.castle import deck_engine as de
    gid = new_game("tm")["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": copy.deepcopy(D["initial"]), "tm_board": True}})
    game = db.query(cm.CastleGame).get(gid)
    de._tm_card_draw_upkeep(db, game, 4, None, "test")
    db.flush()
    db.expire_all()
    gv = db.query(cm.CastleGame).get(gid).game_variables
    assert gv.get("tm_berbers_entered")
    assert {u for _c, u in _box(gv)} == {"zahara", "algiers"}
    for ct in ("north_africa.inf.1", "north_africa.inf.2", "north_africa.ns"):
        assert _used(gv, ct) <= D["catalog"][ct]["count"]
    assert any(m.get("space") == "tlemcen" and m.get("ctype") == "north_africa.inf.1" for m in gv["tm_markers"])

"""TM: Kemal Reis lent to the Nasrids by Admiralty (TM-047) and North African
Aid (TM-113); the loan ends in the Card Draw Phase (castle/games/tm/kemal.py)."""
from types import SimpleNamespace

import pytest

from app.castle import deck_engine as de
from app.castle.games.tm import events as EV, kemal as K, winter as W
from tests.test_rules_tm_events import FakeHands, _field_of, _gv, _play


def _with_fleets(gv, kemal_at="algiers", nasrid_at="malaga"):
    gv["tm_markers"] += [{"kind": "leader", "id": "kemal_reis", "space": kemal_at},
                         {"kind": "unit", "space": nasrid_at, "ctype": "nasrid.ns", "v": 1, "face": "S"}]
    return gv


def test_admiralty_lends_him_for_the_turn():
    gv = _with_fleets(_gv())
    assert K.lend_admiralty(gv, 2, "alboran")
    m = K.marker(gv)
    assert m["space"] == "alboran" and m["loaned"] == "nasrid" and m["loan"] == "admiralty"
    b = de._TmBoard(SimpleNamespace(game_variables=gv), 2)
    assert K.kemal_returns(gv["tm_markers"], 2, b) == []              # still this turn
    ch = K.kemal_returns(gv["tm_markers"], 3, b)
    assert ch and "Admiralty loan is over" in ch[0]["change"] and "loaned" not in m
    gv = _gv()
    assert not K.lend_admiralty(gv, 2, "alboran")                 # not in play


def test_north_african_aid_sends_him_to_a_nasrid_fleet_until_asked_back():
    port = FakeHands(_with_fleets(_gv()))
    p = _play(port, "TM-113", "spain")
    f = _field_of(p, "kemal")
    assert [o["value"] for o in f["options"]] == ["no", "malaga"]
    EV.answer(port, "muslim", {"kemal": "malaga"})
    m = K.marker(port._gv)
    assert m["space"] == "malaga" and m["loan"] == "aid"
    b = de._TmBoard(SimpleNamespace(game_variables=port._gv), 5)
    assert K.kemal_returns(port._gv["tm_markers"], 5, b) == []        # not asked back: stays a Nasrid leader
    K.set_back(port._gv, True)
    ch = K.kemal_returns(port._gv["tm_markers"], 6, b)
    assert ch and "loaned" not in m and m["space"] != "malaga"
    with pytest.raises(K.E.Refused):
        K.set_back(port._gv, True)


def test_aid_without_kemal_asks_nothing_about_him():
    port = FakeHands(_gv())
    p = _play(port, "TM-113", "spain")
    assert not any(f["key"] == "kemal" for f in p["form"]["fields"])


def test_from_the_turn_track_a_lent_kemal_comes_to_a_nasrid_port():
    gv = _with_fleets(_gv(), kemal_at="turn_track")
    K.marker(gv).update(loaned="nasrid", loan="aid")
    b = de._TmBoard(SimpleNamespace(game_variables=gv), 3)
    W.turn_track_leaders(gv["tm_markers"], b)
    sp = K.marker(gv)["space"]
    assert sp == "turn_track" or "nasrid" in ((de._tm_board_def()["spaces"].get(sp) or {}).get("home"), (de._tm_board_def()["spaces"].get(sp) or {}).get("home2"))


def test_the_route_asks_him_back(new_game, admin_api, player_api):
    from tests.conftest import FACTIONS
    g = new_game("tm")
    gid = g["id"]
    gv = admin_api("GET", f"/games/{gid}").json()["game_variables"]
    gv = _with_fleets({"tm_markers": [m for m in gv["tm_markers"] if m.get("id") != "kemal_reis"]})
    K.lend_aid(gv, "malaga")
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": gv["tm_markers"], "tm_board": True}})
    muslim = player_api(f"p{FACTIONS['tm'].index('muslim') + 1}")
    r = muslim("POST", f"/games/{gid}/tm/kemal-back", params={"faction": "muslim"}, json={"back": True})
    assert r.json()["back"] is True
    ms = admin_api("GET", f"/games/{gid}").json()["game_variables"]["tm_markers"]
    assert next(m for m in ms if m.get("id") == "kemal_reis")["back"] is True
    spain = player_api(f"p{FACTIONS['tm'].index('spain') + 1}")
    assert spain("POST", f"/games/{gid}/tm/kemal-back", params={"faction": "spain"}, json={"back": False}, ok=False).status_code == 403

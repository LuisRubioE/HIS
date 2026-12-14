"""TM 16.3 step 3 and 4: a naval transport into the enemy lands as a move (interception,
avoid battle, withdrawal, field battle); if it loses the field battle in the port, the
transported units are eliminated and their leaders captured. The audit found it stacked
with the enemy instead. And a move that opens a battle spends its CP (11.1)."""
import copy

from app.castle.games.tm import engagement as E
from tests.conftest import FACTIONS
from tests.test_rules_tm_battle import _own, _units
from tests.test_rules_tm_engagement import D, Fake, _board, _find, _walk


def _portuguese_leader():
    return next(i for i, l in sorted(D["leaders"].items())
                if l.get("power") == "portugal" and not l.get("naval") and l.get("battle") == 1)


def test_a_beaten_landing_is_eliminated_and_its_leader_captured():
    frm, to, side, _o = _find()
    lid = _portuguese_leader()
    gv = _own(_board(portugal=[(frm, 3, None)], castile=[(to, 3, None)]), frm, "portugal")
    gv["tm_markers"].append({"kind": "leader", "space": frm, "id": lid})
    port = Fake(gv, dice=[1, 1, 1, 1, 6, 1, 1, 1])              # 3 units + his battle rating: no hit; the defender one
    st = E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t", cost=3, transport=True)
    assert st["cost"] == 3 and any("naval transport" in n for n in st["notes"])
    st = _walk(port, st, {}, stop=("battle",))
    assert port.logged("tm_battle_result")[0]["winner"] == "def"
    ret = port.logged("tm_battle_retreat")[0]
    assert ret["eliminated"] and lid in ret["captured"]
    assert _units(port, frm, "portugal") == 0 and _units(port, to, "portugal") == 0     # never back across the sea
    assert not any(m.get("kind") == "leader" and m.get("id") == lid and m.get("space") in (frm, to)
                   for m in port._gv["tm_markers"])


def test_without_the_transport_flag_the_beaten_attacker_goes_back():
    frm, to, side, _o = _find()
    gv = _own(_board(portugal=[(frm, 3, None)], castile=[(to, 3, None)]), frm, "portugal")
    port = Fake(gv, dice=[6, 1, 1, 6, 1, 1, 1])
    st = _walk(port, E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t"), {}, stop=("battle",))
    assert _units(port, frm, "portugal") == 2


def test_the_route_opens_the_landing_and_charges_its_cp(new_game, admin_api, player_api):
    gv = {"tm_board": True, "tm_markers": copy.deepcopy(D["initial"]), "tm_rules": {"engagement": True}}
    from app.castle import deck_engine as de
    de._tm_set_control(gv["tm_markers"], D, "jerez", "castile")        # Seville a port of the Gulf (16.8)
    gv["tm_markers"] += [{"kind": "unit", "space": "seville", "ctype": "castile.inf.1", "v": 1, "face": "R"},
                         {"kind": "unit", "space": "cadiz", "ctype": "spain.ns", "v": 1, "face": "S"},
                         {"kind": "unit", "space": "lisbon", "ctype": "portugal.inf.1", "v": 1, "face": "R"}]
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") == "unit" and m.get("space") == "lisbon"
                                                            and "ns" in str(m.get("ctype")))]
    g = new_game("tm")
    gid = g["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": gv})
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_rules": {"engagement": True, "enforce": False}}})   # not about enforcement
    picks = [{"cls": "castile|inf|R", "n": 1}]
    spain = player_api(f"p{FACTIONS['tm'].index('spain') + 1}")
    r = spain("POST", f"/games/{gid}/tm/move", json={"from": "seville", "to": "lisbon", "picks": picks},
              params={"faction": "spain"}).json()
    assert r.get("engagement"), r
    st = admin_api("GET", f"/games/{gid}").json()["game_variables"]["tm_engagement"]
    assert st["transport"] and st["to"] == "lisbon" and st["cost"] >= 2


def test_torrential_rains_before_a_transport_with_no_enemy(new_game, admin_api, player_api):
    """The owner's request of 14 Dec 2026: a naval transport opens the Torrential Rains
    window for whoever wants to be asked there, even with no enemy to answer it."""
    gv = {"tm_board": True, "tm_markers": copy.deepcopy(D["initial"]), "tm_rules": {"engagement": True}}
    from app.castle import deck_engine as de
    de._tm_set_control(gv["tm_markers"], D, "jerez", "castile")
    gv["tm_markers"] += [{"kind": "unit", "space": "seville", "ctype": "castile.inf.1", "v": 1, "face": "R"},
                         {"kind": "unit", "space": "cadiz", "ctype": "spain.ns", "v": 1, "face": "S"}]
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") == "unit" and m.get("space") == "lisbon")]
    g = new_game("tm")
    gid = g["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": gv})
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_rules": {"engagement": True, "enforce": False}}})
    picks = [{"cls": "castile|inf|R", "n": 1}]
    spain = player_api(f"p{FACTIONS['tm'].index('spain') + 1}")
    muslim = player_api(f"p{FACTIONS['tm'].index('muslim') + 1}")
    muslim("POST", f"/games/{gid}/tm/window-config", params={"faction": "muslim"}, json={"settings": {"rains": "ask"}})
    r = spain("POST", f"/games/{gid}/tm/move", json={"from": "seville", "to": "lisbon", "picks": picks},
              params={"faction": "spain"}).json()
    assert (r.get("engagement") or {}).get("step") == "rains", r


def _plain_move_game(new_game, admin_api, player_api, rains):
    gv = {"tm_board": True, "tm_markers": copy.deepcopy(D["initial"]), "tm_rules": {"engagement": True}}
    gv["tm_markers"] += [{"kind": "unit", "space": "seville", "ctype": "castile.inf.1", "v": 1, "face": "R"}]
    g = new_game("tm")
    gid = g["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": gv})
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_rules": {"engagement": True, "enforce": False}}})
    muslim = player_api(f"p{FACTIONS['tm'].index('muslim') + 1}")
    muslim("POST", f"/games/{gid}/tm/window-config", params={"faction": "muslim"}, json={"settings": {"rains": rains}})
    return gid, player_api(f"p{FACTIONS['tm'].index('spain') + 1}"), muslim


def test_torrential_rains_before_a_plain_land_move(new_game, admin_api, player_api):
    """The owner's ruling of 14 Dec 2026 (13.1 step 4): any land move, into the enemy
    or not, for whoever wants to be asked; nobody wanting it, the move just happens."""
    picks = [{"cls": "castile|inf|R", "n": 1}]
    gid, spain, muslim = _plain_move_game(new_game, admin_api, player_api, "ask")
    r = spain("POST", f"/games/{gid}/tm/move", json={"from": "seville", "to": "cordoba", "picks": picks},
              params={"faction": "spain"}).json()
    assert (r.get("engagement") or {}).get("step") == "rains", r
    gid, spain, _ = _plain_move_game(new_game, admin_api, player_api, "never")
    r = spain("POST", f"/games/{gid}/tm/move", json={"from": "seville", "to": "cordoba", "picks": picks},
              params={"faction": "spain"}).json()
    assert not r.get("engagement") and r.get("text"), r


def test_torrential_rains_only_where_the_player_says(new_game, admin_api, player_api):
    """Asked only for moves to Granada: a move to Cordoba goes on without a pause."""
    picks = [{"cls": "castile|inf|R", "n": 1}]
    gid, spain, muslim = _plain_move_game(new_game, admin_api, player_api, "never")
    muslim("POST", f"/games/{gid}/tm/window-config", params={"faction": "muslim"},
           json={"settings": {"rains": {"mode": "ask", "when": [{"to": ["granada"]}]}}})
    r = spain("POST", f"/games/{gid}/tm/move", json={"from": "seville", "to": "cordoba", "picks": picks},
              params={"faction": "spain"}).json()
    assert not r.get("engagement") and r.get("text"), r


def test_torrential_rains_before_a_naval_move_with_no_enemy(new_game, admin_api, player_api):
    """16.1 step: Torrential Rains may disrupt any naval move, enemy or not."""
    gv = {"tm_board": True, "tm_markers": copy.deepcopy(D["initial"]), "tm_rules": {"engagement": True}}
    gv["tm_markers"] += [{"kind": "unit", "space": "cadiz", "ctype": "spain.ns", "v": 1, "face": "S"}]
    for ask, paused in (("ask", True), ("never", False)):
        g = new_game("tm")
        gid = g["id"]
        admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": copy.deepcopy(gv)})
        admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_rules": {"engagement": True, "enforce": False}}})
        muslim = player_api(f"p{FACTIONS['tm'].index('muslim') + 1}")
        muslim("POST", f"/games/{gid}/tm/window-config", params={"faction": "muslim"}, json={"settings": {"rains": ask}})
        spain = player_api(f"p{FACTIONS['tm'].index('spain') + 1}")
        r = spain("POST", f"/games/{gid}/tm/move", json={"from": "cadiz", "to": "palos", "picks": [{"cls": "spain|ns|S", "n": 1}]},
                  params={"faction": "spain"}).json()
        assert bool(r.get("engagement")) is paused, r
        if paused:
            assert r["engagement"]["step"] == "n_rains"

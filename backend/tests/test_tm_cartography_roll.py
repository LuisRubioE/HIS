"""16.6 Cartography: a Nao in a zone its player explored rolls for the zone's 1 VP marker
(games/tm/exploration.cartography_roll)."""
import copy

import pytest

from app.castle import deck_engine as de
from app.castle.games.tm import exploration as X
from app.castle.games.tm import weddings as W


def _gv(*naos, zone="ocean_2", power="portugal", extra=()):
    ms = copy.deepcopy(de._tm_board_def()["initial"])
    ms.append({"kind": "control", "space": zone, "power": power, "shape": "hex"})
    ms += [{"kind": "nao", "id": n, "space": zone} for n in naos]
    ms += list(extra)
    return {"tm_board": True, "tm_markers": ms}


def _dice(*d):
    return lambda why: list(d)


def test_the_best_crew_rolls_and_eleven_wins_the_vp():
    gv = _gv("nao_p01", "nao_p21")
    new, rep = X.cartography_roll(gv, "portugal", "ocean_2", None, _dice(5, 4), {})
    assert rep["nao"] == "nao_p21" and rep["total"] == 11 and rep["result"] == "cartography"
    assert "portugal" in W.cart_holders(new, "ocean_2")
    with pytest.raises(ValueError, match="One Cartography"):
        X.cartography_roll(new, "portugal", "ocean_2", None, _dice(6, 6), {})


def test_low_rolls_sink_unless_experienced_pilot():
    gv = _gv("nao_p01")
    new, rep = X.cartography_roll(gv, "portugal", "ocean_2", None, _dice(2, 2), {})
    assert rep["result"] == "sunk"
    assert next(m for m in new["tm_markers"] if m.get("id") == "nao_p01")["space"] == X.TURN_TRACK
    _, rep = X.cartography_roll(gv, "portugal", "ocean_2", None, _dice(2, 2), {"pilot": True})
    assert rep["result"] == "none"
    _, rep = X.cartography_roll(gv, "portugal", "ocean_2", None, _dice(4, 4), {})
    assert rep["result"] == "none"


def test_the_modifiers():
    esc = {"kind": "unit", "space": "ocean_2", "ctype": "portugal.ns", "v": 1}
    gv = _gv("nao_p01", extra=[esc])
    _, rep = X.cartography_roll(gv, "portugal", "ocean_2", None, _dice(4, 4), {"tech": True, "mapping": 1})
    assert rep["mods"] == 3 and rep["total"] == 11 and rep["result"] == "cartography"


def test_only_with_a_nao_there_in_an_explored_zone():
    with pytest.raises(ValueError, match="A Nao of yours"):
        X.cartography_roll(_gv(), "portugal", "ocean_2", None, _dice(6, 6), {})
    with pytest.raises(ValueError, match="explored"):
        X.cartography_roll(_gv("nao_s11", power="portugal"), "spain", "ocean_2", None, _dice(6, 6), {})


def test_the_route_rolls_in_the_action_phase_and_the_moderator_may_award(new_game, admin_api, db):
    gid = new_game("tm")["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": _gv("nao_p21")})
    r = admin_api("POST", f"/games/{gid}/tm/cartography", json={"zone": "ocean_2", "player": "portugal"}, ok=False)
    won = r.status_code == 200 and r.json()["result"] == "cartography"
    if r.status_code == 200:
        assert r.json()["nao"] == "nao_p21" and len(r.json()["dice"]) == 2
    else:
        assert r.status_code == 400 and "Action Phase" in r.text
    r = admin_api("POST", f"/games/{gid}/tm/cartography", json={"zone": "ocean_2", "player": "portugal", "award": True}, ok=False)
    if won:
        assert r.status_code == 400 and "One Cartography" in r.text
    else:
        assert r.status_code == 200 and r.json()["zone_name"] == "Ocean Zone 2"


def test_a_nao_is_drawn_at_random_from_the_force_pool():
    from app.castle.games.tm import actions as A
    gv = {"tm_board": True, "tm_markers": copy.deepcopy(de._tm_board_def()["initial"])}
    seen = []
    new, rep = A.execute(gv, 3, "portugal", "nao", "built_naos", pick=lambda xs: seen.append(list(xs)) or xs[-1])
    assert seen and len(seen[0]) > 1 and rep["nao"] == seen[0][-1]
    assert rep["nao"] not in ("vasco_da_gama", "columbus")

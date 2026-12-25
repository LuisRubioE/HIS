"""TM 21.8, Tunis and the Pirates of Djerba (castle/games/tm/djerba.py), and two other
rulings of the owner of 25 Dec 2026: the Ottoman-Venetian War once an impulse (20.9) and a
new Nao by Ocean Zone 1 on Turn 2 too (16.1)."""
import pytest

from app.castle import deck_engine as de
from app.castle import models as cm
from app.castle.games.tm import deals as TD
from app.castle.games.tm import djerba as DJ
from app.castle.games.tm import engagement as E
from app.castle.games.tm import exploration as X
from app.castle.games.tm import naval as N
from app.castle.games.tm import ov_war as OV
from app.castle.games.tm import piracy as P
from tests.test_rules_tm_piracy import _go, _gv, _ship


Z = "alboran"


def _n(gv, who, target="spain"):
    return P.defence_dice(gv, 3, Z, who, target, True)["total"]


def _tunis(power, *more, **kw):
    gv = _gv(*more, **kw)
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("space") != "tunis" and not DJ.is_it(m)]
    gv["tm_markers"].append({"kind": "unit", "space": "djerba", "ctype": "tunis.ns", "v": 1, "face": "C"})
    if power:
        gv["tm_markers"].append({"kind": "control", "space": "tunis", "power": power, "shape": "square"})
    return gv


def _it(gv):
    return next((m for m in gv["tm_markers"] if DJ.is_it(m)), None)


@pytest.mark.parametrize("power", ["north_africa", "portugal", "france", "spain"])
def test_who_holds_tunis_has_the_corsair_there(power):
    gv = DJ.sync(_tunis(power), 3)
    assert _it(gv)["space"] == "tunis" and N.ships(gv, "tunis") == {power: {"S": 0, "C": 1}}
    assert DJ.sync(gv, 3) is gv                                   # nothing more to do


def test_it_waits_in_its_box_while_tunis_is_independent_and_goes_back_there():
    gv = _tunis(None)
    assert DJ.sync(gv, 3) is gv and _it(gv)["space"] == "djerba"
    gv = DJ.sync(_tunis("portugal"), 3)
    _it(gv)["space"] = "central_med"
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") == "control" and m.get("space") == "tunis")]
    gv = DJ.sync(gv, 3)
    assert _it(gv)["space"] == "djerba" and not _it(gv).get("lent_to")


def test_it_changes_hands_with_tunis_where_it_is():
    gv = DJ.sync(_tunis("portugal"), 3)
    _it(gv)["space"] = "central_med"
    next(m for m in gv["tm_markers"] if m.get("kind") == "control" and m.get("space") == "tunis")["power"] = "france"
    gv = DJ.sync(gv, 3)
    assert _it(gv)["lent_to"] == "france" and _it(gv)["space"] == "central_med"


def test_the_loans_of_the_winter_do_not_end_it():
    gv = DJ.sync(_tunis("portugal"), 3)
    assert TD.end_loans(gv["tm_markers"]) == 0 and _it(gv)["lent_to"] == "portugal"


def test_sunk_it_comes_back_free_when_the_turn_begins_and_never_after_the_algiers_regency():
    gv = DJ.sync(_tunis("portugal"), 3)
    _it(gv)["space"] = "turn_track"
    out, back = DJ.new_turn(gv, 4)
    assert back and _it(out)["space"] == "tunis" and _it(out)["lent_to"] == "portugal"
    gv["algiers_regency"] = True
    assert DJ.new_turn(gv, 4) == (gv, False)
    assert _it(DJ.sync(gv, 4)) is None


@pytest.mark.parametrize("who,power", [("portugal", "portugal"), ("muslim", "north_africa")])
def test_it_pirates_a_power_not_at_war_and_its_vp_are_piracy_markers(who, power):
    """"The possible piracy VPs obtained by this corsair count against the 6 piracy VPs"."""
    gv = DJ.sync(_tunis(power, vp={"store": {}, "corsairs": 0}), 3)
    _it(gv)["space"] = Z
    port, st = _go(gv, Z, "spain", who, dice=[1] * _n(gv, who) + [6] * 4,
                   answers={"p_awards": lambda s: ("awards", {"choice": {"vp": s["pending"]["n"]}})})
    vp = port._gv["tm_vp"]
    assert not vp["corsairs"] and [x["type"] for x in vp["store"][who]] == [P.VP_MARKER[who]]


def test_the_muslims_own_corsair_with_it_is_the_corsair_track():
    gv = DJ.sync(_tunis("north_africa", _ship(Z, "north_africa", "C"), vp={"store": {}, "corsairs": 0}), 3)
    _it(gv)["space"] = Z
    port, st = _go(gv, Z, "spain", "muslim", dice=[1] * _n(gv, "muslim") + [6] * 4,
                   answers={"p_awards": lambda s: ("awards", {"choice": {"vp": s["pending"]["n"]}})})
    assert port._gv["tm_vp"]["corsairs"] >= 1


def test_hit_it_is_lost_before_the_squadrons_and_goes_to_the_turn_track():
    gv = DJ.sync(_tunis("portugal", _ship(Z, "portugal")), 3)
    _it(gv)["space"] = Z
    port, st = _go(gv, Z, "spain", "portugal", dice=[6] + [1] * 20)
    assert _it(port._gv)["space"] == "turn_track"
    assert N.ships(port._gv, Z)["portugal"] == {"S": 1, "C": 0}


def test_a_squadron_on_loan_is_lost_too_in_a_piracy():
    gv = _tunis("portugal", dict(_ship(Z, "france"), lent_to="portugal"))
    gv = DJ.sync(gv, 3)
    _it(gv)["space"] = Z                                          # the corsair opens the piracy; the loaned squadron goes with it
    n = _n(gv, "portugal")
    port, st = _go(gv, Z, "spain", "portugal", dice=[6] * n + [1] * 9)
    assert n >= 2 and "portugal" not in N.ships(port._gv, Z)


def test_the_save_of_a_game_keeps_it_with_tunis_and_the_turn_brings_it_back(new_game, db):
    game = db.get(cm.CastleGame, new_game("tm")["id"])
    de._tm_save_gv(db, game, dict(game.game_variables or {}, **_tunis("portugal")))
    assert _it(game.game_variables)["space"] == "tunis"


def test_a_new_nao_goes_by_zone_1_on_turn_2_too():
    assert X.adjacent_problem("built_naos", "ocean_1", 2) is None
    assert X.adjacent_problem("ocean_1", "ocean_2", 2) is None
    assert "not adjacent" in X.adjacent_problem("built_naos", "ocean_2", 2)


def test_the_ottoman_venetian_war_is_fought_once_an_impulse(new_game, admin_api, player_api, db):
    from app.castle.games.tm.events_db import EventPort
    gid = new_game("tm")["id"]
    game = db.get(cm.CastleGame, gid)
    gv = dict(game.game_variables or {}, **_gv())
    imp = lambda n: {"turn": game.current_turn or 1, "n": n, "current": "muslim", "passes": 0, "log": [
        {"n": n, "player": "spain", "kind": "ops", "card": "C", "cp": 5, "spent": [], "grants": {}}]}
    gv["tm_impulse"] = imp(1)
    de._tm_save_gv(db, game, gv)
    OV.setup(EventPort(db, game, None, "t"), "spain")
    port = EventPort(db, game, None, "t")
    OV.fight(port, "spain", cp=0, first=True)                    # the free action of the card
    gv = port.gv()
    if OV.state(gv):
        assert OV.fought_now(gv, port.turn())
        assert not OV.fought_now(dict(gv, tm_impulse=imp(2)), port.turn())

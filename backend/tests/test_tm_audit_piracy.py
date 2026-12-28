"""TM: piracy, exploration and Naos, the findings PIRACY-1 to PIRACY-20 of the audit of 24 Dec
2026 (16.4 to 16.7 and 2.5 of the printed rulebook), one case or more for each."""
import copy

import pytest

from app.castle import deck_engine as de
from app.castle import models as cm
from app.castle.games.tm import actions as A
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import exploration as X
from app.castle.games.tm import impulses as I
from app.castle.games.tm import ocean_piracy as O
from app.castle.games.tm import piracy as P
from app.castle.games.tm import weddings as W
from app.castle.games.tm import winter_fleet as WF
from tests.test_rules_tm_events import FakeCols, _play
from tests.test_rules_tm_events import _gv as _evgv
from tests.test_rules_tm_ocean_piracy import NAO as PNAO
from tests.test_rules_tm_ocean_piracy import _go as _ogo
from tests.test_rules_tm_ocean_piracy import _gv as _ogv
from tests.test_rules_tm_ocean_piracy import _nao, OFake
from tests.test_rules_tm_piracy import PFake, _go, _gv, _ship
from tests.test_tm_play_a import NAO, PICK, _api, _game, _get, _imp, _impulse, _naos


# Ocean Zone 2 on Turn 1: refused to a player since the ruling of 27 Dec 2026 (16.1); what is tested here is the voyage
FREE = {"tm_rules": {"enforce": False}}


def _held(db, gid):
    """The rules held again."""
    game = _get(db, gid)
    de._tm_save_gv(db, game, dict(game.game_variables, tm_rules={"enforce": True}))
    db.commit()


def _dice(*d):
    seq = list(d)
    return lambda why: [seq.pop(0), seq.pop(0)]


def _hex(zone, power="portugal"):
    return {"kind": "control", "space": zone, "power": W.EXPLORER_POWER[power], "shape": "hex"}


def _fix_dice(monkeypatch, *d):
    seq = list(d)

    class R:
        def die(self, sides=6, *, why=""):
            return seq.pop(0)

        def choice(self, xs, **_k):
            return list(xs)[0]
    monkeypatch.setattr(de, "rng_for", lambda db, game: R())
    return seq


def _move(player_api, gid, f, nid, frm, to, api=None):
    return (api or _api(player_api, f))("POST", f"/games/{gid}/tm/move", params={"faction": f}, ok=False,
                                        json={"from": frm, "to": to, "picks": PICK(nid)})


def _where(db, gid, nid):
    return next((m for m in _get(db, gid).game_variables["tm_markers"] if m.get("kind") == "nao" and m.get("id") == nid), None)


def _used(db, gid, f="portugal"):
    return I.budget(_get(db, gid).game_variables["tm_impulse"], 1, f)["used"]


def _load(db, gid, f, nid, n=1, box=1):
    """n naval resources aboard a Nao of the player, in his loot box."""
    game = _get(db, gid)
    pl = next(p for p in game.players if p.faction == f)
    ids = []
    for i in range(n):
        card = cm.CastleCard(game_type_code="tm", card_natural_id=f"TM-NRL{nid}{i}", name="+1 VP", deck_type="naval")
        db.add(card)
        db.flush()
        inst = cm.CastleGameCardInstance(game_id=gid, card_id=card.id, deck_type="naval", state="stored_loot",
                                         held_by_player_id=pl.id, loot_container=box, draw_order=i)
        db.add(inst)
        db.flush()
        ids.append(inst.id)
    gv = dict(game.game_variables)
    gv[O.LOOT_KEY] = dict(gv.get(O.LOOT_KEY) or {}, **{nid: box})
    de._tm_save_gv(db, game, gv)
    db.commit()
    return ids


def _state(db, iid):
    db.expire_all()
    return db.get(cm.CastleGameCardInstance, iid).state


# ── PIRACY-1: the arrows of the printed map ──────────────────────────────────

@pytest.mark.parametrize("a,b,n", [("1", "A", 2), ("2", "B", 1), ("3", "B", 1), ("3", "4", 1), ("4", "5", 1), ("7", "8", 1),
                                   ("A", "B", 1), ("8", "B", 1), ("1", "2", 0), ("2", "3", 0), ("5", "6", 0), ("7", "A", 0),
                                   ("1", "6", 0)])
def test_1_the_arrows_of_the_map_whatever_the_colour_of_the_border(a, b, n):
    assert X.arrows(f"ocean_{a}", f"ocean_{b}") == X.arrows(f"ocean_{b}", f"ocean_{a}") == n


def test_1_a_navigation_check_from_zone_4_to_zone_5():
    gv = _naos(("nao_p01", "ocean_4"))
    gv["tm_markers"].append(_hex("ocean_5"))
    _g, left, rep = X.voyage(gv, 5, "portugal", "ocean_4", "ocean_5", PICK("nao_p01"), _dice(1, 1), {"overseas": True})
    assert rep["navigation"][0]["result"] == "sunk" and left == []


def test_1_no_wintering_across_those_arrows():
    cols = {"goa": {"ocean": "ocean_5", "owner": "portugal"}, "macao": {"ocean": "ocean_6", "owner": "portugal"}}
    gv = dict(_naos(("nao_p01", "ocean_4"), ("nao_p11", "ocean_5")), colonies=cols)
    assert WF.settlement_options(gv, "nao_p01", "portugal") == []                  # 4-5 has an arrow (18.7)
    assert WF.settlement_options(gv, "nao_p11", "portugal") == ["goa"]
    assert set(WF._ocean_dist("ocean_5")) == {"ocean_5", "ocean_6"}


# ── PIRACY-2: a Nao moves or rolls once in a Naval Move ───────────────────────

def test_2_cartography_is_not_repeated_for_nothing(new_game, admin_api, player_api, db, monkeypatch):
    """The page sends no Nao: the one that rolled has used its move all the same."""
    gid = _game(new_game, admin_api, db, NAO("nao_p01", "ocean_1"), _hex("ocean_1"))
    _impulse(db, gid, "portugal", 2)
    _fix_dice(monkeypatch, *[4, 3] * 6)
    roll = lambda: _api(player_api, "portugal")("POST", f"/games/{gid}/tm/cartography", params={"faction": "portugal"},
                                                json={"zone": "ocean_1", "player": "portugal"}, ok=False)
    assert roll().status_code == 200 and _used(db, gid) == 1
    assert roll().status_code == 200 and _used(db, gid) == 2                      # a new Naval Move
    assert roll().status_code == 400
    assert _move(player_api, gid, "portugal", "nao_p01", "ocean_1", "built_naos").status_code == 400


def test_2_the_default_nao_is_one_that_has_not_moved_yet(new_game, admin_api, player_api, db, monkeypatch):
    gid = _game(new_game, admin_api, db, NAO("nao_p01", "ocean_1"), NAO("nao_p21", "ocean_1"), _hex("ocean_1"))
    _impulse(db, gid, "portugal", 1)
    _fix_dice(monkeypatch, 3, 3, 3, 3)
    roll = lambda: _api(player_api, "portugal")("POST", f"/games/{gid}/tm/cartography", params={"faction": "portugal"},
                                                json={"zone": "ocean_1", "player": "portugal"}, ok=False)
    assert roll().json()["nao"] == "nao_p21" and roll().json()["nao"] == "nao_p01"      # the best crew, then the other
    assert _used(db, gid) == 1 and roll().status_code == 400


def test_2_a_failed_voyage_is_tried_again_only_with_another_naval_move(new_game, admin_api, player_api, db, monkeypatch):
    gid = _game(new_game, admin_api, db, NAO("nao_p01", "ocean_1"), _hex("ocean_1"), **FREE)
    _impulse(db, gid, "portugal", 1)
    _fix_dice(monkeypatch, 3, 3, 6, 6)
    assert _move(player_api, gid, "portugal", "nao_p01", "ocean_1", "ocean_2").status_code == 200
    assert _where(db, gid, "nao_p01")["damaged"]
    _held(db, gid)
    r = _move(player_api, gid, "portugal", "nao_p01", "ocean_1", "built_naos")
    assert r.status_code == 400 and "16.1" not in r.text, r.text


def test_2_a_nao_that_waited_joins_the_naval_move_from_where_another_arrived(new_game, admin_api, player_api, db):
    """Only the Nao that moved has used its move, not the place it reached."""
    gid = _game(new_game, admin_api, db, NAO("nao_p01", "built_naos"), NAO("nao_p11", "ocean_1"), _hex("ocean_1"), _hex("ocean_2"), **FREE)
    _impulse(db, gid, "portugal", 1)
    assert _move(player_api, gid, "portugal", "nao_p01", "built_naos", "ocean_1").status_code == 200
    assert _move(player_api, gid, "portugal", "nao_p11", "ocean_1", "ocean_2").status_code == 200 and _used(db, gid) == 1
    _held(db, gid)
    r = _move(player_api, gid, "portugal", "nao_p01", "ocean_1", "built_naos")
    assert r.status_code == 400 and "16.1" not in r.text, r.text


# ── PIRACY-3, 4, 5: the one check of every move of a Nao ──────────────────────

def test_3_founding_is_the_naos_move(new_game, admin_api, player_api, db):
    gid = _game(new_game, admin_api, db, NAO("nao_p01", "built_naos"), _hex("ocean_1"))
    found = lambda api: api("POST", f"/games/{gid}/tm/found-settlement", params={"faction": "portugal"},
                            json={"nao": "nao_p01", "colony": "cape_verde"}, ok=False)
    _impulse(db, gid, "portugal", 1)
    assert _move(player_api, gid, "portugal", "nao_p01", "built_naos", "ocean_1").status_code == 200
    assert found(_api(player_api, "portugal")).status_code == 400                 # it has moved: a second Naval Move
    assert found(admin_api).status_code == 200                                    # the moderator, always


def test_3_nothing_outside_the_action_phase(new_game, admin_api, player_api, db):
    gid = _game(new_game, admin_api, db, NAO("nao_p01", "ocean_1"), _hex("ocean_1"), _hex("ocean_2"),
                tm_spring={"turn": 1, "stage": "naval"})
    portugal = _api(player_api, "portugal")
    r = portugal("POST", f"/games/{gid}/tm/found-settlement", params={"faction": "portugal"},
                 json={"nao": "nao_p01", "colony": "cape_verde"}, ok=False)
    assert r.status_code == 400 and "Action Phase" in r.text
    r = _move(player_api, gid, "portugal", "nao_p01", "ocean_1", "built_naos")
    assert r.status_code == 400 and "Action Phase" in r.text
    assert _move(player_api, gid, "portugal", "nao_p01", "ocean_1", "ocean_2", api=admin_api).status_code == 200


def test_4_a_nao_moves_from_where_it_is(new_game, admin_api, player_api, db):
    gid = _game(new_game, admin_api, db, NAO("nao_p01", "built_naos"), _hex("ocean_1"), _hex("ocean_2"))
    _impulse(db, gid, "portugal", 3)
    r = _move(player_api, gid, "portugal", "nao_p01", "ocean_3", "ocean_2")
    assert r.status_code == 400 and _used(db, gid) == 0


def test_4_in_the_winter_only_the_panel_brings_the_naos_home(new_game, admin_api, player_api, db):
    gid = _game(new_game, admin_api, db, NAO("nao_p01", "ocean_3"), tm_winter_started_turn=1)
    r = _move(player_api, gid, "portugal", "nao_p01", "ocean_3", "built_naos")
    assert r.status_code == 400 and "18.7" in r.text
    assert _move(player_api, gid, "portugal", "nao_p01", "ocean_3", "built_naos", api=admin_api).status_code == 200


@pytest.mark.parametrize("to,ok", [("ocean_1", True), ("ocean_5", False), ("built_naos", False), ("elmina", False)])
def test_5_a_settlement_is_adjacent_only_to_its_own_zone(to, ok):
    assert (X.adjacent_problem("cape_verde", to, 3) is None) is ok and (X.adjacent_problem(to, "cape_verde", 3) is None) is ok


def test_5_leaving_a_settlement_is_a_naval_move_that_explores(new_game, admin_api, player_api, db, monkeypatch):
    cols = {c: {"owner": "portugal", "ocean": "ocean_1", "type": "naval", "resource_id": None} for c in ("cape_verde", "elmina")}
    gid = _game(new_game, admin_api, db, NAO("nao_p01", "cape_verde"), colonies=cols)
    _impulse(db, gid, "muslim", 2)
    assert _move(player_api, gid, "portugal", "nao_p01", "cape_verde", "ocean_1").status_code == 400
    _impulse(db, gid, "portugal", 2)
    r = _move(player_api, gid, "portugal", "nao_p01", "cape_verde", "ocean_5")
    assert r.status_code == 400 and "16.1" in r.text
    _fix_dice(monkeypatch, 5, 5)
    assert _move(player_api, gid, "portugal", "nao_p01", "cape_verde", "ocean_1").status_code == 200
    gv = _get(db, gid).game_variables
    assert W.explored_by(gv, "ocean_1", "portugal") and _used(db, gid) == 1                # Terra Incognita, 1 CP
    assert _move(player_api, gid, "portugal", "nao_p01", "ocean_1", "elmina").status_code == 200     # and into one, another
    assert _used(db, gid) == 2 and _where(db, gid, "nao_p01")["space"] == "elmina"


# ── PIRACY-6: into the Built Naos box ─────────────────────────────────────────

def test_6_a_nao_with_loot_is_home_in_the_box(new_game, admin_api, player_api, db):
    gid = _game(new_game, admin_api, db, NAO("nao_p01", "ocean_1"), NAO("nao_p11", "ocean_1"), _hex("ocean_1"))
    ids = _load(db, gid, "portugal", "nao_p01")
    _impulse(db, gid, "muslim", 2)
    assert _move(player_api, gid, "portugal", "nao_p01", "ocean_1", "built_naos").status_code == 400
    _impulse(db, gid, "portugal", 1)
    r = _api(player_api, "portugal")("POST", f"/games/{gid}/tm/move", params={"faction": "portugal"}, ok=False,
                                     json={"from": "ocean_1", "to": "built_naos", "picks": PICK("nao_p01") + PICK("nao_p11")})
    assert r.status_code == 200, r.text
    assert _where(db, gid, "nao_p01")["space"] == "turn_track" and _where(db, gid, "nao_p11")["space"] == "built_naos"
    assert _state(db, ids[0]) != "stored_loot" and "nao_p01" not in _get(db, gid).game_variables[O.LOOT_KEY]
    assert _used(db, gid) == 1
    log = [x.action_data for x in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_ocean_piracy_home").order_by(cm.CastleActionLog.id)]
    assert [x["resources"] for x in log] == [1]


# ── PIRACY-7: the cargo ──────────────────────────────────────────────────────

def test_7_a_nao_damaged_without_a_hit_of_its_own_keeps_one_resource():
    gv = _ogv()
    gv[O.LOOT_KEY] = {PNAO: 1}
    port, st = _ogo(gv, dice=[5, 1] + [1, 1, 1], loot={("portugal", 1): [7, 8]},
                    answers={"x_keep": lambda s: ("keep", {"keep": [8]})})
    assert _nao(port)["damaged"] and port.loot[("portugal", 1)] == [8]              # 5.2: one, damaged


def test_7_a_voyage_that_damages_a_nao_with_two_resources(new_game, admin_api, player_api, db, monkeypatch):
    gid = _game(new_game, admin_api, db, NAO("nao_p01", "ocean_1"), _hex("ocean_1"), **FREE)
    ids = _load(db, gid, "portugal", "nao_p01", n=2)
    _impulse(db, gid, "portugal", 1)
    _fix_dice(monkeypatch, 3, 3)
    assert _move(player_api, gid, "portugal", "nao_p01", "ocean_1", "ocean_2").status_code == 200
    st = _get(db, gid).game_variables["tm_engagement"]
    assert st["step"] == "x_keep" and st["waiting"] == ["portugal"] and st["pending"]["keep"] == 1
    r = _api(player_api, "portugal")("POST", f"/games/{gid}/tm/engagement", params={"faction": "portugal"},
                                     json={"action": "keep", "data": {"keep": [ids[1]]}}, ok=False)
    assert r.status_code == 200 and r.json()["engagement"]["step"] == "done"
    assert [_state(db, i) for i in ids] == ["discarded", "stored_loot"]


def test_7_the_loot_of_a_sunk_nao_is_lost_with_it(new_game, admin_api, player_api, db, monkeypatch):
    gid = _game(new_game, admin_api, db, NAO("nao_p01", "ocean_1"), NAO("nao_p11", "ocean_1"), _hex("ocean_1"), **FREE)
    ids, other = _load(db, gid, "portugal", "nao_p01"), _load(db, gid, "portugal", "nao_p11", box=2)
    _impulse(db, gid, "portugal", 1)
    _fix_dice(monkeypatch, 1, 1)
    assert _move(player_api, gid, "portugal", "nao_p01", "ocean_1", "ocean_2").status_code == 200
    assert _where(db, gid, "nao_p01")["space"] == "turn_track" and _state(db, ids[0]) == "discarded"
    assert _state(db, other[0]) == "stored_loot" and _get(db, gid).game_variables[O.LOOT_KEY] == {"nao_p11": 2}


def test_7_a_saved_game_with_the_loot_of_a_nao_that_is_gone():
    gv = _naos(("nao_p11", "turn_track"), ("nao_p12", "ocean_1"))
    gv.update({O.LOOT_KEY: {"nao_p01": 1, "nao_p11": 2, "nao_p12": 1}, O.LOST_KEY: ["nao_p12", "nao_f12"]})
    port = OFake(gv, loot={("portugal", 1): [7], ("portugal", 2): [8]})
    O.new_turn(port)
    assert port._gv[O.LOOT_KEY] == {"nao_p12": 1} and port.loot == {("portugal", 1): [7], ("portugal", 2): []}
    assert not port._gv.get(O.LOST_KEY)                      # those lost to piracy are back in the pool (the author, 27 Dec 2026)


# ── PIRACY-11, 12: the pirate is one power ────────────────────────────────────

def _war(monkeypatch, *pairs):
    ps = [set(x) for x in pairs]
    monkeypatch.setattr(E, "at_war", lambda g, a, b: {a, b} in ps)


def test_11_only_the_powers_at_war_with_the_pirate_defend(monkeypatch):
    _war(monkeypatch, ("north_africa", "portugal"), ("nasrid", "castile"), ("north_africa", "castile"))
    gv = _gv(_ship("cadiz", "nasrid", "C"))
    assert P.defence_dice(gv, 1, "cadiz", "muslim", "spain", False, "nasrid")["fortresses"] \
        < P.defence_dice(gv, 1, "cadiz", "muslim", "spain", False, "north_africa")["fortresses"]


def test_11_a_mixed_stack_pirates_with_one_power():
    gv = _gv(_ship("alboran", "north_africa", "C"), _ship("alboran", "nasrid", "C"), _ship("alboran", "nasrid", "C"),
             vp={"store": {}, "corsairs": 0})
    port, st = _go(copy.deepcopy(gv), "alboran", "spain", "muslim", dice=[1] * 12)
    assert st["power"] == "nasrid"                                                 # nobody said: the most ships
    port = PFake(copy.deepcopy(gv), dice=[5] + [1] * 12)
    st = P.start(port, "alboran", "spain", "muslim", power="north_africa")
    while st["step"] == "p_rains":
        st = E.answer(port, st["waiting"][0], "pass", {})
    from app.castle.games.tm import naval as N
    left = N.ships(port._gv, "alboran")
    assert "north_africa" not in left and left["nasrid"]["C"] == 2 and st["step"] == "done"       # its loss, not the others'
    with pytest.raises(E.Refused, match="No naval units"):
        P.start(PFake(_gv(_ship("alboran", "nasrid", "C"))), "alboran", "spain", "muslim", power="north_africa")


def test_11_one_ship_of_the_pirate_rolls_one_die_whatever_ships_are_with_it():
    gv = _gv(_ship("barbary", "north_africa", "C"), _ship("barbary", "nasrid", "C"), vp={"store": {}, "corsairs": 0})
    port = PFake(gv, dice=[1] * 20)
    st = P.start(port, "barbary", "spain", "muslim", power="nasrid")
    while st["step"] == "p_rains":
        st = E.answer(port, st["waiting"][0], "pass", {})
    assert port.logged("tm_piracy_roll")[0]["base"] == 1


def test_11_a_piracy_already_open_in_a_saved_game_goes_on():
    gv = _gv(_ship("alboran", "north_africa", "C"), _ship("alboran", "nasrid", "C"), vp={"store": {}, "corsairs": 0})
    port = PFake(gv, dice=[1] * 20)
    st = P.start(port, "alboran", "spain", "muslim")
    old = copy.deepcopy(port._gv["tm_engagement"])
    old.pop("power")
    port.save_gv(dict(port._gv, tm_engagement=old))
    while st["step"] == "p_rains":
        st = E.answer(port, st["waiting"][0], "pass", {})
    assert port.logged("tm_piracy_roll")[0]["base"] == 2


def test_11_the_route_takes_the_power(new_game, admin_api, player_api, db):
    gid = _game(new_game, admin_api, db, _ship("alboran", "north_africa", "C"), _ship("alboran", "nasrid", "C"),
                _ship("alboran", "nasrid", "C"))
    _impulse(db, gid, "muslim", 2)
    r = _api(player_api, "muslim")("POST", f"/games/{gid}/tm/piracy", params={"faction": "muslim"},
                                   json={"zone": "alboran", "target": "spain", "power": "north_africa"}, ok=False)
    assert r.status_code == 200 and r.json()["engagement"]["power"] == "north_africa"


def test_12_ragusas_squadron_defends_nobody_else(monkeypatch):
    _war(monkeypatch, ("france", "castile"), ("france", "aragon"))
    gv = _gv(_ship("ragusa", "ragusa"))
    zone = next(z for z in de._tm_board_def()["spaces"]["ragusa"]["ports"])
    gv["tm_markers"].append(_ship(zone, "france"))
    seen = P.defence_dice(gv, 2, zone, "france", "spain", False)["ships"]
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("ctype") != "ragusa.ns"]
    assert seen == P.defence_dice(gv, 2, zone, "france", "spain", False)["ships"]


# ── PIRACY-14: the limits under the two events ────────────────────────────────

def _pmark(zone, t="pirate_m"):
    return {"kind": "piece", "type": t, "space": zone}


def test_14_tlemcen_does_not_go_where_a_marker_of_his_is_and_algiers_does():
    ship = _ship("alboran", "north_africa", "C")
    for grants, ok in (({"piracy_no_markers": True, "piracy_limits": True}, False), ({"piracy_no_markers": True}, True)):
        gv = _gv(ship, _pmark("alboran"))
        gv["tm_impulse"] = _imp("muslim", kind="event", cp=8, **grants)
        bad = [r["code"] for r in P.requirements(gv, 1, "alboran", "muslim", "spain", True, "north_africa") if not r["ok"]]
        assert bad == ([] if ok else ["once"])


def test_14_the_card_gives_that_grant():
    gv = _evgv()
    gv["tm_impulse"] = _imp("muslim", kind="event", cp=0)
    port = FakeCols(gv)
    _play(port, "TM-012", "muslim")
    EV.answer(port, "muslim", {"option": "cp"})
    g = I.grants_of(port._gv["tm_impulse"], 1, "muslim")
    assert g["piracy_no_markers"] and g["piracy_limits"]
    assert any("not where a piracy marker" in n for n in A.menu(port._gv, 1, "muslim")["grants"])


def test_14_a_zone_once_during_the_event_at_sea_and_in_an_ocean_zone():
    gv = _ogv()
    gv["colonies"]["cape_verde"]["owner"] = gv["colonies"]["elmina"]["owner"] = "portugal"
    gv["tm_markers"].append(NAO("nao_m02", "ocean_1"))
    gv["tm_impulse"] = _imp("muslim", kind="event", cp=8, piracy_no_markers=True)
    port = OFake(gv, dice=[1] * 20)
    O.start(port, "nao_m02", "portugal", "muslim", event=True)
    assert P.event_zones(port._gv, 1, "muslim") == ["ocean_1"]
    port._gv["tm_engagement"] = None
    with pytest.raises(E.Refused, match="once during the event"):
        O.start(port, "nao_m02", "portugal", "muslim", event=True)
    assert not any(m.get("type") == "pirate_m" for m in port._gv["tm_markers"])
    O.start(port, "nao_m02", "portugal", "muslim", event=P.BY_HAND)                # the moderator, always


def test_14_and_in_the_winters_algiers_step():
    gv = _gv(_ship("alboran", "north_africa", "C"))
    gv["tm_winter_started_turn"] = 1
    port = PFake(gv, dice=[1] * 20)
    P.start(port, "alboran", "spain", "muslim", event=True)
    port._gv["tm_engagement"] = None
    with pytest.raises(E.Refused, match="once during the event"):
        P.start(port, "alboran", "spain", "muslim", event=True)
    port._gv[P.WINTER_ZONES]["turn"] = 7                                           # another turn's
    P.start(port, "alboran", "spain", "muslim", event=True)


# ── PIRACY-16: a Nao lost to piracy, back next turn (17.4) ────────────────────────────────────

def test_16_a_nao_removed_by_piracy_comes_back_next_turn():
    port, _st = _ogo(_ogv(), dice=[5, 6])
    gone = _nao(port)
    assert gone["space"] == "turn_track" and not gone.get("damaged") and O.LOST_KEY not in port._gv
    assert PNAO not in A._free_naos(port._gv, "portugal") and PNAO not in EV._free_naos(port._gv, "portugal", 9)      # this turn
    old = dict(_naos(), **{O.LOST_KEY: [PNAO]})                                    # a game where it had left for good
    assert PNAO not in A._free_naos(old, "portugal")
    port = OFake(old)
    O.new_turn(port)
    assert PNAO in A._free_naos(port._gv, "portugal")
    assert PNAO in A._free_naos(_naos(), "portugal")                               # an old save, without the list


# ── PIRACY-17: the limit of two Naos ──────────────────────────────────────────

def test_17_the_two_naos_are_those_at_sea_and_in_settlements_not_the_special_ones():
    go = lambda *naos: X.voyage(dict(_naos(*naos, ("nao_s01", "built_naos")), tm_x=1), 3, "spain", "built_naos", "ocean_1",
                                PICK("nao_s01"), _dice(6, 6), {})[2]["warnings"]
    assert not any("two Naos" in w for w in go(("columbus", "ocean_1"), ("nao_s11", "ocean_1")))
    assert any("two Naos" in w for w in go(("nao_s11", "hispaniola"), ("nao_s12", "cuba")))
    gv = _naos(("nao_s11", "ocean_1"), ("nao_s12", "ocean_1"), ("columbus", "built_naos"))
    rep = X.voyage(gv, 3, "spain", "built_naos", "ocean_1", PICK("columbus"), _dice(6, 6), {})[2]
    assert not any("two Naos" in w for w in rep["warnings"])


def test_17_albuquerque_counts_them_too():
    from tests.test_rules_tm_events import FakeHands
    for naos, asked in (((("vasco_da_gama", "ocean_5"), ("nao_p11", "ocean_1")), True),
                        ((("nao_p12", "cape_verde"), ("nao_p11", "ocean_1")), False)):
        gv = _evgv()
        gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("kind") != "nao"] + [NAO(*n) for n in naos]
        port = FakeHands(gv)
        _play(port, "TM-067", "portugal")
        port._gv["colonies"] = {**(gv.get("colonies") or {}), "elmina": {"owner": "portugal", "ocean": "ocean_1"}}
        p = EV.answer(port, "portugal", {"option": "nao"})
        assert bool(p) is asked                       # a settlement is on the map; the box has no limit (5.2, 17.4)
        if p:
            EV.answer(port, "portugal", {"settle": []})
        assert any(m.get("kind") == "nao" and m.get("space") == "built_naos" for m in port._gv["tm_markers"])


# ── PIRACY-19: Maritime Technology ────────────────────────────────────────────

@pytest.mark.parametrize("tech,vp", [(True, True), (False, False)])
def test_19_columbus_explores_with_maritime_technology(tech, vp):
    gv = _evgv()
    gv["tm_vp"]["flags"] = {"spain": {"tech": tech}}
    gv["tm_markers"].append(NAO("nao_s01", "built_naos"))                         # crew 0
    gv["colonies"] = {"hispaniola": {"owner": "none", "ocean": "ocean_7", "resource_id": None}}
    port = FakeCols(gv, dice=[5, 5])
    _play(port, "TM-121", "spain")
    EV.answer(port, "spain", {"nao": "nao_s01", "spot": "hispaniola"})
    assert ("spain" in W.cart_holders(port._gv, "ocean_7")) is vp                 # 10, or 11 with it


# ── PIRACY-20: School of Sagres is its event ──────────────────────────────────

def test_20_sagres_spent_for_its_cp_frees_nobody(new_game, admin_api, player_api, db):
    gid = _game(new_game, admin_api, db, NAO("nao_p01", "ocean_1"), _hex("ocean_1"), _hex("ocean_2"), **FREE)
    _impulse(db, gid, "portugal", 3)
    from datetime import datetime, timezone
    inst = next((i for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=gid) if "Sagres" in i.card.name), None)
    if inst is None:
        card = cm.CastleCard(game_type_code="tm", card_natural_id="TM-SAG", name="School of Sagres, Henry the Navigator", deck_type="main")
        db.add(card)
        db.flush()
        inst = cm.CastleGameCardInstance(game_id=gid, card_id=card.id, deck_type="main", draw_order=0)
        db.add(inst)
    inst.state, inst.played_at = "discarded", datetime.now(timezone.utc)
    db.commit()
    assert _move(player_api, gid, "portugal", "nao_p01", "ocean_1", "ocean_2").status_code == 200
    rep = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_nao_voyage").one().action_data
    assert any("Ocean Zone 1 (16.1)" in w for w in rep["warnings"])

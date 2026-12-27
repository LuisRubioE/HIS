"""TM: the third external audit, who is an enemy or an ally of which power and in which space, the
treaties and the surrender, and the Spring Deployment. Each case is one finding, on the real map with
only the pieces it needs."""
import copy
from types import SimpleNamespace as NS

import pytest

from app.castle import deck_engine as de
from app.castle.games.tm import actions as A
from app.castle.games.tm import assault as AS
from app.castle.games.tm import deals as TD
from app.castle.games.tm import diplomacy as DIP
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import impulses as IMP
from app.castle.games.tm import movecheck as C
from app.castle.games.tm import naval as N
from app.castle.games.tm import sieges as SG
from app.castle.games.tm import spring as SP
from tests.test_rules_tm_engagement import D
from tests.test_rules_tm_events import FakeEv, _play
from tests.test_tm_audit_move import _gv, _hard, _impulse, _lead, _ship, _u
from tests.test_tm_play_a import _api, _game, _get

NASRID_NON_KEYS = ("loja", "alhama", "baza", "setenil", "guadix", "albox", "sohail")


def _moor(sid, n=1):
    return [{"kind": "unit", "space": sid, "ctype": "morisco.reg.1", "v": 1} for _ in range(n)]


def _values(gv, player, action, turn=5):
    return {o["value"] for o in A.choices(gv, turn, player, action)}


def _siege(sid, besieger, powers, defender=None, inside=()):
    return {sid: {"besieger": besieger, "powers": list(powers), "defender": defender, "def_powers": list(inside),
                  "turn": 1, "since_impulse": 0, "assaults": []}}


def _by_resource(gv, player, turn=5, cp=4):
    """The player's open impulse, extended with a resource."""
    row = {"n": 1, "player": player, "kind": "ops", "card": "C", "cp": 3 + cp, "grants": {},
           "extensions": [{"card": "Gold", "cp": cp}]}
    return dict(gv, tm_impulse={"turn": turn, "n": 1, "current": "spain", "passes": 0, "log": [row]})


# ── who is an enemy where (2.2, 17.2, 17.3) ──────────────────────────────────

def test_oraact_1_nothing_is_built_in_besieged_gibraltar_during_the_truce():
    gv = _gv(_u("gibraltar", "nasrid", 3), ctrl={"gibraltar": "castile"}, tm_sieges=_siege("gibraltar", "muslim", ["nasrid"]))
    assert not E.at_war(gv, "castile", "nasrid") and E.enemy(gv, "castile", "nasrid", "gibraltar")
    assert not E.enemy(gv, "castile", "nasrid", "jerez")
    for action in ("regular", "militia", "cavalry", "squadron"):
        assert "gibraltar" not in _values(gv, "spain", action, 1), action
    with pytest.raises(A.Refused):
        A.execute(gv, 1, "spain", "militia", "gibraltar")
    # the other way round, the corsair too
    gv = _gv(_u("gibraltar", "castile", 3), ctrl={"gibraltar": "nasrid"}, tm_sieges=_siege("gibraltar", "spain", ["castile"]))
    for action in ("regular", "militia", "cavalry", "squadron", "corsair"):
        assert "gibraltar" not in _values(gv, "muslim", action, 1), action
    # with nobody outside it is a home space like the others
    assert "gibraltar" in _values(_gv(ctrl={"gibraltar": "castile"}), "spain", "militia", 1)


def test_oraact_1_the_papacys_enemies_stop_its_recruits_in_rome():
    gv = _gv(_u("rome", "north_africa", 4), papacy_ally="france", peace=[("france", "north_africa")],
             tm_sieges=_siege("rome", "muslim", ["north_africa"], "france"))
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("space") == "rome" and "papa" in str(m.get("ctype")))]
    assert not E.at_war(gv, "france", "north_africa")
    assert "rome" not in _values(gv, "france", "regular", 4) and "ravenna" in _values(gv, "france", "regular", 4)


def test_oraact_2_only_the_enemies_of_the_power_that_recruits_count():
    gv = _gv(_u("tangier", "aragon", 1), ctrl={"tangier": "north_africa"}, allied=[("north_africa", "spain")],
             war=[("nasrid", "spain")], muley_hacen_zahara=True)
    assert "tangier" in _values(gv, "muslim", "regular", 6)
    assert "tangier" not in _values(_gv(_u("tangier", "aragon", 1), ctrl={"tangier": "north_africa"},
                                        war=[("north_africa", "spain")]), "muslim", "regular", 6)


# ── the Nasrids and the Moriscos (12.1, 20.1) ────────────────────────────────

def test_fixpow_3_a_nasrid_key_is_always_a_source_of_the_line():
    held = {s: "castile" for s in NASRID_NON_KEYS}
    gv = _gv(_u("loja", "nasrid", 2), ctrl=dict(held, granada="nasrid", malaga="nasrid", almeria="nasrid", zahara="castile",
                                                gibraltar="castile"),
             war=[("nasrid", "spain")], muley_hacen_zahara=True)
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") == "unit" and m.get("space") != "loja")]
    assert AS.has_loc(gv, 3, ["nasrid"], "loja") and "loja" in _values(gv, "muslim", "control", 3)
    # a fortress with a Nasrid marker is none: it lost the home property
    gv = _gv(ctrl={**held, **{k: "castile" for k in ("granada", "malaga", "almeria")}}, war=[("nasrid", "spain")])
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("kind") not in ("unit", "leader") and not (
        m.get("kind") == "control" and m.get("space") == "alhama")] + [{"kind": "control", "space": "alhama", "power": "nasrid"}]
    assert not AS.has_loc(gv, 3, ["nasrid"], "loja")


def test_fixpow_4_the_moriscos_take_spaces_whatever_north_africa_is_to_spain():
    for rel in ({}, {"allied": [("north_africa", "spain")]}, {"war": [("north_africa", "spain")]}):
        gv = _gv(_moor("almeria", 1), ctrl=dict({s: "castile" for s in NASRID_NON_KEYS}, almeria="nasrid", granada="castile",
                                                malaga="castile"), nasrids_surrender=True, muley_hacen_zahara=True, **rel)
        gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") == "unit" and m.get("space") != "almeria")]
        assert "albox" not in _values(_impulse(gv, 5, "muslim"), "muslim", "control"), "only with a resource's CP"
        gv = _by_resource(gv, "muslim")
        assert "albox" in _values(gv, "muslim", "control"), rel
        after, rep = A.execute(gv, 5, "muslim", "control", "albox")
        assert rep["morisco"] and E.board(after, 5).player_of(E.board(after, 5).controller("albox")) == "muslim"
        assert "jerez" not in _values(gv, "muslim", "control")


# ── Gibraltar, the truce of Castile and the Nasrids, and the surrender (20.1, 22.1) ──

def test_fixpow_1_gibraltar_opens_to_aragon_and_north_africa_after_the_surrender():
    gv = _gv(_u("jerez", "aragon", 2), _u("ceuta", "north_africa", 2), ctrl={"gibraltar": "castile"}, peace=[("spain", "nasrid")])
    assert E.barred(gv, "aragon", "gibraltar") and E.barred(gv, "north_africa", "gibraltar")
    gone = dict(gv, nasrids_surrender=True)
    assert not E.barred(gone, "aragon", "gibraltar") and not E.barred(gone, "north_africa", "gibraltar")
    assert not [w for w in _hard(gone, "jerez", "gibraltar", ["aragon"], 5) if "Gibraltar" in w]


def test_oramove_5_the_truce_bars_the_other_sides_homes_whoever_holds_them():
    gv = _gv(_u("cordoba", "castile", 2), _u("setenil", "nasrid", 2), ctrl={"loja": "portugal", "zahara": "portugal", "jerez": "portugal"},
             allied=[("portugal", "spain")])
    assert E.gibraltar_truce(gv)
    assert "Castilians may not enter" in E.barred(gv, "castile", "loja") and not E.barred(gv, "aragon", "loja")
    assert "Nasrids may not enter" in E.barred(gv, "nasrid", "jerez") and not E.barred(gv, "north_africa", "jerez")
    assert not E.barred(gv, "castile", "gibraltar") and not E.barred(gv, "nasrid", "gibraltar")
    assert any("Nasrids may not enter" in w for w in _hard(gv, "setenil", "zahara", ["nasrid"]))
    # their own by an event (Alhama, TM-100): his player's marker; and with the war nothing of this holds
    assert not E.barred(_gv(ctrl={"alhama": "spain"}), "castile", "alhama")
    war = dict(gv, muley_hacen_zahara=True)
    assert not E.barred(war, "castile", "loja") and not E.barred(war, "nasrid", "jerez")


def test_oramove_7_no_leader_alone_into_gibraltar_with_the_other_sides_units():
    alone = lambda *g, **k: _hard(_gv(_lead("sohail", "el_zagal"), *g, **k), "sohail", "gibraltar", ["nasrid"])
    assert any("13.1" in w for w in alone(_u("gibraltar", "castile", 1)))
    assert not any("army leaders without land units" in w for w in alone())


def test_oramove_8_the_papal_front_counts_for_interceptions():
    # France at war with the Papacy, Spain its ally, no war between them: in Rome, and only there, they fight
    gv = _gv(_u("gaeta", "france", 2), _u("siena", "castile", 2), ctrl={"rome": "papacy"}, papacy_ally="spain", war=[("france", "papacy")], peace=[("france", "spain")])
    assert E._enemy_of(gv, ["france"], "castile", "rome") and not E._enemy_of(gv, ["france"], "castile", "naples")
    seen = lambda to: [c["space"] for c in E.intercept_candidates(gv, 3, "gaeta", to, ["france"], "france")]
    assert seen("rome") == ["siena"]


def test_fixpow_8_the_moriscos_places_are_spains_enemies_whatever_north_africa_agrees():
    gv = _gv(_moor("setenil", 2), _u("seville", "castile", 4), ctrl={"setenil": "nasrid"}, nasrids_surrender=True, peace=[("spain", "north_africa")])
    DIP._set_relation(gv, "spain", "north_africa", "allied")
    assert E.at_war(gv, "castile", "morisco") and not E.friendly(gv, "castile", "morisco")
    assert SG.besiegeable(gv, 5, "setenil", ["castile"])
    assert not any("ally" in w for w in _hard(gv, "seville", "setenil", ["castile"], 5))
    gv["tm_sieges"] = _siege("setenil", "spain", ["castile"], "muslim", ["morisco"])
    gv["tm_markers"] += _u("setenil", "castile", 4)
    assert "setenil" in SG.check(gv, 5)[0].get("tm_sieges", {})                  # not lifted as an ally's
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("space") != "setenil" or m.get("kind") == "control"]
    assert "setenil" not in E.avoid_destinations(dict(gv, tm_sieges={}), 5, "seville", "jerez", "castile")


# ── the Spring Deployment (10) ───────────────────────────────────────────────

def _spring(gv, turn=3):
    return NS(game_variables=gv, current_turn=turn, game_type_code="tm", status="active")


def _plan(gv, power, origin, dest, units, leaders=(), turn=3):
    g = _spring(gv, turn)
    return SP._check_plan(g, {"done": {}}, SP._player_of(power),
                          {"power": power, "origin": origin, "dest": dest, "units": units, "leaders": list(leaders)}, SP._ms(g))


def test_oraspr_1_the_war_at_sea_shuts_the_zone():
    ships = [*_ship("ceuta", "portugal"), *_ship("ceuta", "portugal"), *_ship("gibraltar", "spain")]
    gv = _gv(_u("ceuta", "portugal", 1), ships, ctrl={"ceuta": "portugal", "gibraltar": "castile"}, peace=[("portugal", "spain")])
    by_sea = lambda g: {s for s, how in SP.destinations(_spring(g), "portugal", "ceuta", 1).items() if how == "sea"}
    assert by_sea(gv)
    war = copy.deepcopy(gv)
    war["tm_markers"].append({"kind": "piece", "type": "war_at_sea", "space": "dip.portugal.spain", "src": "alcacovas"})
    assert N.naval_war(war, "portugal", "castile") and not by_sea(war)


def test_oraspr_7_a_zone_is_open_to_the_power_with_a_squadron_of_its_own():
    game = lambda *ships, **k: _spring(_gv(*ships, **k))
    open_ = lambda g, power, z="alboran": SP._sea_open(g, power, z, SP._ms(g))
    na = _ship("melilla", "north_africa")
    far = lambda g: SP.destinations(g, "nasrid", "almeria", 1).get("melilla")
    assert far(game(na, ctrl={"melilla": "north_africa"})) is None
    assert far(game(na, _ship("almeria", "nasrid"), ctrl={"melilla": "north_africa"})) == "sea"
    assert open_(game(na), "north_africa") and not open_(game(na), "nasrid")
    assert open_(game(na, _ship("almeria", "nasrid")), "nasrid")
    lent = [dict(na[0], lent_to="nasrid")]
    assert open_(game(lent), "nasrid")
    assert open_(game(na, nasrids_surrender=True), "nasrid")                    # 22.1: North African units
    # one navy: Castile's and Aragon's; France's and Catalonia's on Turn 1
    ship, zone = _ship("denia", "spain"), "lion"
    assert open_(game(ship), "castile", zone) and open_(game(ship), "aragon", zone)
    cat = _ship("barcelona", "catalonia")
    zone = D["spaces"]["barcelona"]["ports"][0]
    g = game(cat)
    assert not open_(g, "france", zone)
    g.current_turn = 1
    assert open_(g, "france", zone)
    # Portugal's do not open it to the Beltranejos
    lis = _ship("lisbon", "portugal")
    zone = D["spaces"]["lisbon"]["ports"][0]
    assert open_(game(lis), "portugal", zone) and not open_(game(lis), "beltranejos", zone)


def test_oraspr_a1_the_papal_squadron_shuts_the_tyrrhenian():
    fr = _ship("genoa", "france")
    pap = _ship("rome", "papacy")
    game = lambda *g, **k: _spring(_gv(*g, ctrl={"genoa": "france", "naples": "france"}, **k), 5)
    open_ = lambda g: SP._sea_open(g, "france", "tyrrhenian", SP._ms(g))
    quiet = {"peace": [("france", "spain"), ("france", "papacy")]}
    assert D["spaces"]["rome"]["ports"] == ["tyrrhenian"]
    borgia = _spring(_gv(fr, pap, _u("marseille", "france", 2), ctrl={"genoa": "france", "naples": "france", "nice": "france"},
                         tm_papal_muslim={"turn": 4}, current_pope="alexander_vi", **quiet), 5)
    rise = lambda: SP.event_destinations(borgia, "france", "marseille", 1, passes=1)
    assert "genoa" in rise() and "naples" not in rise()
    borgia.game_variables["tm_markers"] = [m for m in borgia.game_variables["tm_markers"] if m.get("ctype") != "papacy.ns"]
    assert "naples" in rise()
    assert open_(game(fr, pap, **quiet))                                          # an inactive Papacy: no major power's
    assert not open_(game(fr, pap, tm_papal_muslim={"turn": 4}, current_pope="alexander_vi", **quiet))
    assert not open_(game(fr, pap, papacy_ally="spain", war=[("france", "papacy")], peace=[("france", "spain")]))
    assert open_(game(fr, pap, papacy_ally="france", **quiet))


def test_oraspr_5_a_morisco_uprising_stops_the_deployment():
    gv = _gv(_u("fez", "north_africa", 2), _u("granada", "nasrid", 2), ctrl={"sohail": "nasrid", "malaga": "nasrid"})
    gv["tm_markers"].append({"kind": "piece", "type": "moriscos_up", "space": "sohail"})
    d = lambda power, origin, units=None: SP.destinations(_spring(gv, 4), power, origin, 1, units=units)
    assert "sohail" in d("nasrid", "granada") and "sohail" not in d("nasrid", "granada", {"north_africa"})
    ev = SP.event_destinations(_spring(gv, 4), "nasrid", "granada", 1, units={"north_africa"})
    assert "sohail" not in ev and "sohail" in SP.event_destinations(_spring(gv, 4), "nasrid", "granada", 1)


def test_oraspr_2_a_french_leader_does_not_pass_through_catalonia():
    gv = _gv(_u("bordeaux", "france", 3), _lead("bordeaux", "tremoille"), _lead("bordeaux", "anjou"),
             ctrl={"jaca": "catalonia", "lerida": "catalonia"})
    reach = lambda *l: set(SP.destinations(_spring(gv, 5), "france", "bordeaux", 1, units={"france"}, leaders=l))
    homes = {s for s, x in D["spaces"].items() if "catalonia" in (x.get("home"), x.get("home2"))}
    assert reach() & homes and reach("anjou") == reach() and not reach("tremoille") & homes
    beyond = reach() - homes - reach("tremoille")
    assert "jaca" in beyond
    with pytest.raises(ValueError, match="cannot be reached"):
        _plan(gv, "france", "bordeaux", "jaca", {"france|inf|R": 1}, ["tremoille"], 5)
    assert _plan(gv, "france", "bordeaux", "jaca", {"france|inf|R": 1}, (), 5)["dest"] == "jaca"
    with pytest.raises(ValueError, match="20.8"):
        _plan(gv, "france", "bordeaux", "lerida", {"france|inf|R": 1}, ["tremoille"], 5)
    ev = SP.event_destinations(_spring(gv, 5), "france", "bordeaux", 1, passes=1, units={"france"}, leaders=["tremoille"])
    assert not set(ev) & homes
    row = next(k for r in SP._troop_rows(_spring(gv, 5), {"done": {}}, "france") for k in r["keys"] if k["id"] == "bordeaux")
    assert "jaca" not in row["dests_led"]["tremoille"] and "anjou" not in row["dests_led"]


def test_oraspr_3_a_formation_with_none_of_the_power_is_not_its_deployment():
    gv = _gv(_u("plasencia", "portugal", 2), _u("plasencia", "beltranejos", 2), _lead("plasencia", "alfonso_v"),
             ctrl={"plasencia": "beltranejos", "toro": "beltranejos"})
    dest = sorted(SP.destinations(_spring(gv, 1), "beltranejos", "plasencia", 1))[0]
    with pytest.raises(ValueError, match="at least one unit or leader"):
        _plan(gv, "beltranejos", "plasencia", dest, {"portugal|inf|R": 2}, ["alfonso_v"], 1)
    bel = next(r["cls"] for r in SP._classes_at(_spring(gv, 1), "beltranejos", "plasencia", gv["tm_markers"]) if not r["needs_multi"])
    assert _plan(gv, "beltranejos", "plasencia", dest, {"portugal|inf|R": 1, bel: 1}, ["alfonso_v"], 1)["n"] == 2
    # Ferdinand and one crown's troops: as it was (the owner is asked)
    gv = _gv(_u("zaragoza", "castile", 2), _u("zaragoza", "aragon", 1), _lead("zaragoza", "ferdinand"))
    dest = sorted(SP.destinations(_spring(gv, 1), "aragon", "zaragoza", 1))[0]
    assert _plan(gv, "aragon", "zaragoza", dest, {"castile|inf|R": 2}, ["ferdinand"], 1)


def test_oraspr_4_the_other_powers_leader_goes_with_the_one_of_both():
    gv = _gv(_u("plasencia", "portugal", 1), _u("plasencia", "beltranejos", 2), _lead("plasencia", "alfonso_v"), _lead("plasencia", "joao_ii"),
             ctrl={"plasencia": "beltranejos"})
    game = _spring(gv, 1)
    assert set(SP._leaders_at(game, "beltranejos", "plasencia", gv["tm_markers"])) == {"alfonso_v", "joao_ii"}
    bel = next(r["cls"] for r in SP._classes_at(game, "beltranejos", "plasencia", gv["tm_markers"]) if not r["needs_multi"])
    dest = sorted(SP.destinations(game, "beltranejos", "plasencia", 1))[0]
    assert set(_plan(gv, "beltranejos", "plasencia", dest, {bel: 1}, ["alfonso_v", "joao_ii"], 1)["lids"]) == {"alfonso_v", "joao_ii"}
    with pytest.raises(ValueError, match="both powers"):
        _plan(gv, "beltranejos", "plasencia", dest, {bel: 1}, ["joao_ii"], 1)
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("id") != "alfonso_v"]
    with pytest.raises(ValueError, match="may not go"):                          # refused, never left behind in silence
        _plan(gv, "beltranejos", "plasencia", dest, {bel: 1}, ["joao_ii"], 1)


# ── wars, treaties and the sieges they find (9.4, 12.5, 20.4, 20.7) ──────────

def _besieged(sid, besieger, power, defender, inside, **k):
    """n units of a power besieging a place held by another."""
    return _gv(_u(sid, power, 4), _u(sid, inside, 1), tm_sieges=_siege(sid, besieger, [power], defender, [inside]), **k)


def test_fixpow_2_a_new_war_separates_only_the_two_powers_that_open_it():
    gv = _besieged("granada", "spain", "castile", "muslim", "nasrid", war=[("spain", "nasrid")], peace=[("spain", "north_africa")],
                   rulers={"spain": "cardinal_cisneros"})
    at = lambda g, sid: {E._power(m) for m in g["tm_markers"] if m.get("space") == sid and m.get("kind") == "unit"}
    port = FakeEv(gv)
    port.turn = lambda: 5
    _play(port, "TM-037", "spain")
    assert DIP.relation(port.gv(), "spain", "north_africa") == "war"
    assert at(port.gv(), "granada") == {"castile", "nasrid"} and "granada" in port.gv()["tm_sieges"]
    # Spain and France, with Barcelona besieged; the French beside the Spanish go
    gv = _besieged("barcelona", "spain", "aragon", "france", "catalonia", peace=[("spain", "france")])
    gv["tm_markers"] += _u("valladolid", "france", 1) + _u("valladolid", "castile", 1)
    out = EV.separate_at_war(gv, 3, "spain", "france")
    assert at(gv, "barcelona") == {"aragon", "catalonia"} and at(gv, "valladolid") == {"castile"} and len(out) == 1
    # Spain and Portugal, with Toro besieged
    gv = _besieged("toro", "spain", "castile", "portugal", "beltranejos", ctrl={"toro": "beltranejos"})
    assert EV.separate_at_war(gv, 3, "spain", "portugal") == [] and at(gv, "toro") == {"castile", "beltranejos"}


def test_fixpow_7_a_peace_ends_the_sieges_between_the_two():
    gv = _besieged("zaragoza", "france", "france", "spain", "aragon", war=[("france", "spain")])
    port = FakeEv(copy.deepcopy(gv))
    port.turn = lambda: 3
    _play(port, "TM-118", "france")
    assert DIP.relation(port.gv(), "france", "spain") != "war" and not port.gv().get("tm_sieges")
    assert port.logged("tm_siege_end")[0]["result"] == "peace"
    assert not [m for m in port.gv()["tm_markers"] if m.get("space") == "zaragoza" and E._power(m) == "france"]
    # by a deal: Lanzarote and Otranto are the ones a Winter may leave
    port = FakeEv(copy.deepcopy(gv))
    port.turn = lambda: 3
    TD.apply(port, "france", "spain", [{"kind": "peace", "a": "france", "b": "spain"}])
    assert not port.gv().get("tm_sieges") and port.logged("tm_siege_end")[0]["result"] == "peace"
    # the Catalans of France go on with theirs: they are at war with Spain for good
    cat = _besieged("zaragoza", "france", "catalonia", "spain", "aragon", war=[("france", "spain")])
    port = FakeEv(cat)
    port.turn = lambda: 3
    TD.apply(port, "france", "spain", [{"kind": "peace", "a": "france", "b": "spain"}])
    assert "zaragoza" in port.gv()["tm_sieges"]


@pytest.mark.parametrize("state", [{"peace_alcacovas": True, "alcacovas_turn": 3},
                                   {"peace_alcacovas": False, "peace_alcacovas_locked": True, "alcacovas_turn": 3}])
def test_oramove_1_what_the_signing_ended_a_broken_peace_does_not_bring_back(state):
    """9.2, 18.5 and 20.4: no longer allies after the signing; only the settlements and the Canaries are free again."""
    gv = _gv(_u("braganza", "portugal", 2), _u("sanabria", "beltranejos", 1), ctrl={"sanabria": "beltranejos"}, war=[("portugal", "spain")])
    signed = dict(gv, **state)
    assert E.friendly(gv, "portugal", "beltranejos") and not E.friendly(signed, "portugal", "beltranejos")
    assert _hard(signed, "braganza", "sanabria", ["portugal"], 6) and not _hard(gv, "braganza", "sanabria", ["portugal"], 6)
    assert "beltranejos" in SP.deploy_powers(_spring(gv), "portugal") and "beltranejos" not in SP.deploy_powers(_spring(signed), "portugal")
    assert "portugal" not in E.limited_homes(signed, "beltranejos")
    assert IMP.beltranejos_refusal(_impulse(signed, 6, "portugal"), 6, "portugal", "move_clear", ["beltranejos"], 1)
    assert AS._alcacovas_rules(signed, ["beltranejos"]) and not AS._alcacovas_rules(gv, ["beltranejos"])
    assert not de._tm_hc_limit_applies(signed, "portugal") and de._tm_hc_limit_applies(gv, "portugal")
    # the Canary Islands: closed only while the peace is in force
    assert any("20.4" in w or "Canar" in w for w in _hard(
        dict(signed, tm_markers=signed["tm_markers"] + _u("la_gomera", "portugal", 1)), "la_gomera", "el_hierro", ["portugal"], 6)) == state["peace_alcacovas"]


# ── the navies (16.1, 21.7, 22.1) and the loans (2.4, 9.2, 16.8) ─────────────

def test_fixpow_9_one_muslim_navy_after_the_surrender():
    gv = _gv(_ship("almeria", "nasrid"), _ship("badis", "north_africa"))
    navies = lambda g: [o["value"] for o in A.naval_move_powers(g, "muslim", 5)]
    assert navies(gv) == ["north_africa", "nasrid"] and navies(dict(gv, nasrids_surrender=True)) == ["north_africa"]
    alone = dict(_gv(_ship("almeria", "nasrid")), nasrids_surrender=True)
    assert navies(alone) == ["north_africa"] and N.navy(alone, 5, "muslim", ["nasrid"]) == "north_africa"


def test_oramove_4_borgias_papal_squadron_is_a_navy_of_its_own():
    borgia = {"tm_papal_muslim": {"turn": 4}, "current_pope": "alexander_vi", "tm_borgia_by": "muslim"}
    gv = _gv(_u("bone", "north_africa", 2), _ship("barbary", "papacy"), ctrl={"bone": "north_africa"}, war=[("north_africa", "spain")], **borgia)
    assert N.fleet(gv, 4, "papacy") == "papacy" and N.navy(gv, 4, "muslim", ["papacy"]) == "papacy"
    assert not C._carriers(gv, 4, "barbary", "muslim", ["north_africa"]) and C._carriers(gv, 4, "barbary", "muslim", ["papacy"])
    assert [o["value"] for o in A.naval_move_powers(gv, "muslim", 4)] == ["papacy"]
    # not with North Africa's in one move, nor into its ports
    gv["tm_markers"] += _ship("barbary", "north_africa")
    sail = lambda to, powers: C.check(gv, 4, "barbary", to, N.picks_at(gv, "barbary", powers, "muslim", 4))["hard"]
    assert any("one Naval Move is of one major power" in w for w in sail("alboran", ["papacy", "north_africa"]))
    assert any("21.7" in w for w in sail("bone", ["papacy"])) and not sail("bone", ["north_africa"])
    # a Christian ally's still sails with its ally's (the addendum, 10)
    assert N.fleet(_gv(papacy_ally="spain"), 4, "papacy") == "spain"


def test_oraspr_a2_a_lent_squadron_crosses_no_closed_strait_nor_river():
    gv = _gv(_ship("sale", "north_africa"), ctrl={"tangier": "portugal", "ceuta": "portugal", "gibraltar": "castile"})
    lend = lambda g, f, t, sid: TD._loan(g, 3, *(TD._pl(x) for x in (f, t)), {"kind": "loan", "from": f, "to": t, "space": sid, "n": 1}, {"lent": {}})
    with pytest.raises(TD.Refused, match="no port the squadrons could reach"):
        lend(gv, "north_africa", "nasrid", "sale")
    from app.castle.games.tm import passage as PS
    pid = next(k for k in C.STRAITS if "alboran" in k)
    free = dict(gv, tm_passage={"turn": 3, "requests": [{"asker": "muslim", "passage": PS.SEAS[pid], "status": "granted"}]})
    lend(free, "north_africa", "nasrid", "sale")
    assert next(m for m in free["tm_markers"] if m.get("lent_to"))["space"] in ("almeria", "malaga")
    # Seville without Jerez
    gv = _gv(_ship("seville", "spain"), ctrl={"jerez": "beltranejos"}, allied=[("spain", "france")])
    with pytest.raises(TD.Refused, match="no port"):
        lend(gv, "spain", "france", "seville")
    lend(_gv(_ship("seville", "spain"), ctrl={"jerez": "castile"}, allied=[("spain", "france")]), "spain", "france", "seville")


# ── agreements, captives and the Winter ──────────────────────────────────────

def test_fixpow_6_no_canary_space_is_yielded_to_portugal_while_the_peace_stands():
    gv = _gv(ctrl={"el_hierro": "castile"})
    assert TD.yield_problem(gv, 5, "el_hierro", "spain", "portugal") is None
    signed = dict(gv, peace_alcacovas=True, alcacovas_turn=3)
    assert "20.4" in TD.yield_problem(signed, 5, "el_hierro", "spain", "portugal")
    assert TD.yield_problem(signed, 5, "el_hierro", "spain", "france") is None
    assert not [x for x in TD.options(signed, 5, "spain", "portugal")["spaces"] if x["to"] == "portugal" and x["id"] == "el_hierro"]
    broken = dict(signed, peace_alcacovas=False, peace_alcacovas_locked=True)
    assert TD.yield_problem(broken, 5, "el_hierro", "spain", "portugal") is None


def test_fixpow_10_paris_is_a_home_key():
    gv = _gv(ctrl={"paris": "france"})
    assert "paris" in TD.militia_homes(gv, 3, "france")
    b = E.board(gv, 3)
    assert set(de._tm_leader_homes(b, "france")) == set(b.home_keys("france")) and "paris" in b.home_keys("france")


def test_fixpow_11_the_unrest_of_a_captive_boabdil_after_the_surrender():
    gv = _gv()
    before, after = DIP.unrest_options(gv, 5, "nasrid"), DIP.unrest_options(dict(gv, nasrids_surrender=True), 5, "nasrid")
    assert "granada" in before and after == DIP.unrest_options(gv, 5, "north_africa") and after


def test_oravp_3_and_fixsea_a1_where_the_militia_of_a_power_without_keys_goes():
    game = lambda **k: NS(game_variables=_gv(**k), current_turn=3, game_type_code="tm", status="active", players=[])
    keys = {p: E.board(_gv(), 3).home_keys(p, held=False) for p in ("portugal", "aragon")}
    g = game(ctrl={**{k: "castile" for k in keys["portugal"]}, "seville": "portugal", "beja": "portugal"})
    g.game_variables["tm_markers"].append({"kind": "status", "type": "fortress", "space": "beja"})
    got = de.tm_replacement_options(g)["portugal"]["portugal"]
    assert got["kinds"] == ["militia"] and {"seville", "beja", "evora"} <= set(got["spaces"])
    g.game_variables["tm_markers"] += _u("seville", "portugal", 3) + _u("beja", "portugal", 4)      # four at most (18.5)
    got = de.tm_replacement_options(g)["portugal"]["portugal"]["spaces"]
    assert "seville" in got and "beja" not in got
    # Aragon, in what Spain has conquered: not in Castile's homes
    g = game(ctrl={**{k: "france" for k in keys["aragon"]}, "melilla": "castile", "badis": "castile"})
    got = set(de.tm_replacement_options(g)["spain"]["aragon"]["spaces"])
    assert {"melilla", "badis"} <= got and not {s for s in got if "castile" in de._tm_homes(s, g.game_variables)}


def test_the_moriscos_strait_is_not_an_allys_of_spain():
    """9.4, 20.1: with Spain allied with North Africa, what the Moriscos hold is still an enemy's of Spain."""
    from app.castle.games.tm import passage as PS
    gv = _gv(ctrl={"gibraltar": "nasrid", "tangier": "portugal", "ceuta": "portugal"}, allied=[("spain", "north_africa")])
    gone = dict(gv, nasrids_surrender=True)
    assert E.held_by(gv, 5, "gibraltar") == "nasrid" and E.held_by(gone, 5, "gibraltar") == "morisco"
    assert not PS.open_already(gone, 5, "spain", "gibraltar") and not C.strait_open(gone, 5, "alboran", "cadiz", {"castile", "spain"})
    assert PS.open_already(gone, 5, "muslim", "gibraltar")

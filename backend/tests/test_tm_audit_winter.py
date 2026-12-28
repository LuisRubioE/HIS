"""TM: the audit of December 2026, builds and the Winter Phase (17, 18), and the Moriscos (20.1)."""
import copy

import pytest

from app.castle import deck_engine as de, models as cm
from app.castle.games.tm import actions as A
from app.castle.games.tm import assault as AS
from app.castle.games.tm import engagement as E
from app.castle.games.tm import impulses as IMP
from app.castle.games.tm import movecheck as MC
from app.castle.games.tm import spring as SP
from app.castle.games.tm import winter as W
from app.castle.games.tm import winter_fleet as WF
from app.castle.games.tm import winter_home as WH
from tests.conftest import tm_headlines_over
from tests.test_rules_tm_engagement import _board
from tests.test_rules_tm_ocean_piracy import OFake

D = de._tm_board_def()
KEYS = {p: [s for s, sp in D["spaces"].items() if sp.get("type") == "key" and p in (sp.get("home"), sp.get("home2"))]
        for p in ("castile", "aragon", "portugal", "north_africa", "nasrid", "beltranejos")}


def _gv(player="spain", cp=5, turn=3, **where):
    gv = _board(**where)
    gv["tm_vp"] = {"store": {}, "flags": {}, "forts": {p: 2 for p in ("spain", "france", "portugal", "muslim")}}
    gv["tm_impulse"] = {"turn": turn, "n": 1, "current": player, "passes": 0,
                        "log": [{"n": 1, "player": player, "kind": "ops", "card": "x", "cp": cp}]}
    return gv


def _hold(gv, power, *sids):
    """The spaces under a power's control (its marker; none in its own home)."""
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") == "control" and m.get("space") in sids)]
    gv["tm_markers"] += [{"kind": "control", "space": s, "power": power} for s in sids
                         if (D["spaces"][s].get("home") != power)]
    return gv


def _surrendered(gv):
    gv["nasrids_surrender"] = True
    return _hold(gv, "spain", *[s for s, sp in D["spaces"].items() if "nasrid" in (sp.get("home"), sp.get("home2"))])


def _u(space, ctype, n=1, face=None, v=1):
    return [dict({"kind": "unit", "space": space, "ctype": ctype, "v": v}, **({"face": face} if face else {})) for _ in range(n)]


def _vals(gv, player, action, turn=3):
    return [o["value"] for o in A.choices(gv, turn, player, action)]


def _row(gv, player, key, turn=3):
    return next(r for r in A.menu(gv, turn, player)["actions"] if r["key"] == key)


def _n(ms, sid, power):
    return sum(int(m.get("v") or 1) for m in ms if m.get("kind") == "unit" and m.get("space") == sid
               and D["catalog"][m["ctype"]]["power"] == power)


# ── whose home space it is now (22.1, 20.2): WINTER-3, WINTER-4, VICTORY-3, WINTER-5 ─

def test_after_the_surrender_the_nasrid_keys_are_castilian_home_keys():
    gv = _surrendered(_gv())
    for s in ("granada", "malaga", "almeria", "guadix"):
        assert s in _vals(gv, "spain", "regular"), s
    assert {"malaga", "almeria"} <= set(_vals(gv, "spain", "squadron"))
    g = type("G", (), {"game_variables": gv, "current_turn": 3, "players": []})()
    b = de._TmBoard(g, 3)
    assert {"granada", "malaga", "almeria"} <= set(b.home_keys("castile"))
    assert {"granada", "malaga", "almeria"} <= set(de.tm_replacement_options(g)["spain"]["castile"]["spaces"])
    gv["tm_markers"] += _u("granada", "castile.inf.1", 6, "R") + _u("malaga", "castile.inf.1", 4, "M")
    assert WH._home(gv, "granada", "castile") and not [s for s in WH.options(gv, 3, "spain")["stacks"] if s["space"] == "granada"]
    assert "malaga" not in de._tm_militia_eligible(de._TmBoard(g, 3), "spain")
    assert "malaga" in WF._home_ports(gv, 3, "spain")


def test_before_the_surrender_they_are_not():
    gv = _hold(_gv(), "spain", "granada", "malaga")
    assert not {"granada", "malaga"} & set(_vals(gv, "spain", "regular"))


def test_exiled_nasrids_winter_as_north_africans():
    gv = _surrendered(_gv("muslim"))
    gv["tm_markers"] += _u("fez", "nasrid.inf.1", 4, "R")
    assert not [s for s in WH.options(gv, 3, "muslim")["stacks"] if s["space"] == "fez" and s["status"] == "must"]
    port = OFake(gv)
    rep = WH.apply(port, "muslim", {})
    assert not rep["eliminated"] and _n(port._gv["tm_markers"], "fez", "nasrid") == 4


def test_berber_homes_build_nothing_before_turn_4():
    berber = {s for s, sp in D["spaces"].items() if sp.get("berber")}
    gv = _gv("muslim")
    assert berber and not berber & set(_vals(gv, "muslim", "regular", 3))
    gv["tm_impulse"]["turn"] = 4
    assert berber & set(_vals(gv, "muslim", "regular", 4))


def test_ottoman_regulars_winter_in_a_north_african_home_key():
    ct = next(c for c, x in D["catalog"].items() if x.get("power") == "ottoman" and x.get("unit") != "ns")
    gv = _gv("muslim")
    gv["tm_markers"] += _u("fez", ct)
    port = OFake(gv)
    assert not WH.apply(port, "muslim", {})["eliminated"] and _n(port._gv["tm_markers"], "fez", "ottoman") == 1


# ── 22.1: no home key, no builds: WINTER-7, VICTORY-4 ───────────────────────

def test_a_power_with_no_home_key_builds_nothing_until_it_regains_one():
    gv = _hold(_gv("portugal"), "spain", *KEYS["portugal"])
    gv["beltranejos_surrender"] = True
    assert not _vals(gv, "portugal", "regular") and not _vals(gv, "portugal", "squadron") and not _vals(gv, "portugal", "escort")
    assert "22.1" in _row(gv, "portugal", "regular")["why_not"]
    with pytest.raises(A.Refused):
        A.execute(gv, 3, "portugal", "regular", "evora")
    _hold(gv, "portugal", KEYS["portugal"][0])
    assert "evora" in _vals(gv, "portugal", "regular")


def test_without_a_castilian_key_aragon_still_builds():
    gv = _hold(_gv(), "portugal", *KEYS["castile"])
    vals = _vals(gv, "spain", "regular")
    assert "corunna" not in vals and any(D["spaces"][s]["home"] == "aragon" for s in vals)


# ── 17.3: WINTER-6, WINTER-23 ────────────────────────────────────────────────

def test_the_nasrids_build_their_corsair_in_their_home_ports():
    gv = _gv("muslim")
    assert {"malaga", "almeria"} <= set(_vals(gv, "muslim", "corsair"))
    gv2, _rep = A.execute(gv, 3, "muslim", "corsair", "malaga")
    ship, = [m for m in gv2["tm_markers"] if m.get("ctype") == "nasrid.ns"]
    assert ship["space"] == "malaga" and ship["face"] == "C"
    assert all(o.get("full") for o in _row(gv2, "muslim", "corsair")["choices"] if o["value"] == "almeria")   # one counter


def test_paris_takes_no_fortress():
    vals = _vals(_gv("france"), "france", "fortress_main")
    assert vals and "paris" not in vals


# ── 20.1 after the surrender: POWERS-A-8 ────────────────────────────────────

def _moriscos(ext=None):
    gv = _surrendered(_gv("muslim", cp=3))
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") == "control" and m.get("space") in ("guadix", "sohail"))]
    gv["tm_markers"] += _u("guadix", "morisco.reg.1")
    if ext:
        gv["tm_impulse"]["log"][0]["extensions"] = [{"card": "Gold", "cp": ext}]
    return gv


PICK = [{"cls": "morisco|reg|", "n": 1}]


def test_the_moriscos_act_only_with_the_cp_of_a_resource():
    gv = _moriscos()
    assert any("never a card: extend" in w for w in MC.check(gv, 3, "guadix", "baza", PICK)["hard"])
    assert "guadix" not in _vals(gv, "muslim", "militia") and "sohail" not in _vals(gv, "muslim", "corsair")
    gv = _moriscos(ext=2)
    assert not any("20.1" in w for w in MC.check(gv, 3, "guadix", "baza", PICK)["hard"])
    assert "guadix" in _vals(gv, "muslim", "militia") and "sohail" in _vals(gv, "muslim", "corsair")
    assert "granada" not in _vals(gv, "muslim", "militia")                      # Spain's
    gv2, rep = A.execute(gv, 3, "muslim", "militia", "guadix")
    assert rep["morisco"] and [m for m in gv2["tm_markers"] if m.get("ctype") == "morisco.reg.2-1" and m["space"] == "guadix"]
    gv2 = IMP.morisco_spend(gv2, 3, 1)
    assert gv2["tm_morisco_active"] == {"turn": 3, "n": 1, "cp": 1} and IMP.morisco_refusal(gv2, 3, 1) is None
    assert "single resource" in IMP.morisco_refusal(gv2, 3, 2)                 # two CP of a resource of two, one spent
    gv2["tm_impulse"]["log"].append({"n": 2, "player": "muslim", "kind": "ops", "cp": 2, "extensions": [{"card": "Ivory", "cp": 2}]})
    assert "one impulse a turn" in IMP.morisco_refusal(gv2, 3, 1)


def test_a_mark_saved_before_the_cp_were_counted_still_reads():
    gv = dict(_moriscos(ext=2), tm_morisco_active={"turn": 3, "n": 1})
    assert IMP.morisco_refusal(gv, 3, 2) is None
    assert IMP.morisco_spend(gv, 3, 1)["tm_morisco_active"] == {"turn": 3, "n": 1, "cp": 1}


def test_moriscos_take_control_only_of_nasrid_home_spaces_and_with_a_resource():
    gv = _moriscos(ext=1)
    _hold(gv, "spain", "baza")
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("ctype") != "morisco.reg.1"] + _u("setenil", "morisco.reg.1")
    near = [s for s in ["setenil", *E.neighbours("setenil", passes=False)] if D["spaces"][s].get("type") in ("simple", "strategic")
            and not any(E.player_of(q) == "muslim" and q != "morisco" for q in E.land_at(gv, s))]
    assert near
    for s in _vals(gv, "muslim", "control"):
        if s in near:
            assert "nasrid" in (D["spaces"][s].get("home"), D["spaces"][s].get("home2")), s
    gv["tm_impulse"]["log"][0].pop("extensions")
    assert not set(near) & set(_vals(gv, "muslim", "control"))


def test_moriscos_are_not_limited_before_the_surrender():
    gv = _moriscos()
    gv.pop("nasrids_surrender")
    assert IMP.morisco_refusal(gv, 3, 5) is None
    assert "guadix" not in _vals(gv, "muslim", "militia")                       # no Nasrid key held: 22.1
    _hold(gv, "nasrid", "granada")
    assert "guadix" in _vals(gv, "muslim", "militia") and A._target_power(gv, 3, "muslim", "militia", "guadix") == "nasrid"


# ── 18.5: WINTER-2, WINTER-8, WINTER-10, WINTER-18 ─────────────────────────

def test_moriscos_stay_in_place_in_the_winter():
    gv = _gv("muslim")
    gv["tm_markers"] += _u("baza", "morisco.reg.1", 2)
    assert not [s for s in WH.options(gv, 3, "muslim")["stacks"] if s["power"] == "morisco"]
    port = OFake(gv)
    WH.apply(port, "muslim", {})
    assert _n(port._gv["tm_markers"], "baza", "morisco") == 2


def test_a_besieging_morisco_goes_to_the_nearest_space_of_theirs():
    gv = _moriscos()
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("ctype") != "morisco.reg.1"] + _u("granada", "morisco.reg.1")
    gv["tm_sieges"] = {"granada": {"besieger": "muslim", "powers": ["morisco"], "turn": 3, "since_impulse": 1}}
    port = OFake(gv)
    rep = WH.apply(port, "muslim", {})
    row, = rep["besiegers"]
    assert row["n"] == 1 and row["to"] == D["spaces"]["guadix"]["name"] and _n(port._gv["tm_markers"], "guadix", "morisco") == 1


def test_the_french_limit_in_barcelona_counts_the_french_alone():
    gv = _gv("france")
    gv["tm_markers"] += _u("barcelona", "france.inf.1", 4, "R") + _u("barcelona", "catalonia.inf.1", 3, "R")
    port = OFake(gv)
    WH.apply(port, "france", {"units": {"barcelona|france": {"france|inf|R": {"stay": 4}}}})
    assert _n(port._gv["tm_markers"], "barcelona", "france") == 4 and _n(port._gv["tm_markers"], "barcelona", "catalonia") == 3
    gv["tm_markers"] += _u("barcelona", "france.inf.1", 1, "R")
    with pytest.raises(WH.Refused):
        WH.apply(OFake(gv), "france", {"units": {"barcelona|france": {"france|inf|R": {"stay": 5}}}})


def test_a_wintering_formation_has_its_cavalry_and_its_second_leader():
    gv = _gv("portugal")
    lds = [{"kind": "leader", "id": i, "space": "toro"} for i in ("alfonso_v", "braganza")]
    two, cav = SP.formation_limit(lds, [])
    assert WH._cap(gv, "toro", "portugal", lds, False) == two and WH._cap(gv, "toro", "portugal", lds, True) == two + cav
    assert two > SP.formation_limit(lds[:1], [])[0] and cav == 1


def test_the_extra_unit_must_be_cavalry():
    """The Great Captain in Atella: his command rating, and one more only if it is cavalry."""
    gran = {"kind": "leader", "id": "gran_capitan", "space": "atella"}
    n = SP.formation_limit([gran], [])[0]
    gv = _hold(_gv(), "castile", "atella")
    gv["naples_dissolved"] = True
    gv["tm_markers"] += [gran] + _u("atella", "castile.inf.4", 2, "R", 4) + _u("atella", "castile.inf.1", n - 8, "R") + _u("atella", "castile.cav.2-1", 1)
    s = next(x for x in WH.options(gv, 3, "spain")["stacks"] if x["ref"] == "atella|castile")
    assert s["stay_horse"] and s["stay"] == n + 1
    port = OFake(gv)
    WH.apply(port, "spain", {})
    assert _n(port._gv["tm_markers"], "atella", "castile") == n + 1


# ── 18.7: WINTER-19 ──────────────────────────────────────────────────────────

def test_squadrons_winter_in_ports_of_their_own_power():
    gv = _gv("portugal")
    for power, other in (("portugal", "beltranejos"), ("france", "catalonia"), ("catalonia", "france")):
        major, _minor = WF.valid_ports(gv, 3, power)
        b = de._TmBoard(type("G", (), {"game_variables": gv})(), 3)
        assert major and {b.controller(s) for s in major} == {power}, (power, other)
    major, _minor = WF.valid_ports(gv, 3, "spain")
    assert {"castile", "aragon"} <= {de._TmBoard(type("G", (), {"game_variables": gv})(), 3).controller(s) for s in major}


# ── 18.5, 18.6: WINTER-14, WINTER-13, WINTER-11 ────────────────────────────

def _brd(gv, turn=3):
    return de._TmBoard(type("G", (), {"game_variables": gv})(), turn)


def test_who_keeps_militia_from_disbanding():
    gv = _gv("france")
    gv["tm_markers"] += _u("bayonne", "france.inf.1", 2, "M") + _u("paris", "france.inf.1", 2, "M") \
        + [{"kind": "leader", "id": "casanove", "space": "bayonne"}]
    assert de._tm_militia_eligible(_brd(gv), "france") == {"bayonne": 2}          # a naval leader leads no formation; Paris is a key
    gv["tm_markers"].append({"kind": "leader", "id": "anjou", "space": "bayonne"})
    assert not de._tm_militia_eligible(_brd(gv), "france")


def test_a_power_whose_keys_are_all_in_unrest_gets_no_militia():
    gv = _gv()
    gv["tm_markers"] += [{"kind": "status", "type": "unrest", "space": s} for s in KEYS["castile"]]
    g = type("G", (), {"game_variables": gv, "current_turn": 3, "players": []})()
    assert "castile" not in de.tm_replacement_options(g)["spain"]
    _hold(gv, "portugal", *KEYS["castile"])
    got = de.tm_replacement_options(g)["spain"]["castile"]
    assert got["kinds"] == ["militia"] and got["spaces"]
    full = got["spaces"][0]
    gv["tm_markers"] += _u(full, "castile.inf.1", 4, "R")
    assert full not in de.tm_replacement_options(g)["spain"]["castile"]["spaces"]


# ── 20.1: WINTER-16, POWERS-A-7, WINTER-17, POWERS-A-6 ─────────────────────

def test_a_caravan_whenever_moriscos_are_left_after_the_surrender():
    gv = _surrendered(_gv("muslim"))
    gv["tm_markers"] += _u("guadix", "morisco.reg.2-1", 1, "M", 1)
    ms = gv["tm_markers"]
    assert W.morisco_effects(gv, 3, lambda n: [1] * n, ms) == {"caravan": True}
    gv.pop("nasrids_surrender")
    assert W.morisco_effects(gv, 3, lambda n: [1] * n, ms) == {}


def test_zahara_returns_to_the_nasrids_after_an_uprising():
    gv = _hold(_gv("muslim"), "nasrid", "zahara")
    gv["tm_markers"].append({"kind": "piece", "type": "moriscos_up", "space": "zahara"})
    W.morisco_effects(gv, 3, lambda n: [6] * n, gv["tm_markers"])
    assert _brd(gv).controller("zahara") == "nasrid" and not any(m.get("type") == "moriscos_up" for m in gv["tm_markers"])


# ── SPRING-15 ────────────────────────────────────────────────────────────────

def test_morisco_regulars_deploy_with_the_nasrids_into_nasrid_homes_only():
    gv = _gv("muslim")
    gv["tm_markers"] += _u("granada", "morisco.reg.1") + _u("granada", "nasrid.inf.1", 1, "R")
    g = type("G", (), {"game_variables": gv, "current_turn": 3, "players": []})()
    ms = gv["tm_markers"]
    assert "morisco|reg|" in {r["cls"] for r in SP._classes_at(g, "nasrid", "granada", ms, {"placed": {}})}
    SP._barred_dest(g, {"morisco|reg|": 1}, "baza")
    with pytest.raises(ValueError, match="20.1"):
        SP._barred_dest(g, {"morisco|reg|": 1}, "seville")
    gv["nasrids_surrender"] = True
    assert "morisco|reg|" not in {r["cls"] for r in SP._classes_at(g, "nasrid", "granada", ms, {"placed": {}})}


# ── the order of the steps, on the database: WINTER-20, 21, 22, 11 ─────────

def test_the_required_events_are_in_the_printed_order():
    t = de.TM_FORCED_CARDS_BY_TURN
    assert [t[n] for n in range(2, 7)] == [
        ["TM-022", "TM-018", "TM-020"], ["TM-027", "TM-026", "TM-030"], ["TM-032", "TM-035", "TM-034", "TM-028"],
        ["TM-038", "TM-025", "TM-040", "TM-033"], ["TM-039", "TM-025", "TM-037"]]


def _game(new_game, admin_api, db, markers=(), **gv):
    gid = new_game("tm")["id"]
    ms = list(markers) + copy.deepcopy(D["initial"])
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": dict({"tm_board": True, "tm_markers": ms}, **gv)})
    return gid, db.get(cm.CastleGame, gid)


ORDER = [{"kind": "control", "space": "melilla", "power": "castile"},
         {"kind": "unit", "space": "melilla", "ctype": "castile.order.1", "v": 1}]
UP = [{"kind": "control", "space": "baza", "power": "nasrid"}, {"kind": "piece", "type": "moriscos_up", "space": "baza"}]


def _logs(db, gid, kind):
    db.flush()
    return [e.action_data for e in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type=kind).order_by(cm.CastleActionLog.id)]


def _finish_home(db, game):
    for _ in range(12):
        it = next((x for x in de.tm_resources_items(game) if not x.get("done") and x["kind"] in ("plague", "disband", "home")), None)
        if it is None:
            return
        if it.get("pending"):
            left, picks = int(it["pending"]["lost"]), {}
            for s, n in it["pending"]["eligible"].items():
                picks[s] = min(left, n)
                left -= picks[s]
            de.tm_resources_assign(db, game, it["key"], {k: v for k, v in picks.items() if v}, None, "t")
        else:
            de.tm_resources_roll(db, game, it["key"], {"plan": {}} if it["kind"] == "home" else {}, None, "t")


def _replace_all(db, game):
    for f in ("muslim", "portugal", "spain", "france"):
        de.tm_replacements_submit(db, game, f, {}, None, "t")


def test_the_orders_roll_first_and_the_uprising_after_the_replacements(new_game, admin_api, db):
    gid, game = _game(new_game, admin_api, db, ORDER + UP)
    for p in game.players:
        p.passed_current_turn = True
    db.flush()
    assert de._tm_winter_start(db, game, None, "t")
    assert game.game_variables[W.ORDERS_DONE] == 1 and W.MORISCOS_DONE not in game.game_variables
    assert de.tm_replacements_too_soon(game, "spain").startswith("First:")
    _finish_home(db, game)
    assert de.tm_replacements_too_soon(game, "spain") is None and W.MORISCOS_DONE not in game.game_variables
    _replace_all(db, game)
    assert game.game_variables[W.MORISCOS_DONE] == 1
    rows = _logs(db, gid, "tm_winter_upkeep")
    assert sum("orders" in r for r in rows) == 1 and sum("morisco" in r for r in rows) == 1
    de._tm_winter_upkeep(db, game, 1, None, "t")                                # the turn's close does neither again
    rows = _logs(db, gid, "tm_winter_upkeep")
    assert sum("orders" in r for r in rows) == 1 and sum("morisco" in r for r in rows) == 1


@pytest.mark.parametrize("placed", [False, True])
def test_a_winter_saved_in_the_old_order_finishes_with_each_step_once(new_game, admin_api, db, placed):
    """Begun before the steps moved: the marks are missing, the dice already rolled or not, the
    replacements perhaps placed. The orders and the uprising are each done once, at the latest
    as the turn closes."""
    rep = {"tm_replacements": {"turn": 1, "picks": {f: {} for f in ("muslim", "portugal", "spain", "france")}, "done": True}}
    gid, game = _game(new_game, admin_api, db, ORDER + UP, tm_winter_started_turn=1, forced_events_applied_turn=1,
                      tm_resources={"turn": 1, "done": {}, "pending": {}, "started": True}, **(rep if placed else {}))
    _finish_home(db, game)
    if not placed:
        _replace_all(db, game)
    de._tm_winter_upkeep(db, game, 1, None, "t")
    rows = _logs(db, gid, "tm_winter_upkeep")
    assert sum("orders" in r for r in rows) == 1 and sum("morisco" in r for r in rows) == 1
    assert game.game_variables["tm_winter_done_turn"] == 1


def test_an_old_winter_waiting_for_an_event_rolls_the_orders_when_it_is_answered(new_game, admin_api, db):
    ev = {"nid": "TM-030", "name": "Treaty of Etaples 1492", "player": "france", "step": "ask"}
    _gid, game = _game(new_game, admin_api, db, ORDER, tm_winter_started_turn=1, forced_events_applied_turn=1, tm_event=ev,
                       tm_resources={"turn": 1, "done": {}, "pending": {}, "started": True, "await_events": True})
    assert not de.tm_winter_resume(db, game) and W.ORDERS_DONE not in game.game_variables
    gv = dict(game.game_variables)
    gv.pop("tm_event")
    de._tm_save_gv(db, game, gv)
    assert de.tm_winter_resume(db, game) and game.game_variables[W.ORDERS_DONE] == 1


def test_replacements_before_the_winter_are_refused_to_a_player(new_game, admin_api, player_api, db):
    gid, _g = _game(new_game, admin_api, db)
    r = player_api("p3")("POST", f"/games/{gid}/tm/replacements", ok=False, json={"faction": "spain", "picks": {}})
    assert r.status_code == 400 and "18.6" in r.text, r.text
    r = admin_api("POST", f"/games/{gid}/tm/replacements", ok=False, json={"faction": "spain", "picks": {}})
    assert r.status_code < 300, r.text                                          # the moderator may


@pytest.mark.parametrize("regency", [True, False])
def test_the_corsair_of_algiers_comes_with_the_replacements(new_game, admin_api, db, regency):
    _gid, game = _game(new_game, admin_api, db, [{"kind": "control", "space": "algiers", "power": "north_africa"}],
                       algiers_regency=regency, tm_winter_started_turn=1)
    gv = dict(game.game_variables)                                              # the Regency's three corsairs are not set aside
    de._tm_save_gv(db, game, dict(gv, tm_markers=[m for m in gv["tm_markers"] if m.get("until") != "algiers"]))
    count = lambda: sum(1 for m in game.game_variables["tm_markers"] if m.get("space") == "algiers"
                        and m.get("ctype") == "north_africa.ns" and m.get("face") == "C")
    before = count()
    _replace_all(db, game)
    assert count() - before == (1 if regency else 0)


def test_the_menu_spends_the_resource_on_a_morisco_militia(new_game, admin_api, player_api, db):
    """POWERS-A-8 through the routes: refused with a card's CP, done with a resource's."""
    base = _moriscos()
    imp = dict(base["tm_impulse"], turn=1)
    gid, _g = _game(new_game, admin_api, db)
    tm_headlines_over(db, gid)

    def put(i):
        db.expire_all()
        game = db.get(cm.CastleGame, gid)
        de._tm_save_gv(db, game, dict(game.game_variables, tm_markers=base["tm_markers"], nasrids_surrender=True, tm_impulse=i))
        db.commit()
    put(imp)
    p1 = player_api("p1")
    body = {"action": "militia", "choice": "guadix"}
    no = p1("POST", f"/games/{gid}/tm/actions", params={"faction": "muslim"}, ok=False, json=body)
    assert no.status_code == 400, no.text
    log = [dict(imp["log"][0], extensions=[{"card": "Gold", "cp": 2}])]
    put(dict(imp, log=log))
    yes = p1("POST", f"/games/{gid}/tm/actions", params={"faction": "muslim"}, ok=False, json=body)
    assert yes.status_code < 300, yes.text
    db.expire_all()
    assert db.get(cm.CastleGame, gid).game_variables["tm_morisco_active"] == {"turn": 1, "n": 1, "cp": 1}


# ── a line of communication from a home space of today (12.1, 22.1) ─────────

def test_castile_traces_a_line_from_its_new_home_spaces():
    gv = _surrendered(_gv())
    only = {"granada", "guadix"}
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("kind") != "control"]
    gv["tm_markers"] += [{"kind": "control", "space": s, "power": "spain" if s in only else "france"} for s in D["spaces"]]
    near = next(n for n in AS.E.neighbours("granada") if n not in only)
    assert AS.has_loc(gv, 3, ["castile", "aragon"], near)

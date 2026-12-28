"""TM Winter 18.5, land units return (castle/games/tm/winter_home.py)."""
import copy

import pytest

from app.castle import deck_engine as de
from app.castle.games.tm import winter_home as WH
from tests.test_rules_tm_engagement import _board
from tests.test_rules_tm_ocean_piracy import OFake

D = de._tm_board_def()
R = "castile|inf|R"


def _gv(*extra, **units):
    gv = _board(**units)
    gv["tm_markers"] = list(extra) + gv["tm_markers"]     # the first control marker on a space counts
    return gv


def _at(port, sid, power="castile"):
    return sum(int(m.get("v") or 1) for m in port._gv["tm_markers"] if m.get("kind") == "unit"
               and m.get("space") == sid and (D["catalog"].get(m.get("ctype")) or {}).get("power") == power)


def _stack(gv, ref, player="spain"):
    return next(s for s in WH.options(gv, 1, player)["stacks"] if s["ref"] == ref)


def test_a_strategic_space_keeps_one_the_rest_to_the_nearest_fortified_space():
    gv = _gv(castile=[("calatrava", 3, None)])
    s = _stack(gv, "calatrava|castile")
    assert s["status"] == "must" and s["stay"] == 1 and s["nearest"] == ["cordoba"]
    port = OFake(gv)
    with pytest.raises(WH.Refused):                                   # one unit only may remain
        WH.apply(port, "spain", {"units": {"calatrava|castile": {R: {"stay": 2, "cordoba": 1}}}})
    rep = WH.apply(port, "spain", {"units": {"calatrava|castile": {R: {"stay": 1, "cordoba": 2}}}})
    assert _at(port, "calatrava") == 1 and _at(port, "cordoba") == 2 and not rep["attrition"]


def test_four_at_most_in_a_fortified_space_the_excess_to_a_home_key():
    gv = _gv(castile=[("cartagena", 6, None)])
    s = _stack(gv, "cartagena|castile")
    assert s["status"] == "may" and s["stay"] == 4 and "seville" in s["home"]
    port = OFake(gv)
    with pytest.raises(WH.Refused):
        WH.apply(port, "spain", {"units": {"cartagena|castile": {R: {"stay": 5, "seville": 1}}}})
    with pytest.raises(WH.Refused):                                   # not to another fortified space
        WH.apply(port, "spain", {"units": {"cartagena|castile": {R: {"stay": 4, "cordoba": 2}}}})
    WH.apply(port, "spain", {"units": {"cartagena|castile": {R: {"stay": 4, "seville": 2}}}})
    assert _at(port, "cartagena") == 4 and _at(port, "seville") == 2


def test_the_nearest_space_holds_four_with_the_newcomers():
    gv = _gv(castile=[("calatrava", 3, None), ("cordoba", 3, None)])
    port = OFake(gv)
    with pytest.raises(WH.Refused):
        WH.apply(port, "spain", {"units": {"calatrava|castile": {R: {"cordoba": 3}}}})
    # by default: one stays, one fits in Cordoba, the last to a home key
    rep = WH.apply(OFake(gv), "spain", {})
    assert sum(m["n"] for m in rep["moves"]) == 2


def test_attrition_halves_a_stack_that_ends_in_unrest():
    unrest = {"kind": "status", "type": "unrest", "space": "cordoba"}
    gv = _gv(unrest, castile=[("calatrava", 3, None)])
    assert _stack(gv, "calatrava|castile")["safe"]["cordoba"] is False
    port = OFake(gv)
    rep = WH.apply(port, "spain", {"units": {"calatrava|castile": {R: {"stay": 1, "cordoba": 2}}}})
    a, = rep["attrition"]
    assert (a["n"], a["lost"]) == (2, 1)                                  # half of 2, rounded up
    assert _at(port, "cordoba") == 1


def test_the_canary_islands_keep_their_units():
    sid = next(s for s, sp in D["spaces"].items() if sp.get("zone") == "Canarias" and sp.get("home") == "guanche")
    gv = _gv(castile=[(sid, 5, None)])
    s = _stack(gv, f"{sid}|castile")
    assert s["status"] == "may" and s["stay"] >= 5
    port = OFake(gv)
    WH.apply(port, "spain", {})
    assert _at(port, sid) == 5


def test_a_leader_left_alone_goes_with_his_units_or_home():
    gv = _gv(castile=[("calatrava", 2, None)])
    gv["tm_markers"].append({"kind": "leader", "id": "isabella", "space": "calatrava"})
    plan = {"units": {"calatrava|castile": {R: {"cordoba": 2}}}}
    with pytest.raises(WH.Refused):
        WH.apply(OFake(gv), "spain", dict(plan, leaders={"isabella": "stay"}))
    with pytest.raises(WH.Refused):
        WH.apply(OFake(gv), "spain", dict(plan, leaders={"isabella": "granada"}))
    port = OFake(gv)
    rep = WH.apply(port, "spain", plan)                                  # by default, with them
    assert next(m for m in port._gv["tm_markers"] if m.get("id") == "isabella")["space"] == "cordoba"
    assert rep["leaders"][0]["to"]
    port = OFake(gv)
    WH.apply(port, "spain", dict(plan, leaders={"isabella": "seville"}))
    assert next(m for m in port._gv["tm_markers"] if m.get("id") == "isabella")["space"] == "seville"


def test_no_controlled_home_key_the_excess_is_eliminated():
    keys = [s for s, sp in D["spaces"].items() if sp.get("type") == "key" and "castile" in (sp.get("home"), sp.get("home2"))]
    lost = [{"kind": "control", "space": k, "power": "portugal"} for k in keys]
    gv = _gv(*lost, castile=[("cartagena", 6, None)])
    s = _stack(gv, "cartagena|castile")
    assert s["home"] == []
    port = OFake(gv)
    rep = WH.apply(port, "spain", {})
    assert _at(port, "cartagena") == 4 and rep["eliminated"][0]["n"] == 2


def test_units_in_a_home_key_never_move():
    gv = _gv(castile=[("seville", 7, None)])
    assert not any(s["space"] == "seville" for s in WH.options(gv, 1, "spain")["stacks"])


def test_portuguese_units_in_a_beltranejos_key_one_formation():
    gv = _gv(portugal=[("plasencia", 6, None)])
    assert _stack(gv, "plasencia|portugal", "portugal")["stay"] == 4        # no leader: four
    gv["tm_markers"].append({"kind": "leader", "id": "alfonso_v", "space": "plasencia"})
    assert _stack(gv, "plasencia|portugal", "portugal")["stay"] >= 6
    gv["peace_alcacovas"] = True                                          # no more allies
    assert _stack(gv, "plasencia|portugal", "portugal")["status"] == "must"


def test_winter_home_on_the_database(new_game, admin_api, db):
    from app.castle import models as cm
    g = new_game("tm")
    gid = g["id"]
    ms = copy.deepcopy(D["initial"])
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": ms, "tm_board": True}})
    game = db.query(cm.CastleGame).get(gid)
    rep = de.tm_winter_home(db, game, "france", {}, 1, "t")              # the defaults
    db.commit()
    assert not rep["eliminated"]
    ms = admin_api("GET", f"/games/{gid}").json()["game_variables"]["tm_markers"]
    paris = sum(int(m.get("v") or 1) for m in ms if m.get("kind") == "unit" and m.get("space") == "paris")
    before = sum(int(m.get("v") or 1) for m in D["initial"] if m.get("kind") == "unit" and m.get("space") == "paris")
    assert paris == before                         # Paris is a French home key (the ruling of 17 Dec 2026): they stay
    logs = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_winter_home").order_by(cm.CastleActionLog.id).all()
    assert logs and logs[-1].action_data["faction"] == "france"


def test_leaders_taken_by_no_player_go_to_the_turn_track():
    # 14.1 step 9 (Independents) and, by the owner's ruling of 4 Dec 2026, an inactive minor
    from app.castle.games.tm import engagement as E
    gv = _gv()
    gv["tm_markers"].append({"kind": "leader", "id": "isabella", "space": "calatrava"})
    g2 = E.capture(gv, ["isabella"], None)
    assert next(m for m in g2["tm_markers"] if m.get("id") == "isabella")["space"] == "turn_track"
    assert not (g2.get("tm_vp") or {}).get("store")
    g3 = E.capture(gv, ["isabella"], "portugal")
    assert next(m for m in g3["tm_markers"] if m.get("id") == "isabella")["space"] == "dungeon.portugal"


def test_the_nearest_space_counts_the_sea():
    # the owner's ruling of 4 Dec 2026: the sea counts, each Sea Zone traversed one step (as in 9.2)
    assert WH._dist("messina")["naples"] == 1                # port, Tyrrhenian Sea, port
    assert WH.nearest("messina", {"gerona", "naples"}) == (1, ["naples"])
    assert WH.nearest("calatrava", {"cordoba", "seville"})[1] == ["cordoba"]     # by land as before


def test_the_two_faced_morisco_counters_are_militia():
    # the owner's ruling of 4 Dec 2026 (reading (a)): the two single-faced value-1 counters
    # are the only Morisco regulars; the four counters of 2 and 1 are militia
    from app.castle.games.tm import spring as SP
    assert de._tm_face({"ctype": "morisco.reg.2-1", "v": 2}) == "M"
    assert SP._cls({"ctype": "morisco.reg.2-1", "v": 1}) == "morisco|inf|M"
    assert SP._cls({"ctype": "morisco.reg.1", "v": 1}) == "morisco|reg|"


def test_a_strategic_space_keeps_one_unit_of_the_player_not_one_per_power():
    """The audit of 16 Dec 2026: Castilian and Aragonese units in one strategic space each
    kept one by default, and the server then refused its own plan ("One land unit may
    remain in Cagliari")."""
    gv = _gv(castile=[("cagliari", 2, None)])
    gv["tm_markers"] += [{"kind": "unit", "space": "cagliari", "ctype": "aragon.inf.1", "v": 1, "face": "R"}
                         for _ in range(2)]
    sts = [s for s in WH.options(gv, 1, "spain")["stacks"] if s["space"] == "cagliari"]
    assert len(sts) == 2 and all(s["status"] == "must" and s["stay"] == 1 for s in sts), sts
    assert sum(sum(r.get("stay", 0) for r in s["default"].values()) for s in sts) == 1
    port = OFake(gv)
    WH.apply(port, "spain", {})                                       # the defaults are legal
    assert _at(port, "cagliari") + _at(port, "cagliari", "aragon") == 1


def test_the_default_plan_counts_the_units_that_never_move_in_a_fortified_space():
    """The audit of 16 Dec 2026: French units wintering in Barcelona (exception 4) kept
    the whole limit by default beside the Catalans of their home key, and the server
    refused its own plan ("Barcelona would hold 11 land units: at most 7"). Since the audit
    of December 2026 the one formation is the French alone ("French units ... may not exceed
    one valid formation"), the Catalans in their own key not counted."""
    gv = _gv()
    gv["tm_markers"] += [{"kind": "unit", "space": "barcelona", "ctype": ct, "v": 1, "face": "R"}
                         for ct in ["france.inf.1"] * 4 + ["catalonia.inf.1"] * 3]
    s = _stack(gv, "barcelona|france", "france")
    assert s["status"] == "may" and s["stay"] == 4
    assert sum(r.get("stay", 0) for r in s["default"].values()) == 4
    port = OFake(gv)
    WH.apply(port, "france", {})                                      # the defaults are legal
    assert _at(port, "barcelona", "france") == 4 and _at(port, "barcelona", "catalonia") == 3


def test_a_default_the_server_would_refuse_falls_back_to_the_home_keys_then_to_whole_stacks(monkeypatch):
    """The audit of 16 Dec 2026: a default that splits counters the pool cannot make, or
    fills a space beyond its limit, was refused by the server itself; the default is
    now checked as it would be carried out, and simpler ones are tried."""
    gv = _gv(castile=[("calatrava", 3, None)])
    tried = []

    def dry(gv_, turn, player, opt):
        s = next(x for x in opt["stacks"] if x["ref"] == "calatrava|castile")
        tried.append(s["default"][R])
        return "refused"
    monkeypatch.setattr(WH, "_dry_run", dry)
    s = _stack(gv, "calatrava|castile")
    near, home = tried                                                  # the last, unchecked: whole stacks
    whole = s["default"][R]
    assert near == {"stay": 1, "cordoba": 2}
    assert home.get("stay") == 1 and "cordoba" not in home              # straight to a home key
    assert "stay" not in whole and sum(whole.values()) == 3 and len(whole) == 1   # nothing split


def test_attrition_losses_taken_where_the_counters_can_show_them():
    """17.1: the audit of 16 Dec 2026 lost 3 of 4 Nasrid regulars on the way to Almería with
    every 1-counter on the map: the one left could not be shown at the start; it joins the
    1 already in Almería as a 2."""
    from app.castle.games.tm import winter_home as WH
    from app.castle import deck_engine as de
    cat = de._tm_board_def()["catalog"]
    ms = [{"kind": "unit", "space": "albox", "ctype": "nasrid.inf.4", "v": 4, "face": "R"},
          {"kind": "unit", "space": "almeria", "ctype": "nasrid.inf.1", "v": 1, "face": "R"}]
    ms += [{"kind": "unit", "space": s, "ctype": "nasrid.inf.1", "v": 1, "face": "R"}
           for s in ("guadix", "malaga", "zahara", "setenil", "alhama")]
    ms += [{"kind": "unit", "space": "granada", "ctype": "nasrid.inf.2", "v": 2, "face": "R"}]
    out = WH._lose_and_move(ms, "albox", "nasrid|inf|R", 4, 3, "almeria")
    regs = lambda sid: sum(int(m["v"]) for m in out if m.get("space") == sid and m.get("ctype", "").startswith("nasrid.inf"))
    assert regs("albox") == 0 and regs("almeria") == 2
    for ct in ("nasrid.inf.1", "nasrid.inf.2", "nasrid.inf.4"):
        assert sum(1 for m in out if m.get("ctype") == ct) <= cat[ct]["count"]


def test_no_home_key_and_the_nearest_space_full_the_rest_is_eliminated():
    """The audit of 17 Dec 2026: Beltranejos in Atienza, Villena full and no home key of theirs;
    the default plan said eliminated and the server refused it, so the Winter stuck."""
    keys = [s for s, sp in D["spaces"].items() if sp.get("type") == "key" and "castile" in (sp.get("home"), sp.get("home2"))]
    lost = [{"kind": "control", "space": k, "power": "portugal"} for k in keys]
    gv = _gv(*lost, castile=[("cartagena", 6, None)])
    assert _stack(gv, "cartagena|castile")["home"] == []
    # a stack in an unfortified space whose nearest fortified space is Cartagena (already over four)
    from app.castle.games.tm import engagement as E
    out = next(y for y in E.neighbours("cartagena") if (D["spaces"].get(y) or {}).get("type") == "simple")
    gv["tm_markers"].append({"kind": "unit", "space": out, "ctype": "castile.inf.2", "v": 2, "face": "R"})
    gv["tm_markers"].append({"kind": "control", "space": out, "power": "castile"})
    s = next(x for x in WH.options(gv, 1, "spain")["stacks"] if x["space"] == out)
    assert not s["home"]
    port = OFake(gv)
    rep = WH.apply(port, "spain", {})
    assert any(e["from"] == s["space_name"] for e in rep["eliminated"]) or _at(port, out) == 0


def test_attrition_change_that_no_counter_can_show_costs_one_more_unit():
    """5.3: the audit of 17 Dec 2026 (seed 6049) stuck the Winter on "Nasrids regulars: the pool
    has no counters to make 1 at Almería". With every 1-counter on the map and nothing to break,
    the power loses additional units until the counters can show what is left."""
    from app.castle.games.tm import winter_home as WH
    from app.castle import deck_engine as de
    cat = de._tm_board_def()["catalog"]
    n1 = cat["nasrid.inf.1"]["count"]
    others = ["guadix", "malaga", "zahara", "setenil", "alhama", "ronda", "loja", "baza", "antequera", "marbella"]
    ms = [{"kind": "unit", "space": "albox", "ctype": "nasrid.inf.2", "v": 2, "face": "R"},
          {"kind": "unit", "space": "almeria", "ctype": "nasrid.inf.2", "v": 2, "face": "R"}]
    ms += [{"kind": "unit", "space": others[i % len(others)], "ctype": "nasrid.inf.1", "v": 1, "face": "R"}
           for i in range(n1)]
    out = WH._lose_and_move(ms, "albox", "nasrid|inf|R", 2, 1, "almeria")
    regs = lambda sid: sum(int(m["v"]) for m in out if m.get("space") == sid and m.get("ctype", "").startswith("nasrid.inf"))
    assert regs("albox") == 0
    assert regs("almeria") == 2  # 1 more lost: 3 cannot be shown without a 1
    for ct in ("nasrid.inf.1", "nasrid.inf.2", "nasrid.inf.4"):
        assert sum(1 for m in out if m.get("ctype") == ct) <= cat[ct]["count"]

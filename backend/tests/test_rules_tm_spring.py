"""TM Spring (10): Naval Escort and Troop Deployment, the rules alone, through
a port kept in memory (castle/games/tm/spring.py). The port records every
effect, in order: the journal and the VP worked out on each save depend on it."""
import copy

import pytest

from app.castle import deck_engine as de
from app.castle.deck_engine import _tm_board_def
from app.castle.games.tm import spring as R


class FakePort:
    game_type = "tm"

    def __init__(self, turn=2, wp=None, can_draw=True, extra=()):
        ms = copy.deepcopy(_tm_board_def()["initial"]) + [dict(m) for m in extra]
        self._gv = {"tm_board": True, "tm_markers": ms}
        self.current_turn = turn
        self.wp = dict(wp or {})              # faction -> War Preparations card id
        self.can_draw = can_draw
        self.effects = []

    @property
    def game_variables(self):
        return self._gv

    def save_gv(self, gv):
        self._gv = gv
        self.effects.append(("save",))

    def log(self, uid, uname, action_type, data, card_instance_id=None):
        self.effects.append(("log", action_type, data, card_instance_id))

    def has_player(self, f):
        return f in R.ORDER

    def war_prep_card(self, f):
        return self.wp.get(f)

    def play_out(self, cid):
        self.wp = {f: c for f, c in self.wp.items() if c != cid}
        self.effects.append(("play_out", cid))

    def draw_main(self, f, uid, uname):
        self.effects.append(("draw", f))
        if not self.can_draw:
            raise ValueError("The deck is empty")
        return True

    def logs(self):
        return [e[1] for e in self.effects if e[0] == "log"]


def explored(*pairs):
    return [{"kind": "control", "space": oz, "power": pw, "shape": "hex"} for pw, oz in pairs]


def test_without_explored_oceans_the_escort_is_passed_over():
    p = FakePort()
    R.start(p)
    st = R.state(p)
    assert st["stage"] == "troops" and p.logs()[:2] == ["tm_spring_started", "tm_spring_troops"]
    # the journal says why the Naval Escort Segment had nothing to do (Turn 1 of 1470)
    troops = next(e[2] for e in p.effects if e[0] == "log" and e[1] == "tm_spring_troops")
    assert troops["naval_skipped"] == "no power has explored an Ocean Zone yet"


def test_a_squadron_goes_out_to_an_explored_ocean_in_impulse_order():
    p = FakePort(extra=explored(("portugal", "ocean_1")))
    R.start(p)
    st = R.state(p)
    assert st["stage"] == "naval" and R._current(st) == "portugal"   # the Muslim has nothing to escort
    with pytest.raises(ValueError, match="Not your Naval Escort"):
        R.naval_move(p, "spain", None, None)
    o = R.naval_options(p, "portugal")
    assert o["oceans"] == ["ocean_1"] and o["out"]
    with pytest.raises(ValueError, match="explored"):
        R.naval_move(p, "portugal", o["out"][0], "ocean_2")
    before = sum(int(m.get("v") or 1) for m in p.game_variables["tm_markers"]
                 if R._is_squadron(m) and m.get("space") == o["out"][0] and R._upower(m) == "portugal")
    p.effects.clear()
    R.naval_move(p, "portugal", o["out"][0], "ocean_1")
    assert [e[0] if e[0] != "log" else e[1] for e in p.effects][:2] == ["save", "tm_naval_escort"]
    ms = p.game_variables["tm_markers"]
    at_sea = [m for m in ms if R._is_squadron(m) and m.get("space") == "ocean_1"]
    assert len(at_sea) == 1 and int(at_sea[0].get("v") or 1) == 1          # one squadron, split off if need be
    left = sum(int(m.get("v") or 1) for m in ms
               if R._is_squadron(m) and m.get("space") == o["out"][0] and R._upower(m) == "portugal")
    assert left == before - 1
    assert R.state(p)["stage"] == "troops"
    troops = next(e[2] for e in p.effects if e[0] == "log" and e[1] == "tm_spring_troops")
    assert "naval_skipped" not in troops                                  # Portugal could and did escort


def test_war_preparations_regular_card_out_then_a_card_drawn():
    p = FakePort(wp={"muslim": 97})
    R.start(p)
    keys = dict(R._regular_keys(p, "muslim"))
    key = next(iter(keys))
    p.effects.clear()
    R.play_war_preparations(p, "muslim", "north_africa", key, uid=5, uname="x")
    assert [e[0] if e[0] != "log" else e[1] for e in p.effects] == ["save", "play_out", "draw", "tm_war_preparations"]
    line = p.effects[-1]
    assert line[2]["drew"] is True and line[3] == 97 and R.state(p)["wp_power"] == "north_africa"
    with pytest.raises(ValueError, match="already in play"):
        R.play_war_preparations(p, "muslim", "nasrid", key)


def test_war_preparations_with_no_card_left_to_draw():
    p = FakePort(wp={"muslim": 97}, can_draw=False)
    R.start(p)
    key = next(iter(dict(R._regular_keys(p, "muslim"))))
    R.play_war_preparations(p, "muslim", "north_africa", key)
    assert p.effects[-1][2]["drew"] is False
    q = FakePort()
    R.start(q)
    with pytest.raises(ValueError, match="do not hold War Preparations"):
        R.play_war_preparations(q, "muslim", "north_africa", key)


def test_every_power_answers_and_a_skip_is_logged():
    p = FakePort()
    R.start(p)
    cur = R._current(R.state(p))
    todo = [x for x in R.deploy_powers(p, cur) if R.home_keys_with_troops(p, x)]
    with pytest.raises(ValueError, match="one answer for each"):
        R.deploy_all(p, cur, [])
    R.deploy_all(p, cur, [{"power": x, "skip": True} for x in todo])
    assert [e[2].get("skip") for e in p.effects if e[0] == "log" and e[1] == "tm_spring_deploy"] == [True] * len(todo)
    assert R._current(R.state(p)) != cur


def test_a_deployment_moves_its_units_and_leaders_together():
    p = FakePort()
    R.start(p)
    cur = R._current(R.state(p))
    power = next(x for x in R.deploy_powers(p, cur) if R.home_keys_with_troops(p, x))
    ms = R._ms(p)
    origin, dest, cls = None, None, None
    for k in R.home_keys_with_troops(p, power):
        ds = R.destinations(p, power, k, 1)
        cs = [c for c in R._classes_at(p, power, k, ms, R.state(p)) if not c["needs_multi"] and 1 in c["options"]]
        if ds and cs:
            origin, dest, cls = k, sorted(ds)[0], cs[0]["cls"]
            break
    assert origin, "no deployment possible on the opening map"
    plans = [{"power": x, "skip": True} for x in R.deploy_powers(p, cur)
             if x != power and R.home_keys_with_troops(p, x)]
    plans.append({"power": power, "origin": origin, "dest": dest, "units": {cls: 1}, "leaders": []})
    count = lambda sp: sum(int(m.get("v") or 1) for m in p.game_variables["tm_markers"]
                           if m.get("kind") == "unit" and m.get("space") == sp and R._cls(m) == cls)
    here, there = count(origin), count(dest)
    R.deploy_all(p, cur, plans)
    assert count(origin) == here - 1 and count(dest) == there + 1
    line = next(e for e in p.effects if e[0] == "log" and e[1] == "tm_spring_deploy" and not e[2].get("skip"))
    assert line[2]["units"] == 1 and line[2]["leaders"] == []


def test_the_moderator_closes_the_spring():
    p = FakePort()
    R.start(p)
    R.skip_all(p)
    assert R.state(p)["stage"] == "done" and not R.active(p)
    assert p.effects[-1][1] == "tm_spring_done" and p.effects[-1][2]["by_hand"] is True


def test_a_naval_leader_never_goes_with_a_spring_deployment():
    # 10: "Only land units and army leaders ... may use the Spring deployment": the Lion
    # of the Seas stays in Lisbon when Portugal's army deploys (a player, 18 Dec 2026)
    p = FakePort()
    ms = R._ms(p)
    assert any(m.get("kind") == "leader" and m.get("id") == "a_leon" and m.get("space") == "lisbon" for m in ms)
    assert "a_leon" not in R._leaders_at(p, "portugal", "lisbon", ms, {})
    assert "joao_ii" in R._leaders_at(p, "portugal", "lisbon", ms, {})
    R.start(p)
    while R._current(R.state(p)) != "portugal":
        cur = R._current(R.state(p))
        R.deploy_all(p, cur, [{"power": x, "skip": True} for x in R.deploy_powers(p, cur)
                              if not R.state(p)["done"].get(f"troops:{x}")])
    view = R.view(p, "portugal") if hasattr(R, "view") else None
    if view:
        keys = [k for row in view.get("troops") or [] for k in row["keys"] if k["id"] == "lisbon"]
        assert keys and all(l["id"] != "a_leon" for l in keys[0]["leaders"])
    cls = next(c for c in R._classes_at(p, "portugal", "lisbon", R._ms(p), R.state(p)) if 1 in c["options"])["cls"]
    dest = sorted(R.destinations(p, "portugal", "lisbon", 1))[0]
    plans = [{"power": x, "skip": True} for x in R.deploy_powers(p, "portugal") if x != "portugal"]
    plans.append({"power": "portugal", "origin": "lisbon", "dest": dest, "units": {cls: 1}, "leaders": ["joao_ii", "a_leon"]})
    with pytest.raises(ValueError, match="may not go with this deployment"):       # said, not left behind in silence
        R.deploy_all(p, "portugal", plans)
    plans[-1]["leaders"].remove("a_leon")
    R.deploy_all(p, "portugal", plans)
    where = {m["id"]: m["space"] for m in p.game_variables["tm_markers"] if m.get("kind") == "leader"}
    assert where["joao_ii"] == dest and where["a_leon"] == "lisbon"


# ── the audit of 24 December 2026: who may leave, and what closes a Sea Zone (10) ──

def _u(space, ctype, v=1, face=None):
    m = {"kind": "unit", "space": space, "ctype": ctype, "v": v}
    return dict(m, face=face) if face else m


def _board(*extra, turn=2, drop=lambda m: False, control=(), **gv):
    p = FakePort(turn=turn)
    p._gv["tm_markers"] = [m for m in p._gv["tm_markers"] if not drop(m)] + [dict(m) for m in extra]
    p._gv.update(gv)
    for sid, pw in dict(control).items():
        de._tm_set_control(p._gv["tm_markers"], _tm_board_def(), sid, pw)
    return p


def _turn_of(p, player):
    """The Troop Deployment, with everyone before player passing."""
    R.start(p)
    while R._current(R.state(p)) != player or R.state(p)["stage"] != "troops":
        cur, st = R._current(R.state(p)), R.state(p)
        if st["stage"] == "naval":
            R.naval_move(p, cur, None, None)
        else:
            R.deploy_all(p, cur, [{"power": x, "skip": True} for x in R.deploy_powers(p, cur)])
    p.effects.clear()


def _plans(p, player, **plan):
    return [plan if x == plan["power"] else {"power": x, "skip": True} for x in R.deploy_powers(p, player)]


ships = lambda m: m.get("kind") == "unit" and (_tm_board_def()["catalog"].get(m.get("ctype")) or {}).get("unit") == "ns"
at = lambda *sids: lambda m: m.get("space") in sids and m.get("kind") in ("unit", "leader")


def test_siege_artillery_deploys_only_with_infantry():
    """5.3: "If a formation has fewer infantry than artillery, the excess artillery cannot be moved" (SPRING-7)."""
    p = _board(_u("marseille", "france.art.2-1"), _u("marseille", "france.art.2-1"), _u("marseille", "france.inf.1", face="R"),
               _u("marseille", "france.cav.2-1"), drop=lambda m: at("marseille", "avignon")(m) or m.get("ctype") == "france.art.2-1",
               control={"avignon": "france"})
    _turn_of(p, "france")
    dest = next(iter(R.destinations(p, "france", "marseille", 1)))
    send = lambda units: R.deploy_all(p, "france", _plans(p, "france", power="france", origin="marseille", dest=dest, units=units, leaders=[]))
    with pytest.raises(ValueError, match="only with infantry.*2 too many"):
        send({"france|art|": 2})
    with pytest.raises(ValueError, match="1 too many"):
        send({"france|art|": 2, "france|cav|": 1, "france|inf|R": 1})
    with pytest.raises(ValueError, match="only with infantry"):
        R.event_move(p, "france", "marseille", {"france|art|": 1, "france|cav|": 1}, [], dest, passes=1)
    send({"france|art|": 1, "france|inf|R": 1})
    assert sum(1 for m in R._ms(p) if m.get("space") == dest and m.get("ctype") == "france.art.2-1" and m["v"] == 1) == 1


def test_siege_artillery_counts_among_the_five_units_by_sea():
    """10: "No more than five land units (plus army leaders) may cross a Sea Zone"; siege artillery
    is one of the "three types of land units" (5.3; SPRING-8)."""
    p = _board(_u("zaragoza", "aragon.inf.4", 4, "R"), _u("zaragoza", "aragon.art.2-1", 2),
               {"kind": "leader", "id": "john_ii", "space": "zaragoza"},
               drop=lambda m: ships(m) or at("zaragoza", "cagliari")(m) or m.get("ctype") == "aragon.art.2-1" or m.get("id") == "john_ii")
    _turn_of(p, "spain")
    assert R.destinations(p, "aragon", "zaragoza", 5).get("cagliari") == "sea"
    plan = lambda inf, art: _plans(p, "spain", power="aragon", origin="zaragoza", dest="cagliari", leaders=["john_ii"],
                                   units={"aragon|inf|R": inf, "aragon|art|": art})
    with pytest.raises(ValueError, match="cannot be reached"):
        R.deploy_all(p, "spain", plan(4, 2))
    R.deploy_all(p, "spain", plan(3, 2))
    assert any(e[0] == "log" and e[2].get("by_sea") for e in p.effects)


def test_corsairs_neither_close_a_sea_zone_nor_go_as_an_escort():
    """5.4: "There are two types of naval unit: naval squadrons and corsairs"; 10 names the squadrons (SPRING-10)."""
    corsair, squadron = _u("tangier", "north_africa.ns", face="C"), _u("tangier", "north_africa.ns", face="S")
    far = lambda *x: R.destinations(_board(*x, drop=ships), "portugal", "lisbon", 1)
    assert "ceuta" in far() and far(corsair) == far() and "ceuta" not in far(squadron)
    # nor do they lift a block: Portugal's squadron (at peace with the Muslim) closes the Gulf of Cadiz to who has none there
    lifts = lambda *x: R.destinations(_board(_u("lisbon", "portugal.ns", face="S"), *x, drop=ships, control={"tangier": "north_africa", "sale": "north_africa"}),
                                      "north_africa", "tangier", 1)
    assert "sale" not in {k for k, how in lifts(corsair).items() if how == "sea"}
    seen = explored(("north_africa", "ocean_1"))
    assert R.naval_options(_board(corsair, *seen, drop=ships), "muslim")["out"] == []
    p = _board(corsair, squadron, *seen, drop=ships)
    R.start(p)
    R.naval_move(p, "muslim", "tangier", "ocean_1")          # the squadron, not the first counter of the port
    assert [m["face"] for m in R._ms(p) if m.get("space") == "ocean_1" and ships(m)] == ["S"]
    assert [m["face"] for m in R._ms(p) if m.get("space") == "tangier" and ships(m)] == ["C"]


def test_troops_under_siege_do_not_deploy():
    """15: "The land units under siege may not move ... until the siege is broken" (SPRING-11)."""
    p = _board()
    assert "zaragoza" in R.home_keys_with_troops(p, "aragon")
    p._gv["tm_sieges"] = {"zaragoza": {"besieger": "france", "powers": ["france"], "defender": "aragon", "turn": 2}}
    assert "zaragoza" not in R.home_keys_with_troops(p, "aragon")
    assert all(f["origin"] != "zaragoza" for f in R.event_formations(p, ["aragon"]))


def test_the_fleets_of_catalonia_and_the_beltranejos_close_a_sea_zone():
    """3.2, 9.4: at war with Castile and Aragon for good, they block as any other major power (SPRING-14)."""
    by_sea = lambda *x: {k for k, how in R.destinations(_board(*x, drop=ships), "aragon", "zaragoza", 1).items() if how == "sea"}
    ours, cat = _u("valencia", "spain.ns", face="S"), _u("barcelona", "catalonia.ns", face="S")
    free = by_sea(ours)
    assert "gerona" in free and "gerona" not in by_sea(ours, cat)
    ev = lambda *x: R.event_destinations(_board(*x, drop=ships), "aragon", "zaragoza", 1)
    assert "gerona" in ev(ours) and "gerona" not in ev(ours, cat)


def test_the_muslim_crosses_to_gibraltar_only_northwards_and_while_he_holds_it():
    """2.4, 20.1: "in those south to north directions only, are treated as normal connections for
    all purposes (movements, interceptions, Spring Deployment, etc.)" (SPRING-9)."""
    closed = [_u(s, "spain.ns", face="S") for s in ("palos", "cartagena")]      # no way by sea
    go = lambda power, origin, gib: R.destinations(_board(*closed, drop=lambda m: ships(m) or at("gibraltar")(m), control={
        "gibraltar": gib, "tangier": "north_africa", "ceuta": "north_africa"},
        diplomacy={}, tm_relations={}, muley_hacen_zahara=True), power, origin, 1, warprep=False)       # no truce (20.1)
    assert go("north_africa", "fez", "nasrid").get("gibraltar") == "land"
    assert go("north_africa", "fez", "castile").get("gibraltar") is None
    assert go("nasrid", "granada", "nasrid").get("tangier") != "land"            # not southwards


def test_seville_is_an_origin_by_sea_only_with_jerez():
    """2.4: "a port of that maritime zone as long as you also control Jerez" (SPRING-12)."""
    held = {s: "nasrid" for s in ("jerez", "palos", "denia", "cartagena")}
    go = lambda f, **c: f(_board(drop=lambda m: ships(m) or at("gibraltar", "jerez", "palos", "denia", "cartagena")(m),
                                 control=dict(held, gibraltar="castile", seville="castile", **c)), "castile", "seville", 1)
    for f in (R.destinations, R.event_destinations):
        assert "gibraltar" not in go(f) and "gibraltar" in go(f, **{"jerez": "castile"})
    # an enemy squadron there, cut off, closes nothing either way (SPRING-A1), as in the Scenario Book, p. 13
    p = _board(_u("seville", "spain.ns", face="S"), drop=lambda m: ships(m), turn=1, control={"jerez": "beltranejos"})
    assert "asilah" in R.destinations(p, "portugal", "lisbon", 1) and "asilah" in R.event_destinations(p, "portugal", "lisbon", 1)


# ── 13.1 in the Spring: "in either the Spring or Action Phases" (SPRING-13) ──

PLAGUE = {"kind": "status", "type": "plague", "space": "lisbon"}


class DicePort(FakePort):
    dice = ()

    def die(self, why):
        self.dice, d = self.dice[1:], self.dice[0]
        return d


def _plagued(dice, *units, leader=True):
    p = DicePort(extra=[PLAGUE])
    p._gv["tm_markers"] = [m for m in p._gv["tm_markers"] if not at("lisbon", "coimbra")(m) and m.get("id") != "joao_ii"] + list(units) \
        + ([{"kind": "leader", "id": "joao_ii", "space": "lisbon"}] if leader else [])
    _turn_of(p, "portugal")
    p.dice = tuple(dice)
    return p


def _held(p, sid):
    out = {}
    for m in R._ms(p):
        if m.get("space") == sid and m.get("kind") == "unit" and not ships(m):
            out[R._cls(m)] = out.get(R._cls(m), 0) + m["v"]
        elif m.get("space") == sid and m.get("kind") == "leader" and m["id"] == "joao_ii":
            out["leader"] = 1
    return out


def _go(p, units, dest="coimbra"):
    return R.deploy_all(p, "portugal", _plans(p, "portugal", power="portugal", origin="lisbon", dest=dest, units=units, leaders=["joao_ii"]))


INF, CAV = "portugal|inf|R", "portugal|cav|"


def test_whoever_deploys_out_of_the_plague_rolls():
    p = _plagued([1, 6, 4, 5], _u("lisbon", "portugal.inf.4", 4, "R"))
    _go(p, {INF: 3})                                    # one kind of unit: nothing to choose
    assert not p.dice and _held(p, "coimbra") == {INF: 2, "leader": 1} and _held(p, "lisbon") == {INF: 1}
    assert p.logs()[:3] == ["tm_plague_leave", "tm_plague_losses", "tm_spring_deploy"] and "plague" not in R.state(p)
    assert next(e[2] for e in p.effects if e[1:2] == ("tm_spring_deploy",))["units"] == 2
    # everybody lost, and the leader off to the Turn Track (1-2): the deployment is done all the same
    p = _plagued([1, 2, 2], _u("lisbon", "portugal.inf.2", 2, "R"))
    _go(p, {INF: 2})
    assert _held(p, "coimbra") == {} and _held(p, "lisbon") == {} and _held(p, "turn_track") == {"leader": 1}
    assert not any(e[1:2] == ("tm_spring_deploy",) and "units" in e[2] for e in p.effects) and R._current(R.state(p)) != "portugal"


def test_the_player_says_which_units_the_plague_takes():
    p = _plagued([2, 5, 1, 6, 3], _u("lisbon", "portugal.inf.2", 2, "R"), _u("lisbon", "portugal.cav.2-1", 2))
    _go(p, {INF: 2, CAV: 2})                            # 2 of 4 units, two kinds: his choice
    assert R._current(R.state(p)) == "portugal" and _held(p, "lisbon") == {INF: 2, CAV: 2, "leader": 1}
    v = R.view(p, "portugal")
    assert "troops" not in v and [(r["power"], r["hits"], [u["n"] for u in r["units"]]) for r in v["plague"]] == [("portugal", 2, [2, 2])]
    assert "plague" not in R.view(p, "spain")
    with pytest.raises(ValueError, match="First say"):
        _go(p, {INF: 2})
    for bad in ({}, {"portugal": [{"cls": INF, "n": 1}]}, {"portugal": [{"cls": INF, "n": 2}, {"cls": INF, "n": 0}, {"cls": CAV, "n": 1}]},
                {"portugal": [{"cls": INF, "n": 2}, {"cls": CAV, "n": 1}, {"cls": CAV, "n": -2}]}, {"portugal": [{"cls": "x|inf|R", "n": 2}]}):
        with pytest.raises(ValueError):
            R.plague_losses(p, "portugal", bad)
    with pytest.raises(ValueError, match="No deployment of yours"):
        R.plague_losses(p, "spain", {"portugal": [{"cls": INF, "n": 2}]})
    R.plague_losses(p, "portugal", {"portugal": [{"cls": INF, "n": 2}]})
    assert _held(p, "coimbra") == {CAV: 2, "leader": 1} and _held(p, "lisbon") == {} and "plague" not in R.state(p)


def test_the_moderator_closes_a_spring_that_waits_for_the_plague():
    p = _plagued([2, 5, 6], _u("lisbon", "portugal.inf.1", 1, "R"), _u("lisbon", "portugal.cav.2-1", 1))
    _go(p, {INF: 1, CAV: 1})
    R.skip_all(p)
    assert not R.active(p) and "plague" not in R.state(p)


@pytest.mark.parametrize("die, left", ((3, 0), (4, 1)))
def test_an_escort_out_of_a_plagued_port_rolls(die, left):
    p = DicePort(extra=[PLAGUE, _u("lisbon", "portugal.ns", face="S")] + explored(("portugal", "ocean_1")))
    p._gv["tm_markers"] = [m for m in p._gv["tm_markers"] if not ships(m) and m.get("id") != "a_leon"] + [_u("lisbon", "portugal.ns", face="S")]
    p.dice = (die,)
    R.start(p)
    R.naval_move(p, "portugal", "lisbon", "ocean_1")
    at = lambda sid: sum(1 for m in R._ms(p) if ships(m) and m["space"] == sid)
    assert at("ocean_1") == left and at("turn_track") == 1 - left and at("lisbon") == 0      # lost: 17.3
    assert ("tm_naval_escort" in p.logs()) == bool(left) and R.state(p)["stage"] == "troops"

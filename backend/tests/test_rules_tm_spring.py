"""TM Spring (10): Naval Escort and Troop Deployment, the rules alone, through
a port kept in memory (castle/games/tm/spring.py). The port records every
effect, in order: the journal and the VP worked out on each save depend on it."""
import copy

import pytest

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
    R.deploy_all(p, "portugal", plans)
    where = {m["id"]: m["space"] for m in p.game_variables["tm_markers"] if m.get("kind") == "leader"}
    assert where["joao_ii"] == dest and where["a_leon"] == "lisbon"

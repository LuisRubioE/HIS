"""TM: the audit of December 2026, naval movement and combat (rules 16.1 to 16.3, 9.4; the
NAVAL findings). On the real map, with fixed dice."""
import copy

import pytest

from app.castle import models as cm
from app.castle.games.tm import actions as A
from app.castle.games.tm import diplomacy as DIP
from app.castle.games.tm import engagement as E
from app.castle.games.tm import impulses as I
from app.castle.games.tm import movecheck as MC
from app.castle.games.tm import naval as N
from tests.conftest import FACTIONS
from tests.test_rules_tm_engagement import D, Fake
from tests.test_rules_tm_movecheck import _set
from tests.test_rules_tm_naval import SP, _go, _gv, _ship, _walk


def _p(power, n=1, face="S"):
    return [{"cls": f"{power}|ns|{face}", "n": n}]


def _war(gv, *pairs):
    for a, b in pairs:
        DIP._set_relation(gv, a, b, "war")
    gv.pop(N.SEA_WARS, None)
    return gv


def _leader(lid, space, **kw):
    return dict({"kind": "leader", "id": lid, "space": space}, **kw)


class Turn(Fake):
    """The Fake port on another turn."""
    n = 2

    def turn(self): return self.n


def _start(gv, frm, to, picks, dice=(), port=Fake, **kw):
    pt = port(gv, dice=list(dice))
    return pt, N.start(pt, frm, to, picks, by="t", **kw)


# ── NAVAL-4: Turn 1, the French and Catalan navies are one force (16.1) ──────

def test_on_turn_1_france_and_catalonia_fight_together():
    gv = _war(_gv(_ship("barbary", v=2), _ship("lion", "france"), _ship("lion", "catalonia")), ("spain", "france"))
    port, st = _start(gv, "barbary", "lion", _p("spain", 2), [1] * 30)
    st = _walk(port, st, {})
    fights = port.logged("tm_naval_combat")
    assert len(fights) == 1 and "France" in fights[0]["defender"] and "Catalonia" in fights[0]["defender"]
    assert len(port.logged("tm_naval_roll")[0]["defender"]["dice"]) == 4


def test_from_turn_2_they_fight_apart():
    gv = _war(_gv(_ship("barbary", v=4), _ship("lion", "france"), _ship("lion", "catalonia")),
              ("spain", "france"), ("spain", "catalonia"))
    port, st = _start(gv, "barbary", "lion", _p("spain", 4), [6, 6, 1, 1, 1, 1, 1, 1, 1, 1] * 6, port=Turn)
    _walk(port, st, {})
    assert [len(x["defender"]["dice"]) for x in port.logged("tm_naval_roll")] == [2, 2]


# ── NAVAL-5: the Muslim's two powers are two fleets (16.1) ───────────────────

def _muslim_war(*ships):
    gv = _gv(*ships)
    ms = gv["tm_markers"]
    ms[:] = [m for m in ms if not (m.get("kind") == "piece" and m.get("type") == "allied")]
    return _war(gv, ("portugal", "north_africa"))


def test_a_nasrid_ship_does_not_hide_the_north_african_arrival():
    gv = _muslim_war(_ship("barbary", "north_africa"), _ship("alboran", "nasrid"), _ship("ceuta", "portugal"))
    port, st = _start(gv, "barbary", "alboran", _p("north_africa"), port=Turn)
    st = _walk(port, st, {}, stop=("n_intercept",))
    assert st["step"] == "n_intercept" and st["waiting"] == ["portugal"]     # a "vertical" stack: it may be intercepted


def test_the_ships_of_the_other_power_do_not_join_the_attack():
    gv = _muslim_war(_ship("barbary", "north_africa", v=2), _ship("alboran", "nasrid"), _ship("alboran", "portugal"))
    port, st = _start(gv, "barbary", "alboran", _p("north_africa", 2), [1] * 40, port=Turn)
    _walk(port, st, {})
    assert len(port.logged("tm_naval_roll")[0]["attacker"]["dice"]) == 4
    assert N.ships(port._gv, "alboran")["nasrid"]["S"] == 1                   # and did not retreat with it


def test_once_one_power_intercepts_the_players_other_power_may_not():
    gv = _war(_gv(_ship("cadiz", "portugal"), _ship("malaga", "nasrid"), _ship("melilla", "north_africa")),
              ("portugal", "north_africa"), ("portugal", "nasrid"))
    _set(gv, "ceuta", "portugal")
    cands = N.intercept_candidates(gv, 2, "alboran", ["portugal"], "portugal")
    assert [(c["fleet"], c["space"]) for c in cands] == [("north_africa", "melilla"), ("nasrid", "malaga")]
    port, st = _start(gv, "cadiz", "alboran", _p("portugal"), [6, 6] + [1] * 30, port=Turn)
    st = _walk(port, st, {"n_intercept": ("intercept", {})})
    assert len(port.logged("tm_naval_intercept")) == 1
    # after the Nasrid surrender the Muslim has one navy (22.1)
    assert N.fleet({"nasrids_surrender": True}, 5, "nasrid") == "north_africa"


def test_one_naval_move_does_not_mix_two_fleets():
    gv = _gv(_ship("alboran", "nasrid"), _ship("alboran", "north_africa"))
    both = _p("nasrid") + _p("north_africa")
    assert any("one major power" in h for h in MC.check(gv, 2, "alboran", "malaga", both)["hard"])
    assert not any("one major power" in h for h in MC.check(gv, 2, "alboran", "malaga", _p("nasrid"))["hard"])
    gv = _gv(_ship("lion", "france"), _ship("lion", "catalonia"))
    both = _p("france") + _p("catalonia")
    assert not any("one major power" in h for h in MC.check(gv, 1, "lion", "marseille", both)["hard"])
    assert any("one major power" in h for h in MC.check(gv, 2, "lion", "marseille", both)["hard"])


def test_an_allied_minors_ships_are_of_its_major_powers_fleet():
    gv = _gv()
    gv["tm_minors"] = {"genoa": {"control": "nasrid"}}
    assert N.fleet(gv, 3, "genoa") == "nasrid" and N.fleet(_gv(), 3, "genoa") == "genoa"
    assert N.navy(gv, 3, "muslim", ["genoa"]) == "nasrid"


def test_a_sequence_saved_before_the_fleets_goes_on():
    """A game with an interception won by a player, or players avoiding battle, under way."""
    gv = _gv(_ship("cadiz"), _ship("portuguese", "portugal"))
    port, st = _start(gv, "cadiz", "portuguese", SP, [6, 6] + [1] * 20)
    st = _walk(port, st, {}, stop=("n_avoid",))
    saved = dict(st, avoiders=["portugal"], pending={k: v for k, v in st["pending"].items() if k != "powers"})
    saved.pop("ifleet", None)
    port._gv["tm_engagement"] = saved
    st = E.answer(port, "portugal", "avoid", {"to": st["pending"]["destinations"][0]})
    st = _walk(port, st, {})
    assert st["step"] == "done" and "portugal" not in N.ships(port._gv, "portuguese")
    assert N._may_not_intercept({"fogged": False, "iwin": "muslim"}, {"player": "france", "fleet": "france"})
    assert not N._may_not_intercept({"fogged": False, "iwin": "muslim"}, {"player": "muslim"})


# ── NAVAL-6, 7, 16: naval transport (16.3) ───────────────────────────────────

def test_a_transport_does_not_cross_a_closed_strait():
    gv = _gv(_ship("cadiz", "portugal"), _ship("alboran", "portugal"))
    for s in ("ceuta", "tangiers", "gibraltar"):
        _set(gv, s, "castile")
    assert not MC.strait_open(gv, 2, "cadiz", "alboran", ["portugal"])
    ports = [s for s, x in sorted(D["spaces"].items()) if x.get("ports") == ["cadiz"]]
    to = next(s for s, x in sorted(D["spaces"].items()) if x.get("ports") == ["alboran"])
    assert MC.transport_path(gv, ports[0], to, "portugal", 2, ["portugal"]) is None
    _set(gv, "ceuta", "portugal")
    assert MC.transport_path(gv, ports[0], to, "portugal", 2, ["portugal"]) == ["cadiz", "alboran"]


def test_no_transport_into_ragusa_while_its_squadron_is_there():
    unit = {"kind": "unit", "space": "syracuse", "ctype": "aragon.inf.1", "v": 1, "face": "R"}
    gv = _gv(unit, _ship("central_med"), _ship("ragusa", "ragusa"))
    pk = [{"cls": "aragon|inf|R", "n": 1}]
    assert any("enemy naval units" in h for h in MC.check(gv, 2, "syracuse", "ragusa", pk)["hard"])
    gv = _gv(unit, _ship("central_med"))
    assert not any("enemy naval units" in h for h in MC.check(gv, 2, "syracuse", "ragusa", pk)["hard"])


def test_a_transport_uses_its_own_powers_ships():
    gv = _gv(_ship("alboran", "north_africa"))
    assert MC.transport_path(gv, "malaga", "melilla", "muslim", 2, ["nasrid"]) is None
    assert MC.transport_path(gv, "malaga", "melilla", "muslim", 2, ["north_africa"]) == ["alboran"]
    gv["nasrids_surrender"] = True
    assert MC.transport_path(gv, "malaga", "melilla", "muslim", 6, ["morisco"]) == ["alboran"]
    lent = dict(_ship("alboran", "north_africa"), lent_to="nasrid")            # 9.2 c: lent, they are the Nasrids'
    assert MC.transport_path(_gv(lent), "malaga", "melilla", "muslim", 2, ["nasrid"]) == ["alboran"]
    assert MC.transport_path(_gv(_ship("alboran")), "malaga", "melilla", "spain", 2, ["castile", "aragon"]) == ["alboran"]


# ── NAVAL-8, A1: the War at Sea (20.4) ───────────────────────────────────────

def test_the_war_at_sea_lets_them_attack_in_port_and_bars_the_transport():
    gv = _gv(_ship("portuguese"), _ship("lisbon", "portugal"),
             {"kind": "unit", "space": "corunna", "ctype": "castile.inf.1", "v": 1, "face": "R"})
    gv["peace_alcacovas"] = True
    DIP._set_relation(gv, "spain", "portugal", None)
    at_peace = MC.check(gv, 2, "portuguese", "lisbon", SP)["hard"]
    gv["tm_markers"].append({"kind": "piece", "type": "war_at_sea", "x": 0, "y": 0})
    if not E.at_war(gv, "spain", "portugal"):
        assert any("another player's port" in h for h in at_peace)
    assert not MC.check(gv, 2, "portuguese", "lisbon", SP)["hard"]
    assert MC._enemy_ships(gv, "lisbon", ["castile"])


# ── NAVAL-9: Torrential Rains (TM-059) ───────────────────────────────────────

def _impulse(player="spain", cp=5, turn=1):
    return I.note(None, turn, player, "ops", set(), card="A card", cp=cp)[0]


def test_torrential_rains_costs_2_cp_and_bars_the_rest_of_the_impulse():
    gv = _gv(_ship("cadiz"), _ship("portuguese", "portugal"))
    st, _e, _w = I.spend(_impulse(), 1, "spain", "naval_move", fleet="spain", start="cadiz", arrive="portuguese")
    gv["tm_impulse"] = st
    port, _st = _go(gv, "cadiz", "portuguese", SP, hands={"france": ["TM-059"]},
                    answers={"n_rains": lambda s: ("card", {"nid": "TM-059"}) if s["waiting"][0] == "france" else ("pass", {})})
    now = port.gv()["tm_impulse"]
    assert I.budget(now, 1, "spain")["left"] == 5 - 1 - 2
    for a in ("naval_move", "naval_transport", "assault", "piracy", "send_escort"):
        assert "Torrential Rains" in I.may_spend(now, 1, "spain", a, None, fleet="spain", start="cadiz")
    assert I.may_spend(now, 1, "spain", "regular", None) is None
    st, _ = I.note(now, 1, "france", "ops", set(), card="B", cp=3)
    assert I.may_spend(st, 1, "france", "naval_move", None) is None           # only that impulse


def test_torrential_rains_never_takes_more_cp_than_are_left():
    st = I.rained(_impulse(cp=1), 1, "spain")
    assert I.budget(st, 1, "spain") == {"total": 1, "used": 1, "left": 0}
    assert I.rained(None, 1, "spain") is None


# ── NAVAL-11: 16.2 step 8, the corsairs ──────────────────────────────────────

@pytest.mark.parametrize("loser", [True, False])
def test_a_hit_left_over_takes_a_corsair_before_the_odd_hit(loser):
    assert N.losses_for(2, 1, 3, loser) == (1, 1)
    assert N.losses_for(2, 0, 3, loser) == ((2, 0) if loser else (1, 0))


# ── NAVAL-13: the leader sails with the last ship ────────────────────────────

def test_bernat_does_not_stay_alone():
    gv = _gv(_ship("cadiz", v=2), _leader("bernat", "cadiz"))
    alone = lambda pk: any("would stay alone" in h for h in MC.check(gv, 2, "cadiz", "portuguese", pk)["hard"])
    assert alone(_p("spain", 2)) and not alone(_p("spain", 1))
    assert not alone(_p("spain", 2) + [{"item": {"kind": "leader", "id": "bernat"}}])


# ── NAVAL-14: no port with Plague (TM-117) ───────────────────────────────────

def test_no_avoiding_nor_retreating_into_the_plague():
    gv = _gv(_ship("portuguese", "portugal"))
    assert "lisbon" in N.avoid_destinations(gv, 1, "portuguese", "portugal")
    gv["tm_markers"].append({"kind": "status", "type": "plague", "space": "lisbon"})
    assert "lisbon" not in N.avoid_destinations(gv, 1, "portuguese", "portugal")
    got = N.retreat_destinations(gv, 1, "portuguese", ["portugal"], "portugal", False)
    assert "lisbon" not in got and "oporto" in got


# ── NAVAL-15: Admiralty's dice when both sides are wiped out ─────────────────

def test_admiralty_counts_among_the_dice_rolled():
    gv = _gv(_ship("cadiz"), _ship("portuguese", "portugal"))
    port, _st = _go(gv, "cadiz", "portuguese", SP, dice=[1, 1] + [6, 6] + [6, 6, 1, 1, 1], hands={"spain": ["TM-047"]},
                    answers={"n_after": lambda s: ("card", {"nid": "TM-047", "side": "att"}) if s["waiting"][0] == "spain"
                             else ("pass", {})})
    assert "the attacker keeps one" in port.logged("tm_naval_result")[0]["notes"][0]


# ── NAVAL-17: those left behind in the zone of departure may intercept ───────

def test_enemies_in_the_zone_left_may_intercept():
    gv = _gv(_ship("cadiz"), _ship("cadiz", "portugal"))
    assert N.needs_sequence(gv, 1, "cadiz", "portuguese", SP)
    assert MC.fight(gv, 1, "cadiz", "portuguese", SP)["intercept"] == ["portugal"]
    gv = _gv(_ship("cadiz", v=2), _ship("cadiz", "portugal"))
    assert not N.needs_sequence(gv, 1, "cadiz", "portuguese", SP)             # one of ours stays there


# ── NAVAL-2: one Naval Move, one move; the losers move no more (16.1) ────────

def test_the_losers_move_no_more_in_that_impulse():
    gv = _gv(_ship("cadiz", v=2), _ship("portuguese", "portugal", v=2))
    gv["tm_impulse"] = _impulse()
    port, st = _go(gv, "cadiz", "portuguese", _p("spain", 2), dice=[1] * 4 + [1] * 4,      # a tie: the defender wins
                   answers={"n_retreat": ("retreat", {"to": "cadiz"})})
    now = port.gv()
    where = next(z for z, _x in ((z, 0) for z in D["seas"]) if "spain" in N.ships(now, z))
    to = next(z for z in N.adjacent(now, 1, where, ["spain"]) if MC.kind(z) == "sea")
    why = MC.check(now, 1, where, to, _p("spain", 1))["hard"]
    assert any("lost a naval combat" in h for h in why)
    now["tm_markers"].append(_ship(where))                                    # a ship that was not there may
    assert not any("lost a naval combat" in h for h in MC.check(now, 1, where, to, _p("spain", 1))["hard"])
    now["tm_impulse"] = I.note(now["tm_impulse"], 1, "spain", "ops", set(), card="B", cp=2)[0]
    assert not any("lost a naval combat" in h for h in MC.check(now, 1, where, to, _p("spain", 3))["hard"])


def test_a_resolved_naval_move_takes_no_more_ships():
    st, _e, _w = I.spend(_impulse(), 1, "spain", "naval_move", fleet="spain", start="portuguese", arrive="lisbon")
    st = I.close_naval_move(st, 1, "spain")
    assert I.cp_now(st, 1, "spain", "naval_move", None, fleet="spain", start="portuguese") == 1
    assert I.cp_now(st, 1, "spain", "naval_move", None, fleet="spain", start=I.nao_marks("n1", "ocean_1")) == 0   # a Nao does


# ── NAVAL-3: all the moves of a Naval Move are simultaneous (16.1 step 2) ────

def _two_fleets():
    return _gv(_ship("cadiz", v=2), _ship("cantabrian", v=2), _ship("portuguese", "portugal", v=3))


def test_two_stacks_that_converge_fight_together():
    port, st = _start(_two_fleets(), "cadiz", "portuguese", _p("spain", 2), [1] * 40, gather=True)
    assert st["step"] == "n_gather" and st["waiting"] == ["spain"]
    assert "spain" not in N.ships(port._gv, "portuguese")                      # nobody has moved yet
    st = N.add_stack(port, "cantabrian", "portuguese", _p("spain", 2))
    assert st["step"] != "n_gather"                                            # no more ships: resolved at once
    _walk(port, st, {})
    rolls = port.logged("tm_naval_roll")
    assert [(len(r["attacker"]["dice"]), len(r["defender"]["dice"])) for r in rolls] == [(8, 6)]


def test_without_other_ships_it_resolves_at_once_as_before():
    _port, st = _start(_gv(_ship("cadiz"), _ship("portuguese", "portugal")), "cadiz", "portuguese", SP, gather=True)
    assert st["step"] == "n_rains" and "stacks" not in st


def test_the_rains_window_asks_for_any_of_the_stacks():
    from app.castle.games.tm import windows as W
    st = {"step": "n_rains", "mover": "spain", "from": "cadiz", "to": "portuguese", "picks": SP, "turn": 1,
          "stacks": [{"from": "cadiz", "to": "portuguese", "picks": SP}, {"from": "barbary", "to": "lion", "picks": SP}]}
    gv = dict(_gv(), tm_window_cfg={"france": {"rains": {"mode": "ask", "when": [{"to": ["lion"]}]}}})
    assert W.wants(gv, st, "france", lambda p, c: False)
    assert not W.wants(gv, dict(st, stacks=st["stacks"][:1]), "france", lambda p, c: False)


def test_the_player_may_resolve_it_with_ships_left():
    port, st = _start(_two_fleets(), "cadiz", "portuguese", _p("spain", 2), [1] * 40, gather=True)
    with pytest.raises(E.Refused):
        E.answer(port, "portugal", "resolve", {})
    st = E.answer(port, "spain", "resolve", {})
    assert st["step"] == "n_rains"
    _walk(port, st, {})
    assert len(port.logged("tm_naval_roll")[0]["attacker"]["dice"]) == 4


def test_a_ship_is_not_counted_in_two_stacks():
    port, st = _start(_two_fleets(), "cadiz", "portuguese", _p("spain", 2), gather=True)
    with pytest.raises(E.Refused):
        N.add_stack(port, "cadiz", "portuguese", _p("spain", 1))
    with pytest.raises(E.Refused):
        N.add_stack(port, "cantabrian", "alboran", _p("spain", 1))             # not adjacent
    assert N.gathering(port._gv, _p("spain")) and not N.gathering(port._gv, _p("portugal"))


def test_combats_in_two_places_in_the_order_the_player_wants():
    gv = _war(_gv(_ship("cadiz", v=2), _ship("barbary", v=2), _ship("denia"), _ship("portuguese", "portugal"),
                  _ship("lion", "france")), ("spain", "france"))
    port, st = _start(gv, "cadiz", "portuguese", _p("spain", 2), [1] * 60, gather=True)
    st = N.add_stack(port, "barbary", "lion", _p("spain", 2))
    assert st["step"] == "n_gather"                                            # Denia's ship could still move
    st = E.answer(port, "spain", "resolve", {})
    st = _walk(port, st, {}, stop=("n_place",))
    assert st["step"] == "n_place" and [x["to"] for x in st["pending"]["options"]] == ["portuguese", "lion"]
    assert len(port.logged("tm_naval_avoid")) == 2 and not port.logged("tm_naval_combat")     # every step for both first
    st = E.answer(port, "spain", "place", {"to": "lion"})
    st = _walk(port, st, {})
    assert [x["place"] for x in port.logged("tm_naval_combat")] == ["Gulf of Lion", "Portuguese Coast"]
    assert st["step"] == "done"


def test_the_ships_that_leave_with_the_naval_move_do_not_block_an_interception():
    """16.1 step 4 is judged after all the moves: a location that "now" contains the active power's ships."""
    gv = _gv(_ship("cadiz", v=2), _ship("cadiz", "portugal"), _ship("denia"))
    port, st = _start(gv, "cadiz", "portuguese", _p("spain", 1), [1] * 20, gather=True)
    st = N.add_stack(port, "cadiz", "canary" if "canary" in N.adjacent(gv, 1, "cadiz", ["spain"]) else "portuguese", _p("spain", 1))
    if st["step"] == "n_gather":
        st = E.answer(port, "spain", "resolve", {})
    st = _walk(port, st, {}, stop=("n_intercept",))
    assert st["step"] == "n_intercept" and st["pending"]["space"] == "cadiz"


# ── NAVAL-10: Send Naval Escort (16.1) ───────────────────────────────────────

def _explored(gv, zone="ocean_1", power="portugal"):
    gv["tm_markers"].append({"kind": "control", "space": zone, "power": power})
    return gv


def test_send_naval_escort_takes_a_squadron_to_an_explored_ocean_zone():
    gv = _gv(_ship("lisbon", "portugal", v=2))
    assert A.choices(gv, 2, "portugal", "send_escort") == []                   # nothing explored
    _explored(gv)
    got = A.choices(gv, 2, "portugal", "send_escort")
    assert [o["value"] for o in got] == ["lisbon|portugal|ocean_1"]
    assert I.ACTIONS["send_escort"][1] == 1 and "send_escort" in A.SERVER
    new, rep = A.execute(gv, 2, "portugal", "send_escort", got[0]["value"])
    assert N.ships(new, "ocean_1") == {"portugal": {"S": 1, "C": 0}} and N.ships(new, "lisbon")["portugal"]["S"] == 1
    assert "Lisbon" in rep["where"]


def test_the_escort_leaves_no_leader_alone_and_is_no_corsair():
    lead = next(k for k, x in D["leaders"].items() if x.get("naval") and x.get("power") == "portugal")
    gv = _explored(_gv(_ship("lisbon", "portugal"), _leader(lead, "lisbon")))
    assert A.choices(gv, 2, "portugal", "send_escort") == []
    gv = _explored(_gv(_ship("melilla", "north_africa", face="C")), power="north_africa")
    assert A.choices(gv, 2, "muslim", "send_escort") == []


# ── NAVAL-12: the battle when war breaks out (9.4) ───────────────────────────

def _lion():
    gv = _gv(_ship("lion"), _ship("lion", "france"))
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") == "piece" and m.get("type") == "allied")]
    return gv


def test_a_new_war_between_fleets_in_a_sea_zone_opens_a_battle():
    gv = _lion()
    DIP._set_relation(gv, "spain", "france", None)
    assert not E.at_war(gv, "spain", "france")
    DIP._set_relation(gv, "france", "spain", "war")
    assert gv[N.SEA_WARS] == [["france", "spain"]]
    port = Fake(gv, dice=[6, 6, 1, 1])
    st = N.outbreak_due(port)
    assert st["waiting"] == ["spain"] and st["fight"]["def_power"] == "france"  # Spain is earlier in the Impulse Order
    st = _walk(port, st, {})
    assert st["step"] == "done" and port.logged("tm_naval_result")[0]["winner"] == "att"
    assert N.SEA_WARS in port._gv and N.outbreak_due(port) is None and N.SEA_WARS not in port._gv
    assert port.logged("tm_naval_outbreak")[0]["place"] == "Gulf of Lion"


def test_no_battle_in_a_port_nor_for_an_old_war_nor_after_they_part():
    gv = _lion()
    DIP._set_relation(gv, "spain", "france", None)
    away = copy.deepcopy(gv)
    for m in away["tm_markers"]:
        if m.get("space") == "lion":
            m["space"] = "marseille"
    DIP._set_relation(away, "spain", "france", "war")
    assert N.SEA_WARS not in away
    DIP._set_relation(gv, "spain", "france", "war")
    gv.pop(N.SEA_WARS)
    DIP._set_relation(gv, "spain", "france", "war")                            # already at war
    assert N.SEA_WARS not in gv


def test_it_waits_for_whatever_is_being_resolved():
    gv = _lion()
    DIP._set_relation(gv, "spain", "france", None)
    DIP._set_relation(gv, "spain", "france", "war")
    busy = dict(gv, tm_engagement={"id": 1, "kind": "naval", "step": "n_rains", "waiting": ["france"]})
    assert N.outbreak_due(Fake(busy)) is None
    assert N.outbreak_due(Fake(dict(gv, tm_event={"nid": "TM-079"}))) is None


def test_only_the_two_powers_now_at_war_fight():
    gv = _war(_lion(), ("spain", "portugal"))
    gv["tm_markers"].append(_ship("lion", "portugal"))
    DIP._set_relation(gv, "spain", "france", None)
    DIP._set_relation(gv, "spain", "france", "war")
    port = Fake(gv, dice=[6, 6, 6, 6] + [1] * 20)
    _walk(port, N.outbreak_due(port), {})
    assert [x["defender"] for x in port.logged("tm_naval_combat")] == ["France"]


# ── the routes ───────────────────────────────────────────────────────────────

def _game(new_game, admin_api, db, ships, player="spain", cp=3, more=()):
    from app.castle import deck_engine as de
    from tests.conftest import tm_headlines_over
    ms = [m for m in copy.deepcopy(D["initial"])
          if not (m.get("kind") == "unit" and ".ns" in str(m.get("ctype"))) and not (m.get("kind") == "leader" and N.leader_power(m))]
    gid = new_game("tm")["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_board": True, "tm_markers": ms + list(ships) + list(more)}})
    tm_headlines_over(db, gid)
    game = db.query(cm.CastleGame).get(gid)
    gv = dict(game.game_variables)
    gv["tm_impulse"] = I.note(gv.get("tm_impulse"), game.current_turn or 1, player, "ops", set(), card="A card", cp=cp)[0]
    de._tm_save_gv(db, game, gv)
    db.commit()
    return gid


def _gvars(db, gid):
    db.expire_all()
    return db.query(cm.CastleGame).get(gid).game_variables


def _seat(player_api, power):
    return player_api(f"p{FACTIONS['tm'].index(power) + 1}")


def test_the_route_gathers_the_stacks_for_one_cp(new_game, admin_api, player_api, db):
    gid = _game(new_game, admin_api, db, [_ship("cadiz", v=2), _ship("cantabrian", v=2), _ship("lion"), _ship("portuguese", "portugal", v=3)])
    spain = _seat(player_api, "spain")
    go = lambda f, t, n, **kw: spain("POST", f"/games/{gid}/tm/move", params={"faction": "spain"},
                                     json={"from": f, "to": t, "picks": _p("spain", n)}, **kw)
    assert go("cadiz", "portuguese", 2).json()["engagement"]["step"] == "n_gather"
    assert go("cadiz", "portuguese", 1, ok=False).status_code == 400            # they are in a stack already
    targets = spain("GET", f"/games/{gid}/tm/move-targets", params={
        "from": "cantabrian", "picks": '[{"cls": "spain|ns|S", "n": 1}]', "faction": "spain"}).json()["targets"]
    assert next(t for t in targets if t["to"] == "portuguese")["cost"] == 0
    assert go("cantabrian", "portuguese", 2).json()["engagement"]["step"] == "n_gather"
    r = spain("POST", f"/games/{gid}/tm/engagement", params={"faction": "spain"}, json={"action": "resolve", "data": {}}).json()
    assert r["engagement"]["step"] != "n_gather"
    gv = _gvars(db, gid)
    spent = I.impulse_of(gv["tm_impulse"], gv["tm_impulse"]["turn"])["spent"]
    assert [(x["action"], x["cp"]) for x in spent] == [("naval_move", 1)] and spent[0]["closed"]


def test_the_route_charges_a_second_naval_move_after_a_combat(new_game, admin_api, player_api, db):
    """NAVAL-2: Spain won at Lisbon, retreated, and attacked again for 0 CP."""
    gid = _game(new_game, admin_api, db, [_ship("portuguese", v=2), _ship("lisbon", "portugal")], cp=1)
    spain = _seat(player_api, "spain")
    go = lambda **kw: spain("POST", f"/games/{gid}/tm/move", params={"faction": "spain"},
                            json={"from": "portuguese", "to": "lisbon", "picks": _p("spain", 2)}, **kw)
    assert go().json()["engagement"]["kind"] == "naval"
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_engagement": {"id": 9, "step": "done"}}})
    gv = _gvars(db, gid)
    if N.ships(gv, "lisbon").get("spain"):
        ms = [dict(m, space="portuguese") if m.get("ctype") == "spain.ns" and m.get("space") == "lisbon" else m for m in gv["tm_markers"]]
        admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": ms}})
    r = go(ok=False)
    assert r.status_code == 400 and "1 CP" in r.text


def test_the_route_sends_a_naval_escort(new_game, admin_api, player_api, db):
    gid = _game(new_game, admin_api, db, [_ship("lisbon", "portugal", v=2)], player="portugal", cp=2,
                more=[{"kind": "control", "space": "ocean_1", "power": "portugal"}])
    portugal = _seat(player_api, "portugal")
    menu = portugal("GET", f"/games/{gid}/tm/actions", params={"faction": "portugal"}).json()
    row = next(a for a in menu["actions"] if a["key"] == "send_escort")
    assert row["cost"] == 1 and not row["why_not"] and row["server"]
    menu = portugal("POST", f"/games/{gid}/tm/actions", params={"faction": "portugal"},
                    json={"action": "send_escort", "choice": row["choices"][0]["value"]}).json()
    assert menu["budget"]["left"] == 1
    assert N.ships(_gvars(db, gid), "ocean_1")["portugal"]["S"] == 1


def test_a_war_noted_in_the_state_opens_its_battle_with_the_next_write(new_game, admin_api, db):
    gid = _game(new_game, admin_api, db, [_ship("lion", v=2), _ship("lion", "france", v=2)])
    from app.castle import deck_engine as de
    from app.castle.derived import refresh
    game = db.query(cm.CastleGame).get(gid)
    gv = copy.deepcopy(game.game_variables)
    DIP._set_relation(gv, "spain", "france", None)
    if E.at_war(gv, "spain", "france"):
        pytest.skip("at war by the chart")
    DIP._set_relation(gv, "spain", "france", "war")
    de._tm_save_gv(db, game, gv)
    refresh(db, game)
    st = E.state(game.game_variables)
    assert st and st["outbreak"] and st["to"] == "lion" and st["mover"] == "spain"

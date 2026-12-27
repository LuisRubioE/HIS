"""TM: the owner's rulings of 27 Dec 2026 on the impulse and its extensions, response cards, exploration
and founding, cartography and the attrition of the Winter. Each test names its ruling and its rule."""
import copy
import json

import pytest

from app.castle.games.tm import exploration as XP
from app.castle.games.tm import founding as FD
from app.castle.games.tm import impulses as IMP
from app.castle.games.tm import moves as mv
from tests.test_tm_audit2_c import table            # noqa: F401 — the fixture: real cards, through HTTP
from tests.test_tm_audit3_f import SPAINS, besieged_malaga, board, gate_closed, hands, loja, raw


def give_up(t, who, cp, code=200):
    r = raw(t, who, "POST", "/tm/impulse/give-up", {"cp": cp})
    assert r.status_code == code, r.text[:300]
    return r


# ── 1.4: an impulse is extended when the CP of its card are spent, or given up ──

def test_1_4_a_resource_comes_after_the_cp_of_the_card(table):
    t = table()
    nid = "TM-225"                                                       # a naval resource of 2 CP
    t.ready("spain", 4, hands(spain=["TM-081", nid]))
    board(t, cfg="never")
    t.play("spain", "TM-081", "ops")
    gate_closed(t)
    left = t.left("spain")
    assert left and f"Spend the CP of your card first ({left} left)" in t.why("spain", nid, "ops")
    hand = {c["card"]["card_natural_id"]: c["tm_play"] for c in t.call("spain", "GET", "/hand")}
    assert hand[nid]["give_up"] == left and hand[nid]["ops"]
    t.play("spain", nid, "ops", 400)
    give_up(t, "spain", left - 1, 409)                                  # what he saw is not what he would lose
    give_up(t, "france", left, 400)
    give_up(t, "spain", left)
    assert t.left("spain") == 0 and t.logs("tm_cp_given_up")[0]["cp"] == left
    give_up(t, "spain", 0, 400)
    t.play("spain", nid, "ops")
    assert t.left("spain") == 2


def test_1_4_the_cp_given_up_are_no_action():
    st, _ = IMP.note(IMP.fresh(4, set()), 4, "muslim", "ops", set(), card="C", cp=4)
    st, _, _ = IMP.spend(st, 4, "muslim", "influence", 1)
    st, n = IMP.give_up(st, 4, "muslim")
    assert n == 3 and IMP.card_left(IMP.impulse_of(st, 4)) == 0
    st, _ = IMP.extend(st, 4, "muslim", "R", 2)
    assert IMP.budget(st, 4, "muslim")["left"] == 2
    assert IMP.cost_now(st, 4, "muslim", "influence", 1) == 2 and IMP.cost_now(st, 4, "muslim", "regular", 2) == 2
    with pytest.raises(ValueError):
        IMP.give_up(st, 4, "muslim")


def test_1_4_an_impulse_extended_before_the_ruling_goes_on():
    st = {"turn": 4, "n": 1, "current": "portugal", "log": [
        {"n": 1, "player": "muslim", "kind": "ops", "cp": 4, "spent": [{"action": "influence", "cp": 1}], "extensions": [{"card": "R", "cp": 2}]}]}
    assert IMP.budget(st, 4, "muslim")["left"] == 5 and IMP.unspent_problem(IMP.impulse_of(st, 4)) is None
    assert IMP.may_spend(st, 4, "muslim", "regular", 2) is None


# ── 5.1: France signs after its card, never before it, after a pass or in another's impulse ──

def test_5_1_france_signs_after_its_card(table):
    t = table()
    t.ready("france", 4, {"france": ["TM-083", "TM-081"], "spain": ["TM-080"]})
    t.set(tm_markers=[m for m in t.gv["tm_markers"] if m.get("space") not in ("war_burgundy", "war_brittany")])
    r = t.call("france", "POST", "/tm/senlis", 400, {})                     # before its card
    assert "after the card" in r["detail"]
    t.play("france", "TM-083", "ops")
    t.call("france", "POST", "/tm/senlis", 400, {})
    give_up(t, "france", t.left("france"))
    t.call("france", "POST", "/tm/senlis", 200, {})
    t.end("france")
    t.call("france", "POST", "/tm/barcelona", 400, {"mode": "a"})           # in another's impulse


# ── 5.4: a response card before one's own impulse: as the impulse, or as a response ──

def test_5_4_the_player_in_turn_says_how(table):
    t = table()
    loja(t, "spain", hands(spain=["TM-053", "TM-081"]))
    r = raw(t, "spain", "POST", f"/cards/{t.inst('TM-053').id}/play", {"play_type": "event"})
    assert r.status_code == 400 and "say how you play it" in r.text
    hand = {c["card"]["card_natural_id"]: c["tm_play"] for c in t.call("spain", "GET", "/hand")}
    assert hand["TM-053"]["event"] is None and hand["TM-053"]["as"] == {"impulse": None}
    r = raw(t, "spain", "POST", f"/cards/{t.inst('TM-053').id}/play", {"play_type": "event", "tm_as": "impulse"})
    assert r.status_code == 200, r.text
    assert t.impulse()["player"] == "spain" and t.impulse()["kind"] == "event" and not t.impulse().get("done")


def test_5_4_as_a_response_he_still_plays_a_card(table):
    t = table()
    loja(t, "spain", hands(spain=["TM-053", "TM-081"]))
    r = raw(t, "spain", "POST", f"/cards/{t.inst('TM-053').id}/play", {"play_type": "event", "tm_as": "response"})
    assert r.status_code == 200, r.text
    st = t.gv["tm_impulse"]
    assert st["log"][-1]["kind"] == "response" and st["current"] == "spain"
    r = raw(t, "spain", "POST", "/end-turn")
    assert r.status_code == 400 and "as a response before your impulse" in r.text, r.text
    assert "as a response" in t.call("spain", "GET", "/tm/waiting")["must_play"]
    assert t.seat("spain").passed_current_turn is False


def test_5_4_an_immediate_assault_of_the_player_in_turn(table):
    t = table()
    besieged_malaga(t, "france", hands(france=["TM-055"]))
    body = {"space": "malaga", "picks": SPAINS, "card": "TM-055"}
    r = raw(t, "france", "POST", "/tm/assault", body)
    assert r.status_code == 400 and "say how you play it" in r.text
    r = raw(t, "france", "POST", "/tm/assault", dict(body, tm_as="impulse"))
    assert r.status_code == 200, r.text
    assert t.impulse()["player"] == "france" and t.impulse()["kind"] == "event"


def test_5_4_within_his_own_impulse_it_is_a_response(table):
    t = table()
    loja(t, "spain", hands(spain=["TM-053", "TM-081"]))
    t.play("spain", "TM-081", "ops")
    gate_closed(t)
    left = t.left("spain")
    t.play("spain", "TM-053")
    assert t.left("spain") == left and IMP.owes_card(t.gv["tm_impulse"], 4, "spain") is None


# ── 4.2: the two Control actions are different (11.0) ────────────────────────

def test_4_2_simple_and_strategic_are_two_actions():
    st, _ = IMP.note(IMP.fresh(4, set()), 4, "muslim", "ops", set(), card="C", cp=1)
    st, _, _ = IMP.spend(st, 4, "muslim", "control", 1, what="simple")
    st, _ = IMP.extend(st, 4, "muslim", "R", 3)
    assert IMP.cost_now(st, 4, "muslim", "control", 1, what="strategic") == 1
    assert IMP.cost_now(st, 4, "muslim", "control", 1, what="simple") == 2
    old = copy.deepcopy(st)
    old["log"][-1]["spent"][0].pop("what")                                  # a game of before: it counts for both
    assert IMP.cost_now(old, 4, "muslim", "control", 1, what="strategic") == 2


# ── 1.1: the limits of exploration and founding are refused to a player (16.1, 16.6, 16.7, 20.4) ──

def nao(nid, at, **kw):
    return {"kind": "nao", "id": nid, "space": at, **kw}


def naos_of(power, n=4):
    return [x["id"] for x in mv.raw()["naos"] if x["power"] == power and x["id"] not in ("columbus", "vasco_da_gama")][:n]


def sailor(t, who, turn, *pieces, **kw):
    """The impulse of `who`, 6 CP, these Naos."""
    t.ready(who, turn, {f: ["TM-081" if f == who else c] for f, c in
                        (("muslim", "TM-064"), ("portugal", "TM-043"), ("spain", "TM-093"), ("france", "TM-121"))})
    board(t, cfg="never")
    t.set(tm_markers=[m for m in t.gv["tm_markers"] if m.get("kind") != "nao"] + list(pieces), **kw)
    t.play(who, "TM-081", "ops")
    gate_closed(t)


def sail(t, who, nid, frm, to):
    return raw(t, who, "POST", "/tm/move", {"from": frm, "to": to, "picks": [{"item": {"kind": "nao", "id": nid}}]})


def lit(t, who, nid, frm):
    r = raw(t, who, "GET", "/tm/move-targets", **{"from": frm, "picks": json.dumps([{"item": {"kind": "nao", "id": nid}}])})
    return {x["to"]: x["why"] for x in r.json()["targets"]}


def test_1_1_a_zone_before_overseas_voyages(table):
    t, (a, *_r) = table(), naos_of("portugal")
    sailor(t, "portugal", 4, nao(a, "ocean_3"))
    left = t.left("portugal")
    r = sail(t, "portugal", a, "ocean_3", "ocean_4")
    assert r.status_code == 400 and "Overseas Voyages" in r.text and t.left("portugal") == left
    seen = lit(t, "portugal", a, "ocean_3")
    assert "Overseas Voyages" in seen["ocean_4"] and seen["ocean_2"] is None
    assert raw(t, "moderator", "POST", "/tm/move", {"from": "ocean_3", "to": "ocean_4", "picks": [{"item": {"kind": "nao", "id": a}}]}).status_code == 200


def test_1_1_the_first_two_turns(table):
    t, (a, *_r) = table(), naos_of("portugal")
    sailor(t, "portugal", 1, nao(a, "ocean_1"))
    assert "Turn 1" in sail(t, "portugal", a, "ocean_1", "ocean_2").text
    t, (b, *_r) = table(), naos_of("spain")
    sailor(t, "spain", 2, nao(b, "built_naos"))
    assert "only Portugal" in sail(t, "spain", b, "built_naos", "ocean_1").text


def test_1_1_two_naos_on_the_exploration_map(table):
    t, (a, b, c, *_r) = table(), naos_of("portugal")
    sailor(t, "portugal", 4, nao(a, "ocean_1"), nao(b, "ocean_2"), nao(c, "built_naos"))
    r = sail(t, "portugal", c, "built_naos", "ocean_1")
    assert r.status_code == 400 and "two Naos" in r.text
    assert "two Naos" in lit(t, "portugal", c, "built_naos")["ocean_1"]


@pytest.mark.parametrize("who,power,turn,zone,flags,why", (
    ("portugal", "portugal", 4, "ocean_1", {}, "first while it is vacant"),
    ("portugal", "portugal", 2, "ocean_3", {}, "Turns 1 and 2"),
    ("spain", "spain", 4, "ocean_1", {"peace_alcacovas": True}, "Alcaçovas")))
def test_1_1_a_founding_that_breaks_a_limit(table, who, power, turn, zone, flags, why):
    t, (a, *_r) = table(), naos_of(power)
    sailor(t, who, turn, nao(a, zone))
    t.set(**flags)
    colony = next(c for c in FD.free_spaces(t.gv, zone) if c not in FD.RESERVED.values())
    seen = t.call(who, "GET", "/tm/found-settlement", 200, colony=colony)["naos"]
    assert seen[0]["nao"] == a and why in seen[0]["why"]
    r = raw(t, who, "POST", "/tm/found-settlement", {"nao": a, "colony": colony})
    assert r.status_code == 400 and why in r.text, r.text
    r = raw(t, "moderator", "POST", "/tm/found-settlement", {"nao": a, "colony": colony}, faction=who)
    assert r.status_code == 200 and why in str(r.json()["warnings"]), r.text


def test_1_1_one_settlement_a_zone_an_impulse(table):
    t, (a, b, *_r) = table(), naos_of("spain")
    sailor(t, "spain", 4, nao(a, "ocean_2"), nao(b, "ocean_2"))
    one, two = [c for c in FD.free_spaces(t.gv, "ocean_2") if c not in FD.RESERVED.values()][:2]
    assert raw(t, "spain", "POST", "/tm/found-settlement", {"nao": a, "colony": one}).status_code == 200
    gate_closed(t)
    r = raw(t, "spain", "POST", "/tm/found-settlement", {"nao": b, "colony": two})
    assert r.status_code == 400 and "single impulse" in r.text


# ── 4.3: the +1 of the escort, wherever the squadron is in the Ocean Zones (16.6) ──

def test_4_3_an_escort_in_any_ocean_zone():
    a = naos_of("portugal")[0]
    gv = {"tm_board": True, "tm_markers": [nao(a, "ocean_1"), {"kind": "control", "space": "ocean_1", "power": "portugal", "shape": "hex"}]}
    dice = lambda why: [3, 3]
    base = XP.cartography_roll(gv, "portugal", "ocean_1", a, dice, {})[1]["mods"]
    gv["tm_markers"] += [{"kind": "unit", "space": "ocean_3", "ctype": "portugal.ns.2-1", "v": 1}] * 2
    assert XP.cartography_roll(gv, "portugal", "ocean_1", a, dice, {})[1]["mods"] == base + 1
    gv["tm_markers"][-1] = gv["tm_markers"][-2] = {"kind": "unit", "space": "atlantic", "ctype": "portugal.ns.2-1", "v": 1}
    assert XP.cartography_roll(gv, "portugal", "ocean_1", a, dice, {})[1]["mods"] == base

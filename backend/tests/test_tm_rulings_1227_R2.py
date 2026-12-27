"""TM: the owner's rulings of 27 Dec 2026 on the impulse and its extensions, response cards, exploration
and founding, cartography and the attrition of the Winter. Each test names its ruling and its rule."""
import copy

import pytest

from app.castle import deck_engine as de
from app.castle.games.tm import impulses as IMP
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

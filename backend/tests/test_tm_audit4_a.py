"""TM: the fourth audit (28 December 2026), waits, responses, treaties, seats and the moderator's tools."""
import copy

import pytest

from app.castle import deck_engine as de, game_end, models as cm
from app.castle.games.tm import extensions as X, impulses as IMP, open_questions as OQ, sieges as SG, windows as W
from tests.test_tm_audit2_c import table  # noqa: F401
from tests.test_tm_audit2_f import dice  # noqa: F401
from tests.test_tm_audit3_f import FOUR, SPAINS, assault, besieged_malaga, gate_closed, loja, raw, set_up, walk
from tests.test_tm_audit_move import _gv, _lead, _ship, _u  # noqa: F401

ONE = {"spain": ["TM-093"], "muslim": ["TM-064"], "portugal": ["TM-043"], "france": ["TM-121"]}


def play(t, who, nid, how=None, kind="event"):
    r = raw(t, who, "POST", f"/cards/{t.inst(nid).id}/play", {"play_type": kind, **({"tm_as": how} if how else {})})
    assert r.status_code == 200, r.text[:300]
    return r


def answer(t, who):
    f = (t.gv.get("tm_event") or {}).get("form")
    r = raw(t, who, "POST", "/tm/event", {"answers": {x["key"]: [o["value"] for o in x["options"]][:max(x["min"], 0)] for x in f["fields"]}})
    assert r.status_code == 200, r.text[:300]


def passed(t):
    return {p.faction for p in t.game().players if p.passed_current_turn and p.faction != "moderator"}


def all_pass(t, *who):
    for p in t.game().players:
        if p.faction in who:
            p.passed_current_turn = True
    t.db.commit()


def winter(t):
    return t.gv.get("tm_winter_started_turn") == t.game().current_turn


# ── CORA-1: a card owed is owed while something is asked too ─────────────────

def test_no_pass_decided_with_a_card_owed_and_a_question_open(table, monkeypatch):
    t = table()
    dice(monkeypatch, then=1)
    loja(t, "spain", dict(ONE, spain=["TM-061", "TM-093"]))
    play(t, "spain", "TM-061", "response")
    assert OQ.first(t.gv, 4)["key"] == OQ.EVENT
    for once in ("true", "false"):
        r = raw(t, "spain", "POST", "/end-turn", once=once)
        assert r.status_code == 400 and "now play another card" in r.json()["detail"]
    assert "must_play" in raw(t, "spain", "GET", "/tm/waiting").json()           # the page's button says it
    answer(t, "spain")
    assert not t.gv.get("tm_pass_plan") and "spain" not in passed(t)
    assert raw(t, "spain", "POST", "/end-turn").status_code == 400
    assert raw(t, "spain", "POST", f"/cards/{t.inst('TM-093').id}/play", {"play_type": "ops"}).status_code == 200


def test_a_pass_decided_before_the_response_is_not_made(table, monkeypatch):
    """A saved game may hold one: it is dropped, and its player alone is told."""
    t = table()
    dice(monkeypatch, then=1)
    loja(t, "spain", dict(ONE, spain=["TM-061", "TM-093"]))
    play(t, "spain", "TM-061", "response")
    t.set(tm_pass_plan={"spain": "good"})
    answer(t, "spain")
    assert "spain" not in passed(t) and not (t.gv.get("tm_pass_plan") or {}).get("spain")
    assert "another card" in raw(t, "spain", "GET", "/tm/waiting").json()["my_plans"]["pass"]["dropped"]


# ── CORA-4, CORA-5: the last card played as a response ───────────────────────

def test_the_winter_waits_for_the_form_of_the_last_card(table, monkeypatch):
    t = table()
    dice(monkeypatch, then=1)
    loja(t, "france", dict(ONE, france=["TM-061"]))
    all_pass(t, "muslim", "portugal", "spain")
    play(t, "france", "TM-061", "response")
    assert passed(t) == set(FOUR) and OQ.first(t.gv, 4)["key"] == OQ.EVENT
    assert not winter(t)
    raw(t, "spain", "GET", "/tm/resources")                        # the page only looks
    assert not winter(t)
    answer(t, "france")
    assert winter(t)


def test_the_winter_waits_for_the_assault_of_the_last_card(table, monkeypatch):
    t = table()
    dice(monkeypatch, then=1)
    besieged_malaga(t, "spain", dict(ONE, spain=["TM-055"]))
    all_pass(t, "muslim", "portugal", "france")
    r = raw(t, "spain", "POST", "/tm/assault", {"space": "malaga", "picks": SPAINS, "card": "TM-055", "tm_as": "response"})
    assert r.status_code == 200, r.text[:300]
    if t.gv["tm_engagement"]["step"] != "done":
        assert not winter(t)
        walk(t)
    assert passed(t) == set(FOUR) and winter(t)


def test_a_hand_emptied_by_a_response_closes_the_phase(table, monkeypatch):
    """France for good, Portugal and Spain for this impulse, the Muslim with his last card: four passes in a row."""
    t = table()
    dice(monkeypatch, then=1)
    loja(t, "portugal", dict(ONE, muslim=["TM-061"]))
    all_pass(t, "france")
    for f in ("portugal", "spain"):
        assert raw(t, f, "POST", "/end-turn", once="true").status_code == 200
    assert t.gv["tm_impulse"]["current"] == "muslim" and passed(t) == {"france"}
    play(t, "muslim", "TM-061", "response")
    answer(t, "muslim")
    assert passed(t) == set(FOUR) and winter(t)


# ── CORA-3, CORA-7: the treaties of France ───────────────────────────────────

def _bayonne(t):
    held = {"france": ["TM-083"], "spain": ["TM-055", "TM-080"], "portugal": ["TM-043"], "muslim": ["TM-064"]}
    set_up(t, "france", 4, held, _u("bayonne", "castile", 4), _lead("bayonne", "ferdinand"), _u("bayonne", "france", 1), _u("paris", "france", 2),
           ctrl={"bayonne": "france", "paris": "france", "burgos": "castile", "san_sebastian": "castile"},
           war=[["castile", "france"], ["aragon", "france"]], per={"spain": {"immediate_assault": "held"}})
    t.set(tm_sieges=SG.record(t.gv, "bayonne", "spain", ["castile"], "france", ["france"], 3, 0)["tm_sieges"])
    play(t, "france", "TM-083", kind="ops")
    gate_closed(t)
    r = raw(t, "france", "POST", "/tm/cp", {"action": "other", "cp": t.left("france"), "note": "x"})
    assert r.status_code == 200, r.text


def test_a_treaty_waits_for_the_moment_of_the_response_cards(table, monkeypatch):
    t = table()
    dice(monkeypatch, then=6)
    _bayonne(t)
    assert de.tm_gate(t.gv, 4)["waiting"] == ["spain"]
    for path, body in (("/tm/barcelona", {"mode": "a"}), ("/tm/senlis", {}), ("/tm/papacy-war", {})):
        r = raw(t, "france", "POST", path, body)
        assert r.status_code == 409 and "moment for response cards" in r.json()["detail"], (path, r.text)
    assert SG.sieges(t.gv).get("bayonne")
    assert raw(t, "spain", "POST", "/tm/impulse-gate", {"action": "pass"}).status_code == 200
    assert raw(t, "france", "POST", "/tm/barcelona", {"mode": "a"}).status_code == 200


def test_a_treaty_signed_before_the_card_is_the_impulses_only_one():
    st = IMP.note(dict(IMP.fresh(4, set()), current="france", **{IMP.TREATY_BEFORE: 0}), 4, "france", "ops", set(), card="x", cp=2)[0]
    st, _e, _w = IMP.spend(st, 4, "france", "other", cp=2)
    assert "one an impulse" in IMP.treaty_problem(st, 4)
    del st[IMP.TREATY_BEFORE]
    assert IMP.treaty_problem(st, 4) is None


# ── CORA-8: a moment after every action ──────────────────────────────────────

def test_the_cartography_roll_has_its_moment(table, monkeypatch):
    from tests.test_tm_cartography_roll import _gv as cgv
    t = table()
    t.ready("portugal", 4, {"portugal": ["TM-043"], "france": ["TM-083"], "spain": ["TM-061", "TM-081"], "muslim": ["TM-064"]})
    t.set(tm_board=True, tm_markers=cgv("nao_p01", "nao_p21")["tm_markers"],
          tm_window_cfg={p: dict({k: "never" for k in W.GROUPS}, **({"mercenary": "held"} if p == "spain" else {})) for p in FOUR})
    play(t, "portugal", "TM-043", kind="ops")
    gate_closed(t)
    dice(monkeypatch, then=3)
    r = raw(t, "portugal", "POST", "/tm/cartography", {"zone": "ocean_2", "player": "portugal"})
    assert r.status_code == 200, r.text
    g = de.tm_gate(t.gv, 4)
    assert g and g["kind"] == "action" and g["waiting"] == ["spain"]
    assert raw(t, "portugal", "POST", "/tm/cp", {"action": "other", "cp": 1, "note": "x"}).status_code == 409


def test_a_port_retreat_has_its_moment(table, monkeypatch):
    from app.castle.games.tm import naval as N
    t = table()
    dice(monkeypatch, then=3)
    set_up(t, "portugal", 4, {"portugal": ["TM-043"], "france": ["TM-083"], "spain": ["TM-061", "TM-081"], "muslim": ["TM-064"]},
           _u("corunna", "portugal", 3), _ship("corunna", "spain"), _u("lisbon", "portugal", 2),
           ctrl={"corunna": "castile", "lisbon": "portugal"}, war=[["portugal", "castile"]], per={"spain": {"mercenary": "held"}})
    play(t, "portugal", "TM-043", kind="ops")
    gate_closed(t)
    r = raw(t, "portugal", "POST", "/tm/actions", {"action": "control", "choice": "corunna"})
    assert r.status_code == 200, r.text
    todo = (t.gv.get(N.PORT_RETREATS) or [None])[0]
    assert todo and not de.tm_gate(t.gv, 4)
    r = raw(t, "spain", "POST", "/tm/port-retreat", {"space": "corunna", "to": todo["destinations"][0]})
    assert r.status_code == 200, r.text
    assert (de.tm_gate(t.gv, 4) or {}).get("waiting") == ["spain"]


# ── CORA-9: a finished game ──────────────────────────────────────────────────

def test_no_dismount_in_a_finished_game(table):
    t = table()
    set_up(t, "spain", 4, ONE, _u("seville", "castile", 1), _u("seville", "castile", 1, "cav"))
    g = t.game()
    g.game_variables = dict(g.game_variables, tm_victory={"type": "automatic", "turn": 4, "winners": ["spain"], "player": "spain"})
    game_end.finish(t.db, g, 4, None, "x", None)
    t.db.commit()
    assert raw(t, "moderator", "POST", "/moderator/confirm-end", {}).status_code == 200
    was = copy.deepcopy(t.gv["tm_markers"])
    r = raw(t, "spain", "POST", "/tm/dismount", {"space": "seville", "power": "castile", "n": 1})
    assert r.status_code == 400 and t.gv["tm_markers"] == was

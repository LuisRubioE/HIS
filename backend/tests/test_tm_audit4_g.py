"""TM, the fourth audit: what the page is told before it offers (a pass, a move, an action while others
have a moment for their cards) and the replay of what was undone and done again. Each case names its finding."""
import copy
import json

from app.castle import film as F, models as cm
from tests.conftest import tm_headlines_over
from tests.test_film import _finish, _game, _last, _play, _view, _walk
from tests.test_tm_audit2_f import card, table  # noqa: F401  (the fixture)


def _turn_of(t, who, turn=4, log=(), n=1, **gv):
    tm_headlines_over(t.db, t.gid, turn)
    t.put(dict({"forced_events_applied_turn": turn,
                "tm_impulse": {"turn": turn, "n": n, "current": who, "log": list(log), "passes": 0}}, **gv), turn)


def no_hands(t):
    for i in t.db.query(cm.CastleGameCardInstance).filter_by(game_id=t.gid, state="in_hand"):
        i.state, i.held_by_player_id = "in_deck", None
    t.db.commit()


def bar(t, who):
    return t.call(who, "GET", "/tm/waiting").json()


def targets(t, who, frm="paris", picks=({"cls": "france|cav|", "n": 1},)):
    r = t.call(who, "GET", "/tm/move-targets", **{"from": frm, "picks": json.dumps(list(picks))})
    assert r.status_code == 200, r.text
    return r.json()


SPENT = {"n": 1, "player": "france", "kind": "ops", "card": "X", "cp": 5, "spent": []}


# ── CORG-1: why he may not pass, said before he tries ────────────────────────

def test_corg1_the_page_is_told_why_a_pass_is_refused_and_in_the_same_words(table):
    t = table()
    card(t, "TM-008", "Power of the Crown", "france", card_type="home", is_home_card=True, home_card_faction="france")
    _turn_of(t, "france")
    why = bar(t, "france")["no_pass"]
    assert "Must play before passing" in why and "Power of the Crown" in why
    r = t.call("france", "POST", "/end-turn", once="true")
    assert r.status_code == 400 and r.json()["detail"] == why
    assert "no_pass" not in bar(t, "moderator")
    assert "Power of the Crown" not in json.dumps(bar(t, "spain"))          # his hand is his alone


def test_corg1_more_cards_than_the_admin_rating(table):
    t = table()
    no_hands(t)
    for i in range(6):
        card(t, f"TM-19{i}", f"Card {i}", "france")
    _turn_of(t, "spain")
    why = bar(t, "france")["no_pass"]
    assert "admin limit" in why
    assert t.call("france", "POST", "/end-turn").json()["detail"] == why      # ahead of time too


def test_corg1_nothing_is_said_when_he_may_pass_and_the_headlines_come_first(table):
    t = table()
    no_hands(t)
    _turn_of(t, "france")
    assert "no_pass" not in bar(t, "france")
    hp = t.db.query(cm.CastleHeadlinesPhase).filter_by(game_id=t.gid, turn_number=4).first()
    hp.status = "revealed"                                                    # a battle of one of its events
    t.db.commit()
    assert bar(t, "france")["no_pass"] == t.call("france", "POST", "/end-turn").json()["detail"]


# ── CORG-7, CORG-8, PAGEC-8: the places of a move, or why nowhere now ────────

def test_corg7_no_place_before_a_card_is_played(table):
    t = table()
    _turn_of(t, "france")
    d = targets(t, "france")
    assert d["targets"] == [] and "Play a card first" in d["why"]
    _turn_of(t, "france", log=[SPENT])
    d = targets(t, "france")
    assert d["targets"] and not d.get("why")


def test_corg8_no_place_once_the_impulse_is_over(table):
    t = table()
    _turn_of(t, "muslim", n=2, log=[dict(SPENT, done=True)])
    d = targets(t, "france")
    assert d["targets"] == [] and d["why"]


def test_corg8_nor_while_the_others_have_a_moment_for_their_cards(table):
    t = table()
    _turn_of(t, "france", log=[SPENT], tm_impulse_gate={"turn": 4, "n": 1, "kind": "action", "next": "france", "waiting": ["spain"]})
    d = targets(t, "france")
    assert d["targets"] == [] and "A moment for response cards" in d["why"]


# ── CORG-6: the moment for response cards closes what the server would refuse ─

def test_corg6_the_moment_after_an_action_closes_the_menu_and_says_so(table):
    t = table()
    gate = {"turn": 4, "n": 1, "kind": "action", "next": "france", "waiting": ["spain"]}
    _turn_of(t, "france", log=[SPENT], tm_impulse_gate=gate)
    q = t.call("france", "GET", "").json()["tm_question"]
    assert q["key"] == "gate" and q["next"] == "france" and "A moment for response cards" in q["text"]
    assert "spain" not in json.dumps(q)                                      # whom it waits for is not said
    rows = t.call("france", "GET", "/tm/actions").json()["actions"]
    assert rows and all(r.get("why_not") for r in rows)
    r = t.call("france", "POST", "/tm/actions", {"action": "militia", "choice": "albret"})
    assert r.status_code == 409 and r.json()["detail"] == q["text"]
    t.put({"tm_impulse_gate": dict(gate, waiting=[])})
    assert t.call("france", "GET", "").json()["tm_question"] is None
    assert any(not r.get("why_not") for r in t.call("france", "GET", "/tm/actions").json()["actions"])


def test_corg6_the_moment_before_an_impulse(table):
    t = table()
    _turn_of(t, "muslim", tm_impulse_gate={"turn": 4, "n": 1, "next": "muslim", "waiting": ["spain"]})
    q = t.call("muslim", "GET", "").json()["tm_question"]
    assert q["next"] == "muslim" and "A moment before your impulse begins" in q["text"]


# ── PAGEC-3: what was undone and done again is told play by play ─────────────

def _undo(api, gid, seq):
    api("POST", f"/games/{gid}/moderator/undo", json={"to_seq": seq})


def test_pagec3_a_redo_gives_the_plays_back_to_the_replay(new_game, admin_api, db):
    gid = new_game("tm")["id"]
    seen = _play(db, gid, admin_api, 3)
    deal = lambda: max(_play(db, gid, admin_api, 1))
    a, b, c = deal(), deal(), deal()
    before = _view(db, gid)
    _undo(admin_api, gid, b)
    undo = _last(db, gid)
    _undo(admin_api, gid, undo)
    redo = _last(db, gid)
    assert _view(db, gid) == before
    last = deal()
    _finish(db, gid)
    film = F.build(db, _game(db, gid))
    seqs = [s["seq"] for s in film["steps"]]
    assert [s for s in seqs if s >= a][:5] == [a, b, c, redo, last] and undo not in seqs
    states = _walk(film)
    assert states[c] == states[redo] and states[max(states)] == _view(db, gid)
    assert all(states[k] == seen[k] for k in states if k in seen)


def test_pagec3_an_undo_of_part_of_what_was_done_again():
    log = lambda to=None: [{"action_type": "moderator_undo", "action_data": {"to_seq": to}} if to else {"action_type": "x"}]
    step = lambda seq, to=None: {"seq": seq, "ops": [seq], "log": log(to), "dice": []}
    steps = [step(1), step(2), step(3), step(4, 2), step(5, 4), step(6, 3), step(7)]
    out = F._fold(copy.deepcopy(steps), redo=True)
    assert [s["seq"] for s in out] == [1, 2, 6, 7]                           # 5 gave 2 and 3 back; 6 took 3 and 5 away
    # the board goes through every change: 3 goes with 6, and what 4 and 5 did meanwhile
    assert out[2]["ops"] == [3, 4, 5, 6]

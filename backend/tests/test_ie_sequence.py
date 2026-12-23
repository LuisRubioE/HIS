"""IE-1, the pure sequence (castle/games/ie/sequence.py): the transitions and the
cleanup at each boundary (P8), the impulse order (4.3), the consecutive pass (A-5),
the mandatory card (9.1.4), the CP ledger, the CP Chain (12.14), Industrialization
(12.13), the war's place in the order (IE-R19) and the rule modes (5.6)."""
import pytest

from app.castle.games.ie import sequence as S

ALL = list(S.ORDER)


def _action(for_good=()):
    st = S.to_diplomacy(S.fresh(1))
    return S.to_action(st, ALL, for_good)


def _card(nid="IE-500", iid=1, name="c"):
    return {"instance_id": iid, "nid": nid, "name": name}


# ── transitions and boundaries ───────────────────────────────────────────────

def test_a_turn_goes_prep_diplomacy_action_end():
    st, _ = S.start_turn(None, 1)
    assert st["phase"] == "prep"
    st = S.to_diplomacy(st)
    assert st["phase"] == "diplomacy" and st["impulse"] is None
    st = S.to_action(st, ALL)
    assert st["phase"] == "action" and st["impulse"]["active"] == "germany"
    st, done = S.to_end(st, {"germany": 1})
    assert st["phase"] == "end" and st["saved"] == {"germany": 1}


def test_the_first_impulse_skips_who_passed_for_good():
    assert _action({"germany", "uk"})["impulse"]["active"] == "france"


def test_order_is_4_3_whatever_the_seats():
    assert S.order_of(["ottoman", "uk", "germany"]) == ["germany", "uk", "ottoman"]
    assert S.next_after(["germany", "uk", "ottoman"], "ottoman") == "germany"
    assert S.next_after(["germany", "uk", "ottoman"], "germany", {"uk"}) == "ottoman"
    assert S.next_after(["germany"], "germany", {"germany"}) is None


def test_cleanup_of_each_boundary():
    st = _action()
    st, _ = S.note_play(st, "germany", "cp", _card(), 3)
    st, cp = S.chain(st, "germany")
    st, _ = S.end_impulse(st, "germany")
    st, _ = S.note_play(st, "uk", "cp", _card(iid=2), 2)
    st["industrialized"] = {"uk": "IE-501"}
    st["pending"] = [{"who": "uk", "what": "event", "card": "IE-017"}]
    # impulse: the open card and its CP go; the chain stays
    a, done = S.cleanup(st, "impulse")
    assert not a["impulse"]["open"] and a["chains"]["germany"] and "lost 2 CP" in done[0]
    # action: the chains are discarded (12.14), an open impulse is closed
    b, done = S.cleanup(st, "action")
    assert b["chains"] == {} and not b["impulse"]["open"] and any("CP Chain" in d for d in done)
    # turn: everything of the turn
    c, _ = S.cleanup(st, "turn")
    assert c["log"] == [] and c["industrialized"] == {} and c["pending"] == [] and c["impulse"] is None
    with pytest.raises(ValueError):
        S.cleanup(st, "nonsense")


def test_start_turn_runs_the_turn_cleanup():
    st = _action()
    st["industrialized"] = {"uk": "IE-501"}
    st, _ = S.start_turn(st, 2)
    assert st["turn"] == 2 and st["phase"] == "prep" and st["industrialized"] == {} and st["impulse"] is None


# ── impulses ─────────────────────────────────────────────────────────────────

def test_one_card_an_impulse_in_order():
    st = _action()
    assert S.play_problems(st, "germany", "cp") == []
    assert "not yours" in S.play_problems(st, "uk", "cp")[0]["msg"]
    st, _ = S.note_play(st, "germany", "cp", _card(), 3)
    assert S.cp_left(st) == 3
    assert "under way" in S.play_problems(st, "germany", "cp")[0]["msg"]
    assert "still under way" in S.play_problems(st, "uk", "cp")[0]["msg"]
    st, _ = S.end_impulse(st, "germany")
    assert S.active(st) == "uk" and S.cp_left(st) == 0
    assert st["log"][-1]["spent"] == 0 and st["log"][-1]["total"] == 3


def test_out_of_order_play_in_warn_is_recorded_and_the_order_follows_it():
    st = _action()
    st, _ = S.note_play(st, "france", "cp", _card(), 2)
    assert st["log"][-1]["out_of_order"] and S.active(st) == "france"
    st, _ = S.end_impulse(st, "france")
    assert S.active(st) == "austria"


def test_the_next_card_closes_an_impulse_left_open():
    st = _action()
    st, _ = S.note_play(st, "germany", "cp", _card(), 3)
    st, notes = S.note_play(st, "uk", "cp", _card(iid=2), 2)
    assert "3 CP not spent lost" in notes[0] and S.active(st) == "uk"


def test_a_mandatory_event_gives_event_then_its_cp():
    st = _action()
    st, _ = S.note_play(st, "germany", "mandatory", _card("IE-017"), 2)
    assert st["impulse"]["card"]["use"] == "mandatory" and S.cp_left(st) == 2


def test_an_event_gives_no_cp_unless_declared():
    st = _action()
    st, _ = S.note_play(st, "germany", "event", _card(), 0)
    assert S.cp_left(st) == 0
    st, _ = S.spend(st, "germany", "event_cp", 2, "the event's CP")
    assert S.cp_left(st) == 2


def test_responses_and_the_impulsive_ruler_are_no_impulse():
    st = _action()
    st, _ = S.note_play(st, "russia", "event", _card("IE-067"), 0, response=True)
    assert S.active(st) == "germany" and st["impulse"]["n"] == 0 and st["log"][-1]["kind"] == "response"
    st, _ = S.note_play(st, "uk", "mandatory", _card("IE-105"), 0, impulsive=True)
    assert st["log"][-1]["kind"] == "impulsive_ruler" and not S.open_impulse(st)


# ── passing (A-4, A-5) ───────────────────────────────────────────────────────

def test_consecutive_passes_end_the_phase():
    st = _action()
    over = False
    for p in ALL:
        st, over = S.note_pass(st, p, set())
    assert over


def test_a_card_breaks_the_run_of_passes():
    st = _action()
    for p in ALL[:5]:
        st, over = S.note_pass(st, p, set())
    st, _ = S.note_play(st, "ottoman", "cp", _card(), 1)
    st, _ = S.end_impulse(st, "ottoman")
    for p in ALL[:5]:
        st, over = S.note_pass(st, p, set())
        assert not over
    st, over = S.note_pass(st, "ottoman", set())
    assert over


def test_passed_for_good_count_as_passing_and_are_skipped():
    st = _action({"uk", "france"})
    st, over = S.note_pass(st, "germany", {"uk", "france"})
    assert S.active(st) == "austria" and not over
    for p in ("austria", "russia"):
        st, over = S.note_pass(st, p, {"uk", "france"})
    st, over = S.note_pass(st, "ottoman", {"uk", "france"})
    assert over


def test_a_pass_is_refused_in_anothers_impulse_and_in_ones_own_open_impulse():
    st = _action()
    assert "not yours" in S.pass_problems(st, "uk")[0]["msg"]
    st, _ = S.note_play(st, "germany", "cp", _card(), 3)
    assert "end it" in S.pass_problems(st, "germany")[0]["msg"]


def test_unpass_reopens_the_action_phase():
    st = _action()
    st, _ = S.to_end(st)
    st, notes = S.unpass(st, "russia", {"germany", "uk", "france", "austria", "ottoman"})
    assert st["phase"] == "action" and S.active(st) == "russia" and notes


# ── the CP ledger ────────────────────────────────────────────────────────────

def test_spending_is_declared_and_overspending_warned():
    st = _action()
    assert S.spend_problems(st, "germany", "recruit", 2)[0]["severity"] == "hard"     # no impulse
    st, _ = S.note_play(st, "germany", "cp", _card(), 3)
    assert S.spend_problems(st, "germany", "recruit", 2) == []
    st, line = S.spend(st, "germany", "recruit", 2)
    assert S.cp_left(st) == 1 and line["kind"] == "recruit"
    msgs = [p["msg"] for p in S.spend_problems(st, "germany", "fort", 2)]
    assert any("spends 4 CP in an impulse that has 3" in m for m in msgs)
    assert any("Remove an alliance costs 4" in p["msg"] for p in S.spend_problems(st, "germany", "remove_alliance", 1))
    with pytest.raises(ValueError):
        S.spend(st, "germany", "nonsense", 1)


def test_the_cp_chain_two_cards_one_action_of_four():
    st = _action()
    for k, p in enumerate(("germany", "uk")):
        st, _ = S.note_play(st, p, "cp", _card(iid=k), 1)
        st, _ = S.end_impulse(st, p)
    st, _ = S.note_play(st, "france", "cp", _card(iid=10), 2)
    st, cp = S.chain(st, "france")
    assert cp == 2 and S.cp_left(st) == 0
    st, _ = S.end_impulse(st, "france")
    for p in ("austria", "russia", "ottoman", "germany", "uk"):
        st, _ = S.note_pass(st, p, set())
    st, _ = S.note_play(st, "france", "cp", _card(iid=11), 3)
    st, _ = S.chain(st, "france")
    st, _ = S.end_impulse(st, "france")
    assert len(st["chains"]["france"]) == 2
    for p in ("austria", "russia", "ottoman", "germany", "uk"):
        st, _ = S.note_pass(st, p, set())
    st, _ = S.note_play(st, "france", "cp", _card(iid=12), 1)
    assert any("At most 2" in p["msg"] for p in S.chain_problems(st, "france"))
    assert S.use_chain_problems(st, "france") == []
    assert any("never pays for Industrialization" in p["msg"]
               for p in S.industrialize_problems(S.use_chain(st, "france")[0], "france"))
    st, added = S.use_chain(st, "france")
    assert added == 5 and S.cp_left(st) == 6 and "france" not in st["chains"]
    assert any("4 CP at most" in p["msg"] for p in S.spend_problems(st, "france", "mpit", 5))
    st, _ = S.spend(st, "france", "mpit", 4)
    assert any("single action" in p["msg"] for p in S.spend_problems(st, "france", "redeploy", 1))


def test_industrialization_one_card_a_turn():
    st = _action()
    st, _ = S.note_play(st, "germany", "cp", _card("IE-501"), 3)
    assert S.industrialize_problems(st, "germany") == []
    st, cp = S.industrialize(st, "germany")
    assert cp == 3 and st["industrialized"] == {"germany": "IE-501"}
    st, _ = S.end_impulse(st, "germany")
    for p in ALL[1:]:
        st, _ = S.note_pass(st, p, set())
    st, _ = S.note_play(st, "germany", "cp", _card("IE-502"), 2)
    assert any("One card a turn" in p["msg"] for p in S.industrialize_problems(st, "germany"))


def test_an_event_card_neither_chains_nor_industrializes():
    st = _action()
    st, _ = S.note_play(st, "germany", "event", _card(), 0)
    assert S.chain_problems(st, "germany")[0]["severity"] == "hard"
    assert S.industrialize_problems(st, "germany")[0]["severity"] == "hard"


def test_the_ottoman_industrializes_through_modernization():
    st = S.to_action(S.fresh(1, "diplomacy"), ["ottoman"])
    st, _ = S.note_play(st, "ottoman", "cp", _card("IE-500"), 2)
    assert any("Modernization" in p["msg"] for p in S.industrialize_problems(st, "ottoman"))
    st2, _ = S.note_play(S.to_action(S.fresh(1, "diplomacy"), ["ottoman"]), "ottoman", "cp", _card("IE-011"), 3)
    assert S.industrialize_problems(st2, "ottoman") == []


# ── wars (IE-R19) ────────────────────────────────────────────────────────────

def test_after_a_war_the_player_after_the_declarer_and_the_passes_start_again():
    st = _action()
    for p in ("germany", "uk"):
        st, _ = S.note_pass(st, p, set())
    st, _ = S.note_play(st, "france", "cp", _card(), 3)
    st, _ = S.spend(st, "france", "declare_war", 3)
    assert st["war"]["attacker"] == "france"
    assert any("war is under way" in p["msg"] for p in S.play_problems(st, "austria", "cp"))
    st, _ = S.war_over(st, set())
    assert st["war"] is None and S.active(st) == "austria" and not S.open_impulse(st)
    assert st["impulse"]["passed_in_row"] == []
    assert S.next_after_war(ALL, "ottoman") == "germany"


# ── a discarded mandatory event (A-10) ───────────────────────────────────────

def test_discarded_mandatory_events_resolve_in_turn_order():
    st = _action()
    st = S.mandatory_discarded(st, "russia", "IE-017", "a")
    st = S.mandatory_discarded(st, "uk", "IE-073", "b")
    assert [p["who"] for p in st["pending"]] == ["uk", "russia"]
    assert S.waiting(st)["who"] == ["uk"]
    assert S.event_resolved_problems(st, "russia")[0]["severity"] == "soft"
    st = S.event_resolved(st, "uk")
    assert S.waiting(st)["who"] == ["russia"]


# ── the saved card (A-6) ─────────────────────────────────────────────────────

def test_saved_cards_one_and_two_for_the_uk_never_home_or_mandatory():
    assert S.saved_problems({"germany": 1, "uk": 2}) == []
    msgs = [p["msg"] for p in S.saved_problems({"germany": 2, "uk": 3}, {"france": 1})]
    assert len(msgs) == 3 and any("never kept" in m for m in msgs)


# ── waiting and the modes ────────────────────────────────────────────────────

def test_never_waiting_for_nobody():
    st, _ = S.start_turn(None, 1)
    for ph in ("prep", "diplomacy", "action", "end"):
        st = dict(st, phase=ph) if ph != "action" else S.to_action(st, ALL)
        w = S.waiting(st)
        assert w and w["who"], ph
    assert S.waiting(S.to_action(S.fresh(1), ALL), home_pending=["uk"])["who"] == ["uk"]
    assert S.waiting(dict(S.fresh(1), phase="end"), end_who=["france"])["who"] == ["france"]


def test_modes_off_warn_enforce_and_the_moderator():
    p = [S.problem("4.3", "order", "x"), S.problem("12.1", "cp", "y")]
    assert S.judge(p, {}) == (None, ["x", "y"])
    assert S.judge(p, {"ie_rules": {"order": "enforce"}}) == ("x" + S.ENFORCED_TAIL, ["y"])   # P9: the way round
    assert S.judge(p, {"ie_rules": {"order": "enforce"}}, moderator=True) == (None, ["x", "y"])
    assert S.judge(p, {"ie_rules": {"order": "off", "cp": "off"}}) == (None, [])
    assert S.judge([S.problem("", "order", "h", hard=True)], {"ie_rules": {"order": "off"}}, moderator=True)[0] == "h"
    assert S.rules({"ie_rules": {"order": "bogus", "saved_card": "counts"}}) == dict(S.DEFAULT_RULES, saved_card="counts")


def test_the_great_war_stops_the_sequence():
    assert S.is_on({"ie_seq": S.fresh(1)}) and not S.is_on({"ie_seq": S.fresh(1), "great_war": True})
    assert not S.is_on({}) and not S.is_on({"ie_seq": {"v": 99}})


def test_austria_special_is_austrias():
    st = S.to_action(S.fresh(1, "diplomacy"), list(S.ORDER), set())
    st, _n = S.note_play(st, "germany", "cp", {"instance_id": 1, "nid": "IE-500", "name": "x"}, 4)
    assert [p["rule"] for p in S.spend_problems(st, "germany", "austria_special", 3)] == ["33.4"]
    assert S.spend_problems(st, "germany", "recruit", 2) == []


def test_new_games_start_without_the_sequence_in_production(monkeypatch):
    """Not yet in production (21 Dec 2026, out of caution): a new game there starts as before,
    unless the deploy turns it on; staging, tests and local start with it."""
    from app.castle.games.ie import sequence_db as SDB
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.delenv("CASTLE_IE_SEQ_NEW_GAMES", raising=False)
    assert "ie_seq" not in SDB.new_game({}, 1)
    monkeypatch.setenv("CASTLE_IE_SEQ_NEW_GAMES", "on")
    assert "ie_seq" in SDB.new_game({}, 1)
    monkeypatch.setenv("ENVIRONMENT", "staging")
    monkeypatch.delenv("CASTLE_IE_SEQ_NEW_GAMES")
    assert "ie_seq" in SDB.new_game({}, 1)

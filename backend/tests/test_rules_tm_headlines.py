"""TM Headlines (10): the rules' decisions, without the database
(castle/games/tm/headlines.py)."""
from app.castle.games.tm import headlines as R


def test_ranks_by_support_cp_then_fewer_vp_then_impulse_order():
    entries = [("fr", 3, 10, "france"), ("sp", 3, 8, "spain"), ("mu", 2, 1, "muslim"), ("po", 3, 8, "portugal")]
    assert R.rank_order(entries) == ["po", "sp", "fr", "mu"]
    assert R.support_cp(None, 2) == 2 and R.support_cp(0, 3) == 0 and R.support_cp(None, None) == 0


def test_what_may_go_in_each_slot_checked_in_order():
    ok = dict(in_my_hand=True, deck_type="main")
    assert R.submission_problem("Headline", card_type="event", **ok) is None
    assert R.submission_problem("Headline", card_type="cp", **ok) == "Headline card type 'cp' is not allowed in this slot"
    assert R.submission_problem("Support", card_type="cp", **ok) is None
    assert R.submission_problem("Support", card_type="mandatory", **ok).startswith("Support card type")
    assert R.submission_problem("Support", in_my_hand=True, deck_type="naval", card_type="event") == \
        "Support card must come from the main deck"
    assert R.submission_problem("Headline", in_my_hand=False, deck_type="naval", card_type="x") == \
        "Headline card must be in your hand"
    assert R.submission_problem("Headline", card_type="event", forced_espionage=True, **ok) == R.ESPIONAGE_AS_HEADLINE
    assert R.submission_problem("Support", card_type="event", forced_espionage=True, **ok) is None


def test_the_rank_2_die_and_its_tradeoff():
    # 10: below 5, one Admin point a pip to reach the 5; the VP is always one
    assert [R.rank2_outcome(r)[0] for r in range(1, 7)] == ["admin_tradeoff"] * 4 + ["vp", "vp"]
    # 10: the Admin Rating never below 0 (Portugal, Admin 1, rolled 3: the report of 17 Dec 2026)
    assert R.rank2_outcome(3, 1)[0] == "no_vp" and "no VP" in R.rank2_outcome(3, 1)[1]
    assert R.rank2_outcome(4, 1)[0] == "admin_tradeoff" and R.rank2_outcome(3, 2)[0] == "admin_tradeoff"
    assert R.rank2_outcome(1, 0)[0] == "no_vp" and R.rank2_outcome(5, 0)[0] == "vp"
    assert [R.tradeoff_cost(r) for r in (1, 2, 3, 4, 5)] == [4, 3, 2, 1, None]


def test_the_rank_4_influence_move():
    assert R.influence_move(0, 1) == 1 and R.influence_move(3, -1) == 2
    assert R.influence_move(6, 1) is None and R.influence_move(0, -1) is None and R.influence_move(2, 2) is None


def test_after_each_turn_and_a_double_click():
    assert R.after_turn(1, 1) == ("roll_rank2", 2)
    assert R.after_turn(2, 2) == ("next", 3)
    assert R.after_turn(3, 3) == ("prompt_rank4", 4)
    assert R.after_turn(4, 4) == ("complete", 5)
    assert R.after_turn(2, 1) == ("stale", 2)          # the same request twice: nothing moves
    assert R.after_turn(2, None) == ("none", 2)


def test_minor_powers_and_who_submits():
    assert R.minor_power("  Venice ") == "venice" and R.minor_power("castile") is None
    assert R.expected_submissions(["muslim", "moderator", None, "spain"]) == 2

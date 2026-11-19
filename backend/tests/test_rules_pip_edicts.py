"""PIP Edicts: the rules' decisions, without the database
(castle/games/pip/edicts.py)."""
import pytest

from app.castle.games.pip import edicts as R


def test_cancel_cards_first_then_cp_ties_to_the_papacy():
    entries = [("se", "PIP-500", 3, "seljuk"), ("pa", "PIP-501", 3, "papacy"), ("wi", "PIP-024", 1, "hre"),
               ("by", "PIP-502", 4, "byzantium"), ("hp", "PIP-010", 0, "normandy")]
    assert R.resolution_order(entries) == ["hp", "wi", "by", "pa", "se"]
    assert R.edict_cp(None, 3) == 3 and R.edict_cp(1, 3) == 1


def test_who_may_act_at_each_step():
    assert R.step_problem("cancel", False) == "The current edict is not a cancel card"
    assert R.step_problem("edict", True) == "The current step is a cancel card"
    assert R.step_problem("edict", False) is None and R.step_problem("cancel", True) is None
    assert R.submission_problem(in_my_hand=False, deck_type="main") == "The edict card must be in your hand"
    assert R.submission_problem(in_my_hand=True, deck_type="naval") == "The edict must come from the main deck"
    assert [R.next_step(True, False), R.next_step(False, True), R.next_step(False, False)] == \
        ["advance", "dispose", "wait"]


def test_holy_prayer_cancels_and_witchcraft_undoes_it():
    subs = {1: (False, False), 2: (False, False), 3: (False, False)}       # id: (cancelled, played)
    tgt, cancelled, es = R.cancel({}, R.HOLY_PRAYER, 1, subs, 3, False)
    assert (tgt, cancelled, es) == (3, True, {"holy_prayer_target": 3})
    subs[3] = (True, False)
    with pytest.raises(ValueError, match="Only Witchcraft"):
        R.cancel(es, R.HOLY_PRAYER, 1, subs, None, True)
    tgt, cancelled, es2 = R.cancel(es, R.WITCHCRAFT, 2, subs, None, True)
    assert (tgt, cancelled, es2["witchcraft_restored"]) == (3, False, 3)


def test_a_cancel_needs_another_live_edict():
    subs = {1: (False, False), 2: (False, True), 3: (True, False)}
    with pytest.raises(ValueError, match="Choose another"):
        R.cancel({}, R.HOLY_PRAYER, 1, subs, 1, False)
    with pytest.raises(ValueError, match="Choose another"):
        R.cancel({}, R.HOLY_PRAYER, 1, subs, 99, False)
    with pytest.raises(ValueError, match="no longer available"):
        R.cancel({}, R.HOLY_PRAYER, 1, subs, 2, False)
    with pytest.raises(ValueError, match="no Holy Prayer cancellation"):
        R.cancel({}, R.WITCHCRAFT, 1, subs, None, True)
    # Witchcraft cancelling another edict does not mark a Holy Prayer target
    subs = {1: (False, False), 2: (False, False)}
    assert R.cancel({}, R.WITCHCRAFT, 1, subs, 2, False)[2] == {}

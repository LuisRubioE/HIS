"""PIP Turn 1 limited diplomacy, the rules alone (castle/games/pip/turn1_diplomacy.py)."""
import pytest

from app.castle.games.common.phase import RuleError
from app.castle.games.pip import turn1_diplomacy as t1


def opening(step="ltd_diplo_1"):
    return {"step": step,
            "diplo1": {"announcer": "byzantium", "recipient": "papacy", "items": [], "next_id": 1, "closed": False},
            "diplo2": {"announcer": "byzantium", "recipient": "hre", "items": [], "next_id": 1, "closed": False}}


def test_announce_answer_close_then_the_macedonian_dynasty():
    st = opening()
    with pytest.raises(RuleError, match="Only byzantium may announce"):
        t1.announce(st, "papacy", "x")
    ev = t1.announce(st, "byzantium", "  a card for the Duchy  ")
    assert ev[0].data["text"] == "a card for the Duchy" and st["diplo1"]["items"][0]["id"] == 1
    assert t1.close(st, "byzantium") == []                       # an item still unanswered
    with pytest.raises(RuleError, match="closed"):
        t1.announce(st, "byzantium", "y")
    ev = t1.respond(st, "papacy", 1, True)
    assert [e.action_type for e in ev] == ["pip_t1_respond", "pip_t1_diplo_done", "pip_macedonian_started"]
    assert ev[-1].system and st["step"] == "macedonian" and st["macedonian"]["phase"] == "discard"
    with pytest.raises(RuleError, match="No limited diplomacy"):
        t1.respond(st, "papacy", 1, True)


def test_the_second_round_ends_the_opening():
    st = opening("ltd_diplo_2")
    ev = t1.close(st, "byzantium")
    assert [e.action_type for e in ev] == ["pip_t1_diplo_done", "pip_turn1_opening_done"] and st["step"] == "done"


def test_answers_once_and_only_existing_items():
    st = opening()
    t1.announce(st, "byzantium", "x")
    with pytest.raises(RuleError, match="not found"):
        t1.respond(st, "papacy", 9, True)
    t1.respond(st, "papacy", 1, False)
    with pytest.raises(RuleError, match="Already answered"):
        t1.respond(st, "papacy", 1, True)


def test_only_the_recipient_answers():
    """Before 18 Nov 2026 any player could answer, on the recipient's behalf,
    by sending a faction of their own."""
    st = opening()
    t1.announce(st, "byzantium", "x")
    with pytest.raises(RuleError, match="Only papacy may answer"):
        t1.respond(st, "seljuk", 1, True)
    assert st["diplo1"]["items"][0]["status"] == "pending"
    t1.respond(st, "papacy", 1, True)

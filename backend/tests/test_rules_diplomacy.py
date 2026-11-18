"""The Diplomacy panel's rules, alone: no database, no server
(castle/games/common/diplomacy.py; docs/CASTLE_FASE1_DISENO.md, 7.4)."""
import pytest

from app.castle.games.common import diplomacy as d
from app.castle.games.common.phase import Actor, RuleError


def state(game="ie", index=0, proposals=None):
    return d.DiplomacyState(game_type=game, turn=2, status="active", index=index, proposals=proposals or [])


def who(*factions, moderator=False):
    return Actor(frozenset(factions), moderator)


def test_the_round_goes_in_impulse_order_and_only_forward():
    s = state("ie")                                     # germany, uk, france, austria, russia, ottoman
    ev = d.propose(s, who("germany"), "germany", "france", "  a deal  ")
    assert ev[0].action_type == "diplomacy_proposal_sent" and s.proposals[-1].text == "a deal"
    with pytest.raises(RuleError, match="currently germany's round"):   # the round is checked first
        d.propose(s, who("uk"), "uk", "germany", "x")
    s.index = 1
    with pytest.raises(RuleError, match="must be a faction later"):
        d.propose(s, who("uk"), "uk", "germany", "x")
    with pytest.raises(RuleError) as e:
        d.propose(s, who("germany"), "uk", "france", "x")
    assert e.value.status == 403


def test_answer_everything_before_proposing_or_ending():
    s = state("ie")
    d.propose(s, who("germany"), "germany", "uk", "x")
    s.proposals[-1].id = 7
    d.end_round(s, who("germany"))
    assert s.current() == "uk"
    with pytest.raises(RuleError, match="respond to all pending"):
        d.propose(s, who("uk"), "uk", "france", "y")
    with pytest.raises(RuleError, match="respond to all incoming"):
        d.end_round(s, who("uk"))
    ev = d.respond(s, who("uk"), 7, True)
    assert ev[0].action_type == "diplomacy_proposal_accepted" and s.proposals[0].status == "accepted"
    with pytest.raises(RuleError, match="already accepted"):
        d.respond(s, who("uk"), 7, False)


def test_outside_tm_the_phase_ends_by_itself_after_the_last_faction():
    s = state("ie", index=4)                            # russia
    ev = d.end_round(s, who("russia"))
    assert [e.action_type for e in ev] == ["diplomacy_round_ended", "diplomacy_phase_completed"]
    assert s.status == "completed"
    with pytest.raises(RuleError, match="not active"):
        d.end_round(s, who("ottoman"))


def test_the_last_faction_waits_for_its_answers_then_the_phase_ends():
    s = state("ie", index=4)
    s.proposals.append(d.Proposal(3, "russia", "ottoman", "x", "pending"))
    ev = d.end_round(s, who("russia"))
    assert [e.action_type for e in ev] == ["diplomacy_round_ended"] and s.current() == "ottoman"
    with pytest.raises(RuleError, match="respond to all incoming"):     # answers come first
        d.end_round(s, who("ottoman"))
    with pytest.raises(RuleError, match="does not end its own round"):
        d.end_round(state("ie", index=5), who("ottoman"))
    ev = d.respond(s, who("ottoman"), 3, False)
    assert [e.action_type for e in ev] == ["diplomacy_proposal_declined", "diplomacy_phase_completed"]


def test_tm_self_announcements_and_the_last_faction_closes():
    s = state("tm", index=3)                            # france, last in TM
    ev = d.propose(s, who("france"), "france", "france", "my own deal")
    assert ev[0].action_type == "diplomacy_self_announce" and s.proposals[-1].status == "accepted"
    assert s.status == "active"                          # no auto-completion in TM
    ev = d.end_round(s, who("france"))
    assert [e.action_type for e in ev] == ["diplomacy_round_ended", "diplomacy_phase_completed"]
    with pytest.raises(RuleError, match="Cannot propose to yourself"):
        d.propose(state("pip"), who("seljuk"), "seljuk", "seljuk", "x")


def test_the_moderator_binds_and_edits():
    s = state("pip")
    with pytest.raises(RuleError) as e:
        d.mod_add(s, who("seljuk"), "seljuk", "hre", "x")
    assert e.value.status == 403
    ev = d.mod_add(s, who(moderator=True), "Seljuk", "HRE", " peace ")
    assert s.proposals[-1].status == "accepted" and s.proposals[-1].mod_added and ev[0].data["text"] == "peace"
    p = s.proposals[-1]
    assert d.mod_edit(p, who(moderator=True), "peace") == []           # same text: nothing to say
    ev = d.mod_edit(p, who(moderator=True), "truce")
    assert p.text == "truce" and p.mod_edited and ev[0].data["old_text"] == "peace"


def test_turn_1_and_the_orders():
    assert d.variant("tm").skipped_on_turn_1 and d.variant("pip").skipped_on_turn_1
    assert not d.variant("ie").skipped_on_turn_1
    assert d.order("tm") == ["muslim", "portugal", "spain", "france"]

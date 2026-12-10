"""The Diplomacy panel's rules, common to every game (docs/CASTLE_FASE1_DISENO.md, 7.3, step 1).

Factions act in impulse order. The current proposer first answers every
proposal made to it, may then offer any number of deals to factions later in
the order, and ends its round. When the last faction's round is over the phase
is completed: outside TM it ends by itself once the last faction has answered
everything (it can offer nothing new); in TM the last faction may still
announce deals with itself, so it closes the phase explicitly. The moderator
may add a proposal (bound at once, as accepted) or edit any proposal's text.

Pure: the state is in memory; the database and the journal are the adapter's
(castle/games/common/diplomacy_db.py). The routes in castle/routers/diplomacy.py
call these functions; the messages are the ones players have always seen.
"""
from dataclasses import dataclass, field
from typing import List, Optional

from .phase import Actor, Event, RuleError

ORDERS = {
    "vq": ["ottoman", "spain", "england", "france", "hre", "protestant"],
    "tm": ["muslim", "portugal", "spain", "france"],
    "ie": ["germany", "uk", "france", "austria", "russia", "ottoman"],
    # PIP impulse order, confirmed (19 November 2026): the powers in the order
    # CASTLE lists them, which is also Diplomacy's order.
    "pip": ["seljuk", "byzantium", "hre", "normandy", "papacy"],
    # CoS: the 1110 scenario's opening turn order (games/cos/setup.py)
    "cos": ["jerusalem", "antioch", "artoquids", "fatimids", "byzantium", "seljuk"],
}


@dataclass(frozen=True)
class Variant:
    """How a game plays the common Diplomacy panel."""
    self_announce: bool = False        # TM: a deal with oneself, accepted at once
    last_closes: bool = False          # TM: the last faction ends the phase itself
    skipped_on_turn_1: bool = False    # TM, PIP: no panel on Turn 1
    no_phase: bool = False             # CoS: no Diplomacy phase at all (relations change in play)


VARIANTS = {
    "tm": Variant(self_announce=True, last_closes=True, skipped_on_turn_1=True),
    "pip": Variant(skipped_on_turn_1=True),
    "cos": Variant(no_phase=True),
}


def variant(game_type: str) -> Variant:
    return VARIANTS.get(game_type, Variant())


def order(game_type: str) -> List[str]:
    return ORDERS.get(game_type, ORDERS["vq"])


@dataclass
class Proposal:
    id: Optional[int]                  # None until the adapter stores it
    from_faction: str
    to_faction: str
    text: str
    status: str                        # pending | accepted | declined
    mod_added: bool = False
    mod_edited: bool = False


@dataclass
class DiplomacyState:
    game_type: str
    turn: int
    status: str                        # active | completed
    index: int                         # the current proposer in the order
    proposals: List[Proposal] = field(default_factory=list)

    @property
    def order(self) -> List[str]:
        return order(self.game_type)

    @property
    def variant(self) -> Variant:
        return variant(self.game_type)

    def current(self) -> Optional[str]:
        if self.status != "active":
            return None
        return self.order[self.index] if 0 <= self.index < len(self.order) else None

    def pending_for(self, faction: str) -> List[Proposal]:
        return [p for p in self.proposals if p.to_faction == faction and p.status == "pending"]

    def proposal(self, pid: int) -> Optional[Proposal]:
        return next((p for p in self.proposals if p.id == pid), None)


def _active(s: DiplomacyState) -> None:
    if s.status != "active":
        raise RuleError("Diplomacy phase is not active")


def _idx(f: str, order_: List[str]) -> int:
    return order_.index(f) if f in order_ else -1


def _complete(s: DiplomacyState) -> List[Event]:
    s.status = "completed"
    return [Event("diplomacy_phase_completed", {"turn": s.turn})]


def _auto_complete(s: DiplomacyState) -> List[Event]:
    """Outside TM, the phase ends by itself when the last faction is the
    proposer and has nothing left to answer."""
    if s.status != "active" or s.variant.last_closes:
        return []
    if s.index != len(s.order) - 1 or s.pending_for(s.order[-1]):
        return []
    return _complete(s)


def propose(s: DiplomacyState, actor: Actor, from_faction: str, to_faction: str, text: str) -> List[Event]:
    """The current proposer offers a deal to a faction later in the order (or,
    in TM, announces one with itself, accepted at once). The new proposal is
    the last of s.proposals; the adapter gives it its id."""
    _active(s)
    from_f, to_f = from_faction.strip().lower(), to_faction.strip().lower()
    if from_f not in s.order:
        raise RuleError(f"Invalid from_faction: {from_f}")
    if to_f not in s.order:
        raise RuleError(f"Invalid to_faction: {to_f}")
    self_announce = from_f == to_f
    if self_announce and not s.variant.self_announce:
        raise RuleError("Cannot propose to yourself")
    current = s.current()
    if from_f != current:
        raise RuleError(f"It is currently {current}'s round, not {from_f}'s")
    if from_f not in actor.factions:
        raise RuleError(f"You do not control {from_f}", 403)
    if not self_announce and _idx(to_f, s.order) <= _idx(from_f, s.order):
        raise RuleError(f"Cannot propose to {to_f}: must be a faction later in the order")
    if s.pending_for(from_f):
        raise RuleError("You must respond to all pending proposals targeted at you before proposing")
    p = Proposal(None, from_f, to_f, text.strip(), "accepted" if self_announce else "pending")
    s.proposals.append(p)
    return [Event("diplomacy_self_announce" if self_announce else "diplomacy_proposal_sent",
                  {"from_faction": from_f, "to_faction": to_f, "text": p.text, "proposal_id": None})]


def respond(s: DiplomacyState, actor: Actor, proposal_id: int, accept: bool) -> List[Event]:
    """The target answers a proposal, in its own round."""
    _active(s)
    p = s.proposal(proposal_id)
    if p is None:
        raise RuleError("Proposal not found in this phase", 404)
    if p.status != "pending":
        raise RuleError(f"Proposal is already {p.status}")
    if p.to_faction not in actor.factions:
        raise RuleError(f"You do not control {p.to_faction}", 403)
    current = s.current()
    if p.to_faction != current:
        raise RuleError(f"You can only respond to proposals when it is {p.to_faction}'s diplomatic round (currently {current})")
    p.status = "accepted" if accept else "declined"
    events = [Event("diplomacy_proposal_accepted" if accept else "diplomacy_proposal_declined",
                    {"from_faction": p.from_faction, "to_faction": p.to_faction, "text": p.text, "proposal_id": p.id})]
    return events + _auto_complete(s)


def end_round(s: DiplomacyState, actor: Actor) -> List[Event]:
    """The current proposer, everything answered, hands over to the next."""
    _active(s)
    current = s.current()
    if current is None:
        raise RuleError("No current proposer")
    if current not in actor.factions:
        raise RuleError(f"Only the current proposer ({current}) can end the round", 403)
    if s.pending_for(current):
        raise RuleError("You must respond to all incoming proposals before ending the round")
    is_last = s.index >= len(s.order) - 1
    if is_last and not s.variant.last_closes:
        raise RuleError("The last faction does not end its own round — the phase ends automatically "
                        "when all incoming proposals are answered.")
    events = [Event("diplomacy_round_ended", {"faction": current, "turn": s.turn})]
    if is_last:
        return events + _complete(s)
    s.index += 1
    return events + _auto_complete(s)


def mod_add(s: DiplomacyState, actor: Actor, from_faction: str, to_faction: str, text: str) -> List[Event]:
    """The moderator binds a deal at once (accepted), to correct the record."""
    if not actor.moderator:
        raise RuleError("Only the moderator can add proposals", 403)
    from_f, to_f = from_faction.strip().lower(), to_faction.strip().lower()
    if from_f not in s.order or to_f not in s.order or from_f == to_f:
        raise RuleError("Invalid faction pair")
    p = Proposal(None, from_f, to_f, text.strip(), "accepted", mod_added=True)
    s.proposals.append(p)
    return [Event("diplomacy_proposal_added_by_mod",
                  {"from_faction": from_f, "to_faction": to_f, "text": p.text, "proposal_id": None})]


def mod_edit(p: Proposal, actor: Actor, text: str) -> List[Event]:
    """The moderator rewrites a proposal's text (any phase, any turn)."""
    if not actor.moderator:
        raise RuleError("Only the moderator can edit proposals", 403)
    old, new = p.text, text.strip()
    if old == new:
        return []
    p.text, p.mod_edited = new, True
    return [Event("diplomacy_proposal_edited_by_mod",
                  {"from_faction": p.from_faction, "to_faction": p.to_faction,
                   "old_text": old, "new_text": new, "proposal_id": p.id})]

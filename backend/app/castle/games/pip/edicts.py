"""PIP Edicts: the rules' decisions, apart from the routes.

Each of the five majors commits one card as their edict. Once all have, they
resolve in a fixed order: first the two cancel cards played as edicts, Holy
Prayer (PIP-010) then Witchcraft (PIP-024), whatever their CP; each must cancel
one still-unresolved edict, and Witchcraft may instead undo the cancellation
Holy Prayer made. Then the other edicts, highest CP first, ties to the reverse
of the impulse order (the Papacy wins a tie).

Like the TM Headlines, the Edicts keep their state in their own rows and play
each edict through the card engine (the Action Phase, PR 9), so the routes
(castle/routers/edicts.py) keep the orchestration and take every decision
here, without the database.
"""
from typing import Dict, Iterable, List, Optional, Tuple

IMPULSE_ORDER = ["seljuk", "byzantium", "hre", "normandy", "papacy"]
CANCEL_CARD_ORDER = ["PIP-010", "PIP-024"]   # Holy Prayer, then Witchcraft
HOLY_PRAYER = "PIP-010"
WITCHCRAFT = "PIP-024"


def edict_cp(ops_value_headline: Optional[int], ops_value: Optional[int]) -> int:
    if ops_value_headline is not None:
        return ops_value_headline
    return ops_value or 0


def reverse_impulse_index(faction: Optional[str]) -> int:
    """Lower = resolves earlier on a tie (Papacy first)."""
    try:
        return len(IMPULSE_ORDER) - 1 - IMPULSE_ORDER.index(faction or "")
    except ValueError:
        return 99


def is_cancel(natural_id: Optional[str]) -> bool:
    return natural_id in CANCEL_CARD_ORDER


def resolution_order(entries: Iterable[Tuple[object, Optional[str], int, Optional[str]]]) -> List[object]:
    """entries: (key, card natural id, CP, faction). The keys in the order
    they resolve: the cancel cards first (Holy Prayer, Witchcraft), then the
    rest by CP, highest first, ties to the reverse impulse order."""
    entries = list(entries)
    cancels = sorted((e for e in entries if is_cancel(e[1])), key=lambda e: CANCEL_CARD_ORDER.index(e[1]))
    normals = sorted((e for e in entries if not is_cancel(e[1])),
                     key=lambda e: (-(e[2] or 0), reverse_impulse_index(e[3])))
    return [e[0] for e in cancels + normals]


def expected_players(factions: Iterable[Optional[str]]) -> int:
    return len([f for f in factions if f and f != "moderator"])


def submission_problem(*, in_my_hand: bool, deck_type: str) -> Optional[str]:
    if not in_my_hand:
        return "The edict card must be in your hand"
    if deck_type != "main":
        return "The edict must come from the main deck"
    return None


def step_problem(kind: str, current_is_cancel: bool) -> Optional[str]:
    """kind: 'cancel' (a cancel card acts) or 'edict' (an edict is played or discarded)."""
    if kind == "cancel" and not current_is_cancel:
        return "The current edict is not a cancel card"
    if kind == "edict" and current_is_cancel:
        return "The current step is a cancel card"
    return None


def next_step(played: bool, cancelled: bool) -> str:
    """For the submission now current: 'advance' past one already resolved,
    'dispose' of a cancelled one (discarded, no effect), or 'wait' for its
    owner."""
    if played:
        return "advance"
    if cancelled:
        return "dispose"
    return "wait"


def cancel(extra_state: dict, card_nid: str, current_id: int, subs: Dict[int, Tuple[bool, bool]],
           target_id: Optional[int], restore: bool) -> Tuple[int, bool, dict]:
    """The current cancel card acts. subs: {submission id: (cancelled, played)}.
    Returns (the submission it acts on, its new 'cancelled', the new extra_state);
    ValueError with the players' message when it may not."""
    es = dict(extra_state or {})
    if restore:
        if card_nid != WITCHCRAFT:
            raise ValueError("Only Witchcraft can undo a cancellation")
        tgt = es.get("holy_prayer_target")
        if tgt not in subs or not subs[tgt][0]:
            raise ValueError("There is no Holy Prayer cancellation to undo")
        es["witchcraft_restored"] = tgt
        return tgt, False, es
    if target_id not in subs or target_id == current_id:
        raise ValueError("Choose another edict to cancel")
    # A cancel card may cancel ANY other still-unresolved edict, including the
    # other cancel card (Holy Prayer and Witchcraft cancel each other).
    cancelled, played = subs[target_id]
    if cancelled or played:
        raise ValueError("That edict is no longer available to cancel")
    if card_nid == HOLY_PRAYER:
        es["holy_prayer_target"] = target_id
    return target_id, True, es

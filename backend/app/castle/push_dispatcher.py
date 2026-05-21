"""
Castle push dispatcher.

Called from `_append_log` after every action log insert. Sends a Web Push
notification to every other player in the game who has push_castle_enabled=True
and at least one registered subscription.

Failures are swallowed — push must never break gameplay.
"""
import logging
from typing import Optional

from sqlalchemy.orm import Session

from .. import models as his_models
from ..push_utils import send_push_to_user, is_configured
from . import models as castle_models

logger = logging.getLogger(__name__)


# Action-type → short, human-readable description.
# Mirrors frontend formatLogEntry() for the action types that matter most.
# Falls back to a humanized action_type for anything not listed.
def _fac(s):
    return f"[{(s or '?').upper()}]" if s else ""


def _describe(action_type: str, data: dict, actor: str) -> str:
    d = data or {}
    fac = _fac(d.get("faction"))
    tag = f"{fac} " if fac else ""

    if action_type == "message":
        text = (d.get("text") or "").strip()
        return f"💬 {actor}: {text[:120]}"

    if action_type == "dice_roll":
        results = d.get("results") or []
        total = d.get("total")
        comment = (d.get("comment") or "").strip()
        roll_str = ", ".join(str(r) for r in results) if results else "?"
        base = f"{tag}{actor} rolled: {roll_str}"
        if total is not None and len(results) > 1:
            base += f" (total {total})"
        if comment:
            base += f" — {comment}"
        return base

    if action_type == "play_ops":
        card = d.get("card_name") or "a card"
        ops  = d.get("ops_used")
        ops_str = f" ({ops} ops)" if ops is not None else ""
        notes = d.get("notes")
        note_str = f" — {notes}" if notes else ""
        return f"{tag}played as ops: {card}{ops_str}{note_str}"

    if action_type == "play_event":
        card = d.get("card_name") or "an event"
        is_mand = d.get("card_type") == "mandatory"
        label = "played MANDATORY event & ops" if is_mand else "played event"
        ops = d.get("ops_used")
        ops_str = f" ({ops} ops)" if ops is not None else ""
        return f"{tag}{label}: {card}{ops_str}"

    if action_type == "draw_card":
        deck = d.get("deck_type") or ""
        item = "treasure" if deck == "treasures" else "card"
        return f"{tag}drew a {item}"

    if action_type == "discard_from_hand":
        card = d.get("card_name") or "a card"
        return f"{tag}discarded: {card}"

    if action_type == "variables_updated":
        parts = []
        old_vp = d.get("old_vp") or {}
        for fc, vp in (d.get("vp") or {}).items():
            prev = f"{old_vp[fc]} → " if old_vp.get(fc) is not None else ""
            parts.append(f"{fc.upper()} VP: {prev}{vp}")
        old_hs = d.get("old_hand_sizes") or {}
        for fc, sz in (d.get("hand_sizes") or {}).items():
            prev = f"{old_hs[fc]} → " if old_hs.get(fc) is not None else ""
            parts.append(f"{fc.upper()} hand: {prev}{sz}")
        for k, v in (d.get("game_variables") or {}).items():
            if k == "catholic_league":
                parts.append(f"Catholic League: {'activated' if v else 'deactivated'}")
            elif k == "philippines_conquered":
                parts.append(f"Philippines: {'conquered' if v else 'not conquered'}")
            elif k == "protestant_spaces":
                old = (d.get("old_game_variables") or {}).get(k)
                prev = f"{old} → " if old is not None else ""
                parts.append(f"Protestant spaces: {prev}{v}")
            else:
                parts.append(f"{k.replace('_', ' ')}: {v}")
        actor_tag = fac or "[MOD]"
        return f"{actor_tag} " + (" · ".join(parts) if parts else "updated variables")

    if action_type == "turn_started":
        return f"── Turn {d.get('turn', '?')} started ──"
    if action_type == "game_started":
        return "Game started"
    if action_type == "game_completed":
        return f"Game completed after {d.get('turns_played', '?')} turns"
    if action_type == "player_passed":
        auto = " (auto — empty hand)" if d.get("auto") else ""
        return f"{tag}passed their turn{auto}"
    if action_type == "player_unpass":
        return f"{tag}resumed their turn"
    if action_type == "resolve_active_event":
        card = d.get("card_name") or "active event"
        return f"Active event resolved: {card} → {d.get('final_state', '?')}"
    if action_type == "give_card":
        item = "treasure" if d.get("is_treasure") else "card"
        return f"{_fac(d.get('from_faction'))} gave a {item} to {_fac(d.get('to_faction'))}"
    if action_type == "show_cards":
        return f"{_fac(d.get('from_faction'))} privately showed {d.get('count', '?')} card(s)"
    if action_type == "player_replaced":
        return f"[MOD] replaced player in {fac}: {d.get('old_user_name', '?')} → {d.get('new_user_name', '?')}"
    if action_type == "moderator_added":
        return f"[MOD] {d.get('new_user_name', '?')} added as moderator"
    if action_type == "game_renamed":
        return f"[MOD] renamed the table"
    if action_type == "hre_preference_set":
        return "[HRE] set religious preference (secret)"
    if action_type == "hre_preference_revealed":
        return f"[HRE] religious preference revealed: {d.get('preference', '?')}"

    # Fallback
    return f"{tag}{actor} — {action_type.replace('_', ' ')}"


def dispatch_castle_push(
    db: Session,
    game: castle_models.CastleGame,
    entry: castle_models.CastleActionLog,
    actor_user_id: Optional[int],
) -> None:
    if not is_configured():
        logger.debug("Push not configured, skipping dispatch")
        return
    try:
        title = f"CASTLE — {game.name}"
        body  = _describe(entry.action_type, entry.action_data or {}, entry.user_name or "Someone")
        url   = f"/castle/games/{game.id}"

        # Targets: every player+moderator in the game with a user_id,
        # except the actor. Opt-in is implicit: only users with a registered
        # push subscription will actually receive anything (handled inside
        # send_push_to_user).
        target_user_ids = set()
        for p in game.players:
            if p.user_id and p.user_id != actor_user_id and p.faction:
                target_user_ids.add(p.user_id)

        logger.info(
            "CASTLE push dispatch: game=%s type=%s actor=%s targets=%s body=%r",
            game.id, entry.action_type, actor_user_id, sorted(target_user_ids), body[:80],
        )

        if not target_user_ids:
            return

        for uid in target_user_ids:
            try:
                delivered = send_push_to_user(db, uid, title=title, body=body, url=url)
                logger.info("  → user_id=%s delivered=%s", uid, delivered)
            except Exception as e:
                logger.warning("CASTLE push to user_id=%s failed: %s", uid, e)
    except Exception as e:
        logger.exception("CASTLE push dispatcher crashed (swallowed): %s", e)

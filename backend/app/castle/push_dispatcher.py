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


# Action-type → short, human-readable description (faction-anonymized).
# Falls back to a humanized action_type for anything not listed.
def _describe(action_type: str, data: dict, actor: str) -> str:
    d = data or {}
    fac = (d.get("faction") or "").upper()
    tag = f"[{fac}] " if fac else ""

    table = {
        "game_started":     lambda: "Game started",
        "game_completed":   lambda: f"Game completed after {d.get('turns_played', '?')} turns",
        "turn_started":     lambda: f"── Turn {d.get('turn', '?')} started ──",
        "draw_card":        lambda: f"{tag}{actor} drew a card",
        "play_ops":         lambda: f"{tag}played a card as ops ({d.get('ops_used', '?')} ops)",
        "play_event":       lambda: f"{tag}played an event",
        "discard_from_hand":lambda: f"{tag}discarded a card",
        "give_card":        lambda: f"[{(d.get('from_faction') or '?').upper()}] gave a card to [{(d.get('to_faction') or '?').upper()}]",
        "show_cards":       lambda: f"[{(d.get('from_faction') or '?').upper()}] privately showed cards",
        "player_passed":    lambda: f"{tag}passed their turn",
        "player_unpass":    lambda: f"{tag}resumed their turn",
        "resolve_active_event": lambda: f"Active event resolved",
        "dice_roll":        lambda: f"{actor} rolled dice: {d.get('result', '?')}",
        "message":          lambda: f"💬 {actor}: {(d.get('text') or '').strip()[:120]}",
        "variables_updated":lambda: f"{actor} updated game variables",
        "player_replaced":  lambda: f"[MOD] replaced player in [{(d.get('faction') or '?').upper()}]",
        "moderator_added":  lambda: "[MOD] new moderator assigned",
        "game_renamed":     lambda: f"[MOD] renamed the table",
        "hre_preference_set":     lambda: "[HRE] set religious preference (secret)",
        "hre_preference_revealed":lambda: f"[HRE] religious preference revealed: {d.get('preference', '?')}",
    }
    builder = table.get(action_type)
    if builder:
        try:
            return builder()
        except Exception:
            pass
    # Fallback: humanize the action_type
    return f"{tag}{actor} — {action_type.replace('_', ' ')}"


def dispatch_castle_push(
    db: Session,
    game: castle_models.CastleGame,
    entry: castle_models.CastleActionLog,
    actor_user_id: Optional[int],
) -> None:
    if not is_configured():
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
        if not target_user_ids:
            return

        for uid in target_user_ids:
            try:
                send_push_to_user(db, uid, title=title, body=body, url=url)
            except Exception as e:
                logger.warning("CASTLE push to user_id=%s failed: %s", uid, e)
    except Exception as e:
        logger.exception("CASTLE push dispatcher crashed (swallowed): %s", e)

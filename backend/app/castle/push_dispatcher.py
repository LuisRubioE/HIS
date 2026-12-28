"""
Castle push dispatcher.

Called from `_append_log` and `deck_engine._log` after every action log insert.
What the notifications say; when they go, to whom and how many: push_queue.py.

The notification body mirrors the in-game journal (frontend formatLogEntry +
the special-cased dice_roll / message renders). Plain-text only — push bodies
are shown by the OS, no HTML.

Each player gets it in the language of their account (app/i18n.py); the journal
stays as it is, in English.

Failures are swallowed — push must never break gameplay.
"""
import logging
import re
from typing import Optional

from sqlalchemy.orm import Session

from .. import i18n
from ..push_utils import is_configured
from . import models as castle_models, push_lines, push_queue

logger = logging.getLogger(__name__)


def _fac(s) -> str:
    return f"[{(s or '').upper()}]" if s else ""


def _loot_item_label(deck_type: Optional[str]) -> str:
    """Human word for the kind of card kept in a loot box, by deck_type.
    VQ loot holds treasures; TM naos hold naval resources. Historical
    log entries without a deck_type field fall back to 'card'."""
    if deck_type == "treasures": return "treasure"
    if deck_type == "naval":     return "naval resource"
    if deck_type == "caravan":   return "caravan resource"
    return "card"


_FROM = {"in_deck": " (from the deck)", "discarded": " (from the discard pile)"}


def _person(key) -> str:
    """A ruler's or a pope's key as a name: "charles_viii", Charles VIII."""
    if key in ("joao_ii", "chwm"):
        return "João II" if key == "joao_ii" else "CHWM"
    small = ("of", "the", "de", "el")
    return " ".join(w.upper() if re.fullmatch(r"[ivx]+", w) else w if i and w in small else w.capitalize()
                    for i, w in enumerate(str(key).split("_"))) if key else "?"


def _note(d: dict, own=str) -> str:
    n = (d.get("notes") or "").strip()
    return f" — {own(n)}" if n else ""


def _describe(action_type: str, data: dict, actor: str, own=str) -> str:
    """The body, in English. `own` gets what a person wrote (a message, a note, a
    name), so that a translation can leave it alone."""
    d = data or {}
    fac = _fac(d.get("faction"))

    # ── Special renders (handled outside formatLogEntry in the frontend) ─────
    if action_type == "message":
        text = (d.get("text") or "").strip()
        who = fac or f"[{own(actor)}]"
        return f"💬 {who}{(': ' + own(text[:140])) if text else ''}"

    if action_type == "dice_roll":
        who = fac or f"[{own(actor)}]"
        sides = d.get("sides", "?")
        count = d.get("count", "?")
        results = d.get("results") or []
        comment = (d.get("comment") or "").strip()
        res_str = ", ".join(str(r) for r in results) if results else "?"
        base = f"{who} rolled {count}d{sides}: {res_str}"
        if comment:
            base += f" — {own(comment)}"
        return base

    # ── Game lifecycle ───────────────────────────────────────────────────────
    if action_type == "game_created":
        return "Game created"
    if action_type == "game_started":
        return f"Game started — {d.get('player_count', '?')} players, {d.get('initial_deck_size', '?')} cards in deck"
    if action_type == "game_completed":
        return f"Game completed after {d.get('turns_played', '?')} turns"
    if action_type == "cos_victory":
        who = _fac(d.get("power"))
        return f"🏆 {who + ' wins' if who else 'Victory to settle'}: {d.get('how') or '?'}"
    if action_type == "turn_started":
        return f"── Turn {d.get('turn', '?')} started ──"

    # ── Cards / deck ─────────────────────────────────────────────────────────
    if action_type == "home_card_dealt":
        suffix = " (transferred)" if d.get("transferred") else ""
        return f"{fac} received HC: {d.get('card_name', '?')}{suffix}"
    if action_type == "initial_resource_dealt":
        dt = d.get("deck_type", "?")
        return f"{fac} received starting {dt} resource: {d.get('card_name', '?')}"
    if action_type == "initial_resource_unavailable":
        dt = d.get("deck_type", "?")
        return f"{fac} could not be dealt a starting {dt} resource (none available)"
    # Legacy events (pre-rename): keep formatting older logs readable.
    if action_type == "initial_naval_dealt":
        return f"{fac} received starting naval resource: {d.get('card_name', '?')}"
    if action_type == "initial_naval_unavailable":
        return f"{fac} could not be dealt a starting naval resource (none available)"
    if action_type == "tm_card_starts_active":
        return f"🚩 {d.get('card_natural_id', '')} {d.get('card_name', '?')} starts the game ACTIVE"
    if action_type == "tm_starts_active_missing":
        return f"⚠️ {d.get('card_natural_id', '')} is flagged to start active but is not present in the deck"
    if action_type == "forced_card_played":
        from_state = d.get("from_state", "?")
        from_fac = d.get("from_faction")
        suffix = f" (from {from_fac.upper()}'s hand)" if from_state == "in_hand" and from_fac else _FROM.get(from_state, "")
        return f"⚡ Forced: {d.get('card_natural_id', '')} {d.get('card_name', '?')} → removed{suffix}"
    if action_type == "tm_algiers_interrupt":
        return "⛔ End Turn halted — Muslim must play 6 CP before the turn can advance"
    if action_type == "boabdil_skipped":
        return f"{fac or '[?]'} declined to trigger TM-025 Boabdil this winter"
    if action_type == "conditional_succession_pending":
        card = d.get("card_natural_id", "?")
        return f"👑 {card} played — awaiting {fac}'s condition check"
    if action_type == "conditional_succession_declined":
        card = d.get("card_natural_id", "?")
        return f"👑 {fac} confirmed {card}'s condition is not met — ruler unchanged"

    # ── Headlines phase (TM only) ─────────────────────────────────────────────
    if action_type == "headlines_phase_started":
        return f"📰 Headlines phase started — turn {d.get('turn', '?')}"
    if action_type == "headlines_submission":
        verb = "updated" if d.get("updated") else "submitted"
        return f"📰 {fac} {verb} their Headline + Support"
    if action_type == "headlines_revealed":
        rows = d.get("order") or []
        lines = [
            f"  #{r.get('rank', '?')} {(r.get('faction') or '').upper()}: {r.get('headline_card_name', '?')}"
            f" · {r.get('support_card_name', '?')} ({r.get('support_cp', '?')} CP)"
            for r in rows
        ]
        return "📰 Headlines revealed\n" + "\n".join(lines)
    if action_type == "headlines_rank1_bonus":
        return f"🎉 {_fac(d.get('faction'))} {d.get('message', '')}"
    if action_type == "headlines_rank2_dice":
        return (f"🎲 Rank #2 ({_fac(d.get('faction'))}) d6 = {d.get('result', '?')} — "
                f"{d.get('message', '')}")
    if action_type == "headlines_rank_played":
        return f"📰 Rank #{d.get('rank', '?')} {_fac(d.get('faction'))} played their headline"
    if action_type == "headlines_rank4_prompt":
        return f"📰 Rank #4 ({_fac(d.get('faction'))}) {d.get('message', '')}"
    if action_type == "headlines_minor_power_picked":
        return (f"🏰 {_fac(d.get('faction'))} placed 1 influence on "
                f"{str(d.get('minor_power', '')).upper()}")
    if action_type == "headlines_phase_completed":
        return f"📰 Headlines phase completed — turn {d.get('turn', '?')}"

    # ── Draw CP resource ──────────────────────────────────────────────────────
    if action_type == "draw_cp_resource":
        skip_count = len(d.get("skipped") or [])
        skip_str = f" (skipped {skip_count}×0CP)" if skip_count else ""
        return f"⚓ {fac} drew a CP resource to hand{skip_str}"
    if action_type == "draw_cp_resource_skip":
        return f"⚓ {fac} revealed 0-CP naval: {d.get('card_name', '?')} (returned to deck)"
    if action_type == "draw_cp_resource_failed":
        return f"⚓ {fac} tried to draw a CP resource but none found"
    if action_type == "draw_naval_to_loot":
        return f"⚓ {fac} drew a random naval resource into their loot"

    # ── Colonies / Caravans ──────────────────────────────────────────────────
    if action_type == "colony_owner_changed":
        c = d.get("colony", "?").replace("_", " ").title()
        actor_fac = _fac(d.get("actor_faction") or d.get("new_owner"))
        return f"🏝 {actor_fac} changed {c} owner: {_fac(d.get('old_owner'))} → {_fac(d.get('new_owner'))}"
    if action_type == "colony_refill":
        c = d.get("colony", "?").replace("_", " ").title()
        if d.get("auto"):
            owner = _fac(d.get("owner_faction") or d.get("faction"))
            return f"🏝 [AUTO] refilled {c} for {owner}"
        return f"🏝 {_fac(d.get('faction'))} refilled a resource in {c}"
    if action_type == "colony_take_to_hand":
        c = d.get("colony", "?").replace("_", " ").title()
        return f"🏝 {_fac(d.get('faction'))} took resource from {c} to hand"
    if action_type == "colony_discard":
        c = d.get("colony", "?").replace("_", " ").title()
        return f"🏝 {_fac(d.get('faction'))} discarded resource from {c}"
    if action_type == "colony_send_to_loot":
        c = d.get("colony", "?").replace("_", " ").title()
        return f"🏝 {_fac(d.get('faction'))} sent resource from {c} to {_fac(d.get('target_faction'))}'s loot"
    if action_type == "caravan_send_to_hand":
        c = d.get("colony", "?").replace("_", " ").title()
        return f"🐫 {_fac(d.get('faction'))} sent caravan from {c} to {_fac(d.get('target_faction'))}'s hand"
    if action_type in ("ocean_random_to_hand", "ocean_random_discard", "ocean_random_to_loot"):
        c = d.get("colony", "?").replace("_", " ").title()
        ocean = d.get("ocean", "?")
        if "to_hand" in action_type:
            return f"🌊 {_fac(d.get('faction'))} took random resource from {ocean} ({c})"
        elif "discard" in action_type:
            return f"🌊 {_fac(d.get('faction'))} discarded random resource from {ocean} ({c})"
        else:
            return f"🌊 {_fac(d.get('faction'))} sent random from {ocean} ({c}) to {_fac(d.get('target_faction'))}'s loot"
    if action_type == "cards_dealt":
        drawn = d.get("drawn") or {}
        parts = [f"{k.upper()} ×{v}" for k, v in drawn.items()]
        return "Cards dealt: " + (", ".join(parts) if parts else "?")
    if action_type == "card_entered_deck":
        return f"Card entered deck: {d.get('card_name', '?')} ({d.get('deck_type', '?')})"
    if action_type == "draw_card":
        dt = d.get("deck_type")
        if dt == "treasures":   item = "treasure"
        elif dt == "naval":     item = "naval resource"
        elif dt == "caravan":   item = "caravan resource"
        else:                   item = "card"
        return f"{fac} drew a {item}"
    if action_type == "play_ops":
        card = d.get("card_name") or "a card"
        ops = d.get("ops_used", "?")
        return f"{fac} played as ops: {card} ({ops} ops){_note(d, own)}"
    if action_type == "play_event":
        is_mand = d.get("card_type") == "mandatory"
        label = "played MANDATORY event & ops" if is_mand else "played event"
        card = d.get("card_name", "?")
        ops = d.get("ops_used")
        ops_str = f" ({ops} ops)" if ops is not None else ""
        return f"{fac} {label}: {card}{ops_str}{_note(d, own)}"
    if action_type == "discard_from_hand":
        return f"{fac} discarded: {d.get('card_name', '?')}{_note(d, own)}"
    if action_type == "tm_hc_auto_discarded":
        card = d.get("card_name", "?")
        return f"🃏 [AUTO] discarded {fac}'s 3rd HC ({card}) — 2 HC/turn limit"
    if action_type == "auto_heal_orphan_card":
        card = d.get("card_name", "?")
        return f"🩹 [AUTO] returned {card} to {fac}'s hand (orphaned committed card)"
    if action_type == "random_discard":
        return f"{fac} randomly discarded: {d.get('card_name', '?')}"
    if action_type == "retrieve_from_discard":
        is_hc = d.get("from_pile") == "hc_discarded"
        if is_hc:
            return f"{fac} retrieved a home card from the HC discard pile"
        pile = f"{d.get('deck_type', '?')} discard pile"
        return f"{fac} retrieved {d.get('card_name', '?')} from the {pile}"
    if action_type == "card_returned_to_deck":
        item = "treasure" if d.get("deck_type") == "treasures" else "card"
        return f"{fac} returned a {item} to the deck"
    if action_type == "secret_discard_hc":
        return f"{fac} secretly discarded an HC"
    if action_type == "give_card":
        dt = d.get("deck_type")
        if dt == "treasures" or d.get("is_treasure"):
            item = "treasure"
        elif dt == "naval":
            item = "naval resource"
        elif dt == "caravan":
            item = "caravan resource"
        else:
            item = "card"
        from_f = _fac(d.get("from_faction"))
        to_f = _fac(d.get("to_faction"))
        verb = f"gave a random {item}" if d.get("random") else f"gave a specific {item}"
        return f"{from_f} {verb} to {to_f}{_note(d, own)}"
    if action_type == "show_cards":
        item_type = d.get("item_type")
        item = ("treasure(s)" if item_type == "treasure"
                else "card(s)/treasure(s)" if item_type == "mixed"
                else "card(s)")
        how = " (full hand)" if d.get("show_type") == "hand" else ""
        return f"{_fac(d.get('from_faction'))} privately showed {d.get('count', '?')} {item}{how}{_note(d, own)}"

    # ── Turn flow / events ───────────────────────────────────────────────────
    if action_type == "player_passed":
        if d.get("auto"):
            return f"[AUTO] passed {fac}'s turn (empty hand)"
        if d.get("once"):
            return f"{fac} passes this impulse"
        return f"{fac} passed their turn"
    if action_type == "tm_impulse_done":
        nxt = _fac(d.get("next"))
        if d.get("granted"):
            return f"{fac} ends the CP the event gave · {nxt} goes on with its impulse"
        return f"{fac} ends its impulse · {nxt + ' is up next' if nxt else 'everybody has passed'}"
    if action_type == "tm_passage_asked":
        return f"{_fac(d.get('asker'))} asks {', '.join(_fac(h) for h in d.get('holders') or [])} for passage through {d.get('name', '?')}"
    if action_type == "tm_passage_answered":
        return (f"{_fac(d.get('by'))} {'grants' if d.get('yes') else 'refuses'} {_fac(d.get('asker'))} "
                f"passage through {d.get('name', '?')}")
    if action_type == "tm_action_phase_over":
        return "Every player has passed in a row: the Action Phase is over"
    if action_type == "player_unpass":
        return f"{fac} resumed their turn"
    if action_type == "resolve_active_event":
        return f"Active event resolved: {d.get('card_name', '?')} → {d.get('final_state', '?')}{_note(d, own)}"

    # ── Moderation / admin ───────────────────────────────────────────────────
    if action_type == "player_replaced":
        return f"[MOD] replaced {fac} player: {own(d.get('old_user_name', '?'))} → {own(d.get('new_user_name', '?'))}"
    if action_type == "game_renamed":
        return f"[MOD] renamed the table: \"{own(d.get('old_name', ''))}\" → \"{own(d.get('new_name', ''))}\""
    if action_type == "game_restored":
        return "[ADMIN] restored this game from the trash"
    if action_type == "moderator_added":
        return f"[MOD] added {own(d.get('new_user_name', '?'))} as the moderator"
    if action_type == "admin_move_card":
        ff = f" ({d.get('from_faction', '').upper()})" if d.get("from_faction") else ""
        tf = f" ({d.get('to_faction', '').upper()})" if d.get("to_faction") else ""
        return f"[MOD] moved a card: {d.get('from_state', '?')}{ff} → {d.get('to_state', '?')}{tf}"
    if action_type == "deck_reshuffled":
        if d.get("reason") == "nostradamus":
            return "Deck reshuffled (Nostradamus — unchosen cards returned)"
        dt = d.get("deck_type")
        dt_str = f"{dt} " if dt and dt != "all" else ""
        return f"[MOD] {dt_str}deck reshuffled"

    # ── Grand Vizier ─────────────────────────────────────────────────────────
    if action_type == "grand_vizier_pending":
        return f"{fac} played {d.get('card_natural_id', '')} — awaiting [OTTOMAN]'s Grand Vizier response"
    if action_type == "grand_vizier_used":
        return f"[OTTOMAN] used VQ-001 Grand Vizier to cancel {d.get('cancelled_card', '')} (played by {_fac(d.get('cancelled_faction'))})"
    if action_type == "grand_vizier_declined":
        return f"[OTTOMAN] declined to use Grand Vizier — {d.get('cancelled_card', '')} resolves"

    # ── Variables / VP / hand sizes ──────────────────────────────────────────
    if action_type == "variables_updated":
        parts = []
        gv = d.get("game_variables") or {}
        old_gv = d.get("old_game_variables") or {}
        for k, v in gv.items():
            if k == "ruler_modifiers":
                continue  # internal per-turn state; has its own messages
            if k == "catholic_league":
                parts.append(f"Catholic League: {'activated' if v else 'deactivated'}")
            elif k == "philippines_conquered":
                parts.append(f"Philippines: {'conquered' if v else 'not conquered'}")
            elif k == "protestant_spaces":
                prev = f"{old_gv[k]} → " if old_gv.get(k) is not None else ""
                parts.append(f"Protestant spaces: {prev}{v}")
            elif k == "hre_preference":
                parts.append(f"HRE preference: {v}")
            elif k == "papacy_ally":
                prev = f"{old_gv[k]} → " if old_gv.get(k) is not None else ""
                parts.append(f"Papacy ally: {prev}{v}")
            else:
                prev = f"{old_gv[k]} → " if old_gv.get(k) is not None else ""
                parts.append(f"{k.replace('_', ' ')}: {prev}{v}")
        old_vp = d.get("old_vp") or {}
        for fc, vp in (d.get("vp") or {}).items():
            prev = f"{old_vp[fc]} → " if old_vp.get(fc) is not None else ""
            parts.append(f"{fc.upper()} VP: {prev}{vp}")
        old_hs = d.get("old_hand_sizes") or {}
        for fc, sz in (d.get("hand_sizes") or {}).items():
            prev = f"{old_hs[fc]} → " if old_hs.get(fc) is not None else ""
            parts.append(f"{fc.upper()} hand size: {prev}{sz}")
        actor_tag = fac or "[MOD]"
        return f"{actor_tag} {' · '.join(parts) if parts else 'variables updated'}"

    # ── HRE preference ───────────────────────────────────────────────────────
    if action_type == "hre_preference_set":
        return "[HRE] set their religious preference (secret)"
    if action_type == "hre_preference_revealed":
        return f"[HRE] revealed religious preference: {d.get('preference', '?')}"

    # ── Treasure boards (Portugal / Spain) ───────────────────────────────────
    if action_type == "board_treasures_dealt":
        return f"{fac} received {d.get('count', '?')} board treasure(s) (not revealed)"
    if action_type == "pt_board_dealt":
        return f"Portuguese board received {d.get('count', '?')} treasure(s) (not revealed)"
    if action_type == "pt_board_steal":
        return f"{fac} stole a treasure from the Portuguese board"
    if action_type == "pt_board_steal_loot":
        return f"{fac} stole a treasure from Portuguese board to their loot"
    if action_type == "pt_board_discard":
        name = d.get("card_name")
        suffix = f": {name}" if name else ""
        return f"{fac} discarded a random treasure from the Portuguese board{suffix}"
    if action_type == "pt_board_discard_all":
        names = d.get("card_names") or []
        suffix = (": " + ", ".join(names)) if names else ""
        return f"{fac} discarded ALL treasures from the Portuguese board ({d.get('count', '?')}){suffix}"
    if action_type == "pt_board_fill":
        return f"{fac} filled Portuguese board with 1 treasure from the deck"
    if action_type == "pt_board_refill":
        n = d.get("count", "?")
        plural = "" if n == 1 else "s"
        return f"[MOD] refilled the Portuguese board (+{n} treasure{plural}, target {d.get('target', 3)})"
    if action_type == "pt_board_end_turn_clear":
        names = d.get("card_names") or []
        suffix = (": " + ", ".join(names)) if names else ""
        return f"End of turn: Portuguese board discarded ({d.get('count', '?')}){suffix}"
    if action_type == "pt_board_end_turn_refill":
        return f"End of turn: Portuguese board refilled (+{d.get('count', '?')}, target {d.get('target', 3)})"
    if action_type == "spain_board_end_turn_to_hand":
        return f"End of turn: [SPAIN] board treasures moved to hand ({d.get('count', '?')})"
    if action_type == "spain_board_end_turn_refill":
        phil = " — Philippines conquered" if d.get("philippines_conquered") else ""
        return f"End of turn: [SPAIN] board refilled (+{d.get('count', '?')}, target {d.get('target', 4)}{phil})"
    if action_type == "spain_protect_treasure":
        return "[SPAIN] protected a treasure from distribute"
    if action_type == "spain_unprotect_treasure":
        return "[SPAIN] removed treasure protection"
    if action_type == "spain_board_distribute":
        return f"[SPAIN] sent a treasure to {_fac(d.get('to_faction'))} loot"
    if action_type == "board_to_hand":
        return f"{fac} took a treasure from board to hand"
    if action_type == "loot_to_hand":
        return f"{fac} took a {_loot_item_label(d.get('deck_type'))} from loot to hand"
    if action_type == "loot_discard":
        return f"{fac} discarded a {_loot_item_label(d.get('deck_type'))} from their loot"
    if action_type == "loot_moved_to_faction":
        return (
            f"💎 {_fac(d.get('from_faction'))} sent a {_loot_item_label(d.get('deck_type'))} "
            f"→ {_fac(d.get('to_faction'))} loot"
        )
    if action_type == "treasure_added_to_board":
        return f"{_fac(d.get('actor_faction') or 'moderator')} added a treasure to [SPAIN]'s board"
    if action_type == "treasure_dealt":
        return f"{fac} received treasure: {d.get('card', '?')}"

    # ── Selim II / Nostradamus / Polish Election ─────────────────────────────
    if action_type == "selim_ii_dealt":
        return f"[OTTOMAN] received {d.get('card_name', 'Selim II')} automatically at the start of Turn 2"
    if action_type in ("nostradamus", "nostradamus_draw"):
        return f"{fac} drew {d.get('count', '?')} card(s) for Nostradamus' Prophecies (not revealed)"
    if action_type == "nostradamus_pick":
        return f"{fac} kept 1 card; the rest were shuffled back into the deck (not revealed)"
    if action_type == "polish_election_started":
        elig = d.get("eligible_factions") or []
        return f"Polish Royal Election initiated — eligible: {', '.join(x.upper() for x in elig)}"
    if action_type == "polish_election_submission":
        return f"{fac} has submitted their choice for the Polish Royal Election"
    if action_type == "polish_election_reveal_choice":
        if d.get("pass"):
            return f"{fac}: passes — no card committed"
        return f"{fac}: commits \"{d.get('card_name', '?')}\" ({d.get('ops_value', '?')} ops)"
    if action_type == "polish_election_result":
        if d.get("ivan_wins"):
            return "Polish Election result: no power reached 6 — Ivan the Terrible becomes King of Poland"
        scores = d.get("scores") or {}
        score_str = ", ".join(f"{k.upper()} {v}" for k, v in scores.items())
        return f"Polish Election result: {_fac(d.get('winner'))} wins 2 VP — King of Poland ({score_str})"
    if action_type == "polish_election_resolved":
        # Legacy format
        lines = []
        for ch in d.get("choices") or []:
            who = _fac(ch.get("faction"))
            if ch.get("pass"):
                lines.append(f"{who}: PASS")
            else:
                lines.append(f"{who}: {ch.get('card_name', '?')} ({ch.get('ops_value', '?')} ops) + rolled {ch.get('roll', '?')} = {ch.get('total', '?')}")
        if d.get("ivan_wins"):
            lines.append("→ Ivan the Terrible becomes King of Poland")
        else:
            lines.append(f"→ {_fac(d.get('winner'))} wins 2 VP")
        return " | ".join(lines)

    # ── Diplomacy phase ──────────────────────────────────────────────────────
    if action_type == "diplomacy_phase_started":
        return f"🤝 Diplomacy phase started — turn {d.get('turn', '?')}"
    if action_type == "diplomacy_phase_completed":
        return f"🤝 Diplomacy phase completed — turn {d.get('turn', '?')}"
    if action_type == "diplomacy_round_ended":
        return f"🤝 {_fac(d.get('faction'))} ended their diplomatic round"
    if action_type == "diplomacy_proposal_sent":
        return f"🤝 {_fac(d.get('from_faction'))} → {_fac(d.get('to_faction'))}: {own((d.get('text') or '').strip()[:160])}"
    if action_type == "diplomacy_self_announce":
        return f"📢 {_fac(d.get('from_faction'))} announces: {own((d.get('text') or '').strip()[:160])}"
    if action_type == "diplomacy_proposal_accepted":
        return f"✅ {_fac(d.get('to_faction'))} accepted {_fac(d.get('from_faction'))}'s proposal: {own((d.get('text') or '').strip()[:140])}"
    if action_type == "diplomacy_proposal_declined":
        return f"❌ {_fac(d.get('to_faction'))} declined {_fac(d.get('from_faction'))}'s proposal: {own((d.get('text') or '').strip()[:140])}"
    if action_type == "diplomacy_proposal_added_by_mod":
        return f"🤝 [MOD] added agreement {_fac(d.get('from_faction'))} ↔ {_fac(d.get('to_faction'))}: {own((d.get('text') or '').strip()[:140])}"
    if action_type == "diplomacy_proposal_edited_by_mod":
        return f"🤝 [MOD] edited diplomacy text: \"{own((d.get('old_text') or '')[:60])}\" → \"{own((d.get('new_text') or '')[:60])}\""

    # ── Toggle changes ───────────────────────────────────────────────────────
    if action_type == "toggle_activated":
        tname = (d.get("toggle") or "").replace("_", " ")
        card = d.get("card_name")
        suffix = f". Card {d.get('card_natural_id') or ''} {card} has been removed from the game." if card else ""
        from_state = d.get("from_state")
        comp = d.get("compensated_faction")
        extra = f" It was in {_fac(comp)}'s hand. {_fac(comp)} drew a replacement card." if from_state == "in_hand" and comp else ""
        return f"🔔 {fac} manually activated '{tname}'{suffix}{extra}"
    if action_type == "toggle_deactivated":
        tname = (d.get("toggle") or "").replace("_", " ")
        return f"🔕 {fac} deactivated '{tname}'"
    if action_type == "toggle_auto_activated":
        tname = (d.get("toggle") or "").replace("_", " ")
        return f"🔔 '{tname}' activated automatically — {d.get('card_natural_id', '')} {d.get('card_name', '?')} was played as event"
    if action_type == "toggle_card_removed":
        return f"🔔 {d.get('card_natural_id', '')} {d.get('card_name', '?')} removed from the game"
    if action_type == "toggle_compensation_draw":
        return f"🔔 [AUTO] {fac} drew a replacement card"

    # ── Ruler / Pope succession ──────────────────────────────────────────────
    if action_type == "ruler_succession":
        target = _fac(d.get("faction"))
        return f"👑 {target} new ruler: {_person(d.get('new_ruler'))} (was {_person(d.get('old_ruler'))})"
    if action_type == "pope_succession":
        return f"⛪ New Pope: {_person(d.get('new_pope'))} (was {_person(d.get('old_pope'))})"

    # ── Turn VP recap ────────────────────────────────────────────────────────
    if action_type == "turn_vp_recap":
        rows = d.get("rows") or []
        parts = [f"{_fac(r.get('faction'))} {r.get('vp', '?')}" for r in rows]
        return f"🏆 Turn {d.get('turn', '?')} VP recap: " + " · ".join(parts) if parts else "🏆 Turn VP recap"

    # ── Headlines admin trade-off (rank #2 d6=3-4) ───────────────────────────
    if action_type == "headlines_admin_tradeoff":
        return f"⚖️ {fac} took the admin trade-off (rank #2) for 1 VP"

    # ── IE National Goals / Great War / Dual Monarchy / War turn ─────────────
    if action_type == "ie_new_admin_unlocked":
        return f"📜 {fac} unlocked a new Admin slot"
    if action_type == "ng_drawn":
        n = d.get("count", "?")
        return f"📜 {fac} drew {n} National Goal(s)"
    if action_type == "ng_revealed":
        if d.get("reason") == "great_war":
            return f"📜 [AUTO] revealed {fac}'s National Goal (Great War): {d.get('card_name', '?')}"
        return f"📜 {fac} revealed a National Goal: {d.get('card_name', '?')}"
    if action_type == "ng_selected":
        return f"📜 {fac} kept a National Goal"
    if action_type == "ng_unification_taken":
        return f"📜 {fac} took the Unification goal"
    if action_type == "ng_decks_seeded":
        return "📜 National Goal decks seeded"
    if action_type == "dual_monarchy_dealt":
        return f"👑 {fac} received the Dual Monarchy card"
    if action_type == "great_war_detonated":
        return f"💥 {fac} DETONATED the Great War"
    if action_type == "great_war_discard":
        n = d.get("count", "?")
        return f"💥 Great War: {n} card(s) discarded from hands"
    if action_type == "war_turn_started":
        return f"⚔️ War Turn {d.get('turn', '?')} started"

    # ── VQ Witchcraft event ──────────────────────────────────────────────────
    if action_type == "witchcraft_pending":
        return f"🧙 Witchcraft pending — waiting for {_fac(d.get('to_faction'))} to respond"
    if action_type == "witchcraft_used":
        return f"🧙 {fac} used a Witchcraft response"
    if action_type == "witchcraft_decline":
        return f"🧙 {fac} declined Witchcraft response"
    if action_type == "witchcraft_declined_all":
        return "🧙 All eligible players declined Witchcraft response"

    # ── Spain board random pull (VQ) ─────────────────────────────────────────
    if action_type == "spain_board_to_hand_random":
        return f"[SPAIN] pulled a random unprotected treasure from the board to hand"

    # ── PIP Norman pregame card ──────────────────────────────────────────────
    if action_type == "pip_norman_pregame_card":
        return f"⚔️ Norman pregame card: {d.get('card_name', '?')}"

    # ── Fallback ─────────────────────────────────────────────────────────────
    # Never expose the user's display name in a push body — fall back to
    # the acting faction tag, or [SYSTEM] when no faction is known.
    who = fac or "[SYSTEM]"
    return f"{who} {action_type.replace('_', ' ')}"


def _describe_in(lang: str, game, entry, actor: str, said: Optional[str] = None) -> str:
    """The body in the player's language. What people wrote is out of the text while
    it is translated and goes back untouched."""
    kept = []

    def own(s):
        kept.append(str(s))
        return f"{i18n.P}{len(kept) - 1}{i18n.Q}"

    scopes = i18n.castle_scopes(game.game_type_code)
    out = "\n".join(i18n.text(lang, line, scopes) for line in
                    (said or _describe(entry.action_type, entry.action_data or {}, actor, own)).split("\n"))
    for f in {p.faction for p in game.players if p.faction}:          # [FRANCE] → [FRANCIA]
        name = f.replace("_", " ").title()
        there = i18n.text(lang, name, scopes)
        if there != name:
            out = re.sub(rf"\b{re.escape(f.upper())}\b", lambda m: there.upper(), out)
    return re.sub(f"{i18n.P}(\\d+){i18n.Q}", lambda m: kept[int(m[1])], out)


def dispatch_castle_push(
    db: Session,
    game: castle_models.CastleGame,
    entry: castle_models.CastleActionLog,
    actor_user_id: Optional[int],
) -> None:
    """A line of the journal, for the others at the table: noted now, sent after the commit,
    grouped with the rest of its command (push_queue.py)."""
    if not is_configured():
        return
    try:
        push_queue.line(db, game, entry, actor_user_id)
    except Exception as e:
        logger.exception("CASTLE push dispatcher crashed (swallowed): %s", e)


def push_your_move(db: Session, game: castle_models.CastleGame, user_id: int, phase: str, what: str) -> None:
    """"Your move": to one player the table has begun to wait for, with what it asks
    (castle/waits.py notify). Sent once the command is committed, like the rest."""
    push_queue.your_move(db, game, user_id, phase, what)


def asked(lang: Optional[str], game, phase: str, what: str) -> str:
    """What the table asks of a player, in their language: "Diplomacy: the announcements"."""
    if not lang or lang == "en":
        return ": ".join(x for x in (phase, what) if x)
    scopes = i18n.castle_scopes(game.game_type_code)
    return ": ".join(i18n.text(lang, x, scopes) for x in (phase, what) if x)


def compose(lang: Optional[str], game, entries: list, move: Optional[tuple], reminder: bool = False,
            places: Optional[dict] = None) -> tuple:
    """(title, body) of a game's one notification: what is asked of the player, if it is their
    move, then the last lines of the journal, the newest last."""
    there = bool(lang) and lang != "en"
    scopes = i18n.castle_scopes(game.game_type_code)
    tr = (lambda s: i18n.text(lang, s, scopes)) if there else str
    said = []
    for e in entries:
        s = push_lines.line(game.game_type_code, e.action_type, e.action_data, places)
        if s is None:
            continue
        who = e.user_name or "Someone"
        said.append((_describe_in(lang, game, e, who, s) if there else s or _describe(e.action_type, e.action_data or {}, who)))
    lines = []
    if move:
        lines.append(asked(lang, game, *move))
    last = said[-(push_queue.SHOWN - 1 if move else push_queue.SHOWN):]
    if len(said) > len(last):
        lines.append(tr(f"… and {len(said) - len(last)} earlier"))
    lines += last
    head = ("⏳ Still your move" if reminder else "⏳ Your move") if move else ""
    return (f"{tr(head)} · {game.name}" if move else f"CASTLE — {game.name}"), "\n".join(lines)

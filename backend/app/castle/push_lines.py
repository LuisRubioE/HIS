"""What of a TM or an IE game is worth a line in a notification, and how it reads.

The journal of these two has some 200 kinds of line, most of them steps of something (a
die, a gate, a count): in a notification they came out as "[SYSTEM] tm impulse gate".
Here each kind either has a short sentence or says nothing. The kinds all the games share
(a card played, a message, a deal...) keep theirs in push_dispatcher._describe.
"""
from typing import Optional

# The common kinds that are bookkeeping in a game CASTLE leads itself: nobody is told
_QUIET = {"card_entered_deck", "home_card_dealt", "hand_sizes_from_map", "turn_cards_recap", "turn_track_cleared",
          "colony_refill", "draw_card", "draw_cp_resource", "draw_cp_resource_skip", "initial_resource_dealt",
          "headlines_impulse_over", "headlines_submission", "headlines_phase_started", "headlines_phase_completed",
          "headlines_rank2_dice", "headlines_rank3_dice", "headlines_rank4_prompt", "headlines_minor_power_picked",
          "headlines_choice_taken_back", "headlines_rank_passed_on",
          "deck_reshuffled", "diplomacy_round_ended", "toggle_auto_activated", "toggle_card_removed",
          "rng_committed", "rng_revealed", "cards_dealt", "ng_decks_seeded", "ng_drawn", "ng_selected"}


def _f(s) -> str:
    return f"[{str(s).upper()}]" if s else ""


def _many(xs, n=3) -> str:
    xs = [str(x) for x in dict.fromkeys(xs) if x]
    return ", ".join(xs[:n]) + (f" +{len(xs) - n}" if len(xs) > n else "")


def _side(d) -> str:
    return "The attacker" if d.get("winner") == "att" else "The defender"


def _at(d, places) -> str:
    p = d.get("place") or places.get(d.get("id"))
    return f" · {p}" if p else ""


def _tm(kind: str, d: dict, places: dict) -> Optional[str]:
    fac = _f(d.get("faction"))
    if kind == "tm_action":
        return f"📋 {fac}: {d.get('label') or d.get('action')}{', ' + str(d['where']) if d.get('where') else ''}"
    if kind == "tm_move":
        return str(d.get("text") or "") or None
    if kind == "tm_battle_result":
        return f"⚔️ {_side(d)} wins the battle ({d.get('attacker_hits')} hits to {d.get('defender_hits')}){_at(d, places)}"
    if kind == "tm_naval_result":
        return f"⚓ {_side(d)} wins the naval combat ({d.get('attacker_hits')} hits to {d.get('defender_hits')}){_at(d, places)}"
    if kind == "tm_battle_capture":
        return f"⛓ {_f(d.get('captor'))} captures {_many(d.get('leaders') or [])}"
    if kind == "tm_siege_start":
        return f"🏰 {_f(d.get('besieger'))} besieges {d.get('place')}"
    if kind == "tm_siege_end":
        how = {"lifted": "the siege is lifted", "peace": "the siege ends with the peace", "taken": None}      # taken: the assault says it
        how = how.get(d.get("result"), "the siege is broken")
        return f"🏰 {d.get('space')}: {how}" if how else None
    if kind == "tm_assault_result":
        return f"🏰 The assault on {d.get('place')} {'succeeds' if d.get('success') else 'fails'}"
    if kind == "tm_piracy_awards":
        return f"🏴‍☠️ {_f(d.get('player'))} raids {d.get('target_name')} at sea: {_many(d.get('awards') or [])}"
    if kind == "tm_foreign_war_end":
        return f"⚔️ {_f(d.get('player'))} {'wins' if d.get('won') else 'does not win yet'}: {d.get('war')}"
    if kind == "tm_dow":
        return f"⚔️ {fac} declares war on {_many(w.get('target') for w in d.get('wars') or [])}"
    if kind == "tm_minor_resolved" and d.get("activates") and d.get("minor"):
        ally = str(d.get("ally") or d.get("winner") or "")
        return f"🕊 {str(d['minor']).title()} is now an ally of {'the Nasrids' if ally == 'nasrid' else ally.replace('_', ' ').title()}"
    if kind == "tm_minor_intervention" and d.get("intervene"):
        return f"⚔️ {fac} intervenes for {d.get('minor')} against {d.get('against')}"
    if kind == "tm_settlement_founded":
        return f"🏝 {fac} founds a settlement in {d.get('colony_name')}"
    if kind == "tm_nasrid_home_lost":
        return "🏴 A Nasrid home space is lost"
    if kind == "tm_winter_started":
        return "❄️ Winter begins"
    if kind == "tm090_ruler_falls_ill":
        return f"👑 {_f(d.get('target_faction'))} The ruler falls ill"
    if kind == "game_end_pending":
        return "🏁 The game has ended: its moderator has to confirm it"
    if kind == "game_end_confirmed":
        return "🏁 The end of the game is confirmed"
    if kind == "tm_victory":
        return f"🏆 Victory: {_many(_f(w) for w in d.get('winners') or [])}"
    return None


# IE: the lines whose text the server writes whole
_IE_TEXT = {"ie_war_declare": "⚔️", "ie_war_over": "🕊", "ie_end_independence": "🏴", "ie_end_india": "🏴", "ie_gw_crisis": "💥",
            "ie_gw_surrender": "🏳", "ie_gw_over": "🏆"}
_IE_FAC_TEXT = {"ie_influence": "🕊", "ie_move": "🚶", "ie_war_move": "🚶", "ie_war_battle": "⚔️", "ie_war_end": "🕊", "ie_pacify": "🎲",
                "ie_recruit": "📋", "ie_fleet": "📋", "ie_fort": "📋", "ie_ef": "📋"}
_IE_PHASE = {"prep": "Prep", "diplomacy": "Diplomacy", "action": "Action", "end": "End"}


def _ie(kind: str, d: dict) -> Optional[str]:
    fac = _f(d.get("faction"))
    if kind in _IE_TEXT:
        return f"{_IE_TEXT[kind]} {d['text']}" if d.get("text") else None
    if kind in _IE_FAC_TEXT:
        return f"{_IE_FAC_TEXT[kind]} {fac} {d['text']}" if d.get("text") else None
    if kind == "ie_seq_phase" and not d.get("note"):
        return f"── Turn {d.get('turn')}, {_IE_PHASE.get(d.get('phase'), d.get('phase'))} Phase ──"
    if kind == "ie_seq_impulse_end":
        return f"{fac} ends its impulse" + (f" · {_f(d['next'])} is up next" if d.get("next") else "")
    if kind == "ie_seq_action_over":
        return "Every player has passed in a row: the Action Phase is over"
    if kind in ("ie_land_battle_done", "ie_naval_done") and d.get("victor"):
        place = str(d.get("dfn") or d.get("space") or "").split("|")[0].replace("_", " ").title()
        what = "wins the battle" if kind == "ie_land_battle_done" else "wins the naval combat"
        return f"⚔️ {'The attacker' if d['victor'] == 'att' else 'The defender'} {what}{' · ' + place if place else ''}"
    if kind == "ie_alliance_resolved" and d.get("from") != d.get("to"):
        return f"🕊 {_f(d.get('power'))} changes its alliance"
    return None


_OWN = ("tm_impulse_done", "tm_card_starts_active", "tm_algiers_interrupt", "tm_passage_asked", "tm_passage_answered",
        "tm_action_phase_over", "ie_new_admin_unlocked")       # they have their sentence in _describe


_TM_TOO = {"tm090_ruler_falls_ill", "game_end_pending", "game_end_confirmed"}
_CODES = {"headlines_phase_skipped", "home_card_returned", "setup_repaired", "mod_cleared_pending"}      # no sentence of theirs


def line(game_type: str, kind: str, data: Optional[dict], places: Optional[dict] = None):
    """The sentence of a TM or an IE line; None: say nothing of it; False: _describe says it."""
    if game_type not in ("tm", "ie") or kind in _OWN:
        return False
    if kind in _QUIET or kind in _CODES or (game_type == "tm" and kind == "auto_heal_orphan_card"):       # its sentence names a card of a hand (audit 4, MOD-1)
        return None
    d = data or {}
    if kind.startswith("tm_") or kind in _TM_TOO:
        return _tm(kind, d, places or {})
    if kind.startswith("ie_"):
        return _ie(kind, d)
    return False

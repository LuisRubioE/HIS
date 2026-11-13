"""Complete the set-up of games created while it was broken.

From the moment Phase 0 reached staging (12 November 2026) until the fix
(commit 11d76ab, 13 November), a new game's set-up dealt to nobody: the
command recorder had loaded the game's (still empty) player list before
create_game added the players. Every step of the set-up that walks the players
was skipped:

  VQ   starting VP, starting hands, Spain's four board treasures and its
       treasure in hand;
  TM   starting VP, the Card Draw rolls, starting hands (with the extra cards
       of those rolls), each player's starting resource;
  IE   the National Goals decks, starting hands;
  PIP  the HRE's hand size (left at 6 instead of 5) until the Civitate deal.

``repair_setup`` runs those steps again, and only those, for a game still on
Turn 1: each step first checks, in the journal or the cards, whether it was
done, so running it twice changes nothing. VP edited by hand are left alone
(the report says what they should be). Players who passed automatically
because all they had was their home card can play again once dealt their
hand. ``apply=False`` reports what it would do without changing anything.
"""
from typing import List, Optional

from sqlalchemy.orm import Session

from . import deck_engine as de
from . import models as m


def _journal_types(db: Session, game_id: int, turn: int = 1) -> set:
    return {t for (t,) in db.query(m.CastleActionLog.action_type)
            .filter(m.CastleActionLog.game_id == game_id, m.CastleActionLog.turn_number == turn)}


def _auto_passed(db: Session, game_id: int, faction: str) -> bool:
    """Did this player pass on Turn 1 only because their hand ran out?"""
    rows = (db.query(m.CastleActionLog.action_data)
            .filter(m.CastleActionLog.game_id == game_id, m.CastleActionLog.turn_number == 1,
                    m.CastleActionLog.action_type == "player_passed")
            .order_by(m.CastleActionLog.sequence_number).all())
    mine = [d for (d,) in rows if (d or {}).get("faction") == faction]
    return bool(mine) and bool(mine[-1].get("auto"))


def _cards(db: Session, game_id: int, **filters):
    return db.query(m.CastleGameCardInstance).filter_by(game_id=game_id, **filters)


def repair_setup(db: Session, game: m.CastleGame, user_id: Optional[int], user_name: str,
                 apply: bool = False) -> dict:
    code = game.game_type_code
    players = {p.faction: p for p in db.query(m.CastleGamePlayer)
               .filter(m.CastleGamePlayer.game_id == game.id, m.CastleGamePlayer.status == "confirmed",
                       m.CastleGamePlayer.faction.isnot(None), m.CastleGamePlayer.faction != "moderator")
               .order_by(m.CastleGamePlayer.id)}
    journal = _journal_types(db, game.id)
    actions: List[str] = []
    notes: List[str] = []
    out = {"game_id": game.id, "game_type": code, "applied": False, "actions": actions, "notes": notes}

    if game.status != "active":
        notes.append(f"The game is {game.status}: nothing to repair.")
        return out
    if (game.current_turn or 1) != 1:
        if code in ("vq", "tm", "ie") and "cards_dealt" not in journal:
            notes.append("The game is past Turn 1: its starting hands were never dealt, but later turns "
                         "have dealt normally, so adding them now would unbalance the game. Not repaired.")
        if code == "ie" and not _cards(db, game.id, deck_type="ng").count():
            notes.append("The National Goals decks are missing: they can still be added "
                         "(they are drawn on turns 1, 3 and 5).")
            if apply:
                de._ie_seed_ng_decks(db, game, game.current_turn, user_id, user_name)
                actions.append("Seeded the National Goals decks.")
        out["applied"] = apply and bool(actions)
        return out

    # 1. Starting VP, unless someone already edited VP by hand.
    table_vp = de._INITIAL_VP_BY_GAME.get(code, {})
    want_vp = {f: v for f, v in table_vp.items() if f in players}
    now_vp = {f: p.current_vp for f, p in players.items() if f in want_vp}
    if want_vp and now_vp != want_vp:
        if all(v == 0 for v in now_vp.values()):
            actions.append(f"Set the starting VP: {want_vp}.")
            if apply:
                for f, v in want_vp.items():
                    players[f].current_vp = v
        else:
            notes.append(f"VP were changed by hand, so they are left alone. Starting VP should be: {want_vp}.")

    # 2. Hand sizes: only PIP's went wrong (create_game sets the others right),
    #    and only before its Civitate deal. Elsewhere they are left alone: IE's
    #    are worked out from the boards by the browser, and any game's can be
    #    edited by hand.
    pip_before_deal = code == "pip" and ((game.game_variables or {}).get("pip_turn1") or {}).get("step") == "civitate"
    if pip_before_deal:
        want_hs = {f: v for f, v in de._HAND_SIZES_BY_GAME.get(code, {}).items() if f in players}
        wrong = {f: v for f, v in want_hs.items() if players[f].cards_next_turn != v}
        if wrong:
            actions.append(f"Set the hand sizes: {wrong}.")
            if apply:
                for f, v in wrong.items():
                    players[f].cards_next_turn = v
    elif code == "pip" and players.get("hre") and players["hre"].cards_next_turn == 6 \
            and not (game.game_variables or {}).get("pip_markers"):
        notes.append("The Civitate deal already happened: the HRE may have been dealt one card too many (6 instead of 5).")
    if apply:
        db.flush()

    # 3. The game's own steps.
    extra = None
    if code == "tm" and "tm_card_draw_rolls" not in journal and "cards_dealt" not in journal:
        actions.append("Make the Card Draw rolls (Spain, France).")
        if apply:
            extra = de._tm_card_draw(db, game, 1, user_id, user_name, initial=True)
    if code == "ie" and not _cards(db, game.id, deck_type="ng").count():
        actions.append("Seed the National Goals decks.")
        if apply:
            de._ie_seed_ng_decks(db, game, 1, user_id, user_name)

    # 4. Starting hands.
    dealt_to: set = set()
    if code in ("vq", "tm", "ie") and "cards_dealt" not in journal:
        actions.append("Deal the starting hands.")
        if apply:
            # The starting hand follows the set-up table, as at creation; the
            # hand size for the turns to come is then put back as it is now
            # (IE's browser may already have worked it out from the boards).
            keep = {f: p.cards_next_turn for f, p in players.items()}
            for f, v in de._HAND_SIZES_BY_GAME.get(code, {}).items():
                if f in players:
                    players[f].cards_next_turn = v
            db.flush()
            db.expire(game, ["players"])          # the relationship must see every player
            got = de._auto_draw_for_players(db, game, 1, user_id, user_name, extra=extra)
            dealt_to = set(got)
            for f, v in keep.items():
                players[f].cards_next_turn = v
            db.flush()

    # 5. VQ: Spain's board treasures and its treasure in hand.
    spain = players.get("spain")
    if (code == "vq" and spain is not None and "board_treasures_dealt" not in journal
            and _cards(db, game.id, deck_type="treasures", state="in_deck").count()
            and not _cards(db, game.id, state="on_board", held_by_player_id=spain.id).count()):
        actions.append("Deal Spain's four board treasures and one treasure into its hand.")
        if apply:
            de._deal_board_treasures(db, game, spain, 1, user_id, user_name, count=4)
            t = (de._lock_deck_rows(_cards(db, game.id, deck_type="treasures", state="in_deck")
                                    .order_by(m.CastleGameCardInstance.draw_order.asc().nullslast(),
                                              m.CastleGameCardInstance.id)).first())
            if t is not None:
                from datetime import datetime, timezone
                t.state, t.held_by_player_id, t.drawn_at = "in_hand", spain.id, datetime.now(timezone.utc)
                db.flush()
                de._log(db, game.id, 1, user_id, user_name, "board_to_hand",
                        {"faction": "spain", "card_name": t.card.name, "card_id": t.card_id})

    # 6. TM: each player's starting resource.
    if code == "tm":
        held = _cards(db, game.id, state="in_hand").filter(
            m.CastleGameCardInstance.deck_type.in_(("naval", "caravan"))).count()
        if not held and "initial_resource_unavailable" not in journal:
            actions.append("Give each player its starting resource.")
            if apply:
                db.expire(game, ["players"])
                de._tm_deal_initial_resources(db, game, 1, user_id, user_name)

    # 7. Players who passed only because their hand ran out play on.
    for f, p in players.items():
        if p.passed_current_turn and _auto_passed(db, game.id, f) and (not apply or f in dealt_to):
            actions.append(f"{f}: passed automatically with an empty hand; can play again once dealt.")
            if apply:
                p.passed_current_turn = False
                de._log(db, game.id, 1, user_id, user_name, "player_unpass", {"faction": f, "repair": True})

    if apply and actions:
        db.flush()
        de._log(db, game.id, 1, user_id, user_name, "setup_repaired", {"actions": actions})
        out["applied"] = True
    if not actions and not notes:
        notes.append("The set-up is complete: nothing to repair.")
    return out

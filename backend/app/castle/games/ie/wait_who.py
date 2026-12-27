"""Whom IE's table waits for, the parts sequence.waiting cannot see from ie_seq alone
(design section 11; castle/waits.py keeps the moderator's clocks from it):

  - the Diplomacy's negotiation, while the Ready gate holds the announcements
    (negotiation.py): the players not Ready yet;
  - a land or naval battle open (game_variables.ie_battle / ie_naval, in a war's maneuver,
    the Great War's or a peacetime battle against rebels): the player whose step it is (the
    attacker's or the defender's declaration, the losses, the retreat, the advance), not the
    power whose war impulse it is;
  - the Great War detonated, its own sequence not started yet (a game without "gw" in
    ie_auto): the moderator, who starts it from the GW panel;
  - a question with a page of its own (asked_apart): the tie of an Alliance Resolution, the National Goals
    of New Administration;
  - a power nobody plays (Italy, a minor, a seat left empty): the moderator answers for it.

Readings only: nothing here changes the game.
"""
from typing import List, Optional

from . import negotiation as NEG


def seated(game) -> List[str]:
    return [p.faction for p in game.players if p.faction and p.faction != "moderator"
            and (p.status or "confirmed") == "confirmed"]


def negotiation(db, game) -> Optional[dict]:
    from . import sequence_db as DB
    row = DB._diplomacy_row(db, game)
    if row is not None and row.status != "active":    # no row yet: the panel not opened, the players negotiate
        return None
    return NEG.waiting(game.game_variables or {}, game.current_turn or 1, NEG.order(game))


LAND_STEP = {"cards": "combat cards", "att": "declaration", "def": "declaration", "recoil": "choice of the extra loss (Hydraulic Recoil)",
             "loss_att": "losses", "loss_def": "losses", "retreat": "retreat", "advance": "advance"}
NAVAL_STEP = {"cards": "combat cards", "intercept": "interception", "avoid": "choice to avoid battle", "mines_choice": "answer to the mines",
              "mine_losses": "losses to mines", "decl_att": "declaration", "decl_def": "declaration",
              "recoil": "choice of the extra loss (Hydraulic Recoil)", "loss_att": "losses", "loss_def": "losses",
              "retreat": "retreat"}


def _place(sid: Optional[str]) -> str:
    from .control import real
    b = real()
    return (b.spaces.get(sid) or b.seas.get(sid) or {}).get("name") or str(sid or "?")


def _power(p: Optional[str]) -> str:
    from . import sequence as SEQ
    return SEQ.label(p) if p in SEQ.LABEL else p.replace("_", " ").title() if p else "the moderator"


def battle(game, title: str) -> Optional[dict]:
    gv = game.game_variables or {}
    st = gv.get("ie_battle")
    if isinstance(st, dict) and st.get("step") not in (None, "done"):
        from ... import deck_engine as de
        markers = [m for m in gv.get("ie_markers") or [] if isinstance(m, dict)]
        step = st.get("step")
        try:
            if step == "att":
                who = st.get("attacker")
            elif step == "def":
                who = de._ie_battle_side_player(game, markers, st.get("main_defender"))
            else:
                who = de._ie_battle_who(game, markers, st)
        except Exception:      # noqa: BLE001 - a reading only: an odd battle is the moderator's
            who = None
        side = "attacker" if who and who == st.get("attacker") else "defender"
        return {"phase": title, "who": [who or "moderator"],
                "what": f"The land battle in {_place(st.get('dfn'))}: the {side}'s {LAND_STEP.get(step, 'answer')} (18.1)"}
    nb = gv.get("ie_naval")
    if isinstance(nb, dict) and nb.get("step") not in (None, "done"):
        from . import naval_db
        try:
            who = naval_db._who(gv, nb)
        except Exception:      # noqa: BLE001
            who = None
        return {"phase": title, "who": [who or "moderator"],
                "what": f"The naval battle in {_place(nb.get('space'))}: {_power(who)}'s "
                        f"{NAVAL_STEP.get(nb.get('step'), 'answer')} (19.0)"}
    return None


def asked_apart(game, title: str) -> Optional[dict]:
    """The questions with a page of their own: a tie of the Alliance Resolution (8.6), and the National Goals that
    New Administration draws again. The card's event waits for them, whoever's impulse it is."""
    from . import events as EV
    gv = game.game_variables or {}
    tie = (gv.get("ie_alliance_res") or {}).get("pending") or {}
    if tie.get("power"):
        return {"phase": title, "who": [tie["power"]],
                "what": f"Alliance Resolution: {_power(tie['power'])}, tied, chooses where it shifts (8.6)"}
    ev = EV.top(game) or {}
    if ev.get("nid") == "IE-022" and any((p.extra_state or {}).get("pending_new_admin") for p in game.players
                                         if p.faction == ev.get("who")):
        return {"phase": title, "who": [ev["who"]],
                "what": f"New Administration: {_power(ev['who'])} draws and keeps its National Goals"}
    return None


def great_war_unstarted(game) -> Optional[dict]:
    from . import gw_db
    gv = game.game_variables or {}
    if not gw_db.seq_game(game) or game.status != "active" or not gv.get("great_war") or gw_db.state(game):
        return None
    return {"phase": "The Great War", "who": ["moderator"],
            "what": "The Great War has begun: the moderator starts its sequence (GW panel)"}


def normalise(w: Optional[dict], game) -> Optional[dict]:
    """A power with no player in the game is waited for as the moderator (who answers for it).
    A wait that names nobody stays so (the audit's invariant: never a state with nobody to
    wait for, design section 9)."""
    if not w:
        return w
    seats = set(seated(game))
    who: List[str] = []
    for f in w.get("who") or []:
        f = f if (f in seats or f == "moderator") else "moderator"
        if f not in who:
            who.append(f)
    return dict(w, who=who)

"""Imperial Elegy: the National Goals and the victory, without the table's hands (docs/CASTLE_IE_REGLAS_DISENO.md).

  limit          20.11: "if a player has more than 3 NG cards, they choose one and return it to their NG deck": the
                 turn's draw asks for it as New Administration does (deck_engine.ie_ng_select).
  outbreak       25.5: at the Great War's outbreak a power with fewer than three draws three and keeps one until it
                 has them; then all are revealed and scored. An event of its own (events.py), so that each power is
                 asked in private and the Great War's steps wait for it (gw_db, step "ng").
  Napoleon       IE-224: France reveals it with the declaration itself (war_db.declare, args "reveal_ng").
  auto-victory   2.2.4: the keys of the display reached: the game ends (game_end.finish: a game with a moderator
                 waits for the confirmation).

Everything behind the switch "events" of the game (sequence.AUTO): the others go on as before.
"""
from typing import Dict, List, Optional

from sqlalchemy.orm.attributes import flag_modified

from ... import models as cm
from . import events as EV
from . import sequence as SEQ

LIMIT = 3                                   # 2.4, 20.11
DUE = "ie_goals_due"                        # the outbreak's goals are still secret: step "ng" reveals and scores them
FN = "goals_outbreak"


def _gv(game) -> dict:
    return (game.game_variables or {}) if game is not None else {}


def on(game) -> bool:
    """The goals and the victory look after themselves in this game."""
    from . import sequence_db as DB
    return bool(game is not None and game.game_type_code == "ie" and SEQ.auto(_gv(game), EV.FEATURE)
                and DB.get(game) is not None)


def _set(db, game, **kw) -> None:
    gv = dict(game.game_variables or {})
    for k, v in kw.items():
        if v is None:
            gv.pop(k, None)
        else:
            gv[k] = v
    game.game_variables = gv
    flag_modified(game, "game_variables")
    db.flush()


def cards(db, game, power: str, state: str) -> List[cm.CastleGameCardInstance]:
    pl = EV._seat(game, power)
    if pl is None:
        return []
    return db.query(cm.CastleGameCardInstance).filter(
        cm.CastleGameCardInstance.game_id == game.id, cm.CastleGameCardInstance.deck_type == "ng",
        cm.CastleGameCardInstance.state == state, cm.CastleGameCardInstance.held_by_player_id == pl.id).order_by(
        cm.CastleGameCardInstance.draw_order.asc().nullslast(), cm.CastleGameCardInstance.id).all()


# ── 25.5: at the outbreak ────────────────────────────────────────────────────

def defer(db, game) -> bool:
    """deck_engine.ie_detonate_great_war: the goals are revealed and scored by the Great War's own step (after 25.2
    to 25.4), once every power has three. False: at once, as before."""
    from . import gw_db as GWDB
    gv = _gv(game)
    if not (on(game) and GWDB.seq_game(game) and GWDB.auto_on(game) and gv.get("ie_board")
            and isinstance(gv.get("ie_markers"), list)):
        return False
    _set(db, game, **{DUE: True})
    return True


def outbreak(db, game, uid, uname) -> bool:
    """gw_db, step "ng". False: not this game (the goals were scored when the war began)."""
    if not _gv(game).get(DUE):
        return False
    EV.push(db, game, FN, next(iter(EV.DB.players(game)), None), "25.5", "National Goals", queue=True)
    EV.run(db, game, uid, uname)
    return True


@EV.handler(FN)
def goals_outbreak(e: "EV.Ev") -> None:
    from . import jihad
    e.do("jihad", jihad.at_outbreak, loc=False)                 # 33.6
    for _ in range(LIMIT):
        drawn: Dict[str, List[int]] = e.rec("goals", lambda: _draw(e))
        if not drawn:
            break
        ps = SEQ.order_of(drawn)
        e.say(f"{EV.cap(', '.join(EV.pname(p) for p in ps))}: fewer than three National Goals, so three are drawn and "
              "one is kept, in secret (25.5)")
        ans = e.ask_all([dict(who=p, msg="keep one of the three National Goals drawn", rule="25.5", card="ng", auto=False,
                              options=[("card", "Keep this National Goal")]) for p in ps])
        e.rec("kept", lambda: _keep(e, drawn, {p: a.get("card") for p, a in zip(ps, ans)}))

    def score():
        from . import victory_db as VDB
        _set(e.db, e.game, **{DUE: None})
        EV._de()._ie_reveal_all_ng(e.db, e.game, e.turn, e.uid, e.uname)
        VDB.score(e.db, e.game, e.turn, "gw_outbreak", e.uid, e.uname)
        return True
    e.rec("score", score)


def _draw(e: "EV.Ev") -> Dict[str, List[int]]:
    """{power: the cards it chooses from}, for every power with fewer than three goals and a deck to draw from."""
    out = {}
    for p in EV.DB.players(e.game):
        if len(cards(e.db, e.game, p, "in_hand")) >= LIMIT:
            continue
        got = cards(e.db, e.game, p, "ng_selecting") or cards(e.db, e.game, p, "in_deck")[:3]
        for i in got:
            i.state = "ng_selecting"
        if got:
            out[p] = [i.id for i in got]
    e.db.flush()
    return out


def _keep(e: "EV.Ev", drawn: Dict[str, List[int]], picks: Dict[str, Optional[int]]) -> bool:
    for p, ids in drawn.items():
        keep = picks.get(p) if picks.get(p) in ids else ids[0]
        for i in cards(e.db, e.game, p, "ng_selecting"):
            i.draw_order = None
            if i.id == keep:
                i.state, i.secret, i.turn_entered = "in_hand", True, e.turn
            else:
                i.state, i.drawn_at = "in_deck", None
        e.db.flush()
        EV._de()._ie_shuffle_ng(e.db, e.game, EV._seat(e.game, p))
    return True


def asked(game, power: str) -> Optional[dict]:
    """The outbreak's question to a power (its own National Goals page answers it too)."""
    from . import end_db as END
    if not _gv(game).get(DUE):
        return None
    return next((c for c in END.choices(game) if c.get("kind") == "ev_card" and (c.get("data") or {}).get("cards") == "ng"
                 and (c.get("data") or {}).get("for") == power), None)


# ── IE-224 Napoleon's Legacy ─────────────────────────────────────────────────

def napoleon_hidden(db, game, power: str) -> bool:
    """France holds it face down, and may reveal it as it launches a war of conquest."""
    from . import national as NAT
    if power != "france" or not on(game) or not NAT.on(_gv(game)):
        return False
    i = NAT._ng(db, game, "france", NAT.NAPOLEON)
    return bool(i is not None and i.secret)


def reveal_napoleon(c, args: dict) -> None:
    if args.get("reveal_ng") and args.get("aim") == "conquest" and napoleon_hidden(c.db, c.game, c.power):
        from . import national as NAT
        EV._de().ie_ng_reveal(c.db, c.game, c.player, NAT._ng(c.db, c.game, "france", NAT.NAPOLEON).id, c.uid, c.uname)


# ── 2.2.4: the automatic victory ─────────────────────────────────────────────

def auto_victory(db, game, uid, uname) -> bool:
    """After any action: a power that controls the keys of its display wins at once."""
    from ... import game_end
    from . import sequence_db as DB
    from . import victory as V
    from . import victory_db as VDB
    if not on(game) or game.status != "active" or game_end.pending(game) or not VDB.has_map(game):
        return False
    won = [p for p, r in V.auto_victory(VDB.scene(game)).items() if r["won"] and p in DB.players(game)]
    if not won:
        return False
    turn = game.current_turn or 1
    names = " and ".join(VDB.NAME[p] for p in won)
    DB.log(db, game, uid, uname, "ie_vp_scored", {
        "moment": "auto", "winners": won,
        "text": f"{EV.cap(names)} {'control' if len(won) > 1 else 'controls'} the territorial keys of "
                f"{'their displays' if len(won) > 1 else 'its display'}: an automatic victory (2.2.4)"})
    game_end.finish(db, game, turn, uid, uname, {"reason": "ie_auto_victory", "turns_played": turn, "winners": won},
                    why="ie_auto_victory")
    return True

"""TM-074 Espionage, first option: "Play just before the Headline Event
Segment to review the cards in an opponent's hand. Select and keep one of
these cards; in exchange give this Espionage card to your opponent. That
player must play it either for CP during their first impulse or as a card
to accompany their headline event."

- The holder is asked in private, before the Headlines (in the Diplomacy
  Phase, or on Turn 1 before the Headlines), whether he will use it and
  against whom. He can change his mind until it is executed.
- When nothing else holds the Headlines back, a 'yes' is announced and run:
  the holder sees the target's hand, keeps one card (not a Home card) and
  the target receives Espionage.
- The target may then play that Espionage only for CP or as the support
  card of his headline, never as an event.

State: game_variables.tm_esp_private (the decision; scrubbed from every API
response), tm_espionage (public once announced), tm_espionage_forced (the
instance the target must not play as an event).
"""
from typing import Optional

from sqlalchemy.orm import Session

from . import models
from . import deck_engine as de

ESPIONAGE = "TM-074"
PRIVATE = "tm_esp_private"
ORDER = ("muslim", "portugal", "spain", "france")


def _inst(db, game):
    return db.query(models.CastleGameCardInstance).join(models.CastleCard).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleCard.card_natural_id == ESPIONAGE).first()


def holder(db, game) -> Optional[str]:
    """The faction holding Espionage now (before the Headlines), if any."""
    i = _inst(db, game)
    if not i or i.state != "in_hand":
        return None
    p = next((p for p in game.players if p.id == i.held_by_player_id), None)
    return p.faction if p and p.faction in ORDER else None


def _turn(game):
    return game.current_turn or 1


def _public(game) -> Optional[dict]:
    st = (game.game_variables or {}).get("tm_espionage")
    return st if isinstance(st, dict) and st.get("turn") == _turn(game) else None


def _decision(game, faction) -> Optional[dict]:
    rec = ((game.game_variables or {}).get(PRIVATE) or {})
    rec = rec if rec.get("turn") == _turn(game) and rec.get("faction") == faction else None
    return rec


def _headlines_open(db, game) -> bool:
    return db.query(models.CastleHeadlinesPhase).filter(
        models.CastleHeadlinesPhase.game_id == game.id,
        models.CastleHeadlinesPhase.turn_number == _turn(game)).first() is not None


def window_open(db, game) -> bool:
    """Before this turn's Headlines, and only once the turn's cards are dealt."""
    return game.game_type_code == "tm" and game.status == "active" and not _headlines_open(db, game)


def ask_now(db, game) -> bool:
    """When the holder is asked: in the War Segment (the declarations of war,
    which come just before the Headlines), or on Turn 1, which has no
    Diplomacy Phase, before the Headlines."""
    if not window_open(db, game):
        return False
    if _turn(game) == 1:
        return True
    st = (game.game_variables or {}).get("tm_dipl") or {}
    return st.get("turn") == _turn(game) and st.get("stage") in ("war", "done")


def decide(db: Session, game, faction: str, use: bool, target: Optional[str]) -> dict:
    if _public(game) or not window_open(db, game):
        raise ValueError("Too late to decide: the Headlines have come")
    if not ask_now(db, game):
        raise ValueError("Espionage is decided during the declarations of war")
    if holder(db, game) != faction:
        raise ValueError("You do not hold Espionage")
    if use and (target not in ORDER or target == faction or not de._tm_res_player(game, target)):
        raise ValueError("Pick an opponent")
    gv = dict(game.game_variables or {})
    gv[PRIVATE] = {"turn": _turn(game), "faction": faction, "use": bool(use), "target": target if use else None}
    de._tm_save_gv(db, game, gv)       # silent: nothing goes to the journal
    return view(db, game, faction)


def ready(db: Session, game) -> bool:
    """May the Headline Phase open? (no pending decision, no pending pick)"""
    if game.game_type_code != "tm":
        return True
    pub = _public(game)
    if pub:
        return pub.get("stage") == "done"
    # Everything before the Headlines must be over: on Turn 2+ the Diplomacy
    # Phase (the holder answered with his declarations of war), on Turn 1
    # every player's "ready for the Headlines" (the holder answered with it).
    # Never wait for the holder alone: that would tell everyone he exists.
    if not _rest_done(db, game):
        return False
    h = holder(db, game)
    if not h:
        return True
    dec = _decision(game, h)
    return not (dec and dec.get("use"))     # no answer means no


def maybe_run(db: Session, game, uid=None, uname="system") -> bool:
    """Called when only the Headlines are left: announce a 'yes'. True if it started."""
    if game.game_type_code != "tm" or not window_open(db, game) or _public(game) or not _rest_done(db, game):
        return False
    h = holder(db, game)
    dec = _decision(game, h) if h else None
    if not (dec and dec.get("use")):
        return False
    gv = dict(game.game_variables or {})
    gv["tm_espionage"] = {"turn": _turn(game), "stage": "pick", "by": h, "target": dec["target"]}
    de._tm_save_gv(db, game, gv)
    de._log(db, game.id, _turn(game), uid, uname, "tm_espionage_played", {"faction": h, "target": dec["target"]})
    return True


def pick(db: Session, game, faction: str, card_id: int, uid=None, uname="") -> dict:
    pub = _public(game)
    if not pub or pub.get("stage") != "pick" or pub.get("by") != faction:
        raise ValueError("Nothing to pick")
    me, tg = de._tm_res_player(game, faction), de._tm_res_player(game, pub["target"])
    esp = _inst(db, game)
    if not esp or esp.state != "in_hand" or esp.held_by_player_id != me.id:
        raise ValueError("Espionage is no longer in your hand")
    if card_id is None:
        # nothing in that hand can be taken (only Home cards): no exchange
        takeable = [i for i in db.query(models.CastleGameCardInstance).filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.state == "in_hand",
            models.CastleGameCardInstance.held_by_player_id == tg.id).all()
            if i.deck_type == "main" and not (i.card.is_home_card or i.card.card_type == "home")]
        if takeable:
            raise ValueError("Pick one of the cards in that hand")
        esp.state, esp.held_by_player_id = "discarded", None
        db.flush()
        gv = dict(game.game_variables or {})
        gv["tm_espionage"] = dict(pub, stage="done")
        gv.pop(PRIVATE, None)
        de._tm_save_gv(db, game, gv)
        de._log(db, game.id, _turn(game), uid, uname, "tm_espionage_taken", {
            "faction": faction, "target": pub["target"], "nothing": True})
        return view(db, game, faction)
    inst = db.query(models.CastleGameCardInstance).filter(
        models.CastleGameCardInstance.id == card_id,
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleGameCardInstance.state == "in_hand",
        models.CastleGameCardInstance.held_by_player_id == tg.id).first()
    if not inst or inst.deck_type != "main" or inst.card.is_home_card or inst.card.card_type == "home":
        raise ValueError("Pick one of the cards in that hand (not a Home card)")
    inst.held_by_player_id = me.id
    esp.held_by_player_id = tg.id
    db.flush()
    gv = dict(game.game_variables or {})
    gv["tm_espionage"] = dict(pub, stage="done")
    gv["tm_espionage_forced"] = {"turn": _turn(game), "faction": pub["target"], "instance_id": esp.id}
    gv.pop(PRIVATE, None)
    de._tm_save_gv(db, game, gv)
    # the journal is public: which card was taken stays between the two
    de._log(db, game.id, _turn(game), uid, uname, "tm_espionage_taken", {
        "faction": faction, "target": pub["target"]})
    return view(db, game, faction)


def forced_instance(game) -> Optional[int]:
    f = (game.game_variables or {}).get("tm_espionage_forced") or {}
    return f.get("instance_id") if f.get("turn") == _turn(game) else None


def view(db: Session, game, me: Optional[str]) -> dict:
    out = {"open": window_open(db, game), "public": _public(game)}
    h = holder(db, game)
    if _turn(game) == 1 and out["open"] and not out["public"]:
        players = [f for f in ORDER if de._tm_res_player(game, f)]
        done = _t1_ready(game)
        out["t1"] = {"players": players, "ready": [f for f in players if f in done],
                     "me_ready": bool(me and me in done)}
        if me and h == me and me not in done:
            out["t1"]["espionage"] = {"opponents": [f for f in players if f != me]}
    pub = out["public"]
    if pub and pub.get("stage") == "pick" and me == pub.get("by"):
        tg = de._tm_res_player(game, pub["target"])
        rows = db.query(models.CastleGameCardInstance).filter(
            models.CastleGameCardInstance.game_id == game.id,
            models.CastleGameCardInstance.state == "in_hand",
            models.CastleGameCardInstance.held_by_player_id == tg.id).all() if tg else []
        out["hand"] = [{"id": i.id, "name": i.card.name, "nid": i.card.card_natural_id, "cp": i.card.ops_value,
                        "home": bool(i.card.is_home_card or i.card.card_type == "home")}
                       for i in rows if i.deck_type == "main"]
    fid = forced_instance(game)
    if fid and me and ((game.game_variables or {}).get("tm_espionage_forced") or {}).get("faction") == me:
        i = db.query(models.CastleGameCardInstance).filter(models.CastleGameCardInstance.id == fid).first()
        p = de._tm_res_player(game, me)
        if i and p and i.state == "in_hand" and i.held_by_player_id == p.id:
            out["forced"] = True
    return out


def _t1_ready(game) -> list:
    r = (game.game_variables or {}).get("tm_t1_ready") or {}
    return list(r.get("players") or []) if r.get("turn") == 1 else []


def t1_ready(db: Session, game, faction: str, espionage: Optional[dict], uid=None, uname="") -> dict:
    """Turn 1: each player confirms he is ready for the Headlines; the holder
    of Espionage gives his answer with it, so his turn looks like the others'."""
    if _turn(game) != 1 or not window_open(db, game) or _public(game):
        raise ValueError("Nothing to confirm now")
    if holder(db, game) == faction:
        e = espionage or {}
        use = bool(e.get("use"))
        decide(db, game, faction, use, e.get("target") if use else None)
    gv = dict(game.game_variables or {})
    done = _t1_ready(game)
    if faction not in done:
        done.append(faction)
    gv["tm_t1_ready"] = {"turn": 1, "players": done}
    de._tm_save_gv(db, game, gv)
    de._log(db, game.id, 1, uid, uname, "tm_t1_ready", {"faction": faction})
    maybe_run(db, game, uid, uname)
    return view(db, game, faction)


def _rest_done(db, game) -> bool:
    """Is everything before the Headlines over (the Diplomacy Phase, or on
    Turn 1 every player ready)?"""
    if _turn(game) == 1:
        return all(f in _t1_ready(game) for f in ORDER if de._tm_res_player(game, f))
    from . import tm_diplomacy
    ph = db.query(models.CastleDiplomacyPhase).filter(
        models.CastleDiplomacyPhase.game_id == game.id,
        models.CastleDiplomacyPhase.turn_number == _turn(game)).first()
    return bool(ph and ph.status == "completed") and tm_diplomacy.done(db, game)

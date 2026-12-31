"""Castles of Sand: the timers of the cards in Ongoing Events (games/cos/timers.py)."""
import copy

from app.castle import models as cm
from app.castle.games.cos import decks as D, timers as T


def test_the_printed_timer_and_the_tick():
    assert T.printed("Place this card with a 6 turn timer in Ongoing Events.") == 6
    assert T.printed("Assign this card and a 2 turn timer to that Noble.") == 2
    assert T.printed("No timer here.") is None
    gv = {}
    T.set_timer(gv, 5, "Off-board War", 2)
    T.set_timer(gv, 6, "Extreme Weather", 1)
    T.set_timer(gv, 7, "Gone", 3)
    lines = T.tick(gv, [5, 6])               # 7 is no longer in play
    assert gv[T.KEY] == {"5": {"left": 1, "name": "Off-board War"}, "6": {"left": 0, "name": "Extreme Weather"}}
    assert any("Extreme Weather" in l and "run out" in l for l in lines)
    T.tick(gv, [5, 6])
    assert gv[T.KEY]["5"]["left"] == 0 and gv[T.KEY]["6"]["left"] == 0      # stays at 0 till discarded
    T.set_timer(gv, 5, "Off-board War", 6)
    T.tick(gv, [5, 6], times=6)              # a short Pass Time
    assert gv[T.KEY]["5"]["left"] == 0
    assert T.set_timer(gv, 6, "Extreme Weather", None) and "6" not in gv[T.KEY]
    assert len(T.remove_all(gv)) == 1 and gv[T.KEY] == {}


def test_the_timer_route_and_the_interim(new_game, db, player_api):
    g = new_game("cos")
    gid = g["id"]
    game = db.get(cm.CastleGame, gid)
    inst = db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, state="in_play").first()
    api = player_api("p1")
    r = api("POST", f"/games/{gid}/cos/timer", params={"faction": "jerusalem"}, json={"instance_id": inst.id, "left": 3})
    assert r.json()["timers"][str(inst.id)]["left"] == 3
    hand = db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, state="in_hand").first()
    assert api("POST", f"/games/{gid}/cos/timer", params={"faction": "jerusalem"},
               json={"instance_id": hand.id, "left": 3}, ok=False).status_code == 400
    assert api("POST", f"/games/{gid}/cos/timer", params={"faction": "jerusalem"},
               json={"instance_id": inst.id, "left": 99}, ok=False).status_code == 400
    db.expire_all()
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="cos_timer").count() == 1


def _dominant_with(db, gid, nid, **cos):
    """The player phase, with this Main Event face down in front of Jerusalem."""
    game = db.get(cm.CastleGame, gid)
    inst = db.query(cm.CastleGameCardInstance).join(cm.CastleCard).filter(
        cm.CastleGameCardInstance.game_id == gid, cm.CastleCard.card_natural_id == nid).one()
    inst.state, inst.held_by_player_id = "in_hand", next(p.id for p in game.players if p.faction == "jerusalem")
    gv = copy.deepcopy(game.game_variables)
    gv["cos"].update({"stage": "player", "turn_in_year": 1, "dominant": "jerusalem", "active": "jerusalem", "revealed": False,
                      "passed": [], "event": None, "neutralized": None, "acted": False, **cos})
    gv["cos_secret"]["main"] = {"jerusalem": {"id": inst.id, "cp": 0}}
    game.game_variables = gv
    db.commit()
    return inst.id


def test_a_card_its_text_keeps_goes_to_the_active_events(new_game, db, player_api):
    """"I started with Antioch playing Pontiff Supports the See of Antioch. The card should go to
    the Active Events area" (Daniel Hartsig, 31 Dec 2026), its timer started; neutralized, a unique
    card too goes to the discard pile."""
    gid = new_game("cos")["id"]
    api = {f: player_api(w) for f, w in (("jerusalem", "p1"), ("antioch", "p2"), ("seljuk", "p6"))}
    y = lambda f, **b: api[f]("POST", f"/games/{gid}/cos/year", params={"faction": f}, json=b).json()
    state = lambda i: (db.expire_all(), db.get(cm.CastleGameCardInstance, i).state)[1]
    timers = lambda: (db.expire_all(), db.get(cm.CastleGame, gid).game_variables.get(T.KEY) or {})[1]
    for nid, left in (("COS-084", None), ("COS-053", 6), ("COS-001", 6)):
        iid = _dominant_with(db, gid, nid)
        r = y("jerusalem", action="reveal")
        assert state(iid) == "in_play", nid
        assert (timers().get(str(iid)) or {}).get("left") == left, nid
    iid = _dominant_with(db, gid, "COS-075")                      # unique, 3 turns; Antioch has the CP to stop it
    cp = dict(db.get(cm.CastleGame, gid).game_variables["cos"]["cp"], antioch=22)
    iid = _dominant_with(db, gid, "COS-075", cp=cp)
    y("jerusalem", action="reveal")
    assert state(iid) == "in_play" and timers()[str(iid)]["left"] == 3
    r = y("antioch", action="neutralize", key="cp", card=iid)
    assert r["cos"]["cp"]["antioch"] == 2 and "Antioch neutralizes Danishmends Support Coup" in r["lines"][0]
    assert state(iid) == "discarded" and str(iid) not in timers()
    # a card that keeps nothing: the unique ones out of play, the others to the discard pile
    iid = _dominant_with(db, gid, "COS-045")
    y("jerusalem", action="reveal")
    assert state(iid) == "discarded"


def test_every_card_for_the_ongoing_events_stays_there(new_game, db):
    new_game("cos")
    cards = db.query(cm.CastleCard).filter(cm.CastleCard.game_type_code == "cos", cm.CastleCard.deck_type.in_(D.EVENT_DECKS)).all()
    kept = {c.card_natural_id for c in cards if D.played_to(c) == "in_play"}
    ongoing = {c.card_natural_id for c in cards if "ongoing event" in (c.description or "").lower()}
    assert len(ongoing) >= 38 and ongoing <= kept
    assert all(c.card_natural_id in kept for c in cards if T.printed(c.description))
    assert not kept & {"COS-037", "COS-045", "COS-237", "COS-255", "COS-256"}         # "nullified by this card" keeps nothing


def test_the_genoese_of_1110_have_3_turns_left(new_game, db):
    gid = new_game("cos")["id"]
    gv = db.get(cm.CastleGame, gid).game_variables
    (iid, t), = gv[T.KEY].items()
    inst = db.get(cm.CastleGameCardInstance, int(iid))
    assert t == {"left": 3, "name": "Genoese Assistance Available"} and inst.state == "in_play"
    assert inst.card.card_natural_id == "COS-069"


def test_a_response_played_from_the_hand(new_game, db, player_api):
    """It stays on the table when its text says so, with its timer, and who has 20 CP may neutralize it."""
    gid = new_game("cos")["id"]
    game = db.get(cm.CastleGame, gid)
    _dominant_with(db, gid, "COS-045", cp={**game.game_variables["cos"]["cp"], "seljuk": 20})
    inst = db.query(cm.CastleGameCardInstance).join(cm.CastleCard).filter(
        cm.CastleGameCardInstance.game_id == gid, cm.CastleCard.card_natural_id == "COS-259").one()
    inst.state, inst.held_by_player_id = "in_hand", next(p.id for p in game.players if p.faction == "antioch")
    db.commit()
    iid = inst.id
    r = player_api("p2")("POST", f"/games/{gid}/cards/{iid}/play", params={"faction": "antioch"}, json={"play_type": "event"})
    assert r.status_code < 300, r.text
    db.expire_all()
    gv = db.get(cm.CastleGame, gid).game_variables
    assert db.get(cm.CastleGameCardInstance, iid).state == "in_play" and gv[T.KEY][str(iid)]["left"] == 6
    assert gv["cos"]["responses"][0]["by"] == "antioch" and gv["cos"]["responses"][0]["ask"] == ["seljuk"]
    r = player_api("p6")("POST", f"/games/{gid}/cos/year", params={"faction": "seljuk"},
                         json={"action": "neutralize", "key": "cp", "card": iid}).json()
    db.expire_all()
    assert db.get(cm.CastleGameCardInstance, iid).state == "discarded" and r["cos"]["cp"]["seljuk"] == 0

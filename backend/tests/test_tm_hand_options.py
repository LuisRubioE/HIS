"""TM: a player's hand offers only what he may do now (the owner's request of 21 Dec 2026):
in his own impulse a card for CP or as an event, the event only if it can happen; out of
it only a response card, in a moment open for it. The moderator keeps every button."""
from app.castle import deck_engine as de
from app.castle import models as cm
from app.castle.games.tm import events as EV
from tests.test_tm_impulse_flow import _api, _game, _hand


_KIND = {"TM-042": ("Arquebusiers", "combat"), "TM-107": ("Beltraneja resistance", "event"), "TM-048": ("Ambush", "response"),
         "TM-061": ("Mercenary militias", "response"), "TM-058": ("Strategic Foresight", "response")}


def _give(db, game, p, nid):
    """The card nid into p's hand (its instance, or a new one; the card too if the test
    catalogue lacks it)."""
    card = db.query(cm.CastleCard).filter_by(game_type_code="tm", card_natural_id=nid).first()
    if card is None:
        name, kind = _KIND[nid]
        card = cm.CastleCard(game_type_code="tm", card_natural_id=nid, name=name, card_type=kind,
                             deck_type="main", ops_value=2)
        db.add(card)
        db.flush()
    inst = db.query(cm.CastleGameCardInstance).filter_by(game_id=game.id, card_id=card.id).first()
    if inst is None:
        inst = cm.CastleGameCardInstance(game_id=game.id, card_id=card.id, deck_type="main", turn_entered=1)
        db.add(inst)
    inst.state, inst.held_by_player_id = "in_hand", p.id
    db.commit()
    return inst


def _opts(player_api, gid, f):
    return {c["id"]: c.get("tm_play") for c in
            _api(player_api, f)("GET", f"/games/{gid}/hand", params={"faction": f}).json()}


def test_in_his_impulse_both_out_of_it_neither(new_game, player_api, db):
    game, ps = _game(new_game, db)
    gid = game.id
    mine = _hand(db, game, ps["muslim"])[0]
    o = _opts(player_api, gid, "muslim")[mine.id]
    assert o == {"ops": None, "event": None}
    theirs = _hand(db, game, ps["spain"])[0]
    o = _opts(player_api, gid, "spain")[theirs.id]
    assert o["ops"] and "Muslim" in o["ops"] and o["event"]


def test_the_moderator_in_a_player_s_view_sees_what_the_player_sees(new_game, player_api, admin_api, db):
    """The owner, 28 Dec 2026: out of his turn, no combat card, discard or resource offered. The page keeps
    a button for the moderator that shows them all, and the server still lets him play them."""
    game, ps = _game(new_game, db)
    gid = game.id
    combat = _give(db, game, ps["spain"], "TM-042")
    hand = admin_api("GET", f"/games/{gid}/hand", params={"faction": "spain"}).json()
    assert {c["id"]: c["tm_play"] for c in hand} == _opts(player_api, gid, "spain")
    o = next(c["tm_play"] for c in hand if c["id"] == combat.id)
    assert o["ops"] and o["event"]
    r = admin_api("POST", f"/games/{gid}/cards/{combat.id}/discard-hand", params={"faction": "spain"}, json={})
    assert r.status_code == 200, r.text
    # the rules not enforced: every button, for all
    db.expire_all()
    g = db.get(cm.CastleGame, gid)
    g.game_variables = dict(g.game_variables, tm_rules=dict(g.game_variables.get("tm_rules") or {}, enforce=False))
    db.commit()
    assert all(c.get("tm_play") is None for c in admin_api("GET", f"/games/{gid}/hand", params={"faction": "spain"}).json())


def test_an_event_that_cannot_happen_is_greyed_and_refused(new_game, player_api, db):
    game, ps = _game(new_game, db)
    gid = game.id
    inst = _give(db, game, ps["muslim"], "TM-107")          # the Beltranejos have not surrendered
    o = _opts(player_api, gid, "muslim")[inst.id]
    assert o["ops"] is None and "Beltranejos" in o["event"]
    r = _api(player_api, "muslim")("POST", f"/games/{gid}/cards/{inst.id}/play", params={"faction": "muslim"},
                                   json={"play_type": "event"}, ok=False)
    assert r.status_code == 400 and "Beltranejos" in r.json()["detail"]
    db.expire_all()
    assert db.get(cm.CastleGameCardInstance, inst.id).state == "in_hand"     # not spent


def test_response_cards_out_of_turn_only_in_their_moment(new_game, player_api, db):
    game, ps = _game(new_game, db)
    gid = game.id
    amb = _give(db, game, ps["spain"], "TM-048")             # Ambush: the battle panel
    merc = _give(db, game, ps["spain"], "TM-061")            # Mercenary Militias: a moment, from Turn 3
    o = _opts(player_api, gid, "spain")
    assert o[amb.id]["ops"] and "panel" in o[amb.id]["event"]
    assert o[merc.id]["ops"] and "from Turn 3" in o[merc.id]["event"]
    # in the moment open before Portugal's impulse, Strategic Foresight may be played by Spain
    fore = _give(db, game, ps["spain"], "TM-058")
    g = db.get(cm.CastleGame, gid)
    gv = dict(g.game_variables or {})
    st = {"turn": 1, "n": 1, "current": "portugal", "passes": 1,
          "log": [{"n": 1, "player": "muslim", "kind": "pass", "card": None, "cp": 0, "done": True}]}
    gv.update(tm_impulse=st)
    gv[de.GATE] = {"turn": st.get("turn"), "n": st.get("n"), "next": "portugal", "waiting": ["spain"]}
    g.game_variables = gv
    db.commit()
    db.expire_all()
    g = db.get(cm.CastleGame, gid)
    assert de.tm_gate(g.game_variables, g.current_turn or 1)
    o = _opts(player_api, gid, "spain")
    assert o[fore.id]["event"] is None and o[fore.id]["ops"]          # its event, never its CP
    assert "from Turn 3" in o[merc.id]["event"]                            # Mercenary Militias: not yet
    assert o[amb.id]["event"]                                         # Ambush: still its panel
    o = _opts(player_api, gid, "portugal")                            # not before his own impulse
    assert all(v["ops"] for v in o.values())


def test_event_problem_matches_the_resolution():
    gv = {"tm_impulse": {"turn": 1, "n": 1, "current": "france", "passes": 0,
                         "log": [{"player": "france", "kind": "ops", "cp": 3}]}}
    assert "first card" in EV.event_problem(gv, 1, "TM-072", "france")
    assert EV.event_problem(gv, 1, "TM-072", "france", headline=True) is None
    assert EV.event_problem({}, 1, "TM-072", "france") is None
    assert "Isabella" in EV.event_problem({}, 1, "TM-037", "spain")
    assert EV.event_problem({"rulers": {"spain": "ferdinand_ii"}}, 1, "TM-037", "spain") is None
    assert EV.event_problem({"beltranejos_surrender": True}, 1, "TM-107", "spain") is None
    assert "surrendered" in EV.event_problem({"nasrids_surrender": True}, 1, "TM-084", "muslim")
    assert EV.event_problem({}, 1, "TM-001", "spain") is None

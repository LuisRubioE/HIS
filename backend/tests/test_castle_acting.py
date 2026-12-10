"""Who may act in a game (castle/acting.py):

- a site admin has no moderator powers in a game: he may be playing it;
- the holder of the moderator seat may act for any player's faction, and the
  journal says so ("the moderator, for X");
- the routes that changed the game with no seat check now need one.
"""
from types import SimpleNamespace

from app.castle import acting
from app.castle import models as cm
from app.castle.games.common import diplomacy_db

from tests.seeding import FACTIONS


_n = [0]


def _game(admin_api, users, seats):
    """A TM game created by the admin with the given {faction: user name}."""
    players = [{"faction": f, "user_id": users[u]["id"]} for f, u in seats.items()]
    _n[0] += 1
    return admin_api("POST", "/games", json={"game_type_code": "tm", "name": f"acting {_n[0]}",
                                             "players": players}).json()["id"]


def test_a_site_admin_who_plays_has_no_moderator_powers(admin_api, player_api, users):
    seats = dict(zip(FACTIONS["tm"], ["p1", "p2", "admin", "p4"]), moderator="p5")
    gid = _game(admin_api, users, seats)
    mod = player_api("p5")
    # the moderator's tools: refused to the admin, who plays Spain (and created the game)
    for method, path, body in (("POST", f"/games/{gid}/admin/snapshot", None),
                               ("POST", f"/games/{gid}/admin/repair-setup", None),
                               ("GET", f"/games/{gid}/shown-cards", None),
                               ("GET", f"/games/{gid}/admin/history", None),
                               ("POST", f"/games/{gid}/rulers/spain/revive", None)):
        r = admin_api(method, path, json=body, ok=False)
        assert r.status_code == 403, (path, r.status_code, r.text[:200])
    # his own seat still plays
    assert admin_api("GET", f"/games/{gid}/hand", params={"faction": "spain"}).status_code == 200
    # nor may he act for another player, as the moderator may
    assert admin_api("GET", f"/games/{gid}/hand", params={"faction": "france"}, ok=False).status_code == 403
    assert mod("POST", f"/games/{gid}/admin/snapshot").status_code < 300
    assert mod("GET", f"/games/{gid}/hand", params={"faction": "france"}).status_code == 200


def test_a_site_admin_with_no_seat_cannot_change_the_game(admin_api, player_api, users):
    seats = dict(zip(FACTIONS["tm"], ["p1", "p2", "p3", "p4"]), moderator="p5")
    gid = _game(admin_api, users, seats)
    r = admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"x": 1}}, ok=False)
    assert r.status_code == 403
    # his organisational and debugging tools remain, outside the game
    assert admin_api("GET", f"/games/{gid}/admin/history").status_code == 200


def test_the_moderator_acts_for_a_player_and_the_journal_says_so(new_game, admin_api, player_api, db):
    gid = new_game("tm")["id"]                 # the admin holds the moderator seat here
    e = admin_api("POST", f"/games/{gid}/message", json={"message": "Spain moves", "faction": "spain"}).json()
    assert e["user_name"].endswith("(the moderator, for Spain)")
    row = db.get(cm.CastleActionLog, e["id"])
    assert row.action_data["by_moderator"] == "spain"
    # a write naming the faction in ?faction= is marked too
    admin_api("PATCH", f"/games/{gid}/variables", params={"faction": "france"},
              json={"game_variables": {"note": 1}})
    db.expire_all()
    last = (db.query(cm.CastleActionLog).filter_by(game_id=gid)
            .order_by(cm.CastleActionLog.sequence_number.desc()).first())
    assert last.action_data.get("by_moderator") == "france" and "(the moderator, for France)" in last.user_name
    # the moderator speaking as himself is not marked
    e = admin_api("POST", f"/games/{gid}/message", json={"message": "a ruling", "faction": "moderator"}).json()
    assert "for" not in e["user_name"]
    # a player naming another faction gets nothing of it
    p1 = player_api("p1")
    e = p1("POST", f"/games/{gid}/message", json={"message": "hm", "faction": "spain"}).json()
    assert "moderator" not in e["user_name"]
    assert p1("GET", f"/games/{gid}/hand", params={"faction": "spain"}, ok=False).status_code == 403


def test_routes_that_had_no_seat_check(new_game, admin_api, player_api):
    gid = new_game("tm")["id"]
    out = player_api("p7")                      # not in this game
    for path, body in ((f"/games/{gid}/tm/apply-forced-events", None),
                       (f"/games/{gid}/tm/boabdil", {"decision": "no"}),
                       (f"/games/{gid}/active-events/1/resolve", {"action": "discard"})):
        r = out("POST", path, json=body, ok=False)
        assert r.status_code == 403, (path, r.status_code, r.text[:200])
    # the Royal Weddings are Spain's (19); a Cartography marker its taker's (16.6)
    muslim = player_api("p1")
    assert muslim("POST", f"/games/{gid}/tm/weddings", json={"action": "death"}, ok=False).status_code == 403
    r = muslim("POST", f"/games/{gid}/tm/cartography", json={"zone": "ocean_2", "player": "spain"}, ok=False)
    assert r.status_code == 403


def test_the_moderator_acting_counts_in_diplomacy():
    game = SimpleNamespace(players=[SimpleNamespace(user_id=1, faction="moderator"),
                                    SimpleNamespace(user_id=2, faction="spain")])
    user = SimpleNamespace(id=1)
    sess = SimpleNamespace(info={})
    assert diplomacy_db.actor(game, user, sess).factions == frozenset({"moderator"})
    sess.info[acting.KEY] = "spain"
    a = diplomacy_db.actor(game, user, sess)
    assert a.factions == frozenset({"moderator", "spain"}) and a.moderator
    # a player never gains a faction from the mark (only the moderator sets it)
    assert diplomacy_db.actor(game, SimpleNamespace(id=2), sess).factions == frozenset({"spain"})


def test_the_moderator_puts_a_drawn_card_back_on_top_of_the_deck(new_game, admin_api, db):
    gid = new_game("tm")["id"]
    deck = (db.query(cm.CastleGameCardInstance)
            .filter_by(game_id=gid, state="in_deck", deck_type="main")
            .order_by(cm.CastleGameCardInstance.draw_order.asc().nullslast(), cm.CastleGameCardInstance.id).all())
    assert len(deck) > 2
    last = deck[-1]
    admin_api("POST", f"/games/{gid}/admin/move-card",
              json={"instance_id": last.id, "target_state": "in_deck", "deck_position": "top"})
    db.expire_all()
    first = (db.query(cm.CastleGameCardInstance)
             .filter_by(game_id=gid, state="in_deck", deck_type="main")
             .order_by(cm.CastleGameCardInstance.draw_order.asc().nullslast(), cm.CastleGameCardInstance.id).first())
    assert first.id == last.id                      # the next card drawn
    r = admin_api("POST", f"/games/{gid}/admin/move-card", ok=False,
                  json={"instance_id": last.id, "target_state": "discarded", "deck_position": "top"})
    assert r.status_code == 400


def test_the_moderator_clears_a_stuck_pending_state(new_game, admin_api, player_api, db):
    gid = new_game("tm")["id"]
    game = db.get(cm.CastleGame, gid)
    game.game_variables = dict(game.game_variables or {}, tm_siege_retreats=[{"space": "x", "player": "spain"}])
    db.commit()
    assert player_api("p1")("GET", f"/games/{gid}/mod/pending", ok=False).status_code == 403
    rows = admin_api("GET", f"/games/{gid}/mod/pending").json()["pending"]
    assert [r["key"] for r in rows] == ["tm_siege_retreats"]
    assert admin_api("POST", f"/games/{gid}/mod/clear-pending", ok=False,
                     json={"key": "tm_markers"}).status_code == 400          # not a pending state
    r = admin_api("POST", f"/games/{gid}/mod/clear-pending",
                  json={"key": "tm_siege_retreats", "reason": "the besieger left"}).json()
    assert r["pending"] == [] and r["snapshot_id"]
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    assert "tm_siege_retreats" not in game.game_variables
    snap = db.get(cm.CastleSnapshot, r["snapshot_id"])
    assert snap.reason == "mod_clear"
    log = (db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="mod_cleared_pending").one())
    assert log.action_data["reason"] == "the besieger left"


def test_the_moderator_chooses_romanos_unrest_for_a_power(new_game, admin_api, player_api, db):
    from app.castle import deck_engine
    gid = new_game("pip")["id"]
    game = db.get(cm.CastleGame, gid)
    two = sorted(deck_engine._PIP_KEY_CITIES)[:2]          # two keys Byzantium controls, for the test
    game.game_variables = dict(game.game_variables or {},
                               pip_markers=[{"city": c, "kind": "control", "power": "byzantium"} for c in two],
                               pip_romanos={"active": True, "pickers": ["seljuk", "hre"], "picks": {}, "turn": 1})
    db.commit()
    keys = deck_engine._pip_romanos_eligible_keys(game)
    assert len(keys) >= 2
    # another player may not choose for the Seljuk; the moderator may
    r = player_api("p2")("POST", f"/games/{gid}/pip/romanos/pick", json={"faction": "seljuk", "city": keys[0]}, ok=False)
    assert r.status_code == 403
    admin_api("POST", f"/games/{gid}/pip/romanos/pick", json={"faction": "seljuk", "city": keys[0]})
    db.expire_all()
    line = (db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="pip_romanos_unrest")
            .order_by(cm.CastleActionLog.sequence_number.desc()).first())
    assert line.action_data["by_moderator"] == "seljuk" and line.user_name.endswith("(the moderator, for Seljuk)")


def test_a_named_faction_in_the_ocean_actions_must_be_the_callers(new_game, admin_api, player_api):
    gid = new_game("tm")["id"]
    r = player_api("p1")("POST", f"/games/{gid}/tm/colonies/ocean/ocean_1/random-to-hand",
                         params={"faction": "spain"}, ok=False)
    assert r.status_code == 403                    # Muslim naming Spain


def test_the_moderator_sees_a_cos_power_as_its_player(new_game, admin_api, player_api):
    gid = new_game("cos")["id"]
    assert admin_api("GET", f"/games/{gid}/cos/year/mine", params={"faction": "antioch"}).status_code == 200
    r = player_api("p1")("GET", f"/games/{gid}/cos/year/mine", params={"faction": "antioch"}, ok=False)
    assert r.status_code == 403

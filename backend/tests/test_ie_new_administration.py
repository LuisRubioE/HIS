"""IE-022 New Administration and the National Goals of turns 1, 3 and 5 (fixed 22 Dec 2026).

The card: "Draw three NG cards. Secretly select one and return the other two to your NG
deck. Then if you have 4 NG cards return one to the deck." The bug: with the redraw still
pending, the turn's own draw was taken for it (it did not count for the turn and, on Turn 1
with no National Goal in hand, could not be chosen: the turn stood still); and a card from
the hand had to go back even with fewer than four."""
from tests.seeding import FACTIONS


def _setup(new_game, db, admin_api):
    from app.castle import models as cm
    gid = new_game("ie")["id"]
    db.expire_all()
    g = db.get(cm.CastleGame, gid)
    for p in g.players:
        if p.faction != "moderator":
            p.passed_current_turn = True          # the end of Turn 1: everyone has passed
    db.commit()
    return gid


def _player(db, gid, faction):
    from app.castle import models as cm
    db.expire_all()
    return next(p for p in db.get(cm.CastleGame, gid).players if p.faction == faction)


def _set_extra(db, gid, faction, **kw):
    p = _player(db, gid, faction)
    p.extra_state = dict(p.extra_state or {}, **kw)
    db.commit()


def _held(player_api, gid, who, faction):
    return [c["id"] for c in player_api(who)("GET", f"/games/{gid}/ie/ng/hand", params={"faction": faction}).json()
            if c["state"] == "in_hand"]


def test_the_turn_draw_counts_for_the_turn_with_a_redraw_pending(new_game, db, admin_api, player_api):
    gid = _setup(new_game, db, admin_api)
    f = next(x for x in FACTIONS["ie"] if x != "germany")
    who = f"p{FACTIONS['ie'].index(f) + 1}"
    api = player_api(who)
    _set_extra(db, gid, f, pending_new_admin=True)          # New Administration played this turn
    drawn = api("POST", f"/games/{gid}/ie/ng/draw", params={"faction": f}).json()
    r = api("POST", f"/games/{gid}/ie/ng/select", params={"faction": f}, json={"keep_instance_id": drawn[0]["id"]}, ok=False)
    assert r.status_code == 200, r.text                         # no card to give back on Turn 1: it used to refuse
    p = _player(db, gid, f)
    assert 1 in p.extra_state["ng_selected_turns"]               # it counts for the turn
    assert p.extra_state.get("pending_new_admin")                # the redraw is still owed
    # the redraw: one more, nothing back with two in hand
    drawn = api("POST", f"/games/{gid}/ie/ng/draw", params={"faction": f, "new_admin": "true"}).json()
    held = _held(player_api, gid, who, f)
    r = api("POST", f"/games/{gid}/ie/ng/select", params={"faction": f},
            json={"keep_instance_id": drawn[0]["id"], "return_from_hand_instance_id": held[0]}, ok=False)
    assert r.status_code == 400 and "only when you would hold 4" in r.text
    r = api("POST", f"/games/{gid}/ie/ng/select", params={"faction": f}, json={"keep_instance_id": drawn[0]["id"]}, ok=False)
    assert r.status_code == 200, r.text
    assert len(_held(player_api, gid, who, f)) == 2
    assert not _player(db, gid, f).extra_state.get("pending_new_admin")


def test_with_four_one_goes_back(new_game, db, admin_api, player_api):
    from app.castle import models as cm
    gid = _setup(new_game, db, admin_api)
    f = next(x for x in FACTIONS["ie"] if x != "germany")
    who = f"p{FACTIONS['ie'].index(f) + 1}"
    api = player_api(who)
    p = _player(db, gid, f)
    deck = db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, deck_type="ng", state="in_deck",
                                                         held_by_player_id=p.id).order_by(cm.CastleGameCardInstance.id).all()
    for inst in deck[:3]:                                        # three National Goals held already
        inst.state = "in_hand"
    db.commit()
    _set_extra(db, gid, f, pending_new_admin=True)
    drawn = api("POST", f"/games/{gid}/ie/ng/draw", params={"faction": f, "new_admin": "true"}).json()
    r = api("POST", f"/games/{gid}/ie/ng/select", params={"faction": f}, json={"keep_instance_id": drawn[0]["id"]}, ok=False)
    assert r.status_code == 400 and "4 National Goals" in r.text
    held = _held(player_api, gid, who, f)
    r = api("POST", f"/games/{gid}/ie/ng/select", params={"faction": f},
            json={"keep_instance_id": drawn[0]["id"], "return_from_hand_instance_id": held[0]}, ok=False)
    assert r.status_code == 200, r.text
    assert len(_held(player_api, gid, who, f)) == 3
    assert not _player(db, gid, f).extra_state.get("pending_new_admin")


def test_the_redraw_first_then_the_turn_draw(new_game, db, admin_api, player_api):
    """The other order: the redraw taken first (on Turn 1 there is nothing to give back), then the
    turn's own; each is read from its journal line."""
    gid = _setup(new_game, db, admin_api)
    f = next(x for x in FACTIONS["ie"] if x != "germany")
    who = f"p{FACTIONS['ie'].index(f) + 1}"
    api = player_api(who)
    _set_extra(db, gid, f, pending_new_admin=True)
    drawn = api("POST", f"/games/{gid}/ie/ng/draw", params={"faction": f, "new_admin": "true"}).json()
    r = api("POST", f"/games/{gid}/ie/ng/select", params={"faction": f}, json={"keep_instance_id": drawn[0]["id"]}, ok=False)
    assert r.status_code == 200, r.text
    p = _player(db, gid, f)
    assert not p.extra_state.get("pending_new_admin") and 1 not in (p.extra_state.get("ng_selected_turns") or [])
    drawn = api("POST", f"/games/{gid}/ie/ng/draw", params={"faction": f}).json()
    r = api("POST", f"/games/{gid}/ie/ng/select", params={"faction": f}, json={"keep_instance_id": drawn[0]["id"]}, ok=False)
    assert r.status_code == 200, r.text
    assert 1 in _player(db, gid, f).extra_state["ng_selected_turns"]
    assert len(_held(player_api, gid, who, f)) == 2

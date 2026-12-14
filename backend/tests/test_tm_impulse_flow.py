"""TM: ending an impulse, passing for one impulse or for good, and whom the table
waits for (the table's requests of 14 Dec 2026; 11.0)."""
from app.castle import deck_engine as de
from app.castle import models as cm
from app.castle.games.tm import impulses as I
from tests.conftest import FACTIONS


def test_everyone_passed_counts_the_passes_in_a_row():
    st = I.fresh(1, set())
    for p, k in (("muslim", "ops"), ("portugal", "pass"), ("spain", "pass"), ("france", "pass")):
        st, _ = I.note(st, 1, p, k, set())
    assert not I.everyone_passed(st, 1, I.ORDER, set())          # the Muslim played a card
    st, _ = I.note(st, 1, "muslim", "pass", set())
    assert I.everyone_passed(st, 1, I.ORDER, set())
    st, _ = I.note(st, 1, "portugal", "ops", set())
    assert not I.everyone_passed(st, 1, I.ORDER, set())
    st, _ = I.note(st, 1, "spain", "pass", set())
    assert I.everyone_passed(st, 1, ["spain", "portugal"], set()) is False
    assert I.everyone_passed(st, 1, ["spain"], set())
    assert I.everyone_passed(st, 1, ["spain", "muslim"], {"muslim"})   # passed for good earlier


def test_an_impulse_is_ended_once_by_its_player():
    st, _ = I.note(I.fresh(1, set()), 1, "muslim", "ops", set(), card="C", cp=3)
    assert I.open_impulse(st, 1)["player"] == "muslim" and I.cp_left(st, 1, "muslim") == 3
    try:
        I.close(st, 1, "spain")
        raise AssertionError("Spain has no impulse")
    except ValueError:
        pass
    st = I.close(st, 1, "muslim")
    assert I.open_impulse(st, 1) is None
    try:
        I.close(st, 1, "muslim")
        raise AssertionError("ended twice")
    except ValueError as e:
        assert "already" in str(e)


def _game(new_game, db):
    g = new_game("tm")
    game = db.get(cm.CastleGame, g["id"])
    ps = {p.faction: p for p in game.players}
    # one plain card each (a Home card or a Mandatory Event in hand forbids passing)
    for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=game.id, state="in_hand"):
        i.state, i.held_by_player_id = "discarded", None
    db.flush()
    plain = [i for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=game.id, deck_type="main")
             if not de._is_home(i.card) and not de._is_mandatory(i.card)]
    for k, f in enumerate(I.ORDER):
        if de._admin_limit(game, f):          # Louis XI, admin 0, may not pass with a card in hand
            plain[k].state, plain[k].held_by_player_id = "in_hand", ps[f].id
    db.commit()
    return game, ps


def _api(player_api, f):
    return player_api(f"p{FACTIONS['tm'].index(f) + 1}")


def test_a_pass_for_one_impulse_and_the_phase_ending(new_game, player_api, db):
    game, ps = _game(new_game, db)
    gid = game.id
    _api(player_api, "muslim")("POST", f"/games/{gid}/end-turn", params={"faction": "muslim", "once": True})
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    ps = {p.faction: p for p in game.players}
    assert not ps["muslim"].passed_current_turn                   # not skipped later
    assert game.game_variables["tm_impulse"]["current"] == "portugal"
    w = _api(player_api, "spain")("GET", f"/games/{gid}/tm/waiting").json()
    assert w["who"] == ["portugal"] and w["phase"] == "Action Phase"
    _api(player_api, "portugal")("POST", f"/games/{gid}/end-turn", params={"faction": "portugal"})      # for good
    _api(player_api, "spain")("POST", f"/games/{gid}/end-turn", params={"faction": "spain", "once": True})
    db.expire_all()
    assert db.get(cm.CastleGame, gid).game_variables["tm_impulse"]["current"] == "france"
    _api(player_api, "france")("POST", f"/games/{gid}/end-turn", params={"faction": "france", "once": True})
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    assert all(p.passed_current_turn for p in game.players if p.faction in I.ORDER)   # four passes in a row (11.0)
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_action_phase_over").count() == 1
    rows = [r.action_data for r in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="player_passed")]
    assert [bool(r.get("once")) for r in rows] == [True, False, True, False]   # France, no card: for good


def test_ending_an_impulse_says_who_is_next(new_game, player_api, db):
    game, ps = _game(new_game, db)
    gid = game.id
    de.tm_impulse_note(db, game, ps["muslim"], "ops", None, "t", cp=2)
    db.commit()
    w = _api(player_api, "spain")("GET", f"/games/{gid}/tm/waiting").json()
    assert w["who"] == ["muslim"] and "2 CP left" in w["what"]
    bad = _api(player_api, "spain")("POST", f"/games/{gid}/tm/impulse/done", params={"faction": "spain"}, ok=False)
    assert bad.status_code == 400
    r = _api(player_api, "muslim")("POST", f"/games/{gid}/tm/impulse/done", params={"faction": "muslim"}).json()
    assert r["next"] == "portugal"
    row = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_impulse_done").one()
    assert row.action_data == {"faction": "muslim", "next": "portugal", "cp_left": 2}
    w = _api(player_api, "spain")("GET", f"/games/{gid}/tm/waiting").json()
    assert w["who"] == ["portugal"]

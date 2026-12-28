"""The end of a game confirmed by its moderator (docs/CASTLE_DESHACER_DISENO.md, 6;
castle/game_end.py): without a moderator a game ends at once, as before; with
one, the end waits, the players cannot change the game (the chat stays open),
nothing is revealed until the moderator confirms; undoing the decision that
ended it, or reverting a TM victory, lets the game go on."""
from app.castle import commands, deck_engine, models as cm
from tests.conftest import FACTIONS


def _engine_command(db, game, verb, fn):
    commands.begin_command(db, game, verb=verb, http_method="TEST", route="-", args={})
    out = fn()
    db.commit()
    db.info.pop("castle_cmd", None)
    return out


def _end_the_great_war(db, gid, admin_api=None):
    """The Great War's last turn over. With admin_api (the moderator), set up through a
    recorded command, so the decisions after it can be undone."""
    gw = {"great_war": True, "war_turn": deck_engine.IE_WAR_MAX_TURN}
    if admin_api:
        admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": gw}, params={"faction": "moderator"})
        db.expire_all()
    else:
        game = db.get(cm.CastleGame, gid)
        game.game_variables = {**(game.game_variables or {}), **gw}
        db.commit()
    game = db.get(cm.CastleGame, gid)
    return _engine_command(db, game, "test.advance_turn",
                           lambda: deck_engine._advance_turn(db, game, None, "test", game.current_turn))


def _game(db, gid):
    db.expire_all()
    return db.get(cm.CastleGame, gid)


def _kinds(db, gid):
    return [e.action_type for e in db.query(cm.CastleActionLog).filter_by(game_id=gid)
            .order_by(cm.CastleActionLog.sequence_number)]


def test_without_a_moderator_the_game_ends_at_once(new_game, db):
    gid = new_game("ie", moderator=False)["id"]
    out = _end_the_great_war(db, gid)
    assert out["completed"] is True and not out.get("end_pending")
    game = _game(db, gid)
    assert game.status == "completed" and "castle_end_pending" not in game.game_variables
    assert "game_end_pending" not in _kinds(db, gid) and "rng_revealed" in _kinds(db, gid)
    assert db.query(cm.CastleUndoStep).filter_by(game_id=gid).count() > 0           # kept for its replay (castle/film.py)


def test_with_a_moderator_the_end_waits_and_the_players_are_frozen(new_game, admin_api, player_api, db):
    gid = new_game("ie")["id"]
    out = _end_the_great_war(db, gid)
    assert out["completed"] is False and out["end_pending"] is True
    game = _game(db, gid)
    assert game.status == "active" and game.game_variables["castle_end_pending"]["why"] == "great_war_ended"
    kinds = _kinds(db, gid)
    assert "game_end_pending" in kinds and "game_completed" not in kinds and "rng_revealed" not in kinds
    p1, f1 = player_api("p1"), FACTIONS["ie"][0]
    r = p1("POST", f"/games/{gid}/dice", json={"sides": 6, "count": 1}, params={"faction": f1}, ok=False)
    assert r.status_code == 409 and "moderator to confirm" in r.json()["detail"]
    p1("POST", f"/games/{gid}/message", json={"message": "gg"}, params={"faction": f1})     # the chat stays open
    admin_api("POST", f"/games/{gid}/dice", json={"sides": 6, "count": 1})                  # the moderator may
    r = admin_api("POST", f"/games/{gid}/advance-turn", params={"faction": "moderator"}, ok=False)
    assert r.status_code == 400 and "confirms the end" in r.json()["detail"]
    assert p1("POST", f"/games/{gid}/moderator/confirm-end", ok=False).status_code == 409    # frozen for them
    admin_api("POST", f"/games/{gid}/moderator/confirm-end")
    game = _game(db, gid)
    assert game.status == "completed" and game.completed_at is not None
    kinds = _kinds(db, gid)
    assert kinds.index("game_end_confirmed") < kinds.index("game_completed") < kinds.index("rng_revealed")
    assert admin_api("POST", f"/games/{gid}/moderator/confirm-end", ok=False).status_code == 409
    assert db.query(cm.CastleUndoStep).filter_by(game_id=gid).count() > 0          # its recipes stay for its replay
    assert p1("POST", f"/games/{gid}/moderator/confirm-end", ok=False).status_code == 403
    seq = db.query(cm.CastleCommand.seq).filter_by(game_id=gid).order_by(cm.CastleCommand.seq.desc()).first()[0]
    assert admin_api("POST", f"/games/{gid}/moderator/undo", json={"to_seq": seq}, ok=False).status_code == 409


def test_undoing_the_decision_that_ended_the_game_lets_it_go_on(new_game, admin_api, player_api, db):
    gid = new_game("ie")["id"]
    _end_the_great_war(db, gid, admin_api)
    assert db.query(cm.CastleUndoStep).filter_by(game_id=gid).count() > 0          # pending: the recipes stay
    ended = [d for d in admin_api("GET", f"/games/{gid}/moderator/undo").json()["decisions"]
             if d["verb"] == "test.advance_turn"][0]
    admin_api("POST", f"/games/{gid}/moderator/undo", json={"to_seq": ended["seq"]})
    game = _game(db, gid)
    assert game.status == "active" and "castle_end_pending" not in game.game_variables
    player_api("p1")("POST", f"/games/{gid}/dice", json={"sides": 6, "count": 1},
                     params={"faction": FACTIONS["ie"][0]})                                  # no longer frozen


def test_ie_last_turn_reveals_the_national_goals_only_when_confirmed(new_game, admin_api, db, monkeypatch):
    gid = new_game("ie")["id"]
    revealed = []
    monkeypatch.setattr(deck_engine, "_ie_reveal_all_ng", lambda *a, **k: revealed.append(1) or 3)
    game = db.get(cm.CastleGame, gid)
    game.max_turns = game.current_turn
    db.commit()
    out = _engine_command(db, game, "test.advance_turn",
                          lambda: deck_engine._advance_turn(db, game, None, "test", game.current_turn))
    assert out["end_pending"] is True and revealed == []
    admin_api("POST", f"/games/{gid}/moderator/confirm-end")
    assert revealed == [1]
    [done] = [e.action_data for e in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="game_completed").order_by(cm.CastleActionLog.id)]
    assert done["reason"] == "max_turns_reached" and done["ng_revealed"] == 3


def test_reverting_a_tm_victory_drops_the_pending_end(new_game, admin_api, db, monkeypatch):
    gid = new_game("tm")["id"]
    monkeypatch.setattr(deck_engine, "tm_autowin_players", lambda game: ["spain"])
    on_map = db.get(cm.CastleGame, gid).game_variables.get("tm_markers") or []
    admin_api("PATCH", f"/games/{gid}/variables",
              json={"game_variables": {"tm_board": True, "tm_markers": on_map}}, params={"faction": "moderator"})
    monkeypatch.undo()
    game = _game(db, gid)
    assert game.status == "active" and game.game_variables["castle_end_pending"]["why"] == "tm_automatic_victory"
    admin_api("POST", f"/games/{gid}/tm/victory/revert")
    game = _game(db, gid)
    assert game.status == "active" and "castle_end_pending" not in game.game_variables
    assert "tm_victory" not in game.game_variables


def test_with_the_undo_switched_off_the_end_is_immediate(new_game, db, monkeypatch):
    monkeypatch.setenv("CASTLE_UNDO", "off")
    gid = new_game("ie")["id"]
    out = _end_the_great_war(db, gid)
    assert out["completed"] is True
    assert _game(db, gid).status == "completed"

"""IE: the Turn marker on the map follows the game's turn, and the Great War
turn marker the war turn (the server moves them when the turn advances)."""
from app.castle import deck_engine, models as cm


def _space(db, gid, t):
    db.expire_all()
    ms = db.get(cm.CastleGame, gid).game_variables.get("ie_markers") or []
    return next((m.get("space") for m in ms if m.get("type") == t), None)


def _with_map(db, gid, turn_space="turn.1"):
    game = db.get(cm.CastleGame, gid)
    gv = dict(game.game_variables or {})
    gv["ie_board"] = True
    gv["ie_markers"] = [{"kind": "piece", "type": "turn", "space": turn_space},
                        {"kind": "piece", "type": "gw_turn", "space": "gwturn.0"}]
    gv["ie_end_steps_turn"] = game.current_turn   # keep the End Phase steps out of the way
    game.game_variables = gv
    db.commit()
    return game


def test_the_turn_marker_moves_with_the_turn(new_game, db, monkeypatch):
    g = new_game("ie")
    game = _with_map(db, g["id"])
    monkeypatch.setattr(deck_engine, "_ie_reset_turn_tracks", lambda *a, **k: None)
    deck_engine._advance_turn(db, game, None, "test", game.current_turn)
    db.commit()
    assert db.get(cm.CastleGame, g["id"]).current_turn == 2
    assert _space(db, g["id"], "turn") == "turn.2"
    assert any(e.action_type == "ie_turn_marker" for e in db.query(cm.CastleActionLog).filter_by(game_id=g["id"]).order_by(cm.CastleActionLog.id))


def test_a_stuck_marker_catches_up_on_the_next_turn(new_game, db, monkeypatch):
    g = new_game("ie")
    game = db.get(cm.CastleGame, g["id"])
    game.current_turn = 3
    db.commit()
    game = _with_map(db, g["id"], "turn.1")
    monkeypatch.setattr(deck_engine, "_ie_reset_turn_tracks", lambda *a, **k: None)
    deck_engine._advance_turn(db, game, None, "test", 3)
    db.commit()
    assert _space(db, g["id"], "turn") == "turn.4"


def test_the_great_war_turn_marker_follows_the_war_turn(new_game, db, monkeypatch):
    g = new_game("ie")
    game = _with_map(db, g["id"])
    gv = dict(game.game_variables)
    gv.update(great_war=True, war_turn=0)
    game.game_variables = gv
    db.commit()
    monkeypatch.setattr(deck_engine, "_ie_reset_turn_tracks", lambda *a, **k: None)
    deck_engine._advance_turn(db, game, None, "test", game.current_turn)
    db.commit()
    assert _space(db, g["id"], "gw_turn") == "gwturn.1"
    assert _space(db, g["id"], "turn") == "turn.1"


def test_a_game_without_the_map_is_left_alone(new_game, db):
    g = new_game("ie")
    game = db.get(cm.CastleGame, g["id"])
    gv = dict(game.game_variables or {})
    gv.pop("ie_board", None)
    game.game_variables = gv
    db.commit()
    deck_engine._ie_place_turn_markers(db, game, None, "test")
    db.commit()
    assert not any(e.action_type == "ie_turn_marker" for e in db.query(cm.CastleActionLog).filter_by(game_id=g["id"]).order_by(cm.CastleActionLog.id))

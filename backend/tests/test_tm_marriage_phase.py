"""Phase 6, the Marriage Resolution Phase (19), run by the server at the end of the turn."""
from app.castle import deck_engine as de
from app.castle import models as cm
from app.castle.games.tm import weddings as W


def test_the_phase_rolls_the_promoted_marriages_and_the_death_table_once(new_game, db):
    gid = new_game("tm")["id"]
    game = db.get(cm.CastleGame, gid)
    game.game_variables = dict(game.game_variables or {}, tm_weddings={"dowry": {"isabella": 3}})
    game.current_turn = 4
    db.commit()
    de._tm_marriage_phase(db, game, 4, None, "CASTLE")
    db.commit()
    logs = [r.action_data for r in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_wedding").order_by(cm.CastleActionLog.id)]
    assert any(d.get("action") == "wedding" and d.get("bride") == "isabella" and d.get("auto") for d in logs)
    w = W.wed_state(db.get(cm.CastleGame, gid).game_variables)
    if W.at_risk(W.wed_state({"tm_weddings": {}}), 4):
        assert 4 in w["deathTurns"]
    n = len(logs)
    de._tm_marriage_phase(db, db.get(cm.CastleGame, gid), 4, None, "CASTLE")      # once a turn
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_wedding").count() == n


def test_not_before_turn_3(new_game, db):
    gid = new_game("tm")["id"]
    game = db.get(cm.CastleGame, gid)
    de._tm_marriage_phase(db, game, 2, None, "CASTLE")
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_wedding").count() == 0

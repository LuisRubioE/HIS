"""Every way a game ends publishes its seed, and reopening a game continues in
a new epoch (docs/CASTLE_FASE0_DISENO.md, D11).

The code paths that set a game's status to "completed" today:
  1. deck_engine.tm_watch_autowin     TM automatic victory, read from the map
  2. deck_engine._advance_turn        TM Victory Determination Phase
  3. deck_engine._advance_war_turn    IE, the end of the Great War
  4. deck_engine._advance_turn        the last turn of any game (max_turns),
                                      covered through the API in test_seed_lifecycle.py
The recorder reveals the seed on the status change, whichever path made it.
In a game with a moderator every path waits for the moderator to confirm the
end first (castle/game_end.py): nothing is revealed before.
"""
from app.castle import commands, deck_engine, models as cm
from app.castle.rng import GameRng


def _rng_rows(db, gid):
    db.expire_all()
    return db.query(cm.CastleGameRng).filter_by(game_id=gid).order_by(cm.CastleGameRng.epoch).all()


def _revealed(db, gid):
    return [e.action_data["epoch"] for e in db.query(cm.CastleActionLog)
            .filter_by(game_id=gid, action_type="rng_revealed").order_by(cm.CastleActionLog.sequence_number)]


def _pending_then_confirmed(db, admin_api, gid):
    """The end waits for the moderator, the seed still secret; confirmed, it ends."""
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    assert game.status == "active" and game.game_variables.get("castle_end_pending")
    assert _revealed(db, gid) == []
    admin_api("POST", f"/games/{gid}/moderator/confirm-end")
    db.expire_all()
    assert db.get(cm.CastleGame, gid).status == "completed"
    assert "castle_end_pending" not in db.get(cm.CastleGame, gid).game_variables


def _engine_command(db, game, verb, fn):
    """Run an engine function as a command would: inside a recorded context."""
    commands.begin_command(db, game, verb=verb, http_method="TEST", route="-", args={})
    out = fn()
    db.commit()
    db.info.pop("castle_cmd", None)
    return out


def test_tm_automatic_victory_reveals_and_the_revert_button_reopens(new_game, admin_api, db, monkeypatch):
    g = new_game("tm")
    # Path 1: a map save on which a player holds every key needed (22.2).
    monkeypatch.setattr(deck_engine, "tm_autowin_players", lambda game: ["spain"])
    on_map = db.get(cm.CastleGame, g["id"]).game_variables.get("tm_markers") or []
    admin_api("PATCH", f"/games/{g['id']}/variables",
              json={"game_variables": {"tm_board": True, "tm_markers": on_map}}, params={"faction": "moderator"})
    _pending_then_confirmed(db, admin_api, g["id"])
    assert _revealed(db, g["id"]) == [0]
    monkeypatch.undo()

    # The real revert button (moderator): the game goes on...
    admin_api("POST", f"/games/{g['id']}/tm/victory/revert")
    db.expire_all()
    assert db.get(cm.CastleGame, g["id"]).status == "active"
    # ...and its next roll opens a new epoch, with a new seed.
    r = admin_api("POST", f"/games/{g['id']}/dice", json={"sides": 6, "count": 2}).json()
    rows = _rng_rows(db, g["id"])
    assert [(x.epoch, x.revealed_at is not None) for x in rows] == [(0, True), (1, False)]
    assert GameRng(bytes(rows[1].seed), 1, 0).dice(2) == r["results"]


def test_tm_victory_phase_reveals(new_game, admin_api, db, monkeypatch):
    g = new_game("tm")
    game = db.get(cm.CastleGame, g["id"])
    # Path 2: the Victory Determination Phase names a winner at the end of a turn.
    monkeypatch.setattr(deck_engine, "_tm_winter_upkeep", lambda *a, **k: None)
    monkeypatch.setattr(deck_engine, "_tm_victory_phase",
                        lambda *a, **k: {"type": "phase", "winners": ["france"]})
    out = _engine_command(db, game, "test.advance_turn",
                          lambda: deck_engine._advance_turn(db, game, None, "test", game.current_turn))
    assert out.get("completed") is False and out.get("end_pending") is True
    _pending_then_confirmed(db, admin_api, g["id"])
    assert _revealed(db, g["id"]) == [0]
    assert _rng_rows(db, g["id"])[0].revealed_at is not None


def test_ie_end_of_the_great_war_reveals(new_game, admin_api, db):
    g = new_game("ie")
    game = db.get(cm.CastleGame, g["id"])
    # Path 3: the Great War's last turn is over.
    game.game_variables = {**(game.game_variables or {}), "great_war": True,
                           "war_turn": deck_engine.IE_WAR_MAX_TURN}
    db.commit()
    _engine_command(db, game, "test.advance_turn",
                    lambda: deck_engine._advance_turn(db, game, None, "test", game.current_turn))
    _pending_then_confirmed(db, admin_api, g["id"])
    assert _revealed(db, g["id"]) == [0]


def test_a_game_that_never_rolled_has_nothing_to_reveal(new_game, admin_api, db):
    """A game whose seed was never opened ends without a reveal entry (and
    without error)."""
    g = new_game("ie")
    db.query(cm.CastleGameRng).filter_by(game_id=g["id"]).delete()
    db.commit()
    game = db.get(cm.CastleGame, g["id"])
    game.game_variables = {**(game.game_variables or {}), "great_war": True,
                           "war_turn": deck_engine.IE_WAR_MAX_TURN}
    db.commit()
    _engine_command(db, game, "test.advance_turn",
                    lambda: deck_engine._advance_turn(db, game, None, "test", game.current_turn))
    _pending_then_confirmed(db, admin_api, g["id"])
    assert _revealed(db, g["id"]) == []


def test_ie_prep_phase_message_fits_a_game_without_the_map(new_game, db):
    """IE games started before the map play without it: the Prep Phase line must
    not send them to a Player Displays tab they do not have."""
    g = new_game("ie")
    game = db.get(cm.CastleGame, g["id"])
    gv = dict(game.game_variables or {})
    gv.pop("ie_board", None)
    gv.pop("ie_markers", None)
    game.game_variables = gv
    db.commit()
    _engine_command(db, game, "test.advance_turn",
                    lambda: deck_engine._advance_turn(db, game, None, "test", game.current_turn))
    texts = [e.action_data.get("text", "") for e in db.query(cm.CastleActionLog)
             .filter_by(game_id=g["id"], action_type="message")]
    prep = [t for t in texts if t.startswith("🃏 Prep Phase")]
    assert prep and all("Player Displays" not in t for t in prep)
    assert not db.get(cm.CastleGame, g["id"]).game_variables.get("ie_board")   # still without the map

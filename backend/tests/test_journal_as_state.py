"""Rules the engine used to decide by reading the journal now read state
(docs/CASTLE_FASE1_DISENO.md, 6); a game older than this works the value out
once from the journal, the same answer as before, and keeps it."""
from app.castle import deck_engine as de
from app.castle import models as cm


def _log(db, gid, turn, action_type, data=None, iid=None):
    de._log(db, gid, turn, None, "test", action_type, data or {}, card_instance_id=iid)


def test_pip_an_event_fired_this_turn_is_state(new_game, db):
    g = db.get(cm.CastleGame, new_game("pip")["id"])
    assert not de._pip_event_fired_this_turn(db, g, "PIP-001")
    de._pip_note_event(db, g, "PIP-001")
    db.flush()
    assert de._pip_event_fired_this_turn(db, g, "PIP-001")
    assert (g.game_variables["pip_events_this_turn"]["ids"]) == ["PIP-001"]
    # a new turn: the list is stale by its turn number
    g.game_variables = dict(g.game_variables, pip_events_this_turn={"turn": 0, "ids": ["PIP-001"]})
    assert not de._pip_event_fired_this_turn(db, g, "PIP-001")


def test_pip_a_game_older_than_this_reads_its_journal_once(new_game, db):
    g = db.get(cm.CastleGame, new_game("pip")["id"])
    turn = de._current_turn(db, g.id)
    _log(db, g.id, turn, "play_event", {"card_natural_id": "PIP-007"})
    db.flush()
    assert "pip_events_this_turn" not in (g.game_variables or {})
    assert de._pip_event_fired_this_turn(db, g, "PIP-007")          # from the journal
    de._pip_note_event(db, g, "PIP-008")                             # first write keeps both
    assert g.game_variables["pip_events_this_turn"]["ids"] == ["PIP-007", "PIP-008"]


def test_tm_resolutions_are_counted_in_state_and_old_games_from_the_journal(new_game, db):
    g = db.get(cm.CastleGame, new_game("tm")["id"])
    inst = db.query(cm.CastleGameCardInstance).filter_by(game_id=g.id).first()
    _log(db, g.id, 1, "resolve_active_event", {}, iid=inst.id)        # an old game's resolution
    db.flush()
    assert de._tm_resolve_count(db, inst) == 1                        # read from the journal
    de._tm_note_resolution(db, g, inst)                               # the next one: backfill + 1
    db.flush()
    assert g.game_variables["tm_resolve_counts"] == {str(inst.id): 2}
    assert de._tm_resolve_count(db, inst) == 2
    _log(db, g.id, 1, "resolve_active_event", {}, iid=inst.id)        # the journal no longer decides
    assert de._tm_resolve_count(db, inst) == 2

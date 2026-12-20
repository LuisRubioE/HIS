"""The undo recipes (castle/undo_steps.py; docs/CASTLE_DESHACER_DISENO.md, PR 1): kept
by the recorder for every command, leading back to the state before it; the
fingerprint is the same as before; a recipe that fails never blocks the game.
The replayed cases check every recipe of real games (tests/test_replay_cases.py)."""
import pytest

from app.castle import models as cm
from app.castle import undo_steps as U
from app.castle.fingerprint import parts, state_document, state_fingerprint, state_fingerprint_full, without_times

GAME_TYPES = ("vq", "tm", "pip", "ie", "cos")


def _steps(db, gid):
    db.expire_all()
    return {s.command_seq: s for s in db.query(cm.CastleUndoStep).filter_by(game_id=gid)}


def _edit(admin_api, gid, value):
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"undo_test": value}},
              params={"faction": "moderator"})


@pytest.mark.parametrize("code", GAME_TYPES)
def test_the_fingerprint_is_the_same_with_the_times_read(new_game, db, code):
    game = db.get(cm.CastleGame, new_game(code)["id"])
    h, doc, full = state_fingerprint_full(db, game)
    assert (h, doc) == state_fingerprint(db, game)
    assert without_times(full) == state_document(db, game)
    assert any(k.endswith("_at") for r in full["cards"] for k in r) or not full["cards"]


@pytest.mark.parametrize("code", GAME_TYPES)
def test_every_command_but_the_creation_keeps_its_recipe_and_it_leads_back(new_game, admin_api, db, code):
    gid = new_game(code)["id"]
    _edit(admin_api, gid, [1, 2, 3])
    _edit(admin_api, gid, [1, 2, 3, 4])
    steps = _steps(db, gid)
    assert sorted(steps) == [2, 3]                           # the creation (1) cannot be undone
    assert all(s.size > 0 for s in steps.values())
    r = U.check_chain(db, db.get(cm.CastleGame, gid))
    assert r == {"steps": 2, "missing": [1], "bad": []}


def test_a_recipe_puts_back_cards_and_their_times_and_deletes_what_was_created():
    before = {"game": {"id": 1, "current_turn": 1, "game_variables": {"a": 1}},
              "cards": [{"id": 1, "state": "in_deck", "played_at": None},
                        {"id": 2, "state": "discarded", "played_at": "2026-12-20 10:00:00+00:00"}],
              "shown": [], "rng": [{"epoch": 0, "counter": 5}]}
    after = {"game": {"id": 1, "current_turn": 2, "game_variables": {"a": 2, "b": [1]}},
             "cards": [{"id": 1, "state": "discarded", "played_at": "2026-12-20 11:00:00+00:00"},
                       {"id": 2, "state": "discarded", "played_at": "2026-12-20 10:00:00+00:00"}],
             "shown": [{"id": 7, "card": 1}], "rng": [{"epoch": 0, "counter": 9}]}
    inv = U.inverse(before, after)
    assert inv["game"]["cols"] == {"current_turn": 1}
    assert inv["rows"]["cards"] == {"put": [before["cards"][0]]}          # one card, not the deck
    assert inv["rows"]["shown"] == {"delete": [7]}
    back = U.apply_to_document(after, inv)
    assert back["game"] == before["game"] and back["cards"] == before["cards"] and back["shown"] == []
    assert back["rng"] == after["rng"]                                       # the dice used stay used
    assert U.same_but_dice(parts(without_times(back)), parts(without_times(before)))


def test_a_wrong_recipe_is_found(new_game, admin_api, db):
    gid = new_game("tm")["id"]
    _edit(admin_api, gid, [1])
    _edit(admin_api, gid, [2])
    step = _steps(db, gid)[3]
    inv = dict(step.inverse)
    inv["game"] = {"cols": {}, "gv": []}                                  # undoes nothing
    step.inverse = inv
    db.commit()
    r = U.check_chain(db, db.get(cm.CastleGame, gid))
    assert r["bad"] == [3]


def test_a_failing_recipe_never_blocks_the_game(new_game, admin_api, db, monkeypatch):
    gid = new_game("tm")["id"]
    monkeypatch.setattr(U, "record", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    _edit(admin_api, gid, [5])
    db.expire_all()
    assert db.get(cm.CastleGame, gid).game_variables["undo_test"] == [5]
    cmds = db.query(cm.CastleCommand).filter_by(game_id=gid).order_by(cm.CastleCommand.seq).all()
    assert [c.seq for c in cmds] == [1, 2] and cmds[-1].hash_after          # the command is recorded
    assert _steps(db, gid) == {}


def test_castle_undo_off_keeps_no_recipe(new_game, admin_api, db, monkeypatch):
    gid = new_game("tm")["id"]
    monkeypatch.setenv("CASTLE_UNDO", "off")
    _edit(admin_api, gid, [6])
    assert _steps(db, gid) == {}
    cmds = db.query(cm.CastleCommand).filter_by(game_id=gid).order_by(cm.CastleCommand.seq).all()
    assert [c.seq for c in cmds] == [1, 2] and cmds[-1].chain_ok

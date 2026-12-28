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


# ── PR 2: the moderator's undo ─────────────────────────────────────────────────
def _undo(api, gid, to_seq, ok=True):
    return api("POST", f"/games/{gid}/moderator/undo", json={"to_seq": to_seq}, ok=ok)


def _last_seq(db, gid):
    db.expire_all()
    return db.query(cm.CastleCommand.seq).filter_by(game_id=gid).order_by(cm.CastleCommand.seq.desc()).first()[0]


def _rng(db, gid):
    db.expire_all()
    return [(r.epoch, int(r.counter)) for r in db.query(cm.CastleGameRng).filter_by(game_id=gid).order_by(cm.CastleGameRng.epoch)]


def test_the_moderator_undoes_edits_one_or_several_and_can_redo(new_game, admin_api, db):
    gid = new_game("tm")["id"]
    _edit(admin_api, gid, [1])            # 2
    _edit(admin_api, gid, [1, 2])         # 3
    _edit(admin_api, gid, [1, 2, 3])      # 4
    listed = admin_api("GET", f"/games/{gid}/moderator/undo").json()["decisions"]
    assert [(d["seq"], d["undoable"]) for d in listed] == [(4, True), (3, True), (2, True), (1, False)]
    r = _undo(admin_api, gid, 4).json()
    assert r["decisions"] == 1
    db.expire_all()
    assert db.get(cm.CastleGame, gid).game_variables["undo_test"] == [1, 2]
    _undo(admin_api, gid, 2)                                              # several at once
    db.expire_all()
    assert "undo_test" not in db.get(cm.CastleGame, gid).game_variables
    undo_cmd = _last_seq(db, gid)
    _undo(admin_api, gid, undo_cmd)                                       # the undo undone: redo
    db.expire_all()
    assert db.get(cm.CastleGame, gid).game_variables["undo_test"] == [1, 2]
    log = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="moderator_undo").order_by(cm.CastleActionLog.id).all()
    assert len(log) == 3 and log[1].action_data["decisions"] == 4         # 2, 3, 4 and the first undo (5)
    assert all(c.chain_ok for c in db.query(cm.CastleCommand).filter_by(game_id=gid) if c.seq > 1)


def test_a_dialog_shown_before_the_game_moved_on_is_refused(new_game, admin_api, db):
    """The dialog sends the newest decision it showed: a decision recorded since (a
    player's move, or a page read that starts a phase) refuses the undo, nothing done."""
    gid = new_game("tm")["id"]
    _edit(admin_api, gid, [1])            # 2
    _edit(admin_api, gid, [1, 2])         # 3: the dialog shows 3 as the newest
    _edit(admin_api, gid, [1, 2, 3])      # 4: recorded meanwhile
    r = admin_api("POST", f"/games/{gid}/moderator/undo", json={"to_seq": 2, "expect_last": 3}, ok=False)
    assert r.status_code == 409 and "moved on" in r.json()["detail"]
    db.expire_all()
    assert db.get(cm.CastleGame, gid).game_variables["undo_test"] == [1, 2, 3] and _last_seq(db, gid) == 4
    r = admin_api("POST", f"/games/{gid}/moderator/undo", json={"to_seq": 2, "expect_last": 4}).json()
    assert r["decisions"] == 3


def test_a_card_drawn_goes_back_to_the_deck_and_the_dice_go_on(new_game, admin_api, player_api, db):
    from tests.seeding import FACTIONS
    gid = new_game("vq")["id"]
    before = {c.id: (c.state, c.held_by_player_id) for c in db.query(cm.CastleGameCardInstance).filter_by(game_id=gid)}
    player_api("p1")("POST", f"/games/{gid}/draw", json={"deck_type": "main"}, params={"faction": FACTIONS["vq"][0]})
    rng_after_draw = _rng(db, gid)
    seq = _last_seq(db, gid)
    _undo(admin_api, gid, seq)
    db.expire_all()
    now = {c.id: (c.state, c.held_by_player_id) for c in db.query(cm.CastleGameCardInstance).filter_by(game_id=gid)}
    assert now == before
    assert _rng(db, gid) == rng_after_draw                                # the dice used stay used


def test_the_players_own_settings_stay(new_game, admin_api, db):
    gid = new_game("tm")["id"]
    _edit(admin_api, gid, [1])
    seq = _last_seq(db, gid)
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_window_cfg": {"spain": {"x": 1}}}},
              params={"faction": "moderator"})
    _undo(admin_api, gid, seq)
    db.expire_all()
    gv = db.get(cm.CastleGame, gid).game_variables
    assert "undo_test" not in gv and gv.get("tm_window_cfg") == {"spain": {"x": 1}}


def test_only_the_game_s_moderator_undoes(new_game, admin_api, player_api, db):
    gid = new_game("tm")["id"]
    _edit(admin_api, gid, [1])
    assert _undo(player_api("p1"), gid, 2, ok=False).status_code == 403
    gid2 = new_game("tm", moderator=False)["id"]                        # the admin, not its moderator
    assert _undo(admin_api, gid2, 2, ok=False).status_code == 403
    assert admin_api("GET", f"/games/{gid2}/moderator/undo", ok=False).status_code == 403


def test_the_creation_and_a_state_changed_outside_the_record_are_refused(new_game, admin_api, db):
    gid = new_game("tm")["id"]
    _edit(admin_api, gid, [1])
    assert _undo(admin_api, gid, 1, ok=False).status_code == 409          # the creation has no recipe
    assert _undo(admin_api, gid, 99, ok=False).status_code == 409
    game = db.get(cm.CastleGame, gid)
    game.game_variables = dict(game.game_variables, undo_test=["changed by hand"])
    db.commit()                                                           # no command: the chain is broken
    r = _undo(admin_api, gid, 2, ok=False)
    assert r.status_code == 409 and "outside its record" in r.json()["detail"]
    db.expire_all()
    assert db.get(cm.CastleGame, gid).game_variables["undo_test"] == ["changed by hand"]   # nothing changed


def test_a_finished_game_is_not_undone(new_game, admin_api, db):
    gid = new_game("tm")["id"]
    _edit(admin_api, gid, [1])
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"undo_test": [2]}},
              params={"faction": "moderator"})
    game = db.get(cm.CastleGame, gid)
    game.status = "completed"
    db.commit()
    assert _undo(admin_api, gid, 2, ok=False).status_code == 409

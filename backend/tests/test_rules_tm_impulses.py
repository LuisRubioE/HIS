"""TM impulses (castle/games/tm/impulses.py, deck_engine.tm_impulse_note; the printed
rulebook 11.0 and 6.1; Phase 2, PR 9a, warn mode)."""
from app.castle import models as cm
from app.castle.games.tm import impulses as I


def test_the_order_and_who_is_next():
    assert I.next_after(None, set()) == "muslim"
    assert I.next_after("muslim", set()) == "portugal"
    assert I.next_after("france", set()) == "muslim"                          # round again
    assert I.next_after("muslim", {"portugal", "spain"}) == "france"           # those who passed are skipped
    assert I.next_after("spain", {"muslim", "portugal", "spain", "france"}) is None


def test_impulses_in_order_and_out_of_it():
    st, w = I.note(None, 1, "muslim", "ops", set(), card="A", cp=3)
    assert not w and st["current"] == "portugal" and st["log"][0]["cp"] == 3
    st, w = I.note(st, 1, "spain", "ops", set(), card="B", cp=2)              # Portugal's impulse, Spain plays
    assert w and "Portugal's impulse" in w[0] and st["current"] == "france" and st["log"][-1]["out_of_order"]
    st, w = I.note(st, 1, "france", "pass", {"france"})
    assert not w and st["passes"] == 1 and st["current"] == "muslim"
    st, w = I.note(st, 2, "muslim", "ops", set())                             # a new turn starts afresh
    assert st["turn"] == 2 and st["n"] == 1


def test_response_and_combat_cards_are_not_impulses():
    assert I.out_of_turn_card("TM-059", None) and I.out_of_turn_card("TM-042", None)
    assert not I.out_of_turn_card("TM-010", "event") and I.out_of_turn_card("X", "Response")
    st, _ = I.note(None, 1, "muslim", "ops", set())
    st, w = I.note(st, 1, "france", "event", set(), card="Torrential Rains", out_of_turn=True)
    assert not w and st["current"] == "portugal" and st["n"] == 1 and st["log"][-1]["kind"] == "response"
    st, w = I.note(st, 1, "portugal", "event", set(), card="Witchcraft", out_of_turn=True)   # its own impulse: one
    assert st["n"] == 2 and st["current"] == "spain"


def _tm(new_game, admin_api, db):
    g = new_game("tm")
    gid = g["id"]
    game = db.query(cm.CastleGame).get(gid)
    db.refresh(game)
    ps = {p.faction: p for p in game.players}
    return game, ps


def test_the_server_notes_impulses_and_warns(new_game, admin_api, db):
    from app.castle import deck_engine as de
    game, ps = _tm(new_game, admin_api, db)
    de.tm_impulse_note(db, game, ps["muslim"], "ops", None, "t", cp=2)
    de.tm_impulse_note(db, game, ps["spain"], "ops", None, "t", cp=3)
    db.commit()
    st = game.game_variables["tm_impulse"]
    assert st["n"] == 2 and st["current"] == "france"
    rows = [r.action_data for r in db.query(cm.CastleActionLog).filter_by(game_id=game.id, action_type="tm_impulse_warning")]
    assert len(rows) == 1 and rows[0]["faction"] == "spain"
    probs = db.query(cm.CastleClientEvent).filter_by(game_id=game.id, kind="rule_warning").all()
    assert any("impulse" in (e.message or "") for e in probs)


def test_no_impulses_outside_the_action_phase(new_game, admin_api, db):
    from app.castle import deck_engine as de
    game, ps = _tm(new_game, admin_api, db)
    gv = dict(game.game_variables)
    gv["tm_winter_started_turn"] = game.current_turn or 1
    game.game_variables = gv
    db.commit()
    de.tm_impulse_note(db, game, ps["muslim"], "ops", None, "t", cp=2)
    assert "tm_impulse" not in (game.game_variables or {})

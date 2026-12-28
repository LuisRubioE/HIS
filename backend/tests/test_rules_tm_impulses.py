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
    # the next player's too, while the impulse is under way: it "interrupts" it (6.1; the audit's SPRING-2)
    st, w = I.note(st, 1, "portugal", "event", set(), card="Witchcraft", out_of_turn=True)
    assert not w and st["n"] == 1 and st["current"] == "portugal" and I.budget(st, 1, "muslim") is not None
    st, w = I.note(I.close(st, 1, "muslim"), 1, "portugal", "event", set(), card="Witchcraft", out_of_turn=True)   # its own impulse: one
    assert st["n"] == 2 and st["current"] == "spain"


def _tm(new_game, admin_api, db):
    g = new_game("tm")
    gid = g["id"]
    from tests.conftest import tm_headlines_over
    tm_headlines_over(db, gid)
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
    rows = [r.action_data for r in db.query(cm.CastleActionLog).filter_by(game_id=game.id, action_type="tm_impulse_warning").order_by(cm.CastleActionLog.id)]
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


# ── CP (11.1; PR 9b) ─────────────────────────────────────────────────────────

def test_spending_within_and_beyond_the_impulse():
    st, _ = I.note(None, 1, "muslim", "ops", set(), card="A", cp=3)
    st, e, w = I.spend(st, 1, "muslim", "move_clear")
    assert not w and e["cp"] == 1
    st, e, w = I.spend(st, 1, "muslim", "regular")
    assert not w                                                             # 1 + 2 = 3
    st, e, w = I.spend(st, 1, "muslim", "militia")
    assert w and "spends 4 CP in an impulse that has 3" in w[0]
    st, e, w = I.spend(st, 1, "spain", "militia")
    assert w and "outside its own impulse" in w[0] and e["outside"]
    import pytest
    with pytest.raises(ValueError, match="how many"):
        I.spend(st, 1, "muslim", "influence")
    st, e, w = I.spend(st, 1, "muslim", "influence", cp=2)
    assert e["cp"] == 2


def test_a_resource_extends_the_impulse_and_repeating_costs_one_more():
    st, _ = I.note(None, 1, "spain", "ops", set(), card="A", cp=3)      # 11.0's example
    st, _e, w = I.spend(st, 1, "spain", "squadron")                     # 2
    st, _e, w = I.spend(st, 1, "spain", "influence", cp=1)
    st, w = I.extend(st, 1, "spain", "Gold", 4)
    assert not w and I.impulse_of(st, 1)["extensions"] == [{"card": "Gold", "cp": 4}]
    _st, _e, w = I.spend(st, 1, "spain", "squadron")                    # again: 3, not 2
    assert w and "costs 3" in w[0]
    st, _e, w = I.spend(st, 1, "spain", "squadron", cp=3)               # 2 + 1 + 3 = 6 of 7
    assert not w
    st2, w = I.extend(st, 1, "france", "Spices", 3)
    assert w and "outside its own impulse" in w[0]


def test_an_event_can_say_its_cp():
    st, _ = I.note(None, 1, "muslim", "event", set(), card="E", cp=0)
    st, _ = I.set_event_cp(st, 1, "muslim", 2)
    st, _e, w = I.spend(st, 1, "muslim", "regular")
    assert not w


def test_the_route_and_the_server_s_own_spending(new_game, admin_api, player_api, db):
    from app.castle import deck_engine as de
    from tests.conftest import FACTIONS
    game, ps = _tm(new_game, admin_api, db)
    de.tm_impulse_note(db, game, ps["muslim"], "ops", None, "t", cp=2)
    db.commit()
    muslim = player_api(f"p{FACTIONS['tm'].index('muslim') + 1}")
    r = muslim("POST", f"/games/{game.id}/tm/cp", json={"action": "regular"}, params={"faction": "muslim"}).json()
    assert r["spent"]["cp"] == 2
    over = muslim("POST", f"/games/{game.id}/tm/cp", json={"action": "militia"}, params={"faction": "muslim"}, ok=False)
    assert over.status_code == 400 and "has 0 left" in over.json()["detail"]          # enforced (G3 "exige")
    admin_api("PATCH", f"/games/{game.id}/variables", json={"game_variables": {"tm_rules": {"enforce": False}}})
    r = muslim("POST", f"/games/{game.id}/tm/cp", json={"action": "militia"}, params={"faction": "muslim"}).json()
    rows = [x.action_data for x in db.query(cm.CastleActionLog).filter_by(game_id=game.id, action_type="tm_impulse_warning").order_by(cm.CastleActionLog.id)]
    assert any("spends 3 CP in an impulse that has 2" in x["warning"] for x in rows)
    bad = muslim("POST", f"/games/{game.id}/tm/cp", json={"action": "nope"}, params={"faction": "muslim"}, ok=False)
    assert bad.status_code == 400


# ── what happened earlier in the impulse (PR 9c) ─────────────────────────────

def test_the_count_comes_from_the_record_and_resources_do_not_count():
    st, _ = I.note(None, 1, "muslim", "ops", set(), card="A", cp=3)
    st, _ = I.extend(st, 1, "muslim", "Gold", 4)
    st, _ = I.note(st, 1, "portugal", "pass", {"portugal"})
    st, _ = I.note(st, 1, "france", "event", set(), card="Rains", out_of_turn=True)
    assert I.count_for(st, 1, "muslim") == 1 and I.count_for(st, 1, "portugal") == 1 and I.count_for(st, 1, "france") == 0
    assert I.count_for(st, 2, "muslim") is None


def test_a_formation_that_lost_is_marked_for_its_impulse_only():
    st, _ = I.note(None, 1, "spain", "ops", set(), card="A", cp=3)
    st = I.mark_lost(st, 1, "toledo", ["castile"], 3)
    assert I.lost_here(st, 1, "toledo", ["castile", "aragon"]) == 3 and I.lost_here(st, 1, "toledo", ["portugal"]) == 0
    st, _ = I.note(st, 1, "france", "ops", set(), card="B", cp=2)          # the next impulse: the mark is gone
    assert I.lost_here(st, 1, "toledo", ["castile"]) == 0


def test_the_move_check_warns_a_formation_that_lost():
    from app.castle.games.tm import movecheck as MC
    from tests.test_rules_tm_engagement import _board
    gv = _board()
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("space") == "toledo" and m.get("kind") == "unit")] + [
        {"kind": "unit", "space": "toledo", "ctype": "castile.inf.2", "v": 2, "face": "R"}]
    st, _ = I.note(None, 1, "spain", "ops", set(), card="A", cp=3)
    gv["tm_impulse"] = I.mark_lost(st, 1, "toledo", ["castile"], 2)
    to = next(s for s in __import__("app.castle.games.tm.engagement", fromlist=["x"]).neighbours("toledo"))
    out = MC.check(gv, 1, "toledo", to, [{"cls": "castile|inf|R", "n": 2}], impulse=1)
    assert any("lost a field battle earlier in this impulse" in w for w in out["warnings"])

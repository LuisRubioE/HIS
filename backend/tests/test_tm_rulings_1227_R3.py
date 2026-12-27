"""TM, the owner's rulings of 27 Dec 2026: decisions ahead only within their own phase (5.2), an end
confirmed is final (7.4, TM and IE), and what happens with a seat that changes player: its private
decisions, and the moderator's undo."""
import pytest

from app.castle import models as cm
from app.castle.games.tm import spring as SP
from tests.conftest import tm_headlines_over
from tests.test_game_end_confirm import _end_the_great_war
from tests.test_tm_audit2_f import table, winter  # noqa: F401  (the fixture)
from tests.test_tm_plans import FOUR, _all, _skips, _winter_done, de_run, mine, plan, spring, war  # noqa: F401  (fixtures)


def last(t):
    t.db.expire_all()
    return t.db.query(cm.CastleCommand.seq).filter_by(game_id=t.gid).order_by(cm.CastleCommand.seq.desc()).first()[0]


def settle(t):
    """A recorded command after the test's own writes: what comes next can be undone. The next decision."""
    t.admin("PATCH", f"/games/{t.gid}/variables", json={"game_variables": {"tm_note": last(t)}}, params={"faction": "moderator"})
    return last(t) + 1


def undo(t, to, api=None):
    r = (api or t.admin)("POST", f"/games/{t.gid}/moderator/undo", json={"to_seq": to}, ok=False)
    assert r.status_code == 200, r.text


# ── 5.2, FIXCP-4: only within its own phase ──────────────────────────────────

def test_wars_are_decided_ahead_only_while_the_others_declare(war):
    t = war(tm_dipl={"turn": 2, "stage": "ransom", "captives": [], "war": {"order": list(FOUR), "idx": 0, "step": "declare", "done": []}})
    v = t.call("spain", "GET", "/tm/diplomacy").json()
    assert v["stage"] == "ransom" and "ahead" not in v         # the ransoms are not the declarations yet
    assert not t.call("spain", "GET", "/tm/waiting").json()["may_plan"]
    plan(t, "spain", ok=False, what="war", none=True)
    t.put({"tm_dipl": dict(t.gv["tm_dipl"], stage="war")}, turn=2)
    assert t.call("spain", "GET", "/tm/waiting").json()["may_plan"] == ["war"]
    assert t.call("spain", "GET", "/tm/diplomacy").json()["ahead"]["options"]
    assert plan(t, "spain", what="war", none=True)["result"] == "planned"


def test_the_winters_units_only_during_that_winter(table):
    t = table()
    tm_headlines_over(t.db, t.gid, 1)
    t.put({"tm_impulse": {"turn": 1, "n": 1, "current": "muslim", "log": [], "passes": 0}}, 1)
    assert not t.call("spain", "GET", "/tm/waiting").json()["winter_ahead"]
    r = t.call("spain", "POST", "/tm/plan", {"what": "winter", "picks": _all(t, "spain")})
    assert r.status_code == 400 and "during that Winter" in r.json()["detail"]
    t.put(winter())
    assert t.call("spain", "GET", "/tm/waiting").json()["winter_ahead"]
    assert plan(t, "spain", what="winter", picks=_all(t, "spain"))["result"] == "planned"


def test_a_plan_a_saved_game_holds_from_before_its_phase_asks_the_player(spring, table):
    """Stored by the version that took them from the Headline Phase on: no "own" in it."""
    t = spring(tm_plans={"muslim": {"troops": {"turn": 1, "none": True}}, "spain": {"troops": {"turn": 1, "none": True}}})
    assert de_run(t) == 0 and SP._current(t.gv["tm_spring"]) == "muslim"
    assert "own phase" in mine(t, "muslim")["troops"]["dropped"] and "troops" in t.call("muslim", "GET", "/tm/spring").json()
    assert t.call("muslim", "POST", "/tm/spring/deploy", {"plans": _skips(t, "muslim")}).status_code == 200
    assert t.call("portugal", "POST", "/tm/spring/deploy", {"plans": _skips(t, "portugal")}).status_code == 200
    assert SP._current(t.gv["tm_spring"]) == "spain" and t.call("spain", "GET", "/tm/waiting").json()["who"] == ["spain"]
    # and the Winter's
    t = table(**winter())
    t.put({"tm_plans": {"france": {"winter": {"turn": 1, "picks": _all(t, "france")}}}})
    _winter_done(t)
    de_run(t)
    assert "france" not in (t.gv.get("tm_replacements") or {}).get("picks", {}) and mine(t, "france")["winter"]["dropped"]


# ── 7.4: an end confirmed is final ───────────────────────────────────────────

def test_a_tm_end_is_corrected_before_it_is_confirmed_and_never_after(new_game, admin_api, db, monkeypatch):
    from app.castle import deck_engine as de
    gid = new_game("tm")["id"]
    game = lambda: (db.expire_all(), db.get(cm.CastleGame, gid))[1]

    def win():
        with monkeypatch.context() as mp:
            mp.setattr(de, "tm_autowin_players", lambda game: ["spain"])
            on_map = game().game_variables.get("tm_markers") or []
            admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_board": True, "tm_markers": on_map}}, params={"faction": "moderator"})
    win()
    admin_api("POST", f"/games/{gid}/tm/victory/revert")                                  # the end rejected: the game goes on
    assert game().status == "active" and "castle_end_pending" not in game().game_variables
    g = game()
    g.game_variables = {k: v for k, v in g.game_variables.items() if k != "tm_victory_overruled"}
    db.commit()
    win()
    admin_api("POST", f"/games/{gid}/moderator/confirm-end")
    before = game().game_variables
    for path, body in (("tm/victory/revert", {}), ("moderator/undo", {"to_seq": 2}), ("moderator/confirm-end", {})):
        assert admin_api("POST", f"/games/{gid}/{path}", json=body, ok=False).status_code == 409, path
    with pytest.raises(ValueError):
        de.tm_revert_victory(db, game(), None, "t")
    assert game().status == "completed" and game().game_variables == before


def test_an_ie_end_confirmed_is_final_too(new_game, admin_api, db):
    gid = new_game("ie")["id"]
    _end_the_great_war(db, gid, admin_api)
    admin_api("POST", f"/games/{gid}/moderator/confirm-end")
    seq = db.query(cm.CastleCommand.seq).filter_by(game_id=gid).order_by(cm.CastleCommand.seq.desc()).first()[0]
    for path, body in (("moderator/undo", {"to_seq": seq}), ("moderator/confirm-end", {}), ("advance-turn", {})):
        assert admin_api("POST", f"/games/{gid}/{path}", json=body, ok=False).status_code in (400, 409), path
    db.expire_all()
    assert db.get(cm.CastleGame, gid).status == "completed"


# ── FIXCP-10, UNDO-5, UNDO-7: a seat that changes player ─────────────────────

SECRETS = {"tm_pass_plan": "good", "tm_window_cfg": {"combat": "always"}, "tm_resp_cfg": {"mode": "none"},
           "tm_battle_orders": {"avoid": {"v": "decline", "scope": "next"}}, "tm_plans": {"troops": {"turn": 1, "none": True, "own": True}}}


def uid(t, who):
    return next(p.user_id for p in t.game.players if p.faction == who)


def newcomer(t, users):
    return next(u["id"] for u in users.values() if u["id"] not in {p.user_id for p in t.game.players})


def test_the_private_decisions_of_a_player_who_leaves_are_deleted(spring, users):
    t = spring(**{k: {"france": v, "portugal": v} for k, v in SECRETS.items()})
    old, new = uid(t, "france"), newcomer(t, users)
    t.admin("PATCH", f"/games/{t.gid}/players/france", json={"new_user_id": old})          # nobody new: nothing goes
    assert t.gv["tm_pass_plan"]["france"] == "good"
    t.admin("PATCH", f"/games/{t.gid}/players/france", json={"new_user_id": new})
    for k, v in SECRETS.items():
        assert t.gv[k] == {"portugal": v}, k
    d = t.db.query(cm.CastleActionLog).filter_by(game_id=t.gid, action_type="player_replaced").order_by(cm.CastleActionLog.id.desc()).first().action_data
    assert (d["old_user_id"], d["new_user_id"]) == (old, new)


def test_undoing_past_a_change_of_player_keeps_who_sits_where_today(spring, users):
    t = spring()
    to, old, new = settle(t), uid(t, "france"), newcomer(t, users)
    t.admin("PATCH", f"/games/{t.gid}/variables", json={"game_variables": {"tm_note": "x"}}, params={"faction": "moderator"})
    t.admin("PATCH", f"/games/{t.gid}/players/france", json={"new_user_id": new})
    undo(t, to)
    assert uid(t, "france") == new != old and t.gv["tm_note"] != "x"
    undo(t, last(t))                                                                      # the undo undone: the same
    assert uid(t, "france") == new and t.gv["tm_note"] == "x"
    undo(t, to)
    assert uid(t, "france") == new and t.gv["tm_note"] != "x"
    assert all(c.chain_ok for c in t.db.query(cm.CastleCommand).filter_by(game_id=t.gid).filter(cm.CastleCommand.seq >= to))


def test_an_undo_never_leaves_the_game_without_its_moderator(new_game, admin_api, users, db):
    g = new_game("tm", moderator=False)
    gid, admin = g["id"], users["admin"]["id"]
    rows = lambda: {p.faction: p.user_id for p in (db.expire_all(), db.query(cm.CastleGamePlayer).filter_by(game_id=gid))[1]}
    seated = rows()
    assert "moderator" not in seated
    admin_api("PATCH", f"/games/{gid}/rename", json={"name": "a decision"}, ok=False)
    admin_api("POST", f"/games/{gid}/moderator", json={"new_user_id": admin})
    seq = db.query(cm.CastleCommand).filter_by(game_id=gid, verb="games.add_moderator").one().seq
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_note": 1}}, params={"faction": "moderator"})
    admin_api("POST", f"/games/{gid}/moderator/undo", json={"to_seq": seq})
    assert rows() == dict(seated, moderator=admin) and "tm_note" not in db.get(cm.CastleGame, gid).game_variables


@pytest.mark.parametrize("code", ["pip", "vq", "cos", "ie"])
def test_the_other_games_keep_who_sits_where_too(code, new_game, admin_api, users, db):
    gid = new_game(code)["id"]
    seat = lambda: (db.expire_all(), db.query(cm.CastleGamePlayer).filter(cm.CastleGamePlayer.game_id == gid, cm.CastleGamePlayer.faction != "moderator").first())[1]
    f = seat().faction
    taken = {p.user_id for p in db.query(cm.CastleGamePlayer).filter_by(game_id=gid)}
    new = next(u["id"] for u in users.values() if u["id"] not in taken)
    admin_api("PATCH", f"/games/{gid}/players/{f}", json={"new_user_id": new})
    seq = db.query(cm.CastleCommand).filter_by(game_id=gid, verb="games.replace_player").one().seq
    admin_api("POST", f"/games/{gid}/moderator/undo", json={"to_seq": seq})
    assert seat().user_id == new


def test_a_plan_made_after_the_point_restored_is_deleted(spring):
    t = spring()
    settle(t)
    plan(t, "spain", what="troops", none=True)
    to = settle(t)
    plan(t, "france", what="troops", none=True)
    t.call("france", "POST", "/tm/battle-orders", {"orders": {"avoid": {"v": "decline", "scope": "always"}}})
    undo(t, to)
    assert set(mine(t, "spain")) == {"troops"} and not mine(t, "france")
    assert (t.gv.get("tm_battle_orders") or {}).get("france")                             # a setting of his own stays


def test_a_pass_planned_after_the_point_restored_is_deleted(table):
    t = table()
    tm_headlines_over(t.db, t.gid, 1)
    t.put({"tm_impulse": {"turn": 1, "n": 1, "current": "muslim", "log": [], "passes": 0}, "tm_pass_plan": {"france": "once"}}, 1)
    t.db.query(cm.CastleGameCardInstance).filter_by(game_id=t.gid, state="in_hand").update({"state": "in_deck", "held_by_player_id": None})
    t.db.commit()
    to = settle(t)
    r = t.call("spain", "POST", "/end-turn", {})
    assert r.status_code == 200 and t.gv["tm_pass_plan"]["spain"], r.text
    undo(t, to)
    assert t.gv["tm_pass_plan"] == {"france": "once"}


# ── FLOW-A10: only the end of the turn is left ───────────────────────────────

def test_the_four_are_told_that_the_turn_can_be_ended_and_nobody_is_waited_for(table, monkeypatch):
    from app.castle import deck_engine as de, waits
    t = table(**winter())
    monkeypatch.setattr(de, "tm_resources_items", lambda g: [])
    monkeypatch.setattr(de, "tm_replacements_pending", lambda g: [])
    for f in FOUR:
        w = t.call(f, "GET", "/tm/waiting").json()
        assert (w["phase"], w["who"], w["what"]) == ("Winter", [], "the end of the turn") and "mine" not in w      # the bar: "any player may end the turn"
    assert not waits.everyone_of(waits.waiting_now(t.db, t.game)) and not waits.private_now(t.game)               # no push

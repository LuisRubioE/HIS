"""The notifications of a game (castle/push_queue.py, push_lines.py), what each player keeps for
theirs (castle/prefs.py, routers/table.py), who is at the table (castle/live.py) and the reminders
of the slow games (castle/reminders.py). 26 Dec 2026."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from app import email_utils, models as hm, push_utils
from app.castle import live, models as cm, prefs, push_dispatcher, push_lines, push_queue, reminders
from app.database import SessionLocal

NOW = datetime(2027, 3, 1, 12, 0, tzinfo=timezone.utc)
SEAT = {"p1": "muslim", "p2": "portugal", "p3": "spain", "p4": "france"}


@pytest.fixture
def pushes(db, users, monkeypatch):
    """[(user name, payload)]: every player has a phone."""
    out, names = [], {}
    for n in SEAT:
        db.add(hm.PushSubscription(user_id=users[n]["id"], endpoint=f"https://push.invalid/n{n}", p256dh_key="k", auth_key="a"))
        names[f"https://push.invalid/n{n}"] = n
    db.commit()
    for x in (push_utils, push_dispatcher):
        monkeypatch.setattr(x, "is_configured", lambda: True)
    monkeypatch.setattr(push_utils, "_send_one", lambda sub, p: (out.append((names[sub.endpoint], p)) or True, 201))
    yield out
    db.query(hm.PushSubscription).filter(hm.PushSubscription.endpoint.like("https://push.invalid/n%")).delete(synchronize_session=False)
    db.commit()


def _log(db, gid, kind, data, by=None):
    """A line of the journal, as the engine writes it."""
    from app.castle import deck_engine
    return deck_engine._log(db, gid, 1, by, "somebody", kind, data)


def _wait(db, gid, faction, phase="Action Phase", what="an impulse", since=None):
    w = cm.CastleWait(game_id=gid, faction=faction, phase=phase, what=what, turn=1, started_at=since or NOW)
    db.add(w)
    db.commit()
    return w


def _of(pushes, name):
    return [p for n, p in pushes if n == name]


# ── one per command and player, after the commit ─────────────────────────────

def test_a_command_of_many_lines_is_one_notification_and_silent(new_game, db, users, pushes):
    gid = new_game("tm")["id"]
    pushes.clear()
    for i in range(5):
        _log(db, gid, "tm_action", {"faction": "spain", "label": f"Recruit {i}", "where": "Seville"}, users["p3"]["id"])
    assert pushes == []                                             # nothing leaves inside the command
    db.commit()
    assert sorted(n for n, _p in pushes) == ["p1", "p2", "p4"]      # one each, and none to who did it
    p = _of(pushes, "p1")[0]
    assert p["silent"] is True and p["renotify"] is False and p["tag"] == f"castle-{gid}"
    assert p["body"].split("\n") == ["… and 2 earlier"] + [f"📋 [SPAIN]: Recruit {i}, Seville" for i in (2, 3, 4)]


def test_a_command_rolled_back_or_a_savepoint_tells_nothing(new_game, db, users, pushes):
    gid = new_game("tm")["id"]
    pushes.clear()
    _log(db, gid, "tm_action", {"faction": "spain", "label": "Gone"})
    db.rollback()
    db.commit()
    assert pushes == []
    sp = db.begin_nested()
    _log(db, gid, "tm_action", {"faction": "spain", "label": "Gone too"})
    sp.rollback()
    with db.begin_nested():
        _log(db, gid, "tm_action", {"faction": "spain", "label": "Stays"})
    assert pushes == []                                             # a savepoint released is not a commit
    db.commit()
    assert [p["body"] for p in _of(pushes, "p1")] == ["📋 [SPAIN]: Stays"]


def test_the_steps_of_something_are_not_told_and_what_matters_reads_like_a_sentence(new_game, db, pushes):
    gid = new_game("tm")["id"]
    pushes.clear()
    for kind in ("tm_impulse_gate", "tm_engage_end", "tm_vp_from_map", "card_entered_deck", "tm_cp_spent"):
        _log(db, gid, kind, {"id": 1})
    db.commit()
    assert pushes == []
    _log(db, gid, "tm_battle_start", {"id": 3, "place": "Seville"})
    _log(db, gid, "tm_battle_result", {"id": 3, "winner": "def", "attacker_hits": 3, "defender_hits": 5})
    db.commit()
    assert _of(pushes, "p1")[-1]["body"] == "⚔️ The defender wins the battle (3 hits to 5) · Seville"


def test_no_kind_of_tm_or_ie_line_comes_out_raw():
    """Either a sentence, or nothing, or push_dispatcher has one: never "[SYSTEM] tm engage end"."""
    import pathlib
    import re
    src = "\n".join(p.read_text(encoding="utf-8") for p in (pathlib.Path(push_lines.__file__).parent).rglob("*.py"))
    kinds = set(re.findall(r'"((?:tm|ie)_[a-z_]+)"', src))
    assert len(kinds) > 150
    for k in kinds:
        said = push_lines.line(k[:2], k, {})
        if said is False:
            body = push_dispatcher._describe(k, {}, "X")
            assert k.replace("_", " ") not in body, k


# ── whose move it is ─────────────────────────────────────────────────────────

def test_your_move_rings_and_says_what_happened_before(new_game, db, users, pushes):
    gid = new_game("tm")["id"]
    game = db.get(cm.CastleGame, gid)
    _wait(db, gid, "portugal", what="an impulse: a card, or a pass")
    pushes.clear()
    _log(db, gid, "tm_dow", {"faction": "muslim", "wars": [{"by": "North Africa", "target": "Genoa"}]}, users["p1"]["id"])
    push_dispatcher.push_your_move(db, game, users["p2"]["id"], "Action Phase", "an impulse: a card, or a pass")
    db.commit()
    mine, = _of(pushes, "p2")
    assert mine["title"].startswith("⏳ Your move · ") and mine["silent"] is False and mine["renotify"] is True
    assert mine["body"].split("\n") == ["Action Phase: an impulse: a card, or a pass", "⚔️ [MUSLIM] declares war on Genoa"]
    assert _of(pushes, "p3")[0]["title"].startswith("CASTLE — ") and _of(pushes, "p3")[0]["silent"] is True


def test_what_comes_after_does_not_hide_that_it_is_your_move(new_game, db, users, pushes):
    """The newest replaces the one on the screen: it goes on saying so, in silence."""
    gid = new_game("tm")["id"]
    _wait(db, gid, "portugal")
    pushes.clear()
    _log(db, gid, "tm_action", {"faction": "spain", "label": "Recruit"}, users["p3"]["id"])
    db.commit()
    p, = _of(pushes, "p2")
    assert p["title"].startswith("⏳ Your move · ") and p["silent"] is True and p["body"].startswith("Action Phase: an impulse\n")


def test_a_message_and_a_deal_ring_for_whom_they_are(new_game, db, users, pushes):
    gid = new_game("tm")["id"]
    pushes.clear()
    _log(db, gid, "message", {"faction": "spain", "text": "Shall we?"}, users["p3"]["id"])
    db.commit()
    assert _of(pushes, "p1")[0]["silent"] is False and _of(pushes, "p1")[0]["body"] == "💬 [SPAIN]: Shall we?"
    pushes.clear()
    _log(db, gid, "diplomacy_proposal_sent", {"from_faction": "spain", "to_faction": "france", "text": "peace"}, users["p3"]["id"])
    db.commit()
    assert _of(pushes, "p4")[0]["silent"] is False and _of(pushes, "p1")[0]["silent"] is True


# ── what each player chooses ─────────────────────────────────────────────────

def test_only_what_is_mine_or_nothing(new_game, player_api, db, users, pushes):
    gid = new_game("tm")["id"]
    assert player_api("p1")("GET", f"/games/{gid}/my-table").json() == {
        "notify": "all", "remind_hours": 24, "email": False, "away_until": None, "note": ""}
    player_api("p1")("PUT", f"/games/{gid}/my-table", json={"notify": "mine"})
    player_api("p2")("PUT", f"/games/{gid}/my-table", json={"notify": "off"})
    pushes.clear()
    _log(db, gid, "tm_action", {"faction": "spain", "label": "Recruit"}, users["p3"]["id"])
    db.commit()
    assert not _of(pushes, "p1") and not _of(pushes, "p2") and len(_of(pushes, "p4")) == 1
    _log(db, gid, "message", {"faction": "spain", "text": "Hello"}, users["p3"]["id"])
    db.commit()
    assert len(_of(pushes, "p1")) == 1 and not _of(pushes, "p2")


def test_the_settings_and_the_notes_are_each_player_s_own(new_game, player_api, admin_api, db):
    gid = new_game("tm")["id"]
    other = new_game("tm")["id"]
    seq = db.query(cm.CastleActionLog).filter_by(game_id=gid).count()
    out = player_api("p1")("PUT", f"/games/{gid}/my-table",
                           json={"note": "Lisbon is thin\n", "remind_hours": 48, "email": True, "all": True}).json()
    assert out["note"] == "Lisbon is thin" and out["remind_hours"] == 48 and out["email"] is True
    there = player_api("p1")("GET", f"/games/{other}/my-table").json()
    assert there["remind_hours"] == 48 and there["note"] == ""                 # the notes are of one game
    assert player_api("p2")("GET", f"/games/{gid}/my-table").json()["note"] == ""
    for api in (player_api("p2"), admin_api):                                  # nor the moderator, nor an admin
        assert "Lisbon is thin" not in api("GET", f"/games/{gid}").text
        assert "Lisbon is thin" not in api("GET", f"/games/{gid}/my-table").text
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid).count() == seq  # not a move: no line, no command
    assert player_api("p1")("PUT", f"/games/{gid}/my-table", json={"remind_hours": 5}, ok=False).status_code == 422
    assert player_api("p1")("PUT", f"/games/{gid}/my-table", json={"note": "x" * 10001}, ok=False).status_code == 422
    assert player_api("p5")("GET", f"/games/{gid}/my-table", ok=False).status_code == 403


# ── who is at the table ──────────────────────────────────────────────────────

def test_presence_and_nothing_sent_to_who_is_looking(new_game, player_api, db, users, pushes):
    gid = new_game("tm")["id"]
    uid = users["p1"]["id"]

    async def run():
        entry = live.subscribe(gid, uid, "pageA", True)
        try:
            assert live.here(gid) == {uid}
            assert player_api("p2")("GET", f"/games/{gid}/presence").json() == {"here": [uid], "away": {}}
            pushes.clear()
            _log(db, gid, "tm_action", {"faction": "spain", "label": "Recruit"}, users["p3"]["id"])
            db.commit()
            assert sorted(n for n, _p in pushes) == ["p2", "p4"]
            player_api("p2")("POST", f"/games/{gid}/presence", json={"page": "pageA", "visible": False})
            assert live.here(gid) == {uid}                                    # nobody speaks for another
            player_api("p1")("POST", f"/games/{gid}/presence", json={"page": "pageA", "visible": False})
            assert live.here(gid) == set()
            _log(db, gid, "tm_action", {"faction": "spain", "label": "Recruit"}, users["p3"]["id"])
            db.commit()
            assert len(_of(pushes, "p1")) == 1
        finally:
            live.unsubscribe(gid, entry)
        assert live._pages.get(gid) is None
    asyncio.run(run())


def test_away_until_is_told_to_the_table(new_game, player_api, users):
    gid = new_game("tm")["id"]
    day = (datetime.now(timezone.utc) + timedelta(days=5)).date().isoformat()
    player_api("p1")("PUT", f"/games/{gid}/my-table", json={"away_until": day})
    assert player_api("p2")("GET", f"/games/{gid}/presence").json()["away"] == {str(users["p1"]["id"]): day}
    player_api("p1")("PUT", f"/games/{gid}/my-table", json={"away_until": None})
    assert player_api("p2")("GET", f"/games/{gid}/presence").json()["away"] == {}


def test_the_pages_are_told_once_the_command_is_committed_not_before(new_game, admin_api, monkeypatch):
    """A savepoint released inside the command told the pages too early: they asked, saw the old
    state, and did not look again for two minutes."""
    gid = new_game("tm")["id"]
    seen = []

    def publish(g):
        s = SessionLocal()
        try:
            v = s.query(cm.CastleGame.game_variables).filter_by(id=g).scalar() or {}
            seen.append(v.get("note_live"))
        finally:
            s.close()
    monkeypatch.setattr(live, "publish", publish)
    admin_api("PATCH", f"/games/{gid}/variables", params={"faction": "moderator"}, json={"game_variables": {"note_live": 7}})
    assert seen and all(v == 7 for v in seen)


# ── the waiting room ─────────────────────────────────────────────────────────

def test_mine_goes_at_once_and_the_others_doings_when_the_table_goes_quiet():
    p = push_queue._Parcel(100.0)
    p.add({"line": 1, "loud": False, "plain": False}, 100.0)
    assert p.due() == 100.0 + push_queue.QUIET_AFTER
    p.add({"line": 2, "loud": False, "plain": False}, 130.0)
    assert p.due() == 130.0 + push_queue.QUIET_AFTER
    p.add({"line": 3, "loud": False, "plain": False}, 100.0 + push_queue.QUIET_MAX - 1)
    assert p.due() == 100.0 + push_queue.QUIET_MAX                             # never for ever
    p.add({"move": ("Action Phase", "x"), "loud": True, "reminder": False}, 340.0)
    assert p.due() == 340.0 + push_queue.NOW_AFTER


def test_the_thread_sends_what_is_due(monkeypatch):
    import threading
    got, done = [], threading.Event()
    monkeypatch.delenv("CASTLE_PUSH")
    monkeypatch.setattr(push_queue, "NOW_AFTER", 0.05)
    monkeypatch.setattr(push_queue, "_deliver_safely", lambda g, u, p: (got.append((g, u, p.lines)), done.set()))
    push_queue._take([(1, 2, {"line": 5, "loud": True, "plain": False}), (1, 2, {"line": 6, "loud": False, "plain": False}),
                      (1, 3, {"line": 6, "loud": False, "plain": False})])
    assert done.wait(3) and got == [(1, 2, [5, 6])]
    with push_queue._cv:
        assert list(push_queue._room) == [(1, 3)]
        push_queue._room.clear()


def test_a_phone_asleep_gets_it_when_it_wakes(monkeypatch):
    seen = {}
    monkeypatch.setattr(push_utils, "webpush", lambda **k: seen.update(k))
    sub = hm.PushSubscription(endpoint="https://push.invalid/z", p256dh_key="k", auth_key="a")
    push_utils._send_one(sub, {"title": "t", "body": "b", "tag": "castle-12", "silent": True})
    assert seen["ttl"] >= 86400 and seen["headers"] == {"Urgency": "low", "Topic": "castle-12"}
    push_utils._send_one(sub, {"title": "t", "body": "b"})
    assert seen["headers"] == {"Urgency": "high"}


# ── the reminders ────────────────────────────────────────────────────────────

def _alone(db, gid):
    """Only this game's waits are open."""
    db.query(cm.CastleWait).filter(cm.CastleWait.game_id != gid, cm.CastleWait.ended_at.is_(None)).update({"ended_at": NOW})
    db.query(cm.CastleWait).filter(cm.CastleWait.game_id == gid).delete()
    db.commit()


def test_a_reminder_after_the_hours_chosen_and_three_at_most(new_game, player_api, db, pushes):
    gid = new_game("tm")["id"]
    _alone(db, gid)
    _wait(db, gid, "portugal", since=NOW)
    pushes.clear()
    h = lambda n: NOW + timedelta(hours=n)
    assert reminders.run_once(db, h(23)) == 0
    assert reminders.run_once(db, h(25)) == 1
    p, = _of(pushes, "p2")
    assert p["title"].startswith("⏳ Still your move · ") and p["silent"] is False and p["body"] == "Action Phase: an impulse"
    assert reminders.run_once(db, h(26)) == 0
    assert reminders.run_once(db, h(73)) == 1
    assert reminders.run_once(db, h(169)) == 1
    assert reminders.run_once(db, h(500)) == 0
    assert [n for n, _p in pushes] == ["p2"] * 3


def test_no_reminder_while_away_nor_to_who_does_not_want_it(new_game, player_api, db, users, pushes):
    gid = new_game("tm")["id"]
    _alone(db, gid)
    _wait(db, gid, "portugal", since=NOW)
    r = prefs.ensure(db, gid, users["p2"]["id"])
    r.away_until = (NOW + timedelta(days=4)).date()
    db.commit()
    assert reminders.run_once(db, NOW + timedelta(hours=30)) == 0
    assert reminders.run_once(db, NOW + timedelta(days=4)) == 1                # back: one word, not two
    db.query(cm.CastleWait).filter_by(game_id=gid).delete()
    r = prefs.ensure(db, gid, users["p2"]["id"])
    r.remind_hours = 0
    db.commit()
    _wait(db, gid, "portugal", since=NOW)
    assert reminders.run_once(db, NOW + timedelta(days=20)) == 0


def test_the_email_only_to_who_asked_for_it_in_their_language(new_game, db, users, pushes, monkeypatch):
    gid = new_game("tm")["id"]
    _alone(db, gid)
    sent = []
    monkeypatch.setenv("RESEND_API_KEY", "x")
    monkeypatch.setenv("RESEND_FROM", "castle@example.test")
    monkeypatch.setattr(email_utils, "_send_via_resend", lambda key, frm, to, subject, text_, html: sent.append((to, subject, text_)) or True)
    _wait(db, gid, "portugal", since=NOW)
    assert reminders.run_once(db, NOW + timedelta(hours=25)) == 1 and sent == []
    prefs.ensure(db, gid, users["p2"]["id"]).email = True
    db.query(hm.User).filter_by(id=users["p2"]["id"]).update({"lang_pref": "es"})
    db.commit()
    try:
        assert reminders.run_once(db, NOW + timedelta(hours=73)) == 1
        to, subject, body = sent[0]
        assert to == users["p2"]["email"] and subject.startswith("Te toca en tm test") and f"/castle/games/{gid}" in body
    finally:
        db.query(hm.User).filter_by(id=users["p2"]["id"]).update({"lang_pref": None})
        db.commit()


def test_the_moderator_reminds_by_hand(new_game, admin_api, player_api, db, pushes):
    gid = new_game("tm")["id"]
    _alone(db, gid)
    _wait(db, gid, "portugal", since=datetime.now(timezone.utc))
    _wait(db, gid, "spain", phase="private:Battle", since=datetime.now(timezone.utc))
    pushes.clear()
    url = f"/games/{gid}/remind"
    assert player_api("p1")("POST", url, json={"faction": "portugal"}, ok=False).status_code == 403
    assert admin_api("POST", url, json={"faction": "portugal"}).json() == {"sent": True}
    assert [n for n, _p in pushes] == ["p2"]
    assert admin_api("POST", url, json={"faction": "portugal"}, ok=False).status_code == 429
    assert admin_api("POST", url, json={"faction": "spain"}, ok=False).status_code == 409          # private: he learns nothing


def test_the_migration_adds_and_takes_away(client):
    import importlib.util
    import pathlib

    import sqlalchemy as sa
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    path = pathlib.Path(__file__).resolve().parents[1] / "migrations/versions/0015_castle_player_prefs.py"
    spec = importlib.util.spec_from_file_location("m0015", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    eng = sa.create_engine("sqlite://")
    with eng.begin() as conn:
        for t in ("users", "castle_games", "castle_waits"):
            conn.execute(text(f"CREATE TABLE {t} (id INTEGER PRIMARY KEY)"))
        with Operations.context(MigrationContext.configure(conn)):
            mod.upgrade()
            mod.upgrade()
            assert "note" in {c["name"] for c in sa.inspect(conn).get_columns("castle_player_prefs")}
            assert {"reminders", "reminded_at"} <= {c["name"] for c in sa.inspect(conn).get_columns("castle_waits")}
            mod.downgrade()
            assert not sa.inspect(conn).has_table("castle_player_prefs")
            assert {c["name"] for c in sa.inspect(conn).get_columns("castle_waits")} == {"id"}


# ── fourth audit, I18N-5: names, not codes ───────────────────────────────────

def test_a_notification_names_people_and_places_not_their_codes():
    from app.castle import push_dispatcher as PD, push_lines as PL
    assert PD._describe("pope_succession", {"new_pope": "sixtus_iv", "old_pope": "paul_ii"}, "x") == "⛪ New Pope: Sixtus IV (was Paul II)"
    assert "Charles VIII (was Louis XI)" in PD._describe("ruler_succession", {"faction": "france", "new_ruler": "charles_viii", "old_ruler": "louis_xi"}, "x")
    assert "João II" in PD._describe("ruler_succession", {"faction": "portugal", "new_ruler": "joao_ii", "old_ruler": "afonso_v"}, "x")
    assert PD._describe("forced_card_played", {"card_natural_id": "TM-025", "card_name": "Boabdil", "from_state": "in_deck"}, "x").endswith("removed (from the deck)")
    assert PL.line("tm", "tm_siege_end", {"space": "Loja", "result": "lifted"}) == "🏰 Loja: the siege is lifted"
    assert PL.line("tm", "tm_siege_end", {"space": "Loja", "result": "taken"}) is None
    assert PL.line("tm", "tm_minor_resolved", {"activates": True, "minor": "genoa", "ally": "nasrid"}).endswith("Genoa is now an ally of the Nasrids")
    assert "falls ill" in PL.line("tm", "tm090_ruler_falls_ill", {"target_faction": "spain"})
    assert PL.line("tm", "game_end_pending", {}) and PL.line("ie", "game_end_confirmed", {})
    assert PL.line("tm", "setup_repaired", {}) is None


@pytest.mark.parametrize("lang,told", [("es", "Nuevo papa: Sixto IV"), ("zh", "Sixtus IV")])
def test_and_in_the_language_of_the_player(lang, told):
    from types import SimpleNamespace as N
    from app.castle import push_dispatcher as PD
    game = N(game_type_code="tm", players=[N(faction="spain")])
    say = lambda kind, data: PD._describe_in(lang, game, N(action_type=kind, action_data=data), "x")
    out = say("pope_succession", {"new_pope": "sixtus_iv", "old_pope": "paul_ii"})
    assert "_" not in out and "New Pope" not in out
    rows = say("headlines_revealed", {"order": [{"rank": 1, "faction": "spain", "headline_card_name": "Mercenaries", "support_card_name": "Tribute", "support_cp": 3}]})
    assert "Headline" not in rows and "Support" not in rows and "[SPAIN]" not in rows
    if lang == "es":
        assert "PA" in rows, rows

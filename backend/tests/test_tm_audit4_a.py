"""TM: the fourth audit (28 December 2026), waits, responses, treaties, seats and the moderator's tools."""
import copy
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app import main
from app.castle import deck_engine as de, game_end, models as cm, push_lines, reminders, waits
from app.castle.games.tm import extensions as X, impulses as IMP, open_questions as OQ, sieges as SG, windows as W
from tests.test_tm_audit2_c import table  # noqa: F401
from tests.test_tm_audit2_f import dice  # noqa: F401
from tests.test_tm_audit3_f import FOUR, SPAINS, assault, besieged_malaga, gate_closed, loja, raw, set_up, walk
from tests.test_tm_audit_move import _gv, _lead, _ship, _u  # noqa: F401

ONE = {"spain": ["TM-093"], "muslim": ["TM-064"], "portugal": ["TM-043"], "france": ["TM-121"]}


def play(t, who, nid, how=None, kind="event"):
    r = raw(t, who, "POST", f"/cards/{t.inst(nid).id}/play", {"play_type": kind, **({"tm_as": how} if how else {})})
    assert r.status_code == 200, r.text[:300]
    return r


def answer(t, who):
    f = (t.gv.get("tm_event") or {}).get("form")
    r = raw(t, who, "POST", "/tm/event", {"answers": {x["key"]: [o["value"] for o in x["options"]][:max(x["min"], 0)] for x in f["fields"]}})
    assert r.status_code == 200, r.text[:300]


def passed(t):
    return {p.faction for p in t.game().players if p.passed_current_turn and p.faction != "moderator"}


def all_pass(t, *who):
    for p in t.game().players:
        if p.faction in who:
            p.passed_current_turn = True
    t.db.commit()


def winter(t):
    return t.gv.get("tm_winter_started_turn") == t.game().current_turn


# ── CORA-1: a card owed is owed while something is asked too ─────────────────

def test_no_pass_decided_with_a_card_owed_and_a_question_open(table, monkeypatch):
    t = table()
    dice(monkeypatch, then=1)
    loja(t, "spain", dict(ONE, spain=["TM-061", "TM-093"]))
    play(t, "spain", "TM-061", "response")
    assert OQ.first(t.gv, 4)["key"] == OQ.EVENT
    for once in ("true", "false"):
        r = raw(t, "spain", "POST", "/end-turn", once=once)
        assert r.status_code == 400 and "now play another card" in r.json()["detail"]
    assert "must_play" in raw(t, "spain", "GET", "/tm/waiting").json()           # the page's button says it
    answer(t, "spain")
    assert not t.gv.get("tm_pass_plan") and "spain" not in passed(t)
    assert raw(t, "spain", "POST", "/end-turn").status_code == 400
    assert raw(t, "spain", "POST", f"/cards/{t.inst('TM-093').id}/play", {"play_type": "ops"}).status_code == 200


def test_a_pass_decided_before_the_response_is_not_made(table, monkeypatch):
    """A saved game may hold one: it is dropped, and its player alone is told."""
    t = table()
    dice(monkeypatch, then=1)
    loja(t, "spain", dict(ONE, spain=["TM-061", "TM-093"]))
    play(t, "spain", "TM-061", "response")
    t.set(tm_pass_plan={"spain": "good"})
    answer(t, "spain")
    assert "spain" not in passed(t) and not (t.gv.get("tm_pass_plan") or {}).get("spain")
    assert "another card" in raw(t, "spain", "GET", "/tm/waiting").json()["my_plans"]["pass"]["dropped"]


# ── CORA-4, CORA-5: the last card played as a response ───────────────────────

def test_the_winter_waits_for_the_form_of_the_last_card(table, monkeypatch):
    t = table()
    dice(monkeypatch, then=1)
    loja(t, "france", dict(ONE, france=["TM-061"]))
    all_pass(t, "muslim", "portugal", "spain")
    play(t, "france", "TM-061", "response")
    assert passed(t) == set(FOUR) and OQ.first(t.gv, 4)["key"] == OQ.EVENT
    assert not winter(t)
    raw(t, "spain", "GET", "/tm/resources")                        # the page only looks
    assert not winter(t)
    answer(t, "france")
    assert winter(t)


def test_the_winter_waits_for_the_assault_of_the_last_card(table, monkeypatch):
    t = table()
    dice(monkeypatch, then=1)
    besieged_malaga(t, "spain", dict(ONE, spain=["TM-055"]))
    all_pass(t, "muslim", "portugal", "france")
    r = raw(t, "spain", "POST", "/tm/assault", {"space": "malaga", "picks": SPAINS, "card": "TM-055", "tm_as": "response"})
    assert r.status_code == 200, r.text[:300]
    if t.gv["tm_engagement"]["step"] != "done":
        assert not winter(t)
        walk(t)
    assert passed(t) == set(FOUR) and winter(t)


def test_a_hand_emptied_by_a_response_closes_the_phase(table, monkeypatch):
    """France for good, Portugal and Spain for this impulse, the Muslim with his last card: four passes in a row."""
    t = table()
    dice(monkeypatch, then=1)
    loja(t, "portugal", dict(ONE, muslim=["TM-061"]))
    all_pass(t, "france")
    for f in ("portugal", "spain"):
        assert raw(t, f, "POST", "/end-turn", once="true").status_code == 200
    assert t.gv["tm_impulse"]["current"] == "muslim" and passed(t) == {"france"}
    play(t, "muslim", "TM-061", "response")
    answer(t, "muslim")
    assert passed(t) == set(FOUR) and winter(t)


# ── CORA-3, CORA-7: the treaties of France ───────────────────────────────────

def _bayonne(t):
    held = {"france": ["TM-083"], "spain": ["TM-055", "TM-080"], "portugal": ["TM-043"], "muslim": ["TM-064"]}
    set_up(t, "france", 4, held, _u("bayonne", "castile", 4), _lead("bayonne", "ferdinand"), _u("bayonne", "france", 1), _u("paris", "france", 2),
           ctrl={"bayonne": "france", "paris": "france", "burgos": "castile", "san_sebastian": "castile"},
           war=[["castile", "france"], ["aragon", "france"]], per={"spain": {"immediate_assault": "held"}})
    t.set(tm_sieges=SG.record(t.gv, "bayonne", "spain", ["castile"], "france", ["france"], 3, 0)["tm_sieges"])
    play(t, "france", "TM-083", kind="ops")
    gate_closed(t)
    r = raw(t, "france", "POST", "/tm/cp", {"action": "other", "cp": t.left("france"), "note": "x"})
    assert r.status_code == 200, r.text


def test_a_treaty_waits_for_the_moment_of_the_response_cards(table, monkeypatch):
    t = table()
    dice(monkeypatch, then=6)
    _bayonne(t)
    assert de.tm_gate(t.gv, 4)["waiting"] == ["spain"]
    for path, body in (("/tm/barcelona", {"mode": "a"}), ("/tm/senlis", {}), ("/tm/papacy-war", {})):
        r = raw(t, "france", "POST", path, body)
        assert r.status_code == 409 and "moment for response cards" in r.json()["detail"], (path, r.text)
    assert SG.sieges(t.gv).get("bayonne")
    assert raw(t, "spain", "POST", "/tm/impulse-gate", {"action": "pass"}).status_code == 200
    assert raw(t, "france", "POST", "/tm/barcelona", {"mode": "a"}).status_code == 200


def test_a_treaty_signed_before_the_card_is_the_impulses_only_one():
    st = IMP.note(dict(IMP.fresh(4, set()), current="france", **{IMP.TREATY_BEFORE: 0}), 4, "france", "ops", set(), card="x", cp=2)[0]
    st, _e, _w = IMP.spend(st, 4, "france", "other", cp=2)
    assert "one an impulse" in IMP.treaty_problem(st, 4)
    del st[IMP.TREATY_BEFORE]
    assert IMP.treaty_problem(st, 4) is None


# ── CORA-8: a moment after every action ──────────────────────────────────────

def test_the_cartography_roll_has_its_moment(table, monkeypatch):
    from tests.test_tm_cartography_roll import _gv as cgv
    t = table()
    t.ready("portugal", 4, {"portugal": ["TM-043"], "france": ["TM-083"], "spain": ["TM-061", "TM-081"], "muslim": ["TM-064"]})
    t.set(tm_board=True, tm_markers=cgv("nao_p01", "nao_p21")["tm_markers"],
          tm_window_cfg={p: dict({k: "never" for k in W.GROUPS}, **({"mercenary": "held"} if p == "spain" else {})) for p in FOUR})
    play(t, "portugal", "TM-043", kind="ops")
    gate_closed(t)
    dice(monkeypatch, then=3)
    r = raw(t, "portugal", "POST", "/tm/cartography", {"zone": "ocean_2", "player": "portugal"})
    assert r.status_code == 200, r.text
    g = de.tm_gate(t.gv, 4)
    assert g and g["kind"] == "action" and g["waiting"] == ["spain"]
    assert raw(t, "portugal", "POST", "/tm/cp", {"action": "other", "cp": 1, "note": "x"}).status_code == 409


def test_a_port_retreat_has_its_moment(table, monkeypatch):
    from app.castle.games.tm import naval as N
    t = table()
    dice(monkeypatch, then=3)
    set_up(t, "portugal", 4, {"portugal": ["TM-043"], "france": ["TM-083"], "spain": ["TM-061", "TM-081"], "muslim": ["TM-064"]},
           _u("corunna", "portugal", 3), _ship("corunna", "spain"), _u("lisbon", "portugal", 2),
           ctrl={"corunna": "castile", "lisbon": "portugal"}, war=[["portugal", "castile"]], per={"spain": {"mercenary": "held"}})
    play(t, "portugal", "TM-043", kind="ops")
    gate_closed(t)
    r = raw(t, "portugal", "POST", "/tm/actions", {"action": "control", "choice": "corunna"})
    assert r.status_code == 200, r.text
    todo = (t.gv.get(N.PORT_RETREATS) or [None])[0]
    assert todo and not de.tm_gate(t.gv, 4)
    r = raw(t, "spain", "POST", "/tm/port-retreat", {"space": "corunna", "to": todo["destinations"][0]})
    assert r.status_code == 200, r.text
    assert (de.tm_gate(t.gv, 4) or {}).get("waiting") == ["spain"]


# ── CORA-9: a finished game ──────────────────────────────────────────────────

def test_no_dismount_in_a_finished_game(table):
    t = table()
    set_up(t, "spain", 4, ONE, _u("seville", "castile", 1), _u("seville", "castile", 1, "cav"))
    g = t.game()
    g.game_variables = dict(g.game_variables, tm_victory={"type": "automatic", "turn": 4, "winners": ["spain"], "player": "spain"})
    game_end.finish(t.db, g, 4, None, "x", None)
    t.db.commit()
    assert raw(t, "moderator", "POST", "/moderator/confirm-end", {}).status_code == 200
    was = copy.deepcopy(t.gv["tm_markers"])
    r = raw(t, "spain", "POST", "/tm/dismount", {"space": "seville", "power": "castile", "n": 1})
    assert r.status_code == 409 and "game is over" in r.text and t.gv["tm_markers"] == was


# ── COMPAT-1: whoever takes over a seat is waited for from then on ───────────

def newcomer(t, users):
    seated = {p.user_id for p in t.game().players}
    return next(n for n, u in users.items() if u["id"] not in seated)


def test_the_player_of_a_new_seat_gets_the_reminders_from_the_start(table, users, monkeypatch):
    t = table()
    told = []
    monkeypatch.setattr(reminders, "_tell", lambda db, game, seat, r, wait, email: told.append(seat.user_id))
    t.db.query(cm.CastleWait).filter(cm.CastleWait.game_id != t.gid, cm.CastleWait.ended_at.is_(None)).update({"ended_at": datetime.now(timezone.utc)})
    t.db.query(cm.CastleWait).filter_by(game_id=t.gid).delete()
    now = datetime.now(timezone.utc)
    begun = now - timedelta(days=40)
    w = cm.CastleWait(game_id=t.gid, faction="muslim", phase="Action Phase", what="x", turn=1, started_at=begun)
    t.db.add(w)
    t.db.commit()
    old = next(p.user_id for p in t.game().players if p.faction == "muslim")
    for h in (25, 73, 169):
        assert reminders.run_once(t.db, begun + timedelta(hours=h)) == 1
    assert reminders.run_once(t.db, begun + timedelta(hours=400)) == 0 and told == [old] * 3
    new = users[newcomer(t, users)]["id"]

    def keep():                                                  # the only wait of the game, as a long one is
        t.db.expire_all()
        w = t.db.query(cm.CastleWait).filter_by(game_id=t.gid, faction="muslim").order_by(cm.CastleWait.id).first()
        w.ended_at, w.phase, w.what = None, "Action Phase", "x"
        t.db.query(cm.CastleWait).filter(cm.CastleWait.game_id == t.gid, cm.CastleWait.id != w.id).delete()
        t.db.commit()
        return w
    t.admin("PATCH", f"/games/{t.gid}/players/muslim", json={"new_user_id": old})        # nobody new
    keep()
    assert reminders.run_once(t.db, now + timedelta(hours=25)) == 0
    t.admin("PATCH", f"/games/{t.gid}/players/muslim", json={"new_user_id": new})
    w = keep()
    assert waits._utc(w.started_at) == begun                                              # the clock of the power goes on
    told.clear()
    assert reminders.run_once(t.db, now + timedelta(hours=23)) == 0
    assert reminders.by_hand(t.db, t.game(), "muslim", now + timedelta(hours=24)) == "sent"   # one by hand counts none
    for h in (26, 74, 170):
        assert reminders.run_once(t.db, now + timedelta(hours=h)) == 1
    assert reminders.run_once(t.db, now + timedelta(hours=500)) == 0 and told == [new] * 4


# ── COMPAT-2: what is shown to a seat is read by whoever holds it ────────────

def test_the_cards_shown_to_a_seat_go_with_the_seat(table, users, player_api):
    t = table()
    t.ready("spain", 4, dict(ONE))
    name = newcomer(t, users)
    raw(t, "spain", "POST", f"/cards/{t.inst('TM-093').id}/show", {"to_faction": "portugal"})
    raw(t, "muslim", "POST", "/show-hand", {"to_faction": "portugal"})
    seen = lambda api, **q: len(api("GET", f"/games/{t.gid}/shown-to-me", params=q).json())
    old, new = t.api["portugal"], player_api(name)
    had = seen(old, faction="portugal")
    assert had >= 2 and seen(new) == 0 and seen(t.api["france"]) == seen(t.api["france"], faction="portugal") == 0
    t.admin("PATCH", f"/games/{t.gid}/players/portugal", json={"new_user_id": users[name]["id"]})
    assert seen(new, faction="portugal") == seen(new) == had
    assert seen(old, faction="portugal") == seen(old) == 0


# ── COMPAT-3: a deleted game is read and changed by nobody until restored ────

@pytest.mark.parametrize("code", ["tm", "ie", "pip", "vq"])
def test_a_deleted_game_takes_no_move_and_gives_no_view(code, new_game, admin_api, db):
    gid = new_game(code)["id"]
    seat = {"tm": "spain", "ie": "germany", "pip": "england", "vq": "england"}[code]
    reads = [f"/games/{gid}", f"/games/{gid}/hand", f"/games/{gid}/diplomacy", f"/games/{gid}/log", f"/games/{gid}/sync-token"]
    before = {p: admin_api("GET", p, params={"faction": seat}, ok=False).status_code for p in reads}
    admin_api("DELETE", f"/games/{gid}")
    n = db.query(cm.CastleActionLog).filter_by(game_id=gid).count()
    for p in reads:
        assert admin_api("GET", p, params={"faction": seat}, ok=False).status_code == 404, p
    for p in ("/end-turn", "/tm/move", "/tm/impulse/done", "/diplomacy/end-round", "/tm/headlines/skip", "/show-hand"):
        assert admin_api("POST", f"/games/{gid}{p}", params={"faction": seat}, json={}, ok=False).status_code == 404, p
    db.expire_all()
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid).count() == n
    admin_api("POST", f"/admin/deleted-games/{gid}/restore")
    assert {p: admin_api("GET", p, params={"faction": seat}, ok=False).status_code for p in reads} == before


# ── COMPAT-5: the waits written by the version before ────────────────────────

def test_the_start_of_the_server_asks_again_whom_each_table_waits_for(table, monkeypatch):
    t = table()
    t.ready("spain", 4, dict(ONE))
    assert raw(t, "spain", "POST", "/tm/impulse/done").status_code < 500           # a command writes the rows
    waits.update(t.db, t.gid)
    t.db.commit()
    rows = lambda: {(r.faction, r.what) for r in t.db.query(cm.CastleWait).filter_by(game_id=t.gid, ended_at=None)}
    right = rows()
    assert right
    t.db.query(cm.CastleWait).filter_by(game_id=t.gid, ended_at=None).delete()
    t.db.add(cm.CastleWait(game_id=t.gid, faction="somebody", phase="Action Phase", what="old", turn=4, started_at=datetime.now(timezone.utc)))
    t.db.commit()
    monkeypatch.setattr(waits, "notify", lambda *a, **k: pytest.fail("nobody is told at the start"))
    monkeypatch.setenv("CASTLE_CLOCKS", "off")
    main._castle_waits_catch_up()
    t.db.expire_all()
    assert rows() == {("somebody", "old")}
    monkeypatch.setenv("CASTLE_CLOCKS", "on")
    main._castle_waits_catch_up()
    t.db.expire_all()
    assert rows() == right


# ── COMPAT-4 and the other new lines: the journal has a sentence for each ────

def test_the_page_has_a_sentence_for_each_new_line_of_the_journal():
    js = (Path(__file__).parents[2] / "frontend/castle/static/js/castle-app.js").read_text(encoding="utf-8")
    for kind in ("tm_assault_treachery", "tm_rules_switch", "tm_negotiation_gate", "headlines_choice_taken_back", "headlines_rank_passed_on"):
        assert f"case '{kind}':" in js, kind


# ── MOD-1: a card moved out of sight is named to who had it and who has it ───

def moves(api, t):
    return [(e["action_data"].get("from_state"), e["action_data"]["to_state"], e["action_data"].get("card_name"))
            for e in api("GET", f"/games/{t.gid}/log").json() if e["action_type"] == "admin_move_card"]


def test_the_journal_does_not_name_a_card_the_moderator_moves_out_of_sight(table, users, player_api):
    t = table()
    t.ready("spain", 4, dict(ONE, spain=["TM-086"]))
    inst, name = t.inst("TM-086").id, t.inst("TM-086").card.name
    for body in ({"target_state": "in_hand", "target_faction": "france"}, {"target_state": "in_deck", "deck_position": "top"},
                 {"target_state": "in_hand", "target_faction": "muslim"}, {"target_state": "discarded"},
                 {"target_state": "in_hand", "target_faction": "spain"}):
        assert raw(t, "moderator", "POST", "/admin/move-card", dict(body, instance_id=inst)).status_code == 200
    named = lambda api: [n for _a, _b, n in moves(api, t)]
    hidden = [None, None, None]
    assert named(t.admin) == [name] * 5
    assert named(t.api["portugal"]) == named(player_api(newcomer(t, users))) == hidden + [name] * 2        # face up: read by all
    assert named(t.api["spain"]) == [name, None, None, name, name]
    assert named(t.api["france"]) == [name, name, None, name, name]
    assert named(t.api["muslim"]) == [None, None, name, name, name]


def test_a_card_given_back_by_castle_is_named_to_its_player_only(table):
    t = table()
    t.ready("spain", 4, dict(ONE))
    de._log(t.db, t.gid, 4, None, "system", "auto_heal_orphan_card", {"faction": "spain", "card_natural_id": "TM-093", "card_name": "X"})
    t.db.commit()
    read = lambda who: next(e["action_data"] for e in t.api[who]("GET", f"/games/{t.gid}/log").json() if e["action_type"] == "auto_heal_orphan_card")
    assert read("spain")["card_name"] == "X" and set(read("france")) == {"faction"}
    assert push_lines.line("tm", "auto_heal_orphan_card", read("spain")) is None


# ── MOD-2: the moderator's switches leave a line ─────────────────────────────

def test_the_moderators_switches_are_in_the_journal(table):
    t = table()
    said = lambda: [(e["action_type"], e["action_data"]) for e in t.api["spain"]("GET", f"/games/{t.gid}/log").json()
                    if e["action_type"] in ("tm_rules_switch", "tm_negotiation_gate")]

    def rules(**r):
        assert raw(t, "moderator", "PATCH", "/variables", {"game_variables": {"tm_rules": r}}).status_code == 200
    rules(enforce=True)
    assert said() == []                                                # what it was already
    rules(enforce=False)
    rules(enforce=False, engagement=False)
    rules(enforce=True, engagement=True)
    assert said() == [("tm_rules_switch", {"rule": "enforce", "on": False}), ("tm_rules_switch", {"rule": "engagement", "on": False}),
                      ("tm_rules_switch", {"rule": "enforce", "on": True}), ("tm_rules_switch", {"rule": "engagement", "on": True})]
    was = bool(t.gv.get("tm_negotiation_gate"))
    for on in (was, not was, not was, was):
        assert raw(t, "moderator", "POST", "/diplomacy/negotiation", {"on": on}).status_code == 200
    assert said()[4:] == [("tm_negotiation_gate", {"on": not was}), ("tm_negotiation_gate", {"on": was})]


# ── MOD-4: a card chosen for the Headlines, moved by the moderator ───────────

ORDER = [("spain", "TM-083", "TM-093"), ("france", "TM-101", "TM-121"), ("portugal", "TM-032", "TM-043"), ("muslim", "TM-080", "TM-064")]


def moved(t, nid, faction):
    r = raw(t, "moderator", "POST", "/admin/move-card", {"instance_id": t.inst(nid).id, "target_state": "in_hand", "target_faction": faction})
    assert r.status_code == 200, r.text


def submit(t, who, h, s):
    return raw(t, who, "POST", "/tm/headlines/submit", {"headline_card_instance_id": t.inst(h).id, "support_card_instance_id": t.inst(s).id})


def phase(t):
    t.db.expire_all()
    return t.db.query(cm.CastleHeadlinesPhase).filter_by(game_id=t.gid, turn_number=t.game().current_turn).one()


def pending(t):
    t.ready("spain", 4, {f: [h, s] for f, h, s in ORDER})
    ph = phase(t)
    ph.status, ph.current_rank, ph.extra_state = "pending", 0, {}
    t.db.commit()


def test_a_headline_moved_after_the_reveal_lets_its_rank_be_passed_on(table):
    t = table()
    t.headlines(*ORDER, turn=4)
    moved(t, "TM-083", "muslim")
    assert "moderator moved" in raw(t, "spain", "GET", "/tm/waiting").json()["what"]
    seen = raw(t, "spain", "GET", "/tm/headlines").json()
    assert [s["headline_missing"] for s in seen["submissions"] if s["faction"] == "spain"] == [True]
    assert sum(s["headline_missing"] for s in seen["submissions"]) == 1
    assert raw(t, "france", "POST", "/tm/headlines/play-current", {}).status_code == 403
    moved(t, "TM-083", "spain")                                        # given back: it is played as any other
    assert not any(s["headline_missing"] for s in raw(t, "spain", "GET", "/tm/headlines").json()["submissions"])
    moved(t, "TM-083", "muslim")
    r = raw(t, "moderator", "POST", "/tm/headlines/play-current", {})
    assert r.status_code == 200 and r.json()["current_rank"] == 2 and t.state_of("TM-083") == "in_hand"
    assert "rank2_d6" in phase(t).extra_state


def test_a_support_moved_before_the_reveal_serves_one_headline_only(table):
    t = table()
    pending(t)
    for f, h, s in ORDER[:2]:
        assert submit(t, f, h, s).status_code == 200
    moved(t, "TM-121", "portugal")
    assert [s.player.faction for s in phase(t).submissions] == ["spain"]
    assert t.state_of("TM-101") == "in_hand" and "france" in raw(t, "spain", "GET", "/tm/waiting").json()["who"]
    assert submit(t, "portugal", "TM-032", "TM-121").status_code == 200
    assert submit(t, "france", "TM-101", "TM-121").status_code == 400
    assert [s.player.faction for s in phase(t).submissions] == ["spain", "portugal"]


def test_a_choice_broken_before_this_version_is_taken_back_at_the_next_one(table):
    t = table()
    pending(t)
    for f, h, s in ORDER[:2]:
        assert submit(t, f, h, s).status_code == 200
    i = t.inst("TM-121")                                               # as the version before left it
    i.state, i.held_by_player_id = "in_hand", t.seat_id("portugal")
    t.db.commit()
    assert submit(t, "portugal", "TM-032", "TM-121").status_code == 200
    assert [s.player.faction for s in phase(t).submissions] == ["spain", "portugal"] and t.state_of("TM-121") == "headlines_committed"
    assert submit(t, "muslim", "TM-080", "TM-064").status_code == 200 and phase(t).status == "pending"

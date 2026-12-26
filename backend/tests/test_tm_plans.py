"""TM: what a player decides ahead of his turn (castle/tm_plans.py; the owner, 26 Dec 2026):
no war or his wars, his Spring, his new units of the Winter; and the Winter's dice, never asked for."""
import pytest

from app.castle import deck_engine as de
from app.castle import models as cm
from app.castle.games.tm import spring as SP
from tests.test_tm_audit2_f import NO_SHIPS, SHIP, _reg, card, winter
from tests.test_tm_audit2_f import table  # noqa: F401  (the fixture)

FOUR = ("muslim", "portugal", "spain", "france")


def plan(t, who, ok=True, **body):
    r = t.call(who, "POST", "/tm/plan", body)
    assert (r.status_code == 200) is ok, r.text
    return r.json()


def mine(t, who):
    return t.call(who, "GET", "/tm/waiting").json()["my_plans"]


def logs(t, kind):
    return [a.action_data for a in t.db.query(cm.CastleActionLog).filter_by(game_id=t.gid, action_type=kind)
            .order_by(cm.CastleActionLog.sequence_number)]


# ── the declarations of war (9.4) ────────────────────────────────────────────

@pytest.fixture
def war(table):
    def _war(status="completed", **gv):
        t = table(turn=2, **gv)
        t.db.add(cm.CastleDiplomacyPhase(game_id=t.gid, turn_number=2, status=status))
        t.db.commit()
        return t
    return _war


def test_no_war_said_ahead_goes_through_one_after_the_other(war):
    t = war()
    v = t.call("france", "GET", "/tm/diplomacy").json()
    assert v["stage"] == "war" and v["war"]["order"] == list(FOUR) and v["ahead"]["options"]
    assert "ahead" not in t.call("muslim", "GET", "/tm/diplomacy").json()                  # it is his turn: the form itself
    for f in ("spain", "france", "portugal"):
        assert plan(t, f, what="war", none=True)["result"] == "planned"
    assert t.gv["tm_dipl"]["war"]["idx"] == 0 and not logs(t, "tm_dow_none")
    assert t.call("muslim", "POST", "/tm/diplomacy/declare", {"decls": []}).status_code == 200
    assert t.gv["tm_dipl"]["stage"] == "done" and [d["faction"] for d in logs(t, "tm_dow_none")] == list(FOUR)
    assert not t.gv.get("tm_plans")


def test_no_war_may_be_said_during_the_negotiations(war):
    t = war(status="active")
    v = t.call("muslim", "GET", "/tm/diplomacy").json()
    assert v["stage"] == "negotiation" and v["ahead"] == {"none_only": True}
    assert t.call("moderator", "GET", "/tm/diplomacy").json()["stage"] is None
    plan(t, "muslim", ok=False, what="war", decls=[{"by": "north_africa", "target": "portugal"}])
    plan(t, "muslim", what="war", none=True)
    assert "tm_dipl" not in t.gv or t.gv["tm_dipl"].get("turn") != 2
    t.db.query(cm.CastleDiplomacyPhase).filter_by(game_id=t.gid).update({"status": "completed"})
    t.db.commit()
    plan(t, "portugal", what="war", none=True)                                            # any write: the Muslim's comes first
    assert t.gv["tm_dipl"]["war"]["idx"] == 2


def test_it_is_private_and_may_be_taken_back(war):
    t = war()
    plan(t, "spain", what="war", none=True)
    assert mine(t, "spain")["war"]["none"] and not mine(t, "france")
    france = t.api("p4")
    assert "my_plans" not in france("GET", f"/games/{t.gid}/tm/waiting", ok=False, params={"faction": "spain"}).json()
    seen = t.call("france", "GET", "").json()
    assert "tm_plans" not in (seen.get("game_variables") or {})
    assert t.call("spain", "DELETE", "/tm/plan", what="war").json()["cancelled"]
    assert not mine(t, "spain")
    assert france("POST", f"/games/{t.gid}/tm/plan", ok=False, params={"faction": "spain"}, json={"what": "war", "none": True}).status_code == 403


def _hand_cp(t, who, *cps):
    return [card(t, f"TM-9{k}{n}", f"Card {k}{n}", who, ops_value=n) for k, n in enumerate(cps)]


def test_wars_decided_ahead_are_declared_and_paid(war):
    t = war()
    o = next(x for x in t.call("spain", "GET", "/tm/diplomacy").json()["ahead"]["options"] if x["cost"] and not x["minor"])
    pay = _hand_cp(t, "spain", 5, 5)
    d = [{"by": o["by"], "target": o["target"]}]
    plan(t, "spain", ok=False, what="war", decls=d, pay_ids=[])                            # not paid
    assert plan(t, "spain", what="war", decls=d, pay_ids=pay)["result"] == "planned"
    assert t.db.get(cm.CastleGameCardInstance, pay[0]).state == "in_hand"
    for f in ("muslim", "portugal"):
        t.call(f, "POST", "/tm/diplomacy/declare", {"decls": []})
    assert logs(t, "tm_dow")[-1]["faction"] == "spain" and t.gv["tm_dipl"]["war"]["idx"] == 3
    t.db.expire_all()
    assert t.db.get(cm.CastleGameCardInstance, pay[0]).state == "discarded"


def test_a_war_that_begins_meanwhile_or_cards_gone_ask_the_player_again(war):
    t = war()
    o = next(x for x in t.call("muslim", "GET", "/tm/diplomacy").json()["war"]["options"]
             if x["cost"] is not None and x["target"] in ("castile", "aragon", "spain", "portugal", "france"))
    victim = {"castile": "spain", "aragon": "spain"}.get(o["target"], o["target"])
    other = next(f for f in ("portugal", "spain", "france") if f != victim)
    plan(t, victim, what="war", none=True)
    plan(t, other, what="war", none=True)
    r = t.call("muslim", "POST", "/tm/diplomacy/declare", {"decls": [{"by": o["by"], "target": o["target"]}], "pay_ids": _hand_cp(t, "muslim", 9)})
    assert r.status_code == 200, r.text
    for f in FOUR[1:]:
        if f != victim and t.gv["tm_dipl"]["war"]["order"][t.gv["tm_dipl"]["war"]["idx"]] == f:
            t.call(f, "POST", "/tm/diplomacy/declare", {"decls": []})
    w = t.gv["tm_dipl"]["war"]
    assert w["order"][w["idx"]] == victim and "war" in mine(t, victim)["war"]["dropped"]
    assert t.call(victim, "GET", "/tm/waiting").json()["who"] == [victim]
    assert t.call(victim, "POST", "/tm/diplomacy/declare", {"decls": []}).status_code == 200


# ── the Spring (10) ──────────────────────────────────────────────────────────

@pytest.fixture
def spring(table):
    def _spring(stage="troops", idx=0, markers=(), clear=(), **gv):
        return table(markers, clear=clear, tm_spring={"turn": 1, "stage": stage, "idx": idx, "order": list(FOUR), "done": {}}, **gv)
    return _spring


def _skips(t, who):
    return [{"power": p, "skip": True} for p in SP.deploy_powers(t.game, who)]


def test_no_deployment_ahead_brings_the_action_phase_at_once(spring):
    t = spring()
    assert "troops" in t.call("spain", "GET", "/tm/spring").json()["ahead"]
    for f in ("france", "spain", "portugal"):
        assert plan(t, f, what="troops", none=True)["result"] == "planned"
    assert t.call("muslim", "POST", "/tm/spring/deploy", {"plans": _skips(t, "muslim")}).status_code == 200
    assert t.gv["tm_spring"]["stage"] == "done" and not t.gv.get("tm_plans")


def test_troops_sent_ahead_go_when_the_turn_comes_or_the_player_is_asked(spring):
    t = spring()
    rows = t.call("spain", "GET", "/tm/spring").json()["ahead"]["troops"]
    row, key = next((r, k) for r in rows for k in r["keys"] if k["dests"] and k["land_only"] and any(not c["needs_multi"] for c in k["classes"]))
    cls = next(c for c in key["classes"] if not c["needs_multi"] and "art" not in c["cls"])
    go = {"power": row["power"], "origin": key["id"], "dest": key["land_only"][0], "units": {cls["cls"]: cls["options"][0]}, "leaders": []}
    plans = [go] + [{"power": r["power"], "skip": True} for r in rows if r is not row]
    plan(t, "spain", ok=False, what="troops", plans=[dict(go, dest="granada")] + plans[1:])
    plan(t, "spain", what="troops", plans=plans)
    here = lambda s: sum(int(m.get("v") or 1) for m in t.gv["tm_markers"] if m.get("space") == s and SP._cls(m) == cls["cls"])
    was = here(go["dest"])
    for f in ("muslim", "portugal"):
        assert t.call(f, "POST", "/tm/spring/deploy", {"plans": _skips(t, f)}).status_code == 200
    assert t.gv["tm_spring"]["done"].get(f"troops:{row['power']}") and here(go["dest"]) == was + cls["options"][0]
    # the same, with the Plague come to that key meanwhile: he is asked
    t = spring()
    plan(t, "spain", what="troops", plans=plans)
    t.put({"tm_markers": t.gv["tm_markers"] + [{"kind": "status", "type": "plague", "space": go["origin"]}]})
    for f in ("muslim", "portugal"):
        t.call(f, "POST", "/tm/spring/deploy", {"plans": _skips(t, f)})
    assert SP._current(t.gv["tm_spring"]) == "spain" and "Plague" in mine(t, "spain")["troops"]["dropped"]


def test_the_spring_is_decided_from_the_headlines_on_and_not_before(table):
    t = table()
    assert t.call("spain", "GET", "/tm/spring").json()["stage"] is None
    plan(t, "spain", ok=False, what="troops", none=True)
    t.db.query(cm.CastleHeadlinesPhase).filter_by(game_id=t.gid).delete()
    t.db.add(cm.CastleHeadlinesPhase(game_id=t.gid, turn_number=1, status="pending"))
    t.db.commit()
    v = t.call("spain", "GET", "/tm/spring").json()
    assert v["stage"] == "headlines" and v["ahead"]["troops"]
    assert t.call("moderator", "GET", "/tm/spring").json()["stage"] is None
    for f in FOUR:
        plan(t, f, what="troops", none=True)
    from app.castle import tm_spring
    tm_spring.start(t.db, t.game)
    t.db.commit()
    de_run(t)
    assert t.gv["tm_spring"]["stage"] == "done"


def de_run(t):
    from app.castle import tm_plans
    n = tm_plans.run(t.db, t.game)
    t.db.commit()
    return n


def test_the_naval_escort_ahead(spring):
    t = spring(stage="naval", clear=NO_SHIPS, markers=[SHIP("lisbon", "portugal")] * 2 + [SHIP("denia")] * 2
               + [{"kind": "control", "space": "ocean_1", "power": f, "shape": "hex"} for f in ("portugal", "spain")])
    t.put({"tm_spring": dict(t.gv["tm_spring"], idx=1, turn=3)}, turn=3)
    v = t.call("spain", "GET", "/tm/spring").json()["ahead"]
    assert set(v) == {"naval", "troops"}
    plan(t, "spain", ok=False, what="naval", frm="denia", to="ocean_5")
    plan(t, "spain", what="naval", frm="denia", to="ocean_1")
    plan(t, "spain", what="troops", none=True)
    assert t.ships("ocean_1", "spain") == 0
    assert t.call("portugal", "POST", "/tm/spring/naval", {}).status_code == 200
    assert t.ships("ocean_1", "spain") == 1 and t.gv["tm_spring"]["stage"] == "troops"
    assert set(mine(t, "spain")) == {"troops"}


# ── the new units of the Winter (18.6) ───────────────────────────────────────

def _winter_done(t):
    """Every 18.5 step done."""
    st = dict(t.gv["tm_resources"])
    items = de.tm_resources_items(t.game)
    t.put({"tm_resources": dict(st, done=dict(st["done"], **{it["key"]: {"key": it["key"], "player": it["player"], "label": it["label"], "confirmed": True}
                                                             for it in items if it["kind"] in ("plague", "disband", "home")}))})


def _all(t, who):
    return {pw: {"space": o["spaces"][-1], "kind": o["kinds"][0]} for pw, o in de.tm_replacement_options(t.game)[who].items()}


def test_the_winters_unit_is_placed_without_waiting_for_its_player(table):
    t = table(**winter())
    assert t.call("spain", "GET", "/tm/waiting").json()["winter_ahead"]
    picks = {f: _all(t, f) for f in FOUR}
    plan(t, "spain", ok=False, what="winter", picks={})                                   # every power adds one
    for f in FOUR:
        assert plan(t, f, what="winter", picks=picks[f])["result"] == "planned"
    assert not (t.gv.get("tm_replacements") or {}).get("picks")
    _winter_done(t)
    assert de_run(t) == 4
    assert t.gv["tm_replacements"]["done"] and t.gv["tm_replacements"]["picks"]["spain"] == picks["spain"]


def test_a_key_lost_meanwhile_asks_him_again(table):
    t = table(**winter())
    picks = _all(t, "france")
    plan(t, "france", what="winter", picks=picks)
    key = picks["france"]["space"]
    t.put({"tm_markers": t.gv["tm_markers"] + [{"kind": "status", "type": "unrest", "space": key}]})
    _winter_done(t)
    de_run(t)
    assert "france" in de.tm_replacements_pending(t.game) and "cannot go" in mine(t, "france")["winter"]["dropped"]


def test_with_one_place_only_castle_places_it(table, monkeypatch):
    t = table(**winter())
    monkeypatch.setattr(de, "tm_replacement_options", lambda g: {f: ({"france": {"spaces": ["paris"], "kinds": ["regular"]}} if f == "france" else
                                                                    {"castile": {"spaces": ["toledo", "seville"], "kinds": ["regular"]}} if f == "spain" else {}) for f in FOUR})
    _winter_done(t)
    assert de_run(t) == 3 and de.tm_replacements_pending(t.game) == ["spain"]
    r = t.call("spain", "POST", "/tm/replacements", {"faction": "spain", "picks": {}})
    assert r.status_code == 400 and "Castile" in r.json()["detail"]
    assert t.call("moderator", "POST", "/tm/replacements", {"faction": "spain", "picks": {}}).status_code == 200


def test_the_winters_dice_are_never_asked_of_a_player(table):
    t = table(_reg("villena", "castile", 3, "M"), clear=("villena",), **winter())
    v = t.call("spain", "GET", "/tm/resources").json()
    for it in v["items"]:
        if it["kind"] in ("plague", "disband"):
            assert it.get("done") or it.get("pending"), it
    assert t.call("spain", "POST", "/tm/resources/by-hand", {"key": "home:spain"}).status_code == 403


# ── games in progress, other games ───────────────────────────────────────────

def test_a_plan_of_another_turn_is_forgotten(war):
    t = war(tm_plans={"muslim": {"war": {"turn": 1, "none": True}}})
    t.call("muslim", "GET", "/tm/diplomacy")
    assert de_run(t) == 0 and not mine(t, "muslim")
    plan(t, "spain", what="war", none=True)
    assert set(t.gv["tm_plans"]) == {"spain"}

"""TM, the third audit: who is told that the table waits for them (the bar, My Games, the push),
and the small texts of the page. Each case names its finding."""
import pytest

from app.castle import models as cm
from app.castle import waits
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import impulses as IMP
from app.castle.games.tm import moves as MV
from tests.conftest import tm_headlines_over
from tests.test_tm_audit2_f import LEAD, SHIP, SQ, card, winter
from tests.test_tm_audit2_f import table  # noqa: F401  (the fixture)

FOUR = ["muslim", "portugal", "spain", "france"]


def _turn_of(t, who, turn=1, **gv):
    tm_headlines_over(t.db, t.gid, turn)
    t.put(dict({"tm_impulse": {"turn": turn, "n": 1, "current": who, "log": [], "passes": 0}}, **gv), turn)
    waits.update(t.db, t.gid)
    t.db.commit()


def bar(t, who):
    return t.call(who, "GET", "/tm/waiting").json()


def mine(t, who):
    """What My Games tells this player of the table."""
    rows = t.api(f"p{FOUR.index(who) + 1}")("GET", "/games/waiting").json()
    return next((x for x in rows if x["id"] == t.gid), None)


def opened(t):
    return {(w.faction, w.phase) for w in t.db.query(cm.CastleWait).filter_by(game_id=t.gid, ended_at=None)}


# ── FIXCP-7: the pause for Witchcraft ────────────────────────────────────────

def test_fixcp7_the_pause_for_witchcraft_waits_for_its_holder_and_tells_nobody_else(table):
    t = table()
    wc = card(t, "TM-062", "Witchcraft", "france", card_type="response")
    c = card(t, "TM-085", "Peasant Revolts", "spain")
    _turn_of(t, "spain")
    assert wc and t.call("france", "POST", "/tm/response-config", {"mode": "pause", "targets": {"CP": "spain"}}).status_code == 200
    assert t.call("spain", "POST", f"/cards/{c}/play", {"play_type": "ops"}).status_code == 200
    assert t.gv["pending_witchcraft"]["waiting"] == "france"
    for f in FOUR + ["moderator"]:
        w = bar(t, f)
        # only its holder is told (and the moderator, as with every card window)
        assert w["who"] == (["france"] if f in ("france", "moderator") else []) and "mine" not in w
        assert ("possible response card" in w["what"]) is (f != "france")
    assert "Witchcraft" in bar(t, "france")["what"]
    assert opened(t) == {("france", "private:Response card")}
    assert mine(t, "france")["phase"] == "Response card" and mine(t, "spain") is None
    assert not t.admin("GET", f"/games/{t.gid}/moderator/clocks").json()["current"]            # Spain's clock stops
    assert t.call("france", "POST", "/events/witchcraft-response", {"use": False, "faction": "france"}).status_code == 200
    assert bar(t, "spain")["who"] == ["spain"] and "mine" not in bar(t, "france")
    assert mine(t, "france") is None and mine(t, "spain")


def test_fixcp7_the_old_pause_waits_for_those_who_have_not_answered(table):
    t = table()
    _turn_of(t, "spain", pending_witchcraft={"player_faction": "spain", "no_responses": ["muslim"], "deferred": {}})
    # everybody is asked whatever they hold: nothing to hide
    assert set(waits.everyone_of(waits.waiting_now(t.db, t.game))) == {"portugal", "france"} and not waits.private_now(t.game)


# ── PAGEA-2: the moment before an impulse, told to whom it waits for ─────────

def test_pagea2_the_moment_before_an_impulse_is_said_to_its_player_only(table):
    t = table()
    _turn_of(t, "muslim", tm_impulse_gate={"turn": 1, "n": 1, "next": "muslim", "waiting": ["portugal"]})
    for f in FOUR:
        w = bar(t, f)
        assert w["gate"] and w["who"] == [] and ("mine" in w) is (f == "portugal")
    assert "the Muslim player's impulse" in bar(t, "portugal")["mine"]["what"]
    # nobody reads another's: neither another player nor the moderator from their own seat
    other = t.api("p3")("GET", f"/games/{t.gid}/tm/waiting", ok=False, params={"faction": "portugal"}).json()
    assert "mine" not in other
    assert "mine" not in t.admin("GET", f"/games/{t.gid}/tm/waiting").json()


# ── FIXCP-8: the Winter's Algiers Regency step ───────────────────────────────

def test_fixcp8_only_the_muslim_is_waited_for_while_the_algiers_regency_is_open(table):
    t = table([SHIP("algiers", "north_africa", "C") for _ in range(3)] + [LEAD("barbarossa", "algiers"),
              {"kind": "control", "space": "algiers", "power": "north_africa"}],
              clear=("algiers",), algiers_regency=True, **winter(algiers=True, await_events=True))
    w = bar(t, "spain")
    assert (w["phase"], w["who"]) == ("Winter", ["muslim"]) and "Algiers Regency" in w["what"]
    # a combat its ships open: whoever must answer it
    t.put({"tm_engagement": {"id": 9, "kind": "naval", "step": "n_avoid", "waiting": ["portugal"], "mover": "muslim",
                             "from": "alboran", "to": "cadiz", "picks": SQ("north_africa", 1, "C")}})
    w = bar(t, "spain")
    assert (w["phase"], w["who"]) == ("Battle", ["portugal"])
    t.put({"tm_engagement": None, "tm_resources": dict(t.gv["tm_resources"], done={"algiers:muslim": {"confirmed": True}})})
    w = bar(t, "spain")
    assert w["phase"] == "Winter" and w["who"] != ["muslim"]


# ── FLOW-A5: a retreat to choose, and whom the table waits for meanwhile ─────

ROW = {"space": "malaga", "player": "muslim", "powers": ["nasrid"], "destinations": ["alhama", "sohail"]}


def test_flowa5_a_pending_retreat_holds_the_impulse_and_the_bar_says_so(table):
    """15.3: the stack retreats at once. Until then nobody goes on (open_questions.py), so the bar, My Games
    and the push name only who retreats, and the page gives the reason the routes give."""
    t = table()
    _turn_of(t, "france", tm_siege_retreats=[ROW])
    w = bar(t, "spain")
    assert (w["phase"], w["who"]) == ("Retreat", ["muslim"]) and "also" not in w
    assert opened(t) == {("muslim", "Retreat")} and mine(t, "france") is None and "retreat" in mine(t, "muslim")["what"]
    asked = t.call("france", "GET", "").json()["tm_question"]
    r = t.call("france", "POST", "/tm/impulse/done", {})
    assert asked["who"] == ["muslim"] and r.status_code in (400, 409) and r.json()["detail"] == asked["text"]


def test_flowa5_who_may_answer_at_the_same_time_is_named_too(table):
    """A retreat does not wait for a battle elsewhere: both are asked now."""
    t = table()
    _turn_of(t, "spain", tm_siege_retreats=[ROW], tm_engagement={
        "id": 9, "kind": "naval", "step": "n_avoid", "waiting": ["portugal"], "mover": "spain", "from": "alboran", "to": "cadiz", "picks": SQ("spain", 1)})
    w = bar(t, "france")
    assert (w["phase"], w["who"]) == ("Battle", ["portugal"])
    assert [(x["phase"], x["who"]) for x in w["also"]] == [("Retreat", ["muslim"])]
    assert opened(t) == {("portugal", "Battle"), ("muslim", "Retreat")} and "retreat" in mine(t, "muslim")["what"]


def test_flowa5_two_retreats_are_one_line(table):
    t = table()
    port = {"space": "corunna", "player": "france", "power": "france", "destinations": ["cantabrian"]}
    t.put({"tm_markers": t.gv["tm_markers"] + [SHIP("corunna", "france")]})
    _turn_of(t, "spain", tm_siege_retreats=[ROW], tm_port_retreats=[port])
    w = bar(t, "spain")
    assert w["who"] == ["muslim", "france"] and "also" not in w


# ── FLOW-A9: the passage through a strait ────────────────────────────────────

def test_flowa9_who_may_grant_a_passage_is_told_and_only_they(table):
    t = table()
    _turn_of(t, "spain", tm_passage={"turn": 1, "requests": [{"id": 1, "asker": "spain", "passage": "gibraltar",
                                                              "holders": ["portugal", "muslim"], "answers": {"muslim": False}, "status": "open"}]})
    w = bar(t, "portugal")
    assert w["who"] == ["spain"] and w["mine"]["phase"] == "Passage" and "Strait of Gibraltar" in w["mine"]["what"]
    assert "mine" not in bar(t, "muslim") and "mine" not in bar(t, "france")                    # answered; not asked
    assert opened(t) == {("spain", "Action Phase"), ("portugal", "private:Passage")}
    assert mine(t, "portugal")["phase"] == "Passage"
    st = t.gv["tm_passage"]
    t.put({"tm_passage": dict(st, requests=[dict(st["requests"][0], status="granted", answers={"portugal": True})])})
    waits.update(t.db, t.gid)
    assert "mine" not in bar(t, "portugal") and ("portugal", "private:Passage") not in opened(t)


def test_flowa9_a_request_of_an_earlier_turn_asks_nobody(table):
    t = table(turn=2)
    _turn_of(t, "spain", 2, tm_passage={"turn": 1, "requests": [{"id": 1, "asker": "spain", "passage": "gibraltar",
                                                                 "holders": ["portugal"], "answers": {}, "status": "open"}]})
    assert waits.private_now(t.game) == []


# ── TEXT-2, PAGEA-17: what the texts say ─────────────────────────────────────

def test_text2_the_refusal_of_a_strait_says_where_passage_is_asked():
    from tests.test_rules_tm_movecheck import NS, _chk, _warned
    from tests.test_rules_tm_events import _gv
    gv = _gv()
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("space") not in ("tangier", "ceuta", "gibraltar")] + [
        {"kind": "control", "space": s, "power": "portugal"} for s in ("tangier", "ceuta", "gibraltar")]
    chk = _chk(gv, "cadiz", "alboran", NS)
    assert _warned(chk, "the “Table” tab, Ask for passage") and not _warned(chk, "below the map")


def test_pagea17_naos_go_by_what_is_printed_on_them(table):
    from tests.test_rules_tm_events import FakeHands, _gv, _play
    gv = _gv()
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("kind") != "nao"] + [
        {"kind": "nao", "id": "columbus", "space": "built_naos"}, {"kind": "nao", "id": "nao_s01", "space": "ocean_1"}]
    gv["colonies"] = {"cumana": {"owner": None, "ocean": "ocean_7", "resource_id": None}}
    p = _play(FakeHands(gv), "TM-121", "spain")
    labels = [o["label"] for f in p["form"]["fields"] if f["key"] == "nao" for o in f["options"]]
    assert labels == ["Columbus (Built Naos box)", f"C0·P1 ({MV.place_name('ocean_1')})"]


def test_pagea17_no_more_militia_lost_than_there_is():
    from tests.test_rules_tm_events import FakeHands, _gv, _play
    gv = _gv(north_africa=[("fez", 2, "north_africa.inf.1")])
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("kind") != "unit" or m.get("space") == "fez"]
    for m in gv["tm_markers"]:
        if m.get("space") == "fez" and m.get("ctype") == "north_africa.inf.1":
            m["face"] = "M"
    p = _play(FakeHands(gv), "TM-066", "spain")
    n = sum(x["n"] for x in E.picks_of(gv, "fez", ["north_africa"]) if x.get("cls", "").endswith("|inf|M"))
    assert [o["value"] for o in p["form"]["fields"][1]["options"]] == [str(i) for i in range(1, min(6, n) + 1)]


# ── PAGEA-5: what a form proposes is no bigger than its leaders allow (5.1) ──

def test_pagea5_a_formation_within_its_leaders_limit():
    from app.castle.games.tm import spring as SP
    big = {"castile|inf|M": 4, "castile|inf|R": 5, "castile|cav|": 1, "castile|art|": 2}
    out = SP.within_limit({}, big, [])
    n = {c.split("|")[1] + c.split("|")[2]: v for c, v in out.items()}
    assert n["art"] == 2 and n["infR"] + n["cav"] == 4 and "infM" not in n          # 4 without a leader; the militia stays first
    assert SP.within_limit({}, {"castile|inf|R": 3}, []) == {"castile|inf|R": 3}
    assert SP.within_limit({}, {"castile|inf|R": 9}, [], {"castile|inf|R": [2, 6, 9]}) == {"castile|inf|R": 2}     # what the counters allow


# ── PAGEA-10: what a Home card's CP cannot pay for is not lit up ─────────────

def test_pagea10_targets_look_at_the_home_card(table):
    import json
    from urllib.parse import quote
    t = table([{"kind": "unit", "space": "cartagena", "ctype": "castile.inf.1", "v": 1, "face": "R"} for _ in range(2)], clear=("cartagena", "albox"))
    _turn_of(t, "spain")

    def lit(home):
        t.put({"tm_impulse": {"turn": 1, "n": 1, "current": "spain", "passes": 0, "log": [
            {"n": 1, "player": "spain", "kind": "ops", "card": "X", "cp": 5, "spent": [], "home": home}]}})
        r = t.api("p3")("GET", f"/games/{t.gid}/tm/move-targets?faction=spain&from=cartagena&picks={quote(json.dumps(picks))}", ok=False)
        assert r.status_code == 200, r.text
        return {x["to"]: x["why"] for x in r.json()["targets"]}
    picks = E.picks_of(t.gv, "cartagena", ["castile"])
    free, home = lit(None), lit(["aragon"])
    ok = [k for k, why in free.items() if not why]
    assert ok and set(home) <= set(free)
    assert all("of Aragon taking part (11.0)" in home[k] for k in ok if k in home)


def test_pagea5_the_assault_dialog_is_told_how_many_may_go(table):
    import json
    from urllib.parse import quote
    t = table([{"kind": "unit", "space": "arevalo", "ctype": "castile.inf.1", "v": 1, "face": "R"} for _ in range(7)], clear=("arevalo",))
    picks = E.picks_of(t.gv, "arevalo", ["castile"])
    r = t.api("p3")("GET", f"/games/{t.gid}/tm/odds?space=arevalo&faction=spain&picks={quote(json.dumps(picks))}").json()
    assert r["size"] == {"limit": 4, "fit": {picks[0]["cls"]: 4}}


def test_pagea5_the_spring_begins_with_what_the_leaders_allow(table):
    from app.castle.games.tm import spring as SP
    t = table()
    st = {"done": {}}
    power = SP.deploy_powers(t.game, "spain")[0]
    home = SP.home_keys_with_troops(t.game, power, st)[0]
    t.put({"tm_markers": [m for m in t.gv["tm_markers"] if m.get("space") != home or m.get("kind") == "control"]
           + [{"kind": "unit", "space": home, "ctype": f"{power}.inf.1", "v": 1, "face": "R"} for _ in range(9)]})
    row = next(k for r in SP._troop_rows(t.game, st, "spain") for k in r["keys"] if k["id"] == home)
    assert sum(row["start"].values()) == 4 and row["limit"] == 4

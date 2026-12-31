"""IE without the table's hands: the events, the cards, the victory and the sequence (the last of them, 28 Dec 2026)."""
import copy

import pytest

from app.castle import models as cm
from app.castle import game_end
from app.castle.games.ie import events as EV
from app.castle.games.ie import goals as GOALS
from app.castle.games.ie import sequence as SEQ
from app.castle.games.ie import victory as V
from app.castle.games.ie import victory_db as VDB
from tests.seeding import IE_WARN  # noqa: F401 - the seeding of the fixtures
from tests.test_ie_enforce_defaults import POWERS, SEAT, _gv, _store
from tests.test_ie_events import Bench


@pytest.fixture
def bench(new_game, admin_api, player_api, db, monkeypatch):
    b = Bench(new_game, admin_api, player_api, db, monkeypatch)
    while b.choices():                       # Metternich's Legacy, turn 1
        b.answer(b.choices()[0]["default"])
    return b


def game(b):
    b.db.expire_all()
    return b.db.get(cm.CastleGame, b.gid)


def nudge(b):
    EV.nudge(b.db, game(b), None, "test")
    b.db.commit()


def switch_off(b, *features):
    b.gv(ie_auto=[x for x in _gv(b.db, b.gid)["ie_auto"] if x not in features])


def ngs(b, p, state="in_hand"):
    return GOALS.cards(b.db, game(b), p, state)


def hold(b, p, *nids):
    """p holds these National Goals, face down, and no other; eight more in its deck."""
    pl = next(x for x in game(b).players if x.faction == p)
    b.db.query(cm.CastleGameCardInstance).filter_by(game_id=b.gid, deck_type="ng", held_by_player_id=pl.id).delete()
    for nid in [n for n, d in V.NG.items() if d["power"] == p]:
        card = b.db.query(cm.CastleCard).filter_by(game_type_code="ie", card_natural_id=nid).first()
        if card is None:
            card = cm.CastleCard(game_type_code="ie", card_natural_id=nid, name=V.NG[nid]["name"], card_type="ng",
                                 deck_type="ng", available_from_turn=99)
            b.db.add(card)
            b.db.flush()
        b.db.add(cm.CastleGameCardInstance(game_id=b.gid, card_id=card.id, deck_type="ng", turn_entered=1, secret=True,
                                           state="in_hand" if nid in nids else "in_deck", held_by_player_id=pl.id))
    b.db.commit()


def detonate(b):
    from app.castle import deck_engine
    deck_engine.ie_detonate_great_war(b.db, game(b), None, "test")
    b.db.commit()


def log(b, kind):
    b.db.expire_all()
    return [r.action_data or {} for r in b.db.query(cm.CastleActionLog).filter_by(
        game_id=b.gid, action_type=kind).order_by(cm.CastleActionLog.sequence_number)]


# ── National Goals ───────────────────────────────────────────────────────────

THREE = {p: [n for n, d in V.NG.items() if d["power"] == p][:3] for p in POWERS}


def test_at_the_outbreak_the_goals_are_completed_in_private_then_scored(bench):
    b = bench
    for p in POWERS:
        hold(b, p, *(THREE[p] if p not in ("uk", "russia") else THREE[p][:2] if p == "uk" else THREE[p][:1]))
    detonate(b)
    for _ in range(12):                                          # the choices of the sides, if any, come first (25.2)
        if any(c["kind"] == "ev_card" for c in b.choices()) or not b.choices():
            break
        c = b.choices()[0]
        b.answer(c["default"], who=c["who"])
    cs = {c["who"]: c for c in b.choices()}
    assert set(cs) == {"uk", "russia"} and not log(b, "ie_vp_scored")
    assert all(i.secret for i in ngs(b, "france"))               # nothing is shown before every power has three
    drawn = b.menu("uk")["event_cards"][cs["uk"]["id"]]
    assert len(drawn) == 3 and not b.menu("france")["event_cards"]
    assert not any(x["nid"] in b.api(SEAT["france"])("GET", f"/games/{b.gid}").text for x in drawn)
    b.answer("card", who="uk", card=drawn[1]["id"])
    b.answer("card", who="russia", card=b.menu("russia")["event_cards"][cs["russia"]["id"]][0]["id"])
    c = next(c for c in b.choices() if c["kind"] == "ev_card")
    assert c["who"] == "russia"                                   # one is still missing
    # the National Goals' own page answers it too
    i = ngs(b, "russia", "ng_selecting")[2]
    b.api(SEAT["russia"])("POST", f"/games/{b.gid}/ie/ng/select", params={"faction": "russia"}, json={"keep_instance_id": i.id})
    assert drawn[1]["nid"] in [i.card.card_natural_id for i in ngs(b, "uk")]
    assert all(len(ngs(b, p)) == 3 and not any(x.secret for x in ngs(b, p)) for p in POWERS)
    rec = _gv(b.db, b.gid)["ie_vp_scored"]
    assert rec["moment"] == "gw_outbreak" and {p: b.track(f"{p}_vp") for p in POWERS} == \
        {p: str(max(0, min(15, v))) for p, v in rec["totals"].items()}
    assert GOALS.DUE not in _gv(b.db, b.gid)
    assert not [n for n in (_gv(b.db, b.gid).get("ie_gw") or {}).get("notes") or [] if n["id"] == "ng"]


def test_without_the_switch_the_outbreak_reveals_and_scores_at_once(bench):
    switch_off(bench, "events", "responses")
    hold(bench, "uk", *THREE["uk"][:1])
    detonate(bench)
    assert len(ngs(bench, "uk")) == 1 and not ngs(bench, "uk")[0].secret and len(log(bench, "ie_vp_scored")) == 1
    assert GOALS.DUE not in _gv(bench.db, bench.gid)


@pytest.mark.parametrize("on", [True, False])
def test_a_fourth_goal_sends_one_back(bench, on):
    b, p = bench, "france"
    if not on:
        switch_off(b, "events")
    hold(b, p, *THREE[p])
    for x in game(b).players:
        x.passed_current_turn = True
        if x.faction == p:
            x.extra_state = {k: v for k, v in (x.extra_state or {}).items() if k != "ng_selected_turns"}
    b.db.commit()
    api = b.api(SEAT[p])
    drawn = api("POST", f"/games/{b.gid}/ie/ng/draw", params={"faction": p}).json()
    r = api("POST", f"/games/{b.gid}/ie/ng/select", params={"faction": p}, json={"keep_instance_id": drawn[0]["id"]}, ok=None)
    if not on:
        assert r.status_code == 200 and len(ngs(b, p)) == 4
        return
    assert r.status_code == 400 and "return one from your hand" in r.text
    api("POST", f"/games/{b.gid}/ie/ng/select", params={"faction": p},
        json={"keep_instance_id": drawn[0]["id"], "return_from_hand_instance_id": ngs(b, p)[0].id})
    assert len(ngs(b, p)) == 3 and drawn[0]["id"] in [i.id for i in ngs(b, p)] and not ngs(b, p, "ng_selecting")


def test_napoleons_legacy_is_revealed_with_the_declaration(bench):
    from app.castle.games.ie import war_db as WDB
    b = bench
    hold(b, "france", "IE-224")
    b.play("france", "IE-020", how="ops")
    c = EV._ctx(b.db, game(b), "france", None, "x")
    assert WDB.view(c)["declare"]["reveal_ng"] is True
    GOALS.reveal_napoleon(c, {"reveal_ng": True, "aim": "colonial"})
    assert ngs(b, "france")[0].secret
    GOALS.reveal_napoleon(c, {"reveal_ng": True, "aim": "conquest"})
    assert not ngs(b, "france")[0].secret and not WDB.view(c)["declare"]["reveal_ng"]


# ── victory ──────────────────────────────────────────────────────────────────

def test_the_track_moves_by_itself_and_the_winner_is_named(bench):
    b = bench
    gv = _gv(b.db, b.gid)
    b.gv(ie_rules=dict(gv.get("ie_rules") or {}, vp="warn"))
    b.drop("uk_vp")
    b.put("france_vp", "vp.9")                                   # a second marker, by mistake
    rec = VDB.score(b.db, game(b), 7, "end", None, "test")
    b.db.commit()
    assert rec["applied"] and rec["winners"] == V.tied_top(rec["totals"])
    assert [m["space"] for m in b.ms if m["type"] == "uk_vp"] == [f"vp.{max(0, rec['totals']['uk'])}"]
    assert len([m for m in b.ms if m["type"] == "france_vp"]) == 1
    assert "the game" in log(b, "ie_vp_scored")[-1]["text"]


def test_without_the_switch_the_track_waits_for_the_moderator(bench):
    b = bench
    switch_off(b, "events", "responses")
    b.gv(ie_rules=dict(_gv(b.db, b.gid).get("ie_rules") or {}, vp="warn"))
    was = b.track("uk_vp")
    rec = VDB.score(b.db, game(b), 7, "end", None, "test")
    assert not rec["applied"] and "winners" not in rec and b.track("uk_vp") == was


def test_extreme_militarism_counts_once(bench):
    b = bench
    b.gv(ie_effects={"extreme_militarism": {"by": "germany", "turn": 1}})
    one = VDB.report(b.db, game(b))["powers"]["germany"]["total"]
    b.put("vp_minus1", "pd.germany.events")
    assert VDB.report(b.db, game(b))["powers"]["germany"]["total"] == one


def test_an_automatic_victory_ends_the_game(bench, monkeypatch):
    b = bench
    nudge(b)
    assert not game_end.pending(game(b))
    real = V.auto_victory
    monkeypatch.setattr(V, "auto_victory", lambda s: dict(real(s), austria={"keys": 99, "need": 9, "won": True}))
    nudge(b)
    g = game(b)
    assert (game_end.pending(g) or {}).get("why") == "ie_auto_victory" or g.status == "completed"
    assert log(b, "ie_vp_scored")[-1]["winners"] == ["austria"]
    n = len(log(b, "ie_vp_scored"))
    nudge(b)
    assert len(log(b, "ie_vp_scored")) == n                       # said once


# ── 33.6, IE-012: the Jihad markers ──────────────────────────────────────────

def caucasus(b, jihad=1, ottomans="erzurum"):
    from tests.test_ie_land_battle import ARMY, _ms
    from tests.test_ie_responses import field, land
    field(b, _ms(ARMY("russia_army_1", "georgia"), ARMY("russia_army_2", "georgia"), ARMY("ottoman_army_1", ottomans),
                 extra=[{"kind": "piece", "type": "ottoman_jihad", "space": "pd.ottoman.events"}] * jihad))
    b.turn_of("russia")
    land(b, "russia", "", att="georgia", dfn=ottomans)
    land(b, "russia", "/declare", support={}, extra=0)
    return land(b, "ottoman", "/declare", support={}, extra=0)


def jihads(b):
    return len([m for m in b.ms if m["type"] == "ottoman_jihad"])


def test_a_jihad_marker_answers_a_battle(bench):
    from tests.test_ie_responses import ask, awaited, respond
    v = caucasus(bench, 2)
    assert v["step"] == "cards" and awaited(bench)[0]["left"] == ["ottoman"]
    a = ask(bench, "ottoman")
    assert [c["nid"] for c in a["cards"]] == ["jihad"] and ask(bench, "russia") is None
    bench.act("ottoman", "respond", window=a["id"], card=a["cards"][0]["iid"], option="play")
    gv = _gv(bench.db, bench.gid)
    st = gv.get("ie_last_battle") or gv["ie_battle"]
    assert ["Jihad", -1] in [list(x) for x in st["modifiers"]["att"]] and jihads(bench) == 1       # one a battle
    assert not awaited(bench)


def test_no_jihad_without_a_marker_nor_without_the_switch(bench):
    from tests.test_ie_responses import awaited
    caucasus(bench, 0)
    assert not awaited(bench)


def test_a_war_over_takes_the_jihad_markers(bench):
    from app.castle.games.ie import jihad as J
    bench.put("ottoman_jihad", "pd.ottoman.events")
    switch_off(bench, "events")
    war = {"attacker": "russia", "defender": "minor", "primary": {"attacker": "russia", "defender": "ottoman"},
           "sides": {"attacker": ["russia"], "defender": ["ottoman"]}}
    J.war_over(bench.db, game(bench), war, None, "test")
    assert jihads(bench) == 1
    bench.gv(ie_auto=list(SEQ.AUTO))
    other = {"attacker": "germany", "defender": "france", "sides": {"attacker": ["germany", "austria"], "defender": ["france"]}}
    J.war_over(bench.db, game(bench), other, None, "test")         # question 146 (31 Dec 2026): a war of others
    assert jihads(bench) == 1
    J.war_over(bench.db, game(bench), war, None, "test")
    bench.db.commit()
    assert jihads(bench) == 0


def test_the_great_war_brings_three_jihad_markers(bench):
    bench.put("ottoman_jihad", "pd.ottoman.events")
    for p in POWERS:
        hold(bench, p, *THREE[p])
    detonate(bench)
    for _ in range(12):
        if _gv(bench.db, bench.gid).get("ie_vp_scored") or not bench.choices():
            break
        c = bench.choices()[0]
        bench.answer(c["default"], who=c["who"])
    assert jihads(bench) == 3


# ── the cards in force (card_rules.py) ───────────────────────────────────────

def ctx(b, p):
    c = EV._ctx(b.db, game(b), p, None, "x")._replace(moderator=False)
    for k in ("ie_move_world", "ie_build_board"):
        b.db.info.pop(k, None)
    return c


def refusals(b, p, kind, **args):
    from app.castle.games.ie import actions as A
    return [x["msg"] for x in A.ACTIONS[kind].why_not(ctx(b, p), args)]


def impulse(b, p):
    """p's impulse, with CP to spend."""
    b.play(p, "IE-020", how="ops")


def test_a_squadron_each_of_the_uk_and_france_goes_to_the_south(bench):
    b = bench
    sq = dict(to="the_south", picks=["uk_sq"])
    b.put("uk_sq", "north_atlantic")
    b.put("uk_sq", "north_atlantic")
    impulse(b, "uk")
    assert any("out of play" in x for x in refusals(b, "uk", "naval_move", **{"from": "north_atlantic"}, **sq))
    EV.set_lasting(b.db, game(b), "civil_war", True)
    b.db.commit()
    b.put("m_csa_control", "the_south")
    assert not refusals(b, "uk", "naval_move", **{"from": "north_atlantic"}, **sq)
    b.act("uk", "naval_move", **{"from": "north_atlantic"}, **sq)
    assert b.at("the_south", "uk_sq")
    assert any("one at most" in x for x in refusals(b, "uk", "naval_move", **{"from": "north_atlantic"}, **sq))
    b.put("france_dipl", "the_south")
    assert not [x for x in refusals(b, "uk", "diplomacy_place", space="the_south") if "CP" not in x]     # one of each
    assert any("IE-032" in x for x in refusals(b, "germany", "diplomacy_place", space="the_south"))
    b.put("uk_dipl", "the_south")
    assert any("IE-032" in x for x in refusals(b, "uk", "minor_alliance", space="the_south"))


def test_the_ally_of_the_confederate_states_for_good(bench):
    from app.castle import ie_tracks as T
    b = bench
    was = T.key_counts(b.ms, "france")["c"]
    b.put("m_csa_control", "the_south")
    b.put("france_dipl", "the_south", 1)
    assert T.key_counts(b.ms, "france")["c"] == was + 1
    assert V.Scene(b.ms).colonial_count("france") == was + 1
    impulse(b, "uk")
    assert any("permanent" in x for x in refusals(b, "uk", "minor_alliance_remove", space="the_south", owner="france"))


def test_every_power_enters_a_space_with_boxers(bench):
    b = bench
    b.board(lambda ms: [m for m in ms if m["space"] not in ("shandong", "manchuria", "beijing")])
    b.put("germany_infl", "shandong", 1)
    b.put("uk_ef", "shanghai")
    from app.castle.games.ie import move as MOVE
    assert MOVE.world(ctx(b, "uk")).enter_problem("shandong")
    b.put("m_boxer_army_1", "shandong", 1)
    assert MOVE.world(ctx(b, "uk")).enter_problem("shandong") is None
    switch_off(b, "events")
    assert MOVE.world(ctx(b, "uk")).enter_problem("shandong")


def asia(b):
    def f(ms):
        ms[:] = [m for m in ms if m["space"] != "central_asia"]
        ms.append({"kind": "piece", "type": "russia_infl", "space": "central_asia", "face": 1})
    b.board(f)
    b.play("russia", "IE-081")
    b.through()
    return next(m["type"] for m in b.at("central_asia") if "army" in m["type"])


def test_russias_army_in_asia_is_outside_the_manpower_and_stays_in_asia(bench):
    from app.castle.games.ie import build as BUILD
    from app.castle.games.ie import card_rules as CR
    b = bench
    t = asia(b)
    n = len(CR.asia_armies(b.ms))
    assert n == 1
    # gone, it is raised again there however full the manpower is
    b.drop(t)
    impulse(b, "russia")
    b.board(lambda ms: [m.update(space="pd.russia.manpower.1") for m in ms if m["type"] == "russia_manpower"] and None)
    assert any("manpower" in x for x in refusals(b, "russia", "recruit", what="army", space="moscow", steps=1))
    assert not refusals(b, "russia", "recruit", what="army", space="central_asia", steps=1)
    b.act("russia", "recruit", what="army", space="central_asia", steps=1)
    assert len(CR.asia_armies(b.ms)) == 1 and BUILD.board_for(ctx(b, "russia")) is not None
    assert not CR.asia_recruit(BUILD.board_for(ctx(b, "russia")), "central_asia")          # one, no more
    # found elsewhere at peace, it goes
    b.board(lambda ms: [m.update(space="moscow") for m in CR.asia_armies(ms)] and None)
    nudge(b)
    assert not CR.asia_armies(b.ms) and any("eliminated" in (x or "") for x in b.lines())


def test_a_deployed_reserve_may_stay_in_asia_after_the_war(bench):
    from app.castle.games.ie import card_rules as CR
    b = bench
    t = asia(b)
    b.board(lambda ms: [m.update(space="pd.russia.reserve") for m in ms if m["type"] == t] and None)
    CR.asia_stays(b.db, game(b), {"peace": {"asia": ["central_asia"]}})
    EV.run(b.db, game(b), None, "test")
    b.db.commit()
    c = b.choices()[0]
    assert c["who"] == "russia" and [o["id"] for o in c["options"]] == ["central_asia", "no"]
    b.answer("central_asia", who="russia")
    assert len(CR.asia_armies(b.ms)) == 1 and not b.waiting()


def test_the_impulsive_ruler_for_its_cp_with_three_cards(bench):
    b = bench
    iid = b.give("uk", "IE-105")
    b.turn_of("uk")
    pl = next(x for x in game(b).players if x.faction == "uk")
    held = b.db.query(cm.CastleGameCardInstance).filter_by(game_id=b.gid, held_by_player_id=pl.id, state="in_hand",
                                                           deck_type="main").filter(cm.CastleGameCardInstance.id != iid).all()
    api = b.api(SEAT["uk"])
    was = b.track("wtt")
    r = api("POST", f"/games/{b.gid}/cards/{iid}/play", params={"faction": "uk"}, json={"play_type": "event"}, ok=None)
    assert r.status_code == 400 and "World Tension" in r.text                    # never at the player's will
    assert len(held) > 2
    r = api("POST", f"/games/{b.gid}/cards/{iid}/play", params={"faction": "uk"}, json={"play_type": "ops"}, ok=None)
    assert r.status_code == 400
    for i in held[2:]:
        i.state, i.held_by_player_id = "in_deck", None
    b.db.commit()
    api("POST", f"/games/{b.gid}/cards/{iid}/play", params={"faction": "uk"}, json={"play_type": "ops"})
    assert b.track("wtt") == was and not b.waiting()
    assert SEQ.cp_left(_gv(b.db, b.gid)["ie_seq"]) == 2


def test_japan_takes_no_diplomacy_before_the_meiji_restoration(bench):
    b = bench
    impulse(b, "uk")
    assert any("Meiji" in x for x in refusals(b, "uk", "diplomacy_place", space="japan"))
    b.put("m_japan_army_1", "japan")
    assert not any("Meiji" in x for x in refusals(b, "uk", "diplomacy_place", space="japan"))


@pytest.mark.parametrize("nid,t", [("IE-055", "suez"), ("IE-090", "france_city_of_light")])
def test_a_marker_off_the_board_comes_back(bench, nid, t):
    b = bench
    b.drop(t)
    b.play("france", nid)
    b.through()
    assert [m.get("face") for m in b.ms if m["type"] == t] == [1]
    assert not any("moderator" in (x or "") for x in b.lines())


def test_what_lasts_is_shown_among_the_effects_in_force(bench):
    from app.castle.games.ie import effects as EFF
    b = bench

    def shown():
        return {x["name"] for x in b.api(SEAT["uk"])("GET", f"/games/{b.gid}/ie/effects").json()["in_force"]}
    assert not shown() & {"American Civil War", "Suez Canal", "Jihad"}
    EV.set_lasting(b.db, game(b), "civil_war", True)
    EV.set_lasting(b.db, game(b), "boxers", ["germany"])
    b.db.commit()
    b.board(lambda ms: [m.update(face=1) for m in ms if m["type"] == "suez"] and None)
    assert {"American Civil War", "The Boxer Rebellion", "Suez Canal"} <= shown()
    assert all(e["applied"] for e in EFF.EFFECTS)              # no reminder is left to the table
    switch_off(b, "events")
    assert not shown()

"""Cards of IE that need a board of their own: what each one prints, and what it refuses."""
import pytest

from app.castle import models as cm
from app.castle.games.ie import events as EV
from tests.test_ie_enforce_defaults import SEAT, _gv
from tests.test_ie_events import Bench


@pytest.fixture
def bench(new_game, admin_api, player_api, db, monkeypatch):
    b = Bench(new_game, admin_api, player_api, db, monkeypatch)
    while b.choices():                       # Metternich's Legacy, turn 1
        b.answer(b.choices()[0]["default"])
    return b


def owner(b, s):
    return b.ctl().owner(s)


def take(b, p, *spaces):
    for s in spaces:
        def f(ms, s=s):
            g = b_group(ms)
            ms[:] = [m for m in ms if not (m["space"] == s and g(m) in ("minor_control", "imp", "influence", "army", "ef", "fort", "diplomacy"))]
            ms.append({"kind": "piece", "type": f"{p}_infl", "space": s, "face": 1})
        b.board(f)


def b_group(ms):
    from app.castle.games.ie import control as C
    return C.real().group


def refused(b, p, nid):
    r = b.play(p, nid, ok=False)
    assert r.status_code == 400 and "see the card" in r.text, r.text


def cp_left(b):
    from app.castle.games.ie import sequence as SEQ
    return SEQ.cp_left(_gv(b.db, b.gid)["ie_seq"])


def test_a_mandatory_event_is_never_refused_by_what_it_prints(bench):
    assert bench.play("uk", "IE-032").status_code == 200


def test_diplomatic_incident_takes_an_ally_marker_away(bench):
    bench.drop("austria_dipl")
    bench.put("austria_dipl", "bavaria", 1)
    bench.play("france", "IE-020")
    bench.through("austria_dipl@bavaria")            # one ally marker of Austria's, or the other powers' too
    assert not bench.at("bavaria", "austria_dipl") and not bench.waiting()


def test_graveyard_of_empires(bench):
    if owner(bench, "afghanistan") not in ("uk", "russia"):
        refused(bench, "france", "IE-031")
    take(bench, "uk", "afghanistan")
    bench.put("uk_ef", "afghanistan")
    bench.play("france", "IE-031")
    bench.through()
    assert not bench.at("afghanistan", "uk_infl") and not bench.at("afghanistan", "uk_ef")
    assert [m.get("face") for m in bench.at("afghanistan", "boers")] == [1]
    assert any(m["type"] == "card_minus1" and m["space"].startswith("pd.uk") for m in bench.ms)


def test_decline_of_the_qing_takes_a_qing_space_and_then_a_players(bench):
    bench.play("france", "IE-034")
    s = bench.choices()[0]["options"][0]["id"]
    bench.through(s)
    assert owner(bench, s) == "france"


def test_rebellions_in_china_gives_a_space_to_another_player(bench):
    bench.play("uk", "IE-036")
    s = bench.choices()[0]["options"][0]["id"]
    bench.answer(s, who="uk")
    bench.answer("france", who="uk")
    c = bench.choices()[0]
    assert c["who"] == "france" and s not in [o["id"] for o in c["options"]]
    t = c["options"][0]["id"]
    bench.answer(t, who="france")
    assert (owner(bench, s), owner(bench, t)) == ("uk", "france") and not bench.waiting()


def test_the_great_game_places_a_force_and_rolls_at_once(bench):
    bench.play("uk", "IE-037")
    c = bench.choices()[0]
    assert {o["id"] for o in c["options"]} <= {"kuwait", "balochistan", "central_asia", "afghanistan"}
    s = c["options"][0]["id"]
    bench.through(s)
    assert bench.at(s, "uk_infl") and any("acif" in (x or "") for x in bench.lines()), bench.lines()


def test_south_german_confederation(bench):
    was = [dict(m) for m in bench.at("bavaria", "austria_dipl")]
    assert was and was[0].get("face")                   # the set-up's alliance
    bench.drop("austria_dipl", "bavaria")
    refused(bench, "austria", "IE-049")
    bench.put("austria_dipl", "bavaria", 1)
    bench.play("austria", "IE-049")
    bench.through()
    ctl = bench.ctl()
    assert ctl.owner("bavaria") == "austria" and ctl.is_home("austria", "bavaria")
    assert not [m for m in bench.ms if m["type"] == "m_bavaria_army"]


def test_indian_ocean_arms_trade_as_an_event(bench):
    bench.put("m_generic_army_1", "algeria", 1, rebel=1)
    bench.put("woi", "algeria")
    bench.play("ottoman", "IE-065")
    if bench.choices():
        bench.through("m_generic_army_1@algeria")
        assert not [m for m in bench.at("algeria", "m_generic_army_1") if m.get("face")]
    assert not bench.waiting()


def test_papal_influence(bench):
    bench.board(lambda ms: [m for m in ms if not (m["type"].endswith("_dipl") and m["space"] in ("rome", "naples", "sardinia", "tuscany"))])
    bench.put("france_dipl", "rome", 1)
    bench.play("austria", "IE-070")
    bench.through()
    assert not bench.at("rome", "france_dipl") and [m.get("face") for m in bench.at("rome", "austria_dipl")] == [1]


def test_loose_grip_takes_libya_or_tunisia(bench):
    before = {s: owner(bench, s) for s in ("tripoli", "benghazi", "tunisia")}
    assert before["tripoli"] == before["benghazi"] == "ottoman", before
    bench.play("france", "IE-079")
    bench.through("libya")
    assert owner(bench, "tripoli") == owner(bench, "benghazi") == "france"
    if before["tunisia"] != "ottoman":
        refused(bench, "uk", "IE-079")


def test_conquest_of_central_asia(bench):
    refused(bench, "uk", "IE-081")
    take(bench, "russia", "central_asia")
    bench.play("russia", "IE-081")
    bench.through()
    ctl = bench.ctl()
    assert ctl.is_home("russia", "central_asia")
    assert [m for m in bench.at("central_asia") if "army" in m["type"]]


def test_our_place_in_the_sun_gives_five_cp_for_its_own_actions_only(bench):
    bench.play("uk", "IE-088")
    assert cp_left(bench) == 5
    r = bench.act("uk", "influence", ok=None, space="egypt")
    assert r.status_code != 200, r.text


def test_diplomatic_recognition(bench):
    bench.put("m_generic_army_1", "algeria", 0, rebel=1)
    bench.put("woi", "algeria")
    bench.play("ottoman", "IE-097")
    bench.through("algeria")
    assert [m.get("face") for m in bench.at("algeria", "woi")] == [1]
    r = bench.play("uk", "IE-097", ok=None)
    assert r.status_code == 200, r.text
    bench.through("algeria")
    assert owner(bench, "algeria") not in ("france",), (bench.lines(), bench.at("algeria"))


def test_moroccan_crisis_card_against_card(bench):
    refused(bench, "germany", "IE-102")
    take(bench, "france", "morocco")
    for p, nid in (("germany", "IE-088"), ("france", "IE-020"), ("uk", "IE-034")):
        bench.give(p, nid)
    was = int(bench.track("wtt"))
    bench.play("germany", "IE-102")
    iid = {c["who"]: next(x["id"] for x in bench.menu(c["who"])["event_cards"][c["id"]]
                          if x["nid"] == {"germany": "IE-088", "france": "IE-020"}[c["who"]]) for c in bench.choices()}
    assert set(iid) == {"germany", "france"}
    bench.answer("card", who="germany", card=iid["germany"])
    assert not any("IE-088" in (x or "") or "Place in the Sun" in (x or "") for x in bench.lines())      # face down
    bench.answer("card", who="france", card=iid["france"])
    bench.dice[:] = [5, 1]
    bench.answer("no", who="uk")
    bench.through()
    assert owner(bench, "morocco") == "germany" and int(bench.track("wtt")) == was + 1, bench.lines()


def test_a_card_no_power_may_play_in_morocco(bench):
    take(bench, "france", "morocco")
    mandatory = bench.give("germany", "IE-032")
    bench.play("germany", "IE-102")
    c = next(c for c in bench.choices() if c["who"] == "germany")
    assert mandatory not in [x["id"] for x in bench.menu("germany")["event_cards"].get(c["id"]) or []]
    r = bench.answer("card", who="germany", card=mandatory, ok=False)
    assert r.status_code == 400
    # and nobody sees the other's cards
    f = next(c for c in bench.choices() if c["who"] == "france")
    assert f["id"] not in (bench.menu("germany")["event_cards"] or {})


def test_bosnian_crisis(bench):
    r = bench.play("austria", "IE-103", ok=None)
    if r.status_code != 200:                # the Ottomans hold the Balkans at the set-up
        assert "Balkans" in r.text
        for s in ("macedonia", "bulgaria", "bosnia", "albania", "romania"):
            if owner(bench, s) == "ottoman":
                take(bench, "russia", s)
        bench.play("austria", "IE-103")
    bench.through()
    ctl = bench.ctl()
    assert ctl.owner("bosnia") == "austria" and ctl.is_home("austria", "bosnia")


def test_high_seas_fleet_waits_for_dreadnought(bench):
    refused(bench, "germany", "IE-108")


def test_chinese_intervention_until_the_end_of_the_turn(bench):
    take(bench, "france", "guangzhou")
    bench.play("uk", "IE-026")
    bench.through("guangzhou")
    army = [m for m in bench.at("guangzhou") if "army" in m["type"]]
    assert len(army) == 1 and army[0]["face"] == 1
    EV.end_phase_begins(bench.db, bench.db.get(cm.CastleGame, bench.gid), None, "test")
    bench.db.commit()
    c = bench.choices()[0]
    assert c["who"] == "france"                 # 1 stability or a -1 card marker
    bench.through()
    assert owner(bench, "guangzhou") == "qing" and not [m for m in bench.at("guangzhou") if "army" in m["type"]]
    assert not EV.lasting(bench.db.get(cm.CastleGame, bench.gid)).get("qing")


@pytest.mark.parametrize("die,free", [(6, True), (1, False)])
def test_american_civil_war_is_rolled_at_the_end_phase(bench, die, free):
    bench.play("france", "IE-032")
    bench.through()
    assert owner(bench, "the_south") == "csa" or bench.at("the_south", "m_csa_control")
    bench.put("uk_dipl", "the_south")
    bench.dice[:] = [die]
    EV.end_phase_begins(bench.db, bench.db.get(cm.CastleGame, bench.gid), None, "test")
    bench.db.commit()
    bench.through()
    assert bool(bench.at("the_south", "m_csa_control")) is free, bench.lines()
    if free:
        assert [m.get("face") for m in bench.at("the_south", "uk_dipl")] == [1]
        assert any(m["type"] == "card_minus1" and m["space"].startswith("pd.uk") for m in bench.ms)


def test_the_boxers_keep_the_card_markers(bench):
    take(bench, "germany", "shandong")
    bench.play("uk", "IE-094")
    bench.through()
    assert bench.at("shandong", "m_boxer_army_1")
    minus = [m for m in bench.ms if m["type"] == "card_minus1" and m["space"].startswith("pd.germany")]
    assert minus
    bench.board(lambda ms: [m for m in ms if m["type"] != "card_minus1"])            # 10.3, the deal
    game = bench.db.get(cm.CastleGame, bench.gid)
    EV.after_deal(bench.db, game, None, "test")
    bench.db.commit()
    assert [m for m in bench.ms if m["type"] == "card_minus1" and m["space"].startswith("pd.germany")]
    bench.board(lambda ms: [m for m in ms if not m["type"].startswith("m_boxer")])
    bench.db.expire_all()
    EV.nudge(bench.db, bench.db.get(cm.CastleGame, bench.gid), None, "test")
    bench.db.commit()
    assert not [m for m in bench.ms if m["type"] == "card_minus1" and m["space"].startswith("pd.germany")]


# ── the Home Cards that declare a war ────────────────────────────────────────

def war(b):
    return (_gv(b.db, b.gid)["ie_seq"]).get("war") or {}


def lines(b):
    return " ".join(str((r.action_data or {}).get("text")) for r in b.db.query(cm.CastleActionLog).filter_by(game_id=b.gid).order_by(cm.CastleActionLog.id))


def test_bismarck_declares_on_two_powers_and_keeps_the_others_out(bench):
    bench.play("germany", "IE-001")
    assert not bench.waiting()
    bad = bench.act("germany", "war_declare", ok=None, defender="austria", aim="conquest", targets=["bohemia"])
    assert bad.status_code == 400 and "unification" in bad.text
    ts = bench.api(SEAT["germany"])(
        "GET", f"/games/{bench.gid}/ie/war/declare-targets", params={"faction": "germany", "defender": "saxony", "aim": "unification"}).json()
    ids = [o["args"]["targets"][0] for o in ts["targets"] if o["ok"]]
    owners = {owner(bench, s): s for s in ids}
    assert "saxony" in owners and len(owners) > 1, (ids, owners)
    two = [owners["saxony"], next(s for o, s in owners.items() if o != "saxony")]
    r = bench.act("germany", "war_declare", defender="saxony", aim="unification", targets=two, forbid=True)
    assert r.status_code == 200
    w = war(bench)
    assert w["no_join"] and w["second"] == owner(bench, two[1])
    assert w["cards"]["germany"]["cp"] == 3


def test_russo_turkish_wars_only_on_the_ottomans_with_no_tension(bench):
    was, stab = bench.track("wtt"), bench.track("russia_stability")
    bench.play("russia", "IE-009")
    bench.through()
    r = bench.act("russia", "war_declare", ok=None, defender="austria", aim="conquest", targets=["galicia"])
    assert r.status_code == 400 and "Ottoman" in r.text
    ok = None
    for t in ("trabzon", "erzurum", "armenia", "bulgaria", "macedonia", "syria"):
        if owner(bench, t) == "ottoman":
            ok = bench.act("russia", "war_declare", ok=None, defender="ottoman", aim="conquest", targets=[t])
            if ok.status_code == 200:
                break
    assert ok is not None and ok.status_code == 200, ok and ok.text
    assert (bench.track("wtt"), bench.track("russia_stability")) == (was, stab)
    assert war(bench)["win_stability"] == 1


def test_russo_turkish_wars_liberates_a_people_not_in_rebellion(bench):
    bench.play("russia", "IE-009")
    bench.through()
    t = next(s for s in ("bulgaria", "macedonia", "bosnia", "romania") if owner(bench, s) == "ottoman")
    assert bench.act("russia", "war_declare", defender="ottoman", aim="liberation", targets=[t]).status_code == 200


def test_jihad_is_declared_on_russia_or_on_who_holds_an_ottoman_home(bench):
    bench.play("ottoman", "IE-012")
    bench.through()
    assert len([m for m in bench.ms if m["type"] == "ottoman_jihad" and m["space"].startswith("pd.ottoman")]) == 2
    r = bench.act("ottoman", "war_declare", ok=None, defender="austria", aim="conquest", targets=["galicia"])
    assert r.status_code == 400 and "Jihad" in r.text


def test_aux_armes_two_keys_open_the_war_to_the_neutrals(bench):
    bench.play("france", "IE-006")
    bench.through("war")
    assert not bench.waiting()
    keys = [s for s, sp in bench.ctl().board.spaces.items() if owner(bench, s) == "austria" and sp.get("type") == "key"]
    r = bench.act("france", "war_declare", ok=None, defender="austria", aim="conquest", targets=keys[:2])
    assert r.status_code == 200, r.text
    assert war(bench)["open_join"]
    for _ in range(6):
        cs = bench.choices()
        joins = [c for c in cs if c["kind"] == "war_join"]
        if joins:
            break
        c = cs[0]
        bench.act(c["who"], "end_choice", id=c["id"], picks=c["default"])
    assert joins and all(c["data"].get("free") and c["who"] not in ("france", "austria") for c in joins)


def test_an_italian_war_of_unification_won_rolls_for_the_unification(bench):
    game = bench.db.get(cm.CastleGame, bench.gid)
    bench.put("card_plus1", "event.italy")
    EV.push(bench.db, game, "unification_war", "france", "IE-030", "The Italian war of unification", queue=True)
    bench.db.commit()
    EV.nudge(bench.db, game, None, "test")
    bench.db.commit()
    bench.through()
    assert any(m["type"] == "card_plus1" and m["space"].startswith("pd.france") for m in bench.ms)
    assert not bench.waiting()


def test_ironclads_drawn_after_dreadnought_leaves_the_game(bench):
    bench.gv(ie_effects={"dreadnought": {"turn": 1}})
    iid = bench.give("germany", "IE-061", state="in_deck")
    other = bench.give("germany", "IE-021", state="in_deck")
    game = bench.db.get(cm.CastleGame, bench.gid)
    insts = [bench.db.get(cm.CastleGameCardInstance, i) for i in (iid, other)]
    assert [i.id for i in EV.useless_out(bench.db, game, insts, 1, None, "test")] == [other]
    assert insts[0].state == "removed" and insts[0].held_by_player_id is None


def test_a_tie_of_shifting_alliances_names_whom_the_table_waits_for(bench, monkeypatch):
    """8.6: the tied power chooses in the middle of another's event: it is named, and the event goes on."""
    for k in ("ta", "te"):
        bench.drop(f"uk_mpit_{k}")
        bench.put(f"uk_mpit_{k}", "mpit.uk.2")
    from app.castle import deck_engine, rng
    monkeypatch.setattr(deck_engine, "rng_for", rng.rng_for)          # the bench's dice for the resolution too
    bench.dice += [3] * 40
    bench.play("austria", "IE-015")
    while bench.choices():
        bench.answer(bench.choices()[0]["options"][0]["id"])
    seq = lambda: bench.api(SEAT["austria"])("GET", f"/games/{bench.gid}/ie/seq").json()
    m = seq()
    assert m["tie"]["power"] == "uk" and m["waiting"]["who"] == ["uk"] and "8.6" in m["waiting"]["what"]
    bench.api(SEAT["uk"])("POST", f"/games/{bench.gid}/ie/alliance-choice", params={"faction": "uk"},
                          json={"kind": m["tie"]["ask"][0]})
    bench.dice.clear()
    bench.through()
    assert not bench.waiting() and seq()["tie"] is None

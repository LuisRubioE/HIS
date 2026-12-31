"""IE's Great War events (games/ie/events_gw.py): each card, the bonus action (27.1), the neutrals' cards (27.4) and
the minor allies that wait for a card to join (25.2.1)."""
import copy

import pytest

from app.castle import models as cm
from app.castle.games.ie import control as C
from app.castle.games.ie import end_db as END
from app.castle.games.ie import gw_db as GWDB
from app.castle.games.ie import relations as REL
from app.castle.games.ie import sequence as S
from tests.test_ie_events import CAT, Bench
from tests.test_ie_enforce_defaults import SEAT
from tests.test_ie_gw import _alliances, _answer_all, _gv, _gw

TA, TE = ("germany", "austria"), ("uk", "france", "russia")


def _seat_of(war, t):
    """The power that acts now: itself, or one of the alliance for a bonus impulse (25.7.1)."""
    from app.castle.games.ie import gw_order as ORDER
    return ORDER.takers(war.war, t)[0] if ORDER.is_bonus(t) else t


class War(Bench):
    """A game in the Great War's Maneuver Step, the Ottomans neutral."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        while self.choices():
            self.answer(self.choices()[0]["default"])
        self.board(lambda ms: _alliances(ms))
        self.admin("POST", f"/games/{self.gid}/ie/detonate-war")
        for _ in range(60):
            cs = self.choices()
            if not cs:
                break
            c = cs[0]                                  # 25.5: with no National Goal in the seed's hands, three are drawn
            card = {"card": self.menu(c["who"])["event_cards"][c["id"]][0]["id"]} if c.get("card") else {}
            self.act(c["who"], "end_choice", id=c["id"], picks=c["default"], **card)
        assert self.gw["stage"] == "maneuver", self.gw
        self.empty()
        self.real()
        self.gv(ie_rules=dict(_gv(self.db, self.gid)["ie_rules"], gw="enforce"))

    @property
    def gw(self):
        return _gw(self.db, self.gid)

    @property
    def war(self):
        return _gv(self.db, self.gid)["ie_seq"]["war"]

    def real(self):
        """The Great War deck of the catalogue (the test seed has other names under some of its ids)."""
        for n in [f"IE-{k}" for k in range(301, 311)]:
            card = self.db.query(cm.CastleCard).filter_by(game_type_code="ie", card_natural_id=n).first()
            if card is None:
                card = cm.CastleCard(game_type_code="ie", card_natural_id=n, available_from_turn=99)
                self.db.add(card)
            card.name, card.card_type, card.deck_type = CAT[n]["name"], CAT[n]["type"], "gw"
            card.ops_value, card.mandatory_event, card.faction = 0, False, None
            self.db.flush()
            i = self.db.query(cm.CastleGameCardInstance).filter_by(game_id=self.gid, card_id=card.id).first()
            if i is None:
                i = cm.CastleGameCardInstance(game_id=self.gid, card_id=card.id, turn_entered=1)
                self.db.add(i)
            i.deck_type, i.state, i.held_by_player_id = "gw", "in_deck", None
        self.db.commit()

    def empty(self):
        """The hands hold no Great War card but those a test gives."""
        for i in self.db.query(cm.CastleGameCardInstance).filter_by(game_id=self.gid, deck_type="gw", state="in_hand"):
            i.state, i.held_by_player_id = "in_deck", None
        self.db.commit()

    def refit(self, power, ok=True):
        """A GW action: a reduced army in the capital refitted (27.5.1)."""
        from app.castle.games.ie.control import CAPITAL
        cap = CAPITAL[power]

        def f(ms):
            ctl = C.Control(ms, C.real())
            m = next(m for m in ms if ctl.board.group(m) == "army" and ctl.unit_power(m) == power and m["space"] in ctl.board.spaces)
            m["space"], m["face"] = cap, 1
            return ms
        self.board(f)
        t = next(m["type"] for m in self.at(cap) if m.get("face") == 1)
        return self.act(power, "gw_action", ok=ok, what="refit", unit=f"{t}@{cap}")

    def seq(self, **kw):
        gv = _gv(self.db, self.gid)
        for k, v in kw.items():
            gv["ie_seq"][k].update(v)
        self.gv(ie_seq=gv["ie_seq"])

    def turn(self, p):
        self.seq(war={"turn_of": p, "impulse": None, "passed": []})

    def later(self, n=1):
        """GW turn n (the budgets as they are)."""
        self.gv(war_turn=n)
        self.seq(gw={"war_turn": n}, war={"war_turn": n})

    def hold(self, power, nid):
        i = self.db.query(cm.CastleGameCardInstance).join(cm.CastleCard).filter(
            cm.CastleGameCardInstance.game_id == self.gid, cm.CastleCard.card_natural_id == nid).one()
        i.state = "in_hand"
        i.held_by_player_id = next(x.id for x in self.db.get(cm.CastleGame, self.gid).players if x.faction == power)
        self.db.commit()
        return i.id

    def gwplay(self, power, nid, how="event", ok=True, act=True):
        iid = self.hold(power, nid)
        from tests.test_ie_events import SEAT
        r = self.api(SEAT[power])("POST", f"/games/{self.gid}/cards/{iid}/play", params={"faction": power},
                                  json={"play_type": how}, ok=ok)
        if act and self.war.get("gw_later"):         # 27.2: the event takes place after the impulse's action
            assert not self.choices() and not self.waiting()
            self.refit(power)
        return r

    def rel(self):
        return REL.relations(_gv(self.db, self.gid))


@pytest.fixture
def war(new_game, admin_api, player_api, db, monkeypatch):
    return War(new_game, admin_api, player_api, db, monkeypatch)


def test_a_minor_ally_waits_for_its_card(war):
    # Bavaria is Austria's ally from the set-up: out of the war until Minor Power Entry (25.2.1)
    assert war.gw["stay_out"].get("bavaria") == "austria"
    assert not war.rel().belligerent("bavaria") and "bavaria" not in war.rel().allied_minors("austria")
    war.turn("germany")
    armies = lambda: sum(1 for m in war.ms if m["type"] == "m_bavaria_army")
    was = armies()
    war.gwplay("germany", "IE-301")
    war.answer("enter")
    war.answer("bavaria")
    assert not [c for c in war.choices() if "side" in c["msg"]] or war.choices()[0]["options"][0]["id"] == "ta"
    c = war.choices()
    if not c:                                   # a die below 3
        pytest.fail(str(war.lines()[-3:]))


def test_the_moderator_brings_a_minor_in_by_its_marker(war):
    """Taken off and placed again (32.4), its ally marker is no longer the one of before the war (25.2.1)."""
    assert war.gw["stay_out"].get("bavaria") == "austria"
    ms = [dict(m) for m in war.ms]
    ctl = C.Control(ms, C.real())
    m = next(m for m in ms if m["type"] == "austria_dipl" and int(m.get("face") or 0) == 1 and ctl.controller(m["space"]) == "bavaria")
    save = lambda x: war.admin("PATCH", f"/games/{war.gid}/variables", json={"game_variables": {"ie_markers": x}})
    save([x for x in ms if x is not m])
    save(ms)
    assert "bavaria" not in war.gw["stay_out"]


def test_minor_power_entry_joins_and_waits_an_impulse(war):
    war.dice = [5]
    war.turn("germany")
    war.gwplay("germany", "IE-301")
    war.answer("enter")
    war.answer("bavaria")                       # its pre-war ally is Austria: only the Triple Alliance
    war.answer("germany")                       # the power that controls it
    assert war.rel().relation("germany", "bavaria") == "friend" and war.rel().relation("france", "bavaria") == "enemy"
    assert war.at("bavaria", "germany_dipl") and not war.at("bavaria", "austria_dipl")
    assert war.war["fresh"]["bavaria"]["by"] == "germany"
    r = war.act("germany", "war_march", ok=None, **{"from": "bavaria", "to": "baden", "picks": ["m_bavaria_army"]})
    assert r.status_code == 400
    from app.castle.games.ie import war_moves as WM
    w = copy.deepcopy(war.war)
    for _ in range(12):
        WM.advance(w)
        if w["turn_of"] == "germany" and "bavaria" in w["fresh"]:
            WM.advance(w)
            assert "bavaria" not in w["fresh"]
            break
    else:
        raise AssertionError("Germany's next impulse never came")


def test_a_low_die_and_a_balkan_power_against_its_ally(war):
    from app.castle.games.ie import events as EV
    from app.castle.games.ie import events_gw as X
    v = EV.View(war.db, war.db.get(cm.CastleGame, war.gid))
    assert X.sides_for(v, "bavaria") == ["ta"]
    v.put("germany_dipl", v.named("greece"), 1)
    v.fresh()
    assert X.sides_for(v, "greece") == ["ta", "te"]
    war.dice = [2]
    war.turn("france")
    war.gwplay("france", "IE-301")
    war.answer("enter")
    war.answer("greece")
    war.answer("te")
    assert not war.rel().belligerent("greece") and not war.waiting() and not war.choices()


def test_a_strictly_neutral_minor_cannot_join(war):
    war.turn("france")
    war.gwplay("france", "IE-301")
    war.answer("neutral")
    war.answer("greece")
    assert war.at("greece", "strictly_neutral")
    war.turn("uk")
    war.seq(war={"gw_card": {}})
    war.gwplay("uk", "IE-301")
    war.answer("enter")
    assert "greece" not in [o["id"] for o in war.choices()[0]["options"]]


def test_major_power_entry_not_on_turn_0_and_the_us_joins_at_the_committed_box(war):
    war.turn("france")
    r = war.gwplay("france", "IE-302", ok=None)
    assert r.status_code == 400 and "turn 0" in r.text
    war.later(2)
    war.gwplay("france", "IE-302")
    if any(o["id"] == "usa" for o in (war.choices() or [{"options": []}])[0]["options"]) and len(war.choices()[0]["options"]) > 1:
        war.answer("usa")
    war.answer("te")
    us = next(m for m in war.ms if m["type"] == "usa_alliance")
    assert us["space"] == "alliance.te_aligned" and "usa" not in war.gw["sides"]["te"]
    war.turn("france")
    war.seq(war={"gw_card": {}})
    war.gwplay("france", "IE-302")
    if len(war.choices()) and war.choices()[0]["options"][0]["id"] == "italy":
        war.answer("usa")
    war.answer("te")
    assert "usa" in war.gw["sides"]["te"] and war.war["budget"]["usa"] == 1 and war.war["initiative"][-1] == "usa"
    assert [m["space"] for m in war.ms if m["type"] in ("usa_stability", "usa_manpower")] == ["gw.stability.3", "gw.manpower.3"]
    assert len([m for m in war.at("the_south") if m["type"].startswith("m_usa_army")]) == 3
    assert war.rel().relation("france", "usa") == "friend"
    # 26.3, 15.4.1: whoever takes the US's impulses gets its options and its units on the map, and may at least pass
    from app.castle.games.ie import war_moves as WM
    war.turn("usa")
    a = WM.actor_of(war.war, "usa")
    assert a in TE
    menu = war.api(SEAT[a])("GET", f"/games/{war.gid}/ie/war", params={"faction": a}).json()["options"]
    o = next(o for o in menu if o["kind"] == "war_pass")
    assert o["ok"] and o["args"] == {"for": "usa"} and o["label"].startswith("The US: ")
    here = war.api(SEAT[a])("GET", f"/games/{war.gid}/ie/war/place", params={"faction": a, "place": "the_south"}).json()
    assert here["power"] == here["for"] == "usa" and here["my_turn"] and here["units"]
    other = next(p for p in TE if p != a)
    mine = war.api(SEAT[other])("GET", f"/games/{war.gid}/ie/war", params={"faction": other}).json()["options"]
    assert not [o for o in mine if o["kind"] == "war_pass"]
    war.act(a, "war_pass", **o["args"])
    assert war.war["turn_of"] != "usa"


def test_italy_joins_on_a_four(war):
    from app.castle.games.ie import events_gw as X
    from app.castle.games.ie import events as EV
    war.later(1)
    war.board(lambda ms: [m for m in ms if m["type"] != "italy_unified"] + [
        {"kind": "piece", "type": "italy_unified", "space": "event.italy", "face": 1}])
    v = EV.View(war.db, war.db.get(cm.CastleGame, war.gid))
    if not X.italy_out(v):
        pytest.skip("Italy is not unified on this board")
    war.dice = [4]
    war.turn("germany")
    war.gwplay("germany", "IE-302")
    war.answer("italy")
    war.answer("ta")
    assert "italy" in war.gw["sides"]["ta"] and war.war["budget"]["italy"] == 2


def test_submarines(war):
    was = war.war["budget"]["uk"]
    war.dice = [4]
    war.turn("germany")
    war.gwplay("germany", "IE-307")
    war.answer("uk")
    war.answer("2")                             # 4 + 2 = 6: 2 CP, and the US towards the UK's side
    assert war.war["budget"]["uk"] == max(1, was - 2)
    assert next(m for m in war.ms if m["type"] == "usa_alliance")["space"] == "alliance.te_aligned"
    assert f"gw.war_budget.{war.war['budget']['uk']}" == next(m for m in war.ms if m["type"] == "uk_wb")["space"]


def test_submarines_not_on_a_blockaded_power(war):
    war.seq(gw={"blockaded": ["uk"]})
    war.turn("germany")
    war.gwplay("germany", "IE-307")
    assert "uk" not in [o["id"] for o in war.choices()[0]["options"]]


def test_political_pressure(war):
    war.board(lambda ms: [m for m in ms if not (m["space"] in ("alsace_lorraine", "burgundy", "champagne") and "army" in m["type"])])
    war.put("germany_army_1", "alsace_lorraine") if not war.at("alsace_lorraine", "germany_army_1") else None
    from app.castle.games.ie import events as EV
    from app.castle.games.ie import events_gw as X
    v = EV.View(war.db, war.db.get(cm.CastleGame, war.gid))
    ps = [p for p in X.at_war(v) if X.faces_an_army(v, p) and war.war["budget"].get(p, 0) >= 2]
    war.turn("france")
    war.gwplay("france", "IE-308")
    if not ps:
        assert "No effect" in war.lines()[-1]
        return
    if war.choices():
        war.answer(ps[0])
    p = war.war["pressure"][0]["p"]
    due = X.pressure_due(war.db, war.db.get(cm.CastleGame, war.gid), copy.deepcopy(war.war))
    war.db.rollback()
    assert due and "Political Pressure" in due[0]
    w = copy.deepcopy(war.war)
    X.attacked(w, p)
    assert not X.pressure_due(war.db, war.db.get(cm.CastleGame, war.gid), w)


def test_exhaustion_gives_a_cp_and_a_second_action(war):
    war.turn("france")
    b = war.war["budget"]["france"]
    war.gwplay("france", "IE-310")              # GW turn 0: the CP, no event
    assert war.war["budget"]["france"] == b + 1 and "GW turn 0" in war.lines()[-1]
    assert war.track("france_wb") == str(b + 1)                 # the counter on the display with it
    v = war.api("p1")("GET", f"/games/{war.gid}/ie/gw/panel", params={"faction": "germany"}).json()
    assert v["second"] == "france"
    war.refit("france")
    assert war.war["turn_of"] == "france"
    war.refit("france")
    assert war.war["turn_of"] != "france" and war.war["budget"]["france"] == b - 1


def test_exhaustion_from_the_end_of_the_impulse(war):
    war.later(1)
    war.turn("france")
    war.gwplay("france", "IE-310")
    war.answer("defeats")
    bst = {"result": {"decisive": True, "victor": "att"}, "attacker": "germany", "main_defender": "russia", "strength": {"def": 3}}
    g = lambda: war.db.get(cm.CastleGame, war.gid)
    was = int(war.track("russia_stability"))
    war.seq(war={"impulse_no": int(war.war.get("impulse_no") or 0) + 1})
    GWDB.battle_stability(war.db, g(), bst)
    war.db.commit()
    assert int(war.track("russia_stability")) == max(0, was - 2)


def test_exhaustion_for_a_vp(war):
    war.later(1)
    for p in TA + TE:
        war.board(lambda ms, p=p: next(m for m in ms if m["type"] == f"{p}_vp").update(space="vp.4"))
    war.turn("france")
    war.gwplay("france", "IE-310")
    war.answer("vp")
    assert {war.track(f"{p}_vp") for p in TA + TE} == {"3"} and war.track("ottoman_vp") != "3"


def test_a_bonus_action_neither_the_same_nor_a_battle(war):
    war.turn("france")
    war.gwplay("france", "IE-307", how="ops")
    war.refit("france")
    assert war.war["turn_of"] == "france"
    r = war.refit("france", ok=None)
    assert r.status_code == 400 and "27.1" in r.text
    war.act("france", "war_pass")               # the bonus let go: its CP goes, and it is no pass
    assert war.war["turn_of"] != "france" and "france" not in war.war["passed"]


def test_capable_commander_turns_a_card_up(war):
    from app.castle.games.ie import gw_left as LEFT
    st = _gv(war.db, war.gid)["ie_seq"]
    g = war.db.get(cm.CastleGame, war.gid)
    gw = copy.deepcopy(st["gw"])
    LEFT.place(war.db, g, gw, "IE-303", "russia")
    GWDB._save(war.db, g, gw)
    war.db.commit()
    war.turn("france")
    war.gwplay("france", "IE-305")
    assert war.gw["combat"]["IE-303"]["face_up"]
    i = war.db.query(cm.CastleGameCardInstance).join(cm.CastleCard).filter(
        cm.CastleGameCardInstance.game_id == war.gid, cm.CastleCard.card_natural_id == "IE-303").one()
    assert i.state == "in_hand"


def test_nothing_else_while_an_event_waits(war):
    war.turn("germany")
    war.gwplay("germany", "IE-307")
    r = war.refit("germany", ok=None)
    assert r.status_code == 400 and "Submarines" in r.text
    w = war.api("p1")("GET", f"/games/{war.gid}/ie/seq").json()["waiting"]
    assert w["who"] == ["germany"] and "Submarines" in w["what"]


def test_the_neutral_plays_its_card_after_the_others(war):
    war.later(1)
    war.hold("ottoman", "IE-307")
    war.seq(war={"budget": {p: 1 for p in war.war["budget"]}})
    for _ in range(12):
        t = war.war["turn_of"] if _gv(war.db, war.gid)["ie_seq"].get("war") else None
        if not t or war.choices():
            break
        war.act(_seat_of(war, t), "war_pass")
    c = war.choices()[0]
    assert (c["who"], c["kind"]) == ("ottoman", "gw_card") and "Submarines" not in str(c)
    war.dice = [1]
    war.act("ottoman", "end_choice", id=c["id"], picks=["play"])
    assert war.choices()[0]["kind"].startswith("ev_") and war.gw["stage"] == "maneuver"
    war.answer("germany" if any(o["id"] == "germany" for o in war.choices()[0]["options"]) else war.choices()[0]["options"][0]["id"])
    war.answer("0")
    assert war.gw["stage"] == "winter" or war.gw["war_turn"] == 2


def test_a_neutrals_combat_card_stays(war):
    war.later(1)
    war.hold("ottoman", "IE-303")
    war.seq(war={"budget": {p: 1 for p in war.war["budget"]}})
    for _ in range(12):
        t = (_gv(war.db, war.gid)["ie_seq"].get("war") or {}).get("turn_of")
        if not t or war.choices():
            break
        war.act(_seat_of(war, t), "war_pass")
    c = war.choices()[0]
    r = war.act("ottoman", "end_choice", ok=None, id=c["id"], picks=["play"])
    assert r.status_code == 400 and "keep it" in r.text
    war.act("ottoman", "end_choice", id=c["id"], picks=["keep"])
    assert war.gw["stage"] != "maneuver" or war.gw["war_turn"] == 2


def test_without_the_events_switch_the_table_does_it(war):
    gv = _gv(war.db, war.gid)
    war.gv(ie_auto=[x for x in gv["ie_auto"] if x != "events"])
    war.turn("germany")
    war.gwplay("germany", "IE-307")
    assert not war.choices() and not war.waiting()


def test_the_event_comes_after_the_action(war):
    """27.2: "For the card's event, which will occur after the player conducts their action"."""
    war.turn("germany")
    war.gwplay("germany", "IE-307", act=False)
    assert war.war["gw_later"][0]["nid"] == "IE-307" and war.war["turn_of"] == "germany"
    v = war.api("p1")("GET", f"/games/{war.gid}/ie/gw/panel", params={"faction": "germany"}).json()
    assert v["later"] == [{"who": "germany", "name": "Submarines"}]
    war.refit("germany")
    assert war.choices()[0]["who"] == "germany" and not war.war["gw_later"]

"""TM, second audit (26 Dec 2026), part E: response cards and their windows, what stays hidden,
who may use which route. Each case is one finding (its number in the name or the comment)."""
import copy

import pytest

from app.castle import deck_engine as de
from app.castle import models as cm
from app.castle.games.tm import diplomacy as DIP
from app.castle.games.tm import engagement as E
from app.castle.games.tm import impulses as I
from tests.conftest import FACTIONS, tm_headlines_over
from tests.test_rules_tm_engagement import D
from tests.test_tm_impulse_flow import _api, _game, _hand
from tests.test_tm_play_b import _fresh, _set, give     # noqa: F401 (a fixture)


def _u(ctype, space, n=1, face=None, **kw):
    m = {"kind": "unit", "space": space, "ctype": ctype, "v": 1, **kw}
    return [dict(m, face=face) if face else dict(m) for _ in range(n)]


def _map(db, game, add=(), clear=False, turn=None, war=(), current=None, cp=None, card="C", **gv):
    """The starting map (clear: with no units, leaders nor Naos), the Action Phase and an impulse."""
    if turn:
        game.current_turn = turn
        st = db.query(cm.CastleGameState).filter_by(game_id=game.id).first()
        if st is not None:
            st.current_turn = turn
    ms = [m for m in copy.deepcopy(D["initial"]) if not clear or m.get("kind") not in ("unit", "leader", "nao", "status")]
    ids = {x["id"] for x in add if x.get("id")}
    ms = [m for m in ms if m.get("id") not in ids or m.get("kind") not in ("leader", "nao")] + [dict(x) for x in add]
    state = {"tm_board": True, "tm_markers": ms, **gv}
    if current:
        st = I.fresh(game.current_turn or 1, set())
        st["current"] = current
        if cp is not None:
            st, _ = I.note(st, game.current_turn or 1, current, "ops", set(), card=card, cp=cp)
        state["tm_impulse"] = st
    _set(db, game, **state)
    for a, b in war:
        new = copy.deepcopy(dict(game.game_variables))
        DIP._set_relation(new, a, b, "war")
        game.game_variables = new
        db.commit()
    tm_headlines_over(db, game.id, game.current_turn)


def _post(player_api, f, gid, path, json=None, ok=True, **params):
    return _api(player_api, f)("POST", f"/games/{gid}{path}", params={"faction": f, **params}, json=json, ok=ok)


def _move(player_api, f, gid, frm, to, picks, ok=True):
    return _post(player_api, f, gid, "/tm/move", {"from": frm, "to": to, "picks": picks}, ok=ok)


def _rows(db, gid, kind):
    return [r.action_data for r in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type=kind).order_by(cm.CastleActionLog.id)]


# ── SEC-3, EV2-18: a box of the map is no way between two spaces (13.1, 16.1) ──

BOXES = ("djerba", "overseas_voyages", "ottoman_venetian_war", "turn.5", "turn_track", "set_aside", "nowhere")


@pytest.mark.parametrize("box", BOXES)
def test_sec3_no_move_enters_or_leaves_a_box(new_game, player_api, admin_api, db, box):
    game, ps = _game(new_game, db)
    _map(db, game, _u("north_africa.inf.1", box, face="R") + _u("north_africa.ns", box, face="S"), turn=5, current="muslim", cp=1)
    pick = [{"cls": "north_africa|inf|R", "n": 1}]
    for frm, to, p in (("agadir", box, pick), (box, "granada", pick), (box, "algiers", [{"cls": "north_africa|ns|S", "n": 1}])):
        r = _move(player_api, "muslim", game.id, frm, to, p, ok=False)
        assert r.status_code == 400 and ("not by a player" in r.text or "The server sets" in r.text), (frm, to, r.text)
    # a leader neither
    lid = next(m["id"] for m in game.game_variables["tm_markers"] if m.get("kind") == "leader"
               and D["leaders"][m["id"]].get("power") == "north_africa")
    at = next(m["space"] for m in game.game_variables["tm_markers"] if m.get("id") == lid)
    assert _move(player_api, "muslim", game.id, at, box, [{"item": {"kind": "leader", "id": lid}}], ok=False).status_code == 400
    # the moderator corrects the map as he likes
    if box != "turn.5" and box != "nowhere":
        r = admin_api("POST", f"/games/{game.id}/tm/move", params={"faction": "muslim"}, json={"from": box, "to": "granada", "picks": pick})
        assert r.status_code == 200


def test_ev2_18_an_ocean_zone_that_does_not_exist_takes_no_nao(new_game, player_api, db):
    game, ps = _game(new_game, db)
    nid = next(n["id"] for n in E.mv.raw()["naos"] if n.get("power") == "spain")
    _map(db, game, [{"kind": "nao", "id": nid, "space": "ocean_1"}], turn=5, current="spain", cp=3)
    for frm, to in (("ocean_1", "ocean_x"), ("ocean_x", "ocean_8")):
        r = _move(player_api, "spain", game.id, frm, to, [{"item": {"kind": "nao", "id": nid}}], ok=False)
        assert r.status_code == 400, r.text


def test_sec3_the_castilian_militia_of_brittany_goes_home_from_the_card(new_game, player_api, db):
    game, ps = _game(new_game, db)
    _map(db, game, _u("castile.inf.1", "war_brittany", 2, "M"), turn=3, current="spain", cp=3)
    pick = [{"cls": "castile|inf|M", "n": 1}]
    r = _move(player_api, "spain", game.id, "war_brittany", "paris", pick, ok=False)
    assert r.status_code == 400 and "home key" in r.text, r.text
    home = E.board(game.game_variables, 3).home_keys("castile")[0]
    assert _move(player_api, "spain", game.id, "war_brittany", home, pick).status_code == 200


# ── SEC-2: a Home card submitted as a Headline is secret until the reveal ──

def test_sec2_the_power_boards_do_not_tell_a_submitted_home_card(new_game, player_api, db):
    gid = new_game("tm")["id"]
    game = db.get(cm.CastleGame, gid)
    ps = {p.faction: p for p in game.players}
    home = next(i for i in _hand(db, game, ps["spain"]) if de._is_home(i.card))
    home.state = "headlines_committed"
    hp = cm.CastleHeadlinesPhase(game_id=gid, turn_number=1, status="pending", current_rank=0, extra_state={})
    db.add(hp)
    db.commit()

    def state(who):
        return next(c["state"] for c in player_api(who)("GET", f"/games/{gid}/home-cards").json()
                    if c["card_natural_id"] == home.card.card_natural_id)
    assert state("p4") == "in_hand" and state("p7") == "in_hand"          # France; an observer
    hp.status = "revealed"
    db.commit()
    assert state("p4") == "headlines_committed"


# ── SEC-1: the number of a hidden card is not told ──

def test_sec1_a_face_down_resource_has_no_number(new_game, player_api, admin_api, db):
    gid = new_game("tm")["id"]
    game = db.get(cm.CastleGame, gid)
    inst = db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, state="in_deck", deck_type="main").first()
    inst.state = "on_colony"
    gv = copy.deepcopy(dict(game.game_variables))
    gv["colonies"]["fez"] = dict(gv["colonies"]["fez"], owner="muslim", resource_id=inst.id)
    game.game_variables = gv
    de._log(db, gid, 1, None, "t", "colony_refill", {"colony": "fez", "faction": "muslim", "card_name": inst.card.name, "auto": True},
            card_instance_id=inst.id)
    de._log(db, gid, 1, None, "t", "colony_take_to_loot", {"colony": "fez", "faction": "muslim"}, card_instance_id=inst.id)
    de._log(db, gid, 1, None, "t", "play_event", {"faction": "muslim", "card_name": inst.card.name}, card_instance_id=inst.id)
    db.commit()
    for who in ("p1", "p3", "p7"):                            # its owner has it from /tm/colonies
        col = player_api(who)("GET", f"/games/{gid}").json()["game_variables"]["colonies"]["fez"]
        assert col["resource_id"] is True
        by = {}
        for e in player_api(who)("GET", f"/games/{gid}/log").json():
            by[e["action_type"]] = e["card_instance_id"]
        assert by["colony_refill"] == (inst.id if who == "p1" else None)
        assert by["colony_take_to_loot"] is None and by["play_event"] == inst.id      # named: public
    mod = admin_api("GET", f"/games/{gid}").json()["game_variables"]["colonies"]
    assert mod["fez"]["resource_id"] == inst.id
    # a page that sends back what it read changes nothing
    seen = player_api("p1")("GET", f"/games/{gid}").json()["game_variables"]["colonies"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"colonies": seen}, "base": {"colonies": seen}})
    db.expire_all()
    assert db.get(cm.CastleGame, gid).game_variables["colonies"]["fez"]["resource_id"] == inst.id


def test_sec1_an_open_event_shows_the_cards_taken_only_to_who_chooses(new_game, player_api, admin_api, db):
    gid = new_game("tm")["id"]
    game = db.get(cm.CastleGame, gid)
    _set(db, game, tm_event={"nid": "TM-123", "player": "france", "turn": 1, "data": {"ids": [7, 9]}, "form": {
        "title": "Jews Expelled", "text": "", "fields": [{"key": "keep", "label": "Keep", "min": 1, "max": 1, "options": [],
                                                           "hand": {"of": "france", "exclude": [], "only": [7, 9]}}]}})
    get = lambda api: api("GET", f"/games/{gid}").json()["game_variables"]["tm_event"]
    for api in (player_api("p4"), admin_api):
        assert get(api)["form"]["fields"][0]["hand"]["only"] == [7, 9]
    other = get(player_api("p2"))
    assert "data" not in other and other["form"]["fields"][0]["hand"] == {"of": "france", "exclude": []}


# ── SEC-4, SEC-6, SEC-7, SEC-12: what only the moderator does by hand, and a game that is over ──

def test_sec4_6_7_the_corrections_by_hand_are_the_moderators(new_game, player_api, admin_api, db):
    gid = new_game("tm")["id"]
    game = db.get(cm.CastleGame, gid)
    _map(db, game, turn=5)
    for path, body in (("/tm/minors/resolve", {"minor": "genoa", "mode": "all"}), ("/tm/boabdil", {"decision": "no"}),
                       ("/actions", {"action_type": "play_event", "action_data": {"card_natural_id": "TM-029"}})):
        r = _post(player_api, "france", gid, path, body, ok=False)
        assert r.status_code == 403 and "moderator" in r.text, (path, r.text)
    db.expire_all()
    assert not _rows(db, gid, "play_event") and "boabdil_last_decided_turn" not in db.get(cm.CastleGame, gid).game_variables
    # the moderator's yes does crown him
    gv = copy.deepcopy(dict(game.game_variables))
    gv["tm_minors"] = gv.get("tm_minors") or {}
    game.game_variables = gv
    db.commit()
    admin_api("POST", f"/games/{gid}/tm/boabdil", json={"decision": "yes"})
    db.expire_all()
    assert de._current_ruler_key(db.get(cm.CastleGame, gid), "muslim") == "boabdil"


def test_sec12_a_game_that_is_over_changes_no_more(new_game, player_api, db):
    gid = new_game("tm")["id"]
    game = db.get(cm.CastleGame, gid)
    ps = {p.faction: p for p in game.players}
    card = _hand(db, game, ps["france"])[0]
    game.status = "completed"
    db.commit()
    for path, body in ((f"/cards/{card.id}/discard-hand", None), ("/tm/apply-forced-events", None)):
        r = _post(player_api, "france", gid, path, body, ok=False)
        assert r.status_code == 409 and "game is over" in r.text, (path, r.text)


# ── SEC-10: the cards given by the Treaty of Barcelona (20.7) ──

def test_sec10_the_cards_given_to_spain_are_named_to_both_only(new_game, player_api, admin_api, db):
    gid = new_game("tm")["id"]
    de._log(db, gid, 2, None, "t", "tm_barcelona", {"mode": "c", "turn": 2, "given": ["Sea Fog", "Genoese Diplomacy"]})
    db.commit()
    line = lambda api: [e["action_data"] for e in api("GET", f"/games/{gid}/log").json() if e["action_type"] == "tm_barcelona"][0]
    for f in ("spain", "france"):
        assert line(_api(player_api, f))["given"] == ["Sea Fog", "Genoese Diplomacy"]
    assert line(admin_api)["given"]
    for api in (_api(player_api, "muslim"), player_api("p7")):
        assert "Sea Fog" not in str(line(api)) and line(api)["given_n"] == 2


# ── SEC-14: a private setting does not show in the sync token nor on the live channel ──

def test_sec14_a_private_setting_leaves_no_trace(new_game, player_api, db, monkeypatch):
    from app.castle import live
    game, ps = _game(new_game, db)
    gid = game.id
    de.tm_impulse_note(db, game, ps["muslim"], "ops", None, "t", cp=2)
    db.commit()
    told = []
    monkeypatch.setattr(live, "publish", lambda g: told.append(g))
    token = lambda: player_api("p7")("GET", f"/games/{gid}/sync-token").json()["token"]
    was = token()
    _post(player_api, "france", gid, "/tm/window-config", {"settings": {"rains": "ask"}})
    _post(player_api, "france", gid, "/tm/battle-orders", {"orders": {"intercept": {"v": "no", "scope": "turn"}}})
    r = _post(player_api, "france", gid, "/end-turn", once=True).json()
    assert r.get("planned") == "once" or "planned" in str(r), r
    assert token() == was and told == []
    _post(player_api, "muslim", gid, "/tm/impulse/done")
    assert token() != was and told


def test_page6_the_live_channel_stays_open_while_the_end_waits(new_game, player_api, db):
    gid = new_game("tm")["id"]
    _set(db, db.get(cm.CastleGame, gid), castle_end_pending={"turn": 1})
    assert player_api("p2")("POST", f"/games/{gid}/live-ticket").json()["ticket"]


# ── the response cards ───────────────────────────────────────────────────────

def _phase(new_game, db, turn=4, passed=()):
    """The Action Phase of a turn, on the starting map; the Holy Inquisition and Witchcraft in play."""
    game, ps = _game(new_game, db)
    game.current_turn = turn
    st = db.query(cm.CastleGameState).filter_by(game_id=game.id).first()
    if st is not None:
        st.current_turn = turn
    _set(db, game, tm_board=True, tm_markers=copy.deepcopy(D["initial"]))
    tm_headlines_over(db, game.id, turn)
    for f in passed:
        ps[f].passed_current_turn = True
    db.commit()
    return game, ps


def _note(db, game, ps, f, cp=6, name="C", done=True):
    """An impulse of f by the engine, ended or not."""
    db.expire_all()
    st = dict(game.game_variables.get("tm_impulse") or I.fresh(game.current_turn, set()))
    st["current"] = f
    st, _ = I.note(st, game.current_turn, f, "ops", set(), card=name, cp=cp)
    if done:
        st = I.close(st, game.current_turn, f)
    _set(db, game, tm_impulse=st)


def _play(player_api, f, game, inst, how="event", ok=True):
    return _post(player_api, f, game.id, f"/cards/{inst.id}/play", {"play_type": how}, ok=ok)


def _ask_witchcraft(player_api, f, game, *nids, ok=True):
    return _post(player_api, f, game.id, "/tm/response-config", {"mode": "pause", "targets": {n: "any" for n in nids}}, ok=ok)


def _answer_witchcraft(player_api, f, game, use):
    return _post(player_api, f, game.id, "/events/witchcraft-response", {"use": use, "faction": f}).json()


def test_ev3_12_foresight_not_right_after_the_players_own_impulse(new_game, player_api, db, give):
    game, ps = _phase(new_game, db)
    tm58 = give(game, ps["spain"], "TM-058", "Strategic Foresight", "response")
    _set(db, game, tm_window_cfg={"spain": {"impulse_start": "ask"}, "muslim": {"impulse_start": "ask"}})
    _note(db, game, ps, "spain", done=False)
    _post(player_api, "spain", game.id, "/tm/impulse/done")
    r = _play(player_api, "spain", game, tm58, ok=False)
    assert r.status_code == 400 and "immediately after" in r.text
    tm58.held_by_player_id = ps["muslim"].id                      # another player's: yes
    db.commit()
    assert _play(player_api, "muslim", game, tm58).status_code == 200


def test_ev3_1_no_response_nor_combat_card_in_the_winter(new_game, player_api, db, give):
    game, ps = _phase(new_game, db)
    _set(db, game, tm_winter_started_turn=4)
    for nid, name, kind in (("TM-061", "Mercenary Militias", "response"), ("TM-058", "Strategic Foresight", "response"),
                            ("TM-045", "Heavy Cavalry", "combat")):
        c = give(game, ps["france"], nid, name, kind)
        for how in ("event", "ops"):
            r = _play(player_api, "france", game, c, how, ok=False)
            assert r.status_code == 400 and "Action Phase" in r.text, (nid, how, r.text)


@pytest.mark.parametrize("nid,name,kind,how", [("TM-055", "Sabotaged Port Entrance", "response", "ops"),
                                               ("TM-045", "Heavy Cavalry", "combat", "ops"),
                                               ("TM-061", "Mercenary Militias", "response", "event")])
def test_ev3_15_a_cancelled_response_card_was_the_impulse(new_game, player_api, db, give, nid, name, kind, how):
    game, ps = _phase(new_game, db)
    give(game, ps["spain"], "TM-062", "Witchcraft", "response")
    card = give(game, ps["france"], nid, name, kind)
    _set(db, game, tm_impulse=dict(I.fresh(4, set()), current="france"))
    _ask_witchcraft(player_api, "spain", game, "CP" if how == "ops" else nid)
    _post(player_api, "france", game.id, f"/cards/{card.id}/play", {"play_type": how, **({"tm_as": "impulse"} if how == "event" else {})})
    _answer_witchcraft(player_api, "spain", game, True)
    db.expire_all()
    e = I.impulse_of(game.game_variables["tm_impulse"], 4)
    assert e["player"] == "france" and e["cp"] == 2 and e["no_extend"]
    other = give(game, ps["france"], "TM-073", "Ephemeris 1492", "event")
    r = _play(player_api, "france", game, other, "ops", ok=False)
    assert r.status_code == 400 and "one card an impulse" in r.text


@pytest.mark.parametrize("use", [True, False])
def test_ev3_16_witchcraft_answers_a_card_played_in_a_window(new_game, player_api, db, give, use):
    """Torrential Rains against a naval move: held, then cancelled (the window goes on) or resolved."""
    game, ps = _phase(new_game, db)
    rains = give(game, ps["france"], "TM-059", "Torrential Rains", "response")
    give(game, ps["portugal"], "TM-062", "Witchcraft", "response")
    ms = [m for m in D["initial"] if (D["catalog"].get(m.get("ctype")) or {}).get("unit") != "ns"] \
        + _u("spain.ns", "cartagena", 1, "S") + _u("north_africa.ns", "alboran", 1, "S")
    _set(db, game, tm_markers=copy.deepcopy(ms), tm_window_cfg={"france": {"rains": "held"}})
    _note(db, game, ps, "spain", done=False)
    _ask_witchcraft(player_api, "portugal", game, "TM-059")
    _move(player_api, "spain", game.id, "cartagena", "alboran", [{"cls": "spain|ns|S", "n": 1}])
    db.expire_all()
    if game.game_variables["tm_engagement"]["step"] == "n_gather":
        _post(player_api, "spain", game.id, "/tm/engagement", {"action": "resolve", "data": {}})
        db.expire_all()
    assert game.game_variables["tm_engagement"]["step"] == "n_rains"
    r = _post(player_api, "france", game.id, "/tm/engagement", {"action": "card", "data": {"nid": "TM-059"}}).json()
    assert r["paused"]
    # nothing goes on meanwhile
    assert _post(player_api, "france", game.id, "/tm/engagement", {"action": "pass"}, ok=False).status_code == 400
    _answer_witchcraft(player_api, "portugal", game, use)
    db.expire_all()
    e = game.game_variables["tm_engagement"]
    assert "pending_witchcraft" not in game.game_variables and rains.state == "discarded"
    assert e["step"] == ("n_rains" if use else "done"), e["step"]
    if use:
        _post(player_api, "france", game.id, "/tm/engagement", {"action": "pass"})
        db.expire_all()
        assert game.game_variables["tm_engagement"]["step"] != "n_rains"


def test_ev3_16_the_cards_of_the_windows_can_be_set(new_game, player_api, db, give):
    game, ps = _phase(new_game, db)
    give(game, ps["spain"], "TM-062", "Witchcraft", "response")
    nids = ["TM-047", "TM-048", "TM-050", "TM-051", "TM-052", "TM-054", "TM-055", "TM-056", "TM-057", "TM-059"]
    for n in nids:
        give(game, ps["france"], n, n, "response")
    assert _ask_witchcraft(player_api, "spain", game, *nids).status_code == 200


@pytest.mark.parametrize("use", [True, False])
def test_ev3_16_witchcraft_answers_an_immediate_assault(new_game, player_api, db, give, use, monkeypatch):
    from app.castle.games.tm import assault as AS
    game, ps = _phase(new_game, db)
    give(game, ps["portugal"], "TM-062", "Witchcraft", "response")
    card = give(game, ps["france"], "TM-055", "Sabotaged Port Entrance", "response")
    seen = []

    def start(port, sid, picks, player, card=None, enforce=False, **kw):
        port.play_out(player, card)
        seen.append(sid)
        return {}
    monkeypatch.setattr(AS, "start", start)
    _note(db, game, ps, "spain", done=False)
    _ask_witchcraft(player_api, "portugal", game, "TM-055")
    r = _post(player_api, "france", game.id, "/tm/assault", {"space": "malaga", "picks": [], "card": "TM-055"}).json()
    assert r["paused"] and not seen
    _answer_witchcraft(player_api, "portugal", game, use)
    db.expire_all()
    assert seen == ([] if use else ["malaga"]) and card.state == "discarded"


def test_ev3_17_after_a_declined_witchcraft_the_next_moment_opens(new_game, player_api, db, give):
    game, ps = _phase(new_game, db)
    tm60 = give(game, ps["muslim"], "TM-060", "Holy Inquisition", "response")
    give(game, ps["france"], "TM-062", "Witchcraft", "response")
    _set(db, game, tm_window_cfg={"muslim": {"impulse_start": "ask"}})
    _note(db, game, ps, "muslim", done=False)
    _ask_witchcraft(player_api, "france", game, "TM-060")
    _post(player_api, "muslim", game.id, "/tm/impulse/done")
    _play(player_api, "muslim", game, tm60)
    assert _answer_witchcraft(player_api, "france", game, False)["all_declined"]
    db.expire_all()
    g = de.tm_gate(game.game_variables, 4)
    assert g and g["next"] == "spain" and g["waiting"] == ["muslim"]


def test_ev3_13_14_the_impulse_of_foresight_is_extended_and_has_its_moments(new_game, player_api, db, give):
    game, ps = _phase(new_game, db)
    give(game, ps["spain"], "TM-061", "Mercenary Militias", "response")
    tm58 = give(game, ps["france"], "TM-058", "Strategic Foresight", "response")
    _set(db, game, tm_window_cfg={"france": {"impulse_start": "held"}, "spain": {"mercenary": "held"}})
    _note(db, game, ps, "muslim", done=False)
    _post(player_api, "muslim", game.id, "/tm/impulse/done")
    _post(player_api, "france", game.id, f"/cards/{tm58.id}/play", {"play_type": "event", "tm_as": "impulse"})
    db.expire_all()
    de.tm_spend_cp(db, game, "france", "regular", None, "t", cp=2)
    db.commit()
    assert "Spend the CP" in I.may_play(game.game_variables["tm_impulse"], 4, "france", set(), resource=True)      # 11.0: after the card's CP
    assert I.may_play(I.give_up(game.game_variables["tm_impulse"], 4, "france")[0], 4, "france", set(), resource=True) is None
    de.tm_open_action_moment(db, game)
    g = de.tm_gate(game.game_variables, 4)
    assert g and g["kind"] == "action" and g["waiting"] == ["spain"]


def test_ev3_31_nobles_return_home_opens_its_own_moments(new_game, player_api, db, give):
    game, ps = _phase(new_game, db)
    tm53 = give(game, ps["spain"], "TM-053", "Nobles Return Home", "response")
    _post(player_api, "spain", game.id, "/tm/window-config", {"settings": {"nobles": "held"}})
    _note(db, game, ps, "france", done=False)
    de.tm_spend_cp(db, game, "france", "regular", None, "t", cp=2)
    de.tm_open_action_moment(db, game)
    db.commit()
    g = de.tm_gate(game.game_variables, 4)
    assert g and g["waiting"] == ["spain"]
    assert _play(player_api, "spain", game, tm53).status_code == 200


def test_sec11_an_answer_sent_twice_does_not_decide_the_next_question(new_game, player_api, db):
    from app.castle.games.tm import windows as W
    game, ps = _phase(new_game, db)
    base = {"id": 1, "turn": 4, "mover": "spain", "from": "cartagena", "to": "alboran", "picks": [], "waiting": ["muslim"], "kind": "naval"}
    first = dict(base, step="n_intercept", ci=0, pending={"ask": "n_intercept", "space": "malaga", "avail": []})
    then = dict(base, step="n_intercept", ci=1, pending={"ask": "n_intercept", "space": "almeria", "avail": []})
    _set(db, game, tm_engagement=then)
    r = _post(player_api, "muslim", game.id, "/tm/engagement", {"action": "decline", "q": W.question(first)}, ok=False)
    assert r.status_code == 409
    seen = player_api("p1")("GET", f"/games/{game.id}").json()["game_variables"]["tm_engagement"]["q"]
    assert seen == W.question(then)
    # who is still waited for in an open window is no part of the question
    w = dict(base, step="b_resp", pending={"cards": ["TM-053"], "eligible": ["muslim", "france"]})
    assert W.question(w) == W.question(dict(w, waiting=["france"], pending={"cards": ["TM-053"], "eligible": ["france"]}))


def test_sec13_malformed_values_are_refused(new_game, player_api, db):
    game, ps = _phase(new_game, db)
    _note(db, game, ps, "spain", done=False)
    huge = 10 ** 30
    for bad in ([5], ["x"], [None], [{"cls": 5, "n": 1}], [{"cls": "castile|inf|M", "n": "1"}], [{"cls": "castile|inf|M", "n": huge}],
                [{"cls": "castile", "n": 1}], [{"item": "x"}], [{"item": {"kind": "leader", "id": {}}}]):
        for path, body in (("/tm/move", {"from": "burgos", "to": "leon", "picks": bad}), ("/tm/assault", {"space": "malaga", "picks": bad}),
                           ("/tm/engagement", {"action": "losses", "data": {"picks": bad}})):
            r = _post(player_api, "spain", game.id, path, body, ok=False)
            assert r.status_code in (400, 422), (path, bad, r.status_code)
    for path, body in (("/tm/engagement", {"action": "avoid", "data": {"to": ["x"]}}), ("/tm/event", {"answers": {"a": [{}]}}),
                       ("/tm/headlines/submit", {"headline_card_instance_id": huge, "support_card_instance_id": 1}),
                       ("/tm/spring/deploy", {"plans": [3]}), ("/tm/spring/deploy", {"plans": [{"power": "castile", "units": {"x": "y"}}]}),
                       ("/tm/spring/deploy", {"losses": {"castile": 3}}), ("/tm/impulse-gate", {"action": "whatever"})):
        r = _post(player_api, "spain", game.id, path, body, ok=False)
        assert r.status_code in (400, 404, 409, 422), (path, r.status_code, r.text)


# ── the cards at sea ─────────────────────────────────────────────────────────

def _boarded(captor="spain", owner="north_africa"):
    from app.castle.games.tm import events as EV
    from tests.test_rules_tm_events import FakeHands, _field_of, _gv
    from tests.test_rules_tm_events import _play as play_event
    gv = _gv()
    gv["tm_markers"] = [m for m in gv["tm_markers"] if (D["catalog"].get(m.get("ctype")) or {}).get("unit") != "ns"] \
        + _u(f"{captor}.ns", "alboran", 1, "S") + _u(f"{owner}.ns", "alboran", 1, "S")
    port = FakeHands(gv)
    p = play_event(port, "TM-049", captor)
    EV.answer(port, captor, {"target": _field_of(p, "target")["options"][0]["value"]})
    return port


def test_ev3_20_a_captured_squadron_keeps_its_marks_wherever_it_goes():
    from app.castle.games.tm import deals as TD
    from app.castle.games.tm import moves as MV
    port = _boarded()
    gv = port.gv()
    from app.castle.games.tm import naval as N
    cls = [p for p in N.picks_at(gv, "alboran", ["spain"], "spain", 1) if p.get("cls")]
    assert len(cls) == 2                                          # its own counter: told apart, and chosen apart
    for frm, to in (("alboran", "cartagena"), ("cartagena", "alboran")):
        gv = E.relocate(gv, frm, to, cls)
    assert [(c["captor"], c["owner"]) for c in TD.captured_ships(gv)] == [("spain", "muslim")]
    # eliminated: its owner's again when the Winter clears the loans
    lost = E.relocate(gv, "alboran", "turn_track", [p for p in cls if "north_africa" in p["cls"]])
    TD.end_loans(lost["tm_markers"])
    m = next(m for m in lost["tm_markers"] if m.get("space") == "turn_track" and m.get("ctype") == "north_africa.ns")
    assert not ({"boarded", "orig", "lent_to"} & set(m))
    # captured before (the captor's counter): the marks follow it too
    old = dict(port.gv(), tm_markers=[m for m in port.gv()["tm_markers"] if not m.get("boarded")]
               + [{"kind": "unit", "space": "alboran", "ctype": "spain.ns", "v": 1, "face": "S", "boarded": "spain", "orig": "north_africa.ns"}])
    old = E.relocate(old, "alboran", "cartagena", [{"cls": "spain|ns|S", "n": 2}])
    assert len(TD.captured_ships(old)) == 1
    assert MV.place_name("alboran")


def _sea(db, game, ps, foe=1, own=2, cfg=None, **gv):
    ms = [m for m in D["initial"] if (D["catalog"].get(m.get("ctype")) or {}).get("unit") != "ns"] \
        + _u("spain.ns", "cartagena", own, "S") + _u("north_africa.ns", "alboran", foe, "S")
    _set(db, game, tm_markers=copy.deepcopy(ms), tm_window_cfg=cfg or {}, **gv)
    new = copy.deepcopy(dict(game.game_variables))
    DIP._set_relation(new, "spain", "north_africa", "war")
    _set(db, game, **new)
    _note(db, game, ps, "spain", done=False)


def _engage(player_api, db, game, until, f="spain"):
    """Answers no to everything until a step."""
    for _ in range(12):
        db.expire_all()
        st = game.game_variables["tm_engagement"]
        if st["step"] in until:
            return st
        act = {"n_gather": "resolve", "n_catt": "done", "n_cdef": "done", "n_intercept": "decline", "n_avoid": "decline"}.get(st["step"], "pass")
        _post(player_api, st["waiting"][0], game.id, "/tm/engagement", {"action": act, "data": {}})
    raise AssertionError(st["step"])


def test_ev3_22_boarding_and_capture_before_the_naval_combat(new_game, player_api, db, give):
    game, ps = _phase(new_game, db)
    card = give(game, ps["muslim"], "TM-049", "Boarding and Capture", "response")
    _sea(db, game, ps, cfg={"muslim": {"boarding": "held"}})
    _move(player_api, "spain", game.id, "cartagena", "alboran", [{"cls": "spain|ns|S", "n": 2}])
    st = _engage(player_api, db, game, ("n_board", "done"))
    assert st["step"] == "n_board" and st["waiting"] == ["muslim"]
    bad = _post(player_api, "muslim", game.id, "/tm/engagement", {"action": "card", "data": {"nid": "TM-049", "cls": "france|ns|S"}}, ok=False)
    assert bad.status_code == 400
    db.expire_all()
    assert card.state == "in_hand"
    _post(player_api, "muslim", game.id, "/tm/engagement", {"action": "card", "data": {"nid": "TM-049", "cls": "spain|ns|S"}})
    db.expire_all()
    assert card.state == "discarded"
    from app.castle.games.tm import naval as N
    assert N.ships(game.game_variables, "alboran") == {"spain": {"S": 1, "C": 0}, "north_africa": {"S": 2, "C": 0}}
    assert game.game_variables["tm_engagement"]["step"] in ("n_catt", "n_cdef")      # and the combat goes on with those


def test_ev3_24_sea_fog_closes_the_zone_for_the_impulse(new_game, player_api, db, give, monkeypatch):
    from app.castle.games.tm import naval as N
    game, ps = _phase(new_game, db)
    give(game, ps["spain"], "TM-057", "Sea Fog", "response")
    ms = [m for m in D["initial"] if (D["catalog"].get(m.get("ctype")) or {}).get("unit") != "ns"] \
        + _u("spain.ns", "cartagena", 2, "S") + _u("north_africa.ns", "algiers", 1, "S")
    zone = next(z for z in ("alboran", "lion") if z in D["seas"])
    _set(db, game, tm_markers=copy.deepcopy(ms), tm_window_cfg={"spain": {"sea_fog": "held"}})
    _note(db, game, ps, "spain", done=False)
    monkeypatch.setattr(N, "intercept_candidates", lambda gv, turn, to, powers, mover: [
        {"player": "muslim", "space": "algiers", "powers": ["north_africa"], "fleet": "north_africa"}])
    from app.castle.games.tm.engagement_db import DbPort
    monkeypatch.setattr(DbPort, "roll", lambda self, n, why: [6] * n)
    N.start(DbPort(db, game, None, "t"), "cartagena", zone, [{"cls": "spain|ns|S", "n": 1}], "spain")
    db.commit()
    _engage(player_api, db, game, ("n_intercept",))
    _post(player_api, "muslim", game.id, "/tm/engagement", {"action": "intercept", "data": {}})
    _post(player_api, "spain", game.id, "/tm/engagement", {"action": "card", "data": {"nid": "TM-057"}})
    _engage(player_api, db, game, ("done",))
    db.expire_all()
    assert I.fogged(game.game_variables["tm_impulse"], 4, zone)
    N.start(DbPort(db, game, None, "t"), "cartagena", zone, [{"cls": "spain|ns|S", "n": 1}], "spain")
    db.commit()
    assert _engage(player_api, db, game, ("n_intercept", "done"))["step"] == "done"


@pytest.mark.parametrize("lend", [True, False])
def test_ev3_25_admiralty_asks_whether_kemal_reis_is_lent(lend):
    from app.castle.games.tm import naval as N
    from tests.test_rules_tm_engagement import Fake
    gv = {"tm_board": True, "tm_markers": _u("nasrid.ns", "alboran", 1, "S") + _u("spain.ns", "alboran", 1, "S")
          + [{"kind": "leader", "id": "kemal_reis", "space": "algiers"}]}
    port = Fake(gv)
    st = {"id": 1, "turn": 4, "to": "alboran", "mover": "spain", "step": "n_adm_before", "waiting": ["france"],
          "fight": {"att_powers": ["spain"], "def_powers": ["nasrid"], "def_player": "muslim", "cards": {"att": [], "def": []},
                    "extra": {"att": 0, "def": 0}}}
    N._card(port, st, "france", "TM-047", "Admiralty", {"kemal": lend})
    m = next(m for m in port.gv()["tm_markers"] if m.get("id") == "kemal_reis")
    assert (m["space"] == "alboran") is lend and st["fight"]["extra"]["def"] == 4


def test_ev2_7_arquebusiers_with_the_great_captain_at_sea():
    from app.castle.games.tm import naval as N
    gv = {"tm_markers": [{"kind": "leader", "id": "gran_capitan", "space": "cartagena"}]}
    assert N.arquebusiers(gv, "cartagena", ["spain"]) == 4
    assert N.arquebusiers(gv, "cartagena", ["north_africa"]) == 3 and N.arquebusiers(gv, "valencia", ["spain"]) == 3


# ── the militia of a stack of several powers ─────────────────────────────────

def _mixed(extra=()):
    from tests.test_rules_tm_events import _gv
    gv = _gv()
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("space") not in ("loja", "malaga") and m.get("id") != "el_zagal"] \
        + _u("nasrid.inf.1", "loja", 3, "M") + _u("north_africa.inf.1", "loja", 3, "M") + _u("nasrid.inf.1", "malaga", 3, "M") + list(extra)
    return gv


def _mil(gv, sid):
    out = {}
    for m in gv["tm_markers"]:
        if m.get("kind") == "unit" and m.get("space") == sid and m.get("face") == "M":
            q = m["ctype"].split(".")[0]
            out[q] = out.get(q, 0) + m["v"]
    return out


def test_ev3_26_nobles_return_home_counts_the_whole_stack_and_up_to_two():
    from app.castle.games.tm import battle as B
    from app.castle.games.tm import events as EV
    from tests.test_rules_tm_events import FakeHands
    from tests.test_rules_tm_events import _play as play_event
    port = FakeHands(_mixed())
    st = {"step": "b_resp", "to": "loja", "battle": {}}
    row = lambda sid, q, n: {"space": sid, "cls": f"{q}|inf|M", "n": n}
    for second in ([], [row("malaga", "nasrid", 1)], [row("malaga", "nasrid", 2)]):
        got = B.check_resp(port, st, "spain", "TM-053", {"remove": [row("loja", "nasrid", 1), row("loja", "north_africa", 2)] + second})
        assert len(got["remove"]) == 2 + len(second)
    for bad in ([row("loja", "nasrid", 2)], [row("loja", "nasrid", 3), row("malaga", "nasrid", 3)], [row("loja", "nasrid", 4)]):
        with pytest.raises(E.Refused):
            B.check_resp(port, st, "spain", "TM-053", {"remove": bad})
    # as an event: the stack, how many of the other, and which militia of a stack of two powers
    p = play_event(port, "TM-053", "spain")
    first = next(o["value"] for o in p["form"]["fields"][0]["options"] if o["value"].startswith("loja|"))
    second = next(o["value"] for o in p["form"]["fields"][1]["options"] if o["value"].startswith("malaga|"))
    p = EV.answer(port, "spain", {"first": first, "second": second, "n2": "1"})
    pick = next(o["value"] for o in p["form"]["fields"][0]["options"] if "nasrid:1" in o["value"])
    EV.answer(port, "spain", {"split0": pick})
    assert _mil(port.gv(), "loja") == {"nasrid": 2, "north_africa": 1} and _mil(port.gv(), "malaga") == {"nasrid": 2}


def test_ev3_27_abencerrajes_takes_from_the_whole_formation():
    from app.castle.games.tm import events as EV
    from tests.test_rules_tm_events import FakeHands
    from tests.test_rules_tm_events import _play as play_event
    port = FakeHands(_mixed([{"kind": "leader", "id": "el_zagal", "space": "loja"}]))
    p = play_event(port, "TM-066", "spain")
    st = [o["value"] for o in p["form"]["fields"][0]["options"] if o["value"].startswith("loja|")]
    assert len(st) == 1
    EV.answer(port, "spain", {"stack": st[0], "n": "6"})
    assert _mil(port.gv(), "loja") == {}
    port = FakeHands(_mixed([{"kind": "leader", "id": "el_zagal", "space": "loja"}]))        # fewer: which ones
    p = play_event(port, "TM-066", "spain")
    p = EV.answer(port, "spain", {"stack": st[0], "n": "2"})
    EV.answer(port, "spain", {"split": next(o["value"] for o in p["form"]["fields"][0]["options"] if "nasrid:2" in o["value"])})
    assert _mil(port.gv(), "loja") == {"nasrid": 1, "north_africa": 3}
    port = FakeHands(_mixed())                                    # no leader of both: two formations
    p = play_event(port, "TM-066", "spain")
    assert len([o for o in p["form"]["fields"][0]["options"] if o["value"].startswith("loja|")]) == 2


def test_ev2_7_arquebusiers_in_the_ottoman_venetian_war(new_game, player_api, db, give):
    from app.castle.games.tm import ov_war as OV
    from app.castle.games.tm.events_db import EventPort
    game, ps = _phase(new_game, db)
    card = give(game, ps["spain"], "TM-042", "Arquebusiers", "combat")
    OV.setup(EventPort(db, game, None, "t"), "spain")
    db.commit()
    _note(db, game, ps, "spain", done=False)
    _post(player_api, "spain", game.id, "/tm/foreign-war", {"war": "ottoman_venetian_war", "box": "ottoman_venetian_war"})
    db.expire_all()
    ev = game.game_variables["tm_event"]
    assert ev["asks"] == "spain" and not _rows(db, game.id, "tm_ov_war_round")
    _post(player_api, "spain", game.id, "/tm/event", {"answers": {"arq": ["yes"]}})
    db.expire_all()
    while (game.game_variables.get("tm_event") or {}).get("data", {}).get("step") == "ov_arq":
        ask = game.game_variables["tm_event"]["asks"]
        _post(player_api, ask, game.id, "/tm/event", {"answers": {"arq": ["no"]}})
        db.expire_all()
    r = _rows(db, game.id, "tm_ov_war_round")
    assert len(r) == 1 and card.state == "discarded"
    # two squadrons (4), the Great Captain (1), the CP's side (1) and Arquebusiers with him (4)
    assert len(r[0]["christian"]["dice"]) == 10


def test_the_window_says_what_its_cards_may_be_played_on(new_game, player_api, db, give):
    """The page's forms for Boarding and Capture and Nobles Return Home take their options from the server."""
    import json
    from app.castle.games.tm import battle as B
    from app.castle.games.tm import events as EV
    from tests.test_rules_tm_events import FakeHands
    game, ps = _phase(new_game, db)
    give(game, ps["muslim"], "TM-049", "Boarding and Capture", "response")
    _sea(db, game, ps, cfg={"muslim": {"boarding": "held"}})
    _move(player_api, "spain", game.id, "cartagena", "alboran", [{"cls": "spain|ns|S", "n": 2}])
    _engage(player_api, db, game, ("n_board",))
    mine = _api(player_api, "muslim")("GET", f"/games/{game.id}/tm/engagement/mine", params={"faction": "muslim"}).json()
    assert [x["cls"] for x in mine["board"]] == ["spain|ns|S"] and mine["cards"] == ["TM-049"]
    port, o = FakeHands(_mixed()), EV.nobles_options(_mixed())
    ways = [json.loads(x["value"]) for x in o["first"] if x["space"] == "loja"]
    assert len(ways) == 4                                          # 3 of 3 Nasrid + 3 North African militia
    two = json.loads(next(x["value"] for x in o["second"] if x["space"] == "malaga"))
    for w in ways:
        assert B.check_resp(port, {"step": "b_resp", "to": "loja", "battle": {}}, "spain", "TM-053", {"remove": w + two})


def test_page3_a_returned_leader_goes_where_the_deal_says():
    from app.castle.games.tm import deals as TD
    from tests.test_rules_tm_deals import Port, _captive
    from tests.test_rules_tm_deals import _gv as deal_gv
    gv = _captive(deal_gv(), "ferdinand", "portugal")
    cap = next(c for c in TD.options(gv, 2, "portugal", "spain")["captives"] if c["id"] == "ferdinand")
    assert len(cap["spaces"]) > 1 and all(x["name"] for x in cap["spaces"])
    to = cap["spaces"][-1]
    port = Port(gv)
    term = {"kind": "leader", "id": "ferdinand", "space": to["id"]}
    assert to["name"] in TD.describe(gv, term)                    # both players see it before they sign
    TD.apply(port, "portugal", "spain", [term])
    assert next(m for m in port._gv["tm_markers"] if m.get("id") == "ferdinand")["space"] == to["id"]

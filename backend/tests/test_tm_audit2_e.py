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
    return [r.action_data for r in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type=kind)]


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
        assert r.status_code == 400 and "not active" in r.text, (path, r.text)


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

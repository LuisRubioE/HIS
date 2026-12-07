"""21.7 Treaty of Senlis signed by France without a card (games/tm/treaties.py, POST /tm/senlis)."""
import copy

import pytest

from app.castle import deck_engine as de
from app.castle import models as cm
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import maximilian as MX
from app.castle.games.tm import treaties as TR
from tests.test_rules_tm_engagement import _walk
from tests.test_rules_tm_events import FakeHands
from tests.test_rules_tm_maximilian import IND, _french_milan, _maximilian_at, _n


def test_when_it_can_be_signed():
    gv = {"tm_markers": []}
    assert "Turn 3" in TR.senlis_problem(gv, 2)
    assert TR.senlis_problem(gv, 3) is None
    gv["tm_markers"].append({"kind": "unit", "space": "war_brittany", "ctype": IND, "v": 1})
    assert "Brittany" in TR.senlis_problem(gv, 3)
    g2, _r = TR.senlis_sign({"tm_markers": []}, 3)
    assert TR.senlis_signed(g2) and "already" in TR.senlis_problem(g2, 4)
    assert not TR.senlis_cost({"tm_markers": []})
    assert TR.senlis_cost({"tm_markers": [{"kind": "piece", "type": "maximilian_played", "space": "senlis"}]})


def test_maximilian_and_his_besieging_army_leave_the_map():
    port = FakeHands(_french_milan(3), dice=[1] * 6 + [6, 6, 1, 1])
    EV.on_play(port, "TM-013", "TM-013", "spain")
    _walk(port, port._gv["tm_engagement"], {"m_refuge": ("refuge", {})}, stop=("battle",))
    assert MX.campaign(port._gv) and "milan" in E.sieges(port._gv)
    gv, rep = TR.senlis_sign(port._gv, 3)
    port._gv = gv
    assert rep["removed"] == ["milan"] and rep["units"] == 6
    assert _maximilian_at(port) == [] and not MX.campaign(gv) and "milan" not in E.sieges(gv)
    assert _n(port, "milan", "independent") == 0 and _n(port, "milan", "france") == 3


def test_the_maximilian_event_is_not_executed_on_the_signing_turn():
    gv = _french_milan(6)
    port = FakeHands(gv)
    port._gv["senlis_turn"] = port.turn()
    EV.on_play(port, "TM-013", "TM-013", "spain")
    assert not MX.campaign(port._gv) and _maximilian_at(port) == []
    assert any("Senlis" in (r.get("note") or "") for r in port.logged("tm_event"))


def test_after_senlis_maximilian_leaves_metz_alone():
    gv = _french_milan(6)
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), "milan", "independent")
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), "metz", "france")
    gv, _r = TR.senlis_sign(gv, 3)
    gv["senlis_turn"] = 2                                   # signed on an earlier turn
    assert MX.french_held(gv, 4) == []
    port = FakeHands(gv)
    EV.on_play(port, "TM-013", "TM-013", "spain")
    assert not MX.campaign(port._gv)


def _game(new_game, admin_api, db, turn=3, **extra):
    g = new_game("tm")
    gid = g["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": dict(
        {"tm_markers": [m for m in copy.deepcopy(de._tm_board_def()["initial"])        # no Foreign War going on
                        if not str(m.get("space") or "").startswith("war_")], "tm_board": True}, **extra)})
    game = db.get(cm.CastleGame, gid)
    game.current_turn = turn
    db.commit()
    if db.query(cm.CastleHeadlinesPhase).filter_by(game_id=gid, turn_number=turn).first():
        pytest.skip("the test game is past the Diplomacy Phase")
    return gid


def _hand(db, gid, faction):
    db.expire_all()
    pl = next(p for p in db.get(cm.CastleGame, gid).players if p.faction == faction)
    return db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, state="in_hand", held_by_player_id=pl.id).all()


def test_signed_in_the_diplomacy_phase_free_before_maximilian(new_game, admin_api, db):
    gid = _game(new_game, admin_api, db)
    r = admin_api("POST", f"/games/{gid}/tm/senlis", params={"faction": "france"}, json={})
    assert r.json()["paid"] is None
    db.expire_all()
    gv = db.get(cm.CastleGame, gid).game_variables
    assert TR.senlis_signed(gv) and gv["senlis_turn"] == 3
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_senlis").count() == 1
    r = admin_api("POST", f"/games/{gid}/tm/senlis", params={"faction": "france"}, json={}, ok=False)
    assert r.status_code == 400 and "already" in r.text
    r = admin_api("POST", f"/games/{gid}/tm/senlis", params={"faction": "spain"}, json={}, ok=False)
    assert r.status_code == 400 and "Only France" in r.text


def test_after_maximilian_it_costs_a_chosen_card(new_game, admin_api, db):
    gid = _game(new_game, admin_api, db, maximilian_played=True)
    r = admin_api("POST", f"/games/{gid}/tm/senlis", params={"faction": "france"}, json={}, ok=False)
    assert r.status_code == 400 and "pay" in r.text
    hand = [i for i in _hand(db, gid, "france") if i.deck_type == "main" and not de._is_home(i.card)]
    if not hand:
        pytest.skip("France holds no card in the test game")
    r = admin_api("POST", f"/games/{gid}/tm/senlis", params={"faction": "france"},
                  json={"pay": "card", "card_id": hand[0].id})
    assert r.json()["paid"]["card_name"] == hand[0].card.name
    assert hand[0].id not in {i.id for i in _hand(db, gid, "france")}


def test_not_before_turn_3(new_game, admin_api, db):
    gid = _game(new_game, admin_api, db, turn=2)
    r = admin_api("POST", f"/games/{gid}/tm/senlis", params={"faction": "france"}, json={}, ok=False)
    assert r.status_code == 400 and "Turn 3" in r.text


def test_in_the_action_phase_only_on_frances_impulse(new_game, admin_api, db):
    imp = {"turn": 3, "n": 1, "current": "spain", "passes": 0, "log": []}
    gid = _game(new_game, admin_api, db, tm_impulse=imp)
    r = admin_api("POST", f"/games/{gid}/tm/senlis", params={"faction": "france"}, json={}, ok=False)
    assert r.status_code == 400 and "impulse" in r.text
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_impulse": dict(imp, current="france")}})
    admin_api("POST", f"/games/{gid}/tm/senlis", params={"faction": "france"}, json={})

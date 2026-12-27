"""The journal reads in the order things happened (the table, 14 Dec 2026): an
event's status check that gives the automatic victory is journalled before the
VP it brings, the victory and the revealed dice seed. The push sent for each
journal line committed the session half way through the command, so the
victory (worked out at commit) came before the check that gave it."""
import copy

import pytest

from app.castle import deck_engine as de
from tests.test_rules_tm_engagement import D


@pytest.fixture
def phones_of_its_own(db):
    """The phones this test subscribes leave with it: the next test's pushes are not theirs."""
    from app import models as hm
    yield
    db.rollback()
    db.query(hm.PushSubscription).filter(hm.PushSubscription.endpoint.like("https://push.invalid/%")).delete(synchronize_session=False)
    db.commit()


def test_the_check_comes_before_the_victory_in_the_journal(new_game, admin_api, db, monkeypatch, phones_of_its_own):
    from app.castle import models as cm
    from app import models as hm, push_utils
    g = new_game("tm")
    gid = g["id"]
    # every other seat has a phone subscribed: each journal line sends a push
    from app.castle import push_dispatcher
    monkeypatch.setattr(push_utils, "is_configured", lambda: True)
    monkeypatch.setattr(push_dispatcher, "is_configured", lambda: True)
    monkeypatch.setattr(push_utils, "_send_one", lambda sub, payload: (True, 201))
    game = db.get(cm.CastleGame, gid)
    for i, p in enumerate(x for x in game.players if x.user_id):
        db.add(hm.PushSubscription(user_id=p.user_id, endpoint=f"https://push.invalid/{gid}/{i}", p256dh_key="k", auth_key="a"))
    db.commit()
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_board": True, "tm_markers": copy.deepcopy(D["initial"])}})
    game = db.get(cm.CastleGame, gid)
    if game.status != "active":
        game.status = "active"
        db.commit()
    real = de.tm_autowin_players
    monkeypatch.setattr(de, "tm_autowin_players", lambda game: ["muslim"] if (
        ((game.game_variables or {}).get("tm_minors") or {}).get("genoa") or {}).get("control") else real(game))
    form = {"title": "Genoese Diplomacy", "fields": [{"key": "check", "type": "pick", "label": "Check its diplomatic status now?", "min": 1, "max": 1,
                                                        "options": [{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}]}]}
    ev = {"nid": "TM-078", "name": "Genoese Diplomacy", "player": "muslim", "asks": "muslim", "turn": 1, "data": {}, "form": form}
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_event": ev, "tm_minors": {"genoa": {"infl": {"muslim": 3}}}}})
    r = admin_api("POST", f"/games/{gid}/tm/event", json={"action": "answer", "answers": {"check": "yes"}})
    assert r.status_code == 200, r.text
    rows = db.query(cm.CastleActionLog).filter(cm.CastleActionLog.game_id == gid).order_by(cm.CastleActionLog.sequence_number).all()
    kinds = [x.action_type for x in rows]
    assert "tm_victory" in kinds, kinds[-8:]
    assert kinds.index("tm_minor_resolved") < kinds.index("tm_victory"), kinds[-8:]
    # the game has a moderator: the end waits for them, nothing revealed yet (game_end.py)
    assert kinds.index("tm_victory") < kinds.index("game_end_pending") and "rng_revealed" not in kinds, kinds[-8:]
    admin_api("POST", f"/games/{gid}/moderator/confirm-end")
    kinds = [x.action_type for x in db.query(cm.CastleActionLog).filter(cm.CastleActionLog.game_id == gid)
             .order_by(cm.CastleActionLog.sequence_number)]
    assert kinds.index("game_end_pending") < kinds.index("game_end_confirmed") < kinds.index("rng_revealed"), kinds[-8:]
    # after the victory, ending an impulse says the game is over (not "the Action Phase")
    r = admin_api("POST", f"/games/{gid}/tm/impulse/done?faction=muslim", json={}, ok=False)
    assert r.status_code == 400 and "The game is over" in r.text and "Muslim" in r.text, r.text

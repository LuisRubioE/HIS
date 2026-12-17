"""TM: undoing the last action from the impulse menu (castle/games/tm/undo.py;
the owner's ruling, 11 Dec 2026): only by its player, only while nothing has
happened since, never after a roll or a draw at random, never a move."""
import copy

import pytest

from app.castle.games.tm import undo as U
from tests.test_rules_tm_actions import D, _gv, _row


def _setup(new_game, admin_api, db, player="spain"):
    from app.castle import models as cm
    from app.castle import deck_engine as de
    g = new_game("tm")
    gid = g["id"]
    imp = dict(_gv()["tm_impulse"], turn=1)
    imp["log"] = [dict(imp["log"][0], player=player)]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": copy.deepcopy(D["initial"]),
                                                                           "tm_board": True, "tm_impulse": imp}})
    from tests.conftest import tm_headlines_over
    tm_headlines_over(db, gid)
    if not de._tm_in_action_phase(db, db.query(cm.CastleGame).get(gid)):
        pytest.skip("the test game is not in the Action Phase")
    return gid


def _gvars(db, gid):
    from app.castle import models as cm
    db.expire_all()
    return db.query(cm.CastleGame).get(gid).game_variables


def test_a_build_is_undone_and_its_cp_given_back(new_game, admin_api, db):
    from app.castle import models as cm
    gid = _setup(new_game, admin_api, db)
    markers = copy.deepcopy(_gvars(db, gid)["tm_markers"])
    m = admin_api("GET", f"/games/{gid}/tm/actions", params={"faction": "spain"}).json()
    assert m["undo"] is None
    sid = _row(m, "regular")["choices"][0]["value"]
    m = admin_api("POST", f"/games/{gid}/tm/actions", params={"faction": "spain"}, json={"action": "regular", "choice": sid}).json()
    assert m["budget"]["left"] == 3 and m["undo"]["cp"] == 2
    assert admin_api("GET", f"/games/{gid}/tm/actions", params={"faction": "france"}).json()["undo"] is None   # not France's
    m = admin_api("POST", f"/games/{gid}/tm/actions/undo", params={"faction": "spain"}).json()
    assert m["budget"]["left"] == 5 and m["undo"] is None
    gv = _gvars(db, gid)
    assert gv["tm_markers"] == markers and U.KEY not in gv
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_action_undone").count() == 1
    r = admin_api("POST", f"/games/{gid}/tm/actions/undo", params={"faction": "spain"}, ok=False)
    assert r.status_code == 400                                           # once only


def test_only_the_last_action_and_only_while_nothing_has_happened(new_game, admin_api, db):
    gid = _setup(new_game, admin_api, db)
    m = admin_api("GET", f"/games/{gid}/tm/actions", params={"faction": "spain"}).json()
    sid = _row(m, "regular")["choices"][0]["value"]
    admin_api("POST", f"/games/{gid}/tm/actions", params={"faction": "spain"}, json={"action": "regular", "choice": sid})
    m = admin_api("POST", f"/games/{gid}/tm/actions", params={"faction": "spain"}, json={"action": "militia", "choice": sid}).json()
    assert "ilitia" in m["undo"]["label"]
    admin_api("POST", f"/games/{gid}/tm/actions/undo", params={"faction": "spain"})
    m = admin_api("GET", f"/games/{gid}/tm/actions", params={"faction": "spain"}).json()
    assert m["undo"] is None and m["budget"]["left"] == 3                 # the regular stays
    # anything else happening makes the record stale
    m = admin_api("POST", f"/games/{gid}/tm/actions", params={"faction": "spain"}, json={"action": "regular", "choice": sid}).json()
    assert m["undo"]
    gv = _gvars(db, gid)
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_note": "something else"}})
    assert admin_api("GET", f"/games/{gid}/tm/actions", params={"faction": "spain"}).json()["undo"] is None
    r = admin_api("POST", f"/games/{gid}/tm/actions/undo", params={"faction": "spain"}, ok=False)
    assert r.status_code == 400 and "happened" in r.text


def test_a_nao_drawn_at_random_is_not_undone(new_game, admin_api, db):
    gid = _setup(new_game, admin_api, db, player="portugal")
    m = admin_api("GET", f"/games/{gid}/tm/actions", params={"faction": "portugal"}).json()
    nao = _row(m, "nao")
    if nao.get("why_not") or not nao.get("choices"):
        pytest.skip("no Nao to build in this set-up")
    m = admin_api("POST", f"/games/{gid}/tm/actions", params={"faction": "portugal"},
                  json={"action": "nao", "choice": nao["choices"][0]["value"]}).json()
    assert m["undo"] is None and U.KEY not in _gvars(db, gid)


def test_the_record_is_small_and_exact():
    before = {"tm_markers": [{"kind": "unit", "space": f"s{i}", "ctype": "castile.inf.1", "v": 1} for i in range(300)], "x": 1}
    after = copy.deepcopy(before)
    after["tm_markers"].append({"kind": "unit", "space": "toledo", "ctype": "castile.inf.1", "v": 1})
    after["x"] = 2
    rec = U.record(before, after, player="spain", turn=2, label="Regular", where="Toledo", cp=2)
    assert len(str(rec[U.KEY]["back"])) < 600
    assert U.offer(rec, 2, "spain") and not U.offer(rec, 2, "france") and not U.offer(rec, 3, "spain")
    back, what = U.undo(rec, 2, "spain")
    assert back == before and what["where"] == "Toledo"
    with pytest.raises(U.Refused):
        U.undo(dict(rec, x=3), 2, "spain")


def test_saving_the_response_card_settings_does_not_make_it_stale(new_game, admin_api, db):
    """12 Dec 2026: a player's private settings change nothing in the game."""
    gid = _setup(new_game, admin_api, db)
    m = admin_api("GET", f"/games/{gid}/tm/actions", params={"faction": "spain"}).json()
    sid = _row(m, "regular")["choices"][0]["value"]
    admin_api("POST", f"/games/{gid}/tm/actions", params={"faction": "spain"}, json={"action": "regular", "choice": sid})
    admin_api("POST", f"/games/{gid}/tm/window-config", params={"faction": "france"}, json={"settings": {"rains": "ask"}})
    assert admin_api("GET", f"/games/{gid}/tm/actions", params={"faction": "spain"}).json()["undo"]
    m = admin_api("POST", f"/games/{gid}/tm/actions/undo", params={"faction": "spain"}).json()
    assert m["budget"]["left"] == 5
    gv = _gvars(db, gid)
    assert gv["tm_window_cfg"]["france"]["rains"] == "ask"                 # the setting stays

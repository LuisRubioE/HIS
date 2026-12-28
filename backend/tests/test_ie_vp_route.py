"""IE-8 through the API and the engine: GET /ie/vp (the breakdown against the VP track, no
secret NG shown to another player), POST /ie/vp/apply (the moderator), the scoring at the
Great War's outbreak and at the end of turn 7 in "warn" (journal only) and "enforce" (the
VP track moved), and the games without the sequence untouched."""
import copy

import pytest
from sqlalchemy.orm.attributes import flag_modified

from app.castle import commands, deck_engine, models as cm
from app.castle.games.ie import control as C
from app.castle.games.ie import sequence as S

INITIAL = C._real_dict()["initialMarkers"]
SEAT = {f: f"p{i + 1}" for i, f in enumerate(S.ORDER)}


def _game(db, gid):
    db.expire_all()
    return db.get(cm.CastleGame, gid)


def _setup(new_game, db, seq=True, rules=None):
    """An IE game with the map on (the 1850 set-up), with or without the sequence. Without "events" in ie_auto: the
    track is the table's, as the group "vp" says (test_ie_byhand_c.py has the games that keep it by themselves)."""
    gid = new_game("ie")["id"]
    g = _game(db, gid)
    gv = dict(g.game_variables or {})
    gv["ie_board"] = True
    gv["ie_markers"] = copy.deepcopy(INITIAL)
    if not seq:
        gv.pop(S.KEY, None)
    else:
        assert S.state(gv) is not None
    gv[S.AUTO_KEY] = [x for x in gv.get(S.AUTO_KEY) or [] if x != "events"]
    if rules:
        gv[S.RULES_KEY] = dict(gv.get(S.RULES_KEY) or {}, **rules)
    g.game_variables = gv
    flag_modified(g, "game_variables")
    db.commit()
    return gid


_ADDED: list = []


@pytest.fixture(autouse=True)
def _drop_added_cards(db):
    """The test database lives for the whole run: the real NG cards added here go again
    (with this module's instances of them), or later IE games would deal them too."""
    yield
    if not _ADDED:
        return
    db.rollback()
    db.query(cm.CastleGameCardInstance).filter(cm.CastleGameCardInstance.card_id.in_(_ADDED)) \
        .delete(synchronize_session=False)
    db.query(cm.CastleCard).filter(cm.CastleCard.id.in_(_ADDED)).delete(synchronize_session=False)
    db.commit()
    _ADDED.clear()


def _card(db, nid, power):
    """The real National Goal (the test catalogue is synthetic: it is added for the test)."""
    c = db.query(cm.CastleCard).filter_by(game_type_code="ie", card_natural_id=nid).first()
    if c is None:
        c = cm.CastleCard(game_type_code="ie", card_natural_id=nid, name=nid, card_type="objective",
                          deck_type="ng", ops_value=0, home_card_faction=power)
        db.add(c)
        db.flush()
        _ADDED.append(c.id)
    return c


def _hold(db, gid, power, nid, secret=True):
    """Put that National Goal in power's hand (one of its deck's cards becomes it)."""
    g = _game(db, gid)
    pl = next(p for p in g.players if p.faction == power)
    inst = (db.query(cm.CastleGameCardInstance)
            .filter(cm.CastleGameCardInstance.game_id == gid, cm.CastleGameCardInstance.deck_type == "ng",
                    cm.CastleGameCardInstance.held_by_player_id == pl.id,
                    cm.CastleGameCardInstance.state == "in_deck").first())
    assert inst is not None, power
    inst.card_id = _card(db, nid, power).id
    inst.state, inst.secret = "in_hand", secret
    db.commit()
    return inst.id


def _journal(db, gid, kind):
    db.expire_all()
    return [e.action_data for e in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type=kind)
            .order_by(cm.CastleActionLog.sequence_number)]


def _vp_marker(db, gid, p):
    return next(m["space"] for m in _game(db, gid).game_variables["ie_markers"] if m.get("type") == f"{p}_vp")


def test_the_vp_route_hides_the_others_secret_goals(new_game, admin_api, player_api, db):
    gid = _setup(new_game, db)
    _hold(db, gid, "france", "IE-222")                       # Peace in Our Time, secret
    _hold(db, gid, "uk", "IE-213", secret=False)             # Two Power Standard, revealed
    fr = player_api(SEAT["france"])("GET", f"/games/{gid}/ie/vp").json()
    assert fr["on"] and fr["mode"] == "warn" and fr["moment"] == "end"
    assert [x["nid"] for x in fr["powers"]["france"]["ng"]] == ["IE-222"]
    assert fr["powers"]["france"]["total"] == 3 and fr["powers"]["france"]["diff"] == 3
    assert [x["nid"] for x in fr["powers"]["uk"]["ng"]] == ["IE-213"] and fr["powers"]["uk"]["total"] == 3
    ge = player_api(SEAT["germany"])("GET", f"/games/{gid}/ie/vp").json()
    assert ge["powers"]["france"]["ng"] == [] and ge["powers"]["france"]["hidden_ng"] == 1
    assert ge["powers"]["france"]["diff"] is None and ge["leaders"] is None
    assert "IE-222" not in str(ge)                           # P13
    mod = admin_api("GET", f"/games/{gid}/ie/vp").json()
    assert mod["powers"]["france"]["total"] == 3 and mod["leaders"] == ["france", "uk"]
    assert mod["auto_victory"]["austria"]["need"] == 15


def test_apply_moves_the_track_once_no_goal_is_secret(new_game, admin_api, player_api, db):
    gid = _setup(new_game, db)
    iid = _hold(db, gid, "france", "IE-222")
    r = player_api(SEAT["france"])("POST", f"/games/{gid}/ie/vp/apply", ok=False)
    assert r.status_code == 403
    r = admin_api("POST", f"/games/{gid}/ie/vp/apply", ok=False)
    assert r.status_code == 400 and "secret" in r.json()["detail"]
    db.get(cm.CastleGameCardInstance, iid).secret = False
    db.commit()
    out = admin_api("POST", f"/games/{gid}/ie/vp/apply").json()
    assert out["totals"]["france"] == 3 and _vp_marker(db, gid, "france") == "vp.3"
    assert _vp_marker(db, gid, "germany") == "vp.0"
    line = _journal(db, gid, "ie_vp_applied")[-1]
    assert "France 0 → 3" in line["text"]
    assert admin_api("POST", f"/games/{gid}/ie/vp/apply").json()["moved"] == []     # nothing more to move


def _detonate(player_api, gid):
    player_api(SEAT["germany"])("POST", f"/games/{gid}/ie/detonate-war")


def test_the_outbreak_scores_in_warn_without_moving_the_track(new_game, player_api, admin_api, db):
    gid = _setup(new_game, db)
    _hold(db, gid, "france", "IE-222")
    _hold(db, gid, "uk", "IE-213")
    _detonate(player_api, gid)
    rec = _game(db, gid).game_variables["ie_vp_scored"]
    assert rec["moment"] == "gw_outbreak" and not rec["applied"]
    assert rec["totals"]["france"] == 0 and rec["totals"]["uk"] == 3          # the GW occurred
    line = _journal(db, gid, "ie_vp_scored")[-1]
    assert line["mode"] == "warn" and line["gaps"] == {"uk": 3} and line["moved"] == []
    assert _vp_marker(db, gid, "uk") == "vp.0"
    v = admin_api("GET", f"/games/{gid}/ie/vp").json()
    assert v["great_war"] and v["scored"]["totals"]["uk"] == 3 and "turn5" in v["gw"]


def test_the_outbreak_in_enforce_moves_the_track(new_game, player_api, db):
    gid = _setup(new_game, db, rules={"vp": "enforce"})
    _hold(db, gid, "uk", "IE-213")
    _detonate(player_api, gid)
    assert _vp_marker(db, gid, "uk") == "vp.3"
    assert _journal(db, gid, "ie_vp_scored")[-1]["moved"]


def test_vp_off_and_games_without_the_sequence_are_untouched(new_game, admin_api, player_api, db):
    gid = _setup(new_game, db, rules={"vp": "off"})
    _hold(db, gid, "uk", "IE-213")
    _detonate(player_api, gid)
    assert "ie_vp_scored" not in _game(db, gid).game_variables and _journal(db, gid, "ie_vp_scored") == []
    gid = _setup(new_game, db, seq=False)
    _hold(db, gid, "uk", "IE-213")
    assert admin_api("GET", f"/games/{gid}/ie/vp").json() == {"on": False, "seq": False}
    assert admin_api("POST", f"/games/{gid}/ie/vp/apply", ok=False).status_code == 400
    _detonate(player_api, gid)
    assert "ie_vp_scored" not in _game(db, gid).game_variables and _journal(db, gid, "ie_vp_scored") == []
    assert _vp_marker(db, gid, "uk") == "vp.0"


def test_the_moderator_switches_the_vp_group(new_game, admin_api, db):
    gid = _setup(new_game, db)
    admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"rules": {"vp": "enforce"}})
    assert S.mode(_game(db, gid).game_variables, "vp") == "enforce"
    assert admin_api("GET", f"/games/{gid}/ie/vp").json()["mode"] == "enforce"


def test_the_end_of_turn_7_scores_once_the_goals_are_revealed(new_game, admin_api, db):
    gid = _setup(new_game, db, rules={"vp": "enforce"})
    _hold(db, gid, "france", "IE-222")
    _hold(db, gid, "russia", "IE-237")                       # Stability: everyone at 3, a six-way tie for 1st
    g = _game(db, gid)
    g.current_turn = g.max_turns or 7
    db.commit()
    commands.begin_command(db, g, verb="test.advance_turn", http_method="TEST", route="-", args={})
    deck_engine._advance_turn(db, g, None, "test", g.current_turn)
    db.commit()
    db.info.pop("castle_cmd", None)
    g = _game(db, gid)
    assert g.game_variables.get("castle_end_pending") and "ie_vp_scored" not in g.game_variables  # nothing before
    admin_api("POST", f"/games/{gid}/moderator/confirm-end")
    g = _game(db, gid)
    assert g.status == "completed"
    rec = g.game_variables["ie_vp_scored"]
    assert rec["moment"] == "end" and rec["totals"]["france"] == 3 and rec["totals"]["russia"] == 3
    assert _vp_marker(db, gid, "france") == "vp.3"
    kinds = [e.action_type for e in db.query(cm.CastleActionLog).filter_by(game_id=gid)
             .order_by(cm.CastleActionLog.sequence_number)]
    assert kinds.index("ng_revealed") < kinds.index("ie_vp_scored")

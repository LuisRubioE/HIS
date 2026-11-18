"""Cards next turn are worked out by the server for TM and IE with the map
(castle/hand_sizes.py); checked against the browser (tm-map.js handFor,
ie-map.js cardsNextTurn) on 20 random positions each, all equal."""
import copy
from types import SimpleNamespace

from app.castle import hand_sizes as hs
from app.castle import models as cm
from app.castle.deck_engine import _tm_board_def


def _hands(db, gid):
    db.expire_all()
    return {p.faction: p.cards_next_turn for p in db.query(cm.CastleGamePlayer).filter_by(game_id=gid)
            if p.faction != "moderator"}


def test_tm_hand_sizes_follow_the_map_and_a_browser_cannot_set_them(new_game, admin_api, db):
    g = new_game("tm")
    ms = copy.deepcopy(_tm_board_def()["initial"])
    admin_api("PATCH", f"/games/{g['id']}/variables", json={"game_variables": {"tm_markers": ms}})
    want = hs.tm_hand_sizes(db.get(cm.CastleGame, g["id"]))
    assert _hands(db, g["id"]) == want
    admin_api("PATCH", f"/games/{g['id']}/variables", json={"hand_sizes": {"france": 12}})
    assert _hands(db, g["id"]) == want
    assert db.query(cm.CastleActionLog).filter_by(game_id=g["id"], action_type="hand_sizes_from_map").count()


def test_tm_old_1470_setup_card_markers_do_not_count():
    gv = {"tm_board": True, "tm_markers": copy.deepcopy(_tm_board_def()["initial"]),
          "tm_vp": {"cards": {"france": [{"sign": 1, "note": "1470 setup"}]}}}
    g = SimpleNamespace(id=0, game_type_code="tm", game_variables=gv, current_turn=2, status="active")
    with_old = hs.tm_hand_sizes(g)["france"]
    gv["tm_vp"]["cards"]["france"] = []
    assert hs.tm_hand_sizes(g)["france"] == with_old


def _ie(ms, **gv):
    return SimpleNamespace(id=0, game_type_code="ie", game_variables={"ie_board": True, "ie_markers": ms, **gv},
                           current_turn=1, status="active")


def test_ie_hand_sizes_rules():
    base = [{"kind": "piece", "type": "germany_industry", "space": "pd.germany.industry.6"},
            {"kind": "piece", "type": "germany_stability", "space": "pd.germany.stability.6"}]
    assert hs.ie_hand_sizes(_ie(base))["germany"] == 6                      # industry 6 -> 5, stability 6 -> +1
    half = base + [{"kind": "piece", "type": "fp_balkans", "space": "pd.germany.events"}]
    assert hs.ie_hand_sizes(_ie(half))["germany"] == 7                      # 6.5 rounds up
    low = [{"kind": "piece", "type": "austria_stability", "space": "pd.austria.stability.0"}]
    assert hs.ie_hand_sizes(_ie(low))["austria"] == 3                       # never fewer than 3
    assert hs.ie_hand_sizes(_ie(base, great_war=True)) == {}                # frozen in the Great War
    assert hs.ie_hand_sizes(SimpleNamespace(game_variables={"ie_markers": base})) == {}   # no map: by hand


def test_ie_without_the_map_keeps_hand_sizes_by_hand(new_game, admin_api, db):
    """A game played without the map (like production's IE game, older than
    the map) keeps its hand sizes set by hand. New games start on the map."""
    g = new_game("ie")
    game = db.get(cm.CastleGame, g["id"])
    gv = dict(game.game_variables)
    gv.pop("ie_board", None)
    gv.pop("ie_markers", None)
    game.game_variables = gv
    db.commit()
    admin_api("PATCH", f"/games/{g['id']}/variables", json={"hand_sizes": {"germany": 9}})
    assert _hands(db, g["id"])["germany"] == 9

"""IE key tracks and power projection, worked out by the server from the map
(castle/ie_tracks.py; Phase 2, PR 2). The browser used to move these markers
and the server read them for the hand sizes."""
import collections
import copy
import json
import pathlib

from app.castle import ie_tracks as T
from app.castle import models as cm

HERE = pathlib.Path(__file__).resolve().parent
INITIAL = json.loads((HERE.parents[1] / "frontend/castle/static/data/ie-board.json").read_text())["initialMarkers"]


def _board(remove, add):
    key = lambda m: json.dumps(m, sort_keys=True)
    rc = collections.Counter(key(m) for m in remove)
    out = []
    for m in INITIAL:
        if rc[key(m)] > 0:
            rc[key(m)] -= 1
            continue
        out.append(copy.deepcopy(m))
    return out + copy.deepcopy(add)


def test_the_same_as_the_browser_on_120_random_boards():
    """Boards made and counted by ie-map.js keyCounts / powerProjection in a real
    page (19 November 2026); the server must give the same, player by player."""
    boards = json.loads((HERE / "data_ie_tracks_browser.json").read_text())
    assert len(boards) == 120
    for b in boards:
        ms = _board(b["remove"], b["add"])
        for p in T.CAPITAL:
            assert T.key_counts(ms, p) == b["kc"][p], p
            assert T.power_projection(ms, p) == b["pp"][p], p


def test_the_printed_setup_needs_no_correction():
    assert T.sync(copy.deepcopy(INITIAL)) == []


def test_a_map_save_moves_the_tracks_and_the_journal_says_so(new_game, admin_api, db):
    g = new_game("ie")
    game = db.get(cm.CastleGame, g["id"])
    ms = copy.deepcopy((game.game_variables or {}).get("ie_markers") or INITIAL)
    before = T.key_counts(ms, "uk")
    # a browser's wrong colonial keys position is put right
    ck = next(m for m in ms if m.get("type") == "uk_ckeys")
    right = ck["space"]
    ck["space"] = "pd.uk.ckeys.0" if right != "pd.uk.ckeys.0" else "pd.uk.ckeys.1"
    admin_api("PATCH", f"/games/{g['id']}/variables", json={"game_variables": {"ie_board": True, "ie_markers": ms}})
    db.expire_all()
    gv = db.get(cm.CastleGame, g["id"]).game_variables
    assert next(m for m in gv["ie_markers"] if m.get("type") == "uk_ckeys")["space"] == right
    line = db.query(cm.CastleActionLog).filter_by(game_id=g["id"], action_type="ie_tracks_from_map") \
        .order_by(cm.CastleActionLog.id.desc()).first()
    assert line and any("colonial keys" in c for c in line.action_data["changes"])
    assert T.key_counts(gv["ie_markers"], "uk") == before

"""Problems nobody would otherwise see are recorded (castle/client_events.py):
browser reports, out-of-date tabs refused, map saves refused; repeated ones
are counted on one row; only the admin, or the game's moderator, reads them."""
import json
from pathlib import Path

from app.castle import client_version as cv
from app.castle import models as cm

BROWSER = {"Sec-Fetch-Site": "same-origin"}
PIP_BOARD = Path(__file__).resolve().parents[2] / "frontend/castle/static/data/pip-board.json"


def _version():
    import os
    import app.main as main
    return cv.current_version(os.path.join(main.castle_dir, "index.html"))


def _events(db, **f):
    db.expire_all()
    return db.query(cm.CastleClientEvent).filter_by(**f).order_by(cm.CastleClientEvent.id).all()


def test_a_page_reports_and_repeats_are_counted(new_game, player_api, admin_api, db):
    g = new_game("tm")
    p1 = player_api("p1")
    for _ in range(3):
        p1("POST", "/client-events", json={"kind": "js_error", "message": "x is undefined", "game_id": g["id"],
                                           "detail": {"source": "tm-map.js", "line": 12}})
    ev = _events(db, game_id=g["id"], kind="js_error")
    assert len(ev) == 1 and ev[0].count == 3 and ev[0].detail["line"] == 12
    # a page cannot claim to be a server guard
    p1("POST", "/client-events", json={"kind": "map_guard", "message": "fake", "game_id": g["id"]})
    assert not _events(db, game_id=g["id"], kind="map_guard")
    # the admin and the moderator (admin_api is both here) read them; a player does not
    rows = {r["message"]: r for r in admin_api("GET", "/admin/client-events", params={"game_id": g["id"]}).json()}
    assert rows["x is undefined"]["count"] == 3 and rows["x is undefined"]["kind"] == "js_error"
    assert rows["fake"]["kind"] == "js_error"          # stored, but as what it is: a page's report
    assert p1("GET", "/admin/client-events", params={"game_id": g["id"]}, ok=False).status_code == 403


def test_an_old_tab_refused_is_recorded_and_may_still_report(new_game, client, users, db):
    g = new_game("tm")
    h = {"Authorization": f"Bearer {users['p1']['token']}", **BROWSER, "X-Castle-Client": "1"}
    r = client.post(f"/api/castle/games/{g['id']}/messages", json={"text": "hi"}, headers=h)
    assert r.status_code == 409
    ev = _events(db, game_id=g["id"], kind="stale_client")
    assert ev and ev[-1].client_version == "1" and ev[-1].detail["current"] == _version()
    # the problem report itself is not refused for an old tab
    r = client.post("/api/castle/client-events", json={"kind": "write_failed", "message": "x"}, headers=h)
    assert r.status_code == 201


def test_a_refused_map_save_is_recorded(new_game, admin_api, db):
    g = new_game("pip")
    markers = json.loads(PIP_BOARD.read_text())["initialMarkers"]
    admin_api("PATCH", f"/games/{g['id']}/variables", json={"game_variables": {"pip_markers": markers}})
    r = admin_api("PATCH", f"/games/{g['id']}/variables", ok=False, json={"game_variables": {"pip_markers": []}})
    assert r.status_code == 409
    ev = _events(db, game_id=g["id"], kind="map_guard")
    assert ev and ev[-1].detail["before"] == len(markers) and ev[-1].detail["after"] == 0

"""A board save never empties a map at one stroke (production PIP, 13 Nov 2026).

A browser that failed to load the board file saved its empty copy of the map,
and with it 0 VP for every power. The browser no longer does that; the server
refuses it too, whoever sends it."""
import json
from pathlib import Path

from app.castle import models as cm

BOARD = Path(__file__).resolve().parents[2] / "frontend/castle/static/data/pip-board.json"


def _pip_with_map(new_game, admin_api):
    g = new_game("pip")
    markers = json.loads(BOARD.read_text())["initialMarkers"]
    admin_api("PATCH", f"/games/{g['id']}/variables", json={"game_variables": {"pip_markers": markers}})
    return g, markers


def _stored(db, gid):
    db.expire_all()
    return db.get(cm.CastleGame, gid).game_variables.get("pip_markers")


def test_blind_save_that_empties_the_map_is_refused(new_game, admin_api, db):
    g, markers = _pip_with_map(new_game, admin_api)
    two = [{"city": "rouen", "kind": "leader", "power": "normandy", "name": "William II"}]
    r = admin_api("PATCH", f"/games/{g['id']}/variables", ok=False, json={"game_variables": {"pip_markers": two}})
    assert r.status_code == 409
    assert len(_stored(db, g["id"])) == len(markers)


def test_merged_save_that_empties_the_map_is_refused(new_game, admin_api, db):
    g, markers = _pip_with_map(new_game, admin_api)
    r = admin_api("PATCH", f"/games/{g['id']}/variables", ok=False,
                  json={"game_variables": {"pip_markers": []}, "base": {"pip_markers": markers}})
    assert r.status_code == 409
    assert len(_stored(db, g["id"])) == len(markers)


def test_ordinary_map_edits_still_save(new_game, admin_api, db):
    g, markers = _pip_with_map(new_game, admin_api)
    fewer = markers[:-3]
    admin_api("PATCH", f"/games/{g['id']}/variables",
              json={"game_variables": {"pip_markers": fewer}, "base": {"pip_markers": markers}})
    assert len(_stored(db, g["id"])) == len(markers) - 3


def test_pip_vp_all_zero_is_refused(new_game, admin_api, db):
    g = new_game("pip")
    zero = {f: 0 for f in ("seljuk", "byzantium", "hre", "normandy", "papacy")}
    r = admin_api("PATCH", f"/games/{g['id']}/variables", ok=False, json={"vp": zero, "vp_absolute": True})
    assert r.status_code == 409
    db.expire_all()
    assert sum(p.current_vp for p in db.query(cm.CastleGamePlayer).filter_by(game_id=g["id"])) > 0
    admin_api("PATCH", f"/games/{g['id']}/variables", json={"vp": {"papacy": 7}, "vp_absolute": True})

"""Tanto Monta VP are worked out by the server (castle/tm_vp.py).

Staging, November 2026: two browsers on different versions of the code kept
overwriting France's VP (17 <-> 18). The browser no longer sends VP; the server
works them out after every change, the same way the browser did (checked
against it on random positions)."""
import copy

from app.castle import models as cm
from app.castle import tm_vp
from app.castle.deck_engine import _tm_board_def


def _vp(db, gid):
    db.expire_all()
    return {p.faction: p.current_vp for p in db.query(cm.CastleGamePlayer).filter_by(game_id=gid)
            if p.faction in tm_vp.PLAYERS}


def _markers():
    return copy.deepcopy(_tm_board_def()["initial"])


def _set_control(ms, sid, power):
    ms[:] = [m for m in ms if not (m.get("kind") == "control" and m.get("space") == sid)]
    ms.append({"kind": "control", "space": sid, "power": power, "shape": "square"})


def test_a_map_save_sets_the_vp_and_the_journal_says_so(new_game, admin_api, db):
    g = new_game("tm")
    ms = _markers()
    admin_api("PATCH", f"/games/{g['id']}/variables", json={"game_variables": {"tm_markers": ms}})
    before = _vp(db, g["id"])
    assert before == tm_vp.totals(db.get(cm.CastleGame, g["id"]).game_variables, 1)
    key = next(s for s, sp in _tm_board_def()["spaces"].items()
               if sp.get("type") == "key" and not sp.get("berber")
               and tm_vp._Map({"tm_markers": ms}, 1).player_of(tm_vp._Map({"tm_markers": ms}, 1).controller(s)) == "muslim")
    _set_control(ms, key, "france")
    admin_api("PATCH", f"/games/{g['id']}/variables", json={"game_variables": {"tm_markers": ms}})
    after = _vp(db, g["id"])
    assert after["france"] > before["france"] and after["muslim"] < before["muslim"]
    log = [e for e in db.query(cm.CastleActionLog).filter_by(game_id=g["id"], action_type="tm_vp_from_map").order_by(cm.CastleActionLog.id)]
    assert log and log[-1].action_data["vp"]["france"] == after["france"]


def test_vp_sent_by_a_browser_are_ignored(new_game, admin_api, db):
    g = new_game("tm")
    admin_api("PATCH", f"/games/{g['id']}/variables", json={"game_variables": {"tm_markers": _markers()}})
    right = _vp(db, g["id"])
    admin_api("PATCH", f"/games/{g['id']}/variables", json={"vp": {"france": 99}, "vp_absolute": True})
    assert _vp(db, g["id"]) == right


def test_roussillon_comes_from_the_map_not_from_the_old_marker():
    ms = _markers()
    gv = {"tm_markers": ms, "tm_vp": {"store": {"france": [{"type": "vp_roussillon_f", "vp": 1}]}}}
    without = tm_vp.compute(gv, 1)["france"]
    assert without["items"] == 0           # the old marker counts for nothing
    _set_control(ms, "perpignan", "france")
    _set_control(ms, "ceret", "france")
    with_both = tm_vp.compute(gv, 1)["france"]
    assert with_both["roussillon"] == 1
    _set_control(ms, "ceret", "spain")
    assert tm_vp.compute(gv, 1)["france"]["roussillon"] == 0


def test_berber_spaces_count_from_turn_4():
    ms = _markers()
    berber = next(s for s, sp in _tm_board_def()["spaces"].items()
                  if sp.get("berber") and sp.get("type") in ("key", "strategic") and s != "algiers")
    _set_control(ms, berber, "portugal")
    gv = {"tm_markers": ms}
    assert tm_vp.compute(gv, 4)["portugal"]["base"] == tm_vp.compute(gv, 3)["portugal"]["base"] + 1


def test_unrest_and_plague_spaces_count_for_nobody():
    ms = _markers()
    m = tm_vp._Map({"tm_markers": ms}, 1)
    sid, sp = next((s, sp) for s, sp in m.spaces.items()
                   if sp.get("type") == "key" and not sp.get("berber") and m.player_of(m.controller(s)) == "france")
    base = tm_vp.compute({"tm_markers": ms}, 1)["france"]["base"]
    ms.append({"kind": "status", "type": "plague", "space": sid})
    assert tm_vp.compute({"tm_markers": ms}, 1)["france"]["base"] < base

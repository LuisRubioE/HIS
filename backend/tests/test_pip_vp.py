"""Primus Inter Pares VP are worked out by the server (castle/pip_vp.py),
after every write (castle/derived.py via the command recorder). Checked
against the browser's _pipTotalVp on random positions, and on the rebuilt map
of production game 35 (Seljuk 4, Byzantium 16, HRE 14, Normandy 9, Papacy 5)."""
import copy

from app.castle import models as cm
from app.castle import pip_vp
from app.castle.deck_engine import _PIP_KEY_CITIES


def _vp(db, gid):
    db.expire_all()
    return {p.faction: p.current_vp for p in db.query(cm.CastleGamePlayer).filter_by(game_id=gid)
            if p.faction in pip_vp.MAJORS}


def _markers():
    return copy.deepcopy(pip_vp.board()["initial"])


def _set(ms, city, power):
    ms[:] = [m for m in ms if not (m.get("kind") == "control" and m.get("city") == city)]
    ms.append({"city": city, "kind": "control", "power": power, "shape": "square"})


def test_the_server_key_list_is_the_board_key_list():
    board_keys = {c for c, d in pip_vp.board()["cities"].items() if d.get("shape") == "key"}
    assert board_keys == set(_PIP_KEY_CITIES)


def test_a_map_save_sets_the_vp(new_game, admin_api, db):
    g = new_game("pip")
    ms = _markers()
    admin_api("PATCH", f"/games/{g['id']}/variables", json={"game_variables": {"pip_markers": ms}})
    assert _vp(db, g["id"]) == pip_vp.totals(db.get(cm.CastleGame, g["id"]).game_variables)
    before = _vp(db, g["id"])
    seljuk_key = next(m["city"] for m in ms if m.get("kind") == "control" and m.get("power") == "byzantium"
                      and pip_vp.board()["cities"].get(m["city"], {}).get("shape") == "key")
    _set(ms, seljuk_key, "seljuk")
    admin_api("PATCH", f"/games/{g['id']}/variables",
              json={"game_variables": {"pip_markers": ms}, "base": {"pip_markers": db.get(cm.CastleGame, g["id"]).game_variables["pip_markers"]}})
    after = _vp(db, g["id"])
    assert after["seljuk"] >= before["seljuk"] and after["byzantium"] <= before["byzantium"]
    assert after == pip_vp.totals(db.get(cm.CastleGame, g["id"]).game_variables)
    assert db.query(cm.CastleActionLog).filter_by(game_id=g["id"], action_type="pip_vp_from_map").count()


def test_store_excommunications_and_cathedrals():
    ms = _markers()
    gv = {"pip_markers": ms, "pip_excom": 3,
          "pip_vp_store": {"hre": [{"label": "Cathedral controlled", "vp": 1}, {"label": "All stems HRE-loyal", "vp": 2}]}}
    base = pip_vp.compute(gv)
    assert base["papacy"]["excom"] == 3 and base["hre"]["store"] == 2      # the manual cathedral entry no longer counts
    gv["pip_excom"] = 40
    assert pip_vp.compute(gv)["papacy"]["excom"] == 12
    hre_city = next(m["city"] for m in ms if m.get("kind") == "control" and m.get("power") == "hre")
    ms.append({"city": hre_city, "kind": "cathedral"})
    assert pip_vp.compute(gv)["hre"]["cathedrals"] == 1


def test_unrest_and_plague_keys_count_for_nobody_and_autowin_takes_the_last_row():
    ms = _markers()
    key = next(m for m in ms if m.get("kind") == "control"
               and pip_vp.board()["cities"].get(m["city"], {}).get("shape") == "key")
    k0 = pip_vp.compute({"pip_markers": ms})[key["power"]]["keys"]
    ms.append({"city": key["city"], "kind": "plague"})
    assert pip_vp.compute({"pip_markers": ms})[key["power"]]["keys"] == k0 - 1
    many = [{"city": c, "kind": "control", "power": "papacy"} for c in sorted(_PIP_KEY_CITIES)]
    assert pip_vp.compute({"pip_markers": many})["papacy"]["keys_vp"] == pip_vp.VP_TABLE["papacy"][-1][1]

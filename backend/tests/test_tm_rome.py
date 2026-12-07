"""21.7 / 20.2: who holds Rome, checked after every write (games/tm/rome.py)."""
import copy

from app.castle import deck_engine as de
from app.castle import models as cm
from app.castle.games.tm import diplomacy as DIP
from app.castle.games.tm import minors as MN
from app.castle.games.tm import rome as R


def _gv(**kw):
    gv = {"tm_board": True, "tm_markers": copy.deepcopy(de._tm_board_def()["initial"]), "papacy_ally": "france"}
    gv.update(kw)
    return gv


def _ctrl(gv, sid, power):
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), sid, power)


def _holder(gv, sid):
    b = R._board(gv, 3)
    return b.player_of(b.controller(sid)) or b.controller(sid)


def test_nothing_happens_while_the_papacy_holds_rome():
    gv = _gv()
    assert R.watch(gv, 3) == (gv, [])


def test_a_christian_at_war_with_the_papacy_takes_rome_and_the_alliance():
    gv = _gv()
    DIP._set_relation(gv, "spain", "papacy", "war")
    _ctrl(gv, "rome", "castile")
    gv["tm_markers"].append({"kind": "unit", "space": "rome", "ctype": "castile.inf.2", "v": 2, "face": "R"})
    new, logs = R.watch(gv, 3)
    assert logs and logs[0][0] == "tm_rome_conquered"
    assert MN.papacy_ally(new) == "spain"
    assert DIP.relation(new, "spain", "papacy") != "war"
    assert _holder(new, "rome") == "spain"                    # the Papacy's spaces are its ally's
    vp = [x for x in new["tm_vp"]["store"]["spain"] if x["type"] == "vp_papal_return"]
    assert vp and vp[0]["vp"] == 1                            # Rome given back: 1 VP, once a game
    assert not any(m.get("space") == "rome" and m.get("ctype") == "castile.inf.2" for m in new["tm_markers"])
    assert R.watch(new, 3)[1] == []                           # once


def test_a_christian_not_at_war_does_not():
    gv = _gv()
    _ctrl(gv, "rome", "castile")
    assert R.watch(gv, 3)[1] == []


def test_the_muslim_takes_rome_perpetual_war_and_ally_in_exile():
    gv = _gv()
    _ctrl(gv, "rome", "north_africa")
    new, logs = R.watch(gv, 3)
    assert logs[0][0] == "tm_rome_muslim"
    assert new["papacy_ally_exile"] == "france" and new["tm_muslim_perpetual_war"]
    for q in ("spain", "france", "portugal"):
        for mu in ("nasrid", "north_africa"):
            assert DIP.relation(new, q, mu) == "war"
    assert R.watch(new, 3)[1] == []
    _ctrl(new, "rome", "papacy")
    n2, logs = R.watch(new, 4)
    assert logs[0][0] == "tm_rome_retaken" and n2["tm_muslim_perpetual_war"]


def test_after_any_write_the_server_checks(new_game, admin_api, db):
    g = new_game("tm")
    gv = _gv()
    _ctrl(gv, "rome", "north_africa")
    admin_api("PATCH", f"/games/{g['id']}/variables", json={"game_variables": {"tm_markers": gv["tm_markers"], "tm_board": True}})
    db.expire_all()
    got = db.get(cm.CastleGame, g["id"]).game_variables
    assert got.get("tm_rome_muslim_turn") and DIP.relation(got, "spain", "north_africa") == "war"
    assert db.query(cm.CastleActionLog).filter_by(game_id=g["id"], action_type="tm_rome_muslim").count() == 1
    assert (got.get("tm_vp_once") or {}).get("allah")

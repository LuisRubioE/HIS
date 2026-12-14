"""TM games begun before the set-aside box get its counters at start-up (the
owner's request of 14 Dec 2026: the staging game was on Turn 2)."""
from app.castle import models as cm
from app.castle import setup_repair as R
from app.castle.games.tm import set_aside as SA


def _strip(db, gid, **gv_extra):
    game = db.get(cm.CastleGame, gid)
    gv = dict(game.game_variables)
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("space") != SA.BOX]
    gv.update(gv_extra)
    game.game_variables = gv
    game.current_turn = 2
    db.commit()
    return game


def test_an_old_game_gets_the_box_once(new_game, db):
    gid = new_game("tm")["id"]
    _strip(db, gid)
    assert gid in R.backfill_tm_set_aside(db)
    db.expire_all()
    box = [m for m in db.get(cm.CastleGame, gid).game_variables["tm_markers"] if m.get("space") == SA.BOX]
    assert sorted((m["ctype"], m["until"]) for m in box) == sorted((ct, u) for ct, _v, _f, u in SA.AT_START)
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_set_aside_repaired").count() == 1
    assert gid not in R.backfill_tm_set_aside(db)                     # once


def test_what_has_come_already_is_not_set_aside(new_game, db):
    gid = new_game("tm")["id"]
    _strip(db, gid, muley_hacen_zahara=True, algiers_regency=True)
    R.backfill_tm_set_aside(db)
    db.expire_all()
    box = [m for m in db.get(cm.CastleGame, gid).game_variables["tm_markers"] if m.get("space") == SA.BOX]
    assert {m["until"] for m in box} == {"turn4"}


def test_a_new_game_is_left_alone(new_game, db):
    gid = new_game("tm")["id"]
    assert gid not in R.backfill_tm_set_aside(db)


def test_a_counter_the_pool_lacks_is_reported_not_forced():
    cat = {"nasrid.inf.4": {"count": 1}, "north_africa.ns": {"count": 9}, "north_africa.inf.1": {"count": 9},
           "north_africa.inf.2": {"count": 9}}
    ms = [{"kind": "unit", "space": "granada", "ctype": "nasrid.inf.4", "v": 4}]
    add, notes = SA.missing(ms, {}, 2, cat)
    assert "nasrid.inf.4" not in {a["ctype"] for a in add} and any("nasrid.inf.4" in n for n in notes)

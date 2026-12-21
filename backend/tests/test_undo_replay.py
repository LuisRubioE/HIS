"""The moderator's undo and the confirmed end replay like any other command
(docs/CASTLE_DESHACER_DISENO.md, 8): the replay records the recipes as it goes,
so an undo finds them, and the dice after it go on from where they were."""
from app.castle import models as cm
from tests.conftest import FACTIONS
from tests.test_replay import _play_a_bit, _replay


def _last(db, gid):
    db.expire_all()
    return db.query(cm.CastleCommand.seq).filter_by(game_id=gid).order_by(cm.CastleCommand.seq.desc()).first()[0]


def test_an_undo_a_redo_and_a_confirmed_end_replay(new_game, admin_api, player_api, db):
    g = new_game("vq")
    gid = g["id"]
    game = db.get(cm.CastleGame, gid)
    game.max_turns = 1
    db.commit()
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"hre_preference": "catholic"}},
              params={"faction": "moderator"})
    _play_a_bit("vq", g, admin_api, player_api, db)
    last = _last(db, gid)
    admin_api("POST", f"/games/{gid}/moderator/undo", json={"to_seq": last - 1, "expect_last": last})   # two back
    admin_api("POST", f"/games/{gid}/dice", json={"sides": 6, "count": 2})                             # new dice
    undo = _last(db, gid) - 1
    admin_api("POST", f"/games/{gid}/moderator/undo", json={"to_seq": undo, "expect_last": undo + 1})  # the redo
    # the last turn played to its end: it waits for the moderator, who confirms
    for i, f in enumerate(FACTIONS["vq"]):
        api = player_api(f"p{i + 1}")
        for c in api("GET", f"/games/{gid}/hand", params={"faction": f}).json():
            api("POST", f"/games/{gid}/cards/{c['id']}/discard-hand", params={"faction": f})
        api("POST", f"/games/{gid}/end-turn", params={"faction": f}, ok=False)
    admin_api("POST", f"/games/{gid}/advance-turn", params={"faction": "moderator"})
    db.expire_all()
    assert db.get(cm.CastleGame, gid).game_variables.get("castle_end_pending")
    admin_api("POST", f"/games/{gid}/moderator/confirm-end")
    db.expire_all()
    assert db.get(cm.CastleGame, gid).status == "completed"
    verbs = [v for (v,) in db.query(cm.CastleCommand.verb).filter_by(game_id=gid)]
    assert verbs.count("games.moderator_undo") == 2 and "games.moderator_confirm_end" in verbs
    rc, out = _replay(gid)
    assert rc == 0, out
    assert "0 diverged, 0 not replayable" in out

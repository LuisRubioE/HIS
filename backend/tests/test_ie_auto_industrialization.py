"""IE: the auto industrialization chit (12.13, 20.6). A power whose Industrialization
roll failed flips its chit to the auto side: in the next end phase it industrializes
with a card of any CP value played into industrialization; then it discards it. The
players set it (they roll); everybody sees it; it stays from turn to turn."""
from app.castle import models as cm
from app.castle.games.ie import winter as W
from tests.conftest import FACTIONS

IE_RULES = {"order": "warn"}      # a table that may do these things by hand (tests/test_ie_closed.py: the others may not)


def test_a_player_puts_the_chit_on_and_takes_it_off(new_game, player_api, db):
    g = new_game("ie")
    gid = g["id"]
    fac = FACTIONS["ie"][0]
    me = player_api(f"p{FACTIONS['ie'].index(fac) + 1}")
    assert me("POST", f"/games/{gid}/ie/auto-industrialization", json={"on": True}, params={"faction": fac}).json() == \
        {"auto_industrialization": True}
    pl = db.query(cm.CastleGamePlayer).filter_by(game_id=gid, faction=fac).one()
    db.refresh(pl)
    assert pl.extra_state["auto_industrialization"] is True
    me("POST", f"/games/{gid}/ie/auto-industrialization", json={"on": True}, params={"faction": fac})   # already on: no new line
    me("POST", f"/games/{gid}/ie/auto-industrialization", json={"on": False}, params={"faction": fac})
    logs = [r.action_data for r in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="ie_auto_industrialization")
            .order_by(cm.CastleActionLog.id)]
    assert [d["on"] for d in logs] == [True, False] and all(d["faction"] == fac for d in logs)


def test_the_chit_outlives_the_end_of_turn_reset():
    extra, total = W.industrialization_reset({"industrialization": 3, "auto_industrialization": True})
    assert total == 3 and extra == {"industrialization": 0, "auto_industrialization": True}


def test_another_player_cannot_set_mine(new_game, player_api):
    g = new_game("ie")
    gid = g["id"]
    a, b = FACTIONS["ie"][0], FACTIONS["ie"][1]
    other = player_api(f"p{FACTIONS['ie'].index(b) + 1}")
    r = other("POST", f"/games/{gid}/ie/auto-industrialization", json={"on": True}, params={"faction": a}, ok=False)
    assert r.status_code in (400, 403, 404)

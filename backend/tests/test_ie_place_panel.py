"""The map's place panel in one request (GET /ie/place/actions, games/ie/place_panel.py):
the moves, builds and influence of a place, each part exactly as its own route gives it
(GET /ie/move/place, /ie/place-options, /ie/place/menu, which stay); a game without the
sequence gets {"on": false}."""
from app.castle import models as cm
from app.castle.games.ie import sequence as S

from tests.test_ie_move import _finish_diplomacy, _impulse, _pl, _players, _set  # noqa: F401 (the fixture)


def _parts(api, gid, f, place):
    q = {"faction": f, "place": place}
    return (api("GET", f"/games/{gid}/ie/place/actions", params=q).json(),
            api("GET", f"/games/{gid}/ie/move/place", params=q).json(),
            api("GET", f"/games/{gid}/ie/place-options", params=q).json(),
            api("GET", f"/games/{gid}/ie/place/menu", params=q).json())


def test_one_answer_is_the_three_routes_together(new_game, admin_api, db):
    gid = _impulse(new_game, admin_api, db, cp=6)
    ge = _pl("germany")
    for place in ("berlin", "morocco", "baltic", "north_atlantic"):
        both, mv, bd, inf = _parts(ge, gid, "germany", place)
        assert both["on"] and both["place"] == place and both["power"] == "germany"
        assert both["move"] == mv and both["build"] == bd and both["influence"] == inf
        assert both["left"] == 6
    both = _parts(ge, gid, "germany", "berlin")[0]
    assert "redeploy" in both["move"]["modes"]
    assert any(o["kind"] == "recruit" for o in both["build"]["options"])
    assert any(o["kind"] == "influence_place" for o in both["influence"]["options"])


def test_not_the_powers_impulse_says_so(new_game, admin_api, db):
    gid = _impulse(new_game, admin_api, db, cp=6)
    fr = _pl("france")
    both, mv, bd, inf = _parts(fr, gid, "france", "paris")
    assert both["left"] is None and both["move"] == mv and both["build"] == bd and both["influence"] == inf
    # nothing France may do now: every option says why
    assert all(not o["ok"] and o["why"] for o in both["build"]["options"] + both["influence"]["options"])


def test_a_game_without_the_sequence_gets_nothing(new_game, admin_api, db):
    gid = new_game("ie")["id"]
    _set(db, gid, ie_seq=None)
    r = admin_api("GET", f"/games/{gid}/ie/place/actions", params={"faction": "germany", "place": "berlin"}).json()
    assert r == {"on": False}
    db.expire_all()
    assert S.state(db.get(cm.CastleGame, gid).game_variables) is None

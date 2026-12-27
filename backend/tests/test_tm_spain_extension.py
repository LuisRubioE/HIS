"""TM: Spain extends its impulse without a resource (11.0, 16.3, 20.9; the table's
question of 14 Dec 2026): a Castilian leader to a Canary port at no cost, or the
extra Mesta roll with two militias in Brittany. Either stands in for a resource
and ends the impulse."""
import copy

from app.castle import deck_engine as de
from app.castle import models as cm
from app.castle.games.tm import extensions as X
from app.castle.games.tm import impulses as I


def _gv(kind="ops", **entry):
    st, _ = I.note(I.fresh(1, set()), 1, "muslim", "pass", set())
    st, _ = I.note(st, 1, "portugal", "pass", set())
    st, _ = I.note(st, 1, "spain", kind, set(), card="C", cp=2)
    st["log"][-1]["spent"] = [{"action": "regular", "cp": 2}] if kind != "pass" else []      # its CP first (the owner, 27 Dec 2026)
    st["log"][-1].update(entry)
    ms = [{"kind": "leader", "id": "isabella", "space": "seville"},
          {"kind": "leader", "id": "ferdinand", "space": "zaragoza"},          # an Aragonese home: not from there
          {"kind": "control", "space": "lanzarote", "power": "castile"},
          {"kind": "mesta", "space": "toledo"}]
    return {"tm_board": True, "tm_markers": ms, "tm_impulse": st}


def test_who_may_extend_this_way():
    assert X.problem(_gv(), 1, "spain") is None
    assert "Only Spain" in X.problem(_gv(), 1, "france")
    assert "own impulse" in X.problem(_gv("pass"), 1, "spain")
    assert "already extended with a resource" in X.problem(_gv(extensions=[{"card": "R", "cp": 3}]), 1, "spain")
    assert "Witchcraft" in X.problem(_gv(no_extend="Witchcraft"), 1, "spain")
    assert "over" in X.problem(_gv(done=True), 1, "spain")


def test_a_castilian_leader_from_a_castilian_home_to_a_canary_port_spain_holds():
    gv = _gv()
    mv = X.canary_moves(gv, 1)
    assert [x["leader"] for x in mv] == ["isabella"] and mv[0]["to"] == ["lanzarote"]
    g2 = X.move_leader(gv, 1, "isabella", "lanzarote")
    assert next(m for m in g2["tm_markers"] if m.get("id") == "isabella")["space"] == "lanzarote"
    for bad in (("ferdinand", "lanzarote"), ("isabella", "fuerteventura")):
        try:
            X.move_leader(gv, 1, *bad)
            raise AssertionError(bad)
        except ValueError:
            pass
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("kind") != "control"]   # no Canary port held
    assert X.canary_moves(gv, 1) == []


def test_the_mesta_roll_needs_two_militias_in_brittany_once_a_turn():
    gv = _gv()
    assert "two militias" in X.mesta_problem(gv, 1)
    gv["tm_markers"].append({"kind": "unit", "space": "war_brittany", "ctype": "castile.inf.1", "face": "M", "v": 1})
    assert "two militias" in X.mesta_problem(gv, 1)
    gv["tm_markers"].append({"kind": "unit", "space": "war_brittany", "ctype": "castile.inf.1", "face": "M", "v": 1})
    assert "is over" in X.mesta_problem(gv, 1)                                      # 20.9: no Breton left, no war
    gv["tm_markers"].append({"kind": "unit", "space": "war_brittany", "ctype": "independent.reg.2-1", "v": 1})
    assert X.mesta_problem(gv, 1) is None
    assert "once a turn" in X.mesta_problem(dict(gv, **{X.MESTA_KEY: 1}), 1)


def _game(new_game, db, gv_extra):
    g = new_game("tm")
    game = db.get(cm.CastleGame, g["id"])
    gv = copy.deepcopy(game.game_variables or {})
    base = _gv()
    gv["tm_markers"] = [m for m in (gv.get("tm_markers") or []) if not (m.get("kind") == "leader" and m.get("id") in ("isabella", "ferdinand"))
                        and not (m.get("kind") == "control" and m.get("space") == "lanzarote")] + base["tm_markers"][:3] + gv_extra
    if not any(m.get("kind") == "mesta" for m in gv["tm_markers"]):
        gv["tm_markers"].append({"kind": "mesta", "space": "toledo"})
    gv["tm_board"] = gv.get("tm_board") or True
    gv["tm_impulse"] = base["tm_impulse"]
    game.game_variables = gv
    db.commit()
    from tests.conftest import tm_headlines_over
    tm_headlines_over(db, game.id)
    return game.id


def test_the_leader_goes_and_the_impulse_ends(new_game, player_api, db):
    gid = _game(new_game, db, [])
    sp = player_api("p3")
    opts = sp("GET", f"/games/{gid}/tm/spain-extend").json()
    assert opts["ok"] and "isabella" in [x["leader"] for x in opts["canary"]] and not opts["mesta"]["ok"]
    r = sp("POST", f"/games/{gid}/tm/spain-extend", json={"kind": "canary_leader", "leader": "isabella", "to": "lanzarote"})
    assert r.status_code == 200, r.text
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    gv = game.game_variables
    assert next(m for m in gv["tm_markers"] if m.get("id") == "isabella")["space"] == "lanzarote"
    e = I.impulse_of(gv["tm_impulse"], 1)
    assert e["done"] and e["special_ext"]["kind"] == "canary_leader"
    assert gv["tm_impulse"]["current"] == "france"
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_impulse_extended").count() == 1
    again = sp("POST", f"/games/{gid}/tm/spain-extend", json={"kind": "canary_leader", "leader": "isabella", "to": "lanzarote"}, ok=False)
    assert again.status_code == 400
    assert "resource extends only your own impulse" in I.may_play(gv["tm_impulse"], 1, "spain", set(), resource=True)
    assert player_api("p4")("POST", f"/games/{gid}/tm/spain-extend", json={"kind": "mesta"}, ok=False).status_code in (400, 403)


def test_the_extra_mesta_roll(new_game, player_api, db):
    mil = [{"kind": "unit", "space": "war_brittany", "ctype": "castile.inf.2", "face": "M", "v": 2},
           {"kind": "unit", "space": "war_brittany", "ctype": "independent.reg.2-1", "v": 1}]
    gid = _game(new_game, db, mil)
    sp = player_api("p3")
    assert sp("GET", f"/games/{gid}/tm/spain-extend").json()["mesta"]["ok"]
    r = sp("POST", f"/games/{gid}/tm/spain-extend", json={"kind": "mesta"})
    assert r.status_code == 200, r.text
    assert r.json()["trade"]["table"] == "mesta" and len(r.json()["trade"]["dice"]) == 2
    db.expire_all()
    gv = db.get(cm.CastleGame, gid).game_variables
    assert gv[X.MESTA_KEY] == 1 and I.impulse_of(gv["tm_impulse"], 1)["done"]

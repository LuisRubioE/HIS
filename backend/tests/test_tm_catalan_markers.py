"""After the Catalan surrender (22.1) a Catalan home space is Aragon's with no marker:
a Spanish hex marker on Lérida or Puigcerdà is idle and goes; the shaped key and
strategic spaces keep Spain's square or triangle (the owner, 14 Dec 2026)."""
import copy

from app.castle import deck_engine as de
from app.castle import tm_vp
from tests.test_rules_tm_engagement import D


def test_a_catalan_home_space_is_aragons_without_a_marker_after_the_surrender(new_game, admin_api, db):
    from app.castle import models as cm
    ms = copy.deepcopy(D["initial"]) + [
        {"kind": "control", "space": "puigcerda", "power": "spain", "shape": "hex"},
        {"kind": "control", "space": "lerida", "power": "spain", "shape": "hex"},
        {"kind": "control", "space": "vic", "power": "spain", "shape": "triangle"}]
    g = new_game("tm")
    gid = g["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_board": True, "tm_markers": ms}})
    got = admin_api("GET", f"/games/{gid}").json()["game_variables"]["tm_markers"]
    assert any(m.get("space") == "puigcerda" and m.get("kind") == "control" for m in got)      # before: it says Aragon
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"catalans_surrender": True}})
    gv = admin_api("GET", f"/games/{gid}").json()["game_variables"]
    ctrl = {m["space"] for m in gv["tm_markers"] if m.get("kind") == "control"}
    assert "puigcerda" not in ctrl and "lerida" not in ctrl and "vic" in ctrl
    game = db.get(cm.CastleGame, gid)
    db.refresh(game)
    b = de._TmBoard(game, 1)
    assert b.controller("puigcerda") == "aragon" and b.controller("lerida") == "aragon"
    assert tm_vp._Map(gv, 1).controller("puigcerda") == "aragon"
    # before the surrender a Catalan home space with no marker is still Catalonia's
    assert de._tm_home_now(D["spaces"]["puigcerda"], {}) == "catalonia"

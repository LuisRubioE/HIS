"""TM: leaving a Plague space (castle/games/tm/plague.py; 13.1 of the printed rulebook)."""
import copy

import pytest

from app.castle import models as cm
from app.castle.games.tm import engagement as E
from app.castle.games.tm import plague as P
from tests.conftest import FACTIONS
from tests.test_rules_tm_engagement import D


def test_the_dice_and_what_is_left_to_choose():
    picks = [{"cls": "castile|inf|R", "n": 2}, {"cls": "castile|cav|", "n": 1}, {"item": {"kind": "leader", "id": "x"}}]
    seq = iter([1, 4, 3, 2])
    r = P.roll(picks, lambda why: next(seq))
    assert r["hits"] == 2 and r["leaders_out"] == ["x"]
    assert P.auto_losses(picks, 2) is None                                 # two kinds: the player chooses
    assert P.auto_losses(picks, 3) == [dict(p) for p in picks if p.get("cls")]    # all lost
    assert P.auto_losses([{"cls": "castile|inf|R", "n": 3}], 2) == [{"cls": "castile|inf|R", "n": 2}]
    assert P.auto_losses(picks, 0) == []
    with pytest.raises(E.Refused, match="Choose 2"):
        P.check_losses(picks, [{"cls": "castile|inf|R", "n": 1}], 2)
    P.check_losses(picks, [{"cls": "castile|inf|R", "n": 1}, {"cls": "castile|cav|", "n": 1}], 2)


def _pair():
    """A Castilian space and a Castilian neighbour, as set up."""
    b = E.board({"tm_board": True, "tm_markers": copy.deepcopy(D["initial"])}, 1)
    for s in sorted(D["spaces"]):
        if b.controller(s) != "castile" or not E.fortified({"tm_markers": []}, s):
            continue
        n = next((x for x in E.neighbours(s) if b.controller(x) == "castile" and E.edge(s, x) == "road"), None)
        if n:
            return s, n
    raise AssertionError("no pair")


def test_a_move_out_of_a_plague_space(new_game, admin_api, player_api, db, monkeypatch):
    from app.castle import deck_engine as de
    frm, to = _pair()
    ms = [m for m in copy.deepcopy(D["initial"]) if not (m.get("space") in (frm, to) and m.get("kind") in ("unit", "leader"))]
    ms += [{"kind": "unit", "space": frm, "ctype": "castile.inf.2", "v": 2, "face": "R"},
           {"kind": "unit", "space": frm, "ctype": "castile.cav.2-1", "v": 1},
           {"kind": "status", "space": frm, "type": "plague"}]
    g = new_game("tm")
    gid = g["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": ms}})
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_rules": {"engagement": True, "enforce": False}}})   # not about enforcement
    seq = iter([1, 2, 5])                                                 # two of the three units die

    class R:
        def die(self, sides=6, *, why=""):
            return next(seq)
    monkeypatch.setattr(de, "rng_for", lambda db, game: R())
    spain = player_api(f"p{FACTIONS['tm'].index('spain') + 1}")
    picks = [{"cls": "castile|inf|R", "n": 2}, {"cls": "castile|cav|", "n": 1}]
    r = spain("POST", f"/games/{gid}/tm/move", json={"from": frm, "to": to, "picks": picks}, params={"faction": "spain"}).json()
    assert r["plague"]["hits"] == 2
    busy = spain("POST", f"/games/{gid}/tm/move", json={"from": frm, "to": to, "picks": picks}, params={"faction": "spain"}, ok=False)
    assert busy.status_code == 409
    bad = spain("POST", f"/games/{gid}/tm/plague", json={"losses": [{"cls": "castile|cav|", "n": 2}]},
                params={"faction": "spain"}, ok=False)
    assert bad.status_code == 400
    spain("POST", f"/games/{gid}/tm/plague", json={"losses": [{"cls": "castile|inf|R", "n": 2}]}, params={"faction": "spain"})
    gv = admin_api("GET", f"/games/{gid}").json()["game_variables"]
    assert "tm_plague" not in gv
    here = [m for m in gv["tm_markers"] if m.get("kind") == "unit" and m.get("space") in (frm, to)]
    assert [(m["space"], m["ctype"]) for m in here] == [(to, "castile.cav.2-1")]    # the cavalry got through
    kinds = [r.action_type for r in db.query(cm.CastleActionLog).filter_by(game_id=gid).order_by(cm.CastleActionLog.id)]
    assert "tm_plague_leave" in kinds and "tm_plague_losses" in kinds and "tm_move" in kinds

"""IE: the End Phase's Industrialization step on the server (castle/games/ie/industrialize.py,
deck_engine.ie_industrialize; the rulebook 12.13, 20.6 and 3.3; the IE test table's
answers, 24 November 2026)."""
import copy
import json
import os

import pytest

from app.castle import models as cm
from app.castle.games.ie import industrialize as I
from tests.conftest import FACTIONS

IE_RULES = {"order": "warn"}      # a table that may do these things by hand (tests/test_ie_closed.py: the others may not)

BOARD = json.load(open(os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "castle", "static", "data",
                                    "ie-board.json")))


@pytest.mark.parametrize("pp,expect", [
    ({"uk": 8, "france": 3, "russia": 3, "germany": 0}, {"uk"}),            # tie for second: neither of them
    ({"uk": 8, "france": 5, "russia": 3}, {"uk", "france"}),
    ({"uk": 6, "france": 6, "russia": 3}, {"uk", "france"}),               # tied at the top: the two highest
    ({"uk": 6, "france": 6, "russia": 6}, set()),                          # three at the top: second place tied
    ({"uk": 0, "france": 0}, set()),                                       # no Power Projection, no dominance
    ({"uk": 4}, {"uk"}),
])
def test_who_dominates_power_projection(pp, expect):
    assert I.dominating(pp) == expect


def test_the_roll():
    assert I.roll_one("germany", 2, False, 0, 3)["success"]               # 3 + 2 = 5
    assert not I.roll_one("russia", 2, False, 0, 3)["success"]            # Russia needs 6
    assert I.roll_one("russia", 2, False, 1, 3)["success"]                # + 1 for Power Projection
    assert not I.roll_one("ottoman", 1, False, 0, 4)["success"]           # the Ottoman needs 6 too
    r = I.roll_one("france", 1, True, 0, None)
    assert r["success"] and r["auto"] and r["die"] is None                # the auto chit: no roll


def _setup(new_game, admin_api, db, cps, auto=()):
    g = new_game("ie")
    gid = g["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {
        "ie_board": True, "ie_markers": copy.deepcopy(BOARD["initialMarkers"])}})
    for p in db.query(cm.CastleGamePlayer).filter_by(game_id=gid):
        if p.faction in cps:
            p.extra_state = dict(p.extra_state or {}, industrialization=cps[p.faction],
                                 auto_industrialization=p.faction in auto)
    db.commit()
    return gid


def _industry(admin_api, gid, p):
    ms = admin_api("GET", f"/games/{gid}").json()["game_variables"]["ie_markers"]
    m = next(m for m in ms if m.get("type") == f"{p}_industry")
    return int(m["space"].rsplit(".", 1)[1])


def test_the_button_rolls_for_everyone_once(new_game, admin_api, player_api, db):
    gid = _setup(new_game, admin_api, db, {"germany": 3, "france": 1}, auto=("france",))
    before = {p: _industry(admin_api, gid, p) for p in ("germany", "france")}
    me = player_api(f"p{FACTIONS['ie'].index('germany') + 1}")
    r = me("POST", f"/games/{gid}/ie/industrialize").json()
    res = {x["faction"]: x for x in r["results"]}
    assert set(res) == {"germany", "france"}                                # only those who put CP in
    assert res["france"]["auto"] and res["france"]["success"]
    assert _industry(admin_api, gid, "france") == before["france"] + 1
    g = res["germany"]
    assert g["total"] == g["die"] + 3 + g["bonus"] and g["success"] == (g["total"] >= 5)
    assert _industry(admin_api, gid, "germany") == before["germany"] + (1 if g["success"] else 0)
    ps = {p.faction: p for p in db.query(cm.CastleGamePlayer).filter_by(game_id=gid)}
    for p in ps.values():
        db.refresh(p)
    assert ps["france"].extra_state["auto_industrialization"] is False     # discarded after it worked
    assert bool(ps["germany"].extra_state["auto_industrialization"]) == (not g["success"])
    assert ps["germany"].extra_state["industrialization"] == 0
    again = me("POST", f"/games/{gid}/ie/industrialize", ok=False)
    assert again.status_code == 400 and "already" in again.json()["detail"]


def test_the_top_of_the_track_is_the_limit(new_game, admin_api, db):
    gid = _setup(new_game, admin_api, db, {"russia": 1}, auto=("russia",))
    gv = admin_api("GET", f"/games/{gid}").json()["game_variables"]
    ms = [dict(m, space="pd.russia.industry.6") if m.get("type") == "russia_industry" else m for m in gv["ie_markers"]]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"ie_markers": ms}})
    admin_api("POST", f"/games/{gid}/ie/industrialize")
    assert _industry(admin_api, gid, "russia") == 6


def test_the_turn_advance_runs_it_if_nobody_did(new_game, admin_api, db):
    from app.castle import deck_engine as de
    gid = _setup(new_game, admin_api, db, {"austria": 2})
    game = db.query(cm.CastleGame).get(gid)
    de._ie_reset_turn_tracks(db, game, game.current_turn or 1, None, "system")    # what every turn advance calls
    db.commit()
    rows = [r.action_data for r in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="ie_industrialization_roll").order_by(cm.CastleActionLog.id)]
    assert len(rows) == 1 and rows[0]["faction"] == "austria" and rows[0]["reason"] == "turn_advance"
    db.refresh(game)
    assert game.game_variables["ie_industrialized_turn"] == (game.current_turn or 1)
    austria = db.query(cm.CastleGamePlayer).filter_by(game_id=gid, faction="austria").one()
    assert austria.extra_state["industrialization"] == 0


def test_the_power_projection_flashpoint_gives_no_cards():
    """3.3: dominating Power Projection is +1 on industrialization, never a card;
    its tokens have no "+1 Card" back (the Vassal art pairs it with one)."""
    import json
    import os
    from app.castle import hand_sizes as HS
    path = os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "castle", "static", "data", "ie-board.json")
    pieces = json.load(open(path, encoding="utf-8"))["pieces"]
    for t in ("fp_power_projection_1", "fp_power_projection_2"):
        assert len(pieces[t]["faces"]) == 1 and t not in HS._FP_CARDS

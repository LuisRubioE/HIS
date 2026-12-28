"""IE Prep Phase discard for stability (10.4), on the server
(castle/games/ie/prep.py; Phase 2, PR 3). Until now the page did it in three
separate writes (ie-map.js prepDiscard); a failure between them lost the card
for nothing. One server action now, refused before any card is lost when it
would gain nothing."""
import copy
import json
import os

from app.castle import models as cm
from app.castle.games.ie import prep as P
from tests.conftest import FACTIONS


def _initial():
    path = os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "castle", "static", "data", "ie-board.json")
    return copy.deepcopy(json.load(open(path))["initialMarkers"])


def _stab(gv, p):
    return next(m["space"] for m in gv["ie_markers"] if m.get("type") == f"{p}_stability")


def test_plus_one_stability_once_a_turn():
    gv = {"ie_board": True, "ie_markers": _initial()}
    assert P.problem(gv, "france", "stab", 2) is None
    new, j = P.apply(gv, "france", "stab", 2)
    assert _stab(new, "france") == "pd.france.stability.4" and (j["from"], j["to"]) == (3, 4)
    assert new["ie_prep_stability"] == {"2": ["france"]}
    assert P.problem(new, "france", "stab", 2) == "Already done this Prep Phase"
    assert P.problem(new, "france", "stab", 3) is None and P.problem(new, "russia", "stab", 2) is None
    assert _stab(gv, "france") == "pd.france.stability.3"            # the given variables are untouched


def test_nothing_to_gain_is_refused_before_a_card_is_lost():
    gv = {"ie_markers": _initial()}
    m = next(x for x in gv["ie_markers"] if x.get("type") == "austria_stability")
    m["space"] = "pd.austria.stability.6"
    assert P.problem(gv, "austria", "stab", 1).startswith("Stability is at 6")
    assert P.problem(gv, "uk", "india", 1).startswith("India is stable already")   # stable at the start
    next(x for x in gv["ie_markers"] if x.get("type") == "uk_india")["face"] = 1
    assert P.problem(gv, "uk", "india", 1) is None
    new, _ = P.apply(gv, "uk", "india", 1)
    assert "face" not in next(x for x in new["ie_markers"] if x.get("type") == "uk_india")
    assert P.problem(gv, "france", "india", 1) == "Only the UK flips India"
    assert P.problem({}, "france", "stab", 1) == "The map is not set up yet"


def test_the_route_discards_and_moves_the_marker_together(new_game, admin_api, player_api, db):
    g = new_game("ie")
    gid = g["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"ie_board": True, "ie_markers": _initial()}})
    me = FACTIONS["ie"][0]
    api = player_api("p1")
    hand_before = len(api("GET", f"/games/{gid}/hand", params={"faction": me}).json())
    r = api("POST", f"/games/{gid}/ie/prep-discard", json={"kind": "stab"}, params={"faction": me}).json()
    assert (r["from"], r["to"]) == (3, 4) and r["card_name"]
    assert len(api("GET", f"/games/{gid}/hand", params={"faction": me}).json()) == hand_before - 1
    db.expire_all()
    gv = db.get(cm.CastleGame, gid).game_variables
    assert _stab(gv, me).endswith(".4") and me in next(iter(gv["ie_prep_stability"].values()))
    types = [e.action_type for e in db.query(cm.CastleActionLog).filter_by(game_id=gid).order_by(cm.CastleActionLog.id)]
    assert types.count("random_discard") == 1 and types.count("ie_prep_discard") == 1
    again = api("POST", f"/games/{gid}/ie/prep-discard", json={"kind": "stab"}, params={"faction": me}, ok=False)
    assert again.status_code == 400 and "Already done" in again.text
    assert len(api("GET", f"/games/{gid}/hand", params={"faction": me}).json()) == hand_before - 1   # no card lost
    # the moderator plays no faction
    assert admin_api("POST", f"/games/{gid}/ie/prep-discard", json={"kind": "stab"}, ok=False).status_code == 403

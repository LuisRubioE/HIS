"""The dice tray for IE (22 Dec 2026): GET /games/{id}/last-roll gives the latest rolls of
an IE game, dice only: the rules' own ("IE 20.6 Industrialization: germany") and the free
dice roller's, grouped by what they were rolled for. TM keeps its own route."""
from app.castle import models as cm
from tests.conftest import FACTIONS
from tests.test_ie_industrialize import _setup

IE_RULES = {"order": "warn"}      # a table that may do these things by hand (tests/test_ie_closed.py: the others may not)


def _seat(f):
    return f"p{FACTIONS['ie'].index(f) + 1}"


def test_the_free_dice_roller_shows_in_the_tray(new_game, player_api):
    gid = new_game("ie")["id"]
    me = player_api(_seat("germany"))
    assert me("GET", f"/games/{gid}/last-roll").json()["rolls"] == []
    r = me("POST", f"/games/{gid}/dice", json={"sides": 6, "count": 2, "comment": "Avoid battle"}).json()
    rolls = me("GET", f"/games/{gid}/last-roll").json()["rolls"]
    assert len(rolls) == 1
    g = rolls[0]["groups"]
    assert g == [{"why": "Avoid battle", "dice": r["results"]}]          # the dice the roller gave
    assert rolls[0]["by"] and rolls[0]["log_from"]
    # another die: newest first, and its sides said when not 6
    r8 = me("POST", f"/games/{gid}/dice", json={"sides": 8, "count": 1}).json()
    rolls = me("GET", f"/games/{gid}/last-roll").json()["rolls"]
    assert rolls[0]["groups"] == [{"why": "dice roll", "dice": r8["results"], "sides": 8}]
    assert len(rolls) == 2


def test_the_rules_dice_show_in_the_tray(new_game, admin_api, player_api, db):
    gid = _setup(new_game, admin_api, db, {"germany": 3})
    me = player_api(_seat("germany"))
    res = {x["faction"]: x for x in me("POST", f"/games/{gid}/ie/industrialize").json()["results"]}
    rolls = me("GET", f"/games/{gid}/last-roll").json()["rolls"]
    assert rolls, "the Industrialization rolled a die"
    g = rolls[0]["groups"][0]
    assert g["why"].startswith("IE 20.6 Industrialization") and g["dice"] == [res["germany"]["die"]]
    # the journal shows the same die
    j = [x.action_data for x in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="ie_industrialization_roll").order_by(cm.CastleActionLog.id)]
    assert j[-1]["die"] == g["dice"][0]


def test_only_the_players_and_only_games_with_a_tray(new_game, player_api, admin_api):
    gid = new_game("ie")["id"]                                            # p1..p6 and the moderator
    assert player_api("p7")("GET", f"/games/{gid}/last-roll", ok=False).status_code == 403
    vq = new_game("vq")["id"]
    assert admin_api("GET", f"/games/{vq}/last-roll", ok=False).status_code == 400
    # TM answers on both routes the same
    tm = new_game("tm")["id"]
    assert admin_api("GET", f"/games/{tm}/last-roll").json() == admin_api("GET", f"/games/{tm}/tm/last-roll").json()

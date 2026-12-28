"""TM dice tray (22 Dec 2026): the latest rolls of the game, dice only, grouped by what
they were rolled for (GET /games/{id}/tm/last-roll)."""
import copy

from app.castle.games.tm import engagement as E
from tests.conftest import FACTIONS
from tests.test_rules_tm_engagement import D


def test_the_last_roll_shows_the_dice_of_an_avoid_battle(new_game, admin_api, player_api, db):
    frm, to = "trujillo", "seville"                       # the 1470 set-up: Portugal and Castile at war
    gv = {"tm_board": True, "tm_markers": copy.deepcopy(D["initial"]), "tm_rules": {"engagement": True, "enforce": False}}
    gid = new_game("tm")["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": gv})
    portugal = player_api(f"p{FACTIONS['tm'].index('portugal') + 1}")
    spain = player_api(f"p{FACTIONS['tm'].index('spain') + 1}")
    before = portugal("GET", f"/games/{gid}/tm/last-roll").json()["rolls"]
    r = portugal("POST", f"/games/{gid}/tm/move", json={"from": frm, "to": to, "picks": E.picks_of(gv, frm, ["portugal"])},
                 params={"faction": "portugal"}).json()
    dest = r["engagement"]["pending"]["destinations"][0]
    spain("POST", f"/games/{gid}/tm/engagement", json={"action": "avoid", "data": {"to": dest}}, params={"faction": "spain"})
    rolls = portugal("GET", f"/games/{gid}/tm/last-roll").json()["rolls"]
    assert rolls, "the avoid battle rolled two dice"
    g = rolls[0]["groups"][0]
    assert g["why"].startswith("TM 13.3 avoid battle") and len(g["dice"]) == 2 and all(1 <= d <= 6 for d in g["dice"])
    assert rolls[0]["log_from"] and rolls[0]["by"]
    # the dice are those the journal shows
    from app.castle import models as cm
    j = [x.action_data for x in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_engage_avoid").order_by(cm.CastleActionLog.id)]
    assert j and j[-1]["dice"] == g["dice"]

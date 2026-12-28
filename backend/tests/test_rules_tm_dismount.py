"""TM: dismounting cavalry (castle/games/tm/dismount.py; 5.3 and 15.1 steps 3 and 4
of the printed rulebook; the owner's request, 30 November 2026)."""
import copy

import pytest

from app.castle import models as cm
from app.castle.games.tm import dismount as Dm
from app.castle.games.tm import engagement as E
from app.castle.games.tm import sieges as SG
from tests.conftest import FACTIONS
from tests.test_rules_tm_engagement import D, _board


def _toledo(*units):
    gv = _board()
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("space") == "toledo" and m.get("kind") == "unit")] \
        + [dict(u, kind="unit", space="toledo") for u in units]
    return gv


def _n(gv, sid, cls):
    from app.castle.games.tm import spring as sp
    return sum(int(m.get("v") or 0) for m in gv["tm_markers"] if m.get("kind") == "unit" and m.get("space") == sid
               and sp._cls(m) == cls)


def test_cavalry_become_regulars_of_the_same_power():
    gv = _toledo({"ctype": "aragon.cav.2-1", "v": 2}, {"ctype": "aragon.art.2-1", "v": 1})
    new, res = Dm.dismount(gv, "toledo", "aragon", 2)
    assert _n(new, "toledo", "aragon|cav|") == 0 and _n(new, "toledo", "aragon|inf|R") == 2
    assert _n(new, "toledo", "aragon|art|") == 1 and res == {"place": res["place"], "power": "aragon", "n": 2}
    new, _ = Dm.dismount(gv, "toledo", "aragon", 1)                  # one of the two: change made from the pool
    assert _n(new, "toledo", "aragon|cav|") == 1 and _n(new, "toledo", "aragon|inf|R") == 1
    with pytest.raises(E.Refused, match="only 2 cavalry"):
        Dm.dismount(gv, "toledo", "aragon", 3)


def test_the_formation_after_dismounting():
    picks = [{"cls": "aragon|cav|", "n": 2}, {"cls": "aragon|art|", "n": 1}]
    assert Dm.convert_picks(picks, "aragon", 2) == [{"cls": "aragon|art|", "n": 1}, {"cls": "aragon|inf|R", "n": 2}]
    assert Dm.convert_picks(picks + [{"cls": "aragon|inf|R", "n": 1}], "aragon", 1) == [
        {"cls": "aragon|cav|", "n": 1}, {"cls": "aragon|art|", "n": 1}, {"cls": "aragon|inf|R", "n": 2}]


def test_the_assaulting_stack_dismounts_only_in_the_dialog():
    gv = _toledo({"ctype": "aragon.cav.2-1", "v": 2})
    gv["tm_engagement"] = {"id": 1, "kind": "assault", "from": "toledo", "to": "toledo", "powers": ["aragon"], "step": "a_rains"}
    with pytest.raises(E.Refused, match="assault's dialog"):
        Dm.dismount(gv, "toledo", "aragon", 1)


def test_the_assault_counts_the_dismounted_cavalry(new_game, admin_api, player_api, db):
    """Toledo, the staging report: siege artillery and two cavalry; dismounted, the
    two cavalry roll a die each against the empty fortification (15.1 step 3)."""
    gv = _toledo({"ctype": "aragon.cav.2-1", "v": 2}, {"ctype": "aragon.art.2-1", "v": 1})
    gv["tm_markers"] = copy.deepcopy(D["initial"])
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("space") == "toledo" and m.get("kind") in ("unit", "leader"))] + [
        {"kind": "unit", "space": "toledo", "ctype": "aragon.cav.2-1", "v": 2},
        {"kind": "unit", "space": "toledo", "ctype": "aragon.art.2-1", "v": 1}]
    gv, _ = SG.begin(gv, 1, "toledo", "spain")
    g = new_game("tm")
    gid = g["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {k: v for k, v in gv.items() if k != "tm_window_cfg"}})
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_rules": {"engagement": True, "enforce": False}}})   # not about enforcement
    spain = player_api(f"p{FACTIONS['tm'].index('spain') + 1}")
    too_many = spain("POST", f"/games/{gid}/tm/assault", params={"faction": "spain"}, ok=False, json={
        "space": "toledo", "picks": [{"cls": "aragon|cav|", "n": 2}, {"cls": "aragon|art|", "n": 1}], "dismount": {"aragon": 3}})
    assert too_many.status_code == 400
    spain("POST", f"/games/{gid}/tm/assault", params={"faction": "spain"}, json={
        "space": "toledo", "picks": [{"cls": "aragon|cav|", "n": 2}, {"cls": "aragon|art|", "n": 1}], "dismount": {"aragon": 2}})
    after = admin_api("GET", f"/games/{gid}").json()["game_variables"]
    assert _n(after, "toledo", "aragon|cav|") == 0 and _n(after, "toledo", "aragon|inf|R") == 2
    picks = after["tm_engagement"]["picks"]
    assert {"cls": "aragon|inf|R", "n": 2} in picks and not any(p.get("cls") == "aragon|cav|" for p in picks)
    from app.castle.games.tm import assault as A
    f = A.counts(after, "toledo", picks, ["aragon"])
    assert A.attacker_dice(f, False, []) >= 2 + 2                     # 2 infantry + 2 for the siege artillery
    log = [r.action_data for r in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_dismount").order_by(cm.CastleActionLog.id)]
    assert log == [{"place": log[0]["place"], "power": "aragon", "n": 2, "why": "assault"}]


def test_the_dismount_route(new_game, admin_api, player_api, db):
    gv = _toledo({"ctype": "aragon.cav.2-1", "v": 2})
    gv["tm_markers"] = copy.deepcopy(D["initial"]) + [{"kind": "unit", "space": "zaragoza", "ctype": "aragon.cav.2-1", "v": 2}]
    g = new_game("tm")
    gid = g["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_board": True, "tm_markers": gv["tm_markers"]}})
    portugal = player_api(f"p{FACTIONS['tm'].index('portugal') + 1}")
    bad = portugal("POST", f"/games/{gid}/tm/dismount", json={"space": "zaragoza", "power": "aragon", "n": 1},
                   params={"faction": "portugal"}, ok=False)
    assert bad.status_code == 403
    spain = player_api(f"p{FACTIONS['tm'].index('spain') + 1}")
    r = spain("POST", f"/games/{gid}/tm/dismount", json={"space": "zaragoza", "power": "aragon", "n": 1},
              params={"faction": "spain"}).json()
    assert r["n"] == 1

"""Imperial Elegy with everything automatic (30 Dec 2026): sequence.closed. Only the moderator does
things by hand: a player's hand edits of the board and of the game's values, the CP counters, the
draws, gifts and discards, the combat technology, the lasting events, the detonation and the End
Phase's buttons are refused, as in TM. The game under way that has not the feature "board", the
table in "warn" and the one without the sequence stay as they were; the actions go on."""
import copy

import pytest
from sqlalchemy.orm.attributes import flag_modified

from app.castle import models as cm
from app.castle.games.ie import sequence as S

POWERS = list(S.ORDER)
SEAT = {f: f"p{i + 1}" for i, f in enumerate(POWERS)}


@pytest.fixture
def table(new_game, admin_api, player_api, db):
    gid = new_game("ie")["id"]

    class T:
        id = gid

        def gv(self, **kw):
            db.expire_all()
            g = db.get(cm.CastleGame, gid)
            if kw:
                g.game_variables = dict(g.game_variables, **kw)
                flag_modified(g, "game_variables")
                db.commit()
            return copy.deepcopy(g.game_variables)

        def post(self, who, path, body=None):
            api, f = (admin_api, "moderator") if who == "moderator" else (player_api(SEAT[who]), who)
            return api("POST", f"/games/{gid}/{path}", params={"faction": f}, json=body or {}, ok=False)

        def patch(self, who, **body):
            api, f = (admin_api, "moderator") if who == "moderator" else (player_api(SEAT[who]), who)
            return api("PATCH", f"/games/{gid}/variables", params={"faction": f}, json=body, ok=False)

        def edit(self, who):
            base = self.gv()["ie_markers"]
            return self.patch(who, game_variables={"ie_markers": base[1:]}, base={"ie_markers": base})
    return T()


def test_what_closes_a_game():
    gv = {"ie_seq": S.fresh(1, "action"), "ie_auto": list(S.AUTO), "ie_rules": dict(S.NEW_RULES),
          "ie_board": True, "ie_markers": []}
    assert S.closed(gv) and S.closed(dict(gv, great_war=True))
    assert not S.closed(dict(gv, ie_rules={"order": "warn"})) and not S.closed(dict(gv, ie_rules=None))
    assert not S.closed(dict(gv, ie_board=False))                           # the map is not in use
    assert not S.closed({k: v for k, v in gv.items() if k != "ie_seq"}) and not S.closed(None)
    for x in S.AUTO:                                                        # something is still by hand
        assert not S.closed(dict(gv, ie_auto=[y for y in S.AUTO if y != x])), x


def test_a_player_changes_nothing_by_hand(table):
    before = table.gv()
    assert S.closed(before)
    assert table.edit("uk").status_code == 403
    r = table.patch("uk", game_variables={"ie_machine_guns": True})
    assert r.status_code == 403 and "ask the moderator" in r.json()["detail"]
    assert table.patch("uk", vp={"uk": 30}, vp_absolute=True).status_code == 403
    assert table.patch("uk", hand_sizes={"uk": 9}).status_code == 403
    # what a page sends back unchanged is no edit
    assert table.patch("uk", game_variables={"ie_board": True}).status_code == 200
    for path, body in (("ie/chain/add", {"faction": "uk", "cp": 2}), ("ie/chain/clear", {"faction": "uk"}),
                       ("ie/industrialization", {"faction": "uk", "delta": 3}), ("ie/industrialize", {}),
                       ("ie/end-phase-steps", {}), ("ie/alliance-resolution", {"reason": "end_phase"}),
                       ("ie/alliance-resolution", {"reason": "shifting_alliances"}),
                       ("ie/auto-industrialization", {"faction": "uk", "on": True}),
                       ("ie/combat-tech", {"machine_guns": True}), ("ie/effects", {"key": "x", "on": True}),
                       ("ie/detonate-war", {}), ("ie/land-battle/declare", {"extra": 2}), ("ie/naval-battle/answer", {"extra": -1}),
                       ("draw", {"deck_type": "main"}), ("cards/give", {"to_faction": "france", "random": True}),
                       ("cards/random-discard", {"deck_type": "main"}), ("actions", {"action_type": "note", "action_data": {}})):
        r = table.post("uk", path, body)
        assert r.status_code == 403, (path, r.status_code, r.text)
        assert "only the moderator" in r.json()["detail"], path
    now = table.gv()
    assert {k: now.get(k) for k in before} == before and not now.get("great_war")


def test_his_cards_leave_the_hand_only_by_the_rules(table, player_api, admin_api):
    uk = player_api(SEAT["uk"])
    hand = [c for c in uk("GET", f"/games/{table.id}/hand", params={"faction": "uk"}).json() if c["state"] == "in_hand"]
    plain = next(c for c in hand if not c["card"]["is_home_card"])
    home = next(c for c in hand if c["card"]["is_home_card"])
    for path, body in ((f"cards/{plain['id']}/discard-hand", {}), (f"cards/{home['id']}/secret-discard", {}),
                       (f"cards/{plain['id']}/return-to-deck", {}), (f"cards/{plain['id']}/retrieve", {}),
                       (f"cards/{plain['id']}/take-to-hand", {}),
                       ("cards/give", {"instance_id": plain["id"], "to_faction": "france"})):
        r = table.post("uk", path, body)
        assert r.status_code == 403, (path, r.status_code, r.text)
    after = [c["id"] for c in uk("GET", f"/games/{table.id}/hand", params={"faction": "uk"}).json() if c["state"] == "in_hand"]
    assert after == [c["id"] for c in hand]


def test_the_moderator_keeps_everything(table):
    n = len(table.gv()["ie_markers"])
    assert table.edit("moderator").status_code == 200 and len(table.gv()["ie_markers"]) == n - 1
    assert table.patch("moderator", game_variables={"ie_machine_guns": True}).status_code == 200
    assert table.patch("moderator", vp={"uk": 21}, vp_absolute=True).status_code == 200
    assert table.post("moderator", "ie/combat-tech", {"machine_guns": False}).status_code == 200
    assert table.post("moderator", "ie/detonate-war").status_code == 200 and table.gv()["great_war"]
    assert table.edit("france").status_code == 403                          # the Great War included
    assert table.edit("moderator").status_code == 200


@pytest.mark.parametrize("how", ["no_board_feature", "warn", "no_sequence"])
def test_the_other_games_stay_as_they_were(table, how):
    gv = table.gv()
    if how == "no_board_feature":                    # a game that had the sequence before 30 Dec 2026
        table.gv(ie_auto=[x for x in S.AUTO if x != "board"])
    elif how == "warn":
        table.gv(ie_rules=dict(gv["ie_rules"], order="warn"))
    else:
        table.gv(ie_seq=None)
    n = len(gv["ie_markers"])
    assert table.edit("uk").status_code == 200 and len(table.gv()["ie_markers"]) == n - 1
    assert table.post("uk", "ie/combat-tech", {"machine_guns": True}).status_code == 200
    assert table.post("uk", "ie/chain/add", {"faction": "uk", "cp": 2}).status_code == 200


def test_the_moderator_closes_an_older_game_and_opens_it_again(table, admin_api):
    table.gv(ie_auto=[x for x in S.AUTO if x != "board"])
    assert not S.closed(table.gv())
    sw = lambda **rules: admin_api("POST", f"/games/{table.id}/ie/seq/switch", json={"rules": rules})
    sw(auto=list(S.AUTO))
    assert S.closed(table.gv()) and table.edit("uk").status_code == 403
    sw(order="warn")
    assert table.edit("uk").status_code == 200


def test_the_page_reads_the_same_list():
    import pathlib
    import re
    js = (pathlib.Path(__file__).parents[2] / "frontend/castle/static/js/ie-map.js").read_text()
    assert re.findall(r"'(\w+)'", re.search(r"IE_AUTO = \[(.*?)\]", js).group(1)) == list(S.AUTO)
    panel = (pathlib.Path(__file__).parents[2] / "frontend/castle/static/js/ie-impulse.js").read_text()
    assert all(re.search(rf"\['{x}', '", panel) for x in S.AUTO)

"""IE: what playing on the real page found (24 Dec 2026): the Home Card still to be chosen, the
Prep Phase's discard once it is over, what the End Phase asks for in the sequence panel, and
names instead of ids in what the page says."""
import copy
import json
import os
import re
import shutil
import subprocess

import pytest

from app.castle import models as cm
from app.castle.games.ie import sequence as S
from app.castle.games.ie import sequence_db as DB
from app.castle.games.ie import wait_who as W
from tests.test_ie_enforce_defaults import POWERS, SEAT, _action_game, _gv, _store, _warnings
from tests.test_ie_play_findings import BOARD, _map


def _menu(api, gid, f):
    return api("GET", f"/games/{gid}/ie/impulse/menu", params={"faction": f}).json()


def _rules(db, gid, mode):
    gv = _gv(db, gid)
    gv["ie_rules"] = {**(gv.get("ie_rules") or {}), "order": mode}
    _store(db, gid, gv)


# ── 11.2: the Home Card kept comes before any Home Card played ───────────────

def test_a_home_card_waits_for_the_choice_even_when_its_event_is_a_response():
    class Card:
        def __init__(self, home):
            self.is_home_card, self.deck_type = home, "home" if home else "main"
            self.card_natural_id, self.name, self.game_type_code = "IE-003", "X", "ie"
            self.card_type = "home" if home else "response"
    out = DB.home_card_problems(Card(True), "uk", ["uk"])
    assert [p["rule"] for p in out] == ["11.2"] and not out[0].get("hard")       # soft: a table may let it pass
    assert DB.home_card_problems(Card(True), "uk", ["france"]) == []
    assert DB.home_card_problems(Card(False), "uk", ["uk"]) == []


# ── 10.4: the Prep Phase's discard ───────────────────────────────────────────

@pytest.mark.parametrize("mode", ["enforce", "warn"])
def test_the_prep_discard_once_the_diplomacy_is_over(new_game, admin_api, player_api, db, mode):
    gid = _action_game(new_game, admin_api, player_api)
    _map(db, gid)
    _rules(db, gid, mode)
    api = player_api(SEAT["france"])
    before = len(api("GET", f"/games/{gid}/hand", params={"faction": "france"}).json())
    r = api("POST", f"/games/{gid}/ie/prep-discard", json={"kind": "stab"}, params={"faction": "france"}, ok=False)
    left = len(api("GET", f"/games/{gid}/hand", params={"faction": "france"}).json())
    if mode == "enforce":
        assert r.status_code == 400 and "The Prep Phase is over" in r.text and left == before     # no card lost
    else:
        assert r.status_code == 200 and left == before - 1
        assert any("The Prep Phase is over" in w for w in _warnings(db, gid))


def test_the_prep_discard_in_its_phase_and_the_moderators(new_game, admin_api, player_api, db):
    gid = new_game("ie")["id"]
    game = db.get(cm.CastleGame, gid)
    assert DB.prep_verdict(db, game, None) == (None, [])                          # the Diplomacy is still open
    gid = _action_game(new_game, admin_api, player_api)
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    uid = {p.faction: p.user_id for p in game.players}
    assert DB.prep_verdict(db, game, uid["france"])[0]
    why, notes = DB.prep_verdict(db, game, uid["moderator"])                      # never refused
    assert why is None and notes


# ── 20.1 and 2.4.1: the End Phase asks in the sequence panel ─────────────────

def test_the_end_phase_asks_for_militarism_with_ones_own_forts(new_game, admin_api, player_api, db):
    gid = _action_game(new_game, admin_api, player_api)
    _map(db, gid)
    assert not _menu(player_api(SEAT["germany"]), gid, "germany").get("militarism")      # the Action Phase goes on
    for p in db.get(cm.CastleGame, gid).players:
        if p.faction in POWERS:
            p.passed_current_turn = True
    db.commit()
    from app.castle.games.ie import end_phase as EP
    seen = 0
    for f in POWERS:
        asks = _menu(player_api(SEAT[f]), gid, f)
        opts = asks["militarism"]["options"]
        assert opts[0]["kind"] == "army" and asks["militarism"]["chosen"] is None
        ms = _gv(db, gid)["ie_markers"]
        for o in opts[1:]:
            seen += 1
            assert EP.militarism_problem(ms, f, {"kind": "fort", "space": o["space"]}) is None
            assert o["label"].startswith("Maintain the fort in ") and o["space"] not in o["label"]
    assert seen
    assert player_api(SEAT["france"])("POST", f"/games/{gid}/ie/militarism", json={"kind": "army"},
                                      params={"faction": "france"}, ok=False).status_code == 200
    asks = _menu(player_api(SEAT["france"]), gid, "france")
    assert asks["militarism"]["chosen"]["kind"] == "army"


# ── names, not ids ───────────────────────────────────────────────────────────

class _G:
    def __init__(self, gv):
        self.game_variables, self.game_type_code, self.status, self.current_turn, self.players = gv, "ie", "active", 1, []


def test_a_waiting_battle_says_where_and_for_what():
    for key, box in (("ie_battle", {"step": "att", "att": "berlin", "dfn": "north_atlantic", "attacker": "germany",
                                    "defender": "france"}),
                     ("ie_naval", {"step": "decl_att", "space": "north_atlantic", "waiting": "germany",
                                   "attacker": "germany", "defender": "france"})):
        w = W.battle(_G({key: box}), "x")
        if w is None:
            continue
        assert "north_atlantic" not in w["what"] and "North Atlantic" in w["what"] and "declaration" in w["what"], w
        assert "decl_" not in w["what"] and "(att," not in w["what"]


def test_every_step_of_a_battle_has_its_words():
    here = os.path.join(os.path.dirname(W.__file__), "naval_db.py")
    steps = set(re.findall(r'st\["step"\] = "([a-z_]+)"', open(here).read())) - {"done"}
    assert steps and steps <= set(W.NAVAL_STEP), steps - set(W.NAVAL_STEP)


def test_the_pages_names_of_units_and_places_are_the_maps(tmp_path):
    """ie-journal.js keeps them in short tables (the journal and the dice tray have no map at hand)."""
    if not shutil.which("node"):
        pytest.skip("node is not here")
    src = open(os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "castle", "static", "js", "ie-journal.js")).read()
    (tmp_path / "j.mjs").write_text(re.sub(r"^import .*$", "const impulseSummary = 0;", src, flags=re.M))
    units = {k: p["name"] for k, p in BOARD["pieces"].items() if p.get("group") in ("army", "ec", "ef", "naval")}
    places = {s["id"]: s["name"] for s in BOARD["spaces"] + BOARD["seas"]}
    (tmp_path / "t.mjs").write_text(
        "import * as m from './j.mjs';\nconst u = %s, p = %s;\nconsole.log(JSON.stringify([Object.keys(u).map(k => m.ieUnitName(k)),"
        " Object.keys(p).map(k => m.iePlaceName(k))]));" % (json.dumps(units), json.dumps(places)))
    out = json.loads(subprocess.run(["node", str(tmp_path / "t.mjs")], capture_output=True, check=True, timeout=60).stdout)
    assert out == [list(units.values()), list(places.values())] and len(units) > 150

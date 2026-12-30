"""IE: the events whose effect lasts (castle/games/ie/effects.py): switched on by
the card's event or by hand, for the game, the turn or two turns; applied where
the server resolves the step (battles, Industrialization, manpower)."""
import copy
import json
import os

from app.castle import deck_engine as de
from app.castle import models as cm
from app.castle.games.ie import effects as E
from app.castle.games.ie import end_phase as EP
from tests.conftest import FACTIONS

IE_RULES = {"order": "warn"}      # a table that may do these things by hand (tests/test_ie_closed.py: the others may not)

BOARD = json.load(open(os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "castle", "static", "data",
                                    "ie-board.json")))
ARMY = lambda t, sp, face=0: {"kind": "piece", "type": t, "space": sp, "face": face}


def _ms(*units):
    groups = BOARD["pieces"]
    ms = [copy.deepcopy(m) for m in BOARD["initialMarkers"]
          if (groups.get(m["type"]) or {}).get("group") not in ("army", "ec", "ef")]
    return ms + [dict(u) for u in units]


def _setup(new_game, admin_api, ms=None, **gv):
    gid = new_game("ie")["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": dict(
        {"ie_board": True, "ie_markers": ms if ms is not None else copy.deepcopy(BOARD["initialMarkers"])}, **gv)})
    return gid


def _api(player_api, faction):
    return player_api(f"p{FACTIONS['ie'].index(faction) + 1}")


# ── the pure rules ───────────────────────────────────────────────────────────

def test_spans():
    gv = {}
    E.set_effect(gv, "dreyfus_affair", True, 3)
    E.set_effect(gv, "naval_arms_race", True, 3, "uk")
    E.set_effect(gv, "nicholas_ii", True, 3)
    assert [E.active(gv, "dreyfus_affair", t) for t in (3, 4)] == [True, False]        # the rest of the turn
    assert [E.active(gv, "naval_arms_race", t) for t in (3, 4, 5)] == [True, True, False]  # this turn and next
    assert all(E.active(gv, "nicholas_ii", t) for t in (3, 4, 9))                       # the rest of the game
    E.set_effect(gv, "machine_guns", True, 2)
    assert gv["ie_machine_guns"] is True                                                # what the battles read
    E.set_effect(gv, "machine_guns", False, 2)
    assert gv["ie_machine_guns"] is False and "machine_guns" not in gv["ie_effects"]


def test_battle_modifiers_and_the_great_war():
    gv = {}
    E.set_effect(gv, "prussian_military_tradition", True, 2)
    E.set_effect(gv, "dreyfus_affair", True, 2)
    m = E.battle_modifiers(gv, 2, "germany", {"germany"}, {"france"})
    assert m == {"att": [("Prussian Military Tradition", 1)], "def": [("Dreyfus Affair", -1)]}
    assert E.battle_modifiers(gv, 2, "france", {"france"}, {"germany"}) == {"att": [("Dreyfus Affair", -1)], "def": []}
    assert E.battle_modifiers(gv, 3, "germany", {"germany"}, {"france"}) == {"att": [], "def": []}   # next turn
    assert E.battle_modifiers(dict(gv, great_war=True), 2, "germany", {"germany"}, {"france"}) == {"att": [], "def": []}


def test_the_young_turks_add_to_turkish_manpower():
    board = {"cell_ids": []}
    counts = {p: {"t": 3, "c": 0} for p in EP.IE_PLAYERS}
    ms = copy.deepcopy(BOARD["initialMarkers"])
    plain = EP.manpower(ms, board, counts, {})
    gv = {}
    E.set_effect(gv, "young_turks", True, 6)
    more = EP.manpower(ms, board, counts, {}, E.manpower_bonus(gv))
    assert more["ottoman_manpower"]["value"] == plain["ottoman_manpower"]["value"] + 1
    assert "Young Turks" in more["ottoman_manpower"]["why"]
    assert more["germany_manpower"] == plain["germany_manpower"]


def test_one_switch_per_card():
    """The ids and names checked against the IE card list (Drive, 7 December 2026)."""
    ids = {e["card"] for e in E.EFFECTS}
    assert len(ids) == len(E.EFFECTS)
    assert {"IE-080", "IE-091"} <= ids                                    # Machine Guns, Hydraulic Recoil


# ── the database ─────────────────────────────────────────────────────────────

def test_playing_the_event_switches_it_on(new_game, admin_api, db):
    gid = _setup(new_game, admin_api)
    game = db.query(cm.CastleGame).get(gid)
    card = cm.CastleCard(game_type_code="ie", card_natural_id="IE-075", name="Second Industrial Revolution",
                         deck_type="main", ops_value=4)
    de.ie_effect_from_card(db, game, card, "uk", 1, None, "t")
    db.commit()
    v = {e["key"]: e for e in admin_api("GET", f"/games/{gid}/ie/effects").json()["effects"]}
    assert v["second_industrial_revolution"]["on"] and v["second_industrial_revolution"]["by"] == "uk"
    assert not v["machine_guns"]["on"]
    log = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="toggle_auto_activated").one()
    assert log.action_data["toggle"] == "second_industrial_revolution"
    other = cm.CastleCard(game_type_code="ie", card_natural_id="IE-001", name="Not lasting", deck_type="main")
    de.ie_effect_from_card(db, game, other, "uk", 1, None, "t")             # nothing to switch


def test_a_player_switches_one_by_hand_and_machine_guns_reach_the_battle(new_game, admin_api, player_api):
    gid = _setup(new_game, admin_api)
    fr = _api(player_api, "france")
    v = fr("POST", f"/games/{gid}/ie/effects", json={"key": "machine_guns", "on": True}).json()["effects"]
    assert next(e for e in v if e["key"] == "machine_guns")["on"]
    gv = admin_api("GET", f"/games/{gid}").json()["game_variables"]
    assert gv["ie_machine_guns"] is True                                  # the battles' switch
    # the old Machine Guns / Hydraulic Recoil checkboxes stay in step
    fr("POST", f"/games/{gid}/ie/combat-tech", json={"hydraulic_recoil": True})
    v = {e["key"]: e for e in admin_api("GET", f"/games/{gid}/ie/effects").json()["effects"]}
    assert v["hydraulic_recoil"]["on"] and v["machine_guns"]["on"]
    bad = fr("POST", f"/games/{gid}/ie/effects", json={"key": "nope", "on": True}, ok=False)
    assert bad.status_code == 400
    fr("POST", f"/games/{gid}/ie/effects", json={"key": "machine_guns", "on": False})
    assert admin_api("GET", f"/games/{gid}").json()["game_variables"]["ie_machine_guns"] is False


def test_prussian_military_tradition_in_a_land_battle(new_game, admin_api, player_api):
    gid = _setup(new_game, admin_api, _ms(ARMY("germany_army_1", "berlin"), ARMY("m_saxony_army", "saxony")))
    ge = _api(player_api, "germany")
    ge("POST", f"/games/{gid}/ie/effects", json={"key": "prussian_military_tradition", "on": True, "power": "germany"})
    # at peace: the moderator starts it (12.16 refuses the player)
    v = admin_api("POST", f"/games/{gid}/ie/land-battle", json={"att": "berlin", "dfn": "saxony"},
                  params={"faction": "germany"}).json()
    assert ("Prussian Military Tradition", 1) in [tuple(x) for x in v["modifiers"]["att"]]


def test_second_industrial_revolution_helps_the_others(new_game, admin_api, db, monkeypatch):
    gid = _setup(new_game, admin_api)
    for p in db.query(cm.CastleGamePlayer).filter_by(game_id=gid):
        if p.faction in ("germany", "russia"):
            p.extra_state = dict(p.extra_state or {}, industrialization=1, auto_industrialization=False)
    game = db.query(cm.CastleGame).get(gid)
    gv = dict(game.game_variables)
    E.set_effect(gv, "second_industrial_revolution", True, de._current_turn(db, gid), "germany")
    game.game_variables = gv
    db.commit()

    class R:
        def die(self, sides=6, *, why=""):
            return 1
    monkeypatch.setattr(de, "rng_for", lambda db, game: R())
    res = {x["faction"]: x for x in admin_api("POST", f"/games/{gid}/ie/industrialize").json()["results"]}
    assert res["russia"]["bonus"] - res["germany"]["bonus"] in (2, 1, 3)  # Power Projection may add 1 to either
    assert res["russia"]["total"] == 1 + 1 + res["russia"]["bonus"] and res["russia"]["bonus"] >= 2
    assert res["germany"]["bonus"] <= 1                                   # not for the player who played it

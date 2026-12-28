"""TM royal weddings (19), the Death Table and Cartography (16.6), on the
server (castle/games/tm/weddings.py; Phase 2, PR 3). Until now the page
decided them (tm-map.js weddingRoll, deathRoll, marry and the VP buttons). The
wedding state rules (who is alive, each child's suitor, the marriages in force,
the dynastic alliances, the dowry's modifier) were checked against the page's
on 3 000 random states (no difference); 300 stay here as a permanent check."""
import copy
import json
import os

from app.castle import models as cm
from app.castle.deck_engine import _tm_board_def
from app.castle.games.tm import weddings as W


def _dice(*xs):
    it = iter(xs)
    return lambda n: [next(it) for _ in range(n)]


def _spain_vp(gv):
    return [x for x in gv["tm_vp"]["store"]["spain"]]


def test_same_as_the_page_on_its_own_random_states():
    data = json.load(open(os.path.join(os.path.dirname(__file__), "data_tm_weddings_browser.json")))
    for r in data:
        w, t = W.wed_state({"tm_weddings": r["w"]}), r["t"]
        assert {k: W.alive(w, k, t) for k in W.ROYAL_TURN} == r["alive"]
        assert {b: W.suitor_of(w, b, t) for b in W.BRIDES} == r["suitor"]
        assert {b: W.marriage_on(w, b, t) for b in W.BRIDES} == r["on"]
        assert W.allied_houses(w, t) == r["houses"]
        assert {b: W.dowry_mod(b, w["dowry"].get(b, 0)) for b in W.BRIDES} == r["mod"]


def test_nine_or_more_marries_them_and_gives_spain_a_vp():
    gv = {"tm_weddings": {"dowry": {"joanna": 3}}}
    new, j = W.apply(gv, "wedding", "joanna", 4, _dice(3, 4))          # 3+4 +2 = 9
    assert j["married"] and j["total"] == 9 and j["mod"] == 2 and j["house"] == "hre"
    assert new["tm_weddings"]["married"] == {"joanna": "philip"} and "joanna" not in new["tm_weddings"]["dowry"]
    assert _spain_vp(new) == [{"type": "vp_wedding", "vp": 1,
                               "label": f"Wedding: {W.royal_name('joanna')} and {W.royal_name('philip')}"}]
    assert new["tm_vp"]["store"]["muslim"]                             # the starting markers are kept
    assert gv == {"tm_weddings": {"dowry": {"joanna": 3}}}            # the given variables are untouched


def test_less_than_nine_keeps_the_dowry():
    new, j = W.apply({"tm_weddings": {"dowry": {"joanna": 3}}}, "wedding", "joanna", 4, _dice(3, 3))
    assert not j["married"] and new["tm_weddings"]["dowry"] == {"joanna": 3} and "tm_vp" not in new


def test_the_heir_takes_four_for_one_cp():
    assert W.dowry_mod("john", 1) == 4 and W.dowry_mod("catherine", 1) == 0 and W.dowry_mod("catherine", 5) == 4


def test_the_death_table_kills_and_the_dowry_goes_with_the_dead():
    gv = {"tm_weddings": {"dowry": {"isabella": 2, "joanna": 1}}}
    # Turn 4: Isabella (1), Afonso (1-5), John (1), Philip (1), Arthur not yet
    new, j = W.apply(gv, "death", None, 4, _dice(2, 6, 1, 1))
    assert [r["royal"] for r in j["rolls"]] == ["isabella", "afonso", "john", "philip"]
    assert [r["dies"] for r in j["rolls"]] == [False, False, True, True]
    w = new["tm_weddings"]
    assert w["dead"] == ["john", "philip"] and w["deathTurns"] == [4]
    assert w["dowry"] == {"isabella": 2} and j["dowry_lost"] == ["joanna"]   # Philip died: Joanna's dowry is lost
    assert W.problem(new, "death", None, 4) == "The Death Table was rolled this turn"


def test_france_isolated_needs_the_three_alliances_once_a_turn():
    gv = {"tm_weddings": {"married": {"isabella": "afonso", "joanna": "philip", "catherine": "arthur"}}}
    assert W.problem(gv, "isolated", None, 4) is not None                  # Catherine and Arthur arrive on Turn 5
    assert W.problem(gv, "isolated", None, 5) is None
    new, _ = W.apply(gv, "isolated", None, 5, _dice())
    assert new["tm_weddings"]["isolated"] == [5] and _spain_vp(new)[-1]["type"] == "vp_isolated_france"
    assert W.problem(new, "isolated", None, 5) == "Already awarded this turn"


def test_alcacovas_marries_them_without_a_roll():
    gv = {"peace_alcacovas": True}
    assert W.problem(gv, "wedding", "isabella", 3).startswith("With the Peace of Alcaçovas")
    assert W.problem(gv, "alcacovas", None, 3) is None
    new, j = W.apply(gv, "alcacovas", None, 3, _dice())
    assert new["tm_weddings"]["married"] == {"isabella": "afonso"} and _spain_vp(new)[-1]["type"] == "vp_wedding"
    assert W.problem({}, "alcacovas", None, 3) == "The Peace of Alcaçovas does not marry them now"


def test_what_is_refused():
    assert W.problem({}, "wedding", "joanna", 3) == "Joanna of Castile arrives on Turn 4"
    assert W.problem({}, "wedding", "joanna", 4) == "Promote the marriage first (at least 1 CP of dowry)"
    assert W.problem({"tm_weddings": {"married": {"joanna": "philip"}}}, "wedding", "joanna", 4).endswith("married already")
    assert W.problem({"tm_weddings": {"dead": ["joanna"]}}, "wedding", "joanna", 4).endswith("is dead")
    assert W.problem({}, "death", None, 2) == "Nobody is at risk this turn"
    assert W.problem({}, "wedding", "nobody", 4) == "Not one of the royal children"
    assert W.problem({}, "dance", None, 4) == "Unknown action"


def test_a_spouse_must_be_a_suitor():
    w = W.wed_state({"tm_weddings": {"married": {"catherine": "isabella", "joanna": "philip"}}})
    assert w["married"] == {"joanna": "philip"}


def _explored(zone, power):
    ms = copy.deepcopy(_tm_board_def()["initial"])
    ms.append({"kind": "control", "space": zone, "power": power, "shape": "hex"})
    return {"tm_board": True, "tm_markers": ms}


def test_cartography():
    gv = _explored("ocean_5", "portugal")
    assert W.cartography_problem(gv, "ocean_5", "spain") == "Only a player who explored the zone takes its Cartography VP"
    assert W.cartography_problem(gv, "cadiz", "portugal") == "Not an Ocean Zone"
    new, j = W.cartography(gv, "ocean_5", "portugal")
    assert new["tm_vp"]["store"]["portugal"][-1] == {"type": "cart_ocean_5", "label": "Cartography (Ocean Zone 5)", "vp": 1}
    assert j["left"] == 0
    assert W.cartography_problem(new, "ocean_5", "portugal") == "One Cartography marker per player per zone"
    new["tm_markers"].append({"kind": "control", "space": "ocean_5", "power": "spain", "shape": "hex"})
    assert W.cartography_problem(new, "ocean_5", "spain") == "No Cartography marker left in this zone"   # one in Zones 5-8
    gv = _explored("ocean_A", "north_africa")
    new, j = W.cartography(gv, "ocean_A", "muslim")
    assert j["left"] == 1 and new["tm_vp"]["store"]["muslim"][-1]["type"] == "cart_ocean_A"


def test_the_routes(new_game, admin_api, db):
    g = new_game("tm")
    gid = g["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {
        "tm_board": True, "tm_markers": _explored("ocean_2", "spain")["tm_markers"]}})
    r = admin_api("POST", f"/games/{gid}/tm/cartography", json={"zone": "ocean_2", "player": "spain", "award": True}).json()
    assert r["zone_name"] == "Ocean Zone 2" and r["left"] == 1
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    assert game.game_variables["tm_vp"]["store"]["spain"][-1]["type"] == "cart_ocean_2"
    bad = admin_api("POST", f"/games/{gid}/tm/cartography", json={"zone": "ocean_2", "player": "spain", "award": True}, ok=False)
    assert bad.status_code == 400 and "One Cartography" in bad.text
    # no wedding before Turn 3, and the Death Table only with someone at risk
    assert admin_api("POST", f"/games/{gid}/tm/weddings", json={"action": "death"}, ok=False).status_code == 400
    assert admin_api("POST", f"/games/{gid}/tm/weddings", json={"action": "wedding", "bride": "isabella"},
                     ok=False).status_code == 400
    game.current_turn = 4
    gv = dict(game.game_variables)
    gv["tm_weddings"] = {"dowry": {"john": 1}}
    game.game_variables = gv
    db.commit()
    r = admin_api("POST", f"/games/{gid}/tm/weddings", json={"action": "wedding", "bride": "john"}).json()
    assert len(r["dice"]) == 2 and r["mod"] == 4 and r["married"] == (r["total"] >= 9)
    r = admin_api("POST", f"/games/{gid}/tm/weddings", json={"action": "death"}).json()
    assert len(r["rolls"]) >= 3
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    assert game.game_variables["tm_weddings"]["deathTurns"] == [4]
    log = [e.action_data["action"] for e in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_wedding").order_by(cm.CastleActionLog.id)]
    assert log == ["wedding", "death"]
    assert len(db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_cartography").order_by(cm.CastleActionLog.id).all()) == 1
    from app.castle import tm_vp
    assert {p.faction: p.current_vp for p in game.players if p.faction in tm_vp.PLAYERS} \
        == tm_vp.totals(game.game_variables, 4)                        # the VP follow (the server recounts them)

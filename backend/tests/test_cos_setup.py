"""Castles of Sand (beta): the game type, its powers and its calendar
(castle/games/cos/setup.py)."""
from app.castle import game_types
from app.castle.games.common import diplomacy as DIP
from app.castle.games.cos import setup as COS


def test_the_registry_knows_castles_of_sand():
    spec = game_types.spec_for("cos")
    assert spec.name == "Castles of Sand" and not spec.retired
    assert [p.name for p in spec.phases] == ["new_year", "player", "interim"]


def test_the_1110_turn_order_follows_the_scenario_sets():
    # #1 Set E, #2 C, #3 D, #4 F, #5 A, #6 B (Scenario Guide 2019)
    assert COS.ORDER == [COS.SETS[s] for s in "ECDFAB"]
    assert DIP.order("cos") == COS.ORDER
    assert set(COS.LABELS) == set(COS.ORDER)


def test_the_calendar():
    assert COS.year_of(1) == 1110 and COS.year_of(26) == 1135
    assert len(COS.SEASONS) == COS.TURNS_PER_YEAR == 6
    gv = COS.initial_gv()["cos"]
    assert gv["turn_in_year"] == 1 and gv["dominant"] == "jerusalem"
    assert set(gv["vp"]["fatimids"]) == {"campaign", "civic", "political", "religious", "mission"}
    assert all(v == "ready" for v in gv["council"]["seljuk"].values())


def test_a_new_game_starts_in_1110_with_six_card_hands(new_game, admin_api):
    g = new_game("cos")
    assert g["game_type_code"] == "cos" and g["max_turns"] == COS.MAX_YEARS
    game = admin_api("GET", f"/games/{g['id']}").json()
    assert game["status"] == "active"
    cos = game["game_variables"]["cos"]
    assert cos["scenario"] == "1110" and cos["order"] == COS.ORDER
    seats = {p["faction"]: p for p in game["players"]}
    assert all(seats[f]["cards_next_turn"] == 6 for f in COS.ORDER)


def test_there_is_no_diplomacy_phase(new_game, admin_api):
    """Castles of Sand's relations move during play; the common Diplomacy panel
    never opens."""
    g = new_game("cos")
    assert admin_api("GET", f"/games/{g['id']}/diplomacy").json()["status"] == "skipped"
    assert DIP.variant("cos").no_phase and not DIP.variant("tm").no_phase

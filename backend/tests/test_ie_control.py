"""IE-3: control of the spaces and the flashpoints (castle/games/ie/control.py;
docs/CASTLE_IE_REGLAS_DISENO.md 5.4; catalogue K-5, K-7, K-11). The examples of
4.7.1, 4.7.3 and the play note of 21.1 are acceptance tests."""
import copy

from app.castle.games.ie import control as C

INITIAL = C._real_dict()["initialMarkers"]


def _ms(*add, drop=()):
    out = [copy.deepcopy(m) for m in INITIAL if m.get("type") not in drop and m.get("space") not in drop]
    return out + [dict({"kind": "piece"}, **a) for a in add]


def _move(ms, t, to, face=None):
    m = next(m for m in ms if m["type"] == t)
    m["space"] = to
    if face is not None:
        m["face"] = face
    return ms


def test_colours_and_markers_4_7():
    c = C.control(INITIAL)
    assert c.owner("paris") == "france" and c.controller("paris") == "france"
    assert c.owner("romania") == "romania"                       # a purple space with its flag
    assert c.owner("morocco") is None                            # a purple space with no flag
    assert c.owner("west_africa") is None and c.influence("west_africa") == "france"   # influence is not control
    assert c.owner("egypt") == "egypt"                           # the independent Egypt of the setup
    c = C.control(_ms({"type": "germany_infl", "space": "hanover", "face": 1},
                      {"type": "m_serbia_control", "space": "macedonia"}))
    assert c.owner("hanover") == "germany"
    assert c.owner("macedonia") == "serbia" and c.natural_minor("macedonia") is None


def test_the_examples_of_4_7_1():
    """Romania is Romanian without a marker; an independent Serbia needs the independent
    minor power marker; Serbia taking Macedonia, a Serbian control marker; Bulgaria is
    OT's (green), its flag only a minority nationality."""
    c = C.control(INITIAL)
    assert c.owner("romania") == "romania" and c.owner("serbia") == "ottoman" and c.owner("bulgaria") == "ottoman"
    c = C.control(_ms({"type": "imp", "space": "serbia"}, {"type": "imp", "space": "bulgaria"}))
    assert c.owner("serbia") == "serbia" and c.owner("bulgaria") == "bulgaria"     # named by its power
    assert c.is_home("serbia", "serbia") and c.is_home("ottoman", "serbia")       # 3.2.5.2 dual home space
    assert "serbia" in c.home_keys("serbia") and "serbia" not in c.home_keys("ottoman")


def test_the_example_of_4_7_3_and_the_low_countries():
    """The UK allied to the Netherlands and Belgium does not control them, but dominates the
    Low Countries flashpoint; GE controlling Hanover controls it (it counts for its keys)."""
    ms = _ms({"type": "uk_dipl", "space": "netherlands", "face": 1},
             {"type": "germany_infl", "space": "hanover", "face": 1}, drop=("uk_dipl",))
    ms.append({"kind": "piece", "type": "uk_dipl", "space": "belgium", "face": 1})
    c = C.control(ms)
    assert c.controller("belgium") == "belgium" and c.controller("netherlands") == "netherlands"
    assert C.minor_allies(c) == {"belgium": "uk", "netherlands": "uk"}
    assert c.controller("hanover") == "germany" and c.is_home("germany", "hanover")   # 3.2.5.1
    fp = C.flashpoints(ms)
    assert fp["low_countries"]["dominator"] == "uk" and fp["low_countries"]["counts"] == {"uk": 2}
    assert {"type": "fp_low_countries", "from": "fp.low_countries", "to": "pd.uk.events", "power": "uk"} \
        in C.flashpoint_moves(ms)
    # only a diplomacy marker: not an ally, nothing
    assert C.flashpoints(INITIAL)["low_countries"]["dominator"] is None


def test_egypt_tripoli_and_the_dardanelles_follow_k11():
    ms = _ms({"type": "uk_infl", "space": "egypt", "face": 1}, {"type": "france_infl", "space": "tripoli", "face": 1},
             drop=("imp",))
    c = C.control(ms)
    assert [c.owner(s) for s in ("egypt", "sinai", "great_sand_sea")] == ["uk"] * 3
    assert c.owner("tripoli") == "france" and c.owner("benghazi") == "france"
    assert sorted((x["space"], x["markers_say"], x["is"]) for x in c.k11_mismatches()) == [
        ("benghazi", "ottoman", "france"), ("great_sand_sea", "ottoman", "uk"), ("sinai", "ottoman", "uk")]
    c = C.control(_ms({"type": "russia_infl", "space": "istanbul", "face": 1}))
    assert c.owner("dardanelles") == "russia"
    # the printed setup is consistent
    assert C.control(INITIAL).k11_mismatches() == []


def test_rebels_and_pacification_take_control_away():
    """4.7 and 21.1 (the play note: with the Sepoys in India the UK does not control it);
    12.11: a pacification marker in a controlled space."""
    c = C.control(_ms({"type": "m_sepoy_army", "space": "india"}))
    assert c.owner("india") == "uk" and c.controller("india") is None and c.in_rebellion("india")
    c = C.control(_ms({"type": "woi", "space": "serbia"}))
    assert c.controller("serbia") is None and c.owner("serbia") == "ottoman"
    c = C.control(INITIAL)                              # Algeria and Dagestan begin with one (12.11)
    assert c.owner("algeria") == "france" and c.controller("algeria") is None and c.pacifying("algeria")
    assert c.controller("dagestan") is None
    assert "algeria" not in c.home_keys("france")
    # pacification under way in an uncontrolled space: still nobody's
    c = C.control(_ms({"type": "pacification", "space": "morocco"}))
    assert c.owner("morocco") is None and not c.pacifying("morocco")


def test_occupation_15_3():
    c = C.control(_ms({"type": "germany_occupied", "space": "champagne"}))
    assert c.controller("champagne") == "france" and c.occupier("champagne") == "germany"
    assert c.holder("champagne") == "germany" and c.holder("paris") == "france"


def test_unifications():
    ms = _ms()
    _move(ms, "italy_unified", "event.italy", face=1)
    c = C.control(ms)
    assert c.owner("piedmont") == "italy" and c.owner("rome") == "italy" and c.owner("lombardy") == "austria"
    assert c.is_home("italy", "piedmont") and "piedmont" in c.home_keys("italy")
    assert C.flashpoints(ms)["italy"].get("gone")
    assert all(m["type"] != "fp_italy" for m in C.flashpoint_moves(ms))


def test_unit_power():
    c = C.control(_ms({"type": "m_generic_sq", "space": "piedmont"}, {"type": "m_generic_sq", "space": "naples",
                                                                       "minor": "greece"}))
    sq = [u for u in c.units("piedmont") if u["type"] == "m_generic_sq"]
    assert sq[0]["power"] == "sardinia"
    assert [u["power"] for u in c.units("naples") if u["type"] == "m_generic_sq"] == ["greece"]
    assert {u["power"] for u in c.units("london")} == {"uk"}


# ── flashpoints (K-7) ────────────────────────────────────────────────────────

def test_the_printed_setup_flashpoints_are_where_the_map_says():
    """The Balkans to OT (5 of 7 keys, "most keys"), nobody else: the markers of the setup
    stand where the computation puts them. The Caucasus: RU holds 5 spaces, but Dagestan's
    pacification marker leaves it 4 (12.11)."""
    fp = C.flashpoints(INITIAL)
    assert {k: v["dominator"] for k, v in fp.items() if v["dominator"]} == {"balkans": "ottoman"}
    assert fp["caucasus"]["counts"]["russia"] == 4
    assert C.flashpoint_moves(INITIAL) == []


def test_flashpoint_thresholds_and_ties():
    ms = _ms(drop=("pacification",))
    assert C.flashpoints(ms)["caucasus"]["dominator"] == "russia"     # 5 spaces once pacified
    # Germany: 8 keys
    add = [{"type": "germany_infl", "space": s, "face": 1} for s in ("hanover", "saxony")]
    assert C.flashpoints(_ms(*add))["germany"]["dominator"] is None
    add.append({"type": "germany_infl", "space": "bavaria", "face": 1})
    assert C.flashpoints(_ms(*add))["germany"]["dominator"] == "germany"
    # Africa: the most keys, at least 5; a tie, nobody (3.3.2)
    uk = [{"type": "uk_infl", "space": s, "face": 1} for s in ("nigeria", "cameroon", "sudan", "somalia")]
    fr = [{"type": "france_infl", "space": s, "face": 1} for s in ("morocco", "west_africa", "west_congo",
                                                                   "central_congo", "madagascar")]
    fp = C.flashpoints(_ms(*uk, *fr, drop=("pacification",)))
    assert fp["africa"]["counts"]["uk"] == 5 and fp["africa"]["counts"]["france"] == 6
    assert fp["africa"]["dominator"] == "france"
    fp = C.flashpoints(_ms(*uk, *fr[:4], drop=("pacification",)))
    assert fp["africa"]["counts"] == {"uk": 5, "france": 5, "ottoman": 2} and fp["africa"]["dominator"] is None
    # rebels negate a domination (21.1 play note)
    ms2 = _ms(*uk, *fr, {"type": "m_mahdi_army", "space": "morocco"}, drop=("pacification",))
    assert C.flashpoints(ms2)["africa"]["counts"]["france"] == 5
    # the Balkans lost by the OT: the marker goes back to the track
    ms3 = _ms(*[{"type": "imp", "space": s} for s in ("serbia", "bulgaria", "bosnia")],
              {"type": "russia_dipl", "space": "serbia", "face": 1}, {"type": "russia_dipl", "space": "bulgaria", "face": 1})
    fp = C.flashpoints(ms3)
    assert fp["balkans"]["counts"] == {"ottoman": 2, "russia": 2} and fp["balkans"]["dominator"] is None
    assert {"type": "fp_balkans", "from": "pd.ottoman.events", "to": "fp.balkans", "power": None} \
        in C.flashpoint_moves(ms3)


def test_suez():
    ms = _ms()
    assert C.flashpoints(ms)["suez"]["dominator"] is None
    _move(ms, "suez", "event.suez", face=1)
    assert C.flashpoints(ms)["suez"]["dominator"] is None              # Egypt independent, no ally
    ms.append({"kind": "piece", "type": "uk_dipl", "space": "egypt", "face": 1})
    assert C.flashpoints(ms)["suez"]["dominator"] == "uk"              # 3.4.3: the player allied with Egypt
    ms2 = _ms({"type": "france_infl", "space": "egypt", "face": 1}, drop=("imp",))
    _move(ms2, "suez", "event.suez", face=1)
    assert C.flashpoints(ms2)["suez"]["dominator"] == "france"
    assert "indian" in C.real().ports("egypt", True) and "indian" not in C.real().ports("egypt", False)

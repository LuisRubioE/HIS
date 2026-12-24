"""IE-8, the VP (games/ie/victory.py, pure): every National Goal encoded, on boards drawn by
hand from the 1850 set-up (a positive and a negative case each), the ranked NGs' places and
ties, the count's other lines (O-4), automatic victory (O-7), the Great War's winner (O-5,
O-6) and ties (O-8). The READINGS the tests pin are named."""
import copy
import random

import pytest

from app.castle import ie_tracks as IT
from app.castle.games.ie import control as C
from app.castle.games.ie import victory as V

INIT = C.real().raw["initialMarkers"]


def base():
    return copy.deepcopy(INIT)


def give(ms, sid, p):
    """p controls sid: its influence marker on its control side (4.7)."""
    ms.append({"type": f"{p}_infl", "space": sid, "face": 1})
    return ms


def ally(ms, sid, p):
    """p allied with the minor whose space sid is: its diplomacy marker on its ally side (12.8)."""
    ms.append({"type": f"{p}_dipl", "space": sid, "face": 1})
    return ms


def put(ms, t, space, face=None):
    m = next((x for x in ms if x.get("type") == t), None)
    if m is None:
        m = {"type": t}
        ms.append(m)
    m["space"] = space
    if face is not None:
        m["face"] = face
    return ms


def sc(ms, **kw):
    return V.Scene(ms, **kw)


def ng(ms_or_scene, nid, **kw):
    s = ms_or_scene if isinstance(ms_or_scene, V.Scene) else sc(ms_or_scene, **kw)
    return V.score_ng(s, nid)


# ── the catalogue ────────────────────────────────────────────────────────────

def test_the_49_cards_are_all_encoded_with_the_printed_vp():
    from app.castle.games.ie import cards
    ngs = {nid for nid, c in cards.REGISTRY.items() if c.kind == "ng"}
    assert set(V.NG) == ngs and len(ngs) == 49
    k = V.classify()
    assert len(k["ranked"]) == 24 and len(k["achievement"]) == 25 and k["manual"] == []
    for nid, d in V.NG.items():
        assert d["power"] == cards.REGISTRY[nid].who[0], nid
        assert d["vp"] in (3, 4)
        assert (d.get("partial") == 2) == (d["vp"] == 4), nid          # the 4 VP cards have the 2 VP step
        if d["kind"] == "achievement":
            assert d["fn"].__doc__, nid                                   # the card's words next to it


def test_key_kinds_count_as_the_keys_track():
    rnd = random.Random(5)
    keys = [k for k in C.real().spaces if C.real().is_key(k)]
    for _ in range(25):
        ms = base()
        for k in rnd.sample(keys, 12):
            give(ms, k, rnd.choice(C.PLAYERS))
        s = sc(ms)
        for p in C.PLAYERS:
            kc = IT.key_counts(ms, p)
            kinds = s.key_kinds(p)
            assert sum(1 for v in kinds.values() if v == "t") == kc["t"]
            assert s.colonial_count(p) == kc["c"]


# ── ranked (2.4.2) ───────────────────────────────────────────────────────────

def test_rank_vp_ties_skip_places():
    assert V.rank_vp({"a": 5, "b": 4, "c": 3, "d": 2}, "c") == (1, 3)
    assert V.rank_vp({"a": 5, "b": 5, "c": 3}, "b") == (3, 1)
    assert V.rank_vp({"a": 5, "b": 5, "c": 3}, "c") == (1, 3)           # 2nd place skipped
    assert V.rank_vp({"a": 5, "b": 5, "c": 5, "d": 3}, "d") == (0, 4)   # three tied: the rest skipped
    assert V.rank_vp({"a": 5, "b": 4, "c": 4, "d": 4}, "c") == (2, 2)
    assert V.rank_vp({"a": 5, "b": 4, "c": 4, "d": 2}, "d") == (0, 4)


def test_european_keys_ranked():
    ms = base()
    assert ng(ms, "IE-201")["vp"] == 0                     # GE 5, behind FR, AU, RU at 9
    for k in ("belgium", "netherlands", "denmark", "hanover", "saxony"):
        give(ms, k, "germany")
    r = ng(ms, "IE-201")
    assert r["detail"]["value"] == 10 and r["vp"] == 3


def test_flashpoints_ranked_counts_power_projection():
    ms = base()
    r = ng(ms, "IE-210")                                    # UK: 1st in Power Projection (1); OT the Balkans (1)
    assert r["detail"]["values"]["uk"] == 1 and r["vp"] == 3
    assert ng(ms, "IE-202")["vp"] == 0                      # GE has none (READINGS ranked_zero)
    for k in ("hanover", "saxony", "bavaria"):
        give(ms, k, "germany")                              # 8 German keys: the Germany flashpoint
    r = ng(ms, "IE-202")
    assert r["detail"]["value"] == 1 and r["vp"] == 3


def test_ranked_zero_reading():
    ms = base()
    assert ng(ms, "IE-203")["vp"] == 0                      # nobody has an alliance
    assert V.score_ng(sc(ms, readings={"ranked_zero": "counts"}), "IE-203")["vp"] == 3


def test_look_to_ranked_alliances():
    ms = ally(base(), "greece", "russia")
    assert ng(ms, "IE-236")["vp"] == 3 and ng(ms, "IE-203")["vp"] == 0
    ally(ally(ms, "romania", "germany"), "denmark", "germany")
    assert ng(ms, "IE-203")["vp"] == 3 and ng(ms, "IE-236")["vp"] == 2


def test_stability_ranked():
    ms = put(base(), "uk_stability", "pd.uk.stability.5")
    assert ng(ms, "IE-212")["vp"] == 3
    assert ng(ms, "IE-204")["vp"] == 2                      # the five others tied for second
    put(ms, "germany_stability", "pd.germany.stability.4")
    assert ng(ms, "IE-204")["vp"] == 2 and ng(ms, "IE-220")["vp"] == 1


def test_scramble_for_africa_counts_minor_alliances():
    ms = base()
    assert ng(ms, "IE-209")["vp"] == 2                      # UK 1 (South Africa), OT 2
    ally(ms, "egypt", "uk")
    give(give(ms, "nigeria", "uk"), "sudan", "uk")
    r = ng(ms, "IE-209")
    assert r["detail"]["value"] == 4 and r["vp"] == 3 and ng(ms, "IE-242")["vp"] == 2


# ── achievements ─────────────────────────────────────────────────────────────

def test_our_place_in_the_sun():
    ms = base()
    for k in ("cameroon", "southwest_africa", "east_africa"):
        give(ms, k, "germany")
    assert ng(ms, "IE-205")["vp"] == 0                      # 3 colonial keys
    give(ms, "rhodesia", "germany")
    assert ng(ms, "IE-205")["vp"] == 0                      # 4, none on the Asia map
    ms[-1] = {"type": "germany_infl", "space": "shandong", "face": 1}
    assert ng(ms, "IE-205")["vp"] == 3
    two = give(give(base(), "cameroon", "germany"), "nigeria", "germany")
    s = sc(two)
    assert V.score_ng(s, "IE-205")["vp"] == 0
    s.pp_dom = {"germany", "uk"}                            # dominating the Power Projection flashpoint
    assert V.score_ng(s, "IE-205")["vp"] == 3


@pytest.mark.parametrize("nid", ["IE-206", "IE-214", "IE-222", "IE-232", "IE-239", "IE-247"])
def test_peace_in_our_time(nid):
    assert ng(base(), nid, moment="end")["vp"] == 3
    assert ng(base(), nid, moment="gw_outbreak")["vp"] == 0
    assert ng(base(), nid, great_war=True)["vp"] == 0


def test_surrounded():
    ms = base()
    assert ng(ms, "IE-207")["vp"] == 3                      # everyone neutral
    put(ms, "france_alliance", "alliance.te_committed")
    assert ng(ms, "IE-207")["vp"] == 0                      # GE neutral: both alliances oppose it
    put(ms, "germany_alliance", "alliance.te_aligned")
    assert ng(ms, "IE-207")["vp"] == 3                      # FR in GE's own alliance
    put(ms, "austria_alliance", "alliance.ta_aligned")
    put(ms, "russia_alliance", "alliance.ta_committed")
    assert ng(ms, "IE-207")["vp"] == 0                      # AU and RU both opposing
    put(ms, "russia_alliance", "alliance.neutral")
    assert ng(ms, "IE-207")["vp"] == 3


def test_unification():
    ms = base()
    for k in ("hanover", "saxony"):
        give(ms, k, "germany")
    assert ng(ms, "IE-208")["vp"] == 0                      # 7 of 10
    give(ms, "bavaria", "germany")
    assert ng(ms, "IE-208")["vp"] == 2                      # 8
    give(give(ms, "schleswig", "germany"), "alsace_lorraine", "germany")
    assert ng(ms, "IE-208")["vp"] == 4                      # all 10


def test_two_power_standard():
    s = sc(base())
    assert s.pp["uk"] == 8 and V.score_ng(s, "IE-213")["vp"] == 3
    s.pp = dict(s.pp, france=5)
    assert V.score_ng(s, "IE-213")["vp"] == 0               # 8 < 2 x 5
    s.pp = dict(s.pp, france=8)
    assert V.score_ng(s, "IE-213")["vp"] == 0               # not the most


def test_rule_britannia():
    ms = base()
    for k in ("nigeria", "west_africa", "cameroon", "sudan", "somalia", "east_africa", "rhodesia"):
        give(ms, k, "uk")
    assert ng(ms, "IE-215")["vp"] == 0                      # 7 new colonial keys
    give(ms, "oman", "uk")
    assert ng(ms, "IE-215")["vp"] == 0                      # one naval base is not a key
    give(ms, "aden", "uk")
    assert ng(ms, "IE-215")["vp"] == 3                      # two naval bases: the 8th


def test_balance_of_power():
    ms = base()
    assert ng(ms, "IE-216")["vp"] == 4
    give(ms, "hanover", "germany")
    assert ng(ms, "IE-216")["vp"] == 4                      # a German unification space is GE home
    give(ms, "belgium", "france")
    assert ng(ms, "IE-216")["vp"] == 2                      # one non-home key in Europe
    give(ms, "netherlands", "france")
    assert ng(ms, "IE-216")["vp"] == 0


def test_france_resurgent():
    ms = base()
    for k in ("mexico", "nigeria", "cameroon", "west_africa", "sudan"):
        give(ms, k, "france")
    s = sc(ms)
    s.pp_dom = set()                                        # (its new ports would give it the PP flashpoint)
    r = V.score_ng(s, "IE-221")
    assert r["detail"]["value"] == 6 and r["vp"] == 0       # Mexico counts 2; none on the Asia map
    ms = base()
    for k in ("mexico", "indochina", "guangzhou", "nigeria"):
        give(ms, k, "france")
    s = sc(ms)
    s.pp_dom = set()
    assert V.score_ng(s, "IE-221")["vp"] == 0               # 5
    give(ms, "cameroon", "france")
    s = sc(ms)
    s.pp_dom = set()
    assert V.score_ng(s, "IE-221")["vp"] == 3
    s = sc(give(give(base(), "mexico", "france"), "nigeria", "france"))
    s.pp_dom = {"france"}
    assert V.score_ng(s, "IE-221")["vp"] == 3               # 3 and the PP flashpoint


def test_city_of_light():
    assert ng(put(base(), "france_city_of_light", "pd.france.events", 3), "IE-223")["vp"] == 0
    assert ng(put(base(), "france_city_of_light", "pd.france.events", 4), "IE-223")["vp"] == 3


def test_napoleons_legacy():
    ms = base()
    for k in ("belgium", "netherlands"):
        give(ms, k, "france")
    assert ng(ms, "IE-224")["vp"] == 0
    give(ms, "piedmont", "france")
    assert ng(ms, "IE-224")["vp"] == 2
    ally(ms, "denmark", "france")                           # a minor alliance in Europe for the 4th
    assert ng(ms, "IE-224")["vp"] == 4
    ally(ms, "greece", "france")
    assert ng(ms, "IE-224")["detail"]["value"] == 4         # only one alliance may stand in


def test_contain_italy():
    ms = base()
    assert ng(ms, "IE-229")["vp"] == 3                      # no unification
    put(ms, "italy_unified", "event.italy", 1)
    assert ng(ms, "IE-229")["vp"] == 0                      # Italy holds 4 Italian keys
    give(ms, "tuscany", "austria")
    assert ng(ms, "IE-229")["vp"] == 3


def test_contain_prussia():
    ms = base()
    assert ng(ms, "IE-230")["vp"] == 3
    for k in ("hanover", "saxony", "bavaria", "schleswig", "alsace_lorraine"):
        give(ms, k, "germany")
    assert ng(ms, "IE-230")["vp"] == 0                      # unified, 10 German keys
    ms = give(give(give(base(), "hanover", "germany"), "saxony", "germany"), "bavaria", "germany")
    assert ng(ms, "IE-230")["vp"] == 3                      # not unified
    assert ng(ms, "IE-230", manpower_bonus={"germany": 3})["vp"] == 3     # unified before, 8 now
    give(ms, "schleswig", "germany")
    assert ng(ms, "IE-230", manpower_bonus={"germany": 3})["vp"] == 0     # 9


@pytest.mark.parametrize("nid,p", [("IE-231", "austria"), ("IE-246", "ottoman")])
def test_precarious_position(nid, p):
    ms = put(base(), f"{p}_alliance", "alliance.ta_committed")
    assert ng(ms, nid)["vp"] == 0
    put(ms, "germany_alliance", "alliance.ta_aligned")
    assert ng(ms, nid)["vp"] == 0                           # aligned is not the committed box
    put(ms, "germany_alliance", "alliance.ta_committed")
    assert ng(ms, nid)["vp"] == 3


def test_bind_them_together():
    ms = base()
    for nat in ("hungarian", "czech"):
        ms.append({"type": "austria_citizenship", "space": f"pd.austria.citizenship.{nat}", "face": 1})
    ms.append({"type": "austria_citizenship", "space": "pd.austria.citizenship.croat", "face": 0})   # rights only
    assert ng(ms, "IE-233")["vp"] == 0
    ms[-1]["face"] = 1
    assert ng(ms, "IE-233")["vp"] == 2
    ms.append({"type": "austria_citizenship", "space": "pd.austria.citizenship.serbian", "face": 1})
    assert ng(ms, "IE-233")["vp"] == 2                      # AU controls no Serbian space
    give(ms, "serbia", "austria")
    assert ng(ms, "IE-233")["vp"] == 4


def test_eastern_ambitions():
    ms = base()
    for k in ("manchuria", "korea", "central_asia"):
        give(ms, k, "russia")
    assert ng(ms, "IE-238")["vp"] == 0
    give(ms, "afghanistan", "russia")
    assert ng(ms, "IE-238")["vp"] == 3
    s = sc(give(give(base(), "manchuria", "russia"), "korea", "russia"))
    assert V.score_ng(s, "IE-238")["vp"] == 0
    s.pp_dom = {"russia"}
    assert V.score_ng(s, "IE-238")["vp"] == 3               # READINGS ru_colonial: non-home keys
    ms = give(base(), "izmir", "russia")                    # Asia, the continent (READINGS asia_keys)
    for k in ("antalya", "syria", "mosul"):
        give(ms, k, "russia")
    assert ng(ms, "IE-238")["vp"] == 3
    assert V.score_ng(sc(ms, readings={"asia_keys": "map"}), "IE-238")["vp"] == 0


def test_finish_off_the_turks():
    ms = base()
    assert ng(ms, "IE-240")["vp"] == 0                      # OT: 5 Balkan spaces, 2 in the Caucasus
    give(give(ms, "erzurum", "russia"), "van", "russia")
    assert ng(ms, "IE-240")["vp"] == 3                      # READINGS ng240 "either"
    assert V.score_ng(sc(ms, readings={"ng240": "both"}), "IE-240")["vp"] == 0
    for k in ("serbia", "bosnia", "bulgaria"):
        give(ms, k, "russia")
    assert V.score_ng(sc(ms, readings={"ng240": "both"}), "IE-240")["vp"] == 3


def test_russian_hegemony():
    ms = base()
    for k in ("serbia", "bosnia", "bulgaria"):
        give(ms, k, "russia")
    assert ng(ms, "IE-241")["vp"] == 0
    give(ms, "macedonia", "russia")
    assert ng(ms, "IE-241")["vp"] == 2
    ally(ms, "romania", "russia")                           # a Balkan minor's alliance counts as control
    assert ng(ms, "IE-241")["vp"] == 4
    ms = give(give(give(give(base(), "serbia", "russia"), "bosnia", "russia"), "bulgaria", "russia"), "macedonia", "russia")
    ally(ms, "denmark", "russia")                           # not in the Balkans
    assert ng(ms, "IE-241")["vp"] == 2


def test_europeanization():
    assert ng(put(base(), "ottoman_industry", "pd.ottoman.industry.3"), "IE-248")["vp"] == 0
    assert ng(put(base(), "ottoman_industry", "pd.ottoman.industry.4"), "IE-248")["vp"] == 3


def test_death_grip():
    ms = base()
    r = ng(ms, "IE-249", turn=7)
    assert r["detail"]["value"] == 1 and r["vp"] == 4       # Egypt starts lost
    assert ng(ms, "IE-249", turn=1)["vp"] == 2              # 1 < 1 + 1
    give(ms, "izmir", "russia")
    assert ng(ms, "IE-249", turn=1)["vp"] == 0
    assert ng(ms, "IE-249", turn=2)["vp"] == 2
    assert ng(ms, "IE-249", turn=3)["vp"] == 4


# ── the count (O-4) ──────────────────────────────────────────────────────────

def _other(s, p):
    return {x["what"].split(" ")[0]: x["vp"] for x in V.specials(s, p)}


def test_count_specials_and_penalties():
    ms = put(base(), "france_stability", "pd.france.stability.1")
    put(ms, "uk_stability", "pd.uk.stability.0")
    ms.append({"type": "vp_minus1", "space": "pd.uk.events"})
    ms.append({"type": "vp_minus2", "space": "pd.uk.events"})
    ms.append({"type": "vp_minus1", "space": "pd.germany.reserve"})          # not the VP box
    for k in ("cameroon", "nigeria", "sudan", "somalia", "rhodesia", "madagascar"):
        give(ms, k, "germany")
    give(ms, "istanbul", "russia")
    eff = {"extreme_militarism": {"turn": 4, "by": "austria"}}
    s = sc(ms, effects=eff)
    c = V.count(s, {"germany": [], "uk": ["IE-213"]})
    assert [x["vp"] for x in c["france"]["other"]] == [-1]
    assert sorted(x["vp"] for x in c["uk"]["other"]) == [-2, -2, -1]
    assert c["uk"]["total"] == 3 - 5
    assert [x["vp"] for x in c["germany"]["other"]] == [2]                     # 6 colonial keys
    assert [x["vp"] for x in c["russia"]["other"]] == [2]                      # The Second Rome
    assert [x["vp"] for x in c["austria"]["other"]] == [-1]                    # Extreme Militarism
    s = sc(ms, effects=eff, moment="gw_outbreak")
    assert V.count(s, {})["austria"]["other"] == []                            # the GW occurs
    assert V.count(s, {})["russia"]["total"] == 2


def test_only_the_holder_scores_and_the_track_gap():
    ms = put(base(), "france_vp", "vp.5")
    c = V.count(sc(ms), {"france": ["IE-217", "IE-222"]})
    assert c["france"]["total"] == 6 and c["france"]["track"] == 5 and c["france"]["diff"] == 1
    assert c["austria"]["total"] == 0 and c["austria"]["diff"] == 0


# ── winning (O-5 to O-8) ─────────────────────────────────────────────────────

def test_ties_everyone_tied_wins():
    assert V.tied_top({"a": 7, "b": 9, "c": 9}) == ["b", "c"]
    assert V.tied_top({"a": 7}) == ["a"]


def test_auto_victory():
    ms = base()
    av = V.auto_victory(sc(ms))
    assert av["austria"] == {"keys": 9, "need": 15, "won": False} and av["uk"]["need"] is None
    for k in ("bavaria", "saxony", "piedmont", "tuscany", "rome", "naples"):
        give(ms, k, "austria")
    assert V.auto_victory(sc(ms))["austria"]["won"]
    ms = base()
    for k in ("serbia", "bosnia", "bulgaria", "macedonia", "romania", "greece"):
        give(ms, k, "russia")
    assert V.auto_victory(sc(ms))["russia"] == {"keys": 18, "need": 20, "won": False}
    put(ms, "russia_tsrr", "pd.russia.events", 1)
    assert V.auto_victory(sc(ms))["russia"]["won"]                             # TSRR +2 keys


def test_gw_turn5_winner():
    sides = {"germany": "ta", "uk": None, "france": "te", "austria": "ta", "russia": None, "ottoman": "ta"}
    vp = {"germany": 9, "uk": 4, "france": 3, "austria": 2, "russia": 6, "ottoman": 1}
    stab = {p: 3 for p in vp}
    assert V.gw_turn5_winner(vp, sides, stab) == {"by": "vp_among_neutrals", "winners": ["russia"]}
    vp["uk"] = 6
    assert V.gw_turn5_winner(vp, sides, stab)["winners"] == ["russia", "uk"]
    allin = {p: "ta" for p in vp}
    stab["france"] = 5
    assert V.gw_turn5_winner(vp, allin, stab) == {"by": "stability", "winners": ["france"]}


def test_gw_alliance_winner():
    """2.2.2: with neutrals, the best of the winning alliance (4 - GW turn added) against the best neutral."""
    sides = {"germany": "ta", "uk": None, "france": "te", "austria": "ta", "russia": "te", "ottoman": "ta"}
    vp = {"germany": 5, "uk": 7, "france": 9, "austria": 3, "russia": 2, "ottoman": 4}
    r = V.gw_alliance_winner(vp, sides, "ta", 1)
    assert r["bonus"] == 3 and r["scores"] == {"germany": 8, "uk": 7, "austria": 6, "ottoman": 7}
    assert r["winners"] == ["germany", "austria", "ottoman"] and r["by"] == "alliance"      # the alliance, not one player
    r = V.gw_alliance_winner(vp, sides, "ta", 2)
    assert r["winners"] == ["germany", "austria", "ottoman", "uk"] and r["by"] == "tie"     # level at 7 (2.3)
    r = V.gw_alliance_winner(vp, sides, "ta", 3, eliminated=["germany"])
    assert r["winners"] == ["uk"] and r["by"] == "neutral"
    r = V.gw_alliance_winner(vp, sides, "te", 5)
    assert r["bonus"] == -1 and r["scores"]["france"] == 8 and r["winners"] == ["france", "russia"]

"""IE-0: the Imperial Elegy data and its integrity (docs/CASTLE_IE_REGLAS_DISENO.md, IE-0).

  - tests/data_ie_catalog.json, the card list loaded in CASTLE (no card text);
  - games/ie/cards.py, the registry of what each card is and does, as codes;
  - games/ie/tables.py, the tables of the charts and player displays, and the
    constants the code already held, which must agree with the printed values.
"""
import glob
import json
import os
import re
from collections import Counter

import pytest

from app.castle import deck_engine as de
from app.castle import hand_sizes as HS
from app.castle.games.ie import battle, effects, end_phase, industrialize
from app.castle.games.ie import cards as CR
from app.castle.games.ie import tables as T

HERE = os.path.dirname(__file__)
ROOT = os.path.join(HERE, "..", "..")
CATALOG = json.load(open(os.path.join(HERE, "data_ie_catalog.json"), encoding="utf-8"))["cards"]
BY_ID = {c["card_natural_id"]: c for c in CATALOG}
BOARD = json.load(open(os.path.join(ROOT, "frontend", "castle", "static", "data", "ie-board.json"), encoding="utf-8"))
RULES_DOC = open(os.path.join(ROOT, "docs", "CASTLE_IE_REGLAS_CATALOGO.md"), encoding="utf-8").read()
RULE_IDS = set(re.findall(r"^\| ([A-T]-\d+) \|", RULES_DOC, re.M))
IE_DIR = os.path.dirname(CR.__file__)
POWERS = HS.IE_PLAYERS

# the eight cards whose loaded text lacks the printed play requirement (design 8.1)
MISSING_REQ = ("IE-049", "IE-087", "IE-088", "IE-089", "IE-102", "IE-105", "IE-108", "IE-112")


def _norm(s: str) -> str:
    return s.replace("\u2019", "'")


# ── the catalogue ────────────────────────────────────────────────────────────

def test_the_catalogue_has_no_card_text():
    keys = {k for c in CATALOG for k in c}
    assert keys == {"card_natural_id", "name", "card_type", "deck_type", "ops_value", "ops_value_headline",
                    "available_from_turn", "after_event_action", "home_card_faction", "mandatory"}


def test_the_catalogue_counts():
    assert len(CATALOG) == 171 and len(BY_ID) == 171
    decks = Counter(c["deck_type"] for c in CATALOG)
    assert decks == {"main": 112, "ng": 49, "gw": 10}
    ng = Counter(c["home_card_faction"] for c in CATALOG if c["deck_type"] == "ng")
    assert ng == {p: (9 if p == "austria" else 8) for p in POWERS}       # 2.4, IE-R43
    home = Counter(c["home_card_faction"] for c in CATALOG if c["card_type"] == "home")
    assert home == {p: 2 for p in POWERS}
    assert all(c["home_card_faction"] is None for c in CATALOG if c["deck_type"] != "ng" and c["card_type"] != "home")
    assert all(c["ops_value"] == 0 for c in CATALOG if c["deck_type"] != "main")
    assert all(1 <= c["ops_value"] <= 4 for c in CATALOG if c["deck_type"] == "main")


def test_ie_101_is_the_printed_card():
    c = BY_ID["IE-101"]
    assert (c["name"], c["card_type"], c["ops_value"], c["mandatory"]) == ("The Black Hand", "mandatory", 2, True)


# ── the registry ─────────────────────────────────────────────────────────────

def test_every_card_has_an_entry_and_every_entry_a_card():
    assert set(CR.REGISTRY) == set(BY_ID)


@pytest.mark.parametrize("nid", sorted(BY_ID))
def test_the_entry_agrees_with_the_catalogue(nid):
    c, r = BY_ID[nid], CR.REGISTRY[nid]
    assert _norm(r.name) == _norm(c["name"])
    want = {"ng": "ng", "gw": "gw"}.get(c["deck_type"], c["card_type"])
    assert r.kind == want
    assert (r.kind == "mandatory") == (c["mandatory"] and c["deck_type"] == "main")
    if c["home_card_faction"]:
        assert r.who == (c["home_card_faction"],)
    if r.remove == "sometimes":
        assert c["after_event_action"] == "discard"
    else:
        assert r.remove == (c["after_event_action"] == "remove")


def test_the_entries_use_the_vocabulary():
    for nid, r in CR.REGISTRY.items():
        assert r.kind in CR.KINDS, nid
        assert r.who in CR.WHO_CODES or (isinstance(r.who, tuple) and r.who and set(r.who) <= set(POWERS)), nid
        assert set(CR.timings(r)) <= set(CR.TIMINGS), nid
        assert set(r.tags) <= CR.TAGS, (nid, set(r.tags) - CR.TAGS)
        assert len(set(r.tags)) == len(r.tags), nid
        assert r.req is None or re.fullmatch(r"[a-z0-9]+(_[a-z0-9]+)*", r.req), nid
        assert r.remove in (True, False, "sometimes"), nid


def test_the_rules_a_card_bends_are_in_the_catalogue():
    assert len(RULE_IDS) > 250
    for nid, r in CR.REGISTRY.items():
        assert set(r.bends) <= RULE_IDS, (nid, set(r.bends) - RULE_IDS)


def test_timings_by_kind():
    for nid, r in CR.REGISTRY.items():
        t = CR.timings(r)
        if r.kind == "ng":
            assert t == ("scoring",), nid
        elif r.kind == "gw":
            assert all(x.startswith("gw_") for x in t), nid
        elif r.kind == "combat":
            assert t == ("combat",), nid
        elif r.kind == "response":
            assert "response" in t, nid
        else:
            assert not any(x.startswith("gw_") or x in ("combat", "scoring") for x in t), nid


def test_the_requirements_the_loaded_texts_lack():
    for nid in MISSING_REQ:
        assert CR.REGISTRY[nid].req, nid
    ir = CR.REGISTRY["IE-105"]
    assert (ir.kind, ir.req, CR.timings(ir)) == ("mandatory", "wtt_increases", ("response",))
    assert CR.REGISTRY["IE-049"].req == "bavaria_independent_austrian_ally"
    assert CR.REGISTRY["IE-088"].who == ("uk", "france", "russia", "germany")


def test_who_may_play():
    assert CR.may_play(CR.REGISTRY["IE-021"], "germany") and not CR.may_play(CR.REGISTRY["IE-021"], "ottoman")
    assert not CR.may_play(CR.REGISTRY["IE-110"], "uk")
    assert CR.may_play(CR.REGISTRY["IE-070"], "austria") and not CR.may_play(CR.REGISTRY["IE-070"], "russia")
    assert CR.may_play(CR.REGISTRY["IE-001"], "germany") and not CR.may_play(CR.REGISTRY["IE-001"], "uk")
    assert CR.may_play(CR.REGISTRY["IE-013"], "ottoman")


def test_the_card_ids_the_ie_code_cites_exist():
    cited = set()
    for path in glob.glob(os.path.join(IE_DIR, "*.py")):
        cited |= set(re.findall(r"IE-\d{3}", open(path, encoding="utf-8").read()))
    assert cited and cited <= set(BY_ID), cited - set(BY_ID)
    for name in dir(de):
        v = getattr(de, name)
        if name.startswith("IE_") and isinstance(v, str) and v.startswith("IE-"):
            assert v in BY_ID, name


def test_the_lasting_effects_are_lasting_cards():
    for e in effects.EFFECTS:
        assert "lasting" in CR.REGISTRY[e["card"]].tags, e["card"]


def test_the_crisis_cards():
    table = {nid for row in T.CRISIS_TABLE for nid in row["cards"]}
    assert table == {nid for nid, r in CR.REGISTRY.items() if "crisis" in r.tags} - set(T.CRISIS_DRM)
    for nid in table:
        r = CR.REGISTRY[nid]
        assert BY_ID[nid]["deck_type"] == "main" and "wtt" in r.tags, nid
    assert set(T.CRISIS_DRM) <= set(BY_ID)


# ── the tables: shapes ───────────────────────────────────────────────────────

def test_the_crisis_table_shape():
    assert len(T.CRISIS_TABLE) == 10
    assert len({row["key"] for row in T.CRISIS_TABLE}) == 10
    for row in T.CRISIS_TABLE:
        assert len(row["results"]) == 6 and set(row["results"]) <= set(T.CRISIS_RESULTS), row["key"]
        assert set(row["cards"]) <= set(BY_ID)
    assert T.CRISIS_SPECIAL <= set(T.CRISIS_RESULTS)
    assert T.CRISIS_ABOVE_6 == "ic" and T.IC_WTT_RESET == 4
    assert sorted(T.BALKAN_STATES) == [1, 2, 3, 4, 5, 6]


def test_the_wtt_and_gw_tracks():
    cells = [s["id"] for pn in BOARD["panels"] for s in pn.get("slots", [])] + [b["id"] for b in BOARD["boxes"]]
    wtt = sorted(int(c.split(".")[1]) for c in cells if re.fullmatch(r"wtt\.\d+", c))
    assert wtt == list(range(T.WTT_TOP + 1))
    assert T.WTT_NO_WAR < T.WTT_CRISIS == T.WTT_TOP
    assert T.GW_TURNS == tuple(range(6))


def test_the_flashpoints():
    assert {"fp_" + k for k in T.FLASHPOINTS} == set(HS._FP_CARDS)
    for k, f in T.FLASHPOINTS.items():
        assert f["need"][0] in ("keys", "most_keys", "spaces", "suez"), k
    printed = {"germany": 1, "italy": 1, "china_japan": 1, "africa": 1, "low_countries": 0.5, "balkans": 0.5,
               "central_europe": 0.5, "great_game": 0.5, "caucasus": 0.5, "suez": 0.5}
    assert {k: f["cards"] for k, f in T.FLASHPOINTS.items()} == printed
    assert T.FLASHPOINTS["germany"]["need"] == ("keys", 8) and T.FLASHPOINTS["africa"]["need"] == ("most_keys", 5)
    # Power Projection: the two highest dominate and get +1 to Industrialization
    assert industrialize.dominating({"uk": 9, "france": 5, "russia": 2}) == {"uk", "france"}


def test_the_minor_power_alliance_table():
    assert len(T.MINOR_ALLIANCE_TABLE) == 12
    for k, row in T.MINOR_ALLIANCE_TABLE.items():
        assert len(row) == 3 and row[0], k
        for choice in row:
            assert choice is None or (1 <= len(choice) <= 2 and set(choice) <= set(POWERS)), k
    assert T.MINOR_ALLIANCE_TABLE["denmark"][2] is None          # IE-R49: the rulebook, kept


def test_the_display_shapes():
    for d in (T.MANPOWER_BY_KEYS, T.MANPOWER_TOP, T.INDUSTRY_TOP, T.INDUSTRIALIZE_TARGET, T.AUTO_VICTORY_KEYS,
              T.KEYS_TRACK, T.STABILITY_START, T.INDUSTRY_START, T.MANPOWER_START):
        assert set(d) == set(POWERS)
    for p, rows in T.MANPOWER_BY_KEYS.items():
        assert [r[0] for r in rows] == sorted(r[0] for r in rows) and rows[0][0] == 0, p
        assert rows[-1][1] <= T.MANPOWER_TOP[p], p
    assert T.INDIA_STABILITY == ("stable", "unstable")           # IE-R47: the rulebook's marker, kept
    assert T.step(T.NATIONAL_WILL, 6) == (1, 1) and T.step(T.NATIONAL_WILL, 2) == (0, 0)


# ── the tables: the constants the code held agree with the printed displays ──

def test_manpower_tables_agree_with_the_displays():
    printed = {
        "germany": ((0, 1), (3, 2), (6, 3), (9, 4), (12, 5)),
        "france": ((0, 1), (3, 2), (6, 3), (9, 4), (12, 5)),
        "austria": ((0, 1), (3, 2), (6, 3), (9, 4), (12, 5)),
        "uk": ((0, 1), (3, 2), (5, 3)),
        "russia": ((0, 2), (3, 3), (7, 4), (11, 5), (15, 6)),
        "ottoman": ((0, 1), (3, 2), (7, 3), (10, 4)),
    }
    assert {p: tuple(r) for p, r in T.MANPOWER_BY_KEYS.items()} == printed
    assert T.MANPOWER_BY_KEYS is end_phase.TABLES
    assert tuple(T.MANPOWER_UK_COLONIAL) == ((0, 0), (4, 1), (8, 2), (12, 3), (17, 4))
    assert tuple(T.MANPOWER_OT_ARAB) == ((0, 1), (6, 2))
    assert T.step(T.MANPOWER_BY_KEYS["russia"], 14) == end_phase.from_table(end_phase.TABLES["russia"], 14) == 5


def test_stability_battle_modifiers_agree_with_the_displays():
    assert battle.BM == {0: -2, 1: -1, 2: -1}
    assert battle.OT_BM == {0: -2, 1: -2, 2: -1}
    assert battle.OT_ARAB_BM == {0: -2, 1: -2, 2: -2, 3: -1}
    assert T.STABILITY_BM is battle.BM and T.STABILITY_BM_OT is battle.OT_BM and T.STABILITY_ABM_OT is battle.OT_ARAB_BM


def test_industrialization_targets_agree_with_the_displays():
    assert T.INDUSTRIALIZE_TARGET == {"germany": 5, "uk": 5, "france": 5, "austria": 5, "russia": 6, "ottoman": 6}


def test_colonial_keys_agree_with_the_displays():
    assert HS._COLONIAL_CARD == {"germany": 4, "france": 4, "uk": 14} and T.COLONIAL_CARD_AT is HS._COLONIAL_CARD
    assert end_phase.FRANCE_COLONIAL_BONUS == 6 == T.COLONIAL_MANPOWER_AT["france"]
    assert T.COLONIAL_VP == {"germany": (6, 2)}


def _track(p, what, v):
    return {"type": f"{p}_{what}", "space": f"pd.{p}.{what}.{v}"}


@pytest.mark.parametrize("power", POWERS)
def test_hand_sizes_agree_with_the_displays(power):
    # industry alone (stability 3: no effect); never fewer than HAND_MIN
    for ind in range(T.INDUSTRY_TOP[power] + 1):
        got = HS.ie_hand_size([_track(power, "industry", ind), _track(power, "stability", 3)], power)
        assert got == max(T.HAND_MIN, T.step(T.INDUSTRY_CARDS, ind)), (power, ind)
    # stability on top of industry 3 (4 cards)
    for st in range(T.STABILITY_TOP + 1):
        got = HS.ie_hand_size([_track(power, "industry", 3), _track(power, "stability", st)], power)
        assert got == max(T.HAND_MIN, 4 + T.stability_cards(power, st)), (power, st)


def test_the_board_tracks_agree_with_the_displays():
    cells = [s["id"] for pn in BOARD["panels"] for s in pn.get("slots", [])] + [b["id"] for b in BOARD["boxes"]]

    def top(p, what):
        vals = [int(c.rsplit(".", 1)[1]) for c in cells
                if c.startswith(f"pd.{p}.{what}.") and c.rsplit(".", 1)[1].isdigit()]
        return max(vals) if vals else None

    for p in POWERS:
        # IE-R48: end_phase clamps manpower to this top cell
        assert top(p, "manpower") == T.MANPOWER_TOP[p], p
        assert top(p, "industry") == T.INDUSTRY_TOP[p], p
        assert top(p, "stability") == T.STABILITY_TOP, p
        if T.AUTO_VICTORY_KEYS[p]:
            assert top(p, "tkeys") == T.AUTO_VICTORY_KEYS[p], p


def test_the_start_values_agree_with_the_board_setup():
    at = {m["type"]: int(m["space"].rsplit(".", 1)[1]) for m in BOARD["initialMarkers"]
          if str(m.get("space") or "").startswith("pd.") and m["space"].rsplit(".", 1)[1].isdigit()}
    for p in POWERS:
        assert at[f"{p}_stability"] == T.STABILITY_START[p], p
        assert at[f"{p}_industry"] == T.INDUSTRY_START[p], p
    assert {p: at[f"{p}_manpower"] for p in ("germany", "france", "austria", "russia")} == \
        {p: T.MANPOWER_START[p] for p in ("germany", "france", "austria", "russia")}
    assert (at["uk_manpower"], at["uk_colmanpower"]) == (T.MANPOWER_START["uk"]["uk"], T.MANPOWER_START["uk"]["colonial"])
    assert (at["ottoman_manpower"], at["ottoman_arabmanpower"]) == \
        (T.MANPOWER_START["ottoman"]["turkish"], T.MANPOWER_START["ottoman"]["arab"])
    assert at["uk_ckeys"] == T.COLONIAL_KEYS_START["uk"]

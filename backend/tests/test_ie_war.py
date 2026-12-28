"""IE-5a and IE-5c: a war's declaration, its preparation and its peace (castle/games/ie/war.py,
war_db.py; docs CASTLE_IE_REGLAS_DISENO.md, IE-5). Step by step on hand-made boards (the printed
set-up with the pieces each case needs), then through the API: the attacker declares from its
impulse, the defender fights with a card from its hand or surrenders, the calls and their
penalties, the shift, the initiative and the budgets the maneuver (IE-5b) starts from; from the
stage "ended" (written here, as IE-5b would) the victory, the treaty, the demobilisation and the
truces, and the impulse after the war (IE-R19). A game with the sequence but without "war" in
ie_auto sees no automatic change; one declared in the ledger alone is played by hand as before."""
import copy
import json
import os

import pytest
from sqlalchemy.orm.attributes import flag_modified

from app.castle import models as cm
from app.castle.games.ie import alliances as AL
from app.castle.games.ie import sequence as S
from app.castle.games.ie import war as W
from tests.seeding import IE_WARN  # noqa: E402

IE_RULES = IE_WARN      # written for the "warn" start (tests/conftest.py, new_game)

BOARD = json.load(open(os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "castle", "static", "data",
                                    "ie-board.json")))
INITIAL = BOARD["initialMarkers"]
POWERS = list(S.ORDER)
SEAT = {f: f"p{i + 1}" for i, f in enumerate(POWERS)}
_P = {}


@pytest.fixture(autouse=True)
def _players(player_api):
    _P["f"] = player_api


def _ms(*extra, drop=()):
    return [copy.deepcopy(m) for m in INITIAL if m.get("type") not in drop] + [dict(m) for m in extra]


def _one(ms, t):
    return next(m for m in ms if m.get("type") == t)


def _set(ms, t, space, face=None):
    m = _one(ms, t)
    m["space"] = space
    if face is not None:
        m["face"] = face
    return ms


class Dice:
    def __init__(self, *values):
        self.values, self.rolls = list(values), []

    def __call__(self, n, why):
        self.rolls.append((n, why))
        assert why.startswith("IE")
        return self.values.pop(0) if self.values else 1


def _gv(ms, war=None, **more):
    st = S.fresh(1, "action")
    st["impulse"] = {"order": POWERS, "active": "germany", "n": 1, "passed_in_row": [], "open": True,
                     "card": {"nid": "IE-001", "name": "A card", "use": "cp", "cp": 3},
                     "cp": {"total": 3, "spent": 3, "lines": [], "chain": [], "single": False}, "once": {}}
    st["war"] = war
    return dict({"ie_markers": ms, "ie_seq": st, "ie_board": True}, **more)


def _declared(ms, attacker="germany", defender="france", aim="conquest", targets=("alsace_lorraine",), **more):
    gv = _gv(ms)
    w, ms2, lines, stab = W.declare(gv, attacker, {"defender": defender, "aim": aim, "targets": list(targets), **more},
                                    {"nid": "IE-001", "name": "A card", "cp": 3}, POWERS, 1)
    gv = _gv(ms2, w)
    return gv, lines, stab


def _eng(gv, dice=None):
    return W.Engine(gv, dice or Dice())


def _ch(eng, kind):
    return [c for c in eng.st["pending"] if c["kind"] == kind]


def _again(eng):
    """The engine's state as the next request would read it."""
    return dict(eng.gv, ie_markers=eng.ms, ie_seq=eng.st)


# ── 12.17, 13.0 to 13.4: declaring (H-1 to H-9, G-1, G-13) ───────────────────

def _why(gv, attacker, **args):
    return [p["msg"] for p in W.declare_problems(gv, attacker, args)]


def test_the_declaration_checks_world_tension_the_us_the_alliance_and_the_truces():
    ms = _ms()
    gv = _gv(ms)
    assert _why(gv, "germany", defender="france", aim="conquest", targets=["alsace_lorraine"]) == []
    _set(ms, "wtt", "wtt.3")
    assert any("World Tension is 3" in w for w in _why(gv, "germany", defender="france", aim="conquest",
                                                      targets=["alsace_lorraine"]))          # 12.17.1
    _set(ms, "wtt", "wtt.0")
    assert any("United States" in w for w in _why(gv, "germany", defender="usa", aim="conquest", targets=["alsace_lorraine"]))
    _set(ms, "germany_alliance", "alliance.ta_aligned")
    _set(ms, "austria_alliance", "alliance.ta_committed")
    assert any("same alliance" in w for w in _why(gv, "germany", defender="austria", aim="conquest", targets=["bohemia"]))
    ms.append({"kind": "piece", "type": "france_truce", "space": "pd.germany.events", "face": 1})
    assert any("truce" in w for w in _why(gv, "germany", defender="france", aim="conquest", targets=["alsace_lorraine"]))
    # 13.4: never against a minor allied with you or holding your diplomacy marker
    assert any("diplomacy marker" in w for w in _why(gv, "uk", defender="belgium", aim="conquest", targets=["belgium"]))
    # a war at a time; only the hard problems are refused for everyone
    gv2 = _gv(ms, {"attacker": "russia", "n": 1, "stage": "maneuver"})
    p = W.declare_problems(gv2, "germany", {"defender": "france", "aim": "conquest", "targets": ["alsace_lorraine"]})
    assert p[0]["severity"] == "hard" and "one war at a time" in p[0]["msg"]


def test_the_aims_and_their_targets():
    ms = _ms()
    gv = _gv(ms)
    # conquest: one or two of the defender's spaces, one key at most, no capital
    assert any("capital" in w for w in _why(gv, "germany", defender="france", aim="conquest", targets=["paris"]))
    assert any("one key at most" in w for w in _why(gv, "germany", defender="france", aim="conquest",
                                                    targets=["alsace_lorraine", "burgundy"]))
    assert any("not the defender's" in w for w in _why(gv, "germany", defender="france", aim="conquest",
                                                      targets=["vienna"]))
    assert any("At most 2" in w for w in _why(gv, "germany", defender="france", aim="conquest",
                                              targets=["alsace_lorraine", "brittany", "picardy"]))
    assert any("one or two target" in w for w in _why(gv, "germany", defender="france", aim="conquest", targets=[]))
    # unification: Germany against German spaces only; nobody else but Austria
    assert _why(gv, "germany", defender="hanover", aim="unification", targets=["hanover"]) == []
    assert any("not a German space" in w for w in _why(gv, "germany", defender="france", aim="unification",
                                                      targets=["brittany"]))
    assert any("Only Germany and Austria" in w for w in _why(gv, "france", defender="hanover", aim="unification",
                                                            targets=["hanover"]))
    # liberation: in rebellion, or the attacker's own home space; never a dual home space
    assert any("neither in rebellion" in w for w in _why(gv, "russia", defender="ottoman", aim="liberation",
                                                        targets=["bulgaria"]))
    ms.append({"kind": "piece", "type": "woi", "space": "bulgaria"})
    assert _why(gv, "russia", defender="ottoman", aim="liberation", targets=["bulgaria"]) == []
    assert any("dual home" in w for w in _why(gv, "germany", defender="france", aim="liberation",
                                              targets=["alsace_lorraine"]))
    # an unknown aim or a target off the map is refused for everyone
    p = W.declare_problems(gv, "germany", {"defender": "france", "aim": "glory", "targets": ["paris"]})
    assert p[-1]["severity"] == "hard"
    p = W.declare_problems(gv, "germany", {"defender": "france", "aim": "conquest", "targets": ["atlantis"]})
    assert p[-1]["severity"] == "hard"


def test_a_war_of_conquest_raises_world_tension_and_costs_stability_and_the_targets_are_marked():
    ms = _set(_ms(), "wtt", "wtt.1")
    gv, lines, stab = _declared(ms)
    w = gv["ie_seq"]["war"]
    assert w["stage"] == "declared" and w["defender"] == "france" and w["sides"] == {"attacker": ["germany"],
                                                                                     "defender": ["france"]}
    assert w["cards"]["germany"]["cp"] == 3 and "paris" not in w["att_spaces"] and "berlin" in w["att_spaces"]
    assert [m["space"] for m in gv["ie_markers"] if m["type"] == "war_aim"] == ["alsace_lorraine"]
    assert _one(gv["ie_markers"], "wtt")["space"] == "wtt.2"
    assert stab == [{"power": "germany", "delta": -2, "why": "a war of conquest at World Tension 2 (13.3)"}]
    assert lines[0][0] == "ie_war_declare" and "World Tension 1 → 2" in lines[0][1]


# ── 13.4 to 14.3: the War Aim Step and the Alliance Step (H-10 to H-16, G-3, G-11, G-12) ──

CARD = {"nid": "IE-010", "name": "Defender's card", "cp": 2}


def test_a_player_attacked_fights_with_a_card_or_surrenders():
    gv, _l, _s = _declared(_ms())
    eng = _eng(gv)
    eng.run()
    [c] = _ch(eng, "war_defend")
    assert c["who"] == "france" and c["card"] and [o["id"] for o in c["options"]] == ["fight", "surrender"]
    assert c["default"] == ["fight"] and c["id"] == "war1.1.war_defend"
    # surrendering at once ends the war: a major victory for the attacker (13.6)
    e2 = _eng(copy.deepcopy(gv))
    e2.run()
    txt = e2.answer(_ch(e2, "war_defend")[0], ["surrender"], None)
    assert "surrenders" in txt
    e2.run()
    assert e2.w["stage"] == "peace" and e2.w["peace"]["victory"] == {"type": "major", "winner": "attacker", "options": 2}
    # fighting: the card is France's for the budget
    txt = eng.answer(c, ["fight"], CARD)
    assert "with IE-010 (2 CP)" in txt and eng.w["primary"]["defender"] == "france"
    eng.run()
    # both neutral: France chooses where it shifts (8.2)
    [s] = _ch(eng, "war_shift")
    assert s["who"] == "france" and eng.w["stage"] == "preparation"
    eng.answer(s, ["te"], None)
    assert _one(eng.ms, "france_alliance")["space"] == "alliance.te_aligned"
    eng.run()
    w = eng.w
    # H-15, H-16: the card's CP rank the initiative; budget = card CP + industry (France: +1 Second Empire)
    assert w["stage"] == "maneuver" and w["initiative"] == ["germany", "france"] and w["turn_of"] == "germany"
    assert w["budget"] == {"germany": 3 + 1, "france": 2 + 1 + 1} and w["passed"] == []


def test_the_attacker_in_an_alliance_shifts_the_defender_away_and_the_neutral_attacker_reading():
    ms = _set(_ms(), "germany_alliance", "alliance.ta_aligned")
    gv, _l, _s = _declared(ms)
    eng = _eng(gv)
    eng.run()
    eng.answer(_ch(eng, "war_defend")[0], ["fight"], CARD)
    eng.run()
    assert _one(eng.ms, "france_alliance")["space"] == "alliance.te_aligned"     # away from TA (8.2)
    assert eng.w["stage"] == "maneuver"
    # IE-R17: a neutral attacker pushes a defender in a box towards committed
    ms = _set(_ms(), "france_alliance", "alliance.te_aligned")
    gv, _l, _s = _declared(ms)
    eng = _eng(gv)
    eng.run()
    eng.answer(_ch(eng, "war_defend")[0], ["fight"], CARD)
    eng.run()
    assert _one(eng.ms, "france_alliance")["space"] == "alliance.te_committed"
    gv["ie_rules"] = {"war_readings": {"neutral_attacker_shift": "none"}}
    eng = _eng(gv)
    eng.run()
    eng.answer(_ch(eng, "war_defend")[0], ["fight"], CARD)
    eng.run()
    assert _one(eng.ms, "france_alliance")["space"] == "alliance.te_aligned"


def test_calls_to_war_and_the_penalties_for_refusing():
    ms = _ms()
    for p, box in (("germany", "alliance.ta_aligned"), ("austria", "alliance.ta_committed"),
                   ("france", "alliance.te_aligned"), ("russia", "alliance.te_aligned"), ("uk", "alliance.te_committed")):
        _set(ms, f"{p}_alliance", box)
    gv, _l, _s = _declared(ms)
    eng = _eng(gv)
    eng.run()
    eng.answer(_ch(eng, "war_defend")[0], ["fight"], CARD)
    eng.run()
    [ca] = _ch(eng, "war_call")
    assert ca["who"] == "germany" and ca["data"]["power"] == "austria"
    eng.answer(ca, ["call"], None)
    [j] = _ch(eng, "war_join")
    assert j["who"] == "austria" and j["card"] and [o["id"] for o in j["options"]] == ["join", "refuse"]
    assert W.options_problem(j, ["join"]) is None
    eng.answer(j, ["refuse"], None)                     # committed: -1 stability, +10 neutral MPIT (14.0)
    assert eng.stab == [{"power": "austria", "delta": -1, "why": "a call to war refused while committed (14.0)"}]
    assert AL.influence(eng.ms, "austria")["neutral"] == 1 + 10
    eng.run()
    calls = _ch(eng, "war_call")
    assert {c["data"]["power"] for c in calls} == {"russia", "uk"} and all(c["who"] == "france" for c in calls)
    for c in calls:
        eng.answer(c, ["call"], None)
    js = {c["who"]: c for c in _ch(eng, "war_join")}
    eng.answer(js["russia"], ["refuse"], None)          # aligned: +5 neutral MPIT
    assert AL.influence(eng.ms, "russia")["neutral"] == 1 + 5
    eng.answer(js["uk"], ["join"], {"nid": "IE-020", "name": "UK's card", "cp": 3})
    eng.run()
    w = eng.w
    assert w["sides"] == {"attacker": ["germany"], "defender": ["france", "uk"]}
    assert w["stage"] == "maneuver" and _one(eng.ms, "france_alliance")["space"] == "alliance.te_committed"
    # 3 CP each for Germany and the UK: Germany first on a tie (H-15)
    assert w["initiative"] == ["germany", "uk", "france"]
    assert w["budget"]["uk"] == 3 + 2


def test_a_truce_lets_a_called_power_refuse_freely():
    ms = _ms()
    for p, box in (("germany", "alliance.ta_aligned"), ("austria", "alliance.ta_committed")):
        _set(ms, f"{p}_alliance", box)
    ms.append({"kind": "piece", "type": "austria_truce", "space": "pd.france.events", "face": 1})
    gv, _l, _s = _declared(ms)
    eng = _eng(gv)
    eng.run()
    eng.answer(_ch(eng, "war_defend")[0], ["fight"], CARD)
    eng.run()
    eng.answer(_ch(eng, "war_call")[0], ["call"], None)
    [j] = _ch(eng, "war_join")
    assert [o["id"] for o in j["options"]] == ["refuse"] and not j.get("card")
    txt = eng.answer(j, ["refuse"], None)
    assert "no penalty" in txt and eng.stab == []


def test_a_minor_power_seeks_aid_from_its_diplomacy_marker_then_the_table():
    ms = _ms()
    ms.append({"kind": "piece", "type": "austria_dipl", "space": "hanover"})
    gv, _l, _s = _declared(ms, aim="unification", defender="hanover", targets=["hanover"])
    eng = _eng(gv, Dice(5, 2))
    eng.run()
    [a] = _ch(eng, "war_aid")
    assert a["who"] == "austria" and a["default"] == ["refuse"]
    assert eng.w["aid_queue"] == ["russia", "france"]   # Austria asked; Germany (the attacker) left out
    eng.answer(a, ["refuse"], None)
    eng.run()
    [a] = _ch(eng, "war_aid")
    assert a["who"] == "russia"
    eng.answer(a, ["aid"], CARD)
    assert eng.w["primary"]["defender"] == "russia" and eng.w["sides"]["defender"] == ["russia", "hanover"]
    assert any(m["type"] == "russia_dipl" and m["space"] == "hanover" and m.get("face") == 1 for m in eng.ms)
    eng.run()
    [s] = _ch(eng, "war_shift")                          # the aider is the primary defender: it shifts (8.2)
    assert s["who"] == "russia"
    eng.answer(s, ["ta"], None)
    eng.run()
    assert eng.w["stage"] == "maneuver" and eng.w["initiative"] == ["germany", "russia"]


def test_a_minor_ally_abandoned_defends_alone_and_its_ally_pays():
    ms = _set(_ms(), "germany_alliance", "alliance.ta_aligned")
    _set(ms, "uk_alliance", "alliance.te_aligned")
    ms = [m for m in ms if m["type"] != "uk_dipl"] + [{"kind": "piece", "type": "uk_dipl", "space": "belgium", "face": 1}]
    gv, _l, _s = _declared(ms, defender="belgium", targets=["belgium"])
    eng = _eng(gv)
    eng.run()
    [d] = _ch(eng, "war_defend")
    assert d["who"] == "uk" and [o["id"] for o in d["options"]] == ["defend", "abandon"]
    txt = eng.answer(d, ["abandon"], None)
    assert "-1 stability" in txt and eng.stab[0]["delta"] == -1
    assert _one(eng.ms, "uk_alliance")["space"] == "alliance.te_committed"      # G-11 reading: away from TA
    eng.run()
    assert eng.w["primary"]["defender"] == "belgium" and eng.w["stage"] == "maneuver"
    assert eng.w["initiative"] == ["germany"] and _ch(eng, "war_aid") == []


def test_initiative_ties_roll_and_italy_comes_last_with_two():
    gv, _l, _s = _declared(_ms())
    eng = _eng(gv, Dice(2, 5))
    eng.w["cards"]["france"] = {"nid": "x", "cp": 3}
    eng.w["primary"]["defender"] = "france"
    eng.w["sides"]["attacker"].append("italy")
    _set(eng.ms, "france_industry", "pd.france.industry.1")
    _set(eng.ms, "germany_industry", "pd.germany.industry.1")
    eng.w["sides"]["defender"].append("austria")
    eng.w["cards"]["austria"] = {"nid": "y", "cp": 3}
    eng._maneuver()
    # Germany first on the tie; France and Austria tie on industry too: France 2, Austria 5
    assert eng.w["initiative"] == ["germany", "austria", "france", "italy"]
    assert eng.w["budget"]["italy"] == 2 and eng.w["italy_by"] == "germany"
    assert all(why.startswith("IE 14.3") for _n, why in eng.die.rolls)


# ── 15.5 to 17.0: the peace (H-32 to H-43, N-4, G-13) ─────────────────────────

def _ended(ms, result, **kw):
    """A war at the stage IE-5b leaves it: "ended", with its result."""
    gv, _l, _s = _declared(ms, **kw)
    w = gv["ie_seq"]["war"]
    w.update({"stage": "ended", "step": None, "result": result, "primary": {"attacker": w["attacker"],
                                                                             "defender": w["defender"]}})
    return gv


def _displace(eng):
    """Answer the peace's displacements as end_db would (IE-6's kind "displace")."""
    from app.castle.games.ie import end_steps as ES
    for c in [c for c in eng.st["pending"] if c["kind"] == "displace"]:
        ES.answer(eng.ms, c, list(c["default"]))
        eng.st["pending"].remove(c)


def _occ(p, sid):
    return {"kind": "piece", "type": f"{p}_occupied", "space": sid}


def test_a_major_victory_two_options_harsh_terms_stability_truces_and_the_archive():
    ms = _set(_ms(), "germany_alliance", "alliance.ta_aligned")
    _set(ms, "france_alliance", "alliance.te_aligned")
    gv = _ended(ms + [_occ("germany", "champagne")], {"by": "capital", "winner": "attacker"})
    eng = _eng(gv)
    eng.run()
    w = eng.w
    assert w["stage"] == "peace" and w["peace"]["victory"] == {"type": "major", "winner": "attacker", "options": 2}
    assert {"power": "germany", "delta": 1, "why": "a major victory (16.1.1)"} in eng.stab
    assert {"power": "france", "delta": -1, "why": "a major defeat (16.1.1)"} in eng.stab
    [t] = _ch(eng, "war_treaty")
    assert t["who"] == "germany" and t["pick"] == 2
    ids = [o["id"] for o in t["options"]]
    assert "territorial" in ids and "reparations" in ids and "colonial:algeria" not in ids  # Algeria unoccupied
    assert any(i.startswith("colonial:") for i in ids)
    assert W.options_problem(t, ["territorial"]) == "Choose 2 of the options"
    txt = eng.answer(t, ["territorial", "reparations"], None)
    assert "Alsace-Lorraine to Germany" in txt and "harsh terms" in txt
    assert any(m["type"] == "germany_infl" and m["space"] == "alsace_lorraine" and m.get("face") == 1 for m in eng.ms)
    assert _one(eng.ms, "germany_alliance")["space"] == "alliance.ta_committed"     # 8.3: away from each other
    assert _one(eng.ms, "france_alliance")["space"] == "alliance.te_committed"
    assert any(m["type"] == "card_plus1" and m["space"] == "pd.germany.events" for m in eng.ms)
    assert any(m["type"] == "card_minus1" and m["space"] == "pd.france.events" for m in eng.ms)
    eng.run()
    # France's units in Alsace-Lorraine, German now, leave it (17.0, 5.7): France chooses where
    [d] = _ch(eng, "displace")
    assert d["who"] == "france" and d["id"].startswith("war1.") and eng.w["step"] == "demob"
    _displace(eng)
    eng.run()
    # France, the losing primary of a major victory, becomes the Third Republic (33.3; IE-R36 reading)
    assert int(_one(eng.ms, "france_government").get("face") or 0) == 1
    assert not any(m["type"] in ("germany_occupied", "war_aim") for m in eng.ms)
    truces = sorted((m["type"], m["space"], m["face"]) for m in eng.ms if m["type"].endswith("_truce"))
    assert truces == [("france_truce", "pd.germany.events", 1), ("germany_truce", "pd.france.events", 1)]
    assert w["stage"] == "over" and eng.over
    [done] = eng.st["wars_done"]
    assert done["victory"]["type"] == "major" and done["options"] == ["territorial", "reparations"]
    assert eng.lines[-1][0] == "ie_war_over"


def test_the_victory_from_the_map_after_every_side_passed():
    # nothing occupied: a white peace, truces of one turn
    eng = _eng(_ended(_ms(), {"by": "passes"}))
    eng.run()
    assert eng.w["peace"]["victory"] == {"type": "white", "winner": None, "options": 0}
    assert {m["face"] for m in eng.ms if m["type"].endswith("_truce")} == {0}
    assert eng.over
    # the attacker occupies the target: a normal victory, one option
    eng = _eng(_ended(_ms(_occ("germany", "alsace_lorraine")), {"by": "passes"}))
    eng.run()
    assert eng.w["peace"]["victory"] == {"type": "normal", "winner": "attacker", "options": 1}
    [t] = _ch(eng, "war_treaty")
    assert t["pick"] == 1 and t["default"] == ["territorial"]
    # the defender holds a space the attacker held when it declared: defensive
    eng = _eng(_ended(_ms(_occ("france", "westphalia")), {"by": "passes"}))
    eng.run()
    v = eng.w["peace"]["victory"]
    assert v == {"type": "defensive", "winner": "defender", "options": 1}
    [t] = _ch(eng, "war_treaty")
    assert t["who"] == "france" and [o["id"] for o in t["options"]] == ["righteous:westphalia"]   # no reparations (IE-R3)
    # both: the moderator rules
    eng = _eng(_ended(_ms(_occ("germany", "alsace_lorraine"), _occ("france", "westphalia")), {"by": "passes"}))
    eng.run()
    [v] = _ch(eng, "war_victory")
    assert v["who"] == "moderator"
    eng.answer(v, ["white"], None)
    eng.run()
    assert eng.w["peace"]["victory"]["type"] == "white" and eng.over


def test_a_liberation_makes_its_cession_compulsory_and_frees_the_space():
    ms = _ms({"kind": "piece", "type": "woi", "space": "bulgaria"}, _occ("russia", "bulgaria"))
    eng = _eng(_ended(ms, {"by": "passes"}, attacker="russia", defender="ottoman", aim="liberation",
                      targets=["bulgaria"]))
    eng.run()
    [t] = _ch(eng, "war_treaty")
    assert t["data"]["compulsory"] == "territorial"
    t2 = dict(t, options=t["options"] + [{"id": "reparations", "label": "x"}])
    assert "compulsory" in W.options_problem(t2, ["reparations"])
    txt = eng.answer(t, ["territorial"], None)
    assert "liberated: Bulgaria" in txt
    assert not any(m["type"] == "woi" and m["space"] == "bulgaria" for m in eng.ms)
    assert any(m["type"] == "russia_dipl" and m["space"] == "bulgaria" and m.get("face") == 1 for m in eng.ms)


def test_the_truce_counter_mix_and_the_reserves_home():
    ms = _ms(*[{"kind": "piece", "type": "germany_truce", "space": f"pd.{p}.events", "face": 1}
               for p in ("uk", "austria", "russia")])
    unit = next(m for m in ms if m["type"].startswith("germany_") and BOARD["pieces"].get(m["type"], {}).get("group") == "army")
    unit["reserve"] = True
    unit["tag"] = "this one"
    eng = _eng(_ended(ms, {"type": "white"}))
    eng.run()
    unit = next(m for m in eng.ms if m.get("tag") == "this one")
    assert unit["space"] == "pd.germany.reserve" and "reserve" not in unit
    assert any(t == "ie_war_step" and "no truce marker left for Germany on France" in x for t, x, _d in eng.lines)
    assert any("Reserves home (17.0): Germany 1" in x for _t, x, _d in eng.lines)
    assert eng.over


def test_the_german_confederation_and_second_rome():
    ms = _ms({"kind": "piece", "type": "germany_dipl", "space": "hanover", "face": 1},
             _occ("germany", "saxony"))
    eng = _eng(_ended(ms, {"by": "capital", "winner": "attacker"}, defender="saxony", aim="unification",
                      targets=["saxony"]))
    eng.run()
    eng.answer(_ch(eng, "war_treaty")[0], ["territorial"], None)
    eng.run()
    [c] = _ch(eng, "war_confed")
    assert [o["id"] for o in c["options"]] == ["hanover", "none"]
    txt = eng.answer(c, ["hanover"], None)
    assert "Germany takes control of Hanover" in txt
    assert any(m["type"] == "germany_infl" and m["space"] == "hanover" for m in eng.ms)
    eng.run()
    assert eng.over
    ms = _ms(_occ("russia", "istanbul"))
    eng = _eng(_ended(ms, {"by": "capital", "winner": "attacker"}, attacker="russia", defender="ottoman",
                      targets=["bulgaria"]))
    eng.run()
    eng.answer(_ch(eng, "war_treaty")[0], list(_ch(eng, "war_treaty")[0]["default"]), None)
    eng.run()
    assert eng.gv_set.get("ie_second_rome") == 1
    assert any(m["type"] == "russia_infl" and m["space"] == "istanbul" and m.get("face") == 1 for m in eng.ms)


# ── through the API ──────────────────────────────────────────────────────────

def _finish_diplomacy(admin_api, gid):
    for _ in range(20):
        d = admin_api("GET", f"/games/{gid}/diplomacy").json()
        if d.get("status") != "active":
            return
        _P["f"](SEAT[d["current_proposer_faction"]])("POST", f"/games/{gid}/diplomacy/end-round")


def _gvdb(db, gid):
    db.expire_all()
    return db.get(cm.CastleGame, gid).game_variables


def _put(db, gid, **kw):
    db.expire_all()
    g = db.get(cm.CastleGame, gid)
    gv = dict(g.game_variables)
    gv.update(copy.deepcopy(kw))
    g.game_variables = gv
    flag_modified(g, "game_variables")
    db.commit()


def _act(api, gid, f, kind, ok=True, **args):
    return api("POST", f"/games/{gid}/ie/action", params={"faction": f}, json={"kind": kind, "args": args}, ok=ok)


def _view(api, gid, f):
    return api("GET", f"/games/{gid}/ie/war/panel", params={"faction": f}).json()


def _hand(api, gid, f):
    return [c for c in api("GET", f"/games/{gid}/hand", params={"faction": f}).json() if c["state"] == "in_hand"]


def _germany_plays(new_game, admin_api, player_api, auto=None):
    g = new_game("ie")
    gid = g["id"]
    if auto is not None:
        admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"rules": {"auto": auto}})
    _finish_diplomacy(admin_api, gid)
    ge = player_api(SEAT["germany"])
    c = max((x for x in _hand(ge, gid, "germany") if not x["card"]["is_home_card"]),
            key=lambda x: x["card"]["ops_value"] or 0)
    ge("POST", f"/games/{gid}/cards/{c['id']}/play", params={"faction": "germany"}, json={"play_type": "ops"})
    return gid, ge, c


DECL = {"defender": "france", "aim": "conquest", "targets": ["alsace_lorraine"]}


def test_a_war_declared_answered_and_carried_to_its_peace(new_game, admin_api, player_api, db):
    gid, ge, card = _germany_plays(new_game, admin_api, player_api)
    fr = player_api(SEAT["france"])
    # the panel offers the declaration with the POST's verdicts (P1); the menu no longer offers the CP line
    v = _view(ge, gid, "germany")
    assert v["declare"]["cp"] == card["card"]["ops_value"]
    fr_opt = next(o for o in v["declare"]["defenders"] if o["args"]["defender"] == "france")
    usa = next(o for o in v["declare"]["defenders"] if o["args"]["defender"] == "usa")
    assert fr_opt["ok"] and any("United States" in x for x in usa["warn"])
    m = ge("GET", f"/games/{gid}/ie/impulse/menu", params={"faction": "germany"}).json()
    assert not any(o["kind"] == "spend" and o["args"].get("action") == "declare_war" for o in m["options"])
    t = ge("GET", f"/games/{gid}/ie/war/declare-targets", params={"defender": "france", "aim": "conquest",
                                                          "faction": "germany"}).json()
    paris = next(o for o in t["targets"] if o["args"]["targets"] == ["paris"])
    alsace = next(o for o in t["targets"] if o["args"]["targets"] == ["alsace_lorraine"])
    assert alsace["ok"] and not alsace["warn"] and t["aim"]["ok"]
    assert paris["ok"] and any("capital" in x for x in paris["warn"])        # "warn": accepted, flagged
    # a player may not complete a preview, nor declare out of its impulse
    _act(fr, gid, "france", "war_declare", ok=False, **DECL)
    _act(ge, gid, "germany", "war_declare", **DECL)
    gv = _gvdb(db, gid)
    w = gv["ie_seq"]["war"]
    assert w["stage"] == "declared" and w["cards"]["germany"]["cp"] == card["card"]["ops_value"]
    assert [ln["kind"] for ln in gv["ie_seq"]["impulse"]["cp"]["lines"]] == ["declare_war"]
    rows = db.query(cm.CastleActionLog).filter_by(game_id=gid).order_by(cm.CastleActionLog.id).all()
    assert any(r.action_type == "ie_war_declare" and "declares war on France" in r.action_data["text"] for r in rows)
    # France's choice: the cards of its own hand, never anyone else's (P13)
    seq = admin_api("GET", f"/games/{gid}/ie/seq").json()
    assert seq["waiting"]["who"] == ["france"]
    assert _view(ge, gid, "germany")["choices"] == []
    vf = _view(fr, gid, "france")
    [ch] = vf["choices"]
    hand = {c["id"] for c in _hand(fr, gid, "france")}
    with_card = [a for a in ch["answers"] if "card" in a["args"]]
    assert with_card and {a["args"]["card"] for a in with_card} <= hand and all(a["ok"] for a in with_card)
    # a card not in the hand is refused, even "warn" (hard)
    r = _act(fr, gid, "france", "end_choice", ok=False, id=ch["id"], picks=["fight"], card=card["id"])
    assert r.status_code == 400
    a = with_card[0]
    _act(fr, gid, "france", "end_choice", **a["args"])
    assert a["args"]["card"] not in {c["id"] for c in _hand(fr, gid, "france")}
    vf = _view(fr, gid, "france")
    [sh] = vf["choices"]
    assert sh["kind"] == "war_shift"
    _act(fr, gid, "france", "end_choice", id=sh["id"], picks=["te"])
    w = _gvdb(db, gid)["ie_seq"]["war"]
    assert w["stage"] == "maneuver" and w["turn_of"] == w["initiative"][0]
    assert admin_api("GET", f"/games/{gid}/ie/seq").json()["waiting"]["who"] == [w["turn_of"]]
    # IE-5b ends the war; the moderator (or IE-5b's own hook) carries the peace on
    st = _gvdb(db, gid)["ie_seq"]
    st["war"].update({"stage": "ended", "result": {"by": "capital", "winner": "attacker"}})
    _put(db, gid, ie_seq=st)
    assert _act(ge, gid, "germany", "war_step", ok=False).status_code == 400
    _act(admin_api, gid, "germany", "war_step")
    vg = _view(ge, gid, "germany")
    [tr] = vg["choices"]
    assert tr["kind"] == "war_treaty" and tr["pick"] == 2 and tr["answers"][0]["ok"]
    assert "reparations" not in [o["id"] for o in tr["options"]]             # no French home space occupied
    second = next(o["id"] for o in tr["options"] if o["id"] != "territorial")
    _act(ge, gid, "germany", "end_choice", id=tr["id"], picks=["territorial", second])
    # France's units leave Alsace-Lorraine: a displacement, the free moves of both (17.0), then the
    # truces, and the war is over
    kinds = []
    for _ in range(8):
        f, api = next(((f, api) for f, api in (("france", fr), ("germany", ge)) if _view(api, gid, f)["choices"]), (None, None))
        if f is None:
            break
        c = _view(api, gid, f)["choices"][0]
        kinds.append((c["kind"], f))
        _act(api, gid, f, "end_choice", id=c["id"], picks=list(c["default"]))
    assert [x for x in kinds if x[0] == "war_free"] == [("war_free", "germany"), ("war_free", "france")]
    st = _gvdb(db, gid)["ie_seq"]
    assert st.get("war") is None and st["wars_done"][0]["victory"]["type"] == "major"
    assert st["impulse"]["active"] == "uk"                   # IE-R19: the attacker's impulse is over
    types = [r.action_type for r in db.query(cm.CastleActionLog).filter_by(game_id=gid).order_by(cm.CastleActionLog.id).all()]
    assert "ie_war_over" in types and "ie_war_choice" in types and "ie_war_step" in types


def test_without_war_in_ie_auto_nothing_moves_by_itself(new_game, admin_api, player_api, db):
    """A game that had the sequence before IE-5 (ie_auto without "war"): the declaration is
    recorded, but no step runs until the moderator carries the war on."""
    gid, ge, card = _germany_plays(new_game, admin_api, player_api, auto=["end", "move"])
    m = ge("GET", f"/games/{gid}/ie/impulse/menu", params={"faction": "germany"}).json()
    assert any(o["kind"] == "spend" and o["args"].get("action") == "declare_war" for o in m["options"])
    _act(ge, gid, "germany", "war_declare", **DECL)
    st = _gvdb(db, gid)["ie_seq"]
    assert st["war"]["stage"] == "declared" and st["war"]["step"] == "aim"
    assert not W.war_choices(st)
    _act(admin_api, gid, "germany", "war_step")
    st = _gvdb(db, gid)["ie_seq"]
    [c] = W.war_choices(st)
    assert c["kind"] == "war_defend"
    # answering stops there too; the moderator carries it on again
    fr = player_api(SEAT["france"])
    _act(fr, gid, "france", "end_choice", id=c["id"], picks=["fight"])
    st = _gvdb(db, gid)["ie_seq"]
    assert st["war"]["step"] == "aim" and st["war"]["primary"]["defender"] == "france"
    _act(admin_api, gid, "germany", "war_step")
    st = _gvdb(db, gid)["ie_seq"]
    assert [c["kind"] for c in W.war_choices(st)] == ["war_shift"]


def test_a_war_declared_in_the_ledger_is_played_by_hand_as_before(new_game, admin_api, player_api, db):
    gid, ge, card = _germany_plays(new_game, admin_api, player_api, auto=["end", "move"])
    _act(ge, gid, "germany", "spend", action="declare_war", cp=card["card"]["ops_value"], note="on France")
    st = _gvdb(db, gid)["ie_seq"]
    assert st["war"] == {"attacker": "germany", "n": st["impulse"]["n"]}
    assert "played by hand" in admin_api("GET", f"/games/{gid}/ie/seq").json()["waiting"]["what"]
    # the attacker ends it as in IE-1 ...
    r = _act(ge, gid, "germany", "war_step", ok=False)
    assert r.status_code == 400
    _act(ge, gid, "germany", "war_over")
    st = _gvdb(db, gid)["ie_seq"]
    assert st.get("war") is None and st["impulse"]["active"] == "uk"


def test_a_ledger_war_completed_by_its_attacker_spends_no_cp_again(new_game, admin_api, player_api, db):
    gid, ge, card = _germany_plays(new_game, admin_api, player_api)
    _act(admin_api, gid, "germany", "spend", action="declare_war", cp=card["card"]["ops_value"], note="on France")
    n = len(_gvdb(db, gid)["ie_seq"]["log"])
    v = _view(ge, gid, "germany")
    assert v["declare"]["completing"]
    _act(ge, gid, "germany", "war_declare", **DECL)
    st = _gvdb(db, gid)["ie_seq"]
    assert len(st["log"]) == n and st["war"]["stage"] == "declared"
    assert _act(ge, gid, "germany", "war_over", ok=False).status_code == 400   # staged: the moderator's


def test_enforce_refuses_a_soft_declaration_but_never_the_moderator(new_game, admin_api, player_api, db):
    gid, ge, card = _germany_plays(new_game, admin_api, player_api)
    admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"rules": {"war": "enforce"}})
    bad = dict(DECL, targets=["paris"])
    r = _act(ge, gid, "germany", "war_declare", ok=False, **bad)
    assert r.status_code == 400 and "capital" in r.json()["detail"]
    _act(admin_api, gid, "germany", "war_declare", **bad)
    assert _gvdb(db, gid)["ie_seq"]["war"]["targets"] == ["paris"]
    # "warn" lets the player do it and says so
    gid, ge, card = _germany_plays(new_game, admin_api, player_api)
    _act(ge, gid, "germany", "war_declare", **bad)
    rows = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="ie_seq_warning").order_by(cm.CastleActionLog.id).all()
    assert any("capital" in (r.action_data or {}).get("warning", "") for r in rows)


def test_the_moderator_answers_a_war_choice_and_a_preview_is_never_applied(new_game, admin_api, player_api, db):
    gid, ge, card = _germany_plays(new_game, admin_api, player_api)
    r = _act(ge, gid, "germany", "war_declare", ok=False, _upto="defender", **DECL)
    assert r.status_code == 400
    _act(ge, gid, "germany", "war_declare", **DECL)
    vm = _view(admin_api, gid, "germany")
    [c] = vm["choices"]
    assert any("card" in a["args"] for a in c["answers"])                   # the moderator sees France's hand
    _act(admin_api, gid, "france", "end_choice", id=c["id"], picks=["surrender"])
    st = _gvdb(db, gid)["ie_seq"]
    [sh] = [c for c in st["pending"] if c.get("kind") == "war_shift"]         # 8.2: the defender shifts all the same
    _act(admin_api, gid, "france", "end_choice", id=sh["id"], picks=["te"])
    st = _gvdb(db, gid)["ie_seq"]
    [t] = [c for c in st["pending"] if c.get("kind") == "war_treaty"]
    assert st["war"]["stage"] == "peace" and t["who"] == "germany"


def test_a_war_ended_by_hand_is_archived_and_its_choices_dropped(new_game, admin_api, player_api, db):
    gid, ge, card = _germany_plays(new_game, admin_api, player_api)
    _act(ge, gid, "germany", "war_declare", **DECL)
    assert W.war_choices(_gvdb(db, gid)["ie_seq"])
    _act(admin_api, gid, "germany", "war_over")
    st = _gvdb(db, gid)["ie_seq"]
    assert st["war"] is None and not W.war_choices(st)
    assert st["wars_done"][0]["by_hand"] and st["wars_done"][0]["stage"] == "declared"


def test_the_maneuver_ends_by_ie_5b_and_the_peace_follows_by_itself(new_game, admin_api, player_api, db):
    """The hand-over with IE-5b (war_moves.py): its war_end writes the result and the stage
    "ended"; the peace runs on from there with "war" in ie_auto. The maneuver itself has
    no war_step."""
    gid, ge, card = _germany_plays(new_game, admin_api, player_api)
    fr = player_api(SEAT["france"])
    _act(ge, gid, "germany", "war_declare", **DECL)
    c = W.war_choices(_gvdb(db, gid)["ie_seq"])[0]
    _act(fr, gid, "france", "end_choice", id=c["id"], picks=["fight"])
    c = W.war_choices(_gvdb(db, gid)["ie_seq"])[0]
    _act(fr, gid, "france", "end_choice", id=c["id"], picks=["te"])
    st = _gvdb(db, gid)["ie_seq"]
    assert st["war"]["stage"] == "maneuver"
    assert _act(admin_api, gid, "germany", "war_step", ok=False).status_code == 400
    _act(admin_api, gid, "germany", "war_end", how="white")
    for f in ("germany", "france"):                                          # 17.0: the free moves of each
        [c] = W.war_choices(_gvdb(db, gid)["ie_seq"])
        assert (c["kind"], c["who"]) == ("war_free", f)
        _act(admin_api, gid, f, "end_choice", id=c["id"], picks=["done"])
    st = _gvdb(db, gid)["ie_seq"]
    assert st["war"] is None and st["wars_done"][-1]["victory"]["type"] == "white"
    assert st["wars_done"][-1]["result"]["how"] == "white"
    ms = _gvdb(db, gid)["ie_markers"]
    assert {(m["type"], m.get("face")) for m in ms if m["type"].endswith("_truce")} == {("germany_truce", 0),
                                                                                        ("france_truce", 0)}

"""The national characteristics the table still corrected by hand until 30 Dec 2026 (games/ie/national.py):
the UK's Professional Army and Maintaining the Status Quo (33.2), Austria's Arbiter of Italy (33.4),
Russia's Scorched Earth (33.5) and the Ottomans' Tunisia and Tripoli in the Great War (33.6)."""
import copy

import pytest

from app.castle.games.ie import gw_db as GWDB
from app.castle.games.ie import national as NAT
from app.castle.games.ie import sequence as S
from app.castle import models as cm
from tests import test_ie_war as T
from tests.test_ie_war import CARD, _ch, _declared, _eng, _ms, _set
from tests.test_ie_war_findings import (_baseline, _catalogue_back, _edit, _gw_players, _players, _stab,  # noqa: F401
                                        _verdun)

NAT_ON = {"ie_auto": ["nat"]}


def test_the_british_first_army_has_an_innate_plus_one():
    first, indian = {"type": "uk_army_1"}, {"type": "uk_indian_army_1"}
    assert NAT.professional_army(NAT_ON, [first, indian]) == [("Professional Army (33.2)", 1)]
    assert NAT.professional_army(NAT_ON, [indian]) == []
    assert NAT.professional_army(dict(NAT_ON, great_war=True), [first]) == []       # prior to the GW
    assert NAT.professional_army({}, [first]) == []                                 # a game without "nat"


def _uk_attacked(auto, *extra, **boxes):
    ms = _ms(*extra)
    for p, box in boxes.items():
        _set(ms, f"{p}_alliance", f"alliance.{box}")
    gv, _l, _s = _declared(ms, attacker="russia", defender="uk", targets=("canada",))
    eng = _eng(dict(gv, ie_auto=auto))
    eng.run()
    eng.answer(_ch(eng, "war_defend")[0], ["fight"], CARD)
    eng.run()
    return eng


def test_the_uk_defending_asks_neutral_players_who_refuse_at_no_cost():
    eng = _uk_attacked(["nat"], {"kind": "piece", "type": "russia_truce", "space": "pd.ottoman.events", "face": 1})
    calls = {c["data"]["power"]: c for c in _ch(eng, "war_call")}
    # everybody is neutral at the start of the campaign; the Ottomans have a truce with Russia
    assert set(calls) == {"germany", "france", "austria"} and all(c["who"] == "uk" for c in calls.values())
    assert "33.2" in calls["france"]["msg"]
    eng.answer(calls["germany"], ["no"], None)
    for p in ("france", "austria"):
        eng.answer(calls[p], ["call"], None)
    js = {c["who"]: c for c in _ch(eng, "war_join")}
    assert set(js) == {"france", "austria"} and "penalty" not in str(js["austria"]["options"])
    before = copy.deepcopy(eng.ms)
    assert "stays out" in eng.answer(js["austria"], ["refuse"], None)
    assert eng.stab == [] and eng.ms == before
    eng.answer(js["france"], ["join"], {"nid": "IE-020", "name": "a card", "cp": 3})
    assert eng.w["sides"]["defender"] == ["uk", "france"] and eng.w["joined"] == {"france": "defender"}


def test_nobody_else_and_no_other_game_asks_a_neutral():
    assert not _ch(_uk_attacked([]), "war_call")                                    # without "nat"
    gv, _l, _s = _declared(_ms())                                                   # Germany against France
    eng = _eng(dict(gv, **NAT_ON))
    eng.run()
    eng.answer(_ch(eng, "war_defend")[0], ["fight"], CARD)
    eng.run()
    assert not _ch(eng, "war_call")
    # in an alliance, the UK asks its ally (14.0) and the neutrals (33.2), never the other alliance
    eng = _uk_attacked(["nat"], uk="te_aligned", france="te_committed", germany="ta_aligned", austria="ta_aligned")
    calls = {c["data"]["power"]: c for c in _ch(eng, "war_call")}
    assert set(calls) == {"france", "ottoman"} and not calls["france"]["data"].get("free") and calls["ottoman"]["data"]["free"]


def test_austria_liberates_italian_spaces_without_rebels_until_italy_unifies():
    gv = T._gv(_ms())
    args = {"defender": "sardinia", "aim": "liberation", "targets": ["piedmont"]}
    sid = next(s["id"] for s in T.BOARD["spaces"] if "sardinian" in (s.get("nat") or []))
    args["targets"] = [sid]
    told = lambda gv, who="austria": [m for m in T._why(gv, who, **args) if "neither in rebellion" in m]  # noqa: E731
    assert not told(dict(gv, **NAT_ON)) and told(gv) and told(dict(gv, **NAT_ON), "france")
    assert NAT.arbiter(NAT_ON, "austria", ["tuscan"], False) and not NAT.arbiter(NAT_ON, "austria", ["tuscan"], True)
    assert not NAT.arbiter(NAT_ON, "austria", ["serbian"], False)


@pytest.mark.parametrize("nat", [True, False])
def test_the_first_key_russia_loses_costs_nothing(new_game, admin_api, db, nat):
    gid = _verdun(new_game, admin_api, db)
    _baseline(db, gid)
    g = db.get(cm.CastleGame, gid)
    if not nat:
        g.game_variables = dict(g.game_variables, ie_auto=[x for x in S.AUTO if x != "nat"])
        db.commit()
    before = _stab(db, gid, "russia")
    gw = copy.deepcopy(GWDB.state(g))
    assert {"poland", "kiev"} <= set(gw["keys"]["russia"])

    def occupy(*keys):
        _edit(db, gid, add=[{"type": "germany_occupied", "space": k} for k in keys],
              drop=lambda m: m["type"] == "germany_occupied" and m["space"] in ("poland", "kiev"))
        lines = GWDB._key_stability(db, db.get(cm.CastleGame, gid), gw)
        db.commit()
        return lines

    one = occupy("poland")
    if not nat:
        assert "Scorched" not in one[0] and _stab(db, gid, "russia") == before - 1
        return
    assert "Scorched Earth" in one[0] and _stab(db, gid, "russia") == before and gw["scorched"] == "poland"
    occupy("poland", "kiev")                                            # the second one does
    assert _stab(db, gid, "russia") == before - 1
    assert "had cost no stability" in occupy("kiev")[0] and _stab(db, gid, "russia") == before - 1
    occupy("poland", "kiev")                                            # once only
    assert _stab(db, gid, "russia") == before - 2


def test_tunisia_and_tripoli_cost_the_ottomans_nothing():
    gw = {}
    for k in ("tunisia", "tripoli"):
        assert "33.6" in NAT.key_spared(NAT_ON, gw, "ottoman", k, True) and NAT.key_spared(NAT_ON, gw, "ottoman", k, False)
    assert NAT.key_spared(NAT_ON, gw, "ottoman", "egypt", True) is None and NAT.key_spared({}, gw, "ottoman", "tripoli", True) is None
    assert NAT.key_spared(NAT_ON, gw, "france", "tunisia", True) is None and gw == {}

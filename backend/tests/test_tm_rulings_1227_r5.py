"""TM: the owner's rulings of 27 Dec 2026, the last ones, on the real map with only the pieces they need."""
import pytest

from app.castle.games.tm import engagement as E
from tests.test_rules_tm_engagement import Fake, _walk
from tests.test_tm_audit_move import _u
from tests.test_tm_rulings_1227_r1 import _at, _muslims, _n


def _castile_marches(nasrid, na, war, dice=(6, 6), leader="muley_hacen"):
    """Castile goes from Baza to Guadix, Castile's; the Muslim stack in Granada is asked."""
    gv = _muslims("granada", nasrid, na, war, leader=leader, more=[_u("baza", "castile", 2)], ctrl={"guadix": "castile", "baza": "castile"})
    del gv["muley_hacen_zahara"]                       # TM-022 puts the Nasrids at war with Spain for good
    port = Fake(gv, dice=list(dice) + [1] * 40)
    port.turn = lambda: 5
    return port, _walk(port, E.start(port, "baza", "guadix", E.picks_of(gv, "baza", ["castile"]), by="t"), {}, stop=("intercept",))


LEAD = {"item": {"kind": "leader", "id": "muley_hacen"}}


def test_a_leader_at_peace_leads_the_interception_of_the_units_at_war():
    port, st = _castile_marches(2, 2, "north_africa")
    av = st["pending"]["avail"]
    assert st["step"] == "intercept" and st["pending"]["powers"] == ["north_africa"]
    assert {p["cls"].split("|")[0] for p in av if p.get("cls")} == {"north_africa"}            # only the units at war
    assert [p["item"]["id"] for p in av if p.get("lent")] == ["muley_hacen"]
    st = E.answer(port, "muslim", "intercept", {"picks": [p for p in av if p.get("cls")] + [LEAD]})
    assert port.logged("tm_engage_intercept")[0]["br"] == E.best_br([{"kind": "leader", "id": "muley_hacen"}])
    gv = port.gv()
    assert (_n(gv, "guadix", "north_africa"), _n(gv, "guadix", "nasrid"), _n(gv, "granada", "nasrid"), _at(gv, "muley_hacen")) == (2, 0, 2, "guadix")
    assert E.state(gv)["iwin_powers"] == ["north_africa"]
    # and he fights beside them
    defs = E.defenders_in(gv, "guadix", ["castile"])
    assert [m["id"] for f in defs.values() for m in f["leaders"]] == ["muley_hacen"]


def test_he_does_not_go_alone_nor_bring_units_at_peace():
    port, st = _castile_marches(2, 2, "north_africa")
    with pytest.raises(E.Refused, match="is at peace"):
        E.answer(port, "muslim", "intercept", {"picks": [LEAD]})
    nas = E.picks_of(port.gv(), "granada", ["nasrid"])
    with pytest.raises(E.Refused, match="not there"):
        E.answer(port, "muslim", "intercept", {"picks": [p for p in nas if p.get("cls")] + [LEAD]})


def test_with_nobody_at_war_there_is_no_interception_to_lead():
    port, st = _castile_marches(0, 0, "north_africa")                                          # the leader alone
    assert not (st.get("cands") or []) and (st.get("pending") or {}).get("ask") != "intercept"


def test_a_leader_at_war_is_no_lent_one():
    port, st = _castile_marches(2, 0, "nasrid")
    assert st["step"] == "intercept"
    assert not [p for p in st["pending"]["avail"] if p.get("lent")]
    assert [p["item"]["id"] for p in st["pending"]["avail"] if p.get("item")] == ["muley_hacen"]

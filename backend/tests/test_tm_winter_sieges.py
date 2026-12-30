"""TM 18.5: every player's land units go home at the same time, so no going home breaks a siege half way
through the Winter, nor asks its besieger for a retreat the others wait for (the report of 30 Dec 2026:
Spain's units back in Gibraltar "broke" its siege, and Portugal could not send its Winter)."""
from app.castle.games.tm import engagement as E
from app.castle.games.tm import open_questions as OQ
from app.castle.games.tm import sieges as SG
from tests.test_tm_audit2_f import dice
from tests.test_tm_audit3_a import tab  # noqa: F401  (the fixture)
from tests.test_tm_audit_move import _gv, _u

WINTER = {"tm_winter_started_turn": 4, "forced_events_applied_turn": 4}


def _res(**done):
    return {"turn": 4, "done": done, "pending": {}, "started": True}


def _game(tab, inside=3, outside=6, sid="gibraltar", **kw):
    gv = _gv(_u(sid, "castile", inside), _u(sid, "nasrid", outside), _u("jerez", "castile", 6), ctrl={sid: "castile"},
             war=(("spain", "muslim"), ("spain", "nasrid")))
    gv = SG.record(gv, sid, "muslim", ["nasrid"], "spain", ["castile"], 3, 0)
    return tab(gv, who=None, tm_resources=_res(), **WINTER, **kw)


def test_units_back_home_break_no_siege_and_nobody_waits(tab, monkeypatch):
    dice(monkeypatch)
    t = _game(tab)
    assert "gibraltar" in t.gv["tm_sieges"]
    ms = t.gv["tm_markers"] + _u("gibraltar", "castile", 6)             # Spain is home: more inside than outside
    t.put(tm_markers=ms)
    r = t.post("spain", "/tm/resources/roll", key="home:spain", opts={"plan": {}})
    assert r.status_code == 200, r.text
    assert not t.gv.get("tm_siege_retreats") and t.first is None and not t.log("tm_siege_end")
    r = t.post("portugal", "/tm/resources/roll", key="home:portugal", opts={"plan": {}})
    assert r.status_code == 200, r.text
    r = t.post("muslim", "/tm/resources/roll", key="home:muslim", opts={"plan": {}})
    assert r.status_code == 200, r.text
    assert not (E.land_at(t.gv, "gibraltar").get("nasrid") or {}).get("units") and "gibraltar" not in t.gv["tm_sieges"]
    assert not t.log("tm_siege_end") and not t.log("tm_siege_retreat")


def test_a_winter_already_stuck_on_that_retreat_goes_on(tab, monkeypatch):
    dice(monkeypatch)
    t = _game(tab, inside=8, tm_siege_retreats=[{"space": "gibraltar", "player": "muslim", "powers": ["nasrid"], "defender": "spain",
                                                 "destinations": ["malaga", "ronda"]}])
    gv = dict(t.gv, tm_sieges={})
    t.put(**gv)
    assert t.first is None
    r = t.post("portugal", "/tm/resources/roll", key="home:portugal", opts={"plan": {}})
    assert r.status_code == 200, r.text
    assert t.gv["tm_siege_retreats"] == [] and t.gv["tm_sieges"]["gibraltar"]["besieger"] == "muslim"


def test_out_of_the_winter_a_siege_breaks_as_ever():
    gv = _gv(_u("gibraltar", "castile", 6), _u("gibraltar", "nasrid", 3), ctrl={"gibraltar": "castile"}, war=(("spain", "nasrid"),))
    gv = SG.record(gv, "gibraltar", "muslim", ["nasrid"], "spain", ["castile"], 3, 0)
    assert not SG.in_winter(gv, 4) and SG.in_winter(dict(gv, **WINTER), 4)
    assert not SG.in_winter(dict(gv, **WINTER), 5) and not SG.in_winter(dict(gv, tm_winter_done_turn=4, **WINTER), 4)
    new, ev = SG.check(gv, 4)
    assert ev[0]["result"] == "broken"
    if new.get("tm_siege_retreats"):
        assert OQ.first(new, 4)["key"] == OQ.SIEGE_RETREAT and OQ.first(dict(new, **WINTER), 4) is None

"""The move of The Crown of Aragon played as a Headline (a table's report, 29 Dec 2026): Spain sought it on the map
before its Headline was executed, and was told of phases that had nothing to do with it."""
import json

from app.castle.games.tm import events as EV
from tests.test_tm_audit2_c import table  # noqa: F401  (the fixture)

ARAGON = "aragon|inf|R"


def _why(t, frm="zaragoza", cls=ARAGON, n=3):
    return t.call("spain", "GET", "/tm/move-targets", **{"from": frm, "picks": json.dumps([{"cls": cls, "n": n}])}).get("why")


def _here(t, sid, cls=("aragon.inf", "R")):
    return sum(int(m.get("v") or 1) for m in t.gv["tm_markers"] if m.get("space") == sid and m.get("kind") == "unit"
               and m["ctype"].startswith(cls[0]) and m.get("face") == cls[1])


def test_three_of_the_four_regulars_of_zaragoza_by_the_headline(table):  # noqa: F811
    t = table()
    t.headlines(("spain", "TM-007", "TM-055"), ("france", "TM-081", "TM-093"), turn=3)
    assert "Play your Headline first" in _why(t)
    r = t.move("spain", "zaragoza", "valencia", ARAGON, 3, code=400)
    assert "Play your Headline first" in r["detail"]
    t.headline("spain")
    assert "answer it in Now" in _why(t)
    t.answer("spain", option=["move"])
    t.answer("spain", **{"from": ["aragon|zaragoza"]})
    f = EV.pending(t.gv)["form"]["fields"][0]
    assert f["key"] == "units" and f["count"]
    n0, here = _here(t, "zaragoza"), [o["value"] for o in f["options"] if o["value"].startswith(ARAGON + "|")]
    assert n0 == 4 and len(here) == 4
    t.answer("spain", units=here[:3])
    dest = EV.pending(t.gv)["form"]["fields"][0]
    assert dest["key"] == "dest" and "palermo" in [o["value"] for o in dest["options"]]
    was = _here(t, "palermo")
    t.answer("spain", dest=["palermo"])
    assert (_here(t, "zaragoza"), _here(t, "palermo")) == (1, was + 3)
    assert not EV.pending(t.gv) and t.left("spain") == 2          # "then take 2 CP of actions"


def test_what_the_others_are_told(table):  # noqa: F811
    """A Headline that waits for the one before it; whoever has played his, or has none, is told of the phases."""
    t = table()
    t.headlines(("france", "TM-081", "TM-093"), ("spain", "TM-007", "TM-055"), turn=3)
    assert "waits for those before it" in _why(t)
    ph = t.phase()
    ph.status = "pending"
    t.db.commit()
    assert "not revealed yet" in _why(t)
    t.phase().status = "revealed"
    t.db.commit()
    ph = t.phase()
    next(s for s in ph.submissions if s.player.faction == "spain").headline_played = True
    t.db.commit()
    assert "Moves are made in the Action Phase" in _why(t)

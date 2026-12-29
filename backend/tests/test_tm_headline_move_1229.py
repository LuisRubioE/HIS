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


# ── the Headlines execute themselves when their rank comes (the owner, 29 Dec 2026) ──
def _choose(t, turn=3, **cards):
    """Every player chooses through the page; the last choice reveals them."""
    t.ready("spain", turn, cards)
    ph = t.phase()
    ph.status, ph.current_rank, ph.extra_state = "pending", 0, {}
    t.db.commit()
    for f, (h, s) in cards.items():
        t.call(f, "POST", "/tm/headlines/submit", json={"headline_card_instance_id": t.inst(h).id, "support_card_instance_id": t.inst(s).id})
    return t.phase()


FOUR = dict(spain=("TM-007", "TM-093"), france=("TM-081", "TM-055"), portugal=("TM-084", "TM-086"), muslim=("TM-088", "TM-089"))


def _ranks(t):
    return {s.rank: s for s in t.phase().submissions}


def test_each_headline_is_executed_when_its_rank_comes(table):  # noqa: F811
    t = table()
    ph = _choose(t, **FOUR)
    assert ph.status == "revealed" and ph.extra_state["auto"]
    seen = []
    for _ in range(20):
        ph, r = t.phase(), _ranks(t)
        if ph.status != "revealed" or ph.current_rank == 4:
            break
        who, es, p = r[ph.current_rank].player.faction, ph.extra_state, EV.pending(t.gv)
        if ph.current_rank == 2 and es.get("rank2_outcome") == "admin_tradeoff" and not es.get("rank2_admin_tradeoff"):
            assert not r[2].headline_played                       # a choice of his: his event waits for it (10)
            t.call(who, "POST", "/tm/headlines/admin-tradeoff", json={"accept": False})
            continue
        assert r[ph.current_rank].headline_played                 # nobody pressed anything
        if who not in seen:
            seen.append(who)
        # the button of a page of before: nothing twice, and no error
        n = len(t.logs("play_event"))
        t.call(who, "POST", "/tm/headlines/play-current", json={"notes": ""})
        assert len(t.logs("play_event")) == n
        if p:
            t.answer(p.get("asks") or p["player"], **{f["key"]: [o["value"] for o in f["options"][:max(1, f["min"])]] for f in p["form"]["fields"]})
        elif es.get("waiting"):
            t.call(es["waiting"], "POST", "/tm/headlines/end-impulse", json={})
    assert t.phase().current_rank == 4 and len(seen) == 3
    assert not any(s.headline_card.state == "headlines_committed" for s in t.phase().submissions)


def test_what_still_waits_for_its_button(table):  # noqa: F811
    """A turn revealed before this, and a table that does its events by hand."""
    t = table()
    t.set(tm_rules={"enforce": False})
    ph = _choose(t, **FOUR)
    assert ph.current_rank == 1 and not _ranks(t)[1].headline_played
    t.set(tm_rules={})
    ph = t.phase()
    ph.extra_state = {}
    t.db.commit()
    t.call("moderator", "PATCH", "/variables", json={"game_variables": {"note": 1}})
    assert not _ranks(t)[1].headline_played
    t.call(_ranks(t)[1].player.faction, "POST", "/tm/headlines/play-current", json={"notes": ""})
    assert _ranks(t)[1].headline_played


def test_a_headline_the_moderator_moved_and_gave_back(table):  # noqa: F811
    t = table()
    t.set(tm_rules={"enforce": False})
    _choose(t, **FOUR)
    one = _ranks(t)[1]
    cid, who = one.headline_card_instance_id, one.player.faction
    move = lambda **kw: t.call("moderator", "POST", "/admin/move-card", json={"instance_id": cid, **kw})
    move(target_state="discarded")
    t.set(tm_rules={})
    t.call("moderator", "PATCH", "/variables", json={"game_variables": {"note": 1}})
    assert not _ranks(t)[1].headline_played                       # not passed over: he may give it back
    move(target_state="in_hand", target_faction=who)
    assert _ranks(t)[1].headline_played

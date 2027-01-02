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


def test_isabella_leaves_valladolid_with_her_troops(table):  # noqa: F811
    """1 Jan 2027: a table wanted Isabella and all her troops in Seville, and she went alone: the form opened with no
    unit chosen and the destinations said nothing of who was going. Now it opens with all that may go (5.1)."""
    t = table()
    t.headlines(("spain", "TM-007", "TM-055"), ("france", "TM-081", "TM-093"), turn=3)
    t.headline("spain")
    form = lambda: EV.pending(t.gv)["form"]
    step = lambda: EV.pending(t.gv)["data"]["step"]
    preset = lambda: {f["key"]: f["preset"] for f in form()["fields"]}
    t.answer("spain", option=["move"])
    t.answer("spain", **{"from": ["castile|valladolid"]})
    all5 = {"castile|cav||1", "castile|inf|M|1", "castile|inf|M|2", "castile|inf|R|1", "castile|inf|R|2"}
    assert set(preset()["units"]) == all5 and preset()["leader"] == ["isabella"]
    assert form()["mover"] == "valladolid" and form()["open"] and form()["go"] == "Choose where they go"
    # the leader alone: still legal, and said
    t.answer("spain", leader=["isabella"])
    assert step() == "mv_dest" and "only Isabella" in form()["private"] and "The 5 units there stay" in form()["private"]
    # what he is choosing is his: the others see neither who goes nor what was proposed
    from app.castle.schemas import tm_event_for
    seen = json.dumps(tm_event_for(EV.pending(t.gv), ["france"]))
    assert "only Isabella" not in seen and "isabella" not in seen
    t.answer("spain", **form()["back"])
    assert step() == "mv_units" and preset() == {"units": [], "leader": ["isabella"]}
    assert "preset" not in json.dumps(tm_event_for(EV.pending(t.gv), ["france"]))
    t.answer("spain", units=sorted(all5), leader=["isabella"])
    assert form()["private"].startswith("Leaving Valladolid: ") and "Isabella" in form()["private"]
    was = {c: _here(t, "seville", c) for c in (("castile.inf", "R"), ("castile.inf", "M"))}
    t.answer("spain", dest=["seville"])
    assert [_here(t, "seville", c) - n for c, n in was.items()] == [2, 2]
    assert not any(m.get("space") == "valladolid" and m.get("kind") in ("unit", "leader") for m in t.gv["tm_markers"])
    assert not EV.pending(t.gv)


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


# ── with nothing left to spend there is nothing to end (a table, 30 Dec 2026): "this event can never be extended" (10) ──
def _aragon(t):
    """Spain's Crown of Aragon resolved on the map, its 2 CP to spend; France's Headline comes next."""
    t.headlines(("spain", "TM-007", "TM-055"), ("france", "TM-081", "TM-093"), turn=3)
    t.phase().extra_state = dict(t.phase().extra_state or {}, auto=True, rank2_admin_tradeoff="declined")
    t.db.commit()
    t.headline("spain")
    if EV.pending(t.gv):
        t.answer("spain", option=["move"])
        t.answer("spain", **{"from": ["aragon|zaragoza"]})
        t.answer("spain", units=[o["value"] for o in EV.pending(t.gv)["form"]["fields"][0]["options"] if o["value"].startswith(ARAGON + "|")][:1])
        t.answer("spain", dest=["palermo"])
    assert t.left("spain") == 2 and t.phase().extra_state["waiting"] == "spain" and t.phase().current_rank == 1


def _refresh(t):
    """What any write of the game does (castle/commands.py)."""
    from app.castle.derived import refresh
    refresh(t.db, t.game())
    t.db.commit()


def _over(t):
    ph = t.phase()
    return (ph.extra_state or {}).get("waiting") != "spain" and ph.current_rank >= 2


def _next_played(t):
    return next(s for s in t.phase().submissions if s.player.faction == "france").headline_played


def test_the_last_cp_spent_on_a_move_ends_the_headline(table):  # noqa: F811
    t = table()
    _aragon(t)
    t.move("spain", "zaragoza", "teruel", ARAGON, 1)
    assert t.left("spain") == 1 and not _over(t) and not _next_played(t)      # a CP left: his to use, or the button's
    t.move("spain", "zaragoza", "teruel", ARAGON, 1)
    assert _over(t) and _next_played(t)                                       # and France's comes at once
    assert len(t.logs("headlines_impulse_over")) == 1


def test_a_headline_left_waiting_before_this_goes_on_with_the_next_write(table):  # noqa: F811
    t = table()
    _aragon(t)
    st = json.loads(json.dumps(t.gv["tm_impulse"]))
    st["log"][-1]["spent"] = [{"action": "move", "cp": 2}]
    t.set(tm_impulse=st)                                                      # no command of the game: nothing recomputed
    assert t.left("spain") == 0 and not _over(t)
    _refresh(t)
    assert _over(t) and _next_played(t)


def _fleet(t):
    """Two Spanish squadrons in two ports, no naval leader and no Nao, with 1 CP left in the Headline."""
    from app.castle.games.tm import naval as N
    _aragon(t)
    t.set(tm_markers=[m for m in t.gv["tm_markers"] if not (N._ns(m) or N.leader_power(m) or m.get("kind") == "nao")])
    t.put("denia", ("spain.ns", 1, "S"))
    t.put("corunna", ("spain.ns", 1, "S"))
    t.move("spain", "zaragoza", "teruel", ARAGON, 1)
    assert t.left("spain") == 1


SHIP = "spain|ns|S"


def test_a_naval_move_waits_for_the_other_ships(table):  # noqa: F811
    """16.1: every ship of the navy moves on the one Naval Move, at no further CP: nothing is closed under them."""
    t = table()
    _fleet(t)
    t.move("spain", "denia", "lion", SHIP)
    assert t.left("spain") == 0 and not _over(t)                              # the squadron of Corunna may still move
    t.move("spain", "corunna", "portuguese", SHIP)
    assert _over(t) and _next_played(t)


def test_a_naval_move_with_ships_that_stay(table):  # noqa: F811
    t = table()
    _fleet(t)
    t.move("spain", "denia", "lion", SHIP)
    t.call("spain", "POST", "/tm/headlines/end-impulse", json={})             # they need not move: he says so
    assert _over(t)


def test_the_naval_move_of_the_menu_does_not_close_before_the_ships_move(table):  # noqa: F811
    t = table()
    _fleet(t)
    menu = t.call("spain", "GET", "/tm/actions")
    row = next(a for a in menu["actions"] if a["key"] == "naval_move")
    t.act("spain", "naval_move", row["choices"][0]["value"])
    assert t.left("spain") == 0 and not _over(t)
    for _ in range(3):
        for frm, to in (("denia", "lion"), ("corunna", "portuguese")):
            if not _over(t) and any(m.get("space") == frm and m.get("ctype") == "spain.ns" for m in t.gv["tm_markers"]):
                t.move("spain", frm, to, SHIP)
    assert _over(t) and _next_played(t)


def test_what_an_answer_with_no_line_says_to_the_moderator():
    """1 Jan 2027: "there is no earlier point", and there were four: the list names what each answer said, and
    never a card of a hand."""
    words = EV.answer_words({"units": ["castile|inf|R|1", "castile|inf|R|2", "castile|cav||1"], "leader": ["isabella"]})
    assert words.startswith("2 Castile regulars, 1 Castile cavalry, ") and "Isabella" in words
    assert EV.answer_words({"from": ["castile|valladolid"]}) == "Valladolid" and EV.answer_words({"dest": ["none"]}) == "back, or none"
    assert EV.answer_words({"card": ["123"], "option": ["move"]}) == "" == EV.answer_words(None)

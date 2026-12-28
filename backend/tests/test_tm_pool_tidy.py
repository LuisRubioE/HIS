"""5.3: an event that places its units one 1-value counter at a time must not take
more counters of a type than the force pool holds (the audit of 16 Dec 2026: The
Alhambra of Granada left seven Nasrid 1-value regulars on a board of six)."""
import collections

from app.castle.games.tm import spring as SP


def _u(sid, ct, face="R"):
    return {"kind": "unit", "space": sid, "ctype": ct, "v": int(ct.rsplit(".", 1)[1]) if ct.split(".")[1] == "inf" else 1,
            "face": face}


def test_overdrawn_counters_are_made_change_with_each_stack_kept():
    ms = [_u("granada", "nasrid.inf.1") for _ in range(3)] + [_u("albox", "nasrid.inf.1") for _ in range(4)] \
        + [_u("malaga", "nasrid.inf.1", "M")]
    out = SP.tidy_pool(ms)
    n = collections.Counter(m["ctype"] for m in out if m["kind"] == "unit")
    assert n["nasrid.inf.1"] <= 6
    total = collections.Counter()
    for m in out:
        total[(m["space"], m["face"])] += m["v"]
    assert total == {("granada", "R"): 3, ("albox", "R"): 4, ("malaga", "M"): 1}


def test_nothing_changes_within_the_pool():
    ms = [_u("granada", "nasrid.inf.1") for _ in range(2)]
    assert SP.tidy_pool(ms) is ms


def test_regulars_and_militia_share_their_counters_when_made_change():
    # the audit (seed 604): militia and regulars of one power, 1-value counters on both
    # faces; each face alone could not be re-made while the other's 1s stayed
    ms = [_u("agadir", "north_africa.inf.1") for _ in range(4)] + [_u("anfa", "north_africa.inf.1") for _ in range(4)] \
        + [_u("fez", "north_africa.inf.1", "M") for _ in range(4)] + [_u("melilla", "north_africa.inf.1", "M")]
    out = SP.tidy_pool(ms)
    assert not SP.overdrawn(out)
    total = collections.Counter()
    for m in out:
        total[(m["space"], m["face"])] += m["v"]
    assert total == {("agadir", "R"): 4, ("anfa", "R"): 4, ("fez", "M"): 4, ("melilla", "M"): 1}


def test_an_event_receives_only_the_units_the_pool_has():
    # 5.3: "If through an Event or resource you should receive units and you do not have
    # enough units in your force pool, you only receive the ones you have."
    # ten stacks of 1 to 3 (six 1s held back in the set-aside box) leave no room for more 1s
    before = [_u(s, "north_africa.inf.1") for s in ("a1", "a2", "a3", "a4", "a5", "a6")] \
        + [_u("set_aside", "north_africa.inf.1") for _ in range(6)] \
        + [_u(s, "north_africa.inf.2") for s in ("b1", "b2", "b3", "b4", "b5", "b6")]
    assert not SP.overdrawn(before)
    added = [_u("agadir", "north_africa.inf.1") for _ in range(3)]
    out, dropped = SP.fit_pool(before + added, SP.class_totals(before))
    assert not SP.overdrawn(out)
    got = sum(m["v"] for m in out if m["space"] == "agadir")
    assert got + len(dropped) == 3 and dropped and got >= 0
    # what was there before the event is all still there
    for s in ("a1", "a2", "a3", "a4", "a5", "a6", "b1", "b6"):
        assert sum(m["v"] for m in out if m["space"] == s) == sum(m["v"] for m in before if m["space"] == s)
    assert sum(1 for m in out if m["space"] == "set_aside") == 6


def test_a_loss_the_counters_cannot_show_costs_one_more_unit():
    # 5.3: "that power loses additional units from the space where the combat ... is
    # occurring until a number is reached that can be represented with the available
    # counters". Nasrid regulars: a 2 at Granada, every 1 and 2 elsewhere in use.
    from app.castle.games.tm import engagement as E
    others = [_u(s, "nasrid.inf.1") for s in ("a1", "a2", "a3", "a4", "a5", "a6")] \
        + [_u(s, "nasrid.inf.2") for s in ("b1", "b2", "b3")]
    gv = {"tm_markers": others + [_u("granada", "nasrid.inf.2")]}
    left, short = E.remove_units(gv, "granada", [{"cls": "nasrid|inf|R", "n": 1}])
    out = left["tm_markers"]
    assert not SP.overdrawn(out)
    assert sum(m["v"] for m in out if m["space"] == "granada") == 0
    assert short == [{"cls": "nasrid|inf|R", "n": 1}]
    assert "1 more" in E.short_note(short)


def test_a_loss_makes_change_with_the_militia_first():
    # the 2 at Granada becomes a 1 by giving a militia stack of 1+1 a 2 instead
    from app.castle.games.tm import engagement as E
    others = [_u(s, "nasrid.inf.1") for s in ("a1", "a2", "a3", "a4")] \
        + [_u("m1", "nasrid.inf.1", "M"), _u("m1", "nasrid.inf.1", "M")] \
        + [_u(s, "nasrid.inf.2") for s in ("b1", "b2")]
    gv = {"tm_markers": others + [_u("granada", "nasrid.inf.2")]}
    left, short = E.remove_units(gv, "granada", [{"cls": "nasrid|inf|R", "n": 1}])
    out = left["tm_markers"]
    assert not SP.overdrawn(out) and not short
    assert sum(m["v"] for m in out if m["space"] == "granada") == 1
    assert sum(m["v"] for m in out if m["space"] == "m1") == 2


def test_militia_disbanded_in_the_winter_never_overdraw_the_pool():
    # the audit of 16 Dec 2026: a militia 2 that lost one became a 1 the pool no longer had
    from types import SimpleNamespace as NS
    from app.castle import deck_engine as de
    others = [_u(s, "nasrid.inf.1") for s in ("a1", "a2", "a3", "a4", "a5", "a6")] \
        + [_u(s, "nasrid.inf.2") for s in ("b1", "b2", "b3")]
    ms = others + [_u("granada", "nasrid.inf.2", "M")]
    b = NS(player_of=lambda pw: "muslim")
    took = de._tm_remove_militia(ms, "muslim", "granada", 1, b)
    assert took == 1 and not SP.overdrawn(ms)
    assert sum(m["v"] for m in ms if m["space"] == "granada") == 0      # 5.3: the 1 left cannot be shown
    assert all(sum(m["v"] for m in ms if m["space"] == s) == 1 for s in ("a1", "a6"))


def test_a_militia_counter_splits_when_the_regulars_hold_every_1_counter():
    """17.1: the audit of 16 Dec 2026 could not move one Aragonese militia off a 2-counter
    (the 18.5 plan, a TM-007 move) while Aragonese regulars held all eight 1-counters
    in pairs that a 2-counter could stand for."""
    from app.castle.games.tm import moves as MV
    ms = [_u(sid, "aragon.inf.1") for sid in ("valencia", "zaragoza", "barcelona", "gerona") for _ in range(2)] \
        + [_u("teruel", "aragon.inf.2", "M")]
    assert MV._split_options(ms, "teruel", "aragon|inf|M") == [1, 2]
    out, err = MV._shift(ms, "teruel", "aragon|inf|M", 1, "calatayud")
    assert err is None and not SP.overdrawn(out)
    total = collections.Counter()
    for m in out:
        total[(m["space"], m["face"])] += m["v"]
    assert total[("teruel", "M")] == 1 and total[("calatayud", "M")] == 1
    assert all(total[(s, "R")] == 2 for s in ("valencia", "zaragoza", "barcelona", "gerona"))

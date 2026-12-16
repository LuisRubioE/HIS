"""21.7 and the Papacy addendum: Papal land units never leave the Papal home spaces (but in
Cesare Borgia's formation when he serves the Papacy's ally, and in the Muslim's Borgia
regime). The audit of 16 Dec 2026 wintered Papal regulars from Rome in Gibraltar."""
import copy

from app.castle import deck_engine as de
from app.castle.games.tm import battle as B
from app.castle.games.tm import movecheck as C
from app.castle.games.tm import winter_home as WH

D = de._tm_board_def()
REG = "papacy.reg.2-1"


def _gv(ally="france"):
    return {"tm_board": True, "tm_markers": copy.deepcopy(D["initial"]), "papacy_ally": ally}


def _papal_warning(gv, frm, to, picks):
    return any("Papal home spaces" in w for w in C.check(gv, 2, frm, to, picks)["hard"])


def test_papal_units_do_not_move_out_of_the_papal_home_spaces():
    gv = _gv()
    pick = [{"cls": "papacy|reg|", "n": 1}]
    assert _papal_warning(gv, "rome", "siena", pick)
    assert not _papal_warning(gv, "rome", "ancona", pick)              # Ancona is a Papal home space
    # with Borgia serving the Papacy's ally, his formation may leave
    gv["tm_markers"].append({"kind": "leader", "id": "borgia", "space": "rome"})
    gv["tm_borgia_by"] = "france"
    assert not _papal_warning(gv, "rome", "siena", pick + [{"item": {"kind": "leader", "id": "borgia"}}])
    assert _papal_warning(gv, "rome", "siena", pick)                   # without him, not
    gv["tm_borgia_by"] = "spain"                                       # Borgia serves another power
    assert _papal_warning(gv, "rome", "siena", pick + [{"item": {"kind": "leader", "id": "borgia"}}])


def test_papal_units_retreating_out_of_the_papal_home_spaces_are_eliminated():
    gv = _gv()
    regs = [{"cls": "papacy|reg|", "n": 2}]
    assert B._papal_stay_home(gv, "siena", regs)
    assert not B._papal_stay_home(gv, "ancona", regs)
    assert not B._papal_stay_home(gv, "siena", [{"cls": "france|reg|", "n": 2}])
    gv["tm_borgia_by"] = "france"
    assert not B._papal_stay_home(gv, "siena", regs + [{"item": {"kind": "leader", "id": "borgia"}}])


def test_papal_units_winter_in_the_papal_home_spaces_only():
    gv = _gv()                                    # the Papacy allied to France: French markers on its spaces
    sts = {s["space"]: s for s in WH.stacks(gv, 1, "france") if s["power"] == "papacy"}
    assert "rome" not in sts                      # in Rome, a Papal home key under the ally's marker: they stay
    assert sts["ravenna"]["home"] == ["rome"] and sts["ravenna"]["stay"] == 1
    assert WH.home_keys(gv, 1, "papacy") == ["rome"]                   # never the ally's keys
    # Rome the Muslim's: Ravenna takes them without limit
    de._tm_set_control(gv["tm_markers"], D, "rome", "north_africa")
    gv["tm_markers"] += [{"kind": "unit", "space": "ravenna", "ctype": REG, "v": 2} for _ in range(3)]
    sts = {s["space"]: s for s in WH.stacks(gv, 1, "france") if s["power"] == "papacy"}
    assert "ravenna" not in sts and "ravenna" in WH.home_keys(gv, 1, "papacy")


def test_an_allied_minor_s_units_stay_in_its_home_key_under_the_ally_s_marker():
    """The same reading for every minor: Venice's units in Venice under French markers
    are in their own home key."""
    from app.castle.games.tm import minors as MN
    gv, _j = MN.apply(_gv(), "venice", "event", "france", None, {}, lambda n: [6] * n, 2)
    assert de._TmBoard(type("G", (), {"game_variables": gv})(), 2).controller("venice") == "france"
    assert not [s for s in WH.stacks(gv, 2, "france") if s["power"] == "venice" and s["space"] == "venice"]


def test_paris_is_a_french_home_key_in_the_winter():
    """21.7 Paris and French Keys: "the same characteristics as a French home key" (the
    audit of 16 Dec 2026 sent ten French units out of Paris in the Winter)."""
    gv = _gv()
    gv["tm_markers"] += [{"kind": "unit", "space": "paris", "ctype": "france.inf.2", "v": 2, "face": "R"}]
    assert not [s for s in WH.stacks(gv, 1, "france") if s["space"] == "paris"]
    assert "paris" in WH.home_keys(gv, 1, "france")


def test_a_minor_s_units_in_their_ally_s_key_may_stay_or_go_to_their_own():
    """The moderator's ruling of 17 Dec 2026: Navarre's units in Lyon (France allied) may stay
    or go to Pamplona; in Pamplona they never move."""
    gv = _gv()
    gv["tm_minors"] = {"navarre": {"control": "france"}}
    for sid in ("pamplona", "saint_jean_pied_de_port", "tudela"):
        de._tm_set_control(gv["tm_markers"], D, sid, "france")
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") == "unit" and m.get("space") in ("lyon", "pamplona"))]
    gv["tm_markers"] += [{"kind": "unit", "space": s, "ctype": "navarre.reg.2-1", "v": 2} for s in ("lyon", "pamplona")]
    sts = {s["space"]: s for s in WH.stacks(gv, 1, "france") if s["power"] == "navarre"}
    assert "pamplona" not in sts
    assert sts["lyon"]["status"] == "may" and "pamplona" in sts["lyon"]["home"]


def test_paris_takes_no_plague_unrest_or_event_and_no_other_power_controls_it():
    from app.castle.games.tm import events as EV, diplomacy as DP, actions as A
    assert "paris" not in EV._main_spaces()
    assert "paris" not in DP.unrest_options(_gv(), 1, "france")
    gv = _gv()
    gv["tm_markers"] += [{"kind": "unit", "space": "orleans", "ctype": "castile.inf.4", "v": 4, "face": "R"}]
    assert "paris" not in [o["value"] for o in A.choices(gv, 3, "spain", "control")]


# ── the Papacy addendum, points 4 and 6 to 11 (papal_front) ──────────────────

def _front_gv():
    """The Papacy allied to France (French markers on its spaces); Spain at war with the
    Papacy only, Portugal at war with France only."""
    from app.castle.games.tm import diplomacy as DIP
    gv = _gv("france")
    DIP._set_relation(gv, "spain", "papacy", "war")
    DIP._set_relation(gv, "spain", "france", None)
    DIP._set_relation(gv, "portugal", "france", "war")
    DIP._set_relation(gv, "portugal", "papacy", None)
    return gv


def test_only_a_power_at_war_with_the_papacy_controls_a_papal_home_space():
    from app.castle.games.tm import papal_front as PF
    gv = _front_gv()
    assert PF.may_control(gv, "spain", "rome") and PF.may_control(gv, "spain", "ancona")
    assert not PF.may_control(gv, "portugal", "rome")             # 8: at war with the ally only
    assert PF.may_control(gv, "portugal", "siena")                # elsewhere, the usual rules
    gv["tm_borgia_papacy"] = True                                 # the Muslim's regime: 21.7's own rules
    from app.castle.games.tm import borgia as BG
    gv[BG.REGIME] = gv.pop("tm_borgia_papacy")
    assert PF.may_control(gv, "portugal", "rome")


def test_the_ally_and_a_power_at_war_with_the_papacy_fight_in_the_papal_home_spaces():
    from app.castle.games.tm import engagement as E
    from app.castle.games.tm import papal_front as PF
    gv = _front_gv()
    assert not E.at_war(gv, "spain", "france")
    assert PF.front(gv, "spain", "france", "rome") and PF.front(gv, "france", "spain", "ravenna")
    assert not PF.front(gv, "spain", "france", "siena")           # only there
    assert not PF.front(gv, "portugal", "france", "rome")         # Portugal is not at war with the Papacy
    assert set(E.defenders_in(gv, "rome", ["spain"])) >= {"papacy"}
    gv["tm_markers"].append({"kind": "unit", "space": "rome", "ctype": "france.inf.2", "v": 2, "face": "R"})
    assert {"papacy", "france"} <= set(E.defenders_in(gv, "rome", ["spain"]))


def test_the_papal_units_defend_as_the_ally_s_allies_against_its_enemies():
    from app.castle.games.tm import engagement as E
    gv = _front_gv()
    assert "papacy" in E.defenders_in(gv, "rome", ["portugal"])   # 8
    from app.castle.games.tm import diplomacy as DIP
    DIP._set_relation(gv, "portugal", "france", None)
    assert "papacy" not in E.defenders_in(gv, "rome", ["portugal"])


def test_the_ally_s_squadrons_are_joint_with_the_papacy_s_in_two_sea_zones():
    from app.castle.games.tm import assault as A
    gv = _front_gv()
    before = {sea: A.squadrons(gv, sea, "france") for sea in ("tyrrhenian", "lion")}
    for sea in ("tyrrhenian", "lion"):
        gv["tm_markers"] += [{"kind": "unit", "space": sea, "ctype": "france.ns", "v": 1, "face": "S"},
                             {"kind": "unit", "space": sea, "ctype": "papacy.ns", "v": 1, "face": "S"}]
    assert A.squadrons(gv, "tyrrhenian", "france") == before["tyrrhenian"] + 2
    assert A.squadrons(gv, "tyrrhenian", "papacy") == A.squadrons(gv, "tyrrhenian", "france")
    assert A.squadrons(gv, "lion", "france") == before["lion"] + 1              # elsewhere, each its own
    assert A.squadrons(gv, "tyrrhenian", "spain") == 0


def test_a_christian_conquest_of_rome_ends_the_muslim_s_papacy():
    from app.castle.games.tm import borgia as BG
    from app.castle.games.tm import rome as R
    gv = _gv("france")
    gv[BG.REGIME] = {"by": "muslim"}
    gv, j = R._christian_conquest(gv, 3, "spain")
    rep = j[0][1]
    assert "muslim_papacy_ended" in rep and not BG.active(gv) and gv["papacy_ally"] == "spain"


def test_an_allied_minor_s_units_enter_and_winter_in_paris():
    """The moderator's ruling of 17 Dec 2026: Navarre's units, France's allies, may winter in
    Paris; the audit found them refused entry into French spaces (friendliness one way only)."""
    from app.castle.games.tm import engagement as E
    gv = _gv()
    gv["tm_minors"] = {"navarre": {"control": "france"}}
    assert E.friendly(gv, "navarre", "france") and E.friendly(gv, "france", "navarre")
    assert not E.friendly(gv, "navarre", "spain") and not E.friendly(gv, "venice", "navarre")
    gv["tm_markers"] += [{"kind": "unit", "space": "orleans", "ctype": "navarre.reg.2-1", "v": 2}]
    assert not C.check(gv, 2, "orleans", "paris", [{"cls": "navarre|reg|", "n": 2}])["hard"]
    gv["tm_markers"] += [{"kind": "unit", "space": "paris", "ctype": "navarre.reg.2-1", "v": 2}]
    sts = {s["space"]: s for s in WH.stacks(gv, 1, "france") if s["power"] == "navarre"}
    assert sts["paris"]["status"] == "may" and "paris" in WH.home_keys(gv, 1, "navarre")

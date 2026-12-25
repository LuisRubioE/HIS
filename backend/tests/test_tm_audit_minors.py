"""TM: the audit of 24 Dec 2026 on the minor powers (21), diplomacy and war (9), and the
Naples spaces before the Death of Ferrante, one case for each correction."""
import copy
from types import SimpleNamespace as NS

import pytest

from app.castle import deck_engine as de
from app.castle.games.tm import actions as A
from app.castle.games.tm import battle as B
from app.castle.games.tm import borgia as BG
from app.castle.games.tm import deals as TD
from app.castle.games.tm import diplomacy as DIP
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import minors as MN
from app.castle.games.tm import movecheck as C
from app.castle.games.tm import rome as R
from tests.test_rules_tm_deals import Port as DealFake
from tests.test_rules_tm_engagement import D, _board
from tests.test_rules_tm_events import FakeEv, FakeHands, _gv, _n, _own, _play
from tests.test_rules_tm_ransom_war import FakePort, card
from tests.test_tm_play_a import _api, _game, _get, _impulse, _imp

NAPLES_LATE = ("gaeta", "cerignola", "garigliano")


def _unit(space, ctype, v=1, **kw):
    return dict({"kind": "unit", "space": space, "ctype": ctype, "v": v}, **kw)


def _ctrl(gv, sid):
    b = E.board(gv, 1)
    return b.player_of(b.controller(sid)) or b.controller(sid)


def _ally(gv, m, power):
    """The minor allied to this power, with the markers of its spaces."""
    gv["tm_minors"] = dict(gv.get("tm_minors") or {}, **{m: {"control": power}})
    for s, sp in D["spaces"].items():
        if sp.get("home") == m:
            _own(gv, s, power)
    return gv


def _at(gv, ctype):
    return sorted(m["space"] for m in gv["tm_markers"] if m.get("ctype") == ctype)


# ── 21.4 Deactivation (MINORS-2, DIPLO-6, MINORS-7) ──────────────────────────

def test_deactivation_moves_the_units():
    gv = _ally(_gv(france=[("genoa", 2, "france.inf.1")]), "genoa", "france")
    gv["tm_markers"] += [_unit("nice", "genoa.reg.2-1", 2), _unit("lion", "genoa.ns")]
    rep = MN.deactivate(gv, "genoa", 1)
    assert _ctrl(gv, "genoa") == "genoa" and _ctrl(gv, "bastia") == "genoa"
    assert "genoa" not in _at(gv, "france.inf.1") and len(rep["displaced"]) >= 1      # 12.5
    assert _at(gv, "genoa.reg.2-1")[0] in ("genoa", "bastia")                         # a fortified home space
    assert _at(gv, "genoa.ns")[0] in ("genoa", "bastia") and len(rep["returned"]) == 2


def test_a_minor_that_changes_hands_is_deactivated_first():
    gv = _ally(_gv(france=[("genoa", 2, "france.inf.1")]), "genoa", "france")
    gv["tm_markers"].append(_unit("nice", "genoa.reg.2-1", 2))
    new, j = MN.apply(gv, "genoa", "all", None, None, {"spain": 9}, lambda n: [1] * n, 1)
    assert j["ally"] == "aragon" or E.player_of(j["ally"]) == "spain"
    assert _n(NS(_gv=new), "genoa", "france") == 0 and _ctrl(new, "genoa") == "spain"
    assert _at(new, "genoa.reg.2-1") != ["nice"] and j["displaced"] and j["returned"]


def test_the_ally_of_the_papacy_who_joins_the_muslim_leaves_its_spaces():
    gv = _board(france=[("rome", 1, "france.inf.1")])
    gv["papacy_ally"] = "france"
    for s in ("rome", "ravenna", "ancona"):
        _own(gv, s, "france")
    DIP._set_relation(gv, "france", "north_africa", None)
    port = DealFake(gv)
    port.drawn = []
    port.draw_to_hand = lambda f, deck: port.drawn.append((f, deck)) or True
    TD.apply(port, "france", "muslim", [{"kind": "alliance", "a": "france", "b": "north_africa"}])
    assert port.drawn == [("muslim", "main")]                   # 21.7, Muslim Alliance
    assert MN.papacy_ally(port._gv) != "france" and _ctrl(port._gv, "rome") == "papacy"
    assert not any(m.get("space") == "rome" and m.get("ctype") == "france.inf.1" for m in port._gv["tm_markers"])


# ── 21.2 Activation (MINORS-3, DIPLO-4, MINORS-11) ───────────────────────────

def test_activation_takes_the_spaces_of_whoever_could_have_won_it():
    """Spain, at war with Genoa and with France, holds Genoa; France wins the check."""
    gv = _gv(castile=[("genoa", 2, "castile.inf.1")])
    _own(gv, "genoa", "castile")
    DIP._set_relation(gv, "spain", "genoa", "war")
    DIP._set_relation(gv, "spain", "france", "war")
    rep = MN.activate(gv, "genoa", "france", 1, ["spain", "france"])
    assert _ctrl(gv, "genoa") == "france" and _ctrl(gv, "bastia") == "france"
    assert "genoa" not in _at(gv, "castile.inf.1") and rep["displaced"]
    assert DIP.relation(gv, "spain", "genoa") != "war" and rep["wars_ended"] == ["Spain"]
    assert not gv.get(MN.ASKS)                                         # at war with France already: nothing to choose


def test_a_power_that_could_not_have_won_it_keeps_its_spaces():
    gv = _gv(castile=[("genoa", 2, "castile.inf.1")])
    _own(gv, "genoa", "castile")
    MN.activate(gv, "genoa", "france", 1, ["france"])
    assert _ctrl(gv, "genoa") == "spain" and _n(NS(_gv=gv), "genoa", "castile") == 2


@pytest.mark.parametrize("yes", [True, False])
def test_who_was_at_war_with_the_minor_chooses_a_free_war_on_its_ally(yes):
    gv = _gv(castile=[("bastia", 1, "castile.inf.1")])
    DIP._set_relation(gv, "spain", "genoa", "war")
    DIP._set_relation(gv, "spain", "france", None)
    MN.activate(gv, "genoa", "france", 1, ["france"])
    assert _n(NS(_gv=gv), "bastia", "castile") == 1                    # until he chooses
    port = FakeEv(gv)
    EV.pump(port)
    p = port._gv["tm_event"]
    assert EV.asks(p) == "spain" and p["nid"] == MN.ASK_NID
    p = EV.answer(port, "spain", {"war": ["yes" if yes else "no"]})
    if not yes:                                                         # displaced: where, among the lawful spaces (12.5)
        assert p["nid"] == "12.5/place" and EV.answer(port, "spain", {"p0": [p["form"]["fields"][0]["options"][0]["value"]]}) is None
    assert (DIP.relation(port._gv, "spain", "france") == "war") == yes
    assert (_n(port, "bastia", "castile") == 1) == yes
    assert not port._gv.get("tm_event") and not port._gv.get("tm_event_queue")


def test_the_intervention_runs_the_same_procedure():
    """Portugal declares war on Venice and France intervenes: no At War marker stays in the column
    of Venice, the war is Portugal's with France, and a third power's war on Venice ends too."""
    gv = _gv()
    for q in ("portugal", "spain"):
        DIP._set_relation(gv, q, "venice", "war")
    DIP._set_relation(gv, "spain", "france", None)
    new, moved, _d = DIP.intervention(gv, 1, "venice", "france", "portugal")
    slots = {DIP._slot(q, "venice") for q in DIP.MAJORS}
    assert not any(m.get("type") == "allied" and m.get("space") in slots for m in new["tm_markers"])
    assert DIP.relation(new, "portugal", "france") == "war" and moved
    assert E.at_war(new, "portugal", "venice")               # its units are France's now (9.2, 21.3)
    assert [x["player"] for x in new[MN.ASKS]] == ["spain"]


def test_diplomatic_movements_resolves_the_minor_it_aligns():
    port = FakeHands(_gv())
    p = _play(port, "TM-072", "france")
    f = next(x for x in p["form"]["fields"] if x["key"] == "minor")
    assert any(o["value"] == "genoa" for o in f["options"])
    EV.answer(port, "france", {"minor": ["genoa"]})
    st = MN.minor_state(port._gv, "genoa", D["powers"])
    assert st["control"] == "france" and st["resolved"]
    assert "resolved" in str(MN.problem(port._gv, "genoa", "all", None, None, {}, D["powers"]) or "").lower()


# ── the Muslim in Rome (MINORS-4, MINORS-6, DIPLO-7, POWERS-A-11) ────────────

def test_the_muslim_in_rome_has_every_minor_checked():
    gv = _gv()
    gv["papacy_ally"] = "france"
    gv["tm_minors"] = {"genoa": {"infl": {"france": 4, "muslim": 3}}, "florence": {"resolved": True, "infl": {"france": 5}}}
    _own(gv, "rome", "north_africa")
    new, _logs = R.watch(gv, 3)
    port = FakeEv(new, dice=[6, 1, 1, 1] * 10)
    EV.pump(port)
    for _ in range(3):                                       # the Papacy's winner moves two markers, perhaps
        p = port._gv.get("tm_event")
        if not p:
            break
        assert p["nid"] == EV.ROME_CHECKS and EV.asks(p) == "muslim"
        EV.answer(port, "muslim", {"m1": [], "m2": []})
    done = [j["minor"] for j in port.logged("tm_minor_resolved")]
    assert sorted(done) == sorted(MN.MINORS)                  # the ones resolved this turn as well
    genoa = next(j for j in port.logged("tm_minor_resolved") if j["minor"] == "genoa")
    assert "muslim" in genoa["comps"]                         # as with the Sultanate of Fez: all compete
    assert _ctrl(port._gv, "rome") == "muslim" and port._gv["papacy_ally_exile"] == MN.papacy_ally(port._gv)
    assert not port._gv.get("tm_rome_checks") and not port._gv.get("tm_event")


def test_rome_before_zahara_plays_the_event(new_game, admin_api, db):
    gid = _game(new_game, admin_api, db)
    ms = copy.deepcopy(_get(db, gid).game_variables["tm_markers"])
    de._tm_set_control(ms, D, "rome", "north_africa")
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": ms}})
    gv = _get(db, gid).game_variables
    assert gv.get("muley_hacen_zahara") and E.board(gv, 1).controller("zahara") == "nasrid"
    assert _n(NS(_gv=gv), "zahara", "nasrid") > 0
    assert any(x.get("type") == "vp_zahara" for x in gv["tm_vp"]["store"]["muslim"])


# ── wars no peace ends (DIPLO-1, MINORS-5, POWERS-B-7) ───────────────────────

@pytest.mark.parametrize("flag,a,b", [("muley_hacen_zahara", "nasrid", "spain"), ("cisneros_regent", "spain", "north_africa"),
                                      ("tm_muslim_perpetual_war", "france", "north_africa"),
                                      ("tm_muslim_perpetual_war", "portugal", "nasrid")])
def test_permanent_wars_admit_no_peace(flag, a, b):
    gv = _gv()
    gv[flag] = True
    assert DIP.relation(gv, a, b) == "war"
    frm, to = DIP.player_of(a), DIP.player_of(b)
    for terms in ([{"kind": "peace", "a": a, "b": b}], [{"kind": "peace", "a": a, "b": b}, {"kind": "alliance", "a": a, "b": b}]):
        with pytest.raises(TD.Refused):
            TD.check(gv, 4, frm, to, terms)
    assert not DIP.permanent_war(gv, "france", "spain")


# ── declarations of war (DIPLO-3, DIPLO-5, DIPLO-10, DIPLO-12) ───────────────

def test_both_muslim_powers_on_navarre_are_one_check():
    port = FakePort(dice=[1, 6, 1], hands={"muslim": [card(1, cp=5)]})
    port.gv["tm_minors"] = {"navarre": {"infl": {"spain": 3}}}
    for q in ("nasrid", "north_africa"):
        DIP._set_relation(port.gv, "spain", q, None)
    DIP.state(port)
    DIP.declare(port, "muslim", [{"by": "north_africa", "target": "navarre"}, {"by": "nasrid", "target": "navarre"}], [1])
    cur = port.gv["tm_dipl"]["war"]["cur"]
    assert cur["minor"] == "navarre" and {cur["declarer_power"], cur["also"]} == {"nasrid", "north_africa"}
    winner = cur["winner"]
    DIP.intervene(port, winner, True)
    assert port.logs().count("tm_minor_dow_resolved") == 1                       # 21.6: evaluated once
    assert all(DIP.relation(port.gv, winner, q) == "war" for q in ("nasrid", "north_africa"))
    assert port.gv["tm_dipl"]["war"]["step"] == "declare"


def test_the_minors_are_resolved_in_the_order_declared():
    port = FakePort(dice=[6, 1, 1, 1, 1, 1], hands={"muslim": [card(1, cp=9)]})
    DIP.state(port)
    DIP.declare(port, "muslim", [{"by": "north_africa", "target": m} for m in ("venice", "florence")], [1])
    done = [e[2]["minor"] for e in port.effects if e[0] == "log" and e[1] == "tm_minor_dow_resolved"]
    assert done[0] == DIP.NAMES["venice"]


def test_the_limits_of_the_war_segment_do_not_bind_events():
    gv = _gv()
    gv["muley_hacen_zahara"] = True
    DIP._set_relation(gv, "spain", "north_africa", None)
    has = lambda pl, t: t in [o["value"] for o in EV.war_targets(gv, 3, pl, majors_only=False)]
    assert has("muslim", "north_africa|spain")                # 9.4: Turns 2 and 3 are the Segment's
    assert has("france", "france|venice")                     # 20.7: the three treaties too
    DIP._set_relation(gv, "spain", "france", None)
    gv["tm_dip_start"] = {"turn": 3, "war": [DIP._key("france", "spain")]}
    assert has("france", "france|spain")                      # and the peace made this phase


def test_a_free_war_on_a_muslim_power_asks_for_the_other():
    gv = _gv()
    for q in ("nasrid", "north_africa"):
        DIP._set_relation(gv, "france", q, None)
    port = FakeEv(gv)
    EV.free_war(port, "france", "france|north_africa", "TM-124")
    EV.pump(port)
    p = port._gv["tm_event"]
    assert EV.asks(p) == "muslim"
    EV.answer(port, "muslim", {"war": ["yes"]})
    assert DIP.relation(port._gv, "france", "nasrid") == "war"


# ── Roman Curia with the Borgia regime (MINORS-9) and its wars (MINORS-8) ────

def _regime():
    gv = _gv()
    for s in ("rome", "ravenna", "ancona"):
        _own(gv, s, "papacy")
    gv["papacy_ally"] = "none"
    BG.take(gv, 3)
    return gv


def test_the_curia_ends_the_regime_before_the_new_ally_takes_the_spaces():
    gv = _regime()
    was = {s: _ctrl(gv, s) for s in ("siena", "florence", "milan", "modena")}
    for s in was:
        _own(gv, s, "papacy")
    gv["tm_markers"].append(_unit("siena", "papacy.reg.2-1", 1))
    port = FakeEv(gv, dice=[6, 1, 1, 1])
    _play(port, "TM-089", "spain")
    EV.answer(port, "spain", {"option": "infl", "check": "yes"})
    end = port.logged("tm_borgia_papacy_end")[0]
    assert end["vp"] == 3 and len(end["vp_spaces"]) == 3
    assert {s: _ctrl(port._gv, s) for s in was} == was
    assert not any(m.get("space") == "siena" and m.get("ctype") == "papacy.reg.2-1" for m in port._gv["tm_markers"])
    assert _ctrl(port._gv, "rome") == "spain"


def test_the_papal_units_of_the_regime_attack_the_minors_but_not_an_inactive_navarre():
    gv = _regime()
    assert all(E.at_war(gv, "papacy", m) for m in ("florence", "venice", "genoa", "naples"))
    assert not E.at_war(gv, "papacy", "navarre")
    assert E.at_war(dict(gv, tm_minors={"navarre": {"control": "france"}}), "papacy", "navarre")
    assert not E.at_war(_gv(), "papacy", "florence")          # only in the regime


# ── 21.8 the Canaries (MOVE-20, MINORS-12) ───────────────────────────────────

@pytest.mark.parametrize("ctype,leader,ok", [("aragon.inf.1", None, False), ("beltranejos.inf.1", None, False),
                                             ("catalonia.inf.1", None, False), ("castile.inf.1", "ferdinand", False),
                                             ("castile.inf.1", None, True), ("france.inf.1", None, True)])
def test_who_never_enters_the_canaries(ctype, leader, ok):
    frm, to = next((s, n) for s, x in sorted(D["spaces"].items()) if x.get("zone") == "Canarias"
                   for n in E.neighbours(s) if D["spaces"][n].get("zone") == "Canarias")
    gv = _gv()
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("space") not in (frm, to)] + [_unit(frm, ctype)]
    picks = [{"cls": __import__("app.castle.games.tm.spring", fromlist=["x"])._cls(gv["tm_markers"][-1]), "n": 1}]
    if leader:
        gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("id") != leader] + [{"kind": "leader", "id": leader, "space": frm}]
        picks.append({"item": {"kind": "leader", "id": leader}})
    said = " ".join(C.check(gv, 1, frm, to, picks)["hard"])
    assert ("21.8" not in said) == ok, said


# ── 21.7 Threat to Rome (MINORS-14) ──────────────────────────────────────────

def test_a_christian_moves_the_papal_units_while_rome_is_threatened(new_game, admin_api, player_api, db):
    to = next(s for s in E.neighbours("rome") if D["spaces"][s].get("home") == "papacy")
    gid = _game(new_game, admin_api, db, _unit("rome", "papacy.reg.2-1", 1), drop=("rome", to), papacy_ally="none")
    move = lambda f: _api(player_api, f)("POST", f"/games/{gid}/tm/move", params={"faction": f}, ok=False,
                                         json={"from": "rome", "to": to, "picks": [{"cls": "papacy|reg|", "n": 1}]})
    _impulse(db, gid, "spain", 5)
    assert move("spain").status_code == 403                    # no threat: nobody's
    game = _get(db, gid)
    ms = copy.deepcopy(game.game_variables["tm_markers"])
    for s, q in (("otranto", "north_africa"), ("rome", "papacy"), (to, "papacy")):
        de._tm_set_control(ms, D, s, q)
    game.game_variables = dict(game.game_variables, tm_markers=ms)
    db.commit()
    assert move("france").status_code == 403                   # not his impulse
    r = move("spain")
    assert r.status_code == 200, r.text
    gv = _get(db, gid).game_variables
    assert _n(NS(_gv=gv), to, "papacy") == 1 and _ctrl(gv, to) == "papacy"


# ── Naples before and after the Death of Ferrante ────────────────────────────

@pytest.mark.parametrize("dead", [False, True])
def test_the_strategic_spaces_of_naples_are_simple_until_ferrante_dies(dead):
    gv = dict(_gv(), **({"naples_dissolved": True} if dead else {}))
    assert {de.tm_space_type(gv, s) for s in NAPLES_LATE} == {"strategic" if dead else "simple"}
    assert de.tm_space_type(gv, "ravenna") == "strategic" and de.tm_space_type(gv, "naples") == "key"
    assert all(BG._vp_space(gv, s) == dead for s in NAPLES_LATE)
    assert de.tm_independent_home(gv, "bari") == dead and de.tm_independent_home(gv, "nice")


def test_gaeta_is_controlled_from_next_door_before_ferrante_dies():
    gv = _gv(france=[("naples", 2, "france.inf.1")])
    _own(gv, "naples", "france")
    DIP._set_relation(gv, "france", "naples", "war")
    for z in ("lion", "barbary", "tyrrhenian"):
        gv["tm_markers"].append(_unit(z, "france.ns"))
    at = lambda g: {str(c.get("value")) for c in A.choices(g, 1, "france", "control")}
    assert {"gaeta", "garigliano"} <= at(gv)
    assert not {"gaeta", "garigliano"} & at(dict(gv, naples_dissolved=True))


@pytest.mark.parametrize("dead", [False, True])
def test_gaeta_gives_the_strategic_die_only_after_ferrante_dies(dead):
    gv = dict(_gv(france=[("gaeta", 1, "france.inf.1")], castile=[("naples", 2, "castile.inf.1")]),
              **({"naples_dissolved": True} if dead else {}))
    _own(gv, "gaeta", "france")
    DIP._set_relation(gv, "spain", "france", "war")
    st = B.init(FakeEv(gv), {"id": "x", "to": "gaeta", "from": "naples", "powers": ["castile"], "turn": 1, "mover": "spain",
                             "picks": [{"cls": "castile|inf|R", "n": 2}]})
    assert st["battle"]["strategic"] == dead


def test_a_naples_space_is_no_independent_one_to_hand_over_before_ferrante_dies():
    gv = _gv()
    _own(gv, "bari", "france")
    assert TD.yield_problem(gv, 1, "bari", "france", "portugal")
    assert TD.yield_problem(dict(gv, naples_dissolved=True), 1, "bari", "france", "portugal") is None


def test_ferrantes_death_displaces_the_squadrons_too():
    gv = _gv()
    gv["tm_markers"] += [_unit(s, "spain.ns") for s in ("gaeta", "pescara", "taranto")]
    port = FakeHands(gv)
    _play(port, "TM-034", "spain")
    assert not [s for s in _at(port._gv, "spain.ns") if s in ("gaeta", "pescara", "taranto")]


# ── 9.1: more than one has (DIPLO-14) ────────────────────────────────────────

def test_a_deal_for_more_cards_than_he_has_is_refused():
    gv = _gv()
    have = lambda f, res: 1
    one = {"kind": "cards", "from": "spain", "to": "france", "n": 1}
    assert TD.check(gv, 2, "spain", "france", [one], have)
    for terms in ([dict(one, n=2)], [one, dict(one)], [{"kind": "resources", "from": "france", "to": "spain", "n": 2}]):
        with pytest.raises(TD.Refused):
            TD.check(gv, 2, "spain", "france", terms, have)
    assert TD.check(gv, 2, "spain", "france", [one, {"kind": "resources", "from": "spain", "to": "france", "n": 1}], have)


# ── what the audit found and was corrected before (evidence) ─────────────────

def test_the_limited_powers_captured_leaders_have_their_player():
    gv = _gv()
    for lid, captor in (("pacheco", "spain"), ("roger", "spain")):
        gv["tm_markers"].append({"kind": "leader", "id": lid, "space": f"dungeon.{captor}"})
    owners = {c["id"]: c["owner"] for c in DIP.captives(gv)}
    assert owners["pacheco"] == "portugal" and owners["roger"] == "france"


def test_the_papal_units_of_the_threat_assault_for_the_papacy():
    """21.7: "recruit, move, or assault with Papal land units (within Papal home spaces)"."""
    from app.castle.games.tm import assault as AS
    gv = _gv()
    gv["papacy_ally"] = "none"
    _own(gv, "rome", "north_africa")
    for s in ("ravenna", "ancona"):
        _own(gv, s, "papacy")
    gv["tm_markers"].append(_unit("rome", "papacy.reg.2-1", 2))
    picks = [{"cls": "papacy|reg|", "n": 2}]
    gv["tm_impulse"] = _imp("spain")
    assert E.mover_player(gv, picks) == "spain"
    assert E.mover_player(dict(gv, tm_impulse=_imp("muslim")), picks) is None
    gv["tm_sieges"] = {"rome": {"besieger": "france", "powers": ["papacy"], "turn": 1, "since_impulse": 0}}
    req = {r["code"]: r["ok"] for r in AS.requirements(gv, 1, "rome", "spain", ["papacy"], picks, 3)}
    assert req["siege"]                                       # the Papacy's siege, whoever moved its units there
    st = {"to": "rome", "picks": picks, "turn": 1, "mover": "spain", "battle": {"att": {"powers": ["papacy"], "player": "spain"}}}
    new, rep = AS._take(gv, st)
    assert _ctrl(new, "rome") == "papacy" and "no_control" not in rep


def test_the_papal_units_of_the_threat_never_leave_their_homes():
    gv = _gv()
    gv["papacy_ally"] = "none"
    _own(gv, "otranto", "north_africa")
    gv["tm_markers"].append(_unit("rome", "papacy.reg.2-1", 1))
    gv["tm_impulse"] = _imp("spain")
    out = next(s for s in E.neighbours("rome") if D["spaces"][s].get("home") != "papacy")
    assert "Papal" in " ".join(C.check(gv, 1, "rome", out, [{"cls": "papacy|reg|", "n": 1}])["hard"])

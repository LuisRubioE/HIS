"""TM, the second audit: the card events one by one and the papal events. Each case names
its finding; the card's text is in games/tm/catalog.json."""
import copy

import pytest

from app.castle import deck_engine as de
from app.castle.games.tm import actions as A
from app.castle.games.tm import borgia as BG
from app.castle.games.tm import diplomacy as DIP
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import minors as MN
from app.castle.games.tm import spring as SPR
from app.castle.games.tm import winter as WT
from tests.test_rules_tm_events import FakeHands, _gv, _n, _own, _vp
from tests.test_rules_tm_hand_cards import C, FakeCards
from tests.test_rules_tm_special_cards import FakeCols
from tests.test_rules_tm_spring import FakePort


class At(FakeCards):
    """A port with hands, on the turn asked; the Popes come in as on the real one."""
    def __init__(self, gv, turn=1, dice=(), hands=None):
        super().__init__(gv, hands or {}, dice=dice)
        self._turn = turn

    def turn(self):
        return self._turn

    def new_pope(self, key, nid):
        self._gv["current_pope"] = key


def _play(port, nid, player):
    return EV.on_play(port, nid, nid, player)


def _opts(p, key):
    return [o["value"] for o in next(f for f in p["form"]["fields"] if f["key"] == key)["options"]]


def _first(p):
    """An answer to every compulsory field: the first options that make it up."""
    return {f["key"]: [o["value"] for o in f["options"][:f["min"]]] for f in p["form"]["fields"]}


def _status(gv, sid, typ="unrest"):
    gv["tm_markers"].append({"kind": "status", "type": typ, "space": sid})


def _at(port, sid):
    return sorted(m["ctype"] for m in port._gv["tm_markers"] if m.get("space") == sid and m.get("kind") == "unit")


def _minor(gv, m, **kw):
    gv.setdefault("tm_minors", {}).setdefault(m, {}).update(kw)


# ── influence: "Resolved this turn", new Popes, Venice, Miscue ──────────────

def test_lorenzo_and_the_curia_take_the_markers_out_of_resolved_this_turn():
    """EV4-10, EV5-14, RULB-6: new influence may be bought; no second status check (21.6)."""
    gv = _gv()
    _minor(gv, "genoa", resolved=True, infl={"france": 4})
    port = At(gv)
    _play(port, "TM-082", "france")
    EV.answer(port, "france", {"option": "medici"})
    g = port._gv
    st = EV._mstate(g, "genoa")
    assert not st["resolved"] and st["infl"] == st["init"]
    assert "genoa" in [o["value"] for o in A.choices(g, 1, "france", "influence")]
    assert EV.check(port, "genoa", "event", "france") is None                    # evaluated once this turn already
    assert "genoa" not in EV._checkable(g, MN.MINORS) and "florence" in EV._checkable(g, MN.MINORS)
    ms = copy.deepcopy(g["tm_minors"])
    WT.reset_resolved_minors(ms)
    assert not any(e.get("checked") for e in ms.values())                          # next turn it may be again
    # the Roman Curia, its second option
    gv = _gv()
    gv["papacy_ally"] = "spain"
    _minor(gv, "papacy", resolved=True)
    port = At(gv)
    _play(port, "TM-089", "spain")
    EV.answer(port, "spain", {"option": "deact", "check": "no"})
    assert "papacy" in [o["value"] for o in A.choices(port._gv, 1, "portugal", "influence")]


def test_a_new_popes_influence_moves_only_offer_markers_on_the_table():
    """EV2-13."""
    gv = _gv()
    gv["naples_dissolved"] = True
    _minor(gv, "genoa", resolved=True)
    _minor(gv, "venice", banned=["spain"])
    opts = {o["value"] for o in EV._infl_move_opts(gv)}
    assert not any(v.startswith(("genoa|", "naples|", "venice|spain|")) for v in opts)
    assert "venice|france|1" in opts and "florence|spain|1" in opts
    for m in ("venice", "florence"):
        _minor(gv, m, resolved=True)
    assert EV._two_moves_form(At(gv), "spain", "x") is None                      # nothing to move: nothing asked


@pytest.mark.parametrize("ally,player,asked", [(None, "portugal", False), ("france", "france", False),
                                               ("france", "portugal", True), (None, "france", True)])
def test_venetian_intrigue_moves_markers_only_when_venice_changes(ally, player, asked):
    """EV5-15, RULB-11."""
    gv = _gv()
    _minor(gv, "venice", control=ally, infl={q: 6 if q == player else 0 for q in EV.PLAYERS})
    port = At(gv, turn=2, dice=[6] * 4)
    _play(port, "TM-109", player)
    p = EV.answer(port, player, {"check": "yes"})
    assert port.logged("tm_minor_resolved")[0]["winner"] == player
    assert bool(p) == asked


def _no_influence(gv, but="france"):
    for m in MN.MINORS:
        _minor(gv, m, infl={q: 6 if q == but else 0 for q in EV.PLAYERS}, control=None)


def test_diplomatic_miscue_offers_only_what_it_can_do():
    """EV6-11: no option without a target, and never a form with no answer."""
    gv = _gv()
    _no_influence(gv)
    port = At(gv, turn=5)
    assert _play(port, "TM-128", "france") is None and EV.pending(port._gv) is None
    assert EV.event_problem(gv, 5, "TM-128", "france") and not EV.event_problem(gv, 5, "TM-128", "spain")
    _minor(gv, "genoa", control="france")
    assert _opts(_play(At(gv, turn=5), "TM-128", "france"), "option") == ["deact"]
    # four levels, all of them
    port = At(gv, turn=5)
    _play(port, "TM-128", "spain")
    EV.answer(port, "spain", {"option": "reduce"})
    with pytest.raises(EV.Refused):
        EV.answer(port, "spain", {"l1": "genoa|france"})
    EV.answer(port, "spain", {f"l{i}": "genoa|france" for i in range(1, 5)})
    assert EV._mstate(port._gv, "genoa")["infl"]["france"] == 2
    # with fewer on the table, those there are
    _no_influence(gv)
    _minor(gv, "genoa", infl={"france": 6, "spain": 2, "portugal": 0, "muslim": 0})
    port = At(gv, turn=5)
    _play(port, "TM-128", "france")
    p = EV.answer(port, "france", {"option": "reduce"})
    assert len(p["form"]["fields"]) == 2
    assert EV.answer(port, "france", {"l1": "genoa|spain", "l2": "genoa|spain"}) is None
    # a form of before, stuck with empty fields, has a way out
    port = At(gv, turn=5)
    port._gv["tm_event"] = {"nid": "TM-128", "name": "x", "player": "france", "data": {"step": "reduce"},
                            "form": EV._form("x", [EV._pick(f"l{i}", "x", [], 0, 1) for i in range(1, 5)])}
    assert EV.answer(port, "france", {}) is None


def test_diplomatic_offensive_offers_no_deactivation_without_an_ally():
    gv = _gv()
    _no_influence(gv)
    assert _opts(_play(At(gv), "TM-073", "spain"), "option") == ["infl"]


def test_sultanate_of_fez_resolves_another_minor():
    """EV1-15, RULB-7."""
    port = At(_gv(), dice=[3] * 4)
    _play(port, "TM-002", "muslim")
    p = EV.answer(port, "muslim", {"option": "units"})
    before = copy.deepcopy(port._gv["tm_markers"])
    with pytest.raises(EV.Refused, match="another minor"):
        EV.answer(port, "muslim", dict(_first(p), minor="venice", check="venice"))
    assert port._gv["tm_markers"] == before
    EV.answer(port, "muslim", dict(_first(p), minor="venice", check="genoa"))
    assert port.logged("tm_minor_resolved")[0]["minor"] == "genoa"


# ── the Papacy (21.7) ───────────────────────────────────────────────────────

def test_a_new_pope_displaces_a_minor_allied_to_a_christian():
    """EV2-12."""
    gv = _gv()
    _minor(gv, "venice", control="france")
    gv["tm_markers"] += [{"kind": "unit", "space": "ravenna", "ctype": "venice.reg.2-1", "v": 2},
                         {"kind": "unit", "space": "ravenna", "ctype": "france.inf.1", "v": 1, "face": "R"}]
    port = At(gv, turn=4, dice=[1] * 4)
    _play(port, "TM-032", "spain")
    assert not [c for c in _at(port, "ravenna") if not c.startswith("papacy.")]


def _regime(**kw):
    gv = _gv(**kw)
    gv.update(current_pope="alexander_vi", papacy_ally="none")
    BG.take(gv, 5)
    return gv


def test_ravenna_given_back_is_a_vp_when_the_borgia_regime_ends_with_the_pope():
    """RULB-9."""
    gv = _regime()
    _own(gv, "ravenna", "spain")
    port = At(gv, turn=5, dice=[1] * 4)
    _play(port, "TM-039", "france")
    assert not BG.active(port._gv) and E.board(port._gv, 5).controller("ravenna") != "spain"
    assert _vp(port, "spain") == ["vp_papal_return"]
    assert not any(DIP.relation(port._gv, q, "papacy") == "war" for q in EV.CHRISTIAN)


def test_the_end_of_the_borgia_regime_gives_an_active_minors_space_to_its_ally():
    """RULB-13."""
    gv = _regime()
    _minor(gv, "venice", control="france")
    gv["naples_dissolved"] = True
    _own(gv, "venice", "papacy")
    BG.end(gv, 5, "x")
    assert E.board(gv, 5).controller("venice") == "france"
    gv = _regime()
    _minor(gv, "venice", control=None)
    _own(gv, "venice", "papacy")
    BG.end(gv, 5, "x")
    assert E.board(gv, 5).controller("venice") == "venice"


def test_papal_bull_for_whoever_controls_the_papacy():
    """EV6-5, RULB-10, EV6-13."""
    gv = _regime()
    port = At(gv, turn=5, hands={"france": [C(1)], "muslim": []})
    assert not EV.event_problem(gv, 5, "TM-130", "muslim") and EV.event_problem(gv, 5, "TM-130", "france")
    p = _play(port, "TM-130", "muslim")
    assert set(_opts(p, "target")) == {"spain", "france", "portugal"}
    EV.answer(port, "muslim", {"bull": "excom", "target": "france"})
    assert port.discarded == [("france", 1)] and port.cps == [("muslim", 4)]
    gv = _gv()
    gv["papacy_ally"] = "spain"
    assert not EV.event_problem(gv, 1, "TM-130", "spain") and EV.event_problem(gv, 1, "TM-130", "france")
    gv["papacy_ally"] = "none"
    assert "controls the Papacy" in EV.event_problem(gv, 1, "TM-130", "france")


# ── Home cards ──────────────────────────────────────────────────────────────

def test_overseas_kingdom_adds_nothing_where_the_enemy_stands():
    """EV1-17."""
    gv = _gv(castile=[("evora", 2, None)])
    DIP._set_relation(gv, "spain", "portugal", "war")
    port = At(gv)
    _play(port, "TM-003", "portugal")
    p = EV.answer(port, "portugal", {"option": "b"})
    assert "evora" not in _opts(p, "s1") and "lisbon" in _opts(p, "s1")


def _brittany(gv, n):
    gv["tm_markers"] += [{"kind": "unit", "space": "war_brittany", "ctype": "independent.reg.2-1", "v": 2}]
    gv["tm_markers"] += [{"kind": "unit", "space": "war_brittany", "ctype": "france.inf.1", "v": 1, "face": "R"} for _ in range(n)]


def test_power_of_the_crown_keeps_the_foreign_wars_limit():
    """EV1-11: 8 units at most in Brittany."""
    gv = _gv()
    _brittany(gv, 7)
    port = At(gv)
    _play(port, "TM-008", "france")
    p = EV.answer(port, "france", {"option": "units"})
    war = {"u0": "reg|war_brittany", "u1": "reg|war_brittany", "u2": "cav|war_brittany"}
    with pytest.raises(EV.Refused, match="room for 1"):
        EV.answer(port, "france", dict(_first(p), **war))
    home = _opts(p, "u0")[0]
    EV.answer(port, "france", dict(_first(p), u0="reg|war_brittany", u1=home))
    assert _n(port, "war_brittany", "france") == 8
    port = At(dict(port._gv))
    _play(port, "TM-008", "france")
    p = EV.answer(port, "france", {"option": "units"})
    assert not any("war_brittany" in v for v in _opts(p, "u0"))
    # no home space left, room for one: only that one is asked for
    gv = _gv()
    _brittany(gv, 7)
    for s in EV.home_spaces(gv, 1, "france", "france", anyhow=True):
        _status(gv, s)
    port = At(gv)
    _play(port, "TM-008", "france")
    p = EV.answer(port, "france", {"option": "units"})
    assert EV.answer(port, "france", _first(p)) is None and _n(port, "war_brittany", "france") == 8


def test_other_leaders_go_with_a_single_leader_formation():
    """EV1-12: "Other leaders may accompany the designated leader but do not contribute to the maximum formation size"."""
    gv = _gv()
    b = E.board(gv, 1)
    origin = next(s for s, x in de._tm_board_def()["spaces"].items()
                  if x.get("type") == "key" and x.get("home") == "aragon" and b.controller(s) == "aragon")
    for _ in range(6):
        gv["tm_markers"].append({"kind": "unit", "space": origin, "ctype": "aragon.inf.1", "v": 1, "face": "R"})
    lids = [x for x, l in de._tm_board_def()["leaders"].items() if l.get("power") == "aragon" and not l.get("naval")][:2]
    assert len(lids) == 2
    gv["tm_markers"] += [{"kind": "leader", "id": l, "space": origin} for l in lids]
    port = At(gv)
    _play(port, "TM-007", "spain")
    EV.answer(port, "spain", {"option": "move"})
    p = EV.answer(port, "spain", {"from": f"aragon|{origin}"})
    top = max(de._tm_board_def()["leaders"][l]["command"] for l in lids)
    assert SPR.single_leader_limit(lids, {"aragon|inf|R": 1}) == (top, 1)
    cls = _opts(p, "units")
    n = min(top, len(cls))
    p = EV.answer(port, "spain", {"units": cls[:n], "leader": lids})
    dest = next(v for v in _opts(p, "dest") if v != EV.NO_MOVE)
    EV.answer(port, "spain", {"dest": dest})
    assert {m["id"] for m in port._gv["tm_markers"] if m.get("kind") == "leader" and m.get("space") == dest} >= set(lids)


def test_barbary_pirates_units_may_go_to_several_spaces():
    """EV1-13."""
    port = At(_gv())
    _play(port, "TM-012", "muslim")
    EV.answer(port, "muslim", {"option": "units"})
    p = EV.answer(port, "muslim", {"mix": "mil"})
    to = [v.split("|")[1] for v in _opts(p, "u0")][:3]
    EV.answer(port, "muslim", {f"u{i}": f"mil|{s}" for i, s in enumerate(to)})
    assert len(set(to)) == 3 and all(_n(port, s, "north_africa") == 1 for s in to)


def test_barbary_pirates_take_the_caravan_with_no_space_for_the_units():
    """EV1-14."""
    gv = _gv()
    gv["colonies"] = {"tlemcen": {"owner": "none", "ocean": None, "type": "caravan", "resource_id": 21}}
    for s in EV.home_spaces(gv, 1, "north_africa", "muslim"):
        _status(gv, s)
    port = FakeCols(gv)
    _play(port, "TM-012", "muslim")
    assert EV.answer(port, "muslim", {"option": "units"}) is None
    assert port.taken == [("tlemcen", "muslim")] and port.filled == ["tlemcen"]


def _siege(gv, sid, besieger, powers, defender):
    gv["tm_sieges"] = {sid: {"besieger": besieger, "powers": list(powers), "turn": 1, "impulse": 0, "defender": defender}}


def _french_leader():
    return next(x for x, l in de._tm_board_def()["leaders"].items() if l.get("power") == "france" and not l.get("naval"))


@pytest.mark.parametrize("besieged", (True, False))
def test_the_rise_of_france_ends_with_four_units_in_a_besieged_space(besieged):
    """EV1-18: refused beyond four inside; the besieger's camp has no such limit."""
    gv = _gv()
    gv["tm_markers"] += [{"kind": "leader", "id": _french_leader(), "space": "bordeaux"}]
    gv["tm_markers"] += [{"kind": "unit", "space": "bordeaux", "ctype": "france.inf.1", "v": 1, "face": "R"} for _ in range(2)]
    _siege(gv, "bordeaux", *(("spain", ["castile"], "france") if besieged else ("france", ["france"], "spain")))
    port = At(gv, turn=2)
    _play(port, "TM-010", "france")
    EV.answer(port, "france", {"option": "units"})
    if besieged:
        with pytest.raises(EV.Refused, match="4 units at most"):
            EV.answer(port, "france", {"space": "bordeaux", "mix": "mil"})
        EV.answer(port, "france", {"space": "bordeaux", "mix": "reg"})
        assert _n(port, "bordeaux", "france") == 4
        _play(port, "TM-010", "france")
        assert EV.answer(port, "france", {"option": "units"}) is None              # full: not offered
    else:
        EV.answer(port, "france", {"space": "bordeaux", "mix": "mil"})
        assert _n(port, "bordeaux", "france") == 5 and "by hand" not in str(port.journal)


# ── War Preparations in the Spring (TM-097) ─────────────────────────────────

def test_war_preparations_puts_no_regular_in_unrest_or_plague():
    """EV5-20."""
    p = FakePort(wp={"france": 97})
    keys = [k for k, _pw in SPR._regular_keys(p, "france")]
    assert "lyon" in keys
    for i, k in enumerate(keys):
        p._gv["tm_markers"].append({"kind": "status", "type": "unrest" if i % 2 else "plague", "space": k})
    SPR.start(p)
    st = SPR.state(p)
    st["idx"] = st["order"].index("france")
    assert SPR._regular_keys(p, "france") == []
    n = len(p._gv["tm_markers"])
    SPR.play_war_preparations(p, "france", "france", None)                          # the rest of the card goes on
    line = next(e[2] for e in p.effects if e[1:2] == ("tm_war_preparations",))
    assert line["regular"] is None and line["no_key"] and len(p._gv["tm_markers"]) == n
    q = FakePort(wp={"france": 97})
    q._gv["tm_markers"].append({"kind": "status", "type": "unrest", "space": "lyon"})
    SPR.start(q)
    SPR.state(q)["idx"] = SPR.state(q)["order"].index("france")
    with pytest.raises(ValueError, match="free of Unrest"):
        SPR.play_war_preparations(q, "france", "france", "lyon")


@pytest.mark.parametrize("held", (True, False))
def test_a_player_without_troops_is_asked_for_his_deployment(held):
    """EV5-21: War Preparations needs no troops before it; the stop does not say who holds it."""
    p = FakePort(turn=3, wp={"portugal": 97} if held else {})
    p._gv["tm_markers"] = [m for m in p._gv["tm_markers"] if not (m.get("kind") in ("unit", "leader")
                                                                      and SPR._upower(m) in ("portugal", "beltranejos"))]
    SPR.start(p)
    while SPR._current(SPR.state(p)) != "portugal":
        cur = SPR._current(SPR.state(p))
        SPR.deploy_all(p, cur, [{"power": x, "skip": True} for x in SPR.deploy_powers(p, cur)])
    assert not any(r["keys"] for r in SPR.view(p, "portugal")["troops"])
    if held:
        SPR.play_war_preparations(p, "portugal", "portugal", "lisbon")
        assert SPR.home_keys_with_troops(p, "portugal") == ["lisbon"]
    SPR.deploy_all(p, "portugal", [{"power": x, "skip": True} for x in SPR.deploy_powers(p, "portugal")])
    assert SPR._current(SPR.state(p)) != "portugal"

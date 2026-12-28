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
from app.castle.games.tm import ov_war as OV
from app.castle.games.tm import sieges as SG
from app.castle.games.tm import spring as SPR
from app.castle.games.tm import winter as WT
from tests.test_rules_tm_assault import _immediate, _walk
from tests.test_rules_tm_events import _cols, _gv, _n, _own, _vp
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

    def discard_card(self, f, cid):
        super().discard_card(f, cid)
        return f"card {cid}"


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
    with pytest.raises(EV.Refused, match="still takes: 1"):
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


# ── Unexpected Reinforcements and the other CP budgets ──────────────────────

def _reinf(gv, player, turn=4):
    port = At(gv, turn=turn)
    return port, _play(port, "TM-096", player)


def test_the_besiegers_camp_has_no_limit_of_four():
    """EV5-7: only "besieged stacks" stop at 4 land units."""
    gv = _gv(castile=[("malaga", 4, None)], nasrid=[("malaga", 3, "nasrid.inf.1")])
    _siege(gv, "malaga", "spain", ["castile"], "muslim")
    DIP._set_relation(gv, "castile", "nasrid", "war")
    port, _p = _reinf(gv, "spain")
    EV.answer(port, "spain", {"u0": "reg|malaga", "u1": "reg|malaga"})
    assert EV.answer(port, "spain", {"q0": "castile", "q1": "castile"}) is None and _n(port, "malaga", "castile") == 6
    # the besieged: one more, not two; and no ship (EV5-8)
    port, p = _reinf(gv, "muslim")
    assert "ns|malaga" not in _opts(p, "u0") and "cor|malaga" not in _opts(p, "u0") and "reg|malaga" in _opts(p, "u0")
    with pytest.raises(EV.Refused, match="besieged stack"):
        EV.answer(port, "muslim", {"u0": "mil|malaga", "u1": "mil|malaga"})
    p["form"]["fields"][0]["options"].append({"value": "ns|malaga", "label": "x"})       # a form of before
    port._gv["tm_event"] = p
    with pytest.raises(EV.Refused, match="No naval squadron"):
        EV.answer(port, "muslim", {"u0": "ns|malaga"})
    EV.answer(port, "muslim", {"u0": "mil|malaga"})
    EV.answer(port, "muslim", {"q0": "nasrid"})
    assert _n(port, "malaga", "nasrid") == 4


def test_nasrid_cavalry_costs_two_and_the_muslim_builds_corsairs():
    """EV5-9, EV5-13."""
    port, p = _reinf(_gv(), "muslim")
    label = {o["value"]: o["label"] for o in p["form"]["fields"][0]["options"]}
    assert label["cav|granada"].endswith("(2 CP)") and label["cav|fez"].endswith("(3 CP)") and label["cor|malaga"].endswith("(1 CP)")
    EV.answer(port, "muslim", {"u0": "cav|granada", "u1": "cav|granada", "u2": "cor|malaga"})
    with pytest.raises(EV.Refused, match="cost 7 CP"):
        EV.answer(port, "muslim", {"q0": "north_africa", "q1": "north_africa", "q2": "north_africa"})
    EV.answer(port, "muslim", {"q0": "nasrid", "q1": "nasrid", "q2": "north_africa"})
    assert _n(port, "granada", "nasrid") >= 2
    assert any(m.get("space") == "malaga" and m.get("ctype") == "north_africa.ns" and m.get("face") == "C" for m in port._gv["tm_markers"])
    with pytest.raises(EV.Refused, match="6 CP"):
        q, _p = _reinf(_gv(), "muslim")
        EV.answer(q, "muslim", {"u0": "cav|fez", "u1": "cav|fez", "u2": "cav|fez"})      # the cheapest: Nasrid, 2 CP each
    assert not any(v.startswith("cor|") for v in _opts(_reinf(_gv(), "portugal")[1], "u0"))


def _canary(gv, player):
    port = At(gv)
    p = _play(port, "TM-101", player)
    return EV.answer(port, player, {"power": player}) if p["data"]["step"] == "power" else p


def test_only_aragon_and_france_buy_siege_artillery():
    """EV5-10, EV5-13."""
    opts = _opts(_reinf(_gv(), "spain")[1], "u0")
    assert "art|valladolid" in opts and "art|zaragoza" in opts       # Aragon's, where Aragon may have a regular (27 Dec 2026)
    assert "art|paris" in _opts(_reinf(_gv(), "france")[1], "u0")
    assert not any(v.startswith("art|") for pl in ("portugal", "muslim") for v in _opts(_reinf(_gv(), pl)[1], "u0"))
    gv = _gv()
    _own(gv, "galdar", "france")
    assert "art|galdar" in _opts(_canary(gv, "france"), "u0")
    gv = _gv()
    _own(gv, "lanzarote", "north_africa")
    assert "cor|lanzarote" in _opts(_canary(gv, "muslim"), "u0")


def test_no_reinforcements_in_an_open_space_the_enemy_occupies():
    """EV5-A1."""
    gv = _gv(portugal=[("guadalajara", 2, None)])
    DIP._set_relation(gv, "spain", "portugal", "war")
    opts = _opts(_reinf(gv, "spain")[1], "u0")
    assert "reg|guadalajara" not in opts and "reg|seville" in opts


# ── the other cards ─────────────────────────────────────────────────────────

def _tangier(n, ships=1):
    gv = _gv(portugal=[("tangier", n, None)])
    _own(gv, "tangier", "portugal")
    gv["tm_markers"] += [{"kind": "unit", "space": "tangier", "ctype": "portugal.ns", "v": 1, "face": "S"} for _ in range(ships)]
    return gv


def test_city_state_rebels_takes_squadrons_too():
    """EV4-7."""
    port = At(_tangier(1), dice=[6] * 6)
    _play(port, "TM-069", "france")
    p = EV.answer(port, "france", {"space": "tangier"})
    assert p is None or p["data"]["step"] == "home"
    assert not [c for c in _at(port, "tangier") if c.startswith("portugal")]
    assert _at(port, "turn_track") == ["portugal.ns"]                                       # 17.3
    assert E.board(port._gv, 1).controller("tangier") != "portugal"
    port = At(_tangier(2), dice=[6, 1, 1, 1, 1, 1])
    _play(port, "TM-069", "france")
    p = EV.answer(port, "france", {"space": "tangier"})
    ship = next(v for v in _opts(p, "units") if "|ns|" in v)
    assert p["asks"] == "portugal" and EV.answer(port, "portugal", {"units": [ship]}) is None
    assert _n(port, "tangier", "portugal") == 2 and E.board(port._gv, 1).controller("tangier") == "portugal"


def test_the_desert_always_has_an_answer():
    """EV4-8: a formation, then 3 of its units or all it has."""
    inland = [s for s, x in de._tm_board_def()["spaces"].items() if x.get("home") == "north_africa" and not EV.is_port(s) and not x.get("berber")][:2]
    gv = _gv(portugal=[(inland[0], 2, None), (inland[1], 4, None)])
    for s, left in ((inland[0], 0), (inland[1], 1)):
        port = At(gv)
        _play(port, "TM-071", "france")
        p = EV.answer(port, "france", {"option": "formation"})
        assert set(_opts(p, "space")) == set(inland)
        p = EV.answer(port, "france", {"space": s})
        assert EV.answer(port, "france", _first(p)) is None and _n(port, s, "portugal") == left
        assert port.cps == [("france", 2)]
    # a form of before, over every formation: all of the small one is an answer
    port = At(gv)
    found = EV._desert_formations(gv)
    port._gv["tm_event"] = {"nid": "TM-071", "name": "x", "player": "france", "data": {"step": "units", "cp": 2},
                            "form": EV._form("x", [EV._pick("units", "3 land units of one formation", found[inland[0]] + found[inland[1]], 3, 3)])}
    with pytest.raises(EV.Refused, match="choose 3"):
        EV.answer(port, "france", {"units": [o["value"] for o in found[inland[1]][:2]]})
    assert EV.answer(port, "france", {"units": [o["value"] for o in found[inland[0]]]}) is None
    assert _n(port, inland[0], "portugal") == 0


def test_espionage_asks_for_no_more_cards_than_may_be_discarded():
    """EV4-9."""
    hand = [C(1), dict(C(2, "TM-015"), mandatory=True), dict(C(3, "TM-016"), mandatory=True)]
    port = At(_gv(), hands={"spain": hand, "france": []})
    _play(port, "TM-074", "spain")
    p = EV.answer(port, "spain", {"target": "france"})
    f = p["form"]["fields"][0]
    assert (f["min"], f["max"]) == (1, 1)
    f.update(min=2, max=2)                                                                  # a form of before
    port._gv["tm_event"] = p
    assert EV.answer(port, "spain", {"discard": ["1"]}) is None and port.discarded == [("spain", 1)]


def test_missive_between_kings_with_no_card_to_give_asks_nothing():
    port = At(_gv(), hands={"spain": [C(1, home=True), C(2, "TM-130")]})
    assert _play(port, "TM-083", "spain") is None
    port = At(_gv(), hands={"spain": [C(1, home=True), C(2)]})
    assert _play(port, "TM-083", "spain")


def _captive(gv, power, holder):
    lid = next(x for x, l in de._tm_board_def()["leaders"].items() if l.get("power") == power and not l.get("naval"))
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("id") != lid] + [{"kind": "leader", "id": lid, "space": f"dungeon.{holder}"}]
    return lid


def test_ransomed_leaders_return_to_shared_and_acquired_home_spaces():
    """EV4-14 (2.4, 22.1)."""
    gv = _gv()
    gv["nasrids_surrender"] = True
    for s in ("toledo", "malaga"):
        _own(gv, s, "castile")
    _own(gv, "barcelona", "aragon")
    lid = _captive(gv, "castile", "france")
    port = At(gv)
    _play(port, "TM-087", "portugal")
    p = EV.answer(port, "portugal", {"leaders": [lid]})
    assert {"toledo", "malaga"} <= set(_opts(p, "l0")) and p["asks"] == "spain"
    assert "barcelona" not in _opts(p, "l0")                 # Aragon's: his own power's only (the owner's ruling of 28 Dec 2026)
    gv = _gv()
    _own(gv, "gibraltar", "nasrid")
    lid = _captive(gv, "nasrid", "spain")
    port = At(gv)
    _play(port, "TM-087", "portugal")
    assert "gibraltar" in _opts(EV.answer(port, "portugal", {"leaders": [lid]}), "l0")


def test_treachery_sends_the_squadrons_inside_to_the_turn_track():
    """EV5-16 (17.3)."""
    gv = _gv(castile=[("malaga", 4, None)], nasrid=[("malaga", 1, "nasrid.inf.1")])
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") == "leader" and m.get("space") == "malaga")]
    DIP._set_relation(gv, "castile", "nasrid", "war")
    gv["tm_markers"].append({"kind": "unit", "space": "malaga", "ctype": "nasrid.ns", "v": 1, "face": "S"})
    gv = SG.record(gv, "malaga", "spain", ["castile"], "muslim", ["nasrid"], 1, 0)
    port, st = _immediate(gv, "malaga", "spain", "TM-095", dice=[1] * 9, hands={"spain": ["TM-095"]}, impulse=1)
    _walk(port, st, {}, stop=("battle",))
    assert port.logged("tm_assault_treachery")[0]["eliminated"] == 1
    assert _at(port, "turn_track") == ["nasrid.ns"] and not [c for c in _at(port, "malaga") if c.startswith("nasrid")]


def test_a_squadron_alone_counts_for_great_drowsiness():
    """EV5-18."""
    gv = _gv(guanche=[("acentejo", 3, "guanche.reg.1")])
    gv["tm_markers"].append({"kind": "unit", "space": "lanzarote", "ctype": "spain.ns", "v": 1, "face": "S"})
    assert _play(At(gv), "TM-103", "france")


def test_france_takes_the_independent_italian_spaces_before_borgia_is_placed():
    """EV6-3."""
    port = At(_gv(), turn=2)
    p = _play(port, "TM-120", "france")
    b = E.board(port._gv, 2)
    taken = port.logged("tm_event")[0]["control"]
    assert taken and "siena" in _opts(p, "space") and b.controller("siena") == "france"
    EV.answer(port, "france", {"space": "siena"})
    assert _n(port, "siena", "france") == 4
    # with none of them free of Unrest, the control stands all the same
    gv = _gv()
    for s, x in de._tm_board_def()["spaces"].items():
        if x.get("zone") == "Italy":
            _status(gv, s)
    port = At(gv, turn=2)
    assert _play(port, "TM-120", "france") is None and E.board(port._gv, 2).controller("siena") == "france"


def test_natural_disasters_gives_its_vp_and_its_dice_only_allow():
    """EV6-9, EV6-10."""
    port = At(_gv())
    assert _play(port, "TM-115", "france") is None and _vp(port, "france") == ["vp_disaster_1"]
    port = At(_gv())
    assert _play(port, "TM-115", "spain") is None and _vp(port, "spain") == []
    port = FakeCols(_cols(_gv()), dice=[5, 5, 5])
    _play(port, "TM-115", "spain")
    p = EV.answer(port, "spain", {"cols": ["cape_verde", "x2"]})
    assert p["form"]["fields"][0]["min"] == 0 and EV.answer(port, "spain", {"cols": []}) is None
    assert port._gv["colonies"]["elmina"]["owner"] != "none"


def _unasked():
    """Nobody asks to be asked for Admiralty after the rolls (TM-047)."""
    return {k: v for k, v in _gv().items() if k != "tm_window_cfg"}


def test_both_fleets_sunk_the_side_with_the_most_dice_keeps_a_unit():
    """EV6-2 (16.2 step 8)."""
    port = At(_unasked(), dice=[6] * 13)                                                         # 6 against 7
    OV.setup(port, "muslim")
    OV.fight(port, "spain", cp=1)
    r = port.logged("tm_ov_war_round")[0]
    assert r["kept"] == "muslim" and r["ottoman_sunk"] == 2 and r["christian_sunk"] == 2
    assert port._gv["tm_ov_war"]["winner"] == "muslim" and port.logged("tm_ov_war_end")[0]["vp"] == {"muslim": 2}


def test_both_fleets_sunk_with_the_same_dice_the_defender_wins():
    """EV6-2: the free round of a Christian event is 7 dice against 7; the Muslim defends."""
    port = At(_unasked(), dice=[6] * 14)
    OV.setup(port, "france")
    OV.fight(port, "france", cp=0, first=True)
    assert port.logged("tm_ov_war_round")[0]["kept"] == "muslim"
    # the Muslim spends the CP with 2 squadrons left (4 + 1 + 1) against 2 and the Great Captain (4 + 1): his are more;
    # with one (2 + 1 + 1) the Christians' 5 are, and whoever pays says which of their squadrons is left
    port = At(_unasked())
    OV.setup(port, "france")
    for m in OV.ships(port._gv, "muslim")[:2]:
        port._gv["tm_markers"].remove(m)
    port.dice = [6] * 9
    p = OV.fight(port, "muslim", cp=1)
    assert port.logged("tm_ov_war_round")[0]["kept"] == "christian" and p["who"] == "muslim"
    p = OV.take_losses(port, ["venice"])
    assert [m["ctype"] for m in OV.ships(port._gv, "christian")] == ["spain.nsw"]
    OV.finish(port, None)
    assert port._gv["tm_ov_war"]["winner"] == "christian"


def test_a_card_pays_a_declaration_of_war_once():
    """RULB-8."""
    from tests.test_rules_tm_ransom_war import FakePort as WarPort, card, war
    p = war(WarPort(hands={"muslim": [card(1, cp=1)]}))
    with pytest.raises(ValueError, match="cost 2 CP; the cards chosen give 1"):
        DIP.declare(p, "muslim", [{"by": "north_africa", "target": "france"}], [1, 1])

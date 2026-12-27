"""TM, third audit (27 Dec 2026), part E: the event cards and their forms (an option with nothing to act
on is not offered, a lawful answer is never refused) and what stays hidden. One case for each finding,
its number in the comment."""
import copy
import json

import pytest

from app.castle import deck_engine as de
from app.castle import models as cm
from app.castle import schemas as SC
from app.castle.games.tm import actions as A
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import founding as FD
from app.castle.games.tm import impulses as IMP
from app.castle.games.tm import minors as MN
from app.castle.games.tm import moves as mv
from app.castle.games.tm import spring as SP
from tests.test_rules_tm_engagement import D
from tests.test_rules_tm_events import FakeHands, FakePile, _field_of, _gv, _own, _play
from tests.test_rules_tm_hand_cards import C, FakeCards
from tests.test_tm_audit2_c import table     # noqa: F401 (a fixture)

SEA = next(iter(D["seas"]))


def _unit(space, ctype, face=None, v=1, **kw):
    return {"kind": "unit", "space": space, "ctype": ctype, "v": v, **({"face": face} if face else {}), **kw}


def _vals(p, key="option"):
    return [o["value"] for o in _field_of(p, key)["options"]]


def _status(gv, sid, typ="unrest"):
    gv["tm_markers"].append({"kind": "status", "type": typ, "space": sid})


# ── what only some may read ──────────────────────────────────────────────────

def test_pageb1_only_france_reads_which_cards_spain_shows(table, player_api):
    t = table()
    t.ready("spain", 5, {"spain": ["TM-055", "TM-081", "TM-093", "TM-085"]})
    ids = [t.inst(n).id for n in ("TM-055", "TM-081", "TM-093")]
    names = [t.inst(n).card.name for n in ("TM-055", "TM-081", "TM-093")]
    t.set(tm_event={"nid": EV.SPLIT_LATER, "name": "x", "player": "spain", "asks": "spain", "turn": 5, "data": {"step": "show"}, "form": {
        "title": "x", "text": "", "fields": [EV._hand_pick("show", "Show 3 cards to France", "spain", exclude=("home",), lo=3, hi=3)]}})
    said = t.answer("spain", show=[str(i) for i in ids])
    read = lambda f: (t.admin if f == "moderator" else t.api[f] if f in t.api else player_api("p7"))(
        "GET", f"/games/{t.gid}").json()["game_variables"]["tm_event"]
    keep = lambda ev: next(f for f in ev["form"]["fields"] if f["key"] == "keep")
    for ev in (said["event"], read("spain"), read("portugal"), read("muslim"), read("nobody")):
        assert keep(ev)["options"] == [] and "data" not in ev and ev["asks"] == "france"
        assert not any(str(i) in json.dumps(ev["form"]) for i in ids) and not any(n in json.dumps(ev) for n in names)
    for f in ("france", "moderator"):                      # PAGEB-7: by their names
        assert [(o["value"], o["label"]) for o in keep(read(f))["options"]] == list(zip(map(str, ids), names))
    # a form of before, whose field does not say it is secret
    gv = copy.deepcopy(dict(t.gv))
    keep(gv["tm_event"]).pop("secret")
    t.set(tm_event=gv["tm_event"])
    assert keep(read("portugal"))["options"] == [] and len(keep(read("france"))["options"]) == 3
    # the journal neither
    t.answer("france", keep=str(ids[1]))
    log = json.dumps(player_api("p7")("GET", f"/games/{t.gid}/log").json())
    assert names[1] not in log and t.inst("TM-081").held_by_player_id == t.seat_id("france")


def test_pageb1_the_next_event_of_the_queue_is_scrubbed_for_who_answered():
    ev = {"nid": "TM-123", "player": "france", "asks": "france", "data": {"ids": [7, 9]}, "form": {"title": "t", "private": "p", "fields": [
        {"key": "keep", "options": [], "hand": {"of": "france", "only": [7]}}]}}
    other = SC.tm_event_for(ev, ["spain"])
    assert "data" not in other and other["form"] == {"title": "t", "fields": [{"key": "keep", "options": [], "hand": {"of": "france"}}]}
    assert SC.tm_event_for(ev, ["france"]) == SC.tm_event_for(ev, ["moderator"]) == ev and SC.tm_event_for(None, []) is None


def test_the_resources_aboard_a_nao_are_its_players(table):           # the same leak as PAGEB-1
    t = table()
    st = {"id": 3, "kind": "nao_cargo", "turn": 1, "mover": "portugal", "nao": "nao_p01", "from": "ocean_1", "to": "ocean_1", "warnings": [],
          "step": "x_keep", "waiting": ["portugal"], "pending": {"ask": "x_keep", "keep": 1, "ids": [71, 72]}}
    t.set(tm_engagement=st)
    pend = lambda api: api("GET", f"/games/{t.gid}").json()["game_variables"]["tm_engagement"]["pending"]
    assert pend(t.api["portugal"])["ids"] == pend(t.admin)["ids"] == [71, 72]
    for f in ("spain", "france", "muslim"):
        assert pend(t.api[f]) == {"ask": "x_keep", "keep": 1}


def test_what_undoes_an_action_is_not_shown(table):                    # nor the private settings it carries
    t = table()
    t.set(tm_undo={"by": "france", "turn": 1, "label": "a militia", "hash": "h", "back": [{"op": "set", "path": ["tm_window_cfg"], "value": {"spain": 1}}]})
    for api in (t.api["muslim"], t.api["france"]):
        assert api("GET", f"/games/{t.gid}").json()["game_variables"]["tm_undo"] == {"by": "france", "turn": 1, "label": "a militia"}
    assert t.gv["tm_undo"]["back"]


# ── TM-123 Jews Expelled ─────────────────────────────────────────────────────

def test_fixev4_the_form_does_not_say_that_a_card_is_mandatory():
    forms = []
    for mandatory in (True, False):
        port = FakeCards(_gv(), {"spain": [dict(C(1), mandatory=mandatory)], "portugal": [C(2)], "france": [C(3)]})
        p = _play(port, "TM-123", "france")
        assert _field_of(p, "keep")["hand"]["only"] == ([1] if mandatory else [1, 2])
        assert bool(p["form"].get("private")) == mandatory
        forms.append(SC.tm_event_for(p, ["spain"]))
    assert forms[0] == forms[1]


@pytest.mark.parametrize("who, own", [("portugal", 2), ("spain", 1)])
def test_rul78_2_the_card_taken_from_the_other_is_not_drawn_again(who, own):
    class Last(FakeCards):                                 # the die that hurts: the last card that entered the hand
        def random_card(self, f):
            return self.cards[f][-1]["id"]
    port = Last(_gv(), {"spain": [C(1)], "portugal": [C(2)]})
    p = _play(port, "TM-123", who)
    assert sorted(p["data"]["ids"]) == [1, 2]
    assert [s["from"] for s in port.logged("tm_event")[0]["stolen"]] == ["spain", "portugal"]


# ── TM-012: 8 CP only for naval actions, whatever a resource adds (RUL78-A2) ─

def _tlemcen(t):
    t.ready("muslim", 4, {"muslim": ["TM-012", "TM-308"]})
    t.play("muslim", "TM-012")
    t.answer("muslim", option="cp")
    t.put("fez", ("north_africa.inf.1", 1, "R"), clear=True)


def test_rul78_a2_only_the_resources_cp_are_free(table):
    t = table()
    _tlemcen(t)
    assert t.left("muslim") == 8
    r = t.move("muslim", "fez", "meknes", "north_africa|inf|R", code=400)
    assert "only for naval actions" in r["detail"]
    st = copy.deepcopy(t.gv["tm_impulse"])
    IMP.impulse_of(st, 4)["extensions"] = [{"card": "x", "cp": 2}]
    t.set(tm_impulse=st)
    row = lambda k: next(r for r in A.menu(t.gv, 4, "muslim")["actions"] if r["key"] == k)
    assert not row("move_clear").get("why_not") and "only for" not in str(row("militia").get("why_not"))      # the menu says the same as the map
    t.move("muslim", "fez", "meknes", "north_africa|inf|R")
    t.move("muslim", "meknes", "fez", "north_africa|inf|R")
    r = t.move("muslim", "fez", "meknes", "north_africa|inf|R", code=400)
    assert "8 of this impulse's CP are only for naval actions" in r["detail"] and t.left("muslim") == 8
    assert "only for naval actions" in row("move_clear")["why_not"] and "only for naval actions" in row("militia")["why_not"]
    assert "only for naval" not in str(row("corsair").get("why_not")) and not row("naval_move").get("why_not")


def test_rul78_a2_the_naval_actions_do_not_use_up_the_free_cp():
    st = IMP.fresh(4, set())
    st["current"] = "muslim"
    st, _ = IMP.note(st, 4, "muslim", "event", set(), card="Barbary Pirates of Tlemcen", cp=8)
    st = IMP.grant(st, 4, "muslim", "Barbary Pirates of Tlemcen", only=list(IMP.NAVAL_ONLY), only_label="Barbary Pirates of Tlemcen")
    IMP.impulse_of(st, 4)["extensions"] = [{"card": "x", "cp": 2}]
    for _ in range(8):
        st, _e, w = IMP.spend(st, 4, "muslim", "corsair", cp=1)
        assert not w
    assert IMP.only_refusal(st, 4, "muslim", "move_clear", 2) is None
    assert IMP.only_refusal(st, 4, "muslim", "move_clear", 3)
    _s, _e, w = IMP.spend(st, 4, "muslim", "move_clear", cp=3)
    assert any("only for" in x for x in w)


# ── TM-049 Boarding and Capture ──────────────────────────────────────────────

def _boarding(*extra):
    gv = _gv()
    gv["tm_markers"] += [_unit(SEA, "france.ns", "S"), _unit(SEA, "spain.ns", "S"), *extra]
    return FakeHands(gv)


def test_fixev2_the_squadron_chosen_is_the_one_taken_whatever_moved():
    port = _boarding()
    p = _play(port, "TM-049", "france")
    (v,) = [x for x in _vals(p, "target") if x.startswith("ns|")]
    port._gv["tm_markers"].insert(0, _unit("fez", "north_africa.inf.1", "R"))
    EV.answer(port, "france", {"target": v})
    assert [m["ctype"] for m in port._gv["tm_markers"] if m.get("boarded")] == ["spain.ns"]


@pytest.mark.parametrize("old", [False, True])
def test_fixev2_a_squadron_gone_is_asked_again(old):
    port = _boarding(_unit(SEA, "portugal.ns", "S"))
    p = _play(port, "TM-049", "france")
    spain = next(o for o in _field_of(p, "target")["options"] if "|spain.ns|" in o["value"])
    ms = port._gv["tm_markers"]
    i = next(i for i, m in enumerate(ms) if m.get("ctype") == "spain.ns" and m["space"] == SEA)
    if old:                                                # a form of before: its place in the list
        f = port._gv["tm_event"]["form"]["fields"][0]
        next(o for o in f["options"] if o["value"] == spain["value"])["value"] = f"ns|{i}"
        spain = {"value": f"ns|{i}"}
    ms[i] = {"kind": "control", "space": "fez", "power": "north_africa", "shape": "square"}
    p = EV.answer(port, "france", {"target": spain["value"]})
    assert "choose again" in p["form"]["text"] and not any(m.get("boarded") for m in ms)
    assert ["portugal.ns" in v for v in _vals(p, "target")] == [True]
    EV.answer(port, "france", {"target": _vals(p, "target")[0]})
    assert [m["ctype"] for m in port._gv["tm_markers"] if m.get("boarded")] == ["portugal.ns"]


def test_fixev2_a_form_of_before_still_takes_its_squadron():
    port = _boarding()
    _play(port, "TM-049", "france")
    i = next(i for i, m in enumerate(port._gv["tm_markers"]) if m.get("ctype") == "spain.ns" and m["space"] == SEA)
    port._gv["tm_event"]["form"]["fields"][0]["options"][0]["value"] = f"ns|{i}"
    assert EV.answer(port, "france", {"target": f"ns|{i}"}) is None and port._gv["tm_markers"][i]["boarded"] == "france"


@pytest.mark.parametrize("where", ["turn_track", "denia", "turn.5"])
def test_fixev6_only_the_squadrons_at_sea_are_boarded(where):
    gv = _gv()
    gv["tm_markers"] = [_unit(where, "spain.ns", "S"), _unit(where, "nasrid.ns", "S"), _unit(where, "portugal.ns", "S")]
    assert EV.boarding_targets(gv, "spain") == ([], [])


# ── the pool and the spaces ──────────────────────────────────────────────────

def test_fixev10_the_pool_holds_when_the_event_sent_away_as_many_as_it_placed():
    """TM-034: the 4 Aragonese in Atella go to Naples and 4 new ones enter Atella, with 31 of the 34 on the map."""
    big = [_unit("zaragoza", "aragon.inf.6", "R", 6)] + [_unit("valencia", "aragon.inf.4", "R", 4)] * 2 \
        + [_unit("barcelona", "aragon.inf.2", "R", 2)] * 4 + [_unit("huesca", "aragon.inf.1", "R")] * 5
    four = lambda s: [_unit(s, "aragon.inf.1", "R")] * 4
    before = big + [_unit("atella", "aragon.inf.4", "R", 4)]
    assert SP.tidy_pool(before) == before and SP.class_totals(before)[(None, "aragon|inf|R")] == 31
    out, dropped = SP.fit_pool(big + [_unit("naples", "aragon.inf.4", "R", 4)] + four("atella"), SP.class_totals(before))
    assert not SP.overdrawn(out) and dropped == [("atella", "aragon|inf|R")]
    assert SP.class_totals(out)[(None, "aragon|inf|R")] == 34


def test_rul78_7_no_units_in_a_nasrid_space_that_lost_its_home_property():
    gv = _gv()
    for s in ("loja", "baza", "granada"):
        _own(gv, s, "nasrid")
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") == "control" and m.get("space") in ("loja", "baza", "granada"))]
    before = EV.home_spaces(gv, 4, "nasrid", "muslim")
    assert {"loja", "baza"} <= set(before)
    gv["tm_markers"] += [{"kind": "control", "space": "baza", "power": "nasrid", "shape": "hex"},
                         {"kind": "control", "space": "granada", "power": "nasrid", "shape": "square"}]
    now = EV.home_spaces(gv, 4, "nasrid", "muslim")
    assert "baza" not in now and {"loja", "granada"} <= set(now)              # a key never loses it (20.1)
    assert ("baza", "nasrid") not in A._home_spaces0(gv, 4, "muslim")         # as the action menu
    assert "baza" not in {v.split("|")[1] for v in _vals_of_units(gv)}


def _vals_of_units(gv):
    port = FakeHands(gv)
    port.turn_ = 4
    _play(port, "TM-001", "muslim")
    p = EV.answer(port, "muslim", {"option": "units"})
    return [o["value"] for f in p["form"]["fields"] for o in f["options"]]


# ── influence (FIXEV-11, RUL78-4) ────────────────────────────────────────────

def test_only_the_minors_where_the_marker_may_go_up():
    gv = _gv()
    gv["tm_minors"] = {"venice": {"banned": ["france"]}, "genoa": {"infl": {"france": 6}}, "florence": {"infl": {"france": 5}}}
    assert MN.can_rise(gv, "france") == ["papacy", "navarre", "florence", "naples"]
    assert MN.can_rise(gv, "france", EV.ITALIAN) == ["florence", "naples"]
    port = FakeHands(copy.deepcopy(gv))
    _play(port, "TM-073", "france")
    p = EV.answer(port, "france", {"option": "infl"})
    assert _vals(p, "minor") == ["papacy", "navarre", "florence", "naples"] and "genoa" in _vals(p, "check")
    assert _vals(EV._prince_influence(FakeHands(copy.deepcopy(gv)), "france") and {"form": EV._prince_influence(FakeHands(gv), "france")}, "minor") \
        == ["florence", "naples"]


def _all_closed(who):
    return {m: {"banned": [who]} if i % 2 else {"infl": {who: 6}} for i, m in enumerate(MN.MINORS)}


def test_fixev11_nothing_to_raise_is_said_before_the_card_is_spent():
    gv = dict(_gv(), tm_minors=_all_closed("france"))
    assert "influence" in EV.event_problem(gv, 1, "TM-073", "france")
    gv["tm_minors"]["genoa"]["control"] = "spain"
    port = FakeHands(gv)
    assert EV.event_problem(gv, 1, "TM-073", "france") is None and _vals(_play(port, "TM-073", "france")) == ["deact"]


def test_rul78_4_fez_places_its_units_with_no_influence_to_raise():
    gv = dict(_gv(), tm_minors=_all_closed("muslim"))
    port = FakeHands(gv)
    _play(port, "TM-002", "muslim")
    p = EV.answer(port, "muslim", {"option": "units"})
    f = _field_of(p, "minor")
    assert f["options"] == [] and f["min"] == 0
    ans = {x["key"]: x["options"][0]["value"] for x in p["form"]["fields"] if x["key"] not in ("minor", "check")}
    assert EV.answer(port, "muslim", ans) is None and "infl" not in port.logged("tm_event")[-1]


def test_rul78_4_albuquerque_offers_the_influence_only_where_it_may_rise():
    gv = dict(_gv(), tm_minors={"florence": {"infl": {"portugal": 6}}, "naples": {"banned": ["portugal"]}})
    assert _vals(_play(FakeHands(gv), "TM-067", "portugal")) == ["nao"]
    gv = dict(_gv(), tm_minors={"florence": {"infl": {"portugal": 6}}})
    port = FakeHands(gv)
    _play(port, "TM-067", "portugal")
    assert _vals(EV.answer(port, "portugal", {"option": "infl"}), "minor") == ["naples"]


# ── a space in Unrest gives its holder nothing (12.4; RUL78-5, FIXEV-8) ──────

def test_rul78_5_rome_and_the_trading_cities_in_unrest():
    for unrest, by in ((False, 2), (True, 1)):
        gv = _gv()
        _own(gv, "rome", "france")
        _own(gv, "genoa", "france")
        if unrest:
            _status(gv, "rome")
            _status(gv, "genoa")
        assert bool(EV._med_mods(gv, 1, "france")) != unrest
        port = FakeHands(gv)
        _play(port, "TM-109", "france")
        ch = port.logged("tm_event")[0]["infl"][0]
        assert ch["to"] - ch["from"] == by
        gv = _gv()
        _own(gv, "rome", "north_africa")
        if unrest:
            _status(gv, "rome")
        assert EV._two_moves_form(FakeHands(gv), "spain", "t")["who"] == ("spain" if unrest else "muslim")


def test_rul78_5_no_line_to_a_port_in_unrest():
    gv = _gv()
    b = EV._board(gv, 1)
    cant = [s for s, x in b.spaces.items() if "cantabrian" in (x.get("ports") or [])]
    port = next(s for s in cant if b.player_of(b.controller(s)) == "spain")
    near = next(n for n in sorted(de._tm_land_adj()[port]) if n not in cant)
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("kind") not in ("mesta", "unit", "status")] + [{"kind": "mesta", "space": near}]
    _own(gv, near, "castile")
    assert port in de._tm_mesta_ports(EV._board(gv, 1))["ports"]
    _status(gv, port)
    assert port not in de._tm_mesta_ports(EV._board(gv, 1))["ports"]


def _canary(gv, sid, power):
    """This space the power's, with no units; no other Canary space is anybody's yet."""
    if not any(m.get("mine") for m in gv["tm_markers"]):
        gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("kind") != "control" or m.get("space") not in EV.CANARIES] \
            + [{"kind": "x", "mine": True}]
    _own(gv, sid, power)
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("space") == sid and m.get("kind") in ("unit", "leader"))]


def test_fixev8_a_canary_space_in_unrest_gives_no_units():
    a, c = EV.CANARIES[:2]
    gv = _gv()
    _canary(gv, a, "castile")
    assert EV.event_problem(gv, 3, "TM-101", "spain") is None
    _status(gv, a)
    assert "Canary" in EV.event_problem(gv, 3, "TM-101", "spain")
    assert EV.event_problem(gv, 3, "TM-101", "france") is None                 # its 4 CP all the same
    _canary(gv, c, "portugal")
    p = _play(FakeHands(gv), "TM-101", "spain")
    assert p["asks"] == "portugal" and p["data"]["step"] == "units"            # the only one, not asked
    assert {v.split("|")[1] for v in _vals(p, "u0")} == {c}


def test_fixev8_the_plague_leaves_nothing_to_build():
    a = EV.CANARIES[0]
    gv = _gv()
    _canary(gv, a, "castile")
    _status(gv, a, "plague")
    port = FakeHands(gv)
    assert _play(port, "TM-101", "spain") is None and "nothing may be built" in port.logged("tm_event")[-1]["note"]


# ── units, voyages, the Canaries (FIXEV-5, 7, 9; RUL78-8) ────────────────────

def test_fixev7_a_squadron_alone_in_the_canaries_is_units_there():
    gv = _gv()
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("space") not in EV.CANARIES or m.get("kind") != "unit"] \
        + [_unit(s, "guanche.reg.1") for s in EV.CANARIES[:3]]
    port = FakeHands(copy.deepcopy(gv))
    assert _play(port, "TM-019", "spain") is None                              # none there: the CP
    gv["tm_markers"].append(_unit(EV.CANARIES[0], "spain.ns", "S"))
    p = _play(FakeHands(gv), "TM-019", "spain")
    assert p and _field_of(p, "units")["max"] == 2


@pytest.mark.parametrize("nid", sorted(EV.VOYAGE))
def test_fixev9_no_settlement_counter_is_said_before_the_card_is_spent(nid, monkeypatch):
    v = EV.VOYAGE[nid]
    monkeypatch.setattr(EV, "_voyage_naos", lambda gv, who: ["nao_p01"])
    gv = dict(_gv(), colonies={"x": {"ocean": v["zone"], "owner": None}})
    assert EV.event_problem(gv, 4, nid, v["who"]) is None
    monkeypatch.setattr(FD, "counters_left", lambda *a: 0)
    assert "no settlement counter left" in EV.event_problem(gv, 4, nid, v["who"])


def test_rul78_8_the_powers_of_portugal_and_france():
    gv = _gv()
    beltranejos = next(s for s, x in D["spaces"].items() if x.get("home") == "beltranejos")
    for who, first, second, sid, off in (("portugal", "portugal", "beltranejos", beltranejos, "beltranejos_surrender"),
                                          ("france", "france", "catalonia", "barcelona", "catalans_surrender")):
        gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("space") != sid]
        _own(gv, sid, first)
        assert EV._unit_powers(gv, who, "reg", sid) == [first, second]
        assert EV._unit_powers(dict(gv, **{off: True}), who, "reg", sid) == [first]
    assert EV._unit_powers(gv, "france", "reg", "paris") == ["france"] and EV._unit_powers(gv, "portugal", "reg", "lisbon") == ["portugal"]
    assert EV._unit_powers(gv, "france", "ns", "barcelona") == ["france"]


# ── options with nothing behind them (FIXEV-12, TEXT-1) ──────────────────────

def test_fixev12_the_alhambra():
    gv = _gv()
    assert _vals(_play(FakeHands(copy.deepcopy(gv)), "TM-001", "muslim")) == ["units", "vp"]
    _own(gv, "granada", "castile")
    assert _vals(_play(FakeHands(copy.deepcopy(gv)), "TM-001", "muslim")) == ["units"]
    for s, x in D["spaces"].items():
        if "nasrid" in (x.get("home"), x.get("home2")):
            _own(gv, s, "castile")
    assert "Granada" in EV.event_problem(gv, 1, "TM-001", "muslim")


def test_fixev12_joanna():
    gv = _gv()
    homes = [s for s, x in D["spaces"].items() if x.get("home") == "beltranejos"]
    keys = [s for s in homes if D["spaces"][s].get("type") == "key"]
    for s in keys:
        _own(gv, s, "beltranejos")
    assert _vals(_play(FakeHands(copy.deepcopy(gv)), "TM-004", "portugal")) == ["a", "vp"]
    for s in homes:
        _own(gv, s, "castile")
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("space") not in homes or m.get("kind") == "control"]
    port = FakeHands(copy.deepcopy(gv))
    assert _vals(_play(port, "TM-004", "portugal")) == ["a"]
    assert EV.answer(port, "portugal", {"option": "a"}) is None and port.cps == [("portugal", 4)]      # "Then play 4 CP"
    gv["tm_markers"].append(_unit(homes[0], "beltranejos.inf.1", "R"))
    port = FakeHands(gv)
    _play(port, "TM-004", "portugal")
    assert _vals(EV.answer(port, "portugal", {"option": "a"}), "group") == ["a"]


def test_fixev12_tanto_monta():
    gv = _gv()
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("id") not in ("ferdinand", "ferdinand_aragon")] \
        + [{"kind": "leader", "id": "ferdinand", "space": "avila"}]
    pile = [{"id": 2, "nid": "TM-085", "name": "Peasant Revolts", "mandatory": False, "mine_this_turn": False}]
    ask = lambda gv, pile: _play(FakePile(copy.deepcopy(gv), pile), "TM-005", "spain")
    assert _vals(ask(gv, pile)) == ["move", "retrieve"] and _vals(ask(gv, [])) == ["move"]
    dead = dict(gv, rulers={"spain": "ferdinand_ii"})
    assert _vals(ask(dead, pile)) == ["move"] and EV.event_problem(dead, 1, "TM-005", "spain") is None
    dead["tm_markers"] = [m for m in dead["tm_markers"] if m.get("id") != "ferdinand"]
    assert "Ferdinand" in EV.event_problem(dead, 1, "TM-005", "spain")
    dead["rulers"] = {}
    assert _vals(ask(dead, pile)) == ["retrieve"]


def test_fixev12_the_desert():
    gv = _gv()
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("kind") not in ("unit", "leader")]
    assert "no non-Muslim formation" in EV.event_problem(gv, 1, "TM-071", "france")
    inland = next(s for s, x in D["spaces"].items() if x.get("home") == "north_africa" and not EV.is_port(s) and not E.fortified(gv, s))
    gv["tm_markers"].append(_unit(inland, "castile.inf.1", "R"))
    assert EV.event_problem(gv, 1, "TM-071", "france") is None
    assert _vals(_play(FakeHands(gv), "TM-071", "france")) == ["formation"]


def test_fixev12_and_text1_the_war_of_fez(monkeypatch):
    p = _play(FakeHands(_gv()), "TM-002", "muslim")
    assert _vals(p) == ["units", "war"] and "by hand" not in str(p["form"])
    monkeypatch.setattr(EV, "war_targets", lambda *a, **k: [])
    assert _vals(_play(FakeHands(_gv()), "TM-002", "muslim")) == ["units"]


def test_the_page_refuses_the_card_before_it_is_spent(table):          # FIXEV-12, through the hand
    t = table()
    t.ready("france", 1, {"france": ["TM-071"]})
    t.set(tm_markers=[m for m in copy.deepcopy(t.gv["tm_markers"]) if m.get("kind") not in ("unit", "leader")])
    r = t.play("france", "TM-071", code=400)
    assert "its event cannot happen now" in r["detail"] and t.state_of("TM-071") == "in_hand"


# ── RUL78-3 ──────────────────────────────────────────────────────────────────

def test_rul78_3_no_secret_discard_of_a_home_card(table):
    t = table()
    t.ready("spain", 1, {"spain": ["TM-005"]})
    r = t.call("spain", "POST", f"/cards/{t.inst('TM-005').id}/secret-discard", 403)
    assert "only the moderator" in r["detail"] and t.state_of("TM-005") == "in_hand"


# ── FIXEV-5 ──────────────────────────────────────────────────────────────────

def test_fixev5_a_war_card_over_its_limit_refuses_only_what_goes_there():
    gv = _gv()
    gv["tm_markers"] += [_unit("war_brittany", "independent.reg.2-1", v=2)] + [_unit("war_brittany", "france.inf.1", "R")] * 11
    port = FakeHands(gv)
    _play(port, "TM-008", "france")
    p = EV.answer(port, "france", {"option": "units"})
    ans = {f["key"]: next(o["value"] for o in f["options"] if "|war_" not in o["value"]) for f in p["form"]["fields"] if f["min"]}
    next(f for f in port._gv["tm_event"]["form"]["fields"] if f["key"] == "u0")["options"].append({"value": "reg|war_brittany", "label": "x"})
    with pytest.raises(EV.Refused, match="still takes: 0"):
        EV.answer(port, "france", dict(ans, u0="reg|war_brittany"))
    EV.answer(port, "france", ans)
    assert port.logged("tm_event")[-1]["units"]

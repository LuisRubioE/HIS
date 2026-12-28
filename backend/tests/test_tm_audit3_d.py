"""TM: the third audit (27 December 2026), its part on piracy, escorts, exploration, the Winter and
the units of an allied minor power (16.1, 16.4, 16.5, 18, 21.3, 21.8, 22.1): one case or more for each."""
import copy
import json
import pathlib
import shutil
import subprocess
from types import SimpleNamespace as NS

import pytest

from app.castle import deck_engine as de, models as cm, schemas, tm_plans
from app.castle.games.tm import actions as A
from app.castle.games.tm import diplomacy as DIP
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import exploration as X
from app.castle.games.tm import kemal as K
from app.castle.games.tm import naval as N
from app.castle.games.tm import ocean_piracy as O
from app.castle.games.tm import piracy as P
from app.castle.games.tm import spring as SP
from app.castle.games.tm import winter_home as WH
from tests.conftest import tm_headlines_over
from tests.test_rules_tm_engagement import _board
from tests.test_rules_tm_events import FakeHands, _field_of, _own, _play
from tests.test_rules_tm_events import _gv as _evgv
from tests.test_rules_tm_ocean_piracy import NAO
from tests.test_rules_tm_ocean_piracy import _gv as _ogv
from tests.test_rules_tm_piracy import PFake
from tests.test_tm_audit2_f import LEAD, SHIP, card, winter
from tests.test_tm_audit2_f import table  # noqa: F401  (the fixture)
from tests.test_tm_audit2_f import dice as fix_dice
from tests.test_tm_plans import _all, _winter_done, logs, mine, plan

D = de._tm_board_def()
LENT = lambda space, printed, to, **kw: dict(SHIP(space, printed), lent_to=to, **kw)
UNIT = lambda space, ctype, v=1, face="R": {"kind": "unit", "space": space, "ctype": ctype, "v": v, "face": face}


def _gv(*markers, allies=None, wars=(), peace=(), **gv):
    """A map with only these pieces; allies {minor: power}, wars and peace as pairs of powers."""
    out = _board()
    out["tm_markers"] += copy.deepcopy(list(markers))
    if allies:
        out["tm_minors"] = {m: {"control": p} for m, p in allies.items()}
        for m, p in allies.items():
            for s, sp in D["spaces"].items():
                if sp.get("home") == m:
                    _own(out, s, p)
    out.update(gv)
    for a, b in wars:
        DIP._set_relation(out, a, b, "war")
    for a, b in peace:
        DIP._set_relation(out, a, b, None)
    return out


def _at(gv, sid, ctype):
    return sum(int(m.get("v") or 1) for m in gv["tm_markers"] if m.get("space") == sid and m.get("ctype") == ctype)


def _b(gv, turn):
    return de._TmBoard(NS(game_variables=gv, current_turn=turn), turn)


# ── ORAWAR-1: 16.4, one active power, and only its wars bring defenders ──────

def _dice(gv, turn, zone, player, target, power, peace=False):
    return P.defence_dice(gv, turn, zone, player, target, peace, power)


def test_orawar1_the_nasrids_war_does_not_defend_against_a_north_african_corsair():
    gv = _gv(SHIP("cadiz", "north_africa", "C"), *[SHIP("palos") for _ in range(3)],
             wars=[("portugal", "north_africa")], peace=[("spain", "north_africa")], muley_hacen_zahara=True)
    assert E.at_war(gv, "castile", "nasrid") and not E.at_war(gv, "castile", "north_africa")
    d = _dice(gv, 3, "cadiz", "muslim", "portugal", "north_africa")
    assert d["ships"] == 0
    with_war = _dice(_gv(SHIP("cadiz", "north_africa", "C"), *[SHIP("palos") for _ in range(3)],
                         wars=[("spain", "north_africa")]), 3, "cadiz", "muslim", "portugal", "north_africa")
    assert with_war["ships"] == 3     # its own war does


def test_orawar1_nor_after_the_surrender_the_moriscos():
    gv = _gv(SHIP("cadiz", "north_africa", "C"), *[SHIP("palos") for _ in range(3)], wars=[("portugal", "north_africa")],
             peace=[("spain", "north_africa")], nasrids_surrender=True, nasrids_surrender_turn=4)
    d = _dice(gv, 6, "cadiz", "muslim", "portugal", "north_africa")
    assert d["ships"] == 0


def test_orawar1_nor_the_papacys_wars_for_its_ally():
    ships = [SHIP("barbary", "north_africa") for _ in range(3)] + [SHIP("lion", "france")]
    got = [_dice(_gv(*ships, papacy_ally=ally, peace=[("france", "north_africa")]), 2, "lion", "france", "spain", "france")["ships"]
           for ally in ("france", "spain")]
    assert got[0] == got[1] == 0


def test_orawar1_nor_the_beltranejos_war_with_castile():
    gv = _gv(SHIP("alboran", "portugal"), SHIP("cartagena"), SHIP("cartagena"), wars=[("portugal", "north_africa")],
             peace=[("spain", "portugal")])
    assert E.at_war(gv, "beltranejos", "castile") and not E.at_war(gv, "portugal", "castile")
    d = _dice(gv, 4, "alboran", "portugal", "north_africa", "portugal")
    assert d["ships"] == 0
    assert d["fortresses"] == _dice(_gv(SHIP("alboran", "portugal"), wars=[("portugal", "north_africa")], peace=[("spain", "portugal")],
                                        beltranejos_surrender=True), 4, "alboran", "portugal", "north_africa", "portugal")["fortresses"]


# ── ORAWAR-2, ORAMOVE-2: 2.4, Oran and Bejaia before Turn 4 ──────────────────

def test_orawar2_the_berber_ports_wait_for_turn_4():
    gv = _gv(SHIP("barbary", "portugal"), wars=[("portugal", "north_africa")])
    assert "bejaia" not in P.target_ports(gv, 2, "barbary", "north_africa", ["portugal"])
    assert "bejaia" in P.target_ports(gv, 4, "barbary", "north_africa", ["portugal"])
    early, late = (_dice(gv, t, "barbary", "portugal", "north_africa", "portugal")["fortresses"] for t in (2, 4))
    assert early < late


def test_oramove2_no_ship_avoids_or_retreats_to_a_port_not_in_play():
    gv = _gv(SHIP("alboran", "north_africa"))
    near = lambda turn: N.adjacent(gv, turn, "alboran", ["north_africa"])
    assert "oran" not in near(2) and "oran" in near(4)


# ── FIXSEA-8, ORAWAR-A1: 5.1, a leader stays with the ships of a minor of his ─

def _casanove(*ships, dice=()):
    gv = _gv(LEAD("casanove", "lion"), *ships, SHIP("barcelona"), allies={"genoa": "france"}, wars=[("france", "spain")])
    port = PFake(gv, dice=list(dice))
    port.turn = lambda: 2
    st = P.start(port, "lion", "spain", "france")
    for _ in range(12):
        if not st or st["step"] == "done" or not st.get("waiting"):
            break
        st = E.answer(port, st["waiting"][0], "pass", {})
    return port


def test_orawar_a1_casanove_pirates_with_genoese_squadrons_only():
    port = _casanove(SHIP("lion", "genoa"), SHIP("lion", "genoa"), dice=[1] * 30)
    where = next(m["space"] for m in port._gv["tm_markers"] if m.get("id") == "casanove")
    assert where == "lion" and _at(port._gv, "lion", "genoa.ns") == 2


# ── ORAWAR-4: 16.5, 21.3, the escort of an allied minor in the ocean ─────────

def test_orawar4_a_genoese_escort_defends_and_may_be_taken():
    spanish, genoese = _ogv(SHIP("ocean_1")), _ogv(SHIP("ocean_1", "genoa"))
    genoese["tm_minors"] = {"genoa": {"control": "spain"}}
    assert O._squadrons(genoese, "ocean_1", "spain") == O._squadrons(spanish, "ocean_1", "spain") == 1
    assert O.defence_dice(genoese, "ocean_1", "spain") == O.defence_dice(spanish, "ocean_1", "spain")
    assert [(x["cls"], x["n"]) for x in O._ship_avail(genoese, "ocean_1", "spain")] == [("genoa|ns|S", 1)]


# ── ORAWIN-1: 21.8, no Aragonese land unit, nor Ferdinand, to the Canaries ───

def test_orawin1_the_winter_sends_no_aragonese_to_lanzarote():
    gv = _gv(UNIT("seville", "aragon.inf.1", 2), LEAD("ferdinand", "agadir"), UNIT("agadir", "castile.inf.1", 2))
    _own(gv, "lanzarote", "castile")
    st = {s["ref"]: s for s in WH.options(gv, 2, "spain")["stacks"]}
    s = st["seville|aragon"]
    assert "lanzarote" not in s["nearest"] + s["home"]
    port = PFake(gv)
    WH.apply(port, "spain", {})
    assert not _at(port._gv, "lanzarote", "aragon.inf.1")
    with pytest.raises(WH.Refused):
        WH.apply(PFake(gv), "spain", {"units": {"seville|aragon": {"aragon|inf|R": {"lanzarote": 2}}}})


def test_orawin1_ferdinand_neither():
    gv = _gv(LEAD("ferdinand", "agadir"), UNIT("agadir", "castile.inf.1", 2))
    _own(gv, "lanzarote", "castile")
    o = WH.options(gv, 2, "spain")
    s = next(x for x in o["stacks"] if x["ref"] == "agadir|castile")
    assert "lanzarote" in s["nearest"]                                              # the Castilians may
    assert "lanzarote" in next(x for x in o["leaders"] if x["id"] == "ferdinand")["never"]
    with pytest.raises(WH.Refused):
        WH.apply(PFake(gv), "spain", {"units": {"agadir|castile": {"castile|inf|R": {"lanzarote": 2}}}, "leaders": {"ferdinand": "lanzarote"}})


def test_orawin1_nor_displaced_there():
    gv = _gv()
    _own(gv, "lanzarote", "castile")
    assert "lanzarote" in EV.displaced_to(gv, 2, "agadir", "castile")
    assert "lanzarote" not in EV.displaced_to(gv, 2, "agadir", "aragon")
    assert "lanzarote" not in EV.displaced_to(gv, 2, "agadir", "castile", leader="ferdinand")


def test_orawin1_new_aragonese_units_may_still_be_built_there():
    gv = _evgv()
    _own(gv, "lanzarote", "castile")
    assert EV._unit_powers(gv, "spain", "reg", "lanzarote") == ["castile", "aragon"]      # the owner's ruling of 26 Dec 2026 (TM-101)


# ── ORAMOVE-3, ORAWIN-3, ORAWIN-4: 18.5 and 21.3 ─────────────────────────────

def test_oramove3_a_minors_units_winter_in_their_majors_fortresses():
    nav = "navarre.reg.2-1"
    gv = _gv(UNIT("perpignan", nav, 2), UNIT("perpignan", "france.inf.1"), allies={"navarre": "france"})
    _own(gv, "perpignan", "france")
    s = next(x for x in WH.options(gv, 2, "france")["stacks"] if x["ref"] == "perpignan|navarre")
    assert s["status"] == "may" and s["stay"] == 4
    port = PFake(gv)
    WH.apply(port, "france", {})
    assert _at(port._gv, "perpignan", nav) == 2
    gv = _gv(UNIT("ceret", nav, 2), allies={"navarre": "france"})
    _own(gv, "perpignan", "france")
    _own(gv, "ceret", "france")
    s = next(x for x in WH.options(gv, 2, "france")["stacks"] if x["ref"] == "ceret|navarre")
    assert "perpignan" in s["nearest"] and "pamplona" in s["home"]


def test_orawin3_a_minors_unit_takes_up_the_room_of_a_strategic_space():
    sid = "saint_jean_pied_de_port"
    gv = _gv(UNIT(sid, "navarre.reg.2-1"), allies={"navarre": "portugal"})
    assert not de._tm_winter_room(_b(gv, 4), "portugal", sid) and de._tm_winter_room(_b(_gv(), 4), "portugal", sid)


def test_orawin4_a_catalan_does_not_winter_alone_in_a_french_strategic_space():
    gv = _gv(UNIT("avignon", "catalonia.inf.1", 2))
    s = next(x for x in WH.options(gv, 2, "france")["stacks"] if x["ref"] == "avignon|catalonia")
    assert s["stay"] == 0
    gv = _gv(UNIT("vic", "catalonia.inf.1", 2))
    _own(gv, "vic", "catalonia")
    assert next(x for x in WH.options(gv, 2, "france")["stacks"] if x["ref"] == "vic|catalonia")["stay"] >= 1


# ── FIXSEA-1, ORAVP-1: whose a unit is, in the Winter ────────────────────────

def test_fixsea1_who_has_a_captured_squadron_rolls_and_loses_it(table, monkeypatch):
    t = table([LENT("lisbon", "spain", "portugal", boarded=True), {"kind": "status", "type": "plague", "space": "lisbon"}],
              clear=("lisbon",), **winter())
    b = _b(t.gv, 1)
    assert de._tm_plague_exposure(b, "portugal")["lisbon"]["units"] == 1 and "lisbon" not in de._tm_plague_exposure(b, "spain")
    fix_dice(monkeypatch, 1)
    de.tm_resources_roll(t.db, t.game, "plague:portugal", {}, None, "t", auto=True)
    t.db.commit()
    assert not t.ships("lisbon", "spain")


def test_fixsea1_one_of_two_kinds_is_taken_by_its_class(table):
    t = table([SHIP("lisbon", "portugal"), LENT("lisbon", "spain", "portugal", boarded=True),
               {"kind": "status", "type": "plague", "space": "lisbon"}], clear=("lisbon",), **winter())
    kinds = de._tm_plague_exposure(_b(t.gv, 1), "portugal")["lisbon"]["classes"]
    lent = next(c for c in kinds if c.endswith("spain.ns"))
    left = E.remove_units(t.gv, "lisbon", [{"cls": lent, "n": 1}])[0]
    assert sorted(m["ctype"] for m in left["tm_markers"] if m.get("space") == "lisbon" and m["kind"] == "unit") == ["portugal.ns"]


def test_fixsea1_the_djerba_corsair_is_its_holders():
    from app.castle.games.tm import djerba as DJ
    m = {"kind": "unit", "space": "tunis", "ctype": DJ.CTYPE, "v": 1, "face": "C", "lent_to": "castile"}
    gv = _gv(m, {"kind": "status", "type": "plague", "space": "tunis"})
    _own(gv, "tunis", "castile")
    assert de._tm_plague_exposure(_b(gv, 3), "spain")["tunis"]["units"] == 1


@pytest.mark.parametrize("ship,allies", [(LENT("ocean_1", "spain", "france", boarded=True), {}), (SHIP("ocean_1", "genoa"), {"genoa": "france"}),
                                         (SHIP("ocean_1", "france"), {})])
def test_oravp1_every_escort_of_his_gives_its_modifier(ship, allies):
    gv = _gv(ship, allies=allies, colonies={"cape_verde": {"ocean": "ocean_1", "owner": "france", "resource_id": 7, "type": "naval"}})
    ns = _b(gv, 3)
    assert ns.squadrons_at("ocean_1", "france") == 1 and not ns.squadrons_at("ocean_1", "spain")


def test_oravp1_the_rolls_read_them(table):
    cols = {"cape_verde": {"ocean": "ocean_1", "owner": "france", "resource_id": 7, "type": "naval"}}
    t = table([SHIP("ocean_1", "genoa"), SHIP("ragusa", "genoa"), {"kind": "control", "space": "ragusa", "power": "france"}],
              clear=("ragusa",), colonies=cols, tm_minors={"genoa": {"control": "france"}}, **winter())
    mods = {it["key"]: it["mods"] for it in de.tm_resources_items(t.game) if it.get("mods")}
    assert ["Squadrons at Ragusa", 1] in mods["trade:ragusa"]
    assert any(["Naval escort in the zone", 2] in v for k, v in mods.items() if k != "trade:ragusa")


def test_oravp2_the_mesta_crosses_an_allys_space():
    def ports(ally):
        gv = _gv({"kind": "mesta", "space": "avila"})
        for s, sp in D["spaces"].items():
            if "castile" in (sp.get("home"), sp.get("home2")):
                _own(gv, s, "castile")
        _own(gv, "sanabria", "portugal")
        DIP._set_relation(gv, "spain", "portugal", "allied" if ally else None)
        return de._tm_mesta_ports(_b(gv, 4))["ports"]
    assert "corunna" in ports(True) and "corunna" not in ports(False)


# ── ORAWIN-A1: 22.1, 5.1, Kemal Reis after the surrender ─────────────────────

@pytest.mark.parametrize("loan", ["aid", "admiralty"])
def test_orawin_a1_the_surrender_ends_his_loan(loan):
    gv = _gv(dict(LEAD("kemal_reis", "sohail"), loaned="nasrid", loan=loan, loan_turn=4), nasrids_surrender=True)
    _own(gv, "sohail", "castile")
    ch = K.kemal_returns(gv["tm_markers"], 4, _b(gv, 4))
    m = K.marker(gv)
    assert ch and "loaned" not in m and m["space"] != "sohail"
    b = _b(gv, 4)
    assert m["space"] == "turn_track" or b.player_of(b.controller(m["space"])) == "muslim"


# ── ORAWIN-6: 20.1, which Morisco piece moves ────────────────────────────────

def test_orawin6_city_state_rebels_asks_which_regular():
    gv = _evgv(castile=[("baza", 1, "castile.inf.1")])
    gv["nasrids_surrender"] = True
    for s in ("almeria", "malaga"):
        gv["tm_markers"].append({"kind": "unit", "space": s, "ctype": EV.MORISCO_REG, "v": 1})
        _own(gv, s, "nasrid")
    _own(gv, "baza", "castile")
    port = FakeHands(gv, dice=[6] * 6)
    p = _play(port, "TM-069", "france")
    p = EV.answer(port, "france", {"space": "baza"})
    while p and p["data"].get("step") == "home":
        p = EV.answer(port, "france", {"home": "nasrid"})
    assert {o["value"] for o in _field_of(p, "from")["options"]} == {"almeria", "malaga"} and EV.asks(p) == "muslim"
    with pytest.raises(EV.Refused):
        EV.answer(port, "france", {"from": "malaga"})
    assert EV.answer(port, "muslim", {"from": "malaga"}) is None
    assert sorted(m["space"] for m in port._gv["tm_markers"] if m.get("ctype") == EV.MORISCO_REG) == ["almeria", "baza"]


def test_orawin6_morisco_uprising_asks_which_marker():
    gv = _evgv()
    gv["nasrids_surrender"] = True
    for s in ("guadix", "loja"):
        gv["tm_markers"].append({"kind": "piece", "type": EV.MORISCO_UP, "space": s})
    port = FakeHands(gv)
    p = _play(port, "TM-125", "muslim")
    assert [o["value"] for o in _field_of(p, "from")["options"]] == ["guadix", "loja"]
    up = next(o["value"] for o in _field_of(p, "up")["options"] if o["value"] not in ("guadix", "loja"))
    ans = {"up": [up], "from": "loja"}
    if any(f["key"] == "reg" for f in p["form"]["fields"]):
        ans["reg"] = [next(o["value"] for o in _field_of(p, "reg")["options"] if o["value"] not in (up, "guadix", "loja"))]
    EV.answer(port, "muslim", ans)
    assert sorted(m["space"] for m in port._gv["tm_markers"] if m.get("type") == EV.MORISCO_UP) == sorted(["guadix", up])


# ── ORAACT-4: 16.1, Turn 2 ───────────────────────────────────────────────────

def test_oraact4_on_turn_2_zone_1_is_on_the_way():
    assert X.where_problem("ocean_1", "portugal", 2, False, False) is None
    assert X.where_problem("ocean_2", "portugal", 2, False, False) is None
    assert "Ocean Zone 2" in X.where_problem("ocean_3", "portugal", 2, False, False)
    assert "Ocean Zone 1" in X.where_problem("ocean_2", "portugal", 1, False, False)


# ── PAGEA-16: 9.2, one's own squadron or the one on loan ─────────────────────

HEX = {"kind": "control", "space": "ocean_1", "power": "portugal", "shape": "hex"}


def _two(first_lent):
    two = [LENT("lisbon", "north_africa", "portugal"), SHIP("lisbon", "portugal")]
    gv = _gv(*(two if first_lent else two[::-1]))
    gv["tm_markers"].append(dict(HEX, power=E.sp.EXPLORER["portugal"]))
    return gv


@pytest.mark.parametrize("first_lent", [True, False])
def test_pagea16_the_player_says_which_escort_goes(first_lent):
    gv = _two(first_lent)
    opts = {o["value"]: o["label"] for o in A.send_escort_choices(gv, 1, "portugal")}
    assert set(opts) == {"lisbon|portugal|ocean_1|own", "lisbon|portugal|ocean_1|north_africa.ns"}
    assert "lent by" in opts["lisbon|portugal|ocean_1|north_africa.ns"]
    m = next(m for m in gv["tm_markers"] if m.get("ctype") == "north_africa.ns")
    assert SP.of_kind(m, "north_africa.ns") and not SP.of_kind(m, "own") and SP.of_kind(m, None)


@pytest.mark.parametrize("which,gone", [("own", "portugal.ns"), ("north_africa.ns", "north_africa.ns")])
def test_pagea16_in_the_spring_too(which, gone):
    class Port(PFake):
        game_type, current_turn = "tm", 1
        game_variables = property(lambda self: self._gv)
        has_player = lambda self, f: f == "portugal"

        def log(self, *a, **kw):
            self.journal.append((a[2], a[3]))
    port = Port(_two(True))
    port._gv["tm_spring"] = {"turn": 1, "stage": "naval", "idx": 0, "order": ["portugal"], "done": {}}
    rows = SP._naval_rows(port, "portugal")
    assert {r["id"] for r in rows["out"] if r["id"].startswith("lisbon")} == {"lisbon|own", "lisbon|north_africa.ns"}
    with pytest.raises(ValueError):
        SP.check_naval(port, "portugal", "lisbon|genoa.ns", "ocean_1")
    SP.naval_move(port, "portugal", f"lisbon|{which}", "ocean_1")
    assert [m["ctype"] for m in port._gv["tm_markers"] if m["kind"] == "unit" and m.get("space") == "ocean_1"] == [gone]


def test_pagea16_through_the_routes(table):
    t = table([LENT("lisbon", "north_africa", "portugal"), SHIP("lisbon", "portugal"), dict(HEX, power=E.sp.EXPLORER["portugal"])],
              clear=("lisbon",))
    tm_headlines_over(t.db, t.gid)
    from tests.test_tm_play_a import _impulse
    _impulse(t.db, t.gid, "portugal", 2)
    r = t.call("portugal", "POST", "/tm/actions", {"action": "send_escort", "choice": "lisbon|portugal|ocean_1|own"})
    assert r.status_code == 200, r.text
    assert t.ships("ocean_1", "portugal") == 1 and t.ships("lisbon", "north_africa") == 1


# ── SIM-1: 18.1, 9.4, Cardinal Cisneros Regent forced in the Winter ──────────

def test_sim1_forced_in_the_winter_the_war_begins_as_when_played(table):
    t = table([SHIP("alboran", "spain"), SHIP("alboran", "north_africa")], turn=6, rulers={"spain": "ferdinand_ii"})
    gv = copy.deepcopy(t.gv)
    DIP._set_relation(gv, "spain", "north_africa", "allied")
    t.put(gv)
    # Ferdinand's red side on the map: as the ruler changes his counter is turned, a write of its own
    assert de.tm_ferdinand_sync(t.db, t.game) == "ferdinand_aragon" or t.at("ferdinand_aragon")
    iid = card(t, "TM-037", "Cardinal Cisneros Regent")
    de._tm_process_forced_cards(t.db, t.game, 6, None, "t")
    t.db.commit()
    assert t.db.get(cm.CastleGameCardInstance, iid).state == "removed" and t.gv["cisneros_regent"]
    assert DIP.relation(t.gv, "spain", "north_africa") == "war"
    assert any(d.get("war") for d in logs(t, "tm_event") if d.get("nid") == "TM-037")
    assert [x[:2] for x in t.gv[N.SEA_WARS]] == [["spain", "north_africa"]]         # their fleets in Alboran fight at once (9.4)


# ── FIXCP-6: 18.6, a power that had no place when the Winter was decided ─────

def test_fixcp6_a_plan_that_forgets_a_power_is_not_carried_out(table):
    unrest = {"kind": "status", "type": "unrest", "space": "barcelona"}
    t = table([unrest], turn=1, **winter())
    assert "catalonia" not in de.tm_replacement_options(t.game)["france"]
    plan(t, "france", what="winter", picks=_all(t, "france"))
    t.put({"tm_markers": [m for m in t.gv["tm_markers"] if m != unrest]})
    _winter_done(t)
    tm_plans.run(t.db, t.game)
    t.db.commit()
    assert "france" in de.tm_replacements_pending(t.game)
    assert "Catalonia" in mine(t, "france")["winter"]["dropped"]


# ── PAGEB-A1: 6.3, the resources of each hand stay unnamed ───────────────────

def test_pageb_a1_the_hands_snapshot_is_the_moderators_only():
    gv = {"tm_resources": {"turn": 5, "pre": {"portugal": [67]}, "done": {}}}
    for viewer in ((), ("spain",), ("portugal",)):
        assert schemas._scrub_tm_ids(gv, viewer)["tm_resources"] == {"turn": 5, "done": {}}
    assert gv["tm_resources"]["pre"] and schemas._scrub_tm_ids(gv, ("moderator",)) is gv


# ── FLOW-A6: 22.1, the surrender resolved by hand is over ────────────────────

def test_flow_a6_by_hand_it_is_not_asked_again():
    gv = _evgv()
    gv.update(nasrids_surrender=True, tm_nasrid_evacuation={"turn": 1, "morisco_keys": [], "form": True})
    port = FakeHands(gv)
    assert EV.surrender_due(port)["nid"] == EV.SURRENDER
    EV.skip(port, "muslim", moderator=True)
    assert not EV.pending(port.gv()) and EV.surrender_due(port) is None and "tm_nasrid_evacuation" not in port.gv()


def test_flow_a6_nor_when_the_moderator_clears_the_queue(table):
    t = table()
    t.put({"nasrids_surrender": True, "tm_nasrid_evacuation": {"turn": 1, "morisco_keys": [], "form": True},
           "tm_event": {"nid": "TM-128", "name": "x", "player": "france", "asks": "france", "turn": 1, "headline": False, "data": {},
                        "form": {"title": "x", "fields": []}},
           "tm_event_queue": [{"nid": EV.SURRENDER, "name": EV.SURRENDER_TITLE, "player": "muslim", "headline": False}]})
    r = t.call("moderator", "POST", "/mod/clear-pending", {"key": "tm_event_queue"})
    assert r.status_code == 200, r.text
    assert "tm_nasrid_evacuation" not in t.gv and not t.gv.get("tm_event_queue")


# ── FLOW-A7: the starting resource, dealt once ───────────────────────────────

def test_flow_a7_a_spent_starting_resource_is_not_dealt_again(table):
    t = table()
    asks = lambda: [a for a in t.call("moderator", "POST", "/admin/repair-setup", apply="false").json()["actions"] if "starting resource" in a]
    t.db.query(cm.CastleGameCardInstance).filter(cm.CastleGameCardInstance.game_id == t.gid,
                                                 cm.CastleGameCardInstance.deck_type.in_(("naval", "caravan")),
                                                 cm.CastleGameCardInstance.state == "in_hand").update({"state": "discarded"}, synchronize_session=False)
    if not t.db.query(cm.CastleActionLog).filter_by(game_id=t.gid, action_type="initial_resource_dealt").count():
        t.db.query(cm.CastleActionLog).filter_by(game_id=t.gid, action_type="initial_resource_unavailable").delete()
        t.db.commit()
        assert asks()                                                     # never dealt: it is missing
        de._log(t.db, t.gid, 1, None, "t", "initial_resource_dealt", {"faction": "spain"})
    t.db.commit()
    assert not asks()


# ── PAGEB-2: 18.7, "a settlement can hold a maximum of one Nao" ──────────────

def test_pageb2_the_page_offers_each_nao_another_settlement(tmp_path):
    if not shutil.which("node"):
        pytest.skip("node is not here")
    js = (pathlib.Path(__file__).resolve().parents[2] / "frontend/castle/static/js/castle-app.js").read_text(encoding="utf-8")
    fn = js[js.index("function _tmFleetForm"):js.index("function _tmFleetPlan")]
    nao = lambda i, *sets: {"id": f"nao{i}", "name": f"Nao {i}", "zone_name": "Ocean Zone 1", "settlements": [{"id": s, "name": s} for s in sets]}
    f = {"naos": [nao(1, "a", "b"), nao(2, "a", "b"), nao(3, "a", "b"), nao(4)]}
    (tmp_path / "t.mjs").write_text(f"""const esc = x => String(x);
{fn}
console.log(JSON.stringify(_tmFleetForm({json.dumps(f)}, 0).split('<select').slice(1).map(s => (s.match(/value="([^"]*)" selected/) || [])[1] || null)));""",
                                    encoding="utf-8")
    out = json.loads(subprocess.run(["node", str(tmp_path / "t.mjs")], capture_output=True, check=True, timeout=60).stdout)
    assert out == ["settlement:a", "settlement:b", "built", None]            # None: nothing free there, the box is first


# ── PAGEA-7: 18, a question of the Winter shows at the step it comes from ────

@pytest.mark.parametrize("await_events,done,step", [(True, [], "Mandatory events due this turn"), (False, ["home", "fleet", "naval"], "Reveal what arrived"),
                                                    (False, ["home", "fleet"], "Naos and naval squadrons"), (False, [], "Land units back home")])
def test_pagea7_the_winter_panel_puts_the_question_where_it_comes_from(tmp_path, await_events, done, step):
    if not shutil.which("node"):
        pytest.skip("node is not here")
    js = (pathlib.Path(__file__).resolve().parents[2] / "frontend/castle/static/js/castle-app.js").read_text(encoding="utf-8")
    part = lambda a, b: js[js.index(a):js.index(b, js.index(a))]
    four = ("muslim", "portugal", "spain", "france")
    items = [{"key": f"{k}:{f}", "kind": k, "player": f, "actor": f, "label": k, "done": {"confirmed": True} if k in done else None}
             for k in ("home", "fleet", "naval") for f in four]
    gv = {"forced_events_applied_turn": 4, "tm_event": {"nid": "12.5/place", "name": "Where they go", "player": "muslim", "asks": "muslim"},
          "tm_resources": {"turn": 4, **({"await_events": True} if await_events else {})}}
    game = {"id": 1, "current_turn": 4, "players": [{"faction": f} for f in four], "game_variables": gv}
    (tmp_path / "t.mjs").write_text(f"""const esc = x => String(x), isObserver = false, activeFaction = 'muslim', currentGameId = 1, currentUser = {{ id: 9 }};
const _tmHasPendingForcedEvents = () => false, tmNasridOptional = () => false, _tmRenderReplacements = () => {{}}, _tmFacName = x => x;
const _tmResSummary = () => 'done', _tmFleetForm = () => '', _tmHomeForm = () => '', _tmHomeLosses = () => {{}}, TM_FAC = {{}};
const CastleAPI = {{ tmResources: async () => ({{ items: {json.dumps(items)}, names: {{}} }}), tmReplacements: async () => ({{ done: true, options: {{}} }}) }};
{part("function _tmResKit", "function _tmWinterErr")}
{part("const _tmwOpen", "async function _tmRenderWinter")}
{part("async function _tmRenderWinter", chr(10) + "}" + chr(10))}
}}
const box = {{ innerHTML: '', querySelectorAll: () => [], querySelector: () => null, addEventListener() {{}} }};
await _tmRenderWinter(box, {json.dumps(game)});
console.log(JSON.stringify(box.innerHTML));""", encoding="utf-8")
    run = subprocess.run(["node", str(tmp_path / "t.mjs")], capture_output=True, timeout=60)
    assert run.returncode == 0, run.stderr.decode()
    now = json.loads(run.stdout).split('<section class="tmw-now')[1].split("</section>")[0]
    assert step in now and "waits for an answer" in now and ("militia dice" in now) is await_events

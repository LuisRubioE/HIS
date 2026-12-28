"""TM: the fourth audit (27 December 2026), its part on who may enter or return where: the Winter's return (18.5),
the Spring Deployment (10), the line of communication (12.1), displacement (12.5) and what the Peace of Alcaçovas
changes (20.4): one case or more for each."""
import copy
import json
import pathlib
import shutil
import subprocess
from types import SimpleNamespace as NS

import pytest

from app.castle import deck_engine as de
from app.castle import tm_vp
from app.castle.games.tm import actions as A
from app.castle.games.tm import alcacovas as ALC
from app.castle.games.tm import assault as AS
from app.castle.games.tm import deals as DL
from app.castle.games.tm import diplomacy as DIP
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import sieges as SG
from app.castle.games.tm import spring as SP
from app.castle.games.tm import weddings as WED
from app.castle.games.tm import winter as WN
from app.castle.games.tm import winter_home as WH
from tests.test_rules_tm_deals import Port as DealPort
from tests.test_rules_tm_events import _own
from tests.test_rules_tm_ocean_piracy import OFake
from tests.test_tm_audit3_d import UNIT, _gv

D = de._tm_board_def()
LD = lambda i, sid: {"kind": "leader", "id": i, "space": sid}
SIGNED = {"peace_alcacovas": True, "alcacovas_turn": 3}


def _n(gv, sid, power):
    return sum(int(m.get("v") or 1) for m in gv["tm_markers"] if m.get("kind") == "unit" and m.get("space") == sid
               and (D["catalog"].get(m.get("ctype")) or {}).get("power") == power)


def _where(gv, lid):
    return next(m["space"] for m in gv["tm_markers"] if m.get("kind") == "leader" and m.get("id") == lid)


def _stack(gv, ref, player, turn=3):
    return next(s for s in WH.options(gv, turn, player)["stacks"] if s["ref"] == ref)


def _winter(gv, player, plan=None, turn=3):
    port = OFake(copy.deepcopy(gv))
    port.turn = lambda: turn
    rep = WH.apply(port, player, plan or {})
    return port._gv, rep


def _game(gv, turn):
    return NS(game_variables=gv, current_turn=turn)


# ── 18.5: the return asks what movement asks ────────────────────────────────

def test_rbd1_a_french_leader_does_not_winter_in_catalonia():
    lid = "tremoille"
    gv = _gv(LD(lid, "milan"), UNIT("milan", "france.inf.4", 4))
    s = _stack(gv, "milan|france", "france")
    assert "barcelona" in s["nearest"]                                    # the units may (exception 4)
    out, rep = _winter(gv, "france")
    assert D["spaces"][_where(out, lid)]["home"] == "france"
    with pytest.raises(WH.Refused):
        _winter(gv, "france", {"units": {"milan|france": {"france|inf|R": {"barcelona": 4}}}, "leaders": {lid: "barcelona"}})
    # Anjou may, and once Catalonia has surrendered the rule is over
    anjou = _gv(LD("anjou", "milan"), UNIT("milan", "france.inf.4", 4))
    assert not next(x for x in WH.options(anjou, 3, "france")["leaders"] if x["id"] == "anjou").get("never")


def test_rbd2_castilians_do_not_return_to_italy_while_the_crowns_are_apart():
    gv = _gv(UNIT("etna", "castile.inf.1", 3), rulers={"spain": "ferdinand_ii"}, naples_dissolved=True)
    _own(gv, "naples", "aragon")
    s = _stack(gv, "etna|castile", "spain", 5)
    assert not [x for x in s["nearest"] + s["home"] if D["spaces"][x]["zone"] == "Italy"]
    together = dict(gv, rulers={})
    assert "naples" in _stack(together, "etna|castile", "spain", 5)["nearest"]


def test_rbd3_nobody_but_ferdinand_winters_in_gibraltar_before_zahara():
    gv = _gv(LD("el_zagal", "ceuta"), UNIT("ceuta", "north_africa.inf.1", 3))
    _own(gv, "gibraltar", "nasrid")
    assert "gibraltar" not in _stack(gv, "ceuta|north_africa", "muslim", 1)["nearest"]
    DIP._set_relation(gv, "spain", "nasrid", "war")
    assert "gibraltar" in _stack(gv, "ceuta|north_africa", "muslim", 1)["nearest"]


def test_rbd3_nor_is_displaced_there():
    gv = _gv(LD("ferdinand", "ceuta"), UNIT("ceuta", "aragon.inf.1", 1))
    _own(gv, "gibraltar", "castile")
    assert EV.displaced_to(gv, 2, "ceuta", "aragon") != ["gibraltar"]
    assert EV.displaced_to(gv, 2, "ceuta", "aragon", leader="ferdinand") == ["gibraltar"]
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("id") != "ferdinand"]
    ALC._displace(gv, 2, "ceuta", "aragon", ALC._is("castile", "aragon", "spain"))
    assert not _n(gv, "gibraltar", "aragon") and not _n(gv, "ceuta", "aragon")


def test_rbd4_laquila_and_atella_take_a_formation_back_from_anywhere():
    gv = _gv(LD("charles_viii", "siena"), UNIT("siena", "france.inf.4", 8), naples_dissolved=True)
    _own(gv, "l_aquila", "france")
    go = lambda n: {"units": {"siena|france": {"france|inf|R": dict({"l_aquila": n}, **({"paris": 8 - n} if n < 8 else {}))}}}
    out, _r = _winter(gv, "france", dict(go(8), leaders={"charles_viii": "l_aquila"}), 5)
    assert _n(out, "l_aquila", "france") == 8 and _where(out, "charles_viii") == "l_aquila"
    with pytest.raises(WH.Refused):                                         # with no leader there, four
        _winter(gv, "france", dict(go(8), leaders={"charles_viii": "paris"}), 5)
    out, _r = _winter(gv, "france", dict(go(4), leaders={"charles_viii": "paris"}), 5)
    assert _n(out, "l_aquila", "france") == 4
    far = _gv(UNIT("milan", "france.inf.4", 4), naples_dissolved=True)
    _own(far, "l_aquila", "france")
    s = _stack(far, "milan|france", "france", 5)
    assert "l_aquila" in s["nearest"] and "l_aquila" not in s["needs_leader"]
    assert not any("l_aquila" in row for row in s["default"].values())      # offered, never proposed from afar
    assert "l_aquila" not in _stack(dict(far, naples_dissolved=False), "milan|france", "france", 5)["nearest"]
    spain = _gv(LD("gran_capitan", "garigliano"), UNIT("garigliano", "aragon.inf.4", 8), naples_dissolved=True)
    _own(spain, "atella", "aragon")
    out, rep = _winter(spain, "spain", {"units": {"garigliano|aragon": {"aragon|inf|R": {"atella": 8}}},
                                       "leaders": {"gran_capitan": "atella"}}, 4)
    assert _where(out, "gran_capitan") == "atella" and rep["attrition"][0]["n"] == 8      # all eight, across enemy land


def test_cord1_no_safe_path_through_the_other_power_after_alcacovas():
    gv = _gv(UNIT("jerez", "beltranejos.inf.1", 1))
    _own(gv, "jerez", "portugal")
    for sid in E.neighbours("jerez"):
        _own(gv, sid, "portugal")
    port = next(s for s in E.neighbours("jerez") if s != "gibraltar")
    assert WH.safe_path(gv, 4, "beltranejos", "jerez", port)
    assert not WH.safe_path(dict(gv, **SIGNED), 4, "beltranejos", "jerez", port)


# ── TM-107: Tui, a new key ──────────────────────────────────────────────────

def _tui(*extra, **gv):
    out = _gv(*extra, beltranejos_surrender=True, tui_key=True, **gv)
    _own(out, "tui", "beltranejos")
    _own(out, "sanabria", "beltranejos")
    return out


def test_rbd8_tui_is_fortified_while_the_beltranejos_hold_it():
    gv = _tui(UNIT("tui", "beltranejos.inf.1"), UNIT("sanabria", "castile.inf.1", 3))
    assert E.fortified(gv, "tui") and de.tm_space_type(gv, "tui") == "key"
    assert tm_vp.compute(gv, 5)["portugal"]["spaces"].count("tui") == 1
    out, rep = _winter(gv, "portugal", turn=5)                              # a home key: its garrison stays
    assert _n(out, "tui", "beltranejos") == 1 and not rep["moves"]
    here = _tui(UNIT("tui", "castile.inf.1", 3), wars=[("spain", "portugal")])
    assert "tui" not in {o["value"] for o in A.choices(here, 5, "spain", "control")}      # by siege and assault (12.2)
    assert SG.besiegeable(here, 5, "tui", ["castile"])
    taken = _tui()
    _own(taken, "tui", "castile")
    assert not E.fortified(taken, "tui") and de.tm_space_type(taken, "tui") == "simple"
    assert "tui" not in tm_vp.compute(taken, 5)["portugal"]["spaces"]


def test_rbd8_the_page_reads_tui_as_the_server():
    if not shutil.which("node"):
        pytest.skip("node is not here")
    js = (pathlib.Path(__file__).resolve().parents[2] / "frontend/castle/static/js/tm-map.js").read_text(encoding="utf-8")
    line = lambda a: js[js.index(a):js.index("\n", js.index(a))]
    code = js[js.index("function typeNow("):js.index("function powerName(")] + line("const tuiKey =")
    for key, who in ((True, "beltranejos"), (True, "castile"), (False, "beltranejos")):
        gv = _gv(tui_key=key)
        _own(gv, "tui", who)
        run = f"""const S = {{ game: {{ game_variables: {{ tui_key: {json.dumps(key)} }} }} }}, controllerOf = () => {json.dumps(who)};
{code}
console.log(typeNow({{ id: 'tui', type: 'simple' }}));"""
        out = subprocess.run(["node", "-e", run], capture_output=True, check=True, timeout=60, text=True).stdout.strip()
        assert out == de.tm_space_type(gv, "tui"), (key, who)


def test_exam1_the_beltranejos_resistance_displaces_once():
    gv = _gv(UNIT("tui", "castile.inf.1", 2), beltranejos_surrender=True)
    _own(gv, "tui", "castile")
    _own(gv, "sanabria", "castile")
    port = OFake(gv)
    EV.on_play(port, "TM-107", "TM-107", "portugal")
    rep = port.logged("tm_event")[0]
    assert rep["displaced"] and not any("Sanabria" in x for x in rep["displaced"])
    assert _n(port._gv, "tui", "beltranejos") == _n(port._gv, "sanabria", "beltranejos") == 1


# ── Spring, and the units of two powers ─────────────────────────────────────

def test_corb6_the_units_of_the_other_power_keep_out_of_their_enemys_space():
    gv = _gv(LD("muley_hacen", "malaga"), UNIT("malaga", "nasrid.inf.1", 2), UNIT("malaga", "north_africa.inf.1", 3),
             UNIT("ceuta", "portugal.inf.1"), {"kind": "unit", "space": "malaga", "ctype": "nasrid.ns", "v": 1, "face": "S"},
             wars=[("portugal", "north_africa")])
    DIP._set_relation(gv, "portugal", "nasrid", "allied")
    _own(gv, "ceuta", "portugal")
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") == "unit" and ".ns" in m["ctype"] and m["space"] != "malaga")]
    go = lambda *q: SP.destinations(_game(gv, 2), "nasrid", "malaga", 5, units=set(q), leaders=["muley_hacen"])
    assert "ceuta" in go("nasrid")
    assert "ceuta" not in go("nasrid", "north_africa")
    DIP._set_relation(gv, "portugal", "north_africa", None)
    assert "ceuta" in go("nasrid", "north_africa")                         # not at war with them: 10 judges the first power's


def test_corb3_two_minors_of_one_ally_are_on_one_side():
    gv = _gv(allies={"florence": "france", "genoa": "france"})
    assert SG._same_side(gv, "florence", "genoa")
    apart = _gv(allies={"florence": "france"})
    assert not SG._same_side(apart, "florence", "genoa")
    gv = _gv(UNIT("milan", "florence.reg.2-1"), UNIT("pavia", "genoa.reg.2-1"), allies={"florence": "france", "genoa": "france"})
    _own(gv, "pavia", "france")
    assert "pavia" in SG._suits_all(gv, 4, "milan", ["florence"])


# ── 9.2, 9.4, 20.4: whose friend ────────────────────────────────────────────

def test_corb2_a_minor_of_portugals_is_no_friend_of_the_beltranejos_after_the_peace():
    gv = _gv(allies={"navarre": "portugal"})
    assert E.friendly(gv, "navarre", "beltranejos")
    signed = dict(gv, **SIGNED)
    assert not E.friendly(signed, "navarre", "beltranejos") and not E.friendly(signed, "beltranejos", "navarre")
    moors = _gv(allies={"genoa": "spain"}, nasrids_surrender=True)
    DIP._set_relation(moors, "spain", "north_africa", "allied")
    assert E.enemy(moors, "genoa", "morisco") and not E.friendly(moors, "genoa", "morisco")


def test_corb1_the_beltranejos_cut_the_mesta_line_after_the_peace():
    gv = _gv(*[UNIT("sanabria", "beltranejos.inf.1", 2)], **SIGNED)
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("kind") != "mesta"] + [{"kind": "mesta", "space": "avila"}]
    for s, sp in D["spaces"].items():
        if "castile" in (sp.get("home"), sp.get("home2")):
            _own(gv, s, "castile")
    DIP._set_relation(gv, "portugal", "spain", None)
    ports = lambda g: de._tm_mesta_ports(de._TmBoard(_game(g, 4), 4))["ports"]
    empty = dict(gv, tm_markers=[m for m in gv["tm_markers"] if not str(m.get("ctype")).startswith("beltranejos")])
    war = copy.deepcopy(gv)
    DIP._set_relation(war, "portugal", "spain", "war")
    assert ports(gv) == ports(war) and len(ports(gv)) < len(ports(empty))


def test_corb7_the_moriscos_line_does_not_run_through_spain():
    gv = _gv(UNIT("albox", "morisco.reg.1", 2), nasrids_surrender=True)
    for s, sp in D["spaces"].items():
        if "nasrid" in (sp.get("home"), sp.get("home2")):
            _own(gv, s, "castile")
    DIP._set_relation(gv, "spain", "north_africa", "allied")
    asked = []
    real = AS.has_loc
    assert not real(gv, 5, ["morisco"], "albox")
    try:
        AS.has_loc = lambda g, t, powers, s: asked.append(list(powers)) or real(g, t, powers, s)
        assert A.control_powers(gv, 5, "muslim", "albox") == []
    finally:
        AS.has_loc = real
    assert all("nasrid" not in x for x in asked)


def test_corb4_no_fight_in_gibraltar_between_allies():
    gv = _gv(UNIT("gibraltar", "nasrid.inf.1"))
    _own(gv, "gibraltar", "nasrid")
    assert E.enemy(gv, "castile", "nasrid", "gibraltar") and SG.besiegeable(gv, 2, "gibraltar", ["castile"])
    DIP._set_relation(gv, "spain", "nasrid", "allied")
    assert not E.enemy(gv, "castile", "nasrid", "gibraltar") and not SG.besiegeable(gv, 2, "gibraltar", ["castile"])
    assert not E.defenders_in(gv, "gibraltar", ["castile"])


def test_rbb5_the_line_starts_only_in_ones_own_canary_port():
    gv = _gv(UNIT("real_de_las_palmas", "france.inf.1", 2))
    ports = [s for s, sp in D["spaces"].items() if sp.get("zone") == "Canarias" and sp.get("ports") and s != "real_de_las_palmas"]
    target = "real_de_las_palmas"
    for s in ports:
        _own(gv, s, "castile")
    DIP._set_relation(gv, "spain", "france", "allied")
    ship = [{"kind": "unit", "space": z, "ctype": "castile.ns", "v": 1, "face": "S"} for z in {p for s in ports for p in D["spaces"][s]["ports"]}]
    gv["tm_markers"] += ship
    assert AS.has_loc(gv, 4, ["castile"], target)
    assert not AS.has_loc(gv, 4, ["france"], target)
    _own(gv, ports[0], "france")
    assert AS.has_loc(gv, 4, ["france"], target)


# ── 12.5: what one peace gives back is nobody's refuge ──────────────────────

def _coimbra():
    gv = _gv(UNIT("coimbra", "castile.inf.1", 3))
    _own(gv, "coimbra", "castile")
    _own(gv, "lisbon", "castile")
    return gv


def test_exam1_alcacovas_displaces_once():
    gv, rep = ALC.sign(_coimbra(), 3)
    assert not any("Lisbon" in x for x in rep["displaced"])
    alone = _gv(UNIT("coimbra", "castile.inf.1", 3))
    _own(alone, "coimbra", "castile")
    one, _r = ALC.sign(alone, 3)
    opts = lambda g: [(a["from"], a["options"]) for a in g["tm_placements"]] if "tm_placements" in g else \
        [(a["from"], a["options"]) for a in g[__import__("app.castle.games.tm.placement", fromlist=["ASKS"]).ASKS]]
    assert opts(gv) == opts(one) and {x for x, _o in opts(gv)} == {"coimbra"}


def test_exam1_the_treaty_of_barcelona_too():
    gv = _gv(UNIT("jaca", "france.inf.1", 2))
    _own(gv, "jaca", "france")
    _own(gv, "zaragoza", "france")
    rep = {}
    EV.barcelona_apply(gv, 3, rep)
    assert {"Jaca", "Zaragoza"} <= set(rep["returned"]["france"])
    assert rep["displaced"] and not any("Zaragoza" in x for x in rep["displaced"])


def test_exam1_a_deal_whatever_the_order_of_its_terms():
    out = []
    for ids in (("coimbra", "lisbon"), ("lisbon", "coimbra")):
        gv = _coimbra()
        DIP._set_relation(gv, "portugal", "spain", None)
        port = DealPort(gv)
        port.turn = lambda: 4
        rep = DL.apply(port, "spain", "portugal", [{"kind": "space", "id": x, "from": "spain", "to": "portugal"} for x in ids])
        out.append(sorted(n for n in rep["notes"] if "displaced" in n))
    assert out[0] == out[1] and out[0] and not any("Lisbon" in n for n in out[0])


# ── 19.1, 8.1, TM-097 ───────────────────────────────────────────────────────

def test_exam2_the_peace_on_turn_2_marries_them_at_once():
    gv, rep = ALC.sign(_gv(), 2)
    assert rep["wedding"] is True
    assert [x["type"] for x in gv["tm_vp"]["store"]["spain"]].count("vp_wedding") == 1
    w = WED.wed_state(gv)
    assert WED.marriage_on(w, "isabella", 2) == "afonso" and WED.problem(gv, "alcacovas", None, 2)
    assert WED.problem(_gv(), "wedding", "isabella", 2)                      # without it, on Turn 3


def test_exam2_a_peace_signed_before_marries_them_in_the_next_marriage_phase(monkeypatch):
    gv = _gv(tm_weddings={}, **dict(SIGNED, alcacovas_turn=2))
    game = NS(id=1, game_type_code="tm", game_variables=gv, current_turn=3)
    logged = []
    monkeypatch.setattr(de, "rng_for", lambda db, g: NS(dice=lambda n, why=None: [6] * n))
    monkeypatch.setattr("app.castle.undo_steps.live_lines", lambda *a, **k: [])
    monkeypatch.setattr(de, "_log", lambda db, gid, t, u, n, kind, data, **k: logged.append(data))
    monkeypatch.setattr(de, "_tm_save_gv", lambda db, g, v: setattr(g, "game_variables", v))
    de._tm_marriage_phase(None, game, 3, None, "CASTLE")
    assert WED.wed_state(game.game_variables)["married"] == {"isabella": "afonso"}
    assert [x["action"] for x in logged][0] == "alcacovas"


def test_faqb3_war_preparations_reaches_an_allys_key():
    gv = _gv()
    keys = lambda: dict(SP._regular_keys(_game(gv, 3), "spain"))
    assert "lisbon" not in keys()
    DIP._set_relation(gv, "portugal", "spain", "allied")
    assert keys()["lisbon"] == "castile" and keys()["zaragoza"] == "aragon"


def test_rbc4_a_naval_leader_comes_back_from_quarantine_to_a_port():
    gv = _gv({"kind": "unit", "space": "melilla", "ctype": "north_africa.ns", "v": 1, "face": "S"})
    for lid in ("kemal_reis", "casanove", "bernat"):
        power, ms, asks = D["leaders"][lid]["power"], copy.deepcopy(gv["tm_markers"]), []
        ms = [m for m in ms if m.get("id") != lid]
        b = de._TmBoard(_game(dict(gv, tm_markers=ms), 5), 5)
        WN.quarantine_returns(ms, [{"id": lid, "back": 5, "power": power}], 5, b, asks)
        assert D["spaces"][next(m["space"] for m in ms if m.get("id") == lid)].get("ports"), lid
        assert all(D["spaces"][s].get("ports") for a in asks for s in a[3])
    # an army leader, as before, in the best home space
    ms = [m for m in gv["tm_markers"] if m.get("id") != "isabella"]
    WN.quarantine_returns(ms, [{"id": "isabella", "back": 3, "power": "castile"}], 3, de._TmBoard(_game(gv, 3), 3))
    assert D["spaces"][next(m["space"] for m in ms if m.get("id") == "isabella")]["type"] == "key"

"""TM: the audit findings on victory points and surrenders (the printed rulebook, 12.4,
20.2, 20.4, 21.4, 22.1 to 22.3), one test or more for each."""
import copy
from types import SimpleNamespace

import pytest

from app.castle import deck_engine as de
from app.castle import models as cm
from app.castle import tm_vp
from app.castle.games.tm import alcacovas as ALC
from app.castle.games.tm import diplomacy as DIP
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import impulses as I
from tests.test_rules_tm_events import FakeCols, _gv as _event_gv, _play

D = de._tm_board_def()


def _ms(**ctrl):
    ms = copy.deepcopy(D["initial"])
    for sid, power in ctrl.items():
        de._tm_set_control(ms, D, sid, power)
    return ms


def _mark(ms, sid, typ="unrest"):
    ms.append({"kind": "status", "type": typ, "space": sid})


def _cond(gv, turn=4):
    return {p: {x["type"] for x in v["cond_list"]} for p, v in tm_vp.compute(gv, turn).items()}


def _game(new_game, db, turn=4, **gv):
    game = db.get(cm.CastleGame, new_game("tm")["id"])
    game.game_variables = dict(game.game_variables or {}, tm_board=True, **gv)
    game.current_turn = turn
    db.commit()
    return game


# ── VICTORY-1: a space in unrest counts for no objective (12.4) ──

def test_victory1_unrest_takes_away_the_conditional_vp_and_plague_does_not():
    base = {"granada": "nasrid", "metz": "france", "perpignan": "france", "ceret": "france",
            "galdar": "castile", "telde": "castile", "real_de_las_palmas": "castile"}
    marks = ("granada", "metz", "perpignan", "telde")
    want = {"muslim": "vp_granada", "france": "vp_metz_f", "spain": "vp_gran_canaria"}
    for typ in (None, "plague", "unrest"):
        ms = _ms(**base)
        for s in marks if typ else ():
            _mark(ms, s, typ)
        gv = {"tm_markers": ms}
        got, out = _cond(gv), tm_vp.compute(gv, 4)
        for p, t in want.items():
            assert (t in got[p]) == (typ != "unrest"), (typ, p)
        assert out["france"]["roussillon"] == int(typ != "unrest")


def test_victory1_a_morisco_uprising_is_unrest_for_all_but_the_nasrid():
    for power, player in (("nasrid", "muslim"), ("north_africa", "muslim")):
        ms = _ms(granada=power)
        ms.append({"kind": "piece", "type": "moriscos_up", "space": "granada"})
        assert ("vp_granada" in _cond({"tm_markers": ms})[player]) == (power == "nasrid")      # 20.1


def test_victory1_the_atlantic_coast_is_won_without_unrest_and_not_lost_by_it(new_game, db):
    ms = _ms(**{s: "portugal" for s in tm_vp.ATLANTIC})
    _mark(ms, "safi")
    game = _game(new_game, db, tm_markers=ms)
    tm_vp.refresh(db, game)
    assert not game.game_variables["tm_vp_once"].get("atlantic")
    game.game_variables = dict(game.game_variables, tm_markers=[m for m in ms if m.get("type") != "unrest"])
    tm_vp.refresh(db, game)
    assert game.game_variables["tm_vp_once"]["atlantic"]["turn"] == 4
    game.game_variables = dict(game.game_variables, tm_markers=ms)          # unrest afterwards: it is a VP already won
    tm_vp.refresh(db, game)
    assert "vp_atlantic_3" in {x["type"] for x in game.game_variables["tm_vp_cond"]["portugal"]}
    db.rollback()


def test_victory1_lord_of_italy_and_barcelona(new_game, db):
    five = ("naples", "rome", "ravenna", "milan", "genoa")
    for unrest in ((), ("milan", "barcelona")):
        ms = _ms(**dict({s: "france" for s in five}, barcelona="catalonia"))
        for s in unrest:
            _mark(ms, s)
        game = _game(new_game, db, turn=2, tm_markers=ms)
        de._tm_victory_phase(db, game, 2, None, "t")
        gv = game.game_variables
        assert ("2" in (gv.get("tm_italy_vp") or {})) == (not unrest)
        assert bool(gv.get("tm_barcelona_vp_turns")) == (not unrest)
        db.rollback()


# ── VICTORY-2: the Nasrid surrender and an allied Genoa (21.4) ──

def test_victory2_an_allied_genoa_takes_its_home_spaces_back(new_game, db):
    ms = _ms(genoa="nasrid", bastia="nasrid", granada="castile", malaga="castile", almeria="castile")
    game = _game(new_game, db, tm_markers=ms, tm_minors={"genoa": {"control": "nasrid"}})
    de._tm_nasrid_surrender(db, game, 4, 4, None, "t", "keys")
    b = de._TmBoard(game, 4)
    assert (b.controller("genoa"), b.controller("bastia")) == ("genoa", "genoa")
    assert game.game_variables["tm_minors"]["genoa"]["control"] is None
    db.rollback()


# ── VICTORY-5: Algiers in the Muslim's automatic victory (20.2, 22.2) ──

@pytest.mark.parametrize("algiers,regency,wins", [("castile", True, False), ("north_africa", True, True), (None, False, True)])
def test_victory5_algiers_is_required_after_the_regency(algiers, regency, wins):
    homes = [k for k in de._TM_MAIN_HOME_KEYS["muslim"] if k != "algiers"]
    ctrl = {k: "north_africa" for k in homes}
    others = [s for s, sp in D["spaces"].items() if sp.get("type") == "key" and s not in de._TM_MAIN_HOME_KEYS["muslim"]]
    ctrl.update({s: "north_africa" for s in others[:de._TM_SQUARE_BOXES["muslim"]]})
    if algiers:
        ctrl["algiers"] = algiers
    game = SimpleNamespace(game_variables={"tm_board": True, "tm_markers": _ms(**ctrl), "algiers_regency": regency}, current_turn=5)
    assert ("muslim" in de.tm_autowin_players(game)) == wins


# ── VICTORY-6, PIRACY-18: each voyage has its own marker (16.7) ──

@pytest.mark.parametrize("nid,who,here,there,typ", [("TM-121", "spain", "ocean_7", "ocean_5", "vp_voyages_s"),
                                                    ("TM-126", "portugal", "ocean_5", "ocean_7", "vp_voyages_p")])
@pytest.mark.parametrize("first_in,left", [((), 0), (("here",), 0), (("there",), 1), (("here", "there"), 1)])
def test_victory6_the_event_flips_only_the_marker_of_its_voyage(nid, who, here, there, typ, first_in, left):
    v = EV.VOYAGE[nid]
    assert v["zone"] == here and v["vp"] == typ
    gv = _event_gv()
    gv["tm_markers"].append({"kind": "nao", "id": "nao_s01" if who == "spain" else "nao_p01", "space": "built_naos"})
    col = next(i for i, t in D["settlements"].items() if f"ocean_{t.get('ocean')}" == here)
    gv["colonies"] = {col: {"owner": "none", "ocean": here, "resource_id": None}}
    gv["tm_vp"]["store"][who] = [{"type": "vp_voyages_1", "label": z, "vp": 1} for z in first_in]
    gv["tm_founded"] = {"voyage": {{"here": here, "there": there}[z]: who for z in first_in}}
    port = FakeCols(gv, dice=[5, 5])
    _play(port, nid, "france")
    p = EV.pending(port._gv)
    if p:
        ans = {f["key"]: (f["options"][0]["value"] if f.get("options") else None) for f in p["form"]["fields"]}
        EV.answer(port, EV.asks(p), ans)
    types = [x["type"] for x in port._gv["tm_vp"]["store"][who]]
    assert types.count(typ) == 1 and types.count("vp_voyages_1") == left


# ── VICTORY-8: Plague does not cancel the special VP of Otranto (22.3) ──

def test_victory8_otranto_with_plague_still_gives_its_two_vp():
    n = {}
    for typ in (None, "plague", "unrest"):
        ms = _ms(otranto="nasrid")
        if typ:
            _mark(ms, "otranto", typ)
        n[typ] = tm_vp.compute({"tm_markers": ms, "otranto_seized": True}, 4)["muslim"]["base"]
    assert n[None] == n["plague"] == n["unrest"] + 2


# ── VICTORY-9, POWERS-A-14: the spaces given back (20.4, 20.7) ──

def test_victory9_a_built_fortress_counts_in_the_alcacovas_bonus():
    simple = next(s for s, sp in D["spaces"].items() if sp.get("home") == "portugal" and sp.get("type") == "simple")
    for fort in (False, True):
        gv = {"tm_board": True, "tm_markers": _ms(**{simple: "castile"})}
        if fort:
            _mark(gv["tm_markers"], simple, "fortress")
        _gv2, rep = ALC.sign(gv, 3)
        assert rep.get("bonus") == ({"to": "spain", "vp": 1} if fort else None)


def test_victory9_and_in_the_treaty_of_barcelona():
    simple = next(s for s, sp in D["spaces"].items() if "france" in (sp.get("home"), sp.get("home2")) and sp.get("type") == "simple")
    for fort in (False, True):
        gv = {"tm_board": True, "tm_markers": _ms(**{simple: "aragon"}), "tm_vp": {"store": {}}}
        if fort:
            _mark(gv["tm_markers"], simple, "fortress")
        rep = {}
        EV.barcelona_apply(gv, 3, rep)
        assert (rep.get("vp"), rep.get("vp_to")) == ((1, "spain") if fort else (None, None))


def test_powers_a14_a_third_power_leaves_the_space_given_back():
    ms = [m for m in _ms(laredo="portugal", faro="castile") if not (m.get("space") in ("laredo", "faro") and m.get("kind") == "unit")]
    unit = lambda s, p: {"kind": "unit", "space": s, "ctype": f"{p}.inf.1", "v": 1, "face": "R"}
    ms += [unit("laredo", "france"), unit("laredo", "portugal"), unit("laredo", "castile"), unit("faro", "france"), unit("faro", "portugal")]
    gv, rep = ALC.sign({"tm_board": True, "tm_markers": ms}, 3)
    here = lambda s: {q for q, f in E.land_at(gv, s).items() if f["units"]}
    assert here("laredo") == {"castile"} and here("faro") == {"portugal"}
    assert len([x for x in rep["displaced"] if "French" in x or "france" in x.lower()]) == 2


# ── VICTORY-10: Foreign Support for the Beltranejos Cause (20.4) ──

def _meeting(space="burgos", french=3, leader=None, portuguese=True):
    ms = [m for m in _ms() if not (m.get("space") == space and m.get("kind") in ("unit", "leader"))]
    ms = [m for m in ms if m.get("id") not in ("afonso_v", "joao_ii")]
    ms += [{"kind": "unit", "space": space, "ctype": "france.inf.1", "v": 1, "face": "R"} for _ in range(french)]
    ms += [{"kind": "unit", "space": space, "ctype": "portugal.inf.1", "v": 1, "face": "R"}]
    if portuguese:
        ms.append({"kind": "leader", "space": space, "id": "joao_ii"})
    if leader:
        ms = [m for m in ms if m.get("id") != leader] + [{"kind": "leader", "space": space, "id": leader}]
    return {"tm_markers": ms}


def test_victory10_who_meets_where():
    lead = next(i for i, l in D["leaders"].items() if l.get("power") == "france" and not l.get("naval"))
    assert ALC.support(_meeting()) == "burgos" and ALC.support(_meeting("vitoria")) == "vitoria"
    assert ALC.support(_meeting("toledo")) is None
    assert ALC.support(_meeting(french=2)) is None and ALC.support(_meeting(french=1, leader=lead)) == "burgos"
    assert ALC.support(_meeting(french=0, leader=lead)) is None             # a leader is no stack
    assert ALC.support(_meeting(portuguese=False)) is None
    assert ALC.support(dict(_meeting(), peace_alcacovas=True)) is None
    assert ALC.support(dict(_meeting(), alcacovas_turn=2)) is None          # "never after the Peace has occurred", broken too
    assert ALC.support(dict(_meeting(), tm_vp={"store": {"france": [{"type": "vp_beltr_f", "vp": 2}]}})) is None


@pytest.mark.parametrize("how", ["done", "next", "pass"])
def test_victory10_both_gain_two_vp_when_a_french_impulse_ends(new_game, db, how):
    from tests.conftest import tm_headlines_over
    game = _game(new_game, db, turn=1, tm_impulse=None, **_meeting())
    tm_headlines_over(db, game.id)
    ps = {p.faction: p for p in game.players}
    de.tm_impulse_note(db, game, ps["spain"], "ops", None, "t", cp=2)
    got = lambda: {p: [x["vp"] for x in ((game.game_variables.get("tm_vp") or {}).get("store") or {}).get(p) or []
                       if str(x.get("type")).startswith("vp_beltr_")] for p in ("portugal", "france")}
    if how != "pass":
        de.tm_impulse_note(db, game, ps["france"], "ops", None, "t", cp=2)
        assert got() == {"portugal": [], "france": []}                      # not before it ends
    if how == "done":
        de.tm_end_impulse(db, game, ps["france"], None, "t")
    elif how == "next":
        de.tm_impulse_note(db, game, ps["muslim"], "ops", None, "t", cp=2)
    else:
        de.tm_impulse_note(db, game, ps["france"], "pass", None, "t")
    assert got() == {"portugal": [2], "france": [2]}
    de.tm_impulse_note(db, game, ps["france"], "ops", None, "t", cp=2)
    de.tm_impulse_note(db, game, ps["muslim"], "ops", None, "t", cp=2)
    assert got() == {"portugal": [2], "france": [2]}                        # once
    assert db.query(cm.CastleActionLog).filter_by(game_id=game.id, action_type="tm_beltranejos_support").count() == 1
    db.rollback()


# ── VICTORY-11: the captives' last benefit rolls (7, 9.3) ──

def _captive_game(new_game, db, turn, dice, monkeypatch, **gv):
    ms = [m for m in _ms() if m.get("id") != "joao_ii"] + [{"kind": "leader", "space": "dungeon.spain", "id": "joao_ii"}]
    game = _game(new_game, db, turn=turn, tm_markers=ms, **gv)
    from app.castle.games.tm.diplomacy_db import DbPort
    monkeypatch.setattr(DbPort, "die", lambda self, why: dice.pop(0))
    card = cm.CastleCard(game_type_code="tm", card_natural_id="TM-NRV", name="+2 VP", deck_type="naval")
    db.add(card)
    db.flush()
    db.query(cm.CastleGameCardInstance).filter_by(game_id=game.id, deck_type="naval", state="in_deck").delete()
    db.add(cm.CastleGameCardInstance(game_id=game.id, card_id=card.id, deck_type="naval", state="in_deck", draw_order=0))
    db.flush()
    return game


def _resource_vp(game):
    return sum(x["vp"] for x in ((game.game_variables.get("tm_vp") or {}).get("store") or {}).get("spain") or []
               if "Resource" in str(x.get("label")))


def test_victory11_the_last_victory_phase_rolls_for_each_captive(new_game, db, monkeypatch):
    game = _captive_game(new_game, db, 7, [6, 6], monkeypatch)
    unrest = sum(1 for m in game.game_variables["tm_markers"] if m.get("type") == "unrest")
    de._tm_victory_phase(db, game, 7, None, "t")
    assert _resource_vp(game) == 2
    spain = next(p for p in game.players if p.faction == "spain")
    assert game.game_variables["tm_vp_record"]["7"]["spain"] == spain.current_vp       # counted for the winner
    assert sum(1 for m in game.game_variables["tm_markers"] if m.get("type") == "unrest") == unrest
    gv = dict(game.game_variables)
    gv.pop("tm_victory", None)
    game.game_variables = gv
    de._tm_victory_phase(db, game, 7, None, "t")                            # a victory taken back: no second roll
    assert _resource_vp(game) == 2
    db.rollback()


def test_victory11_not_before_the_last_turn_nor_when_agreed(new_game, db, monkeypatch):
    game = _captive_game(new_game, db, 5, [], monkeypatch)
    de._tm_victory_phase(db, game, 5, None, "t")
    assert _resource_vp(game) == 0 and "tm_last_benefits" not in game.game_variables
    db.rollback()
    from app.castle.games.tm import deals
    monkeypatch.setattr(deals, "no_roll", lambda gv, turn: ["joao_ii"])
    game = _captive_game(new_game, db, 7, [], monkeypatch)
    de._tm_victory_phase(db, game, 7, None, "t")
    assert _resource_vp(game) == 0
    db.rollback()


# ── VICTORY-13: the temporary surrender of the Beltranejos (22.1) ──

def test_victory13_without_home_keys_the_beltranejos_act_only_with_their_event():
    keys = [s for s, sp in D["spaces"].items() if sp.get("type") == "key" and "beltranejos" in (sp.get("home"), sp.get("home2"))]
    gv = {"tm_board": True, "tm_markers": _ms(**{k: "castile" for k in keys})}
    ask = lambda g, action="move_clear", pw="beltranejos": I.beltranejos_refusal(g, 1, "portugal", action, [pw])
    for a in ("move_clear", "assault", "regular"):
        assert "(22.1)" in ask(gv, a)
    assert ask(gv, pw="portugal") is None
    st, _w = I.note(None, 1, "portugal", "event", set(), card="Juana la Beltraneja, Queen", cp=4, home=["beltranejos"])
    assert ask(dict(gv, tm_impulse=st)) is None
    st, _w = I.note(None, 1, "portugal", "ops", set(), card="Juana la Beltraneja, Queen", cp=4, home=["beltranejos"])
    assert "(22.1)" in ask(dict(gv, tm_impulse=st))                         # as CP: no
    assert ask(dict(gv, tm_markers=_ms(**dict({k: "castile" for k in keys}, **{keys[0]: "portugal"})))) is None    # recaptured

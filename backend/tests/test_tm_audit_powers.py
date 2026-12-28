"""TM: the findings POWERS-* (and VICTORY-7, VICTORY-12) of the December 2026 audit:
royal weddings (19), the Nasrids and North Africa (20.1, 20.2), Portugal and the
Beltranejos (20.4), Castile and Aragon (20.5), France (20.7, 20.8), the foreign wars
(20.9) and the surrenders (22.1). One case for each correction, named by its ID."""
import copy

import pytest

from app.castle import deck_engine as de
from app.castle import models as cm
from app.castle.games.tm import assault as A
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import extensions as X
from app.castle.games.tm import foreign_war as FW
from app.castle.games.tm import impulses as I
from app.castle.games.tm import maximilian as MX
from app.castle.games.tm import movecheck as C
from app.castle.games.tm import ov_war as OV
from app.castle.games.tm import sieges as SG
from app.castle.games.tm import spring as SP
from app.castle.games.tm import treaties as TR
from app.castle.games.tm import weddings as W
from tests.test_rules_tm_engagement import D, _board, _walk
from tests.test_rules_tm_events import FakeHands, _field_of, _play
from tests.test_tm_play_a import _api, _game, _get, _imp, _impulse

IND = "independent.reg.2-1"
BRETON = {"kind": "unit", "space": "war_brittany", "ctype": IND, "v": 1}


def _gv(**where):
    gv = _board(**where)
    gv["tm_vp"] = {"store": {p: [] for p in EV.PLAYERS}, "flags": {}}
    return gv


def _own(gv, sid, power):
    de._tm_set_control(gv["tm_markers"], D, sid, power)
    return gv


def _at(gv, lid):
    return next((m.get("space") for m in gv["tm_markers"] if m.get("kind") == "leader" and m.get("id") == lid), None)


def _lead(lid, sid):
    return {"kind": "leader", "id": lid, "space": sid}


def _n(gv, sid, power):
    return sum(int(m.get("v") or 1) for m in gv["tm_markers"]
               if m.get("kind") == "unit" and m.get("space") == sid and E._power(m) == power)


def _pick(cls, n=1, *leaders):
    return [{"cls": cls, "n": n}] + [{"item": {"kind": "leader", "id": x}} for x in leaders]


def _dice(*xs):
    it = iter(xs)
    return lambda n: [next(it) for _ in range(n)]


def _hard(gv, frm, to, picks, turn=1):
    return " | ".join(C.check(gv, turn, frm, to, picks)["hard"])


# ── 19, the weddings ─────────────────────────────────────────────────────────

def test_powers_a_1_spain_enters_zahara_in_a_game_where_the_event_was_already_played():
    gv = _own(_own(_gv(castile=[("jerez", 1, None)]), "zahara", "nasrid"), "jerez", "castile")
    pick = _pick("castile|inf|R")
    assert "neither at war" in _hard(gv, "jerez", "zahara", pick)
    gv["muley_hacen_zahara"] = True                                 # the flag alone: no war counter on the display
    assert _hard(gv, "jerez", "zahara", pick) == ""


def test_powers_a_2_the_whole_death_table_as_printed():
    one = lambda *turns: dict(turns)
    assert W.DEATH == {
        "isabella": one((3, (1, 1)), (4, (1, 1)), (5, (1, 5)), (6, (1, 5))),
        "afonso": one((3, (1, 1)), (4, (1, 5)), (5, (1, 5)), (6, (1, 5))),
        "john": one((4, (1, 1)), (5, (1, 4)), (6, (1, 5))),
        "philip": one((4, (1, 1)), (5, (1, 1)), (6, (1, 4))),
        "arthur": one((5, (1, 4)), (6, (1, 5)))}                    # nothing for Arthur on Turn 4


def test_powers_a_3_on_turn_7_the_weddings_come_before_the_automatic_deaths():
    gv = {"tm_weddings": {"married": {"isabella": "afonso", "joanna": "philip"}, "dowry": {"catherine": 6}}}
    assert W.problem(gv, "wedding", "catherine", 7) is None
    gv, j = W.apply(gv, "wedding", "catherine", 7, _dice(3, 3))     # 6 + 5: Arthur is still alive
    assert j["married"] and j["suitor"] == "arthur"
    assert W.problem(gv, "isolated", None, 7) is None
    gv, _ = W.apply(gv, "isolated", None, 7, _dice())
    gv, j = W.apply(gv, "death", None, 7, _dice())                  # "Dies automatically": no dice
    assert {r["royal"] for r in j["rolls"]} == set(W.DEATH) and all(r["dies"] and r["die"] is None for r in j["rolls"])
    assert set(gv["tm_weddings"]["dead"]) == set(W.DEATH)


def test_powers_a_4_one_roll_a_turn_for_each_wedding(new_game, admin_api, db):
    gid = _game(new_game, admin_api, db, tm_weddings={"dowry": {"isabella": 1}, "rolled": {"isabella": 3}})
    game = _get(db, gid)
    game.current_turn = 3
    db.commit()
    say = lambda: admin_api("POST", f"/games/{gid}/tm/weddings", json={"action": "wedding", "bride": "isabella"}, ok=False)
    r = say()
    assert r.status_code == 400 and "postponed until the next" in r.text
    de._tm_marriage_phase(db, _get(db, gid), 3, None, "CASTLE")      # nor does the phase roll it again
    db.commit()
    assert not [x for x in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_wedding").order_by(cm.CastleActionLog.id)
                if x.action_data.get("action") == "wedding"]
    game = _get(db, gid)
    game.current_turn = 4                                            # the next turn, before its phase as today
    game.game_variables = dict(game.game_variables, tm_weddings={"dowry": {"isabella": 1}, "rolled": {"isabella": 3}})   # whoever the Death Table took
    db.commit()
    assert say().status_code == 200
    r = say()
    assert r.status_code == 400


def test_powers_a_4_an_old_game_without_the_mark_still_rolls():
    gv, _ = W.apply({"tm_weddings": {"dowry": {"joanna": 1}}}, "wedding", "joanna", 4, _dice(1, 1))
    assert gv["tm_weddings"]["rolled"] == {"joanna": 4}
    assert W.problem(gv, "wedding", "joanna", 4) and W.problem(gv, "wedding", "joanna", 5) is None


def test_powers_a_12_manuel_a_widower_may_marry_maria():
    w = W.wed_state({"tm_weddings": {"married": {"isabella": "manuel"}, "dead": ["afonso"]}})
    assert W.suitor_of(w, "maria", 6) is None                        # Isabella lives
    w = W.wed_state({"tm_weddings": {"married": {"isabella": "manuel"}, "dead": ["afonso", "isabella"]}})
    assert W.suitor_of(w, "maria", 6) == "manuel"


# ── 20.2, Algiers and North Africa ───────────────────────────────────────────

def test_powers_a_9_the_regency_empties_algiers_and_puts_barbarossa_there():
    gv = _gv(castile=[("algiers", 1, None)], portugal=[("algiers", 1, None)])
    gv["tm_markers"] += [_lead("kemal_reis", "alboran"), _lead("tremoille", "algiers"),
                         {"kind": "unit", "space": "algiers", "ctype": "spain.ns", "v": 1, "face": "S"}]
    port = FakeHands(gv)
    _play(port, "TM-033", "muslim")
    gv = port.gv()
    here = {E._power(m) for m in gv["tm_markers"] if m.get("space") == "algiers" and m.get("kind") in ("unit", "leader")}
    assert here == {"north_africa", "ottoman"}
    assert _at(gv, "barbarossa") == "algiers" and _at(gv, "kemal_reis") is None
    assert len(port.logged("tm_event")[0]["displaced"]) == 4


def test_powers_b_13_kemal_reis_fights_on_in_the_ottoman_venetian_war():
    port = FakeHands(_gv(), dice=[1] * 40)
    port._gv.pop("tm_window_cfg")                         # nobody asks to be asked for Admiralty after the rolls (TM-047)
    EV.on_play(port, "TM-129", "TM-129", "spain")
    EV.answer(port, "spain", {"go": ["no"]})
    _play(port, "TM-033", "muslim")
    gv = port.gv()
    assert _at(gv, "barbarossa") == "algiers" and _at(gv, "kemal_reis") == OV.BOX
    OV.fight(port, "muslim")
    assert len(port.logged("tm_ov_war_round")[-1]["muslim"]["dice"]) == 8      # 3 squadrons x2, Kemal, the active side
    gv = port.gv()
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m not in OV.ships(gv, "christian")]
    port.save_gv(gv)
    OV.finish(port, None)
    assert _at(port.gv(), "kemal_reis") is None and _at(port.gv(), "barbarossa") == "algiers"


def test_powers_b_12_the_victors_go_to_a_berber_port_or_otranto():
    gv = _gv()
    for s in ("algiers", "bejaia", "bone", "oran", "tangier", "agadir"):
        _own(gv, s, "north_africa")
    assert OV._muslim_ports(gv, 5) == ["bejaia", "bone", "oran"]
    gv["algiers_regency"] = True
    assert OV._muslim_ports(gv, 5) == ["algiers", "bejaia", "bone", "oran"]
    assert OV._muslim_ports(_own(gv, "otranto", "north_africa"), 5)[0] == "otranto"


# ── 22.1, the Nasrid surrender ───────────────────────────────────────────────

def _surrendering(**extra):
    gv = _gv(nasrid=[("almeria", 2, "nasrid.inf.1"), ("guadix", 1, "nasrid.inf.1")])
    gv.update(nasrids_surrender=True, tm_nasrid_evacuation={"turn": 5, "morisco_keys": ["almeria"], "form": True}, **extra)
    return gv


def test_powers_a_10_algiers_is_a_key_once_the_regency_is_played():
    keys = lambda gv: [o["value"] for o in _field_of(EV.surrender_due(_t5(gv)), "key")["options"]]
    assert "algiers" not in keys(_own(_surrendering(), "algiers", "north_africa"))
    assert "algiers" in keys(_own(_surrendering(algiers_regency=True), "algiers", "north_africa"))
    assert "fez" not in keys(_own(_surrendering(), "fez", "castile"))


def _t5(gv):
    port = FakeHands(gv)
    port.turn = lambda: 5
    return port


def test_powers_a_10_no_friendly_key_the_units_leave_and_the_uprising_still_comes():
    gv = _surrendering()
    for k in de._TM_NA_HOME_KEYS:
        _own(gv, k, "portugal")
    port = _t5(gv)
    p = EV.surrender_due(port)
    assert p["asks"] == "muslim" and _field_of(p, "reg")
    gv = port.gv()
    assert not any(E._power(m) == "nasrid" for m in gv["tm_markers"] if m.get("kind") == "unit")
    assert "tm_nasrid_evacuation" not in gv


def _evac_game(new_game, admin_api, db, *add, **extra):
    gid = _game(new_game, admin_api, db, *add, tm_nasrid_evacuation={"turn": 5, "morisco_keys": []},
                nasrids_surrender=True, **extra)
    game = _get(db, gid)
    game.current_turn = 6
    db.commit()
    return gid, game


def _na(sid, face="R"):
    return {"kind": "unit", "space": sid, "ctype": "nasrid.inf.1", "v": 1, "face": face}


def test_victory_7_the_old_notice_takes_one_friendly_key_and_no_militia(new_game, admin_api, db):
    gid, game = _evac_game(new_game, admin_api, db, _na("tlemcen"), _na("tlemcen", "M"), _na("fez"))
    gv = copy.deepcopy(game.game_variables)
    _own(gv, "tangier", "portugal")
    game.game_variables = gv
    with pytest.raises(ValueError, match="friendly"):
        de.tm_nasrid_evacuation_done(db, game, "tangier", None, "t")
    with pytest.raises(ValueError, match="friendly"):
        de.tm_nasrid_evacuation_done(db, game, "algiers", None, "t")
    assert de.tm_nasrid_evacuation_done(db, game, "tlemcen", None, "t")["kept"] == 1
    gv = game.game_variables
    assert _n(gv, "tlemcen", "nasrid") == 1 and _n(gv, "fez", "nasrid") == 0 and _at(gv, "boabdil") == "tlemcen"


def test_powers_a_10_the_old_notice_takes_algiers_after_the_regency(new_game, admin_api, db):
    gid, game = _evac_game(new_game, admin_api, db, _na("algiers"), algiers_regency=True)
    gv = copy.deepcopy(game.game_variables)
    game.game_variables = _own(gv, "algiers", "north_africa")
    assert de.tm_nasrid_evacuation_done(db, game, "algiers", None, "t")["kept"] == 1
    assert _at(game.game_variables, "boabdil") == "algiers"


def test_victory_12_the_uprising_comes_before_the_record_and_the_winner(new_game, admin_api, db):
    gid = _game(new_game, admin_api, db)
    game = _get(db, gid)
    gv = copy.deepcopy(game.game_variables)
    for k, pw in (("granada", "castile"), ("malaga", "castile"), ("almeria", "nasrid")):
        _own(gv, k, pw)
    gv.update(tm_nasrid_choice={"turn": 1, "compel": True}, tm_winter_started_turn=1)
    game.game_variables = gv
    for p in game.players:
        p.passed_current_turn = True
    db.commit()
    res = de.advance_turn_manually(db, game, None, "t")
    db.commit()
    game = _get(db, gid)
    assert res["halted"] and game.current_turn == 1 and "1" not in (game.game_variables.get("tm_vp_record") or {})
    assert not game.game_variables.get("nasrids_surrender") and EV.surrender_hold(game.game_variables)   # the uprising first (22.1)
    with pytest.raises(ValueError, match="22.1"):
        de.advance_turn_manually(db, game, None, "t")
    say = lambda a: admin_api("POST", f"/games/{gid}/tm/event", params={"faction": "muslim"}, json={"answers": a})
    say({"key": "fez", "units": []})
    p = EV.pending(_get(db, gid).game_variables)
    ups = {f["key"]: [o["value"] for o in f["options"]][:f["min"]] for f in p["form"]["fields"] if f["key"] == "up"}
    say(dict({"reg": ["almeria"]}, **ups))
    game = _get(db, gid)
    assert _n(game.game_variables, "almeria", "morisco") == 2 and game.game_variables["nasrids_surrender"]
    assert not de.advance_turn_manually(db, game, None, "t")["halted"]
    game = _get(db, gid) if db.commit() is None else None
    assert game.current_turn == 2 and "1" in game.game_variables["tm_vp_record"]
    rows = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_nasrid_surrender").count()
    assert rows == 1


# ── 20.4, 22.1, the Beltranejos ──────────────────────────────────────────────

def _bel_keys():
    return [s for s, x in D["spaces"].items() if x.get("type") == "key" and "beltranejos" in (x.get("home"), x.get("home2"))]


def test_powers_a_5_no_cp_for_the_beltranejos_in_a_temporary_surrender():
    gv = _gv()
    gv["tm_impulse"] = _imp("portugal")
    ask = lambda g, act="militia": I.beltranejos_refusal(g, 1, "portugal", act, ["beltranejos"])
    assert ask(gv) is None                                          # active: any card pays
    for k in _bel_keys():
        _own(gv, k, "castile")
    assert "temporary surrender" in ask(gv) and "temporary surrender" in ask(gv, "assault")
    assert I.beltranejos_refusal(gv, 1, "portugal", "militia", ["portugal"]) is None
    home = dict(gv, tm_impulse=_imp("portugal", kind="event", card="Juana la Beltraneja, Queen"))
    assert ask(home) is None                                        # their Home card as an event
    _own(gv, _bel_keys()[0], "portugal")
    assert ask(gv) is None                                          # active again: Portugal retook a key
    assert "Alcaçovas" in ask(dict(gv, peace_alcacovas=True))


def test_powers_a_13_the_beltranejos_repeat_one_assault_and_only_with_a_resource():
    gv = _gv(beltranejos=[("toro", 3, "beltranejos.inf.1")])
    _own(gv, "toro", "castile")
    gv.update(peace_alcacovas=True, tm_impulse=_imp("portugal", kind="event", card="Juana la Beltraneja, Queen"))
    gv = SG.record(gv, "toro", "portugal", ["beltranejos"], None, [], 1, 1)
    pk = E.picks_of(gv, "toro", ["beltranejos"])
    once = lambda g, sid="toro": {r["code"]: r["ok"] for r in A.requirements(g, 1, sid, "portugal", ["beltranejos"], pk, 1)}.get("once", True)
    did = lambda g, *s: dict(g, tm_beltranejos_assaults={"turn": 1, "impulse": 1, "spaces": list(s)})
    assert once(gv)
    assert not once(did(gv, "toro"))                                # no resource: 15.1 as everybody
    ext = copy.deepcopy(gv)
    ext["tm_impulse"]["log"][0]["extensions"] = [{"card": "R", "cp": 1}]
    assert once(did(ext, "toro")) and once(did(ext, "toro", "burgos"))
    assert not once(did(ext, "toro", "burgos", "burgos"))           # one space only
    assert not once(did(ext, "toro", "toro"))


def test_powers_a_13_the_assault_is_noted():
    gv = _gv(beltranejos=[("toro", 3, "beltranejos.inf.1")])
    _own(gv, "toro", "castile")
    gv.update(peace_alcacovas=True)
    gv = SG.record(gv, "toro", "portugal", ["beltranejos"], None, [], 1, 1)
    port = FakeHands(gv, dice=[1] * 20)
    A.start(port, "toro", E.picks_of(gv, "toro", ["beltranejos"]), "portugal")
    assert port.gv()["tm_beltranejos_assaults"]["spaces"] == ["toro"]


# ── 20.5, Castile and Aragon ─────────────────────────────────────────────────

def test_powers_b_5_the_split_crowns_march_together_only_in_italy_under_the_great_captain():
    gv = _gv()
    zone = lambda s: D["spaces"][s].get("zone")
    both = _pick("castile|inf|R") + _pick("aragon|inf|R", 1, "gran_capitan")
    here = next(s for s in E.neighbours("naples") if zone(s) == "Italy")
    es = next(s for s in D["spaces"] if zone(s) == "España" and any(zone(x) == "España" for x in E.neighbours(s)))
    to = next(x for x in E.neighbours(es) if zone(x) == "España")
    for s in (es, "naples"):
        gv["tm_markers"] += [{"kind": "unit", "space": s, "ctype": f"{p}.inf.1", "v": 1, "face": "R"} for p in ("castile", "aragon")]
    text = "Castile and Aragon form one formation only"
    at = lambda s: dict(gv, tm_markers=gv["tm_markers"] + [_lead("gran_capitan", s)])
    assert text not in _hard(at(es), es, to, both)                  # Isabella alive
    split = lambda s: dict(at(s), rulers={"spain": "ferdinand_ii"})
    assert text in _hard(split(es), es, to, both)
    assert text not in _hard(split("naples"), "naples", here, both)
    assert text not in _hard(dict(at(es), rulers={"spain": "cardinal_cisneros"}), es, to, both)


def test_powers_b_6_castilians_go_to_italy_only_with_the_crown_of_aragon():
    gv = _gv(castile=[("palermo", 1, None)], aragon=[("palermo", 1, "aragon.inf.1")])
    for s in ("palermo", "naples"):
        _own(gv, s, "aragon")
    gv["tm_markers"].append({"kind": "unit", "space": "tyrrhenian", "ctype": "spain.ns", "v": 1, "face": "S"})
    assert "Crown of Aragon" not in _hard(gv, "palermo", "naples", _pick("castile|inf|R"))
    gv["rulers"] = {"spain": "ferdinand_ii"}
    assert "Crown of Aragon" in _hard(gv, "palermo", "naples", _pick("castile|inf|R"))
    assert "Crown of Aragon" not in _hard(gv, "palermo", "naples", _pick("aragon|inf|R"))
    ask = lambda **k: SP.entry_problem(gv, "barcelona", "naples", {"castile"}, [], **k)
    assert ask() and ask(crown_of_aragon=True) is None


def test_powers_b_8_cisneros_empties_oran_and_bejaia_of_ships_in_a_war_already_on():
    from app.castle.games.tm import diplomacy as DIP
    gv = _gv(portugal=[("oran", 1, None)])
    gv["tm_markers"] += [{"kind": "unit", "space": "bejaia", "ctype": "north_africa.ns", "v": 1, "face": "C"},
                         {"kind": "unit", "space": "oran", "ctype": "portugal.ns", "v": 1, "face": "S"}]
    for s in ("oran", "bejaia", "bone"):
        _own(gv, s, "north_africa")
    gv["rulers"] = {"spain": "cardinal_cisneros"}
    DIP._set_relation(gv, "spain", "north_africa", "war")
    port = _t5(gv)
    _play(port, "TM-037", "spain")
    gv = port.gv()
    for s in ("oran", "bejaia"):
        assert {E._power(m) for m in gv["tm_markers"] if m.get("space") == s and m.get("kind") == "unit"} == {"castile"}
    assert sum(1 for m in gv["tm_markers"] if m.get("space") == "bone" and m.get("ctype") == "north_africa.ns") == 1


# ── 20.7, 20.8, 21.7, France ─────────────────────────────────────────────────

def _treaty_gv():
    gv = _gv()
    for s in ("perpignan", "ceret"):
        _own(gv, s, "france")
    _own(gv, "barcelona", "aragon")
    gv["tm_markers"].append(_lead("ferdinand", "dungeon.france"))
    return gv


def test_powers_b_9_france_signing_the_treaty_does_not_free_ferdinand():
    gv = EV.barcelona_apply(_treaty_gv(), 2, {}, by_event=False)
    assert _at(gv, "ferdinand") == "dungeon.france" and E.board(gv, 2).player_of(E.board(gv, 2).controller("perpignan")) == "spain"
    assert _at(EV.barcelona_apply(_treaty_gv(), 2, {}), "ferdinand") == "barcelona"      # the card (TM-118) does


def test_powers_b_1_the_treaty_with_a_random_resource(new_game, admin_api, db):
    gid = _game(new_game, admin_api, db, tm_spring={"turn": 2, "stage": "troops", "idx": 0, "order": ["france"], "done": {}})
    game = _get(db, gid)
    game.current_turn = 2
    fr = next(p for p in game.players if p.faction == "france")
    insts = db.query(cm.CastleGameCardInstance).filter_by(game_id=gid).all()
    c = cm.CastleCard(game_type_code="tm", card_natural_id="TM-APW1", name="res", deck_type="naval", ops_value=1)
    db.add(c)
    db.flush()
    res = cm.CastleGameCardInstance(game_id=gid, card_id=c.id, deck_type="naval", state="in_deck", draw_order=1)
    db.add(res)
    card = next(i for i in insts if i.deck_type == "main" and not de._is_home(i.card) and i.card.card_natural_id != "TM-118")
    for i in insts:
        if i.held_by_player_id == fr.id and i.deck_type in ("naval", "caravan"):
            i.state, i.held_by_player_id = "discarded", None
    for i in (res, card):
        i.state, i.held_by_player_id = "in_hand", fr.id
    db.commit()
    r = admin_api("POST", f"/games/{gid}/tm/barcelona", params={"faction": "france"},
                  json={"mode": "c", "resource": True, "cards": [card.id]}, ok=False)
    assert r.status_code == 200, r.text
    assert len(r.json()["given"]) == 2
    sp = next(p for p in _get(db, gid).players if p.faction == "spain")
    assert {db.get(cm.CastleGameCardInstance, i.id).held_by_player_id for i in (res, card)} == {sp.id}


def test_powers_b_4_no_french_leader_but_anjou_in_catalan_home_spaces():
    gv = _gv(france=[("ceret", 1, "france.inf.1")])
    _own(gv, "ceret", "france")
    gv["tm_markers"] += [_lead("louis_xi", "ceret"), _lead("anjou", "ceret")]
    text = "no French leader other than Anjou"
    ask = lambda g, *ls: _hard(g, "ceret", "puigcerda", _pick("france|inf|R", 1, *ls))
    assert text in ask(gv, "louis_xi") and text not in ask(gv, "anjou") and text not in ask(gv)
    assert text not in ask(dict(gv, catalans_surrender=True), "louis_xi")
    assert SP.entry_problem(gv, "vic", "vic", {"france"}, ["louis_xi"]) is None          # one already there may act


def test_powers_b_14_maximilian_beaten_in_the_events_own_round_goes_to_the_war():
    def milan(war):
        gv = _gv(france=[("milan", 6, "france.inf.1")], independent=[("war_burgundy", 2, IND)] if war else [])
        return _own(gv, "milan", "france")

    def run(gv, dice):
        port = FakeHands(gv, dice=dice)
        EV.on_play(port, "TM-013", "TM-013", "spain")
        _walk(port, port.gv().get("tm_engagement"), {}, stop=("battle",))
        return port
    port = run(milan(True), [1] * 10 + [6] * 7)                      # beaten at once
    assert _at(port.gv(), "maximilian") == "war_burgundy" and not MX.campaign(port.gv())
    assert _at(run(milan(False), [1] * 10 + [6] * 7).gv(), "maximilian") is None
    port = run(milan(True), [6] * 10 + [1] * 7)                      # the attack goes on: he stays with it
    assert _at(port.gv(), "maximilian") == "milan" and MX.campaign(port.gv())
    port.dice = [1] * 10 + [6]                                       # a later round: no longer the event's
    MX.on_impulse(port, "spain")
    _walk(port, port.gv().get("tm_engagement"), {}, stop=("battle",))
    if MX.campaign(port.gv()):
        MX._finish(port, "too_few")
    assert _at(port.gv(), "maximilian") is None


def test_powers_b_15_pamplona_taken_makes_foix_navarre_level_3():
    from types import SimpleNamespace as NS
    level = lambda gv: de._TmBoard(NS(game_variables=gv), 3).noble_level("navarre")
    gv = _gv()
    assert level(gv) == 0
    _own(gv, "pamplona", "france")
    assert level(gv) == 3
    assert level(dict(gv, tm_minors={"navarre": {"control": "france"}})) == 5
    assert level(_own(gv, "pamplona", "castile")) == 0


# ── 20.9, the foreign wars ───────────────────────────────────────────────────

FR1 = {"kind": "unit", "space": "paris", "ctype": "france.inf.1", "v": 1, "face": "R"}


def test_powers_b_3_units_neither_leave_nor_join_a_foreign_war_by_a_move(new_game, admin_api, player_api, db):
    war = [dict(FR1, space="war_burgundy") for _ in range(3)] + [dict(BRETON, space="war_burgundy")]
    gid = _game(new_game, admin_api, db, FR1, _lead("tremoille", "paris"), *war, drop=("paris", "war_burgundy"))
    _impulse(db, gid, "france", 5)
    fr = _api(player_api, "france")
    go = lambda who, a, b, picks: who("POST", f"/games/{gid}/tm/move", params={"faction": "france"},
                                      json={"from": a, "to": b, "picks": picks}, ok=False)
    r = go(fr, "war_burgundy", "paris", _pick("france|inf|R"))
    assert r.status_code == 400 and "no unit leaves the card" in r.text
    r = go(fr, "paris", "war_burgundy", _pick("france|inf|R"))
    assert r.status_code == 400 and "only an army leader" in r.text
    r = go(fr, "paris", "war_burgundy", [{"item": {"kind": "leader", "id": "tremoille"}}])
    assert r.status_code == 200, r.text                              # leaders join at any time
    assert _at(_get(db, gid).game_variables, "tremoille") == "war_burgundy"
    assert go(admin_api, "war_burgundy", "paris", _pick("france|inf|R")).status_code == 200    # the moderator


def test_powers_b_3_after_the_war_the_units_go_home():
    gv = _gv(portugal=[("tribal_insurrection", 2, None)])
    pick = _pick("portugal|inf|R")
    assert FW.card_move_problem(gv, "tribal_insurrection", "lisbon", pick) is None
    gv["tm_markers"].append({"kind": "unit", "space": "tribal_insurrection", "ctype": "tribal.reg.2-1", "v": 1})
    assert "no unit leaves" in FW.card_move_problem(gv, "tribal_insurrection", "lisbon", pick)


def test_powers_b_11_the_war_in_brittany_is_over_without_bretons():
    from types import SimpleNamespace as NS
    gv = _gv(castile=[("war_brittany", 2, "castile.inf.1")])
    for m in gv["tm_markers"]:
        if m.get("space") == "war_brittany":
            m["face"] = "M"
    cards = lambda g: de._tm_card_markers(de._TmBoard(NS(game_variables=g), 3), "france")
    assert X.brittany_militia(gv) == 2
    assert cards(gv) == 0 and TR.in_foreign_war(gv) == [] and TR.senlis_problem(gv, 3) is None
    gv["tm_markers"] += [dict(BRETON), {"kind": "mesta", "space": "burgos"}]
    assert cards(gv) == -1 and TR.in_foreign_war(gv) == ["war_brittany"] and X.mesta_problem(gv, 3) is None

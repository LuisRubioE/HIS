"""TM: the second audit (26 Dec 2026), part B: the world after the Nasrid surrender (22.1), the
Naples of the Death of Ferrante (21.7) and the displacements (12.5). One case for each correction."""
import copy

import pytest

from app.castle import deck_engine as de
from app.castle import models as cm
from app.castle.games.tm import actions as A
from app.castle.games.tm import deals as TD
from app.castle.games.tm import diplomacy as DIP
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import minors as MN
from app.castle.games.tm import movecheck as C
from app.castle.games.tm import spring as SP
from app.castle.games.tm import winter as W
from tests.test_rules_tm_engagement import D
from tests.test_rules_tm_events import FakeEv, FakeHands, _gv, _own, _play
from tests.test_rules_tm_ransom_war import FakePort, card
from tests.test_tm_headlines_tradeoff import _revealed_at_rank_4
from tests.test_tm_play_a import _api, _game, _get, _n


def _unit(space, ctype, face="R", v=1):
    return dict({"kind": "unit", "space": space, "ctype": ctype, "v": v}, **({"face": face} if ".inf." in ctype else {}))


def _at(gv, sid):
    return sorted((m.get("ctype") or m.get("id"), m.get("v")) for m in gv["tm_markers"]
                  if m.get("space") == sid and m.get("kind") in ("unit", "leader"))


# ── 21.7, the Death of Ferrante of Naples ────────────────────────────────────

@pytest.mark.parametrize("ctrl", ["ally", "castile", "aragon", "spain"])
def test_sim1_the_regulars_of_a_spanish_naples_are_aragonese(ctrl):
    gv = _gv()
    if ctrl == "ally":
        gv["tm_minors"] = {"naples": {"control": "aragon"}}
        for s in ("naples", "otranto"):
            _own(gv, s, "aragon")
    else:
        gv["tm_markers"].append({"kind": "control", "space": "naples", "power": ctrl, "shape": "square"})
    port = FakeEv(gv)
    _play(port, "TM-034", "spain")
    assert _at(port._gv, "naples") == [("aragon.inf.1", 1)] * 2
    assert all(m["ctype"] in D["catalog"] for m in port._gv["tm_markers"] if m.get("kind") == "unit")


def _ghosts(db, gid, **ctrl):
    game = _get(db, gid)
    gv = copy.deepcopy(game.game_variables)
    gv["naples_dissolved"] = True
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("space") != "naples"
                        and not str(m.get("ctype") or "").startswith("naples.")]
    for s, p in ctrl.items():
        de._tm_set_control(gv["tm_markers"], de._tm_board_def(), s, p)
    gv["tm_markers"] += [_unit("naples", "spain.inf.1")] * 2
    game.game_variables = gv
    db.commit()


def test_sim1_a_game_in_progress_gets_real_counters_at_its_next_write(new_game, admin_api, db):
    gid = _game(new_game, admin_api, db)
    _ghosts(db, gid, naples="aragon")
    assert admin_api("POST", f"/games/{gid}/message", json={"message": "x"}).status_code < 500
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_note": 1}})
    gv = _get(db, gid).game_variables
    assert not de.tm_ghost_counters(gv) and _n(gv, "naples", "aragon") == 2


def test_sim1_and_when_the_server_starts(new_game, admin_api, db):
    from app.castle import setup_repair as R
    gid, other = _game(new_game, admin_api, db), _game(new_game, admin_api, db)
    _ghosts(db, gid, naples="aragon")
    assert R.backfill_tm_counters(db) == [gid] and other
    assert _n(_get(db, gid).game_variables, "naples", "aragon") == 2
    assert R.backfill_tm_counters(db) == []


def test_sim1_they_leave_a_naples_that_somebody_took(new_game, admin_api, db):
    gid = _game(new_game, admin_api, db, _unit("naples", "france.inf.4", v=4))
    _ghosts(db, gid, naples="france", atella="aragon")
    game = _get(db, gid)
    game.game_variables = dict(game.game_variables, tm_markers=game.game_variables["tm_markers"] + [_unit("naples", "france.inf.4", v=4)])
    before = sum(m["v"] for m in game.game_variables["tm_markers"] if str(m.get("ctype")).startswith("aragon.inf"))
    de.tm_real_counters(db, game)
    db.commit()
    gv = _get(db, gid).game_variables
    assert _n(gv, "naples", "aragon") == 0 and _n(gv, "naples", "france") == 4
    assert sum(m["v"] for m in gv["tm_markers"] if str(m.get("ctype")).startswith("aragon.inf")) == before + 2


def test_regc2_nobody_is_displaced_to_a_space_of_the_kingdom():
    gv = _gv(france=[("cerignola", 3, "france.inf.1")])
    gv["tm_minors"] = {"naples": {"control": "france"}}
    for s, x in D["spaces"].items():
        if x.get("home") == "naples":
            _own(gv, s, "france")
    port = FakeEv(gv)
    _play(port, "TM-034", "spain")
    gv = port._gv
    assert not _n(gv, "atella", "france")
    kingdom = {s for s, x in D["spaces"].items() if x.get("home") == "naples"} - {"naples", "otranto"}
    for a in gv.get("tm_place_asks") or []:
        assert not kingdom & set(a.get("options") or a.get("spaces") or [])


@pytest.mark.parametrize("ctrl,n", [("papacy", 0), (None, 2)])
def test_ev2_16_a_papal_otranto_gets_no_independents(ctrl, n):
    gv = _gv()
    if ctrl:
        gv["tm_markers"].append({"kind": "control", "space": "otranto", "power": ctrl, "shape": "triangle"})
    port = FakeEv(gv)
    _play(port, "TM-034")
    assert len([m for m in port._gv["tm_markers"] if m.get("space") == "otranto" and m.get("ctype") == "independent.reg.2-1"]) == n


# ── 21.7, the dissolved Naples is no minor power ─────────────────────────────

def _dissolved(**extra):
    """Turn 5: the Winter of an older version had unmarked it as resolved."""
    gv = _gv()
    gv.update(naples_dissolved=True, tm_minors={"naples": {"infl": {p: 0 for p in EV.PLAYERS}, "resolved": False,
                                                           "control": None, "dissolved": True}}, **extra)
    return gv


def test_rulb1_a_dissolved_naples_is_nobodys_target():
    gv = _dissolved()
    assert not [o for f in EV.PLAYERS for o in DIP.event_dow_options(gv, 1, f) if o["target"] == "naples"]
    assert not [o for f in EV.PLAYERS for o in DIP.event_dow_options(gv, 5, f) if o["target"] == "naples"]
    port = FakeEv(gv, dice=[6] * 8)
    port._turn = 5
    assert EV.check(port, "naples", "all", None) is None and EV.check(port, "naples", "event", "portugal") is None
    assert "naples" not in EV._checkable(port._gv, MN.MINORS)
    assert not EV._infl_move_opts(port._gv, ("naples",))
    gv["tm_minors"]["naples"]["resolved"] = True
    W.reset_resolved_minors(gv["tm_minors"])
    assert gv["tm_minors"]["naples"]["resolved"]                           # the Winter leaves it alone too


def _values(form):
    return [o["value"] for f in (form or {}).get("form", form or {}).get("fields", []) for o in f.get("options") or []]


@pytest.mark.parametrize("nid,player,first", [
    ("TM-073", "portugal", {"option": "infl"}), ("TM-067", "portugal", {"option": "infl"}), ("TM-079", "muslim", None),
    ("TM-124", "france", None), ("TM-002", "muslim", {"option": "units"}), ("TM-128", "france", {"option": "reduce"})])
def test_ev4_6_no_card_offers_it(nid, player, first):
    gv = _dissolved()
    gv["tm_minors"]["naples"]["infl"]["spain"] = 2                         # as an older version may have left it
    port = FakeEv(gv, dice=[3] * 12)
    p = _play(port, nid, player)
    if first:
        assert _values(p)
        p = EV.answer(port, p.get("asks") or p.get("who") or player, first)
    assert p and _values(p)
    assert not [v for v in _values(p) if "naples" in str(v).split("|")]


def test_rula11_the_fourth_place_moves_only_markers_on_the_table(new_game, admin_api, player_api, db):
    gv = _dissolved(nasrids_surrender=True)
    gv["tm_minors"].update(venice={"banned": ["spain"]}, florence={"resolved": True})
    why = lambda m, p: MN.marker_problem(gv, m, p, D["powers"])
    assert why("naples", "france") and why("venice", "spain") and why("florence", "france") and why("genoa", "muslim")
    assert why("venice", "france") is None and why("genoa", "france") is None
    gid = new_game("tm")["id"]
    _revealed_at_rank_4(db, gid, "muslim")
    game = _get(db, gid)
    game.game_variables = dict(game.game_variables, tm_minors={"venice": {"banned": ["spain"]}})
    db.commit()
    move = lambda who: _api(player_api, "muslim")("POST", f"/games/{gid}/tm/headlines/pick-minor-power", ok=False,
                                                  json={"minor_power": "venice", "player": who, "delta": 1})
    r = move("spain")
    assert r.status_code == 400 and "no influence marker" in r.text        # and the move is not spent
    assert move("france").status_code == 200


# ── 22.1, the surrender Spain declares: the uprising, the Alhambra, the hand-over ──

def _declared(new_game, admin_api, db, *add, **ctrl):
    """Spain has declared the surrender with Almería still Nasrid; the turn is about to end."""
    gid = _game(new_game, admin_api, db)
    game = _get(db, gid)
    gv = copy.deepcopy(game.game_variables)
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") in ("unit", "leader") and m.get("space") in D["spaces"])] + list(add)
    for k, pw in dict({"granada": "castile", "malaga": "castile"}, **ctrl).items():
        _own(gv, k, pw)
    gv.update(tm_nasrid_choice={"turn": 1, "compel": True}, tm_winter_started_turn=1)
    game.game_variables = gv
    for p in game.players:
        p.passed_current_turn = True
    db.commit()
    return gid


def _end_turn(db, gid):
    res = de.advance_turn_manually(db, _get(db, gid), None, "t")
    db.commit()
    return res


def _say(admin_api, gid, answers, who="muslim", ok=True):
    return admin_api("POST", f"/games/{gid}/tm/event", params={"faction": who}, json={"answers": answers}, ok=ok)


def _options(db, gid, key):
    p = EV.pending(_get(db, gid).game_variables)
    return [o["value"] for f in p["form"]["fields"] if f["key"] == key for o in f["options"]]


def test_rule3_the_uprising_comes_before_the_alhambra_and_the_hand_over(new_game, admin_api, db):
    gid = _declared(new_game, admin_api, db, zahara="castile", jerez="nasrid")
    assert _end_turn(db, gid)["halted"]
    assert admin_api("POST", f"/games/{gid}/tm/nasrid-surrender-choice", json={"value": False}, ok=False).status_code == 400
    _say(admin_api, gid, {"key": "fez", "units": []})
    assert _options(db, gid, "up") == ["zahara"]                           # what Spain held before the surrender
    assert set(_options(db, gid, "reg")) == {"almeria", "granada", "malaga", "zahara", "gibraltar"}
    _say(admin_api, gid, {"reg": ["almeria"], "up": ["zahara"]})
    gv = _get(db, gid).game_variables
    info = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_nasrid_surrender").one().action_data
    assert (info["alhambra_spaces"], info["alhambra_vp"]) == (3, 1)        # Zahara counts two, and Jerez
    b = E.board(gv, 1)
    assert gv["nasrids_surrender"] and b.controller("jerez") == "castile" and b.controller("guadix") == "castile"
    assert b.controller("zahara") == "nasrid" and b.controller("almeria") == "nasrid"
    assert not _end_turn(db, gid)["halted"] and _get(db, gid).current_turn == 2
    assert EV.surrender_hold(_get(db, gid).game_variables) is None


def test_regc3_another_form_open_does_not_let_the_turn_end(new_game, admin_api, db):
    gid = _declared(new_game, admin_api, db)
    game = _get(db, gid)
    game.game_variables = dict(game.game_variables, tm_event={
        "nid": "TM-128", "name": "x", "player": "france", "asks": "france", "turn": 1, "headline": False, "data": {},
        "form": {"title": "x", "fields": []}})
    db.commit()
    with pytest.raises(ValueError, match="still to be resolved"):         # refused before the Victory Phase begins
        _end_turn(db, gid)
    assert de._advance_turn(db, _get(db, gid), None, "t", 1)["halted"]              # and inside it, the same
    db.commit()
    gv = _get(db, gid).game_variables
    assert [q["nid"] for q in gv["tm_event_queue"]] == [EV.SURRENDER] and EV.surrender_hold(gv)
    assert "1" not in (gv.get("tm_vp_record") or {})
    EV.surrender_due(EV_port(db, gid))
    assert len(_get(db, gid).game_variables["tm_event_queue"]) == 1       # once only


def EV_port(db, gid):
    from app.castle.games.tm.events_db import EventPort
    return EventPort(db, _get(db, gid), None, "t")


def test_regc3_a_second_copy_in_a_game_in_progress_asks_nothing():
    gv = _gv()
    gv["nasrids_surrender"] = True
    port = FakeHands(gv)
    assert EV.on_play(port, EV.SURRENDER, EV.SURRENDER_TITLE, "muslim") is None


def test_regc13_the_alhambra_counts_nasrid_control_only(new_game, admin_api, db):
    gid = _declared(new_game, admin_api, db, almeria="castile", gibraltar="nasrid", jerez="north_africa")
    game = _get(db, gid)
    de._tm_nasrid_surrender(db, game, 1, 1, None, "t", "keys")
    info = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_nasrid_surrender").one().action_data
    assert (info["alhambra_spaces"], info["alhambra_vp"]) == (2, 0)


# ── 22.1 and 21.4, Genoa after the surrender ─────────────────────────────────

def test_regc7_genoa_is_deactivated_with_its_units(new_game, admin_api, db):
    gid = _declared(new_game, admin_api, db, _unit("almeria", "genoa.ns"), _unit("bastia", "north_africa.inf.1"),
                    almeria="castile", genoa="nasrid", bastia="nasrid")
    game = _get(db, gid)
    game.game_variables = dict(game.game_variables, tm_minors={"genoa": {"control": "nasrid", "infl": {"muslim": 3, "france": 1}}})
    de._tm_nasrid_surrender(db, game, 1, 1, None, "t", "keys")
    db.commit()
    gv = _get(db, gid).game_variables
    where = {m["ctype"]: m["space"] for m in gv["tm_markers"] if m.get("ctype") in ("genoa.ns", "north_africa.inf.1")}
    assert where["genoa.ns"] in ("genoa", "bastia") and where["north_africa.inf.1"] != "bastia"
    assert MN.minor_state(gv, "genoa", D["powers"])["infl"] == {"muslim": 0, "portugal": 2, "spain": 0, "france": 1}


def test_rulb3_the_muslim_has_no_more_to_do_with_genoa():
    gv = _gv()
    gv.update(nasrids_surrender=True, tm_minors={"genoa": {"infl": {"muslim": 4, "france": 1, "spain": 1, "portugal": 2}}})
    assert "genoa" not in [o["value"] for o in A.choices(gv, 5, "muslim", "influence")]
    assert "genoa" in [o["value"] for o in A.choices(gv, 5, "france", "influence")]
    port = FakeHands(gv, dice=[6, 1, 1, 1])
    j = EV.check(port, "genoa", "all", None)
    assert j and j["winner"] != "muslim" and "muslim" not in j["totals"]
    port = FakeHands(gv, dice=[1] * 9)                                    # Diplomatic Movements does not ally it to him
    port._gv["tm_impulse"] = {}
    EV._dipmov_finish(port, "muslim", {"form": {"fields": [{"key": "minor", "options": [{"value": "genoa", "label": "Genoa"}],
                                                           "min": 1, "max": 1}]}, "data": {}}, {"minor": "genoa"})
    assert not port._gv["tm_minors"]["genoa"].get("control")


# ── 20.1, the Reconquista markers ────────────────────────────────────────────

def _ctrl_marker(gv, sid):
    return next((m for m in gv["tm_markers"] if m.get("kind") == "control" and m.get("space") == sid), None)


def test_rule4_city_state_rebels_leave_a_lost_space_lost():
    gv = _gv()
    gv["tm_markers"].append({"kind": "control", "space": "baza", "power": "spain", "shape": "triangle"})
    port = FakeEv(gv, dice=[1] * 6)
    _play(port, "TM-069", "muslim")
    EV.answer(port, "muslim", {"space": "baza"})
    m = _ctrl_marker(port._gv, "baza")
    assert m and m["power"] == "nasrid" and m.get("lost") and _at(port._gv, "baza") == [("nasrid.inf.1", 1)]


def test_rule12_no_special_marker_after_the_surrender(new_game, admin_api, db):
    gid = _game(new_game, admin_api, db)
    game = _get(db, gid)
    gv = copy.deepcopy(game.game_variables)
    gv["nasrids_surrender"] = True
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("space") != "albox"]
    _own(gv, "albox", "castile")
    de._tm_save_gv(db, game, gv)
    gv = copy.deepcopy(game.game_variables)
    assert "special" not in _ctrl_marker(gv, "albox")
    _own(gv, "albox", "nasrid")
    assert _ctrl_marker(gv, "albox")["lost"]


# ── 22.1, the exiles are North African units for all purposes ────────────────

def _exiles(**where):
    gv = _gv(**where)
    gv.update(nasrids_surrender=True, muley_hacen_zahara=True)
    return gv


def _rel(gv, a, b, how):
    DIP._set_relation(gv, a, b, how)
    return gv



def _land(gv, frm, to, picks, player, turn):
    powers = E.mover_powers(picks)
    warn, _notes, _cost = C._land(gv, turn, frm, to, picks, powers, player, None)
    return [str(w) for w in warn]


def _pick(cls, n=1):
    return {"cls": cls, "n": n}


def test_rule2_the_exiles_share_north_africas_wars():
    gv = _exiles(portugal=[("ceuta", 4, "portugal.inf.1")], nasrid=[("tangier", 2, "nasrid.inf.1")])
    _own(gv, "ceuta", "portugal")
    _own(gv, "tangier", "north_africa")
    _rel(gv, "portugal", "north_africa", "war")
    assert E.at_war(gv, "portugal", "nasrid") and E.at_war(gv, "nasrid", "portugal")
    assert not [w for w in _land(gv, "ceuta", "tangier", [_pick("portugal|inf|R", 4)], "portugal", 6) if "neither at war" in w]
    assert not [w for w in _land(gv, "tangier", "ceuta", [_pick("nasrid|inf|R", 2)], "muslim", 6) if "neither at war" in w]


def test_rega1_and_its_peace_with_spain():
    gv = _exiles(nasrid=[("tangier", 2, "nasrid.inf.1")], castile=[("ceuta", 1, "castile.inf.1")])
    _own(gv, "ceuta", "castile")
    _own(gv, "tangier", "north_africa")
    assert not E.at_war(gv, "nasrid", "castile")
    assert [w for w in _land(gv, "tangier", "ceuta", [_pick("nasrid|inf|R", 2)], "muslim", 6) if "neither at war" in w]
    assert not E.gibraltar_fight(gv, "castile", "nasrid", "gibraltar") and not E.gibraltar_truce(gv)


def test_rega1_the_morisco_spaces_stay_open_to_spain():
    gv = _exiles(castile=[("loja", 3, "castile.inf.1")])                  # at peace with North Africa
    _own(gv, "loja", "castile")
    gv["tm_markers"] += [{"kind": "control", "space": "alhama", "power": "nasrid", "shape": "triangle", "lost": True},
                         {"kind": "unit", "space": "alhama", "ctype": "morisco.reg.1", "v": 1}]
    assert not _land(gv, "loja", "alhama", [_pick("castile|inf|R", 3)], "spain", 6)
    from app.castle.games.tm import sieges as SG
    assert SG.besiegeable(gv, 6, "alhama", ["castile"])
    assert not SG.besiegeable(gv, 6, "tangier", ["castile"])


def test_rule2_formations_and_deployment_together():
    units = [_unit("fez", "nasrid.inf.1"), _unit("fez", "north_africa.inf.1")]
    assert C.formation_problem(units, [], _exiles()) is None
    assert C.formation_problem(units, [], _gv())                          # two powers before the surrender
    gv = _exiles(nasrid=[("fez", 2, "nasrid.inf.1")], north_africa=[("fez", 1, "north_africa.inf.1")])
    game = type("G", (), {"game_variables": gv, "current_turn": 6})()
    rows = SP._classes_at(game, "north_africa", "fez", gv["tm_markers"], {})
    assert [r["cls"] for r in rows if r["cls"].startswith("nasrid")] and not any(r["needs_multi"] for r in rows)
    assert "north_africa" in E.home_card_powers(gv, ["nasrid"]) and "north_africa" not in E.home_card_powers(_gv(), ["nasrid"])


# ── the spaces of the Nasrid colour are Castile's from the surrender on (22.1) ──

def _surrendered(**where):
    gv = _exiles(**where)
    for s in ("granada", "malaga", "almeria", "loja"):
        _own(gv, s, "castile")
    return gv


class _Deal:
    def __init__(self, gv, turn=6):
        self._gv, self._t = gv, turn

    def gv(self): return copy.deepcopy(self._gv)
    def save_gv(self, gv): self._gv = gv
    def turn(self): return self._t


def test_rulb4_militia_given_to_spain_in_granada():
    gv = _surrendered(portugal=[("lisbon", 1, "portugal.inf.1")])
    next(m for m in gv["tm_markers"] if m.get("ctype") == "portugal.inf.1")["face"] = "M"
    _rel(gv, "portugal", "spain", None)
    port = _Deal(gv)
    TD.apply(port, "portugal", "spain", [{"kind": "militia", "from": "portugal", "to": "spain", "take": {"lisbon": 1}, "place": {"granada": 1}}])
    assert _at(port._gv, "granada") == [("castile.inf.1", 1)] and not _at(port._gv, "lisbon")


def test_rulb5_a_nasrid_space_goes_back_to_spain_and_never_to_the_nasrids():
    gv = _surrendered()
    for s in ("granada", "guadix"):
        _own(gv, s, "portugal")
        assert TD.yield_problem(gv, 6, s, "portugal", "spain") is None
        assert TD.yield_problem(dict(gv, nasrids_surrender=False), 6, s, "portugal", "spain")
    _own(gv, "malaga", "france")
    for t in ({"kind": "alliance", "a": "nasrid", "b": "france"}, {"kind": "space", "from": "france", "to": "nasrid", "id": "malaga"}):
        with pytest.raises(TD.Refused, match="surrendered"):
            TD.check(gv, 6, "muslim", "france", [t])


def test_ev1_10_the_events_take_them_as_castilian_home_spaces():
    gv = _surrendered()
    home = EV.home_spaces(gv, 6, "castile", "spain")
    assert {"granada", "malaga", "almeria", "loja"} <= set(home)
    assert "granada" not in EV.home_spaces(dict(gv, nasrids_surrender=False), 6, "castile", "spain")
    assert "algiers" not in EV.home_spaces(gv, 6, "north_africa", "muslim")


def test_rule13_barcelona_gives_them_back():
    gv = _surrendered()
    _own(gv, "setenil", "france")
    _own(gv, "fuenterrabia", "france")
    port = FakeEv(gv)
    port.turn = lambda: 6
    _play(port, "TM-118", "spain")
    b = E.board(port._gv, 6)
    assert b.controller("setenil") == "castile" and b.controller("fuenterrabia") == "castile"
    rep = port.logged("tm_event")[0]
    assert len(rep["returned"]["france"]) == 2


def test_ev5_12_no_nasrid_unit_is_recruited():
    gv = _exiles()
    _own(gv, "sohail", "north_africa")
    assert EV._power_for("muslim", "sohail", gv) == "north_africa" and EV._power_for("muslim", "sohail", _gv()) == "nasrid"


def test_ev6_4_north_african_aid_reaches_zahara_and_gibraltar():
    gv = _gv()
    _own(gv, "zahara", "nasrid")
    _own(gv, "gibraltar", "nasrid")
    p = _play(FakeEv(gv), "TM-113", "muslim")
    vals = {str(v).split("|")[-1] for v in _values(p)}
    assert {"zahara", "gibraltar", "granada"} <= vals


# ── the leaders ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("home", [False, True])
@pytest.mark.parametrize("action", ["release", "pay"])
def test_rulc10_a_leader_with_no_home_waits_on_the_turn_track(action, home):
    """After the surrender Boabdil goes to a North African key (the owner's ruling of 26 Dec 2026)."""
    gv = _surrendered()
    if not home:
        b = E.board(gv, 6)
        for s in [s for s in D["spaces"] if "north_africa" in b.homes(s)]:
            _own(gv, s, "portugal")
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("id") != "boabdil"] + [{"kind": "leader", "id": "boabdil", "space": "dungeon.spain"}]
    port = FakePort(turn=6, gv=gv, hands={"muslim": [card(7, deck="naval")]})
    if action == "pay":
        DIP.ransom(port, "muslim", "boabdil", "pay", pay="resource")
    else:
        DIP.ransom(port, "spain", "boabdil", "release")
    assert [m["space"] for m in port.gv["tm_markers"] if m.get("id") == "boabdil"] == ["fez" if home else "turn_track"]
    line = next(e[2] for e in port.effects if e[0] == "log" and e[1] in ("tm_ransom_paid", "tm_leader_released"))
    assert line["space"] == ("Fez" if home else "the Turn Track")


def test_ev6_8_boabdil_freed_never_adds_up_with_el_zagal():
    units = {"nasrid|inf|M": 14}
    ls = [{"id": "boabdil"}, {"id": "el_zagal"}]
    assert SP.formation_limit(ls, units, {})[0] == 15 and SP.formation_limit(ls, units, {"boabdil_freed": True})[0] == 8
    gv = _gv()
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("id") != "boabdil"] + [{"kind": "leader", "id": "boabdil", "space": "malaga"}]
    port = FakeHands(gv)
    _play(port, "TM-112", "france")
    EV.answer(port, "spain", {"free": "free"})
    assert port._gv["boabdil_freed"]


def test_ev3_21_a_nasrid_squadron_recaptured_is_nasrid_again():
    gv = _gv()
    sea = "alboran"
    gv["tm_markers"] += [{"kind": "unit", "space": sea, "ctype": "north_africa.ns", "v": 1, "face": "S"},
                         {"kind": "unit", "space": sea, "ctype": "spain.ns", "v": 1, "face": "S", "boarded": "spain", "orig": "nasrid.ns"}]
    port = FakeEv(gv)
    p = _play(port, "TM-049", "muslim")
    EV.answer(port, "muslim", {"target": next(v for v in _values(p) if v.startswith("ns|"))})
    m = [m for m in port._gv["tm_markers"] if m.get("space") == sea and m.get("ctype") == "nasrid.ns"]
    assert len(m) == 1 and not {"boarded", "orig", "lent_to"} & set(m[0])


# ── 12.5, the displacements ─────────────────────────────────────────────────

def test_rulc12_after_a_failed_assault_spain_is_one_and_a_player_too():
    from app.castle.games.tm import assault as AS
    gv = _gv()
    gv["tm_markers"] += [{"kind": "leader", "id": "isabella", "space": "perpignan"}]
    g, out = AS.displace(gv, 2, ["isabella"], ["castile"])
    assert out == {"Isabella": "Gerona"}
    gv = _gv()
    for s in D["spaces"]:
        if E.board(gv, 2).controller(s) == "catalonia":
            _own(gv, s, "aragon")
    gv["tm_markers"] += [{"kind": "leader", "id": "roger", "space": "lerida"}]
    _g, out = AS.displace(gv, 2, ["roger"], ["catalonia"])
    assert out                                                             # another power of the player's: France


def test_displaced_exiles_go_to_north_africa():
    gv = _exiles(nasrid=[("oran", 2, "nasrid.inf.1")])
    _own(gv, "oran", "castile")
    out = EV.displace(gv, 6, "oran", ["nasrid"])
    b = E.board(gv, 6)
    assert out and all(b.controller(m["space"]) == "north_africa" for m in gv["tm_markers"] if m.get("ctype") == "nasrid.inf.1")


def test_regc4_a_space_given_back_is_no_longer_offered():
    from app.castle.games.tm import placement as PL
    gv = _gv(portugal=[("guarda", 2, "portugal.inf.1")])
    it = {"player": "portugal", "power": "portugal", "from": "avila", "to": "guarda", "units": {"portugal|inf|R": 2}, "leaders": [],
          "options": ["guarda", "ceuta", "lisbon", "plasencia"], "why": "displaced"}
    _own(gv, "plasencia", "portugal")
    gv[PL.ASKS] = [copy.deepcopy(it)]
    port = FakeEv(gv)
    f = PL.begin(port, "portugal")
    assert "plasencia" in _values(f)
    _own(gv, "plasencia", "castile")
    port = FakeEv(gv)
    f = PL.begin(port, "portugal")
    assert "plasencia" not in _values(f) and "lisbon" in _values(f)
    with pytest.raises(EV.Refused, match="no longer yours"):               # a form opened before
        PL.finish(port, "portugal", {"form": {"fields": [EV._pick("p0", "x", [{"value": s, "label": s} for s in it["options"]])]},
                                     "data": {"place": [it]}}, {"p0": ["plasencia"]})


def test_regc8_ships_alone_in_the_port_are_displaced_too():
    gv = _gv()
    _own(gv, "baza", "castile")
    _own(gv, "guadix", "castile")
    _own(gv, "almeria", "nasrid")
    gv["tm_markers"] += [{"kind": "unit", "space": "almeria", "ctype": "north_africa.ns", "v": 1, "face": "S"}]
    port = FakeEv(gv)
    _play(port, "TM-110", "spain")
    left = [m["space"] for m in port._gv["tm_markers"] if m.get("ctype") == "north_africa.ns"]
    b = E.board(port._gv, 1)
    assert left and all(D["spaces"][s].get("ports") and b.player_of(b.controller(s)) == "muslim" for s in left)
    gv = _gv()
    gv["tm_markers"] += [{"kind": "unit", "space": "otranto", "ctype": "spain.ns", "v": 1, "face": "S"}]
    port = FakeEv(gv, dice=[1] * 12)
    _play(port, "TM-023", "muslim")
    at = [m["space"] for m in port._gv["tm_markers"] if m.get("ctype") == "spain.ns"]
    assert at and at[0] in D["spaces"] and at[0] != "otranto"


def test_ev5_17_no_enemy_stays_with_the_militia_in_alhama():
    gv = _gv(north_africa=[("alhama", 2, "north_africa.inf.1")], portugal=[("alhama", 1, "portugal.inf.1")])
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("id") != "el_zagal"] + [{"kind": "leader", "id": "el_zagal", "space": "alhama"}]
    _rel(gv, "spain", "north_africa", "war")
    _rel(gv, "portugal", "spain", None)
    port = FakeEv(gv)
    _play(port, "TM-100", "spain")
    here = {k for k, _v in _at(port._gv, "alhama")}
    assert here == {"castile.inf.1", "portugal.inf.1"}                     # not at war with Castile: Portugal stays


# ── 20.5, Isabella dies ─────────────────────────────────────────────────────

def _isabella(ferdinand, **where):
    gv = _gv(**where)
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("id") not in ("ferdinand", "ferdinand_aragon")]
    gv["tm_markers"].append({"kind": "leader", "id": "ferdinand_aragon", "space": ferdinand})
    port = FakeEv(gv)
    port.turn = lambda: 5
    _play(port, "TM-038", "spain")
    return port


def _where(port, *ids):
    return sorted({m["space"] for m in port._gv["tm_markers"] if (m.get("ctype") or m.get("id")) in ids})


def test_rule8_each_crowns_units_leave_the_others_home_spaces():
    port = _isabella("zaragoza", castile=[("zaragoza", 2, "castile.inf.1"), ("valencia", 3, "castile.inf.1"), ("palermo", 1, "castile.inf.1")],
                     aragon=[("zaragoza", 2, "aragon.inf.1"), ("seville", 1, "aragon.inf.1")])
    b = E.board(port._gv, 5)
    cas, ara = _where(port, "castile.inf.1"), _where(port, "aragon.inf.1")
    assert "palermo" in cas and all("castile" in b.homes(s) for s in cas if s != "palermo")
    assert all("aragon" in b.homes(s) for s in ara) and _where(port, "ferdinand_aragon") == ["zaragoza"]
    assert len(port.logged("tm_event")[0]["units"]) >= 3


def test_rule8_ferdinands_stack_leaves_a_castilian_home_space():
    port = _isabella("seville", castile=[("seville", 2, "castile.inf.1")], aragon=[("seville", 2, "aragon.inf.1")])
    assert _where(port, "castile.inf.1") == ["seville"]                    # they are at home
    to = _where(port, "ferdinand_aragon", "aragon.inf.1")
    assert len(to) == 1 and "aragon" in E.board(port._gv, 5).homes(to[0])
    asks = [a for a in EV.pending(port._gv)["data"]["place"] if a["why"] == "split"]
    assert asks and "zaragoza" in asks[0]["options"]


def test_rule8_in_italy_the_stack_may_stay():
    gv_naples = dict(castile=[("bari", 2, "castile.inf.1")], aragon=[("bari", 2, "aragon.inf.1")])
    port = _isabella("bari", **gv_naples)
    b = E.board(port._gv, 5)
    assert all("castile" in b.homes(s) for s in _where(port, "castile.inf.1"))
    assert _where(port, "ferdinand_aragon", "aragon.inf.1") == ["bari"]
    p = EV.pending(port._gv)
    i, it = next((i, a) for i, a in enumerate(p["data"]["place"]) if a["why"] == "split")
    assert it["to"] == "bari"
    next(m for m in port._gv["tm_markers"] if m.get("id") == "ferdinand_aragon")["id"] = "ferdinand"        # his other side
    ans = {f["key"]: f["options"][0]["value"] for f in p["form"]["fields"]}
    EV.answer(port, "spain", dict(ans, **{f"p{i}": "zaragoza"}))           # "voluntarily chooses to displace"
    assert _where(port, "ferdinand", "aragon.inf.1") == ["zaragoza"]


def test_ev1_22_a_spanish_leader_left_in_zahara_is_said():
    gv = _gv()
    gv["tm_markers"] += [{"kind": "leader", "id": "isabella", "space": "zahara"}]
    port = FakeEv(gv)
    _play(port, "TM-022", "muslim")
    assert "Isabella" in port.logged("tm_event")[0]["note"]

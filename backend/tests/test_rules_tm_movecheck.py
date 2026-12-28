"""TM move checks (castle/games/tm/movecheck.py; Phase 2, PR 5): each rule of 13,
13.1, 5.1, 16.1 and 16.3 where it holds and where it is broken, on the real map.
What the rules leave no doubt about is Hard (refused to a player when the game
enforces the rules); the move itself is made by castle/games/tm/moves.py."""
import copy

from app.castle import deck_engine as de
from app.castle.games.tm import engagement as E
from app.castle.games.tm import movecheck as C
from app.castle.games.tm import sieges as SG
from tests.test_rules_tm_engagement import D, _board


def _unit(sid, ct="castile.inf.1", v=1, face="R"):
    return {"kind": "unit", "space": sid, "ctype": ct, "v": v, **({"face": face} if face else {})}


def _gv(*markers):
    gv = _board()
    gv["tm_markers"] += [copy.deepcopy(m) for m in markers]
    return gv


def _set(gv, sid, power):
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), sid, power)


def _chk(gv, frm, to, picks, impulse=None):
    return C.check(gv, 1, frm, to, picks, impulse=impulse)


def _warned(res, text):
    return any(text in w for w in res["warnings"])


def _road():
    """Two Castilian spaces joined by a road."""
    gv = _board()
    b = E.board(gv, 1)
    for a, x, kind in D["edges"]:
        if kind != "pass" and b.controller(a) == "castile" and b.controller(x) == "castile" \
                and not D["spaces"][a].get("ports") and not D["spaces"][x].get("ports"):
            return a, x
    raise AssertionError("no road between two Castilian spaces")


INF = [{"cls": "castile|inf|R", "n": 1}]


# ── 13.1: where a formation may go ───────────────────────────────────────────

def test_an_adjacent_space_is_fine_and_a_far_one_warns():
    a, b = _road()
    gv = _gv(_unit(a))
    res = _chk(gv, a, b, INF)
    assert res["warnings"] == [] and res["cost"] == 1
    far = next(s for s, x in D["spaces"].items() if s not in E.neighbours(a) and s != a and not x.get("ports")
               and E.board(gv, 1).controller(s) == "castile")
    assert _warned(_chk(gv, a, far, INF), "not adjacent")


def test_over_a_pass_costs_two_cp_and_is_no_warning():
    gv = _board()
    b = E.board(gv, 1)
    a, x = next((a, x) for a, x, k in D["edges"] if k == "pass" and b.controller(a) == "castile" and b.controller(x) == "castile")
    gv = _gv(_unit(a))
    res = _chk(gv, a, x, INF)
    assert res["warnings"] == [] and res["cost"] == 2 and any("pass" in n for n in res["notes"])


def test_the_destination_must_be_ours_independent_at_war_or_allied():
    gv = _board()
    b = E.board(gv, 1)
    a, x = _road()
    gv = _gv(_unit(a))
    _set(gv, x, "nasrid")                                             # neither at war nor allied
    assert _warned(_chk(gv, a, x, INF), "neither at war nor allied")
    _set(gv, x, "portugal")                                           # at war
    assert not _chk(gv, a, x, INF)["warnings"]
    _set(gv, x, "aragon")                                             # the same player
    assert not _chk(gv, a, x, INF)["warnings"]


def test_units_of_a_power_we_are_not_at_war_with_stop_the_move():
    a, x = _road()
    gv = _gv(_unit(a), _unit(x, "north_africa.inf.1"))
    assert _warned(_chk(gv, a, x, INF), "neither at war nor allied")
    gv = _gv(_unit(a), _unit(x, "portugal.inf.1"))                    # enemies only: fine (a battle follows)
    assert not _chk(gv, a, x, INF)["warnings"]
    gv = _gv(_unit(a), _unit(x, "aragon.inf.1"))                      # allies only: fine
    assert not _chk(gv, a, x, INF)["warnings"]
    gv = _gv(_unit(a), _unit(x, "aragon.inf.1"), _unit(x, "portugal.inf.1"))
    assert _warned(_chk(gv, a, x, INF), "both allied and enemy")


def test_an_enemys_ally_stands_with_the_enemy_but_never_alone():
    """13.1 with 9.2 (the owner's ruling, 19 Dec 2026): the allies of an enemy may stand with it
    ("all allied units will add to the defense of a space even if only one of the defending
    powers is at war with the attacker"), but in an enemy's space they alone, neither at war
    nor allied with the mover, bar the way."""
    from app.castle.games.tm import diplomacy as DIP
    a, x = _road()
    gv = _gv(_unit(a), _unit(x, "north_africa.inf.1"))
    _set(gv, x, "portugal")                                           # Castile is at war with Portugal
    DIP._set_relation(gv, "portugal", "north_africa", "allied")       # Portugal's ally, at peace with Castile
    res = _chk(gv, a, x, INF)
    assert any("neither at war nor allied" in w for w in res["hard"])
    gv["tm_markers"].append(_unit(x, "portugal.inf.1"))               # with the enemy: a battle, both defend
    assert not _chk(gv, a, x, INF)["warnings"]


def test_a_siege_where_we_side_with_the_besieged():
    for sid, s in sorted(D["spaces"].items()):
        if s.get("type") == "fortified" and not s.get("ports"):
            nb = [n for n in E.neighbours(sid, passes=False)]
            if nb:
                break
    gv = _gv(_unit(nb[0]), _unit(sid, "aragon.inf.1"), _unit(sid, "portugal.inf.1"), _unit(sid, "portugal.inf.1"))
    _set(gv, sid, "aragon"); _set(gv, nb[0], "castile")
    gv = SG.record(gv, sid, "portugal", ["portugal"], "spain", ["aragon"], 1, 0)
    assert not _chk(gv, nb[0], sid, INF)["warnings"]                  # a relief force: allies inside, enemies outside


def test_independent_units_never_stop_the_entry():
    a, x = _road()
    gv = _gv(_unit(a), _unit(x, next(k for k, c in D["catalog"].items() if c.get("power") == "independent")))
    _set(gv, x, "independent")
    assert not _chk(gv, a, x, INF)["warnings"]


def test_leaders_alone_never_enter_the_enemy():
    a, x = _road()
    gv = _gv({"kind": "leader", "space": a, "id": "mendoza"})
    lead = [{"item": {"kind": "leader", "id": "mendoza"}}]
    assert not _chk(gv, a, x, lead)["warnings"]
    _set(gv, x, "portugal")
    assert _warned(_chk(gv, a, x, lead), "army leaders without land units")


def test_plague():
    a, x = _road()
    gv = _gv(_unit(a), {"kind": "status", "space": x, "type": "plague"})
    assert _warned(_chk(gv, a, x, INF), "Plague")
    gv = _gv(_unit(a), {"kind": "status", "space": a, "type": "plague"})
    res = _chk(gv, a, x, INF)
    assert not res["warnings"] and not any("Plague" in n for n in res["notes"])   # leaving: the server rolls (plague.py)


def test_besiegers_do_not_move_in_the_impulse_of_the_siege():
    a, x = _road()
    gv = _gv(_unit(a))
    _set(gv, a, "portugal")
    gv = SG.record(gv, a, "spain", ["castile"], None, [], 1, 2)
    assert _warned(_chk(gv, a, x, INF, impulse=2), "laid the siege")
    assert not _chk(gv, a, x, INF, impulse=3)["warnings"]


# ── 5.1: one formation ───────────────────────────────────────────────────────

def test_the_formation_limit_with_and_without_leaders():
    a, x = _road()
    five = [_unit(a) for _ in range(5)]
    gv = _gv(*five)
    assert _warned(_chk(gv, a, x, [{"cls": "castile|inf|R", "n": 5}]), "its leaders allow 4")
    assert not _chk(gv, a, x, [{"cls": "castile|inf|R", "n": 4}])["warnings"]
    # mendoza (command 6) and one cavalry over it
    gv = _gv(*([_unit(a) for _ in range(6)] + [_unit(a, "castile.cav.2-1", face=None), {"kind": "leader", "space": a, "id": "mendoza"}]))
    cav_cls = next(q["cls"] for q in E.picks_of(gv, a, ["castile"]) if q.get("cls") and "|cav|" in q["cls"])
    picks = [{"cls": "castile|inf|R", "n": 6}, {"cls": cav_cls, "n": 1}, {"item": {"kind": "leader", "id": "mendoza"}}]
    assert not _chk(gv, a, x, picks)["warnings"]                      # 6 + one cavalry
    gv["tm_markers"].append(_unit(a))
    picks[0]["n"] = 7
    assert _warned(_chk(gv, a, x, picks), "its leaders allow 6 plus one cavalry")


def test_artillery_never_counts():
    a, x = _road()
    gv = _gv(*([_unit(a) for _ in range(4)] + [_unit(a, "aragon.art.2-1", face=None)]))
    art = next(q["cls"] for q in E.picks_of(gv, a, ["aragon"]) if "|art|" in q["cls"])
    assert C.formation_problem(*E.picked(gv, a, [{"cls": "castile|inf|R", "n": 4}, {"cls": art, "n": 2}])) is not None  # two powers
    gv = _gv(*([_unit(a) for _ in range(4)] + [_unit(a, "aragon.art.2-1", face=None), {"kind": "leader", "space": a, "id": "ferdinand"}]))
    picks = [{"cls": "castile|inf|R", "n": 4}, {"cls": art, "n": 2}, {"item": {"kind": "leader", "id": "ferdinand"}}]
    assert C.formation_problem(*E.picked(gv, a, picks)) is None      # Ferdinand commands both; artillery not counted


def test_two_major_powers_only_under_a_leader_of_both():
    a, x = _road()
    gv = _gv(_unit(a), _unit(a, "aragon.inf.1"), {"kind": "leader", "space": a, "id": "isabella"})
    picks = [{"cls": "castile|inf|R", "n": 1}, {"cls": "aragon|inf|R", "n": 1}, {"item": {"kind": "leader", "id": "isabella"}}]
    assert _warned(_chk(gv, a, x, picks), "units together only under a leader who commands both")
    gv["tm_markers"].append({"kind": "leader", "space": a, "id": "ferdinand"})
    picks.append({"item": {"kind": "leader", "id": "ferdinand"}})
    assert not _chk(gv, a, x, picks)["warnings"]


def test_ferdinand_and_the_great_captain_never_add_up():
    a, x = _road()
    gv = _gv(*([_unit(a) for _ in range(13)] + [{"kind": "leader", "space": a, "id": "ferdinand"},
                                               {"kind": "leader", "space": a, "id": "gran_capitan"}]))
    picks = [{"cls": "castile|inf|R", "n": 13}, {"item": {"kind": "leader", "id": "ferdinand"}},
             {"item": {"kind": "leader", "id": "gran_capitan"}}]
    assert _warned(_chk(gv, a, x, picks), "allow 12")


# ── 16.3: naval transport ────────────────────────────────────────────────────

def test_naval_transport_needs_our_ship_in_the_sea_zone():
    gv = _gv(_unit("seville"))
    _set(gv, "jerez", "castile")                                        # Seville a port of the Gulf (16.8)
    _set(gv, "palos", "castile")
    lisbon = "lisbon"                                                  # Portuguese: at war, so it may be entered
    res = _chk(gv, "seville", lisbon, INF)
    assert _warned(res, "no Sea Zone between the two ports")
    gv["tm_markers"].append(_unit("cadiz", "spain.ns", face="S"))
    res = _chk(gv, "seville", lisbon, INF)
    assert not res["warnings"] and res["cost"] == 2 and any("naval transport" in n for n in res["notes"])


def test_naval_transport_carries_five_units_at_most():
    gv = _gv(*([_unit("seville") for _ in range(4)] + [_unit("seville", "castile.cav.2-1", face=None),
                                                       _unit("seville", "castile.cav.2-1", face=None),
                                                       _unit("cadiz", "spain.ns", face="S"),
                                                       {"kind": "leader", "space": "seville", "id": "mendoza"}]))
    _set(gv, "jerez", "castile")                                        # Seville a port of the Gulf (16.8)
    cav = next(q["cls"] for q in E.picks_of(gv, "seville", ["castile"]) if "|cav|" in q["cls"])
    picks = [{"cls": "castile|inf|R", "n": 4}, {"cls": cav, "n": 2}, {"item": {"kind": "leader", "id": "mendoza"}}]
    assert _warned(_chk(gv, "seville", "lisbon", picks), "at most 5")
    picks[1]["n"] = 1
    assert not _chk(gv, "seville", "lisbon", picks)["warnings"]


def test_naval_transport_never_ends_in_a_port_with_enemy_ships():
    gv = _gv(_unit("seville"), _unit("cadiz", "spain.ns", face="S"), _unit("lisbon", "portugal.ns", face="S"))
    assert _warned(_chk(gv, "seville", "lisbon", INF), "enemy naval units")


def test_the_castilian_move_to_the_canaries_needs_no_ship():
    gv = _gv(_unit("seville"))
    _set(gv, "jerez", "castile")                                        # Seville a port of the Gulf (16.8)
    _set(gv, "lanzarote", "castile")
    res = _chk(gv, "seville", "lanzarote", INF)
    assert not res["warnings"] and res["cost"] == 4
    _set(gv, "jerez", "beltranejos")                                  # without Jerez, Seville is not on the Gulf (16.8)
    assert _chk(gv, "seville", "lanzarote", INF)["warnings"]


# ── 16.1: naval moves ────────────────────────────────────────────────────────

NS = [{"cls": "spain|ns|S", "n": 1}]


def test_ships_go_to_an_adjacent_sea_zone_or_port():
    gv = _gv(_unit("seville", "spain.ns", face="S"))
    _set(gv, "jerez", "castile")                                        # Seville a port of the Gulf (16.8)
    assert not _chk(gv, "seville", "cadiz", NS)["warnings"]
    assert _warned(_chk(gv, "seville", "alboran", NS), "not adjacent")
    gv = _gv(_unit("cadiz", "spain.ns", face="S"))
    assert not _chk(gv, "cadiz", "portuguese", NS)["warnings"]
    assert _warned(_chk(gv, "cadiz", "lion", NS), "not adjacent")


def test_the_strait_of_gibraltar():
    gv = _gv(_unit("cadiz", "spain.ns", face="S"))
    assert not _chk(gv, "cadiz", "alboran", NS)["warnings"]           # Castile holds Gibraltar
    _set(gv, "gibraltar", "portugal")                                  # Tangier: North Africa; Ceuta, Gibraltar: Portugal
    assert _warned(_chk(gv, "cadiz", "alboran", NS), "Tangier, Ceuta, Gibraltar")


def test_another_players_port_only_to_attack_its_ships():
    gv = _gv(_unit("cadiz", "spain.ns", face="S"))
    assert _warned(_chk(gv, "cadiz", "lisbon", NS), "another player's port")
    gv["tm_markers"].append(_unit("lisbon", "portugal.ns", face="S"))
    assert not _chk(gv, "cadiz", "lisbon", NS)["warnings"]


def test_naval_leaders_go_with_their_ships():
    gv = _gv(_unit("lisbon", "portugal.ns", face="S"), {"kind": "leader", "space": "lisbon", "id": "a_leon"})
    lead = [{"item": {"kind": "leader", "id": "a_leon"}}]
    assert _warned(_chk(gv, "lisbon", "portuguese", lead), "only with a naval unit")
    pns = [{"cls": "portugal|ns|S", "n": 1}]
    assert _warned(_chk(gv, "lisbon", "portuguese", pns), "would stay alone")
    assert not _chk(gv, "lisbon", "portuguese", pns + lead)["warnings"]


# ── what is not checked ──────────────────────────────────────────────────────

def test_boxes_and_the_exploration_map_are_not_checked():
    gv = _gv(_unit("seville"))
    assert _chk(gv, "seville", "built_naos", INF) == {"warnings": [], "notes": [], "cost": None, "hard": []}
    assert _chk(gv, "seville", "ocean_1", NS)["warnings"] == []


def test_the_action_phase_only():
    gv = _board()
    assert C.action_phase(gv, 1)
    assert not C.action_phase(dict(gv, tm_spring={"turn": 1, "stage": "troops"}), 1)
    assert C.action_phase(dict(gv, tm_spring={"turn": 1, "stage": "done"}), 1)
    assert not C.action_phase(dict(gv, tm_winter_started_turn=1), 1)
    assert C.action_phase(dict(gv, tm_winter_started_turn=1), 2)


# ── the route: the journal and the Problems list ─────────────────────────────

def test_the_route_warns_records_and_moves(new_game, admin_api, player_api, db):
    from app.castle import models as cm
    from tests.conftest import FACTIONS
    g = new_game("tm")
    gid = g["id"]
    gv = admin_api("GET", f"/games/{gid}").json()["game_variables"]
    ms = gv["tm_markers"]
    a, x = _road()
    far = next(s for s, sp in D["spaces"].items() if s not in E.neighbours(a) and s != a and not sp.get("ports")
               and E.board({"tm_markers": ms}, 1).controller(s) == "castile"
               and not any(m.get("space") == s and m.get("kind") in ("unit", "leader") for m in ms))
    ms = [m for m in ms if not (m.get("space") == a and m.get("kind") in ("unit", "leader"))] + [_unit(a)]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": ms}})
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_rules": {"engagement": True, "enforce": False}}})   # not about enforcement
    spain = player_api(f"p{FACTIONS['tm'].index('spain') + 1}")
    r = spain("POST", f"/games/{gid}/tm/move", json={"from": a, "to": far, "picks": INF}, params={"faction": "spain"}).json()
    assert r["warnings"] and "not adjacent" in r["warnings"][0]
    assert any(m.get("space") == far and m.get("ctype") == "castile.inf.1"
               for m in admin_api("GET", f"/games/{gid}").json()["game_variables"]["tm_markers"])   # made all the same
    log = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_move").one().action_data
    assert log["warnings"] == r["warnings"]
    ev = db.query(cm.CastleClientEvent).filter_by(game_id=gid, kind="rule_warning").all()
    assert len(ev) == 1 and ev[0].message.startswith("Move: ")
    # the moderator moving it back, by hand: nothing checked
    back = admin_api("POST", f"/games/{gid}/tm/move", json={"from": far, "to": a, "picks": INF}).json()
    assert not back.get("warnings")


# ── 2.4, 20.1: the Strait of Gibraltar ───────────────────────────────────────

def test_castile_and_the_nasrids_fight_in_gibraltar_without_a_war():
    gv = _gv(_unit("sohail", "nasrid.inf.1"), _unit("gibraltar"))
    nas = [{"cls": "nasrid|inf|R", "n": 1}]
    assert not _chk(gv, "sohail", "gibraltar", nas)["warnings"]      # Castilian, Castilians inside: still open
    gv = _gv(_unit("jerez"))
    _set(gv, "gibraltar", "nasrid")
    assert not _chk(gv, "jerez", "gibraltar", INF)["warnings"]
    gv = _gv(_unit("tangier", "north_africa.inf.1"))
    _set(gv, "tangier", "north_africa")
    res = _chk(gv, "tangier", "gibraltar", [{"cls": "north_africa|inf|R", "n": 1}])
    assert any("North African units may not enter Gibraltar" in w for w in res["warnings"])


def test_the_strait_passes_need_a_friendly_end():
    gv = _gv(_unit("gibraltar"))
    _set(gv, "ceuta", "north_africa")
    assert not _warned(_chk(gv, "gibraltar", "ceuta", INF), "Strait of Gibraltar")   # Gibraltar is ours: one end friendly
    _set(gv, "gibraltar", "nasrid")                                   # now neither end is
    assert _warned(_chk(gv, "gibraltar", "ceuta", INF), "Strait of Gibraltar")


def test_south_to_north_is_a_normal_connection_for_the_muslim_who_holds_gibraltar():
    gv = _gv(_unit("tangier", "nasrid.inf.1"))
    _set(gv, "gibraltar", "nasrid")
    res = _chk(gv, "tangier", "gibraltar", [{"cls": "nasrid|inf|R", "n": 1}])
    assert res["cost"] == 1 and not any("pass" in n for n in res["notes"])
    gv = _gv(_unit("gibraltar", "nasrid.inf.1"))
    _set(gv, "gibraltar", "nasrid")
    assert _chk(gv, "gibraltar", "tangier", [{"cls": "nasrid|inf|R", "n": 1}])["cost"] == 2   # not north to south


# ── 20.4, 20.8: the wars that never end ──────────────────────────────────────

def test_the_beltranejos_and_catalonia_are_locked_in_their_wars():
    gv = _board()
    assert E.at_war(gv, "beltranejos", "castile") and E.at_war(gv, "castile", "beltranejos")
    assert E.at_war(gv, "catalonia", "aragon") and E.at_war(gv, "aragon", "catalonia")
    # one Spain: Aragon and Castile are both at war with both (the owner's ruling, 24 November 2026)
    assert E.at_war(gv, "beltranejos", "aragon") and E.at_war(gv, "catalonia", "castile")
    # so a Beltranejo formation entering Castilian troops opens the 13.1 sequence (it did not before)
    a, x = _road()
    gv = _gv(_unit(a, "beltranejos.inf.2", v=1, face="R"), _unit(x))
    _set(gv, a, "beltranejos")
    picks = [q for q in E.picks_of(gv, a, ["beltranejos"]) if q.get("cls")]
    assert E.needs_sequence(gv, 1, a, x, picks)
    assert not _chk(gv, a, x, picks)["warnings"]



def test_seville_and_jerez():
    gv = _gv(_unit("seville", "spain.ns", face="S"))
    assert _warned(_chk(gv, "seville", "cadiz", NS), "control Jerez, or the player who controls it")    # the Beltranejos hold Jerez
    _set(gv, "jerez", "castile")
    assert not _chk(gv, "seville", "cadiz", NS)["warnings"]
    gv = _gv(_unit("seville"), _unit("cadiz", "spain.ns", face="S"))
    assert _warned(_chk(gv, "seville", "lisbon", INF), "no Sea Zone between the two ports")   # no transport without Jerez
    _set(gv, "jerez", "castile")
    assert not _chk(gv, "seville", "lisbon", INF)["warnings"]


# ── passage asked and granted (2.4, 16.8; the owner's request of 14 Dec 2026) ──

def test_passage_through_the_strait_is_asked_and_granted():
    from app.castle.games.tm import passage as PS
    gv = _gv(_unit("cadiz", "spain.ns", face="S"))
    _set(gv, "gibraltar", "portugal")
    assert _warned(_chk(gv, "cadiz", "alboran", NS), "ask for passage")
    who = PS.holders(gv, 1, "spain", "gibraltar")
    assert "portugal" in who and "spain" not in who
    r = PS.ask(gv, 1, "spain", "gibraltar")
    try:
        PS.answer(gv, 1, r["id"], "france", True)
        raise AssertionError("France holds none of the three")
    except PS.Refused:
        pass
    others = [h for h in who if h != "portugal"]
    PS.answer(gv, 1, r["id"], "portugal", False)
    assert PS.state(gv, 1)["requests"][0]["status"] == ("open" if others else "refused")
    r2 = PS.ask(gv, 1, "spain", "gibraltar") if not others else r
    if not others:
        PS.answer(gv, 1, r2["id"], "portugal", True)
    else:
        PS.answer(gv, 1, r["id"], others[0], True)
    assert PS.granted(gv, 1, "spain", "gibraltar")
    assert not _chk(gv, "cadiz", "alboran", NS)["warnings"]
    assert not PS.granted(gv, 2, "spain", "gibraltar")                  # for the turn only


def test_the_guadalquivir_opens_when_whoever_holds_jerez_says_yes():
    """16.8, the owner's ruling of 28 Dec 2026: its holder is asked, an ally or not; an ally must say yes too."""
    from app.castle.games.tm import passage as PS
    gv = _gv(_unit("seville", "spain.ns", face="S"))
    r = PS.ask(gv, 1, "spain", "jerez")                                  # the Beltranejos hold it: Portugal answers
    assert r["holders"] == ["portugal"]
    assert _warned(_chk(gv, "seville", "cadiz", NS), "control Jerez")
    PS.answer(gv, 1, r["id"], "portugal", True)
    assert not _chk(gv, "seville", "cadiz", NS)["warnings"]


def test_passage_route(new_game, player_api, db):
    from app.castle import models as cm
    gid = new_game("tm")["id"]
    game = db.get(cm.CastleGame, gid)
    gv = copy.deepcopy(dict(game.game_variables))
    for k in ("gibraltar", "ceuta", "tangier"):
        _set(gv, k, "portugal")
    game.game_variables = gv
    db.commit()
    sp, pt = player_api("p3"), player_api("p2")
    r = sp("POST", f"/games/{gid}/tm/passage", params={"faction": "spain"}, json={"action": "ask", "passage": "gibraltar"}).json()
    rid = r["request"]["id"]
    assert sp("POST", f"/games/{gid}/tm/passage", params={"faction": "spain"},
              json={"action": "answer", "id": rid, "yes": True}, ok=False).status_code == 400
    r = pt("POST", f"/games/{gid}/tm/passage", params={"faction": "portugal"}, json={"action": "answer", "id": rid, "yes": True}).json()
    assert r["request"]["status"] == "granted"
    rows = [x.action_type for x in db.query(cm.CastleActionLog).filter_by(game_id=gid).order_by(cm.CastleActionLog.id) if x.action_type.startswith("tm_passage")]
    assert rows == ["tm_passage_asked", "tm_passage_answered"]


def test_no_passage_asked_by_who_holds_it():
    from app.castle.games.tm import passage as PS
    gv = _gv()
    _set(gv, "gibraltar", "castile")
    try:
        PS.ask(gv, 1, "spain", "gibraltar")
        raise AssertionError("Castile holds Gibraltar")
    except PS.Refused as e:
        assert "need no passage" in str(e)


# ── 13.1 is preceptive (the owner's ruling of 15 Dec 2026), with its special cases ──

def test_the_diplomatic_states_of_13_1_refuse_the_move():
    a, x = _road()
    gv = _gv(_unit(a))
    _set(gv, x, "nasrid")                                             # neither at war nor allied: refused
    assert any("neither at war nor allied" in w for w in _chk(gv, a, x, INF)["hard"])
    gv = _gv(_unit(a), _unit(x, "north_africa.inf.1"))                # their units inside: refused
    assert any("neither at war nor allied" in w for w in _chk(gv, a, x, INF)["hard"])


def test_one_spain_and_the_locked_wars_are_open():
    a, x = _road()
    gv = _gv(_unit(a), _unit(x, "aragon.inf.1"))
    _set(gv, x, "aragon")                                             # one Spain: Aragon is the same player
    assert not _chk(gv, a, x, INF)["hard"]
    for locked in ("beltranejos", "catalonia"):                       # locked into their wars with Castile (20.4, 20.8)
        gv = _gv(_unit(a), _unit(x, f"{locked}.inf.1"))
        _set(gv, x, locked)
        assert not _chk(gv, a, x, INF)["hard"], locked


def test_the_rise_of_france_makes_the_papal_spaces_allied():
    from app.castle.games.tm import spring as SP
    a, x = _road()
    gv = _gv(_unit(a, "france.inf.1"), _unit(x, "papacy.reg.2-1", face=None))
    _set(gv, a, "france")
    _set(gv, x, "papacy")
    fr = [{"cls": "france|inf|R", "n": 1}]
    assert _chk(gv, a, x, fr)["hard"]                     # without the card: neither at war nor allied
    gv[SP.RISE] = {"turn": 1}                                         # TM-010 this turn
    assert not _chk(gv, a, x, fr)["hard"]


def test_a_squadron_never_goes_overland_with_a_land_formation():
    """The audit of 16 Dec 2026: a Spanish squadron in Seville went to Trujillo with
    the land units beside it, and the move into the enemy opened no battle."""
    gv = _gv(_unit("seville"), _unit("seville", "spain.ns", 1, "S"))
    picks = INF + [{"cls": "spain|ns|S", "n": 1}]
    res = _chk(gv, "seville", "trujillo", picks)
    assert _warned(res, "naval and land units move apart") and res["hard"]
    assert not _warned(_chk(gv, "seville", "trujillo", INF), "move apart")


# ── the destinations the map lights up (movecheck.targets, 21 Dec 2026) ──────

def test_targets_are_the_neighbours_with_their_cp_and_the_refusals_named():
    a, b = _road()
    gv = _gv(_unit(a))
    ts = {t["to"]: t for t in C.targets(gv, 1, a, INF)}
    assert set(E.neighbours(a)) <= set(ts)                  # every neighbour, lit or with its reason
    assert ts[b]["why"] is None and ts[b]["cost"] == 1
    for to, t in ts.items():                                 # the same verdict as the move's own check
        if not t["transport"]:
            res = _chk(gv, a, to, INF)
            assert bool(t["why"]) == bool(res["hard"]) or t["why"]
    for x, y, k in D["edges"]:
        if k == "pass" and a in (x, y):
            other = y if x == a else x
            if not ts[other]["why"]:
                assert ts[other]["cost"] == 2                # 13.1: over a pass, 2 CP
    assert C.targets(gv, 1, "built_naos", INF) == []         # a box: nothing to light up
    assert C.targets(gv, 1, a, []) == []


def test_targets_for_a_squadron_are_its_ports_seas_only():
    port = next(s for s, x in D["spaces"].items() if x.get("ports") and E.board(_board(), 1).controller(s) == "castile")
    gv = _gv({"kind": "unit", "space": port, "ctype": "castile.ns.1", "v": 1})
    ts = C.targets(gv, 1, port, [{"cls": "castile|ns|", "n": 1}])
    assert {t["to"] for t in ts} == set(D["spaces"][port]["ports"])


def test_targets_say_what_a_move_starts_battle_siege_or_nothing():
    """Combat from the map (21 Dec 2026): each legal destination says whether the move
    starts a battle, a siege or nothing, with the same tests the move's sequence uses."""
    a, x = _road()
    gv = _gv(_unit(a))
    t = {t["to"]: t for t in C.targets(gv, 1, a, INF)}[x]
    assert "fight" not in t                                           # our own space: nothing happens
    _set(gv, x, "portugal")                                           # at war with Castile
    gv["tm_markers"].append(_unit(x, "portugal.inf.1"))
    t = {t["to"]: t for t in C.targets(gv, 1, a, INF)}[x]
    assert t["why"] is None and t["fight"]["kind"] == "battle" and t["fight"]["against"] == ["Portugal"]
    assert E.needs_sequence(gv, 1, a, x, INF)                          # the move itself opens the sequence
    fort = next((s for s in E.neighbours(a) if E.fortified(gv, s) and s != x), None)
    if fort:
        g2 = _gv(_unit(a))
        _set(g2, fort, "portugal")
        f = {t["to"]: t for t in C.targets(g2, 1, a, INF)}[fort]
        if not f["why"]:
            assert f["fight"]["kind"] == "siege" and SG.besiegeable(g2, 1, fort, ["castile"])


def test_castile_and_the_nasrids_fight_in_gibraltar_without_a_war():
    """20.1 (staging, 22 Dec 2026): a Nasrid stack moved from Sohail into a Gibraltar full of
    Castilians, and no battle started, because every test asked for a war. Now the move
    opens the sequence and the battle has its defenders; an empty Gibraltar is besieged."""
    gv = _gv(_unit("sohail", "nasrid.inf.1", 4), _unit("gibraltar", "castile.inf.1", 3))
    assert not E.at_war(gv, "castile", "nasrid")                       # turn 1: no war between them
    picks = [{"cls": "nasrid|inf|R", "n": 4}]
    assert not _chk(gv, "sohail", "gibraltar", picks)["hard"]           # the move itself was always legal
    assert set(E.defenders_in(gv, "gibraltar", ["nasrid"])) == {"castile"}
    assert E.needs_sequence(gv, 1, "sohail", "gibraltar", picks)
    t = {t["to"]: t for t in C.targets(gv, 1, "sohail", picks)}["gibraltar"]
    assert t["fight"]["kind"] == "battle" and t["fight"]["against"] == ["Castile"]
    # only in Gibraltar: elsewhere no war still means no battle
    assert not E.defenders_in(gv, "sohail", ["castile"]) or E.at_war(gv, "castile", "nasrid")
    empty = _gv(_unit("sohail", "nasrid.inf.1", 4))
    assert SG.besiegeable(empty, 1, "gibraltar", ["nasrid"])
    assert not SG.besiegeable(empty, 1, "gibraltar", ["north_africa"])

"""TM sieges: their life on the server (castle/games/tm/sieges.py; Phase 2,
PR 4b step 1; the printed rulebook 15, 15.3, 21.8)."""
import copy

import pytest

from app.castle.games.tm import engagement as E
from app.castle.games.tm import sieges as SG
from tests.test_rules_tm_engagement import D, Fake, _board, _find, _walk


def _siege(gv, sid, outside, inside=None):
    return SG.record(gv, sid, "portugal", ["portugal"], "spain" if inside else None, ["castile"] if inside else [], 1, 0)


def test_entering_an_empty_enemy_fortified_space_besieges_it():
    frm, to, side, other = _find("fortified")
    # an interceptor next to it opens the sequence; it declines; nobody is inside
    gv = _board(portugal=[(frm, 3, None)], castile=[(side, 1, None)])
    port = Fake(gv)
    st = _walk(port, E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t"), {})
    assert st["step"] == "done" and port._gv["tm_sieges"][to]["besieger"] == "portugal"
    assert port._gv["tm_sieges"][to]["defender"] is None and port.logged("tm_siege_start")


def test_a_siege_holds_while_the_besiegers_outnumber_those_inside():
    frm, to, side, other = _find("fortified")
    gv = _siege(_board(portugal=[(to, 4, None)], castile=[(to, 3, None)]), to, 4, 3)
    new, ev = SG.check(gv, 1)
    assert ev == [] and to in new["tm_sieges"]


def test_broken_when_they_no_longer_outnumber_them_and_the_besiegers_retreat():
    frm, to, side, other = _find("fortified")
    gv = _siege(_board(portugal=[(to, 3, None)], castile=[(to, 3, None)]), to, 3, 3)
    from app.castle import deck_engine as de
    dests = SG.retreat_spaces(gv, 1, to, ["portugal"])
    new, ev = SG.check(gv, 1)
    assert ev[0]["result"] == "broken" and to not in new["tm_sieges"]
    if len(dests) > 1:
        assert ev[0]["choose"] and new["tm_siege_retreats"][0]["destinations"] == dests
        new2, how = SG.retreat(new, 1, to, "portugal", dests[0])
        assert E.n_units(E.land_at(new2, dests[0])["portugal"]["units"]) == 3 and not new2["tm_siege_retreats"]
        with pytest.raises(E.Refused):
            SG.retreat(new2, 1, to, "portugal", dests[0])
    elif dests:
        assert ev[0]["to"]
    else:
        assert ev[0]["eliminated"]


def test_with_no_legal_space_the_besiegers_are_eliminated_and_their_leaders_captured():
    frm, to, side, other = _find("fortified")
    gv = _siege(_board(portugal=[(to, 2, None)], castile=[(to, 2, None)]
                       + [(s, 1, None) for s in E.neighbours(to)]), to, 2, 2)
    lid = next(i for i, l in D["leaders"].items() if l.get("power") == "portugal" and not l.get("naval"))
    gv["tm_markers"].append({"kind": "leader", "space": to, "id": lid})
    assert SG.retreat_spaces(gv, 1, to, ["portugal"]) == []                 # Castilians all round
    new, ev = SG.check(gv, 1)
    assert ev[0]["eliminated"] and "portugal" not in {q for q, f in E.land_at(new, to).items() if f["units"]}
    assert next(m for m in new["tm_markers"] if m.get("id") == lid)["space"] == "dungeon.spain"


def test_lifted_when_the_besiegers_leave_and_taken_when_the_space_changes_hands():
    frm, to, side, other = _find("fortified")
    gv = _siege(_board(castile=[(to, 2, None)]), to, 0, 2)
    new, ev = SG.check(gv, 1)
    assert ev[0]["result"] == "lifted" and not new["tm_sieges"]
    gv = _siege(_board(portugal=[(to, 2, None)]), to, 2)
    from app.castle import deck_engine as de
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), to, "portugal")
    new, ev = SG.check(gv, 1)
    assert ev[0]["result"] == "taken" and not new["tm_sieges"]


def test_winter_ends_the_sieges_but_on_the_canary_islands():
    canary = next(s for s, sp in D["spaces"].items() if sp.get("zone") == "Canarias" and sp.get("type") == "fortified")
    frm, to, side, other = _find("fortified")
    gv = _siege(_siege(_siege(_board(), to, 2), canary, 2), "atella", 2)
    new, ended = SG.winter(gv)
    assert sorted(new["tm_sieges"]) == sorted([canary, "atella"]) and ended       # 18.5: they may stay there


def test_the_route_besieges_an_empty_space(new_game, admin_api, db):
    from app.castle import models as cm
    base = copy.deepcopy(D["initial"])
    pick = None
    for to, sp in sorted(D["spaces"].items()):
        if sp.get("type") not in ("fortified", "key"):
            continue
        ms = [m for m in base if not (m.get("space") == to and m.get("kind") in ("unit", "leader"))]
        gv = {"tm_board": True, "tm_markers": ms}
        if E.board(gv, 1).controller(to) != "castile":
            continue
        for frm in E.neighbours(to, passes=False):
            gv2 = {"tm_board": True, "tm_markers": ms + [{"kind": "unit", "space": frm, "ctype": "portugal.inf.1", "v": 1, "face": "R"}]}
            if not E.needs_sequence(gv2, 1, frm, to, [{"cls": "portugal|inf|R", "n": 1}]):
                pick = (frm, to, gv2)
                break
        if pick:
            break
    assert pick, "no such place on the map"
    frm, to, gv = pick
    g = new_game("tm")
    gid = g["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": gv})
    r = admin_api("POST", f"/games/{gid}/tm/move", json={"from": frm, "to": to, "picks": [{"cls": "portugal|inf|R", "n": 1}]}).json()
    assert r.get("siege")
    db.expire_all()
    siege = db.get(cm.CastleGame, gid).game_variables["tm_sieges"][to]
    assert siege["besieger"] == "portugal" and siege["defender"] is None and siege["since_impulse"] == 0
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_siege_start").count() == 1
    # the Portuguese leave: the siege is lifted at once (the recount after every write)
    admin_api("POST", f"/games/{gid}/tm/move", json={"from": to, "to": frm, "picks": [{"cls": "portugal|inf|R", "n": 1}]})
    db.expire_all()
    assert to not in (db.get(cm.CastleGame, gid).game_variables.get("tm_sieges") or {})
    ends = [e.action_data for e in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_siege_end").order_by(cm.CastleActionLog.id)]
    assert ends and ends[0]["result"] == "lifted"


def test_an_empty_siege_garrisoned_later_counts_those_who_came_in():
    """Found in the browser, 23 November 2026: a siege begun on an empty
    fortification never broke when an event put defenders inside, because
    "inside" was the list kept at the start (nobody)."""
    frm, to, side, other = _find("fortified")
    gv = _siege(_board(portugal=[(to, 2, None)]), to, 2)                    # empty: defender None
    assert gv["tm_sieges"][to]["def_powers"] == []
    gv["tm_markers"] += [{"kind": "unit", "space": to, "ctype": "castile.inf.1", "v": 1, "face": "M"} for _ in range(3)]
    new, ev = SG.check(gv, 1)
    assert ev and ev[0]["result"] == "broken" and ev[0]["inside"] == 3


def test_an_allied_minor_s_units_there_besiege_with_their_ally_never_inside():
    """12 Dec 2026 (Ragusa: the Venetians who came with the Muslim): an allied
    minor's units in the besieged space count with the besiegers, never as defenders."""
    frm, to, side, other = _find("fortified")
    gv = _siege(_board(portugal=[(to, 2, None)], castile=[(to, 3, None)]), to, 2, 3)
    gv["tm_markers"] += [{"kind": "unit", "space": to, "ctype": "venice.reg.1w", "v": 1, "face": "R"} for _ in range(2)]
    gv["tm_minors"] = {"venice": {"control": "portugal"}}
    assert SG.inside_powers(gv, to, ["portugal"]) == ["castile"]           # not inside, whichever way it is asked
    assert SG.besieging_allies(gv, to, ["portugal"]) == ["venice"]
    new, ev = SG.check(gv, 1)
    assert ev == [] and new["tm_sieges"][to]["powers"] == ["portugal", "venice"]   # 4 outside against 3: it holds
    gv["tm_minors"] = {"venice": {"control": None}}                         # not allied: no help
    new, ev = SG.check(gv, 1)
    assert ev and ev[0]["result"] == "broken"


def _ragusa(with_independents=True):
    gv = _board(north_africa=[("ragusa", 3, None)])
    gv["tm_markers"] += [{"kind": "unit", "space": "ragusa", "ctype": "north_africa.inf.1", "v": 1, "face": "M"},
                         {"kind": "unit", "space": "ragusa", "ctype": "venice.reg.1w", "v": 1, "face": "R"}]
    if with_independents:
        gv["tm_markers"].append({"kind": "unit", "space": "ragusa", "ctype": "independent.reg.2-1", "v": 2})
    gv["tm_minors"] = {"venice": {"control": "north_africa"}}
    return gv


def test_ragusa_is_independent_and_its_siege_begins_with_the_allied_venetians():
    """The staging report of 13 Dec 2026: the Muslim and the Venetians in Ragusa with its
    garrison and no siege; Begin siege refused it (Ragusa's home was not read as independent)."""
    from app.castle.games.tm import assault as A
    gv = _ragusa()
    assert SG.besiegeable(gv, 1, "ragusa", ["north_africa"])
    new, res = SG.begin(gv, 1, "ragusa", "muslim")
    sg = new["tm_sieges"]["ragusa"]
    assert sg["powers"] == ["north_africa", "venice"] and sg["def_powers"] == ["independent"] and res["inside"] == 2
    new2, ev = SG.check(new, 1)
    assert ev == [] and new2["tm_sieges"]["ragusa"]["powers"] == ["north_africa", "venice"]   # not "taken" by a minor's friendship
    port = Fake(new2, dice=[6] * 40)
    port.impulses = lambda p: 3
    st = A.start(port, "ragusa", E.picks_of(new2, "ragusa", sg["powers"]), "muslim")
    assert st["battle"]["att"]["powers"] == ["north_africa", "venice"] and st["battle"]["def"]["powers"] == ["independent"]


def test_a_move_into_ragusa_lays_its_siege():
    nb = E.neighbours("ragusa")[0]
    gv = _board(north_africa=[(nb, 4, None)])
    gv["tm_markers"].append({"kind": "unit", "space": "ragusa", "ctype": "independent.reg.2-1", "v": 2})
    port = Fake(gv, dice=[1] * 40)
    port.impulses = lambda p: 3
    _walk(port, E.start(port, nb, "ragusa", E.picks_of(gv, nb, ["north_africa"]), by="t"), {})
    assert port._gv["tm_sieges"]["ragusa"]["besieger"] == "muslim"


def test_the_muslim_chooses_the_losses_among_his_and_the_venetians():
    """Georgios's report of 13 Dec 2026: the Venetian regular was taken by itself; the
    powers of one player (an allied minor's with its ally's) are one pool he chooses from."""
    from app.castle.games.tm import assault as A
    from app.castle.games.tm import battle as B
    gv = _ragusa()
    assert B.player_groups(gv, ["north_africa", "venice", "independent"]) == {"muslim": ["north_africa", "venice"], "independent": ["independent"]}
    new, _res = SG.begin(gv, 1, "ragusa", "muslim")
    port = Fake(new, dice=[6] * 6 + [4, 4, 1] + [1] * 20)       # the independents hit once
    port.impulses = lambda p: 3
    st = A.start(port, "ragusa", E.picks_of(new, "ragusa", new["tm_sieges"]["ragusa"]["powers"]), "muslim")
    _walk(port, E.state(port._gv), {"losses": lambda st: ("losses", {"picks": []})}, stop=("a_losses",))
    st = E.state(port._gv)
    assert st and st["step"] == "a_losses" and st["waiting"] == ["muslim"]
    avail = {p["cls"].split("|")[0] for p in st["pending"]["avail"] if p.get("cls")}
    assert avail == {"north_africa", "venice"}                         # he chooses among both

"""What ordinary wars, their peace and the End Phase still left to the table, now asked and done by
the server (28 December 2026: castle/games/ie/war_settle.py, war_extra.py, militarism.py): the
alliance shift (14.2.1), the counter an alliance needs (4.2), the award of a treaty's gains (16.2.5),
a negotiated peace's own options (16.1.4), the free moves after a war (17.0), the attacker's
surrender refused (15.5), the units of a knocked-out power's allies (15.6), the opening battles and
the UK's free naval move (15.1, 33.2), the joint naval operation (15.2.2), the space of several flags
(4.7.1), Militarism's army step (20.1), the Ottomans' Arab reserves (33.6) and Istanbul with no
holder (3.4.1). A game without the switches goes on as before."""
import copy

import pytest

from app.castle.games.ie import build as B
from app.castle.games.ie.actions import Ctx
from app.castle.games.ie import end_steps as ES
from app.castle.games.ie import loc as LOC
from app.castle.games.ie import militarism as MIL
from app.castle.games.ie import passage as PASS
from app.castle.games.ie import war as W
from app.castle.games.ie import war_settle as SET
from app.castle.games.ie.control import Control, capital
from app.castle.games.ie.relations import relations
from tests import test_ie_war as TW
from tests import test_ie_war_moves as TM
from tests.seeding import IE_WARN

IE_RULES = IE_WARN
POWERS = TM.POWERS
AUTO = ["end", "move", "war", "map", "nat", "hand"]


@pytest.fixture(autouse=True)
def _players(player_api):
    TM._PLAYER["f"] = player_api


_pl, _gv, _act, _edit, _at, _set = TM._pl, TM._gv, TM._act, TM._edit, TM._at, TM._set


def _staged(ms, stage="preparation", step="shift", auto=("war", "hand"), **war):
    w = {"attacker": "germany", "n": 1, "id": 1, "defender": "france", "aim": "conquest", "targets": ["alsace_lorraine"],
         "stage": stage, "step": step, "sides": {"attacker": ["germany"], "defender": ["france"]},
         "primary": {"attacker": "germany", "defender": "france"}, "cards": {}, "joined": {}}
    w.update(war)
    return TW._gv(ms, w, ie_auto=list(auto))


def _pend(eng, kind):
    return [c for c in eng.st.get("pending") or [] if c["kind"] == kind]


def _text(eng):
    return " | ".join(x[1] for x in eng.lines)


# ── 14.2.1: who shifts ───────────────────────────────────────────────────────

def test_the_joiners_never_shift_and_balance_of_power_shifts_only_the_power_named():
    joined = {"sides": {"attacker": ["germany"], "defender": ["france", "russia"]}, "joined": {"russia": "defender"}}
    assert SET.shifters(TW._eng(_staged(TW._ms(), **joined))) == ["france"]
    # a minor attacked, aided by the UK, with Balance of Power in: nobody; without it, the UK
    minor = {"defender": "belgium", "sides": {"attacker": ["germany"], "defender": ["belgium", "uk"]},
             "primary": {"attacker": "germany", "defender": "uk"}}
    assert SET.shifters(TW._eng(_staged(TW._ms(), **minor))) == ["uk"]
    assert SET.shifters(TW._eng(_staged(TW._ms(), balance={"by": "uk", "in": True}, **minor))) == []
    assert SET.shifters(TW._eng(_staged(TW._ms(), balance={"by": "uk", "in": True}, **joined))) == ["france"]


# ── 13.4.1, 13.4.2: no Alliance Step for a power that fights alone ───────────

def test_a_minor_that_nobody_aids_or_its_ally_abandons_goes_to_the_budgets_at_once():
    """Germany and its ally Austria on the same side of the track: a call would be asked otherwise."""
    alone = {"defender": "belgium", "sides": {"attacker": ["germany"], "defender": ["belgium"]},
             "primary": {"attacker": "germany", "defender": None}, "aid_queue": [], "targets": []}

    def go(auto=("war", "hand"), **more):
        ms = [dict(m, box="alliance.ta_committed", space="alliance.ta_committed") if m.get("type") in
              ("germany_alliance", "austria_alliance") else m for m in TW._ms()]
        eng = TW._eng(_staged(ms, "declared", "aid", auto=auto, **{**copy.deepcopy(alone), **more}))
        eng.run()
        return eng
    for more in ({}, {"defend_asked": True}):
        eng = go(**more)
        assert not _pend(eng, "war_call") and not eng.w.get("called_attacker") and "no Alliance Step" in _text(eng)
    italy = go(defender="italy", sides={"attacker": ["germany"], "defender": ["italy"]})
    assert not _pend(italy, "war_call") and italy.w.get("shifted") and "Italy" in _text(italy)     # 8.2: by a die
    assert "no Alliance Step" not in _text(go(auto=("war",)))               # a game without the switch, as before
    assert "no Alliance Step" not in _text(go(open_join=True))              # Aux Armes lets the neutrals in
    aided = go(sides={"attacker": ["germany"], "defender": ["uk", "belgium"]},
               primary={"attacker": "germany", "defender": "uk"})
    assert "no Alliance Step" not in _text(aided)


# ── 4.2: no counter left ─────────────────────────────────────────────────────

def test_an_alliance_with_no_counter_left_asks_which_one_comes_off_the_board():
    ms = [m for m in TW._ms() if m.get("type") != "france_dipl"]
    spaces = ["serbia", "greece", "romania", "denmark", "netherlands"]
    ms += [{"kind": "piece", "type": "france_dipl", "space": s} for s in spaces]
    eng = TW._eng(_staged(ms))
    assert "which of its counters" in SET.need_marker(eng, "france", "belgium", "belgium")
    eng.run()
    [c] = _pend(eng, "war_marker")
    assert c["who"] == "france" and {o["id"] for o in c["options"]} == set(spaces)
    text = eng.answer(c, ["greece"], None)
    assert "Belgium" in text and not _pend(eng, "war_marker")
    mine = {m["space"]: m.get("face") for m in eng.ms if m.get("type") == "france_dipl"}
    assert "greece" not in mine and mine["belgium"] == 1 and len(mine) == 5


# ── 16.2.5: what is gained goes to an ally ───────────────────────────────────

def _peace(ms, winner="attacker", auto=("war", "hand"), **war):
    return _staged(ms, "peace", "award", auto=auto, sides={"attacker": ["germany", "austria"], "defender": ["france"]},
                   peace={"victory": {"type": "major", "winner": winner, "options": 2}, **war.pop("peace", {})}, **war)


def test_a_realignment_never_uses_a_sixth_counter():
    """16.2.2 and 4.2 (found by the bot): the loser's ally goes to a winner with its five counters down."""
    spaces = ["serbia", "romania", "denmark", "netherlands", "belgium"]
    ms = [m for m in TW._ms() if m.get("type") != "germany_dipl"]
    ms += [{"kind": "piece", "type": "germany_dipl", "space": s} for s in spaces]
    ms += [{"kind": "piece", "type": "france_dipl", "space": "greece", "face": 1}]
    eng = TW._eng(_peace(ms))
    text = eng._apply_treaty({"data": {"side": "attacker", "loser": "france"}}, ["realign:greece"])
    assert "Greece now allied to Germany" in text and "which of its counters" in text
    assert SET.ask_marker(eng)
    [c] = _pend(eng, "war_marker")
    eng.answer(c, ["serbia"], None)
    mine = {m["space"]: m.get("face") for m in eng.ms if m.get("type") == "germany_dipl"}
    assert len(mine) == 5 and mine["greece"] == 1 and "serbia" not in mine
    assert not [m for m in eng.ms if m.get("type") == "france_dipl" and m["space"] == "greece"]


def test_the_winner_may_award_a_gain_to_an_ally():
    gv = _peace(TW._ms({"kind": "piece", "type": "germany_infl", "space": "alsace_lorraine", "face": 1}),
                peace={"gains": [{"by": "germany", "side": "attacker", "space": "alsace_lorraine", "card": False}]})
    eng = TW._eng(gv)
    assert SET.award(eng) is False
    [c] = _pend(eng, "war_award")
    assert c["default"] == ["keep"] and "alsace_lorraine:austria" in [o["id"] for o in c["options"]]
    eng.answer(c, ["alsace_lorraine:austria"], None)
    assert Control(eng.ms).controller("alsace_lorraine") == "austria"
    assert SET.award(eng) is True                                            # nothing left to give


# ── 17.0: the free moves, the winner's side first ────────────────────────────

def test_the_free_moves_go_the_winners_first_and_only_with_the_switch():
    eng = TW._eng(_staged(TW._ms(), "peace", "free", sides={"attacker": ["germany", "austria"], "defender": ["france"]},
                          peace={"victory": {"type": "normal", "winner": "defender"}}))
    assert SET.free_order(eng) == ["france", "germany", "austria"]
    assert SET.free_step(eng) is False and eng.w["free"]["who"] == "france"
    assert SET.free_turn(eng.st, "france") and not SET.free_turn(eng.st, "germany")
    old = TW._eng(_staged(TW._ms(), "peace", "free", auto=("war",)))
    assert old._free() is True and not old.st.get("pending")                 # a game without "hand" in ie_auto
    assert old._award() is True and old._india() is True


def _to_peace(admin_api, db, gid, choices=()):
    """Whatever the peace asks answered with its default, but the kinds in `choices`; those stay open."""
    for _ in range(12):
        ch = [c for c in _gv(db, gid)["ie_seq"].get("pending") or [] if c.get("what") == "choice"
              and str(c["id"]).startswith("war")]
        todo = [c for c in ch if c["kind"] not in choices]
        if not todo:
            return ch
        _act(admin_api, gid, todo[0]["who"], "end_choice", id=todo[0]["id"], picks=list(todo[0]["default"]))
    raise AssertionError("the peace never ends")


def test_the_free_moves_on_the_map_cost_nothing_and_are_only_their_powers(new_game, admin_api, db):
    gid = TM._war_game(new_game, admin_api, db)
    _act(_pl("germany"), gid, "germany", "war_end", how="white")
    _act(_pl("france"), gid, "france", "war_end", how="white")
    [c] = _to_peace(admin_api, db, gid, ("war_free",))
    assert c["who"] == "germany"                                             # nobody won: the attacker's side first
    frm = next(m["space"] for m in _gv(db, gid)["ie_markers"] if m["type"].startswith("germany_army") and "." not in m["space"])
    place = _pl("germany")("GET", f"/games/{gid}/ie/move/place", params={"faction": "germany", "place": frm}).json()
    assert place["free"] is True
    army = next(u["type"] for u in place["units"] if u["group"] == "army")
    res = _pl("germany")("GET", f"/games/{gid}/ie/move/targets", params={"faction": "germany", "kind": "redeploy", "from": frm,
                                                                          "picks": '["%s"]' % army}).json()
    t = next(t for t in res["targets"] if t["ok"])
    assert t["cost"] == 0
    before = _gv(db, gid)["ie_seq"]["impulse"]["cp"]
    _act(_pl("germany"), gid, "germany", "redeploy", **{"from": frm, "to": t["to"], "picks": [army]})
    assert _at(db, gid, army) == [t["to"]] and _gv(db, gid)["ie_seq"]["impulse"]["cp"] == before
    # the same army does not move twice in it, and France's come after Germany's
    _set_rules(admin_api, gid)
    assert _act(_pl("germany"), gid, "germany", "redeploy", ok=False, **{"from": t["to"], "to": frm, "picks": [army]}).status_code == 400
    _act(_pl("germany"), gid, "germany", "end_choice", id=c["id"], picks=["done"])
    [c2] = _to_peace(admin_api, db, gid, ("war_free",))
    assert c2["who"] == "france"
    r = _act(_pl("germany"), gid, "germany", "end_choice", ok=False, id=c2["id"], picks=["done"])
    assert r.status_code == 400
    _act(_pl("france"), gid, "france", "end_choice", id=c2["id"], picks=["done"])
    assert _to_peace(admin_api, db, gid) == [] and _gv(db, gid)["ie_seq"].get("war") is None


def _set_rules(admin_api, gid):
    admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"rules": {"move": "enforce", "war": "enforce"}})


def test_without_hand_in_ie_auto_the_war_is_as_before(new_game, admin_api, db):
    gid = TM._war_game(new_game, admin_api, db, auto=["end", "move", "war", "map", "nat"])
    _act(_pl("germany"), gid, "germany", "war_end", how="white")
    _act(_pl("france"), gid, "france", "war_end", how="white")
    assert _to_peace(admin_api, db, gid) == [] and _gv(db, gid)["ie_seq"].get("war") is None
    told = [e.action_data["text"] for e in TM._journal(db, gid, "ie_war_step")]
    assert any("(17.0): made on the map by hand" in t for t in told)


# ── 16.1.4: a negotiated peace names its options ─────────────────────────────

def test_a_negotiated_peace_names_its_treaty_options_and_they_are_applied(new_game, admin_api, db):
    gid = TM._war_game(new_game, admin_api, db)
    view = _pl("germany")("GET", f"/games/{gid}/ie/war/panel", params={"faction": "germany"}).json()["negotiate"]
    ids = [o["id"] for o in view["treaty"]["attacker"]]
    assert ids and "reparations" not in ids
    bad = _act(_pl("germany"), gid, "germany", "war_end", ok=False, how="negotiated", winner="attacker", options=1,
               picks=["reparations"])
    assert bad.status_code == 400
    pick = next(i for i in ids if i.startswith("colonial"))
    _act(_pl("germany"), gid, "germany", "war_end", how="negotiated", winner="attacker", options=1, picks=[pick], terms="and peace")
    seen = _pl("france")("GET", f"/games/{gid}/ie/war/panel", params={"faction": "france"}).json()["negotiate"]
    assert "Colonial" in seen["text"] and "and peace" in seen["text"]
    _act(_pl("france"), gid, "france", "war_end", how="negotiated")
    assert not [c for c in _gv(db, gid)["ie_seq"].get("pending") or [] if c.get("kind") == "war_treaty"]
    told = [e.action_data["text"] for e in TM._journal(db, gid, "ie_war_step")]
    assert any("as agreed, 16.1.4" in t for t in told)


# ── 15.5: the attacker's surrender ───────────────────────────────────────────

def test_the_defender_may_refuse_the_attackers_surrender(new_game, admin_api, db):
    gid = TM._war_game(new_game, admin_api, db)
    _act(_pl("germany"), gid, "germany", "war_end", how="surrender")
    [c] = [x for x in _gv(db, gid)["ie_seq"]["pending"] if x["kind"] == "war_surrender"]
    assert c["who"] == "france" and TM._war(db, gid)["stage"] == "maneuver"
    assert _act(_pl("germany"), gid, "germany", "war_pass", ok=False).status_code == 400          # it is answered first
    _act(_pl("france"), gid, "france", "end_choice", id=c["id"], picks=["refuse"])
    assert TM._war(db, gid)["stage"] == "maneuver"
    _act(_pl("germany"), gid, "germany", "war_end", how="surrender")
    [c] = [x for x in _gv(db, gid)["ie_seq"]["pending"] if x["kind"] == "war_surrender"]
    _act(_pl("france"), gid, "france", "end_choice", id=c["id"], picks=["accept"])
    assert TM._war(db, gid)["stage"] in TM.ENDED


# ── 15.1, 33.2 and 15.2.2: the ships ─────────────────────────────────────────

def test_the_opening_battles_then_the_uks_free_naval_move(new_game, admin_api, db):
    from app.castle.games.ie import war_moves as WM
    gid = TM._war_game(new_game, admin_api, db, attacker="uk", defender="france")
    _edit(db, gid, drop=lambda m: m["type"].endswith(("_sq", "_dn")),
          add=[{"type": "uk_sq", "space": z} for z in ("north_atlantic", "west_med", "london")]
          + [{"type": "france_sq", "space": z} for z in ("north_atlantic", "west_med")])
    g = _game(db, gid)
    WM.maneuver_begins(db, g, 1, "test")
    db.commit()
    fought = []
    for _ in range(40):
        nb = _gv(db, gid).get("ie_naval")
        if not nb:
            break
        if nb["space"] not in fought:
            fought.append(nb["space"])
        admin_api("POST", f"/games/{gid}/ie/naval-battle/answer", json={})
    assert sorted(fought) == ["north_atlantic", "west_med"]
    war = TM._war(db, gid)
    assert war["turn_of"] == "uk" and war["uk_free"] and war["impulse"]["free"]
    budget = dict(war["budget"])
    # the dice decided who holds the North Atlantic: here, each of the two
    def held(yes):
        _edit(db, gid, drop=lambda m: m["type"] == "france_sq" and m["space"] == "north_atlantic",
              add=[{"type": "france_sq", "space": "north_atlantic"}] if yes else [])
    held(True)
    r = TM._move(_pl("uk"), gid, "uk", "war_naval", "london", "ireland", ["uk_sq"], ok=False)
    assert r.status_code == 400 and "Ireland is beyond North Atlantic" in r.json()["detail"], r.text
    held(False)
    TM._move(_pl("uk"), gid, "uk", "war_naval", "london", "ireland", ["uk_sq"])
    _act(_pl("uk"), gid, "uk", "war_done")
    war = TM._war(db, gid)
    assert war["budget"] == budget and not war.get("uk_free") and war["turn_of"] == "uk" and not war["impulse"]


def _game(db, gid):
    from app.castle import models as cm
    db.expire_all()
    return db.get(cm.CastleGame, gid)


def test_a_joint_naval_operation_moves_the_allies_together_and_then_they_fight(new_game, admin_api, db):
    gid = TM._war_game(new_game, admin_api, db, attacker="germany", defender="france",
                       initiative=["france", "russia", "germany"], budget={"germany": 5, "france": 5, "russia": 5})
    st = copy.deepcopy(_gv(db, gid)["ie_seq"])
    st["war"]["sides"]["defender"] = ["france", "russia"]
    _set(db, gid, ie_seq=st)
    _edit(db, gid, drop=lambda m: m["type"].endswith(("_sq", "_dn")),
          add=[{"type": "france_sq", "space": "north_atlantic"}, {"type": "russia_sq", "space": "north_atlantic"},
               {"type": "germany_sq", "space": "baltic"}])
    _act(_pl("france"), gid, "france", "war_jno")
    assert TM._war(db, gid)["jno"] == {"france": 1}
    _act(_pl("russia"), gid, "russia", "war_jno")
    war = TM._war(db, gid)
    assert war["impulse"]["joint"]["powers"] == ["russia", "france"] and not war["jno"]["france"]
    for f in ("russia", "france"):
        TM._move(_pl(f), gid, f, "war_naval", "north_atlantic", "baltic", [f"{f}_sq"])
        assert not _gv(db, gid).get("ie_naval")                              # 15.2.1: every move before any battle
    _act(_pl("france"), gid, "france", "war_done")
    assert not _gv(db, gid).get("ie_naval")
    _act(_pl("russia"), gid, "russia", "war_done")
    nb = _gv(db, gid)["ie_naval"]
    assert nb["space"] == "baltic"
    for _ in range(30):
        if not _gv(db, gid).get("ie_naval"):
            break
        admin_api("POST", f"/games/{gid}/ie/naval-battle/answer", json={})
    for f in ("russia", "france"):                                           # 19.8: whoever won may still enter a port
        if (TM._war(db, gid).get("impulse") or {}).get("joint"):
            _act(_pl(f), gid, f, "war_done", ok=None)
    war = TM._war(db, gid)
    assert war["turn_of"] == "germany" and not war.get("impulse") and war["budget"] == {"germany": 5, "france": 4, "russia": 4}


def test_ships_displaced_from_a_port_on_two_boxes_go_where_their_owner_says(new_game, admin_api, db):
    gid = TM._war_game(new_game, admin_api, db)
    _edit(db, gid, drop=lambda m: m["type"].endswith(("_sq", "_dn")) or m.get("space") in ("schleswig", "hanover"),
          add=[{"type": "france_control", "space": "schleswig"}, {"type": "germany_control", "space": "hanover"},
               {"type": "germany_army_3", "space": "hanover"}, {"type": "france_sq", "space": "schleswig"}])
    TM._move(_pl("germany"), gid, "germany", "war_march", "hanover", "schleswig", ["germany_army_3"])
    [c] = [x for x in _gv(db, gid)["ie_seq"]["pending"] if x["kind"] == "war_j9"]
    assert c["who"] == "france" and [o["id"] for o in c["options"]] == ["north_atlantic", "baltic"]
    assert _act(_pl("germany"), gid, "germany", "end_choice", ok=False, id=c["id"], picks=["baltic"]).status_code == 400
    assert not _pl("germany")("GET", f"/games/{gid}/ie/war/panel", params={"faction": "germany"}).json()["choices"]
    _act(_pl("france"), gid, "france", "end_choice", id=c["id"], picks=["baltic"])
    assert [m["space"] for m in _gv(db, gid)["ie_markers"] if m["type"] == "france_sq"] == ["baltic"]


# ── 15.6: a power knocked out ────────────────────────────────────────────────

def test_the_allies_of_a_knocked_out_power_leave_and_a_tie_is_theirs(new_game, admin_api, db, monkeypatch):
    from app.castle.games.ie import war_extra as EX
    from app.castle.games.ie import war_moves as WM
    gid = TM._war_game(new_game, admin_api, db, initiative=["germany", "france", "austria"],
                       budget={"germany": 5, "france": 5, "austria": 5})
    st = copy.deepcopy(_gv(db, gid)["ie_seq"])
    st["war"]["sides"]["attacker"] = ["germany", "austria"]
    _set(db, gid, ie_seq=st)
    _edit(db, gid, add=[{"type": "germany_army_1", "space": "vienna"}], drop=lambda m: m["type"] == "germany_army_1")
    real_plan = LOC.displacement

    def two(rel, p, sid, **kw):
        out = real_plan(rel, p, sid, **kw)
        if sid == "vienna" and p == "germany" and out.get("land"):
            out["land"]["to"] = ["berlin", "bavaria"]
        return out
    monkeypatch.setattr(LOC, "displacement", two)
    g = _game(db, gid)
    c = Ctx(db, g, None, 1, "test", True)
    war = copy.deepcopy(_gv(db, gid)["ie_seq"]["war"])
    w = WM.WarWorld(g.game_variables, "france", 1, None, war)
    EX.knockout(c, w, war, "austria")
    db.commit()
    own, ch = sorted((x for x in _gv(db, gid)["ie_seq"]["pending"] if x["kind"] == "displace"), key=lambda x: x["who"])
    # 15.6 (v1.1): the knocked-out power's own land units go to one of its free home spaces, its player's choice
    assert own["who"] == "austria" and len(own["options"]) > 1 and ch["who"] == "germany" and ch["id"].startswith("war")
    _act(_pl("germany"), gid, "germany", "end_choice", id=ch["id"], picks=["bavaria"])
    assert _at(db, gid, "germany_army_1") == ["bavaria"] and TM._war(db, gid)["stage"] == "maneuver"


# ── 5.7 with nowhere to go, 33.5: Ankara ─────────────────────────────────────

def test_a_power_with_no_space_with_a_loc_goes_to_the_closest_it_controls():
    rel = relations({"ie_markers": TW._ms()})
    assert LOC.stranded(rel, "germany", "alsace_lorraine")
    assert all(rel.ctl.controller(s) == "germany" for s in LOC.stranded(rel, "germany", "alsace_lorraine"))


def test_ankara_is_the_ottoman_capital_once_russia_controls_istanbul():
    assert capital(Control(TW._ms()), "ottoman") == "istanbul"
    ms = TW._ms({"kind": "piece", "type": "russia_infl", "space": "istanbul", "face": 1})
    assert capital(Control(ms), "ottoman", {"ie_auto": AUTO}) == "ankara" and capital(Control(ms), "russia", {"ie_auto": AUTO}) == "st_petersburg"
    assert capital(Control(ms), "ottoman", {"ie_auto": ["war"]}) == "istanbul"           # a game without "hand", as before


# ── the End Phase: 4.7.1, 20.1 ───────────────────────────────────────────────

def _run(ms, **gv):
    return ES.Run(ms, gv, lambda n, why: 1, None, 1)


def test_the_flag_of_a_new_minor_is_asked_of_the_player_who_loses_the_space():
    ms = [m for m in TW._ms() if m.get("space") != "macedonia"]
    r = _run(ms, ie_auto=AUTO)
    _text1, ids = r._flags("macedonia", "ottoman")
    [c] = r.choices
    assert c["who"] == "ottoman" and ids == {o["id"] for o in c["options"]} and len(ids) > 1
    r = _run(ms, ie_auto=AUTO)
    text, ids = r._flags("macedonia", None)                                  # nobody loses it: a die
    assert not r.choices and "by die" in text and any(str(m["type"]).endswith("_control") and m["space"] == "macedonia" for m in ms)


def test_militarisms_army_step_is_asked_and_made(new_game, admin_api, db):
    gid = new_game("ie")["id"]
    gv = _gv(db, gid)
    # a reduced army on the map: the step back on it is there, and it is made
    army = next(m["type"] for m in gv["ie_markers"] if m["type"].startswith("germany_army") and "." not in m["space"])
    ms = copy.deepcopy(gv["ie_markers"])
    next(m for m in ms if m["type"] == army)["face"] = 1
    _set(db, gid, ie_markers=ms)
    from app.castle.games.ie import end_db as END
    g = _game(db, gid)
    [c] = MIL.ask(db, g, ["germany"], 1, "test", 1)
    END._open(db, g, [c])
    db.commit()
    pick = next(o["id"] for o in c["options"] if o["id"].startswith("step:") and o["id"].endswith(army))
    assert _act(_pl("france"), gid, "france", "end_choice", ok=False, id=c["id"], picks=[pick]).status_code == 400
    _act(_pl("germany"), gid, "germany", "end_choice", id=c["id"], picks=[pick])
    assert not next(m for m in _gv(db, gid)["ie_markers"] if m["type"] == army).get("face")


def test_militarisms_step_is_within_the_manpower_before_the_end_phase(new_game, db):
    """20.1 comes before 20.5: a manpower that rises in the same phase is not there yet for it."""
    gid = new_game("ie")["id"]
    gv = _gv(db, gid)
    n = sum(1 for m in gv["ie_markers"] if m["type"].startswith("germany_army") and "." not in m["space"])
    at = lambda v: [dict(m, space=f"pd.germany.manpower.{v}") if m["type"] == "germany_manpower" else m for m in gv["ie_markers"]]  # noqa: E731
    before = MIL.limits(at(n), "germany")
    assert before["germany_manpower"] == n
    new = lambda lim: [o for o in MIL.options(dict(gv, ie_markers=at(n + 1)), "germany", 1, lim) if o["id"].startswith("army:")]  # noqa: E731
    assert new(None) and not new(before)


def test_an_ally_that_moves_nothing_keeps_its_joint_marker(new_game):
    from app.castle.games.ie import war_extra as X
    war = {"jno": {"france": 1, "austria": 1}}
    X.joint_open(war, "russia", ["france", "austria"])
    X.joint_under(war, "france")["moved"].append("france_sq")
    assert not X.joint_done(None, war, "france") and not X.joint_done(None, war, "austria") and X.joint_done(None, war, "russia")
    assert war["jno"] == {"france": 0, "austria": 1}


def test_the_end_phase_asks_every_army_step_and_the_turn_waits(new_game, admin_api, db):
    from tests import test_ie_end_seq as TE
    TE._P["f"] = TM._PLAYER["f"]
    gid = TE._game(new_game, admin_api, db)
    _set(db, gid, ie_auto=_gv(db, gid)["ie_auto"] + ["hand"])
    TE._militarism(gid)
    steps = [c for c in _gv(db, gid)["ie_seq"]["pending"] if c.get("kind") == "army_step"]
    assert steps and all(c["options"][-1]["id"] == "none" and c["default"][0] != "none" for c in steps)
    assert set(c["who"] for c in steps) <= set(TE._seq(admin_api, gid)["waiting"]["who"])
    for c in steps:
        before = len(_gv(db, gid)["ie_markers"])
        _act(_pl(c["who"]), gid, c["who"], "end_choice", id=c["id"], picks=c["default"])
        assert len(_gv(db, gid)["ie_markers"]) in (before, before + 1)
    told = [e.action_data["text"] for e in TM._journal(db, gid, "ie_end_choice")]
    assert sum(t.startswith("Militarism (20.1): r") for t in told) == len(steps)


# ── 33.6 and 3.4.1 ───────────────────────────────────────────────────────────

def test_the_ottomans_count_their_arab_reserves_with_the_arab_manpower():
    gv = {"ie_markers": TW._ms(), "ie_auto": AUTO}
    bd = B.Board(gv["ie_markers"], "ottoman", gv, 1)
    kinds = [k.get("counter") for k in B.reserve_kinds(bd)]
    assert any(bd.pc(t).get("arab") for t in kinds) and any(not bd.pc(t).get("arab") for t in kinds)
    arab = next(t for t in kinds if bd.pc(t).get("arab"))
    ms = [m for m in TW._ms() if m["type"] != "ottoman_arabmanpower"] + \
        [{"kind": "piece", "type": "ottoman_arabmanpower", "space": "pd.ottoman.arabmanpower.0"}]
    bd = B.Board(ms, "ottoman", dict(gv, ie_markers=ms), 1)
    assert any("Arab manpower" in p["msg"] for p in B.ottoman_reserve_problems(bd, arab))
    old = B.Board(ms, "ottoman", {"ie_markers": ms}, 1)
    assert B.reserve_kinds(old) == [{}]                                      # without the switch, as before


def test_istanbul_with_no_holder_leaves_the_dardanelles_open():
    ms = TW._ms({"kind": "piece", "type": "woi", "space": "istanbul"})
    rel = relations({"ie_markers": ms})
    assert PASS.holder(rel, "dardanelles") is None
    assert PASS.problem({"ie_auto": AUTO}, rel, 1, "russia", "black_sea", "east_med") is None
    assert "table" in PASS.problem({}, rel, 1, "russia", "black_sea", "east_med")["msg"]
    with pytest.raises(PASS.Refused, match="is open"):
        PASS.ask({"ie_auto": AUTO}, rel, 1, "russia", "dardanelles")

"""Imperial Elegy, the rulebook of March 2026 (v1.1): what it changes or says outright, one test a rule. Nothing of
it is gated by game: a game begun with the earlier rules plays on with these."""
import copy

from app.castle import models as cm
from app.castle.games.ie import build as BUILD
from app.castle.games.ie import control as C
from app.castle.games.ie import events as EV
from app.castle.games.ie import nonplayer as NP
from app.castle.games.ie import war as WAR
from app.castle.games.ie import war_moves as WM
from tests.test_ie_events import SEAT, bench  # noqa: F401
from tests.test_ie_responses import ask, awaited, respond, to_cards
from tests.test_ie_war import _ended, _eng, _ms, _occ, _why
from tests.test_ie_war import _gv as _pure
from tests.test_ie_war_moves import (_act, _at, _edit, _gv, _journal, _move, _pl, _players, _set,  # noqa: F401
                                     _war, _war_game)

ENF = {"war": "enforce", "order": "enforce", "move": "enforce", "cp": "enforce"}


# ── 12.2, 12.4, 12.8: the units of an allied minor ───────────────────────────

def test_a_minor_allys_units_are_built_in_its_home_spaces(bench):
    bench.drop("austria_dipl", "saxony")
    bench.put("germany_dipl", "saxony", 1)
    bench.drop("m_saxony_army")
    b = BUILD.Board(bench.ms, "germany", _gv(bench.db, bench.gid), 1)
    here = [a for k, a in BUILD.minor_candidates(b, "saxony")]
    assert {"what": "minor_army", "space": "saxony", "steps": 2} in here
    assert not BUILD.minor_candidates(BUILD.Board(bench.ms, "france", _gv(bench.db, bench.gid), 1), "saxony")
    bench.gv(ie_rules=dict(_gv(bench.db, bench.gid)["ie_rules"], **ENF))
    bench.play("germany", "IE-021", how="ops")
    bench.act("germany", "recruit", what="minor_army", space="saxony", steps=2)
    assert len(bench.at("saxony", "m_saxony_army")) == 1
    r = bench.act("germany", "recruit", ok=None, what="minor_army", space="saxony", steps=1)
    assert r.status_code == 400                        # the counter mix is the limit (12.8)


# ── 12.17: all the CP of the card ────────────────────────────────────────────

def test_a_war_takes_all_the_cp_of_its_card(bench):
    bench.gv(ie_rules=dict(_gv(bench.db, bench.gid)["ie_rules"], **ENF))
    bench.play("germany", "IE-021", how="ops")
    gv = _gv(bench.db, bench.gid)
    gv["ie_seq"]["impulse"]["cp"].update(total=4, spent=1, lines=[{"kind": "other", "cp": 1, "note": ""}])
    bench.gv(ie_seq=gv["ie_seq"])
    r = bench.act("germany", "war_declare", ok=None, defender="france", aim="conquest", targets=["alsace_lorraine"])
    assert r.status_code == 400 and "12.17" in r.text


# ── 12.13.1: a mandatory event given to the Ottomans ─────────────────────────

def test_modernization_takes_a_mandatory_event_and_the_ottomans_conduct_it(bench):
    iid = bench.give("france", "IE-017")
    bench.play("ottoman", "IE-011")
    for _ in range(8):
        c = next((c for c in bench.choices() if "Ottoman industry" in c["msg"]), None)
        if c is None:
            break
        if c["who"] == "france":
            assert iid in [x["id"] for x in bench.menu("france")["event_cards"][c["id"]]]
            bench.act("france", "end_choice", id=c["id"], picks=["card"], card=iid)
        else:
            bench.act(c["who"], "end_choice", id=c["id"], picks=["no"])
    bench.answer("france", who="ottoman")
    ran = [r for r in bench.db.query(cm.CastleActionLog).filter_by(game_id=bench.gid, action_type="ie_seq_mandatory_discarded")]
    assert ran and ran[-1].action_data["faction"] == "ottoman"
    assert [c["who"] for c in bench.choices() if c["kind"].startswith("ev_")] == ["ottoman"]


# ── 13.2.1: the Italian state of the war ─────────────────────────────────────

def test_either_italian_state_may_be_named_whichever_has_the_marker():
    ms = _ms({"kind": "piece", "type": "france_dipl", "space": "piedmont"}, drop=("france_dipl",))
    ms = [m for m in ms if not (m["space"] == "naples" and m["type"].endswith("_dipl"))]
    args = {"defender": "austria", "aim": "italian_unification", "targets": ["lombardy"], "_upto": "aim"}
    for ben in ("sardinia", "two_sicilies"):
        assert not [w for w in _why(_pure(ms), "france", **dict(args, beneficiary=ben)) if "13.2.1" in str(w)], ben
    ms.append({"kind": "piece", "type": "uk_dipl", "space": "naples", "face": 1})
    assert [w for w in _why(_pure(ms), "france", **dict(args, beneficiary="two_sicilies")) if "beneficiary" in str(w)]


# ── 13.4.4, 13.4.5 ───────────────────────────────────────────────────────────

def test_the_qing_army_stands_in_the_targeted_key():
    ms = _ms()
    ctl = C.Control(ms, C.real())
    key = next(s for s in ctl.board.spaces if ctl.owner(s) == "qing" and ctl.board.is_key(s))
    assert "13.4.4" in WAR._qing_army(ms, ctl.board, ctl, [key])
    [m] = [m for m in ms if m["type"] == "m_china_army"]
    assert m["space"] == key and not m.get("face")
    assert WAR._qing_army(ms, ctl.board, ctl, ["paris"]) == ""


def test_a_minor_with_no_ally_takes_the_ally_of_the_other_one_attacked():
    ms = [m for m in _ms() if not m["type"].endswith("_dipl")] + [{"kind": "piece", "type": "austria_dipl", "space": "bavaria", "face": 1}]
    b = C.real()
    assert "13.4.5" in WAR._share_ally(ms, b, "germany", "bavaria", "saxony")
    assert C.minor_allies(C.Control(ms, b)) == {"bavaria": "austria", "saxony": "austria"}


# ── 14.1: two players attacked at once ───────────────────────────────────────

def _two_players():
    ms = _ms()
    gv = _pure(ms)
    gv["ie_auto"] = ["war", "hand"]
    w, ms, _l, _s = WAR.declare(gv, "germany", {"defender": "france", "aim": "conquest", "targets": ["alsace_lorraine"]},
                                {"nid": "IE-001", "name": "A card", "cp": 3}, list(SEAT), 1)
    w.update(second="austria", second_done=True, step="second", primary={"attacker": "germany", "defender": "france"})
    w["sides"]["defender"] = ["france", "austria"]
    eng = _eng(dict(gv, ie_markers=ms, ie_seq=dict(gv["ie_seq"], war=w)))
    eng.auto = True
    assert eng._second() is False
    return eng, {c["who"]: c for c in eng.st["pending"] if c["kind"] == "war_primary"}


def _pick(eng, c, pick):
    eng.st["pending"].remove(c)
    return eng.answer(c, [pick], None)


def test_the_two_players_attacked_say_who_is_the_primary_defender():
    eng, ask_ = _two_players()
    assert set(ask_) == {"france", "austria"}
    _pick(eng, ask_["france"], "austria")
    _pick(eng, ask_["austria"], "austria")
    assert eng.w["primary"]["defender"] == "austria" and eng._second() is True


def test_when_they_do_not_agree_the_attacker_decides():
    eng, ask_ = _two_players()
    _pick(eng, ask_["france"], "austria")
    _pick(eng, ask_["austria"], "france")
    [c] = [c for c in eng.st["pending"] if c["kind"] == "war_primary"]
    assert c["who"] == "germany"
    _pick(eng, c, "austria")
    assert eng.w["primary"]["defender"] == "austria" and eng._second() is True


# ── 15.6: a power knocked out is neutral ─────────────────────────────────────

def test_a_knocked_out_power_is_neutral_until_the_war_ends(new_game, admin_api, db):
    from app.castle.games.ie import relations as REL
    gid = _war_game(new_game, admin_api, db, initiative=["germany", "austria", "france"], budget={"germany": 5, "austria": 3, "france": 5})
    st = copy.deepcopy(_gv(db, gid)["ie_seq"])
    st["war"]["sides"] = {"attacker": ["germany"], "defender": ["france", "austria"]}
    _set(db, gid, ie_seq=st)
    assert REL.relations(_gv(db, gid)).relation("germany", "austria") == "enemy"
    st["war"]["knocked_out"] = ["austria"]
    _set(db, gid, ie_seq=st)
    assert REL.relations(_gv(db, gid)).relation("germany", "austria") == "neutral"
    assert REL.relations(_gv(db, gid)).relation("germany", "france") == "enemy"


# ── 16.1.4, 16.2: the enemies who are not the primary belligerent ────────────

def test_one_treaty_option_at_most_on_another_enemy():
    assert WAR.twice_on_one(["annexation:a@uk", "reparations@uk"])
    assert not WAR.twice_on_one(["territorial", "reparations@uk", "x@russia"])


# ── 18.1: one combat card a side ─────────────────────────────────────────────

def test_one_combat_card_a_side_in_a_land_battle(bench):
    to_cards(bench, ("germany", "IE-059"), ("germany", "IE-060"), ("austria", "IE-062"))
    assert {c["nid"] for c in ask(bench, "germany")["cards"]} == {"IE-059", "IE-060"}
    respond(bench, "germany", "IE-060")
    assert not awaited(bench) or awaited(bench)[0]["left"] == ["austria"]


# ── 19.61: a land unit alone at sea ──────────────────────────────────────────

def test_a_land_unit_caught_alone_at_sea_is_eliminated(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, rules=ENF)
    _edit(db, gid, add=[{"type": "france_army_3", "space": "north_atlantic"}, {"type": "germany_sq", "space": "baltic"}],
          drop=lambda m: m["type"] in ("france_sq", "france_army_3", "germany_sq"))
    _move(_pl("germany"), gid, "germany", "war_naval", "baltic", "north_atlantic", ["germany_sq"])
    assert _at(db, gid, "france_army_3") == [] and not _gv(db, gid).get("ie_naval")


def test_a_land_unit_goes_by_sea_with_no_escort_but_not_among_enemy_ships(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, rules=ENF)
    _edit(db, gid, add=[{"type": "germany_army_3", "space": "baltic"}],
          drop=lambda m: m["type"] in ("france_sq", "germany_army_3", "germany_sq"))
    _edit(db, gid, add=[{"type": "france_sq", "space": "north_atlantic"}])
    r = _move(_pl("germany"), gid, "germany", "war_naval", "baltic", "north_atlantic", ["germany_army_3"], ok=False)
    assert r.status_code == 400 and "19.61" in r.text
    _edit(db, gid, drop=lambda m: m["type"] == "france_sq")
    _move(_pl("germany"), gid, "germany", "war_naval", "baltic", "north_atlantic", ["germany_army_3"])
    assert _at(db, gid, "germany_army_3") == ["north_atlantic"]


# ── 22.3.1: Italy and the Ottomans allied ────────────────────────────────────

def test_italy_allied_with_the_ottomans_goes_neutral(bench):
    from app.castle.games.ie import events_italy as IT
    bench.board(lambda ms: [m for m in ms if m["type"] not in ("italy_alliance", "ottoman_alliance")] + [
        {"kind": "piece", "type": "italy_alliance", "space": "alliance.ta_aligned"},
        {"kind": "piece", "type": "ottoman_alliance", "space": "alliance.ta_committed"}])
    v = EV.View(bench.db, bench.db.get(cm.CastleGame, bench.gid))
    assert IT.allied_with_ot(v)
    bench.board(lambda ms: next(m for m in ms if m["type"] == "ottoman_alliance").update(space="alliance.te_aligned"))
    assert not IT.allied_with_ot(EV.View(bench.db, bench.db.get(cm.CastleGame, bench.gid)))


# ── 33.2.2, 33.4 ─────────────────────────────────────────────────────────────

def test_india_and_bengal_occupied_make_india_independent(new_game, admin_api, db):
    from app.castle.games.ie import national as NAT
    gid = _war_game(new_game, admin_api, db, attacker="russia", defender="uk")
    g = db.get(cm.CastleGame, gid)
    india = lambda: next((int(m.get("face") or 0) for m in _gv(db, gid)["ie_markers"] if m["type"] == "uk_india"), None)
    _edit(db, gid, add=[{"type": "russia_occupied", "space": "bengal"}])
    assert india() == 0
    NAT.india_at_war(db, g, 1, "test")
    db.commit()
    assert india() == 1 and not NAT.india_independent(_gv(db, gid))
    _edit(db, gid, add=[{"type": "russia_occupied", "space": "india"}])
    NAT.india_at_war(db, g, 1, "test")
    db.commit()
    assert NAT.india_independent(_gv(db, gid))


def test_a_minor_taken_into_austria_loses_its_units():
    ms = _ms()
    assert any(m["type"] == "m_bavaria_army" for m in ms)
    out = NP.disband(ms, "bavaria")
    assert not any(m["type"] == "m_bavaria_army" and m["space"] in C.real().spaces for m in out)
    assert any(m["type"] == "m_saxony_army" for m in out)

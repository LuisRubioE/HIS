"""IE-5b, the war's maneuver (games/ie/war_moves.py): the war actions (march, rail, deploy the
reserves, naval move with its stop, land battle, joint naval operations, pass), the war budget
and the initiative order (15.0), the naval battle that starts by itself (J-10, J-9), the
decisive victory's extra (I-13), rebels and enemies in one space (I-16), the amphibious assault
(I-18, I-19), Istanbul's fort in the Dardanelles (I-20) and the end of the war (H-30, H-31).
The war is written directly in its "maneuver" (the contract with IE-5a). Through the API: the
map's targets and the POST give the same verdict (P1); "warn" notes and "enforce" refuses a
player, never the moderator; what the server does by itself needs "war" in ie_auto; a game
without the sequence is untouched."""
import copy
import json

import pytest
from sqlalchemy.orm.attributes import flag_modified

from app.castle import models as cm
from app.castle.games.ie import sequence as S
from app.castle.games.ie import war_moves as WM
from tests.seeding import IE_WARN  # noqa: E402

IE_RULES = IE_WARN      # written for the "warn" start (tests/conftest.py, new_game)

POWERS = list(S.ORDER)
SEAT = {f: f"p{i + 1}" for i, f in enumerate(POWERS)}
_PLAYER = {}


@pytest.fixture(autouse=True)
def _players(player_api):
    _PLAYER["f"] = player_api


def _pl(f):
    return _PLAYER["f"](SEAT[f])


def _gv(db, gid):
    db.expire_all()
    return db.get(cm.CastleGame, gid).game_variables


def _set(db, gid, **kw):
    db.expire_all()
    g = db.get(cm.CastleGame, gid)
    gv = dict(g.game_variables)
    gv.update(copy.deepcopy(kw))
    g.game_variables = gv
    flag_modified(g, "game_variables")
    db.commit()


def _markers(db, gid):
    return _gv(db, gid)["ie_markers"]


def _edit(db, gid, add=(), drop=lambda m: False):
    ms = [m for m in _markers(db, gid) if not drop(m)] + [dict(m, kind="piece") for m in add]
    _set(db, gid, ie_markers=ms)


def _at(db, gid, t):
    return [m["space"] for m in _markers(db, gid) if m["type"] == t]


def _war(db, gid):
    """The war; once its peace (IE-5c, with "war" in ie_auto) has run to the end, the summary
    archived in wars_done, at the stage "over"."""
    st = _gv(db, gid)["ie_seq"]
    if st.get("war") is None and st.get("wars_done"):
        return dict(st["wars_done"][-1], stage="over")
    return st["war"]


ENDED = ("ended", "peace", "over")      # the maneuver over: IE-5c's peace may have followed by itself


def _journal(db, gid, kind):
    return db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type=kind).order_by(cm.CastleActionLog.id).all()


def _act(api, gid, f, kind, ok=True, **args):
    return api("POST", f"/games/{gid}/ie/action", params={"faction": f}, json={"kind": kind, "args": args}, ok=ok)


def _finish_diplomacy(admin_api, gid):
    for _ in range(20):
        d = admin_api("GET", f"/games/{gid}/diplomacy").json()
        if d.get("status") != "active":
            return
        _pl(d["current_proposer_faction"])("POST", f"/games/{gid}/diplomacy/end-round")


def _war_game(new_game, admin_api, db, attacker="germany", defender="france", budget=None, rules=None, auto=None,
              initiative=None):
    """A new game in the Action Phase, the attacker's impulse open (its card's CP spent on the
    declaration), and the war written in its maneuver."""
    gid = new_game("ie")["id"]
    _finish_diplomacy(admin_api, gid)
    for f in POWERS:
        m = admin_api("GET", f"/games/{gid}/ie/impulse/menu", params={"faction": f}).json()
        o = next((o for o in m["options"] if o["kind"] == "home_card"), None)
        if o:
            _act(admin_api, gid, f, "home_card", **o["args"])
    st = copy.deepcopy(_gv(db, gid)["ie_seq"])
    st["impulse"]["active"] = attacker
    _set(db, gid, ie_seq=st)
    m = admin_api("GET", f"/games/{gid}/ie/impulse/menu", params={"faction": attacker}).json()
    play = next(o for o in m["options"] if o["kind"] == "play" and o["ok"] and o["args"]["use"] == "cp")
    _act(admin_api, gid, attacker, "play", **play["args"])
    st = copy.deepcopy(_gv(db, gid)["ie_seq"])
    init = initiative or [attacker, defender]
    st["war"] = {"attacker": attacker, "n": st["impulse"]["n"], "defender": defender,
                 "sides": {"attacker": [attacker], "defender": [defender]}, "aim": "conquest", "targets": [],
                 "stage": "maneuver", "initiative": init, "turn_of": init[0],
                 "budget": budget or {attacker: 5, defender: 5}, "passed": []}
    kw = {"ie_seq": st}
    if auto is not None:
        kw["ie_auto"] = auto
    _set(db, gid, **kw)
    if rules:
        admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"rules": rules})
    return gid


def _targets(api, gid, f, kind, frm, picks=(), to=None):
    params = {"faction": f, "kind": kind, "from": frm, "picks": json.dumps(list(picks))}
    if to:
        params["to"] = to
    return api("GET", f"/games/{gid}/ie/war/targets", params=params).json()


def _t(res, to):
    return next(t for t in res["targets"] if t["to"] == to)


def _move(api, gid, f, kind, frm, to, picks, ok=True):
    return _act(api, gid, f, kind, ok=ok, **{"from": frm, "to": to, "picks": picks})


def _clear_alsace(db, gid):
    """The French 2nd Army leaves Alsace-Lorraine; a German army waits in Westphalia."""
    _edit(db, gid, add=[{"type": "germany_army_3", "space": "westphalia"}],
          drop=lambda m: m["type"] == "france_army_2")


# ── march (15.2.4, H-23), occupation (15.3), the turn and the budget (15.0) ──

def test_march_two_clear_spaces_occupies_an_empty_enemy_space_and_passes_the_turn(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, rules={"war": "enforce"})
    _clear_alsace(db, gid)
    ge = _pl("germany")
    p = ge("GET", f"/games/{gid}/ie/war/place", params={"faction": "germany", "place": "westphalia"}).json()
    assert p["on"] and p["my_turn"] and p["budget"] == 5 and "war_march" in p["modes"]
    res = _targets(ge, gid, "germany", "war_march", "westphalia", ["germany_army_3"])
    assert res["cost"] == 1
    assert _t(res, "alsace_lorraine")["ok"], _t(res, "alsace_lorraine")
    # an enemy army and fort: never marched into
    ch = _t(res, "champagne")
    assert not ch["ok"] and "enemy units" in ch["why"]
    # two spaces only along clear connections (Alsace to Burgundy is difficult)
    bu = _t(res, "burgundy")
    assert not bu["ok"] and "two spaces" in bu["why"]
    # a neutral minor's space
    be = _t(res, "belgium")
    assert not be["ok"] and "neutral" in be["why"]
    out = _move(ge, gid, "germany", "war_march", "westphalia", "alsace_lorraine", ["germany_army_3"]).json()
    assert out["budget"] == 4 and out["next"] == "france"
    assert _at(db, gid, "germany_army_3") == ["alsace_lorraine"]
    assert _at(db, gid, "germany_occupied") == ["alsace_lorraine"]
    w = _war(db, gid)
    assert w["turn_of"] == "france" and w["budget"]["germany"] == 4 and w["impulse"] is None
    line = _journal(db, gid, "ie_war_move")[-1].action_data
    assert line["mode"] == "war_march" and "Alsace" in line["text"] and "occupied" in line["text"]
    # the CP ledger of the declarer's impulse is untouched: the war has its own budget
    assert S.cp_left(_gv(db, gid)["ie_seq"]) == _gv(db, gid)["ie_seq"]["impulse"]["cp"]["total"] - \
        _gv(db, gid)["ie_seq"]["impulse"]["cp"]["spent"]
    # whom the table waits for: France's war impulse
    s = admin_api("GET", f"/games/{gid}/ie/seq").json()
    assert s["waiting"]["who"] == ["france"] and "war impulse" in s["waiting"]["what"]


def test_the_targets_and_the_server_agree(new_game, admin_api, db):
    """P1: every place the map lights up is accepted; every one it refuses is refused with the
    same reason (in "enforce")."""
    gid = _war_game(new_game, admin_api, db, rules={"war": "enforce"})
    _clear_alsace(db, gid)
    ge = _pl("germany")
    checked = 0
    for kind, frm, picks in (("war_march", "westphalia", ["germany_army_3"]), ("war_rail", "berlin", ["germany_army_1"]),
                             ("war_battle", "berlin", []), ("war_deploy", "pd.germany.reserve", ["germany_army_6"])):
        res = _targets(ge, gid, "germany", kind, frm, picks)
        assert res["targets"], kind
        for t in [t for t in res["targets"] if not t["ok"]][:5]:
            r = _move(ge, gid, "germany", kind, frm, t["to"], picks, ok=False)
            assert r.status_code == 400 and r.json()["detail"] == t["why"], (kind, t, r.text)
            checked += 1
        one = _targets(ge, gid, "germany", kind, frm, picks, to="moscow")["targets"][0]
        if one["ok"]:                   # a reading (no rail route: question 62): it only warns, as the POST
            assert one["warn"], (kind, one)
            continue
        r = _move(ge, gid, "germany", kind, frm, "moscow", picks, ok=False)
        assert r.status_code == 400 and r.json()["detail"] == one["why"], (kind, one, r.text)
    assert checked >= 3


def test_out_of_turn_warn_notes_enforce_refuses_never_the_moderator(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db)
    fr = _pl("france")
    # "warn" (the default of the new group): accepted, with the warning in the journal
    out = _move(fr, gid, "france", "war_march", "paris", "picardy", ["france_army_1", "france_ec"]).json()
    assert any("Germany's war impulse" in w for w in out["warnings"])
    assert _war(db, gid)["turn_of"] == "germany"            # France acted out of turn: the order goes on after it
    gid = _war_game(new_game, admin_api, db, rules={"war": "enforce"})
    r = _move(fr, gid, "france", "war_march", "paris", "picardy", ["france_army_1", "france_ec"], ok=False)
    assert r.status_code == 400 and "Germany's war impulse" in r.json()["detail"]
    # the moderator is never refused a soft rule
    _move(admin_api, gid, "france", "war_march", "paris", "picardy", ["france_army_1", "france_ec"])
    assert _at(db, gid, "france_army_1") == ["picardy"]
    # hard: a unit that is not there, for anybody
    r = _move(admin_api, gid, "germany", "war_march", "berlin", "saxony", ["germany_army_9"], ok=False)
    assert r.status_code == 400


def test_pass_only_with_a_small_budget_and_every_power_passing_ends_the_war(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, rules={"war": "enforce"}, budget={"germany": 3, "france": 2})
    ge, fr = _pl("germany"), _pl("france")
    # IE-R24 (question 52): a pass with a budget over 2 is a reading, it only warns, even in "enforce"
    m = ge("GET", f"/games/{gid}/ie/war", params={"faction": "germany"}).json()
    o = next(o for o in m["options"] if o["kind"] == "war_pass")
    assert o["ok"] and any("budget of 2 or less" in w for w in o["warn"])
    st = copy.deepcopy(_gv(db, gid)["ie_seq"])
    st["war"]["budget"]["germany"] = 2
    _set(db, gid, ie_seq=st)
    _act(ge, gid, "germany", "war_pass")
    assert _war(db, gid)["turn_of"] == "france" and _war(db, gid)["passed"] == ["germany"]
    out = _act(fr, gid, "france", "war_pass").json()
    w = _war(db, gid)
    assert w["stage"] in ENDED and w["result"]["how"] == "passes" and out["stage"] == "ended"
    assert _journal(db, gid, "ie_war_pass")


def test_a_power_with_no_budget_left_passes_by_itself(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, budget={"germany": 1, "france": 0})
    _clear_alsace(db, gid)
    out = _move(_pl("germany"), gid, "germany", "war_march", "westphalia", "alsace_lorraine", ["germany_army_3"]).json()
    w = _war(db, gid)
    assert out["next"] is None and w["stage"] in ENDED and w["result"]["how"] == "passes"


# ── rail (15.2.5) and deploy (15.2.3) ───────────────────────────────────────

def test_rail_through_friendly_spaces_up_to_half_the_industry(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, rules={"war": "enforce"})
    ge = _pl("germany")
    ind = WM._industry(WM.WarWorld(_gv(db, gid), "germany", 1, None, _war(db, gid)), "germany")
    cap = -(-ind // 2)
    res = _targets(ge, gid, "germany", "war_rail", "berlin", ["germany_army_1", "germany_ec"])
    # any distance through friendly spaces (Berlin, Pomerania to Prussia); never into an uncontrolled one
    assert _t(res, "prussia")["ok"] and _t(res, "silesia")["ok"]
    assert not _t(res, "hanover")["ok"] and "friendly" in _t(res, "hanover")["why"]
    out = _move(ge, gid, "germany", "war_rail", "berlin", "silesia", ["germany_army_1", "germany_ec"]).json()
    assert out["cp"] == 1 and _at(db, gid, "germany_army_1") == ["silesia"]
    w = _war(db, gid)
    if cap > 1:
        # the rail action goes on with another stack until it is used up or ended
        assert w["impulse"]["kind"] == "war_rail" and w["turn_of"] == "germany"
        r = _move(ge, gid, "germany", "war_rail", "silesia", "pomerania", ["germany_army_1"], ok=False)
        assert "does not move again" in r.json()["detail"]
        _act(ge, gid, "germany", "war_done")
    else:
        # the rail action is used up (the EC with its army went free): the war impulse is over
        r = _move(ge, gid, "germany", "war_rail", "silesia", "pomerania", ["germany_army_1"], ok=False)
        assert "France's war impulse" in r.json()["detail"]
    assert _war(db, gid)["turn_of"] == "france" and _war(db, gid)["budget"]["germany"] == 4


def test_deploy_reserves_to_an_own_space_with_a_land_loc(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, rules={"war": "enforce"})
    ge = _pl("germany")
    p = ge("GET", f"/games/{gid}/ie/war/place", params={"faction": "germany", "place": "berlin"}).json()
    assert p["reserves"] and p["reserves"][0]["ok"] and p["reserves"][0]["picks"] == ["germany_army_6"]
    r = _move(ge, gid, "germany", "war_deploy", "pd.germany.reserve", "hanover", ["germany_army_6"], ok=False)
    assert "control or occupy" in r.json()["detail"]
    _move(ge, gid, "germany", "war_deploy", "pd.germany.reserve", "berlin", ["germany_army_6"])
    assert _at(db, gid, "germany_army_6") == ["berlin"]
    assert _war(db, gid)["turn_of"] == "france"       # one reserve: the deployment is used up


# ── naval moves (15.2.1, H-20) and the battles that start by themselves (J-10) ──

def test_a_naval_move_stops_in_a_box_with_enemies_and_the_battle_starts_by_itself(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, attacker="uk", defender="france")
    # a French squadron in the North Atlantic: a British fleet entering it stops and fights
    _edit(db, gid, add=[{"type": "france_sq", "space": "north_atlantic"}])
    uk = _pl("uk")
    res = _targets(uk, gid, "uk", "war_naval", "london", ["uk_sq"])
    na = _t(res, "north_atlantic")
    assert na["ok"], na
    out = _move(uk, gid, "uk", "war_naval", "london", "north_atlantic", ["uk_sq"]).json()
    gv = _gv(db, gid)
    assert gv.get("ie_naval") and gv["ie_naval"]["space"] == "north_atlantic"
    assert "naval battle" in out["text"]
    # while it is resolved, no war action goes on
    r = _move(admin_api, gid, "uk", "war_naval", "london", "north_atlantic", ["uk_sq"], ok=False)
    assert "battle is being resolved" in r.json()["detail"]


def test_without_war_in_ie_auto_nothing_starts_by_itself(new_game, admin_api, db):
    """A game that had the sequence before IE-5 (no "war" in ie_auto): the war actions work,
    the battle and the end of the war wait for the table."""
    gid = _war_game(new_game, admin_api, db, attacker="uk", defender="france", auto=["end", "move"],
                    budget={"uk": 1, "france": 0})
    _edit(db, gid, add=[{"type": "france_sq", "space": "north_atlantic"}])
    out = _move(_pl("uk"), gid, "uk", "war_naval", "london", "north_atlantic", ["uk_sq"]).json()
    gv = _gv(db, gid)
    assert not gv.get("ie_naval") and "start it from the map" in out["text"]
    _act(_pl("uk"), gid, "uk", "war_done")
    w = _war(db, gid)
    assert w["stage"] == "maneuver" and w["turn_of"] is None          # every power passed: not ended by itself
    m = _pl("uk")("GET", f"/games/{gid}/ie/war", params={"faction": "uk"}).json()
    end = next(o for o in m["options"] if o["kind"] == "war_end" and o["args"]["how"] == "passes")
    assert end["ok"]
    _act(_pl("uk"), gid, "uk", "war_end", how="passes")
    assert _war(db, gid)["stage"] in ENDED


def test_an_empty_enemy_naval_base_is_occupied_then_one_box_more(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, attacker="france", defender="uk", rules={"war": "enforce"})
    # Malta, a British naval base with only its squadron gone: the French take it
    _edit(db, gid, add=[{"type": "france_sq", "space": "west_med"}, {"type": "uk_ef", "space": "malta"}],
          drop=lambda m: m["space"] == "malta" and m["type"] in ("uk_sq", "uk_ef"))
    _edit(db, gid, add=[{"type": "uk_ef", "space": "malta"}])
    fr = _pl("france")
    from app.castle.games.ie.control import real
    ports = real().ports("malta")
    frm = "west_med" if "west_med" in ports else ports[0]
    if frm != "west_med":
        _edit(db, gid, add=[{"type": "france_sq", "space": frm}])
    out = _move(fr, gid, "france", "war_naval", frm, "malta", ["france_sq"]).json()
    assert "occupied" in out["text"] and "EF" in out["text"]
    assert "france_occupied" in [m["type"] for m in _markers(db, gid) if m["space"] == "malta"]
    assert not [m for m in _markers(db, gid) if m["space"] == "malta" and m["type"] == "uk_ef"]
    # then on to one adjacent box, in the same action
    other = [z for z in ports]
    out = _move(fr, gid, "france", "war_naval", "malta", other[0], ["france_sq"]).json()
    assert out["cp"] == 0


# ── land battles (15.2.6), I-13, I-16, I-18, I-19, I-20 ─────────────────────

def _resolve_battle(api, gid, db):
    """Answer the land battle with the defaults until it is over."""
    for _ in range(12):
        b = api("GET", f"/games/{gid}/ie/land-battle").json()["battle"]
        if not b:
            return
        if b["step"] in ("att", "def"):
            api("POST", f"/games/{gid}/ie/land-battle/declare", json={"support": {}, "extra": 0},
                params={"faction": b["attacker"] if b["step"] == "att" else b.get("def_player") or b["main_defender"]})
        else:
            api("POST", f"/games/{gid}/ie/land-battle/answer", json={},
                params={"faction": b["answering"] or b["attacker"]})
    raise AssertionError("the battle did not end")


def test_a_battle_spends_the_impulse_and_ends_it_when_resolved(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, rules={"war": "enforce"})
    _edit(db, gid, add=[{"type": "germany_army_3", "space": "westphalia"}])
    ge = _pl("germany")
    p = ge("GET", f"/games/{gid}/ie/war/place", params={"faction": "germany", "place": "westphalia"}).json()
    b = next(x for x in p["battles"] if x["to"] == "alsace_lorraine")
    assert b["ok"] and b["cost"] == 1
    # a neutral's space is no target of the war
    be = next(x for x in p["battles"] if x["to"] == "belgium") if any(x["to"] == "belgium" for x in p["battles"]) else None
    assert be is None or not be["ok"]
    _act(ge, gid, "germany", "war_battle", **{"from": "westphalia", "to": "alsace_lorraine"})
    gv = _gv(db, gid)
    assert gv["ie_battle"]["att"] == "westphalia"
    w = _war(db, gid)
    assert w["budget"]["germany"] == 4 and w["impulse"]["battle"]["dfn"] == "alsace_lorraine"
    _resolve_battle(admin_api, gid, db)
    w = _war(db, gid)
    last = _gv(db, gid)["ie_last_battle"]
    if last["result"]["victor"] == "att" and last["result"]["decisive"]:
        assert w["impulse"]["extra"]["space"] == "alsace_lorraine"
        _act(ge, gid, "germany", "war_done")
        w = _war(db, gid)
    assert w["turn_of"] == "france" and w["impulse"] is None
    done = [j.action_data for j in _journal(db, gid, "ie_war_battle")]
    assert done[0]["step"] == "start" and done[-1]["step"] == "done"


def test_a_battle_called_off_before_the_dice_is_not_spent(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db)
    _edit(db, gid, add=[{"type": "germany_army_3", "space": "westphalia"}])
    ge = _pl("germany")
    _act(ge, gid, "germany", "war_battle", **{"from": "westphalia", "to": "alsace_lorraine"})
    ge("POST", f"/games/{gid}/ie/land-battle/cancel", params={"faction": "germany"})
    w = _war(db, gid)
    assert w["budget"]["germany"] == 5 and w["impulse"] is None and w["turn_of"] == "germany"


def test_a_decisive_victory_gives_a_free_battle_or_one_more_space(new_game, admin_api, db):
    """I-13 (18.8), through the hook deck_engine calls when a battle ends."""
    gid = _war_game(new_game, admin_api, db, rules={"war": "enforce"})
    # the battle won: the German army advanced into an empty Alsace-Lorraine
    _edit(db, gid, add=[{"type": "germany_army_3", "space": "alsace_lorraine"}],
          drop=lambda m: m["type"] == "france_army_2")
    st = copy.deepcopy(_gv(db, gid)["ie_seq"])
    st["war"]["budget"]["germany"] = 4
    st["war"]["impulse"] = {"power": "germany", "kind": "war_battle", "moved": [], "used": 0, "land": 0,
                            "battle": {"att": "westphalia", "dfn": "alsace_lorraine", "cost": 1}}
    _set(db, gid, ie_seq=st)
    game = db.get(cm.CastleGame, gid)
    WM.after_land_battle(db, game, {"att": "westphalia", "dfn": "alsace_lorraine",
                                    "result": {"victor": "att", "decisive": True}}, None, "test")
    db.commit()
    w = _war(db, gid)
    assert w["impulse"]["extra"] == {"space": "alsace_lorraine", "units": ["germany_army_3"], "from": "westphalia"}
    assert "germany_occupied" in [m["type"] for m in _markers(db, gid) if m["space"] == "alsace_lorraine"]
    ge = _pl("germany")
    # one more space only, and only for the units that advanced
    res = _targets(ge, gid, "germany", "war_march", "alsace_lorraine", ["germany_army_3"])
    assert res["cost"] == 0
    assert not _t(res, "champagne")["ok"]                       # the French 3rd Army and the fort
    r = _move(ge, gid, "germany", "war_march", "westphalia", "hanover", ["germany_army_3"], ok=False)
    assert r.status_code == 400
    m = ge("GET", f"/games/{gid}/ie/impulse/menu", params={"faction": "germany"}).json()
    done = next(o for o in m["options"] if o["kind"] == "war_done")
    assert done["ok"] and "decisive" in done["label"]
    _act(ge, gid, "germany", "war_done")
    w = _war(db, gid)
    assert w["turn_of"] == "france" and w["budget"]["germany"] == 4


def test_rebels_and_enemies_in_one_space_the_enemy_first(new_game, admin_api, db):
    """I-16 (21.4): the battle is against the enemy, the rebels apart; no occupation while
    hostile rebels stay."""
    gid = _war_game(new_game, admin_api, db)
    _edit(db, gid, add=[{"type": "germany_army_3", "space": "westphalia"},
                        {"type": "m_irish_army", "space": "alsace_lorraine"}])
    ge = _pl("germany")
    _act(ge, gid, "germany", "war_battle", **{"from": "westphalia", "to": "alsace_lorraine"})
    b = admin_api("GET", f"/games/{gid}/ie/land-battle").json()["battle"]
    assert b["enemy_only"] and {u["type"] for u in b["def_force"]} == {"france_army_2"}
    line = _journal(db, gid, "ie_war_battle")[-1].action_data
    assert "21.4" in line["text"]
    # occupation waits for the rebels to go (21.4)
    ms = [m for m in _markers(db, gid) if m["type"] != "france_army_2"] + \
        [{"kind": "piece", "type": "germany_army_4", "space": "alsace_lorraine"}]
    assert WM.occupy(ms, "germany", "alsace_lorraine", dict(_gv(db, gid), ie_markers=ms)) == []


def test_amphibious_assault_lands_in_an_empty_port_and_the_dardanelles_come_first(new_game, admin_api, db):
    """I-18 (19.10), I-19 (3.4.1)."""
    gid = _war_game(new_game, admin_api, db, attacker="uk", defender="ottoman", rules={"war": "enforce"},
                    initiative=["uk", "ottoman"])
    _edit(db, gid, add=[{"type": "uk_sq", "space": "east_med"}, {"type": "uk_army_2", "space": "east_med"}])
    uk = _pl("uk")
    r = _act(uk, gid, "uk", "war_battle", ok=False, **{"from": "east_med", "to": "istanbul"})
    assert r.status_code == 400 and "Dardanelles" in r.json()["detail"]
    res = _targets(uk, gid, "uk", "war_battle", "east_med")
    assert _t(res, "dardanelles")["ok"], _t(res, "dardanelles")
    out = _act(uk, gid, "uk", "war_battle", **{"from": "east_med", "to": "dardanelles"}).json()
    assert out["landed"] == 1
    assert _at(db, gid, "uk_army_2") == ["dardanelles"]
    assert "uk_occupied" in [m["type"] for m in _markers(db, gid) if m["space"] == "dardanelles"]
    assert _war(db, gid)["turn_of"] == "ottoman"


def test_istanbuls_fort_counts_in_the_dardanelles_and_the_assault_is_minus_one(new_game, admin_api, db):
    """I-20 (3.4.1) and the amphibious modifier (19.10), in the land battle's own view."""
    gid = _war_game(new_game, admin_api, db, attacker="uk", defender="ottoman", initiative=["uk", "ottoman"])
    _edit(db, gid, add=[{"type": "uk_sq", "space": "east_med"}, {"type": "uk_army_2", "space": "east_med"},
                        {"type": "fort", "space": "istanbul"}])
    uk = _pl("uk")
    _act(uk, gid, "uk", "war_battle", **{"from": "east_med", "to": "dardanelles"})
    b = admin_api("GET", f"/games/{gid}/ie/land-battle").json()["battle"]
    assert b["amphibious"] and b["fort_from"] == "istanbul"
    assert ("Amphibious assault (19.10)", -1) in [tuple(x) for x in b["modifiers"]["att"]]
    assert any("istanbul" in x[0] and x[1] == 1 for x in b["modifiers"]["def"])
    assert {u["type"] for u in b["att_force"]} == {"uk_army_2"}


# ── the end of the war (15.5, 15.6) ─────────────────────────────────────────

def test_occupying_the_enemy_capital_ends_the_war(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, rules={"war": "enforce"})
    # Paris emptied, a German army next door in Champagne (taken)
    _edit(db, gid, add=[{"type": "germany_army_3", "space": "champagne"},
                        {"type": "germany_occupied", "space": "champagne"}],
          drop=lambda m: m["space"] in ("paris", "champagne") and m["type"] in
          ("france_army_1", "france_ec", "france_army_3", "fort"))
    out = _move(_pl("germany"), gid, "germany", "war_march", "champagne", "paris", ["germany_army_3"]).json()
    w = _war(db, gid)
    assert w["stage"] in ENDED and w["result"]["how"] == "capital"
    assert w["result"]["winner"] == "attacker" and w["result"]["winner_power"] == "germany"
    assert w["result"]["capital"]["capital"] == "paris" and "paris" in w["result"]["occupied"]["germany"]
    assert "the war ends" in out["text"]
    assert _journal(db, gid, "ie_war_move")[-1].action_data["next"] is None


def test_a_negotiated_peace_is_offered_and_accepted_and_jno_cp_are_lost(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, rules={"war": "enforce"})
    ge, fr = _pl("germany"), _pl("france")
    _act(ge, gid, "germany", "war_jno")
    w = _war(db, gid)
    assert w["jno"] == {"germany": 1} and w["budget"]["germany"] == 4 and w["turn_of"] == "france"
    out = _act(ge, gid, "germany", "war_end", how="negotiated").json()
    assert out["offer"] == {"how": "negotiated", "by": "germany", "deal": {"winner": None, "options": 0, "terms": ""}} \
        and _war(db, gid)["stage"] == "maneuver"            # no terms given: no treaty options (war_loose, H-32)
    m = fr("GET", f"/games/{gid}/ie/war", params={"faction": "france"}).json()
    acc = next(o for o in m["options"] if o["kind"] == "war_end" and o["args"]["how"] == "negotiated")
    assert acc["ok"] and acc["label"].startswith("Accept")
    _act(fr, gid, "france", "war_end", how="negotiated")
    w = _war(db, gid)
    assert w["stage"] in ENDED and w["result"]["how"] == "negotiated" and w["result"]["jno_lost"] == {"germany": 1}
    assert _journal(db, gid, "ie_war_end")


def test_a_surrender_gives_the_other_side_the_war(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, rules={"war": "enforce"})
    r = _act(_pl("austria"), gid, "austria", "war_end", ok=False, how="surrender")
    assert r.status_code == 400 and "not in this war" in r.json()["detail"]
    _act(_pl("france"), gid, "france", "war_end", how="surrender")
    w = _war(db, gid)
    assert w["result"]["winner"] == "attacker" and w["result"]["by"] == "france"


def test_a_knocked_out_ally_leaves_the_initiative(new_game, admin_api, db):
    """15.6 (H-31): occupying a non-primary player's capital knocks it out."""
    gid = _war_game(new_game, admin_api, db, initiative=["germany", "austria", "france"],
                    budget={"germany": 5, "austria": 3, "france": 5})
    st = copy.deepcopy(_gv(db, gid)["ie_seq"])
    st["war"]["sides"] = {"attacker": ["germany"], "defender": ["france", "austria"]}
    _set(db, gid, ie_seq=st)
    _edit(db, gid, add=[{"type": "germany_army_3", "space": "bavaria"}, {"type": "germany_occupied", "space": "bavaria"}],
          drop=lambda m: m["space"] == "vienna" and m["type"].startswith("austria_"))
    out = _move(_pl("germany"), gid, "germany", "war_march", "bavaria", "vienna", ["germany_army_3"]).json()
    w = _war(db, gid)
    assert w["stage"] == "maneuver" and w["knocked_out"] == ["austria"]
    assert "knocked out" in out["text"] and w["turn_of"] == "france"


# ── games that must not change ───────────────────────────────────────────────

def test_a_game_without_the_sequence_is_untouched(new_game, admin_api, db):
    gid = new_game("ie")["id"]
    gv = dict(_gv(db, gid))
    gv.pop("ie_seq", None)
    db.expire_all()
    g = db.get(cm.CastleGame, gid)
    g.game_variables = gv
    flag_modified(g, "game_variables")
    db.commit()
    r = _act(admin_api, gid, "germany", "war_march", ok=False, **{"from": "berlin", "to": "saxony",
                                                                   "picks": ["germany_army_1"]})
    assert r.status_code == 400
    assert admin_api("GET", f"/games/{gid}/ie/war").json() == {"on": False}
    # the battle hook does nothing
    before = copy.deepcopy(_gv(db, gid))
    WM.after_land_battle(db, db.get(cm.CastleGame, gid), {"att": "a", "dfn": "b", "result": {}}, None, "x")
    db.commit()
    assert _gv(db, gid) == before


def test_a_war_not_in_its_maneuver_is_not_the_war_moves_business(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db)
    st = copy.deepcopy(_gv(db, gid)["ie_seq"])
    st["war"] = {"attacker": "germany", "n": st["war"]["n"]}            # IE-1's war, played by hand
    _set(db, gid, ie_seq=st)
    r = _move(_pl("germany"), gid, "germany", "war_march", "berlin", "saxony", ["germany_army_1"], ok=False)
    assert "No war is in its maneuver" in r.json()["detail"]
    s = admin_api("GET", f"/games/{gid}/ie/seq").json()
    assert s["waiting"]["who"] == ["moderator"] and "by hand" in s["waiting"]["what"]


def _picardy(db, gid):
    """A German army in a taken Champagne; a French squadron in Picardy's port; German ships
    in the North Atlantic."""
    _edit(db, gid, add=[{"type": "germany_army_3", "space": "champagne"},
                        {"type": "germany_occupied", "space": "champagne"},
                        {"type": "france_sq", "space": "picardy"}, {"type": "germany_sq", "space": "north_atlantic"}],
          drop=lambda m: m["space"] == "champagne" and m["type"] in ("france_army_3", "fort"))


def test_ships_in_a_port_marched_into_are_displaced_and_attack(new_game, admin_api, db):
    """19.11 (J-9): the French squadron goes to the North Atlantic and attacks the German ships
    there, which cannot avoid the battle."""
    gid = _war_game(new_game, admin_api, db)
    _picardy(db, gid)
    out = _move(_pl("germany"), gid, "germany", "war_march", "champagne", "picardy", ["germany_army_3"]).json()
    assert "displaced" in out["text"] and "19.11" in out["text"]
    sq = [m["space"] for m in _markers(db, gid) if m["type"] == "france_sq"]
    assert "picardy" not in sq and "north_atlantic" in sq
    nb = _gv(db, gid)["ie_naval"]
    assert nb["space"] == "north_atlantic" and nb["attacker"] == "france" and nb.get("no_avoid")
    assert "germany_occupied" in [m["type"] for m in _markers(db, gid) if m["space"] == "picardy"]


def test_without_war_in_ie_auto_the_ships_wait_for_the_table(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, auto=["end", "move"])
    _picardy(db, gid)
    out = _move(_pl("germany"), gid, "germany", "war_march", "champagne", "picardy", ["germany_army_3"]).json()
    assert "the table moves them" in out["text"]
    assert "picardy" in [m["space"] for m in _markers(db, gid) if m["type"] == "france_sq"]
    assert not _gv(db, gid).get("ie_naval")


def test_dice_of_a_war_battle_say_ie(new_game, admin_api, db, monkeypatch):
    from app.castle import rng as R
    whys = []
    orig = R.GameRng._note
    monkeypatch.setattr(R.GameRng, "_note", lambda self, why, kind, value: (whys.append(why), orig(self, why, kind, value)))
    gid = _war_game(new_game, admin_api, db)
    _edit(db, gid, add=[{"type": "germany_army_3", "space": "westphalia"}])
    whys.clear()
    _act(_pl("germany"), gid, "germany", "war_battle", **{"from": "westphalia", "to": "alsace_lorraine"})
    _resolve_battle(admin_api, gid, db)
    assert whys and all(w.startswith("IE") for w in whys), whys


# ── the audit bot plays a war to its end ─────────────────────────────────────

@pytest.mark.parametrize("seed", [3, 11])
def test_the_audit_bot_plays_a_war_to_its_end(new_game, admin_api, db, client, users, seed):
    """The bot (tests/ie_audit.py, war_only): from the war's menu and the map's panel, every
    war action lit up is accepted, every one probed that they refuse is refused for the same
    reason, a battle is fought to its end, and the war ends (by a capital or the passes)."""
    import random
    from tests import ie_audit
    gid = _war_game(new_game, admin_api, db, rules={"war": "enforce", "move": "enforce"},
                    initiative=["germany", "france", "russia"], budget={"germany": 6, "france": 5, "russia": 3})
    st = copy.deepcopy(_gv(db, gid)["ie_seq"])
    st["war"]["sides"] = {"attacker": ["germany"], "defender": ["france", "russia"]}
    _set(db, gid, ie_seq=st)
    _edit(db, gid, add=[{"type": "germany_army_3", "space": "westphalia"}, {"type": "germany_army_4", "space": "westphalia"}])

    def api(who, method, path, **kw):
        return client.request(method, f"/api/castle{path}",
                              headers={"Authorization": f"Bearer {users[who]['token']}"}, **kw)

    findings: list = []
    stats = ie_audit.play(api, gid, 0, random.Random(seed), findings, SEAT, max_steps=300, war_only=True)
    assert findings == [], findings
    w = _war(db, gid)
    assert w["stage"] in ENDED and w["result"]["how"] in ("capital", "passes"), (w.get("stage"), stats)
    assert sum(v for k, v in stats.items() if k.startswith("war:")) >= 5, stats
    assert stats.get("war_probes", 0) > 0, stats
    assert stats.get("loose_probes", 0) > 0, stats         # the war's loose ends (war_loose)

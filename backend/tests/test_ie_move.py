"""IE-4, peacetime movement and pacification (games/ie/move.py, passage.py): the redeploy
(12.15), the naval move with its NMP (12.3), the restricted passages (3.4.1 to 3.4.3),
stacking and rebels (5.5.3, 21.1) and the pacification with its roll (12.11), as real
server actions that move the counters and spend the impulse's CP. Through the API: the
map's targets and the POST give the same verdict (P1); "warn" notes and "enforce" refuses a
player, never the moderator; a game without the sequence is untouched."""
import copy
import json

import pytest
from sqlalchemy.orm.attributes import flag_modified

from app.castle import models as cm
from app.castle.games.ie import sequence as S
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


def _finish_diplomacy(admin_api, gid):
    for _ in range(20):
        d = admin_api("GET", f"/games/{gid}/diplomacy").json()
        if d.get("status") != "active":
            return
        _pl(d["current_proposer_faction"])("POST", f"/games/{gid}/diplomacy/end-round")


def _act(api, gid, f, kind, ok=True, **args):
    return api("POST", f"/games/{gid}/ie/action", params={"faction": f}, json={"kind": kind, "args": args}, ok=ok)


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


def _left(db, gid):
    return S.cp_left(_gv(db, gid)["ie_seq"])


def _journal(db, gid, kind):
    return db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type=kind).order_by(cm.CastleActionLog.id).all()


def _impulse(new_game, admin_api, db, power="germany", cp=10, rules=None):
    """A new game in the Action Phase, the Home Cards chosen, `power`'s impulse open with `cp` CP."""
    gid = new_game("ie")["id"]
    _finish_diplomacy(admin_api, gid)
    for f in POWERS:
        m = admin_api("GET", f"/games/{gid}/ie/impulse/menu", params={"faction": f}).json()
        o = next((o for o in m["options"] if o["kind"] == "home_card"), None)
        if o:
            _act(admin_api, gid, f, "home_card", **o["args"])
    if power != "germany":
        st = copy.deepcopy(_gv(db, gid)["ie_seq"])
        st["impulse"]["active"] = power
        _set(db, gid, ie_seq=st)
    m = admin_api("GET", f"/games/{gid}/ie/impulse/menu", params={"faction": power}).json()
    play = next(o for o in m["options"] if o["kind"] == "play" and o["ok"] and o["args"]["use"] == "cp")
    _act(admin_api, gid, power, "play", **play["args"])
    st = copy.deepcopy(_gv(db, gid)["ie_seq"])
    st["impulse"]["cp"]["total"] = cp
    _set(db, gid, ie_seq=st)
    if rules:
        admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"rules": rules})
    return gid


def _targets(api, gid, f, kind, frm, picks, to=None):
    params = {"faction": f, "kind": kind, "from": frm, "picks": json.dumps(picks)}
    if to:
        params["to"] = to
    return api("GET", f"/games/{gid}/ie/move/targets", params=params).json()


def _t(res, to):
    return next(t for t in res["targets"] if t["to"] == to)


def _move(api, gid, f, kind, frm, to, picks, ok=True):
    return _act(api, gid, f, kind, ok=ok, **{"from": frm, "to": to, "picks": picks})


def _at(db, gid, t):
    return [m["space"] for m in _markers(db, gid) if m["type"] == t]


# ── the redeploy (12.15, D-1, D-2, D-16) ─────────────────────────────────────

def test_redeploy_moves_by_land_through_own_spaces_and_spends_one_action(new_game, admin_api, db):
    gid = _impulse(new_game, admin_api, db, rules={"move": "enforce", "cp": "enforce"})
    ge = _pl("germany")
    p = ge("GET", f"/games/{gid}/ie/move/place", params={"faction": "germany", "place": "berlin"}).json()
    assert p["on"] and p["left"] == 10 and "redeploy" in p["modes"] and "naval_move" not in p["modes"]
    assert {u["type"] for u in p["units"]} == {"germany_army_1", "germany_ec"}
    res = _targets(ge, gid, "germany", "redeploy", "berlin", ["germany_army_1", "germany_ec"])
    ok = {t["to"] for t in res["targets"] if t["ok"]}
    assert res["cost"] == 1 and "prussia" in ok
    # a minor's space next door is refused, with the reason (4.9.1)
    hanover = _t(res, "hanover")
    assert not hanover["ok"] and "4.9.1" in hanover["why"]
    out = _move(ge, gid, "germany", "redeploy", "berlin", "prussia", ["germany_army_1", "germany_ec"]).json()
    assert out["cp"] == 1 and out["left"] == 9
    assert _at(db, gid, "germany_army_1") == ["prussia"] and _at(db, gid, "germany_ec") == ["prussia"]
    line = _journal(db, gid, "ie_move")[-1].action_data
    assert line["mode"] == "redeploy" and "Berlin" in line["text"] and "Prussia" in line["text"] and line["cp"] == 1
    led = _gv(db, gid)["ie_seq"]["impulse"]["cp"]["lines"]
    assert led[-1]["kind"] == "redeploy" and led[-1]["cp"] == 1
    # another stack straight after: the same action, no more CP ("all land units", 12.15)
    out = _move(ge, gid, "germany", "redeploy", "prussia", "berlin", ["germany_army_2"]).json()
    assert out["cp"] == 0 and _left(db, gid) == 9
    # a unit that moved in it moves again: a new action
    res = _targets(ge, gid, "germany", "redeploy", "prussia", ["germany_army_1", "germany_ec"])
    assert res["cost"] == 1
    _move(ge, gid, "germany", "redeploy", "prussia", "berlin", ["germany_army_1", "germany_ec"])
    assert _left(db, gid) == 8


def test_the_targets_and_the_server_agree(new_game, admin_api, db):
    """P1: every destination the map lights up is accepted; every one it refuses is refused
    with the same reason (in "enforce")."""
    gid = _impulse(new_game, admin_api, db, power="france", rules={"move": "enforce", "cp": "enforce"})
    fr = _pl("france")
    checked = 0
    for kind, frm, picks in (("redeploy", "paris", ["france_army_1"]), ("redeploy", "paris", ["france_ec"]),
                             ("naval_move", "provence", ["france_sq"]),
                             ("naval_move", "provence", ["france_sq", "france_army_4"])):
        res = _targets(fr, gid, "france", kind, frm, picks)
        assert res["targets"]
        for t in [t for t in res["targets"] if not t["ok"]][:6]:
            r = _move(fr, gid, "france", kind, frm, t["to"], picks, ok=False)
            assert r.status_code == 400 and r.json()["detail"] == t["why"], (t, r.text)
            checked += 1
        # a place the list does not hold: the same answer asked for it alone
        one = _targets(fr, gid, "france", kind, frm, picks, to="moscow")["targets"][0]
        r = _move(fr, gid, "france", kind, frm, "moscow", picks, ok=False)
        assert r.status_code == 400 and r.json()["detail"] == one["why"]
    assert checked > 3
    res = _targets(fr, gid, "france", "naval_move", "provence", ["france_sq", "france_army_4"])
    good = [t for t in res["targets"] if t["ok"]]
    assert good
    t = good[0]
    _move(fr, gid, "france", "naval_move", "provence", t["to"], ["france_sq", "france_army_4"])
    assert _at(db, gid, "france_army_4") == [t["to"]]


def test_rebels_stop_a_redeploy_and_allies_are_never_crossed(new_game, admin_api, db):
    gid = _impulse(new_game, admin_api, db, power="france", rules={"move": "enforce"})
    fr = _pl("france")
    # rebels in Champagne: the move may end there (21.1, D-16)
    _edit(db, gid, add=[{"type": "m_irish_army", "space": "champagne"}])
    res = _targets(fr, gid, "france", "redeploy", "paris", ["france_army_1", "france_ec"])
    assert _t(res, "champagne")["ok"], _t(res, "champagne")
    # and goes no further: the Russian Far East is reached through Siberia only
    from app.castle.games.ie import move as M
    gv = _gv(db, gid)
    w = M.World(gv, "russia", 1, None)
    assert "russian_far_east" in w.land_reach("st_petersburg")[0]
    w = M.World(dict(gv, ie_markers=gv["ie_markers"] + [{"kind": "piece", "type": "m_irish_army", "space": "siberia"}]),
                "russia", 1, None)
    dests = w.land_reach("st_petersburg")[0]
    assert "siberia" in dests and "russian_far_east" not in dests
    # an allied minor's space: never in peacetime (12.15)
    _edit(db, gid, add=[{"type": "france_dipl", "space": "belgium", "face": 1}])
    res = _targets(fr, gid, "france", "redeploy", "paris", ["france_army_1"], to="belgium")
    assert "ally" in res["targets"][0]["why"]


def test_warn_notes_enforce_refuses_the_player_and_never_the_moderator(new_game, admin_api, db):
    gid = _impulse(new_game, admin_api, db)
    ge = _pl("germany")
    # "warn" (the default): Hanover, a minor's space, is entered with a warning
    out = _move(ge, gid, "germany", "redeploy", "berlin", "hanover", ["germany_army_1", "germany_ec"]).json()
    assert any("4.9.1" in w for w in out["warnings"])
    assert any("4.9.1" in ln.action_data["warning"] for ln in _journal(db, gid, "ie_seq_warning"))
    admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"rules": {"move": "enforce"}})
    r = _move(ge, gid, "germany", "redeploy", "prussia", "hanover", ["germany_army_2"], ok=False)
    assert r.status_code == 400 and "4.9.1" in r.json()["detail"]
    # the moderator, for the player: warned, never refused
    out = _move(admin_api, gid, "germany", "redeploy", "prussia", "hanover", ["germany_army_2"]).json()
    assert out["warnings"] and _at(db, gid, "germany_army_2") == ["hanover"]
    # "off": nothing said
    admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"rules": {"move": "off"}})
    out = _move(ge, gid, "germany", "redeploy", "hanover", "saxony", ["germany_army_2"]).json()
    assert not [w for w in out["warnings"] if "4.9.1" in w]
    # hard stays hard: no land route to an island, no such unit
    r = _move(admin_api, gid, "germany", "redeploy", "saxony", "ireland", ["germany_army_2"], ok=False)
    assert r.status_code == 400 and "No land route joins Saxony to Ireland" in r.json()["detail"]
    r = _move(admin_api, gid, "germany", "redeploy", "berlin", "prussia", ["germany_army_9"], ok=False)
    assert r.status_code == 400 and "No Germany 9th Army" in r.json()["detail"]


def test_stacking_naval_bases_and_the_elite_corps(new_game, admin_api, db):
    gid = _impulse(new_game, admin_api, db, rules={"move": "enforce"})
    ge = _pl("germany")
    _edit(db, gid, add=[{"type": "germany_army_3", "space": "prussia"}, {"type": "germany_army_4", "space": "prussia"}])
    # a fourth army in Prussia: overstacked (5.5.1, 5.5.3)
    why = _targets(ge, gid, "germany", "redeploy", "berlin", ["germany_army_1"], to="prussia")["targets"][0]["why"]
    assert "stacking" in why and "5.5.3" in why
    # the EC alone: it ends its move with an army, and is not left behind alone (5.1.3)
    res = _targets(ge, gid, "germany", "redeploy", "berlin", ["germany_ec"])
    own = [t for t in res["targets"] if not any(r in (t["why"] or "") for r in ("4.9.1", "3.4.5")) and t["to"] != "prussia"]
    assert own and all("Elite Corps ends its move with an army" in t["why"] for t in own)
    assert _t(res, "prussia")["why"] is None or "5.1.3" not in _t(res, "prussia")["why"]
    t = _targets(ge, gid, "germany", "redeploy", "berlin", ["germany_army_1"])["targets"]
    t = [x for x in t if not any(r in (x["why"] or "") for r in ("4.9.1", "3.4.5", "5.5.1"))]
    assert t and all(x["ok"] and any("Elite Corps left in Berlin" in w for w in x["warn"]) for x in t)   # a reading


# ── the naval move (12.3, D-3 to D-7) ────────────────────────────────────────

def test_naval_move_costs_its_nmp(new_game, admin_api, db):
    gid = _impulse(new_game, admin_api, db, power="uk", rules={"move": "enforce", "cp": "enforce"})
    uk = _pl("uk")
    res = _targets(uk, gid, "uk", "naval_move", "london", ["uk_sq"])
    ok = {t["to"] for t in res["targets"] if t["ok"]}
    # leaving a port is the 1 NMP, which goes on through European waters (Example 1 of 12.3)
    assert {"north_atlantic", "scotland", "west_med", "baltic", "malta"} <= ok
    t = _targets(uk, gid, "uk", "naval_move", "london", ["uk_sq"], to="south_atlantic")["targets"][0]
    assert not t["ok"] and "2 NMP" in t["why"] and "12.3" in t["why"]      # from the box, the next naval move
    out = _move(uk, gid, "uk", "naval_move", "london", "north_atlantic", ["uk_sq", "uk_sq"]).json()
    assert out["cp"] == 1 and _at(db, gid, "uk_sq").count("north_atlantic") == 2
    # from a European box: any distance in European waters, 1 NMP, and a port on the way in for free
    res = _targets(uk, gid, "uk", "naval_move", "north_atlantic", ["uk_sq"])
    ok = {t["to"] for t in res["targets"] if t["ok"]}
    assert {"west_med", "east_med", "gibraltar", "baltic"} <= ok
    # these units have moved in this naval move: a new one, 1 CP
    assert res["cost"] == 1
    # another stack joins the action just taken: no more CP
    assert _targets(uk, gid, "uk", "naval_move", "malta", ["uk_sq"])["cost"] == 0
    _move(uk, gid, "uk", "naval_move", "malta", "west_med", ["uk_sq"])
    assert _left(db, gid) == 9
    # the Indian Ocean from the Mediterranean only through Suez, once built (3.4.3, D-4): physical
    _edit(db, gid, add=[{"type": "uk_sq", "space": "east_med"}])
    why = _targets(uk, gid, "uk", "naval_move", "east_med", ["uk_sq"], to="indian")["targets"][0]["why"]
    assert "Suez Canal is not built" in why
    r = _move(admin_api, gid, "uk", "naval_move", "east_med", "indian", ["uk_sq"], ok=False)
    assert r.status_code == 400 and "Suez" in r.json()["detail"]


def test_one_land_unit_goes_by_sea_with_the_fleet(new_game, admin_api, db):
    gid = _impulse(new_game, admin_api, db, power="uk", rules={"move": "enforce", "cp": "enforce"})
    uk = _pl("uk")
    _edit(db, gid, add=[{"type": "uk_ef", "space": "london"}])
    out = _move(uk, gid, "uk", "naval_move", "london", "scotland", ["uk_sq", "uk_army_1"]).json()
    assert out["cp"] == 1 and _at(db, gid, "uk_army_1") == ["scotland"]
    # the action's one land unit is taken: another stack with one is a new action
    assert _targets(uk, gid, "uk", "naval_move", "london", ["uk_sq", "uk_ef"])["cost"] == 1
    assert _targets(uk, gid, "uk", "naval_move", "london", ["uk_sq"])["cost"] == 0
    # 12.3 (v1.1): a land unit needs no escort, but it goes alone, and it ends the impulse in a port of its power
    r = _move(uk, gid, "uk", "naval_move", "scotland", "london", ["uk_army_1", "uk_ec"], ok=False)
    assert r.status_code == 400
    _move(uk, gid, "uk", "naval_move", "scotland", "north_atlantic", ["uk_army_1"])
    assert _at(db, gid, "uk_army_1") == ["north_atlantic"]
    r = uk("POST", f"/games/{gid}/ie/action", params={"faction": "uk"}, json={"kind": "end_impulse", "args": {}}, ok=False)
    assert r.status_code == 400 and "port you control" in r.json()["detail"], r.text
    _move(uk, gid, "uk", "naval_move", "north_atlantic", "scotland", ["uk_army_1"])
    uk("POST", f"/games/{gid}/ie/action", params={"faction": "uk"}, json={"kind": "end_impulse", "args": {}})


def test_the_dardanelles_ask_istanbuls_controller(new_game, admin_api, db):
    gid = _impulse(new_game, admin_api, db, power="russia", rules={"move": "enforce", "cp": "enforce"})
    ru, ot = _pl("russia"), _pl("ottoman")
    _edit(db, gid, add=[{"type": "russia_sq", "space": "black_sea"}], drop=lambda m: m["type"] == "russia_sq"
          and m["space"] == "sevastopol")
    # the straits: a reading (question 29), so it warns, even in "enforce"
    t = _targets(ru, gid, "russia", "naval_move", "black_sea", ["russia_sq"], to="east_med")["targets"][0]
    assert t["ok"] and any("permission of the Ottoman Empire" in w and "3.4.1" in w for w in t["warn"])
    # ask: Istanbul's controller answers
    r = ru("POST", f"/games/{gid}/ie/passage", params={"faction": "russia"}, json={"action": "ask", "passage": "dardanelles"})
    rid = r.json()["request"]["id"]
    v = ot("GET", f"/games/{gid}/ie/passage").json()
    assert v["requests"][0]["holder"] == "ottoman" and v["requests"][0]["status"] == "open"
    r = ru("POST", f"/games/{gid}/ie/passage", params={"faction": "russia"}, json={"action": "answer", "id": rid, "yes": True},
           ok=False)
    assert r.status_code == 400
    ot("POST", f"/games/{gid}/ie/passage", params={"faction": "ottoman"}, json={"action": "answer", "id": rid, "yes": True})
    t = _targets(ru, gid, "russia", "naval_move", "black_sea", ["russia_sq"], to="east_med")["targets"][0]
    assert t["ok"] and not any("permission" in w for w in t["warn"]), t
    _move(ru, gid, "russia", "naval_move", "black_sea", "east_med", ["russia_sq"])
    lines = [ln.action_data for ln in _journal(db, gid, "ie_passage")]
    assert [x["act"] for x in lines] == ["ask", "answer"] and lines[1]["yes"] is True
    # the Ottoman Empire itself needs nobody
    _edit(db, gid, add=[{"type": "ottoman_sq", "space": "black_sea"}])
    st = copy.deepcopy(_gv(db, gid)["ie_seq"])
    st["impulse"]["active"] = "ottoman"
    _set(db, gid, ie_seq=st)
    assert _targets(ot, gid, "ottoman", "naval_move", "black_sea", ["ottoman_sq"], to="east_med")["targets"][0]["ok"]


def test_suez_and_denmark_are_denied_by_their_holder(new_game, admin_api, db):
    gid = _impulse(new_game, admin_api, db, power="uk", rules={"move": "enforce", "cp": "enforce"})
    uk, ot = _pl("uk"), _pl("ottoman")
    # the canal built (the event box's counter on its second side)
    _edit(db, gid, add=[{"type": "uk_sq", "space": "east_med"}],
          drop=lambda m: False)
    ms = _markers(db, gid)
    for m in ms:
        if m["type"] == "suez":
            m["face"] = 1
    _set(db, gid, ie_markers=ms)
    assert _targets(uk, gid, "uk", "naval_move", "east_med", ["uk_sq"], to="indian")["targets"][0]["ok"]
    # Egypt: the Ottoman Empire's (its colour) once the independent Egyptian marker is not there
    holder = ot("GET", f"/games/{gid}/ie/passage").json()["holders"]["suez"]
    if holder != "ottoman":
        _edit(db, gid, add=[{"type": "ottoman_infl", "space": "egypt", "face": 1}])
    r = ot("POST", f"/games/{gid}/ie/passage", params={"faction": "ottoman"},
           json={"action": "deny", "passage": "suez", "to": "uk"})
    assert r.json()["ok"]
    t = _targets(uk, gid, "uk", "naval_move", "east_med", ["uk_sq"], to="indian")["targets"][0]
    assert t["ok"] and any("denies you passage" in w for w in t["warn"])       # a reading (question 29)
    # only the holder denies
    r = _pl("france")("POST", f"/games/{gid}/ie/passage", params={"faction": "france"},
                      json={"action": "deny", "passage": "suez", "to": "uk"}, ok=False)
    assert r.status_code == 400
    ot("POST", f"/games/{gid}/ie/passage", params={"faction": "ottoman"}, json={"action": "lift", "passage": "suez", "to": "uk"})
    assert _targets(uk, gid, "uk", "naval_move", "east_med", ["uk_sq"], to="indian")["targets"][0]["ok"]
    # Denmark: a block bites only while Denmark is at war (3.4.2)
    from app.castle.games.ie import passage as P
    from app.castle.games.ie.relations import relations, War
    gv = _gv(db, gid)
    gv = dict(gv, ie_passage={"turn": 1, "requests": [], "denials": [{"passage": "denmark", "by": "germany", "to": "uk"}]})
    gv["ie_markers"] = gv["ie_markers"] + [{"kind": "piece", "type": "germany_dipl", "space": "denmark", "face": 1}]
    rel = relations(gv)
    assert P.holder(rel, "denmark") == "germany"
    assert P.problem(gv, rel, 1, "uk", "north_atlantic", "baltic") is None           # at peace: no block
    rel_war = relations(gv, wars=[War(sides=(frozenset({"germany", "denmark"}), frozenset({"france"})))])
    p = P.problem(gv, rel_war, 1, "uk", "north_atlantic", "baltic")
    assert p and not p["hard"] and "3.4.2" in p["msg"]


# ── pacification (12.11, F-6) ────────────────────────────────────────────────

def test_pacification_rolls_and_takes_control(new_game, admin_api, db):
    gid = _impulse(new_game, admin_api, db, power="france", rules={"move": "enforce", "cp": "enforce"})
    fr = _pl("france")
    p = fr("GET", f"/games/{gid}/ie/move/place", params={"faction": "france", "place": "algeria"}).json()
    pac = p["pacify"]
    assert pac["ok"] and pac["cp"] == 1 and pac["target"] == 10 and pac["value"] == 0 and pac["drm"] >= 1   # the Zouaves
    m = fr("GET", f"/games/{gid}/ie/impulse/menu", params={"faction": "france"}).json()
    assert any(o["kind"] == "pacify" and o["args"]["space"] == "algeria" and o["ok"] for o in m["options"])
    out = _act(fr, gid, "france", "pacify", space="algeria").json()
    assert len(out["dice"]) == 2 and out["cp"] == 1 and _left(db, gid) == 9
    pac_after = [m for m in _markers(db, gid) if m["type"] == "pacification" and m["space"] == "algeria"]
    if out["success"]:
        assert not pac_after
    else:
        assert pac_after and pac_after[0]["face"] == 1
    line = _journal(db, gid, "ie_pacify")[-1].action_data
    assert line["dice"] == out["dice"] and "Algeria" in line["text"] and line["total"] == out["total"]
    # the dice tray shows the roll ("IE 12.11 ...")
    tray = fr("GET", f"/games/{gid}/last-roll").json()
    assert any(g["why"].startswith("IE 12.11 pacification of Algeria") for r in tray["rolls"] for g in r["groups"])
    # once a space an impulse
    if not out["success"]:
        r = _act(fr, gid, "france", "pacify", ok=False, space="algeria")
        assert r.status_code == 400 and "once a space an impulse" in r.json()["detail"]


def test_pacification_of_an_influenced_space_and_its_marker(new_game, admin_api, db):
    gid = _impulse(new_game, admin_api, db, power="france", rules={"move": "enforce", "cp": "enforce"})
    fr = _pl("france")
    # an EF moved (12.10) into West Africa, where France has influence: the marker 0 comes in
    _act(fr, gid, "france", "ef", what="build", space="west_africa")
    assert [m.get("face", 0) for m in _markers(db, gid) if m["type"] == "pacification" and m["space"] == "west_africa"] == [0]
    # a certain success: the marker at 6 (2d6 + 6 >= 10 needs 4: not certain), so force the dice by the marker
    ms = _markers(db, gid)
    for m in ms:
        if m["type"] == "pacification" and m["space"] == "west_africa":
            m["face"] = 6
    _set(db, gid, ie_markers=ms)
    for _ in range(4):
        out = _act(fr, gid, "france", "pacify", space="west_africa").json()
        if out["success"]:
            break
        st = copy.deepcopy(_gv(db, gid)["ie_seq"])
        st["impulse"]["once"]["pacified"] = []
        _set(db, gid, ie_seq=st)
    assert out["success"]
    ms = _markers(db, gid)
    assert {"kind": "piece", "type": "france_infl", "space": "west_africa", "face": 1} in ms
    assert not [m for m in ms if m["type"] == "pacification" and m["space"] == "west_africa"]
    # rebels first (12.12.1); another player's influence: IE-R11, open (a warning in "warn")
    admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"rules": {"move": "warn"}})
    _edit(db, gid, add=[{"type": "france_ef", "space": "morocco"}, {"type": "uk_infl", "space": "morocco"}])
    p = fr("GET", f"/games/{gid}/ie/move/place", params={"faction": "france", "place": "morocco"}).json()["pacify"]
    assert p["ok"] and any("IE-R11" in w for w in p["warn"])
    _edit(db, gid, add=[{"type": "m_mahdi_army", "space": "morocco"}])
    p = fr("GET", f"/games/{gid}/ie/move/place", params={"faction": "france", "place": "morocco"}).json()["pacify"]
    assert any("12.12.1" in w for w in p["warn"])


def test_pacification_marker_leaves_with_the_units(new_game, admin_api, db):
    gid = _impulse(new_game, admin_api, db, power="france", rules={"move": "enforce", "cp": "enforce"})
    fr = _pl("france")
    _edit(db, gid, add=[{"type": "france_army_5", "space": "algeria"}, {"type": "france_infl", "space": "morocco"}])

    def pac(sid):
        return [m.get("face", 0) for m in _markers(db, gid) if m["type"] == "pacification" and m["space"] == sid]
    # into an uncontrolled space with France's influence: the marker 0 placed on entry (12.11)
    _move(fr, gid, "france", "redeploy", "algeria", "morocco", ["france_army_5"])
    assert pac("morocco") == [0]
    assert "pacification marker 0 placed in Morocco" in _journal(db, gid, "ie_move")[-1].action_data["text"]
    # the last land unit leaves: the marker goes (a new action: the army has moved in this one)
    _move(fr, gid, "france", "redeploy", "morocco", "algeria", ["france_army_5"])
    assert pac("morocco") == [] and _left(db, gid) == 8
    assert "removed from Morocco" in _journal(db, gid, "ie_move")[-1].action_data["text"]
    # Algeria is France's: its marker stays while the Zouaves come and go
    _move(fr, gid, "france", "redeploy", "algeria", "morocco", ["france_zouave"])
    assert pac("algeria") == [0] and pac("morocco") == [0]


def test_a_game_without_the_sequence_is_untouched(new_game, admin_api, db):
    gid = new_game("ie")["id"]
    _set(db, gid, ie_seq=None)
    r = admin_api("GET", f"/games/{gid}/ie/move/place", params={"faction": "germany", "place": "berlin"}).json()
    assert r == {"on": False}
    r = admin_api("GET", f"/games/{gid}/ie/move/targets",
                  params={"faction": "germany", "kind": "redeploy", "from": "berlin", "picks": '["germany_army_1"]'}).json()
    assert r["on"] is False
    r = admin_api("POST", f"/games/{gid}/ie/passage", params={"faction": "russia"},
                  json={"action": "ask", "passage": "dardanelles"}, ok=False)
    assert r.status_code == 400
    r = _act(admin_api, gid, "germany", "redeploy", ok=False, **{"from": "berlin", "to": "prussia",
                                                                   "picks": ["germany_army_1"]})
    assert r.status_code == 400 and "sequence is off" in r.json()["detail"]

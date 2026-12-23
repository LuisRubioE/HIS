"""IE-2b: the influence side of the peacetime CP actions (castle/games/ie/influence.py;
docs/CASTLE_IE_REGLAS_DISENO.md, IE-2): influence and diplomacy markers placed and
removed (12.5, 12.6, IE-R9), the MPIT (12.7), minor alliances made and removed (12.8,
12.9, IE-R13) and Austria's special actions (33.4), as real actions that move the
markers as the map does by hand, spend the impulse's CP and leave one journal line.
The menu, the map's panel and the POST give one verdict (P1); "warn" notes, "enforce"
refuses a player and never the moderator; a game without the sequence, or without the
map, is as before."""
import copy
import json
import os

import pytest

from app.castle import models as cm
from app.castle.games.ie import influence as INF
from app.castle.games.ie import sequence as S
from tests.seeding import IE_WARN  # noqa: E402

IE_RULES = IE_WARN      # written for the "warn" start (tests/conftest.py, new_game)

POWERS = list(S.ORDER)
SEAT = {f: f"p{i + 1}" for i, f in enumerate(POWERS)}
BOARD = json.load(open(os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "castle", "static", "data",
                                    "ie-board.json")))
INITIAL = BOARD["initialMarkers"]
_P = {}


@pytest.fixture(autouse=True)
def _players(player_api):
    _P["f"] = player_api


def _pl(f):
    return _P["f"](SEAT[f])


def _finish_diplomacy(admin_api, gid):
    for _ in range(20):
        d = admin_api("GET", f"/games/{gid}/diplomacy").json()
        if d.get("status") != "active":
            return
        _pl(d["current_proposer_faction"])("POST", f"/games/{gid}/diplomacy/end-round")


def _game(new_game, admin_api, markers=None, rules=None, board=True):
    gid = new_game("ie")["id"]
    _finish_diplomacy(admin_api, gid)
    admin_api("PATCH", f"/games/{gid}/variables",              # every new game starts on the map
              json={"game_variables": {"ie_board": True, "ie_markers": markers or copy.deepcopy(INITIAL)}
                    if board else {"ie_board": False}})
    if rules:
        admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"rules": rules})
    return gid


def _act(api, gid, f, kind, ok=True, **args):
    return api("POST", f"/games/{gid}/ie/action", params={"faction": f}, json={"kind": kind, "args": args}, ok=ok)


def _impulse(admin_api, gid, f, db, cp=6):
    """f plays a card for its CP (out of turn is only a warning in "warn"; the moderator
    plays it for f otherwise) and the ledger is given cp CP to spend."""
    hand = [c for c in admin_api("GET", f"/games/{gid}/hand", params={"faction": f}).json()
            if c["state"] == "in_hand" and not c["card"]["is_home_card"] and not c["card"].get("mandatory_event")
            and (c["card"].get("card_type") or "") not in ("mandatory", "response", "combat")]
    admin_api("POST", f"/games/{gid}/cards/{hand[0]['id']}/play", params={"faction": f}, json={"play_type": "ops"})
    db.expire_all()
    g = db.get(cm.CastleGame, gid)
    gv = dict(g.game_variables)
    st = copy.deepcopy(gv["ie_seq"])
    assert st["impulse"]["active"] == f and st["impulse"]["open"]
    st["impulse"]["cp"]["total"] = cp
    gv["ie_seq"] = st
    g.game_variables = gv
    db.commit()


def _end(api, gid, f):
    _act(api, gid, f, "end_impulse")


def _markers(admin_api, gid):
    return admin_api("GET", f"/games/{gid}").json()["game_variables"]["ie_markers"]


def _seq(admin_api, gid):
    return admin_api("GET", f"/games/{gid}/ie/seq").json()


def _journal(db, gid, kind):
    db.expire_all()
    return [r.action_data for r in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type=kind)
            .order_by(cm.CastleActionLog.id).all()]


def _place(api, gid, f, place):
    return api("GET", f"/games/{gid}/ie/place/menu", params={"faction": f, "place": place}).json()


def _strip(ms):
    return sorted(json.dumps(m, sort_keys=True) for m in ms)


# ── the board, as the map stores it ──────────────────────────────────────────

def test_influence_and_diplomacy_move_the_markers_as_the_map_does(new_game, admin_api, db):
    gid = _game(new_game, admin_api)
    ge = _pl("germany")
    _impulse(admin_api, gid, "germany", db, cp=6)
    before = _markers(admin_api, gid)
    out = _act(ge, gid, "germany", "influence_place", space="morocco").json()
    assert out["left"] == 5 and not out["warnings"]
    after = _markers(admin_api, gid)
    # one counter more, exactly as ie-map.js adds it from the pool (no "face" on its front)
    assert _strip(after) == _strip(before + [{"kind": "piece", "type": "germany_infl", "space": "morocco"}])
    # the ledger computed the CP, and one journal line says it
    led = _seq(admin_api, gid)["seq"]["impulse"]["cp"]
    assert led["spent"] == 1 and led["lines"][-1]["kind"] == "influence"
    j = _journal(db, gid, "ie_influence")
    assert len(j) == 1 and j[0]["kind"] == "influence_place" and j[0]["cp"] == 1 and "Morocco" in j[0]["text"]
    # a removal in the same impulse (IE-R9: one placement, one removal)
    _act(ge, gid, "germany", "influence_remove", space="west_africa", owner="france")
    assert not any(m["type"] == "france_infl" and m["space"] == "west_africa" for m in _markers(admin_api, gid))
    _end(ge, gid, "germany")
    # the next impulse: diplomacy in a minor, then the alliance
    _impulse(admin_api, gid, "germany", db, cp=6)
    _act(ge, gid, "germany", "diplomacy_place", space="denmark")
    assert {"kind": "piece", "type": "germany_dipl", "space": "denmark"} in _markers(admin_api, gid)
    _act(ge, gid, "germany", "minor_alliance", space="denmark")
    m = next(m for m in _markers(admin_api, gid) if m["type"] == "germany_dipl" and m["space"] == "denmark")
    assert m.get("face") == 1                      # the ally side (12.8)
    led = _seq(admin_api, gid)["seq"]["impulse"]["cp"]
    assert led["spent"] == 4                        # 1 + 3


def test_the_mpit_adds_to_any_power_s_marker_and_turns_it_at_ten(new_game, admin_api, db):
    gid = _game(new_game, admin_api)
    ge = _pl("germany")
    _impulse(admin_api, gid, "germany", db, cp=10)
    _act(ge, gid, "germany", "mpit", target="russia", track="ta", cp=4)
    _act(ge, gid, "germany", "mpit", target="russia", track="ta", cp=4)        # not limited (12.7)
    m = next(m for m in _markers(admin_api, gid) if m["type"] == "russia_mpit_ta")
    assert m["space"] == "mpit.russia.8" and not m.get("face")
    _act(ge, gid, "germany", "mpit", target="russia", track="ta", cp=2)
    m = next(m for m in _markers(admin_api, gid) if m["type"] == "russia_mpit_ta")
    assert m["space"] == "mpit.russia.10" and not m.get("face")
    from app.castle.games.ie import alliances as AL
    assert AL.influence(_markers(admin_api, gid), "russia")["ta"] == 10
    _end(ge, gid, "germany")
    _impulse(admin_api, gid, "germany", db, cp=4)
    _act(ge, gid, "germany", "mpit", target="russia", track="ta", cp=3)
    ms = _markers(admin_api, gid)
    m = next(m for m in ms if m["type"] == "russia_mpit_ta")
    assert m["space"] == "mpit.russia.3" and m["face"] == 1 and AL.influence(ms, "russia")["ta"] == 13
    # Italy is not on the track before it unifies; 5 CP is not an MPIT action
    r = _act(ge, gid, "germany", "mpit", ok=False, target="russia", track="te", cp=5)
    assert r.status_code == 400 and "1 to 4" in r.json()["detail"]


def test_removing_an_alliance_costs_3_with_naval_supremacy(new_game, admin_api, db):
    ms = copy.deepcopy(INITIAL)
    for m in ms:
        if m["type"] == "uk_dipl" and m["space"] == "belgium":
            m["face"] = 1                                       # the UK allied with Belgium
    gid = _game(new_game, admin_api, markers=ms)
    ge = _pl("germany")
    _impulse(admin_api, gid, "germany", db, cp=8)
    o = next(o for o in _place(ge, gid, "germany", "belgium")["options"] if o["kind"] == "minor_alliance_remove")
    assert o["cp"] == 4 and o["ok"]
    # three German squadrons in the North Atlantic, Belgium's port, against the UK's (IE-R13)
    uk_there = sum(1 for m in ms if m["space"] == "north_atlantic" and BOARD["pieces"][m["type"]]["group"] == "naval"
                   and BOARD["pieces"][m["type"]].get("power") == "uk")
    ms2 = _markers(admin_api, gid) + [{"kind": "piece", "type": "germany_sq", "space": "north_atlantic"}
                                      for _ in range(uk_there + 1)]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"ie_markers": ms2}})
    o = next(o for o in _place(ge, gid, "germany", "belgium")["options"] if o["kind"] == "minor_alliance_remove")
    assert o["cp"] == 3
    _act(ge, gid, "germany", "minor_alliance_remove", space="belgium", owner="uk")
    m = next(m for m in _markers(admin_api, gid) if m["type"] == "uk_dipl")
    assert m["space"] == "belgium" and not m.get("face")       # back to its diplomacy side
    assert _seq(admin_api, gid)["seq"]["impulse"]["cp"]["spent"] == 3
    assert "naval supremacy" in _journal(db, gid, "ie_influence")[-1]["text"]


def test_austria_grants_rights_expands_citizenship_and_incorporates(new_game, admin_api, db):
    ms = copy.deepcopy(INITIAL) + [{"kind": "piece", "type": "austria_dipl", "space": "romania", "face": 1}]
    ms = [m for m in ms if not (m["type"] == "russia_dipl" and m["space"] == "romania")]
    gid = _game(new_game, admin_api, markers=ms)
    au = _pl("austria")
    _impulse(admin_api, gid, "austria", db, cp=60)
    _act(au, gid, "austria", "au_grant_rights", nat="romanian")
    assert {"kind": "piece", "type": "austria_citizenship", "space": "pd.austria.citizenship.romanian"} \
        in _markers(admin_api, gid)
    # the incorporation needs full citizenship: "warn" notes it
    opts = _place(au, gid, "austria", "romania")["options"]
    inc = next(o for o in opts if o["kind"] == "au_incorporate")
    assert inc["ok"] and any("full citizenship" in w for w in inc["warn"])
    for _ in range(15):                         # roll until the Romanians are citizens (≥ 3 on a die)
        cit = next((m for m in _markers(admin_api, gid) if m["type"] == "austria_citizenship"), None)
        if cit.get("face") == 1:
            break
        _act(au, gid, "austria", "au_citizenship", nat="romanian", stability=False)   # not once an impulse
    j = [x for x in _journal(db, gid, "ie_influence") if x["kind"] == "au_citizenship"]
    assert j and all(x["target"] == 3 and 1 <= x["die"] <= 6 and x["success"] == (x["die"] >= 3) for x in j)
    assert cit.get("face") == 1
    inc = next(o for o in _place(au, gid, "austria", "romania")["options"] if o["kind"] == "au_incorporate")
    assert inc["ok"] and not inc["warn"]
    _act(au, gid, "austria", "au_incorporate", minor="romania")
    ms = _markers(admin_api, gid)
    assert {"kind": "piece", "type": "austria_infl", "space": "romania", "face": 1} in ms
    assert not any(m["type"] == "austria_dipl" and m["space"] == "romania" for m in ms)
    from app.castle.hand_sizes import _ie_control_of
    assert _ie_control_of(ms, "romania") == "austria"


def test_citizenship_with_the_stability_drm(new_game, admin_api, db):
    ms = copy.deepcopy(INITIAL) + [
        {"kind": "piece", "type": "austria_citizenship", "space": "pd.austria.citizenship.czech"},
        {"kind": "piece", "type": "austria_citizenship", "space": "pd.austria.citizenship.hungarian", "face": 1}]
    gid = _game(new_game, admin_api, markers=ms)
    au = _pl("austria")
    _impulse(admin_api, gid, "austria", db, cp=3)
    _act(au, gid, "austria", "au_citizenship", nat="czech", stability=True)
    j = _journal(db, gid, "ie_influence")[-1]
    assert j["target"] == 4 and j["drm"] == 2 and j["stability"] == {"from": 3, "to": 2}
    assert j["success"] == (j["die"] + 2 >= 4) and "Unstable Situation" in j["text"]
    stab = next(m for m in _markers(admin_api, gid) if m["type"] == "austria_stability")
    assert stab["space"] == "pd.austria.stability.2"
    # only Austria-Hungary: a hard refusal, whatever the mode
    ge = _pl("germany")
    _end(au, gid, "austria")
    _impulse(admin_api, gid, "germany", db, cp=3)
    r = _act(ge, gid, "germany", "au_grant_rights", ok=False, nat="polish")
    assert r.status_code == 400 and "Only Austria-Hungary" in r.json()["detail"]


# ── IE-R9, warn and enforce, the moderator ───────────────────────────────────

def test_one_placement_and_one_removal_an_impulse(new_game, admin_api, db):
    gid = _game(new_game, admin_api)
    ge = _pl("germany")
    _impulse(admin_api, gid, "germany", db, cp=6)
    _act(ge, gid, "germany", "influence_place", space="morocco")
    # "warn": a second placement, of either kind, is accepted and noted
    w = _act(ge, gid, "germany", "diplomacy_place", space="denmark").json()["warnings"]
    assert any("IE-R9" in x for x in w)
    _act(ge, gid, "germany", "diplomacy_remove", space="piedmont", owner="france")
    w = _act(ge, gid, "germany", "influence_remove", space="west_africa", owner="france").json()["warnings"]
    assert any("IE-R9" in x for x in w)
    assert any("IE-R9" in (x or {}).get("warning", "") for x in _journal(db, gid, "ie_seq_warning"))
    # the MPIT is not limited
    assert not _act(ge, gid, "germany", "mpit", target="germany", track="ta", cp=1).json()["warnings"]
    _end(ge, gid, "germany")
    # "enforce": refused, with the reason the menu gave
    admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"rules": {"influence": "enforce"}})
    _impulse(admin_api, gid, "germany", db, cp=6)
    _act(ge, gid, "germany", "influence_place", space="cameroon")
    o = next(o for o in _place(ge, gid, "germany", "nigeria")["options"] if o["kind"] == "influence_place")
    assert not o["ok"] and "IE-R9" in o["why"]
    r = _act(ge, gid, "germany", "influence_place", ok=False, space="nigeria")
    assert r.status_code == 400 and r.json()["detail"] == o["why"]
    # the moderator, acting for Germany, is never refused a soft rule (P9)
    _act(admin_api, gid, "germany", "influence_place", space="nigeria")


def test_warn_notes_and_enforce_refuses_a_controlled_space(new_game, admin_api, db):
    gid = _game(new_game, admin_api)
    ge = _pl("germany")
    _impulse(admin_api, gid, "germany", db, cp=6)
    out = _act(ge, gid, "germany", "influence_place", space="bavaria").json()
    assert any("12.5.1" in w for w in out["warnings"])
    _end(ge, gid, "germany")
    admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"rules": {"influence": "enforce"}})
    _impulse(admin_api, gid, "germany", db, cp=6)
    r = _act(ge, gid, "germany", "influence_place", ok=False, space="saxony")
    assert r.status_code == 400 and "uncontrolled" in r.json()["detail"]
    # "off": nothing said
    admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"rules": {"influence": "off"}})
    assert not _act(ge, gid, "germany", "influence_place", space="saxony").json()["warnings"]


def test_the_rules_of_12_5_and_12_6(new_game, admin_api, db):
    ms = copy.deepcopy(INITIAL) + [{"kind": "piece", "type": "germany_infl", "space": "cameroon"},
                                   {"kind": "piece", "type": "france_infl", "space": "morocco"},
                                   {"kind": "piece", "type": "france_army_9", "space": "morocco"}]
    gid = _game(new_game, admin_api, markers=ms, rules={"influence": "enforce"})
    ge = _pl("germany")
    _impulse(admin_api, gid, "germany", db, cp=6)
    why = lambda place, kind, **a: next(o for o in _place(ge, gid, "germany", place)["options"]
                                        if o["kind"] == kind and all(o["args"].get(k) == v for k, v in a.items()))
    o = why("nigeria", "influence_place")                                  # 12.5.2, a reading (question 11): it warns
    assert o["ok"] and any("Africa map until the Berlin Conference" in w for w in o["warn"])
    assert "one player a space" in why("morocco", "influence_place")["why"]                           # 12.5.1
    o = why("morocco", "influence_remove", owner="france")                 # 12.6, a reading (question 12): it warns
    assert o["ok"] and any("another player's unit" in w for w in o["warn"])
    assert "named after it" not in str(why("piedmont", "diplomacy_place"))
    assert "one player a space" in why("piedmont", "diplomacy_place")["why"]                          # 12.5.3
    assert not any(o["kind"] == "diplomacy_place" for o in _place(ge, gid, "germany", "manchuria")["options"]
                   if o["ok"])                                                                           # Qing
    # the Berlin Conference lifts the African limit and protects African influence
    admin_api("POST", f"/games/{gid}/ie/effects", json={"key": "berlin_conference", "on": True})
    assert why("nigeria", "influence_place")["ok"] and not why("nigeria", "influence_place")["warn"]
    o = why("west_africa", "influence_remove", owner="france")             # a reading too (question 11)
    assert o["ok"] and any("Berlin Conference" in w for w in o["warn"])


# ── P1: the menu, the map's panel and the POST agree ─────────────────────────

def test_every_refused_option_is_refused_with_its_reason_and_an_offered_one_accepted(new_game, admin_api, db):
    gid = _game(new_game, admin_api, rules={"influence": "enforce", "cp": "enforce", "order": "enforce"})
    _impulse(admin_api, gid, "germany", db, cp=2)
    for f in ("germany", "austria"):
        api = _pl(f)
        menu = api("GET", f"/games/{gid}/ie/impulse/menu", params={"faction": f}).json()
        opts = [o for o in menu["options"] if o.get("group") in INF.KINDS]
        for place in ("morocco", "denmark", "piedmont", "west_africa", "mpit.russia.0",
                      "pd.austria.citizenship.czech", "vienna"):
            opts += _place(api, gid, f, place)["options"]
        assert opts
        if f == "austria":
            assert all(not o["ok"] for o in opts)        # not Austria's impulse: nothing offered
        for o in [o for o in opts if not o["ok"]][:60]:
            r = _act(api, gid, f, o["kind"], ok=False, **o["args"])
            assert r.status_code == 400 and r.json()["detail"] == o["why"], (o, r.json())
    ok = [o for o in _place(_pl("germany"), gid, "germany", "morocco")["options"] if o["ok"]]
    assert ok and ok[0]["kind"] == "influence_place"
    _act(_pl("germany"), gid, "germany", ok[0]["kind"], **ok[0]["args"])
    # 2 CP: 1 left, so a 3-CP alliance is refused in "enforce" (the ledger, group cp)
    o = next(o for o in _place(_pl("germany"), gid, "germany", "mpit.germany.0")["options"]
             if o["args"]["cp"] == 2)
    assert not o["ok"] and "spends" in o["why"]


def test_declared_spending_gives_way_to_the_actions_where_the_map_is_in_use(new_game, admin_api, db):
    gid = _game(new_game, admin_api)
    _impulse(admin_api, gid, "germany", db, cp=4)
    menu = admin_api("GET", f"/games/{gid}/ie/impulse/menu", params={"faction": "germany"}).json()
    spends = {o["args"]["action"] for o in menu["options"] if o["kind"] == "spend"}
    assert "influence" not in spends and "mpit" not in spends and "rebel_battle" in spends
    assert not {"redeploy", "naval_move", "pacification"} & spends          # IE-4: actions of their own
    w = _act(_pl("germany"), gid, "germany", "spend", action="influence", cp=1).json()["warnings"]
    assert any("action of its own" in x for x in w)
    # without the map: the actions cannot be taken, the CP are declared as before
    gid2 = _game(new_game, admin_api, board=False)
    _impulse(admin_api, gid2, "germany", db, cp=4)
    menu = admin_api("GET", f"/games/{gid2}/ie/impulse/menu", params={"faction": "germany"}).json()
    assert "influence" in {o["args"]["action"] for o in menu["options"] if o["kind"] == "spend"}
    assert not any(o.get("group") in INF.KINDS for o in menu["options"])
    r = _act(_pl("germany"), gid2, "germany", "influence_place", ok=False, space="morocco")
    assert r.status_code == 400 and "map is not in use" in r.json()["detail"]
    assert not _act(_pl("germany"), gid2, "germany", "spend", action="influence", cp=1).json()["warnings"]


def test_a_game_without_the_sequence_is_untouched(new_game, admin_api, db):
    gid = _game(new_game, admin_api)
    admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"on": False})
    assert _place(admin_api, gid, "germany", "morocco") == {"on": False}
    r = _act(_pl("germany"), gid, "germany", "influence_place", ok=False, space="morocco")
    assert r.status_code == 400 and "sequence is off" in r.json()["detail"]
    assert not _journal(db, gid, "ie_influence")


def test_the_rule_group_defaults_to_warn_and_new_games_store_what_they_did():
    assert S.mode({}, "influence") == "warn"
    assert S.mode({"ie_rules": {"order": "enforce"}}, "influence") == "warn"
    assert S.mode({"ie_rules": {"influence": "enforce"}}, "influence") == "enforce"
    assert "influence" not in S.DEFAULT_RULES

"""IE-2a, the BUILD side of the peacetime CP actions (games/ie/build.py): recruitment,
fleets and refits, forts (IE-R12), Expeditionary Forces, the counter mix, stacking,
manpower and reserves, as real server actions that change the map and spend from the
impulse's CP ledger. Through the API: the map's place panel, the impulse menu and the
POST give the same verdict (P1); "warn" notes and "enforce" refuses a player, never the
moderator; a game without the sequence is untouched."""
import copy

from sqlalchemy.orm.attributes import flag_modified

from app.castle import models as cm
from app.castle.games.ie import sequence as S
from tests.seeding import IE_WARN  # noqa: E402

IE_RULES = IE_WARN      # written for the "warn" start (tests/conftest.py, new_game)

POWERS = list(S.ORDER)
SEAT = {f: f"p{i + 1}" for i, f in enumerate(POWERS)}
_PLAYER = {}

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _players(player_api):
    _PLAYER["f"] = player_api


def _finish_diplomacy(admin_api, gid):
    for _ in range(20):
        d = admin_api("GET", f"/games/{gid}/diplomacy").json()
        if d.get("status") != "active":
            return
        _PLAYER["f"](SEAT[d["current_proposer_faction"]])("POST", f"/games/{gid}/diplomacy/end-round")


def _act(api, gid, f, kind, ok=True, **args):
    return api("POST", f"/games/{gid}/ie/action", params={"faction": f}, json={"kind": kind, "args": args}, ok=ok)


def _choose_homes(admin_api, gid):
    for f in POWERS:
        m = admin_api("GET", f"/games/{gid}/ie/impulse/menu", params={"faction": f}).json()
        o = next((o for o in m["options"] if o["kind"] == "home_card"), None)
        if o:
            _act(admin_api, gid, f, "home_card", **o["args"])


def _gv(db, gid):
    db.expire_all()
    return db.get(cm.CastleGame, gid).game_variables


def _set(db, gid, **kw):
    """Write game variables directly (a test's set-up)."""
    db.expire_all()
    g = db.get(cm.CastleGame, gid)
    gv = dict(g.game_variables)
    gv.update(copy.deepcopy(kw))
    g.game_variables = gv
    flag_modified(g, "game_variables")
    db.commit()


def _impulse(new_game, admin_api, db, power="germany", cp=10, rules=None):
    """A new game in the Action Phase, the Home Cards chosen, `power`'s impulse open with
    `cp` CP (a card played for its CP, its total then set for the test)."""
    gid = new_game("ie")["id"]
    _finish_diplomacy(admin_api, gid)
    _choose_homes(admin_api, gid)
    if power != "germany":            # its turn in the order (4.3), for the test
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


def _place(api, gid, f, place):
    return api("GET", f"/games/{gid}/ie/place-options", params={"faction": f, "place": place}).json()


def _opt(opts, kind, **match):
    for o in opts:
        if o["kind"] == kind and all(o["args"].get(k) == v for k, v in match.items()):
            return o
    raise AssertionError(f"no {kind} {match} in {[(o['kind'], o['args']) for o in opts]}")


def _markers(db, gid):
    return _gv(db, gid)["ie_markers"]


def _left(db, gid):
    return S.cp_left(_gv(db, gid)["ie_seq"])


def _journal(db, gid, kind):
    return db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type=kind).order_by(cm.CastleActionLog.id).all()


def test_recruit_from_the_map_puts_the_army_there_and_spends_the_cp(new_game, admin_api, player_api, db):
    gid = _impulse(new_game, admin_api, db)
    ge = player_api(SEAT["germany"])
    p = _place(ge, gid, "germany", "berlin")
    assert p["on"] and p["left"] == 10
    o = _opt(p["options"], "recruit", what="army", steps=2)
    assert o["ok"] and o["cp"] == 2 and o["args"]["counter"] == "germany_army_3" and "Berlin" in o["label"]
    # the manpower (2) is full already: a third standing army is a warning (7.2)
    assert any("manpower" in w for w in o["warn"])
    before = len(_markers(db, gid))
    out = _act(ge, gid, "germany", "recruit", **o["args"]).json()
    assert out["left"] == 8 and any("manpower" in w for w in out["warnings"])
    ms = _markers(db, gid)
    assert len(ms) == before + 1
    assert {"kind": "piece", "type": "germany_army_3", "space": "berlin"} in ms      # full: no face, as by hand
    assert _left(db, gid) == 8
    lines = _journal(db, gid, "ie_recruit")
    assert len(lines) == 1 and lines[0].action_data["text"].startswith("recruited Germany 3rd Army (2 steps) in Berlin")
    led = _gv(db, gid)["ie_seq"]["impulse"]["cp"]["lines"]
    assert led[-1]["kind"] == "recruit" and led[-1]["cp"] == 2
    # one step: the counter comes in reduced
    o = _opt(_place(ge, gid, "germany", "prussia")["options"], "recruit", what="army", steps=1)
    _act(ge, gid, "germany", "recruit", **o["args"])
    assert {"kind": "piece", "type": "germany_army_4", "space": "prussia", "face": 1} in _markers(db, gid)
    # and a step back on it
    o = _opt(_place(ge, gid, "germany", "prussia")["options"], "recruit", what="step", counter="germany_army_4")
    assert o["ok"] and o["cp"] == 1
    _act(ge, gid, "germany", "recruit", **o["args"])
    assert {"kind": "piece", "type": "germany_army_4", "space": "prussia"} in _markers(db, gid)
    assert _left(db, gid) == 6


def test_the_menu_and_the_place_panel_agree_with_the_server(new_game, admin_api, player_api, db):
    """P1: every build the menu or the panel offers is accepted; every one refused is
    refused with the same reason (in "enforce")."""
    gid = _impulse(new_game, admin_api, db, rules={"build": "enforce", "cp": "enforce"})
    ge = player_api(SEAT["germany"])
    m = ge("GET", f"/games/{gid}/ie/impulse/menu", params={"faction": "germany"}).json()
    kinds = {o["kind"] for o in m["options"]}
    assert {"recruit", "fleet", "fort", "ef"} <= kinds
    # the declared lines of these actions are gone from the menu: they are computed now
    assert not [o for o in m["options"] if o["kind"] == "spend" and o["args"]["action"] in ("recruit", "fleet", "fort", "ef")]
    # the other declared lines stay (influence since IE-2b, moves and pacification since IE-4 are
    # actions of their own too)
    assert [o for o in m["options"] if o["kind"] == "spend" and o["args"]["action"] == "rebel_battle"]
    refused = [o for o in m["options"] if o["kind"] in ("recruit", "fleet", "fort", "ef") and not o["ok"]]
    assert refused
    for o in refused:
        r = _act(ge, gid, "germany", o["kind"], ok=False, **o["args"])
        assert r.status_code == 400 and r.json()["detail"] == o["why"]
    for place in ("berlin", "paris", "prussia", "pd.germany.reserve", "baltic"):
        for o in _place(ge, gid, "germany", place)["options"]:
            if not o["ok"]:
                r = _act(ge, gid, "germany", o["kind"], ok=False, **o["args"])
                assert r.status_code == 400 and r.json()["detail"] == o["why"], (place, o)
    done = 0
    for _ in range(4):
        m = ge("GET", f"/games/{gid}/ie/impulse/menu", params={"faction": "germany"}).json()
        ok = [o for o in m["options"] if o["kind"] in ("recruit", "fleet", "fort", "ef") and o["ok"]]
        if not ok:
            break
        o = ok[done % len(ok)]
        _act(ge, gid, "germany", o["kind"], **o["args"])
        done += 1
    assert done >= 2


def test_warn_notes_enforce_refuses_the_player_and_never_the_moderator(new_game, admin_api, player_api, db):
    gid = _impulse(new_game, admin_api, db)
    ge = player_api(SEAT["germany"])
    # Paris is not Germany's: in "warn" the army goes in, with the warning in the journal
    o = _opt(_place(ge, gid, "germany", "paris")["options"], "recruit", what="army", steps=1)
    assert o["ok"] and any("not a home space of Germany" in w for w in o["warn"])
    _act(ge, gid, "germany", "recruit", **o["args"])
    assert any("not a home space" in (r.action_data or {}).get("warning", "") for r in _journal(db, gid, "ie_seq_warning"))
    # "enforce": refused, with the reason the panel gives
    admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"rules": {"build": "enforce"}})
    o = _opt(_place(ge, gid, "germany", "paris")["options"], "recruit", what="army", steps=1)
    assert not o["ok"] and "not a home space of Germany" in o["why"]
    r = _act(ge, gid, "germany", "recruit", ok=False, **o["args"])
    assert r.status_code == 400 and r.json()["detail"] == o["why"]
    # the moderator, acting for Germany, is never refused a rule (P9)
    o = _opt(_place(admin_api, gid, "germany", "paris")["options"], "recruit", what="army", steps=1)
    assert o["ok"]
    _act(admin_api, gid, "germany", "recruit", **o["args"])
    # "off": no warning at all
    admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"rules": {"build": "off"}})
    o = _opt(_place(ge, gid, "germany", "paris")["options"], "fort", what="build", level=1)
    assert o["ok"] and o["warn"] == []


def test_cp_and_impulse_are_the_ledgers(new_game, admin_api, player_api, db):
    gid = _impulse(new_game, admin_api, db, cp=1)
    ge, uk = player_api(SEAT["germany"]), player_api(SEAT["uk"])
    o = _opt(_place(ge, gid, "germany", "berlin")["options"], "recruit", what="army", steps=2)
    assert o["ok"] and any("1 (12.1)" in w or "has 1" in w for w in o["warn"])     # 2 CP in an impulse of 1: "cp" warns
    admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"rules": {"cp": "enforce"}})
    r = _act(ge, gid, "germany", "recruit", ok=False, **o["args"])
    assert r.status_code == 400 and "spends 2 CP" in r.json()["detail"]
    # not your impulse: hard, for a player and for the moderator acting for it
    o = _opt(_place(uk, gid, "uk", "london")["options"], "recruit", what="army", steps=1)
    assert not o["ok"] and "no impulse under way" in o["why"]
    for api in (uk, admin_api):
        assert _act(api, gid, "uk", "recruit", ok=False, **o["args"]).status_code == 400


def test_forts_only_where_the_player_controls_and_up_to_level_two(new_game, admin_api, player_api, db):
    gid = _impulse(new_game, admin_api, db, rules={"build": "enforce"})
    ge = player_api(SEAT["germany"])
    opts = _place(ge, gid, "germany", "westphalia")["options"]
    o = _opt(opts, "fort", what="build", level=2)
    assert o["ok"] and o["cp"] == 2
    _act(ge, gid, "germany", "fort", **o["args"])
    assert {"kind": "piece", "type": "fort", "space": "westphalia", "face": 1} in _markers(db, gid)
    # level 2 already: no upgrade (level 3 only by Impregnable), and no second fort
    opts = _place(ge, gid, "germany", "westphalia")["options"]
    up = _opt(opts, "fort", what="upgrade")
    assert not up["ok"] and "level 3 only by Impregnable" in up["why"]
    assert not [o for o in opts if o["kind"] == "fort" and o["args"]["what"] == "build"]
    r = _act(ge, gid, "germany", "fort", ok=False, what="build", space="westphalia", level=1)
    assert "one a space" in r.json()["detail"]
    # IE-R12: not in a space Germany does not control (Saxony, a minor); a reading (question 10):
    # it warns, even in "enforce"
    o = _opt(_place(ge, gid, "germany", "saxony")["options"], "fort", what="build", level=1)
    assert o["ok"] and any("IE-R12" in w for w in o["warn"])
    # a level 1 fort, then its upgrade (+1 CP)
    _act(ge, gid, "germany", "fort", what="build", space="berlin", level=1)
    up = _opt(_place(ge, gid, "germany", "berlin")["options"], "fort", what="upgrade")
    assert up["ok"] and up["cp"] == 1
    _act(ge, gid, "germany", "fort", **up["args"])
    assert {"kind": "piece", "type": "fort", "space": "berlin", "face": 1} in _markers(db, gid)
    # three forts at most (12.12)
    _act(ge, gid, "germany", "fort", what="build", space="prussia", level=1)
    o = _opt(_place(ge, gid, "germany", "pomerania")["options"], "fort", what="build", level=1)
    assert not o["ok"] and "3 at most" in o["why"]


def test_fleets_and_refits(new_game, admin_api, player_api, db):
    gid = _impulse(new_game, admin_api, db, power="uk")
    uk = player_api(SEAT["uk"])
    opts = _place(uk, gid, "uk", "london")["options"]
    sq = _opt(opts, "fleet", what="squadron", steps=2)
    dn = _opt(opts, "fleet", what="dreadnought", steps=2)
    assert sq["ok"] and sq["cp"] == 2 and dn["cp"] == 3
    assert any("Dreadnought (IE-099)" in w for w in dn["warn"])
    assert any("a port holds 4" in w for w in sq["warn"]) is False      # two squadrons in London: room for more
    _act(uk, gid, "uk", "fleet", **_opt(opts, "fleet", what="squadron", steps=1)["args"])
    ms = _markers(db, gid)
    assert sum(1 for m in ms if m["type"] == "uk_sq" and m["space"] == "london" and m.get("face") == 1) == 1
    o = _opt(_place(uk, gid, "uk", "london")["options"], "fleet", what="refit")
    assert o["ok"] and o["cp"] == 1
    _act(uk, gid, "uk", "fleet", **o["args"])
    assert not [m for m in _markers(db, gid) if m["type"] == "uk_sq" and m.get("face")]
    # Ireland's port is a home key, but not territorial (no land connection to London)
    o = _opt(_place(uk, gid, "uk", "canada")["options"], "fleet", what="squadron", steps=2)
    assert any("main map" in w for w in o["warn"])
    # a reduced ship in a naval box is never refitted there
    st = _markers(db, gid) + [{"kind": "piece", "type": "uk_sq", "space": "north_atlantic", "face": 1}]
    _set(db, gid, ie_markers=st)
    o = _opt(_place(uk, gid, "uk", "north_atlantic")["options"], "fleet", what="refit")
    assert any("never made in a naval box" in w for w in o["warn"])


def test_the_counter_mix_is_a_hard_limit(new_game, admin_api, player_api, db):
    gid = _impulse(new_game, admin_api, db, power="austria")
    au = player_api(SEAT["austria"])
    ms = _markers(db, gid) + [{"kind": "piece", "type": "austria_ef", "space": "vienna"}]
    _set(db, gid, ie_markers=ms)
    r = _act(au, gid, "austria", "ef", ok=False, what="build", space="vienna")
    assert r.status_code == 400 and "no Expeditionary Force left" in r.json()["detail"]
    # the moderator too: the counter is not there (hard)
    assert _act(admin_api, gid, "austria", "ef", ok=False, what="build", space="vienna").status_code == 400
    # nothing to offer: the panel does not list it
    assert not [o for o in _place(au, gid, "austria", "vienna")["options"] if o["kind"] == "ef"]
    # both Austrian squadrons in play: the next one is a Naval Arms Race counter, which
    # comes into play with that event only (E-7, 4.2)
    ms = _markers(db, gid) + [{"kind": "piece", "type": "austria_sq", "space": "croatia"} for _ in range(2)]
    _set(db, gid, ie_markers=ms)
    o = _opt(_place(au, gid, "austria", "croatia")["options"], "fleet", what="squadron", steps=2)
    assert o["args"]["counter"] == "austria_sq_nar" and any("Naval Arms Race" in w for w in o["warn"])
    # with both of those on the map too, there is no squadron left at all
    _set(db, gid, ie_markers=ms + [{"kind": "piece", "type": "austria_sq_nar", "space": "croatia"} for _ in range(2)])
    assert not [o for o in _place(au, gid, "austria", "croatia")["options"]
                if o["kind"] == "fleet" and o["args"]["what"] == "squadron"]
    r = _act(admin_api, gid, "austria", "fleet", ok=False, what="squadron", space="croatia", steps=2)
    assert "no squadron left" in r.json()["detail"]


def test_stacking_and_naval_bases_warn(new_game, admin_api, player_api, db):
    gid = _impulse(new_game, admin_api, db)
    ge = player_api(SEAT["germany"])
    ms = _markers(db, gid) + [{"kind": "piece", "type": t, "space": "berlin"} for t in ("germany_army_3", "germany_army_4")]
    _set(db, gid, ie_markers=ms)
    o = _opt(_place(ge, gid, "germany", "berlin")["options"], "recruit", what="army", steps=1)
    assert any("stacking limit there is 3" in w for w in o["warn"])
    # an EF may go into a naval base, an army never (3.2.8)
    assert not [o for o in _place(ge, gid, "germany", "gibraltar")["options"] if o["args"]["what"] == "army"]
    out = _act(ge, gid, "germany", "recruit", what="army", space="gibraltar", steps=1).json()
    assert any("never enter naval bases" in w for w in out["warnings"])
    o = _opt(_place(ge, gid, "germany", "gibraltar")["options"], "ef", what="build")
    assert not any("naval base" in w for w in o["warn"])


def test_reserves_and_elite_corps(new_game, admin_api, player_api, db):
    gid = _impulse(new_game, admin_api, db)
    ge = player_api(SEAT["germany"])
    opts = _place(ge, gid, "germany", "pd.germany.reserve")["options"]
    o = _opt(opts, "recruit", what="reserve", steps=1)
    # one reserve already, industry 1 and manpower 2: one more is over min(industry, manpower)
    assert any("at most 1" in w for w in o["warn"])
    _act(ge, gid, "germany", "recruit", **o["args"])
    assert {"kind": "piece", "type": "germany_army_7", "space": "pd.germany.reserve", "face": 1} in _markers(db, gid)
    o = _opt(_place(ge, gid, "germany", "pd.germany.reserve")["options"], "recruit", what="reserve_step")
    _act(ge, gid, "germany", "recruit", **o["args"])
    assert {"kind": "piece", "type": "germany_army_7", "space": "pd.germany.reserve"} in _markers(db, gid)
    # an Elite Corps goes with an army of yours
    ok = _opt(_place(ge, gid, "germany", "prussia")["options"], "recruit", what="ec")
    assert ok["cp"] == 2 and not ok["warn"]
    no = _opt(_place(ge, gid, "germany", "westphalia")["options"], "recruit", what="ec")
    assert any("with an army of yours" in w for w in no["warn"])
    _act(ge, gid, "germany", "recruit", **ok["args"])
    assert {"kind": "piece", "type": "germany_ec", "space": "prussia"} in _markers(db, gid)


def test_expeditionary_forces_build_move_and_the_zouaves(new_game, admin_api, player_api, db):
    gid = _impulse(new_game, admin_api, db, power="france", rules={"build": "enforce"})
    fr = player_api(SEAT["france"])
    # France's influence in West Africa (the set-up): an uncontrolled space with its influence
    o = _opt(_place(fr, gid, "france", "west_africa")["options"], "ef", what="build")
    assert o["ok"] and o["cp"] == 2
    _act(fr, gid, "france", "ef", **o["args"])
    assert {"kind": "piece", "type": "france_ef", "space": "west_africa"} in _markers(db, gid)
    # moved for 1 CP, no LoC, to a space France controls
    o = _opt(_place(fr, gid, "france", "algeria")["options"], "ef", what="move", **{"from": "west_africa"})
    assert o["ok"] and o["cp"] == 1
    _act(fr, gid, "france", "ef", **o["args"])
    assert {"kind": "piece", "type": "france_ef", "space": "algeria"} in _markers(db, gid)
    # not moved into a space held by another power; built there, a reading (question 5): it warns
    o = _opt(_place(fr, gid, "france", "berlin")["options"], "ef", what="move", **{"from": "algeria"})
    assert not o["ok"] and "held by Germany" in o["why"]
    o = _opt(_place(fr, gid, "france", "berlin")["options"], "ef", what="build")
    assert o["ok"] and any("held by Germany" in w for w in o["warn"])
    # the Zouaves, gone from the map, are rebuilt in Algeria only (33.3)
    ms = [m for m in _markers(db, gid) if m["type"] != "france_zouave"]
    _set(db, gid, ie_markers=ms)
    o = _opt(_place(fr, gid, "france", "algeria")["options"], "ef", what="rebuild", counter="france_zouave")
    assert o["ok"] and o["cp"] == 1
    no = _opt(_place(fr, gid, "france", "paris")["options"], "ef", what="rebuild", counter="france_zouave")
    assert not no["ok"] and "Algeria" in no["why"]
    _act(fr, gid, "france", "ef", **o["args"])
    assert {"kind": "piece", "type": "france_zouave", "space": "algeria"} in _markers(db, gid)


def test_a_game_without_the_sequence_is_untouched(new_game, admin_api, player_api, db):
    gid = _impulse(new_game, admin_api, db)
    admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"on": False})
    ge = player_api(SEAT["germany"])
    assert _place(ge, gid, "germany", "berlin") == {"on": False, "options": []}
    before = _markers(db, gid)
    r = _act(ge, gid, "germany", "recruit", ok=False, what="army", space="berlin", steps=2)
    assert r.status_code == 400 and "sequence is off" in r.json()["detail"]
    assert _markers(db, gid) == before and not _journal(db, gid, "ie_recruit")

"""The peacetime leftovers of IE-2, IE-6 and IE-8 (docs/CASTLE_IE_REGLAS_DISENO.md): a player's hand
edits of the markers the influence actions place (5.7, games/ie/free_edit.py), the Unstable
Situation after Expand Citizenship (N-3), the Third Republic's free CP (33.3), H-19 for building,
the national characteristics (R-1 to R-3) and the NG abilities (Napoleon's Legacy, Eastern
Ambitions) of games/ie/national.py. What the server does by itself sits behind ie_auto ("map",
"nat", "end"); a game without the sequence, or a live game without those switches, plays as
before."""
import copy

import pytest
from sqlalchemy.orm.attributes import flag_modified

from app.castle import models as cm
from app.castle.games.ie import free_edit as FE
from app.castle.games.ie import national as NAT
from app.castle.games.ie import sequence as S

from .test_ie_influence import (INITIAL, _act, _end, _game, _impulse, _journal, _markers, _pl,  # noqa: F401
                                _players, _seq)
from tests.seeding import IE_WARN  # noqa: E402

IE_RULES = IE_WARN      # written for the "warn" start (tests/conftest.py, new_game)

_ADDED = []


@pytest.fixture(autouse=True)
def _cleanup(db):
    yield
    if not _ADDED:
        return
    db.rollback()
    db.query(cm.CastleGameCardInstance).filter(cm.CastleGameCardInstance.card_id.in_(_ADDED)) \
        .delete(synchronize_session=False)
    db.query(cm.CastleCard).filter(cm.CastleCard.id.in_(_ADDED)).delete(synchronize_session=False)
    db.commit()
    _ADDED.clear()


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


def _hold_ng(db, gid, power, nid, secret=True):
    """The NG in power's hand (the test catalogue is synthetic: the card is added for the test)."""
    c = db.query(cm.CastleCard).filter_by(game_type_code="ie", card_natural_id=nid).first()
    if c is None:
        c = cm.CastleCard(game_type_code="ie", card_natural_id=nid, name=nid, card_type="objective",
                          deck_type="ng", ops_value=0, home_card_faction=power)
        db.add(c)
        db.flush()
        _ADDED.append(c.id)
    pl = next(p for p in db.get(cm.CastleGame, gid).players if p.faction == power)
    inst = cm.CastleGameCardInstance(game_id=gid, card_id=c.id, deck_type="ng", state="in_hand",
                                     held_by_player_id=pl.id, secret=secret)
    db.add(inst)
    db.commit()
    return inst.id


def _patch(api, gid, markers, base, f, ok=True):
    return api("PATCH", f"/games/{gid}/variables", params={"faction": f},
               json={"game_variables": {"ie_markers": markers}, "base": {"ie_markers": base}}, ok=ok)


def _with(ms, *add):
    return copy.deepcopy(ms) + [dict(m, kind="piece") for m in add]


# ── 5.7: a player's hand edits of the influence markers ─────────────────────

def test_the_markers_judged_and_the_difference():
    assert FE.covered("germany_infl") and FE.covered("uk_dipl") and FE.covered("italy_mpit_ta")
    assert FE.covered("austria_citizenship") and FE.covered("russia_mpit_neutral")
    assert not FE.covered("germany_army_1") and not FE.covered("m_italy_control") and not FE.covered("wtt")
    assert not FE.covered("austria_stability") and not FE.covered("imp")
    before = [{"type": "germany_infl", "space": "morocco"}, {"type": "germany_army_1", "space": "berlin"}]
    after = [{"type": "germany_infl", "space": "morocco", "face": 1}, {"type": "germany_army_1", "space": "saxony"}]
    added, taken = FE.changes(before, after)
    assert added == [("germany_infl", "morocco", 1)] and taken == [("germany_infl", "morocco", 0)]
    assert FE.changes(before, copy.deepcopy(before)) == ([], [])
    assert "Germany control in Morocco" in FE.describe(added, taken)


def test_a_players_hand_edit_warns_in_warn_and_in_enforce_a_reading(new_game, admin_api, db):
    gid = _game(new_game, admin_api)
    ge = _pl("germany")
    base = _markers(admin_api, gid)
    _patch(ge, gid, _with(base, {"type": "germany_infl", "space": "morocco"}), base, "germany")
    assert {"kind": "piece", "type": "germany_infl", "space": "morocco"} in _markers(admin_api, gid)
    w = _journal(db, gid, "ie_seq_warning")
    assert len(w) == 1 and "Morocco" in w[0]["warning"] and "influence actions" in w[0]["warning"]
    # a unit moved by hand is no business of this rule
    base = _markers(admin_api, gid)
    moved = copy.deepcopy(base)
    next(m for m in moved if m["type"] == "germany_army_1")["space"] = "saxony"
    _patch(ge, gid, moved, base, "germany")
    assert len(_journal(db, gid, "ie_seq_warning")) == 1
    # enforce: a reading (question 88, 23 Dec 2026), so it warns there too and is not refused
    admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"rules": {"influence": "enforce"}})
    base = _markers(admin_api, gid)
    _patch(ge, gid, _with(base, {"type": "germany_dipl", "space": "serbia"}), base, "germany")
    assert any(m["type"] == "germany_dipl" and m["space"] == "serbia" for m in _markers(admin_api, gid))
    w = _journal(db, gid, "ie_seq_warning")
    assert len(w) == 2 and "Serbia" in w[1]["warning"] and "influence actions" in w[1]["warning"]
    # turning one's own influence to its control side is a hand edit too
    base = _markers(admin_api, gid)
    flip = copy.deepcopy(base)
    next(m for m in flip if m["type"] == "germany_infl" and m["space"] == "morocco")["face"] = 1
    _patch(ge, gid, flip, base, "germany")
    assert len(_journal(db, gid, "ie_seq_warning")) == 3
    # the moderator's board is free
    base = _markers(admin_api, gid)
    _patch(admin_api, gid, _with(base, {"type": "germany_dipl", "space": "bulgaria"}), base, "moderator")
    assert any(m["type"] == "germany_dipl" and m["space"] == "bulgaria" for m in _markers(admin_api, gid))
    assert len(_journal(db, gid, "ie_seq_warning")) == 3
    # off: as before
    admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"rules": {"influence": "off"}})
    base = _markers(admin_api, gid)
    _patch(ge, gid, _with(base, {"type": "germany_dipl", "space": "greece"}), base, "germany")
    assert len(_journal(db, gid, "ie_seq_warning")) == 3


def test_hand_edits_where_the_rule_does_not_reach(new_game, admin_api, db):
    # a live game without "map" in ie_auto: as before, even in enforce
    gid = _game(new_game, admin_api, rules={"influence": "enforce"})
    _set(db, gid, ie_auto=["end", "move"])
    base = _markers(admin_api, gid)
    _patch(_pl("germany"), gid, _with(base, {"type": "germany_infl", "space": "morocco"}), base, "germany")
    assert not _journal(db, gid, "ie_seq_warning")
    # a game without the sequence
    gid = _game(new_game, admin_api)
    gv = _gv(db, gid)
    _set(db, gid, **{"ie_rules": {"influence": "enforce"}})
    g = db.get(cm.CastleGame, gid)
    g.game_variables = {k: v for k, v in gv.items() if k != "ie_seq"}
    db.commit()
    base = _markers(admin_api, gid)
    _patch(_pl("germany"), gid, _with(base, {"type": "germany_infl", "space": "morocco"}), base, "germany")
    assert not _journal(db, gid, "ie_seq_warning")
    assert "ie_seq" not in _gv(db, gid)


def test_an_event_is_resolved_by_hand():
    st = {"impulse": {"active": "germany", "open": True, "card": {"use": "event"}}, "pending": []}
    assert FE._event_exempt(st, "germany") and not FE._event_exempt(st, "uk")
    st["impulse"]["card"]["use"] = "cp"
    assert not FE._event_exempt(st, "germany")
    st["pending"] = [{"what": "event", "who": "uk", "card": "IE-001"}]
    assert FE._event_exempt(st, "uk")


# ── N-3: the Unstable Situation after Expand Citizenship ─────────────────────

def _au_ms():
    return copy.deepcopy(INITIAL) + [
        {"kind": "piece", "type": "austria_citizenship", "space": "pd.austria.citizenship.czech"}]


def test_expand_citizenship_paid_with_stability_rolls_the_unstable_situation(new_game, admin_api, db):
    gid = _game(new_game, admin_api, markers=_au_ms())
    _impulse(admin_api, gid, "austria", db, cp=3)
    _act(_pl("austria"), gid, "austria", "au_citizenship", nat="czech", stability=True)
    assert "rolled next" in _journal(db, gid, "ie_influence")[-1]["text"]
    roll = _journal(db, gid, "ie_end_stability")
    assert len(roll) == 1 and "Unstable Situation" in roll[0]["text"]


def test_without_end_in_ie_auto_the_unstable_situation_is_by_hand(new_game, admin_api, db):
    gid = _game(new_game, admin_api, markers=_au_ms())
    _set(db, gid, ie_auto=[])
    _impulse(admin_api, gid, "austria", db, cp=3)
    _act(_pl("austria"), gid, "austria", "au_citizenship", nat="czech", stability=True)
    assert "rolled by hand" in _journal(db, gid, "ie_influence")[-1]["text"]
    assert not _journal(db, gid, "ie_end_stability")


# ── 33.3: the Third Republic's free CP ───────────────────────────────────────

def _third_republic(db, gid, face=1):
    ms = copy.deepcopy(_gv(db, gid)["ie_markers"])
    g = next((m for m in ms if m["type"] == "france_government"), None)
    if g is None:
        ms.append({"kind": "piece", "type": "france_government", "space": "pd.france.events", "face": face})
    else:
        g["face"] = face
    _set(db, gid, ie_markers=ms)


def _choice(db, gid, kind):
    return next((p for p in _gv(db, gid)["ie_seq"].get("pending") or [] if p.get("kind") == kind), None)


def _mpit(db, gid, t):
    m = next(x for x in _gv(db, gid)["ie_markers"] if x["type"] == t)
    return int(m["space"].rsplit(".", 1)[1]) + (10 if m.get("face") == 1 else 0)


def test_the_third_republic_spends_two_free_cp_before_an_alliance_resolution(new_game, admin_api, db):
    gid = _game(new_game, admin_api)
    _third_republic(db, gid)
    fr = _pl("france")
    r = fr("POST", f"/games/{gid}/ie/alliance-resolution", json={"reason": "shifting_alliances"}).json()
    assert r["hold"]["power"] == "france"
    assert _gv(db, gid)["ie_alliance_res"]["queue"]                  # nobody resolved yet
    ch = _choice(db, gid, "nat_tr_cp")
    assert ch["who"] == "france" and ch["default"] == ["none"]
    assert any(o["id"] == "france.te.2" for o in ch["options"]) and any(o["id"] == "uk.ta.1" for o in ch["options"])
    # another power cannot answer it; a bad pick is refused (P1)
    bad = _act(_pl("germany"), gid, "germany", "end_choice", ok=False, id=ch["id"], picks=["france.te.1"])
    assert bad.status_code == 400
    assert _act(fr, gid, "france", "end_choice", ok=False, id=ch["id"], picks=["france.te.9"]).status_code == 400
    was_fr, was_uk = _mpit(db, gid, "france_mpit_te"), _mpit(db, gid, "uk_mpit_ta")
    _act(fr, gid, "france", "end_choice", id=ch["id"], picks=["france.te.1"])
    assert _mpit(db, gid, "france_mpit_te") == was_fr + 1
    ch2 = _choice(db, gid, "nat_tr_cp")
    assert ch2["id"] == ch["id"] + ".b" and not any(o["id"].endswith(".2") for o in ch2["options"])
    assert _gv(db, gid).get("ie_alliance_res")                       # still held
    _act(fr, gid, "france", "end_choice", id=ch2["id"], picks=["uk.ta.1"])
    gv = _gv(db, gid)
    assert not (gv.get("ie_alliance_res") or {}).get("hold")
    for _ in range(8):                                                # a tie (8.6) waits for its player
        pend = (_gv(db, gid).get("ie_alliance_res") or {}).get("pending")
        if not pend:
            break
        _pl(pend["power"])("POST", f"/games/{gid}/ie/alliance-choice", json={"kind": pend["ask"][0]},
                           params={"faction": pend["power"]})
    gv = _gv(db, gid)
    assert "ie_alliance_res" not in gv and _journal(db, gid, "ie_alliance_resolution_done")
    assert next(m for m in gv["ie_markers"] if m["type"] == "france_government")["face"] == 2
    assert gv["ie_tr_cp_turn"] == 1
    assert len([j for j in _journal(db, gid, "ie_end_choice") if j["kind"] == "nat_tr_cp"]) == 2
    del was_uk                                                        # the resolution reset the MPIT (8.6)
    # once a turn: the next resolution of the turn runs at once
    r = fr("POST", f"/games/{gid}/ie/alliance-resolution", json={"reason": "alliance_system"}).json()
    assert "hold" not in r and _choice(db, gid, "nat_tr_cp") is None


def test_the_third_republic_without_nat_or_under_the_second_empire(new_game, admin_api, db):
    gid = _game(new_game, admin_api)
    r = _pl("france")("POST", f"/games/{gid}/ie/alliance-resolution", json={"reason": "shifting_alliances"}).json()
    assert "hold" not in r and _choice(db, gid, "nat_tr_cp") is None            # the Second Empire
    gid = _game(new_game, admin_api)
    _third_republic(db, gid)
    _set(db, gid, ie_auto=["end", "move", "war", "gw"])
    r = _pl("france")("POST", f"/games/{gid}/ie/alliance-resolution", json={"reason": "shifting_alliances"}).json()
    assert "hold" not in r and _choice(db, gid, "nat_tr_cp") is None
    assert next(m for m in _gv(db, gid)["ie_markers"] if m["type"] == "france_government")["face"] == 1


def test_the_turn_advance_drops_the_free_cp(new_game, admin_api, db):
    gid = _game(new_game, admin_api)
    _third_republic(db, gid)
    _pl("france")("POST", f"/games/{gid}/ie/alliance-resolution", json={"reason": "shifting_alliances"})
    from app.castle import deck_engine as de
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    assert de._ie_alliance_run(db, game, None, "test", auto=True)["done"]
    db.commit()
    gv = _gv(db, gid)
    assert "ie_alliance_res" not in gv and _choice(db, gid, "nat_tr_cp") is None
    assert any(j["default"] for j in _journal(db, gid, "ie_end_choice") if j["kind"] == "nat_tr_cp")
    assert NAT.third_republic_ready(dict(gv), 2) and not NAT.third_republic_ready(dict(gv), 1)


# ── H-19: no building in its war's maneuver ──────────────────────────────────

def _war_game(new_game, admin_api, db, rules=None):
    from . import test_ie_war_moves as WMT
    from . import test_ie_influence as INFT
    WMT._PLAYER["f"] = INFT._P["f"]                  # its seats, as its own autouse fixture sets them
    return WMT._war_game(new_game, admin_api, db, rules=rules)


def test_a_belligerent_does_not_recruit_or_refit_in_its_wars_maneuver(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, rules={"war": "enforce"})
    ge = _pl("germany")
    r = _act(ge, gid, "germany", "recruit", ok=False, what="army", space="berlin")
    assert r.status_code == 400 and "H-19" in r.json()["detail"]
    panel = ge("GET", f"/games/{gid}/ie/place/actions", params={"faction": "germany", "place": "berlin"}).json()
    rec = [o for o in panel["build"]["options"] if o["kind"] == "recruit"]
    assert rec and all(not o["ok"] and "H-19" in o["why"] for o in rec)
    # a fort only warns, even in enforce (question 74 open)
    fort = next(o for o in panel["build"]["options"] if o["kind"] == "fort")
    assert "H-19" not in (fort["why"] or "") and any("H-19" in w for w in fort["warn"]), fort
    # the moderator sees the Build group as before
    mod = admin_api("GET", f"/games/{gid}/ie/place/actions", params={"faction": "germany", "place": "berlin"}).json()
    assert not any("H-19" in (o["why"] or "") for o in mod["build"]["options"])
    # "warn": the POST takes it with the warning, the panel still does not offer it
    gid = _war_game(new_game, admin_api, db)
    out = _act(_pl("germany"), gid, "germany", "recruit", what="army", space="berlin").json()
    assert any("H-19" in w for w in out["warnings"])
    panel = _pl("germany")("GET", f"/games/{gid}/ie/place/actions",
                           params={"faction": "germany", "place": "berlin"}).json()
    assert all(not o["ok"] for o in panel["build"]["options"] if o["kind"] == "recruit")


def test_a_power_outside_the_war_builds_as_before(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, rules={"war": "enforce"})
    from app.castle.games.ie import war_loose as LOOSE
    assert not LOOSE.belligerent_in_maneuver(_gv(db, gid), "russia")
    panel = _pl("russia")("GET", f"/games/{gid}/ie/place/actions",
                          params={"faction": "russia", "place": "st_petersburg"}).json()
    assert not any("H-19" in (o["why"] or "") for o in panel["build"]["options"])


# ── R-1, R-2: Continental Focus and Power, India ─────────────────────────────

def test_continental_focus_and_power_pacify_at_two_cp():
    gv = {"ie_auto": ["nat"]}
    assert NAT.pacify_cost(gv, INITIAL, "austria") == (2, "Continental Power (33.4)")
    assert NAT.pacify_cost(gv, INITIAL, "germany")[0] == 2
    assert NAT.pacify_cost(gv, INITIAL, "france") == (1, None)
    assert NAT.pacify_cost({"ie_auto": []}, INITIAL, "austria") == (1, None)
    assert NAT.german_naval_limit(gv, INITIAL) and NAT.german_naval_limit({}, INITIAL)
    from app.castle import ie_tracks as T
    unified = copy.deepcopy(INITIAL) + [{"kind": "piece", "type": "germany_infl", "space": s["id"], "face": 1}
                                        for s in T.board()["spaces"] if s.get("unif") == "germany"]
    assert NAT.germany_unified(unified)
    assert NAT.pacify_cost(gv, unified, "germany") == (1, None)
    assert not NAT.german_naval_limit(gv, unified) and NAT.german_naval_limit({}, unified)


def test_pacification_costs_two_cp_for_austria(new_game, admin_api, db):
    ms = copy.deepcopy(INITIAL) + [{"kind": "piece", "type": "austria_infl", "space": "morocco"},
                                   {"kind": "piece", "type": "austria_army_5", "space": "morocco"}]
    gid = _game(new_game, admin_api, markers=ms)
    _impulse(admin_api, gid, "austria", db, cp=4)
    info = _pl("austria")("GET", f"/games/{gid}/ie/move/place", params={"faction": "austria",
                                                                       "place": "morocco"}).json()
    assert info["pacify"]["cp"] == 2
    out = _act(_pl("austria"), gid, "austria", "pacify", space="morocco").json()
    assert out["cp"] == 2 and out["left"] == 2
    # a live game without "nat": 1 CP, as before
    gid = _game(new_game, admin_api, markers=ms)
    _set(db, gid, ie_auto=["end", "move"])
    _impulse(admin_api, gid, "austria", db, cp=4)
    assert _act(_pl("austria"), gid, "austria", "pacify", space="morocco").json()["cp"] == 1


def test_india_after_its_independence():
    gv = {"ie_auto": ["nat"], "ie_india_independent": 3}
    assert NAT.india_problems(gv, "india", "influence")[0]["rule"] == "33.2.2"
    assert not NAT.india_problems(gv, "bengal", "influence")
    assert not NAT.india_problems({"ie_auto": ["nat"]}, "india", "influence")
    assert not NAT.india_problems({"ie_india_independent": 3}, "india", "influence")
    from app.castle import ie_tracks as T
    pieces = T.board()["pieces"]
    indian = [t for t, p in pieces.items() if p.get("indian") and p.get("group") == "army"]
    one = [{"type": indian[0], "space": "bengal"}]
    assert NAT.india_army_problems(gv, one, pieces)[0]["group"] == "build"
    assert not NAT.india_army_problems(gv, [], pieces)
    assert not NAT.india_army_problems({"ie_auto": []}, one, pieces)


# ── R-3: the City of Light ───────────────────────────────────────────────────

def test_paris_occupied_costs_a_city_of_light_point_once(new_game, admin_api, db):
    gid = _game(new_game, admin_api)
    ms = [m for m in _gv(db, gid)["ie_markers"] if m["type"] != "france_city_of_light"]
    ms.append({"kind": "piece", "type": "france_city_of_light", "space": "pd.france.events", "face": 3})
    _set(db, gid, ie_markers=ms)

    def run():
        db.expire_all()
        NAT.city_of_light(db, db.get(cm.CastleGame, gid), None, "test")
        db.commit()
        return next(m for m in _gv(db, gid)["ie_markers"] if m["type"] == "france_city_of_light").get("face", 0)

    assert run() == 3
    _set(db, gid, ie_markers=_gv(db, gid)["ie_markers"] + [{"kind": "piece", "type": "germany_occupied",
                                                             "space": "paris"}])
    assert run() == 2 and run() == 2                                  # once an occupation
    assert "City of Light 3 → 2" in _journal(db, gid, "ie_nat_city_of_light")[-1]["text"]
    _set(db, gid, ie_markers=[m for m in _gv(db, gid)["ie_markers"] if m["type"] != "germany_occupied"])
    assert run() == 2
    _set(db, gid, ie_markers=_gv(db, gid)["ie_markers"] + [{"kind": "piece", "type": "germany_occupied",
                                                             "space": "paris"}])
    assert run() == 1
    _set(db, gid, ie_auto=["end"], ie_col_paris=None)
    assert run() == 1


# ── IE-224 Napoleon's Legacy, IE-238 Eastern Ambitions ───────────────────────

def test_napoleons_legacy_revealed_lowers_the_stability_loss_of_a_conquest(new_game, admin_api, db):
    gid = _game(new_game, admin_api)
    stab = [{"power": "france", "delta": -3, "why": "a war of conquest at World Tension 3 (13.3)"}]
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    assert NAT.napoleon(db, game, "france", "conquest", stab) == stab                 # not held
    iid = _hold_ng(db, gid, "france", "IE-224", secret=True)
    game = db.get(cm.CastleGame, gid)
    assert NAT.napoleon(db, game, "france", "conquest", stab) == stab                 # held, secret
    db.get(cm.CastleGameCardInstance, iid).secret = False
    db.commit()
    game = db.get(cm.CastleGame, gid)
    out = NAT.napoleon(db, game, "france", "conquest", stab)
    assert out[0]["delta"] == -1 and "Napoleon" in out[0]["why"]
    assert NAT.napoleon(db, game, "france", "liberation", stab) == stab
    assert NAT.napoleon(db, game, "france", "conquest", [dict(stab[0], delta=-1)])[0]["delta"] == 0
    _set(db, gid, ie_auto=["end", "move", "war"])
    assert NAT.napoleon(db, db.get(cm.CastleGame, gid), "france", "conquest", stab) == stab


def test_eastern_ambitions_takes_manchuria(new_game, admin_api, db):
    gid = _game(new_game, admin_api)
    ru = _pl("russia")
    _impulse(admin_api, gid, "russia", db, cp=4)
    menu = ru("GET", f"/games/{gid}/ie/impulse/menu", params={"faction": "russia"}).json()
    assert not any(o["kind"] == "ng_eastern" for o in menu["options"])          # not held: not offered
    r = _act(ru, gid, "russia", "ng_eastern", ok=False, space="manchuria")
    assert r.status_code == 400 and "not among your National Goals" in r.json()["detail"]
    iid = _hold_ng(db, gid, "russia", "IE-238")
    menu = ru("GET", f"/games/{gid}/ie/impulse/menu", params={"faction": "russia"}).json()
    opts = [o for o in menu["options"] if o["kind"] == "ng_eastern"]
    assert {o["args"]["space"] for o in opts} == {"manchuria", "korea"} and all(o["ok"] for o in opts)
    panel = ru("GET", f"/games/{gid}/ie/place/menu", params={"faction": "russia", "place": "korea"}).json()
    assert any(o["kind"] == "ng_eastern" and o["ok"] for o in panel["options"])
    # another power: refused, and nothing in its menu says who holds it (P13)
    uk = _pl("uk")
    m = uk("GET", f"/games/{gid}/ie/impulse/menu", params={"faction": "uk"}).json()
    assert not any(o["kind"] == "ng_eastern" for o in m["options"])
    # a space other than the two
    assert _act(ru, gid, "russia", "ng_eastern", ok=False, space="persia").status_code == 400
    _set(db, gid, ie_markers=_gv(db, gid)["ie_markers"] + [{"kind": "piece", "type": "uk_infl", "space": "manchuria"}])
    out = _act(ru, gid, "russia", "ng_eastern", space="manchuria").json()
    assert out["cp"] == 3 and out["left"] == 1
    ms = _gv(db, gid)["ie_markers"]
    assert {"kind": "piece", "type": "russia_infl", "space": "manchuria", "face": 1} in ms
    assert not any(m["type"] == "uk_infl" and m["space"] == "manchuria" for m in ms)
    db.expire_all()
    assert not db.get(cm.CastleGameCardInstance, iid).secret
    assert _journal(db, gid, "ng_revealed") and "Manchuria" in _journal(db, gid, "ie_nat_eastern")[-1]["text"]
    assert _seq(admin_api, gid)["seq"]["impulse"]["cp"]["spent"] == 3
    # used: the card is revealed
    r = _act(ru, gid, "russia", "ng_eastern", ok=False, space="korea")
    assert r.status_code == 400 and "revealed" in r.json()["detail"]


def test_auto_lists_the_new_switches():
    assert "map" in S.AUTO and "nat" in S.AUTO

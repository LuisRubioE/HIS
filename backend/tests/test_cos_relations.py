"""Castles of Sand: the Relationship Board and its effects (castle/games/cos/relations.py)."""
from app.castle import models as cm
from app.castle.games.cos import relations as R


def _st():
    return R.initial_1110()


def test_the_1110_board_from_the_workbook():
    st = _st()
    assert R.get(st, "jerusalem", "tripoli") == R.get(st, "tripoli", "jerusalem") == 2
    assert R.get(st, "jerusalem", "seljuk") == R.get(st, "seljuk", "jerusalem") == -2
    assert R.get(st, "byzantium", "greek") == 2 and R.get(st, "fatimids", "fatimid_caliph") == 2
    assert R.get(st, "antioch", "hospitaliers") is None                     # not on the board yet
    assert st["status"]["byzantium|seljuk"] == {"kind": "truce", "left": 3}
    assert st["bonds"]["byzantium|hethumids"] == {"kind": "vassal", "overlord": "byzantium"}
    assert st["bonds"]["jerusalem|tripoli"] == {"kind": "ally"}
    # every power has a relation with every power, caliph, the Pontiff, the Italians and every religion
    for a in R.POWERS:
        for b in R.EVERYONE:
            if b != a and b not in R.ORDERS:
                assert R.get(st, a, b) is not None, (a, b)


def test_what_a_relation_means():
    st = _st()
    e = R.effects(st, "jerusalem", "seljuk")
    assert (e["friend"], e["aggression"], e["truce_possible"], e["trade"], e["alliance"]) == (
        "Enemy", "Unlimited aggression", False, "Close trade and pilgrimage agreements", "No")
    e = R.effects(st, "byzantium", "seljuk")                    # -1, with a truce
    assert (e["value"], e["aggression"], e["trade"]) == (-1, "Raid only (truce)", "No new agreements")
    e = R.effects(st, "jerusalem", "tripoli")
    assert (e["friend"], e["aggression"], e["reactions"] if "reactions" in e else None) == (
        "Friendly", "No harm allowed (allies)", "If not another's vassal")
    e = R.effects(st, "byzantium", "hethumids")                 # Byzantium's vassal
    assert e["reactions"] == "Yes" and e["bond"] == "vassal"
    assert R.effects(st, "antioch", "pontiff")["friend"] == "Neutral. Excommunication revocable by event"
    e = R.effects(st, "jerusalem", "shia")
    assert "Disband Shia mercenaries" in e["notes"]
    assert any("Muslim pilgrimage routes" in n for n in e["notes"])
    assert R.effects(st, "antioch", "templars")["friend"] == "No relations yet"


def test_the_political_count_matches_the_faction_boards():
    # every positive relation counts, powers and religions alike: the 1110
    # counts fall in the box each faction board marks (3-4, 7-8, 9-10, 5-6, 5-6, 0-2)
    st = _st()
    got = {a: R.summary(st, a)["positive"] for a in R.MAJORS}
    assert got == {"antioch": 3, "artoquids": 7, "byzantium": 9, "fatimids": 5, "jerusalem": 5, "seljuk": 1}


def test_rivalries_and_the_caps_of_a_religion():
    gv = {R.KEY: _st()}
    # Byzantium +2 Greek; turning to the Armenians drops the Greeks to neutral
    st, lines, refused = R.apply_ops(gv, [{"op": "set", "a": "byzantium", "b": "armenian", "v": 1}])
    assert refused == [] and R.get(st, "byzantium", "greek") == 0
    assert any("rivalry with Armenian" in l for l in lines)
    # Jerusalem at -1 with the Latins: the Pontiff can be +1 at most
    st, lines, _ = R.apply_ops({R.KEY: st}, [{"op": "set", "a": "jerusalem", "b": "latin", "v": -1}])
    assert R.get(st, "jerusalem", "pontiff") == 1
    assert R.limit(st, "jerusalem", "pontiff")[0] == 1
    # no one is positive with the minor religions; an over-limit cell is flagged
    assert R.limit(st, "antioch", "other")[0] == 0
    st["rel"]["antioch"]["other"] = 1
    assert R.effects(st, "antioch", "other")["over_limit"] and "other" in R.summary(st, "antioch")["over_limit"]


def test_minus_two_ends_an_alliance_and_bad_ops_are_refused():
    gv = {R.KEY: _st()}
    st, lines, refused = R.apply_ops(gv, [
        {"op": "set", "a": "jerusalem", "b": "tripoli", "v": -2},
        {"op": "set", "a": "pontiff", "b": "latin", "v": 1},          # not a power
        {"op": "set", "a": "jerusalem", "b": "mongols", "v": 1},
        {"op": "set", "a": "jerusalem", "b": "edessa", "v": 3},
        {"op": "bond", "a": "jerusalem", "b": "tripoli", "kind": "ally"},   # no alliance at -2
        {"op": "truce", "a": "jerusalem", "b": "seljuk", "kind": "truce"},  # no truce at -2
    ])
    assert "jerusalem|tripoli" not in st["bonds"] and len(refused) == 5
    assert R.get(st, "tripoli", "jerusalem") == -2


def test_the_check_table():
    assert R.outcome(13, 1) == 2 and R.outcome(9, -1) == 1 and R.outcome(12, 2) == 1
    assert R.outcome(8, 1) == 0 and R.outcome(5, -1) == 0
    assert R.outcome(4, 1) == -1 and R.outcome(1, 1) == -2 and R.outcome(-3, -2) == -2
    # out of neutral only on an even total
    assert R.outcome(9, 0) == 0 and R.outcome(10, 0) == 1 and R.outcome(3, 0) == 0 and R.outcome(4, 0) == -1


def test_one_check_with_a_net_modifier_rolled_once():
    """Daniel Hartsig, 24 Dec 2026: "There is only one resolution, and you add up
    all modifiers (+1 for each time you check to improve, -1 for each time you
    check to degrade, no modifier for neutral checks)"."""
    gv = {R.KEY: _st()}
    st, lines, bad = R.apply_ops(gv, [{"op": "check", "a": "jerusalem", "b": "edessa", "d": 1},
                                      {"op": "check", "a": "jerusalem", "b": "edessa", "d": 1},
                                      {"op": "check", "a": "jerusalem", "b": "edessa", "d": -1},
                                      {"op": "check", "a": "antioch", "b": "aleppo", "d": -1},
                                      {"op": "check", "a": "seljuk", "b": "mosul", "d": 0},
                                      {"op": "check", "a": "seljuk", "b": "mosul", "d": 3}])
    assert st["checks"] == {"jerusalem": {"edessa": 1}, "antioch": {"aleppo": -1}, "seljuk": {"mosul": 0}}
    assert len(bad) == 1 and "a check to improve (modifier +1)" in lines[0]
    dice = {"jerusalem-edessa": [6, 5], "antioch-aleppo": [1, 1], "seljuk-mosul": [4, 3]}
    st2, lines, rolls = R.resolve({R.KEY: st}, lambda why: dice[why.split()[-1]])
    by = {(r["a"], r["b"]): r for r in rolls}
    assert len(rolls) == 3                       # nothing is added by itself in an ordinary interim
    assert by[("jerusalem", "edessa")]["total"] == 6 + 5 + 1 + 1 and R.get(st2, "jerusalem", "edessa") == 2
    assert by[("antioch", "aleppo")]["total"] == 1 + 1 + 1 - 1 and R.get(st2, "antioch", "aleppo") == 0
    assert st2["checks"] == {} and st2["status"] == _st()["status"]
    # a check comes off whole
    st3, lines, _ = R.apply_ops({R.KEY: st}, [{"op": "uncheck", "a": "jerusalem", "b": "edessa"}])
    assert "edessa" not in st3["checks"]["jerusalem"] and len(lines) == 1


def test_the_checks_of_older_games_add_up():
    """18 to 24 December 2026: up to three checks on a pair, each with its modifier."""
    st = _st()
    st["check_order"] = ["down", "up", "n"]
    st["checks"] = {"jerusalem": {"edessa": {"up": 1, "down": 0, "n": -1}, "tripoli": 2, "antioch": {}},
                    "antioch": {"aleppo": {"n": 0}, "edessa": {"down": -1}}}
    assert [R.checks_of(st, "jerusalem", x) for x in ("edessa", "tripoli", "antioch", "mosul")] == [0, 2, None, None]
    assert R.checks_of(st, "antioch", "aleppo") == 0 and R.checks_of(st, "antioch", "edessa") == -2
    st2, _, _ = R.apply_ops({R.KEY: st}, [{"op": "check", "a": "antioch", "b": "edessa", "d": 1}])
    assert st2["checks"]["antioch"]["edessa"] == -1
    st3, _, rolls = R.resolve({R.KEY: st}, lambda why: [3, 3])
    assert len(rolls) == 4 and st3["checks"] == {} and "check_order" not in st3


def test_the_year_end_checks_wait_for_the_next_interim():
    st, _, _ = R.apply_ops({R.KEY: _st()}, [
        {"op": "bond", "a": "jerusalem", "b": "antioch", "kind": "vassal", "overlord": "jerusalem"},
        {"op": "check", "a": "seljuk", "b": "abbasid", "d": 1}])
    gv = {R.KEY: st}
    lines = R.year_end_checks(gv)
    c = gv[R.KEY]["checks"]
    assert c == {"seljuk": {"abbasid": 0}, "artoquids": {"abbasid": -1}, "fatimids": {"fatimid_caliph": -1},
                 "jerusalem": {"antioch": -1}} and len(lines) == 1


def test_truce_timers_tick_every_interim():
    """Daniel Hartsig, 4 Dec 2026: the truce number is a timer, advanced in
    every interim; the truce is removed when it runs out. Pass Time advances
    all timers 6 times; a long pass removes all alliances and timers."""
    gv = {R.KEY: _st()}
    assert gv[R.KEY]["status"]["byzantium|seljuk"] == {"kind": "truce", "left": 3}
    assert R.advance_timers(gv) == [] and gv[R.KEY]["status"]["byzantium|seljuk"]["left"] == 2
    R.advance_timers(gv)
    lines = R.advance_timers(gv)                    # the third interim: the 3-turn truces end
    assert "byzantium|seljuk" not in gv[R.KEY]["status"] and gv[R.KEY]["status"]["damascus|jerusalem"]["left"] == 3
    assert any("Byzantium" in l and "truce ends" in l for l in lines) and len(lines) == 3
    assert len(R.advance_timers(gv, 6)) == 4 and gv[R.KEY]["status"] == {}
    # an "expiring" truce left by an older game goes at the next tick
    gv[R.KEY]["status"]["antioch|byzantium"] = {"kind": "expiring", "left": 0}
    assert len(R.advance_timers(gv)) == 1 and gv[R.KEY]["status"] == {}
    # a long pass: truces and alliances go, vassalage stays
    gv = {R.KEY: _st()}
    st, _, _ = R.apply_ops(gv, [{"op": "bond", "a": "jerusalem", "b": "antioch", "kind": "ally"},
                                {"op": "bond", "a": "jerusalem", "b": "edessa", "kind": "vassal", "overlord": "jerusalem"}])
    gv = {R.KEY: st}
    bonds = {k: v["kind"] for k, v in st["bonds"].items()}
    lines = R.long_peace(gv)
    assert gv[R.KEY]["status"] == {} and "antioch|jerusalem" not in gv[R.KEY]["bonds"]
    assert {k for k, v in bonds.items() if v == "vassal"} <= set(gv[R.KEY]["bonds"])
    assert any("alliance is removed" in l for l in lines)


def _stage(db, gid, **k):
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    game.game_variables = {**game.game_variables, "cos": {**game.game_variables["cos"], **k}}
    db.commit()


def _game(new_game, db):
    g = new_game("cos")
    return g, db.get(cm.CastleGame, g["id"])


def test_the_routes(new_game, db, player_api):
    g, game = _game(new_game, db)
    assert game.game_variables["cos_rel"]["rel"]["jerusalem"]["tripoli"] == 2
    api = player_api("p1")
    r = api("POST", f"/games/{g['id']}/cos/relations", params={"faction": "jerusalem"},
            json={"ops": [{"op": "set", "a": "jerusalem", "b": "edessa", "v": 2},
                          {"op": "check", "a": "jerusalem", "b": "damascus", "d": -1}]}).json()
    assert r["refused"] == [] and r["relations"]["rel"]["edessa"]["jerusalem"] == 2
    db.expire_all()
    log = db.query(cm.CastleActionLog).filter_by(game_id=game.id, action_type="cos_relations").one()
    assert log.action_data["lines"][0] == "Jerusalem–Edessa: +1 → +2"
    b = api("GET", f"/games/{g['id']}/cos/relations/board").json()
    assert b["summary"]["jerusalem"]["positive"] >= 3 and b["caps"]["jerusalem"]["other"] == 0
    e = api("GET", f"/games/{g['id']}/cos/relations/effects", params={"a": "jerusalem", "b": "seljuk"}).json()
    assert e["friend"] == "Enemy"
    # rolled in the interim only, once in each
    url = f"/games/{g['id']}/cos"
    assert not b["interim"] and api("POST", f"{url}/relations/resolve", ok=False).status_code == 409
    _stage(db, g["id"], stage="interim", turn_in_year=2)
    b = api("GET", f"{url}/relations/board").json()
    assert b["interim"] and not b["resolved"]
    y = api("POST", f"{url}/relations/resolve").json()
    assert [r["b"] for r in y["rolls"]] == ["damascus"]
    assert api("POST", f"{url}/relations/resolve", ok=False).status_code == 409
    assert api("GET", f"{url}/relations/board").json()["resolved"]
    _stage(db, g["id"], turn_in_year=3)
    assert api("POST", f"{url}/relations/year-end").json()["rolls"] == []       # a page loaded before the change
    assert player_api("p7")("POST", f"/games/{g['id']}/cos/relations", ok=False,
                            json={"ops": [{"op": "set", "a": "jerusalem", "b": "edessa", "v": 0}]}).status_code == 403


def test_the_year_end_places_the_checks_with_caliphs_and_vassals(new_game, db, player_api):
    g, game = _game(new_game, db)
    api, url = player_api("p1"), f"/games/{g['id']}/cos"
    _stage(db, g["id"], stage="interim", turn_in_year=6)
    r = api("POST", f"{url}/year", json={"action": "end_interim"}).json()
    assert any("checks to degrade" in l for l in r["lines"])
    db.expire_all()
    assert db.get(cm.CastleGame, g["id"]).game_variables[R.KEY]["checks"]["seljuk"] == {"abbasid": -1}


def test_a_game_that_rolled_its_year_the_old_way_does_not_roll_it_again(new_game, db, player_api):
    g, game = _game(new_game, db)
    api, url = player_api("p1"), f"/games/{g['id']}/cos"
    _stage(db, g["id"], stage="interim", turn_in_year=6, rel_year_end=game.current_turn)
    assert api("GET", f"{url}/relations/board").json()["resolved"]
    assert api("POST", f"{url}/relations/resolve", ok=False).status_code == 409
    api("POST", f"{url}/year", json={"action": "end_interim"})
    db.expire_all()
    assert not (db.get(cm.CastleGame, g["id"]).game_variables.get(R.KEY) or {}).get("checks")

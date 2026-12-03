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


def test_the_year_end():
    gv = {R.KEY: _st()}
    st, _, _ = R.apply_ops(gv, [{"op": "check", "a": "jerusalem", "b": "edessa", "d": 1},
                                {"op": "check", "a": "jerusalem", "b": "edessa", "d": 1},
                                {"op": "check", "a": "antioch", "b": "aleppo", "d": -1}])
    assert st["checks"] == {"jerusalem": {"edessa": 2}, "antioch": {"aleppo": -1}}
    dice = {"jerusalem-edessa": [6, 5], "antioch-aleppo": [1, 1]}
    st2, lines, rolls = R.year_end({R.KEY: st}, lambda why: dice.get(why.split()[-1], [3, 3]))
    by = {(r["a"], r["b"]): r for r in rolls}
    assert by[("jerusalem", "edessa")]["total"] == 6 + 5 + 1 + 2 and R.get(st2, "jerusalem", "edessa") == 2
    assert by[("antioch", "aleppo")]["total"] == 1 + 1 + 1 - 1 and R.get(st2, "antioch", "aleppo") == 0
    # the automatic checks with the caliphs were rolled too
    assert {("fatimids", "fatimid_caliph"), ("seljuk", "abbasid"), ("artoquids", "abbasid")} <= set(by)
    assert st2["checks"] == {}
    # the 1110 truces run the years the faction boards give (Byzantium-Seljuks 3);
    # with none left a truce starts expiring, and goes a year later
    assert st2["status"]["byzantium|seljuk"] == {"kind": "truce", "left": 2}
    assert st2["status"]["damascus|jerusalem"] == {"kind": "truce", "left": 5}
    st3 = st2
    for _ in range(2):
        st3, _, _ = R.year_end({R.KEY: st3}, lambda why: [3, 3])
    assert st3["status"]["byzantium|seljuk"]["kind"] == "expiring"
    st4, _, _ = R.year_end({R.KEY: st3}, lambda why: [3, 3])
    assert "byzantium|seljuk" not in st4["status"]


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
    y = api("POST", f"/games/{g['id']}/cos/relations/year-end").json()
    assert any(r["b"] == "damascus" for r in y["rolls"])
    assert api("POST", f"/games/{g['id']}/cos/relations/year-end", ok=False).status_code == 409
    assert player_api("p7")("POST", f"/games/{g['id']}/cos/relations", ok=False,
                            json={"ops": [{"op": "set", "a": "jerusalem", "b": "edessa", "v": 0}]}).status_code == 403

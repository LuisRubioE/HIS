"""TM-013 Emperor Maximilian of Austria, step 1 (20.7): Maximilian's relief of a
Milan or Metz besieged by France, fought at once (castle/games/tm/maximilian.py)."""
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import sieges as SG
from tests.test_rules_tm_engagement import _board, _walk
from tests.test_rules_tm_events import FakeHands

IND = "independent.reg.2-1"


def _gv(cities=("milan",), french=6, inside=2, war=False):
    where = {"france": [(c, french, "france.inf.1") for c in cities],
             "independent": [(c, inside, IND) for c in cities] + ([("war_burgundy", 2, IND)] if war else [])}
    gv = _board(**where)
    gv["tm_vp"] = {"store": {p: [] for p in EV.PLAYERS}, "flags": {}}
    for c in cities:
        gv = SG.record(gv, c, "france", ["france"], None, ["independent"], 1, 1)
    return gv


def _n(port, sid, power):
    f = E.land_at(port._gv, sid).get(power)
    return E.n_units(f["units"]) if f else 0


def _maximilian_at(port):
    return [m.get("space") for m in port._gv["tm_markers"] if m.get("kind") == "leader" and m.get("id") == "maximilian"]


def _run(gv, dice, player="spain", answers=None):
    port = FakeHands(gv, dice=dice)
    p = EV.on_play(port, "TM-013", "TM-013", player)
    if answers:
        EV.answer(port, p["asks"], answers)
    st = port._gv.get("tm_engagement")
    _walk(port, st, {}, stop=("battle",))
    return port


def test_maximilian_wins_breaks_the_siege_and_garrisons_the_city():
    # Maximilian's side: 2 inside + 8 relief + his rating 2 = 12 dice; France: 6 + 1 = 7
    port = _run(_gv(), dice=[6] * 12 + [1] * 7)
    start = port.logged("tm_maximilian_relief_start")[0]
    assert start["inside"] == 2 and start["attacker"]["reg"] == 10
    assert port.logged("tm_maximilian_relief")[0]["result"] == "won"
    assert _n(port, "milan", "france") == 0 and _n(port, "milan", "independent") == 10
    assert "milan" not in E.sieges(port._gv)
    assert _maximilian_at(port) == []                     # he leaves the map after the combat
    assert port._gv["tm_engagement"]["step"] == "done"


def test_maximilian_beaten_only_those_inside_go_back_in():
    port = _run(_gv(), dice=[1] * 12 + [6] * 7)             # 7 hits on Maximilian's 10
    r = port.logged("tm_maximilian_relief")[0]
    assert r["result"] == "lost" and r["garrison"] == 2 and r["removed"] == 1
    assert _n(port, "milan", "independent") == 2 and _n(port, "milan", "france") == 6
    assert "milan" in E.sieges(port._gv) and _maximilian_at(port) == []


def test_equal_hits_four_go_inside_the_rest_removed():
    port = _run(_gv(), dice=[6, 6] + [1] * 10 + [6, 6] + [1] * 5)
    r = port.logged("tm_maximilian_relief")[0]
    assert r["result"] == "tie" and r["garrison"] == 4
    assert _n(port, "milan", "independent") == 4 and _n(port, "milan", "france") == 4


def test_both_cities_in_the_order_chosen_then_maximilian_to_the_foreign_war():
    gv = _gv(cities=("milan", "metz"), war=True)
    port = FakeHands(gv, dice=([6] * 12 + [1] * 7) * 2)
    p = EV.on_play(port, "TM-013", "TM-013", "spain")
    assert p["asks"] == "spain" and {o["value"] for o in p["form"]["fields"][0]["options"]} == {"milan", "metz"}
    EV.answer(port, "spain", {"first": ["metz"]})
    _walk(port, port._gv.get("tm_engagement"), {}, stop=("battle",))
    _walk(port, port._gv.get("tm_engagement"), {}, stop=("battle",))
    places = [r["place"] for r in port.logged("tm_maximilian_relief")]
    assert places == ["Metz", "Milan"]
    assert not E.sieges(port._gv)
    assert _maximilian_at(port) == ["war_burgundy"]       # step 4, once the relief is over
    assert _n(port, "war_burgundy", "independent") == 7


def test_played_by_france_spain_fights_for_maximilian():
    port = _run(_gv(), dice=[6] * 12 + [1] * 7, player="france")
    assert port.logged("tm_maximilian_relief_start")[0]["player"] == "spain"


def test_no_siege_no_battle():
    gv = _board(independent=[("milan", 3, IND)])
    gv["tm_vp"] = {"store": {p: [] for p in EV.PLAYERS}, "flags": {}}
    port = FakeHands(gv)
    EV.on_play(port, "TM-013", "TM-013", "spain")
    assert not port.logged("tm_maximilian_relief_start") and _n(port, "milan", "independent") == 8


# ── step 2: Maximilian attacks a French-held Milan or Metz ───────────────────

from app.castle import deck_engine as de
from app.castle.games.tm import maximilian as MX


def _french_milan(n):
    gv = _board(france=[("milan", n, "france.inf.1")])
    gv["tm_vp"] = {"store": {p: [] for p in EV.PLAYERS}, "flags": {}}
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), "milan", "france")
    return gv


def _ctrl(port, sid):
    return E.board(port._gv, 1).controller(sid)


def test_a_field_battle_won_then_the_empty_city_is_assaulted():
    """Winning in the field does not take a fortified space: the next round assaults it,
    empty as it is (15.1 step 3: 1 die an infantry unit + his rating, against the space's 1)."""
    port = _run(_french_milan(6), dice=[6] * 10 + [1] * 7)          # 8 + his 2 against 6 + 1
    assert port.logged("tm_maximilian_round")[0]["kind"] == "field battle"
    assert _n(port, "milan", "france") == 0 and _ctrl(port, "milan") == "france" and MX.campaign(port._gv)
    assert not port.logged("tm_maximilian_reconquer_end")
    port.dice = [6] * 10 + [1]
    MX.on_impulse(port, "spain")
    _walk(port, port._gv.get("tm_engagement"), {}, stop=("battle",))
    assert port.logged("tm_maximilian_round")[1]["kind"] == "assault"
    assert len(port.logged("tm_assault_roll")[0]["attacker"]["dice"]) == 10
    end = port.logged("tm_maximilian_reconquer_end")[0]
    assert end["result"] == "taken" and end["garrison"] == 8
    assert _ctrl(port, "milan") == "independent" and _n(port, "milan", "france") == 0
    assert _maximilian_at(port) == [] and not MX.campaign(port._gv)


def test_a_field_battle_lost_sends_the_whole_formation_away():
    port = _run(_french_milan(6), dice=[1] * 10 + [6] * 7)
    assert port.logged("tm_maximilian_reconquer_end")[0]["result"] == "beaten"
    assert _n(port, "milan", "independent") == 0 and _n(port, "milan", "france") == 6
    assert _ctrl(port, "milan") == "france" and _maximilian_at(port) == [] and not MX.campaign(port._gv)


def test_four_french_or_fewer_take_refuge_and_he_assaults_each_impulse():
    gv = _french_milan(3)
    port = FakeHands(gv, dice=[1] * 6 + [6, 6, 1, 1])                # assault: 4 + 2 dice against 3 + 1; 2 hits on him
    EV.on_play(port, "TM-013", "TM-013", "spain")
    st = port._gv["tm_engagement"]
    assert st["step"] == "m_refuge" and st["waiting"] == ["france"]
    _walk(port, st, {"m_refuge": ("refuge", {})}, stop=("battle",))
    assert port.logged("tm_maximilian_refuge")[0]["refuge"] is True
    assert port.logged("tm_assault_result")[0]["success"] is False
    c = MX.campaign(port._gv)
    assert c and c["city"] == "milan" and _n(port, "milan", "independent") == 6 and "milan" in E.sieges(port._gv)
    MX.on_impulse(port, "france")                                    # not the player of the event: nothing
    assert len(port.logged("tm_assault_result")) == 1
    port.dice = [6] * 5 + [1] * 4                                    # next impulse of Spain: 3 + 2 dice
    MX.on_impulse(port, "spain")
    _walk(port, port._gv.get("tm_engagement"), {}, stop=("battle",))
    assert port.logged("tm_assault_result")[1]["success"] is True
    end = port.logged("tm_maximilian_reconquer_end")[0]
    assert end["result"] == "taken" and _ctrl(port, "milan") == "independent" and "milan" not in E.sieges(port._gv)
    assert _maximilian_at(port) == [] and not MX.campaign(port._gv)


def test_too_few_to_besiege_he_leaves():
    port = FakeHands(_french_milan(3), dice=[1] * 6 + [6, 6, 6, 6])   # 4 hits: 4 of his 8 left, not more than 3? yes 4 > 3
    EV.on_play(port, "TM-013", "TM-013", "spain")
    _walk(port, port._gv["tm_engagement"], {"m_refuge": ("refuge", {})}, stop=("battle",))
    assert MX.campaign(port._gv)                                      # 4 still outnumber 3
    port.dice = [1] * 4 + [6, 6, 1, 1]                               # 2 + 2 dice; 2 more hits: 2 left against 3
    MX.on_impulse(port, "spain")
    _walk(port, port._gv.get("tm_engagement"), {}, stop=("battle",))
    assert port.logged("tm_maximilian_reconquer_end")[0]["result"] == "too_few"
    assert _n(port, "milan", "independent") == 0 and "milan" not in E.sieges(port._gv) and not MX.campaign(port._gv)


def test_relief_first_then_the_attack_on_the_other_city():
    gv = _gv(cities=("metz",))
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), "milan", "france")
    gv["tm_markers"] += [{"kind": "unit", "space": "milan", "ctype": "france.inf.1", "v": 1, "face": "R"} for _ in range(6)]
    port = FakeHands(gv, dice=[6] * 12 + [1] * 7 + [6] * 10 + [1] * 7)
    EV.on_play(port, "TM-013", "TM-013", "spain")
    _walk(port, port._gv.get("tm_engagement"), {}, stop=("battle",))
    _walk(port, port._gv.get("tm_engagement"), {}, stop=("battle",))
    assert [r["place"] for r in port.logged("tm_maximilian_relief")] == ["Metz"]
    assert port.logged("tm_maximilian_round")[0]["place"] == "Milan" and _n(port, "milan", "france") == 0
    port.dice = [6] * 10 + [1]
    MX.on_impulse(port, "spain")
    _walk(port, port._gv.get("tm_engagement"), {}, stop=("battle",))
    assert port.logged("tm_maximilian_reconquer_end")[0]["result"] == "taken"
    assert _ctrl(port, "milan") == "independent"


def test_the_next_impulse_of_the_events_player_brings_another_round(new_game, db, monkeypatch):
    """Through deck_engine.tm_impulse_note: a pass of the event's player starts the round; another player's does not."""
    from app.castle import models as cm
    g = new_game("tm")
    game = db.get(cm.CastleGame, g["id"])
    gv = dict(game.game_variables or {}, **_french_milan(3))
    gv = SG.record(gv, "milan", "spain", ["independent"], "france", ["france"], 1, 1)
    gv["tm_markers"] += [{"kind": "unit", "space": "milan", "ctype": IND, "v": 1} for _ in range(8)]
    gv["tm_markers"].append({"kind": "leader", "id": "maximilian", "space": "milan"})
    gv["tm_maximilian"] = {"city": "milan", "player": "spain", "executor": "spain", "since_turn": 1}
    de._tm_save_gv(db, game, gv)
    db.commit()
    monkeypatch.setattr(de, "_tm_in_action_phase", lambda *a, **k: True)
    pl = {p.faction: p for p in game.players}
    de.tm_impulse_note(db, game, pl["france"], "pass", None, "test")
    assert not (game.game_variables or {}).get("tm_engagement")
    de.tm_impulse_note(db, game, pl["spain"], "pass", None, "test")
    db.commit()
    logs = [r.action_type for r in db.query(cm.CastleActionLog).filter_by(game_id=game.id).order_by(cm.CastleActionLog.id).all()]
    assert "tm_maximilian_round" in logs and "tm_assault_start" in logs



def test_an_assault_on_the_empty_city_can_fail_and_he_tries_again():
    gv = _french_milan(0)
    port = FakeHands(gv, dice=[1] * 10 + [6])                        # no hit: not taken; the space's die costs him 1
    EV.on_play(port, "TM-013", "TM-013", "spain")
    _walk(port, port._gv.get("tm_engagement"), {}, stop=("battle",))
    assert port.logged("tm_maximilian_round")[0]["kind"] == "assault"
    assert port.logged("tm_assault_result")[0]["success"] is False
    assert MX.campaign(port._gv) and _ctrl(port, "milan") == "france" and _n(port, "milan", "independent") == 7


def test_a_spanish_milan_besieged_by_france_is_relieved_with_the_spanish_inside():
    """Step 1 names no holder: Milan besieged by France is relieved even if Spain holds it, and
    the units inside (Spanish here) join Maximilian's attack; the city stays Spain's."""
    gv = _board(france=[("milan", 6, "france.inf.1")], castile=[("milan", 2, "castile.inf.1")])
    gv["tm_vp"] = {"store": {p: [] for p in EV.PLAYERS}, "flags": {}}
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), "milan", "castile")
    gv = SG.record(gv, "milan", "france", ["france"], "spain", ["castile"], 1, 1)
    port = FakeHands(gv, dice=[6] * 12 + [1] * 7)                      # 8 + 2 Castilians + his 2 = 12 dice
    EV.on_play(port, "TM-013", "TM-013", "portugal")
    _walk(port, port._gv.get("tm_engagement"), {}, stop=("battle",))
    start = port.logged("tm_maximilian_relief_start")[0]
    assert start["attacker"]["reg"] == 10 and start["with"] == ["Castile"] and start["inside"] == 0
    assert port.logged("tm_maximilian_relief")[0]["result"] == "won"
    assert _n(port, "milan", "castile") == 2 and _n(port, "milan", "france") == 0
    assert E.player_of(_ctrl(port, "milan")) == "spain" and "milan" not in E.sieges(port._gv)

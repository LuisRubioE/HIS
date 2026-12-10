"""TM Headlines, rank 2 below 5: admin for the VP (castle/routers/headlines.py; 10).

Staging, November 2026: once TM VP were worked out by the server from the map
and the VP markers on the power cards (castle/tm_vp.py), the VP this tradeoff
added straight to the total were taken away by the next count, while the admin
stayed lost. They now go on the player's card as Headline VP markers."""
from app.castle import models as cm
from app.castle import tm_vp


def _revealed_at_rank_2(db, gid, faction, roll):
    game = db.get(cm.CastleGame, gid)
    seat = next(p for p in game.players if p.faction == faction)
    insts = db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, deck_type="main").limit(2).all()
    ph = cm.CastleHeadlinesPhase(game_id=gid, turn_number=game.current_turn or 1, status="revealed", current_rank=2,
                                 extra_state={"rank2_d6": roll, "rank2_outcome": "admin_tradeoff"})
    db.add(ph)
    db.flush()
    db.add(cm.CastleHeadlinesSubmission(phase_id=ph.id, player_id=seat.id, rank=2,
                                        headline_card_instance_id=insts[0].id, support_card_instance_id=insts[1].id))
    db.commit()


def test_the_tradeoff_vp_stay_and_sit_on_the_card(new_game, player_api, db):
    g = new_game("tm")
    gid = g["id"]
    _revealed_at_rank_2(db, gid, "spain", roll=3)          # roll 3: 2 admin to reach the 5, for 1 VP (10)
    db.expire_all()
    before = db.query(cm.CastleGamePlayer).filter_by(game_id=gid, faction="spain").one().current_vp or 0
    p3 = player_api("p3")                                   # Spain
    p3("POST", f"/games/{gid}/tm/headlines/admin-tradeoff", json={"accept": True})
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    after = db.query(cm.CastleGamePlayer).filter_by(game_id=gid, faction="spain").one().current_vp
    assert after == before + 1
    assert after == tm_vp.totals(game.game_variables, game.current_turn or 1)["spain"]
    marks = [x for x in game.game_variables["tm_vp"]["store"]["spain"] if x["type"] == "vp_headline"]
    assert len(marks) == 1 and marks[0]["vp"] == 1
    assert game.game_variables["tm_vp"]["store"]["muslim"][0]["type"] == "vp_granada"   # the rest as it was
    assert game.game_variables["ruler_modifiers"]["spain"]["headline_admin_loss"] == 2
    # a later change anywhere does not take them away
    p3("POST", f"/games/{gid}/message", json={"message": "ok", "faction": "spain"})
    db.expire_all()
    assert db.query(cm.CastleGamePlayer).filter_by(game_id=gid, faction="spain").one().current_vp == before + 1


def _revealed_at_rank_4(db, gid, faction):
    game = db.get(cm.CastleGame, gid)
    seat = next(p for p in game.players if p.faction == faction)
    insts = db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, deck_type="main").limit(2).all()
    ph = cm.CastleHeadlinesPhase(game_id=gid, turn_number=game.current_turn or 1, status="revealed", current_rank=4,
                                 extra_state={})
    db.add(ph)
    db.flush()
    db.add(cm.CastleHeadlinesSubmission(phase_id=ph.id, player_id=seat.id, rank=4,
                                        headline_card_instance_id=insts[0].id, support_card_instance_id=insts[1].id))
    db.commit()


def test_rank_4_moves_any_players_influence_marker(new_game, player_api, db):
    g = new_game("tm")
    gid = g["id"]
    _revealed_at_rank_4(db, gid, "spain")
    p3 = player_api("p3")                                   # Spain
    r = p3("POST", f"/games/{gid}/tm/headlines/pick-minor-power",
           json={"minor_power": "genoa", "player": "portugal", "delta": -1})
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    assert game.game_variables["tm_minors"]["genoa"]["infl"]["portugal"] == 1      # Portugal starts at 2 on Genoa


def test_rank_4_cannot_push_a_marker_off_the_table(new_game, player_api, db):
    g = new_game("tm")
    gid = g["id"]
    _revealed_at_rank_4(db, gid, "spain")
    p3 = player_api("p3")
    r = p3("POST", f"/games/{gid}/tm/headlines/pick-minor-power",
           json={"minor_power": "venice", "player": "portugal", "delta": -1}, ok=False)
    assert r.status_code == 400 and "cannot move down" in r.text

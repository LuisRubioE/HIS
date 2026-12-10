"""TM 10: an executed Headline Event is "a normal impulse for the purposes of resolving
the event": its CP (a Mandatory Event's 3, a Home card's...) are spent through the
server, and the next rank waits until its player ends it (castle/routers/headlines.py)."""
from app.castle import deck_engine as de
from app.castle import models as cm
from app.castle.games.tm import events as EV
from app.castle.games.tm import impulses as IMP
from tests.seeding import FACTIONS


def _pa(player_api, f):
    return player_api(f"p{FACTIONS['tm'].index(f) + 1}")


def _mandatory_without_handler(db, gid):
    """A Mandatory Event of no special effect, for this game only (the test catalog has none)."""
    card = db.query(cm.CastleCard).filter_by(game_type_code="tm", card_natural_id="TM-T99").first()
    if card is None:
        card = cm.CastleCard(game_type_code="tm", card_natural_id="TM-T99", name="Test mandatory", card_type="mandatory",
                             deck_type="main", ops_value=2, mandatory_event=True)
        db.add(card)
        db.flush()
    inst = cm.CastleGameCardInstance(game_id=gid, card_id=card.id, deck_type="main", state="in_deck")
    db.add(inst)
    db.flush()
    return inst


def _revealed(db, gid, first, second):
    game = db.get(cm.CastleGame, gid)
    seats = {p.faction: p for p in game.players}
    mand = _mandatory_without_handler(db, gid)
    assert mand is not None
    others = [i for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, deck_type="main").all()
              if i.id != mand.id and not de._is_mandatory(i.card) and not EV.has_handler(i.card.card_natural_id)][:3]
    ph = cm.CastleHeadlinesPhase(game_id=gid, turn_number=game.current_turn or 1, status="revealed", current_rank=1,
                                 extra_state={})
    db.add(ph)
    db.flush()
    for inst, who in ((mand, first), (others[0], first), (others[1], second), (others[2], second)):
        inst.state, inst.held_by_player_id = "headlines_committed", seats[who].id
    db.add(cm.CastleHeadlinesSubmission(phase_id=ph.id, player_id=seats[first].id, rank=1,
                                        headline_card_instance_id=mand.id, support_card_instance_id=others[0].id))
    db.add(cm.CastleHeadlinesSubmission(phase_id=ph.id, player_id=seats[second].id, rank=2,
                                        headline_card_instance_id=others[1].id, support_card_instance_id=others[2].id))
    db.commit()
    return mand


def test_a_mandatory_headline_gives_its_3_cp_to_spend_and_the_next_rank_waits(new_game, player_api, db):
    gid = new_game("tm")["id"]
    _revealed(db, gid, "spain", "france")
    spain, france = _pa(player_api, "spain"), _pa(player_api, "france")
    spain("POST", f"/games/{gid}/tm/headlines/play-current", json={"notes": ""})
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    ph = db.query(cm.CastleHeadlinesPhase).filter_by(game_id=gid).one()
    assert ph.extra_state.get("waiting") == "spain" and ph.current_rank == 1
    st = game.game_variables["tm_impulse"]
    assert IMP.headline_player(st, game.current_turn) == "spain"
    assert IMP.budget(st, game.current_turn, "spain")["left"] == 3
    # France may not play its headline yet
    r = france("POST", f"/games/{gid}/tm/headlines/play-current", json={"notes": ""}, ok=False)
    assert r.status_code in (400, 403)
    # Spain's CP go through the action menu, as in an impulse
    menu = spain("GET", f"/games/{gid}/tm/actions", params={"faction": "spain"}).json()
    assert menu["budget"]["left"] == 3
    mil = next(a for a in menu["actions"] if a["key"] == "militia")
    assert mil.get("choices"), mil
    spain("POST", f"/games/{gid}/tm/actions", params={"faction": "spain"},
          json={"action": "militia", "choice": mil["choices"][0]["value"]})
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    assert IMP.budget(game.game_variables["tm_impulse"], game.current_turn, "spain")["left"] == 2
    # only Spain (or the moderator) ends it
    r = france("POST", f"/games/{gid}/tm/headlines/end-impulse", ok=False)
    assert r.status_code == 403
    spain("POST", f"/games/{gid}/tm/headlines/end-impulse")
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    ph = db.query(cm.CastleHeadlinesPhase).filter_by(game_id=gid).one()
    assert not ph.extra_state.get("waiting") and ph.current_rank == 2
    assert IMP.headline_player(game.game_variables["tm_impulse"], game.current_turn) is None
    # out of the headline Spain spends nothing more
    r = spain("POST", f"/games/{gid}/tm/actions", params={"faction": "spain"},
              json={"action": "militia", "choice": mil["choices"][0]["value"]}, ok=False)
    assert r.status_code == 400
    # the headline entries are not impulses of the Action Phase
    assert IMP.count_for(game.game_variables["tm_impulse"], game.current_turn, "spain") == 0


def test_a_headline_with_no_cp_moves_on_at_once(new_game, player_api, db):
    gid = new_game("tm")["id"]
    _revealed(db, gid, "spain", "france")
    spain = _pa(player_api, "spain")
    db.expire_all()
    # swap the mandatory headline for an event with no CP of its own
    ph = db.query(cm.CastleHeadlinesPhase).filter_by(game_id=gid).one()
    sub = next(s for s in ph.submissions if s.rank == 1)
    plain = next(i for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, deck_type="main").all()
                 if i.state == "in_deck" and not de._is_mandatory(i.card) and not EV.has_handler(i.card.card_natural_id)
                 and (i.card.card_type or "") not in ("response", "combat"))
    plain.state, plain.held_by_player_id = "headlines_committed", sub.player_id
    sub.headline_card_instance_id = plain.id
    db.commit()
    spain("POST", f"/games/{gid}/tm/headlines/play-current", json={"notes": ""})
    db.expire_all()
    ph = db.query(cm.CastleHeadlinesPhase).filter_by(game_id=gid).one()
    assert not ph.extra_state.get("waiting") and ph.current_rank == 2

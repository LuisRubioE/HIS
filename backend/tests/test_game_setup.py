"""A new game's set-up is complete, for every game type.

Guards against what Phase 0 broke for a day: the command recorder loaded the
game's player list before create_game added the players, so the set-up dealt
to nobody (no starting hands, no starting VP, no National Goals)."""
from app.castle import models as cm
from tests.conftest import FACTIONS


def _players(db, gid):
    return {p.faction: p for p in db.query(cm.CastleGamePlayer).filter_by(game_id=gid)
            if p.faction != "moderator"}


def _in_hand(db, gid, pid, deck="main"):
    return db.query(cm.CastleGameCardInstance).filter_by(
        game_id=gid, held_by_player_id=pid, state="in_hand", deck_type=deck).count()


def _journal(db, gid):
    return {e.action_type for e in db.query(cm.CastleActionLog).filter_by(game_id=gid).order_by(cm.CastleActionLog.id)}


def test_vq_setup(new_game, db):
    g = new_game("vq")
    ps = _players(db, g["id"])
    assert set(ps) == set(FACTIONS["vq"])
    assert all(_in_hand(db, g["id"], p.id) > 1 for p in ps.values())        # home card + dealt hand
    assert sum(p.current_vp for p in ps.values()) > 0                        # starting VP
    assert "cards_dealt" in _journal(db, g["id"])


def test_tm_setup(new_game, db):
    g = new_game("tm")
    ps = _players(db, g["id"])
    assert all(_in_hand(db, g["id"], p.id) > 1 for p in ps.values())
    assert sum(p.current_vp for p in ps.values()) > 0
    assert {"cards_dealt", "tm_card_draw_rolls"} <= _journal(db, g["id"])


def test_ie_setup(new_game, db):
    g = new_game("ie")
    ps = _players(db, g["id"])
    assert all(_in_hand(db, g["id"], p.id) > 1 for p in ps.values())
    # each power gets its own face-down National Goals deck
    for f, p in ps.items():
        assert db.query(cm.CastleGameCardInstance).filter_by(
            game_id=g["id"], deck_type="ng", held_by_player_id=p.id, state="in_deck").count() == 10, f
    assert {"cards_dealt", "ng_decks_seeded"} <= _journal(db, g["id"])


def test_pip_setup(new_game, db):
    g = new_game("pip")
    ps = _players(db, g["id"])
    # hands are dealt after the Battle of Civitate; the sizes are set now (keys + ruler)
    assert {f: p.cards_next_turn for f, p in ps.items()} == \
        {"seljuk": 5, "byzantium": 5, "hre": 5, "normandy": 5, "papacy": 2}
    assert sum(p.current_vp for p in ps.values()) > 0

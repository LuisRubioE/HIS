"""Games created with the broken set-up (12-13 November 2026) can be completed
(castle/setup_repair.py, POST /games/{id}/admin/repair-setup)."""
import pytest

from app.castle import commands, models as cm
from tests.conftest import FACTIONS
from tests.test_game_setup import _in_hand, _journal, _players


@pytest.fixture
def broken_game(new_game, monkeypatch):
    """A game created the way it was during the bug: the recorder loads the
    game's player list before the players are added."""
    real = commands._actor

    def old_actor(db, request, game, body_args):
        list(game.players)                    # what the broken recorder did
        return real(db, request, game, body_args)

    def make(code):
        monkeypatch.setattr(commands, "_actor", old_actor)
        try:
            return new_game(code)
        finally:
            monkeypatch.setattr(commands, "_actor", real)
    return make


def _repair(api, gid, apply):
    return api("POST", f"/games/{gid}/admin/repair-setup", params={"apply": str(apply).lower()}).json()


@pytest.mark.parametrize("code", ("vq", "tm", "ie"))
def test_a_broken_game_is_completed(broken_game, admin_api, db, code):
    g = broken_game(code)
    gid = g["id"]
    # It really is broken: home card only, no deal.
    assert "cards_dealt" not in _journal(db, gid)
    assert all(_in_hand(db, gid, p.id) <= 1 for p in _players(db, gid).values())

    plan = _repair(admin_api, gid, False)
    assert plan["applied"] is False and any("starting hands" in a for a in plan["actions"])
    db.expire_all()
    assert "cards_dealt" not in _journal(db, gid)              # the report changed nothing

    done = _repair(admin_api, gid, True)
    assert done["applied"] is True
    db.expire_all()
    ps = _players(db, gid)
    assert all(_in_hand(db, gid, p.id) > 1 for p in ps.values())
    assert "cards_dealt" in _journal(db, gid) and "setup_repaired" in _journal(db, gid)
    if code in ("vq", "tm"):
        assert sum(p.current_vp for p in ps.values()) > 0
    if code == "ie":
        assert all(db.query(cm.CastleGameCardInstance).filter_by(
            game_id=gid, deck_type="ng", held_by_player_id=p.id).count() == 10 for p in ps.values())
    if code == "tm":
        assert "tm_card_draw_rolls" in _journal(db, gid)

    # Twice changes nothing more.
    again = _repair(admin_api, gid, True)
    assert again["actions"] == [] and again["applied"] is False


def test_pip_hand_size_before_civitate(broken_game, admin_api, db):
    g = broken_game("pip")
    assert _players(db, g["id"])["hre"].cards_next_turn == 6
    _repair(admin_api, g["id"], True)
    db.expire_all()
    assert _players(db, g["id"])["hre"].cards_next_turn == 5


def test_a_complete_game_needs_nothing(new_game, admin_api):
    for code in ("vq", "tm", "ie", "pip"):
        plan = _repair(admin_api, new_game(code)["id"], False)
        assert plan["actions"] == [], (code, plan)


def test_vp_edited_by_hand_are_left_alone(broken_game, admin_api, db):
    g = broken_game("vq")
    admin_api("PATCH", f"/games/{g['id']}/variables", json={"vp": {"spain": 5}, "vp_absolute": True})
    out = _repair(admin_api, g["id"], True)
    db.expire_all()
    assert _players(db, g["id"])["spain"].current_vp == 5
    assert any("changed by hand" in n for n in out["notes"])


def test_auto_passed_players_play_again(broken_game, admin_api, player_api, db):
    g = broken_game("ie")
    gid = g["id"]
    # Germany plays away its only card (the home card) and is passed automatically.
    api = player_api("p1")
    for c in api("GET", f"/games/{gid}/hand", params={"faction": "germany"}).json():
        api("POST", f"/games/{gid}/cards/{c['id']}/discard-hand", params={"faction": "germany"})
    db.expire_all()
    assert _players(db, gid)["germany"].passed_current_turn
    _repair(admin_api, gid, True)
    db.expire_all()
    assert not _players(db, gid)["germany"].passed_current_turn
    assert _in_hand(db, gid, _players(db, gid)["germany"].id) > 0


def test_players_cannot_repair(broken_game, player_api):
    g = broken_game("tm")
    r = player_api("p1")("POST", f"/games/{g['id']}/admin/repair-setup", ok=False)
    assert r.status_code == 403


def _summary(db, gid):
    ps = _players(db, gid)
    q = lambda **f: db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, **f).count()
    return {
        "hands": {f: _in_hand(db, gid, p.id) for f, p in ps.items()},
        "vp": {f: p.current_vp for f, p in ps.items()},
        "hand_sizes": {f: p.cards_next_turn for f, p in ps.items()},
        "treasures_on_spain_board": q(state="on_board", held_by_player_id=ps["spain"].id) if "spain" in ps else None,
        "treasures_in_hand": q(state="in_hand", deck_type="treasures"),
        "ng": q(deck_type="ng"),
    }


@pytest.mark.parametrize("code", ("vq", "ie"))
def test_a_repaired_game_matches_a_correct_one(broken_game, new_game, admin_api, db, code):
    good = new_game(code)
    bad = broken_game(code)
    _repair(admin_api, bad["id"], True)
    db.expire_all()
    assert _summary(db, bad["id"]) == _summary(db, good["id"])


def test_starting_hand_follows_the_setup_table(broken_game, admin_api, db):
    """IE's browser works hand sizes out from the boards: the starting hand still
    follows the set-up table (UK 4: India Stable, 33.2.2), and the hand size for
    the next turns is left as the browser set it."""
    g = broken_game("ie")
    admin_api("PATCH", f"/games/{g['id']}/variables", json={"hand_sizes": {"uk": 5}})
    _repair(admin_api, g["id"], True)
    db.expire_all()
    uk = _players(db, g["id"])["uk"]
    assert _in_hand(db, g["id"], uk.id) == 1 + 4        # home card + the set-up's 4
    assert uk.cards_next_turn == 5

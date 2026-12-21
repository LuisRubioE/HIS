"""The seed's life: committed, revealed when the game ends (whatever ended it),
a new epoch if the game is reopened; checkable afterwards; a game type can be
retired with its whole history exported (docs/CASTLE_FASE0_DISENO.md, 4.3, 5.9)."""
import json

import pytest

from app.castle import game_types, models as cm
from app.castle.rng import GameRng, verify_seed
from app.castle.verify_rng import verify_game
from tests.conftest import FACTIONS


def _rng_rows(db, gid):
    db.expire_all()
    return db.query(cm.CastleGameRng).filter_by(game_id=gid).order_by(cm.CastleGameRng.epoch).all()


def _log(db, gid, kind):
    return [e.action_data for e in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type=kind)
            .order_by(cm.CastleActionLog.sequence_number)]


def _finish_vq_game(new_game, admin_api, player_api, db):
    """A VQ game whose last turn is 1, played to its end through the API."""
    g = new_game("vq")
    game = db.get(cm.CastleGame, g["id"])
    game.max_turns = 1
    db.commit()
    admin_api("PATCH", f"/games/{g['id']}/variables", json={"game_variables": {"hre_preference": "catholic"}})
    for i, f in enumerate(FACTIONS["vq"]):
        api = player_api(f"p{i + 1}")
        for c in api("GET", f"/games/{g['id']}/hand", params={"faction": f}).json():
            api("POST", f"/games/{g['id']}/cards/{c['id']}/discard-hand", params={"faction": f})
        api("POST", f"/games/{g['id']}/end-turn", params={"faction": f}, ok=False)
    admin_api("POST", f"/games/{g['id']}/advance-turn", params={"faction": "moderator"})
    db.expire_all()
    assert db.get(cm.CastleGame, g["id"]).status == "active"           # its moderator confirms the end first
    admin_api("POST", f"/games/{g['id']}/moderator/confirm-end")
    db.expire_all()
    assert db.get(cm.CastleGame, g["id"]).status == "completed"
    return g


def test_seed_revealed_when_the_game_ends(new_game, admin_api, player_api, db):
    g = _finish_vq_game(new_game, admin_api, player_api, db)
    [row] = _rng_rows(db, g["id"])
    assert row.revealed_at is not None
    [revealed] = _log(db, g["id"], "rng_revealed")
    assert revealed["seed"] == bytes(row.seed).hex() and revealed["epoch"] == 0
    [committed] = _log(db, g["id"], "rng_committed")
    assert verify_seed(revealed["seed"], committed["commitment"])
    assert verify_game(db, g["id"])["problems"] == []


def test_reopened_game_continues_in_a_new_epoch(new_game, admin_api, player_api, db):
    g = _finish_vq_game(new_game, admin_api, player_api, db)
    game = db.get(cm.CastleGame, g["id"])
    game.status = "active"          # as tm_revert_victory does
    game.completed_at = None
    db.commit()
    r = admin_api("POST", f"/games/{g['id']}/dice", json={"sides": 6, "count": 3}).json()
    rows = _rng_rows(db, g["id"])
    assert [(x.epoch, x.revealed_at is not None) for x in rows] == [(0, True), (1, False)]
    assert bytes(rows[0].seed) != bytes(rows[1].seed)
    assert GameRng(bytes(rows[1].seed), 1, 0).dice(3) == r["results"]
    assert [c["epoch"] for c in _log(db, g["id"], "rng_committed")] == [0, 1]


def test_verify_finds_a_tampered_roll(new_game, admin_api, db):
    g = new_game("tm")
    admin_api("POST", f"/games/{g['id']}/dice", json={"sides": 6, "count": 4})
    admin_api("POST", f"/games/{g['id']}/admin/reshuffle", params={"faction": "moderator"})
    admin_api("POST", f"/games/{g['id']}/dice", json={"sides": 20, "count": 2})
    ok = verify_game(db, g["id"])
    assert (ok["commands"], ok["problems"]) == (4, [])     # creation, dice, reshuffle, dice
    c = (db.query(cm.CastleCommand).filter_by(game_id=g["id"], verb="games.roll_dice")
         .order_by(cm.CastleCommand.seq).first())
    draws = [list(d) for d in c.rng_draws]
    draws[0][2] = draws[0][2] % 6 + 1      # another face
    c.rng_draws = draws
    db.commit()
    problems = verify_game(db, g["id"])["problems"]
    assert len(problems) == 1 and "recorded" in problems[0]


def test_retiring_a_game_type(new_game, admin_api, db, monkeypatch, tmp_path):
    from cryptography.fernet import Fernet
    from app.castle.retire_game_type import build_archive, reveal_open_games, write_encrypted
    from app.routers.admin_import import decrypt_backup

    g = new_game("ie")
    admin_api("POST", f"/games/{g['id']}/dice", json={"sides": 6, "count": 2})
    monkeypatch.setitem(game_types.GAME_TYPES, "ie",
                        game_types.GameTypeSpec("ie", "Imperial Elegy", retired=True))
    # No new game of a retired type.
    r = admin_api("POST", "/games", json={"game_type_code": "ie", "name": "late", "players": []}, ok=False)
    assert r.status_code == 400
    # Open games get their seed published, as a recorded system command.
    assert g["id"] in reveal_open_games(db, "ie")
    last = (db.query(cm.CastleCommand).filter_by(game_id=g["id"])
            .order_by(cm.CastleCommand.seq.desc()).first())
    assert (last.kind, last.verb, last.chain_ok) == ("system", "system.retire_reveal", True)
    # The archive holds the whole history, encrypted like a backup.
    key = Fernet.generate_key().decode()
    monkeypatch.setenv("BACKUP_ENCRYPTION_KEY", key)
    path = tmp_path / "ie.json"
    write_encrypted(build_archive(db, "ie"), str(path))
    archive = json.loads(decrypt_backup(json.loads(path.read_text()), key))
    t = archive["tables"]
    assert g["id"] in archive["game_ids"]
    for name in ("castle_games", "castle_commands", "castle_snapshots", "castle_game_rng",
                 "castle_action_log", "castle_game_card_instances", "castle_cards"):
        assert t[name], name
    assert any(c["game_id"] == g["id"] and c["verb"] == "games.roll_dice" for c in t["castle_commands"])
    assert all(c["game_type_code"] == "ie" for c in t["castle_cards"])


def test_seed_entries_are_never_pushed(new_game, db, monkeypatch):
    """Opening or revealing a seed is bookkeeping: in the journal, not a push."""
    from app.castle import push_dispatcher, rng as rng_mod
    pushed = []
    monkeypatch.setattr(push_dispatcher, "dispatch_castle_push",
                        lambda db_, game, entry, uid: pushed.append(entry.action_type))
    g = new_game("tm")
    game = db.get(cm.CastleGame, g["id"])
    rng_mod.open_epoch(db, game, 7)
    rng_mod.reveal_current_epoch(db, game)
    db.rollback()
    assert not [t for t in pushed if t.startswith("rng_")]


def test_players_do_not_see_the_seal_until_it_is_switched_on(new_game, admin_api, player_api, db, monkeypatch):
    """CASTLE_DICE_SEAL_PUBLIC off (the default): the seal is made and kept,
    but only admins see its journal lines and the dice audit."""
    monkeypatch.delenv("CASTLE_DICE_SEAL_PUBLIC", raising=False)
    g = new_game("tm")
    assert _log(db, g["id"], "rng_committed")                       # made and kept
    types = lambda api: {e["action_type"] for e in api("GET", f"/games/{g['id']}/log").json()}
    assert "rng_committed" not in types(player_api("p1"))
    assert "rng_committed" in types(admin_api)
    assert player_api("p1")("GET", f"/games/{g['id']}/dice-audit", ok=False).status_code == 404
    assert admin_api("GET", f"/games/{g['id']}/dice-audit").status_code == 200
    monkeypatch.setenv("CASTLE_DICE_SEAL_PUBLIC", "1")
    assert "rng_committed" in types(player_api("p1"))
    assert player_api("p1")("GET", f"/games/{g['id']}/dice-audit").status_code == 200

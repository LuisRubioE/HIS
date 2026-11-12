"""The replay tool (castle/replay.py, docs/CASTLE_FASE1_DISENO.md 5): recorded
games are played again on a scratch database and must reach the very same
state, command after command."""
import os
import subprocess
import sys
import tempfile
import uuid

import pytest
from sqlalchemy import create_engine, text

from app.castle import models as cm
from app.database import engine
from tests.conftest import FACTIONS

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _scratch_url():
    """An empty database of the same kind as the source."""
    if engine.dialect.name == "postgresql":
        name = f"castle_replay_{uuid.uuid4().hex[:8]}"
        admin = create_engine(engine.url.set(database="postgres"), isolation_level="AUTOCOMMIT")
        with admin.connect() as c:
            c.execute(text(f"CREATE DATABASE {name}"))
        admin.dispose()
        return engine.url.set(database=name).render_as_string(hide_password=False)
    return f"sqlite:///{tempfile.mkdtemp()}/replay.db"


def _drop_scratch(url):
    if url.startswith("postgresql"):
        name = url.rsplit("/", 1)[1]
        admin = create_engine(engine.url.set(database="postgres"), isolation_level="AUTOCOMMIT")
        with admin.connect() as c:
            c.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        admin.dispose()


def _replay(game_id):
    source = engine.url.render_as_string(hide_password=False)
    env = {k: v for k, v in os.environ.items() if k not in ("DATABASE_URL", "CASTLE_TEST_DATABASE_URL")}
    scratch = _scratch_url()
    try:
        r = subprocess.run([sys.executable, "-m", "app.castle.replay", str(game_id), "--source", source,
                            "--scratch", scratch], cwd=BACKEND, env=env,
                           capture_output=True, text=True, timeout=300)
    finally:
        _drop_scratch(scratch)
    return r.returncode, r.stdout + r.stderr


def _play_a_bit(code, g, admin_api, player_api, db):
    gid = g["id"]
    admin_api("POST", f"/games/{gid}/dice", json={"sides": 6, "count": 3, "comment": "test"})
    markers = [{"kind": "unit", "space": f"s{i}", "v": i % 4} for i in range(90)]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"test_board": markers}},
              params={"faction": "moderator"})
    markers[7]["space"] = "moved"
    player_api("p1")("PATCH", f"/games/{gid}/variables", json={"game_variables": {"test_board": markers}},
                     params={"faction": FACTIONS[code][0]})
    admin_api("POST", f"/games/{gid}/admin/reshuffle", params={"faction": "moderator"})
    hand = player_api("p2")("GET", f"/games/{gid}/hand", params={"faction": FACTIONS[code][1]}).json()
    if hand:
        player_api("p2")("POST", f"/games/{gid}/cards/{hand[0]['id']}/discard-hand",
                         params={"faction": FACTIONS[code][1]})
    admin_api("POST", f"/games/{gid}/dice", json={"sides": 20, "count": 2})


@pytest.mark.parametrize("code", ("vq", "tm", "pip", "ie"))
def test_recorded_games_replay_exactly(new_game, admin_api, player_api, db, code):
    g = new_game(code)
    _play_a_bit(code, g, admin_api, player_api, db)
    rc, out = _replay(g["id"])
    assert rc == 0, out
    assert "0 diverged, 0 not replayable" in out


def test_a_turn_advance_with_new_cards_replays(new_game, admin_api, player_api, db):
    """A new turn creates card rows: the replay gives them their original ids."""
    g = new_game("vq")
    admin_api("PATCH", f"/games/{g['id']}/variables", json={"game_variables": {"hre_preference": "catholic"}})
    for i, f in enumerate(FACTIONS["vq"]):
        api = player_api(f"p{i + 1}")
        for c in api("GET", f"/games/{g['id']}/hand", params={"faction": f}).json():
            api("POST", f"/games/{g['id']}/cards/{c['id']}/discard-hand", params={"faction": f})
        api("POST", f"/games/{g['id']}/end-turn", params={"faction": f}, ok=False)
    admin_api("POST", f"/games/{g['id']}/advance-turn", params={"faction": "moderator"})
    admin_api("POST", f"/games/{g['id']}/dice", json={"sides": 6, "count": 1})
    rc, out = _replay(g["id"])
    assert rc == 0, out


def test_a_game_older_than_phase_0_replays_from_its_first_action(new_game, admin_api, player_api, db):
    g = new_game("pip")
    db.query(cm.CastleSnapshot).filter_by(game_id=g["id"]).delete()
    db.query(cm.CastleCommand).filter_by(game_id=g["id"]).delete()
    db.commit()
    _play_a_bit("pip", g, admin_api, player_api, db)
    rc, out = _replay(g["id"])
    assert rc == 0, out
    assert "genesis after command 0 restored" in out


def test_a_divergence_is_reported_with_the_part_that_differs(new_game, admin_api, player_api, db):
    g = new_game("tm")
    _play_a_bit("tm", g, admin_api, player_api, db)
    # Pretend the recorded result of the second board save was different.
    c = (db.query(cm.CastleCommand).filter_by(game_id=g["id"], verb="games.update_variables")
         .order_by(cm.CastleCommand.seq.desc()).first())
    c.hash_after = "0" * 64
    parts = dict(c.hash_parts)
    parts["gv.test_board"] = "000000000000"
    c.hash_parts = parts
    db.commit()
    rc, out = _replay(g["id"])
    assert rc == 1, out
    assert "DIVERGE: parts that differ: gv.test_board" in out
    assert "later command(s) not replayed" in out


def test_the_scratch_database_must_be_empty(new_game, admin_api, db):
    g = new_game("ie")
    source = engine.url.render_as_string(hide_password=False)
    env = {k: v for k, v in os.environ.items() if k not in ("DATABASE_URL", "CASTLE_TEST_DATABASE_URL")}
    r = subprocess.run([sys.executable, "-m", "app.castle.replay", str(g["id"]), "--source", source,
                        "--scratch", source], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 2 and "cannot be the source" in r.stdout


def test_a_change_made_outside_the_log_is_named(new_game, admin_api, db):
    g = new_game("vq")
    game = db.get(cm.CastleGame, g["id"])
    game.game_variables = {**(game.game_variables or {}), "edited_in_db": True}
    db.commit()
    admin_api("PATCH", f"/games/{g['id']}/variables", json={"game_variables": {"x": 1}})
    rc, out = _replay(g["id"])
    assert rc == 1, out
    assert "changed outside the command log just before this command" in out


def test_a_retired_game_replays(new_game, admin_api, db, monkeypatch):
    from app.castle import game_types
    from app.castle.retire_game_type import reveal_open_games
    g = new_game("ie")
    admin_api("POST", f"/games/{g['id']}/dice", json={"sides": 6, "count": 2})
    monkeypatch.setitem(game_types.GAME_TYPES, "ie", game_types.GameTypeSpec("ie", "Imperial Elegy", retired=True))
    assert g["id"] in reveal_open_games(db, "ie")
    rc, out = _replay(g["id"])
    assert rc == 0, out
    assert "system.retire_reveal" in out and "0 diverged, 0 not replayable" in out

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
    # a player's own edit; in TM and IE only the moderator edits the game's values by hand (14 and 30 Dec),
    # acting there for the power
    (admin_api if code in ("tm", "ie") else player_api("p1"))("PATCH", f"/games/{gid}/variables",
                                                      json={"game_variables": {"test_board": markers}},
                                                      params={"faction": FACTIONS[code][0]})
    admin_api("POST", f"/games/{gid}/admin/reshuffle", params={"faction": "moderator"})
    hand = player_api("p2")("GET", f"/games/{gid}/hand", params={"faction": FACTIONS[code][1]}).json()
    if hand:
        if code in ("tm", "ie"):        # no player discards by himself (26 and 30 Dec 2026): the moderator moves the card
            admin_api("POST", f"/games/{gid}/admin/move-card", json={"instance_id": hand[0]["id"], "target_state": "discarded"},
                      params={"faction": "moderator"})
        else:
            player_api("p2")("POST", f"/games/{gid}/cards/{hand[0]['id']}/discard-hand", params={"faction": FACTIONS[code][1]})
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


def _gap_game(new_game, admin_api, db):
    """A game changed outside the command log between two commands."""
    g = new_game("vq")
    admin_api("PATCH", f"/games/{g['id']}/variables", json={"game_variables": {"x": 1}})
    game = db.get(cm.CastleGame, g["id"])
    game.game_variables = {**(game.game_variables or {}), "edited_in_db": True}
    db.commit()
    admin_api("PATCH", f"/games/{g['id']}/variables", json={"game_variables": {"x": 2}})
    admin_api("POST", f"/games/{g['id']}/dice", json={"sides": 6, "count": 2})
    return g


def test_a_gap_is_replayed_from_its_resync_snapshot(new_game, admin_api, db):
    g = _gap_game(new_game, admin_api, db)
    snaps = [(s.reason, s.command_seq) for s in db.query(cm.CastleSnapshot).filter_by(game_id=g["id"])]
    assert ("resync", 2) in snaps                    # kept by the recorder before command 3
    rc, out = _replay(g["id"])
    assert rc == 0, out
    assert "resync after command 2 restored" in out and "2 reproduced" in out


def test_an_old_gap_needs_a_snapshot_taken_by_hand(new_game, admin_api, db):
    """A gap recorded before resync snapshots existed: replayable once the
    moderator takes a snapshot."""
    g = _gap_game(new_game, admin_api, db)
    db.query(cm.CastleSnapshot).filter_by(game_id=g["id"], reason="resync").delete()
    db.commit()
    rc, out = _replay(g["id"])
    assert rc == 2 and "Take snapshot" in out
    admin_api("POST", f"/games/{g['id']}/admin/snapshot")
    admin_api("POST", f"/games/{g['id']}/dice", json={"sides": 6, "count": 1})
    rc, out = _replay(g["id"])
    assert rc == 0, out
    assert "manual after command 4 restored" in out and "1 reproduced" in out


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


def _export(args, timeout=600):
    env = {k: v for k, v in os.environ.items() if k not in ("DATABASE_URL", "CASTLE_TEST_DATABASE_URL")}
    return subprocess.run([sys.executable, "-m", "app.castle.replay", "export", *args],
                          cwd=BACKEND, env=env, capture_output=True, text=True, timeout=timeout)


def test_history_download_is_for_admins_only(new_game, admin_api, player_api):
    g = new_game("pip")
    assert player_api("p1")("GET", f"/games/{g['id']}/admin/history", ok=False).status_code == 403
    r = admin_api("GET", f"/games/{g['id']}/admin/history")
    assert "attachment" in r.headers["content-disposition"]
    assert '"version": 1' in r.text


def test_export_makes_an_anonymised_case_that_replays_on_its_own(new_game, admin_api, player_api, db, tmp_path):
    from app.castle.replay import loads_case
    from app.castle import models as cm
    g = new_game("tm")
    _play_a_bit("tm", g, admin_api, player_api, db)
    # Free text in the game: a dice comment, a chat line and a note.
    admin_api("POST", f"/games/{g['id']}/dice", json={"sides": 6, "count": 1, "comment": "SECRET-COMMENT"})
    admin_api("POST", f"/games/{g['id']}/message", json={"message": "SECRET-CHAT", "faction": "moderator"})
    history = tmp_path / "history.json"
    history.write_text(admin_api("GET", f"/games/{g['id']}/admin/history").text)

    out = tmp_path / "case.json"
    r = _export(["--from", str(history), "--out", str(out)])
    assert r.returncode == 2 and "still has secret seeds" in r.stdout          # the game is in play
    r = _export(["--from", str(history), "--out", str(out), "--allow-unrevealed"])
    assert r.returncode == 0, r.stdout + r.stderr
    text = out.read_text()
    for secret in ("SECRET-COMMENT", "SECRET-CHAT", "@castle.test", g["name"]):
        assert secret not in text
    case = loads_case(text)
    assert case["anonymised"] and len(case["commands"]) == len(
        db.query(cm.CastleCommand).filter_by(game_id=g["id"]).all())
    # The case replays on its own, with no database to read from.
    env = {k: v for k, v in os.environ.items() if k not in ("DATABASE_URL", "CASTLE_TEST_DATABASE_URL")}
    r = subprocess.run([sys.executable, "-m", "app.castle.replay", "case", str(out)],
                       cwd=BACKEND, env=env, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr


def test_export_refuses_a_game_that_does_not_replay(new_game, admin_api, player_api, db, tmp_path):
    g = new_game("vq")
    _play_a_bit("vq", g, admin_api, player_api, db)
    c = (db.query(cm.CastleCommand).filter_by(game_id=g["id"]).order_by(cm.CastleCommand.seq.desc()).first())
    c.hash_after = "0" * 64                          # a recorded result the code does not reach
    db.commit()
    source = engine.url.render_as_string(hide_password=False)
    r = _export([str(g["id"]), "--source", source, "--out", str(tmp_path / "c.json"), "--allow-unrevealed"])
    assert r.returncode == 1 and "does not replay exactly" in r.stdout
    assert not (tmp_path / "c.json").exists()


def test_a_board_save_replays_only_what_the_page_sent():
    """The effect of a board save also holds what the server added during the
    request (TM: a surrender pending, an automatic victory). The replay sends
    back only the keys the page sent, so the server does the rest again
    (scripted TM game, seed 63: the game did not end on replay)."""
    from app.castle.replay import _free_edit_body
    cmd = {"args": {"body": {"game_variables": {"tm_markers": {"$digest": "x", "$size": 9}},
                             "base": {"tm_markers": {"$digest": "y", "$size": 9}}}},
           "effect": [{"op": "splice", "path": ["tm_markers"], "at": 0, "del": 0, "ins": [{"kind": "control"}]},
                      {"op": "set", "path": ["tm_victory"], "value": {"type": "automatic"}},
                      {"op": "set", "path": ["tm_power_status"], "value": {"catalonia": ["pending"]}}]}
    body = _free_edit_body(cmd, {"tm_markers": []})
    assert body == {"game_variables": {"tm_markers": [{"kind": "control"}]}}


def test_a_minor_power_resolved_on_the_server_replays(new_game, admin_api, player_api, db):
    """Phase 2, PR 3: TM 21.6 is a server action now; its dice and its map
    changes come back the same in the replay."""
    from app.castle.deck_engine import _tm_board_def
    import copy
    g = new_game("tm")
    gid = g["id"]
    admin_api("PATCH", f"/games/{gid}/variables",
              json={"game_variables": {"tm_board": True, "tm_markers": copy.deepcopy(_tm_board_def()["initial"])}})
    admin_api("POST", f"/games/{gid}/tm/minors/resolve", json={"minor": "venice", "mode": "all"})
    admin_api("POST", f"/games/{gid}/tm/minors/resolve", json={"minor": "papacy", "mode": "pope", "pope": "julius_ii",
                                                               "adj": {"france": 2}})
    admin_api("POST", f"/games/{gid}/tm/minors/resolve", json={"minor": "naples", "mode": "event", "resolver": "spain"},
                     params={"faction": FACTIONS["tm"][0]})
    rc, out = _replay(gid)
    assert rc == 0, out
    assert "0 diverged, 0 not replayable" in out
    assert sum(1 for ln in out.splitlines() if "gameplay.tm_resolve_minor" in ln and ln.rstrip().endswith("OK")) == 3


def test_weddings_and_cartography_on_the_server_replay(new_game, admin_api, db):
    """Phase 2, PR 3: a wedding roll, the Death Table and a Cartography VP come
    back the same in the replay."""
    from app.castle.deck_engine import _tm_board_def
    import copy
    g = new_game("tm")
    gid = g["id"]
    ms = copy.deepcopy(_tm_board_def()["initial"]) + [{"kind": "control", "space": "ocean_3", "power": "france", "shape": "hex"}]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_board": True, "tm_markers": ms,
                                                                           "tm_weddings": {"dowry": {"isabella": 3}}}})
    game = db.get(cm.CastleGame, gid)
    game.current_turn = 3          # outside any command: the replay starts again from its resync snapshot
    db.commit()
    admin_api("POST", f"/games/{gid}/tm/cartography", json={"zone": "ocean_3", "player": "france", "award": True})
    admin_api("POST", f"/games/{gid}/tm/weddings", json={"action": "wedding", "bride": "isabella"})
    admin_api("POST", f"/games/{gid}/tm/weddings", json={"action": "death"})
    rc, out = _replay(gid)
    assert rc == 0, out
    assert "3 reproduced, 0 diverged, 0 not replayable" in out


def test_a_pip_minor_resolved_on_the_server_replays(new_game, admin_api, db):
    """Phase 2, PR 3: PIP's minor resolution is a server action now."""
    g = new_game("pip")
    gid = g["id"]
    admin_api("POST", f"/games/{gid}/pip/minors/resolve", json={"minor": "hungary"})
    admin_api("POST", f"/games/{gid}/pip/minors/resolve", json={"minor": "poland", "resolver": "papacy", "adj": {"hre": 1}})
    rc, out = _replay(gid)
    assert rc == 0, out
    assert "0 diverged, 0 not replayable" in out
    assert sum(1 for ln in out.splitlines() if "gameplay.pip_resolve_minor" in ln and ln.rstrip().endswith("OK")) == 2


def test_the_ie_prep_discard_replays(new_game, admin_api, player_api, db):
    """Phase 2, PR 3: IE's Prep Phase discard is one server action now; the
    random card and the stability marker come back the same."""
    import json as _json
    path = os.path.join(BACKEND, "..", "frontend", "castle", "static", "data", "ie-board.json")
    g = new_game("ie")
    gid = g["id"]
    admin_api("PATCH", f"/games/{gid}/variables",
              json={"game_variables": {"ie_board": True, "ie_markers": _json.load(open(path))["initialMarkers"]}})
    for i, f in enumerate(FACTIONS["ie"][:3]):
        player_api(f"p{i + 1}")("POST", f"/games/{gid}/ie/prep-discard", json={"kind": "stab"}, params={"faction": f})
    rc, out = _replay(gid)
    assert rc == 0, out
    assert "0 diverged, 0 not replayable" in out
    assert sum(1 for ln in out.splitlines() if "gameplay.ie_prep_discard" in ln and ln.rstrip().endswith("OK")) == 3


def test_a_tm_move_on_the_server_replays(new_game, admin_api, db):
    """Phase 2, PR 4a: every TM move is a server action; it replays the same."""
    from app.castle.deck_engine import _tm_board_def
    from app.castle.games.tm.spring import _cls
    import copy
    g = new_game("tm")
    gid = g["id"]
    ms = copy.deepcopy(_tm_board_def()["initial"])
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_board": True, "tm_markers": ms}})
    cls = _cls(next(x for x in ms if x.get("kind") == "unit" and x.get("space") == "lisbon"))
    admin_api("POST", f"/games/{gid}/tm/move", json={"from": "lisbon", "to": "santarem", "picks": [{"cls": cls, "n": 1}]})
    admin_api("POST", f"/games/{gid}/tm/move", json={"from": "santarem", "to": "lisbon", "picks": [{"cls": cls, "n": 1}]})
    rc, out = _replay(gid)
    assert rc == 0, out
    assert "0 diverged, 0 not replayable" in out
    assert sum(1 for ln in out.splitlines() if "gameplay.tm_move" in ln and ln.rstrip().endswith("OK")) == 2


def test_a_tm_battle_on_the_server_replays(new_game, admin_api, player_api, db):
    """Phase 2, PR 4a: a move into the enemy with its windows, the field battle,
    the losses and the retreat, all server actions; the replay gives the same."""
    from app.castle.deck_engine import _tm_board_def
    from app.castle.games.tm import engagement as E
    import copy
    g = new_game("tm")
    gid = g["id"]
    gv = {"tm_board": True, "tm_markers": copy.deepcopy(_tm_board_def()["initial"]), "tm_rules": {"engagement": True}}
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": gv})
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_rules": {"engagement": True, "enforce": False}}})   # not about enforcement
    api = lambda f: player_api(f"p{FACTIONS['tm'].index(f) + 1}")
    r = api("portugal")("POST", f"/games/{gid}/tm/move", json={"from": "trujillo", "to": "seville",
                        "picks": E.picks_of(gv, "trujillo", ["portugal"])}, params={"faction": "portugal"}).json()
    st = r["engagement"]
    for _ in range(80):
        if not st or st["step"] == "done":
            break
        waiting = st["waiting"] or admin_api("GET", f"/games/{gid}/tm/engagement/mine").json().get("waiting") or []
        f = waiting[0]
        ask = (st.get("pending") or {}).get("ask")
        body = {"action": "pass"}
        if ask in ("avoid", "intercept"):
            body = {"action": "decline"}
        elif ask == "charge":
            body = {"action": "charge"}
        elif ask == "combat":
            body = {"action": "done"}
        elif ask == "losses":
            avail = [p for p in st["pending"]["avail"] if p.get("cls")]
            n, picks = st["pending"]["n"], []
            for p in sorted(avail, key=lambda p: "|cav|" not in p["cls"]):
                k = min(n, p["n"])
                if k:
                    picks.append({"cls": p["cls"], "n": k})
                    n -= k
            body = {"action": "losses", "data": {"picks": picks}}
        elif ask == "retreat":
            body = {"action": "retreat", "data": {"to": (st["pending"]["destinations"] or [None])[0]}}
        st = api(f)("POST", f"/games/{gid}/tm/engagement", json=body, params={"faction": f}).json()["engagement"]
    assert st["step"] == "done"
    rc, out = _replay(gid)
    assert rc == 0, out
    assert "0 diverged, 0 not replayable" in out

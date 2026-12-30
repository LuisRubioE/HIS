"""castle/commands.py: every state-changing request becomes one command
(docs/CASTLE_FASE0_DISENO.md, 5)."""
import json

import pytest

from app.castle import models as cm
from app.castle.commands import shrink
from app.castle.effect import apply_effect
from app.castle.fingerprint import canonical, state_fingerprint

GAME_TYPES = ("vq", "tm", "pip", "ie")


def _cmds(db, gid):
    db.expire_all()
    return db.query(cm.CastleCommand).filter_by(game_id=gid).order_by(cm.CastleCommand.seq).all()


@pytest.mark.parametrize("code", GAME_TYPES)
def test_creation_is_the_first_command(new_game, db, code):
    g = new_game(code)
    cmds = _cmds(db, g["id"])
    assert [(c.seq, c.kind, c.verb) for c in cmds] == [(1, "setup", "games.create_game")]
    c = cmds[0]
    assert c.hash_before is None and c.hash_after and c.chain_ok is None
    assert c.args["body"]["game_type_code"] == code
    snaps = db.query(cm.CastleSnapshot).filter_by(game_id=g["id"]).all()
    assert [(s.command_seq, s.reason) for s in snaps] == [(1, "genesis")]
    assert snaps[0].state_hash == c.hash_after
    game = db.get(cm.CastleGame, g["id"])
    assert game.state_version == 1
    assert state_fingerprint(db, game)[0] == c.hash_after


@pytest.mark.parametrize("code", GAME_TYPES)
def test_free_edit_records_its_effect_and_chains(new_game, admin_api, db, code):
    g = new_game(code)
    gid = g["id"]
    before = db.get(cm.CastleGame, gid).game_variables or {}
    markers = [{"kind": "unit", "space": f"s{i}", "v": i} for i in range(80)]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"test_board": markers}},
              params={"faction": "moderator"})
    markers[5]["space"] = "moved"
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"test_board": markers}},
              params={"faction": "moderator"})
    cmds = _cmds(db, gid)
    assert [c.seq for c in cmds] == [1, 2, 3]
    assert [c.kind for c in cmds[1:]] == ["moderator", "moderator"]   # the moderator edits
    assert all(c.verb == "games.update_variables" for c in cmds[1:])
    assert all(c.chain_ok for c in cmds[1:])
    # The effect replays the change exactly, and a one-marker move stays small.
    after = db.get(cm.CastleGame, gid).game_variables
    mid = apply_effect(json.loads(canonical(before)), cmds[1].effect)
    assert canonical(apply_effect(mid, cmds[2].effect)) == canonical(after)
    assert len(canonical(cmds[2].effect)) < 300
    assert db.get(cm.CastleGame, gid).state_version == 3


def test_player_edit_is_a_free_edit_with_its_faction(new_game, player_api, db):
    # VQ: in TM and in an automatic IE game a player no longer edits the game's values by hand (14 and 30 Dec 2026)
    from tests.conftest import FACTIONS
    g = new_game("vq")
    f = FACTIONS["vq"][1]
    player_api("p2")("PATCH", f"/games/{g['id']}/variables",
                     json={"game_variables": {"table_note": f}}, params={"faction": f})
    c = _cmds(db, g["id"])[-1]
    assert (c.kind, c.actor_role) == ("free_edit", f)
    assert c.args["query"] == {"faction": f}


def test_failed_request_leaves_no_command(new_game, admin_api, db):
    g = new_game("tm")
    r = admin_api("PATCH", f"/games/{g['id']}/variables",
                  json={"game_variables": {"papacy_ally": "nobody"}}, ok=False)
    assert r.status_code == 400
    assert len(_cmds(db, g["id"])) == 1


def test_journal_only_request_is_not_a_command(new_game, admin_api, db):
    g = new_game("pip")
    admin_api("POST", f"/games/{g['id']}/message", json={"message": "hello", "faction": "moderator"})
    assert len(_cmds(db, g["id"])) == 1


def test_resent_request_id_is_flagged(new_game, admin_api, db):
    g = new_game("ie")
    for v in (1, 2):
        admin_api("PATCH", f"/games/{g['id']}/variables", json={"game_variables": {"x": v}},
                  request_id="same-id-123")
    ids = [c.request_id for c in _cmds(db, g["id"])[1:]]
    assert ids[0] == "same-id-123" and ids[1].startswith("same-id-123~dup")


def test_out_of_band_write_breaks_the_chain(new_game, admin_api, db):
    g = new_game("vq")
    game = db.get(cm.CastleGame, g["id"])
    game.game_variables = {**(game.game_variables or {}), "edited_in_db": True}
    db.commit()
    admin_api("PATCH", f"/games/{g['id']}/variables", json={"game_variables": {"x": 1}})
    assert _cmds(db, g["id"])[-1].chain_ok is False


def test_new_turn_takes_a_snapshot(new_game, admin_api, player_api, db):
    from tests.conftest import FACTIONS
    g = new_game("vq")
    admin_api("PATCH", f"/games/{g['id']}/variables", json={"game_variables": {"hre_preference": "catholic"}})
    # Home cards must be played before passing; discard them through the API.
    for i, f in enumerate(FACTIONS["vq"]):
        hand = player_api(f"p{i + 1}")("GET", f"/games/{g['id']}/hand", params={"faction": f})
        for c in hand.json():
            player_api(f"p{i + 1}")("POST", f"/games/{g['id']}/cards/{c['id']}/discard-hand", params={"faction": f})
    for i, f in enumerate(FACTIONS["vq"]):
        # (an empty hand already passes the player automatically)
        player_api(f"p{i + 1}")("POST", f"/games/{g['id']}/end-turn", params={"faction": f}, ok=False)
    admin_api("POST", f"/games/{g['id']}/advance-turn", params={"faction": "moderator"})
    db.expire_all()
    game = db.get(cm.CastleGame, g["id"])
    assert game.current_turn == 2
    snaps = db.query(cm.CastleSnapshot).filter_by(game_id=g["id"], reason="turn").all()
    last = _cmds(db, g["id"])[-1]
    assert [(s.command_seq, s.state_hash) for s in snaps] == [(last.seq, last.hash_after)]
    assert last.log_seq_from is not None and last.log_seq_to >= last.log_seq_from


def test_existing_game_gets_a_genesis_snapshot(new_game, admin_api, db):
    """A game created before Phase 0 has no commands: its first one records
    the state before it as genesis (seq 0)."""
    g = new_game("pip")
    db.query(cm.CastleSnapshot).filter_by(game_id=g["id"]).delete()
    db.query(cm.CastleCommand).filter_by(game_id=g["id"]).delete()
    db.commit()
    admin_api("PATCH", f"/games/{g['id']}/variables", json={"game_variables": {"x": 1}})
    cmds = _cmds(db, g["id"])
    snaps = db.query(cm.CastleSnapshot).filter_by(game_id=g["id"]).all()
    assert [c.seq for c in cmds] == [1] and cmds[0].chain_ok is None
    assert [(s.command_seq, s.reason, s.state_hash) for s in snaps] == [(0, "genesis", cmds[0].hash_before)]


def test_heal_on_read_is_a_system_command(new_game, admin_api, db):
    g = new_game("tm")
    inst = (db.query(cm.CastleGameCardInstance)
            .filter_by(game_id=g["id"], state="in_hand").order_by(cm.CastleGameCardInstance.id).first())
    inst.state = "headlines_committed"     # orphan: no Headlines phase is open
    db.commit()
    before = len(_cmds(db, g["id"]))
    admin_api("GET", f"/games/{g['id']}")
    c = _cmds(db, g["id"])[-1]
    assert len(_cmds(db, g["id"])) == before + 1
    assert (c.kind, c.verb, c.args) == ("system", "system.heal_orphan_cards", {"instances": [inst.id]})


def test_recording_can_be_switched_off(new_game, admin_api, db, monkeypatch):
    g = new_game("tm")
    monkeypatch.setenv("CASTLE_COMMANDS", "off")
    admin_api("PATCH", f"/games/{g['id']}/variables", json={"game_variables": {"x": 1}})
    assert len(_cmds(db, g["id"])) == 1


def test_large_arguments_are_digested():
    big = {"tm_markers": [{"space": f"s{i}"} for i in range(500)], "faction": "spain"}
    out = shrink({"body": {"game_variables": big}})
    assert out["body"]["game_variables"]["faction"] == "spain"
    assert set(out["body"]["game_variables"]["tm_markers"]) == {"$digest", "$size"}


def test_manual_snapshot(new_game, admin_api, player_api, db):
    g = new_game("pip")
    admin_api("PATCH", f"/games/{g['id']}/variables", json={"game_variables": {"x": 1}})
    r = admin_api("POST", f"/games/{g['id']}/admin/snapshot").json()
    last = _cmds(db, g["id"])[-1]
    assert (r["command_seq"], r["state_hash"]) == (last.seq, last.hash_after)
    assert set(r) == {"id", "command_seq", "state_hash"}          # never the state itself
    snap = db.get(cm.CastleSnapshot, r["id"])
    assert snap.reason == "manual" and snap.state["game"]["game_variables"]["x"] == 1
    # Taking a snapshot changes nothing: no command, the chain goes on.
    assert len(_cmds(db, g["id"])) == last.seq
    # Players cannot.
    assert player_api("p1")("POST", f"/games/{g['id']}/admin/snapshot", ok=False).status_code == 403


def test_a_read_that_writes_is_recorded(new_game, admin_api, player_api, db):
    """Some reads write (a phase created on first look, a self-heal). Such a
    write is recorded as a command of kind "read", so the chain stays whole and
    a replay can make it again by reading again."""
    g = new_game("tm")
    # A game from before colonies existed: reading them seeds them.
    game = db.get(cm.CastleGame, g["id"])
    gv = dict(game.game_variables or {})
    gv.pop("colonies", None)
    game.game_variables = gv
    db.commit()
    before = len(_cmds(db, g["id"]))
    player_api("p1")("GET", f"/games/{g['id']}/tm/colonies")
    cmds = _cmds(db, g["id"])
    assert len(cmds) == before + 1
    c = cmds[-1]
    assert (c.kind, c.http_method, c.verb) == ("read", "GET", "colonies.get_colonies")
    assert c.actor_role == "muslim"
    assert "colonies" in db.get(cm.CastleGame, g["id"]).game_variables
    # A second read writes nothing, so it records nothing.
    player_api("p1")("GET", f"/games/{g['id']}/tm/colonies")
    assert len(_cmds(db, g["id"])) == before + 1


def test_plain_reads_record_nothing(new_game, admin_api, db):
    g = new_game("pip")
    before = len(_cmds(db, g["id"]))
    for path in ("", "/log", "/sync-token", "/discard"):
        admin_api("GET", f"/games/{g['id']}{path}")
    assert len(_cmds(db, g["id"])) == before

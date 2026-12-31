"""Castles of Sand: a game under way survives the app's own backup and restore.

The drill for a long game on staging: a Castles of Sand game in the middle of a
year, a battle open with two tactics picked in secret, is copied with the
encrypted backup (the admin's download), played on, and restored. The restore
must give back that moment exactly: the same state fingerprint, the secret
picks, the seed and its counter (so the next roll is the roll it would have
been), and a command chain that goes on unbroken.
"""
import json
import os

from cryptography.fernet import Fernet

from app.castle import models as cm
from app.castle.fingerprint import state_fingerprint
from app.routers.admin_import import _restore_jobs, _run_restore_job, build_encrypted_backup, decrypt_backup

ORDER = ["jerusalem", "antioch", "artoquids", "fatimids", "byzantium", "seljuk"]
WHO = dict(zip(ORDER, ["p1", "p2", "p3", "p4", "p5", "p6"]))


def test_a_cos_game_under_way_survives_backup_and_restore(new_game, db, player_api, monkeypatch):
    monkeypatch.setenv("BACKUP_ENCRYPTION_KEY", Fernet.generate_key().decode())
    g = new_game("cos")
    gid = g["id"]
    api = {f: player_api(WHO[f]) for f in ORDER}
    url = f"/games/{gid}"
    y = lambda f, **b: api[f]("POST", f"{url}/cos/year", params={"faction": f}, json=b).json()["cos"]
    bt = lambda f, **b: api[f]("POST", f"{url}/cos/battle", params={"faction": f}, json=b).json()
    hand = lambda f: [c for c in api[f]("GET", f"{url}/hand", params={"faction": f}).json()
                      if c.get("state") == "in_hand" and c.get("deck_type") == "main"]

    # 1110, the first turn: a Main Event revealed, then a battle half chosen
    for f, ids in (api["jerusalem"]("GET", url).json()["game_variables"]["cos"].get("offers") or {}).items():
        api[f]("POST", f"{url}/cos/keep-offer", params={"faction": f}, json={"keep": ids[0]})
    for f in ORDER:
        c = y(f, action="bid", n=0)
    while c["stage"] == "order":
        c = y(next(f for f in c["picks"]["queue"] if f not in c["picks"]["done"]), action="pick")
    for f in c["order"]:
        c = y(f, action="main", card=hand(f)[0]["id"])
    y(c["dominant"], action="reveal")
    bt("jerusalem", action="open", where="Ascalon", attackers=["jerusalem", "antioch"], defenders=["fatimids"])
    bt("jerusalem", action="pick", tactic="VS", detail=[{"n": 2, "s": "H", "cav": "heavy"}], adv=1)
    bt("antioch", action="pick", tactic="FD", detail=[{"n": 3, "s": "M"}])

    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    before, _ = state_fingerprint(db, game)
    seq_before = db.query(cm.CastleCommand).filter_by(game_id=gid).count()
    _, content = build_encrypted_backup(db)
    db.rollback()
    # the backup holds the hidden things too: the secret picks and the seed
    plain = json.loads(decrypt_backup(json.loads(content), os.environ["BACKUP_ENCRYPTION_KEY"]))
    t = plain["tables"]
    row = next(r for r in t["castle_games"] if r["id"] == gid)
    gv = row["game_variables"] if isinstance(row["game_variables"], dict) else json.loads(row["game_variables"])
    assert set(gv["cos_secret"]["tactics"]) == {"jerusalem", "antioch"}
    assert any(r["game_id"] == gid for r in t["castle_game_rng"])
    assert any(r["game_id"] == gid for r in t["castle_snapshots"])

    # The game goes on: the last tactic, the reveal, the dice
    bt("fatimids", action="pick", tactic="FD", detail=[{"n": 4, "s": "M"}])
    rolled_first = bt("jerusalem", action="roll")["revealed"]["rolled"]

    # Restore the backup (the same job the admin's upload starts)
    db.close()
    _run_restore_job("cos-drill", content)
    assert _restore_jobs["cos-drill"]["status"] == "done", _restore_jobs["cos-drill"]
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    after, _ = state_fingerprint(db, game)
    assert after == before                                          # exactly the moment of the backup
    assert db.query(cm.CastleCommand).filter_by(game_id=gid).count() == seq_before
    assert game.game_variables["cos_battle"]["picks_in"] == ["jerusalem", "antioch"]
    mine = api["jerusalem"]("GET", f"{url}/cos/battle/mine", params={"faction": "jerusalem"}).json()["pick"]
    assert mine["tactic"] == "VS"                                   # the secret pick came back

    # And it plays on from there: the same last pick gives the same dice
    bt("fatimids", action="pick", tactic="FD", detail=[{"n": 4, "s": "M"}])
    assert bt("jerusalem", action="roll")["revealed"]["rolled"] == rolled_first
    db.expire_all()
    last = db.query(cm.CastleCommand).filter_by(game_id=gid).order_by(cm.CastleCommand.seq.desc()).first()
    assert last.chain_ok is True                                    # no change outside the log

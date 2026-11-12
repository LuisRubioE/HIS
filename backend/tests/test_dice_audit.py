"""Players can check the dice of a finished game on their own
(GET /games/{id}/dice-audit, verify_rng.verify_audit, castle-dice-verify.js)."""
import json
import pathlib
import shutil
import subprocess

import pytest

from app.castle import models as cm
from app.castle.verify_rng import verify_audit
from tests.test_seed_lifecycle import _finish_vq_game

@pytest.fixture(autouse=True)
def _seal_public(monkeypatch):
    monkeypatch.setenv("CASTLE_DICE_SEAL_PUBLIC", "1")


JS = pathlib.Path(__file__).resolve().parents[2] / "frontend" / "castle" / "static" / "js" / "castle-dice-verify.js"


def _verify_js(audit: dict) -> dict:
    script = (f"import {{ verifyAudit }} from {json.dumps(JS.as_uri())};\n"
              f"const r = await verifyAudit({json.dumps(audit)});\n"
              "console.log(JSON.stringify(r));")
    out = subprocess.run(["node", "--input-type=module", "-e", script],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_audit_of_a_game_in_play_shows_only_the_seal(new_game, admin_api, player_api):
    g = new_game("tm")
    admin_api("POST", f"/games/{g['id']}/dice", json={"sides": 6, "count": 3})
    a = player_api("p1")("GET", f"/games/{g['id']}/dice-audit").json()
    assert [(e["revealed"], e["seed"], e["counter"]) for e in a["epochs"]] == [(False, None, None)]
    assert a["commands"] == []                     # no draw of a game in play leaves the server
    assert player_api("p7")("GET", f"/games/{g['id']}/dice-audit", ok=False).status_code == 403


def test_audit_of_a_finished_game_checks_out(new_game, admin_api, player_api, db):
    g = _finish_vq_game(new_game, admin_api, player_api, db)
    a = player_api("p1")("GET", f"/games/{g['id']}/dice-audit").json()
    assert a["epochs"][0]["revealed"] and a["commands"]
    r = verify_audit(a)
    assert r["problems"] == [] and r["draws"] > 0
    # A command that claims more (or fewer) draws than it made is caught.
    forged = json.loads(json.dumps(a))
    forged["commands"][0]["to"] += 1
    assert verify_audit(forged)["problems"]
    # A forged seed is caught too.
    forged2 = json.loads(json.dumps(a))
    forged2["epochs"][0]["seed"] = "00" * 32
    assert any("seal" in p for p in verify_audit(forged2)["problems"])


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_browser_check_agrees_with_the_server(new_game, admin_api, player_api, db):
    g = _finish_vq_game(new_game, admin_api, player_api, db)
    # Some dice in a second series too: reopen the game and roll.
    game = db.get(cm.CastleGame, g["id"])
    game.status = "active"
    db.commit()
    admin_api("POST", f"/games/{g['id']}/dice", json={"sides": 20, "count": 4})
    admin_api("POST", f"/games/{g['id']}/dice", json={"sides": 6, "count": 2})
    from app.castle.rng import reveal_current_epoch     # and the second series ends too
    reveal_current_epoch(db, db.get(cm.CastleGame, g["id"]))
    db.commit()
    a = player_api("p1")("GET", f"/games/{g['id']}/dice-audit").json()
    assert [e["epoch"] for e in a["epochs"]] == [0, 1] and all(e["revealed"] for e in a["epochs"])
    py, js = verify_audit(a), _verify_js(a)
    assert py["problems"] == [] and js["problems"] == []
    assert (js["commands"], js["draws"]) == (py["commands"], py["draws"])
    forged = json.loads(json.dumps(a))
    c = next(c for c in forged["commands"] if c["verb"] == "games.roll_dice")
    c["draws"][0][2] = c["draws"][0][2] % 6 + 1
    assert _verify_js(forged)["problems"] and verify_audit(forged)["problems"]

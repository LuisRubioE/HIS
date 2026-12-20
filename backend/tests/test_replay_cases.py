"""Every anonymised game in tests/replay_cases replays exactly."""
import os
import pathlib
import subprocess
import sys
import tempfile

import pytest

CASES = sorted((pathlib.Path(__file__).parent / "replay_cases").glob("*.json"))
BACKEND = pathlib.Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("case", CASES, ids=[c.stem for c in CASES])
def test_case_replays(case):
    env = {k: v for k, v in os.environ.items() if k not in ("DATABASE_URL", "CASTLE_TEST_DATABASE_URL")}
    scratch = f"sqlite:///{tempfile.mkdtemp()}/case.db"
    r = subprocess.run([sys.executable, "-m", "app.castle.replay", "case", str(case), "--scratch", scratch],
                       cwd=BACKEND, env=env, capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout + r.stderr
    # the moderator's undo (docs/CASTLE_DESHACER_DISENO.md): every command replayed kept the
    # recipe that leads back, step by step, to the state recorded before it
    r = subprocess.run([sys.executable, "-m", "tests.undo_chain_check", scratch],
                       cwd=BACKEND, env=env, capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout + r.stderr

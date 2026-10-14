"""Entry point: `python -m playtest.run` (Railway service start command).

Always exits 0: Railway restarts services that fail, and a restart must never
launch a second paid run. (A rerun with the same PLAYTEST_GAME_NAME is skipped
anyway.) Problems are printed to the service log.
"""
from __future__ import annotations

import sys
import time
import traceback

from .config import Config


def main() -> int:
    cfg = Config()
    problems = cfg.validate()
    if problems:
        print("[playtest] Not starting:\n  - " + "\n  - ".join(problems), flush=True)
        return 0
    if cfg.fake_llm:
        from .fake import FakeClient
        client = FakeClient()
    else:
        import anthropic
        client = anthropic.Anthropic(max_retries=0, timeout=600)
    from .orchestrator import AlreadyRan, Playtest
    try:
        pt = Playtest(cfg, client)
        doc = pt.run()
        print("\n\n" + "=" * 80 + "\n" + doc, flush=True)
    except AlreadyRan as exc:
        print(f"[playtest] {exc}", flush=True)
    except Exception:
        print("[playtest] FAILED:\n" + traceback.format_exc(), flush=True)
    print("[playtest] Finished. The service stays idle; it will not run again with the same PLAYTEST_GAME_NAME.", flush=True)
    if cfg.idle_after_run:
        while True:          # keep the container up so Railway does not restart it
            time.sleep(3600)
    return 0


if __name__ == "__main__":
    sys.exit(main())

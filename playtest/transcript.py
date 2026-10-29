"""Run log: everything the harness and the agents did, kept for the final reports.

Written as JSON lines to the output directory and echoed to stdout, so Railway's
log viewer shows the game as it happens.
"""
from __future__ import annotations

import json
import os
import threading
import time
from typing import Any


class Transcript:
    def __init__(self, out_dir: str):
        os.makedirs(out_dir, exist_ok=True)
        self.out_dir = out_dir
        self.path = os.path.join(out_dir, "transcript.jsonl")
        self._lock = threading.Lock()
        self.server_errors: list[dict] = []

    def _write(self, rec: dict) -> None:
        rec = {"t": time.strftime("%H:%M:%S"), **rec}
        line = json.dumps(rec, ensure_ascii=False, default=str)
        with self._lock:
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(line + "\n")

    def info(self, msg: str) -> None:
        print(f"[playtest] {msg}", flush=True)
        self._write({"type": "info", "msg": msg})

    def api(self, seat: str, method: str, path: str, params: Any, body: Any, result: Any) -> None:
        err = isinstance(result, dict) and "error" in result
        tag = f"ERR {result.get('error')}" if err else "ok"
        print(f"  [{seat}] {method} {path} {params or ''} -> {tag}"
              + (f": {str(result.get('detail'))[:200]}" if err else ""), flush=True)
        self._write({"type": "api", "seat": seat, "method": method, "path": path,
                     "params": params, "body": body, "result": result if err else "ok"})

    def server_error(self, seat: str, method: str, path: str, params: Any, body: Any, result: Any) -> None:
        rec = {"seat": seat, "method": method, "path": path, "params": params, "body": body, "result": result}
        self.server_errors.append(rec)
        self._write({"type": "server_error", **rec})

    def usage(self, seat: str, step: int, u: dict) -> None:
        self._write({"type": "usage", "seat": seat, "step": step, **u})

    def agent(self, seat: str, kind: str, text: str) -> None:
        print(f"  <{seat}> {kind}: {text[:400]}", flush=True)
        self._write({"type": "agent", "seat": seat, "kind": kind, "text": text})

    def save(self, name: str, text: str) -> str:
        p = os.path.join(self.out_dir, name)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        return p

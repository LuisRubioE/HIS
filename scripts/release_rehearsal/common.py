"""Shared plumbing for the release rehearsal: safety checks, Postgres scratch
databases, exporting a version of the code and running it as a server.

Nothing here ever writes to a database whose name does not start with
``castle_rehearsal`` or that is not on this machine (docs/RELEASE_REHEARSAL.md).
"""
import json
import os
import secrets
import shutil
import signal
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit, urlunsplit

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))

SCRATCH_PREFIX = "castle_rehearsal"
LOCAL_HOSTS = {"", "localhost", "127.0.0.1", "::1"}
# Databases of other local tools that the rehearsal must never touch, even by mistake.
FORBIDDEN_DBS = ("castle_test", "castle_ci", "castle_e2e")
DEFAULT_PG = os.environ.get("REHEARSAL_PG_URL", "postgresql://castle:castle@localhost:5432/postgres")


class RehearsalError(RuntimeError):
    pass


def log(msg: str) -> None:
    print(f"[rehearsal {time.strftime('%H:%M:%S')}] {msg}", flush=True)


# ── URLs and safety ──────────────────────────────────────────────────────────

def db_url(base_url: str, dbname: str) -> str:
    """The URL of database ``dbname`` on the same server as ``base_url``."""
    p = urlsplit(base_url)
    return urlunsplit((p.scheme, p.netloc, "/" + dbname, p.query, p.fragment))


def db_name(url: str) -> str:
    return urlsplit(url).path.lstrip("/")


def assert_local(url: str) -> None:
    host = urlsplit(url).hostname or ""
    if host not in LOCAL_HOSTS:
        raise RehearsalError(
            f"refusing to use {host!r}: the rehearsal only works on a database on this machine. "
            "Take a dump of production with pg_dump and pass it with --dump (docs/RELEASE_REHEARSAL.md).")


def assert_scratch(dbname: str) -> None:
    if not dbname.startswith(SCRATCH_PREFIX) or any(dbname.startswith(f) for f in FORBIDDEN_DBS):
        raise RehearsalError(f"refusing to write to database {dbname!r}: scratch databases must be "
                             f"named {SCRATCH_PREFIX}*")


def pg_env(url: str) -> dict:
    """Environment for the libpq command-line tools (pg_dump, psql, pg_restore)."""
    p = urlsplit(url)
    env = dict(os.environ)
    if p.hostname:
        env["PGHOST"] = p.hostname
    if p.port:
        env["PGPORT"] = str(p.port)
    if p.username:
        env["PGUSER"] = p.username
    if p.password:
        env["PGPASSWORD"] = p.password
    return env


def connect(url: str, readonly: bool = False):
    import psycopg2
    assert_local(url)
    conn = psycopg2.connect(url)
    conn.autocommit = True
    if readonly:
        with conn.cursor() as cur:
            cur.execute("SET default_transaction_read_only = on")
    return conn


# ── Scratch databases ────────────────────────────────────────────────────────

def recreate_db(admin_url: str, dbname: str) -> str:
    assert_local(admin_url)
    assert_scratch(dbname)
    conn = connect(admin_url)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                        "WHERE datname = %s AND pid <> pg_backend_pid()", (dbname,))
            cur.execute(f'DROP DATABASE IF EXISTS "{dbname}"')
            cur.execute(f'CREATE DATABASE "{dbname}"')
    finally:
        conn.close()
    return db_url(admin_url, dbname)


def copy_db(admin_url: str, source: str, target: str) -> str:
    """A copy of scratch database ``source`` (CREATE DATABASE ... TEMPLATE):
    exact, and much faster than a second restore. Nothing may be connected
    to the source while it is copied."""
    assert_local(admin_url)
    assert_scratch(source)
    assert_scratch(target)
    conn = connect(admin_url)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                        "WHERE datname IN (%s, %s) AND pid <> pg_backend_pid()", (source, target))
            cur.execute(f'DROP DATABASE IF EXISTS "{target}"')
            cur.execute(f'CREATE DATABASE "{target}" TEMPLATE "{source}"')
    finally:
        conn.close()
    return db_url(admin_url, target)


def drop_db(admin_url: str, dbname: str) -> None:
    assert_local(admin_url)
    assert_scratch(dbname)
    conn = connect(admin_url)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                        "WHERE datname = %s AND pid <> pg_backend_pid()", (dbname,))
            cur.execute(f'DROP DATABASE IF EXISTS "{dbname}"')
    finally:
        conn.close()


def dump_format(path: str) -> str:
    with open(path, "rb") as f:
        head = f.read(5)
    if head == b"PGDMP":
        return "custom"
    if os.path.isdir(path):
        return "directory"
    return "plain"


# Errors a plain dump from a newer or differently configured server gives on
# restore, that change nothing in the data: owners and grants of roles that do
# not exist here, settings this server does not know.
_HARMLESS_RESTORE = ("role \"", "unrecognized configuration parameter", "must be owner of",
                     "permission denied to change default privileges",
                     "schema \"public\" already exists", "extension \"plpgsql\" already exists")


def restore_dump(dump_path: str, target_url: str) -> dict:
    """Restore a pg_dump file (plain SQL, custom or directory format) into an
    empty scratch database. Returns what happened, harmless errors included."""
    assert_local(target_url)
    assert_scratch(db_name(target_url))
    fmt = dump_format(dump_path)
    env = pg_env(target_url)
    dbn = db_name(target_url)
    t0 = time.time()
    if fmt == "plain":
        cmd = ["psql", "-X", "-q", "-d", dbn, "-f", dump_path]
    else:
        cmd = ["pg_restore", "--no-owner", "--no-acl", "-d", dbn, dump_path]
    r = subprocess.run(cmd, env=env, capture_output=True, text=True)
    errors = [ln for ln in r.stderr.splitlines() if "ERROR" in ln or "error:" in ln]
    serious = [e for e in errors if not any(h in e for h in _HARMLESS_RESTORE)]
    # pg_restore ends with "errors ignored on restore: N" when anything failed
    serious = [e for e in serious if "errors ignored on restore" not in e]
    out = {"format": fmt, "command": " ".join(cmd[:-1] + [os.path.basename(dump_path)]),
           "seconds": round(time.time() - t0, 1), "ignored_errors": [e for e in errors if e not in serious],
           "errors": serious}
    if serious:
        raise RehearsalError(f"restore of {dump_path} into {dbn} failed:\n" + "\n".join(serious[:20]))
    return out


def dump_db(source_url: str, out_path: str) -> None:
    """pg_dump a LOCAL database (custom format) — used for --source-url and the fixture."""
    assert_local(source_url)
    r = subprocess.run(["pg_dump", "-Fc", "--no-owner", "--no-acl", "-f", out_path, db_name(source_url)],
                       env=pg_env(source_url), capture_output=True, text=True)
    if r.returncode != 0:
        raise RehearsalError(f"pg_dump failed: {r.stderr[-2000:]}")


# ── Code versions ────────────────────────────────────────────────────────────

def git(*args, cwd=REPO) -> str:
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RehearsalError(f"git {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout.strip()


def export_code(ref: str, dest: str, fetch: bool = False) -> dict:
    """A clean copy of the code at ``ref`` in ``dest`` (git archive: no
    worktree to clean up, no untracked files from the working copy).

    ``ref`` = "WORKTREE" uses this checkout as it is, untracked files aside."""
    if ref == "WORKTREE":
        return {"ref": "WORKTREE", "commit": git("rev-parse", "HEAD"), "dir": REPO,
                "dirty": bool(git("status", "--porcelain", "--untracked-files=no"))}
    if fetch:
        try:
            git("fetch", "--quiet", "origin")
        except RehearsalError as e:
            log(f"warning: git fetch failed ({e}); using the refs already here")
    commit = git("rev-parse", ref)
    if os.path.exists(dest):
        shutil.rmtree(dest)
    os.makedirs(dest)
    p = subprocess.Popen(["git", "archive", "--format=tar", commit], cwd=REPO, stdout=subprocess.PIPE)
    with tarfile.open(fileobj=p.stdout, mode="r|") as tf:
        tf.extractall(dest)
    if p.wait() != 0:
        raise RehearsalError(f"git archive {ref} failed")
    return {"ref": ref, "commit": commit, "dir": dest, "subject": git("log", "-1", "--format=%s", commit)}


def castle_client_version(code_dir: str) -> str:
    import re
    try:
        with open(os.path.join(code_dir, "frontend", "castle", "index.html"), encoding="utf-8") as f:
            m = re.search(r"castle-app\.js\?v=([\w.-]+)", f.read())
        return m.group(1) if m else ""
    except OSError:
        return ""


# ── Servers ──────────────────────────────────────────────────────────────────

def server_env(database_url: str, secret: str) -> dict:
    """A clean environment: only what the app needs to run. No SMTP / Resend /
    VAPID keys, so a copy of production can never e-mail or push to real users,
    and no ADMIN_* bootstrap."""
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "LC_ALL", "TZ", "TMPDIR")}
    env.update({"DATABASE_URL": database_url, "SECRET_KEY": secret, "ENVIRONMENT": "development",
                "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1"})
    return env


class Server:
    def __init__(self, label: str, code_dir: str, database_url: str, port: int, secret: str,
                 log_path: str, python: str):
        assert_local(database_url)
        assert_scratch(db_name(database_url))
        self.label, self.code_dir, self.database_url = label, code_dir, database_url
        self.port, self.secret, self.log_path, self.python = port, secret, log_path, python
        self.proc = None
        self.base = f"http://127.0.0.1:{port}"
        self.started_seconds = None

    def start(self, timeout: float = 180) -> dict:
        """Start uvicorn as production does (cd backend && uvicorn app.main:app).
        The app migrates the database at start-up; a failing migration = no start."""
        if _port_busy(self.port):
            raise RehearsalError(f"port {self.port} is already in use")
        t0 = time.time()
        self._log = open(self.log_path, "w")
        self.proc = subprocess.Popen(
            [self.python, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(self.port)],
            cwd=os.path.join(self.code_dir, "backend"), env=server_env(self.database_url, self.secret),
            stdout=self._log, stderr=subprocess.STDOUT, start_new_session=True)
        while time.time() - t0 < timeout:
            if self.proc.poll() is not None:
                return {"ok": False, "seconds": round(time.time() - t0, 1), "exit_code": self.proc.returncode,
                        "log_tail": self.log_tail()}
            try:
                with urllib.request.urlopen(self.base + "/health", timeout=2) as r:
                    if r.status == 200:
                        self.started_seconds = round(time.time() - t0, 1)
                        return {"ok": True, "seconds": self.started_seconds, "log_tail": self.log_tail(40)}
            except (urllib.error.URLError, ConnectionError, OSError):
                pass
            time.sleep(0.5)
        self.stop()
        return {"ok": False, "seconds": timeout, "error": "timeout", "log_tail": self.log_tail()}

    def log_tail(self, n: int = 60) -> str:
        try:
            with open(self.log_path, encoding="utf-8", errors="replace") as f:
                return "".join(f.readlines()[-n:])
        except OSError:
            return ""

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            try:
                os.killpg(self.proc.pid, signal.SIGTERM)
                self.proc.wait(timeout=15)
            except (subprocess.TimeoutExpired, ProcessLookupError):
                try:
                    os.killpg(self.proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        if getattr(self, "_log", None):
            self._log.close()
            self._log = None


def _port_busy(port: int) -> bool:
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def new_secret() -> str:
    return secrets.token_hex(32)


# ── Running code under a given version of the app ────────────────────────────

def run_bridge(code_dir: str, python: str, database_url: str, command: str, payload: dict,
               secret: str = "unused", timeout: float = 600, readonly: bool = True) -> dict:
    """Run app_bridge.py with ``code_dir``'s backend importable (its ``app``
    package), against ``database_url``, and return its JSON answer. Read-only
    unless told otherwise: the session cannot write even by mistake."""
    assert_local(database_url)
    if readonly:
        sep = "&" if "?" in database_url else "?"
        database_url = f"{database_url}{sep}options=-c%20default_transaction_read_only%3Don"
    else:
        assert_scratch(db_name(database_url))
    env = server_env(database_url, secret)
    env["PYTHONPATH"] = os.path.join(code_dir, "backend")
    r = subprocess.run([python, os.path.join(HERE, "app_bridge.py"), command],
                       input=json.dumps(payload), cwd=os.path.join(code_dir, "backend"), env=env,
                       capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RehearsalError(f"app_bridge {command} failed:\n{r.stderr[-3000:]}")
    return json.loads(r.stdout.strip().splitlines()[-1])


def write_json(path: str, data) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False, sort_keys=True, default=str)


def python_default() -> str:
    return sys.executable

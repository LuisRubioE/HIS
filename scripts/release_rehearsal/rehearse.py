#!/usr/bin/env python3
"""CASTLE release rehearsal: run the new code on a copy of production and
prove, game by game, that nothing breaks and exactly what changes.

    python scripts/release_rehearsal/rehearse.py --dump prod.dump

Steps (docs/RELEASE_REHEARSAL.md):
  1. restore the dump into castle_rehearsal_old
  2. OLD code (origin/main) on it: read every active game as every seat (a
     warm-up pass, then the compared pass)
  3. castle_rehearsal_new = a copy of the old database as the old code left it;
     NEW code (this checkout) on it: its start-up migrates the copy as
     production's would; schema diff, row counts, content digests; same reads
  4. compare per game and seat; classify each difference (compare.KNOWN_CHANGES)
  5. derived values (derived_checks.py): what the first write will change
  6. first-write simulation on the new copy: one no-op save per game
  7. browser: open each game as each seat in Chromium (new code); it may
     write too (the SPA saves some board state on load): reported
  8. report (Markdown + JSON); exit 0 = nothing to review, 1 = review, 2 = errors
  9. stop the servers; drop the scratch databases (unless --keep-dbs)

Only ever writes to local databases named castle_rehearsal*.
"""
import argparse
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import httpx  # noqa: E402

import capture as cap  # noqa: E402
import compare as cmp  # noqa: E402
import dbtools  # noqa: E402
import report as rep  # noqa: E402
from common import (DEFAULT_PG, RehearsalError, Server, assert_local, castle_client_version, connect,  # noqa: E402
                    copy_db, db_name, drop_db, dump_db, export_code, log, new_secret, recreate_db, restore_dump,
                    run_bridge, write_json)

OLD_DB, NEW_DB = "castle_rehearsal_old", "castle_rehearsal_new"

# Tables and columns the new code is known to add, and why. Anything else the
# new start-up adds is still allowed (adding is safe) but listed as unannounced;
# anything it removes or changes needs review.
KNOWN_SCHEMA_ADDS = {
    "table castle_game_rng": "Phase 0: secret seed and counter of each game's random generator (castle/rng.py)",
    "table castle_commands": "Phase 0: command recorder, one row per state-changing request (castle/commands.py)",
    "table castle_snapshots": "Phase 0: full state documents at key points (castle/fingerprint.py)",
    "table castle_undo_steps": "The moderator's undo: the recipe that undoes each command (castle/undo_steps.py, migration 0011)",
    "table castle_waits": "The moderator's clocks: how long the table waited for each faction (castle/waits.py, migration 0012)",
    "table castle_request_answers": "Writes already done and their answers, for a request a browser sends twice (castle/once.py, migration 0016)",
    "table castle_client_events": "Browser errors, failed saves and tripped guards nobody would see (castle/client_events.py, migration 0003)",
    "table alembic_version": "Alembic baseline: records the schema revision (docs/MIGRATIONS.md)",
    "column castle_games.state_version": "Phase 0: command counter of each game",
    "column games.stage": "Tournaments: round / stage of a table",
    "column tournaments.format": "Tournaments: cup / league / swiss",
    "column tournaments.rules": "Tournaments: rules text",
    "column tournament_players.status": "Tournaments: active / waiting / withdrawn",
    "column tournament_players.notes": "Tournaments: roster notes",
    "column tournament_players.license": "Tournaments: League roster licence",
    "column tournament_players.yellow_cards": "Tournaments: yellow cards",
    "column tournament_players.replaces": "Tournaments: replacement players",
    "column game_substitutions.turn": "Tournaments: game turn of a substitution",
}


def _scope(url: str, args) -> list:
    """The games to rehearse, with their players and seats, read from the copy."""
    conn = connect(url, readonly=True)
    try:
        cur = conn.cursor()
        cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'users'")
        ucols = {r[0] for r in cur.fetchall()}
        tv = "u.token_version" if "token_version" in ucols else "0"
        where = ["g.deleted_at IS NULL"]
        params: list = []
        if args.games:
            where = ["g.id = ANY(%s)"]
            params.append([int(x) for x in args.games.split(",")])
        elif not args.all_games:
            where.append("g.status = 'active'")
        cur.execute(f"SELECT g.id, g.name, g.game_type_code, g.status, g.current_turn, g.deleted_at "
                    f"FROM castle_games g WHERE {' AND '.join(where)} ORDER BY g.id", params)
        games = [dict(zip(("id", "name", "game_type_code", "status", "current_turn", "deleted_at"), r))
                 for r in cur.fetchall()]
        for g in games:
            cur.execute(f"SELECT p.id, p.user_id, p.faction, p.status, p.current_vp, u.email, "
                        f"coalesce(u.first_name, '') || ' ' || coalesce(u.last_name, ''), {tv} "
                        f"FROM castle_game_players p LEFT JOIN users u ON u.id = p.user_id "
                        f"WHERE p.game_id = %s ORDER BY p.id", (g["id"],))
            g["players"] = [dict(zip(("id", "user_id", "faction", "status", "current_vp", "email", "name", "tv"), r))
                            for r in cur.fetchall()]
            g["seats"] = cap.seats_of(g["players"])
        return games
    finally:
        conn.close()


def _snapshot(url: str, game_ids: list, digest_cols=None) -> dict:
    schema = dbtools.schema_snapshot(url)
    cols = digest_cols or {t: list(i["columns"]) for t, i in schema["tables"].items()}
    cols = {t: [c for c in cs if c in schema["tables"].get(t, {}).get("columns", {})] for t, cs in cols.items()}
    return {"schema": schema,
            "counts": dbtools.row_counts(url, schema["tables"]),
            "digests": dbtools.table_digests(url, {t: c for t, c in cols.items() if t in schema["tables"]}),
            "digest_columns": cols,
            "per_game": dbtools.per_game_digests(url, schema, game_ids)}


def _alembic(url: str) -> list:
    conn = connect(url, readonly=True)
    try:
        cur = conn.cursor()
        cur.execute("SELECT to_regclass('public.alembic_version')")
        if cur.fetchone()[0] is None:
            return []
        cur.execute("SELECT version_num FROM alembic_version")
        return [r[0] for r in cur.fetchall()]
    finally:
        conn.close()


def _start(label, code, url, port, secret, work, python) -> Server:
    srv = Server(label, code["dir"], url, port, secret, os.path.join(work, f"server-{label}.log"), python)
    log(f"{label}: starting the server on port {port} (its start-up migrates the copy)")
    srv.start_result = srv.start()
    log(f"{label}: {'started' if srv.start_result['ok'] else 'FAILED to start'} "
        f"in {srv.start_result['seconds']}s")
    return srv


def _progress(label):
    def p(i, n):
        if i == n or i % 10 == 0:
            log(f"{label}: read {i}/{n} games")
    return p


# ── Browser check ────────────────────────────────────────────────────────────

def _browser(srv: Server, games: list, tokens: dict, work: str, args) -> list:
    shots = os.path.join(work, "screenshots")
    os.makedirs(shots, exist_ok=True)
    jobs = []
    for g in games:
        for s in g["seats"]:
            tok = tokens.get(str(s["user_id"]))
            if tok:
                jobs.append({"game_id": g["id"], "seat": s["key"], "faction": s["faction"], "token": tok,
                             "screenshot": os.path.join(shots, f"game-{g['id']}-{s['key'].replace('@', '_')}.png")})
    jobs_path = os.path.join(work, "browser-jobs.json")
    out_path = os.path.join(work, "browser-results.json")
    with open(jobs_path, "w") as f:
        json.dump({"base": srv.base, "concurrency": args.browser_concurrency, "jobs": jobs}, f)
    log(f"browser: opening {len(jobs)} pages ({len(games)} games x seats)")
    r = subprocess.run([args.node, os.path.join(HERE, "browser_check.js"), jobs_path, out_path],
                       capture_output=True, text=True, timeout=max(600, 60 * len(jobs)))
    os.remove(jobs_path)     # it holds the seats' tokens
    if r.returncode != 0 or not os.path.exists(out_path):
        raise RehearsalError(f"browser check failed to run: {r.stderr[-2000:]}")
    with open(out_path) as f:
        return json.load(f)


# ── First write ──────────────────────────────────────────────────────────────

def _writer_seat(g: dict):
    mod = [s for s in g["seats"] if s["faction"] == "moderator"]
    return (mod or g["seats"] or [None])[0]


def _simulate(srv: Server, games: list, tokens: dict, new_code: dict, args) -> dict:
    """One no-op variables save per game (as its moderator, else its first
    seat): what the first write after the release does to each game."""
    targets = [g for g in games if g["status"] == "active" and _writer_seat(g)
               and (args.simulate == "all" or g["game_type_code"] in args.simulate.split(","))]
    if not targets:
        return {"games": {}}
    ids = [g["id"] for g in targets]
    url = srv.database_url
    fp_before = run_bridge(new_code["dir"], args.python, url, "fingerprint", {"game_ids": ids})
    out = {}
    with httpx.Client(base_url=srv.base + "/api/castle", timeout=120) as c:
        for g in targets:
            seat = _writer_seat(g)
            h = {"Authorization": f"Bearer {tokens[str(seat['user_id'])]}"}
            log_before = c.get(f"/games/{g['id']}/log", headers=h).json()
            r = c.patch(f"/games/{g['id']}/variables", params={"faction": seat["faction"]}, json={},
                        headers={**h, "X-Castle-Request-Id": f"rehearsal-{g['id']}"})
            res = {"seat": seat["key"], "status": r.status_code,
                   "detail": None if r.status_code < 300 else r.text[:500]}
            game_after = c.get(f"/games/{g['id']}", headers=h).json()
            log_after = c.get(f"/games/{g['id']}/log", headers=h).json()
            seen = {e.get("id") for e in log_before if isinstance(e, dict)}
            res["new_log"] = [{"action_type": e.get("action_type"), "action_data": e.get("action_data")}
                              for e in log_after if isinstance(e, dict) and e.get("id") not in seen]
            res["vp_after"] = {p["faction"]: p.get("current_vp") for p in game_after.get("players", [])
                               if p.get("faction")}
            out[str(g["id"])] = res
    fp_after = run_bridge(new_code["dir"], args.python, url, "fingerprint", {"game_ids": ids})
    for gid, res in out.items():
        res.update(state_changes(fp_before.get(gid, {}), fp_after.get(gid, {})))
    derived_after = run_bridge(new_code["dir"], args.python, url, "derived", {"game_ids": ids})
    return {"games": out, "derived_after": derived_after}


def state_changes(b: dict, a: dict, limit: int = 20) -> dict:
    """What changed in a game's state between two fingerprint documents."""
    if "parts" not in b or "parts" not in a:
        return {}
    pb, pa = b["parts"], a["parts"]
    parts = sorted(k for k in set(pb) | set(pa) if pb.get(k) != pa.get(k))
    changes = []
    for part in parts:
        changes += [{**d, "part": part} for d in fingerprint_part_diff(b["doc"], a["doc"], part)]
    return {"state_parts_changed": parts, "state_changes": changes[:limit]}


def fingerprint_part_diff(before: dict, after: dict, part: str) -> list:
    if part.startswith("gv."):
        k = part[3:]
        return cmp.diff((before["game"].get("game_variables") or {}).get(k),
                        (after["game"].get("game_variables") or {}).get(k), part)
    if part == "game":
        strip = lambda d: {k: v for k, v in d.items() if k != "game_variables"}  # noqa: E731
        return cmp.diff(strip(before["game"]), strip(after["game"]), "game")
    return cmp.diff(before.get(part), after.get(part), part)


# ── Main ─────────────────────────────────────────────────────────────────────

def run(args) -> int:
    t_start = time.time()
    work = os.path.abspath(args.workdir or os.path.join(os.getcwd(), f"rehearsal-{time.strftime('%Y%m%d-%H%M%S')}"))
    os.makedirs(work, exist_ok=True)
    assert_local(args.pg)
    R = {"started": time.strftime("%Y-%m-%d %H:%M:%S"), "workdir": work, "fatal": None,
         "options": {k: v for k, v in vars(args).items() if k not in ("pg",)}}
    servers = []
    try:
        old_code = export_code(args.old_ref, os.path.join(work, "code-old"), fetch=args.fetch)
        new_code = export_code(args.new_ref, os.path.join(work, "code-new"))
        old_code["client_version"] = castle_client_version(old_code["dir"])
        new_code["client_version"] = castle_client_version(new_code["dir"])
        R["code"] = {"old": old_code, "new": new_code}
        log(f"old code: {old_code['ref']} {old_code['commit'][:10]}; new code: {new_code['ref']} "
            f"{new_code['commit'][:10]}{' (with uncommitted changes)' if new_code.get('dirty') else ''}")

        # 1. Restore
        dump = args.dump
        if args.source_url:
            assert_local(args.source_url)
            if db_name(args.source_url) in (OLD_DB, NEW_DB):
                raise RehearsalError("the source cannot be one of the rehearsal's own databases")
            dump = os.path.join(work, "source.dump")
            log(f"copying {db_name(args.source_url)} with pg_dump")
            dump_db(args.source_url, dump)
        old_url = recreate_db(args.pg, OLD_DB)
        log(f"restoring {os.path.basename(dump)} into {OLD_DB}")
        R["restore"] = {"dump": os.path.abspath(dump), "old": restore_dump(dump, old_url)}

        pristine = _snapshot(old_url, [])
        games = _scope(old_url, args)
        ids = [g["id"] for g in games]
        R["scope"] = {"rule": ("games " + args.games) if args.games else
                      "all non-deleted games" if args.all_games else "non-deleted games with status active",
                      "games": len(games), "seats": sum(len(g["seats"]) for g in games)}
        log(f"scope: {len(games)} games, {R['scope']['seats']} seats")

        # Tokens: minted by the new code's own app.auth, valid on both servers (same secret)
        secret = new_secret()
        users = {}
        for g in games:
            for p in g["players"]:
                if p["email"]:
                    users[p["user_id"]] = {"id": p["user_id"], "email": p["email"], "tv": p["tv"] or 0}
        tokens = run_bridge(new_code["dir"], args.python, old_url, "tokens", {"users": list(users.values())},
                            secret=secret) if users else {}

        # 2. OLD. Some GETs write: the SPA's on-load reads create a game's
        # diplomacy / headlines phase when it has none, heal orphan cards...
        # A first pass lets them; the second pass is the one compared. The new
        # copy is then taken from this database, so both codes read the same
        # state, as production's will be: the old code has run on it and people
        # have opened its games.
        old_srv = _start("old", old_code, old_url, args.ports[0], secret, work, args.python)
        servers.append(old_srv)
        R["old_start"] = old_srv.start_result
        if not old_srv.start_result["ok"]:
            raise RehearsalError("the OLD code does not start on the copy: the dump or the environment is wrong")
        old_after_start = _snapshot(old_url, ids)
        cap.capture(old_srv.base, games, tokens, "old")                       # warm-up pass
        old_reads = cap.capture(old_srv.base, games, tokens, "old", _progress("old"))
        old_srv.stop()
        old_after_reads = _snapshot(old_url, ids)
        write_json(os.path.join(work, "captures", "old.json"), old_reads)

        # 3. NEW, on a copy of the old database as the old code left it
        new_url = copy_db(args.pg, OLD_DB, NEW_DB)
        R["restore"]["new"] = f"CREATE DATABASE {NEW_DB} TEMPLATE {OLD_DB} (after the old code's reads)"
        R["alembic_before"] = _alembic(new_url)
        new_srv = _start("new", new_code, new_url, args.ports[1], secret, work, args.python)
        servers.append(new_srv)
        R["new_start"] = new_srv.start_result
        R["alembic_after"] = _alembic(new_url)
        if not new_srv.start_result["ok"]:
            R["fatal"] = "The NEW code does not start on the copy: its start-up migration failed."
            raise RehearsalError(R["fatal"])
        new_after_start = _snapshot(new_url, ids, digest_cols=old_after_reads["digest_columns"])

        # 5. Derived values, before anything on the new side can write
        R["derived"] = run_bridge(new_code["dir"], args.python, new_url, "derived", {"game_ids": ids}) if ids else {}

        cap.capture(new_srv.base, games, tokens, "new")                       # warm-up pass
        new_reads = cap.capture(new_srv.base, games, tokens, "new", _progress("new"))
        new_after_reads = dbtools.per_game_digests(new_url, new_after_start["schema"], ids)
        write_json(os.path.join(work, "captures", "new.json"), new_reads)

        # 6. First write, before the browser (opening a game in the SPA can write too)
        R["simulation"] = None
        new_after_sim = new_after_reads
        if args.simulate != "none" and games:
            log("simulating the first write on each game (new copy only)")
            R["simulation"] = _simulate(new_srv, games, tokens, new_code, args)
            new_after_sim = dbtools.per_game_digests(new_url, new_after_start["schema"], ids)

        # 7. Browser
        R["browser"] = None
        new_after_browser = new_after_sim
        if not args.no_browser and games:
            fp_b = run_bridge(new_code["dir"], args.python, new_url, "fingerprint", {"game_ids": ids})
            R["browser"] = _browser(new_srv, games, tokens, work, args)
            new_after_browser = dbtools.per_game_digests(new_url, new_after_start["schema"], ids)
            fp_a = run_bridge(new_code["dir"], args.python, new_url, "fingerprint", {"game_ids": ids})
            R["browser_state"] = {str(i): state_changes(fp_b.get(str(i), {}), fp_a.get(str(i), {}))
                                  for i in ids}
        new_srv.stop()

        # 4. Compare and put the report together
        R["schema"] = {
            "old_vs_new": _classify_schema(dbtools.schema_diff(old_after_reads["schema"], new_after_start["schema"])),
            "pristine_vs_old_start": dbtools.schema_diff(pristine["schema"], old_after_start["schema"]),
        }
        R["tables"] = _tables(pristine, old_after_reads, new_after_start)
        R["reads_wrote"] = {"old": dbtools.diff_per_game(old_after_start["per_game"], old_after_reads["per_game"]),
                            "new": dbtools.diff_per_game(new_after_start["per_game"], new_after_reads),
                            "new_browser": dbtools.diff_per_game(new_after_sim, new_after_browser)}
        R["games"] = []
        for g in games:
            gid = str(g["id"])
            c = cmp.compare_game(gid, old_reads["games"].get(gid, {}), new_reads["games"].get(gid, {}), g)
            R["games"].append(rep.game_entry(g, c, R, args.accept_derived))
        R["users"] = _compare_users(old_reads["users"], new_reads["users"])
        R["known_changes"] = {r.id: r.reason for r in cmp.KNOWN_CHANGES}
        R["spa_requests"] = rep.spa_requests(R["browser"]) if R["browser"] else None
    except RehearsalError as e:
        R["fatal"] = R.get("fatal") or str(e)
        log(f"FATAL: {e}")
    finally:
        for s in servers:
            s.stop()
        if not args.keep_dbs:
            for d in (OLD_DB, NEW_DB):
                try:
                    drop_db(args.pg, d)
                except Exception as e:  # noqa: BLE001
                    log(f"could not drop {d}: {e}")
        R["dbs_kept"] = bool(args.keep_dbs)
        R["seconds"] = round(time.time() - t_start, 1)

    R["verdict"], code = rep.verdict(R)
    md = os.path.join(work, "REPORT.md")
    rep.write_markdown(R, md)
    write_json(os.path.join(work, "report.json"), R)
    log(f"verdict: {R['verdict']} (exit {code})")
    log(f"report: {md}")
    return code


def _classify_schema(diffs: list) -> list:
    for d in diffs:
        key = f"{d['object']} {d['name']}"
        if d["kind"] == "added":
            d["class"] = cmp.EXPECTED
            d["reason"] = KNOWN_SCHEMA_ADDS.get(key) or (
                "index/constraint added" if d["object"] in ("index", "constraint") else
                "added, but not announced in KNOWN_SCHEMA_ADDS (adding is safe; check it is intended)")
            d["announced"] = key in KNOWN_SCHEMA_ADDS
        else:
            d["class"] = cmp.REVIEW
            d["reason"] = "the release must only add to the schema"
    return diffs


def _tables(pristine: dict, old: dict, new: dict) -> list:
    out = []
    for t in sorted(set(pristine["counts"]) | set(old["counts"]) | set(new["counts"])):
        row = {"table": t, "pristine": pristine["counts"].get(t), "old": old["counts"].get(t),
               "new": new["counts"].get(t), "preexisting": t in old["counts"]}
        do, dn = old["digests"].get(t), new["digests"].get(t)
        if row["preexisting"] and t in new["counts"]:
            lost = set(old["digest_columns"].get(t, [])) - set(new["schema"]["tables"][t]["columns"])
            row["content"] = ("n/a (columns removed)" if lost else "same" if do == dn else "DIFFERENT")
            row["ok"] = row["old"] == row["new"] and row["content"] != "DIFFERENT"
        else:
            row["content"] = "new table" if t in new["counts"] else "REMOVED"
            row["ok"] = t in new["counts"]
        out.append(row)
    return out


def _compare_users(old: dict, new: dict) -> dict:
    diffs, errors = [], []
    for uid in sorted(set(old) | set(new), key=int):
        for ep in sorted(set(old.get(uid, {})) | set(new.get(uid, {}))):
            ro, rn = old.get(uid, {}).get(ep), new.get(uid, {}).get(ep)
            if rn and (rn.get("status") is None or rn["status"] >= 500):
                errors.append({"user": uid, "endpoint": ep, "status": rn.get("status")})
                continue
            if not ro or not rn:
                continue
            if ro.get("status") != rn.get("status"):
                diffs.append(cmp.classify(ep, {"path": "<status>", "kind": "status", "old": ro["status"],
                                                "new": rn["status"]}, {}) | {"seat": f"user {uid}", "endpoint": ep})
                continue
            for d in cmp.diff(ro.get("body"), rn.get("body")):
                diffs.append(cmp.classify(ep, d, {}) | {"seat": f"user {uid}", "endpoint": ep})
    return {"groups": cmp.summarize(diffs), "errors": errors}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--dump", help="pg_dump file: plain SQL (.sql), custom (-Fc) or directory format")
    src.add_argument("--source-url", help="a LOCAL database to copy instead of a dump file")
    ap.add_argument("--old-ref", default="origin/main", help="code production runs (default origin/main)")
    ap.add_argument("--new-ref", default="WORKTREE",
                    help="code to release: a git ref, or WORKTREE = this checkout as it is (default)")
    ap.add_argument("--fetch", action="store_true", help="git fetch origin before exporting --old-ref")
    ap.add_argument("--pg", default=DEFAULT_PG, help="admin URL of the LOCAL Postgres server "
                                                     "(default $REHEARSAL_PG_URL or castle:castle@localhost)")
    ap.add_argument("--ports", default="8791,8792", help="ports for the old and the new server")
    ap.add_argument("--games", help="only these game ids (comma-separated), whatever their status")
    ap.add_argument("--all-games", action="store_true", help="every non-deleted game, not only active ones")
    ap.add_argument("--no-browser", action="store_true", help="skip the Playwright check")
    ap.add_argument("--browser-concurrency", type=int, default=3)
    ap.add_argument("--simulate", default="all",
                    help="first-write simulation: all (default), none, or game types, e.g. tm or tm,pip")
    ap.add_argument("--accept-derived", action="store_true",
                    help="treat derived-value changes (e.g. TM VP) as expected instead of needing review")
    ap.add_argument("--keep-dbs", action="store_true", help=f"keep {OLD_DB} and {NEW_DB} for inspection")
    ap.add_argument("--workdir", help="where the report, captures and screenshots go "
                                      "(default ./rehearsal-<timestamp>; keep it out of git)")
    ap.add_argument("--python", default=sys.executable, help="Python of a venv with the backend's requirements")
    ap.add_argument("--node", default="node")
    args = ap.parse_args()
    args.ports = [int(p) for p in args.ports.split(",")]
    try:                           # refuse a remote database before doing anything
        assert_local(args.pg)
        if args.source_url:
            assert_local(args.source_url)
        if args.dump and not os.path.exists(args.dump):
            raise RehearsalError(f"no such dump: {args.dump}")
    except RehearsalError as e:
        log(f"FATAL: {e}")
        sys.exit(2)
    sys.exit(run(args))


if __name__ == "__main__":
    main()

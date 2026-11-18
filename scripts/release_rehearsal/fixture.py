#!/usr/bin/env python3
"""Build a realistic stand-in for a production dump, to test the rehearsal.

Runs the OLD code (origin/main by default) on a fresh ``castle_rehearsal_fixture``
database, the way production's database came to be: the parent site's tables
from the models, the CASTLE tables from the app's own start-up DDL
(game_variables is JSONB, as in production). Then, through the old API, it
creates games of every type and plays a little in each: draws, plays, a shown
card, chat, map saves (tm_markers / pip_markers), VP and hand-size changes.

One TM game is left on purpose with stored VP that the map does not give (the
derived-value check must catch it), one with VP exactly as the map gives (it
must not), one whose map was never saved. One game is deleted (out of scope).

    python scripts/release_rehearsal/fixture.py --out /tmp/castle-fixture.dump

Writes a custom-format pg_dump; ``--plain`` also writes a plain SQL one.
"""
import argparse
import copy
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import httpx  # noqa: E402

from common import (DEFAULT_PG, REPO, RehearsalError, Server, connect, dump_db, export_code,  # noqa: E402
                    log, new_secret, recreate_db, run_bridge, drop_db)

FIXTURE_DB = "castle_rehearsal_fixture"
USERS = ([{"name": "admin", "email": "admin@fixture.test", "admin": True},
          {"name": "mod", "email": "mod@fixture.test"}]
         + [{"name": f"p{k}", "email": f"p{k}@fixture.test"} for k in range(1, 8)])
FACTIONS = {
    "vq": ["ottoman", "spain", "england", "france", "hre", "protestant"],
    "tm": ["muslim", "portugal", "spain", "france"],
    "pip": ["seljuk", "byzantium", "hre", "normandy", "papacy"],
    "ie": ["germany", "uk", "france", "austria", "russia", "ottoman"],
}


class Api:
    def __init__(self, base, token):
        self.c = httpx.Client(base_url=base + "/api/castle", headers={"Authorization": f"Bearer {token}"},
                              timeout=60)

    def __call__(self, method, path, **kw):
        r = self.c.request(method, path, **kw)
        if r.status_code >= 300:
            raise RehearsalError(f"{method} {path} -> {r.status_code} {r.text[:300]}")
        return r.json() if r.content else None


def _board(name):
    with open(os.path.join(REPO, "frontend", "castle", "static", "data", name), encoding="utf-8") as f:
        return json.load(f)


def build(args) -> dict:
    work = args.workdir or tempfile.mkdtemp(prefix="castle-fixture-")
    os.makedirs(work, exist_ok=True)
    old = export_code(args.old_ref, os.path.join(work, "old-code"), fetch=args.fetch)
    log(f"old code: {old['ref']} = {old['commit'][:10]} ({old.get('subject', '')})")
    url = recreate_db(args.pg, FIXTURE_DB)
    run_bridge(old["dir"], args.python, url, "fixture_base", {}, readonly=False)

    secret = new_secret()
    srv = Server("old", old["dir"], url, args.port, secret, os.path.join(work, "fixture-server.log"), args.python)
    # Twice: on a fresh database the old start-up creates the CASTLE tables but
    # adds their later columns (game_variables, deleted_at...) only on the next
    # start (its inspector is read before the tables exist). Production had
    # many starts.
    for _ in range(2):
        srv.stop()
        st = srv.start()
        if not st["ok"]:
            raise RehearsalError("old server did not start:\n" + st["log_tail"])
    summary = {"games": []}
    try:
        conn = connect(url)
        with conn.cursor() as cur:
            cur.execute("SELECT data_type FROM information_schema.columns "
                        "WHERE table_name = 'castle_games' AND column_name = 'game_variables'")
            gv_type = cur.fetchone()[0]
            if gv_type != "jsonb":     # production's is JSONB (ALTER ... ADD COLUMN game_variables JSONB)
                cur.execute("ALTER TABLE castle_games ALTER COLUMN game_variables TYPE jsonb "
                            "USING game_variables::jsonb")
        summary["game_variables_type"] = "jsonb"
        users = run_bridge(old["dir"], args.python, url, "fixture_seed", {"users": USERS}, readonly=False)["users"]
        with conn.cursor() as cur:   # one user has logged out everywhere once: tokens must carry tv=1
            cur.execute("UPDATE users SET token_version = 1 WHERE email = 'p7@fixture.test'")
        conn.close()
        tv = {"p7": 1}
        toks = run_bridge(old["dir"], args.python, url, "tokens",
                          {"users": [{"id": u["id"], "email": u["email"], "tv": tv.get(n, 0)}
                                     for n, u in users.items()]}, secret=secret)
        api = {n: Api(srv.base, toks[str(u["id"])]) for n, u in users.items()}
        uid = {n: u["id"] for n, u in users.items()}
        summary["games"] = _play(api, uid, old["dir"], args.python)
        if not args.no_browser:
            summary["opened_in_old_spa"] = _open_in_old_spa(srv, api, toks, summary["games"], work, args.node)
        _reapply_vp(api, summary["games"], args.python)
    finally:
        srv.stop()

    dump_db(url, args.out)
    log(f"fixture dump: {args.out}")
    if args.plain:
        import subprocess
        from common import pg_env
        plain = os.path.splitext(args.out)[0] + ".sql"
        subprocess.run(["pg_dump", "-Fp", "--no-owner", "--no-acl", "-f", plain, FIXTURE_DB],
                       env=pg_env(url), check=True)
        log(f"plain SQL dump: {plain}")
    if not args.keep_db:
        drop_db(args.pg, FIXTURE_DB)
    summary.update({"dump": args.out, "old_commit": old["commit"]})
    return summary


def _open_in_old_spa(srv, api, toks, games, work, node):
    """Every seat opens its games once in the OLD SPA, as players did in
    production: the page saves what it saves on load (hand sizes, a
    consolidated map...), so the dump holds maps as the SPA leaves them."""
    import subprocess
    jobs = []
    for g in games:
        if isinstance(g["did"], str) and g["did"].startswith("deleted"):
            continue
        full = api["admin"]("GET", f"/games/{g['id']}")
        for p in full["players"]:
            if p.get("faction"):
                jobs.append({"game_id": g["id"], "seat": p["faction"], "faction": p["faction"],
                             "token": toks[str(p["user_id"])]})
    jp, rp = os.path.join(work, "fixture-browser-jobs.json"), os.path.join(work, "fixture-browser.json")
    with open(jp, "w") as f:
        json.dump({"base": srv.base, "concurrency": 1, "jobs": jobs}, f)
    r = subprocess.run([node, os.path.join(HERE, "browser_check.js"), jp, rp], capture_output=True, text=True,
                       timeout=60 * max(10, len(jobs)))
    os.remove(jp)
    if r.returncode != 0:
        raise RehearsalError(f"opening the games in the old SPA failed: {r.stderr[-1500:]}")
    with open(rp) as f:
        res = json.load(f)
    return {"pages": len(res), "ok": sum(1 for x in res if x["ok"]),
            "saves": sorted({w for x in res for w in x["writes"]})}


def _reapply_vp(api, games, python):
    """Opening a game in the old SPA saves the VP it works out itself. Put
    back the fixture's deliberate values afterwards (a stale tab saving its own
    VP is exactly how production's drifted), keeping what the old SPA had set."""
    for g in games:
        want = g.get("reapply_vp")
        if not want:
            continue
        full = api["mod"]("GET", f"/games/{g['id']}")
        g["vp_old_spa"] = {p["faction"]: p["current_vp"] for p in full["players"] if p["faction"] != "moderator"}
        if want == "tm_totals":        # exactly what the new server will work out
            want = run_bridge(REPO, python, "postgresql://unused@localhost/castle_rehearsal_none", "tm_totals",
                              {"game_variables": full["game_variables"], "turn": full["current_turn"]})
        api["mod"]("PATCH", f"/games/{g['id']}/variables", params={"faction": "moderator"},
                   json={"vp": want, "vp_absolute": True})
        g["stored_vp"] = want


def _new_game(api, uid, code, name, seats=None):
    seats = seats or [f"p{i + 1}" for i in range(len(FACTIONS[code]))]
    players = [{"faction": f, "user_id": uid[s]} for f, s in zip(FACTIONS[code], seats)]
    players.append({"faction": "moderator", "user_id": uid["mod"]})
    return api["admin"]("POST", "/games", json={"game_type_code": code, "name": name, "players": players})


def _seat(code, faction, seats=None):
    seats = seats or [f"p{i + 1}" for i in range(len(FACTIONS[code]))]
    return dict(zip(FACTIONS[code], seats))[faction]


def _draw_and_play(api, gid, user, faction, draws=2, play=True, play_type="ops"):
    done = {"drawn": 0, "played": None}
    for _ in range(draws):
        try:
            api[user]("POST", f"/games/{gid}/draw", params={"faction": faction}, json={"deck_type": "main"})
            done["drawn"] += 1
        except RehearsalError as e:
            done.setdefault("errors", []).append(str(e)[:160])
            break
    if play:
        hand = api[user]("GET", f"/games/{gid}/hand", params={"faction": faction})
        regular = [c for c in hand if not (c.get("card") or {}).get("is_home_card")]
        if regular:
            try:
                api[user]("POST", f"/games/{gid}/cards/{regular[0]['id']}/play", params={"faction": faction},
                          json={"play_type": play_type, "notes": "fixture"})
                done["played"] = regular[0]["card"]["card_natural_id"]
            except RehearsalError as e:
                done.setdefault("errors", []).append(str(e)[:160])
    return done


def _play(api, uid, old_dir, python):
    out = []

    # ── VQ: a game in progress, and a deleted one ──
    g = _new_game(api, uid, "vq", "Fixture VQ — round 2")
    gid = g["id"]
    acts = {"ottoman": _draw_and_play(api, gid, "p1", "ottoman"),
            "france": _draw_and_play(api, gid, "p4", "france", draws=1, play_type="event")}
    hand = api["p2"]("GET", f"/games/{gid}/hand", params={"faction": "spain"})
    if hand:
        api["p2"]("POST", f"/games/{gid}/cards/{hand[0]['id']}/show", params={"faction": "spain"},
                  json={"to_faction": "england", "notes": "fixture: shown card"})
        acts["shown"] = hand[0]["card"]["card_natural_id"]
    api["p4"]("POST", f"/games/{gid}/message", json={"message": "Fixture: France proposes peace", "faction": "france"})
    api["mod"]("PATCH", f"/games/{gid}/variables", params={"faction": "moderator"},
               json={"vp": {"ottoman": 12, "spain": 9, "england": 7}, "vp_absolute": True,
                     "hand_sizes": {"ottoman": 5}})
    out.append({"id": gid, "type": "vq", "did": acts})

    g = _new_game(api, uid, "vq", "Fixture VQ — abandoned")
    api["admin"]("DELETE", f"/games/{g['id']}")
    out.append({"id": g["id"], "type": "vq", "did": "deleted (out of scope)"})

    # ── TM: stored VP the map does not give; VP in step with the map; map never saved ──
    tmb = _board("tm-board.json")
    markers = copy.deepcopy(tmb["initialMarkers"])
    for m in markers:
        if m.get("kind") == "control" and m.get("space") == "malaga":
            m["power"] = "castile"                       # Spain took Malaga from the Nasrids
    markers.append({"kind": "status", "space": "lyon", "type": "unrest"})   # Lyon in unrest
    g = _new_game(api, uid, "tm", "Fixture TM — VP drift")
    gid = g["id"]
    api["mod"]("PATCH", f"/games/{gid}/variables", params={"faction": "moderator"},
               json={"game_variables": {"tm_markers": markers}})
    # The browsers of the time saved the VP themselves: these are deliberately not what the map gives.
    api["mod"]("PATCH", f"/games/{gid}/variables", params={"faction": "moderator"},
               json={"vp": {"muslim": 9, "portugal": 8, "spain": 11, "france": 12}, "vp_absolute": True})
    acts = {"muslim": _draw_and_play(api, gid, "p1", "muslim")}
    out.append({"id": gid, "type": "tm", "did": acts,
                "reapply_vp": {"muslim": 9, "portugal": 8, "spain": 11, "france": 12}})

    g = _new_game(api, uid, "tm", "Fixture TM — VP in step")
    gid = g["id"]
    gv = {"tm_markers": copy.deepcopy(tmb["initialMarkers"])}
    api["mod"]("PATCH", f"/games/{gid}/variables", params={"faction": "moderator"}, json={"game_variables": gv})
    full = api["mod"]("GET", f"/games/{gid}")
    want = run_bridge(REPO, python, "postgresql://unused@localhost/castle_rehearsal_none", "tm_totals",
                      {"game_variables": full["game_variables"], "turn": full["current_turn"]})
    api["mod"]("PATCH", f"/games/{gid}/variables", params={"faction": "moderator"},
               json={"vp": want, "vp_absolute": True})
    acts = {"portugal": _draw_and_play(api, gid, "p2", "portugal", draws=1, play=False)}
    out.append({"id": gid, "type": "tm", "did": acts, "reapply_vp": "tm_totals"})

    g = _new_game(api, uid, "tm", "Fixture TM — map never saved")
    api["p3"]("POST", f"/games/{g['id']}/message", json={"message": "Fixture: ready", "faction": "spain"})
    out.append({"id": g["id"], "type": "tm", "did": "created only; VP 0, map never saved"})

    # ── IE: p2..p7 (p7's tokens carry tv=1) ──
    seats = ["p2", "p3", "p4", "p5", "p6", "p7"]
    g = _new_game(api, uid, "ie", "Fixture IE — 1890", seats=seats)
    gid = g["id"]
    acts = {"germany": _draw_and_play(api, gid, "p2", "germany"),
            "ottoman": _draw_and_play(api, gid, "p7", "ottoman", draws=1, play=False)}
    try:
        api["p2"]("POST", f"/games/{gid}/ie/ng/draw", params={"faction": "germany"})
        acts["ng_draw"] = "germany"
    except RehearsalError as e:
        acts["ng_draw_error"] = str(e)[:160]
    api["mod"]("PATCH", f"/games/{gid}/variables", params={"faction": "moderator"},
               json={"vp": {"germany": 4, "uk": 6}, "vp_absolute": True, "hand_sizes": {"russia": 4}})
    out.append({"id": gid, "type": "ie", "did": acts})

    # ── PIP: a moved map and VP; a second one with minors ──
    pipb = _board("pip-board.json")
    pm = copy.deepcopy(pipb["initialMarkers"])
    for m in pm:
        if m.get("kind") == "control" and m.get("city") == "nicaea":
            m["power"] = "seljuk"                       # the Seljuks took Nicaea
            break
    g = _new_game(api, uid, "pip", "Fixture PIP — Manzikert")
    gid = g["id"]
    api["p1"]("PATCH", f"/games/{gid}/variables", params={"faction": "seljuk"},
              json={"game_variables": {"pip_markers": pm}})
    api["mod"]("PATCH", f"/games/{gid}/variables", params={"faction": "moderator"},
               json={"vp": {"seljuk": 7, "byzantium": 12}, "vp_absolute": True})
    api["p2"]("POST", f"/games/{gid}/message", json={"message": "Fixture: Nicaea lost", "faction": "byzantium"})
    out.append({"id": gid, "type": "pip", "did": "map save (Nicaea to the Seljuks), VP",
                "reapply_vp": {"seljuk": 7, "byzantium": 12}})

    g = _new_game(api, uid, "pip", "Fixture PIP — minors")
    gid = g["id"]
    api["p3"]("PATCH", f"/games/{gid}/variables", params={"faction": "hre"},
              json={"game_variables": {"pip_markers": copy.deepcopy(pipb["initialMarkers"]),
                                       "pip_minors": {"hungary": {"infl": {"hre": 2}, "control": None}}}})
    out.append({"id": gid, "type": "pip", "did": "map save, minors"})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True, help="where to write the dump (custom format)")
    ap.add_argument("--plain", action="store_true", help="also write a plain SQL dump next to it (.sql)")
    ap.add_argument("--old-ref", default="origin/main")
    ap.add_argument("--fetch", action="store_true", help="git fetch origin first")
    ap.add_argument("--pg", default=DEFAULT_PG, help="admin URL of the LOCAL Postgres server")
    ap.add_argument("--port", type=int, default=8798)
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--workdir", default=None)
    ap.add_argument("--keep-db", action="store_true", help=f"keep {FIXTURE_DB} afterwards")
    ap.add_argument("--no-browser", action="store_true", help="do not open the games in the old SPA")
    ap.add_argument("--node", default="node")
    args = ap.parse_args()
    summary = build(args)
    print(json.dumps(summary, indent=1, default=str))


if __name__ == "__main__":
    main()

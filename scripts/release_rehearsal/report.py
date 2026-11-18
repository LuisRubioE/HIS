"""The rehearsal's report: per-game results, the verdict, and REPORT.md."""
import json
from collections import Counter
from typing import List, Tuple

import compare as cmp

# What a first write after the release may change in a game's state, and why.
# Parts are those of castle/fingerprint.py (players, cards, gv.<key>, rng...).
SIM_EXPECTED_PARTS = {
    "players": "current_vp set to the server's value (only where the derived-value check predicted it)",
}
# Journal entries a first write may add, and why.
SIM_EXPECTED_LOG = {
    "tm_vp_from_map": "TM: the server sets the VP from the map and journals the change (castle/tm_vp.py)",
    "pip_vp_from_map": "PIP: the server sets the VP from the board and journals the change (castle/pip_vp.py)",
}


def _short(x, n=90) -> str:
    s = json.dumps(x, ensure_ascii=False, default=str) if not isinstance(x, str) else x
    return s if len(s) <= n else s[:n - 1] + "…"


def game_entry(g: dict, c: dict, R: dict, accept_derived: bool) -> dict:
    gid = str(g["id"])
    groups = cmp.summarize(c["diffs"])
    errors: List[str] = [f"{e['seat']} {e['endpoint']}: HTTP {e['status']} {e['detail'][:200]}" for e in c["errors"]]
    review: List[str] = []
    for gr in groups:
        if gr["class"] == cmp.REVIEW:
            review.append(f"{gr['endpoint']} {gr['path']} ({gr['kind']}, {gr['count']}x)")

    derived = (R.get("derived") or {}).get(gid, {})
    derived_changes = []
    for name, res in derived.items():
        if not res.get("ok"):
            if not res.get("unavailable"):
                errors.append(f"derived check {name}: {res.get('error')}")
            continue
        for v in res["values"]:
            if v["changes"]:
                derived_changes.append({"check": name, **v})
    will_apply = g["status"] == "active"
    if derived_changes and not accept_derived:
        review.append("derived values will change on the first write: "
                      + ", ".join(f"{d['faction']} {d['stored']}→{d['derived']}" for d in derived_changes))

    wrote = (R.get("reads_wrote") or {})
    if gid in wrote.get("new", {}):
        review.append("reading the game with the NEW code changed it in the database: "
                      + ", ".join(wrote["new"][gid]))
    browser = [b for b in (R.get("browser") or []) if str(b["game_id"]) == gid]
    notes: List[str] = []
    saves = {}
    for b in browser:
        if not b["ok"]:
            errors.append(f"browser as {b['seat']}: " + "; ".join(
                (b["page_errors"] + b["api_errors"])[:3] or [f"page did not load (title {b.get('title')!r})"]))
        for wr in b.get("writes", []):
            what = wr[wr.find("[") + 1:wr.rfind("]")] if "[" in wr else wr
            saves.setdefault(what, []).append(b["seat"])
    bstate = (R.get("browser_state") or {}).get(gid) or {}
    if saves or gid in wrote.get("new_browser", {}):
        what = "; ".join(f"{k} (as {', '.join(sorted(set(v)))})" for k, v in saves.items()) or "nothing"
        changed = ", ".join(f"{d['path']} {_short(d['old'], 30)}→{_short(d['new'], 30)}"
                            for d in bstate.get("state_changes", [])[:8])
        if bstate.get("state_parts_changed"):
            review.append(f"opening the game in the SPA (new code) saves {what}; the game's state changed: "
                          + (changed or ", ".join(bstate["state_parts_changed"])))
        else:
            touched = ", ".join(wrote.get("new_browser", {}).get(gid, []))
            notes.append(f"opening the game in the SPA (new code) saves {what}; the game's state did not change"
                         + (f" (rows touched, bookkeeping only: {touched})" if touched else " (no row changed)"))

    sim = ((R.get("simulation") or {}).get("games") or {}).get(gid)
    if sim:
        sim["checks"] = _check_simulation(sim, derived_changes, (R["simulation"].get("derived_after") or {}).get(gid))
        if sim["status"] >= 500:
            errors.append(f"first write: HTTP {sim['status']} {sim.get('detail')}")
        review += [f"first write: {m}" for m in sim["checks"]["review"]]

    result = "errors" if errors else "changes" if review else "OK"
    return {"id": g["id"], "name": g["name"], "type": g["game_type_code"], "turn": g["current_turn"],
            "status": g["status"], "players": [f"{p['faction']}: {p['name'].strip() or p['user_id']}"
                                               for p in g["players"] if p["faction"]],
            "seats": [s["key"] for s in g["seats"]], "groups": groups, "errors": errors, "review": review,
            "notes": notes,
            "derived": derived, "derived_changes": derived_changes, "derived_applies": will_apply,
            "browser": browser, "simulation": sim, "result": result}


def _check_simulation(sim: dict, predicted: list, derived_after: dict) -> dict:
    review, expected = [], []
    if 400 <= sim["status"] < 500:
        review.append(f"the save was refused: HTTP {sim['status']} {sim.get('detail')}")
    want = {d["faction"]: d["derived"] for d in predicted if d["field"] == "current_vp"}
    for f, v in want.items():
        got = sim.get("vp_after", {}).get(f)
        if got != v:
            review.append(f"{f} VP after the write is {got}, the derived check predicted {v}")
    for name, res in (derived_after or {}).items():
        for v in (res.get("values") or []):
            if v.get("changes"):
                review.append(f"{name}: {v['faction']} still differs after the write ({v['stored']}→{v['derived']})")
    for part in sim.get("state_parts_changed", []):
        if part == "players" and want:
            expected.append(f"players: {SIM_EXPECTED_PARTS['players']}")
        elif part in SIM_EXPECTED_PARTS and part != "players":
            expected.append(f"{part}: {SIM_EXPECTED_PARTS[part]}")
        else:
            review.append(f"state part '{part}' changed")
    for e in sim.get("new_log", []):
        t = e.get("action_type")
        if t in SIM_EXPECTED_LOG:
            expected.append(f"journal {t}: {SIM_EXPECTED_LOG[t]}")
        else:
            review.append(f"journal entry '{t}' added: {_short(e.get('action_data'), 120)}")
    return {"review": review, "expected": expected}


def spa_requests(browser: list) -> dict:
    """Which API paths the SPA requested while loading games (generalised)."""
    import re
    c = Counter()
    for b in browser:
        for r in b.get("requests", []):
            path = r.split(" -> ")[0]
            path = re.sub(r"/games/\d+", "/games/{id}", path)
            path = re.sub(r"/cards/\d+", "/cards/{id}", path)
            path = re.sub(r"faction=[\w]+", "faction={f}", path)
            c[path] += 1
    return dict(sorted(c.items()))


def verdict(R: dict) -> Tuple[str, int]:
    if R.get("fatal"):
        return f"FAILED — {R['fatal']}", 2
    errs = [g for g in R.get("games", []) if g["result"] == "errors"]
    if R.get("users", {}).get("errors"):
        errs.append("users")
    if errs:
        return f"ERRORS in {len(errs)} game(s)/views — the new code fails on this data", 2
    reasons = []
    n = sum(1 for g in R.get("games", []) if g["result"] == "changes")
    if n:
        reasons.append(f"{n} game(s) with changes to review")
    if any(d["class"] == cmp.REVIEW for d in R.get("schema", {}).get("old_vs_new", [])):
        reasons.append("schema changes other than additions")
    if any(not t["ok"] for t in R.get("tables", [])):
        reasons.append("tables whose rows differ")
    if any(g["class"] == cmp.REVIEW for g in R.get("users", {}).get("groups", [])):
        reasons.append("differences in the users' game lists")
    if reasons:
        return "NEEDS REVIEW — " + "; ".join(reasons), 1
    return "OK — nothing changes but what is listed as expected", 0


# ── Markdown ─────────────────────────────────────────────────────────────────

def _cell(x) -> str:
    return str(x).replace("|", "\\|").replace("\n", " ")


def write_markdown(R: dict, path: str) -> None:
    L: List[str] = []
    w = L.append
    w("# CASTLE release rehearsal\n")
    w(f"**Verdict: {R['verdict']}**\n")
    code = R.get("code", {})
    if code:
        o, n = code["old"], code["new"]
        w(f"- Old code (production): `{o['ref']}` {o['commit'][:10]} — {o.get('subject', '')} "
          f"(castle-app.js v{o.get('client_version')})")
        dirty = " **+ uncommitted changes**" if n.get("dirty") else ""
        w(f"- New code (release): `{n['ref']}` {n['commit'][:10]}{dirty} (castle-app.js v{n.get('client_version')})")
    if R.get("restore"):
        w(f"- Data: `{R['restore']['dump']}` ({R['restore']['old']['format']} dump, restored in "
          f"{R['restore']['old']['seconds']}s; {len(R['restore']['old']['ignored_errors'])} harmless restore "
          f"messages ignored)")
    if R.get("scope"):
        w(f"- Scope: {R['scope']['rule']} — {R['scope']['games']} games, {R['scope']['seats']} seats")
    w(f"- Run: {R['started']}, {R['seconds']}s; work dir `{R['workdir']}`; scratch databases "
      f"{'kept' if R.get('dbs_kept') else 'dropped'}\n")
    if R.get("fatal"):
        w(f"## Fatal\n\n{R['fatal']}\n")
        for side in ("old_start", "new_start"):
            if R.get(side) and not R[side].get("ok"):
                w(f"### {side} log\n\n```\n{R[side].get('log_tail', '')[-4000:]}\n```\n")

    games = R.get("games", [])
    if games:
        w("## Summary\n")
        w("| Game | Type | Turn | Players | Result | Differences (review / expected) | Derived values on first write |")
        w("|---|---|---|---|---|---|---|")
        for g in games:
            nrev = sum(gr["count"] for gr in g["groups"] if gr["class"] == cmp.REVIEW)
            nexp = sum(gr["count"] for gr in g["groups"] if gr["class"] == cmp.EXPECTED)
            dv = ", ".join(f"{d['faction']} {d['stored']}→{d['derived']} ({d['delta']:+})"
                           if isinstance(d.get("delta"), (int, float)) else f"{d['faction']} {d['stored']}→{d['derived']}"
                           for d in g["derived_changes"]) or (
                "—" if any(r.get("ok") for r in g["derived"].values()) else "n/a")
            res = {"OK": "OK", "changes": "**changes**", "errors": "**ERRORS**"}[g["result"]]
            w(f"| {g['id']} {_cell(g['name'])} | {g['type']} | {g['turn']} | {len(g['players'])} | {res} | "
              f"{nrev} / {nexp} | {dv} |")
        w("")

    # Start-up and migrations
    if R.get("new_start") or R.get("old_start"):
        w("## Start-up and migrations\n")
        for side in ("old_start", "new_start"):
            s = R.get(side)
            if s:
                w(f"- {side.replace('_start', '').upper()} code: {'started' if s['ok'] else '**did not start**'} "
                  f"in {s['seconds']}s")
        if "alembic_after" in R:
            w(f"- Alembic revision before: {R.get('alembic_before') or 'none (no alembic_version table)'}; "
              f"after: {R.get('alembic_after') or 'none'}")
        warn = [ln for ln in (R.get("new_start") or {}).get("log_tail", "").splitlines()
                if any(k in ln for k in ("WARNING", "ERROR", "Traceback"))]
        if warn:
            w("- Warnings in the new code's start-up log:\n\n```\n" + "\n".join(warn[-20:]) + "\n```")
        w("")

    sch = (R.get("schema") or {}).get("old_vs_new")
    if sch is not None:
        w("## Schema: old code's database vs new code's\n")
        if not sch:
            w("No differences.\n")
        else:
            w("| | Change | Object | Detail | Why |")
            w("|---|---|---|---|---|")
            for d in sch:
                mark = "⚠ review" if d["class"] == cmp.REVIEW else ("ok" if d.get("announced") or d["object"] in (
                    "index", "constraint") else "ok, unannounced")
                w(f"| {mark} | {d['kind']} | {d['object']} `{d['name']}` | "
                  f"{_cell(_short(d['new'] if d['kind'] == 'added' else (d['old'], d['new']), 80))} | {_cell(d['reason'])} |")
            w("")
        pre = (R.get("schema") or {}).get("pristine_vs_old_start")
        if pre:
            w(f"(The OLD code's own start-up changed the restored schema in {len(pre)} place(s): "
              + ", ".join(f"{d['kind']} {d['object']} {d['name']}" for d in pre[:10])
              + ". Production has already run it, so this is not a release change.)\n")

    if R.get("tables"):
        w("## Tables: rows and content\n")
        bad = [t for t in R["tables"] if not t["ok"]]
        w(f"{len(R['tables'])} tables; {sum(1 for t in R['tables'] if t['preexisting'])} existed before the release. "
          f"Row counts and an order-independent hash of every column the old schema has, after each code's "
          f"start-up (before any read).{' **' + str(len(bad)) + ' table(s) differ.**' if bad else ' All pre-existing tables identical.'}\n")
        w("| Table | Restored | Old code (after start + reads) | New code (after start) | Content | |")
        w("|---|---|---|---|---|---|")
        for t in R["tables"]:
            w(f"| {t['table']} | {t['pristine']} | {t['old']} | {t['new']} | {t['content']} | "
              f"{'' if t['ok'] else '⚠ review'} |")
        w("")

    rw = R.get("reads_wrote") or {}
    if rw:
        w("## Did reading change anything?\n")
        for side, label in (("old", "OLD code, HTTP reads"), ("new", "NEW code, HTTP reads"),
                            ("new_browser", "NEW code, browser")):
            v = rw.get(side) or {}
            w(f"- {label}: " + ("nothing changed" if not v else
                                "; ".join(f"game {gid}: {', '.join(ts)}" for gid, ts in v.items())))
        w("")

    if games:
        dgs = [g for g in games if g["derived_changes"]]
        w("## Derived values: what the first write after the release changes\n")
        w("The server now works these values out from the board; the first write to the game "
          "(any action) replaces the stored value.\n")
        if not dgs:
            w("No game's stored values differ from what the new code derives.\n")
        else:
            w("| Game | Check | Faction | Stored | New code | Change |")
            w("|---|---|---|---|---|---|")
            for g in dgs:
                for d in g["derived_changes"]:
                    w(f"| {g['id']} {_cell(g['name'])} | {d['check']} | {d['faction']} | {d['stored']} | "
                      f"{d['derived']} | {d['delta']:+} |" if isinstance(d.get("delta"), (int, float)) else
                      f"| {g['id']} | {d['check']} | {d['faction']} | {d['stored']} | {d['derived']} | |")
            w("")

    sim = R.get("simulation")
    if sim and sim.get("games"):
        w("## First-write simulation (new copy only)\n")
        w("One empty variables save per active game, as its moderator (else its first seat): the first "
          "action after the release.\n")
        w("| Game | As | HTTP | State parts changed | Journal added | Review |")
        w("|---|---|---|---|---|---|")
        for g in games:
            s = g.get("simulation")
            if not s:
                continue
            w(f"| {g['id']} | {s['seat']} | {s['status']} | {', '.join(s.get('state_parts_changed', [])) or '—'} | "
              f"{', '.join(e['action_type'] for e in s.get('new_log', [])) or '—'} | "
              f"{_cell('; '.join(s['checks']['review'])) or 'none'} |")
        w("")

    if R.get("browser") is not None:
        b = R["browser"]
        ok = sum(1 for x in b if x["ok"])
        w("## Browser check (new code)\n")
        w(f"{ok}/{len(b)} pages loaded without errors. Screenshots: `{R['workdir']}/screenshots/`.\n")
        bad = [x for x in b if not x["ok"] or x["console_errors"]]
        if bad:
            w("| Game | Seat | Loaded | Page errors | API errors | Console errors |")
            w("|---|---|---|---|---|---|")
            for x in bad:
                w(f"| {x['game_id']} | {x['seat']} | {x.get('loaded')} | {_cell(_short(x['page_errors'], 160))} | "
                  f"{_cell(_short(x['api_errors'], 120))} | {_cell(_short(x['console_errors'], 160))} |")
            w("")

    if R.get("users", {}).get("groups") or R.get("users", {}).get("errors"):
        w("## Users' views (/me, My Games)\n")
        _groups(w, R["users"]["groups"])
        for e in R["users"]["errors"]:
            w(f"- **error** user {e['user']} {e['endpoint']}: HTTP {e['status']}")
        w("")

    if games:
        w("## Per game\n")
        for g in games:
            w(f"### Game {g['id']} — {g['name']} ({g['type']}, turn {g['turn']}): {g['result']}\n")
            w("Players: " + "; ".join(g["players"]) + "\n")
            for e in g["errors"]:
                w(f"- **ERROR** {e}")
            for r in g["review"]:
                w(f"- review: {r}")
            for r in g.get("notes", []):
                w(f"- note: {r}")
            if g["errors"] or g["review"] or g.get("notes"):
                w("")
            if g["groups"]:
                _groups(w, g["groups"])
            else:
                w("Old and new code answer the same, for every seat and endpoint.\n")
            s = g.get("simulation")
            if s and (s["checks"]["expected"] or s.get("state_changes")):
                w("First write: " + "; ".join(s["checks"]["expected"] or ["no expected changes"]))
                for d in s.get("state_changes", [])[:8]:
                    w(f"  - `{d['path']}` {d['kind']}: {_cell(_short(d['old'], 60))} → {_cell(_short(d['new'], 60))}")
                w("")

    if R.get("known_changes"):
        w("## Differences classified as expected, and why\n")
        for k, v in R["known_changes"].items():
            w(f"- `{k}`: {v}")
        w("")
    if R.get("spa_requests"):
        w("## API requests the SPA made while loading the games (new code)\n")
        w("For checking that the HTTP comparison covers what the page reads "
          "(capture.ENDPOINTS).\n")
        for p, n in R["spa_requests"].items():
            w(f"- `{p}` ×{n}")
        w("")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


def _groups(w, groups: list) -> None:
    w("| Class | Endpoint | Path | Kind | Count | Seats | Example (old → new) | Rule |")
    w("|---|---|---|---|---|---|---|---|")
    for gr in groups:
        ex = gr["examples"][0] if gr["examples"] else {}
        w(f"| {'⚠ review' if gr['class'] == cmp.REVIEW else gr['class']} | {gr['endpoint']} | `{gr['path']}` | "
          f"{gr['kind']} | {gr['count']} | {_cell(', '.join(gr['seats'][:6]))}{'…' if len(gr['seats']) > 6 else ''} | "
          f"{_cell(_short(ex.get('old'), 50))} → {_cell(_short(ex.get('new'), 50))} | {gr['rule'] or ''} |")
    w("")

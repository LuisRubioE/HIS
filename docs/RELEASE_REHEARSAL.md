# Release rehearsal (CASTLE)

Before `develop` is merged into `main`, run the new code on a **copy** of the
production database and check, game by game and seat by seat, that nothing
breaks and exactly what changes. The tool is `scripts/release_rehearsal/`; it
never connects to production and only writes to local databases named
`castle_rehearsal*`.

```bash
python scripts/release_rehearsal/rehearse.py --dump ~/castle-prod.dump
```

Exit code: **0** nothing changes except what is listed as expected, **1** something
needs review, **2** errors (the new code fails on this data, or the rehearsal
could not run). The report is `REPORT.md` (and `report.json`) in the work
directory, with the screenshots and the raw captures next to it.

## What it checks

1. **Restore.** The dump goes into `castle_rehearsal_old` (plain SQL, `-Fc` or
   directory format).
2. **Old code** (`origin/main`, exported with `git archive`, nothing to clean
   up) starts on it, then reads every active, non-deleted game as each of its
   seats (each player and the moderator), through the HTTP API, with a token
   minted for that seat's user: the game, journal, hand, deck state, active
   events, shown-to-me, sync token, diplomacy, TM headlines and colonies, PIP
   edicts, IE National Goals hand, VQ loot, discard / removed / Home Card
   discard (list: `capture.ENDPOINTS`, taken from what `castle-app.js` loads
   when a game is opened). Plus `/me` and *My Games* for each user. A warm-up
   pass goes first: some GETs write (the SPA's first read of a turn creates its
   diplomacy or headlines phase), and only the second pass is compared.
3. **New code** (this checkout) starts on `castle_rehearsal_new`, a copy of the
   old database as the old code left it. Its start-up runs `_migrate_schema()`
   and Alembic exactly as production's will. Recorded: whether it started, the
   Alembic revision before and after, warnings in its start-up log, the
   **schema diff** old vs new (only additions are allowed; every addition is
   matched against `KNOWN_SCHEMA_ADDS` in `rehearse.py`), and per table the
   **row count and an order-independent hash of every pre-existing column**,
   before and after (they must be equal). Then the same reads.
4. **Comparison** per game, seat and endpoint. Every difference is
   `expected` only if a rule in `compare.KNOWN_CHANGES` matches it (each rule
   carries its reason and the commit); everything else is **review**. A 5xx
   on the new side, or a new-only endpoint (`/shown-cards`, `/tm/spring`...)
   failing, is an **error**.
5. **Derived values** (`derived_checks.py`). For each game, what the server
   now works out from the board and the stored value: TM VP (`tm_vp.totals`),
   PIP VP (`pip_vp.totals`, only for games whose map was saved) and, when
   `castle/hand_sizes.py` exists, TM and IE hand sizes. The first write to the
   game after the release replaces the stored value: the report lists every
   game and faction that will change, and by how much. A check whose module is
   missing in the code being released is skipped. Adding one is one decorated
   function.
6. **First write** (new copy only). One empty variables save per active game,
   as its moderator (else its first seat): the state before and after
   (`castle/fingerprint.py`) shows what the first action after the release
   does. It must change only what step 5 predicted (and journal it).
7. **Browser.** Each game is opened as each seat in Chromium (Playwright)
   against the new code. A page fails on an uncaught error, a 5xx from the API,
   or the game screen showing "Error". Screenshots of every page. The page's
   own saves on load (hand sizes, a consolidated PIP map...) are recorded, with
   what they changed in the game's state.
8. **Did reading change anything?** Per-game digests of every table with a
   `game_id` before and after each step: a GET that writes, or a page that
   writes on load, is reported.

The servers run with a clean environment: no SMTP, Resend or VAPID keys, so a
copy of production cannot e-mail or push to real users.

## Getting a production dump safely

Only the owner does this, on their own machine, while production stays as it is.

1. In Railway → the Postgres service → *Connect*, copy the **public** connection
   URL (`postgresql://postgres:…@….proxy.rlwy.net:PORT/railway`).
2. Dump it read-only, as plain SQL (it restores on any newer or older local
   Postgres; a `-Fc` file from a newer `pg_dump` cannot be read by an older
   `pg_restore`):

   ```bash
   pg_dump --no-owner --no-acl -Fp -f ~/castle-prod.sql "postgresql://postgres:…@….proxy.rlwy.net:PORT/railway"
   ```

   `pg_dump` only reads; it does not lock out the players. The client's major
   version must be at least the server's (`pg_dump --version`; Railway shows
   the server's).
3. **Never commit a dump** (`.gitignore` covers `*.dump`, `*.sql.gz` and
   `rehearsal-*/`, but keep it outside the repository anyway). It holds every
   user's e-mail and password hash.
4. Run the rehearsal, read the report, then **delete the dump and the work
   directory** (`rm ~/castle-prod.sql; rm -r rehearsal-…`). With `--keep-dbs`
   also drop the two scratch databases (`dropdb castle_rehearsal_old`,
   `dropdb castle_rehearsal_new`); by default they are dropped at the end.

The weekly encrypted backup (docs/BACKUPS.md) is a JSON export, not a
`pg_dump`: it cannot be used here.

## How to run

Needs: Python with `backend/requirements.txt` (plus `httpx`), a local
Postgres 14+ with a role that can create databases, `git`, and for the browser
check Node with Playwright and Chromium.

```bash
python scripts/release_rehearsal/rehearse.py --dump ~/castle-prod.sql \
    --pg postgresql://castle:castle@localhost:5432/postgres   # admin URL of the LOCAL server
```

Options worth knowing:

| Option | |
|---|---|
| `--old-ref origin/main` / `--fetch` | the production code (default `origin/main`; `--fetch` updates it first) |
| `--new-ref WORKTREE` | the code to release: this checkout (default) or any ref, e.g. `origin/develop` |
| `--all-games` / `--games 12,35` | every non-deleted game / only these (default: active ones) |
| `--no-browser` | skip the Playwright check (much faster) |
| `--simulate tm,pip` / `none` | first-write simulation only for these types / not at all (default all) |
| `--accept-derived` | derived-value changes count as expected, not review |
| `--keep-dbs` | keep the scratch databases to look into them |
| `--source-url` | copy a LOCAL database instead of a dump file (remote hosts are refused) |
| `--ports 8791,8792` | ports of the old and new servers |
| `--workdir` | where the report goes (default `./rehearsal-<timestamp>`) |

To try it without production data, build the fixture (games of every type,
played a little through the old API and opened once in the old SPA, one TM and
one PIP game with stored VP that the board does not give):

```bash
python scripts/release_rehearsal/fixture.py --out /tmp/castle-fixture.dump
python scripts/release_rehearsal/rehearse.py --dump /tmp/castle-fixture.dump
```

`--new-ref origin/main` (old code against itself) must give exit 0 with no
differences: a quick check that the comparison has no false positives.

## Reading the report

- **Verdict** first, then the **summary table**: one row per game, with its
  result (`OK` / `changes` / `ERRORS`), the number of differences that need
  review and of expected ones, and the derived values that the first write
  will change.
- **Start-up and migrations**, **Schema** (⚠ marks anything but an addition),
  **Tables** (row counts and content before/after; ⚠ marks a table that
  differs).
- **Derived values**: the list to announce to the players before the release
  (e.g. "France goes from 12 to 15 VP: the map gives 15").
- **First-write simulation**: per game, what one action changes; it must match
  the derived values and nothing else.
- **Browser check**: pages that failed, with their errors; screenshots in
  `screenshots/`.
- **Per game**: every group of differences (endpoint, path, kind, how many,
  which seats, an example old → new, the rule that classified it), the
  review items and notes.
- **Differences classified as expected**: every rule used, with its reason.

A difference that needs review is not necessarily a bug: it is a change nobody
has declared. Either fix the code, or add a narrow rule to
`compare.KNOWN_CHANGES` saying why it is expected (with the commit), and run
again.

## Known limitations

- It checks reads, one write and page loads; it does not play the games on. A
  bug that shows only on a later action (drawing, advancing the turn) is not
  caught; the replay tests (`backend/tests/test_replay*.py`) cover that side.
- Seats are the player rows with a faction. Observers (admins who are not in
  the game) are not read.
- The browser check fails only on uncaught errors, server errors and the
  "Error" title; a panel that renders wrongly but quietly needs the
  screenshots to be seen.
- Rows created during the rehearsal (journal entries from a GET that writes)
  carry today's timestamps.
- The comparison classifies by rules; a rule too broad would hide a change.
  Keep them narrow (endpoint + path + kind).
- The new copy is taken after the old code's reads (so both codes read the
  same state, as production's will be); the restored data itself is in the
  "Restored" column of the tables section.
- Takes a few minutes for a few dozen games; the browser check is most of it
  (`--no-browser`, `--browser-concurrency`).

# CASTLE browser smoke tests

Every game type's page (VQ, TM, IE, PIP, CoS) in a real Chromium, against a freshly
seeded server. About 20 seconds.

## Run locally

```sh
cd e2e/castle
npm ci && npx playwright install chromium     # once (skip if Playwright + Chromium are already installed)
PYTHON=/path/to/venv/bin/python npm test
```

`PYTHON` is a Python with the backend's dependencies (`pip install -r
backend/requirements-dev.txt`); it defaults to `python3`.

`npm test` does everything: `serve.py` makes a new SQLite database, creates the
schema, seeds the pytest suite's fake card catalog and users
(`backend/tests/seeding.py`), creates one game of each type (admin as
moderator, p1.. as players), writes `artifacts/manifest.json` and starts
uvicorn on the first free port in 8781-8789; the suite runs and the server is
stopped.

Options (environment):

- `CASTLE_E2E_DATABASE_URL=postgresql://user:pass@host/db`: seed Postgres
  instead (the database is wiped first).
- `CASTLE_E2E_PORTS=9000-9010`: the ports to try.
- `CASTLE_E2E_MANIFEST=path`: use a server already running
  (`python serve.py --port N --manifest path`) instead of starting one.

On failure: `artifacts/<test>.png` (full-page screenshot) and
`artifacts/server.log`; CI uploads both.

## What it checks

For each game type, as a player (p1) and as the moderator:

- the page loads and settles with no uncaught exception, no `console.error`,
  no 5xx and no unexpected 4xx from the API;
- the players table lists every faction, the journal and the hand render (the
  cards shown = the hand `GET /hand` returns), and the map for TM, IE and PIP;
  no "new version" banner;
- a journal message typed and sent through the page is stored (`GET /log`)
  and shown.

`tm-page.test.js` has its own server (`serve.py --tm-page`, port `CASTLE_E2E_TM_PORT`, 8797) and TM games in
Turn 4: an order whose answer is lost, reads that fail, the session's end, the places lit up on a phone, and
what is not offered when it cannot be done, on a desktop and on an emulated phone.

As the player only:

- TM: the VP table equals the VP the server stores; Metz is given to France
  through the map's own place panel (the page saves `tm_markers`), the server
  recounts France +1, the page's VP summary and (after ↻ Refresh) its VP table
  show the server's numbers;
- PIP: one unit is added to Constantinople through the city panel; the whole
  map (not a fragment) is saved with that stack one stronger;
- the stale-tab guard: from inside the page, a write with a wrong or missing
  `X-Castle-Client` is refused with 409 `stale_client` and is not stored, while
  the page's own API module (imported with the exact URL castle-app.js uses)
  still writes.

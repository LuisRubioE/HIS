from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect as sa_inspect, text
import logging
import os

from .database import engine, Base, SessionLocal
from . import models
from .routers import auth, users, games, tournaments, karma, admin_import, admin_log, lobby, notifications

logger = logging.getLogger(__name__)


def _migrate_schema():
    """Apply incremental schema fixes without dropping data."""
    inspector = sa_inspect(engine)
    if inspector.has_table("users"):
        col_map = {c["name"]: c for c in inspector.get_columns("users")}

        # v1→v2: old schema used username instead of first_name/last_name
        if "first_name" not in col_map:
            logger.warning("Outdated DB schema detected — recreating all tables.")
            Base.metadata.drop_all(bind=engine)
        else:
            # Widen country column from VARCHAR(2) to VARCHAR(10) for regional codes
            country_col = col_map.get("country")
            if country_col is not None:
                col_len = getattr(country_col["type"], "length", None)
                if col_len is not None and col_len < 10:
                    logger.info("Widening country column to VARCHAR(10).")
                    with engine.connect() as conn:
                        conn.execute(text("ALTER TABLE users ALTER COLUMN country TYPE VARCHAR(10)"))
                        conn.commit()

            # Add karma_score column if missing
            if "karma_score" not in col_map:
                with engine.connect() as conn:
                    conn.execute(text("ALTER TABLE users ADD COLUMN karma_score FLOAT"))
                    conn.commit()
                    logger.info("Added karma_score column to users.")

            # Per-game ELO and stats columns
            for col, default in [
                ("elo_rating_vq",  "5000.0"),
                ("elo_rating_tm",  "5000.0"),
                ("games_played_vq", "0"),
                ("games_won_vq",    "0"),
                ("games_played_tm", "0"),
                ("games_won_tm",    "0"),
            ]:
                if col not in col_map:
                    dtype = "FLOAT" if "elo" in col else "INTEGER"
                    with engine.connect() as conn:
                        conn.execute(text(
                            f"ALTER TABLE users ADD COLUMN {col} {dtype} NOT NULL DEFAULT {default}"
                        ))
                        conn.commit()
                        logger.info(f"Added {col} column to users.")

            # CSV import / pre-migration karma columns
            for col, ddl in [
                ("karma_yes_before", "INTEGER NOT NULL DEFAULT 0"),
                ("karma_no_before",  "INTEGER NOT NULL DEFAULT 0"),
            ]:
                if col not in col_map:
                    with engine.connect() as conn:
                        conn.execute(text(f"ALTER TABLE users ADD COLUMN {col} {ddl}"))
                        conn.commit()
                        logger.info(f"Added {col} column to users.")

            # import_seq: add if missing, or widen INTEGER → VARCHAR(4)
            if "import_seq" not in col_map:
                with engine.connect() as conn:
                    conn.execute(text("ALTER TABLE users ADD COLUMN import_seq VARCHAR(4)"))
                    conn.commit()
                    logger.info("Added import_seq column to users.")
            else:
                # Widen to VARCHAR(4) if it's still an integer type
                seq_col = col_map["import_seq"]
                if hasattr(seq_col["type"], "precision") or str(seq_col["type"]) in ("INTEGER", "INT"):
                    try:
                        with engine.connect() as conn:
                            conn.execute(text(
                                "ALTER TABLE users ALTER COLUMN import_seq TYPE VARCHAR(4) "
                                "USING import_seq::text"
                            ))
                            conn.commit()
                            logger.info("Widened import_seq to VARCHAR(4).")
                    except Exception as e:
                        logger.warning("Could not widen import_seq: %s", e)

    # Add turn_ended / victory_type / audit columns to games if missing
    if inspector.has_table("games"):
        game_cols = {c["name"] for c in inspector.get_columns("games")}
        with engine.connect() as conn:
            altered = False
            for col, ddl in [
                ("turn_ended",     "INTEGER"),
                ("victory_type",   "VARCHAR(20)"),
                ("reported_by_id", "INTEGER"),
                ("reported_at",    "TIMESTAMPTZ"),
                ("edited_by_id",   "INTEGER"),
                ("edited_at",      "TIMESTAMPTZ"),
                ("game_type",      "VARCHAR(10) NOT NULL DEFAULT 'his'"),
                ("is_tournament",  "BOOLEAN NOT NULL DEFAULT FALSE"),
                ("pre_migration",  "BOOLEAN NOT NULL DEFAULT FALSE"),
                ("external_id",    "VARCHAR(40)"),
            ]:
                if col not in game_cols:
                    conn.execute(text(f"ALTER TABLE games ADD COLUMN {col} {ddl}"))
                    altered = True
            if altered:
                conn.commit()
                logger.info("Added columns to games.")

    # Add final_position to game_players if missing
    if inspector.has_table("game_players"):
        gp_cols = {c["name"] for c in inspector.get_columns("game_players")}
        if "final_position" not in gp_cols:
            with engine.connect() as conn:
                conn.execute(text("ALTER TABLE game_players ADD COLUMN final_position INTEGER"))
                conn.commit()
                logger.info("Added final_position column to game_players.")

    # Add game_type / code / season / series_id to tournaments if missing
    if inspector.has_table("tournaments"):
        t_cols = {c["name"] for c in inspector.get_columns("tournaments")}
        with engine.connect() as conn:
            altered = False
            if "game_type" not in t_cols:
                conn.execute(text(
                    "ALTER TABLE tournaments ADD COLUMN game_type VARCHAR(10) NOT NULL DEFAULT 'his'"
                ))
                altered = True
            if "code" not in t_cols:
                conn.execute(text("ALTER TABLE tournaments ADD COLUMN code VARCHAR(20)"))
                altered = True
            if "season" not in t_cols:
                conn.execute(text("ALTER TABLE tournaments ADD COLUMN season INTEGER"))
                altered = True
            if "series_id" not in t_cols:
                conn.execute(text("ALTER TABLE tournaments ADD COLUMN series_id INTEGER"))
                altered = True
            if altered:
                conn.commit()
                logger.info("Added columns to tournaments.")

    # Migrate faction columns from PostgreSQL ENUM to VARCHAR for multi-game flexibility
    dialect = engine.dialect.name
    if dialect == "postgresql":
        if inspector.has_table("game_players"):
            gp_cols = {c["name"]: c for c in inspector.get_columns("game_players")}
            faction_col = gp_cols.get("faction")
            if faction_col and hasattr(faction_col["type"], "enums"):
                try:
                    with engine.connect() as conn:
                        conn.execute(text(
                            "ALTER TABLE game_players "
                            "ALTER COLUMN faction TYPE VARCHAR(20) USING faction::text"
                        ))
                        conn.commit()
                        logger.info("Migrated game_players.faction from ENUM to VARCHAR(20).")
                except Exception as e:
                    logger.warning("Could not migrate game_players.faction: %s", e)

        if inspector.has_table("games"):
            g_cols = {c["name"]: c for c in inspector.get_columns("games")}
            wf_col = g_cols.get("winning_faction")
            if wf_col and hasattr(wf_col["type"], "enums"):
                try:
                    with engine.connect() as conn:
                        conn.execute(text(
                            "ALTER TABLE games "
                            "ALTER COLUMN winning_faction TYPE VARCHAR(20) USING winning_faction::text"
                        ))
                        conn.commit()
                        logger.info("Migrated games.winning_faction from ENUM to VARCHAR(20).")
                except Exception as e:
                    logger.warning("Could not migrate games.winning_faction: %s", e)

    # v3: migrate users to new base rating of 5000 for HIS
    if inspector.has_table("users"):
        with engine.connect() as conn:
            conn.execute(text("UPDATE users SET elo_rating = 5000.0 WHERE elo_rating < 2000"))
            conn.commit()

    # v4: add moderator role — convert users.role to VARCHAR if still a native ENUM,
    #     or add the value if the ENUM type still exists
    if inspector.has_table("users") and engine.dialect.name == "postgresql":
        u_cols = {c["name"]: c for c in inspector.get_columns("users")}
        role_col = u_cols.get("role")
        if role_col and hasattr(role_col["type"], "enums"):
            try:
                with engine.connect() as conn:
                    conn.execute(text(
                        "ALTER TABLE users ALTER COLUMN role TYPE VARCHAR(20) USING role::text"
                    ))
                    conn.commit()
                    logger.info("Migrated users.role from ENUM to VARCHAR(20).")
            except Exception as e:
                logger.warning("Could not migrate users.role: %s", e)

    # v5: add last_login_at to users
    if inspector.has_table("users"):
        u_cols = {c["name"] for c in inspector.get_columns("users")}
        if "last_login_at" not in u_cols:
            with engine.connect() as conn:
                conn.execute(text("ALTER TABLE users ADD COLUMN last_login_at TIMESTAMPTZ"))
                conn.commit()
                logger.info("Added last_login_at to users.")

    # v6: create game_substitutions table for existing databases
    if not inspector.has_table("game_substitutions"):
        with engine.connect() as conn:
            conn.execute(text("""
                CREATE TABLE game_substitutions (
                    id SERIAL PRIMARY KEY,
                    game_id INTEGER NOT NULL REFERENCES games(id),
                    faction VARCHAR(20) NOT NULL,
                    out_user_id INTEGER NOT NULL REFERENCES users(id),
                    in_user_id INTEGER NOT NULL REFERENCES users(id),
                    substituted_by_id INTEGER NOT NULL REFERENCES users(id),
                    seq INTEGER NOT NULL,
                    created_at TIMESTAMPTZ DEFAULT NOW()
                )
            """))
            conn.commit()
            logger.info("Created game_substitutions table.")

    # v7: lobby and notification tables
    for tbl_name, ddl in [
        ("lobby_tables", """
            CREATE TABLE lobby_tables (
                id SERIAL PRIMARY KEY,
                code VARCHAR(10) UNIQUE NOT NULL,
                game_type VARCHAR(10) NOT NULL,
                created_by_id INTEGER NOT NULL REFERENCES users(id),
                status VARCHAR(20) NOT NULL DEFAULT 'open',
                min_karma FLOAT,
                min_rating FLOAT,
                description TEXT,
                game_id INTEGER REFERENCES games(id),
                created_at TIMESTAMPTZ DEFAULT NOW(),
                started_at TIMESTAMPTZ
            )"""),
        ("lobby_table_seats", """
            CREATE TABLE lobby_table_seats (
                id SERIAL PRIMARY KEY,
                table_id INTEGER NOT NULL REFERENCES lobby_tables(id) ON DELETE CASCADE,
                user_id INTEGER NOT NULL REFERENCES users(id),
                faction VARCHAR(20),
                status VARCHAR(20) NOT NULL,
                invited_at TIMESTAMPTZ,
                responded_at TIMESTAMPTZ,
                UNIQUE(table_id, user_id)
            )"""),
        ("notifications", """
            CREATE TABLE notifications (
                id SERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id),
                type VARCHAR(30) NOT NULL,
                entity_type VARCHAR(20),
                entity_id INTEGER,
                message VARCHAR(300) NOT NULL,
                read BOOLEAN NOT NULL DEFAULT FALSE,
                created_at TIMESTAMPTZ DEFAULT NOW()
            )"""),
    ]:
        if not inspector.has_table(tbl_name):
            with engine.connect() as conn:
                conn.execute(text(ddl))
                conn.commit()
                logger.info(f"Created {tbl_name} table.")

    # v8: tournament_players table
    if not inspector.has_table("tournament_players"):
        with engine.connect() as conn:
            conn.execute(text("""
                CREATE TABLE tournament_players (
                    id SERIAL PRIMARY KEY,
                    tournament_id INTEGER NOT NULL REFERENCES tournaments(id) ON DELETE CASCADE,
                    user_id INTEGER NOT NULL REFERENCES users(id),
                    final_position INTEGER,
                    disqualified BOOLEAN NOT NULL DEFAULT FALSE,
                    joined_at TIMESTAMPTZ DEFAULT NOW(),
                    UNIQUE(tournament_id, user_id)
                )
            """))
            conn.commit()
            logger.info("Created tournament_players table.")

    Base.metadata.create_all(bind=engine)

    # Always: resync all PG sequences to avoid UniqueViolation after data imports
    if engine.dialect.name == "postgresql":
        tables_with_serial = [
            "users", "password_reset_tokens", "games", "game_players",
            "game_substitutions", "tournaments", "tournament_series",
            "tournament_players", "karma_votes", "audit_logs",
            "lobby_tables", "lobby_table_seats", "notifications",
        ]
        with engine.connect() as conn:
            for tbl in tables_with_serial:
                if inspector.has_table(tbl):
                    conn.execute(text(
                        f"SELECT setval(pg_get_serial_sequence('{tbl}', 'id'),"
                        f" COALESCE((SELECT MAX(id) FROM {tbl}), 1))"
                    ))
            conn.commit()
        logger.info("Resynced PG sequences.")


def _bootstrap_admin():
    """Create the first admin user from env vars if no users exist yet."""
    admin_email    = os.getenv("ADMIN_EMAIL", "").strip().lower()
    admin_password = os.getenv("ADMIN_PASSWORD", "").strip()
    if not admin_email or not admin_password:
        return

    db = SessionLocal()
    try:
        if db.query(models.User).count() == 0:
            from .auth import hash_password
            user = models.User(
                first_name=os.getenv("ADMIN_FIRST_NAME", "Admin"),
                last_name=os.getenv("ADMIN_LAST_NAME", "User"),
                email=admin_email,
                hashed_password=hash_password(admin_password),
                role=models.UserRole.admin,
            )
            db.add(user)
            db.commit()
            logger.info("Bootstrap admin created: %s", admin_email)
    except Exception as e:
        logger.error("Bootstrap admin failed: %s", e)
    finally:
        db.close()


def _migrate_from_old_db():
    """
    One-shot data migration from a source database to this one.
    Triggered only when MIGRATE_FROM_DB env var is set.
    Skipped automatically if the target DB already has users (idempotent).
    """
    import re

    def _safe(u):
        return re.sub(r":([^@]+)@", ":***@", u) if u else "(not set)"

    old_url     = os.getenv("MIGRATE_FROM_DB", "").strip()
    current_url = os.getenv("DATABASE_URL", "")

    # print() always appears in Railway Deploy Logs regardless of log level
    print(f"[STARTUP] DATABASE_URL    = {_safe(current_url)}", flush=True)
    print(f"[STARTUP] MIGRATE_FROM_DB = {_safe(old_url) if old_url else '(not set — skipping migration)'}", flush=True)

    if not old_url:
        return

    # Don't overwrite an existing database
    try:
        with engine.connect() as conn:
            existing = conn.execute(text("SELECT COUNT(*) FROM users")).scalar()
            if existing > 0:
                print(f"[MIGRATE] Skipped — target already has {existing} users.", flush=True)
                return
    except Exception:
        pass  # tables don't exist yet → proceed

    print("[MIGRATE] Starting copy from old database…", flush=True)

    from sqlalchemy import create_engine as _create_engine
    old_engine = _create_engine(old_url, connect_args={"connect_timeout": 30})

    tables = [
        "users",
        "password_reset_tokens",
        "tournaments",
        "games",
        "game_players",
        "karma_votes",
    ]

    for table in tables:
        try:
            with old_engine.connect() as old_conn:
                rows = old_conn.execute(text(f"SELECT * FROM {table}")).mappings().all()

            if not rows:
                print(f"[MIGRATE]   {table} — empty, skipping.", flush=True)
                continue

            cols    = list(rows[0].keys())
            col_sql = ", ".join(f'"{c}"' for c in cols)
            val_sql = ", ".join(f":{c}" for c in cols)
            stmt    = text(
                f"INSERT INTO {table} ({col_sql}) VALUES ({val_sql}) ON CONFLICT DO NOTHING"
            )

            with engine.connect() as new_conn:
                for row in rows:
                    new_conn.execute(stmt, {
                        k: (v.value if hasattr(v, "value") else v)
                        for k, v in dict(row).items()
                    })
                new_conn.commit()

            # Reset PG sequence so future auto-IDs don't clash
            with engine.connect() as new_conn:
                new_conn.execute(text(
                    f"SELECT setval(pg_get_serial_sequence('{table}', 'id'),"
                    f" COALESCE((SELECT MAX(id) FROM {table}), 1))"
                ))
                new_conn.commit()

            print(f"[MIGRATE]   {table} — {len(rows)} rows copied.", flush=True)

        except Exception as exc:
            print(f"[MIGRATE]   {table} — ERROR: {exc}", flush=True)

    old_engine.dispose()
    print("[MIGRATE] Done. Remove MIGRATE_FROM_DB variable now.", flush=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    _migrate_schema()
    _migrate_from_old_db()
    _bootstrap_admin()
    yield


app = FastAPI(
    title="Here I Stand – Game Tracker",
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(games.router)
app.include_router(tournaments.router)
app.include_router(tournaments.series_router)
app.include_router(karma.router)
app.include_router(admin_import.router)
app.include_router(admin_log.router)
app.include_router(lobby.router)
app.include_router(notifications.router)


@app.get("/health", include_in_schema=False)
def health():
    return {"status": "ok"}


# Serve frontend
frontend_dir = os.path.join(os.path.dirname(__file__), "..", "..", "frontend")
if os.path.isdir(frontend_dir):
    app.mount("/static", StaticFiles(directory=os.path.join(frontend_dir, "static")), name="static")

    @app.get("/", include_in_schema=False)
    def serve_index():
        return FileResponse(os.path.join(frontend_dir, "index.html"))

    @app.get("/{path:path}", include_in_schema=False)
    def serve_spa(path: str):
        file_path = os.path.join(frontend_dir, path)
        if os.path.isfile(file_path):
            return FileResponse(file_path)
        return FileResponse(os.path.join(frontend_dir, "index.html"))

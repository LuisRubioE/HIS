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
from .routers import auth, users, games, tournaments, karma, admin_import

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
                ("import_seq",       "INTEGER"),
            ]:
                if col not in col_map:
                    with engine.connect() as conn:
                        conn.execute(text(f"ALTER TABLE users ADD COLUMN {col} {ddl}"))
                        conn.commit()
                        logger.info(f"Added {col} column to users.")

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

    # Add game_type / code / season to tournaments if missing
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

    Base.metadata.create_all(bind=engine)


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


@asynccontextmanager
async def lifespan(app: FastAPI):
    _migrate_schema()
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
app.include_router(karma.router)
app.include_router(admin_import.router)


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

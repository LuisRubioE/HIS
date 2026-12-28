from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware
from sqlalchemy import inspect as sa_inspect, text
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
import asyncio
import csv as csv_mod
import logging
import os

from .rate_limit import limiter

from .database import engine, Base, SessionLocal
from . import models
from .routers import auth, users, games, tournaments, karma, admin_import, admin_log, lobby, notifications, stats, cities, registrations, email_test, push, achievements, activity, admin_dashboard
from .castle.routers import games as castle_games_router
from .castle.routers import cards as castle_cards_router
from .castle.routers import client_events as castle_client_events_router
from .castle.routers import table as castle_table_router
from .castle.routers import film as castle_film_router
from .castle.routers import gameplay as castle_gameplay_router
from .castle.routers import diplomacy as castle_diplomacy_router
from .castle.routers import headlines as castle_headlines_router
from .castle.routers import edicts as castle_edicts_router
from .castle.routers import colonies as castle_colonies_router
from .castle.routers import ie_sequence as castle_ie_sequence_router
from .castle.routers import ie_vp as castle_ie_vp_router
from .castle.routers import ie_move as castle_ie_move_router
from .castle.routers import ie_war as castle_ie_war_router
from .castle.routers import ie_war_moves as castle_ie_war_moves_router
from .castle.routers import ie_gw as castle_ie_gw_router
from .castle import models as castle_models  # noqa: F401 — registers tables with Base
from .castle.commands import command_context  # also registers the recorder's session hooks
from .castle import live as _castle_live
_castle_live.install()  # tells open game pages when a commit changed their game
from .castle import push_queue as _castle_push_queue, reminders as _castle_reminders
_castle_push_queue.install()  # sends the notifications of a command once it is committed

logger = logging.getLogger(__name__)

_CITIES_CSV = os.path.join(os.path.dirname(__file__), "cities.csv")
_CITIES_JSON = os.path.join(os.path.dirname(__file__), "data", "cities.json")


def _seed_cities():
    """Bulk-insert cities from CSV (or JSON fallback) into the cities table."""
    from .routers.cities import _resolve_iana, _safe_float
    rows = []
    if os.path.isfile(_CITIES_CSV):
        with open(_CITIES_CSV, encoding="utf-8", newline="") as f:
            reader = csv_mod.DictReader(f)
            for i, row in enumerate(reader, 1):
                raw_id = row.get("id") or row.get("ID") or i
                rows.append({
                    "id":      int(raw_id) if str(raw_id).isdigit() else i,
                    "name":    row.get("name", "").strip(),
                    "region":  row.get("region", "").strip() or None,
                    "country": row.get("country", "").strip() or None,
                    "tz":      row.get("tz", "").strip() or None,
                    "tz_iana": _resolve_iana(row.get("tz", "")),
                    "lat":     _safe_float(row.get("lat")),
                    "lon":     _safe_float(row.get("lon")),
                })
    elif os.path.isfile(_CITIES_JSON):
        import json as json_mod
        with open(_CITIES_JSON, encoding="utf-8") as f:
            for c in json_mod.load(f):
                rows.append({
                    "id":      c["id"],
                    "name":    c.get("name", ""),
                    "region":  c.get("region") or None,
                    "country": c.get("country") or None,
                    "tz":      c.get("tz") or None,
                    "tz_iana": c.get("tz_iana") or _resolve_iana(c.get("tz", "")),
                    "lat":     c.get("lat"),
                    "lon":     c.get("lon"),
                })
    if not rows:
        logger.warning("No cities file found — cities table will remain empty.")
        return
    with engine.connect() as conn:
        conn.execute(
            text(
                "INSERT INTO cities (id, name, region, country, tz, tz_iana, lat, lon) "
                "VALUES (:id, :name, :region, :country, :tz, :tz_iana, :lat, :lon) "
                "ON CONFLICT (id) DO NOTHING"
            ),
            rows,
        )
        conn.commit()
    logger.info(f"Seeded {len(rows)} cities into DB.")


def _seed_achievements():
    """Insert the Phase-1 HIS achievements catalogue if the table is empty."""
    from .achievements_seed import HIS_ACHIEVEMENTS
    rows = [
        {"code": code, "game_type": "his", "name": name,
         "description": desc, "sort_order": i}
        for i, (code, name, desc) in enumerate(HIS_ACHIEVEMENTS, 1)
    ]
    with engine.connect() as conn:
        conn.execute(
            text(
                "INSERT INTO achievements (code, game_type, name, description, sort_order) "
                "VALUES (:code, :game_type, :name, :description, :sort_order) "
                "ON CONFLICT (code) DO NOTHING"
            ),
            rows,
        )
        conn.commit()
    logger.info(f"Seeded {len(rows)} HIS achievements.")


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

            # Add push_castle_enabled column if missing (for Web Push)
            if "push_castle_enabled" not in col_map:
                with engine.connect() as conn:
                    conn.execute(text(
                        "ALTER TABLE users ADD COLUMN push_castle_enabled "
                        "BOOLEAN NOT NULL DEFAULT FALSE"
                    ))
                    conn.commit()
                    logger.info("Added push_castle_enabled column to users.")

            # Add token_version column if missing (JWT revocation / logout-all)
            if "token_version" not in col_map:
                with engine.connect() as conn:
                    conn.execute(text(
                        "ALTER TABLE users ADD COLUMN token_version "
                        "INTEGER NOT NULL DEFAULT 0"
                    ))
                    conn.commit()
                    logger.info("Added token_version column to users.")

            # Add theme_pref column if missing (light / dark / auto colour scheme)
            if "theme_pref" not in col_map:
                with engine.connect() as conn:
                    conn.execute(text(
                        "ALTER TABLE users ADD COLUMN theme_pref "
                        "VARCHAR(8) NOT NULL DEFAULT 'auto'"
                    ))
                    conn.commit()
                    logger.info("Added theme_pref column to users.")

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

    # Tournament structure (stages, formats, rules, roster notes)
    with engine.connect() as conn:
        altered = False
        for table, col, ddl in [
            ("games", "stage", "VARCHAR(40)"),
            ("tournaments", "format", "VARCHAR(10)"),
            ("tournaments", "rules", "TEXT"),
            ("tournament_players", "status", "VARCHAR(12) NOT NULL DEFAULT 'active'"),
            ("tournament_players", "notes", "TEXT"),
            ("tournament_players", "license", "VARCHAR(120)"),
            ("tournament_players", "yellow_cards", "INTEGER NOT NULL DEFAULT 0"),
            ("tournament_players", "replaces", "TEXT"),
            ("game_substitutions", "turn", "INTEGER"),
        ]:
            if inspector.has_table(table) and col not in {c["name"] for c in inspector.get_columns(table)}:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}"))
                altered = True
        if altered:
            conn.commit()
            logger.info("Added tournament structure columns.")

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

    # v9: table_moderator_id on games
    if inspector.has_table("games"):
        game_cols = {c["name"] for c in inspector.get_columns("games")}
        if "table_moderator_id" not in game_cols:
            with engine.connect() as conn:
                conn.execute(text("ALTER TABLE games ADD COLUMN table_moderator_id INTEGER REFERENCES users(id)"))
                conn.commit()
                logger.info("Added table_moderator_id to games.")

    # v10: user profile extras
    if inspector.has_table("users"):
        u_cols = {c["name"] for c in inspector.get_columns("users")}
        with engine.connect() as conn:
            altered = False
            for col, ddl in [
                ("birth_date",    "DATE"),
                ("city",          "VARCHAR(100)"),
                ("timezone",      "VARCHAR(100)"),
                ("timezone_iana", "VARCHAR(100)"),
                ("bio",           "TEXT"),
            ]:
                if col not in u_cols:
                    conn.execute(text(f"ALTER TABLE users ADD COLUMN {col} {ddl}"))
                    altered = True
            if altered:
                conn.commit()
                logger.info("Added profile extra columns to users.")

    # v11: CASTLE tables — explicit DDL only for PostgreSQL; create_all handles SQLite
    if engine.dialect.name == "postgresql":
        if not inspector.has_table("castle_games"):
            with engine.connect() as conn:
                conn.execute(text("""
                    CREATE TABLE castle_games (
                        id SERIAL PRIMARY KEY,
                        game_type_code VARCHAR(20) NOT NULL,
                        name VARCHAR(200) NOT NULL,
                        status VARCHAR(20) NOT NULL DEFAULT 'setup',
                        created_by_id INTEGER NOT NULL REFERENCES users(id),
                        current_turn INTEGER NOT NULL DEFAULT 1,
                        max_turns INTEGER,
                        created_at TIMESTAMPTZ DEFAULT NOW(),
                        updated_at TIMESTAMPTZ DEFAULT NOW(),
                        completed_at TIMESTAMPTZ
                    )
                """))
                conn.commit()
                logger.info("Created castle_games table.")

        if not inspector.has_table("castle_game_players"):
            with engine.connect() as conn:
                conn.execute(text("""
                    CREATE TABLE castle_game_players (
                        id SERIAL PRIMARY KEY,
                        game_id INTEGER NOT NULL REFERENCES castle_games(id) ON DELETE CASCADE,
                        user_id INTEGER NOT NULL REFERENCES users(id),
                        faction VARCHAR(30),
                        seat_order INTEGER,
                        status VARCHAR(20) NOT NULL DEFAULT 'invited',
                        joined_at TIMESTAMPTZ,
                        current_vp INTEGER NOT NULL DEFAULT 0,
                        cards_next_turn INTEGER NOT NULL DEFAULT 0,
                        extra_state JSON NOT NULL DEFAULT '{}',
                        UNIQUE(game_id, user_id)
                    )
                """))
                conn.commit()
                logger.info("Created castle_game_players table.")

        if not inspector.has_table("castle_game_state"):
            with engine.connect() as conn:
                conn.execute(text("""
                    CREATE TABLE castle_game_state (
                        id SERIAL PRIMARY KEY,
                        game_id INTEGER NOT NULL REFERENCES castle_games(id) ON DELETE CASCADE UNIQUE,
                        current_turn INTEGER NOT NULL DEFAULT 1,
                        active_phase VARCHAR(50),
                        papal_ally_player_id INTEGER REFERENCES castle_game_players(id),
                        extra_state JSON NOT NULL DEFAULT '{}'
                    )
                """))
                conn.commit()
                logger.info("Created castle_game_state table.")

        if not inspector.has_table("castle_cards"):
            with engine.connect() as conn:
                conn.execute(text("""
                    CREATE TABLE castle_cards (
                        id SERIAL PRIMARY KEY,
                        game_type_code VARCHAR(20) NOT NULL,
                        card_natural_id VARCHAR(20) NOT NULL,
                        name VARCHAR(200) NOT NULL,
                        deck_type VARCHAR(20) NOT NULL DEFAULT 'main',
                        ops_value INTEGER NOT NULL DEFAULT 0,
                        ops_value_headline INTEGER,
                        is_home_card BOOLEAN NOT NULL DEFAULT FALSE,
                        home_card_faction VARCHAR(30),
                        home_card_condition VARCHAR(50),
                        available_from_turn INTEGER NOT NULL DEFAULT 1,
                        available_condition VARCHAR(100),
                        after_event_action VARCHAR(20) NOT NULL DEFAULT 'discard',
                        mandatory_event BOOLEAN NOT NULL DEFAULT FALSE,
                        UNIQUE(game_type_code, card_natural_id)
                    )
                """))
                conn.commit()
                logger.info("Created castle_cards table.")

        if not inspector.has_table("castle_game_card_instances"):
            with engine.connect() as conn:
                conn.execute(text("""
                    CREATE TABLE castle_game_card_instances (
                        id SERIAL PRIMARY KEY,
                        game_id INTEGER NOT NULL REFERENCES castle_games(id) ON DELETE CASCADE,
                        card_id INTEGER NOT NULL REFERENCES castle_cards(id),
                        deck_type VARCHAR(20) NOT NULL DEFAULT 'main',
                        state VARCHAR(20) NOT NULL DEFAULT 'in_deck',
                        held_by_player_id INTEGER REFERENCES castle_game_players(id),
                        turn_entered INTEGER NOT NULL DEFAULT 1,
                        drawn_at TIMESTAMPTZ,
                        played_at TIMESTAMPTZ
                    )
                """))
                conn.commit()
                logger.info("Created castle_game_card_instances table.")

        if not inspector.has_table("castle_action_log"):
            with engine.connect() as conn:
                conn.execute(text("""
                    CREATE TABLE castle_action_log (
                        id SERIAL PRIMARY KEY,
                        game_id INTEGER NOT NULL REFERENCES castle_games(id) ON DELETE CASCADE,
                        turn_number INTEGER NOT NULL DEFAULT 1,
                        user_id INTEGER,
                        user_name VARCHAR(200) NOT NULL,
                        action_type VARCHAR(50) NOT NULL,
                        card_instance_id INTEGER,
                        action_data JSON NOT NULL DEFAULT '{}',
                        sequence_number INTEGER NOT NULL,
                        created_at TIMESTAMPTZ DEFAULT NOW()
                    )
                """))
                conn.commit()
                logger.info("Created castle_action_log table.")

    # v12a: karma_eligible on games
    if inspector.has_table("games"):
        game_cols = {c["name"] for c in inspector.get_columns("games")}
        if "karma_eligible" not in game_cols:
            with engine.connect() as conn:
                conn.execute(text(
                    "ALTER TABLE games ADD COLUMN karma_eligible BOOLEAN NOT NULL DEFAULT TRUE"
                ))
                # Imported-with-results games should NOT trigger karma
                conn.execute(text(
                    "UPDATE games SET karma_eligible = FALSE WHERE pre_migration = TRUE"
                ))
                # Re-enable for pre_migration games whose result was reported on or after 2026-04-25
                # (these were imported without results and had their result added post-migration)
                conn.execute(text(
                    "UPDATE games SET karma_eligible = TRUE"
                    " WHERE pre_migration = TRUE AND reported_at >= '2026-04-25'"
                ))
                conn.commit()
                logger.info("Added karma_eligible to games.")

    # v12a-fix: correct karma_eligible for transitional games (pre_migration but reported post-migration)
    # Runs on every startup but is idempotent — only touches rows still set to FALSE
    if inspector.has_table("games"):
        game_cols = {c["name"] for c in inspector.get_columns("games")}
        if "karma_eligible" in game_cols:
            with engine.connect() as conn:
                result = conn.execute(text(
                    "UPDATE games SET karma_eligible = TRUE"
                    " WHERE pre_migration = TRUE"
                    " AND karma_eligible = FALSE"
                    " AND reported_at >= '2026-04-25'"
                ))
                if result.rowcount > 0:
                    conn.commit()
                    logger.info(f"Fixed karma_eligible for {result.rowcount} transitional pre_migration games.")

    # v12: round column on tournament_players
    if inspector.has_table("tournament_players"):
        tp_cols = {c["name"] for c in inspector.get_columns("tournament_players")}
        if "round" not in tp_cols:
            with engine.connect() as conn:
                conn.execute(text("ALTER TABLE tournament_players ADD COLUMN round INTEGER NOT NULL DEFAULT 1"))
                conn.commit()
                logger.info("Added round column to tournament_players.")

    # v13: CASTLE Phase 3 columns
    if inspector.has_table("castle_cards"):
        cc_cols = {c["name"] for c in inspector.get_columns("castle_cards")}
        if "description" not in cc_cols:
            with engine.connect() as conn:
                conn.execute(text("ALTER TABLE castle_cards ADD COLUMN description TEXT"))
                conn.commit()
                logger.info("Added description column to castle_cards.")
        # PIP aligned cards: optional faction a card is aligned to.
        if "aligned_faction" not in cc_cols:
            with engine.connect() as conn:
                conn.execute(text("ALTER TABLE castle_cards ADD COLUMN aligned_faction VARCHAR(30)"))
                conn.commit()
                logger.info("Added aligned_faction column to castle_cards.")

    if inspector.has_table("castle_game_players"):
        cgp_cols = {c["name"] for c in inspector.get_columns("castle_game_players")}
        if "passed_current_turn" not in cgp_cols:
            with engine.connect() as conn:
                conn.execute(text(
                    "ALTER TABLE castle_game_players "
                    "ADD COLUMN passed_current_turn BOOLEAN NOT NULL DEFAULT FALSE"
                ))
                conn.commit()
                logger.info("Added passed_current_turn column to castle_game_players.")

    # v14: CASTLE — card_type, game_variables, fix player unique constraint
    if inspector.has_table("castle_cards"):
        cc_cols = {c["name"] for c in inspector.get_columns("castle_cards")}
        if "card_type" not in cc_cols:
            with engine.connect() as conn:
                conn.execute(text("ALTER TABLE castle_cards ADD COLUMN card_type VARCHAR(20)"))
                # Backfill from legacy boolean columns
                conn.execute(text(
                    "UPDATE castle_cards SET card_type = CASE "
                    "WHEN is_home_card = TRUE THEN 'home' "
                    "WHEN mandatory_event = TRUE THEN 'mandatory' "
                    "ELSE NULL END"
                ))
                conn.commit()
                logger.info("Added card_type column to castle_cards.")

    if inspector.has_table("castle_games"):
        cg_cols = {c["name"] for c in inspector.get_columns("castle_games")}
        if "game_variables" not in cg_cols:
            with engine.connect() as conn:
                if engine.dialect.name == "postgresql":
                    conn.execute(text("ALTER TABLE castle_games ADD COLUMN game_variables JSONB NOT NULL DEFAULT '{}'"))
                else:
                    conn.execute(text("ALTER TABLE castle_games ADD COLUMN game_variables TEXT NOT NULL DEFAULT '{}'"))
                conn.commit()
                logger.info("Added game_variables column to castle_games.")
        if "deleted_at" not in cg_cols:
            with engine.connect() as conn:
                if engine.dialect.name == "postgresql":
                    conn.execute(text("ALTER TABLE castle_games ADD COLUMN deleted_at TIMESTAMP WITH TIME ZONE"))
                else:
                    conn.execute(text("ALTER TABLE castle_games ADD COLUMN deleted_at DATETIME"))
                conn.commit()
                logger.info("Added deleted_at column to castle_games.")

    # Fix unique constraint: (game_id, user_id) → (game_id, faction)
    if inspector.has_table("castle_game_players") and engine.dialect.name == "postgresql":
        constraints = inspector.get_unique_constraints("castle_game_players")
        constraint_names = {c["name"] for c in constraints}
        old_name = "castle_game_players_game_id_user_id_key"
        new_name = "uq_castle_game_players_game_faction"
        if old_name in constraint_names and new_name not in constraint_names:
            with engine.connect() as conn:
                conn.execute(text(f"ALTER TABLE castle_game_players DROP CONSTRAINT {old_name}"))
                conn.execute(text(
                    "ALTER TABLE castle_game_players "
                    "ADD CONSTRAINT uq_castle_game_players_game_faction "
                    "UNIQUE (game_id, faction)"
                ))
                conn.commit()
                logger.info("Replaced castle_game_players unique constraint to (game_id, faction).")

    # v15: CASTLE — secret column on card instances, castle_shown_cards table
    if inspector.has_table("castle_game_card_instances"):
        ci_cols = {c["name"] for c in inspector.get_columns("castle_game_card_instances")}
        if "secret" not in ci_cols:
            with engine.connect() as conn:
                conn.execute(text(
                    "ALTER TABLE castle_game_card_instances "
                    "ADD COLUMN secret BOOLEAN NOT NULL DEFAULT FALSE"
                ))
                conn.commit()
            logger.info("Added secret column to castle_game_card_instances.")

    # v17: draw_order column for pre-shuffled deck
    if inspector.has_table("castle_game_card_instances"):
        ci_cols = {c["name"] for c in inspector.get_columns("castle_game_card_instances")}
        if "draw_order" not in ci_cols:
            with engine.connect() as conn:
                conn.execute(text("ALTER TABLE castle_game_card_instances ADD COLUMN draw_order INTEGER"))
                conn.commit()
            logger.info("Added draw_order column to castle_game_card_instances.")

    # Multi-container loot: add loot_container column; back-fill existing
    # stored_loot rows so they all sit in container 1.
    if inspector.has_table("castle_game_card_instances"):
        ci_cols = {c["name"] for c in inspector.get_columns("castle_game_card_instances")}
        if "loot_container" not in ci_cols:
            with engine.connect() as conn:
                conn.execute(text("ALTER TABLE castle_game_card_instances ADD COLUMN loot_container INTEGER"))
                conn.execute(text(
                    "UPDATE castle_game_card_instances "
                    "SET loot_container = 1 "
                    "WHERE state = 'stored_loot' AND loot_container IS NULL"
                ))
                conn.commit()
            logger.info("Added loot_container column to castle_game_card_instances; back-filled existing stored_loot to container 1.")

    # v16: fix castle_shown_cards.from_player_id FK to ON DELETE CASCADE
    if inspector.has_table("castle_shown_cards") and engine.dialect.name == "postgresql":
        fks = inspector.get_foreign_keys("castle_shown_cards")
        from_player_fk = next(
            (fk for fk in fks if "from_player_id" in fk.get("constrained_columns", [])), None
        )
        needs_fix = from_player_fk and from_player_fk.get("options", {}).get("ondelete", "").upper() != "CASCADE"
        if needs_fix:
            fk_name = from_player_fk.get("name") or "castle_shown_cards_from_player_id_fkey"
            try:
                with engine.connect() as conn:
                    conn.execute(text(f"ALTER TABLE castle_shown_cards DROP CONSTRAINT IF EXISTS \"{fk_name}\""))
                    conn.execute(text(
                        "ALTER TABLE castle_shown_cards ADD CONSTRAINT castle_shown_cards_from_player_id_fkey "
                        "FOREIGN KEY (from_player_id) REFERENCES castle_game_players(id) ON DELETE CASCADE"
                    ))
                    conn.commit()
                logger.info("Fixed castle_shown_cards.from_player_id FK to ON DELETE CASCADE.")
            except Exception as e:
                logger.warning("Could not fix from_player_id FK: %s", e)

    # v18: add to_faction column to castle_shown_cards
    if inspector.has_table("castle_shown_cards"):
        sc_cols = {c["name"] for c in inspector.get_columns("castle_shown_cards")}
        if "to_faction" not in sc_cols:
            with engine.connect() as conn:
                conn.execute(text("ALTER TABLE castle_shown_cards ADD COLUMN to_faction VARCHAR(30)"))
                conn.commit()
            logger.info("Added to_faction column to castle_shown_cards.")

    # v19: pending_registrations table
    if not inspector.has_table("pending_registrations"):
        with engine.connect() as conn:
            conn.execute(text("""
                CREATE TABLE pending_registrations (
                    id SERIAL PRIMARY KEY,
                    first_name VARCHAR(50) NOT NULL,
                    last_name VARCHAR(50) NOT NULL,
                    email VARCHAR(100) NOT NULL,
                    phone VARCHAR(30) NOT NULL,
                    city_id INTEGER REFERENCES cities(id),
                    country VARCHAR(10),
                    birth_date DATE,
                    bio TEXT,
                    status VARCHAR(20) NOT NULL DEFAULT 'pending',
                    admin_notes TEXT,
                    reviewed_by_id INTEGER REFERENCES users(id),
                    reviewed_at TIMESTAMPTZ,
                    ip_address VARCHAR(45),
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
            """))
            conn.commit()
        logger.info("Created pending_registrations table.")

    # v20: achievements + user_achievements tables
    # Explicit DDL only for PostgreSQL; create_all handles SQLite from the ORM models.
    if engine.dialect.name == "postgresql" and not inspector.has_table("achievements"):
        with engine.connect() as conn:
            conn.execute(text("""
                CREATE TABLE achievements (
                    id SERIAL PRIMARY KEY,
                    code VARCHAR(20) UNIQUE NOT NULL,
                    game_type VARCHAR(10) NOT NULL DEFAULT 'his',
                    name VARCHAR(120) NOT NULL,
                    description TEXT,
                    image_data BYTEA,
                    image_mimetype VARCHAR(50),
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    created_at TIMESTAMPTZ DEFAULT NOW()
                )
            """))
            conn.commit()
        logger.info("Created achievements table.")
    if engine.dialect.name == "postgresql" and not inspector.has_table("user_achievements"):
        with engine.connect() as conn:
            conn.execute(text("""
                CREATE TABLE user_achievements (
                    id SERIAL PRIMARY KEY,
                    achievement_id INTEGER NOT NULL REFERENCES achievements(id) ON DELETE CASCADE,
                    user_id INTEGER NOT NULL REFERENCES users(id),
                    game_id INTEGER REFERENCES games(id),
                    awarded_date DATE,
                    granted_by_id INTEGER REFERENCES users(id),
                    created_at TIMESTAMPTZ DEFAULT NOW(),
                    UNIQUE(achievement_id, user_id)
                )
            """))
            conn.commit()
        logger.info("Created user_achievements table.")

    # v21: PIP Edict phase tables
    if engine.dialect.name == "postgresql" and not inspector.has_table("castle_edict_phases"):
        with engine.connect() as conn:
            conn.execute(text("""
                CREATE TABLE castle_edict_phases (
                    id SERIAL PRIMARY KEY,
                    game_id INTEGER NOT NULL REFERENCES castle_games(id) ON DELETE CASCADE,
                    turn_number INTEGER NOT NULL,
                    status VARCHAR(20) NOT NULL DEFAULT 'pending',
                    current_index INTEGER NOT NULL DEFAULT 0,
                    extra_state JSON NOT NULL DEFAULT '{}',
                    created_at TIMESTAMPTZ DEFAULT NOW(),
                    revealed_at TIMESTAMPTZ,
                    completed_at TIMESTAMPTZ,
                    CONSTRAINT uq_castle_edict_phase_game_turn UNIQUE (game_id, turn_number)
                )
            """))
            conn.execute(text("""
                CREATE TABLE castle_edict_submissions (
                    id SERIAL PRIMARY KEY,
                    phase_id INTEGER NOT NULL REFERENCES castle_edict_phases(id) ON DELETE CASCADE,
                    player_id INTEGER NOT NULL REFERENCES castle_game_players(id) ON DELETE CASCADE,
                    card_instance_id INTEGER NOT NULL REFERENCES castle_game_card_instances(id),
                    cp INTEGER,
                    order_index INTEGER,
                    is_cancel BOOLEAN NOT NULL DEFAULT FALSE,
                    cancelled BOOLEAN NOT NULL DEFAULT FALSE,
                    played BOOLEAN NOT NULL DEFAULT FALSE,
                    submitted_at TIMESTAMPTZ DEFAULT NOW(),
                    CONSTRAINT uq_castle_edict_submission_phase_player UNIQUE (phase_id, player_id)
                )
            """))
            conn.execute(text("CREATE INDEX ix_castle_edict_submissions_phase_id ON castle_edict_submissions(phase_id)"))
            conn.commit()
        logger.info("Created castle_edict_phases + castle_edict_submissions tables.")

    Base.metadata.create_all(bind=engine)

    # v22 (CASTLE Phase 0): castle_game_rng, castle_commands and castle_snapshots
    # are new tables, created above by create_all on every database. The one
    # change to an existing table is the command counter on castle_games.
    _cg_cols = {c["name"] for c in sa_inspect(engine).get_columns("castle_games")}
    if "state_version" not in _cg_cols:
        with engine.connect() as conn:
            conn.execute(text(
                "ALTER TABLE castle_games ADD COLUMN state_version INTEGER NOT NULL DEFAULT 0"
            ))
            conn.commit()
        logger.info("Added state_version column to castle_games.")

    # Seed HIS achievements catalogue on first run
    with engine.connect() as conn:
        ach_count = conn.execute(text("SELECT COUNT(*) FROM achievements")).scalar()
    if ach_count == 0:
        _seed_achievements()

    # v14: seed cities table and add city_id FK to users
    inspector2 = sa_inspect(engine)
    with engine.connect() as conn:
        city_count = conn.execute(text("SELECT COUNT(*) FROM cities")).scalar()
    if city_count == 0:
        _seed_cities()
        logger.info("Seeded cities table from CSV.")
    u_cols14 = {c["name"] for c in inspector2.get_columns("users")}
    if "city_id" not in u_cols14:
        with engine.connect() as conn:
            conn.execute(text(
                "ALTER TABLE users ADD COLUMN city_id INTEGER REFERENCES cities(id)"
            ))
            # Clear legacy city text — users will pick from the proper city list
            conn.execute(text(
                "UPDATE users SET city = NULL, timezone = NULL, timezone_iana = NULL"
            ))
            conn.commit()
        logger.info("Added city_id FK to users; cleared legacy city text fields.")
    # Drop legacy city_region column if it still exists (was briefly added in v12b)
    if "city_region" in u_cols14:
        with engine.connect() as conn:
            conn.execute(text("ALTER TABLE users DROP COLUMN city_region"))
            conn.commit()
        logger.info("Dropped city_region column from users.")

    # Always: resync all PG sequences to avoid UniqueViolation after data imports
    if engine.dialect.name == "postgresql":
        tables_with_serial = [
            "users", "password_reset_tokens", "games", "game_players",
            "game_substitutions", "tournaments", "tournament_series",
            "tournament_players", "karma_votes", "audit_logs",
            "lobby_tables", "lobby_table_seats", "notifications",
            "castle_games", "castle_game_players", "castle_game_state",
            "castle_cards", "castle_game_card_instances", "castle_action_log",
            "castle_shown_cards",
            "castle_game_rng", "castle_commands", "castle_snapshots", "castle_undo_steps", "castle_waits",
            "castle_player_prefs", "castle_request_answers",
            "cities",
            "pending_registrations",
            "achievements", "user_achievements",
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

    # v-castle-data-1: VQ-072 and VQ-073 use active_discard (in_play, discard-only resolution)
    if inspector.has_table("castle_cards"):
        with engine.connect() as conn:
            result = conn.execute(text(
                "UPDATE castle_cards SET after_event_action = 'active_discard'"
                " WHERE card_natural_id IN ('VQ-072', 'VQ-073')"
                " AND after_event_action != 'active_discard'"
            ))
            if result.rowcount > 0:
                conn.commit()
                logger.info("Set after_event_action=active_discard for VQ-072 and VQ-073.")

    # v-castle-perf-1: indexes on the two hottest, fastest-growing CASTLE
    # tables. Without them, loading My Games / All Games did a full sequential
    # scan of castle_action_log on every request (the last-activity MAX query),
    # which got progressively slower as the log grew. All are idempotent
    # (CREATE INDEX IF NOT EXISTS) so they cost nothing after the first run.
    _castle_perf_indexes = [
        # last-activity lookup: MAX(created_at) GROUP BY game_id (games lists)
        ("idx_castle_action_log_game_created",
         "castle_action_log", "(game_id, created_at)"),
        # next-sequence lookup on every action write: game_id + ORDER BY seq DESC
        ("idx_castle_action_log_game_seq",
         "castle_action_log", "(game_id, sequence_number)"),
        # per-game card instance scans (game detail, gameplay, hand counts)
        ("idx_castle_card_instances_game",
         "castle_game_card_instances", "(game_id)"),
        # My Games: players joined/filtered by user_id
        ("idx_castle_game_players_user",
         "castle_game_players", "(user_id)"),
    ]
    for idx_name, tbl, cols in _castle_perf_indexes:
        if inspector.has_table(tbl):
            try:
                with engine.connect() as conn:
                    conn.execute(text(f"CREATE INDEX IF NOT EXISTS {idx_name} ON {tbl} {cols}"))
                    conn.commit()
            except Exception as e:
                logger.warning("Could not create index %s on %s: %s", idx_name, tbl, e)
    logger.info("Ensured CASTLE performance indexes.")

    # v-castle-fix-1: remove legacy faction-less "creator observer" player rows.
    # Older create_game added the creator as a CastleGamePlayer with faction
    # NULL when they weren't playing. That made the game appear in their
    # My Games with role "?" and sent the game screen into an infinite
    # "Loading…" loop. Creator access is enforced via game.created_by_id, so
    # these rows are safe to drop. Idempotent (only affects NULL-faction rows).
    # Clear any FK references first so a stray reference can't make the whole
    # DELETE fail (and thus fix nothing).
    if inspector.has_table("castle_game_players"):
        try:
            with engine.connect() as conn:
                sub = "(SELECT id FROM castle_game_players WHERE faction IS NULL)"
                if inspector.has_table("castle_game_state"):
                    conn.execute(text(
                        f"UPDATE castle_game_state SET papal_ally_player_id = NULL "
                        f"WHERE papal_ally_player_id IN {sub}"
                    ))
                if inspector.has_table("castle_game_card_instances"):
                    conn.execute(text(
                        f"UPDATE castle_game_card_instances SET held_by_player_id = NULL "
                        f"WHERE held_by_player_id IN {sub}"
                    ))
                result = conn.execute(text(
                    "DELETE FROM castle_game_players WHERE faction IS NULL"
                ))
                conn.commit()
                if result.rowcount and result.rowcount > 0:
                    logger.info("Removed %d faction-less creator player rows.", result.rowcount)
        except Exception as e:
            logger.warning("Could not clean faction-less player rows: %s", e)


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


def _alembic_upgrade():
    """Apply the Alembic revisions not applied yet (docs/MIGRATIONS.md).

    Runs after _migrate_schema(), which still creates and evolves everything up
    to the baseline revision. On a database with no Alembic history this only
    records the baseline (it changes no table); after that, each new revision
    runs once. A failing revision stops the start-up, as a failing
    _migrate_schema() does: the app must not run on a schema it does not expect."""
    from alembic import command
    from alembic.config import Config
    cfg = Config(os.path.join(os.path.dirname(os.path.dirname(__file__)), "alembic.ini"))
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
    logger.info("Alembic: database at head.")


def _backfill_skill():
    """The OpenSkill (app/skill.py) is rebuilt, with the hidden Elo, whenever a result
    changes. A database that has games but no OpenSkill yet (the first start
    after it was added) gets it here, once, by recalculating every game type."""
    from .routers.games import _recalculate_ratings_for_game
    db = SessionLocal()
    try:
        if db.query(models.SkillRating.id).first() is not None:
            return
        types = [t for (t,) in db.query(models.Game.game_type).filter(
            models.Game.status == models.GameStatus.completed).distinct()]
        for gt in types:
            _recalculate_ratings_for_game(db, gt or "his")
        db.commit()
        if types:
            logger.info("OpenSkill computed for %s.", ", ".join(sorted(t or "his" for t in types)))
    except Exception as e:
        db.rollback()
        logger.error("OpenSkill backfill failed: %s", e)
    finally:
        db.close()


def _castle_tm_set_aside():
    """TM games begun before the set-aside box get its counters (castle/setup_repair.py)."""
    try:
        from .database import SessionLocal
        from .castle.setup_repair import backfill_tm_counters, backfill_tm_set_aside
        db = SessionLocal()
        try:
            ids = backfill_tm_set_aside(db)
            if ids:
                logger.info("TM: set-aside counters added to games %s", ids)
            ids = backfill_tm_counters(db)
            if ids:
                logger.info("TM: counters of no power made real in games %s", ids)
        finally:
            db.close()
    except Exception as e:
        logger.error("TM set-aside backfill failed: %s", e)


def _castle_waits_catch_up():
    """TM and IE: whom each table waits for, asked again of the code that starts now (castle/waits.py)."""
    from .castle.commands import clocks_enabled
    if not clocks_enabled():
        return
    try:
        from .database import SessionLocal
        from .castle.waits import catch_up
        db = SessionLocal()
        try:
            n = catch_up(db)
            if n:
                logger.info("CASTLE: whom the table waits for brought up to date in %s game(s)", n)
        finally:
            db.close()
    except Exception as e:
        logger.error("CASTLE waits not brought up to date: %s", e)


def _castle_catalog_sync():
    """TM and IE: their card catalogues are kept in the code (castle/catalog_code.py) and
    written into the database at start. Not in the tests, which seed their own."""
    if os.getenv("ENVIRONMENT", "development").lower() == "test":
        return
    try:
        from .database import SessionLocal
        from .castle import catalog_code
        db = SessionLocal()
        try:
            for g, (added, updated, extra) in catalog_code.sync_all(db).items():
                if added or updated:
                    logger.info("CASTLE catalogue %s: %d cards added, %d updated from the code", g, added, updated)
                if extra:
                    logger.warning("CASTLE catalogue %s: cards in the database but not in the code: %s", g, extra)
        finally:
            db.close()
    except Exception as e:
        logger.error("CASTLE catalogue sync failed: %s", e)


@asynccontextmanager
async def lifespan(app: FastAPI):
    _migrate_schema()
    _alembic_upgrade()
    _bootstrap_admin()
    _backfill_skill()
    _castle_tm_set_aside()
    _castle_catalog_sync()
    _castle_waits_catch_up()
    reminding = asyncio.create_task(_castle_reminders.loop())     # to the players a table waits for
    yield
    reminding.cancel()


_ENVIRONMENT = os.getenv("ENVIRONMENT", "development").lower()
_IS_PRODUCTION = _ENVIRONMENT == "production"

app = FastAPI(
    title="Here I Stand – Game Tracker",
    version="2.0.0",
    lifespan=lifespan,
    # Hide the interactive API docs / schema in production (recon surface).
    docs_url=None if _IS_PRODUCTION else "/docs",
    redoc_url=None if _IS_PRODUCTION else "/redoc",
    openapi_url=None if _IS_PRODUCTION else "/openapi.json",
)

# ---- Rate limiting (slowapi) ----
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# ---- CORS ----
# Credentialed CORS must use an explicit origin allowlist — never "*" together
# with allow_credentials=True. Configure extra origins via CORS_ORIGINS
# (comma-separated) if the frontend is ever served from another host.
_DEFAULT_ORIGINS = [
    "https://hereistand.app",
    "https://www.hereistand.app",
]
_env_origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]
_allowed_origins = _env_origins or _DEFAULT_ORIGINS
if not _IS_PRODUCTION:
    # Convenience for local dev — never applied in production.
    _allowed_origins = _allowed_origins + [
        "http://localhost:8000", "http://127.0.0.1:8000",
        "http://localhost:5173", "http://127.0.0.1:5173",
    ]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Castle-Request-Id", "X-Castle-Client", "X-Castle-Bundle"],
    expose_headers=["X-Castle-Version", "X-Castle-Bundled", "Server-Timing"],
)


class _CompressText:
    """gzip text responses (HTML, JS, CSS, JSON, the API); images and fonts
    are compressed already, so they go out as they are."""
    _SKIP = (".webp", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".woff", ".woff2", ".mp3", ".mp4", ".pdf", ".zip")

    def __init__(self, app):
        self.app = app
        self.gzip = GZipMiddleware(app, minimum_size=1024, compresslevel=6)

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "").lower()
        # The live channel (castle/live.py) is a stream of tiny events: gzip
        # would hold them in its buffer and the page would hear nothing.
        if scope["type"] == "http" and not path.endswith(self._SKIP) and not path.endswith("/live"):
            await self.gzip(scope, receive, send)
        else:
            await self.app(scope, receive, send)


# A write the browser sends twice is done once (castle/once.py). The innermost: it keeps the
# route's own answer.
from .castle import once as _castle_once
_castle_once.install(app)

# Old CASTLE tabs may not write (castle/client_version.py). Added first, so it
# runs inside the other middlewares and its refusals get their headers too.
from .castle import client_version as _castle_client_version
_castle_client_version.install(
    app, os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "castle", "index.html"))

# One trip instead of twenty after a decision (castle/bundle.py): inside the gzip, so its
# merged answer is compressed like any other.
from .castle import bundle as _castle_bundle
app.add_middleware(_castle_bundle.BundleAfterWrite)

app.add_middleware(_CompressText)


_LONG_CACHE_EXT = (".webp", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".woff", ".woff2", ".ico")


@app.middleware("http")
async def cache_headers(request, call_next):
    """Static files: a versioned URL (?v=…) never changes, so browsers keep it
    for 30 days; images and fonts for a day, then revalidate by ETag. Pages
    (the SPA shell) are always revalidated, so a deploy's new ?v= is seen."""
    response = await call_next(request)
    path = request.url.path
    if "cache-control" in response.headers:
        return response
    if path.startswith(("/castle/static/", "/static/")):
        if "v" in request.query_params:
            response.headers["Cache-Control"] = "public, max-age=2592000"
        elif path.lower().endswith(_LONG_CACHE_EXT):
            response.headers["Cache-Control"] = "public, max-age=86400"
    elif response.headers.get("content-type", "").startswith("text/html"):
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.middleware("http")
async def security_headers(request, call_next):
    """Attach baseline security headers to every response."""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Permissions-Policy", "geolocation=(), microphone=(), camera=()"
    )
    if _IS_PRODUCTION:
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    return response

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(games.router)
app.include_router(tournaments.router)
app.include_router(tournaments.series_router)
app.include_router(karma.router)
app.include_router(admin_import.router)
app.include_router(admin_log.router)
app.include_router(admin_dashboard.router)
app.include_router(lobby.router)
app.include_router(notifications.router)
app.include_router(stats.router)
app.include_router(cities.router)
app.include_router(registrations.router)
app.include_router(email_test.router)
app.include_router(push.router)
app.include_router(achievements.router)
app.include_router(activity.router)
# Every CASTLE write on a game takes that game's row lock first, so two
# concurrent writers can never erase each other's change (see castle/locking.py),
# and is recorded as a command (castle/commands.py, docs/CASTLE_FASE0_DISENO.md).
_castle_write_lock = [Depends(command_context)]
app.include_router(castle_games_router.router, dependencies=_castle_write_lock)
app.include_router(castle_cards_router.router)
app.include_router(castle_film_router.router)            # a finished game, play by play: reads only
app.include_router(castle_table_router.router)           # each player's own notifications, notes and presence: idem
app.include_router(castle_client_events_router.router)   # not a game write: no lock, no command
app.include_router(_castle_bundle.router)                 # its reads go through the app itself (castle/bundle.py)
app.include_router(castle_gameplay_router.router, dependencies=_castle_write_lock)
app.include_router(castle_diplomacy_router.router, dependencies=_castle_write_lock)
app.include_router(castle_headlines_router.router, dependencies=_castle_write_lock)
app.include_router(castle_edicts_router.router, dependencies=_castle_write_lock)
app.include_router(castle_colonies_router.router, dependencies=_castle_write_lock)
app.include_router(castle_ie_sequence_router.router, dependencies=_castle_write_lock)
app.include_router(castle_ie_vp_router.router, dependencies=_castle_write_lock)
app.include_router(castle_ie_move_router.router, dependencies=_castle_write_lock)
app.include_router(castle_ie_war_router.router, dependencies=_castle_write_lock)
app.include_router(castle_ie_war_moves_router.router, dependencies=_castle_write_lock)
app.include_router(castle_ie_gw_router.router, dependencies=_castle_write_lock)


@app.get("/health", include_in_schema=False)
def health():
    return {"status": "ok"}


@app.get("/api/config")
def public_config():
    """Public runtime config for the frontend (e.g. the testing-env banner)."""
    return {"environment": _ENVIRONMENT, "is_production": _IS_PRODUCTION}


# Serve frontend
frontend_dir = os.path.join(os.path.dirname(__file__), "..", "..", "frontend")
castle_dir = os.path.join(frontend_dir, "castle")


def _safe_static_file(base_dir: str, rel_path: str):
    """Resolve rel_path under base_dir, returning the real path only if it stays
    inside base_dir and is an existing file. Prevents path-traversal (../) from
    escaping the frontend root. Returns None otherwise."""
    base_real = os.path.realpath(base_dir)
    target = os.path.realpath(os.path.join(base_real, rel_path))
    if target != base_real and not target.startswith(base_real + os.sep):
        return None
    return target if os.path.isfile(target) else None


if os.path.isdir(frontend_dir):
    app.mount("/static", StaticFiles(directory=os.path.join(frontend_dir, "static")), name="static")

    if os.path.isdir(castle_dir):
        app.mount(
            "/castle/static",
            StaticFiles(directory=os.path.join(castle_dir, "static")),
            name="castle-static",
        )

        @app.get("/castle", include_in_schema=False)
        def serve_castle_index():
            return FileResponse(os.path.join(castle_dir, "index.html"))

        @app.get("/castle/{path:path}", include_in_schema=False)
        def serve_castle_spa(path: str):
            safe = _safe_static_file(castle_dir, path)
            if safe:
                return FileResponse(safe)
            return FileResponse(os.path.join(castle_dir, "index.html"))

    # Service Worker must be served from the root to get site-wide scope.
    @app.get("/sw.js", include_in_schema=False)
    def serve_sw():
        return FileResponse(
            os.path.join(frontend_dir, "static", "sw.js"),
            media_type="application/javascript",
            headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"},
        )

    @app.get("/manifest.json", include_in_schema=False)
    def serve_manifest():
        return FileResponse(
            os.path.join(frontend_dir, "static", "manifest.json"),
            media_type="application/manifest+json",
        )

    @app.get("/", include_in_schema=False)
    def serve_index():
        return FileResponse(os.path.join(frontend_dir, "index.html"))

    @app.get("/{path:path}", include_in_schema=False)
    def serve_spa(path: str):
        safe = _safe_static_file(frontend_dir, path)
        if safe:
            return FileResponse(safe)
        return FileResponse(os.path.join(frontend_dir, "index.html"))

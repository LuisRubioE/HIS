"""
Admin-only CSV import endpoints for initial data load.

Recommended flow
----------------
1. POST /api/admin/import/series       → upload series_template.csv
2. POST /api/admin/import/seasons      → upload seasons_template.csv
3. POST /api/admin/import/players      → upload players.csv
4. POST /api/admin/import/games        → upload his_games.csv  (game_type=his)
   POST /api/admin/import/games        → upload vq_games.csv   (game_type=vq)
   POST /api/admin/import/games        → upload tm_games.csv   (game_type=tm)
5. Admin panel → "Recalculate ratings" to rebuild all per-game-type ratings.

Players are linked to games via the `sequential` / import_seq field (up to 4 chars, alphanumeric).
Games reference seasons via the `season_code` column (matches Tournament.code).
"""

import base64
import csv
import hashlib
import io
import logging
import os
import secrets
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Query
from sqlalchemy.orm import Session

from ..database import get_db, SessionLocal
from .. import models, auth as auth_utils
from ..audit import log_action

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/admin/import", tags=["admin-import"])

# ---------------------------------------------------------------------------
# Reset endpoint — wipe all data except admin users
# ---------------------------------------------------------------------------
@router.post("/reset")
def reset_for_reimport(
    db: Session = Depends(get_db),
    admin: models.User = Depends(auth_utils.require_admin),
):
    """
    Delete ALL imported data and reset counters, preserving admin accounts.

    Deletion order (FK-safe):
      karma_votes → game_players → games →
      tournaments (seasons) → tournament_series →
      password_reset_tokens (non-admin) → users (non-admin)

    Admin users (role='admin') are never deleted.
    Their ELO, stats, karma and import_seq are also reset to defaults.
    """
    from sqlalchemy import text as _text

    # 1. karma_votes
    kv_count = db.query(models.KarmaVote).delete(synchronize_session=False)

    # 2. notifications
    db.query(models.Notification).delete(synchronize_session=False)

    # 3. lobby seats → lobby tables
    db.query(models.LobbyTableSeat).delete(synchronize_session=False)
    db.query(models.LobbyTable).delete(synchronize_session=False)

    # 4. game substitutions
    db.query(models.GameSubstitution).delete(synchronize_session=False)

    # 5. pending registrations
    db.query(models.PendingRegistration).delete(synchronize_session=False)

    # 6. audit logs
    db.query(models.AuditLog).delete(synchronize_session=False)

    # 7. Castle (leaf → root; cascade handles children but be explicit)
    from ..castle import models as castle_models
    db.query(castle_models.CastleShownCard).delete(synchronize_session=False)
    db.query(castle_models.CastleActionLog).delete(synchronize_session=False)
    db.query(castle_models.CastleGameCardInstance).delete(synchronize_session=False)
    db.query(castle_models.CastleGameState).delete(synchronize_session=False)
    db.query(castle_models.CastleGamePlayer).delete(synchronize_session=False)
    db.query(castle_models.CastleGame).delete(synchronize_session=False)

    # 8. game_players
    gp_count = db.query(models.GamePlayer).delete(synchronize_session=False)

    # 9. games
    g_count = db.query(models.Game).delete(synchronize_session=False)

    # 10. tournament players → seasons → series
    db.query(models.TournamentPlayer).delete(synchronize_session=False)

    # 11. seasons (Tournament)
    t_count = db.query(models.Tournament).delete(synchronize_session=False)

    # 12. series
    s_count = db.query(models.TournamentSeries).delete(synchronize_session=False)

    # 13. password_reset_tokens for non-admin users
    non_admin_ids = [
        u.id for u in db.query(models.User)
        .filter(models.User.role != models.UserRole.admin)
        .all()
    ]
    if non_admin_ids:
        db.query(models.PasswordResetToken).filter(
            models.PasswordResetToken.user_id.in_(non_admin_ids)
        ).delete(synchronize_session=False)

    # 11. non-admin users
    u_count = db.query(models.User).filter(
        models.User.role != models.UserRole.admin
    ).delete(synchronize_session=False)

    # 8. Reset admin users' stats / ELO / karma / import_seq to defaults
    for admin_user in db.query(models.User).filter(models.User.role == models.UserRole.admin).all():
        admin_user.elo_rating       = 5000.0
        admin_user.elo_rating_vq    = 5000.0
        admin_user.elo_rating_tm    = 5000.0
        admin_user.games_played     = 0
        admin_user.games_won        = 0
        admin_user.games_played_vq  = 0
        admin_user.games_won_vq     = 0
        admin_user.games_played_tm  = 0
        admin_user.games_won_tm     = 0
        admin_user.karma_score      = None
        admin_user.karma_yes_before = 0
        admin_user.karma_no_before  = 0
        admin_user.import_seq       = None

    db.commit()

    # Reset PostgreSQL sequences
    dialect = db.bind.dialect.name if db.bind else ""
    if dialect == "postgresql":
        for table, col in [
            ("karma_votes", "id"), ("game_players", "id"), ("games", "id"),
            ("tournaments", "id"), ("tournament_series", "id"), ("users", "id"),
        ]:
            try:
                db.execute(_text(
                    f"SELECT setval(pg_get_serial_sequence('{table}', '{col}'),"
                    f" COALESCE((SELECT MAX({col}) FROM {table}), 1))"
                ))
            except Exception:
                pass
        db.commit()

    return {
        "message": "Reset complete. Admin accounts preserved.",
        "deleted": {
            "karma_votes":        kv_count,
            "game_players":       gp_count,
            "games":              g_count,
            "seasons":            t_count,
            "series":             s_count,
            "non_admin_users":    u_count,
        },
    }


# ---------------------------------------------------------------------------
# Faction lists per game type (ordered as they appear in game CSV columns)
# ---------------------------------------------------------------------------
GAME_FACTIONS: dict[str, list[str]] = {
    "his": ["ottoman", "hapsburg", "england", "france", "papacy",    "protestant"],
    "vq":  ["ottoman", "spain",    "england", "france", "hre",       "protestant"],
    "tm":  ["muslim",  "portugal", "spain",   "france"],
}

N_PLAYERS: dict[str, int] = {"his": 6, "vq": 6, "tm": 4}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _parse_csv(content: bytes):
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("latin-1")
    reader = csv.DictReader(io.StringIO(text))
    rows = list(reader)
    return rows, reader.fieldnames or []


def _parse_date(s: str) -> Optional[datetime]:
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(s.strip(), fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    return None


# ---------------------------------------------------------------------------
# Tournament Series import
# ---------------------------------------------------------------------------
@router.post("/series")
async def import_series(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    admin: models.User = Depends(auth_utils.require_admin),
):
    """
    Import tournament series from CSV.

    Columns: name, code, game_type, description

    - name      : full series name, e.g. "HIS League"  (required)
    - code      : short unique ID, e.g. IHISL  (required, uppercased automatically)
    - game_type : his | vq | tm | multigame  (default: his)
    - description : optional

    Existing series matched by code are updated.
    """
    content = await file.read()
    rows, fieldnames = _parse_csv(content)
    if not rows:
        raise HTTPException(status_code=400, detail="CSV file is empty")

    missing = {"name", "code"} - set(fieldnames)
    if missing:
        raise HTTPException(status_code=400, detail=f"Missing columns: {', '.join(sorted(missing))}")

    results = []
    for i, row in enumerate(rows, start=2):
        name = row.get("name", "").strip()
        code = row.get("code", "").strip().upper()
        if not name or not code:
            raise HTTPException(status_code=400, detail=f"Row {i}: name and code are required")

        game_type   = row.get("game_type", "his").strip().lower() or "his"
        description = row.get("description", "").strip() or None

        existing = db.query(models.TournamentSeries).filter(
            models.TournamentSeries.code == code
        ).first()
        if existing:
            existing.name        = name
            existing.game_type   = game_type
            existing.description = description
            results.append({"code": code, "action": "updated", "db_id": existing.id})
        else:
            s = models.TournamentSeries(
                name=name, code=code, game_type=game_type, description=description
            )
            db.add(s)
            db.flush()
            results.append({"code": code, "action": "created", "db_id": s.id})

    db.commit()
    return {"imported": len(results), "results": results}


# ---------------------------------------------------------------------------
# Seasons import  (was "tournaments")
# ---------------------------------------------------------------------------
@router.post("/seasons")
async def import_seasons(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    admin: models.User = Depends(auth_utils.require_admin),
):
    """
    Import tournament seasons from CSV.

    Columns: name, code, series_code, season, game_type, description, status

    - name        : season name, e.g. "HIS League Season 2"  (required)
    - code        : unique season code used in games CSV, e.g. IHISL-S2  (required)
    - series_code : code of the parent TournamentSeries, e.g. IHISL  (optional)
    - season      : season number, e.g. 2  (optional)
    - game_type   : his | vq | tm | multigame  (default: his)
    - status      : upcoming | in_progress | completed  (default: in_progress)

    Existing seasons matched by code are updated.
    """
    content = await file.read()
    rows, fieldnames = _parse_csv(content)
    if not rows:
        raise HTTPException(status_code=400, detail="CSV file is empty")

    missing = {"name", "code"} - set(fieldnames)
    if missing:
        raise HTTPException(status_code=400, detail=f"Missing columns: {', '.join(sorted(missing))}")

    results  = []
    warnings = []
    for i, row in enumerate(rows, start=2):
        name = row.get("name", "").strip()
        code = row.get("code", "").strip().upper()
        if not name or not code:
            raise HTTPException(status_code=400, detail=f"Row {i}: name and code are required")

        series_code = row.get("series_code", "").strip().upper() or None
        season_str  = row.get("season", "").strip()
        season      = int(season_str) if season_str.isdigit() else None
        game_type   = row.get("game_type", "his").strip().lower() or "his"
        description = row.get("description", "").strip() or None
        status_str  = row.get("status", "in_progress").strip().lower()
        status_map  = {
            "upcoming":    models.TournamentStatus.upcoming,
            "in_progress": models.TournamentStatus.in_progress,
            "completed":   models.TournamentStatus.completed,
        }
        status = status_map.get(status_str, models.TournamentStatus.in_progress)

        # Resolve series
        series_id: Optional[int] = None
        if series_code:
            s = db.query(models.TournamentSeries).filter(
                models.TournamentSeries.code == series_code
            ).first()
            if s:
                series_id = s.id
            else:
                warnings.append(f"Row {i}: series_code '{series_code}' not found — import series CSV first")

        existing = db.query(models.Tournament).filter(models.Tournament.code == code).first()
        if existing:
            existing.name        = name
            existing.series_id   = series_id
            existing.season      = season
            existing.game_type   = game_type
            existing.description = description
            existing.status      = status
            results.append({"code": code, "action": "updated", "db_id": existing.id})
        else:
            t = models.Tournament(
                name          = name,
                code          = code,
                series_id     = series_id,
                season        = season,
                game_type     = game_type,
                description   = description,
                status        = status,
                created_by_id = admin.id,
            )
            db.add(t)
            db.flush()
            results.append({"code": code, "action": "created", "db_id": t.id})

    db.commit()
    return {"imported": len(results), "results": results, "warnings": warnings}


# Keep old /tournaments endpoint as alias for backward compatibility
@router.post("/tournaments")
async def import_tournaments_alias(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    admin: models.User = Depends(auth_utils.require_admin),
):
    """Alias for /seasons — kept for backward compatibility."""
    return await import_seasons(file=file, db=db, admin=admin)


# ---------------------------------------------------------------------------
# Players import
# ---------------------------------------------------------------------------
@router.post("/players")
async def import_players(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    admin: models.User = Depends(auth_utils.require_admin),
):
    """
    Import players from CSV.

    Columns: sequential, first_name, last_name, email, phone, country,
             karma_yes_before, karma_no_before

    - sequential     : unique player code (up to 4 chars, letters+numbers allowed).
                       Used as cross-reference in games CSV.
    - email          : leave blank if unknown (a placeholder is generated).
    - country        : 2-10 char code, e.g. ES, PT, EUS, CYMRU.
    - karma_yes/no   : pre-migration karma vote counts.

    Existing users matched by sequential first, then email.
    """
    content = await file.read()
    rows, fieldnames = _parse_csv(content)
    if not rows:
        raise HTTPException(status_code=400, detail="CSV file is empty")

    missing = {"sequential", "first_name", "last_name"} - set(fieldnames)
    if missing:
        raise HTTPException(status_code=400, detail=f"Missing columns: {', '.join(sorted(missing))}")

    results   = []
    seen_seqs: set[str] = set()

    for i, row in enumerate(rows, start=2):
        raw_seq = row.get("sequential", "").strip()
        if not raw_seq:
            raise HTTPException(status_code=400, detail=f"Row {i}: 'sequential' is required")
        if len(raw_seq) > 4:
            raise HTTPException(status_code=400, detail=f"Row {i}: 'sequential' max 4 characters")
        seq = raw_seq  # kept as string

        if seq in seen_seqs:
            raise HTTPException(status_code=400, detail=f"Row {i}: duplicate sequential='{seq}'")
        seen_seqs.add(seq)

        first_name = row.get("first_name", "").strip()
        last_name  = row.get("last_name",  "").strip()
        if not first_name or not last_name:
            raise HTTPException(status_code=400, detail=f"Row {i}: first_name and last_name are required")

        email   = row.get("email",   "").strip().lower() or None
        phone   = row.get("phone",   "").strip() or None
        country = row.get("country", "").strip().upper() or None

        try:
            karma_yes = int(row.get("karma_yes_before", "") or 0)
            karma_no  = int(row.get("karma_no_before",  "") or 0)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Row {i}: karma counts must be integers")

        total_karma = karma_yes + karma_no
        karma_score = round(karma_yes / total_karma * 100, 1) if total_karma > 0 else None

        existing = db.query(models.User).filter(models.User.import_seq == seq).first()
        if not existing and email:
            existing = db.query(models.User).filter(models.User.email == email).first()

        if existing:
            existing.first_name       = first_name
            existing.last_name        = last_name
            if email:
                existing.email        = email
            existing.phone            = phone
            existing.country          = country
            existing.karma_yes_before = karma_yes
            existing.karma_no_before  = karma_no
            existing.karma_score      = karma_score
            existing.import_seq       = seq
            results.append({
                "sequential": seq, "name": f"{first_name} {last_name}",
                "action": "updated", "db_id": existing.id,
                "email": existing.email, "temp_password": None,
            })
        else:
            actual_email = email or f"_import_{seq}@no-email.his"
            if not email:
                if db.query(models.User).filter(models.User.email == actual_email).first():
                    actual_email = f"_import_{seq}_dup@no-email.his"

            temp_pw = secrets.token_hex(6)
            user = models.User(
                import_seq=seq, first_name=first_name, last_name=last_name,
                email=actual_email, hashed_password=auth_utils.hash_password(temp_pw),
                phone=phone, country=country,
                karma_yes_before=karma_yes, karma_no_before=karma_no,
                karma_score=karma_score, role=models.UserRole.player,
            )
            db.add(user)
            db.flush()
            results.append({
                "sequential": seq, "name": f"{first_name} {last_name}",
                "action": "created", "db_id": user.id,
                "email": actual_email, "temp_password": temp_pw,
            })

    log_action(db, admin, f"Imported {len(results)} players via CSV", "import", None)
    db.commit()
    return {
        "imported": len(results), "results": results,
        "note": (
            "Players without email got a placeholder (_import_XX@no-email.his). "
            "Update via Admin → Edit user before they reset passwords."
        ),
    }


# ---------------------------------------------------------------------------
# Games import
# ---------------------------------------------------------------------------
@router.post("/games")
async def import_games(
    file: UploadFile = File(...),
    game_type: str = Query("his", description="Game type: his | vq | tm"),
    db: Session = Depends(get_db),
    admin: models.User = Depends(auth_utils.require_admin),
):
    """
    Import games from CSV.  Use ?game_type=his|vq|tm.

    Per-faction columns (replace {f} with faction name):
      {f}_seq        — player sequential code (import_seq, up to 4 chars)
      {f}_position   — final position (1 = winner)
      {f}_vp         — victory points

    Common columns:
      completed_date  YYYY-MM-DD (leave blank if in-progress)
      turn_ended      integer
      victory_type    standard | military | religious | domination | time_limit
                      (VQ also: catholic_rebellion)
      comments        stored in notes
      is_tournament   TRUE / FALSE
      season_code     unique code of the season (e.g. IHISL-S2); also accepts tournament_code

    All imported games are marked pre_migration=True (no karma pending).
    """
    game_type = game_type.lower().strip()
    factions  = GAME_FACTIONS.get(game_type)
    if factions is None:
        raise HTTPException(status_code=400, detail=f"Unknown game_type '{game_type}'. Use: his, vq, tm")
    n_players = N_PLAYERS[game_type]

    content = await file.read()
    rows, _ = _parse_csv(content)
    if not rows:
        raise HTTPException(status_code=400, detail="CSV file is empty")

    results  = []
    warnings = []

    for i, row in enumerate(rows, start=2):
        game_id_ref = row.get("game_id", f"row-{i}").strip()

        player_data: list[tuple[int, str, Optional[int], Optional[int]]] = []

        for faction in factions:
            seq_raw = row.get(f"{faction}_seq", "").strip()
            if not seq_raw:
                continue

            seq = seq_raw  # string, up to 4 chars

            pos_str = row.get(f"{faction}_position", "").strip()
            vp_str  = row.get(f"{faction}_vp",       "").strip()
            position = int(pos_str) if pos_str else None
            vp       = int(vp_str)  if vp_str  else None

            user = db.query(models.User).filter(models.User.import_seq == seq).first()
            if not user:
                warnings.append(
                    f"Row {i} (game {game_id_ref}): no player with sequential='{seq}' — "
                    "import players CSV first"
                )
                continue

            player_data.append((user.id, faction, position, vp))

        if not player_data:
            warnings.append(f"Row {i} (game {game_id_ref}): no valid players — skipped")
            continue

        if warnings:
            raise HTTPException(
                status_code=400,
                detail={"message": "Import aborted due to errors", "errors": warnings},
            )

        # Season/tournament lookup — accept both season_code and tournament_code columns
        season_code    = (row.get("season_code", "") or row.get("tournament_code", "")).strip().upper() or None
        is_tournament_str = row.get("is_tournament", "FALSE").strip().upper()
        is_tournament     = is_tournament_str in ("TRUE", "1", "YES", "SI", "S", "TORNEO")

        tournament_id: Optional[int] = None
        if season_code:
            t = db.query(models.Tournament).filter(models.Tournament.code == season_code).first()
            if t:
                tournament_id = t.id
                is_tournament = True
            else:
                warnings.append(
                    f"Row {i} (game {game_id_ref}): season_code '{season_code}' not found "
                    "(row imported without season link)"
                )

        completed_date_str = row.get("completed_date", "").strip()
        turn_ended_str     = row.get("turn_ended",     "").strip()
        victory_type_str   = row.get("victory_type",   "").strip() or None
        comments           = row.get("comments",       "").strip() or None

        has_results  = any(pos is not None for _, _, pos, _ in player_data)
        status       = models.GameStatus.completed if has_results else models.GameStatus.in_progress
        completed_at = _parse_date(completed_date_str) if completed_date_str else None
        turn_ended   = int(turn_ended_str) if turn_ended_str else None

        winning_faction: Optional[str] = None
        for uid, faction, pos, _ in player_data:
            if pos == 1:
                winning_faction = faction
                break

        game = models.Game(
            external_id     = game_id_ref if game_id_ref and not game_id_ref.startswith("row-") else None,
            created_by_id   = admin.id,
            status          = status,
            game_type       = game_type,
            winning_faction = winning_faction,
            turn_ended      = turn_ended,
            victory_type    = victory_type_str,
            notes           = comments,
            is_tournament   = is_tournament,
            tournament_id   = tournament_id,
            pre_migration   = True,
            karma_eligible  = not has_results,
            completed_at    = completed_at,
            reported_by_id  = admin.id,
            reported_at     = completed_at or datetime.now(timezone.utc),
        )
        db.add(game)
        db.flush()

        for uid, faction, pos, vp in player_data:
            db.add(models.GamePlayer(
                game_id=game.id, user_id=uid, faction=faction,
                final_position=pos, victory_points=vp,
                elo_before=None, elo_after=None,
            ))

        if status == models.GameStatus.completed:
            played_attr, won_attr = {
                "his": ("games_played",    "games_won"),
                "vq":  ("games_played_vq", "games_won_vq"),
                "tm":  ("games_played_tm", "games_won_tm"),
            }[game_type]
            for uid, _, pos, _ in player_data:
                u = db.query(models.User).filter(models.User.id == uid).first()
                if u:
                    setattr(u, played_attr, getattr(u, played_attr, 0) + 1)
                    if pos == 1:
                        setattr(u, won_attr, getattr(u, won_attr, 0) + 1)

        results.append({
            "game_id_ref": game_id_ref, "db_id": game.id,
            "status": status.value, "game_type": game_type,
            "players": len(player_data),
        })

    log_action(db, admin, f"Imported {len(results)} {game_type.upper()} games via CSV", "import", None)
    db.commit()
    return {
        "imported":  len(results),
        "game_type": game_type,
        "results":   results,
        "warnings":  warnings,
        "note": (
            "All imported games are pre_migration=True (no karma prompts). "
            "Run 'Recalculate ratings' from the admin panel after all imports."
        ),
    }


import json
from fastapi.responses import StreamingResponse
import io

# ---------------------------------------------------------------------------
# Backup / restore
#
# IMPORTANT: keep BACKUP_TABLES in sync whenever a new table is added.
# The list is a topological FK order (parents first): restore inserts in this
# order and deletes in reverse. Placement constraints:
#   cities          before users / pending_registrations (city_id FK)
#   lobby_tables    after users + games; lobby_table_seats after lobby_tables
#   castle_cards    before castle_game_card_instances (card_id FK)
#
# Nothing is excluded now — this is a full snapshot, including static reference
# data (cities, castle_cards) and lobby session state (lobby_tables/seats).
# ---------------------------------------------------------------------------
BACKUP_TABLES = [
    "cities",
    "tournament_series",
    "users",
    "tournaments",
    "tournament_players",
    "tournament_planned_tables",
    "games",
    "game_players",
    "game_substitutions",
    "skill_ratings",          # OpenSkill (app/skill.py): rebuilt from the games, kept for a faithful snapshot
    "skill_game_changes",
    "lobby_tables",
    "lobby_table_seats",
    "karma_votes",
    "password_reset_tokens",
    "audit_logs",
    "pending_registrations",
    "notifications",
    "push_subscriptions",
    "achievements",
    "user_achievements",
    "castle_cards",
    "castle_games",
    "castle_game_players",
    "castle_game_state",
    "castle_game_card_instances",
    "castle_action_log",
    "castle_shown_cards",
    "castle_diplomacy_phases",
    "castle_diplomacy_proposals",
    "castle_headlines_phases",
    "castle_headlines_submissions",
    "castle_edict_phases",
    "castle_edict_submissions",
    # CASTLE Phase 0 (docs/CASTLE_FASE0_DISENO.md). castle_game_rng holds the
    # secret seeds: backups are always encrypted, so they stay secret.
    "castle_game_rng",
    "castle_commands",
    "castle_snapshots",
    # The moderator's undo (docs/CASTLE_DESHACER_DISENO.md): hidden state too, encrypted like the rest.
    "castle_undo_steps",
    # The moderator's clocks (castle/waits.py).
    "castle_waits",
    # What each player keeps for a game: notifications, reminders, private notes (castle/prefs.py).
    "castle_player_prefs",
    # The writes of the last day and their answers, for a browser that sends one again (castle/once.py).
    "castle_request_answers",
    "castle_client_events",
]
# NOTE on compatibility: build_backup_dict skips tables missing from the DB, and
# restore uses tables.get(table, []) + a has_table() guard, so a NEW server can
# restore an OLD backup that predates the edict tables (they simply come back
# empty) and an OLD server ignores edict rows it doesn't understand.

# ---------------------------------------------------------------------------
# Backup encryption (symmetric AES via Fernet)
#
# Backups are ALWAYS encrypted with the key in the BACKUP_ENCRYPTION_KEY env
# var, which only the deployment owner controls. An in-app admin can trigger a
# download but only gets an opaque blob they cannot read, and never sees the
# key. Restore decrypts server-side with the same key, so admins can restore
# without knowing it. Generate a key with scripts/generate_backup_key.py;
# inspect a backup offline with scripts/decrypt_backup.py.
# ---------------------------------------------------------------------------
ENCRYPTED_FORMAT = "his-backup-encrypted"


# Deriving a Fernet key from a passphrase uses PBKDF2-HMAC-SHA256 with a RANDOM
# per-backup salt that is stored in the encrypted envelope. Every backup thus
# has a unique salt, so weak passphrases can't be attacked with precomputed
# tables and no two backups share a derived key. Keep the KDF parameters in sync
# with scripts/decrypt_backup.py.
_KDF_ITERATIONS = 200_000
_SALT_BYTES = 16


def _backup_key_material() -> Optional[str]:
    """Return the raw BACKUP_ENCRYPTION_KEY value, or None if unset."""
    raw = os.getenv("BACKUP_ENCRYPTION_KEY", "").strip()
    return raw or None


def _is_fernet_key(raw: str) -> bool:
    """True if raw is already a valid 32-byte urlsafe Fernet key."""
    from cryptography.fernet import Fernet
    try:
        Fernet(raw)
        return True
    except Exception:
        return False


def _derive_key_from_passphrase(raw: str, salt: bytes, iterations: int = _KDF_ITERATIONS) -> bytes:
    dk = hashlib.pbkdf2_hmac("sha256", raw.encode("utf-8"), salt, iterations)
    return base64.urlsafe_b64encode(dk)


def encrypt_backup(plaintext: bytes, raw_key: str) -> dict:
    """Encrypt the payload with AES (Fernet).

    If raw_key is already a valid Fernet key it is used directly; otherwise it is
    treated as a passphrase and a key is derived with a fresh random salt, which
    is stored in the envelope so restore can re-derive the same key.
    """
    from cryptography.fernet import Fernet
    envelope = {
        "format": ENCRYPTED_FORMAT,
        "version": 3,
        "alg": "Fernet",
    }
    if _is_fernet_key(raw_key):
        key = raw_key.encode("ascii")
    else:
        salt = os.urandom(_SALT_BYTES)
        key = _derive_key_from_passphrase(raw_key, salt)
        envelope["kdf"] = "pbkdf2-sha256"
        envelope["kdf_iterations"] = _KDF_ITERATIONS
        envelope["salt"] = base64.urlsafe_b64encode(salt).decode("ascii")
    # Compressed before encrypting: the JSON shrinks several times, which keeps
    # the weekly email under Resend's attachment limit (decrypt_backup and
    # scripts/decrypt_backup.py read the flag; older backups have none).
    import gzip
    envelope["compression"] = "gzip"
    envelope["payload"] = Fernet(key).encrypt(gzip.compress(plaintext, 6)).decode("ascii")
    return envelope


def decrypt_backup(envelope: dict, raw_key: str) -> bytes:
    """Inverse of encrypt_backup. Raises ValueError on a wrong/invalid key.

    Reads the per-backup salt from the envelope (if the key was passphrase-
    derived); otherwise treats raw_key as a ready Fernet key.
    """
    from cryptography.fernet import Fernet, InvalidToken
    salt_b64 = envelope.get("salt")
    if salt_b64:
        salt = base64.urlsafe_b64decode(salt_b64.encode("ascii"))
        iterations = int(envelope.get("kdf_iterations", _KDF_ITERATIONS))
        key = _derive_key_from_passphrase(raw_key, salt, iterations)
    else:
        key = raw_key.encode("ascii")
    try:
        data = Fernet(key).decrypt(envelope["payload"].encode("ascii"))
    except (ValueError, InvalidToken) as e:
        raise ValueError("Wrong backup key or corrupted backup file") from e
    if envelope.get("compression") == "gzip":
        import gzip
        data = gzip.decompress(data)
    return data


def _backup_value(v):
    if hasattr(v, "isoformat"):
        return v.isoformat()
    if isinstance(v, (bytes, memoryview)):  # e.g. achievements.image_data
        return {"__b64__": base64.b64encode(bytes(v)).decode("ascii")}
    return v


def _restore_value(v):
    if isinstance(v, dict) and set(v.keys()) == {"__b64__"}:
        return base64.b64decode(v["__b64__"])
    if isinstance(v, (dict, list)):  # JSON columns come back as native objects
        return json.dumps(v)
    return v


def build_backup_dict(db: Session) -> dict:
    """Read every BACKUP_TABLES table into a serializable backup dict."""
    from sqlalchemy import inspect as sa_inspect, text
    inspector = sa_inspect(db.bind)
    backup = {"version": 3, "created_at": datetime.now(timezone.utc).isoformat(), "tables": {}}
    for table in BACKUP_TABLES:
        if not inspector.has_table(table):
            continue
        rows = db.execute(text(f"SELECT * FROM {table}")).mappings().all()
        backup["tables"][table] = [
            {k: _backup_value(v) for k, v in row.items()} for row in rows
        ]
    return backup


def build_encrypted_backup(db: Session) -> tuple[str, bytes]:
    """Build the encrypted backup. Returns (filename, content_bytes).

    Raises RuntimeError if BACKUP_ENCRYPTION_KEY is unset/invalid. Shared by the
    download endpoint and the scheduled backup job.
    """
    raw_key = _backup_key_material()
    if not raw_key:
        raise RuntimeError(
            "BACKUP_ENCRYPTION_KEY is not set. Run scripts/generate_backup_key.py "
            "and set the environment variable."
        )
    plaintext = json.dumps(build_backup_dict(db), ensure_ascii=False).encode("utf-8")
    try:
        envelope = encrypt_backup(plaintext, raw_key)
    except Exception as e:
        raise RuntimeError("BACKUP_ENCRYPTION_KEY is not a valid key — regenerate it") from e

    content = json.dumps(envelope).encode("utf-8")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    return f"his_backup_{stamp}_encrypted.json", content


@router.get("/backup")
def download_backup(
    db: Session = Depends(get_db),
    _: models.User = Depends(auth_utils.require_admin),
):
    """
    Download a full backup of all user/game data, ALWAYS encrypted.

    The dump is encrypted with the key in BACKUP_ENCRYPTION_KEY, held only by
    the deployment owner. In-app admins get an opaque file they cannot read;
    restore decrypts it server-side. There is no unencrypted download.
    """
    try:
        filename, content = build_encrypted_backup(db)
    except RuntimeError as e:
        # Unset key → not configured (503); invalid key → server error (500).
        # Don't echo raw exception text to the client on the 500 path.
        if "not set" in str(e):
            raise HTTPException(status_code=503, detail="Backup encryption key is not configured on the server")
        logger.error("Backup encryption failed: %s", e)
        raise HTTPException(status_code=500, detail="Could not build encrypted backup")

    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# In-memory status of restore jobs (single worker → shared across requests).
_restore_jobs: dict = {}
_restore_lock = threading.Lock()


def _set_job(job_id: str, **kw) -> None:
    with _restore_lock:
        _restore_jobs.setdefault(job_id, {}).update(kw)


def _run_restore_job(job_id: str, content: bytes) -> None:
    """Decrypt, parse and restore a backup on a fresh DB session, off the request
    path. Progress is reported via the _restore_jobs status dict; a full restore
    can take a while and would otherwise time out the HTTP request (502)."""
    from sqlalchemy import inspect as sa_inspect, text
    t0 = time.monotonic()
    db = SessionLocal()
    try:
        mb = len(content) / 1048576
        logger.info("Restore %s: received %.1f MB", job_id, mb)
        _set_job(job_id, status="running", message=f"Reading backup ({mb:.1f} MB)…")
        try:
            envelope = json.loads(content)
        except Exception:
            _set_job(job_id, status="error", message="Invalid JSON backup file.")
            return
        content = None  # free the raw upload bytes

        if isinstance(envelope, dict) and envelope.get("format") == ENCRYPTED_FORMAT:
            raw_key = _backup_key_material()
            if not raw_key:
                _set_job(job_id, status="error",
                         message="This backup is encrypted but BACKUP_ENCRYPTION_KEY is not configured on the server.")
                return
            _set_job(job_id, message=f"Decrypting ({mb:.1f} MB)…")
            logger.info("Restore %s: decrypting…", job_id)
            try:
                plain = decrypt_backup(envelope, raw_key)
            except Exception as e:
                logger.warning("Restore %s decrypt failed: %s", job_id, e)
                _set_job(job_id, status="error",
                         message="Could not decrypt the backup (wrong key or corrupt file).")
                return
            pmb = len(plain) / 1048576
            logger.info("Restore %s: decrypted to %.1f MB, parsing JSON…", job_id, pmb)
            _set_job(job_id, message=f"Parsing data ({pmb:.1f} MB)…")
            backup = json.loads(plain)
            plain = None
        else:
            backup = envelope
        envelope = None

        if not isinstance(backup, dict) or backup.get("version") not in (1, 2, 3):
            _set_job(job_id, status="error", message="Unsupported backup version.")
            return
        logger.info("Restore %s: JSON parsed, starting DB restore", job_id)

        tables = backup.get("tables", {})
        total = sum(len(v) for v in tables.values())
        # The schema is read on the restore's own connection: on SQLite a second
        # connection cannot read while this one deletes (database is locked).
        inspector = sa_inspect(db.connection())
        is_pg = db.bind is not None and db.bind.dialect.name == "postgresql"
        existing = [t for t in BACKUP_TABLES if inspector.has_table(t)]

        # Clear existing data with DELETE (reverse FK order), NOT TRUNCATE.
        # TRUNCATE takes an ACCESS EXCLUSIVE lock that blocks every reader for the
        # whole restore, freezing the app (no login/ranking). DELETE lets
        # concurrent reads keep working on their MVCC snapshot until we commit.
        _set_job(job_id, message="Clearing existing data…")
        for table in reversed(existing):
            db.execute(text(f"DELETE FROM {table}"))

        # Insert in FK order with TRUE multi-row INSERTs. A plain
        # executemany over psycopg2 sends one INSERT per row (per-row network
        # round-trips = minutes for a real backup); a single
        # "INSERT … VALUES (…),(…),…" per chunk is orders of magnitude faster.
        done = 0
        for table in BACKUP_TABLES:
            rows = tables.get(table, [])
            if not rows or not inspector.has_table(table):
                continue
            # Whitelist column names against the real schema (they are
            # interpolated into SQL, so an unvalidated key would be injection).
            real_cols = {c["name"] for c in inspector.get_columns(table)}
            cols = [c for c in rows[0].keys() if c in real_cols]
            unknown = set(rows[0].keys()) - real_cols
            if unknown:
                db.rollback()
                _set_job(job_id, status="error",
                         message=f"Backup table '{table}' has unknown columns: {sorted(unknown)}")
                return
            if not cols:
                continue
            col_list = ", ".join(cols)
            n = len(rows)
            _set_job(job_id, message=f"Restoring {table} ({n} rows)…")
            # Cap rows/statement so total bind params stay under the driver limit
            # (PostgreSQL allows 65535 params per statement).
            chunk_size = max(1, min(500, 50000 // max(1, len(cols))))
            for start in range(0, n, chunk_size):
                chunk = rows[start:start + chunk_size]
                values_sql = []
                params = {}
                for ri, row in enumerate(chunk):
                    ph = []
                    for c in cols:
                        key = f"p{ri}_{c}"
                        params[key] = _restore_value(row.get(c))
                        ph.append(f":{key}")
                    values_sql.append("(" + ", ".join(ph) + ")")
                db.execute(
                    text(f"INSERT INTO {table} ({col_list}) VALUES " + ", ".join(values_sql)),
                    params,
                )
            done += n
            tables[table] = None  # free this table's rows as we go
            logger.info("Restore %s: %s ← %d rows (%.1fs)", job_id, table, n, time.monotonic() - t0)

        db.commit()

        # Reset PostgreSQL sequences past the restored explicit ids.
        if is_pg:
            for table in existing:
                try:
                    db.execute(text(
                        f"SELECT setval(pg_get_serial_sequence('{table}', 'id'),"
                        f" COALESCE((SELECT MAX(id) FROM {table}), 1))"
                    ))
                except Exception:
                    db.rollback()
            db.commit()

        elapsed = time.monotonic() - t0
        logger.info("Restore %s complete: %d rows across %d tables in %.1fs", job_id, done, len(tables), elapsed)
        _set_job(job_id, status="done",
                 message=f"Restored {done} rows across {len(tables)} tables in {elapsed:.0f}s.")
    except Exception as e:
        db.rollback()
        logger.exception("Restore %s failed", job_id)
        _set_job(job_id, status="error", message=f"Restore failed: {e}")
    finally:
        db.close()


@router.post("/restore")
async def restore_backup(
    file: UploadFile = File(...),
    admin: models.User = Depends(auth_utils.require_admin),
):
    """
    Start a backup restore in the background and return a job id to poll.

    Encrypted backups are decrypted server-side with BACKUP_ENCRYPTION_KEY.
    Plaintext backups (v1/v2/v3) are also accepted. The restore runs off the
    request so large backups don't hit the platform request timeout.
    """
    content = await file.read()
    job_id = uuid.uuid4().hex
    _set_job(job_id, status="running", message="Starting restore…")
    threading.Thread(target=_run_restore_job, args=(job_id, content), daemon=True).start()
    return {"job_id": job_id, "status": "running"}


@router.get("/restore/status/{job_id}")
def restore_status(
    job_id: str,
    admin: models.User = Depends(auth_utils.require_admin),
):
    """Poll the status of a background restore job."""
    with _restore_lock:
        job = _restore_jobs.get(job_id)
        return dict(job) if job else {"status": "unknown", "message": "No such restore job."}

"""
Admin-only CSV import endpoints for initial data load.

Recommended flow
----------------
1. POST /api/admin/import/tournaments  → upload tournaments_template.csv
2. POST /api/admin/import/players      → upload players.csv
3. POST /api/admin/import/games        → upload his_games.csv  (game_type=his)
   POST /api/admin/import/games        → upload vq_games.csv   (game_type=vq)
   POST /api/admin/import/games        → upload tm_games.csv   (game_type=tm)
4. Admin panel → "Recalculate ratings" to rebuild all per-game-type ratings.

Players are linked to games via the `sequential` / import_seq field.
Games reference tournaments via the `tournament_code` column (matches Tournament.code).
"""

import csv
import io
import secrets
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Query
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models, auth as auth_utils

router = APIRouter(prefix="/api/admin/import", tags=["admin-import"])

# ---------------------------------------------------------------------------
# Faction lists per game type (ordered as they appear in game CSV columns)
# ---------------------------------------------------------------------------
GAME_FACTIONS: dict[str, list[str]] = {
    "his": ["ottoman", "hapsburg", "england", "france", "papacy", "protestant"],
    "vq":  ["ottoman", "spain",    "england", "france", "papacy", "protestant"],
    "tm":  ["muslim",  "portugal", "spain",   "france"],   # Tanto Monta – 4 players
}

# Expected number of players per game type
N_PLAYERS: dict[str, int] = {"his": 6, "vq": 6, "tm": 4}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _parse_csv(content: bytes) -> list[dict]:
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
# Tournament import
# ---------------------------------------------------------------------------
@router.post("/tournaments")
async def import_tournaments(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    admin: models.User = Depends(auth_utils.require_admin),
):
    """
    Import tournaments from CSV.

    Expected columns:
      name, code, description, season, status

    - name        : full tournament name (required)
    - code        : short unique identifier used in games CSV, e.g. IHISL  (required)
    - description : optional free text
    - season      : optional integer (season number)
    - status      : upcoming | in_progress | completed  (default: in_progress)

    Existing tournaments matched by code are updated, not duplicated.
    """
    content = await file.read()
    rows, fieldnames = _parse_csv(content)
    if not rows:
        raise HTTPException(status_code=400, detail="CSV file is empty or has no data rows")

    required = {"name", "code"}
    missing = required - set(fieldnames)
    if missing:
        raise HTTPException(status_code=400, detail=f"Missing required columns: {', '.join(sorted(missing))}")

    results = []
    for i, row in enumerate(rows, start=2):
        name = row.get("name", "").strip()
        code = row.get("code", "").strip().upper()
        if not name or not code:
            raise HTTPException(status_code=400, detail=f"Row {i}: name and code are required")

        description = row.get("description", "").strip() or None
        season_str  = row.get("season", "").strip()
        season      = int(season_str) if season_str.isdigit() else None
        status_str  = row.get("status", "in_progress").strip().lower()
        status_map  = {
            "upcoming":    models.TournamentStatus.upcoming,
            "in_progress": models.TournamentStatus.in_progress,
            "completed":   models.TournamentStatus.completed,
        }
        status = status_map.get(status_str, models.TournamentStatus.in_progress)

        existing = db.query(models.Tournament).filter(models.Tournament.code == code).first()
        if existing:
            existing.name        = name
            existing.code        = code
            existing.description = description
            existing.season      = season
            existing.status      = status
            results.append({"code": code, "action": "updated", "db_id": existing.id})
        else:
            t = models.Tournament(
                name         = name,
                code         = code,
                description  = description,
                season       = season,
                status       = status,
                created_by_id = admin.id,
            )
            db.add(t)
            db.flush()
            results.append({"code": code, "action": "created", "db_id": t.id})

    db.commit()
    return {"imported": len(results), "results": results}


# ---------------------------------------------------------------------------
# Players import
# ---------------------------------------------------------------------------
@router.post("/players")
async def import_players(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    _admin: models.User = Depends(auth_utils.require_admin),
):
    """
    Import players from CSV.

    Expected columns:
      sequential, first_name, last_name, email, phone, country,
      karma_yes_before, karma_no_before

    - sequential     : unique integer; used as cross-reference in games CSV.
    - email          : leave blank if unknown (a placeholder will be generated).
    - country        : 2-10 char code, e.g. ES, PT, EUS, CYMRU.
    - karma_yes/no   : integer counts of karma votes cast BEFORE this migration.

    Existing users are matched by import_seq first, then by email.
    Passwords are preserved for existing users; new users get a random temp password.
    Admin role is always preserved.
    """
    content = await file.read()
    rows, fieldnames = _parse_csv(content)
    if not rows:
        raise HTTPException(status_code=400, detail="CSV file is empty or has no data rows")

    required = {"sequential", "first_name", "last_name"}
    missing = required - set(fieldnames)
    if missing:
        raise HTTPException(status_code=400, detail=f"Missing required columns: {', '.join(sorted(missing))}")

    results    = []
    seen_seqs: set[int] = set()

    for i, row in enumerate(rows, start=2):
        raw_seq = row.get("sequential", "").strip()
        if not raw_seq:
            raise HTTPException(status_code=400, detail=f"Row {i}: 'sequential' is required")
        try:
            seq = int(raw_seq)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Row {i}: 'sequential' must be an integer")
        if seq in seen_seqs:
            raise HTTPException(status_code=400, detail=f"Row {i}: duplicate sequential={seq}")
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

        # Lookup existing user by import_seq first, then email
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
            # Preserve role (never downgrade an admin)
            results.append({
                "sequential":    seq,
                "name":          f"{first_name} {last_name}",
                "action":        "updated",
                "db_id":         existing.id,
                "email":         existing.email,
                "temp_password": None,
            })
        else:
            actual_email = email or f"_import_{seq}@no-email.his"
            if not email:
                conflict = db.query(models.User).filter(models.User.email == actual_email).first()
                if conflict:
                    actual_email = f"_import_{seq}_dup@no-email.his"

            temp_pw = secrets.token_hex(6)
            user = models.User(
                import_seq       = seq,
                first_name       = first_name,
                last_name        = last_name,
                email            = actual_email,
                hashed_password  = auth_utils.hash_password(temp_pw),
                phone            = phone,
                country          = country,
                karma_yes_before = karma_yes,
                karma_no_before  = karma_no,
                karma_score      = karma_score,
                role             = models.UserRole.player,
            )
            db.add(user)
            db.flush()
            results.append({
                "sequential":    seq,
                "name":          f"{first_name} {last_name}",
                "action":        "created",
                "db_id":         user.id,
                "email":         actual_email,
                "temp_password": temp_pw,
            })

    db.commit()
    return {
        "imported": len(results),
        "results":  results,
        "note": (
            "Players with no email got a placeholder address (_import_N@no-email.his). "
            "Update their email via Admin → Edit user before they try to reset passwords."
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
    Import games from CSV.  Use the ?game_type= query param (his / vq / tm).

    HIS column layout:
      game_id,
      ottoman_seq, ottoman_position, ottoman_vp,
      hapsburg_seq, hapsburg_position, hapsburg_vp,
      england_seq, england_position, england_vp,
      france_seq, france_position, france_vp,
      papacy_seq, papacy_position, papacy_vp,
      protestant_seq, protestant_position, protestant_vp,
      completed_date, turn_ended, victory_type, comments,
      is_tournament, tournament_code

    VQ: replace hapsburg_* with spain_*.
    TM (Tanto Monta, 4 players):
      game_id,
      muslim_seq, muslim_position, muslim_vp,
      portugal_seq, portugal_position, portugal_vp,
      spain_seq, spain_position, spain_vp,
      france_seq, france_position, france_vp,
      completed_date, turn_ended, victory_type, comments,
      is_tournament, tournament_code

    Common columns:
    - *_seq          : sequential from players CSV (import_seq).
    - *_position     : final position (1 = winner); leave blank if in-progress.
    - *_vp           : victory points; leave blank if in-progress.
    - completed_date : YYYY-MM-DD; leave blank if in-progress.
    - turn_ended     : integer; leave blank if in-progress.
    - victory_type   : standard | military | religious | domination | time_limit
                       (VQ also accepts: catholic_rebellion)
    - comments       : stored in the notes field.
    - is_tournament  : TRUE / FALSE (default FALSE).
    - tournament_code: code of the tournament (e.g. IHISL), or blank for friendly.

    All imported games are marked pre_migration=True (no karma pending generated).
    Run "Recalculate ratings" after import to rebuild ratings.
    """
    game_type = game_type.lower().strip()
    factions = GAME_FACTIONS.get(game_type)
    if factions is None:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown game_type '{game_type}'. Use: his, vq, or tm",
        )
    n_players = N_PLAYERS[game_type]

    content = await file.read()
    rows, _ = _parse_csv(content)
    if not rows:
        raise HTTPException(status_code=400, detail="CSV file is empty or has no data rows")

    results = []
    errors  = []

    for i, row in enumerate(rows, start=2):
        game_id_ref = row.get("game_id", f"row-{i}").strip()

        # ---- per-faction player data ----
        player_data: list[tuple[int, str, Optional[int], Optional[int]]] = []

        for faction in factions:
            seq_str = row.get(f"{faction}_seq", "").strip()
            if not seq_str:
                continue

            try:
                seq = int(seq_str)
            except ValueError:
                errors.append(f"Row {i} (game {game_id_ref}): {faction}_seq must be an integer")
                continue

            pos_str = row.get(f"{faction}_position", "").strip()
            vp_str  = row.get(f"{faction}_vp",       "").strip()
            position = int(pos_str) if pos_str else None
            vp       = int(vp_str)  if vp_str  else None

            user = db.query(models.User).filter(models.User.import_seq == seq).first()
            if not user:
                errors.append(
                    f"Row {i} (game {game_id_ref}): no player with sequential={seq} "
                    "— import the players CSV first"
                )
                continue

            player_data.append((user.id, faction, position, vp))

        if errors:
            raise HTTPException(
                status_code=400,
                detail={"message": "Import aborted due to errors", "errors": errors},
            )

        if not player_data:
            errors.append(f"Row {i} (game {game_id_ref}): no player sequentials — row skipped")
            continue

        # ---- game metadata ----
        completed_date_str = row.get("completed_date", "").strip()
        turn_ended_str     = row.get("turn_ended",     "").strip()
        victory_type_str   = row.get("victory_type",   "").strip() or None
        comments           = row.get("comments",       "").strip() or None
        is_tournament_str  = row.get("is_tournament",  "FALSE").strip().upper()
        is_tournament      = is_tournament_str in ("TRUE", "1", "YES", "SI", "S", "TORNEO")
        tournament_code    = row.get("tournament_code", "").strip().upper() or None

        # Resolve tournament
        tournament_id: Optional[int] = None
        if tournament_code:
            t = db.query(models.Tournament).filter(models.Tournament.code == tournament_code).first()
            if t:
                tournament_id = t.id
                is_tournament = True
            else:
                errors.append(
                    f"Row {i} (game {game_id_ref}): tournament_code '{tournament_code}' "
                    "not found — import tournaments CSV first (row still imported without tournament link)"
                )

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
            created_by_id  = admin.id,
            status         = status,
            game_type      = game_type,
            winning_faction = winning_faction,
            turn_ended     = turn_ended,
            victory_type   = victory_type_str,
            notes          = comments,
            is_tournament  = is_tournament,
            tournament_id  = tournament_id,
            pre_migration  = True,
            completed_at   = completed_at,
            reported_by_id = admin.id,
            reported_at    = completed_at or datetime.now(timezone.utc),
        )
        db.add(game)
        db.flush()

        for uid, faction, pos, vp in player_data:
            gp = models.GamePlayer(
                game_id        = game.id,
                user_id        = uid,
                faction        = faction,
                final_position = pos,
                victory_points = vp,
                elo_before     = None,
                elo_after      = None,
            )
            db.add(gp)

        if status == models.GameStatus.completed:
            for uid, _, pos, _ in player_data:
                u = db.query(models.User).filter(models.User.id == uid).first()
                if u:
                    u.games_played = (u.games_played or 0) + 1
                    if pos == 1:
                        u.games_won = (u.games_won or 0) + 1

        results.append({
            "game_id_ref": game_id_ref,
            "db_id":       game.id,
            "status":      status.value,
            "game_type":   game_type,
            "players":     len(player_data),
        })

    db.commit()

    return {
        "imported":  len(results),
        "game_type": game_type,
        "results":   results,
        "warnings":  errors,
        "note": (
            "All imported games are pre_migration=True (no karma prompts). "
            "Run 'Recalculate ratings' from the admin panel to rebuild ratings for all game types."
        ),
    }

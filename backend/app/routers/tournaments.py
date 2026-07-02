from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, selectinload, joinedload
from datetime import datetime, timezone
from typing import List, Optional

from ..database import get_db
from .. import models, schemas, auth as auth_utils

router = APIRouter(prefix="/api/tournaments", tags=["tournaments"])

series_router = APIRouter(prefix="/api/tournament-series", tags=["tournament-series"])


# ── Points tables ─────────────────────────────────────────────────────────────

_POINTS: dict[str, dict[int, int]] = {
    "his": {1: 10000, 2: 1000, 3: 100, 4: 10, 5: 1, 6: 0},
    "vq":  {1: 10000, 2: 1000, 3: 100, 4: 10, 5: 1, 6: 0},
    "tm":  {1: 10000, 2: 215,  3: 4,   4: 0},
}

# Victory types that grant 10 bonus VP to the winner in tournament rankings
_AUTO_VICTORY_BONUS_VP = 10
_AUTO_VICTORY_TYPES = {"military", "religious", "catholic_rebellion"}


# ── helpers ───────────────────────────────────────────────────────────────────

def _t_out(t: models.Tournament, player_count: Optional[int] = None) -> schemas.TournamentOut:
    cnt = player_count if player_count is not None else len(t.players)
    top = sorted(
        [p for p in t.players if p.final_position is not None and not p.disqualified],
        key=lambda p: p.final_position,
    )[:3]
    return schemas.TournamentOut(
        id=t.id,
        name=t.name,
        code=t.code,
        season=t.season,
        series_id=t.series_id,
        series_code=t.series.code if t.series else None,
        series_name=t.series.name if t.series else None,
        description=t.description,
        game_type=t.game_type or "his",
        created_by_id=t.created_by_id,
        status=t.status,
        created_at=t.created_at,
        started_at=t.started_at,
        ended_at=t.ended_at,
        player_count=cnt,
        top_players=[_tp_out(p) for p in top],
    )


def _tp_out(tp: models.TournamentPlayer) -> schemas.TournamentPlayerOut:
    return schemas.TournamentPlayerOut(
        user_id=tp.user_id,
        user_name=tp.user.display_name if tp.user else str(tp.user_id),
        country=tp.user.country if tp.user else None,
        final_position=tp.final_position,
        disqualified=tp.disqualified,
        round=tp.round if tp.round is not None else 1,
        joined_at=tp.joined_at,
    )


def _compute_standings(t: models.Tournament) -> list[schemas.TournamentStandingRow]:
    """Compute live standings: points, VP, avg, Buchholtz — sub-aware."""
    completed = [g for g in t.games if g.status == models.GameStatus.completed]
    tp_map    = {tp.user_id: tp for tp in t.players}

    # Phase 1 – per-player raw data
    # Points come from each game's own game_type — correct for multigame tournaments
    pgames: dict = {}
    for g in completed:
        g_pts           = _POINTS.get(g.game_type or "his", _POINTS["his"])
        finisher_ids    = [gp.user_id for gp in g.players]
        is_auto_victory = (g.victory_type or "") in _AUTO_VICTORY_TYPES
        for gp in g.players:
            uid   = gp.user_id
            won   = gp.faction == g.winning_faction
            bonus = _AUTO_VICTORY_BONUS_VP if (won and is_auto_victory) else 0
            pgames.setdefault(uid, []).append({
                "position": gp.final_position or 999,
                "pts":      g_pts.get(gp.final_position or 999, 0),
                "vp":       (gp.victory_points or 0) + bonus,
                "opp_ids":  [f for f in finisher_ids if f != uid],
            })

    # Phase 2 – aggregate. Averages count EVERY appearance (substitute games a
    # player won AND lost) so the numerator and denominator always cover the same
    # set of games — otherwise a sub who won one game and lost another gets an
    # inflated average (sum of both points over a denominator of one).
    pstats: dict = {}
    for uid, games in pgames.items():
        cnt       = len(games)
        total_pts = sum(e["pts"] for e in games)
        total_vp  = sum(e["vp"] for e in games)
        pstats[uid] = {"pts": total_pts, "vp": total_vp, "denom": cnt,
                       "avg_vp": total_vp, "cnt": cnt}

    # Phase 3 – Buchholtz + build rows
    rows = []
    all_ids = {tp.user_id for tp in t.players} | set(pgames.keys())
    for uid in all_ids:
        tp   = tp_map.get(uid)
        user = tp.user if tp else None
        st   = pstats.get(uid, {"pts": 0, "vp": 0, "denom": 0, "avg_vp": 0, "cnt": 0})
        buch = sum(
            pstats.get(opp, {}).get("pts", 0)
            for e in pgames.get(uid, [])
            for opp in e["opp_ids"]
        )
        avg_pts = round(st["pts"] / st["denom"], 1) if st["denom"] else 0.0
        avg_vp  = round(st["avg_vp"] / st["denom"], 1) if st["denom"] else 0.0
        rows.append(schemas.TournamentStandingRow(
            user_id=uid,
            user_name=user.display_name if user else str(uid),
            country=user.country if user else None,
            round=tp.round if (tp and tp.round is not None) else 1,
            games_count=st["cnt"],
            points=st["pts"],
            avg_points=avg_pts,
            buchholtz=buch,
            total_vp=st["vp"],
            avg_vp=avg_vp,
            disqualified=tp.disqualified if tp else False,
        ))

    # Sort: only apply criteria sort for unranked tournaments
    has_ranking = any(tp.final_position is not None for tp in t.players)
    series_code = (t.series.code or "").upper() if t.series else ""
    if not has_ranking:
        if series_code == "IHISC":
            rows.sort(key=lambda r: (r.disqualified, -r.round, -r.avg_points, -r.avg_vp))
        elif series_code == "IHISL":
            rows.sort(key=lambda r: (r.disqualified, -r.round, -r.points, -r.total_vp))
        elif series_code == "IHIST":
            rows.sort(key=lambda r: (r.disqualified, -r.points, -r.buchholtz, -r.total_vp))
        else:
            rows.sort(key=lambda r: (r.disqualified, -r.points, -r.buchholtz, -r.avg_points))
    else:
        rows.sort(key=lambda r: (r.disqualified, -r.points, -r.buchholtz, -r.avg_points))
    return rows


def _sync_players_from_games(db: Session, t: models.Tournament) -> bool:
    """Auto-add any player who appeared in a tournament game but isn't registered. Returns True if rows were added."""
    registered = {tp.user_id for tp in t.players}
    added = False
    for g in t.games:
        for gp in g.players:
            if gp.user_id not in registered:
                db.add(models.TournamentPlayer(tournament_id=t.id, user_id=gp.user_id))
                registered.add(gp.user_id)
                added = True
    return added


def _t_detail(t: models.Tournament) -> schemas.TournamentDetailOut:
    game_count = len(t.games)
    completed = sum(1 for g in t.games if g.status == models.GameStatus.completed)

    # Per-player games/wins counts within this tournament
    stats: dict = {}
    for g in t.games:
        if g.status != models.GameStatus.completed:
            continue
        for gp in g.players:
            s = stats.setdefault(gp.user_id, {"games": 0, "wins": 0})
            s["games"] += 1
            if gp.faction == g.winning_faction:
                s["wins"] += 1

    def _tp(p: models.TournamentPlayer) -> schemas.TournamentPlayerOut:
        st = stats.get(p.user_id, {"games": 0, "wins": 0})
        return schemas.TournamentPlayerOut(
            user_id=p.user_id,
            user_name=p.user.display_name if p.user else str(p.user_id),
            country=p.user.country if p.user else None,
            final_position=p.final_position,
            disqualified=p.disqualified,
            round=p.round if p.round is not None else 1,
            joined_at=p.joined_at,
            games_count=st["games"],
            wins_count=st["wins"],
        )

    return schemas.TournamentDetailOut(
        id=t.id,
        name=t.name,
        code=t.code,
        season=t.season,
        series_id=t.series_id,
        series_code=t.series.code if t.series else None,
        series_name=t.series.name if t.series else None,
        description=t.description,
        game_type=t.game_type or "his",
        created_by_id=t.created_by_id,
        status=t.status,
        created_at=t.created_at,
        started_at=t.started_at,
        ended_at=t.ended_at,
        players=[_tp(p) for p in sorted(t.players, key=lambda p: (p.final_position or 9999, p.joined_at))],
        standings=_compute_standings(t),
        game_count=game_count,
        completed_game_count=completed,
    )


# ── Tournament Series ─────────────────────────────────────────────────────────

@series_router.post("/", response_model=schemas.TournamentSeriesOut, status_code=201)
def create_series(
    data: schemas.TournamentSeriesCreate,
    db: Session = Depends(get_db),
    _: models.User = Depends(auth_utils.require_admin),
):
    code = data.code.strip().upper()
    if db.query(models.TournamentSeries).filter(models.TournamentSeries.code == code).first():
        raise HTTPException(status_code=409, detail=f"Series code '{code}' already exists")
    s = models.TournamentSeries(
        name=data.name.strip(),
        code=code,
        game_type=data.game_type,
        description=data.description,
    )
    db.add(s)
    db.commit()
    db.refresh(s)
    return s


@series_router.get("/", response_model=List[schemas.TournamentSeriesOut])
def list_series(db: Session = Depends(get_db)):
    return db.query(models.TournamentSeries).order_by(models.TournamentSeries.code).all()


# ── Seasons (Tournament editions) ─────────────────────────────────────────────

@router.post("/", response_model=schemas.TournamentOut, status_code=201)
def create_tournament(
    data: schemas.TournamentCreate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    series = db.query(models.TournamentSeries).filter(models.TournamentSeries.id == data.series_id).first()
    if not series:
        raise HTTPException(status_code=404, detail="Series not found")

    t = models.Tournament(
        series_id=series.id,
        name=data.name.strip(),
        season=data.season,
        description=data.description,
        game_type=series.game_type,
        created_by_id=admin.id,
    )
    db.add(t)
    db.commit()
    db.refresh(t)
    return _t_out(t, player_count=0)


@router.get("/", response_model=List[schemas.TournamentOut])
def list_tournaments(db: Session = Depends(get_db)):
    # Eager-load the relationships walked by _sync_players_from_games and _t_out
    # so listing all tournaments is a handful of queries instead of an N+1 storm
    # (tournaments × games × players) that could time out on large datasets.
    ts = (
        db.query(models.Tournament)
        .options(
            joinedload(models.Tournament.series),
            selectinload(models.Tournament.players),
            selectinload(models.Tournament.games).selectinload(models.Game.players),
        )
        .order_by(models.Tournament.created_at.desc())
        .all()
    )
    changed = any(_sync_players_from_games(db, t) for t in ts)
    if changed:
        db.commit()
        for t in ts:
            db.refresh(t)
    return [_t_out(t) for t in ts]


@router.get("/{tournament_id}", response_model=schemas.TournamentDetailOut)
def get_tournament(tournament_id: int, db: Session = Depends(get_db)):
    t = (
        db.query(models.Tournament)
        .options(
            joinedload(models.Tournament.series),
            selectinload(models.Tournament.players).joinedload(models.TournamentPlayer.user),
            selectinload(models.Tournament.games).selectinload(models.Game.players),
            selectinload(models.Tournament.games).selectinload(models.Game.substitutions),
        )
        .filter(models.Tournament.id == tournament_id)
        .first()
    )
    if not t:
        raise HTTPException(status_code=404, detail="Tournament not found")
    if _sync_players_from_games(db, t):
        db.commit()
        db.refresh(t)
    return _t_detail(t)


@router.delete("/{tournament_id}", status_code=204)
def delete_tournament(
    tournament_id: int,
    db: Session = Depends(get_db),
    _: models.User = Depends(auth_utils.require_admin),
):
    t = db.query(models.Tournament).filter(models.Tournament.id == tournament_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Tournament not found")
    if t.games:
        raise HTTPException(status_code=400, detail="Cannot delete a tournament that has games")
    db.query(models.TournamentPlayer).filter(models.TournamentPlayer.tournament_id == tournament_id).delete()
    db.delete(t)
    db.commit()


# ── Players ───────────────────────────────────────────────────────────────────

@router.post("/{tournament_id}/players", response_model=schemas.TournamentPlayerOut, status_code=201)
def add_player(
    tournament_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
    user_id: Optional[int] = None,
):
    """Admin/mod can add any player. A regular player can self-register (user_id omitted)."""
    t = db.query(models.Tournament).filter(models.Tournament.id == tournament_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Tournament not found")

    is_staff = current_user.role in (models.UserRole.admin, models.UserRole.moderator)

    if user_id is None:
        # Self-registration
        if t.status != models.TournamentStatus.upcoming:
            raise HTTPException(status_code=400, detail="Self-registration only available for upcoming tournaments")
        target_id = current_user.id
    else:
        if not is_staff:
            raise HTTPException(status_code=403, detail="Only admin/moderator can add other players")
        if t.status == models.TournamentStatus.completed:
            raise HTTPException(status_code=400, detail="Tournament is already completed")
        target_id = user_id

    user = db.query(models.User).filter(models.User.id == target_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    existing = db.query(models.TournamentPlayer).filter(
        models.TournamentPlayer.tournament_id == tournament_id,
        models.TournamentPlayer.user_id == target_id,
    ).first()
    if existing:
        raise HTTPException(status_code=409, detail="Player already registered in this tournament")

    tp = models.TournamentPlayer(tournament_id=tournament_id, user_id=target_id)
    db.add(tp)
    db.commit()
    db.refresh(tp)
    return _tp_out(tp)


@router.delete("/{tournament_id}/players/{user_id}", status_code=204)
def remove_or_disqualify_player(
    tournament_id: int,
    user_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    t = db.query(models.Tournament).filter(models.Tournament.id == tournament_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Tournament not found")

    tp = db.query(models.TournamentPlayer).filter(
        models.TournamentPlayer.tournament_id == tournament_id,
        models.TournamentPlayer.user_id == user_id,
    ).first()
    if not tp:
        raise HTTPException(status_code=404, detail="Player not registered in this tournament")

    is_staff = current_user.role in (models.UserRole.admin, models.UserRole.moderator)
    is_self = current_user.id == user_id

    if t.status == models.TournamentStatus.upcoming:
        if not is_staff and not is_self:
            raise HTTPException(status_code=403, detail="Not authorized")
        db.delete(tp)
    elif t.status == models.TournamentStatus.in_progress:
        if not is_staff:
            raise HTTPException(status_code=403, detail="Only admin/moderator can disqualify players")
        tp.disqualified = True
    else:
        raise HTTPException(status_code=400, detail="Cannot modify players of a completed tournament")

    db.commit()


# ── Lifecycle ─────────────────────────────────────────────────────────────────

@router.patch("/{tournament_id}/start", response_model=schemas.TournamentOut)
def start_tournament(
    tournament_id: int,
    db: Session = Depends(get_db),
    _: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    t = db.query(models.Tournament).filter(models.Tournament.id == tournament_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Tournament not found")
    if t.status != models.TournamentStatus.upcoming:
        raise HTTPException(status_code=400, detail="Tournament has already started or finished")
    t.status = models.TournamentStatus.in_progress
    t.started_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(t)
    return _t_out(t)


@router.post("/{tournament_id}/close", response_model=schemas.TournamentDetailOut)
def close_tournament(
    tournament_id: int,
    data: schemas.TournamentClose,
    db: Session = Depends(get_db),
    _: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    t = db.query(models.Tournament).filter(models.Tournament.id == tournament_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Tournament not found")
    if t.status != models.TournamentStatus.in_progress:
        raise HTTPException(status_code=400, detail="Tournament is not in progress")

    # All tournament games must be completed
    incomplete = [g for g in t.games if g.status != models.GameStatus.completed]
    if incomplete:
        raise HTTPException(
            status_code=400,
            detail=f"{len(incomplete)} game(s) are not yet completed",
        )

    # Apply rankings
    player_map = {tp.user_id: tp for tp in t.players if not tp.disqualified}
    for r in data.rankings:
        tp = player_map.get(r.user_id)
        if tp:
            tp.final_position = r.final_position

    t.status = models.TournamentStatus.completed
    t.ended_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(t)
    return _t_detail(t)


@router.patch("/{tournament_id}", response_model=schemas.TournamentOut)
def patch_tournament(
    tournament_id: int,
    data: schemas.TournamentPatch,
    db: Session = Depends(get_db),
    _: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    """Admin or moderator can update tournament description (any status)."""
    t = db.query(models.Tournament).filter(models.Tournament.id == tournament_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Tournament not found")
    if "description" in data.model_fields_set:
        t.description = data.description or None
    db.commit()
    db.refresh(t)
    return _t_out(t)


@router.patch("/{tournament_id}/players/{user_id}", response_model=schemas.TournamentPlayerOut)
def patch_tournament_player(
    tournament_id: int,
    user_id: int,
    data: schemas.TournamentPlayerPatch,
    db: Session = Depends(get_db),
    _: models.User = Depends(auth_utils.require_admin),
):
    """Admin can update per-player tournament attributes (e.g. round)."""
    tp = db.query(models.TournamentPlayer).filter(
        models.TournamentPlayer.tournament_id == tournament_id,
        models.TournamentPlayer.user_id == user_id,
    ).first()
    if not tp:
        raise HTTPException(status_code=404, detail="Player not in tournament")
    if data.round is not None:
        if data.round < 1:
            raise HTTPException(status_code=400, detail="Round must be ≥ 1")
        tp.round = data.round
    db.commit()
    db.refresh(tp)
    return _tp_out(tp)


@router.post("/{tournament_id}/players/{user_id}/undisqualify", status_code=204)
def undisqualify_player(
    tournament_id: int,
    user_id: int,
    db: Session = Depends(get_db),
    _: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    """Admin or moderator can reverse a disqualification."""
    t = db.query(models.Tournament).filter(models.Tournament.id == tournament_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Tournament not found")
    tp = db.query(models.TournamentPlayer).filter(
        models.TournamentPlayer.tournament_id == tournament_id,
        models.TournamentPlayer.user_id == user_id,
    ).first()
    if not tp:
        raise HTTPException(status_code=404, detail="Player not found in tournament")
    if not tp.disqualified:
        raise HTTPException(status_code=400, detail="Player is not disqualified")
    tp.disqualified = False
    db.commit()


@router.post("/{tournament_id}/reopen", response_model=schemas.TournamentDetailOut)
def reopen_tournament(
    tournament_id: int,
    db: Session = Depends(get_db),
    _: models.User = Depends(auth_utils.require_admin),
):
    t = db.query(models.Tournament).filter(models.Tournament.id == tournament_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Tournament not found")
    if t.status != models.TournamentStatus.completed:
        raise HTTPException(status_code=400, detail="Tournament is not completed")

    # Clear rankings
    for tp in t.players:
        tp.final_position = None
    t.status = models.TournamentStatus.in_progress
    t.ended_at = None
    db.commit()
    db.refresh(t)
    return _t_detail(t)
